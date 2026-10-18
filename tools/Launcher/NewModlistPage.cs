// Fresh-list UI: fixed-input commands are built by NewModlistRun, never by editable command text.
using System;
using System.Collections.Generic;
using System.IO;
using System.Windows.Forms;

namespace SkyrimModOps
{
    public partial class MainForm
    {
        NewModlistRun newList;
        bool newListStepStarting, newListPrepareInputs;
        // Ephemeral, default off, never saved or inferred: the optional game-Data loose provider (materializer receipt v2). A new run freezes it (strict boolean in
        // its own state); a resumed run uses its frozen value and ignores this box. The manual native panel has its own explicit box for an existing v2 root.
        bool newListGameDataProvider, generationGameDataProvider;
        // Independent default-off packed choices: frozen for a new run, explicit for an existing v3/v4 root on the manual card.
        bool newListMaterializerPackedInputs, generationPackedInputs;
        string newListMo2, newListGame;
        string newListCandidates = "", newListRequest = "", newListLocal = "", newListTrial = "ModOps New Trial";
        string newListStateFile = "", newListLastMessage = "", newListPatchRules = "", newListLocalizationRules = "";
        string newListNativeBaseline = "", newListNativeReview = "", newListNativeWorkspace = "";
        string localizationQueueRoot = "", localizationTranslated = "";
        bool newListLocalizationBinary, newListLocalizationInline, newListLocalizationPackedPrecedence, newListLocalizationPackedInterface;
        string newListLocalizationEncoding = "";
        string newListInlinePlugins = "";   // one plugin file name per line; blank = every eligible plugin
        string newListFontSelection = "";
        string discoveryRequest = "", discoveryPrevious = "", discoverySnapshot = "";
        TextBox discoveryPreviousBox, discoverySnapshotBox;
        string semanticReceipt = "", semanticRules = "";
        string lifecycleBefore = "", lifecycleAfter = "", lifecycleRequest = "";
        string compositionAddon = "", compositionRequest = "";
        string candidateReview = "", candidateEvidenceRoot = "", candidateProvenanceIndex = "";
        TextBox newListCandidatesBox, candidateReviewBox, candidateEvidenceBox;
        string researchSnapshot = "";
        TextBox researchBox;
        Label researchLabel;
        string admissionReceipt = "", admissionRoot = "", admissionReview = "", sourceAdmission = "";
        string generationTool = "", generationMaterialized = "", generationContext = "", generationOutput = "";
        string generationReview = "", generationBaseline = "", generationPlan = "", generationIntent = "", generationPackage = "";
        // Trial-feedback reader: explicit paths and, in the ordinary pinned mode, caller-supplied digests. The ephemeral opt-in checkbox
        // (default off, never saved) switches to the locally observed, unpinned diagnostic mode, which sends no digest. Never saved with a
        // run, never read, hashed or attached by the UI; the backend keeps every baseline-first, alias/device/reparse/size and protection guard.
        string trialFeedbackReceipt = "", trialFeedbackLaunch = "", trialFeedbackResultSha = "", trialFeedbackVerdictSha = "";
        bool trialFeedbackObserved = false;
        string trialFeedbackBaseline = "", trialFeedbackRules = "";
        // Ephemeral like the other fields: the existing output subfolder the destination files are named in, never saved with a run and
        // never read from a document. The destination parent must be strictly below the evidence root, so this field is required.
        string trialFeedbackOutputFolder = "";
        // Saved-run inspection: two more ephemeral fields (the saved feedback document and its stage report). The run state field is the resume
        // card's newListStateFile and the baseline is trialFeedbackBaseline above; none is saved with a run, read, hashed or parsed by the UI.
        string trialFeedbackDocument = "", trialFeedbackStageReport = "";
        // Explicit trial-bound observed launch (the producer entry on the same card): the receipt and baseline are the reader's own fields above. These are the
        // two extra ephemeral inputs, both initially blank, never saved, inferred, defaulted to a QA/formal profile or read by the UI.
        // Requested output paths are logged only; a callback never replaces the reader's launch-folder field.
        string trialLaunchProfile = "", trialLaunchAdmission = "";
        // Connected observe/inspect pair (the same card): the run state is the resume card's newListStateFile and the baseline is
        // trialFeedbackBaseline above; the profile and admission are the observed-launch fields. Nothing is loaded, hashed, read or
        // adopted by the UI. The consent box and the inspect session ID are ephemeral like the other fields: never saved, inferred,
        // auto-filled or silently ticked, and a new run never inherits them.
        bool trialObserveConsent = false;
        string trialObserveSession = "";
        Label newListMessage;

        static string NewListText(string zh, string en) { return Lang.English ? en : zh; }

        static Button NewListButton(string text, Action action, bool primary)
        {
            Button button = primary ? Theme.Primary(text) : Theme.Secondary(text);
            button.Click += delegate { action(); };
            return button;
        }

        TextBox NewListPath(FlowLayoutPanel parent, int width, string title, string value, bool folder, Action<string> changed)
        {
            parent.Controls.Add(Theme.Muted(title, width - Ui.S(28)));
            FlowLayoutPanel row = new FlowLayoutPanel { AutoSize = true, WrapContents = false, Width = width - Ui.S(28) };
            TextBox box = new TextBox { Text = value, Width = Math.Max(Ui.S(200), width - Ui.S(150)), Tag = "flex" };
            box.TextChanged += delegate { changed(box.Text); };
            row.Controls.Add(box);
            row.Controls.Add(NewListButton(NewListText("瀏覽…", "Browse…"), delegate
            {
                if (Occupied) { Log(Lang.T("busy")); return; }
                if (folder)
                {
                    using (FolderBrowserDialog d = new FolderBrowserDialog { SelectedPath = box.Text })
                    { if (d.ShowDialog(this) == DialogResult.OK) { box.Text = d.SelectedPath; } }
                }
                else
                {
                    using (OpenFileDialog d = new OpenFileDialog { Filter = "JSON/JSONL (*.json;*.jsonl)|*.json;*.jsonl", CheckFileExists = true })
                    { if (d.ShowDialog(this) == DialogResult.OK) { box.Text = d.FileName; } }
                }
            }, false));
            parent.Controls.Add(row);
            return box;
        }

        void NewModlistPage(FlowLayoutPanel root, int width)
        {
            root.Controls.Add(Theme.Muted(NewListText(
                "偵測硬體 → 規劃 → 取得檔案 → 建立隔離試驗 → 稽核。只使用已審核的候選目錄，不會替你捏造評分或效能數據。",
                "Detect hardware → plan → acquire files → create an isolated trial → audit. Supply a reviewed catalogue; this does not invent scores or performance evidence."), width));
            if (discoveryPrevious.Length == 0 && discoverySnapshot.Length == 0)
            {
                object lastSnapshot;
                if (state.TryGetValue("discovery.last_snapshot", out lastSnapshot) && lastSnapshot is string && File.Exists((string)lastSnapshot))
                { discoveryPrevious = (string)lastSnapshot; discoverySnapshot = (string)lastSnapshot; }
            }
            FlowLayoutPanel discovery = Theme.Card(root, NewListText("社群候選發現與追蹤", "Community candidate discovery and tracking"), width);
            discovery.Controls.Add(Theme.Muted(NewListText(
                "依搜尋與追蹤清單取得公開 Nexus 或 GitHub 資料，保留每次快照與版本／檔案變化。只匯入明確選定的檔案；搜尋排名不當作品質分數。",
                "Capture public Nexus or GitHub metadata from source-specific search/watch requests, retaining snapshots and changes. Only explicitly selected files enter intake; search rank is not quality."), width - Ui.S(28)));
            NewListPath(discovery, width, NewListText("發現請求（discovery request JSON）", "Discovery request (JSON)"), discoveryRequest, false,
                delegate(string v) { discoveryRequest = v; });
            discoveryPreviousBox = NewListPath(discovery, width, NewListText("前次快照（選填，用於續查與比較）", "Previous snapshot (optional, resume/compare)"), discoveryPrevious, false,
                delegate(string v) { discoveryPrevious = v; });
            discoverySnapshotBox = NewListPath(discovery, width, NewListText("匯入來源快照（含明確檔案選擇）", "Snapshot to import (explicit file selections)"), discoverySnapshot, false,
                delegate(string v) { discoverySnapshot = v; });
            FlowLayoutPanel discoveryActions = Theme.Row();
            discoveryActions.Controls.Add(NewListButton(NewListText("規劃搜尋（不連線）", "Plan search (offline)"), delegate { RunCandidateDiscovery(false); }, false));
            discoveryActions.Controls.Add(NewListButton(NewListText("抓取／刷新來源", "Fetch / refresh sources"), delegate { RunCandidateDiscovery(true); }, false));
            discoveryActions.Controls.Add(NewListButton(NewListText("匯入選定檔案（未審核）", "Import selected files (unreviewed)"), ImportDiscoveredCandidates, false));
            discovery.Controls.Add(discoveryActions);
            discovery.Controls.Add(Theme.Muted(NewListText(
                "不會下載模組、登入、安裝或修改 MO2。匯入結果仍須完成來源、權利、相容性與評分資料；未審核目錄不能啟動配單。",
                "No mod download, login, installation or MO2 writes. Imported candidates still need provenance, rights, compatibility and ranking evidence before planning."), width - Ui.S(28)));
            FlowLayoutPanel card = Theme.Card(root, NewListText("新配單輸入", "Fresh-list inputs"), width);
            newListCandidatesBox = NewListPath(card, width, NewListText("候選目錄（未審核目錄可先使用下方證據審查）", "Candidate catalogue (unreviewed inputs need evidence review below)"), newListCandidates, false,
                delegate(string v) { newListCandidates = v; RebindResearch(); });
            candidateReviewBox = NewListPath(card, width, NewListText("明確的候選審查 dossier JSON（選用）", "Explicit candidate review dossier JSON (optional)"), candidateReview, false,
                delegate(string v) { candidateReview = v; });
            candidateEvidenceBox = NewListPath(card, width, NewListText("審查證據資料夾（含原始來源擷取）", "Review evidence folder (including original source captures)"), candidateEvidenceRoot, true,
                delegate(string v) { candidateEvidenceRoot = v; });
            NewListPath(card, width, NewListText("來源出處索引 JSON（選填；產生草稿時自動複製來源證據）", "Provenance index JSON (optional; copies source evidence when drafting)"), candidateProvenanceIndex, false,
                delegate(string v) { candidateProvenanceIndex = v; });
            card.Controls.Add(Theme.Muted(NewListText(
                "索引為 {\"schema\":\"modops.candidate-provenance-inputs.v1\",\"sources\":[{\"kind\":\"observations\"|\"reviewed-catalogue\",\"path\":\"相對路徑\"}]}。路徑須為索引所在資料夾之下、以 / 分隔的相對檔案；不接受絕對路徑、..、連結或別名。選用後，草稿會在本次新資料夾內另建證據資料夾，離線重新匯入並核對每個候選列、複製原始來源位元組，僅填入證據與出處參照；不連線、不審讀內容、不批准任何事。",
                "The index is {\"schema\":\"modops.candidate-provenance-inputs.v1\",\"sources\":[{\"kind\":\"observations\"|\"reviewed-catalogue\",\"path\":\"relative/path\"}]}. Each path is a relative, slash-separated file below the index's own folder: no absolute path, .., link or alias. When chosen, the draft also creates a new evidence folder inside this run's new folder, re-imports every source offline, checks each candidate row, copies the exact source bytes and fills only evidence/provenance references. No network, no reading of content for meaning, no approval."), width - Ui.S(28)));
            researchBox = NewListPath(card, width, NewListText("作者來源研究快照 JSON（選填；需同時提供來源出處索引）", "Author-source research snapshot JSON (optional; needs the provenance index)"), researchSnapshot, false,
                delegate(string v) { researchSnapshot = v; RefreshResearchLabel(); });
            FlowLayoutPanel researchActions = Theme.Row();
            researchActions.Controls.Add(NewListButton(NewListText("擷取作者來源（連線）", "Capture author sources (network)"), RunCandidateResearch, false));
            card.Controls.Add(researchActions);
            researchLabel = Theme.Muted("", width - Ui.S(28));
            card.Controls.Add(researchLabel);
            RefreshResearchLabel();
            card.Controls.Add(Theme.Muted(NewListText(
                "作者來源研究（選填）：只有明確按下『擷取作者來源（連線）』才會連線，讀取公開 GitHub／Nexus 上作者自己寫的文字（發行說明、標籤所指提交上的 README 與授權檔、Nexus 模組摘要、所選檔案說明與需求），並保存為與目前候選目錄逐列綁定的快照。這些只是未經驗證的作者說法：不是來源出處、不是審查文件，也不是權利、相容性或排名的判斷；儲存庫授權檔不授予模組封裝、字型或原生負載任何權利。不下載模組檔案、不登入、不跟隨文字中的連結、不修改 MO2，也不會自動執行或隨目錄選擇而連線。Nexus 模組層欄位是目前頁面內容，檔案說明只屬所選檔案，所選舊檔版本不一定等於最新模組版本；需求項目不代表已滿足，與目錄中模組的比對只是編號相符。本機、其他社群或沒有明確來源選擇器的候選會列為不支援缺口，超過上限的列標為待處理，不會被省略。無法確認的來源列為「無法取得」，已確認身分但未保留文字的列為「僅確認身分」；只有每一列都已擷取的快照才是 CAPTURED，其餘一律是部分、未審查的 PARTIAL 快照，不是完整研究。快照只能與來源出處索引一起用於草稿（v2：草稿與證據資料夾複製此快照並記錄每個候選的參照）；審查聲明、審查文件與八類判斷仍須由人完成。既有 v1 流程不受影響。僅原始碼，未經測試；尚未涵蓋實際語義解讀。",
                "Author-source research (optional): only the explicit 'Capture author sources (network)' button connects, and only to read the author's own public GitHub/Nexus text (release notes, README and licence at the commit the tag resolves to, the Nexus mod summary, the selected file's description and requirements), keeping it as a snapshot bound row by row to the current catalogue. These are unverified author assertions: not source provenance, not a review document, and no rights, compatibility or ranking judgment; a repository licence grants nothing for the packaged mod, fonts or native payloads. No mod download, login, link-following, MO2 write, autorun or catalogue-selection side effect. Nexus mod-level fields are the current mod page, the file description belongs to the selected file only, and a selected old file need not match the latest mod version; a requirement is never resolved, and matching a catalogue mod is only an id match. Local, other-community or inexact-selector candidates are listed as unsupported gaps and rows beyond the limit as pending, never dropped. A source that cannot be confirmed is listed as unavailable and a confirmed identity with no kept text as identity-only; only a snapshot with every row captured is CAPTURED, anything else is a PARTIAL, unreviewed snapshot, never complete research. A snapshot is used only together with the provenance index for a draft (v2: the draft and evidence folder copy the exact snapshot and record per-candidate references); the owner/controller declaration, review documents and eight assessments remain a person's work. The v1 workflow is unchanged. Source only, untested; no actual semantic reading is included."), width - Ui.S(28)));
            FlowLayoutPanel reviewActions = Theme.Row();
            reviewActions.Controls.Add(NewListButton(NewListText("產生未授權審查草稿", "Prepare non-authorizing review draft"), RunCandidateReviewDraft, false));
            reviewActions.Controls.Add(NewListButton(NewListText("記錄審查並選用新目錄", "Record review and select new catalogue"), RunCandidateReview, false));
            card.Controls.Add(reviewActions);
            card.Controls.Add(Theme.Muted(NewListText(
                "草稿只列出來源列雜湊與空白欄位（審查聲明為 false），需由人工補齊真實證據與聲明；草稿不授權任何事，也不會替換上方目錄。",
                "The draft only lists exact source-row hashes and blank fields (attestation false); a person must complete real evidence and declarations. A draft authorizes nothing and never replaces the catalogue above."), width - Ui.S(28)));
            card.Controls.Add(Theme.Muted(NewListText(
                "只套用已完成的明確審查：核對來源列、證據雜湊及八類判斷，不會捏造權利、相容性、排名或實測資料。成功後只選用新的候選目錄，不會開始安裝；規劃與遊戲驗收仍獨立。",
                "Applies an explicit completed review: source rows, evidence hashes and eight assessment topics. Never invents rights, compatibility, rankings or measurements. Success selects only the new catalogue; it does not start installation or establish runtime acceptance."), width - Ui.S(28)));
            NewListPath(card, width, NewListText("需求與預算（request JSON）", "Requirements and budgets (request JSON)"), newListRequest, false,
                delegate(string v) { newListRequest = v; });
            NewListPath(card, width, NewListText("本機下載資料夾（選填）", "Local download folder (optional)"), newListLocal, true,
                delegate(string v) { newListLocal = v; });
            card.Controls.Add(Theme.Muted(NewListText("新試驗設定檔標籤", "New trial profile label"), width - Ui.S(28)));
            TextBox trial = new TextBox { Text = newListTrial, Width = width - Ui.S(44) };
            trial.TextChanged += delegate { newListTrial = trial.Text; };
            card.Controls.Add(trial);
            card.Controls.Add(Theme.Muted(NewListText(
                "目標使用「設定」頁的 MO2；不會改寫既有設定檔或交給舊清單更新流程。執行會下載可自動取得的檔案並安裝到新試驗。登入、權限或缺件仍會停下並保留原因。",
                "Uses the MO2 target in Settings, never the legacy update cycle or an existing profile. This downloads available files and installs into a new trial. Login, entitlement or missing-file requirements remain visible stops."), width - Ui.S(28)));
            CheckBox prepareInputs = new CheckBox { AutoSize = true, Checked = newListPrepareInputs,
                Text = NewListText("稽核 PASS 後自動準備隔離生成輸入（不執行生成器）", "After audit PASS, prepare isolated generation inputs (no generator execution)") };
            prepareInputs.CheckedChanged += delegate { newListPrepareInputs = prepareInputs.Checked; };
            card.Controls.Add(prepareInputs);
            CheckBox gameDataProvider = new CheckBox { AutoSize = true, Checked = newListGameDataProvider,
                Text = NewListText("選填（預設關閉）：另以遊戲 Data 資料夾內三個範圍資料夾（Nemesis_Engine、Pandora_Engine、meshes）的散裝檔案作為最低順位提供者（僅實體散裝檔案；需要上方的輸入準備）",
                    "Optional (default off): also use the plain loose files of the three scope folders (Nemesis_Engine, Pandora_Engine, meshes) in the game's own Data folder as the lowest-ranked provider (physical loose files only; needs input preparation above)") };
            gameDataProvider.CheckedChanged += delegate { newListGameDataProvider = gameDataProvider.Checked; };
            card.Controls.Add(gameDataProvider);
            card.Controls.Add(Theme.Muted(NewListText(
                "來源只取自目標 MO2 的 ModOrganizer.ini 之 gamePath；不開啟 BSA/BA2 封裝，不讀登錄檔或預設路徑，也不寫入遊戲資料夾。這只是實體散裝檔案視圖：封裝內容、引擎封裝／INI 優先順序與 MO2 虛擬檔案系統的視圖都沒有讀取，也未建模，來源是否為原版亦未確立。這些檔案的權利一律「未知」：只要有任何一列來自遊戲資料夾（即使被模組覆蓋或位元組相同），原生執行就會被擋下，沒有任何勾選或核准會授予第三方權利。內容不同或名稱大小寫有歧義會直接拒絕，不會推測優先順序。此選擇在建立流程時凍結，續跑沿用，不會改用另一種模式。僅原始碼，未經測試；不是完整自動化。",
                "The source comes only from the target MO2's ModOrganizer.ini gamePath; no BSA/BA2 container is opened, no registry or default location is read, and nothing in the game folder is written. This is the physical loose-file view only: packed contents, engine archive/INI priority and the MO2 virtual file system view are neither read nor modelled, and vanilla provenance is not established. The rights of these files are always UNKNOWN: any single row from the game's Data folder (even one shadowed by a mod or byte-identical to it) holds native execution, and no checkbox or approval grants third-party rights. Differing bytes or ambiguous name spellings are refused outright; no precedence is guessed. The choice is frozen when the run is created and a resume keeps it, never switching to the other mode. Source only, untested; not full automation."), width - Ui.S(28)));
            CheckBox materializerPackedInputs = new CheckBox { AutoSize = true, Checked = newListMaterializerPackedInputs,
                Text = NewListText("選填（預設關閉）：以封存優先模型解析並實體化試驗模組 BSA 封存檔內的範圍內成員（未經實機驗證）",
                    "Optional (default off): materialize in-scope members of trial-mod BSA archives resolved by the archive precedence model (runtime-unqualified)") };
            materializerPackedInputs.CheckedChanged += delegate { newListMaterializerPackedInputs = materializerPackedInputs.Checked; };
            card.Controls.Add(materializerPackedInputs);
            card.Controls.Add(Theme.Muted(NewListText(
                "封存成員仍是該模組自己的內容，不會授予新的權利。封存優先模型未經引擎驗證；含未知成員或無法解決的來源衝突會拒絕整個流程。需先選擇隔離輸入準備，或填寫原生階段基準；開始前固定選擇，續跑不採用目前勾選狀態，生成／原生階段會重複傳入同一選項（預設 256 MiB）。僅原始碼，未建置、未經測試，不代表實機驗收。",
                "Packed members are that mod's own content, not a new rights grant. The archive precedence model is not engine-verified; archives with unknown members or unresolved ties refuse the run. Choose input preparation or supply a native-stage baseline first. The choice is frozen before the first stage; resume ignores the current box and generation/native stages repeat the option (default 256 MiB). Source-only, unbuilt and untested; not runtime acceptance."), width - Ui.S(28)));
            NewListPath(card, width, NewListText("原生階段正式存檔基準（選填；啟用隔離準備與審查停點）", "Native-stage formal baseline (optional; enables isolated preparation and review stops)"), newListNativeBaseline, false,
                delegate(string v) { newListNativeBaseline = v; });
            NewListPath(card, width, NewListText("新的短路徑原生工作目錄（選填；父目錄須存在，目標不得存在）", "New short native workspace (optional; existing parent, absent target)"), newListNativeWorkspace, true,
                delegate(string v) { newListNativeWorkspace = v; });
            card.Controls.Add(Theme.Muted(NewListText(
                "留白會在工具的資料目錄下 g 子目錄建立獨立工作目錄；完整路徑太長會拒絕。可瀏覽父目錄後手動附加新的短資料夾名稱。此路徑只在新流程建立時固定，續跑沿用已儲存路徑，不會搬移或清除舊產物。",
                "Blank creates a separate workspace below the toolkit data directory's g subfolder; excessive full paths are refused. Browse to an existing parent, then append a new short folder name. New runs freeze this path; resume uses the saved path and never moves or clears retained output."), width - Ui.S(28)));
            card.Controls.Add(Theme.Muted(NewListText("原生流程會停在真實審查及獨立單次執行動作；準備完成、續跑或附上審查，都不會自動執行生成器。產物保持未驗收。",
                "Native stages stop for a real review and a separate one-invocation action. Preparation, resume or attaching a review never autoruns the generator. Output remains unaccepted."), width - Ui.S(28)));
            NewListPath(card, width, NewListText("流程補丁規則（選填；僅產生隔離產物，不啟用）", "Pipeline patch rules (optional; isolated artifact only, no activation)"), newListPatchRules, false,
                delegate(string v) { newListPatchRules = v; });
            NewListPath(card, width, NewListText("繁中規則（選填啟用自動翻譯；使用已設定提供者）", "Localization rules (optional; enables translation with configured provider)"), newListLocalizationRules, false,
                delegate(string v) { newListLocalizationRules = v; });
            NewListPath(card, width, NewListText("字型選擇 JSON（選填；僅靜態字碼表檢查，不挑選、取得或安裝字型）", "Font selection JSON (optional; static code-table check only, never selects, acquires or installs a font)"), newListFontSelection, false,
                delegate(string v) { newListFontSelection = v; });
            card.Controls.Add(Theme.Muted(NewListText(
                "選填：明確指定一份字型選擇 JSON（schema modops.font-selection.v1：Interface 底下單一 fontconfig 的收據相對路徑，加上不重複的別名；不會猜測預設設定或語言）。只做靜態檢查：以收據已知的散裝檔依優先順序解析該設定與其字型庫，回報每個所選別名之字碼表是否包含譯文所需的字元。這只是有條件的設定選擇與字碼表成員資格，不是字形、算繪、版面、遊戲實際使用的字型、文字與別名的對應、翻譯品質或整體語言涵蓋；勾選以「封存優先模型」處理封存介面的選項時，試驗模組 BSA 封存檔內的設定與字型庫可能由未經實機驗證的模型解析，但須沒有散裝副本、模型結果已解析、封存檔非以基礎主檔命名，且符合編解碼器上限（超過編解碼器 16 MiB 成員上限的字型庫仍列為未解析）；基礎遊戲、Creation Club 與其他提供者不會被解析，不支援的格式、指令與有歧義的同名字型會明確列為缺口，空語料不算通過。不會取得、修改、安裝或啟用任何字型，也不構成審核或准入；選擇檔與規則一起固定，匯出與建立必須使用同一個檔案。需實機審查，未經測試。",
                "Optional: name one font-selection JSON (schema modops.font-selection.v1: the receipt-relative path of ONE fontconfig below Interface plus distinct aliases; no default config or language is guessed). Static check only: that config and its libraries are resolved as receipt-known loose winners by receipt priority, and for each selected alias the code table of the uniquely matching embedded font is compared with the characters the translations need. This is a conditional config selection and code-table membership, not glyph shapes, rendering, layout, the font the game really uses, text-to-alias mapping, translation quality or full-language coverage; with the archive precedence model packed-interface box ticked, config and libraries packed in trial-mod BSA archives may be resolved by the runtime-unqualified model only when there is no loose copy, the model outcome is resolved, the archive is not base-master-named and codec limits are met (libraries over the codec's 16 MiB member limit remain unresolved); base-game, Creation Club and other providers are not resolved, and unsupported formats, directives and ambiguous same-family fonts are listed as explicit gaps; an empty corpus is never a pass. No font is acquired, changed, installed or enabled, and the result is neither review nor admission. The file is frozen with the rules, and export and build must use the same file. Needs real review; untested source."), width - Ui.S(28)));
            card.Controls.Add(Theme.Muted(NewListText(
                "僅翻譯收據範圍內且具修改／翻譯權的散裝文字表，輸出隔離覆蓋檔；帳號、額度、遊戲執行中與驗證器限制不會略過。",
                "Only receipt-known loose tables with modification/translation rights are queued. Output is an isolated overlay; account, quota, running-game and validator safeguards remain enforced."), width - Ui.S(28)));
            CheckBox localizationBinary = new CheckBox { AutoSize = true, Checked = newListLocalizationBinary,
                Text = NewListText("同時處理外掛字串表（STRINGS/DLSTRINGS/ILSTRINGS；散裝，或在 <外掛>.bsa／<外掛> - Textures.bsa 內；需明確指定來源編碼規則）",
                    "Also process plugin string tables (STRINGS/DLSTRINGS/ILSTRINGS, loose or in <plugin>.bsa / <plugin> - Textures.bsa; explicit source encoding rule required)") };
            if (!newListLocalizationBinary) newListLocalizationPackedPrecedence = false;
            CheckBox localizationPackedPrecedence = new CheckBox { AutoSize = true, Checked = newListLocalizationPackedPrecedence, Enabled = newListLocalizationBinary,
                Text = NewListText("以封存檔優先模型解決字串表來源衝突（未經實機驗證）",
                    "Resolve string-table source ties with the archive precedence model (runtime-unqualified)") };
            localizationPackedPrecedence.CheckedChanged += delegate { newListLocalizationPackedPrecedence = localizationPackedPrecedence.Checked; };
            CheckBox localizationPackedInterface = new CheckBox { AutoSize = true, Checked = newListLocalizationPackedInterface, Enabled = true,
                Text = NewListText("同時翻譯封存檔內的 MCM/UI 翻譯檔（封存優先模型，未經實機驗證）",
                    "Also translate MCM/UI translation files packed in archives (archive precedence model, runtime-unqualified)") };
            localizationPackedInterface.CheckedChanged += delegate { newListLocalizationPackedInterface = localizationPackedInterface.Checked; };
            CheckBox localizationInline = new CheckBox { AutoSize = true, Checked = newListLocalizationInline,
                Text = NewListText("改為處理未本地化外掛的內嵌文字（名稱、描述、書籍、任務日誌／目標、對話回應／提示；與字串表為不同流程，需明確指定來源編碼規則）",
                    "Instead process allowlisted inline text of non-localized plugins (names, descriptions, books, quest logs/objectives, dialogue responses/prompts; a separate run from string tables, explicit source encoding rule required)") };
            TextBox inlinePluginsBox = new TextBox { Multiline = true, AcceptsReturn = true, ScrollBars = ScrollBars.Vertical, WordWrap = false,
                Text = newListInlinePlugins, MaxLength = 40001, Width = Math.Max(Ui.S(200), Math.Min(Ui.S(420), width - Ui.S(60))), Height = Ui.S(96),
                Enabled = newListLocalizationInline };
            inlinePluginsBox.TextChanged += delegate { newListInlinePlugins = inlinePluginsBox.Text; };
            ComboBox localizationEncoding = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = Ui.S(220) };
            localizationEncoding.Items.AddRange(new object[] { "", "utf-8", "windows-1252" });
            localizationEncoding.SelectedItem = newListLocalizationEncoding;
            localizationEncoding.Enabled = newListLocalizationBinary || newListLocalizationInline;
            localizationBinary.CheckedChanged += delegate
            {
                newListLocalizationBinary = localizationBinary.Checked;
                if (localizationBinary.Checked) localizationInline.Checked = false;
                localizationPackedPrecedence.Enabled = newListLocalizationBinary;
                if (!newListLocalizationBinary) localizationPackedPrecedence.Checked = false;
                localizationEncoding.Enabled = newListLocalizationBinary || newListLocalizationInline;
            };
            localizationInline.CheckedChanged += delegate
            {
                newListLocalizationInline = localizationInline.Checked;
                if (localizationInline.Checked) localizationBinary.Checked = false;
                localizationEncoding.Enabled = newListLocalizationBinary || newListLocalizationInline;
                inlinePluginsBox.Enabled = newListLocalizationInline;
            };
            localizationEncoding.SelectedIndexChanged += delegate { newListLocalizationEncoding = localizationEncoding.SelectedItem as string ?? ""; };
            card.Controls.Add(localizationBinary);
            card.Controls.Add(localizationPackedPrecedence);
            card.Controls.Add(localizationPackedInterface);
            card.Controls.Add(Theme.Muted(NewListText("英文來源字串表編碼規則（無預設、不偵測語系）：utf-8 = 每個字串都必須是嚴格 UTF-8；windows-1252 = 先嚴格 UTF-8，只有不是有效 UTF-8 的字串才以 Windows-1252 解讀；無法解碼者整張表不使用。輸出的字串表一律為完整 UTF-8",
                "English source encoding rule (no default, no locale detection): utf-8 = every string must be strict UTF-8; windows-1252 = strict UTF-8 first, Windows-1252 only for a string that is not valid UTF-8; a table with an undecodable string is not used. Rebuilt tables are entirely UTF-8"), width - Ui.S(28)));
            card.Controls.Add(localizationEncoding);
            card.Controls.Add(Theme.Muted(NewListText(
                "只有含被翻譯字串的字串表會重建：被翻譯的字串 ID 換成譯文，其餘字串保留解碼後的值並一律以 UTF-8 寫出；不改寫外掛記錄、腳本、字型或 BSA。外掛內嵌字串、基礎遊戲／CC 來源、字型與遊戲載入順序都不在範圍內。未勾選封存檔優先模型時，來源在散裝與封裝同時存在或有多個封裝，會列為缺口而不使用；勾選後，未經實機驗證的模型可能選取該表，但選取結果仍記為模型選取（model-selected）的缺口列，絕不凌駕權利、歸屬或同一模組規則。封裝名稱不是 <外掛>.bsa／<外掛> - Textures.bsa 或有無法檢查的適用封裝，仍屬缺口。需實機審查，未經測試。",
                "Only string tables with translated strings are rebuilt: translated ids get their translation, every other string keeps its decoded value written as UTF-8; no plugin record, script, font or archive is rewritten. Inline plugin strings, base-game/CC providers, fonts and the game's load order are out of scope. Without packed precedence, a table present both loose and packed or in several archives is listed as a gap and not used. With the packed-precedence box ticked, the runtime-unqualified model may select it, but the selection is still recorded as a model-selected gap row and never overrides the rights, ownership or same-mod rules. Archive names other than <plugin>.bsa or <plugin> - Textures.bsa and unexamined applicable archives remain gaps. Needs real review; untested source."), width - Ui.S(28)));
            card.Controls.Add(localizationInline);
            card.Controls.Add(new Label { AutoSize = true, ForeColor = Theme.Text, Margin = Ui.Pd(0, 8, 0, 2),
                Text = NewListText("內嵌文字只處理這些外掛（選填；每行一個外掛檔名，留白＝所有符合條件的外掛）", "Inline text: only these plugins (optional; one plugin file name per line, blank = every eligible plugin)") });
            card.Controls.Add(inlinePluginsBox);
            card.Controls.Add(Theme.Muted(NewListText(
                "每行一個外掛基本檔名（.esm／.esp／.esl，不分大小寫）；僅接受 ASCII 檔名，最多 128 個且不可重複，不支援萬用字元、前綴、路徑或排除清單；行首行尾空白會忽略，其他無效項目會被拒絕而非略過。名稱必須是此試驗中已啟用且收據已知的外掛，未知或未啟用者會停止整個流程；有多個提供者的外掛仍列為缺口，不會因被選取而挑出贏家。留白則與先前相同，處理所有符合條件的外掛。只有被選取的外掛會被讀取與翻譯；其餘外掛不讀取、不翻譯並列為缺口，這是刻意的部分語言執行，不能繞過 10000 行上限，也不代表整體語言涵蓋、權利審核、安裝或遊戲實機驗收。僅在勾選內嵌文字時可用；續跑使用已固定的清單，而非目前的文字。需實機審查，未經測試。",
                "One plugin base file name per line (.esm/.esp/.esl, case-insensitive). ASCII file names only, at most 128 distinct names; no wildcards, prefixes, paths or exclusion lists. Blank edge whitespace is ignored; any other invalid entry is refused, not skipped. Each name must be an active, receipt-known plugin of this trial: an unknown or inactive name stops the whole run, and a plugin with several providers stays a gap, a selection never picks a winner. Blank keeps the earlier behavior: every eligible plugin is processed. Only the selected plugins are read and translated; every other plugin is neither read nor translated and is listed as a gap. This is a deliberate partial-language run: it does not bypass the 10000-row cap and is not full-list language coverage, a rights review, installation or runtime acceptance. Available only with inline text checked; a resumed run uses its frozen list, not the current text. Needs real review; untested source."), width - Ui.S(28)));
            card.Controls.Add(Theme.Muted(NewListText(
                "只處理收據範圍內、有效且未本地化的外掛，並且只讀取明確列入允許清單的記錄／子記錄（FULL、DESC 等名稱並非通配符，結構脈絡未證明者不處理）。多行文字逐行翻譯並保留原換行；譯文以『同名私有外掛覆蓋檔』輸出，絕不就地修改來源、也不新增補丁外掛，須經另行的內嵌外掛審核與逐位元組意圖才可安裝，且安裝時只允許該來源與其覆蓋檔這一對重複檔名。其餘記錄位元組不變；未列入的欄位、本地化外掛、過大外掛、不支援的結構與權利未解決者會列為缺口。來源外掛已占用其名額；經准入驗證的同名覆蓋檔不另占外掛名額。遊戲是否能正確顯示未本地化外掛中的 UTF-8 文字、字型、較晚載入而覆蓋已翻譯記錄的外掛與實機行為皆未驗證；單次佇列上限 10000 行，超過即停止。需實機審查，未經測試。",
                "Only receipt-known, valid, non-localized plugins are read, and only the explicit record/subrecord allowlist (FULL, DESC and the like are not wildcards; text whose structural context is unproven is not touched). Multi-line values are translated line by line with their line breaks kept. A translated plugin is written as a same-name private plugin overlay, never an edit of the source and never a new patch plugin; it needs its own inline-plugin review and byte-exact intent, and installation accepts a duplicate plugin name only for that source/overlay pair. Every other record byte is unchanged; fields outside the allowlist, localized plugins, oversized plugins, unsupported structures and unresolved rights are listed as gaps. The source plugin already occupies its slot; the admitted same-name overlay adds no plugin slot. Whether the game renders UTF-8 text from a non-localized plugin, fonts, later plugins overriding a translated record and runtime behavior are not verified; one queue is capped at 10000 rows and stops beyond it. Needs real review; untested source."), width - Ui.S(28)));
            // The initial observe-once consent: the layout assigns the two already-declared fields to fresh instances at every build. Default off,
            // initially blank, no CheckedChanged handler, never seeded from a saved field, the native baseline, the manual card or any run state,
            // never saved or flagged: the StartNewModlist click reads them once and the hard logic clears the box at that click.
            card.Controls.Add(new Label { AutoSize = true, ForeColor = Theme.Text, Margin = Ui.Pd(0, 8, 0, 2),
                Text = NewListText("單次觀察同意（預設不勾選）：只有這一次「規劃並建立新試驗」的呼叫，可能在安裝完成後透過 MO2 啟動一次遊戲，之後只保留未固定的未簽名診斷；不是完整 QA 或驗收。",
                    "Observe-once consent (default off): only THIS \"Plan and create new trial\" invocation may, after its installation completes, launch the game once through MO2 and then retain only UNPINNED, unsigned diagnostics; not full QA or acceptance.") });
            newListInitialObserveOnce = new CheckBox { AutoSize = true, Checked = false,
                Text = NewListText("本次呼叫完成後單次觀察並保留未固定回饋（只屬這次點擊，不會自動勾選）",
                    "Observe once after this invocation completes and retain UNPINNED feedback (this click only, never ticked automatically)") };
            card.Controls.Add(newListInitialObserveOnce);
            card.Controls.Add(new Label { AutoSize = true, ForeColor = Theme.Text, Margin = Ui.Pd(0, 8, 0, 2),
                Text = NewListText("單次觀察的正式存檔基準 JSON（勾選時必須明確填寫；與原生產生器基準欄位無關）",
                    "Formal-save baseline JSON for the observe-once launch (must be named explicitly when the box is ticked; independent of the generator baseline field)") });
            newListInitialObserveBaseline = new TextBox { Text = "", Width = width - Ui.S(44) };
            card.Controls.Add(newListInitialObserveBaseline);
            card.Controls.Add(Theme.Muted(NewListText(
                "單次觀察同意的範圍：基準欄是正式存檔基準 JSON 路徑，與原生產生器基準無關，勾選時必須明確填寫；授權自點擊起五分鐘內有效，涵蓋安裝與稽核等預備步驟，安裝過久會以明確的失效拒絕結束；任何停止、取消、暫停、續跑、重新開始或關閉視窗都會撤銷它，勾選在點擊時即清除，再次開始需要另一次勾選；已填寫原生階段基準時不相容（原生流程停在 native-await-review，需要另一次呼叫）；繁中 NEEDS_HUMAN、BUILT_UNVERIFIED 或任何未到達 complete 的停止都不會啟動遊戲；只適用於一般新配單入口，准入、產物、生命週期與續跑入口不會取得授權；觀察啟動使用的試驗設定檔是衍生名稱「<試驗標籤> -nm-<安裝 id>」，session id 是執行資料夾本身的名稱。不會儲存任何同意或基準，也不會自動帶入任何值。",
                "Scope of the observe-once consent: the baseline field is a formal-save baseline JSON path, independent of the generator baseline and it must be named explicitly with the tick; the authorization expires five minutes after the click, counting installation and pre-audit, so a long install ends in a visible expiry refusal; any stop, cancel, pause, resume, restart or window close revokes it, the box clears at the click and another start needs another tick; a native-stage baseline is incompatible (native stages stop at native-await-review, which needs a later invocation); a localization NEEDS_HUMAN or BUILT_UNVERIFIED result or any non-complete stop launches nothing; ordinary fresh entry only - admission, artifact, lifecycle and resume entry points never obtain a live authorization; the observed launch uses the derived trial profile \"<trial label> -nm-<install id>\" and the run folder's own name as the session id. Nothing is saved and no value is ever filled in automatically."), width - Ui.S(28)));
            FlowLayoutPanel actions = Theme.Row();
            actions.Controls.Add(NewListButton(NewListText("規劃並建立新試驗", "Plan and create new trial"), StartNewModlist, true));
            actions.Controls.Add(NewListButton(NewListText("停止", "Stop"), StopAll, false));
            card.Controls.Add(actions);

