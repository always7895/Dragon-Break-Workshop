// Non-UI helpers of the observed launch: marking the dedicated MO2 instance and starting the owner's launch recovery.
// Every folder is an explicit argument; tests supply synthetic folders only. Nothing here starts MO2, the game or Steam.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;

namespace SkyrimModOps
{
    // The dedicated-instance marker. The launcher is the only writer (after a YesNo whose default is No); tools/modops.py only reads it.
    public static class DedicatedMark
    {
        public const int CheckLimit = 8 * 1024 * 1024;   // a for-mark result carries the whole program manifest
        public const int MarkerLimit = 4 << 20;          // DEDICATED_MARKER_LIMIT of tools/modops.py
        public const int ManifestFiles = 4096;           // DEDICATED_MANIFEST_FILES
        // Closed copies of DEDICATED_MARKER_KEYS and DEDICATED_PROGRAM_KEYS, drift-pinned by test_modops_autopilot.py.
        public static readonly string[] MarkerKeys = { "schema", "root", "root_id", "real_instance", "portable_sha256", "program" };
        public static readonly string[] ProgramKeys = { "files", "count", "bytes", "sha256" };
        public static readonly string[] FileKeys = { "path", "bytes", "sha256" };

        public static string MarkerPath(string root) { return Path.Combine(root, "modops", "dedicated-instance.json"); }
        public static string PendingPath(string root) { return Path.Combine(root, "modops", "launch-restore-pending.json"); }

        static bool ExactKeys(Dictionary<string, object> d, string[] keys)
        {
            return d != null && d.Count == keys.Length && new HashSet<string>(d.Keys, StringComparer.Ordinal).SetEquals(keys);
        }

        static bool Hex64(object v) { return v is string && Regex.IsMatch((string)v, @"\A[0-9a-f]{64}\z"); }

        static bool DecimalId(object v) { return v is string && Regex.IsMatch((string)v, @"\A(?:0|[1-9][0-9]{0,19})\z"); }

        // null when the for-mark result of `dedicated-instance check` is acceptable (markerBytes then holds the marker to write), else the problem:
        // the check's own "<code>: <detail>" when a row failed, or a fixed CHECK_* code. The program digest is not recomputed here; the CLI's check after the write does that.
        public static string ParseCheck(byte[] json, string root, out byte[] markerBytes)
        {
            markerBytes = null;
            Dictionary<string, object> d;
            try { d = Json.ParseStrictObject(json, CheckLimit, 12, 200000); }
            catch (Exception) { return "CHECK_UNREADABLE"; }
            try { return Validate(d, root, out markerBytes); }
            catch (Exception) { markerBytes = null; return "CHECK_UNREADABLE"; }
        }

