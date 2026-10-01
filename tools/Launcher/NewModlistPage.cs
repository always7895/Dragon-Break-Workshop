// Fresh-list UI: fixed-input commands are built by NewModlistRun, never by editable command text.
using System;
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
        string newListStateFile = "", newListLastMessage = "";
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
                    using (OpenFileDialog d = new OpenFileDialog { Filter = "JSON (*.json)|*.json", CheckFileExists = true })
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
            FlowLayoutPanel card = Theme.Card(root, NewListText("新配單輸入", "Fresh-list inputs"), width);
            NewListPath(card, width, NewListText("候選目錄（candidates JSON）", "Candidate catalogue (JSON)"), newListCandidates, false,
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
                "目標使用「設定」頁的 MO2；不會改寫既有設定檔或交給舊清單更新流程。執行會下載可自動取得的檔案並安裝到新試驗。登入、權限或缺件仍會停下並保留原因。",
                "Uses the MO2 target in Settings, never the legacy update cycle or an existing profile. This downloads available files and installs into a new trial. Login, entitlement or missing-file requirements remain visible stops."), width - Ui.S(28)));
            FlowLayoutPanel actions = Theme.Row();
            actions.Controls.Add(NewListButton(NewListText("規劃並建立新試驗", "Plan and create new trial"), StartNewModlist, true));
            actions.Controls.Add(NewListButton(NewListText("停止", "Stop"), StopAll, false));
            card.Controls.Add(actions);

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
                "即使試驗已安裝，稽核仍可能列出語意衝突、容器、補丁、繁中與實機驗證缺口。本頁不自動執行生成器、啟動遊戲、同步正式設定檔或宣告 CTD 已解決。",
                "An installed trial may still need semantic conflict analysis, archive inspection, patches, localization and runtime validation. This page does not run generators, launch the game, promote a profile or claim CTDs are fixed."), width));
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
            catch (Exception ex) { newList = null; newListStepStarting = false; NewListStatus(ex.Message); ShowLog(); }
        }
    }
}