            FlowLayoutPanel composition = Theme.Card(root, NewListText("來源綁定候選整合", "Source-bound candidate composition"), width);
            composition.Controls.Add(Theme.Muted(NewListText(
                "以上方候選目錄為基底，合併明確選定的附加候選（可用隔離補丁套件）。請求需綁定兩份目錄 SHA256；不繼承整體審核資格，不自動安裝。",
                "Use the catalogue above as base and select addon rows, including a private generated package. The request binds both catalogue hashes; combined review approval is not inherited and nothing is installed."), width - Ui.S(28)));
            NewListPath(composition, width, NewListText("附加候選目錄", "Addon catalogue"), compositionAddon, false, delegate(string v) { compositionAddon = v; });
            NewListPath(composition, width, NewListText("整合請求 JSON", "Composition request JSON"), compositionRequest, false, delegate(string v) { compositionRequest = v; });
            composition.Controls.Add(NewListButton(NewListText("產生合併候選目錄", "Compose candidate catalogue"), RunCandidateComposition, false));

            FlowLayoutPanel admission = Theme.Card(root, NewListText("審核產物後建立獨立試驗", "Admit reviewed artifact into a separate trial"), width);
            admission.Controls.Add(Theme.Muted(NewListText(
                "沿用上方『產生原試驗時的』候選目錄與請求。明確審核檔須綁定原收據、套件、來源 SHA256 與證據；不會自行補造權利或相容性。安裝使用全新模組資料夾，原試驗不變。稽核或執行期關卡仍可能停止流程。",
                "Use the exact producing catalogue/request above. Explicit review must bind receipt, package/source digests and evidence; rights/compatibility are never invented. Installation uses fresh mod folders, leaving the producing trial untouched. Audit/runtime gates may still stop progression."), width - Ui.S(28)));
            NewListPath(admission, width, NewListText("產生原試驗的安裝收據", "Producing trial install receipt"), admissionReceipt, false, delegate(string v) { admissionReceipt = v; });
            NewListPath(admission, width, NewListText("完整產物資料夾（含 manifest.json 與 ZIP）", "Completed artifact directory (manifest.json and ZIPs)"), admissionRoot, true, delegate(string v) { admissionRoot = v; });
            NewListPath(admission, width, NewListText("明確審核聲明 JSON", "Explicit review declarations JSON"), admissionReview, false, delegate(string v) { admissionReview = v; });
            admission.Controls.Add(Theme.Muted(NewListText(
                "原試驗若本身是由某次准入安裝（含內嵌外掛覆蓋、翻譯表或原生輸出），須另指定該次准入的 manifest.json（來源准入；與上方審核檔、產物資料夾是不同的檔案）。" +
                "後端會重新驗證其中每一份更早的准入及其位元組證明，並把它們與確切套件原樣帶入新准入；缺少來源准入而原試驗已含生成候選時會停止。新審核只核准新產物。" +
                "其中超過 16 MiB 的原生套件（上限約 1 GiB，合計至多 2 GiB）只在原生證據完整重驗後，以有界串流逐位元組證明並複製；原生證據與產物資料夾須留在原處，這不是證據搬遷，也不是原生格式、權利或執行驗證。",
                "If the producing trial was itself installed from an admission (inline plugin overlays, translation tables or native output), also name that admission's manifest.json " +
                "(the source admission: a different file from the review above and the artifact folder). The backend validates every earlier admission it embeds again with its own byte proofs and carries " +
                "them and their exact packages into the new admission unchanged; it stops when the trial already holds generated candidates and no source admission is given. The new review approves only the new artifact. " +
                "A native package above 16 MiB (up to about 1 GiB, at most 2 GiB in all) is carried only after its native evidence is fully rechecked, as a bounded streamed copy proven byte by byte; " +
                "the original native evidence and artifact folders must stay where they are - this is not evidence migration and no native format, rights or runtime verdict."), width - Ui.S(28)));
            NewListPath(admission, width, NewListText("來源准入 manifest.json（原試驗由准入安裝時才需要）", "Source admission manifest.json (only when the producing trial was installed from an admission)"), sourceAdmission, false, delegate(string v) { sourceAdmission = v; });
            admission.Controls.Add(NewListButton(NewListText("審核准入並建立新試驗", "Admit declarations and create new trial"), StartArtifactTrial, false));

            FlowLayoutPanel lifecycle = Theme.Card(root, NewListText("候選替換與生命週期", "Candidate replacement and lifecycle"), width);
            lifecycle.Controls.Add(Theme.Muted(NewListText(
                "比較前後候選選擇，列出相依失效、重建與存檔風險；不會移除模組或更動設定檔。候選家族不代表同一血統。",
                "Compare declared selections for dependency fallout, regeneration and save risk. No mod removal or profile changes; a shared family does not establish lineage."), width - Ui.S(28)));
            NewListPath(lifecycle, width, NewListText("先前候選目錄", "Before catalogue"), lifecycleBefore, false, delegate(string v) { lifecycleBefore = v; });
            NewListPath(lifecycle, width, NewListText("目標候選目錄", "After catalogue"), lifecycleAfter, false, delegate(string v) { lifecycleAfter = v; });
            NewListPath(lifecycle, width, NewListText("生命週期請求 JSON", "Lifecycle request JSON"), lifecycleRequest, false, delegate(string v) { lifecycleRequest = v; });
            lifecycle.Controls.Add(NewListButton(NewListText("產生替換提案（不執行）", "Plan replacements (no execution)"), RunCandidateLifecycle, false));
            lifecycle.Controls.Add(Theme.Muted(NewListText(
                "建立替換試驗沿用上方請求範本、試驗名稱、下載資料夾與後續選項；只允許 new-game。原有模組、設定檔和存檔不會被取代。",
                "Replacement trials use the request template, trial label, download folder and later-stage options above; new-game only. Existing mods, profiles and saves are not replaced."), width - Ui.S(28)));
            lifecycle.Controls.Add(NewListButton(NewListText("依目標選擇建立全新試驗", "Create new trial from desired selection"), StartLifecycleTrial, false));