        static string Validate(Dictionary<string, object> d, string root, out byte[] markerBytes)
        {
            markerBytes = null;
            if (Json.Str(d, "schema") != "modops.dedicated-instance-check.v1") { return "CHECK_SCHEMA"; }
            if (Json.Str(d, "mode") != "for-mark") { return "CHECK_MODE"; }
            if (Json.Str(d, "authorizes") != "NOTHING") { return "CHECK_AUTHORIZES"; }
            object ok, failure;
            if (!d.TryGetValue("ok", out ok) || !(ok is bool)) { return "CHECK_OK"; }
            d.TryGetValue("failure", out failure);
            if (!(bool)ok)
            {
                Dictionary<string, object> f = failure as Dictionary<string, object>;
                string code = f == null ? "" : Json.Str(f, "code"), detail = f == null ? "" : Json.Str(f, "detail");
                return code.Length == 0 ? "CHECK_FAILURE" : code + ": " + detail;
            }
            if (failure != null) { return "CHECK_FAILURE"; }
            Dictionary<string, object> marker = AutopilotRun.Object(d, "marker");
            if (!ExactKeys(marker, MarkerKeys) || Json.Str(marker, "schema") != "modops.dedicated-instance.v1") { return "CHECK_MARKER"; }
            string markerRoot = Json.Str(marker, "root");
            try { if (markerRoot.Length == 0 || Settings.Relation(markerRoot, root) != 1) { return "CHECK_ROOT"; } }
            catch (Exception) { return "CHECK_ROOT"; }
            List<object> ident = marker["root_id"] as List<object>;
            if (ident == null || ident.Count != 2 || !DecimalId(ident[0]) || !DecimalId(ident[1])) { return "CHECK_ROOT_ID"; }
            if (Json.Str(marker, "real_instance").Length == 0) { return "CHECK_REAL_INSTANCE"; }
            if (!Hex64(marker["portable_sha256"])) { return "CHECK_PORTABLE"; }
            Dictionary<string, object> program = AutopilotRun.Object(marker, "program");
            if (!ExactKeys(program, ProgramKeys)) { return "CHECK_PROGRAM"; }
            List<object> files = program["files"] as List<object>;
            Json.StrictNumber count = program["count"] as Json.StrictNumber, total = program["bytes"] as Json.StrictNumber;
            long n;
            if (files == null || files.Count == 0 || files.Count > ManifestFiles || count == null || !count.TryGetInt64(out n) || n != files.Count || total == null || !Hex64(program["sha256"]))
            { return "CHECK_PROGRAM"; }
            foreach (object item in files)
            {
                Dictionary<string, object> file = item as Dictionary<string, object>;
                if (!ExactKeys(file, FileKeys) || !(file["path"] is string) || !(file["bytes"] is Json.StrictNumber) || !Hex64(file["sha256"])) { return "CHECK_PROGRAM"; }
            }
            byte[] bytes = MarkerBytes(marker);
            if (bytes.Length > MarkerLimit) { return "CHECK_TOO_LARGE"; }
            markerBytes = bytes;
            return null;
        }

        // true when a plain `dedicated-instance check` result (not for-mark) says ok for this root: the check after the marker was written.
        public static bool CheckPassed(byte[] json, string root)
        {
            try
            {
                Dictionary<string, object> d = Json.ParseStrictObject(json, CheckLimit, 12, 200000);
                object ok;
                return Json.Str(d, "schema") == "modops.dedicated-instance-check.v1" && Json.Str(d, "mode") == "check" && Json.Str(d, "authorizes") == "NOTHING" &&
                    d.TryGetValue("ok", out ok) && ok is bool && (bool)ok && d["failure"] == null && Settings.Relation(Json.Str(d, "target"), root) == 1;
            }
            catch (Exception) { return false; }
        }

        // The marker as compact JSON (a StrictNumber is written as its exact lexeme; non-ASCII as \uXXXX), with one trailing newline.
        public static byte[] MarkerBytes(Dictionary<string, object> marker)
        {
            StringBuilder b = new StringBuilder();
            Write(b, marker);
            b.Append('\n');
            return new UTF8Encoding(false).GetBytes(b.ToString());
        }

        static void Write(StringBuilder b, object value)
        {
            if (value == null) { b.Append("null"); return; }
            if (value is bool) { b.Append((bool)value ? "true" : "false"); return; }
            Json.StrictNumber number = value as Json.StrictNumber;
            if (number != null) { b.Append(number.Text); return; }
            string text = value as string;
            if (text != null) { WriteString(b, text); return; }
            Dictionary<string, object> map = value as Dictionary<string, object>;
            if (map != null)
            {
                b.Append('{');
                bool first = true;
                foreach (KeyValuePair<string, object> item in map)
                {
                    if (!first) { b.Append(','); }
                    first = false;
                    WriteString(b, item.Key); b.Append(':'); Write(b, item.Value);
                }
                b.Append('}');
                return;
            }
            List<object> list = value as List<object>;
            if (list != null)
            {
                b.Append('[');
                for (int i = 0; i < list.Count; i++) { if (i > 0) { b.Append(','); } Write(b, list[i]); }
                b.Append(']');
                return;
            }
            throw new ArgumentException("A value the marker writer does not know.");
        }

