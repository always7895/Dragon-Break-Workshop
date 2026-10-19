// Skyrim ModOps launcher window: the shell (navigation, page host, collapsible log), running commands and the automation
// that drives update cycles. Pages include the fresh-list coordinator in NewModlistPage.cs.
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
    public partial class MainForm : Form
    {
        readonly Dictionary<string, object> state;
        string python;
        internal string PythonExe { get { return python; } }   // the model page's Check sidecar button runs the client with the toolkit's Python
        ChildProcess running;
        // one job at a time, reserved on the UI thread before anything is queued; Stop may arrive before the process starts
        readonly object gate = new object();
        bool busy, cancelRequested, lastRunWithoutRuntime;
        JobObject job;

        // shell
        readonly TextBox output = new TextBox();
        readonly Label stateLabel = new Label();
        Panel content, logPanel;
        FlowLayoutPanel pageFlow;
        Label pageTitle;
        readonly Dictionary<string, NavButton> nav = new Dictionary<string, NavButton>();
        string page = "home";
        static readonly string[] Pages = { "home", "advisor", "newlist", "tools", "models", "autonomy", "autopilot", "qa", "settings" };

        // automation: one update cycle driven to its end; auto, a mod install and a trial profile differ only in these
        bool autoMode;
        int needsYouInARow;
        string cycleResume, cycleOpen, cycleFile;
        readonly System.Windows.Forms.Timer retryTimer = new System.Windows.Forms.Timer();
        readonly System.Windows.Forms.Timer repeatTimer = new System.Windows.Forms.Timer();
        readonly List<FileSystemWatcher> watchers = new List<FileSystemWatcher>();
        DateTime lastDownloadSeen = DateTime.MinValue;

        // the one-click automated checks (QaSuiteRun): their steps run one after another; until the run ends nothing else may
        // start, and a step's exit only counts for the run that started it
        QaSuiteRun suite, suiteWaiting;
        bool suiteStepStarting;
        readonly System.Windows.Forms.Timer suiteTimer = new System.Windows.Forms.Timer();

        // True while a command runs, an update cycle is open or the automated checks have not ended.
        bool Occupied { get { return busy || autoMode || suite != null || newList != null || autopilotRunning || seriesWaiting; } }

        bool autopilotRunning;
        AutopilotSeries series;
        bool seriesWaiting;
        volatile bool autopilotStateSaveFailed;
        System.Windows.Forms.Timer seriesTimer;
        Stopwatch seriesClock;
        TimeSpan? seriesQuietSince;
        DateTime seriesNextCheck;
        internal event Action AutopilotSeriesChanged;
        internal bool SeriesWaiting { get { return seriesWaiting; } }
        internal bool HasAutopilotSeries { get { return series != null; } }
        internal string AutopilotSeriesText { get { return series == null ? "" : Lang.F("ap.series.run", series.Runs, AutopilotSeries.SERIES_MAX_RUNS) +
            (seriesWaiting ? "\n" + Lang.F("ap.series.wait", seriesNextCheck.ToLocalTime().ToString("T", CultureInfo.CurrentCulture)) : ""); } }
        AutopilotRun.Session autopilotSession;
        Process autopilotOrphan;
        bool autopilotOrphanUnknown;
        FormClosingEventArgs closingEvent;
        bool formClosed;
        bool closingHandled;  // set once FormClosing is not cancelled; cleared when a pending Windows shutdown is aborted
        bool inMemberExit;  // AfterAutopilot rebuilds the page itself, so EndSeries must not post a second rebuild
        const int WM_ENDSESSION = 0x0016;
        readonly System.Windows.Forms.Timer autopilotPoll = new System.Windows.Forms.Timer { Interval = 5000 };
        object autopilotStartToken = new object();
        public bool AutopilotRunning { get { return autopilotRunning; } }
        internal bool AutopilotOccupied { get { return Occupied; } }
        internal bool AutopilotRecoveryAvailable { get { return autopilotOrphanUnknown && autopilotOrphan == null; } }
        internal string AutopilotOrphanText { get { return Lang.T(autopilotOrphanUnknown ? "ap.orphan.unknown" : "ap.orphan"); } }
        internal AutopilotRun.Session AutopilotSession { get { return autopilotSession == null ? null : autopilotSession.Snapshot(); } }
        internal string AutopilotStopMessage { get; private set; }
        // The last Restore result (shown on the page) and the in-window block of Start after a recovery that ended on a formal-save fact (RECOVERY_FORMAL_ACTION).
        internal string RestoreResultText { get; private set; }
        internal bool NewRunsBlocked { get; private set; }
        internal string NewRunsBlockKey { get; private set; }  // the block text that holds for this launcher window (the formal-save sentence outranks the general one); never cleared
        // The delegated route (DelegatedRoute.cs): `delegated` is null in an ordinary window. In a delegated window the request is active from the constructor until this process
        // has written its result; every owner act in that time sets requestCancelled before any write.
        readonly DelegatedRoute.Startup delegated;
        DelegatedRoute.Context routeContext;
        readonly List<string[]> routeCodes = new List<string[]>();
        bool requestCancelled, requestResultWritten, requestFinished, routeDispatched, routeClosing, runRecordFound, stopEntryFailed, pressUnrecorded;
        FormClosingEventArgs pressClose;  // the close whose press was already recorded, so the close hook records exactly one press per close
        System.Windows.Forms.Timer routeCloseTimer;
        bool lastEntryWritten = true, lastPressRecorded = true;  // the result of the most recent WriteStopEntry call alone (the sticky process flags are separate)
        string auditExe, auditHead, auditEnv;
        bool RequestActive { get { return delegated != null && !requestResultWritten; } }
        bool StopUnrecorded { get { return stopEntryFailed || pressUnrecorded; } }
        sealed class AutopilotStartTicket
        {
            public readonly object Epoch;
            public AutopilotStartTicket(object epoch) { Epoch = epoch; }
        }
        // A fresh per-click ticket without writing host state; Stop rotates its shared cancellation epoch.
        internal object AutopilotStartToken() { return new AutopilotStartTicket(autopilotStartToken); }
        internal bool AutopilotTokenValid(object token)
        {
            AutopilotStartTicket ticket = token as AutopilotStartTicket;
            return ticket != null && object.ReferenceEquals(ticket.Epoch, autopilotStartToken);
        }

        public MainForm() : this(null) { }

        public MainForm(DelegatedRoute.Startup startup)
        {
            delegated = startup;
            state = LauncherState.Load();
            object lang;
            Lang.English = state.TryGetValue("language", out lang) ? Convert.ToString(lang) == "en"
                                                                     : !CultureInfo.CurrentUICulture.Name.StartsWith("zh", StringComparison.OrdinalIgnoreCase);
            using (Graphics g = CreateGraphics()) { Ui.K = Math.Max(1f, g.DpiX / 96f); }
            ClientSize = Ui.Sz(1100, 800);
            MinimumSize = Ui.Sz(900, 640);
            StartPosition = FormStartPosition.CenterScreen;
            BackColor = Theme.Page;
            output.Multiline = true; output.ReadOnly = true; output.ScrollBars = ScrollBars.Both; output.WordWrap = false;
            output.Font = new Font("Consolas", 9.5F); output.Dock = DockStyle.Fill; output.BorderStyle = BorderStyle.None;
            output.BackColor = Color.FromArgb(250, 250, 251);
            retryTimer.Tick += delegate { retryTimer.Stop(); if (autoMode) { RunCycleAgain(); } };
            // a scheduled check never replaces a cycle that runs or waits for downloads (review 2026-09-28)
            repeatTimer.Tick += delegate { repeatTimer.Stop(); if (!Occupied) { RunAuto(); } };
            suiteTimer.Tick += delegate
            {
                suiteTimer.Stop();
                QaSuiteRun run = suiteWaiting;
                suiteWaiting = null;
                if (run != null && run == suite) { ContinueSuite(run); }
            };
            FormClosing += delegate(object sender, FormClosingEventArgs e)
            {
                if (autopilotRunning && !ConfirmAutopilotKill()) { e.Cancel = true; return; }
                DelegatedClose(e);
                autopilotStartToken = new object();
                EndSeries();
                newList = null;  // revoke fresh-list callbacks before ending its job
                StopWatching();
                if (suite != null) { suite.Stop(false); FinishSuite(suite); }  // its folder records the stop
                // Shutdown only records the request; an orphan is never ours to kill.
                if (!autopilotRunning || (e.CloseReason != CloseReason.WindowsShutDown && !autopilotOrphanUnknown &&
                    (autopilotSession == null || !autopilotSession.Orphan))) { KillRunning(); }
                ClaudeSubscription.StopProbes();  // a sign-in check still running (its job also ends it if the launcher dies)
            };
            ResizeEnd += delegate { ResizeCards(); };  // a rebuild would drop unsaved input (review 2026-09-28)
            autopilotPoll.Tick += delegate { PollAutopilot(); };
            runRecordFound = delegated != null && state.ContainsKey("autopilot_run");  // a launcher record of an earlier run (read before RestoreAutopilot can remove it): the delegated request is refused (RUN_RECORD)
            RestoreAutopilot();
            Build();
            Shown += delegate { Prepare(); };
        }

        // ------------------------------------------------------------------ shell

        void DisposeAutopilotPage()
        {
            if (page == "autopilot" && pageFlow != null) { pageFlow.Dispose(); }
        }

        internal bool IsCurrentAutopilotPage(Control candidate)
        { return page == "autopilot" && object.ReferenceEquals(pageFlow, candidate) && !candidate.IsDisposed && candidate.Parent == content && candidate.FindForm() == this; }

        void Build()
        {
            DisposeAutopilotPage();
            SuspendLayout();
            Controls.Clear();
            nav.Clear();
            Font = Theme.Body;
            Text = Lang.T("title");
            if (delegated != null) { Text += " - " + Lang.F("ap.route.window", delegated.Request.RequestId); }

            Panel side = new Panel { Dock = DockStyle.Left, Width = Ui.S(210), BackColor = Theme.Nav };
            Button language = new NavButton(Lang.English ? "中文" : "English") { Dock = DockStyle.Bottom };
            language.Click += delegate { SetLanguage(!Lang.English); };
            side.Controls.Add(language);
            for (int i = Pages.Length - 1; i >= 0; i--)
            {
                string key = Pages[i];
                NavButton b = new NavButton(Lang.T("nav." + key));
                b.Click += delegate { ShowPage(key); };
                nav[key] = b;
                side.Controls.Add(b);
            }
            Panel brand = new Panel { Dock = DockStyle.Top, Height = Ui.S(86), BackColor = Theme.Nav };
            brand.Controls.Add(new Label { Text = Lang.T("brand.sub"), ForeColor = Theme.NavText, Font = Theme.Small, AutoSize = true, Location = Ui.Pt(20, 50) });
            brand.Controls.Add(new Label { Text = "Skyrim ModOps", ForeColor = Color.White, Font = new Font(Theme.FontName, 15F, FontStyle.Bold), AutoSize = true, Location = Ui.Pt(18, 18) });
            side.Controls.Add(brand);

            Panel main = new Panel { Dock = DockStyle.Fill, BackColor = Theme.Page };
            logPanel = new Panel { Dock = DockStyle.Bottom, Height = Ui.S(210), Visible = Flag("log_open", false), BackColor = Theme.Surface };
            logPanel.Controls.Add(output);
            Panel status = new Panel { Dock = DockStyle.Bottom, Height = Ui.S(42), BackColor = Theme.Surface, Padding = Ui.Pd(16, 0, 10, 0) };
            status.Paint += (s, e) => { using (Pen p = new Pen(Theme.Border)) { e.Graphics.DrawLine(p, 0, 0, status.Width, 0); } };
            Button toggle = Theme.Secondary(Lang.T("log.toggle"));
            toggle.Dock = DockStyle.Right; toggle.Margin = Padding.Empty;
            toggle.Click += delegate { logPanel.Visible = !logPanel.Visible; state["log_open"] = logPanel.Visible; LauncherState.Save(state); };
            stateLabel.Dock = DockStyle.Fill; stateLabel.TextAlign = ContentAlignment.MiddleLeft; stateLabel.ForeColor = Theme.Text;
            stateLabel.Font = new Font(Theme.FontName, 10F, FontStyle.Bold);
            status.Controls.Add(stateLabel); status.Controls.Add(toggle);
            pageTitle = new Label { Dock = DockStyle.Top, Height = Ui.S(64), Font = Theme.Heading, ForeColor = Theme.Text, Padding = Ui.Pd(28, 20, 0, 0) };
            content = new Panel { Dock = DockStyle.Fill, AutoScroll = true, Padding = Ui.Pd(28, 4, 28, 20), BackColor = Theme.Page };
            main.Controls.Add(content); main.Controls.Add(pageTitle); main.Controls.Add(logPanel); main.Controls.Add(status);
            Controls.Add(main); Controls.Add(side);
            ResumeLayout();
            if (running == null && !autoMode && !autopilotRunning) { SetState(Lang.T("state.ready")); }
            ShowPage(page);
        }

        void SetLanguage(bool english)
        {
            Lang.English = english;
            state["language"] = english ? "en" : "zh-TW";
            LauncherState.Save(state);
            Build();
        }

        // The width a card may use in the page area (the page scrolls vertically only).
        int CardWidth { get { return Math.Max(Ui.S(520), content.ClientSize.Width - content.Padding.Horizontal - SystemInformation.VerticalScrollBarWidth); } }

        public void ShowPage(string key)
        {
            DisposeAutopilotPage();
            page = key;
            foreach (KeyValuePair<string, NavButton> kv in nav) { kv.Value.Selected = kv.Key == key; }
            pageTitle.Text = Lang.T("nav." + key);
            content.SuspendLayout();
            content.Controls.Clear();
            pageFlow = new FlowLayoutPanel { FlowDirection = FlowDirection.TopDown, WrapContents = false, AutoSize = true, Location = new Point(content.Padding.Left, content.Padding.Top),
                                             BackColor = Theme.Page };
            content.Controls.Add(pageFlow);
            int w = CardWidth;
            switch (key)
            {
                case "advisor": AdvisorPage(pageFlow, w); break;
                case "newlist": NewModlistPage(pageFlow, w); break;
                case "tools": ToolsPage(pageFlow, w); break;
                case "models": new ModelTab(this).Render(pageFlow, w); break;
                case "autonomy": new AutonomyPage(this).Render(pageFlow, w); break;
                case "autopilot": new AutopilotPage(this).Render(pageFlow, w); break;
                case "qa": QaPage(pageFlow, w); break;
                case "settings": SettingsPage(pageFlow, w); break;
                default: HomePage(pageFlow, w); break;
            }
            content.ResumeLayout();
        }

        // Cards follow the window's width in place; their contents keep whatever the user typed.
        void ResizeCards()
        {
            if (pageFlow == null) { return; }
            int w = CardWidth;
            foreach (Control c in pageFlow.Controls)
            {
                if ((c.Tag as string) != "card") { continue; }
                int delta = w - c.MinimumSize.Width;
                c.MinimumSize = new Size(w, 0); c.MaximumSize = new Size(w, 0);
                if (delta != 0) { Stretch(c, delta); }
            }
        }

        // Controls built to fill a card's width (tagged "flex") grow or shrink with it: wrapping text by its limit, the rest
        // by its width.
        static void Stretch(Control parent, int delta)
        {
            foreach (Control d in parent.Controls)
            {
                if ((d.Tag as string) == "flex")
                {
                    if (d.MaximumSize.Width > 0) { d.MaximumSize = new Size(Math.Max(Ui.S(160), d.MaximumSize.Width + delta), 0); }
                    else { d.Width = Math.Max(Ui.S(120), d.Width + delta); }
                }
                Stretch(d, delta);
            }
        }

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

        public void ShowLog()
        {
            if (InvokeRequired) { BeginInvoke(new Action(ShowLog)); return; }
            if (logPanel != null) { logPanel.Visible = true; }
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
                new[] { "check.system_one", Settings.SystemOneOk(s.SystemOneDir) ? "ok" : "optional", Settings.SystemOneOk(s.SystemOneDir) ? s.SystemOneDir : Lang.T("optional") },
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
            catch (Exception ex) { Log("toolkit: " + ex.Message); ShowLog(); }
            if (!autopilotRunning && delegated == null && !File.Exists(Places.SettingsFile)) { AutoConfigure(); }  // a delegated window configures nothing and shows no box
            python = PythonRuntime.Find();
            if (python == null && delegated == null && MessageBox.Show(this, Lang.T("python.missing"), Lang.T("python.get"), MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes)
            {
                ThreadPool.QueueUserWorkItem(delegate
                {
                    try { python = PythonRuntime.Download(Log); } catch (Exception ex) { Log(ex.Message); ShowLog(); }
                    BeginInvoke(new Action(delegate { ShowPage(page); }));
                });
            }
            ShowPage(autopilotRunning ? "autopilot" : "home");
            if (!autopilotRunning && delegated == null) { ScheduleRepeat(); }
            if (delegated != null) { ComputeAuditFacts(); BeginInvoke(new Action(BeginDelegatedRequest)); }  // only after Shown and Prepare; the window is visible and shows the request id
        }

        // First run on a machine: find MO2 and the game; with exactly one profile, give it a QA copy, so "Start" works without
        // visiting Settings. Nothing is guessed that cannot be checked, and nothing existing is replaced.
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
            // elsewhere (review 2026-09-28). The list (ChildEnvironment.Removed) holds the System One URL and folder next to the other path overrides, and
            // keeps the three retired MODOPS_DECIDER_* names so that a stale environment can never reach a child.
            ChildEnvironment.Scrub(psi.EnvironmentVariables);
            if (!Places.DevMode)
            {
                psi.EnvironmentVariables["MODOPS_LOCAL_SETTINGS"] = Places.SettingsFile;
                psi.EnvironmentVariables["MODOPS_RULES"] = Places.RulesFile;
                psi.EnvironmentVariables["MODOPS_EVIDENCE"] = AutoRoot;
            }
            // the baseline the home page shows, never an inherited one for another instance (review 2026-09-28)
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

        // where auto keeps its cycles (tools/modops.py AUTO_EVIDENCE), so `auto` resumes what this window started there
        static string AutoRoot { get { return Path.Combine(Places.Evidence, "auto"); } }

        // ------------------------------------------------------------------ running

        // True when the command was handed to a worker; false when a precondition stopped it (nothing will call onExit).
        public bool RunModops(string args, Action<int> onExit)
        {
            if (python == null) { Log(Lang.T("check.python") + "：" + Lang.T("notfound")); ShowLog(); return false; }
            if (Settings.Load().Invalid) { Log(Lang.T("settings.invalid") + Places.SettingsFile); ShowLog(); return false; }
            if (Places.Root == null) { Log("toolkit: " + Lang.T("notfound")); ShowLog(); return false; }
            // open-downloads hands the pages to a browser it may have started; everything else ends with its command
            return RunProcess(python, "-B tools\\modops.py " + args, "python tools\\modops.py " + args, onExit, args.StartsWith("open-downloads"));
        }

        // The same command as RunModops, with a copy of its stdout and stderr lines for the caller (the lines still go to the log).
        internal bool RunModopsTapped(string args, LineTaps taps, Action<int> onExit, string childRecord = null)
        {
            if (python == null) { Log(Lang.T("check.python") + "：" + Lang.T("notfound")); ShowLog(); return false; }
            if (Settings.Load().Invalid) { Log(Lang.T("settings.invalid") + Places.SettingsFile); ShowLog(); return false; }
            if (Places.Root == null) { Log("toolkit: " + Lang.T("notfound")); ShowLog(); return false; }
            return RunProcess(python, "-B tools\\modops.py " + args, "python tools\\modops.py " + args, onExit, false, null, taps, childRecord);
        }

        internal sealed class LineTaps
        {
            public Action<string> Out, Err;
        }

        Action<string> Tap(Action<string> tap)
        {
            return tap == null ? (Action<string>)Log : delegate(string line) { Log(line); tap(line); };
        }

        bool RunProcess(string exe, string args, string shown, Action<int> onExit)
        {
            return RunProcess(exe, args, shown, onExit, false);
        }

        bool RunProcess(string exe, string args, string shown, Action<int> onExit, bool keepAfterSuccess)
        {
            return RunProcess(exe, args, shown, onExit, keepAfterSuccess, null);
        }

        // `pinned` sets environment variables after the usual cleanup, for a command bound to values checked beforehand.
        bool RunProcess(string exe, string args, string shown, Action<int> onExit, bool keepAfterSuccess, Dictionary<string, string> pinned, LineTaps taps = null, string childRecord = null)
        {
            lock (gate)
            {
                // while the full runtime test is between steps only its own next step may start
                if (seriesWaiting || autopilotRunning || busy || (suite != null && !suiteStepStarting) || (newList != null && !newListStepStarting)) { Log(Lang.T("busy")); return false; }
                busy = true; cancelRequested = false;
            }
            Log("> " + shown);
            SetState(Lang.T("state.running"));
            ProcessStartInfo psi = Start(exe, args);
            if (pinned != null) { foreach (KeyValuePair<string, string> kv in pinned) { psi.EnvironmentVariables[kv.Key] = kv.Value; } }
            bool isAutopilot = onExit == (Action<int>)AfterAutopilot;
            if (isAutopilot) { childRecord = DelegatedRoute.RunChildPath(Places.Data, autopilotSession.RunId); }
            ThreadPool.QueueUserWorkItem(delegate
            {
                int code = -1;
                Thread[] pumps = new Thread[0];
                bool started = false, childExited = false;
                try
                {
                    ChildProcess p;
                    lock (gate)
                    {
                        // a stop before the process exists means it never starts
                        if (cancelRequested) { throw new OperationCanceledException(Lang.T("stopped")); }
                        job = new JobObject();
                        p = ChildProcess.Start(exe, args, psi.WorkingDirectory, psi.EnvironmentVariables, job);  // in the job before it runs
                        running = p; started = true;
                    }
                    if (childRecord != null) { DelegatedRoute.TryWriteChild(childRecord, p, Log); }
                    if (isAutopilot)
                    {
                        try
                        {
                            DateTime created = p.CreationTimeUtc;
                            Invoke(new Action(delegate {
                                object reservation = null;
                                try
                                {
                                    reservation = state["autopilot_run"];
                                    state["autopilot_run"] = LauncherState.AutopilotRecord(autopilotSession, p.Id, created);
                                    LauncherState.Save(state);
                                }
                                catch (Exception ex) { if (reservation != null) { state["autopilot_run"] = reservation; } LogAutopilotIdentityFailure(ex); }
                            }));
                        }
                        catch (Exception ex) { LogAutopilotIdentityFailure(ex); }
                    }
                    // The exit comes from the process handle, not from the end of its output: a descendant that inherited the pipes
                    // keeps them open (review 2026-09-28). Cleanup below ends such descendants, which closes the pipes.
                    Thread outPump = ChildProcess.Pump(p.Output, Tap(taps == null ? null : taps.Out)), errPump = ChildProcess.Pump(p.Error, Tap(taps == null ? null : taps.Err));
                    try { code = p.WaitForExit(); childExited = p.HasExited; }
                    finally { if (!isAutopilot || childExited) { p.Dispose(); } }
                    pumps = new[] { outPump, errPump };
                }
                catch (OperationCanceledException ex) { Log(ex.Message); }
                catch (Exception ex) { Log(ex.Message); }
                if (!started && childRecord != null) { DelegatedRoute.TryWriteNotStarted(childRecord, Log); }
                bool cleanupProven = false;
                lock (gate)
                {
                    if (!isAutopilot || !started || childExited) { running = null; }
                    if (job != null && (!isAutopilot || !started || childExited))
                    {
                        // A failed or stopped command leaves nothing behind; only a successful hand-off such as the browser with the
                        // Nexus pages may outlive it (review 2026-09-28).
                        if (!(keepAfterSuccess && code == 0) && (!isAutopilot || !started || childExited))
                        {
                            cleanupProven = job.Terminate(15000);
                            if (!cleanupProven) { Log(Lang.F("stop.left", job.Active)); }
                        }
                        job.Dispose(); job = null;
                    }
                }
                // the last lines after the job ended; a reader still held open by a kept process is left to finish alone
                foreach (Thread t in pumps) { t.Join(5000); }
                lock (gate) { busy = false; }
                // Keep the reservation, job and exclusion if a started autopilot's exit was not proven.
                // Only a confirmed close may end it; never publish an exit or free the instance on uncertainty.
                if (isAutopilot && started && !childExited) { return; }
                Log(Lang.F("exit.code", code, code >= 0 && code <= 5 ? Lang.T("exit." + code) : "?"));
                if (code != 0 && code != 3 && code != 4) { ShowLog(); }
                if (code == 0 || !autoMode) { SetState(Lang.T("state.ready")); }
                if (onExit != null) { BeginInvoke(onExit, code); }
            });
            return true;
        }

        void LogAutopilotIdentityFailure(Exception ex)
        {
            // Even a disposed UI/log must not prevent draining and waiting for the started child.
            try { Log(ex.Message); } catch (Exception) { }
            autopilotStateSaveFailed = true;
            try { BeginInvoke(new Action(EndSeries)); } catch (Exception) { }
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
            if (autopilotRunning) { RequestAutopilotStop(); return; }
            autopilotStartToken = new object();
            EndSeries();
            newList = null;  // retain replayable artifacts, but revoke the stopped run's continuations
            autoMode = false;
            WriteStopEntry();
            retryTimer.Stop();
            suiteTimer.Stop();
            suiteWaiting = null;
            if (suite != null)
            {
                // A step that runs records the stop when its process exits, and the checks stay occupied until then, so a new
                // run cannot take that exit for its own. Between steps there is no process: the run ends here.
                bool stepRunning;
                lock (gate) { stepRunning = busy; }
                suite.Stop(stepRunning);
                if (!stepRunning) { FinishSuite(suite); }
            }
            repeatTimer.Stop();
            StopWatching();
            KillRunning();
            Log(Lang.T("stopped"));
            SetState(Lang.T("stopped"));
        }

        // ------------------------------------------------------------------ automatic trial install (never routed through the update cycle)

        protected override void WndProc(ref Message m)
        {
            if (m.Msg == WM_ENDSESSION && m.WParam == IntPtr.Zero) { closingHandled = false; }
            base.WndProc(ref m);
        }

        protected override void OnFormClosed(FormClosedEventArgs e)
        {
            formClosed = true;
            base.OnFormClosed(e);
        }

        protected override void OnFormClosing(FormClosingEventArgs e)
        {
            closingEvent = e;
            base.OnFormClosing(e);
            if (!e.Cancel) { closingHandled = true; }
        }

        bool ConfirmAutopilotKill()
        {
            bool shutdown = closingEvent != null && closingEvent.CloseReason == CloseReason.WindowsShutDown;
            if (autopilotOrphan != null || autopilotOrphanUnknown || (autopilotSession != null && autopilotSession.Orphan))
            {
                // We never own the orphan's job and never kill by PID. It continues in the background.
                if (!shutdown && MessageBox.Show(this, Lang.T("ap.orphan.close"), Lang.T("nav.autopilot"), MessageBoxButtons.YesNo,
                    MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return false; }
                RequestAutopilotStop();
                return true;
            }
            if (!shutdown && MessageBox.Show(this, Lang.T("ap.close"), Lang.T("nav.autopilot"), MessageBoxButtons.YesNo,
                MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return false; }
            RequestAutopilotStop();
            return true;
        }

        internal void ReadAutopilotStatus(Action<int, Dictionary<string, object>> done)
        {
            if (Occupied) { done(AutopilotRun.StatusBusy, null); return; }
            string file = Path.Combine(Path.GetTempPath(), "modops-autopilot-status-" + Guid.NewGuid().ToString("N") + ".json");
            Action remove = delegate { try { File.Delete(file); } catch (IOException) { } catch (UnauthorizedAccessException) { } };
            try
            {
                bool dispatched = RunModops("autonomy-status --json " + Quote(file), delegate(int exit) {
                    Dictionary<string, object> status = null;
                    try { if (exit == 0) { status = Json.ParseStrictObject(AutopilotRun.ReadPlain(file, 65536), 65536, 12, 2048); } }
                    catch (Exception ex) { Log(ex.Message); }
                    finally { remove(); }
                    done(exit, status);
                });
                if (!dispatched) { remove(); done(AutopilotRun.StatusBusy, null); }
            }
            catch (Exception ex) { remove(); Log(ex.Message); done(-1, null); }
        }

        // Runs `dedicated-instance check` on the dedicated root with a fresh temp --json file and hands over the CLI's exit and the file's bytes (null when unreadable).
        // exit is AutopilotRun.StatusBusy while another task runs. The file is deleted either way.
        internal void ReadDedicatedCheck(string root, bool forMark, Action<int, byte[]> done)
        {
            if (Occupied) { done(AutopilotRun.StatusBusy, null); return; }
            string file = Path.Combine(Path.GetTempPath(), "modops-dedicated-" + Guid.NewGuid().ToString("N") + ".json");
            Action remove = delegate { try { File.Delete(file); } catch (IOException) { } catch (UnauthorizedAccessException) { } };
            try
            {
                bool dispatched = RunModops("dedicated-instance check --target " + Quote(root) + (forMark ? " --for-mark" : "") + " --json " + Quote(file), delegate(int exit) {
                    byte[] bytes = null;
                    try { bytes = AutopilotRun.ReadPlain(file, DedicatedMark.CheckLimit); }
                    catch (Exception ex) { Log(ex.Message); }
                    finally { remove(); }
                    done(exit, bytes);
                });
                if (!dispatched) { remove(); done(AutopilotRun.StatusBusy, null); }
            }
            catch (Exception ex) { remove(); Log(ex.Message); done(-1, null); }
        }

        void MarkFailed(string problem)
        {
            string text = Lang.F("ap.dedicated.mark.failed", problem);
            Log(text); SetState(text); ShowLog();
            if (page == "settings") { ShowPage("settings"); }
        }

        // "Mark as dedicated instance". The marker is written here and nowhere else, only after the YesNo (default No), and it must pass the CLI's own check afterwards.
        internal void MarkDedicated()
        {
            if (Occupied) { Log(Lang.T("busy")); ShowLog(); return; }
            Settings saved = Settings.Load();
            string root = saved.AutopilotMo2Root;
            if (saved.Invalid || string.IsNullOrEmpty(root) || !Path.IsPathRooted(root) || !Settings.IsMo2(root) || Settings.AutopilotRootProblem(saved.Mo2Root, root) != null)
            { MarkFailed(Lang.T("ap.dedicated.root.bad")); return; }
            ReadDedicatedCheck(root, true, delegate(int exit, byte[] bytes) {
                byte[] marker = null;
                string problem = bytes == null ? "CHECK_UNREADABLE" : DedicatedMark.ParseCheck(bytes, root, out marker);
                if (problem != null) { MarkFailed(problem); return; }
                if (MessageBox.Show(this, Lang.F("ap.dedicated.confirm.head", root) + Lang.T("ap.dedicated.confirm"), Lang.T("nav.settings"), MessageBoxButtons.YesNo,
                    MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return; }
                if (Occupied) { MarkFailed(Lang.T("busy")); return; }
                try { DedicatedMark.WriteMarker(root, marker); }
                catch (Exception ex) { MarkFailed(ex.Message); return; }
                ReadDedicatedCheck(root, false, delegate(int exitAfter, byte[] after) {
                    if (exitAfter == 0 && DedicatedMark.CheckPassed(after, root))
                    {
                        string text = Lang.F("ap.dedicated.marked", root);
                        Log(text); SetState(text);
                        if (page == "settings") { ShowPage("settings"); }
                        return;
                    }
                    DedicatedMark.RemoveOwn(root, marker);
                    MarkFailed("dedicated-instance check (exit " + exitAfter + ")");
                });
            });
        }

        // The owner-started rollback of a dead observed launch (S5a-3b). The marker names the dead run; the CLI decides everything else, a live holder included.
        internal LaunchRecovery.MarkerKind RestoreMarker(out LaunchRecovery.Marker marker)
        {
            marker = null;
            string root = Settings.Load().AutopilotMo2Root;
            return string.IsNullOrEmpty(root) || !Path.IsPathRooted(root) ? LaunchRecovery.MarkerKind.Absent : LaunchRecovery.ReadMarker(root, out marker);
        }

        internal void RestoreInstance()
        {
            if (Occupied) { Log(Lang.T("busy")); ShowLog(); return; }
            Settings saved = Settings.Load();
            LaunchRecovery.Marker marker;
            if (RestoreMarker(out marker) != LaunchRecovery.MarkerKind.Present) { return; }
            string outDir = LaunchRecovery.NewOutFolder(Places.RecoveryRoot, marker.RunId, DateTime.UtcNow);
            string refusal = LaunchRecovery.OutProblem(outDir, marker.RunDir, new[] { saved.AutopilotMo2Root, saved.Mo2Root, Places.Data, Places.Config });
            if (refusal != null) { Log(Lang.F("ap.restoreinstance.out", refusal)); ShowLog(); return; }
            if (MessageBox.Show(this, Lang.F("ap.restoreinstance.confirm", marker.RunId, outDir), Lang.T("nav.autopilot"), MessageBoxButtons.YesNo,
                MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return; }
            List<string> outLines = new List<string>(), errLines = new List<string>();
            LineTaps taps = new LineTaps { Out = delegate(string line) { lock (outLines) { outLines.Add(line); } }, Err = delegate(string line) { lock (errLines) { errLines.Add(line); } } };
            string restoreStem = DelegatedRoute.TryWriteRestoreIntent(Places.Data, marker.RunId, outDir, Log); if (restoreStem == null) { ShowLog(); return; }
            bool started = RunModopsTapped(LaunchRecovery.Arguments(marker.RunDir, outDir), taps, delegate(int exit) {
                LaunchRecovery.Result result;
                lock (outLines) { lock (errLines) { result = LaunchRecovery.Parse(outLines.ToArray(), errLines.ToArray(), exit); } }
                if (!DelegatedRoute.TryWriteRestoreResult(Places.Data, restoreStem, marker.RunId, exit, result, outDir, Log)) { NewRunsBlocked = true; BeginInvoke(new Action(ShowRestoreUnrecordedBox)); }
                string text = LaunchRecovery.Text(result);
                RestoreResultText = text;
                if (LaunchRecovery.BlocksNewRuns(result)) { NewRunsBlocked = true; }
                NewRunsBlockKey = LaunchRecovery.StrongerBlockKey(NewRunsBlockKey, LaunchRecovery.BlockKey(result));
                Log(text); SetState(text);
                if (LaunchRecovery.NeedsAlarm(result)) { ShowLog(); MessageBox.Show(this, text, Lang.T("nav.autopilot"), MessageBoxButtons.OK, MessageBoxIcon.Error); }
                if (page == "autopilot") { ShowPage("autopilot"); }
            }, DelegatedRoute.RestoreChildPath(Places.Data, restoreStem));
            if (!started) { DelegatedRoute.TryWriteRestoreNotStarted(Places.Data, restoreStem, marker.RunId, outDir, Log); Log(Lang.T("busy")); }
        }

        public bool StartAutopilot(AutopilotRun.Session s)
        {
            if (Occupied || AutopilotRun.PendingStop(Places.Data).Pending) { Log(Lang.T("busy")); return false; }
            try
            {
                if (!Path.IsPathRooted(s.Target) || !Settings.IsMo2(s.Target)) { throw new IOException(Lang.T("settings.mo2bad")); }
                AutopilotRun.Prepare(s);
                if (s.ObservedLaunch && s.StartedBy == AutopilotRun.ClickStart) { s.AnchorBase = DelegatedRoute.TryBase(Places.Data, Places.RecoveryRoot); }
                DelegatedRoute.WriteStart(Places.Data, s);
                autopilotSession = s.Snapshot();
                autopilotStateSaveFailed = false;
                AutopilotStopMessage = "";
                state["autopilot_run"] = LauncherState.AutopilotRecord(s, 0, DateTime.UtcNow);
                LauncherState.Save(state);
                repeatTimer.Stop();
                if (RunModops(AutopilotRun.Arguments(s), AfterAutopilot))
                {
                    autopilotRunning = true;
                    return true;
                }
                DelegatedRoute.TryWriteNotStarted(DelegatedRoute.RunChildPath(Places.Data, s.RunId), Log);
                state.Remove("autopilot_run"); LauncherState.Save(state);
            }
            catch (Exception ex) { Log(Lang.T("ap.start.failed") + "\n" + ex.Message); ShowLog(); DelegatedRoute.TryWriteNotStartedAfterFailure(Places.Data, s.RunId, Log); }
            return false;
        }

        public void RequestAutopilotStop(AutopilotRun.StopAction action = AutopilotRun.StopAction.Request)
        {
            autopilotStartToken = new object();
            EndSeries();
            if (action == AutopilotRun.StopAction.Clear)
            {
                CancelDelegated();
                if (autopilotRunning) { return; }
                if (MessageBox.Show(this, Lang.T("ap.clear.confirm"), Lang.T("nav.autopilot"), MessageBoxButtons.YesNo,
                    MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return; }
                try { AutopilotRun.ClearStop(Places.Data, autopilotRunning); AutopilotStopMessage = ""; }
                catch (Exception ex) { AutopilotStopMessage = Lang.T("ap.clear.failed") + "\n" + ex.Message; Log(AutopilotStopMessage); ShowLog(); }
                RecordClear();
                return;
            }
            if (action == AutopilotRun.StopAction.ForgetRecord)
            {
                if (!AutopilotRecoveryAvailable) { return; }
                object saved = state["autopilot_run"];
                // A matching live process is never dismissible, even after an earlier access failure.
                try
                {
                    using (Process known = LauncherState.AutopilotProcess(saved as Dictionary<string, object>))
                    { if (known != null && !known.HasExited) { return; } }
                }
                catch (Exception ex) { Log(ex.Message); } // unresolved: only the user's explicit check can clear it
                if (MessageBox.Show(this, Lang.T("ap.recovery.confirm"), Lang.T("nav.autopilot"), MessageBoxButtons.YesNo,
                    MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes) { return; }
                try { state.Remove("autopilot_run"); LauncherState.Save(state); }
                catch (Exception ex) { state["autopilot_run"] = saved; Log(ex.Message); ShowLog(); return; }
                autopilotOrphanUnknown = false; autopilotRunning = false; autopilotSession = null; AutopilotStopMessage = "";
                if (page == "autopilot") { ShowPage("autopilot"); }
                return;
            }
            CancelDelegated();
            if (!autopilotRunning) { WriteStopEntry(); return; }
            try { AutopilotRun.RequestStop(Places.Data); AutopilotStopMessage = Lang.T("ap.stop.requested"); }
            catch (Exception ex) { AutopilotStopMessage = Lang.T("ap.stop.failed") + "\n" + ex.Message; }
            RecordStopPress();
            Log(AutopilotStopMessage); SetState(AutopilotStopMessage); ShowLog();
            // The page polls only this in-memory state, never the run journal.
        }

        void AfterAutopilot(int code)
        {
            autopilotRunning = false;
            autopilotPoll.Stop();
            if (autopilotOrphan != null) { autopilotOrphan.Dispose(); autopilotOrphan = null; }
            if (autopilotSession != null)
            {
                autopilotSession.ExitCode = code;
                autopilotSession.Outcome = AutopilotRun.ReadSummary(autopilotSession, code);
                autopilotSession.Finished = true;
            }
            Dictionary<string, object> result = autopilotSession == null ? null : autopilotSession.Outcome;
            bool alarm = AutopilotRun.Alarm(result, code);
            alarm = alarm || AutopilotRun.ObservedNoSummary(autopilotSession, code);
            if ((code != 0 && code != 3 && code != 4) || alarm) { repeatTimer.Stop(); }
            bool stateSaved = false;
            try { state.Remove("autopilot_run"); LauncherState.Save(state); stateSaved = true; }
            catch (Exception ex) { repeatTimer.Stop(); Log(ex.Message); }
            inMemberExit = true;
            try { ContinueSeries(code, stateSaved && !autopilotStateSaveFailed); }
            finally { inMemberExit = false; }
            string text = autopilotSession == null ? AutopilotRun.ResultText(result, code) : AutopilotRun.ResultText(autopilotSession);
            Log(text); SetState(text);
            DelegatedRoute.TryWriteAnchor(Places.Data, autopilotSession, code, Log);
            if (alarm) { MessageBox.Show(this, text, Lang.T("nav.autopilot"), MessageBoxButtons.OK, MessageBoxIcon.Error); }
            if (page == "autopilot") { ShowPage("autopilot"); }
        }

        // S6b series region: UI-thread lifecycle only, separate from update-cycle timers.
        internal void BeginSeries(object token, AutopilotRun.Session first)
        {
            if (!AutopilotTokenValid(token) || !autopilotRunning || autopilotStateSaveFailed ||
                autopilotSession == null || autopilotSession.RunId != first.RunId) { EndSeries(); return; }
            series = new AutopilotSeries(token, first);
            if (AutopilotSeriesChanged != null) { AutopilotSeriesChanged(); }
        }

        void EndSeries()
        {
            bool hadSeries = series != null;
            if (autopilotSession != null) { autopilotSession.SeriesNext = false; }
            if (seriesTimer != null) { seriesTimer.Stop(); seriesTimer.Dispose(); seriesTimer = null; }
            if (seriesClock != null) { seriesClock.Stop(); seriesClock = null; }
            series = null; seriesWaiting = false;
            seriesQuietSince = null;
            if (AutopilotSeriesChanged != null) { AutopilotSeriesChanged(); }
            // The status bar must not keep the wait wording once no run is coming.
            if (hadSeries && !autopilotRunning)
            { try { SetState(autopilotSession != null && autopilotSession.Finished ? AutopilotRun.ResultText(autopilotSession) : Lang.T("ap.series.ended")); } catch (Exception) { } }
            // Browse, the target line and the status text are set only when the page is built.
            if (hadSeries && !inMemberExit) { try { BeginInvoke(new Action(RefreshAutopilotPage)); } catch (Exception) { } }
        }

        void RefreshAutopilotPage()
        {
            if (page == "autopilot" && !IsDisposed && !Disposing && !closingHandled && !formClosed && series == null) { ShowPage("autopilot"); }
        }

        internal void CancelSeries()
        {
            autopilotStartToken = new object(); EndSeries();
        }

        void ContinueSeries(int code, bool stateSaved)
        {
            if (series == null) { return; }
            if (autopilotSession == null || autopilotSession.Orphan || autopilotSession.RunId != series.RunId || !stateSaved || code != 4 ||
                !AutopilotTokenValid(series.Ticket) || AutopilotRun.PendingStop(Places.Data).Pending ||
                !series.Account(autopilotSession) || series.Runs >= AutopilotSeries.SERIES_MAX_RUNS) { EndSeries(); return; }
            seriesWaiting = true; seriesQuietSince = null; autopilotSession.SeriesNext = true;
            seriesClock = Stopwatch.StartNew();
            if (seriesTimer == null)
            {
                seriesTimer = new System.Windows.Forms.Timer { Interval = 30000 };
                seriesTimer.Tick += delegate { SeriesTick(); };
            }
            seriesTimer.Start();
            SeriesTick(); // first observation; never an immediate start without two quiet minutes
        }

        void SeriesTick()
        {
            if (series == null || !seriesWaiting) { return; }
            if (!AutopilotTokenValid(series.Ticket) || AutopilotRun.PendingStop(Places.Data).Pending) { EndSeries(); return; }
            bool? guarded = null;
            Process[] processes = null;
            try
            {
                processes = Process.GetProcesses();
                List<string> names = new List<string>();
                foreach (Process process in processes) { names.Add(process.ProcessName); }
                guarded = AutopilotRun.Guarded(names);
            }
            catch (Exception ex) { Log(ex.Message); }
            finally { if (processes != null) { foreach (Process process in processes) { process.Dispose(); } } }
            AutopilotRun.WaitResult decision = AutopilotRun.Wait(seriesClock.Elapsed, seriesQuietSince, guarded, out seriesQuietSince);
            if (decision == AutopilotRun.WaitResult.End) { EndSeries(); return; }
            seriesNextCheck = DateTime.UtcNow.AddSeconds(30); // display only; elapsed rules use Stopwatch
            if (decision == AutopilotRun.WaitResult.Wait)
            { if (AutopilotSeriesChanged != null) { AutopilotSeriesChanged(); } return; }
            try
            {
                AutopilotRun.Session next = series.Next(Places.Data, DateTime.UtcNow);
                if (next == null) { EndSeries(); return; }
                // Repeat both synchronous guards immediately before the only automatic dispatch.
                if (!AutopilotTokenValid(series.Ticket) || AutopilotRun.PendingStop(Places.Data).Pending) { EndSeries(); return; }
                seriesWaiting = false; seriesTimer.Stop();
                if (!StartAutopilot(next)) { EndSeries(); return; }
                if (page == "autopilot") { ShowPage("autopilot"); }
            }
            catch (Exception ex) { EndSeries(); Log(ex.Message); }
        }
        // End S6b series region.

        void RestoreAutopilot()
        {
            EndSeries();
            object saved;
            if (!state.TryGetValue("autopilot_run", out saved)) { return; }
            autopilotRunning = true;  // malformed or inaccessible state stays excluded
            try
            {
                Dictionary<string, object> record = saved as Dictionary<string, object>;
                if (record == null) { throw new InvalidDataException("Invalid autopilot launcher record."); }
                autopilotSession = LauncherState.AutopilotSession(record, Places.Data);
                autopilotOrphan = LauncherState.AutopilotProcess(record);
                if (autopilotOrphan == null)
                {
                    // No observed process exit; R3 allows only a fully validated, pre-start-bound orphan summary.
                    AfterAutopilot(-1);
                    return;
                }
                autopilotPoll.Start();
            }
            catch (Exception ex) { autopilotOrphanUnknown = true; AutopilotStopMessage = Lang.T("ap.orphan.unknown") + "\n" + ex.Message; }
        }

        void PollAutopilot()
        {
            if (autopilotOrphan == null) { return; }
            try { if (autopilotOrphan.HasExited) { AfterAutopilot(autopilotOrphan.ExitCode); } }
            catch (Exception ex) { autopilotPoll.Stop(); autopilotOrphanUnknown = true; Log(ex.Message); }
        }

        // ------------------------------------------------------------------ the delegated route (the host half; the logic and the records are in DelegatedRoute.cs)

        // An owner act during a request (a Stop press, an owner Clear, a consent click, an owner close) ends the request: the flag is set before any write. It never throws and writes nothing.
        void CancelDelegated()
        {
            if (RequestActive) { requestCancelled = true; }
        }

        // The error boxes are only ever posted (BeginInvoke from the three stop writers below), so no modal loop runs before the timers stop and the job ends.
        void ShowUnrecordedBox(bool entryFailed)
        {
            MessageBox.Show(this, Lang.T(entryFailed ? "ap.stop.unrecorded.entry" : "ap.stop.unrecorded.record"), Lang.T("nav.autopilot"), MessageBoxButtons.OK, MessageBoxIcon.Error);
        }

        void ShowRestoreUnrecordedBox()
        {
            MessageBox.Show(this, Lang.T("ap.restore.unrecorded"), Lang.T("nav.autopilot"), MessageBoxButtons.OK, MessageBoxIcon.Error);
        }

        // Stop without a running autopilot, and the close hook: the kill-switch entry is written or verified and, with recordPress, one press record is created. A failure logs
        // ap.stop.failed and sets the flags (stopEntryFailed: the entry; pressUnrecorded: the record, plus a press-failure marker); the box is posted, never shown here.
        void WriteStopEntry(bool suppressBox = false, bool recordPress = true)
        {
            CancelDelegated();
            if (recordPress) { pressClose = closingEvent; }
            bool entryWritten, pressRecorded;
            DelegatedRoute.WriteStop(Places.Data, recordPress, out entryWritten, out pressRecorded);
            lastEntryWritten = entryWritten; lastPressRecorded = pressRecorded;
            if (!entryWritten) { stopEntryFailed = true; }
            if (!pressRecorded) { pressUnrecorded = true; DelegatedRoute.RecordPressFailure(Places.Data, "stop"); }
            if (entryWritten && pressRecorded) { return; }
            Log(Lang.T("ap.stop.failed"));
            bool entryFailed = !entryWritten;
            if (!suppressBox) { try { BeginInvoke(new Action(delegate { ShowUnrecordedBox(entryFailed); })); } catch (Exception) { } }
        }

        // The running path of a Stop press: one press record, and a read-only check that the entry exists (the existing RequestStop line and its catch stay as they are).
        void RecordStopPress()
        {
            CancelDelegated();
            pressClose = closingEvent;
            bool recorded = DelegatedRoute.RecordPress(Places.Data, "stop"), entryFailed = false;
            if (!recorded) { pressUnrecorded = true; DelegatedRoute.RecordPressFailure(Places.Data, "stop"); }
            if (DelegatedRoute.StopEntryMissing(AutopilotRun.PendingStop(Places.Data))) { stopEntryFailed = true; entryFailed = true; }
            if (recorded && !entryFailed) { return; }
            Log(Lang.T("ap.stop.failed"));
            try { BeginInvoke(new Action(delegate { ShowUnrecordedBox(entryFailed); })); } catch (Exception) { }
        }

        // An owner Clear leaves one record too, so every owner Clear changes presses_sha256.
        void RecordClear()
        {
            CancelDelegated();
            if (DelegatedRoute.RecordPress(Places.Data, "clear")) { return; }
            pressUnrecorded = true;
            DelegatedRoute.RecordPressFailure(Places.Data, "clear");
            Log(Lang.T("ap.stop.failed"));
            try { BeginInvoke(new Action(delegate { ShowUnrecordedBox(false); })); } catch (Exception) { }
        }

        // The consent page's Save or Withdraw click: during a request it ends the request and leaves the kill-switch entry; otherwise it does nothing.
        internal void ConsentClicked()
        {
            CancelDelegated();
            if (RequestActive) { DelegatedRoute.ProtectiveStop(ProtectiveAudit(), "consent_click", AutopilotRun.StopPath(Places.Data), delegate { WriteStopEntry(); }, StopResult); }
        }

        // The audit of a protective stop write: the request's own audit once the request runs, else one for the request before its claim.
        DelegatedRoute.Audit ProtectiveAudit()
        {
            if (routeContext != null && routeContext.Audit != null) { return routeContext.Audit; }
            DelegatedRoute.Audit audit = new DelegatedRoute.Audit(Places.Data, delegated.Request.RequestId, delegated.Request.Sha256);
            ApplyAuditFacts(audit);
            return audit;
        }

        void ApplyAuditFacts(DelegatedRoute.Audit audit) { audit.ExeSha256 = auditExe; audit.SourceHead = auditHead; audit.EnvironmentSha256 = auditEnv; }

        // Computed once at startup (never on a stop path), so a protective write before the claim carries the same build facts as the request's own records.
        void ComputeAuditFacts()
        {
            try
            {
                auditExe = DelegatedRoute.Sha(File.ReadAllBytes(Application.ExecutablePath));
                Dictionary<string, object> stamp = Places.Root == null ? null : Json.ReadObject(Path.Combine(Places.Root, "config", "autonomy-build.json"));
                auditHead = stamp == null ? null : Json.Str(stamp, "source_head");
                auditEnv = DelegatedRoute.EnvironmentSha256(DelegatedRoute.CurrentEnvironment());
            }
            catch (Exception ex) { Log(ex.Message); }
        }

        // The outcome of this write alone; the sticky process flags are separate fields of the record.
        DelegatedRoute.ProtectiveResult StopResult()
        {
            return new DelegatedRoute.ProtectiveResult { Outcome = !lastEntryWritten ? "FAILED:ENTRY" : !lastPressRecorded ? "FAILED:PRESS" : "OK", ProcessStopEntryFailed = stopEntryFailed, ProcessPressUnrecorded = pressUnrecorded };
        }

        // The second statement of FormClosing, after the owner's confirmation: an owner close at any time before this process has written the request's result ends the request,
        // writes or verifies the entry (a press only when the first statement did not already record one for this close) and writes the result create-only: DISPATCHED_UNRECORDED
        // when this process dispatched a run, else REFUSED:OWNER_STOP. A close after the result, and the route's own close, are ordinary closes.
        void DelegatedClose(FormClosingEventArgs e)
        {
            if (!RequestActive || routeClosing) { return; }
            CancelDelegated();
            DelegatedRoute.ProtectiveStop(ProtectiveAudit(), "close", AutopilotRun.StopPath(Places.Data), delegate { WriteStopEntry(true, !ReferenceEquals(pressClose, e)); }, StopResult);
            DelegatedRoute.TryWriteCloseResult(Places.Data, delegated.Request.RequestId, delegated.Request.Sha256, routeDispatched, pressUnrecorded, stopEntryFailed, Log);
            requestResultWritten = true;
        }

        void BeginDelegatedRequest()
        {
            if (!RequestActive || requestFinished) { return; }
            DelegatedRoute.Request request = delegated.Request;
            SetState(Lang.F("ap.route.window", request.RequestId));
            routeContext = new DelegatedRoute.Context { DataRoot = Places.Data, RecoveryRoot = Places.RecoveryRoot, ConsentPath = AutonomyConsent.Path, Request = request,
                Late = delegate { return requestCancelled || StopUnrecorded ? "REFUSED:OWNER_STOP" : null; } };
            routeContext.Audit = new DelegatedRoute.Audit(Places.Data, request.RequestId, request.Sha256);
            ApplyAuditFacts(routeContext.Audit);
            int pid;
            using (Process me = Process.GetCurrentProcess()) { pid = me.Id; }
            string claim = DelegatedRoute.Claim(Places.Data, request, pid, routeContext.Audit);
            if (claim == "REPLAY")
            {
                // the request belongs to an earlier process: this one writes only its side result and never a result of the request
                requestResultWritten = true; requestFinished = true;
                DelegatedRoute.TryWriteSideResult(Places.Data, request.RequestId, "replay", "REFUSED:REPLAY");
                Environment.ExitCode = 4;
                ScheduleRouteClose();
                return;
            }
            if (claim != null) { FinishRequest(claim == "WORD_USED" ? "REFUSED:WORD_USED" : "FAILED:" + claim); return; }
            if (runRecordFound) { FinishRequest("REFUSED:RUN_RECORD"); return; }
            if (!File.Exists(Places.SettingsFile)) { FinishRequest("REFUSED:SETTINGS_ABSENT"); return; }
            if (python == null) { FinishRequest("REFUSED:PYTHON_MISSING"); return; }
            RunRouteActions(0);
        }

        void RouteGuard(Action body)
        {
            try { body(); }
            catch (Exception ex) { Log(ex.Message); FinishRequest("FAILED:EXCEPTION"); }
        }

        // The gate at the start of every action: no cancel, no press-failure entry, an idle launcher, and a fresh autonomy-status that honours owner_delegation.
        void RouteGate(Action<string, Dictionary<string, object>> then)
        {
            string late = routeContext.LateCheck();
            if (late != null) { then(late, null); return; }
            if (Occupied || series != null || autopilotOrphan != null || autopilotOrphanUnknown) { then("REFUSED:BUSY", null); return; }
            ReadAutopilotStatus(delegate(int exit, Dictionary<string, object> status) {
                string problem = exit == AutopilotRun.StatusBusy ? "REFUSED:BUSY" : exit != 0 ? "REFUSED:STATUS" : DelegatedRoute.GateStatus(status);
                if (problem == null) { problem = routeContext.LateCheck(); }
                then(problem, status);
            });
        }

        void RunRouteActions(int index)
        {
            if (!RequestActive || requestFinished) { return; }
            DelegatedRoute.Request request = delegated.Request;
            if (index >= request.Actions.Count) { FinishRequest("OK"); return; }
            DelegatedRoute.ActionSpec a = request.Actions[index];
            RouteGate(delegate(string refusal, Dictionary<string, object> status) { RouteGuard(delegate {
                if (refusal != null) { RouteActionDone(index, a, refusal); return; }
                if (routeContext.Audit.PolicySha256 == null && status != null) { routeContext.Audit.PolicySha256 = Json.Str(status, "policy_sha256"); }
                routeContext.ActiveRunId = autopilotRunning && autopilotSession != null ? autopilotSession.RunId : null;
                if (a.Name == "grant_consent") { RouteGrant(index, a, status); return; }
                if (a.Name == "start_observed") { RouteStart(index, a); return; }
                string code = a.Name == "resolve_run" ? DelegatedRoute.ResolveRun(routeContext, a) : a.Name == "clear_stop" ? DelegatedRoute.ClearStopAction(routeContext, a) : DelegatedRoute.ResumeAction(routeContext, a);
                RouteActionDone(index, a, code);
            }); });
        }

        // The action's code (null: done) goes into the result; a refusal or failure ends the request, the dispatch of start_observed ends it with DISPATCHED.
        void RouteActionDone(int index, DelegatedRoute.ActionSpec a, string code)
        {
            routeCodes.Add(new[] { a.Name, code ?? (a.Name == "start_observed" ? "DISPATCHED" : "OK") });
            if (code != null) { FinishRequest(code); return; }
            if (a.Name == "start_observed") { FinishRequest("DISPATCHED"); return; }
            RunRouteActions(index + 1);
        }

        // grant_consent: the checks against the fresh status, the write through the third production consent site (behind the gate), then the status read again to verify.
        void RouteGrant(int index, DelegatedRoute.ActionSpec a, Dictionary<string, object> status)
        {
            DelegatedRoute.GrantPlan plan;
            string code = DelegatedRoute.GrantPrepare(routeContext, a, status, out plan);
            if (code == null) { code = DelegatedRoute.GrantWrite(routeContext, plan, delegate(Dictionary<string, object> doc) { AutonomyConsent.Save(AutonomyConsent.Path, doc); }); }
            if (code != null) { RouteActionDone(index, a, code); return; }
            ReadAutopilotStatus(delegate(int exit, Dictionary<string, object> after) { RouteGuard(delegate {
                RouteActionDone(index, a, exit == 0 ? DelegatedRoute.GrantVerify(plan, after) : "FAILED:CONSENT_VERIFY");
            }); });
        }

        bool RouteAbort(object ticket) { return requestCancelled || StopUnrecorded || !AutopilotTokenValid(ticket); }

        // The saved dedicated root is still the folder this start captured (the host-side equivalent of the page's SavedRootIs).
        static bool RouteSavedRootIs(string target)
        {
            try
            {
                string saved = Settings.Load().AutopilotMo2Root;
                return !string.IsNullOrEmpty(saved) && Settings.Relation(saved, target) == 1;
            }
            catch (Exception) { return false; }
        }

        int routeStateSeq;

        // start_observed: the route's own start chain. It calls the same guards as the click chain in the same order and adds the clean-start rule (steps 9 to 12 of the design); the
        // click chain in AutopilotPage.cs is untouched. Every asynchronous continuation checks the abort predicate again.
        void RouteStart(int index, DelegatedRoute.ActionSpec a)
        {
            Action<string> done = delegate(string code) { RouteGuard(delegate { RouteActionDone(index, a, code); }); };
            Settings saved = Settings.Load();
            if (Occupied || series != null || autopilotOrphan != null || autopilotOrphanUnknown) { done("REFUSED:BUSY"); return; }
            if (NewRunsBlocked) { done("REFUSED:NEW_RUNS_BLOCKED"); return; }
            string target = saved.AutopilotMo2Root;
            if (saved.Invalid || string.IsNullOrEmpty(target) || !Path.IsPathRooted(target) || !Settings.IsMo2(target)) { done("REFUSED:TARGET"); return; }
            try { if (!Path.IsPathRooted(a.Downloads) || !Directory.Exists(a.Downloads)) { throw new IOException(); } AutopilotRun.PlainFolders(a.Downloads, false); }
            catch (Exception) { done("REFUSED:DOWNLOADS"); return; }
            string seven = Environment.GetEnvironmentVariable("MODOPS_7Z_ROOT");
            if (string.IsNullOrEmpty(seven)) { seven = Path.Combine(Places.Data, "tools", "7zip"); }
            if (!Directory.Exists(seven)) { done("REFUSED:TOOLS"); return; }
            AutopilotRun.Session s = AutopilotRun.NewObservedSession(Places.Data, target, a.Downloads, DateTime.UtcNow);
            if (AutopilotRun.PendingStop(Places.Data).Pending) { done("REFUSED:OWNER_STOP"); return; }
            if (!AutopilotRun.Fresh(s)) { done("REFUSED:ROUTE_STATE"); return; }
            object ticket = AutopilotStartToken();
            ReadAutopilotStatus(delegate(int exit, Dictionary<string, object> status) { RouteGuard(delegate {
                string problem = RouteAbort(ticket) ? "REFUSED:OWNER_STOP" : routeContext.LateCheck();
                if (problem == null)
                {
                    problem = exit == AutopilotRun.StatusBusy ? "REFUSED:BUSY" : exit != 0 ? "REFUSED:STATUS" : !AutopilotRun.StartAllowed(status) ? "REFUSED:NOT_HONOURED" :
                        AutopilotOccupied ? "REFUSED:BUSY" : AutopilotRun.PendingStop(Places.Data).Pending ? "REFUSED:OWNER_STOP" : !AutopilotRun.Fresh(s) ? "REFUSED:ROUTE_STATE" : DelegatedRoute.GateStatus(status);
                }
                if (problem != null) { done(problem); return; }
                string stateFile = DelegatedRoute.StatePath(Places.Data, delegated.Request.RequestId, ++routeStateSeq);
                DelegatedRoute.EnsureFolder(DelegatedRoute.StateFolder(Places.Data));
                if (!RunModops("route-state --data " + Quote(Places.Data) + " --json " + Quote(stateFile), delegate(int stateExit) { RouteGuard(delegate {
                    string refusal = RouteAbort(ticket) ? "REFUSED:OWNER_STOP" : routeContext.LateCheck();
                    DelegatedRoute.RouteVerdict verdict = null;
                    DelegatedRoute.RouteStateDoc doc = stateExit == 0 ? DelegatedRoute.ReadRouteStateFile(stateFile) : null;
                    if (refusal == null) { verdict = DelegatedRoute.RouteCheck(routeContext, doc); refusal = verdict.Code; }
                    if (refusal != null) { done(refusal); return; }
                    ReadDedicatedCheck(target, false, delegate(int dedicatedExit, byte[] dedicatedBytes) { RouteGuard(delegate {
                        string stop = RouteAbort(ticket) ? "REFUSED:OWNER_STOP" : routeContext.LateCheck();
                        if (stop == null && dedicatedExit == AutopilotRun.StatusBusy) { stop = "REFUSED:ROUTE_STATE"; }
                        bool dedicatedOk = dedicatedExit == 0 && DedicatedMark.CheckPassed(dedicatedBytes, target);
                        if (stop == null && !dedicatedOk) { stop = "REFUSED:DEDICATED"; }
                        if (stop != null) { done(stop); return; }
                        LaunchRecovery.Marker pending;
                        stop = RouteAbort(ticket) ? "REFUSED:OWNER_STOP" : routeContext.LateCheck();
                        if (stop == null) {
                            stop = NewRunsBlocked ? "REFUSED:NEW_RUNS_BLOCKED" : AutopilotRun.PendingStop(Places.Data).Pending ? "REFUSED:OWNER_STOP" : !AutopilotRun.Fresh(s) ? "REFUSED:ROUTE_STATE" :
                                AutopilotRun.ObservedGuard(status, dedicatedOk, File.Exists(Places.Baseline), AutopilotOccupied, HasAutopilotSeries) != null ? "REFUSED:GUARD" :
                                !RouteSavedRootIs(target) ? "REFUSED:TARGET" : LaunchRecovery.ReadMarker(target, out pending) != LaunchRecovery.MarkerKind.Absent ? "REFUSED:RESTORE_PENDING" : null;
                        }
                        if (stop != null) { done(stop); return; }
                        int number = routeContext.Audit.Next();
                        Dictionary<string, object> checks = new Dictionary<string, object> { { "route_state_run", doc.RunId }, { "skse64_sha256", doc.SkseSha }, { "summary_sha256", verdict.SummarySha }, { "presses_sha256", verdict.Base.PressesSha256 } };
                        if (!routeContext.Intent(number, "start_observed", checks, s.RunDir, "absent", null)) { done("FAILED:AUDIT"); return; }
                        s.StartedBy = AutopilotRun.RouteStart; s.RequestId = delegated.Request.RequestId; s.AnchorBase = verdict.Base;
                        if (StartAutopilot(s)) { routeDispatched = true; routeContext.Outcome(number, "start_observed", checks, s.RunDir, "absent", null, null, "DISPATCHED"); done(null); }
                        else { routeContext.Outcome(number, "start_observed", checks, s.RunDir, "absent", null, null, "FAILED:START"); done("FAILED:START"); }
                    }); });
                }); })) { done("REFUSED:BUSY"); }
            }); });
        }

        // The result is written once: after the last action, at the first refusal or failure, or at DISPATCHED. It carries the two process-wide flags. exit_when_done then closes the
        // window through Close() once nothing is open.
        void FinishRequest(string code)
        {
            if (requestFinished || delegated == null) { return; }
            requestFinished = true;
            if (DelegatedRoute.TryWriteResult(Places.Data, delegated.Request.RequestId, delegated.Request.Sha256, code, routeCodes, routeDispatched, pressUnrecorded, stopEntryFailed, Log)) { requestResultWritten = true; }
            Environment.ExitCode = code == "OK" || code == "DISPATCHED" ? 0 : code.StartsWith("REFUSED", StringComparison.Ordinal) ? 4 : 5;
            SetState(code);
            if (requestResultWritten) { ScheduleRouteClose(); }
        }

        // After the result, a 2 s timer checks for up to 30 minutes and closes through Close() only when the launcher is idle, no run, orphan or callback remains, no alarm was logged
        // by this process and the UI thread owns no visible top-level window other than the main form (a MessageBox or a folder dialog is one). Never Environment.Exit.
        void ScheduleRouteClose()
        {
            if (delegated == null || !delegated.Request.ExitWhenDone || routeCloseTimer != null) { return; }
            DateTime until = DateTime.UtcNow.AddMinutes(30);
            routeCloseTimer = new System.Windows.Forms.Timer { Interval = 2000 };
            routeCloseTimer.Tick += delegate
            {
                if (IsDisposed || Disposing || DateTime.UtcNow > until) { routeCloseTimer.Stop(); return; }
                bool alarm = NewRunsBlocked || StopUnrecorded || (autopilotSession != null && autopilotSession.Finished && AutopilotRun.Alarm(autopilotSession));
                bool live = autopilotRunning || autopilotOrphan != null || autopilotOrphanUnknown || series != null;
                int others = DelegatedRoute.OtherVisibleWindows(DelegatedRoute.WindowApi, DelegatedRoute.CurrentThreadId(), Handle);
                if (!DelegatedRoute.CloseAllowed(Occupied, live, alarm, others)) { return; }
                routeCloseTimer.Stop();
                routeClosing = true;
                Close();
            };
            routeCloseTimer.Start();
        }

        // ------------------------------------------------------------------ automation

        // Whether this run includes runtime QA: asked for, possible, and safe for formal saves.
        bool RuntimeWanted()
        {
            Settings s = Settings.Load();
            bool runtime = Flag("runtime", true) && Settings.SystemOneOk(s.SystemOneDir) && File.Exists(Places.Baseline);
            if (runtime && !Settings.UsesLocalSaves(s.Mo2Root, Rules.Profiles()[0])) { Log(Lang.T("qa.notisolated")); runtime = false; }
            return runtime;
        }

        void RunAuto()
        {
            bool runtime = RuntimeWanted();
            string auto = "auto" + (runtime ? "" : " --no-runtime");
            StartCycle(auto, auto, "open-downloads", null, runtime);
        }

        // Drives one update cycle to its end: `first` starts it, `resume` continues it after manual downloads or a deferral,
        // `open` opens the Nexus pages it waits for, `file` is its cycle.json (null: the newest under AutoRoot). Only one
        // cycle at a time: a second start while one runs or waits must not take over its routing (review 2026-09-28).
        void StartCycle(string first, string resume, string open, string file, bool runtime)
        {
            if (Occupied) { Log(Lang.T("busy")); return; }
            StopWatching();
            needsYouInARow = 0;
            cycleResume = resume; cycleOpen = open; cycleFile = file;
            lastRunWithoutRuntime = !runtime;
            // Owned only once the command is really on its way; a precondition failure (no Python, invalid settings) would
            // otherwise leave a cycle that nothing drives and every later start refused (review 2026-09-28). AfterCycle runs
            // on this thread after the command ends, so setting autoMode here is in time.
            if (RunModops(first, AfterCycle)) { autoMode = true; }
        }

        void RunCycleAgain()
        {
            if (running != null) { return; }
            StopWatching();
            if (!RunModops(cycleResume, AfterCycle)) { autoMode = false; SetState(Lang.T("state.failed")); }
        }

        void AfterCycle(int code)
        {
            if (!autoMode) { return; }
            switch (code)
            {
                case 0:
                    autoMode = false; needsYouInARow = 0;
                    SetState(Lang.T("state.done"));
                    if (cycleFile == null) { ScheduleRepeat(); }
                    break;
                case 3:  // the cycle waits for a person: usually Nexus files only the website hands out
                    if (needsYouInARow++ == 0) { RunModops(cycleOpen, delegate { WaitForDownloads(); }); } else { WaitForDownloads(); }
                    break;
                case 4:
                    if (lastRunWithoutRuntime && !CycleHasDeferredStage(cycleFile))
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

        // True when the cycle has a stage that ended DEFER (a rate limit, the game running): worth retrying. A cycle whose
        // remaining stages were only parked (--no-runtime) has none (review 2026-09-28). Unreadable
        // counts as parked, so automation stops rather than loops.
        bool CycleHasDeferredStage(string file)
        {
            if (file == null)
            {
                if (!Directory.Exists(AutoRoot)) { return false; }
                string[] runs = Directory.GetDirectories(AutoRoot);
                Array.Sort(runs, StringComparer.Ordinal);
                for (int i = runs.Length - 1; i >= 0 && file == null; i--)
                {
                    if (File.Exists(Path.Combine(runs[i], "cycle.json"))) { file = Path.Combine(runs[i], "cycle.json"); }
                }
                if (file == null) { return false; }
            }
            Dictionary<string, object> cycle = Json.ReadObject(file);
            object stages;
            if (cycle == null || !cycle.TryGetValue("stages", out stages) || !(stages is System.Collections.ArrayList)) { return false; }
            foreach (object o in (System.Collections.ArrayList)stages)
            {
                Dictionary<string, object> stage = o as Dictionary<string, object>;
                if (stage != null && Json.Str(stage, "status") == "DEFER") { return true; }
            }
            return false;
        }

        void WaitForDownloads()
        {
            if (!autoMode) { return; }
            SetState(Lang.T("state.waitdl"));
            if (!Flag("watch", true)) { autoMode = false; return; }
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
                if (settled || (DateTime.Now - since).TotalMinutes >= 15) { poll.Stop(); poll.Dispose(); RunCycleAgain(); }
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
            int hours = Number("repeat_hours", 0);
            if (hours <= 0) { return; }
            repeatTimer.Interval = hours * 3600 * 1000;
            repeatTimer.Start();
            Log(Lang.F("state.next", DateTime.Now.AddHours(hours).ToString("g")));
        }

        // ------------------------------------------------------------------ runtime QA

        // The one-click automated checks (QaSuite): launch 1 loads the newest QA save, walks and saves; launch 2 continues it with
        // the combat and stability scenarios; qa-roundtrip then checks launch 2 loaded launch 1's last save. Each step starts only
        // after the previous one passed, and each launch passes Invoke-QaLaunch's owner-presence gate itself; the run folder's
        // suite.json records every attempt. Not the full runtime acceptance: it never enables the profile sync.
        void RunFullQa()
        {
            // a rejected request leaves no evidence behind (review 2026-09-28): ownership first, then the folder
            if (Occupied) { Log(Lang.T("busy")); ShowLog(); return; }
            Settings s = Settings.Load();
            string qa = Rules.Profiles()[0];
            if (!Settings.SystemOneOk(s.SystemOneDir) || !File.Exists(Places.Baseline) || qa.Length == 0) { Log(Lang.T("qa.needs")); ShowLog(); return; }
            if (!Settings.UsesLocalSaves(s.Mo2Root, qa)) { Log(Lang.T("qa.notisolated")); ShowLog(); return; }
            string dir = NewRunFolder(Path.Combine(Places.Evidence, "qa"));
            QaSuiteRun run = new QaSuiteRun(dir, qa, Path.GetFullPath(s.Mo2Root));
            // which instance and profiles this run judges (review 2026-09-28), and the summary that marks the folder as these
            // checks from the start, so the sync never takes it for a single launch
            Json.WriteObject(Path.Combine(dir, QaBinding), new Dictionary<string, object> {
                { "mo2_root", run.Mo2Root }, { "qa_profile", qa }, { "formal_profile", Rules.Profiles()[1] } });
            WriteSuiteSummary(run);
            suite = run;
            Log("▶ " + Lang.T("qa.title"));
            if (!StartSuiteStep(run))
            {
                // nothing started: a rejected request leaves no evidence behind
                suite = null;
                try { Directory.Delete(dir, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
            }
        }

        // Starts the run's current step into a folder or file that must not exist yet; false when it could not start (nothing
        // will call back). The launches use the root the binding names and keep Invoke-QaLaunch's owner-presence gate.
        bool StartSuiteStep(QaSuiteRun run)
        {
            Log("▶ " + Lang.T("qa.step." + (run.Step + 1)) + (run.Attempt > 1 ? Lang.F("qa.attempt", run.Attempt) : ""));
            string where = run.Current;
            if (File.Exists(where) || Directory.Exists(where)) { Log(Lang.F("qa.folderexists", where)); return false; }
            Action<int> exited = delegate(int code) { SuiteExited(run, code); };
            suiteStepStarting = true;
            try
            {
                if (run.Step == 2)
                {
                    return RunModops("--mo2 " + Quote(run.Mo2Root) + " qa-roundtrip --before \"" + run.LaunchResult(0) + "\" --after \"" + run.LaunchResult(1) +
                                     "\" --profile \"" + run.Profile + "\" --json \"" + where + "\"", exited);
                }
                string[] pilots = run.Step == 0 ? QaSuite.FirstPilots : QaSuite.SecondPilots;
                string ps = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "WindowsPowerShell", "v1.0", "powershell.exe");
                string script = Path.Combine(Places.Root, "scripts", "runtime", "Invoke-QaLaunch.ps1");
                string args = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File \"" + script + "\" -ProfileName \"" + run.Profile + "\" -OutDir \"" + where +
                              "\" -FormalSavesBaseline \"" + Places.Baseline + "\" -Pilot \"" + string.Join("|", pilots) + "\"";
                Dictionary<string, string> pinned = new Dictionary<string, string> { { "MODOPS_MO2_ROOT", run.Mo2Root } };
                return RunProcess(ps, args, "Invoke-QaLaunch.ps1 " + run.Profile + " " + string.Join("|", pilots), exited, false, pinned);
            }
            finally { suiteStepStarting = false; }
        }

        void SuiteExited(QaSuiteRun run, int code)
        {
            if (run != suite) { return; }  // the run already ended (the window is closing)
            string step = Lang.T("qa.step." + (run.Step + 1));
            string next = run.AfterExit(code);
            Log(step + "：" + Lang.T("qa.status." + run.LastStatus));
            WriteSuiteSummary(run);
            if (next == "retry")
            {
                // nothing started: the same step again in a new folder once the owner may have stepped away
                SetState(Lang.T("qa.waitidle"));
                Log(Lang.T("qa.waitidle"));
                suiteWaiting = run;
                suiteTimer.Interval = QaSuite.RetryMinutes * 60 * 1000; suiteTimer.Start();
                return;
            }
            if (next == "next") { ContinueSuite(run); } else { FinishSuite(run); }
        }

        // Starts the run's next step or attempt; one that cannot start ends the run as FAIL.
        void ContinueSuite(QaSuiteRun run)
        {
            if (!StartSuiteStep(run)) { run.CouldNotStart(); FinishSuite(run); }
        }

        void WriteSuiteSummary(QaSuiteRun run)
        {
            try { Json.WriteObject(Path.Combine(run.Dir, QaSuite.SummaryFile), run.Summary()); }
            catch (IOException ex) { Log(ex.Message); }
            catch (UnauthorizedAccessException ex) { Log(ex.Message); }
        }

        void FinishSuite(QaSuiteRun run)
        {
            if (run != suite) { return; }
            suite = null;
            suiteWaiting = null;
            suiteTimer.Stop();
            WriteSuiteSummary(run);
            string text = Lang.F("qa.result", Lang.T("qa.status." + run.Status), run.Dir);
            Log(text);
            SetState(text);
            if (run.Status != "PASS") { ShowLog(); }
        }

        // The legacy single observed launch (QA page, advanced): 7ff06f03's RunQa with no scenario picked and the same checks. Its
        // folder is a single launch, which the sync judges as before (QaObserved).
        void RunQa()
        {
            // a rejected request leaves no evidence behind (review 2026-09-28): ownership first, then the folder
            if (Occupied) { Log(Lang.T("busy")); ShowLog(); return; }
            Settings s = Settings.Load();
            string qa = Rules.Profiles()[0];
            if (!Settings.SystemOneOk(s.SystemOneDir) || !File.Exists(Places.Baseline) || qa.Length == 0) { Log(Lang.T("qa.needs")); ShowLog(); return; }
            if (!Settings.UsesLocalSaves(s.Mo2Root, qa)) { Log(Lang.T("qa.notisolated")); ShowLog(); return; }
            string root = Path.GetFullPath(s.Mo2Root);
            string outDir = NewRunFolder(Path.Combine(Places.Evidence, "qa"));
            Json.WriteObject(Path.Combine(outDir, QaBinding), QaObserved.Binding(root, qa, Rules.Profiles()[1]));
            string ps = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "WindowsPowerShell", "v1.0", "powershell.exe");
            string script = Path.Combine(Places.Root, "scripts", "runtime", "Invoke-QaLaunch.ps1");
            // the launch uses the root its binding names, not whatever the settings file says when PowerShell reads it
            Dictionary<string, string> pinned = new Dictionary<string, string> { { "MODOPS_MO2_ROOT", root } };
            Log("▶ " + Lang.T("qa.legacy.run"));
            if (!RunProcess(ps, QaObserved.Arguments(script, qa, outDir, Places.Baseline), "Invoke-QaLaunch.ps1 " + qa, null, false, pinned))
            {
                try { Directory.Delete(outDir, true); } catch (IOException) { } catch (UnauthorizedAccessException) { }
            }
        }

        // A new, empty run folder under root: the UTC time to the millisecond, with a counter should two requests meet.
        static string NewRunFolder(string root)
        {
            string stamp = DateTime.UtcNow.ToString("yyyyMMddTHHmmssfffZ");
            for (int i = 0; ; i++)
            {
                string dir = Path.Combine(root, i == 0 ? stamp : stamp + "-" + i);
                if (Directory.Exists(dir)) { continue; }
                Directory.CreateDirectory(dir);
                if (Directory.GetFileSystemEntries(dir).Length == 0) { return dir; }
            }
        }

        const string QaBinding = QaObserved.BindingFile;  // written by RunFullQa and RunQa into the run folder

        // ------------------------------------------------------------------ helpers

        public bool Flag(string key, bool fallback)
        {
            object v;
            return state.TryGetValue(key, out v) && v is bool ? (bool)v : fallback;
        }

        public void SetFlag(string key, object value)
        {
            state[key] = value;
            LauncherState.Save(state);
        }

        int Number(string key, int fallback)
        {
            object v;
            return state.TryGetValue(key, out v) && v is int ? Math.Max(0, Math.Min(168, (int)v)) : fallback;
        }

        [System.Runtime.InteropServices.DllImport("user32.dll")]
        static extern bool SetProcessDPIAware();

        // `SkyrimModOps.exe --delegate <request.json>`: the path after the switch ("" when it is missing); null for an ordinary start.
        static string DelegatedArgument(string[] args)
        {
            for (int i = 1; i < args.Length; i++)
            {
                if (string.Equals(args[i], "--delegate", StringComparison.Ordinal)) { return i + 1 < args.Length ? args[i + 1] : ""; }
            }
            return null;
        }

        // Before the mutex, with no write but the early result: not a checkout (DevMode), the environment CreateEnvironmentBlock(own token) builds, no job, and a plain request file
        // directly in the requests folder that parses as the closed request. A refusal writes delegation\results\<request_id>.early-<utc>-<pid>.json when a valid request_id was
        // parsed, sets the exit code 4 and returns null.
        static DelegatedRoute.Startup DelegatedStartup(string requestPath)
        {
            string refusal = null;
            List<string> names = null;
            if (Places.FindCheckout() != null) { refusal = "DEV_MODE"; }
            else
            {
                Dictionary<string, string> expected = DelegatedRoute.ExpectedEnvironment();
                if (expected == null) { refusal = "ENVIRONMENT"; }
                else
                {
                    names = DelegatedRoute.EnvironmentDifferences(DelegatedRoute.CurrentEnvironment(), expected);
                    if (names.Count > 0) { refusal = "ENVIRONMENT"; }
                }
                if (refusal == null && !DelegatedRoute.NotInJob()) { refusal = "JOB"; }
            }
            byte[] bytes;
            string fileRefusal = DelegatedRoute.ReadRequestFile(Places.Data, requestPath, out bytes);
            DelegatedRoute.Request request = refusal == null && fileRefusal == null ? DelegatedRoute.ParseRequest(bytes) : null;
            if (refusal == null && request == null) { refusal = "REQUEST"; }
            if (refusal != null)
            {
                DelegatedRoute.TryWriteSideResult(Places.Data, bytes == null ? null : DelegatedRoute.PeekRequestId(bytes), "early", "REFUSED:" + refusal, refusal == "ENVIRONMENT" ? names : null);
                Environment.ExitCode = 4;
                return null;
            }
            return new DelegatedRoute.Startup { RequestPath = requestPath, Request = request };
        }

        [STAThread]
        public static void Main()
        {
            SetProcessDPIAware();  // crisp text on high-DPI screens instead of a stretched bitmap
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            DelegatedRoute.Startup startup = null;
            string requestPath = DelegatedArgument(Environment.GetCommandLineArgs());
            if (requestPath != null) { startup = DelegatedStartup(requestPath); if (startup == null) { return; } }
            using (LauncherMutex instance = new LauncherMutex())
            {
                if (!instance.Acquired)
                {
                    if (startup != null) { DelegatedRoute.TryWriteSideResult(Places.Data, startup.Request.RequestId, "busy", "REFUSED:BUSY"); Environment.ExitCode = 3; return; }
                    MessageBox.Show(Lang.Both("ap.window"), "Skyrim ModOps"); return;
                }
                Application.Run(new MainForm(startup));
            }
        }
    }
}
