// Fixed-input, report-verified coordinator for the fresh-list command chain. This class never installs anything itself:
// every write to MO2 remains in the guarded Python commands.
using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Web.Script.Serialization;

namespace SkyrimModOps
{
    public sealed class NewModlistStep
    {
        public readonly string Command, Arguments, ReportPath;
        internal readonly string ArtifactPath;
        internal readonly int Attempt;
        internal NewModlistStep(string command, string arguments, string reportPath, string artifactPath, int attempt)
        { Command = command; Arguments = arguments; ReportPath = reportPath; ArtifactPath = artifactPath; Attempt = attempt; }
    }

    public sealed class NewModlistRun
    {
        const string Schema = "modops.launcher-new-modlist.v1";
        readonly string targetMo2, gameData, candidates, request, trial, localDir, runDir;
        readonly string candidatesSha, requestSha;
        readonly Dictionary<string, object> state;
        readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
        NewModlistStep active;

        public string StatePath { get; private set; }
        public string Phase { get { return GetString(state, "phase"); } }
        public string LastMessage { get { return GetString(state, "last_message"); } }
        public string PlanPath { get { return GetString(state, "plan_path"); } }
        public string ReceiptPath { get { return GetString(state, "receipt_path"); } }
        public bool CanResumeAcquisition { get { return Phase == "acquire" && active == null; } }
        public bool CanResumeCurrentStep { get { return Phase != "complete" && Phase != "blocked" && active == null; } }

        NewModlistRun(string root, string target, string game, string cat, string req, string label, string local,
                      Dictionary<string, object> data)
        {
            runDir = Path.GetFullPath(root); targetMo2 = Path.GetFullPath(target); gameData = NormalizeOptional(game);
            candidates = Path.GetFullPath(cat); request = Path.GetFullPath(req); trial = label; localDir = NormalizeOptional(local);
            candidatesSha = GetString(data, "candidates_sha256"); requestSha = GetString(data, "request_sha256");
            state = data; StatePath = Path.Combine(runDir, "run.json");
        }

        public static NewModlistRun Create(string targetMo2, string gameData, string candidates, string request,
                                           string trial, string localDir)
        {
            string target = Path.GetFullPath(Need(targetMo2, "target MO2"));
            string game = NormalizeOptional(gameData), cat = Path.GetFullPath(Need(candidates, "candidate catalogue"));
            string req = Path.GetFullPath(Need(request, "request"));
            if (!Directory.Exists(target)) { throw new InvalidOperationException("MO2 target does not exist."); }
            if (game.Length != 0 && !Directory.Exists(game)) { throw new InvalidOperationException("Game data folder does not exist."); }
            CheckPlainFile(cat, "candidate catalogue"); CheckPlainFile(req, "request");
            string label = Need(trial, "trial label").Trim();
            if (label.Length > 64 || label == "." || label == ".." || label.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
                label.IndexOfAny(new[] { '/', '\\', ':', '\r', '\n' }) >= 0)
                throw new InvalidOperationException("Trial label must be a single safe folder name of at most 64 characters.");
            string local = NormalizeOptional(localDir);
            if (local.Length != 0 && !Directory.Exists(local)) { throw new InvalidOperationException("Local downloads folder does not exist."); }
            if (local.Length != 0) RejectReparse(local);
            string evidence = Places.Evidence;
            string parent = Path.Combine(evidence, "new-modlists");
            RejectOutputOverlap(parent, target, game, cat, req, local);
            Directory.CreateDirectory(parent);
            RejectReparse(evidence); RejectReparse(parent);
            string root = Path.Combine(parent, Guid.NewGuid().ToString("N"));
            RejectOutputOverlap(root, target, game, cat, req, local);
            if (Directory.Exists(root) || File.Exists(root)) throw new IOException("Fresh run identifier unexpectedly already exists.");
            Directory.CreateDirectory(root); // GUID + create-new check: prior run evidence is never resumed or overwritten.
            RejectReparse(root);
            Dictionary<string, object> data = new Dictionary<string, object> {
                { "schema", Schema }, { "phase", "hardware" }, { "last_message", "New run created; no stage has run." },
                { "target_mo2", target }, { "game_data", game }, { "candidates", cat }, { "request", req }, { "trial", label },
                { "local_dir", local }, { "candidates_sha256", HashFile(cat) }, { "request_sha256", HashFile(req) },
                { "attempt", 0 }, { "reports", new List<object>() }, { "plan_path", "" }, { "plan_sha256", "" },
                { "hardware_path", "" }, { "hardware_sha256", "" }, { "manifest_path", "" }, { "manifest_sha256", "" },
                { "receipt_path", "" }, { "receipt_sha256", "" }, { "active", new Dictionary<string, object>() }
            };
            NewModlistRun run = new NewModlistRun(root, target, game, cat, req, label, local, data);
            run.Save(); return run;
        }

