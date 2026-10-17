// The launcher's pages built from cards: home (automatic update and environment), tools, runtime QA and settings.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

namespace SkyrimModOps
{
    public partial class MainForm
    {
        void HomePage(FlowLayoutPanel flow, int width)
        {
            FlowLayoutPanel auto = Theme.Card(flow, Lang.T("auto.title"), width);
            auto.Controls.Add(Theme.Muted(Lang.T("auto.intro"), width - Ui.S(40)));
            FlowLayoutPanel row = Theme.Row();
            Button start = Theme.Primary(Lang.T("auto.start"));
            start.Click += delegate { RunAuto(); };
            Button stop = Theme.Secondary(Lang.T("auto.stop"));
            stop.Click += delegate { StopAll(); };
            row.Controls.Add(start); row.Controls.Add(stop);
            auto.Controls.Add(row);
            auto.Controls.Add(Check("auto.runtime", "runtime", true));
            auto.Controls.Add(Check("auto.watch", "watch", true));
            FlowLayoutPanel repeat = Theme.Row();
            NumericUpDown hours = new NumericUpDown { Minimum = 0, Maximum = 168, Width = Ui.S(70), Value = Number("repeat_hours", 0) };
            hours.ValueChanged += delegate { SetFlag("repeat_hours", (int)hours.Value); ScheduleRepeat(); };
            repeat.Controls.Add(new Label { Text = Lang.T("auto.repeat"), AutoSize = true, ForeColor = Theme.Text, Margin = Ui.Pd(0, 6, 8, 0) });
            repeat.Controls.Add(hours);
            auto.Controls.Add(repeat);

            FlowLayoutPanel env = Theme.Card(flow, Lang.T("check.title"), width);
            bool anyBad = false;
            foreach (string[] c in Checks())
            {
                Color color = c[1] == "ok" ? Theme.Good : c[1] == "optional" ? Theme.Grey : Theme.Bad;
                anyBad |= c[1] == "bad";
                env.Controls.Add(Theme.Line("●  " + Lang.T(c[0]) + "：" + c[2], color, width - Ui.S(40)));
            }
            if (anyBad)
            {
                Button fix = Theme.Secondary(Lang.T("home.gosettings"));
                fix.Margin = Ui.Pd(0, 10, 0, 0);
                fix.Click += delegate { ShowPage("settings"); };
                env.Controls.Add(fix);
            }
        }

        CheckBox Check(string text, string key, bool fallback)
        {
            CheckBox box = new CheckBox { Text = Lang.T(text), AutoSize = true, Checked = Flag(key, fallback), ForeColor = Theme.Text, Margin = Ui.Pd(0, 6, 0, 0) };
            box.CheckedChanged += delegate { SetFlag(key, box.Checked); };
            return box;
        }

