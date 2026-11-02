// The delegated launcher route (route-1; design DESIGN-ROUTE.r16): the non-UI half. Every method takes explicit roots and paths, so the tests run on synthetic folders; the host
// (MainForm.cs) passes the launcher's own folders in, and the consent writer in as a delegate. This file names no fixed launcher folder, no process-ending route and no
// consent writer of its own. The records it writes are evidence: the route's safety rests on the observed state they bind (the stop entry and the press records, the consent
// file, the log match, the summary, the anchor, the run and Restore states, the child records, the resolved records and the used-word records).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

namespace SkyrimModOps
{
    public static class DelegatedRoute
    {
        // ------------------------------------------------------------------ names, limits and small helpers

        public const string StartSchema = "modops.route-start.v2", ChildSchema = "modops.route-child.v2", AnchorSchema = "modops.route-anchor.v4";
        public const string PressSchema = "modops.stop-press.v3", RestoreIntentSchema = "modops.restore-intent.v1", RestoreResultSchema = "modops.restore-result.v1";
        // AUTO-S0 (amendment 2026-10-24, OWNER-DECISION-11; review S0-2 E1): who pressed a Stop. Every press is the owner's. Until the reviewed controller-action route exists (a later
        // slice) no record and no file can make a press the controller's: the reader looks at the press records only, and the route never clears a Stop (ClearStopAction).
        // The owner's words of decision 11 are not in this source: Decision11QuoteSha256 is the SHA256 of their UTF-8 bytes (trimmed), and the words stay in private evidence and in the
        // clear request that the controller writes. The digest repeats tools/autonomy.py DECISION_11_QUOTE_SHA256 (a Python test pins the two to each other). It is a field only so
        // that the tests can set the digest of synthetic words and restore it; no production code assigns it.
        public const string PressSchemaV2 = "modops.stop-press.v2", OriginOwner = "owner", Decision11Id = "OWNER-DECISION-11";
        public static string Decision11QuoteSha256 = "b465990a412407ef69ddd160248bd100e25e21c948c1b377dfe398129f751494";
        public const string RequestSchema = "modops.delegation-request.v2", ResultSchema = "modops.delegation-result.v1", ResolvedSchema = "modops.route-resolved.v1";
        public const string AuditSchema = "modops.delegation-audit.v1", ClaimSchema = "modops.delegation-claim.v1", WordSchema = "modops.delegation-word.v1";
        public const string RouteStateSchema = "modops.route-state.v1", FailureSchema = "modops.press-failure.v1";
        public const int MaxItems = 8192, MaxPresses = 65536;
        public const int RecordLimit = 4096, SummaryLimit = 65536, FolderRecordLimit = 16 * 1024 * 1024, AnchorLimit = 8 * 1024 * 1024, LockLimit = 65536;
        public const int PressListLimit = 8 * 1024 * 1024, RequestLimit = 16 * 1024, StateLimit = 4096;

        public static readonly Regex RunIdPattern = new Regex(@"\Arun-[0-9]{8}T[0-9]{9}Z-[0-9a-f]{8}\z", RegexOptions.CultureInvariant);
        static readonly Regex Hex64 = new Regex(@"\A[0-9a-f]{64}\z", RegexOptions.CultureInvariant);
        static readonly Regex HashOrAbsent = new Regex(@"\A(?:[0-9a-f]{64}|absent)\z", RegexOptions.CultureInvariant);
        static readonly Regex PressFile = new Regex(@"\A[0-9]{8}T[0-9]{13}Z-[0-9a-f]{32}\.json\z", RegexOptions.CultureInvariant);
        static readonly Regex RestoreStemPattern = new Regex(@"\A[0-9]{8}T[0-9]{13}Z-[0-9a-f]{32}\z", RegexOptions.CultureInvariant);
        static readonly Regex RestoreFolderPattern = new Regex(@"\A(run-[0-9]{8}T[0-9]{9}Z-[0-9a-f]{8})-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}\z", RegexOptions.CultureInvariant);
        static readonly Regex RequestIdPattern = new Regex(@"\A[A-Za-z0-9-]{8,64}\z", RegexOptions.CultureInvariant);
        static readonly Regex MessageUtcPattern = new Regex(@"\A[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z\z", RegexOptions.CultureInvariant);
        static readonly Regex FileIdPattern = new Regex(@"\A[0-9a-f]{8}-[0-9a-f]{16}\z", RegexOptions.CultureInvariant);

        public static string Sha(byte[] bytes)
        {
            using (SHA256 h = SHA256.Create()) { return Payload.Hex(h.ComputeHash(bytes)); }
        }

        public static string Sha(string text) { return Sha(new UTF8Encoding(false).GetBytes(text)); }

        public static byte[] Utf8(string text) { return new UTF8Encoding(false).GetBytes(text); }

        public static string UtcText(DateTime utc) { return utc.ToUniversalTime().ToString("yyyy-MM-dd'T'HH:mm:ss.fff'Z'", CultureInfo.InvariantCulture); }

        static bool SameBytes(byte[] a, byte[] b)
        {
            if (a == null || b == null || a.Length != b.Length) { return false; }
            for (int i = 0; i < a.Length; i++) { if (a[i] != b[i]) { return false; } }
            return true;
        }

        static Dictionary<string, object> Obj(params object[] pairs)
        {
            Dictionary<string, object> d = new Dictionary<string, object>(StringComparer.Ordinal);
            for (int i = 0; i + 1 < pairs.Length; i += 2) { d[(string)pairs[i]] = pairs[i + 1]; }
            return d;
        }

        // A message for the log, in the active language; never throws.
        static void Report(Action<string> log, string key, Exception ex)
        {
            try { if (log != null) { log(Lang.T(key) + (ex == null ? "" : ": " + ex.Message)); } } catch (Exception) { }
        }

        public static string AutopilotFolder(string dataRoot) { return Path.Combine(dataRoot, "autopilot"); }
        public static string AnchorsFolder(string dataRoot) { return Path.Combine(AutopilotFolder(dataRoot), "anchors"); }
        public static string DelegationFolder(string dataRoot) { return Path.Combine(dataRoot, "delegation"); }
        public static string StartsFolder(string dataRoot) { return Path.Combine(DelegationFolder(dataRoot), "starts"); }
        public static string RestoresFolder(string dataRoot) { return Path.Combine(DelegationFolder(dataRoot), "restores"); }
        public static string PressesFolder(string dataRoot) { return Path.Combine(DelegationFolder(dataRoot), "presses"); }
        public static string PressFailuresFolder(string dataRoot) { return Path.Combine(DelegationFolder(dataRoot), "press-failures"); }
        public static string RequestsFolder(string dataRoot) { return Path.Combine(DelegationFolder(dataRoot), "requests"); }
        public static string ClaimsFolder(string dataRoot) { return Path.Combine(DelegationFolder(dataRoot), "claims"); }
        public static string WordsFolder(string dataRoot) { return Path.Combine(DelegationFolder(dataRoot), "words"); }
        public static string AuditFolder(string dataRoot) { return Path.Combine(DelegationFolder(dataRoot), "audit"); }
        public static string ResultsFolder(string dataRoot) { return Path.Combine(DelegationFolder(dataRoot), "results"); }
        public static string ResolvedFolder(string dataRoot) { return Path.Combine(DelegationFolder(dataRoot), "resolved"); }
        public static string StateFolder(string dataRoot) { return Path.Combine(DelegationFolder(dataRoot), "state"); }

        public static string StartPath(string dataRoot, string runId) { return Path.Combine(StartsFolder(dataRoot), runId + ".json"); }
        public static string RunChildPath(string dataRoot, string runId) { return Path.Combine(StartsFolder(dataRoot), runId + ".child.json"); }
        public static string RestoreChildPath(string dataRoot, string stem) { return Path.Combine(RestoresFolder(dataRoot), stem + ".child.json"); }
        static string RestoreIntentPath(string dataRoot, string stem) { return Path.Combine(RestoresFolder(dataRoot), stem + ".intent.json"); }
        static string RestoreResultPath(string dataRoot, string stem) { return Path.Combine(RestoresFolder(dataRoot), stem + ".result.json"); }
        public static string ResultPath(string dataRoot, string requestId) { return Path.Combine(ResultsFolder(dataRoot), requestId + ".json"); }
        public static string SummaryPathOf(string dataRoot, string runId) { return Path.Combine(AutopilotFolder(dataRoot), runId + ".summary.json"); }
        public static string LockPathOf(string dataRoot, string runId) { return Path.Combine(AutopilotFolder(dataRoot), runId, ".modops-autopilot.lock"); }

        // ------------------------------------------------------------------ JSON in, JSON out

        // Compact JSON with the keys of every object in ordinal order, so the same value always has the same bytes (the states, the anchors and the hashes rest on this).
        public static string Canon(object value)
        {
            StringBuilder b = new StringBuilder();
            CanonWrite(b, value);
            return b.ToString();
        }

        // A value that is already canonical JSON text (a stored state), written as it is.
        public sealed class Raw
        {
            public readonly string Text;
            public Raw(string text) { Text = text; }
        }

        static void CanonWrite(StringBuilder b, object value)
        {
            if (value == null) { b.Append("null"); return; }
            if (value is bool) { b.Append((bool)value ? "true" : "false"); return; }
            string text = value as string;
            if (text != null) { CanonString(b, text); return; }
            if (value is int || value is long || value is uint || value is short || value is byte) { b.Append(Convert.ToString(value, CultureInfo.InvariantCulture)); return; }
            Json.StrictNumber number = value as Json.StrictNumber;
            if (number != null) { b.Append(number.Text); return; }
            Raw raw = value as Raw;
            if (raw != null) { b.Append(raw.Text); return; }
            Dictionary<string, object> map = value as Dictionary<string, object>;
            if (map != null)
            {
                List<string> keys = new List<string>(map.Keys);
                keys.Sort(StringComparer.Ordinal);
                b.Append('{');
                for (int i = 0; i < keys.Count; i++)
                {
                    if (i > 0) { b.Append(','); }
                    CanonString(b, keys[i]); b.Append(':'); CanonWrite(b, map[keys[i]]);
                }
                b.Append('}');
                return;
            }
            System.Collections.IEnumerable list = value as System.Collections.IEnumerable;
            if (list != null)
            {
                b.Append('[');
                bool first = true;
                foreach (object item in list) { if (!first) { b.Append(','); } first = false; CanonWrite(b, item); }
                b.Append(']');
                return;
            }
            throw new ArgumentException("A value the route writer does not know.");
        }

        static void CanonString(StringBuilder b, string text)
        {
            b.Append('"');
            foreach (char c in text)
            {
                if (c == '"') { b.Append("\\\""); }
                else if (c == '\\') { b.Append("\\\\"); }
                else if (c == '\n') { b.Append("\\n"); }
                else if (c == '\r') { b.Append("\\r"); }
                else if (c == '\t') { b.Append("\\t"); }
                else if (c < 0x20 || c > 0x7e) { b.Append("\\u").Append(((int)c).ToString("x4", CultureInfo.InvariantCulture)); }
                else { b.Append(c); }
            }
            b.Append('"');
        }

        // Creates `path` and never replaces an existing file; the folder chain must be plain. The bytes are flushed to the disk and, with verify, read back and compared.
        public static void CreateOnly(string path, byte[] bytes, bool verify)
        {
            string folder = Path.GetDirectoryName(path);
            AutopilotRun.PlainFolders(folder, true);
            Directory.CreateDirectory(folder);
            AutopilotRun.PlainFolders(folder, false);
            using (FileStream f = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.Read))
            {
                f.Write(bytes, 0, bytes.Length);
                f.Flush(true);
            }
            if (verify && !SameBytes(AutopilotRun.ReadPlain(path, Math.Max(bytes.Length, 1)), bytes)) { throw new IOException("The record does not read back as written."); }
        }

        static byte[] Doc(Dictionary<string, object> d) { return Utf8(Canon(d) + "\n"); }

        // A strict parse of a plain file within a limit; null when it is absent, not plain, over the limit or not a JSON object. `bytes` is what was parsed.
        static Dictionary<string, object> ReadObject(string path, int limit, out byte[] bytes)
        {
            bytes = null;
            try
            {
                bytes = AutopilotRun.ReadPlain(path, limit);
                return Json.ParseStrictObject(bytes, limit, 16, 1000000);
            }
            catch (Exception) { return null; }
        }

        // "absent" when no entry has that name; the sha256 of a plain file within the limit; an exception for anything else (a link, a folder, a read error, too large).
        static string HashOrAbsentOf(string path, int limit)
        {
            AutopilotRun.Entry e = AutopilotRun.Inspect(path);
            if (!e.Pending) { return "absent"; }
            if (!e.PlainFile || e.Error != null) { throw new IOException("Not a plain file."); }
            return Sha(AutopilotRun.ReadPlain(path, limit));
        }

        static bool IsPlainDirectory(string path)
        {
            try
            {
                FileAttributes a = File.GetAttributes(path);
                return (a & FileAttributes.Directory) != 0 && (a & FileAttributes.ReparsePoint) == 0;
            }
            catch (Exception) { return false; }
        }

        static bool Exact(Dictionary<string, object> d, params string[] keys)
        {
            return d != null && d.Count == keys.Length && new HashSet<string>(d.Keys, StringComparer.Ordinal).SetEquals(keys);
        }

        static string Text(Dictionary<string, object> d, string key)
        {
            object v;
            return d != null && d.TryGetValue(key, out v) && v is string ? (string)v : null;
        }

        static bool Whole(object v, out long value)
        {
            value = 0;
            Json.StrictNumber n = v as Json.StrictNumber;
            return n != null && n.TryGetInt64(out value) && n.Text == value.ToString(CultureInfo.InvariantCulture);
        }

        // ------------------------------------------------------------------ start records, child records and Restore records

        // Every launcher start leaves <data>\delegation\starts\<run id>.json before the run's process starts. Any failure throws: the run is never started without its record.
        public static void WriteStart(string dataRoot, AutopilotRun.Session s)
        {
            if (s == null || s.RunId == null || !RunIdPattern.IsMatch(s.RunId)) { throw new ArgumentException("A launcher run identity is required."); }
            if (s.StartedBy != AutopilotRun.ClickStart && s.StartedBy != AutopilotRun.SeriesStart && s.StartedBy != AutopilotRun.RouteStart) { throw new ArgumentException("Unknown start kind."); }
            Dictionary<string, object> doc = Obj("schema", StartSchema, "run_id", s.RunId, "started_by", s.StartedBy, "observed", s.ObservedLaunch,
                "request_id", s.RequestId, "utc", UtcText(DateTime.UtcNow));
            CreateOnly(StartPath(dataRoot, s.RunId), Doc(doc), true);
        }

        // The child record of a started process: its pid and the raw creation FILETIME of the launcher's own handle. Never throws: a failed write is logged and the child lives on.
        public static bool TryWriteChild(string path, ChildProcess p, Action<string> log)
        {
            try
            {
                long created = p.CreationTimeUtc.ToFileTimeUtc();
                Dictionary<string, object> doc = Obj("schema", ChildSchema, "started", true, "pid", p.Id, "creation_filetime", created);
                CreateOnly(path, Doc(doc), false);
                return true;
            }
            catch (Exception ex) { Report(log, "ap.child.unrecorded", ex); return false; }
        }

        // A start that never happens (a cancel, a failed start, a refused dispatch). Never throws.
        public static bool TryWriteNotStarted(string path, Action<string> log)
        {
            try
            {
                CreateOnly(path, Doc(Obj("schema", ChildSchema, "started", false)), false);
                return true;
            }
            catch (Exception ex) { Report(log, "ap.child.unrecorded", ex); return false; }
        }

        // The catch of a start that threw: writes `started: false` only when the run's start record exists and its child record does not. Never throws.
        public static void TryWriteNotStartedAfterFailure(string dataRoot, string runId, Action<string> log)
        {
            try
            {
                if (!AutopilotRun.Inspect(StartPath(dataRoot, runId)).Pending || AutopilotRun.Inspect(RunChildPath(dataRoot, runId)).Pending) { return; }
                TryWriteNotStarted(RunChildPath(dataRoot, runId), log);
            }
            catch (Exception ex) { Report(log, "ap.child.unrecorded", ex); }
        }

