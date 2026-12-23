using System;
using System.Diagnostics;
using System.Threading;
using System.IO;
using System.Windows.Forms;

namespace DragonBreak {
    internal sealed partial class SettingsDialog {
        private readonly CheckBox startup = new CheckBox();
        private bool originalStartup;
        private bool startupMismatch;
        private void InitStartupCheck(TableLayoutPanel grid, int row) {
            originalStartup = initial.ServiceAutostart;
            startup.Checked = originalStartup; // default ON even when task is missing
            startup.Enabled = true;
            startup.Text = L.Get("signInService", lang);
            startup.AccessibleName = L.Get("signInService", lang);
            startup.ForeColor = Theme.Text; startup.Dock = DockStyle.Fill;
            grid.Controls.Add(startup, 1, row); grid.SetColumnSpan(startup, 2);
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
        internal bool StartupChanged {
            get { return startupMismatch || startup.Checked != originalStartup; }
        }
    }

    internal sealed partial class LauncherForm {
        private readonly ToolStripMenuItem requeue = new ToolStripMenuItem();
        private void ConfigureVerificationToggle() {
            requeue.Click += (sender, e) => {
                try { service.RequeueInterrupted(); }
                catch (Exception ex) {
                    MessageBox.Show(this, ex.Message, "Dragon Break Workshop");
                }
            };
            menu.Opening += (sender, e) => {
                menu.Items.Remove(requeue); // UpdateLabels rebuilds the menu without it
                if (previewing || service == null || service.Interrupted == null) return;
                requeue.Text = settings.Language == "en" ? "Requeue interrupted run (INTERRUPTED)" :
                    "重新排隊中斷的驗證（INTERRUPTED）";
                requeue.ToolTipText = service.Interrupted;
                requeue.ForeColor = serviceToggle.ForeColor; requeue.Padding = serviceToggle.Padding;
                requeue.Enabled = serviceToggle.Enabled && service.Enabled && !service.Running;
                menu.Items.Insert(menu.Items.IndexOf(serviceToggle) + 1, requeue);
            };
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
            // Default service paths from a damaged file are a guess: never verify with them.
            // The runner keeps its startup paths, so saving good settings needs a restart.
            serviceToggle.Enabled = !previewing && service != null && settings.Problem == null &&
                service.SettingsProblem == null;
        }
        private void ShowSettingsNotice() {
            if (settings.Problem != null)
                ShowNotice(L.Get("settingsReset", settings.Language) + " " + settings.Problem);
            else if (service != null && service.SettingsProblem != null)
                ShowNotice(L.Get("settingsRestart", settings.Language));
        }
        internal void ServiceChanged() {
            if (previewing || service == null || IsDisposed) return;
            RefreshToggleLabel();
            if (child == null) {
                bool available = !service.Running && !searchingPython && sizeStateError == null;
                start.Enabled = available; addMods.Enabled = available;
                if (searchingPython) return; // the Python bootstrap owns the status line
                if (sizeStateError != null) SetStatus("INVALID modops-size.json — Start/Add disabled");
                else if (service.Running) SetStatus(service.Status);
                else if (service.Interrupted != null) SetStatus(service.Interrupted + " · " + service.Status);
                else if (outcome != null) SetStatus(outcome); // how the last manual run ended
                else if (!String.IsNullOrWhiteSpace(StartupTask.LastProblem))
                    SetStatus("自動啟動排程狀態未知: " + StartupTask.LastProblem);
                else if (service.Enabled) SetStatus(service.Status);
                else SetStatus(L.Get("ready", settings.Language));
            }
        }
        internal bool RequestManualExit() {
            if (searchingPython && child == null) return false;
            if (child == null) return true;
            if (!Confirmed("askClose", null)) return false;
            allowClosingAfterManualStop = true; closeAfterStop = true;
            StopRun(false); return true;
        }
        private void OpenSettings() {
            if (child != null) return;
            using (var dialog = new SettingsDialog(settings, root)) {
                if (dialog.ShowDialog(this) != DialogResult.OK) return;
                try { dialog.Result.Save(root, LauncherSettings.UserFile); }
                catch (Exception ex) {
                    MessageBox.Show(this, ex.Message, "Dragon Break Workshop"); return;
                }
                if (settings.Problem != null) noticeShown = false;
                settings = LauncherSettings.Load(root, LauncherSettings.UserFile); outcome = null;
                settings.ServiceAutostart = dialog.Result.ServiceAutostart; // the choice survives a failed reload
                ShowSettingsNotice(); UpdateLabels(); ServiceChanged();
                if (service == null) SetStatus(L.Get("ready", settings.Language));
                if (!dialog.StartupChanged) return;
                // Task Scheduler can take 45 s. On failure ServiceChanged shows LastProblem
                // and the next start repairs the task from the saved preference.
                options.Enabled = false; SetStatus(L.Get("saving", settings.Language));
                StartupTask.ApplyAutostartAsync(root, settings.ServiceAutostart, error => PostUi(() => {
                    options.Enabled = child == null; ServiceChanged();
                }));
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
        private void RestoreSnapshot() {
            if (child != null || searchingPython) return;
            restorePath = LatestSnapshot();
            if (restorePath == null) {
                MessageBox.Show(this, L.Get("noSnapshot", settings.Language), "Dragon Break Workshop"); return;
            }
            if (Confirmed("askRestore", restorePath)) StartRun("restore");
        }
        internal string RollbackWarningText() {
            return L.Get("rollback", settings.Language) + "\n" + SnapshotHint();
        }
        private string SnapshotHint() {
            return LatestSnapshot() ?? logPath ?? "(see the [snapshot] line of the run log)";
        }
        // The last run's snapshot, or the newest complete one in the backup folder.
        private string LatestSnapshot() {
            if (!String.IsNullOrWhiteSpace(lastSnapshot)) return lastSnapshot;
            try {
                // Same default as modops.py: ModOps-Backups beside the MO2 folder.
                string folder = !String.IsNullOrWhiteSpace(settings.BackupDir) ? settings.BackupDir :
                    Path.Combine(Path.GetDirectoryName(settings.Mo2Root.TrimEnd('\\', '/')) ?? "", "ModOps-Backups");
                if (!Directory.Exists(folder)) return null;
                string[] paths = Directory.GetDirectories(folder, "snapshot-*");
                Array.Sort(paths, StringComparer.OrdinalIgnoreCase);
                for (int i = paths.Length - 1; i >= 0; i--)
                    if (File.Exists(Path.Combine(paths[i], "manifest.json"))) return paths[i];
            } catch (IOException) { }
            catch (UnauthorizedAccessException) { }
            catch (ArgumentException) { }
            return null;
        }
        private void StopRun(bool confirm) {
            if (child == null || stopping) return;
            // The run can end while the question is open.
            if (confirm && (!Confirmed("askStop", null) || child == null || stopping)) return;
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
            if (!Confirmed("askClose", null)) return;
            if (child == null) { e.Cancel = false; return; } // the run ended while the question was open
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
            return Program.RenderPreview(args[1], log, dpi);
        }
    }
}