        public static NewModlistRun Load(string stateFile, string targetMo2, string gameData)
        {
            string file = Path.GetFullPath(Need(stateFile, "run state"));
            string root = Path.GetDirectoryName(file), expectedParent = Path.Combine(Places.Evidence, "new-modlists");
            Guid parsed;
            if (!SamePath(Path.GetDirectoryName(root), expectedParent) || !SamePath(Path.GetFileName(file), "run.json") ||
                !Guid.TryParseExact(Path.GetFileName(root), "N", out parsed))
                throw new InvalidOperationException("Run state is not in a toolkit-owned fresh new-list run folder.");
            RejectReparse(expectedParent); RejectReparse(root); CheckPlainFile(file, "run state");
            Dictionary<string, object> d = Json.ReadObject(file);
            if (d == null || GetString(d, "schema") != Schema) { throw new InvalidOperationException("Not a supported launcher new-list state file."); }
            string target = Path.GetFullPath(Need(targetMo2, "target MO2"));
            string game = NormalizeOptional(gameData);
            if (!SamePath(target, GetString(d, "target_mo2")) || !SamePath(game, GetString(d, "game_data")))
                throw new InvalidOperationException("The run is bound to a different MO2 target or game-data path.");
            NewModlistRun run = new NewModlistRun(root, target, game, GetString(d, "candidates"), GetString(d, "request"),
                GetString(d, "trial"), GetString(d, "local_dir"), d);
            run.StatePath = file;
            if (Directory.Exists(target) == false || (game.Length != 0 && !Directory.Exists(game)))
                throw new InvalidOperationException("Bound MO2 or game-data folder is missing.");
            RejectOutputOverlap(root, target, game, run.candidates, run.request, run.localDir);
            run.ValidateBindings(true);
            Dictionary<string, object> a = AsMap(d.ContainsKey("active") ? d["active"] : null);
            if (a != null && GetString(a, "phase").Length != 0)
            {
                // After restart, an unfinished attempt is not silently relaunched into its old report/artifact path.
                // Explicit PrepareStep starts a fresh attempt and preserves this attempt's evidence.
                run.active = null;
            }
            return run;
        }

        public NewModlistStep PrepareStep()
        {
            if (Phase == "complete" || Phase == "blocked") { throw new InvalidOperationException("This run is terminal."); }
            ValidateBindings(true);
            if (active != null) { return active; }
            int attempt = Convert.ToInt32(state["attempt"]) + 1;
            state["attempt"] = attempt;
            string stem = attempt.ToString("D4");
            string reportsDir = Path.Combine(runDir, "reports"), artifactsDir = Path.Combine(runDir, "artifacts");
            Directory.CreateDirectory(reportsDir); Directory.CreateDirectory(artifactsDir);
            RejectReparse(reportsDir); RejectReparse(artifactsDir);
            string report = Path.Combine(reportsDir, stem + "-" + Phase + ".json");
            string artifact = ""; string command; List<string> args = new List<string>();
            switch (Phase)
            {
                case "hardware":
                    command = "hardware"; artifact = Path.Combine(artifactsDir, stem + "-hardware.json");
                    args.Add("--json"); args.Add(artifact); break;
                case "plan":
                    command = "plan-new-modlist"; artifact = Path.Combine(artifactsDir, stem + "-plan.json");
                    args.Add("--candidates"); args.Add(candidates); args.Add("--request"); args.Add(request);
                    args.Add("--hardware"); args.Add(GetString(state, "hardware_path")); args.Add("--out"); args.Add(artifact);
                    args.Add("--target-mo2"); args.Add(targetMo2); break;
                case "acquire":
                    command = "acquire-new-modlist"; artifact = Path.Combine(artifactsDir, stem + "-acquisition.json");
                    args.Add("--plan"); args.Add(PlanPath); args.Add("--candidates"); args.Add(candidates); args.Add("--request"); args.Add(request);
                    args.Add("--hardware"); args.Add(GetString(state, "hardware_path")); args.Add("--target-mo2"); args.Add(targetMo2);
                    string cacheDir = Path.Combine(runDir, "cache"); Directory.CreateDirectory(cacheDir); RejectReparse(cacheDir);
                    args.Add("--cache"); args.Add(cacheDir); args.Add("--manifest"); args.Add(artifact);
                    if (localDir.Length != 0) { args.Add("--local"); args.Add(localDir); }
                    args.Add("--execute"); break;
                case "install":
                    command = "install-new-modlist";
                    args.Add("--manifest"); args.Add(GetString(state, "manifest_path")); args.Add("--plan"); args.Add(PlanPath);
                    args.Add("--candidates"); args.Add(candidates); args.Add("--request"); args.Add(request);
                    args.Add("--hardware"); args.Add(GetString(state, "hardware_path")); args.Add("--target-mo2"); args.Add(targetMo2);
                    args.Add("--trial"); args.Add(trial); args.Add("--execute"); break;
                case "audit":
                    command = "audit-new-trial"; args.Add("--target-mo2"); args.Add(targetMo2); args.Add("--receipt"); args.Add(ReceiptPath);
                    args.Add("--plan"); args.Add(PlanPath); args.Add("--candidates"); args.Add(candidates); args.Add("--record-overrides"); break;
                default: throw new InvalidOperationException("Unknown new-list phase: " + Phase);
            }
            RejectAttemptOverwrite(report, artifact);
            active = new NewModlistStep(command, BuildArguments(args), report, artifact, attempt);
            state["active"] = new Dictionary<string, object> { { "phase", Phase }, { "attempt", attempt }, { "report", report }, { "artifact", artifact } };
            Save(); return active;
        }