        // The intent of a Restore, written before it starts: <utc>-<guid>.intent.json. Returns the stem, or null (logged) when it could not be written: no Restore starts then.
        public static string TryWriteRestoreIntent(string dataRoot, string runId, string outDir, Action<string> log)
        {
            try
            {
                if (string.IsNullOrEmpty(runId) || runId.Length > 128 || string.IsNullOrEmpty(outDir)) { throw new ArgumentException("A Restore needs its run id and its out folder."); }
                string stem = DateTime.UtcNow.ToString("yyyyMMdd'T'HHmmssfffffff'Z'", CultureInfo.InvariantCulture) + "-" + Guid.NewGuid().ToString("N");
                Dictionary<string, object> doc = Obj("schema", RestoreIntentSchema, "run_id", runId, "out", outDir, "utc", UtcText(DateTime.UtcNow));
                CreateOnly(RestoreIntentPath(dataRoot, stem), Doc(doc), true);
                return stem;
            }
            catch (Exception ex) { Report(log, "ap.restore.unrecorded", ex); return null; }
        }

        // A Restore that did not start (the launcher was busy): its result says NOT_STARTED and holds no parsed result.
        public static bool TryWriteRestoreNotStarted(string dataRoot, string stem, string runId, string outDir, Action<string> log)
        {
            try
            {
                Dictionary<string, object> doc = Obj("schema", RestoreResultSchema, "run_id", runId, "exit", null, "result", null, "code", "NOT_STARTED", "out", outDir,
                    "record_sha256", "absent", "utc", UtcText(DateTime.UtcNow));
                CreateOnly(RestoreResultPath(dataRoot, stem), Doc(doc), true);
                return true;
            }
            catch (Exception ex) { Report(log, "ap.restore.unrecorded", ex); return false; }
        }

        // The result of a Restore that ran: the exit, the parsed result kind and code, the out folder and the sha256 of its recovery-record.json (or "absent").
        public static bool TryWriteRestoreResult(string dataRoot, string stem, string runId, int exit, LaunchRecovery.Result result, string outDir, Action<string> log)
        {
            try
            {
                string record;
                try { record = HashOrAbsentOf(Path.Combine(outDir, "recovery-record.json"), FolderRecordLimit); }
                catch (Exception) { record = "unreadable"; }
                Dictionary<string, object> doc = Obj("schema", RestoreResultSchema, "run_id", runId, "exit", exit, "result", result == null ? null : result.Kind,
                    "code", result == null ? null : result.Code, "out", outDir, "record_sha256", record, "utc", UtcText(DateTime.UtcNow));
                CreateOnly(RestoreResultPath(dataRoot, stem), Doc(doc), true);
                return true;
            }
            catch (Exception ex) { Report(log, "ap.restore.unrecorded", ex); return false; }
        }

        // ------------------------------------------------------------------ Stop is durable: the press records, the stop entry, the press-failure markers

        // One record per Stop press and per Clear: <utc>-<guid>.json, created with CreateNew and flushed. False on any failure (never throws). Every press is the owner's; a Stop press
        // made while a run is active records that run's id (runId, null otherwise), as history only: it makes no press the controller's (review S0-2 E1). Exact shape of the v3
        // record: schema, kind, utc, pid, run_id.
        public static bool RecordPress(string dataRoot, string kind, string runId = null)
        {
            string name;
            return TryRecordPress(dataRoot, kind, runId, out name);
        }

        public static bool TryRecordPress(string dataRoot, string kind, string runId, out string name)
        {
            name = null;
            try
            {
                if (kind != "stop" && kind != "clear") { return false; }
                if (runId != null && (kind != "stop" || !RunIdPattern.IsMatch(runId))) { return false; }
                DateTime now = DateTime.UtcNow;
                string leaf = now.ToString("yyyyMMdd'T'HHmmssfffffff'Z'", CultureInfo.InvariantCulture) + "-" + Guid.NewGuid().ToString("N") + ".json";
                CreateOnly(Path.Combine(PressesFolder(dataRoot), leaf), Doc(Obj("schema", PressSchema, "kind", kind, "utc", UtcText(now), "pid", System.Diagnostics.Process.GetCurrentProcess().Id, "run_id", runId)), false);
                name = leaf;
                return true;
            }
            catch (Exception) { return false; }
        }

        // ---- press records, read in exactly their supported shape (review S0-1 D3)

        public sealed class PressInfo
        {
            public string Name, Schema, Kind, RunId;
            public DateTime Utc;
        }

        // The exact shape of one press record. stop-press.v3: schema, kind, utc, pid, run_id (null or a run id). stop-press.v2 (before the origin work, read as the owner's): schema, kind,
        // utc, pid. An unknown schema, a missing or extra field, a kind other than stop and clear, a malformed time, pid or run id is not a record: false.
        public static bool ReadPress(string dataRoot, string name, out PressInfo info)
        {
            info = null;
            try
            {
                if (name == null || !PressFile.IsMatch(name)) { return false; }
                byte[] bytes;
                Dictionary<string, object> d = ReadObject(Path.Combine(PressesFolder(dataRoot), name), RecordLimit, out bytes);
                if (d == null) { return false; }
                string schema = Text(d, "schema"), kind = Text(d, "kind"), stamp = Text(d, "utc");
                bool v3 = schema == PressSchema;
                DateTime utc = DateTime.MinValue;
                long pid = 0;
                if ((!v3 && schema != PressSchemaV2) || (kind != "stop" && kind != "clear") || stamp == null || !TryMessageUtc(stamp, out utc) || !d.ContainsKey("pid") || !Whole(d["pid"], out pid) || pid < 0) { return false; }
                if (!(v3 ? Exact(d, "schema", "kind", "utc", "pid", "run_id") : Exact(d, "schema", "kind", "utc", "pid"))) { return false; }
                string run = null;
                if (v3 && d["run_id"] != null)
                {
                    run = d["run_id"] as string;
                    if (run == null || !RunIdPattern.IsMatch(run) || kind != "stop") { return false; }
                }
                info = new PressInfo { Name = name, Schema = schema, Kind = kind, RunId = run, Utc = utc };
                return true;
            }
            catch (Exception) { return false; }
        }

        // The origins of every Stop press since the last Clear, in press order: every one is the owner's (review S0-2 E1). Every record is read in its exact shape first (a Clear record
        // is no exception: it resets nothing before it has been validated). false (and no list) when any record is unreadable, unknown or malformed. No other file is read: an
        // attestation file of any shape, in any folder, changes nothing here. A record of the v2 schema is the owner's as well.
        public static bool TryStopOrigins(string dataRoot, IList<string> names, out string[] origins)
        {
            origins = new string[0];
            try
            {
                List<string> since = new List<string>();
                foreach (string name in names)
                {
                    PressInfo info;
                    if (!ReadPress(dataRoot, name, out info)) { return false; }
                    if (info.Kind == "clear") { since.Clear(); continue; }
                    since.Add(OriginOwner);
                }
                origins = since.ToArray();
                return true;
            }
            catch (Exception) { origins = new string[0]; return false; }
        }

        // The decision-11 words: the owner's quoted words, compared by digest (trailing white space aside). A standing word, not a fresh one. It clears nothing now (review S0-2 E1); the request parser still knows it.
        public static bool IsDecision11Word(Word w)
        {
            return w != null && w.Text != null && Sha(w.Text.Trim()) == Decision11QuoteSha256;
        }

        // A press or Clear whose record failed also leaves this marker; while any entry is in the folder every action and the route's start refuse (STOP_STATE).
        public static bool RecordPressFailure(string dataRoot, string kind)
        {
            try
            {
                string name = DateTime.UtcNow.ToString("yyyyMMdd'T'HHmmssfffffff'Z'", CultureInfo.InvariantCulture) + "-" + Guid.NewGuid().ToString("N") + ".json";
                CreateOnly(Path.Combine(PressFailuresFolder(dataRoot), name), Doc(Obj("schema", FailureSchema, "kind", kind, "pid", System.Diagnostics.Process.GetCurrentProcess().Id)), false);
                return true;
            }
            catch (Exception) { return false; }
        }

        // True when the press-failures folder holds an entry or cannot be inspected (a doubt is a failure).
        public static bool PressFailuresPresent(string dataRoot)
        {
            try
            {
                string folder = PressFailuresFolder(dataRoot);
                AutopilotRun.PlainFolders(folder, true);
                if (!Directory.Exists(folder)) { return false; }
                foreach (string entry in Directory.EnumerateFileSystemEntries(folder)) { return true; }
                return false;
            }
            catch (Exception) { return true; }
        }

        // A protective stop write during a request (the close hook, a consent click) is audited: an intent record, the write, then an outcome record. The audit uses sequence 0 (the
        // replay scan ignores it, so a click before the claim does not turn the request into a replay). Neither record can stop the write: an audit that fails or throws is ignored.
        // The records name the stop entry (`target`) with its sha256 or `absent` before and after the write. The outcome is that of this write alone; the process-wide flags are recorded
        // as separate fields. Reading the target is a bounded read of a file that is empty or absent, and a failure of it is recorded as `unreadable`, never an obstacle to the write.
        public sealed class ProtectiveResult
        {
            public string Outcome;
            public bool ProcessStopEntryFailed, ProcessPressUnrecorded;
        }

        public static void ProtectiveStop(Audit audit, string reason, string target, Action write, Func<ProtectiveResult> result)
        {
            string before = TargetState(target);
            TryAuditProtective(audit, "intent", reason, target, before, null, null, null);
            try { write(); }
            finally
            {
                ProtectiveResult r;
                try { r = result == null ? null : result(); } catch (Exception) { r = new ProtectiveResult { Outcome = "FAILED:OUTCOME" }; }
                TryAuditProtective(audit, "outcome", reason, target, before, TargetState(target), r == null ? null : r.Outcome, r);
            }
        }

        static string TargetState(string path)
        {
            try { return path == null ? null : HashOrAbsentOf(path, RecordLimit); }
            catch (Exception) { return "unreadable"; }
        }

        public static bool TryAuditProtective(Audit audit, string phase, string reason, string target, string before, string after, string outcome, ProtectiveResult flags)
        {
            try
            {
                Dictionary<string, object> checks = Obj("reason", reason);
                if (flags != null) { checks["process_stop_entry_failed"] = flags.ProcessStopEntryFailed; checks["process_press_unrecorded"] = flags.ProcessPressUnrecorded; }
                return audit != null && audit.Write(0, phase, "protective_stop", checks, target, before, after, null, outcome);
            }
            catch (Exception) { return false; }
        }

        // The stop entry through AutopilotRun.RequestStop (unchanged), then, when recordPress is true, the press record in a finally, so a failed entry write still records the press.
        // entryWritten: the entry exists as a plain file now (written or verified). pressRecorded: the record was created; true when recordPress is false. Never throws.
        public static void WriteStop(string dataRoot, bool recordPress, out bool entryWritten, out bool pressRecorded)
        {
            entryWritten = false;
            pressRecorded = !recordPress;
            try
            {
                try { AutopilotRun.RequestStop(dataRoot); entryWritten = true; }
                catch (Exception) { entryWritten = false; }
            }
            finally
            {
                if (recordPress) { pressRecorded = RecordPress(dataRoot, "stop"); }
            }
        }

        // The read-only check after a Stop press on the running path: true when the kill-switch entry is not pending, reports an error, or is not a plain file.
        // A read-only plain file is a pending plain entry (RequestStop only verifies it), so it is not missing.
        public static bool StopEntryMissing(AutopilotRun.Entry entry)
        {
            return entry == null || !entry.Pending || entry.Error != null || !entry.PlainFile;
        }

        // The ordinally sorted names of the press records from one enumeration. problem: null, or STOP_STATE when the folder cannot be read, holds an unknown entry or holds more
        // than MaxPresses records (the route never moves press records).
        public static bool TryListPresses(string dataRoot, out string[] names, out string problem, int max = MaxPresses)
        {
            names = new string[0];
            problem = null;
            try
            {
                string folder = PressesFolder(dataRoot);
                AutopilotRun.PlainFolders(folder, true);
                if (!Directory.Exists(folder)) { return true; }
                List<string> list = new List<string>();
                foreach (string entry in Directory.EnumerateFileSystemEntries(folder))
                {
                    string leaf = Path.GetFileName(entry);
                    if (!PressFile.IsMatch(leaf)) { problem = "STOP_STATE"; return false; }
                    list.Add(leaf);
                    if (list.Count > max) { problem = "STOP_STATE"; return false; }
                }
                list.Sort(StringComparer.Ordinal);
                foreach (string leaf in list)
                {
                    PressInfo info;
                    if (!ReadPress(dataRoot, leaf, out info)) { problem = "STOP_STATE"; return false; }   // review S0-1 D3: an unknown or malformed record refuses every reader
                }
                names = list.ToArray();
                return true;
            }
            catch (Exception) { problem = "STOP_STATE"; return false; }
        }

        // The sha256 of the sorted names joined by LF (the empty list included): every recorded press or Clear changes it.
        public static string PressesSha256(IList<string> names)
        {
            string[] copy = new string[names.Count];
            names.CopyTo(copy, 0);
            return Sha(string.Join("\n", copy));
        }

        // The greatest `utc` among the press records (a plain file of at most 4 KiB each); false when one cannot be read. `any` is false for an empty list.
        public static bool TryNewestPress(string dataRoot, IList<string> names, out DateTime newest, out bool any)
        {
            newest = DateTime.MinValue;
            any = false;
            try
            {
                foreach (string name in names)
                {
                    PressInfo info;
                    if (!ReadPress(dataRoot, name, out info)) { return false; }
                    if (!any || info.Utc > newest) { newest = info.Utc; }
                    any = true;
                }
                return true;
            }
            catch (Exception) { return false; }
        }

        static bool TryMessageUtc(string text, out DateTime utc)
        {
            utc = DateTime.MinValue;
            return MessageUtcPattern.IsMatch(text) &&
                DateTime.TryParseExact(text, "yyyy-MM-dd'T'HH:mm:ss.fff'Z'", CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal | DateTimeStyles.AdjustToUniversal, out utc);
        }

        // The kind ("stop" or "clear") and time of a press record; null when unreadable.
        public static string PressKind(string dataRoot, string name, out DateTime utc)
        {
            utc = DateTime.MinValue;
            PressInfo info;
            if (!ReadPress(dataRoot, name, out info)) { return null; }
            utc = info.Utc;
            return info.Kind;
        }

        // ------------------------------------------------------------------ the process query (the seam beneath CreationFiletime) and file identity

        public enum Liveness { Live, Gone, Failed }

        // The three Win32 calls beneath CreationFiletime. A test replaces the object; Open returns IntPtr.Zero with the last error.
        public interface IProcessApi
        {
            IntPtr Open(int pid, out int error);
            int Wait(IntPtr handle, int milliseconds);
            bool Times(IntPtr handle, out long created);
            void Close(IntPtr handle);
        }

        sealed class WinProcessApi : IProcessApi
        {
            [DllImport("kernel32.dll", SetLastError = true)]
            static extern IntPtr OpenProcess(uint access, bool inherit, int pid);
            [DllImport("kernel32.dll")]
            static extern int WaitForSingleObject(IntPtr handle, int milliseconds);
            [DllImport("kernel32.dll", SetLastError = true)]
            static extern bool GetProcessTimes(IntPtr process, out long created, out long exited, out long kernel, out long user);
            [DllImport("kernel32.dll")]
            static extern bool CloseHandle(IntPtr handle);

            public IntPtr Open(int pid, out int error)
            {
                IntPtr h = OpenProcess(0x1000 | 0x100000, false, pid);  // PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE
                error = h == IntPtr.Zero ? Marshal.GetLastWin32Error() : 0;
                return h;
            }
            public int Wait(IntPtr handle, int milliseconds) { return WaitForSingleObject(handle, milliseconds); }
            public bool Times(IntPtr handle, out long created)
            {
                long exited, kernel, user;
                return GetProcessTimes(handle, out created, out exited, out kernel, out user);
            }
            public void Close(IntPtr handle) { CloseHandle(handle); }
        }

        public static IProcessApi ProcessApi = new WinProcessApi();

        public const int ErrorInvalidParameter = 87, WaitObject0 = 0, WaitTimeout = 0x102;

        // Live: the process exists, has not exited (WAIT_TIMEOUT on the very handle that is read) and `filetime` is its raw creation FILETIME. Gone: only ERROR_INVALID_PARAMETER from
        // OpenProcess (no such pid) or WAIT_OBJECT_0 (it exited while a handle kept the object). Failed: anything else (a denied open, WAIT_FAILED, an unreadable time).
        public static Liveness CreationFiletime(int pid, out long filetime) { return CreationFiletime(ProcessApi, pid, out filetime); }