        void ToolsPage(FlowLayoutPanel flow, int width)
        {
            FlowLayoutPanel card = Theme.Card(flow, Lang.T("tools.title"), width);
            FlowLayoutPanel grid = new FlowLayoutPanel { Width = width - Ui.S(40), AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, WrapContents = true,
                                                         MaximumSize = new Size(width - Ui.S(40), 0), BackColor = Theme.Surface, Tag = "flex" };
            string qa = Rules.Profiles()[0];
            // name, what it does (Traditional Chinese, then English), and the toolkit command behind it; the command stays in
            // the details log only
            string[][] commands = {
                new[] { "查看目前狀態", "目前使用的設定檔、進行中的更新與最近一次測試結果", "Current status", "Profiles in use, the open update and the last test result", "status" },
                new[] { "下一步要做什麼", "進行中的更新還差哪一步", "What to do next", "The step the open update is waiting for", "next" },
                new[] { "偵測電腦硬體", "顯示卡、記憶體、螢幕，以及建議的畫質等級", "Detect the hardware", "Graphics card, memory, display and the suggested quality tier", "hardware" },
                new[] { "檢查遊戲顯示設定", "幀率上限、垂直同步等是否適合這台電腦", "Check display settings", "Whether the frame cap, VSync and so on suit this PC", "settings-check --profile \"" + qa + "\"" },
                new[] { "檢查 SKSE 外掛相容性", "預先找出遊戲啟動時會被拒絕載入的外掛", "Check SKSE plugins", "Plugins the game would refuse to load, found before it starts", "skse-scan --profile \"" + qa + "\"" },
                new[] { "檢查 Nexus 模組更新", "列出 Nexus 上有新版本的模組（含停用中的）", "Nexus updates", "Mods with a newer file on Nexus (disabled ones too)", "nexus-check --profile \"" + qa + "\" --newer-only" },
                new[] { "檢查 GitHub 模組更新", "列出 GitHub 上有新版本的模組", "GitHub updates", "Mods with a newer release on GitHub", "github-check --profile \"" + qa + "\"" },
                new[] { "檢查外掛載入順序", "找出缺少前置或順序錯誤的外掛檔", "Check plugin order", "Plugins with missing or later-loading masters", "plugins-check --profile \"" + qa + "\"" },
                new[] { "檢查繁體中文翻譯", "找出仍是英文、簡體字或大陸用語的文字", "Check Traditional Chinese", "Text still in English, Simplified characters or Mainland terms", "zhtw-check --profile \"" + qa + "\"" },
                new[] { "開啟待下載的模組頁面", "在瀏覽器開啟更新還需要你按下載的 Nexus 頁面", "Open pending downloads", "Opens the Nexus pages the update still needs you to download", "open-downloads" },
                new[] { "備份自製與翻譯模組", "把本機自製模組與翻譯模組備份到備份資料夾", "Back up own mods", "Copies local and translation mods to the backup folder", "backup-local --apply" },
                new[] { "檢查備份是否完整", "逐一核對備份檔案沒有損壞或缺少", "Verify the backup", "Checks every backed-up file is present and intact", "backup-local --verify" } };
            foreach (string[] c in commands)
            {
                string title = Lang.English ? c[2] : c[0], args = c[4];
                Button b = Theme.Secondary(title + "\n" + (Lang.English ? c[3] : c[1]));
                b.AutoSize = false; b.Size = Ui.Sz(300, 62); b.TextAlign = ContentAlignment.MiddleLeft; b.Margin = Ui.Pd(0, 0, 10, 10);
                b.Click += delegate { ShowLog(); Log("▶ " + title); RunModops(args, null); };
                grid.Controls.Add(b);
            }
            card.Controls.Add(grid);

            FlowLayoutPanel custom = Theme.Card(flow, Lang.T("tools.custom"), width);
            FlowLayoutPanel row = Theme.Row();
            TextBox box = new TextBox { Width = Math.Min(Ui.S(560), width - Ui.S(200)), Tag = "flex" };
            Button run = Theme.Primary(Lang.T("tools.run"));
            run.Click += delegate { if (box.Text.Trim().Length > 0) { ShowLog(); RunModops(box.Text.Trim(), null); } };
            row.Controls.Add(box); row.Controls.Add(run);
            custom.Controls.Add(row);
        }

        void QaPage(FlowLayoutPanel flow, int width)
        {
            FlowLayoutPanel card = Theme.Card(flow, Lang.T("qa.title"), width);
            card.Controls.Add(Theme.Muted(Lang.T("qa.intro"), width - Ui.S(40)));
            foreach (string step in new[] { "qa.step.1", "qa.step.2", "qa.step.3" })
            {
                card.Controls.Add(Theme.Line("●  " + Lang.T(step), Theme.Text, width - Ui.S(40)));
            }
            FlowLayoutPanel row = Theme.Row();
            Button run = Theme.Primary(Lang.T("qa.run"));
            run.Click += delegate { ShowLog(); RunFullQa(); };
            Button stop = Theme.Secondary(Lang.T("auto.stop"));
            stop.Click += delegate { StopAll(); };
            row.Controls.Add(run); row.Controls.Add(stop);
            card.Controls.Add(row);
            card.Controls.Add(Theme.Muted(Lang.T("qa.idle"), width - Ui.S(40)));
            card.Controls.Add(Theme.Line(Lang.T("qa.notcovered"), Theme.Grey, width - Ui.S(40)));
            card.Controls.Add(Theme.Muted(Lang.T("qa.needs"), width - Ui.S(40)));

            FlowLayoutPanel sync = Theme.Card(flow, Lang.T("qa.sync.title"), width);
            sync.Controls.Add(Theme.Muted(Lang.T("qa.sync.intro"), width - Ui.S(40)));
            Button syncButton = Theme.Secondary(Lang.T("qa.sync"));
            syncButton.Click += delegate { SyncFromLatestQa(); };
            sync.Controls.Add(syncButton);

            // Advanced and collapsed: the legacy single observed launch, one button and no scenario picker. It is the launcher's
            // route to a new single-launch folder, the only kind the sync judges (review 2026-09-28).
            FlowLayoutPanel legacy = Theme.Card(flow, Lang.T("qa.legacy.title"), width);
            Button toggle = Theme.Secondary(Lang.T("qa.legacy.show"));
            FlowLayoutPanel body = new FlowLayoutPanel { FlowDirection = FlowDirection.TopDown, WrapContents = false, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
                                                         BackColor = Theme.Surface, Margin = Ui.Pd(0, 8, 0, 0), Visible = false };
            body.Controls.Add(Theme.Muted(Lang.T("qa.legacy.intro"), width - Ui.S(40)));
            Button observe = Theme.Secondary(Lang.T("qa.legacy.run"));
            observe.Click += delegate { ShowLog(); RunQa(); };
            body.Controls.Add(observe);
            toggle.Click += delegate { body.Visible = !body.Visible; toggle.Text = Lang.T(body.Visible ? "qa.legacy.hide" : "qa.legacy.show"); };
            legacy.Controls.Add(toggle);
            legacy.Controls.Add(body);
        }