        // Returns true only when this exact PASS report and its hash-bound artifact authorize an automatic next stage.
        public bool CompleteStep(int exitCode, string reportPath)
        {
            if (active == null) { throw new InvalidOperationException("No prepared step is awaiting completion."); }
            if (!SamePath(active.ReportPath, reportPath)) { throw new InvalidOperationException("Completion report is not the active attempt's report."); }
            NewModlistStep step = active; string completedPhase = Phase; active = null;
            Dictionary<string, object> report = Json.ReadObject(step.ReportPath);
            string status = GetString(report, "status"), expected = StageName(step.Command);
            bool validReport = report != null && GetString(report, "schema") == "modops.stage-report.v1" &&
                               GetString(report, "stage") == expected && ValidStatus(status);
            AddReportBinding(step.ReportPath, File.Exists(step.ReportPath) ? HashFile(step.ReportPath) : "");
            state["active"] = new Dictionary<string, object>();
            if (completedPhase == "audit")
            {
                state["phase"] = "complete";
                state["last_message"] = validReport ? "Audit finished with status " + status + ". " + Summarize(report) + " Audit is diagnostic only; no acceptance or promotion is implied." :
                    "Audit ended without a valid stage report. This run is terminal; no acceptance or promotion is implied.";
                Save(); return false;
            }
            if (exitCode != 0 || !validReport || status != "PASS")
            {
                // Downloads can be added locally and acquisition explicitly retried. No later stage starts automatically.
                state["phase"] = completedPhase;
                state["last_message"] = "Stopped at " + completedPhase + " (exit " + exitCode + ", report " +
                    (validReport ? status : "missing/invalid") + "). " + Summarize(report);
                Save(); return false;
            }
            try
            {
                if (completedPhase == "hardware") { AcceptArtifact(report, step.ArtifactPath, "modops.hardware.v1", "hardware_path", "hardware_sha256"); state["phase"] = "plan"; }
                else if (completedPhase == "plan")
                {
                    Dictionary<string, object> plan = AcceptArtifact(report, step.ArtifactPath, "modops.new-modlist-plan.v1", "plan_path", "plan_sha256");
                    if (GetString(plan, "status") != "SELECTED") throw new InvalidOperationException("Plan is not SELECTED.");
                    state["phase"] = "acquire";
                }
                else if (completedPhase == "acquire")
                {
                    Dictionary<string, object> manifest = AcceptArtifact(report, step.ArtifactPath, "modops.new-modlist-acquisition.v1", "manifest_path", "manifest_sha256");
                    if (GetString(manifest, "status") != "COMPLETE") throw new InvalidOperationException("Acquisition manifest is not COMPLETE.");
                    state["phase"] = "install";
                }
                else if (completedPhase == "install")
                {
                    string receipt = ReceiptFromInstallReport(report);
                    Dictionary<string, object> r = Json.ReadObject(receipt);
                    if (r == null || GetString(r, "schema") != "modops.new-modlist-install.v1" || GetString(r, "status") != "COMPLETE" ||
                        GetString(r, "install_id").Length != 12 || !IsLowerHex(GetString(r, "install_id")))
                        throw new InvalidOperationException("Install report does not identify a valid COMPLETE install receipt.");
                    state["receipt_path"] = receipt; state["receipt_sha256"] = HashFile(receipt); state["phase"] = "audit";
                }
            }
            catch (Exception ex)
            {
                state["phase"] = completedPhase; state["last_message"] = "Stopped: " + ex.Message + " You may retry this stage; a new attempt will use fresh evidence paths."; Save(); return false;
            }
            state["last_message"] = completedPhase + " passed report and artifact verification.";
            Save(); return true;
        }