            FlowLayoutPanel semantic = Theme.Card(root, NewListText("明確規則語義補丁", "Explicit semantic override patch"), width);
            semantic.Controls.Add(Theme.Muted(NewListText(
                "沿用上方候選目錄，從安裝收據綁定的試驗製作 WRLD 欄位補丁。規則須指定來源、預期最後提供者及檔案 SHA256；不會自行決定衝突意圖。",
                "Use the catalogue above and a receipt-bound trial to produce a WRLD field patch. Rules name donor, expected last provider and file digests; conflict intent is never guessed."), width - Ui.S(28)));
            NewListPath(semantic, width, NewListText("試驗安裝收據（receipt.json）", "Trial installation receipt (JSON)"), semanticReceipt, false,
                delegate(string v) { semanticReceipt = v; });
            NewListPath(semantic, width, NewListText("欄位轉移規則（patch rules JSON）", "Field-forwarding rules (JSON)"), semanticRules, false,
                delegate(string v) { semanticRules = v; });
            FlowLayoutPanel semanticActions = Theme.Row();
            semanticActions.Controls.Add(NewListButton(NewListText("計算補丁（不寫 ESP）", "Compute patch (no ESP write)"), delegate { RunSemanticPatch(false); }, false));
            semanticActions.Controls.Add(NewListButton(NewListText("產生隔離補丁", "Produce isolated patch"), delegate { RunSemanticPatch(true); }, false));
            semanticActions.Controls.Add(NewListButton(NewListText("產生補丁與待審套件", "Produce patch and unreviewed package"), delegate { RunSemanticPatch(true, true); }, false));
            semantic.Controls.Add(semanticActions);
            semantic.Controls.Add(Theme.Muted(NewListText(
                "只寫獨立證據目錄；不安裝、不啟用、不啟動遊戲。未支援的欄位、修改權或來源變更會停止。產物不是相容性或實機驗收。",
                "Writes only isolated evidence: no installation, activation or game launch. Unsupported fields, missing rights and changed inputs stop the operation. An artifact is not runtime acceptance."), width - Ui.S(28)));
            FlowLayoutPanel localization = Theme.Card(root, NewListText("試驗繁中隔離產物", "Isolated trial localization"), width);
            localization.Controls.Add(Theme.Muted(NewListText(
                "沿用上方試驗收據、候選目錄與繁中規則。匯出佇列不呼叫模型；建立覆蓋檔只接受完整且驗證通過的翻譯，不安裝或啟用。",
                "Uses the trial receipt, catalogue and localization rules above. Queue export does not call a model; overlay construction accepts only complete validated translations, never installs or activates."), width - Ui.S(28)));
            NewListPath(localization, width, NewListText("已匯出的佇列資料夾", "Exported queue directory"), localizationQueueRoot, true, delegate(string v) { localizationQueueRoot = v; });
            NewListPath(localization, width, NewListText("翻譯結果 JSONL", "Translated JSONL"), localizationTranslated, false, delegate(string v) { localizationTranslated = v; });
            FlowLayoutPanel localizationActions = Theme.Row();
            localizationActions.Controls.Add(NewListButton(NewListText("匯出收據綁定佇列", "Export receipt-bound queue"), delegate { RunTrialLocalization(false); }, false));
            localizationActions.Controls.Add(NewListButton(NewListText("建立覆蓋檔與待審套件", "Build overlay and unreviewed packages"), delegate { RunTrialLocalization(true); }, false));
            localization.Controls.Add(localizationActions);
            FlowLayoutPanel generation = Theme.Card(root, NewListText("獨立原生生成候選", "Separate native generator candidate"), width);
            generation.Controls.Add(Theme.Muted(NewListText(
                "使用上方試驗收據與候選目錄。工具供應及輸入準備不授權執行；原生執行另需綁定來源位元組的審查與正式存檔基準。產物不會安裝或啟用。",
                "Uses the trial receipt and catalogue above. Provisioning/preparation do not authorize execution: native execution separately requires a byte-bound review and formal-save baseline. Output is never installed or activated."), width - Ui.S(28)));
            NewListPath(generation, width, NewListText("Pandora 工具根目錄", "Pandora tool root"), generationTool, true, delegate(string v) { generationTool = v; });
            NewListPath(generation, width, NewListText("已完成的隔離輸入根目錄", "Committed materialized input root"), generationMaterialized, true, delegate(string v) { generationMaterialized = v; });
            NewListPath(generation, width, NewListText("生成情境根目錄（首次準備須不存在）", "Generation context root (absent for first preparation)"), generationContext, true, delegate(string v) { generationContext = v; });
            CheckBox generationGameData = new CheckBox { AutoSize = true, Checked = generationGameDataProvider,
                Text = NewListText("上方隔離輸入根目錄是遊戲 Data 散裝提供者（v2）根目錄（預設關閉；需與建立時的選擇一致，不會自動判斷）",
                    "The committed input root above is a game-Data loose provider (v2) root (default off; must match how it was made, never inferred)") };
            generationGameData.CheckedChanged += delegate { generationGameDataProvider = generationGameData.Checked; };
            generation.Controls.Add(generationGameData);
            CheckBox generationPacked = new CheckBox { AutoSize = true, Checked = generationPackedInputs,
                Text = NewListText("上方已完成的隔離輸入根目錄是封存輸入（v3/v4）根目錄（預設關閉；必須與建立時的選擇一致，絕不自動推斷）",
                    "The committed input root above is a packed-inputs (v3/v4) root (default off; must match how it was made, never inferred)") };
            generationPacked.CheckedChanged += delegate { generationPackedInputs = generationPacked.Checked; };
            generation.Controls.Add(generationPacked);
            generation.Controls.Add(Theme.Muted(NewListText(
                "封存選項會傳給供應工具以外的每個動作；v4 也需勾選遊戲 Data 提供者。使用預設 256 MiB，必須與建立輸入時相符；未經實機驗證，不會授權原生執行。",
                "The packed option is repeated for every action except tool provision; v4 also needs the game-Data provider box. The default 256 MiB must match the materialization. Runtime-unqualified; no native execution authority."), width - Ui.S(28)));
            NewListPath(generation, width, NewListText("原始安裝計畫（可省略）", "Original installation plan (optional)"), generationPlan, false, delegate(string v) { generationPlan = v; });
            NewListPath(generation, width, NewListText("來源生成檔意圖（可省略）", "Source generated-file intent (optional)"), generationIntent, false, delegate(string v) { generationIntent = v; });
            NewListPath(generation, width, NewListText("原生執行審查", "Native execution review"), generationReview, false, delegate(string v) { generationReview = v; });
            NewListPath(generation, width, NewListText("正式存檔基準（唯讀）", "Formal-save baseline (read-only)"), generationBaseline, false, delegate(string v) { generationBaseline = v; });
            NewListPath(generation, width, NewListText("新的執行根目錄（短路徑、不得已存在）", "New execution root (short path, must not exist)"), generationOutput, true, delegate(string v) { generationOutput = v; });
            NewListPath(generation, width, NewListText("新的原生產物套件根目錄（不得已存在）", "New native package root (must not exist)"), generationPackage, true, delegate(string v) { generationPackage = v; });
            FlowLayoutPanel generationActions = Theme.Row();
            generationActions.Controls.Add(NewListButton(NewListText("供應固定版本工具", "Provision pinned tool"), delegate { RunNativeGeneration("provision"); }, false));
            generationActions.Controls.Add(NewListButton(NewListText("準備情境（不執行原生程式）", "Prepare context (no native execution)"), delegate { RunNativeGeneration("prepare"); }, false));
            generationActions.Controls.Add(NewListButton(NewListText("核對執行准入", "Inspect execution admission"), delegate { RunNativeGeneration("inspect"); }, false));
            generationActions.Controls.Add(NewListButton(NewListText("執行隔離生成候選", "Execute isolated candidate"), delegate { RunNativeGeneration("execute"); }, false));
            generationActions.Controls.Add(NewListButton(NewListText("輸出審查所需綁定", "Describe required review bindings"), delegate { RunNativeGeneration("describe"); }, false));
            generationActions.Controls.Add(NewListButton(NewListText("唯讀重驗已完成產物", "Reobserve completed output"), delegate { RunNativeGeneration("inspect-completed"); }, false));
            generationActions.Controls.Add(NewListButton(NewListText("打包未審原生產物", "Package unreviewed native output"), delegate { RunNativeGeneration("package"); }, false));
            generation.Controls.Add(generationActions);
            generation.Controls.Add(Theme.Muted(NewListText(
                "原生程式並非作業系統沙箱；已知輸入缺口保留。任何中斷或失敗都保留原目錄，不自動重試；新檔案仍未通過格式、權利或實機准入。",
                "The native process is not an OS sandbox; input gaps remain. Interrupted/failed roots are retained without automatic retry. New files remain unadmitted for format, rights and runtime."), width - Ui.S(28)));
            FlowLayoutPanel feedback = Theme.Card(root, NewListText("讀取試驗回饋（僅診斷）", "Read trial feedback (diagnostics only)"), width);
            feedback.Controls.Add(Theme.Muted(NewListText(
                "以明確的收據、啟動輸出資料夾、根目錄下你所選的既有輸出子資料夾、正式存檔基準，加上你自己提供的 result.json／verdict.json SHA256（一般的固定雜湊模式；亦可明確勾選下方「本機觀察、未固定」選項改用未固定的診斷模式），呼叫既有唯讀工具。這裡不計算雜湊、不讀取任何證據、不把結果附件到已儲存的執行；只回報程序原始診斷與要求的寫入位置。這些只是由使用者發起的選檔動作，不是自動的證據讀取。",
                "Call the existing read-only toolkit with an explicit receipt, launch output folder, an existing output subfolder you select below the evidence root, formal baseline and, in the ordinary pinned mode, the result.json/verdict.json SHA256 you supply (or, only by ticking the option below, the unpinned locally observed diagnostic mode). Nothing is hashed or read here and nothing is attached to a saved run; only the process diagnostics and the requested destinations are reported. These user-initiated dialogs are metadata selection, not automatic evidence reads."), width - Ui.S(28)));
            NewListPath(feedback, width, NewListText("試驗安裝收據（receipt.json）", "Trial installation receipt (JSON)"), trialFeedbackReceipt, false,
                delegate(string v) { trialFeedbackReceipt = v; });
            NewListPath(feedback, width, NewListText("啟動輸出資料夾（Invoke-QaLaunch 的 -OutDir）", "Launch output folder (the Invoke-QaLaunch -OutDir)"), trialFeedbackLaunch, true,
                delegate(string v) { trialFeedbackLaunch = v; });
            // The required output root is shown as text only: nothing is listed, created or read here.
            feedback.Controls.Add(Theme.Muted(NewListText("輸出根目錄（必需；輸出的子資料夾只能在此之下）：", "Required output root (the output subfolder must lie below this): ") + Places.Evidence, width - Ui.S(28)));
            NewListPath(feedback, width, NewListText("既有輸出子資料夾（必填；上述根目錄之下已存在的子資料夾；這裡不建立資料夾）", "Existing output subfolder (required; an already existing folder strictly below the root above; no folder is created here)"), trialFeedbackOutputFolder, true,
                delegate(string v) { trialFeedbackOutputFolder = v; });
            CheckBox feedbackObserved = new CheckBox { AutoSize = true, Checked = trialFeedbackObserved,
                Text = NewListText("本機觀察、未固定的診斷模式（不由呼叫者驗證；永遠不是乾淨結果；兩個 SHA256 欄位必須留白）", "Locally observed, unpinned diagnostic mode (not verified by the caller; never a clean result; both SHA256 fields must be blank)") };
            feedbackObserved.CheckedChanged += delegate { trialFeedbackObserved = feedbackObserved.Checked; };
            feedback.Controls.Add(feedbackObserved);
            feedback.Controls.Add(Theme.Muted(NewListText("result.json 的 SHA256（一般固定模式必填，勾選本機觀察模式時必須留白；由你提供，不自動計算，不改變大小寫）", "SHA256 of result.json (required in the ordinary pinned mode, must be blank when the locally observed mode is ticked; supplied by you, never calculated or case-changed here)"), width - Ui.S(28)));
            TextBox feedbackResultSha = new TextBox { Text = trialFeedbackResultSha, Width = Math.Max(Ui.S(200), width - Ui.S(150)) };
            feedbackResultSha.TextChanged += delegate { trialFeedbackResultSha = feedbackResultSha.Text; };
            feedback.Controls.Add(feedbackResultSha);
            feedback.Controls.Add(Theme.Muted(NewListText("verdict.json 的 SHA256（選填；留白即不提供；勾選本機觀察模式時必須留白）", "SHA256 of verdict.json (optional; blank supplies none; must be blank when the locally observed mode is ticked)"), width - Ui.S(28)));
            TextBox feedbackVerdictSha = new TextBox { Text = trialFeedbackVerdictSha, Width = Math.Max(Ui.S(200), width - Ui.S(150)) };
            feedbackVerdictSha.TextChanged += delegate { trialFeedbackVerdictSha = feedbackVerdictSha.Text; };
            feedback.Controls.Add(feedbackVerdictSha);
            NewListPath(feedback, width, NewListText("正式存檔基準 JSON（必填；由你明確選擇唯讀的正式存檔基準，這裡不預填）", "Formal-save baseline JSON (required; name the read-only formal-save baseline yourself, nothing is prefilled here)"), trialFeedbackBaseline, false,
                delegate(string v) { trialFeedbackBaseline = v; });
            NewListPath(feedback, width, NewListText("重新評估規則 JSON（選填）", "Reassessment rules JSON (optional)"), trialFeedbackRules, false,
                delegate(string v) { trialFeedbackRules = v; });
            FlowLayoutPanel feedbackActions = Theme.Row();
            feedbackActions.Controls.Add(NewListButton(NewListText("讀取試驗回饋（僅診斷）", "Read trial feedback (diagnostics only)"), RunTrialFeedbackReader, false));
            feedback.Controls.Add(feedbackActions);
            feedback.Controls.Add(Theme.Muted(NewListText(
                "輸出檔名是衍生而來，不是從文件讀取：兩個新的隨機名稱只放在你所選、已存在的子資料夾裡，該子資料夾必須嚴格位於證據根目錄之下（與根目錄相同的路徑會被拒絕）。這裡不建立資料夾：所選子資料夾不存在時，工具在寫入前拒絕；後端仍會在寫入前證明其真實路徑、純正祖先、標記與受保護樹。不檢查任何檔案是否存在，不讀取，也不宣稱任何輸出已產生。目前早期的證據根目錄可能沒有任何可用的子資料夾：這是明確的不支援前置條件，不會自動建立。",
                "The output names are derived, never read from documents: two fresh random names placed only in the existing subfolder you selected, which must lie strictly below the evidence root (a folder equal to the root is refused). No folder is created: if the selected subfolder does not exist the toolkit refuses before writing, and the backend still proves its real path, plain ancestry, markers and protected trees immediately before any write. No file existence is checked here, nothing is read, and no output is claimed to have been produced. The current early evidence root may hold no usable subfolder: an explicit unsupported precondition, never auto-created."), width - Ui.S(28)));
            feedback.Controls.Add(Theme.Muted(NewListText(
                "限制（始終如此）：證據解讀由工具負責；另有唯讀的已儲存執行檢查（只有程序診斷記錄，未簽名、未驗證真實性，不是持久附件），但沒有持久採用、補救或自動續跑；一般模式的 result 雜湊必須由呼叫者提供，勾選的本機觀察模式則不固定任何輸入、只產生永遠需要人工複核的 v2 文件；需要既有的普通證據根目錄，以及其下由你明確選擇、已經存在的子資料夾（不會自動建立）；工具仍執行正式存檔優先、受保護路徑等完整檢查；啟動器 QA 資料夾目前沒有 TrialReceipt，可能會拒絕（本卡片下方的明確試驗綁定啟動才會以 TrialReceipt 啟動單次觀察；其輸出資料夾只是未驗證的提示，不代表已存在或可信）；證據是未簽名的附件時點，不是原始來源證明；結束碼 0 不是執行期或驗收；私有路徑不是公開匯出材料。僅原始碼，從未建置、測試或執行。",
                "Limits (always): evidence interpretation stays in the toolkit; a read-only saved-run inspection exists (process diagnostics log only, unsigned and unauthenticated), but there is no durable attachment, adoption, remediation or automatic continuation; in the ordinary pinned mode the result digest must come from the caller, while the ticked locally observed mode pins no input and only writes a v2 document that always needs human review; a plain existing evidence root is required, and so is an existing subfolder below it that you name explicitly (none is ever created); the toolkit still enforces baseline-first and protected-path guards; launcher QA folders currently lack TrialReceipt and may refuse (only the explicit trial-bound launch lower on this card starts one TrialReceipt observation, and its output folder is an unverified hint, not an existing or trusted one); unsigned attach-time evidence, not original provenance; exit 0 is not runtime or acceptance; private paths are not public-export material. SOURCE ONLY, never built, tested or run."), width - Ui.S(28)));
            feedback.Controls.Add(Theme.Muted(NewListText(
                "生命週期（始終如此）：取消或當機可能留下不完整檔案；在視窗關閉前已啟動的閱讀程序可能比表單活得更久。保留的檔案不會自動清除、採用或重放；再次明確點擊只會使用新的目的地，不是續跑，也沒有證據顯示先前的子程序已經結束。同程序的忙碌閘門不是跨程序鎖。",
                "Lifecycle (always): a cancel or crash can leave partial files, and a reader started before a closed window can outlive the form. Retained files are never cleaned, adopted or replayed automatically; another explicit click only names new destinations, not a resume, and there is no proof an earlier child process is gone. The same-process busy gate is not cross-process locking."), width - Ui.S(28)));
            feedback.Controls.Add(Theme.Muted(NewListText(
                "唯讀檢查已儲存的回饋：以你明確選擇的流程狀態檔（下方「繼續先前流程」的同一欄位）、已儲存的回饋文件與階段報告，加上上方的正式存檔基準，呼叫工具的 inspect-trial-feedback。這裡只做字面拼寫檢查，不開啟、不雜湊、不解析任何檔案，也不寫入或建立任何東西。唯一的檢視是下方的程序診斷記錄；工具只在自己的檢查全部通過後才印出，且那段文字未簽名、未驗證真實性，不是執行期驗證或驗收，也不是持久附件。",
                "Read-only inspection of saved feedback: calls the toolkit's inspect-trial-feedback with the run state file you select (the same field as \"Resume a previous run\" below), the saved feedback document and stage report, and the formal-save baseline above. Only lexical spelling checks run here: no file is opened, hashed, parsed, written or created. The only view is the process diagnostics in the log below, which the toolkit prints only after all of its own checks passed; that text is unsigned and unauthenticated, not runtime verification or acceptance, and not a durable attachment."), width - Ui.S(28)));
            NewListPath(feedback, width, NewListText("已儲存的回饋文件（trial-feedback-<id>.json）", "Saved feedback document (trial-feedback-<id>.json)"), trialFeedbackDocument, false,
                delegate(string v) { trialFeedbackDocument = v; });
            NewListPath(feedback, width, NewListText("已儲存的回饋階段報告（trial-feedback-<id>.report.json）", "Saved feedback stage report (trial-feedback-<id>.report.json)"), trialFeedbackStageReport, false,
                delegate(string v) { trialFeedbackStageReport = v; });
            FlowLayoutPanel inspectActions = Theme.Row();
            inspectActions.Controls.Add(NewListButton(NewListText("檢查已儲存的回饋（唯讀）", "Inspect saved-run feedback (read-only)"), RunSavedFeedbackInspection, false));
            feedback.Controls.Add(inspectActions);
            feedback.Controls.Add(Theme.Muted(NewListText(
                "【明確的單次動作：不是完整 QA，也不是驗收】下方按鈕會真的透過 MO2 啟動遊戲、定期對遊戲視窗截圖，並由啟動腳本在結束時關閉它（約需數分鐘；遊戲開著時請勿操作鍵盤與滑鼠）。它只呼叫一次既有的 Invoke-QaLaunch.ps1：沿用上方你明確選擇的試驗安裝收據與正式存檔基準欄位，加上下方你自行填寫的試驗設定檔名稱（必填、初始留白，不會由收據或設定檔掃描推得，也絕不預設為 QA 或正式設定檔）與選填的准入 manifest；輸出資料夾是證據根目錄之下的新 GUID 名稱，由啟動腳本自行檢查與建立。不帶 -AutoFrames、-Frames、-KeepRunning、情境、存檔自動化或其他開關，不執行 T1–T6 或效能量測，也不同步設定檔。收據與設定檔是否相符、基準是否涵蓋所有非試驗存檔範圍、稽核是否 PASS、試驗設定檔是否使用本機存檔，都由啟動腳本在遊戲啟動前自行檢查，不符就拒絕；部分檢查在輸出資料夾建立後執行，拒絕仍可能留下非空的紀錄資料夾；這裡只做字面拼寫檢查，不讀取、雜湊或建立收據、基準、設定檔或任何輸出。需要「設定」頁已設定的 MO2、遊戲 Data 資料夾與視覺模型資料夾；不會在安裝、稽核、續跑後自動執行，也沒有原生續跑。",
                "[Explicit single action: not full QA and not acceptance] The button below really starts the game through MO2, takes periodic screenshots of the game window and has the launch script close it at the end (a few minutes; keep hands off the keyboard and mouse while it runs). It calls the existing Invoke-QaLaunch.ps1 exactly once: with the trial install receipt and formal-save baseline fields you selected above, plus the trial profile name you type below (required, initially blank, never derived from the receipt or a profile scan and never defaulted to the QA or formal profile) and an optional admission manifest; the output folder is a fresh GUID name below the evidence root, checked and created by the launch script itself. It passes no -AutoFrames, -Frames, -KeepRunning, scenario, save automation or other switch, runs no T1-T6 or performance measurement and syncs no profile. Whether the receipt matches the profile, whether the baseline covers every non-trial save scope, whether the audit passes and whether the trial profile uses local saves are all checked by the launch script before the game starts, and a mismatch refuses; some checks run after the output folder is created, so a refusal can leave a nonempty evidence folder; this page only checks spelling and never reads, hashes or creates the receipt, baseline, profile or any output. It needs the MO2, game Data folder and vision model folder configured in Settings; it never runs automatically after install, audit or resume, and there is no native continuation."), width - Ui.S(28)));
            feedback.Controls.Add(Theme.Muted(NewListText("試驗設定檔名稱（單次觀察啟動用；必填、初始留白；須與收據中的設定檔名稱完全相同，由啟動腳本核對）",
                "Trial profile name for the observed launch (required, initially blank; must equal the receipt's profile name exactly, which the launch script checks)"), width - Ui.S(28)));
            TextBox launchProfile = new TextBox { Text = trialLaunchProfile, Width = Math.Max(Ui.S(200), width - Ui.S(150)) };
            launchProfile.TextChanged += delegate { trialLaunchProfile = launchProfile.Text; };
            feedback.Controls.Add(launchProfile);
            NewListPath(feedback, width, NewListText("選填：准入 manifest.json（-TrialAdmission；僅在原試驗由准入安裝時填寫；初始留白）", "Optional admission manifest.json (-TrialAdmission; only when the trial was installed from an admission; initially blank)"), trialLaunchAdmission, false,
                delegate(string v) { trialLaunchAdmission = v; });
            FlowLayoutPanel launchActions = Theme.Row();
            launchActions.Controls.Add(NewListButton(NewListText("執行一次試驗綁定的觀察啟動（不是完整 QA）", "Run one trial-bound observed launch (not full QA)"), RunTrialObservedLaunch, false));
            feedback.Controls.Add(launchActions);
            feedback.Controls.Add(Theme.Muted(NewListText(
                "結果（始終如此）：結束碼只是啟動腳本自己的結束碼，不是執行期驗證或驗收，啟動器也不讀取、雜湊或附件任何輸出。本次要求的資料夾只顯示在記錄中作為未經驗證的提示，上方「啟動輸出資料夾」欄位永遠不會被回呼改寫——不代表資料夾存在或含有有效綁定，也不會自動啟用未固定模式、執行讀取或檢查；之後請自行用上方「讀取試驗回饋」（提供你自己的 result.json SHA256，或明確勾選本機觀察模式）或「檢查已儲存的回饋」。取消或當機可能留下不完整的資料夾，不會自動清理、採用或重放；再次點擊只會使用新的資料夾，不是續跑，也沒有證據顯示先前的遊戲或 MO2 程序已結束。同程序的忙碌閘門不是跨程序鎖。僅原始碼，從未建置、測試或執行。",
                "Result (always): the exit code is only the launch script's own, not runtime verification or acceptance, and the launcher reads, hashes and attaches no output. The requested folder is logged only as an unverified hint; the callback never changes the Launch output folder field above. This does not mean the folder exists or holds a valid binding, and nothing enables the unpinned mode or runs the reader or inspector; afterwards use the Read trial feedback button above (supplying your own result.json SHA256, or explicitly ticking the locally observed mode) or the saved-run inspection yourself. A cancel or crash can leave a partial folder, never cleaned, adopted or replayed automatically; another click only names a new folder, not a resume, and nothing proves an earlier game or MO2 process is gone. The same-process busy gate is not cross-process locking. SOURCE ONLY, never built, tested or run."), width - Ui.S(28)));