        // Copies the QA profile's lists to the main profile, bound to the newest standalone runtime QA run only: it must be
        // this MO2 instance's and these profiles' run (its binding file) and end PASS; a newer run without a verdict is not
        // skipped for an older one (review 2026-09-28). A run of the one-click automated checks never counts: they are not the
        // full runtime acceptance (QaSuite.SyncVerdict). profile-sync itself refuses a verdict whose lists changed since.
        void SyncFromLatestQa()
        {
            if (Occupied) { Log(Lang.T("busy")); ShowLog(); return; }
            string[] prof = Rules.Profiles();
            Settings s = Settings.Load();
            string root = Path.Combine(Places.Evidence, "qa");
            string[] runs = Directory.Exists(root) ? Directory.GetDirectories(root) : new string[0];
            Array.Sort(runs, StringComparer.Ordinal);
            string latest = runs.Length > 0 ? runs[runs.Length - 1] : null;
            if (latest != null && QaSuite.IsSuite(latest)) { Log(Lang.T("qa.suitenosync")); ShowLog(); return; }
            string verdict = latest == null ? null : QaSuite.SyncVerdict(latest);
            Dictionary<string, object> binding = latest == null ? null : Json.ReadObject(Path.Combine(latest, QaBinding));
            bool bound = QaObserved.Bound(binding, s.Mo2Root, prof[0], prof[1]);
            if (!bound || verdict == null) { Log(Lang.T("qa.nopass")); ShowLog(); return; }
            ShowLog();
            // the root that was checked goes on the command line, so a settings change meanwhile cannot redirect it
            RunModops("--mo2 " + Quote(Json.Str(binding, "mo2_root")) + " profile-sync --from \"" + prof[0] + "\" --to \"" + prof[1] + "\" --verdict \"" + verdict + "\" --apply", null);
        }

        // One command-line argument in quotes; trailing backslashes are doubled so they cannot escape the closing quote (the root
        // folder of a drive ends with one).
        static string Quote(string value)
        {
            return CommandLine.Quote(value);
        }

        delegate void Detector(TextBox box);

        TextBox PathRow(FlowLayoutPanel card, int width, string label, string value, Detector detect)
        {
            card.Controls.Add(new Label { Text = label, AutoSize = true, ForeColor = Theme.Text, Margin = Ui.Pd(0, 8, 0, 2) });
            FlowLayoutPanel row = Theme.Row();
            row.Margin = Padding.Empty;
            TextBox box = new TextBox { Text = value ?? "", Width = width - Ui.S(260), Tag = "flex" };
            Button browse = Theme.Secondary(Lang.T("settings.browse"));
            browse.Click += delegate
            {
                using (FolderBrowserDialog d = new FolderBrowserDialog { SelectedPath = box.Text }) { if (d.ShowDialog(this) == DialogResult.OK) { box.Text = d.SelectedPath; } }
            };
            row.Controls.Add(box); row.Controls.Add(browse);
            if (detect != null)
            {
                Button det = Theme.Secondary(Lang.T("settings.detect"));
                det.Click += delegate { detect(box); };
                row.Controls.Add(det);
            }
            card.Controls.Add(row);
            return box;
        }

