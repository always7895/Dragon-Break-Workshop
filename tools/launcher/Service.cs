using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Text;
using System.Threading;
using System.Management;
using System.Xml;
using System.Windows.Forms;

namespace DragonBreak {
    internal sealed class ServiceOptions {
        internal string Queue = @"D:\t\runner";
        internal string Worktree = @"D:\t\verify-wt";
        internal string Profile = "ModOps-Main";
        internal int WaitSeconds = 900;

        internal static ServiceOptions Read(Dictionary<string, object> local) {
            var options = new ServiceOptions();
            object raw;
            if (!local.TryGetValue("service", out raw)) return options;
            var data = raw as Dictionary<string, object>;
            if (data == null) throw new InvalidDataException("local-settings.service must be an object");
            if (data.TryGetValue("queue", out raw)) options.Queue = ReadPath(raw, "queue");
            if (data.TryGetValue("worktree", out raw)) options.Worktree = ReadPath(raw, "worktree");
            if (data.TryGetValue("profile", out raw)) {
                options.Profile = raw as string;
                if (String.IsNullOrWhiteSpace(options.Profile) ||
                    options.Profile.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
                    options.Profile.Contains("\\") || options.Profile.Contains("/") ||
                    options.Profile == "." || options.Profile == "..")
                    throw new InvalidDataException("local-settings.service.profile is invalid");
            }
            if (data.TryGetValue("wait_seconds", out raw)) {
                if (raw == null || !Int32.TryParse(Convert.ToString(raw), out options.WaitSeconds) ||
                    options.WaitSeconds < 0 || options.WaitSeconds > 86400)
                    throw new InvalidDataException("local-settings.service.wait_seconds must be 0..86400");
            }
            return options;
        }
        private static string ReadPath(object raw, string name) {
            string value = raw as string;
            if (String.IsNullOrWhiteSpace(value) || !Path.IsPathRooted(value) ||
                value.IndexOfAny(Path.GetInvalidPathChars()) >= 0)
                throw new InvalidDataException("local-settings.service." + name + " must be an absolute path");
            return Path.GetFullPath(value);
        }
    }

    // The manual UI and background verifier use a single ownership token.
    internal sealed class GoGate {
        private readonly object sync = new object();
        private string holder;
        internal string Holder { get { lock (sync) return holder; } }
        internal bool TryClaim(string owner) {
            lock (sync) {
                if (holder != null) return false;
                holder = owner; return true;
            }
        }
        internal void Release(string owner) {
            lock (sync) {
                if (holder != owner)
                    throw new InvalidOperationException("go ownership mismatch: " + owner);
                holder = null;
            }
        }
    }

    // schtasks is read-only except when the owner explicitly saves a changed checkbox.
    // An argument vector is maintained separately from Windows CreateProcess quoting.
    internal static class StartupTask {
        internal const string Name = "DragonBreak Verification Service";
        internal sealed class Reply {
            internal int Code; internal string Output;
            internal Reply(int code, string output) { Code = code; Output = output ?? ""; }
        }
        internal static string[] QueryArgs() {
            return new[] { "/Query", "/TN", Name, "/XML" };
        }
        internal enum TaskState { Missing, Matched, Mismatch, Unknown }
        internal static TaskState Inspect(Func<string[], Reply> run, string executable) {
            Reply reply = run(QueryArgs());
            if (reply.Code != 0) {
                string message = reply.Output.ToLowerInvariant();
                if (message.Contains("cannot find") || message.Contains("not found") ||
                    message.Contains("找不到") || message.Contains("不存在"))
                    return TaskState.Missing;
                return TaskState.Unknown;
            }
            try {
                var xml = new XmlDocument();
                xml.XmlResolver = null;
                xml.LoadXml(reply.Output);
                XmlNodeList commands = xml.GetElementsByTagName("Command", "*");
                XmlNodeList parameters = xml.GetElementsByTagName("Arguments", "*");
                if (commands.Count != 1 || parameters.Count != 1) return TaskState.Mismatch;
                string command = commands[0].InnerText.Trim().Trim('"');
                string argument = parameters[0].InnerText.Trim();
                if (!Path.IsPathRooted(command) || !Path.IsPathRooted(executable))
                    return TaskState.Mismatch;
                return String.Equals(Path.GetFullPath(command), Path.GetFullPath(executable),
                                     StringComparison.OrdinalIgnoreCase) &&
                       argument == "--service" ? TaskState.Matched : TaskState.Mismatch;
            } catch (XmlException) { return TaskState.Unknown; }
            catch (ArgumentException) { return TaskState.Unknown; }
        }
        internal static string[] RegisterArgs(string exe, string account) {
            if (!Path.IsPathRooted(exe) || String.IsNullOrWhiteSpace(account))
                throw new ArgumentException("absolute exe and current user required");
            return new[] { "/Create", "/SC", "ONLOGON", "/TN", Name,
                "/TR", "\"" + exe + "\" --service", "/RL", "HIGHEST",
                "/RU", account, "/IT", "/F" };
        }
        internal static string[] DeleteArgs() {
            return new[] { "/Delete", "/TN", Name, "/F" };
        }
        internal static string CurrentUser {
            get { return Environment.UserDomainName + "\\" + Environment.UserName; }
        }
        internal static string EncodeArgs(string[] args) {
            var values = new List<string>();
            foreach (string arg in args) values.Add(AddModsDialog.Quote(arg));
            return String.Join(" ", values.ToArray());
        }
        internal static Reply Run(string[] args) {
            var psi = new ProcessStartInfo("schtasks.exe", EncodeArgs(args));
            psi.UseShellExecute = false; psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true; psi.RedirectStandardError = true;
            using (var process = Process.Start(psi)) {
                var stdout = process.StandardOutput.ReadToEndAsync();
                var stderr = process.StandardError.ReadToEndAsync();
                if (!process.WaitForExit(15000)) {
                    try { process.Kill(); } catch (InvalidOperationException) { }
                    throw new IOException("schtasks timed out");
                }
                return new Reply(process.ExitCode, stdout.Result + stderr.Result);
            }
        }
        internal static bool? Registered(Func<string[], Reply> run) {
            Reply reply = run(QueryArgs());
            if (reply.Code == 0) return true;
            string output = reply.Output.ToLowerInvariant();
            if (output.Contains("cannot find") || output.Contains("not found") ||
                output.Contains("找不到") || output.Contains("不存在"))
                return false;
            return null; // permission or unexpected error: never silently uncheck
        }
        internal static void Set(bool register, string executable,
                                 Func<string[], Reply> run) {
            string[] args = register ? RegisterArgs(executable, CurrentUser) : DeleteArgs();
            Reply reply = run(args);
            if (reply.Code != 0)
                throw new IOException("Task Scheduler refused the owner change: " + reply.Output);
            TaskState actual = Inspect(run, executable);
            if (register ? actual != TaskState.Matched : actual != TaskState.Missing)
                throw new IOException("Task Scheduler could not verify the requested exe and state");
        }
    }

