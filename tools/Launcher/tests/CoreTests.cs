// Checks for the launcher's non-UI logic on synthetic folders; built and run by Test-Launcher.ps1. Exit 0 when all pass.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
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
            // A short root: the route fixtures nest up to about 160 characters below it, and CI's temp folder is long (C:\Windows\ServiceProfiles\NetworkService\...),
            // so a long root pushes the deepest fixture paths past the .NET Framework MAX_PATH of 260 and those writes fail.
            string root = Path.Combine(Path.GetTempPath(), "mlt-" + Guid.NewGuid().ToString("N").Substring(0, 12));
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
                if (wanted("ROUTEREC")) { RtGroup("ROUTEREC", delegate { RouteRecords(root, args[0]); }); RtGroup("ROUTEREC gaps", delegate { RouteRecordGaps(root); }); }
                if (wanted("ROUTESTOP")) { RtGroup("ROUTESTOP", delegate { RouteStop(root); }); RtGroup("ROUTESTOP actions", delegate { RouteStopActions(root); }); RtGroup("ROUTESTOP gaps", delegate { RouteStopGaps(root); }); RtGroup("ROUTESTOP repair", delegate { RouteRepairStop(root); }); }
                if (wanted("ROUTEREQ")) { RtGroup("ROUTEREQ request", delegate { RouteRequest(root); }); RtGroup("ROUTEREQ claim", delegate { RouteClaim(root); }); RtGroup("ROUTEREQ race", delegate { RouteClaimRace(root); }); RtGroup("ROUTEREQ shapes", delegate { RouteShapeGaps(root); }); RtGroup("ROUTEREQ repair", delegate { RouteRepairShapes(root); }); }
                if (wanted("ROUTESTATE"))
                {
                    RtGroup("ROUTESTATE quiet", delegate { RouteQuiet(root, args[0]); }); RtGroup("ROUTESTATE anchors", delegate { RouteAnchors(root, args[0]); });
                    RtGroup("ROUTESTATE difference", delegate { RouteDifference(root, args[0]); }); RtGroup("ROUTESTATE gaps", delegate { RouteStateGaps(root, args[0]); }); RtGroup("ROUTESTATE anchor gaps", delegate { RouteAnchorGaps(root, args[0]); });
                }
                if (wanted("ROUTERESOLVE")) { RtGroup("ROUTERESOLVE", delegate { RouteResolve(root, args[0]); }); RtGroup("ROUTERESOLVE gaps", delegate { RouteResolveGaps(root, args[0]); }); RtGroup("ROUTERESOLVE repair", delegate { RouteRepairLive(root); }); }
                if (wanted("ROUTEGRANT")) { RtGroup("ROUTEGRANT", delegate { RouteGrant(root); }); RtGroup("ROUTEGRANT gaps", delegate { RouteGrantGaps(root); }); }
                if (wanted("ROUTESTART"))
                {
                    RtGroup("ROUTESTART checks", delegate { RouteStartChecks(root, args[0]); }); RtGroup("ROUTESTART environment", delegate { RouteEnvironment(root); });
                    RtGroup("ROUTESTART readers", delegate { RouteReaders(root); }); RtGroup("ROUTESTART repair", delegate { RouteRepairReaders(root); });
                }
                if (wanted("ROUTEWINDOWS")) { RtGroup("ROUTEWINDOWS", delegate { RouteWindows(root); }); }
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
                File.WriteAllText(file, "{\"decider_dir\": \"old-decider-folder\"}", new UTF8Encoding(false));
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
            Check(SystemOneUrl.Default == "http://127.0.0.1:30001", "the client's default URL is http://127.0.0.1:30001");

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
                foreach (string pin in new[] { "8cf9391e64c5ba7baa0a31da5b3e87a6410edf1a08995011fa6903d58595bb6d", "e7d47d5a350c7c47b6ee776297ec5c1e91b61164ae0287cae99430eb4ba534d3", "ccd0beaae27cee15f0299ff670b349b9c359ad1ea9fb1c74e1e30801d1b76210" })
                { Check(AutonomyConsent.Translation(pin) != Lang.T("autonomy.translation.missing"), "autonomy current statement has a translation: " + pin); }
                // G4a (r5 3.5, T9b): the personal-use statement has a reviewed zh-TW rendering keyed by its new hash; the earlier hash has none.
                Check(AutonomyConsent.Translation("ccd0beaae27cee15f0299ff670b349b9c359ad1ea9fb1c74e1e30801d1b76210").Contains("個人非商業使用") && AutonomyConsent.Translation("ccd0beaae27cee15f0299ff670b349b9c359ad1ea9fb1c74e1e30801d1b76210").Contains("字型庫 SWF") && AutonomyConsent.Translation("ccd0beaae27cee15f0299ff670b349b9c359ad1ea9fb1c74e1e30801d1b76210").Contains("僅在該設定檔中安裝"), "the personal-use and font-library localization statement has its zh-TW rendering, with the location limit bound to the profile");
                Check(AutonomyConsent.Translation("fca23bb8eff75760f106d484a78c94fbbd41729df7717c0e4f7d7fc601e4b9a3") == Lang.T("autonomy.translation.missing"), "the G4a localization statement hash has no rendering any more");
                Check(AutonomyConsent.Translation("37cca36d8296c58939fb113a8433ca65419b0997eb2c2414797c0638adb3b37e") == Lang.T("autonomy.translation.missing"), "the pre-G4a localization statement hash has no rendering");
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

        // ================================================================== ROUTE-1: the delegated launcher route (DelegatedRoute.cs), synthetic folders only
        // The host code of the route (MainForm.cs) is not compiled here: its sites are pinned in Test-Launcher.ps1. These checks run the logic on explicit synthetic roots, with fake
        // process and window seams where a real process would be unsafe, and a real short-lived child process where the creation time must be read from the kernel.

        const string RtWordTime = "2099-01-01T00:00:00.000Z";   // later than every act of a test; RtOldTime is earlier than every act of a test
        const string RtOldTime = "2001-01-01T00:00:00.000Z";
        const string RtMidTime = "2025-01-01T00:00:00.000Z";   // earlier than any act of a test run, later than a file whose creation time a test sets back to the year 2000

        sealed class RouteEnv
        {
            public readonly string Data, Recovery, Config, Consent, Base;
            public RouteEnv(string root, string name)
            {
                Base = Path.Combine(root, "rt-" + name);
                Data = Path.Combine(Base, "data"); Recovery = Path.Combine(Base, "recovery"); Config = Path.Combine(Base, "config");
                Directory.CreateDirectory(Data); Directory.CreateDirectory(Recovery); Directory.CreateDirectory(Config);
                Consent = Path.Combine(Config, "autonomy-consent.json");
            }
            public string Run(int n) { return "run-20261019T12000" + n.ToString("0000", CultureInfo.InvariantCulture) + "Z-" + n.ToString("x8", CultureInfo.InvariantCulture); }
        }

        // a group never crashes the run: whatever escapes it is one FAIL line that names the group and the exception type
        static void RtGroup(string name, Action body)
        {
            try { body(); }
            catch (Exception ex) { string detail; try { detail = ex.Message; } catch (Exception) { detail = "(no message)"; } Check(false, name + ": unexpected " + ex.GetType().Name + ": " + detail + " @ " + (ex.StackTrace == null ? "" : ex.StackTrace.Split('\n')[0].Trim())); }
        }

        static Dictionary<string, object> RtJson(string path) { return Json.ParseStrictObject(File.ReadAllBytes(path), 4 * 1024 * 1024, 32, 1000000); }

        static string RtStr(Dictionary<string, object> d, string key) { object v; return d != null && d.TryGetValue(key, out v) && v is string ? (string)v : null; }

        static bool RtFlag(Dictionary<string, object> d, string key, bool expected) { object v; return d != null && d.TryGetValue(key, out v) && v is bool && (bool)v == expected; }

        static string RtSha(byte[] bytes) { return DelegatedRoute.Sha(bytes); }

        static string RtShaFile(string path) { return RtSha(File.ReadAllBytes(path)); }

        static DelegatedRoute.Word RtWord(string text, string utc)
        {
            return DelegatedRoute.ParseWord(new Dictionary<string, object> { { "text", text }, { "message_utc", utc } });
        }

        static DelegatedRoute.Request RtRequest(string id, params DelegatedRoute.ActionSpec[] actions)
        {
            DelegatedRoute.Request r = new DelegatedRoute.Request { RequestId = id, Sha256 = RtSha(Encoding.UTF8.GetBytes(id)) };
            r.Actions.AddRange(actions);
            return r;
        }

        static DelegatedRoute.Context RtContext(RouteEnv e, DelegatedRoute.Request request, Func<string> late)
        {
            DelegatedRoute.Context c = new DelegatedRoute.Context { DataRoot = e.Data, RecoveryRoot = e.Recovery, ConsentPath = e.Consent, Request = request, Late = late };
            c.Audit = new DelegatedRoute.Audit(e.Data, request.RequestId, request.Sha256) { ExeSha256 = new string('a', 64), SourceHead = new string('b', 40), PolicySha256 = new string('c', 64), EnvironmentSha256 = new string('d', 64) };
            return c;
        }

        // a fake of the three Win32 calls beneath CreationFiletime
        sealed class FakeProcessApi : DelegatedRoute.IProcessApi
        {
            public readonly Dictionary<int, long> Live = new Dictionary<int, long>();
            public readonly HashSet<int> Exited = new HashSet<int>();
            public readonly Dictionary<int, int> OpenErrors = new Dictionary<int, int>();
            public bool WaitFails, TimesFail, OpenThrows, WaitThrows, TimesThrows;
            public readonly List<string> Calls = new List<string>();
            public IntPtr Open(int pid, out int error)
            {
                Calls.Add("open " + pid);
                if (OpenThrows) { throw new InvalidOperationException("open"); }
                if (OpenErrors.TryGetValue(pid, out error)) { return IntPtr.Zero; }
                if (Live.ContainsKey(pid) || Exited.Contains(pid)) { error = 0; return new IntPtr(pid + 1000); }
                error = 87;
                return IntPtr.Zero;
            }
            public int Wait(IntPtr handle, int milliseconds) { Calls.Add("wait"); if (WaitThrows) { throw new InvalidOperationException("wait"); } return WaitFails ? -1 : Exited.Contains(handle.ToInt32() - 1000) ? 0 : 0x102; }
            public bool Times(IntPtr handle, out long created)
            {
                Calls.Add("times");
                if (TimesThrows) { throw new InvalidOperationException("times"); }
                long value;
                created = Live.TryGetValue(handle.ToInt32() - 1000, out value) ? value : 0;
                return !TimesFail;
            }
            public void Close(IntPtr handle) { Calls.Add("close"); }
        }

        // the seam of the real Win32 calls that records what OpenProcess returned
        sealed class RecordingProcessApi : DelegatedRoute.IProcessApi
        {
            readonly DelegatedRoute.IProcessApi inner = DelegatedRoute.ProcessApi;
            public bool OpenedNull; public int OpenError = -1; public bool OpenedAny;
            public IntPtr Open(int pid, out int error) { IntPtr h = inner.Open(pid, out error); OpenedAny = true; OpenedNull = h == IntPtr.Zero; OpenError = error; return h; }
            public int Wait(IntPtr handle, int milliseconds) { return inner.Wait(handle, milliseconds); }
            public bool Times(IntPtr handle, out long created) { return inner.Times(handle, out created); }
            public void Close(IntPtr handle) { inner.Close(handle); }
        }

        // ---------------------------------------------------------------- start records, child records and Restore records

        static void RouteRecords(string root, string goldens)
        {
            RouteEnv e = new RouteEnv(root, "rec");
            List<string> log = new List<string>();
            Action<string> logger = delegate(string line) { log.Add(line); };
            AutopilotRun.Session click = AutopilotRun.NewObservedSession(e.Data, root, root, DateTime.UtcNow);
            DelegatedRoute.WriteStart(e.Data, click);
            Dictionary<string, object> rec = RtJson(DelegatedRoute.StartPath(e.Data, click.RunId));
            Check(RtStr(rec, "schema") == "modops.route-start.v2" && RtStr(rec, "run_id") == click.RunId && RtStr(rec, "started_by") == "click" && RtFlag(rec, "observed", true) &&
                  rec.ContainsKey("request_id") && rec["request_id"] == null && RtStr(rec, "utc") != null && rec.Count == 6, "WriteStart writes one start record; a click leaves request_id null (the review-10 L0F1 scenario)");
            Check(Throws(() => DelegatedRoute.WriteStart(e.Data, click)), "a start record is create-only: a second write for the run throws");
            AutopilotRun.Session routed = AutopilotRun.NewObservedSession(e.Data, root, root, DateTime.UtcNow);
            routed.StartedBy = AutopilotRun.RouteStart; routed.RequestId = "request-0001";
            DelegatedRoute.WriteStart(e.Data, routed);
            rec = RtJson(DelegatedRoute.StartPath(e.Data, routed.RunId));
            Check(RtStr(rec, "request_id") == "request-0001" && RtStr(rec, "started_by") == "route", "WriteStart writes s.RequestId and the start kind of a route start (the review-10 L0F1 scenario)");
            AutopilotRun.Session first = AutopilotRun.NewSession(e.Data, root, root, DateTime.UtcNow);
            first.SeriesSpent = AutopilotRun.Spend.Zero;
            AutopilotSeries series = new AutopilotSeries(new object(), first);
            AutopilotRun.Session done = first.Snapshot();
            done.Finished = true; done.ExitCode = 4; done.Outcome = AutopilotRun.ParseSummary(Encoding.UTF8.GetBytes(SeriesSummaryJson("FINAL", "DEFER", 4, "TOOLS_RUNNING")), 4);
            Check(series.Account(done), "a retryable DEFER run is accounted by its series");
            AutopilotRun.Session next = series.Next(e.Data, DateTime.UtcNow);
            Check(next != null && next.StartedBy == AutopilotRun.SeriesStart && first.StartedBy == AutopilotRun.ClickStart, "AutopilotSeries.Next returns a session whose StartedBy is SeriesStart (the review-11 L0F4 scenario)");
            DelegatedRoute.WriteStart(e.Data, next);
            Check(RtStr(RtJson(DelegatedRoute.StartPath(e.Data, next.RunId)), "started_by") == "series", "so its start record says that the series started it");
            Check(next.Snapshot().StartedBy == AutopilotRun.SeriesStart && routed.Snapshot().RequestId == "request-0001" && click.Snapshot().AnchorBase == null, "Snapshot copies StartedBy, RequestId and AnchorBase");
            RouteEnv blocked = new RouteEnv(root, "rec-blocked");
            File.WriteAllText(Path.Combine(blocked.Data, "delegation"), "a file where the folder should be");
            AutopilotRun.Session bad = AutopilotRun.NewObservedSession(blocked.Data, root, root, DateTime.UtcNow);
            Check(Throws(() => DelegatedRoute.WriteStart(blocked.Data, bad)), "a failing WriteStart throws, so the run is never started without its record");
            Check(Throws(() => DelegatedRoute.WriteStart(e.Data, new AutopilotRun.Session { RunId = "../x" })) && Throws(() => DelegatedRoute.WriteStart(e.Data, null)), "WriteStart refuses a run id that is not a launcher run id");

            // child records: a real child, read by the kernel
            string self = Process.GetCurrentProcess().MainModule.FileName;
            string cmd = Path.Combine(Environment.SystemDirectory, "cmd.exe");
            using (JobObject job = new JobObject())
            {
                ChildProcess live = ChildProcess.Start(cmd, "/c ping -n 8 127.0.0.1 > nul", root, new ProcessStartInfo().EnvironmentVariables, job);
                string childPath = DelegatedRoute.RunChildPath(e.Data, click.RunId);
                Check(DelegatedRoute.TryWriteChild(childPath, live, logger) && log.Count == 0, "TryWriteChild writes the child record of a started process");
                Dictionary<string, object> child = RtJson(childPath);
                Json.StrictNumber pid = child["pid"] as Json.StrictNumber, created = child["creation_filetime"] as Json.StrictNumber;
                long pidValue, createdValue;
                Check(RtStr(child, "schema") == "modops.route-child.v2" && RtFlag(child, "started", true) && child.Count == 4 && pid != null && created != null &&
                      pid.TryGetInt64(out pidValue) && pidValue == live.Id && created.TryGetInt64(out createdValue) && createdValue == live.CreationTimeUtc.ToFileTimeUtc(), "it holds the pid and the raw creation FILETIME of the launcher's own handle");
                long read;
                Check(DelegatedRoute.CreationFiletime(live.Id, out read) == DelegatedRoute.Liveness.Live && read == live.CreationTimeUtc.ToFileTimeUtc(),
                      "the review-10 L1F7 scenario: the creation_filetime that TryWriteChild writes equals what CreationFiletime(pid) reads, and the child is live");
                Check(!DelegatedRoute.TryWriteChild(childPath, live, logger) && log.Count == 1 && log[0].StartsWith(Lang.T("ap.child.unrecorded"), StringComparison.Ordinal),
                      "a second child record for the same path is refused, logged as ap.child.unrecorded, and does not throw");
                Check(job.Terminate(10000), "the test's own job ends the child");
                Check(live.WaitForExit() != 259 && DelegatedRoute.CreationFiletime(live.Id, out read) == DelegatedRoute.Liveness.Gone,
                      "the review-10 L1F7 scenario (r12): after the child exits, while the test still holds its handle, the record is not live (the exit check)");
                int exitedPid = live.Id;
                live.Dispose();
                System.Threading.Thread.Sleep(300);
                RecordingProcessApi recorder = new RecordingProcessApi();
                DelegatedRoute.Liveness gone = DelegatedRoute.CreationFiletime(recorder, exitedPid, out read);
                if (recorder.OpenedAny && !recorder.OpenedNull)
                {
                    // the pid was reused or a handle lingers: retry with a new child (r13, r14)
                    ChildProcess again = ChildProcess.Start(cmd, "/c exit 0", root, new ProcessStartInfo().EnvironmentVariables, job);
                    exitedPid = again.Id; again.WaitForExit(); again.Dispose();
                    System.Threading.Thread.Sleep(500);
                    recorder = new RecordingProcessApi();
                    gone = DelegatedRoute.CreationFiletime(recorder, exitedPid, out read);
                }
                Check(gone == DelegatedRoute.Liveness.Gone && recorder.OpenedNull && recorder.OpenError == 87,
                      "the real pid of an exited child whose handles are all closed gives Gone, and OpenProcess returned null with last error 87 (r13, r14)");
            }
            log.Clear();
            ChildProcess closed;
            using (JobObject job = new JobObject())
            {
                closed = ChildProcess.Start(cmd, "/c exit 0", root, new ProcessStartInfo().EnvironmentVariables, job);
                closed.WaitForExit();
                closed.Dispose();
            }
            Check(Throws(() => { long unused = closed.CreationTimeUtc.ToFileTimeUtc(); }), "a ChildProcess whose handle is closed throws when its creation time is read");
            bool wrote = true;
            try { wrote = DelegatedRoute.TryWriteChild(DelegatedRoute.RunChildPath(e.Data, routed.RunId), closed, logger); } catch (Exception) { wrote = true; Check(false, "TryWriteChild with a closed handle must not throw"); }
            Check(!wrote && log.Count == 1 && log[0].StartsWith(Lang.T("ap.child.unrecorded"), StringComparison.Ordinal) && !File.Exists(DelegatedRoute.RunChildPath(e.Data, routed.RunId)),
                  "the review-10 L0F0 scenario: a ChildProcess whose handle is closed leaves no child record, logs ap.child.unrecorded and does not throw");
            log.Clear();
            string denied = Path.Combine(blocked.Data, "delegation", "starts", "x.child.json");
            Check(!DelegatedRoute.TryWriteChild(denied, closed, logger) && !DelegatedRoute.TryWriteNotStarted(denied, logger) && log.Count == 2 && log.TrueForAll(l => l.StartsWith(Lang.T("ap.child.unrecorded"), StringComparison.Ordinal)),
                  "with the record path denied, neither TryWriteChild nor TryWriteNotStarted throws, and each logs ap.child.unrecorded");
            string notStarted = DelegatedRoute.RunChildPath(e.Data, next.RunId);
            Check(DelegatedRoute.TryWriteNotStarted(notStarted, logger), "TryWriteNotStarted writes the record of a start that never happens");
            Dictionary<string, object> ns = RtJson(notStarted);
            Check(ns.Count == 2 && RtStr(ns, "schema") == "modops.route-child.v2" && RtFlag(ns, "started", false), "it holds started false and no pid");
            // the catch of a failed start: only when the start record exists and the child record does not
            AutopilotRun.Session late = AutopilotRun.NewObservedSession(e.Data, root, root, DateTime.UtcNow);
            DelegatedRoute.TryWriteNotStartedAfterFailure(e.Data, late.RunId, logger);
            Check(!File.Exists(DelegatedRoute.RunChildPath(e.Data, late.RunId)), "no start record, no started-false record after a failure");
            DelegatedRoute.WriteStart(e.Data, late);
            DelegatedRoute.TryWriteNotStartedAfterFailure(e.Data, late.RunId, logger);
            Check(RtFlag(RtJson(DelegatedRoute.RunChildPath(e.Data, late.RunId)), "started", false), "a start record without a child record gets started false after a failure");
            string before = RtShaFile(DelegatedRoute.RunChildPath(e.Data, click.RunId));
            DelegatedRoute.TryWriteNotStartedAfterFailure(e.Data, click.RunId, logger);
            Check(RtShaFile(DelegatedRoute.RunChildPath(e.Data, click.RunId)) == before, "an existing child record is never replaced");

            // liveness mapping through the fake seam (r12, r13, r14)
            FakeProcessApi fake = new FakeProcessApi();
            fake.Live[100] = 5000; fake.Exited.Add(200); fake.OpenErrors[300] = 5; fake.OpenErrors[400] = 8; fake.OpenErrors[500] = 87;
            long ft;
            Check(DelegatedRoute.CreationFiletime(fake, 100, out ft) == DelegatedRoute.Liveness.Live && ft == 5000, "a process that exists and has not exited is Live with its raw creation FILETIME");
            Check(DelegatedRoute.CreationFiletime(fake, 200, out ft) == DelegatedRoute.Liveness.Gone, "an exited process whose object a handle keeps is Gone (WAIT_OBJECT_0)");
            Check(DelegatedRoute.CreationFiletime(fake, 300, out ft) == DelegatedRoute.Liveness.Failed, "a denied open (ERROR_ACCESS_DENIED) is Failed");
            Check(DelegatedRoute.CreationFiletime(fake, 400, out ft) == DelegatedRoute.Liveness.Failed, "an OpenProcess failure with any other error (8, ERROR_NOT_ENOUGH_MEMORY) is Failed, not Gone (r14)");
            Check(DelegatedRoute.CreationFiletime(fake, 500, out ft) == DelegatedRoute.Liveness.Gone && DelegatedRoute.CreationFiletime(fake, 600, out ft) == DelegatedRoute.Liveness.Gone, "only ERROR_INVALID_PARAMETER from OpenProcess means that no such pid exists");
            fake.WaitFails = true;
            Check(DelegatedRoute.CreationFiletime(fake, 100, out ft) == DelegatedRoute.Liveness.Failed, "WAIT_FAILED is Failed");
            fake.WaitFails = false; fake.TimesFail = true;
            Check(DelegatedRoute.CreationFiletime(fake, 100, out ft) == DelegatedRoute.Liveness.Failed, "an unreadable creation time is Failed");
            Check(fake.Calls.FindAll(c => c == "close").Count == 4, "every handle that was opened is closed (four of the eight queries opened one)");

            // Restore records
            string outDir = Path.Combine(e.Recovery, e.Run(7) + "-20261019T120000Z-0123abcd");
            string stem = DelegatedRoute.TryWriteRestoreIntent(e.Data, e.Run(7), outDir, logger);
            Check(stem != null && System.Text.RegularExpressions.Regex.IsMatch(stem, @"\A[0-9]{8}T[0-9]{13}Z-[0-9a-f]{32}\z"), "the Restore intent is written create-only as <utc>-<guid>.intent.json and returns its stem");
            Dictionary<string, object> intent = RtJson(Path.Combine(DelegatedRoute.RestoresFolder(e.Data), stem + ".intent.json"));
            Check(RtStr(intent, "schema") == "modops.restore-intent.v1" && RtStr(intent, "run_id") == e.Run(7) && RtStr(intent, "out") == outDir, "it holds the schema, the marker's run id and the out folder");
            LaunchRecovery.Result recovered = LaunchRecovery.Parse(new[] { "RECOVERED: RECOVERED; record: " + Path.Combine(outDir, "recovery-record.json") }, new string[0], 0);
            Check(recovered.Recovered, "the fixture Restore result parses as RECOVERED");
            Directory.CreateDirectory(outDir);
            File.WriteAllText(Path.Combine(outDir, "recovery-record.json"), "{\"result\":\"RECOVERED\",\"code\":\"RECOVERED\"}");
            Check(DelegatedRoute.TryWriteRestoreResult(e.Data, stem, e.Run(7), 0, recovered, outDir, logger), "TryWriteRestoreResult writes the result create-only");
            Dictionary<string, object> result = RtJson(Path.Combine(DelegatedRoute.RestoresFolder(e.Data), stem + ".result.json"));
            Check(RtStr(result, "schema") == "modops.restore-result.v1" && RtStr(result, "run_id") == e.Run(7) && RtStr(result, "result") == "RECOVERED" && RtStr(result, "code") == "RECOVERED" &&
                  RtStr(result, "out") == outDir && RtStr(result, "record_sha256") == RtShaFile(Path.Combine(outDir, "recovery-record.json")) && result["exit"] is Json.StrictNumber,
                  "it holds the run id, the exit, the parsed result and code, the out folder and the sha256 of its recovery-record.json");
            Check(!DelegatedRoute.TryWriteRestoreResult(e.Data, stem, e.Run(7), 0, recovered, outDir, logger), "a Restore result is never replaced");
            string stem2 = DelegatedRoute.TryWriteRestoreIntent(e.Data, e.Run(8), Path.Combine(e.Recovery, "missing"), logger);
            Check(DelegatedRoute.TryWriteRestoreNotStarted(e.Data, stem2, e.Run(8), Path.Combine(e.Recovery, "missing"), logger), "a Restore that did not start gets a NOT_STARTED result");
            Dictionary<string, object> notRun = RtJson(Path.Combine(DelegatedRoute.RestoresFolder(e.Data), stem2 + ".result.json"));
            Check(RtStr(notRun, "code") == "NOT_STARTED" && notRun["result"] == null && notRun["exit"] == null && RtStr(notRun, "record_sha256") == "absent", "NOT_STARTED holds no parsed result");
            string stem3 = DelegatedRoute.TryWriteRestoreIntent(e.Data, e.Run(9), Path.Combine(e.Recovery, "missing2"), logger);
            Check(DelegatedRoute.RestoreChildPath(e.Data, stem3) == Path.Combine(DelegatedRoute.RestoresFolder(e.Data), stem3 + ".child.json"), "the Restore child record sits beside its intent and result");
            log.Clear();
            string failing = DelegatedRoute.TryWriteRestoreIntent(blocked.Data, e.Run(1), outDir, logger);
            Check(failing == null && log.Count == 1 && log[0].StartsWith(Lang.T("ap.restore.unrecorded"), StringComparison.Ordinal) && !Directory.Exists(Path.Combine(blocked.Data, "delegation", "restores")),
                  "a failing intent writer returns null, logs ap.restore.unrecorded and writes nothing (r12): no Restore starts without its intent");
            Check(DelegatedRoute.TryWriteRestoreIntent(e.Data, "", outDir, logger) == null && DelegatedRoute.TryWriteRestoreIntent(e.Data, e.Run(1), "", logger) == null, "an intent needs the run id and the out folder");
        }

        // ---------------------------------------------------------------- Stop is durable: the press records, the stop entry, the failure markers and the result writers

        static int RtFiles(string folder) { return Directory.Exists(folder) ? Directory.GetFileSystemEntries(folder).Length : 0; }

        static void RouteStop(string root)
        {
            RouteEnv e = new RouteEnv(root, "stop");
            string stop = AutopilotRun.StopPath(e.Data);
            bool entry, press;
            string[] names; string problem;
            DelegatedRoute.WriteStop(e.Data, true, out entry, out press);
            Check(entry && press && AutopilotRun.PendingStop(e.Data).PlainFile && DelegatedRoute.TryListPresses(e.Data, out names, out problem) && names.Length == 1,
                  "WriteStop on a synthetic root creates the entry and exactly one stop record");
            DelegatedRoute.TryListPresses(e.Data, out names, out problem);
            DateTime when;
            Check(DelegatedRoute.PressKind(e.Data, names[0], out when) == "stop" && when > DateTime.UtcNow.AddMinutes(-5) && when <= DateTime.UtcNow.AddMinutes(1), "the record is a stop record with its time");
            Dictionary<string, object> record = RtJson(Path.Combine(DelegatedRoute.PressesFolder(e.Data), names[0]));
            Check(RtStr(record, "schema") == "modops.stop-press.v2" && RtStr(record, "kind") == "stop" && record.Count == 4 && record["pid"] is Json.StrictNumber, "it holds the schema, the kind, the time and the pid");
            DelegatedRoute.WriteStop(e.Data, false, out entry, out press);
            DelegatedRoute.TryListPresses(e.Data, out names, out problem);
            Check(entry && press && names.Length == 1, "with recordPress false it verifies the entry, reports pressRecorded true (r15) and creates no record (r12)");

            // RequestStop failing: a folder where the entry should be; the press is still recorded (r10)
            RouteEnv dirEntry = new RouteEnv(root, "stop-dir");
            Directory.CreateDirectory(AutopilotRun.StopPath(dirEntry.Data));
            DelegatedRoute.WriteStop(dirEntry.Data, true, out entry, out press);
            DelegatedRoute.TryListPresses(dirEntry.Data, out names, out problem);
            Check(!entry && press && names.Length == 1, "with RequestStop failing (an entry path that cannot be created) it still creates the record: entryWritten false, pressRecorded true");
            Check(DelegatedRoute.StopEntryMissing(AutopilotRun.PendingStop(dirEntry.Data)), "StopEntryMissing is true for an entry that is not a plain file");

            // the record path denied while the entry path works: only the press is unrecorded, and the failure marker can still be written
            RouteEnv denied = new RouteEnv(root, "stop-denied");
            Directory.CreateDirectory(DelegatedRoute.DelegationFolder(denied.Data));
            File.WriteAllText(DelegatedRoute.PressesFolder(denied.Data), "a file where the folder should be");
            DelegatedRoute.WriteStop(denied.Data, true, out entry, out press);
            Check(entry && !press && AutopilotRun.PendingStop(denied.Data).PlainFile, "with the record path denied and the entry path working it reports entryWritten true and pressRecorded false (r15)");
            Check(!DelegatedRoute.PressFailuresPresent(denied.Data) && DelegatedRoute.RecordPressFailure(denied.Data, "stop") && DelegatedRoute.PressFailuresPresent(denied.Data),
                  "a press whose record failed leaves a press-failure marker, and any entry in that folder is reported");
            Check(Throws(() => { bool a, b; DelegatedRoute.WriteStop("bad<root", true, out a, out b); }) == false, "WriteStop never throws");
            bool anEntry, aPress;
            DelegatedRoute.WriteStop("bad<root", true, out anEntry, out aPress);
            Check(!anEntry && !aPress && !DelegatedRoute.RecordPress("bad<root", "stop") && !DelegatedRoute.RecordPress(e.Data, "other"), "an unusable root writes nothing and reports both failures; an unknown kind is refused");

            // StopEntryMissing
            RouteEnv rows = new RouteEnv(root, "stop-rows");
            Check(DelegatedRoute.StopEntryMissing(AutopilotRun.PendingStop(rows.Data)), "StopEntryMissing is true for an entry that is not pending");
            Check(DelegatedRoute.StopEntryMissing(AutopilotRun.PendingStop("bad<root")) && DelegatedRoute.StopEntryMissing(null), "and for an Error (an unreadable ancestry) and for no entry object");
            AutopilotRun.RequestStop(rows.Data);
            Check(!DelegatedRoute.StopEntryMissing(AutopilotRun.PendingStop(rows.Data)), "and false for a pending plain entry");
            File.SetAttributes(AutopilotRun.StopPath(rows.Data), FileAttributes.ReadOnly);
            Check(!DelegatedRoute.StopEntryMissing(AutopilotRun.PendingStop(rows.Data)), "a read-only plain entry is a pending plain entry (RequestStop only verifies it)");
            File.SetAttributes(AutopilotRun.StopPath(rows.Data), FileAttributes.Normal);
            Check(DelegatedRoute.StopEntryMissing(new AutopilotRun.Entry { Pending = true, PlainFile = true, Error = "x" }) && DelegatedRoute.StopEntryMissing(new AutopilotRun.Entry { Pending = true, PlainFile = false }),
                  "an entry that reports an Error, or is pending but not plain, counts as missing");

            // Clear records and the sha
            RouteEnv clear = new RouteEnv(root, "stop-clear");
            DelegatedRoute.TryListPresses(clear.Data, out names, out problem);
            string empty = DelegatedRoute.PressesSha256(names);
            Check(empty == "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "the presses_sha256 of the empty list is the sha256 of the empty string");
            Check(DelegatedRoute.RecordPress(clear.Data, "clear"), "RecordPress(root, \"clear\") creates one clear record");
            DelegatedRoute.TryListPresses(clear.Data, out names, out problem);
            Check(names.Length == 1 && DelegatedRoute.PressKind(clear.Data, names[0], out when) == "clear" && DelegatedRoute.PressesSha256(names) != empty &&
                  DelegatedRoute.PressesSha256(names) == DelegatedRoute.Sha(names[0]), "and it changes presses_sha256 (the sha256 of the sorted names joined by LF)");
            DelegatedRoute.RecordPress(clear.Data, "stop");
            DelegatedRoute.TryListPresses(clear.Data, out names, out problem);
            Check(names.Length == 2 && string.CompareOrdinal(names[0], names[1]) < 0 && DelegatedRoute.PressesSha256(names) == DelegatedRoute.Sha(names[0] + "\n" + names[1]), "the names are ordinally sorted and joined by LF");
            Check(DelegatedRoute.MaxPresses == 65536, "the press-record cap is 65536 records");
            Check(!DelegatedRoute.TryListPresses(clear.Data, out names, out problem, 1) && problem == "STOP_STATE", "more records than the cap give STOP_STATE (the cap is a parameter here; the actions pass the real one)");
            File.WriteAllText(Path.Combine(DelegatedRoute.PressesFolder(clear.Data), "stray.txt"), "x");
            Check(!DelegatedRoute.TryListPresses(clear.Data, out names, out problem) && problem == "STOP_STATE", "an unknown entry in the press folder gives STOP_STATE");

            // the result writers carry both flags and never replace a result
            RouteEnv results = new RouteEnv(root, "stop-results");
            List<string> log = new List<string>();
            Check(DelegatedRoute.TryWriteCloseResult(results.Data, "request-close-1", RtSha(new byte[] { 1 }), false, true, false, log.Add), "the close hook's writer writes a result");
            Dictionary<string, object> r = RtJson(DelegatedRoute.ResultPath(results.Data, "request-close-1"));
            Check(RtStr(r, "code") == "REFUSED:OWNER_STOP" && RtFlag(r, "dispatched", false) && RtFlag(r, "press_unrecorded", true) && RtFlag(r, "stop_unwritten", false),
                  "the review-13 L0F0 scenario (host seam, r14): a press record failure at a close gives REFUSED:OWNER_STOP with press_unrecorded true and stop_unwritten false");
            Check(!DelegatedRoute.TryWriteCloseResult(results.Data, "request-close-1", null, true, false, false, log.Add) && RtStr(RtJson(DelegatedRoute.ResultPath(results.Data, "request-close-1")), "code") == "REFUSED:OWNER_STOP",
                  "it never replaces an existing result");
            Check(DelegatedRoute.TryWriteCloseResult(results.Data, "request-close-2", null, true, false, true, log.Add), "a close after a dispatch writes a result too");
            r = RtJson(DelegatedRoute.ResultPath(results.Data, "request-close-2"));
            Check(RtStr(r, "code") == "DISPATCHED_UNRECORDED" && RtFlag(r, "dispatched", true) && RtFlag(r, "stop_unwritten", true) && RtFlag(r, "press_unrecorded", false) && r["request_sha256"] == null,
                  "it writes DISPATCHED_UNRECORDED with \"dispatched\": true when its dispatched argument is true (r12), and carries stop_unwritten from its arguments (r14)");
            Check(DelegatedRoute.TryWriteResult(results.Data, "request-plain-1", RtSha(new byte[] { 2 }), "REFUSED:WORD_STALE", new List<string[]> { new[] { "resume", "REFUSED:WORD_STALE" } }, false, true, true, log.Add), "every other result writer takes the flags too");
            r = RtJson(DelegatedRoute.ResultPath(results.Data, "request-plain-1"));
            List<object> actions = r["actions"] as List<object>;
            Check(RtFlag(r, "press_unrecorded", true) && RtFlag(r, "stop_unwritten", true) && actions != null && actions.Count == 1 && RtStr(actions[0] as Dictionary<string, object>, "code") == "REFUSED:WORD_STALE" && RtStr(r, "schema") == "modops.delegation-result.v1",
                  "a refusal or failure result carries press_unrecorded and stop_unwritten as well (r15) and each action's code");
            // the review-13 L0F0 scenario end to end: the entry write fails at a close while the press record succeeds
            DelegatedRoute.WriteStop(dirEntry.Data, true, out entry, out press);
            DelegatedRoute.TryWriteCloseResult(results.Data, "request-close-3", null, false, !press, !entry, log.Add);
            r = RtJson(DelegatedRoute.ResultPath(results.Data, "request-close-3"));
            Check(RtFlag(r, "stop_unwritten", true) && RtFlag(r, "press_unrecorded", false), "the review-13 L0F0 scenario (host seam, r14): the entry write fails at a close while the press record succeeds, and the result carries stop_unwritten: true");
            // the review-10 L1F3 scenario: a close before the claim writes the stop entry and the result, and the same request file then gives REPLAY
            DelegatedRoute.Request closed = RtRequest("request-close-4", new DelegatedRoute.ActionSpec { Name = "start_observed", Downloads = e.Base });
            DelegatedRoute.WriteStop(results.Data, true, out entry, out press);
            DelegatedRoute.TryWriteCloseResult(results.Data, closed.RequestId, closed.Sha256, false, !press, !entry, log.Add);
            Check(entry && press && AutopilotRun.PendingStop(results.Data).Pending && DelegatedRoute.Claim(results.Data, closed, 1, null) == "REPLAY",
                  "the review-10 L1F3 scenario: a close before the claim writes the stop entry and the result, and the same request file then gives REPLAY");
            Check(DelegatedRoute.TryWriteSideResult(results.Data, "request-side-1", "early", "REFUSED:ENVIRONMENT", new List<string> { "PATH", "TEMP" }) && DelegatedRoute.TryWriteSideResult(results.Data, "request-side-1", "busy", "REFUSED:BUSY") &&
                  !DelegatedRoute.TryWriteSideResult(results.Data, "bad id", "early", "REFUSED:REQUEST") && !DelegatedRoute.TryWriteSideResult(results.Data, null, "early", "REFUSED:REQUEST"),
                  "early and busy results are side files named <request_id>.<kind>-<utc>-<pid>.json; nothing is written without a valid request_id");
            bool sawNames = false, sawBusy = false;
            foreach (string path in Directory.GetFiles(DelegatedRoute.ResultsFolder(results.Data), "request-side-1.*"))
            {
                string leaf = Path.GetFileName(path);
                Dictionary<string, object> side = RtJson(path);
                if (System.Text.RegularExpressions.Regex.IsMatch(leaf, @"\Arequest-side-1\.early-[0-9]{8}T[0-9]{9}Z-[0-9]+\.json\z")) { sawNames = side["names"] is List<object> && ((List<object>)side["names"]).Count == 2 && RtStr(side, "code") == "REFUSED:ENVIRONMENT"; }
                if (System.Text.RegularExpressions.Regex.IsMatch(leaf, @"\Arequest-side-1\.busy-[0-9]{8}T[0-9]{9}Z-[0-9]+\.json\z")) { sawBusy = true; }
            }
            Check(sawNames && sawBusy, "an environment refusal lists the names of the differing variables, never their values");
        }

        // ---------------------------------------------------------------- clear_stop and resume

        static DelegatedRoute.ActionSpec RtClearSpec(RouteEnv e, string wordTime)
        {
            long ticks; string id; string[] names; string problem;
            if (!DelegatedRoute.TryEntryBinding(e.Data, out ticks, out id) || !DelegatedRoute.TryListPresses(e.Data, out names, out problem)) { throw new InvalidOperationException("fixture"); }
            return new DelegatedRoute.ActionSpec { Name = "clear_stop", Word = RtWord("Yes, clear the stop entry.", wordTime), StopTicks = ticks, StopFileId = id, PressesSha = DelegatedRoute.PressesSha256(names) };
        }

        static string RtPressesSha(RouteEnv e)
        {
            string[] names; string problem;
            DelegatedRoute.TryListPresses(e.Data, out names, out problem);
            return DelegatedRoute.PressesSha256(names);
        }

        static void RouteStopActions(string root)
        {
            // clear_stop with matching state
            RouteEnv e = new RouteEnv(root, "clear-ok");
            AutopilotRun.RequestStop(e.Data);
            DelegatedRoute.RecordPress(e.Data, "stop");
            DelegatedRoute.ActionSpec spec = RtClearSpec(e, RtWordTime);
            DelegatedRoute.Context c = RtContext(e, RtRequest("request-clear-001", spec), null);
            string[] namesBefore; string problem;
            DelegatedRoute.TryListPresses(e.Data, out namesBefore, out problem);
            Check(DelegatedRoute.ClearStopAction(c, spec) == null && !AutopilotRun.PendingStop(e.Data).Pending, "clear_stop with matching state deletes the entry");
            string[] namesAfter;
            DelegatedRoute.TryListPresses(e.Data, out namesAfter, out problem);
            Check(string.Join("|", namesAfter) == string.Join("|", namesBefore) && c.BoundPresses.Count == 1 && c.BoundPresses[0] == spec.PressesSha, "the press records are kept as history, the route's clear writes none, and the bound presses are recorded");
            string[] audit = Directory.GetFiles(DelegatedRoute.AuditFolder(e.Data));
            Check(audit.Length == 2 && Array.Exists(audit, a => a.EndsWith("-intent.json", StringComparison.Ordinal)) && Array.Exists(audit, a => a.EndsWith("-outcome.json", StringComparison.Ordinal)), "an intent record and an outcome record are written");
            Dictionary<string, object> intent = RtJson(Array.Find(audit, a => a.EndsWith("-intent.json", StringComparison.Ordinal))), outcome = RtJson(Array.Find(audit, a => a.EndsWith("-outcome.json", StringComparison.Ordinal)));
            Check(RtStr(intent, "action") == "clear_stop" && RtStr(intent, "request_id") == "request-clear-001" && RtStr(outcome, "outcome") == "OK" && intent["word"] is Dictionary<string, object> &&
                  RtStr((Dictionary<string, object>)intent["word"], "text") == "Yes, clear the stop entry." && RtStr(intent, "exe_sha256") == new string('a', 64) && RtStr(intent, "phase") == "intent" && RtStr(outcome, "phase") == "outcome",
                  "the audit records carry the request, the action, the word verbatim, the outcome and the build facts");

            // a press after the read gives STOP_CHANGED
            RouteEnv changed = new RouteEnv(root, "clear-changed");
            AutopilotRun.RequestStop(changed.Data);
            spec = RtClearSpec(changed, RtWordTime);
            DelegatedRoute.RecordPress(changed.Data, "stop");
            c = RtContext(changed, RtRequest("request-clear-002", spec), null);
            Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:STOP_CHANGED" && AutopilotRun.PendingStop(changed.Data).Pending && RtFiles(DelegatedRoute.AuditFolder(changed.Data)) == 0,
                  "a press after the read gives STOP_CHANGED; the entry stays and nothing is audited");
            // including a press on an existing read-only entry: bytes retained, no throw (R3 A10 unchanged)
            RouteEnv readOnly = new RouteEnv(root, "clear-readonly");
            AutopilotRun.RequestStop(readOnly.Data);
            string stop = AutopilotRun.StopPath(readOnly.Data);
            File.WriteAllText(stop, "retain existing bytes");
            File.SetAttributes(stop, FileAttributes.ReadOnly);
            spec = RtClearSpec(readOnly, RtWordTime);
            bool entry, press;
            DelegatedRoute.WriteStop(readOnly.Data, true, out entry, out press);
            Check(entry && press && File.ReadAllText(stop) == "retain existing bytes" && (File.GetAttributes(stop) & FileAttributes.ReadOnly) != 0, "a press on an existing read-only entry only verifies it: no throw, bytes retained");
            c = RtContext(readOnly, RtRequest("request-clear-003", spec), null);
            Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:STOP_CHANGED" && File.Exists(stop), "and that press gives STOP_CHANGED");
            File.SetAttributes(stop, FileAttributes.Normal);

            // an entry deleted and created again with equal creation ticks but a new file identity
            RouteEnv again = new RouteEnv(root, "clear-identity");
            AutopilotRun.RequestStop(again.Data);
            spec = RtClearSpec(again, RtWordTime);
            File.Delete(AutopilotRun.StopPath(again.Data));
            using (FileStream spacer = File.Create(Path.Combine(again.Base, "spacer"))) { spacer.WriteByte(1); }
            AutopilotRun.RequestStop(again.Data);
            File.SetCreationTimeUtc(AutopilotRun.StopPath(again.Data), new DateTime(spec.StopTicks, DateTimeKind.Utc));
            long ticks2; string id2;
            DelegatedRoute.TryEntryBinding(again.Data, out ticks2, out id2);
            Check(ticks2 == spec.StopTicks && id2 != spec.StopFileId, "the re-created entry has the old creation ticks and a new file identity");
            c = RtContext(again, RtRequest("request-clear-004", spec), null);
            Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:STOP_CHANGED" && AutopilotRun.PendingStop(again.Data).Pending, "an entry deleted and re-created with equal creation ticks but a new file identity gives STOP_CHANGED");

            // NOT_PENDING, STOP_STATE and the freshness of the word
            RouteEnv none = new RouteEnv(root, "clear-none");
            spec = new DelegatedRoute.ActionSpec { Name = "clear_stop", Word = RtWord("clear", RtWordTime), StopTicks = 1, StopFileId = "00000001-0000000000000001", PressesSha = RtPressesSha(none) };
            c = RtContext(none, RtRequest("request-clear-005", spec), null);
            Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:NOT_PENDING", "clear_stop without an entry gives NOT_PENDING");
            Directory.CreateDirectory(AutopilotRun.StopPath(none.Data));
            Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:NOT_PENDING" && Directory.Exists(AutopilotRun.StopPath(none.Data)), "and so does an entry that is not a plain file (a stop folder is never deleted)");
            RouteEnv stale = new RouteEnv(root, "clear-stale");
            AutopilotRun.RequestStop(stale.Data);
            spec = RtClearSpec(stale, RtOldTime);
            c = RtContext(stale, RtRequest("request-clear-006", spec), null);
            Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:WORD_STALE" && AutopilotRun.PendingStop(stale.Data).Pending, "the review-10 L1F2 scenario: a word older than the stop entry's creation gives WORD_STALE for clear_stop");
            File.SetCreationTimeUtc(AutopilotRun.StopPath(stale.Data), new DateTime(2000, 1, 1, 0, 0, 0, DateTimeKind.Utc));
            DelegatedRoute.RecordPress(stale.Data, "stop");
            spec = RtClearSpec(stale, RtMidTime);
            Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:WORD_STALE" && AutopilotRun.PendingStop(stale.Data).Pending, "and a word older than the newest press record (the entry itself being older than the word) does too");
            spec = RtClearSpec(stale, RtWordTime);
            Check(DelegatedRoute.ClearStopAction(c, spec) == null, "a later word passes");
            RouteEnv stray = new RouteEnv(root, "clear-stray");
            AutopilotRun.RequestStop(stray.Data);
            spec = RtClearSpec(stray, RtWordTime);
            Directory.CreateDirectory(DelegatedRoute.PressesFolder(stray.Data));
            File.WriteAllText(Path.Combine(DelegatedRoute.PressesFolder(stray.Data), "stray.txt"), "x");
            c = RtContext(stray, RtRequest("request-clear-007", spec), null);
            Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:STOP_STATE" && AutopilotRun.PendingStop(stray.Data).Pending, "an unreadable press folder gives STOP_STATE and the entry stays");

            // the host's flags and the press-failure folder: OWNER_STOP and STOP_STATE for every action, before any write
            RouteEnv flags = new RouteEnv(root, "clear-flags");
            AutopilotRun.RequestStop(flags.Data);
            spec = RtClearSpec(flags, RtWordTime);
            DelegatedRoute.ActionSpec resume = new DelegatedRoute.ActionSpec { Name = "resume", Word = RtWord("resume", RtWordTime), PressesSha = spec.PressesSha };
            DelegatedRoute.Context owner = RtContext(flags, RtRequest("request-flags-001", spec), () => "REFUSED:OWNER_STOP");
            Check(DelegatedRoute.ClearStopAction(owner, spec) == "REFUSED:OWNER_STOP" && DelegatedRoute.ResumeAction(owner, resume) == "REFUSED:OWNER_STOP" && DelegatedRoute.ResolveRun(owner, new DelegatedRoute.ActionSpec { Name = "resolve_run", Word = spec.Word, Run = new DelegatedRoute.RunState { RunId = flags.Run(1) }, RestoreStates = new List<string>(), PressesSha = spec.PressesSha }) == "REFUSED:OWNER_STOP" &&
                  AutopilotRun.PendingStop(flags.Data).Pending && RtFiles(DelegatedRoute.AuditFolder(flags.Data)) == 0,
                  "the review-10 L1F0 scenarios: with the host's cancel or stopUnrecorded flag set, every action gives OWNER_STOP before any write");
            DelegatedRoute.RecordPressFailure(flags.Data, "stop");
            DelegatedRoute.Context marker = RtContext(flags, RtRequest("request-flags-002", spec), null);
            Check(DelegatedRoute.ClearStopAction(marker, spec) == "REFUSED:STOP_STATE" && DelegatedRoute.ResumeAction(marker, resume) == "REFUSED:STOP_STATE" && AutopilotRun.PendingStop(flags.Data).Pending,
                  "the review-10 L1F0 scenarios: a failed record writes a press-failure marker, and any marker makes every action give STOP_STATE");

            // the review-11 L1F0 scenarios: a Stop pressed while the status read is in flight (the late check flips)
            RouteEnv race = new RouteEnv(root, "clear-race");
            AutopilotRun.RequestStop(race.Data);
            spec = RtClearSpec(race, RtWordTime);
            foreach (int flipAt in new[] { 2, 3 })
            {
                int calls = 0;
                c = RtContext(race, RtRequest("request-race-00" + flipAt, spec), () => ++calls >= flipAt ? "REFUSED:OWNER_STOP" : null);
                Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:OWNER_STOP" && AutopilotRun.PendingStop(race.Data).Pending,
                      flipAt == 2 ? "the review-11 L1F0 scenario: a Stop pressed while clear_stop's status read is in flight gives OWNER_STOP at the late check, and the entry stays"
                                  : "the review-11 L1F0 scenario: a cancel set after the intent write and before the deletion's re-read gives OWNER_STOP, and the entry stays");
            }
            Check(RtFiles(DelegatedRoute.AuditFolder(race.Data)) == 2, "the cancel after the intent leaves an intent record and an outcome record that says so");

            // resume
            RouteEnv r = new RouteEnv(root, "resume");
            DelegatedRoute.RecordPress(r.Data, "stop");
            DelegatedRoute.RecordPress(r.Data, "clear");
            resume = new DelegatedRoute.ActionSpec { Name = "resume", Word = RtWord("Resume the route.", RtWordTime), PressesSha = RtPressesSha(r) };
            c = RtContext(r, RtRequest("request-resume-01", resume), null);
            Check(DelegatedRoute.ResumeAction(c, resume) == null && c.BoundPresses.Count == 1 && c.BoundPresses[0] == resume.PressesSha, "resume with matching presses and no stop entry passes and binds the presses");
            Check(RtFiles(DelegatedRoute.AuditFolder(r.Data)) == 2 && RtFiles(DelegatedRoute.PressesFolder(r.Data)) == 2 && !AutopilotRun.PendingStop(r.Data).Pending, "it writes no file but its intent and outcome records");
            AutopilotRun.RequestStop(r.Data);
            c = RtContext(r, RtRequest("request-resume-02", resume), null);
            Check(DelegatedRoute.ResumeAction(c, resume) == "REFUSED:OWNER_STOP" && c.BoundPresses.Count == 0, "the review-8 L1F2 scenario: resume with a stop entry present gives OWNER_STOP");
            File.Delete(AutopilotRun.StopPath(r.Data));
            DelegatedRoute.RecordPress(r.Data, "stop");
            Check(DelegatedRoute.ResumeAction(c, resume) == "REFUSED:STOP_CHANGED", "resume bound to presses that changed gives STOP_CHANGED");
            DelegatedRoute.ActionSpec older = new DelegatedRoute.ActionSpec { Name = "resume", Word = RtWord("Resume the route.", RtOldTime), PressesSha = RtPressesSha(r) };
            Check(DelegatedRoute.ResumeAction(c, older) == "REFUSED:WORD_STALE", "the review-10 L1F2 scenario: a word older than the newest press record gives WORD_STALE for resume");
        }

        // ---------------------------------------------------------------- the request, the owner's word, the claim and the used-word records

        static string RtWordJson(string text, string utc)
        {
            return "{\"text\":" + DelegatedRoute.Canon(text) + ",\"message_utc\":\"" + utc + "\"}";
        }

        static byte[] RtRequestBytes(string id, string actions, string tail = ",\"exit_when_done\":false")
        {
            return Encoding.UTF8.GetBytes("{\"schema\":\"modops.delegation-request.v2\",\"request_id\":\"" + id + "\",\"actions\":[" + actions + "]" + tail + "}");
        }

        static string RtHash(char c) { return new string(c, 64); }

        static string RtResume(string text, string utc = RtWordTime, string presses = null) { return "{\"action\":\"resume\",\"owner_word\":" + RtWordJson(text, utc) + ",\"presses_sha256\":\"" + (presses ?? RtHash('a')) + "\"}"; }

        static void RouteRequest(string root)
        {
            // the closed request document
            byte[] good = RtRequestBytes("request-parse-1", RtResume("yes, resume") + "," + "{\"action\":\"start_observed\",\"downloads\":\"C:" + B + B + "downloads\"}");
            DelegatedRoute.Request parsed = DelegatedRoute.ParseRequest(good);
            Check(parsed != null && parsed.RequestId == "request-parse-1" && parsed.Actions.Count == 2 && parsed.Actions[0].Name == "resume" && parsed.Actions[1].Name == "start_observed" && parsed.Sha256 == RtSha(good) && !parsed.ExitWhenDone &&
                  parsed.Actions[0].Word.Sha256 == DelegatedRoute.Sha("yes, resume\n" + RtWordTime) && parsed.Actions[1].Downloads == "C:" + B + "downloads", "a valid request parses: the actions in order, the word's canonical sha256 and the request sha256");
            foreach (string id in new[] { "short", new string('a', 65), "under_score1", "has space1", "" })
            { Check(DelegatedRoute.ParseRequest(RtRequestBytes(id, RtResume("w"))) == null, "request_id out of the form [A-Za-z0-9-]{8,64} is refused: " + Show(id)); }
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-2", RtResume("w"), ",\"exit_when_done\":true")).ExitWhenDone, "exit_when_done true is read");
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-3", RtResume("w"), ",\"exit_when_done\":\"yes\"")) == null && DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-3", RtResume("w"), "")) == null &&
                  DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-3", RtResume("w"), ",\"exit_when_done\":false,\"extra\":1")) == null, "exit_when_done must be a boolean; a missing or an extra top-level key is refused");
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-4", "")) == null && DelegatedRoute.ParseRequest(Encoding.UTF8.GetBytes("[]")) == null && DelegatedRoute.ParseRequest(new byte[0]) == null &&
                  DelegatedRoute.ParseRequest(Encoding.UTF8.GetBytes("{\"schema\":\"modops.delegation-request.v1\",\"request_id\":\"request-parse-5\",\"actions\":[],\"exit_when_done\":false}")) == null, "no actions, a non-object, an empty file and another schema are refused");
            string resumeJson = RtResume("w");
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-6", resumeJson.Replace("\"action\":\"resume\"", "\"action\":\"resume\",\"surprise\":1"))) == null &&
                  DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-6", resumeJson.Replace("\"message_utc\"", "\"extra\":1,\"message_utc\""))) == null, "unknown keys anywhere are refused: in an action and in the word");
            string start = "{\"action\":\"start_observed\",\"downloads\":\"C:" + B + B + "d\"}";
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-7", start + "," + resumeJson)) == null && DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-7", resumeJson + "," + resumeJson.Replace("\"w\"", "\"x\""))) == null,
                  "actions out of order, or the same action twice, are refused");
            string clearJson = "{\"action\":\"clear_stop\",\"owner_word\":" + RtWordJson("c", RtWordTime) + ",\"stop_entry\":{\"creation_utc_ticks\":638000000000000000,\"file_id\":\"00000001-0000000000000002\"},\"presses_sha256\":\"" + RtHash('a') + "\"}";
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-8", clearJson)) != null && DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-8", clearJson + "," + RtResume("r"))) == null,
                  "the review-8 L1F2 scenario: a request with both clear_stop and resume is refused at parse time");
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-9", clearJson.Replace("00000001-0000000000000002", "1-2"))) == null && DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-9", clearJson.Replace("638000000000000000", "-1"))) == null &&
                  DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-9", clearJson.Replace("638000000000000000", "6.38e17"))) == null, "a clear_stop binding needs a well-formed file identity and canonical ticks");
            string resolve = "{\"action\":\"resolve_run\",\"owner_word\":" + RtWordJson("r", RtWordTime) + ",\"run\":{\"run_id\":\"run-20261019T120000001Z-00000001\",\"start\":\"" + RtHash('b') + "\",\"child\":\"absent\",\"folder\":false,\"summary\":\"absent\"},\"restores\":[],\"presses_sha256\":\"" + RtHash('a') + "\"}";
            DelegatedRoute.Request rr = DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-a", resolve));
            Check(rr != null && rr.Actions[0].Run.RunId == "run-20261019T120000001Z-00000001" && rr.Actions[0].RestoreStates.Count == 0, "a resolve_run action carries the run state and the exact list of its Restore states");
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-b", resolve.Replace("\"folder\":false", "\"folder\":\"no\""))) == null && DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-b", resolve.Replace("\"absent\"", "\"ABSENT\""))) == null &&
                  DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-b", resolve.Replace("\"restores\":[]", "\"restores\":[{\"name\":\"x\"}]"))) == null, "a malformed run state or Restore state is refused");
            string consent = "{\"action\":\"grant_consent\",\"names\":[\"autopilot\"],\"owner_word\":" + RtWordJson("g", RtWordTime) + ",\"consent\":\"absent\",\"presses_sha256\":\"" + RtHash('a') + "\"}";
            DelegatedRoute.Request cr = DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-c", consent));
            Check(cr != null && cr.Actions[0].ConsentAbsent && cr.Actions[0].Names.Count == 1, "grant_consent with an absent consent binding parses");
            cr = DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-c", consent.Replace("\"consent\":\"absent\"", "\"consent\":{\"sha256\":\"" + RtHash('c') + "\",\"last_write_utc_ticks\":638000000000000001}")));
            Check(cr != null && !cr.Actions[0].ConsentAbsent && cr.Actions[0].ConsentTicks == 638000000000000001L && cr.Actions[0].ConsentSha == RtHash('c'), "and with the consent file's sha256 and ticks");
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-d", consent.Replace("[\"autopilot\"]", "[\"autopilot\",\"autopilot\"]"))) == null && DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-d", consent.Replace("[\"autopilot\"]", "[\"nothing\"]"))) == null &&
                  DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-d", consent.Replace("[\"autopilot\"]", "[]"))) == null && DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-d", consent.Replace("\"absent\"", "\"present\""))) == null,
                  "names must be consent names without repeats, and the consent binding is a hash pair or \"absent\"");

            // message_utc in any other form is refused at parse time; the text rules
            foreach (string stamp in new[] { "2026-10-19T12:00:00Z", "2026-10-19 12:00:00.000Z", "2026-10-19T12:00:00.000+00:00", "2026-10-19T12:00:00.0Z", "2026-13-40T12:00:00.000Z", "2026-02-30T12:00:00.000Z", "2026-10-19T24:00:00.000Z", "2026-10-19T12:00:00.000z", " 2026-10-19T12:00:00.000Z" })
            { Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-e", RtResume("w", stamp))) == null, "message_utc in the form '" + stamp + "' is refused (REQUEST)"); }
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-e", RtResume("w", "2026-10-19T12:00:00.000Z"))) != null, "message_utc exactly yyyy-MM-ddTHH:mm:ss.fffZ passes");
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-f", RtResume(""))) == null && DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-f", RtResume(new string('x', 4001)))) == null &&
                  DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-f", RtResume(new string('x', 4000)))) != null && DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-f", RtResume("   \n  "))) == null,
                  "a word has one to 4000 characters and some that are not white space");
            foreach (string text in new[] { "tab\there", "bell\a", "nul\0x", "lone\rcarriage", "escape\u001b", "c1\u0085control" })
            { Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-g", RtResume(text))) == null, "a control character in the word is refused: " + Show(text)); }
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-g", RtResume("two\nlines"))) != null && DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-g", RtResume("two\r\nlines"))) != null, "a newline, also as CRLF, is allowed");

            // CRLF and trailing white space do not make a new word; the same canonical word twice is refused before any write
            Check(DelegatedRoute.CanonicalWord("a  \r\nb \r\n\r\n", RtWordTime) == "a\nb\n" + RtWordTime && DelegatedRoute.CanonicalWord("a\nb", RtWordTime) == DelegatedRoute.CanonicalWord("a   \nb\t\n\n", RtWordTime), "CRLF and trailing white space do not make a new word");
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-h", RtResume("same word") + "," + "{\"action\":\"grant_consent\",\"names\":[\"autopilot\"],\"owner_word\":" + RtWordJson("same word", RtWordTime) + ",\"consent\":\"absent\",\"presses_sha256\":\"" + RtHash('a') + "\"}")) == null,
                  "a request whose actions carry the same canonical word twice is refused at parse time");
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-parse-h", RtResume("same word") + "," + "{\"action\":\"grant_consent\",\"names\":[\"autopilot\"],\"owner_word\":" + RtWordJson("same word", "2026-10-19T12:00:01.000Z") + ",\"consent\":\"absent\",\"presses_sha256\":\"" + RtHash('a') + "\"}")) != null,
                  "the same text at another instant is another word");
            Check(DelegatedRoute.PeekRequestId(RtRequestBytes("request-parse-i", "")) == "request-parse-i" && DelegatedRoute.PeekRequestId(RtRequestBytes("bad", "")) == null && DelegatedRoute.PeekRequestId(new byte[] { 1, 2 }) == null, "a valid request_id is found even when the rest of the request is refused");

            // the request file path rules
            RouteEnv e = new RouteEnv(root, "request-file");
            string folder = DelegatedRoute.RequestsFolder(e.Data);
            Directory.CreateDirectory(folder);
            string path = Path.Combine(folder, "one.json");
            File.WriteAllBytes(path, good);
            byte[] read;
            Check(DelegatedRoute.ReadRequestFile(e.Data, path, out read) == null && RtSha(read) == RtSha(good), "a plain request file directly in the requests folder is read once");
            File.WriteAllBytes(Path.Combine(e.Base, "elsewhere.json"), good);
            Directory.CreateDirectory(Path.Combine(folder, "nested"));
            File.WriteAllBytes(Path.Combine(folder, "nested", "two.json"), good);
            Check(DelegatedRoute.ReadRequestFile(e.Data, Path.Combine(e.Base, "elsewhere.json"), out read) == "REQUEST" && read == null && DelegatedRoute.ReadRequestFile(e.Data, Path.Combine(folder, "nested", "two.json"), out read) == "REQUEST" &&
                  DelegatedRoute.ReadRequestFile(e.Data, "one.json", out read) == "REQUEST" && DelegatedRoute.ReadRequestFile(e.Data, "", out read) == "REQUEST" && DelegatedRoute.ReadRequestFile(e.Data, null, out read) == "REQUEST" &&
                  DelegatedRoute.ReadRequestFile(e.Data, Path.Combine(folder, "absent.json"), out read) == "REQUEST" && DelegatedRoute.ReadRequestFile(e.Data, Path.Combine(folder, ".." + B + "requests" + B + "x" + B + ".." + B + "one.json"), out read) == null,
                  "a path outside the requests folder, in a sub-folder, relative, empty or absent is refused");
            File.WriteAllBytes(Path.Combine(folder, "big.json"), new byte[16 * 1024 + 1]);
            Check(DelegatedRoute.ReadRequestFile(e.Data, Path.Combine(folder, "big.json"), out read) == "REQUEST", "a request file over 16 KiB is refused");
            Directory.CreateDirectory(Path.Combine(folder, "folder.json"));
            Check(DelegatedRoute.ReadRequestFile(e.Data, Path.Combine(folder, "folder.json"), out read) == "REQUEST", "a folder is not a request file");
        }

        static void RouteClaim(string root)
        {
            RouteEnv e = new RouteEnv(root, "claim");
            DelegatedRoute.ActionSpec w1 = new DelegatedRoute.ActionSpec { Name = "resume", Word = RtWord("first word", RtWordTime), PressesSha = RtHash('a') };
            DelegatedRoute.ActionSpec w2 = new DelegatedRoute.ActionSpec { Name = "grant_consent", Word = RtWord("second word", RtWordTime), PressesSha = RtHash('a') };
            DelegatedRoute.Request one = RtRequest("request-claim-01", w1, w2);
            DelegatedRoute.Audit audit = new DelegatedRoute.Audit(e.Data, one.RequestId, one.Sha256);
            Check(DelegatedRoute.Claim(e.Data, one, 4242, audit) == null, "a request claims: delegation\\claims\\<request_id>.json, create-only");
            Dictionary<string, object> claim = RtJson(Path.Combine(DelegatedRoute.ClaimsFolder(e.Data), "request-claim-01.json"));
            Check(RtStr(claim, "request_sha256") == one.Sha256 && claim["pid"] is Json.StrictNumber && RtStr(claim, "request_id") == "request-claim-01", "it holds the request sha256, the pid and the time");
            Check(File.Exists(DelegatedRoute.WordPath(e.Data, w1.Word.Sha256)) && File.Exists(DelegatedRoute.WordPath(e.Data, w2.Word.Sha256)), "and right after it the used-word records of every word (all created before any check)");
            Dictionary<string, object> used = RtJson(DelegatedRoute.WordPath(e.Data, w1.Word.Sha256));
            Check(RtStr(used, "request_id") == "request-claim-01" && RtStr(used, "action") == "resume" && RtStr(used, "sha256") == w1.Word.Sha256, "a used-word record holds the request_id, the action and the sha256");
            string[] audits = Directory.GetFiles(DelegatedRoute.AuditFolder(e.Data));
            Check(audits.Length == 2 && Array.TrueForAll(audits, a => Path.GetFileName(a).Contains("-request-claim-01-0-")), "the claim and its used-word records are audited with an intent record before and an outcome record after (sequence 0)");
            Check(DelegatedRoute.Claim(e.Data, one, 4243, audit) == "REPLAY", "an existing claim for that request_id is a replay");
            DelegatedRoute.Request again = RtRequest("request-claim-02", w1);
            Check(DelegatedRoute.Claim(e.Data, again, 4244, new DelegatedRoute.Audit(e.Data, again.RequestId, again.Sha256)) == "WORD_USED" && File.Exists(Path.Combine(DelegatedRoute.ClaimsFolder(e.Data), "request-claim-02.json")),
                  "a word used by an earlier request gives WORD_USED before any action, and that request has claimed its other words (consumed whatever the outcome)");
            // a result or an audit record of the request_id is a replay too (the claim's own sequence 0 records are not)
            DelegatedRoute.Request viaResult = RtRequest("request-claim-03", new DelegatedRoute.ActionSpec { Name = "resume", Word = RtWord("third word", RtWordTime), PressesSha = RtHash('a') });
            DelegatedRoute.TryWriteResult(e.Data, viaResult.RequestId, viaResult.Sha256, "REFUSED:OWNER_STOP", null, false, false, false, null);
            Check(DelegatedRoute.Claim(e.Data, viaResult, 1, null) == "REPLAY" && !File.Exists(DelegatedRoute.WordPath(e.Data, viaResult.Actions[0].Word.Sha256)), "an existing result for the request_id is a replay, and consumes no word");
            DelegatedRoute.Request viaAudit = RtRequest("request-claim-04", new DelegatedRoute.ActionSpec { Name = "resume", Word = RtWord("fourth word", RtWordTime), PressesSha = RtHash('a') });
            DelegatedRoute.Audit other = new DelegatedRoute.Audit(e.Data, viaAudit.RequestId, viaAudit.Sha256);
            other.Write(0, "outcome", "claim", null, null, null, null, null, "OK");
            Check(DelegatedRoute.Claim(e.Data, viaAudit, 1, null) == null, "an audit record of sequence 0 (the claim's own) is not a replay");
            DelegatedRoute.Request viaLater = RtRequest("request-claim-05", new DelegatedRoute.ActionSpec { Name = "resume", Word = RtWord("fifth word", RtWordTime), PressesSha = RtHash('a') });
            new DelegatedRoute.Audit(e.Data, viaLater.RequestId, viaLater.Sha256).Write(1, "intent", "resume", null, null, null, null, null, null);
            Check(DelegatedRoute.Claim(e.Data, viaLater, 1, null) == "REPLAY", "an audit record of a later sequence for the request_id is a replay");
            // an early, busy or parse refusal consumes nothing
            RouteEnv quiet = new RouteEnv(root, "claim-quiet");
            DelegatedRoute.TryWriteSideResult(quiet.Data, "request-claim-06", "early", "REFUSED:JOB");
            DelegatedRoute.TryWriteSideResult(quiet.Data, "request-claim-06", "busy", "REFUSED:BUSY");
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-claim-06", RtResume("w", "nonsense"))) == null && !Directory.Exists(DelegatedRoute.WordsFolder(quiet.Data)) && !Directory.Exists(DelegatedRoute.ClaimsFolder(quiet.Data)),
                  "an early, busy or parse refusal consumes nothing: no claim and no used-word record exists");
            // a word refused with OWNER_STOP, then the owner's Clear, then the same word: WORD_USED
            RouteEnv owner = new RouteEnv(root, "claim-owner");
            AutopilotRun.RequestStop(owner.Data);
            DelegatedRoute.ActionSpec resume = new DelegatedRoute.ActionSpec { Name = "resume", Word = RtWord("careful word", RtWordTime), PressesSha = RtPressesSha(owner) };
            DelegatedRoute.Request first = RtRequest("request-owner-01", resume);
            Check(DelegatedRoute.Claim(owner.Data, first, 1, null) == null, "the first request claims its word");
            DelegatedRoute.Context refusing = RtContext(owner, first, () => "REFUSED:OWNER_STOP");
            Check(DelegatedRoute.ResumeAction(refusing, resume) == "REFUSED:OWNER_STOP", "and is refused with OWNER_STOP");
            File.Delete(AutopilotRun.StopPath(owner.Data));
            DelegatedRoute.RecordPress(owner.Data, "clear");
            Check(DelegatedRoute.Claim(owner.Data, RtRequest("request-owner-02", resume), 1, null) == "WORD_USED", "then the owner's Clear, then the same word: WORD_USED");
        }

        // ---------------------------------------------------------------- the watched sets, the quiet tests, the base, the anchors and the difference

        static string RtChildJson(long pid, long filetime) { return "{\"schema\":\"modops.route-child.v2\",\"started\":true,\"pid\":" + pid + ",\"creation_filetime\":" + filetime + "}"; }

        // one run under the data root: its folder, its summary text (null: none), its start record and its child record (null: none; "false": started false; otherwise raw JSON)
        static string RtMakeRun(RouteEnv e, int n, string summary, bool folder, bool start, string child)
        {
            string id = e.Run(n);
            Directory.CreateDirectory(DelegatedRoute.AutopilotFolder(e.Data));
            if (folder) { Directory.CreateDirectory(Path.Combine(DelegatedRoute.AutopilotFolder(e.Data), id)); }
            if (summary != null) { File.WriteAllText(DelegatedRoute.SummaryPathOf(e.Data, id), summary, new UTF8Encoding(false)); }
            if (start) { DelegatedRoute.WriteStart(e.Data, new AutopilotRun.Session { RunId = id, ObservedLaunch = true }); }
            if (child == "false") { DelegatedRoute.TryWriteNotStarted(DelegatedRoute.RunChildPath(e.Data, id), null); }
            else if (child != null) { Directory.CreateDirectory(DelegatedRoute.StartsFolder(e.Data)); File.WriteAllText(DelegatedRoute.RunChildPath(e.Data, id), child, new UTF8Encoding(false)); }
            return id;
        }

        static string RtRestoreFolder(RouteEnv e, int n, string record)
        {
            string name = e.Run(n) + "-20261019T120000Z-" + n.ToString("x8", CultureInfo.InvariantCulture);
            Directory.CreateDirectory(Path.Combine(e.Recovery, name));
            if (record != null) { File.WriteAllText(Path.Combine(e.Recovery, name, "recovery-record.json"), record, new UTF8Encoding(false)); }
            return name;
        }

        // a Restore record: its intent, and (kind) no result, NOT_STARTED, RECOVERED or ROLLBACK_FAILED
        static string RtRestoreRecord(RouteEnv e, int n, string kind)
        {
            string outDir = Path.Combine(e.Recovery, e.Run(n) + "-20261019T120000Z-" + n.ToString("x8", CultureInfo.InvariantCulture));
            string stem = DelegatedRoute.TryWriteRestoreIntent(e.Data, e.Run(n), outDir, null);
            if (kind == null) { return stem; }
            if (kind == "NOT_STARTED") { DelegatedRoute.TryWriteRestoreNotStarted(e.Data, stem, e.Run(n), outDir, null); return stem; }
            LaunchRecovery.Result r = kind == "RECOVERED" ? LaunchRecovery.Parse(new[] { "RECOVERED: RECOVERED; record: x" }, new string[0], 0) : LaunchRecovery.Parse(new[] { "ROLLBACK_FAILED: RUNTIME_RESTORE_FAILED; record: x" }, new string[0], 5);
            DelegatedRoute.TryWriteRestoreResult(e.Data, stem, e.Run(n), r.Exit, r, outDir, null);
            return stem;
        }

        static bool RtQuiet(RouteEnv e, string id)
        {
            DelegatedRoute.Listing l = DelegatedRoute.List(e.Data, e.Recovery);
            DelegatedRoute.RunState s;
            return l.Runs.TryGetValue(id, out s) && DelegatedRoute.QuietRun(e.Data, s);
        }

        const string RtRecovered = "{\"result\":\"RECOVERED\",\"code\":\"RECOVERED\"}";

        static void RouteQuiet(string root, string goldens)
        {
            string good = File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-FINAL-SIGNALS.json"));
            int counter = 0;
            Func<string, bool, bool, string, bool> quiet = delegate(string summary, bool folder, bool start, string child)
            {
                RouteEnv x = new RouteEnv(root, "quiet-" + (++counter));
                return RtQuiet(x, RtMakeRun(x, 1, summary, folder, start, child));
            };
            Check(quiet(good, true, true, "false") && quiet(good, true, false, null), "a clean final run is quiet, with or without a start record (a run that the CLI started has none)");
            Check(quiet(File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-REFUSED-DEFER.json")), true, true, "false"), "a DEFER summary is quiet");
            Check(quiet(SeriesSummaryJson("REFUSED", "STOPPED", 3, "STOPPED"), true, true, "false") && quiet(SeriesSummaryJson("FINAL", "DEFER", 4, "TOOLS_RUNNING"), true, false, null), "STOPPED and DEFER summaries (v3) are quiet");
            Check(quiet(LegacySummaryJson("FINAL", "TRIAL_INSTALLED_AUDITED", 0, "TRIAL_INSTALLED_AUDITED"), true, false, null), "a v2 summary of a CLI run is read with the legacy parser and is quiet");
            Check(!quiet(SeriesSummaryJson("FINAL", "FAIL", 1, "FAIL"), true, true, "false") && !quiet(SeriesSummaryJson("FINAL", "HARD_STOP", 1, "HARD_STOP"), true, true, "false") &&
                  !quiet(SeriesSummaryJson("FINAL", "ROLLBACK_FAILED", 5, "ROLLBACK_FAILED"), true, true, "false"), "each failing terminal is not quiet: FAIL, HARD_STOP, ROLLBACK_FAILED");
            Check(!quiet(SeriesSummaryJson("EXISTING", null, 3, "AUTOPILOT_RUN_EXISTS"), true, true, "false") && !quiet(SeriesSummaryJson("INTERRUPTED", null, 1, "HARD_STOP_INTERRUPTED"), true, true, "false"), "EXISTING and INTERRUPTED are not quiet");
            Check(!quiet(File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-FINAL-CRASH.json")), true, true, "false"), "a RESTORE_* runtime (and a crash) is not quiet");
            Check(!quiet(SeriesSummaryJson("FINAL", "DEFER", 4, "TOOLS_RUNNING").Replace("\"status\":\"PASS\"", "\"status\":\"CHANGED\""), true, true, "false"), "an alarm (a formal-save change) is not quiet");
            Check(!quiet(null, true, true, "false") && !quiet(good, false, true, "false") && !quiet(null, false, true, "false"), "a folder without a summary, a summary without a folder and a start record alone are not quiet");
            Check(!quiet("not json at all", true, true, "false") && !quiet(good.Replace("modops.autopilot-summary.v4", "modops.autopilot-summary.v9"), true, true, "false"), "an unreadable or unknown summary is not quiet");
            RouteEnv same = new RouteEnv(root, "quiet-changed");
            string id = RtMakeRun(same, 1, good, true, true, "false");
            DelegatedRoute.RunState state = DelegatedRoute.List(same.Data, same.Recovery).Runs[id];
            File.WriteAllText(DelegatedRoute.SummaryPathOf(same.Data, id), good + " ");
            Check(!DelegatedRoute.QuietRun(same.Data, state), "a summary that changed since the state was taken is not quiet");

            // Restore folders and Restore records
            RouteEnv r = new RouteEnv(root, "quiet-restore");
            string ok = RtRestoreFolder(r, 1, RtRecovered), failed = RtRestoreFolder(r, 2, "{\"result\":\"ROLLBACK_FAILED\",\"code\":\"RUNTIME_RESTORE_FAILED\"}"), none = RtRestoreFolder(r, 3, null),
                   halfway = RtRestoreFolder(r, 4, "{\"result\":\"RECOVERED\",\"code\":\"OTHER\"}"), junk = RtRestoreFolder(r, 5, "not json");
            string rec = RtRestoreRecord(r, 6, "RECOVERED"), bad = RtRestoreRecord(r, 7, "ROLLBACK_FAILED"), never = RtRestoreRecord(r, 8, "NOT_STARTED"), open = RtRestoreRecord(r, 9, null);
            DelegatedRoute.Listing l = DelegatedRoute.List(r.Data, r.Recovery);
            Check(l.Unknown.Count == 0 && l.Folders.Count == 5 && l.Records.Count == 4, "five Restore folders and four Restore records are listed, none unknown");
            Check(DelegatedRoute.QuietFolder(r.Recovery, l.Folders[ok]) && !DelegatedRoute.QuietFolder(r.Recovery, l.Folders[failed]) && !DelegatedRoute.QuietFolder(r.Recovery, l.Folders[none]) &&
                  !DelegatedRoute.QuietFolder(r.Recovery, l.Folders[halfway]) && !DelegatedRoute.QuietFolder(r.Recovery, l.Folders[junk]), "a Restore folder is quiet only with a record whose result and code are both RECOVERED");
            Check(DelegatedRoute.QuietRecord(r.Data, l.Records[rec]) && !DelegatedRoute.QuietRecord(r.Data, l.Records[bad]) && !DelegatedRoute.QuietRecord(r.Data, l.Records[never]) && !DelegatedRoute.QuietRecord(r.Data, l.Records[open]),
                  "a Restore record is quiet only with a RECOVERED result: ROLLBACK_FAILED, NOT_STARTED and an intent without a result are not");
            Check(l.Folders[none].Record == "absent" && l.Records[open].Result == "absent" && l.Records[never].Result != "absent" && l.Records[rec].Child == "absent", "the states hold absent for what does not exist");

            // unknown and unreadable entries
            RouteEnv u = new RouteEnv(root, "unknown");
            string run = RtMakeRun(u, 1, good, true, true, "false");
            File.WriteAllText(Path.Combine(DelegatedRoute.AutopilotFolder(u.Data), "stray.txt"), "x");
            Directory.CreateDirectory(Path.Combine(DelegatedRoute.AutopilotFolder(u.Data), "run-not-an-id"));
            File.WriteAllText(Path.Combine(DelegatedRoute.StartsFolder(u.Data), "other.json"), "{}");
            File.WriteAllText(Path.Combine(DelegatedRoute.StartsFolder(u.Data), "strange.child.json"), "{}");
            Directory.CreateDirectory(Path.Combine(u.Recovery, "not-a-restore-folder"));
            File.WriteAllText(Path.Combine(u.Recovery, "file.txt"), "x");
            string weird = DelegatedRoute.TryWriteRestoreIntent(u.Data, "weird-run", Path.Combine(u.Recovery, "x"), null);
            File.WriteAllText(Path.Combine(DelegatedRoute.RestoresFolder(u.Data), "20261019T1200000000000Z-00000000000000000000000000000001.result.json"), "{}");
            File.WriteAllText(Path.Combine(DelegatedRoute.RestoresFolder(u.Data), "loose.json"), "x");
            l = DelegatedRoute.List(u.Data, u.Recovery);
            string unknownText = string.Join("|", l.Unknown);
            foreach (string expected in new[] { "autopilot:stray.txt", "autopilot:run-not-an-id", "starts:other.json", "starts:strange.child.json", "recovery:not-a-restore-folder", "recovery:file.txt", "restore:" + weird, "restores:loose.json" })
            { Check(l.Unknown.Contains(expected), "an unknown entry is listed, never accepted: " + expected); }
            Check(l.Unknown.Contains("restore:20261019T1200000000000Z-00000000000000000000000000000001"), "a Restore result without an intent is unknown, and so is a record whose run id does not match the launcher pattern (review 10)");
            Check(l.Runs.ContainsKey(run) && l.Problem == null && !l.TooMany, "the run itself is still listed");
            Check(DelegatedRoute.TryBase(u.Data, u.Recovery) == null, "TryBase returns null while an unknown entry exists, so no anchor is written");
            File.WriteAllBytes(DelegatedRoute.SummaryPathOf(u.Data, run), new byte[DelegatedRoute.SummaryLimit + 1]);
            l = DelegatedRoute.List(u.Data, u.Recovery);
            Check(!l.Runs.ContainsKey(run) && l.Unknown.Contains("run:" + run), "a summary over its limit makes the run unreadable: it is unknown, never a state");
            Directory.CreateDirectory(Path.Combine(DelegatedRoute.AutopilotFolder(u.Data), "run-20261019T120000009Z-00000009.summary.json"));
            l = DelegatedRoute.List(u.Data, u.Recovery);
            Check(l.Unknown.Contains("autopilot:run-20261019T120000009Z-00000009.summary.json"), "a summary that is a folder is unknown");

            // the size bound
            RouteEnv many = new RouteEnv(root, "many");
            for (int i = 1; i <= 3; i++) { RtMakeRun(many, i, good, true, true, "false"); }
            Check(!DelegatedRoute.List(many.Data, many.Recovery, 3).TooMany && DelegatedRoute.List(many.Data, many.Recovery, 2).TooMany && DelegatedRoute.TryBase(many.Data, many.Recovery, 3) != null && DelegatedRoute.TryBase(many.Data, many.Recovery, 2) == null,
                  "TryBase returns null on more items than the bound in a set (the bound is 8192; a parameter here)");
            Check(DelegatedRoute.MaxItems == 8192, "the bound of a set is 8192 items");
            RouteEnv noPress = new RouteEnv(root, "base-presses");
            RtMakeRun(noPress, 1, good, true, true, "false");
            Directory.CreateDirectory(DelegatedRoute.PressesFolder(noPress.Data));
            File.WriteAllText(Path.Combine(DelegatedRoute.PressesFolder(noPress.Data), "stray.txt"), "x");
            Check(DelegatedRoute.TryBase(noPress.Data, noPress.Recovery) == null, "TryBase returns null when the press records cannot be listed");
            Check(DelegatedRoute.TryBase("bad<root", "bad<root") == null, "TryBase never throws: an unusable root gives null");
        }

        sealed class RouteFix
        {
            public RouteEnv Env; public AutopilotRun.Session Session; public byte[] Summary; public string Run, Folder, Record;
        }

        // an observed click run that ends clean, from the state in `e`: the base at the click, the start record before the run, the child record, the clean summary and (anchor) the anchor
        static RouteFix RtClickRun(RouteEnv e, string root, string goldens, bool anchor, RouteFix into = null)
        {
            string good = File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-FINAL-SIGNALS.json"));
            AutopilotRun.Session s = AutopilotRun.NewObservedSession(e.Data, root, root, DateTime.UtcNow);
            s.AnchorBase = DelegatedRoute.TryBase(e.Data, e.Recovery);
            Directory.CreateDirectory(s.RunDir);
            File.WriteAllText(s.SummaryPath, good, new UTF8Encoding(false));
            DelegatedRoute.WriteStart(e.Data, s);
            File.WriteAllText(DelegatedRoute.RunChildPath(e.Data, s.RunId), RtChildJson(1, 1));
            RouteFix f = into ?? new RouteFix { Env = e };
            f.Session = s; f.Summary = File.ReadAllBytes(s.SummaryPath);
            if (anchor) { DelegatedRoute.TryWriteAnchor(e.Data, s, 3, null); }
            return f;
        }

        static RouteFix RtAnchored(string root, string name, string goldens)
        {
            RouteEnv e = new RouteEnv(root, name);
            string good = File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-FINAL-SIGNALS.json"));
            RouteFix f = new RouteFix { Env = e };
            f.Run = RtMakeRun(e, 1, good, true, true, "false");
            f.Folder = RtRestoreFolder(e, 1, RtRecovered);
            f.Record = RtRestoreRecord(e, 2, "RECOVERED");
            DelegatedRoute.RecordPress(e.Data, "stop");
            return RtClickRun(e, root, goldens, true, f);
        }

        static void RouteAnchors(string root, string goldens)
        {
            RouteFix f = RtAnchored(root, "anchor", goldens);
            RouteEnv e = f.Env;
            AutopilotRun.RouteBase b = f.Session.AnchorBase;
            Check(b != null && b.Runs.Count == 1 && b.Runs.ContainsKey(f.Run) && b.Restores.Count == 2 && b.Restores.ContainsKey(f.Folder) && b.Restores.ContainsKey(f.Record) && b.PressNames.Length == 1 &&
                  b.PressesSha256 == DelegatedRoute.PressesSha256(b.PressNames), "a click start takes every quiet run and Restore and the presses as listed once");
            DelegatedRoute.AnchorDoc anchor = DelegatedRoute.ReadAnchor(e.Data, f.Session.RunId);
            Check(anchor != null && anchor.Runs.Count == 2 && anchor.Runs.ContainsKey(f.Run) && anchor.Runs.ContainsKey(f.Session.RunId) && anchor.Restores.Count == 2 && anchor.StartedBy == "click" && anchor.PressesSha == b.PressesSha256 &&
                  anchor.SummarySha == RtSha(f.Summary), "a clean click run writes its base states plus its own state");
            DelegatedRoute.RunState own = DelegatedRoute.List(e.Data, e.Recovery).Runs[f.Session.RunId];
            Check(anchor.Runs[f.Session.RunId] == own.CanonText() && own.Folder && own.Start != "absent" && own.Child != "absent" && own.Summary == RtSha(f.Summary), "its own state holds its start record, child record and summary sha256");
            byte[] list = File.ReadAllBytes(DelegatedRoute.PressListPath(e.Data, f.Session.RunId));
            Check(Encoding.UTF8.GetString(list) == string.Join("\n", b.PressNames) && RtSha(list) == anchor.PressesSha, "the press list holds exactly the base's PressNames, and its sha256 equals the anchor's presses_sha256");
            Dictionary<string, object> raw = RtJson(DelegatedRoute.AnchorPath(e.Data, f.Session.RunId));
            Check(RtStr(raw, "schema") == "modops.route-anchor.v4" && raw.Count == 7 && raw["entries"] is List<object> && raw["recovery"] is List<object>, "the anchor is the closed v4 document");
            List<string> log = new List<string>();
            string before = RtShaFile(DelegatedRoute.AnchorPath(e.Data, f.Session.RunId));
            Check(!DelegatedRoute.TryWriteAnchor(e.Data, f.Session, 3, log.Add) && RtShaFile(DelegatedRoute.AnchorPath(e.Data, f.Session.RunId)) == before && log.Count == 1 && log[0].StartsWith(Lang.T("ap.anchor.failed"), StringComparison.Ordinal),
                  "an existing anchor is not overwritten (and the failure is logged as ap.anchor.failed)");

            // the cases that write no anchor
            string signals = File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-FINAL-SIGNALS.json"));
            Func<Action<AutopilotRun.Session>, string, string, bool> variant = delegate(Action<AutopilotRun.Session> change, string summaryText, string reason)
            {
                RouteEnv v = new RouteEnv(root, "anchor-none-" + Guid.NewGuid().ToString("N").Substring(0, 6));
                RouteFix g = RtClickRun(v, root, goldens, false);
                if (summaryText != null) { File.WriteAllText(g.Session.SummaryPath, summaryText, new UTF8Encoding(false)); }
                change(g.Session);
                List<string> messages = new List<string>();
                bool written = DelegatedRoute.TryWriteAnchor(v.Data, g.Session, 3, messages.Add);
                return !written && !File.Exists(DelegatedRoute.AnchorPath(v.Data, g.Session.RunId)) && messages.Count == 1 && messages[0] == Lang.F("ap.anchor.none", reason);
            };
            Check(variant(x => { }, signals.Replace("\"status\":\"PASS\"", "\"status\":\"CHANGED\""), "SUMMARY"), "a run with an alarm (a formal-save change) writes no anchor and logs ap.anchor.none with the reason");
            Check(variant(x => { }, signals.Replace("\"status\":\"PASS\"", "\"status\":\"UNVERIFIED\""), "SUMMARY"), "a summary that is not clean (formal saves not PASS) writes no anchor");
            Check(variant(x => { }, File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-FINAL-CRASH.json")), "SUMMARY"), "a crash summary writes no anchor");
            Check(variant(x => { }, "not json", "SUMMARY"), "an unreadable summary writes no anchor");
            Check(variant(x => x.AnchorBase = null, null, "NO_BASE"), "a null base writes no anchor (the base was unknown at the start)");
            Check(variant(x => x.Orphan = true, null, "ORPHAN"), "an orphan-restored run writes no anchor");
            Check(variant(x => x.StartedBy = AutopilotRun.SeriesStart, null, "KIND"), "a run that is neither a click nor a route start writes no anchor");
            RouteEnv exit4 = new RouteEnv(root, "anchor-exit");
            RouteFix g4 = RtClickRun(exit4, root, goldens, false);
            Check(!DelegatedRoute.TryWriteAnchor(exit4.Data, g4.Session, 4, null) && !DelegatedRoute.TryWriteAnchor(exit4.Data, g4.Session, 1, null) && !File.Exists(DelegatedRoute.AnchorPath(exit4.Data, g4.Session.RunId)), "an exit other than 3 writes no anchor");
            List<string> silent = new List<string>();
            AutopilotRun.Session plain = AutopilotRun.NewSession(exit4.Data, root, root, DateTime.UtcNow);
            Check(!DelegatedRoute.TryWriteAnchor(exit4.Data, plain, 3, silent.Add) && !DelegatedRoute.TryWriteAnchor(exit4.Data, null, 3, silent.Add) && silent.Count == 0, "a series run, which is not observed, leaves no anchor and no log line");

            // a press created between the base capture and the anchor write is absent from the list (review-10 L1F1)
            RouteEnv late = new RouteEnv(root, "anchor-late");
            AutopilotRun.Session ls = AutopilotRun.NewObservedSession(late.Data, root, root, DateTime.UtcNow);
            ls.AnchorBase = DelegatedRoute.TryBase(late.Data, late.Recovery);
            DelegatedRoute.RecordPress(late.Data, "stop");
            Directory.CreateDirectory(ls.RunDir);
            File.WriteAllText(ls.SummaryPath, File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-FINAL-SIGNALS.json")), new UTF8Encoding(false));
            DelegatedRoute.WriteStart(late.Data, ls);
            Check(DelegatedRoute.TryWriteAnchor(late.Data, ls, 3, null), "the anchor is written from the base, not from the presses of the moment");
            DelegatedRoute.AnchorDoc la = DelegatedRoute.ReadAnchor(late.Data, ls.RunId);
            Check(la != null && File.ReadAllBytes(DelegatedRoute.PressListPath(late.Data, ls.RunId)).Length == 0 && la.PressesSha == DelegatedRoute.PressesSha256(new string[0]),
                  "the review-10 L1F1 scenario: a press created between the base capture and the anchor write is absent from the press list");
            string[] now; string problem;
            DelegatedRoute.TryListPresses(late.Data, out now, out problem);
            List<string> added = DelegatedRoute.UnwrittenStops(late.Data, new string[0]);
            Check(now.Length == 1 && added.Count == 1 && added[0] == now[0], "and the controller's reader lists it as added");

            // items that appeared during the run are left out, a changed base item keeps its recorded state
            RouteFix dur = RtAnchored(root, "anchor-during", goldens);
            // (the fixture wrote its anchor; build a second run on the same state to look at the base alone)
            RouteEnv e2 = dur.Env;
            string good = File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-FINAL-SIGNALS.json"));
            AutopilotRun.Session s2 = AutopilotRun.NewObservedSession(e2.Data, root, root, DateTime.UtcNow);
            s2.AnchorBase = DelegatedRoute.TryBase(e2.Data, e2.Recovery);
            string appeared = RtMakeRun(e2, 5, good, true, true, "false");
            string changedRun = dur.Run;
            File.WriteAllText(DelegatedRoute.SummaryPathOf(e2.Data, changedRun), good + "\n");
            Directory.CreateDirectory(s2.RunDir);
            File.WriteAllText(s2.SummaryPath, good, new UTF8Encoding(false));
            DelegatedRoute.WriteStart(e2.Data, s2);
            DelegatedRoute.TryWriteAnchor(e2.Data, s2, 3, null);
            DelegatedRoute.AnchorDoc da = DelegatedRoute.ReadAnchor(e2.Data, s2.RunId);
            Check(da != null && !da.Runs.ContainsKey(appeared) && da.Runs.ContainsKey(changedRun), "a run that appeared during the run is left out of the anchor");
            Check(da.Runs[changedRun] == s2.AnchorBase.Runs[changedRun] && da.Runs[changedRun] != DelegatedRoute.List(e2.Data, e2.Recovery).Runs[changedRun].CanonText(), "a base item that changed during the run keeps its recorded state, so the changed item blocks at the next check");
            DelegatedRoute.RouteVerdict dv = DelegatedRoute.CheckDifference(e2.Data, e2.Recovery, s2.RunId, File.ReadAllBytes(s2.SummaryPath), null);
            Check(dv.Code == "REFUSED:UNRESOLVED_RUN" && (dv.Detail == appeared || dv.Detail == changedRun), "and so does the run that appeared");

            // the largest anchor: 8192 items in each set at the largest item size is written and read back within the 8 MiB limit
            RouteEnv big = new RouteEnv(root, "anchor-big");
            AutopilotRun.Session bs = AutopilotRun.NewObservedSession(big.Data, root, root, DateTime.UtcNow);
            Directory.CreateDirectory(bs.RunDir);
            File.WriteAllText(bs.SummaryPath, good, new UTF8Encoding(false));
            DelegatedRoute.WriteStart(big.Data, bs);
            AutopilotRun.RouteBase huge = new AutopilotRun.RouteBase { PressNames = new string[0], PressesSha256 = DelegatedRoute.PressesSha256(new string[0]) };
            Func<int, string> bigId = delegate(int n) { return "run-20261019T" + n.ToString("000000000", CultureInfo.InvariantCulture) + "Z-" + n.ToString("x8", CultureInfo.InvariantCulture); };
            for (int i = 1; i < DelegatedRoute.MaxItems; i++)
            { huge.Runs[bigId(i)] = new DelegatedRoute.RunState { RunId = bigId(i), Start = RtHash('1'), Child = RtHash('2'), Summary = RtHash('3'), Folder = true }.CanonText(); }
            for (int i = 0; i < DelegatedRoute.MaxItems; i++)
            {
                string stemName = "20261019T120" + i.ToString("0000000000", CultureInfo.InvariantCulture) + "Z-" + i.ToString("x32", CultureInfo.InvariantCulture);
                huge.Restores[stemName] = new DelegatedRoute.RecordState { Name = stemName, RunId = bigId(i + 1), Intent = RtHash('4'), Child = RtHash('5'), Result = RtHash('6') }.CanonText();
            }
            bs.AnchorBase = huge;
            Check(huge.Runs.Count == DelegatedRoute.MaxItems - 1 && huge.Restores.Count == DelegatedRoute.MaxItems, "the fixture holds 8191 run states plus the run's own, and 8192 Restore states");
            Check(DelegatedRoute.TryWriteAnchor(big.Data, bs, 3, null), "an anchor with 8192 items in each set at the fixed maximum item size is written");
            long size = new FileInfo(DelegatedRoute.AnchorPath(big.Data, bs.RunId)).Length;
            DelegatedRoute.AnchorDoc bigDoc = DelegatedRoute.ReadAnchor(big.Data, bs.RunId);
            Check(size < 8 * 1024 * 1024 && size > 4 * 1024 * 1024 && bigDoc != null && bigDoc.Runs.Count == DelegatedRoute.MaxItems && bigDoc.Restores.Count == DelegatedRoute.MaxItems, "and read back within the 8 MiB limit (about " + (size / 1024 / 1024) + " MiB)");
            RouteEnv over = new RouteEnv(root, "anchor-over");
            AutopilotRun.Session os = AutopilotRun.NewObservedSession(over.Data, root, root, DateTime.UtcNow);
            Directory.CreateDirectory(os.RunDir);
            File.WriteAllText(os.SummaryPath, good, new UTF8Encoding(false));
            DelegatedRoute.WriteStart(over.Data, os);
            huge.Runs[bigId(DelegatedRoute.MaxItems)] = new DelegatedRoute.RunState { RunId = bigId(DelegatedRoute.MaxItems) }.CanonText();
            os.AnchorBase = huge;
            Check(!DelegatedRoute.TryWriteAnchor(over.Data, os, 3, null) && !File.Exists(DelegatedRoute.AnchorPath(over.Data, os.RunId)), "with more than 8192 items in a set no anchor is written");

            // a failed press-list write writes no anchor
            RouteEnv blockedList = new RouteEnv(root, "anchor-list");
            RouteFix bl = RtClickRun(blockedList, root, goldens, false);
            Directory.CreateDirectory(DelegatedRoute.PressListPath(blockedList.Data, bl.Session.RunId));
            List<string> failures = new List<string>();
            Check(!DelegatedRoute.TryWriteAnchor(blockedList.Data, bl.Session, 3, failures.Add) && !File.Exists(DelegatedRoute.AnchorPath(blockedList.Data, bl.Session.RunId)) && failures.Count == 1 && failures[0].StartsWith(Lang.T("ap.anchor.failed"), StringComparison.Ordinal),
                  "a failed write of the press list writes no anchor and logs ap.anchor.failed");
        }

        static void RouteDifference(string root, string goldens)
        {
            string good = File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-FINAL-SIGNALS.json"));
            RouteFix f = RtAnchored(root, "diff", goldens);
            RouteEnv e = f.Env;
            string id = f.Session.RunId;
            DelegatedRoute.RouteVerdict v = DelegatedRoute.CheckDifference(e.Data, e.Recovery, id, f.Summary, null);
            Check(v.Code == null && v.Base != null && v.Base.Runs.ContainsKey(id) && v.Base.Runs.ContainsKey(f.Run) && v.Base.Restores.Count == 2 && v.Base.PressesSha256 == DelegatedRoute.PressesSha256(v.Base.PressNames), "with only the anchor's states present, the route passes, and the session's base is the anchor's");
            // missing anchor, a changed summary sha256 and a wrong run_id
            Check(DelegatedRoute.CheckDifference(e.Data, e.Recovery, e.Run(77), f.Summary, null).Code == "REFUSED:NO_ANCHOR" && DelegatedRoute.CheckDifference(e.Data, e.Recovery, id, Encoding.UTF8.GetBytes("other"), null).Code == "REFUSED:NO_ANCHOR" &&
                  DelegatedRoute.CheckDifference(e.Data, e.Recovery, "not a run", f.Summary, null).Code == "REFUSED:NO_ANCHOR" && DelegatedRoute.CheckDifference(e.Data, e.Recovery, id, null, null).Code == "REFUSED:NO_ANCHOR",
                  "a missing anchor, a changed summary sha256 or a wrong run_id gives NO_ANCHOR");
            File.Copy(DelegatedRoute.AnchorPath(e.Data, id), DelegatedRoute.AnchorPath(e.Data, e.Run(88)));
            Check(DelegatedRoute.CheckDifference(e.Data, e.Recovery, e.Run(88), f.Summary, null).Code == "REFUSED:NO_ANCHOR", "an anchor that names another run is NO_ANCHOR");
            string anchorText = File.ReadAllText(DelegatedRoute.AnchorPath(e.Data, id));
            File.WriteAllText(DelegatedRoute.AnchorPath(e.Data, id), anchorText.Replace("\"schema\":\"modops.route-anchor.v4\"", "\"schema\":\"modops.route-anchor.v4\",\"extra\":1"));
            Check(DelegatedRoute.CheckDifference(e.Data, e.Recovery, id, f.Summary, null).Code == "REFUSED:NO_ANCHOR", "an anchor with an unknown key is NO_ANCHOR (the keys are closed)");
            File.WriteAllText(DelegatedRoute.AnchorPath(e.Data, id), anchorText);
            Check(DelegatedRoute.CheckDifference(e.Data, e.Recovery, id, f.Summary, null).Code == null, "the restored anchor passes again");

            // every other run blocks: a stopped, deferred or failed route run; a non-observed click run; a CLI run; an unknown name
            foreach (object[] row in new object[][] {
                new object[] { "a route run that was stopped before its launch (a STOPPED summary)", SeriesSummaryJson("REFUSED", "STOPPED", 3, "STOPPED"), true, true, "false" },
                new object[] { "a deferred route run (DEFER)", File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-REFUSED-DEFER.json")), true, true, "false" },
                new object[] { "a failed run", SeriesSummaryJson("FINAL", "FAIL", 1, "FAIL"), true, true, "false" },
                new object[] { "a non-observed click run", LegacySummaryJson("FINAL", "TRIAL_INSTALLED_AUDITED", 0, "TRIAL_INSTALLED_AUDITED"), true, true, "false" },
                new object[] { "a CLI run (no start record)", good, true, false, null },
                new object[] { "a run folder without a summary (still running or killed)", null, true, true, "false" },
                new object[] { "a start record alone (refused in the CLI preflight before its folder existed)", null, false, true, "false" } })
            {
                RouteFix g = RtAnchored(root, "diff-" + Guid.NewGuid().ToString("N").Substring(0, 6), goldens);
                string extra = RtMakeRun(g.Env, 9, (string)row[1], (bool)row[2], (bool)row[3], (string)row[4]);
                DelegatedRoute.RouteVerdict blocked = DelegatedRoute.CheckDifference(g.Env.Data, g.Env.Recovery, g.Session.RunId, g.Summary, null);
                Check(blocked.Code == "REFUSED:UNRESOLVED_RUN" && blocked.Detail == extra, "after the anchored run, " + (string)row[0] + " gives UNRESOLVED_RUN and names the run");
            }
            RouteFix named = RtAnchored(root, "diff-unknown", goldens);
            File.WriteAllText(Path.Combine(DelegatedRoute.AutopilotFolder(named.Env.Data), "stray.txt"), "x");
            Check(DelegatedRoute.CheckDifference(named.Env.Data, named.Env.Recovery, named.Session.RunId, named.Summary, null).Code == "REFUSED:UNRESOLVED_RUN", "an unknown name gives UNRESOLVED_RUN");
            RouteFix changed = RtAnchored(root, "diff-changed", goldens);
            File.WriteAllText(DelegatedRoute.SummaryPathOf(changed.Env.Data, changed.Run), good + "\n");
            Check(DelegatedRoute.CheckDifference(changed.Env.Data, changed.Env.Recovery, changed.Session.RunId, changed.Summary, null).Detail == changed.Run, "a run whose summary changed after the anchor gives UNRESOLVED_RUN");

            // Restores: a new folder or record blocks, whatever its result, until a clean click run takes it in; ROLLBACK_FAILED stays
            RouteFix r = RtAnchored(root, "diff-restore", goldens);
            string newFolder = RtRestoreFolder(r.Env, 11, RtRecovered);
            DelegatedRoute.RouteVerdict rv = DelegatedRoute.CheckDifference(r.Env.Data, r.Env.Recovery, r.Session.RunId, r.Summary, null);
            Check(rv.Code == "REFUSED:UNRESOLVED_RESTORE" && rv.Detail == newFolder, "any new Restore folder gives UNRESOLVED_RESTORE, whatever its result");
            string newRecord = RtRestoreRecord(r.Env, 12, "RECOVERED");
            string failedFolder = RtRestoreFolder(r.Env, 13, "{\"result\":\"ROLLBACK_FAILED\",\"code\":\"RUNTIME_RESTORE_FAILED\"}");
            string openRecord = RtRestoreRecord(r.Env, 14, null);
            Check(DelegatedRoute.CheckDifference(r.Env.Data, r.Env.Recovery, r.Session.RunId, r.Summary, null).Code == "REFUSED:UNRESOLVED_RESTORE", "and so does a new Restore record");
            RouteFix next = RtClickRun(r.Env, root, goldens, true);
            DelegatedRoute.AnchorDoc nextAnchor = DelegatedRoute.ReadAnchor(r.Env.Data, next.Session.RunId);
            Check(nextAnchor.Restores.ContainsKey(newFolder) && nextAnchor.Restores.ContainsKey(newRecord) && !nextAnchor.Restores.ContainsKey(failedFolder) && !nextAnchor.Restores.ContainsKey(openRecord),
                  "a clean click run takes the RECOVERED Restores in, and leaves out the ROLLBACK_FAILED one and the intent without a result");
            DelegatedRoute.RouteVerdict after = DelegatedRoute.CheckDifference(r.Env.Data, r.Env.Recovery, next.Session.RunId, next.Summary, null);
            Check(after.Code == "REFUSED:UNRESOLVED_RESTORE" && after.Detail == failedFolder, "a ROLLBACK_FAILED Restore stays blocking after a clean click run");
            File.WriteAllText(Path.Combine(DelegatedRoute.RestoresFolder(r.Env.Data), "loose.json"), "x");
            Check(DelegatedRoute.CheckDifference(r.Env.Data, r.Env.Recovery, next.Session.RunId, next.Summary, null).Code == "REFUSED:UNRESOLVED_RESTORE", "an unknown Restore entry gives UNRESOLVED_RESTORE too");
            RouteFix after2 = RtAnchored(root, "diff-unknown-click", goldens);
            File.WriteAllText(Path.Combine(DelegatedRoute.AutopilotFolder(after2.Env.Data), "stray.txt"), "x");
            RouteFix click2 = RtClickRun(after2.Env, root, goldens, true);
            Check(click2.Session.AnchorBase == null && !File.Exists(DelegatedRoute.AnchorPath(after2.Env.Data, click2.Session.RunId)), "an unknown name keeps blocking after a click run: the click takes no base, so it writes no anchor");

            // the presses (review-8 L1F2 and review-9 L1F2)
            RouteFix p = RtAnchored(root, "diff-presses", goldens);
            DelegatedRoute.RecordPress(p.Env.Data, "stop");
            DelegatedRoute.RecordPress(p.Env.Data, "clear");
            DelegatedRoute.RouteVerdict stopped = DelegatedRoute.CheckDifference(p.Env.Data, p.Env.Recovery, p.Session.RunId, p.Summary, null);
            Check(stopped.Code == "REFUSED:STOP_CHANGED", "a bare start_observed after a stop and a clear gives STOP_CHANGED");
            string newSha = RtPressesSha(p.Env);
            string run55 = RtMakeRun(p.Env, 55, null, false, true, "false");
            DelegatedRoute.Listing l55 = DelegatedRoute.List(p.Env.Data, p.Env.Recovery);
            DelegatedRoute.ActionSpec resolveSpec = new DelegatedRoute.ActionSpec { Name = "resolve_run", Word = RtWord("resolve", RtWordTime), Run = l55.Runs[run55], RestoreStates = DelegatedRoute.RestoreStatesOf(l55, run55), PressesSha = newSha };
            DelegatedRoute.Context ctx = RtContext(p.Env, RtRequest("request-presses-01", resolveSpec), null);
            Check(DelegatedRoute.ResolveRun(ctx, resolveSpec) == null && ctx.BoundPresses.Count == 0, "a resolve_run word bound to the new presses resolves its run and binds nothing for start_observed");
            Check(DelegatedRoute.CheckDifference(p.Env.Data, p.Env.Recovery, p.Session.RunId, p.Summary, ctx.BoundPresses).Code == "REFUSED:STOP_CHANGED",
                  "[resolve_run, start_observed] bound to the new presses gives STOP_CHANGED: only clear_stop and resume re-arm the presses check (the review-8 L1F2 and review-9 L1F2 scenarios; grant_consent binds nothing either)");
            DelegatedRoute.ActionSpec resume = new DelegatedRoute.ActionSpec { Name = "resume", Word = RtWord("resume the route", RtWordTime), PressesSha = newSha };
            DelegatedRoute.Context rc = RtContext(p.Env, RtRequest("request-presses-02", resume), null);
            Check(DelegatedRoute.ResumeAction(rc, resume) == null && rc.BoundPresses.Count == 1, "resume bound to the new presses passes");
            RouteFix q = RtAnchored(root, "diff-presses-ok", goldens);
            DelegatedRoute.RecordPress(q.Env.Data, "stop");
            DelegatedRoute.RecordPress(q.Env.Data, "clear");
            DelegatedRoute.ActionSpec resumeQ = new DelegatedRoute.ActionSpec { Name = "resume", Word = RtWord("resume the route", RtWordTime), PressesSha = RtPressesSha(q.Env) };
            DelegatedRoute.Context cq = RtContext(q.Env, RtRequest("request-presses-03", resumeQ), null);
            DelegatedRoute.ResumeAction(cq, resumeQ);
            DelegatedRoute.RouteVerdict pass = DelegatedRoute.CheckDifference(q.Env.Data, q.Env.Recovery, q.Session.RunId, q.Summary, cq.BoundPresses);
            Check(pass.Code == null && pass.Base.PressesSha256 == resumeQ.PressesSha && pass.Base.PressNames.Length == 3, "[resume, start_observed] bound to the new presses passes the presses check; the session's base holds the presses of that one listing");
            RouteFix cs = RtAnchored(root, "diff-presses-clear", goldens);
            AutopilotRun.RequestStop(cs.Env.Data);
            DelegatedRoute.RecordPress(cs.Env.Data, "stop");
            DelegatedRoute.ActionSpec clearSpec = RtClearSpec(cs.Env, RtWordTime);
            DelegatedRoute.Context cc = RtContext(cs.Env, RtRequest("request-presses-04", clearSpec), null);
            Check(DelegatedRoute.ClearStopAction(cc, clearSpec) == null && DelegatedRoute.CheckDifference(cs.Env.Data, cs.Env.Recovery, cs.Session.RunId, cs.Summary, cc.BoundPresses).Code == null &&
                  DelegatedRoute.CheckDifference(cs.Env.Data, cs.Env.Recovery, cs.Session.RunId, cs.Summary, null).Code == "REFUSED:STOP_CHANGED", "[clear_stop, start_observed] bound to the new presses passes the presses check, and a bare start_observed still does not");
            Check(DelegatedRoute.CheckDifference(p.Env.Data, p.Env.Recovery, p.Session.RunId, p.Summary, null, 1).Code == "REFUSED:ROUTE_STATE", "more items than the bound in a set give ROUTE_STATE");

            // the review-6 scenarios as named tests
            RouteFix s6 = RtAnchored(root, "review6-a", goldens);
            RtMakeRun(s6.Env, 20, SeriesSummaryJson("REFUSED", "STOPPED", 3, "STOPPED"), true, true, "false");
            AutopilotRun.RequestStop(s6.Env.Data);
            DelegatedRoute.RecordPress(s6.Env.Data, "stop");
            File.Delete(AutopilotRun.StopPath(s6.Env.Data));
            DelegatedRoute.RecordPress(s6.Env.Data, "clear");
            Check(DelegatedRoute.CheckDifference(s6.Env.Data, s6.Env.Recovery, s6.Session.RunId, s6.Summary, null).Code == "REFUSED:UNRESOLVED_RUN", "review 6: route run, owner Stop before launch, owner Clear: start_observed gives UNRESOLVED_RUN");
            RouteFix s6b = RtAnchored(root, "review6-b", goldens);
            RtMakeRun(s6b.Env, 21, File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-REFUSED-DEFER.json")), true, true, "false");
            RtMakeRun(s6b.Env, 22, File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-REFUSED-DEFER.json")), true, true, "false");
            Check(DelegatedRoute.CheckDifference(s6b.Env.Data, s6b.Env.Recovery, s6b.Session.RunId, s6b.Summary, null).Detail == s6b.Env.Run(21), "review 6: N deferred route runs: the second start is refused (the first deferred run already blocks)");
            RouteFix s6c = RtAnchored(root, "review6-c", goldens);
            RtMakeRun(s6c.Env, 23, SeriesSummaryJson("FINAL", "ROLLBACK_FAILED", 5, "ROLLBACK_FAILED"), true, true, "false");
            RouteFix s6c2 = RtClickRun(s6c.Env, root, goldens, true);
            Check(DelegatedRoute.CheckDifference(s6c.Env.Data, s6c.Env.Recovery, s6c2.Session.RunId, s6c2.Summary, null).Detail == s6c.Env.Run(23), "review 6: a ROLLBACK_FAILED run before a clean click run stays blocking");
        }

        // ---------------------------------------------------------------- resolve_run and the liveness of a run or a Restore

        static DelegatedRoute.ActionSpec RtResolveSpec(RouteEnv e, string runId, string word, string wordTime = RtWordTime, string presses = null)
        {
            DelegatedRoute.Listing l = DelegatedRoute.List(e.Data, e.Recovery);
            return new DelegatedRoute.ActionSpec { Name = "resolve_run", Word = RtWord(word, wordTime), Run = DelegatedRoute.CurrentRun(l, runId), RestoreStates = DelegatedRoute.RestoreStatesOf(l, runId), PressesSha = presses ?? RtPressesSha(e) };
        }

        static DelegatedRoute.Context RtResolveContext(RouteEnv e, string requestId, DelegatedRoute.ActionSpec spec, FakeProcessApi fake)
        {
            DelegatedRoute.Context c = RtContext(e, RtRequest(requestId, spec), null);
            c.Process = fake;
            return c;
        }

        static string RtLockPath(RouteEnv e, string id) { return DelegatedRoute.LockPathOf(e.Data, id); }

        static void RouteResolve(string root, string goldens)
        {
            string good = File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-FINAL-SIGNALS.json"));
            FakeProcessApi fake = new FakeProcessApi();
            RouteEnv e = new RouteEnv(root, "resolve");
            string id = RtMakeRun(e, 2, null, false, true, "false");
            DelegatedRoute.ActionSpec spec = RtResolveSpec(e, id, "I read the run and its start record; resolve it.");
            DelegatedRoute.Context c = RtResolveContext(e, "request-resolve-01", spec, fake);
            Check(DelegatedRoute.ResolveRun(c, spec) == null, "a matching binding resolves the run");
            string d = DelegatedRoute.BoundDigest(spec.Run, spec.RestoreStates, spec.PressesSha), record = DelegatedRoute.ResolvedPath(e.Data, id, d);
            Dictionary<string, object> doc = RtJson(record);
            Check(File.Exists(record) && Path.GetFileName(record) == id + "." + d + ".json" && RtStr(doc, "run_id") == id && RtStr(doc, "d") == d && RtStr(doc, "word_sha256") == spec.Word.Sha256 && RtStr(doc, "request_id") == "request-resolve-01" &&
                  RtStr(doc, "presses_sha256") == spec.PressesSha && doc["bound"] is Dictionary<string, object>, "it writes delegation\\resolved\\<run_id>.<d>.json with the run id, the bound state, <d>, the word's sha256 and the request_id");
            Check(DelegatedRoute.ReadResolved(e.Data).Count == 1 && RtFiles(DelegatedRoute.AuditFolder(e.Data)) == 2, "the record reads back, and an intent and an outcome record were written");
            Check(DelegatedRoute.ResolveRun(c, spec) == "REFUSED:REPLAY", "the same bound state twice gives REPLAY");
            DelegatedRoute.Listing l = DelegatedRoute.List(e.Data, e.Recovery);
            Check(DelegatedRoute.AcceptedBy(l, DelegatedRoute.ReadResolved(e.Data)).Runs.Contains(id), "a counting record accepts the run");
            // the run changes: the old record no longer counts
            File.WriteAllText(DelegatedRoute.SummaryPathOf(e.Data, id), SeriesSummaryJson("FINAL", "FAIL", 1, "FAIL"));
            l = DelegatedRoute.List(e.Data, e.Recovery);
            Check(!DelegatedRoute.AcceptedBy(l, DelegatedRoute.ReadResolved(e.Data)).Runs.Contains(id), "a run that changes later is no longer accepted by the old record");
            Check(DelegatedRoute.ResolveRun(c, spec) == "REFUSED:RUN_CHANGED", "and the old binding gives RUN_CHANGED");
            DelegatedRoute.ActionSpec second = RtResolveSpec(e, id, "The run changed; I resolve it again.");
            Check(DelegatedRoute.ResolveRun(RtResolveContext(e, "request-resolve-02", second, fake), second) == null && Directory.GetFiles(DelegatedRoute.ResolvedFolder(e.Data)).Length == 2, "a new word for the new state writes a new record under a new <d>");

            // RUN_CHANGED for a Restore that appeared, NOT_PENDING, STOP_CHANGED
            string run3 = RtMakeRun(e, 3, null, false, true, "false");
            DelegatedRoute.ActionSpec bound3 = RtResolveSpec(e, run3, "resolve run three");
            RtRestoreRecord(e, 3, "RECOVERED");
            Check(DelegatedRoute.ResolveRun(RtResolveContext(e, "request-resolve-03", bound3, fake), bound3) == "REFUSED:RUN_CHANGED", "a changed Restore list gives RUN_CHANGED");
            DelegatedRoute.ActionSpec withRestore = RtResolveSpec(e, run3, "resolve run three with its Restore");
            Check(withRestore.RestoreStates.Count == 1 && DelegatedRoute.ResolveRun(RtResolveContext(e, "request-resolve-04", withRestore, fake), withRestore) == null, "the exact list of the run's Restore states is part of the binding, and then resolves");
            l = DelegatedRoute.List(e.Data, e.Recovery);
            DelegatedRoute.Accepted acc = DelegatedRoute.AcceptedBy(l, DelegatedRoute.ReadResolved(e.Data));
            Check(acc.Runs.Contains(run3) && acc.Restores.Count == 1, "a record that counts accepts the run and those Restores");
            DelegatedRoute.ActionSpec active = RtResolveSpec(e, id, "resolve while active");
            DelegatedRoute.Context live = RtResolveContext(e, "request-resolve-05", active, fake);
            live.ActiveRunId = id;
            Check(DelegatedRoute.ResolveRun(live, active) == "REFUSED:NOT_PENDING", "an active session's run gives NOT_PENDING");
            DelegatedRoute.ActionSpec unknown = RtResolveSpec(e, e.Run(99), "resolve nothing");
            Check(DelegatedRoute.ResolveRun(RtResolveContext(e, "request-resolve-06", unknown, fake), unknown) == "REFUSED:NOT_PENDING", "a run id that is in neither watched set gives NOT_PENDING");
            string run4 = RtMakeRun(e, 4, null, false, true, "false");
            DelegatedRoute.ActionSpec presses = RtResolveSpec(e, run4, "resolve run four", RtWordTime, RtHash('9'));
            Check(DelegatedRoute.ResolveRun(RtResolveContext(e, "request-resolve-07", presses, fake), presses) == "REFUSED:STOP_CHANGED", "presses that changed give STOP_CHANGED");
            string run5 = RtMakeRun(e, 5, null, false, true, "false");
            File.WriteAllBytes(DelegatedRoute.SummaryPathOf(e.Data, run5), new byte[DelegatedRoute.SummaryLimit + 1]);
            DelegatedRoute.ActionSpec unreadable = new DelegatedRoute.ActionSpec { Name = "resolve_run", Word = RtWord("resolve unreadable", RtWordTime), Run = new DelegatedRoute.RunState { RunId = run5, Folder = false, Start = RtHash('8') }, RestoreStates = new List<string>(), PressesSha = RtPressesSha(e) };
            Check(DelegatedRoute.ResolveRun(RtResolveContext(e, "request-resolve-08", unreadable, fake), unreadable) == "REFUSED:RUN_CHANGED", "an unreadable summary gives RUN_CHANGED: it is never resolvable");

            // freshness: the word must be later than the newest bound file
            string run6 = RtMakeRun(e, 6, null, false, true, "false");
            DelegatedRoute.ActionSpec stale = RtResolveSpec(e, run6, "an early word", RtMidTime);
            Check(DelegatedRoute.ResolveRun(RtResolveContext(e, "request-resolve-09", stale, fake), stale) == "REFUSED:WORD_STALE" && Directory.GetFiles(DelegatedRoute.ResolvedFolder(e.Data)).Length == 3,
                  "the review-10 L1F2 scenario: a word earlier than the newest bound file's last write gives WORD_STALE for resolve_run");
            DelegatedRoute.ActionSpec later = RtResolveSpec(e, run6, "a later word", RtWordTime);
            Check(DelegatedRoute.ResolveRun(RtResolveContext(e, "request-resolve-10", later, fake), later) == null, "a later word passes");
            string run7 = RtMakeRun(e, 7, null, false, true, "false");
            DelegatedRoute.RecordPress(e.Data, "stop");
            DelegatedRoute.ActionSpec afterPress = RtResolveSpec(e, run7, "after a press", RtMidTime);
            File.SetLastWriteTimeUtc(DelegatedRoute.StartPath(e.Data, run7), new DateTime(2000, 1, 1, 0, 0, 0, DateTimeKind.Utc));
            File.SetLastWriteTimeUtc(DelegatedRoute.RunChildPath(e.Data, run7), new DateTime(2000, 1, 1, 0, 0, 0, DateTimeKind.Utc));
            Check(DelegatedRoute.ResolveRun(RtResolveContext(e, "request-resolve-11", afterPress, fake), afterPress) == "REFUSED:WORD_STALE", "a word earlier than the newest press record gives WORD_STALE for resolve_run");

            // liveness through the process seam (r10, r12, r13, r14)
            long created = 7777;
            string childLive = RtChildJson(4242, created);
            Func<string, int, string, bool, string, string> resolveWith = delegate(string name, int n, string child, bool restoreOnly, string requestId)
            {
                RouteEnv x = new RouteEnv(root, "live-" + name);
                string rid = RtMakeRun(x, n, null, false, true, child);
                DelegatedRoute.ActionSpec s = RtResolveSpec(x, rid, "resolve " + name);
                return DelegatedRoute.ResolveRun(RtResolveContext(x, requestId, s, fake), s);
            };
            fake.Live[4242] = created;
            Check(resolveWith("live", 2, childLive, false, "request-live-001") == "REFUSED:RUN_LIVE", "the review-9 L1F0 scenario: a crashed launcher (no live launcher process) with a live child gives RUN_LIVE");
            fake.Live.Remove(4242); fake.Exited.Add(4242);
            Check(resolveWith("exited", 2, childLive, false, "request-live-002") == null, "r12: an exited process with the same creation time, its handle still open, is not live");
            fake.Exited.Remove(4242); fake.Live[4242] = created + 1;
            Check(resolveWith("reuse", 2, childLive, false, "request-live-003") == null, "the same pid with another creation time (a reused pid) is not live");
            fake.Live[4242] = created; fake.OpenErrors[4242] = 5;
            Check(resolveWith("denied", 2, childLive, false, "request-live-004") == "REFUSED:RUN_LIVE", "a denied open (ERROR_ACCESS_DENIED) through the seam gives RUN_LIVE");
            fake.OpenErrors.Clear(); fake.Live.Remove(4242);
            Check(resolveWith("gone", 2, childLive, false, "request-live-005") == null, "a pid that does not exist is not live");
            Check(resolveWith("not-started", 2, "false", false, "request-live-006") == null, "started false is not live");
            Check(resolveWith("no-child", 2, null, false, "request-live-007") == "REFUSED:RUN_LIVE", "a start record without a child record gives RUN_LIVE");
            Check(resolveWith("bad-child", 2, "{\"schema\":\"x\"}", false, "request-live-008") == "REFUSED:RUN_LIVE" && resolveWith("bad-child2", 2, RtChildJson(0, 1), false, "request-live-009") == "REFUSED:RUN_LIVE",
                  "an unreadable child record, or one without a usable pid, gives RUN_LIVE");
            fake.WaitFails = true; fake.Live[4242] = created;
            Check(resolveWith("wait-failed", 2, childLive, false, "request-live-010") == "REFUSED:RUN_LIVE", "a WAIT_FAILED through the seam gives RUN_LIVE");
            fake.WaitFails = false; fake.Live.Remove(4242); fake.OpenErrors[4242] = 8;
            Check(resolveWith("error8", 2, childLive, false, "request-live-011") == "REFUSED:RUN_LIVE", "an OpenProcess failure with error 8 gives Failed and RUN_LIVE (r14)");
            fake.OpenErrors.Clear();

            // the lock rule: a CLI run (no start record) and a launcher run
            Func<string, bool, string, int, long, string, string> withLock = delegate(string name, bool startRecord, string lockText, int lockPid, long offsetSeconds, string child)
            {
                RouteEnv x = new RouteEnv(root, "lock-" + name);
                string rid = RtMakeRun(x, 3, null, true, startRecord, child);
                DateTime made = DateTime.UtcNow;
                if (lockText != null) { File.WriteAllText(RtLockPath(x, rid), lockText); made = File.GetCreationTimeUtc(RtLockPath(x, rid)); }
                FakeProcessApi f2 = new FakeProcessApi();
                if (lockPid > 0) { f2.Live[lockPid] = made.AddSeconds(offsetSeconds).ToFileTimeUtc(); }
                DelegatedRoute.ActionSpec s = RtResolveSpec(x, rid, "resolve " + name);
                return DelegatedRoute.ResolveRun(RtResolveContext(x, "request-lock-" + name, s, f2), s);
            };
            string lockJson = "{\"pid\":5150,\"schema\":\"modops.autopilot-run-owner.v1\"}";
            Check(withLock("live-cli", false, lockJson, 5150, -30, null) == "REFUSED:RUN_LIVE", "the lock rule for a CLI run: a lock whose pid is live with an earlier start time gives RUN_LIVE");
            Check(withLock("edge", false, lockJson, 5150, 1, null) == "REFUSED:RUN_LIVE" && withLock("reused", false, lockJson, 5150, 10, null) == null, "a pid whose start time is within 2 s after the lock's creation is live; more than 2 s after it is a reused pid and is not live");
            Check(withLock("gone", false, lockJson, 0, 0, null) == null, "a lock whose pid is gone is not live");
            Check(withLock("garbage", false, "not json", 0, 0, null) == "REFUSED:RUN_LIVE" && withLock("no-pid", false, "{\"schema\":\"x\"}", 0, 0, null) == "REFUSED:RUN_LIVE", "an unreadable lock gives RUN_LIVE");
            Check(withLock("none", false, null, 0, 0, null) == "REFUSED:RUN_LIVE", "a folder without the lock and without a summary gives RUN_LIVE (the run may sit between the release and the summary)");
            Check(withLock("launcher-ended-child", true, lockJson, 5150, -30, "false") == "REFUSED:RUN_LIVE", "the review-10 L1F6 scenario: a launcher run whose child record shows an ended child but whose lock pid is live gives RUN_LIVE");
            Check(withLock("launcher-both-ended", true, lockJson, 0, 0, "false") == null, "a launcher run is not live only when both its child record and the lock rule say so");
            RouteEnv nofolder = new RouteEnv(root, "lock-nofolder");
            string nf = RtMakeRun(nofolder, 3, null, false, false, null);
            Directory.CreateDirectory(Path.Combine(DelegatedRoute.AutopilotFolder(nofolder.Data), "marker"));
            Check(DelegatedRoute.LiveProblem(RtContext(nofolder, RtRequest("request-lock-nofolder", new DelegatedRoute.ActionSpec { Name = "resume" }), null), DelegatedRoute.List(nofolder.Data, nofolder.Recovery), new DelegatedRoute.RunState { RunId = nf }) == null, "when no run folder exists, the lock rule says not live");

            // Restores: a Restore record without a result is judged by its child
            Func<string, string, string> restoreWith = delegate(string name, string child)
            {
                RouteEnv x = new RouteEnv(root, "live-restore-" + name);
                string outDir = Path.Combine(x.Recovery, x.Run(4) + "-20261019T120000Z-00000004");
                string stem = DelegatedRoute.TryWriteRestoreIntent(x.Data, x.Run(4), outDir, null);
                if (child == "false") { DelegatedRoute.TryWriteNotStarted(DelegatedRoute.RestoreChildPath(x.Data, stem), null); }
                else if (child != null) { File.WriteAllText(DelegatedRoute.RestoreChildPath(x.Data, stem), child); }
                DelegatedRoute.ActionSpec s = RtResolveSpec(x, x.Run(4), "resolve " + name);
                return DelegatedRoute.ResolveRun(RtResolveContext(x, "request-restore-" + name, s, fake), s);
            };
            fake.Live[4242] = created;
            Check(restoreWith("live", childLive) == "REFUSED:RUN_LIVE", "the review-9 L1F1 scenario: a Restore intent without a result whose child is live gives RUN_LIVE");
            fake.Live.Remove(4242); fake.Exited.Add(4242);
            Check(restoreWith("ended", childLive) == null, "and one whose child has ended can be resolved (a run id present only through a Restore record)");
            fake.Exited.Clear();
            Check(restoreWith("no-child", null) == "REFUSED:RUN_LIVE" && restoreWith("not-started", "false") == null, "a Restore intent without a child record gives RUN_LIVE; started false is not live");

            // the review-8 L1F0 scenarios: a route run refused in the CLI preflight leaves only its start record and a child record of an ended process
            RouteFix pre = RtAnchored(root, "resolve-preflight", goldens);
            string ended = RtMakeRun(pre.Env, 31, null, false, true, RtChildJson(4343, 5555));
            DelegatedRoute.RouteVerdict preVerdict = DelegatedRoute.CheckDifference(pre.Env.Data, pre.Env.Recovery, pre.Session.RunId, pre.Summary, null);
            Check(preVerdict.Code == "REFUSED:UNRESOLVED_RUN" && preVerdict.Detail == ended, "the review-8 L1F0 scenario: a route run refused in the CLI preflight (its start record and a child record of an ended process) makes the next start_observed give UNRESOLVED_RUN");
            DelegatedRoute.ActionSpec preSpec = RtResolveSpec(pre.Env, ended, "resolve the refused route run");
            Check(DelegatedRoute.ResolveRun(RtResolveContext(pre.Env, "request-r8-001", preSpec, fake), preSpec) == null && DelegatedRoute.CheckDifference(pre.Env.Data, pre.Env.Recovery, pre.Session.RunId, pre.Summary, null).Code == null,
                  "and resolve_run of that state then lets it pass");
            // the review-8 L1F1 scenario: a Restore refused with no record, then a RECOVERED Restore of the same run
            RouteFix two = RtAnchored(root, "resolve-two-restores", goldens);
            string refusedStem = RtRestoreRecord(two.Env, 41, "NOT_STARTED"), recoveredStem = RtRestoreRecord(two.Env, 41, "RECOVERED");
            RouteFix twoNext = RtClickRun(two.Env, root, goldens, true);
            DelegatedRoute.AnchorDoc twoAnchor = DelegatedRoute.ReadAnchor(two.Env.Data, twoNext.Session.RunId);
            DelegatedRoute.RouteVerdict twoVerdict = DelegatedRoute.CheckDifference(two.Env.Data, two.Env.Recovery, twoNext.Session.RunId, twoNext.Summary, null);
            Check(twoAnchor.Restores.ContainsKey(recoveredStem) && !twoAnchor.Restores.ContainsKey(refusedStem) && twoVerdict.Code == "REFUSED:UNRESOLVED_RESTORE" && twoVerdict.Detail == refusedStem,
                  "the review-8 L1F1 scenario: a Restore refused with no record, then a RECOVERED Restore: the refused one's record still gives UNRESOLVED_RESTORE");
            Check(DelegatedRoute.RestoreStatesOf(DelegatedRoute.List(two.Env.Data, two.Env.Recovery), two.Env.Run(41)).Count == 2, "and the resolve binding of the run lists both");

            // the review-7 L1F0 scenario and the base of a click start
            RouteFix f = RtAnchored(root, "resolve-anchor", goldens);
            string lone = RtMakeRun(f.Env, 30, null, false, true, "false");
            Check(DelegatedRoute.CheckDifference(f.Env.Data, f.Env.Recovery, f.Session.RunId, f.Summary, null).Detail == lone, "a start record alone blocks the route");
            DelegatedRoute.ActionSpec absent = RtResolveSpec(f.Env, lone, "resolve while absent");
            Check(DelegatedRoute.ResolveRun(RtResolveContext(f.Env, "request-r7-001", absent, fake), absent) == null && DelegatedRoute.CheckDifference(f.Env.Data, f.Env.Recovery, f.Session.RunId, f.Summary, null).Code == null,
                  "the review-7 L1F0 scenario: resolve with absent, and the route passes");
            AutopilotRun.RouteBase nextBase = DelegatedRoute.TryBase(f.Env.Data, f.Env.Recovery);
            Check(nextBase != null && nextBase.Runs.ContainsKey(lone), "the next click start takes in every item that a counting resolved record accepts, with its current state");
            File.WriteAllText(DelegatedRoute.SummaryPathOf(f.Env.Data, lone), SeriesSummaryJson("FINAL", "FAIL", 1, "FAIL"));
            Check(DelegatedRoute.CheckDifference(f.Env.Data, f.Env.Recovery, f.Session.RunId, f.Summary, null).Code == "REFUSED:UNRESOLVED_RUN" && !DelegatedRoute.TryBase(f.Env.Data, f.Env.Recovery).Runs.ContainsKey(lone),
                  "then a summary with a failure appears: the old record no longer counts and the route gives UNRESOLVED_RUN");
            DelegatedRoute.ActionSpec fresh = RtResolveSpec(f.Env, lone, "resolve the failed run");
            Check(DelegatedRoute.ResolveRun(RtResolveContext(f.Env, "request-r7-002", fresh, fake), fresh) == null && DelegatedRoute.CheckDifference(f.Env.Data, f.Env.Recovery, f.Session.RunId, f.Summary, null).Code == null,
                  "a new word for the new state resolves it");
            // an unknown or unreadable entry is never accepted, by anything
            File.WriteAllText(Path.Combine(DelegatedRoute.AutopilotFolder(f.Env.Data), "stray.txt"), "x");
            Check(DelegatedRoute.CheckDifference(f.Env.Data, f.Env.Recovery, f.Session.RunId, f.Summary, null).Code == "REFUSED:UNRESOLVED_RUN" && DelegatedRoute.TryBase(f.Env.Data, f.Env.Recovery) == null,
                  "an unknown name keeps blocking after resolve_run too");
        }

        // ---------------------------------------------------------------- grant_consent and the gate's reading of the status

        static Dictionary<string, object> RtStatus(bool delegation, string consentReason, string[] granted, params string[] unconfigured)
        {
            Dictionary<string, object> statements = new Dictionary<string, object>(), consents = new Dictionary<string, object>();
            foreach (string name in AutonomyConsent.Names)
            {
                string text = "Statement of " + name;
                statements[name] = new Dictionary<string, object> { { "text", text }, { "sha256", AutonomyConsent.StatementHash(text) } };
                bool isGranted = Array.IndexOf(granted, name) >= 0;
                consents[name] = new Dictionary<string, object> { { "granted", isGranted }, { "reason", isGranted ? "CONSENT_GRANTED" : consentReason == "CONSENT_LOADED" ? "CONSENT_NOT_GRANTED" : consentReason } };
            }
            Dictionary<string, object> paths = new Dictionary<string, object>();
            foreach (string name in new[] { "autopilot", "automated_review", "network_capture", "observed_launch", "localization_admission" })
            { paths[name] = new Dictionary<string, object> { { "configured", Array.IndexOf(unconfigured, name) < 0 }, { "honoured", false }, { "reason", "CONSENT_ABSENT" } }; }
            return new Dictionary<string, object> {
                { "policy_error", null }, { "policy_sha256", RtHash('e') }, { "amendment_bound", true }, { "amendment_reason", "AMENDMENT_BOUND" }, { "autonomy", "DISABLED" }, { "consent_reason", consentReason }, { "consent_sha256", null },
                { "consents", consents }, { "consent_statements", statements }, { "code_paths", paths },
                { "limits", new Dictionary<string, object> { { "consent", "c" }, { "amendment_bound", "a" }, { "ledger", "l" }, { "bundle_stamp", "b" } } },
                { "owner_delegation", new Dictionary<string, object> { { "configured", delegation }, { "honoured", delegation }, { "reason", delegation ? "ENABLED" : "OWNER_DELEGATION_DISABLED" } } } };
        }

        static void RouteGrant(string root)
        {
            // the gate's reading of autonomy-status
            Check(DelegatedRoute.GateStatus(RtStatus(true, "CONSENT_ABSENT", new string[0])) == null, "the gate accepts a valid status that honours owner_delegation");
            Check(DelegatedRoute.GateStatus(RtStatus(false, "CONSENT_ABSENT", new string[0])) == "REFUSED:NOT_HONOURED", "owner_delegation false (not honoured) is refused");
            Dictionary<string, object> noKey = RtStatus(true, "CONSENT_ABSENT", new string[0]);
            noKey.Remove("owner_delegation");
            Check(DelegatedRoute.GateStatus(noKey) == "REFUSED:NOT_HONOURED", "an absent owner_delegation key (the committed policy) is refused: the route is inert");
            Dictionary<string, object> configured = RtStatus(true, "CONSENT_ABSENT", new string[0]);
            configured["owner_delegation"] = new Dictionary<string, object> { { "configured", true }, { "honoured", false }, { "reason", "AMENDMENT_SHA256_MISMATCH" } };
            Dictionary<string, object> unbound = RtStatus(true, "CONSENT_ABSENT", new string[0]);
            unbound["amendment_bound"] = false;
            Dictionary<string, object> invalid = RtStatus(true, "CONSENT_ABSENT", new string[0]);
            invalid["policy_error"] = new Dictionary<string, object> { { "code", "POLICY_INVALID" }, { "detail", "x" } };
            Check(DelegatedRoute.GateStatus(configured) == "REFUSED:NOT_HONOURED" && DelegatedRoute.GateStatus(unbound) == "REFUSED:NOT_HONOURED" && DelegatedRoute.GateStatus(invalid) == "REFUSED:NOT_HONOURED", "a configured but unhonoured key, an unbound amendment and an invalid policy are refused");
            Dictionary<string, object> malformed = RtStatus(true, "CONSENT_ABSENT", new string[0]);
            malformed.Remove("code_paths");
            Dictionary<string, object> noLimit = RtStatus(true, "CONSENT_ABSENT", new string[0]);
            ((Dictionary<string, object>)noLimit["limits"])["ledger"] = "";
            Dictionary<string, object> badHonour = RtStatus(true, "CONSENT_ABSENT", new string[0]);
            badHonour["owner_delegation"] = new Dictionary<string, object> { { "honoured", "true" } };
            Check(DelegatedRoute.GateStatus(null) == "REFUSED:STATUS" && DelegatedRoute.GateStatus(malformed) == "REFUSED:STATUS" && DelegatedRoute.GateStatus(noLimit) == "REFUSED:STATUS" && DelegatedRoute.GateStatus(badHonour) == "REFUSED:NOT_HONOURED",
                  "a missing status, a status without code_paths or without a limit text is refused as STATUS, and a non-boolean honoured is not honoured");

            // grant_consent
            RouteEnv e = new RouteEnv(root, "grant");
            Dictionary<string, object> status = RtStatus(true, "CONSENT_ABSENT", new string[0]);
            DelegatedRoute.ActionSpec spec = new DelegatedRoute.ActionSpec { Name = "grant_consent", Word = RtWord("Grant the autopilot consent.", RtWordTime), Names = new List<string> { "autopilot" }, ConsentAbsent = true, PressesSha = RtPressesSha(e) };
            DelegatedRoute.Context c = RtContext(e, RtRequest("request-grant-001", spec), null);
            DelegatedRoute.GrantPlan plan;
            Check(DelegatedRoute.GrantPrepare(c, spec, status, out plan) == null && plan != null && plan.After.Count == 1 && plan.Before.Count == 0, "grant_consent with an absent consent and a configured name is planned");
            List<Dictionary<string, object>> saved = new List<Dictionary<string, object>>();
            Action<Dictionary<string, object>> save = delegate(Dictionary<string, object> doc) { saved.Add(doc); AutonomyConsent.Save(e.Consent, doc); };
            Check(DelegatedRoute.GrantWrite(c, plan, save) == null && saved.Count == 1 && File.Exists(e.Consent) && c.BoundPresses.Count == 0, "the write goes through the host's consent writer once and binds no presses");
            Dictionary<string, object> consents = (Dictionary<string, object>)saved[0]["consents"];
            Check(RtFlag((Dictionary<string, object>)consents["autopilot"], "granted", true) && RtFlag((Dictionary<string, object>)consents["network_capture"], "granted", false) &&
                  RtStr((Dictionary<string, object>)consents["autopilot"], "statement_sha256") == AutonomyConsent.StatementHash("Statement of autopilot"), "the doc grants the requested name, with the verified statement's hash");
            Dictionary<string, object> after = RtStatus(true, "CONSENT_LOADED", new[] { "autopilot" });
            Check(DelegatedRoute.GrantVerify(plan, after) == null && DelegatedRoute.GrantVerify(plan, RtStatus(true, "CONSENT_LOADED", new string[0])) == "FAILED:CONSENT_VERIFY", "after the write the status is read again: every requested name and earlier grant must be granted (FAILED:CONSENT_VERIFY)");
            Check(RtFiles(DelegatedRoute.AuditFolder(e.Data)) == 2, "an intent and an outcome record were written");

            // earlier grants are kept and never withdrawn
            RouteEnv kept = new RouteEnv(root, "grant-kept");
            DelegatedRoute.ActionSpec addOne = new DelegatedRoute.ActionSpec { Name = "grant_consent", Word = RtWord("Add network capture.", RtWordTime), Names = new List<string> { "observed_launch" }, ConsentAbsent = true, PressesSha = RtPressesSha(kept) };
            DelegatedRoute.Context kc = RtContext(kept, RtRequest("request-grant-002", addOne), null);
            DelegatedRoute.GrantPlan keptPlan;
            Check(DelegatedRoute.GrantPrepare(kc, addOne, RtStatus(true, "CONSENT_ABSENT", new[] { "network_capture" }), out keptPlan) == null && keptPlan.After.Contains("network_capture") && keptPlan.After.Contains("observed_launch") && keptPlan.After.Count == 2, "the new grants are the current grants plus the names");
            saved.Clear();
            DelegatedRoute.GrantWrite(kc, keptPlan, d => saved.Add(d));
            Dictionary<string, object> keptConsents = (Dictionary<string, object>)saved[0]["consents"];
            Check(RtFlag((Dictionary<string, object>)keptConsents["network_capture"], "granted", true) && RtFlag((Dictionary<string, object>)keptConsents["observed_launch"], "granted", true) && RtFlag((Dictionary<string, object>)keptConsents["autopilot"], "granted", false),
                  "an earlier grant is kept in the written doc; the route never withdraws a grant");

            // refusals
            Dictionary<string, object> two = RtStatus(true, "CONSENT_ABSENT", new string[0], "observed_launch");
            RouteEnv r = new RouteEnv(root, "grant-refuse");
            DelegatedRoute.ActionSpec observed = new DelegatedRoute.ActionSpec { Name = "grant_consent", Word = RtWord("Grant observed launch.", RtWordTime), Names = new List<string> { "observed_launch" }, ConsentAbsent = true, PressesSha = RtPressesSha(r) };
            DelegatedRoute.Context rc = RtContext(r, RtRequest("request-grant-003", observed), null);
            Check(DelegatedRoute.GrantPrepare(rc, observed, two, out plan) == "REFUSED:CONSENT_STATE" && plan == null, "a name whose code path is not configured gives CONSENT_STATE");
            DelegatedRoute.ActionSpec auto = new DelegatedRoute.ActionSpec { Name = "grant_consent", Word = RtWord("Grant autopilot.", RtWordTime), Names = new List<string> { "autopilot" }, ConsentAbsent = true, PressesSha = RtPressesSha(r) };
            foreach (string reason in new[] { "CONSENT_UNREADABLE", "CONSENT_MALFORMED", "CONSENT_PATH_UNRESOLVED" })
            { Check(DelegatedRoute.GrantPrepare(rc, auto, RtStatus(true, reason, new string[0]), out plan) == "REFUSED:CONSENT_STATE", "a consent that is " + reason + " gives CONSENT_STATE"); }
            Dictionary<string, object> changedStatement = RtStatus(true, "CONSENT_LOADED", new[] { "autopilot" });
            ((Dictionary<string, object>)((Dictionary<string, object>)changedStatement["consents"])["network_capture"])["reason"] = "CONSENT_STATEMENT_CHANGED";
            Check(DelegatedRoute.GrantPrepare(rc, auto, changedStatement, out plan) == "REFUSED:CONSENT_STATE", "a changed statement needs the owner's click on the consent page: CONSENT_STATE");
            Check(DelegatedRoute.GrantPrepare(rc, auto, malformed, out plan) == "REFUSED:CONSENT_STATE", "a status without the statements or code paths gives CONSENT_STATE");
            AutopilotRun.RequestStop(r.Data);
            Check(DelegatedRoute.GrantPrepare(rc, auto, RtStatus(true, "CONSENT_ABSENT", new string[0]), out plan) == "REFUSED:OWNER_STOP", "a pending stop entry gives OWNER_STOP");
            File.Delete(AutopilotRun.StopPath(r.Data));
            File.WriteAllText(r.Consent, "{}");
            Check(DelegatedRoute.GrantPrepare(rc, auto, RtStatus(true, "CONSENT_LOADED", new string[0]), out plan) == "REFUSED:CONSENT_CHANGED", "a consent file that exists when the word saw it absent gives CONSENT_CHANGED");
            File.Delete(r.Consent);

            // the review-11 L1F3 scenario: an absent binding whose folder's last write is later than the word
            Directory.SetLastWriteTimeUtc(r.Config, DateTime.UtcNow);
            DelegatedRoute.ActionSpec early = new DelegatedRoute.ActionSpec { Name = "grant_consent", Word = RtWord("Grant autopilot early.", RtMidTime), Names = new List<string> { "autopilot" }, ConsentAbsent = true, PressesSha = RtPressesSha(r) };
            Check(DelegatedRoute.GrantPrepare(rc, early, RtStatus(true, "CONSENT_ABSENT", new string[0]), out plan) == "REFUSED:WORD_STALE", "the review-11 L1F3 scenario: an absent consent binding whose folder's last write is later than the word gives WORD_STALE");
            Check(DelegatedRoute.GrantPrepare(rc, auto, RtStatus(true, "CONSENT_ABSENT", new string[0]), out plan) == null, "a later word passes");

            // grant, then Withdraw onto equal bytes (new ticks), then a word bound to the old state: CONSENT_CHANGED
            RouteEnv w = new RouteEnv(root, "grant-withdraw");
            AutonomyConsent.Save(w.Consent, AutonomyConsent.Withdraw());
            string sha = RtShaFile(w.Consent);
            long ticks = new FileInfo(w.Consent).LastWriteTimeUtc.Ticks;
            System.Threading.Thread.Sleep(30);
            AutonomyConsent.Save(w.Consent, AutonomyConsent.Withdraw());
            Check(RtShaFile(w.Consent) == sha && new FileInfo(w.Consent).LastWriteTimeUtc.Ticks != ticks, "a Withdraw onto equal bytes gives new ticks");
            DelegatedRoute.ActionSpec old = new DelegatedRoute.ActionSpec { Name = "grant_consent", Word = RtWord("Grant against the old state.", RtWordTime), Names = new List<string> { "autopilot" }, ConsentAbsent = false, ConsentSha = sha, ConsentTicks = ticks, PressesSha = RtPressesSha(w) };
            DelegatedRoute.Context wc = RtContext(w, RtRequest("request-grant-004", old), null);
            Check(DelegatedRoute.GrantPrepare(wc, old, RtStatus(true, "CONSENT_LOADED", new string[0]), out plan) == "REFUSED:CONSENT_CHANGED", "grant, then Withdraw (equal bytes, new ticks), then a new word bound to the old state gives CONSENT_CHANGED");
            old.ConsentTicks = new FileInfo(w.Consent).LastWriteTimeUtc.Ticks;
            Check(DelegatedRoute.GrantPrepare(wc, old, RtStatus(true, "CONSENT_LOADED", new string[0]), out plan) == null, "bound to the current bytes and ticks it passes");
            DelegatedRoute.ActionSpec earlyWord = new DelegatedRoute.ActionSpec { Name = "grant_consent", Word = RtWord("An early word.", RtMidTime), Names = new List<string> { "autopilot" }, ConsentAbsent = false, ConsentSha = old.ConsentSha, ConsentTicks = old.ConsentTicks, PressesSha = old.PressesSha };
            Check(DelegatedRoute.GrantPrepare(wc, earlyWord, RtStatus(true, "CONSENT_LOADED", new string[0]), out plan) == "REFUSED:WORD_STALE", "the review-10 L1F2 scenario: a word earlier than the consent file's last write gives WORD_STALE for grant_consent");

            // a consent word, then the owner's Stop and Clear before the request: STOP_CHANGED
            DelegatedRoute.RecordPress(w.Data, "stop");
            DelegatedRoute.RecordPress(w.Data, "clear");
            Check(DelegatedRoute.GrantPrepare(wc, old, RtStatus(true, "CONSENT_LOADED", new string[0]), out plan) == "REFUSED:STOP_CHANGED", "a consent word, then the owner's Stop and Clear before the request: STOP_CHANGED");

            // the read-then-write race, and a Stop pressed while the status read is in flight (the late check)
            RouteEnv race = new RouteEnv(root, "grant-race");
            DelegatedRoute.ActionSpec rs = new DelegatedRoute.ActionSpec { Name = "grant_consent", Word = RtWord("Grant autopilot, raced.", RtWordTime), Names = new List<string> { "autopilot" }, ConsentAbsent = true, PressesSha = RtPressesSha(race) };
            DelegatedRoute.Context raceCtx = RtContext(race, RtRequest("request-grant-005", rs), null);
            DelegatedRoute.GrantPlan racePlan;
            Check(DelegatedRoute.GrantPrepare(raceCtx, rs, RtStatus(true, "CONSENT_ABSENT", new string[0]), out racePlan) == null, "the plan is made against an absent consent");
            File.WriteAllText(race.Consent, "{\"schema\":\"modops.autonomy-consent.v1\",\"consents\":{}}");
            int writes = 0;
            Check(DelegatedRoute.GrantWrite(raceCtx, racePlan, d => writes++) == "REFUSED:CONSENT_CHANGED" && writes == 0, "the read-then-write race: a consent file that appears after the plan gives CONSENT_CHANGED and the writer is not called");
            File.Delete(race.Consent);
            foreach (int flipAt in new[] { 1, 2 })
            {
                int calls = 0;
                DelegatedRoute.Context flipping = RtContext(race, RtRequest("request-grant-00" + (5 + flipAt), rs), () => ++calls >= flipAt ? "REFUSED:OWNER_STOP" : null);
                DelegatedRoute.GrantPlan p2;
                string prepare = DelegatedRoute.GrantPrepare(flipping, rs, RtStatus(true, "CONSENT_ABSENT", new string[0]), out p2);
                string code = prepare ?? DelegatedRoute.GrantWrite(flipping, p2, d => writes++);
                Check(code == "REFUSED:OWNER_STOP" && writes == 0 && !File.Exists(race.Consent),
                      flipAt == 1 ? "the review-11 L1F0 scenario: a Stop pressed while grant_consent's status read is in flight gives OWNER_STOP and the writer is not called"
                                  : "a cancel set between the plan and the write gives OWNER_STOP and the writer is not called");
            }
        }

        // ---------------------------------------------------------------- start_observed: the route-state document, the clean summary and the refusals

        static byte[] RtStateBytes(string reason, string runId, string sha, string extra = "")
        {
            return Encoding.UTF8.GetBytes("{\"schema\":\"modops.route-state.v1\",\"reason\":\"" + reason + "\",\"run_id\":" + (runId == null ? "null" : "\"" + runId + "\"") + ",\"skse64_sha256\":" + (sha == null ? "null" : "\"" + sha + "\"") + ",\"unreadable\":0" + extra + "}");
        }

        static void RouteStartChecks(string root, string goldens)
        {
            string id = "run-20261019T120000001Z-00000001";
            DelegatedRoute.RouteStateDoc doc = DelegatedRoute.ParseRouteState(RtStateBytes("MATCH", id, RtHash('f')));
            Check(doc != null && doc.Reason == "MATCH" && doc.RunId == id && doc.SkseSha == RtHash('f') && doc.Unreadable == 0, "the route-state document of a match parses");
            foreach (string reason in new[] { "NO_SKSE_LOG", "LOG_READONLY", "NO_MATCH", "AMBIGUOUS", "GAME_RUNNING", "TOO_MANY_RUNS", "BAD_DATA", "ERROR" })
            { Check(DelegatedRoute.ParseRouteState(RtStateBytes(reason, null, null)) != null, "a document with the reason " + reason + " and no run parses"); }
            Check(DelegatedRoute.ParseRouteState(RtStateBytes("MATCH", null, null)) == null && DelegatedRoute.ParseRouteState(RtStateBytes("NO_MATCH", id, null)) == null, "MATCH needs a run, and any other reason has none");
            Check(DelegatedRoute.ParseRouteState(RtStateBytes("MATCH", "run-bad", null)) == null && DelegatedRoute.ParseRouteState(RtStateBytes("MATCH", id, "XYZ")) == null && DelegatedRoute.ParseRouteState(RtStateBytes("SURPRISE", null, null)) == null &&
                  DelegatedRoute.ParseRouteState(RtStateBytes("MATCH", id, null, ",\"extra\":1")) == null, "a malformed run id or hash, an unknown reason and an extra key are refused (closed keys)");
            Check(DelegatedRoute.ParseRouteState(Encoding.UTF8.GetBytes("{\"schema\":\"modops.route-state.v2\"}")) == null && DelegatedRoute.ParseRouteState(new byte[0]) == null && DelegatedRoute.ParseRouteState(new byte[4097]) == null && DelegatedRoute.ParseRouteState(null) == null &&
                  DelegatedRoute.ParseRouteState(Encoding.UTF8.GetBytes("[]")) == null, "another schema, an empty or oversized document and a non-object are refused");
            Check(DelegatedRoute.ParseRouteState(Encoding.UTF8.GetBytes(Encoding.UTF8.GetString(RtStateBytes("NO_MATCH", null, null)).Replace("\"unreadable\":0", "\"unreadable\":-1"))) == null &&
                  DelegatedRoute.ParseRouteState(Encoding.UTF8.GetBytes(Encoding.UTF8.GetString(RtStateBytes("NO_MATCH", null, null)).Replace("\"unreadable\":0", "\"unreadable\":\"0\""))) == null, "unreadable must be a count");
            // each route-state reason maps to its refusal
            Check(DelegatedRoute.RouteStateRefusal("MATCH") == null && DelegatedRoute.RouteStateRefusal("NO_SKSE_LOG") == "REFUSED:NO_CLEAN_RUN" && DelegatedRoute.RouteStateRefusal("LOG_READONLY") == "REFUSED:NO_CLEAN_RUN" &&
                  DelegatedRoute.RouteStateRefusal("NO_MATCH") == "REFUSED:NO_CLEAN_RUN" && DelegatedRoute.RouteStateRefusal("GAME_RUNNING") == "REFUSED:GAME_RUNNING" && DelegatedRoute.RouteStateRefusal("AMBIGUOUS") == "REFUSED:ROUTE_STATE" &&
                  DelegatedRoute.RouteStateRefusal("TOO_MANY_RUNS") == "REFUSED:ROUTE_STATE" && DelegatedRoute.RouteStateRefusal("BAD_DATA") == "REFUSED:ROUTE_STATE" && DelegatedRoute.RouteStateRefusal("ERROR") == "REFUSED:ROUTE_STATE" && DelegatedRoute.RouteStateRefusal("anything") == "REFUSED:ROUTE_STATE",
                  "each route-state reason maps to its refusal: NO_SKSE_LOG, LOG_READONLY and NO_MATCH to NO_CLEAN_RUN, GAME_RUNNING to GAME_RUNNING, anything else to ROUTE_STATE");

            // the clean summary: each non-clean field gives LAST_NOT_CLEAN
            RouteFix f = RtAnchored(root, "clean", goldens);
            string good = File.ReadAllText(Path.Combine(goldens, "autopilot-summary-v4-FINAL-SIGNALS.json"));
            DelegatedRoute.Context c = RtContext(f.Env, RtRequest("request-start-001", new DelegatedRoute.ActionSpec { Name = "start_observed", Downloads = root }), null);
            DelegatedRoute.RouteStateDoc match = new DelegatedRoute.RouteStateDoc { Reason = "MATCH", RunId = f.Session.RunId };
            DelegatedRoute.RouteVerdict okVerdict = DelegatedRoute.RouteCheck(c, match);
            Check(okVerdict.Code == null && okVerdict.SummarySha == RtSha(f.Summary) && okVerdict.Base != null, "the route check passes for the anchored clean run and reports the summary's sha256 for the audit");
            Dictionary<string, object> parsed;
            Check(DelegatedRoute.IsCleanSummary(Encoding.UTF8.GetBytes(good), out parsed) && parsed != null, "the golden clean summary is clean");
            foreach (string[] row in new string[][] {
                new[] { "\"terminal\":\"TRIAL_CODE_SIGNALS_ONLY\"", "\"terminal\":\"STOPPED\"", "terminal" },
                new[] { "\"runtime\":\"CODE_SIGNALS_ONLY\"", "\"runtime\":\"NOT_RUN\"", "runtime" },
                new[] { "\"runtime_reason\":\"CODE_SIGNALS_ONLY\"", "\"runtime_reason\":\"CLOSURE_UNOBSERVED\"", "runtime_reason" },
                new[] { "\"status\":\"PASS\"", "\"status\":\"UNVERIFIED\"", "formal saves UNVERIFIED" },
                new[] { "\"status\":\"PASS\"", "\"status\":\"CHANGED\"", "formal saves CHANGED (an alarm)" },
                new[] { "\"status\":\"PASS\"", "\"status\":\"NOT_CONFIGURED\"", "formal saves NOT_CONFIGURED" },
                new[] { "\"phase\":\"FINAL\"", "\"phase\":\"REFUSED\"", "phase" },
                new[] { "\"exit\":3", "\"exit\":4", "exit" },
                new[] { "modops.autopilot-summary.v4", "modops.autopilot-summary.v3", "schema" },
                new[] { "\"code\":\"TRIAL_CODE_SIGNALS_ONLY\"", "\"code\":\"RUNTIME_CRASH\"", "code" } })
            {
                string variant = good.Replace(row[0], row[1]);
                Check(variant != good && !DelegatedRoute.IsCleanSummary(Encoding.UTF8.GetBytes(variant), out parsed), "a summary with another " + row[2] + " is not clean");
                RouteEnv x = new RouteEnv(root, "clean-" + Guid.NewGuid().ToString("N").Substring(0, 6));
                RouteFix g = RtClickRun(x, root, goldens, true);
                File.WriteAllText(g.Session.SummaryPath, variant, new UTF8Encoding(false));
                DelegatedRoute.Context cx = RtContext(x, RtRequest("request-start-002", new DelegatedRoute.ActionSpec { Name = "start_observed", Downloads = root }), null);
                Check(DelegatedRoute.RouteCheck(cx, new DelegatedRoute.RouteStateDoc { Reason = "MATCH", RunId = g.Session.RunId }).Code == "REFUSED:LAST_NOT_CLEAN", "so the route gives LAST_NOT_CLEAN for another " + row[2]);
            }
            string refusedPhase = good.Replace("\"phase\":\"FINAL\"", "\"phase\":\"REFUSED\"").Replace("\"finalized\":true", "\"finalized\":false");
            Check(refusedPhase != good && AutopilotRun.ParseObservedSummary(Encoding.UTF8.GetBytes(refusedPhase), 3) != null && !DelegatedRoute.IsCleanSummary(Encoding.UTF8.GetBytes(refusedPhase), out parsed),
                  "a REFUSED summary that the observed parser accepts (finalized false) is still not the clean final summary");
            RouteEnv missing = new RouteEnv(root, "clean-missing");
            Check(DelegatedRoute.RouteCheck(RtContext(missing, RtRequest("request-start-003", new DelegatedRoute.ActionSpec { Name = "start_observed", Downloads = root }), null), new DelegatedRoute.RouteStateDoc { Reason = "MATCH", RunId = id }).Code == "REFUSED:LAST_NOT_CLEAN", "an unreadable summary is LAST_NOT_CLEAN");
            Check(DelegatedRoute.RouteCheck(c, null).Code == "REFUSED:ROUTE_STATE" && DelegatedRoute.RouteCheck(c, new DelegatedRoute.RouteStateDoc { Reason = "NO_MATCH" }).Code == "REFUSED:NO_CLEAN_RUN" &&
                  DelegatedRoute.RouteCheck(c, new DelegatedRoute.RouteStateDoc { Reason = "GAME_RUNNING" }).Code == "REFUSED:GAME_RUNNING", "no document is ROUTE_STATE, and the reasons map before the summary is read");
            RouteFix anchorless = RtAnchored(root, "clean-anchorless", goldens);
            File.Delete(DelegatedRoute.AnchorPath(anchorless.Env.Data, anchorless.Session.RunId));
            Check(DelegatedRoute.RouteCheck(RtContext(anchorless.Env, RtRequest("request-start-004", new DelegatedRoute.ActionSpec { Name = "start_observed", Downloads = root }), null), new DelegatedRoute.RouteStateDoc { Reason = "MATCH", RunId = anchorless.Session.RunId }).Code == "REFUSED:NO_ANCHOR",
                  "a clean run without an anchor (an older launcher's run) gives NO_ANCHOR");
            Check(DelegatedRoute.StatePath("D:" + B + "data", "request-x-001", 3) == "D:" + B + "data" + B + "delegation" + B + "state" + B + "request-x-001-3.json", "the route-state document goes to delegation\\state\\<request_id>-<seq>.json");
            string stateFile = DelegatedRoute.StatePath(f.Env.Data, "request-state-1", 1);
            DelegatedRoute.EnsureFolder(Path.GetDirectoryName(stateFile));
            Check(DelegatedRoute.ReadRouteStateFile(stateFile) == null, "an absent route-state file reads as no document");
            File.WriteAllBytes(stateFile, RtStateBytes("MATCH", id, RtHash('f')));
            Check(DelegatedRoute.ReadRouteStateFile(stateFile) != null, "and a present one is read as a plain file");
            File.WriteAllBytes(stateFile, new byte[5000]);
            Check(DelegatedRoute.ReadRouteStateFile(stateFile) == null, "a route-state file over 4 KiB is refused");
        }

        // ---------------------------------------------------------------- gap tests added by the mutation campaign (route1-mutation): each kills mutants that the first tests let survive

        static void RouteRecordGaps(string root)
        {
            // the closed limits of the route's reads, as the design states them
            Check(DelegatedRoute.MaxItems == 8192 && DelegatedRoute.MaxPresses == 65536 && DelegatedRoute.RecordLimit == 4096 && DelegatedRoute.SummaryLimit == 65536 && DelegatedRoute.FolderRecordLimit == 16 * 1024 * 1024 &&
                  DelegatedRoute.AnchorLimit == 8 * 1024 * 1024 && DelegatedRoute.LockLimit == 65536 && DelegatedRoute.PressListLimit == 8 * 1024 * 1024 && DelegatedRoute.RequestLimit == 16 * 1024 && DelegatedRoute.StateLimit == 4096,
                  "the limits are 8192 items, 65536 press records, 4 KiB records, 64 KiB summaries and locks, 16 MiB Restore records, 8 MiB anchors and press lists, a 16 KiB request and a 4 KiB route-state document");
            RouteEnv e = new RouteEnv(root, "rec-gaps");
            List<string> log = new List<string>();
            Action<string> logger = delegate(string line) { log.Add(line); };

            // the catch of a failed start leaves an existing child record alone and says nothing
            AutopilotRun.Session s = AutopilotRun.NewObservedSession(e.Data, root, root, DateTime.UtcNow);
            DelegatedRoute.WriteStart(e.Data, s);
            string childPath = DelegatedRoute.RunChildPath(e.Data, s.RunId);
            File.WriteAllText(childPath, RtChildJson(1, 1));
            string before = RtShaFile(childPath);
            DelegatedRoute.TryWriteNotStartedAfterFailure(e.Data, s.RunId, logger);
            Check(log.Count == 0 && RtShaFile(childPath) == before, "an existing child record is neither replaced nor attempted again: the catch of a failed start logs nothing when the child record exists");

            // the Restore result carries the parsed result and code of a Restore that did not recover
            string outDir = Path.Combine(e.Recovery, e.Run(3) + "-20261019T120000Z-0000abcd");
            string stem = DelegatedRoute.TryWriteRestoreIntent(e.Data, e.Run(3), outDir, logger);
            LaunchRecovery.Result failed = LaunchRecovery.Parse(new[] { "ROLLBACK_FAILED: RUNTIME_RESTORE_FAILED; record: x" }, new string[0], 5);
            Check(failed.Code != "RECOVERED" && failed.Kind != "RECOVERED", "the fixture Restore result is not RECOVERED");
            Check(DelegatedRoute.TryWriteRestoreResult(e.Data, stem, e.Run(3), failed.Exit, failed, outDir, logger), "a failed Restore's result is written");
            Dictionary<string, object> written = RtJson(Path.Combine(DelegatedRoute.RestoresFolder(e.Data), stem + ".result.json"));
            Check(RtStr(written, "result") == failed.Kind && RtStr(written, "code") == failed.Code && RtStr(written, "record_sha256") == "absent", "the Restore result holds the parsed kind and the parsed code, and absent for a record that does not exist");
            string stem2 = DelegatedRoute.TryWriteRestoreIntent(e.Data, e.Run(4), outDir, logger);
            Check(DelegatedRoute.TryWriteRestoreResult(e.Data, stem2, e.Run(4), 9, null, outDir, logger), "a Restore result with no parsed result is written");
            written = RtJson(Path.Combine(DelegatedRoute.RestoresFolder(e.Data), stem2 + ".result.json"));
            Check(written.ContainsKey("result") && written["result"] == null && written.ContainsKey("code") && written["code"] == null, "and it holds null for the result and the code");

            // an exception inside the process query is Failed, never Gone, and the handle is still closed
            FakeProcessApi thrower = new FakeProcessApi();
            thrower.Live[100] = 5000;
            long ft;
            thrower.OpenThrows = true;
            Check(DelegatedRoute.CreationFiletime(thrower, 100, out ft) == DelegatedRoute.Liveness.Failed, "an exception from OpenProcess is Failed");
            thrower.OpenThrows = false; thrower.WaitThrows = true;
            Check(DelegatedRoute.CreationFiletime(thrower, 100, out ft) == DelegatedRoute.Liveness.Failed && thrower.Calls.FindAll(c => c == "close").Count == 1, "an exception from the wait is Failed, and the handle is still closed");
            thrower.WaitThrows = false; thrower.TimesThrows = true;
            Check(DelegatedRoute.CreationFiletime(thrower, 100, out ft) == DelegatedRoute.Liveness.Failed && thrower.Calls.FindAll(c => c == "close").Count == 2, "an exception from the time query is Failed, and the handle is still closed");
        }

        static void RouteStopGaps(string root)
        {
            string[] names; string problem;
            // a path that cannot be inspected as a folder is a doubt, and a doubt is a failure
            RouteEnv pf = new RouteEnv(root, "stop-gaps-marker");
            Directory.CreateDirectory(DelegatedRoute.DelegationFolder(pf.Data));
            File.WriteAllText(DelegatedRoute.PressFailuresFolder(pf.Data), "a file where the folder should be");
            Check(DelegatedRoute.PressFailuresPresent(pf.Data), "a press-failures path that cannot be inspected as a folder counts as a failure marker");
            File.WriteAllText(DelegatedRoute.PressesFolder(pf.Data), "a file where the folder should be");
            Check(!DelegatedRoute.TryListPresses(pf.Data, out names, out problem) && problem == "STOP_STATE" && names.Length == 0, "a presses path that cannot be inspected as a folder gives STOP_STATE");

            // clear_stop: a creation time that changed alone, or an identity that changed alone, is refused before any audit record
            foreach (string how in new[] { "ticks", "identity" })
            {
                RouteEnv t = new RouteEnv(root, "clear-first-" + how);
                AutopilotRun.RequestStop(t.Data);
                DelegatedRoute.ActionSpec spec = RtClearSpec(t, RtWordTime);
                RtChangeStopEntry(t, spec, how);
                long ticks; string id;
                DelegatedRoute.TryEntryBinding(t.Data, out ticks, out id);
                Check(how == "ticks" ? ticks != spec.StopTicks && id == spec.StopFileId : ticks == spec.StopTicks && id != spec.StopFileId, "the fixture changes only the " + (how == "ticks" ? "creation time" : "file identity"));
                DelegatedRoute.Context c = RtContext(t, RtRequest("request-gap-1" + how, spec), null);
                Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:STOP_CHANGED" && AutopilotRun.PendingStop(t.Data).Pending && RtFiles(DelegatedRoute.AuditFolder(t.Data)) == 0,
                      "clear_stop with only the " + (how == "ticks" ? "creation time" : "file identity") + " changed gives STOP_CHANGED at the first check, with nothing audited");
            }
            // and again right before the deletion: each of the three bindings changed between the first check and the intent
            foreach (string how in new[] { "ticks", "identity", "press" })
            {
                RouteEnv t = new RouteEnv(root, "clear-second-" + how);
                AutopilotRun.RequestStop(t.Data);
                DelegatedRoute.ActionSpec spec = RtClearSpec(t, RtWordTime);
                int calls = 0;
                Func<string> late = delegate
                {
                    if (++calls == 2)
                    {
                        if (how == "press") { DelegatedRoute.RecordPress(t.Data, "stop"); } else { RtChangeStopEntry(t, spec, how); }
                    }
                    return null;
                };
                DelegatedRoute.Context c = RtContext(t, RtRequest("request-gap-2" + how, spec), late);
                Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:STOP_CHANGED" && AutopilotRun.PendingStop(t.Data).Pending && RtFiles(DelegatedRoute.AuditFolder(t.Data)) == 2,
                      "clear_stop with the " + (how == "ticks" ? "creation time" : how == "identity" ? "file identity" : "press records") + " changed after the first check gives STOP_CHANGED at the re-read before the deletion: an intent and an outcome record, the entry stays");
            }
        }

        // the stop entry of `t` changed in one binding only: its creation time (the file stays) or its identity (deleted and created again with the old creation time)
        static void RtChangeStopEntry(RouteEnv t, DelegatedRoute.ActionSpec spec, string how)
        {
            string stop = AutopilotRun.StopPath(t.Data);
            if (how == "ticks") { File.SetCreationTimeUtc(stop, new DateTime(spec.StopTicks, DateTimeKind.Utc).AddDays(-1)); return; }
            File.Delete(stop);
            using (FileStream spacer = File.Create(Path.Combine(t.Base, "spacer-" + Guid.NewGuid().ToString("N")))) { spacer.WriteByte(1); }
            AutopilotRun.RequestStop(t.Data);
            File.SetCreationTimeUtc(stop, new DateTime(spec.StopTicks, DateTimeKind.Utc));
        }

        // two claimers of one request at the same moment: exactly one claims, the other is a replay (the claim is create-only, and a lost race is a replay, never a second claim)
        static void RouteClaimRace(string root)
        {
            int wrong = 0, rounds = 150;
            for (int i = 0; i < rounds; i++)
            {
                RouteEnv e = new RouteEnv(root, "claim-race-" + i.ToString(CultureInfo.InvariantCulture));
                DelegatedRoute.Request r = RtRequest("request-race-" + i.ToString("0000", CultureInfo.InvariantCulture), new DelegatedRoute.ActionSpec { Name = "resume", Word = RtWord("race word " + i.ToString(CultureInfo.InvariantCulture), RtWordTime), PressesSha = RtHash('a') });
                string[] results = new string[2];
                using (System.Threading.Barrier gate = new System.Threading.Barrier(2))
                {
                    System.Threading.Thread[] threads = new System.Threading.Thread[2];
                    for (int k = 0; k < 2; k++)
                    {
                        int index = k;
                        threads[k] = new System.Threading.Thread(delegate() { gate.SignalAndWait(); results[index] = DelegatedRoute.Claim(e.Data, r, index + 1, null) ?? "CLAIMED"; });
                        threads[k].Start();
                    }
                    foreach (System.Threading.Thread thread in threads) { thread.Join(); }
                }
                Array.Sort(results, StringComparer.Ordinal);
                if (results[0] != "CLAIMED" || results[1] != "REPLAY") { wrong++; }
            }
            Check(wrong == 0, "two simultaneous claimers of one request: exactly one claims and the other gets REPLAY, in all " + rounds + " rounds (a lost race is never a second claim)");
        }

        static void RouteStateGaps(string root, string goldens)
        {
            RouteEnv q = new RouteEnv(root, "quiet-gaps");
            string stemCode = RtRestoreRecord(q, 1, "RECOVERED"), stemChanged = RtRestoreRecord(q, 2, "RECOVERED");
            string codePath = Path.Combine(DelegatedRoute.RestoresFolder(q.Data), stemCode + ".result.json");
            File.WriteAllText(codePath, File.ReadAllText(codePath).Replace("\"code\":\"RECOVERED\"", "\"code\":\"OTHER\""));
            DelegatedRoute.Listing l = DelegatedRoute.List(q.Data, q.Recovery);
            Check(l.Unknown.Count == 0 && l.Records.Count == 2 && !DelegatedRoute.QuietRecord(q.Data, l.Records[stemCode]) && DelegatedRoute.QuietRecord(q.Data, l.Records[stemChanged]),
                  "a Restore result whose result is RECOVERED and whose code is not is not quiet");
            DelegatedRoute.RecordState taken = l.Records[stemChanged];
            string changedPath = Path.Combine(DelegatedRoute.RestoresFolder(q.Data), stemChanged + ".result.json");
            File.WriteAllText(changedPath, File.ReadAllText(changedPath) + " ");
            Check(!DelegatedRoute.QuietRecord(q.Data, taken), "a Restore result that changed since the state was taken is not quiet, even when it still parses as RECOVERED");
        }

        // ---------------------------------------------------------------- gap tests, second batch (resolve_run, the anchor, the resolved records, grant_consent, the route check)

        static void RouteResolveGaps(string root, string goldens)
        {
            FakeProcessApi fake = new FakeProcessApi();
            RouteEnv e = new RouteEnv(root, "resolve-gaps");

            // an unreadable run is never resolvable, even by a word that read it as absent
            string unreadableId = RtMakeRun(e, 5, null, false, true, "false");
            File.WriteAllBytes(DelegatedRoute.SummaryPathOf(e.Data, unreadableId), new byte[DelegatedRoute.SummaryLimit + 1]);
            DelegatedRoute.ActionSpec asAbsent = new DelegatedRoute.ActionSpec { Name = "resolve_run", Word = RtWord("resolve the unreadable run", RtWordTime), Run = new DelegatedRoute.RunState { RunId = unreadableId }, RestoreStates = new List<string>(), PressesSha = RtPressesSha(e) };
            Check(DelegatedRoute.ResolveRun(RtResolveContext(e, "request-gap-r01", asAbsent, fake), asAbsent) == "REFUSED:RUN_CHANGED" && !Directory.Exists(DelegatedRoute.ResolvedFolder(e.Data)),
                  "an unreadable run gives RUN_CHANGED even when the word bound the absent state, and no record is written");

            // a Restore state that changed while the count stayed
            string run8 = RtMakeRun(e, 8, null, false, true, "false");
            string folder8 = RtRestoreFolder(e, 8, RtRecovered);
            DelegatedRoute.ActionSpec bound8 = RtResolveSpec(e, run8, "bound with a Restore folder");
            File.WriteAllText(Path.Combine(e.Recovery, folder8, "recovery-record.json"), RtRecovered + " ");
            Check(bound8.RestoreStates.Count == 1 && DelegatedRoute.ResolveRun(RtResolveContext(e, "request-gap-r02", bound8, fake), bound8) == "REFUSED:RUN_CHANGED" && !Directory.Exists(DelegatedRoute.ResolvedFolder(e.Data)),
                  "a Restore folder whose record changed after the word (the count unchanged) gives RUN_CHANGED");

            // a child record that is not what the state recorded counts as live; so does one that does not say started false or a whole pid
            RouteEnv e2 = new RouteEnv(root, "live-gaps");
            string rid = RtMakeRun(e2, 2, null, false, true, "false");
            FakeProcessApi f2 = new FakeProcessApi();
            DelegatedRoute.Context lc = RtContext(e2, RtRequest("request-gap-live", new DelegatedRoute.ActionSpec { Name = "resume" }), null);
            lc.Process = f2;
            DelegatedRoute.Listing ll = DelegatedRoute.List(e2.Data, e2.Recovery);
            Check(DelegatedRoute.LiveProblem(lc, ll, ll.Runs[rid]) == null, "a child record that says started false is not live");
            File.AppendAllText(DelegatedRoute.RunChildPath(e2.Data, rid), " ");
            Check(DelegatedRoute.LiveProblem(lc, ll, ll.Runs[rid]) == "REFUSED:RUN_LIVE", "a child record whose bytes changed since the state was taken counts as live, although it still parses as started false");
            int number = 10;
            foreach (string child in new[] { "{\"schema\":\"modops.route-child.v2\",\"started\":\"no\"}", "{\"schema\":\"modops.route-child.v2\",\"started\":true}" })
            {
                RouteEnv x = new RouteEnv(root, "live-child-" + number);
                string crid = RtMakeRun(x, 2, null, false, true, child);
                DelegatedRoute.ActionSpec cs = RtResolveSpec(x, crid, "resolve " + number);
                Check(DelegatedRoute.ResolveRun(RtResolveContext(x, "request-gap-c" + number, cs, fake), cs) == "REFUSED:RUN_LIVE", "a child record with started that is not a boolean, or true without a pid, gives RUN_LIVE");
                number++;
            }
            RouteEnv lockDir = new RouteEnv(root, "lock-dir");
            string lrid = RtMakeRun(lockDir, 3, null, true, false, null);
            Directory.CreateDirectory(RtLockPath(lockDir, lrid));
            DelegatedRoute.ActionSpec ls = RtResolveSpec(lockDir, lrid, "resolve the lock folder");
            Check(DelegatedRoute.ResolveRun(RtResolveContext(lockDir, "request-gap-lockdir", ls, fake), ls) == "REFUSED:RUN_LIVE", "a lock that is a folder, not a plain file, gives RUN_LIVE");
            Check(DelegatedRoute.LiveProblem(lc, ll, new DelegatedRoute.RunState { RunId = null, Folder = true }) == "REFUSED:RUN_LIVE", "an exception in the liveness check is RUN_LIVE, never not live");

            // the freshness of the word counts the bound files of the run only, not the Restore folders of other runs
            RouteEnv fresh = new RouteEnv(root, "fresh-other");
            string runA = RtMakeRun(fresh, 2, null, false, true, "false");
            string folderB = RtRestoreFolder(fresh, 3, RtRecovered);
            DateTime old = new DateTime(2000, 1, 1, 0, 0, 0, DateTimeKind.Utc);
            File.SetLastWriteTimeUtc(DelegatedRoute.StartPath(fresh.Data, runA), old);
            File.SetLastWriteTimeUtc(DelegatedRoute.RunChildPath(fresh.Data, runA), old);
            File.SetLastWriteTimeUtc(Path.Combine(fresh.Recovery, folderB, "recovery-record.json"), new DateTime(2030, 1, 1, 0, 0, 0, DateTimeKind.Utc));
            DelegatedRoute.ActionSpec specA = RtResolveSpec(fresh, runA, "resolve run A", RtMidTime);
            Check(DelegatedRoute.ResolveRun(RtResolveContext(fresh, "request-gap-fresh", specA, fake), specA) == null, "the freshness counts the run's own bound files only: the newer record of another run's Restore folder does not make the word stale");

            // a resolved record that is accepted only while the state it bound still holds
            RouteEnv acc = new RouteEnv(root, "accept-gaps");
            RtRestoreRecord(acc, 4, "RECOVERED");
            string restoreOnly = acc.Run(4);
            DelegatedRoute.ActionSpec rs = RtResolveSpec(acc, restoreOnly, "resolve a run that only a Restore record names");
            Check(DelegatedRoute.ResolveRun(RtResolveContext(acc, "request-gap-acc", rs, fake), rs) == null && DelegatedRoute.AcceptedBy(DelegatedRoute.List(acc.Data, acc.Recovery), DelegatedRoute.ReadResolved(acc.Data)).Runs.Contains(restoreOnly),
                  "a run named only by a Restore record can be resolved, and the record accepts it");
            string recordFile = Directory.GetFiles(DelegatedRoute.ResolvedFolder(acc.Data))[0];
            string recordText = File.ReadAllText(recordFile);
            File.WriteAllText(recordFile, recordText.Replace(rs.PressesSha, RtHash('4')));
            Check(recordText.Contains(rs.PressesSha) && DelegatedRoute.ReadResolved(acc.Data).Count == 0, "a resolved record whose content no longer hashes to the <d> of its name is ignored");
            File.WriteAllText(recordFile, recordText);
            Check(DelegatedRoute.ReadResolved(acc.Data).Count == 1, "and the untouched record reads again");
            RtRestoreFolder(acc, 4, RtRecovered);
            Check(!DelegatedRoute.AcceptedBy(DelegatedRoute.List(acc.Data, acc.Recovery), DelegatedRoute.ReadResolved(acc.Data)).Runs.Contains(restoreOnly), "a record no longer counts when a Restore appeared for its run (the exact list of Restore states is part of what it accepts)");
            File.Delete(recordFile);
            DelegatedRoute.ActionSpec rs2 = RtResolveSpec(acc, restoreOnly, "resolve it again with both Restores");
            Check(DelegatedRoute.ResolveRun(RtResolveContext(acc, "request-gap-acc2", rs2, fake), rs2) == null, "a new word for the new list resolves it again");
            Directory.CreateDirectory(DelegatedRoute.AutopilotFolder(acc.Data));
            File.WriteAllBytes(DelegatedRoute.SummaryPathOf(acc.Data, restoreOnly), new byte[DelegatedRoute.SummaryLimit + 1]);
            DelegatedRoute.Listing unreadable = DelegatedRoute.List(acc.Data, acc.Recovery);
            Check(unreadable.Unknown.Contains("run:" + restoreOnly) && !DelegatedRoute.AcceptedBy(unreadable, DelegatedRoute.ReadResolved(acc.Data)).Runs.Contains(restoreOnly), "a run that became unreadable is never accepted by a resolved record, even one that bound the absent run state");

            // what the route check hands to the session: the accepted runs and Restores with their current states
            RouteFix f = RtAnchored(root, "resolve-base", goldens);
            string lone = RtMakeRun(f.Env, 30, null, false, true, "false");
            DelegatedRoute.ActionSpec loneSpec = RtResolveSpec(f.Env, lone, "resolve the lone run");
            Check(DelegatedRoute.ResolveRun(RtResolveContext(f.Env, "request-gap-base-1", loneSpec, fake), loneSpec) == null, "the lone run is resolved");
            string loneRestore = RtRestoreFolder(f.Env, 31, RtRecovered);
            string loneRecord = RtRestoreRecord(f.Env, 31, "RECOVERED");
            string run31 = RtMakeRun(f.Env, 31, null, false, true, "false");
            DelegatedRoute.ActionSpec spec31 = RtResolveSpec(f.Env, run31, "resolve run 31 with its Restores");
            Check(spec31.RestoreStates.Count == 2 && DelegatedRoute.ResolveRun(RtResolveContext(f.Env, "request-gap-base-2", spec31, fake), spec31) == null, "a run with a Restore folder and a Restore record is resolved");
            DelegatedRoute.RouteVerdict verdict = DelegatedRoute.CheckDifference(f.Env.Data, f.Env.Recovery, f.Session.RunId, f.Summary, null);
            DelegatedRoute.Listing now = DelegatedRoute.List(f.Env.Data, f.Env.Recovery);
            Check(verdict.Code == null && verdict.Base != null && verdict.Base.Runs.ContainsKey(lone) && verdict.Base.Runs[lone] == now.Runs[lone].CanonText() && verdict.Base.Runs.ContainsKey(run31) &&
                  verdict.Base.Restores.ContainsKey(loneRestore) && verdict.Base.Restores[loneRestore] == now.Folders[loneRestore].CanonText() && verdict.Base.Restores.ContainsKey(loneRecord) && verdict.Base.Restores[loneRecord] == now.Records[loneRecord].CanonText(),
                  "the route session's base holds the accepted runs, Restore folders and Restore records with their current states, besides the anchor's own items");

            // the anchors folder is a folder, nothing else
            RouteEnv fileAnchors = new RouteEnv(root, "anchors-file");
            Directory.CreateDirectory(DelegatedRoute.AutopilotFolder(fileAnchors.Data));
            File.WriteAllText(Path.Combine(DelegatedRoute.AutopilotFolder(fileAnchors.Data), "anchors"), "a file where the folder should be");
            Check(DelegatedRoute.List(fileAnchors.Data, fileAnchors.Recovery).Unknown.Contains("autopilot:anchors"), "an anchors entry that is not a plain folder is an unknown entry");
        }

        static void RouteAnchorGaps(string root, string goldens)
        {
            // TryWriteAnchor refuses a base that does not belong to its press list or that already holds the run
            RouteEnv x = new RouteEnv(root, "anchor-gaps");
            RouteFix g = RtClickRun(x, root, goldens, false);
            string runId = g.Session.RunId;
            List<string> alog = new List<string>();
            string saved = g.Session.AnchorBase.PressesSha256;
            g.Session.AnchorBase.PressesSha256 = RtHash('7');
            Check(!DelegatedRoute.TryWriteAnchor(x.Data, g.Session, 3, alog.Add) && !File.Exists(DelegatedRoute.AnchorPath(x.Data, runId)) && alog.Count == 1 && alog[0].Contains("PRESSES"), "a base whose presses_sha256 is not the hash of its press list writes no anchor");
            g.Session.AnchorBase.PressesSha256 = saved;
            g.Session.AnchorBase.Runs[runId] = "x";
            Check(!DelegatedRoute.TryWriteAnchor(x.Data, g.Session, 3, alog.Add) && !File.Exists(DelegatedRoute.AnchorPath(x.Data, runId)) && alog.Count == 2 && alog[1].Contains("BASE_HAS_RUN"), "a base that already holds the run itself writes no anchor");
            g.Session.AnchorBase.Runs.Remove(runId);
            Directory.CreateDirectory(DelegatedRoute.AnchorsFolder(x.Data));
            File.WriteAllText(DelegatedRoute.AnchorPath(x.Data, runId), "sentinel");
            Check(!DelegatedRoute.TryWriteAnchor(x.Data, g.Session, 3, alog.Add) && File.ReadAllText(DelegatedRoute.AnchorPath(x.Data, runId)) == "sentinel" && alog.Count == 3 && alog[2].StartsWith(Lang.T("ap.anchor.failed"), StringComparison.Ordinal),
                  "an existing anchor is never replaced: the write fails, logs ap.anchor.failed and leaves the file as it was");
            File.Delete(DelegatedRoute.AnchorPath(x.Data, runId));
            File.Delete(DelegatedRoute.PressListPath(x.Data, runId));
            Check(DelegatedRoute.TryWriteAnchor(x.Data, g.Session, 3, alog.Add) && File.Exists(DelegatedRoute.AnchorPath(x.Data, runId)) && File.Exists(DelegatedRoute.PressListPath(x.Data, runId)), "and with those obstacles gone the anchor and its press list are written");

            // the closed shape of an anchor: started_by, schema and the size of each list
            string anchorPath = DelegatedRoute.AnchorPath(x.Data, runId);
            string anchorText = File.ReadAllText(anchorPath);
            Check(DelegatedRoute.ReadAnchor(x.Data, runId) != null, "the anchor reads back");
            File.WriteAllText(anchorPath, anchorText.Replace("\"started_by\":\"click\"", "\"started_by\":\"series\""));
            Check(anchorText.Contains("\"started_by\":\"click\"") && DelegatedRoute.ReadAnchor(x.Data, runId) == null, "an anchor whose started_by is series is refused");
            File.WriteAllText(anchorPath, anchorText.Replace("\"schema\":\"" + DelegatedRoute.AnchorSchema + "\"", "\"schema\":\"modops.route-anchor.v9\""));
            Check(DelegatedRoute.ReadAnchor(x.Data, runId) == null, "an anchor with another schema is refused");
            File.WriteAllText(anchorPath, anchorText);
            Dictionary<string, object> own = RtJson(anchorPath);
            string summarySha = RtStr(own, "summary_sha256"), pressesSha = RtStr(own, "presses_sha256");
            foreach (int count in new[] { DelegatedRoute.MaxItems, DelegatedRoute.MaxItems + 1 })
            {
                StringBuilder entries = new StringBuilder();
                for (int i = 0; i < count; i++)
                {
                    if (i > 0) { entries.Append(','); }
                    entries.Append("{\"child\":\"absent\",\"folder\":true,\"run_id\":\"run-20261019T").Append(i.ToString("000000000", CultureInfo.InvariantCulture)).Append("Z-").Append(i.ToString("x8", CultureInfo.InvariantCulture)).Append("\",\"start\":\"absent\",\"summary\":\"").Append(summarySha).Append("\"}");
                }
                File.WriteAllText(anchorPath, "{\"entries\":[" + entries + "],\"presses_sha256\":\"" + pressesSha + "\",\"recovery\":[],\"run_id\":\"" + runId + "\",\"schema\":\"" + DelegatedRoute.AnchorSchema + "\",\"started_by\":\"click\",\"summary_sha256\":\"" + summarySha + "\"}");
                DelegatedRoute.AnchorDoc big = DelegatedRoute.ReadAnchor(x.Data, runId);
                Check(count == DelegatedRoute.MaxItems ? big != null && big.Runs.Count == count : big == null, count == DelegatedRoute.MaxItems ? "an anchor with exactly 8192 entries reads" : "an anchor with more than 8192 entries is refused");
            }
            File.WriteAllText(anchorPath, anchorText);

            // an anchored Restore that changed is not the item the anchor recorded
            RouteFix f = RtAnchored(root, "anchor-restore-changed", goldens);
            string folderRecord = Path.Combine(f.Env.Recovery, f.Folder, "recovery-record.json");
            File.WriteAllText(folderRecord, RtRecovered + " ");
            DelegatedRoute.RouteVerdict v = DelegatedRoute.CheckDifference(f.Env.Data, f.Env.Recovery, f.Session.RunId, f.Summary, null);
            Check(v.Code == "REFUSED:UNRESOLVED_RESTORE" && v.Detail == f.Folder, "a Restore folder whose record changed after the anchor gives UNRESOLVED_RESTORE");
            File.WriteAllText(folderRecord, RtRecovered);
            Check(DelegatedRoute.CheckDifference(f.Env.Data, f.Env.Recovery, f.Session.RunId, f.Summary, null).Code == null, "and with the record restored it passes");
            string resultPath = Path.Combine(DelegatedRoute.RestoresFolder(f.Env.Data), f.Record + ".result.json");
            string resultText = File.ReadAllText(resultPath);
            File.WriteAllText(resultPath, resultText + " ");
            v = DelegatedRoute.CheckDifference(f.Env.Data, f.Env.Recovery, f.Session.RunId, f.Summary, null);
            Check(v.Code == "REFUSED:UNRESOLVED_RESTORE" && v.Detail == f.Record, "a Restore record whose result changed after the anchor gives UNRESOLVED_RESTORE");
            File.WriteAllText(resultPath, resultText);

            // the presses: only a bound value that is the current one re-arms the check, and an unlistable folder is STOP_STATE
            RouteFix p = RtAnchored(root, "anchor-bound-wrong", goldens);
            DelegatedRoute.RecordPress(p.Env.Data, "stop");
            Check(DelegatedRoute.CheckDifference(p.Env.Data, p.Env.Recovery, p.Session.RunId, p.Summary, new List<string> { RtHash('3') }).Code == "REFUSED:STOP_CHANGED", "a bound presses value that is not the current one does not re-arm the presses check");
            Check(DelegatedRoute.CheckDifference(p.Env.Data, p.Env.Recovery, p.Session.RunId, p.Summary, new List<string> { RtHash('3'), RtPressesSha(p.Env) }).Code == null, "and the current one among others does");
            File.WriteAllText(Path.Combine(DelegatedRoute.PressesFolder(p.Env.Data), "stray.txt"), "x");
            Check(DelegatedRoute.CheckDifference(p.Env.Data, p.Env.Recovery, p.Session.RunId, p.Summary, null).Code == "REFUSED:STOP_STATE", "press records that cannot be listed give STOP_STATE");

            // the route check passes the actions' bound presses on to the difference
            RouteFix q = RtAnchored(root, "check-bound", goldens);
            DelegatedRoute.RecordPress(q.Env.Data, "stop");
            DelegatedRoute.Context c = RtContext(q.Env, RtRequest("request-gap-check", new DelegatedRoute.ActionSpec { Name = "start_observed", Downloads = root }), null);
            DelegatedRoute.RouteStateDoc match = new DelegatedRoute.RouteStateDoc { Reason = "MATCH", RunId = q.Session.RunId };
            Check(DelegatedRoute.RouteCheck(c, match).Code == "REFUSED:STOP_CHANGED", "the route check refuses changed presses");
            c.BoundPresses.Add(RtPressesSha(q.Env));
            Check(DelegatedRoute.RouteCheck(c, match).Code == null, "and passes them once an action of the same request bound them");
        }

        static void RouteGrantGaps(string root)
        {
            // the consent bytes the word saw are compared, besides the ticks
            RouteEnv w = new RouteEnv(root, "grant-gaps");
            AutonomyConsent.Save(w.Consent, AutonomyConsent.Withdraw());
            string sha = RtShaFile(w.Consent);
            long ticks = new FileInfo(w.Consent).LastWriteTimeUtc.Ticks;
            DelegatedRoute.ActionSpec wrongBytes = new DelegatedRoute.ActionSpec { Name = "grant_consent", Word = RtWord("Grant against other bytes.", RtWordTime), Names = new List<string> { "autopilot" }, ConsentAbsent = false, ConsentSha = RtHash('5'), ConsentTicks = ticks, PressesSha = RtPressesSha(w) };
            DelegatedRoute.GrantPlan plan;
            Check(DelegatedRoute.GrantPrepare(RtContext(w, RtRequest("request-gap-g00", wrongBytes), null), wrongBytes, RtStatus(true, "CONSENT_LOADED", new string[0]), out plan) == "REFUSED:CONSENT_CHANGED" && plan == null, "a consent file with the recorded ticks but other bytes gives CONSENT_CHANGED");
            DelegatedRoute.ActionSpec rightBytes = new DelegatedRoute.ActionSpec { Name = "grant_consent", Word = RtWord("Grant against the same bytes.", RtWordTime), Names = new List<string> { "autopilot" }, ConsentAbsent = false, ConsentSha = sha, ConsentTicks = ticks, PressesSha = RtPressesSha(w) };
            Check(DelegatedRoute.GrantPrepare(RtContext(w, RtRequest("request-gap-g01", rightBytes), null), rightBytes, RtStatus(true, "CONSENT_LOADED", new string[0]), out plan) == null && plan != null, "and the recorded bytes and ticks pass");

            // the two late checks inside GrantWrite: before the intent (nothing audited) and after the re-read (an intent and an outcome record, the writer not called)
            foreach (int flipAt in new[] { 1, 2 })
            {
                RouteEnv r = new RouteEnv(root, "grant-late-" + flipAt);
                DelegatedRoute.ActionSpec spec = new DelegatedRoute.ActionSpec { Name = "grant_consent", Word = RtWord("Grant autopilot, late " + flipAt + ".", RtWordTime), Names = new List<string> { "autopilot" }, ConsentAbsent = true, PressesSha = RtPressesSha(r) };
                DelegatedRoute.GrantPlan p2;
                Check(DelegatedRoute.GrantPrepare(RtContext(r, RtRequest("request-gap-g1" + flipAt, spec), null), spec, RtStatus(true, "CONSENT_ABSENT", new string[0]), out p2) == null, "the plan is made");
                int calls = 0, writes = 0;
                DelegatedRoute.Context ctx = RtContext(r, RtRequest("request-gap-g2" + flipAt, spec), () => ++calls >= flipAt ? "REFUSED:OWNER_STOP" : null);
                string code = DelegatedRoute.GrantWrite(ctx, p2, d => writes++);
                Check(code == "REFUSED:OWNER_STOP" && writes == 0 && !File.Exists(r.Consent) && RtFiles(DelegatedRoute.AuditFolder(r.Data)) == (flipAt == 1 ? 0 : 2),
                      flipAt == 1 ? "a cancel before the write's intent gives OWNER_STOP with nothing audited and the writer not called"
                                  : "a cancel after the intent and the re-read gives OWNER_STOP with an intent and an outcome record, and the writer is not called");
            }
        }

        static void RouteShapeGaps(string root)
        {
            // the request's closed shapes: file identity length, consent ticks sign, the unreadable count
            string clearJson = "{\"action\":\"clear_stop\",\"owner_word\":" + RtWordJson("c", RtWordTime) + ",\"stop_entry\":{\"creation_utc_ticks\":638000000000000000,\"file_id\":\"00000001-0000000000000002\"},\"presses_sha256\":\"" + RtHash('a') + "\"}";
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-shape-1", clearJson)) != null && DelegatedRoute.ParseRequest(RtRequestBytes("request-shape-1", clearJson.Replace("00000001-0000000000000002", "00000001-2"))) == null,
                  "a file identity needs 8 hex digits, a dash and 16 hex digits");
            string consent = "{\"action\":\"grant_consent\",\"names\":[\"autopilot\"],\"owner_word\":" + RtWordJson("g", RtWordTime) + ",\"consent\":{\"sha256\":\"" + RtHash('c') + "\",\"last_write_utc_ticks\":638000000000000001},\"presses_sha256\":\"" + RtHash('a') + "\"}";
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-shape-2", consent)) != null && DelegatedRoute.ParseRequest(RtRequestBytes("request-shape-2", consent.Replace("638000000000000001", "-1"))) == null, "consent ticks may not be negative");
            Check(DelegatedRoute.ParseRouteState(RtStateBytes("NO_MATCH", null, null)) != null &&
                  DelegatedRoute.ParseRouteState(Encoding.UTF8.GetBytes(Encoding.UTF8.GetString(RtStateBytes("NO_MATCH", null, null)).Replace("\"unreadable\":0", "\"unreadable\":1000000"))) != null &&
                  DelegatedRoute.ParseRouteState(Encoding.UTF8.GetBytes(Encoding.UTF8.GetString(RtStateBytes("NO_MATCH", null, null)).Replace("\"unreadable\":0", "\"unreadable\":1000001"))) == null, "the unreadable count is at most a million");

            // names in the press, Restore and watched folders
            RouteEnv e = new RouteEnv(root, "shape-gaps");
            string[] names; string problem;
            Directory.CreateDirectory(DelegatedRoute.PressesFolder(e.Data));
            File.WriteAllText(Path.Combine(DelegatedRoute.PressesFolder(e.Data), "20261019T1200000000000Z-abc.json"), "{}");
            Check(!DelegatedRoute.TryListPresses(e.Data, out names, out problem) && problem == "STOP_STATE", "a press file name with a short hex part gives STOP_STATE");
            Directory.CreateDirectory(DelegatedRoute.RestoresFolder(e.Data));
            File.WriteAllText(Path.Combine(DelegatedRoute.RestoresFolder(e.Data), "20261019T1200000000000Z-abc.intent.json"), "{}");
            Directory.CreateDirectory(Path.Combine(e.Recovery, e.Run(1) + "-20261019T1200000Z-00000001"));
            Directory.CreateDirectory(DelegatedRoute.AutopilotFolder(e.Data));
            File.WriteAllText(Path.Combine(DelegatedRoute.AutopilotFolder(e.Data), e.Run(2)), "a file named like a run");
            File.WriteAllText(Path.Combine(e.Recovery, e.Run(3) + "-20261019T120000Z-00000003"), "a file named like a Restore folder");
            DelegatedRoute.Listing l = DelegatedRoute.List(e.Data, e.Recovery);
            string unknown = string.Join("|", l.Unknown);
            Check(unknown.Contains("restores:20261019T1200000000000Z-abc.intent.json") && unknown.Contains("recovery:" + e.Run(1) + "-20261019T1200000Z-00000001") && unknown.Contains("autopilot:" + e.Run(2)) && unknown.Contains("recovery:" + e.Run(3) + "-20261019T120000Z-00000003"),
                  "a Restore stem with a short hex part, a Restore folder name with another time length, a file named like a run and a file named like a Restore folder are unknown entries");

            // the listing bound counts unknown entries, and an unreadable watched folder is a problem
            RouteEnv u = new RouteEnv(root, "shape-unknown");
            Directory.CreateDirectory(DelegatedRoute.AutopilotFolder(u.Data));
            for (int i = 0; i < 3; i++) { File.WriteAllText(Path.Combine(DelegatedRoute.AutopilotFolder(u.Data), "stray" + i + ".txt"), "x"); }
            Check(DelegatedRoute.List(u.Data, u.Recovery, 2).TooMany && !DelegatedRoute.List(u.Data, u.Recovery, 3).TooMany, "more unknown entries than the bound count as too many");
            RouteEnv f = new RouteEnv(root, "shape-file");
            File.WriteAllText(DelegatedRoute.AutopilotFolder(f.Data), "a file where the folder should be");
            Check(DelegatedRoute.List(f.Data, f.Recovery).Problem == "UNREADABLE", "a watched folder that cannot be inspected is a listing problem");

            // WriteStart takes the three start kinds only
            AutopilotRun.Session s = AutopilotRun.NewObservedSession(e.Data, root, root, DateTime.UtcNow);
            s.StartedBy = "other";
            Check(Throws(() => DelegatedRoute.WriteStart(e.Data, s)), "WriteStart refuses an unknown start kind");

            // a relative request path is refused even when it resolves to the requests folder
            RouteEnv r = new RouteEnv(root, "shape-request");
            Directory.CreateDirectory(DelegatedRoute.RequestsFolder(r.Data));
            File.WriteAllBytes(Path.Combine(DelegatedRoute.RequestsFolder(r.Data), "req.json"), RtRequestBytes("request-shape-3", RtResume("w")));
            byte[] bytes;
            Check(DelegatedRoute.ReadRequestFile(r.Data, Path.Combine(DelegatedRoute.RequestsFolder(r.Data), "req.json"), out bytes) == null, "an absolute request path inside the requests folder is read");
            string cwd = Environment.CurrentDirectory;
            try
            {
                Environment.CurrentDirectory = DelegatedRoute.RequestsFolder(r.Data);
                Check(DelegatedRoute.ReadRequestFile(r.Data, "req.json", out bytes) == "REQUEST" && bytes == null, "a relative request path is refused");
            }
            finally { Environment.CurrentDirectory = cwd; }

            // a word at the very instant of the act is not later than it
            RouteEnv w = new RouteEnv(root, "shape-instant");
            AutopilotRun.RequestStop(w.Data);
            DateTime instant = new DateTime(2030, 6, 1, 12, 0, 0, DateTimeKind.Utc);
            File.SetCreationTimeUtc(AutopilotRun.StopPath(w.Data), instant);
            DelegatedRoute.ActionSpec same = RtClearSpec(w, "2030-06-01T12:00:00.000Z");
            Check(DelegatedRoute.ClearStopAction(RtContext(w, RtRequest("request-shape-4", same), null), same) == "REFUSED:WORD_STALE" && AutopilotRun.PendingStop(w.Data).Pending, "a word at the same instant as the stop entry's creation is stale");
            DelegatedRoute.ActionSpec later = RtClearSpec(w, "2030-06-01T12:00:00.001Z");
            Check(DelegatedRoute.ClearStopAction(RtContext(w, RtRequest("request-shape-5", later), null), later) == null, "a word a millisecond later passes");
        }

        // ---------------------------------------------------------------- repair 1 (review route1-1): protective stops are audited, -0 is refused, create-only writes stay inside the plain tree, readers fail closed, a lone child record is judged

        static void RouteRepairStop(string root)
        {
            // the protective stop write is audited around, and an audit failure never skips it
            RouteEnv e = new RouteEnv(root, "protective");
            DelegatedRoute.Audit audit = new DelegatedRoute.Audit(e.Data, "request-protect-01", RtHash('d'));
            int writes = 0;
            DelegatedRoute.ProtectiveStop(audit, "consent_click", AutopilotRun.StopPath(e.Data), delegate { writes++; AutopilotRun.RequestStop(e.Data); }, () => new DelegatedRoute.ProtectiveResult { Outcome = "OK", ProcessStopEntryFailed = false, ProcessPressUnrecorded = true });
            string[] files = Directory.GetFiles(DelegatedRoute.AuditFolder(e.Data));
            Check(writes == 1 && AutopilotRun.PendingStop(e.Data).Pending && files.Length == 2, "a protective stop writes the entry once and leaves an intent and an outcome record");
            Dictionary<string, object> intent = RtJson(Array.Find(files, f => f.EndsWith("-0-intent.json", StringComparison.Ordinal))), outcome = RtJson(Array.Find(files, f => f.EndsWith("-0-outcome.json", StringComparison.Ordinal)));
            Check(RtStr(intent, "action") == "protective_stop" && RtStr(intent, "phase") == "intent" && ((Dictionary<string, object>)intent["checks"])["reason"] as string == "consent_click" && intent["outcome"] == null &&
                  RtStr(outcome, "phase") == "outcome" && RtStr(outcome, "outcome") == "OK" && RtStr(outcome, "request_id") == "request-protect-01", "the records name the action protective_stop, the reason, sequence 0 and the outcome the stop reported");
            string emptySha = DelegatedRoute.Sha(new byte[0]);
            Check(RtStr(intent, "target") == AutopilotRun.StopPath(e.Data) && RtStr(intent, "target_sha256_before") == "absent" && intent["target_sha256_after"] == null &&
                  RtStr(outcome, "target") == AutopilotRun.StopPath(e.Data) && RtStr(outcome, "target_sha256_before") == "absent" && RtStr(outcome, "target_sha256_after") == emptySha,
                  "the records name the stop entry with its sha256 before (absent) and after (the empty file)");
            Dictionary<string, object> outChecks = (Dictionary<string, object>)outcome["checks"];
            Check(RtFlag(outChecks, "process_stop_entry_failed", false) && RtFlag(outChecks, "process_press_unrecorded", true) && !((Dictionary<string, object>)intent["checks"]).ContainsKey("process_press_unrecorded"),
                  "the outcome record carries the process-wide flags as separate fields, and the intent record none");
            System.Threading.Thread.Sleep(10);
            audit.ExeSha256 = new string('a', 64); audit.SourceHead = new string('b', 40); audit.EnvironmentSha256 = new string('c', 64);
            DelegatedRoute.ProtectiveStop(audit, "close", AutopilotRun.StopPath(e.Data), delegate { }, () => new DelegatedRoute.ProtectiveResult { Outcome = "FAILED:PRESS" });
            string[] later = Array.FindAll(Directory.GetFiles(DelegatedRoute.AuditFolder(e.Data)), f => f.EndsWith("-0-outcome.json", StringComparison.Ordinal));
            Dictionary<string, object> verified = null;
            foreach (string f in later) { Dictionary<string, object> d = RtJson(f); if (RtStr(d, "outcome") == "FAILED:PRESS") { verified = d; } }
            Check(verified != null && RtStr(verified, "target_sha256_before") == emptySha && RtStr(verified, "target_sha256_after") == emptySha && RtStr(verified, "exe_sha256") == new string('a', 64) && RtStr(verified, "source_head") == new string('b', 40) &&
                  RtStr(verified, "environment_sha256") == new string('c', 64), "an existing entry is recorded with the same hash before and after (verified, not created), with the build facts of the audit");
            System.Threading.Thread.Sleep(10);
            DelegatedRoute.Request r = RtRequest("request-protect-01", new DelegatedRoute.ActionSpec { Name = "resume", Word = RtWord("protect word", RtWordTime), PressesSha = RtHash('a') });
            Check(DelegatedRoute.Claim(e.Data, r, 1, null) == null, "the protective records carry sequence 0, so a later claim of the same request is not a replay");
            // an audit that cannot be written, an absent audit and an outcome that throws change nothing about the stop
            RouteEnv broken = new RouteEnv(root, "protective-broken");
            Directory.CreateDirectory(DelegatedRoute.DelegationFolder(broken.Data));
            File.WriteAllText(DelegatedRoute.AuditFolder(broken.Data), "a file where the folder should be");
            int brokenWrites = 0;
            DelegatedRoute.ProtectiveStop(new DelegatedRoute.Audit(broken.Data, "request-protect-02", RtHash('d')), "close", AutopilotRun.StopPath(broken.Data), delegate { brokenWrites++; }, () => new DelegatedRoute.ProtectiveResult { Outcome = "OK" });
            DelegatedRoute.ProtectiveStop(null, "close", AutopilotRun.StopPath(broken.Data), delegate { brokenWrites++; }, () => new DelegatedRoute.ProtectiveResult { Outcome = "OK" });
            DelegatedRoute.ProtectiveStop(new DelegatedRoute.Audit(broken.Data, "request-protect-02", RtHash('d')), "close", "bad<target", delegate { brokenWrites++; }, null);
            Check(brokenWrites == 3, "an audit that cannot be written, no audit at all, and a target that cannot be read never skip or delay the stop write");
            RouteEnv thrown = new RouteEnv(root, "protective-throw");
            DelegatedRoute.Audit ta = new DelegatedRoute.Audit(thrown.Data, "request-protect-03", RtHash('d'));
            Check(Throws(() => DelegatedRoute.ProtectiveStop(ta, "close", AutopilotRun.StopPath(thrown.Data), delegate { throw new IOException("write"); }, () => new DelegatedRoute.ProtectiveResult { Outcome = "FAILED:ENTRY" })) && RtFiles(DelegatedRoute.AuditFolder(thrown.Data)) == 2,
                  "a stop write that throws still leaves its outcome record, and the exception is not swallowed");
            RouteEnv bad = new RouteEnv(root, "protective-outcome");
            DelegatedRoute.ProtectiveStop(new DelegatedRoute.Audit(bad.Data, "request-protect-04", RtHash('d')), "close", AutopilotRun.StopPath(bad.Data), delegate { }, () => { throw new InvalidOperationException("outcome"); });
            string outcomeFile = Array.Find(Directory.GetFiles(DelegatedRoute.AuditFolder(bad.Data)), f => f.EndsWith("-0-outcome.json", StringComparison.Ordinal));
            Check(outcomeFile != null && RtStr(RtJson(outcomeFile), "outcome") == "FAILED:OUTCOME", "an outcome that throws is recorded as FAILED:OUTCOME");

            // a create-only write never creates a folder through a link in the chain (the chain is checked before CreateDirectory)
            string target = Path.Combine(root, "junction-target-" + Guid.NewGuid().ToString("N").Substring(0, 8));
            Directory.CreateDirectory(target);
            RouteEnv j = new RouteEnv(root, "junction");
            string link = DelegatedRoute.DelegationFolder(j.Data);
            System.Diagnostics.ProcessStartInfo mk = new System.Diagnostics.ProcessStartInfo("cmd.exe", "/c mklink /J \"" + link + "\" \"" + target + "\"") { UseShellExecute = false, CreateNoWindow = true };
            using (System.Diagnostics.Process p = System.Diagnostics.Process.Start(mk)) { p.WaitForExit(); }
            try
            {
                AutopilotRun.Session s = AutopilotRun.NewObservedSession(j.Data, root, root, DateTime.UtcNow);
                Check(Directory.Exists(link) && Throws(() => DelegatedRoute.WriteStart(j.Data, s)) && Directory.GetFileSystemEntries(target).Length == 0,
                      "with delegation\\ a junction, the create-only writer throws and creates nothing under the junction's target");
            }
            finally { if (Directory.Exists(link)) { Directory.Delete(link); } Directory.Delete(target, true); }
        }

        static void RouteRepairShapes(string root)
        {
            string clearJson = "{\"action\":\"clear_stop\",\"owner_word\":" + RtWordJson("c", RtWordTime) + ",\"stop_entry\":{\"creation_utc_ticks\":0,\"file_id\":\"00000001-0000000000000002\"},\"presses_sha256\":\"" + RtHash('a') + "\"}";
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-neg-0", clearJson)) != null && DelegatedRoute.ParseRequest(RtRequestBytes("request-neg-0", clearJson.Replace("\"creation_utc_ticks\":0", "\"creation_utc_ticks\":-0"))) == null,
                  "a stop binding with ticks -0 is refused (the integer must be written canonically); 0 is accepted");
            string state = Encoding.UTF8.GetString(RtStateBytes("NO_MATCH", null, null));
            Check(DelegatedRoute.ParseRouteState(Encoding.UTF8.GetBytes(state)) != null && DelegatedRoute.ParseRouteState(Encoding.UTF8.GetBytes(state.Replace("\"unreadable\":0", "\"unreadable\":-0"))) == null, "a route-state document with unreadable -0 is refused; 0 is accepted");
        }

        static void RouteRepairReaders(string root)
        {
            // DispatchedRuns fails closed on a start record it cannot read
            RouteEnv e = new RouteEnv(root, "readers-closed");
            Directory.CreateDirectory(DelegatedRoute.StartsFolder(e.Data));
            File.WriteAllText(Path.Combine(DelegatedRoute.StartsFolder(e.Data), "other-name.json"), "x");
            Check(DelegatedRoute.DispatchedRuns(e.Data, "request-read-001", null, id => true).Count == 0, "a .json entry whose name is not a run id is ignored");
            Directory.CreateDirectory(Path.Combine(DelegatedRoute.StartsFolder(e.Data), e.Run(1) + ".json"));
            Check(Throws(() => DelegatedRoute.DispatchedRuns(e.Data, "request-read-001", null, id => true)), "a start record that is a folder gives an error, not a missing run");
            Directory.Delete(Path.Combine(DelegatedRoute.StartsFolder(e.Data), e.Run(1) + ".json"));
            File.WriteAllText(Path.Combine(DelegatedRoute.StartsFolder(e.Data), e.Run(1) + ".json"), "not json");
            Check(Throws(() => DelegatedRoute.DispatchedRuns(e.Data, "request-read-001", null, id => true)), "a start record that does not parse gives an error");
        }

        static void RouteRepairLive(string root)
        {
            // a lone child record (no start record, no run folder) is judged by its process
            FakeProcessApi fake = new FakeProcessApi();
            long created = 7777;
            fake.Live[4242] = created;
            Func<string, string> loneChild = delegate(string name)
            {
                RouteEnv x = new RouteEnv(root, "lone-child-" + name);
                string rid = RtMakeRun(x, 2, null, false, false, RtChildJson(4242, created));
                DelegatedRoute.ActionSpec s = RtResolveSpec(x, rid, "resolve " + name);
                return DelegatedRoute.ResolveRun(RtResolveContext(x, "request-lone-" + name, s, fake), s);
            };
            Check(loneChild("live") == "REFUSED:RUN_LIVE", "a lone child record whose process is live gives RUN_LIVE, with or without a start record");
            fake.Live.Remove(4242); fake.Exited.Add(4242);
            Check(loneChild("ended") == null, "and a lone child record of an ended process can be resolved");
        }

        // ---------------------------------------------------------------- the environment, the close timer's window predicate and the controller's readers

        sealed class FakeWindows : DelegatedRoute.IWindowApi
        {
            public readonly List<IntPtr> Windows = new List<IntPtr>();
            public readonly HashSet<IntPtr> Hidden = new HashSet<IntPtr>();
            public IntPtr[] ThreadWindows(uint threadId) { return Windows.ToArray(); }
            public bool IsVisible(IntPtr window) { return !Hidden.Contains(window); }
        }

        [System.Runtime.InteropServices.DllImport("user32.dll")]
        static extern bool PostMessage(IntPtr window, uint message, IntPtr w, IntPtr l);

        const uint WmClose = 0x0010;

        static void RouteWindows(string root)
        {
            // the predicate over the seam
            FakeWindows seam = new FakeWindows();
            IntPtr main = new IntPtr(100);
            seam.Windows.Add(main);
            Check(DelegatedRoute.OtherVisibleWindows(seam, 1, main) == 0, "the main form alone is no other window");
            seam.Windows.Add(new IntPtr(200));
            seam.Windows.Add(new IntPtr(300));
            seam.Hidden.Add(new IntPtr(300));
            Check(DelegatedRoute.OtherVisibleWindows(seam, 1, main) == 1, "a visible top-level window of the thread counts; a hidden one does not");
            Check(DelegatedRoute.CloseAllowed(false, false, false, 0) && !DelegatedRoute.CloseAllowed(true, false, false, 0) && !DelegatedRoute.CloseAllowed(false, true, false, 0) &&
                  !DelegatedRoute.CloseAllowed(false, false, true, 0) && !DelegatedRoute.CloseAllowed(false, false, false, 1), "the window may close only when idle, with no run, orphan or callback, no alarm and no other window");

            // only when the session is interactive (CI's service session shows no visible window): a plain owned top-level Form shown modelessly, a real MessageBox (OK only) and a
            // real FolderBrowserDialog, each closed by a posted WM_CLOSE; each thread is joined with a fixed 30 s timeout that records FAIL
            if (Environment.UserInteractive)
            {
                RtWindowRun("a plain owned top-level Form", delegate(System.Windows.Forms.Form main2) { return null; }, null);
                RtWindowRun("a real MessageBox", delegate(System.Windows.Forms.Form main2) { return new Action(delegate { System.Windows.Forms.MessageBox.Show(main2, "ROUTE-1 test box (closes itself)", "ROUTE-1 test", System.Windows.Forms.MessageBoxButtons.OK); }); }, "box");
                RtWindowRun("a real FolderBrowserDialog", delegate(System.Windows.Forms.Form main2) { return new Action(delegate { using (System.Windows.Forms.FolderBrowserDialog d = new System.Windows.Forms.FolderBrowserDialog()) { d.ShowDialog(main2); } }); }, "dialog");
                Console.WriteLine("INTERACTIVE-WINDOWS RAN");
            }
            else { Console.WriteLine("INTERACTIVE-WINDOWS SKIPPED-NONINTERACTIVE"); }
        }

        // One window scenario on its own STA thread: a main form, then (owned) a plain Form or the modal `show` action. The test thread watches the thread's windows through the real EnumThreadWindows
        // seam and closes only the windows it finds there, with a posted WM_CLOSE.
        static void RtWindowRun(string what, Func<System.Windows.Forms.Form, Action> modal, string kind)
        {
            uint threadId = 0;
            IntPtr mainHandle = IntPtr.Zero;
            bool ready = false, stop = false, closedByWindowsMessage = false;
            System.Threading.Thread ui = new System.Threading.Thread(delegate()
            {
                try
                {
                    using (System.Windows.Forms.Form main = new System.Windows.Forms.Form { ShowInTaskbar = false })
                    {
                        main.Show();
                        mainHandle = main.Handle;
                        threadId = DelegatedRoute.CurrentThreadId();
                        System.Windows.Forms.Form owned = null;
                        Action show = modal(main);
                        if (show == null) { owned = new System.Windows.Forms.Form { Owner = main, ShowInTaskbar = false }; owned.Show(); }
                        ready = true;
                        if (show != null) { show(); closedByWindowsMessage = true; }
                        DateTime until = DateTime.UtcNow.AddSeconds(30);
                        while (!stop && DateTime.UtcNow < until) { System.Windows.Forms.Application.DoEvents(); System.Threading.Thread.Sleep(10); }
                        if (owned != null) { closedByWindowsMessage = owned.IsDisposed; owned.Dispose(); }
                    }
                }
                catch (Exception) { }
            });
            ui.SetApartmentState(System.Threading.ApartmentState.STA);
            ui.IsBackground = true;
            ui.Start();
            DateTime limit = DateTime.UtcNow.AddSeconds(30);
            while (!ready && DateTime.UtcNow < limit) { System.Threading.Thread.Sleep(10); }
            IntPtr other = IntPtr.Zero;
            while (other == IntPtr.Zero && DateTime.UtcNow < limit)
            {
                foreach (IntPtr w in DelegatedRoute.WindowApi.ThreadWindows(threadId)) { if (w != mainHandle && DelegatedRoute.WindowApi.IsVisible(w)) { other = w; } }
                if (other == IntPtr.Zero) { System.Threading.Thread.Sleep(20); }
            }
            Check(ready && other != IntPtr.Zero && DelegatedRoute.OtherVisibleWindows(DelegatedRoute.WindowApi, threadId, mainHandle) >= 1 && !DelegatedRoute.CloseAllowed(false, false, false, DelegatedRoute.OtherVisibleWindows(DelegatedRoute.WindowApi, threadId, mainHandle)),
                  what + ": the real EnumThreadWindows seam finds another visible top-level window, so the window may not close");
            if (other != IntPtr.Zero) { PostMessage(other, WmClose, IntPtr.Zero, IntPtr.Zero); }
            bool gone = false;
            for (int i = 0; i < 1500 && !gone; i++)
            {
                gone = DelegatedRoute.OtherVisibleWindows(DelegatedRoute.WindowApi, threadId, mainHandle) == 0;
                if (!gone) { System.Threading.Thread.Sleep(20); }
            }
            Check(gone && DelegatedRoute.CloseAllowed(false, false, false, 0), what + ": after the posted WM_CLOSE no other window is open, and the window may close");
            stop = true;
            Check(ui.Join(30000), what + ": the thread ends within the fixed 30 s timeout");
        }

        static void RouteEnvironment(string root)
        {
            Dictionary<string, string> a = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase) { { "Path", "x" }, { "TEMP", "y" }, { "=C:", "C:\\" } };
            Dictionary<string, string> b = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase) { { "PATH", "x" }, { "Temp", "y" }, { "=D:", "D:\\" } };
            Check(DelegatedRoute.EnvironmentDifferences(a, b).Count == 0, "two environments that differ only in the case of a name and in the names that start with = are equal");
            b["TEMP"] = "other"; b["EXTRA"] = "secret"; a["MISSING"] = "also secret";
            List<string> different = DelegatedRoute.EnvironmentDifferences(a, b);
            Check(different.Count == 3 && different.Contains("EXTRA") && different.Contains("MISSING") && different.Contains("TEMP") && !string.Join(",", different).Contains("secret") && !string.Join(",", different).Contains("other"), "a changed value, an extra and a missing variable are listed by name, never by value");
            Check(DelegatedRoute.EnvironmentSha256(a) == DelegatedRoute.EnvironmentSha256(new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase) { { "PATH", "x" }, { "TEMP", "y" }, { "MISSING", "also secret" } }) && DelegatedRoute.EnvironmentSha256(a) != DelegatedRoute.EnvironmentSha256(b),
                  "the environment hash ignores = names and the case of a name, and covers the values");
            Dictionary<string, string> built = DelegatedRoute.ExpectedEnvironment();
            Check(built != null && built.Count > 3, "the user's environment block can be built from the process token");
            Check(DelegatedRoute.CurrentEnvironment().ContainsKey("PATH") || DelegatedRoute.CurrentEnvironment().ContainsKey("Path"), "the current environment can be read");
        }

        static void RouteReaders(string root)
        {
            // DispatchedRuns: the controller reads the start records that carry the request_id
            RouteEnv e = new RouteEnv(root, "readers");
            Func<int, string, string, string> startRun = delegate(int n, string requestId, string child)
            {
                string rid = e.Run(n);
                DelegatedRoute.WriteStart(e.Data, new AutopilotRun.Session { RunId = rid, ObservedLaunch = true, StartedBy = requestId == null ? AutopilotRun.ClickStart : AutopilotRun.RouteStart, RequestId = requestId });
                if (child == "false") { DelegatedRoute.TryWriteNotStarted(DelegatedRoute.RunChildPath(e.Data, rid), null); }
                else if (child != null) { File.WriteAllText(DelegatedRoute.RunChildPath(e.Data, rid), child); }
                return rid;
            };
            string one = startRun(1, "request-read-001", RtChildJson(1, 1)), noChild = startRun(2, "request-read-001", null), refused = startRun(3, "request-read-001", "false"), other = startRun(4, "request-read-002", RtChildJson(1, 1)), click = startRun(5, null, RtChildJson(1, 1));
            Func<string, bool> nobody = delegate(string rid) { return false; };
            Func<string, bool> somebody = delegate(string rid) { return true; };
            List<string> got = DelegatedRoute.DispatchedRuns(e.Data, "request-read-001", "REFUSED:OWNER_STOP", nobody);
            Check(got.Contains(one) && got.Contains(noChild) && !got.Contains(refused) && !got.Contains(other) && !got.Contains(click), "a refusal result plus a start record with the request_id is reported as dispatched, except a record whose child reads started false with no folder, summary or lock (r13, r15)");
            got = DelegatedRoute.DispatchedRuns(e.Data, "request-read-001", null, somebody);
            Check(got.Contains(one) && got.Contains(noChild) && got.Contains(refused), "a claim without a result plus such a start record is dispatched; a missing child record counts as dispatched; and with no result the exception needs the census to show no process (r15)");
            got = DelegatedRoute.DispatchedRuns(e.Data, "request-read-001", null, nobody);
            Check(!got.Contains(refused) && got.Contains(one), "with no result and a census that shows no process naming the run id, a started false record with no folder is not dispatched");
            foreach (string result in new[] { "DISPATCHED", "DISPATCHED_UNRECORDED" })
            {
                got = DelegatedRoute.DispatchedRuns(e.Data, "request-read-001", result, nobody);
                Check(got.Contains(refused) && got.Contains(one), "under " + result + " a started false record is still dispatched, even with no folder, summary or lock (r15)");
            }
            Directory.CreateDirectory(Path.Combine(DelegatedRoute.AutopilotFolder(e.Data), refused));
            Check(DelegatedRoute.DispatchedRuns(e.Data, "request-read-001", "REFUSED:OWNER_STOP", nobody).Contains(refused), "with a run folder it is reported as dispatched (r14)");
            Directory.Delete(Path.Combine(DelegatedRoute.AutopilotFolder(e.Data), refused));
            File.WriteAllText(DelegatedRoute.SummaryPathOf(e.Data, refused), "{}");
            Check(DelegatedRoute.DispatchedRuns(e.Data, "request-read-001", "REFUSED:OWNER_STOP", nobody).Contains(refused), "and with a summary");
            File.Delete(DelegatedRoute.SummaryPathOf(e.Data, refused));
            Directory.CreateDirectory(Path.Combine(DelegatedRoute.AutopilotFolder(e.Data), refused));
            File.WriteAllText(DelegatedRoute.LockPathOf(e.Data, refused), "{}");
            Check(DelegatedRoute.DispatchedRuns(e.Data, "request-read-001", "REFUSED:OWNER_STOP", nobody).Contains(refused), "and with a lock (which lies inside the run folder)");

            // UnwrittenStops: a stop press with no entry, no later clear and no later route clear_stop outcome
            RouteEnv w = new RouteEnv(root, "readers-stops");
            DelegatedRoute.RecordPress(w.Data, "stop");
            string[] names; string problem;
            DelegatedRoute.TryListPresses(w.Data, out names, out problem);
            Check(DelegatedRoute.UnwrittenStops(w.Data, new string[0]).Count == 1 && DelegatedRoute.UnwrittenStops(w.Data, new[] { names[0] }).Count == 0, "a stop press with no entry is reported as stop_unwritten; one in the baseline (the anchor's press list) is not");
            AutopilotRun.RequestStop(w.Data);
            Check(DelegatedRoute.UnwrittenStops(w.Data, new string[0]).Count == 0, "with the entry present nothing is reported");
            File.Delete(AutopilotRun.StopPath(w.Data));
            System.Threading.Thread.Sleep(30);
            DelegatedRoute.RecordPress(w.Data, "clear");
            Check(DelegatedRoute.UnwrittenStops(w.Data, new string[0]).Count == 0, "a later clear record answers it");
            DelegatedRoute.RecordPress(w.Data, "stop");
            System.Threading.Thread.Sleep(30);
            Check(DelegatedRoute.UnwrittenStops(w.Data, new string[0]).Count == 1, "a stop press after that clear is reported again, including a press made after a result that the controller had already read, once a later request's result exists (r16)");
            DelegatedRoute.Audit audit = new DelegatedRoute.Audit(w.Data, "request-read-009", RtHash('a'));
            System.Threading.Thread.Sleep(30);
            audit.Write(1, "outcome", "clear_stop", null, null, null, null, null, "OK");
            Check(DelegatedRoute.UnwrittenStops(w.Data, new string[0]).Count == 0, "a later route clear_stop outcome record answers it too");
            RouteEnv bad = new RouteEnv(root, "readers-bad");
            Directory.CreateDirectory(DelegatedRoute.PressesFolder(bad.Data));
            File.WriteAllText(Path.Combine(DelegatedRoute.PressesFolder(bad.Data), "stray.txt"), "x");
            Check(Throws(() => DelegatedRoute.UnwrittenStops(bad.Data, new string[0])), "an unreadable press folder is an error, not an empty answer");
        }

    }
}
