// Non-UI trial-run decisions. All filesystem roots are explicit; tests supply synthetic roots only.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;

namespace SkyrimModOps
{
    // Windows argv quoting shared with the other launcher pages (including embedded quotes).
    public static class CommandLine
    {
        public static string Quote(string value)
        {
            StringBuilder b = new StringBuilder("\"");
            int slashes = 0;
            foreach (char c in value)
            {
                if (c == '\\') { slashes++; continue; }
                b.Append('\\', c == '"' ? slashes * 2 + 1 : slashes).Append(c);
                slashes = 0;
            }
            return b.Append('\\', slashes * 2).Append('"').ToString();
        }
    }

    public static class AutopilotRun
    {
        public const int StatusBusy = -2;
        public enum StopAction { Request, ForgetRecord, Clear }

        public sealed class Session
        {
            public string RunId, RunDir, SummaryPath, Label, Target, Downloads;
            public DateTime StartedUtc;
            public bool SummaryAbsent;
            public int ExitCode;
            public Dictionary<string, object> Outcome;
            public bool Finished, Orphan;

            public Session Snapshot()
            {
                Session copy = (Session)MemberwiseClone();
                copy.Outcome = Clone(Outcome);
                return copy;
            }
            static Dictionary<string, object> Clone(Dictionary<string, object> source)
            {
                if (source == null) { return null; }
                Dictionary<string, object> copy = new Dictionary<string, object>();
                foreach (KeyValuePair<string, object> item in source)
                {
                    Dictionary<string, object> nested = item.Value as Dictionary<string, object>;
                    copy[item.Key] = nested == null ? item.Value : Clone(nested);
                }
                return copy;
            }
        }

        public sealed class Entry
        {
            public bool Pending, PlainFile;
            public string Error;
        }

        public static string StopPath(string dataRoot) { return Path.Combine(dataRoot, "autopilot.stop"); }

        // Check every existing ancestor too. A link, non-directory or inspection failure never means absent.
        public static void PlainFolders(string dir, bool allowAbsent)
        {
            if (string.IsNullOrEmpty(dir) || !Path.IsPathRooted(dir)) { throw new IOException("An absolute folder is required."); }
            string full = Path.GetFullPath(dir);
            DirectoryInfo parent = Directory.GetParent(full);
            if (parent != null) { PlainFolders(parent.FullName, allowAbsent); }
            try
            {
                FileAttributes a = File.GetAttributes(full);
                if ((a & FileAttributes.Directory) == 0 || (a & FileAttributes.ReparsePoint) != 0) { throw new IOException("Not a plain folder: " + dir); }
            }
            catch (FileNotFoundException) { if (!allowAbsent) { throw; } }
            catch (DirectoryNotFoundException) { if (!allowAbsent) { throw; } }
        }

        public static Entry Inspect(string path)
        {
            try
            {
                PlainFolders(Path.GetDirectoryName(path), true);
                FileAttributes a = File.GetAttributes(path);
                return new Entry { Pending = true, PlainFile = (a & (FileAttributes.Directory | FileAttributes.ReparsePoint | FileAttributes.Device)) == 0 };
            }
            catch (FileNotFoundException) { return new Entry(); }
            catch (DirectoryNotFoundException) { return new Entry(); }
            catch (Exception ex) { return new Entry { Pending = true, Error = ex.Message }; }
        }

        public static Entry PendingStop(string dataRoot)
        {
            try { return Inspect(StopPath(dataRoot)); }
            catch (Exception ex) { return new Entry { Pending = true, Error = ex.Message }; }
        }

        public static void RequestStop(string dataRoot)
        {
            PlainFolders(dataRoot, true);
            Directory.CreateDirectory(dataRoot);
            PlainFolders(dataRoot, false);
            string path = StopPath(dataRoot);
            Entry before = Inspect(path);
            if (before.Pending && !before.PlainFile) { throw new IOException(before.Error ?? "The stop entry is not a plain file."); }
            if (!before.Pending)
            {
                using (FileStream f = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.Read)) { f.Flush(true); }
            }
            Entry after = Inspect(path);
            if (!after.Pending || !after.PlainFile || after.Error != null) { throw new IOException(after.Error ?? "The stop request could not be observed."); }
        }