    // The same taskkill /PID /T /F path used by the manual UI: never add a
    // second force-kill mechanism. The UI warns about unrolled-back snapshots.
    internal static class GoStop {
        internal static bool StopTree(Process process) {
            try {
                if (process.HasExited) return true;
                var psi = new ProcessStartInfo("taskkill",
                    "/PID " + process.Id + " /T /F") {
                    CreateNoWindow = true, UseShellExecute = false,
                    RedirectStandardOutput = true, RedirectStandardError = true
                };
                using (Process killer = Process.Start(psi)) {
                    if (!killer.WaitForExit(25000)) killer.Kill();
                }
                return process.WaitForExit(25000);
            }
            catch (InvalidOperationException) {
                try { return process.HasExited; } catch { return false; }
            }
            catch (Exception) { return false; }
        }
    }

    internal sealed class VerificationRunner {
        private readonly ServiceOptions options;
        private readonly GoGate gate;
        private readonly Func<ProcessStartInfo> factory;
        private readonly object outputLock = new object();
        private Process active;
        private StreamWriter output;
        private FileStream queueLock;
        private string logFile, exitFile, claimedRequest;
        private int runs, completedCode;
        private bool stoppedRecorded, ledgerPending, exitWritten;
        private bool forcedByOwner, logWriteFailed, shutdownNoted;
        internal Func<bool> LegacyRunning;
        internal Action<string, string> AppendFault;
        internal Action<string> ExitFault;
        internal Action<string> ChildLineFault;
        internal bool Enabled { get; private set; }
        internal bool Running { get { return active != null || ledgerPending; } }
        internal string Status { get; private set; }
        internal int Runs { get { return runs; } }
        internal bool StoppedByFile { get; private set; }
        internal event EventHandler Changed;

