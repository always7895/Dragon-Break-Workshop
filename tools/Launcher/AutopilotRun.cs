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
            public Spend SeriesSpent;
            public bool SummaryAbsent;
            public int ExitCode;
            public Dictionary<string, object> Outcome;
            public bool Finished, Orphan;
            public bool SeriesNext;  // the window's series will start the next run itself (display only)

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
            { "STOPPED", 3 }, { "CAP_REACHED", 3 }, { "AUTONOMY_DISABLED", 3 }, { "TRIAL_CODE_SIGNALS_ONLY", 3 }
        };
        public static readonly string[] SAFETY = { "FORMAL_SAVE_CHANGED", "FORMAL_SAVE_PROTECTION_FAILED", "AUTOPILOT_FILE_CHANGED", "AUTOPILOT_INTENT_AMBIGUOUS" };
        public static readonly string[] CAP_BOUNDS = { "target_entries", "stage_wall_seconds", "disk_bytes", "attempts", "network_requests",
            "nexus_requests", "network_bytes", "download_bytes", "archives", "exclusions", "prestate_bytes", "install_files", "extract_mib", "run_bytes", "rollback_binding_bytes", "preaudit_seconds" };
        public static readonly string[] SUMMARY_COUNTERS = { "network_requests", "network_bytes", "nexus_requests", "disk_bytes" };
        public static readonly string[] GUARDED_TOOLS = { "ModOrganizer.exe", "SkyrimSE.exe", "skse64_loader.exe", "Pandora Behaviour Engine+.exe", "PGPatcher.exe", "SSEEdit*.exe", "DynDOLOD*.exe", "TexGen*.exe" };
        public static readonly string[] SERIES_RETRYABLE = { "NO_OBSERVATION_OWNER_ACTIVE", "TOOLS_RUNNING" };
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
            "AUTOPILOT_IDENTITY_INVALID", "AUTOPILOT_INPUT_INVALID", "AUTOPILOT_INPUTS_CHANGED", "AUTOPILOT_INSPECTION_ONLY", "AUTOPILOT_JOURNAL_UNUSABLE", "AUTOPILOT_LAUNCH_RESTORE_PENDING", "AUTOPILOT_LEDGER_INVALID",
            "AUTOPILOT_NETWORK_INVALID", "AUTOPILOT_OUTCOME_UNLISTED", "AUTOPILOT_OWNERSHIP_INVALID", "AUTOPILOT_OWNERSHIP_LOST", "AUTOPILOT_PATH_UNSAFE", "AUTOPILOT_PLATFORM_UNQUALIFIED",
            "AUTOPILOT_POLICY_MISMATCH", "AUTOPILOT_PREFLIGHT_INVALID", "AUTOPILOT_PROCESS_CHECK_FAILED", "AUTOPILOT_REBIND_INVALID", "AUTOPILOT_RELEASE_FAILED", "AUTOPILOT_REPORT_EXISTS",
            "AUTOPILOT_REPORT_INVALID", "AUTOPILOT_REPORT_LIMIT", "AUTOPILOT_REPORT_MISSING", "AUTOPILOT_REPORT_STACK_CHANGED", "AUTOPILOT_REPORT_WRITE_FAILED", "AUTOPILOT_RESOLUTION_INVALID",
            "AUTOPILOT_ROOT_OVERLAP", "AUTOPILOT_RUN_CHANGED", "AUTOPILOT_RUN_EXISTS", "AUTOPILOT_RUN_INVALID", "AUTOPILOT_RUN_LOCKED", "AUTOPILOT_RUN_NOT_EMPTY", "AUTOPILOT_SAFETY_FACT", "AUTOPILOT_SELECTION_CHANGED",
            "AUTOPILOT_STAGE_EXCEPTION", "AUTOPILOT_STOP_UNREADABLE", "AUTOPILOT_SYNTHESIS_CHANGED", "AUTOPILOT_TARGET_CHANGED", "AUTOPILOT_TARGET_LOCKED", "AUTOPILOT_TARGET_PROTECTED", "AUTOPILOT_UNLISTED_FILE",
            "AUTOPILOT_ARGS_CONFLICT", "STEAM_NOT_RUNNING", "RUNTIME_PLATFORM_UNSUPPORTED", "RUNTIME_DEDICATED_NOT_CONFIGURED",
            "RUNTIME_TARGET_NOT_DEDICATED", "RUNTIME_SETTING_MISSING", "RUNTIME_TARGET_IS_REAL_INSTANCE", "RUNTIME_DEDICATED_MARKER_INVALID", "RUNTIME_PORTABLE_UNPROVEN",
            "RUNTIME_PROGRAM_CHANGED", "RUNTIME_TARGET_HOLDS_FORMAL_SAVES", "RUNTIME_TARGET_HAS_OWNER_PROFILE", "RUNTIME_MO2_PATHS_CUSTOM", "RUNTIME_GAME_DATA_MISMATCH",
            "RUNTIME_SKSE_EXECUTABLE_INVALID", "RUNTIME_DEDICATED_INSTANCE_IMPURE", "RUNTIME_INSTANCE_NOT_CLEAN", "RUNTIME_FORMAL_BASELINE_MISSING",
            "RUNTIME_PATH_NOT_PLAIN", "RUNTIME_COVERAGE_UNCOVERED", "RUNTIME_ENVIRONMENT_TOO_LARGE",
            "RUNTIME_BINDING_FAILED", "RUNTIME_CENSUS_LIMIT", "RUNTIME_CLEANUP_UNPROVEN", "RUNTIME_CRASH", "RUNTIME_EVIDENCE_CHANGED",
            "RUNTIME_EVIDENCE_INVALID", "RUNTIME_EVIDENCE_UNPINNED", "RUNTIME_INPUTS_INVALID", "RUNTIME_INSTANCE_UNPROVEN", "RUNTIME_JOB_BUSY",
            "RUNTIME_MARKER_INVALID", "RUNTIME_MEMBERSHIP_UNKNOWN", "RUNTIME_MO2_STARTUP_DIALOG", "RUNTIME_NATIVE_INCOMPLETE", "RUNTIME_NATIVE_REFUSED", "RUNTIME_OUTCOME_UNLISTED",
            "RUNTIME_OUTSIDE_WRITE", "RUNTIME_OWNER_ACTIVE", "RUNTIME_OWNER_INTERFERED", "RUNTIME_PLAN_INVALID", "RUNTIME_PREAUDIT_TIMING_MISSING",
            "RUNTIME_PROCESSES_REMAINING", "RUNTIME_PRODUCER_REFUSED", "RUNTIME_RECOVERY_GUARD_UNAVAILABLE", "RUNTIME_REGRESSION", "RUNTIME_RESTORE_BLOCKED",
            "RUNTIME_RESTORE_BUDGET", "RUNTIME_RESTORE_BUNDLE", "RUNTIME_RESTORE_DEFERRED", "RUNTIME_RESTORE_FAILED", "RUNTIME_RESTORE_PATH",
            "RUNTIME_RESTORE_PROTECTED", "RUNTIME_RESTORE_UNSCOPED", "RUNTIME_SEED_INI_CHANGED", "RUNTIME_SESSION_LOCKED", "RUNTIME_SIGNAL_UNQUALIFIED",
            "RUNTIME_SNAPSHOT_CHANGED", "RUNTIME_SNAPSHOT_INVALID", "RUNTIME_SNAPSHOT_LIMIT", "RUNTIME_STEAM_IN_JOB", "RUNTIME_TRIAL_LIMIT",
            "RUNTIME_TRIAL_PROFILE_CHANGED", "RUNTIME_TRIAL_UNSAFE", "RUNTIME_VERDICT_INCOMPLETE", "TRIAL_CODE_SIGNALS_ONLY"
        };

        public static Dictionary<string, object> Object(Dictionary<string, object> d, string key)
        { object v; return d != null && d.TryGetValue(key, out v) ? v as Dictionary<string, object> : null; }
        static bool Keys(Dictionary<string, object> d, params string[] keys)
        { return d != null && d.Count == keys.Length && new HashSet<string>(d.Keys, StringComparer.Ordinal).SetEquals(keys); }
        static bool Has(string[] values, string value) { return Array.IndexOf(values, value) >= 0; }
        static string Str(Dictionary<string, object> d, string key) { return d == null ? "" : Json.Str(d, key); }

        // The v3 summary of a run started with the series flags: the only shape a series member may use.
        public static Dictionary<string, object> ParseSummary(byte[] bytes, int exit)
        { string refusal; return ParseSummary(bytes, exit, false, out refusal); }

        public static Dictionary<string, object> ParseSummary(byte[] bytes, int exit, out string refusal)
        { return ParseSummary(bytes, exit, false, out refusal); }

        // The v2 summary of a run started without the flags (an older launcher, a restored record or the CLI). Never a series decision.
        public static Dictionary<string, object> ParseLegacySummary(byte[] bytes, int exit)
        { string refusal; return ParseSummary(bytes, exit, true, out refusal); }

        static Dictionary<string, object> ParseSummary(byte[] bytes, int exit, bool legacy, out string refusal)
        {
            refusal = "SUMMARY_INVALID";
            try
            {
                Dictionary<string, object> d = Json.ParseStrictObject(bytes, 4096, 4, 64);
                string[] keys = { "schema", "honesty", "phase", "terminal", "recorded_terminal", "exit", "code", "runtime", "finalized", "run_reusable", "details", "formal_saves", "formal_baseline_source" };
                if (!(legacy ? Keys(d, keys) : Keys(d, new List<string>(keys) { "counters" }.ToArray()))) { return null; }
                string phase = Str(d, "phase"), code = Str(d, "code"), terminal = Str(d, "terminal");
                long number;
                Json.StrictNumber ex = d["exit"] as Json.StrictNumber;
                if (ex == null || !Regex.IsMatch(ex.Text, @"\A(?:0|[1-9][0-9]*)\z") || !ex.TryGetInt64(out number) || number != exit || Str(d, "schema") != (legacy ? "modops.autopilot-summary.v2" : "modops.autopilot-summary.v3") ||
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
                Spend counters;
                if (!legacy && (phase == "FINAL" ? !Spend.TryRead(Object(d, "counters"), out counters) : d["counters"] != null)) { return null; }
                Dictionary<string, object> cap = Object(d, "details");
                Json.StrictNumber capLimit = cap != null && cap.ContainsKey("limit") ? cap["limit"] as Json.StrictNumber : null;
                bool exhausted = !legacy && terminal == "CAP_REACHED" && code == "CAP_REACHED" && cap != null &&
                    Has(SUMMARY_COUNTERS, Str(cap, "bound")) && capLimit != null && capLimit.Text == "0";
                if ((bool)d["run_reusable"] && (phase != "REFUSED" || (terminal != "DEFER" && terminal != "STOPPED" && !exhausted) || Has(SAFETY, code) || code == "AUTOPILOT_RUN_LOCKED")) { return null; }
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

        // Only a session that carries no SeriesSpent (an older launcher's run, a restored record) may show a v2 summary,
        // so its alarm is never hidden. It is never a series member and CanRetry refuses its schema.
        static Dictionary<string, object> ParseFor(Session s, byte[] bytes, int exit)
        { return ParseSummary(bytes, exit) ?? (s.SeriesSpent == null ? ParseLegacySummary(bytes, exit) : null); }

        public static Dictionary<string, object> ReadSummary(Session s, int exit)
        {
            if (!s.SummaryAbsent) { return null; }
            try
            {
                byte[] bytes = ReadPlain(s.SummaryPath, 4096);
                if (!s.Orphan) { return ParseFor(s, bytes, exit); }
                // A restored run lost its stdout reader. Its summary, not a broken-pipe exit, carries the result.
                foreach (int recordedExit in new HashSet<int>(TERMINAL_EXITS.Values))
                {
                    Dictionary<string, object> result = ParseFor(s, bytes, recordedExit);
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
            if (!s.Orphan) { return ResultText(s.Outcome, s.ExitCode, s.SeriesNext); }
            if (s.Outcome == null) { return Lang.T("ap.orphan.noresult") + (s.ExitCode == 5 ? "\n" + ResultText(null, 5) : ""); }
            long recordedExit;
            if (!((Json.StrictNumber)s.Outcome["exit"]).TryGetInt64(out recordedExit)) { return Lang.T("ap.orphan.noresult"); }
            return Lang.T("ap.orphan.result") + "\n" + ResultText(s.Outcome, s.ExitCode == 5 ? 5 : (int)recordedExit, false);
        }

        public static string ResultText(Dictionary<string, object> d, int exit)
        { return ResultText(d, exit, false); }

        public static string ResultText(Dictionary<string, object> d, int exit, bool seriesNext)
        {
            string code = Str(d, "code"), phase = Str(d, "phase");
            if (exit == 5 || Str(d, "terminal") == "ROLLBACK_FAILED") { return (d == null ? Lang.T("ap.noresult") + "\n" : "") + Lang.T("ap.result.ROLLBACK_FAILED") + (code.Length == 0 ? "" : " (" + code + ")"); }
            if (SafetyCode(d).Length != 0 || FormalStatus(d) == "CHANGED") { return Lang.F("ap.safety", SafetyCode(d).Length != 0 ? SafetyCode(d) : code, FormalText(FormalStatus(d))); }
            if (d == null) { return Lang.T("ap.noresult") + "\n" + (exit >= 0 && exit <= 5 ? Lang.T("ap.exit." + exit) : Lang.F("ap.exit.other", exit)) + "\n" + Lang.T("ap.seelog"); }
            if (phase == "EXISTING" || phase == "INTERRUPTED") { return Lang.F("ap.earlier", Str(d, "recorded_terminal")); }
            string text;
            if (phase == "FINAL" && code == "TRIAL_INSTALLED_AUDITED" && exit == 0) { text = Lang.T("ap.result.TRIAL_INSTALLED_AUDITED"); }
            else if (code == "AUTOPILOT_TARGET_LOCKED") { text = Lang.T("ap.lock"); }
            else if (exit == 4) { text = Lang.T(seriesNext ? "ap.result.DEFER.series" : "ap.result.DEFER"); }
            else if (TERMINAL_EXITS.ContainsKey(code) && code != "TRIAL_INSTALLED_AUDITED") { text = Lang.T("ap.result." + code); }
            else { text = Lang.T("ap.seelog"); }
            text = phase + " / " + code + " (" + exit.ToString(CultureInfo.InvariantCulture) + ")\n" + text;
            Dictionary<string, object> details = Object(d, "details");
            if (details != null) { text += "\n" + Str(details, "bound") + " = " + ((Json.StrictNumber)details["limit"]).Text; }
            return text;
        }

        // Immutable four-component budget value; no partially specified argv or unchecked addition.
        public sealed class Spend
        {
            public const long Limit = 1L << 42;
            public readonly long NetworkRequests, NetworkBytes, NexusRequests, DiskBytes;
            public static Spend Zero { get { return new Spend(0, 0, 0, 0); } }
            public Spend(long requests, long bytes, long nexus, long disk)
            {
                foreach (long value in new[] { requests, bytes, nexus, disk })
                { if (value < 0 || value > Limit) { throw new ArgumentOutOfRangeException("spend"); } }
                NetworkRequests = requests; NetworkBytes = bytes; NexusRequests = nexus; DiskBytes = disk;
            }
            public Spend Add(Spend other)
            { return new Spend(checked(NetworkRequests + other.NetworkRequests), checked(NetworkBytes + other.NetworkBytes),
                               checked(NexusRequests + other.NexusRequests), checked(DiskBytes + other.DiskBytes)); }
            public static bool TryRead(Dictionary<string, object> d, out Spend value)
            {
                value = null;
                if (!Keys(d, SUMMARY_COUNTERS)) { return false; }
                long[] values = new long[4];
                for (int i = 0; i < values.Length; i++)
                {
                    Json.StrictNumber number = d[SUMMARY_COUNTERS[i]] as Json.StrictNumber;
                    if (number == null || !Regex.IsMatch(number.Text, @"\A(?:0|[1-9][0-9]*)\z") ||
                        !number.TryGetInt64(out values[i]) || values[i] < 0 || values[i] > Limit) { return false; }
                }
                value = new Spend(values[0], values[1], values[2], values[3]);
                return true;
            }
            public string Arguments()
            {
                return " --series-spent-network-requests " + NetworkRequests.ToString(CultureInfo.InvariantCulture) +
                    " --series-spent-network-bytes " + NetworkBytes.ToString(CultureInfo.InvariantCulture) +
                    " --series-spent-nexus-requests " + NexusRequests.ToString(CultureInfo.InvariantCulture) +
                    " --series-spent-disk-bytes " + DiskBytes.ToString(CultureInfo.InvariantCulture);
            }
        }

        public static bool CanRetry(Session s)
        {
            if (s == null || s.Orphan || !s.Finished || s.ExitCode != 4 || s.Outcome == null) { return false; }
            Dictionary<string, object> d = s.Outcome;
            Spend counters;
            object reusable;
            if (Str(d, "schema") != "modops.autopilot-summary.v3" || Str(d, "terminal") != "DEFER" ||
                !Has(SERIES_RETRYABLE, Str(d, "code")) || Alarm(d, s.ExitCode) ||
                !Has(new[] { "PASS", "NOT_CONFIGURED" }, FormalStatus(d))) { return false; }
            return Str(d, "phase") == "FINAL" ? Spend.TryRead(Object(d, "counters"), out counters) :
                Str(d, "phase") == "REFUSED" && d.TryGetValue("run_reusable", out reusable) && reusable is bool && (bool)reusable &&
                d.ContainsKey("counters") && d["counters"] == null;
        }

        public enum WaitResult { End, Wait, Start }
        public static WaitResult Wait(TimeSpan elapsed, TimeSpan? quietSince, bool? guarded, out TimeSpan? nextQuiet)
        {
            nextQuiet = null;
            if (elapsed < TimeSpan.Zero || elapsed >= TimeSpan.FromHours(6) || !guarded.HasValue ||
                (quietSince.HasValue && (quietSince.Value < TimeSpan.Zero || quietSince.Value > elapsed))) { return WaitResult.End; }
            if (guarded.Value) { return WaitResult.Wait; }
            nextQuiet = quietSince ?? elapsed;
            return elapsed - nextQuiet.Value >= TimeSpan.FromMinutes(2) ? WaitResult.Start : WaitResult.Wait;
        }

        public static bool Guarded(IEnumerable<string> processNames)
        {
            if (processNames == null) { throw new ArgumentException("Missing process observation."); }
            bool guarded = false;
            foreach (string name in processNames)
            {
                if (string.IsNullOrEmpty(name)) { throw new ArgumentException("Invalid process observation."); }
                foreach (string pattern in GUARDED_TOOLS)
                {
                    string regex = "\\A" + Regex.Escape(pattern).Replace("\\*", ".*").Replace("\\?", ".") + "\\z";
                    if (Regex.IsMatch(name + ".exe", regex, RegexOptions.IgnoreCase | RegexOptions.CultureInvariant)) { guarded = true; }
                }
            }
            return guarded;
        }

        public static string Arguments(Session s)
        {
            return "autopilot --run " + CommandLine.Quote(s.RunDir) + " --downloads " + CommandLine.Quote(s.Downloads) +
                " --target-mo2 " + CommandLine.Quote(s.Target) + " --trial " + CommandLine.Quote(s.Label) + " --report " + CommandLine.Quote(s.SummaryPath) +
                (s.SeriesSpent == null ? "" : s.SeriesSpent.Arguments());
        }
    }

    // One window-owned series, never serialized into launcher settings. No filesystem I/O.
    public sealed class AutopilotSeries
    {
        public const int SERIES_MAX_RUNS = 5;
        public readonly object Ticket;
        readonly AutopilotRun.Session first;
        public string RunId { get; private set; }
        public int Runs { get; private set; }
        public AutopilotRun.Spend Total { get; private set; }
        bool accounted;
        public AutopilotSeries(object ticket, AutopilotRun.Session session)
        {
            if (ticket == null || session == null || session.SeriesSpent == null || session.SeriesSpent.Arguments() != AutopilotRun.Spend.Zero.Arguments())
            { throw new ArgumentException("A series starts with a user ticket and zero spend."); }
            Ticket = ticket; first = session.Snapshot(); RunId = first.RunId; Runs = 1; Total = AutopilotRun.Spend.Zero;
        }
        public bool Account(AutopilotRun.Session s)
        {
            if (accounted || s == null || s.RunId != RunId || !AutopilotRun.CanRetry(s)) { return false; }
            AutopilotRun.Spend used;
            if (AutopilotRun.Object(s.Outcome, "counters") == null) { used = AutopilotRun.Spend.Zero; }
            else if (!AutopilotRun.Spend.TryRead(AutopilotRun.Object(s.Outcome, "counters"), out used)) { return false; }
            try { Total = Total.Add(used); } catch (ArgumentOutOfRangeException) { return false; } catch (OverflowException) { return false; }
            accounted = true;
            return true;
        }
        public AutopilotRun.Session Next(string dataRoot, DateTime utc)
        {
            if (!accounted || Runs >= SERIES_MAX_RUNS) { return null; }
            Runs++; accounted = false; // count before construction/dispatch, even if either refuses
            AutopilotRun.Session next = AutopilotRun.NewSession(dataRoot, first.Target, first.Downloads, utc);
            next.SeriesSpent = Total; RunId = next.RunId;
            return next;
        }
    }
}