            // ------------------------------------------------------------------ connected observe/inspect pair
            feedback.Controls.Add(Theme.Line(NewListText("【連貫的觀察與保留動作：不是完整 QA、情境、效能、驗收、升級或補救】",
                "[Connected observe and retain action: not full QA, scenarios, performance, acceptance, promotion or remediation]"), Theme.Text, width - Ui.S(28)));
            feedback.Controls.Add(Theme.Muted(NewListText(
                "下方「觀察已儲存的試驗並保留未固定回饋」以一次明確的呼叫，使用「繼續先前流程」卡片中所選的流程狀態檔（這裡只傳字串：不載入、不解析、不雜湊、不檢查是否存在、不建立資料夾，也不讀取受保護的檔案）、上方的正式存檔基準，以及下方單次觀察啟動所用的試驗設定檔名稱與選填准入 manifest，呼叫工具的 observe-trial-feedback：它真的透過 MO2 啟動一次遊戲，接着由同一次呼叫消費未固定的 v2 回饋證據，並在後端完成正式存檔優先、受保護路徑等檢查後，保留一份已核對、未簽名的關聯文件。每次點擊都產生新的 session id（32 位小寫十六進位，由 GUID），開始前會記錄，結束後只記錄中性的結束碼與 id。此動作需要下方明確、預設未勾選、不儲存的「本機觀察、未固定輸入」同意；不會由任何地方預填或自動勾選。上方獨立 reader 的雜湊欄位與選項與本節無關，完全不變。",
                "The \"Observe saved trial and retain UNPINNED feedback\" button below calls the toolkit's observe-trial-feedback in one explicit invocation: it really starts the game once through MO2, then the same invocation consumes the unpinned v2 feedback evidence and, after the backend's baseline-first, protected-path and other guards, retains a checked, unsigned association. It uses the run state file selected on the \"Resume a previous run\" card (a string only: nothing is loaded, parsed, hashed, existence-checked, mkdir-ed or read from a protected file here), the formal-save baseline above, and the trial profile name and optional admission manifest of the single observed launch below. Each click generates a fresh session id (32 lowercase hex, from a GUID), logged before the process starts; afterwards only a neutral exit code and id are logged. The action requires the explicit, initially-unchecked, never-saved consent below for locally observed, unpinned input; nothing is prefilled or silently ticked from anywhere. The standalone reader's digest fields and options are unrelated to this subsection and unchanged."), width - Ui.S(28)));
            CheckBox observeConsent = new CheckBox { AutoSize = true, Checked = trialObserveConsent,
                Text = NewListText("我明確同意使用本機觀察、未固定的輸入（預設未勾選；不儲存、不推論、不會由任何動作自動勾選）", "I explicitly consent to locally observed, unpinned input (initially unchecked; never saved, never inferred, never ticked for you)") };
            observeConsent.CheckedChanged += delegate { trialObserveConsent = observeConsent.Checked; };
            feedback.Controls.Add(observeConsent);
            feedback.Controls.Add(Theme.Muted(NewListText("要保留的觀察 session id（檢查用；必填、初始留白；正好 32 位小寫十六進位；由你明確輸入或從記錄複製，不自動填入、不用檔案挑選）",
                "Retained observation session id (for inspection; required, initially blank; exactly 32 lowercase hex; typed or copied from the log by you, never auto-filled and never picked from a file)"), width - Ui.S(28)));
            TextBox observeSession = new TextBox { Text = trialObserveSession, Width = Math.Max(Ui.S(200), width - Ui.S(150)) };
            observeSession.TextChanged += delegate { trialObserveSession = observeSession.Text; };
            feedback.Controls.Add(observeSession);
            FlowLayoutPanel observeActions = Theme.Row();
            observeActions.Controls.Add(NewListButton(NewListText("觀察已儲存的試驗並保留未固定回饋（會啟動遊戲；不是完整 QA）", "Observe saved trial and retain UNPINNED feedback (starts the game; not full QA)"), RunSavedTrialObserve, false));
            observeActions.Controls.Add(NewListButton(NewListText("檢查保留的試驗觀察（唯讀）", "Inspect retained trial observation (read-only)"), RunRetainedTrialObservation, false));
            feedback.Controls.Add(observeActions);
            feedback.Controls.Add(Theme.Muted(NewListText(
                "結果（始終如此）：執行不會回傳執行期 PASS；它回傳後端的終端與對應結束碼（3、1、4；缺少終端＝中斷或不明）。檢查的結束碼 0 只代表那份未簽名記錄的一致性已核對，不是回饋通過、不是驗收，也不建立任何檔案或啟動任何程式。負數或預期的意外結束碼不被當成「沒有程式碼」。取消、關閉視窗或當機都可能留下不明的檔案；不會自動重試或重放，任何重試都需要新的明確執行點擊、新的 id 與後端完整的保護檢查。不會在安裝、稽核或續跑後自動執行，也沒有計時器啟動它；一個動作只對應一個後端程序。上方手動的生產者、閱讀與檢查動作都仍然可用且未改變。run.json 不會被修改。所有權限旗標皆為 false；這裡沒有任何執行期、測試或驗收宣稱。僅原始碼，從未建置、測試或執行。",
                "Result (always): the execute action never returns runtime PASS; it returns the backend's terminal with its exit code (3, 1, 4; a missing terminal means interrupted or ambiguous). Inspect exit 0 only means that the unsigned record's consistency was checked: it is not a feedback PASS, not acceptance, and it creates no file and starts no program. A negative or otherwise unexpected exit is not treated as \"no code\". A cancel, closing the window or a crash can leave ambiguous files; there is no automatic retry or replay, and any retry needs a new explicit execute click, a fresh id and the backend's full protection checks. Nothing runs automatically after an install, an audit or a resume and no timer starts it; one action is one backend process. The manual producer, reader and inspector actions above stay available and unchanged. run.json is never mutated. All authority flags are false; nothing here claims runtime, testing or acceptance. SOURCE ONLY, never built, tested or run."), width - Ui.S(28)));

            FlowLayoutPanel resume = Theme.Card(root, NewListText("繼續先前流程", "Resume a previous run"), width);
            if (newListStateFile.Length == 0)
            {
                object last;
                if (state.TryGetValue("newlist.last_state", out last) && last is string) { newListStateFile = (string)last; }
            }
            NewListPath(resume, width, NewListText("流程狀態檔（state JSON）", "Run state file (JSON)"), newListStateFile, false,
                delegate(string v) { newListStateFile = v; });
            NewListPath(resume, width, NewListText("本流程的實際原生審查（不自動產生）", "Real native review for this run (never generated automatically)"), newListNativeReview, false,
                delegate(string v) { newListNativeReview = v; });
            FlowLayoutPanel nativeRunActions = Theme.Row();
            nativeRunActions.Controls.Add(NewListButton(NewListText("附上審查並唯讀驗證", "Attach review and check read-only"), delegate { ResumeNativeStage(false); }, false));
            nativeRunActions.Controls.Add(NewListButton(NewListText("明確執行一次已審查候選", "Explicitly invoke reviewed candidate once"), delegate { ResumeNativeStage(true); }, false));
            nativeRunActions.Controls.Add(NewListButton(NewListText("選用原生套件供另立試驗審查", "Select native package for separate-trial review"), SelectNativePackageForTrial, false));
            nativeRunActions.Controls.Add(NewListButton(NewListText("選用此流程的試驗與產物供另立試驗審查", "Select this run's trial and artifact for a separate-trial review"), SelectRunForSuccessor, false));
            resume.Controls.Add(nativeRunActions);
            resume.Controls.Add(NewListButton(NewListText("核對輸入後繼續", "Verify inputs and resume"), ResumeNewModlist, false));
            newListMessage = Theme.Muted(newListLastMessage.Length > 0 ? newListLastMessage : NewListText("尚未執行；不代表已完成配單或相容性驗收。", "Not running; no completed-modlist or compatibility acceptance is implied."), width - Ui.S(28));
            resume.Controls.Add(newListMessage);
            root.Controls.Add(Theme.Muted(NewListText(
                "即使試驗已安裝，仍可能有衝突、容器、補丁、繁中與實機缺口。原生生成僅能透過獨立的明確准入操作；不自動啟動遊戲、同步正式設定檔或宣告 CTD 已解決（唯一會啟動遊戲的是『讀取試驗回饋』卡片中、需明確點擊的單次試驗綁定觀察啟動，不是完整 QA 或驗收）。",
                "Installed trials can still have conflict, container, patch, localization and runtime gaps. Native generation requires the separate explicitly admitted action; no automatic game launch, profile promotion or CTD-fix claim (the only action here that starts the game is the explicitly clicked, single trial-bound observed launch on the trial-feedback card: not full QA, not acceptance)."), width));
        }

        string NewDiscoveryDirectory(string kind = "candidate-discovery")
        {
            string parent = Path.Combine(Places.Evidence, kind);
            string dir = Path.Combine(parent, DateTime.UtcNow.ToString("yyyyMMdd-HHmmss") + "-" + Guid.NewGuid().ToString("N"));
            if (Directory.Exists(dir) || File.Exists(dir)) { throw new IOException("Discovery destination already exists"); }
            // Output writers in modops also enforce alias/link and protected-target checks.
            Directory.CreateDirectory(dir);
            return dir;
        }

        void RunCandidateDiscovery(bool fetch)
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                if (!File.Exists(discoveryRequest.Trim())) { throw new FileNotFoundException(NewListText("請選擇發現請求 JSON。", "Select a discovery request JSON.")); }
                Settings s = Settings.Load();
                string dir = NewDiscoveryDirectory(), snapshot = Path.Combine(dir, "snapshot.json");
                string command = "--mo2 " + Quote(s.Mo2Root) + " --report " + Quote(Path.Combine(dir, "report.json")) +
                    " discover-candidates --request " + Quote(discoveryRequest.Trim()) + " --out " + Quote(snapshot) + " --target-mo2 " + Quote(s.Mo2Root);
                if (discoveryPrevious.Trim().Length > 0) { command += " --previous " + Quote(discoveryPrevious.Trim()); }
                if (fetch) { command += " --fetch"; }
                repeatTimer.Stop();
                NewListStatus(NewListText("候選發現輸出：", "Candidate discovery output: ") + snapshot);
                RunModops(command, delegate(int code)
                {
                    if (IsDisposed) { return; }
                    if ((code == 0 || code == 3 || code == 4) && File.Exists(snapshot) && fetch)
                    {
                        discoveryPrevious = snapshot; discoverySnapshot = snapshot;
                        if (discoveryPreviousBox != null && !discoveryPreviousBox.IsDisposed) { discoveryPreviousBox.Text = snapshot; }
                        if (discoverySnapshotBox != null && !discoverySnapshotBox.IsDisposed) { discoverySnapshotBox.Text = snapshot; }
                        SetFlag("discovery.last_snapshot", snapshot);
                    }
                    NewListStatus(NewListText("來源擷取結束（不代表候選已審核），結束碼 ", "Source capture ended (not candidate approval), exit ") + code + ": " + snapshot);
                    ShowLog();
                });
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void ImportDiscoveredCandidates()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                if (!File.Exists(discoverySnapshot.Trim())) { throw new FileNotFoundException(NewListText("請選擇來源快照。", "Select a source snapshot.")); }
                Settings s = Settings.Load();
                string dir = NewDiscoveryDirectory(), catalogue = Path.Combine(dir, "unreviewed-candidates.json");
                repeatTimer.Stop();
                RunModops("--mo2 " + Quote(s.Mo2Root) + " --report " + Quote(Path.Combine(dir, "report.json")) +
                    " candidate-intake --observations " + Quote(discoverySnapshot.Trim()) + " --out " + Quote(catalogue) + " --target-mo2 " + Quote(s.Mo2Root), delegate(int code)
                {
                    if (IsDisposed) { return; }
                    // Do not select this as an install input or start another command: intake never grants review.
                    NewListStatus(NewListText("未審核候選目錄（需補齊審核資料），結束碼 ", "Unreviewed catalogue (evidence review still required), exit ") + code + ": " + catalogue);
                    ShowLog();
                });
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        static string FileSha256Hex(string path)
        {
            using (System.Security.Cryptography.SHA256 hash = System.Security.Cryptography.SHA256.Create())
            using (FileStream file = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                if (file.Length > 16L * 1024 * 1024) return null;
                return BitConverter.ToString(hash.ComputeHash(file)).Replace("-", "").ToLowerInvariant();
            }
        }