        internal VerificationRunner(ServiceOptions settings, GoGate ownership,
                                    Func<ProcessStartInfo> processFactory = null) {
            options = settings; gate = ownership;
            factory = processFactory ?? RealCommand;
            LegacyRunning = DetectLegacyRunner;
            Status = "自動驗證未啟動";
        }
        private void ChangedNow() {
            if (Changed != null) Changed(this, EventArgs.Empty);
        }
        private void SetStatus(string value) {
            if (Status == value) return;
            Status = value; ChangedNow();
        }
        private ProcessStartInfo RealCommand() {
            if (!File.Exists(Path.Combine(options.Worktree, "tools", "modops.py")))
                throw new IOException("verification worktree lacks tools/modops.py");
            string[] python = PythonFinder.Find();
            if (python == null) throw new IOException("Python 3 unavailable for verification service");
            var psi = new ProcessStartInfo(python[0], python[1] +
                "-B -u tools\\modops.py go --profile " +
                AddModsDialog.Quote(options.Profile) +
                " --wait-seconds " + options.WaitSeconds.ToString(CultureInfo.InvariantCulture));
            psi.WorkingDirectory = options.Worktree;
            return psi;
        }
        private string RunnerLog { get { return Path.Combine(options.Queue, "runner.log"); } }
        private static bool DetectLegacyRunner() {
            // If WMI is unavailable, do not consume: an elevated legacy runner
            // could be hidden from this process.
            try {
                using (var query = new ManagementObjectSearcher(
                    "SELECT CommandLine FROM Win32_Process WHERE Name='powershell.exe' OR Name='pwsh.exe'"))
                using (var rows = query.Get()) {
                    foreach (ManagementObject row in rows) {
                        string cmd = Convert.ToString(row["CommandLine"]) ?? "";
                        if (cmd.IndexOf("go-runner.ps1", StringComparison.OrdinalIgnoreCase) >= 0)
                            return true;
                    }
                }
                return false;
            } catch (Exception) { return true; }
        }
        private void Append(string file, string line) {
            // Retry without locking out the legacy PowerShell append. The
            // interceptor is test-only and never invokes a real runner.
            for (int attempt = 0; attempt < 10; attempt++) {
                try {
                    if (AppendFault != null) AppendFault(file, line);
                    using (var stream = new FileStream(file, FileMode.Append,
                            FileAccess.Write, FileShare.ReadWrite))
                    using (var writer = new StreamWriter(stream, new UTF8Encoding(true))) {
                        writer.NewLine = "\n"; writer.WriteLine(line);
                    }
                    return;
                } catch (IOException) {
                    if (attempt == 9) throw;
                } catch (UnauthorizedAccessException) {
                    if (attempt == 9) throw;
                }
                Thread.Sleep(200);
            }
        }
        private void ReleaseQueueLock() {
            FileStream held = queueLock; queueLock = null;
            if (held != null) held.Dispose();
        }
        internal void Enable() {
            if (Enabled || Running) return;
            try {
                Directory.CreateDirectory(options.Queue);
                queueLock = new FileStream(Path.Combine(options.Queue, "service.lock"),
                    FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
                if (LegacyRunning()) {
                    SetStatus("舊 runner 仍在執行"); ReleaseQueueLock(); return;
                }
                Append(RunnerLog, "[runner] started " + DateTime.Now + ", elevated");
                Enabled = true; StoppedByFile = false; stoppedRecorded = false;
                SetStatus("自動驗證：等待 request");
            } catch (Exception ex) {
                Enabled = false;
                ReleaseQueueLock();
                SetStatus("自動驗證：服務鎖定或日誌不可用 " + ex.Message);
            }
        }
        internal void Disable() { DisableCore(false); }
        private void DisableCore(bool fromFile) {
            if (!Enabled) return;
            Enabled = false;
            if (fromFile) StoppedByFile = true;
            if (!Running) { RecordStopped(); ReleaseQueueLock(); }
            SetStatus(!Running ? "自動驗證：已停止" : "自動驗證：執行完本次後停止");
        }
        private void RecordStopped() {
            if (stoppedRecorded) return;
            try {
                Append(RunnerLog, "[runner] stopped " + DateTime.Now);
                stoppedRecorded = true;
            } catch (Exception) { SetStatus("自動驗證：停止日誌待重試"); }
        }
        private static string Stamp() { return DateTime.Now.ToString("yyyyMMdd-HHmmss"); }
        private string UniqueStamp() {
            string stamp = Stamp(), candidate = stamp; int duplicate = 0;
            while (File.Exists(Path.Combine(options.Queue, "run-" + candidate + ".log")) ||
                   File.Exists(Path.Combine(options.Queue, "run-" + candidate + ".exit"))) {
                duplicate++; candidate = stamp + "-" + duplicate.ToString("D2");
            }
            return candidate;
        }
        internal void Poll(bool allowConsume = true) {
            if (ledgerPending) {
                FlushCompletion();
                if (ledgerPending) return;
            }
            if (active != null) {
                bool exited;
                try { exited = active.HasExited; }
                catch (InvalidOperationException) { exited = true; }
                if (exited) Finish();
                if (Running) return;
            }
            if (!Enabled) {
                if (!stoppedRecorded && queueLock != null) RecordStopped();
                return;
            }
            if (!allowConsume || queueLock == null) return;
            if (File.Exists(Path.Combine(options.Queue, "stop"))) {
                DisableCore(true); return;
            }
            if (LegacyRunning()) {
                SetStatus("舊 runner 仍在執行"); return;
            }
            string request = Path.Combine(options.Queue, "request");
            if (!File.Exists(request)) {
                SetStatus(gate.Holder == "manual" ?
                    "自動驗證：等待手動執行結束" : "自動驗證：等待 request");
                return;
            }
            if (!gate.TryClaim("service")) {
                SetStatus("自動驗證：等待手動執行結束"); return;
            }
            string reservedLog = null;
            bool ledgerStarted = false;
            try {
                var psi = factory(); // fails before consuming request
                psi.UseShellExecute = false; psi.CreateNoWindow = true;
                psi.RedirectStandardOutput = true; psi.RedirectStandardError = true;
                psi.StandardOutputEncoding = Encoding.UTF8;
                psi.StandardErrorEncoding = Encoding.UTF8;
                psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
                string stamp = UniqueStamp();
                reservedLog = Path.Combine(options.Queue, "run-" + stamp + ".log");
                string completed = Path.Combine(options.Queue, "run-" + stamp + ".exit");
                using (var reserved = new FileStream(reservedLog, FileMode.CreateNew,
                                                      FileAccess.Write, FileShare.Read)) { }
                int nextRun = runs + 1;
                // The controller must see this line before the request moves.
                Append(RunnerLog, "[runner] run " + nextRun + " -> " + reservedLog);
                runs = nextRun; logFile = reservedLog; exitFile = completed;
                ledgerStarted = true;
                claimedRequest = Path.Combine(options.Queue,
                    "request." + Process.GetCurrentProcess().Id.ToString(CultureInfo.InvariantCulture));
                File.Move(request, claimedRequest); // atomic, only winner starts go
                output = new StreamWriter(
                    new FileStream(reservedLog, FileMode.Append, FileAccess.Write,
                                   FileShare.ReadWrite), new UTF8Encoding(true)) {
                    AutoFlush = true, NewLine = "\n" };
                active = new Process { StartInfo = psi };
                active.OutputDataReceived += (sender, data) => WriteChildLine(data.Data);
                active.ErrorDataReceived += (sender, data) => WriteChildLine(data.Data);
                active.Start();
                try { OwnedJob.Assign(active); }
                catch {
                    try { if (!active.HasExited) active.Kill(); } catch (Exception) { }
                    throw; // refuse an unowned process
                }
                active.BeginOutputReadLine(); active.BeginErrorReadLine();
                File.Delete(claimedRequest);
                claimedRequest = null;
                SetStatus("自動驗證：執行中（第 " + runs + " 次）");
            } catch (Exception ex) {
                try {
                    if (active != null) {
                        try { if (!active.HasExited) active.Kill(); } catch (Exception) { }
                        active.Dispose(); active = null;
                    }
                    OwnedJob.Close();
                    lock (outputLock) {
                        if (output != null) { output.Dispose(); output = null; }
                    }
                    if (claimedRequest != null && File.Exists(claimedRequest) &&
                        !File.Exists(request)) File.Move(claimedRequest, request);
                    if (!ledgerStarted && reservedLog != null &&
                        File.Exists(reservedLog)) File.Delete(reservedLog);
                } catch (Exception) { /* retain claimed file for inspection */ }
                finally {
                    claimedRequest = null;
                    if (ledgerStarted) {
                        completedCode = -1; exitWritten = false; ledgerPending = true;
                        FlushCompletion();
                    } else {
                        logFile = null; exitFile = null;
                    }
                    SetStatus("自動驗證：啟動未完成 " + ex.Message);
                }
            } finally {
                // Never hold the UI's go token after a failed start.
                if (active == null && gate.Holder == "service")
                    gate.Release("service");
            }
        }
        private bool forcedNoted, snapshotNoted, logFailureNoted;
        private void WriteChildLine(string line) {
            if (line == null) return;
            lock (outputLock) {
                if (output != null) {
                    try {
                        if (ChildLineFault != null) ChildLineFault(line);
                        output.WriteLine(line);
                    }
                    catch (IOException) {
                        logWriteFailed = true;
                        // Same kill-on-close policy as the manual go path.
                        OwnedJob.Close();
                    }
                }
            }
        }
        private void Finish() {
            int code = -1;
            Process finished = active;
            try { finished.WaitForExit(); code = finished.ExitCode; }
            catch (Exception) { }
            finally {
                try {
                    lock (outputLock) {
                        if (output != null) { output.Dispose(); output = null; }
                    }
                } catch (Exception) { logWriteFailed = true; }
                try { finished.Dispose(); } catch (Exception) { }
                active = null;
                OwnedJob.Close();
                if (gate.Holder == "service") gate.Release("service");
                completedCode = code; exitWritten = false; ledgerPending = true;
            }
            FlushCompletion();
        }
        private void FlushCompletion() {
            if (!ledgerPending) return;
            try {
                if (!exitWritten) {
                    if (ExitFault != null) ExitFault(exitFile);
                    File.WriteAllText(exitFile,
                        completedCode.ToString(CultureInfo.InvariantCulture) + "\n",
                        Encoding.ASCII);
                    Append(RunnerLog, "[runner] run " + runs + " exit " +
                        completedCode.ToString(CultureInfo.InvariantCulture));
                    exitWritten = true;
                }
                if (logWriteFailed && !logFailureNoted) {
                    Append(RunnerLog, "[runner] run " + runs + " log write failed");
                    logFailureNoted = true;
                }
                if (forcedByOwner && !forcedNoted) {
                    Append(RunnerLog, "[runner] run " + runs + " stopped by owner (forced)");
                    forcedNoted = true;
                }
                if (forcedByOwner && !snapshotNoted) {
                    Append(RunnerLog, "[runner] snapshot restore hint: inspect the [snapshot] " +
                        "line in run-" + runs + " output; restore before a new go");
                    snapshotNoted = true;
                }
                ledgerPending = false;
                logFile = null; exitFile = null;
                forcedByOwner = false; logWriteFailed = false;
                forcedNoted = false; snapshotNoted = false; logFailureNoted = false;
                if (!Enabled) {
                    RecordStopped(); ReleaseQueueLock();
                    SetStatus("自動驗證：已停止");
                } else SetStatus("自動驗證：本次結束 " + completedCode);
            } catch (Exception) {
                // A completed run must remain visible until both .exit and the
                // controller-facing ledger line are durable.
                SetStatus("自動驗證：已結束，退出日誌待重試");
            }
        }
        internal void StopActiveForExit() {
            if (active == null || forcedByOwner) return;
            forcedByOwner = true;
            Process current = active;
            ThreadPool.QueueUserWorkItem(delegate { GoStop.StopTree(current); });
        }
        internal void NoteWindowsShutdown() {
            if (shutdownNoted) return;
            shutdownNoted = true;
            if (active != null || ledgerPending) {
                try {
                    Append(RunnerLog, "[runner] run " + runs +
                        " interrupted by Windows shutdown");
                } catch (Exception) { }
            }
            Disable();
        }
        internal void ReportPollFault(Exception error) {
            try { SetStatus("自動驗證：輪詢錯誤 " + error.GetType().Name); }
            catch (Exception) { }
        }
    }