        public static void ClearStop(string dataRoot, bool running)
        {
            if (running) { throw new InvalidOperationException("A run is active."); }
            Entry entry = PendingStop(dataRoot);
            if (!entry.Pending) { return; }
            if (!entry.PlainFile || entry.Error != null) { throw new IOException(entry.Error ?? "Only a plain stop file can be cleared."); }
            File.Delete(StopPath(dataRoot));
            if (PendingStop(dataRoot).Pending) { throw new IOException("The stop entry is still present."); }
        }

        static readonly object IdGate = new object();
        static string labelSecond;
        static readonly HashSet<string> Labels = new HashSet<string>(StringComparer.Ordinal);
        static readonly HashSet<string> RunSuffixes = new HashSet<string>(StringComparer.Ordinal);

        public static Session NewSession(string dataRoot, string target, string downloads, DateTime utc)
        {
            if (!Path.IsPathRooted(dataRoot) || utc.Kind != DateTimeKind.Utc) { throw new ArgumentException("An absolute data root and UTC instant are required."); }
            string random, second = utc.ToString("yyyyMMdd-HHmmss", CultureInfo.InvariantCulture);
            lock (IdGate)
            {
                if (second != labelSecond) { labelSecond = second; Labels.Clear(); RunSuffixes.Clear(); }
                if (Labels.Count >= 65536) { throw new InvalidOperationException("Trial label space exhausted for this second."); }
                do { random = Guid.NewGuid().ToString("N"); } while (Labels.Contains(random.Substring(8, 4)) || RunSuffixes.Contains(random.Substring(0, 8)));
                Labels.Add(random.Substring(8, 4)); RunSuffixes.Add(random.Substring(0, 8));
            }
            string id = "run-" + utc.ToString("yyyyMMdd'T'HHmmssfff'Z'", CultureInfo.InvariantCulture) + "-" + random.Substring(0, 8);
            string root = Path.Combine(dataRoot, "autopilot");
            return new Session { RunId = id, RunDir = Path.Combine(root, id), SummaryPath = Path.Combine(root, id + ".summary.json"),
                Label = "Auto-" + second + "-" + random.Substring(8, 4),
                Target = target, Downloads = downloads, StartedUtc = utc };
        }

        public static bool Fresh(Session s) { return !Inspect(s.RunDir).Pending && !Inspect(s.SummaryPath).Pending; }

        public static void Prepare(Session s)
        {
            string parent = Path.GetDirectoryName(s.RunDir);
            PlainFolders(parent, true);
            Directory.CreateDirectory(parent);
            PlainFolders(parent, false);
            if (!Fresh(s)) { throw new IOException("The run or summary path already exists or cannot be inspected."); }
            s.SummaryAbsent = true;
        }

        public static readonly string[] RequiredPaths = { "autopilot", "automated_review", "network_capture" };
        public static readonly string[] ReasonKeys = { "ap.reason.bundle", "ap.reason.policy", "ap.reason.consent", "ap.reason.enabled", "ap.reason.other" };

        public static bool StartAllowed(Dictionary<string, object> status)
        {
            Dictionary<string, object> paths = Object(status, "code_paths");
            foreach (string name in RequiredPaths)
            {
                Dictionary<string, object> row = Object(paths, name);
                object honoured;
                if (row == null || !row.TryGetValue("honoured", out honoured) || !(honoured is bool) || !(bool)honoured) { return false; }
            }
            return true;
        }

        public static string ReasonText(string code)
        {
            code = code ?? "STATUS_UNREADABLE";
            if (code.StartsWith("BUNDLE_", StringComparison.Ordinal)) { return Lang.T("ap.reason.bundle"); }
            if (code == "CODE_PATH_DISABLED") { return Lang.T("ap.reason.policy"); }
            if (code.StartsWith("CONSENT_", StringComparison.Ordinal)) { return Lang.T("ap.reason.consent"); }
            if (code == "ENABLED") { return Lang.T("ap.reason.enabled"); }
            return Lang.F("ap.reason.other", code);
        }

