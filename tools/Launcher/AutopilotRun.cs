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
            public bool ObservedLaunch;  // one observed launch in the dedicated instance (summary v4); never a series member
            public string StartedBy = ClickStart;  // who started the run: ClickStart, SeriesStart or RouteStart; the start record says so
            public string RequestId;  // the delegated request that started a route run; null for every other start (the start record carries it)
            public RouteBase AnchorBase;  // the accepted run and Restore states when an observed click or route run started; null: no anchor is written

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

        public const string ClickStart = "click", SeriesStart = "series", RouteStart = "route";

        // The runs and Restores that were accepted when an observed run started (route anchors, DelegatedRoute): run id to the canonical run-state JSON, Restore name
        // to the canonical Restore-state JSON, plus one listing of the press records (PressNames, ordinally sorted) and the sha256 that was computed from that same listing.
        public sealed class RouteBase
        {
            public readonly SortedDictionary<string, string> Runs = new SortedDictionary<string, string>(StringComparer.Ordinal);
            public readonly SortedDictionary<string, string> Restores = new SortedDictionary<string, string>(StringComparer.Ordinal);
            public string[] PressNames;
            public string PressesSha256;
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

        // The observed single run: the dedicated instance is its target and it carries no series budget, so no series can ever adopt it.
        public static Session NewObservedSession(string dataRoot, string autopilotRoot, string downloads, DateTime utc)
        {
            Session s = NewSession(dataRoot, autopilotRoot, downloads, utc);
            s.ObservedLaunch = true;
            return s;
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
            { "HARD_STOP", 1 }, { "FAIL", 1 }, { "ROLLBACK_FAILED", 5 }, { "DEFER", 4 }, { "RATE_LIMITED", 4 }, { "TRIAL_INSTALLED_AUDITED", 0 },
            { "TRIAL_INSTALLED_AUDIT_INCOMPLETE", 3 }, { "AUDIT_FINDINGS", 3 }, { "NOTHING_ELIGIBLE", 3 }, { "OVER_BUDGET", 3 },
            { "PINS_CONTRADICT", 3 }, { "PIN_INVALID", 3 }, { "ROUTE_WOULD_FETCH", 3 }, { "TOOL_MISSING", 3 },
            { "STOPPED", 3 }, { "CAP_REACHED", 3 }, { "AUTONOMY_DISABLED", 3 }, { "TRIAL_CODE_SIGNALS_ONLY", 3 }
        };
        public static readonly string[] SAFETY = { "FORMAL_SAVE_CHANGED", "FORMAL_SAVE_PROTECTION_FAILED", "AUTOPILOT_FILE_CHANGED", "AUTOPILOT_INTENT_AMBIGUOUS" };
        public static readonly string[] CAP_BOUNDS = { "target_entries", "stage_wall_seconds", "disk_bytes", "attempts", "network_requests",
            "nexus_requests", "network_bytes", "download_bytes", "archives", "exclusions", "prestate_bytes", "install_files", "extract_mib", "run_bytes", "rollback_binding_bytes", "preaudit_seconds" };
        public static readonly string[] SUMMARY_COUNTERS = { "network_requests", "network_bytes", "nexus_requests", "disk_bytes" };
        // Review S0-1 D8: the further shared budget items. A finished run's summary reports the first three beside the four; the fourth is the time the launcher measured.
        public static readonly string[] SERIES_EXTRA = { "download_bytes", "attempts", "exclusions", "stage_seconds" };
        public static readonly string[] SERIES_RETRYABLE = { "NO_OBSERVATION_OWNER_ACTIVE", "TOOLS_RUNNING" };
        public static readonly string[] FORMAL_STATUSES = { "PASS", "NOT_CONFIGURED", "CHANGED", "UNVERIFIED" };
        public static readonly string[] SUMMARY_CODES = {
            "HARD_STOP", "FAIL", "ROLLBACK_FAILED", "DEFER", "RATE_LIMITED", "TRIAL_INSTALLED_AUDITED", "TRIAL_INSTALLED_AUDIT_INCOMPLETE",
            "AUDIT_FINDINGS", "NOTHING_ELIGIBLE", "OVER_BUDGET", "PINS_CONTRADICT", "PIN_INVALID", "ROUTE_WOULD_FETCH", "TOOL_MISSING", "STOPPED", "CAP_REACHED", "AUTONOMY_DISABLED",
            "FORMAL_SAVE_CHANGED", "FORMAL_SAVE_PROTECTION_FAILED", "AUTOPILOT_FILE_CHANGED", "AUTOPILOT_INTENT_AMBIGUOUS",
            "PLAN_SEAL_REQUIRED", "PLAN_SEAL_STALE", "PLAN_SEAL_INVALID", "PLAN_SEAL_INVALIDATED", "PLAN_SEAL_MANUAL_SOURCE",
            "PLAN_SEAL_PROJECTION_MISMATCH", "PLAN_SEAL_PARENT_INVALID", "PLAN_SEAL_INTENT_UNRESOLVED", "PLAN_SEAL_CONTEXT_CONFLICT", "OWNER_ACTIVE",
            "HARD_STOP_INTERRUPTED", "FORMAL_BASELINE_INVALID", "FORMAL_BASELINE_SOURCE_MISMATCH", "ARCHIVE_CHANGED", "POLICY_ATTEMPTS_TOO_LOW", "LOOKUP_FAILED",
            "NO_OBSERVATION_OWNER_ACTIVE", "STAGE_DEFER", "TOOLS_RUNNING", "INSTALL_PLAN_STALE", "INSTALL_TARGET_CHANGED", "LOCALIZE_OWNER_ACTIVE", "FORMAL_BASELINE_MISMATCH", "FONT_ROW_MISMATCH",
            "FONT_SELECTION_CHANGED", "FONT_SELECTION_UNKNOWN", "FONT_STORE_UNAVAILABLE", "FONT_PATH_UNSAFE",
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
            "RUNTIME_BINDING_FAILED", "RUNTIME_CENSUS_LIMIT", "RUNTIME_CLEANUP_UNPROVEN", "RUNTIME_CLOSURE_UNOBSERVED", "RUNTIME_CRASH", "RUNTIME_ELEVATION_REQUESTED", "RUNTIME_EVIDENCE_CHANGED",
            "RUNTIME_EVIDENCE_INVALID", "RUNTIME_EVIDENCE_UNPINNED", "RUNTIME_INPUTS_INVALID", "RUNTIME_INSTANCE_UNPROVEN", "RUNTIME_JOB_BUSY",
            "RUNTIME_MARKER_INVALID", "RUNTIME_MEMBERSHIP_UNKNOWN", "RUNTIME_MO2_STARTUP_DIALOG", "RUNTIME_NATIVE_INCOMPLETE", "RUNTIME_NATIVE_REFUSED", "RUNTIME_OUTCOME_UNLISTED",
            "RUNTIME_OUTSIDE_WRITE", "RUNTIME_OWNER_ACTIVE", "RUNTIME_OWNER_INTERFERED", "RUNTIME_PLAN_INVALID", "RUNTIME_PREAUDIT_TIMING_MISSING",
            "RUNTIME_PROCESSES_REMAINING", "RUNTIME_PRODUCER_REFUSED", "RUNTIME_RECOVERY_GUARD_UNAVAILABLE", "RUNTIME_REGRESSION", "RUNTIME_RESTORE_BLOCKED",
            "RUNTIME_RESTORE_BUDGET", "RUNTIME_RESTORE_BUNDLE", "RUNTIME_RESTORE_DEFERRED", "RUNTIME_RESTORE_FAILED", "RUNTIME_RESTORE_PATH",
            "RUNTIME_RESTORE_PROTECTED", "RUNTIME_RESTORE_UNSCOPED", "RUNTIME_SEED_INI_CHANGED", "RUNTIME_SESSION_LOCKED", "RUNTIME_SIGNAL_UNQUALIFIED",
            "RUNTIME_SNAPSHOT_CHANGED", "RUNTIME_SNAPSHOT_INVALID", "RUNTIME_SNAPSHOT_LIMIT", "RUNTIME_STEAM_IN_JOB", "RUNTIME_TRIAL_LIMIT",
            "RUNTIME_TRIAL_PROFILE_CHANGED", "RUNTIME_TRIAL_UNSAFE", "RUNTIME_VERDICT_INCOMPLETE", "TRIAL_CODE_SIGNALS_ONLY"
        };

        // Summary v4 (a single observed run). Closed copies of tools/autopilot.py, drift-pinned by test_modops_autopilot.py.
        public const string SUMMARY_V4 = "modops.autopilot-summary.v4";
        public static readonly string[] RUNTIME_STATES = { "NOT_RUN", "DEFERRED", "CODE_SIGNALS_ONLY", "STOPPED", "RESTORE_PENDING", "RESTORE_FAILED" };
        public static readonly string[] FINAL_FAILURES = { "FAIL", "HARD_STOP", "ROLLBACK_FAILED" };
        public static readonly string[] ALARM_CODES = { "RUNTIME_CRASH", "RUNTIME_RESTORE_BLOCKED", "RUNTIME_CLEANUP_UNPROVEN",
            "RUNTIME_OUTSIDE_WRITE", "RUNTIME_INSTANCE_UNPROVEN", "RUNTIME_STEAM_IN_JOB" };
        // Review S0-3 H1: owner or modlist activity at the rollback entry is a non-mutating DEFER (the pending marker stays, nothing is written, no alarm); it is the one non-failure
        // terminal that may be recorded beside RESTORE_PENDING. A later, separately started Restore revalidates and restores. The copy of tools/autopilot.py RESTORE_DEFER.
        public static bool IsRestoreDeferral(Dictionary<string, object> d)
        { return d != null && Str(d, "terminal") == "DEFER" && Str(d, "code") == "RUNTIME_RESTORE_DEFERRED" && Str(d, "runtime") == "RESTORE_PENDING" && Str(d, "runtime_reason") == "MARKER_RETAINED"; }
        public static readonly int[] OBSERVED_EXITS = { 1, 3, 4, 5 };  // a launch-requested run never exits 0
        // runtime_reason -> the runtime states it may accompany
        public static readonly Dictionary<string, string[]> RUNTIME_REASONS = new Dictionary<string, string[]>(StringComparer.Ordinal) {
            { "NOT_REACHED", new[] { "NOT_RUN" } }, { "TABLE_P_REFUSED", new[] { "NOT_RUN" } }, { "PREPARE_REFUSED", new[] { "NOT_RUN" } }, { "REFUSED_BEFORE_LAUNCH", new[] { "NOT_RUN" } },
            { "OWNER_ACTIVE", new[] { "DEFERRED" } }, { "STEAM_NOT_RUNNING", new[] { "DEFERRED" } }, { "SESSION_LOCKED", new[] { "DEFERRED" } },
            { "JOB_BUSY", new[] { "DEFERRED" } }, { "OWNER_INTERFERED", new[] { "DEFERRED" } },
            { "CODE_SIGNALS_ONLY", new[] { "CODE_SIGNALS_ONLY" } },
            { "STOPPED", new[] { "STOPPED" } }, { "STOPPED_AFTER_LAUNCH", new[] { "STOPPED" } }, { "CAP_REACHED", new[] { "STOPPED" } },
            { "CAP_REACHED_AFTER_LAUNCH", new[] { "STOPPED" } }, { "OBSERVATION_REFUSED", new[] { "STOPPED" } },
            { "MARKER_RETAINED", new[] { "RESTORE_PENDING" } }, { "MARKER_STATE_UNKNOWN", new[] { "RESTORE_PENDING" } },
            { "RESTORE_FAILED", new[] { "RESTORE_FAILED" } }, { "RESTORE_NOT_VERIFIED", new[] { "RESTORE_FAILED" } },
            { "CLOSURE_UNOBSERVED", new[] { "CODE_SIGNALS_ONLY", "DEFERRED", "STOPPED" } }, { "CLOSURE_FAILED", new[] { "CODE_SIGNALS_ONLY", "DEFERRED", "STOPPED" } }
        };
        // "<runtime>/<runtime_reason>" -> the Lang key of the fixed guidance (RESTORE_GUIDANCE of tools/autopilot.py); every other pair has none
        public static readonly Dictionary<string, string> RESTORE_GUIDANCE = new Dictionary<string, string>(StringComparer.Ordinal) {
            { "RESTORE_PENDING/MARKER_RETAINED", "ap.guidance.pending" }, { "RESTORE_FAILED/RESTORE_FAILED", "ap.guidance.pending" },
            { "RESTORE_PENDING/MARKER_STATE_UNKNOWN", "ap.guidance.unknown" }, { "RESTORE_FAILED/RESTORE_NOT_VERIFIED", "ap.guidance.notverified" }
        };

        public static Dictionary<string, object> Object(Dictionary<string, object> d, string key)
        { object v; return d != null && d.TryGetValue(key, out v) ? v as Dictionary<string, object> : null; }
        static bool Keys(Dictionary<string, object> d, params string[] keys)
        { return d != null && d.Count == keys.Length && new HashSet<string>(d.Keys, StringComparer.Ordinal).SetEquals(keys); }
        static bool Has(string[] values, string value) { return Array.IndexOf(values, value) >= 0; }
        static string Str(Dictionary<string, object> d, string key) { return d == null ? "" : Json.Str(d, key); }

        // The v3 summary of a run started with the series flags: the only shape a series member may use.
        public static Dictionary<string, object> ParseSummary(byte[] bytes, int exit)
        { string refusal; return ParseSummary(bytes, exit, SummaryMode.Series, out refusal); }

        public static Dictionary<string, object> ParseSummary(byte[] bytes, int exit, out string refusal)
        { return ParseSummary(bytes, exit, SummaryMode.Series, out refusal); }

        // The v2 summary of a run started without the flags (an older launcher, a restored record or the CLI). Never a series decision.
        public static Dictionary<string, object> ParseLegacySummary(byte[] bytes, int exit)
        { string refusal; return ParseSummary(bytes, exit, SummaryMode.Legacy, out refusal); }

        // The v4 summary of a single observed run (it is never a series member and never retried). v4 only: a v2 or v3 file is not read for it.
        public static Dictionary<string, object> ParseObservedSummary(byte[] bytes, int exit)
        { string refusal; return ParseSummary(bytes, exit, SummaryMode.Observed, out refusal); }

        enum SummaryMode { Legacy, Series, Observed }

        static Dictionary<string, object> ParseSummary(byte[] bytes, int exit, SummaryMode mode, out string refusal)
        {
            refusal = "SUMMARY_INVALID";
            bool legacy = mode == SummaryMode.Legacy, observed = mode == SummaryMode.Observed;
            try
            {
                Dictionary<string, object> d = Json.ParseStrictObject(bytes, 4096, 4, 64);
                string[] keys = { "schema", "honesty", "phase", "terminal", "recorded_terminal", "exit", "code", "runtime", "finalized", "run_reusable", "details", "formal_saves", "formal_baseline_source" };
                if (!Keys(d, legacy ? keys : new List<string>(keys) { observed ? "runtime_reason" : "counters" }.ToArray())) { return null; }
                string phase = Str(d, "phase"), code = Str(d, "code"), terminal = Str(d, "terminal");
                long number;
                Json.StrictNumber ex = d["exit"] as Json.StrictNumber;
                if (ex == null || !Regex.IsMatch(ex.Text, @"\A(?:0|[1-9][0-9]*)\z") || !ex.TryGetInt64(out number) || number != exit ||
                    Str(d, "schema") != (legacy ? "modops.autopilot-summary.v2" : observed ? SUMMARY_V4 : "modops.autopilot-summary.v3") ||
                    Str(d, "honesty") != HONESTY || (!observed && Str(d, "runtime") != "NOT_RUN") || !Has(SUMMARY_CODES, code) ||
                    !(d["finalized"] is bool) || (bool)d["finalized"] != (phase == "FINAL") || !(d["run_reusable"] is bool)) { return null; }
                string[] states;
                if (observed)
                {
                    // the pair is checked against the closed table the CLI uses; a launch-requested run never exits 0
                    if (!Has(RUNTIME_STATES, Str(d, "runtime")) || !RUNTIME_REASONS.TryGetValue(Str(d, "runtime_reason"), out states) || !Has(states, Str(d, "runtime"))) { return null; }
                    if (exit == 0) { refusal = "OBSERVED_EXIT_ZERO"; return null; }
                    if (phase == "FINAL" || phase == "REFUSED")
                    {
                        bool signals = Str(d, "runtime") == "CODE_SIGNALS_ONLY" && Str(d, "runtime_reason") == "CODE_SIGNALS_ONLY";
                        if ((terminal == "TRIAL_CODE_SIGNALS_ONLY") != signals) { return null; }
                        if ((Str(d, "runtime") == "RESTORE_PENDING" || Str(d, "runtime") == "RESTORE_FAILED") && !Has(FINAL_FAILURES, terminal) &&
                            !(Str(d, "runtime") == "RESTORE_PENDING" && terminal == "DEFER" && code == "RUNTIME_RESTORE_DEFERRED")) { return null; }
                    }
                }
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
                if (!legacy && !observed && (phase == "FINAL" ? !Spend.TryRead(Object(d, "counters"), out counters) : d["counters"] != null)) { return null; }
                Dictionary<string, object> cap = Object(d, "details");
                Json.StrictNumber capLimit = cap != null && cap.ContainsKey("limit") ? cap["limit"] as Json.StrictNumber : null;
                bool exhausted = !legacy && !observed && terminal == "CAP_REACHED" && code == "CAP_REACHED" && cap != null &&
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
                if (!s.Orphan) { return s.ObservedLaunch ? ParseObservedSummary(bytes, exit) : ParseFor(s, bytes, exit); }
                // A restored run lost its stdout reader. Its summary, not a broken-pipe exit, carries the result.
                // The restored record says which schema to expect: an observed run reads v4 only, any other run v3 or v2 only.
                foreach (int recordedExit in s.ObservedLaunch ? new HashSet<int>(OBSERVED_EXITS) : new HashSet<int>(TERMINAL_EXITS.Values))
                {
                    Dictionary<string, object> result = s.ObservedLaunch ? ParseObservedSummary(bytes, recordedExit) : ParseFor(s, bytes, recordedExit);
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
        { return exit == 5 || Str(d, "terminal") == "ROLLBACK_FAILED" || SafetyCode(d).Length != 0 || FormalStatus(d) == "CHANGED" || RuntimeAlarm(d); }

        // A launch that crashed, or that left the dedicated instance blocked, always alarms (the listed codes, and as a superset the two blocked runtime states).
        static bool RuntimeAlarm(Dictionary<string, object> d)
        {
            return Has(ALARM_CODES, Str(d, "code")) || Has(ALARM_CODES, Str(Object(d, "details"), "code")) ||
                (Str(d, "runtime") == "RESTORE_PENDING" && !IsRestoreDeferral(d)) || Str(d, "runtime") == "RESTORE_FAILED";
        }

        // An observed session that ended with no readable summary and an exit outside {3, 4} (refused or stopped before a result) is never a quiet result.
        public static bool ObservedNoSummary(Session s, int exit)
        { return s != null && s.ObservedLaunch && s.Outcome == null && exit != 3 && exit != 4; }

        public static bool Alarm(Session s)
        { return s != null && (Alarm(s.Outcome, s.ExitCode) || ObservedNoSummary(s, s.ExitCode)); }

        public static string Guidance(string key) { return Lang.English ? Lang.T(key) : Lang.Both(key); }

        static bool IsObserved(Dictionary<string, object> d) { return Str(d, "schema") == SUMMARY_V4; }

        // The fixed guidance of the (runtime, reason) pair, else the generic Restore pointer for every state or code that may keep the pending marker.
        static string RestoreRoute(Dictionary<string, object> d)
        {
            string key, runtime = Str(d, "runtime"), code = Str(d, "code");
            if (RESTORE_GUIDANCE.TryGetValue(runtime + "/" + Str(d, "runtime_reason"), out key)) { return Guidance(key); }
            if (runtime == "RESTORE_PENDING" || runtime == "RESTORE_FAILED" || code == "AUTOPILOT_LAUNCH_RESTORE_PENDING" || code == "RUNTIME_CLEANUP_UNPROVEN" ||
                code.StartsWith("RUNTIME_RESTORE_", StringComparison.Ordinal)) { return Lang.T("ap.restore.generic"); }
            return null;
        }

        // A DEFER of an observed run, from the recorded launch evidence and not from the terminal alone; null leaves the plain DEFER text (nothing proven about the install).
        static string DeferText(Dictionary<string, object> d)
        {
            if (Str(d, "terminal") != "DEFER" || Str(d, "runtime") == "NOT_RUN") { return null; }
            if (IsRestoreDeferral(d)) { return Lang.T("ap.defer.restore"); }
            string reason = Str(d, "runtime_reason");
            if (Str(d, "runtime") == "DEFERRED")
            {
                if (reason == "OWNER_INTERFERED") { return Lang.T("ap.defer.interfered"); }
                if (reason == "OWNER_ACTIVE" || reason == "STEAM_NOT_RUNNING" || reason == "SESSION_LOCKED" || reason == "JOB_BUSY") { return Lang.T("ap.defer.notlaunched"); }
            }
            return Lang.T("ap.defer.unknown");
        }

        static string ObservedLines(Dictionary<string, object> d)
        {
            string lines = "\n" + Lang.F("ap.runtime", Str(d, "runtime"), Str(d, "runtime_reason")), route = RestoreRoute(d);
            return route == null ? lines : lines + "\n" + route;
        }

        // What an observed session says when its summary could not be read (a missing, malformed or refused file, an exit 0 included): never a result.
        static string UnreadableObserved(Session s, int exit, string text)
        {
            if (!s.ObservedLaunch || s.Outcome != null) { return text; }
            string extra = Lang.T("ap.summary.unreadable");
            if (ObservedNoSummary(s, exit)) { extra += "\n" + Lang.T("ap.restore.generic"); }
            else if (exit == 4) { extra += "\n" + Lang.T("ap.defer.unknown"); }
            return extra + "\n" + text;
        }

        public static string ResultText(Session s)
        {
            if (!s.Orphan) { return UnreadableObserved(s, s.ExitCode, ResultText(s.Outcome, s.ExitCode, s.SeriesSpent != null && !s.ObservedLaunch)); }
            if (s.Outcome == null) { return UnreadableObserved(s, s.ExitCode, Lang.T("ap.orphan.noresult") + (s.ExitCode == 5 ? "\n" + ResultText(null, 5) : "")); }
            long recordedExit;
            if (!((Json.StrictNumber)s.Outcome["exit"]).TryGetInt64(out recordedExit)) { return Lang.T("ap.orphan.noresult"); }
            return Lang.T("ap.orphan.result") + "\n" + ResultText(s.Outcome, s.ExitCode == 5 ? 5 : (int)recordedExit, false);
        }

        public static string ResultText(Dictionary<string, object> d, int exit)
        { return ResultText(d, exit, false); }

        // carried: the run carries a shared budget (review S0-1 D8), so its Start is a fresh run that takes the budget over (D7); it never means that a run starts by itself
        public static string ResultText(Dictionary<string, object> d, int exit, bool carried)
        {
            string text = BaseResultText(d, exit, carried);
            return IsObserved(d) ? text + ObservedLines(d) : text;
        }

        static string BaseResultText(Dictionary<string, object> d, int exit, bool carried)
        {
            string code = Str(d, "code"), phase = Str(d, "phase");
            if (exit == 5 || Str(d, "terminal") == "ROLLBACK_FAILED") { return (d == null ? Lang.T("ap.noresult") + "\n" : "") + Lang.T("ap.result.ROLLBACK_FAILED") + (code.Length == 0 ? "" : " (" + code + ")"); }
            if (SafetyCode(d).Length != 0 || FormalStatus(d) == "CHANGED") { return Lang.F("ap.safety", SafetyCode(d).Length != 0 ? SafetyCode(d) : code, FormalText(FormalStatus(d))); }
            if (d == null) { return Lang.T("ap.noresult") + "\n" + (exit >= 0 && exit <= 5 ? Lang.T("ap.exit." + exit) : Lang.F("ap.exit.other", exit)) + "\n" + Lang.T("ap.seelog"); }
            if (phase == "EXISTING" || phase == "INTERRUPTED") { return Lang.F("ap.earlier", Str(d, "recorded_terminal")); }
            string text;
            if (phase == "FINAL" && code == "TRIAL_INSTALLED_AUDITED" && exit == 0) { text = Lang.T("ap.result.TRIAL_INSTALLED_AUDITED"); }
            else if (code == "AUTOPILOT_TARGET_LOCKED") { text = Lang.T("ap.lock"); }
            else if (code == "RATE_LIMITED" && exit == 4) { text = Lang.T("ap.result.RATE_LIMITED"); }
            else if (exit == 4) { text = (IsObserved(d) ? DeferText(d) : null) ?? Lang.T(carried ? "ap.result.DEFER.series" : "ap.result.DEFER"); }
            else if (TERMINAL_EXITS.ContainsKey(code) && code != "TRIAL_INSTALLED_AUDITED") { text = Lang.T("ap.result." + code); }
            else if (IsObserved(d) && TERMINAL_EXITS.ContainsKey(Str(d, "terminal")) && Str(d, "terminal") != "TRIAL_INSTALLED_AUDITED") { text = Lang.T("ap.result." + Str(d, "terminal")); }
            else { text = Lang.T("ap.seelog"); }
            text = phase + " / " + code + " (" + exit.ToString(CultureInfo.InvariantCulture) + ")\n" + text;
            Dictionary<string, object> details = Object(d, "details");
            if (details != null) { text += "\n" + Str(details, "bound") + " = " + ((Json.StrictNumber)details["limit"]).Text; }
            return text;
        }

        // Immutable budget value; no partially specified argv or unchecked addition. Review S0-1 D8: the four summary counters (requests, bytes, Nexus requests, disk) are always
        // carried; the run's own download bytes, attempts and exclusions and the stage seconds that earlier runs used are carried too, so that every shared budget item of amendment
        // item (b) (request, byte, disk, time, attempt, exclusion) persists across fresh runs. The extra items appear in the argv only when they are not zero.
        public sealed class Spend
        {
            public const long Limit = 1L << 42;
            public readonly long NetworkRequests, NetworkBytes, NexusRequests, DiskBytes, DownloadBytes, Attempts, Exclusions, StageSeconds;
            public static Spend Zero { get { return new Spend(0, 0, 0, 0); } }
            public Spend(long requests, long bytes, long nexus, long disk) : this(requests, bytes, nexus, disk, 0, 0, 0, 0) { }
            public Spend(long requests, long bytes, long nexus, long disk, long download, long attempts, long exclusions, long seconds)
            {
                foreach (long value in new[] { requests, bytes, nexus, disk, download, attempts, exclusions, seconds })
                { if (value < 0 || value > Limit) { throw new ArgumentOutOfRangeException("spend"); } }
                NetworkRequests = requests; NetworkBytes = bytes; NexusRequests = nexus; DiskBytes = disk;
                DownloadBytes = download; Attempts = attempts; Exclusions = exclusions; StageSeconds = seconds;
            }
            public Spend Add(Spend other)
            { return new Spend(checked(NetworkRequests + other.NetworkRequests), checked(NetworkBytes + other.NetworkBytes),
                               checked(NexusRequests + other.NexusRequests), checked(DiskBytes + other.DiskBytes),
                               checked(DownloadBytes + other.DownloadBytes), checked(Attempts + other.Attempts),
                               checked(Exclusions + other.Exclusions), checked(StageSeconds + other.StageSeconds)); }
            public static bool TryRead(Dictionary<string, object> d, out Spend value)
            {
                value = null;
                if (d == null) { return false; }
                foreach (string key in d.Keys) { if (Array.IndexOf(SUMMARY_COUNTERS, key) < 0 && Array.IndexOf(SERIES_EXTRA, key) < 0) { return false; } }
                foreach (string key in SUMMARY_COUNTERS) { if (!d.ContainsKey(key)) { return false; } }
                long[] values = new long[8];
                for (int i = 0; i < values.Length; i++)
                {
                    string key = i < 4 ? SUMMARY_COUNTERS[i] : SERIES_EXTRA[i - 4];
                    if (!d.ContainsKey(key)) { continue; }
                    Json.StrictNumber number = d[key] as Json.StrictNumber;
                    if (number == null || !Regex.IsMatch(number.Text, @"\A(?:0|[1-9][0-9]*)\z") ||
                        !number.TryGetInt64(out values[i]) || values[i] < 0 || values[i] > Limit) { return false; }
                }
                value = new Spend(values[0], values[1], values[2], values[3], values[4], values[5], values[6], values[7]);
                return true;
            }
            // The durable records (the continuation binding, the transfer): exactly the eight counters, each a strict number. A missing counter is no zero and an unknown key is no
            // counter (review S0-2 E5). TryRead above stays what it is: the summary parser, where the four extras are optional.
            public static bool TryReadExact(Dictionary<string, object> d, out Spend value)
            {
                value = null;
                if (d == null || d.Count != SUMMARY_COUNTERS.Length + SERIES_EXTRA.Length) { return false; }
                foreach (string key in SUMMARY_COUNTERS) { if (!d.ContainsKey(key)) { return false; } }
                foreach (string key in SERIES_EXTRA) { if (!d.ContainsKey(key)) { return false; } }
                return TryRead(d, out value);
            }
            public string Arguments()
            {
                return " --series-spent-network-requests " + NetworkRequests.ToString(CultureInfo.InvariantCulture) +
                    " --series-spent-network-bytes " + NetworkBytes.ToString(CultureInfo.InvariantCulture) +
                    " --series-spent-nexus-requests " + NexusRequests.ToString(CultureInfo.InvariantCulture) +
                    " --series-spent-disk-bytes " + DiskBytes.ToString(CultureInfo.InvariantCulture) +
                    (DownloadBytes == 0 ? "" : " --series-spent-download-bytes " + DownloadBytes.ToString(CultureInfo.InvariantCulture)) +
                    (Attempts == 0 ? "" : " --series-spent-attempts " + Attempts.ToString(CultureInfo.InvariantCulture)) +
                    (Exclusions == 0 ? "" : " --series-spent-exclusions " + Exclusions.ToString(CultureInfo.InvariantCulture)) +
                    (StageSeconds == 0 ? "" : " --series-spent-stage-seconds " + StageSeconds.ToString(CultureInfo.InvariantCulture));
            }
            public Dictionary<string, object> ToObject()
            {
                return new Dictionary<string, object> { { "network_requests", NetworkRequests }, { "network_bytes", NetworkBytes }, { "nexus_requests", NexusRequests }, { "disk_bytes", DiskBytes },
                    { "download_bytes", DownloadBytes }, { "attempts", Attempts }, { "exclusions", Exclusions }, { "stage_seconds", StageSeconds } };
            }
        }

        public static bool CanRetry(Session s)
        {
            if (s == null || s.Orphan || !s.Finished || s.ExitCode != 4 || s.Outcome == null) { return false; }
            return RetryableOutcome(s.Outcome);
        }

        // The retryable shape of a validated v3 summary: a DEFER of owner or tool activity with a clean formal status. Its terminal DEFER is the exit 4 (ParseSummary pairs them).
        public static bool RetryableOutcome(Dictionary<string, object> d)
        {
            if (d == null) { return false; }
            Spend counters;
            object reusable;
            if (Str(d, "schema") != "modops.autopilot-summary.v3" || Str(d, "terminal") != "DEFER" ||
                !Has(SERIES_RETRYABLE, Str(d, "code")) || Alarm(d, 4) ||
                !Has(new[] { "PASS", "NOT_CONFIGURED" }, FormalStatus(d))) { return false; }
            return Str(d, "phase") == "FINAL" ? Spend.TryRead(Object(d, "counters"), out counters) :
                Str(d, "phase") == "REFUSED" && d.TryGetValue("run_reusable", out reusable) && reusable is bool && (bool)reusable &&
                d.ContainsKey("counters") && d["counters"] == null;
        }

        // The observed-launch policy path alone (the three required paths stay StartAllowed's business).
        public static bool ObservedHonoured(Dictionary<string, object> status)
        {
            Dictionary<string, object> row = Object(Object(status, "code_paths"), "observed_launch");
            object honoured;
            return row != null && row.TryGetValue("honoured", out honoured) && honoured is bool && (bool)honoured;
        }

        // null when the observed-launch checkbox may be on and Start may go on, else the first failing guard (Lang key ap.observed.off.<code>).
        // The checkbox and the Start continuation both ask this one function. dedicatedOk: null = no dedicated root or never checked, false = the check failed.
        public static string ObservedGuard(Dictionary<string, object> status, bool? dedicatedOk, bool baselineExists, bool occupied, bool seriesActive)
        {
            if (occupied || seriesActive) { return "BUSY"; }
            if (status == null || Object(status, "code_paths") == null) { return "STATUS"; }
            if (!ObservedHonoured(status)) { return "NOT_HONOURED"; }
            if (!dedicatedOk.HasValue) { return "DEDICATED_UNSET"; }
            if (!dedicatedOk.Value) { return "DEDICATED_INVALID"; }
            if (!baselineExists) { return "BASELINE"; }
            return null;
        }

        // ---- the durable continuation binding (review S0-1 D7 and D8). A series member that ends at DEFER ends there, visibly: the launcher waits for nothing and starts nothing.
        // What a later run may take over is the shared budget, carried in this binding: <data>\autopilot\continuation.json, the trial inputs it belongs to and the spending of every
        // item of amendment item (b). The owner's next explicit start of the same inputs is the explicit Continue; it revalidates everything as a fresh run and carries the spending.
        // A binding that is present but unreadable or malformed refuses the start (a budget that cannot be read is not a budget of zero). A run that ends in any other way, and the
        // owner's Cancel, remove it. Review S0-2 E6: the binding is never consumed in one step. The run that takes it over is named by a durable transfer record (below) that is
        // written first and settled from that run's own summary, so a launcher failure at any point never reads as a new series of zero spending.
        public const string ContinuationSchema = "modops.autopilot-continuation.v1";

        public static string ContinuationPath(string dataRoot) { return Path.Combine(Path.Combine(dataRoot, "autopilot"), "continuation.json"); }

        public static void WriteContinuation(string dataRoot, string target, string downloads, string runId, Spend spent)
        {
            if (string.IsNullOrEmpty(target) || string.IsNullOrEmpty(downloads) || string.IsNullOrEmpty(runId) || spent == null) { throw new ArgumentException("A continuation binds inputs, a run and a spend."); }
            Json.WriteObject(ContinuationPath(dataRoot), new Dictionary<string, object> { { "schema", ContinuationSchema }, { "target", target }, { "downloads", downloads },
                { "run_id", runId }, { "spent", spent.ToObject() } });
        }

        // Review S0-4 K1: the one validator of the continuation document. Both readers below go through it, so a binding is trusted by the same rules whichever question is asked of it:
        // exactly the five keys, the schema, the two input identities and the run identity each a nonempty string (a null, a number or any other type is invalid, never an empty
        // value read as "another run"), the run identity in the syntax of a run id, and exactly the eight counters.
        sealed class Binding { public string Target, Downloads, RunId; public Spend Spent; }

        // null: no binding (`binding` stays null) or one that is the exact shape (`binding`). Otherwise a fixed code: CONTINUATION_UNREADABLE (not a plain file, over its limit) or
        // CONTINUATION_INVALID (not the exact shape).
        static string ReadBinding(string dataRoot, out Binding binding)
        {
            binding = null;
            string path = ContinuationPath(dataRoot);
            Entry entry = Inspect(path);
            if (!entry.Pending) { return null; }
            if (!entry.PlainFile || entry.Error != null) { return "CONTINUATION_UNREADABLE"; }
            try
            {
                Dictionary<string, object> d = Json.ParseStrictObject(ReadPlain(path, 4096), 4096, 4, 64);
                if (!Keys(d, "schema", "target", "downloads", "run_id", "spent")) { return "CONTINUATION_INVALID"; }
                string schema = d["schema"] as string, target = d["target"] as string, downloads = d["downloads"] as string, run = d["run_id"] as string;
                if (schema != ContinuationSchema || string.IsNullOrEmpty(target) || string.IsNullOrEmpty(downloads) || run == null ||
                    !Regex.IsMatch(run, @"\Arun-[0-9]{8}T[0-9]{9}Z-[0-9a-f]{8}\z")) { return "CONTINUATION_INVALID"; }
                Spend spent;
                if (!Spend.TryReadExact(Object(d, "spent"), out spent)) { return "CONTINUATION_INVALID"; }
                binding = new Binding { Target = target, Downloads = downloads, RunId = run, Spent = spent };
                return null;
            }
            catch (Exception) { return "CONTINUATION_INVALID"; }
        }

        // null: nothing is carried (no binding, or one for other inputs; `carried` stays null) or the spend of the binding for exactly these inputs (`carried`). A fixed code when the
        // binding cannot be trusted (ReadBinding).
        public static string ReadContinuation(string dataRoot, string target, string downloads, out Spend carried)
        {
            carried = null;
            Binding binding;
            string problem = ReadBinding(dataRoot, out binding);
            if (problem != null) { return problem; }
            if (binding != null && string.Equals(binding.Target, target, StringComparison.OrdinalIgnoreCase) && string.Equals(binding.Downloads, downloads, StringComparison.OrdinalIgnoreCase)) { carried = binding.Spent; }
            return null;
        }

        // Review S0-3 H2: the spend of the binding when it names exactly this run (`spent` is null when there is no binding or it names another run); a fixed code when a binding is there
        // and cannot be trusted (ReadBinding: review S0-4 K1, a binding that is not the exact shape is never read as another run's).
        public static string ReadContinuationOfRun(string dataRoot, string runId, out Spend spent)
        { return ReadContinuationOfRun(dataRoot, runId, null, null, out spent); }

        // Review S0-5 L2: a binding is the completed settlement of a transfer only when its run id (ordinal), its target and its downloads (ordinal, ignoring case, as ReadContinuation
        // compares them) all name that transfer. With target and downloads given, a binding that names this run but other inputs is CONTINUATION_INVALID, never this run's spend and
        // never another run's: a settlement that met it would leave a binding for other inputs behind and the next start for the transfer's inputs would begin at zero.
        public static string ReadContinuationOfRun(string dataRoot, string runId, string target, string downloads, out Spend spent)
        {
            spent = null;
            Binding binding;
            string problem = ReadBinding(dataRoot, out binding);
            if (problem != null) { return problem; }
            if (binding != null && string.Equals(binding.RunId, runId, StringComparison.Ordinal))
            {
                if ((target != null && !string.Equals(binding.Target, target, StringComparison.OrdinalIgnoreCase)) ||
                    (downloads != null && !string.Equals(binding.Downloads, downloads, StringComparison.OrdinalIgnoreCase))) { return "CONTINUATION_INVALID"; }
                spent = binding.Spent;
            }
            return null;
        }

        // false when the binding is there and could not be removed (the caller must not start from a budget it cannot reset).
        public static bool ClearContinuation(string dataRoot)
        {
            try
            {
                string path = ContinuationPath(dataRoot);
                if (!Inspect(path).Pending) { return true; }
                File.Delete(path);
                return !Inspect(path).Pending;
            }
            catch (Exception) { return false; }
        }

        // ---- the durable transfer of the shared budget (review S0-2 E6). A click Start writes <data>\autopilot\transfer.json, bound to the new run and holding the baseline that run
        // starts with, BEFORE anything else of the start is done. It stays until the end of that run is settled from facts that outlive the launcher: the run's own validated
        // summary. A retryable DEFER writes the continuation binding (baseline + what the run spent) and then removes the transfer; every other observed end, and the owner's Stop or
        // Cancel, remove the binding and then the transfer; an end that was not observed, a summary that cannot be read for a restored run and every failed write leave the
        // transfer in place. While one is in place a Start settles it first and refuses (a fixed TRANSFER_* code) when it cannot: a failed handoff is never a budget of zero.
        public const string TransferSchema = "modops.autopilot-transfer.v1";

        public static string TransferPath(string dataRoot) { return Path.Combine(Path.Combine(dataRoot, "autopilot"), "transfer.json"); }

        public static void WriteTransfer(string dataRoot, Session s)
        {
            if (s == null || s.SeriesSpent == null || s.ObservedLaunch || string.IsNullOrEmpty(s.RunId) || string.IsNullOrEmpty(s.Target) || string.IsNullOrEmpty(s.Downloads))
            { throw new ArgumentException("A transfer binds inputs, a series run and its baseline."); }
            Json.WriteObject(TransferPath(dataRoot), new Dictionary<string, object> { { "schema", TransferSchema }, { "target", s.Target }, { "downloads", s.Downloads }, { "run_id", s.RunId },
                { "started_utc", s.StartedUtc.ToString("o", CultureInfo.InvariantCulture) }, { "spent", s.SeriesSpent.ToObject() } });
        }

        // null: no transfer (session stays null) or a valid one (session is the run it names, as a restored session that carries the baseline); else a fixed code.
        public static string ReadTransfer(string dataRoot, out Session session)
        {
            session = null;
            string path = TransferPath(dataRoot);
            Entry entry = Inspect(path);
            if (!entry.Pending) { return null; }
            if (!entry.PlainFile || entry.Error != null) { return "TRANSFER_UNREADABLE"; }
            try
            {
                Dictionary<string, object> d = Json.ParseStrictObject(ReadPlain(path, 4096), 4096, 4, 64);
                string run = Str(d, "run_id");
                DateTime started;
                Spend baseline;
                if (!Keys(d, "schema", "target", "downloads", "run_id", "started_utc", "spent") || Str(d, "schema") != TransferSchema || Str(d, "target").Length == 0 || Str(d, "downloads").Length == 0 ||
                    !Regex.IsMatch(run, @"\Arun-[0-9]{8}T[0-9]{9}Z-[0-9a-f]{8}\z") ||
                    !DateTime.TryParseExact(Str(d, "started_utc"), "o", CultureInfo.InvariantCulture, DateTimeStyles.RoundtripKind, out started) || started.Kind != DateTimeKind.Utc ||
                    !Spend.TryReadExact(Object(d, "spent"), out baseline)) { return "TRANSFER_INVALID"; }
                string root = Path.Combine(dataRoot, "autopilot");
                session = new Session { RunId = run, RunDir = Path.Combine(root, run), SummaryPath = Path.Combine(root, run + ".summary.json"), Label = "", Target = Str(d, "target"),
                    Downloads = Str(d, "downloads"), StartedUtc = started, SeriesSpent = baseline, SummaryAbsent = true, Orphan = true };
                return null;
            }
            catch (Exception) { return "TRANSFER_INVALID"; }
        }

        // false when the transfer is there and could not be removed.
        public static bool ClearTransfer(string dataRoot)
        {
            try
            {
                string path = TransferPath(dataRoot);
                if (!Inspect(path).Pending) { return true; }
                File.Delete(path);
                return !Inspect(path).Pending;
            }
            catch (Exception) { return false; }
        }

        static string DropBudget(string dataRoot)
        {
            if (!ClearContinuation(dataRoot)) { return "CONTINUATION_UNCLEARED"; }
            return ClearTransfer(dataRoot) ? null : "TRANSFER_UNCLEARED";
        }

        // Review S0-4 K2: when a run ended is one durable fact, the last write of its own summary (the file the launcher read its result from), bounded above by observation.
        // Live and restored members use the same value, never settlement time, so a retry cannot add run time. Preserve a pre-start timestamp for Account to refuse;
        // clamping it to the start would hide a negative duration. A summary that is not a plain file has no end: false.
        static bool TryRunEnded(Session run, DateTime observedUtc, out DateTime ended)
        {
            ended = default(DateTime);
            try
            {
                Entry entry = Inspect(run.SummaryPath);
                if (!entry.Pending || !entry.PlainFile || entry.Error != null) { return false; }
                DateTime written = File.GetLastWriteTimeUtc(run.SummaryPath);
                DateTime bounded = written > observedUtc ? observedUtc : written;
                ended = bounded;
                return true;
            }
            catch (Exception) { return false; }
        }

        // Settles the transfer when the run it names has ended. ended: that run's finished session in this launcher, or null when the launcher lost it (a restart, a crash between
        // the run's end and this call): then the run's own summary is read from disk. ownerEnded: the owner stopped or cancelled the series. endRecorded: the launcher recorded the
        // end (its state was saved). null: settled, or nothing to settle. Otherwise a fixed code and the transfer stays, so the next Start settles it again or refuses.
        public static string SettleTransfer(string dataRoot, Session ended, bool ownerEnded, bool endRecorded)
        { return SettleTransfer(dataRoot, ended, ownerEnded, endRecorded, DateTime.UtcNow); }

        // observedUtc: the moment the settlement looks at the run. It only bounds the end of the run (TryRunEnded); it is never charged as time the run spent.
        public static string SettleTransfer(string dataRoot, Session ended, bool ownerEnded, bool endRecorded, DateTime observedUtc)
        {
            Session baseline;
            string problem = ReadTransfer(dataRoot, out baseline);
            if (problem != null) { return problem; }
            if (baseline == null) { return null; }
            if (ended != null && ended.RunId != baseline.RunId) { return "TRANSFER_OTHER_RUN"; }
            if (ownerEnded) { return DropBudget(dataRoot); }
            if (!endRecorded) { return "TRANSFER_END_UNRECORDED"; }
            Session member = ended;
            if (member == null)
            {
                Dictionary<string, object> outcome = ReadSummary(baseline, -1);
                if (outcome == null) { return "TRANSFER_RUN_UNRESOLVED"; }
                member = baseline.Snapshot();
                member.Outcome = outcome; member.Finished = true;
            }
            // Review S0-3 H2: a transfer is discarded only by a validated, resolved outcome (here) or by the owner's explicit Stop or Cancel (above). A run, live or restored, whose
            // summary is absent or malformed has no result: its spending is unknown, so the transfer stays and every new start is refused until the owner resolves it.
            if (member.Outcome == null) { return "TRANSFER_RUN_UNRESOLVED"; }
            // a restored run: its summary carries the result (the exit code of its process was not observed)
            bool retry = member.Orphan ? RetryableOutcome(member.Outcome) : CanRetry(member);
            if (!retry)
            {
                // Review S0-5 L1: an automatic end that is not the owner's explicit Stop or Cancel (above) removes the binding only after it has been validated: a binding that is there and cannot
                // be trusted (review S0-4 K1) is CONTINUATION_INVALID with both files kept, never silently deleted so that the next start begins at zero.
                Binding existing;
                string existingProblem = ReadBinding(dataRoot, out existing);
                if (existingProblem != null) { return existingProblem; }
                return DropBudget(dataRoot);
            }
            // Review S0-4 K2: idempotent. A retained transfer whose first settlement already wrote this run's binding (and then failed to remove the transfer) finds that binding here and
            // keeps it exactly as it is: nothing is recomputed, raised or lowered, and only the removal of the transfer is retried. A binding that is there and cannot be trusted
            // (review S0-4 K1), or that names this run but other inputs than the transfer (review S0-5 L2), stops the settlement and is not overwritten.
            Spend persisted;
            string persistedProblem = ReadContinuationOfRun(dataRoot, baseline.RunId, baseline.Target, baseline.Downloads, out persisted);
            if (persistedProblem != null) { return persistedProblem; }
            if (persisted != null) { return ClearTransfer(dataRoot) ? null : "TRANSFER_UNCLEARED"; }
            DateTime runEnded;
            if (!TryRunEnded(baseline, observedUtc, out runEnded)) { return "TRANSFER_RUN_UNRESOLVED"; }
            Session counted = member.Snapshot();
            counted.Orphan = false; counted.Finished = true; counted.ExitCode = 4; counted.SeriesSpent = baseline.SeriesSpent; counted.StartedUtc = baseline.StartedUtc;
            AutopilotSeries tally = new AutopilotSeries(new object(), counted);
            if (!tally.Account(counted, runEnded)) { return "TRANSFER_ACCOUNTING"; }
            try { WriteContinuation(dataRoot, baseline.Target, baseline.Downloads, baseline.RunId, tally.Total); } catch (Exception) { return "TRANSFER_CONTINUATION_UNWRITTEN"; }
            return ClearTransfer(dataRoot) ? null : "TRANSFER_UNCLEARED";
        }

        // Review S0-3 H2: what the launcher calls when the process of a series member has exited. ownerCancelled is the owner's explicit Cancel series or Stop since that run started,
        // which the host tracks on its own: the absence of its in-memory series object is not a cancel (a failed launcher-state write ends the series too). A Stop entry that is still
        // pending is the owner's Stop as well. stateSaved is whether the launcher recorded the end.
        public static string SettleEnd(string dataRoot, Session ended, bool ownerCancelled, bool stateSaved)
        { return SettleTransfer(dataRoot, ended, ownerCancelled || PendingStop(dataRoot).Pending, stateSaved); }

        public static string Arguments(Session s)
        {
            if (s.ObservedLaunch && s.SeriesSpent != null) { throw new ArgumentException("A run that requests a launch is never a series member."); }
            return "autopilot --run " + CommandLine.Quote(s.RunDir) + " --downloads " + CommandLine.Quote(s.Downloads) +
                " --target-mo2 " + CommandLine.Quote(s.Target) + " --trial " + CommandLine.Quote(s.Label) + " --report " + CommandLine.Quote(s.SummaryPath) +
                (s.SeriesSpent == null ? "" : s.SeriesSpent.Arguments()) + (s.ObservedLaunch ? " --observed-launch" : "");
        }
    }

    // One window-owned series, never serialized into launcher settings. No filesystem I/O. Review S0-1 D7: it only accounts what its members spent (the shared budget a later
    // explicit start carries, see AutopilotRun.WriteContinuation); it never starts a run, waits for one or counts dispatches. Its first member may itself carry a baseline.
    public sealed class AutopilotSeries
    {
        public readonly object Ticket;
        readonly AutopilotRun.Session first;
        public string RunId { get; private set; }
        public int Runs { get; private set; }
        public AutopilotRun.Spend Total { get; private set; }
        bool accounted;
        public AutopilotSeries(object ticket, AutopilotRun.Session session)
        {
            if (ticket == null || session == null || session.SeriesSpent == null)
            { throw new ArgumentException("A series starts with a user ticket and a baseline spend."); }
            Ticket = ticket; first = session.Snapshot(); RunId = first.RunId; Runs = 1; Total = session.SeriesSpent;
        }
        public AutopilotRun.Session First { get { return first; } }
        public bool Account(AutopilotRun.Session s, DateTime? endedUtc = null)
        {
            if (accounted || s == null || s.RunId != RunId || !AutopilotRun.CanRetry(s)) { return false; }
            AutopilotRun.Spend used;
            if (AutopilotRun.Object(s.Outcome, "counters") == null) { used = AutopilotRun.Spend.Zero; }
            else if (!AutopilotRun.Spend.TryRead(AutopilotRun.Object(s.Outcome, "counters"), out used)) { return false; }
            if (s.StartedUtc == default(DateTime) || !endedUtc.HasValue || endedUtc.Value < s.StartedUtc) { return false; }
            long ticks = (endedUtc.Value - s.StartedUtc).Ticks;
            long seconds = ticks / TimeSpan.TicksPerSecond + (ticks % TimeSpan.TicksPerSecond == 0 ? 0 : 1);
            try { Total = Total.Add(used).Add(new AutopilotRun.Spend(0, 0, 0, 0, 0, 0, 0, seconds)); } catch (ArgumentOutOfRangeException) { return false; } catch (OverflowException) { return false; }
            accounted = true;
            return true;
        }
    }
}