        Dictionary<string, object> AcceptArtifact(Dictionary<string, object> report, string path, string schema, string pathKey, string hashKey)
        {
            string expectedHash = ReportOutputHash(report, path);
            if (expectedHash.Length != 64 || !IsLowerHex(expectedHash) || !File.Exists(path) || HashFile(path) != expectedHash)
                throw new InvalidOperationException("Stage report does not bind the expected output hash.");
            Dictionary<string, object> artifact = Json.ReadObject(path);
            if (artifact == null || GetString(artifact, "schema") != schema) throw new InvalidOperationException("Stage artifact has an unexpected schema.");
            state[pathKey] = path; state[hashKey] = expectedHash;
            return artifact;
        }

        string ReceiptFromInstallReport(Dictionary<string, object> report)
        {
            Dictionary<string, object> outputs = AsMap(report.ContainsKey("outputs") ? report["outputs"] : null);
            if (outputs == null) throw new InvalidOperationException("Install report has no outputs object.");
            string parent = Path.Combine(targetMo2, "modops", "new-installs");
            string prefix = Path.GetFullPath(parent).TrimEnd('\\', '/') + Path.DirectorySeparatorChar;
            string found = "";
            foreach (KeyValuePair<string, object> kv in outputs)
            {
                string full;
                try { full = Path.GetFullPath(kv.Key); } catch { continue; }
                string id = Path.GetFileName(Path.GetDirectoryName(full));
                if (!SamePath(Path.GetFileName(full), "receipt.json") || !full.StartsWith(prefix, StringComparison.OrdinalIgnoreCase) ||
                    id.Length != 12 || !IsLowerHex(id) || !SamePath(Path.GetDirectoryName(Path.GetDirectoryName(full)), parent)) continue;
                if (!(kv.Value is string) || !IsLowerHex((string)kv.Value) || HashFile(full) != (string)kv.Value)
                    throw new InvalidOperationException("Install receipt output does not match its report hash.");
                Dictionary<string, object> receipt = Json.ReadObject(full);
                if (receipt == null || GetString(receipt, "install_id") != id) throw new InvalidOperationException("Receipt identity does not match its output folder.");
                if (found.Length != 0) throw new InvalidOperationException("Install report names multiple receipt outputs.");
                found = full;
            }
            if (found.Length == 0) throw new InvalidOperationException("Install report does not name exactly target/modops/new-installs/<install-id>/receipt.json.");
            return found;
        }

        void ValidateBindings(bool verifyArtifacts)
        {
            if (!File.Exists(candidates) || HashFile(candidates) != candidatesSha) throw new InvalidOperationException("Candidate catalogue changed since this run was created.");
            if (!File.Exists(request) || HashFile(request) != requestSha) throw new InvalidOperationException("Request changed since this run was created.");
            CheckPlainFile(candidates, "candidate catalogue"); CheckPlainFile(request, "request");
            if (localDir.Length != 0 && !Directory.Exists(localDir)) throw new InvalidOperationException("Bound local downloads folder is missing.");
            if (verifyArtifacts)
            {
                VerifyBoundArtifact("hardware_path", "hardware_sha256"); VerifyBoundArtifact("plan_path", "plan_sha256");
                VerifyBoundArtifact("manifest_path", "manifest_sha256"); VerifyBoundArtifact("receipt_path", "receipt_sha256");
                object reportsObj; List<object> reports = state.TryGetValue("reports", out reportsObj) ? AsList(reportsObj) : null;
                if (reports != null) foreach (object item in reports)
                {
                    Dictionary<string, object> b = AsMap(item);
                    string report = b == null ? "" : GetString(b, "path"), digest = b == null ? "" : GetString(b, "sha256");
                    if ((report.Length != 0 && !IsWithin(runDir, report)) || (report.Length == 0 && digest.Length != 0) || (report.Length != 0 &&
                        ((!File.Exists(report) && digest.Length != 0) || (File.Exists(report) && ((File.GetAttributes(report) & FileAttributes.ReparsePoint) != 0 || digest.Length != 64 || HashFile(report) != digest)))))
                        throw new InvalidOperationException("A prior stage report is missing or has changed.");
                }
            }
        }