        public static string DefaultDownloads(string target)
        {
            try
            {
                // Detect presence only; never interpret QSettings path values or expand them.
                byte[] bytes = ReadPlain(Path.Combine(target, "ModOrganizer.ini"), 1048576, FileShare.ReadWrite | FileShare.Delete);
                string text = new UTF8Encoding(false, true).GetString(bytes);
                if (Regex.IsMatch(text, @"(?im)^\s*(download_directory|base_directory)\s*=")) { return ""; }
                string dir = Path.Combine(target, "downloads");
                PlainFolders(dir, false);
                return dir;
            }
            catch (Exception) { return ""; }
        }

        public static byte[] ReadPlain(string path, int limit, FileShare share = FileShare.Read)
        {
            Entry entry = Inspect(path);
            if (!entry.PlainFile || entry.Error != null) { throw new IOException("Not a readable plain file."); }
            using (FileStream f = new FileStream(path, FileMode.Open, FileAccess.Read, share))
            {
                if (f.Length > limit) { throw new IOException("File exceeds limit."); }
                using (MemoryStream output = new MemoryStream())
                {
                    byte[] buffer = new byte[Math.Min(4096, limit + 1)];
                    int n;
                    while ((n = f.Read(buffer, 0, buffer.Length)) > 0)
                    {
                        if (output.Length + n > limit) { throw new IOException("File exceeds limit."); }
                        output.Write(buffer, 0, n);
                    }
                    return output.ToArray();
                }
            }
        }

