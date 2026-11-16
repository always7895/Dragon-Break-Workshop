"""Execute the real C# Python bootstrap with fake downloads and probes only."""
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
CSC = Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe")
HARNESS = r'''
using System;
using System.IO;
using System.Web.Script.Serialization;
namespace DragonBreak {
    internal static class Harness {
        private static int Main(string[] args) {
            int downloads = 0, probes = 0, unverifiedProbes = 0;
            bool badExecuted = false;
            try {
                Func<string[]> find = () => args[2] == "installed" ? new[] { "compatible-python.exe", "" } : null;
                Action<string, string> fetch = (url, file) => { downloads++; File.Copy(args[1], file); };
                Func<string, bool> probe = exe => {
                    probes++;
                    if (File.ReadAllText(exe) == "tampered") throw new Exception("Unverified executable reached probe");
                    return args[2] != "probe-fails";
                };
                string[] result = PythonBootstrap.Ensure(args[0], find, fetch, probe, null);
                if (args[2] == "production-discovery") {
                    string managed = result[0];
                    File.Copy(args[3], managed, true);
                    string marker = Path.Combine(args[0], "unverified-python-ran.txt");
                    Environment.SetEnvironmentVariable("DRAGONBREAK_TEST_MARKER", marker);
                    Environment.SetEnvironmentVariable("PATH", Path.GetDirectoryName(managed));
                    // Exercise real PATH/registry enumeration and real native
                    // probes. The marker must never be run as installed Python.
                    result = PythonBootstrap.Find(args[0]);
                    badExecuted = File.Exists(marker);
                }
                if (args[2] == "second-start" || args[2] == "cached-finder" || args[2] == "invalid-cache-finder" ||
                    args[2] == "second-archive" || args[2] == "second-dll") {
                    string managed = result[0];
                    string runtime = Path.GetDirectoryName(managed);
                    // Stay in this process, just as a second Start does. Leave
                    // the managed runtime on PATH to cover older launcher state.
                    Environment.SetEnvironmentVariable("PATH", runtime + ";" + Environment.GetEnvironmentVariable("PATH"));
                    if (args[2] == "second-archive" || args[2] == "invalid-cache-finder")
                        File.WriteAllText(Path.Combine(Path.GetDirectoryName(runtime), "downloads", "python-3.13.15-embed-amd64.zip"), "tampered");
                    else File.WriteAllText(args[2] == "second-dll" ? Path.Combine(runtime, "python313.dll") : managed, "tampered");
                    find = () => PythonBootstrap.FindInstalled(new[] { managed }, exe => {
                        unverifiedProbes++; return exe;
                    });
                    result = args[2].EndsWith("finder", StringComparison.Ordinal)
                        ? PythonBootstrap.Find(args[0], find, probe)
                        : PythonBootstrap.Ensure(args[0], find, fetch, probe, null);
                }
                Console.WriteLine(new JavaScriptSerializer().Serialize(new {
                    ok = result != null, downloads, probes, unverifiedProbes, badExecuted,
                    exe = result == null ? "" : result[0], error = "" }));
            } catch (Exception ex) {
                Console.WriteLine(new JavaScriptSerializer().Serialize(new {
                    ok = false, downloads, probes, unverifiedProbes, badExecuted, exe = "", error = ex.Message }));
            }
            return 0;
        }
    }
}
'''