    // Keeps a message pump alive even when --service never shows a main window.
    internal sealed class VerificationApplication : ApplicationContext {
        private readonly string root;
        private readonly bool serviceMode;
        private readonly GoGate gate = new GoGate();
        private readonly VerificationRunner runner;
        private readonly NotifyIcon tray;
        private readonly System.Windows.Forms.Timer timer;
        private readonly ActivationWindow activation;
        private LauncherForm window;
        private bool exiting, systemClosing;

        internal VerificationApplication(string repo, bool startAsService) {
            root = repo; serviceMode = startAsService;
            var options = LauncherSettings.Load(root, LauncherSettings.UserFile).Service;
            runner = new VerificationRunner(options, gate);
            runner.Changed += (sender, e) => {
                if (window != null && !window.IsDisposed) window.ServiceChanged();
                tray.Text = runner.Running ? "Dragon Break Workshop - verification running" :
                            runner.Enabled ? "Dragon Break Workshop - watching" :
                            "Dragon Break Workshop";
            };
            var menu = new ContextMenuStrip();
            menu.Items.Add("開啟 / Open", null, (s,e) => OpenWindow());
            menu.Items.Add("停止服務 / Stop service", null, (s,e) => runner.Disable());
            menu.Items.Add("強制停止本次驗證 / Force stop run", null, (s,e) => RequestForcedStop());
            menu.Items.Add("結束 / Exit", null, (s,e) => RequestExit());
            tray = new NotifyIcon { Icon = DragonMascot.CreateIcon(),
                Text = "Dragon Break Workshop", Visible = true, ContextMenuStrip = menu };
            tray.DoubleClick += (s,e) => OpenWindow();
            activation = new ActivationWindow(this);
            timer = new System.Windows.Forms.Timer { Interval = 1000 };
            timer.Tick += (s, e) => {
                try { runner.Poll(!exiting && !systemClosing); }
                catch (Exception ex) { runner.ReportPollFault(ex); }
                if ((exiting || (serviceMode && runner.StoppedByFile && window == null)) &&
                    !runner.Running) Shutdown();
            };
            timer.Start();
            if (startAsService) runner.Enable();
            else OpenWindow();
        }
        private sealed class ActivationWindow : NativeWindow {
            private readonly VerificationApplication owner;
            internal ActivationWindow(VerificationApplication app) {
                owner = app; CreateHandle(new CreateParams { Caption = "DragonBreakActivation" });
            }
            protected override void WndProc(ref Message message) {
                if (message.Msg == Program.ActivateMessage) { owner.OpenWindow(); return; }
                base.WndProc(ref message);
            }
        }
        private void OpenWindow() {
            if (window == null || window.IsDisposed) {
                window = new LauncherForm(root, false, runner, gate, serviceMode);
                window.FormClosing += (sender, e) => {
                    if (e.CloseReason == CloseReason.WindowsShutDown ||
                        e.CloseReason == CloseReason.TaskManagerClosing) {
                        systemClosing = true; runner.NoteWindowsShutdown(); return;
                    }
                    if (e.Cancel || exiting) return;
                    if (serviceMode || runner.Enabled || runner.Running) {
                        e.Cancel = true; window.Hide(); window.ShowInTaskbar = false;
                    }
                };
                window.FormClosed += (sender, e) => {
                    window = null;
                    if (systemClosing || (!runner.Enabled && !runner.Running)) Shutdown();
                };
            }
            window.ShowInTaskbar = true; window.Show();
            if (window.WindowState == FormWindowState.Minimized)
                window.WindowState = FormWindowState.Normal;
            window.Activate();
        }
        private void RequestForcedStop() {
            if (exiting || !runner.Running) return;
            if (MessageBox.Show("強制停止會直接終止 go 程序樹，可能留下未完成的安裝或快照。" +
                                "需手動檢查並還原快照。仍要強制停止？",
                                "Dragon Break Workshop", MessageBoxButtons.YesNo,
                                MessageBoxIcon.Warning) != DialogResult.Yes) return;
            exiting = true;
            runner.Disable();
            runner.StopActiveForExit();
        }
        private void RequestExit() {
            if (exiting) return;
            if (runner.Running) {
                if (MessageBox.Show("驗證執行中。結束於本次執行完成後，不會強制終止 go。確定？",
                                    "Dragon Break Workshop", MessageBoxButtons.YesNo,
                                    MessageBoxIcon.Information) != DialogResult.Yes) return;
                exiting = true; runner.Disable(); return;
            }
            if (window != null && window.ManualRunning) {
                if (window.RequestManualExit()) {
                    runner.Disable(); exiting = true; // Poll cannot take another request
                }
                return;
            }
            exiting = true; runner.Disable(); Shutdown();
        }
        private void Shutdown() {
            if (!systemClosing && (runner.Running ||
                                   (window != null && window.ManualRunning))) return;
            timer.Stop(); tray.Visible = false; tray.Dispose();
            if (window != null) { window.Dispose(); window = null; }
            activation.DestroyHandle(); timer.Dispose(); ExitThread();
        }
    }

