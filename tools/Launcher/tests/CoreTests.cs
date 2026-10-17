// Checks for the launcher's non-UI logic on synthetic folders; built and run by Test-Launcher.ps1. Exit 0 when all pass.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;

namespace SkyrimModOps
{
    public static class CoreTests
    {
        static int failures;
        const string B = "\\";  // one backslash; JSON escapes are built from it so no line looks like a UNC path

        static void Check(bool ok, string what)
        {
            Console.WriteLine((ok ? "PASS " : "FAIL ") + what);
            if (!ok) { failures++; }
        }

        // A printable, ASCII-only form of a test string for its label: a control character or anything outside printable ASCII is written as \n, \r, \t, \0 or \uXXXX.
        static string Show(string text)
        {
            if (text == null) { return "(null)"; }
            StringBuilder b = new StringBuilder();
            foreach (char c in text)
            {
                if (c == '\n') { b.Append("\\n"); }
                else if (c == '\r') { b.Append("\\r"); }
                else if (c == '\t') { b.Append("\\t"); }
                else if (c == '\0') { b.Append("\\0"); }
                else if (c < ' ' || c > '~') { b.Append("\\u").Append(((int)c).ToString("X4")); }
                else { b.Append(c); }
            }
            return b.ToString();
        }

        static bool Throws(Action a)
        {
            try { a(); return false; } catch (Exception) { return true; }
        }

        // Roles for the orphan check: --parent starts --child and sleeps; --child starts a long ping, records its PID and exits,
        // so the ping's parent is gone before Stop, the case taskkill /T missed (review 2026-09-28).
        public static int Main(string[] args)
        {
            string self = Process.GetCurrentProcess().MainModule.FileName;
            if (args.Length == 2 && args[0] == "--parent")
            {
                Process.Start(new ProcessStartInfo(self, "--child \"" + args[1] + "\"") { UseShellExecute = false, CreateNoWindow = true }).WaitForExit();
                System.Threading.Thread.Sleep(60000);
                return 0;
            }
            if (args.Length == 1 && args[0] == "--holder")
            {
                // a descendant that inherits this process's stdout and stderr and outlives it
                Process.Start(new ProcessStartInfo("ping", "-n 60 127.0.0.1") { UseShellExecute = false });
                Console.WriteLine("holder started");
                return 1;
            }
            if (args.Length == 3 && args[0] == "auth" && args[1] == "status" && args[2] == "--json")
            {
                string pidFile = Environment.GetEnvironmentVariable("MODOPS_FAKE_AUTH_PID");
                if (pidFile != null)  // a probe that hangs, for the stop and parent-termination checks
                {
                    File.WriteAllText(pidFile, Process.GetCurrentProcess().Id.ToString());
                    System.Threading.Thread.Sleep(120000);
                }
                // stands in for `claude auth status --json`, identity fields included, so ReadStatus is seen to drop them. Like CLI
                // 2.1.283, without restricted and safe mode an API key in the user's settings replaces the subscription sign-in.
                bool isolated = Environment.GetEnvironmentVariable("CLAUDE_CODE_RESTRICTED") == "1" && Environment.GetEnvironmentVariable("CLAUDE_CODE_SAFE_MODE") == "1";
                Console.WriteLine(isolated ? "{\"loggedIn\": true, \"authMethod\": \"claude.ai\", \"apiProvider\": \"firstParty\", \"email\": \"owner@example.invalid\","
                                           : "{\"loggedIn\": true, \"authMethod\": \"api_key\", \"apiProvider\": \"firstParty\", \"email\": \"owner@example.invalid\",");
                Console.WriteLine(" \"orgName\": \"Example Org\", \"subscriptionType\": " + (isolated ? "\"max\"}" : "null}"));
                Console.Error.WriteLine("signed in as owner@example.invalid");
                string exit = Environment.GetEnvironmentVariable("MODOPS_FAKE_AUTH_EXIT");
                return exit == null ? 0 : int.Parse(exit);
            }
            if (args.Length == 1 && args[0] == "--probe-host")
            {
                // a stand-in launcher: runs the sign-in check against the hanging fake and is then killed by the test
                string problem;
                ClaudeSubscription.ReadStatus(self, out problem);
                return 0;
            }
            if ((args.Length == 2 && args[0] == "--fake-sidecar") || (args.Length == 3 && args[0] == "-B" && args[2] == "status" && Environment.GetEnvironmentVariable("MODOPS_FAKE_SIDECAR_RUN") != null))
            {
                // stands in for `python tools/system_one_client.py status`, which prints one JSON line and exits 0 only when the sidecar is ready
                string mode = args[0] == "--fake-sidecar" ? args[1] : "run";
                Func<string, string> flat = v => (v ?? "-").Replace('\\', '/');
                Func<string, string> env = name => flat(Environment.GetEnvironmentVariable(name));
                string ready = "{\"ok\":true,\"build_info\":\"b0\",\"n_ctx\":8192,\"url\":\"http://127.0.0.1:30001\",\"weights_sha256\":null,\"weights_state\":\"no_folder\",\"model_path\":\"";
                if (mode == "hang")
                {
                    File.WriteAllText(Environment.GetEnvironmentVariable("MODOPS_FAKE_SIDECAR_PID"), Process.GetCurrentProcess().Id.ToString());
                    System.Threading.Thread.Sleep(120000);
                    return 0;
                }
                Console.Error.WriteLine("Traceback: noise on stderr that is discarded");
                if (mode == "down") { Console.WriteLine("{\"advisory\":true,\"code\":\"UNREACHABLE\",\"detail\":\"/health: connection refused\",\"ok\":false}"); return 1; }
                if (mode == "twolines") { Console.WriteLine(ready + "a.gguf\"}"); Console.WriteLine(ready + "b.gguf\"}"); return 0; }
                if (mode == "readyexit1") { Console.WriteLine(ready + "a.gguf\"}"); return 1; }
                if (mode == "env")
                {
                    Console.WriteLine(ready + "url=" + env("MODOPS_SYSTEM_ONE_URL") + "|dir=" + env("MODOPS_SYSTEM_ONE_DIR") + "|decider=" + env("MODOPS_DECIDER_DIR") + "|" + env("MODOPS_DECIDER_PYTHON") + "|" +
                                      env("MODOPS_DECIDER_VISION") + "|mo2=" + env("MODOPS_MO2_ROOT") + "|settings=" + env("MODOPS_LOCAL_SETTINGS") + "|utf8=" + env("PYTHONUTF8") + "|keep=" + env("MODOPS_LAUNCHER_KEEP") + "\"}");
                    return 0;
                }
                if (mode == "run") { Console.WriteLine(ready + "script=" + flat(args[1]) + "|cwd=" + flat(Directory.GetCurrentDirectory()) + "\"}"); return 0; }
                Console.WriteLine(ready + "D:/xor/models/model.gguf\"}");
                return 0;
            }
            if (args.Length == 2 && args[0] == "--child")
            {
                Process ping = Process.Start(new ProcessStartInfo("ping", "-n 60 127.0.0.1") { UseShellExecute = false, CreateNoWindow = true });
                File.WriteAllText(args[1], ping.Id.ToString());
                return 0;
            }
            if (args.Length != 1 || string.IsNullOrEmpty(args[0])) { Console.WriteLine("FAIL golden folder supplied"); return 1; }
            string root = Path.Combine(Path.GetTempPath(), "modops-launcher-tests-" + Guid.NewGuid().ToString("N"));
            // MODOPS_CORETESTS_ONLY=NAME,NAME runs only the named groups (the mutation campaign's fast path). It announces itself on the first line, ends with a different
            // result line, and Test-Launcher.ps1 refuses to run while it is set, so a subset can never stand in for the full test.
            string only = Environment.GetEnvironmentVariable("MODOPS_CORETESTS_ONLY");
            HashSet<string> subset = string.IsNullOrEmpty(only) ? null : new HashSet<string>(only.Split(','), StringComparer.Ordinal);
            if (subset != null) { Console.WriteLine("SUBSET: " + only); }
            Func<string, bool> wanted = name => subset == null || subset.Contains(name);
            try
            {
                if (wanted("QAPROFILE")) { QaProfile(root); }
                if (wanted("SETTINGS")) { Settings(root); }
                if (wanted("JSONRULES")) { JsonRules(root); }
                if (wanted("AUTONOMY")) { Autonomy(root); }
                if (wanted("APSTOPS")) { AutopilotStops(root); }
                if (wanted("APINPUTS")) { AutopilotInputs(root); }
                if (wanted("APSUMMARIES")) { AutopilotSummaries(root, args[0]); }
                if (wanted("FULLQA")) { FullQa(root); }
                if (wanted("OBSLAUNCH")) { ObservedLaunch(root); }
                if (wanted("ORPHANS")) { Orphans(root); }
                if (wanted("CLAUDE")) { Claude(self); }
                if (wanted("GEMINI")) { Gemini(); }
                if (wanted("SYSTEMONE")) { SystemOne(root, self); }
                failures += ObservedTests.Run(root, args[0], self, wanted);
            }
            finally { Directory.Delete(root, true); }
            Console.WriteLine((subset == null ? "LAUNCHER_CORE_TESTS=" : "LAUNCHER_CORE_TESTS_SUBSET=") + (failures == 0 ? "PASS" : "FAIL " + failures));
            return failures == 0 ? 0 : 1;
        }

        static void AutopilotStops(string root)
        {
            string data = Path.Combine(root, "synthetic-data");
            string stop = AutopilotRun.StopPath(data);
            Check(stop == Path.Combine(data, "autopilot.stop"), "stop path equality under synthetic data");
            Check(!AutopilotRun.PendingStop(data).Pending, "absent stop entry");
            AutopilotRun.RequestStop(data);
            Check(AutopilotRun.PendingStop(data).Pending && AutopilotRun.PendingStop(data).PlainFile && new FileInfo(stop).Length == 0,
                "stop request creates an observed empty plain file");
            File.WriteAllText(stop, "retain existing bytes");
            Check(!Throws(() => AutopilotRun.RequestStop(data)) && File.ReadAllText(stop) == "retain existing bytes", "R3 A10 existing stop is never truncated");
            File.SetAttributes(stop, FileAttributes.ReadOnly);
            Check(!Throws(() => AutopilotRun.RequestStop(data)) && File.ReadAllText(stop) == "retain existing bytes", "R3 A10 existing read-only stop only verified");
            File.SetAttributes(stop, FileAttributes.Normal);
            Check(Throws(() => AutopilotRun.ClearStop(data, true)) && File.Exists(stop), "clear is refused during a run");
            AutopilotRun.ClearStop(data, false);
            Check(!AutopilotRun.PendingStop(data).Pending, "user clear removes only the stop file");
            Directory.CreateDirectory(stop);
            Check(AutopilotRun.PendingStop(data).Pending && !AutopilotRun.PendingStop(data).PlainFile, "a stop directory is pending");
            Check(Throws(() => AutopilotRun.ClearStop(data, false)) && Directory.Exists(stop), "clear never deletes a stop directory");
            Check(Throws(() => AutopilotRun.RequestStop(data)), "request never claims it wrote a directory");
            string invalid = root + B + "bad<root";
            Check(AutopilotRun.PendingStop(invalid).Pending && AutopilotRun.PendingStop(invalid).Error != null,
                "uninspectable stop fails closed as pending/unreadable");
            Check(Throws(() => AutopilotRun.RequestStop(invalid)) && Throws(() => AutopilotRun.ClearStop(invalid, false)),
                "uninspectable stop cannot be requested or cleared");
            string mutexName = @"Local\ModOps-Test-" + Guid.NewGuid().ToString("N");
            using (LauncherMutex first = new LauncherMutex(mutexName))
            {
                bool secondAcquired = true;
                System.Threading.Thread other = new System.Threading.Thread(delegate() {
                    using (LauncherMutex second = new LauncherMutex(mutexName)) { secondAcquired = second.Acquired; }
                });
                other.Start(); other.Join();
                Check(first.Acquired && !secondAcquired, "a second launcher thread cannot acquire the held synthetic mutex");
            }
            using (LauncherMutex third = new LauncherMutex(mutexName)) { Check(third.Acquired, "mutex released at window lifetime end"); }
            AutopilotRun.Session s = AutopilotRun.NewSession(data, root, root, DateTime.UtcNow);
            s.SummaryAbsent = true;
            using (Process own = Process.GetCurrentProcess())
            {
                Dictionary<string, object> record = LauncherState.AutopilotRecord(s, own.Id, own.StartTime.ToUniversalTime());
                using (Process alive = LauncherState.AutopilotProcess(record)) { Check(alive != null && alive.Id == own.Id, "orphan identity includes PID and creation time"); }
                AutopilotRun.Session restored = LauncherState.AutopilotSession(record, data);
                Check(restored.Orphan && restored.RunId == s.RunId && restored.SummaryPath == s.SummaryPath && restored.SummaryAbsent, "saved run paths are reconstructed under explicit data root");
                record["created_utc"] = DateTime.UtcNow.AddDays(-1).ToString("o");
                Check(LauncherState.AutopilotProcess(record) == null, "PID reuse is not treated as the orphan");
                record["pid"] = 0;
                Check(Throws(() => LauncherState.AutopilotProcess(record)), "ambiguous pre-dispatch reservation refuses new work");
                record["run_id"] = "../elsewhere";
                Check(Throws(() => LauncherState.AutopilotSession(record, data)), "saved run path traversal is refused");
            }
        }