        public static Liveness CreationFiletime(IProcessApi api, int pid, out long filetime)
        {
            filetime = 0;
            int error;
            IntPtr h;
            try { h = api.Open(pid, out error); }
            catch (Exception) { return Liveness.Failed; }
            if (h == IntPtr.Zero) { return error == ErrorInvalidParameter ? Liveness.Gone : Liveness.Failed; }
            try
            {
                int waited = api.Wait(h, 0);
                if (waited == WaitObject0) { return Liveness.Gone; }
                if (waited != WaitTimeout) { return Liveness.Failed; }
                long created;
                if (!api.Times(h, out created)) { return Liveness.Failed; }
                filetime = created;
                return Liveness.Live;
            }
            catch (Exception) { return Liveness.Failed; }
            finally { try { api.Close(h); } catch (Exception) { } }
        }

        [StructLayout(LayoutKind.Sequential)]
        struct FileInformation
        {
            public uint Attributes; public System.Runtime.InteropServices.ComTypes.FILETIME Created, Accessed, Written;
            public uint VolumeSerial, SizeHigh, SizeLow, Links, IndexHigh, IndexLow;
        }

        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool GetFileInformationByHandle(Microsoft.Win32.SafeHandles.SafeFileHandle handle, out FileInformation info);

        public static void RequireSingleLink(Microsoft.Win32.SafeHandles.SafeFileHandle handle)
        {
            FileInformation info;
            if (!GetFileInformationByHandle(handle, out info) || info.Links != 1 ||
                (info.Attributes & (uint)(FileAttributes.ReparsePoint | FileAttributes.Directory | FileAttributes.Device)) != 0)
            { throw new IOException("Evidence must be a plain single-link file."); }
        }