        void SettingsPage(FlowLayoutPanel flow, int width)
        {
            Settings s = Settings.Load();
            FlowLayoutPanel paths = Theme.Card(flow, Lang.T("settings.paths"), width);
            if (s.Invalid) { paths.Controls.Add(Theme.Line(Lang.T("settings.invalid") + Places.SettingsFile, Theme.Bad, width - Ui.S(40))); }
            TextBox mo2 = PathRow(paths, width, Lang.T("settings.mo2"), s.Mo2Root, delegate(TextBox box)
            {
                List<string> found = Settings.DetectMo2();
                if (found.Count > 0) { box.Text = found[0]; Log(string.Join(Environment.NewLine, found)); } else { Log(Lang.T("check.mo2") + "：" + Lang.T("notfound")); ShowLog(); }
            });
            TextBox game = PathRow(paths, width, Lang.T("settings.game"), s.GameData, delegate(TextBox box)
            {
                string d = Settings.DetectGameData(mo2.Text);
                if (d != null) { box.Text = d; } else { Log(Lang.T("check.game") + "：" + Lang.T("notfound")); ShowLog(); }
            });
            TextBox backup = PathRow(paths, width, Lang.T("settings.backup"), s.BackupDir.Length > 0 ? s.BackupDir : Settings.DefaultBackup(), null);
            // The xor 1.2 sidecar: its folder (a models folder with a model and a vision projector) and its loopback URL (empty = the client's default).
            TextBox systemOne = PathRow(paths, width, Lang.T("settings.system_one"), s.SystemOneDir, null);
            paths.Controls.Add(new Label { Text = Lang.T("settings.system_one_url"), AutoSize = true, ForeColor = Theme.Text, MaximumSize = new Size(width - Ui.S(40), 0), Margin = Ui.Pd(0, 8, 0, 2) });
            TextBox systemOneUrl = new TextBox { Text = s.SystemOneUrl ?? "", Width = width - Ui.S(260), Tag = "flex" };
            paths.Controls.Add(systemOneUrl);
            // The dedicated MO2 instance of the observed launch. The mark button acts on the SAVED value, because tools/modops.py reads the saved file.
            TextBox dedicated = PathRow(paths, width, Lang.T("ap.dedicated.root"), s.AutopilotMo2Root, null);
            string saved = s.AutopilotMo2Root;
            string markState = saved.Length == 0 || !Path.IsPathRooted(saved) ? "" : Settings.HoldsPendingMarker(saved) ? "ap.dedicated.state.pending" :
                File.Exists(DedicatedMark.MarkerPath(saved)) ? "ap.dedicated.state.marked" : "ap.dedicated.state.unmarked";
            FlowLayoutPanel markRow = Theme.Row();
            Button markButton = Theme.Secondary(Lang.T("ap.dedicated.mark"));
            markButton.Enabled = markState == "ap.dedicated.state.unmarked" && !s.Invalid && !Occupied;
            markButton.Click += delegate { MarkDedicated(); };
            markRow.Controls.Add(markButton);
            if (markState.Length > 0) { markRow.Controls.Add(new Label { Text = Lang.T(markState), AutoSize = true, ForeColor = Theme.Text, Margin = Ui.Pd(8, 6, 0, 0) }); }
            paths.Controls.Add(markRow);

            FlowLayoutPanel profiles = Theme.Card(flow, Lang.T("settings.profiles"), width);
            string[] prof = Rules.Profiles();
            ComboBox qa = new ComboBox { Width = Ui.S(420), DropDownStyle = ComboBoxStyle.DropDownList };
            ComboBox formal = new ComboBox { Width = Ui.S(420), DropDownStyle = ComboBoxStyle.DropDownList };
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
            profiles.Controls.Add(new Label { Text = Lang.T("settings.formal"), AutoSize = true, ForeColor = Theme.Text, Margin = Ui.Pd(0, 4, 0, 2) });
            profiles.Controls.Add(formal);
            profiles.Controls.Add(new Label { Text = Lang.T("settings.qa"), AutoSize = true, ForeColor = Theme.Text, Margin = Ui.Pd(0, 10, 0, 2) });
            profiles.Controls.Add(qa);
            FlowLayoutPanel profileRow = Theme.Row();
            Button makeQa = Theme.Secondary(Lang.T("qa.create"));
            makeQa.Enabled = editable;
            makeQa.Click += delegate
            {
                string main = formal.SelectedItem as string;
                if (main == null) { Log(Lang.T("settings.needprofiles")); ShowLog(); return; }
                if (Occupied) { Log(Lang.T("busy")); ShowLog(); return; }  // never copy a profile a command is rewriting
                try
                {
                    string made = Settings.CreateQaProfile(mo2.Text, main);
                    Rules.SetProfiles(made, main);
                    Log(Lang.F("qa.created", made, main));
                    ShowPage("settings");
                }
                catch (Exception ex) { Log(ex.Message); ShowLog(); }
            };
            Button baseline = Theme.Secondary(Lang.T("settings.baseline"));
            baseline.Click += delegate { ShowLog(); RunModops("formal-baseline --out \"" + Places.Baseline + "\"", delegate { ShowPage("settings"); }); };
            profileRow.Controls.Add(makeQa); profileRow.Controls.Add(baseline);
            profiles.Controls.Add(profileRow);
            profiles.Controls.Add(Theme.Muted(Lang.T("settings.profiles.note"), width - Ui.S(40)));

            FlowLayoutPanel other = Theme.Card(flow, Lang.T("settings.other"), width);
            other.Controls.Add(new Label { Text = Lang.T("settings.nexus"), AutoSize = true, ForeColor = Theme.Text, MaximumSize = new Size(width - Ui.S(40), 0), Margin = Ui.Pd(0, 4, 0, 2) });
            TextBox nexus = new TextBox { Width = Ui.S(420), UseSystemPasswordChar = true };
            object blob;
            if (state.TryGetValue("nexus_key_dpapi", out blob) && blob != null) { nexus.Text = "********"; }
            other.Controls.Add(nexus);
            if (LauncherState.Mo2HasNexusKey()) { other.Controls.Add(Theme.Muted(Lang.T("nexus.mo2"), width - Ui.S(40))); }

            FlowLayoutPanel actions = Theme.Row();
            Button save = Theme.Primary(Lang.T("settings.save"));
            save.Click += delegate
            {
                if (mo2.Text.Length > 0 && !Settings.IsMo2(mo2.Text)) { Log(Lang.T("settings.mo2bad")); ShowLog(); return; }
                // The URL field goes to SystemOneUrl.FromField with its raw text and no trim of its own: blank means the client's default, anything else must pass
                // the loopback rule of tools/system_one_client.py (SystemOneUrl mirrors it, white space around the URL included) or it is refused and nothing is
                // saved. The Python client stays authoritative: it applies its own rule at every run and refuses what it does not accept.
                string normalizedUrl = SystemOneUrl.FromField(systemOneUrl.Text);
                if (normalizedUrl == null) { Log(Lang.T("settings.system_one_url.bad")); ShowLog(); return; }
                s.Mo2Root = mo2.Text.Trim(); s.GameData = game.Text.Trim(); s.BackupDir = backup.Text.Trim(); s.SystemOneDir = systemOne.Text.Trim(); s.SystemOneUrl = normalizedUrl; s.AutopilotMo2Root = dedicated.Text.Trim();
                try { s.Save(Occupied); }
                catch (InvalidOperationException ex)
                {
                    Log(Lang.T(ex.Message == "PENDING_MARKER" ? "ap.dedicated.root.pending" : ex.Message == "BUSY" ? "ap.dedicated.root.busy" : "ap.dedicated.root.bad") + " (" + ex.Message + ")");
                    ShowLog();
                    return;
                }
                if (editable && qa.SelectedItem != null && formal.SelectedItem != null)
                {
                    if ((string)qa.SelectedItem == (string)formal.SelectedItem) { Log(Lang.T("settings.needprofiles")); ShowLog(); return; }
                    Rules.SetProfiles((string)qa.SelectedItem, (string)formal.SelectedItem);
                }
                if (nexus.Text.Length > 0 && nexus.Text != "********") { SetFlag("nexus_key_dpapi", LauncherState.Protect(nexus.Text.Trim())); }
                Log(Lang.T("settings.saved") + Places.SettingsFile);
                SetState(Lang.T("settings.saved") + Places.SettingsFile);
                ShowPage("settings");
            };
            actions.Controls.Add(save);
            flow.Controls.Add(actions);
            flow.Controls.Add(Theme.Muted(Places.DevMode ? Lang.F("settings.devmode", Places.Root) : Lang.F("settings.packaged", Places.Root ?? ""), width));
        }
    }
}
