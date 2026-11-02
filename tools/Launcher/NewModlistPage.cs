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
        bool newListStepStarting;
        string newListMo2, newListGame;
        string newListCandidates = "", newListRequest = "", newListLocal = "", newListTrial = "ModOps New Trial";
        string newListStateFile = "", newListLastMessage = "", newListLocalizationRules = "";
        string localizationQueueRoot = "", localizationTranslated = "", localizationReceipt = "";
        bool newListLocalizationBinary, newListLocalizationInline, newListLocalizationPackedPrecedence, newListLocalizationPackedInterface;
        string newListLocalizationEncoding = "";
        string newListInlinePlugins = "";   // one plugin file name per line; blank = every eligible plugin
        string newListFontSelection = "";
        string lifecycleBefore = "", lifecycleAfter = "", lifecycleRequest = "";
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
                "偵測硬體 → 舊版唯讀規劃 → 結束。此頁不下載、不安裝。要繼續，請使用「全自動」的 S4 選擇與 S5 封存安裝流程。",
                "Detect hardware → legacy read-only planning → stop. This page does not acquire or install. Continue through Full automatic, which owns S4 selection and S5 sealing."), width));
            root.Controls.Add(Theme.Muted(Lang.T("ap.owner.guidance"), width));
            FlowLayoutPanel card = Theme.Card(root, NewListText("新配單輸入", "Fresh-list inputs"), width);
            NewListPath(card, width, NewListText("候選目錄", "Candidate catalogue"), newListCandidates, false,
                delegate(string v) { newListCandidates = v; });
            NewListPath(card, width, NewListText("需求與預算（request JSON）", "Requirements and budgets (request JSON)"), newListRequest, false,
                delegate(string v) { newListRequest = v; });
            NewListPath(card, width, NewListText("本機下載資料夾（選填）", "Local download folder (optional)"), newListLocal, true,
                delegate(string v) { newListLocal = v; });
            card.Controls.Add(Theme.Muted(NewListText("新試驗設定檔標籤", "New trial profile label"), width - Ui.S(28)));
            TextBox trial = new TextBox { Text = newListTrial, Width = width - Ui.S(44) };
            trial.TextChanged += delegate { newListTrial = trial.Text; };
            card.Controls.Add(trial);
            card.Controls.Add(Theme.Muted(NewListText(
                "此舊版規劃器只寫入唯讀規劃證據，絕不取得檔案、建立快取或安裝。成功規劃後會顯示轉往「全自動」安裝流程的說明。",
                "This legacy planner records planning evidence only; it never downloads, creates an acquisition cache or installs. After planning, use the separate owned Full automatic install route."), width - Ui.S(28)));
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
                "只處理收據範圍內、有效且未本地化的外掛，並且只讀取明確列入允許清單的記錄／子記錄（FULL、DESC 等名稱並非通配符，結構脈絡未證明者不處理）。多行文字逐行翻譯並保留原換行；譯文以『同名私有外掛覆蓋檔』輸出，絕不就地修改來源、也不新增補丁外掛，且此工具不會安裝或啟用它。其餘記錄位元組不變；未列入的欄位、本地化外掛、過大外掛、不支援的結構與權利未解決者會列為缺口。遊戲是否能正確顯示未本地化外掛中的 UTF-8 文字、字型、較晚載入而覆蓋已翻譯記錄的外掛與實機行為皆未驗證；單次佇列上限 10000 行，超過即停止。需實機審查，未經測試。",
                "Only receipt-known, valid, non-localized plugins are read, and only the explicit record/subrecord allowlist (FULL, DESC and the like are not wildcards; text whose structural context is unproven is not touched). Multi-line values are translated line by line with their line breaks kept. A translated plugin is written as a same-name private plugin overlay, never an edit of the source and never a new patch plugin; this tool never installs or activates it. Every other record byte is unchanged; fields outside the allowlist, localized plugins, oversized plugins, unsupported structures and unresolved rights are listed as gaps. Whether the game renders UTF-8 text from a non-localized plugin, fonts, later plugins overriding a translated record and runtime behavior are not verified; one queue is capped at 10000 rows and stops beyond it. Needs real review; untested source."), width - Ui.S(28)));
            FlowLayoutPanel actions = Theme.Row();
            actions.Controls.Add(NewListButton(NewListText("僅規劃（不安裝）", "Plan only (no install)"), StartNewModlist, true));
            actions.Controls.Add(NewListButton(NewListText("停止", "Stop"), StopAll, false));
            card.Controls.Add(actions);

            FlowLayoutPanel lifecycle = Theme.Card(root, NewListText("候選替換與生命週期", "Candidate replacement and lifecycle"), width);
            NewListPath(lifecycle, width, NewListText("先前候選目錄", "Before catalogue"), lifecycleBefore, false, delegate(string v) { lifecycleBefore = v; });
            NewListPath(lifecycle, width, NewListText("目標候選目錄", "After catalogue"), lifecycleAfter, false, delegate(string v) { lifecycleAfter = v; });
            NewListPath(lifecycle, width, NewListText("生命週期請求 JSON", "Lifecycle request JSON"), lifecycleRequest, false, delegate(string v) { lifecycleRequest = v; });
            lifecycle.Controls.Add(Theme.Muted(NewListText(
                "建立替換試驗沿用上方請求範本、試驗名稱、下載資料夾與後續選項；只允許 new-game。原有模組、設定檔和存檔不會被取代。",
                "Replacement trials use the request template, trial label, download folder and later-stage options above; new-game only. Existing mods, profiles and saves are not replaced."), width - Ui.S(28)));
            lifecycle.Controls.Add(NewListButton(NewListText("依目標選擇建立全新試驗", "Create new trial from desired selection"), StartLifecycleTrial, false));

            FlowLayoutPanel localization = Theme.Card(root, NewListText("試驗繁中隔離產物", "Isolated trial localization"), width);
            localization.Controls.Add(Theme.Muted(NewListText(
                "沿用上方候選目錄與繁中規則，以及此處指定的試驗收據。匯出佇列不呼叫模型；建立覆蓋檔只接受完整且驗證通過的翻譯，不安裝或啟用。",
                "Uses the catalogue and localization rules above and the trial receipt named here. Queue export does not call a model; overlay construction accepts only complete validated translations, never installs or activates."), width - Ui.S(28)));
            NewListPath(localization, width, NewListText("試驗安裝收據（receipt.json）", "Trial installation receipt (JSON)"), localizationReceipt, false,
                delegate(string v) { localizationReceipt = v; });
            NewListPath(localization, width, NewListText("已匯出的佇列資料夾", "Exported queue directory"), localizationQueueRoot, true, delegate(string v) { localizationQueueRoot = v; });
            NewListPath(localization, width, NewListText("翻譯結果 JSONL", "Translated JSONL"), localizationTranslated, false, delegate(string v) { localizationTranslated = v; });
            FlowLayoutPanel localizationActions = Theme.Row();
            localizationActions.Controls.Add(NewListButton(NewListText("匯出收據綁定佇列", "Export receipt-bound queue"), delegate { RunTrialLocalization(false); }, false));
            localizationActions.Controls.Add(NewListButton(NewListText("建立覆蓋檔與待審套件", "Build overlay and unreviewed packages"), delegate { RunTrialLocalization(true); }, false));
            localization.Controls.Add(localizationActions);

            FlowLayoutPanel resume = Theme.Card(root, NewListText("繼續先前流程", "Resume a previous run"), width);
            if (newListStateFile.Length == 0)
            {
                object last;
                if (state.TryGetValue("newlist.last_state", out last) && last is string) { newListStateFile = (string)last; }
            }
            NewListPath(resume, width, NewListText("流程狀態檔（state JSON）", "Run state file (JSON)"), newListStateFile, false,
                delegate(string v) { newListStateFile = v; });
            resume.Controls.Add(NewListButton(NewListText("核對輸入後繼續", "Verify inputs and resume"), ResumeNewModlist, false));
            newListMessage = Theme.Muted(newListLastMessage.Length > 0 ? newListLastMessage : NewListText("尚未執行；不代表已完成配單或相容性驗收。", "Not running; no completed-modlist or compatibility acceptance is implied."), width - Ui.S(28));
            resume.Controls.Add(newListMessage);
            root.Controls.Add(Theme.Muted(NewListText(
                "即使試驗已安裝，仍可能有衝突、容器、補丁、繁中與實機缺口。不自動啟動遊戲、同步正式設定檔或宣告 CTD 已解決。",
                "Installed trials can still have conflict, container, patch, localization and runtime gaps. No automatic game launch, profile promotion or CTD-fix claim."), width));
        }

        string NewDiscoveryDirectory(string kind)
        {
            string parent = Path.Combine(Places.Evidence, kind);
            string dir = Path.Combine(parent, DateTime.UtcNow.ToString("yyyyMMdd-HHmmss") + "-" + Guid.NewGuid().ToString("N"));
            if (Directory.Exists(dir) || File.Exists(dir)) { throw new IOException("Discovery destination already exists"); }
            // Output writers in modops also enforce alias/link and protected-target checks.
            Directory.CreateDirectory(dir);
            return dir;
        }

        void RunTrialLocalization(bool build)
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                if (!File.Exists(localizationReceipt.Trim()) || !File.Exists(newListCandidates.Trim()) || !File.Exists(newListLocalizationRules.Trim()))
                    throw new FileNotFoundException(NewListText("請選擇試驗收據、候選目錄與繁中規則。", "Select the trial receipt, catalogue and localization rules."));
                if (build && (!Directory.Exists(localizationQueueRoot.Trim()) || !File.Exists(localizationTranslated.Trim())))
                    throw new FileNotFoundException(NewListText("請選擇佇列資料夾與翻譯結果。", "Select the queue directory and translated output."));
                Settings s = Settings.Load();
                string dir = NewDiscoveryDirectory("trial-localization"), artifact = Path.Combine(dir, "artifact");
                string command = "--mo2 " + Quote(s.Mo2Root) + " --report " + Quote(Path.Combine(dir, "report.json")) +
                    (build ? " build-trial-localization" : " export-trial-localization") + " --target-mo2 " + Quote(s.Mo2Root) +
                    " --receipt " + Quote(localizationReceipt.Trim()) + " --candidates " + Quote(newListCandidates.Trim()) +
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
                        (newListLocalizationInline ? NewListText("。同名外掛覆蓋檔不會被此工具安裝；遊戲能否顯示其 UTF-8 文字未驗證。",
                            ". Same-name plugin overlays are not installed by this tool; whether the game renders their UTF-8 text is not verified.") : "") + fontNote);
                    ShowLog();
                });
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        bool NewListReady()
        {
            if (python == null) { NewListStatus(Lang.T("check.python") + ": " + Lang.T("notfound")); ShowLog(); return false; }
            if (Settings.Load().Invalid) { NewListStatus(Lang.T("settings.invalid") + Places.SettingsFile); ShowLog(); return false; }
            return true;
        }

        void StartNewModlist()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                Settings s = Settings.Load();
                NewModlistRun run = NewModlistRun.Create(s.Mo2Root, s.GameData, newListCandidates.Trim(), newListRequest.Trim(), newListTrial.Trim(), newListLocal.Trim());
                run.ConfigureLocalization(newListLocalizationRules.Trim(), newListLocalizationBinary, newListLocalizationInline, newListLocalizationEncoding, newListFontSelection.Trim(),
                    NewModlistRun.ParseInlinePluginLines(newListInlinePlugins), newListLocalizationPackedPrecedence, newListLocalizationPackedInterface);
                BeginNewModlist(run, s);
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void StartLifecycleTrial()
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            if (!NewListReady()) { return; }
            try
            {
                Settings s = Settings.Load();
                NewModlistRun run = NewModlistRun.CreateLifecycle(s.Mo2Root, s.GameData,
                    lifecycleBefore.Trim(), lifecycleAfter.Trim(), lifecycleRequest.Trim(), newListRequest.Trim(),
                    newListTrial.Trim(), newListLocal.Trim());
                run.ConfigureLocalization(newListLocalizationRules.Trim(), newListLocalizationBinary, newListLocalizationInline, newListLocalizationEncoding, newListFontSelection.Trim(),
                    NewModlistRun.ParseInlinePluginLines(newListInlinePlugins), newListLocalizationPackedPrecedence, newListLocalizationPackedInterface);
                BeginNewModlist(run, s);
            }
            catch (Exception ex) { NewListStatus(ex.Message); ShowLog(); }
        }

        void ResumeNewModlist()
        {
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

        void BeginNewModlist(NewModlistRun run, Settings settings)
        {
            repeatTimer.Stop();
            newListStateFile = run.StatePath;
            SetFlag("newlist.last_state", newListStateFile);
            newListMo2 = Path.GetFullPath(settings.Mo2Root);
            newListGame = Path.GetFullPath(settings.GameData);
            newList = run;
            Log(NewListText("流程與逐次報告：", "Run state and per-attempt reports: ") + run.StatePath);
            RunNewModlistStep(run);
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
            try
            {
                Settings s = Settings.Load();
                if (s.Invalid || !string.Equals(Path.GetFullPath(s.Mo2Root), newListMo2, StringComparison.OrdinalIgnoreCase) ||
                    !string.Equals(Path.GetFullPath(s.GameData), newListGame, StringComparison.OrdinalIgnoreCase))
                { throw new InvalidOperationException(NewListText("目標設定已變更；流程停止，未切換目標。", "Target settings changed; stopped without switching targets.")); }
                var step = run.PrepareStep();
                NewListStatus(NewListText("新配單：", "Fresh list: ") + step.Command);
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
                            if (next && code == 0) { RunNewModlistStep(run); }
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
                NewListStatus(ex.Message); ShowLog();
            }
        }
    }
}
