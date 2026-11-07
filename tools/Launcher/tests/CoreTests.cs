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
            // Review S0-1 D10: the shipped source holds only the SHA256 of the owner's decision-11 words. The tests use words of their own and inject their digest.
            RtShippedDigest = DelegatedRoute.Decision11QuoteSha256;
            DelegatedRoute.Decision11QuoteSha256 = DelegatedRoute.Sha(RtDecision11Words);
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
                if (wanted("ROUTESTOP")) { RtGroup("ROUTESTOP", delegate { RouteStop(root); }); RtGroup("ROUTESTOP actions", delegate { RouteStopActions(root); }); RtGroup("ROUTESTOP gaps", delegate { RouteStopGaps(root); }); RtGroup("ROUTESTOP repair", delegate { RouteRepairStop(root); }); RtGroup("ROUTESTOP ownership", delegate { RouteStopOwnership(root); }); }
                if (wanted("S6BBOUND")) { RtGroup("S6BBOUND", delegate { AutopilotSeriesLedgerChecks(root); }); }
                if (wanted("S0CARRY")) { RtGroup("S0CARRY", delegate { S0BudgetCarry(root); }); }
                if (wanted("S0TRANSFER")) { RtGroup("S0TRANSFER", delegate { S0Transfer(root); }); }
                if (wanted("S0LAUNCH")) { RtGroup("S0LAUNCH start", delegate { S0LaunchStart(root); }); RtGroup("S0LAUNCH restore", delegate { S0LaunchRestore(root); }); }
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
                if (wanted("STAGEPENDING")) { StagePendingProof(root, args[0]); }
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
                ",\"run_reusable\":false,\"details\":" + (code == "CAP_REACHED" ? "{\"bound\":\"attempts\",\"limit\":10}" : (terminal == "NOT_QUALIFIED" || terminal == "UNKNOWN") ? "{\"qualification_sha256\":\"" + new string('a', 64) + "\"}" : "null") +
                ",\"formal_saves\":{\"status\":\"PASS\"},\"formal_baseline_source\":\"checkout\"}";
        }

        static Dictionary<string, object> ParseSummary(string text, int exit)
        { return AutopilotRun.ParseSummary(Encoding.UTF8.GetBytes(text), exit); }

        // Distinct values per component, so a swapped or reordered mapping can never pass unseen.
        static bool Is(AutopilotRun.Spend spend, long requests, long bytes, long nexus, long disk)
        { return spend != null && spend.NetworkRequests == requests && spend.NetworkBytes == bytes && spend.NexusRequests == nexus && spend.DiskBytes == disk; }

        static string SpendArgv(long requests, long bytes, long nexus, long disk, long download = 0, long attempts = 0, long exclusions = 0, long seconds = 0)
        {
            return " --series-spent-network-requests " + requests + " --series-spent-network-bytes " + bytes +
                " --series-spent-nexus-requests " + nexus + " --series-spent-disk-bytes " + disk +
                " --series-spent-download-bytes " + download + " --series-spent-attempts " + attempts + " --series-spent-exclusions " + exclusions + " --series-spent-stage-seconds " + seconds;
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
            string zeros = SpendArgv(0, 0, 0, 0);
            Check(AutopilotRun.Arguments(first) == legacy + zeros, "S6b first argv exact zero spend");
            first.Finished = true; first.ExitCode = 4; first.Outcome = ParseSummary(final, 4);
            object ticket = new object();
            AutopilotSeries series = new AutopilotSeries(ticket, first);
            Check(series.Account(first, first.StartedUtc.AddSeconds(1)), "S6b finalized counters accepted");
            Check(!series.Account(first, first.StartedUtc.AddSeconds(1)), "S6b cannot account a member twice");
            Check(Is(series.Total, 1, 20, 300, 4000), "S6b first member's counters are the total");
            // Review S0-1 D7: a series member that ends at DEFER ends there. The series type only accounts spending; it has no Next, no wait and no timer, and nothing here starts a run.
            Check(series.Runs == 1 && series.First.RunId == first.RunId && series.RunId == first.RunId, "S6b D7 series holds exactly its first member");
            AutopilotSeries failed = new AutopilotSeries(ticket, first);
            Check(failed.Account(first, first.StartedUtc.AddSeconds(1)) && failed.Runs == 1, "S6b other window series has its own user budget");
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
                valid.Replace("\"code\":\"TRIAL_INSTALLED_AUDITED\"", "\"code\":\"UNLISTED_CODE\""),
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
                // review S0-1 D7: a deferred run ends there; its wording never promises that anything starts by itself, only that Start begins a fresh run that takes the shared budget over
                AutopilotRun.Session waiting = new AutopilotRun.Session { Finished = true, ExitCode = 4, SeriesSpent = AutopilotRun.Spend.Zero,
                    Outcome = ParseSummary(SeriesSummaryJson("REFUSED", "DEFER", 4, "TOOLS_RUNNING").Replace("\"run_reusable\":false", "\"run_reusable\":true"), 4) };
                string waitText = AutopilotRun.ResultText(waiting);
                Check(waitText.Contains(Lang.T("ap.result.DEFER.series")) && !waitText.Contains(Lang.T("ap.result.DEFER")), "D7 a deferred run that carries a budget says that Start begins a fresh run which takes it over");
                waiting.SeriesSpent = null;
                Check(AutopilotRun.ResultText(waiting).Contains(Lang.T("ap.result.DEFER")) && !AutopilotRun.ResultText(waiting).Contains(Lang.T("ap.result.DEFER.series")), "D7 a deferred run without a carried budget keeps the start-a-new-run wording");
                foreach (string key in new[] { "ap.result.DEFER.series", "ap.source.series", "ap.series.ended", "ap.series.run", "ap.series.rules", "ap.series.cancel.note", "ap.continuation.invalid" })
                {
                    Check(!Lang.T(key).StartsWith("ap."), "D7 series wording exists in " + (english ? "English " : "Chinese ") + key);
                    foreach (string promise in new[] { "starts the next run itself", "series starts", "quiet", "30 seconds", "安靜", "兩分鐘" })
                    { Check(!Lang.T(key).Contains(promise), "D7 no wording promises an automatic start or a quiet wait: " + key + " / " + promise); }
                }
                Check(!Lang.T("ap.source.series").StartsWith("ap.") && Lang.T("ap.source.series") != Lang.T("ap.source") && !Lang.T("ap.source.series").Contains("still start"), "D7 series source wording");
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
                                 "MODOPS_DECIDER_PYTHON", "MODOPS_DECIDER_VISION", "MODOPS_LOCAL_SETTINGS", "MODOPS_RULES", "MODOPS_EVIDENCE", "MODOPS_AUTOPILOT_MO2_ROOT", "MODOPS_PROVIDER_STOP_DIR" };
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
                Json.StrictNumber left1 = entry.Value as Json.StrictNumber, right1 = other as Json.StrictNumber;
                if (left1 != null || right1 != null)
                {
                    string a = left1 != null ? left1.Text : Convert.ToString(entry.Value, CultureInfo.InvariantCulture), b = right1 != null ? right1.Text : Convert.ToString(other, CultureInfo.InvariantCulture);
                    if (a != b) { return false; }
                    continue;
                }
                if (child != null ? !SameConsentObject(child, other as Dictionary<string, object>) : !object.Equals(entry.Value, other)) { return false; }
            }
            return true;
        }

        static void Autonomy(string root)
        {
            // PLAN-R2 P2-4 shared literal: Python's load_consent reads these exact bytes in test_modops_autonomy.py.
            // Review S0-1 D4: every row carries the amendment section digest and the consent revision it was given under.
            const string section = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";
            const string literal = "{\"schema\":\"modops.autonomy-consent.v1\",\"consents\":{\"network_capture\":{\"granted\":true,\"statement_sha256\":\"c27823f1fbc0b60165935cf125b38a610da4fe928c7611f6f70bf69edbad420e\",\"at\":\"2026-10-07T00:00:00Z\",\"amendment_sha256\":\"" + section + "\",\"revision\":3}}}";
            const string network = "I allow Skyrim-ModOps to fetch public author pages and API facts (GitHub, Nexus) for candidate discovery and rights checks within the configured request and byte caps, without asking me at each fetch. It never signs in, solves challenges or buys anything.";
            const string hash = "c27823f1fbc0b60165935cf125b38a610da4fe928c7611f6f70bf69edbad420e";
            DateTime time = new DateTime(2026, 10, 7, 0, 0, 0, DateTimeKind.Utc);
            Dictionary<string, string> statements = new Dictionary<string, string> { { "network_capture", network } };
            HashSet<string> granted = new HashSet<string> { "network_capture" };
            Dictionary<string, object> expected = Json.ParseStrictObject(Encoding.UTF8.GetBytes(literal), 4096, 8, 100);
            Dictionary<string, object> boundRows = new Dictionary<string, object>();
            foreach (string name in AutonomyConsent.Names) { boundRows[name] = new Dictionary<string, object> { { "text", network }, { "sha256", hash } }; }
            Dictionary<string, object> boundStatus = new Dictionary<string, object> { { "consent_statements", boundRows }, { "amendment_bound", true }, { "amendment_section_sha256", section },
                { "consent_revision", Json.ParseStrictObject(Encoding.UTF8.GetBytes("{\"n\":3}"), 64, 4, 10)["n"] } };
            AutonomyConsent.Statements(boundStatus);
            Check(AutonomyConsent.BoundAmendment == section && AutonomyConsent.BoundRevision == 3, "D4 the statements the user saw bind the amendment section digest and the consent revision");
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
            // D4: a status without a bound amendment or a revision binds nothing; Python reads such a row as not granted (CONSENT_AMENDMENT_CHANGED / CONSENT_REVISION_CHANGED)
            Dictionary<string, object> unboundStatus = new Dictionary<string, object> { { "consent_statements", boundRows }, { "amendment_bound", false }, { "amendment_section_sha256", section } };
            AutonomyConsent.Statements(unboundStatus);
            Dictionary<string, object> unboundRow = AutonomyConsent.Object(AutonomyConsent.Object(AutonomyConsent.Build(statements, granted, time), "consents"), "network_capture");
            Check(AutonomyConsent.BoundAmendment == null && AutonomyConsent.BoundRevision == 0 && unboundRow["amendment_sha256"] == null && unboundRow["revision"] == null, "D4 an unbound status writes null bindings, never the stale ones of an earlier status");
            Dictionary<string, object> badSection = new Dictionary<string, object> { { "consent_statements", boundRows }, { "amendment_bound", true }, { "amendment_section_sha256", "short" } };
            AutonomyConsent.Statements(badSection);
            Check(AutonomyConsent.BoundAmendment == null, "D4 a section digest that is not a SHA256 binds nothing");
            AutonomyConsent.Statements(boundStatus);
            Check(AutonomyConsent.Object(AutonomyConsent.Object(AutonomyConsent.Build(statements, granted, time), "consents"), "network_capture")["amendment_sha256"] as string == section, "D4 a fresh status binds again");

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
                foreach (string pin in new[] { "1f0dae46af7c922c8eaa1b32335ab5e2b0b3f525b5b67b81e85a5cc22ada9c63", "9741e5f725f29fd05014c07c4bbdd3addc4d33459674041ff9432f9782d8bd48", "0ba0b8a94429f53b5d9fd403e7aabcf25eb05888c1fbf6ca2b931dbcfb0a5b0e" })
                { Check(AutonomyConsent.Translation(pin) != Lang.T("autonomy.translation.missing"), "autonomy current statement has a translation: " + pin); }
                // AMEND-3: pre-rebind legacy statement digests are stale and cannot render zh-TW.
                foreach (string stalePin in new[] { "8cf9391e64c5ba7baa0a31da5b3e87a6410edf1a08995011fa6903d58595bb6d", "e7d47d5a350c7c47b6ee776297ec5c1e91b61164ae0287cae99430eb4ba534d3", "ccd0beaae27cee15f0299ff670b349b9c359ad1ea9fb1c74e1e30801d1b76210" })
                { Check(AutonomyConsent.Translation(stalePin) == Lang.T("autonomy.translation.missing"), "AMEND-3 stale statement hash cannot render zh-TW: " + stalePin); }
                // G4a (r5 3.5, T9b): the personal-use statement has a reviewed zh-TW rendering keyed by its new hash; the earlier hash has none.
                Check(AutonomyConsent.Translation("0ba0b8a94429f53b5d9fd403e7aabcf25eb05888c1fbf6ca2b931dbcfb0a5b0e").Contains("標記的獨立 MO2 實例") && AutonomyConsent.Translation("0ba0b8a94429f53b5d9fd403e7aabcf25eb05888c1fbf6ca2b931dbcfb0a5b0e").Contains("個人非商業使用") && AutonomyConsent.Translation("0ba0b8a94429f53b5d9fd403e7aabcf25eb05888c1fbf6ca2b931dbcfb0a5b0e").Contains("字型庫 SWF") && AutonomyConsent.Translation("0ba0b8a94429f53b5d9fd403e7aabcf25eb05888c1fbf6ca2b931dbcfb0a5b0e").Contains("僅在該設定檔中安裝"), "the personal-use and font-library localization statement explicitly binds carry to the marked instance and profile");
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
            Check(series.Account(done, done.StartedUtc.AddSeconds(1)), "a retryable DEFER run is accounted by its series");
            AutopilotRun.Session next = AutopilotRun.NewSession(e.Data, root, root, DateTime.UtcNow);
            next.StartedBy = AutopilotRun.SeriesStart;   // review S0-1 D7: no code path creates a series start any more; the record vocabulary stays readable
            Check(next.StartedBy == AutopilotRun.SeriesStart && first.StartedBy == AutopilotRun.ClickStart, "the start kinds stay distinct: a session that says SeriesStart is not a click start (the review-11 L0F4 scenario)");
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
            Check(RtStr(record, "schema") == "modops.stop-press.v3" && RtStr(record, "kind") == "stop" && record.Count == 5 && record["pid"] is Json.StrictNumber && record.ContainsKey("run_id") && record["run_id"] == null && !record.ContainsKey("origin"),
                  "it holds the schema, the kind, the time, the pid and the run (none here: no run is active); a press has no origin field, every press is the owner's (review S0-1 D1)");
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

        static DelegatedRoute.ActionSpec RtClearSpec(RouteEnv e, string wordTime, string wordText = "Yes, clear the stop entry.")
        {
            long ticks; string id; string[] names; string problem;
            if (!DelegatedRoute.TryEntryBinding(e.Data, out ticks, out id) || !DelegatedRoute.TryListPresses(e.Data, out names, out problem)) { throw new InvalidOperationException("fixture"); }
            return new DelegatedRoute.ActionSpec { Name = "clear_stop", Word = RtWord(wordText, wordTime), StopTicks = ticks, StopFileId = id, PressesSha = DelegatedRoute.PressesSha256(names) };
        }

        // Review S0-1 D10: words of the tests' own, not the owner's. Main injects their digest into DelegatedRoute; RtShippedDigest is the digest the source ships.
        const string RtDecision11Words = "synthetic standing evidence words, not the owner's";
        static string RtShippedDigest;

        // a clock step: two records made one after the other must not share a tick (the press order is the order of their names)
        static void RtTick() { System.Threading.Thread.Sleep(25); }

        static string RtStamp(DateTime utc) { return utc.ToString("yyyyMMdd'T'HHmmssfffffff'Z'", CultureInfo.InvariantCulture); }

        static string RtIso(DateTime utc) { return utc.ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'", CultureInfo.InvariantCulture); }

        // A Stop press made while a run is active: it names that run (stop-press.v3). Every press is the owner's, whatever it names (review S0-2 E1). Returns the press name; throws
        // when the press is refused.
        static string RtRunStop(RouteEnv e, int run = 90)
        {
            RtTick();
            string press;
            if (!DelegatedRoute.TryRecordPress(e.Data, "stop", e.Run(run), out press)) { throw new InvalidOperationException("fixture"); }
            return press;
        }

        // the standing decision-11 evidence as the word of a clear_stop (it predates the Stop it clears, so the freshness rule does not apply to it)
        static DelegatedRoute.ActionSpec RtStandingSpec(RouteEnv e) { return RtClearSpec(e, RtOldTime, RtDecision11Words); }

        static string RtPressesSha(RouteEnv e)
        {
            string[] names; string problem;
            DelegatedRoute.TryListPresses(e.Data, out names, out problem);
            return DelegatedRoute.PressesSha256(names);
        }

        static void RouteStopActions(string root)
        {
            // clear_stop with matching state: review S0-2 E1, the route never clears a Stop. The Stop is a run-bound press (the nearest thing to a controller Stop), the word is the
            // decision-11 evidence, every binding matches, and the action still refuses, writes nothing and audits nothing.
            RouteEnv e = new RouteEnv(root, "clear-ok");
            AutopilotRun.RequestStop(e.Data);
            RtRunStop(e);
            DelegatedRoute.ActionSpec spec = RtStandingSpec(e);
            DelegatedRoute.Context c = RtContext(e, RtRequest("request-clear-001", spec), null);
            string[] namesBefore; string problem;
            DelegatedRoute.TryListPresses(e.Data, out namesBefore, out problem);
            Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:OWNER_ORIGIN_STOP" && AutopilotRun.PendingStop(e.Data).Pending, "clear_stop with matching state is refused as the owner's Stop: the entry stays");
            string[] namesAfter;
            DelegatedRoute.TryListPresses(e.Data, out namesAfter, out problem);
            Check(string.Join("|", namesAfter) == string.Join("|", namesBefore) && c.BoundPresses.Count == 0 && RtFiles(DelegatedRoute.AuditFolder(e.Data)) == 0,
                  "the refusal writes no press record, binds no presses and writes no audit record");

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
            RtRunStop(stale);
            spec = RtClearSpec(stale, RtMidTime);
            Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:WORD_STALE" && AutopilotRun.PendingStop(stale.Data).Pending, "and a word older than the newest press record (the entry itself being older than the word) does too");
            spec = RtClearSpec(stale, RtWordTime);
            Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:OWNER_ORIGIN_STOP" && AutopilotRun.PendingStop(stale.Data).Pending, "a later ordinary word is fresh but clears nothing: the Stop is the owner's");
            spec = RtStandingSpec(stale);
            Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:OWNER_ORIGIN_STOP" && AutopilotRun.PendingStop(stale.Data).Pending, "and the decision-11 evidence, whatever its age, clears nothing either (review S0-2 E1)");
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

            // the review-11 L1F0 scenario: a Stop pressed while the status read is in flight (the late check flips) is refused as OWNER_STOP before anything else. Review S0-2 E1:
            // clear_stop has no intent, no re-read and no deletion any more, so the later late checks of the earlier design do not exist.
            RouteEnv race = new RouteEnv(root, "clear-race");
            AutopilotRun.RequestStop(race.Data);
            RtRunStop(race);
            spec = RtStandingSpec(race);
            int lateCalls = 0;
            c = RtContext(race, RtRequest("request-race-001", spec), () => { lateCalls++; return "REFUSED:OWNER_STOP"; });
            Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:OWNER_STOP" && lateCalls == 1 && AutopilotRun.PendingStop(race.Data).Pending && RtFiles(DelegatedRoute.AuditFolder(race.Data)) == 0,
                  "the review-11 L1F0 scenario: a Stop pressed while clear_stop's status read is in flight gives OWNER_STOP at the one late check, and the entry stays");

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

        // ---------------------------------------------------------------- AUTO-S0: Stop ownership (OWNER-DECISION-11) and the budgets of a new run

        // every press record of a root as a document (press names carry the clock's resolution, so a test never relies on the order of two presses made back to back)
        static List<Dictionary<string, object>> RtPresses(RouteEnv e)
        {
            string[] names; string problem;
            List<Dictionary<string, object>> list = new List<Dictionary<string, object>>();
            DelegatedRoute.TryListPresses(e.Data, out names, out problem);
            foreach (string name in names) { list.Add(RtJson(Path.Combine(DelegatedRoute.PressesFolder(e.Data), name))); }
            return list;
        }

        // a session as the launcher builds it for a Start: the owner's click Start of a series run (click = true) or an observed run (click = false)
        static AutopilotRun.Session RtGateSession(string data, bool click, int startedSecondsAgo = 0)
        {
            DateTime at = DateTime.UtcNow.AddSeconds(-startedSecondsAgo);
            AutopilotRun.Session g = click ? AutopilotRun.NewSession(data, BudgetInput("target"), BudgetInput("downloads"), at) : AutopilotRun.NewObservedSession(data, BudgetInput("target"), BudgetInput("downloads"), at);
            if (click) { g.SeriesSpent = AutopilotRun.Spend.Zero; }
            return g;
        }

        // the origins since the last Clear as a sorted, comma-separated set; UNTRUSTED when TryStopOrigins refuses
        static string RtOrigins(RouteEnv e)
        {
            string[] names, origins; string problem;
            if (!DelegatedRoute.TryListPresses(e.Data, out names, out problem) || !DelegatedRoute.TryStopOrigins(e.Data, names, out origins)) { return "UNTRUSTED"; }
            Array.Sort(origins, StringComparer.Ordinal);
            return string.Join(",", origins);
        }

        // a v3 press record with a chosen time in its name (and so in the press order) and in its body, for the cases that depend on the order or the age of presses
        static string RtPressAt(RouteEnv e, string stamp, string kind, string runId, string utc = "2026-01-01T00:00:00.000Z")
        {
            string name = stamp + "-" + Guid.NewGuid().ToString("N") + ".json";
            DelegatedRoute.CreateOnly(Path.Combine(DelegatedRoute.PressesFolder(e.Data), name),
                Encoding.UTF8.GetBytes(DelegatedRoute.Canon(new Dictionary<string, object> { { "schema", DelegatedRoute.PressSchema }, { "kind", kind }, { "utc", utc }, { "pid", 1 }, { "run_id", runId } }) + "\n"), false);
            return name;
        }

        // a press-folder entry with the given text as it is (damaged records)
        static string RtRawPress(RouteEnv e, string stamp, string text)
        {
            string name = stamp + "-" + Guid.NewGuid().ToString("N") + ".json";
            DelegatedRoute.CreateOnly(Path.Combine(DelegatedRoute.PressesFolder(e.Data), name), new UTF8Encoding(false).GetBytes(text), false);
            return name;
        }

        // A file placed in the folder where the earlier design kept controller attestations (review S0-2 E1). The production reader no longer looks there, so whatever is placed is
        // inert; the helper writes the text as it is.
        static string RtAttestationFolder(RouteEnv e) { return Path.Combine(DelegatedRoute.DelegationFolder(e.Data), "controller-aborts"); }

        static string RtForgeAttestation(RouteEnv e, string press, string runId, string utc, string stamp = null)
        {
            string name = (stamp ?? RtStamp(DateTime.UtcNow)) + "-" + Guid.NewGuid().ToString("N") + ".json";
            Directory.CreateDirectory(RtAttestationFolder(e));
            File.WriteAllBytes(Path.Combine(RtAttestationFolder(e), name),
                Encoding.UTF8.GetBytes(DelegatedRoute.Canon(new Dictionary<string, object> { { "schema", "modops.controller-abort.v1" }, { "procedure", "A" }, { "decision", DelegatedRoute.Decision11Id },
                    { "quote_sha256", DelegatedRoute.Decision11QuoteSha256 }, { "run_id", runId }, { "press", press }, { "utc", utc } }) + "\n"));
            return name;
        }

        // the files in that folder, by name and content hash, to show that a reader changed nothing
        static string RtAttestationState(RouteEnv e)
        {
            string folder = RtAttestationFolder(e);
            if (File.Exists(folder)) { return "FILE:" + RtSha(File.ReadAllBytes(folder)); }
            if (!Directory.Exists(folder)) { return "ABSENT"; }
            List<string> rows = new List<string>();
            foreach (string entry in Directory.GetFileSystemEntries(folder)) { rows.Add(Path.GetFileName(entry) + "=" + (File.Exists(entry) ? RtSha(File.ReadAllBytes(entry)) : "DIR")); }
            rows.Sort(StringComparer.Ordinal);
            return string.Join("|", rows);
        }

        // the body of a press record: "ok" is the exact v3 shape, the others each break it in one way (review S0-1 D3)
        static string RtPressBody(string variant)
        {
            string utc = "2026-01-01T00:00:00.000Z", run = "run-20261019T120000001Z-00000001";
            switch (variant)
            {
                case "ok": return "{\"kind\":\"stop\",\"pid\":1,\"run_id\":null,\"schema\":\"modops.stop-press.v3\",\"utc\":\"" + utc + "\"}";
                case "ok-run": return "{\"kind\":\"stop\",\"pid\":1,\"run_id\":\"" + run + "\",\"schema\":\"modops.stop-press.v3\",\"utc\":\"" + utc + "\"}";
                case "ok-v2": return "{\"kind\":\"stop\",\"pid\":1,\"schema\":\"modops.stop-press.v2\",\"utc\":\"" + utc + "\"}";
                case "schema-v9-short": return "{\"kind\":\"stop\",\"pid\":1,\"schema\":\"modops.stop-press.v9\",\"utc\":\"" + utc + "\"}";
                case "schema-v9": return "{\"kind\":\"stop\",\"pid\":1,\"run_id\":null,\"schema\":\"modops.stop-press.v9\",\"utc\":\"" + utc + "\"}";
                case "round0-v3": return "{\"declaration\":null,\"kind\":\"stop\",\"origin\":\"owner\",\"pid\":1,\"schema\":\"modops.stop-press.v3\",\"utc\":\"" + utc + "\"}";
                case "v3-extra": return "{\"kind\":\"stop\",\"origin\":\"owner\",\"pid\":1,\"run_id\":null,\"schema\":\"modops.stop-press.v3\",\"utc\":\"" + utc + "\"}";
                case "v3-no-run": return "{\"kind\":\"stop\",\"pid\":1,\"schema\":\"modops.stop-press.v3\",\"utc\":\"" + utc + "\"}";
                case "v2-run": return "{\"kind\":\"stop\",\"pid\":1,\"run_id\":null,\"schema\":\"modops.stop-press.v2\",\"utc\":\"" + utc + "\"}";
                case "kind": return "{\"kind\":\"reset\",\"pid\":1,\"run_id\":null,\"schema\":\"modops.stop-press.v3\",\"utc\":\"" + utc + "\"}";
                case "clear-run": return "{\"kind\":\"clear\",\"pid\":1,\"run_id\":\"" + run + "\",\"schema\":\"modops.stop-press.v3\",\"utc\":\"" + utc + "\"}";
                case "run-format": return "{\"kind\":\"stop\",\"pid\":1,\"run_id\":\"run-1\",\"schema\":\"modops.stop-press.v3\",\"utc\":\"" + utc + "\"}";
                case "pid-negative": return "{\"kind\":\"stop\",\"pid\":-1,\"run_id\":null,\"schema\":\"modops.stop-press.v3\",\"utc\":\"" + utc + "\"}";
                case "pid-text": return "{\"kind\":\"stop\",\"pid\":\"1\",\"run_id\":null,\"schema\":\"modops.stop-press.v3\",\"utc\":\"" + utc + "\"}";
                case "utc": return "{\"kind\":\"stop\",\"pid\":1,\"run_id\":null,\"schema\":\"modops.stop-press.v3\",\"utc\":\"yesterday\"}";
                case "array": return "[]";
                case "empty": return "";
                default: throw new ArgumentException(variant);
            }
        }

        static void RouteStopOwnership(string root)
        {
            // review S0-1 D10: the shipped source holds only the digest of the owner's decision-11 words; the tests use words of their own and inject their digest (Main)
            Check(RtShippedDigest == "b465990a412407ef69ddd160248bd100e25e21c948c1b377dfe398129f751494" && DelegatedRoute.Decision11QuoteSha256 == RtSha(Encoding.UTF8.GetBytes(RtDecision11Words)) &&
                  DelegatedRoute.Decision11Id == "OWNER-DECISION-11" && DelegatedRoute.OriginOwner == "owner" && DelegatedRoute.PressSchema == "modops.stop-press.v3",
                  "the shipped digest, the decision id, the one origin and the press schema are the pinned ones (tests/test_modops_autonomy_s0.py pins the Python copy to these)");

            // test_stop_cannot_clear_owner_origin_request: an ordinary Stop press is always the owner's, in a run or not, and no word clears it, the decision-11 evidence included
            RouteEnv owner = new RouteEnv(root, "own-owner");
            AutopilotRun.RequestStop(owner.Data);
            string ownerPress;
            Check(DelegatedRoute.TryRecordPress(owner.Data, "stop", owner.Run(1), out ownerPress), "a Stop press made while a run is active records that run");
            Dictionary<string, object> press = RtPresses(owner)[0];
            Check(press.Count == 5 && RtStr(press, "schema") == "modops.stop-press.v3" && RtStr(press, "run_id") == owner.Run(1) && !press.ContainsKey("origin") && !press.ContainsKey("declaration") && RtOrigins(owner) == "owner",
                  "the v3 record holds schema, kind, utc, pid and run_id and no origin: an ordinary press is the owner's, even in a run");
            int n = 0;
            foreach (DelegatedRoute.ActionSpec spec in new[] { RtStandingSpec(owner), RtClearSpec(owner, RtWordTime, RtDecision11Words), RtClearSpec(owner, RtWordTime), RtClearSpec(owner, RtWordTime, "the owner's own word") })
            {
                DelegatedRoute.Context c = RtContext(owner, RtRequest("request-own-0" + (++n), spec), null);
                Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:OWNER_ORIGIN_STOP" && AutopilotRun.PendingStop(owner.Data).Pending && RtFiles(DelegatedRoute.AuditFolder(owner.Data)) == 0 && c.BoundPresses.Count == 0,
                      "an owner-origin Stop is not cleared by the route, with the decision-11 evidence or with a fresh word (case " + n + "): the entry stays and nothing is audited");
            }
            RouteEnv noPress = new RouteEnv(root, "own-no-press");
            AutopilotRun.RequestStop(noPress.Data);
            DelegatedRoute.ActionSpec noPressSpec = RtStandingSpec(noPress);
            string[] noPressNames; string noPressProblem; string[] noPressOrigins;
            Check(DelegatedRoute.TryListPresses(noPress.Data, out noPressNames, out noPressProblem) && noPressNames.Length == 0 && DelegatedRoute.TryStopOrigins(noPress.Data, noPressNames, out noPressOrigins) && noPressOrigins.Length == 0 &&
                  DelegatedRoute.ClearStopAction(RtContext(noPress, RtRequest("request-own-np01", noPressSpec), null), noPressSpec) == "REFUSED:OWNER_ORIGIN_STOP" && AutopilotRun.PendingStop(noPress.Data).Pending,
                  "a Stop with no press record at all is refused as the owner's too");
            RouteEnv idle = new RouteEnv(root, "own-idle");
            string idlePress;
            Check(DelegatedRoute.TryRecordPress(idle.Data, "stop", null, out idlePress) && RtPresses(idle)[0].ContainsKey("run_id") && RtPresses(idle)[0]["run_id"] == null && RtOrigins(idle) == "owner",
                  "a Stop press made with no run active records no run and is the owner's");
            string unused;
            Check(!DelegatedRoute.TryRecordPress(idle.Data, "clear", idle.Run(1), out unused) && !DelegatedRoute.TryRecordPress(idle.Data, "stop", "run-1", out unused) && !DelegatedRoute.TryRecordPress(idle.Data, "other", null, out unused) && unused == null,
                  "a run id belongs to a Stop press only and must be a launcher run id; an unknown kind is refused");

            // review S0-2 E1: no file can claim controller origin. An attestation of any shape, in the folder where the earlier design kept them, leaves the press the owner's and the clear
            // refused. The cases include the exact shape of the earlier design (a press of a run that has ended, inside the old window), which was the unbound attestation of the finding.
            foreach (string shape in new[] { "exact", "other-run", "late", "two-attested-in-one-run", "double", "clear-press", "missing-press", "stray", "garbage", "empty", "huge", "folder", "folder-is-file", "extra-key" })
            {
                RouteEnv d = new RouteEnv(root, "own-forged-" + shape);
                AutopilotRun.RequestStop(d.Data);
                string first = RtRunStop(d, 1), second = null;
                if (shape == "two-attested-in-one-run") { second = RtRunStop(d, 1); }
                string folder = RtAttestationFolder(d);
                string utcNow = RtIso(DateTime.UtcNow);
                if (shape == "exact") { RtForgeAttestation(d, first, d.Run(1), utcNow); }
                else if (shape == "other-run") { RtForgeAttestation(d, first, d.Run(2), utcNow); }
                else if (shape == "late") { RtForgeAttestation(d, first, d.Run(1), RtIso(DateTime.UtcNow.AddSeconds(150))); }
                else if (shape == "two-attested-in-one-run") { RtForgeAttestation(d, first, d.Run(1), utcNow); RtForgeAttestation(d, second, d.Run(1), utcNow); }
                else if (shape == "double") { RtForgeAttestation(d, first, d.Run(1), utcNow); RtForgeAttestation(d, first, d.Run(1), utcNow); }
                else if (shape == "clear-press") { RtTick(); string clearName; DelegatedRoute.TryRecordPress(d.Data, "clear", null, out clearName); RtTick(); RtRunStop(d, 1); RtForgeAttestation(d, clearName, d.Run(1), utcNow); }
                else if (shape == "missing-press") { RtForgeAttestation(d, RtStamp(DateTime.UtcNow.AddMinutes(1)) + "-" + new string('a', 32) + ".json", d.Run(1), utcNow); }
                else if (shape == "extra-key") { string attName = RtForgeAttestation(d, first, d.Run(1), utcNow); string attPath = Path.Combine(folder, attName); File.WriteAllText(attPath, "{\"extra\":1," + File.ReadAllText(attPath).TrimStart().Substring(1)); }
                else if (shape == "stray") { Directory.CreateDirectory(folder); File.WriteAllText(Path.Combine(folder, "stray.txt"), "x"); }
                else if (shape == "garbage") { Directory.CreateDirectory(folder); File.WriteAllBytes(Path.Combine(folder, RtStamp(DateTime.UtcNow) + "-" + new string('c', 32) + ".json"), new byte[] { 0, 1, 2, 255, 254 }); }
                else if (shape == "empty") { Directory.CreateDirectory(folder); File.WriteAllBytes(Path.Combine(folder, RtStamp(DateTime.UtcNow) + "-" + new string('d', 32) + ".json"), new byte[0]); }
                else if (shape == "huge") { Directory.CreateDirectory(folder); File.WriteAllText(Path.Combine(folder, RtStamp(DateTime.UtcNow) + "-" + new string('e', 32) + ".json"), new string('x', 20000)); }
                else if (shape == "folder") { Directory.CreateDirectory(Path.Combine(folder, RtStamp(DateTime.UtcNow) + "-" + new string('f', 32) + ".json")); }
                else { Directory.CreateDirectory(DelegatedRoute.DelegationFolder(d.Data)); File.WriteAllText(folder, "a file where the folder should be"); }
                string stateBefore = RtAttestationState(d), expected = shape == "two-attested-in-one-run" ? "owner,owner" : "owner";
                string[] dnames; string dproblem;
                DelegatedRoute.TryListPresses(d.Data, out dnames, out dproblem);
                DelegatedRoute.ActionSpec forgedSpec = RtStandingSpec(d);
                DelegatedRoute.Context fc = RtContext(d, RtRequest("request-own-fg" + shape.Length, forgedSpec), null);
                Check(RtOrigins(d) == expected && DelegatedRoute.ClearStopAction(fc, forgedSpec) == "REFUSED:OWNER_ORIGIN_STOP" && AutopilotRun.PendingStop(d.Data).Pending &&
                      RtFiles(DelegatedRoute.AuditFolder(d.Data)) == 0 && fc.BoundPresses.Count == 0 && RtAttestationState(d) == stateBefore,
                      "E1: an attestation file (" + shape + ") leaves the press the owner's and the clear refused; the reader changes nothing");
            }
            // and the earlier design's writer is gone: no production call can make one
            Check(typeof(DelegatedRoute).GetMethod("WriteAbortAttestation") == null && typeof(DelegatedRoute).GetMethod("ReadAttestation") == null && typeof(DelegatedRoute).GetMethod("TryReadAttestations") == null &&
                  typeof(DelegatedRoute).GetMethod("ControllerAbortsFolder") == null && typeof(DelegatedRoute).GetField("OriginControllerAbort") == null && typeof(DelegatedRoute).GetField("AbortSchema") == null,
                  "E1: the attestation writer, its readers, its folder and its origin constant do not exist");

            // a Stop record of the earlier schema has no run and reads as the owner's
            RouteEnv v2 = new RouteEnv(root, "own-v2");
            AutopilotRun.RequestStop(v2.Data);
            string v2Press = RtRawPress(v2, "20260101T0000000000000Z", RtPressBody("ok-v2"));
            DelegatedRoute.ActionSpec v2Spec = RtStandingSpec(v2);
            Check(RtOrigins(v2) == "owner" && DelegatedRoute.ClearStopAction(RtContext(v2, RtRequest("request-own-v201", v2Spec), null), v2Spec) == "REFUSED:OWNER_ORIGIN_STOP", "a press record of the stop-press.v2 schema reads as the owner's");
            // origins count only since the last Clear: the owner clears their own Stop, and a later Stop is the owner's again and is still not cleared by the route
            RouteEnv cleared = new RouteEnv(root, "own-cleared");
            AutopilotRun.RequestStop(cleared.Data);
            DelegatedRoute.RecordPress(cleared.Data, "stop", cleared.Run(3));
            RtTick();
            Check(DelegatedRoute.RecordPress(cleared.Data, "clear") && RtOrigins(cleared) == "" && RtPresses(cleared).FindAll(d => RtStr(d, "kind") == "clear" && d["run_id"] == null).Count == 1,
                  "a Clear press records no run and empties the origins since the last Clear");
            RtRunStop(cleared);
            DelegatedRoute.ActionSpec laterSpec = RtStandingSpec(cleared);
            Check(RtOrigins(cleared) == "owner" && DelegatedRoute.ClearStopAction(RtContext(cleared, RtRequest("request-own-clr1", laterSpec), null), laterSpec) == "REFUSED:OWNER_ORIGIN_STOP" && AutopilotRun.PendingStop(cleared.Data).Pending,
                  "after the owner's Clear a later Stop is the owner's and the route does not clear it");

            // the standing word is no one-shot word and belongs to clear_stop alone (it still parses; it clears nothing)
            RouteEnv words = new RouteEnv(root, "own-words");
            DelegatedRoute.ActionSpec standingSpec = new DelegatedRoute.ActionSpec { Name = "clear_stop", Word = RtWord(RtDecision11Words, RtOldTime), StopTicks = 1, StopFileId = "00000001-0000000000000001", PressesSha = RtHash('a') };
            DelegatedRoute.ActionSpec oneShot = new DelegatedRoute.ActionSpec { Name = "resume", Word = RtWord("resume the route", RtWordTime), PressesSha = RtHash('a') };
            DelegatedRoute.Request standingRequest = RtRequest("request-own-wd01", standingSpec), oneShotRequest = RtRequest("request-own-wd02", oneShot);
            Check(DelegatedRoute.ClaimWords(words.Data, standingRequest) == null && DelegatedRoute.ClaimWords(words.Data, standingRequest) == null && RtFiles(DelegatedRoute.WordsFolder(words.Data)) == 0,
                  "the decision-11 word leaves no used-word record, so it can be used again (it clears nothing)");
            Check(DelegatedRoute.ClaimWords(words.Data, oneShotRequest) == null && RtFiles(DelegatedRoute.WordsFolder(words.Data)) == 1 && DelegatedRoute.ClaimWords(words.Data, oneShotRequest) == "WORD_USED", "an ordinary word is consumed by its first request");
            string clearQuote = "{\"action\":\"clear_stop\",\"owner_word\":" + RtWordJson(RtDecision11Words, RtOldTime) + ",\"stop_entry\":{\"creation_utc_ticks\":638000000000000000,\"file_id\":\"00000001-0000000000000002\"},\"presses_sha256\":\"" + RtHash('a') + "\"}";
            Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-own-ps01", clearQuote)) != null, "a request may carry the decision-11 word in clear_stop");
            foreach (string other in new[] { RtResume(RtDecision11Words, RtOldTime),
                "{\"action\":\"grant_consent\",\"names\":[\"autopilot\"],\"owner_word\":" + RtWordJson(RtDecision11Words, RtOldTime) + ",\"consent\":\"absent\",\"presses_sha256\":\"" + RtHash('a') + "\"}" })
            {
                Check(DelegatedRoute.ParseRequest(RtRequestBytes("request-own-ps02", other)) == null, "the decision-11 word is refused at parse time in any other action (consent writes stay with the owner's fresh word)");
            }

            // review S0-1 D3: the supported record shapes are exact; anything else refuses in every reader (clear, resume, start), whatever else the folder holds
            RouteEnv control = new RouteEnv(root, "own-shape-ok");
            string[] cnames; string cproblem;
            RtRawPress(control, "20990101T0000000000000Z", RtPressBody("ok"));
            RtRawPress(control, "20990102T0000000000000Z", RtPressBody("ok-run"));
            RtRawPress(control, "20990103T0000000000000Z", RtPressBody("ok-v2"));
            Check(DelegatedRoute.TryListPresses(control.Data, out cnames, out cproblem) && cnames.Length == 3 && DelegatedRoute.TryBase(control.Data, control.Recovery) != null &&
                  DelegatedRoute.UnwrittenStops(control.Data, null).Count == 3 && DelegatedRoute.StartGate(control.Data, RtGateSession(control.Data, true)) == null,
                  "D3 control: the three supported shapes (v3 without and with a run, v2) are read, by the start's base, by the check of a Stop that left no entry and by the start gate");
            string[] controlOrigins;
            Check(DelegatedRoute.TryStopOrigins(control.Data, cnames, out controlOrigins) && string.Join(",", controlOrigins) == "owner,owner,owner",
                  "D3 control: the origin reader itself returns the owner for each of the three supported shapes");
            foreach (string variant in new[] { "schema-v9", "schema-v9-short", "round0-v3", "v3-extra", "v3-no-run", "v2-run", "kind", "clear-run", "run-format", "pid-negative", "pid-text", "utc", "array", "empty" })
            {
                RouteEnv r = new RouteEnv(root, "own-shape-" + variant);
                AutopilotRun.RequestStop(r.Data);
                RtRunStop(r);   // a valid run-bound Stop: the damaged record alone must make every reader refuse
                string badName = RtRawPress(r, "20990101T0000000000000Z", RtPressBody(variant));
                string[] names; string problem; DateTime when;
                Check(!DelegatedRoute.TryListPresses(r.Data, out names, out problem) && problem == "STOP_STATE" && DelegatedRoute.PressKind(r.Data, badName, out when) == null && RtOrigins(r) == "UNTRUSTED",
                      "D3 " + variant + ": the record is not a press: no reader lists it, and its origin is untrusted");
                long ticks; string id;
                DelegatedRoute.TryEntryBinding(r.Data, out ticks, out id);
                string[] listed = Array.ConvertAll(Directory.GetFiles(DelegatedRoute.PressesFolder(r.Data)), f => Path.GetFileName(f));
                Array.Sort(listed, StringComparer.Ordinal);
                string[] directOrigins;
                Check(!DelegatedRoute.TryStopOrigins(r.Data, listed, out directOrigins) && directOrigins.Length == 0,
                      "D3 " + variant + ": the origin reader itself refuses the damaged record instead of skipping it, even when it is handed the folder's names directly");
                DelegatedRoute.ActionSpec spec = new DelegatedRoute.ActionSpec { Name = "clear_stop", Word = RtWord(RtDecision11Words, RtOldTime), StopTicks = ticks, StopFileId = id, PressesSha = DelegatedRoute.PressesSha256(listed) };
                Check(DelegatedRoute.ClearStopAction(RtContext(r, RtRequest("request-own-sh01", spec), null), spec) == "REFUSED:STOP_STATE" && AutopilotRun.PendingStop(r.Data).Pending && RtFiles(DelegatedRoute.AuditFolder(r.Data)) == 0,
                      "D3 " + variant + ": clear_stop through ClearStopAction refuses with STOP_STATE and keeps the entry, whatever the evidence");
                RouteEnv q = new RouteEnv(root, "own-shape-resume-" + variant);
                RtRawPress(q, "20990101T0000000000000Z", RtPressBody(variant));
                string[] qlisted = Array.ConvertAll(Directory.GetFiles(DelegatedRoute.PressesFolder(q.Data)), f => Path.GetFileName(f));
                DelegatedRoute.ActionSpec resume = new DelegatedRoute.ActionSpec { Name = "resume", Word = RtWord("resume the route", RtWordTime), PressesSha = DelegatedRoute.PressesSha256(qlisted) };
                Check(DelegatedRoute.ResumeAction(RtContext(q, RtRequest("request-own-sh02", resume), null), resume) == "REFUSED:STOP_STATE" && RtFiles(DelegatedRoute.AuditFolder(q.Data)) == 0,
                      "D3 " + variant + ": resume refuses with STOP_STATE as well");
                Check(DelegatedRoute.TryBase(q.Data, q.Recovery) == null && Throws(() => DelegatedRoute.UnwrittenStops(q.Data, null)),
                      "D3 " + variant + ": the start takes no base in (no anchor) and the check of a Stop that left no entry refuses");
                // review S0-2 E2: the ordinary click Start refuses too, before it prepares, records or dispatches anything (the gate is what StartAutopilot calls first)
                foreach (bool observedRun in new[] { false, true })
                {
                    AutopilotRun.Session gated = RtGateSession(q.Data, !observedRun);
                    string gateCode = DelegatedRoute.StartGate(q.Data, gated);
                    Check(gateCode == "STOP_STATE" && !File.Exists(AutopilotRun.TransferPath(q.Data)) && !File.Exists(AutopilotRun.ContinuationPath(q.Data)) && !Directory.Exists(gated.RunDir) && !File.Exists(gated.SummaryPath) &&
                          RtFiles(DelegatedRoute.StartsFolder(q.Data)) == 0,
                          "E2 " + variant + (observedRun ? " (observed)" : " (click)") + ": the start gate refuses with STOP_STATE and has written no transfer, no start record and no run folder");
                }
            }
        }

        // Review S0-1 D8: every shared budget item (request, byte, disk, time, attempt, exclusion) survives a deferral through the durable continuation binding. The launcher half;
        // the journal half is tests/test_modops_autonomy_s0.py.
        static bool IsAll(AutopilotRun.Spend v, long a, long b, long c, long d, long e, long f, long g, long h)
        { return v != null && Is(v, a, b, c, d) && v.DownloadBytes == e && v.Attempts == f && v.Exclusions == g && v.StageSeconds == h; }


        static string BudgetInput(string value)
        { return string.IsNullOrEmpty(value) || Path.IsPathRooted(value) ? value : Path.Combine(Path.GetTempPath(), "s6b-synthetic-inputs", value); }

        static Dictionary<string, object> QualificationPrior(string run, string trial)
        {
            return new Dictionary<string, object> { { "last_run_id", run }, { "last_trial_id", trial }, { "last_terminal", "NOT_QUALIFIED" },
                { "evidence_sha256", new string('a', 64) }, { "ledger", null }, { "handoff_sha256", null } };
        }

        static void WriteBudgetFixture(string data, string target, string downloads, string run, AutopilotRun.Spend spent)
        {
            AutopilotRun.Session held;
            AutopilotRun.ReadTransfer(data, out held);
            AutopilotRun.Session s = held != null && held.RunId == run ? held : new AutopilotRun.Session {
                RunId = run, SeriesRunId = run, Label = "Synthetic-" + run };
            s.Target = BudgetInput(target); s.Downloads = BudgetInput(downloads);
            Dictionary<string, object> prior = QualificationPrior(run, s.Label);
            if (File.Exists(AutopilotRun.LedgerPath(data, run)))
            {
                byte[] ledger = File.ReadAllBytes(AutopilotRun.LedgerPath(data, run));
                byte[] index = File.ReadAllBytes(AutopilotRun.IndexPath(data, run));
                prior["ledger"] = new Dictionary<string, object> { { "run_id", run }, { "series", Json.Str(Json.ParseStrictObject(ledger, 1 << 20, 16, 8192), "series") },
                    { "sha256", DelegatedRoute.Sha(ledger) }, { "index_sha256", DelegatedRoute.Sha(index) } };
            }
            AutopilotRun.WriteContinuation(data, s, spent, prior);
        }

        static string ReadBudgetFixture(string data, string target, string downloads, out AutopilotRun.Spend spent)
        {
            AutopilotRun.Binding binding;
            string problem = AutopilotRun.ReadContinuation(data, BudgetInput(target), BudgetInput(downloads), out binding);
            spent = binding == null ? null : binding.Spent;
            return problem;
        }

        static Dictionary<string, object> BudgetLedgerFixture(string data, string run)
        {
            string path = AutopilotRun.LedgerPath(data, run);
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            Dictionary<string, object> caps = new AutopilotRun.Spend(10000, 1000000000, 10000, 1000000000, 1000000000, 10000, 10000, 100000).ToObject();
            Dictionary<string, object> ledger = new Dictionary<string, object> {
                { "schema", "modops.acquisition-ledger.v2" }, { "series", new string('b', 64) },
                { "policy_sha256", DelegatedRoute.Sha(DelegatedRoute.Canon(caps)) }, { "caps", caps },
                { "counters", AutopilotRun.Spend.Zero.ToObject() }, { "stop", null }, { "sequence", 0 }, { "carried_from", null }, { "lowered", new object[0] } };
            ledger["sha256"] = DelegatedRoute.Sha(DelegatedRoute.Canon(ledger));
            byte[] raw = DelegatedRoute.Utf8(DelegatedRoute.Canon(ledger) + "\n");
            File.WriteAllBytes(path, raw);
            string sha = DelegatedRoute.Sha(raw);
            Dictionary<string, object> index = new Dictionary<string, object> {
                { "schema", "modops.acquisition-evidence-index.v1" }, { "run_id", run }, { "series", new string('b', 64) },
                { "ledger", new Dictionary<string, object> { { "path", "work/acq-ledger/ledger.json" }, { "sha256", sha } } },
                { "handoffs", new object[0] }, { "quota", new object[0] } };
            byte[] indexRaw = DelegatedRoute.Utf8(DelegatedRoute.Canon(index) + "\n");
            File.WriteAllBytes(AutopilotRun.IndexPath(data, run), indexRaw);
            return new Dictionary<string, object> { { "run_id", run }, { "series", new string('b', 64) }, { "sha256", sha }, { "index_sha256", DelegatedRoute.Sha(indexRaw) } };
        }


        static void S6bHandoffAndQuotaDisplay(string data, AutopilotRun.Session owner,
            Dictionary<string, object> reference, Dictionary<string, object> handoff, string handoffSha)
        {
            AutopilotRun.Binding binding;
            Check(AutopilotRun.ReadContinuation(data, owner.Target, owner.Downloads, out binding) == null, "S6b display reads bound continuation");
            var display = AutopilotRun.ReadAcquisitionEvidence(data, binding);
            Check(display.Handoffs.Count == 1 && display.Handoffs[0].Key == handoffSha &&
                  display.Handoffs[0].Value.Contains("Synthetic Mod") && display.Handoffs[0].Value.Contains("Synthetic.zip") &&
                  display.Handoffs[0].Value.Contains("NOT_OBSERVED") && display.Handoffs[0].Value.Contains("NOT_ESTABLISHED") &&
                  display.Handoffs[0].Value.Contains("install") && display.Handoffs[0].Value.Contains(Json.Str(reference, "index_sha256")),
                  "S6bHandoffAndQuotaDisplay exact identity rights typed integrity and digests");
            var fresh = AutopilotRun.NewOwnerContinuation(data, handoffSha, DateTime.UtcNow);
            var second = AutopilotRun.NewOwnerContinuation(data, handoffSha, DateTime.UtcNow);
            Check(fresh.RunId != owner.RunId && fresh.Label != owner.Label && fresh.RunId != second.RunId && fresh.Label != second.Label &&
                  !fresh.ObservedLaunch && fresh.OwnerHandoffSha256 == handoffSha && !Directory.Exists(fresh.RunDir),
                  "S6b explicit owner action allocates distinct fresh ids without writes or launch");
            Check(AutopilotRun.AdoptBinding(data, fresh, binding) == null &&
                  AutopilotRun.Arguments(fresh).Contains("--owner-handoff-sha256 " + handoffSha) &&
                  !AutopilotRun.Arguments(fresh).Contains("--observed-launch"), "S6b owner argv carries exact selection without launch");
            Check(Throws(() => AutopilotRun.NewOwnerContinuation(data, new string('f', 64), DateTime.UtcNow)),
                  "S6b unlisted owner selection refuses before a fresh run write");
            test_acquisition_index_handoff_and_quota_display_is_digest_bound_and_redacted(data, owner, reference, handoff, binding);
        }

        static void test_acquisition_index_handoff_and_quota_display_is_digest_bound_and_redacted(string data,
            AutopilotRun.Session owner, Dictionary<string, object> reference,
            Dictionary<string, object> handoff, AutopilotRun.Binding binding)
        {
            string ip = AutopilotRun.IndexPath(data, owner.RunId);
            byte[] originalIndex = File.ReadAllBytes(ip);
            string originalSha = Json.Str(reference, "index_sha256");
            var index = Json.ParseStrictObject(originalIndex, 65536, 16, 8192);
            foreach (string unsafePage in new[] { "https://example.org/mod?token=" + "SECRET_SENTINEL", "https://user:SECRET_SENTINEL@example.org/mod", "https://example.org/mod#SECRET_SENTINEL" })
            {
                var changed = new Dictionary<string, object>(handoff); changed["page_url"] = unsafePage;
                byte[] bytes = DelegatedRoute.Utf8(DelegatedRoute.Canon(changed) + "\n");
                string digest = DelegatedRoute.Sha(bytes), relative = "cache/handoffs/external-file-handoff-" + digest + ".json";
                File.WriteAllBytes(Path.Combine(owner.RunDir, relative.Replace('/', Path.DirectorySeparatorChar)), bytes);
                index["handoffs"] = new object[] { new Dictionary<string, object> { { "path", relative }, { "sha256", digest } } };
                byte[] newIndex = DelegatedRoute.Utf8(DelegatedRoute.Canon(index) + "\n"); File.WriteAllBytes(ip, newIndex);
                var prior = new Dictionary<string, object>(binding.Prior);
                var changedRef = new Dictionary<string, object>(reference); changedRef["index_sha256"] = DelegatedRoute.Sha(newIndex);
                prior["ledger"] = changedRef; prior["handoff_sha256"] = digest;
                var bad = new AutopilotRun.Binding { Target = binding.Target, Downloads = binding.Downloads, SeriesRunId = binding.SeriesRunId, Spent = binding.Spent, Prior = prior };
                Check(Throws(() => AutopilotRun.ReadAcquisitionEvidence(data, bad)), "S6b signed credential or fragment URL is never rendered");
            }
            File.WriteAllBytes(ip, originalIndex);
            index = Json.ParseStrictObject(originalIndex, 65536, 16, 8192);
            var quota = new Dictionary<string, object> { { "schema", "modops.acquisition-quota.v1" }, { "run_id", owner.RunId },
                { "series", reference["series"] }, { "item_id", "synthetic" }, { "provider", "api.nexusmods.com" }, { "status", 429 },
                { "body_sha256", new string('a', 64) }, { "body_bytes", 0 }, { "headers", new Dictionary<string, object> { { "Retry-After", "60" } } },
                { "reset_epoch", 1793581200L }, { "recorded_epoch", 1793581140L } };
            byte[] quotaRaw = DelegatedRoute.Utf8(DelegatedRoute.Canon(quota) + "\n");
            string quotaSha = DelegatedRoute.Sha(quotaRaw), quotaRel = "work/acq-ledger/quota/quota-" + quotaSha + ".json";
            string quotaPath = Path.Combine(owner.RunDir, quotaRel.Replace('/', Path.DirectorySeparatorChar));
            Directory.CreateDirectory(Path.GetDirectoryName(quotaPath)); File.WriteAllBytes(quotaPath, quotaRaw);
            index["quota"] = new object[] { new Dictionary<string, object> { { "path", quotaRel }, { "sha256", quotaSha } } };
            byte[] quotaIndex = DelegatedRoute.Utf8(DelegatedRoute.Canon(index) + "\n"); File.WriteAllBytes(ip, quotaIndex);
            AutopilotRun.Object(binding.Prior, "ledger")["index_sha256"] = DelegatedRoute.Sha(quotaIndex);
            var display = AutopilotRun.ReadAcquisitionEvidence(data, binding);
            Check(display.QuotaText.Contains("429") && display.QuotaText.Contains("1793581200") &&
                  display.QuotaText.Contains("Retry-After") && display.QuotaText.Contains(quotaSha), "S6b quota reset and digest render without guessing");
            var unsafeQuota = new Dictionary<string, object>(quota);
            unsafeQuota["headers"] = new Dictionary<string, object> { { "Location", "https://example.org/file?token=" + "SECRET_SENTINEL" } };
            byte[] unsafeRaw = DelegatedRoute.Utf8(DelegatedRoute.Canon(unsafeQuota) + "\n");
            string unsafeSha = DelegatedRoute.Sha(unsafeRaw), unsafeRel = "work/acq-ledger/quota/quota-" + unsafeSha + ".json";
            File.WriteAllBytes(Path.Combine(owner.RunDir, unsafeRel.Replace('/', Path.DirectorySeparatorChar)), unsafeRaw);
            index["quota"] = new object[] { new Dictionary<string, object> { { "path", unsafeRel }, { "sha256", unsafeSha } } };
            byte[] unsafeIndex = DelegatedRoute.Utf8(DelegatedRoute.Canon(index) + "\n"); File.WriteAllBytes(ip, unsafeIndex);
            AutopilotRun.Object(binding.Prior, "ledger")["index_sha256"] = DelegatedRoute.Sha(unsafeIndex);
            Check(Throws(() => AutopilotRun.ReadAcquisitionEvidence(data, binding)),
                  "S6b Location and signed credential sentinel refuse even with valid artifact and index digests");
            File.WriteAllBytes(ip, quotaIndex);
            AutopilotRun.Object(binding.Prior, "ledger")["index_sha256"] = DelegatedRoute.Sha(quotaIndex);
            File.AppendAllText(quotaPath, "SECRET_SENTINEL");
            Check(Throws(() => AutopilotRun.ReadAcquisitionEvidence(data, binding)), "S6b drift refuses before quota rendering");
            File.WriteAllBytes(ip, originalIndex);
            AutopilotRun.Object(binding.Prior, "ledger")["index_sha256"] = originalSha;
        }

        static void AutopilotSeriesLedgerChecks(string root)
        {
            foreach (string terminal in new[] { "DEFER", "NEEDS_OWNER_ACTION", "RATE_LIMITED", "NOT_QUALIFIED", "UNKNOWN" })
            {
                string data = Path.Combine(root, "s6b-bound-" + terminal);
                AutopilotRun.Session first = RtGateSession(data, true, 10);
                string activeLedgerRun = first.RunId;
                Check(DelegatedRoute.StartGate(data, first) == null, "S6b first member dispatch gate " + terminal);
                first.SummaryAbsent = true;
                AutopilotRun.Session restored = LauncherState.AutopilotSession(LauncherState.AutopilotRecord(first, 7, first.StartedUtc), data);
                Check(restored.Label == first.Label && restored.SeriesRunId == first.RunId && restored.SeriesSpent != null,
                    "S6b saved state restores complete transfer identity " + terminal);
                int exit = AutopilotRun.TERMINAL_EXITS[terminal];
                string summary = SeriesSummaryJson("FINAL", terminal, exit, terminal == "DEFER" ? "TOOLS_RUNNING" : terminal);
                File.SetLastWriteTimeUtc(RtSummaryFile(data, first.RunId, summary), first.StartedUtc.AddSeconds(5));
                AutopilotRun.Session ended = RtEnded(first, exit, summary);
                Check(AutopilotRun.CarriesBudget(ended), "S6b carry terminal " + terminal);
                Check(AutopilotRun.CanRetry(ended) == (terminal == "DEFER"), "S6b accounting never broadens retry " + terminal);
                AutopilotRun.Session wrong = ended.Snapshot(); wrong.Label += "-tampered";
                Check(AutopilotRun.SettleTransfer(data, wrong, false, true) == "TRANSFER_MEMBER_MISMATCH" && RtTransferRun(data) == first.RunId,
                    "Q1 live trial mismatch retains transfer " + terminal);
                // Launcher state is gone: only the exact transfer trial can settle this crash window.
                Check(AutopilotRun.SettleTransfer(data, null, false, true) == null, "Q1 restored settlement uses actual exit " + terminal);
                AutopilotRun.Binding bound;
                Check(AutopilotRun.ReadContinuation(data, first.Target, first.Downloads, out bound) == null && bound != null &&
                    Json.Str(bound.Prior, "last_trial_id") == first.Label && Json.Str(bound.Prior, "last_terminal") == terminal &&
                    IsAll(bound.Spent, 1, 20, 300, 4000, 0, 0, 0, 5), "S6b exact terminal and counters survive crash " + terminal);
                byte[] saved = File.ReadAllBytes(AutopilotRun.ContinuationPath(data));
                Check(AutopilotRun.SettleTransfer(data, null, false, true) == null && SameBytes(saved, File.ReadAllBytes(AutopilotRun.ContinuationPath(data))),
                    "S6b repeated settlement is byte-idempotent " + terminal);
                AutopilotRun.Session injected = RtGateSession(data, true);
                injected.Predecessor = new Dictionary<string, object>(bound.Prior);
                injected.Predecessor["evidence_sha256"] = new string('f', 64);
                Check(DelegatedRoute.StartGate(data, injected) == "CONTINUATION_INVALID" && !File.Exists(AutopilotRun.TransferPath(data)),
                    "Q2 Start rejects caller supplied digest before transfer " + terminal);
                AutopilotRun.Session next = RtGateSession(data, true);
                string gate = DelegatedRoute.StartGate(data, next);
                if (terminal == "RATE_LIMITED")
                {
                    Check(gate == "CONTINUATION_INVALID" && !File.Exists(AutopilotRun.TransferPath(data)), "S6b rate limit without reset proof cannot dispatch");
                }
                else
                {
                    Check(gate == null && next.Predecessor != null && next.SeriesRunId == first.RunId && next.Label != first.Label && next.RunId != first.RunId,
                        "S6b explicit Start carries whole predecessor " + terminal);
                    string args = AutopilotRun.Arguments(next);
                    Check(args.Contains("--series-ledger-sha256 ") && args.Contains("--series-ledger-series "), "S6b predecessor CLI binds exact ledger " + terminal);
                    if (terminal == "NOT_QUALIFIED" || terminal == "UNKNOWN")
                    { Check(args.Contains("--prior-qualification-sha256 " + new string('a', 64)), "Q2 S4 receives prior digest only " + terminal); }
                    File.SetLastWriteTimeUtc(RtSummaryFile(data, next.RunId, summary), next.StartedUtc.AddSeconds(5));
                    Check(AutopilotRun.SettleTransfer(data, null, false, true) == null, "Q1 second member crash settlement " + terminal);
                    AutopilotRun.Binding following;
                    Check(AutopilotRun.ReadContinuation(data, next.Target, next.Downloads, out following) == null && following != null &&
                        Json.Str(following.Prior, "last_trial_id") == next.Label && next.Label != first.Label,
                        "Q1 current trial never becomes predecessor trial " + terminal);
                    activeLedgerRun = next.RunId;
                }
                // Drift cannot turn a persisted binding into zero or an unbound Start.
                string ledgerPath = AutopilotRun.LedgerPath(data, activeLedgerRun);
                File.AppendAllText(ledgerPath, " ");
                Check(AutopilotRun.ReadContinuation(data, first.Target, first.Downloads, out bound) == "CONTINUATION_INVALID", "S6b stale ledger blocks restart " + terminal);
                Check(AutopilotRun.ClearContinuation(data), "S6b owner explicit budget clear " + terminal);
            }
            foreach (string terminal in new[] { "NOT_QUALIFIED", "UNKNOWN", "RATE_LIMITED" })
            {
                string data = Path.Combine(root, "s6b-no-ledger-" + terminal);
                AutopilotRun.Session first = RtGateSession(data, true, 10);
                DelegatedRoute.StartGate(data, first);
                Dictionary<string, object> prior = QualificationPrior(first.RunId, first.Label);
                prior["last_terminal"] = terminal;
                if (terminal == "RATE_LIMITED") { prior["evidence_sha256"] = null; }
                if (terminal == "RATE_LIMITED")
                { Check(Throws(() => AutopilotRun.WriteContinuation(data, first, AutopilotRun.Spend.Zero, prior)), "Q2 ledger null refused for RATE_LIMITED"); }
                else
                {
                    AutopilotRun.WriteContinuation(data, first, AutopilotRun.Spend.Zero, prior);
                    AutopilotRun.ClearTransfer(data);
                    AutopilotRun.Session next = RtGateSession(data, true);
                    Check(DelegatedRoute.StartGate(data, next) == null && AutopilotRun.Arguments(next).Contains("--prior-qualification-sha256") &&
                        !AutopilotRun.Arguments(next).Contains("--series-ledger"), "Q2 ledgerless qualification predecessor dispatches only digest bridge " + terminal);
                }
            }

            // A first member can defer before opening its ledger: spend still survives the next Start.
            string noLedgerData = Path.Combine(root, "s6b-defer-before-ledger");
            AutopilotRun.Session noLedgerFirst = RtGateSession(noLedgerData, true, 10);
            Check(DelegatedRoute.StartGate(noLedgerData, noLedgerFirst) == null, "R4 ledgerless DEFER first Start");
            string noLedgerSummary = Path.Combine(noLedgerData, "autopilot", noLedgerFirst.RunId + ".summary.json");
            Directory.CreateDirectory(Path.GetDirectoryName(noLedgerSummary));
            File.WriteAllText(noLedgerSummary, RtDefer(), new UTF8Encoding(false));
            File.SetLastWriteTimeUtc(noLedgerSummary, noLedgerFirst.StartedUtc.AddSeconds(5));
            Check(AutopilotRun.SettleTransfer(noLedgerData, null, false, true) == null &&
                  !File.Exists(AutopilotRun.LedgerPath(noLedgerData, noLedgerFirst.RunId)), "R4 ledgerless DEFER settles");
            AutopilotRun.Session noLedgerNext = RtGateSession(noLedgerData, true);
            Check(DelegatedRoute.StartGate(noLedgerData, noLedgerNext) == null && noLedgerNext.Predecessor != null &&
                  noLedgerNext.Predecessor["ledger"] == null && IsAll(noLedgerNext.SeriesSpent, 1, 20, 300, 4000, 0, 0, 0, 5) &&
                  !AutopilotRun.Arguments(noLedgerNext).Contains("--series-ledger"), "R4 ledgerless DEFER carries spend without triplet");

            foreach (string scenario in new[] { "RATE_LIMITED", "RATE_LIMITED_FUTURE", "DEFER" })
            {
                string terminal = scenario == "RATE_LIMITED_FUTURE" ? "RATE_LIMITED" : scenario;
                string data = Path.Combine(root, "s6b-no-index-" + scenario);
                AutopilotRun.Session first = RtGateSession(data, true, 10);
                Check(DelegatedRoute.StartGate(data, first) == null, "R4c indexless member starts " + scenario);
                string summary = SeriesSummaryJson("FINAL", terminal, 4, terminal == "DEFER" ? "TOOLS_RUNNING" : terminal);
                File.SetLastWriteTimeUtc(RtSummaryFile(data, first.RunId, summary), first.StartedUtc.AddSeconds(5));
                string indexPath = AutopilotRun.IndexPath(data, first.RunId), ledgerPath = AutopilotRun.LedgerPath(data, first.RunId);
                if (terminal == "RATE_LIMITED")
                {
                    Dictionary<string, object> doc = Json.ParseStrictObject(File.ReadAllBytes(ledgerPath), 1 << 20, 16, 8192);
                    long epoch = (long)(DateTime.UtcNow - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds;
                    doc["stop"] = new Dictionary<string, object> { { "provider", "api.github.com" }, { "status", 429 },
                        { "reset_epoch", epoch + (scenario == "RATE_LIMITED_FUTURE" ? 3600 : -3600) }, { "recorded_epoch", epoch - 7200 }, { "evidence", new Dictionary<string, object>() } };
                    doc.Remove("sha256"); doc["sha256"] = DelegatedRoute.Sha(DelegatedRoute.Canon(doc));
                    File.WriteAllText(ledgerPath, DelegatedRoute.Canon(doc) + "\n", new UTF8Encoding(false));
                }
                File.Delete(indexPath);
                byte[] ledgerBytes = File.ReadAllBytes(ledgerPath);
                Check(AutopilotRun.SettleTransfer(data, null, false, true) == null &&
                      !File.Exists(indexPath) && SameBytes(ledgerBytes, File.ReadAllBytes(ledgerPath)), "R4c indexless settlement reads ledger without writing it " + terminal);
                AutopilotRun.Binding binding;
                Check(AutopilotRun.ReadContinuation(data, first.Target, first.Downloads, out binding) == null && binding != null &&
                      AutopilotRun.Object(binding.Prior, "ledger")["index_sha256"] == null &&
                      Json.Str(AutopilotRun.Object(binding.Prior, "ledger"), "sha256") == DelegatedRoute.Sha(ledgerBytes),
                      "R4c continuation binds exact indexless ledger " + terminal);
                AutopilotRun.Session next = RtGateSession(data, true);
                string gate = DelegatedRoute.StartGate(data, next);
                if (scenario == "RATE_LIMITED_FUTURE")
                { Check(gate == "RATE_LIMITED" && !File.Exists(AutopilotRun.TransferPath(data)), "R4c indexless future stop blocks Start"); }
                else
                { Check(gate == null && AutopilotRun.Arguments(next).Contains("--series-ledger-sha256 " + DelegatedRoute.Sha(ledgerBytes)),
                        "R4c next Start dispatches indexless bound ledger " + terminal); }
                if (scenario == "DEFER" && gate == null)
                {
                    string nextSummary = Path.Combine(data, "autopilot", next.RunId + ".summary.json");
                    File.WriteAllText(nextSummary, RtDefer(), new UTF8Encoding(false));
                    Check(AutopilotRun.SettleTransfer(data, null, false, true) == null &&
                          !File.Exists(AutopilotRun.LedgerPath(data, next.RunId)),
                          "R5 a member without a ledger settles with the carried indexless reference");
                    AutopilotRun.Session after = RtGateSession(data, true);
                    Check(DelegatedRoute.StartGate(data, after) == null &&
                          AutopilotRun.Arguments(after).Contains("--series-ledger-sha256 " + DelegatedRoute.Sha(ledgerBytes)),
                          "R5 the next Start binds the earlier indexless ledger");
                    Dictionary<string, object> invalidPrior = new Dictionary<string, object>(after.Predecessor);
                    string conflicting = AutopilotRun.LedgerPath(data, next.RunId);
                    Directory.CreateDirectory(Path.GetDirectoryName(conflicting));
                    File.WriteAllText(conflicting, "{}", new UTF8Encoding(false));
                    Check(Throws(() => AutopilotRun.WriteContinuation(data, next, AutopilotRun.Spend.Zero, invalidPrior)),
                          "R5 an older indexless reference conflicts with the settled member's own ledger");
                }
            }

            foreach (string damage in new[] { "invalid", "stale", "ledger" })
            {
                string damagedData = Path.Combine(root, "s6b-index-" + damage);
                AutopilotRun.Session damaged = RtGateSession(damagedData, true, 10);
                Check(DelegatedRoute.StartGate(damagedData, damaged) == null, "R4c index fixture starts " + damage);
                File.SetLastWriteTimeUtc(RtSummaryFile(damagedData, damaged.RunId, RtDefer()), damaged.StartedUtc.AddSeconds(5));
                string indexPath = AutopilotRun.IndexPath(damagedData, damaged.RunId), ledgerPath = AutopilotRun.LedgerPath(damagedData, damaged.RunId);
                if (damage == "invalid") { File.WriteAllText(indexPath, "{}", new UTF8Encoding(false)); }
                else if (damage == "stale")
                {
                    Dictionary<string, object> idx = Json.ParseStrictObject(File.ReadAllBytes(indexPath), 65536, 16, 8192);
                    AutopilotRun.Object(idx, "ledger")["sha256"] = new string('a', 64);
                    File.WriteAllText(indexPath, DelegatedRoute.Canon(idx) + "\n", new UTF8Encoding(false));
                }
                else { File.Delete(indexPath); File.WriteAllText(ledgerPath, "{}", new UTF8Encoding(false)); }
                Check(AutopilotRun.SettleTransfer(damagedData, null, false, true) == "TRANSFER_CONTINUATION_UNWRITTEN" &&
                      RtTransferRun(damagedData) == damaged.RunId && !File.Exists(AutopilotRun.ContinuationPath(damagedData)),
                      "R4c " + damage + " evidence retains transfer and writes no continuation");
            }

            string noHandoffData = Path.Combine(root, "s6b-indexless-handoff");
            AutopilotRun.Session noHandoffOwner = RtGateSession(noHandoffData, true, 10);
            noHandoffOwner.SeriesRunId = noHandoffOwner.RunId;
            Dictionary<string, object> noHandoffRef = BudgetLedgerFixture(noHandoffData, noHandoffOwner.RunId);
            File.Delete(AutopilotRun.IndexPath(noHandoffData, noHandoffOwner.RunId));
            noHandoffRef["index_sha256"] = null;
            Dictionary<string, object> noHandoffPrior = QualificationPrior(noHandoffOwner.RunId, noHandoffOwner.Label);
            noHandoffPrior["last_terminal"] = "NEEDS_OWNER_ACTION"; noHandoffPrior["evidence_sha256"] = null;
            noHandoffPrior["ledger"] = noHandoffRef;
            AutopilotRun.WriteContinuation(noHandoffData, noHandoffOwner, AutopilotRun.Spend.Zero, noHandoffPrior);
            byte[] noHandoffBefore = File.ReadAllBytes(AutopilotRun.ContinuationPath(noHandoffData));
            noHandoffPrior["handoff_sha256"] = new string('c', 64);
            Check(Throws(() => AutopilotRun.WriteContinuation(noHandoffData, noHandoffOwner, AutopilotRun.Spend.Zero, noHandoffPrior)) &&
                  SameBytes(noHandoffBefore, File.ReadAllBytes(AutopilotRun.ContinuationPath(noHandoffData))),
                  "R4c an indexless ledger cannot select a handoff or replace the valid binding");

            foreach (string stopCase in new[] { "global", "future", "passed" })
            {
                string stoppedData = Path.Combine(root, "s6b-provider-" + stopCase);
                AutopilotRun.Session previous = RtGateSession(stoppedData, true, 10);
                previous.SeriesRunId = previous.RunId;
                Dictionary<string, object> refLedger = BudgetLedgerFixture(stoppedData, previous.RunId);
                long nowEpoch = (long)(DateTime.UtcNow - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds;
                if (stopCase != "global")
                {
                    string ledgerPath = AutopilotRun.LedgerPath(stoppedData, previous.RunId);
                    Dictionary<string, object> document = Json.ParseStrictObject(File.ReadAllBytes(ledgerPath), 1 << 20, 16, 8192);
                    document["stop"] = new Dictionary<string, object> { { "provider", "api.github.com" }, { "status", 429 },
                        { "reset_epoch", nowEpoch + (stopCase == "future" ? 3600 : -3600) }, { "recorded_epoch", nowEpoch - 7200 },
                        { "evidence", new Dictionary<string, object>() } };
                    document.Remove("sha256"); document["sha256"] = DelegatedRoute.Sha(DelegatedRoute.Canon(document));
                    byte[] ledgerBytes = DelegatedRoute.Utf8(DelegatedRoute.Canon(document) + "\n");
                    File.WriteAllBytes(ledgerPath, ledgerBytes); refLedger["sha256"] = DelegatedRoute.Sha(ledgerBytes);
                    string indexPath = AutopilotRun.IndexPath(stoppedData, previous.RunId);
                    Dictionary<string, object> stopIndex = Json.ParseStrictObject(File.ReadAllBytes(indexPath), 65536, 16, 8192);
                    AutopilotRun.Object(stopIndex, "ledger")["sha256"] = refLedger["sha256"];
                    byte[] indexBytes = DelegatedRoute.Utf8(DelegatedRoute.Canon(stopIndex) + "\n");
                    File.WriteAllBytes(indexPath, indexBytes); refLedger["index_sha256"] = DelegatedRoute.Sha(indexBytes);
                }
                Dictionary<string, object> previousPrior = QualificationPrior(previous.RunId, previous.Label);
                previousPrior["last_terminal"] = stopCase == "global" ? "DEFER" : "RATE_LIMITED";
                previousPrior["evidence_sha256"] = null; previousPrior["ledger"] = refLedger;
                AutopilotRun.WriteContinuation(stoppedData, previous, AutopilotRun.Spend.Zero, previousPrior);
                if (stopCase == "global")
                {
                    string folder = Path.Combine(stoppedData, "provider-stops");
                    Directory.CreateDirectory(folder);
                    var stop = new Dictionary<string, object> { { "schema", "modops.provider-stop.v1" }, { "provider", "api.github.com" },
                        { "status", 429 }, { "reset_epoch", nowEpoch + 3600 }, { "recorded_epoch", nowEpoch },
                        { "evidence", new Dictionary<string, object>() } };
                    File.WriteAllText(Path.Combine(folder, "stop-api.github.com-" + new string('a', 32) + ".json"), DelegatedRoute.Canon(stop) + "\n", new UTF8Encoding(false));
                }
                AutopilotRun.Session afterStop = RtGateSession(stoppedData, true);
                string stoppedGate = DelegatedRoute.StartGate(stoppedData, afterStop);
                if (stopCase == "passed")
                { Check(stoppedGate == null && afterStop.Predecessor != null && AutopilotRun.Arguments(afterStop).Contains("--series-ledger-sha256 "), "R4 passed reset dispatches full binding"); }
                else
                { Check(stoppedGate == "RATE_LIMITED" && !File.Exists(AutopilotRun.TransferPath(stoppedData)), "R4 " + stopCase + " provider stop refuses without transfer"); }
            }

            string selectedData = Path.Combine(root, "s6b-selected-handoff");
            AutopilotRun.Session owner = RtGateSession(selectedData, true, 10);
            owner.SeriesRunId = owner.RunId;
            Dictionary<string, object> reference = BudgetLedgerFixture(selectedData, owner.RunId);
            Dictionary<string, object> handoff = new Dictionary<string, object> {
                { "schema", "modops.external-file-handoff.v1" }, { "reason", "SYNTHETIC" }, { "community", "synthetic" }, { "author", "Synthetic Author" },
                { "page_url", "https://example.org/mod" }, { "mod_id", "1" }, { "mod_name", "Synthetic Mod" }, { "file_id", "2" }, { "file_name", "Synthetic" },
                { "file_version", "1" }, { "archive_name", "Synthetic.zip" }, { "destination", BudgetInput("downloads") },
                { "rights", new Dictionary<string, object> { { "retrieval", "allowed" }, { "install", "allowed" }, { "other", "unknown" } } },
                { "expected", new Dictionary<string, object> { { "type", "SHA256" }, { "value", new string('c', 64) } } }, { "observed", "NOT_OBSERVED" },
                { "integrity", new Dictionary<string, object> { { "expected_sha256", new string('c', 64) }, { "nexus_md5", null }, { "publisher_integrity", "NOT_ESTABLISHED" } } },
                { "authority", "NONE" }, { "acquisition", "NOT_AUTHORIZED" } };
            byte[] handoffRaw = DelegatedRoute.Utf8(DelegatedRoute.Canon(handoff) + "\n");
            string handoffSha = DelegatedRoute.Sha(handoffRaw), handoffRel = "cache/handoffs/external-file-handoff-" + handoffSha + ".json";
            string handoffPath = Path.Combine(owner.RunDir, handoffRel.Replace('/', Path.DirectorySeparatorChar));
            Directory.CreateDirectory(Path.GetDirectoryName(handoffPath)); File.WriteAllBytes(handoffPath, handoffRaw);
            string ip = AutopilotRun.IndexPath(selectedData, owner.RunId);
            Dictionary<string, object> index = Json.ParseStrictObject(File.ReadAllBytes(ip), 65536, 16, 8192);
            index["handoffs"] = new object[] { new Dictionary<string, object> { { "path", handoffRel }, { "sha256", handoffSha } } };
            byte[] indexRaw = DelegatedRoute.Utf8(DelegatedRoute.Canon(index) + "\n"); File.WriteAllBytes(ip, indexRaw);
            reference["index_sha256"] = DelegatedRoute.Sha(indexRaw);
            Dictionary<string, object> selectedPrior = QualificationPrior(owner.RunId, owner.Label);
            selectedPrior["last_terminal"] = "NEEDS_OWNER_ACTION"; selectedPrior["evidence_sha256"] = null;
            selectedPrior["ledger"] = reference; selectedPrior["handoff_sha256"] = handoffSha;
            AutopilotRun.WriteContinuation(selectedData, owner, AutopilotRun.Spend.Zero, selectedPrior);
            Check(Throws(() => AutopilotRun.NewOwnerContinuation(selectedData, handoffSha, DateTime.UtcNow)),
                  "R4 owner continuation refuses a missing producing journal");
            string producerJournal = Path.Combine(owner.RunDir, "run.json");
            File.WriteAllText(producerJournal, "{\"inputs\":{\"trial\":" + DelegatedRoute.Canon(owner.Label) + "}}", new UTF8Encoding(false));
            S6bHandoffAndQuotaDisplay(selectedData, owner, reference, handoff, handoffSha);
            AutopilotRun.Session selected = AutopilotRun.NewOwnerContinuation(selectedData, handoffSha, DateTime.UtcNow);
            Check(DelegatedRoute.StartGate(selectedData, selected) == null, "S6b selected handoff starts with complete binding");
            AutopilotRun.Session selectedRestored;
            Check(AutopilotRun.ReadTransfer(selectedData, out selectedRestored) == null && selectedRestored != null &&
                Json.Str(selectedRestored.Predecessor, "handoff_sha256") == handoffSha &&
                Json.Str(AutopilotRun.Object(selectedRestored.Predecessor, "ledger"), "index_sha256") == DelegatedRoute.Sha(indexRaw),
                "S6b restart preserves ledger index and selected handoff");
            string failedSummary = SeriesSummaryJson("FINAL", "NEEDS_OWNER_ACTION", 3, "NEEDS_OWNER_ACTION");
            string failedSummaryPath = Path.Combine(selectedData, "autopilot", selected.RunId + ".summary.json");
            File.WriteAllText(failedSummaryPath, failedSummary, new UTF8Encoding(false));
            File.SetLastWriteTimeUtc(failedSummaryPath, selected.StartedUtc.AddSeconds(5));
            Check(AutopilotRun.SettleTransfer(selectedData, null, false, true) == null, "S6b failed owner member settles");
            AutopilotRun.Binding carried;
            Check(AutopilotRun.ReadContinuation(selectedData, owner.Target, owner.Downloads, out carried) == null &&
                  carried != null && carried.Prior["handoff_sha256"] == null &&
                  Json.Str(AutopilotRun.Object(carried.Prior, "ledger"), "run_id") == owner.RunId,
                  "S6b settlement clears per-click selection but carries indexed ledger");
            var plain = RtGateSession(selectedData, true);
            Check(DelegatedRoute.StartGate(selectedData, plain) == null &&
                  !AutopilotRun.Arguments(plain).Contains("--owner-handoff-sha256"),
                  "S6b plain Start never repeats the owner selection");
            AutopilotRun.ClearTransfer(selectedData);
            var collision = AutopilotRun.NewOwnerContinuation(selectedData, handoffSha, DateTime.UtcNow);
            collision.Label = owner.Label;
            byte[] carriedBytes = File.ReadAllBytes(AutopilotRun.ContinuationPath(selectedData));
            Check(DelegatedRoute.StartGate(selectedData, collision) == "CONTINUATION_INVALID" &&
                  !Directory.Exists(collision.RunDir) && !File.Exists(collision.SummaryPath) &&
                  !File.Exists(AutopilotRun.TransferPath(selectedData)) &&
                  SameBytes(carriedBytes, File.ReadAllBytes(AutopilotRun.ContinuationPath(selectedData))),
                  "R4 carried producer trial collision refuses before any continuation write");
            var retry = AutopilotRun.NewOwnerContinuation(selectedData, handoffSha, DateTime.UtcNow);
            Check(DelegatedRoute.StartGate(selectedData, retry) == null &&
                  AutopilotRun.Arguments(retry).Contains("--owner-handoff-sha256 " + handoffSha) &&
                  retry.RunId != selected.RunId && retry.Label != selected.Label && retry.RunId != owner.RunId,
                  "S6b owner explicitly retries the carried indexed handoff with fresh identities");
            AutopilotRun.ClearTransfer(selectedData);
            string conflictingLedger = AutopilotRun.LedgerPath(selectedData, selected.RunId);
            Directory.CreateDirectory(Path.GetDirectoryName(conflictingLedger)); File.WriteAllText(conflictingLedger, "{}");
            Check(Throws(() => AutopilotRun.NewOwnerContinuation(selectedData, handoffSha, DateTime.UtcNow)),
                  "S6b carried handoff refuses when settled member has its own ledger");
            File.Delete(conflictingLedger);
            Check(DelegatedRoute.StartGate(selectedData, retry = AutopilotRun.NewOwnerContinuation(selectedData, handoffSha, DateTime.UtcNow)) == null,
                  "S6b selected handoff still starts after removing synthetic conflict");
            File.AppendAllText(handoffPath, " ");
            Check(AutopilotRun.ReadTransfer(selectedData, out selectedRestored) == "TRANSFER_INVALID", "S6b selected handoff drift blocks restart");

            string malformed = Path.Combine(root, "s6b-transfer-trial");
            AutopilotRun.Session session = RtGateSession(malformed, true);
            DelegatedRoute.StartGate(malformed, session);
            string transfer = File.ReadAllText(AutopilotRun.TransferPath(malformed));
            foreach (string trial in new[] { "null", "7", "\"\"" })
            {
                string damaged = transfer.Replace("\"trial_id\":" + DelegatedRoute.Canon(session.Label), "\"trial_id\":" + trial);
                File.WriteAllText(AutopilotRun.TransferPath(malformed), damaged, new UTF8Encoding(false));
                AutopilotRun.Session held;
                Check(AutopilotRun.ReadTransfer(malformed, out held) == "TRANSFER_INVALID" && held == null, "Q1 invalid transfer trial refuses " + trial);
            }
            File.WriteAllText(AutopilotRun.TransferPath(malformed), transfer.Replace("\"trial_id\":" + DelegatedRoute.Canon(session.Label) + ",", ""), new UTF8Encoding(false));
            AutopilotRun.Session missing;
            Check(AutopilotRun.ReadTransfer(malformed, out missing) == "TRANSFER_INVALID", "Q1 missing transfer trial refuses");
        }

        static void S0BudgetCarry(string root)
        {
            string dir = Path.Combine(root, "s0-carry");
            Directory.CreateDirectory(dir);
            string runId = AutopilotRun.NewSession(dir, "target", "downloads", DateTime.UtcNow).RunId;
            AutopilotRun.Spend all = new AutopilotRun.Spend(11, 22, 33, 44, 55, 66, 77, 88);
            Check(IsAll(all, 11, 22, 33, 44, 55, 66, 77, 88) && all.Arguments() == SpendArgv(11, 22, 33, 44, 55, 66, 77, 88),
                  "D8 every one of the eight budget items has its own argv flag, the extras in a fixed order");
            Check(AutopilotRun.Spend.Zero.Arguments() == SpendArgv(0, 0, 0, 0) && new AutopilotRun.Spend(1, 2, 3, 4, 0, 5, 0, 0).Arguments() == SpendArgv(1, 2, 3, 4, 0, 5, 0, 0),
                  "S6b all eight counters are explicit, including zero extras");
            Check(IsAll(all.Add(new AutopilotRun.Spend(1, 1, 1, 1, 1, 1, 1, 1)), 12, 23, 34, 45, 56, 67, 78, 89) && Throws(() => new AutopilotRun.Spend(0, 0, 0, 0, 0, 0, 0, 1L << 42).Add(new AutopilotRun.Spend(0, 0, 0, 0, 0, 0, 0, 1))),
                  "D8 componentwise addition covers every item and never wraps past the bound");

            // the durable binding: write, read for the same inputs, every item back
            AutopilotRun.Spend got;
            Check(ReadBudgetFixture(dir, "target", "downloads", out got) == null && got == null, "D8 no binding carries nothing and is no problem");
            WriteBudgetFixture(dir, "target", "downloads", runId, all);
            Check(ReadBudgetFixture(dir, "target", "downloads", out got) == null && IsAll(got, 11, 22, 33, 44, 55, 66, 77, 88), "D8 the binding carries all eight items back for the same inputs");
            Check(ReadBudgetFixture(dir, "TARGET", "Downloads", out got) == null && got != null, "D8 inputs compare as Windows paths do (case-insensitive)");
            Check(ReadBudgetFixture(dir, "other", "downloads", out got) == null && got == null && ReadBudgetFixture(dir, "target", "other", out got) == null && got == null,
                  "D8 a binding for other inputs carries nothing into this run");
            Dictionary<string, object> doc = Json.ParseStrictObject(File.ReadAllBytes(AutopilotRun.ContinuationPath(dir)), 4096, 4, 64);
            Check(Json.Str(doc, "schema") == AutopilotRun.ContinuationSchema && Json.Str(doc, "last_run_id") == runId && doc.Count == 11, "D8 the binding names its schema, inputs, run and spend");

            // a binding that cannot be trusted refuses, it never reads as a budget of zero
            string valid = File.ReadAllText(AutopilotRun.ContinuationPath(dir), Encoding.UTF8);
            foreach (string bad in new[] { "", "{", "[]", "null", valid.Replace("\"schema\"", "\"schemx\""), valid.Replace(AutopilotRun.ContinuationSchema, "modops.autopilot-continuation.v0"),
                valid.Replace("\"last_run_id\"", "\"extra\":1,\"last_run_id\""), valid.Replace(runId, "run-1"), valid.Replace("\"attempts\":66", "\"attempts\":-1"), valid.Replace("\"attempts\":66", "\"attempts\":66.0"),
                valid.Replace("\"attempts\":66", "\"attempts\":\"66\""), valid.Replace("\"attempts\":66", "\"attempts\":4398046511105"), valid.Replace("\"attempts\":66", "\"attempts\":66,\"surprise\":1"),
                valid.Replace("\"network_requests\":11,", ""), valid.Replace("\"target\":" + DelegatedRoute.Canon(BudgetInput("target")), "\"target\":\"\"") })
            {
                File.WriteAllText(AutopilotRun.ContinuationPath(dir), bad, new UTF8Encoding(false));
                Check(ReadBudgetFixture(dir, "target", "downloads", out got) == "CONTINUATION_INVALID" && got == null, "D8 a damaged binding refuses: " + (bad.Length > 40 ? bad.Substring(0, 40) : bad));
            }
            // review S0-2 E5: a binding that omits any one of the eight counters (the four extras included) is invalid, never a budget with a zero there; an unknown key is invalid too
            File.WriteAllText(AutopilotRun.ContinuationPath(dir), valid, new UTF8Encoding(false));
            foreach (string counter in new[] { "network_requests", "network_bytes", "nexus_requests", "disk_bytes", "download_bytes", "attempts", "exclusions", "stage_seconds" })
            {
                string without = System.Text.RegularExpressions.Regex.Replace(valid, "\"" + counter + "\":[0-9]+,?", "").Replace(",}", "}");
                File.WriteAllText(AutopilotRun.ContinuationPath(dir), without, new UTF8Encoding(false));
                Check(without != valid && ReadBudgetFixture(dir, "target", "downloads", out got) == "CONTINUATION_INVALID" && got == null, "E5 a binding without " + counter + " refuses with CONTINUATION_INVALID");
            }
            File.WriteAllText(AutopilotRun.ContinuationPath(dir), valid.Replace("\"stage_seconds\":88", "\"stage_seconds\":88,\"surprise\":1"), new UTF8Encoding(false));
            Check(ReadBudgetFixture(dir, "target", "downloads", out got) == "CONTINUATION_INVALID" && got == null, "E5 a binding with an unknown counter key refuses");
            File.WriteAllText(AutopilotRun.ContinuationPath(dir), valid.Replace("\"download_bytes\":55,\"attempts\":66,\"exclusions\":77,\"stage_seconds\":88", "").Replace(",}", "}"), new UTF8Encoding(false));
            Check(ReadBudgetFixture(dir, "target", "downloads", out got) == "CONTINUATION_INVALID" && got == null, "E5 a binding of the earlier four-counter form refuses (it would read as zero extras)");
            File.WriteAllText(AutopilotRun.ContinuationPath(dir), valid, new UTF8Encoding(false));
            Check(ReadBudgetFixture(dir, "target", "downloads", out got) == null && IsAll(got, 11, 22, 33, 44, 55, 66, 77, 88), "E5 control: the intact binding still reads");
            File.Delete(AutopilotRun.ContinuationPath(dir));
            Directory.CreateDirectory(AutopilotRun.ContinuationPath(dir));
            Check(ReadBudgetFixture(dir, "target", "downloads", out got) == "CONTINUATION_UNREADABLE" && got == null, "D8 a binding that is not a plain file refuses");
            Directory.Delete(AutopilotRun.ContinuationPath(dir));
            Check(AutopilotRun.ClearContinuation(dir), "D8 clearing an absent binding succeeds");
            WriteBudgetFixture(dir, "target", "downloads", runId, all);
            Check(AutopilotRun.ClearContinuation(dir) && !File.Exists(AutopilotRun.ContinuationPath(dir)), "D8 clearing removes the binding (a non-carry end or the owner's Cancel)");
            Check(Throws(() => WriteBudgetFixture(dir, "", "downloads", runId, all)) && Throws(() => WriteBudgetFixture(dir, "target", "downloads", runId, null)),
                  "D8 a binding needs inputs, a run and a spend");

            // Spend.TryRead: the four counters are required, the extras optional, nothing else exists
            Dictionary<string, object> four = Json.ParseStrictObject(Encoding.UTF8.GetBytes("{\"network_requests\":1,\"network_bytes\":2,\"nexus_requests\":3,\"disk_bytes\":4}"), 4096, 4, 64);
            Check(AutopilotRun.Spend.TryRead(four, out got) && IsAll(got, 1, 2, 3, 4, 0, 0, 0, 0), "D8 a summary's four counters read with zero extras");
            Dictionary<string, object> withExtra = Json.ParseStrictObject(Encoding.UTF8.GetBytes("{\"network_requests\":1,\"network_bytes\":2,\"nexus_requests\":3,\"disk_bytes\":4,\"exclusions\":9}"), 4096, 4, 64);
            Check(AutopilotRun.Spend.TryRead(withExtra, out got) && IsAll(got, 1, 2, 3, 4, 0, 0, 9, 0), "D8 an extra item reads into its own field");
            Dictionary<string, object> unknown = Json.ParseStrictObject(Encoding.UTF8.GetBytes("{\"network_requests\":1,\"network_bytes\":2,\"nexus_requests\":3,\"disk_bytes\":4,\"wall\":9}"), 4096, 4, 64);
            Check(!AutopilotRun.Spend.TryRead(unknown, out got) && got == null, "D8 an unknown budget key is refused");
            // review S0-2 E5: the exact parser of the durable records needs all eight and nothing else, where the summary parser above takes the four and the optional extras
            Check(!AutopilotRun.Spend.TryReadExact(four, out got) && got == null && !AutopilotRun.Spend.TryReadExact(withExtra, out got) && got == null && !AutopilotRun.Spend.TryReadExact(unknown, out got) && got == null &&
                  !AutopilotRun.Spend.TryReadExact(null, out got) && got == null, "E5 the exact parser refuses four counters, four plus one extra and an unknown key");
            Check(AutopilotRun.Spend.TryReadExact(Json.ParseStrictObject(Encoding.UTF8.GetBytes(Encoding.UTF8.GetString(Encoding.UTF8.GetBytes(DelegatedRoute.Canon(all.ToObject())))), 4096, 4, 64), out got) && IsAll(got, 11, 22, 33, 44, 55, 66, 77, 88),
                  "E5 the exact parser reads the eight counters back");

            // the series only accounts: baseline, members' counters, the time they were alive
            DateTime began = new DateTime(2026, 11, 1, 0, 0, 0, DateTimeKind.Utc);
            AutopilotRun.Session first = AutopilotRun.NewSession(dir, "target", "downloads", began);
            first.SeriesSpent = all;
            first.Finished = true; first.ExitCode = 4; first.Outcome = ParseSummary(SeriesSummaryJson("FINAL", "DEFER", 4, "TOOLS_RUNNING"), 4);
            AutopilotSeries series = new AutopilotSeries(new object(), first);
            Check(IsAll(series.Total, 11, 22, 33, 44, 55, 66, 77, 88) && series.Runs == 1, "D8 a series that starts from a carried budget holds it as its baseline");
            Check(series.Account(first, began.AddMilliseconds(1)) && IsAll(series.Total, 12, 42, 333, 4044, 55, 66, 77, 89),
                  "D8 accounting adds exact counters and rounds a positive fractional second upward");
            Check(!series.Account(first, began.AddMilliseconds(1)), "D8 a member is accounted once");
            foreach (int milliseconds in new int[] { 1, 1000, 1001 })
            {
                AutopilotSeries exact = new AutopilotSeries(new object(), first);
                Check(exact.Account(first, began.AddMilliseconds(milliseconds)) && exact.Total.StageSeconds == 88 + (milliseconds == 1001 ? 2 : 1),
                      "elapsed ceiling preserves exact whole seconds and never loses a fraction");
            }
            first.Target = BudgetInput(first.Target); first.Downloads = BudgetInput(first.Downloads);
            AutopilotRun.WriteTransfer(dir, first);
            byte[] retainedTransfer = File.ReadAllBytes(AutopilotRun.TransferPath(dir));
            foreach (DateTime? end in new DateTime?[] { null, began.AddTicks(-1) })
            {
                AutopilotSeries refused = new AutopilotSeries(new object(), first);
                Check(!refused.Account(first, end) && IsAll(refused.Total, 11, 22, 33, 44, 55, 66, 77, 88) &&
                      SameBytes(retainedTransfer, File.ReadAllBytes(AutopilotRun.TransferPath(dir))),
                      "missing or negative duration refuses without changing spend or the pending transfer");
            }
            AutopilotRun.Session noStart = first.Snapshot();
            noStart.StartedUtc = default(DateTime);
            Check(!new AutopilotSeries(new object(), noStart).Account(noStart, began), "missing start never becomes zero elapsed time");
            AutopilotRun.Session timeLimit = first.Snapshot();
            timeLimit.SeriesSpent = new AutopilotRun.Spend(0, 0, 0, 0, 0, 0, 0, AutopilotRun.Spend.Limit);
            AutopilotSeries timeOverflow = new AutopilotSeries(new object(), timeLimit);
            Check(!timeOverflow.Account(timeLimit, began.AddMilliseconds(1)) && IsAll(timeOverflow.Total, 0, 0, 0, 0, 0, 0, 0, AutopilotRun.Spend.Limit),
                  "checked cumulative time overflow refuses without partially committing member counters");
            // A stop or an interrupted run is never carried; only the designated carry terminals preserve spend.
            foreach (KeyValuePair<string, int> terminal in AutopilotRun.TERMINAL_EXITS)
            {
                if (Array.IndexOf(AutopilotRun.CarryTerminals, terminal.Key) >= 0) { continue; }
                AutopilotRun.Session s = AutopilotRun.NewSession(dir, "target", "downloads", DateTime.UtcNow);
                s.SeriesSpent = AutopilotRun.Spend.Zero;
                s.Finished = true; s.ExitCode = terminal.Value; s.Outcome = ParseSummary(SeriesSummaryJson("FINAL", terminal.Key, terminal.Value, "TOOLS_RUNNING"), terminal.Value);
                Check(!new AutopilotSeries(new object(), s).Account(s, s.StartedUtc.AddSeconds(1)), "a " + terminal.Key + " run is not carried to a new run");
            }
            AutopilotRun.Session interrupted = AutopilotRun.NewSession(dir, "target", "downloads", DateTime.UtcNow);
            interrupted.SeriesSpent = AutopilotRun.Spend.Zero;
            interrupted.Finished = true; interrupted.ExitCode = 1; interrupted.Outcome = ParseSummary(SeriesSummaryJson("INTERRUPTED", null, 1, "HARD_STOP_INTERRUPTED"), 1);
            Check(!new AutopilotSeries(new object(), interrupted).Account(interrupted, interrupted.StartedUtc.AddSeconds(1)), "an interrupted run (an active intent without an outcome) is final: never resumed, never carried");
            // boundary: a budget that would pass its bound is not carried, it is refused (the series ends instead of widening)
            AutopilotRun.Session edge = AutopilotRun.NewSession(dir, "target", "downloads", DateTime.UtcNow);
            edge.SeriesSpent = new AutopilotRun.Spend(AutopilotRun.Spend.Limit, 0, 0, 0);
            edge.Finished = true; edge.ExitCode = 4; edge.Outcome = ParseSummary(SeriesSummaryJson("FINAL", "DEFER", 4, "TOOLS_RUNNING"), 4);
            AutopilotSeries atLimit = new AutopilotSeries(new object(), edge);
            Check(!atLimit.Account(edge, edge.StartedUtc.AddSeconds(1)) && atLimit.Total.NetworkRequests == AutopilotRun.Spend.Limit, "D8 spending past the bound is refused and the total stays at the bound");
            Check(Throws(() => AutopilotRun.Arguments(new AutopilotRun.Session { RunDir = dir, Downloads = "d", Target = "t", Label = "l", SummaryPath = dir + ".json", ObservedLaunch = true, SeriesSpent = AutopilotRun.Spend.Zero })),
                  "a run that asks for a launch never carries a series budget");
            Check(AutopilotRun.Arguments(first).EndsWith(all.Arguments(), StringComparison.Ordinal) && AutopilotRun.Fresh(first), "D8 the next run's argv carries all eight items under its own fresh run");
        }

        // ---------------------------------------------------------------- review S0-2 E2, E5, E6: the gates of a Start and the durable transfer of the shared budget

        static string RtSummaryFile(string data, string runId, string json)
        {
            string path = Path.Combine(data, "autopilot", runId + ".summary.json");
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            File.WriteAllText(path, json, new UTF8Encoding(false));
            BudgetLedgerFixture(data, runId);
            return path;
        }

        static bool SameBytes(byte[] a, byte[] b)
        {
            if (a == null || b == null || a.Length != b.Length) { return false; }
            for (int i = 0; i < a.Length; i++) { if (a[i] != b[i]) { return false; } }
            return true;
        }

        // a member run as the launcher holds it when the child has exited: finished, with the exit code it observed and the summary it read
        static AutopilotRun.Session RtEnded(AutopilotRun.Session s, int exit, string json)
        {
            AutopilotRun.Session e = s.Snapshot();
            e.Finished = true; e.ExitCode = exit; e.Outcome = ParseSummary(json, exit); e.SummaryAbsent = true;
            return e;
        }

        static string RtTransferRun(string data)
        {
            AutopilotRun.Session held;
            return AutopilotRun.ReadTransfer(data, out held) == null && held != null ? held.RunId : null;
        }

        static string RtDefer() { return SeriesSummaryJson("FINAL", "DEFER", 4, "TOOLS_RUNNING"); }

        static void S0Transfer(string root)
        {
            AutopilotRun.Spend all = new AutopilotRun.Spend(11, 22, 33, 44, 55, 66, 77, 88);
            AutopilotRun.Spend got;

            // ---- the first start: the gate takes a budget of zero and writes the transfer before anything else of the start
            string d1 = Path.Combine(root, "s0t-first");
            AutopilotRun.Session s1 = RtGateSession(d1, true);
            Check(DelegatedRoute.StartGate(d1, s1) == null && IsAll(s1.SeriesSpent, 0, 0, 0, 0, 0, 0, 0, 0) && RtTransferRun(d1) == s1.RunId && !File.Exists(AutopilotRun.ContinuationPath(d1)) &&
                  !Directory.Exists(s1.RunDir) && !File.Exists(s1.SummaryPath) && RtFiles(DelegatedRoute.StartsFolder(d1)) == 0,
                  "E6 the first click start: baseline zero, a transfer bound to the new run, and nothing else written (no run folder, no start record)");
            Dictionary<string, object> tdoc = Json.ParseStrictObject(File.ReadAllBytes(AutopilotRun.TransferPath(d1)), 4096, 4, 64);
            Check(tdoc.Count == 9 && Json.Str(tdoc, "schema") == "modops.autopilot-transfer.v2" && Json.Str(tdoc, "run_id") == s1.RunId && Json.Str(tdoc, "target") == BudgetInput("target") && Json.Str(tdoc, "downloads") == BudgetInput("downloads") &&
                  Json.Str(tdoc, "started_utc") == s1.StartedUtc.ToString("o", CultureInfo.InvariantCulture) && tdoc["spent"] is Dictionary<string, object> && ((Dictionary<string, object>)tdoc["spent"]).Count == 8,
                  "E6 the transfer names its schema, inputs, run, start time and all eight baseline counters");

            // ---- a second start while that run is unsettled is refused, and writes nothing
            AutopilotRun.Session s1b = RtGateSession(d1, true);
            Check(DelegatedRoute.StartGate(d1, s1b) == "TRANSFER_RUN_UNRESOLVED" && RtTransferRun(d1) == s1.RunId && !Directory.Exists(s1b.RunDir),
                  "E6 a start while an earlier run has no durable result is refused with TRANSFER_RUN_UNRESOLVED; the transfer still names the earlier run");

            // ---- launcher failure after dispatch followed by a clean DEFER (review S0-2 E6): the next start recovers the spending from the run's own summary
            string d2 = Path.Combine(root, "s0t-restart");
            string runA = AutopilotRun.NewSession(d2, "target", "downloads", DateTime.UtcNow.AddMinutes(-9)).RunId;
            WriteBudgetFixture(d2, "target", "downloads", runA, all);
            AutopilotRun.Session b = RtGateSession(d2, true, 200);
            Check(DelegatedRoute.StartGate(d2, b) == null && IsAll(b.SeriesSpent, 11, 22, 33, 44, 55, 66, 77, 88) && RtTransferRun(d2) == b.RunId, "E6 run B takes over A's budget as its baseline and writes its transfer");
            Check(File.Exists(AutopilotRun.ContinuationPath(d2)), "E6 the binding is not consumed in one step: it stays until B's end is settled");
            // the launcher dies here (after the dispatch): nothing of B's end is handled. B finishes at a clean DEFER.
            string bSummary = RtSummaryFile(d2, b.RunId, RtDefer());
            File.SetLastWriteTimeUtc(bSummary, b.StartedUtc.AddSeconds(90));
            AutopilotRun.Session c = RtGateSession(d2, true);
            Check(DelegatedRoute.StartGate(d2, c) == null && IsAll(c.SeriesSpent, 12, 42, 333, 4044, 55, 66, 77, 88 + 90) && RtTransferRun(d2) == c.RunId,
                  "E6 the replacement launcher's next start recovers A+B from B's summary (counters and the 90 seconds B was alive): never a series of zero; and the transfer now names C");
            AutopilotRun.Spend settled;
            Check(ReadBudgetFixture(d2, "target", "downloads", out settled) == null && IsAll(settled, 12, 42, 333, 4044, 55, 66, 77, 88 + 90) &&
                  Json.Str(Json.ParseStrictObject(File.ReadAllBytes(AutopilotRun.ContinuationPath(d2)), 4096, 4, 64), "last_run_id") == b.RunId, "E6 the binding of the settled run B holds the carried total");

            // ---- a failed write (review S0-2 E6): the transfer stays, the next start refuses until the write can be made, then carries
            string d3 = Path.Combine(root, "s0t-failed-write");
            AutopilotRun.Session w1 = RtGateSession(d3, true, 100);
            DelegatedRoute.StartGate(d3, w1);
            Directory.CreateDirectory(AutopilotRun.ContinuationPath(d3) + ".tmp");   // the binding cannot be written: a folder stands where its temporary file belongs
            RtSummaryFile(d3, w1.RunId, RtDefer());   // review S0-4 K2: the run's end is the write time of its own summary, which the child has written before the launcher settles
            AutopilotRun.Session w1End = RtEnded(w1, 4, RtDefer());
            Check(AutopilotRun.SettleTransfer(d3, w1End, false, true) == "TRANSFER_CONTINUATION_UNWRITTEN" && RtTransferRun(d3) == w1.RunId, "E6 a failed write of the binding leaves the transfer in place");
            AutopilotRun.Session w2 = RtGateSession(d3, true);
            string blockedCode = DelegatedRoute.StartGate(d3, w2);
            Check(blockedCode == "TRANSFER_CONTINUATION_UNWRITTEN", "E6 and the next start refuses (the budget is settled from the summary but cannot be written yet); it does not start from zero (" + blockedCode + ")");
            Check(RtTransferRun(d3) == w1.RunId && !Directory.Exists(w2.RunDir), "E6 the refused start wrote no transfer of its own");
            Directory.Delete(AutopilotRun.ContinuationPath(d3) + ".tmp");
            Check(DelegatedRoute.StartGate(d3, w2) == null && Is(w2.SeriesSpent, 1, 20, 300, 4000) && RtTransferRun(d3) == w2.RunId, "E6 once the write can be made the next start settles and carries the spending of the run whose write failed");
            string d3b = Path.Combine(root, "s0t-folder-binding");
            AutopilotRun.Session w3 = RtGateSession(d3b, true);
            DelegatedRoute.StartGate(d3b, w3);
            RtSummaryFile(d3b, w3.RunId, RtDefer());
            Directory.CreateDirectory(AutopilotRun.ContinuationPath(d3b));   // a folder stands where the binding file belongs
            Check(AutopilotRun.SettleTransfer(d3b, null, false, true) == "CONTINUATION_UNREADABLE" && RtTransferRun(d3b) == w3.RunId && Directory.Exists(AutopilotRun.ContinuationPath(d3b)),
                  "H2 a binding that is not a plain file is reported, never overwritten, and the transfer stays");

            // ---- the live end of a member (what the launcher calls when the child exits)
            string d4 = Path.Combine(root, "s0t-live");
            AutopilotRun.Session l1 = RtGateSession(d4, true, 30);
            DelegatedRoute.StartGate(d4, l1);
            File.SetLastWriteTimeUtc(RtSummaryFile(d4, l1.RunId, RtDefer()), l1.StartedUtc.AddSeconds(30));   // review S0-4 K2: the run ended 30 seconds after it began
            Check(AutopilotRun.SettleTransfer(d4, RtEnded(l1, 4, RtDefer()), false, true) == null && RtTransferRun(d4) == null && File.Exists(AutopilotRun.ContinuationPath(d4)) &&
                  ReadBudgetFixture(d4, "target", "downloads", out got) == null && IsAll(got, 1, 20, 300, 4000, 0, 0, 0, 30),
                  "E6 a retryable DEFER writes the binding (counters and whole seconds) and then removes the transfer");
            AutopilotRun.Session l2 = RtGateSession(d4, true);
            DelegatedRoute.StartGate(d4, l2);
            Check(Is(l2.SeriesSpent, 1, 20, 300, 4000) && AutopilotRun.SettleTransfer(d4, RtEnded(l2, 0, SeriesSummaryJson("FINAL", "TRIAL_INSTALLED_AUDITED", 0, "TRIAL_INSTALLED_AUDITED")), false, true) == null &&
                  RtTransferRun(d4) == null && !File.Exists(AutopilotRun.ContinuationPath(d4)), "E6 any other observed end drops the binding and the transfer (the documented end of a series)");
            foreach (string how in new[] { "stopped", "owner" })
            {
                string dx = Path.Combine(root, "s0t-drop-" + how);
                WriteBudgetFixture(dx, "target", "downloads", runA, all);
                AutopilotRun.Session m = RtGateSession(dx, true);
                DelegatedRoute.StartGate(dx, m);
                AutopilotRun.Session ended = how == "stopped" ? RtEnded(m, 3, SeriesSummaryJson("REFUSED", "STOPPED", 3, "STOPPED")) : RtEnded(m, 4, RtDefer());
                Check(AutopilotRun.SettleTransfer(dx, ended, how == "owner", true) == null && RtTransferRun(dx) == null && !File.Exists(AutopilotRun.ContinuationPath(dx)),
                      "E6 " + how + ": the binding and the transfer are dropped together, by a documented end of the series");
            }
            string d5 = Path.Combine(root, "s0t-unrecorded");
            AutopilotRun.Session u = RtGateSession(d5, true);
            DelegatedRoute.StartGate(d5, u);
            Check(AutopilotRun.SettleTransfer(d5, RtEnded(u, 4, RtDefer()), false, false) == "TRANSFER_END_UNRECORDED" && RtTransferRun(d5) == u.RunId && !File.Exists(AutopilotRun.ContinuationPath(d5)),
                  "E6 an end the launcher could not record leaves the transfer in place and settles nothing");

            // ---- a restored run: the summary on disk carries the result, the exit code was not observed
            string d6 = Path.Combine(root, "s0t-orphan");
            AutopilotRun.Session o = RtGateSession(d6, true, 50);
            DelegatedRoute.StartGate(d6, o);
            AutopilotRun.Session orphan = o.Snapshot();
            orphan.Orphan = true; orphan.Finished = true; orphan.ExitCode = -1; orphan.Outcome = null;
            Check(AutopilotRun.SettleTransfer(d6, orphan, false, true) == "TRANSFER_RUN_UNRESOLVED" && RtTransferRun(d6) == o.RunId, "E6 a restored run without a readable summary leaves the transfer in place");
            orphan.Outcome = ParseSummary(RtDefer(), 4);
            Check(AutopilotRun.SettleTransfer(d6, orphan, false, true) == "TRANSFER_RUN_UNRESOLVED" && RtTransferRun(d6) == o.RunId && !File.Exists(AutopilotRun.ContinuationPath(d6)),
                  "K2 a restored run whose summary file is absent has no end either: unresolved, the transfer stays and no binding is written");
            File.SetLastWriteTimeUtc(RtSummaryFile(d6, o.RunId, RtDefer()), o.StartedUtc.AddSeconds(50));   // review S0-4 K2: the run ended 50 seconds after it began
            Check(AutopilotRun.SettleTransfer(d6, orphan, false, true) == null && RtTransferRun(d6) == null && ReadBudgetFixture(d6, "target", "downloads", out got) == null && IsAll(got, 1, 20, 300, 4000, 0, 0, 0, 50),
                  "E6 a restored run with a retryable DEFER summary carries its spending");
            AutopilotRun.Session o2 = RtGateSession(d6, true);
            DelegatedRoute.StartGate(d6, o2);
            AutopilotRun.Session orphan2 = o2.Snapshot();
            orphan2.Orphan = true; orphan2.Finished = true; orphan2.ExitCode = -1; orphan2.Outcome = ParseSummary(SeriesSummaryJson("REFUSED", "STOPPED", 3, "STOPPED"), 3);
            Check(AutopilotRun.SettleTransfer(d6, orphan2, false, true) == null && RtTransferRun(d6) == null && !File.Exists(AutopilotRun.ContinuationPath(d6)), "E6 a restored run that ended in any other way drops the budget");

            // ---- a transfer that names another run, or cannot be trusted, is never read as nothing
            string d7 = Path.Combine(root, "s0t-other");
            AutopilotRun.Session x = RtGateSession(d7, true);
            DelegatedRoute.StartGate(d7, x);
            AutopilotRun.Session stranger = RtGateSession(d7, true);
            Check(AutopilotRun.SettleTransfer(d7, RtEnded(stranger, 4, RtDefer()), false, true) == "TRANSFER_OTHER_RUN" && RtTransferRun(d7) == x.RunId, "E6 the end of another run does not settle a transfer");
            string goodTransfer = File.ReadAllText(AutopilotRun.TransferPath(d7));
            foreach (string bad in new[] { "", "{", "[]", "null", goodTransfer.Replace("\"schema\"", "\"schemx\""), goodTransfer.Replace("modops.autopilot-transfer.v2", "modops.autopilot-transfer.v0"),
                goodTransfer.Replace("\"run_id\"", "\"extra\":1,\"run_id\""), goodTransfer.Replace(x.RunId, "run-1"), goodTransfer.Replace("\"target\":" + DelegatedRoute.Canon(BudgetInput("target")), "\"target\":\"\""),
                goodTransfer.Replace("\"started_utc\":\"" + x.StartedUtc.ToString("o", CultureInfo.InvariantCulture) + "\"", "\"started_utc\":\"yesterday\""),
                goodTransfer.Replace("\"attempts\":0,", ""), goodTransfer.Replace("\"stage_seconds\":0", "\"stage_seconds\":-1"), goodTransfer.Replace("\"stage_seconds\":0", "\"stage_seconds\":0,\"surprise\":1") })
            {
                File.WriteAllText(AutopilotRun.TransferPath(d7), bad, new UTF8Encoding(false));
                AutopilotRun.Session next = RtGateSession(d7, true);
                Check(DelegatedRoute.StartGate(d7, next) == "TRANSFER_INVALID" && AutopilotRun.SettleTransfer(d7, null, false, true) == "TRANSFER_INVALID" && !Directory.Exists(next.RunDir) && !File.Exists(AutopilotRun.ContinuationPath(d7)),
                      "E6 a damaged transfer refuses every start and settles nothing: " + (bad.Length > 40 ? bad.Substring(0, 40) : bad));
            }
            File.Delete(AutopilotRun.TransferPath(d7));
            Directory.CreateDirectory(AutopilotRun.TransferPath(d7));
            Check(DelegatedRoute.StartGate(d7, RtGateSession(d7, true)) == "TRANSFER_UNREADABLE", "E6 a transfer that is not a plain file refuses the start");
            Directory.Delete(AutopilotRun.TransferPath(d7));
            Check(AutopilotRun.ClearTransfer(d7) && AutopilotRun.ClearTransfer(d7), "E6 clearing an absent transfer succeeds");

            // ---- the start that cannot write its transfer does not start; one that does not dispatch releases the transfer and the binding is still there
            string d8 = Path.Combine(root, "s0t-unwritten");
            Directory.CreateDirectory(Path.Combine(d8, "autopilot"));
            Directory.CreateDirectory(AutopilotRun.TransferPath(d8) + ".tmp");   // the temporary file of the atomic write cannot be created
            AutopilotRun.Session blocked = RtGateSession(d8, true);
            Check(DelegatedRoute.StartGate(d8, blocked) == "TRANSFER_UNWRITTEN" && !File.Exists(AutopilotRun.TransferPath(d8)), "E6 a start that cannot write its transfer is refused");
            string d9 = Path.Combine(root, "s0t-release");
            WriteBudgetFixture(d9, "target", "downloads", runA, all);
            AutopilotRun.Session r1 = RtGateSession(d9, true);
            DelegatedRoute.StartGate(d9, r1);
            Check(AutopilotRun.ClearTransfer(d9) && ReadBudgetFixture(d9, "target", "downloads", out got) == null && IsAll(got, 11, 22, 33, 44, 55, 66, 77, 88),
                  "E6 a start that did not dispatch releases its transfer and leaves the carried binding as it was");
            AutopilotRun.Session r2 = RtGateSession(d9, true);
            Check(DelegatedRoute.StartGate(d9, r2) == null && IsAll(r2.SeriesSpent, 11, 22, 33, 44, 55, 66, 77, 88), "E6 and the next start carries it again, not a budget of zero");

            // ---- a binding for other inputs carries nothing into this run and is replaced or dropped when this run ends
            string d10 = Path.Combine(root, "s0t-foreign");
            WriteBudgetFixture(d10, "other-target", "downloads", runA, all);
            AutopilotRun.Session f = RtGateSession(d10, true);
            Check(DelegatedRoute.StartGate(d10, f) == null && IsAll(f.SeriesSpent, 0, 0, 0, 0, 0, 0, 0, 0) && RtTransferRun(d10) == f.RunId, "E6 a binding for other inputs carries nothing: the baseline is zero");
            string d10b = Path.Combine(root, "s0t-foreign-downloads");
            WriteBudgetFixture(d10b, "target", "other-downloads", runA, all);
            AutopilotRun.Session fb = RtGateSession(d10b, true);
            Check(DelegatedRoute.StartGate(d10b, fb) == null && IsAll(fb.SeriesSpent, 0, 0, 0, 0, 0, 0, 0, 0) && RtTransferRun(d10b) == fb.RunId, "K1 a binding for other downloads carries nothing either: the baseline is zero");

            // ---- the other starts: an observed run carries no budget, so an unsettled transfer neither blocks it nor is touched by it
            string d11 = Path.Combine(root, "s0t-observed");
            AutopilotRun.Session m1 = RtGateSession(d11, true);
            DelegatedRoute.StartGate(d11, m1);
            string before = File.ReadAllText(AutopilotRun.TransferPath(d11));
            AutopilotRun.Session obs = RtGateSession(d11, false);
            Check(DelegatedRoute.StartGate(d11, obs) == "TRANSFER_RUN_UNRESOLVED" && File.ReadAllText(AutopilotRun.TransferPath(d11)) == before && obs.SeriesSpent == null && !Directory.Exists(obs.RunDir),
                  "H2 an observed start is refused while an earlier run's handoff is unresolved, and writes nothing");
            AutopilotRun.Session routeRun = RtGateSession(d11, true);
            routeRun.StartedBy = AutopilotRun.RouteStart;
            Check(DelegatedRoute.StartGate(d11, routeRun) == "TRANSFER_RUN_UNRESOLVED" && File.ReadAllText(AutopilotRun.TransferPath(d11)) == before && !Directory.Exists(routeRun.RunDir),
                  "H2 a start that is not the owner's click is refused the same way, and writes nothing");
            string d11b = Path.Combine(root, "s0t-observed-clean");
            AutopilotRun.Session obsClean = RtGateSession(d11b, false);
            AutopilotRun.Session routeClean = RtGateSession(d11b, true);
            routeClean.StartedBy = AutopilotRun.RouteStart;
            Check(DelegatedRoute.StartGate(d11b, obsClean) == null && DelegatedRoute.StartGate(d11b, routeClean) == null && !File.Exists(AutopilotRun.TransferPath(d11b)) && obsClean.SeriesSpent == null,
                  "H2 control: with no unresolved handoff an observed start and a route start pass the gate and write no transfer (an observed run carries no budget)");

            // ---- a drop that cannot remove the binding leaves the transfer in place: the budget is never forgotten half way
            string d13 = Path.Combine(root, "s0t-undeletable");
            AutopilotRun.Session u13 = RtGateSession(d13, true);
            DelegatedRoute.StartGate(d13, u13);
            Directory.CreateDirectory(Path.Combine(AutopilotRun.ContinuationPath(d13), "keep"));   // a folder with content where the binding file belongs: it cannot be deleted
            Check(AutopilotRun.SettleTransfer(d13, RtEnded(u13, 4, RtDefer()), true, true) == "CONTINUATION_UNCLEARED" && RtTransferRun(d13) == u13.RunId,
                  "E6 a drop that cannot remove the binding leaves the transfer in place");
            AutopilotRun.Session next13 = RtGateSession(d13, true);
            Check(DelegatedRoute.StartGate(d13, next13) != null && RtTransferRun(d13) == u13.RunId, "E6 and the next start refuses; it does not start from a budget of zero");

            // ---- H2 sequence 1: a live run that exits with no readable summary has an unknown result. The budget is kept (never a budget of zero) and every start is refused
            string d14 = Path.Combine(root, "s0t-unknown-live");
            WriteBudgetFixture(d14, "target", "downloads", runA, all);
            AutopilotRun.Session u14 = RtGateSession(d14, true);
            DelegatedRoute.StartGate(d14, u14);
            AutopilotRun.Session ended14 = u14.Snapshot();
            ended14.Finished = true; ended14.ExitCode = 1; ended14.Outcome = null;
            Check(AutopilotRun.SettleEnd(d14, ended14, false, true) == "TRANSFER_RUN_UNRESOLVED" && RtTransferRun(d14) == u14.RunId && File.Exists(AutopilotRun.ContinuationPath(d14)),
                  "H2 a live run with no readable result keeps the transfer and the carried binding");
            ended14.ExitCode = 4;
            RtSummaryFile(d14, u14.RunId, "{\"not\":\"a summary\"}");
            Check(AutopilotRun.SettleEnd(d14, ended14, false, true) == "TRANSFER_RUN_UNRESOLVED" && RtTransferRun(d14) == u14.RunId, "H2 a malformed summary is no result either, even with the exit code of a deferral");
            foreach (bool click in new[] { true, false })
            {
                AutopilotRun.Session blocked14 = RtGateSession(d14, click);
                Check(DelegatedRoute.StartGate(d14, blocked14) == "TRANSFER_RUN_UNRESOLVED" && RtTransferRun(d14) == u14.RunId && !Directory.Exists(blocked14.RunDir) && IsAll(blocked14.SeriesSpent == null ? AutopilotRun.Spend.Zero : blocked14.SeriesSpent, 0, 0, 0, 0, 0, 0, 0, 0),
                      "H2 and the next " + (click ? "click" : "observed") + " start is refused: the unresolved run is not a series of zero");
            }
            Check(AutopilotRun.ClearContinuation(d14) && AutopilotRun.ClearTransfer(d14), "H2 the owner's Cancel series resolves it");
            AutopilotRun.Session after14 = RtGateSession(d14, true);
            Check(DelegatedRoute.StartGate(d14, after14) == null && IsAll(after14.SeriesSpent, 0, 0, 0, 0, 0, 0, 0, 0), "H2 and only then does the next start begin a new series");
            // a summary that arrives later (a restart, the child's late write) settles the very same transfer from its own result
            string d15 = Path.Combine(root, "s0t-late-summary");
            AutopilotRun.Session u15 = RtGateSession(d15, true, 60);
            DelegatedRoute.StartGate(d15, u15);
            AutopilotRun.Session ended15 = u15.Snapshot();
            ended15.Finished = true; ended15.ExitCode = 4; ended15.Outcome = null;
            Check(AutopilotRun.SettleEnd(d15, ended15, false, true) == "TRANSFER_RUN_UNRESOLVED", "H2 no summary yet: unresolved");
            RtSummaryFile(d15, u15.RunId, RtDefer());
            AutopilotRun.Session next15 = RtGateSession(d15, true);
            Check(DelegatedRoute.StartGate(d15, next15) == null && Is(next15.SeriesSpent, 1, 20, 300, 4000) && next15.SeriesSpent.StageSeconds >= 60, "H2 the summary that arrives later settles the same transfer and its spending is carried");

            // ---- H2 sequence 2: a launcher-state failure ends the in-memory series object but is not the owner's cancel. The host passes the owner's explicit end on its own
            string d16 = Path.Combine(root, "s0t-state-failure");
            WriteBudgetFixture(d16, "target", "downloads", runA, all);
            AutopilotRun.Session u16 = RtGateSession(d16, true);
            DelegatedRoute.StartGate(d16, u16);
            Check(AutopilotRun.SettleEnd(d16, RtEnded(u16, 4, RtDefer()), false, false) == "TRANSFER_END_UNRECORDED" && RtTransferRun(d16) == u16.RunId && File.Exists(AutopilotRun.ContinuationPath(d16)),
                  "H2 the state of the end could not be saved and the owner cancelled nothing: the transfer and the binding stay (TRANSFER_END_UNRECORDED), they are not dropped as a cancel");
            AutopilotRun.Session blocked16 = RtGateSession(d16, true);
            Check(DelegatedRoute.StartGate(d16, blocked16) == "TRANSFER_RUN_UNRESOLVED" && RtTransferRun(d16) == u16.RunId, "H2 the next start is refused while the run has no readable summary of its own");
            RtSummaryFile(d16, u16.RunId, RtDefer());
            AutopilotRun.Session carried16 = RtGateSession(d16, true);
            Check(DelegatedRoute.StartGate(d16, carried16) == null && Is(carried16.SeriesSpent, 12, 42, 333, 4044), "H2 once the summary is there the same transfer settles and the earlier budget plus this run's spending is carried, not lost");
            string d17 = Path.Combine(root, "s0t-owner-cancel");
            AutopilotRun.Session u17 = RtGateSession(d17, true);
            DelegatedRoute.StartGate(d17, u17);
            Check(AutopilotRun.SettleEnd(d17, RtEnded(u17, 4, RtDefer()), true, false) == null && RtTransferRun(d17) == null && !File.Exists(AutopilotRun.ContinuationPath(d17)),
                  "H2 an explicit owner Cancel or Stop drops the budget even when the state could not be saved");
            string d18 = Path.Combine(root, "s0t-owner-stop-entry");
            AutopilotRun.Session u18 = RtGateSession(d18, true);
            DelegatedRoute.StartGate(d18, u18);
            AutopilotRun.RequestStop(d18);
            Check(AutopilotRun.SettleEnd(d18, RtEnded(u18, 4, RtDefer()), false, true) == null && RtTransferRun(d18) == null && !File.Exists(AutopilotRun.ContinuationPath(d18)),
                  "H2 a Stop entry that is still pending is the owner's end too");

            // ---- review S0-4 K2: a settlement is idempotent, and the end of a run is one durable value (the write time of its own summary) for a live and for a restored member
            string d19 = Path.Combine(root, "s0t-replay");
            AutopilotRun.Session u19 = RtGateSession(d19, true, 120);
            DelegatedRoute.StartGate(d19, u19);
            string summary19 = RtSummaryFile(d19, u19.RunId, RtDefer());
            File.SetLastWriteTimeUtc(summary19, u19.StartedUtc.AddSeconds(90));
            AutopilotRun.Spend first19;
            byte[] bytes19;
            using (FileStream hold = new FileStream(AutopilotRun.TransferPath(d19), FileMode.Open, FileAccess.Read, FileShare.Read))   // the transfer cannot be removed while this handle is open
            {
                Check(AutopilotRun.SettleTransfer(d19, RtEnded(u19, 4, RtDefer()), false, true, u19.StartedUtc.AddSeconds(300)) == "TRANSFER_UNCLEARED" && RtTransferRun(d19) == u19.RunId,
                      "K2 the live settlement wrote the binding but could not remove the transfer");
                Check(ReadBudgetFixture(d19, "target", "downloads", out first19) == null && first19 != null && IsAll(first19, 1, 20, 300, 4000, 0, 0, 0, 90),
                      "K2 the binding holds the 90 seconds up to the write of the run's summary: not the 300 of the observation, not the 120 since the run began (" + (first19 == null ? "none" : first19.StageSeconds.ToString()) + ")");
                bytes19 = File.ReadAllBytes(AutopilotRun.ContinuationPath(d19));
                foreach (int secondsAfterStart in new[] { 5000, 10, 90, 300 })
                {
                    DateTime observed = u19.StartedUtc.AddSeconds(secondsAfterStart);
                    Check(AutopilotRun.SettleTransfer(d19, RtEnded(u19, 4, RtDefer()), false, true, observed) == "TRANSFER_UNCLEARED" && AutopilotRun.SettleTransfer(d19, null, false, true, observed) == "TRANSFER_UNCLEARED" &&
                          SameBytes(File.ReadAllBytes(AutopilotRun.ContinuationPath(d19)), bytes19) && RtTransferRun(d19) == u19.RunId,
                          "K2 a live and a restored replay observed " + secondsAfterStart + " seconds after the start keep the persisted binding byte for byte and only retry the removal");
                }
                File.SetLastWriteTimeUtc(summary19, u19.StartedUtc.AddSeconds(600));
                Check(AutopilotRun.SettleTransfer(d19, null, false, true, u19.StartedUtc.AddSeconds(5000)) == "TRANSFER_UNCLEARED" && SameBytes(File.ReadAllBytes(AutopilotRun.ContinuationPath(d19)), bytes19),
                      "K2 a replay that finds a later write time on the summary keeps the persisted binding");
                File.SetLastWriteTimeUtc(summary19, u19.StartedUtc.AddSeconds(5));
                Check(AutopilotRun.SettleTransfer(d19, null, false, true, u19.StartedUtc.AddSeconds(5000)) == "TRANSFER_UNCLEARED" && SameBytes(File.ReadAllBytes(AutopilotRun.ContinuationPath(d19)), bytes19),
                      "K2 and a replay that finds an earlier write time keeps it too");
            }
            AutopilotRun.Session replay19 = RtGateSession(d19, true);
            AutopilotRun.Spend again19;
            Check(DelegatedRoute.StartGate(d19, replay19) == null && ReadBudgetFixture(d19, "target", "downloads", out again19) == null && again19 != null && IsAll(again19, 1, 20, 300, 4000, 0, 0, 0, 90) &&
                  SameBytes(File.ReadAllBytes(AutopilotRun.ContinuationPath(d19)), bytes19) && IsAll(replay19.SeriesSpent, 1, 20, 300, 4000, 0, 0, 0, 90) && RtTransferRun(d19) == replay19.RunId,
                  "K2 once the transfer can be removed the next start ends the settlement from the same binding: byte for byte, 90 seconds carried; the transfer is then the new run's");
            // one end value, whichever route settles it and whenever it is observed (the summary was written 90 seconds after the start)
            foreach (bool live in new[] { true, false })
            {
                string dl = Path.Combine(root, "s0t-same-end-" + (live ? "live" : "restored"));
                AutopilotRun.Session ul = RtGateSession(dl, true, 400);
                DelegatedRoute.StartGate(dl, ul);
                File.SetLastWriteTimeUtc(RtSummaryFile(dl, ul.RunId, RtDefer()), ul.StartedUtc.AddSeconds(90));
                Check(AutopilotRun.SettleTransfer(dl, live ? RtEnded(ul, 4, RtDefer()) : null, false, true, ul.StartedUtc.AddSeconds(live ? 350 : 3000)) == null && ReadBudgetFixture(dl, "target", "downloads", out got) == null &&
                      IsAll(got, 1, 20, 300, 4000, 0, 0, 0, 90) && RtTransferRun(dl) == null,
                      "K2 a " + (live ? "live" : "restored") + " member's end is the 90 seconds up to the write of its summary, whatever the time of the observation");
            }
            // Bound the end by observation, but refuse a timestamp before the run started.
            string d19c = Path.Combine(root, "s0t-end-observed");
            AutopilotRun.Session u19c = RtGateSession(d19c, true, 400);
            DelegatedRoute.StartGate(d19c, u19c);
            File.SetLastWriteTimeUtc(RtSummaryFile(d19c, u19c.RunId, RtDefer()), u19c.StartedUtc.AddSeconds(90));
            Check(AutopilotRun.SettleTransfer(d19c, null, false, true, u19c.StartedUtc.AddSeconds(30)) == null && ReadBudgetFixture(d19c, "target", "downloads", out got) == null && IsAll(got, 1, 20, 300, 4000, 0, 0, 0, 30),
                  "K2 a summary dated after the moment it is observed ends the run at that moment, not later");
            foreach (bool live in new[] { true, false })
            {
                string d19d = Path.Combine(root, "s0t-end-before-start-" + (live ? "live" : "restored"));
                AutopilotRun.Session u19d = RtGateSession(d19d, true, 400);
                DelegatedRoute.StartGate(d19d, u19d);
                byte[] transfer19d = File.ReadAllBytes(AutopilotRun.TransferPath(d19d));
                File.SetLastWriteTimeUtc(RtSummaryFile(d19d, u19d.RunId, RtDefer()), u19d.StartedUtc.AddSeconds(-50));
                Check(AutopilotRun.SettleTransfer(d19d, live ? RtEnded(u19d, 4, RtDefer()) : null, false, true, u19d.StartedUtc.AddSeconds(3000)) == "TRANSFER_ACCOUNTING" &&
                      SameBytes(transfer19d, File.ReadAllBytes(AutopilotRun.TransferPath(d19d))) && !File.Exists(AutopilotRun.ContinuationPath(d19d)),
                      "K2 a pre-start timestamp refuses " + (live ? "live" : "restored") + " settlement without changing the transfer or creating a continuation");
            }
            // a member without a summary file of its own has no end: unresolved, nothing written, the transfer stays (the production launcher reads the result from that very file)
            string d19e = Path.Combine(root, "s0t-end-no-summary");
            AutopilotRun.Session u19e = RtGateSession(d19e, true, 60);
            DelegatedRoute.StartGate(d19e, u19e);
            Check(AutopilotRun.SettleEnd(d19e, RtEnded(u19e, 4, RtDefer()), false, true) == "TRANSFER_RUN_UNRESOLVED" && RtTransferRun(d19e) == u19e.RunId && !File.Exists(AutopilotRun.ContinuationPath(d19e)),
                  "K2 a live member whose summary file is absent has no end: unresolved, no binding is written and the transfer stays");
            // a persisted binding of the same run with larger counters than the summary: kept exactly as it is
            string d20 = Path.Combine(root, "s0t-replay-larger");
            AutopilotRun.Session u20 = RtGateSession(d20, true, 30);
            DelegatedRoute.StartGate(d20, u20);
            RtSummaryFile(d20, u20.RunId, RtDefer());
            WriteBudgetFixture(d20, "target", "downloads", u20.RunId, new AutopilotRun.Spend(9, 99, 999, 9999, 7, 8, 9, 5000));
            byte[] bytes20 = File.ReadAllBytes(AutopilotRun.ContinuationPath(d20));
            Check(AutopilotRun.SettleTransfer(d20, null, false, true) == null && ReadBudgetFixture(d20, "target", "downloads", out got) == null && got.NetworkRequests == 9 && got.NetworkBytes == 99 && got.NexusRequests == 999 &&
                  got.DiskBytes == 9999 && got.DownloadBytes == 7 && got.Attempts == 8 && got.Exclusions == 9 && got.StageSeconds == 5000 && SameBytes(File.ReadAllBytes(AutopilotRun.ContinuationPath(d20)), bytes20) && RtTransferRun(d20) == null,
                  "K2 a binding of the same run with larger counters is kept byte for byte; the transfer is then removed");
            // a binding that is there but cannot be trusted stops the settlement instead of being overwritten
            string d21 = Path.Combine(root, "s0t-replay-damaged");
            AutopilotRun.Session u21 = RtGateSession(d21, true);
            DelegatedRoute.StartGate(d21, u21);
            RtSummaryFile(d21, u21.RunId, RtDefer());
            File.WriteAllText(AutopilotRun.ContinuationPath(d21), "{", new UTF8Encoding(false));
            Check(AutopilotRun.SettleTransfer(d21, null, false, true) == "CONTINUATION_INVALID" && RtTransferRun(d21) == u21.RunId && File.ReadAllText(AutopilotRun.ContinuationPath(d21)) == "{",
                  "H2 a damaged binding is reported, not overwritten, and the transfer stays");
            // K2: nothing of this run's binding is recomputed, so a binding of the same run with smaller counters is not raised either
            string d22 = Path.Combine(root, "s0t-replay-smaller");
            AutopilotRun.Session u22 = RtGateSession(d22, true, 30);
            DelegatedRoute.StartGate(d22, u22);
            RtSummaryFile(d22, u22.RunId, RtDefer());
            WriteBudgetFixture(d22, "target", "downloads", u22.RunId, new AutopilotRun.Spend(0, 0, 0, 0, 0, 0, 0, 1));
            byte[] bytes22 = File.ReadAllBytes(AutopilotRun.ContinuationPath(d22));
            Check(AutopilotRun.SettleTransfer(d22, null, false, true) == null && ReadBudgetFixture(d22, "target", "downloads", out got) == null && IsAll(got, 0, 0, 0, 0, 0, 0, 0, 1) &&
                  SameBytes(File.ReadAllBytes(AutopilotRun.ContinuationPath(d22)), bytes22) && RtTransferRun(d22) == null,
                  "K2 a persisted binding of the same run with smaller counters is neither lowered nor raised by a settlement: it stays as persisted");
            // and only a binding of THIS run counts as persisted: another run's binding, even with larger counters, is replaced like any earlier baseline
            string d23 = Path.Combine(root, "s0t-replay-other-run");
            AutopilotRun.Session u23 = RtGateSession(d23, true, 30);
            DelegatedRoute.StartGate(d23, u23);
            RtSummaryFile(d23, u23.RunId, RtDefer());
            WriteBudgetFixture(d23, "target", "downloads", runA, new AutopilotRun.Spend(9, 99, 999, 9999, 7, 8, 9, 5000));
            Check(AutopilotRun.SettleTransfer(d23, null, false, true) == null && ReadBudgetFixture(d23, "target", "downloads", out got) == null && Is(got, 1, 20, 300, 4000) && got.StageSeconds < 5000 &&
                  RtTransferRun(d23) == null, "H2 a binding that names another run is not this run's persisted value");

            // ---- review S0-4 K1: one validator for the continuation binding. A binding that is there with a null, non-string, empty or malformed identity (or a wrong schema, key set or
            // counter) is neither this run's nor another run's: a settlement does not repair it, both files are kept and every later start is refused
            string k1Spent = "{\"network_requests\":9,\"network_bytes\":99,\"nexus_requests\":999,\"disk_bytes\":9999,\"download_bytes\":7,\"attempts\":8,\"exclusions\":9,\"stage_seconds\":5000}";
            Func<string, string, string, string, string> k1Binding = delegate(string schema, string target, string downloads, string run)
            { return "{\"schema\":" + schema + ",\"target\":" + target + ",\"downloads\":" + downloads + ",\"series_run_id\":" + run + ",\"last_run_id\":" + run + ",\"last_trial_id\":\"Synthetic-prior\",\"last_terminal\":\"NOT_QUALIFIED\",\"evidence_sha256\":\"" + new string('a', 64) + "\",\"ledger\":null,\"handoff_sha256\":null,\"spent\":" + k1Spent + "}"; };
            // every case is a text with the placeholder @RUN@ for the run whose settlement it meets: the identity under test is the only thing wrong with the document
            string okSchema = "\"modops.autopilot-continuation.v2\"", okTarget = DelegatedRoute.Canon(BudgetInput("target")), okDownloads = DelegatedRoute.Canon(BudgetInput("downloads")), okRun = "\"@RUN@\"";
            List<string> k1Labels = new List<string>(), k1Texts = new List<string>();
            foreach (string field in new[] { "schema", "target", "downloads", "run_id" })
            {
                List<string> k1Bad = new List<string> { "null", "5", "true", "\"\"", "[\"x\"]", "{}" };
                if (field == "schema") { k1Bad.Add("\"modops.autopilot-continuation.v0\""); }
                if (field == "run_id") { k1Bad.Add("\"run-1\""); k1Bad.Add("\"run-20261024T101010123Z-ABCDEF12\""); k1Bad.Add("\"run-20261024T101010123Z-abcdef12x\""); }
                foreach (string bad in k1Bad)
                {
                    k1Labels.Add(field + " = " + bad);
                    k1Texts.Add(k1Binding(field == "schema" ? bad : okSchema, field == "target" ? bad : okTarget, field == "downloads" ? bad : okDownloads, field == "run_id" ? bad : okRun));
                }
            }
            string k1Ok = k1Binding(okSchema, okTarget, okDownloads, okRun);
            k1Labels.Add("an unknown extra key"); k1Texts.Add(k1Ok.Replace("\"spent\":", "\"extra\":1,\"spent\":"));
            k1Labels.Add("no target key"); k1Texts.Add(k1Ok.Replace("\"target\":" + okTarget + ",", ""));
            k1Labels.Add("no run_id key"); k1Texts.Add(k1Ok.Replace("\"last_run_id\":\"@RUN@\",", ""));
            k1Labels.Add("seven counters"); k1Texts.Add(k1Ok.Replace("\"attempts\":8,", ""));
            k1Labels.Add("a negative counter"); k1Texts.Add(k1Ok.Replace("\"stage_seconds\":5000", "\"stage_seconds\":-1"));
            k1Labels.Add("a fractional counter"); k1Texts.Add(k1Ok.Replace("\"stage_seconds\":5000", "\"stage_seconds\":5.5"));
            k1Labels.Add("spent that is not an object"); k1Texts.Add(k1Ok.Replace(k1Spent, "5"));
            foreach (string other in new[] { "", "[]", "null", "{", "\"text\"" }) { k1Labels.Add("the document [" + other + "]"); k1Texts.Add(other); }
            Check(k1Texts.Count == 40 && k1Labels.Count == 40, "K1 the table holds the 28 identity cases (7 schema, 6 target, 6 downloads, 9 run id) and the 12 shape cases (" + k1Texts.Count + ")");
            for (int k1i = 0; k1i < k1Texts.Count; k1i++)
            {
                string dk = Path.Combine(root, "s0t-k1-" + (k1i + 1));
                AutopilotRun.Session uk = RtGateSession(dk, true, 30);
                DelegatedRoute.StartGate(dk, uk);
                RtSummaryFile(dk, uk.RunId, RtDefer());
                File.WriteAllText(AutopilotRun.ContinuationPath(dk), k1Texts[k1i].Replace("@RUN@", uk.RunId), new UTF8Encoding(false));
                byte[] k1Binding0 = File.ReadAllBytes(AutopilotRun.ContinuationPath(dk)), k1Transfer0 = File.ReadAllBytes(AutopilotRun.TransferPath(dk));
                string viaEnd = AutopilotRun.SettleEnd(dk, RtEnded(uk, 4, RtDefer()), false, true);
                string viaRestart = AutopilotRun.SettleTransfer(dk, null, false, true);
                AutopilotRun.Session nextk = RtGateSession(dk, true);
                string viaGate = DelegatedRoute.StartGate(dk, nextk);
                AutopilotRun.Spend ofRun, carriedK;
                string viaOfRun = AutopilotRun.ReadContinuationOfRun(dk, uk.RunId, out ofRun), viaCarried = ReadBudgetFixture(dk, "target", "downloads", out carriedK);
                Check(viaEnd == "CONTINUATION_INVALID" && viaRestart == "CONTINUATION_INVALID" && viaGate == "CONTINUATION_INVALID" && viaOfRun == "CONTINUATION_INVALID" && viaCarried == "CONTINUATION_INVALID" && ofRun == null && carriedK == null &&
                      SameBytes(File.ReadAllBytes(AutopilotRun.ContinuationPath(dk)), k1Binding0) && SameBytes(File.ReadAllBytes(AutopilotRun.TransferPath(dk)), k1Transfer0) && RtTransferRun(dk) == uk.RunId && !Directory.Exists(nextk.RunDir),
                      "K1 a binding with " + k1Labels[k1i] + ": the live end, the restart settlement, the next start and both readers refuse it (" + viaEnd + "," + viaRestart + "," + viaGate + "," + viaOfRun + "," + viaCarried + "); both files are as they were");
                // with no transfer to settle the next start reads the binding itself and refuses it with the same code, writing nothing of its own
                AutopilotRun.Session lone = RtGateSession(dk, true);
                Check(AutopilotRun.ClearTransfer(dk) && DelegatedRoute.StartGate(dk, lone) == "CONTINUATION_INVALID" && RtTransferRun(dk) == null && !Directory.Exists(lone.RunDir) && SameBytes(File.ReadAllBytes(AutopilotRun.ContinuationPath(dk)), k1Binding0),
                      "K1 a binding with " + k1Labels[k1i] + " also refuses the start that has no transfer to settle, and writes nothing");
            }
            // control: the same shape with a well-formed identity of another run is settled like any earlier baseline
            string dkc = Path.Combine(root, "s0t-k1-control");
            AutopilotRun.Session ukc = RtGateSession(dkc, true, 30);
            DelegatedRoute.StartGate(dkc, ukc);
            RtSummaryFile(dkc, ukc.RunId, RtDefer());
            File.WriteAllText(AutopilotRun.ContinuationPath(dkc), k1Binding(okSchema, okTarget, okDownloads, "\"" + runA + "\""), new UTF8Encoding(false));
            Check(AutopilotRun.SettleEnd(dkc, RtEnded(ukc, 4, RtDefer()), false, true) == null && RtTransferRun(dkc) == null && ReadBudgetFixture(dkc, "target", "downloads", out got) == null && Is(got, 1, 20, 300, 4000) &&
                  Json.Str(Json.ParseStrictObject(File.ReadAllBytes(AutopilotRun.ContinuationPath(dkc)), 4096, 4, 64), "last_run_id") == ukc.RunId,
                  "K1 control: a well-formed binding of another run is replaced by this run's settlement");

            // ---- review S0-5 L1: an automatic end that is not the owner's explicit Stop or Cancel validates the binding before it drops it. A run that ends in any way but a retryable DEFER
            // drops the carried budget; a binding that is there and cannot be trusted is not silently deleted (the next start would begin at zero): CONTINUATION_INVALID, both files kept
            string l1Stopped = SeriesSummaryJson("REFUSED", "STOPPED", 3, "STOPPED");
            for (int l1i = 0; l1i < k1Texts.Count; l1i++)
            {
                string dl1 = Path.Combine(root, "s0t-l1-" + (l1i + 1));
                AutopilotRun.Session ul1 = RtGateSession(dl1, true, 30);
                DelegatedRoute.StartGate(dl1, ul1);
                RtSummaryFile(dl1, ul1.RunId, l1Stopped);
                File.WriteAllText(AutopilotRun.ContinuationPath(dl1), k1Texts[l1i].Replace("@RUN@", ul1.RunId), new UTF8Encoding(false));
                byte[] l1Binding0 = File.ReadAllBytes(AutopilotRun.ContinuationPath(dl1)), l1Transfer0 = File.ReadAllBytes(AutopilotRun.TransferPath(dl1));
                string l1Live = AutopilotRun.SettleEnd(dl1, RtEnded(ul1, 3, l1Stopped), false, true);          // a live member with a non-retryable summary
                string l1Restored = AutopilotRun.SettleTransfer(dl1, null, false, true);                       // the same run settled after a restart, from its summary file
                AutopilotRun.Session l1Next = RtGateSession(dl1, true);
                string l1Gate = DelegatedRoute.StartGate(dl1, l1Next);
                Check(l1Live == "CONTINUATION_INVALID" && l1Restored == "CONTINUATION_INVALID" && l1Gate == "CONTINUATION_INVALID" &&
                      SameBytes(File.ReadAllBytes(AutopilotRun.ContinuationPath(dl1)), l1Binding0) && SameBytes(File.ReadAllBytes(AutopilotRun.TransferPath(dl1)), l1Transfer0) && RtTransferRun(dl1) == ul1.RunId && !Directory.Exists(l1Next.RunDir),
                      "L1 a binding with " + k1Labels[l1i] + " is not dropped by a non-retryable end: the live end, the restart settlement and the next start refuse it (" + l1Live + "," + l1Restored + "," + l1Gate + "); both files are as they were");
                // the owner's explicit Stop or Cancel keeps its behaviour: it drops whatever binding there is, and the transfer with it
                Check(AutopilotRun.SettleEnd(dl1, RtEnded(ul1, 3, l1Stopped), true, true) == null && !File.Exists(AutopilotRun.ContinuationPath(dl1)) && RtTransferRun(dl1) == null,
                      "L1 the owner's explicit end still drops a binding with " + k1Labels[l1i]);
            }
            // controls: a well-formed binding (of another run) and no binding at all are dropped by a non-retryable end, as before
            string dl1c = Path.Combine(root, "s0t-l1-control");
            WriteBudgetFixture(dl1c, "target", "downloads", runA, all);
            AutopilotRun.Session ul1c = RtGateSession(dl1c, true, 30);
            DelegatedRoute.StartGate(dl1c, ul1c);
            RtSummaryFile(dl1c, ul1c.RunId, l1Stopped);
            Check(AutopilotRun.SettleEnd(dl1c, RtEnded(ul1c, 3, l1Stopped), false, true) == null && !File.Exists(AutopilotRun.ContinuationPath(dl1c)) && RtTransferRun(dl1c) == null,
                  "L1 control: a well-formed binding is dropped by a non-retryable live end");
            string dl1d = Path.Combine(root, "s0t-l1-control-restored");
            WriteBudgetFixture(dl1d, "target", "downloads", runA, all);
            AutopilotRun.Session ul1d = RtGateSession(dl1d, true, 30);
            DelegatedRoute.StartGate(dl1d, ul1d);
            RtSummaryFile(dl1d, ul1d.RunId, l1Stopped);
            Check(AutopilotRun.SettleTransfer(dl1d, null, false, true) == null && !File.Exists(AutopilotRun.ContinuationPath(dl1d)) && RtTransferRun(dl1d) == null,
                  "L1 control: a well-formed binding is dropped by a non-retryable restored end");
            string dl1e = Path.Combine(root, "s0t-l1-control-absent");
            AutopilotRun.Session ul1e = RtGateSession(dl1e, true, 30);
            DelegatedRoute.StartGate(dl1e, ul1e);
            RtSummaryFile(dl1e, ul1e.RunId, l1Stopped);
            Check(AutopilotRun.SettleEnd(dl1e, RtEnded(ul1e, 3, l1Stopped), false, true) == null && !File.Exists(AutopilotRun.ContinuationPath(dl1e)) && RtTransferRun(dl1e) == null,
                  "L1 control: with no binding a non-retryable end settles as before");
            string dl1f = Path.Combine(root, "s0t-l1-folder");
            AutopilotRun.Session ul1f = RtGateSession(dl1f, true, 30);
            DelegatedRoute.StartGate(dl1f, ul1f);
            RtSummaryFile(dl1f, ul1f.RunId, l1Stopped);
            Directory.CreateDirectory(Path.Combine(AutopilotRun.ContinuationPath(dl1f), "keep"));   // a folder with content stands where the binding belongs
            Check(AutopilotRun.SettleEnd(dl1f, RtEnded(ul1f, 3, l1Stopped), false, true) == "CONTINUATION_UNREADABLE" && Directory.Exists(AutopilotRun.ContinuationPath(dl1f)) && RtTransferRun(dl1f) == ul1f.RunId,
                  "L1 a binding that is not a plain file is reported by a non-retryable end, never dropped, and the transfer stays");

            // ---- review S0-5 L2: the byte-identical replay applies only when the binding names the transfer's run, target and downloads. A binding of this run for other inputs is
            // CONTINUATION_INVALID, neither file changes, and the next start refuses (it would otherwise carry a budget of zero for the transfer's inputs)
            foreach (string l2Field in new[] { "target", "downloads" })
            {
                string dl2 = Path.Combine(root, "s0t-l2-" + l2Field);
                AutopilotRun.Session ul2 = RtGateSession(dl2, true, 30);
                DelegatedRoute.StartGate(dl2, ul2);
                RtSummaryFile(dl2, ul2.RunId, RtDefer());
                WriteBudgetFixture(dl2, l2Field == "target" ? "other-target" : "target", l2Field == "downloads" ? "other-downloads" : "downloads", ul2.RunId, new AutopilotRun.Spend(9, 99, 999, 9999, 7, 8, 9, 5000));
                byte[] l2Binding0 = File.ReadAllBytes(AutopilotRun.ContinuationPath(dl2)), l2Transfer0 = File.ReadAllBytes(AutopilotRun.TransferPath(dl2));
                string l2Live = AutopilotRun.SettleEnd(dl2, RtEnded(ul2, 4, RtDefer()), false, true);
                string l2Restored = AutopilotRun.SettleTransfer(dl2, null, false, true);
                AutopilotRun.Session l2Next = RtGateSession(dl2, true);
                string l2Gate = DelegatedRoute.StartGate(dl2, l2Next);
                Check(l2Live == "CONTINUATION_INVALID" && l2Restored == "CONTINUATION_INVALID" && l2Gate == "CONTINUATION_INVALID" &&
                      SameBytes(File.ReadAllBytes(AutopilotRun.ContinuationPath(dl2)), l2Binding0) && SameBytes(File.ReadAllBytes(AutopilotRun.TransferPath(dl2)), l2Transfer0) && RtTransferRun(dl2) == ul2.RunId && !Directory.Exists(l2Next.RunDir),
                      "L2 a binding of this run that names other " + l2Field + " is not this transfer's completed settlement: the live end, the restart settlement and the next start refuse it (" + l2Live + "," + l2Restored + "," + l2Gate + "); both files are as they were");
                // control: the same binding with the transfer's own inputs (the paths compare ignoring case, as ReadContinuation does) is the byte-identical replay
                string dl2c = Path.Combine(root, "s0t-l2-control-" + l2Field);
                AutopilotRun.Session ul2c = RtGateSession(dl2c, true, 30);
                DelegatedRoute.StartGate(dl2c, ul2c);
                RtSummaryFile(dl2c, ul2c.RunId, RtDefer());
                WriteBudgetFixture(dl2c, l2Field == "target" ? "TARGET" : "target", l2Field == "downloads" ? "DOWNLOADS" : "downloads", ul2c.RunId, new AutopilotRun.Spend(9, 99, 999, 9999, 7, 8, 9, 5000));
                byte[] l2cBinding0 = File.ReadAllBytes(AutopilotRun.ContinuationPath(dl2c));
                AutopilotRun.Session l2cNext = RtGateSession(dl2c, true);
                Check(AutopilotRun.SettleEnd(dl2c, RtEnded(ul2c, 4, RtDefer()), false, true) == null && RtTransferRun(dl2c) == null && SameBytes(File.ReadAllBytes(AutopilotRun.ContinuationPath(dl2c)), l2cBinding0) &&
                      DelegatedRoute.StartGate(dl2c, l2cNext) == null && IsAll(l2cNext.SeriesSpent, 9, 99, 999, 9999, 7, 8, 9, 5000),
                      "L2 control: a binding of this run with the transfer's " + l2Field + " (other case) is the byte-identical replay, and the next start carries it");
            }

            // ---- the same gate enforces the Stop history for every kind of start (E2), on a record that is not a press
            string d12 = Path.Combine(root, "s0t-stopstate");
            Directory.CreateDirectory(DelegatedRoute.PressesFolder(d12));
            File.WriteAllText(Path.Combine(DelegatedRoute.PressesFolder(d12), "stray.txt"), "x");
            AutopilotRun.Session g1 = RtGateSession(d12, true), g2 = RtGateSession(d12, false);
            Check(DelegatedRoute.StartGate(d12, g1) == "STOP_STATE" && DelegatedRoute.StartGate(d12, g2) == "STOP_STATE" && !File.Exists(AutopilotRun.TransferPath(d12)), "E2 a Stop history with a stray entry refuses a click start and an observed start alike");
        }

        // ---------------------------------------------------------------- review S0-3 H4: the launcher's Start and Restore, from the decision to the dispatch
        // DelegatedRoute.RunStart and RunRestore are the code MainForm.StartAutopilot and MainForm.RestoreInstance run. The host seam below counts everything that would touch a window,
        // the launcher state or a process; the folders are owned fixtures. What these tests cannot reach is named in RESULT-S0-R3.md (message boxes, the page, the launcher-state save,
        // the timers and RunModops itself: the job object, the child process and its readers). Whether the owner's programs run is decided by the child, not here.

        sealed class StartSeam
        {
            public readonly List<string> Events = new List<string>(), Logs = new List<string>();
            public bool Busy, Usable = true, DispatchOk = true, RecordedThrows;
            public string Args;
            public bool StartRecordAtDispatch, TransferAtDispatch, PreparedAtDispatch;
            public DelegatedRoute.StartHost Host(string data, AutopilotRun.Session s)
            {
                return new DelegatedRoute.StartHost {
                    Occupied = delegate { return Busy; },
                    TargetUsable = delegate(AutopilotRun.Session t) { Events.Add("target"); return Usable; },
                    Begin = delegate(AutopilotRun.Session t) { Events.Add("begin"); },
                    Recorded = delegate(AutopilotRun.Session t) { Events.Add("recorded"); if (RecordedThrows) { throw new IOException("the launcher state cannot be saved"); } },
                    Dispatch = delegate(string arguments) {
                        Events.Add("dispatch"); Args = arguments;
                        StartRecordAtDispatch = File.Exists(DelegatedRoute.StartPath(data, s.RunId)); TransferAtDispatch = File.Exists(AutopilotRun.TransferPath(data)); PreparedAtDispatch = s.SummaryAbsent;   // AutopilotRun.Prepare sets it after its freshness check
                        return DispatchOk;
                    },
                    Dispatched = delegate { Events.Add("dispatched"); },
                    NotDispatched = delegate { Events.Add("notdispatched"); },
                    Log = delegate(string line) { Logs.Add(line); },
                    ShowLog = delegate { Events.Add("showlog"); }
                };
            }
        }

        // nothing prepared, recorded or dispatched: no host call but the log lines, no run folder, no summary, no start record, no child record and no transfer
        static bool NothingHappened(string data, AutopilotRun.Session s, StartSeam seam)
        {
            foreach (string e in seam.Events) { if (e != "showlog") { return false; } }
            return !Directory.Exists(s.RunDir) && !s.SummaryAbsent && !File.Exists(s.SummaryPath) && RtFiles(DelegatedRoute.StartsFolder(data)) == 0 && seam.Args == null;
        }

        static void S0LaunchStart(string root)
        {
            // ---- control: a clean click start runs the whole path in order, and the dispatch sees the records written ahead of it
            string d1 = Path.Combine(root, "s0l-clean");
            AutopilotRun.Session s1 = RtGateSession(d1, true);
            StartSeam q1 = new StartSeam();
            bool ok1 = DelegatedRoute.RunStart(d1, Path.Combine(d1, "recovery"), s1, q1.Host(d1, s1));
            Check(ok1 && string.Join(",", q1.Events.ToArray()) == "begin,target,recorded,dispatch,dispatched" && q1.Args == AutopilotRun.Arguments(s1) && q1.StartRecordAtDispatch && q1.TransferAtDispatch && q1.PreparedAtDispatch &&
                  File.Exists(DelegatedRoute.StartPath(d1, s1.RunId)) && !File.Exists(DelegatedRoute.RunChildPath(d1, s1.RunId)),
                  "H4 a clean click start: begin, target, record, dispatch, in that order; the transfer, the preparation and the start record are there before the child is dispatched");

            // ---- every refusal ahead of the dispatch writes nothing and starts no child
            string[] cases = { "busy", "stop-pending", "stop-history", "unresolved-transfer", "unresolved-transfer-observed", "unresolved-transfer-route" };
            foreach (string name in cases)
            {
                string d = Path.Combine(root, "s0l-" + name);
                bool click = name != "unresolved-transfer-observed";
                if (name == "unresolved-transfer" || name == "unresolved-transfer-observed" || name == "unresolved-transfer-route")
                {
                    AutopilotRun.Session earlier = RtGateSession(d, true, 40);
                    DelegatedRoute.StartGate(d, earlier);   // an earlier click start whose run never left a result
                }
                if (name == "stop-pending") { AutopilotRun.RequestStop(d); }
                if (name == "stop-history") { Directory.CreateDirectory(DelegatedRoute.PressesFolder(d)); File.WriteAllText(Path.Combine(DelegatedRoute.PressesFolder(d), "stray.txt"), "x"); }
                AutopilotRun.Session s = RtGateSession(d, click);
                if (name == "unresolved-transfer-route") { s.StartedBy = AutopilotRun.RouteStart; }
                StartSeam q = new StartSeam { Busy = name == "busy" };
                string transferBefore = File.Exists(AutopilotRun.TransferPath(d)) ? File.ReadAllText(AutopilotRun.TransferPath(d)) : null;
                bool ok = DelegatedRoute.RunStart(d, Path.Combine(d, "recovery"), s, q.Host(d, s));
                Check(!ok && q.Args == null && q.Events.FindAll(delegate(string e) { return e != "showlog"; }).Count == 0 && !Directory.Exists(s.RunDir) && !s.SummaryAbsent && !File.Exists(s.SummaryPath) && !File.Exists(DelegatedRoute.StartPath(d, s.RunId)) &&
                      !File.Exists(DelegatedRoute.RunChildPath(d, s.RunId)) && (File.Exists(AutopilotRun.TransferPath(d)) ? File.ReadAllText(AutopilotRun.TransferPath(d)) : null) == transferBefore,
                      "H4 " + name + ": no preparation, no run folder, no start record, no child record, no dispatch and the transfer untouched");
            }

            // ---- a start that fails after the gate leaves a consistent state and releases only its own transfer
            string d2 = Path.Combine(root, "s0l-target");
            AutopilotRun.Session s2 = RtGateSession(d2, true);
            StartSeam q2 = new StartSeam { Usable = false };
            Check(!DelegatedRoute.RunStart(d2, Path.Combine(d2, "recovery"), s2, q2.Host(d2, s2)) && string.Join(",", q2.Events.ToArray()) == "begin,target,showlog" && q2.Args == null && !Directory.Exists(s2.RunDir) &&
                  RtFiles(DelegatedRoute.StartsFolder(d2)) == 0 && !File.Exists(AutopilotRun.TransferPath(d2)),
                  "H4 a target that is not an MO2 folder: nothing is prepared or recorded, no child is dispatched, and the transfer this start wrote is released");
            string d3 = Path.Combine(root, "s0l-refused");
            AutopilotRun.Session s3 = RtGateSession(d3, true);
            StartSeam q3 = new StartSeam { DispatchOk = false };
            Check(!DelegatedRoute.RunStart(d3, Path.Combine(d3, "recovery"), s3, q3.Host(d3, s3)) && string.Join(",", q3.Events.ToArray()) == "begin,target,recorded,dispatch,notdispatched" && File.Exists(DelegatedRoute.StartPath(d3, s3.RunId)) &&
                  File.Exists(DelegatedRoute.RunChildPath(d3, s3.RunId)) && File.ReadAllText(DelegatedRoute.RunChildPath(d3, s3.RunId)).Contains("\"started\":false") && !File.Exists(AutopilotRun.TransferPath(d3)),
                  "H4 a child that did not start: the start record stays, the child record says started false, the launcher state is undone and the transfer is released");
            string d4 = Path.Combine(root, "s0l-state");
            AutopilotRun.Session s4 = RtGateSession(d4, true);
            StartSeam q4 = new StartSeam { RecordedThrows = true };
            Check(!DelegatedRoute.RunStart(d4, Path.Combine(d4, "recovery"), s4, q4.Host(d4, s4)) && q4.Args == null && string.Join(",", q4.Events.ToArray()) == "begin,target,recorded,showlog" && File.Exists(DelegatedRoute.StartPath(d4, s4.RunId)) &&
                  File.Exists(DelegatedRoute.RunChildPath(d4, s4.RunId)) && File.ReadAllText(DelegatedRoute.RunChildPath(d4, s4.RunId)).Contains("\"started\":false") && !File.Exists(AutopilotRun.TransferPath(d4)),
                  "H4 a launcher state that cannot be saved ends the start before any dispatch, with started false recorded and the transfer released");

            // ---- an observed click start carries no budget and writes no transfer, and a clean one dispatches
            string d5 = Path.Combine(root, "s0l-observed");
            AutopilotRun.Session s5 = RtGateSession(d5, false);
            StartSeam q5 = new StartSeam();
            Check(DelegatedRoute.RunStart(d5, Path.Combine(d5, "recovery"), s5, q5.Host(d5, s5)) && string.Join(",", q5.Events.ToArray()) == "begin,target,recorded,dispatch,dispatched" && !File.Exists(AutopilotRun.TransferPath(d5)) &&
                  q5.Args == AutopilotRun.Arguments(s5) && q5.Args.EndsWith(" --observed-launch") && s5.AnchorBase != null && s1.AnchorBase == null,
                  "H4 a clean observed start dispatches with the observed flag, takes in its base for the anchor and writes no transfer (an owner's click start of a fresh trial takes no base)");
        }

        static string RsMarkerFolder(string root, string name, out LaunchRecovery.Marker marker)
        {
            string data = Path.Combine(root, "s0r-" + name);
            string runId = "run-20261024T000000000Z-aaaaaaaa";
            Directory.CreateDirectory(Path.Combine(data, "recovery"));
            Directory.CreateDirectory(Path.Combine(data, "runs", runId));
            marker = new LaunchRecovery.Marker { RunDir = Path.Combine(data, "runs", runId), RunId = runId };
            return data;
        }

        sealed class RestoreSeam
        {
            public readonly List<string> Events = new List<string>(), Logs = new List<string>();
            public bool Busy, Confirm = true, DispatchOk = true;
            public LaunchRecovery.Marker Marker;
            public string[] Protected = new string[0];
            public string Args, OutDir;
            public int IntentsAtDispatch = -1;
            public Action<string> OutTap, ErrTap;
            public Action<int> OnExit;
            public DelegatedRoute.RestoreEnd End;
            public DelegatedRoute.RestoreHost Host(string data)
            {
                return new DelegatedRoute.RestoreHost {
                    Occupied = delegate { return Busy; },
                    Marker = delegate { Events.Add("marker"); return Marker; },
                    ProtectedRoots = delegate { return Protected; },
                    Confirm = delegate(string runId, string outDir) { Events.Add("confirm"); OutDir = outDir; return Confirm; },
                    Dispatch = delegate(string arguments, Action<string> outTap, Action<string> errTap, Action<int> onExit, string childRecord) {
                        Events.Add("dispatch"); Args = arguments; OutTap = outTap; ErrTap = errTap; OnExit = onExit;
                        IntentsAtDispatch = Directory.Exists(DelegatedRoute.RestoresFolder(data)) ? Directory.GetFiles(DelegatedRoute.RestoresFolder(data), "*.intent.json").Length : 0;
                        return DispatchOk;
                    },
                    Finished = delegate(DelegatedRoute.RestoreEnd end) { Events.Add("finished"); End = end; },
                    Log = delegate(string line) { Logs.Add(line); },
                    ShowLog = delegate { Events.Add("showlog"); }
                };
            }
        }

        static int RsFiles(string data, string pattern)
        { string folder = DelegatedRoute.RestoresFolder(data); return Directory.Exists(folder) ? Directory.GetFiles(folder, pattern).Length : 0; }

        static void S0LaunchRestore(string root)
        {
            // ---- the refusals ahead of the dispatch: no intent, no child
            LaunchRecovery.Marker marker;
            string dBusy = RsMarkerFolder(root, "busy", out marker);
            RestoreSeam busy = new RestoreSeam { Busy = true, Marker = marker };
            Check(!DelegatedRoute.RunRestore(dBusy, Path.Combine(dBusy, "recovery"), busy.Host(dBusy)) && busy.Args == null && RsFiles(dBusy, "*") == 0 && busy.Events.FindAll(delegate(string e) { return e == "confirm" || e == "dispatch" || e == "marker"; }).Count == 0,
                  "H4 Restore while the launcher is busy: no marker read, no question, no intent, no child");
            string dNone = RsMarkerFolder(root, "nomarker", out marker);
            RestoreSeam none = new RestoreSeam { Marker = null };
            Check(!DelegatedRoute.RunRestore(dNone, Path.Combine(dNone, "recovery"), none.Host(dNone)) && none.Args == null && RsFiles(dNone, "*") == 0 && !none.Events.Contains("confirm"), "H4 Restore with no valid marker: no question, no intent, no child");
            string dProt = RsMarkerFolder(root, "protected", out marker);
            RestoreSeam prot = new RestoreSeam { Marker = marker, Protected = new[] { dProt } };
            Check(!DelegatedRoute.RunRestore(dProt, Path.Combine(dProt, "recovery"), prot.Host(dProt)) && prot.Args == null && RsFiles(dProt, "*") == 0 && !prot.Events.Contains("confirm") && prot.Logs.Count == 1,
                  "H4 an out folder inside a protected root is refused before the question: no intent, no child");
            string dNo = RsMarkerFolder(root, "declined", out marker);
            RestoreSeam no = new RestoreSeam { Marker = marker, Confirm = false };
            Check(!DelegatedRoute.RunRestore(dNo, Path.Combine(dNo, "recovery"), no.Host(dNo)) && no.Args == null && RsFiles(dNo, "*") == 0 && no.Events.Contains("confirm"), "H4 an owner who says No: no intent, no child");
            string dFile = RsMarkerFolder(root, "intent", out marker);
            Directory.CreateDirectory(Path.Combine(dFile, "delegation"));
            File.WriteAllText(DelegatedRoute.RestoresFolder(dFile), "a file where the folder of the Restore records belongs");
            RestoreSeam intent = new RestoreSeam { Marker = marker };
            Check(!DelegatedRoute.RunRestore(dFile, Path.Combine(dFile, "recovery"), intent.Host(dFile)) && intent.Args == null && intent.Events.Contains("showlog"), "H4 an intent that cannot be written starts no child");

            // ---- the dispatch: the intent is written first, the argv is the recovery command of exactly this run and out folder
            string dRun = RsMarkerFolder(root, "dispatch", out marker);
            RestoreSeam run = new RestoreSeam { Marker = marker };
            bool started = DelegatedRoute.RunRestore(dRun, Path.Combine(dRun, "recovery"), run.Host(dRun));
            Check(started && run.IntentsAtDispatch == 1 && run.Args == LaunchRecovery.Arguments(marker.RunDir, run.OutDir) && run.Args.StartsWith("autopilot --recover-launch ") && run.Events.IndexOf("confirm") < run.Events.IndexOf("dispatch") &&
                  RsFiles(dRun, "*.result.json") == 0, "H4 a Restore that is confirmed writes its intent, then dispatches exactly one recovery command for this run and out folder; no result exists yet");
            // ---- the child answers that the owner's programs run: a deferral, with no alarm and no block, and a result record that says so
            run.OutTap("DEFER: RUNTIME_RESTORE_DEFERRED; record: not written");
            run.OnExit(4);
            Check(run.End != null && run.End.Result.Kind == "DEFER" && run.End.Result.Code == "RUNTIME_RESTORE_DEFERRED" && !run.End.Alarm && !run.End.BlocksNewRuns && run.End.BlockKey == null && !run.End.ResultUnrecorded &&
                  run.End.Text.Contains(Lang.T("ap.restoreinstance.DEFER")) && RsFiles(dRun, "*.result.json") == 1 &&
                  File.ReadAllText(Directory.GetFiles(DelegatedRoute.RestoresFolder(dRun), "*.result.json")[0]).Contains("\"result\":\"DEFER\"") &&
                  File.ReadAllText(Directory.GetFiles(DelegatedRoute.RestoresFolder(dRun), "*.result.json")[0]).Contains("\"code\":\"RUNTIME_RESTORE_DEFERRED\""),
                  "H4 a deferral because the owner's programs run is shown as such: no alarm, new runs are not blocked, the record keeps result DEFER and the code");
            // ---- and a later Restore, started separately, is eligible: nothing the deferral left blocks it
            RestoreSeam later = new RestoreSeam { Marker = marker };
            Check(DelegatedRoute.RunRestore(dRun, Path.Combine(dRun, "recovery"), later.Host(dRun)) && later.Args != null && later.IntentsAtDispatch == 2, "H4 a later Restore after the activity ended is eligible: it asks, writes a second intent and dispatches again");
            later.OutTap("RECOVERED: RECOVERED; record: " + Path.Combine(dRun, "recovery", "x", "recovery-record.json"));
            later.OnExit(0);
            Check(later.End != null && later.End.Result.Recovered && !later.End.Alarm && !later.End.BlocksNewRuns && RsFiles(dRun, "*.result.json") == 2, "H4 and its RECOVERED result is no alarm and no block");

            // ---- the other deferral code of the child, and the results that do alarm or block
            string[][] results = {
                new[] { "DEFER: RECOVERY_OWNER_ACTIVE; record: not written", "4", "DEFER", "false", "false" },
                new[] { "HARD_STOP: FORMAL_SAVE_CHANGED; record: x", "1", "HARD_STOP", "true", "true" },
                new[] { "ROLLBACK_FAILED: RUNTIME_RESTORE_FAILED; record: x", "5", "ROLLBACK_FAILED", "true", "true" },
                new[] { "HARD_STOP: RUNTIME_RESTORE_BLOCKED; record: x", "1", "HARD_STOP", "false", "false" } };
            for (int i = 0; i < results.Length; i++)
            {
                string[] r = results[i];
                string dr = RsMarkerFolder(root, "result" + i.ToString(CultureInfo.InvariantCulture), out marker);
                RestoreSeam q = new RestoreSeam { Marker = marker };
                DelegatedRoute.RunRestore(dr, Path.Combine(dr, "recovery"), q.Host(dr));
                q.OutTap(r[0]);
                q.OnExit(int.Parse(r[1], CultureInfo.InvariantCulture));
                Check(q.End != null && q.End.Result.Kind == r[2] && q.End.Alarm == (r[3] == "true") && q.End.BlocksNewRuns == (r[4] == "true"),
                      "H4 the launcher's reading of '" + r[0] + "': kind " + r[2] + ", alarm " + r[3] + ", blocks new runs " + r[4]);
            }
            // a child output that is not a result is never read as a deferral or as success
            string dBad = RsMarkerFolder(root, "garbage", out marker);
            RestoreSeam bad = new RestoreSeam { Marker = marker };
            DelegatedRoute.RunRestore(dBad, Path.Combine(dBad, "recovery"), bad.Host(dBad));
            bad.OutTap("DEFER: RUNTIME_RESTORE_DEFERRED; record: x");
            bad.OnExit(0);
            Check(bad.End != null && bad.End.Result.Kind == "INVALID" && bad.End.Alarm && bad.End.BlocksNewRuns, "H4 a DEFER line with the exit of a success is INVALID: an alarm, never a deferral");
            // a result record that cannot be created is reported to the host, which then keeps new runs blocked
            string dUn = RsMarkerFolder(root, "unrecorded", out marker);
            RestoreSeam un = new RestoreSeam { Marker = marker };
            DelegatedRoute.RunRestore(dUn, Path.Combine(dUn, "recovery"), un.Host(dUn));
            string stemUn = Path.GetFileName(Directory.GetFiles(DelegatedRoute.RestoresFolder(dUn), "*.intent.json")[0]).Replace(".intent.json", "");
            Directory.CreateDirectory(Path.Combine(DelegatedRoute.RestoresFolder(dUn), stemUn + ".result.json"));   // a folder where the result record belongs
            un.OutTap("RECOVERED: RECOVERED; record: x");
            un.OnExit(0);
            Check(un.End != null && un.End.ResultUnrecorded && un.End.Result.Recovered, "H4 a result record that cannot be created is reported to the host (ResultUnrecorded), the result itself is still read");
            // ---- the child that could not be started
            string dRef = RsMarkerFolder(root, "refused", out marker);
            RestoreSeam refused = new RestoreSeam { Marker = marker, DispatchOk = false };
            Check(!DelegatedRoute.RunRestore(dRef, Path.Combine(dRef, "recovery"), refused.Host(dRef)) && RsFiles(dRef, "*.intent.json") == 1 && RsFiles(dRef, "*.result.json") == 1 &&
                  File.ReadAllText(Directory.GetFiles(DelegatedRoute.RestoresFolder(dRef), "*.result.json")[0]).Contains("\"code\":\"NOT_STARTED\""), "H4 a child that did not start leaves its intent and a NOT_STARTED result");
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
            // review S0-2 E1: the route never clears a Stop, so clear_stop re-arms nothing; only resume does (above). The Stop here is a run-bound press after the owner's Clear.
            RtTick();
            DelegatedRoute.RecordPress(cs.Env.Data, "clear");
            RtRunStop(cs.Env, 91);
            Check(RtOrigins(cs.Env) == "owner", "the anchored fixture: the owner's press is cleared and the later Stop is the owner's too");
            DelegatedRoute.ActionSpec clearSpec = RtStandingSpec(cs.Env);
            DelegatedRoute.Context cc = RtContext(cs.Env, RtRequest("request-presses-04", clearSpec), null);
            string clearResult = DelegatedRoute.ClearStopAction(cc, clearSpec);
            Check(clearResult == "REFUSED:OWNER_ORIGIN_STOP" && cc.BoundPresses.Count == 0, "the route's clear_stop of that Stop is refused and binds nothing (" + clearResult + ")");
            string boundCode = DelegatedRoute.CheckDifference(cs.Env.Data, cs.Env.Recovery, cs.Session.RunId, cs.Summary, cc.BoundPresses).Code;
            Check(boundCode == "REFUSED:STOP_CHANGED", "so a [clear_stop, start_observed] request does not pass the presses check (" + boundCode + ")");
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
            Check(DelegatedRoute.GateStatus(noKey) == "REFUSED:NOT_HONOURED", "an absent owner_delegation key is refused");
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
            // review S0-2 E1: there is no deletion any more, so no re-read before it; the bindings changed after the first check are caught by the one check that exists, and a refused clear writes nothing
            foreach (string how in new[] { "ticks", "identity", "press" })
            {
                RouteEnv t = new RouteEnv(root, "clear-second-" + how);
                AutopilotRun.RequestStop(t.Data);
                RtRunStop(t);
                DelegatedRoute.ActionSpec spec = RtStandingSpec(t);
                if (how == "press") { DelegatedRoute.RecordPress(t.Data, "stop"); } else { RtChangeStopEntry(t, spec, how); }
                DelegatedRoute.Context c = RtContext(t, RtRequest("request-gap-2" + how, spec), null);
                Check(DelegatedRoute.ClearStopAction(c, spec) == "REFUSED:STOP_CHANGED" && AutopilotRun.PendingStop(t.Data).Pending && RtFiles(DelegatedRoute.AuditFolder(t.Data)) == 0,
                      "clear_stop with the " + (how == "ticks" ? "creation time" : how == "identity" ? "file identity" : "press records") + " changed after the read gives STOP_CHANGED, the entry stays and nothing is audited");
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
            Check(DelegatedRoute.ClearStopAction(RtContext(w, RtRequest("request-shape-5", later), null), later) == "REFUSED:OWNER_ORIGIN_STOP" && AutopilotRun.PendingStop(w.Data).Pending,
                  "a word a millisecond later is fresh, but the Stop is the owner's and is not cleared (AUTO-S0)");
            RtRunStop(w, 92);
            later = RtClearSpec(w, "2030-06-01T12:00:00.001Z", RtDecision11Words);
            Check(DelegatedRoute.ClearStopAction(RtContext(w, RtRequest("request-shape-6", later), null), later) == "REFUSED:OWNER_ORIGIN_STOP" && AutopilotRun.PendingStop(w.Data).Pending,
                  "and the decision-11 evidence a millisecond later clears nothing either (review S0-2 E1)");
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


        // B2 pending stage ledger: synthetic root and companions only. No app
        // state, real MO2, game, registry or launched process is contacted.
        static Dictionary<string, object> StageFields(params object[] pairs)
        {
            Dictionary<string, object> doc = new Dictionary<string, object>(StringComparer.Ordinal);
            for (int i = 0; i < pairs.Length; i += 2) { doc.Add((string)pairs[i], pairs[i + 1]); }
            return doc;
        }
        static Dictionary<string, object> StageSeal(Dictionary<string, object> doc)
        {
            doc.Add("sha256", StagingPending.Hash(doc));
            return doc;
        }
        static void StageWrite(string dir, string name, Dictionary<string, object> doc)
        { File.WriteAllText(Path.Combine(dir, name), StagingPending.Canon(doc), new UTF8Encoding(false, true)); }
        // R6 Y-1: test the actual Core predicate, not a copied source pin.
        // Each case's three output assertions are named independently so a
        // deletion mutant must fail on its own observed state transition.
        static void AssertR6Live(string caseId,
                                 bool checking, bool starting, bool occupied,
                                 bool pendingStop, bool newRunsBlocked, bool observedChecked,
                                 string guard, Dictionary<string, object> policy,
                                 StagingPending.Result staging,
                                 bool expectStart, bool expectObservedEnabled, bool expectObservedChecked)
        {
            StagingPending.LiveState actual = StagingPending.EvaluateLiveState(
                checking: checking, occupied: occupied, starting: starting,
                pendingStop: pendingStop, staging: staging, policyStatus: policy,
                newRunsBlocked: newRunsBlocked, observedChecked: observedChecked,
                guard: guard);
            Check(actual.StartEnabled == expectStart, "R6_Y1_" + caseId + "_StartEnabled");
            Check(actual.ObservedEnabled == expectObservedEnabled, "R6_Y1_" + caseId + "_ObservedEnabled");
            Check(actual.ObservedChecked == expectObservedChecked, "R6_Y1_" + caseId + "_ObservedChecked");
            Check(!actual.RestoreDispatched, "R6_Y1_" + caseId + "_NoStagingRestore");
        }

        static void StagePendingProof(string temp, string testDir)
        {
            string ledger = Path.GetFullPath(Path.Combine(temp, "s5a-b2-staging-ledger"));
            Check(!StagingPending.Query(ledger).Blocked, "uninitialized ledger with a plain absent folder is clear");
            Directory.CreateDirectory(ledger);
            Check(StagingPending.Query(ledger).Blocked, "unowned ledger directory fails closed");
            string marker = Path.Combine(ledger, ".modops-s5a-ledger");
            File.WriteAllText(marker, "modops.s5a.pending-ledger.v1\n", new UTF8Encoding(false));
            Check(!StagingPending.Query(ledger).Blocked, "empty, marker-owned ledger is clear");
            using (FileStream held = new FileStream(marker, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
            { Check(StagingPending.Query(ledger).Blocked, "S5A_PENDING_ROLLBACK: inaccessible marker fails closed"); }
            string game = Path.Combine(temp, "s5a-b2-game-root");
            string target = Path.Combine(temp, "s5a-b2-synthetic-root");
            Directory.CreateDirectory(game);
            Directory.CreateDirectory(target);
            List<object> gameId = new List<object> { "7", "8" }, targetId = new List<object> { "9", "10" };
            string groupName = StagingPending.Hash(StageFields("schema", "modops.skse-game-key.v1", "identity", gameId));
            string group = Path.Combine(ledger, groupName);
            string operation = "StageOpA";
            string dir = Path.Combine(group, operation);
            Directory.CreateDirectory(dir);
            Dictionary<string, object> gameDoc = StageSeal(StageFields(
                "schema", "modops.skse-stage-game-identity.v1", "operation_id", operation,
                "game_root", game, "game_identity", gameId));
            StageWrite(dir, "game.json", gameDoc);
            List<object> entries = new List<object>();
            string inventory = StagingPending.Hash(StageFields("target_identity", targetId, "entries", entries));
            Dictionary<string, object> before = StageSeal(StageFields(
                "schema", "modops.skse-root-snapshot.v1", "target_root", target,
                "target_identity", targetId, "entries", entries, "hashed_bytes", 0,
                "elapsed_ms", 1, "complete", true, "inventory_sha256", inventory));
            Dictionary<string, object> pending = StageSeal(StageFields(
                "schema", "modops.skse-pending-rollback.v1", "run_id", "RunA", "trial_id", "TrialA",
                "operation_id", operation, "target_root", target, "target_identity", targetId,
                "instance_doc_sha256", new string('a', 64), "entry_receipt_sha256", new string('b', 64),
                "intent_sha256", new string('c', 64), "pre_snapshot_sha256", before["sha256"],
                "journal_root", Path.Combine(temp, "s5a-b2-journal")));
            StageWrite(dir, "pending.json", pending);
            Check(StagingPending.Query(ledger).Blocked, "S5A_PENDING_ROLLBACK: unresolved rollback blocks Start independently of trial identity and prior UI state");
            // A different current trial id is still blocked
            Dictionary<string, object> diffTrial = StageSeal(StageFields(
                "schema", "modops.skse-pending-rollback.v1", "run_id", "RunB", "trial_id", "DifferentTrialB",
                "operation_id", operation, "target_root", target, "target_identity", targetId,
                "instance_doc_sha256", new string('a', 64), "entry_receipt_sha256", new string('b', 64),
                "intent_sha256", new string('c', 64), "pre_snapshot_sha256", before["sha256"],
                "journal_root", Path.Combine(temp, "s5a-b2-journal")));
            StageWrite(dir, "pending.json", diffTrial);
            Check(StagingPending.Query(ledger).Blocked, "S5A_PENDING_ROLLBACK: a different current trial id is still blocked");
            StageWrite(dir, "pending.json", pending);
            Dictionary<string, object> bindings = new Dictionary<string, object>(StringComparer.Ordinal);
            foreach (string k in new[] { "implementation_commit", "implementation_tree_sha256", "schema_sha256",
                "plan_sha256", "policy_sha256", "amendment_sha256", "consent_sha256", "formal_saves_sha256",
                "toolchain_receipt_sha256", "runtime_row_sha256", "game_executable_sha256",
                "mo2_version", "mo2_program_manifest_sha256", "usvfs_inventory_sha256",
                "mo2_extension_inventory_sha256", "mo2_tool_script_sha256", "skyrim_qa_script_sha256",
                "probe_script_sha256", "powershell_executable_sha256", "defender_evidence_sha256" })
            { bindings[k] = k == "mo2_version" ? "2.5.2" : k == "implementation_commit" ? new string('e', 40) : new string('d', 64); }
            Dictionary<string, object> file = StageFields(
                "source", "SKSE/sample.dll", "destination", "sample.dll", "bytes", 1,
                "sha256", new string('a', 64), "install_rights_receipt_sha256", new string('b', 64),
                "runtime_row_sha256", new string('d', 64), "admission_receipt_sha256", new string('c', 64),
                "defender_scan_receipt_sha256", new string('d', 64),
                "native_allowlist_entry_sha256", new string('e', 64));
            Dictionary<string, object> restored = StageSeal(StageFields(
                "schema", "modops.skse-root-journal.v1", "run_id", "RunA", "trial_id", "TrialA",
                "operation_id", operation, "sequence", 4, "phase", "RESTORED",
                "target_kind", "SYNTHETIC", "target_root", target, "target_identity", targetId,
                "bindings", bindings, "capability", "observed_launch", "entry", "launch",
                "entry_receipt_sha256", pending["entry_receipt_sha256"],
                "intent_sha256", pending["intent_sha256"], "previous_sha256", new string('f', 64),
                "pre_snapshot_sha256", pending["pre_snapshot_sha256"],
                "inventory_sha256", inventory,
                "file_plan", new List<object> { file }, "owned_nodes", new List<object>()));
            Dictionary<string, object> post = StageSeal(StageFields(
                "schema", "modops.skse-root-snapshot.v1", "target_root", target,
                "target_identity", targetId, "entries", entries, "hashed_bytes", 0,
                "elapsed_ms", 2, "complete", true, "inventory_sha256", inventory));
            Dictionary<string, object> recovery = StageSeal(StageFields(
                "schema", "modops.skse-recovery-result.v1", "run_id", "RunA", "trial_id", "TrialA",
                "exit_code", 0, "status", "RECOVERED", "code", "RECOVERED",
                "reason", "EXACT_RESTORE", "entry", "rollback",
                "entry_receipt_sha256", pending["entry_receipt_sha256"],
                "pending_sha256", pending["sha256"],
                "restored_journal_sha256", restored["sha256"],
                "post_snapshot_sha256", post["sha256"]));
            Dictionary<string, object> resolved = StageSeal(StageFields(
                "schema", "modops.skse-rollback-resolved.v1",
                "pending_sha256", pending["sha256"],
                "restored_journal_sha256", restored["sha256"],
                "recovery_receipt_sha256", recovery["sha256"],
                "post_snapshot_sha256", post["sha256"]));
            StageWrite(dir, "snapshot.json", before);
            StageWrite(dir, "restored-journal.json", restored);
            StageWrite(dir, "recovery.json", recovery);
            StageWrite(dir, "post-snapshot.json", post);
            StageWrite(dir, "resolved.json", resolved);
            Check(!StagingPending.Query(ledger).Blocked, "complete, bound resolved proof clears the read-only UI interlock");
            Dictionary<string, object> badGame = StageSeal(StageFields(
                "schema", "modops.skse-stage-game-identity.v1", "operation_id", "MismatchOp",
                "game_root", game, "game_identity", gameId));
            StageWrite(dir, "game.json", badGame);
            Check(StagingPending.Query(ledger).Blocked, "S5A_PENDING_ROLLBACK: mismatched game.json operation_id fails closed");
            StageWrite(dir, "game.json", gameDoc);
            string resolvedPath = Path.Combine(dir, "resolved.json");
            string original = File.ReadAllText(resolvedPath);
            File.WriteAllText(resolvedPath, original.Replace((string)resolved["post_snapshot_sha256"], new string('0', 64)));
            Check(StagingPending.Query(ledger).Blocked, "wrong resolved companion SHA fails closed");
            File.WriteAllText(resolvedPath, original, new UTF8Encoding(false));
            Check(!StagingPending.Query(ledger).Blocked, "repairing the exact resolved proof reopens Start");

            // T-6: Companion missing while resolved.json is present fails closed
            string snapPath = Path.Combine(dir, "snapshot.json");
            string snapOriginal = File.ReadAllText(snapPath, Encoding.UTF8);
            File.Delete(snapPath);
            Check(StagingPending.Query(ledger).Reason == "S5A_COMPANIONS_MISSING", "S5A_COMPANIONS_MISSING: missing companion file while resolved.json is present fails closed");
            File.WriteAllText(snapPath, snapOriginal, new UTF8Encoding(false));
            Check(!StagingPending.Query(ledger).Blocked, "restoring companion reopens Start");

            File.Delete(resolvedPath);
            Check(StagingPending.Query(ledger).Blocked, "S5A_PENDING_ROLLBACK: after a restart, missing resolved proof still blocks a changed trial");
            Check(Array.TrueForAll(typeof(StagingPending).GetMethods(),
                  m => m.Name.IndexOf("Restore", StringComparison.OrdinalIgnoreCase) < 0),
                  "staging pending query has no generic Restore dispatch path");

            // T-2: Pure behavioral assertions for StagingPending interlock on AutopilotPage
            string launcherDir = Path.GetFullPath(Path.Combine(testDir, ".."));
            string pagePath = Path.Combine(launcherDir, "AutopilotPage.cs");
            Check(File.Exists(pagePath), "AutopilotPage.cs must exist; test cannot be skipped");

            var blockedStaging = new StagingPending.Result(true, "S5A_PENDING_ROLLBACK");
            var clearStaging = new StagingPending.Result(false, "CLEAR");
            var paths = new Dictionary<string, object>();
            foreach (string p in AutopilotRun.RequiredPaths)
            {
                paths[p] = new Dictionary<string, object> { { "honoured", true } };
            }
            var okPolicy = new Dictionary<string, object> { { "code_paths", paths } };

            var blockedState = StagingPending.EvaluateLiveState(
                checking: false, occupied: false, starting: false, pendingStop: false,
                staging: blockedStaging, policyStatus: okPolicy,
                newRunsBlocked: false, observedChecked: true, guard: null);
            Check(!blockedState.StartEnabled, "AutopilotPage disables Start when staging is blocked");
            Check(!blockedState.ObservedEnabled, "AutopilotPage disables observed launch when staging is blocked");
            Check(!blockedState.ObservedChecked, "AutopilotPage unticks observed launch when staging is blocked");
            Check(!blockedState.RestoreDispatched, "staging pending never routes to restore");

            // Page-to-core wiring contract: the page must actually consume the
            // predicate, not duplicate it as an independent UI expression.
            string pageSource = File.ReadAllText(pagePath, Encoding.UTF8);
            Check(pageSource.Contains("StagingPending.EvaluateLiveState(") &&
                  pageSource.Contains("staging: stagingState") &&
                  pageSource.Contains("observed.Checked = state.ObservedChecked;") &&
                  pageSource.Contains("observed.Enabled = state.ObservedEnabled;") &&
                  pageSource.Contains("start.Enabled = state.StartEnabled;"),
                  "S5A_PENDING_ROLLBACK: AutopilotPage live controls must use the staging-aware Core predicate");
            Check(!pageSource.Contains("!pending.Pending && !stagingBlocked &&"),
                  "AutopilotPage must not retain a duplicated inline start gate");

            int restoreCalls = 0;
            bool explicitDispatch = StagingPending.DispatchExplicitLaunchRecovery(
                delegate { restoreCalls++; });
            Check(explicitDispatch && restoreCalls == 1,
                  "the explicit launch-recovery dispatcher, not staging, records the actual request");
            Check(!StagingPending.DispatchExplicitLaunchRecovery(null) && restoreCalls == 1,
                  "without a recovery dispatch callback no request is recorded");
            Check(pageSource.Contains("explicitRestoreDispatched = StagingPending.DispatchExplicitLaunchRecovery(") &&
                  pageSource.Contains("delegate { host.RestoreInstance(); }"),
                  "AutopilotPage's real restore button records dispatch through the explicit seam");

            var clearState = StagingPending.EvaluateLiveState(
                checking: false, occupied: false, starting: false, pendingStop: false,
                staging: clearStaging, policyStatus: okPolicy,
                newRunsBlocked: false, observedChecked: false, guard: null);
            Check(clearState.StartEnabled, "AutopilotPage enables Start when staging is clear");
            Check(clearState.ObservedEnabled, "AutopilotPage enables observed launch when staging is clear");
            // R6 Y-1: all eight controller-required behavioral branches.
            // Every case verifies StartEnabled, ObservedEnabled, ObservedChecked
            // separately; the clear baseline ensures no vacuous fail-closed test.
            var deniedPolicy = new Dictionary<string, object>();
            AssertR6Live("clear", false, false, false, false, false, true,
                         null, okPolicy, clearStaging, true, true, true);
            AssertR6Live("checking", true, false, false, false, false, true,
                         null, okPolicy, clearStaging, false, false, true);
            AssertR6Live("starting", false, true, false, false, false, true,
                         null, okPolicy, clearStaging, false, false, true);
            AssertR6Live("occupied", false, false, true, false, false, true,
                         null, okPolicy, clearStaging, false, true, true);
            AssertR6Live("pendingStop", false, false, false, true, false, true,
                         null, okPolicy, clearStaging, false, true, true);
            AssertR6Live("newRunsBlocked", false, false, false, false, true, true,
                         null, okPolicy, clearStaging, false, true, true);
            AssertR6Live("policyDenied", false, false, false, false, false, true,
                         null, deniedPolicy, clearStaging, false, true, true);
            AssertR6Live("guardUnticks", false, false, false, false, false, true,
                         "GUARD", okPolicy, clearStaging, true, false, false);
            AssertR6Live("guardStartingKeepsTick", false, true, false, false, false, true,
                         "GUARD", okPolicy, clearStaging, false, false, true);
            AssertR6Live("stagingPending", false, false, false, false, false, true,
                         null, okPolicy, blockedStaging, false, false, false);
            AssertR6Live("guardUnchecked", false, false, false, false, false, false,
                         "GUARD", okPolicy, clearStaging, true, false, false);

            var explicitlyRestored = StagingPending.EvaluateLiveState(
                checking: false, occupied: false, starting: false, pendingStop: false,
                staging: blockedStaging, policyStatus: okPolicy,
                newRunsBlocked: false, observedChecked: true, guard: null,
                restoreDispatched: explicitDispatch);
            Check(explicitlyRestored.RestoreDispatched && !explicitlyRestored.StartEnabled,
                  "actual explicit restore request is reported separately from staging start safety");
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
