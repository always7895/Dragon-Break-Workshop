// One user-started series of at most five disposable trial installs. The host owns the run across navigation and language changes.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

namespace SkyrimModOps
{
    public sealed class AutopilotPage
    {
        readonly MainForm host;
        FlowLayoutPanel page;
        Label status, live, stopText, inputError;
        TextBox downloads;
        Button start, stop, clear, refresh, cancel;
        Dictionary<string, object> policyStatus;
        bool checking;
        int generation;

        readonly string defaultDownloads;
        public AutopilotPage(MainForm host)
        {
            this.host = host;
            AutopilotRun.Session session = host.AutopilotSession;
            defaultDownloads = host.AutopilotRunning || host.HasAutopilotSeries ? (session == null ? "" : session.Downloads) : AutopilotRun.DefaultDownloads(Settings.Load().Mo2Root);
        }
        bool Visible { get { return page != null && host.IsCurrentAutopilotPage(page); } }

        public void Render(FlowLayoutPanel flow, int width)
        {
            page = flow;
            int inner = width - Ui.S(40);
            FlowLayoutPanel card = Theme.Card(flow, Lang.T("nav.autopilot"), width);
            card.Controls.Add(Theme.Muted(Lang.T("ap.intro"), inner));
            card.Controls.Add(Theme.Muted(Lang.T("ap.series.rules"), inner));
            card.Controls.Add(Theme.Muted(Lang.T("ap.series.cancel.note"), inner));
            card.Controls.Add(Theme.Muted(Lang.T("ap.target"), inner));
            AutopilotRun.Session session = host.AutopilotSession;
            string target = (host.AutopilotRunning || host.HasAutopilotSeries) && session != null ? session.Target : Settings.Load().Mo2Root;
            card.Controls.Add(Theme.Line(Lang.T("check.mo2") + ": " + target, Theme.Text, inner));
            if ((session == null || !session.Finished) && !Places.DevMode && !File.Exists(Places.Baseline))
            { card.Controls.Add(Theme.Line(Lang.T("ap.formal.prestart"), Theme.Bad, inner)); }
            card.Controls.Add(Theme.Muted(Lang.T("ap.downloads"), inner));
            downloads = new TextBox { Width = inner - Ui.S(130), ReadOnly = true, Text = defaultDownloads, Tag = "flex" };
            Button browse = Theme.Secondary(Lang.T("settings.browse"));
            browse.Enabled = !host.AutopilotRunning && !host.HasAutopilotSeries;
            browse.Click += delegate {
                if (!Visible) { return; }
                using (FolderBrowserDialog dialog = new FolderBrowserDialog { SelectedPath = downloads.Text })
                { if (dialog.ShowDialog(host) == DialogResult.OK) { downloads.Text = dialog.SelectedPath; } }
            };
            FlowLayoutPanel folder = Theme.Row(); folder.Controls.Add(downloads); folder.Controls.Add(browse); card.Controls.Add(folder);
            card.Controls.Add(Theme.Muted(Lang.T("ap.label"), inner));
            card.Controls.Add(Theme.Muted(Path.Combine(Places.Data, "autopilot"), inner));
            if (session != null)
            { card.Controls.Add(Theme.Muted(session.Label + "\n" + session.RunDir + "\n" + session.SummaryPath, inner)); }
            status = Theme.Line("", Theme.Text, inner); card.Controls.Add(status);
            inputError = Theme.Line("", Theme.Bad, inner); card.Controls.Add(inputError);
            live = Theme.Line("", Theme.Text, inner); card.Controls.Add(live);
            stopText = Theme.Line("", Theme.Text, inner); card.Controls.Add(stopText);
            FlowLayoutPanel buttons = Theme.Row();
            start = Theme.Primary(Lang.T("ap.start")); start.Enabled = false; start.Click += delegate { Start(); };
            stop = Theme.Secondary(Lang.T("ap.stop.retry")); stop.Click += delegate { if (!Visible) { return; } host.RequestAutopilotStop(); UpdateLive(); };
            cancel = Theme.Secondary(Lang.T("ap.series.cancel"));
            cancel.Click += delegate { if (!Visible) { return; } host.CancelSeries(); UpdateLive(); };
            clear = Theme.Secondary(Lang.T("ap.clear"));
            clear.Click += delegate {
                if (!Visible) { return; }
                host.RequestAutopilotStop(AutopilotRun.StopAction.Clear);
                UpdateLive();
            };
            refresh = Theme.Secondary(Lang.T("autonomy.refresh")); refresh.Click += delegate { Refresh(null); };
            Button consent = Theme.Secondary(Lang.T("nav.autonomy")); consent.Click += delegate { if (Visible) { host.ShowPage("autonomy"); } };
            buttons.Controls.Add(start); buttons.Controls.Add(stop); buttons.Controls.Add(cancel); buttons.Controls.Add(clear); buttons.Controls.Add(refresh); buttons.Controls.Add(consent);
            card.Controls.Add(buttons);
            if (host.AutopilotRecoveryAvailable)
            {
                Button recover = Theme.Secondary(Lang.T("ap.recovery"));
                recover.Click += delegate { if (Visible) { host.RequestAutopilotStop(AutopilotRun.StopAction.ForgetRecord); } };
                card.Controls.Add(recover);
            }
            if (session != null && session.Finished) { ShowResult(flow, width, session); }
            UpdateLive();
            if (!host.AutopilotRunning) { Refresh(null); }
            System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer { Interval = 1000 };
            timer.Tick += delegate {
                if (!Visible) { timer.Stop(); timer.Dispose(); return; }
                UpdateLive();
            };
            page.Disposed += delegate { timer.Stop(); timer.Dispose(); };
            host.AutopilotSeriesChanged += UpdateLive;
            page.Disposed += delegate { host.AutopilotSeriesChanged -= UpdateLive; };
            timer.Start();
        }

