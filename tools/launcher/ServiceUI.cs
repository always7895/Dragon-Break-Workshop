using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Threading;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Windows.Forms;

namespace DragonBreak {
    internal sealed partial class SettingsDialog {
        private readonly CheckBox startup = new CheckBox();
        private bool originalStartup;
        private bool startupMismatch;
        private void InitStartupCheck(TableLayoutPanel grid) {
            originalStartup = initial.ServiceAutostart;
            startup.Checked = originalStartup; // default ON even when task is missing
            startup.Enabled = true;
            startup.Text = L.Get("signInService", lang);
            startup.AccessibleName = L.Get("signInService", lang);
            startup.ForeColor = Look.Text; startup.BackColor = Look.Background;
            startup.Dock = DockStyle.Fill; startup.TabIndex = 7;
            grid.Controls.Add(startup, 1, 7); grid.SetColumnSpan(startup, 2);
            if (!originalStartup) return; // explicit opt-out is never queried/registered
            Shown += (sender, e) => {
                string exe = Application.ExecutablePath;
                ThreadPool.QueueUserWorkItem(delegate {
                    StartupTask.Inspection inspected = StartupTask.InspectDetail(
                        StartupTask.Run, exe, StartupTask.CurrentUser);
                    try {
                        BeginInvoke(new Action(delegate {
                            if (IsDisposed) return;
                            startupMismatch = inspected.State ==
                                StartupTask.TaskState.Missing ||
                                inspected.State == StartupTask.TaskState.Mismatch;
                            if (inspected.State == StartupTask.TaskState.Unknown) {
                                StartupTask.LastProblem = inspected.Problem;
                                startup.Text = L.Get("signInService", lang) +
                                    " (排程狀態未知: " + inspected.Problem + ")";
                            } else {
                                startup.Text = L.Get("signInService", lang) +
                                    (startupMismatch ? " (等待自動重新註冊)" : "");
                            }
                        }));
                    } catch (InvalidOperationException) { }
                });
            };
        }
        private bool ApplyStartupPreference() {
            if (!startupMismatch && startup.Checked == originalStartup)
                return true;
            try {
                StartupTask.Set(startup.Checked, Application.ExecutablePath, StartupTask.Run);
                StartupTask.LastProblem = "";
            } catch (Exception ex) {
                StartupTask.LastProblem = ex.Message;
                startup.Text = L.Get("signInService", lang) +
                    " (排程失敗: " + ex.Message + ")";
                return false;
            }
            return true;
        }
    }