        void VerifyBoundArtifact(string pkey, string hkey)
        {
            string p = GetString(state, pkey), h = GetString(state, hkey);
            if (p.Length == 0 && h.Length == 0) return;
            if (p.Length == 0 || h.Length != 64 || !File.Exists(p) || (File.GetAttributes(p) & FileAttributes.ReparsePoint) != 0 || HashFile(p) != h) throw new InvalidOperationException("A bound stage artifact is missing, linked, or has changed: " + pkey);
            if (pkey != "receipt_path" && !IsWithin(runDir, p)) throw new InvalidOperationException("A stage artifact is outside this run folder: " + pkey);
            if (pkey == "receipt_path")
            {
                string expectedParent = Path.Combine(targetMo2, "modops", "new-installs");
                string id = Path.GetFileName(Path.GetDirectoryName(p));
                if (!SamePath(Path.GetFileName(p), "receipt.json") || !SamePath(Path.GetDirectoryName(Path.GetDirectoryName(p)), expectedParent) || id.Length != 12 || !IsLowerHex(id))
                    throw new InvalidOperationException("Bound install receipt is outside the exact guarded install destination.");
                Dictionary<string, object> receipt = Json.ReadObject(p);
                if (receipt == null || GetString(receipt, "schema") != "modops.new-modlist-install.v1" || GetString(receipt, "status") != "COMPLETE" || GetString(receipt, "install_id") != id)
                    throw new InvalidOperationException("Bound install receipt no longer validates.");
            }
        }
        void AddReportBinding(string path, string hash)
        {
            object raw; List<object> list = state.TryGetValue("reports", out raw) ? AsList(raw) : null;
            if (list == null) { list = new List<object>(); }
            state["reports"] = list;  // Json.ReadObject returns ArrayList after resume; keep every earlier binding.
            list.Add(new Dictionary<string, object> { { "path", path }, { "sha256", hash } });
        }
        void Save() { Json.WriteObject(StatePath, state); }
        void RejectAttemptOverwrite(string report, string artifact)
        {
            if (File.Exists(report) || (artifact.Length != 0 && File.Exists(artifact))) throw new InvalidOperationException("Refusing to overwrite prior attempt evidence.");
        }