        // "<8 hex volume serial>-<16 hex file index>" of an existing file: it changes when the entry is deleted and created again, even when NTFS tunnelling gives the new file the old
        // creation time. Throws when the file cannot be opened or asked.
        public static string FileIdentity(string path)
        {
            using (FileStream f = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
            {
                FileInformation info;
                if (!GetFileInformationByHandle(f.SafeFileHandle, out info)) { throw new IOException("The file identity could not be read."); }
                ulong index = ((ulong)info.IndexHigh << 32) | info.IndexLow;
                return info.VolumeSerial.ToString("x8", CultureInfo.InvariantCulture) + "-" + index.ToString("x16", CultureInfo.InvariantCulture);
            }
        }

        // ------------------------------------------------------------------ the watched sets: run states, Restore states, the listing and the quiet tests

        public sealed class RunState
        {
            public string RunId = "", Start = "absent", Child = "absent", Summary = "absent";   // "<64 hex>" or "absent"
            public bool Folder;
            public string CanonText() { return Canon(Obj("run_id", RunId, "start", Start, "child", Child, "folder", Folder, "summary", Summary)); }
        }

        public sealed class FolderState
        {
            public string Name = "", Record = "absent";
            public string CanonText() { return Canon(Obj("name", Name, "record", Record)); }
        }

        public sealed class RecordState
        {
            public string Name = "", RunId = "", Intent = "absent", Child = "absent", Result = "absent";
            public string CanonText() { return Canon(Obj("name", Name, "run_id", RunId, "intent", Intent, "child", Child, "result", Result)); }
        }

        static RunState AbsentRun(string runId) { return new RunState { RunId = runId }; }

        // A run state from a parsed request or anchor; null unless it has exactly the five keys with well-formed values.
        public static RunState ParseRun(Dictionary<string, object> d)
        {
            if (!Exact(d, "run_id", "start", "child", "folder", "summary")) { return null; }
            string id = Text(d, "run_id"), start = Text(d, "start"), child = Text(d, "child"), summary = Text(d, "summary");
            if (id == null || !RunIdPattern.IsMatch(id) || start == null || !HashOrAbsent.IsMatch(start) || child == null || !HashOrAbsent.IsMatch(child) ||
                summary == null || !HashOrAbsent.IsMatch(summary) || !(d["folder"] is bool)) { return null; }
            return new RunState { RunId = id, Start = start, Child = child, Summary = summary, Folder = (bool)d["folder"] };
        }

        // A Restore state, either a folder {name, record} or a record {name, run_id, intent, child, result}. Returns its canonical text, its name and the run it belongs to; null when malformed.
        public static string ParseRestore(Dictionary<string, object> d, out string name, out string runId)
        {
            name = null; runId = null;
            if (Exact(d, "name", "record"))
            {
                string n = Text(d, "name"), record = Text(d, "record");
                Match m = n == null ? null : RestoreFolderPattern.Match(n);
                if (m == null || !m.Success || record == null || !HashOrAbsent.IsMatch(record)) { return null; }
                name = n; runId = m.Groups[1].Value;
                return new FolderState { Name = n, Record = record }.CanonText();
            }
            if (Exact(d, "name", "run_id", "intent", "child", "result"))
            {
                string n = Text(d, "name"), id = Text(d, "run_id"), intent = Text(d, "intent"), child = Text(d, "child"), result = Text(d, "result");
                if (n == null || !RestoreStemPattern.IsMatch(n) || id == null || !RunIdPattern.IsMatch(id) || intent == null || !Hex64.IsMatch(intent) ||
                    child == null || !HashOrAbsent.IsMatch(child) || result == null || !HashOrAbsent.IsMatch(result)) { return null; }
                name = n; runId = id;
                return new RecordState { Name = n, RunId = id, Intent = intent, Child = child, Result = result }.CanonText();
            }
            return null;
        }

        public sealed class Listing
        {
            public readonly SortedDictionary<string, RunState> Runs = new SortedDictionary<string, RunState>(StringComparer.Ordinal);
            public readonly SortedDictionary<string, FolderState> Folders = new SortedDictionary<string, FolderState>(StringComparer.Ordinal);
            public readonly SortedDictionary<string, RecordState> Records = new SortedDictionary<string, RecordState>(StringComparer.Ordinal);
            public readonly List<string> Unknown = new List<string>();   // "<set>:<name>" of every unknown or unreadable entry; never accepted by anything
            public string Problem;                                       // null, or UNREADABLE when a watched folder could not be inspected at all
            public bool TooMany;                                         // more than Max (MaxItems) items in a set
            public int Max = MaxItems;
            public int RestoreCount { get { return Folders.Count + Records.Count; } }
        }

        // Both watched sets. Never throws: a folder that cannot be inspected sets Problem. `recoveryRoot` may be null (no Restore folders).
        public static Listing List(string dataRoot, string recoveryRoot, int maxItems = MaxItems)
        {
            Listing l = new Listing { Max = maxItems };
            try
            {
                ListRuns(dataRoot, l);
                ListRestoreFolders(recoveryRoot, l);
                ListRestoreRecords(dataRoot, l);
            }
            catch (Exception) { l.Problem = "UNREADABLE"; }
            if (l.Runs.Count > maxItems || l.RestoreCount > maxItems || l.Unknown.Count > maxItems) { l.TooMany = true; }
            return l;
        }

        static List<string> EntriesOf(string folder, Listing l)
        {
            List<string> list = new List<string>();
            AutopilotRun.PlainFolders(folder, true);
            if (!Directory.Exists(folder)) { return list; }
            foreach (string entry in Directory.EnumerateFileSystemEntries(folder))
            {
                list.Add(entry);
                if (list.Count > 3 * l.Max + 16) { l.TooMany = true; break; }
            }
            return list;
        }

        static void ListRuns(string dataRoot, Listing l)
        {
            HashSet<string> ids = new HashSet<string>(StringComparer.Ordinal), folders = new HashSet<string>(StringComparer.Ordinal);
            foreach (string path in EntriesOf(AutopilotFolder(dataRoot), l))
            {
                string leaf = Path.GetFileName(path);
                if (leaf == "anchors") { if (!IsPlainDirectory(path)) { l.Unknown.Add("autopilot:" + leaf); } continue; }
                if (RunIdPattern.IsMatch(leaf))
                {
                    if (IsPlainDirectory(path)) { folders.Add(leaf); ids.Add(leaf); } else { l.Unknown.Add("autopilot:" + leaf); }
                    continue;
                }
                const string summarySuffix = ".summary.json";
                if (leaf.EndsWith(summarySuffix, StringComparison.Ordinal) && RunIdPattern.IsMatch(leaf.Substring(0, leaf.Length - summarySuffix.Length)))
                {
                    AutopilotRun.Entry e = AutopilotRun.Inspect(path);
                    if (e.Pending && e.PlainFile && e.Error == null) { ids.Add(leaf.Substring(0, leaf.Length - summarySuffix.Length)); continue; }
                }
                l.Unknown.Add("autopilot:" + leaf);
            }
            foreach (string path in EntriesOf(StartsFolder(dataRoot), l))
            {
                string leaf = Path.GetFileName(path);
                const string childSuffix = ".child.json";
                string id = null;
                if (leaf.EndsWith(childSuffix, StringComparison.Ordinal)) { id = leaf.Substring(0, leaf.Length - childSuffix.Length); }
                else if (leaf.EndsWith(".json", StringComparison.Ordinal)) { id = leaf.Substring(0, leaf.Length - 5); }
                if (id != null && RunIdPattern.IsMatch(id)) { ids.Add(id); } else { l.Unknown.Add("starts:" + leaf); }
            }
            foreach (string id in ids)
            {
                try
                {
                    RunState s = new RunState { RunId = id, Folder = folders.Contains(id) };
                    s.Start = HashOrAbsentOf(StartPath(dataRoot, id), RecordLimit);
                    s.Child = HashOrAbsentOf(RunChildPath(dataRoot, id), RecordLimit);
                    s.Summary = HashOrAbsentOf(SummaryPathOf(dataRoot, id), SummaryLimit);
                    l.Runs[id] = s;
                }
                catch (Exception) { l.Unknown.Add("run:" + id); }
            }
        }

        static void ListRestoreFolders(string recoveryRoot, Listing l)
        {
            if (string.IsNullOrEmpty(recoveryRoot)) { return; }
            foreach (string path in EntriesOf(recoveryRoot, l))
            {
                string leaf = Path.GetFileName(path);
                if (!RestoreFolderPattern.IsMatch(leaf) || !IsPlainDirectory(path)) { l.Unknown.Add("recovery:" + leaf); continue; }
                try { l.Folders[leaf] = new FolderState { Name = leaf, Record = HashOrAbsentOf(Path.Combine(path, "recovery-record.json"), FolderRecordLimit) }; }
                catch (Exception) { l.Unknown.Add("recovery:" + leaf); }
            }
        }

        static void ListRestoreRecords(string dataRoot, Listing l)
        {
            HashSet<string> stems = new HashSet<string>(StringComparer.Ordinal);
            foreach (string path in EntriesOf(RestoresFolder(dataRoot), l))
            {
                string leaf = Path.GetFileName(path), stem = null;
                foreach (string suffix in new[] { ".intent.json", ".child.json", ".result.json" })
                {
                    if (leaf.EndsWith(suffix, StringComparison.Ordinal)) { stem = leaf.Substring(0, leaf.Length - suffix.Length); break; }
                }
                if (stem != null && RestoreStemPattern.IsMatch(stem)) { stems.Add(stem); } else { l.Unknown.Add("restores:" + leaf); }
            }
            foreach (string stem in stems)
            {
                try
                {
                    byte[] intent;
                    Dictionary<string, object> d = ReadObject(RestoreIntentPath(dataRoot, stem), RecordLimit, out intent);
                    string runId = Text(d, "run_id");
                    if (d == null || runId == null || !RunIdPattern.IsMatch(runId)) { l.Unknown.Add("restore:" + stem); continue; }
                    l.Records[stem] = new RecordState { Name = stem, RunId = runId, Intent = Sha(intent),
                        Child = HashOrAbsentOf(RestoreChildPath(dataRoot, stem), RecordLimit), Result = HashOrAbsentOf(RestoreResultPath(dataRoot, stem), RecordLimit) };
                }
                catch (Exception) { l.Unknown.Add("restore:" + stem); }
            }
        }

        // The canonical states of the Restore folders and records of one run, sorted by name.
        public static List<string> RestoreStatesOf(Listing l, string runId)
        {
            SortedDictionary<string, string> sorted = new SortedDictionary<string, string>(StringComparer.Ordinal);
            foreach (FolderState f in l.Folders.Values)
            {
                Match m = RestoreFolderPattern.Match(f.Name);
                if (m.Success && m.Groups[1].Value == runId) { sorted[f.Name] = f.CanonText(); }
            }
            foreach (RecordState r in l.Records.Values) { if (r.RunId == runId) { sorted[r.Name] = r.CanonText(); } }
            return new List<string>(sorted.Values);
        }

        // Does the run id appear in either watched set (a folder, a summary, a start or child record, a Restore folder or a Restore record of that run)?
        public static bool InWatchedSets(Listing l, string runId)
        {
            return l.Runs.ContainsKey(runId) || RestoreStatesOf(l, runId).Count > 0;
        }

        public static RunState CurrentRun(Listing l, string runId)
        {
            RunState s;
            return l.Runs.TryGetValue(runId, out s) ? s : AbsentRun(runId);
        }

        // A summary that a launcher or the CLI wrote, parsed by exactly one of the three summary parsers for a known exit: quiet when it is final or refused, did not fail, left no
        // restore pending or failed, and raises no alarm. Anything that cannot be read, or changed since the state was taken, is not quiet.
        public static bool QuietRun(string dataRoot, RunState st)
        {
            try
            {
                if (!st.Folder || st.Summary == "absent") { return false; }
                byte[] bytes = AutopilotRun.ReadPlain(SummaryPathOf(dataRoot, st.RunId), SummaryLimit);
                if (Sha(bytes) != st.Summary) { return false; }
                int parsed = 0, exitUsed = -1;
                Dictionary<string, object> d = null;
                for (int kind = 0; kind < 3; kind++)
                {
                    IEnumerable<int> exits = kind == 0 ? (IEnumerable<int>)AutopilotRun.OBSERVED_EXITS : AutopilotRun.TERMINAL_EXITS.Values;
                    foreach (int exit in exits)
                    {
                        Dictionary<string, object> x = kind == 0 ? AutopilotRun.ParseObservedSummary(bytes, exit) : kind == 1 ? AutopilotRun.ParseSummary(bytes, exit) : AutopilotRun.ParseLegacySummary(bytes, exit);
                        if (x != null) { parsed++; d = x; exitUsed = exit; break; }
                    }
                }
                if (parsed != 1) { return false; }
                string phase = Json.Str(d, "phase"), terminal = Json.Str(d, "terminal"), runtime = Json.Str(d, "runtime");
                return (phase == "FINAL" || phase == "REFUSED") && terminal != "FAIL" && terminal != "HARD_STOP" && terminal != "ROLLBACK_FAILED" &&
                    runtime != "RESTORE_PENDING" && runtime != "RESTORE_FAILED" && !AutopilotRun.Alarm(d, exitUsed);
            }
            catch (Exception) { return false; }
        }

        // The clean-start summary of the route: schema v4, final, TRIAL_CODE_SIGNALS_ONLY with runtime and reason CODE_SIGNALS_ONLY, formal saves PASS, exit 3 and no alarm.
        public static bool IsCleanSummary(byte[] bytes, out Dictionary<string, object> d)
        {
            d = null;
            try
            {
                d = AutopilotRun.ParseObservedSummary(bytes, 3);
                if (d == null) { return false; }
                Dictionary<string, object> formal = AutopilotRun.Object(d, "formal_saves");
                return Json.Str(d, "schema") == AutopilotRun.SUMMARY_V4 && Json.Str(d, "phase") == "FINAL" && Json.Str(d, "terminal") == "TRIAL_CODE_SIGNALS_ONLY" &&
                    Json.Str(d, "runtime") == "CODE_SIGNALS_ONLY" && Json.Str(d, "runtime_reason") == "CODE_SIGNALS_ONLY" && formal != null && Json.Str(formal, "status") == "PASS" &&
                    !AutopilotRun.Alarm(d, 3);
            }
            catch (Exception) { return false; }
        }

        // A Restore folder is quiet when its record exists, is unchanged since the state was taken, parses as a JSON object and holds result and code RECOVERED.
        public static bool QuietFolder(string recoveryRoot, FolderState f)
        {
            try
            {
                if (f.Record == "absent") { return false; }
                byte[] bytes = AutopilotRun.ReadPlain(Path.Combine(recoveryRoot, f.Name, "recovery-record.json"), FolderRecordLimit);
                if (Sha(bytes) != f.Record) { return false; }
                Dictionary<string, object> d = Json.ParseStrictObject(bytes, FolderRecordLimit, 32, 1000000);
                return Text(d, "result") == "RECOVERED" && Text(d, "code") == "RECOVERED";
            }
            catch (Exception) { return false; }
        }

        // A Restore record is quiet when its result exists, is unchanged, parses strictly and holds result and code RECOVERED. NOT_STARTED, no result and any other result are not quiet.
        public static bool QuietRecord(string dataRoot, RecordState r)
        {
            try
            {
                if (r.Result == "absent") { return false; }
                byte[] bytes = AutopilotRun.ReadPlain(RestoreResultPath(dataRoot, r.Name), RecordLimit);
                if (Sha(bytes) != r.Result) { return false; }
                Dictionary<string, object> d = Json.ParseStrictObject(bytes, RecordLimit, 8, 256);
                return Text(d, "schema") == RestoreResultSchema && Text(d, "result") == "RECOVERED" && Text(d, "code") == "RECOVERED";
            }
            catch (Exception) { return false; }
        }

        // ------------------------------------------------------------------ resolved records (resolve_run) and what they accept

        public const int ResolvedLimit = 1024 * 1024;

        public sealed class ResolvedRecord
        {
            public string RunId, D, PressesSha;
            public RunState Run;
            public List<string> Restores;   // canonical states sorted by name
        }

        // d = sha256 of the canonical JSON of the bound state: the run state, the sorted list of its Restore states and the presses_sha256 the owner's word bound.
        public static string BoundDigest(RunState run, IList<string> restores, string pressesSha)
        {
            List<object> raw = new List<object>();
            foreach (string s in restores) { raw.Add(new Raw(s)); }
            return Sha(Canon(Obj("run", new Raw(run.CanonText()), "restores", raw, "presses_sha256", pressesSha)));
        }

        public static string ResolvedPath(string dataRoot, string runId, string d) { return Path.Combine(ResolvedFolder(dataRoot), runId + "." + d + ".json"); }

        // Every well-formed resolved record whose name, bound state and digest agree. An unreadable or inconsistent record is ignored: it accepts nothing.
        public static List<ResolvedRecord> ReadResolved(string dataRoot)
        {
            List<ResolvedRecord> list = new List<ResolvedRecord>();
            try
            {
                string folder = ResolvedFolder(dataRoot);
                AutopilotRun.PlainFolders(folder, true);
                if (!Directory.Exists(folder)) { return list; }
                foreach (string path in Directory.EnumerateFileSystemEntries(folder))
                {
                    try
                    {
                        string leaf = Path.GetFileName(path);
                        Match m = Regex.Match(leaf, @"\A(run-[0-9]{8}T[0-9]{9}Z-[0-9a-f]{8})\.([0-9a-f]{64})\.json\z", RegexOptions.CultureInvariant);
                        byte[] bytes;
                        Dictionary<string, object> d = m.Success ? ReadObject(path, ResolvedLimit, out bytes) : null;
                        if (d == null || !Exact(d, "schema", "run_id", "bound", "d", "presses_sha256", "word_sha256", "request_id", "utc") || Text(d, "schema") != ResolvedSchema ||
                            Text(d, "run_id") != m.Groups[1].Value || Text(d, "d") != m.Groups[2].Value) { continue; }
                        Dictionary<string, object> bound = d["bound"] as Dictionary<string, object>;
                        string presses = Text(d, "presses_sha256");
                        List<object> restores = bound == null ? null : bound.ContainsKey("restores") ? bound["restores"] as List<object> : null;
                        RunState run = bound == null || !Exact(bound, "run", "restores") ? null : ParseRun(bound["run"] as Dictionary<string, object>);
                        if (run == null || restores == null || presses == null || !Hex64.IsMatch(presses) || run.RunId != m.Groups[1].Value) { continue; }
                        SortedDictionary<string, string> sorted = new SortedDictionary<string, string>(StringComparer.Ordinal);
                        bool ok = true;
                        foreach (object item in restores)
                        {
                            string name, rid;
                            string canon = ParseRestore(item as Dictionary<string, object>, out name, out rid);
                            if (canon == null || rid != run.RunId || sorted.ContainsKey(name)) { ok = false; break; }
                            sorted[name] = canon;
                        }
                        if (!ok) { continue; }
                        List<string> states = new List<string>(sorted.Values);
                        if (BoundDigest(run, states, presses) != m.Groups[2].Value) { continue; }
                        list.Add(new ResolvedRecord { RunId = run.RunId, D = m.Groups[2].Value, PressesSha = presses, Run = run, Restores = states });
                    }
                    catch (Exception) { }
                }
            }
            catch (Exception) { }
            return list;
        }

        public sealed class Accepted
        {
            public readonly HashSet<string> Runs = new HashSet<string>(StringComparer.Ordinal);
            public readonly HashSet<string> Restores = new HashSet<string>(StringComparer.Ordinal);
        }

        // A record counts only while the run state and the exact list of its Restore states still equal what it recorded; then it accepts that run and those Restores.
        public static Accepted AcceptedBy(Listing l, IList<ResolvedRecord> records)
        {
            Accepted a = new Accepted();
            foreach (ResolvedRecord r in records)
            {
                if (l.Unknown.Contains("run:" + r.RunId)) { continue; }
                RunState cur = CurrentRun(l, r.RunId);
                if (cur.CanonText() != r.Run.CanonText()) { continue; }
                List<string> now = RestoreStatesOf(l, r.RunId);
                if (now.Count != r.Restores.Count) { continue; }
                bool same = true;
                for (int i = 0; i < now.Count; i++) { if (now[i] != r.Restores[i]) { same = false; break; } }
                if (!same) { continue; }
                a.Runs.Add(r.RunId);
                foreach (FolderState f in l.Folders.Values) { Match m = RestoreFolderPattern.Match(f.Name); if (m.Success && m.Groups[1].Value == r.RunId) { a.Restores.Add(f.Name); } }
                foreach (RecordState rec in l.Records.Values) { if (rec.RunId == r.RunId) { a.Restores.Add(rec.Name); } }
            }
            return a;
        }

        // ------------------------------------------------------------------ the base of an observed run, the anchor and the press list

        // What a click start takes in: every quiet run and Restore, plus every item that a counting resolved record accepts, each with its current state, and the presses as listed
        // once. Never throws: any error, an unknown or unreadable entry, or more than MaxItems items in a set gives null (no anchor will be written).
        public static AutopilotRun.RouteBase TryBase(string dataRoot, string recoveryRoot, int maxItems = MaxItems)
        {
            try
            {
                Listing l = List(dataRoot, recoveryRoot, maxItems);
                if (l.Problem != null || l.TooMany || l.Unknown.Count != 0) { return null; }
                string[] names; string problem;
                if (!TryListPresses(dataRoot, out names, out problem)) { return null; }
                Accepted accepted = AcceptedBy(l, ReadResolved(dataRoot));
                AutopilotRun.RouteBase b = new AutopilotRun.RouteBase();
                foreach (RunState r in l.Runs.Values) { if (accepted.Runs.Contains(r.RunId) || QuietRun(dataRoot, r)) { b.Runs[r.RunId] = r.CanonText(); } }
                foreach (FolderState f in l.Folders.Values) { if (accepted.Restores.Contains(f.Name) || QuietFolder(recoveryRoot, f)) { b.Restores[f.Name] = f.CanonText(); } }
                foreach (RecordState r in l.Records.Values) { if (accepted.Restores.Contains(r.Name) || QuietRecord(dataRoot, r)) { b.Restores[r.Name] = r.CanonText(); } }
                if (b.Runs.Count > maxItems || b.Restores.Count > maxItems) { return null; }
                b.PressNames = names;
                b.PressesSha256 = PressesSha256(names);
                return b;
            }
            catch (Exception) { return null; }
        }

        public static string AnchorPath(string dataRoot, string runId) { return Path.Combine(AnchorsFolder(dataRoot), runId + ".json"); }
        public static string PressListPath(string dataRoot, string runId) { return Path.Combine(AnchorsFolder(dataRoot), runId + ".presses.txt"); }

        // AfterAutopilot's anchor: written only for an observed run with a base that ended with exit 3, a clean summary and no alarm. The press list goes first, then the anchor;
        // both are created with CreateNew, flushed and read back. Otherwise it logs ap.anchor.none with the reason and writes nothing; a failed write logs ap.anchor.failed.
        // Returns true when both files were written. Never throws.
        public static bool TryWriteAnchor(string dataRoot, AutopilotRun.Session s, int exit, Action<string> log)
        {
            string none = null;
            try
            {
                if (s == null || !s.ObservedLaunch) { return false; }   // only an observed run is an anchor candidate; the others say nothing
                if (s.Orphan) { none = "ORPHAN"; }
                else if (s.AnchorBase == null) { none = "NO_BASE"; }
                else if (exit != 3) { none = "EXIT"; }
                else if (s.StartedBy != AutopilotRun.ClickStart && s.StartedBy != AutopilotRun.RouteStart) { none = "KIND"; }
                if (none != null) { NoAnchor(log, none); return false; }
                byte[] summary;
                Dictionary<string, object> d;
                try { summary = AutopilotRun.ReadPlain(s.SummaryPath, 4096); } catch (Exception) { NoAnchor(log, "SUMMARY"); return false; }
                if (!IsCleanSummary(summary, out d)) { NoAnchor(log, "SUMMARY"); return false; }
                AutopilotRun.RouteBase b = s.AnchorBase;
                if (b.Runs.ContainsKey(s.RunId)) { NoAnchor(log, "BASE_HAS_RUN"); return false; }
                if (b.Runs.Count + 1 > MaxItems || b.Restores.Count > MaxItems || b.PressNames == null || b.PressesSha256 == null) { NoAnchor(log, "OVER_LIMIT"); return false; }
                byte[] list = Utf8(string.Join("\n", b.PressNames));
                if (list.Length > PressListLimit) { NoAnchor(log, "OVER_LIMIT"); return false; }
                if (Sha(list) != b.PressesSha256) { NoAnchor(log, "PRESSES"); return false; }
                RunState own = new RunState { RunId = s.RunId, Folder = true, Summary = Sha(summary), Start = HashOrAbsentOf(StartPath(dataRoot, s.RunId), RecordLimit),
                    Child = HashOrAbsentOf(RunChildPath(dataRoot, s.RunId), RecordLimit) };
                SortedDictionary<string, string> entries = new SortedDictionary<string, string>(b.Runs, StringComparer.Ordinal);
                entries[s.RunId] = own.CanonText();
                List<object> entryList = new List<object>(), recoveryList = new List<object>();
                foreach (string text in entries.Values) { entryList.Add(new Raw(text)); }
                foreach (string text in b.Restores.Values) { recoveryList.Add(new Raw(text)); }
                Dictionary<string, object> anchor = Obj("schema", AnchorSchema, "run_id", s.RunId, "summary_sha256", own.Summary, "started_by", s.StartedBy,
                    "presses_sha256", b.PressesSha256, "entries", entryList, "recovery", recoveryList);
                byte[] anchorBytes = Doc(anchor);
                if (anchorBytes.Length > AnchorLimit) { NoAnchor(log, "OVER_LIMIT"); return false; }
                CreateOnly(PressListPath(dataRoot, s.RunId), list, true);
                CreateOnly(AnchorPath(dataRoot, s.RunId), anchorBytes, true);
                return true;
            }
            catch (Exception ex)
            {
                try { if (log != null) { log(Lang.T("ap.anchor.failed") + ": " + ex.Message); } } catch (Exception) { }
                return false;
            }
        }

        static void NoAnchor(Action<string> log, string reason)
        {
            try { if (log != null) { log(Lang.F("ap.anchor.none", reason)); } } catch (Exception) { }
        }

        public sealed class AnchorDoc
        {
            public string RunId, SummarySha, StartedBy, PressesSha;
            public readonly SortedDictionary<string, string> Runs = new SortedDictionary<string, string>(StringComparer.Ordinal);       // run id -> canonical run state
            public readonly SortedDictionary<string, string> Restores = new SortedDictionary<string, string>(StringComparer.Ordinal);   // name -> canonical Restore state
        }

        // The anchor of a run; null when it is absent, not a plain file, over 8 MiB or not strictly the closed v4 shape.
        public static AnchorDoc ReadAnchor(string dataRoot, string runId)
        {
            try
            {
                byte[] bytes;
                Dictionary<string, object> d = ReadObject(AnchorPath(dataRoot, runId), AnchorLimit, out bytes);
                if (d == null || !Exact(d, "schema", "run_id", "summary_sha256", "started_by", "presses_sha256", "entries", "recovery") || Text(d, "schema") != AnchorSchema) { return null; }
                AnchorDoc a = new AnchorDoc { RunId = Text(d, "run_id"), SummarySha = Text(d, "summary_sha256"), StartedBy = Text(d, "started_by"), PressesSha = Text(d, "presses_sha256") };
                List<object> entries = d["entries"] as List<object>, recovery = d["recovery"] as List<object>;
                if (a.RunId == null || !RunIdPattern.IsMatch(a.RunId) || a.SummarySha == null || !Hex64.IsMatch(a.SummarySha) || a.PressesSha == null || !Hex64.IsMatch(a.PressesSha) ||
                    (a.StartedBy != AutopilotRun.ClickStart && a.StartedBy != AutopilotRun.RouteStart) || entries == null || recovery == null ||
                    entries.Count > MaxItems || recovery.Count > MaxItems) { return null; }
                foreach (object item in entries)
                {
                    RunState r = ParseRun(item as Dictionary<string, object>);
                    if (r == null || a.Runs.ContainsKey(r.RunId)) { return null; }
                    a.Runs[r.RunId] = r.CanonText();
                }
                foreach (object item in recovery)
                {
                    string name, rid;
                    string canon = ParseRestore(item as Dictionary<string, object>, out name, out rid);
                    if (canon == null || a.Restores.ContainsKey(name)) { return null; }
                    a.Restores[name] = canon;
                }
                return a;
            }
            catch (Exception) { return null; }
        }

        // ------------------------------------------------------------------ route check (step 9): the anchor, the difference and the presses

        public sealed class RouteVerdict
        {
            public string Code;                          // null: the route may start; else the refusal code (without the REFUSED: prefix)
            public string Detail;                        // the first offending run id or Restore name, for the result
            public string SummarySha;                    // the sha256 of the matched run's summary bytes (the audit records it)
            public AutopilotRun.RouteBase Base;          // the base of the route session when Code is null
        }

        // The anchor of the matched run must exist and agree with the matched run and its summary bytes (NO_ANCHOR); every run and every Restore of the watched sets must equal the
        // anchor's item of the same name or be accepted by a counting resolved record (UNRESOLVED_RUN, UNRESOLVED_RESTORE; an unknown or unreadable entry is never accepted); and the
        // current presses_sha256 must equal the anchor's or one that a clear_stop or resume action of the same request bound (STOP_CHANGED; STOP_STATE when the presses cannot be listed).
        public static RouteVerdict CheckDifference(string dataRoot, string recoveryRoot, string matchedRunId, byte[] summaryBytes, IList<string> boundPresses, int maxItems = MaxItems)
        {
            RouteVerdict v = new RouteVerdict();
            AnchorDoc anchor = RunIdPattern.IsMatch(matchedRunId ?? "") ? ReadAnchor(dataRoot, matchedRunId) : null;
            if (anchor == null || anchor.RunId != matchedRunId || summaryBytes == null || anchor.SummarySha != Sha(summaryBytes)) { v.Code = "REFUSED:NO_ANCHOR"; return v; }
            Listing l = List(dataRoot, recoveryRoot, maxItems);
            if (l.Problem != null || l.TooMany) { v.Code = "REFUSED:ROUTE_STATE"; return v; }
            Accepted accepted = AcceptedBy(l, ReadResolved(dataRoot));
            foreach (string unknown in l.Unknown)
            {
                if (unknown.StartsWith("recovery:", StringComparison.Ordinal) || unknown.StartsWith("restore:", StringComparison.Ordinal) || unknown.StartsWith("restores:", StringComparison.Ordinal)) { continue; }
                v.Code = "REFUSED:UNRESOLVED_RUN"; v.Detail = unknown; return v;
            }
            foreach (RunState r in l.Runs.Values)
            {
                string recorded;
                if (accepted.Runs.Contains(r.RunId)) { continue; }
                if (anchor.Runs.TryGetValue(r.RunId, out recorded) && recorded == r.CanonText()) { continue; }
                v.Code = "REFUSED:UNRESOLVED_RUN"; v.Detail = r.RunId; return v;
            }
            foreach (string unknown in l.Unknown)
            {
                v.Code = "REFUSED:UNRESOLVED_RESTORE"; v.Detail = unknown; return v;
            }
            foreach (FolderState f in l.Folders.Values)
            {
                string recorded;
                if (accepted.Restores.Contains(f.Name)) { continue; }
                if (anchor.Restores.TryGetValue(f.Name, out recorded) && recorded == f.CanonText()) { continue; }
                v.Code = "REFUSED:UNRESOLVED_RESTORE"; v.Detail = f.Name; return v;
            }
            foreach (RecordState r in l.Records.Values)
            {
                string recorded;
                if (accepted.Restores.Contains(r.Name)) { continue; }
                if (anchor.Restores.TryGetValue(r.Name, out recorded) && recorded == r.CanonText()) { continue; }
                v.Code = "REFUSED:UNRESOLVED_RESTORE"; v.Detail = r.Name; return v;
            }
            string[] names; string problem;
            if (!TryListPresses(dataRoot, out names, out problem)) { v.Code = "REFUSED:STOP_STATE"; return v; }
            string now = PressesSha256(names);
            bool bound = now == anchor.PressesSha;
            if (!bound && boundPresses != null) { foreach (string p in boundPresses) { if (p == now) { bound = true; } } }
            if (!bound) { v.Code = "REFUSED:STOP_CHANGED"; return v; }
            AutopilotRun.RouteBase b = new AutopilotRun.RouteBase();
            foreach (KeyValuePair<string, string> kv in anchor.Runs) { b.Runs[kv.Key] = kv.Value; }
            foreach (KeyValuePair<string, string> kv in anchor.Restores) { b.Restores[kv.Key] = kv.Value; }
            foreach (RunState r in l.Runs.Values) { if (accepted.Runs.Contains(r.RunId)) { b.Runs[r.RunId] = r.CanonText(); } }
            foreach (FolderState f in l.Folders.Values) { if (accepted.Restores.Contains(f.Name)) { b.Restores[f.Name] = f.CanonText(); } }
            foreach (RecordState r in l.Records.Values) { if (accepted.Restores.Contains(r.Name)) { b.Restores[r.Name] = r.CanonText(); } }
            b.PressNames = names;
            b.PressesSha256 = now;
            v.Base = b;
            return v;
        }

        // ------------------------------------------------------------------ the owner's word and the request

        public sealed class Word
        {
            public string Text, MessageUtc, Canonical, Sha256;
            public DateTime Utc;
        }

        // The text with CRLF changed to LF and trailing whitespace trimmed on each line and at the end, a newline, then message_utc.
        public static string CanonicalWord(string text, string messageUtc)
        {
            string[] lines = text.Replace("\r\n", "\n").Split('\n');
            for (int i = 0; i < lines.Length; i++) { lines[i] = lines[i].TrimEnd(); }
            return string.Join("\n", lines).TrimEnd() + "\n" + messageUtc;
        }

        // {"text", "message_utc"}: one to 4000 characters without control characters (a newline, also as CRLF, excepted) and a message_utc of exactly yyyy-MM-ddTHH:mm:ss.fffZ.
        public static Word ParseWord(object token)
        {
            Dictionary<string, object> d = token as Dictionary<string, object>;
            if (!Exact(d, "text", "message_utc")) { return null; }
            string text = Text(d, "text"), stamp = Text(d, "message_utc");
            DateTime utc;
            if (text == null || stamp == null || text.Length < 1 || text.Length > 4000 || !TryMessageUtc(stamp, out utc)) { return null; }
            for (int i = 0; i < text.Length; i++)
            {
                char c = text[i];
                if (c == '\n') { continue; }
                if (c == '\r' && i + 1 < text.Length && text[i + 1] == '\n') { continue; }
                if (char.IsControl(c)) { return null; }
            }
            string canonical = CanonicalWord(text, stamp);
            if (canonical.Length <= stamp.Length + 1) { return null; }   // nothing but white space
            return new Word { Text = text, MessageUtc = stamp, Utc = utc, Canonical = canonical, Sha256 = Sha(canonical) };
        }

        public static readonly string[] ActionOrder = { "resolve_run", "clear_stop", "resume", "grant_consent", "start_observed" };

        public sealed class ActionSpec
        {
            public string Name;
            public Word Word;                                  // every action but start_observed
            public RunState Run;                               // resolve_run
            public List<string> RestoreStates;                 // resolve_run: the exact list of the run's Restore states, canonical, sorted by name
            public string PressesSha;                          // resolve_run, clear_stop, resume, grant_consent
            public long StopTicks; public string StopFileId;   // clear_stop
            public List<string> Names;                         // grant_consent
            public bool ConsentAbsent; public string ConsentSha; public long ConsentTicks;   // grant_consent
            public string Downloads;                           // start_observed
        }

        public sealed class Request
        {
            public string RequestId, Sha256;
            public bool ExitWhenDone;
            public readonly List<ActionSpec> Actions = new List<ActionSpec>();
        }

        // The request_id of a request file, when its JSON parses and the id is well formed; null otherwise (the early result needs a valid id and nothing else).
        public static string PeekRequestId(byte[] bytes)
        {
            try
            {
                Dictionary<string, object> d = Json.ParseStrictObject(bytes, RequestLimit, 16, 4096);
                string id = Text(d, "request_id");
                return id != null && RequestIdPattern.IsMatch(id) ? id : null;
            }
            catch (Exception) { return null; }
        }

        // The closed request document; null (refused as REQUEST) for anything else: an unknown key at any level, a malformed value, actions out of order or repeated, clear_stop together
        // with resume, a word of an illegal form, or the same canonical word twice.
        public static Request ParseRequest(byte[] bytes)
        {
            try
            {
                Dictionary<string, object> d = Json.ParseStrictObject(bytes, RequestLimit, 16, 4096);
                if (!Exact(d, "schema", "request_id", "actions", "exit_when_done") || Text(d, "schema") != RequestSchema || !(d["exit_when_done"] is bool)) { return null; }
                string id = Text(d, "request_id");
                List<object> actions = d["actions"] as List<object>;
                if (id == null || !RequestIdPattern.IsMatch(id) || actions == null || actions.Count < 1 || actions.Count > ActionOrder.Length) { return null; }
                Request r = new Request { RequestId = id, Sha256 = Sha(bytes), ExitWhenDone = (bool)d["exit_when_done"] };
                int last = -1;
                HashSet<string> words = new HashSet<string>(StringComparer.Ordinal);
                bool clear = false, resume = false;
                foreach (object item in actions)
                {
                    Dictionary<string, object> a = item as Dictionary<string, object>;
                    string name = Text(a, "action");
                    int index = name == null ? -1 : Array.IndexOf(ActionOrder, name);
                    if (index <= last) { return null; }
                    last = index;
                    ActionSpec spec = new ActionSpec { Name = name };
                    if (name == "start_observed")
                    {
                        if (!Exact(a, "action", "downloads")) { return null; }
                        spec.Downloads = Text(a, "downloads");
                        if (string.IsNullOrEmpty(spec.Downloads) || spec.Downloads.IndexOf('\0') >= 0) { return null; }
                    }
                    else
                    {
                        spec.Word = ParseWord(a.ContainsKey("owner_word") ? a["owner_word"] : null);
                        if (spec.Word == null || !words.Add(spec.Word.Sha256)) { return null; }
                        if (IsDecision11Word(spec.Word) && name != "clear_stop") { return null; }   // the standing decision-11 evidence belongs to clear_stop alone
                        if (name == "resolve_run")
                        {
                            if (!Exact(a, "action", "owner_word", "run", "restores", "presses_sha256")) { return null; }
                            spec.Run = ParseRun(a["run"] as Dictionary<string, object>);
                            List<object> restores = a["restores"] as List<object>;
                            if (spec.Run == null || restores == null || restores.Count > MaxItems) { return null; }
                            SortedDictionary<string, string> sorted = new SortedDictionary<string, string>(StringComparer.Ordinal);
                            foreach (object s in restores)
                            {
                                string n, rid;
                                string canon = ParseRestore(s as Dictionary<string, object>, out n, out rid);
                                if (canon == null || rid != spec.Run.RunId || sorted.ContainsKey(n)) { return null; }
                                sorted[n] = canon;
                            }
                            spec.RestoreStates = new List<string>(sorted.Values);
                        }
                        else if (name == "clear_stop")
                        {
                            if (!Exact(a, "action", "owner_word", "stop_entry", "presses_sha256")) { return null; }
                            Dictionary<string, object> entry = a["stop_entry"] as Dictionary<string, object>;
                            if (!Exact(entry, "creation_utc_ticks", "file_id") || !Whole(entry["creation_utc_ticks"], out spec.StopTicks) || spec.StopTicks < 0) { return null; }
                            spec.StopFileId = Text(entry, "file_id");
                            if (spec.StopFileId == null || !FileIdPattern.IsMatch(spec.StopFileId)) { return null; }
                            clear = true;
                        }
                        else if (name == "resume")
                        {
                            if (!Exact(a, "action", "owner_word", "presses_sha256")) { return null; }
                            resume = true;
                        }
                        else if (name == "grant_consent")
                        {
                            if (!Exact(a, "action", "names", "owner_word", "consent", "presses_sha256")) { return null; }
                            List<object> names = a["names"] as List<object>;
                            if (names == null || names.Count < 1 || names.Count > AutonomyConsent.Names.Length) { return null; }
                            spec.Names = new List<string>();
                            foreach (object n in names)
                            {
                                string s = n as string;
                                if (s == null || Array.IndexOf(AutonomyConsent.Names, s) < 0 || spec.Names.Contains(s)) { return null; }
                                spec.Names.Add(s);
                            }
                            if (a["consent"] is string) { if ((string)a["consent"] != "absent") { return null; } spec.ConsentAbsent = true; }
                            else
                            {
                                Dictionary<string, object> consent = a["consent"] as Dictionary<string, object>;
                                if (!Exact(consent, "sha256", "last_write_utc_ticks") || !Whole(consent["last_write_utc_ticks"], out spec.ConsentTicks) || spec.ConsentTicks < 0) { return null; }
                                spec.ConsentSha = Text(consent, "sha256");
                                if (spec.ConsentSha == null || !Hex64.IsMatch(spec.ConsentSha)) { return null; }
                            }
                        }
                        else { return null; }
                        spec.PressesSha = Text(a, "presses_sha256");
                        if (spec.PressesSha == null || !Hex64.IsMatch(spec.PressesSha)) { return null; }
                    }
                    r.Actions.Add(spec);
                }
                if (clear && resume) { return null; }
                return r;
            }
            catch (Exception) { return null; }
        }

        // ------------------------------------------------------------------ the request file, the environment and the job (the checks before the mutex)

        // The request file of `--delegate`: an absolute path directly in <data>\delegation\requests\, the file and every folder from the drive root plain, at most 16 KiB. Returns null
        // and the bytes (read once; the caller hashes and parses that one buffer), or the refusal code REQUEST.
        public static string ReadRequestFile(string dataRoot, string path, out byte[] bytes)
        {
            bytes = null;
            try
            {
                if (string.IsNullOrEmpty(path) || !Path.IsPathRooted(path) || path.IndexOf('\0') >= 0) { return "REQUEST"; }
                string full = Path.GetFullPath(path), folder = Path.GetDirectoryName(full);
                if (folder == null || Settings.Relation(folder, RequestsFolder(dataRoot)) != 1) { return "REQUEST"; }
                AutopilotRun.PlainFolders(folder, false);
                bytes = AutopilotRun.ReadPlain(full, RequestLimit);
                return null;
            }
            catch (Exception) { bytes = null; return "REQUEST"; }
        }

        // The names (never the values) in which two environments differ, ignoring the names that start with "=" (the per-drive working-directory entries); names compare without case.
        public static List<string> EnvironmentDifferences(IDictionary<string, string> actual, IDictionary<string, string> expected)
        {
            SortedDictionary<string, string> a = new SortedDictionary<string, string>(StringComparer.OrdinalIgnoreCase), e = new SortedDictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (KeyValuePair<string, string> kv in actual) { if (!kv.Key.StartsWith("=", StringComparison.Ordinal)) { a[kv.Key] = kv.Value; } }
            foreach (KeyValuePair<string, string> kv in expected) { if (!kv.Key.StartsWith("=", StringComparison.Ordinal)) { e[kv.Key] = kv.Value; } }
            List<string> different = new List<string>();
            foreach (KeyValuePair<string, string> kv in a)
            {
                string other;
                if (!e.TryGetValue(kv.Key, out other) || !string.Equals(other, kv.Value, StringComparison.Ordinal)) { different.Add(kv.Key); }
            }
            foreach (string name in e.Keys) { if (!a.ContainsKey(name)) { different.Add(name); } }
            different.Sort(StringComparer.OrdinalIgnoreCase);
            return different;
        }

        // The sha256 over the sorted names and values of an environment (the audit records it; values are never written).
        public static string EnvironmentSha256(IDictionary<string, string> env)
        {
            SortedDictionary<string, string> sorted = new SortedDictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (KeyValuePair<string, string> kv in env) { if (!kv.Key.StartsWith("=", StringComparison.Ordinal)) { sorted[kv.Key.ToUpperInvariant()] = kv.Value; } }
            StringBuilder b = new StringBuilder();
            foreach (KeyValuePair<string, string> kv in sorted) { b.Append(kv.Key).Append('=').Append(kv.Value).Append('\0'); }
            return Sha(b.ToString());
        }

        [DllImport("advapi32.dll", SetLastError = true)]
        static extern bool OpenProcessToken(IntPtr process, uint access, out IntPtr token);
        [DllImport("userenv.dll", SetLastError = true)]
        static extern bool CreateEnvironmentBlock(out IntPtr environment, IntPtr token, bool inherit);
        [DllImport("userenv.dll", SetLastError = true)]
        static extern bool DestroyEnvironmentBlock(IntPtr environment);
        [DllImport("kernel32.dll")]
        static extern IntPtr GetCurrentProcess();
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool CloseHandle(IntPtr handle);
        [DllImport("kernel32.dll", SetLastError = true)]
        static extern bool IsProcessInJob(IntPtr process, IntPtr job, out bool result);
        [DllImport("kernel32.dll")]
        static extern uint GetCurrentThreadId();

        // The environment that CreateEnvironmentBlock(own token, false) builds, as a name-to-value map; null when it cannot be built.
        public static Dictionary<string, string> ExpectedEnvironment()
        {
            IntPtr token = IntPtr.Zero, block = IntPtr.Zero;
            try
            {
                if (!OpenProcessToken(GetCurrentProcess(), 0x2 | 0x8, out token)) { return null; }   // TOKEN_DUPLICATE | TOKEN_QUERY
                if (!CreateEnvironmentBlock(out block, token, false)) { return null; }
                Dictionary<string, string> env = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                int offset = 0;
                while (true)
                {
                    string entry = Marshal.PtrToStringUni(new IntPtr(block.ToInt64() + offset * 2L));
                    if (string.IsNullOrEmpty(entry)) { break; }
                    offset += entry.Length + 1;
                    int eq = entry.IndexOf('=', 1);
                    if (eq > 0) { env[entry.Substring(0, eq)] = entry.Substring(eq + 1); }
                    if (offset > 32768 * 8) { return null; }
                }
                return env;
            }
            catch (Exception) { return null; }
            finally
            {
                if (block != IntPtr.Zero) { DestroyEnvironmentBlock(block); }
                if (token != IntPtr.Zero) { CloseHandle(token); }
            }
        }

        public static Dictionary<string, string> CurrentEnvironment()
        {
            Dictionary<string, string> env = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (System.Collections.DictionaryEntry kv in Environment.GetEnvironmentVariables()) { env[(string)kv.Key] = (string)kv.Value; }
            return env;
        }

        // True only when the query succeeds and this process is in no job. An API failure is a refusal.
        public static bool NotInJob()
        {
            try
            {
                bool inJob;
                return IsProcessInJob(GetCurrentProcess(), IntPtr.Zero, out inJob) && !inJob;
            }
            catch (Exception) { return false; }
        }

        public static uint CurrentThreadId() { return GetCurrentThreadId(); }

        // ------------------------------------------------------------------ claim, used words, audit and results

        static readonly Regex AuditNamePattern = new Regex(@"\A[0-9]{8}T[0-9]{9}Z-([A-Za-z0-9-]{8,64})-([0-9]+)-(?:intent|outcome)\.json\z", RegexOptions.CultureInvariant);

        // The claim of a request: delegation\claims\<request_id>.json, create-only, and right after it the used-word records of its words. An existing claim, result or audit record for
        // that request_id is a replay (the claim's own audit records carry sequence 0 and do not count, so the intent can precede the claim). Returns null when claimed, REPLAY for a
        // replay, CLAIM_FAILED when the claim or its audit could not be written, WORD_USED when a word was used before or its record could not be created.
        public static string Claim(string dataRoot, Request r, int pid, Audit audit)
        {
            try
            {
                string claimPath = Path.Combine(ClaimsFolder(dataRoot), r.RequestId + ".json");
                if (AutopilotRun.Inspect(claimPath).Pending || AutopilotRun.Inspect(ResultPath(dataRoot, r.RequestId)).Pending) { return "REPLAY"; }
                string folder = AuditFolder(dataRoot);
                AutopilotRun.PlainFolders(folder, true);
                if (Directory.Exists(folder))
                {
                    foreach (string path in Directory.EnumerateFileSystemEntries(folder))
                    {
                        Match m = AuditNamePattern.Match(Path.GetFileName(path));
                        if (m.Success && m.Groups[1].Value == r.RequestId && m.Groups[2].Value != "0") { return "REPLAY"; }
                    }
                }
                List<string> wordShas = new List<string>();
                foreach (ActionSpec a in r.Actions) { if (a.Word != null) { wordShas.Add(a.Word.Sha256); } }
                Dictionary<string, object> checks = Obj("request_sha256", r.Sha256, "words", wordShas);
                if (audit != null && !audit.Write(0, "intent", "claim", checks, claimPath, "absent", null, null, null)) { return "CLAIM_FAILED"; }
                byte[] claim = Doc(Obj("schema", ClaimSchema, "request_id", r.RequestId, "request_sha256", r.Sha256, "pid", pid, "utc", UtcText(DateTime.UtcNow)));
                try { CreateOnly(claimPath, claim, true); }
                catch (IOException) { if (AutopilotRun.Inspect(claimPath).Pending) { return "REPLAY"; } throw; }
                string words = ClaimWords(dataRoot, r);
                if (audit != null) { audit.Write(0, "outcome", "claim", checks, claimPath, "absent", Sha(claim), null, words ?? "OK"); }
                return words;
            }
            catch (Exception) { return "CLAIM_FAILED"; }
        }

        public static string WordPath(string dataRoot, string sha) { return Path.Combine(WordsFolder(dataRoot), sha + ".json"); }

        // The used-word records of every word of the request, created right after the claim and before any check. If one already exists or cannot be created the whole request is
        // refused (WORD_USED) before any action. A word is consumed by any request that reaches this point, whatever its outcome.
        public static string ClaimWords(string dataRoot, Request r)
        {
            try
            {
                foreach (ActionSpec a in r.Actions)
                {
                    if (a.Word == null || IsDecision11Word(a.Word)) { continue; }   // a standing word is no one-shot word; it clears nothing (review S0-2 E1)
                    CreateOnly(WordPath(dataRoot, a.Word.Sha256), Doc(Obj("schema", WordSchema, "request_id", r.RequestId, "action", a.Name, "sha256", a.Word.Sha256, "utc", UtcText(DateTime.UtcNow))), true);
                }
                return null;
            }
            catch (Exception) { return "WORD_USED"; }
        }

        // One audit trail per request: an intent record before each route write and an outcome record after it, in delegation\audit\, created with CreateNew and flushed.
        public sealed class Audit
        {
            readonly string folder, requestId, requestSha;
            public string ExeSha256, SourceHead, PolicySha256, EnvironmentSha256;
            int seq;
            public Audit(string dataRoot, string requestId, string requestSha) { folder = AuditFolder(dataRoot); this.requestId = requestId; this.requestSha = requestSha; }

            // Reserves the next sequence number for an intent and its outcome.
            public int Next() { return ++seq; }

            // False when the record could not be written: an intent that cannot be written means no write.
            public bool Write(int number, string phase, string action, Dictionary<string, object> checks, string target, string shaBefore, string shaAfter, Word word, string outcome)
            {
                try
                {
                    Dictionary<string, object> doc = Obj("schema", AuditSchema, "request_id", requestId, "request_sha256", requestSha, "seq", number, "phase", phase, "action", action,
                        "utc", UtcText(DateTime.UtcNow), "exe_sha256", ExeSha256, "source_head", SourceHead, "policy_sha256", PolicySha256, "environment_sha256", EnvironmentSha256,
                        "checks", checks ?? new Dictionary<string, object>(), "target", target, "target_sha256_before", shaBefore, "target_sha256_after", shaAfter,
                        "word", word == null ? null : Obj("text", word.Text, "message_utc", word.MessageUtc), "outcome", outcome);
                    string name = DateTime.UtcNow.ToString("yyyyMMdd'T'HHmmssfff'Z'", CultureInfo.InvariantCulture) + "-" + requestId + "-" + number.ToString(CultureInfo.InvariantCulture) + "-" + phase + ".json";
                    CreateOnly(Path.Combine(folder, name), Doc(doc), true);
                    return true;
                }
                catch (Exception) { return false; }
            }
        }

        static string StampForName() { return DateTime.UtcNow.ToString("yyyyMMdd'T'HHmmssfff'Z'", CultureInfo.InvariantCulture); }

        // delegation\results\<request_id>.json, create-only. Every result carries the two process-wide flags at the write. Never replaces an existing result. False on any failure.
        public static bool TryWriteResult(string dataRoot, string requestId, string requestSha, string code, IList<string[]> actionCodes, bool dispatched,
            bool pressUnrecorded, bool stopUnwritten, Action<string> log)
        {
            try
            {
                List<object> actions = new List<object>();
                if (actionCodes != null) { foreach (string[] pair in actionCodes) { actions.Add(Obj("action", pair[0], "code", pair[1])); } }
                Dictionary<string, object> doc = Obj("schema", ResultSchema, "request_id", requestId, "request_sha256", requestSha, "code", code, "actions", actions,
                    "dispatched", dispatched, "press_unrecorded", pressUnrecorded, "stop_unwritten", stopUnwritten, "utc", UtcText(DateTime.UtcNow));
                CreateOnly(ResultPath(dataRoot, requestId), Doc(doc), true);
                return true;
            }
            catch (Exception ex) { Report(log, "ap.route.result.failed", ex); return false; }
        }

        // The result of an owner close: REFUSED:OWNER_STOP, or DISPATCHED_UNRECORDED with "dispatched": true when this process dispatched a run whose DISPATCHED result write failed.
        public static bool TryWriteCloseResult(string dataRoot, string requestId, string requestSha, bool dispatched, bool pressUnrecorded, bool stopUnwritten, Action<string> log)
        {
            return TryWriteResult(dataRoot, requestId, requestSha, dispatched ? "DISPATCHED_UNRECORDED" : "REFUSED:OWNER_STOP", null, dispatched, pressUnrecorded, stopUnwritten, log);
        }

        // An early, busy or replay refusal: delegation\results\<request_id>.<kind>-<utc>-<pid>.json, create-only. Nothing is written without a valid request_id.
        public static bool TryWriteSideResult(string dataRoot, string requestId, string kind, string code, IList<string> names = null)
        {
            try
            {
                if (requestId == null || !RequestIdPattern.IsMatch(requestId)) { return false; }
                int pid = System.Diagnostics.Process.GetCurrentProcess().Id;
                Dictionary<string, object> doc = Obj("schema", ResultSchema, "request_id", requestId, "code", code, "utc", UtcText(DateTime.UtcNow), "pid", pid);
                if (names != null) { doc["names"] = names; }   // the names of the differing environment variables, never their values
                CreateOnly(Path.Combine(ResultsFolder(dataRoot), requestId + "." + kind + "-" + StampForName() + "-" + pid.ToString(CultureInfo.InvariantCulture) + ".json"), Doc(doc), false);
                return true;
            }
            catch (Exception) { return false; }
        }

        // What Main hands to the window of a delegated start: the validated request (null in an ordinary start).
        public sealed class Startup
        {
            public string RequestPath;
            public Request Request;
        }

        // ------------------------------------------------------------------ the actions

        // What an action needs from the host: the roots, the request, the audit trail, the process query, the host's own late check (the cancel flag and the process-wide
        // failure flag) and the presses that earlier actions of the same request bound and passed.
        public sealed class Context
        {
            public string DataRoot, RecoveryRoot, ConsentPath, ActiveRunId;
            public Request Request;
            public Audit Audit;
            public Func<string> Late;                              // null, or REFUSED:OWNER_STOP from the host's cancel flag and stopUnrecorded
            public IProcessApi Process = ProcessApi;
            public readonly List<string> BoundPresses = new List<string>();

            // The late check: the host's flags, then the press-failure folder. It runs at the start of an action, after its last asynchronous wait and right before each intent write.
            public string LateCheck()
            {
                string code = Late == null ? null : Late();
                if (code != null) { return code; }
                return PressFailuresPresent(DataRoot) ? "REFUSED:STOP_STATE" : null;
            }

            // An intent that cannot be written means no write.
            public bool Intent(int number, string action, Dictionary<string, object> checks, string target, string before, Word word)
            {
                return Audit != null && Audit.Write(number, "intent", action, checks, target, before, null, word, null);
            }

            public void Outcome(int number, string action, Dictionary<string, object> checks, string target, string before, string after, Word word, string outcome)
            {
                if (Audit != null) { Audit.Write(number, "outcome", action, checks, target, before, after, word, outcome); }
            }
        }

        static bool Newer(Word w, DateTime act) { return w.Utc > act; }

        // ---- resolve_run

        static readonly TimeSpan LockSlack = TimeSpan.FromSeconds(2);

        // true when the child record says (or cannot rule out) that its process may still run: no child record, an unreadable one, a live pid with the recorded creation FILETIME or an
        // answer that is Failed. `started: false` and a pid that is gone or was reused are not live.
        static bool ChildLive(Context c, string path, string recordedHash)
        {
            if (recordedHash == "absent") { return true; }
            byte[] bytes;
            Dictionary<string, object> d = ReadObject(path, RecordLimit, out bytes);
            if (d == null || Sha(bytes) != recordedHash || Text(d, "schema") != ChildSchema) { return true; }
            if (Exact(d, "schema", "started")) { return !(d["started"] is bool) || (bool)d["started"]; }
            long pid, recorded;
            if (!Exact(d, "schema", "started", "pid", "creation_filetime") || !(d["started"] is bool) || !(bool)d["started"] || !Whole(d["pid"], out pid) || pid <= 0 || pid > int.MaxValue ||
                !Whole(d["creation_filetime"], out recorded)) { return true; }
            long filetime;
            Liveness lv = CreationFiletime(c.Process, (int)pid, out filetime);
            if (lv == Liveness.Failed) { return true; }
            return lv == Liveness.Live && filetime == recorded;
        }

        // The run claim .modops-autopilot.lock decides as well, because the direct child may be a shim whose descendants outlive it. No run folder: not live. A folder without the lock (and
        // without a summary, which is the only case that reaches here) may sit between the release and the summary: live. A live pid that started after the lock was created plus 2 s is a
        // reused pid.
        static bool LockLive(Context c, RunState run)
        {
            if (!run.Folder) { return false; }
            string path = LockPathOf(c.DataRoot, run.RunId);
            AutopilotRun.Entry e = AutopilotRun.Inspect(path);
            if (!e.Pending) { return true; }
            if (!e.PlainFile || e.Error != null) { return true; }
            byte[] bytes;
            Dictionary<string, object> d = ReadObject(path, LockLimit, out bytes);
            long pid;
            if (d == null || !d.ContainsKey("pid") || !Whole(d["pid"], out pid) || pid <= 0 || pid > int.MaxValue) { return true; }
            long filetime;
            Liveness lv = CreationFiletime(c.Process, (int)pid, out filetime);
            if (lv == Liveness.Failed) { return true; }
            if (lv == Liveness.Gone) { return false; }
            try { return DateTime.FromFileTimeUtc(filetime) <= File.GetCreationTimeUtc(path).Add(LockSlack); }
            catch (Exception) { return true; }
        }

        // Autopilot runs and Restores outlive a crashed launcher (their job has no kill-on-close), so a run without a summary, or a Restore record without a result, is judged live from its
        // child record (the process's own pid and kernel creation time, which no clock step can fake) and, for a run, its lock. Null: not live. The controller's census adds to every
        // "not live" answer.
        public static string LiveProblem(Context c, Listing l, RunState run)
        {
            try
            {
                if (run.Summary == "absent" && (run.Folder || run.Start != "absent" || run.Child != "absent"))
                {
                    bool live = false;
                    if (run.Start != "absent" || run.Child != "absent") { live = ChildLive(c, RunChildPath(c.DataRoot, run.RunId), run.Child) || LockLive(c, run); }
                    else { live = LockLive(c, run); }
                    if (live) { return "REFUSED:RUN_LIVE"; }
                }
                foreach (RecordState r in l.Records.Values)
                {
                    if (r.RunId != run.RunId || r.Result != "absent") { continue; }
                    if (ChildLive(c, RestoreChildPath(c.DataRoot, r.Name), r.Child)) { return "REFUSED:RUN_LIVE"; }
                }
                return null;
            }
            catch (Exception) { return "REFUSED:RUN_LIVE"; }
        }

        // The newest time among the bound files that exist: the summary, the start and child records, each Restore record's intent, child and result, and each Restore folder's record.
        static DateTime NewestBoundFile(Context c, Listing l, RunState run)
        {
            DateTime newest = DateTime.MinValue;
            List<string> paths = new List<string>();
            if (run.Summary != "absent") { paths.Add(SummaryPathOf(c.DataRoot, run.RunId)); }
            if (run.Start != "absent") { paths.Add(StartPath(c.DataRoot, run.RunId)); }
            if (run.Child != "absent") { paths.Add(RunChildPath(c.DataRoot, run.RunId)); }
            foreach (RecordState r in l.Records.Values)
            {
                if (r.RunId != run.RunId) { continue; }
                paths.Add(RestoreIntentPath(c.DataRoot, r.Name));
                if (r.Child != "absent") { paths.Add(RestoreChildPath(c.DataRoot, r.Name)); }
                if (r.Result != "absent") { paths.Add(RestoreResultPath(c.DataRoot, r.Name)); }
            }
            foreach (FolderState f in l.Folders.Values)
            {
                Match m = RestoreFolderPattern.Match(f.Name);
                if (m.Success && m.Groups[1].Value == run.RunId && f.Record != "absent") { paths.Add(Path.Combine(c.RecoveryRoot, f.Name, "recovery-record.json")); }
            }
            foreach (string p in paths) { DateTime t = File.GetLastWriteTimeUtc(p); if (t > newest) { newest = t; } }
            return newest;
        }

        // null when the run is now resolved (a resolved record is written), else the refusal.
        public static string ResolveRun(Context c, ActionSpec a)
        {
            string late = c.LateCheck();
            if (late != null) { return late; }
            RunState wanted = a.Run;
            Listing l = List(c.DataRoot, c.RecoveryRoot);
            if (l.Problem != null || l.TooMany) { return "REFUSED:ROUTE_STATE"; }
            bool unreadable = l.Unknown.Contains("run:" + wanted.RunId);
            if (c.ActiveRunId == wanted.RunId || (!unreadable && !InWatchedSets(l, wanted.RunId))) { return "REFUSED:NOT_PENDING"; }
            if (unreadable) { return "REFUSED:RUN_CHANGED"; }
            List<string> now = RestoreStatesOf(l, wanted.RunId);
            if (CurrentRun(l, wanted.RunId).CanonText() != wanted.CanonText() || now.Count != a.RestoreStates.Count) { return "REFUSED:RUN_CHANGED"; }
            for (int i = 0; i < now.Count; i++) { if (now[i] != a.RestoreStates[i]) { return "REFUSED:RUN_CHANGED"; } }
            string[] names; string problem;
            if (!TryListPresses(c.DataRoot, out names, out problem)) { return "REFUSED:STOP_STATE"; }
            if (PressesSha256(names) != a.PressesSha) { return "REFUSED:STOP_CHANGED"; }
            DateTime newest, newestPress;
            bool any;
            if (!TryNewestPress(c.DataRoot, names, out newestPress, out any)) { return "REFUSED:STOP_STATE"; }
            try { newest = NewestBoundFile(c, l, wanted); } catch (Exception) { return "REFUSED:RUN_CHANGED"; }
            if (any && newestPress > newest) { newest = newestPress; }
            if (!Newer(a.Word, newest)) { return "REFUSED:WORD_STALE"; }
            string live = LiveProblem(c, l, CurrentRun(l, wanted.RunId));
            if (live != null) { return live; }
            string d = BoundDigest(wanted, a.RestoreStates, a.PressesSha), target = ResolvedPath(c.DataRoot, wanted.RunId, d);
            if (AutopilotRun.Inspect(target).Pending) { return "REFUSED:REPLAY"; }
            late = c.LateCheck();
            if (late != null) { return late; }
            int number = c.Audit == null ? 0 : c.Audit.Next();
            Dictionary<string, object> checks = Obj("run", new Raw(wanted.CanonText()), "restores", RawList(a.RestoreStates), "presses_sha256", a.PressesSha, "d", d);
            if (!c.Intent(number, "resolve_run", checks, target, "absent", a.Word)) { return "FAILED:AUDIT"; }
            try
            {
                Dictionary<string, object> record = Obj("schema", ResolvedSchema, "run_id", wanted.RunId, "bound", Obj("run", new Raw(wanted.CanonText()), "restores", RawList(a.RestoreStates)),
                    "d", d, "presses_sha256", a.PressesSha, "word_sha256", a.Word.Sha256, "request_id", c.Request.RequestId, "utc", UtcText(DateTime.UtcNow));
                byte[] bytes = Doc(record);
                CreateOnly(target, bytes, true);
                c.Outcome(number, "resolve_run", checks, target, "absent", Sha(bytes), a.Word, "OK");
                return null;
            }
            catch (Exception)
            {
                c.Outcome(number, "resolve_run", checks, target, "absent", null, a.Word, "FAILED:WRITE");
                return "FAILED:RESOLVE_WRITE";
            }
        }

        static List<object> RawList(IList<string> canonical)
        {
            List<object> list = new List<object>();
            foreach (string s in canonical) { list.Add(new Raw(s)); }
            return list;
        }

        // ---- clear_stop and resume

        // The stop entry's creation ticks and file identity; false when the entry cannot be read as a plain file.
        public static bool TryEntryBinding(string dataRoot, out long ticks, out string fileId)
        {
            ticks = 0; fileId = null;
            try
            {
                AutopilotRun.Entry e = AutopilotRun.PendingStop(dataRoot);
                if (!e.Pending || !e.PlainFile || e.Error != null) { return false; }
                string path = AutopilotRun.StopPath(dataRoot);
                ticks = File.GetCreationTimeUtc(path).Ticks;
                fileId = FileIdentity(path);
                return true;
            }
            catch (Exception) { return false; }
        }

        // The gates of every production Start, before anything is prepared, recorded or dispatched (review S0-2 E2, E5, E6). null: go on. Otherwise a fixed code and nothing of the
        // run was written: STOP_STATE (the Stop history holds an unreadable, unknown or malformed record), or for an owner's click Start of a run that carries the shared budget a
        // CONTINUATION_* or TRANSFER_* code (the budget of an earlier run is neither settled nor readable). That start settles an earlier transfer first, takes the binding for its inputs
        // (or a budget of zero when there is none), and writes its own transfer; session.SeriesSpent is then the baseline it starts with.
        public static string StartGate(string dataRoot, AutopilotRun.Session s)
        {
            string[] names; string problem;
            if (!TryListPresses(dataRoot, out names, out problem)) { return "STOP_STATE"; }
            // review S0-3 H2: every production Start, the observed one and the route's included, refuses an unresolved handoff of the shared budget before its early return
            string unsettled = AutopilotRun.SettleTransfer(dataRoot, null, false, true);
            if (unsettled != null) { return unsettled; }
            if (s.ObservedLaunch || s.StartedBy != AutopilotRun.ClickStart) { return null; }
            AutopilotRun.Binding carried;
            string unreadable = AutopilotRun.ReadContinuation(dataRoot, s.Target, s.Downloads, out carried);
            if (unreadable != null) { return unreadable; }
            string bindingProblem = AutopilotRun.AdoptBinding(dataRoot, s, carried);
            if (bindingProblem != null) { return bindingProblem; }
            try { AutopilotRun.WriteTransfer(dataRoot, s); } catch (Exception) { return "TRANSFER_UNWRITTEN"; }
            return null;
        }

        // ------------------------------------------------------------------ review S0-3 H4: Start and Restore from the decision to the dispatch, without a window
        // MainForm.StartAutopilot and MainForm.RestoreInstance only hand the host's effects in; every decision, its order and every record written before a child starts are here, so
        // the tests run the launcher's own path against owned folders with a dispatch seam that counts. A refusal ahead of the dispatch prepares nothing, records nothing and starts
        // no child. What stays in the host because it needs a window or a process: the message boxes and the page, the launcher-state save and its timers, and RunModops itself (the
        // job object, the child process and its readers). Whether the owner's programs are running is decided by the child (tools/autopilot.py), never by the launcher.

        public sealed class StartHost
        {
            public Func<bool> Occupied = delegate { return false; };                           // another job runs in the launcher
            public Func<AutopilotRun.Session, bool> TargetUsable = delegate { return true; };  // the target is a rooted MO2 folder
            public Action<AutopilotRun.Session> Begin = delegate { };                          // before anything is prepared: the host forgets an earlier owner cancel
            public Action<AutopilotRun.Session> Recorded = delegate { };                       // after the start record: the session, the launcher-state record and its save, the repeat timer
            public Func<string, bool> Dispatch = delegate { return false; };                   // starts the child with these arguments; false when it did not start
            public Action Dispatched = delegate { };                                           // the child runs
            public Action NotDispatched = delegate { };                                        // the child did not start: the launcher-state record is removed again
            public Action<string> Log = delegate { };
            public Action ShowLog = delegate { };
        }

        // true when the child was dispatched. The order is the contract: the busy and Stop check, the gate (Stop history, unresolved handoff, carried budget, own transfer), the host's
        // begin, the target check, Prepare, the anchor base, the start record, the host's record, and only then the dispatch.
        public static bool RunStart(string dataRoot, string recoveryRoot, AutopilotRun.Session s, StartHost host)
        {
            if (host.Occupied() || AutopilotRun.PendingStop(dataRoot).Pending) { host.Log(Lang.T("busy")); return false; }
            string gate = StartGate(dataRoot, s);
            if (gate != null) { host.Log(Lang.F("ap.continuation.invalid", gate)); host.ShowLog(); return false; }
            host.Begin(s);
            bool carries = !s.ObservedLaunch && s.StartedBy == AutopilotRun.ClickStart;   // the transfer written by the gate is this start's to release when the run does not start
            try
            {
                if (!host.TargetUsable(s)) { throw new IOException(Lang.T("settings.mo2bad")); }
                AutopilotRun.Prepare(s);
                if (s.ObservedLaunch && s.StartedBy == AutopilotRun.ClickStart) { s.AnchorBase = TryBase(dataRoot, recoveryRoot); }
                WriteStart(dataRoot, s);
                host.Recorded(s);
                if (host.Dispatch(AutopilotRun.Arguments(s))) { host.Dispatched(); return true; }
                TryWriteNotStarted(RunChildPath(dataRoot, s.RunId), host.Log);
                host.NotDispatched();
            }
            catch (Exception ex) { host.Log(Lang.T("ap.start.failed") + "\n" + ex.Message); host.ShowLog(); TryWriteNotStartedAfterFailure(dataRoot, s.RunId, host.Log); }
            if (carries && !AutopilotRun.ClearTransfer(dataRoot)) { host.Log(Lang.F("ap.continuation.invalid", "TRANSFER_UNCLEARED")); host.ShowLog(); }
            return false;
        }

        public sealed class RestoreHost
        {
            public Func<bool> Occupied = delegate { return false; };
            public Func<LaunchRecovery.Marker> Marker = delegate { return null; };                  // the valid pending marker, or null (no marker, an unreadable one: Restore is not offered)
            public Func<string[]> ProtectedRoots = delegate { return new string[0]; };
            public Func<string, string, bool> Confirm = delegate { return false; };                 // run id, out folder: the owner's YesNo, whose default is No
            public Func<string, Action<string>, Action<string>, Action<int>, string, bool> Dispatch = delegate { return false; };   // arguments, stdout tap, stderr tap, onExit, child record
            public Action<RestoreEnd> Finished = delegate { };
            public Action<string> Log = delegate { };
            public Action ShowLog = delegate { };
        }

        // What the launcher makes of a finished Restore child: the text, whether new runs stay blocked (and which sentence holds), whether it alarms, and whether its result record failed.
        public sealed class RestoreEnd
        {
            public LaunchRecovery.Result Result;
            public string Text, BlockKey;
            public bool BlocksNewRuns, Alarm, ResultUnrecorded;
        }

        public static RestoreEnd FinishRestore(string dataRoot, string stem, string runId, string outDir, int exit, List<string> outLines, List<string> errLines, Action<string> log)
        {
            RestoreEnd end = new RestoreEnd();
            lock (outLines) { lock (errLines) { end.Result = LaunchRecovery.Parse(outLines.ToArray(), errLines.ToArray(), exit); } }
            end.ResultUnrecorded = !TryWriteRestoreResult(dataRoot, stem, runId, exit, end.Result, outDir, log);
            end.Text = LaunchRecovery.Text(end.Result);
            end.BlocksNewRuns = LaunchRecovery.BlocksNewRuns(end.Result);
            end.BlockKey = LaunchRecovery.BlockKey(end.Result);
            end.Alarm = LaunchRecovery.NeedsAlarm(end.Result);
            return end;
        }

        // true when the child was dispatched. The intent of the Restore is written before the dispatch; a refusal ahead of it (busy, no marker, an out folder that fails its first-line
        // checks, an owner who says No, an intent that cannot be written) writes nothing and starts no child.
        public static bool RunRestore(string dataRoot, string recoveryRoot, RestoreHost host)
        {
            if (host.Occupied()) { host.Log(Lang.T("busy")); host.ShowLog(); return false; }
            LaunchRecovery.Marker marker = host.Marker();
            if (marker == null) { return false; }
            string outDir = LaunchRecovery.NewOutFolder(recoveryRoot, marker.RunId, DateTime.UtcNow);
            string refusal = LaunchRecovery.OutProblem(outDir, marker.RunDir, host.ProtectedRoots());
            if (refusal != null) { host.Log(Lang.F("ap.restoreinstance.out", refusal)); host.ShowLog(); return false; }
            if (!host.Confirm(marker.RunId, outDir)) { return false; }
            List<string> outLines = new List<string>(), errLines = new List<string>();
            Action<string> outTap = delegate(string line) { lock (outLines) { outLines.Add(line); } };
            Action<string> errTap = delegate(string line) { lock (errLines) { errLines.Add(line); } };
            string restoreStem = TryWriteRestoreIntent(dataRoot, marker.RunId, outDir, host.Log); if (restoreStem == null) { host.ShowLog(); return false; }
            bool started = host.Dispatch(LaunchRecovery.Arguments(marker.RunDir, outDir), outTap, errTap, delegate(int exit) {
                host.Finished(FinishRestore(dataRoot, restoreStem, marker.RunId, outDir, exit, outLines, errLines, host.Log));
            }, RestoreChildPath(dataRoot, restoreStem));
            if (!started) { TryWriteRestoreNotStarted(dataRoot, restoreStem, marker.RunId, outDir, host.Log); host.Log(Lang.T("busy")); }
            return started;
        }

        public static string ClearStopAction(Context c, ActionSpec a)
        {
            string late = c.LateCheck();
            if (late != null) { return late; }
            long ticks; string id;
            if (!TryEntryBinding(c.DataRoot, out ticks, out id)) { return "REFUSED:NOT_PENDING"; }
            string[] names; string problem;
            if (!TryListPresses(c.DataRoot, out names, out problem)) { return "REFUSED:STOP_STATE"; }
            if (ticks != a.StopTicks || id != a.StopFileId || PressesSha256(names) != a.PressesSha) { return "REFUSED:STOP_CHANGED"; }
            DateTime newest;
            bool any;
            if (!TryNewestPress(c.DataRoot, names, out newest, out any)) { return "REFUSED:STOP_STATE"; }
            DateTime created = new DateTime(ticks, DateTimeKind.Utc);
            // an ordinary word must be newer than the Stop; the standing decision-11 word predates it by design (it is not a one-shot word)
            if (!IsDecision11Word(a.Word) && ((any && !Newer(a.Word, newest)) || !Newer(a.Word, created))) { return "REFUSED:WORD_STALE"; }
            // AUTO-S0 review S0-2 E1: the controller never clears a Stop. Every press is the owner's (TryStopOrigins), so after the same state checks as before the route refuses, whatever
            // the word: the owner clears the Stop in the launcher. Nothing is written or audited, and the entry stays. A controller-action route is a later, separately reviewed slice.
            return "REFUSED:OWNER_ORIGIN_STOP";
        }

        // resume writes no file but its intent and outcome records; its only effect is that a later start_observed in the same request may pass the presses check with this value.
        public static string ResumeAction(Context c, ActionSpec a)
        {
            string late = c.LateCheck();
            if (late != null) { return late; }
            if (AutopilotRun.PendingStop(c.DataRoot).Pending) { return "REFUSED:OWNER_STOP"; }
            string[] names; string problem;
            if (!TryListPresses(c.DataRoot, out names, out problem)) { return "REFUSED:STOP_STATE"; }
            if (PressesSha256(names) != a.PressesSha) { return "REFUSED:STOP_CHANGED"; }
            DateTime newest;
            bool any;
            if (!TryNewestPress(c.DataRoot, names, out newest, out any)) { return "REFUSED:STOP_STATE"; }
            if (any && !Newer(a.Word, newest)) { return "REFUSED:WORD_STALE"; }
            late = c.LateCheck();
            if (late != null) { return late; }
            int number = c.Audit == null ? 0 : c.Audit.Next();
            Dictionary<string, object> checks = Obj("presses_sha256", a.PressesSha);
            if (!c.Intent(number, "resume", checks, null, null, a.Word)) { return "FAILED:AUDIT"; }
            c.Outcome(number, "resume", checks, null, null, null, a.Word, "OK");
            c.BoundPresses.Add(a.PressesSha);
            return null;
        }

        // ---- grant_consent

        public sealed class GrantPlan
        {
            public ActionSpec Spec;
            public Dictionary<string, string> Statements;         // the verified statements of the status
            public HashSet<string> Before, After;                 // the grants now, and now plus the requested names
        }

        static bool ConsentBinding(string consentPath, out bool absent, out string sha, out long ticks)
        {
            absent = true; sha = null; ticks = 0;
            try
            {
                AutopilotRun.Entry e = AutopilotRun.Inspect(consentPath);
                if (!e.Pending) { return true; }
                if (!e.PlainFile || e.Error != null) { return false; }
                absent = false;
                sha = Sha(AutopilotRun.ReadPlain(consentPath, 64 * 1024));
                ticks = new FileInfo(consentPath).LastWriteTimeUtc.Ticks;
                return true;
            }
            catch (Exception) { return false; }
        }

        static bool SameConsent(ActionSpec a, bool absent, string sha, long ticks)
        {
            return a.ConsentAbsent ? absent : !absent && sha == a.ConsentSha && ticks == a.ConsentTicks;
        }

        // The checks of grant_consent against a fresh status: no stop entry, every name's code path configured, a consent that loaded or is absent and no changed statement, the
        // consent file as the owner's word saw it, the presses and the freshness of the word. null (and a plan) when all hold.
        public static string GrantPrepare(Context c, ActionSpec a, Dictionary<string, object> status, out GrantPlan plan)
        {
            plan = null;
            string late = c.LateCheck();
            if (late != null) { return late; }
            if (AutopilotRun.PendingStop(c.DataRoot).Pending) { return "REFUSED:OWNER_STOP"; }
            Dictionary<string, object> paths = AutonomyConsent.Object(status, "code_paths"), consents = AutonomyConsent.Object(status, "consents");
            Dictionary<string, string> statements;
            try { statements = AutonomyConsent.Statements(status); } catch (Exception) { return "REFUSED:CONSENT_STATE"; }
            foreach (string name in a.Names)
            {
                Dictionary<string, object> row = AutonomyConsent.Object(paths, name);
                object configured;
                if (row == null || !row.TryGetValue("configured", out configured) || !(configured is bool) || !(bool)configured) { return "REFUSED:CONSENT_STATE"; }
            }
            string reason = Json.Str(status, "consent_reason");
            if ((reason != "CONSENT_LOADED" && reason != "CONSENT_ABSENT") || consents == null) { return "REFUSED:CONSENT_STATE"; }
            HashSet<string> before = new HashSet<string>(StringComparer.Ordinal);
            foreach (string name in AutonomyConsent.Names)
            {
                Dictionary<string, object> row = AutonomyConsent.Object(consents, name);
                object granted;
                if (row == null || Json.Str(row, "reason") == "CONSENT_STATEMENT_CHANGED" || !row.TryGetValue("granted", out granted) || !(granted is bool)) { return "REFUSED:CONSENT_STATE"; }
                if ((bool)granted) { before.Add(name); }
            }
            bool absent; string sha; long ticks;
            if (!ConsentBinding(c.ConsentPath, out absent, out sha, out ticks) || !SameConsent(a, absent, sha, ticks)) { return "REFUSED:CONSENT_CHANGED"; }
            string[] names; string problem;
            if (!TryListPresses(c.DataRoot, out names, out problem)) { return "REFUSED:STOP_STATE"; }
            if (PressesSha256(names) != a.PressesSha) { return "REFUSED:STOP_CHANGED"; }
            DateTime newest;
            bool any;
            if (!TryNewestPress(c.DataRoot, names, out newest, out any)) { return "REFUSED:STOP_STATE"; }
            try
            {
                if (!any) { newest = DateTime.MinValue; }
                if (!absent) { DateTime t = File.GetLastWriteTimeUtc(c.ConsentPath); if (t > newest) { newest = t; } }
                else
                {
                    string folder = Path.GetDirectoryName(c.ConsentPath);
                    if (Directory.Exists(folder)) { DateTime t = Directory.GetLastWriteTimeUtc(folder); if (t > newest) { newest = t; } }
                }
            }
            catch (Exception) { return "REFUSED:CONSENT_CHANGED"; }
            if (!Newer(a.Word, newest)) { return "REFUSED:WORD_STALE"; }
            HashSet<string> after = new HashSet<string>(before, StringComparer.Ordinal);
            foreach (string name in a.Names) { after.Add(name); }
            plan = new GrantPlan { Spec = a, Statements = statements, Before = before, After = after };
            return null;
        }

        // The write: intent, the consent file read again (the same bytes and ticks) with the late check, then the consent writer (a delegate of the host), then the outcome. The route
        // only adds grants; it never withdraws one.
        public static string GrantWrite(Context c, GrantPlan plan, Action<Dictionary<string, object>> save)
        {
            ActionSpec a = plan.Spec;
            string late = c.LateCheck();
            if (late != null) { return late; }
            int number = c.Audit == null ? 0 : c.Audit.Next();
            List<string> before = new List<string>(plan.Before), after = new List<string>(plan.After);
            before.Sort(StringComparer.Ordinal); after.Sort(StringComparer.Ordinal);
            Dictionary<string, object> checks = Obj("names", a.Names, "grants_before", before, "grants_after", after, "presses_sha256", a.PressesSha);
            bool absent; string sha; long ticks;
            ConsentBinding(c.ConsentPath, out absent, out sha, out ticks);
            if (!c.Intent(number, "grant_consent", checks, c.ConsentPath, absent ? "absent" : sha, a.Word)) { return "FAILED:AUDIT"; }
            bool absent2; string sha2; long ticks2;
            if (!ConsentBinding(c.ConsentPath, out absent2, out sha2, out ticks2) || !SameConsent(a, absent2, sha2, ticks2))
            {
                c.Outcome(number, "grant_consent", checks, c.ConsentPath, absent ? "absent" : sha, absent2 ? "absent" : sha2, a.Word, "REFUSED:CONSENT_CHANGED");
                return "REFUSED:CONSENT_CHANGED";
            }
            late = c.LateCheck();
            if (late != null) { c.Outcome(number, "grant_consent", checks, c.ConsentPath, absent ? "absent" : sha, absent ? "absent" : sha, a.Word, late); return late; }
            try
            {
                save(AutonomyConsent.Build(plan.Statements, plan.After, DateTime.UtcNow));
            }
            catch (Exception)
            {
                c.Outcome(number, "grant_consent", checks, c.ConsentPath, absent ? "absent" : sha, null, a.Word, "FAILED:CONSENT_WRITE");
                return "FAILED:CONSENT_WRITE";
            }
            bool absent3; string sha3; long ticks3;
            ConsentBinding(c.ConsentPath, out absent3, out sha3, out ticks3);
            c.Outcome(number, "grant_consent", checks, c.ConsentPath, absent ? "absent" : sha, absent3 ? "absent" : sha3, a.Word, "WRITTEN");
            return null;
        }

        // After the write the status is read again: every earlier grant and every requested name must be granted.
        public static string GrantVerify(GrantPlan plan, Dictionary<string, object> status)
        {
            Dictionary<string, object> consents = AutonomyConsent.Object(status, "consents");
            foreach (string name in plan.After)
            {
                Dictionary<string, object> row = AutonomyConsent.Object(consents, name);
                object granted;
                if (row == null || !row.TryGetValue("granted", out granted) || !(granted is bool) || !(bool)granted) { return "FAILED:CONSENT_VERIFY"; }
            }
            return null;
        }

        // ------------------------------------------------------------------ start_observed: the route-state document, the clean summary and the route check

        public sealed class RouteStateDoc
        {
            public string Reason, RunId, SkseSha;
            public int Unreadable;
        }

        static readonly string[] RouteReasons = { "MATCH", "NO_SKSE_LOG", "LOG_READONLY", "NO_MATCH", "AMBIGUOUS", "GAME_RUNNING", "TOO_MANY_RUNS", "BAD_DATA", "ERROR" };

        // The route-state document the CLI writes: at most 4 KiB, strict, closed keys, a known reason; MATCH names a well-formed run. Null for anything else.
        public static RouteStateDoc ParseRouteState(byte[] bytes)
        {
            try
            {
                if (bytes == null || bytes.Length > StateLimit) { return null; }
                Dictionary<string, object> d = Json.ParseStrictObject(bytes, StateLimit, 4, 64);
                if (!Exact(d, "schema", "reason", "run_id", "skse64_sha256", "unreadable") || Text(d, "schema") != RouteStateSchema) { return null; }
                string reason = Text(d, "reason"), run = d["run_id"] as string, sha = d["skse64_sha256"] as string;
                long unreadable;
                if (reason == null || Array.IndexOf(RouteReasons, reason) < 0 || !Whole(d["unreadable"], out unreadable) || unreadable < 0 || unreadable > 1000000) { return null; }
                if ((d["run_id"] != null && (run == null || !RunIdPattern.IsMatch(run))) || (d["skse64_sha256"] != null && (sha == null || !Hex64.IsMatch(sha)))) { return null; }
                if ((reason == "MATCH") != (run != null)) { return null; }
                return new RouteStateDoc { Reason = reason, RunId = run, SkseSha = sha, Unreadable = (int)unreadable };
            }
            catch (Exception) { return null; }
        }

        // The refusal that a route-state reason maps to; null for MATCH.
        public static string RouteStateRefusal(string reason)
        {
            if (reason == "MATCH") { return null; }
            if (reason == "NO_SKSE_LOG" || reason == "LOG_READONLY" || reason == "NO_MATCH") { return "REFUSED:NO_CLEAN_RUN"; }
            if (reason == "GAME_RUNNING") { return "REFUSED:GAME_RUNNING"; }
            return "REFUSED:ROUTE_STATE";
        }

        // Step 9 after the status: the route-state refusal, the matched run's summary (read once, clean), the anchor, the difference and the presses. The verdict's Base is the base of the
        // route session.
        public static RouteVerdict RouteCheck(Context c, RouteStateDoc doc)
        {
            RouteVerdict v = new RouteVerdict();
            v.Code = doc == null ? "REFUSED:ROUTE_STATE" : RouteStateRefusal(doc.Reason);
            if (v.Code != null) { return v; }
            byte[] summary;
            Dictionary<string, object> d;
            try { summary = AutopilotRun.ReadPlain(SummaryPathOf(c.DataRoot, doc.RunId), 4096); }
            catch (Exception) { v.Code = "REFUSED:LAST_NOT_CLEAN"; return v; }
            if (!IsCleanSummary(summary, out d)) { v.Code = "REFUSED:LAST_NOT_CLEAN"; return v; }
            RouteVerdict checkedRun = CheckDifference(c.DataRoot, c.RecoveryRoot, doc.RunId, summary, c.BoundPresses);
            checkedRun.SummarySha = Sha(summary);
            return checkedRun;
        }

        // The gate's reading of `autonomy-status --json`: the structure the consent page needs and owner_delegation honoured. Null when the route may act, else the refusal.
        public static string GateStatus(Dictionary<string, object> status)
        {
            try
            {
                if (status == null) { return "REFUSED:STATUS"; }
                Dictionary<string, object> paths = AutonomyConsent.Object(status, "code_paths"), limits = AutonomyConsent.Object(status, "limits");
                object bound;
                if (paths == null || limits == null || !status.TryGetValue("amendment_bound", out bound) || !(bound is bool)) { return "REFUSED:STATUS"; }
                foreach (string name in new[] { "autopilot", "automated_review", "network_capture", "observed_launch", "localization_admission" })
                {
                    Dictionary<string, object> path = AutonomyConsent.Object(paths, name);
                    object honoured;
                    if (path == null || !path.TryGetValue("honoured", out honoured) || !(honoured is bool)) { return "REFUSED:STATUS"; }
                }
                foreach (string name in new[] { "consent", "amendment_bound", "ledger", "bundle_stamp" }) { if (Json.Str(limits, name).Length == 0) { return "REFUSED:STATUS"; } }
                if (status.ContainsKey("policy_error") && status["policy_error"] != null) { return "REFUSED:NOT_HONOURED"; }
                Dictionary<string, object> delegation = AutonomyConsent.Object(status, "owner_delegation");
                object delegated;
                if (!(bool)bound || delegation == null || !delegation.TryGetValue("honoured", out delegated) || !(delegated is bool) || !(bool)delegated) { return "REFUSED:NOT_HONOURED"; }
                return null;
            }
            catch (Exception) { return "REFUSED:STATUS"; }
        }

        // ------------------------------------------------------------------ the close timer's window predicate and the controller's readers

        public interface IWindowApi
        {
            IntPtr[] ThreadWindows(uint threadId);
            bool IsVisible(IntPtr window);
        }

        sealed class WinWindowApi : IWindowApi
        {
            delegate bool EnumProc(IntPtr window, IntPtr parameter);
            [DllImport("user32.dll")]
            static extern bool EnumThreadWindows(uint thread, EnumProc callback, IntPtr parameter);
            [DllImport("user32.dll")]
            static extern bool IsWindowVisible(IntPtr window);

            public IntPtr[] ThreadWindows(uint threadId)
            {
                List<IntPtr> list = new List<IntPtr>();
                EnumProc callback = delegate(IntPtr window, IntPtr parameter) { list.Add(window); return true; };
                EnumThreadWindows(threadId, callback, IntPtr.Zero);
                GC.KeepAlive(callback);
                return list.ToArray();
            }
            public bool IsVisible(IntPtr window) { return IsWindowVisible(window); }
        }

        public static IWindowApi WindowApi = new WinWindowApi();

        // The visible top-level windows of the UI thread other than the main form: a MessageBox or a FolderBrowserDialog is one (neither is in OpenForms).
        public static int OtherVisibleWindows(IWindowApi api, uint threadId, IntPtr main)
        {
            int count = 0;
            foreach (IntPtr window in api.ThreadWindows(threadId)) { if (window != main && api.IsVisible(window)) { count++; } }
            return count;
        }

        // The window may close itself only when the launcher is idle, no run, orphan or pending callback remains, this process logged no alarm and no other window is open.
        public static bool CloseAllowed(bool occupied, bool runOrOrphanOrCallback, bool alarmLogged, int otherWindows)
        {
            return !occupied && !runOrOrphanOrCallback && !alarmLogged && otherWindows == 0;
        }

        // The controller's reader of a request's dispatch: the runs whose start record carries the request_id. A start record whose child record reads `started: false` while no run
        // folder, summary or lock exists for it is not a dispatch, but only under a refusal or failure result (no worker was queued then), or with no result only when the census says
        // that no process names the run id. Never under DISPATCHED or DISPATCHED_UNRECORDED. A missing or unreadable child record counts as dispatched.
        public static List<string> DispatchedRuns(string dataRoot, string requestId, string resultCode, Func<string, bool> censusNamesRun)
        {
            List<string> runs = new List<string>();
            string folder = StartsFolder(dataRoot);
            AutopilotRun.PlainFolders(folder, true);
            if (!Directory.Exists(folder)) { return runs; }
            bool refused = resultCode != null && resultCode != "DISPATCHED" && resultCode != "DISPATCHED_UNRECORDED";
            foreach (string path in Directory.EnumerateFileSystemEntries(folder))
            {
                string leaf = Path.GetFileName(path);
                if (leaf.EndsWith(".child.json", StringComparison.Ordinal) || !leaf.EndsWith(".json", StringComparison.Ordinal)) { continue; }
                string id = leaf.Substring(0, leaf.Length - 5);
                byte[] bytes;
                if (!RunIdPattern.IsMatch(id)) { continue; }
                Dictionary<string, object> start = ReadObject(path, RecordLimit, out bytes);
                if (start == null) { throw new IOException("A start record cannot be read."); }
                if (Text(start, "request_id") != requestId) { continue; }
                bool notStarted = false;
                byte[] childBytes;
                Dictionary<string, object> child = ReadObject(RunChildPath(dataRoot, id), RecordLimit, out childBytes);
                if (child != null && Exact(child, "schema", "started") && child["started"] is bool && !(bool)child["started"] &&
                    !Directory.Exists(Path.Combine(AutopilotFolder(dataRoot), id)) && !File.Exists(SummaryPathOf(dataRoot, id)) && !File.Exists(LockPathOf(dataRoot, id)))
                {
                    notStarted = refused || (resultCode == null && censusNamesRun != null && !censusNamesRun(id));
                }
                if (!notStarted) { runs.Add(id); }
            }
            runs.Sort(StringComparer.Ordinal);
            return runs;
        }

        // The controller's check of a Stop that left no entry: every `stop` press record that is not in `baseline` (the matched anchor's press list, or the last state the owner accepted) is
        // reported when no stop entry is present now, no later `clear` press record exists and no later route clear_stop outcome record exists. An entry that is present reports nothing.
        public static List<string> UnwrittenStops(string dataRoot, ICollection<string> baseline)
        {
            List<string> flagged = new List<string>();
            if (AutopilotRun.PendingStop(dataRoot).Pending) { return flagged; }
            string[] names; string problem;
            if (!TryListPresses(dataRoot, out names, out problem)) { throw new IOException("The press records cannot be listed."); }
            List<KeyValuePair<string, DateTime>> stops = new List<KeyValuePair<string, DateTime>>();
            List<DateTime> clears = new List<DateTime>();
            foreach (string name in names)
            {
                DateTime utc;
                string kind = PressKind(dataRoot, name, out utc);
                if (kind == null) { throw new IOException("A press record cannot be read."); }
                if (kind == "clear") { clears.Add(utc); }
                else if (baseline == null || !baseline.Contains(name)) { stops.Add(new KeyValuePair<string, DateTime>(name, utc)); }
            }
            List<DateTime> routeClears = new List<DateTime>();
            string audit = AuditFolder(dataRoot);
            AutopilotRun.PlainFolders(audit, true);
            if (Directory.Exists(audit))
            {
                foreach (string path in Directory.EnumerateFileSystemEntries(audit))
                {
                    if (!Path.GetFileName(path).EndsWith("-outcome.json", StringComparison.Ordinal)) { continue; }
                    byte[] bytes;
                    Dictionary<string, object> d = ReadObject(path, 65536, out bytes);
                    DateTime t;
                    if (d != null && Text(d, "action") == "clear_stop" && Text(d, "outcome") == "OK" && Text(d, "utc") != null && TryMessageUtc(Text(d, "utc"), out t)) { routeClears.Add(t); }
                }
            }
            foreach (KeyValuePair<string, DateTime> stop in stops)
            {
                bool cleared = false;
                foreach (DateTime t in clears) { if (t > stop.Value) { cleared = true; } }
                foreach (DateTime t in routeClears) { if (t > stop.Value) { cleared = true; } }
                if (!cleared) { flagged.Add(stop.Key); }
            }
            return flagged;
        }

        // ------------------------------------------------------------------ small host helpers

        // A folder that the route needs before a child writes into it (the route-state document's folder): the chain must be plain.
        public static void EnsureFolder(string folder)
        {
            AutopilotRun.PlainFolders(folder, true);
            Directory.CreateDirectory(folder);
            AutopilotRun.PlainFolders(folder, false);
        }

        // delegation\state\<request_id>-<seq>.json: the new file that `route-state --json` writes.
        public static string StatePath(string dataRoot, string requestId, int seq)
        {
            return Path.Combine(StateFolder(dataRoot), requestId + "-" + seq.ToString(CultureInfo.InvariantCulture) + ".json");
        }

        // The route-state document at `path`, read once as a plain file of at most 4 KiB; null when it is absent, unreadable or not the closed document.
        public static RouteStateDoc ReadRouteStateFile(string path)
        {
            try { return ParseRouteState(AutopilotRun.ReadPlain(path, StateLimit)); }
            catch (Exception) { return null; }
        }
    }
}
