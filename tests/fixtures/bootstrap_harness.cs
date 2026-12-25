using System; using System.IO; using System.Web.Script.Serialization;
namespace DragonBreak { internal static class Harness { private static int Main(string[] args) {
    Console.SetOut(new StreamWriter(Console.OpenStandardOutput(), new System.Text.UTF8Encoding(false)) { AutoFlush = true });
    int downloads = 0, probes = 0, unverifiedProbes = 0; bool badExecuted = false;
    try {
        Func<string[]> find = () => args[2] == "installed" ? new[] { "compatible-python.exe", "" } : null;
        Action<string, string> fetch = (url, file) => { downloads++; if (args[2].StartsWith("cable-pulled") && downloads < 3) throw new System.Net.WebException("offline"); File.Copy(args[1], file); };
        Func<string, bool> probe = exe => { probes++; if (File.ReadAllText(exe) == "tampered") throw new Exception("Unverified executable reached probe"); return args[2] != "probe-fails"; };
        PythonBootstrap.RetryMs = 0;
        string[] result = PythonBootstrap.Ensure(args[0], find, fetch, probe, args[2] == "cable-pulled" ? line => { } : (Action<string>)null);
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
} } }