        // These closed Python-contract copies are drift-pinned by test_modops_autopilot.py.
        public const string HONESTY = "automated-policy trial install; not a human review, not runtime QA, not FINAL_ACCEPT; quality unassessed";
        public static readonly Dictionary<string, int> TERMINAL_EXITS = new Dictionary<string, int>(StringComparer.Ordinal) {
            { "HARD_STOP", 1 }, { "FAIL", 1 }, { "ROLLBACK_FAILED", 5 }, { "DEFER", 4 }, { "TRIAL_INSTALLED_AUDITED", 0 },
            { "TRIAL_INSTALLED_AUDIT_INCOMPLETE", 3 }, { "AUDIT_FINDINGS", 3 }, { "NOTHING_ELIGIBLE", 3 }, { "OVER_BUDGET", 3 },
            { "PINS_CONTRADICT", 3 }, { "PIN_INVALID", 3 }, { "ROUTE_WOULD_FETCH", 3 }, { "TOOL_MISSING", 3 },
            { "STOPPED", 3 }, { "CAP_REACHED", 3 }, { "AUTONOMY_DISABLED", 3 }
        };
        public static readonly string[] SAFETY = { "FORMAL_SAVE_CHANGED", "FORMAL_SAVE_PROTECTION_FAILED", "AUTOPILOT_FILE_CHANGED", "AUTOPILOT_INTENT_AMBIGUOUS" };
        public static readonly string[] CAP_BOUNDS = { "target_entries", "stage_wall_seconds", "disk_bytes", "attempts", "network_requests",
            "nexus_requests", "network_bytes", "download_bytes", "archives", "exclusions", "prestate_bytes", "install_files", "extract_mib", "run_bytes", "rollback_binding_bytes" };
        public static readonly string[] FORMAL_STATUSES = { "PASS", "NOT_CONFIGURED", "CHANGED", "UNVERIFIED" };
        public static readonly string[] SUMMARY_CODES = {
            "HARD_STOP", "FAIL", "ROLLBACK_FAILED", "DEFER", "TRIAL_INSTALLED_AUDITED", "TRIAL_INSTALLED_AUDIT_INCOMPLETE",
            "AUDIT_FINDINGS", "NOTHING_ELIGIBLE", "OVER_BUDGET", "PINS_CONTRADICT", "PIN_INVALID", "ROUTE_WOULD_FETCH", "TOOL_MISSING", "STOPPED", "CAP_REACHED", "AUTONOMY_DISABLED",
            "FORMAL_SAVE_CHANGED", "FORMAL_SAVE_PROTECTION_FAILED", "AUTOPILOT_FILE_CHANGED", "AUTOPILOT_INTENT_AMBIGUOUS",
            "HARD_STOP_INTERRUPTED", "FORMAL_BASELINE_INVALID", "FORMAL_BASELINE_SOURCE_MISMATCH", "ARCHIVE_CHANGED", "POLICY_ATTEMPTS_TOO_LOW", "LOOKUP_FAILED",
            "NO_OBSERVATION_OWNER_ACTIVE", "STAGE_DEFER", "TOOLS_RUNNING", "INSTALL_PLAN_STALE", "INSTALL_TARGET_CHANGED",
            "AUTOPILOT_ACCOUNTING_INVALID", "AUTOPILOT_ACTIVITY_UNKNOWN", "AUTOPILOT_ARTIFACT_MISSING", "AUTOPILOT_BASE_PLUGINS_UNKNOWN", "AUTOPILOT_CLOSE_CHANGED", "AUTOPILOT_CLOSE_EXCEPTION",
            "AUTOPILOT_CLOSE_INCOMPLETE", "AUTOPILOT_CLOSE_INVALID", "AUTOPILOT_CLOSE_UNCONFIGURED", "AUTOPILOT_COMMAND_EXIT_INVALID", "AUTOPILOT_COMMAND_INVALID", "AUTOPILOT_COMMAND_OUTPUT_LIMIT",
            "AUTOPILOT_EVIDENCE_INVALID", "AUTOPILOT_FACTS_INVALID", "AUTOPILOT_FILE_UNSAFE", "AUTOPILOT_FINAL", "AUTOPILOT_GAME_UNKNOWN", "AUTOPILOT_GATE_INVALID", "AUTOPILOT_GUARD_MISSING",
            "AUTOPILOT_IDENTITY_INVALID", "AUTOPILOT_INPUT_INVALID", "AUTOPILOT_INPUTS_CHANGED", "AUTOPILOT_INSPECTION_ONLY", "AUTOPILOT_JOURNAL_UNUSABLE", "AUTOPILOT_LEDGER_INVALID",
            "AUTOPILOT_NETWORK_INVALID", "AUTOPILOT_OUTCOME_UNLISTED", "AUTOPILOT_OWNERSHIP_INVALID", "AUTOPILOT_OWNERSHIP_LOST", "AUTOPILOT_PATH_UNSAFE", "AUTOPILOT_PLATFORM_UNQUALIFIED",
            "AUTOPILOT_POLICY_MISMATCH", "AUTOPILOT_PREFLIGHT_INVALID", "AUTOPILOT_PROCESS_CHECK_FAILED", "AUTOPILOT_REBIND_INVALID", "AUTOPILOT_RELEASE_FAILED", "AUTOPILOT_REPORT_EXISTS",
            "AUTOPILOT_REPORT_INVALID", "AUTOPILOT_REPORT_LIMIT", "AUTOPILOT_REPORT_MISSING", "AUTOPILOT_REPORT_STACK_CHANGED", "AUTOPILOT_REPORT_WRITE_FAILED", "AUTOPILOT_RESOLUTION_INVALID",
            "AUTOPILOT_ROOT_OVERLAP", "AUTOPILOT_RUN_CHANGED", "AUTOPILOT_RUN_EXISTS", "AUTOPILOT_RUN_INVALID", "AUTOPILOT_RUN_LOCKED", "AUTOPILOT_RUN_NOT_EMPTY", "AUTOPILOT_SAFETY_FACT", "AUTOPILOT_SELECTION_CHANGED",
            "AUTOPILOT_STAGE_EXCEPTION", "AUTOPILOT_STOP_UNREADABLE", "AUTOPILOT_SYNTHESIS_CHANGED", "AUTOPILOT_TARGET_CHANGED", "AUTOPILOT_TARGET_LOCKED", "AUTOPILOT_TARGET_PROTECTED", "AUTOPILOT_UNLISTED_FILE"
        };

        public static Dictionary<string, object> Object(Dictionary<string, object> d, string key)
        { object v; return d != null && d.TryGetValue(key, out v) ? v as Dictionary<string, object> : null; }
        static bool Keys(Dictionary<string, object> d, params string[] keys)
        { return d != null && d.Count == keys.Length && new HashSet<string>(d.Keys, StringComparer.Ordinal).SetEquals(keys); }
        static bool Has(string[] values, string value) { return Array.IndexOf(values, value) >= 0; }
        static string Str(Dictionary<string, object> d, string key) { return d == null ? "" : Json.Str(d, key); }

