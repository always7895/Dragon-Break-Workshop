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
        // Written only by a run that froze the optional game-Data loose provider (a strict boolean, default off). An older launcher accepts only v1/v2 and so
        // refuses this state instead of resuming it without the option; this schema also carries any inline-plugin selection, whose own fields stay as they are.
        const string SchemaGameData = "modops.launcher-new-modlist.v3";
        // Packed precedence is frozen only with string tables: v4 without the game-Data provider, v5 with it. Older launchers refuse both.
        const string SchemaPacked = "modops.launcher-new-modlist.v4", SchemaPackedGameData = "modops.launcher-new-modlist.v5";
        // Umbrella schema for materializer packed inputs or packed Interface translations; other frozen options use their own keys.
        const string SchemaMaterializerPacked = "modops.launcher-new-modlist.v6";
        static readonly HashSet<string> GameDataSchemas = new HashSet<string>(StringComparer.Ordinal) { SchemaGameData, SchemaPackedGameData };
        static readonly HashSet<string> PackedSchemas = new HashSet<string>(StringComparer.Ordinal) { SchemaPacked, SchemaPackedGameData };
        const string MaterializerV1 = "modops.trial-winning-inputs.v1", MaterializerV2 = "modops.trial-winning-inputs.v2";
        const string MaterializerV3 = "modops.trial-winning-inputs.v3", MaterializerV4 = "modops.trial-winning-inputs.v4";
        static readonly string[] MaterializerPackedGaps = { "PACKED_INPUTS_MODELLED_UNQUALIFIED", "BASE_GAME_ARCHIVES_NOT_INVENTORIED",
            "ENGINE_ARCHIVE_INI_PRIORITY_MODELLED_NOT_VERIFIED", "GENERATOR_PACKED_READ_SEMANTICS_UNVERIFIED" };
        const string MaterializerPackedNote = " Trial-mod packed members are their own mod's content, resolved by the runtime-unqualified archive precedence model, not engine-verified; unknown members or unresolved ties refuse the run. Generation/native stages repeat the frozen packed-input option; no runtime or generation authority follows.";
        const int InlineSelectionMax = 128, InlineSelectionNameMax = 255, InlineSelectionTextMax = 40000, InlineSelectionLinesMax = 1024;
        static readonly string[] InlineSelectionKeys = { "localization_inline_plugins", "localization_inline_plugins_frozen", "localization_inline_plugins_sha256" };
        readonly string targetMo2, gameData, candidates, request, trial, localDir, runDir;
        readonly string candidatesSha, requestSha;
        readonly Dictionary<string, object> state;
        readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
        NewModlistStep active;
        // Nonserialized write seal (SealCompleted). It is never part of any state, so the serialized v1/v2/v3 bytes and their meaning stay exactly as they were.
        bool sealedCompleted;

        public string StatePath { get; private set; }
        public string Phase { get { return GetString(state, "phase"); } }
        public string LastMessage { get { return GetString(state, "last_message"); } }
        public string PlanPath { get { return GetString(state, "plan_path"); } }
        public string ReceiptPath { get { return GetString(state, "receipt_path"); } }
        // Lexical identity of this run, taken from names the run already holds: nothing is opened, hashed or listed. RunId is the run folder's own 32-hex name
        // (the existing identity an observation session may reuse, never a permission); TrialLabel is the frozen trial label; InstallId is the 12-hex folder
        // name of the retained receipt path (empty until an install receipt was retained, or when that path does not have the exact receipt shape).
        public string TrialLabel { get { return trial; } }
        public string RunId { get { return Path.GetFileName(runDir); } }
        public string InstallId
        {
            get
            {
                string receipt = ReceiptPath;
                if (receipt.Length == 0) return "";
                try
                {
                    string id = Path.GetFileName(Path.GetDirectoryName(receipt));
                    return id != null && id.Length == 12 && IsLowerHex(id) && SamePath(Path.GetFileName(receipt), "receipt.json") ? id : "";
                }
                catch (ArgumentException) { return ""; }
            }
        }
        public bool Sealed { get { return sealedCompleted; } }
        public bool CanResumeAcquisition { get { return Phase == "acquire" && active == null; } }
        public bool CanResumeCurrentStep { get { return Phase != "complete" && Phase != "blocked" && Phase != "native-await-review" && Phase != "native-await-invocation" && active == null; } }
        public bool PrepareInputs { get { return state.ContainsKey("prepare_inputs") && state["prepare_inputs"] is bool && (bool)state["prepare_inputs"]; } }
        // The frozen explicit opt-in to the game-Data loose provider (materializer receipt v2): only the plain loose files of the three scope folders below
        // the target's own gamePath Data folder, never archives, and every such row has UNKNOWN rights. Absent in older run states = false. A present value
        // that is not a real boolean stops the run (ValidateGameDataState); it never follows the current UI.
        public bool GameDataProvider { get { return state.ContainsKey("game_data_provider") && state["game_data_provider"] is bool && (bool)state["game_data_provider"]; } }
        // Only true is stored; absence means off. Resume never takes this choice from the current UI.
        public bool MaterializerPackedInputs { get { return state.ContainsKey("materializer_packed_inputs") && state["materializer_packed_inputs"] is bool && (bool)state["materializer_packed_inputs"]; } }
        bool SchemaHasGameData(string schema)
        { return GameDataSchemas.Contains(schema) || (schema == SchemaMaterializerPacked && GameDataProvider); }
        bool SchemaHasPackedLocalization(string schema)
        { return PackedSchemas.Contains(schema) || (schema == SchemaMaterializerPacked && LocalizationPackedPrecedence); }
        string BaseSchema(bool inlineSelected)
        { return MaterializerPackedInputs || LocalizationPackedInterface ? SchemaMaterializerPacked : LocalizationPackedPrecedence ? (GameDataProvider ? SchemaPackedGameData : SchemaPacked) : GameDataProvider ? SchemaGameData : inlineSelected ? SchemaSelected : Schema; }
        string ExpectedMaterializerSchema()
        { return MaterializerPackedInputs ? (GameDataProvider ? MaterializerV4 : MaterializerV3) : (GameDataProvider ? MaterializerV2 : MaterializerV1); }
        bool MatchesPackedMaterializerMode(object raw)
        {
            List<object> modes = AsList(raw);
            if (modes == null || modes.Count != (GameDataProvider ? 2 : 1)) return false;
            foreach (object mode in modes) if (!(mode is string)) return false;
            return (string)modes[modes.Count - 1] == "packed-inputs.v1" && (!GameDataProvider || (string)modes[0] == "game-data-provider.v2");
        }
        public string PatchRules { get { return GetString(state, "patch_rules"); } }
        public string LifecycleRequest { get { return GetString(state, "lifecycle_request"); } }
        public string AdmissionRoot { get { return GetString(state, "admission_source_root"); } }
        // The ADMITTED admission manifest the producing trial was installed from (a separate frozen input, never the review, the artifact
        // manifest or this run's own output); empty for the ordinary admission over a trial that holds no generated candidate.
        public string SourceAdmission { get { return GetString(state, "admission_parent_manifest"); } }
        // This run's own accepted admission manifest (the source admission of a later run over this run's trial); empty before acceptance.
        public string OwnAdmissionManifest { get { return GetString(state, "admission_manifest_path"); } }
        // Set when the accepted admission embeds earlier admissions and carries their exact packages (a continuation).
        public bool AdmissionContinued { get { return state.ContainsKey("admission_continuation") && object.Equals(state["admission_continuation"], true); } }
        // Every retained generated artifact folder of this run (native package, semantic patch, localization overlay), each once.
        public List<string> RetainedArtifactRoots()
        {
            List<string> roots = new List<string>();
            foreach (string key in new[] { "native_package_manifest_path", "semantic_manifest_path", "localization_overlay_manifest_path" })
            {
                string path = GetString(state, key);
                if (path.Length == 0) continue;
                string root = Path.GetDirectoryName(path);
                if (!roots.Exists(delegate(string known) { return SamePath(known, root); })) roots.Add(root);
            }
            return roots;
        }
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
        // Set when the accepted admission carries the inline-plugin intent: install-new-modlist and the audit must then be given it.
        public bool AdmissionInline { get { return state.ContainsKey("admission_inline_intent") && object.Equals(state["admission_inline_intent"], true); } }
        static bool AllowedEncoding(string value) { return value == "utf-8" || value == "windows-1252"; }
        string LocalizationQueueSchema { get { return LocalizationInline ? "modops.trial-localization-queue.v3" : LocalizationBinary ? "modops.trial-localization-queue.v2" : LocalizationPackedInterface ? "modops.trial-localization-queue.v4" : "modops.trial-localization-queue.v1"; } }
        string LocalizationArtifactSchema { get { return LocalizationInline ? "modops.trial-localization-artifact.v3" : LocalizationBinary ? "modops.trial-localization-artifact.v2" : LocalizationPackedInterface ? "modops.trial-localization-artifact.v4" : "modops.trial-localization-artifact.v1"; } }
        string NextAfterInputs { get { return NativeGenerationEnabled ? "native-tool" : NextAfterNative; } }
        string NextAfterNative { get { return LocalizationRules.Length != 0 ? "localization-export" : NextAfterLocalization; } }
        string NextAfterLocalization { get { return PatchRules.Length != 0 ? "semantic" : "complete"; } }

        public bool NativeGenerationEnabled { get { return state.ContainsKey("native_enabled") && object.Equals(state["native_enabled"], true); } }
        public bool AllowScopedContinuation { get { return NativeGenerationEnabled && state.ContainsKey("native_continue") && object.Equals(state["native_continue"], true); } }
        public string NativePackagePath { get { return GetString(state, "native_package_manifest_path"); } }
        // gx_longest_path output layout: 8 + 12 + 2 + 8 + 12 + 150 UTF-16 units.
        const int NativeReservedOutputUnits = 192;
        string NativeRoot(string part)
        {
            string root = GetString(state, "native_workspace");
            if (root.Length == 0) throw new InvalidOperationException("No short native workspace was frozen.");
            string leaf = part == "tool" ? "t" : part == "context" ? "c" : part == "execution" ? "e" : part == "package" ? "p" : "";
            if (leaf.Length == 0) throw new InvalidOperationException("Unknown native namespace.");
            return Path.Combine(root, leaf);
        }

        [System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode, SetLastError = true)]
        static extern bool CreateDirectoryW(string path, IntPtr securityAttributes);

        // Frozen before any stage starts, like the other options: a strict boolean, default off. True applies only to the input preparation that was already
        // chosen (it is never switched on here), rewrites the schema so an older launcher refuses the run, and grants no right and authorizes nothing: the
        // backend still refuses native execution while any external row exists. Every call rewrites the whole applicable state.
        public void ConfigureGameDataProvider(bool enabled)
        {
            if (Phase != "hardware" || active != null || Convert.ToInt32(state["attempt"]) != 0)
                throw new InvalidOperationException("The game-Data provider option must be frozen before any stage starts.");
            if (enabled && !PrepareInputs)
                throw new InvalidOperationException("The game-Data loose provider applies only to isolated input preparation; select input preparation first (it is never switched on here).");
            state["game_data_provider"] = enabled;
            state["schema"] = BaseSchema(state.ContainsKey("localization_inline_plugins"));
            Save();
        }

        public void ConfigureMaterializerPackedInputs(bool enabled)
        {
            if (Phase != "hardware" || active != null || Convert.ToInt32(state["attempt"]) != 0)
                throw new InvalidOperationException("The materializer packed-input option must be frozen before any stage starts.");
            if (enabled && !PrepareInputs)
                throw new InvalidOperationException("Materializer packed inputs apply only to isolated input preparation; select input preparation first (it is never switched on here).");
            if (enabled && !state.ContainsKey("game_data_provider"))
                throw new InvalidOperationException("Freeze the game-Data provider choice before enabling materializer packed inputs.");
            if (enabled) state["materializer_packed_inputs"] = true;
            else state.Remove("materializer_packed_inputs");
            state["schema"] = BaseSchema(state.ContainsKey("localization_inline_plugins"));
            Save();
        }

        public void ConfigureNativeGeneration(string baselineFile, string shortWorkspace = "")
        {
            if (Phase != "hardware" || active != null || Convert.ToInt32(state["attempt"]) != 0)
                throw new InvalidOperationException("Native options must be frozen before any stage starts.");
            string path = NormalizeOptional(baselineFile);
            state["native_enabled"] = path.Length != 0;
            state["pipeline_not_autorun"] = true;
            state["native_baseline_path"] = path;
            if (path.Length != 0)
            {
                RejectOverlap(runDir, path, "immutable formal baseline");
                CheckArtifactDirectory(Path.GetDirectoryName(path)); CheckPlainFile(path, "immutable formal baseline");
                if (new FileInfo(path).Length > 16L * 1024 * 1024) throw new InvalidOperationException("Formal baseline exceeds metadata bound.");
                state["native_baseline_sha256"] = HashFile(path);
                string workspace = NormalizeOptional(shortWorkspace);
                if (workspace.Length == 0)
                    workspace = Path.Combine(Places.Data, "g", Guid.NewGuid().ToString("N").Substring(0, 12));
                // The backend independently checks every recipe/source path. Reserve its
                // complete output suffix here, before staging or review; never relocate on failure.
                if (Path.Combine(workspace, "c").Length + NativeReservedOutputUnits > 259)
                    throw new InvalidOperationException("Choose an absent shorter native workspace; its context root plus the reserved output layout exceeds259 UTF-16 units.");
                RejectOutputOverlap(workspace, targetMo2, gameData, candidates, request, localDir);
                NativeRejectOverlap(workspace, targetMo2, "target MO2");
                if (gameData.Length != 0) NativeRejectOverlap(workspace, gameData, "game");
                NativeRejectOverlap(workspace, candidates, "catalogue"); NativeRejectOverlap(workspace, request, "request");
                if (localDir.Length != 0) NativeRejectOverlap(workspace, localDir, "local acquisitions");
                NativeRejectOverlap(workspace, runDir, "run evidence");
                NativeRejectOverlap(workspace, path, "formal baseline");
                if (PatchRules.Length != 0) NativeRejectOverlap(workspace, PatchRules, "patch rules");
                if (LocalizationRules.Length != 0) NativeRejectOverlap(workspace, LocalizationRules, "localization rules");
                if (FontSelection.Length != 0) NativeRejectOverlap(workspace, FontSelection, "font selection");
                if (AdmissionRoot.Length != 0) NativeRejectOverlap(workspace, AdmissionRoot, "frozen admission source");
                if (SourceAdmission.Length != 0) NativeRejectOverlap(workspace, Path.GetDirectoryName(SourceAdmission), "frozen source admission bundle");
                // Inspect the entire ancestry before even creating the default parent.
                RejectNativeProtectedAncestry(workspace);
                string parent = Path.GetDirectoryName(workspace);
                if (string.IsNullOrEmpty(shortWorkspace) || shortWorkspace.Trim().Length == 0)
                    foreach (string directory in new[] { Places.Data, parent })
                    {
                        if (!Directory.Exists(directory))
                        {
                            CheckArtifactDirectory(Path.GetDirectoryName(directory));
                            RejectNativeProtectedAncestry(directory);
                            if (!CreateDirectoryW(directory, IntPtr.Zero))
                                throw new System.ComponentModel.Win32Exception(System.Runtime.InteropServices.Marshal.GetLastWin32Error(), "Native parent creation refused.");
                        }
                        CheckArtifactDirectory(directory);
                    }
                CheckArtifactDirectory(parent);
                RejectNativeProtectedAncestry(workspace);
                if (!CreateDirectoryW(workspace, IntPtr.Zero))
                    throw new System.ComponentModel.Win32Exception(System.Runtime.InteropServices.Marshal.GetLastWin32Error(), "Native workspace must be exclusively new; no path is moved/retried.");
                CheckArtifactDirectory(workspace);
                string marker = Path.Combine(workspace, "owner.json");
                byte[] markerBytes = new UTF8Encoding(false).GetBytes(json.Serialize(new Dictionary<string, object> {
                    { "schema", "modops.launcher-native-workspace.v1" }, { "run_state", StatePath }, { "workspace", workspace }, { "pipeline_not_autorun", true } }) + "\n");
                using (FileStream stream = new FileStream(marker, FileMode.CreateNew, FileAccess.Write, FileShare.None, 4096, FileOptions.WriteThrough))
                { stream.Write(markerBytes, 0, markerBytes.Length); stream.Flush(true); }
                state["native_workspace"] = workspace; state["native_workspace_marker_sha256"] = HashFile(marker);
                state["prepare_inputs"] = true;
            }
            state["native_invocation_intent"] = false; state["native_continue"] = false;
            Save();
        }

        public void AttachNativeExecutionReview(string reviewFile)
        {
            if (!NativeGenerationEnabled || active != null || (Phase != "native-await-review" && Phase != "native-admit") ||
                (state.ContainsKey("native_invocation_intent") && object.Equals(state["native_invocation_intent"], true)))
                throw new InvalidOperationException("A review may be attached only before the one native invocation, at the review stop.");
            ValidateBindings(true);
            string path = Path.GetFullPath(Need(reviewFile, "real execution review"));
            RejectOverlap(path, StatePath, "run state");
            foreach (string folder in new[] { "reports", "winning-inputs" })
                RejectOverlap(path, Path.Combine(runDir, folder), "owned artifact/report namespace");
            RejectOverlap(path, GetString(state, "native_workspace"), "owned native workspace");
            CheckArtifactDirectory(Path.GetDirectoryName(path)); CheckPlainFile(path, "execution review");
            if (new FileInfo(path).Length > 16L * 1024 * 1024) throw new InvalidOperationException("Execution review exceeds metadata bound.");
            Dictionary<string, object> review = Json.ReadObject(path);
            Dictionary<string, object> bindings = review == null ? null : AsMap(review.ContainsKey("bindings") ? review["bindings"] : null);
            Dictionary<string, object> policy = bindings == null ? null : AsMap(bindings.ContainsKey("execution_policy") ? bindings["execution_policy"] : null);
            if (GetString(review, "schema") != "modops.generation-execution-review.v1" ||
                GetString(review, "scope") != "isolated-lexical-generator-candidate-only" ||
                !SamePath(GetString(policy, "execution_root"), NativeRoot("execution")))
                throw new InvalidOperationException("Review is not the distinct scope and destination described by this run.");
            state["native_review_path"] = path; state["native_review_sha256"] = HashFile(path);
            state["phase"] = "native-admit";
            state["last_message"] = "Real review bytes frozen. Backend admission must still verify every binding, evidence object, source right and protection fact.";
            Save();
        }

        public void RequestNativeInvocation()
        {
            if (!NativeGenerationEnabled || Phase != "native-await-invocation" || active != null ||
                (state.ContainsKey("native_invocation_intent") && object.Equals(state["native_invocation_intent"], true)))
                throw new InvalidOperationException("This run is not awaiting its one explicit reviewed invocation.");
            ValidateBindings(true);
            state["native_invocation_requested_utc"] = DateTimeOffset.UtcNow.ToString("o", System.Globalization.CultureInfo.InvariantCulture);
            state["phase"] = "native-execute";
            state["last_message"] = "One explicit scoped candidate invocation requested. Pipeline autorun remains prohibited; no runtime/output acceptance follows.";
            Save();
        }

        void ValidateNativeRunBindings()
        {
            if (!NativeGenerationEnabled) return;
            if (!state.ContainsKey("pipeline_not_autorun") || !object.Equals(state["pipeline_not_autorun"], true))
                throw new InvalidOperationException("Native pipeline autorun prohibition is missing or changed.");
            string workspace = GetString(state, "native_workspace");
            if (!Path.IsPathRooted(workspace) || NativeRoot("context").Length + NativeReservedOutputUnits > 259)
                throw new InvalidOperationException("Frozen native workspace is missing or exceeds the reserved path bound.");
            RejectOutputOverlap(workspace, targetMo2, gameData, candidates, request, localDir);
            NativeRejectOverlap(workspace, targetMo2, "target MO2");
            if (gameData.Length != 0) NativeRejectOverlap(workspace, gameData, "game");
            NativeRejectOverlap(workspace, candidates, "catalogue"); NativeRejectOverlap(workspace, request, "request");
            if (localDir.Length != 0) NativeRejectOverlap(workspace, localDir, "local acquisitions");
            NativeRejectOverlap(workspace, runDir, "run evidence");
            NativeRejectOverlap(workspace, GetString(state, "native_baseline_path"), "formal baseline");
            if (PatchRules.Length != 0) NativeRejectOverlap(workspace, PatchRules, "patch rules");
            if (LocalizationRules.Length != 0) NativeRejectOverlap(workspace, LocalizationRules, "localization rules");
            if (FontSelection.Length != 0) NativeRejectOverlap(workspace, FontSelection, "font selection");
            if (AdmissionRoot.Length != 0) NativeRejectOverlap(workspace, AdmissionRoot, "frozen admission source");
            if (SourceAdmission.Length != 0) NativeRejectOverlap(workspace, Path.GetDirectoryName(SourceAdmission), "frozen source admission bundle");
            CheckArtifactDirectory(workspace);
            RejectNativeProtectedAncestry(workspace);
            string markerPath = Path.Combine(workspace, "owner.json"); CheckPlainFile(markerPath, "native workspace owner");
            if (new FileInfo(markerPath).Length > 65536 || HashFile(markerPath) != GetString(state, "native_workspace_marker_sha256"))
                throw new InvalidOperationException("Native workspace ownership bytes changed.");
            Dictionary<string, object> marker = Json.ReadObject(markerPath);
            if (GetString(marker, "schema") != "modops.launcher-native-workspace.v1" || !SamePath(GetString(marker, "run_state"), StatePath) ||
                !SamePath(GetString(marker, "workspace"), workspace) || !marker.ContainsKey("pipeline_not_autorun") || !object.Equals(marker["pipeline_not_autorun"], true))
                throw new InvalidOperationException("Native workspace belongs to another run.");
            foreach (string key in new[] { "native_baseline", "native_review" })
            {
                string path = GetString(state, key + "_path");
                if (path.Length == 0)
                {
                    if (key == "native_baseline") throw new InvalidOperationException("Native run has no immutable formal baseline.");
                    continue;
                }
                CheckArtifactDirectory(Path.GetDirectoryName(path)); CheckPlainFile(path, key);
                if (new FileInfo(path).Length > 16L * 1024 * 1024 || HashFile(path) != GetString(state, key + "_sha256"))
                    throw new InvalidOperationException("Frozen native input changed: " + key);
            }
            foreach (string key in new[] { "native_description_report", "native_context_receipt", "native_execution_receipt", "native_package_manifest", "native_tool_receipt" })
            {
                string path = GetString(state, key + "_path");
                if (path.Length == 0) continue;
                string expectedRoot = key == "native_description_report" ? runDir : workspace;
                if (!IsWithin(expectedRoot, path)) throw new InvalidOperationException("Native evidence left its owning run/workspace.");
                CheckArtifactDirectory(Path.GetDirectoryName(path)); CheckPlainFile(path, key);
                if (new FileInfo(path).Length > 16L * 1024 * 1024 || HashFile(path) != GetString(state, key + "_sha256"))
                    throw new InvalidOperationException("Native stage evidence changed: " + key);
            }
        }

        Dictionary<string, object> PinNativeDocument(string path, string digest, string schema, string key)
        {
            if (!IsWithin(GetString(state, "native_workspace"), path) || digest.Length != 64 || !IsLowerHex(digest))
                throw new InvalidOperationException("Native stage lacks a bounded owned byte binding.");
            CheckArtifactDirectory(Path.GetDirectoryName(path)); CheckPlainFile(path, key);
            if (new FileInfo(path).Length > 16L * 1024 * 1024 || HashFile(path) != digest)
                throw new InvalidOperationException("Native stage document changed.");
            Dictionary<string, object> result = Json.ReadObject(path);
            if (GetString(result, "schema") != schema) throw new InvalidOperationException("Wrong native document schema.");
            state[key + "_path"] = path; state[key + "_sha256"] = digest;
            return result;
        }

        string NativeArguments(string command)
        {
            if (!NativeGenerationEnabled) throw new InvalidOperationException("Native stages were not selected for this run.");
            if (command == "ensure-pandora") return "--root " + Quote(NativeRoot("tool")) + " --execute";
            string text = "--target-mo2 " + Quote(targetMo2) + " --receipt " + Quote(ReceiptPath) + " --plan " + Quote(PlanPath) +
                " --candidates " + Quote(PlannerCandidates) + " --materialized-root " + Quote(GetString(state, "materialized_root")) +
                " --pandora-root " + Quote(NativeRoot("tool")) + " --gen-root " + Quote(NativeRoot("context"));
            if (AdmissionRoot.Length != 0) text += " --admission " + Quote(GetString(state, "admission_manifest_path"));
            if (GameDataProvider) text += " --game-data-provider";  // the same explicit source choices at every native stage
            if (MaterializerPackedInputs) text += " --packed-inputs";
            if (command == "prepare-generation-context") return text + " --execute";
            text += " --execution-root " + Quote(NativeRoot("execution")) + " --formal-baseline " + Quote(GetString(state, "native_baseline_path"));
            if (Phase == "native-review") return text + " --describe-admission";
            string review = GetString(state, "native_review_path");
            if (review.Length == 0) throw new InvalidOperationException("A real native review must be attached first.");
            text += " --execution-review " + Quote(review);
            if (Phase == "native-execute") text += " --execute";
            else if (Phase == "native-inspect") text += " --inspect-completed";
            else if (Phase == "native-package") text += " --package-root " + Quote(NativeRoot("package")) + " --execute";
            return text;
        }

        bool CompleteNativeStage(Dictionary<string, object> report, NewModlistStep step, string phase, int exitCode, string status, bool validReport)
        {
            try
            {
                ValidateBindings(true);
                if (!validReport) throw new InvalidOperationException("Missing/mismatched native stage report.");
                if (phase == "native-tool")
                {
                    Dictionary<string, object> tool = AsMap(report.ContainsKey("pandora") ? report["pandora"] : null);
                    if (exitCode != 0 || status != "PASS" || GetString(tool, "state") != "COMMITTED" || !SamePath(GetString(tool, "root"), NativeRoot("tool")))
                        throw new InvalidOperationException("Tool provisioning did not commit the exact private payload.");
                    PinNativeDocument(GetString(tool, "receipt"), GetString(tool, "receipt_sha256"), "modops.pandora-tool.v1", "native_tool_receipt");
                    state["phase"] = "native-context";
                }
                else if (phase == "native-context")
                {
                    Dictionary<string, object> context = AsMap(report.ContainsKey("generation") ? report["generation"] : null);
                    string gid = GetString(context, "gid");
                    if (exitCode != 0 || status != "PASS" || GetString(context, "state") != "READY" || gid.Length != 12 || !IsLowerHex(gid))
                        throw new InvalidOperationException("Native context is not committed/replay-verified.");
                    foreach (string flag in new[] { "executed", "generation_ready", "runtime_ready", "accepted", "authorizes_generation" })
                        if (!context.ContainsKey(flag) || !object.Equals(context[flag], false)) throw new InvalidOperationException("Context claimed execution/acceptance.");
                    Dictionary<string, object> contextDocument = PinNativeDocument(Path.Combine(NativeRoot("context"), ".state", gid, "context.json"), GetString(context, "receipt_sha256"),
                        "modops.generation-context.v1", "native_context_receipt");
                    Dictionary<string, object> contextSource = AsMap(contextDocument.ContainsKey("source") ? contextDocument["source"] : null);
                    if (contextSource == null || contextSource.ContainsKey("mode") != (GameDataProvider || MaterializerPackedInputs) ||
                        (MaterializerPackedInputs ? !MatchesPackedMaterializerMode(contextSource.ContainsKey("mode") ? contextSource["mode"] : null) :
                         (GameDataProvider && GetString(contextSource, "mode") != "game-data-provider.v2")))
                        throw new InvalidOperationException(MaterializerPackedInputs ?
                            "The native context does not carry the exact packed-input source mode list this run froze (v3/v4, provider before packed)." :
                            "The native context does not carry the source mode this run froze (game-Data provider v2 or the ordinary v1 source).");
                    state["native_gid"] = gid; state["phase"] = "native-review";
                }
                else if (phase == "native-package")
                {
                    Dictionary<string, object> package = AsMap(report.ContainsKey("native_artifact") ? report["native_artifact"] : null);
                    Dictionary<string, object> stamp = package == null ? null : AsMap(package.ContainsKey("manifest") ? package["manifest"] : null);
                    if (exitCode != 3 || status != "NEEDS_HUMAN" || GetString(package, "state") != "PACKAGED_UNVERIFIED" ||
                        !SamePath(GetString(package, "root"), NativeRoot("package")) || GetString(stamp, "name") != "manifest.json")
                        throw new InvalidOperationException("Native package is absent, retained or not explicitly unreviewed.");
                    Dictionary<string, object> manifest = PinNativeDocument(Path.Combine(NativeRoot("package"), "manifest.json"), GetString(stamp, "sha256"),
                        "modops.native-generation-artifact.v1", "native_package_manifest");
                    foreach (string flag in new[] { "format_qualified", "installed", "activated", "generation_ready", "runtime_ready", "accepted", "redistribution_authorized" })
                        if (!manifest.ContainsKey(flag) || !object.Equals(manifest[flag], false)) throw new InvalidOperationException("Native package claimed authority/readiness.");
                    if (GetString(manifest, "execution_receipt_sha256") != GetString(state, "native_execution_receipt_sha256"))
                        throw new InvalidOperationException("Native package belongs to another execution.");
                    state["phase"] = NextAfterNative; state["native_continue"] = true;
                }
                else
                {
                    Dictionary<string, object> execution = AsMap(report.ContainsKey("generation_execution") ? report["generation_execution"] : null);
                    if (execution == null) throw new InvalidOperationException("Native stage has no exact scope observation.");
                    foreach (string flag in new[] { "generation_ready", "runtime_ready", "accepted", "fully_automated" })
                        if (!execution.ContainsKey(flag) || !object.Equals(execution[flag], false)) throw new InvalidOperationException("Native stage claimed readiness/acceptance.");
                    if (phase == "native-review")
                    {
                        Dictionary<string, object> required = AsMap(execution.ContainsKey("required_bindings") ? execution["required_bindings"] : null);
                        Dictionary<string, object> policy = required == null ? null : AsMap(required.ContainsKey("execution_policy") ? required["execution_policy"] : null);
                        if (exitCode != 3 || status != "NEEDS_HUMAN" || GetString(execution, "state") != "REVIEW_REQUIRED" ||
                            GetString(execution, "scope") != "isolated-lexical-generator-candidate-only" ||
                            GetString(execution, "required_review_schema") != "modops.generation-execution-review.v1" ||
                            !SamePath(GetString(policy, "execution_root"), NativeRoot("execution")) ||
                            !execution.ContainsKey("executed") || !object.Equals(execution["executed"], false) ||
                            !execution.ContainsKey("authorizes_generation") || !object.Equals(execution["authorizes_generation"], false) ||
                            required.ContainsKey("source_mode") != (GameDataProvider || MaterializerPackedInputs) ||
                            required.ContainsKey("packed_inputs_sha256") != MaterializerPackedInputs ||
                            (MaterializerPackedInputs && (GetString(required, "packed_inputs_sha256").Length != 64 || !IsLowerHex(GetString(required, "packed_inputs_sha256")))))
                            throw new InvalidOperationException("Real review bindings were not described." + (GameDataProvider ?
                                " With the game-Data provider, any nonempty external row has unknown rights and holds native execution; no review, checkbox or approval changes that." : ""));
                        state["native_description_report_path"] = step.ReportPath; state["native_description_report_sha256"] = HashFile(step.ReportPath);
                        state["phase"] = "native-await-review";
                        state["last_message"] = "Stopped for a distinct real review of the described source/destination/bounds. No review or permission is fabricated: " + step.ReportPath;
                        Save(); return false;
                    }
                    if (phase == "native-admit")
                    {
                        if (exitCode != 0 || status != "SKIPPED" || GetString(execution, "state") != "SCOPED_INPUTS_BOUND" ||
                            GetString(execution, "review_sha256") != GetString(state, "native_review_sha256") ||
                            !execution.ContainsKey("executed") || !object.Equals(execution["executed"], false))
                            throw new InvalidOperationException("Read-only native admission did not bind the real review; no invocation was authorized by this coordinator.");
                        state["phase"] = "native-await-invocation";
                        state["last_message"] = "Scoped admission observed, not execution. pipeline_not_autorun remains true: use the separate one-invocation action to proceed.";
                        Save(); return false;
                    }
                    else
                    {
                        string expected = phase == "native-inspect" ? "REOBSERVED_UNVERIFIED" : "BUILT_UNVERIFIED";
                        string path = Path.Combine(NativeRoot("execution"), ".state", GetString(state, "native_gid"), "execution.json");
                        if (exitCode != 3 || status != "NEEDS_HUMAN" || GetString(execution, "state") != expected || !SamePath(GetString(execution, "receipt"), path))
                            throw new InvalidOperationException("Native candidate did not commit/reobserve; automatic retry is forbidden.");
                        Dictionary<string, object> receipt = PinNativeDocument(path, GetString(execution, "receipt_sha256"), "modops.generation-execution.v1", "native_execution_receipt");
                        Dictionary<string, object> review = AsMap(receipt.ContainsKey("review") ? receipt["review"] : null);
                        if (GetString(receipt, "state") != "BUILT_UNVERIFIED" || GetString(receipt, "scope") != "isolated-lexical-generator-candidate-only" ||
                            GetString(review, "sha256") != GetString(state, "native_review_sha256"))
                            throw new InvalidOperationException("Native candidate receipt lost its exact scoped review.");
                        foreach (string flag in new[] { "authorizes_generation", "generation_ready", "runtime_ready", "accepted", "fully_automated" })
                            if (!receipt.ContainsKey(flag) || !object.Equals(receipt[flag], false)) throw new InvalidOperationException("Native receipt claimed readiness/authority.");
                        state["phase"] = "native-package"; state["native_continue"] = true;
                    }
                }
                state["last_message"] = "Scoped native stage retained; no output installed or runtime accepted. Next: " + Phase + ". Native format/rights/admission and full game/VFS/runtime gates remain.";
                Save(); return Phase != "complete";
            }
            catch (Exception ex)
            {
                state["native_continue"] = false;
                state["phase"] = phase == "native-execute" || phase == "native-inspect" || phase == "native-package" ? "blocked" : phase;
                state["last_message"] = "Stopped at " + phase + ": " + ex.Message + " " + Summarize(report);
                Save(); return false;
            }
        }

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
                if (SamePath(font, path) || SamePath(font, candidates) || SamePath(font, request) || SamePath(font, PatchRules))
                    throw new InvalidOperationException("The font selection must be its own file, not another frozen input.");
            }
            state["localization_font_selection"] = font; state["localization_font_selection_sha256"] = font.Length == 0 ? "" : HashFile(font);
            state["localization_font_frozen"] = true;
            foreach (string key in InlineSelectionKeys) state.Remove(key);
            // An interface-only v6 save must already carry a provider choice; explicit configuration may overwrite it later.
            if (packedInterface && !state.ContainsKey("game_data_provider")) state["game_data_provider"] = false;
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
            return Create(targetMo2, gameData, candidates, request, trial, localDir, false);
        }

        public static NewModlistRun Create(string targetMo2, string gameData, string candidates, string request,
                                           string trial, string localDir, bool prepareInputs)
        {
            return Create(targetMo2, gameData, candidates, request, trial, localDir, prepareInputs, "");
        }

        public static NewModlistRun Create(string targetMo2, string gameData, string candidates, string request,
                                           string trial, string localDir, bool prepareInputs, string patchRules)
        { return Create(targetMo2, gameData, candidates, request, trial, localDir, prepareInputs, patchRules, new string[0]); }

        static NewModlistRun Create(string targetMo2, string gameData, string candidates, string request,
                                    string trial, string localDir, bool prepareInputs, string patchRules, string[] protectedInputRoots)
        {
            string rules = NormalizeOptional(patchRules);
            if (rules.Length != 0) CheckPlainFile(rules, "semantic patch rules");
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
            foreach (string protectedInputRoot in protectedInputRoots)
                if (protectedInputRoot.Length != 0) RejectOverlap(root, protectedInputRoot, "generated source artifact or source admission bundle");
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
                { "prepare_inputs", prepareInputs }, { "runtime_qualified", false }, { "fully_automated", false },
                { "patch_rules", rules }, { "patch_rules_sha256", rules.Length == 0 ? "" : HashFile(rules) }
            };
            NewModlistRun run = new NewModlistRun(root, target, game, cat, req, label, local, data);
            run.Save(); return run;
        }

        public static NewModlistRun CreateLifecycle(string targetMo2, string gameData, string beforeCatalogue,
            string afterCatalogue, string lifecycleRequest, string plannerTemplate, string trial, string localDir,
            bool prepareInputs, string patchRules)
        {
            string before = Path.GetFullPath(Need(beforeCatalogue, "before catalogue"));
            string lifecycle = Path.GetFullPath(Need(lifecycleRequest, "lifecycle request"));
            CheckPlainFile(before, "before catalogue"); CheckPlainFile(lifecycle, "lifecycle request");
            string beforeHash = HashFile(before), lifecycleHash = HashFile(lifecycle);
            NewModlistRun run = Create(targetMo2, gameData, afterCatalogue, plannerTemplate, trial, localDir, prepareInputs, patchRules);
            run.state["lifecycle_before"] = before; run.state["lifecycle_before_sha256"] = beforeHash;
            run.state["lifecycle_request"] = lifecycle; run.state["lifecycle_request_sha256"] = lifecycleHash;
            run.state["last_message"] = "New-game lifecycle trial created. Original profiles, mods and saves will not be replaced.";
            run.Save(); return run;
        }

        public static NewModlistRun CreateArtifactTrial(string targetMo2, string gameData, string candidates, string request,
            string receipt, string artifactRoot, string review, string trialLabel, string localDirectory, bool prepareInputs, string patchRules)
        { return CreateArtifactTrial(targetMo2, gameData, candidates, request, receipt, artifactRoot, review, "", trialLabel, localDirectory, prepareInputs, patchRules); }

        public static NewModlistRun CreateArtifactTrial(string targetMo2, string gameData, string candidates, string request,
            string receipt, string artifactRoot, string review, string sourceAdmission, string trialLabel, string localDirectory, bool prepareInputs, string patchRules)
        {
            receipt = Path.GetFullPath(receipt); review = Path.GetFullPath(review); artifactRoot = Path.GetFullPath(artifactRoot);
            CheckPlainFile(receipt, "producing receipt"); CheckPlainFile(review, "artifact review"); CheckArtifactDirectory(artifactRoot);
            string manifest = ArtifactMember(artifactRoot, "manifest.json"); CheckPlainFile(manifest, "generated manifest");
            foreach (string path in new[] { receipt, review, manifest }) if (new FileInfo(path).Length > 16L * 1024 * 1024)
                throw new InvalidOperationException("Artifact admission input exceeds16 MiB.");
            string receiptSha = HashFile(receipt), reviewSha = HashFile(review), manifestSha = HashFile(manifest);
            string parent = NormalizeOptional(sourceAdmission), parentRoot = "", parentSha = "";
            if (parent.Length != 0)
            {
                // The source admission is its own input: not the review, not the receipt, not the artifact manifest or its folder, and
                // its bundle (embedded admissions and retained packages) stays outside every folder this run will write.
                CheckPlainFile(parent, "source admission"); parentRoot = Path.GetDirectoryName(parent); CheckArtifactDirectory(parentRoot);
                if (new FileInfo(parent).Length > 16L * 1024 * 1024) throw new InvalidOperationException("Source admission exceeds16 MiB.");
                if (SamePath(parent, review) || SamePath(parent, receipt) || SamePath(parent, manifest) || SamePath(parent, candidates) || SamePath(parent, request) ||
                    IsWithin(parentRoot, artifactRoot) || IsWithin(artifactRoot, parentRoot) || IsWithin(parentRoot, review) || IsWithin(parentRoot, receipt))
                    throw new InvalidOperationException("The source admission must be a distinct file outside the artifact folder, the review and the receipt.");
                Dictionary<string, object> source = Json.ReadObject(parent);
                if (GetString(source, "schema") != "modops.generated-artifact-admission.v1" || GetString(source, "status") != "ADMITTED" ||
                    GetString(source, "scope") != "separate-new-game-trial")
                    throw new InvalidOperationException("The source admission is not an ADMITTED separate-trial admission manifest.");
                foreach (string flag in new[] { "activated", "runtime_ready", "accepted", "authorizes_install", "authorizes_live_replacement", "authorizes_save_migration", "review_assertions_authenticated" })
                    if (!source.ContainsKey(flag) || !object.Equals(source[flag], false))
                        throw new InvalidOperationException("The source admission claims authority it cannot have.");
                // The producing trial was planned from the source admission's own catalogue and request; a mismatch is stopped here, the
                // backend then proves the rest from the installed bytes.
                Dictionary<string, string> outputs = new Dictionary<string, string>(StringComparer.Ordinal);
                List<object> sourceFiles = AsList(source.ContainsKey("files") ? source["files"] : null);
                if (sourceFiles != null) foreach (object item in sourceFiles) outputs[GetString(AsMap(item), "name")] = GetString(AsMap(item), "sha256");
                string outCatalogue, outRequest;
                if (!outputs.TryGetValue("catalogue.json", out outCatalogue) || !outputs.TryGetValue("request.json", out outRequest) ||
                    outCatalogue != HashFile(Path.GetFullPath(Need(candidates, "candidate catalogue"))) || outRequest != HashFile(Path.GetFullPath(Need(request, "request"))))
                    throw new InvalidOperationException("The catalogue and request are not the source admission's own outputs (the producing trial's exact inputs).");
                parentSha = HashFile(parent);
            }
            NewModlistRun run = Create(targetMo2, gameData, candidates, request, trialLabel, localDirectory, prepareInputs, patchRules, new[] { artifactRoot, parentRoot });
            if (parent.Length != 0) { run.state["admission_parent_manifest"] = parent; run.state["admission_parent_manifest_sha256"] = parentSha; }
            run.state["admission_source_root"] = artifactRoot;
            run.state["admission_source_receipt"] = receipt; run.state["admission_source_receipt_sha256"] = receiptSha;
            run.state["admission_review"] = review; run.state["admission_review_sha256"] = reviewSha;
            run.state["admission_source_manifest_sha256"] = manifestSha;
            run.state["last_message"] = "Exact-byte generated-package review is frozen for a separate new-game trial; the producing trial is not reused.";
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
            if (d == null || (GetString(d, "schema") != Schema && GetString(d, "schema") != SchemaSelected && GetString(d, "schema") != SchemaGameData &&
                GetString(d, "schema") != SchemaPacked && GetString(d, "schema") != SchemaPackedGameData && GetString(d, "schema") != SchemaMaterializerPacked)) { throw new InvalidOperationException("Not a supported launcher new-list state file."); }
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
            if (run.Phase == "native-execute" && (!d.ContainsKey("native_invocation_intent") || !object.Equals(d["native_invocation_intent"], true)))
            {
                // Loading/restarting never inherits an unconsumed invocation authorization.
                d["phase"] = "native-await-invocation"; d["native_invocation_requested_utc"] = ""; run.Save();
            }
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
            if (Phase == "native-await-review") throw new InvalidOperationException("Attach a real review to the described binding set; no review is generated automatically.");
            if (Phase == "native-await-invocation") throw new InvalidOperationException("Pipeline autorun is prohibited; request the separate one-invocation action.");
            ValidateBindings(true);
            if (active != null) { return active; }
            state["native_continue"] = false;
            if (Phase == "native-execute" && state.ContainsKey("native_invocation_intent") && object.Equals(state["native_invocation_intent"], true))
                state["phase"] = "native-inspect"; // Interrupted/ambiguous invocation: read-only recovery, never automatic replay.
            int attempt = Convert.ToInt32(state["attempt"]) + 1;
            state["attempt"] = attempt;
            string stem = attempt.ToString("D4");
            string reportsDir = Path.Combine(runDir, "reports"), artifactsDir = Path.Combine(runDir, "artifacts");
            Directory.CreateDirectory(reportsDir); Directory.CreateDirectory(artifactsDir);
            RejectReparse(reportsDir); RejectReparse(artifactsDir);
            string report = Path.Combine(reportsDir, stem + "-" + Phase + ".json");
            string artifact = "", nativeArguments = ""; string command; List<string> args = new List<string>();
            string candidates = PlannerCandidates; // Backend stages use the bound isolated catalogue when present.
            switch (Phase)
            {
                case "hardware":
                    command = "hardware"; artifact = Path.Combine(artifactsDir, stem + "-hardware.json");
                    args.Add("--json"); args.Add(artifact); break;
                case "admission":
                    if (AdmissionRoot.Length == 0) throw new InvalidOperationException("No frozen generated artifact input.");
                    command = "admit-generated-artifact";
                    string admissionOut = Path.Combine(artifactsDir, stem + "-admission");
                    if (Directory.Exists(admissionOut) || File.Exists(admissionOut)) throw new InvalidOperationException("Admission attempt output already exists.");
                    artifact = Path.Combine(admissionOut, "manifest.json");
                    args.Add("--target-mo2"); args.Add(targetMo2); args.Add("--receipt"); args.Add(GetString(state, "admission_source_receipt"));
                    args.Add("--candidates"); args.Add(this.candidates); args.Add("--request"); args.Add(request);
                    args.Add("--artifact-root"); args.Add(AdmissionRoot); args.Add("--review"); args.Add(GetString(state, "admission_review"));
                    args.Add("--namespace"); args.Add(Path.GetFileName(runDir)); args.Add("--out-root"); args.Add(admissionOut);
                    // The frozen source admission is a distinct input of its own: the backend runs the producing trial's audit with it and
                    // carries every earlier admission's reviewed intent and exact packages into this admission's private bundle.
                    if (SourceAdmission.Length != 0) { args.Add("--admission"); args.Add(SourceAdmission); }
                    args.Add("--execute"); break;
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
                    if (localDir.Length != 0 || AdmissionRoot.Length != 0)
                    {
                        // argparse consumes both directories in one --local list, not repeated overriding flags.
                        args.Add("--local");
                        if (localDir.Length != 0) args.Add(localDir);
                        if (AdmissionRoot.Length != 0 && !SamePath(localDir, AdmissionRoot)) args.Add(AdmissionRoot);
                    }
                    if (AdmissionContinued)
                    {
                        // The exact packages of every carried generated candidate were copied into this admission's own bundle.
                        string bundle = Path.GetDirectoryName(OwnAdmissionManifest);
                        if (!args.Exists(delegate(string known) { return SamePath(known, bundle); })) args.Add(bundle);
                    }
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
                case "materialize":
                    if (!PrepareInputs) throw new InvalidOperationException("Input materialization was not selected for this run.");
                    command = "materialize-trial-inputs";
                    args.Add("--target-mo2"); args.Add(targetMo2); args.Add("--receipt"); args.Add(ReceiptPath);
                    args.Add("--plan"); args.Add(PlanPath); args.Add("--candidates"); args.Add(candidates);
                    // Stable owned root lets the guarded transaction verify replay/recovery on an explicit retry.
                    args.Add("--out-root"); args.Add(Path.Combine(runDir, "winning-inputs")); args.Add("--execute");
                    if (GameDataProvider) args.Add("--game-data-provider");  // the frozen choice, never the current UI
                    if (MaterializerPackedInputs) args.Add("--packed-inputs");  // default 256 MiB, repeated by native stages
                    break;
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
                case "semantic":
                    if (PatchRules.Length == 0) throw new InvalidOperationException("No semantic rules were frozen for this run.");
                    command = "patch-trial-overrides";
                    string patchDir = Path.Combine(artifactsDir, stem + "-semantic");
                    artifact = Path.Combine(patchDir, "manifest.json");
                    args.Add("--target-mo2"); args.Add(targetMo2); args.Add("--receipt"); args.Add(ReceiptPath);
                    args.Add("--plan"); args.Add(PlanPath); args.Add("--candidates"); args.Add(candidates);
                    args.Add("--patch-rules"); args.Add(PatchRules); args.Add("--out-root"); args.Add(patchDir); args.Add("--execute"); args.Add("--package"); break;
                case "native-tool": case "native-context": case "native-review": case "native-admit":
                case "native-execute": case "native-inspect": case "native-package":
                    command = Phase == "native-tool" ? "ensure-pandora" : Phase == "native-context" ? "prepare-generation-context" :
                        Phase == "native-package" ? "package-generation-output" : "run-generation-context";
                    nativeArguments = NativeArguments(command); break;
                default: throw new InvalidOperationException("Unknown new-list phase: " + Phase);
            }
            string admissionProof = GetString(state, "admission_manifest_path");
            if (admissionProof.Length != 0 && (Phase == "audit" || Phase == "materialize" || Phase == "localization-export" || Phase == "localization-build" || Phase == "semantic" ||
                                               (Phase == "install" && AdmissionInline)))
            { args.Add("--admission"); args.Add(admissionProof); }
            RejectAttemptOverwrite(report, artifact);
            if (Phase == "native-execute")
            {
                DateTimeOffset requested;
                bool fresh = DateTimeOffset.TryParseExact(GetString(state, "native_invocation_requested_utc"), "o",
                    System.Globalization.CultureInfo.InvariantCulture, System.Globalization.DateTimeStyles.None, out requested) &&
                    requested.Offset == TimeSpan.Zero && requested <= DateTimeOffset.UtcNow && DateTimeOffset.UtcNow - requested <= TimeSpan.FromMinutes(5);
                if (!fresh)
                {
                    state["phase"] = "native-await-invocation"; state["native_invocation_requested_utc"] = ""; Save();
                    throw new InvalidOperationException("Explicit invocation authorization is absent/stale; nothing was launched.");
                }
            }
            active = new NewModlistStep(command, nativeArguments.Length == 0 ? BuildArguments(args) : nativeArguments, report, artifact, attempt);
            if (Phase == "native-execute") state["native_invocation_intent"] = true; // Durable before the launcher attempts to start Python.
            state["active"] = new Dictionary<string, object> { { "phase", Phase }, { "attempt", attempt }, { "report", report }, { "artifact", artifact } };
            try
            {
                Save();
                if (Phase == "native-execute")
                {
                    // Atomic replacement alone is not durability. Flush the published state
                    // before returning any step the caller can start; an I/O failure never launches.
                    using (FileStream stream = new FileStream(StatePath, FileMode.Open, FileAccess.ReadWrite, FileShare.Read, 4096, FileOptions.WriteThrough))
                        stream.Flush(true);
                    Dictionary<string, object> persisted = Json.ReadObject(StatePath);
                    if (persisted == null || !persisted.ContainsKey("native_invocation_intent") || !object.Equals(persisted["native_invocation_intent"], true) ||
                        GetString(persisted, "phase") != "native-execute")
                        throw new IOException("Native invocation intent failed its durable publication/readback.");
                }
            }
            catch { active = null; throw; } // A second PrepareStep cannot reuse an unflushed cached executable step.
            return active;
        }

        // Returns true only for a verified next stage. Explicit unverified-native retention may continue ONLY
        // to another selected scoped producer; it never approves runtime or artifact installation.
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
            if (completedPhase.StartsWith("native-", StringComparison.Ordinal))
                return CompleteNativeStage(report, step, completedPhase, exitCode, status, validReport);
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
                        (inlineCount != 0 ? " Inline-plugin overlays are same-name private plugin copies that need their own typed inline-plugin review and " +
                            "exact-byte intent; whether the game renders their UTF-8 text is not established." : "") +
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
            if (completedPhase == "semantic" && validReport && status == "NEEDS_HUMAN" && exitCode == 3)
            {
                // A built artifact deliberately returns NEEDS_HUMAN, never permission to activate it.
                try
                {
                    ValidateBindings(true);
                    Dictionary<string, object> manifest = AcceptArtifact(report, step.ArtifactPath,
                        "modops.semantic-override-artifact.v1", "semantic_manifest_path", "semantic_manifest_sha256");
                    Dictionary<string, object> inputs = AsMap(manifest.ContainsKey("inputs") ? manifest["inputs"] : null);
                    Dictionary<string, object> rules = inputs == null ? null : AsMap(inputs.ContainsKey("rules") ? inputs["rules"] : null);
                    if (GetString(manifest, "status") != "BUILT_UNVERIFIED" || inputs == null || rules == null ||
                        GetString(inputs, "receipt_sha256") != GetString(state, "receipt_sha256") ||
                        GetString(rules, "sha256") != GetString(state, "patch_rules_sha256"))
                        throw new InvalidOperationException("Semantic artifact does not bind this run's rules and trial receipt.");
                    foreach (string flag in new[] { "activated", "runtime_ready", "accepted" })
                        if (!manifest.ContainsKey(flag) || !object.Equals(manifest[flag], false))
                            throw new InvalidOperationException("Unexpected semantic artifact acceptance flag.");
                    Dictionary<string, object> output = AsMap(manifest.ContainsKey("output") ? manifest["output"] : null);
                    string pluginName = GetString(output, "name"), pluginSha = GetString(output, "sha256");
                    if (pluginName.Length == 0 || pluginName.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
                        pluginName.IndexOfAny(new[] { '/', '\\', ':' }) >= 0 ||
                        !pluginName.EndsWith(".esp", StringComparison.OrdinalIgnoreCase) || pluginSha.Length != 64 || !IsLowerHex(pluginSha))
                        throw new InvalidOperationException("Semantic output identity is invalid.");
                    string pluginPath = Path.Combine(Path.GetDirectoryName(step.ArtifactPath), pluginName);
                    CheckPlainFile(pluginPath, "semantic plugin");
                    if (HashFile(pluginPath) != pluginSha || ReportOutputHash(report, pluginPath) != pluginSha)
                        throw new InvalidOperationException("Semantic plugin no longer matches its manifest and report.");
                    state["semantic_plugin_path"] = pluginPath; state["semantic_plugin_sha256"] = pluginSha;
                    Dictionary<string, object> package = AsMap(manifest.ContainsKey("package") ? manifest["package"] : null);
                    if (package == null || GetString(package, "qualification") != "unreviewed" ||
                        !package.ContainsKey("authorizes_install") || !object.Equals(package["authorizes_install"], false))
                        throw new InvalidOperationException("Pipeline semantic artifact lacks its unreviewed private package.");
                    foreach (string part in new[] { "archive", "catalogue" })
                    {
                        Dictionary<string, object> member = AsMap(package.ContainsKey(part) ? package[part] : null);
                        string name = GetString(member, "name"), hash = GetString(member, "sha256");
                        if (name.Length == 0 || name.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
                            name.IndexOfAny(new[] { '/', '\\', ':' }) >= 0 || hash.Length != 64 || !IsLowerHex(hash))
                            throw new InvalidOperationException("Invalid generated package member identity.");
                        string path = Path.Combine(Path.GetDirectoryName(step.ArtifactPath), name);
                        CheckPlainFile(path, "generated " + part);
                        if (HashFile(path) != hash || ReportOutputHash(report, path) != hash)
                            throw new InvalidOperationException("Generated package member differs from its manifest/report.");
                        state["semantic_" + part + "_path"] = path; state["semantic_" + part + "_sha256"] = hash;
                    }
                    state["last_message"] = "Isolated semantic artifact retained for review: " + step.ArtifactPath +
                        ". Not installed, enabled or accepted. NEEDS_HUMAN; no later stage starts. " + Summarize(report);
                }
                catch (Exception ex)
                {
                    state["semantic_manifest_path"] = ""; state["semantic_manifest_sha256"] = "";
                    state["semantic_plugin_path"] = ""; state["semantic_plugin_sha256"] = "";
                    state["semantic_archive_path"] = ""; state["semantic_archive_sha256"] = "";
                    state["semantic_catalogue_path"] = ""; state["semantic_catalogue_sha256"] = "";
                    state["last_message"] = "Semantic artifact not accepted into run state: " + ex.Message + " " + Summarize(report);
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
                    state["phase"] = PrepareInputs ? "materialize" : NextAfterInputs;
                    if (Phase == "complete")
                    {
                        state["last_message"] = "Installation/audit pipeline finished. Semantic resolution, generation, localization and runtime qualification are still separate; full automation is NOT established.";
                        Save(); return false;
                    }
                }
                else if (completedPhase == "materialize")
                {
                    Dictionary<string, object> materializer = AsMap(report.ContainsKey("materializer") ? report["materializer"] : null);
                    Dictionary<string, object> receipt = materializer == null ? null : AsMap(materializer.ContainsKey("receipt") ? materializer["receipt"] : null);
                    if (receipt == null || GetString(receipt, "schema") != ExpectedMaterializerSchema() || GetString(receipt, "status") != "COMPLETE")
                        throw new InvalidOperationException("Materialization PASS lacks a committed receipt of this run's frozen mode; check-only is not completion.");
                    int externalRows = CheckMaterializerMode(receipt);
                    Dictionary<string, object> install = AsMap(receipt.ContainsKey("install") ? receipt["install"] : null);
                    Dictionary<string, object> destination = AsMap(receipt.ContainsKey("destination") ? receipt["destination"] : null);
                    if (install == null || destination == null || !SamePath(GetString(install, "target"), targetMo2) ||
                        GetString(install, "receipt_sha256") != GetString(state, "receipt_sha256") ||
                        !SamePath(GetString(destination, "out_root"), Path.Combine(runDir, "winning-inputs")))
                        throw new InvalidOperationException("Materialization receipt does not bind this run's source and private destination.");
                    foreach (string flag in new[] { "generation_ready", "runtime_ready", "accepted", "authorizes_generation" })
                        if (!receipt.ContainsKey(flag) || !object.Equals(receipt[flag], false))
                            throw new InvalidOperationException("Unexpected materializer readiness/authorization flag: " + flag);
                    state["materialized_root"] = Path.Combine(runDir, "winning-inputs");
                    state["materializer_receipt_schema"] = ExpectedMaterializerSchema();
                    if (GameDataProvider) state["materializer_game_data_external_rows"] = externalRows;
                    state["materializer_report_path"] = step.ReportPath; state["materializer_report_sha256"] = HashFile(step.ReportPath);
                    state["phase"] = NextAfterInputs;
                    state["last_message"] = "Isolated winning inputs prepared. No generator, artifact activation, game launch or runtime acceptance occurred; full automation is NOT established." +
                        (GameDataProvider ? (MaterializerPackedInputs ?
                         " Game-Data loose provider: physical loose files of the three scope folders only (game-Data packed resources were not read; engine-priority and virtual-file-system views were NOT read); " :
                         " Game-Data loose provider: physical loose files of the three scope folders only (packed, engine-priority and virtual-file-system views were NOT read); ") +
                         externalRows + " external row(s) have UNKNOWN rights and any nonempty set holds native execution; no approval changes that." : "") +
                        (MaterializerPackedInputs ? MaterializerPackedNote : "");
                    Save(); return Phase != "complete";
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
                    state["phase"] = count == 0 ? NextAfterLocalization : "localization-translate";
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
                else if (completedPhase == "semantic")
                {
                    Dictionary<string, object> semantic = AsMap(report.ContainsKey("semantic_patch") ? report["semantic_patch"] : null);
                    Dictionary<string, object> inputs = semantic == null ? null : AsMap(semantic.ContainsKey("inputs") ? semantic["inputs"] : null);
                    Dictionary<string, object> rules = inputs == null ? null : AsMap(inputs.ContainsKey("rules") ? inputs["rules"] : null);
                    if (semantic == null || GetString(semantic, "schema") != "modops.semantic-override-artifact.v1" ||
                        GetString(semantic, "status") != "NO_CHANGE" || inputs == null || rules == null ||
                        GetString(inputs, "receipt_sha256") != GetString(state, "receipt_sha256") ||
                        GetString(rules, "sha256") != GetString(state, "patch_rules_sha256"))
                        throw new InvalidOperationException("Semantic PASS must bind a NO_CHANGE result, not an accepted patch.");
                    state["phase"] = "complete";
                    state["last_message"] = "Selected semantic fields already match. No patch activation or runtime qualification; full automation is NOT established.";
                    Save(); return false;
                }
                else if (completedPhase == "hardware") { AcceptArtifact(report, step.ArtifactPath, "modops.hardware.v1", "hardware_path", "hardware_sha256"); state["phase"] = AdmissionRoot.Length != 0 ? "admission" : LifecycleRequest.Length == 0 ? "plan" : "lifecycle"; }
                else if (completedPhase == "admission")
                {
                    AcceptAdmission(report, step);
                    state["phase"] = "plan";
                }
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

        void ValidateBindings(bool verifyArtifacts)
        {
            ValidateNativeRunBindings();
            if (!File.Exists(candidates) || HashFile(candidates) != candidatesSha) throw new InvalidOperationException("Candidate catalogue changed since this run was created.");
            if (!File.Exists(request) || HashFile(request) != requestSha) throw new InvalidOperationException("Request changed since this run was created.");
            CheckPlainFile(candidates, "candidate catalogue"); CheckPlainFile(request, "request");
            RefuseAutomatedCatalogueOrPlan(Json.ReadObject(candidates));
            if (PatchRules.Length != 0)
            {
                CheckPlainFile(PatchRules, "semantic patch rules");
                if (HashFile(PatchRules) != GetString(state, "patch_rules_sha256"))
                    throw new InvalidOperationException("Semantic patch rules changed since this run was created.");
            }
            else if (GetString(state, "patch_rules_sha256").Length != 0)
                throw new InvalidOperationException("Semantic rules binding has a digest without a path.");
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
            ValidateGameDataState();
            ValidateMaterializerPackedState();
            ValidateLocalizationPackedInterfaceState();
            ValidateV6State();
            ValidatePackedPrecedenceState();
            ValidateInlineSelectionState();
            if (GetString(state, "schema") != BaseSchema(state.ContainsKey("localization_inline_plugins")))
                throw new InvalidOperationException(MaterializerPackedInputs || LocalizationPackedInterface ?
                    "The run schema does not match its frozen localization, game-Data and v6 packed options." :
                    "The run schema does not match its frozen localization and game-Data options.");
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
            if (AdmissionRoot.Length == 0 && (SourceAdmission.Length != 0 || GetString(state, "admission_parent_manifest_sha256").Length != 0 || AdmissionContinued))
                throw new InvalidOperationException("A source admission or continuation is recorded without a generated artifact input.");
            if (AdmissionRoot.Length != 0)
            {
                if (LifecycleRequest.Length != 0) throw new InvalidOperationException("Admission and lifecycle preparation cannot share a run.");
                CheckArtifactDirectory(AdmissionRoot);
                if (SourceAdmission.Length != 0)
                {
                    // The frozen source admission and the bundle members it names stay byte-identical for the whole run.
                    CheckArtifactDirectory(Path.GetDirectoryName(SourceAdmission)); CheckPlainFile(SourceAdmission, "source admission");
                    if (new FileInfo(SourceAdmission).Length > 16L * 1024 * 1024 || HashFile(SourceAdmission) != GetString(state, "admission_parent_manifest_sha256"))
                        throw new InvalidOperationException("Frozen source admission changed.");
                    Dictionary<string, object> parentDocument = Json.ReadObject(SourceAdmission);
                    ValidateContinuationMembers(Path.GetDirectoryName(SourceAdmission), parentDocument, parentDocument != null && parentDocument.ContainsKey("continuation"));
                }
                else if (GetString(state, "admission_parent_manifest_sha256").Length != 0)
                    throw new InvalidOperationException("Source admission digest lacks its path.");
                foreach (string key in new[] { "admission_source_receipt", "admission_review" })
                {
                    string path = GetString(state, key); CheckPlainFile(path, key);
                    if (new FileInfo(path).Length > 16L * 1024 * 1024 || HashFile(path) != GetString(state, key + "_sha256"))
                        throw new InvalidOperationException("Frozen admission input changed: " + key);
                }
                string sourceManifest = ArtifactMember(AdmissionRoot, "manifest.json"); CheckPlainFile(sourceManifest, "source manifest");
                if (new FileInfo(sourceManifest).Length > 16L * 1024 * 1024 || HashFile(sourceManifest) != GetString(state, "admission_source_manifest_sha256"))
                    throw new InvalidOperationException("Frozen generated artifact manifest changed.");
                if (Phase != "hardware" && Phase != "admission")
                {
                    if (GetString(state, "admission_manifest_path").Length == 0 || GetString(state, "derived_request_path").Length == 0 ||
                        GetString(state, "derived_candidates_path").Length == 0)
                        throw new InvalidOperationException("Admission run lacks its bound manifest/catalogue/request.");
                    ValidateAdmissionFiles(AsList(state.ContainsKey("admission_input_files") ? state["admission_input_files"] : null));
                    ValidateNativeAdmissionFiles(AsList(state.ContainsKey("admission_native_input_files") ? state["admission_native_input_files"] : null),
                        AdmissionRoot, Json.ReadObject(sourceManifest));
                    if (AdmissionContinued != (SourceAdmission.Length != 0))
                        throw new InvalidOperationException("The accepted admission's continuation does not match this run's source admission.");
                    string ownManifest = OwnAdmissionManifest;
                    ValidateContinuationMembers(Path.GetDirectoryName(ownManifest), AdmissionContinued ? Json.ReadObject(ownManifest) : null, AdmissionContinued);
                }
            }
            if (localDir.Length != 0 && !Directory.Exists(localDir)) throw new InvalidOperationException("Bound local downloads folder is missing.");
            if (verifyArtifacts)
            {
                VerifyBoundArtifact("hardware_path", "hardware_sha256"); VerifyBoundArtifact("plan_path", "plan_sha256");
                VerifyBoundArtifact("admission_manifest_path", "admission_manifest_sha256");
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
                VerifyBoundArtifact("audit_report_path", "audit_report_sha256"); VerifyBoundArtifact("materializer_report_path", "materializer_report_sha256");
                VerifyBoundArtifact("semantic_manifest_path", "semantic_manifest_sha256");
                VerifyBoundArtifact("semantic_plugin_path", "semantic_plugin_sha256");
                VerifyBoundArtifact("semantic_archive_path", "semantic_archive_sha256");
                VerifyBoundArtifact("semantic_catalogue_path", "semantic_catalogue_sha256");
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
        // The frozen game-Data choice is a strict boolean: v3/v5 or an explicit true in v6, with input preparation already chosen.
        // The bound receipt must match both frozen source options; a materialized legacy state without a version is v1.
        // A stale, mixed or corrupt mode is never read as another one. Local consistency checks, not authentication.
        void ValidateGameDataState()
        {
            object raw;
            if (state.TryGetValue("game_data_provider", out raw) && !(raw is bool))
                throw new InvalidOperationException("The frozen game-Data provider choice is not a boolean.");
            if (GetString(state, "schema") == SchemaMaterializerPacked && !state.ContainsKey("game_data_provider"))
                throw new InvalidOperationException("The v6 run state lacks its frozen game-Data provider choice.");
            string schema = GetString(state, "schema");
            if (GameDataProvider)
            {
                if (!SchemaHasGameData(schema) || !PrepareInputs)
                    throw new InvalidOperationException("The game-Data provider choice is recorded without its schema or without isolated input preparation.");
            }
            else if (SchemaHasGameData(schema))
                throw new InvalidOperationException("A game-Data run state lost its frozen provider choice; it is not resumed in the other mode.");
            string bound = GetString(state, "materializer_receipt_schema");
            if (bound.Length == 0 && GetString(state, "materialized_root").Length != 0) bound = MaterializerV1;
            if (bound.Length != 0 && bound != ExpectedMaterializerSchema())
                throw new InvalidOperationException(MaterializerPackedInputs ?
                    "The bound materializer receipt is not the version of this run's frozen game-Data and packed-input choices." :
                    "The bound materializer receipt is not the version of this run's frozen game-Data provider choice.");
            if (!GameDataProvider && state.ContainsKey("materializer_game_data_external_rows"))
                throw new InvalidOperationException("A game-Data observation is recorded in a run that did not freeze the provider.");
        }
        void ValidateMaterializerPackedState()
        {
            bool present = state.ContainsKey("materializer_packed_inputs");
            if (present && !MaterializerPackedInputs)
                throw new InvalidOperationException("A frozen materializer packed-input option may only be present as boolean true.");
            if (MaterializerPackedInputs && !PrepareInputs)
                throw new InvalidOperationException("Materializer packed inputs require isolated input preparation.");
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
            if ((GetString(state, "schema") == SchemaMaterializerPacked) != (MaterializerPackedInputs || LocalizationPackedInterface))
                throw new InvalidOperationException("The run schema and frozen v6 packed options disagree.");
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
        // Match both frozen source options. Packed receipts carry an exact ordered mode list and an unqualified model block;
        // v2/v4 retain the same physical-loose-only, unknown-rights game-Data checks. Returns the external provider row count.
        int CheckMaterializerMode(Dictionary<string, object> receipt)
        {
            if (MaterializerPackedInputs)
            {
                Dictionary<string, object> packed = AsMap(receipt.ContainsKey("packed_inputs") ? receipt["packed_inputs"] : null);
                if (!MatchesPackedMaterializerMode(receipt.ContainsKey("mode") ? receipt["mode"] : null) || packed == null ||
                    GetString(packed, "model") != "skyrim-se-archive-precedence.v1" || AsList(packed.ContainsKey("gaps") ? packed["gaps"] : null) == null)
                    throw new InvalidOperationException("The materializer receipt lacks the exact packed-input mode list or unqualified model block this run froze.");
                foreach (string flag in new[] { "model_qualified", "runtime_ready", "accepted", "authorizes_generation" })
                    if (!packed.ContainsKey(flag) || !object.Equals(packed[flag], false))
                        throw new InvalidOperationException("The packed-input model claims qualification or authority: " + flag);
                List<object> packedGaps = AsList(receipt.ContainsKey("gaps") ? receipt["gaps"] : null);
                if (packedGaps == null || packedGaps.Contains("CONTAINERS_REFUSED_NOT_ANALYSED"))
                    throw new InvalidOperationException("The packed-input receipt has missing or inconsistent gaps.");
                foreach (string gap in MaterializerPackedGaps)
                    if (!packedGaps.Contains(gap)) throw new InvalidOperationException("The packed-input receipt dropped a retained gap: " + gap);
            }
            else if (receipt.ContainsKey("packed_inputs"))
                throw new InvalidOperationException("The materializer receipt carries packed inputs although this run did not freeze that option.");
            Dictionary<string, object> block = AsMap(receipt.ContainsKey("game_data") ? receipt["game_data"] : null);
            if (!GameDataProvider)
            {
                if (receipt.ContainsKey("game_data") || (!MaterializerPackedInputs && receipt.ContainsKey("mode")))
                    throw new InvalidOperationException("The materializer receipt carries game-Data fields although this run did not freeze the provider.");
                return 0;
            }
            Dictionary<string, object> provider = block == null ? null : AsMap(block.ContainsKey("provider") ? block["provider"] : null);
            if (block == null || provider == null || (!MaterializerPackedInputs && GetString(receipt, "mode") != "game-data-provider.v2") || GetString(block, "mode") != "game-data-provider.v2" ||
                GetString(block, "view") != "LOOSE_FILESYSTEM_ONLY" || GetString(block, "packed_resources") != "PACKED_RESOURCES_NOT_READ" ||
                GetString(block, "rights") != "UNKNOWN_RIGHTS" || GetString(block, "native_invocation") != "REFUSED_IF_ANY_EXTERNAL_ROW" ||
                GetString(provider, "kind") != "game-data" || !provider.ContainsKey("precedence_resolved") || !object.Equals(provider["precedence_resolved"], false) ||
                !provider.ContainsKey("in_receipt_mods") || !object.Equals(provider["in_receipt_mods"], false) || !block.ContainsKey("external_rows"))
                throw new InvalidOperationException("The materializer receipt is not the exact physical-loose-only, unknown-rights game-Data source this run froze.");
            foreach (string flag in new[] { "accepted", "authorizes_generation", "authorizes_redistribution" })
                if (!block.ContainsKey(flag) || !object.Equals(block[flag], false))
                    throw new InvalidOperationException("The game-Data source claims acceptance or authority: " + flag);
            int rows;
            object rawRows = block["external_rows"];
            if (rawRows is int) { rows = (int)rawRows; }
            else if (rawRows is long && (long)rawRows >= 0 && (long)rawRows <= int.MaxValue) { rows = (int)(long)rawRows; }
            else { throw new InvalidOperationException("The game-Data external row count is not a bounded JSON integer."); }
            List<object> gaps = AsList(receipt.ContainsKey("gaps") ? receipt["gaps"] : null);
            if (rows < 0 || gaps == null || !gaps.Contains("PACKED_RESOURCES_NOT_READ") || !gaps.Contains("GAME_DATA_LOOSE_VIEW_NOT_USVFS_VIEW") ||
                (rows > 0) != gaps.Contains("EXTERNAL_PROVIDER_RIGHTS_UNKNOWN"))
                throw new InvalidOperationException("The game-Data source dropped a retained gap or misstates its external rows.");
            return rows;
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
        void AcceptAdmission(Dictionary<string, object> report, NewModlistStep step)
        {
            Dictionary<string, object> manifest = AcceptArtifact(report, step.ArtifactPath,
                "modops.generated-artifact-admission.v1", "admission_manifest_path", "admission_manifest_sha256");
            if (GetString(manifest, "status") != "ADMITTED" || GetString(manifest, "scope") != "separate-new-game-trial" ||
                GetString(manifest, "namespace") != Path.GetFileName(runDir) || !SamePath(GetString(manifest, "local_archive_root"), AdmissionRoot))
                throw new InvalidOperationException("Admission manifest does not identify this separate trial.");
            foreach (string flag in new[] { "activated", "runtime_ready", "accepted", "authorizes_install", "authorizes_live_replacement", "authorizes_save_migration", "review_assertions_authenticated" })
                if (!manifest.ContainsKey(flag) || !object.Equals(manifest[flag], false))
                    throw new InvalidOperationException("Admission cannot confer mutation/runtime authority or authenticated review.");
            // The inline-plugin intent is the only policy that lets install-new-modlist accept a duplicate plugin name; both stay bound together.
            Dictionary<string, object> policy = AsMap(manifest.ContainsKey("loose_policy") ? manifest["loose_policy"] : null);
            bool inlineIntent = policy != null && GetString(policy, "schema") == "modops.generated-inline-plugin-intent.v1";
            List<object> inlineBindings = AsList(manifest.ContainsKey("inline_plugin_bindings") ? manifest["inline_plugin_bindings"] : null);
            if (inlineIntent != (inlineBindings != null) || (inlineBindings != null && inlineBindings.Count > 256))
                throw new InvalidOperationException("Inline-plugin bindings and intent must come together within their bound.");
            if (inlineIntent)
            {
                if (!policy.ContainsKey("runtime_ready") || !object.Equals(policy["runtime_ready"], false) ||
                    !policy.ContainsKey("accepted") || !object.Equals(policy["accepted"], false))
                    throw new InvalidOperationException("Inline-plugin intent cannot claim runtime readiness or acceptance.");
                foreach (object binding in inlineBindings)
                    if (!IsPluginFileName(GetString(AsMap(binding), "path")))
                        throw new InvalidOperationException("Inline-plugin binding names something other than a plain plugin file.");
            }
            Dictionary<string, object> inputs = AsMap(manifest.ContainsKey("inputs") ? manifest["inputs"] : null);
            Dictionary<string, string> expected = new Dictionary<string, string> {
                { "receipt", GetString(state, "admission_source_receipt_sha256") }, { "candidates", candidatesSha },
                { "request", requestSha }, { "review", GetString(state, "admission_review_sha256") },
                { "artifact", GetString(state, "admission_source_manifest_sha256") }
            };
            foreach (KeyValuePair<string, string> pair in expected)
            {
                Dictionary<string, object> binding = inputs == null ? null : AsMap(inputs.ContainsKey(pair.Key) ? inputs[pair.Key] : null);
                if (GetString(binding, "sha256") != pair.Value) throw new InvalidOperationException("Admission input binding differs: " + pair.Key);
            }
            // A continuation (earlier admissions and their exact packages carried into this bundle) belongs to exactly the runs that froze a
            // source admission, and binds that very file. Its documents are copies; the backend re-proves every one against the installed trial.
            Dictionary<string, object> block = AsMap(manifest.ContainsKey("continuation") ? manifest["continuation"] : null);
            if ((SourceAdmission.Length != 0) != (block != null))
                throw new InvalidOperationException("The admission's continuation and this run's frozen source admission must come together.");
            bool carriedInline = false;
            if (block != null)
            {
                Dictionary<string, object> declared = AsMap(inputs != null && inputs.ContainsKey("source_admission") ? inputs["source_admission"] : null);
                string parentSha = GetString(state, "admission_parent_manifest_sha256");
                if (parentSha.Length != 64 || GetString(declared, "sha256") != parentSha)
                    throw new InvalidOperationException("The admission does not bind this run's frozen source admission.");
                string bundle = Path.GetDirectoryName(step.ArtifactPath);
                ValidateContinuationMembers(bundle, manifest, true);
                List<object> carried = AsList(block["components"]);
                if (GetString(AsMap(carried[carried.Count - 1]), "sha256") != parentSha)
                    throw new InvalidOperationException("The continuation does not end with the frozen source admission.");
                foreach (object item in carried)
                {
                    Dictionary<string, object> row = AsMap(item);
                    if (GetString(row, "policy") == "inline-plugin") carriedInline = true;
                    CheckReportedFile(report, ArtifactMember(bundle, GetString(row, "member")), GetString(row, "sha256"));
                }
                foreach (object item in AsList(block["packages"]))
                    CheckReportedFile(report, ArtifactMember(bundle, GetString(AsMap(item), "name")), GetString(AsMap(item), "sha256"));
                // A native archive above 16 MiB was streamed into the bundle by the backend; its bytes were just proven as a stream by
                // ValidateContinuationMembers, so only the report's own claim and the exact length are compared here (never a second read).
                List<object> carriedNative = AsList(block.ContainsKey("native_packages") ? block["native_packages"] : null);
                if (carriedNative != null) foreach (object item in carriedNative)
                {
                    Dictionary<string, object> row = AsMap(item);
                    CheckReportedNativeFile(report, ArtifactMember(bundle, GetString(row, "name")), GetString(row, "sha256"), Convert.ToInt64(row["bytes"]));
                }
            }
            // Duplicate plugin names are admitted for exactly the pairs of an inline-plugin intent, this admission's own or a carried one.
            state["admission_inline_intent"] = inlineIntent || carriedInline;
            state["admission_continuation"] = block != null;
            string root = Path.GetDirectoryName(step.ArtifactPath);
            List<object> files = AsList(manifest.ContainsKey("files") ? manifest["files"] : null);
            if (files == null || files.Count != 2) throw new InvalidOperationException("Admission requires exactly catalogue/request outputs.");
            HashSet<string> names = new HashSet<string>(StringComparer.Ordinal);
            foreach (object item in files)
            {
                Dictionary<string, object> file = AsMap(item); string name = GetString(file, "name");
                if ((name != "catalogue.json" && name != "request.json") || !names.Add(name)) throw new InvalidOperationException("Unexpected admission output.");
                CheckReportedFile(report, ArtifactMember(root, name), GetString(file, "sha256"));
            }
            Dictionary<string, object> derived = AcceptArtifact(report, Path.Combine(root, "request.json"),
                "modops.new-modlist-request.v1", "derived_request_path", "derived_request_sha256");
            Dictionary<string, object> catalogue = AcceptArtifact(report, Path.Combine(root, "catalogue.json"),
                "modops.new-modlist-candidates.v1", "derived_candidates_path", "derived_candidates_sha256");
            List<object> desired = AsList(manifest.ContainsKey("selected_ids") ? manifest["selected_ids"] : null);
            List<object> exact = AsList(derived.ContainsKey("exact_selection") ? derived["exact_selection"] : null);
            List<object> rows = AsList(catalogue.ContainsKey("candidates") ? catalogue["candidates"] : null);
            if (desired == null || desired.Count == 0 || desired.Count > 5000 || exact == null || rows == null || exact.Count != desired.Count || rows.Count != desired.Count)
                throw new InvalidOperationException("Admission selection is incomplete.");
            HashSet<string> ids = new HashSet<string>(StringComparer.Ordinal);
            foreach (object item in desired) if (!(item is string) || !ids.Add((string)item)) throw new InvalidOperationException("Duplicate or malformed admission id.");
            HashSet<string> rowIds = new HashSet<string>(ids, StringComparer.Ordinal);
            foreach (object item in exact) if (!(item is string) || !ids.Remove((string)item)) throw new InvalidOperationException("Derived request changed admitted ids.");
            foreach (object item in rows) if (!rowIds.Remove(GetString(AsMap(item), "id"))) throw new InvalidOperationException("Derived catalogue changed admitted ids.");
            List<object> bindings = AsList(manifest.ContainsKey("bound_files") ? manifest["bound_files"] : null);
            ValidateAdmissionFiles(bindings);
            state["admission_input_files"] = bindings;
            List<object> nativeFiles = AsList(manifest.ContainsKey("native_bindings") ? manifest["native_bindings"] : null);
            Dictionary<string, object> nativeSource = Json.ReadObject(ArtifactMember(AdmissionRoot, "manifest.json"));
            ValidateNativeAdmissionFiles(nativeFiles, AdmissionRoot, nativeSource);
            if (GetString(nativeSource, "schema") == "modops.native-generation-artifact.v1")
            {
                Dictionary<string, object> format = AsMap(manifest.ContainsKey("native_candidate_review") ? manifest["native_candidate_review"] : null);
                if (GetString(format, "scope") != "tes5se-generated-behavior-candidate" || format == null ||
                    !format.ContainsKey("format_validated_by_code") || !object.Equals(format["format_validated_by_code"], false) ||
                    !format.ContainsKey("runtime_ready") || !object.Equals(format["runtime_ready"], false))
                    throw new InvalidOperationException("Native format admission must remain a review declaration, not computed/runtime validation.");
                state["admission_native_input_files"] = nativeFiles;
            }
            else if (manifest.ContainsKey("native_candidate_review")) throw new InvalidOperationException("Foreign native review declaration.");
        }

        // The bundle members one admission manifest names (its embedded earlier admissions and retained packages): plain files with exactly
        // the recorded sizes and digests, within fixed bounds. Without a continuation block the manifest must not have one.
        static void ValidateContinuationMembers(string root, Dictionary<string, object> manifest, bool expected)
        {
            Dictionary<string, object> block = manifest == null ? null : AsMap(manifest.ContainsKey("continuation") ? manifest["continuation"] : null);
            if (!expected)
            {
                if (block != null) throw new InvalidOperationException("Unexpected continuation block.");
                return;
            }
            List<object> components = block == null ? null : AsList(block.ContainsKey("components") ? block["components"] : null);
            List<object> packages = block == null ? null : AsList(block.ContainsKey("packages") ? block["packages"] : null);
            // v1 keeps its closed shape (every package at most 16 MiB). Only the v2 block may carry typed native packages above that bound,
            // each a streamed exact copy of one native archive (at most 4, 2 GiB in all), together with the proof of the code that carried it.
            string schema = GetString(block, "schema");
            bool typed = schema == "modops.admission-continuation.v2";
            List<object> natives = block == null ? null : AsList(block.ContainsKey("native_packages") ? block["native_packages"] : null);
            Dictionary<string, object> proof = block == null ? null : AsMap(block.ContainsKey("proof") ? block["proof"] : null);
            if ((schema != "modops.admission-continuation.v1" && !typed) || components == null || components.Count < 1 || components.Count > 7 ||
                packages == null || packages.Count < (typed ? 0 : 1) || packages.Count > 64 ||
                (typed ? (natives == null || natives.Count < 1 || natives.Count > 4 || proof == null || proof.Count != 5) : (block.ContainsKey("native_packages") || block.ContainsKey("proof"))))
                throw new InvalidOperationException("Continuation components/packages are missing or unbounded.");
            if (typed) foreach (string key in new[] { "modops_sha256", "continuation_sha256", "native_admission_sha256", "native_archive_sha256", "publisher_sha256" })
            {
                string proven = GetString(proof, key);
                if (proven.Length != 64 || !IsLowerHex(proven)) throw new InvalidOperationException("Continuation proof binding is malformed: " + key);
            }
            long total = 0; int index = 0;
            List<string> policies = new List<string>(); List<List<object>> generatedSets = new List<List<object>>();
            HashSet<string> names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (object item in components)
            {
                Dictionary<string, object> row = AsMap(item);
                string member = GetString(row, "member"), hash = GetString(row, "sha256");
                long size = row != null && row.ContainsKey("bytes") && (row["bytes"] is int || row["bytes"] is long) ? Convert.ToInt64(row["bytes"]) : -1;
                if (hash.Length != 64 || !IsLowerHex(hash) || size < 1 || size > 16L * 1024 * 1024 || !names.Add(member) ||
                    member != "continuation/" + index + "-" + hash.Substring(0, 16) + ".json")
                    throw new InvalidOperationException("Invalid continuation component binding.");
                total += size; index++;
                policies.Add(GetString(row, "policy")); generatedSets.Add(AsList(row.ContainsKey("generated") ? row["generated"] : null));
                string path = ArtifactMember(root, member);
                CheckArtifactDirectory(Path.GetDirectoryName(path)); CheckPlainFile(path, "continuation component");
                if (new FileInfo(path).Length != size || HashFile(path) != hash) throw new InvalidOperationException("A continuation component changed: " + member);
            }
            foreach (object item in packages)
            {
                Dictionary<string, object> row = AsMap(item);
                string name = GetString(row, "name"), hash = GetString(row, "sha256");
                long size = row != null && row.ContainsKey("bytes") && (row["bytes"] is int || row["bytes"] is long) ? Convert.ToInt64(row["bytes"]) : -1;
                if (name.Length == 0 || name.IndexOf('/') >= 0 || !name.EndsWith(".zip", StringComparison.OrdinalIgnoreCase) || !names.Add(name) ||
                    hash.Length != 64 || !IsLowerHex(hash) || size < 1 || size > 16L * 1024 * 1024)
                    throw new InvalidOperationException("Invalid retained package binding.");
                total += size; if (total > 256L * 1024 * 1024) throw new InvalidOperationException("Continuation bundle exceeds its fixed byte bound.");
                string path = ArtifactMember(root, name);
                CheckArtifactDirectory(Path.GetDirectoryName(path)); CheckPlainFile(path, "retained package");
                if (new FileInfo(path).Length != size || HashFile(path) != hash) throw new InvalidOperationException("A retained package changed: " + name);
            }
            if (!typed) return;
            long nativeTotal = 0;
            foreach (object item in natives)
            {
                Dictionary<string, object> row = AsMap(item);
                string name = GetString(row, "name"), hash = GetString(row, "sha256"), members = GetString(row, "members_sha256"), candidate = GetString(row, "candidate");
                long size = row != null && row.ContainsKey("bytes") && (row["bytes"] is int || row["bytes"] is long) ? Convert.ToInt64(row["bytes"]) : -1;
                long owner = row != null && row.ContainsKey("component") && (row["component"] is int || row["component"] is long) ? Convert.ToInt64(row["component"]) : -1;
                bool owned = false;
                if (owner >= 0 && owner < components.Count && generatedSets[(int)owner] != null)
                    foreach (object generated in generatedSets[(int)owner]) if (generated is string && (string)generated == candidate) owned = true;
                if (name.Length == 0 || name.IndexOf('/') >= 0 || name.IndexOf('\\') >= 0 || !name.EndsWith(".zip", StringComparison.OrdinalIgnoreCase) || !names.Add(name) ||
                    hash.Length != 64 || !IsLowerHex(hash) || members.Length != 64 || !IsLowerHex(members) || candidate.Length == 0 ||
                    GetString(row, "type") != "native-archive" || size <= 16L * 1024 * 1024 || size > (1L << 30) + (4L << 20) ||
                    owner < 0 || owner >= components.Count || policies[(int)owner] != "native" || !owned)
                    throw new InvalidOperationException("Invalid retained native package binding.");
                nativeTotal += size; if (nativeTotal > (2L << 30)) throw new InvalidOperationException("Retained native packages exceed their separate two-GiB bound.");
                string path = ArtifactMember(root, name);
                CheckArtifactDirectory(Path.GetDirectoryName(path)); CheckPlainFile(path, "retained native package");
                // A stream with an exact length check before and after, never a byte array and never a JSON read of the archive.
                if (new FileInfo(path).Length != size || BoundedNativeHash(path, size) != hash) throw new InvalidOperationException("A retained native package changed: " + name);
            }
        }

        static void ValidateAdmissionFiles(List<object> files)
        {
            if (files == null || files.Count < 6 || files.Count > 1024) throw new InvalidOperationException("Admission source/evidence bindings are missing or unbounded.");
            long total = 0; HashSet<string> paths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (object item in files)
            {
                Dictionary<string, object> file = AsMap(item); string path = GetString(file, "path"), hash = GetString(file, "sha256");
                long size = -1;
                if (file != null && file.ContainsKey("bytes") && (file["bytes"] is int || file["bytes"] is long)) size = Convert.ToInt64(file["bytes"]);
                if (!Path.IsPathRooted(path) || size < 0 || size > 16 * 1024 * 1024 || hash.Length != 64 || !IsLowerHex(hash) || !paths.Add(Path.GetFullPath(path)))
                    throw new InvalidOperationException("Invalid admission source/evidence binding.");
                total += size; if (total > 128L * 1024 * 1024) throw new InvalidOperationException("Admission input total exceeds128 MiB.");
                CheckArtifactDirectory(Path.GetDirectoryName(path)); CheckPlainFile(path, "admission source/evidence");
                if (new FileInfo(path).Length != size || HashFile(path) != hash) throw new InvalidOperationException("Bound admission source/evidence bytes changed: " + path);
            }
        }

        static void ValidateNativeAdmissionFiles(List<object> files, string root, Dictionary<string, object> source)
        {
            if (GetString(source, "schema") != "modops.native-generation-artifact.v1")
            {
                if (files != null) throw new InvalidOperationException("Native bindings cannot broaden another artifact kind.");
                return;
            }
            if (files == null || files.Count < 2 || files.Count > 32) throw new InvalidOperationException("Native admission bindings are missing or unbounded.");
            string executionRoot = GetString(source, "execution_root");
            if (!Path.IsPathRooted(executionRoot)) throw new InvalidOperationException("Native execution source root is not absolute.");
            string prefix = Path.GetFullPath(executionRoot).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar) + Path.DirectorySeparatorChar;
            Dictionary<string, object> archive = AsMap(source.ContainsKey("archive") ? source["archive"] : null);
            HashSet<string> required = new HashSet<string>(new[] { "SKYRIM-MODOPS-GENERATION", "execution.json", "review.json", "native-request.json",
                "host.json", "host-stdout.bin", "host-stderr.bin", "journal.jsonl", "protection-before.json", "protection-after.json",
                "clone-ledger.json", "output-observation.json", "scratch-observation.json" }, StringComparer.Ordinal);
            HashSet<string> paths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            bool archiveSeen = false; long total = 0;
            foreach (object item in files)
            {
                Dictionary<string, object> file = AsMap(item);
                string path = GetString(file, "path"), hash = GetString(file, "sha256"), kind = GetString(file, "kind");
                long size = -1;
                if (file != null && file.ContainsKey("bytes") && (file["bytes"] is int || file["bytes"] is long)) size = Convert.ToInt64(file["bytes"]);
                if (!Path.IsPathRooted(path) || size < 0 || hash.Length != 64 || !IsLowerHex(hash) || !paths.Add(Path.GetFullPath(path)))
                    throw new InvalidOperationException("Malformed native admission binding.");
                string full = Path.GetFullPath(path), name = Path.GetFileName(path);
                if (kind == "archive")
                {
                    long declared = -1;
                    if (archive != null && archive.ContainsKey("bytes") && (archive["bytes"] is int || archive["bytes"] is long)) declared = Convert.ToInt64(archive["bytes"]);
                    if (archiveSeen || !SamePath(full, Path.Combine(root, "generated-native.zip")) || GetString(archive, "name") != "generated-native.zip" ||
                        size != declared || hash != GetString(archive, "sha256") || size > (1L << 30) + (4L << 20))
                        throw new InvalidOperationException("Native archive binding changed or exceeded its fixed cap.");
                    archiveSeen = true;
                }
                else if (kind == "execution-evidence")
                {
                    if (!full.StartsWith(prefix, StringComparison.OrdinalIgnoreCase) || !required.Remove(name) || size > (64L << 20))
                        throw new InvalidOperationException("Native execution evidence namespace changed.");
                    if ((name == "execution.json" && hash != GetString(source, "execution_receipt_sha256")) ||
                        (name == "SKYRIM-MODOPS-GENERATION" && !SamePath(full, Path.Combine(executionRoot, name))))
                        throw new InvalidOperationException("Native execution receipt/marker binding changed.");
                }
                else throw new InvalidOperationException("Unknown native binding kind.");
                total += size; if (total > (2L << 30)) throw new InvalidOperationException("Native admission bindings exceed their separate two-GiB cap.");
                CheckArtifactDirectory(Path.GetDirectoryName(path)); CheckPlainFile(path, "native admission evidence");
                if (BoundedNativeHash(path, size) != hash) throw new InvalidOperationException("Bound native admission bytes changed: " + path);
            }
            if (!archiveSeen || required.Count != 0) throw new InvalidOperationException("Native admission evidence is incomplete.");
        }

        static string BoundedNativeHash(string path, long size)
        {
            using (FileStream stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read))
            using (SHA256 sha = SHA256.Create())
            {
                if (stream.Length != size) throw new InvalidOperationException("Native evidence size changed before hashing.");
                byte[] buffer = new byte[1024 * 1024]; long left = size;
                while (left > 0)
                {
                    int n = stream.Read(buffer, 0, (int)Math.Min(left, buffer.Length));
                    if (n == 0) throw new InvalidOperationException("Native evidence shortened during hashing.");
                    sha.TransformBlock(buffer, 0, n, buffer, 0); left -= n;
                }
                sha.TransformFinalBlock(new byte[0], 0, 0);
                if (stream.Length != size) throw new InvalidOperationException("Native evidence length changed during hashing.");
                return BitConverter.ToString(sha.Hash).Replace("-", "").ToLowerInvariant();
            }
        }

        [System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode, SetLastError = true)]
        static extern uint QueryDosDeviceW(string name, StringBuilder target, uint size);
        [System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode, SetLastError = true)]
        static extern Microsoft.Win32.SafeHandles.SafeFileHandle CreateFileW(string name, uint access, uint share, IntPtr security, uint creation, uint flags, IntPtr template);
        [System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode, SetLastError = true)]
        static extern uint GetFinalPathNameByHandleW(Microsoft.Win32.SafeHandles.SafeFileHandle handle, StringBuilder path, uint size, uint flags);

        static string NativePhysicalPath(string path)
        {
            string full = Path.GetFullPath(path), root = Path.GetPathRoot(full);
            // SUBST hides physical ancestors. Permit ordinary local volume drives only.
            if (root.Length != 3 || root[1] != ':' || root[2] != '\\' || !char.IsLetter(root[0]))
                throw new InvalidOperationException("Native paths require ordinary local volume drives.");
            StringBuilder device = new StringBuilder(32768);
            if (QueryDosDeviceW(root.Substring(0, 2), device, (uint)device.Capacity) == 0)
                throw new InvalidOperationException("Cannot establish native path drive identity.");
            const string prefix = @"\Device\HarddiskVolume";
            string identity = device.ToString();
            if (!identity.StartsWith(prefix, StringComparison.Ordinal) || identity.Length == prefix.Length)
                throw new InvalidOperationException("Native paths cannot use aliased drive namespaces.");
            for (int i = prefix.Length; i < identity.Length; i++)
                if (identity[i] < '0' || identity[i] > '9')
                    throw new InvalidOperationException("Native paths cannot use aliased drive namespaces.");
            Stack<string> missing = new Stack<string>();
            string existing = full;
            while (!NativeProbeAttributes(existing).HasValue)
            {
                string name = Path.GetFileName(existing), parent = Path.GetDirectoryName(existing);
                if (name.Length == 0 || string.IsNullOrEmpty(parent))
                    throw new InvalidOperationException("Native path has no observable parent.");
                missing.Push(name); existing = parent;
            }
            for (DirectoryInfo d = new DirectoryInfo(existing); d != null; d = d.Parent)
            {
                FileAttributes? attributes = NativeProbeAttributes(d.FullName);
                if (!attributes.HasValue || (attributes.Value & FileAttributes.ReparsePoint) != 0)
                    throw new InvalidOperationException("Native path ancestry is missing or linked.");
            }
            // Resolve short-name and alternate drive-letter aliases for comparisons.
            // Zero desired access; directory-capable, no-follow, existing-only handle.
            using (Microsoft.Win32.SafeHandles.SafeFileHandle handle = CreateFileW(existing, 0, 7, IntPtr.Zero, 3, 0x02200000, IntPtr.Zero))
            {
                if (handle.IsInvalid) throw new InvalidOperationException("Cannot resolve native path identity.");
                StringBuilder resolved = new StringBuilder(32768);
                uint length = GetFinalPathNameByHandleW(handle, resolved, (uint)resolved.Capacity, 2); // normalized NT volume path
                if (length == 0 || length >= resolved.Capacity)
                    throw new InvalidOperationException("Cannot resolve bounded native path identity.");
                string physical = resolved.ToString().TrimEnd('\\');
                if (!physical.StartsWith(identity + "\\", StringComparison.OrdinalIgnoreCase) && !string.Equals(physical, identity, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException("Native drive identity changed during inspection.");
                while (missing.Count != 0) physical += "\\" + missing.Pop();
                return physical;
            }
        }

        static void NativeRejectOverlap(string workspace, string other, string label)
        {
            string a = NativePhysicalPath(workspace).TrimEnd('\\'), b = NativePhysicalPath(other).TrimEnd('\\');
            if (string.Equals(a, b, StringComparison.OrdinalIgnoreCase) || a.StartsWith(b + "\\", StringComparison.OrdinalIgnoreCase) || b.StartsWith(a + "\\", StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("Native workspace physically overlaps " + label + ".");
        }

        static FileAttributes? NativeProbeAttributes(string path)
        {
            try { return File.GetAttributes(path); }
            catch (FileNotFoundException) { return null; }
            catch (DirectoryNotFoundException) { return null; }
            // Access errors and all other failures propagate; Exists() would hide them.
        }

        static bool NativeDirectoryMarker(string path)
        {
            FileAttributes? attributes = NativeProbeAttributes(path);
            return attributes.HasValue && (attributes.Value & (FileAttributes.Directory | FileAttributes.ReparsePoint)) != 0;
        }

        static void RejectNativeProtectedAncestry(string path)
        {
            NativePhysicalPath(path); // reject namespaces that hide protected ancestors
            // Mirror ni_protected_ancestry_guard; marker presence is sufficient, even
            // if it is a directory/link or its contents are corrupt. Never open it.
            for (DirectoryInfo d = new DirectoryInfo(Path.GetFullPath(path)); d != null; d = d.Parent)
            {
                FileAttributes? attributes = NativeProbeAttributes(d.FullName);
                if (attributes.HasValue && (attributes.Value & FileAttributes.ReparsePoint) != 0)
                    throw new InvalidOperationException("Native workspace ancestry contains a reparse point.");
                foreach (string marker in new[] { ".modops-acquisition-cache", "SKYRIM-MODOPS-PANDORA-TOOL", "SKYRIM-MODOPS-GENERATION", "ModOrganizer.ini", "SkyrimSE.exe" })
                    if (NativeProbeAttributes(Path.Combine(d.FullName, marker)).HasValue)
                        throw new InvalidOperationException("Native workspace overlaps protected marker ancestry: " + marker);
                if (NativeDirectoryMarker(Path.Combine(d.FullName, "mods")) && NativeDirectoryMarker(Path.Combine(d.FullName, "profiles")))
                    throw new InvalidOperationException("Native workspace overlaps MO2-like ancestry.");
            }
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
        void CheckReportedNativeFile(Dictionary<string, object> report, string path, string digest, long size)
        {
            CheckPlainFile(path, "reported native artifact");
            if (!IsWithin(runDir, path) || digest.Length != 64 || !IsLowerHex(digest) || new FileInfo(path).Length != size || ReportOutputHash(report, path) != digest)
                throw new InvalidOperationException("Reported native artifact bytes/binding differ.");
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
            // Checked before any IO: a sealed run is never written again, by a status update, callback, configuration call, cancellation or result.
            if (sealedCompleted) throw new InvalidOperationException("This completed run is sealed for the observation hand-over; its state is never written again.");
            Json.WriteObject(StatePath, state);
        }

        // Seals a run that really finished: phase complete, no in-memory active step and the state's own active object an empty dictionary. It is true
        // even where CompleteStep returned false (an audit, an empty localization export or a semantic NO_CHANGE end complete that way). It performs no IO of
        // any kind: the final Save of CompleteStep has already finished, and from here no method of this instance writes the state file again.
        public bool SealCompleted()
        {
            if (Phase != "complete" || active != null) return false;
            object raw;
            Dictionary<string, object> held = state.TryGetValue("active", out raw) ? AsMap(raw) : null;
            if (held == null || held.Count != 0) return false;
            sealedCompleted = true;
            return true;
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