        // draftSource == null checks a recorded review (exit 0, PASS); otherwise a draft (exit 3, NEEDS_HUMAN, DRAFT_REVIEW)
        // bound to the exact bytes of that source catalogue. Neither outcome is install or runtime authority.
        static bool CandidateReviewOutput(string reportFile, string output, string draftSource = null)
        {
            bool draft = draftSource != null;
            foreach (string path in new[] { reportFile, output })
            {
                if (!File.Exists(path) || new FileInfo(path).Length > 16L * 1024 * 1024 ||
                    (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) return false;
            }
            Dictionary<string, object> report = Json.ReadObject(reportFile);
            object schema, stage, status, section;
            if (report == null || !report.TryGetValue("schema", out schema) || !object.Equals(schema, "modops.stage-report.v1") ||
                !report.TryGetValue("stage", out stage) || !object.Equals(stage, draft ? "prepare-candidate-review" : "review-candidates") ||
                !report.TryGetValue("status", out status) || !object.Equals(status, draft ? "NEEDS_HUMAN" : "PASS") ||
                !report.TryGetValue("candidate_review", out section)) return false;
            Dictionary<string, object> result = section as Dictionary<string, object>;
            object digest, scope;
            if (result == null || !result.TryGetValue("schema", out schema) || !object.Equals(schema, "modops.candidate-review-result.v1") ||
                !result.TryGetValue("status", out status) || !object.Equals(status, draft ? "DRAFT_REVIEW" : "REVIEW_RECORDED") ||
                !result.TryGetValue("scope", out scope) || !object.Equals(scope, "catalogue-metadata-only") ||
                !result.TryGetValue("output_sha256", out digest) || !(digest is string)) return false;
            foreach (string flag in new[] { "review_assertions_authenticated", "evidence_semantics_verified", "authorizes_install", "runtime_ready", "accepted" })
            {
                object value;
                if (!result.TryGetValue(flag, out value) || !object.Equals(value, false)) return false;
            }
            if (!string.Equals(FileSha256Hex(output), (string)digest, StringComparison.Ordinal)) return false;
            if (!draft) return true;
            Dictionary<string, object> dossier = Json.ReadObject(output);
            object attested, bound;
            return dossier != null && dossier.TryGetValue("owner_review_attested", out attested) && object.Equals(attested, false) &&
                dossier.TryGetValue("catalogue_sha256", out bound) && bound is string &&
                string.Equals(FileSha256Hex(draftSource), (string)bound, StringComparison.Ordinal);
        }

        // The evidence bundle prepare-candidate-review reports beside a draft: the report, the exact manifest, every member's bytes
        // and the draft's evidence/provenance references must agree, and the folder holds nothing else. Plumbing only: no review
        // meaning, approval or install authority follows from it.
        // With research != null (the selected snapshot file) the bundle is the v2 bundle: the same checks plus exactly one source-research
        // member that is byte-identical to that file, cited by the v2 dossier and by every candidate, and never used as provenance.
        static bool CandidateProvenanceBundle(string reportFile, string output, string indexFile, string bundle, string research = null)
        {
            Dictionary<string, object> report = Json.ReadObject(reportFile), dossier = Json.ReadObject(output);
            object value;
            Dictionary<string, object> result = report != null && report.TryGetValue("candidate_review", out value) ? value as Dictionary<string, object> : null;
            Dictionary<string, object> provenance = result != null && result.TryGetValue("provenance", out value) ? value as Dictionary<string, object> : null;
            if (dossier == null || provenance == null || !object.Equals(CrText(provenance, "status"), "BUNDLE_COMPLETE")) return false;
            string folder = Path.GetFullPath(bundle);
            string reported = CrText(provenance, "path");
            if (reported == null || !string.Equals(Path.GetFullPath(reported), folder, StringComparison.OrdinalIgnoreCase)) return false;
            if (!Directory.Exists(folder) || (File.GetAttributes(folder) & FileAttributes.ReparsePoint) != 0) return false;
            Dictionary<string, object> index = provenance.TryGetValue("index", out value) ? value as Dictionary<string, object> : null;
            if (index == null || !CrFile(indexFile, CrText(index, "sha256"), index.TryGetValue("bytes", out value) ? value : null)) return false;
            Dictionary<string, object> manifestRef = provenance.TryGetValue("manifest", out value) ? value as Dictionary<string, object> : null;
            if (manifestRef == null || !object.Equals(CrText(manifestRef, "name"), ".provenance-bundle.json")) return false;
            string manifestFile = Path.Combine(folder, ".provenance-bundle.json");
            if (!CrFile(manifestFile, CrText(manifestRef, "sha256"), manifestRef.TryGetValue("bytes", out value) ? value : null)) return false;
            System.Collections.IList members = provenance.TryGetValue("members", out value) ? value as System.Collections.IList : null;
            System.Collections.IList evidence = dossier.TryGetValue("evidence", out value) ? value as System.Collections.IList : null;
            System.Collections.IList rows = dossier.TryGetValue("candidates", out value) ? value as System.Collections.IList : null;
            if (members == null || evidence == null || rows == null || members.Count == 0 || members.Count != evidence.Count || members.Count > 127) return false;
            Dictionary<string, object> manifest = Json.ReadObject(manifestFile);
            System.Collections.IList listed = manifest != null && manifest.TryGetValue("members", out value) ? value as System.Collections.IList : null;
            if (manifest == null || listed == null || listed.Count != members.Count ||
                !object.Equals(CrText(manifest, "schema"), research == null ? "modops.candidate-provenance-bundle.v1" : "modops.candidate-provenance-bundle.v2") ||
                !object.Equals(CrText(dossier, "schema"), research == null ? "modops.candidate-review.v1" : "modops.candidate-review.v2") ||
                !object.Equals(CrText(manifest, "status"), "COMPLETE") ||
                !object.Equals(CrText(manifest, "candidates_sha256"), CrText(dossier, "catalogue_sha256"))) return false;
            foreach (string flag in new[] { "network", "semantic_review", "owner_review_attested", "authorizes_install" })
                if (!manifest.TryGetValue(flag, out value) || !object.Equals(value, false)) return false;
            List<string> names = new List<string> { ".provenance-bundle.json" };
            Dictionary<string, bool> ids = new Dictionary<string, bool>();
            string researchId = null, researchSha = research == null ? null : FileSha256Hex(research);
            if (research != null && researchSha == null) return false;
            for (int i = 0; i < members.Count; i++)
            {
                Dictionary<string, object> member = members[i] as Dictionary<string, object>, mirrored = listed[i] as Dictionary<string, object>;
                Dictionary<string, object> cited = evidence[i] as Dictionary<string, object>;
                if (member == null || mirrored == null || cited == null) return false;
                string sha = CrText(member, "sha256"), name = CrText(member, "name"), id = CrText(member, "id"), kind = CrText(member, "kind");
                bool isResearch = research != null && kind == "source-research";
                string prefix = isResearch ? "research" : "provenance";
                if (sha == null || sha.Length != 64 || sha.Trim("0123456789abcdef".ToCharArray()).Length != 0 ||
                    name != prefix + "-" + sha + ".json" || id != prefix + "." + sha || ids.ContainsKey(id) ||
                    (!isResearch && kind != "observations" && kind != "reviewed-catalogue")) return false;
                if (isResearch)
                {
                    if (researchId != null || !string.Equals(sha, researchSha, StringComparison.Ordinal)) return false;
                    researchId = id;
                }
                object bytes;
                if (!member.TryGetValue("bytes", out bytes) || !CrFile(Path.Combine(folder, name), sha, bytes)) return false;
                foreach (string key in new[] { "id", "name", "sha256", "kind" })
                    if (!object.Equals(CrText(mirrored, key), CrText(member, key))) return false;
                if (!object.Equals(CrText(cited, "id"), id) || !object.Equals(CrText(cited, "path"), name) || !object.Equals(CrText(cited, "sha256"), sha) ||
                    !object.Equals(CrText(cited, "kind"), kind) || !CrNumber(cited, "bytes", bytes) || !CrNumber(mirrored, "bytes", bytes)) return false;
                ids[id] = false;
                names.Add(name);
            }
            if ((research != null) != (researchId != null)) return false;
            Dictionary<string, object> dossierResearch = research == null ? null : CrMap(dossier, "research");
            Dictionary<string, object> reportResearch = research == null ? null : CrMap(result, "research");
            if (research != null)
            {
                if (dossierResearch == null || !object.Equals(CrText(dossierResearch, "evidence"), researchId)) return false;
                if (reportResearch == null || !object.Equals(CrText(reportResearch, "evidence"), researchId) || !object.Equals(CrText(reportResearch, "sha256"), researchSha)) return false;
                foreach (string flag in new[] { "is_provenance", "is_review_document", "semantic_review", "owner_review_attested" })
                    if (!reportResearch.TryGetValue(flag, out value) || !object.Equals(value, false)) return false;
            }
            foreach (object row in rows)
            {
                Dictionary<string, object> candidate = row as Dictionary<string, object>;
                string cited = candidate == null ? null : CrText(candidate, "provenance");
                if (cited == null || !ids.ContainsKey(cited) || cited == researchId) return false;
                ids[cited] = true;
                if (research != null)
                {
                    Dictionary<string, object> reference = CrMap(candidate, "research");
                    if (reference == null || !object.Equals(CrText(reference, "evidence"), researchId)) return false;
                }
            }
            if (researchId != null) ids[researchId] = true;
            foreach (bool used in ids.Values) if (!used) return false;
            string[] entries = Directory.GetFileSystemEntries(folder);
            if (entries.Length != names.Count) return false;
            foreach (string entry in entries)
                if (!names.Contains(Path.GetFileName(entry)) || (File.GetAttributes(entry) & (FileAttributes.ReparsePoint | FileAttributes.Directory)) != 0) return false;
            return true;
        }

        static string CrText(Dictionary<string, object> map, string key) { object v; return map != null && map.TryGetValue(key, out v) ? v as string : null; }

        static Dictionary<string, object> CrMap(Dictionary<string, object> map, string key) { object v; return map != null && map.TryGetValue(key, out v) ? v as Dictionary<string, object> : null; }

        static long CrCount(Dictionary<string, object> map, string key)
        {
            object v;
            try { return map != null && map.TryGetValue(key, out v) && v != null ? Convert.ToInt64(v) : -1; }
            catch (Exception) { return -1; }
        }

        static bool CrNumber(Dictionary<string, object> map, string key, object expected)
        {
            object v;
            try { return map.TryGetValue(key, out v) && expected != null && v != null && Convert.ToInt64(v) == Convert.ToInt64(expected); }
            catch (Exception) { return false; }
        }

        // One plain file whose length and SHA-256 equal the report's claims (never a link; at most 16 MiB).
        static bool CrFile(string path, string sha, object bytes)
        {
            try
            {
                if (sha == null || bytes == null || !File.Exists(path) || (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) return false;
                return new FileInfo(path).Length == Convert.ToInt64(bytes) && string.Equals(FileSha256Hex(path), sha, StringComparison.Ordinal);
            }
            catch (Exception) { return false; }
        }

        // A research snapshot may be selected only while it is a captured (CAPTURED or PARTIAL, fetch-requested) snapshot that binds the
        // exact bytes of the selected catalogue and grants nothing. Plumbing only: the toolkit strictly re-validates every row, document and
        // passage when drafting or reviewing, and nothing here reads the author text for meaning.
        static bool ResearchBindsCatalogue(string research, string catalogue, out Dictionary<string, object> data)
        {
            data = null;
            try
            {
                if (!File.Exists(research) || !File.Exists(catalogue) || new FileInfo(research).Length > 16L * 1024 * 1024 ||
                    (File.GetAttributes(research) & FileAttributes.ReparsePoint) != 0) return false;
                string bound = FileSha256Hex(catalogue);
                data = Json.ReadObject(research);
                Dictionary<string, object> input = CrMap(data, "input");
                object flag;
                if (bound == null || data == null || input == null || !object.Equals(CrText(data, "schema"), "modops.candidate-research.v1") ||
                    !object.Equals(CrText(input, "catalogue_sha256"), bound) || !object.Equals(CrText(data, "qualification"), "unreviewed")) return false;
                string status = CrText(data, "status");
                if (status != "CAPTURED" && status != "PARTIAL") return false;
                // CAPTURED only while every row is captured with a confirmed source identity; PARTIAL only while some row is not. The toolkit
                // re-derives both from the retained rows, so a snapshot whose own counts disagree with its status is never selected.
                Dictionary<string, object> scopeView = CrMap(data, "scope_view"), byStatus = CrMap(scopeView, "by_status");
                if (scopeView == null || byStatus == null) return false;
                long rows = CrCount(scopeView, "candidates"), captured = CrCount(byStatus, "captured");
                if (rows < 1 || captured < 0 || captured > rows) return false;
                if (status == "CAPTURED" && (captured != rows || CrCount(scopeView, "identity_confirmed") != rows)) return false;
                if (status == "PARTIAL" && captured == rows) return false;
                foreach (string name in new[] { "credentials_used", "asset_downloaded", "links_followed", "semantic_review", "rights_inferred", "authorizes_install", "accepted" })
                    if (!data.TryGetValue(name, out flag) || !object.Equals(flag, false)) return false;
                return data.TryGetValue("fetch_requested", out flag) && object.Equals(flag, true);
            }
            catch (Exception) { return false; }
        }

        // The research-candidates report beside a snapshot: stage, exit code, status, result flags and both SHA-256 bindings (the exact
        // catalogue and the exact snapshot) must agree. Exit 3 is a CAPTURED snapshot, exit 4 a PARTIAL one; an offline plan is never accepted.
        static bool CandidateResearchOutput(string reportFile, string output, string catalogue, int code)
        {
            if (code != 3 && code != 4) return false;
            foreach (string path in new[] { reportFile, output })
            {
                if (!File.Exists(path) || new FileInfo(path).Length > 16L * 1024 * 1024 || (File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) return false;
            }
            Dictionary<string, object> report = Json.ReadObject(reportFile), section = CrMap(report, "candidate_research"), data;
            object value;
            if (report == null || section == null || !object.Equals(CrText(report, "schema"), "modops.stage-report.v1") ||
                !object.Equals(CrText(report, "stage"), "research-candidates") || !object.Equals(CrText(report, "status"), code == 3 ? "NEEDS_HUMAN" : "DEFER") ||
                !object.Equals(CrText(section, "schema"), "modops.candidate-research-result.v1") ||
                !object.Equals(CrText(section, "status"), code == 3 ? "CAPTURED" : "PARTIAL") || !object.Equals(CrText(section, "scope"), "author-source-text")) return false;
            foreach (string flag in new[] { "semantic_review", "rights_inferred", "authorizes_install", "runtime_ready", "accepted" })
                if (!section.TryGetValue(flag, out value) || !object.Equals(value, false)) return false;
            if (!section.TryGetValue("fetch_requested", out value) || !object.Equals(value, true)) return false;
            Dictionary<string, object> binding = CrMap(CrMap(section, "inputs"), "candidates");
            string catalogueSha = FileSha256Hex(catalogue);
            if (catalogueSha == null || !object.Equals(CrText(binding, "sha256"), catalogueSha) ||
                !string.Equals(FileSha256Hex(output), CrText(section, "output_sha256"), StringComparison.Ordinal)) return false;
            return ResearchBindsCatalogue(output, catalogue, out data) && object.Equals(CrText(data, "status"), CrText(section, "status"));
        }

        // Counts come from the snapshot's own scope view and describe only the researched catalogue rows; nothing here is a verdict.
        static string ResearchSummary(Dictionary<string, object> data)
        {
            Dictionary<string, object> scope = CrMap(data, "scope_view"), by = CrMap(scope, "by_status"), reqs = CrMap(scope, "requirements");
            object open = null;
            if (scope != null) scope.TryGetValue("unresolved_requirements", out open);
            System.Collections.IList unresolved = open as System.Collections.IList;
            if (scope == null || by == null || reqs == null || unresolved == null)
                return NewListText("研究快照缺少範圍摘要；草稿時工具會重新驗證。", "The snapshot has no scope summary; the toolkit re-validates it when drafting.");
            return NewListText(
                "研究快照 " + CrText(data, "status") + (CrText(data, "status") == "PARTIAL" ? "（部分研究：不是完整研究，也未經審查）" : "") + "（僅限此目錄的列；未經驗證的作者說法）：候選 " + CrCount(scope, "candidates") + "；已確認來源身分 " + CrCount(scope, "identity_confirmed") + "；已擷取 " + CrCount(by, "captured") +
                "、僅確認身分（無文字） " + CrCount(by, "identity-only") + "、部分 " + CrCount(by, "partial") + "、無法取得來源 " + CrCount(by, "unavailable") + "、不支援 " + CrCount(by, "unsupported") + "、待處理 " + CrCount(by, "pending") + "、身分不符 " + CrCount(by, "mismatch") +
                "；文件 " + CrCount(scope, "documents") + "；列出的需求 " + CrCount(reqs, "listed") + "，其中未對應到目錄模組者 " + unresolved.Count +
                "；任何需求都未視為已解決。",
                "Research snapshot " + CrText(data, "status") + (CrText(data, "status") == "PARTIAL" ? " (partial: not complete research, unreviewed)" : "") + " (this catalogue's rows only; unverified author assertions): candidates " + CrCount(scope, "candidates") + "; source identity confirmed " + CrCount(scope, "identity_confirmed") + "; captured " + CrCount(by, "captured") +
                ", identity-only (no text kept) " + CrCount(by, "identity-only") + ", partial " + CrCount(by, "partial") + ", source unavailable " + CrCount(by, "unavailable") + ", unsupported " + CrCount(by, "unsupported") + ", pending " + CrCount(by, "pending") + ", identity mismatch " + CrCount(by, "mismatch") +
                "; documents " + CrCount(scope, "documents") + "; requirements listed " + CrCount(reqs, "listed") + ", of which not matched to a catalogue mod " + unresolved.Count +
                "; no requirement is treated as resolved.");
        }

        void RefreshResearchLabel()
        {
            if (researchLabel == null || researchLabel.IsDisposed) return;
            string path = researchSnapshot.Trim();
            if (path.Length == 0)
            {
                researchLabel.Text = NewListText("尚未選用作者來源研究快照（選填）。", "No author-source research snapshot selected (optional).");
                return;
            }
            Dictionary<string, object> data;
            if (!ResearchBindsCatalogue(path, newListCandidates.Trim(), out data))
            {
                researchLabel.Text = NewListText("所選研究快照不是綁定目前候選目錄的已連線擷取快照（CAPTURED，或標示為部分、未審查的 PARTIAL；僅規劃、已過期或外來者不可用）；草稿不會使用。",
                    "The selected research snapshot is not a fetched snapshot bound to the current catalogue (CAPTURED, or PARTIAL kept labelled partial and unreviewed; planned-only, stale or foreign snapshots are unusable); drafts will not use it.");
                return;
            }
            researchLabel.Text = ResearchSummary(data);
        }

        // A catalogue change drops a research snapshot that no longer binds the exact selected catalogue bytes; stale rows never survive.
        void RebindResearch()
        {
            if (researchSnapshot.Trim().Length != 0)
            {
                Dictionary<string, object> unused;
                if (!ResearchBindsCatalogue(researchSnapshot.Trim(), newListCandidates.Trim(), out unused))
                {
                    researchSnapshot = "";
                    if (researchBox != null && !researchBox.IsDisposed) researchBox.Text = "";
                }
            }
            RefreshResearchLabel();
        }

        void RunCandidateResearch()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                string catalogue = newListCandidates.Trim();
                if (!File.Exists(catalogue))
                    throw new FileNotFoundException(NewListText("請選擇未審核候選目錄。", "Select an unreviewed catalogue."));
                Settings settings = Settings.Load();
                string dir = NewDiscoveryDirectory("candidate-research"), output = Path.Combine(dir, "research.json"), reportFile = Path.Combine(dir, "report.json");
                repeatTimer.Stop();
                // --fetch is this button's explicit network consent; the backend bounds calls, time and bytes and never follows links.
                RunModops("--mo2 " + Quote(settings.Mo2Root) + " --report " + Quote(reportFile) +
                    " research-candidates --candidates " + Quote(catalogue) + " --out " + Quote(output) + " --fetch" +
                    " --target-mo2 " + Quote(settings.Mo2Root), delegate(int code)
                {
                    if (IsDisposed) { return; }
                    try
                    {
                        if (!CandidateResearchOutput(reportFile, output, catalogue, code))
                        {
                            NewListStatus(NewListText("作者來源擷取未產生可核對的快照，不使用；保留原目錄。", "Author-source capture produced no verifiable snapshot; not used, folder retained.") + " exit " + code + ": " + dir);
                            return;
                        }
                        if (newListCandidates.Trim() != catalogue)
                        {
                            NewListStatus(NewListText("執行中候選目錄已更換；此快照不套用。", "The catalogue changed while capturing; this snapshot is not applied.") + " " + output);
                            return;
                        }
                        researchSnapshot = output;
                        if (researchBox != null && !researchBox.IsDisposed) researchBox.Text = output;
                        RefreshResearchLabel();
                        NewListStatus(code == 3
                            ? NewListText("已保存作者來源快照（未驗證的作者說法，不是審查、來源出處或授權）：", "Author-source snapshot saved (unverified author assertions; not review, provenance or rights): ") + output
                            : NewListText("已保存「部分」作者來源快照（不是完整研究、未經審查；無法確認、不支援或待處理的列仍列為缺口）：", "Author-source snapshot saved as PARTIAL (not complete research, unreviewed; unavailable, unsupported or pending rows remain gaps): ") + output);
                    }
                    catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
                });
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void RunCandidateReviewDraft()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                string source = newListCandidates.Trim(), priorDossier = candidateReview.Trim(), priorEvidence = candidateEvidenceRoot.Trim();
                string index = candidateProvenanceIndex.Trim();
                if (!File.Exists(source))
                    throw new FileNotFoundException(NewListText("請選擇未審核候選目錄。", "Select an unreviewed catalogue."));
                if (index.Length != 0 && !File.Exists(index))
                    throw new FileNotFoundException(NewListText("來源出處索引不存在；清除欄位可只產生空白草稿。", "The provenance index does not exist; clear the field for a blank draft only."));
                string research = researchSnapshot.Trim();
                if (research.Length != 0)
                {
                    Dictionary<string, object> unusedResearch;
                    if (index.Length == 0)
                        throw new InvalidOperationException(NewListText("作者來源研究需要來源出處索引；研究不能取代來源出處。", "Author-source research needs the provenance index; research never replaces provenance."));
                    if (!ResearchBindsCatalogue(research, source, out unusedResearch))
                        throw new InvalidOperationException(NewListText("研究快照不是綁定此目錄的已連線擷取快照（CAPTURED 或 PARTIAL；僅規劃、已過期或外來者不可用）；不使用。", "The research snapshot is not a fetched snapshot bound to this exact catalogue (CAPTURED or PARTIAL; planned-only, stale or foreign snapshots are unusable); not used."));
                }
                Settings settings = Settings.Load();
                string dir = NewDiscoveryDirectory("candidate-review-draft"), output = Path.Combine(dir, "review-draft.json"), reportFile = Path.Combine(dir, "report.json");
                // With an index the evidence folder is a fresh child of this run's own new folder, so nothing existing is adopted.
                string bundle = index.Length == 0 ? null : Path.Combine(dir, "evidence");
                repeatTimer.Stop();
                RunModops("--mo2 " + Quote(settings.Mo2Root) + " --report " + Quote(reportFile) +
                    " prepare-candidate-review --candidates " + Quote(source) + " --out " + Quote(output) +
                    (bundle == null ? "" : " --provenance-index " + Quote(index) + " --evidence-out " + Quote(bundle)) +
                    (research.Length == 0 ? "" : " --research " + Quote(research)) +
                    " --target-mo2 " + Quote(settings.Mo2Root), delegate(int code)
                {
                    if (IsDisposed) { return; }
                    try
                    {
                        // Exit 3 is the draft's expected NEEDS_HUMAN only when report stage/status and the SHA-bound draft agree;
                        // with an index the reported bundle must also match its manifest, members and the draft's references.
                        if (code != 3 || !CandidateReviewOutput(reportFile, output, source) ||
                            (bundle != null && !CandidateProvenanceBundle(reportFile, output, index, bundle, research.Length == 0 ? null : research)))
                        {
                            NewListStatus(NewListText("草稿未產生或綁定無法核對；保留原目錄，請改用新的證據資料夾重試。", "Draft not produced or its binding is unverifiable; the folder is retained, retry with a fresh evidence folder.") + " exit " + code + ": " + dir);
                            return;
                        }
                        // Fill only empty dossier/evidence paths the user left alone; never touch the catalogue or any attestation.
                        if (priorDossier.Length == 0 && candidateReview.Trim().Length == 0)
                        {
                            candidateReview = output;
                            if (candidateReviewBox != null && !candidateReviewBox.IsDisposed) candidateReviewBox.Text = output;
                            if (bundle != null && priorEvidence.Length == 0 && candidateEvidenceRoot.Trim().Length == 0)
                            {
                                candidateEvidenceRoot = bundle;
                                if (candidateEvidenceBox != null && !candidateEvidenceBox.IsDisposed) candidateEvidenceBox.Text = bundle;
                            }
                        }
                        NewListStatus(NewListText("已產生未授權草稿（尚待人工補齊證據與聲明，不授權任何操作）：", "Non-authorizing draft written (evidence and declarations still need a person; authorizes nothing): ") + output +
                            (bundle == null ? "" : NewListText("；來源證據已複製到 ", "; source evidence copied to ") + bundle));
                    }
                    catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
                });
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void RunCandidateReview()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                string source = newListCandidates.Trim(), review = candidateReview.Trim(), evidence = candidateEvidenceRoot.Trim();
                if (!File.Exists(source) || !File.Exists(review) || !Directory.Exists(evidence))
                    throw new FileNotFoundException(NewListText("請選擇未審核候選目錄、審查 dossier 及證據資料夾。", "Select an unreviewed catalogue, review dossier and evidence folder."));
                Settings settings = Settings.Load();
                string dir = NewDiscoveryDirectory("candidate-review"), output = Path.Combine(dir, "reviewed-candidates.json"), reportFile = Path.Combine(dir, "report.json");
                repeatTimer.Stop();
                RunModops("--mo2 " + Quote(settings.Mo2Root) + " --report " + Quote(reportFile) +
                    " review-candidates --candidates " + Quote(source) + " --review " + Quote(review) + " --evidence-root " + Quote(evidence) +
                    " --out " + Quote(output) + " --target-mo2 " + Quote(settings.Mo2Root), delegate(int code)
                {
                    if (IsDisposed) { return; }
                    try
                    {
                        if (code != 0 || !CandidateReviewOutput(reportFile, output))
                        {
                            NewListStatus(NewListText("審查未完成或輸出綁定無法核對；保留原目錄。", "Review incomplete or output binding unverifiable; original selection retained.") + " exit " + code + ": " + dir);
                            return;
                        }
                        if (newListCandidates.Trim() == source)
                        {
                            newListCandidates = output;
                            if (newListCandidatesBox != null && !newListCandidatesBox.IsDisposed) newListCandidatesBox.Text = output;
                        }
                        NewListStatus(NewListText("已記錄審查，未啟動安裝；執行中若手動更改目錄，不會覆寫選擇。", "Review recorded; no installation started. A selection changed while running is not overwritten.") + " " + output);
                    }
                    catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
                });
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void RunCandidateComposition()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                if (!File.Exists(newListCandidates.Trim()) || !File.Exists(compositionAddon.Trim()) || !File.Exists(compositionRequest.Trim()))
                { throw new FileNotFoundException(NewListText("請選擇基底、附加候選目錄與整合請求。", "Select base/addon catalogues and composition request.")); }
                Settings s = Settings.Load();
                string dir = NewDiscoveryDirectory("candidate-composition"), output = Path.Combine(dir, "unreviewed-candidates.json");
                repeatTimer.Stop();
                RunModops("--mo2 " + Quote(s.Mo2Root) + " --report " + Quote(Path.Combine(dir, "report.json")) +
                    " compose-candidates --base " + Quote(newListCandidates.Trim()) + " --addon " + Quote(compositionAddon.Trim()) +
                    " --request " + Quote(compositionRequest.Trim()) + " --out " + Quote(output) + " --target-mo2 " + Quote(s.Mo2Root), delegate(int code)
                {
                    if (IsDisposed) { return; }
                    NewListStatus(NewListText("整合目錄仍未審核，不自動用於安裝；結束碼 ", "Combined catalogue remains unreviewed, not selected for installation; exit ") + code + ": " + output);
                    ShowLog();
                });
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void RunCandidateLifecycle()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                if (!File.Exists(lifecycleBefore.Trim()) || !File.Exists(lifecycleAfter.Trim()) || !File.Exists(lifecycleRequest.Trim()))
                { throw new FileNotFoundException(NewListText("請選擇前後候選目錄及請求。", "Select before/after catalogues and a request.")); }
                Settings s = Settings.Load();
                string dir = NewDiscoveryDirectory("candidate-lifecycle"), output = Path.Combine(dir, "proposal.json");
                repeatTimer.Stop();
                RunModops("--mo2 " + Quote(s.Mo2Root) + " --report " + Quote(Path.Combine(dir, "report.json")) +
                    " plan-candidate-lifecycle --before " + Quote(lifecycleBefore.Trim()) + " --after " + Quote(lifecycleAfter.Trim()) +
                    " --request " + Quote(lifecycleRequest.Trim()) + " --out " + Quote(output) + " --target-mo2 " + Quote(s.Mo2Root), delegate(int code)
                {
                    if (IsDisposed) { return; }
                    NewListStatus(NewListText("替換提案（未執行、未驗收），結束碼 ", "Replacement proposal (not executed or accepted), exit ") + code + ": " + output);
                    ShowLog();
                });
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void RunSemanticPatch(bool execute, bool package = false)
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                if (!File.Exists(semanticReceipt.Trim()) || !File.Exists(semanticRules.Trim()) || !File.Exists(newListCandidates.Trim()))
                { throw new FileNotFoundException(NewListText("請選擇試驗收據、補丁規則及原始候選目錄。", "Select the trial receipt, patch rules and original candidate catalogue.")); }
                Settings s = Settings.Load();
                string dir = NewDiscoveryDirectory("semantic-overrides"), artifact = Path.Combine(dir, "artifact");
                string command = "--mo2 " + Quote(s.Mo2Root) + " --report " + Quote(Path.Combine(dir, "report.json")) +
                    " patch-trial-overrides --target-mo2 " + Quote(s.Mo2Root) + " --receipt " + Quote(semanticReceipt.Trim()) +
                    " --candidates " + Quote(newListCandidates.Trim()) + " --patch-rules " + Quote(semanticRules.Trim()) +
                    " --out-root " + Quote(artifact);
                // A trial installed from an admission (inline overlays, tables, native output) is audited with that admission; without it the
                // backend stops on the trial's reviewed duplicates instead of guessing.
                if (sourceAdmission.Trim().Length != 0)
                {
                    if (!File.Exists(sourceAdmission.Trim())) throw new FileNotFoundException(NewListText("找不到來源准入 manifest.json。", "The source admission manifest.json does not exist."));
                    command += " --admission " + Quote(sourceAdmission.Trim());
                }
                if (execute) { command += " --execute"; }
                if (package) { command += " --package"; }
                repeatTimer.Stop();
                NewListStatus(NewListText("語義補丁輸出：", "Semantic patch output: ") + artifact);
                RunModops(command, delegate(int code)
                {
                    if (IsDisposed) { return; }
                    NewListStatus(NewListText("補丁操作結束（未安裝、未啟用、未驗收），結束碼 ", "Patch operation ended (not installed, activated or accepted), exit ") + code + ": " + artifact);
                    ShowLog();
                });
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void RunNativeGeneration(string action)
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                if (generationTool.Trim().Length == 0) throw new InvalidOperationException(NewListText("請指定工具根目錄。", "Specify the tool root."));
                Settings s = Settings.Load();
                string command;
                if (action == "provision")
                {
                    command = " ensure-pandora --root " + Quote(generationTool.Trim()) + " --execute";
                }
                else
                {
                    if (action != "prepare" && action != "inspect" && action != "execute" && action != "inspect-completed" && action != "package" && action != "describe") throw new InvalidOperationException("Unknown native action.");
                    if (!File.Exists(semanticReceipt.Trim()) || !File.Exists(newListCandidates.Trim()) ||
                        !Directory.Exists(generationMaterialized.Trim()) || generationContext.Trim().Length == 0)
                        throw new InvalidOperationException(NewListText("請指定試驗收據、候選目錄、已完成的隔離輸入及情境根目錄。", "Specify receipt, catalogue, committed inputs and context root."));
                    command = (action == "prepare" ? " prepare-generation-context" : action == "package" ? " package-generation-output" : " run-generation-context") +
                        " --target-mo2 " + Quote(s.Mo2Root) + " --receipt " + Quote(semanticReceipt.Trim()) +
                        " --candidates " + Quote(newListCandidates.Trim()) + " --materialized-root " + Quote(generationMaterialized.Trim()) +
                        " --pandora-root " + Quote(generationTool.Trim()) + " --gen-root " + Quote(generationContext.Trim());
                    if (generationPlan.Trim().Length != 0) command += " --plan " + Quote(generationPlan.Trim());
                    if (generationIntent.Trim().Length != 0) command += " --admission " + Quote(generationIntent.Trim());
                    if (generationGameDataProvider) command += " --game-data-provider";  // the explicit choice; the backend refuses a root of the other mode
                    if (generationPackedInputs) command += " --packed-inputs";
                    if (action != "prepare")
                    {
                        if (!File.Exists(generationBaseline.Trim()) || generationOutput.Trim().Length == 0 ||
                            (action != "describe" && !File.Exists(generationReview.Trim())))
                            throw new InvalidOperationException(NewListText("請指定正式存檔基準與原生根目錄；除了輸出綁定描述，其餘操作都需要實際審查檔。", "Specify a formal baseline and native root; a real review is required except for describing bindings."));
                        command += " --formal-baseline " + Quote(generationBaseline.Trim()) + " --execution-root " + Quote(generationOutput.Trim());
                        if (action != "describe") command += " --execution-review " + Quote(generationReview.Trim());
                    }
                    if (action == "package")
                    {
                        if (generationPackage.Trim().Length == 0) throw new InvalidOperationException(NewListText("請指定新的原生套件根目錄。", "Specify a new native package root."));
                        command += " --package-root " + Quote(generationPackage.Trim());
                    }
                    if (action == "prepare" || action == "execute" || action == "package") command += " --execute";
                    if (action == "inspect-completed") command += " --inspect-completed";
                    if (action == "describe") command += " --describe-admission";
                }
                string dir = NewDiscoveryDirectory("native-generation");
                repeatTimer.Stop();
                RunModops("--mo2 " + Quote(s.Mo2Root) + " --report " + Quote(Path.Combine(dir, "report.json")) + command, delegate(int code)
                {
                    if (IsDisposed) { return; }
                    // Never retry a retained native attempt or treat exit 0/3 as
                    // output admission. This standalone action is not pipeline resume.
                    NewListStatus(NewListText("原生生成操作已停止（產物不代表安裝或驗收），結束碼 ", "Native action stopped (no output installation/acceptance implied), exit ") + code + ": " + dir);
                    ShowLog();
                });
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void RunTrialLocalization(bool build)
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                if (!File.Exists(semanticReceipt.Trim()) || !File.Exists(newListCandidates.Trim()) || !File.Exists(newListLocalizationRules.Trim()))
                    throw new FileNotFoundException(NewListText("請選擇試驗收據、候選目錄與繁中規則。", "Select the trial receipt, catalogue and localization rules."));
                if (build && (!Directory.Exists(localizationQueueRoot.Trim()) || !File.Exists(localizationTranslated.Trim())))
                    throw new FileNotFoundException(NewListText("請選擇佇列資料夾與翻譯結果。", "Select the queue directory and translated output."));
                Settings s = Settings.Load();
                string dir = NewDiscoveryDirectory("trial-localization"), artifact = Path.Combine(dir, "artifact");
                string command = "--mo2 " + Quote(s.Mo2Root) + " --report " + Quote(Path.Combine(dir, "report.json")) +
                    (build ? " build-trial-localization" : " export-trial-localization") + " --target-mo2 " + Quote(s.Mo2Root) +
                    " --receipt " + Quote(semanticReceipt.Trim()) + " --candidates " + Quote(newListCandidates.Trim()) +
                    " --translation-rules " + Quote(newListLocalizationRules.Trim()) + " --out-root " + Quote(artifact) + " --execute";
                if (newListLocalizationBinary && newListLocalizationInline)
                    throw new InvalidOperationException(NewListText("字串表與內嵌外掛文字是不同流程，請擇一。", "String tables and inline plugin text are separate runs; choose one."));
                if (newListLocalizationInline)
                {
                    if (newListLocalizationEncoding != "utf-8" && newListLocalizationEncoding != "windows-1252")
                        throw new InvalidOperationException(NewListText("內嵌外掛文字需明確選擇來源編碼。", "Inline plugin text needs an explicit source encoding."));
                    command += " --inline-plugin-text --string-source-encoding " + Quote(newListLocalizationEncoding);
                    if (newListLocalizationPackedInterface) command += " --packed-interface";
                }
                List<string> inlineNames = NewModlistRun.ParseInlinePluginLines(newListInlinePlugins);
                if (inlineNames.Count != 0)
                {
                    if (!newListLocalizationInline)
                        throw new InvalidOperationException(NewListText("外掛清單只能與內嵌外掛文字一起使用；請勾選內嵌文字或清空清單。", "A plugin list is only valid with inline plugin text; check it or clear the list."));
                    foreach (string inlineName in NewModlistRun.CanonicalInlinePlugins(inlineNames))
                        command += " --inline-plugin=" + Quote(inlineName);   // the = form keeps a name beginning with '-' from being read as an option
                }
                if (newListLocalizationBinary)
                {
                    if (newListLocalizationEncoding != "utf-8" && newListLocalizationEncoding != "windows-1252")
                        throw new InvalidOperationException(NewListText("字串表處理需明確選擇來源編碼。", "String-table processing needs an explicit source encoding."));
                    command += " --binary-strings --string-source-encoding " + Quote(newListLocalizationEncoding);
                    if (newListLocalizationPackedPrecedence) command += " --packed-precedence";
                    if (newListLocalizationPackedInterface) command += " --packed-interface";
                }
                else if (!newListLocalizationInline && newListLocalizationPackedInterface) command += " --packed-interface";
                if (sourceAdmission.Trim().Length != 0)
                {
                    if (!File.Exists(sourceAdmission.Trim())) throw new FileNotFoundException(NewListText("找不到來源准入 manifest.json。", "The source admission manifest.json does not exist."));
                    command += " --admission " + Quote(sourceAdmission.Trim());
                }
                string fontNote = "";
                if (newListFontSelection.Trim().Length != 0)
                {
                    string fontFile = Path.GetFullPath(newListFontSelection.Trim());
                    if (!File.Exists(fontFile) || new FileInfo(fontFile).Length > 64L * 1024 || (File.GetAttributes(fontFile) & FileAttributes.ReparsePoint) != 0)
                        throw new FileNotFoundException(NewListText("字型選擇檔必須是存在、非連結且不超過 64 KiB 的檔案。", "The font selection must be an existing, non-linked file of at most 64 KiB."));
                    string outputFolder = Path.GetFullPath(dir).TrimEnd('\\', '/') + Path.DirectorySeparatorChar;
                    if (fontFile.StartsWith(outputFolder, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidOperationException(NewListText("字型選擇檔不得放在輸出資料夾內。", "The font selection must not lie inside the output folder."));
                    command += " --font-selection " + Quote(fontFile);
                    fontNote = NewListText("。字型僅為靜態字碼表成員資格（有條件的設定選擇；非字形、算繪、遊戲實際字型或整體語言涵蓋），未取得、修改或安裝任何字型。",
                        ". Fonts: static code-table membership only (a conditional config selection; not glyph shapes, rendering, the game's real font or full-language coverage); no font was acquired, changed or installed.");
                }
                if (build) command += " --queue-root " + Quote(localizationQueueRoot.Trim()) + " --translated " + Quote(localizationTranslated.Trim()) + " --package";
                repeatTimer.Stop();
                RunModops(command, delegate(int code)
                {
                    if (IsDisposed) { return; }
                    if (!build && code == 0) localizationQueueRoot = artifact;
                    NewListStatus(NewListText("繁中隔離產物（未安裝或驗收），結束碼 ", "Localization artifact (not installed or accepted), exit ") + code + ": " + artifact +
                        (newListLocalizationInline ? NewListText("。同名外掛覆蓋檔須另經內嵌外掛審核與逐位元組意圖；遊戲能否顯示其 UTF-8 文字未驗證。",
                            ". Same-name plugin overlays need their own inline-plugin review and byte-exact intent; whether the game renders their UTF-8 text is not verified.") : "") + fontNote);
                    ShowLog();
                });
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        // Surface spelling checks in the UI only: an ordinary drive-rooted path, no control characters or quotes, a length cap and a
        // lowercase hex digest. They establish no safety; the backend re-applies every alias, device, reparse, size and protection guard.
        static bool TrialFeedbackPathSpelling(string value)
        {
            if (value == null || value.Length == 0 || value.Length > 1024) { return false; }
            char drive = value[0];
            if (!((drive >= 'A' && drive <= 'Z') || (drive >= 'a' && drive <= 'z'))) { return false; }
            if (value.Length < 3 || value[1] != ':' || (value[2] != '\\' && value[2] != '/')) { return false; }
            foreach (char c in value) { if (c == '"' || c == '\'' || char.IsControl(c)) { return false; } }
            return true;
        }

        // Exactly 64 lowercase ASCII hex digits; an optional field may be blank. The supplied text is never re-cased.
        static bool TrialFeedbackDigestSpelling(string value, bool optional)
        {
            if (value == null) { return false; }
            if (value.Length == 0) { return optional; }
            if (value.Length != 64) { return false; }
            foreach (char c in value) { if (c < '0' || c > 'f' || (c > '9' && c < 'a')) { return false; } }
            return true;
        }

        // String-only normalizer for this card's comparisons; it never calls Path.GetFullPath and does no IO, so no short name, alias or
        // reparse point is resolved or expanded (that stays with the backend). It accepts an ordinary drive-rooted spelling (see
        // TrialFeedbackPathSpelling), turns '/' into '\\', allows at most one terminal separator and returns the components with their
        // original spelling and case. It refuses (null) an empty interior component, '.' or '..', a component ending in a dot or space,
        // a colon after the drive, wildcard or device-invalid characters and any "~digit" short-name spelling, so such folders cannot be
        // selected here. A drive root alone has no component and is refused. It is a spelling aid, not a filesystem proof.
        static string TrialFeedbackNormalizedPath(string value)
        {
            if (!TrialFeedbackPathSpelling(value)) { return null; }
            string text = value.Replace('/', '\\');
            if (text[text.Length - 1] == '\\') { text = text.Substring(0, text.Length - 1); }
            if (text.Length < 4) { return null; }
            string[] parts = text.Substring(3).Split('\\');
            foreach (string part in parts)
            {
                if (part.Length == 0 || part == "." || part == "..") { return null; }
                char last = part[part.Length - 1];
                if (last == '.' || last == ' ') { return null; }
                for (int i = 0; i < part.Length; i++)
                {
                    char c = part[i];
                    if (c == ':' || c == '*' || c == '?' || c == '<' || c == '>' || c == '|' || c == '"') { return null; }
                    if (c == '~' && i + 1 < part.Length && part[i + 1] >= '0' && part[i + 1] <= '9') { return null; }
                }
            }
            return text.Substring(0, 3) + string.Join("\\", parts);
        }

        // The selected output folder stays an input string, compared as normalized text only (TrialFeedbackNormalizedPath: no
        // GetFullPath, no resolution, nothing read, created or probed). The boundary is the normalized evidence root plus exactly one
        // separator, so a folder equal to the root is refused while a real descendant passes, case-insensitively. The returned parent
        // keeps the selected spelling; the backend re-proves the real path, plain ancestry, markers and protected trees.
        static string TrialFeedbackOutputParent(string selected)
        {
            string root = TrialFeedbackNormalizedPath(Places.Evidence), folder = TrialFeedbackNormalizedPath(selected);
            if (root == null || folder == null) { return null; }
            string boundary = root + "\\";
            if (folder.Length <= boundary.Length || !folder.StartsWith(boundary, StringComparison.OrdinalIgnoreCase)) { return null; }
            return folder;
        }

        // One explicit, read-only reader call, with caller-supplied digests (pinned mode) or the locally observed, unpinned option and
        // no digest: fixed option names, derived fresh output names, no attachment, no reading/hashing/creating of evidence here, and no
        // promotion of an exit code into acceptance.
        void RunTrialFeedbackReader()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                string receipt = trialFeedbackReceipt.Trim(), launch = trialFeedbackLaunch.Trim(),
                    resultSha = trialFeedbackResultSha.Trim(), verdictSha = trialFeedbackVerdictSha.Trim(),
                    baseline = trialFeedbackBaseline.Trim(), rules = trialFeedbackRules.Trim(),
                    outputFolder = trialFeedbackOutputFolder.Trim();
                bool observed = trialFeedbackObserved;   // captured with the fields at click
                List<string> refused = new List<string>();
                if (!TrialFeedbackPathSpelling(receipt)) { refused.Add(NewListText("收據", "receipt")); }
                if (!TrialFeedbackPathSpelling(launch)) { refused.Add(NewListText("啟動輸出資料夾", "launch output folder")); }
                if (!TrialFeedbackPathSpelling(baseline)) { refused.Add(NewListText("正式存檔基準", "formal-save baseline")); }
                if (rules.Length != 0 && !TrialFeedbackPathSpelling(rules)) { refused.Add(NewListText("重新評估規則", "reassessment rules")); }
                if (!TrialFeedbackPathSpelling(outputFolder)) { refused.Add(NewListText("既有輸出子資料夾", "existing output subfolder")); }
                if (observed)
                {
                    // A stale value is refused, never ignored or cleared; whitespace-only is blank after the Trim above.
                    if (resultSha.Length != 0) { refused.Add(NewListText("result.json SHA256（本機觀察模式必須留白）", "result.json SHA256 (must be blank in the locally observed mode)")); }
                    if (verdictSha.Length != 0) { refused.Add(NewListText("verdict.json SHA256（本機觀察模式必須留白）", "verdict.json SHA256 (must be blank in the locally observed mode)")); }
                }
                else
                {
                    if (!TrialFeedbackDigestSpelling(resultSha, false)) { refused.Add(NewListText("result.json SHA256", "result.json SHA256")); }
                    if (!TrialFeedbackDigestSpelling(verdictSha, true)) { refused.Add(NewListText("verdict.json SHA256", "verdict.json SHA256")); }
                }
                if (refused.Count != 0)
                {
                    Log(NewListText("欄位不符合表面的路徑／小寫十六進位格式（僅字面檢查；完整的別名、裝置、連結、大小與保護檢查仍由工具執行）：",
                        "Fields do not match the surface path / lowercase-hex spelling (a lexical UI check only; the toolkit still runs every alias, device, reparse, size and protection guard): ") + string.Join(", ", refused.ToArray()));
                    ShowLog();
                    return;
                }
                // The destination parent is the selected existing subfolder: never a folder this page creates or falls back to, and never
                // the evidence root itself. Only the string-only strict-descendant check runs here; existence, aliases and protection stay the
                // toolkit's own proof immediately before the write.
                string outputParent = TrialFeedbackOutputParent(outputFolder);
                if (outputParent == null)
                {
                    Log(NewListText("所選輸出子資料夾必須嚴格位於證據根目錄之下，且路徑只能使用一般拼寫（不接受 . 或 .. 、空白元件、結尾為點或空白、~數字短名稱及萬用字元；僅文字比較，不檢查是否存在，也不建立任何資料夾；根目錄：",
                        "The selected output subfolder must lie strictly below the evidence root and use ordinary spelling (no . or .. , empty components, components ending in a dot or space, ~digit short names or wildcard characters; a string comparison only, no existence check and no folder is created; required root: ") + Places.Evidence +
                        NewListText("）。已停止，未啟動閱讀程序：", "); the reader was not started:"));
                    ShowLog();
                    return;
                }
                Settings s = Settings.Load();
                string target = s.Mo2Root;   // the MO2 instance in Settings, captured at click
                string runId = Guid.NewGuid().ToString("N");
                string outPath = Path.Combine(outputParent, "trial-feedback-" + runId + ".json");
                string reportPath = Path.Combine(outputParent, "trial-feedback-" + runId + ".report.json");
                string launcherRoot;
                if (!TrialFeedbackLauncherRoot(out launcherRoot)) { return; }
                string command = "--mo2 " + Quote(target) + " --report " + Quote(reportPath) +
                    " trial-feedback --target-mo2 " + Quote(target) +
                    " --receipt " + Quote(receipt) + " --launch-dir " + Quote(launch) +
                    (observed ? " --locally-observed-inputs" : " --expect-result-sha256 " + Quote(resultSha)) +
                    " --formal-baseline " + Quote(baseline) + " --out " + Quote(outPath);
                if (!observed && verdictSha.Length != 0) { command += " --expect-verdict-sha256 " + Quote(verdictSha); }
                if (rules.Length != 0) { command += " --reassess-rules " + Quote(rules); }
                if (launcherRoot != null) { command += " --launcher-evidence-root " + Quote(launcherRoot); }
                repeatTimer.Stop();
                bool started = RunModops(command, delegate(int code)
                {
                    if (IsDisposed) { return; }
                    // Neutral diagnostics only: exit 0 is not runtime verification, and nothing is adopted or attached.
                    Log(NewListText("回饋閱讀程序結束碼 ", "Reader process returned exit ") + code +
                        NewListText("；輸出未經獨立驗證，也未附件到任何已儲存的執行。要求的寫入位置（不宣稱其存在）：",
                            "; output has not been independently verified or attached to any saved run. Requested destinations (not claimed to exist): ") +
                        outPath + " " + reportPath);
                    ShowLog();
                });
                if (!started)
                {
                    Log(NewListText("前置條件已停止，未啟動閱讀程序；要求的寫入位置不宣稱存在：", "A precondition stopped the reader before it started; the requested destinations are not claimed to exist: ") + outPath + " " + reportPath);
                    ShowLog();
                }
            }
            catch (Exception ex) { Log(ex.Message); ShowLog(); }
        }

        // The evidence folder a packaged launcher passes as --launcher-evidence-root (null in a development checkout, which uses the
        // checkout's own folder). Shared by the manual reader and the saved-run inspection: the packaged launcher's own known-folder folder
        // must equal the environment-derived one; nothing is overridden, repaired or fallen back to, and no folder is created. False means
        // it refused (already logged) and the caller must stop before starting anything.
        bool TrialFeedbackLauncherRoot(out string launcherRoot)
        {
            launcherRoot = null;
            if (Places.DevMode) { return true; }
            string localAppData = Environment.GetEnvironmentVariable("LOCALAPPDATA");
            // Both sides go through the same string-only normalizer; no path is expanded, resolved or canonicalized.
            string expected = null, selected = TrialFeedbackNormalizedPath(Places.Evidence);
            string localNormalized = TrialFeedbackNormalizedPath(localAppData);
            if (localNormalized != null) { expected = localNormalized + "\\SkyrimModOps\\evidence"; }
            if (expected == null || selected == null || !string.Equals(expected, selected, StringComparison.OrdinalIgnoreCase))
            {
                Log(NewListText("打包版啟動器的證據資料夾與由 LOCALAPPDATA 環境值推導的 SkyrimModOps\\evidence 不一致；已停止，未覆寫環境、未退回套件目錄，也沒有建立任何資料夾：",
                    "This packaged launcher's evidence folder does not equal the SkyrimModOps\\evidence folder derived from the LOCALAPPDATA environment value; stopped without overriding the environment, falling back to the payload or creating any folder: ") + Places.Evidence);
                ShowLog();
                return false;
            }
            launcherRoot = Places.Evidence;   // exactly this folder; the backend validates it again
            return true;
        }

        // One explicit, read-only call of the toolkit's inspect-trial-feedback with a saved run state, the saved feedback document and
        // stage report you name, and the formal-save baseline you name: a fixed argument list, no global --report, no digest. Only lexical
        // spelling checks run here; nothing is opened, hashed, parsed, listed or created and nothing is written or attached by this page.
        // The only view is the process diagnostics in the log below, which the toolkit prints only after all of its own checks passed.
        void RunSavedFeedbackInspection()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                Settings s = Settings.Load();
                string target = s.Mo2Root;   // the MO2 instance in Settings, captured at click
                string runState = newListStateFile.Trim(), document = trialFeedbackDocument.Trim(), stageReport = trialFeedbackStageReport.Trim(),
                    baseline = trialFeedbackBaseline.Trim();
                List<string> refused = new List<string>();
                if (!TrialFeedbackPathSpelling(target)) { refused.Add(NewListText("設定中的 MO2 目標", "MO2 target in Settings")); }
                if (!TrialFeedbackPathSpelling(runState)) { refused.Add(NewListText("流程狀態檔", "run state file")); }
                if (!TrialFeedbackPathSpelling(document)) { refused.Add(NewListText("回饋文件", "feedback document")); }
                if (!TrialFeedbackPathSpelling(stageReport)) { refused.Add(NewListText("回饋階段報告", "feedback stage report")); }
                if (!TrialFeedbackPathSpelling(baseline)) { refused.Add(NewListText("正式存檔基準", "formal-save baseline")); }
                if (refused.Count != 0)
                {
                    Log(NewListText("欄位不符合表面的路徑格式（僅字面檢查；完整的別名、裝置、連結、大小與保護檢查仍由工具執行）：",
                        "Fields do not match the surface path spelling (a lexical UI check only; the toolkit still runs every alias, device, reparse, size and protection guard): ") + string.Join(", ", refused.ToArray()));
                    ShowLog();
                    return;
                }
                string launcherRoot;
                if (!TrialFeedbackLauncherRoot(out launcherRoot)) { return; }
                string command = "--mo2 " + Quote(target) + " inspect-trial-feedback --target-mo2 " + Quote(target) +
                    " --run-state " + Quote(runState) + " --document " + Quote(document) + " --feedback-report " + Quote(stageReport) +
                    " --formal-baseline " + Quote(baseline);
                if (launcherRoot != null) { command += " --launcher-evidence-root " + Quote(launcherRoot); }
                repeatTimer.Stop();
                bool started = RunModops(command, delegate(int code)
                {
                    if (IsDisposed) { return; }
                    // Neutral diagnostics only: exit 0 means the checked bindings agreed, not that the feedback passed, and nothing is adopted.
                    Log(NewListText("回饋檢查程序結束碼 ", "Inspector process returned exit ") + code +
                        NewListText("；上方文字是工具的診斷輸出：未簽名、未驗證其真實性、未保存、未附件到任何執行，也不是執行期驗證或驗收；結束碼 0 只表示所檢查的綁定一致，不是回饋通過。",
                            "; the text above is the toolkit's diagnostic output: unsigned, not authenticated, not saved, not attached to any run, and not runtime verification or acceptance; exit 0 only means the checked bindings agreed, not that the feedback passed."));
                    ShowLog();
                });
                if (!started)
                {
                    Log(NewListText("前置條件已停止，未啟動檢查程序。", "A precondition stopped the inspector before it started."));
                    ShowLog();
                }
            }
            catch (Exception ex) { Log(ex.Message); ShowLog(); }
        }

        // Surface spelling check for the explicit trial profile name only: a plain name that survives one quoted command-line argument, never trimmed
        // or defaulted. It establishes nothing; the launch script's own safe-name, exact-spelling and receipt-match checks stay authoritative.
        static bool TrialLaunchProfileSpelling(string value)
        {
            if (value == null || value.Length == 0 || value.Length > 128) { return false; }
            if (value != value.Trim() || value[0] == '-' || value[value.Length - 1] == '.' || value == "." || value == "..") { return false; }
            for (int i = 0; i < value.Length; i++)
            {
                char c = value[i];
                if (char.IsControl(c) || "\\/:*?\"<>|".IndexOf(c) >= 0) { return false; }
                if (c == '~' && i + 1 < value.Length && value[i + 1] >= '0' && value[i + 1] <= '9') { return false; }
            }
            return true;
        }

        // One explicit, trial-bound observed launch: exactly one Invoke-QaLaunch.ps1 run (the same hardened PowerShell command line the other QA launches use,
        // through RunProcess) with the receipt and baseline of the reader card, the explicit profile name, the optional admission and a fresh GUID folder
        // below the evidence root. It passes no -AutoFrames/-Frames/-KeepRunning/-Pilot/-NoVision or other switch, so it is one observed launch, not
        // T1-T6, performance or acceptance. The UI does lexical checks only: no receipt, baseline, profile, admission or output is opened, hashed, listed
        // or created here; the script's own guards (receipt location, profile spelling and receipt match, audit PASS, baseline coverage, local saves,
        // fresh OutDir, formal-save checks) run before the game starts. Some checks run after output-folder creation; refusals may retain evidence.
        // Nothing here is automatic: it runs from this button only.
        // Environment: RunProcess's Start() drops every inherited MODOPS_* path override and sets the settings, rules, evidence and baseline from this
        // window; the MO2 root is additionally pinned to the Settings value shown here and the baseline to the explicitly selected field (also for nested
        // Python commands). The game Data folder and vision model folder reach the script
        // only through that same settings file, so an inherited variable can never send a configured target elsewhere.
        void RunTrialObservedLaunch()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                if (Places.Root == null) { Log("toolkit: " + Lang.T("notfound")); ShowLog(); return; }
                Settings s = Settings.Load();
                string target = s.Mo2Root;   // the MO2 instance in Settings, captured at click
                string receipt = trialFeedbackReceipt.Trim(), baseline = trialFeedbackBaseline.Trim(), admission = trialLaunchAdmission.Trim();
                string profile = trialLaunchProfile;   // exact text: never trimmed or defaulted
                string runId = Guid.NewGuid().ToString("N");
                string outDir = Path.Combine(Places.Evidence, "trial-launch-" + runId);
                string script = Path.Combine(Places.Root, "scripts", "runtime", "Invoke-QaLaunch.ps1");
                List<string> refused = new List<string>();
                if (!TrialFeedbackPathSpelling(target)) { refused.Add(NewListText("設定中的 MO2 目標", "MO2 target in Settings")); }
                if (!TrialFeedbackPathSpelling(receipt)) { refused.Add(NewListText("收據", "receipt")); }
                if (!TrialFeedbackPathSpelling(baseline)) { refused.Add(NewListText("正式存檔基準", "formal-save baseline")); }
                if (admission.Length != 0 && !TrialFeedbackPathSpelling(admission)) { refused.Add(NewListText("准入 manifest", "admission manifest")); }
                if (!TrialLaunchProfileSpelling(profile)) { refused.Add(NewListText("試驗設定檔名稱", "trial profile name")); }
                if (!TrialFeedbackPathSpelling(script)) { refused.Add(NewListText("工具啟動腳本路徑", "toolkit launch script path")); }
                if (TrialFeedbackOutputParent(outDir) == null) { refused.Add(NewListText("證據根目錄下的新輸出資料夾", "new output folder below the evidence root")); }
                if (refused.Count != 0)
                {
                    Log(NewListText("欄位不符合表面的拼寫格式（僅字面檢查；完整的別名、裝置、連結、大小與保護檢查仍由啟動腳本執行）。已停止，未啟動遊戲：",
                        "Fields do not match the surface spelling (a lexical UI check only; the launch script still runs every alias, device, reparse, size and protection guard). Stopped; the game was not started: ") + string.Join(", ", refused.ToArray()));
                    ShowLog();
                    return;
                }
                // The configured QA and formal profiles are never accepted as the trial profile here (a string comparison only; nothing is scanned).
                foreach (string configured in Rules.Profiles())
                {
                    if (!string.IsNullOrEmpty(configured) && string.Equals(configured, profile, StringComparison.OrdinalIgnoreCase))
                    {
                        Log(NewListText("這個名稱是已設定的 QA 或正式設定檔；試驗綁定啟動只接受你明確輸入、與收據相符的試驗設定檔。已停止，未啟動遊戲。",
                            "That name is a configured QA or formal profile; the trial-bound launch accepts only the trial profile you name that matches the receipt. Stopped; the game was not started."));
                        ShowLog();
                        return;
                    }
                }
                // The existing Settings precondition of every observed launch: a System One folder with a model and a vision projector (static; whether the sidecar
                // runs is checked by the script itself, which leaves vision UNAVAILABLE otherwise).
                if (!Settings.SystemOneOk(s.SystemOneDir)) { Log(Lang.T("qa.needs")); ShowLog(); return; }
                string ps = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "WindowsPowerShell", "v1.0", "powershell.exe");
                // Every value goes through Quote() (trailing backslashes doubled) because none of QaObserved.Arguments' parts is quoted that way.
                string args = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File " + Quote(script) + " -ProfileName " + Quote(profile) +
                    " -OutDir " + Quote(outDir) + " -FormalSavesBaseline " + Quote(baseline) + " -TrialReceipt " + Quote(receipt) +
                    (admission.Length != 0 ? " -TrialAdmission " + Quote(admission) : "");
                Dictionary<string, string> pinned = new Dictionary<string, string> {
                    { "MODOPS_MO2_ROOT", target }, { "MODOPS_FORMAL_SAVES_BASELINE", baseline }
                };
                Log(NewListText("▶ 單次試驗綁定的觀察啟動：將啟動遊戲並截圖；不是完整 QA，也不是驗收。要求的輸出資料夾（不宣稱其存在）：",
                    "▶ One trial-bound observed launch: the game will start and be screenshotted; not full QA and not acceptance. Requested output folder (not claimed to exist): ") + outDir);
                repeatTimer.Stop();
                bool started = RunProcess(ps, args, "Invoke-QaLaunch.ps1 -TrialReceipt (one observed launch) " + profile, delegate(int code)
                {
                    if (IsDisposed) { return; }
                    // Neutral diagnostics only: the exit code is the script's own, and nothing is read, attached or adopted from the output.
                    string adopted = NewListText("；啟動輸出資料夾欄位未更動，要求的路徑只記錄為未驗證提示。", "; the Launch output folder field is unchanged; the requested path is logged only as an unverified hint.");
                    Log(NewListText("觀察啟動程序結束碼 ", "Observed-launch process returned exit ") + code +
                        NewListText("（啟動腳本自己的結束碼：未簽名、未獨立驗證，不是執行期驗證、完整 QA 或驗收；啟動器未讀取、雜湊或附件任何輸出；結束碼 0 也不是合格）。要求的輸出資料夾（不宣稱其存在或含有綁定）：",
                            " (the launch script's own exit code: unsigned, not independently verified, and not runtime verification, full QA or acceptance; the launcher read, hashed and attached no output, and exit 0 is not qualification). Requested output folder (not claimed to exist or to hold a binding): ") +
                        outDir + adopted +
                        NewListText(" 可用上方「讀取試驗回饋」（自行提供 result.json 的 SHA256，或明確勾選本機觀察模式；另需既有的輸出子資料夾與正式存檔基準）或「檢查已儲存的回饋」自行讀取；這裡不會自動執行。",
                            " The Read trial feedback button above (your own result.json SHA256 or the explicitly ticked locally observed mode, plus an existing output subfolder and the formal-save baseline) or the saved-run inspection can read it; nothing runs automatically here."));
                    ShowLog();
                }, false, pinned);
                if (!started)
                {
                    Log(NewListText("前置條件已停止，未啟動遊戲；要求的輸出資料夾不宣稱存在：", "A precondition stopped the launch before it started; the requested output folder is not claimed to exist: ") + outDir);
                    ShowLog();
                }
            }
            catch (Exception ex) { Log(ex.Message); ShowLog(); }
        }

        // Exactly 32 lowercase ASCII hex digits: the retained observation's session id, typed or copied explicitly by the user. It is
        // never auto-filled, picked or re-cased here; the backend re-validates the spelling and the recorded names themselves.
        static bool TrialObserveSessionSpelling(string value)
        {
            if (value == null || value.Length != 32) { return false; }
            foreach (char c in value) { if (c < '0' || c > 'f' || (c > '9' && c < 'a')) { return false; } }
            return true;
        }

        // One explicit connected observe: a single observe-trial-feedback invocation that starts the actual game through MO2, consumes the
        // unpinned v2 feedback evidence of that same invocation and retains the checked, unsigned association after the backend guards.
        // It reuses the resume card's run-state string, the reader card's baseline and the observed launch's profile and admission fields;
        // no run state is loaded, parsed, hashed or existence-checked here, no folder is created and no protected file is read. The
        // session id is a fresh GUID per click, logged before the process starts. Nothing is adopted, no state is taken from the run,
        // no second command runs and no stdout or exit code is read as qualification. One action is one backend process; nothing autoruns.
        void RunSavedTrialObserve()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                Settings s = Settings.Load();
                string target = s.Mo2Root;   // the MO2 instance in Settings, captured at click
                string runState = newListStateFile.Trim(), baseline = trialFeedbackBaseline.Trim(), admission = trialLaunchAdmission.Trim();
                string profile = trialLaunchProfile;   // exact text: never trimmed or defaulted
                // The dedicated consent for locally observed, unpinned input: never ticked by another action, never saved, never inferred.
                if (!trialObserveConsent)
                {
                    Log(NewListText("這個連貫觀察只使用本機觀察、未固定的輸入，需要你在上方明確勾選該同意；不會由任何動作代為勾選。已停止，未啟動遊戲。",
                        "This connected observe uses locally observed, unpinned input and needs that consent ticked explicitly above; no action ticks it for you. Stopped; the game was not started."));
                    ShowLog();
                    return;
                }
                List<string> refused = new List<string>();
                if (!TrialFeedbackPathSpelling(target)) { refused.Add(NewListText("設定中的 MO2 目標", "MO2 target in Settings")); }
                if (!TrialFeedbackPathSpelling(runState)) { refused.Add(NewListText("流程狀態檔", "run state file")); }
                if (!TrialFeedbackPathSpelling(baseline)) { refused.Add(NewListText("正式存檔基準", "formal-save baseline")); }
                if (admission.Length != 0 && !TrialFeedbackPathSpelling(admission)) { refused.Add(NewListText("准入 manifest", "admission manifest")); }
                if (!TrialLaunchProfileSpelling(profile)) { refused.Add(NewListText("試驗設定檔名稱", "trial profile name")); }
                if (refused.Count != 0)
                {
                    Log(NewListText("欄位不符合表面的拼寫格式（僅字面檢查；完整的別名、裝置、連結、大小與保護檢查仍由工具執行）。已停止，未啟動遊戲：",
                        "Fields do not match the surface spelling (a lexical UI check only; the toolkit still runs every alias, device, reparse, size and protection guard). Stopped; the game was not started: ") + string.Join(", ", refused.ToArray()));
                    ShowLog();
                    return;
                }
                // The configured QA and formal profiles are never accepted as the trial profile here (a string comparison only; nothing is scanned).
                foreach (string configured in Rules.Profiles())
                {
                    if (!string.IsNullOrEmpty(configured) && string.Equals(configured, profile, StringComparison.OrdinalIgnoreCase))
                    {
                        Log(NewListText("這個名稱是已設定的 QA 或正式設定檔；連貫觀察只接受你明確輸入、與該已儲存流程相符的試驗設定檔。已停止，未啟動遊戲。",
                            "That name is a configured QA or formal profile; the connected observe accepts only the trial profile you name that matches that saved run. Stopped; the game was not started."));
                        ShowLog();
                        return;
                    }
                }
                // The same Settings precondition the observed launch requires: this action starts the game and its native capture, and the
                // System One folder is part of that bounded native session. A missing folder stops here rather than starting a partial run.
                if (!Settings.SystemOneOk(s.SystemOneDir)) { Log(Lang.T("qa.needs")); ShowLog(); return; }
                string launcherRoot;
                if (!TrialFeedbackLauncherRoot(out launcherRoot)) { return; }
                string sessionId = Guid.NewGuid().ToString("N");   // a fresh id per explicit execute click
                string command = "--mo2 " + Quote(target) + " observe-trial-feedback --target-mo2 " + Quote(target) +
                    " --run-state " + Quote(runState) + " --formal-baseline " + Quote(baseline) +
                    " --profile " + Quote(profile) + " --session-id " + Quote(sessionId) + " --execute --locally-observed-inputs";
                if (admission.Length != 0) { command += " --admission " + Quote(admission); }
                if (launcherRoot != null) { command += " --launcher-evidence-root " + Quote(launcherRoot); }
                // RunModops has no pinned overload, so this uses RunProcess with the same fixed python/modops argument pattern, and pins the
                // MO2 root and the explicit baseline in the child environment exactly as the standalone trial-bound launch does.
                Dictionary<string, string> pinned = new Dictionary<string, string> {
                    { "MODOPS_MO2_ROOT", target }, { "MODOPS_FORMAL_SAVES_BASELINE", baseline }
                };
                Log(NewListText("▶ 連貫的觀察與保留：將真的透過 MO2 啟動一次遊戲，再由同一次呼叫消費未固定的 v2 回饋並保留已核對、未簽名的關聯；不是完整 QA、情境、效能、驗收、升級或補救。本次要求的 session id（不宣稱任何輸出已產生）：",
                    "▶ Connected observe and retain: the game really starts once through MO2, then the same invocation consumes the unpinned v2 feedback and retains a checked, unsigned association; not full QA, scenarios, performance, acceptance, promotion or remediation. The session id requested by this call (no output is claimed to have been produced): ") + sessionId);
                repeatTimer.Stop();
                bool started = RunProcess(python, "-B tools\\modops.py " + command, "python tools\\modops.py observe-trial-feedback --session-id " + sessionId + " --execute", delegate(int code)
                {
                    if (IsDisposed) { return; }
                    // Neutral diagnostics only: no field is rewritten, no id or path is filled in, no state is adopted, no second command runs
                    // and no stdout or exit code is read as qualification. The id is logged so the user can copy it into the inspect field.
                    Log(NewListText("連貫觀察程序結束碼 ", "Connected observe process returned exit ") + code +
                        NewListText("；本次的 session id：", "; this call's session id: ") + sessionId +
                        NewListText("（中性診斷：終端與結束碼由工具判定；結束碼 3、1、4 的對應見文件，缺少終端＝中斷或不明，負數或意外的結束碼不被當成「沒有程式碼」；執行期 PASS 永遠不會由這個動作回傳；上方欄位未更動，未填入任何 id 或路徑，未採用任何狀態，未解讀標準輸出，也沒有第二個動作；可把這個 id 複製到上方「檢查保留的試驗觀察」欄位，那是另一個明確的唯讀動作）。",
                            " (neutral diagnostics: the terminal and exit code are the toolkit's; see the documentation for the 3, 1 and 4 mapping, a missing terminal means interrupted or ambiguous, and a negative or unexpected exit is not treated as \"no code\"; this action never returns runtime PASS; no field above was changed, no id or path was filled in, no state was adopted, stdout was not interpreted and no second action ran; you may copy this id into the \"Inspect retained trial observation\" field above, which is a separate explicit read-only action)."));
                    ShowLog();
                }, false, pinned);
                if (!started)
                {
                    Log(NewListText("前置條件或忙碌閘門已停止，未啟動遊戲；本次要求的 session id 未開始任何程序：", "A precondition or the busy gate stopped the action before the game started; this requested session id started no process: ") + sessionId);
                    ShowLog();
                }
            }
            catch (Exception ex) { Log(ex.Message); ShowLog(); }
        }

        // One explicit, read-only inspection of a retained observation: the same required fields as the execute action, the session id you
        // type yourself, and --inspect-session instead of both execution switches. It starts no native activity and launches no game, so it
        // needs neither the observed-input consent nor a vision model folder; it needs no rules or digest and passes no global --report.
        // Nothing is opened, hashed, parsed, listed, created or written by this page, and the only view is the process diagnostics log.
        void RunRetainedTrialObservation()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                Settings s = Settings.Load();
                string target = s.Mo2Root;   // the MO2 instance in Settings, captured at click
                string runState = newListStateFile.Trim(), baseline = trialFeedbackBaseline.Trim(), admission = trialLaunchAdmission.Trim();
                string profile = trialLaunchProfile;   // exact text: never trimmed or defaulted
                string sessionId = trialObserveSession.Trim();   // the id you typed or copied; never auto-filled, never re-cased
                List<string> refused = new List<string>();
                if (!TrialFeedbackPathSpelling(target)) { refused.Add(NewListText("設定中的 MO2 目標", "MO2 target in Settings")); }
                if (!TrialFeedbackPathSpelling(runState)) { refused.Add(NewListText("流程狀態檔", "run state file")); }
                if (!TrialFeedbackPathSpelling(baseline)) { refused.Add(NewListText("正式存檔基準", "formal-save baseline")); }
                if (admission.Length != 0 && !TrialFeedbackPathSpelling(admission)) { refused.Add(NewListText("准入 manifest", "admission manifest")); }
                if (!TrialLaunchProfileSpelling(profile)) { refused.Add(NewListText("試驗設定檔名稱", "trial profile name")); }
                if (!TrialObserveSessionSpelling(sessionId)) { refused.Add(NewListText("session id（正好 32 位小寫十六進位）", "session id (exactly 32 lowercase hex)")); }
                if (refused.Count != 0)
                {
                    Log(NewListText("欄位不符合表面的拼寫格式（僅字面檢查；完整的別名、裝置、連結、大小與保護檢查仍由工具執行）。已停止，未啟動檢查程序：",
                        "Fields do not match the surface spelling (a lexical UI check only; the toolkit still runs every alias, device, reparse, size and protection guard). Stopped; the inspector was not started: ") + string.Join(", ", refused.ToArray()));
                    ShowLog();
                    return;
                }
                string launcherRoot;
                if (!TrialFeedbackLauncherRoot(out launcherRoot)) { return; }
                string command = "--mo2 " + Quote(target) + " observe-trial-feedback --target-mo2 " + Quote(target) +
                    " --run-state " + Quote(runState) + " --formal-baseline " + Quote(baseline) +
                    " --profile " + Quote(profile) + " --session-id " + Quote(sessionId) + " --inspect-session";
                if (admission.Length != 0) { command += " --admission " + Quote(admission); }
                if (launcherRoot != null) { command += " --launcher-evidence-root " + Quote(launcherRoot); }
                Dictionary<string, string> pinned = new Dictionary<string, string> {
                    { "MODOPS_MO2_ROOT", target }, { "MODOPS_FORMAL_SAVES_BASELINE", baseline }
                };
                Log(NewListText("▶ 檢查保留的試驗觀察（唯讀）：不啟動遊戲、不啟動任何原生程序、不寫入任何檔案；需要的是同一個已儲存流程的綁定與你輸入的 session id。要求的 session id：",
                    "▶ Inspecting a retained observation (read-only): no game and no native process starts and no file is written; it needs the same saved run's bindings and the session id you typed. Requested session id: ") + sessionId);
                repeatTimer.Stop();
                bool started = RunProcess(python, "-B tools\\modops.py " + command, "python tools\\modops.py observe-trial-feedback --session-id " + sessionId + " --inspect-session", delegate(int code)
                {
                    if (IsDisposed) { return; }
                    // Neutral diagnostics only: exit 0 says the unsigned record was consistent, nothing else, and no field is filled in.
                    Log(NewListText("觀察檢查程序結束碼 ", "Observation inspector returned exit ") + code +
                        NewListText("；本次檢查的 session id：", "; the session id checked: ") + sessionId +
                        NewListText("（結束碼 0 只代表那份未簽名記錄的一致性已核對：不是回饋通過、不是執行期驗證或驗收，也未建立任何檔案或啟動任何程式；缺少終端＝中斷或不明；上方欄位未更動，未填入任何 id 或路徑，未採用任何狀態，也未執行另一個動作）。",
                            " (exit 0 only means that the unsigned record's consistency was checked: it is not a feedback PASS, not runtime verification or acceptance, and no file was created and no program started; a missing terminal means interrupted or ambiguous; no field above was changed, no id or path was filled in, no state was adopted and no second action ran)."));
                    ShowLog();
                }, false, pinned);
                if (!started)
                {
                    Log(NewListText("前置條件或忙碌閘門已停止，未啟動檢查程序。", "A precondition or the busy gate stopped the inspector before it started."));
                    ShowLog();
                }
            }
            catch (Exception ex) { Log(ex.Message); ShowLog(); }
        }

        bool NewListReady()
        {
            if (python == null) { NewListStatus(Lang.T("check.python") + ": " + Lang.T("notfound")); ShowLog(); return false; }
            if (Settings.Load().Invalid) { NewListStatus(Lang.T("settings.invalid") + Places.SettingsFile); ShowLog(); return false; }
            return true;
        }

        // Both source options need preparation (chosen directly or implied by a native baseline). Checked before any run folder is created.
        void CheckGameDataChoice()
        {
            if (newListGameDataProvider && !newListPrepareInputs && newListNativeBaseline.Trim().Length == 0)
                throw new InvalidOperationException(NewListText("遊戲 Data 散裝提供者只適用於已選擇的隔離輸入準備；請先勾選輸入準備（此處不會代為開啟）。",
                    "The game-Data loose provider applies only to isolated input preparation; select input preparation first (it is never switched on for you)."));
            if (newListMaterializerPackedInputs && !newListPrepareInputs && newListNativeBaseline.Trim().Length == 0)
                throw new InvalidOperationException(NewListText("封存輸入只適用於已選擇的隔離輸入準備；請先勾選輸入準備或填寫原生階段基準（此處不會代為開啟）。",
                    "Materializer packed inputs apply only to isolated input preparation; select input preparation or supply a native-stage baseline first (it is never switched on for you)."));
        }

        void StartNewModlist()
        {
            // The observe-once consent belongs to THIS click alone: it is read here, cleared at once and never kept for a later start.
            bool observe = ObserveOnceTicked();
            string observeBaseline = ObserveBaselineText();
            ClearObserveOnce();
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                Settings s = Settings.Load();
                CheckGameDataChoice();
                // Every click-time refusal and the frozen clock come first, before any run folder exists; nothing of the observation is read or created here.
                ObserveToken token = observe ? CaptureObserveToken(s, observeBaseline) : null;
                NewModlistRun run = NewModlistRun.Create(s.Mo2Root, s.GameData, newListCandidates.Trim(), newListRequest.Trim(), newListTrial.Trim(), newListLocal.Trim(), newListPrepareInputs, newListPatchRules.Trim());
                run.ConfigureLocalization(newListLocalizationRules.Trim(), newListLocalizationBinary, newListLocalizationInline, newListLocalizationEncoding, newListFontSelection.Trim(),
                    NewModlistRun.ParseInlinePluginLines(newListInlinePlugins), newListLocalizationPackedPrecedence, newListLocalizationPackedInterface);
                run.ConfigureNativeGeneration(newListNativeBaseline.Trim(), newListNativeWorkspace.Trim());
                run.ConfigureGameDataProvider(newListGameDataProvider);
                run.ConfigureMaterializerPackedInputs(newListMaterializerPackedInputs);
                if (token != null) { token.Attach(run); }
                BeginNewModlist(run, s, token);
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void StartArtifactTrial()
        {
            if (RejectObserveOnce()) { return; }
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                Settings s = Settings.Load();
                CheckGameDataChoice();
                NewModlistRun run = NewModlistRun.CreateArtifactTrial(s.Mo2Root, s.GameData, newListCandidates.Trim(), newListRequest.Trim(),
                    admissionReceipt.Trim(), admissionRoot.Trim(), admissionReview.Trim(), sourceAdmission.Trim(), newListTrial.Trim(), newListLocal.Trim(),
                    newListPrepareInputs, newListPatchRules.Trim());
                run.ConfigureLocalization(newListLocalizationRules.Trim(), newListLocalizationBinary, newListLocalizationInline, newListLocalizationEncoding, newListFontSelection.Trim(),
                    NewModlistRun.ParseInlinePluginLines(newListInlinePlugins), newListLocalizationPackedPrecedence, newListLocalizationPackedInterface);
                run.ConfigureNativeGeneration(newListNativeBaseline.Trim(), newListNativeWorkspace.Trim());
                run.ConfigureGameDataProvider(newListGameDataProvider);
                run.ConfigureMaterializerPackedInputs(newListMaterializerPackedInputs);
                BeginNewModlist(run, s);
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void StartLifecycleTrial()
        {
            if (RejectObserveOnce()) { return; }
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                Settings s = Settings.Load();
                CheckGameDataChoice();
                NewModlistRun run = NewModlistRun.CreateLifecycle(s.Mo2Root, s.GameData,
                    lifecycleBefore.Trim(), lifecycleAfter.Trim(), lifecycleRequest.Trim(), newListRequest.Trim(),
                    newListTrial.Trim(), newListLocal.Trim(), newListPrepareInputs, newListPatchRules.Trim());
                run.ConfigureLocalization(newListLocalizationRules.Trim(), newListLocalizationBinary, newListLocalizationInline, newListLocalizationEncoding, newListFontSelection.Trim(),
                    NewModlistRun.ParseInlinePluginLines(newListInlinePlugins), newListLocalizationPackedPrecedence, newListLocalizationPackedInterface);
                run.ConfigureNativeGeneration(newListNativeBaseline.Trim(), newListNativeWorkspace.Trim());
                run.ConfigureGameDataProvider(newListGameDataProvider);
                run.ConfigureMaterializerPackedInputs(newListMaterializerPackedInputs);
                BeginNewModlist(run, s);
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void ResumeNewModlist()
        {
            if (RejectObserveOnce()) { return; }
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                Settings s = Settings.Load();
                NewModlistRun run = NewModlistRun.Load(newListStateFile.Trim(), s.Mo2Root, s.GameData);
                BeginNewModlist(run, s);
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void ResumeNativeStage(bool invoke)
        {
            if (RejectObserveOnce()) { return; }
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) return;
            try
            {
                Settings s = Settings.Load();
                NewModlistRun run = NewModlistRun.Load(newListStateFile.Trim(), s.Mo2Root, s.GameData);
                if (invoke) run.RequestNativeInvocation();
                else run.AttachNativeExecutionReview(newListNativeReview.Trim());
                BeginNewModlist(run, s);
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void SelectNativePackageForTrial()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) return;
            try
            {
                Settings s = Settings.Load();
                NewModlistRun run = NewModlistRun.Load(newListStateFile.Trim(), s.Mo2Root, s.GameData);
                if (run.NativePackagePath.Length == 0) throw new InvalidOperationException("This run has no retained native package.");
                admissionRoot = Path.GetDirectoryName(run.NativePackagePath); admissionReceipt = run.ReceiptPath;
                newListCandidates = run.PlannerCandidates; newListRequest = run.PlannerRequest;
                sourceAdmission = run.OwnAdmissionManifest;  // empty when this run's trial was not installed from an admission
                admissionReview = ""; newListNativeBaseline = ""; newListNativeReview = "";
                NewListStatus(NewListText("已選用未驗收套件；請提供獨立格式／權利／候選審查並使用新的試驗標籤。沒有安裝、啟用或繼承原生執行授權。",
                    "Unaccepted package selected. Supply a distinct format/rights/catalogue review and a fresh trial label. Nothing installed/activated; native invocation authority is not inherited."));
                ShowPage("newlist");
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        // Fills the admission inputs from one run that installed a trial: its receipt, its exact catalogue and request, its own accepted admission
        // manifest as the source admission (empty when it was not installed from an admission) and, only when exactly one generated artifact folder was
        // retained, that folder. Several retained folders are ambiguous: none is chosen. The review is never filled in; nothing starts.
        void SelectRunForSuccessor()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) return;
            try
            {
                Settings s = Settings.Load();
                NewModlistRun run = NewModlistRun.Load(newListStateFile.Trim(), s.Mo2Root, s.GameData);
                if (run.ReceiptPath.Length == 0) throw new InvalidOperationException("This run has installed no trial yet.");
                List<string> roots = run.RetainedArtifactRoots();
                admissionReceipt = run.ReceiptPath; newListCandidates = run.PlannerCandidates; newListRequest = run.PlannerRequest;
                sourceAdmission = run.OwnAdmissionManifest; admissionReview = "";
                admissionRoot = roots.Count == 1 ? roots[0] : "";
                NewListStatus(roots.Count == 1
                    ? NewListText("已選用此流程的試驗、目錄、請求與來源准入；請提供獨立審核並使用新的試驗標籤。沒有任何項目被安裝或核准。", "Selected this run's trial, catalogue, request and source admission; supply a distinct review and a fresh trial label. Nothing was installed or approved.")
                    : NewListText("此流程保留的產物資料夾不是恰有一個；未選用任何資料夾，請自行指定。", "This run does not retain exactly one generated artifact folder; none was chosen, name it yourself."));
                ShowPage("newlist");
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void BeginNewModlist(NewModlistRun run, Settings settings)
        {
            BeginNewModlist(run, settings, null);
        }

        // `token` is non-null only for a run just created by the StartNewModlist click that carried the observe-once consent. A loaded, resumed, artifact or
        // lifecycle run always arrives without one, and any live token of an earlier invocation is revoked here (a replacement never inherits it).
        void BeginNewModlist(NewModlistRun run, Settings settings, ObserveToken token)
        {
            repeatTimer.Stop();
            RevokeObserve("");
            newListStateFile = run.StatePath;
            SetFlag("newlist.last_state", newListStateFile);
            newListMo2 = Path.GetFullPath(settings.Mo2Root);
            newListGame = Path.GetFullPath(settings.GameData);
            newList = run;
            if (token != null) { lock (gate) { observeToken = token; ownedOwner = token; ownedTicket = null; } }
            Log(NewListText("流程與逐次報告：", "Run state and per-attempt reports: ") + run.StatePath);
            RunNewModlistStep(run);
        }

        // ------------------------------------------------------------------ initial observe-once hand-over
        // One explicit tick at the "Plan and create new trial" click may let THAT invocation, and only that one, launch Skyrim through MO2 once after its own
        // installation finished (the existing observe-trial-feedback command, unpinned and locally observed). The authorization lives in memory only: the
        // token below is made at the click, never serialized, never restored from a run folder and never given to a loaded, resumed, artifact or lifecycle
        // run. The run folder's existing 32-hex name is only the observation session id (an identity, never a permission); no run schema, consent, result
        // or association field is written, run.json is never written again after the final CompleteStep, and no evidence of the observation is read here.
        // The two controls are created by the page layout and stay null until then; every access below is null-safe and default off.
        CheckBox newListInitialObserveOnce;
        TextBox newListInitialObserveBaseline;
        ObserveToken observeToken;

        enum ObserveState { Installing, Reserved, Finished, Revoked }

        sealed class ObserveToken
        {
            // Immutable, nonsecret, captured at the click: the settings the hand-over may use and the clocks it expires by.
            public readonly string Mo2Root, GameData, SystemOneDir, SystemOneUrl, ToolkitRoot, PythonExe, EvidenceRoot, LauncherRoot, Baseline, Trial, UtcText;
            public readonly DateTime Utc;
            public readonly UInt64 UptimeMs;
            public NewModlistRun Run;
            public string SessionId = "";
            public ObserveState State = ObserveState.Installing;   // changed only under gate

            public ObserveToken(string mo2Root, string gameData, string systemOneDir, string systemOneUrl, string toolkitRoot, string pythonExe, string evidenceRoot,
                                string launcherRoot, string baseline, string trial, DateTime utc, UInt64 uptimeMs)
            {
                Mo2Root = mo2Root; GameData = gameData; SystemOneDir = systemOneDir; SystemOneUrl = systemOneUrl; ToolkitRoot = toolkitRoot; PythonExe = pythonExe; EvidenceRoot = evidenceRoot;
                LauncherRoot = launcherRoot; Baseline = baseline; Trial = trial; Utc = utc; UptimeMs = uptimeMs; UtcText = OwnerClock.UtcText(utc);
            }

            // The run reference and the session id (the run folder's own name) are attached after a successful Create.
            public void Attach(NewModlistRun run)
            {
                string id = run.RunId;
                if (!TrialObserveSessionSpelling(id)) { throw new InvalidOperationException(NewListText("執行資料夾名稱不是 32 位小寫十六進位，無法作為觀察 session id。", "The run folder name is not 32 lowercase hex digits and cannot be the observation session id.")); }
                if (!string.Equals(run.TrialLabel, Trial, StringComparison.Ordinal)) { throw new InvalidOperationException(NewListText("流程凍結的試驗標籤與點擊時不同。", "The run's frozen trial label differs from the one captured at the click.")); }
                Run = run; SessionId = id;
            }
        }

        bool ObserveOnceTicked() { CheckBox box = newListInitialObserveOnce; return box != null && !box.IsDisposed && box.Checked; }

        string ObserveBaselineText() { TextBox box = newListInitialObserveBaseline; return box == null || box.IsDisposed ? "" : box.Text.Trim(); }

        void ClearObserveOnce() { CheckBox box = newListInitialObserveOnce; if (box != null && !box.IsDisposed) { box.Checked = false; } }

        // The consent belongs to one fresh-list start only. Another entry point (artifact admission, lifecycle trial or a resume) refuses a ticked box instead
        // of silently ignoring it, clears it, and never obtains a live token.
        bool RejectObserveOnce()
        {
            if (!ObserveOnceTicked()) { return false; }
            ClearObserveOnce();
            NewListStatus(NewListText("單次觀察同意只屬於「規劃並建立新試驗」的那一次點擊；這個入口（產物准入、生命週期或續跑）不會取得即時授權。已清除勾選，未啟動任何流程。",
                "The observe-once consent belongs only to the \"Plan and create new trial\" click; this entry point (artifact admission, lifecycle trial or a resume) never obtains a live authorization. The box was cleared and nothing was started."));
            ShowLog();
            return true;
        }

        // The click-time refusals (none reads, hashes or creates anything of the observation) and the frozen clocks. Throws before any run folder exists.
        ObserveToken CaptureObserveToken(Settings s, string baseline)
        {
            if (newListNativeBaseline.Trim().Length != 0)
                throw new InvalidOperationException(NewListText(
                    "已填寫原生階段基準：原生流程會停在 native-await-review，需要之後另一次明確呼叫，無法承接這次即時授權。請清除原生基準，或不要勾選單次觀察。未建立任何流程。",
                    "A native-stage baseline is set: native stages stop at native-await-review, which needs a later invocation that cannot inherit this live authorization. Clear the native baseline or untick the observe-once box. No run was created."));
            string trial = newListTrial.Trim();
            if (!TrialFeedbackPathSpelling(baseline))
                throw new InvalidOperationException(NewListText("單次觀察的正式存檔基準必須明確填寫為一般的磁碟機路徑（與原生基準欄位無關）。未建立任何流程。",
                    "The observe-once formal-save baseline must be named explicitly as an ordinary drive path (independent of the native baseline field). No run was created."));
            if (!TrialFeedbackPathSpelling(s.Mo2Root) || !TrialFeedbackPathSpelling(s.GameData))
                throw new InvalidOperationException(NewListText("「設定」頁的 MO2 目標與遊戲 Data 資料夾必須是一般的磁碟機路徑。未建立任何流程。",
                    "The MO2 target and the game Data folder in Settings must be ordinary drive paths. No run was created."));
            if (Places.Root == null) { throw new InvalidOperationException("toolkit: " + Lang.T("notfound")); }
            if (python == null) { throw new InvalidOperationException(Lang.T("check.python") + ": " + Lang.T("notfound")); }
            if (!Settings.SystemOneOk(s.SystemOneDir)) { throw new InvalidOperationException(Lang.T("qa.needs")); }
            // The profile the installer will create is "<label> -nm-<12 hex>"; its spelling is checked here with a placeholder id and again with the real one.
            if (!TrialLaunchProfileSpelling(trial + " -nm-000000000000"))
                throw new InvalidOperationException(NewListText("試驗標籤無法組成觀察啟動可用的一般設定檔名稱（<標籤> -nm-<安裝 id>）。未建立任何流程。",
                    "The trial label does not give a plain profile name for the observed launch (<label> -nm-<install id>). No run was created."));
            foreach (string configured in Rules.Profiles())
            {
                if (!string.IsNullOrEmpty(configured) && string.Equals(configured, trial, StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException(NewListText("這個試驗標籤是已設定的 QA 或正式設定檔名稱。未建立任何流程。", "This trial label is a configured QA or formal profile name. No run was created."));
            }
            string launcherRoot;
            if (!TrialFeedbackLauncherRoot(out launcherRoot))
                throw new InvalidOperationException(NewListText("打包版證據資料夾檢查未通過（見記錄）。未建立任何流程。", "The packaged evidence-folder check did not pass (see the log). No run was created."));
            // The clocks come last: the five minutes run from here, through the installation and every prelaunch step, and are never renewed.
            DateTime utc = OwnerClock.UtcNowMs();
            UInt64 uptime = OwnerClock.UptimeMs();
            return new ObserveToken(s.Mo2Root, s.GameData, s.SystemOneDir, s.SystemOneUrl, Places.Root, python, Places.Evidence, launcherRoot, baseline, trial, utc, uptime);
        }

        // Every pause, stop, cancel, replacement, resume and restart ends the live authorization; nothing is kept for a later click, and an absent artifact or a
        // stored run id never grants a launch. An empty reason revokes silently.
        void RevokeObserve(string why)
        {
            ObserveToken revoked;
            bool wasReserved;
            lock (gate)
            {
                revoked = observeToken;
                observeToken = null;
                ownedOwner = null; ownedTicket = null;
                wasReserved = revoked != null && revoked.State == ObserveState.Reserved;
                if (revoked != null && revoked.State != ObserveState.Finished) { revoked.State = ObserveState.Revoked; }
            }
            if (revoked == null || string.IsNullOrEmpty(why)) { return; }
            Log(wasReserved
                ? NewListText("單次觀察的即時授權已撤銷（", "The live observe-once authorization was revoked (") + why + NewListText("）；其程序正在被終止或已結束，交接不會恢復。", "); its process is being terminated or has ended, and the hand-over is never restored.")
                : NewListText("觀察未開始：", "observation not started: ") + why);
        }

        // A non-complete stop, a refusal or a failed start: the live token ends, the reservation is released and the reason is shown; nothing is retried.
        void StopObserveRun(NewModlistRun run, ObserveToken token, string reason)
        {
            RevokeObserve("");
            if (object.ReferenceEquals(newList, run)) { newList = null; }
            NewListStatus(NewListText("觀察未開始：", "observation not started: ") + reason);
            ShowLog();
        }

        // One step of the opt-in invocation, through the scoped call so its completion carries what the worker saw (start, cancel, exit, observed cleanup).
        void StartOwnedStep(NewModlistRun run, ObserveToken token, NewModlistStep step)
        {
            bool started = RunOwnedModops(token, "--mo2 " + Quote(newListMo2) + " --report " + Quote(step.ReportPath) + " " + step.Command + " " + step.Arguments,
                delegate(OwnedRunResult result) { OwnedStepExited(run, token, step, result); });
            if (!started)
            {
                RevokeObserve("");
                newList = null;
                NewListStatus(NewListText("未能啟動；狀態與先前證據已保留。觀察未開始。", "Could not start; state and prior evidence are retained. observation not started."));
            }
        }

        void OwnedStepExited(NewModlistRun run, ObserveToken token, NewModlistStep step, OwnedRunResult result)
        {
            if (!ConsumeOwnedTicket(token, result.Ticket)) { return; }   // revoked, stopped or replaced: this completion belongs to no live authorization
            if (IsDisposed || !object.ReferenceEquals(newList, run) || token.State != ObserveState.Installing) { return; }
            if (!result.Started || result.Cancelled || !result.CleanupProven)
            {
                // Unknown or failed cleanup hard-stops the owned continuation: the step is not completed, no later step starts and nothing is handed over.
                StopObserveRun(run, token, NewListText("步驟程序的清理未經證實（未啟動、已取消或工作樹未觀察到清空）；硬停止，不交接：", "the step process's cleanup was not proven (not started, cancelled, or its job tree was not observed empty); hard stop, no hand-over: ") +
                    "started=" + result.Started + ", cancelled=" + result.Cancelled + ", cleanup observed=" + result.CleanupObserved + ", cleanup proven=" + result.CleanupProven +
                    (result.StartFailure.Length != 0 ? "; " + result.StartFailure : ""));
                return;
            }
            try
            {
                bool next = run.CompleteStep(result.ExitCode, step.ReportPath);
                NewListStatus(run.LastMessage);
                if (next && run.Phase != "complete" && (result.ExitCode == 0 || run.AllowScopedContinuation)) { RunNewModlistStep(run); return; }
                // The final CompleteStep Save has finished. Only a run that really reached complete is sealed and handed over; a stop, an unaccepted artifact or a
                // NEEDS_HUMAN localization or BUILT_UNVERIFIED result is not completion, whatever CompleteStep returned.
                if (run.Phase != "complete" || !run.SealCompleted())
                {
                    StopObserveRun(run, token, NewListText("流程沒有到達 complete（或狀態不是完整的完成狀態）。", "run did not reach complete"));
                    return;
                }
                HandOverObservation(run, token);
            }
            catch (Exception ex) { StopObserveRun(run, token, ex.Message); }
        }

        // The last lexical boundary before the one observation child. No IO for observation evidence: no read, hash, mkdir, baseline, receipt, journal or
        // state loading. Returns the refusal, or null.
        string ObserveBoundaryRefusal(NewModlistRun run, ObserveToken token)
        {
            lock (gate)
            {
                if (token.State != ObserveState.Installing || !object.ReferenceEquals(ownedOwner, token) || ownedTicket != null)
                    return NewListText("授權已被撤銷、已被使用，或仍有未完成的呼叫。", "the authorization was revoked, already used, or still has an unfinished call.");
            }
            if (IsDisposed || !object.ReferenceEquals(newList, run) || !object.ReferenceEquals(token.Run, run) || !object.ReferenceEquals(observeToken, token))
                return NewListText("這個流程已不是目前的流程。", "this run is no longer the current run.");
            if (!run.Sealed || run.Phase != "complete")
                return NewListText("流程沒有到達 complete。", "run did not reach complete");
            string clock = OwnerClock.Refusal(token.Utc, token.UptimeMs);
            if (clock != null)
                return NewListText("初始授權已失效（五分鐘包含安裝與預備步驟）：", "the initial authorization expired (five minutes, including installation and preparation): ") + clock + ".";
            Settings s = Settings.Load();
            if (ObserveBinding.SettingsChanged(s, token.Mo2Root, token.GameData, token.SystemOneDir, token.SystemOneUrl))
                return NewListText("設定在這次呼叫期間被更動；不會改用新設定。", "the settings changed during this invocation; they are never followed.");
            if (!Settings.SystemOneOk(token.SystemOneDir)) { return Lang.T("qa.needs"); }
            if (Places.Root != token.ToolkitRoot || python != token.PythonExe || !string.Equals(Places.Evidence, token.EvidenceRoot, StringComparison.Ordinal))
                return NewListText("工具程式、Python 或證據資料夾在這次呼叫期間改變。", "the toolkit, Python or evidence folder changed during this invocation.");
            string launcherRoot;
            if (!TrialFeedbackLauncherRoot(out launcherRoot) || !string.Equals(launcherRoot, token.LauncherRoot, StringComparison.Ordinal))
                return NewListText("證據資料夾的來源與點擊時不同。", "the evidence folder domain differs from the one captured at the click.");
            if (run.NativeGenerationEnabled || run.AdmissionRoot.Length != 0 || run.OwnAdmissionManifest.Length != 0)
                return NewListText("這個流程有原生階段或准入綁定，單次觀察不支援。", "this run carries native stages or an admission binding, which the observe-once hand-over does not support.");
            string installId = run.InstallId;
            if (installId.Length != 12)
                return NewListText("流程沒有保留的安裝收據路徑，無法組成試驗設定檔名稱。", "the run retained no install receipt path, so the trial profile name cannot be formed.");
            // The profile the installer created: the run's own frozen label and the lexical install id of its retained receipt path (nothing is opened).
            string profile = run.TrialLabel + " -nm-" + installId;
            if (!string.Equals(run.TrialLabel, token.Trial, StringComparison.Ordinal))
                return NewListText("流程凍結的試驗標籤與點擊時不同。", "the run's frozen trial label differs from the one captured at the click.");
            if (!TrialLaunchProfileSpelling(profile) || !TrialObserveSessionSpelling(token.SessionId) || !string.Equals(token.SessionId, run.RunId, StringComparison.Ordinal))
                return NewListText("設定檔名稱或 session id 的拼寫不符。", "the profile name or the session id does not have the expected spelling.");
            if (!TrialFeedbackPathSpelling(token.Mo2Root) || !TrialFeedbackPathSpelling(token.GameData) || !TrialFeedbackPathSpelling(token.Baseline) || !TrialFeedbackPathSpelling(run.StatePath))
                return NewListText("路徑拼寫不符。", "a path does not have the expected spelling.");
            string expectedState = TrialFeedbackNormalizedPath(Path.Combine(token.EvidenceRoot, "new-modlists", run.RunId, "run.json"));
            if (expectedState == null || !string.Equals(expectedState, TrialFeedbackNormalizedPath(run.StatePath), StringComparison.OrdinalIgnoreCase))
                return NewListText("流程狀態檔不在證據資料夾的固定位置。", "the run state is not at its fixed place below the evidence folder.");
            foreach (string configured in Rules.Profiles())
            {
                if (!string.IsNullOrEmpty(configured) && string.Equals(configured, profile, StringComparison.OrdinalIgnoreCase))
                    return NewListText("這個名稱是已設定的 QA 或正式設定檔。", "that name is a configured QA or formal profile.");
            }
            return null;
        }

        // After the final CompleteStep and the seal: boundary checks, then ONE reservation that consumes the only hand-over opportunity BEFORE anything is queued
        // (a failed start never restores it), then one fixed backend command in an owned, kill-on-close job. The session is the run folder's own name.
        void HandOverObservation(NewModlistRun run, ObserveToken token)
        {
            string refusal = ObserveBoundaryRefusal(run, token);
            if (refusal != null) { StopObserveRun(run, token, refusal); return; }
            string profile = run.TrialLabel + " -nm-" + run.InstallId, sessionId = token.SessionId;
            string command = "--mo2 " + Quote(token.Mo2Root) + " observe-trial-feedback --target-mo2 " + Quote(token.Mo2Root) +
                " --run-state " + Quote(run.StatePath) + " --formal-baseline " + Quote(token.Baseline) +
                " --profile " + Quote(profile) + " --session-id " + Quote(sessionId) + " --execute --locally-observed-inputs" +
                " --initial-owner-utc " + Quote(token.UtcText) + " --initial-owner-tick-ms " + Quote(token.UptimeMs.ToString(System.Globalization.CultureInfo.InvariantCulture));
            if (token.LauncherRoot != null) { command += " --launcher-evidence-root " + Quote(token.LauncherRoot); }
            // The captured nonsecret settings, pinned: nothing edited since the click can redirect the child (the usual cleanup removes these names first).
            Dictionary<string, string> pinned = ObserveBinding.Pinned(token.Mo2Root, token.GameData, token.SystemOneDir, token.SystemOneUrl, token.Baseline);
            bool reserved;
            lock (gate)
            {
                reserved = token.State == ObserveState.Installing && object.ReferenceEquals(ownedOwner, token) && ownedTicket == null;
                if (reserved) { token.State = ObserveState.Reserved; }
            }
            if (!reserved) { StopObserveRun(run, token, NewListText("授權已被撤銷或已被使用。", "the authorization was revoked or already used.")); return; }
            Log(NewListText("▶ 安裝已完成；單次觀察交接（不是完整 QA、情境、效能或驗收）：將透過 MO2 啟動一次遊戲。要求的試驗設定檔、流程狀態與 session id（不宣稱任何輸出已產生）：",
                "▶ Installation finished; one observe-once hand-over (not full QA, scenarios, performance or acceptance): the game will start once through MO2. Requested trial profile, run state and session id (no output is claimed to have been produced): ") +
                profile + " | " + run.StatePath + " | " + sessionId);
            repeatTimer.Stop();
            bool started = RunOwnedProcess(token, python, "-B tools\\modops.py " + command, "python tools\\modops.py observe-trial-feedback --session-id " + sessionId + " --execute",
                delegate(OwnedRunResult result) { ObserveExited(run, token, profile, result); }, pinned, true);
            if (!started)
                StopObserveRun(run, token, NewListText("忙碌閘門或前置條件拒絕了觀察程序；交接機會已用掉，不會恢復。", "a precondition or the busy gate refused the observation process; the one hand-over opportunity is consumed and is never restored."));
        }

        // Neutral only: no state write, no retry, no field overwrite, no stdout interpretation and no acceptance. The terminal and its exit code are the
        // toolkit's; a missing terminal means interrupted or ambiguous and is read only through the explicit inspection action.
        void ObserveExited(NewModlistRun run, ObserveToken token, string profile, OwnedRunResult result)
        {
            if (!ConsumeOwnedTicket(token, result.Ticket)) { return; }   // revoked, stopped or replaced
            lock (gate)
            {
                token.State = ObserveState.Finished;
                ownedOwner = null; ownedTicket = null;
                if (object.ReferenceEquals(observeToken, token)) { observeToken = null; }
            }
            if (object.ReferenceEquals(newList, run)) { newList = null; }
            if (IsDisposed) { return; }
            Log(NewListText("單次觀察交接程序結束：結束碼 ", "Observe-once hand-over process ended: exit ") + result.ExitCode +
                NewListText("；已啟動=", "; started=") + result.Started + NewListText("，已取消=", ", cancelled=") + result.Cancelled +
                NewListText("，工作樹觀察到清空=", ", job observed empty=") + result.CleanupProven +
                NewListText("。session id：", ". Session id: ") + token.SessionId + NewListText("；試驗設定檔：", "; trial profile: ") + profile +
                NewListText("。中性診斷：終端與結束碼由工具判定（3、1、4 的對應見文件，缺少終端＝中斷或不明）；執行期 PASS 不會由這個動作回傳；未寫入任何流程欄位或 run.json，未解讀標準輸出，不會重試；可用「檢查保留的試驗觀察」自行唯讀檢查這個 session id。",
                    ". Neutral diagnostics: the terminal and exit code are the toolkit's (see the documentation for the 3, 1 and 4 mapping; a missing terminal means interrupted or ambiguous); this action never returns runtime PASS; no run field and no run.json was written, stdout was not interpreted and nothing is retried; inspect this session id yourself with the explicit read-only action."));
            ShowLog();
        }

        void NewListStatus(string message)
        {
            newListLastMessage = message;
            Log(message);
            SetState(message);
            if (newListMessage != null && !newListMessage.IsDisposed) { newListMessage.Text = message; }
        }

        void RunNewModlistStep(NewModlistRun run)
        {
            if (!object.ReferenceEquals(newList, run) || IsDisposed) { return; }
            // The live observe-once token of this very run, if the click carried the consent; a run without one is exactly the unchanged legacy flow.
            ObserveToken activeObserve = observeToken != null && object.ReferenceEquals(observeToken.Run, run) ? observeToken : null;
            try
            {
                Settings s = Settings.Load();
                if (s.Invalid || !string.Equals(Path.GetFullPath(s.Mo2Root), newListMo2, StringComparison.OrdinalIgnoreCase) ||
                    !string.Equals(Path.GetFullPath(s.GameData), newListGame, StringComparison.OrdinalIgnoreCase))
                { throw new InvalidOperationException(NewListText("目標設定已變更；流程停止，未切換目標。", "Target settings changed; stopped without switching targets.")); }
                var step = run.PrepareStep();
                NewListStatus(NewListText("新配單：", "Fresh list: ") + step.Command);
                if (activeObserve != null) { StartOwnedStep(run, activeObserve, step); return; }
                bool started;
                newListStepStarting = true;
                try
                {
                    started = RunModops("--mo2 " + Quote(newListMo2) + " --report " + Quote(step.ReportPath) + " " + step.Command + " " + step.Arguments, delegate(int code)
                    {
                        // Cancel/close or replacement of this run revokes the callback, even if its child exited successfully.
                        if (!object.ReferenceEquals(newList, run) || IsDisposed) { return; }
                        try
                        {
                            bool next = run.CompleteStep(code, step.ReportPath);
                            NewListStatus(run.LastMessage);
                            if (next && (code == 0 || run.AllowScopedContinuation)) { RunNewModlistStep(run); }
                            else { newList = null; ShowLog(); }
                        }
                        catch (Exception ex) { newList = null; NewListStatus(ex.Message); ShowLog(); }
                    });
                }
                finally { newListStepStarting = false; }
                if (!started) { newList = null; NewListStatus(NewListText("未能啟動；狀態與先前證據已保留。", "Could not start; state and prior evidence are retained.")); }
            }
            catch (Exception ex)
            {
                newList = null; newListStepStarting = false;
                if (activeObserve != null) { RevokeObserve(""); }
                NewListStatus(ex.Message + (activeObserve != null ? NewListText(" 觀察未開始。", " observation not started.") : "")); ShowLog();
            }
        }
    }
}
