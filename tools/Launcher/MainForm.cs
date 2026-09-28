// Skyrim ModOps launcher window: one place for the whole toolkit, in Traditional Chinese or English.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace SkyrimModOps
{
    public class MainForm : Form
    {
        readonly Dictionary<string, object> state;
        string python;
        ChildProcess running;
        // one job at a time, reserved on the UI thread before anything is queued; Stop may arrive before the process starts
        readonly object gate = new object();
        bool busy, cancelRequested, lastRunWithoutRuntime;
        JobObject job;
        readonly TextBox output = new TextBox();
        readonly Label stateLabel = new Label();
        TabControl tabs;
        int tabIndex;

        // automation
        bool autoMode;
        int needsYouInARow;
        readonly System.Windows.Forms.Timer retryTimer = new System.Windows.Forms.Timer();
        readonly System.Windows.Forms.Timer repeatTimer = new System.Windows.Forms.Timer();
        readonly List<FileSystemWatcher> watchers = new List<FileSystemWatcher>();
        DateTime lastDownloadSeen = DateTime.MinValue;
        CheckBox runtimeBox, watchBox;
        NumericUpDown repeatHours;
        Button startButton;

        public MainForm()
        {
            state = LauncherState.Load();
            object lang;
            Lang.English = state.TryGetValue("language", out lang) ? Convert.ToString(lang) == "en"
                                                                     : !CultureInfo.CurrentUICulture.Name.StartsWith("zh", StringComparison.OrdinalIgnoreCase);
            Font = new Font(Lang.English ? "Segoe UI" : "Microsoft JhengHei UI", 10F);
            using (Graphics g = CreateGraphics()) { Ui.K = Math.Max(1f, g.DpiX / 96f); }
            ClientSize = Ui.Sz(1000, 840);
            MinimumSize = Ui.Sz(880, 700);
            StartPosition = FormStartPosition.CenterScreen;
            output.Multiline = true; output.ReadOnly = true; output.ScrollBars = ScrollBars.Both; output.WordWrap = false;
            output.Font = new Font("Consolas", 9.5F); output.Dock = DockStyle.Fill;
            retryTimer.Tick += delegate { retryTimer.Stop(); if (autoMode) { RunAuto(); } };
            repeatTimer.Tick += delegate { repeatTimer.Stop(); if (running == null) { autoMode = true; RunAuto(); } };
            FormClosing += delegate { StopWatching(); KillRunning(); };
            Build();
            Shown += delegate { Prepare(); };
        }

        // ------------------------------------------------------------------ layout

        void Build()
        {
            SuspendLayout();
            Controls.Clear();
            Text = Lang.T("title");
            SplitContainer split = new SplitContainer { Dock = DockStyle.Fill, Orientation = Orientation.Horizontal, FixedPanel = FixedPanel.Panel2 };
            tabs = new TabControl { Dock = DockStyle.Fill };
            tabs.TabPages.Add(HomeTab()); tabs.TabPages.Add(ToolsTab()); tabs.TabPages.Add(new ModelTab(this).Page());
            tabs.TabPages.Add(QaTab()); tabs.TabPages.Add(SettingsTab());
            tabs.SelectedIndex = Math.Min(tabIndex, tabs.TabCount - 1);
            split.Panel1.Controls.Add(tabs);
            Panel bottom = new Panel { Dock = DockStyle.Fill };
            stateLabel.Dock = DockStyle.Top; stateLabel.Height = Ui.S(28); stateLabel.TextAlign = ContentAlignment.MiddleLeft;
            stateLabel.Font = new Font(Font, FontStyle.Bold);
            bottom.Controls.Add(output); bottom.Controls.Add(stateLabel);
            split.Panel2.Controls.Add(bottom);
            Controls.Add(split);
            split.Size = ClientSize;  // docking lays it out later; the distance below needs the real height now
            split.SplitterDistance = Math.Max(100, ClientSize.Height - Ui.S(220));
            ResumeLayout();
            if (running == null && !autoMode) { SetState(Lang.T("state.ready")); }
        }

        TabPage HomeTab()
        {
            TabPage page = new TabPage(Lang.T("tab.home")) { Padding = Ui.Pd(10) };
            FlowLayoutPanel flow = new FlowLayoutPanel { Dock = DockStyle.Fill, FlowDirection = FlowDirection.TopDown, WrapContents = false, AutoScroll = true };
            flow.Controls.Add(new Label { Text = Lang.T("auto.intro"), AutoSize = true, MaximumSize = Ui.Sz(920, 0) });
            FlowLayoutPanel row = new FlowLayoutPanel { AutoSize = true, Margin = Ui.Pd(0, 10, 0, 6) };
            startButton = new Button { Text = Lang.T("auto.start"), AutoSize = true, Padding = Ui.Pd(10, 4, 10, 4), Font = new Font(Font.FontFamily, 12F, FontStyle.Bold) };
            startButton.Click += delegate { autoMode = true; needsYouInARow = 0; RunAuto(); };
            Button stop = new Button { Text = Lang.T("auto.stop"), AutoSize = true, Padding = Ui.Pd(10, 4, 10, 4) };
            stop.Click += delegate { StopAll(); };
            row.Controls.Add(startButton); row.Controls.Add(stop);
            flow.Controls.Add(row);
            runtimeBox = new CheckBox { Text = Lang.T("auto.runtime"), AutoSize = true, Checked = Flag("runtime", true) };
            runtimeBox.CheckedChanged += delegate { state["runtime"] = runtimeBox.Checked; LauncherState.Save(state); };
            watchBox = new CheckBox { Text = Lang.T("auto.watch"), AutoSize = true, Checked = Flag("watch", true) };
            watchBox.CheckedChanged += delegate { state["watch"] = watchBox.Checked; LauncherState.Save(state); };
            flow.Controls.Add(runtimeBox); flow.Controls.Add(watchBox);
            FlowLayoutPanel repeat = new FlowLayoutPanel { AutoSize = true };
            repeatHours = new NumericUpDown { Minimum = 0, Maximum = 168, Width = Ui.S(70), Value = Number("repeat_hours", 0) };
            repeatHours.ValueChanged += delegate { state["repeat_hours"] = (int)repeatHours.Value; LauncherState.Save(state); };
            repeat.Controls.Add(new Label { Text = Lang.T("auto.repeat"), AutoSize = true, Margin = Ui.Pd(3, 6, 3, 0) }); repeat.Controls.Add(repeatHours);
            flow.Controls.Add(repeat);
            flow.Controls.Add(new Label { Text = Lang.T("check.title"), AutoSize = true, Font = new Font(Font, FontStyle.Bold), Margin = Ui.Pd(0, 12, 0, 4) });
            foreach (string[] c in Checks())
            {
                flow.Controls.Add(new Label { Text = (c[1] == "ok" ? "✔ " : c[1] == "optional" ? "○ " : "✘ ") + Lang.T(c[0]) + "：" + c[2], AutoSize = true,
                                              ForeColor = c[1] == "ok" ? Color.DarkGreen : c[1] == "optional" ? Color.DimGray : Color.Firebrick });
            }
            page.Controls.Add(flow);
            return page;
        }

        TabPage ToolsTab()
        {
            TabPage page = new TabPage(Lang.T("tab.tools")) { Padding = Ui.Pd(10) };
            FlowLayoutPanel flow = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoScroll = true };
            string qa = Rules.Profiles()[0];
            string[][] commands = {
                new[] { "status", "status", "目前狀態（設定檔、進行中的更新）", "Status (profiles, open update)" },
                new[] { "next", "next", "下一步該執行的指令", "The one next command" },
                new[] { "hardware", "hardware", "偵測硬體與建議設定", "Detect hardware and tier" },
                new[] { "settings-check", "settings-check --profile \"" + qa + "\"", "檢查顯示設定（SSE Display Tweaks）", "Check display settings" },
                new[] { "skse-scan", "skse-scan --profile \"" + qa + "\"", "預測哪些 SKSE 外掛會被拒絕", "Predict refused SKSE plugins" },
                new[] { "nexus-check", "nexus-check --profile \"" + qa + "\" --newer-only", "列出 Nexus 上的新版本（含停用的模組）", "Newer Nexus files (incl. disabled mods)" },
                new[] { "github-check", "github-check --profile \"" + qa + "\"", "列出 GitHub 上的新版本", "Newer GitHub releases" },
                new[] { "plugins-check", "plugins-check --profile \"" + qa + "\"", "檢查外掛主檔與順序", "Check plugin masters and order" },
                new[] { "zhtw-check", "zhtw-check --profile \"" + qa + "\"", "找出未翻譯或非繁體的字串", "Untranslated or non-Traditional strings" },
                new[] { "open-downloads", "open-downloads", "開啟還沒下載的 Nexus 檔案頁面", "Open the Nexus pages still to download" },
                new[] { "backup", "backup-local --apply", "備份本機與翻譯模組", "Back up local and translation mods" },
                new[] { "verify", "backup-local --verify", "核對備份", "Verify the backup" } };
            foreach (string[] c in commands)
            {
                string args = c[1];
                Button b = new Button { Text = c[0] + "\n" + (Lang.English ? c[3] : c[2]), Size = Ui.Sz(300, 58), TextAlign = ContentAlignment.MiddleLeft };
                b.Click += delegate { RunModops(args, null); };
                flow.Controls.Add(b);
            }
            FlowLayoutPanel custom = new FlowLayoutPanel { AutoSize = true, WrapContents = false };
            TextBox box = new TextBox { Width = Ui.S(440) };
            Button run = new Button { Text = Lang.T("tools.run"), AutoSize = true };
            run.Click += delegate { if (box.Text.Trim().Length > 0) { RunModops(box.Text.Trim(), null); } };
            custom.Controls.Add(new Label { Text = Lang.T("tools.custom"), AutoSize = true, Margin = Ui.Pd(3, 8, 3, 0) });
            custom.Controls.Add(box); custom.Controls.Add(run);
            flow.Controls.Add(custom);
            page.Controls.Add(flow);
            return page;
        }

        TabPage QaTab()
        {
            TabPage page = new TabPage(Lang.T("tab.qa")) { Padding = Ui.Pd(10) };
            FlowLayoutPanel flow = new FlowLayoutPanel { Dock = DockStyle.Fill, FlowDirection = FlowDirection.TopDown, WrapContents = false, AutoScroll = true };
            flow.Controls.Add(new Label { Text = Lang.T("qa.intro"), AutoSize = true, MaximumSize = Ui.Sz(920, 0) });
            flow.Controls.Add(new Label { Text = Lang.T("qa.scenarios"), AutoSize = true, Font = new Font(Font, FontStyle.Bold), Margin = Ui.Pd(0, 10, 0, 2) });
            CheckedListBox list = new CheckedListBox { Width = Ui.S(460), Height = Ui.S(150), CheckOnClick = true };
            string dir = Places.Root == null ? null : Path.Combine(Places.Root, "scripts", "runtime", "scenarios");
            if (dir != null && Directory.Exists(dir))
            {
                foreach (string f in Directory.GetFiles(dir, "*.json"))
                {
                    string name = Path.GetFileName(f);
                    list.Items.Add(name, name == "continue-walk-save.json");
                }
            }
            flow.Controls.Add(list);
            Button run = new Button { Text = Lang.T("qa.run"), AutoSize = true, Padding = Ui.Pd(8, 3, 8, 3) };
            run.Click += delegate
            {
                List<string> picked = new List<string>();
                foreach (object o in list.CheckedItems) { picked.Add(o.ToString()); }
                RunQa(picked);
            };
            flow.Controls.Add(run);
            flow.Controls.Add(new Label { Text = Lang.T("qa.needs"), AutoSize = true, ForeColor = Color.DimGray });
            page.Controls.Add(flow);
            return page;
        }

        TabPage SettingsTab()
        {
            TabPage page = new TabPage(Lang.T("tab.settings")) { Padding = Ui.Pd(10) };
            TableLayoutPanel t = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 3, AutoScroll = true };
            t.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100)); t.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize)); t.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            Settings s = Settings.Load();

            ComboBox language = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = Ui.S(200) };
            language.Items.AddRange(new object[] { "繁體中文", "English" });
            language.SelectedIndex = Lang.English ? 1 : 0;
            language.SelectedIndexChanged += delegate
            {
                Lang.English = language.SelectedIndex == 1;
                state["language"] = Lang.English ? "en" : "zh-TW";
                LauncherState.Save(state);
                tabIndex = tabs.SelectedIndex;
                Font = new Font(Lang.English ? "Segoe UI" : "Microsoft JhengHei UI", 10F);
                Build();
            };
            AddRow(t, Lang.T("language"), language, null, null);

            TextBox mo2 = PathRow(t, Lang.T("settings.mo2"), s.Mo2Root, delegate(TextBox box)
            {
                List<string> found = Settings.DetectMo2();
                if (found.Count > 0) { box.Text = found[0]; Log(string.Join(Environment.NewLine, found)); } else { Log(Lang.T("check.mo2") + "：" + Lang.T("notfound")); }
            });
            TextBox game = PathRow(t, Lang.T("settings.game"), s.GameData, delegate(TextBox box)
            {
                string d = Settings.DetectGameData(mo2.Text);
                if (d != null) { box.Text = d; } else { Log(Lang.T("check.game") + "：" + Lang.T("notfound")); }
            });
            TextBox backup = PathRow(t, Lang.T("settings.backup"), s.BackupDir.Length > 0 ? s.BackupDir : Settings.DefaultBackup(), null);
            TextBox decider = PathRow(t, Lang.T("settings.decider"), s.DeciderDir, null);

            string[] prof = Rules.Profiles();
            ComboBox qa = new ComboBox { Width = Ui.S(360), DropDownStyle = ComboBoxStyle.DropDownList };
            ComboBox formal = new ComboBox { Width = Ui.S(360), DropDownStyle = ComboBoxStyle.DropDownList };
            Action fill = delegate
            {
                string q = qa.SelectedItem as string ?? prof[0], f = formal.SelectedItem as string ?? prof[1];
                qa.Items.Clear(); formal.Items.Clear();
                foreach (string p in Settings.Profiles(mo2.Text)) { qa.Items.Add(p); formal.Items.Add(p); }
                qa.SelectedItem = q; formal.SelectedItem = f;
            };
            fill();
            mo2.TextChanged += delegate { fill(); };
            bool editable = !Places.DevMode;  // in a checkout the tracked rules file is edited by hand, not rewritten here
            qa.Enabled = formal.Enabled = editable;
            AddRow(t, Lang.T("settings.qa"), qa, null, null);
            AddRow(t, Lang.T("settings.formal"), formal, null, null);

            TextBox nexus = new TextBox { Width = Ui.S(360), UseSystemPasswordChar = true };
            object blob;
            if (state.TryGetValue("nexus_key_dpapi", out blob) && blob != null) { nexus.Text = "********"; }
            AddRow(t, Lang.T("settings.nexus"), nexus, null, null);

            FlowLayoutPanel buttons = new FlowLayoutPanel { AutoSize = true };
            Button save = new Button { Text = Lang.T("settings.save"), AutoSize = true };
            save.Click += delegate
            {
                if (mo2.Text.Length > 0 && !Settings.IsMo2(mo2.Text)) { Log(Lang.T("settings.mo2bad")); return; }
                s.Mo2Root = mo2.Text.Trim(); s.GameData = game.Text.Trim(); s.BackupDir = backup.Text.Trim(); s.DeciderDir = decider.Text.Trim();
                s.Save();
                if (editable && qa.SelectedItem != null && formal.SelectedItem != null)
                {
                    if ((string)qa.SelectedItem == (string)formal.SelectedItem) { Log(Lang.T("settings.needprofiles")); return; }
                    Rules.SetProfiles((string)qa.SelectedItem, (string)formal.SelectedItem);
                }
                if (nexus.Text.Length > 0 && nexus.Text != "********") { state["nexus_key_dpapi"] = LauncherState.Protect(nexus.Text.Trim()); LauncherState.Save(state); nexus.Text = "********"; }
                Log(Lang.T("settings.saved") + Places.SettingsFile);
                tabIndex = tabs.SelectedIndex;
                Build();
            };
            Button baseline = new Button { Text = Lang.T("settings.baseline"), AutoSize = true };
            baseline.Click += delegate { RunModops("formal-baseline --out \"" + Places.Baseline + "\"", null); };
            Button makeQa = new Button { Text = Lang.T("qa.create"), AutoSize = true, Enabled = editable };
            makeQa.Click += delegate
            {
                string main = formal.SelectedItem as string;
                if (main == null) { Log(Lang.T("settings.needprofiles")); return; }
                try
                {
                    string made = Settings.CreateQaProfile(mo2.Text, main);
                    Rules.SetProfiles(made, main);
                    Log(Lang.F("qa.created", made, main));
                    tabIndex = tabs.SelectedIndex;
                    Build();
                }
                catch (Exception ex) { Log(ex.Message); }
            };
            buttons.Controls.Add(save); buttons.Controls.Add(baseline); buttons.Controls.Add(makeQa);
            t.Controls.Add(buttons); t.SetColumnSpan(buttons, 3);
            Label where = new Label { AutoSize = true, ForeColor = Color.DimGray,
                                      Text = Places.DevMode ? Lang.F("settings.devmode", Places.Root) : Lang.F("settings.packaged", Places.Root ?? "") };
            t.Controls.Add(where); t.SetColumnSpan(where, 3);
            page.Controls.Add(t);
            return page;
        }

        delegate void Detector(TextBox box);

        TextBox PathRow(TableLayoutPanel t, string label, string value, Detector detect)
        {
            TextBox box = new TextBox { Text = value ?? "", Dock = DockStyle.Fill };
            Button browse = new Button { Text = Lang.T("settings.browse"), AutoSize = true };
            browse.Click += delegate
            {
                using (FolderBrowserDialog d = new FolderBrowserDialog { SelectedPath = box.Text }) { if (d.ShowDialog(this) == DialogResult.OK) { box.Text = d.SelectedPath; } }
            };
            Button det = null;
            if (detect != null) { det = new Button { Text = Lang.T("settings.detect"), AutoSize = true }; det.Click += delegate { detect(box); }; }
            AddRow(t, label, box, browse, det);
            return box;
        }

        static void AddRow(TableLayoutPanel t, string label, Control main, Control a, Control b)
        {
            Label l = new Label { Text = label, AutoSize = true, Margin = Ui.Pd(3, 10, 3, 0) };
            t.Controls.Add(l); t.SetColumnSpan(l, 3);
            t.Controls.Add(main);
            if (a != null) { t.Controls.Add(a); } else { t.Controls.Add(new Label { AutoSize = true }); }
            if (b != null) { t.Controls.Add(b); } else { t.Controls.Add(new Label { AutoSize = true }); }
        }

        // ------------------------------------------------------------------ environment

        List<string[]> Checks()
        {
            Settings s = Settings.Load();
            string[] prof = Rules.Profiles();
            List<string> profiles = Settings.Profiles(s.Mo2Root);
            bool profilesOk = prof[0].Length > 0 && prof[1].Length > 0 && prof[0] != prof[1] && profiles.Contains(prof[0]) && profiles.Contains(prof[1]);
            object blob;
            bool mo2Key = LauncherState.Mo2HasNexusKey();
            bool nexus = mo2Key || !string.IsNullOrEmpty(Environment.GetEnvironmentVariable("NEXUS_API_KEY")) || (state.TryGetValue("nexus_key_dpapi", out blob) && blob != null);
            return new List<string[]> {
                new[] { "check.python", python != null ? "ok" : "bad", python ?? Lang.T("notfound") },
                new[] { "check.mo2", Settings.IsMo2(s.Mo2Root) ? "ok" : "bad", s.Mo2Root.Length > 0 ? s.Mo2Root : Lang.T("missing") },
                new[] { "check.game", Directory.Exists(s.GameData) ? "ok" : "bad", s.GameData.Length > 0 ? s.GameData : Lang.T("missing") },
                new[] { "check.profiles", s.Invalid ? "bad" : profilesOk ? "ok" : "bad", s.Invalid ? Lang.T("settings.invalid") + Places.SettingsFile : prof[0] + " / " + prof[1] },
                new[] { "check.isolated", Settings.UsesLocalSaves(s.Mo2Root, prof[0]) ? "ok" : "bad", prof[0].Length > 0 ? prof[0] : Lang.T("missing") },
                new[] { "check.nexus", nexus ? "ok" : "bad", nexus ? (mo2Key ? Lang.T("nexus.mo2") : Lang.T("ok")) : Lang.T("missing") },
                new[] { "check.decider", Settings.DeciderOk(s.DeciderDir) ? "ok" : "optional", Settings.DeciderOk(s.DeciderDir) ? s.DeciderDir : Lang.T("optional") },
                new[] { "check.baseline", File.Exists(Places.Baseline) ? "ok" : "optional", File.Exists(Places.Baseline) ? Places.Baseline : Lang.T("missing") } };
        }

        void Prepare()
        {
            try
            {
                string checkout = Places.FindCheckout();
                if (checkout != null) { Places.Root = checkout; Places.DevMode = true; }
                else
                {
                    Places.Root = Payload.Unpack(Log);
                    if (!File.Exists(Places.RulesFile))
                    {
                        Directory.CreateDirectory(Places.Config);
                        File.Copy(Path.Combine(Places.Root, "config", "modops-rules.json"), Places.RulesFile);
                    }
                }
            }
            catch (Exception ex) { Log("toolkit: " + ex.Message); }
            if (!File.Exists(Places.SettingsFile)) { AutoConfigure(); }
            python = PythonRuntime.Find();
            if (python == null && MessageBox.Show(this, Lang.T("python.missing"), Lang.T("python.get"), MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes)
            {
                ThreadPool.QueueUserWorkItem(delegate
                {
                    try { python = PythonRuntime.Download(Log); } catch (Exception ex) { Log(ex.Message); }
                    BeginInvoke(new Action(delegate { tabIndex = tabs.SelectedIndex; Build(); }));
                });
            }
            tabIndex = 0;
            Build();
            ScheduleRepeat();
        }

        // First run on a machine: find MO2 and the game, pick the profile MO2 uses as the main one and give it a QA copy, so
        // "Start" works without visiting Settings. Nothing is guessed that cannot be checked, and nothing existing is replaced.
        void AutoConfigure()
        {
            Settings s = new Settings();
            List<string> found = Settings.DetectMo2();
            if (found.Count == 0) { Log(Lang.T("first.nomo2")); return; }
            s.Mo2Root = found[0];
            s.GameData = Settings.DetectGameData(s.Mo2Root) ?? "";
            s.BackupDir = Settings.DefaultBackup();
            s.Save();
            Log(Lang.F("first.detected", Lang.T("check.mo2"), s.Mo2Root));
            if (s.GameData.Length > 0) { Log(Lang.F("first.detected", Lang.T("check.game"), s.GameData)); }
            string[] prof = Rules.Profiles();
            if (Places.DevMode || prof[0].Length > 0 || prof[1].Length > 0) { return; }
            // Only one profile is unambiguous. With several, the one MO2 has selected may itself be a test profile, so the
            // user picks the main profile under Settings.
            List<string> profiles = Settings.Profiles(s.Mo2Root);
            if (profiles.Count != 1) { Log(Lang.T("first.pickprofile")); return; }
            string formal = profiles[0];
            string qa = formal + " - ModOps QA";
            try
            {
                if (!profiles.Contains(qa)) { Settings.CreateQaProfile(s.Mo2Root, formal); Log(Lang.F("qa.created", qa, formal)); }
                Rules.SetProfiles(qa, formal);
                Log(Lang.F("first.detected", Lang.T("check.profiles"), qa + " / " + formal));
            }
            catch (Exception ex) { Log(ex.Message); }
        }

        ProcessStartInfo Start(string exe, string args)
        {
            ProcessStartInfo psi = new ProcessStartInfo(exe, args) {
                WorkingDirectory = Places.Root, UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true,
                CreateNoWindow = true, StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8 };
            psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            psi.EnvironmentVariables["PYTHONUTF8"] = "1";
            psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";  // a pipe is block-buffered: auto's progress would appear only at the end
            if (python != null)
            {
                psi.EnvironmentVariables["MODOPS_PYTHON"] = python;
                psi.EnvironmentVariables["PATH"] = Path.GetDirectoryName(python) + ";" + psi.EnvironmentVariables["PATH"];
            }
            // The children read exactly the settings this window shows: inherited path overrides would silently point them
            // elsewhere (review 2026-09-28).
            foreach (string name in new[] { "MODOPS_MO2_ROOT", "MODOPS_GAME_DATA", "MODOPS_BACKUP_DIR", "MODOPS_DECIDER_DIR", "MODOPS_DECIDER_PYTHON",
                                            "MODOPS_DECIDER_VISION", "MODOPS_LOCAL_SETTINGS", "MODOPS_RULES", "MODOPS_EVIDENCE" })
            {
                psi.EnvironmentVariables.Remove(name);
            }
            if (!Places.DevMode)
            {
                psi.EnvironmentVariables["MODOPS_LOCAL_SETTINGS"] = Places.SettingsFile;
                psi.EnvironmentVariables["MODOPS_RULES"] = Places.RulesFile;
                psi.EnvironmentVariables["MODOPS_EVIDENCE"] = Path.Combine(Places.Evidence, "auto");
            }
            // the baseline the home tab shows, never an inherited one for another instance (review 2026-09-28)
            psi.EnvironmentVariables.Remove("MODOPS_FORMAL_SAVES_BASELINE");
            if (File.Exists(Places.Baseline)) { psi.EnvironmentVariables["MODOPS_FORMAL_SAVES_BASELINE"] = Places.Baseline; }
            object blob;
            if (string.IsNullOrEmpty(Environment.GetEnvironmentVariable("NEXUS_API_KEY")) && state.TryGetValue("nexus_key_dpapi", out blob) && blob != null)
            {
                string key = LauncherState.Unprotect(Convert.ToString(blob));
                if (key != null) { psi.EnvironmentVariables["NEXUS_API_KEY"] = key; }
            }
            return psi;
        }

        // ------------------------------------------------------------------ running

        public void Log(string text)
        {
            if (IsDisposed) { return; }
            if (InvokeRequired) { BeginInvoke(new Action<string>(Log), text); return; }
            output.AppendText(text.Replace("\r\n", "\n").Replace("\n", "\r\n") + "\r\n");
        }

        void SetState(string text)
        {
            if (InvokeRequired) { BeginInvoke(new Action<string>(SetState), text); return; }
            stateLabel.Text = text;
        }

        public void RunModops(string args, Action<int> onExit)
        {
            if (python == null) { Log(Lang.T("check.python") + "：" + Lang.T("notfound")); return; }
            if (Settings.Load().Invalid) { Log(Lang.T("settings.invalid") + Places.SettingsFile); return; }
            if (Places.Root == null) { Log("toolkit: " + Lang.T("notfound")); return; }
            // open-downloads hands the pages to a browser it may have started; everything else ends with its command
            RunProcess(python, "-B tools\\modops.py " + args, "python tools\\modops.py " + args, onExit, args == "open-downloads");
        }

        void RunProcess(string exe, string args, string shown, Action<int> onExit)
        {
            RunProcess(exe, args, shown, onExit, false);
        }

        void RunProcess(string exe, string args, string shown, Action<int> onExit, bool keepAfterSuccess)
        {
            lock (gate)
            {
                if (busy) { Log(Lang.T("busy")); return; }
                busy = true; cancelRequested = false;
            }
            Log("> " + shown);
            SetState(Lang.T("state.running"));
            ProcessStartInfo psi = Start(exe, args);
            ThreadPool.QueueUserWorkItem(delegate
            {
                int code = -1;
                Thread[] pumps = new Thread[0];
                try
                {
                    ChildProcess p;
                    lock (gate)
                    {
                        if (cancelRequested) { throw new OperationCanceledException(Lang.T("stopped")); }
                        job = new JobObject();
                        p = ChildProcess.Start(exe, args, psi.WorkingDirectory, psi.EnvironmentVariables, job);  // in the job before it runs
                        running = p;
                    }
                    // The exit comes from the process handle, not from the end of its output: a descendant that inherited the pipes
                    // keeps them open (review 2026-09-28). Cleanup below ends such descendants, which closes the pipes.
                    Thread outPump = ChildProcess.Pump(p.Output, Log), errPump = ChildProcess.Pump(p.Error, Log);
                    using (p) { code = p.WaitForExit(); }
                    pumps = new[] { outPump, errPump };
                }
                catch (Exception ex) { Log(ex.Message); }
                lock (gate)
                {
                    running = null;
                    if (job != null)
                    {
                        // A failed or stopped command leaves nothing behind; only a successful hand-off such as the browser with the
                        // Nexus pages may outlive it (review 2026-09-28).
                        if (!(keepAfterSuccess && code == 0) && !job.Terminate(15000)) { Log(Lang.F("stop.left", job.Active)); }
                        job.Dispose(); job = null;
                    }
                }
                // the last lines after the job ended; a reader still held open by a kept process is left to finish alone
                foreach (Thread t in pumps) { t.Join(5000); }
                lock (gate) { busy = false; }
                Log(Lang.F("exit.code", code, code >= 0 && code <= 5 ? Lang.T("exit." + code) : "?"));
                if (code == 0 || !autoMode) { SetState(Lang.T("state.ready")); }
                if (onExit != null) { BeginInvoke(onExit, code); }
            });
        }

        void KillRunning()
        {
            lock (gate)  // the worker disposes the job under the same lock, so the handle stays valid here
            {
                cancelRequested = true;
                if (job == null) { return; }
                // the whole job: auto starts MO2, generators and the game through child processes, some of them orphans
                if (!job.Terminate(15000)) { Log(Lang.F("stop.left", job.Active)); }
            }
        }

        void StopAll()
        {
            autoMode = false;
            retryTimer.Stop();
            repeatTimer.Stop();
            StopWatching();
            KillRunning();
            Log(Lang.T("stopped"));
            SetState(Lang.T("stopped"));
        }

        // ------------------------------------------------------------------ automation

        void RunAuto()
        {
            if (running != null) { return; }
            StopWatching();
            Settings s = Settings.Load();
            bool runtime = runtimeBox != null && runtimeBox.Checked && Settings.DeciderOk(s.DeciderDir) && File.Exists(Places.Baseline);
            if (runtime && !Settings.UsesLocalSaves(s.Mo2Root, Rules.Profiles()[0])) { Log(Lang.T("qa.notisolated")); runtime = false; }
            lastRunWithoutRuntime = !runtime;
            RunModops("auto" + (runtime ? "" : " --no-runtime"), AfterAuto);
        }

        void AfterAuto(int code)
        {
            if (!autoMode) { return; }
            switch (code)
            {
                case 0:
                    autoMode = false; needsYouInARow = 0;
                    SetState(Lang.T("state.done"));
                    ScheduleRepeat();
                    break;
                case 3:  // the cycle waits for a person: usually Nexus files only the website hands out
                    if (needsYouInARow++ == 0) { RunModops("open-downloads", delegate { WaitForDownloads(); }); } else { WaitForDownloads(); }
                    break;
                case 4:
                    if (lastRunWithoutRuntime && !CycleHasDeferredStage())
                    {
                        // --no-runtime parks runtime QA, profile sync and cleanup on purpose: retrying cannot unblock them
                        autoMode = false;
                        SetState(Lang.T("state.parked"));
                        break;
                    }
                    // the game runs or the machine is busy: try again later
                    SetState(Lang.F("state.defer", 5));
                    retryTimer.Interval = 5 * 60 * 1000; retryTimer.Start();
                    break;
                case 5:
                    autoMode = false;
                    repeatTimer.Stop();  // nothing runs again on its own after a failed rollback
                    SetState(Lang.T("state.rollback"));
                    MessageBox.Show(this, Lang.T("state.rollback"), Lang.T("title"), MessageBoxButtons.OK, MessageBoxIcon.Error);
                    break;
                default:
                    autoMode = false;
                    repeatTimer.Stop();  // a failure waits for a person before the next scheduled run
                    SetState(Lang.T("state.failed"));
                    break;
            }
        }

        // True when the newest auto cycle has a stage that ended DEFER (a rate limit, the game running): worth retrying. A cycle
        // whose runtime stages were only parked by --no-runtime has none (review 2026-09-28). Unreadable counts as parked, so
        // automation stops rather than loops.
        bool CycleHasDeferredStage()
        {
            string root = Path.Combine(Places.Evidence, "auto");
            if (!Directory.Exists(root)) { return false; }
            string[] runs = Directory.GetDirectories(root);
            Array.Sort(runs, StringComparer.Ordinal);
            for (int i = runs.Length - 1; i >= 0; i--)
            {
                Dictionary<string, object> cycle = Json.ReadObject(Path.Combine(runs[i], "cycle.json"));
                if (cycle == null) { continue; }
                object stages;
                if (!cycle.TryGetValue("stages", out stages) || !(stages is System.Collections.ArrayList)) { return false; }
                foreach (object o in (System.Collections.ArrayList)stages)
                {
                    Dictionary<string, object> stage = o as Dictionary<string, object>;
                    if (stage != null && Json.Str(stage, "status") == "DEFER") { return true; }
                }
                return false;
            }
            return false;
        }

        void WaitForDownloads()
        {
            if (!autoMode) { return; }
            SetState(Lang.T("state.waitdl"));
            if (watchBox == null || !watchBox.Checked) { autoMode = false; return; }
            List<string> folders = new List<string> { Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Downloads") };
            Settings s = Settings.Load();
            if (s.Mo2Root.Length > 0) { folders.Add(Path.Combine(s.Mo2Root, "downloads")); }
            foreach (string f in folders)
            {
                if (!Directory.Exists(f)) { continue; }
                FileSystemWatcher w = new FileSystemWatcher(f) { IncludeSubdirectories = false, EnableRaisingEvents = true };
                FileSystemEventHandler seen = delegate(object o, FileSystemEventArgs e)
                {
                    string ext = Path.GetExtension(e.FullPath).ToLowerInvariant();
                    if (ext == ".7z" || ext == ".zip" || ext == ".rar") { lastDownloadSeen = DateTime.Now; }
                };
                w.Created += seen; w.Renamed += (o, e) => seen(o, e); w.Changed += seen;
                watchers.Add(w);
            }
            // resume 30 s after the last archive change (browsers write in bursts), or every 15 minutes regardless
            DateTime since = DateTime.Now;
            System.Windows.Forms.Timer poll = new System.Windows.Forms.Timer { Interval = 5000 };
            poll.Tick += delegate
            {
                if (!autoMode || watchers.Count == 0) { poll.Stop(); poll.Dispose(); return; }
                bool settled = lastDownloadSeen > since && (DateTime.Now - lastDownloadSeen).TotalSeconds >= 30;
                if (settled || (DateTime.Now - since).TotalMinutes >= 15) { poll.Stop(); poll.Dispose(); RunAuto(); }
            };
            poll.Start();
        }

        void StopWatching()
        {
            foreach (FileSystemWatcher w in watchers) { w.EnableRaisingEvents = false; w.Dispose(); }
            watchers.Clear();
        }

        void ScheduleRepeat()
        {
            repeatTimer.Stop();
            int hours = repeatHours == null ? Number("repeat_hours", 0) : (int)repeatHours.Value;
            if (hours <= 0) { return; }
            repeatTimer.Interval = hours * 3600 * 1000;
            repeatTimer.Start();
            Log(Lang.F("state.next", DateTime.Now.AddHours(hours).ToString("g")));
        }

        // ------------------------------------------------------------------ runtime QA

        void RunQa(List<string> scenarios)
        {
            Settings s = Settings.Load();
            string qa = Rules.Profiles()[0];
            if (!Settings.DeciderOk(s.DeciderDir) || !File.Exists(Places.Baseline) || qa.Length == 0) { Log(Lang.T("qa.needs")); return; }
            if (!Settings.UsesLocalSaves(s.Mo2Root, qa)) { Log(Lang.T("qa.notisolated")); return; }
            string outDir = Path.Combine(Places.Evidence, "qa", DateTime.UtcNow.ToString("yyyyMMddTHHmmssZ"));
            string ps = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "WindowsPowerShell", "v1.0", "powershell.exe");
            string script = Path.Combine(Places.Root, "scripts", "runtime", "Invoke-QaLaunch.ps1");
            string args = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File \"" + script + "\" -ProfileName \"" + qa + "\" -OutDir \"" + outDir +
                          "\" -FormalSavesBaseline \"" + Places.Baseline + "\"" + (scenarios.Count > 0 ? " -Pilot \"" + string.Join("|", scenarios.ToArray()) + "\"" : "");
            RunProcess(ps, args, "Invoke-QaLaunch.ps1 " + qa + " " + string.Join("|", scenarios.ToArray()), null);
        }

        // ------------------------------------------------------------------ helpers

        bool Flag(string key, bool fallback)
        {
            object v;
            return state.TryGetValue(key, out v) && v is bool ? (bool)v : fallback;
        }

        int Number(string key, int fallback)
        {
            object v;
            return state.TryGetValue(key, out v) && v is int ? Math.Max(0, Math.Min(168, (int)v)) : fallback;
        }

        [System.Runtime.InteropServices.DllImport("user32.dll")]
        static extern bool SetProcessDPIAware();

        [STAThread]
        public static void Main()
        {
            SetProcessDPIAware();  // crisp text on high-DPI screens instead of a stretched bitmap
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new MainForm());
        }
    }
}
