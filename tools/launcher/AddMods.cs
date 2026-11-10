using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace DragonBreak
{
    // This is the only owner-facing 'Add mods' dialog. No work starts on open.
    internal sealed class AddModsDialog : Form
    {
        private readonly string root;
        private readonly LauncherSettings settings;
        private readonly TextBox urls = new TextBox();
        private readonly DataGridView grid = new DataGridView();
        private readonly FlatButton check = new FlatButton();
        private readonly FlatButton install = new FlatButton();
        private readonly FlatButton cancel = new FlatButton();
        private readonly Label state = new Label();
        private bool busy;
        internal bool Applied { get; private set; }

        internal AddModsDialog(string root, LauncherSettings settings)
        {
            this.root = root;
            this.settings = settings;
            bool chinese = settings.Language == "zh";
            Text = chinese ? "加入模組 · 龍破工坊" : "Add mods · Dragon Break Workshop";
            BackColor = Look.Background;
            ForeColor = Look.Text;
            Font = Look.Body(settings.Language, 10);
            Size = new Size(1000, 680);
            MinimumSize = new Size(830, 540);
            StartPosition = FormStartPosition.CenterParent;
            AutoScaleMode = AutoScaleMode.Dpi;
            AutoScaleDimensions = new SizeF(96, 96);
            var top = new Panel {Dock = DockStyle.Top, Height = 190, BackColor = Look.Background,
                                 Padding = new Padding(24, 17, 24, 7)};
            var hint = new Label {
                Dock = DockStyle.Top, Height = 42, ForeColor = Look.Muted,
                Text = chinese ? "貼上 Nexus Skyrim SE 或 GitHub 網址，每行一筆；網站下載仍由你手動點擊。"
                               : "Paste one Nexus Skyrim SE or GitHub URL per line. Nexus download clicks are manual."
            };
            urls.Multiline = true; urls.ScrollBars = ScrollBars.Vertical;
            urls.AcceptsReturn = true; urls.AcceptsTab = false;
            urls.AllowDrop = true; urls.Dock = DockStyle.Fill;
            urls.BackColor = Look.Surface; urls.ForeColor = Look.Text;
            urls.BorderStyle = BorderStyle.FixedSingle;
            urls.AccessibleName = chinese ? "模組網址，每行一個" : "Mod URLs, one per line";
            urls.DragEnter += (s, e) => {
                if (e.Data.GetDataPresent(DataFormats.Text) ||
                    e.Data.GetDataPresent(DataFormats.UnicodeText))
                    e.Effect = DragDropEffects.Copy;
            };
            urls.DragDrop += (s, e) => {
                string text = Convert.ToString(e.Data.GetData(DataFormats.UnicodeText) ??
                                               e.Data.GetData(DataFormats.Text));
                if (!String.IsNullOrWhiteSpace(text))
                    urls.AppendText((urls.TextLength > 0 ? Environment.NewLine : "") + text);
            };
            top.Controls.Add(urls); top.Controls.Add(hint);
            grid.Dock = DockStyle.Fill; grid.BackgroundColor = Look.Surface;
            grid.BorderStyle = BorderStyle.None;
            grid.EnableHeadersVisualStyles = false;
            grid.ColumnHeadersDefaultCellStyle.BackColor = Look.Line;
            grid.ColumnHeadersDefaultCellStyle.ForeColor = Look.Text;
            grid.DefaultCellStyle.BackColor = Look.Surface;
            grid.DefaultCellStyle.ForeColor = Look.Text;
            grid.DefaultCellStyle.SelectionBackColor = Look.Line;
            grid.DefaultCellStyle.SelectionForeColor = Look.Text;
            grid.RowHeadersVisible = false; grid.AllowUserToAddRows = false;
            grid.AllowUserToDeleteRows = false; grid.AutoSizeRowsMode =
                DataGridViewAutoSizeRowsMode.DisplayedCellsExceptHeaders;
            grid.MultiSelect = false; grid.SelectionMode = DataGridViewSelectionMode.FullRowSelect;
            grid.Columns.Add(new DataGridViewCheckBoxColumn {
                Name = "take", HeaderText = chinese ? "加入" : "Add", Width = 65
            });
            grid.Columns.Add(new DataGridViewTextBoxColumn {
                Name = "mod", HeaderText = chinese ? "模組" : "Mod", Width = 255, ReadOnly = true
            });
            grid.Columns.Add(new DataGridViewTextBoxColumn {
                Name = "verdict", HeaderText = chinese ? "判定" : "Verdict",
                Width = 145, ReadOnly = true
            });
            grid.Columns.Add(new DataGridViewTextBoxColumn {
                Name = "reasons", HeaderText = chinese ? "原因" : "Reasons",
                AutoSizeMode = DataGridViewAutoSizeColumnMode.Fill, ReadOnly = true
            });
            grid.CurrentCellDirtyStateChanged += (s, e) => {
                if (grid.IsCurrentCellDirty) grid.CommitEdit(DataGridViewDataErrorContexts.Commit);
            };
            var bottom = new Panel {Dock = DockStyle.Bottom, Height = 94, BackColor = Look.Background};
            state.Location = new Point(24, 5); state.Size = new Size(900, 27);
            state.ForeColor = Look.Muted;
            state.Text = chinese ? "先按「檢查」；只有 ACCEPT 預設勾選。" :
                                   "Check first; only ACCEPT rows start selected.";
            check.Text = chinese ? "檢查" : "Check"; check.Size = new Size(156, 43);
            install.Text = chinese ? "加入並安裝" : "Add and install";
            install.Size = new Size(180, 43); install.Primary = true; install.Enabled = false;
            cancel.Text = chinese ? "取消" : "Cancel"; cancel.Size = new Size(118, 43);
            bottom.Controls.Add(state); bottom.Controls.Add(check);
            bottom.Controls.Add(install); bottom.Controls.Add(cancel);
            bottom.Resize += (s, e) => {
                cancel.Location = new Point(bottom.Width - 142, 43);
                install.Location = new Point(bottom.Width - 332, 43);
                check.Location = new Point(bottom.Width - 498, 43);
                state.Width = bottom.Width - 48;
            };
            check.Click += (s, e) => Execute(false);
            install.Click += (s, e) => Execute(true);
            cancel.Click += (s, e) => Close();
            Controls.Add(grid); Controls.Add(bottom); Controls.Add(top);
            AcceptButton = check;
            CancelButton = cancel;
        }

        private List<string> InputUrls()
        {
            var result = new List<string>();
            foreach (string value in urls.Text.Split(new[] {'\n', '\r'}, StringSplitOptions.RemoveEmptyEntries))
            {
                string candidate = value.Trim();
                if (candidate.Length > 0 && !result.Contains(candidate)) result.Add(candidate);
            }
            return result;
        }
        private List<string> SelectedUrls()
        {
            var selected = new List<string>();
            foreach (DataGridViewRow row in grid.Rows)
                if (Convert.ToBoolean(row.Cells["take"].Value ?? false) && row.Tag is string)
                    selected.Add((string)row.Tag);
            return selected;
        }
        private void Execute(bool apply)
        {
            if (busy) return;
            grid.EndEdit();
            List<string> chosen = apply ? SelectedUrls() : InputUrls();
            if (chosen.Count == 0) {
                MessageBox.Show(this, settings.Language == "zh" ?
                                "請先輸入並選擇模組網址。" : "Enter and select at least one URL.");
                return;
            }
            bool review = apply && HasSelectedReview();
            busy = true; check.Enabled = false; install.Enabled = false;
            state.Text = settings.Language == "zh" ? "正在讀取公開中繼資料…" :
                                                       "Reading public metadata...";
            ThreadPool.QueueUserWorkItem(delegate {
                string error = null;
                string[] python = PythonFinder.Find();
                if (python == null) error = "Python 3 not found";
                else {
                    try {
                        var args = new StringBuilder(python[1] + "-B -u tools/modops.py add");
                        foreach (string url in chosen)
                            args.Append(" ").Append(Quote(url));
                        args.Append(" --profile ").Append(Quote(settings.Profile));
                        args.Append(" --size ").Append(settings.Size);
                        args.Append(" --mo2 ").Append(Quote(settings.Mo2Root));
                        args.Append(" --lang ").Append(settings.Language);
                        if (apply) args.Append(" --apply");
                        if (review) args.Append(" --include-review");
                        var psi = new ProcessStartInfo(python[0], args.ToString());
                        psi.WorkingDirectory = root; psi.UseShellExecute = false;
                        psi.CreateNoWindow = true; psi.RedirectStandardOutput = true;
                        psi.RedirectStandardError = true;
                        using (Process proc = Process.Start(psi)) {
                            Task<string> stdout = proc.StandardOutput.ReadToEndAsync();
                            Task<string> stderr = proc.StandardError.ReadToEndAsync();
                            if (!proc.WaitForExit(90000)) {
                                proc.Kill(); proc.WaitForExit(5000);
                                error = "Metadata check exceeded 90 seconds";
                            }
                            else if (proc.ExitCode != 0)
                                error = stderr.Result + stdout.Result;
                        }
                    } catch (Exception ex) { error = ex.Message; }
                }
                string finalError = error;
                if (IsHandleCreated && !IsDisposed)
                    BeginInvoke((Action)(() => Complete(finalError, apply)));
            });
        }

        private static string Quote(string value)
        {
            return "\"" + value.Replace("\"", "\\\"") + "\"";
        }
        private bool HasSelectedReview()
        {
            foreach (DataGridViewRow row in grid.Rows) {
                if (Convert.ToBoolean(row.Cells["take"].Value ?? false) &&
                    Convert.ToString(row.Cells["verdict"].Tag) == "REVIEW")
                    return true;
            }
            return false;
        }

        private void Complete(string error, bool apply)
        {
            busy = false; check.Enabled = true;
            if (error != null) {
                state.Text = "ERROR: " + error;
                return;
            }
            if (apply) {
                Applied = true; DialogResult = DialogResult.OK; Close(); return;
            }
            grid.Rows.Clear();
            try {
                string path = Path.Combine(settings.Mo2Root, "profiles",
                                           settings.Profile, "modops-add-report.json");
                var report = JsonStore.Read(path);
                object raw;
                if (!report.TryGetValue("screened", out raw)) throw new InvalidDataException("No report rows");
                var items = raw as object[];
                if (items == null) throw new InvalidDataException("Unexpected screening report");
                foreach (object item in items) {
                    var data = item as Dictionary<string, object>;
                    if (data == null) continue;
                    string verdict = Convert.ToString(data["verdict"]);
                    string name = Convert.ToString(data["name"]);
                    string url = Convert.ToString(data["url"]);
                    var reasons = data["reasons"] as object[];
                    string why = reasons == null ? "" : String.Join("; ", Array.ConvertAll(
                        reasons, value => Convert.ToString(value)));
                    bool permitted = verdict == "ACCEPT" || verdict == "REVIEW";
                    int index = grid.Rows.Add(verdict == "ACCEPT", name, verdict, why);
                    DataGridViewRow row = grid.Rows[index];
                    row.Tag = url;
                    row.Cells["verdict"].Tag = verdict;
                    row.Cells["take"].ReadOnly = !permitted;
                    Color color = verdict == "ACCEPT" ? Look.Success :
                                  verdict == "REVIEW" ? Look.Brass : Look.Failure;
                    row.Cells["verdict"].Style.ForeColor = color;
                    if (!permitted) row.Cells["take"].Style.BackColor = Look.Line;
                }
                install.Enabled = grid.Rows.Count > 0;
                state.Text = settings.Language == "zh" ?
                    "ACCEPT 已預選；可勾選 REVIEW 後加入。拒絕項無法選擇。" :
                    "ACCEPT selected; REVIEW optional. Rejected rows cannot be selected.";
            } catch (Exception ex) {
                state.Text = "ERROR: " + ex.Message;
            }
        }
    }
}
