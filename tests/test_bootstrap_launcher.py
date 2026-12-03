"""Execute the real C# Python bootstrap with fake downloads and probes only."""
import hashlib, io, json, subprocess, tempfile, unittest, zipfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
CSC = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
HARNESS = r'''using System; using System.IO; using System.Web.Script.Serialization;
namespace DragonBreak { internal static class Harness { private static int Main(string[] args) {
    int downloads = 0, probes = 0, unverifiedProbes = 0; bool badExecuted = false;
    try {
        Func<string[]> find = () => args[2] == "installed" ? new[] { "compatible-python.exe", "" } : null;
        Action<string, string> fetch = (url, file) => { downloads++; File.Copy(args[1], file); };
        Func<string, bool> probe = exe => { probes++; if (File.ReadAllText(exe) == "tampered") throw new Exception("Unverified executable reached probe"); return args[2] != "probe-fails"; };
        string[] result = PythonBootstrap.Ensure(args[0], find, fetch, probe, null);
        if (args[2] == "production-discovery") {
            string managed = result[0], marker = Path.Combine(args[0], "unverified-python-ran.txt");
            File.Copy(args[3], managed, true); Environment.SetEnvironmentVariable("DRAGONBREAK_TEST_MARKER", marker);
            Environment.SetEnvironmentVariable("PATH", Path.GetDirectoryName(managed)); result = PythonBootstrap.Find(args[0]); badExecuted = File.Exists(marker);
        }
        if (args[2] == "second-start" || args[2] == "cached-finder" || args[2] == "invalid-cache-finder" || args[2] == "second-archive" || args[2] == "second-dll") {
            string managed = result[0], runtime = Path.GetDirectoryName(managed);
            Environment.SetEnvironmentVariable("PATH", runtime + ";" + Environment.GetEnvironmentVariable("PATH"));
            if (args[2] == "second-archive" || args[2] == "invalid-cache-finder") File.WriteAllText(Path.Combine(Path.GetDirectoryName(runtime), "downloads", "python-3.13.15-embed-amd64.zip"), "tampered");
            else File.WriteAllText(args[2] == "second-dll" ? Path.Combine(runtime, "python313.dll") : managed, "tampered");
            find = () => PythonBootstrap.FindInstalled(new[] { managed }, exe => { unverifiedProbes++; return exe; });
            result = args[2].EndsWith("finder", StringComparison.Ordinal) ? PythonBootstrap.Find(args[0], find, probe) : PythonBootstrap.Ensure(args[0], find, fetch, probe, null);
        }
        Console.WriteLine(new JavaScriptSerializer().Serialize(new { ok = result != null, downloads, probes, unverifiedProbes, badExecuted, exe = result == null ? "" : result[0], error = "" }));
    } catch (Exception ex) { Console.WriteLine(new JavaScriptSerializer().Serialize(new { ok = false, downloads, probes, unverifiedProbes, badExecuted, exe = "", error = ex.Message })); }
    return 0;
} } }'''