        static void WriteString(StringBuilder b, string text)
        {
            b.Append('"');
            foreach (char c in text)
            {
                if (c == '"') { b.Append("\\\""); }
                else if (c == '\\') { b.Append("\\\\"); }
                else if (c == '\n') { b.Append("\\n"); }
                else if (c == '\r') { b.Append("\\r"); }
                else if (c == '\t') { b.Append("\\t"); }
                else if (c == '\b') { b.Append("\\b"); }
                else if (c == '\f') { b.Append("\\f"); }
                else if (c < 0x20 || c > 0x7e) { b.Append("\\u").Append(((int)c).ToString("x4", CultureInfo.InvariantCulture)); }
                else { b.Append(c); }
            }
            b.Append('"');
        }

        // Create-only. The instance and its modops folder must be plain folders (no link, junction or file); modops is created only when absent. A pending
        // launch-restore marker refuses, because only a restore may touch a blocked instance.
        public static void WriteMarker(string root, byte[] bytes)
        {
            if (bytes == null || bytes.Length == 0 || bytes.Length > MarkerLimit) { throw new IOException("The marker size is not acceptable."); }
            AutopilotRun.PlainFolders(root, false);
            string folder = Path.Combine(root, "modops");
            AutopilotRun.PlainFolders(folder, true);
            if (Settings.HoldsPendingMarker(root)) { throw new IOException("A launch-restore marker is pending in this instance."); }
            Directory.CreateDirectory(folder);
            AutopilotRun.PlainFolders(folder, false);
            using (FileStream f = new FileStream(MarkerPath(root), FileMode.CreateNew, FileAccess.Write, FileShare.Read))
            {
                f.Write(bytes, 0, bytes.Length);
                f.Flush(true);
            }
        }

        // Deletes the marker only when its bytes still equal the ones this launcher wrote (the undo of a marker that failed its own check).
        public static bool RemoveOwn(string root, byte[] bytes)
        {
            string path = MarkerPath(root);
            try
            {
                byte[] now = AutopilotRun.ReadPlain(path, MarkerLimit);
                if (bytes == null || now.Length != bytes.Length) { return false; }
                for (int i = 0; i < now.Length; i++) { if (now[i] != bytes[i]) { return false; } }
                File.Delete(path);
                return !File.Exists(path);
            }
            catch (Exception) { return false; }
        }
    }

    // The owner-started rollback of a dead observed launch: `modops.py autopilot --recover-launch <dead run dir> --out <new folder>` (S5a-3b).
    public static class LaunchRecovery
    {
        public enum MarkerKind { Absent, Present, Unreadable }

        // The launcher's timer reads the marker every second; the restore ends by deleting it. Opening with FileShare.Delete (and ReadWrite) keeps a read in progress from
        // making that final delete fail with a sharing violation. Drift-pinned by test_modops_autopilot.py and exercised by ObservedTests.
        public const FileShare MarkerShare = FileShare.ReadWrite | FileShare.Delete;

        public sealed class Marker
        {
            public string RunDir, RunId;
        }

        public sealed class Result
        {
            public string Kind = "INVALID";   // RECOVERED, HARD_STOP, DEFER, ROLLBACK_FAILED, USAGE or INVALID
            public string Code = "", Record = "", FirstLine = "", Reasons = "", Warning = "", GuidanceKey = "";
            public int Exit;
            public bool LiveHolder, FormalBlock;
            public bool Recovered { get { return Kind == "RECOVERED"; } }
        }

        // result kind -> exit of the CLI (RECOVERED 0, HARD_STOP 1, DEFER 4, ROLLBACK_FAILED 5; 2 is a usage error)
        public static readonly string[] KINDS = { "RECOVERED", "HARD_STOP", "DEFER", "ROLLBACK_FAILED" };
        static readonly int[] KIND_EXITS = { 0, 1, 4, 5 };

        static bool Hex64(object v) { return v is string && Regex.IsMatch((string)v, @"\A[0-9a-f]{64}\z"); }