        public static Dictionary<string, object> ParseSummary(byte[] bytes, int exit)
        { string refusal; return ParseSummary(bytes, exit, out refusal); }

        public static Dictionary<string, object> ParseSummary(byte[] bytes, int exit, out string refusal)
        {
            refusal = "SUMMARY_INVALID";
            try
            {
                Dictionary<string, object> d = Json.ParseStrictObject(bytes, 4096, 4, 64);
                if (!Keys(d, "schema", "honesty", "phase", "terminal", "recorded_terminal", "exit", "code", "runtime", "finalized", "run_reusable", "details", "formal_saves", "formal_baseline_source")) { return null; }
                string phase = Str(d, "phase"), code = Str(d, "code"), terminal = Str(d, "terminal");
                long number;
                Json.StrictNumber ex = d["exit"] as Json.StrictNumber;
                if (ex == null || !Regex.IsMatch(ex.Text, @"\A(?:0|[1-9][0-9]*)\z") || !ex.TryGetInt64(out number) || number != exit || Str(d, "schema") != "modops.autopilot-summary.v2" ||
                    Str(d, "honesty") != HONESTY || Str(d, "runtime") != "NOT_RUN" || !Has(SUMMARY_CODES, code) ||
                    !(d["finalized"] is bool) || (bool)d["finalized"] != (phase == "FINAL") || !(d["run_reusable"] is bool)) { return null; }
                int terminalExit;
                if (phase == "FINAL" || phase == "REFUSED")
                {
                    if (!TERMINAL_EXITS.TryGetValue(terminal, out terminalExit) || terminalExit != exit || d["recorded_terminal"] != null) { return null; }
                }
                else if (phase == "EXISTING")
                {
                    if (d["terminal"] != null || !TERMINAL_EXITS.ContainsKey(Str(d, "recorded_terminal")) || code != "AUTOPILOT_RUN_EXISTS") { return null; }
                    if (exit != 3) { refusal = "EXISTING_EXIT"; return null; }
                }
                else if (phase == "INTERRUPTED")
                {
                    if (d["terminal"] != null || Str(d, "recorded_terminal") != "HARD_STOP" || code != "HARD_STOP_INTERRUPTED") { return null; }
                    if (exit != 1) { refusal = "INTERRUPTED_EXIT"; return null; }
                }
                else { return null; }
                if ((bool)d["run_reusable"] && (phase != "REFUSED" || (terminal != "DEFER" && terminal != "STOPPED") || Has(SAFETY, code) || code == "AUTOPILOT_RUN_LOCKED")) { return null; }
                if (code == "CAP_REACHED")
                {
                    Dictionary<string, object> details = Object(d, "details");
                    if (!Keys(details, "bound", "limit") || !Has(CAP_BOUNDS, Str(details, "bound"))) { return null; }
                    Json.StrictNumber limit = details["limit"] as Json.StrictNumber;
                    if (limit == null || !Regex.IsMatch(limit.Text, @"\A(?:0|[1-9][0-9]*)\z")) { return null; }
                }
                else if (d["details"] != null) { return null; }
                if (d["formal_saves"] != null && (!Keys(Object(d, "formal_saves"), "status") || !Has(FORMAL_STATUSES, Str(Object(d, "formal_saves"), "status")))) { return null; }
                if (d["formal_baseline_source"] != null && !Has(new[] { "checkout", "known_folder", "environment", "none" }, Str(d, "formal_baseline_source"))) { return null; }
                refusal = null;
                return d;
            }
            catch (Exception) { return null; }
        }

        public static Dictionary<string, object> ReadSummary(Session s, int exit)
        {
            if (!s.SummaryAbsent) { return null; }
            try
            {
                byte[] bytes = ReadPlain(s.SummaryPath, 4096);
                if (!s.Orphan) { return ParseSummary(bytes, exit); }
                // A restored run lost its stdout reader. Its summary, not a broken-pipe exit, carries the result.
                foreach (int recordedExit in new HashSet<int>(TERMINAL_EXITS.Values))
                {
                    Dictionary<string, object> result = ParseSummary(bytes, recordedExit);
                    if (result != null) { return result; }
                }
                return null;
            }
            catch (Exception) { return null; }
        }

