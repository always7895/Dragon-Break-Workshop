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
        Button start, stop, clear, refresh, cancel, restore;
        Dictionary<string, object> policyStatus;
        bool checking;
        // True only after the user explicitly invokes the launch-recovery
        // dispatch seam. Querying SKSE staging can never set this flag.
        bool explicitRestoreDispatched;
        int generation;
        // observed launch: the checkbox, the labels it switches, the dedicated root as read at the last build or refresh, and the last dedicated-instance check
        CheckBox observed;
        Label introNote, targetNote, targetLine, seriesRules, seriesCancel, observedWhy, restoreGuidance, restoreResult, stageGuidance;
        StagingPending.Result stagingState;
        DateTime stagingCheckedUtc = DateTime.MinValue;
        string dedicatedRoot = "";
        bool? dedicatedOk;
        // the observed start, from the click until Dispatch or an abort: the auto-untick and the view are frozen, and the view follows the captured run
        bool starting;
        AutopilotRun.Session startingSession;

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
            AutopilotRun.Session session = host.AutopilotSession;
            bool running = (host.AutopilotRunning || host.HasAutopilotSeries) && session != null;
            Settings saved = Settings.Load();
            dedicatedRoot = saved.AutopilotMo2Root;
            bool observedView = running && session.ObservedLaunch;
            introNote = Theme.Muted(Lang.T(observedView ? "ap.intro.observed" : "ap.intro"), inner); card.Controls.Add(introNote);
            seriesRules = Theme.Muted(Lang.T("ap.series.rules"), inner); seriesRules.Visible = !observedView; card.Controls.Add(seriesRules);
            seriesCancel = Theme.Muted(Lang.T("ap.series.cancel.note"), inner); seriesCancel.Visible = !observedView; card.Controls.Add(seriesCancel);
            targetNote = Theme.Muted(Lang.T(observedView ? "ap.target.observed" : "ap.target"), inner); card.Controls.Add(targetNote);
            string target = running ? session.Target : saved.Mo2Root;
            targetLine = Theme.Line(Lang.T("check.mo2") + ": " + target, Theme.Text, inner); card.Controls.Add(targetLine);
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
            observed = new CheckBox { Text = Lang.T("ap.observed"), AutoSize = true, Checked = false, Enabled = false, ForeColor = Theme.Text, Margin = Ui.Pd(0, 8, 0, 0) };
            observed.CheckedChanged += delegate { if (Visible) { ApplyObservedView(); UpdateLive(); } };
            card.Controls.Add(observed);
            card.Controls.Add(Theme.Muted(Lang.T("ap.observed.idle"), inner));
            observedWhy = Theme.Line("", Theme.Bad, inner); card.Controls.Add(observedWhy);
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
            // The pending launch-restore marker: its guidance shows whenever the marker exists, whatever the last report said; Restore only for a readable marker and an idle launcher.
            restoreGuidance = Theme.Line("", Theme.Bad, inner); restoreGuidance.Visible = false; card.Controls.Add(restoreGuidance);
            restore = Theme.Secondary(Lang.T("ap.restoreinstance")); restore.Visible = false;
            restore.Click += delegate {
                if (Visible) {
                    explicitRestoreDispatched = StagingPending.DispatchExplicitLaunchRecovery(
                        delegate { host.RestoreInstance(); });
                    UpdateLive();
                }
            };
            card.Controls.Add(restore);
            restoreResult = Theme.Muted("", inner); restoreResult.Visible = false; card.Controls.Add(restoreResult);
            // The SKSE staging ledger is NOT the MO2 launch-restore marker.
            // Show receipt-bound recovery guidance, never a generic Restore button.
            stageGuidance = Theme.Line("", Theme.Bad, inner);
            stageGuidance.Visible = false; card.Controls.Add(stageGuidance);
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
            if (stagingState == null || (DateTime.UtcNow - stagingCheckedUtc).TotalSeconds >= 5)
            { stagingState = StagingPending.Query(); stagingCheckedUtc = DateTime.UtcNow; }
            bool stagingBlocked = stagingState.Blocked;
            stageGuidance.Visible = stagingBlocked;
            stageGuidance.Text = stagingBlocked ? Lang.T("ap.stage.pending") + " (" + stagingState.Reason + ")\n" + Lang.T("ap.stage.recover") : "";
            stop.Enabled = true;
            cancel.Enabled = host.HasAutopilotSeries || host.HasCarriedBudget;
            clear.Visible = pending.Pending; clear.Enabled = !host.AutopilotRunning;
            refresh.Enabled = !checking && !host.AutopilotOccupied && !starting;
            string guard = ObservedGuardNow();
            // All live controls consume the same evaluated safety interlock.
            // No independent page predicate is allowed to bypass staging.
            StagingPending.LiveState state = StagingPending.EvaluateLiveState(
                checking: checking, occupied: host.AutopilotOccupied,
                starting: starting, pendingStop: pending.Pending,
                staging: stagingState, policyStatus: policyStatus,
                newRunsBlocked: host.NewRunsBlocked, observedChecked: observed.Checked,
                guard: guard, restoreDispatched: explicitRestoreDispatched);
            observed.Checked = state.ObservedChecked;
            observed.Enabled = state.ObservedEnabled;
            observedWhy.Text = stagingBlocked ? Lang.T("ap.observed.off.STAGING_PENDING") : guard == null ? "" : Lang.T("ap.observed.off." + guard);
            start.Enabled = state.StartEnabled;
            LaunchRecovery.Marker unused;
            LaunchRecovery.MarkerKind kind = string.IsNullOrEmpty(dedicatedRoot) || !Path.IsPathRooted(dedicatedRoot) ? LaunchRecovery.MarkerKind.Absent : LaunchRecovery.ReadMarker(dedicatedRoot, out unused);
            restoreGuidance.Visible = LaunchRecovery.GuidanceVisible(kind);
            restoreGuidance.Text = (kind == LaunchRecovery.MarkerKind.Unreadable ? Lang.T("ap.restoreinstance.marker.unreadable") + "\n" : "") + AutopilotRun.Guidance("ap.guidance.pending");
            restore.Visible = LaunchRecovery.ButtonVisible(kind, host.AutopilotOccupied);
            restoreResult.Text = LaunchRecovery.WithBlock(host.RestoreResultText, host.NewRunsBlockKey);  // a later RECOVERED still shows why new runs stay blocked
            restoreResult.Visible = restoreResult.Text.Length > 0;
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
            if (!Visible || host.AutopilotRunning || checking) { if (continuation != null) { EndStart(false); } return; }
            // a refresh that is not the start's own never supersedes a start in progress (it would bump the generation and drop the start's checks); while the host is busy it only says so
            if (continuation == null && (starting || host.AutopilotOccupied)) { if (!starting) { status.Text = Lang.T("ap.status.busy"); } return; }
            int ticket = ++generation;
            checking = true; policyStatus = null; start.Enabled = false; observed.Enabled = false;
            status.Text = Lang.T("state.running");
            host.ReadAutopilotStatus(delegate(int exit, Dictionary<string, object> result) {
                if (!Visible || ticket != generation) { EndStart(false); return; }
                try
                {
                    checking = false; policyStatus = exit == 0 ? result : null;
                    // a start waiting on this status is told that it is busy, so an observed start never stays "starting"
                    if (exit == AutopilotRun.StatusBusy && continuation != null) { continuation(exit, policyStatus); }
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
                    try { dedicatedRoot = Settings.Load().AutopilotMo2Root; } catch (Exception) { }  // a settings file that cannot be read keeps the previous root; the start's own checks then refuse
                    UpdateLive();
                    if (continuation != null) { continuation(exit, policyStatus); }
                    else if (AutopilotRun.ObservedHonoured(policyStatus)) { CheckDedicated(dedicatedRoot, null); }
                }
                catch (Exception ex) { checking = false; if (!starting) { throw; } FailStart(ex); }
            });
        }

        string ObservedGuardNow()
        {
            return AutopilotRun.ObservedGuard(policyStatus, dedicatedOk, File.Exists(Places.Baseline), host.AutopilotOccupied, host.HasAutopilotSeries);
        }

        // Switches the texts and controls that differ between the series view and the single observed run.
        void ApplyObservedView()
        {
            AutopilotRun.Session session = host.AutopilotSession;
            bool running = (host.AutopilotRunning || host.HasAutopilotSeries) && session != null;
            bool view = running ? session.ObservedLaunch : starting ? startingSession.ObservedLaunch : observed.Checked;
            introNote.Text = Lang.T(view ? "ap.intro.observed" : "ap.intro");
            targetNote.Text = Lang.T(view ? "ap.target.observed" : "ap.target");
            seriesRules.Visible = !view; seriesCancel.Visible = !view;
            if (!running) { targetLine.Text = Lang.T("check.mo2") + ": " + (starting ? startingSession.Target : view ? dedicatedRoot : Settings.Load().Mo2Root); }
            start.Text = Lang.T(view ? "ap.start.observed" : "ap.start");
        }

        // The dedicated-instance check of the given dedicated root (the saved one for a refresh, the captured target for a start); null means "no usable root, or the check could not run".
        void CheckDedicated(string root, Action<bool?> continuation)
        {
            if (string.IsNullOrEmpty(root) || !Path.IsPathRooted(root) || !Settings.IsMo2(root))
            { dedicatedOk = null; UpdateLive(); if (continuation != null) { continuation(null); } return; }
            int ticket = generation;
            host.ReadDedicatedCheck(root, false, delegate(int exit, byte[] bytes) {
                if (!Visible || ticket != generation) { EndStart(false); return; }
                try
                {
                    bool? ok = exit == AutopilotRun.StatusBusy ? (bool?)null : exit == 0 && DedicatedMark.CheckPassed(bytes, root);
                    dedicatedOk = ok;
                    UpdateLive();
                    // Independent read-only stage ledger query at the last
                    // asynchronous handoff; Python still owns dispatch refusal.
                    if (StagingPending.Query().Blocked) { ok = null; }
                    if (continuation != null) { continuation(ok); }
                }
                catch (Exception ex) { if (!starting) { throw; } FailStart(ex); }
            });
        }

        void Start(string handoffSha = null)
        {
            if (!Visible || host.AutopilotOccupied || checking) { return; }
            if (host.NewRunsBlocked) { return; }
            if (starting) { return; }
            object token = host.AutopilotStartToken();
            try
            {
                // Capture once at the click, then carry the unchanged inputs through the asynchronous status check.
                bool observedRun = handoffSha == null && observed.Checked;
                Settings clicked = Settings.Load();
                AutopilotRun.Session ownerSession = handoffSha == null ? null : AutopilotRun.NewOwnerContinuation(Places.Data, handoffSha, DateTime.UtcNow);
                string target = ownerSession != null ? ownerSession.Target : observedRun ? clicked.AutopilotMo2Root : clicked.Mo2Root;
                string sourceDownloads = ownerSession == null ? downloads.Text : ownerSession.Downloads;
                if (!Path.IsPathRooted(target) || !Settings.IsMo2(target)) { throw new IOException(Lang.T("settings.mo2bad")); }
                if (!Path.IsPathRooted(sourceDownloads) || !Directory.Exists(sourceDownloads)) { throw new IOException(Lang.T("ap.downloads.invalid")); }
                if (ownerSession != null && !SavedRootIs(target)) { throw new IOException(Lang.T("ap.owner.invalid")); }
                string seven = Environment.GetEnvironmentVariable("MODOPS_7Z_ROOT");
                if (string.IsNullOrEmpty(seven)) { seven = Path.Combine(Places.Data, "tools", "7zip"); }
                if (!Directory.Exists(seven)) { throw new IOException(Lang.T("ap.tools")); }
                AutopilotRun.Session s = ownerSession ?? (observedRun ? AutopilotRun.NewObservedSession(Places.Data, target, sourceDownloads, DateTime.UtcNow) : AutopilotRun.NewSession(Places.Data, target, sourceDownloads, DateTime.UtcNow));
                if (!observedRun) { s.SeriesSpent = AutopilotRun.Spend.Zero; }
                if (AutopilotRun.PendingStop(Places.Data).Pending) { throw new IOException(Lang.T("ap.pending")); }
                if (StagingPending.Query().Blocked) { throw new IOException(Lang.T("ap.stage.pending")); }
                if (!AutopilotRun.Fresh(s)) { throw new IOException(Lang.F("qa.folderexists", s.RunDir)); }
                if (s.ObservedLaunch || s.OwnerHandoffSha256 != null) { starting = true; startingSession = s; ApplyObservedView(); }
                Refresh(delegate(int exit, Dictionary<string, object> result) {
                    if (!host.AutopilotTokenValid(token) || exit != 0 || !AutopilotRun.StartAllowed(result) || host.AutopilotOccupied ||
                        AutopilotRun.PendingStop(Places.Data).Pending || !AutopilotRun.Fresh(s)) { EndStart(false); return; }
                    if (StagingPending.Query().Blocked) { EndStart(false); return; }
                    if (s.OwnerHandoffSha256 != null)
                    {
                        CheckDedicated(s.Target, delegate(bool? ok) {
                            if (ok != true || !SavedRootIs(s.Target) || !host.AutopilotTokenValid(token) || host.NewRunsBlocked ||
                                host.AutopilotOccupied || AutopilotRun.PendingStop(Places.Data).Pending || !AutopilotRun.Fresh(s)) { EndStart(false); return; }
                            if (StagingPending.Query().Blocked) { EndStart(false); return; }
                            Dispatch(token, s);
                        });
                        return;
                    }
                    if (!s.ObservedLaunch) { Dispatch(token, s); return; }
                    // An observed run re-checks the captured dedicated instance and every enable guard here, the saved root once more, and the token once more afterwards.
                    CheckDedicated(s.Target, delegate(bool? ok) {
                        if (!host.AutopilotTokenValid(token) || host.NewRunsBlocked || AutopilotRun.PendingStop(Places.Data).Pending || !AutopilotRun.Fresh(s) ||
                            AutopilotRun.ObservedGuard(result, ok, File.Exists(Places.Baseline), host.AutopilotOccupied, host.HasAutopilotSeries) != null || !SavedRootIs(s.Target)) { EndStart(false); return; }
                        Dispatch(token, s);
                    });
                });
            }
            catch (Exception ex) { EndStart(false); inputError.Text = Lang.T("ap.start.failed") + "\n" + ex.Message; host.Log(inputError.Text); host.ShowLog(); UpdateLive(); }
        }

        // The saved dedicated root is still the folder this click captured. The CLI refuses a mismatch too (P4); this is the first line.
        static bool SavedRootIs(string target)
        {
            try
            {
                string saved = Settings.Load().AutopilotMo2Root;
                return !string.IsNullOrEmpty(saved) && Settings.Relation(saved, target) == 1;
            }
            catch (Exception) { return false; }
        }

        // An exception inside the start chain (a settings file held by another program, say) ends the start with the start-failed text instead of leaving it held.
        void FailStart(Exception ex)
        {
            host.Log(Lang.T("ap.start.failed") + "\n" + ex.Message);
            if (Visible) { inputError.Text = Lang.T("ap.start.failed") + "\n" + ex.Message; host.ShowLog(); }
            EndStart(false);
        }

        // The observed start is over, dispatched or aborted before the launch was requested: the view follows the checkbox and the guards again. An abort says so.
        void EndStart(bool dispatched)
        {
            if (!starting) { return; }
            starting = false; startingSession = null;
            if (!dispatched) { host.Log(Lang.T("ap.observed.notstarted")); }
            if (Visible) { ApplyObservedView(); UpdateLive(); }
        }

        // A series member opens its series; the single observed run never does.
        void Dispatch(object token, AutopilotRun.Session s)
        {
            bool started = host.StartAutopilot(s);
            EndStart(started);
            if (started) { if (!s.ObservedLaunch && s.OwnerHandoffSha256 == null) { host.BeginSeries(token, s); } host.ShowPage("autopilot"); }
        }

        void ShowResult(FlowLayoutPanel flow, int width, AutopilotRun.Session s)
        {
            int inner = width - Ui.S(40);
            FlowLayoutPanel card = Theme.Card(flow, s.RunId, width);
            Dictionary<string, object> d = s.Outcome;
            card.Controls.Add(Theme.Line(AutopilotRun.ResultText(s), AutopilotRun.Alarm(s) ? Theme.Bad : Theme.Text, inner));
            card.Controls.Add(Theme.Line(AutopilotRun.FormalText(AutopilotRun.FormalStatus(d)), Theme.Text, inner));
            if (d != null)
            {
                card.Controls.Add(Theme.Muted(Json.Str(d, "honesty"), inner));
                card.Controls.Add(Theme.Muted(Lang.F(s.SeriesSpent != null && !s.ObservedLaunch ? "ap.source.series" : "ap.source", d["formal_baseline_source"] ?? "null", d["run_reusable"]), inner));
                if (Json.Str(d, "code") == "AUTOPILOT_TARGET_LOCKED")
                { card.Controls.Add(Theme.Muted(Path.Combine(s.Target, "modops", "new-installs", ".install-new-modlist.lock"), inner)); }
            }
            try
            {
                AutopilotRun.Binding binding;
                string problem = AutopilotRun.ReadContinuation(Places.Data, s.Target, s.Downloads, out binding);
                if (problem == null && binding != null && binding.RunId == s.RunId)
                {
                    AutopilotRun.AcquisitionEvidence evidence = AutopilotRun.ReadAcquisitionEvidence(Places.Data, binding);
                    card.Controls.Add(Theme.Muted(Lang.T("ap.owner.guidance"), inner));
                    foreach (KeyValuePair<string, string> handoff in evidence.Handoffs)
                    {
                        card.Controls.Add(Theme.Muted(handoff.Value, inner));
                        string selected = handoff.Key;
                        Button supplied = Theme.Secondary(Lang.T("ap.owner.continue"));
                        supplied.Click += delegate { if (Visible) { Start(selected); } };
                        card.Controls.Add(supplied);
                    }
                    if (!string.IsNullOrEmpty(evidence.QuotaText)) { card.Controls.Add(Theme.Muted(evidence.QuotaText, inner)); }
                }
            }
            catch (Exception) { card.Controls.Add(Theme.Line(Lang.T("ap.owner.invalid"), Theme.Bad, inner)); }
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