@unittest.skipUnless(CSC.is_file(), "Framework64 C# compiler unavailable")
class LauncherBootstrapOffline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compiled = tempfile.TemporaryDirectory(prefix="bootstrap-csharp-")
        cls.addClassCleanup(cls.compiled.cleanup)
        d = Path(cls.compiled.name)
        src, msrc = d / "Harness.cs", d / "Marker.cs"
        src.write_text(HARNESS, encoding="utf-8")
        msrc.write_text('using System; using System.IO; using System.Reflection;\ninternal static class Marker { private static void Main() { File.WriteAllText(Environment.GetEnvironmentVariable("DRAGONBREAK_TEST_MARKER"), "unverified marker ran"); Console.WriteLine(Assembly.GetExecutingAssembly().Location); } }\n', encoding="utf-8")
        cls.harness, cls.marker = d / "BootstrapHarness.exe", d / "Marker.exe"
        for cmd in ([str(CSC), "/nologo", "/target:exe", f"/out:{cls.harness}", "/reference:System.Web.Extensions.dll", "/reference:System.Core.dll", "/reference:System.IO.Compression.dll", "/reference:System.IO.Compression.FileSystem.dll", str(ROOT / "tools/launcher/Bootstrap.cs"), str(src)],
                    [str(CSC), "/nologo", f"/out:{cls.marker}", str(msrc)]):
            b = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            if b.returncode: raise AssertionError(b.stdout + b.stderr)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="bootstrap-launcher-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.project, self.archive = self.base / "Project", self.base / "synthetic-python.zip"
        self.project.mkdir()
        self.runtime = self.project / ".bootstrap/python-3.13.15"
        self.write_archive()

    def write_archive(self, extra=None, omit=()):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            for name, content in {"python.exe": b"fake, never executed", "python313.dll": b"fake DLL", "python313.zip": b"fake stdlib", "python313._pth": b"python313.zip\n.\n"}.items():
                if name not in omit: z.writestr(name, content)
            if extra:
                info = zipfile.ZipInfo(extra[0])
                info.external_attr = extra[1] << 16
                z.writestr(info, b"fake extra")
        payload = data.getvalue()
        self.archive.write_bytes(payload)
        (self.project / "config").mkdir(exist_ok=True)
        self.lock = self.project / "config" / "bootstrap-lock.json"
        self.pins = {"schema": "dragonbreak.bootstrap-lock.v1", "artifacts": {"python": {"url": "https://www.python.org/ftp/python/3.13.15/python-3.13.15-embed-amd64.zip",
                     "filename": "python-3.13.15-embed-amd64.zip", "version": "3.13.15", "sha256": hashlib.sha256(payload).hexdigest()}}}
        self.lock.write_text(json.dumps(self.pins), encoding="utf-8")

    def run_bootstrap(self, mode="normal"):
        r = subprocess.run([str(self.harness), str(self.project), str(self.archive), mode, str(self.marker)], capture_output=True, text=True, timeout=20)
        self.assertEqual(0, r.returncode, r.stderr)
        return json.loads(r.stdout)

    def test_install_reuse_tamper_and_discovery(self):
        r1 = self.run_bootstrap()
        self.assertEqual((True, 1, 1, str((self.runtime / "python.exe").resolve()), "python313.zip\n.\n../../tools\n"),
                         (r1["ok"], r1["downloads"], r1["probes"], r1["exe"], (self.runtime / "python313._pth").read_text()))
        r2 = self.run_bootstrap()
        self.assertEqual((True, 0, 1), (r2["ok"], r2["downloads"], r2["probes"]))
        (self.runtime / "python.exe").write_bytes(b"tampered")
        r3 = self.run_bootstrap()
        old = list(self.runtime.parent.glob("python-3.13.15.unverified-*"))
        self.assertEqual((True, 0, b"fake, never executed", 1, b"tampered"), (r3["ok"], r3["downloads"], (self.runtime / "python.exe").read_bytes(), len(old), (old[0] / "python.exe").read_bytes()))
        for mode, exp in (("second-start", (1, 2, 0)), ("cached-finder", (1, 2, 0))):
            with self.subTest(mode=mode):
                self.setUp()
                rm = self.run_bootstrap(mode)
                self.assertEqual((True, *exp), (rm["ok"], rm["downloads"], rm["probes"], rm["unverifiedProbes"]))
                if mode == "second-start":
                    old_s = list(self.runtime.parent.glob("python-3.13.15.unverified-*"))
                    self.assertTrue((self.runtime / "python.exe").read_bytes() == b"fake, never executed" and len(old_s) == 1 and (old_s[0] / "python.exe").read_bytes() == b"tampered")
        self.setUp()
        self.assertFalse(self.run_bootstrap("production-discovery")["badExecuted"] or (self.project / "unverified-python-ran.txt").exists())
        self.setUp()
        ri = self.run_bootstrap("invalid-cache-finder")
        self.assertEqual((False, 1, 1, 0), (ri["ok"], ri["downloads"], ri["probes"], ri["unverifiedProbes"]))
        self.setUp()
        for mode, dl in (("second-archive", 2), ("second-dll", 0)):
            with self.subTest(mode=mode):
                rs = self.run_bootstrap(mode)
                self.assertEqual((True, 0, dl, 2, b"fake DLL"), (rs["ok"], rs["unverifiedProbes"], rs["downloads"], rs["probes"], (self.runtime / "python313.dll").read_bytes()))

    def test_rejection_and_installed_cases(self):
        self.pins["artifacts"]["python"]["sha256"] = "0" * 64
        self.lock.write_text(json.dumps(self.pins), encoding="utf-8")
        r_h = self.run_bootstrap()
        self.assertTrue(not r_h["ok"] and "SHA-256 mismatch" in r_h["error"] and r_h["probes"] == 0 and not self.runtime.exists())
        for extra in (("../escape.exe", 0o100644), ("linked.exe", 0o120777)):
            with self.subTest(extra=extra):
                self.setUp()
                self.write_archive(extra=extra)
                rt = self.run_bootstrap()
                self.assertTrue(not rt["ok"] and rt["probes"] == 0 and not self.runtime.exists() and not (self.project / ".bootstrap/escape.exe").exists())
        self.setUp()
        self.write_archive(omit=("python313.dll",))
        ro = self.run_bootstrap()
        self.assertTrue(not ro["ok"] and ro["probes"] == 0 and "Incomplete" in ro["error"])
        self.setUp()
        rf = self.run_bootstrap("probe-fails")
        self.assertTrue(not rf["ok"] and rf["probes"] == 1 and "compatibility probe" in rf["error"])
        self.setUp()
        self.lock.unlink()
        ri = self.run_bootstrap("installed")
        self.assertEqual((True, 0, 0, "compatible-python.exe", False), (ri["ok"], ri["downloads"], ri["probes"], ri["exe"], (self.project / ".bootstrap").exists()))

if __name__ == "__main__":
    unittest.main()