        // Absent: no entry. Present: a valid marker (marker is set). Unreadable: an entry that is not a readable, valid marker (Restore is then not offered).
        public static MarkerKind ReadMarker(string root, out Marker marker)
        {
            marker = null;
            string path = DedicatedMark.PendingPath(root);
            AutopilotRun.Entry entry = AutopilotRun.Inspect(path);
            if (!entry.Pending) { return MarkerKind.Absent; }
            if (!entry.PlainFile || entry.Error != null) { return MarkerKind.Unreadable; }
            try
            {
                Dictionary<string, object> d = Json.ParseStrictObject(AutopilotRun.ReadPlain(path, 4096, MarkerShare), 4096, 4, 64);
                if (d.Count != 4 || !d.ContainsKey("run") || !d.ContainsKey("snapshot_sha256") || !d.ContainsKey("launch_plan_sha256") || !d.ContainsKey("root_id")) { return MarkerKind.Unreadable; }
                string run = d["run"] as string;
                List<object> ident = d["root_id"] as List<object>;
                if (run == null || run.Length == 0 || run.Length > 1024 || run.IndexOf('\0') >= 0 || !Path.IsPathRooted(run) ||
                    !Hex64(d["snapshot_sha256"]) || !Hex64(d["launch_plan_sha256"]) || ident == null || ident.Count != 2) { return MarkerKind.Unreadable; }
                foreach (object part in ident) { if (!(part is string) || !Regex.IsMatch((string)part, @"\A(?:0|[1-9][0-9]{0,19})\z")) { return MarkerKind.Unreadable; } }
                string id = Path.GetFileName(run.TrimEnd('\\', '/'));
                if (id.Length == 0) { return MarkerKind.Unreadable; }
                marker = new Marker { RunDir = run, RunId = id };
                return MarkerKind.Present;
            }
            catch (Exception) { return MarkerKind.Unreadable; }
        }

        // The button needs a readable marker and an idle launcher; the guidance beside it shows whenever any marker entry exists.
        public static bool ButtonVisible(MarkerKind kind, bool occupied) { return kind == MarkerKind.Present && !occupied; }
        public static bool GuidanceVisible(MarkerKind kind) { return kind != MarkerKind.Absent; }

        public static string Arguments(string runDir, string outDir)
        {
            return "autopilot --recover-launch " + CommandLine.Quote(runDir) + " --out " + CommandLine.Quote(outDir);
        }

        // <recoveryRoot>\<run id>-<utc>-<8 hex>; the launcher never creates it, the CLI does.
        public static string NewOutFolder(string recoveryRoot, string runId, DateTime utc)
        {
            if (!Path.IsPathRooted(recoveryRoot) || utc.Kind != DateTimeKind.Utc) { throw new ArgumentException("An absolute recovery root and a UTC instant are required."); }
            string id = runId.Length > 64 ? runId.Substring(0, 64) : runId;
            return Path.Combine(recoveryRoot, id + "-" + utc.ToString("yyyyMMdd'T'HHmmss'Z'", CultureInfo.InvariantCulture) + "-" + Guid.NewGuid().ToString("N").Substring(0, 8));
        }

        // null when the planned --out folder passes the launcher's own first-line checks, else a fixed code. The CLI (dedicated_output_check and the run-folder rule)
        // stays the authority and may refuse more.
        public static string OutProblem(string outDir, string runDir, IEnumerable<string> protectedRoots)
        {
            if (string.IsNullOrEmpty(outDir) || outDir.IndexOf('\0') >= 0 || !Path.IsPathRooted(outDir)) { return "NOT_ROOTED"; }
            try
            {
                try { AutopilotRun.PlainFolders(Path.GetDirectoryName(outDir), true); } catch (Exception) { return "ANCESTRY"; }
                if (AutopilotRun.Inspect(outDir).Pending) { return "EXISTS"; }
                if (Settings.Relation(outDir, runDir) != 0) { return "RUN_FOLDER"; }
                foreach (string folder in protectedRoots)
                {
                    if (!string.IsNullOrEmpty(folder) && Settings.Relation(outDir, folder) != 0) { return "PROTECTED"; }
                }
            }
            catch (Exception) { return "NOT_ROOTED"; }
            return null;
        }