        void UpdateLive()
        {
            if (!Visible) { return; }
            AutopilotRun.Entry pending = AutopilotRun.PendingStop(Places.Data);
            stop.Enabled = host.AutopilotRunning || host.SeriesWaiting;
            cancel.Enabled = host.HasAutopilotSeries;
            clear.Visible = pending.Pending; clear.Enabled = !host.AutopilotRunning;
            refresh.Enabled = !checking && !host.AutopilotOccupied;
            start.Enabled = !checking && !host.AutopilotOccupied && !pending.Pending && AutopilotRun.StartAllowed(policyStatus);
            stopText.Text = host.AutopilotStopMessage + (pending.Pending ? "\n" + Lang.T("ap.pending") + "\n" + (pending.Error ?? "") : "");
            if (host.AutopilotRunning)
            {
                AutopilotRun.Session s = host.AutopilotSession;
                live.Text = host.AutopilotRecoveryAvailable || s == null ? host.AutopilotOrphanText : Lang.F("ap.running", (DateTime.UtcNow - s.StartedUtc).ToString(@"d\.hh\:mm\:ss")) +
                    (s.Orphan ? "\n" + host.AutopilotOrphanText : "");
            }
            else { live.Text = ""; }
            if (host.HasAutopilotSeries) { live.Text += "\n" + host.AutopilotSeriesText; }
        }

        void Refresh(Action<int, Dictionary<string, object>> continuation)
        {
            if (!Visible || host.AutopilotRunning || checking) { return; }
            int ticket = ++generation;
            checking = true; policyStatus = null; start.Enabled = false;
            status.Text = Lang.T("state.running");
            host.ReadAutopilotStatus(delegate(int exit, Dictionary<string, object> result) {
                if (!Visible || ticket != generation) { return; }
                checking = false; policyStatus = exit == 0 ? result : null;
                if (exit == AutopilotRun.StatusBusy) { status.Text = Lang.T("ap.status.busy"); UpdateLive(); return; }
                List<string> lines = new List<string>();
                lines.Add(AutopilotRun.StartAllowed(policyStatus) ? Lang.T("ap.reason.enabled") : Lang.T("ap.disabled"));
                Dictionary<string, object> paths = AutopilotRun.Object(policyStatus, "code_paths");
                foreach (string name in AutopilotRun.RequiredPaths)
                {
                    Dictionary<string, object> row = AutopilotRun.Object(paths, name);
                    string reason = row == null ? "STATUS_UNREADABLE" : Json.Str(row, "reason");
                    object honoured;
                    bool enabled = row != null && row.TryGetValue("honoured", out honoured) && honoured is bool && (bool)honoured;
                    lines.Add(name + ": " + Lang.T(enabled ? "autonomy.honoured" : "autonomy.not_honoured") + " (" + reason + ") — " + AutopilotRun.ReasonText(reason));
                }
                status.Text = string.Join("\n", lines.ToArray());
                UpdateLive();
                if (continuation != null) { continuation(exit, policyStatus); }
            });
        }