        static void AutopilotInputs(string root)
        {
            string data = Path.Combine(root, "synthetic-data"), config = Path.Combine(root, "config"), checkout = Path.Combine(root, "checkout");
            DateTime now = new DateTime(2026, 10, 8, 1, 2, 3, 456, DateTimeKind.Utc);
            HashSet<string> ids = new HashSet<string>(), labels = new HashSet<string>();
            bool unique = true;
            for (int i = 0; i < 1000; i++)
            {
                AutopilotRun.Session s = AutopilotRun.NewSession(data, root, root, now);
                unique &= ids.Add(s.RunId) && labels.Add(s.Label) && s.StartedUtc == now && s.Label.Length <= 40 &&
                    System.Text.RegularExpressions.Regex.IsMatch(s.Label, @"\AAuto-20261008-010203-[0-9a-f]{4}\z") &&
                    System.Text.RegularExpressions.Regex.IsMatch(s.RunId, @"\Arun-20261008T010203456Z-[0-9a-f]{8}\z");
                unique &= s.RunDir.StartsWith(Path.Combine(data, "autopilot") + B) && s.SummaryPath == s.RunDir + ".summary.json" &&
                    !s.RunDir.StartsWith(config) && !s.RunDir.StartsWith(checkout);
            }
            Check(unique, "1000 same-instant labels and run ids are distinct, UTC, NI_LABEL-valid and outside config/checkout");
            Check(AutopilotRun.NewSession(data, root, root, now.AddSeconds(1)).Label.StartsWith("Auto-20261008-010204-"), "next second has its own label");
            AutopilotRun.Session argv = new AutopilotRun.Session { RunDir = @"C:\data root\run", Downloads = @"D:\", Target = @"E:\MO2 root\", Label = "Auto-test", SummaryPath = @"C:\data root\run.summary.json" };
            Check(AutopilotRun.Arguments(argv) == "autopilot --run \"C:\\data root\\run\" --downloads \"D:\\\\\" --target-mo2 \"E:\\MO2 root\\\\\" --trial \"Auto-test\" --report \"C:\\data root\\run.summary.json\"",
                "argv exact equality: one trailing report, spaces and trailing slashes");
            Check(CommandLine.Quote("a\"b") == "\"a\\\"b\"", "shared quoting escapes embedded quotes");
            AutopilotRun.Session fresh = AutopilotRun.NewSession(data, root, root, now);
            Check(AutopilotRun.Fresh(fresh), "new run and summary must both be absent");
            AutopilotRun.Prepare(fresh);
            Check(fresh.SummaryAbsent && Directory.Exists(Path.GetDirectoryName(fresh.RunDir)) && !Directory.Exists(fresh.RunDir), "prepare creates only the plain parent");
            File.WriteAllText(fresh.SummaryPath, "old");
            Check(!AutopilotRun.Fresh(fresh) && Throws(() => AutopilotRun.Prepare(fresh)), "a stale summary prevents dispatch");
            File.Delete(fresh.SummaryPath); Directory.CreateDirectory(fresh.RunDir);
            Check(!AutopilotRun.Fresh(fresh), "an existing run prevents dispatch");
            string mo2 = Path.Combine(root, "downloads-default"); Directory.CreateDirectory(Path.Combine(mo2, "downloads"));
            Check(AutopilotRun.DefaultDownloads(mo2) == "", "unreadable MO2 INI has no guessed downloads default");
            string ini = Path.Combine(mo2, "ModOrganizer.ini");
            File.WriteAllText(ini, "[General]\ngamePath=x\n");
            Check(AutopilotRun.DefaultDownloads(mo2) == Path.Combine(mo2, "downloads"), "default downloads only with no path settings");
            using (FileStream writer = new FileStream(ini, FileMode.Open, FileAccess.Write, FileShare.ReadWrite | FileShare.Delete))
            { Check(AutopilotRun.DefaultDownloads(mo2) == Path.Combine(mo2, "downloads"), "R3 A21 downloads probe shares with an existing writer"); }
            foreach (string setting in new[] { "download_directory", "base_directory", "Download_Directory" })
            {
                File.WriteAllText(ini, "[Settings]\n" + setting + "=\n");
                Check(AutopilotRun.DefaultDownloads(mo2) == "", "explicit MO2 path setting needs folder selection: " + setting);
            }
            Check(!AutopilotRun.StartAllowed(null), "absent status disables Start");
            Dictionary<string, object> paths = new Dictionary<string, object>();
            Dictionary<string, object> status = new Dictionary<string, object> { { "code_paths", paths } };
            foreach (string key in AutopilotRun.RequiredPaths) { paths[key] = new Dictionary<string, object> { { "honoured", true }, { "reason", "ENABLED" } }; }
            Check(AutopilotRun.StartAllowed(status), "only all three honoured paths permit Start");
            foreach (string key in AutopilotRun.RequiredPaths)
            {
                object saved = paths[key]; paths.Remove(key);
                Check(!AutopilotRun.StartAllowed(status), "missing code path refuses: " + key);
                foreach (object wrong in new object[] { false, "true", 1, null })
                { paths[key] = new Dictionary<string, object> { { "honoured", wrong } }; Check(!AutopilotRun.StartAllowed(status), "non-true honoured refuses: " + key); }
                paths[key] = new Dictionary<string, object>(); Check(!AutopilotRun.StartAllowed(status), "missing honoured refuses: " + key);
                paths[key] = saved;
            }
            bool old = Lang.English;
            foreach (bool english in new[] { false, true })
            {
                Lang.English = english;
                foreach (string code in new[] { "ENABLED", "CODE_PATH_DISABLED", "BUNDLE_STAMP_MISSING", "BUNDLE_INVALID", "CONSENT_ABSENT", "CONSENT_NOT_GRANTED", "CONSENT_STATEMENT_CHANGED", "CONSENT_PATH_UNRESOLVED", "CONSENT_UNREADABLE", "CONSENT_MALFORMED", "UNKNOWN" })
                { Check(!AutopilotRun.ReasonText(code).StartsWith("ap."), "translated closed reason " + code); }
                foreach (string key in AutopilotRun.ReasonKeys) { Check(Lang.T(key) != key, "reason Lang key in both languages: " + key); }
            }
            Lang.English = old;
        }

        // Retained literal v2 oracle; series parsing deliberately rejects it.
        static string LegacySummaryJson(string phase, string terminal, int exit, string code)
        {
            string earlier = phase == "EXISTING" ? "\"DEFER\"" : phase == "INTERRUPTED" ? "\"HARD_STOP\"" : "null";
            return "{\"schema\":\"modops.autopilot-summary.v2\",\"honesty\":\"" + AutopilotRun.HONESTY + "\",\"phase\":\"" + phase +
                "\",\"terminal\":" + (terminal == null ? "null" : "\"" + terminal + "\"") + ",\"recorded_terminal\":" + earlier +
                ",\"exit\":" + exit + ",\"code\":\"" + code + "\",\"runtime\":\"NOT_RUN\",\"finalized\":" + (phase == "FINAL" ? "true" : "false") +
                ",\"run_reusable\":false,\"details\":" + (code == "CAP_REACHED" ? "{\"bound\":\"attempts\",\"limit\":10}" : "null") +
                ",\"formal_saves\":{\"status\":\"PASS\"},\"formal_baseline_source\":\"checkout\"}";
        }

        static Dictionary<string, object> ParseSummary(string text, int exit)
        { return AutopilotRun.ParseSummary(Encoding.UTF8.GetBytes(text), exit); }

        // Distinct values per component, so a swapped or reordered mapping can never pass unseen.
        static bool Is(AutopilotRun.Spend spend, long requests, long bytes, long nexus, long disk)
        { return spend != null && spend.NetworkRequests == requests && spend.NetworkBytes == bytes && spend.NexusRequests == nexus && spend.DiskBytes == disk; }

        static string SpendArgv(long requests, long bytes, long nexus, long disk)
        {
            return " --series-spent-network-requests " + requests + " --series-spent-network-bytes " + bytes +
                " --series-spent-nexus-requests " + nexus + " --series-spent-disk-bytes " + disk;
        }

        static string ExhaustedJson(string bound, string limit, bool reusable, bool final)
        {
            string text = SeriesSummaryJson(final ? "FINAL" : "REFUSED", "CAP_REACHED", 3, "CAP_REACHED")
                .Replace("{\"bound\":\"attempts\",\"limit\":10}", "{\"bound\":\"" + bound + "\",\"limit\":" + limit + "}");
            return reusable ? text.Replace("\"run_reusable\":false", "\"run_reusable\":true") : text;
        }

        static void AutopilotSeriesChecks(string root, string goldens)
        {
            string final = SeriesSummaryJson("FINAL", "DEFER", 4, "TOOLS_RUNNING");
            string refused = SeriesSummaryJson("REFUSED", "DEFER", 4, "TOOLS_RUNNING").Replace("\"run_reusable\":false", "\"run_reusable\":true");
            Check(ParseSummary(final, 4) != null && ParseSummary(refused, 4) != null, "S6b v3 final and reusable refusal accepted");
            Check(string.Join(",", AutopilotRun.SUMMARY_COUNTERS) == "network_requests,network_bytes,nexus_requests,disk_bytes", "S6b counter order is the constructor order");
            AutopilotRun.Spend read;
            Check(AutopilotRun.Spend.TryRead(AutopilotRun.Object(ParseSummary(final, 4), "counters"), out read) && Is(read, 1, 20, 300, 4000), "S6b TryRead maps every key to its own component");
            Check(AutopilotRun.Spend.Zero.Arguments() == SpendArgv(0, 0, 0, 0) && read.Arguments() == SpendArgv(1, 20, 300, 4000), "S6b Arguments maps every component to its own flag");
            Check(ParseSummary(LegacySummaryJson("FINAL", "DEFER", 4, "TOOLS_RUNNING"), 4) == null, "S6b v2 cannot authorize series");
            string counters = "{\"network_requests\":1,\"network_bytes\":20,\"nexus_requests\":300,\"disk_bytes\":4000}";
            foreach (string replacement in new[] { "null", "{}", counters.Replace("\"disk_bytes\":4000", "\"disk_bytes\":4000,\"extra\":0"),
                counters.Replace(",\"disk_bytes\":4000", ""), counters.Replace("\"disk_bytes\":4000", "\"disk_bytes\":true") })
            { Check(ParseSummary(final.Replace(counters, replacement), 4) == null, "S6b closed final counters " + replacement); }
            foreach (string lexeme in new[] { "-1", "-0", "01", "1.0", "1e0", "\"7\"", "4398046511105" })
            { Check(ParseSummary(final.Replace("\"disk_bytes\":4000", "\"disk_bytes\":" + lexeme), 4) == null, "S6b canonical counter " + lexeme); }
            foreach (string phase in new[] { "REFUSED", "EXISTING", "INTERRUPTED" })
            {
                string text = phase == "REFUSED" ? refused : SeriesSummaryJson(phase, null, phase == "EXISTING" ? 3 : 1, phase == "EXISTING" ? "AUTOPILOT_RUN_EXISTS" : "HARD_STOP_INTERRUPTED");
                Check(ParseSummary(text.Replace("\"counters\":null", "\"counters\":" + counters), phase == "REFUSED" ? 4 : phase == "EXISTING" ? 3 : 1) == null, "S6b nonfinal counters must be null " + phase);
            }
            // Exhaustive closed-code/formal/phase table, no clock or process access.
            foreach (string code in AutopilotRun.SUMMARY_CODES)
            foreach (string phase in new[] { "FINAL", "REFUSED" })
            foreach (string formal in new[] { "PASS", "NOT_CONFIGURED", "UNVERIFIED", "CHANGED" })
            foreach (bool reusable in new[] { false, true })
            {
                string text = SeriesSummaryJson(phase, "DEFER", 4, code).Replace("\"status\":\"PASS\"", "\"status\":\"" + formal + "\"");
                if (reusable) { text = text.Replace("\"run_reusable\":false", "\"run_reusable\":true"); }
                AutopilotRun.Session s = new AutopilotRun.Session { Finished = true, ExitCode = 4, Outcome = ParseSummary(text, 4) };
                bool expected = (code == "TOOLS_RUNNING" || code == "NO_OBSERVATION_OWNER_ACTIVE") &&
                    (formal == "PASS" || formal == "NOT_CONFIGURED") && (phase == "FINAL" ? !reusable : reusable);
                Check(AutopilotRun.CanRetry(s) == expected, "S6b retry table " + code + phase + formal + reusable);
            }
            foreach (KeyValuePair<string, int> terminal in AutopilotRun.TERMINAL_EXITS)
            {
                AutopilotRun.Session s = new AutopilotRun.Session { Finished = true, ExitCode = terminal.Value,
                    Outcome = ParseSummary(SeriesSummaryJson("FINAL", terminal.Key, terminal.Value, "TOOLS_RUNNING"), terminal.Value) };
                Check(AutopilotRun.CanRetry(s) == (terminal.Key == "DEFER"), "S6b terminal table " + terminal.Key);
            }
            AutopilotRun.Session first = AutopilotRun.NewSession(Path.Combine(root, "series"), "target", "downloads", DateTime.UtcNow);
            first.SeriesSpent = AutopilotRun.Spend.Zero;
            string legacy = "autopilot --run " + CommandLine.Quote(first.RunDir) + " --downloads \"downloads\" --target-mo2 \"target\" --trial " +
                CommandLine.Quote(first.Label) + " --report " + CommandLine.Quote(first.SummaryPath);
            string zeros = " --series-spent-network-requests 0 --series-spent-network-bytes 0 --series-spent-nexus-requests 0 --series-spent-disk-bytes 0";
            Check(AutopilotRun.Arguments(first) == legacy + zeros, "S6b first argv exact zero spend");
            first.Finished = true; first.ExitCode = 4; first.Outcome = ParseSummary(final, 4);
            object ticket = new object();
            AutopilotSeries series = new AutopilotSeries(ticket, first);
            Check(series.Account(first), "S6b finalized counters accepted");
            Check(!series.Account(first), "S6b cannot account a member twice");
            Check(Is(series.Total, 1, 20, 300, 4000), "S6b first member's counters are the total");
            string second = final.Replace(counters, "{\"network_requests\":5,\"network_bytes\":60,\"nexus_requests\":700,\"disk_bytes\":8000}");
            for (int k = 2; k <= 5; k++)
            {
                AutopilotRun.Session next = series.Next(Path.Combine(root, "series"), DateTime.UtcNow);
                Check(next != null && series.Runs == k && next.Target == first.Target && next.Downloads == first.Downloads && next.RunId != first.RunId,
                      "S6b every dispatch counted with pinned inputs " + k);
                bool added = k > 2;  // the second member's counters join the total from the third dispatch on
                Check(added ? Is(next.SeriesSpent, 6, 80, 1000, 12000) : Is(next.SeriesSpent, 1, 20, 300, 4000), "S6b dispatch spend is the exact sum of earlier counters " + k);
                string expectedArgv = "autopilot --run " + CommandLine.Quote(next.RunDir) + " --downloads \"downloads\" --target-mo2 \"target\" --trial " +
                    CommandLine.Quote(next.Label) + " --report " + CommandLine.Quote(next.SummaryPath) + (added ? SpendArgv(6, 80, 1000, 12000) : SpendArgv(1, 20, 300, 4000));
                Check(AutopilotRun.Arguments(next) == expectedArgv, "S6b automatic argv exact cumulative spend " + k);
                next.Finished = true; next.ExitCode = 4; next.Outcome = ParseSummary(k == 2 ? second : refused, 4);
                Check(series.Account(next), "S6b member accounted " + k);
            }
            Check(series.Next(root, DateTime.UtcNow) == null && series.Runs == 5, "S6b five-run cap includes refused dispatches");
            AutopilotSeries failed = new AutopilotSeries(ticket, first);
            Check(failed.Account(first), "S6b other window series has its own user budget");
            AutopilotRun.Session unsent = failed.Next(root, DateTime.UtcNow);
            Check(failed.Runs == 2 && unsent != null && !failed.Account(unsent) && failed.Next(root, DateTime.UtcNow) == null,
                  "S6b failed dispatch counted and cannot re-wait");
            foreach (bool orphan in new[] { false, true })
            foreach (int exit in new[] { -1, 0, 1, 2, 3, 4, 5 })
            {
                first.Orphan = orphan; first.ExitCode = exit;
                Check(AutopilotRun.CanRetry(first) == (!orphan && exit == 4), "S6b observed exit required " + orphan + exit);
            }
            first.Orphan = false; first.ExitCode = 4; first.Finished = false;
            Check(!AutopilotRun.CanRetry(first), "S6b unfinished member cannot retry");
            Check(Throws(() => new AutopilotRun.Spend(-1, 0, 0, 0)) && Throws(() => new AutopilotRun.Spend(0, 0, 0, (1L << 42) + 1)), "S6b spent arithmetic bounds");
            Check(Throws(() => new AutopilotRun.Spend(1L << 42, 0, 0, 0).Add(new AutopilotRun.Spend(1, 0, 0, 0))), "S6b addition never wraps or widens");
            Check(new AutopilotRun.Spend(1, 2, 3, 4).Add(new AutopilotRun.Spend(4, 3, 2, 1)).DiskBytes == 5, "S6b componentwise addition");
            Check(Is(new AutopilotRun.Spend(1, 2, 3, 4).Add(new AutopilotRun.Spend(40, 300, 2000, 10000)), 41, 302, 2003, 10004) &&
                  Is(new AutopilotRun.Spend(40, 300, 2000, 10000).Add(new AutopilotRun.Spend(1, 2, 3, 4)), 41, 302, 2003, 10004), "S6b asymmetric addition keeps every component");
            TimeSpan? quiet;
            Check(AutopilotRun.Wait(TimeSpan.Zero, null, false, out quiet) == AutopilotRun.WaitResult.Wait && quiet == TimeSpan.Zero, "S6b first quiet observation does not start");
            Check(AutopilotRun.Wait(TimeSpan.FromSeconds(119), quiet, false, out quiet) == AutopilotRun.WaitResult.Wait, "S6b before two minutes");
            Check(AutopilotRun.Wait(TimeSpan.FromSeconds(120), quiet, false, out quiet) == AutopilotRun.WaitResult.Start, "S6b two quiet minutes");
            Check(AutopilotRun.Wait(TimeSpan.FromSeconds(121), quiet, true, out quiet) == AutopilotRun.WaitResult.Wait && quiet == null, "S6b activity resets quiet duration");
            Check(AutopilotRun.Wait(TimeSpan.FromHours(6), TimeSpan.Zero, false, out quiet) == AutopilotRun.WaitResult.End, "S6b six-hour expiry never starts");
            Check(AutopilotRun.Wait(TimeSpan.Zero, null, null, out quiet) == AutopilotRun.WaitResult.End, "S6b observation failure ends");
            Check(AutopilotRun.Wait(TimeSpan.FromSeconds(-1), null, false, out quiet) == AutopilotRun.WaitResult.End, "S6b negative monotonic interval ends");
            foreach (string name in new[] { "modorganizer", "SKYRIMSE", "skse64_loader", "Pandora Behaviour Engine+", "PGPatcher", "SSEEdit64", "DynDOLODx64", "TexGenx64" })
            { Check(AutopilotRun.Guarded(new[] { name }), "S6b guarded process " + name); }
            Check(!AutopilotRun.Guarded(new[] { "python", "Pandora Behaviour Engine", "XSSEEdit", "otherSSEEdit" }), "S6b only glob wildcards, plus is literal");
            Check(Throws(() => AutopilotRun.Guarded(null)) && Throws(() => AutopilotRun.Guarded(new string[] { null })), "S6b invalid observation refuses");
            // The exhaustion refusal: a counter bound with limit 0 is the only reusable CAP_REACHED, and it never retries.
            foreach (string bound in AutopilotRun.SUMMARY_COUNTERS)
            {
                Dictionary<string, object> exhausted = ParseSummary(ExhaustedJson(bound, "0", true, false), 3);
                Check(exhausted != null && Json.Str(AutopilotRun.Object(exhausted, "details"), "bound") == bound && (bool)exhausted["run_reusable"], "S6b exhaustion refusal accepted " + bound);
                Check(!AutopilotRun.CanRetry(new AutopilotRun.Session { Finished = true, ExitCode = 3, Outcome = exhausted }), "S6b exhaustion ends the series " + bound);
            }
            Check(ParseSummary(ExhaustedJson("attempts", "0", true, false), 3) == null, "S6b reusable CAP_REACHED outside the counters refused");
            Check(ParseSummary(ExhaustedJson("disk_bytes", "1", true, false), 3) == null && ParseSummary(ExhaustedJson("disk_bytes", "10", true, false), 3) == null, "S6b reusable CAP_REACHED with a limit above zero refused");
            Check(ParseSummary(ExhaustedJson("disk_bytes", "0", true, true), 3) == null, "S6b a finalized summary is never reusable");
            Check(ParseSummary(ExhaustedJson("disk_bytes", "00", true, false), 3) == null && ParseSummary(ExhaustedJson("disk_bytes", "0.0", true, false), 3) == null, "S6b exhaustion limit is canonical");
            Check(ParseSummary(SeriesSummaryJson("REFUSED", "FAIL", 1, "CAP_REACHED").Replace("{\"bound\":\"attempts\",\"limit\":10}", "{\"bound\":\"disk_bytes\",\"limit\":0}")
                .Replace("\"run_reusable\":false", "\"run_reusable\":true"), 1) == null, "S6b exhaustion needs terminal CAP_REACHED");
            // A disk remainder below the minimal reservation: a guarded, non-reusable refusal that also ends the series.
            Dictionary<string, object> small = ParseSummary(ExhaustedJson("disk_bytes", "1000000", false, false), 3);
            Check(small != null && !(bool)small["run_reusable"] && !AutopilotRun.CanRetry(new AutopilotRun.Session { Finished = true, ExitCode = 3, Outcome = small }), "S6b small disk remainder refusal ends the series");
            if (goldens != null)
            {
                foreach (KeyValuePair<string, int> golden in new Dictionary<string, int> { { "FINAL", 4 }, { "FINAL-AUDITED", 0 }, { "REFUSED", 4 }, { "EXHAUSTED", 3 } })
                {
                    Dictionary<string, object> d = AutopilotRun.ParseSummary(File.ReadAllBytes(Path.Combine(goldens, "autopilot-summary-v3-" + golden.Key + ".json")), golden.Value);
                    Check(d != null, "S6b v3 canonical golden " + golden.Key);
                    AutopilotRun.Spend counted;
                    if (golden.Key.StartsWith("FINAL", StringComparison.Ordinal))
                    { Check(AutopilotRun.Spend.TryRead(AutopilotRun.Object(d, "counters"), out counted) && Is(counted, 1, 20, 300, 4000), "S6b v3 golden counters are the distinct per-component values " + golden.Key); }
                    else if (d != null) { Check(d["counters"] == null && (bool)d["run_reusable"], "S6b v3 refusal golden reusable with null counters " + golden.Key); }
                }
                Dictionary<string, object> exhaustedGolden = AutopilotRun.ParseSummary(File.ReadAllBytes(Path.Combine(goldens, "autopilot-summary-v3-EXHAUSTED.json")), 3);
                Check(exhaustedGolden != null && Json.Str(AutopilotRun.Object(exhaustedGolden, "details"), "bound") == "nexus_requests" &&
                      !AutopilotRun.CanRetry(new AutopilotRun.Session { Finished = true, ExitCode = 3, Outcome = exhaustedGolden }), "S6b exhausted golden parses and never retries");
                Check(AutopilotRun.ParseSummary(File.ReadAllBytes(Path.Combine(goldens, "autopilot-summary-v3-FINAL-AUDITED.json")), 4) == null, "S6b a golden's exit must match");
            }
        }

        static string SeriesSummaryJson(string phase, string terminal, int exit, string code)
        {
            return LegacySummaryJson(phase, terminal, exit, code).Replace("modops.autopilot-summary.v2", "modops.autopilot-summary.v3").Replace("\"details\":",
                "\"counters\":" + (phase == "FINAL" ? "{\"network_requests\":1,\"network_bytes\":20,\"nexus_requests\":300,\"disk_bytes\":4000}" : "null") + ",\"details\":");
        }

        static string SummaryJson(string phase, string terminal, int exit, string code)
        { return SeriesSummaryJson(phase, terminal, exit, code); }

        // A v2 summary is shown only for a session that carries no SeriesSpent; a series member never reads it.
        static void AutopilotLegacySessions(string root)
        {
            string v2 = LegacySummaryJson("FINAL", "TRIAL_INSTALLED_AUDITED", 0, "TRIAL_INSTALLED_AUDITED");
            string changed = v2.Replace("\"status\":\"PASS\"", "\"status\":\"CHANGED\"");
            AutopilotRun.Session legacy = AutopilotRun.NewSession(Path.Combine(root, "legacy-data"), root, root, DateTime.UtcNow);
            AutopilotRun.Prepare(legacy); File.WriteAllText(legacy.SummaryPath, changed, new UTF8Encoding(false));
            Dictionary<string, object> shown = AutopilotRun.ReadSummary(legacy, 0);
            Check(shown != null && Json.Str(shown, "schema") == "modops.autopilot-summary.v2" && AutopilotRun.Alarm(shown, 0), "S6b v2 summary of a session without SeriesSpent is shown with its alarm");
            legacy.Finished = true; legacy.ExitCode = 4; legacy.Outcome = AutopilotRun.ReadSummary(legacy, 4);
            Check(legacy.Outcome == null, "S6b v2 exit must equal the observed exit");
            File.WriteAllText(legacy.SummaryPath, LegacySummaryJson("REFUSED", "DEFER", 4, "TOOLS_RUNNING").Replace("\"run_reusable\":false", "\"run_reusable\":true"), new UTF8Encoding(false));
            legacy.Outcome = AutopilotRun.ReadSummary(legacy, 4);
            Check(legacy.Outcome != null && !AutopilotRun.CanRetry(legacy), "S6b a v2 summary never reaches CanRetry");
            legacy.Orphan = true; legacy.ExitCode = 120;
            File.WriteAllText(legacy.SummaryPath, changed.Replace("\"exit\":0", "\"exit\":4").Replace("TRIAL_INSTALLED_AUDITED", "DEFER").Replace("\"code\":\"DEFER\"", "\"code\":\"TOOLS_RUNNING\""), new UTF8Encoding(false));
            Dictionary<string, object> orphan = AutopilotRun.ReadSummary(legacy, 120);
            Check(orphan != null && AutopilotRun.Alarm(orphan, 4), "S6b a restored pre-S6b orphan keeps its safety alarm");
            File.WriteAllText(legacy.SummaryPath, SeriesSummaryJson("FINAL", "DEFER", 4, "TOOLS_RUNNING"), new UTF8Encoding(false));
            Check(AutopilotRun.ReadSummary(legacy, 120) != null, "S6b a restored orphan of a flagged run still reads its v3 summary");
            legacy.Orphan = false; legacy.SeriesSpent = AutopilotRun.Spend.Zero;
            File.WriteAllText(legacy.SummaryPath, changed, new UTF8Encoding(false));
            Check(AutopilotRun.ReadSummary(legacy, 0) == null, "S6b a series member never reads a v2 summary");
            legacy.Orphan = true; legacy.SeriesSpent = null;
            Check(AutopilotRun.ReadSummary(legacy, 120) != null, "S6b the same file is read once the session carries no SeriesSpent");
            // CanRetry itself requires v3: a retryable v3 outcome whose only change is the schema must stop the series.
            foreach (bool final in new[] { false, true })
            {
                string json = SeriesSummaryJson(final ? "FINAL" : "REFUSED", "DEFER", 4, "TOOLS_RUNNING");
                if (!final) { json = json.Replace("\"run_reusable\":false", "\"run_reusable\":true"); }
                Dictionary<string, object> retryable = ParseSummary(json, 4);
                Check(retryable != null && AutopilotRun.CanRetry(new AutopilotRun.Session { Finished = true, ExitCode = 4, Outcome = retryable }), "S6b retryable v3 outcome retries " + (final ? "FINAL" : "REFUSED"));
                foreach (string schema in new[] { "modops.autopilot-summary.v2", "modops.autopilot-summary.v9" })
                {
                    Dictionary<string, object> other = ParseSummary(json, 4);
                    other["schema"] = schema;
                    Check(!AutopilotRun.CanRetry(new AutopilotRun.Session { Finished = true, ExitCode = 4, Outcome = other }), "S6b CanRetry requires the v3 schema " + schema + (final ? " FINAL" : " REFUSED"));
                }
            }
        }

        static void AutopilotSummaries(string root, string goldens)
        {
            AutopilotSeriesChecks(root, goldens);
            string valid = SummaryJson("FINAL", "TRIAL_INSTALLED_AUDITED", 0, "TRIAL_INSTALLED_AUDITED");
            Check(ParseSummary(valid, 0) != null, "exact summary v3 accepted");
            Check(ParseSummary(valid, 3) == null, "summary exit must equal actual process exit");
            List<string> bad = new List<string> {
                valid.Replace("\"schema\":", "\"extra\":null,\"schema\":"), valid.Replace("\"runtime\":\"NOT_RUN\",", ""),
                valid.Replace("\"exit\":0", "\"exit\":0,\"exit\":0"), valid.Replace("\"exit\":0", "\"exit\":0.0"),
                valid.Replace("\"exit\":0", "\"exit\":false"), valid.Replace("\"exit\":0", "\"exit\":\"0\""),
                valid.Replace("modops.autopilot-summary.v3", "modops.autopilot-summary.v1"), valid.Replace(AutopilotRun.HONESTY, "audited"),
                valid.Replace("NOT_RUN", "PASS"), valid.Replace("\"phase\":\"FINAL\"", "\"phase\":\"UNKNOWN\""),
                valid.Replace("\"code\":\"TRIAL_INSTALLED_AUDITED\"", "\"code\":\"UNKNOWN\""),
                valid.Replace("\"terminal\":\"TRIAL_INSTALLED_AUDITED\"", "\"terminal\":\"DEFER\""),
                valid.Replace("\"terminal\":\"TRIAL_INSTALLED_AUDITED\"", "\"terminal\":null"),
                valid.Replace("\"recorded_terminal\":null", "\"recorded_terminal\":\"DEFER\""),
                valid.Replace("\"finalized\":true", "\"finalized\":false"), valid.Replace("\"finalized\":true", "\"finalized\":1"),
                valid.Replace("\"run_reusable\":false", "\"run_reusable\":true"), valid.Replace("\"run_reusable\":false", "\"run_reusable\":null"),
                valid.Replace("\"details\":null", "\"details\":{}"), valid.Replace("\"status\":\"PASS\"", "\"status\":\"UNKNOWN\""),
                valid.Replace("\"status\":\"PASS\"", "\"status\":\"PASS\",\"extra\":0"), valid.Replace("{\"status\":\"PASS\"}", "false"),
                valid.Replace("\"formal_baseline_source\":\"checkout\"", "\"formal_baseline_source\":\"elsewhere\""),
                "\ufeff" + valid, valid + new string(' ', 4097), valid.Replace("\"phase\":\"FINAL\"", "\"phase\":true") };
            for (int i = 0; i < bad.Count; i++) { Check(ParseSummary(bad[i], 0) == null, "summary negative " + i); }
            string refused = SummaryJson("REFUSED", "DEFER", 4, "STAGE_DEFER");
            Check(ParseSummary(refused.Replace("\"run_reusable\":false", "\"run_reusable\":true"), 4) != null, "clean refused DEFER may be reusable (information only)");
            foreach (string code in new[] { "AUTOPILOT_RUN_LOCKED", "FORMAL_SAVE_CHANGED", "FORMAL_SAVE_PROTECTION_FAILED", "AUTOPILOT_FILE_CHANGED", "AUTOPILOT_INTENT_AMBIGUOUS" })
            { Check(ParseSummary(refused.Replace("STAGE_DEFER", code).Replace("\"run_reusable\":false", "\"run_reusable\":true"), 4) == null, "safety/run-lock refusal cannot be reusable: " + code); }
            Check(ParseSummary(SummaryJson("REFUSED", "FAIL", 1, "FAIL").Replace("\"run_reusable\":false", "\"run_reusable\":true"), 1) == null, "other refused terminal cannot be reusable");
            string existing = SummaryJson("EXISTING", null, 3, "AUTOPILOT_RUN_EXISTS"), interrupted = SummaryJson("INTERRUPTED", null, 1, "HARD_STOP_INTERRUPTED");
            foreach (string text in new[] { existing.Replace("\"terminal\":null", "\"terminal\":\"DEFER\""), existing.Replace("\"recorded_terminal\":\"DEFER\"", "\"recorded_terminal\":null"), existing.Replace("AUTOPILOT_RUN_EXISTS", "DEFER"), existing.Replace("\"exit\":3", "\"exit\":4") })
            { Check(ParseSummary(text, 3) == null, "existing summary invariants"); }
            foreach (string text in new[] { interrupted.Replace("HARD_STOP_INTERRUPTED", "HARD_STOP"), interrupted.Replace("\"recorded_terminal\":\"HARD_STOP\"", "\"recorded_terminal\":\"DEFER\""), interrupted.Replace("\"exit\":1", "\"exit\":3"), interrupted.Replace("\"terminal\":null", "\"terminal\":\"HARD_STOP\"") })
            { Check(ParseSummary(text, 1) == null, "interrupted summary invariants"); }
            string refusal;
            Check(AutopilotRun.ParseSummary(Encoding.UTF8.GetBytes(existing.Replace("\"exit\":3", "\"exit\":4")), 4, out refusal) == null && refusal == "EXISTING_EXIT", "R3 A26 EXISTING phase exit refusal");
            Check(AutopilotRun.ParseSummary(Encoding.UTF8.GetBytes(interrupted.Replace("\"exit\":1", "\"exit\":3")), 3, out refusal) == null && refusal == "INTERRUPTED_EXIT", "R3 A26 INTERRUPTED phase exit refusal");
            string cap = SummaryJson("FINAL", "CAP_REACHED", 3, "CAP_REACHED");
            foreach (string text in new[] { cap.Replace("{\"bound\":\"attempts\",\"limit\":10}", "null"), cap.Replace("\"attempts\"", "\"unknown\""), cap.Replace("\"limit\":10", "\"limit\":-1"), cap.Replace("\"limit\":10", "\"limit\":1.0"), cap.Replace("\"limit\":10", "\"limit\":true"), cap.Replace("\"limit\":10", "\"limit\":10,\"extra\":0"), cap.Replace(",\"limit\":10", "") })
            { Check(ParseSummary(text, 3) == null, "closed cap fields"); }
            foreach (string lexeme in new[] { "-0", "00", "01", "+0", "0e0", "0E0" })
            {
                Check(ParseSummary(valid.Replace("\"exit\":0", "\"exit\":" + lexeme), 0) == null, "R3 A27 canonical exit refuses " + lexeme);
                Check(ParseSummary(cap.Replace("\"limit\":10", "\"limit\":" + lexeme), 3) == null, "R3 A27 canonical limit refuses " + lexeme);
            }
            foreach (string formal in AutopilotRun.FORMAL_STATUSES) { Check(ParseSummary(valid.Replace("\"status\":\"PASS\"", "\"status\":\"" + formal + "\""), 0) != null, "formal status accepted: " + formal); }
            foreach (string source in new[] { "\"checkout\"", "\"known_folder\"", "\"environment\"", "\"none\"", "null" })
            { Check(ParseSummary(valid.Replace("\"formal_baseline_source\":\"checkout\"", "\"formal_baseline_source\":" + source), 0) != null, "closed baseline source: " + source); }
            Check(ParseSummary(valid.Replace("{\"status\":\"PASS\"}", "null"), 0) != null, "no formal observation allowed");
            AutopilotRun.Session s = AutopilotRun.NewSession(Path.Combine(root, "summary-data"), root, root, DateTime.UtcNow);
            AutopilotRun.Prepare(s); File.WriteAllText(s.SummaryPath, valid, new UTF8Encoding(false));
            Check(AutopilotRun.ReadSummary(s, 0) != null && AutopilotRun.ReadSummary(s, 4) == null, "reads only session summary with actual exit");
            s.Orphan = true;
            Check(AutopilotRun.ReadSummary(s, 1) != null && AutopilotRun.ReadSummary(s, -1) != null && AutopilotRun.ReadSummary(s, 120) != null, "R3 A5 orphan accepts bound valid summary despite lost stdout exit");
            File.WriteAllText(s.SummaryPath, valid.Replace("\"exit\":0", "\"exit\":77"));
            Check(AutopilotRun.ReadSummary(s, 77) == null, "R3 A5 orphan summary exit must belong to terminal values");
            File.WriteAllText(s.SummaryPath, valid.Replace("NOT_RUN", "PASS"));
            Check(AutopilotRun.ReadSummary(s, 1) == null, "R3 A5 orphan retains other summary rules");
            File.WriteAllText(s.SummaryPath, valid);
            AutopilotLegacySessions(root);
            s.Outcome = ParseSummary(valid, 0);
            AutopilotRun.Session snapshot = s.Snapshot();
            snapshot.RunId = "changed"; snapshot.Outcome["code"] = "changed";
            AutopilotRun.Object(snapshot.Outcome, "formal_saves")["status"] = "changed";
            Check(s.RunId != snapshot.RunId && Json.Str(s.Outcome, "code") == "TRIAL_INSTALLED_AUDITED" && AutopilotRun.FormalStatus(s.Outcome) == "PASS", "R3 A6 page snapshot cannot mutate host session or nested outcome");
            s.SummaryAbsent = false;
            Check(AutopilotRun.ReadSummary(s, 1) == null, "R3 A5 orphan still requires pre-start absence");
            s.Orphan = false;
            Check(AutopilotRun.ReadSummary(s, 0) == null, "summary not absent before dispatch is refused"); s.SummaryAbsent = true;
            File.WriteAllText(s.SummaryPath, valid + new string(' ', 4097)); Check(AutopilotRun.ReadSummary(s, 0) == null, "oversize file refused before unbounded allocation");
            File.Delete(s.SummaryPath); Directory.CreateDirectory(s.SummaryPath); Check(AutopilotRun.ReadSummary(s, 0) == null, "summary directory is not a plain file");
            bool old = Lang.English;
            foreach (bool english in new[] { true, false })
            {
                Lang.English = english;
                foreach (KeyValuePair<string, int> terminal in AutopilotRun.TERMINAL_EXITS)
                {
                    Dictionary<string, object> d = ParseSummary(SummaryJson("FINAL", terminal.Key, terminal.Value, terminal.Key), terminal.Value);
                    string text = AutopilotRun.ResultText(d, terminal.Value);
                    Check(text.Contains(Lang.T("ap.result." + terminal.Key)), "R3 A8 exact terminal wording key " + terminal.Key);
                    Check(d != null && !text.Contains("ap.") && !text.Contains("up to date") && !text.Contains("success") && !text.Contains("已是最新"), "honest terminal wording " + terminal.Key);
                }
                AutopilotRun.Session orphanResult = new AutopilotRun.Session { Orphan = true, ExitCode = 120, Outcome = ParseSummary(valid, 0) };
                Check(AutopilotRun.ResultText(orphanResult) == Lang.T("ap.orphan.result") + "\n" + AutopilotRun.ResultText(orphanResult.Outcome, 0), "R3 A5 orphan result states its summary provenance");
                orphanResult.Outcome = null;
                Check(AutopilotRun.ResultText(orphanResult) == Lang.T("ap.orphan.noresult"), "R3 A20 unobserved orphan exit is not a crash claim");
                Check(!AutopilotRun.ResultText(null, 5).Contains("()"), "R3 A11/A22 no empty rollback parentheses");
                Dictionary<string, object> missingFormal = ParseSummary(SummaryJson("REFUSED", "HARD_STOP", 1, "AUTOPILOT_FILE_CHANGED").Replace("{\"status\":\"PASS\"}", "null"), 1);
                Check(AutopilotRun.ResultText(missingFormal, 1) == Lang.F("ap.safety", "AUTOPILOT_FILE_CHANGED", AutopilotRun.FormalText("UNVERIFIED")), "R3 A11/A22 missing formal status is localized unverified");
                Check(AutopilotRun.FormalText("UNVERIFIED") == (english ? "Formal saves: not verified" : "正式存檔：未驗證"), "R3 A16 unverified line names formal saves");
                string audited = AutopilotRun.ResultText(ParseSummary(valid, 0), 0);
                foreach (string clause in english ? new[] { "not a human review", "not runtime QA", "not FINAL_ACCEPT", "quality unassessed" } : new[] { "不是人工審查", "不是執行期 QA", "不是最終驗收（FINAL_ACCEPT）", "品質未評估" })
                { Check(audited.Contains(clause), "exit zero honesty clause: " + clause); }
                foreach (int exit in new[] { 0, 1, 2, 3, 4, 5, -1, 77 })
                {
                    string noSummary = AutopilotRun.ResultText(null, exit);
                    string expected = exit == 5 ? Lang.T("ap.result.ROLLBACK_FAILED") : exit >= 0 && exit <= 4 ? Lang.T("ap.exit." + exit) : Lang.F("ap.exit.other", exit);
                    Check(noSummary.Contains(expected) && noSummary.Contains(Lang.T("ap.noresult")), "R3 A8 exact no-summary wording " + exit);
                    Check(!noSummary.Contains("ap.") && noSummary != audited, "no-summary exit wording " + exit);
                }
                Check(AutopilotRun.ResultText(ParseSummary(existing, 3), 3) == Lang.F("ap.earlier", "DEFER") && AutopilotRun.ResultText(ParseSummary(interrupted, 1), 1) == Lang.F("ap.earlier", "HARD_STOP"), "existing/interrupted label earlier terminal");
                Check(AutopilotRun.ResultText(ParseSummary(refused.Replace("STAGE_DEFER", "AUTOPILOT_TARGET_LOCKED"), 4), 4).Contains(Lang.T("ap.lock")), "R3 A8 lock wording precedes DEFER");
                Check(AutopilotRun.ResultText(ParseSummary(refused, 4), 4).Contains(Lang.T("ap.result.DEFER")), "R3 A8 stage defer wording");
                foreach (string phase in new[] { "FINAL", "REFUSED" })
                { Check(AutopilotRun.ResultText(ParseSummary(SummaryJson(phase, "ROLLBACK_FAILED", 5, "AUTOPILOT_SAFETY_FACT"), 5), 5).Contains(Lang.T("ap.result.ROLLBACK_FAILED")), "R3 A8 rollback precedence " + phase); }
                Check(AutopilotRun.ResultText(ParseSummary(cap, 3), 3).Contains("attempts") && AutopilotRun.ResultText(ParseSummary(cap, 3), 3).Contains("10"), "cap bound and limit disclosed");
                foreach (string code in AutopilotRun.SAFETY)
                {
                    Dictionary<string, object> d = ParseSummary(refused.Replace("STAGE_DEFER", code), 4);
                    Check(AutopilotRun.Alarm(d, 4) && AutopilotRun.ResultText(d, 4) == Lang.F("ap.safety", code, AutopilotRun.FormalText("PASS")), "safety wording precedes DEFER: " + code);
                }
                foreach (string phase in new[] { "FINAL", "REFUSED" })
                foreach (string formal in new[] { "PASS", "UNVERIFIED" })
                {
                    Dictionary<string, object> fact = ParseSummary(SummaryJson(phase, "HARD_STOP", 1, "AUTOPILOT_SAFETY_FACT").Replace("\"status\":\"PASS\"", "\"status\":\"" + formal + "\""), 1);
                    Check(fact != null && AutopilotRun.Alarm(fact, 1) && AutopilotRun.ResultText(fact, 1) == Lang.F("ap.safety", "AUTOPILOT_SAFETY_FACT", AutopilotRun.FormalText(formal)), "R3 A7 in-run safety alarm and wording " + phase + "/" + formal);
                }
                foreach (string code in AutopilotRun.SAFETY)
                {
                    Dictionary<string, object> detail = ParseSummary(refused, 4);
                    detail["details"] = new Dictionary<string, object> { { "code", code } };
                    Check(AutopilotRun.Alarm(detail, 4) && AutopilotRun.ResultText(detail, 4) == Lang.F("ap.safety", code, AutopilotRun.FormalText("PASS")), "R3 A7 details safety alarm " + code);
                }
                Dictionary<string, object> changed = ParseSummary(valid.Replace("\"status\":\"PASS\"", "\"status\":\"CHANGED\""), 0);
                Check(AutopilotRun.Alarm(changed, 0) && AutopilotRun.ResultText(changed, 0) == Lang.F("ap.safety", "TRIAL_INSTALLED_AUDITED", AutopilotRun.FormalText("CHANGED")), "CHANGED overrides audited wording");
                Check(AutopilotRun.Alarm(null, 5) && AutopilotRun.Alarm(ParseSummary(SummaryJson("REFUSED", "ROLLBACK_FAILED", 5, "AUTOPILOT_SAFETY_FACT"), 5), 5), "rollback alarm with or without summary in REFUSED phase");
                foreach (string status in AutopilotRun.FORMAL_STATUSES) { Check(!AutopilotRun.FormalText(status).StartsWith("ap."), "formal status wording: " + status); }
            }
            Lang.English = old;
            foreach (bool english in new[] { true, false })
            {
                bool previous = Lang.English; Lang.English = english;
                AutopilotRun.Session waiting = new AutopilotRun.Session { Finished = true, ExitCode = 4, SeriesNext = true,
                    Outcome = ParseSummary(SeriesSummaryJson("REFUSED", "DEFER", 4, "TOOLS_RUNNING").Replace("\"run_reusable\":false", "\"run_reusable\":true"), 4) };
                string waitText = AutopilotRun.ResultText(waiting);
                Check(waitText.Contains(Lang.T("ap.result.DEFER.series")) && !waitText.Contains(Lang.T("ap.result.DEFER")), "S6b waiting series says the series starts the next run");
                waiting.SeriesNext = false;
                Check(AutopilotRun.ResultText(waiting).Contains(Lang.T("ap.result.DEFER")) && !AutopilotRun.ResultText(waiting).Contains(Lang.T("ap.result.DEFER.series")), "S6b a finished series keeps the start-a-new-run wording");
                foreach (string key in new[] { "ap.result.DEFER.series", "ap.source.series", "ap.series.ended" })
                { Check(!Lang.T(key).StartsWith("ap."), "S6b series wording exists in " + (english ? "English " : "Chinese ") + key); }
                Check(!Lang.T("ap.source.series").StartsWith("ap.") && Lang.T("ap.source.series") != Lang.T("ap.source") && !Lang.T("ap.source.series").Contains("still start"), "S6b series source wording");
                Lang.English = previous;
            }
            Check(goldens != null, "golden folder supplied");
            if (goldens != null)
            {
                foreach (string phase in new[] { "FINAL", "REFUSED", "EXISTING", "INTERRUPTED" })
                {
                    int exit = phase == "FINAL" ? 0 : phase == "REFUSED" ? 4 : phase == "EXISTING" ? 3 : 1;
                    byte[] golden = File.ReadAllBytes(Path.Combine(goldens, "autopilot-summary-" + phase + ".json"));
                    Check(AutopilotRun.ParseSummary(golden, exit) == null, "S6b rejects legacy v2 golden for series " + phase);
                    Check(AutopilotRun.ParseLegacySummary(golden, exit) != null, "Python canonical golden phase " + phase);
                    Check(AutopilotRun.ParseLegacySummary(golden, exit == 0 ? 3 : 0) == null, "legacy golden exit must equal the observed exit " + phase);
                }
            }
        }

        static void QaProfile(string root)
        {
            string mo2 = Path.Combine(root, "MO2");
            string main = Path.Combine(mo2, "profiles", "Main");
            Directory.CreateDirectory(Path.Combine(main, "saves"));
            File.WriteAllText(Path.Combine(mo2, "ModOrganizer.exe"), "");
            File.WriteAllText(Path.Combine(main, "modlist.txt"), "+A\r\n");
            File.WriteAllText(Path.Combine(main, "plugins.txt"), "*A.esp\r\n");
            File.WriteAllText(Path.Combine(main, "settings.ini"), "[general]\r\nLocalSaves = false\r\nLocalSettings=true\r\nlocalsaves=false\r\n");
            File.WriteAllText(Path.Combine(main, "savepath.ini"), "[General]\r\nsLocalSavePath=__MAIN" + Path.DirectorySeparatorChar + "\r\n");
            File.WriteAllText(Path.Combine(main, "saves", "formal.ess"), "formal");
            File.WriteAllText(Path.Combine(main, "notes.bin"), "other");

            Check(SkyrimModOps.Settings.IsMo2(mo2), "a folder with ModOrganizer.exe and profiles is an MO2 instance");
            Check(!SkyrimModOps.Settings.IsMo2(root), "a folder without them is not");
            if (System.Diagnostics.Process.GetProcessesByName("ModOrganizer").Length > 0)
            {
                Check(Throws(() => SkyrimModOps.Settings.CreateQaProfile(mo2, "Main")), "no QA profile is created while MO2 runs");
                Console.WriteLine("SKIP the copy checks: MO2 is running on this machine");
                return;
            }
            string made = SkyrimModOps.Settings.CreateQaProfile(mo2, "Main");
            string qa = Path.Combine(mo2, "profiles", made);
            Check(made == "Main - ModOps QA", "the QA profile is named after the main one");
            Check(File.ReadAllText(Path.Combine(qa, "modlist.txt")) == "+A\r\n" && File.Exists(Path.Combine(qa, "plugins.txt")), "lists are copied");
            Check(Directory.Exists(Path.Combine(qa, "saves")) && Directory.GetFiles(Path.Combine(qa, "saves")).Length == 0, "saves are not copied; an empty saves folder exists");
            Check(!File.Exists(Path.Combine(qa, "savepath.ini")), "savepath.ini is not shared");
            Check(!File.Exists(Path.Combine(qa, "notes.bin")), "only .txt and .ini files are copied");
            string settings = File.ReadAllText(Path.Combine(qa, "settings.ini"));
            Check(SkyrimModOps.Settings.UsesLocalSaves(mo2, made) && !settings.Contains("false") && settings.Contains("LocalSettings=true"),
                  "every LocalSaves spelling is replaced by one LocalSaves=true and other settings stay");
            Check(File.ReadAllText(Path.Combine(main, "settings.ini")) == "[general]\r\nLocalSaves = false\r\nLocalSettings=true\r\nlocalsaves=false\r\n", "the main profile is untouched");
            Check(Throws(() => SkyrimModOps.Settings.CreateQaProfile(mo2, "Main")), "an existing QA profile is never replaced");
            Check(Throws(() => SkyrimModOps.Settings.CreateQaProfile(mo2, "Missing")), "a missing main profile is refused");
            Check(SkyrimModOps.Settings.Profiles(mo2).Count == 2, "profiles are listed");
            string trial = SkyrimModOps.Settings.CreateProfileCopy(mo2, "Main", "Main - ModOps Trial");
            Check(SkyrimModOps.Settings.UsesLocalSaves(mo2, trial) && !File.Exists(Path.Combine(mo2, "profiles", trial, "savepath.ini")),
                  "a trial profile is the same safe copy");
            Check(Throws(() => SkyrimModOps.Settings.CreateProfileCopy(mo2, "Main", "bad:name")) && Throws(() => SkyrimModOps.Settings.CreateProfileCopy(mo2, "Main", " ")),
                  "a profile name Windows cannot hold is refused");
        }

        static void Settings(string root)
        {
            string mo2 = Path.Combine(root, "MO2");
            string game = Path.Combine(root, "Game Root");
            Directory.CreateDirectory(Path.Combine(game, "Data"));
            File.WriteAllText(Path.Combine(mo2, "ModOrganizer.ini"), "[General]\r\ngamePath=@ByteArray(" + game.Replace("\\", "\\\\") + ")\r\n");
            Check(SkyrimModOps.Settings.DetectGameData(mo2) == Path.Combine(game, "Data"), "the game Data folder comes from ModOrganizer.ini");
            Check(!SkyrimModOps.Settings.SystemOneOk(root) && !SkyrimModOps.Settings.SystemOneOk(""), "a folder without a models folder is no System One folder");

            string profile = Path.Combine(mo2, "profiles", "Iso");
            Directory.CreateDirectory(profile);
            File.WriteAllText(Path.Combine(profile, "settings.ini"), "[custom]\r\nLocalSaves=true\r\n[General]\r\nLocalSaves=false\r\n");
            Check(!SkyrimModOps.Settings.UsesLocalSaves(mo2, "Iso"), "LocalSaves counts only under [General]");
            File.WriteAllText(Path.Combine(profile, "settings.ini"), "[General]\r\nLocalSaves = true\r\n");
            Check(SkyrimModOps.Settings.UsesLocalSaves(mo2, "Iso"), "LocalSaves=true under [General] keeps saves local");
            Check(!SkyrimModOps.Settings.UsesLocalSaves(mo2, "Nope"), "a profile without settings.ini does not");
            File.WriteAllText(Path.Combine(profile, "settings.ini"), "[General]\r\nLocalSaves=true\r\nLocalSaves = false\r\n");
            Check(!SkyrimModOps.Settings.UsesLocalSaves(mo2, "Iso"), "a later LocalSaves = false wins, as in MO2");
            File.WriteAllText(Path.Combine(profile, "settings.ini"), "[General]\r\nLocalSaves=True\r\nlocalsaves=false\r\n");
            Check(!SkyrimModOps.Settings.UsesLocalSaves(mo2, "Iso"), "key and value compare case-insensitively, as in PowerShell");
        }

        static void Gemini()
        {
            Check(string.Join(",", GeminiSubscription.Models) == "flash,pro", "only the Flash and Pro aliases are offered");
            Check(Throws(() => GeminiSubscription.Choice("auto")) && Throws(() => GeminiSubscription.Choice("gemini-2.5-pro"))
                  && Throws(() => GeminiSubscription.Choice("flash-lite")) && Throws(() => GeminiSubscription.Choice("")),
                  "the router alias, full model ids and other models are refused");
            Dictionary<string, object> c = GeminiSubscription.Choice("pro");
            Check(Json.Str(c, "base_url") == "gemini-cli:google-account" && Json.Str(c, "provider") == "gemini-subscription" && Json.Str(c, "model") == "pro"
                  && (bool)c["remote"] && !c.ContainsKey("api_key_dpapi"), "the saved choice carries remote consent, never a key");
        }

        static void Claude(string self)
        {
            Dictionary<string, object> s = ClaudeSubscription.ParseStatus("{\"loggedIn\":true,\"authMethod\":\"claude.ai\",\"apiProvider\":\"firstParty\",\"subscriptionType\":\"pro\",\"email\":\"a@b.invalid\"}");
            Check(s != null && s.Count == 4 && !s.ContainsKey("email") && ClaudeSubscription.Problem(s) == null, "a claude.ai Pro sign-in suits the translator and the email is dropped");
            s["subscriptionType"] = "enterprise";
            Check(ClaudeSubscription.Problem(s) == "claude.notsub", "another plan is refused");
            Check(ClaudeSubscription.Problem(ClaudeSubscription.ParseStatus("{\"loggedIn\":true,\"authMethod\":\"console\",\"apiProvider\":\"firstParty\",\"subscriptionType\":\"max\"}")) == "claude.notsub"
                  && ClaudeSubscription.Problem(ClaudeSubscription.ParseStatus("{\"loggedIn\":true,\"authMethod\":\"claude.ai\",\"apiProvider\":\"bedrock\",\"subscriptionType\":\"max\"}")) == "claude.notsub",
                  "an API-key sign-in or another provider is refused");
            Check(ClaudeSubscription.Problem(ClaudeSubscription.ParseStatus("{\"loggedIn\":false}")) == "claude.signin"
                  && ClaudeSubscription.Problem(ClaudeSubscription.ParseStatus("not json")) == "claude.unreadable"
                  && ClaudeSubscription.Problem(ClaudeSubscription.ParseStatus("{\"loggedIn\":\"true\"}")) == "claude.signin", "signed out, unreadable or odd output is refused");

            Check(Throws(() => ClaudeSubscription.Choice("haiku", false, DateTime.UtcNow)), "no subscription choice without the usage-credit statement");
            Check(Throws(() => ClaudeSubscription.Choice("fable", true, DateTime.UtcNow)) && Throws(() => ClaudeSubscription.Choice("opus", true, DateTime.UtcNow))
                  && Throws(() => ClaudeSubscription.Choice("sonnet[1m]", true, DateTime.UtcNow)) && Throws(() => ClaudeSubscription.Choice("claude-fable-5-1", true, DateTime.UtcNow)),
                  "Fable, Opus and 1M-context models are refused");
            Dictionary<string, object> c = ClaudeSubscription.Choice("haiku", true, new DateTime(2026, 9, 28, 1, 2, 3, DateTimeKind.Utc));
            Check(Json.Str(c, "base_url") == "claude-code:subscription" && Json.Str(c, "provider") == "claude-subscription" && (bool)c["remote"]
                  && (bool)c["usage_credits_disabled_attested"] && (bool)c["residual_risk_accepted"] && Json.Str(c, "attested_at") == "2026-09-28T01:02:03Z"
                  && !c.ContainsKey("api_key_dpapi"), "the saved choice carries the statement and remote consent, never a key");

            System.Collections.Hashtable env = new System.Collections.Hashtable { { "ANTHROPIC_API_KEY", "x" }, { "claude_code_use_bedrock", "1" },
                { "CLAUDECODE", "1" }, { "CLAUDE_CODE_ENTRYPOINT", "cli" }, { "ANTHROPIC_MODEL", "" }, { "PATH", "x" } };
            Check(string.Join(",", ClaudeSubscription.Overrides(env).ToArray()) == "ANTHROPIC_API_KEY,claude_code_use_bedrock",
                  "API keys and provider switches are refused; Claude Code's own session variables and empty values are not");

            string problem;
            string saved = Environment.GetEnvironmentVariable("ANTHROPIC_API_KEY");
            Environment.SetEnvironmentVariable("ANTHROPIC_API_KEY", null);
            try
            {
                Dictionary<string, object> st = ClaudeSubscription.ReadStatus(self, out problem);
                Check(problem == null && st.Count == 4 && Json.Str(st, "subscriptionType") == "max" && !st.ContainsKey("email"),
                      "auth status is read in a job and only the four fields are kept");
                Environment.SetEnvironmentVariable("ANTHROPIC_API_KEY", "sk-test");
                Check(ClaudeSubscription.ReadStatus(self, out problem) == null && problem == "claude.env", "an inherited API key stops the check before the CLI runs");
            }
            finally { Environment.SetEnvironmentVariable("ANTHROPIC_API_KEY", saved); }

            Environment.SetEnvironmentVariable("MODOPS_FAKE_AUTH_EXIT", "1");
            try
            {
                Check(ClaudeSubscription.ReadStatus(self, out problem) != null && problem == "claude.signin", "valid fields with a nonzero exit are not a sign-in");
            }
            finally { Environment.SetEnvironmentVariable("MODOPS_FAKE_AUTH_EXIT", null); }

            string root = Path.Combine(Path.GetTempPath(), "modops-claude-tests-" + Guid.NewGuid().ToString("N"));
            string pidFile = Path.Combine(root, "probe.pid");
            string savedDir = ClaudeSubscription.PolicyDir, savedKey = ClaudeSubscription.PolicyKey;
            Directory.CreateDirectory(root);
            try
            {
                ClaudeSubscription.PolicyDir = Path.Combine(root, "ClaudeCode");
                ClaudeSubscription.PolicyKey = @"SOFTWARE\SkyrimModOpsTests\" + Guid.NewGuid().ToString("N");
                Environment.SetEnvironmentVariable("MODOPS_FAKE_AUTH_PID", pidFile);  // would record a start
                Check(ClaudeSubscription.ManagedPolicy().Count == 0, "no policy in the test places");
                foreach (string name in new[] { "managed-settings.json", "managed-settings.d", "managed-mcp.json" })
                {
                    Directory.CreateDirectory(ClaudeSubscription.PolicyDir);
                    if (name.EndsWith(".d")) { Directory.CreateDirectory(Path.Combine(ClaudeSubscription.PolicyDir, name)); }
                    else { File.WriteAllText(Path.Combine(ClaudeSubscription.PolicyDir, name), "{}"); }
                    Check(ClaudeSubscription.ReadStatus(self, out problem) == null && problem == "claude.policy", "a managed " + name + " stops the check before the CLI runs");
                    Directory.Delete(ClaudeSubscription.PolicyDir, true);
                }
                Microsoft.Win32.Registry.CurrentUser.CreateSubKey(ClaudeSubscription.PolicyKey).Dispose();
                try { Check(ClaudeSubscription.ReadStatus(self, out problem) == null && problem == "claude.policy", "a registry policy stops the check"); }
                finally { Microsoft.Win32.Registry.CurrentUser.DeleteSubKeyTree(ClaudeSubscription.PolicyKey); }
                ClaudeSubscription.PolicyDir = root + B + "a<b";  // not Path.Combine: it refuses the name itself
                Check(ClaudeSubscription.ReadStatus(self, out problem) == null && problem == "claude.policy", "a policy place that cannot be checked stops the check");
                Check(!File.Exists(pidFile), "the CLI never started while a policy was present");
                ClaudeSubscription.PolicyDir = Path.Combine(root, "ClaudeCode");

                // Review 2026-09-28: closing the launcher ends a sign-in check that still runs
                string stopped = null;
                System.Threading.Thread probe = new System.Threading.Thread(delegate() { string p; ClaudeSubscription.ReadStatus(self, out p); stopped = p; }) { IsBackground = true };
                probe.Start();
                int pid = WaitPid(pidFile);
                ClaudeSubscription.StopProbes();
                Check(pid > 0 && probe.Join(10000) && stopped != null && Gone(pid, 5000), "StopProbes ends a running sign-in check and its process");

                // and a launcher that dies (killed, crashed) takes its sign-in check with it: the job is kill-on-close
                File.Delete(pidFile);
                ProcessStartInfo hostInfo = new ProcessStartInfo(self, "--probe-host") { UseShellExecute = false, CreateNoWindow = true };
                hostInfo.EnvironmentVariables["TMP"] = root;  // the killed launcher cannot remove its empty folder; the test does
                Process host = Process.Start(hostInfo);
                pid = WaitPid(pidFile);
                Check(pid > 0 && !Gone(pid, 0), "the stand-in launcher's sign-in check runs");
                host.Kill();
                host.WaitForExit();
                Check(Gone(pid, 5000), "killing the launcher ends its sign-in check, not orphaning it");
            }
            finally
            {
                Environment.SetEnvironmentVariable("MODOPS_FAKE_AUTH_PID", null);
                ClaudeSubscription.PolicyDir = savedDir; ClaudeSubscription.PolicyKey = savedKey;
                Directory.Delete(root, true);
            }
        }

        // Slice SX2: the launcher on the xor 1.2 sidecar. Synthetic folders and fake child processes only; the real sidecar is never contacted.
        static void SystemOne(string root, string self)
        {
            Func<string, bool> ok = SkyrimModOps.Settings.SystemOneOk;
            Func<string, string[], string> make = delegate(string name, string[] files)
            {
                string dir = Path.Combine(root, "so-" + name);
                string models = Path.Combine(dir, "models");
                Directory.CreateDirectory(models);
                foreach (string f in files) { File.WriteAllText(Path.Combine(models, f), "x"); }
                return dir;
            };
            // ---- SystemOneOk: a models folder with a model and a vision projector
            string noModels = Path.Combine(root, "so-nomodels");
            Directory.CreateDirectory(noModels);
            string modelOnly = make("model-only", new[] { "xor-q4_k_m.gguf" }), projectorOnly = make("projector-only", new[] { "mmproj-F16.gguf" });
            string both = make("both", new[] { "xor-q4_k_m.gguf", "mmproj-F16.gguf" });
            Check(!ok("") && !ok(null), "SystemOneOk: an empty folder name is no System One folder");
            Check(!ok(Path.Combine(root, "so-missing")), "SystemOneOk: a missing folder is not ok");
            Check(!ok(noModels), "SystemOneOk: a folder without a models folder is not ok");
            Check(!ok(make("empty", new string[0])), "SystemOneOk: an empty models folder is not ok");
            Check(!ok(modelOnly), "SystemOneOk: a model without a projector is not ok");
            Check(!ok(projectorOnly), "SystemOneOk: a projector without a model is not ok");
            Check(ok(both), "SystemOneOk: a model and a projector are ok");
            Check(ok(make("case", new[] { "MODEL.GGUF", "MMPROJ-F16.GGUF" })), "SystemOneOk: the names are compared case-insensitively, as Windows does");
            Check(!ok(make("not-gguf", new[] { "model.bin", "mmproj-F16.bin", "model.gguf.part", "notes.txt" })), "SystemOneOk: only *.gguf files count");
            Check(!ok(make("dot", new[] { ".gguf", "mmproj.gguf" })), "SystemOneOk: a file named only .gguf is no model");
            string nested = Path.Combine(root, "so-nested");
            Directory.CreateDirectory(Path.Combine(nested, "models", "inner"));
            File.WriteAllText(Path.Combine(nested, "models", "inner", "model.gguf"), "x");
            File.WriteAllText(Path.Combine(nested, "models", "inner", "mmproj.gguf"), "x");
            Check(!ok(nested), "SystemOneOk: files in a sub-folder of models do not count");
            string fileModels = Path.Combine(root, "so-models-is-a-file");
            Directory.CreateDirectory(fileModels);
            File.WriteAllText(Path.Combine(fileModels, "models"), "x");
            Check(!ok(fileModels), "SystemOneOk: models must be a folder");
            Check(!Throws(() => ok("bad<>|name")) && !ok("bad<>|name"), "SystemOneOk: a name the file system refuses is not ok and never throws");
            bool hasFolder, hasModel, hasProjector;
            SkyrimModOps.Settings.SystemOneParts(modelOnly, out hasFolder, out hasModel, out hasProjector);
            Check(hasFolder && hasModel && !hasProjector, "SystemOneParts: a model without a projector");
            SkyrimModOps.Settings.SystemOneParts(projectorOnly, out hasFolder, out hasModel, out hasProjector);
            Check(hasFolder && !hasModel && hasProjector, "SystemOneParts: a projector without a model");
            SkyrimModOps.Settings.SystemOneParts(noModels, out hasFolder, out hasModel, out hasProjector);
            Check(!hasFolder && !hasModel && !hasProjector, "SystemOneParts: no models folder");

            // ---- the settings keys: both round-trip, an old decider_dir and another unknown key are kept and never read
            string oldRoot = Places.Root;
            bool oldDev = Places.DevMode;
            try
            {
                string dev = Path.Combine(root, "so-dev-checkout");
                Directory.CreateDirectory(Path.Combine(dev, "config"));
                Places.Root = dev; Places.DevMode = true;
                string file = Places.SettingsFile;
                File.WriteAllText(file, "{\"decider_dir\": \"old-decider\", \"extra_key\": \"kept\"}", new UTF8Encoding(false));
                SkyrimModOps.Settings s = SkyrimModOps.Settings.Load();
                Check(!s.Invalid && s.SystemOneDir == "" && s.SystemOneUrl == "", "an old decider_dir is never read as the System One folder");
                s.Mo2Root = Path.Combine(root, "so-mo2");
                s.SystemOneDir = both; s.SystemOneUrl = "http://127.0.0.1:31000";
                s.Save();
                SkyrimModOps.Settings back = SkyrimModOps.Settings.Load();
                Dictionary<string, object> saved = Json.ReadStringObject(file);
                Check(back.SystemOneDir == both && back.SystemOneUrl == "http://127.0.0.1:31000", "the System One folder and URL round-trip");
                Check(saved != null && Json.Str(saved, "system_one_dir") == both && Json.Str(saved, "system_one_url") == "http://127.0.0.1:31000",
                      "under the keys system_one_dir and system_one_url that tools/system_one_client.py reads");
                Check(saved != null && Json.Str(saved, "decider_dir") == "old-decider" && Json.Str(saved, "extra_key") == "kept", "an old decider_dir and another unknown string key stay in the file");
                s.SystemOneUrl = "";
                s.Save();
                saved = Json.ReadStringObject(file);
                Check(SkyrimModOps.Settings.Load().SystemOneUrl == "" && saved != null && !saved.ContainsKey("system_one_url") && Json.Str(saved, "system_one_dir") == both &&
                      Json.Str(saved, "decider_dir") == "old-decider", "an empty URL drops its key (the client's default applies) and nothing else changes");
                File.WriteAllText(file, "{\"decider_dir\": \"D:/AI/system-one/decider-2b-vision\"}", new UTF8Encoding(false));
                Check(SkyrimModOps.Settings.Load().SystemOneDir == "" && !ok(SkyrimModOps.Settings.Load().SystemOneDir), "a settings file with only the old key has no System One folder");
            }
            finally { Places.Root = oldRoot; Places.DevMode = oldDev; }

            // ---- the URL rule mirrored from tools/system_one_client.py (the same table as the client's own tests)
            string[][] accepted = {
                new[] { "http://127.0.0.1:30001", "http://127.0.0.1:30001" }, new[] { "http://127.0.0.1:30001/", "http://127.0.0.1:30001" },
                new[] { "http://[::1]:8080", "http://[::1]:8080" }, new[] { "http://localhost:1", "http://localhost:1" },
                new[] { "http://LocalHost:65535/", "http://localhost:65535" }, new[] { "http://127.0.0.1:00080", "http://127.0.0.1:80" },
                new[] { "HTTP://127.0.0.1:30001", "http://127.0.0.1:30001" }, new[] { "http://[::1]:5/", "http://[::1]:5" }, new[] { "http://LOCALHOST:30001", "http://localhost:30001" } };
            foreach (string[] row in accepted) { Check(SystemOneUrl.Normalize(row[0]) == row[1], "URL accepted and normalised: " + row[0]); }
            string[] refused = {
                "http://127.0.0.1", "https://127.0.0.1:30001", "http://127.0.0.2:30001", "http://0.0.0.0:30001", "http://example.com:30001", "http://127.0.0.1:0",
                "http://127.0.0.1:65536", "http://127.0.0.1:30001/v1", "http://user@127.0.0.1:30001", "http://127.0.0.1:30001?x=1", "http://127.0.0.1:30001#x",
                "http://127.0.0.1.:30001", "http://[::2]:30001", "http://localhost.:30001", "http://localhost.evil.test:30001", "http://192.168.0.5:30001", "",
                " http://127.0.0.1:30001", "http://127.0.0.1:30001 ", "http://127.0.0.1:3000x",
                "http://127.0.0.1:30001\n", "http://127.0.0.1:30001/\n", "\nhttp://127.0.0.1:30001", "http://127.0.0.1:30001//", "http://127.0.0.1:123456",
                "http://127.0.0.1:\u0663\u0660", "http://127.0.0.1:\uFF13\uFF10", "http://localho\u017Ft:30001", "http://LOCALHO\u017Ft:30001", "http://localhost:3000\u0661",
                "http://\u0661\u0662\u0667.0.0.1:30001", "http://127.0.0.1:", "http://:30001", "127.0.0.1:30001",
                "http://" + new string('a', 60) + ":1", "ftp://localhost:21", "htxp://127.0.0.1:30001", "http://localhost:30001:1", null,
                // a trailing NUL: .NET Framework's int.TryParse (NumberStyles.None) accepts trailing NUL characters, so only the explicit ASCII digit loop refuses these
                "http://127.0.0.1:1\u0000", "http://localhost:3000\u0000", "http://[::1]:5\u0000/" };
            foreach (string url in refused) { Check(SystemOneUrl.Normalize(url) == null, "URL refused: " + Show(url)); }
            Check(SystemOneUrl.Normalize(SystemOneUrl.Default) == SystemOneUrl.Default, "the client's default URL passes its own rule");

            // ---- the Settings page's URL field (SystemOneUrl.FromField): blank is the client's default, any other text goes raw through the rule with no trim
            string[] blank = { "", "   ", "\u3000", "\t \u3000\r\n", null };
            foreach (string text in blank) { Check(SystemOneUrl.FromField(text) == "", "FromField: blank text is the empty default: " + Show(text)); }
            string[] untrimmed = { " http://127.0.0.1:30001", "http://127.0.0.1:30001\u3000", "\thttp://127.0.0.1:30001", "http://127.0.0.1:30001 ", "\u3000http://localhost:1\u3000", "http://127.0.0.1:30001\n" };
            foreach (string text in untrimmed) { Check(SystemOneUrl.FromField(text) == null, "FromField: white space around a URL is refused: " + Show(text)); }
            string[][] fields = {
                new[] { "http://127.0.0.1:30001", "http://127.0.0.1:30001" }, new[] { "HTTP://LocalHost:00080/", "http://localhost:80" }, new[] { "http://[::1]:5/", "http://[::1]:5" } };
            foreach (string[] row in fields) { Check(SystemOneUrl.FromField(row[0]) == row[1], "FromField: a valid URL is normalised: " + Show(row[0])); }
            Check(SystemOneUrl.FromField("http://example.com:30001") == null && SystemOneUrl.FromField("http://127.0.0.1:0") == null && SystemOneUrl.FromField("x") == null,
                  "FromField: a text the rule refuses is refused, not blank");

            // ---- the names every child loses from its inherited environment
            string[] removed = { "MODOPS_MO2_ROOT", "MODOPS_GAME_DATA", "MODOPS_BACKUP_DIR", "MODOPS_SYSTEM_ONE_URL", "MODOPS_SYSTEM_ONE_DIR", "MODOPS_DECIDER_DIR",
                                 "MODOPS_DECIDER_PYTHON", "MODOPS_DECIDER_VISION", "MODOPS_LOCAL_SETTINGS", "MODOPS_RULES", "MODOPS_EVIDENCE", "MODOPS_AUTOPILOT_MO2_ROOT" };
            Check(ChildEnvironment.Removed.Length == removed.Length && new HashSet<string>(ChildEnvironment.Removed, StringComparer.Ordinal).SetEquals(removed),
                  "the children lose exactly the path overrides: the System One URL and folder next to the old ones, and the three retired decider names");
            foreach (string name in removed)
            {
                System.Collections.Specialized.StringDictionary env = new ProcessStartInfo().EnvironmentVariables;
                env[name] = "x"; env["MODOPS_PYTHON"] = "keep";
                ChildEnvironment.Scrub(env);
                Check(!env.ContainsKey(name) && env["MODOPS_PYTHON"] == "keep", "Scrub removes " + name + " and nothing else");
            }

            // ---- the observe-once binding: a changed folder or URL refuses, the child gets the captured values
            SkyrimModOps.Settings bound = new SkyrimModOps.Settings { Mo2Root = "M", GameData = "G", SystemOneDir = both, SystemOneUrl = "http://127.0.0.1:31000" };
            Check(!ObserveBinding.SettingsChanged(bound, "M", "G", both, "http://127.0.0.1:31000"), "unchanged settings are no change");
            Check(ObserveBinding.SettingsChanged(bound, "M", "G", both + "-other", "http://127.0.0.1:31000"), "a changed System One folder refuses");
            Check(ObserveBinding.SettingsChanged(bound, "M", "G", both.ToUpperInvariant(), "http://127.0.0.1:31000"), "the folder is compared ordinally, not case-insensitively");
            Check(ObserveBinding.SettingsChanged(bound, "M", "G", both, "http://127.0.0.1:31001"), "a changed System One URL refuses");
            Check(ObserveBinding.SettingsChanged(bound, "M", "G", both, ""), "a URL captured as empty while one is saved refuses");
            bound.SystemOneUrl = "";
            Check(!ObserveBinding.SettingsChanged(bound, "M", "G", both, "") && ObserveBinding.SettingsChanged(bound, "M", "G", both, "http://127.0.0.1:31000"), "an empty saved URL equals only an empty captured URL");
            bound.SystemOneUrl = "http://127.0.0.1:31000";
            Check(ObserveBinding.SettingsChanged(bound, "N", "G", both, "http://127.0.0.1:31000") && ObserveBinding.SettingsChanged(bound, "M", "H", both, "http://127.0.0.1:31000"),
                  "a changed MO2 target or game Data folder still refuses");
            bound.Invalid = true;
            Check(ObserveBinding.SettingsChanged(bound, "M", "G", both, "http://127.0.0.1:31000") && ObserveBinding.SettingsChanged(null, "M", "G", both, ""), "unusable settings refuse");
            Dictionary<string, string> pinned = ObserveBinding.Pinned("M", "G", both, "http://127.0.0.1:31000", "B");
            Check(pinned.Count == 5 && pinned["MODOPS_MO2_ROOT"] == "M" && pinned["MODOPS_GAME_DATA"] == "G" && pinned["MODOPS_SYSTEM_ONE_DIR"] == both &&
                  pinned["MODOPS_SYSTEM_ONE_URL"] == "http://127.0.0.1:31000" && pinned["MODOPS_FORMAL_SAVES_BASELINE"] == "B", "the child gets the captured folder and URL, and the other captured values");
            bool decider = false;
            foreach (string key in pinned.Keys) { if (key.StartsWith("MODOPS_DECIDER", StringComparison.OrdinalIgnoreCase)) { decider = true; } }
            Check(!decider, "the child gets no MODOPS_DECIDER_* variable");
            Dictionary<string, string> noUrl = ObserveBinding.Pinned("M", "G", both, "", "B");
            Check(noUrl.Count == 5 && noUrl.ContainsKey("MODOPS_SYSTEM_ONE_URL") && noUrl["MODOPS_SYSTEM_ONE_URL"] == "http://127.0.0.1:30001" && noUrl["MODOPS_SYSTEM_ONE_DIR"] == both,
                  "an empty URL is pinned as the client's default http://127.0.0.1:30001, never left to the settings file");
            Check(noUrl.ContainsKey("MODOPS_SYSTEM_ONE_URL") && noUrl["MODOPS_SYSTEM_ONE_URL"] == SystemOneUrl.Default && SystemOneUrl.Normalize(noUrl["MODOPS_SYSTEM_ONE_URL"]) == noUrl["MODOPS_SYSTEM_ONE_URL"],
                  "the pinned default is SystemOneUrl.Default and passes the URL rule");
            Dictionary<string, string> nullUrl = ObserveBinding.Pinned("M", "G", both, null, "B");
            Check(nullUrl.Count == 5 && nullUrl.ContainsKey("MODOPS_SYSTEM_ONE_URL") && nullUrl["MODOPS_SYSTEM_ONE_URL"] == "http://127.0.0.1:30001", "a null URL is pinned as the client's default too");

            // ---- the status line of the client
            bool oldEnglish = Lang.English;
            string readyLine = "{\"ok\":true,\"model_path\":\"D:/xor/models/model.gguf\",\"n_ctx\":8192}";
            try
            {
                Lang.English = true;
                SystemOneSidecar.Status st = SystemOneSidecar.Parse(readyLine + "\n", 0);
                Check(st.Ready && st.Kind == "ready" && st.ModelPath == "D:/xor/models/model.gguf" && st.Text() == "The System One sidecar is ready, model: D:/xor/models/model.gguf", "a ready line with exit 0 is ready and shows the model path");
                st = SystemOneSidecar.Parse(readyLine, 1);
                Check(!st.Ready && st.Kind == "exit", "valid-looking fields with a nonzero exit are not ready");
                st = SystemOneSidecar.Parse("{\"ok\":false,\"code\":\"UNREACHABLE\",\"detail\":\"/health: refused\",\"advisory\":true}", 1);
                Check(!st.Ready && st.Kind == "refused" && st.Code == "UNREACHABLE" && st.Text() == "The System One sidecar is unavailable: UNREACHABLE: /health: refused", "the client's own refusal is shown with its code and detail");
                Check(SystemOneSidecar.Parse("", 1).Kind == "exit" && !SystemOneSidecar.Parse("", 0).Ready && SystemOneSidecar.Parse("", 0).Kind == "unreadable", "no output is never ready");
                foreach (string bad in new[] { "not json", "[1]", "{\"ok\":true}", "{\"ok\":true,\"model_path\":\"\"}", "{\"ok\":true,\"model_path\":5}", "{\"ok\":\"yes\",\"model_path\":\"m\"}",
                                               "{\"model_path\":\"m\"}", "{\"ok\":false,\"ok\":true,\"model_path\":\"m\"}", readyLine + "\n" + readyLine, readyLine + " trailing" })
                {
                    Check(!SystemOneSidecar.Parse(bad, 0).Ready, "not ready: " + bad.Replace("\n", "\\n"));
                }
                Check(SystemOneSidecar.Parse("{\"ok\":true,\"model_path\":\"a\\u0007b\"}", 0).ModelPath == "a?b", "control characters from the server never reach the log");
                Check(SystemOneSidecar.Parse(readyLine.Replace("D:/xor/models/model.gguf", new string('p', 500)), 0).ModelPath.Length == 300, "an over-long model path is cut");
                Lang.English = false;
                Check(SystemOneSidecar.Parse(readyLine, 0).Text() == "System One sidecar 已就緒，模型：D:/xor/models/model.gguf", "the zh-TW line");
            }
            finally { Lang.English = oldEnglish; }

            // ---- the bounded run, against fakes of the client (this program started with --fake-sidecar)
            string settingsFile = Path.Combine(root, "so-launcher-settings.json");
            Func<string, int, SystemOneSidecar.Status> fake = delegate(string mode, int ms)
            {
                return SystemOneSidecar.Check(self, "--fake-sidecar " + mode, root, SystemOneSidecar.ChildVariables(Environment.GetEnvironmentVariables(), settingsFile), ms);
            };
            SystemOneSidecar.Status ran = fake("ready", 15000);
            Check(ran.Ready && ran.ModelPath == "D:/xor/models/model.gguf" && ran.ExitCode == 0, "a ready client is ready, with stderr noise discarded");
            ran = fake("down", 15000);
            Check(!ran.Ready && ran.Kind == "refused" && ran.Code == "UNREACHABLE" && ran.ExitCode == 1, "a client that cannot reach the server is unavailable");
            Check(!fake("readyexit1", 15000).Ready && !fake("twolines", 15000).Ready, "a ready line with a nonzero exit, or two lines, are not ready");
            string[] strays = { "MODOPS_SYSTEM_ONE_URL", "MODOPS_SYSTEM_ONE_DIR", "MODOPS_DECIDER_DIR", "MODOPS_DECIDER_PYTHON", "MODOPS_DECIDER_VISION", "MODOPS_MO2_ROOT", "MODOPS_LOCAL_SETTINGS", "MODOPS_LAUNCHER_KEEP" };
            Dictionary<string, string> savedEnv = new Dictionary<string, string>();
            foreach (string name in strays) { savedEnv[name] = Environment.GetEnvironmentVariable(name); Environment.SetEnvironmentVariable(name, name == "MODOPS_LAUNCHER_KEEP" ? "kept" : @"Z:\stray\" + name); }
            try
            {
                ran = fake("env", 15000);
                string seen = ran.ModelPath;
                Check(ran.Ready && seen.Contains("url=-|dir=-|decider=-|-|-|mo2=-|"), "the check's child gets no inherited System One, decider or MO2 override");
                Check(seen.Contains("settings=" + settingsFile.Replace('\\', '/') + "|utf8=1|keep=kept"), "it reads the launcher's own settings file in Python's UTF-8 mode, and keeps unrelated variables");
            }
            finally { foreach (string name in strays) { Environment.SetEnvironmentVariable(name, savedEnv[name]); } }
            string pidFile = Path.Combine(root, "so-hang.pid");
            Environment.SetEnvironmentVariable("MODOPS_FAKE_SIDECAR_PID", pidFile);
            try
            {
                Stopwatch watch = Stopwatch.StartNew();
                ran = fake("hang", 1500);
                watch.Stop();
                Check(!ran.Ready && ran.TimedOut && ran.Kind == "timeout" && watch.ElapsedMilliseconds < 15000, "a client that does not answer ends as a timeout inside its bound");
                int pid = WaitPid(pidFile);
                Check(pid > 0 && Gone(pid, 5000), "and its process is gone, not left running");
            }
            finally { Environment.SetEnvironmentVariable("MODOPS_FAKE_SIDECAR_PID", null); }
            Check(SystemOneSidecar.TimeoutMs <= 20000 && Throws(() => fake("ready", SystemOneSidecar.TimeoutMs + 1)) && Throws(() => fake("ready", 0)), "the wait is at most 20 seconds and cannot be raised or zero");
            ran = SystemOneSidecar.Check(Path.Combine(root, "no-such-python.exe"), "-B x status", root, SystemOneSidecar.ChildVariables(Environment.GetEnvironmentVariables(), settingsFile), 1000);
            Check(!ran.Ready && ran.Kind == "start", "a Python that cannot start is unavailable, not an exception");
            string toolkit = Path.Combine(root, "so-toolkit");
            Directory.CreateDirectory(Path.Combine(toolkit, "tools"));
            Check(SystemOneSidecar.Run(self, toolkit, settingsFile).Kind == "noclient", "without tools/system_one_client.py there is nothing to run");
            string clientPath = Path.Combine(toolkit, "tools", "system_one_client.py");
            File.WriteAllText(clientPath, "# synthetic client");
            Environment.SetEnvironmentVariable("MODOPS_FAKE_SIDECAR_RUN", "1");
            try
            {
                ran = SystemOneSidecar.Run(self, toolkit, settingsFile);
                Check(ran.Ready && ran.ModelPath.Contains("script=" + clientPath.Replace('\\', '/') + "|cwd=" + toolkit.Replace('\\', '/')), "Run starts the client with -B and its status command from the toolkit folder");
            }
            finally { Environment.SetEnvironmentVariable("MODOPS_FAKE_SIDECAR_RUN", null); }

            // ---- the strings: both languages, the new names, none of the decider's
            try
            {
                foreach (bool english in new[] { false, true })
                {
                    Lang.English = english;
                    foreach (string key in new[] { "check.system_one", "settings.system_one", "settings.system_one_url", "settings.system_one_url.bad", "qa.needs", "model.vision.intro",
                                                   "model.vision.models", "model.vision.url", "model.vision.check", "model.vision.check.note", "model.vision.checking",
                                                   "sidecar.ready", "sidecar.unavailable", "sidecar.timeout", "sidecar.unreadable", "sidecar.exit", "sidecar.noclient" })
                    {
                        Check(Lang.T(key) != key && Lang.Zh(key) != Lang.En(key), "string in both languages: " + key + (english ? " (en)" : " (zh-TW)"));
                    }
                    foreach (string key in new[] { "check.decider", "settings.decider", "model.vision.python", "model.vision.model" })
                    {
                        Check(Lang.T(key) == key, "string of the decider is gone: " + key);
                    }
                    Check(Lang.T("model.vision.intro").Contains("xor 1.2") && !Lang.T("model.vision.intro").Contains("decider"), "the vision card names xor 1.2, not the decider");
                }
            }
            finally { Lang.English = oldEnglish; }
        }

        static int WaitPid(string file)
        {
            for (int i = 0; i < 200; i++)
            {
                try { if (File.Exists(file)) { return int.Parse(File.ReadAllText(file)); } } catch (Exception) { }
                System.Threading.Thread.Sleep(100);
            }
            return -1;
        }

        static bool Gone(int pid, int ms)
        {
            try { using (Process p = Process.GetProcessById(pid)) { return p.WaitForExit(ms); } }
            catch (ArgumentException) { return true; }
        }

        static void Orphans(string root)
        {
            string pidFile = Path.Combine(root, "grandchild.pid");
            string self = Process.GetCurrentProcess().MainModule.FileName;
            using (JobObject job = new JobObject())
            {
                ChildProcess parent = ChildProcess.Start(self, "--parent \"" + pidFile + "\"", root, new ProcessStartInfo().EnvironmentVariables, job);
                for (int i = 0; i < 200 && !File.Exists(pidFile); i++) { System.Threading.Thread.Sleep(100); }
                System.Threading.Thread.Sleep(300);
                int pid = File.Exists(pidFile) ? int.Parse(File.ReadAllText(pidFile)) : -1;
                Check(pid > 0 && job.Active >= 2, "the grandchild runs in the job after its own parent exited");
                Check(job.Terminate(10000), "Stop ends every process in the job");
                bool gone;
                try { gone = Process.GetProcessById(pid).WaitForExit(5000); } catch (ArgumentException) { gone = true; }
                Check(gone && parent.WaitForExit() != 0, "the orphaned grandchild is gone, not only the direct child");
                parent.Dispose();
            }
            using (JobObject job = new JobObject())
            {
                // Review 2026-09-28: the exit comes from the process handle even while a descendant holds the output pipes open;
                // ending the job then closes them, so the readers finish.
                ChildProcess holder = ChildProcess.Start(self, "--holder", root, new ProcessStartInfo().EnvironmentVariables, job);
                List<string> lines = new List<string>();
                System.Threading.Thread pump = ChildProcess.Pump(holder.Output, l => { lock (lines) { lines.Add(l); } });
                System.Threading.Thread errPump = ChildProcess.Pump(holder.Error, l => { });
                System.Threading.Tasks.Task<int> exit = System.Threading.Tasks.Task.Run(() => holder.WaitForExit());
                Check(exit.Wait(20000) && exit.Result == 1, "the exit code arrives while a descendant still holds stdout");
                Check(pump.IsAlive, "the descendant really holds the pipe open");
                Check(job.Terminate(10000), "ending the job ends the descendant");
                Check(pump.Join(5000) && errPump.Join(5000) && lines.Contains("holder started"), "then both readers reach the end");
                holder.Dispose();
            }
            using (JobObject job = new JobObject())
            {
                System.Collections.Specialized.StringDictionary env = new ProcessStartInfo().EnvironmentVariables;
                env["MODOPS_LAUNCHER_TEST"] = "value with spaces";
                ChildProcess cmd = ChildProcess.Start(Path.Combine(Environment.SystemDirectory, "cmd.exe"),
                                                      "/c echo out %MODOPS_LAUNCHER_TEST% & echo err 1>&2 & exit 7", root, env, job);
                string output = cmd.Output.ReadToEnd(), error = cmd.Error.ReadToEnd();
                Check(cmd.WaitForExit() == 7, "the exit code comes back");
                Check(cmd.HasExited && cmd.CreationTimeUtc.Kind == DateTimeKind.Utc && cmd.CreationTimeUtc <= DateTime.UtcNow,
                    "R3 A1 own held handle retains creation time after exit");
                Check(output.Trim() == "out value with spaces" && error.Trim() == "err", "stdout, stderr and the environment reach the command");
                cmd.Dispose();
            }
        }

        static void JsonRules(string root)
        {
            string file = Path.Combine(root, "settings.json");
            File.WriteAllText(file, "{\"mo2_root\": \"X\"}", new UTF8Encoding(true));
            Dictionary<string, object> d = Json.ReadObject(file);
            Check(d != null && Json.Str(d, "mo2_root") == "X", "UTF-8 with BOM is read");
            File.WriteAllText(file, "{\"mo2_root\": \"X\"}", Encoding.Unicode);
            Check(Json.ReadObject(file) == null, "UTF-16 is refused, as tools/modops.py refuses it");
            foreach (string bad in new[] { "{'mo2_root': 'X'}", "{\"mo2_root\": X}", "{\"a\": \"b\",}", "{\"a\": \"b\"} x", "{\"a\": 1}", "{\"a\": \"b" + B + "q\"}" })
            {
                File.WriteAllText(file, bad, new UTF8Encoding(false));
                Check(Json.ReadStringObject(file) == null, "strict settings JSON refuses " + bad);
            }
            File.WriteAllText(file, " {\"a\": \"dir" + B + B + "x " + B + "u00e9\", \"a\": \"last\", \"b\": \"\"} ", new UTF8Encoding(false));
            Dictionary<string, object> strict = Json.ReadStringObject(file);
            Check(strict != null && Json.Str(strict, "a") == "last" && Json.Str(strict, "b") == "", "strict settings JSON takes what Python takes");
            File.WriteAllText(file, "[1, 2]", new UTF8Encoding(false));
            Check(Json.ReadObject(file) == null, "a JSON array is not a settings object");
            File.WriteAllText(file, "{\"mo2_root\": \"X\", \"extra\": false}", new UTF8Encoding(false));
            Check(!Json.AllStrings(Json.ReadObject(file)), "a non-string value is found, as tools/modops.py refuses it");
            Json.WriteObject(file, new Dictionary<string, object> { { "a", "b" } });
            Check(Json.Str(Json.ReadObject(file), "a") == "b", "written settings read back");
        }

        static bool SameConsentObject(Dictionary<string, object> left, Dictionary<string, object> right)
        {
            if (left == null || right == null || left.Count != right.Count) { return false; }
            foreach (KeyValuePair<string, object> entry in left)
            {
                object other;
                if (!right.TryGetValue(entry.Key, out other)) { return false; }
                Dictionary<string, object> child = entry.Value as Dictionary<string, object>;
                if (child != null ? !SameConsentObject(child, other as Dictionary<string, object>) : !object.Equals(entry.Value, other)) { return false; }
            }
            return true;
        }

        static void Autonomy(string root)
        {
            // PLAN-R2 P2-4 shared literal: Python's load_consent reads these exact bytes in test_modops_autonomy.py.
            const string literal = "{\"schema\":\"modops.autonomy-consent.v1\",\"consents\":{\"network_capture\":{\"granted\":true,\"statement_sha256\":\"c27823f1fbc0b60165935cf125b38a610da4fe928c7611f6f70bf69edbad420e\",\"at\":\"2026-10-07T00:00:00Z\"}}}";
            const string network = "I allow Skyrim-ModOps to fetch public author pages and API facts (GitHub, Nexus) for candidate discovery and rights checks within the configured request and byte caps, without asking me at each fetch. It never signs in, solves challenges or buys anything.";
            const string hash = "c27823f1fbc0b60165935cf125b38a610da4fe928c7611f6f70bf69edbad420e";
            DateTime time = new DateTime(2026, 10, 7, 0, 0, 0, DateTimeKind.Utc);
            Dictionary<string, string> statements = new Dictionary<string, string> { { "network_capture", network } };
            HashSet<string> granted = new HashSet<string> { "network_capture" };
            Dictionary<string, object> expected = Json.ParseStrictObject(Encoding.UTF8.GetBytes(literal), 4096, 8, 100);
            Dictionary<string, object> built = AutonomyConsent.Build(statements, granted, time);
            Check(AutonomyConsent.StatementHash(network) == hash, "autonomy network_capture hash matches Python's pinned R5 text");
            Check(SameConsentObject(built, expected), "autonomy consent schema, nesting and invariant UTC timestamp match the shared literal");
            string path = Path.Combine(root, "autonomy", "consent.json");
            AutonomyConsent.Save(path, built);
            byte[] raw = File.ReadAllBytes(path);
            Check(raw.Length > 0 && raw[0] == (byte)'{' && SameConsentObject(Json.ParseStrictObject(raw, 4096, 8, 100), expected),
                  "autonomy Save creates directories and writes UTF-8 without a BOM to a synthetic path");
            Dictionary<string, object> withdraw = AutonomyConsent.Withdraw();
            Check(SameConsentObject(withdraw, Json.ParseStrictObject(Encoding.UTF8.GetBytes("{\"schema\":\"modops.autonomy-consent.v1\",\"consents\":{}}"), 4096, 8, 100)),
                  "autonomy Withdraw needs no statements and records no grants");
            AutonomyConsent.Save(path, withdraw);
            Check(SameConsentObject(Json.ParseStrictObject(File.ReadAllBytes(path), 4096, 8, 100), withdraw), "autonomy Save replaces an existing synthetic consent atomically");
            Check(!File.Exists(path + ".tmp"), "autonomy Save leaves no temporary after success");
            Check(Throws(() => AutonomyConsent.Save("relative.json", built)) && Throws(() => AutonomyConsent.Save("", built)), "autonomy non-rooted paths are refused");
            Check(Throws(() => AutonomyConsent.Build(new Dictionary<string, string>(), granted, time)), "autonomy empty statement map is refused");
            foreach (string name in new[] { "", "unknown", "automated_review" })
            {
                Check(Throws(() => AutonomyConsent.Build(new Dictionary<string, string> { { name, network } }, new HashSet<string>(), time)), "autonomy unknown or empty name refused: " + name);
            }
            Check(Throws(() => AutonomyConsent.Build(new Dictionary<string, string> { { "network_capture", "" } }, granted, time)), "autonomy empty text is refused");
            Check(Throws(() => AutonomyConsent.Build(statements, new HashSet<string> { "autopilot" }, time)), "autonomy grant must be a subset of statement keys");
            Check(!(bool)AutonomyConsent.Object(AutonomyConsent.Object(AutonomyConsent.Build(statements, new HashSet<string>(), time), "consents"), "network_capture")["granted"],
                  "autonomy Build records exactly the unchecked choice");
            Check(AutonomyConsent.Path == Path.Combine(Places.Config, "autonomy-consent.json"), "autonomy path uses the same RoamingAppData known folder as Python");

            foreach (string reason in new[] { "CONSENT_GRANTED", "CONSENT_STATEMENT_CHANGED", "CONSENT_ABSENT", "CONSENT_MALFORMED" })
            {
                Dictionary<string, object> status = new Dictionary<string, object> { { "consents", new Dictionary<string, object> {
                    { "network_capture", new Dictionary<string, object> { { "granted", reason == "CONSENT_GRANTED" }, { "reason", reason } } } } } };
                AutonomyConsent.State initial = AutonomyConsent.InitialState(status)["network_capture"];
                Check(initial.Checked == (reason == "CONSENT_GRANTED") && initial.Reason == reason, "autonomy initial state from Python: " + reason);
                status["policy_error"] = new Dictionary<string, object> { { "code", "POLICY_INVALID" } };
                initial = AutonomyConsent.InitialState(status)["network_capture"];
                Check(initial.Checked == (reason == "CONSENT_GRANTED") && initial.Reason == reason, "autonomy invalid policy still preserves Python's consent state: " + reason);
            }
            foreach (AutonomyConsent.State initial in AutonomyConsent.InitialState(new Dictionary<string, object>()).Values)
            { Check(!initial.Checked && initial.Reason == "STATUS_UNREADABLE", "autonomy missing consents cannot pre-check a box"); }
            Dictionary<string, object> rows = new Dictionary<string, object>();
            foreach (string name in AutonomyConsent.Names) { rows[name] = new Dictionary<string, object> { { "text", network }, { "sha256", hash } }; }
            Dictionary<string, object> doc = new Dictionary<string, object> { { "consent_statements", rows } };
            Check(AutonomyConsent.Statements(doc).Count == 4, "autonomy verifies all four received text/hash pairs");
            rows.Remove("autopilot");
            Check(Throws(() => AutonomyConsent.Statements(doc)), "autonomy missing statement refuses the whole set");
            rows["unknown"] = new Dictionary<string, object> { { "text", network }, { "sha256", hash } };
            Check(Throws(() => AutonomyConsent.Statements(doc)), "autonomy wrong name with four entries is refused");
            rows["autopilot"] = rows["unknown"];
            Check(Throws(() => AutonomyConsent.Statements(doc)), "autonomy extra statement is refused");
            rows.Remove("unknown");
            AutonomyConsent.Object(rows, "autopilot")["sha256"] = new string('0', 64);
            Check(Throws(() => AutonomyConsent.Statements(doc)), "autonomy text/hash mismatch is refused");
            Check(Throws(() => AutonomyConsent.Statements(new Dictionary<string, object>())), "autonomy missing statements refuses Save");
            bool english = Lang.English;
            try
            {
                Lang.English = false;
                Check(AutonomyConsent.Translation(hash).Contains("請求次數") && AutonomyConsent.Translation("network_capture") == "(無對應翻譯；以英文原文為準)",
                      "autonomy zh-TW translations are hash-keyed, never name-keyed");
                foreach (string pin in new[] { "be17b967f5e30338bea59f818c89c6dccf8a20942dc546f0f0af440d2726607d", "a3eacd612645013a3745343b6f7090c7137424df94cfbf22ac6433e45ae545d1", "37cca36d8296c58939fb113a8433ca65419b0997eb2c2414797c0638adb3b37e" })
                { Check(AutonomyConsent.Translation(pin) != Lang.T("autonomy.translation.missing"), "autonomy current statement has a translation: " + pin); }
                Lang.English = true;
                Check(AutonomyConsent.Translation("stale") == "(translation unavailable; the English text is authoritative)", "autonomy stale hash has an explicit English translation miss");
            }
            finally { Lang.English = english; }
        }

        // What Invoke-QaLaunch leaves in a launch folder: verdict.json as qa-verdict writes it, and result.json (not_started
        // when the owner-presence gate kept the game from starting).
        static void Launch(string dir, string status, string profile, bool notStarted)
        {
            Directory.CreateDirectory(dir);
            string launch = Path.Combine(dir, "result.json").Replace(B, B + B);
            File.WriteAllText(Path.Combine(dir, "verdict.json"), "{\"schema\": \"modops.qa-verdict.v1\", \"status\": \"" + status + "\", \"profile\": \"" + profile +
                              "\", \"launch\": \"" + launch + "\"}", new UTF8Encoding(false));
            File.WriteAllText(Path.Combine(dir, "result.json"), notStarted ? "{\"not_started\": \"OWNER_ACTIVE\"}" : "{}", new UTF8Encoding(false));
        }

        static void Roundtrip(string file, string status, string before, string after)
        {
            File.WriteAllText(file, "{\"status\": \"" + status + "\", \"before\": \"" + before.Replace(B, B + B) + "\", \"after\": \"" + after.Replace(B, B + B) + "\"}",
                              new UTF8Encoding(false));
        }

        // The one-click automated checks: every step needs its exit code and its report to agree, a launch the owner-presence
        // gate kept from starting is retried in a new folder without rerunning an earlier step, stop ends the run, and a run
        // folder of these checks never enables the profile sync.
        static void FullQa(string root)
        {
            const string P = "QA";
            string dir = Path.Combine(root, "qa-launch");
            Check(QaSuite.LaunchStatus(dir, P, 0) == "FAIL", "a launch without a verdict counts as FAIL");
            Launch(dir, "PASS", P, false);
            Check(QaSuite.LaunchStatus(dir, P, 0) == "PASS", "a PASS report with exit 0 passes");
            Check(QaSuite.LaunchStatus(dir, P, 1) == "FAIL", "a PASS report with a nonzero exit fails");
            Check(QaSuite.LaunchStatus(dir, P, -1) == "FAIL" && QaSuite.LaunchStatus(dir, P, 4) == "FAIL", "a PASS report after a stopped or deferring script fails");
            Check(QaSuite.LaunchStatus(dir, "Other", 0) == "FAIL", "a verdict of another profile fails");
            Launch(dir, "FAIL", P, false);
            Check(QaSuite.LaunchStatus(dir, P, 0) == "FAIL" && QaSuite.LaunchStatus(dir, P, 1) == "FAIL", "a FAIL report fails whatever the exit");
            Launch(dir, "DEFER", P, false);
            Check(QaSuite.LaunchStatus(dir, P, 4) == "DEFER", "a DEFER report with exit 4 defers");
            Check(QaSuite.LaunchStatus(dir, P, 0) == "FAIL", "a DEFER report with exit 0 fails");
            Launch(dir, "NEEDS_HUMAN", P, false);
            Check(QaSuite.LaunchStatus(dir, P, 3) == "NEEDS_HUMAN" && QaSuite.LaunchStatus(dir, P, 1) == "FAIL", "NEEDS_HUMAN only with exit 3");
            Launch(dir, "MAYBE", P, false);
            Check(QaSuite.LaunchStatus(dir, P, 0) == "FAIL", "an unknown status fails");
            Launch(dir, "DEFER", P, true);
            Check(QaSuite.LaunchStatus(dir, P, 4) == "NOT_STARTED", "a launch the owner's presence kept from starting is recognised");
            Check(QaSuite.LaunchStatus(dir, P, 1) == "FAIL", "only with the DEFER exit code");
            Launch(dir, "PASS", P, false);
            File.WriteAllText(Path.Combine(dir, "verdict.json"), "{\"schema\": \"modops.qa-verdict.v1\", \"status\": \"PASS\", \"profile\": \"QA\", \"launch\": \"elsewhere\"}",
                              new UTF8Encoding(false));
            Check(QaSuite.LaunchStatus(dir, P, 0) == "FAIL", "a verdict about another launch's result.json fails");
            File.WriteAllText(Path.Combine(dir, "verdict.json"), "{\"status\": \"PASS\"}", new UTF8Encoding(false));
            Check(QaSuite.LaunchStatus(dir, P, 0) == "FAIL", "a bare PASS without the qa-verdict schema fails");

            string rt = Path.Combine(root, "roundtrip.json"), a = Path.Combine(root, "a", "result.json"), b = Path.Combine(root, "b", "result.json");
            Check(QaSuite.RoundtripStatus(rt, a, b, 0) == "FAIL", "a missing round trip fails");
            Roundtrip(rt, "PASS", a, b);
            Check(QaSuite.RoundtripStatus(rt, a, b, 0) == "PASS", "a PASS round trip with exit 0 passes");
            Check(QaSuite.RoundtripStatus(rt, a, b, 1) == "FAIL", "a PASS round trip with a nonzero exit fails");
            Check(QaSuite.RoundtripStatus(rt, b, a, 0) == "FAIL", "a round trip about other launches fails");
            Roundtrip(rt, "FAIL", a, b);
            Check(QaSuite.RoundtripStatus(rt, a, b, 0) == "FAIL" && QaSuite.RoundtripStatus(rt, a, b, 1) == "FAIL", "a FAIL round trip fails");

            // a whole run: launch 2 is kept from starting once and runs in its own new folder; launch 1 is not run again
            string runDir = Path.Combine(root, "qa-run");
            QaSuiteRun run = new QaSuiteRun(runDir, P, root);
            Check(run.Status == "RUNNING" && run.Current == Path.Combine(runDir, QaSuite.FirstDir), "the run starts with launch 1 in its folder");
            Launch(run.Current, "PASS", P, false);
            Check(run.AfterExit(0) == "next" && run.Step == 1 && run.Current == Path.Combine(runDir, QaSuite.SecondDir), "launch 1 passed: launch 2 follows");
            Launch(run.Current, "DEFER", P, true);
            Check(run.AfterExit(4) == "retry" && run.Step == 1 && run.LastStatus == "NOT_STARTED", "launch 2 kept from starting is tried again, not launch 1");
            Check(run.Current == Path.Combine(runDir, QaSuite.SecondDir + "-attempt-2") && Directory.Exists(Path.Combine(runDir, QaSuite.SecondDir)),
                  "the retry writes a new folder and keeps the first attempt's");
            Launch(run.Current, "PASS", P, false);
            Check(run.AfterExit(0) == "next" && run.Step == 2 && run.Current == Path.Combine(runDir, QaSuite.RoundtripFile), "launch 2 passed: the round trip follows");
            Check(run.LaunchResult(0) == Path.Combine(runDir, QaSuite.FirstDir, "result.json")
                  && run.LaunchResult(1) == Path.Combine(runDir, QaSuite.SecondDir + "-attempt-2", "result.json"), "the round trip compares the attempts that passed");
            Roundtrip(run.Current, "PASS", run.LaunchResult(0), run.LaunchResult(1));
            Check(run.AfterExit(0) == "done" && run.Status == "PASS", "all three steps passed");
            Check(run.AfterExit(0) == "done" && run.Status == "PASS", "a late exit after the end changes nothing");
            Dictionary<string, object> summary = run.Summary();
            Check(Json.Str(summary, "status") == "PASS" && summary["grants_profile_sync"] is bool && !(bool)summary["grants_profile_sync"]
                  && !(bool)summary["full_runtime_acceptance"] && Array.IndexOf(QaSuite.NotCovered, "T5 UI/MCM/zh-TW") >= 0,
                  "the summary says the checks are partial and grant no sync");
            Json.WriteObject(Path.Combine(runDir, QaSuite.SummaryFile), summary);
            Check(QaSuite.IsSuite(runDir) && QaSuite.SyncVerdict(runDir) == null, "a fully passing run of the checks never enables the sync");

            Check(new QaSuiteRun(Path.Combine(root, "r2"), P, root).AfterExit(0) == "done", "launch 1 without any report ends the run");
            QaSuiteRun failing = new QaSuiteRun(Path.Combine(root, "r3"), P, root);
            Launch(failing.Current, "PASS", P, false);
            Check(failing.AfterExit(1) == "done" && failing.Status == "FAIL", "a PASS report with a nonzero exit ends the run as FAIL");
            QaSuiteRun midDefer = new QaSuiteRun(Path.Combine(root, "r4"), P, root);
            Launch(midDefer.Current, "DEFER", P, false);
            Check(midDefer.AfterExit(4) == "done" && midDefer.Status == "DEFER", "a launch that started and then deferred is not retried");

            QaSuiteRun waiting = new QaSuiteRun(Path.Combine(root, "r5"), P, root);
            for (int i = 1; i < QaSuite.MaxAttempts; i++)
            {
                Launch(waiting.Current, "DEFER", P, true);
                if (waiting.AfterExit(4) != "retry") { break; }
            }
            Check(waiting.Attempt == QaSuite.MaxAttempts && !waiting.Finished, "retries continue up to the limit");
            Launch(waiting.Current, "DEFER", P, true);
            Check(waiting.AfterExit(4) == "done" && waiting.Status == "DEFER", "after the last attempt the run ends DEFER");

            QaSuiteRun stopRunning = new QaSuiteRun(Path.Combine(root, "r6"), P, root);
            stopRunning.Stop(true);
            Check(!stopRunning.Finished, "stop while a step runs waits for its exit");
            Launch(stopRunning.Current, "PASS", P, false);
            Check(stopRunning.AfterExit(0) == "done" && stopRunning.Status == "STOPPED", "that exit ends the run STOPPED even with a PASS report");
            QaSuiteRun stopWaiting = new QaSuiteRun(Path.Combine(root, "r7"), P, root);
            Launch(stopWaiting.Current, "DEFER", P, true);
            stopWaiting.AfterExit(4);
            stopWaiting.Stop(false);
            Check(stopWaiting.Finished && stopWaiting.Status == "STOPPED", "stop while waiting to retry ends the run at once");
            Check(stopWaiting.AfterExit(0) == "done" && stopWaiting.Status == "STOPPED", "and a late exit changes nothing");
            QaSuiteRun blocked = new QaSuiteRun(Path.Combine(root, "r8"), P, root);
            Check(blocked.CouldNotStart() == "done" && blocked.Status == "FAIL", "a step that cannot start ends the run as FAIL");
            Check(Json.Str(new QaSuiteRun(Path.Combine(root, "r9"), P, root).Summary(), "status") == "RUNNING", "an unfinished run is not a pass");

            string single = Path.Combine(root, "qa-single");
            Launch(single, "PASS", P, false);
            Check(QaSuite.SyncVerdict(single) == Path.Combine(single, "verdict.json"), "a single observed launch keeps its own verdict for the sync");
            Launch(single, "DEFER", P, false);
            Check(QaSuite.SyncVerdict(single) == null, "a single launch that did not pass is not synced");
            Launch(single, "PASS", P, false);
            Directory.CreateDirectory(Path.Combine(single, QaSuite.FirstDir));
            Check(QaSuite.SyncVerdict(single) == null, "a folder with a launch of the checks is never synced, whatever verdict.json says");
            Check(QaSuite.SecondPilots[0] == QaSuite.FirstPilots[0] && QaSuite.SecondPilots.Length == 4,
                  "launch 2 runs the accepted R16 scenarios, starting by continuing the save");
        }

        // Review 2026-09-28: the legacy single observed launch (RunQa) writes a folder the sync judges as before. Its binding is
        // the one the sync requires, its folder is no run of the automated checks, and its launch runs no scenario.
        static void ObservedLaunch(string root)
        {
            string mo2 = Path.Combine(root, "MO2"), dir = Path.Combine(root, "qa-observed");
            Directory.CreateDirectory(dir);
            Json.WriteObject(Path.Combine(dir, QaObserved.BindingFile), QaObserved.Binding(mo2 + B + ".", "QA", "Main"));
            Dictionary<string, object> binding = Json.ReadObject(Path.Combine(dir, QaObserved.BindingFile));
            Check(QaObserved.Bound(binding, mo2, "QA", "Main") && QaObserved.Bound(binding, mo2.ToUpperInvariant(), "QA", "Main"),
                  "the observed launch's binding is the one the sync requires");
            Check(!QaObserved.Bound(binding, Path.Combine(root, "Other"), "QA", "Main") && !QaObserved.Bound(binding, mo2, "QA2", "Main")
                  && !QaObserved.Bound(binding, mo2, "QA", "Other") && !QaObserved.Bound(binding, "", "QA", "Main") && !QaObserved.Bound(null, mo2, "QA", "Main"),
                  "another instance, other profiles or no binding are refused");
            Check(QaSuite.SyncVerdict(dir) == null, "an observed launch without a verdict is not synced");
            Launch(dir, "PASS", "QA", false);
            Check(!QaSuite.IsSuite(dir) && QaSuite.SyncVerdict(dir) == Path.Combine(dir, "verdict.json"), "a passing observed launch keeps its own verdict for the sync");
            Launch(dir, "FAIL", "QA", false);
            Check(QaSuite.SyncVerdict(dir) == null, "a failing observed launch is not synced");
            string args = QaObserved.Arguments("S.ps1", "QA", dir, "base.json");
            Check(args.Contains("-File \"S.ps1\"") && args.Contains("-ProfileName \"QA\"") && args.Contains("-OutDir \"" + dir + "\"")
                  && args.Contains("-FormalSavesBaseline \"base.json\"") && !args.Contains("-Pilot"),
                  "the observed launch passes the formal-save baseline and runs no scenario");
        }
    }
}
