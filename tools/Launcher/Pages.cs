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
                Button b = Theme.Secondary(c[0] + "\n" + (Lang.English ? c[3] : c[2]));
                b.AutoSize = false; b.Size = Ui.Sz(300, 62); b.TextAlign = ContentAlignment.MiddleLeft; b.Margin = Ui.Pd(0, 0, 10, 10);
                b.Click += delegate { ShowLog(); RunModops(args, null); };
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
            card.Controls.Add(new Label { Text = Lang.T("qa.scenarios"), AutoSize = true, Font = Theme.CardTitle, ForeColor = Theme.Text, Margin = Ui.Pd(0, 6, 0, 4) });
            CheckedListBox list = new CheckedListBox { Width = Ui.S(460), Height = Ui.S(150), CheckOnClick = true, BorderStyle = BorderStyle.FixedSingle };
            string dir = Places.Root == null ? null : Path.Combine(Places.Root, "scripts", "runtime", "scenarios");
            if (dir != null && Directory.Exists(dir))
            {
                foreach (string f in Directory.GetFiles(dir, "*.json"))
                {
                    string name = Path.GetFileName(f);
                    list.Items.Add(name, name == "continue-walk-save.json");
                }
            }
            card.Controls.Add(list);
            FlowLayoutPanel row = Theme.Row();
            Button run = Theme.Primary(Lang.T("qa.run"));
            run.Click += delegate
            {
                List<string> picked = new List<string>();
                foreach (object o in list.CheckedItems) { picked.Add(o.ToString()); }
                ShowLog();
                RunQa(picked);
            };
            row.Controls.Add(run);
            card.Controls.Add(row);
            card.Controls.Add(Theme.Muted(Lang.T("qa.needs"), width - Ui.S(40)));

            FlowLayoutPanel sync = Theme.Card(flow, Lang.T("qa.sync.title"), width);
            sync.Controls.Add(Theme.Muted(Lang.T("qa.sync.intro"), width - Ui.S(40)));
            Button syncButton = Theme.Secondary(Lang.T("qa.sync"));
            syncButton.Click += delegate { SyncFromLatestQa(); };
            sync.Controls.Add(syncButton);
        }

        // Copies the QA profile's lists to the main profile, bound to the newest standalone runtime QA launch only: it must be
        // this MO2 instance's and these profiles' launch (its binding file) and end PASS; a newer launch without a verdict is
        // not skipped for an older one (review 2026-09-28). profile-sync itself refuses a verdict whose lists changed since.
        void SyncFromLatestQa()
        {
            if (busy || autoMode) { Log(Lang.T("busy")); ShowLog(); return; }
            string[] prof = Rules.Profiles();
            Settings s = Settings.Load();
            string root = Path.Combine(Places.Evidence, "qa");
            string[] runs = Directory.Exists(root) ? Directory.GetDirectories(root) : new string[0];
            Array.Sort(runs, StringComparer.Ordinal);
            string latest = runs.Length > 0 ? runs[runs.Length - 1] : null;
            string verdict = latest == null ? null : Path.Combine(latest, "verdict.json");
            Dictionary<string, object> binding = latest == null ? null : Json.ReadObject(Path.Combine(latest, QaBinding));
            Dictionary<string, object> v = verdict == null ? null : Json.ReadObject(verdict);
            bool bound = binding != null && s.Mo2Root.Length > 0 && prof[0].Length > 0 && prof[1].Length > 0
                         && string.Equals(Json.Str(binding, "mo2_root"), Path.GetFullPath(s.Mo2Root), StringComparison.OrdinalIgnoreCase)
                         && Json.Str(binding, "qa_profile") == prof[0] && Json.Str(binding, "formal_profile") == prof[1];
            if (!bound || v == null || Json.Str(v, "status") != "PASS") { Log(Lang.T("qa.nopass")); ShowLog(); return; }
            ShowLog();
            // the root that was checked goes on the command line, so a settings change meanwhile cannot redirect it
            RunModops("--mo2 " + Quote(Json.Str(binding, "mo2_root")) + " profile-sync --from \"" + prof[0] + "\" --to \"" + prof[1] + "\" --verdict \"" + verdict + "\" --apply", null);
        }

        // One command-line argument in quotes; trailing backslashes are doubled so they cannot escape the closing quote (the root
        // folder of a drive ends with one).
        static string Quote(string value)
        {
            int n = 0;
            while (n < value.Length && value[value.Length - 1 - n] == '\\') { n++; }
            return "\"" + value + new string('\\', n) + "\"";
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
            TextBox decider = PathRow(paths, width, Lang.T("settings.decider"), s.DeciderDir, null);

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
                if (busy || autoMode) { Log(Lang.T("busy")); ShowLog(); return; }  // never copy a profile a command is rewriting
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
                s.Mo2Root = mo2.Text.Trim(); s.GameData = game.Text.Trim(); s.BackupDir = backup.Text.Trim(); s.DeciderDir = decider.Text.Trim();
                s.Save();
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