        static string StageName(string command) { return command; }
        static string ReportOutputHash(Dictionary<string, object> report, string path)
        {
            Dictionary<string, object> outputs = AsMap(report != null && report.ContainsKey("outputs") ? report["outputs"] : null);
            if (outputs == null) return "";
            foreach (KeyValuePair<string, object> kv in outputs) if (SamePath(kv.Key, path) && kv.Value is string) return (string)kv.Value;
            return "";
        }
        static string Clip(string value) { return value.Length <= 400 ? value : value.Substring(0, 397) + "..."; }
        static string BuildArguments(List<string> args)
        { StringBuilder b = new StringBuilder(); foreach (string arg in args) { if (b.Length != 0) b.Append(' '); b.Append(Quote(arg)); } return b.ToString(); }
        // CommandLineToArgvW-compatible quoting; no shell, executable or caller-provided switches are accepted.
        static string Quote(string value)
        {
            StringBuilder b = new StringBuilder("\""); int slashes = 0;
            foreach (char c in value)
            {
                if (c == '\\') { slashes++; continue; }
                if (c == '"') { b.Append('\\', slashes * 2 + 1); b.Append('"'); slashes = 0; continue; }
                b.Append('\\', slashes); slashes = 0; b.Append(c);
            }
            b.Append('\\', slashes * 2); b.Append('"'); return b.ToString();
        }
        static string HashFile(string path)
        { using (SHA256 sha = SHA256.Create()) using (FileStream f = File.OpenRead(path)) return BitConverter.ToString(sha.ComputeHash(f)).Replace("-", "").ToLowerInvariant(); }
        static bool IsLowerHex(string s)
        { if (s == null || s.Length == 0) return false; foreach (char c in s) if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return false; return true; }
        static bool ValidStatus(string s) { return s == "PASS" || s == "FAIL" || s == "NEEDS_HUMAN" || s == "DEFER" || s == "ROLLBACK_FAILED" || s == "SKIPPED"; }
        static string Summarize(Dictionary<string, object> r)
        {
            if (r == null) return "No valid report was produced.";
            string s = GetString(r, "status"); object raw; List<object> findings = r.TryGetValue("findings", out raw) ? AsList(raw) : null;
            List<string> reasons = new List<string>();
            if (findings != null) foreach (object f in findings)
            {
                Dictionary<string, object> d = AsMap(f);
                if (d != null) { string code = GetString(d, "code"), detail = GetString(d, "detail"); if (code.Length != 0) reasons.Add(Clip(code + (detail.Length == 0 ? "" : ": " + detail))); }
                if (reasons.Count >= 12) break;
            }
            object humanRaw; List<object> human = r.TryGetValue("human_actions", out humanRaw) ? AsList(humanRaw) : null;
            if (human != null) foreach (object h in human)
            {
                Dictionary<string, object> d = AsMap(h); if (d != null) { string code = GetString(d, "code"), text = GetString(d, "text"); reasons.Add(Clip((code.Length == 0 ? "" : code + ": ") + text)); }
                if (reasons.Count >= 16) break;
            }
            object rollbackRaw; Dictionary<string, object> rollback = r.TryGetValue("rollback", out rollbackRaw) ? AsMap(rollbackRaw) : null;
            if (rollback != null && rollback.Count != 0) reasons.Add("rollback=" + new JavaScriptSerializer().Serialize(rollback));
            return "Status " + s + (reasons.Count == 0 ? "." : ". " + string.Join("; ", reasons.ToArray()));
        }
        static string NormalizeOptional(string s) { return string.IsNullOrWhiteSpace(s) ? "" : Path.GetFullPath(s.Trim()); }
        static string Need(string s, string what) { if (string.IsNullOrWhiteSpace(s)) throw new InvalidOperationException("Missing " + what + "."); return s.Trim(); }
        static void CheckPlainFile(string p, string what) { if (!File.Exists(p) || (File.GetAttributes(p) & FileAttributes.ReparsePoint) != 0) throw new InvalidOperationException(what + " must be an existing non-reparse file."); }
        static void RejectReparse(string p) { if ((File.GetAttributes(p) & FileAttributes.ReparsePoint) != 0) throw new InvalidOperationException("Run folder parent is a reparse point."); }
        static bool SamePath(string a, string b) { if (string.IsNullOrEmpty(a) || string.IsNullOrEmpty(b)) return string.IsNullOrEmpty(a) && string.IsNullOrEmpty(b); try { return string.Equals(Path.GetFullPath(a).TrimEnd('\\','/'), Path.GetFullPath(b).TrimEnd('\\','/'), StringComparison.OrdinalIgnoreCase); } catch { return false; } }
        static void RejectOutputOverlap(string root, string target, string game, string cat, string req, string local)
        {
            RejectOverlap(root, target, "MO2 target"); if (game.Length != 0) RejectOverlap(root, game, "game-data root");
            if (IsWithin(root, cat) || IsWithin(root, req) || (local.Length != 0 && (IsWithin(root, local) || IsWithin(local, root))))
                throw new InvalidOperationException("Run output would overlap an input or local-download folder.");
        }
        static void RejectOverlap(string output, string protectedRoot, string label)
        { if (IsWithin(output, protectedRoot) || IsWithin(protectedRoot, output)) throw new InvalidOperationException("Run output overlaps " + label + "."); }
        static bool IsWithin(string parent, string child)
        {
            string p = Path.GetFullPath(parent).TrimEnd('\\','/') + Path.DirectorySeparatorChar;
            string c = Path.GetFullPath(child).TrimEnd('\\','/') + Path.DirectorySeparatorChar;
            return c.StartsWith(p, StringComparison.OrdinalIgnoreCase) || p.StartsWith(c, StringComparison.OrdinalIgnoreCase);
        }
        static string GetString(Dictionary<string, object> d, string key) { object v; return d != null && d.TryGetValue(key, out v) && v is string ? (string)v : ""; }
        static Dictionary<string, object> AsMap(object o) { return o as Dictionary<string, object>; }
        static List<object> AsList(object o)
        {
            List<object> result = o as List<object>; if (result != null) return result;
            IList list = o as IList; if (list == null) return null;
            result = new List<object>(); foreach (object item in list) result.Add(item); return result;
        }
    }
}