        // The CLI's stdout (line 1 is `<RECOVERED|HARD_STOP|ROLLBACK_FAILED|DEFER>: <code>; record: <path|not written>`) and exit. Fail closed: a first line that does
        // not match, or whose kind disagrees with the exit, is INVALID and never RECOVERED.
        public static Result Parse(IList<string> stdout, IList<string> stderr, int exit)
        {
            Result r = new Result { Exit = exit };
            if (exit == 2) { r.Kind = "USAGE"; return r; }
            if (stdout == null || stdout.Count == 0) { return r; }
            Match m = Regex.Match(stdout[0], @"\A(RECOVERED|HARD_STOP|ROLLBACK_FAILED|DEFER): ([A-Z][A-Z0-9_]{0,63}); record: (.+)\z");
            if (!m.Success) { return r; }
            string kind = m.Groups[1].Value, code = m.Groups[2].Value;
            int index = Array.IndexOf(KINDS, kind);
            if (index < 0 || KIND_EXITS[index] != exit || ((kind == "RECOVERED") != (code == "RECOVERED"))) { return r; }
            r.Kind = kind; r.Code = code; r.Record = m.Groups[3].Value; r.FirstLine = stdout[0];
            for (int i = 1; i < stdout.Count; i++)
            {
                string line = stdout[i];
                if (line.StartsWith("reasons: ", StringComparison.Ordinal) && r.Reasons.Length == 0) { r.Reasons = line.Length > 4096 ? line.Substring(0, 4096) : line; }
                else if (Regex.IsMatch(line, @"\Awarning: record NOT_WRITTEN: [A-Za-z0-9_]{1,64}\z") && r.Warning.Length == 0) { r.Warning = line; }
                else if (r.GuidanceKey.Length == 0 && line == Lang.En("ap.guidance.next")) { r.GuidanceKey = "ap.guidance.next"; }
                else if (r.GuidanceKey.Length == 0 && line == Lang.En("ap.guidance.formal")) { r.GuidanceKey = "ap.guidance.formal"; }
            }
            r.LiveHolder = kind == "DEFER" && code == "RECOVERY_GUARD_HELD";
            // a formal-save fact is the result code itself; the guidance line only repeats it and its absence never hides it
            r.FormalBlock = r.GuidanceKey == "ap.guidance.formal" || code == "FORMAL_SAVE_CHANGED" || code == "FORMAL_SAVE_PROTECTION_FAILED";
            return r;
        }

        // A recovery that must stop the owner's other work: a failed rollback, an unreadable result, or a restored instance with a formal-save fact.
        public static bool NeedsAlarm(Result r) { return r.Kind == "ROLLBACK_FAILED" || r.Kind == "INVALID" || (r.Kind == "HARD_STOP" && r.FormalBlock); }

        // The new-run block of a restore result: the formal-save sentence for a formal-save fact, the general one for a failed rollback or an unreadable result
        // (both are all-path blockers), none for any other result.
        public static string BlockKey(Result r)
        {
            if (r.FormalBlock) { return "ap.restoreinstance.formal"; }
            return r.Kind == "ROLLBACK_FAILED" || r.Kind == "INVALID" ? "ap.restoreinstance.blocked" : null;
        }

        public static bool BlocksNewRuns(Result r) { return BlockKey(r) != null; }

        // The block key that holds for this launcher window: the formal-save sentence outranks the general one, and no later result lowers or clears it.
        public static string StrongerBlockKey(string current, string incoming)
        {
            if (current == "ap.restoreinstance.formal" || incoming == "ap.restoreinstance.formal") { return "ap.restoreinstance.formal"; }
            return current ?? incoming;
        }