    internal sealed partial class LauncherForm {
        private void ConfigureVerificationToggle(Panel actions) {
            serviceToggle.Location = new Point(760, 16);
            serviceToggle.Size = new Size(198, 36);
            serviceToggle.TabIndex = 4; actions.Controls.Add(serviceToggle);
            serviceToggle.Click += (sender, e) => {
                if (service == null || previewing) return;
                try { if (service.Enabled) service.Disable(); else service.Enable(); }
                catch (Exception ex) {
                    MessageBox.Show(this, ex.Message, "Dragon Break Workshop");
                }
                ServiceChanged();
            };
        }
        private void RefreshToggleLabel() {
            serviceToggle.Text = L.Get(service != null && service.Enabled ?
                "stopVerify" : "autoVerify", settings.Language);
            serviceToggle.AccessibleName = serviceToggle.Text;
            serviceToggle.Enabled = !previewing && service != null;
        }
        internal void ServiceChanged() {
            if (previewing || service == null || IsDisposed) return;
            RefreshToggleLabel();
            if (child == null) {
                bool available = !service.Running && !searchingPython && sizeStateError == null;
                start.Enabled = available; addMods.Enabled = available;
                if (sizeStateError != null) SetStatus("INVALID modops-size.json — Start/Add disabled");
                else if (!String.IsNullOrWhiteSpace(StartupTask.LastProblem))
                    SetStatus("自動啟動排程狀態未知: " + StartupTask.LastProblem);
                else if (service.Running || service.Enabled) SetStatus(service.Status);
                else SetStatus(L.Get("ready", settings.Language));
            }
        }
        internal bool RequestManualExit() {
            if (searchingPython && child == null) return false;
            if (child == null) return true;
            if (MessageBox.Show(this, L.Get("askClose", settings.Language),
                    L.Get("warning", settings.Language), MessageBoxButtons.YesNo,
                    MessageBoxIcon.Warning) != DialogResult.Yes) return false;
            allowClosingAfterManualStop = true; closeAfterStop = true;
            StopRun(false); return true;
        }
        private void OpenSettings() {
            if (child != null) return;
            using (var dialog = new SettingsDialog(settings, root))
                if (dialog.ShowDialog(this) == DialogResult.OK) {
                    try {
                        dialog.Result.Save(root, LauncherSettings.UserFile);
                        settings = dialog.Result;
                        UpdateLabels(); ServiceChanged();
                        if (service == null) SetStatus(L.Get("ready", settings.Language));
                    } catch (Exception ex) {
                        MessageBox.Show(this, ex.Message, "Dragon Break Workshop");
                    }
                }
        }
        private void OpenAddMods() {
            if (sizeStateError != null || child != null || searchingPython ||
                (service != null && service.Running)) return;
            if (settings.Size == 0) {
                MessageBox.Show(this, "Smoke test uses a fixed mod list. Select a regular size to add mods.", "Dragon Break Workshop");
                return;
            }
            using (var dialog = new AddModsDialog(root, settings)) {
                if (dialog.ShowDialog(this) == DialogResult.OK && dialog.Applied)
                    StartRun();
            }
        }
        internal string RollbackWarningText() {
            return L.Get("rollback", settings.Language) + "\n" + SnapshotHint();
        }
        private string SnapshotHint() {
            if (!String.IsNullOrWhiteSpace(lastSnapshot)) return lastSnapshot;
            if (!String.IsNullOrWhiteSpace(settings.BackupDir)) {
                try {
                    var paths = Directory.GetDirectories(settings.BackupDir, "snapshot-*");
                    Array.Sort(paths, StringComparer.OrdinalIgnoreCase);
                    if (paths.Length > 0) return paths[paths.Length - 1];
                } catch (IOException) { }
                catch (UnauthorizedAccessException) { }
            }
            return logPath ?? "(see the [snapshot] line of the run log)";
        }
        private void StopRun(bool confirm) {
            if (child == null || stopping) return;
            if (confirm && MessageBox.Show(this, L.Get("askStop", settings.Language),
                    L.Get("warning", settings.Language), MessageBoxButtons.YesNo,
                    MessageBoxIcon.Warning) != DialogResult.Yes) return;
            stopping = true; start.Enabled = false; Process current = child;
            ThreadPool.QueueUserWorkItem(delegate {
                try { if (!current.HasExited) forcedKill = true; }
                catch (InvalidOperationException) { }
                bool exited = GoStop.StopTree(current);
                if (!exited) PostUi(() => {
                    stopping = false; start.Enabled = true; closeAfterStop = false;
                    MessageBox.Show(this, L.Get("killFail", settings.Language), "Dragon Break Workshop");
                });
            });
        }
        private void OnClosingRun(object sender, FormClosingEventArgs e) {
            if (e.CloseReason == CloseReason.WindowsShutDown) {
                // QueryEndSession may be cancelled. Wait for WM_ENDSESSION(TRUE)
                // on the hidden activation window before recording shutdown.
                return;
            }
            if (e.CloseReason == CloseReason.TaskManagerClosing) {
                if (service != null) service.NoteTaskManagerClose();
                return;
            }
            if (HideForVerification(e)) return;
            if (child == null) return;
            e.Cancel = true;
            if (stopping) { closeAfterStop = true; return; }
            if (MessageBox.Show(this, L.Get("askClose", settings.Language),
                    L.Get("warning", settings.Language), MessageBoxButtons.YesNo,
                    MessageBoxIcon.Warning) != DialogResult.Yes) return;
            closeAfterStop = true; StopRun(false);
        }
        private bool HideForVerification(FormClosingEventArgs e) {
            if (e.CloseReason == CloseReason.WindowsShutDown) {
                // A query is not a committed Windows shutdown.
                return false;
            }
            if (e.CloseReason == CloseReason.TaskManagerClosing) {
                if (service != null) service.NoteTaskManagerClose();
                return false;
            }
            if ((hideOnClose || (service != null && service.Enabled)) &&
                    !allowClosingAfterManualStop) {
                e.Cancel = true; Hide(); ShowInTaskbar = false; return true;
            }
            return false;
        }
    }

    internal static class ServicePreview {
        // A 144-DPI preview is produced by scaling the existing deterministic
        // 96-DPI composition; no service is started to render it.
        internal static int RenderDpi(string[] args) {
            if (args.Length < 4 || args[0] != "--render") return 2;
            int dpi = 0; string log = null;
            for (int i = 2; i + 1 < args.Length; i += 2) {
                if (args[i] == "--render-dpi" &&
                    (args[i + 1] == "96" || args[i + 1] == "144"))
                    dpi = Int32.Parse(args[i + 1]);
                else if (args[i] == "--render-log") log = args[i + 1];
                else return 2;
            }
            if (dpi != 96 && dpi != 144) return 2;
            if (dpi == 96) return Program.Render(log == null ?
                new[] { args[0], args[1] } :
                new[] { args[0], args[1], "--render-log", log });
            string temporary = Path.Combine(Path.GetTempPath(),
                "DragonBreak-preview-" + Guid.NewGuid().ToString("N") + ".png");
            try {
                int result = Program.Render(log == null ?
                    new[] { args[0], temporary } :
                    new[] { args[0], temporary, "--render-log", log });
                if (result != 0) return result;
                using (var baseImage = new Bitmap(temporary))
                using (var scaled = new Bitmap(baseImage.Width * 3 / 2,
                                               baseImage.Height * 3 / 2)) {
                    scaled.SetResolution(144, 144);
                    using (Graphics g = Graphics.FromImage(scaled)) {
                        g.InterpolationMode =
                            System.Drawing.Drawing2D.InterpolationMode.HighQualityBicubic;
                        g.DrawImage(baseImage, new Rectangle(0, 0, scaled.Width, scaled.Height));
                    }
                    scaled.Save(args[1], ImageFormat.Png);
                }
                return 0;
            } catch (Exception ex) {
                Console.Error.WriteLine("RENDER 144 DPI FAILED " + ex);
                return 1;
            } finally {
                try { if (File.Exists(temporary)) File.Delete(temporary); }
                catch (IOException) { }
            }
        }
    }
}