        void Start()
        {
            if (!Visible || host.AutopilotOccupied || checking) { return; }
            object token = host.AutopilotStartToken();
            try
            {
                // Capture once at the click, then carry the unchanged inputs through the asynchronous status check.
                string target = Settings.Load().Mo2Root;
                if (!Path.IsPathRooted(target) || !Settings.IsMo2(target)) { throw new IOException(Lang.T("settings.mo2bad")); }
                if (!Path.IsPathRooted(downloads.Text) || !Directory.Exists(downloads.Text)) { throw new IOException(Lang.T("ap.downloads.invalid")); }
                string seven = Environment.GetEnvironmentVariable("MODOPS_7Z_ROOT");
                if (string.IsNullOrEmpty(seven)) { seven = Path.Combine(Places.Data, "tools", "7zip"); }
                if (!Directory.Exists(seven)) { throw new IOException(Lang.T("ap.tools")); }
                AutopilotRun.Session s = AutopilotRun.NewSession(Places.Data, target, downloads.Text, DateTime.UtcNow);
                s.SeriesSpent = AutopilotRun.Spend.Zero;
                if (AutopilotRun.PendingStop(Places.Data).Pending) { throw new IOException(Lang.T("ap.pending")); }
                if (!AutopilotRun.Fresh(s)) { throw new IOException(Lang.F("qa.folderexists", s.RunDir)); }
                Refresh(delegate(int exit, Dictionary<string, object> result) {
                    if (!host.AutopilotTokenValid(token) || exit != 0 || !AutopilotRun.StartAllowed(result) || host.AutopilotOccupied ||
                        AutopilotRun.PendingStop(Places.Data).Pending || !AutopilotRun.Fresh(s)) { return; }
                    if (host.StartAutopilot(s)) { host.BeginSeries(token, s); host.ShowPage("autopilot"); }
                });
            }
            catch (Exception ex) { inputError.Text = Lang.T("ap.start.failed") + "\n" + ex.Message; host.Log(inputError.Text); host.ShowLog(); UpdateLive(); }
        }

        void ShowResult(FlowLayoutPanel flow, int width, AutopilotRun.Session s)
        {
            int inner = width - Ui.S(40);
            FlowLayoutPanel card = Theme.Card(flow, s.RunId, width);
            Dictionary<string, object> d = s.Outcome;
            card.Controls.Add(Theme.Line(AutopilotRun.ResultText(s), AutopilotRun.Alarm(d, s.ExitCode) ? Theme.Bad : Theme.Text, inner));
            card.Controls.Add(Theme.Line(AutopilotRun.FormalText(AutopilotRun.FormalStatus(d)), Theme.Text, inner));
            if (d != null)
            {
                card.Controls.Add(Theme.Muted(Json.Str(d, "honesty"), inner));
                card.Controls.Add(Theme.Muted(Lang.F(s.SeriesNext ? "ap.source.series" : "ap.source", d["formal_baseline_source"] ?? "null", d["run_reusable"]), inner));
                if (Json.Str(d, "code") == "AUTOPILOT_TARGET_LOCKED")
                { card.Controls.Add(Theme.Muted(Path.Combine(s.Target, "modops", "new-installs", ".install-new-modlist.lock"), inner)); }
            }
            if ((d == null || Json.Str(d, "phase") == "REFUSED") && AutopilotRun.Inspect(Path.Combine(s.RunDir, ".modops-autopilot")).Pending)
            { card.Controls.Add(Theme.Line(Lang.T("ap.marker"), Theme.Text, inner)); }
            string report = Path.Combine(s.RunDir, "REPORT.md");
            if (AutopilotRun.Inspect(report).PlainFile)
            {
                Button open = Theme.Secondary(Lang.T("ap.report"));
                open.Click += delegate { if (!Visible) { return; } try { Process.Start(new ProcessStartInfo(report) { UseShellExecute = true }); } catch (Exception ex) { host.Log(ex.Message); host.ShowLog(); } };
                card.Controls.Add(open);
            }
        }
    }
}