        public static string FormalStatus(Dictionary<string, object> d) { return Str(Object(d, "formal_saves"), "status"); }
        public static string FormalText(string status) { return Lang.T("ap.formal." + (Has(FORMAL_STATUSES, status) ? status : "UNVERIFIED")); }
        static string SafetyCode(Dictionary<string, object> d)
        {
            string code = Str(d, "code"), detail = Str(Object(d, "details"), "code");
            if (Has(SAFETY, code) || code == "AUTOPILOT_SAFETY_FACT") { return code; }
            return Has(SAFETY, detail) || detail == "AUTOPILOT_SAFETY_FACT" ? detail : "";
        }
        public static bool Alarm(Dictionary<string, object> d, int exit)
        { return exit == 5 || Str(d, "terminal") == "ROLLBACK_FAILED" || SafetyCode(d).Length != 0 || FormalStatus(d) == "CHANGED"; }

        public static string ResultText(Session s)
        {
            if (!s.Orphan) { return ResultText(s.Outcome, s.ExitCode); }
            if (s.Outcome == null) { return Lang.T("ap.orphan.noresult") + (s.ExitCode == 5 ? "\n" + ResultText(null, 5) : ""); }
            long recordedExit;
            if (!((Json.StrictNumber)s.Outcome["exit"]).TryGetInt64(out recordedExit)) { return Lang.T("ap.orphan.noresult"); }
            return Lang.T("ap.orphan.result") + "\n" + ResultText(s.Outcome, s.ExitCode == 5 ? 5 : (int)recordedExit);
        }

        public static string ResultText(Dictionary<string, object> d, int exit)
        {
            string code = Str(d, "code"), phase = Str(d, "phase");
            if (exit == 5 || Str(d, "terminal") == "ROLLBACK_FAILED") { return (d == null ? Lang.T("ap.noresult") + "\n" : "") + Lang.T("ap.result.ROLLBACK_FAILED") + (code.Length == 0 ? "" : " (" + code + ")"); }
            if (SafetyCode(d).Length != 0 || FormalStatus(d) == "CHANGED") { return Lang.F("ap.safety", SafetyCode(d).Length != 0 ? SafetyCode(d) : code, FormalText(FormalStatus(d))); }
            if (d == null) { return Lang.T("ap.noresult") + "\n" + (exit >= 0 && exit <= 5 ? Lang.T("ap.exit." + exit) : Lang.F("ap.exit.other", exit)) + "\n" + Lang.T("ap.seelog"); }
            if (phase == "EXISTING" || phase == "INTERRUPTED") { return Lang.F("ap.earlier", Str(d, "recorded_terminal")); }
            string text;
            if (phase == "FINAL" && code == "TRIAL_INSTALLED_AUDITED" && exit == 0) { text = Lang.T("ap.result.TRIAL_INSTALLED_AUDITED"); }
            else if (code == "AUTOPILOT_TARGET_LOCKED") { text = Lang.T("ap.lock"); }
            else if (exit == 4) { text = Lang.T("ap.result.DEFER"); }
            else if (TERMINAL_EXITS.ContainsKey(code) && code != "TRIAL_INSTALLED_AUDITED") { text = Lang.T("ap.result." + code); }
            else { text = Lang.T("ap.seelog"); }
            text = phase + " / " + code + " (" + exit.ToString(CultureInfo.InvariantCulture) + ")\n" + text;
            Dictionary<string, object> details = Object(d, "details");
            if (details != null) { text += "\n" + Str(details, "bound") + " = " + ((Json.StrictNumber)details["limit"]).Text; }
            return text;
        }

        public static string Arguments(Session s)
        {
            return "autopilot --run " + CommandLine.Quote(s.RunDir) + " --downloads " + CommandLine.Quote(s.Downloads) +
                " --target-mo2 " + CommandLine.Quote(s.Target) + " --trial " + CommandLine.Quote(s.Label) + " --report " + CommandLine.Quote(s.SummaryPath);
        }
    }
}