        // What the page shows for a restore: the result text, then the block that holds in this launcher window unless the result text already ends with it
        // in either language (a stored result keeps the language it was made in), so a later RECOVERED never hides why new runs stay blocked.
        // The block itself is added in the language that is on.
        public static string WithBlock(string resultText, string blockKey)
        {
            string text = resultText ?? "";
            if (blockKey == null) { return text; }
            string block = Lang.T(blockKey);
            if (text.EndsWith(Lang.Zh(blockKey), StringComparison.Ordinal) || text.EndsWith(Lang.En(blockKey), StringComparison.Ordinal)) { return text; }
            return text.Length == 0 ? block : text + "\n" + block;
        }

        public static string Headline(Result r)
        {
            if (r.Kind == "INVALID") { return Lang.F("ap.restoreinstance.unparsed", r.Exit); }
            if (r.Kind == "USAGE") { return Lang.T("ap.restoreinstance.usage"); }
            if (r.LiveHolder) { return Lang.T("ap.restoreinstance.held"); }
            if (r.Kind == "HARD_STOP" && r.FormalBlock) { return Lang.T("ap.restoreinstance.formalstop"); }   // never "nothing further was changed" beside a formal-save fact
            return Lang.T("ap.restoreinstance." + r.Kind);
        }

        // Headline, the CLI's first line verbatim, the reasons and warning as text, and the fixed guidance line (English verbatim; zh-TW adds its translation).
        public static string Text(Result r)
        {
            StringBuilder b = new StringBuilder(Headline(r));
            if (r.FirstLine.Length > 0) { b.Append('\n').Append(r.FirstLine); }
            if (r.Reasons.Length > 0) { b.Append('\n').Append(r.Reasons); }
            if (r.Warning.Length > 0) { b.Append('\n').Append(r.Warning); }
            if (r.GuidanceKey.Length > 0) { b.Append('\n').Append(AutopilotRun.Guidance(r.GuidanceKey)); }
            string block = BlockKey(r);
            if (block != null) { b.Append('\n').Append(Lang.T(block)); }
            return b.ToString();
        }
    }

    // What the observe-once hand-over binds from the Settings page. The values are captured at the click (ObserveToken); the hand-over refuses when the saved
    // settings differ at the boundary, and the one observation child gets exactly the captured values after the usual environment cleanup.
    public static class ObserveBinding
    {
        // True when the saved settings are unusable or differ, ordinally, from the captured MO2 target, game Data folder, System One folder or System One URL.
        public static bool SettingsChanged(Settings saved, string mo2Root, string gameData, string systemOneDir, string systemOneUrl)
        {
            return saved == null || saved.Invalid ||
                !string.Equals(saved.Mo2Root, mo2Root, StringComparison.Ordinal) || !string.Equals(saved.GameData, gameData, StringComparison.Ordinal) ||
                !string.Equals(saved.SystemOneDir, systemOneDir, StringComparison.Ordinal) || !string.Equals(saved.SystemOneUrl, systemOneUrl, StringComparison.Ordinal);
        }

        // The variables set for the child after the usual cleanup. The child always gets MODOPS_SYSTEM_ONE_URL: the captured URL, or SystemOneUrl.Default (the
        // client's own default) when the token's URL is empty. Without it Invoke-QaLaunch.ps1 would read system_one_url from the settings file when it starts,
        // after the boundary re-check, and a URL saved during the hand-over would drive the vision verdicts without ever being bound.
        public static Dictionary<string, string> Pinned(string mo2Root, string gameData, string systemOneDir, string systemOneUrl, string baseline)
        {
            return new Dictionary<string, string> {
                { "MODOPS_MO2_ROOT", mo2Root }, { "MODOPS_GAME_DATA", gameData }, { "MODOPS_SYSTEM_ONE_DIR", systemOneDir },
                { "MODOPS_SYSTEM_ONE_URL", string.IsNullOrEmpty(systemOneUrl) ? SystemOneUrl.Default : systemOneUrl },
                { "MODOPS_FORMAL_SAVES_BASELINE", baseline }
            };
        }
    }
}