@unittest.skipUnless(CSC.is_file(), "Framework64 C# compiler unavailable")
class LauncherBootstrapOffline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compiled = tempfile.TemporaryDirectory(prefix="bootstrap-csharp-")
        cls.addClassCleanup(cls.compiled.cleanup)
        directory = Path(cls.compiled.name)
        source = directory / "Harness.cs"
        source.write_text(HARNESS, encoding="utf-8")
        cls.harness = directory / "BootstrapHarness.exe"
        built = subprocess.run([
            str(CSC), "/nologo", "/target:exe", "/out:" + str(cls.harness),
            "/reference:System.Web.Extensions.dll", "/reference:System.Core.dll",
            "/reference:System.IO.Compression.dll", "/reference:System.IO.Compression.FileSystem.dll",
            str(ROOT / "tools/launcher/Bootstrap.cs"), str(source)],
            capture_output=True, text=True, timeout=60)
        if built.returncode:
            raise AssertionError(built.stdout + built.stderr)
        marker_source = directory / "Marker.cs"
        marker_source.write_text(r'''
using System;
using System.IO;
using System.Reflection;
internal static class Marker {
    private static void Main() {
        string exe = Assembly.GetExecutingAssembly().Location;
        File.WriteAllText(Environment.GetEnvironmentVariable("DRAGONBREAK_TEST_MARKER"), "unverified marker ran");
        Console.WriteLine(exe);
    }
}
''', encoding="utf-8")
        cls.marker = directory / "Marker.exe"
        built = subprocess.run([str(CSC), "/nologo", "/out:" + str(cls.marker), str(marker_source)],
                               capture_output=True, text=True, timeout=60)
        if built.returncode:
            raise AssertionError(built.stdout + built.stderr)

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="bootstrap-launcher-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.project = self.base / "Project"
        self.project.mkdir()
        self.archive = self.base / "synthetic-python.zip"
        self.runtime = self.project / ".bootstrap/python-3.13.15"
        self.write_archive()

    def write_archive(self, extra=None, omit=()):
        data = io.BytesIO()
        files = {"python.exe": b"fake, never executed", "python313.dll": b"fake DLL",
                 "python313.zip": b"fake stdlib", "python313._pth": b"python313.zip\n.\n"}
        with zipfile.ZipFile(data, "w") as archive:
            for name, content in files.items():
                if name not in omit:
                    archive.writestr(name, content)
            if extra:
                name, mode = extra
                info = zipfile.ZipInfo(name)
                info.external_attr = mode << 16
                archive.writestr(info, b"fake extra")
        payload = data.getvalue()
        self.archive.write_bytes(payload)
        config = self.project / "config"
        config.mkdir(exist_ok=True)
        self.lock = config / "bootstrap-lock.json"
        self.pins = {"schema": "dragonbreak.bootstrap-lock.v1", "artifacts": {"python": {
            "url": "https://www.python.org/ftp/python/3.13.15/python-3.13.15-embed-amd64.zip",
            "filename": "python-3.13.15-embed-amd64.zip", "version": "3.13.15",
            "sha256": hashlib.sha256(payload).hexdigest()}}}
        self.save_lock()

    def save_lock(self):
        self.lock.write_text(json.dumps(self.pins), encoding="utf-8")

    def run_bootstrap(self, mode="normal"):
        result = subprocess.run([str(self.harness), str(self.project), str(self.archive), mode, str(self.marker)],
                                capture_output=True, text=True, timeout=20)
        self.assertEqual(0, result.returncode, result.stderr)
        return json.loads(result.stdout)

    def test_missing_python_installs_verified_archive_and_reuses_cache(self):
        first = self.run_bootstrap()
        self.assertTrue(first["ok"], first)
        self.assertEqual((1, 1), (first["downloads"], first["probes"]))
        self.assertEqual((self.runtime / "python.exe").resolve(), Path(first["exe"]).resolve())
        self.assertEqual(str((self.runtime / "python.exe").resolve()), first["exe"])
        self.assertEqual("python313.zip\n.\n../../tools\n",
                         (self.runtime / "python313._pth").read_text())
        second = self.run_bootstrap()
        self.assertTrue(second["ok"], second)
        self.assertEqual((0, 1), (second["downloads"], second["probes"]))

    def test_tampered_runtime_is_rebuilt_before_probe_and_old_copy_retained(self):
        self.assertTrue(self.run_bootstrap()["ok"])
        (self.runtime / "python.exe").write_bytes(b"tampered")
        result = self.run_bootstrap()
        self.assertTrue(result["ok"], result)
        self.assertEqual(0, result["downloads"])
        self.assertEqual(b"fake, never executed", (self.runtime / "python.exe").read_bytes())
        old = list(self.runtime.parent.glob("python-3.13.15.unverified-*"))
        self.assertEqual(1, len(old))
        self.assertEqual(b"tampered", (old[0] / "python.exe").read_bytes())

    def test_same_process_second_start_never_probes_tampered_managed_python(self):
        result = self.run_bootstrap("second-start")
        self.assertTrue(result["ok"], result)
        self.assertEqual((1, 2, 0), (result["downloads"], result["probes"], result["unverifiedProbes"]))
        self.assertEqual(b"fake, never executed", (self.runtime / "python.exe").read_bytes())
        old = list(self.runtime.parent.glob("python-3.13.15.unverified-*"))
        self.assertEqual(1, len(old))
        self.assertEqual(b"tampered", (old[0] / "python.exe").read_bytes())

    def test_cached_finder_checks_files_before_probe_and_repairs_from_verified_archive(self):
        result = self.run_bootstrap("cached-finder")
        self.assertTrue(result["ok"], result)
        self.assertEqual((1, 2, 0), (result["downloads"], result["probes"], result["unverifiedProbes"]))

    def test_real_production_discovery_never_executes_replaced_managed_marker(self):
        result = self.run_bootstrap("production-discovery")
        self.assertFalse(result["badExecuted"], result)
        self.assertFalse((self.project / "unverified-python-ran.txt").exists())

    def test_cached_finder_refuses_changed_archive_without_network_or_execution(self):
        result = self.run_bootstrap("invalid-cache-finder")
        self.assertFalse(result["ok"], result)
        self.assertEqual((1, 1, 0), (result["downloads"], result["probes"], result["unverifiedProbes"]))

    def test_second_start_revalidates_archive_and_dll_before_execution(self):
        for mode, downloads in (("second-archive", 2), ("second-dll", 1)):
            with self.subTest(mode=mode):
                result = self.run_bootstrap(mode)
                self.assertTrue(result["ok"], result)
                self.assertEqual(0, result["unverifiedProbes"])
                # The second subtest may reuse the first subtest's cache.
                self.assertEqual(downloads if mode == "second-archive" else 0, result["downloads"])
                self.assertEqual(2, result["probes"])
                self.assertEqual(b"fake DLL", (self.runtime / "python313.dll").read_bytes())

    def test_wrong_hash_is_rejected_before_extraction_or_probe(self):
        self.pins["artifacts"]["python"]["sha256"] = "0" * 64
        self.save_lock()
        result = self.run_bootstrap()
        self.assertFalse(result["ok"])
        self.assertIn("SHA-256 mismatch", result["error"])
        self.assertEqual(0, result["probes"])
        self.assertFalse(self.runtime.exists())

    def test_traversal_and_symlink_archives_are_rejected_before_probe(self):
        for extra in (("../escape.exe", 0o100644), ("linked.exe", 0o120777)):
            with self.subTest(extra=extra):
                self.write_archive(extra=extra)
                result = self.run_bootstrap()
                self.assertFalse(result["ok"], result)
                self.assertEqual(0, result["probes"])
                self.assertFalse(self.runtime.exists())
                self.assertFalse((self.project / ".bootstrap/escape.exe").exists())

    def test_missing_core_dll_is_rejected_before_probe(self):
        self.write_archive(omit=("python313.dll",))
        result = self.run_bootstrap()
        self.assertFalse(result["ok"])
        self.assertEqual(0, result["probes"])
        self.assertIn("Incomplete", result["error"])

    def test_failed_compatibility_probe_does_not_return_python(self):
        result = self.run_bootstrap("probe-fails")
        self.assertFalse(result["ok"])
        self.assertEqual(1, result["probes"])
        self.assertIn("compatibility probe", result["error"])

    def test_installed_compatible_python_needs_no_pin_or_network(self):
        self.lock.unlink()
        result = self.run_bootstrap("installed")
        self.assertTrue(result["ok"], result)
        self.assertEqual((0, 0), (result["downloads"], result["probes"]))
        self.assertEqual("compatible-python.exe", result["exe"])
        self.assertFalse((self.project / ".bootstrap").exists())


if __name__ == "__main__":
    unittest.main()
