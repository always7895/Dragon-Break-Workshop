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
        // Written only by a run that froze an explicit inline-plugin selection. An older launcher accepts exactly Schema (v1) and so refuses this
        // state instead of resuming it with every plugin; this launcher accepts v1 only without any selector field.
        const string SchemaSelected = "modops.launcher-new-modlist.v2";
        // v3 and v5 froze the game-Data loose provider of the removed input materializer. This launcher has no such stage, so it refuses those states.
        const string SchemaRemovedGameData = "modops.launcher-new-modlist.v3", SchemaRemovedPackedGameData = "modops.launcher-new-modlist.v5";
        // Packed precedence is frozen only with string tables (v4). Older launchers refuse it.
        const string SchemaPacked = "modops.launcher-new-modlist.v4";
        // Umbrella schema for packed Interface translations; other frozen options use their own keys.
        const string SchemaPackedInterface = "modops.launcher-new-modlist.v6";
        const int InlineSelectionMax = 128, InlineSelectionNameMax = 255, InlineSelectionTextMax = 40000, InlineSelectionLinesMax = 1024;
        static readonly string[] InlineSelectionKeys = { "localization_inline_plugins", "localization_inline_plugins_frozen", "localization_inline_plugins_sha256" };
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
        bool SchemaHasPackedLocalization(string schema)
        { return schema == SchemaPacked || (schema == SchemaPackedInterface && LocalizationPackedPrecedence); }
        string BaseSchema(bool inlineSelected)
        { return LocalizationPackedInterface ? SchemaPackedInterface : LocalizationPackedPrecedence ? SchemaPacked : inlineSelected ? SchemaSelected : Schema; }
        public string LifecycleRequest { get { return GetString(state, "lifecycle_request"); } }
        public string PlannerRequest { get { string derived = GetString(state, "derived_request_path"); return derived.Length == 0 ? request : derived; } }
        public string PlannerCandidates { get { string derived = GetString(state, "derived_candidates_path"); return derived.Length == 0 ? candidates : derived; } }
        public string LocalizationRules { get { return GetString(state, "localization_rules"); } }
        // Explicit opt-in to plugin string tables (loose or in the plugin's own BSA); absent in older run states, which stay loose-only.
        public bool LocalizationBinary { get { return state.ContainsKey("localization_binary") && object.Equals(state["localization_binary"], true); } }
        // Runtime-unqualified archive precedence model; absent in older states = false. Only true is written, never taken from the UI on resume.
        public bool LocalizationPackedPrecedence { get { return state.ContainsKey("localization_packed_precedence") && state["localization_packed_precedence"] is bool && (bool)state["localization_packed_precedence"]; } }
        const string PackedPrecedenceNote = " Packed string-table precedence was used as a runtime-unqualified model (selections are gap rows, not engine-verified).";
        // Independent of string-table precedence; only true is stored, and resume uses this frozen choice.
        public bool LocalizationPackedInterface { get { return state.ContainsKey("localization_packed_interface") && state["localization_packed_interface"] is bool && (bool)state["localization_packed_interface"]; } }
        const string PackedInterfaceNote = " Packed translation files were resolved by the runtime-unqualified archive precedence model and translated as loose overlays above the archive; not engine-verified.";
        public string LocalizationEncoding { get { return GetString(state, "localization_encoding"); } }
        // Optional explicit static font-coverage selection (a small JSON file), frozen with the localization rules before any stage starts.
        // Absent in older run states, which stay as they were; a run that froze one cannot silently drop it (digest without path, or a manifest
        // without its block, stops the run). Static code-table membership of the selected aliases only: never a font choice or acceptance.
        public string FontSelection { get { return GetString(state, "localization_font_selection"); } }
        bool FontSelectionFrozen { get { return state.ContainsKey("localization_font_frozen") && object.Equals(state["localization_font_frozen"], true); } }
        string FrozenFontSelectionSha { get { return GetString(state, "localization_font_selection_sha256"); } }
        const string FontScopeNote = " Font coverage is static code-table membership of the explicitly selected aliases only (a conditional config selection, not glyph shapes, rendering, the game's real font selection, text-to-alias mapping or full-language coverage); no font was acquired, changed or installed.";
        static readonly string[] FontFalseFlags = { "activated", "runtime_ready", "accepted", "authorizes_install", "authorizes_admission",
            "game_font_selection_verified", "glyph_shapes_verified", "rendering_verified", "text_to_alias_mapping_known", "linguistic_review", "full_language_coverage" };
        // Explicit opt-in to the allowlisted inline text fields of non-localized plugins, written as same-name private plugin overlays.
        // A separate run from the string-table option; absent in older run states.
        public bool LocalizationInline { get { return state.ContainsKey("localization_inline") && object.Equals(state["localization_inline"], true); } }
        // The frozen explicit plugin selection of an inline run: the canonical (lowercase, ordinal-sorted) names, or empty = every eligible plugin.
        // Only a positive selection exists in the state at all (schema v2 with its frozen marker and digest, see ValidateBindings); a malformed
        // value throws instead of reading as "all". It never follows the current UI text: resume uses this saved list.
        List<string> InlineSelection
        {
            get
            {
                List<string> names = new List<string>();
                object raw;
                if (!state.TryGetValue("localization_inline_plugins", out raw)) return names;
                List<object> list = AsList(raw);
                if (list == null || list.Count > InlineSelectionMax) throw new InvalidOperationException("The frozen inline-plugin selection is not a bounded list.");
                foreach (object item in list)
                {
                    if (!(item is string)) throw new InvalidOperationException("The frozen inline-plugin selection holds a non-string entry.");
                    names.Add((string)item);
                }
                return names;
            }
        }
        string InlineSelectionNote
        {
            get
            {
                int count = state.ContainsKey("localization_inline_plugins") ? InlineSelection.Count : 0;
                return count == 0 ? "" : " Explicit plugin selection (" + count + "): every unselected plugin was neither read nor translated (a deliberate partial-language run; the 10,000-row cap still applies and nothing here is full-list coverage or acceptance).";
            }
        }
        // The text field of the UI: one plugin file name per line. Genuinely empty lines and line-edge whitespace are ignored; every other entry
        // is kept so the canonical check refuses it instead of silently dropping it. Bounded before the text is split into a list.
        public static List<string> ParseInlinePluginLines(string text)
        {
            List<string> names = new List<string>();
            if (string.IsNullOrEmpty(text)) return names;
            if (text.Length > InlineSelectionTextMax) throw new InvalidOperationException("The inline plugin list is too long (at most " + InlineSelectionMax + " names, one per line).");
            int lines = 1;
            foreach (char c in text) if (c == '\n') lines++;
            if (lines > InlineSelectionLinesMax) throw new InvalidOperationException("The inline plugin list has too many lines.");
            foreach (string raw in text.Split('\n'))
            {
                string line = raw.Trim();
                if (line.Length == 0) continue;
                names.Add(line);
                if (names.Count > InlineSelectionMax) throw new InvalidOperationException("At most " + InlineSelectionMax + " plugins can be selected.");
            }
            return names;
        }
        // The canonical form of an explicit selection, or a refusal; the same rules as tools/trial_localization.py inline_selection, ASCII only on
        // purpose so both runtimes agree on name equivalence: 1-128 distinct plain .esm/.esp/.esl file names of 1-255 printable ASCII characters,
        // no Windows-invalid character, separator, leading dot, trailing dot or space, outer space or reserved device name; duplicates compare
        // case-insensitively and are refused, never merged. Output: lowercase, ordinal order.
        public static List<string> CanonicalInlinePlugins(IList<string> names)
        {
            if (names == null || names.Count < 1 || names.Count > InlineSelectionMax)
                throw new InvalidOperationException("An inline plugin selection is a list of 1 to " + InlineSelectionMax + " plugin file names.");
            List<string> result = new List<string>(); HashSet<string> seen = new HashSet<string>(StringComparer.Ordinal);
            foreach (string name in names)
            {
                if (!IsSelectablePluginName(name))
                    throw new InvalidOperationException("A selected plugin must be a plain ASCII .esm/.esp/.esl file name of at most " + InlineSelectionNameMax + " characters, not a path, device name or name with an unsafe character: " + (name == null ? "(none)" : Clip(name)));
                string lower = name.ToLowerInvariant();
                if (!seen.Add(lower)) throw new InvalidOperationException("A plugin is selected more than once (names compare case-insensitively): " + lower);
                result.Add(lower);
            }
            result.Sort(string.CompareOrdinal);
            return result;
        }
        static bool IsSelectablePluginName(string name)
        {
            if (name == null || name.Length < 5 || name.Length > InlineSelectionNameMax || name != name.Trim() || name[0] == '.' || name[name.Length - 1] == '.') return false;
            foreach (char c in name)
                if (c < ' ' || c > '~' || "<>:\"/\\|?*".IndexOf(c) >= 0) return false;
            string lower = name.ToLowerInvariant();
            if (!lower.EndsWith(".esp", StringComparison.Ordinal) && !lower.EndsWith(".esm", StringComparison.Ordinal) && !lower.EndsWith(".esl", StringComparison.Ordinal))
                return false;
            int dot = lower.IndexOf('.');
            string stem = (dot < 0 ? lower : lower.Substring(0, dot)).TrimEnd(' ');
            if (stem == "con" || stem == "prn" || stem == "aux" || stem == "nul" || stem == "conin$" || stem == "conout$") return false;
            if (stem.Length == 4 && (stem.StartsWith("com", StringComparison.Ordinal) || stem.StartsWith("lpt", StringComparison.Ordinal)) && stem[3] >= '0' && stem[3] <= '9') return false;
            return true;
        }
        static string InlineSelectionDigest(IList<string> canonical)
        {
            using (SHA256 sha = SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(Encoding.UTF8.GetBytes("modops.launcher-inline-plugins.v1\n" + string.Join("\n", new List<string>(canonical).ToArray()) + "\n"))).Replace("-", "").ToLowerInvariant();
        }
        static bool AllowedEncoding(string value) { return value == "utf-8" || value == "windows-1252"; }
        string LocalizationQueueSchema { get { return LocalizationInline ? "modops.trial-localization-queue.v3" : LocalizationBinary ? "modops.trial-localization-queue.v2" : LocalizationPackedInterface ? "modops.trial-localization-queue.v4" : "modops.trial-localization-queue.v1"; } }
        string LocalizationArtifactSchema { get { return LocalizationInline ? "modops.trial-localization-artifact.v3" : LocalizationBinary ? "modops.trial-localization-artifact.v2" : LocalizationPackedInterface ? "modops.trial-localization-artifact.v4" : "modops.trial-localization-artifact.v1"; } }
        string NextAfterAudit { get { return LocalizationRules.Length != 0 ? "localization-export" : "complete"; } }

        public void ConfigureLocalization(string rulesFile)
        {
            ConfigureLocalization(rulesFile, false, "");
        }

        public void ConfigureLocalization(string rulesFile, bool binaryStrings, string sourceEncoding)
        {
            ConfigureLocalization(rulesFile, binaryStrings, false, sourceEncoding);
        }

        public void ConfigureLocalization(string rulesFile, bool binaryStrings, bool inlinePlugins, string sourceEncoding)
        {
            ConfigureLocalization(rulesFile, binaryStrings, inlinePlugins, sourceEncoding, "");
        }

        public void ConfigureLocalization(string rulesFile, bool binaryStrings, bool inlinePlugins, string sourceEncoding, string fontSelectionFile)
        {
            ConfigureLocalization(rulesFile, binaryStrings, inlinePlugins, sourceEncoding, fontSelectionFile, null, false);
        }

        // inlineSelection: null or empty = every eligible plugin (the unchanged schema v1 state without any selector field); a nonempty list is
        // validated and frozen in canonical form together with schema v2, its marker and its digest, and needs the inline option. Every call
        // rewrites the whole applicable selector state, so a deliberate reconfiguration before the first stage never keeps a stale selector.
        public void ConfigureLocalization(string rulesFile, bool binaryStrings, bool inlinePlugins, string sourceEncoding, string fontSelectionFile,
                                          IList<string> inlineSelection, bool packedPrecedence = false, bool packedInterface = false)
        {
            if (Phase != "hardware" || active != null || Convert.ToInt32(state["attempt"]) != 0)
                throw new InvalidOperationException("Localization options must be frozen before any stage starts.");
            List<string> selection = null;
            if (inlineSelection != null && inlineSelection.Count != 0)
            {
                if (!inlinePlugins) throw new InvalidOperationException("An inline plugin selection needs the inline-plugin localization option.");
                selection = CanonicalInlinePlugins(inlineSelection);
            }
            string path = NormalizeOptional(rulesFile);
            if (path.Length != 0) CheckPlainFile(path, "localization rules");
            string encoding = sourceEncoding == null ? "" : sourceEncoding.Trim();
            if (binaryStrings && inlinePlugins)
                throw new InvalidOperationException("String-table and inline-plugin localization are separate runs; choose one.");
            if (binaryStrings || inlinePlugins)
            {
                if (path.Length == 0) throw new InvalidOperationException((inlinePlugins ? "Inline-plugin" : "String-table") + " localization needs localization rules.");
                if (!AllowedEncoding(encoding))
                    throw new InvalidOperationException("Choose the explicit encoding of the English source text (utf-8 or windows-1252); none is guessed.");
            }
            else if (encoding.Length != 0)
                throw new InvalidOperationException("A source encoding is only valid together with string-table or inline-plugin localization.");
            if (packedPrecedence && !binaryStrings)
                throw new InvalidOperationException("Packed precedence is only valid together with string-table localization.");
            if (packedInterface && path.Length == 0)
                throw new InvalidOperationException("Packed Interface translation needs localization rules.");
            state["localization_rules"] = path; state["localization_rules_sha256"] = path.Length == 0 ? "" : HashFile(path);
            state["localization_binary"] = binaryStrings; state["localization_inline"] = inlinePlugins;
            state["localization_encoding"] = binaryStrings || inlinePlugins ? encoding : "";
            if (packedPrecedence) state["localization_packed_precedence"] = true;
            else state.Remove("localization_packed_precedence");
            if (packedInterface) state["localization_packed_interface"] = true;
            else state.Remove("localization_packed_interface");
            // The optional font selection is decided here, once: a path and its digest, or both empty. Frozen with the rules, never defaulted.
            string font = NormalizeOptional(fontSelectionFile);
            if (font.Length != 0)
            {
                if (path.Length == 0) throw new InvalidOperationException("A font selection needs localization rules.");
                CheckArtifactDirectory(Path.GetDirectoryName(font)); CheckPlainFile(font, "font selection");
                if (new FileInfo(font).Length > 64L * 1024) throw new InvalidOperationException("Font selection exceeds its 64 KiB bound.");
                RejectOverlap(runDir, font, "font selection"); RejectOverlap(targetMo2, font, "MO2 target");
                if (gameData.Length != 0) RejectOverlap(gameData, font, "game-data root");
                if (SamePath(font, path) || SamePath(font, candidates) || SamePath(font, request))
                    throw new InvalidOperationException("The font selection must be its own file, not another frozen input.");
            }
            state["localization_font_selection"] = font; state["localization_font_selection_sha256"] = font.Length == 0 ? "" : HashFile(font);
            state["localization_font_frozen"] = true;
            foreach (string key in InlineSelectionKeys) state.Remove(key);
            state["schema"] = BaseSchema(selection != null);
            if (selection != null)
            {
                state["localization_inline_plugins"] = new List<object>(selection.ToArray());
                state["localization_inline_plugins_frozen"] = true;
                state["localization_inline_plugins_sha256"] = InlineSelectionDigest(selection);
            }
            Save();
        }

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
            RefuseAutomatedCatalogueOrPlan(Json.ReadObject(cat));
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
            string root = Path.Combine(parent, Guid.NewGuid().ToString("N"));
            RejectOutputOverlap(root, target, game, cat, req, local);
            Directory.CreateDirectory(parent);
            RejectReparse(evidence); RejectReparse(parent);
            if (Directory.Exists(root) || File.Exists(root)) throw new IOException("Fresh run identifier unexpectedly already exists.");
            Directory.CreateDirectory(root); // GUID + create-new check: prior run evidence is never resumed or overwritten.
            RejectReparse(root);
            Dictionary<string, object> data = new Dictionary<string, object> {
                { "schema", Schema }, { "phase", "hardware" }, { "last_message", "New run created; no stage has run." },
                { "target_mo2", target }, { "game_data", game }, { "candidates", cat }, { "request", req }, { "trial", label },
                { "local_dir", local }, { "candidates_sha256", HashFile(cat) }, { "request_sha256", HashFile(req) },
                { "attempt", 0 }, { "reports", new List<object>() }, { "plan_path", "" }, { "plan_sha256", "" },
                { "hardware_path", "" }, { "hardware_sha256", "" }, { "manifest_path", "" }, { "manifest_sha256", "" },
                { "receipt_path", "" }, { "receipt_sha256", "" }, { "active", new Dictionary<string, object>() },
                { "runtime_qualified", false }, { "fully_automated", false }
            };
            NewModlistRun run = new NewModlistRun(root, target, game, cat, req, label, local, data);
            run.Save(); return run;
        }

        public static NewModlistRun CreateLifecycle(string targetMo2, string gameData, string beforeCatalogue,
            string afterCatalogue, string lifecycleRequest, string plannerTemplate, string trial, string localDir)
        {
            string before = Path.GetFullPath(Need(beforeCatalogue, "before catalogue"));
            string lifecycle = Path.GetFullPath(Need(lifecycleRequest, "lifecycle request"));
            CheckPlainFile(before, "before catalogue"); CheckPlainFile(lifecycle, "lifecycle request");
            string beforeHash = HashFile(before), lifecycleHash = HashFile(lifecycle);
            NewModlistRun run = Create(targetMo2, gameData, afterCatalogue, plannerTemplate, trial, localDir);
            run.state["lifecycle_before"] = before; run.state["lifecycle_before_sha256"] = beforeHash;
            run.state["lifecycle_request"] = lifecycle; run.state["lifecycle_request_sha256"] = lifecycleHash;
            run.state["last_message"] = "New-game lifecycle trial created. Original profiles, mods and saves will not be replaced.";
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
            if (d != null && (GetString(d, "schema") == SchemaRemovedGameData || GetString(d, "schema") == SchemaRemovedPackedGameData))
                throw new InvalidOperationException("This run froze the game-Data provider of the removed input materializer; this launcher no longer has that stage and does not resume it.");
            if (d == null || (GetString(d, "schema") != Schema && GetString(d, "schema") != SchemaSelected &&
                GetString(d, "schema") != SchemaPacked && GetString(d, "schema") != SchemaPackedInterface)) { throw new InvalidOperationException("Not a supported launcher new-list state file."); }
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
            string candidates = PlannerCandidates; // Backend stages use the bound isolated catalogue when present.
            switch (Phase)
            {
                case "hardware":
                    command = "hardware"; artifact = Path.Combine(artifactsDir, stem + "-hardware.json");
                    args.Add("--json"); args.Add(artifact); break;
                case "lifecycle":
                    if (LifecycleRequest.Length == 0) throw new InvalidOperationException("No frozen lifecycle request.");
                    command = "prepare-lifecycle-trial"; artifact = Path.Combine(artifactsDir, stem + "-trial-request.json");
                    args.Add("--before"); args.Add(GetString(state, "lifecycle_before")); args.Add("--after"); args.Add(this.candidates);
                    args.Add("--lifecycle-request"); args.Add(LifecycleRequest); args.Add("--request"); args.Add(request);
                    string isolatedCatalogue = Path.Combine(artifactsDir, stem + "-trial-candidates.json");
                    RejectAttemptOverwrite(report, isolatedCatalogue);
                    args.Add("--catalogue-out"); args.Add(isolatedCatalogue); args.Add("--namespace"); args.Add(Path.GetFileName(runDir));
                    args.Add("--out"); args.Add(artifact); args.Add("--target-mo2"); args.Add(targetMo2); break;
                case "plan":
                    command = "plan-new-modlist"; artifact = Path.Combine(artifactsDir, stem + "-plan.json");
                    args.Add("--candidates"); args.Add(candidates); args.Add("--request"); args.Add(PlannerRequest);
                    args.Add("--hardware"); args.Add(GetString(state, "hardware_path")); args.Add("--out"); args.Add(artifact);
                    args.Add("--target-mo2"); args.Add(targetMo2); break;
                case "acquire":
                    command = "acquire-new-modlist"; artifact = Path.Combine(artifactsDir, stem + "-acquisition.json");
                    args.Add("--plan"); args.Add(PlanPath); args.Add("--candidates"); args.Add(candidates); args.Add("--request"); args.Add(PlannerRequest);
                    args.Add("--hardware"); args.Add(GetString(state, "hardware_path")); args.Add("--target-mo2"); args.Add(targetMo2);
                    string cacheDir = Path.Combine(runDir, "cache"); Directory.CreateDirectory(cacheDir); RejectReparse(cacheDir);
                    args.Add("--cache"); args.Add(cacheDir); args.Add("--manifest"); args.Add(artifact);
                    if (localDir.Length != 0) { args.Add("--local"); args.Add(localDir); }
                    args.Add("--execute"); break;
                case "install":
                    command = "install-new-modlist";
                    args.Add("--manifest"); args.Add(GetString(state, "manifest_path")); args.Add("--plan"); args.Add(PlanPath);
                    args.Add("--candidates"); args.Add(candidates); args.Add("--request"); args.Add(PlannerRequest);
                    args.Add("--hardware"); args.Add(GetString(state, "hardware_path")); args.Add("--target-mo2"); args.Add(targetMo2);
                    args.Add("--trial"); args.Add(trial); args.Add("--execute"); break;
                case "audit":
                    command = "audit-new-trial"; args.Add("--target-mo2"); args.Add(targetMo2); args.Add("--receipt"); args.Add(ReceiptPath);
                    args.Add("--plan"); args.Add(PlanPath); args.Add("--candidates"); args.Add(candidates); args.Add("--record-overrides"); args.Add("--container-layer"); break;
                case "localization-export":
                case "localization-build":
                    if (LocalizationRules.Length == 0) throw new InvalidOperationException("No frozen localization rules.");
                    command = Phase == "localization-export" ? "export-trial-localization" : "build-trial-localization";
                    string localizationDir = Path.Combine(artifactsDir, stem + "-" + Phase);
                    artifact = Path.Combine(localizationDir, "manifest.json");
                    args.Add("--target-mo2"); args.Add(targetMo2); args.Add("--receipt"); args.Add(ReceiptPath);
                    args.Add("--candidates"); args.Add(candidates); args.Add("--plan"); args.Add(PlanPath);
                    args.Add("--translation-rules"); args.Add(LocalizationRules);
                    args.Add("--out-root"); args.Add(localizationDir); args.Add("--execute");
                    if (FontSelection.Length != 0) { args.Add("--font-selection"); args.Add(FontSelection); }  // the same frozen file for export and build
                    if (LocalizationBinary)
                    {
                        args.Add("--binary-strings"); args.Add("--string-source-encoding"); args.Add(LocalizationEncoding);
                        if (LocalizationPackedPrecedence) args.Add("--packed-precedence");
                        if (LocalizationPackedInterface) args.Add("--packed-interface");
                    }
                    else if (LocalizationInline)
                    {
                        args.Add("--inline-plugin-text"); args.Add("--string-source-encoding"); args.Add(LocalizationEncoding);
                        if (LocalizationPackedInterface) args.Add("--packed-interface");
                        // The frozen canonical selection (validated by ValidateBindings above) for export AND build; the `=` form keeps a name that
                        // begins with '-' from ever being read as another option.
                        foreach (string selected in InlineSelection) args.Add("--inline-plugin=" + selected);
                    }
                    else if (LocalizationPackedInterface) args.Add("--packed-interface");
                    if (Phase == "localization-build")
                    {
                        args.Add("--queue-root"); args.Add(Path.GetDirectoryName(GetString(state, "localization_queue_manifest_path")));
                        args.Add("--translated"); args.Add(GetString(state, "localization_translated_path"));
                        args.Add("--package");
                    }
                    break;
                case "localization-translate":
                    command = "zhtw-translate"; artifact = Path.Combine(artifactsDir, stem + "-translated.jsonl");
                    args.Add("--in"); args.Add(GetString(state, "localization_queue_path")); args.Add("--out"); args.Add(artifact);
                    args.Add("--translation-rules"); args.Add(LocalizationRules);
                    args.Add("--input-sha256"); args.Add(GetString(state, "localization_queue_sha256"));
                    args.Add("--rules-sha256"); args.Add(GetString(state, "localization_rules_sha256")); break;
                default: throw new InvalidOperationException("Unknown new-list phase: " + Phase);
            }
            RejectAttemptOverwrite(report, artifact);
            active = new NewModlistStep(command, BuildArguments(args), report, artifact, attempt);
            state["active"] = new Dictionary<string, object> { { "phase", Phase }, { "attempt", attempt }, { "report", report }, { "artifact", artifact } };
            try { Save(); }
            catch { active = null; throw; } // A second PrepareStep cannot reuse a step whose active record was never published.
            return active;
        }

        // Returns true only for a verified next stage. A retained unreviewed artifact never approves runtime or installation.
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
            if (completedPhase == "localization-build" && validReport && status == "NEEDS_HUMAN" && exitCode == 3)
            {
                try
                {
                    ValidateBindings(true);
                    Dictionary<string, object> manifest = AcceptArtifact(report, step.ArtifactPath,
                        LocalizationArtifactSchema, "localization_overlay_manifest_path", "localization_overlay_manifest_sha256");
                    ValidateLocalizationManifest(manifest, true);
                    string result = GetString(manifest, "status");
                    if (result != "BUILT_UNVERIFIED" && result != "NO_TEXT_WORK")
                        throw new InvalidOperationException("Localization producer did not finish its isolated artifact.");
                    if (GetString(manifest, "queue_manifest_sha256") != GetString(state, "localization_queue_manifest_sha256") ||
                        GetString(manifest, "translated_sha256") != GetString(state, "localization_translated_sha256"))
                        throw new InvalidOperationException("Localization artifact uses another queue or translation result.");
                    List<object> files = AsList(manifest.ContainsKey("files") ? manifest["files"] : null);
                    if (files == null || files.Count > 256) throw new InvalidOperationException("Localization artifact file list is invalid.");
                    List<object> bindings = new List<object>();
                    foreach (object item in files)
                    {
                        Dictionary<string, object> file = AsMap(item);
                        string rel = GetString(file, "path"), hash = GetString(file, "sha256");
                        string path = ArtifactMember(Path.GetDirectoryName(step.ArtifactPath), rel);
                        if (!rel.StartsWith("interface/translations/", StringComparison.OrdinalIgnoreCase) ||
                            !rel.EndsWith("_english.txt", StringComparison.OrdinalIgnoreCase))
                            throw new InvalidOperationException("Localization artifact is outside the loose translation-table scope.");
                        CheckReportedFile(report, path, hash);
                        bindings.Add(new Dictionary<string, object> { { "path", path }, { "sha256", hash } });
                    }
                    int binaryCount = 0;
                    List<object> binaryFiles = AsList(manifest.ContainsKey("binary_files") ? manifest["binary_files"] : null);
                    if (LocalizationBinary)
                    {
                        if (binaryFiles == null || binaryFiles.Count > 256) throw new InvalidOperationException("String-table artifact file list is invalid.");
                        foreach (object binaryItem in binaryFiles)
                        {
                            Dictionary<string, object> binaryFile = AsMap(binaryItem);
                            string binaryRel = GetString(binaryFile, "path"), binaryHash = GetString(binaryFile, "sha256");
                            if (!IsStringTablePath(binaryRel))
                                throw new InvalidOperationException("String-table artifact is outside the plugin string-table scope.");
                            string binaryPath = ArtifactMember(Path.GetDirectoryName(step.ArtifactPath), binaryRel);
                            CheckReportedFile(report, binaryPath, binaryHash);
                            bindings.Add(new Dictionary<string, object> { { "path", binaryPath }, { "sha256", binaryHash } });
                        }
                        binaryCount = binaryFiles.Count;
                    }
                    else if (manifest.ContainsKey("binary_files"))
                        throw new InvalidOperationException("Localization artifact carries string-table files this run did not select.");
                    int inlineCount = 0;
                    List<object> inlineFiles = AsList(manifest.ContainsKey("inline_files") ? manifest["inline_files"] : null);
                    if (LocalizationInline)
                    {
                        if (inlineFiles == null || inlineFiles.Count > 256) throw new InvalidOperationException("Inline-plugin artifact file list is invalid.");
                        HashSet<string> inlineNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                        foreach (object inlineItem in inlineFiles)
                        {
                            Dictionary<string, object> inlineFile = AsMap(inlineItem);
                            string inlineRel = GetString(inlineFile, "path"), inlineHash = GetString(inlineFile, "sha256");
                            if (!IsPluginFileName(inlineRel) || !inlineNames.Add(inlineRel))
                                throw new InvalidOperationException("Inline-plugin artifact is outside the same-name plugin overlay scope.");
                            string inlinePath = ArtifactMember(Path.GetDirectoryName(step.ArtifactPath), inlineRel);
                            CheckReportedFile(report, inlinePath, inlineHash);
                            bindings.Add(new Dictionary<string, object> { { "path", inlinePath }, { "sha256", inlineHash } });
                        }
                        inlineCount = inlineFiles.Count;
                    }
                    else if (manifest.ContainsKey("inline_files"))
                        throw new InvalidOperationException("Localization artifact carries inline-plugin files this run did not select.");
                    if (files.Count + binaryCount + inlineCount != 0)
                        RetainLocalizationPackage(report, manifest, Path.GetDirectoryName(step.ArtifactPath), bindings);
                    else
                    {
                        state["localization_package_catalogue_path"] = ""; state["localization_package_catalogue_sha256"] = "";
                    }
                    Dictionary<string, object> rulesSnapshot = AsMap(manifest.ContainsKey("translation_rules") ? manifest["translation_rules"] : null);
                    if (GetString(rulesSnapshot, "name") != "translation-rules.json" || GetString(rulesSnapshot, "sha256") != GetString(state, "localization_rules_sha256"))
                        throw new InvalidOperationException("Localization artifact lacks its frozen translation rules.");
                    string rulesPath = ArtifactMember(Path.GetDirectoryName(step.ArtifactPath), "translation-rules.json");
                    CheckReportedFile(report, rulesPath, GetString(rulesSnapshot, "sha256"));
                    bindings.Add(new Dictionary<string, object> { { "path", rulesPath }, { "sha256", GetString(rulesSnapshot, "sha256") } });
                    if (FontSelection.Length != 0)
                    {
                        string retainedFont = ArtifactMember(Path.GetDirectoryName(step.ArtifactPath), "font-selection.json");
                        CheckReportedFile(report, retainedFont, FrozenFontSelectionSha);
                        bindings.Add(new Dictionary<string, object> { { "path", retainedFont }, { "sha256", FrozenFontSelectionSha } });
                    }
                    state["localization_overlay_files"] = bindings;
                    state["last_message"] = (files.Count + binaryCount + inlineCount == 0 ? "No-table-work localization artifact retained: " :
                        "Isolated Traditional Chinese overlay and private package catalogue retained for review: ") + step.ArtifactPath +
                        ". Not installed or enabled; broader language coverage and runtime acceptance remain open. NEEDS_HUMAN." +
                        (FontSelection.Length != 0 ? FontScopeNote : "") + InlineSelectionNote +
                        (inlineCount != 0 ? " Inline-plugin overlays are same-name private plugin copies that this launcher does not install; " +
                            "whether the game renders their UTF-8 text is not established." : "") +
                        (LocalizationPackedPrecedence ? PackedPrecedenceNote : "") +
                        (LocalizationPackedInterface ? PackedInterfaceNote : "");
                }
                catch (Exception ex)
                {
                    state["localization_overlay_manifest_path"] = ""; state["localization_overlay_manifest_sha256"] = "";
                    state["localization_overlay_files"] = new List<object>();
                    state["localization_package_catalogue_path"] = ""; state["localization_package_catalogue_sha256"] = "";
                    state["last_message"] = "Localization artifact could not be retained: " + ex.Message + " " + Summarize(report);
                }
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
                ValidateBindings(true);
                if (completedPhase == "audit")
                {
                    Dictionary<string, object> audit = AsMap(report.ContainsKey("audit") ? report["audit"] : null);
                    if (audit == null || GetString(audit, "schema") != "modops.new-trial-audit.v1" || GetString(audit, "result") != "PASS")
                        throw new InvalidOperationException("Audit PASS lacks a matching successful audit section.");
                    Dictionary<string, object> auditedReceipt = AsMap(audit.ContainsKey("receipt") ? audit["receipt"] : null);
                    if (auditedReceipt == null || !SamePath(GetString(auditedReceipt, "path"), ReceiptPath) ||
                        GetString(auditedReceipt, "sha256") != GetString(state, "receipt_sha256"))
                        throw new InvalidOperationException("Audit section does not bind this run's install receipt.");
                    state["audit_report_path"] = step.ReportPath; state["audit_report_sha256"] = HashFile(step.ReportPath);
                    state["phase"] = NextAfterAudit;
                    if (Phase == "complete")
                    {
                        state["last_message"] = "Installation/audit pipeline finished. Localization and runtime qualification are still separate; full automation is NOT established.";
                        Save(); return false;
                    }
                }
                else if (completedPhase == "localization-export")
                {
                    Dictionary<string, object> manifest = AcceptArtifact(report, step.ArtifactPath,
                        LocalizationQueueSchema, "localization_queue_manifest_path", "localization_queue_manifest_sha256");
                    ValidateLocalizationManifest(manifest, false);
                    Dictionary<string, object> queue = AsMap(manifest.ContainsKey("queue") ? manifest["queue"] : null);
                    if (queue == null || GetString(queue, "name") != "queue.jsonl" || !queue.ContainsKey("rows"))
                        throw new InvalidOperationException("Localization exporter omitted the bounded queue description.");
                    int count = Convert.ToInt32(queue["rows"]);
                    if (count < 0 || count > 10000 || GetString(manifest, "status") != (count == 0 ? "NO_TEXT_WORK" : "QUEUE_READY"))
                        throw new InvalidOperationException("Localization queue row count/status disagree.");
                    string queuePath = Path.Combine(Path.GetDirectoryName(step.ArtifactPath), "queue.jsonl");
                    CheckReportedFile(report, queuePath, GetString(queue, "sha256"));
                    state["localization_queue_path"] = queuePath; state["localization_queue_sha256"] = GetString(queue, "sha256");
                    if (FontSelection.Length != 0)
                    {
                        string queueFont = ArtifactMember(Path.GetDirectoryName(step.ArtifactPath), "font-selection.json");
                        CheckReportedFile(report, queueFont, FrozenFontSelectionSha);
                        state["localization_font_queue_path"] = queueFont; state["localization_font_queue_sha256"] = FrozenFontSelectionSha;
                    }
                    state["phase"] = count == 0 ? "complete" : "localization-translate";
                    if (Phase == "complete")
                    {
                        state["last_message"] = "No permitted loose-table strings were queued. Rights/coverage gaps remain in the manifest; full localization/runtime acceptance is NOT established." + InlineSelectionNote +
                            (LocalizationPackedPrecedence ? PackedPrecedenceNote : "") +
                            (LocalizationPackedInterface ? PackedInterfaceNote : "");
                        Save(); return false;
                    }
                }
                else if (completedPhase == "localization-translate")
                {
                    string hash = ReportOutputHash(report, step.ArtifactPath);
                    CheckReportedFile(report, step.ArtifactPath, hash);
                    Dictionary<string, object> inputs = AsMap(report.ContainsKey("inputs") ? report["inputs"] : null);
                    if (inputs == null || !BoundInputMatches(inputs, GetString(state, "localization_queue_path"), GetString(state, "localization_queue_sha256")) ||
                        !BoundInputMatches(inputs, LocalizationRules, GetString(state, "localization_rules_sha256")))
                        throw new InvalidOperationException("Translation report is not bound to the frozen queue and rules.");
                    state["localization_translated_path"] = step.ArtifactPath; state["localization_translated_sha256"] = hash;
                    state["phase"] = "localization-build";
                }
                else if (completedPhase == "hardware") { AcceptArtifact(report, step.ArtifactPath, "modops.hardware.v1", "hardware_path", "hardware_sha256"); state["phase"] = LifecycleRequest.Length == 0 ? "plan" : "lifecycle"; }
                else if (completedPhase == "lifecycle")
                {
                    Dictionary<string, object> derived = AcceptArtifact(report, step.ArtifactPath,
                        "modops.new-modlist-request.v1", "derived_request_path", "derived_request_sha256");
                    Dictionary<string, object> preparation = AsMap(report.ContainsKey("lifecycle_trial") ? report["lifecycle_trial"] : null);
                    Dictionary<string, object> inputs = preparation == null ? null : AsMap(preparation.ContainsKey("inputs") ? preparation["inputs"] : null);
                    if (preparation == null || inputs == null || GetString(preparation, "schema") != "modops.lifecycle-trial-preparation.v1" ||
                        GetString(preparation, "scope") != "separate-new-game-trial")
                        throw new InvalidOperationException("Lifecycle preparation lacks a bounded new-game-trial section.");
                    Dictionary<string, string> expectedInputs = new Dictionary<string, string> {
                        { "before", GetString(state, "lifecycle_before_sha256") }, { "after", candidatesSha },
                        { "lifecycle_request", GetString(state, "lifecycle_request_sha256") }, { "request", requestSha }
                    };
                    foreach (KeyValuePair<string, string> expectedInput in expectedInputs)
                    {
                        Dictionary<string, object> binding = AsMap(inputs.ContainsKey(expectedInput.Key) ? inputs[expectedInput.Key] : null);
                        if (binding == null || GetString(binding, "sha256") != expectedInput.Value)
                            throw new InvalidOperationException("Lifecycle preparation input binding differs: " + expectedInput.Key);
                    }
                    string cataloguePath = Path.Combine(Path.GetDirectoryName(step.ArtifactPath), step.Attempt.ToString("D4") + "-trial-candidates.json");
                    AcceptArtifact(report, cataloguePath, "modops.new-modlist-candidates.v1", "derived_candidates_path", "derived_candidates_sha256");
                    Dictionary<string, object> namespaced = AsMap(preparation.ContainsKey("namespaced_catalogue") ? preparation["namespaced_catalogue"] : null);
                    Dictionary<string, object> catalogueBinding = namespaced == null ? null : AsMap(namespaced.ContainsKey("binding") ? namespaced["binding"] : null);
                    if (namespaced == null || catalogueBinding == null || GetString(namespaced, "namespace") != Path.GetFileName(runDir) ||
                        GetString(namespaced, "changes") != "folder-labels-only" ||
                        GetString(catalogueBinding, "sha256") != GetString(state, "derived_candidates_sha256"))
                        throw new InvalidOperationException("Isolated catalogue is not bound to this run namespace.");
                    foreach (string flag in new[] { "authorizes_live_replacement", "authorizes_install", "authorizes_save_migration" })
                        if (!preparation.ContainsKey(flag) || !object.Equals(preparation[flag], false))
                            throw new InvalidOperationException("Lifecycle request preparation cannot grant mutation permission.");
                    Dictionary<string, object> source = Json.ReadObject(LifecycleRequest);
                    List<object> desired = source == null ? null : AsList(source.ContainsKey("after_ids") ? source["after_ids"] : null);
                    List<object> exact = AsList(derived.ContainsKey("exact_selection") ? derived["exact_selection"] : null);
                    if (source == null || GetString(source, "save_policy") != "new-game" || desired == null || exact == null ||
                        exact.Count == 0 || desired.Count != exact.Count)
                        throw new InvalidOperationException("Derived request lacks the exact new-game selection.");
                    HashSet<string> ids = new HashSet<string>(StringComparer.Ordinal);
                    foreach (object item in desired) if (!(item is string) || !ids.Add((string)item))
                        throw new InvalidOperationException("Lifecycle desired ids are malformed or duplicate.");
                    foreach (object item in exact) if (!(item is string) || !ids.Remove((string)item))
                        throw new InvalidOperationException("Derived request changed the lifecycle desired selection.");
                    state["phase"] = "plan";
                }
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
            state["last_message"] = completedPhase + " passed report and artifact verification." +
                (completedPhase == "localization-export" && FontSelection.Length != 0 ? FontScopeNote : "") +
                (completedPhase == "localization-export" ? InlineSelectionNote : "") +
                (completedPhase == "localization-export" && LocalizationPackedPrecedence ? PackedPrecedenceNote : "") +
                (completedPhase == "localization-export" && LocalizationPackedInterface ? PackedInterfaceNote : "");
            Save(); return true;
        }

        static void RefuseAutomatedCatalogueOrPlan(Dictionary<string, object> document)
        {
            if (document != null && (GetString(document, "schema") == "modops.new-modlist-candidates.automated-policy.v1" ||
                (GetString(document, "schema") == "modops.new-modlist-plan.v1" && document.ContainsKey("review"))))
                throw new InvalidOperationException("Automated-policy catalogues/plans are not supported by this launcher.");
        }

        Dictionary<string, object> AcceptArtifact(Dictionary<string, object> report, string path, string schema, string pathKey, string hashKey)
        {
            string expectedHash = ReportOutputHash(report, path);
            if (expectedHash.Length != 64 || !IsLowerHex(expectedHash) || !File.Exists(path) || HashFile(path) != expectedHash)
                throw new InvalidOperationException("Stage report does not bind the expected output hash.");
            Dictionary<string, object> artifact = Json.ReadObject(path);
            if (artifact == null || GetString(artifact, "schema") != schema) throw new InvalidOperationException("Stage artifact has an unexpected schema.");
            RefuseAutomatedCatalogueOrPlan(artifact);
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

        // A run state written by a launcher that still had the native generation and admission track (or the input materializer and semantic
        // patch stages) carries their keys, phases and schemas. This launcher has no code for those stages, so such a state is refused whole:
        // a dropped option never silently widens or narrows a run. The empty values older launchers always wrote (false, "" or an empty list) pass.
        static readonly string[] RemovedStateKeys = { "prepare_inputs", "patch_rules", "patch_rules_sha256", "game_data_provider", "materializer_packed_inputs", "materialized_root" };
        static readonly string[] RemovedStatePrefixes = { "admission_", "native_", "semantic_", "materializer_" };
        static bool IsEmptyRemovedValue(object value)
        {
            if (value == null) return true;
            if (value is string) return ((string)value).Length == 0;
            if (value is bool) return !(bool)value;
            IList list = value as IList; if (list != null) return list.Count == 0;
            Dictionary<string, object> map = value as Dictionary<string, object>; if (map != null) return map.Count == 0;
            return false;
        }
        void RefuseRemovedTrackState()
        {
            string phase = Phase;
            if (phase == "admission" || phase == "materialize" || phase == "semantic" || phase.StartsWith("native-", StringComparison.Ordinal))
                throw new InvalidOperationException("This run stopped at a stage of the removed native generation and admission track; this launcher does not resume it.");
            string schema = GetString(state, "schema");
            if (schema == SchemaRemovedGameData || schema == SchemaRemovedPackedGameData)
                throw new InvalidOperationException("This run froze the game-Data provider of the removed input materializer; this launcher does not resume it.");
            foreach (KeyValuePair<string, object> item in state)
            {
                bool removed = Array.IndexOf(RemovedStateKeys, item.Key) >= 0;
                foreach (string prefix in RemovedStatePrefixes) if (item.Key.StartsWith(prefix, StringComparison.Ordinal)) removed = true;
                if (removed && !IsEmptyRemovedValue(item.Value))
                    throw new InvalidOperationException("The run state carries a setting of the removed native generation and admission track (" + item.Key + "); this launcher does not resume it.");
            }
        }

        void ValidateBindings(bool verifyArtifacts)
        {
            RefuseRemovedTrackState();
            if (!File.Exists(candidates) || HashFile(candidates) != candidatesSha) throw new InvalidOperationException("Candidate catalogue changed since this run was created.");
            if (!File.Exists(request) || HashFile(request) != requestSha) throw new InvalidOperationException("Request changed since this run was created.");
            CheckPlainFile(candidates, "candidate catalogue"); CheckPlainFile(request, "request");
            RefuseAutomatedCatalogueOrPlan(Json.ReadObject(candidates));
            if (LocalizationRules.Length != 0)
            {
                CheckPlainFile(LocalizationRules, "localization rules");
                if (HashFile(LocalizationRules) != GetString(state, "localization_rules_sha256"))
                    throw new InvalidOperationException("Frozen localization rules changed.");
            }
            else if (GetString(state, "localization_rules_sha256").Length != 0)
                throw new InvalidOperationException("Localization rules digest lacks its path.");
            if (FontSelection.Length != 0)
            {
                if (!FontSelectionFrozen || LocalizationRules.Length == 0 || FrozenFontSelectionSha.Length != 64 || !IsLowerHex(FrozenFontSelectionSha))
                    throw new InvalidOperationException("Frozen font selection options are invalid.");
                CheckArtifactDirectory(Path.GetDirectoryName(FontSelection)); CheckPlainFile(FontSelection, "font selection");
                if (new FileInfo(FontSelection).Length > 64L * 1024 || HashFile(FontSelection) != FrozenFontSelectionSha)
                    throw new InvalidOperationException("Frozen font selection changed.");
            }
            else if (FrozenFontSelectionSha.Length != 0 || GetString(state, "localization_font_queue_sha256").Length != 0 ||
                     (state.ContainsKey("localization_font_frozen") && !(state["localization_font_frozen"] is bool)))
                throw new InvalidOperationException("Font selection digest lacks its path; a frozen selection cannot be silently dropped.");
            if (LocalizationBinary && LocalizationInline)
                throw new InvalidOperationException("Frozen string-table and inline-plugin localization options exclude each other.");
            if (LocalizationBinary || LocalizationInline)
            {
                if (LocalizationRules.Length == 0 || !AllowedEncoding(LocalizationEncoding))
                    throw new InvalidOperationException("Frozen string-table or inline-plugin localization options are invalid.");
            }
            else if (LocalizationEncoding.Length != 0 || (state.ContainsKey("localization_binary") && !object.Equals(state["localization_binary"], false)) ||
                     (state.ContainsKey("localization_inline") && !object.Equals(state["localization_inline"], false)))
                throw new InvalidOperationException("Frozen string-table or inline-plugin localization options are inconsistent.");
            ValidateLocalizationPackedInterfaceState();
            ValidateV6State();
            ValidatePackedPrecedenceState();
            ValidateInlineSelectionState();
            if (GetString(state, "schema") != BaseSchema(state.ContainsKey("localization_inline_plugins")))
                throw new InvalidOperationException("The run schema does not match its frozen localization options.");
            if (LifecycleRequest.Length != 0)
            {
                CheckPlainFile(LifecycleRequest, "lifecycle request");
                string before = GetString(state, "lifecycle_before"); CheckPlainFile(before, "before catalogue");
                if (HashFile(LifecycleRequest) != GetString(state, "lifecycle_request_sha256") ||
                    HashFile(before) != GetString(state, "lifecycle_before_sha256"))
                    throw new InvalidOperationException("Frozen lifecycle inputs changed.");
                if (Phase != "hardware" && Phase != "lifecycle" &&
                    (GetString(state, "derived_request_path").Length == 0 || GetString(state, "derived_candidates_path").Length == 0))
                    throw new InvalidOperationException("Lifecycle run is missing its derived request or isolated catalogue.");
            }
            if (localDir.Length != 0 && !Directory.Exists(localDir)) throw new InvalidOperationException("Bound local downloads folder is missing.");
            if (verifyArtifacts)
            {
                VerifyBoundArtifact("hardware_path", "hardware_sha256"); VerifyBoundArtifact("plan_path", "plan_sha256");
                VerifyBoundArtifact("derived_request_path", "derived_request_sha256");
                VerifyBoundArtifact("derived_candidates_path", "derived_candidates_sha256");
                VerifyBoundArtifact("localization_queue_manifest_path", "localization_queue_manifest_sha256");
                VerifyBoundArtifact("localization_queue_path", "localization_queue_sha256");
                VerifyBoundArtifact("localization_font_queue_path", "localization_font_queue_sha256");
                VerifyBoundArtifact("localization_translated_path", "localization_translated_sha256");
                VerifyBoundArtifact("localization_overlay_manifest_path", "localization_overlay_manifest_sha256");
                VerifyBoundArtifact("localization_package_catalogue_path", "localization_package_catalogue_sha256");
                List<object> overlayFiles = AsList(state.ContainsKey("localization_overlay_files") ? state["localization_overlay_files"] : null);
                if (overlayFiles != null) foreach (object item in overlayFiles)
                {
                    Dictionary<string, object> file = AsMap(item);
                    string path = GetString(file, "path"), hash = GetString(file, "sha256");
                    CheckPlainFile(path, "bound localization overlay");
                    if (!IsWithin(runDir, path) || hash.Length != 64 || !IsLowerHex(hash) || HashFile(path) != hash)
                        throw new InvalidOperationException("A bound localization overlay file changed.");
                }
                VerifyBoundArtifact("manifest_path", "manifest_sha256"); VerifyBoundArtifact("receipt_path", "receipt_sha256");
                VerifyBoundArtifact("audit_report_path", "audit_report_sha256");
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
            if (pkey == "plan_path" || pkey == "derived_candidates_path") RefuseAutomatedCatalogueOrPlan(Json.ReadObject(p));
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
        // Schema v1 is the all-plugin state and must carry no selector field at all (a dropped, injected or stale selector never silently widens or
        // narrows the run); schema v2 is exactly a positive selection of an inline run: marker, canonical nonempty list and its digest. These are
        // consistency checks of this local state, not authentication against a party that rewrites the whole file.
        void ValidateInlineSelectionState()
        {
            bool any = false;
            foreach (string key in InlineSelectionKeys) if (state.ContainsKey(key)) any = true;
            string schema = GetString(state, "schema");
            if (!any)
            {
                if (schema != BaseSchema(false)) throw new InvalidOperationException("A selection-schema run state lost its frozen inline-plugin selection; it is not resumed as an all-plugin run.");
                return;
            }
            if (schema != BaseSchema(true) || !LocalizationInline || LocalizationBinary || LocalizationRules.Length == 0)
                throw new InvalidOperationException("An inline-plugin selection is recorded without the matching schema or inline-plugin localization.");
            foreach (string key in InlineSelectionKeys)
                if (!state.ContainsKey(key)) throw new InvalidOperationException("The frozen inline-plugin selection is incomplete.");
            if (!(state["localization_inline_plugins_frozen"] is bool) || !(bool)state["localization_inline_plugins_frozen"])
                throw new InvalidOperationException("The inline-plugin selection lacks its frozen marker.");
            List<string> stored = InlineSelection, canonical = CanonicalInlinePlugins(stored);
            if (stored.Count != canonical.Count)
                throw new InvalidOperationException("The frozen inline-plugin selection is empty or invalid.");
            for (int i = 0; i < stored.Count; i++)
                if (!string.Equals(stored[i], canonical[i], StringComparison.Ordinal))
                    throw new InvalidOperationException("The frozen inline-plugin selection is not in its canonical form.");
            if (GetString(state, "localization_inline_plugins_sha256") != InlineSelectionDigest(canonical))
                throw new InvalidOperationException("The frozen inline-plugin selection does not match its digest.");
        }
        void ValidateLocalizationPackedInterfaceState()
        {
            if (state.ContainsKey("localization_packed_interface") && !LocalizationPackedInterface)
                throw new InvalidOperationException("A frozen packed Interface translation option may only be present as boolean true.");
            if (LocalizationPackedInterface && LocalizationRules.Length == 0)
                throw new InvalidOperationException("Packed Interface translation requires a non-empty localization_rules string.");
        }
        void ValidateV6State()
        {
            if ((GetString(state, "schema") == SchemaPackedInterface) != LocalizationPackedInterface)
                throw new InvalidOperationException("The run schema and the frozen v6 packed Interface option disagree.");
        }
        void ValidatePackedPrecedenceState()
        {
            object raw;
            bool present = state.TryGetValue("localization_packed_precedence", out raw);
            if (present && !(raw is bool))
                throw new InvalidOperationException("The frozen packed-precedence option is not a boolean.");
            string schema = GetString(state, "schema");
            if (LocalizationPackedPrecedence)
            {
                if (!LocalizationBinary || !SchemaHasPackedLocalization(schema))
                    throw new InvalidOperationException("The packed-precedence option is recorded without its schema or without string-table localization.");
            }
            else if (SchemaHasPackedLocalization(schema))
                throw new InvalidOperationException("A packed-precedence run state lost its frozen packed-precedence option; it is not resumed in the other mode.");
            else if (present)
                throw new InvalidOperationException("A frozen packed-precedence option may only be present when true.");
        }
        void AddReportBinding(string path, string hash)
        {
            object raw; List<object> list = state.TryGetValue("reports", out raw) ? AsList(raw) : null;
            if (list == null) { list = new List<object>(); }
            state["reports"] = list;  // Json.ReadObject returns ArrayList after resume; keep every earlier binding.
            list.Add(new Dictionary<string, object> { { "path", path }, { "sha256", hash } });
        }
        void ValidateLocalizationManifest(Dictionary<string, object> manifest, bool artifact)
        {
            Dictionary<string, object> inputs = AsMap(manifest.ContainsKey("inputs") ? manifest["inputs"] : null);
            if (inputs == null || GetString(inputs, "receipt_sha256") != GetString(state, "receipt_sha256") ||
                GetString(inputs, "rules_sha256") != GetString(state, "localization_rules_sha256"))
                throw new InvalidOperationException("Localization artifact does not bind this trial and frozen rules.");
            foreach (string flag in new[] { "activated", "runtime_ready", "accepted" })
                if (!manifest.ContainsKey(flag) || !object.Equals(manifest[flag], false))
                    throw new InvalidOperationException("Localization artifact cannot claim activation or acceptance.");
            Dictionary<string, object> options = AsMap(manifest.ContainsKey("options") ? manifest["options"] : null);
            if (LocalizationInline)
            {
                // The closed options carry the frozen selection (if any) and packed-interface choice, with no extra keys.
                // A selected run carries the identical canonical list, element by element in order.
                List<string> frozenSelection = InlineSelection;
                if (options == null || options.Count != (frozenSelection.Count == 0 ? 2 : 3) + (LocalizationPackedInterface ? 1 : 0) || !options.ContainsKey("inline_plugin_text") ||
                    !object.Equals(options["inline_plugin_text"], true) || GetString(options, "string_source_encoding") != LocalizationEncoding ||
                    (LocalizationPackedInterface ? GetString(options, "packed_interface") != "skyrim-se-archive-precedence.v1" : options.ContainsKey("packed_interface")) ||
                    !InlineSelectionMatches(options, frozenSelection) ||
                    !manifest.ContainsKey("inline_sources") || !manifest.ContainsKey("inline_gaps") ||
                    manifest.ContainsKey("binary_sources") || manifest.ContainsKey("binary_containers") || manifest.ContainsKey("binary_gaps"))
                    throw new InvalidOperationException("Localization artifact does not carry this run's frozen inline-plugin options.");
            }
            else if (LocalizationBinary)
            {
                if (options == null || options.Count != 2 + (LocalizationPackedPrecedence ? 1 : 0) + (LocalizationPackedInterface ? 1 : 0) || !options.ContainsKey("binary_string_tables") ||
                    !object.Equals(options["binary_string_tables"], true) || GetString(options, "string_source_encoding") != LocalizationEncoding ||
                    (LocalizationPackedPrecedence ? GetString(options, "packed_precedence") != "skyrim-se-archive-precedence.v1" : options.ContainsKey("packed_precedence")) ||
                    (LocalizationPackedInterface ? GetString(options, "packed_interface") != "skyrim-se-archive-precedence.v1" : options.ContainsKey("packed_interface")) ||
                    !manifest.ContainsKey("binary_sources") || !manifest.ContainsKey("binary_containers") || !manifest.ContainsKey("binary_gaps") ||
                    manifest.ContainsKey("inline_sources") || manifest.ContainsKey("inline_gaps"))
                    throw new InvalidOperationException("Localization artifact does not carry this run's frozen string-table options.");
            }
            else if (LocalizationPackedInterface)
            {
                if (options == null || options.Count != 1 || GetString(options, "packed_interface") != "skyrim-se-archive-precedence.v1" ||
                    manifest.ContainsKey("binary_sources") || manifest.ContainsKey("binary_containers") || manifest.ContainsKey("binary_gaps") ||
                    manifest.ContainsKey("binary_files") || manifest.ContainsKey("inline_sources") || manifest.ContainsKey("inline_gaps") ||
                    manifest.ContainsKey("inline_files"))
                    throw new InvalidOperationException("Localization artifact does not carry this run's frozen loose-only packed-interface options.");
            }
            else if (manifest.ContainsKey("options") || manifest.ContainsKey("binary_sources") || manifest.ContainsKey("binary_containers") ||
                     manifest.ContainsKey("binary_gaps") || manifest.ContainsKey("inline_sources") || manifest.ContainsKey("inline_gaps"))
                throw new InvalidOperationException("Localization artifact carries string-table or inline-plugin fields this run did not select.");
            ValidateFontBlocks(manifest, inputs, artifact);
        }
        static bool InlineSelectionMatches(Dictionary<string, object> options, List<string> frozen)
        {
            if (frozen.Count == 0) return !options.ContainsKey("inline_plugins");
            if (!options.ContainsKey("inline_plugins")) return false;
            List<object> listed = AsList(options["inline_plugins"]);
            if (listed == null || listed.Count != frozen.Count) return false;
            for (int i = 0; i < frozen.Count; i++)
                if (!(listed[i] is string) || !string.Equals((string)listed[i], frozen[i], StringComparison.Ordinal)) return false;
            return true;
        }
        // The optional static font blocks of a queue or built-artifact manifest must be exactly this run's frozen selection, with every acceptance
        // flag false and the coverage results bound to one frozen observation; a run without a selection must find none of them.
        void ValidateFontBlocks(Dictionary<string, object> manifest, Dictionary<string, object> inputs, bool artifact)
        {
            bool present = manifest.ContainsKey("font_selection") || manifest.ContainsKey("font_source_coverage") || manifest.ContainsKey("font_target_coverage") ||
                           inputs.ContainsKey("font_selection_sha256") || inputs.ContainsKey("font_coverage_sha256");
            if (FontSelection.Length == 0)
            {
                if (present) throw new InvalidOperationException("Localization artifact carries font fields this run did not select.");
                return;
            }
            Dictionary<string, object> block = AsMap(manifest.ContainsKey("font_selection") ? manifest["font_selection"] : null);
            Dictionary<string, object> source = AsMap(manifest.ContainsKey("font_source_coverage") ? manifest["font_source_coverage"] : null);
            Dictionary<string, object> target = AsMap(manifest.ContainsKey("font_target_coverage") ? manifest["font_target_coverage"] : null);
            Dictionary<string, object> selection = block == null ? null : AsMap(block.ContainsKey("selection") ? block["selection"] : null);
            Dictionary<string, object> producer = block == null ? null : AsMap(block.ContainsKey("producer") ? block["producer"] : null);
            string frozen = FrozenFontSelectionSha, module = GetString(inputs, "font_coverage_sha256");
            if (block == null || source == null || selection == null || producer == null ||
                GetString(block, "schema") != "modops.font-coverage-selection.v1" || GetString(selection, "name") != "font-selection.json" ||
                GetString(selection, "sha256") != frozen || GetString(inputs, "font_selection_sha256") != frozen ||
                module.Length != 64 || !IsLowerHex(module) || GetString(producer, "sha256") != module)
                throw new InvalidOperationException("Localization artifact does not bind this run's frozen font selection and inspector.");
            RequireFontFlagsFalse(block, "Font selection block");
            string digest = GetString(source, "frozen_block_sha256");
            if (GetString(source, "schema") != "modops.font-coverage-result.v1" || GetString(source, "kind") != "SOURCE_ADVISORY" ||
                !source.ContainsKey("membership_only") || !object.Equals(source["membership_only"], true) || digest.Length != 64 || !IsLowerHex(digest) ||
                GetString(source, "selection_sha256") != frozen)
                throw new InvalidOperationException("Font source coverage is not this run's advisory membership result.");
            RequireFontFlagsFalse(source, "Font source coverage");
            if (artifact)
            {
                if (target == null || GetString(target, "schema") != "modops.font-coverage-result.v1" || GetString(target, "kind") != "BUILT_TARGET" ||
                    !target.ContainsKey("membership_only") || !object.Equals(target["membership_only"], true) ||
                    GetString(target, "frozen_block_sha256") != digest || GetString(target, "selection_sha256") != frozen)
                    throw new InvalidOperationException("Font target coverage is missing or does not bind the frozen font selection.");
                RequireFontFlagsFalse(target, "Font target coverage");
            }
            else if (target != null)
                throw new InvalidOperationException("A queue manifest cannot carry font target coverage.");
        }
        static void RequireFontFlagsFalse(Dictionary<string, object> holder, string what)
        {
            Dictionary<string, object> flags = holder == null ? null : AsMap(holder.ContainsKey("acceptance") ? holder["acceptance"] : null);
            if (flags == null || flags.Count != FontFalseFlags.Length) throw new InvalidOperationException(what + " lacks its closed acceptance flags.");
            foreach (string flag in FontFalseFlags)
                if (!flags.ContainsKey(flag) || !object.Equals(flags[flag], false))
                    throw new InvalidOperationException(what + " claims acceptance, selection or coverage it cannot establish.");
        }
        // One plain plugin file name (.esp/.esm/.esl) at the artifact root; the only member shape an inline-plugin overlay may name.
        static bool IsPluginFileName(string name)
        {
            if (name.Length == 0 || name.Length > 120 || name != name.Trim() || name.EndsWith(".", StringComparison.Ordinal) ||
                name.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 || name.IndexOfAny(new[] { '/', '\\', ':', '<', '>', '"', '|', '?', '*' }) >= 0)
                return false;
            string lower = name.ToLowerInvariant();
            return lower.EndsWith(".esp", StringComparison.Ordinal) || lower.EndsWith(".esm", StringComparison.Ordinal) || lower.EndsWith(".esl", StringComparison.Ordinal);
        }
        // Exactly Strings/<plugin>_english.<strings|dlstrings|ilstrings>; the only binary member shape a localization artifact may name.
        static bool IsStringTablePath(string relative)
        {
            string[] parts = relative.Split('/');
            if (parts.Length != 2 || !string.Equals(parts[0], "Strings", StringComparison.OrdinalIgnoreCase)) return false;
            string name = parts[1].ToLowerInvariant();
            int marker = name.LastIndexOf("_english.", StringComparison.Ordinal);
            if (marker <= 0) return false;
            string kind = name.Substring(marker + 9);
            return kind == "strings" || kind == "dlstrings" || kind == "ilstrings";
        }
        static void CheckArtifactDirectory(string path)
        {
            if (!Directory.Exists(path)) throw new InvalidOperationException("Artifact/source parent directory is missing.");
            for (DirectoryInfo d = new DirectoryInfo(path); d != null; d = d.Parent) RejectReparse(d.FullName);
        }

        void RetainLocalizationPackage(Dictionary<string, object> report, Dictionary<string, object> manifest,
            string root, List<object> bindings)
        {
            Dictionary<string, object> package = AsMap(manifest.ContainsKey("package") ? manifest["package"] : null);
            List<object> archives = package == null ? null : AsList(package.ContainsKey("archives") ? package["archives"] : null);
            Dictionary<string, object> catalogue = package == null ? null : AsMap(package.ContainsKey("catalogue") ? package["catalogue"] : null);
            if (package == null || archives == null || archives.Count == 0 || archives.Count > 256 || catalogue == null ||
                GetString(package, "qualification") != "unreviewed" || !package.ContainsKey("authorizes_install") ||
                !object.Equals(package["authorizes_install"], false) || GetString(catalogue, "name") != "unreviewed-candidates.json")
                throw new InvalidOperationException("Localization package lacks bounded, explicitly unreviewed archive/catalogue bindings.");
            HashSet<string> names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            HashSet<string> candidates = new HashSet<string>(StringComparer.Ordinal);
            Dictionary<string, Dictionary<string, object>> archiveByCandidate = new Dictionary<string, Dictionary<string, object>>(StringComparer.Ordinal);
            foreach (object item in archives)
            {
                Dictionary<string, object> archive = AsMap(item);
                string name = GetString(archive, "name"), digest = GetString(archive, "sha256"), candidate = GetString(archive, "candidate");
                string sourceArchive = GetString(archive, "source_archive_sha256");
                if (sourceArchive.Length != 64 || !IsLowerHex(sourceArchive) || !name.EndsWith(".zip", StringComparison.OrdinalIgnoreCase) || name.IndexOf('/') >= 0 || !names.Add(name) ||
                    candidate.Length == 0 || !candidates.Add(candidate) || GetString(archive, "source_candidate").Length == 0 ||
                    GetString(archive, "source_version").Length == 0)
                    throw new InvalidOperationException("Localization archive has missing provenance or a duplicate/unsafe identity.");
                string path = ArtifactMember(root, name);
                CheckReportedFile(report, path, digest);
                bindings.Add(new Dictionary<string, object> { { "path", path }, { "sha256", digest } });
                archiveByCandidate.Add(candidate, archive);
            }
            string cataloguePath = ArtifactMember(root, GetString(catalogue, "name")), catalogueHash = GetString(catalogue, "sha256");
            CheckReportedFile(report, cataloguePath, catalogueHash);
            Dictionary<string, object> document = Json.ReadObject(cataloguePath);
            Dictionary<string, object> header = document == null ? null : AsMap(document.ContainsKey("catalogue") ? document["catalogue"] : null);
            List<object> rows = document == null ? null : AsList(document.ContainsKey("candidates") ? document["candidates"] : null);
            if (document == null || GetString(document, "schema") != "modops.new-modlist-candidates.v1" || header == null ||
                GetString(header, "qualification") != "unreviewed" || rows == null || rows.Count != candidates.Count)
                throw new InvalidOperationException("Localization package catalogue does not match its archive set.");
            foreach (object row in rows)
            {
                Dictionary<string, object> candidate = AsMap(row);
                string id = GetString(candidate, "id");
                if (!candidates.Remove(id))
                    throw new InvalidOperationException("Localization package catalogue contains a foreign/duplicate candidate.");
                Dictionary<string, object> source = AsMap(candidate.ContainsKey("source") ? candidate["source"] : null);
                Dictionary<string, object> retrieval = source == null ? null : AsMap(source.ContainsKey("retrieval") ? source["retrieval"] : null);
                Dictionary<string, object> archive = archiveByCandidate[id];
                if (source == null || retrieval == null || GetString(retrieval, "route") != "manual" ||
                    GetString(source, "file_name") != GetString(archive, "name") || GetString(source, "sha256") != GetString(archive, "sha256"))
                    throw new InvalidOperationException("Localization catalogue source does not identify its private archive bytes.");
            }
            bindings.Add(new Dictionary<string, object> { { "path", cataloguePath }, { "sha256", catalogueHash } });
            state["localization_package_catalogue_path"] = cataloguePath; state["localization_package_catalogue_sha256"] = catalogueHash;
        }
        void CheckReportedFile(Dictionary<string, object> report, string path, string digest)
        {
            CheckPlainFile(path, "reported artifact");
            if (!IsWithin(runDir, path) || digest.Length != 64 || !IsLowerHex(digest) ||
                HashFile(path) != digest || ReportOutputHash(report, path) != digest)
                throw new InvalidOperationException("Reported artifact bytes/binding differ.");
        }
        static bool BoundInputMatches(Dictionary<string, object> inputs, string path, string digest)
        {
            foreach (KeyValuePair<string, object> item in inputs)
                if (SamePath(item.Key, path) && item.Value is string && (string)item.Value == digest) return true;
            return false;
        }
        static string ArtifactMember(string root, string relative)
        {
            if (relative.Length == 0 || Path.IsPathRooted(relative) || relative.IndexOf('\\') >= 0)
                throw new InvalidOperationException("Artifact member is not a safe relative path.");
            foreach (string part in relative.Split('/'))
                if (part.Length == 0 || part == "." || part == ".." || part.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
                    throw new InvalidOperationException("Artifact member contains an invalid component.");
            string path = Path.GetFullPath(Path.Combine(root, relative.Replace('/', Path.DirectorySeparatorChar)));
            if (!IsWithin(root, path)) throw new InvalidOperationException("Artifact member leaves its owned directory.");
            return path;
        }
        void Save()
        {
            Json.WriteObject(StatePath, state);
        }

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