    // Test-only entry points operate solely on TEMP and a fake child of the
    // manifest-free test executable. No scheduler, Python, MO2 or game starts.
    internal static class ServiceSelfTest {
        private static void Check(bool condition, string label) {
            if (!condition) throw new InvalidOperationException(label);
        }
        private static void Until(VerificationRunner runner, Func<bool> ready) {
            DateTime deadline = DateTime.UtcNow.AddSeconds(12);
            while (DateTime.UtcNow < deadline) {
                runner.Poll();
                if (ready()) return;
                Thread.Sleep(60);
            }
            throw new TimeoutException("service test condition");
        }
        internal static int FakeChild() {
            Console.WriteLine("[fake-go] started");
            Console.Out.Flush();
            Thread.Sleep(950);
            Console.Error.WriteLine("[fake-go] synthetic stderr");
            Console.WriteLine("[fake-go] finished");
            Console.Out.Flush(); Console.Error.Flush();
            return 7;
        }
        internal static int Run() {
            string temp = Path.Combine(Path.GetTempPath(), "DragonBreak-service-" +
                                       Guid.NewGuid().ToString("N"));
            try {
                var defaults = ServiceOptions.Read(new Dictionary<string, object>());
                Check(defaults.Queue == @"D:\t\runner" &&
                      defaults.Worktree == @"D:\t\verify-wt" &&
                      defaults.Profile == "ModOps-Main" && defaults.WaitSeconds == 900,
                      "service default settings");
                var custom = ServiceOptions.Read(new Dictionary<string, object> {
                    {"service", new Dictionary<string, object> {
                        {"queue", Path.Combine(temp, "queue")},
                        {"worktree", Path.Combine(temp, "worktree")},
                        {"profile", "Synthetic"}, {"wait_seconds", 3} }} });
                Check(custom.Profile == "Synthetic" && custom.WaitSeconds == 3,
                      "service settings override");
                try {
                    ServiceOptions.Read(new Dictionary<string, object> {
                        {"service", new Dictionary<string, object> {{"wait_seconds", -3}}} });
                    throw new Exception("accepted invalid wait_seconds");
                } catch (InvalidDataException) { }

                // No real schtasks calls: the injected delegate is the only runner.
                string exe = @"C:\Program Files\Dragon Break\DragonBreak.exe";
                string[] register = StartupTask.RegisterArgs(exe, @"LAB\Owner");
                Check(Array.IndexOf(register, "/IT") >= 0 &&
                      Array.IndexOf(register, "/RL") >= 0 &&
                      Array.IndexOf(register, "HIGHEST") >= 0 &&
                      Array.IndexOf(register, "ONLOGON") >= 0 &&
                      Array.IndexOf(register, @"LAB\Owner") >= 0 &&
                      Array.IndexOf(register, "\"" + exe + "\" --service") >= 0,
                      "scheduler interactive token argument vector");
                Check(StartupTask.EncodeArgs(register).Contains("Dragon Break"),
                      "scheduler arguments preserve spaces");
                var commands = new List<string[]>();
                bool registered = false;
                Func<string[], StartupTask.Reply> fakeScheduler = args => {
                    commands.Add(args);
                    if (args[0] == "/Query")
                        return registered ? new StartupTask.Reply(0,
                            "<Task xmlns=\"http://schemas.microsoft.com/windows/2004/02/mit/task\">" +
                            "<Actions><Exec><Command>" + exe +
                            "</Command><Arguments>--service</Arguments></Exec></Actions></Task>") :
                            new StartupTask.Reply(1, "ERROR: The system cannot find the file specified.");
                    if (args[0] == "/Create") registered = true;
                    if (args[0] == "/Delete") registered = false;
                    return new StartupTask.Reply(0, "SUCCESS");
                };
                Check(commands.Count == 0, "no auto-registration on settings load");
                Check(StartupTask.Registered(fakeScheduler) == false &&
                      commands.Count == 1 && commands[0][0] == "/Query",
                      "scheduler initial query only");
                StartupTask.Set(true, exe, fakeScheduler);
                Check(registered && commands[1][0] == "/Create" &&
                      commands[2][0] == "/Query", "owner opt-in registration");
                Check(StartupTask.Inspect(fakeScheduler, exe + ".moved") ==
                      StartupTask.TaskState.Mismatch, "stale exe triggers re-registration");
                StartupTask.Set(false, exe, fakeScheduler);
                Check(!registered && commands[4][0] == "/Delete" &&
                      commands[5][0] == "/Query", "owner opt-out deletion");
                Check(StartupTask.Inspect(fakeScheduler, exe) ==
                      StartupTask.TaskState.Missing, "removed task state");

                Directory.CreateDirectory(custom.Worktree);
                var gate = new GoGate();
                Func<ProcessStartInfo> fakeGo = () =>
                    new ProcessStartInfo(Application.ExecutablePath, "--service-fake-child") {
                        WorkingDirectory = custom.Worktree
                    };
                var service = new VerificationRunner(custom, gate, fakeGo);
                service.LegacyRunning = () => false; // NEVER query real processes in tests
                service.Enable();
                var rival = new VerificationRunner(custom, new GoGate(), fakeGo);
                rival.LegacyRunning = () => false;
                rival.Enable();
                Check(!rival.Enabled && rival.Status.Contains("鎖定"),
                      "one exclusive queue lock across service instances");
                string request = Path.Combine(custom.Queue, "request");
                string stop = Path.Combine(custom.Queue, "stop");
                Check(gate.TryClaim("manual"), "manual obtains shared gate");
                File.WriteAllText(request, "first\n");
                service.Poll();
                Check(File.Exists(request) && !service.Running && service.Runs == 0 &&
                      gate.Holder == "manual", "queued request waits for manual run");
                gate.Release("manual");
                service.LegacyRunning = () => true;
                service.Poll();
                Check(File.Exists(request) && service.Runs == 0 &&
                      service.Status.Contains("舊 runner 仍在執行"),
                      "fake legacy runner blocks consumption");
                service.LegacyRunning = () => false;
                service.Poll();
                Check(!File.Exists(request) && service.Running && service.Runs == 1 &&
                      gate.Holder == "service", "request consumed by owned go");
                Check(!gate.TryClaim("manual"), "manual run refuses while service go active");
                File.WriteAllText(request, "second\n");
                service.Poll();
                Check(service.Runs == 1 && File.Exists(request),
                      "second request stays queued while first go runs");
                Until(service, () => service.Runs == 2);
                Check(service.Running && gate.Holder == "service",
                      "second run starts only after first exits");
                File.WriteAllText(stop, "controller stop\n");
                Until(service, () => !service.Running && !service.Enabled);
                Check(service.StoppedByFile && File.Exists(stop), "stop signal retained");
                Check(gate.Holder == null && service.Runs == 2, "run gate released");
                string ledger = File.ReadAllText(Path.Combine(custom.Queue, "runner.log"),
                                                 Encoding.UTF8);
                Check(ledger.Contains("[runner] run 1 -> ") &&
                      ledger.Contains("[runner] run 2 -> ") &&
                      ledger.Contains("[runner] run 1 exit 7") &&
                      ledger.Contains("[runner] run 2 exit 7") &&
                      ledger.Contains("[runner] stopped "), "controller log format");
                string[] logs = Directory.GetFiles(custom.Queue, "run-*.log");
                string[] exits = Directory.GetFiles(custom.Queue, "run-*.exit");
                Check(logs.Length == 2 && exits.Length == 2, "per-run log and exit files");
                foreach (string path in logs)
                    Check(File.ReadAllText(path, Encoding.UTF8).Contains("[fake-go] finished"),
                          "fake go output captured");
                foreach (string path in exits)
                    Check(File.ReadAllText(path, Encoding.ASCII).Trim() == "7",
                          "ASCII exit file");
                File.WriteAllText(request, "third\n"); service.Poll();
                Check(File.Exists(request) && service.Runs == 2,
                      "stopped verifier never consumes requests");

                var retrySettings = new ServiceOptions {
                    Queue = Path.Combine(temp, "retry-queue"),
                    Worktree = custom.Worktree, Profile = "Synthetic", WaitSeconds = 3 };
                var retryGate = new GoGate();
                var retry = new VerificationRunner(retrySettings, retryGate, fakeGo);
                retry.LegacyRunning = () => false;
                retry.Enable();
                string queued = Path.Combine(retrySettings.Queue, "request");
                File.WriteAllText(queued, "retry\n");
                retry.AppendFault = (file, line) => {
                    if (line.Contains(" -> ")) throw new IOException("synthetic ledger lock");
                };
                retry.Poll();
                Check(File.Exists(queued) && retryGate.Holder == null &&
                      !retry.Running && retry.Enabled && retry.Runs == 0,
                      "failed start ledger keeps request and releases gate");
                retry.AppendFault = null;
                retry.Poll();
                Check(!File.Exists(queued) && retry.Running && retry.Runs == 1,
                      "recovered start consumes exactly once");
                retry.ExitFault = file => { throw new IOException("synthetic exit disk fault"); };
                Until(retry, () => retry.Status.Contains("待重試"));
                Check(retry.Running && retryGate.Holder == null,
                      "finished child holds pending ledger but not go gate");
                retry.ExitFault = null;
                Until(retry, () => !retry.Running);
                string retryLedger = File.ReadAllText(
                    Path.Combine(retrySettings.Queue, "runner.log"), Encoding.UTF8);
                Check(retryLedger.Contains("[runner] run 1 exit 7"),
                      "exit line eventually written after transient failure");
                retry.Disable();

                var forcedSettings = new ServiceOptions {
                    Queue = Path.Combine(temp, "force-queue"),
                    Worktree = custom.Worktree, Profile = "Synthetic" };
                var forced = new VerificationRunner(forcedSettings, new GoGate(), fakeGo);
                forced.LegacyRunning = () => false;
                forced.Enable();
                File.WriteAllText(Path.Combine(forcedSettings.Queue, "request"), "force\n");
                forced.Poll();
                forced.StopActiveForExit();
                Until(forced, () => !forced.Running);
                string forcedLedger = File.ReadAllText(
                    Path.Combine(forcedSettings.Queue, "runner.log"), Encoding.UTF8);
                Check(forcedLedger.Contains(" stopped by owner (forced)") &&
                      forcedLedger.Contains("snapshot restore hint"),
                      "forced run has explicit post-exit and restore hints");
                forced.Disable();

                var logSettings = new ServiceOptions {
                    Queue = Path.Combine(temp, "log-queue"),
                    Worktree = custom.Worktree, Profile = "Synthetic" };
                var broken = new VerificationRunner(logSettings, new GoGate(), fakeGo);
                broken.LegacyRunning = () => false;
                broken.ChildLineFault = line => {
                    throw new IOException("synthetic child log write fault");
                };
                broken.Enable();
                File.WriteAllText(Path.Combine(logSettings.Queue, "request"), "log\n");
                broken.Poll();
                Until(broken, () => !broken.Running);
                string badLedger = File.ReadAllText(
                    Path.Combine(logSettings.Queue, "runner.log"), Encoding.UTF8);
                Check(badLedger.Contains(" log write failed"),
                      "child output failure explicitly logged");
                broken.Disable();

                var shutdownSettings = new ServiceOptions {
                    Queue = Path.Combine(temp, "shutdown-queue"),
                    Worktree = custom.Worktree, Profile = "Synthetic" };
                var shutdown = new VerificationRunner(shutdownSettings, new GoGate(), fakeGo);
                shutdown.LegacyRunning = () => false;
                shutdown.Enable();
                File.WriteAllText(Path.Combine(shutdownSettings.Queue, "request"), "shutdown\n");
                shutdown.Poll();
                shutdown.NoteWindowsShutdown();
                Until(shutdown, () => !shutdown.Running);
                string shutdownLedger = File.ReadAllText(
                    Path.Combine(shutdownSettings.Queue, "runner.log"), Encoding.UTF8);
                Check(shutdownLedger.Contains("interrupted by Windows shutdown"),
                      "shutdown marker retained without consuming new requests");

                Console.WriteLine("SERVICE-SELF-TEST PASS: queue lock, legacy, retry, ledger, forced, shutdown, settings");
                return 0;
            }
            catch (Exception ex) {
                Console.Error.WriteLine("SERVICE-SELF-TEST FAIL: " + ex);
                return 1;
            }
            finally {
                try { if (Directory.Exists(temp)) Directory.Delete(temp, true); }
                catch (IOException) { }
            }
        }
    }
}
