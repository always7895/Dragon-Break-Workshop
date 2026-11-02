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
            public string SeriesRunId;
            public Dictionary<string, object> Predecessor;
            public string OwnerHandoffSha256; // explicit click selection; persisted only in the existing v2 predecessor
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
                copy.Predecessor = Clone(Predecessor);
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

        public static byte[] ReadPlain(string path, int limit, FileShare share = FileShare.Read, bool singleLink = false)
        {
            Entry entry = Inspect(path);
            if (!entry.PlainFile || entry.Error != null) { throw new IOException("Not a readable plain file."); }
            using (FileStream f = new FileStream(path, FileMode.Open, FileAccess.Read, share))
            {
                if (singleLink) { DelegatedRoute.RequireSingleLink(f.SafeFileHandle); }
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
                    if (singleLink) { DelegatedRoute.RequireSingleLink(f.SafeFileHandle); }
                    return output.ToArray();
                }
            }
        }

        // These closed Python-contract copies are drift-pinned by test_modops_autopilot.py.
        public const string HONESTY = "automated-policy trial install; not a human review, not runtime QA, not FINAL_ACCEPT; quality unassessed";
        public static readonly Dictionary<string, int> TERMINAL_EXITS = new Dictionary<string, int>(StringComparer.Ordinal) {
            { "HARD_STOP", 1 }, { "FAIL", 1 }, { "ROLLBACK_FAILED", 5 }, { "DEFER", 4 }, { "RATE_LIMITED", 4 }, { "TRIAL_INSTALLED_AUDITED", 0 },
            { "NEEDS_OWNER_ACTION", 3 }, { "NOT_QUALIFIED", 3 }, { "UNKNOWN", 3 },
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
            "NEEDS_OWNER_ACTION", "NOT_QUALIFIED", "UNKNOWN",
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
            "AUTOPILOT_SERIES_LEDGER_INVALID", "AUTOPILOT_SERIES_BINDING_INVALID",
            "EXTERNAL_EXPECTATION_MISSING", "EXTERNAL_FILE_RIGHTS", "EXTERNAL_FILE_SIZE", "EXTERNAL_FILE_IDENTITY",
            "EXTERNAL_FILE_SCAN", "EXTERNAL_FILE_NAME",
            "AUTOPILOT_OWNER_HANDOFF_INVALID", "AUTOPILOT_OWNER_SOURCE_INVALID",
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
                else if (terminal == "NOT_QUALIFIED" || terminal == "UNKNOWN")
                {
                    Dictionary<string, object> details = Object(d, "details");
                    if (code != terminal || !Hex(Str(details, "qualification_sha256")) ||
                        !(Keys(details, "qualification_sha256") || Keys(details, "reason", "qualification_sha256") && Str(details, "reason") == "EVIDENCE_UNCHANGED")) { return null; }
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
            if (details != null && details.ContainsKey("limit")) { text += "\n" + Str(details, "bound") + " = " + ((Json.StrictNumber)details["limit"]).Text; }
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
                    " --series-spent-download-bytes " + DownloadBytes.ToString(CultureInfo.InvariantCulture) +
                    " --series-spent-attempts " + Attempts.ToString(CultureInfo.InvariantCulture) +
                    " --series-spent-exclusions " + Exclusions.ToString(CultureInfo.InvariantCulture) +
                    " --series-spent-stage-seconds " + StageSeconds.ToString(CultureInfo.InvariantCulture);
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

        public static bool CarriesBudget(Session s)
        {
            if (s == null || !s.Finished || s.ObservedLaunch || s.Outcome == null) { return false; }
            long recorded;
            if (!Number(s.Outcome.ContainsKey("exit") ? s.Outcome["exit"] : null, 0, 5, out recorded)) { return false; }
            int exit = s.Orphan ? (int)recorded : s.ExitCode;
            Dictionary<string, object> d = ParseSummary(DelegatedRoute.Utf8(DelegatedRoute.Canon(s.Outcome)), exit);
            if (d == null || !Has(CarryTerminals, Str(d, "terminal")) || Alarm(d, exit) ||
                !Has(new[] { "PASS", "NOT_CONFIGURED" }, FormalStatus(d))) { return false; }
            Spend used;
            return Str(d, "phase") == "FINAL" ? Spend.TryRead(Object(d, "counters"), out used) :
                Str(d, "phase") == "REFUSED" && d["run_reusable"] is bool && (bool)d["run_reusable"] && d["counters"] == null;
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

        // Durable accounting is independent of retry eligibility. Only an explicit Start consumes a validated binding.
        public const string ContinuationSchema = "modops.autopilot-continuation.v2";
        public static readonly string[] CarryTerminals = { "DEFER", "NEEDS_OWNER_ACTION", "RATE_LIMITED", "NOT_QUALIFIED", "UNKNOWN" };
        public static string ContinuationPath(string dataRoot) { return Path.Combine(Path.Combine(dataRoot, "autopilot"), "continuation.json"); }

        public sealed class Binding
        {
            public string Target, Downloads, SeriesRunId;
            public Spend Spent;
            public Dictionary<string, object> Prior;
            public string RunId { get { return Str(Prior, "last_run_id"); } }
        }

        static bool RunId(string value) { return value != null && DelegatedRoute.RunIdPattern.IsMatch(value); }
        static bool Hex(string value) { return value != null && Regex.IsMatch(value, @"\A[0-9a-f]{64}\z"); }
        static bool Trial(string value) { return !string.IsNullOrWhiteSpace(value) && value.Length <= 256 && value.IndexOf('\0') < 0; }
        static bool Absolute(string value)
        {
            return !string.IsNullOrEmpty(value) && Path.IsPathRooted(value) && Path.GetFullPath(value) == value &&
                !value.StartsWith(@"\\", StringComparison.Ordinal) && value.IndexOf(':', 2) < 0;
        }
        static Dictionary<string, object> Strict(byte[] raw, int limit)
        { return Json.ParseStrictObject(raw, limit, 16, 8192); }
        static Dictionary<string, object> CanonicalFile(string path, string sha, int limit)
        {
            byte[] raw = ReadPlain(path, limit, FileShare.Read, true);
            if (!Hex(sha) || DelegatedRoute.Sha(raw) != sha) { throw new IOException("Evidence digest mismatch."); }
            Dictionary<string, object> doc = Strict(raw, limit);
            if (Encoding.UTF8.GetString(raw) != DelegatedRoute.Canon(doc) + "\n") { throw new IOException("Noncanonical evidence."); }
            return doc;
        }
        public static string LedgerPath(string dataRoot, string runId)
        {
            if (!RunId(runId)) { throw new IOException("Invalid ledger run."); }
            return Path.Combine(dataRoot, "autopilot", runId, "work", "acq-ledger", "ledger.json");
        }
        public static string IndexPath(string dataRoot, string runId)
        { return Path.Combine(Path.GetDirectoryName(LedgerPath(dataRoot, runId)), "evidence-index.json"); }

        static Dictionary<string, object> ReadLedger(string dataRoot, Dictionary<string, object> reference)
        {
            if (!Keys(reference, "run_id", "series", "sha256", "index_sha256") || !RunId(Str(reference, "run_id")) ||
                !Hex(Str(reference, "series")) || !Hex(Str(reference, "sha256")) ||
                reference["index_sha256"] != null && !Hex(Str(reference, "index_sha256")))
            { throw new IOException("Invalid ledger binding."); }
            Dictionary<string, object> ledger = CanonicalFile(LedgerPath(dataRoot, Str(reference, "run_id")), Str(reference, "sha256"), 1 << 20);
            Spend caps, counters;
            if (!Keys(ledger, "schema", "series", "policy_sha256", "caps", "counters", "stop", "sequence", "carried_from", "lowered", "sha256") ||
                Str(ledger, "schema") != "modops.acquisition-ledger.v2" || Str(ledger, "series") != Str(reference, "series") ||
                !Spend.TryReadExact(Object(ledger, "caps"), out caps) || !Spend.TryReadExact(Object(ledger, "counters"), out counters) ||
                Str(ledger, "policy_sha256") != DelegatedRoute.Sha(DelegatedRoute.Canon(ledger["caps"])))
            { throw new IOException("Invalid cumulative ledger."); }
            Dictionary<string, object> body = new Dictionary<string, object>(ledger);
            body.Remove("sha256");
            if (Str(ledger, "sha256") != DelegatedRoute.Sha(DelegatedRoute.Canon(body))) { throw new IOException("Ledger self digest mismatch."); }
            long sequence;
            System.Collections.IList lowered = ledger["lowered"] as System.Collections.IList;
            if (!Number(ledger["sequence"], 0, Spend.Limit, out sequence) ||
                ledger["carried_from"] != null && !Hex(Str(ledger, "carried_from")) || lowered == null)
            { throw new IOException("Invalid ledger metadata."); }
            string previous = null;
            foreach (object item in lowered)
            {
                string name = item as string;
                if (name == null || !Has(SUMMARY_COUNTERS, name) && !Has(SERIES_EXTRA, name) || previous != null && string.CompareOrdinal(previous, name) > 0)
                { throw new IOException("Invalid lowered cap."); }
                previous = name;
            }
            Dictionary<string, object> stop = Object(ledger, "stop");
            if (ledger["stop"] != null && (!Keys(stop, "provider", "status", "reset_epoch", "recorded_epoch", "evidence") ||
                !Trial(Str(stop, "provider")) || Object(stop, "evidence") == null))
            { throw new IOException("Invalid provider stop."); }
            return ledger;
        }

        public static Dictionary<string, object> ReadAcquisitionIndex(string dataRoot, Dictionary<string, object> reference)
        {
            Dictionary<string, object> ledger = ReadLedger(dataRoot, reference);
            string run = Str(reference, "run_id"), root = Path.Combine(dataRoot, "autopilot", run);
            if (reference["index_sha256"] == null)
            {
                if (Inspect(IndexPath(dataRoot, run)).Pending) { throw new IOException("Unbound acquisition index."); }
                return null;
            }
            Dictionary<string, object> doc = CanonicalFile(IndexPath(dataRoot, run), Str(reference, "index_sha256"), 65536);
            Dictionary<string, object> lr = Object(doc, "ledger");
            if (!Keys(doc, "schema", "run_id", "series", "ledger", "handoffs", "quota") || Str(doc, "schema") != "modops.acquisition-evidence-index.v1" ||
                Str(doc, "run_id") != run || Str(doc, "series") != Str(ledger, "series") || !Keys(lr, "path", "sha256") ||
                Str(lr, "path") != "work/acq-ledger/ledger.json" || Str(lr, "sha256") != Str(reference, "sha256"))
            { throw new IOException("Invalid acquisition index."); }
            foreach (string key in new[] { "handoffs", "quota" })
            {
                System.Collections.IList rows = doc[key] as System.Collections.IList;
                if (rows == null || rows.Count > 64) { throw new IOException("Invalid evidence references."); }
                string previous = null, prefix = key == "handoffs" ? "cache/handoffs/external-file-handoff-" : "work/acq-ledger/quota/quota-";
                foreach (object item in rows)
                {
                    Dictionary<string, object> row = item as Dictionary<string, object>;
                    string path = Str(row, "path"), sha = Str(row, "sha256");
                    if (!Keys(row, "path", "sha256") || !Hex(sha) || path != prefix + sha + ".json" ||
                        previous != null && string.CompareOrdinal(previous, path) >= 0) { throw new IOException("Invalid evidence reference."); }
                    previous = path;
                    Dictionary<string, object> value = CanonicalFile(Path.Combine(root, path.Replace('/', Path.DirectorySeparatorChar)), sha, key == "handoffs" ? 1 << 20 : 65536);
                    if (key == "quota")
                    {
                        long status, bytes, recorded, reset;
                        Dictionary<string, object> headers = Object(value, "headers");
                        if (!Keys(value, "schema", "run_id", "series", "item_id", "provider", "status", "body_sha256", "body_bytes", "headers", "reset_epoch", "recorded_epoch") ||
                            Str(value, "schema") != "modops.acquisition-quota.v1" || Str(value, "run_id") != run || Str(value, "series") != Str(reference, "series") ||
                            !Trial(Str(value, "item_id")) || !Has(new[] { "api.nexusmods.com", "api.github.com" }, Str(value, "provider")) ||
                            !Number(value["status"], 100, 599, out status) || !Number(value["body_bytes"], 0, 4096, out bytes) ||
                            !Number(value["recorded_epoch"], 0, 1L << 40, out recorded) || !Hex(Str(value, "body_sha256")) ||
                            value["reset_epoch"] != null && !Number(value["reset_epoch"], 1, 1L << 40, out reset) || headers == null)
                        { throw new IOException("Invalid quota record."); }
                        foreach (KeyValuePair<string, object> header in headers)
                        {
                            string text = header.Value as string;
                            if (!Has(QuotaHeaders, header.Key) || text == null || !Regex.IsMatch(text, @"\A[\x20-\x7e]{1,64}\z") ||
                                Regex.IsMatch(text, @"https?:|[?&=;]|sig|key|token|cookie|auth", RegexOptions.IgnoreCase))
                            { throw new IOException("Unsafe quota header."); }
                        }
                    }
                    else { ValidateHandoff(value); }
                }
            }
            return doc;
        }

        static bool TypedIdentity(object value, bool observed)
        {
            if (observed && value is string && (string)value == "NOT_OBSERVED") { return true; }
            Dictionary<string, object> typed = value as Dictionary<string, object>;
            if (!Keys(typed, "type", "value")) { return false; }
            string kind = Str(typed, "type"), text = Str(typed, "value");
            return kind == "NEXUS_MD5" ? Regex.IsMatch(text, @"\A[0-9a-f]{32}\z") :
                Has(new[] { "SHA256", "PUBLISHER_DIGEST" }, kind) && Hex(text);
        }

        static void ValidateHandoff(Dictionary<string, object> value)
        {
            if (!Keys(value, "schema", "reason", "community", "author", "page_url", "mod_id", "mod_name", "file_id", "file_name", "file_version",
                "archive_name", "destination", "rights", "expected", "observed", "integrity", "authority", "acquisition") ||
                Str(value, "schema") != "modops.external-file-handoff.v1" || Str(value, "authority") != "NONE" || Str(value, "acquisition") != "NOT_AUTHORIZED")
            { throw new IOException("Invalid handoff."); }
            foreach (string key in new[] { "reason", "community", "author", "page_url", "mod_id", "mod_name", "file_id", "file_name", "file_version", "archive_name", "destination" })
            { string text = value[key] as string; if (text == null || text.Length < 1 || text.Length > 2048) { throw new IOException("Invalid handoff value."); } }
            Dictionary<string, object> rights = Object(value, "rights"), expected = Object(value, "expected"), integrity = Object(value, "integrity");
            if (!Keys(rights, "retrieval", "install", "other") || !TypedIdentity(value["expected"], false) || !TypedIdentity(value["observed"], true) ||
                !Keys(integrity, "expected_sha256", "nexus_md5", "publisher_integrity")) { throw new IOException("Invalid typed handoff."); }
            foreach (object field in rights.Values)
            { string text = field as string; if (text == null || text.Length < 1 || text.Length > 256) { throw new IOException("Invalid handoff rights."); } }
            string kind = Str(expected, "type"), hash = Str(expected, "value");
            if ((kind == "NEXUS_MD5" ? integrity["expected_sha256"] != null && !Hex(Str(integrity, "expected_sha256")) : Str(integrity, "expected_sha256") != hash) ||
                (kind == "NEXUS_MD5" ? Str(integrity, "nexus_md5") != hash : integrity["nexus_md5"] != null) ||
                Str(integrity, "publisher_integrity") != (kind == "PUBLISHER_DIGEST" ? "ESTABLISHED" : "NOT_ESTABLISHED"))
            { throw new IOException("Invalid handoff integrity binding."); }
        }

        static readonly string[] QuotaHeaders = { "X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset", "X-RateLimit-Used", "X-RateLimit-Resource",
            "X-RL-Hourly-Limit", "X-RL-Hourly-Remaining", "X-RL-Hourly-Reset", "X-RL-Daily-Limit", "X-RL-Daily-Remaining", "X-RL-Daily-Reset", "Retry-After", "Date" };
        static bool Number(object value, long min, long max, out long number)
        {
            number = 0;
            Json.StrictNumber strict = value as Json.StrictNumber;
            return strict != null && strict.TryGetInt64(out number) && strict.Text == number.ToString(CultureInfo.InvariantCulture) && number >= min && number <= max;
        }
        static void ValidatePrior(string dataRoot, Dictionary<string, object> prior)
        {
            if (!Keys(prior, "last_run_id", "last_trial_id", "last_terminal", "evidence_sha256", "ledger", "handoff_sha256") ||
                !RunId(Str(prior, "last_run_id")) || !Trial(Str(prior, "last_trial_id")) || !Has(CarryTerminals, Str(prior, "last_terminal")) ||
                (Has(new[] { "NOT_QUALIFIED", "UNKNOWN" }, Str(prior, "last_terminal")) ? !Hex(Str(prior, "evidence_sha256")) : prior["evidence_sha256"] != null))
            { throw new IOException("Invalid predecessor."); }
            Dictionary<string, object> lr = Object(prior, "ledger");
            if (prior["ledger"] == null && (Str(prior, "last_terminal") == "RATE_LIMITED" ||
                    Inspect(LedgerPath(dataRoot, Str(prior, "last_run_id"))).Pending) ||
                prior["ledger"] != null && lr == null || prior["handoff_sha256"] != null && (!Hex(Str(prior, "handoff_sha256")) || lr == null))
            { throw new IOException("Invalid predecessor evidence."); }
            if (lr != null)
            {
                Dictionary<string, object> index = ReadAcquisitionIndex(dataRoot, lr);
                if (lr["index_sha256"] == null && Str(lr, "run_id") != Str(prior, "last_run_id") &&
                    Inspect(LedgerPath(dataRoot, Str(prior, "last_run_id"))).Pending)
                { throw new IOException("Indexless ledger conflicts with the settled run's ledger."); }
                if (prior["handoff_sha256"] != null)
                {
                    if (index == null) { throw new IOException("Selected handoff requires an index."); }
                    if (Str(lr, "run_id") != Str(prior, "last_run_id") &&
                        (Str(prior, "last_terminal") != "NEEDS_OWNER_ACTION" ||
                         Inspect(LedgerPath(dataRoot, Str(prior, "last_run_id"))).Pending))
                    { throw new IOException("Carried handoff conflicts with the settled run."); }
                    int count = 0;
                    foreach (object row in (System.Collections.IList)index["handoffs"])
                    { if (Str(row as Dictionary<string, object>, "sha256") == Str(prior, "handoff_sha256")) { count++; } }
                    if (count != 1) { throw new IOException("Selected handoff is not unique."); }
                }
            }
        }


        static string GlobalProviderProblem(string dataRoot)
        {
            string folder = Path.Combine(dataRoot, "provider-stops");
            try
            {
                try { File.GetAttributes(folder); }
                catch (FileNotFoundException) { return null; }
                catch (DirectoryNotFoundException) { return null; }
                PlainFolders(folder, false);
                string[] files = Directory.GetFileSystemEntries(folder);
                if (files.Length > 4096) { return "CONTINUATION_INVALID"; }
                long now = (long)(DateTime.UtcNow - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds;
                foreach (string file in files)
                {
                    string name = Path.GetFileName(file);
                    if (!name.StartsWith("stop-", StringComparison.Ordinal) || Regex.IsMatch(name, @"\Astop-[a-z0-9][a-z0-9.-]{0,252}-[0-9a-f]{32}\.released-[0-9a-f]{32}\z")) { continue; }
                    Match match = Regex.Match(name, @"\Astop-([a-z0-9][a-z0-9.-]{0,252})-[0-9a-f]{32}\.json\z");
                    if (!match.Success) { return "CONTINUATION_INVALID"; }
                    Dictionary<string, object> doc = Strict(ReadPlain(file, 65536, FileShare.Read, true), 65536);
                    long status, recorded, reset;
                    if (!Keys(doc, "schema", "provider", "status", "reset_epoch", "recorded_epoch", "evidence") ||
                        Str(doc, "schema") != "modops.provider-stop.v1" || Str(doc, "provider") != match.Groups[1].Value || Object(doc, "evidence") == null ||
                        !Number(doc["status"], 100, 599, out status) || !Number(doc["recorded_epoch"], 0, 1L << 40, out recorded)) { return "CONTINUATION_INVALID"; }
                    if (doc["reset_epoch"] == null) { return "RATE_LIMITED"; }
                    if (!Number(doc["reset_epoch"], 1, 1L << 40, out reset)) { return "CONTINUATION_INVALID"; }
                    if (now < reset) { return "RATE_LIMITED"; }
                }
                return null;
            }
            catch (Exception) { return "CONTINUATION_INVALID"; }
        }

        public sealed class AcquisitionEvidence
        {
            public readonly List<KeyValuePair<string, string>> Handoffs = new List<KeyValuePair<string, string>>();
            public string QuotaText;
        }

        static string DisplayValue(Dictionary<string, object> doc, string key)
        {
            string value = Str(doc, key);
            if (string.IsNullOrEmpty(value) || value.Length > 2048 || Regex.IsMatch(value, @"[\x00-\x1f\x7f]") ||
                Regex.IsMatch(value, @"authorization|bearer|api[-_]?key|cookie|token|signature|location:", RegexOptions.IgnoreCase))
            { throw new IOException("Unsafe acquisition display value."); }
            return value;
        }

        public static Dictionary<string, object> ReadOwnerHandoff(string dataRoot, Binding binding, string sha)
        {
            if (binding == null || !Hex(sha)) { throw new IOException("A bound handoff is required."); }
            ValidatePrior(dataRoot, binding.Prior);
            Dictionary<string, object> reference = Object(binding.Prior, "ledger");
            if (reference == null || reference["index_sha256"] == null) { throw new IOException("A bound index is required."); }
            Dictionary<string, object> index = ReadAcquisitionIndex(dataRoot, reference), selected = null;
            foreach (object item in (System.Collections.IList)index["handoffs"])
            {
                Dictionary<string, object> row = item as Dictionary<string, object>;
                if (Str(row, "sha256") == sha) { if (selected != null) { throw new IOException("Ambiguous handoff."); } selected = row; }
            }
            if (selected == null) { throw new IOException("Handoff is absent."); }
            string root = Path.Combine(dataRoot, "autopilot", Str(reference, "run_id"));
            return ReadOwnerHandoffDocument(root, selected);
        }

        static Dictionary<string, object> ReadOwnerHandoffDocument(string root, Dictionary<string, object> selected)
        {
            string sha = Str(selected, "sha256");
            Dictionary<string, object> doc = CanonicalFile(Path.Combine(root, Str(selected, "path").Replace('/', Path.DirectorySeparatorChar)), sha, 1 << 20);
            ValidateHandoff(doc);
            foreach (string key in new[] { "community", "author", "page_url", "mod_id", "mod_name", "file_id", "file_name", "file_version", "archive_name", "destination" })
            { DisplayValue(doc, key); }
            Uri page;
            if (!Uri.TryCreate(Str(doc, "page_url"), UriKind.Absolute, out page) || page.Scheme != "https" ||
                page.UserInfo.Length != 0 || page.Query.Length != 0 || page.Fragment.Length != 0 ||
                !Regex.IsMatch(Str(doc, "page_url"), @"\Ahttps://[a-z0-9.-]+(/[A-Za-z0-9._~+/@-]*)?\z") ||
                Path.GetFileName(Str(doc, "archive_name")) != Str(doc, "archive_name") ||
                Str(doc, "archive_name").IndexOfAny(new[] { ':', '\\', '/' }) >= 0)
            { throw new IOException("Unsafe handoff locator."); }
            foreach (string key in new[] { "retrieval", "install", "other" }) { DisplayValue(Object(doc, "rights"), key); }
            return doc;
        }

        public static AcquisitionEvidence ReadAcquisitionEvidence(string dataRoot, Binding binding)
        {
            AcquisitionEvidence result = new AcquisitionEvidence();
            if (binding == null) { return result; }
            ValidatePrior(dataRoot, binding.Prior);
            Dictionary<string, object> reference = Object(binding.Prior, "ledger");
            if (reference == null) { return result; }
            Dictionary<string, object> index = ReadAcquisitionIndex(dataRoot, reference);
            if (index == null) { return result; }
            string root = Path.Combine(dataRoot, "autopilot", Str(reference, "run_id"));
            foreach (object item in (System.Collections.IList)index["handoffs"])
            {
                string sha = Str(item as Dictionary<string, object>, "sha256");
                Dictionary<string, object> h = ReadOwnerHandoffDocument(root, item as Dictionary<string, object>);
                StringBuilder text = new StringBuilder();
                foreach (string key in new[] { "community", "author", "page_url", "mod_id", "mod_name", "file_id", "file_name", "file_version", "archive_name", "destination" })
                { text.Append(key).Append(": ").Append(Str(h, key)).AppendLine(); }
                foreach (string key in new[] { "expected", "observed", "integrity", "rights" })
                { text.Append(key).Append(": ").Append(DelegatedRoute.Canon(h[key])).AppendLine(); }
                text.Append("SHA256: ").Append(sha).AppendLine().Append("index SHA256: ").Append(Str(reference, "index_sha256"));
                result.Handoffs.Add(new KeyValuePair<string, string>(sha, text.ToString()));
            }
            StringBuilder quota = new StringBuilder();
            foreach (object item in (System.Collections.IList)index["quota"])
            {
                Dictionary<string, object> row = item as Dictionary<string, object>;
                Dictionary<string, object> q = CanonicalFile(Path.Combine(root, Str(row, "path").Replace('/', Path.DirectorySeparatorChar)), Str(row, "sha256"), 65536);
                quota.Append(Str(q, "provider")).Append(" status: ").Append(DelegatedRoute.Canon(q["status"])).Append(" reset_epoch: ")
                    .Append(q["reset_epoch"] == null ? "UNKNOWN" : DelegatedRoute.Canon(q["reset_epoch"])).AppendLine();
                quota.Append("headers: ").Append(DelegatedRoute.Canon(q["headers"])).AppendLine()
                    .Append("SHA256: ").Append(Str(row, "sha256")).AppendLine();
            }
            result.QuotaText = quota.ToString();
            return result;
        }

        static void RequireFreshOwnerTrial(string dataRoot, Dictionary<string, object> reference, string trial)
        {
            string path = Path.Combine(dataRoot, "autopilot", Str(reference, "run_id"), "run.json");
            Dictionary<string, object> journal = Json.ParseStrictObject(ReadPlain(path, 8 << 20, FileShare.Read, true), 8 << 20, 64, 1000000);
            string producerTrial = Str(Object(journal, "inputs"), "trial");
            if (!Trial(producerTrial) || producerTrial == trial) { throw new IOException("A handoff requires a fresh trial."); }
        }

        public static Session NewOwnerContinuation(string dataRoot, string sha, DateTime utc)
        {
            Binding binding;
            if (ReadBinding(dataRoot, out binding) != null || binding == null || Str(binding.Prior, "last_terminal") != "NEEDS_OWNER_ACTION")
            { throw new IOException("No settled owner continuation."); }
            ReadOwnerHandoff(dataRoot, binding, sha);
            Dictionary<string, object> selectedPrior = new Dictionary<string, object>(binding.Prior);
            selectedPrior["handoff_sha256"] = sha;
            ValidatePrior(dataRoot, selectedPrior);
            Session session = NewSession(dataRoot, binding.Target, binding.Downloads, utc);
            if (session.RunId == Str(binding.Prior, "last_run_id") || session.Label == Str(binding.Prior, "last_trial_id") ||
                session.RunId == Str(Object(binding.Prior, "ledger"), "run_id"))
            { throw new IOException("A handoff requires fresh identities."); }
            RequireFreshOwnerTrial(dataRoot, Object(binding.Prior, "ledger"), session.Label);
            session.OwnerHandoffSha256 = sha;
            return session;
        }

        public static string AdoptBinding(string dataRoot, Session session, Binding binding)
        {
            try
            {
                if (session.Predecessor != null || session.SeriesRunId != null) { return "CONTINUATION_INVALID"; }
                if (binding == null) { if (session.OwnerHandoffSha256 != null) { return "CONTINUATION_INVALID"; } session.SeriesSpent = Spend.Zero; session.SeriesRunId = session.RunId; return null; }
                ValidatePrior(dataRoot, binding.Prior);
                string providerProblem = GlobalProviderProblem(dataRoot);
                if (providerProblem != null) { return providerProblem; }
                if (Str(binding.Prior, "last_run_id") == session.RunId || Str(binding.Prior, "last_trial_id") == session.Label) { return "CONTINUATION_INVALID"; }
                Dictionary<string, object> lr = Object(binding.Prior, "ledger");
                if (lr != null)
                {
                    Dictionary<string, object> ledger = ReadLedger(dataRoot, lr);
                    Dictionary<string, object> stop = Object(ledger, "stop");
                    if (Str(binding.Prior, "last_terminal") == "RATE_LIMITED" && stop == null) { return "CONTINUATION_INVALID"; }
                    if (stop != null)
                    {
                        long reset, recorded, status;
                        if (!Keys(stop, "provider", "status", "reset_epoch", "recorded_epoch", "evidence") ||
                            !Number(stop["status"], 100, 599, out status) || !Number(stop["recorded_epoch"], 0, 1L << 40, out recorded) ||
                            !Number(stop["reset_epoch"], 1, 1L << 40, out reset)) { return "RATE_LIMITED"; }
                        long now = (long)(DateTime.UtcNow - new DateTime(1970, 1, 1, 0, 0, 0, DateTimeKind.Utc)).TotalSeconds;
                        if (now < reset) { return "RATE_LIMITED"; }
                    }
                }
                // Q2: no caller-supplied current digest. The child compares the exact stored request at S4.
                session.SeriesSpent = binding.Spent; session.SeriesRunId = binding.SeriesRunId; session.Predecessor = binding.Prior;
                session.Predecessor = session.Snapshot().Predecessor;
                session.Predecessor["handoff_sha256"] = null;
                if (session.OwnerHandoffSha256 != null)
                {
                    if (session.ObservedLaunch || session.StartedBy != ClickStart || Str(binding.Prior, "last_terminal") != "NEEDS_OWNER_ACTION")
                    { return "CONTINUATION_INVALID"; }
                    if (session.RunId == Str(lr, "run_id")) { return "CONTINUATION_INVALID"; }
                    RequireFreshOwnerTrial(dataRoot, lr, session.Label);
                    ReadOwnerHandoff(dataRoot, binding, session.OwnerHandoffSha256);
                    session.Predecessor["handoff_sha256"] = session.OwnerHandoffSha256;
                    ValidatePrior(dataRoot, session.Predecessor);
                }
                return null;
            }
            catch (Exception) { return "CONTINUATION_INVALID"; }
        }

        public static void WriteContinuation(string dataRoot, Session session, Spend spent, Dictionary<string, object> prior)
        {
            ValidatePrior(dataRoot, prior);
            if (!Absolute(session.Target) || !Absolute(session.Downloads) || !RunId(session.SeriesRunId) || spent == null ||
                Str(prior, "last_run_id") != session.RunId || Str(prior, "last_trial_id") != session.Label)
            { throw new ArgumentException("A continuation binds exact inputs, series, run, trial and spend."); }
            Dictionary<string, object> doc = new Dictionary<string, object>(prior);
            doc["schema"] = ContinuationSchema; doc["target"] = session.Target; doc["downloads"] = session.Downloads;
            doc["series_run_id"] = session.SeriesRunId; doc["spent"] = spent.ToObject();
            Json.WriteObject(ContinuationPath(dataRoot), doc);
        }

        static string ReadBinding(string dataRoot, out Binding binding)
        {
            binding = null;
            string path = ContinuationPath(dataRoot);
            Entry entry = Inspect(path);
            if (!entry.Pending) { return null; }
            if (!entry.PlainFile || entry.Error != null) { return "CONTINUATION_UNREADABLE"; }
            try
            {
                Dictionary<string, object> d = Strict(ReadPlain(path, 4096, FileShare.Read, true), 4096);
                if (!Keys(d, "schema", "target", "downloads", "series_run_id", "last_run_id", "last_trial_id", "last_terminal", "evidence_sha256", "spent", "ledger", "handoff_sha256") ||
                    Str(d, "schema") != ContinuationSchema || !Absolute(Str(d, "target")) || !Absolute(Str(d, "downloads")) || !RunId(Str(d, "series_run_id")))
                { return "CONTINUATION_INVALID"; }
                Spend spent;
                if (!Spend.TryReadExact(Object(d, "spent"), out spent)) { return "CONTINUATION_INVALID"; }
                Dictionary<string, object> prior = new Dictionary<string, object>();
                foreach (string key in new[] { "last_run_id", "last_trial_id", "last_terminal", "evidence_sha256", "ledger", "handoff_sha256" }) { prior[key] = d[key]; }
                ValidatePrior(dataRoot, prior);
                binding = new Binding { Target = Str(d, "target"), Downloads = Str(d, "downloads"), SeriesRunId = Str(d, "series_run_id"), Prior = prior, Spent = spent };
                return null;
            }
            catch (Exception) { return "CONTINUATION_INVALID"; }
        }

        // null: nothing is carried (no binding, or one for other inputs; `carried` stays null) or the spend of the binding for exactly these inputs (`carried`). A fixed code when the
        // binding cannot be trusted (ReadBinding).
        public static string ReadContinuation(string dataRoot, string target, string downloads, out Binding carried)
        {
            carried = null;
            Binding binding;
            string problem = ReadBinding(dataRoot, out binding);
            if (problem != null) { return problem; }
            if (binding != null && string.Equals(binding.Target, target, StringComparison.OrdinalIgnoreCase) && string.Equals(binding.Downloads, downloads, StringComparison.OrdinalIgnoreCase)) { carried = binding; }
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

        // A transfer is durable before dispatch. Only explicit owner cancellation or durable validated settlement removes it.
        public const string TransferSchema = "modops.autopilot-transfer.v2";

        public static string TransferPath(string dataRoot) { return Path.Combine(Path.Combine(dataRoot, "autopilot"), "transfer.json"); }

        public static void WriteTransfer(string dataRoot, Session s)
        {
            if (s == null || s.SeriesSpent == null || s.ObservedLaunch || !RunId(s.RunId) || !Trial(s.Label) || !Absolute(s.Target) || !Absolute(s.Downloads) ||
                s.StartedUtc.Kind != DateTimeKind.Utc) { throw new ArgumentException("A transfer binds inputs, a series run, its trial and baseline."); }
            if (s.SeriesRunId == null && s.Predecessor == null) { s.SeriesRunId = s.RunId; }
            if (!RunId(s.SeriesRunId) || (s.Predecessor == null ? s.SeriesRunId != s.RunId : s.SeriesRunId == s.RunId))
            { throw new ArgumentException("Invalid series predecessor."); }
            if (s.Predecessor != null)
            {
                ValidatePrior(dataRoot, s.Predecessor);
                if (Str(s.Predecessor, "last_run_id") == s.RunId || Str(s.Predecessor, "last_trial_id") == s.Label) { throw new IOException("A new member requires fresh identities."); }
            }
            Json.WriteObject(TransferPath(dataRoot), new Dictionary<string, object> { { "schema", TransferSchema }, { "target", s.Target }, { "downloads", s.Downloads }, { "run_id", s.RunId },
                { "series_run_id", s.SeriesRunId }, { "trial_id", s.Label }, { "predecessor", s.Predecessor },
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
                Dictionary<string, object> d = Strict(ReadPlain(path, 4096, FileShare.Read, true), 4096);
                string run = Str(d, "run_id"), seriesRun = Str(d, "series_run_id"), label = Str(d, "trial_id");
                DateTime started;
                Spend baseline;
                if (!Keys(d, "schema", "target", "downloads", "run_id", "series_run_id", "trial_id", "started_utc", "spent", "predecessor") ||
                    Str(d, "schema") != TransferSchema || !Absolute(Str(d, "target")) || !Absolute(Str(d, "downloads")) || !RunId(run) || !RunId(seriesRun) || !Trial(label) ||
                    !DateTime.TryParseExact(Str(d, "started_utc"), "o", CultureInfo.InvariantCulture, DateTimeStyles.RoundtripKind, out started) || started.Kind != DateTimeKind.Utc ||
                    !Spend.TryReadExact(Object(d, "spent"), out baseline)) { return "TRANSFER_INVALID"; }
                Dictionary<string, object> prior = Object(d, "predecessor");
                if (d["predecessor"] == null ? run != seriesRun : prior == null || run == seriesRun) { return "TRANSFER_INVALID"; }
                if (prior != null)
                {
                    ValidatePrior(dataRoot, prior);
                    if (Str(prior, "last_run_id") == run || Str(prior, "last_trial_id") == label) { return "TRANSFER_INVALID"; }
                }
                string root = Path.Combine(dataRoot, "autopilot");
                session = new Session { RunId = run, RunDir = Path.Combine(root, run), SummaryPath = Path.Combine(root, run + ".summary.json"), Label = label, Target = Str(d, "target"),
                    Downloads = Str(d, "downloads"), StartedUtc = started, SeriesSpent = baseline, SummaryAbsent = true, Orphan = true, SeriesRunId = seriesRun, Predecessor = prior };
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
            if (ended != null && (ended.Label != baseline.Label || ended.Target != baseline.Target || ended.Downloads != baseline.Downloads))
            { return "TRANSFER_MEMBER_MISMATCH"; }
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
            if (!CarriesBudget(member))
            {
                long resolvedExit;
                if (!Number(member.Outcome.ContainsKey("exit") ? member.Outcome["exit"] : null, 0, 5, out resolvedExit) ||
                    ParseSummary(DelegatedRoute.Utf8(DelegatedRoute.Canon(member.Outcome)), member.Orphan ? (int)resolvedExit : member.ExitCode) == null ||
                    Alarm(member.Outcome, (int)resolvedExit) || Has(CarryTerminals, Str(member.Outcome, "terminal")) ||
                    Has(new[] { "HARD_STOP", "FAIL", "ROLLBACK_FAILED" }, Str(member.Outcome, "terminal")) ||
                    !Has(new[] { "FINAL", "REFUSED" }, Str(member.Outcome, "phase"))) { return "TRANSFER_RUN_UNRESOLVED"; }
                Binding existing;
                string existingProblem = ReadBinding(dataRoot, out existing);
                if (existingProblem != null) { return existingProblem; }
                return DropBudget(dataRoot);
            }
            // Review S0-4 K2: idempotent. A retained transfer whose first settlement already wrote this run's binding (and then failed to remove the transfer) finds that binding here and
            // keeps it exactly as it is: nothing is recomputed, raised or lowered, and only the removal of the transfer is retried. A binding that is there and cannot be trusted
            // (review S0-4 K1), or that names this run but other inputs than the transfer (review S0-5 L2), stops the settlement and is not overwritten.
            Binding persisted;
            string persistedProblem = ReadBinding(dataRoot, out persisted);
            if (persistedProblem != null) { return persistedProblem; }
            if (persisted != null && persisted.RunId == baseline.RunId)
            {
                if (!string.Equals(persisted.Target, baseline.Target, StringComparison.OrdinalIgnoreCase) ||
                    !string.Equals(persisted.Downloads, baseline.Downloads, StringComparison.OrdinalIgnoreCase) ||
                    persisted.SeriesRunId != baseline.SeriesRunId || Str(persisted.Prior, "last_trial_id") != baseline.Label)
                { return "CONTINUATION_INVALID"; }
                return ClearTransfer(dataRoot) ? null : "TRANSFER_UNCLEARED";
            }
            DateTime runEnded;
            if (!TryRunEnded(baseline, observedUtc, out runEnded)) { return "TRANSFER_RUN_UNRESOLVED"; }
            Session counted = member.Snapshot();
            long actualExit;
            if (!Number(member.Outcome["exit"], 0, 5, out actualExit)) { return "TRANSFER_RUN_UNRESOLVED"; }
            counted.Orphan = false; counted.Finished = true; counted.ExitCode = (int)actualExit; counted.SeriesSpent = baseline.SeriesSpent; counted.StartedUtc = baseline.StartedUtc;
            AutopilotSeries tally = new AutopilotSeries(new object(), counted);
            if (!tally.Account(counted, runEnded)) { return "TRANSFER_ACCOUNTING"; }
            try
            {
                Dictionary<string, object> latest = Object(baseline.Predecessor, "ledger");
                string lp = LedgerPath(dataRoot, baseline.RunId);
                if (Inspect(lp).Pending)
                {
                    byte[] raw = ReadPlain(lp, 1 << 20);
                    string series = Str(Strict(raw, 1 << 20), "series");
                    if (latest != null && Str(latest, "series") != series) { throw new IOException("Ledger series changed."); }
                    string indexPath = IndexPath(dataRoot, baseline.RunId);
                    object indexSha = Inspect(indexPath).Pending ? DelegatedRoute.Sha(ReadPlain(indexPath, 65536)) : null;
                    latest = new Dictionary<string, object> { { "run_id", baseline.RunId }, { "series", series },
                        { "sha256", DelegatedRoute.Sha(raw) }, { "index_sha256", indexSha } };
                    ReadAcquisitionIndex(dataRoot, latest);
                }
                Dictionary<string, object> prior = new Dictionary<string, object> {
                    { "last_run_id", baseline.RunId }, { "last_trial_id", baseline.Label }, { "last_terminal", Str(member.Outcome, "terminal") },
                    { "evidence_sha256", Has(new[] { "NOT_QUALIFIED", "UNKNOWN" }, Str(member.Outcome, "terminal")) ? Object(member.Outcome, "details")["qualification_sha256"] : null },
                    { "ledger", latest }, { "handoff_sha256", null } };
                WriteContinuation(dataRoot, baseline, tally.Total, prior);
            }
            catch (Exception) { return "TRANSFER_CONTINUATION_UNWRITTEN"; }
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
            Dictionary<string, object> ledger = Object(s.Predecessor, "ledger");
            string ledgerArgs = "";
            if (ledger != null)
            {
                string dataRoot = Directory.GetParent(Directory.GetParent(s.RunDir).FullName).FullName;
                ledgerArgs = " --series-ledger " + CommandLine.Quote(LedgerPath(dataRoot, Str(ledger, "run_id"))) +
                    " --series-ledger-sha256 " + Str(ledger, "sha256") + " --series-ledger-series " + Str(ledger, "series");
            }
            if (s.Predecessor != null && Has(new[] { "NOT_QUALIFIED", "UNKNOWN" }, Str(s.Predecessor, "last_terminal")))
            { ledgerArgs += " --prior-qualification-sha256 " + Str(s.Predecessor, "evidence_sha256"); }
            if (s.Predecessor != null && s.Predecessor["handoff_sha256"] != null)
            {
                if (s.ObservedLaunch || ledger == null || ledger["index_sha256"] == null || !Hex(Str(s.Predecessor, "handoff_sha256")))
                { throw new ArgumentException("An owner handoff needs a bound index and a non-launch member."); }
                ledgerArgs += " --owner-handoff-sha256 " + Str(s.Predecessor, "handoff_sha256");
            }
            return "autopilot --run " + CommandLine.Quote(s.RunDir) + " --downloads " + CommandLine.Quote(s.Downloads) +
                " --target-mo2 " + CommandLine.Quote(s.Target) + " --trial " + CommandLine.Quote(s.Label) + " --report " + CommandLine.Quote(s.SummaryPath) +
                (s.SeriesSpent == null ? "" : s.SeriesSpent.Arguments()) + ledgerArgs + (s.ObservedLaunch ? " --observed-launch" : "");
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
            if (accounted || s == null || s.RunId != RunId || !AutopilotRun.CarriesBudget(s)) { return false; }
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
