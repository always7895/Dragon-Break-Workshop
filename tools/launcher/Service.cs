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
        // Machine-derived defaults: queue under %LOCALAPPDATA%\DragonBreak, worktree = DragonBreak.exe's folder.
        internal static string AppRoot { get { return AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/'); } }
        internal static string DefaultQueue { get { return Path.Combine(Environment.GetFolderPath(
            Environment.SpecialFolder.LocalApplicationData), "DragonBreak", "runner"); } }
        internal string Queue = DefaultQueue, Worktree = AppRoot;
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

    // Task Scheduler runs its actions inside a Windows job that forbids
    // breakaway, and MO2 starts every tool with CREATE_BREAKAWAY_FROM_JOB.
    // A scheduler-started service therefore restarts itself through the
    // shell (Explorer, the signed-in user's own token, no job) and exits.
    internal static class JobEscape {
        [System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool IsProcessInJob(IntPtr process, IntPtr job, out bool result);
        [System.Runtime.InteropServices.DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool QueryInformationJobObject(IntPtr job, int infoClass,
            byte[] info, int length, IntPtr returned);
        [System.Runtime.InteropServices.DllImport("kernel32.dll")]
        private static extern IntPtr GetCurrentProcess();
        // Same test as modops.require_job_breakaway: the innermost job must
        // allow JOB_OBJECT_LIMIT_BREAKAWAY_OK (0x800).
        internal static bool Blocked() {
            bool inJob;
            if (!IsProcessInJob(GetCurrentProcess(), IntPtr.Zero, out inJob) || !inJob)
                return false;
            var info = new byte[144]; // JOBOBJECT_EXTENDED_LIMIT_INFORMATION (x64)
            if (!QueryInformationJobObject(IntPtr.Zero, 9, info, info.Length, IntPtr.Zero))
                return false;
            return (BitConverter.ToInt32(info, 16) & 0x800) == 0;
        }
        internal static bool CanStartService(bool detached) {
            // Explorer does not inherit the managed lease environment.
            if (!VerificationRunner.DesktopLeaseConfigured() || (!detached && !Blocked())) return true;
            Console.Error.WriteLine("Managed verification service cannot use Explorer handoff.");
            return false;
        }
        internal static bool RelaunchUnmanaged() {
            return !VerificationRunner.DesktopLeaseConfigured()
                && Relaunch(Blocked, ShellStart, Thread.Sleep, StartupTask.ServiceIsRunning);
        }
        internal static bool Relaunch(Func<bool> blocked, Action<string, string> start,
                                      Action<int> sleep, Func<bool> running) {
            if (!blocked()) return false;
            if (running()) return true; // a service already runs; this copy is a duplicate
            // At logon Explorer may not be ready yet; retry for up to a minute.
            // A started shell handoff counts only once the detached copy holds
            // the service mutex: a spawned explorer.exe proves nothing.
            for (int attempt = 0; attempt < 12; attempt++) {
                try { start(Application.ExecutablePath, "--service-detached"); }
                catch (Exception) { sleep(5000); continue; }
                for (int wait = 0; wait < 30; wait++) {
                    if (running()) return true;
                    sleep(500);
                }
            }
            return false; // keep running in place; go then reports the job problem clearly
        }
        private static void ShellStart(string exe, string arguments) {
            // Shell.Application runs in-process (still inside the job). A
            // shortcut opened by explorer.exe is started by the shell instead,
            // in a job that allows breakaway (verified from a scheduler task).
            int session = Process.GetCurrentProcess().SessionId;
            if (!Array.Exists(Process.GetProcessesByName("explorer"), p => p.SessionId == session))
                throw new IOException("Explorer is not running in this session yet");
            string folder = Path.Combine(Environment.GetFolderPath(
                Environment.SpecialFolder.LocalApplicationData), "DragonBreak");
            Directory.CreateDirectory(folder);
            string link = Path.Combine(folder, "verification-service.lnk");
            Type type = Type.GetTypeFromProgID("WScript.Shell", true);
            object shell = Activator.CreateInstance(type), shortcut = null;
            try {
                const System.Reflection.BindingFlags call = System.Reflection.BindingFlags.InvokeMethod;
                const System.Reflection.BindingFlags set = System.Reflection.BindingFlags.SetProperty;
                shortcut = type.InvokeMember("CreateShortcut", call, null, shell, new object[] { link });
                Type st = shortcut.GetType();
                st.InvokeMember("TargetPath", set, null, shortcut, new object[] { exe });
                st.InvokeMember("Arguments", set, null, shortcut, new object[] { arguments });
                st.InvokeMember("WorkingDirectory", set, null, shortcut,
                                new object[] { Path.GetDirectoryName(exe) });
                st.InvokeMember("WindowStyle", set, null, shortcut, new object[] { 7 });
                st.InvokeMember("Save", call, null, shortcut, null);
            } finally {
                if (shortcut != null) System.Runtime.InteropServices.Marshal.ReleaseComObject(shortcut);
                System.Runtime.InteropServices.Marshal.ReleaseComObject(shell);
            }
            var psi = new ProcessStartInfo("explorer.exe", "\"" + link + "\"");
            psi.UseShellExecute = false;
            using (Process.Start(psi)) { }
        }
    }

    // Scheduler calls are isolated behind an injected delegate. The only
    // production call sites are in Program's startup and the settings
    // opt-out. Test/self-test entry points never invoke schtasks.exe.
    internal static class StartupTask {
        internal const string Name = "DragonBreak Verification Service";
        internal const string ServiceMutex = @"Local\DragonBreak-Verification-Service";
        private const string Ns = "http://schemas.microsoft.com/windows/2004/02/mit/task";
        internal static volatile string LastProblem = "";
        // Startup repair and an owner opt-out must not interleave their schtasks calls.
        private static readonly object taskSync = new object();

        internal sealed class Reply {
            internal int Code; internal string Output;
            internal Reply(int code, string output) { Code = code; Output = output ?? ""; }
        }
        internal enum TaskState { Missing, Matched, Mismatch, Unknown }
        internal sealed class Inspection {
            internal readonly TaskState State;
            internal readonly string Problem;
            internal Inspection(TaskState state, string problem) {
                State = state; Problem = problem ?? "";
            }
        }
        internal static bool Preferred(Dictionary<string, object> local) {
            object value;
            if (!local.TryGetValue("service_autostart", out value)) return true;
            if (!(value is bool))
                throw new InvalidDataException("local-settings.service_autostart must be boolean");
            return (bool)value;
        }
        internal static bool IsElevated() {
            try {
                using (var current = System.Security.Principal.WindowsIdentity.GetCurrent())
                    return new System.Security.Principal.WindowsPrincipal(current).IsInRole(
                        System.Security.Principal.WindowsBuiltInRole.Administrator);
            } catch (Exception) { return false; }
        }
        internal static string CurrentUser {
            get { return Environment.UserDomainName + @"\" + Environment.UserName; }
        }
        internal static string[] QueryArgs() {
            return new[] { "/Query", "/TN", Name, "/XML" };
        }
        internal static string[] RegisterArgs(string xmlPath) {
            if (String.IsNullOrWhiteSpace(xmlPath) || !Path.IsPathRooted(xmlPath))
                throw new ArgumentException("absolute temporary task XML path required");
            return new[] { "/Create", "/XML", xmlPath, "/TN", Name, "/F" };
        }
        internal static string[] DeleteArgs() {
            return new[] { "/Delete", "/TN", Name, "/F" };
        }
        internal static string[] RunArgs() {
            return new[] { "/Run", "/TN", Name };
        }
        private static XmlElement Add(XmlDocument doc, XmlNode parent,
                                      string tag, string value = null) {
            XmlElement node = doc.CreateElement(tag, Ns);
            if (value != null) node.InnerText = value;
            parent.AppendChild(node);
            return node;
        }
        internal static string TaskXml(string exe, string user) {
            if (String.IsNullOrWhiteSpace(user) || !Path.IsPathRooted(exe))
                throw new ArgumentException("absolute executable and current user required");
            string command = Path.GetFullPath(exe);
            var xml = new XmlDocument();
            // schtasks /XML accepts only UTF-16 files; declaration and bytes must match.
            xml.AppendChild(xml.CreateXmlDeclaration("1.0", "UTF-16", null));
            XmlElement task = Add(xml, xml, "Task");
            task.SetAttribute("version", "1.4");
            Add(xml, Add(xml, task, "RegistrationInfo"), "Description",
                "Dragon Break Workshop verification service at user logon");
            XmlElement trigger = Add(xml, Add(xml, task, "Triggers"), "LogonTrigger");
            Add(xml, trigger, "Enabled", "true");
            Add(xml, trigger, "UserId", user);
            XmlElement principal = Add(xml, Add(xml, task, "Principals"), "Principal");
            principal.SetAttribute("id", "Author");
            Add(xml, principal, "UserId", user);
            Add(xml, principal, "LogonType", "InteractiveToken");
            // go needs no elevation (MO2, game and saves are user-writable),
            // so the task never becomes a silent elevation path.
            Add(xml, principal, "RunLevel", "LeastPrivilege");
            XmlElement settings = Add(xml, task, "Settings");
            Add(xml, settings, "MultipleInstancesPolicy", "IgnoreNew");
            Add(xml, settings, "DisallowStartIfOnBatteries", "false");
            Add(xml, settings, "StopIfGoingOnBatteries", "false");
            Add(xml, settings, "AllowStartOnDemand", "true");
            Add(xml, settings, "Enabled", "true");
            Add(xml, settings, "ExecutionTimeLimit", "PT0S");
            XmlElement restart = Add(xml, settings, "RestartOnFailure");
            Add(xml, restart, "Interval", "PT1M");
            Add(xml, restart, "Count", "3");
            XmlElement actions = Add(xml, task, "Actions");
            actions.SetAttribute("Context", "Author");
            XmlElement execute = Add(xml, actions, "Exec");
            // Command and Arguments are distinct XML elements. No shell
            // parsing is involved; a path containing spaces is preserved.
            Add(xml, execute, "Command", command);
            Add(xml, execute, "Arguments", "--service");
            Add(xml, execute, "WorkingDirectory", Path.GetDirectoryName(command));
            return xml.OuterXml;
        }
        private static string ReadTag(XmlDocument xml, string name) {
            XmlNodeList nodes = xml.GetElementsByTagName(name, "*");
            return nodes.Count == 1 ? nodes[0].InnerText.Trim() : null;
        }
        private static bool EqualPath(string actual, string expected) {
            if (String.IsNullOrWhiteSpace(actual)) return false;
            // schtasks export can wrap the path; never interpret it via cmd.exe.
            string normalized = actual.Trim().Trim('"');
            if (!Path.IsPathRooted(normalized)) return false;
            return String.Equals(Path.GetFullPath(normalized),
                                 Path.GetFullPath(expected), StringComparison.OrdinalIgnoreCase);
        }
        private static bool SameAccount(string actual, string account) {
            if (String.Equals(actual, account, StringComparison.OrdinalIgnoreCase))
                return true;
            // Task Scheduler normalizes account names into SIDs when exporting
            // an existing task. They still identify the same signed-in owner.
            if (!String.Equals(account, CurrentUser, StringComparison.OrdinalIgnoreCase))
                return false;
            try {
                using (var identity = System.Security.Principal.WindowsIdentity.GetCurrent())
                    return identity.User != null &&
                        String.Equals(actual, identity.User.Value,
                                      StringComparison.OrdinalIgnoreCase);
            } catch (Exception) { return false; }
        }
        internal static Inspection InspectDetail(Func<string[], Reply> run,
                                                   string exe, string user) {
            Reply reply;
            try { reply = run(QueryArgs()); }
            catch (Exception ex) {
                return new Inspection(TaskState.Unknown, "schtasks query failed: " + ex.Message);
            }
            if (reply == null)
                return new Inspection(TaskState.Unknown, "schtasks query returned no response");
            if (reply.Code != 0) {
                string message = reply.Output.ToLowerInvariant();
                if (message.Contains("cannot find") || message.Contains("not found") ||
                    message.Contains("找不到") || message.Contains("不存在"))
                    return new Inspection(TaskState.Missing, "");
                return new Inspection(TaskState.Unknown,
                    "schtasks query error (" + reply.Code + "): " + reply.Output.Trim());
            }
            try {
                var xml = new XmlDocument();
                xml.XmlResolver = null;
                xml.LoadXml(reply.Output);
                if (xml.GetElementsByTagName("LogonTrigger", "*").Count != 1 ||
                    !EqualPath(ReadTag(xml, "Command"), exe) ||
                    !EqualPath(ReadTag(xml, "WorkingDirectory"), Path.GetDirectoryName(exe)) ||
                    ReadTag(xml, "Arguments") != "--service" ||
                    ReadTag(xml, "ExecutionTimeLimit") != "PT0S" ||
                    // Task Scheduler omits a default RunLevel (LeastPrivilege) on export.
                    (ReadTag(xml, "RunLevel") ?? "LeastPrivilege") != "LeastPrivilege" ||
                    ReadTag(xml, "MultipleInstancesPolicy") != "IgnoreNew" ||
                    ReadTag(xml, "DisallowStartIfOnBatteries") != "false" ||
                    ReadTag(xml, "StopIfGoingOnBatteries") != "false" ||
                    ReadTag(xml, "Interval") != "PT1M" ||
                    ReadTag(xml, "Count") != "3" ||
                    ReadTag(xml, "LogonType") != "InteractiveToken" ||
                    xml.GetElementsByTagName("UserId", "*").Count != 2)
                    return new Inspection(TaskState.Mismatch, "task configuration differs");
                XmlNodeList ids = xml.GetElementsByTagName("UserId", "*");
                if (!SameAccount(ids[0].InnerText, user) ||
                    !SameAccount(ids[1].InnerText, user))
                    return new Inspection(TaskState.Mismatch, "task owner differs");
                return new Inspection(TaskState.Matched, "");
            } catch (XmlException ex) {
                return new Inspection(TaskState.Unknown,
                    "schtasks returned invalid XML: " + ex.Message);
            } catch (Exception ex) {
                return new Inspection(TaskState.Unknown,
                    "schtasks inspection failed: " + ex.Message);
            }
        }
        internal static TaskState Inspect(Func<string[], Reply> run, string exe) {
            return InspectDetail(run, exe, CurrentUser).State;
        }
        internal static void Register(string exe, string user, Func<string[], Reply> run) {
            string temporary = Path.Combine(Path.GetTempPath(), "dragonbreak-task-" +
                                           Guid.NewGuid().ToString("N") + ".xml");
            try {
                File.WriteAllText(temporary, TaskXml(exe, user), Encoding.Unicode);
                Reply reply = run(RegisterArgs(temporary));
                if (reply == null || reply.Code != 0)
                    throw new IOException("Task Scheduler registration failed: " +
                        (reply == null ? "no response" : reply.Output.Trim()));
            } finally {
                if (File.Exists(temporary)) File.Delete(temporary);
            }
        }
        internal static Inspection Ensure(bool preferred, bool elevated, string exe,
                                          string user, Func<string[], Reply> run) {
            if (!preferred) return new Inspection(TaskState.Missing, "");
            // A LeastPrivilege task for the signed-in user needs no elevation;
            // `elevated` is kept only for the status text of older callers.
            Inspection before = InspectDetail(run, exe, user);
            if (before.State == TaskState.Unknown || before.State == TaskState.Matched)
                return before;
            try { Register(exe, user, run); }
            catch (Exception ex) { return new Inspection(TaskState.Unknown, ex.Message); }
            Inspection after = InspectDetail(run, exe, user);
            return after.State == TaskState.Matched ? after :
                new Inspection(TaskState.Unknown, "Task Scheduler registration unverified: " +
                    (after.Problem.Length > 0 ? after.Problem : after.State.ToString()));
        }
        internal static void Set(bool register, string executable,
                                 Func<string[], Reply> run) {
            Inspection before = InspectDetail(run, executable, CurrentUser);
            if (before.State == TaskState.Unknown)
                throw new IOException("Task Scheduler state unknown; no changes made: " +
                                      before.Problem);
            if (register) {
                if (before.State != TaskState.Matched)
                    Register(executable, CurrentUser, run);
            } else if (before.State != TaskState.Missing) {
                Reply reply = run(DeleteArgs());
                if (reply == null || reply.Code != 0)
                    throw new IOException("Task Scheduler could not remove task: " +
                        (reply == null ? "no response" : reply.Output.Trim()));
            }
            Inspection after = InspectDetail(run, executable, CurrentUser);
            if (register ? after.State != TaskState.Matched :
                           after.State != TaskState.Missing)
                throw new IOException("Task Scheduler could not verify owner preference: " +
                                      (after.Problem.Length > 0 ? after.Problem :
                                       after.State.ToString()));
        }
        internal static string EnsureRunning(bool preferred, TaskState task,
                                             Func<bool> serviceHeld,
                                             Func<string[], Reply> run) {
            if (!preferred || task != TaskState.Matched || serviceHeld()) return "";
            try {
                Reply reply = run(RunArgs());
                if (reply == null || reply.Code != 0)
                    return "schtasks /Run failed: " +
                        (reply == null ? "no response" : reply.Output.Trim());
            } catch (Exception ex) { return "schtasks /Run failed: " + ex.Message; }
            return "";
        }
        internal static void PrepareProcess(string root, bool serviceMode) {
            // Every UI/service start repairs a missing or moved task.
            // The UI then starts it only when no service process owns its mutex.
            lock (taskSync) try {
                bool enabled = Preferred(JsonStore.Read(
                    Path.Combine(root, "config", "local-settings.json")));
                Inspection task = Ensure(enabled, IsElevated(),
                    Application.ExecutablePath, CurrentUser, Run);
                LastProblem = task.Problem;
                if (!serviceMode) {
                    string issue = EnsureRunning(enabled, task.State,
                                                 ServiceIsRunning, Run);
                    if (issue.Length > 0) LastProblem = issue;
                }
            } catch (Exception ex) {
                LastProblem = "Verification task: " + ex.Message;
            }
        }
        // GUI wrappers: onDone runs on a pool thread (marshal it yourself); null means success.
        internal static void PrepareProcessAsync(string root, bool serviceMode, Action<Exception> onDone) {
            RunAsync(delegate {
                PrepareProcess(root, serviceMode);
                if (LastProblem.Length > 0) throw new IOException(LastProblem);
            }, onDone);
        }
        // Changes only the logon task; the caller still saves local-settings (under root) itself.
        internal static void ApplyAutostartAsync(string root, bool enabled, Action<Exception> onDone) {
            RunAsync(delegate {
                lock (taskSync) try {
                    Set(enabled, Application.ExecutablePath, Run);
                    LastProblem = "";
                } catch (Exception ex) { LastProblem = ex.Message; throw; }
            }, onDone);
        }
        private static void RunAsync(Action work, Action<Exception> onDone) {
            ThreadPool.QueueUserWorkItem(delegate {
                Exception problem = null;
                try { work(); } catch (Exception ex) { problem = ex; }
                try { if (onDone != null) onDone(problem); }
                catch (InvalidOperationException) { } // window closed meanwhile (includes ObjectDisposedException)
            });
        }
        // `DragonBreak.exe --install-service`: headless, no elevation. Registers or
        // repairs the logon task and starts the service unless the owner opted out.
        internal static int Install(string root) {
            PrepareProcess(root, false);
            Console.WriteLine(LastProblem.Length == 0 ? "SERVICE-INSTALL OK" :
                              "SERVICE-INSTALL PROBLEM: " + LastProblem);
            return LastProblem.Length == 0 ? 0 : 1;
        }
        internal static bool ServiceIsRunning() {
            // The service holds this mutex throughout its message pump. A UI
            // process only probes it and never creates a service instance.
            try {
                using (var mutex = new Mutex(false, ServiceMutex)) {
                    bool acquired = false;
                    try { acquired = mutex.WaitOne(0); }
                    catch (AbandonedMutexException) { acquired = true; }
                    if (acquired) mutex.ReleaseMutex();
                    return !acquired;
                }
            } catch (Exception) { return true; } // fail closed: no duplicate /Run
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
            return null;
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
        // The parameterless WaitForExit() also waits for stdout/stderr EOF, which never
        // comes while a surviving grandchild holds the inherited pipes. The callers'
        // data handlers set the events on the null (EOF) line. One shared time budget;
        // false: still running, or the captured output may be incomplete.
        internal static bool WaitProcessAndStreams(Process proc, ManualResetEventSlim outDone,
                ManualResetEventSlim errDone, int streamTimeoutMs) {
            Stopwatch clock = Stopwatch.StartNew();
            Func<int> left = () => (int)Math.Max(0, streamTimeoutMs - clock.ElapsedMilliseconds);
            return proc.WaitForExit(streamTimeoutMs) && outDone.Wait(left()) && errDone.Wait(left());
        }
    }

    internal sealed class VerificationRunner {
        private readonly ServiceOptions options;
        private readonly GoGate gate;
        private readonly Func<ProcessStartInfo> factory;
        private readonly object outputLock = new object();
        private readonly object appendLock = new object();
        private readonly Queue<Action> jobs = new Queue<Action>(); // also the lock for draining
        private bool draining;
        private Action<Action> post; // null: every call is synchronous (self-test)
        private Func<bool> mayClaim;
        private volatile bool enabled;
        private int wanted; // +1 enable, -1 disable still queued; 0 settled
        private ManualResetEventSlim outDone, errDone;
        private Process active;
        private StreamWriter output;
        private FileStream queueLock;
        private string logFile, exitFile, claimedRequest;
        private int runs, completedCode;
        private bool stoppedRecorded, ledgerPending, exitWritten;
        private bool forcedByOwner, logWriteFailed, shutdownNoted;
        private bool logBannerNoted;
        private string logUnavailableReason;
        private DateTime nextLedgerRetryUtc = DateTime.MinValue;
        internal int LedgerRetryMilliseconds = 750;
        internal enum LegacyState { Clear, Running, Unverified }
        internal Func<bool> LegacyRunning; // optional synthetic test override
        internal Func<LegacyState> LegacyCheck;
        internal Action<string> BeforeClaim;
        private bool legacyDeferred;
        private DateTime nextLegacyCheck = DateTime.MinValue;
        internal int LegacyRetrySeconds = 5; // fake-test override; production five seconds
        internal Action<string, string> AppendFault;
        internal Action<string> ExitFault;
        internal Action<string> ChildLineFault;
        // Worker mode answers with the owner's newest request at once; the
        // worker settles it, so a click never waits for WMI, Python or a lease.
        internal bool Enabled { get { int want = wanted; return want == 0 ? enabled : want > 0; } }
        internal bool Running { get { return active != null || ledgerPending; } }
        internal string Status { get; private set; }
        internal int Runs { get { return runs; } }
        internal bool StoppedByFile { get; private set; }
        internal string SettingsProblem; // why the options are defaults, or null; fixed until restart
        // Runs a crash or power loss cut short, or null. The owner alone decides to requeue.
        internal string Interrupted { get { return interrupted; } }
        private volatile string interrupted;
        private bool orphansChecked;
        internal event EventHandler Changed;

        internal VerificationRunner(ServiceOptions settings, GoGate ownership,
                                    Func<ProcessStartInfo> processFactory = null) {
            options = settings; gate = ownership;
            factory = processFactory ?? RealCommand;
            LegacyCheck = DetectLegacyRunner;
            Status = "自動驗證未啟動";
        }
        private void ChangedNow() {
            Action raise = () => { if (Changed != null) Changed(this, EventArgs.Empty); };
            if (post != null) post(raise); else raise();
        }
        // GUI mode: Enable, Disable and polls run one at a time, in order, on a
        // pool thread; toUi marshals the Changed event back to the window thread.
        internal void StartWorker(Action<Action> toUi) { post = toUi; }
        internal bool Busy { get { lock (jobs) return draining; } }
        internal void PollAsync(Func<bool> allowConsume) {
            if (Busy) return; // a slow poll is never queued twice
            mayClaim = allowConsume;
            Submit(delegate { Poll(allowConsume()); });
        }
        private void Command(Action work, int want) {
            if (post == null) { work(); return; }
            wanted = want;
            Submit(delegate {
                try { work(); }
                finally { Interlocked.CompareExchange(ref wanted, 0, want); ChangedNow(); }
            });
        }
        private void Submit(Action work) {
            lock (jobs) {
                jobs.Enqueue(work);
                if (draining) return;
                draining = true;
            }
            ThreadPool.QueueUserWorkItem(delegate { Drain(); });
        }
        private void Drain() {
            while (true) {
                Action work;
                lock (jobs) {
                    if (jobs.Count == 0) { draining = false; Monitor.PulseAll(jobs); return; }
                    work = jobs.Dequeue();
                }
                try { work(); } catch (Exception ex) { ReportPollFault(ex); }
            }
        }
        private void WaitIdle(int milliseconds) {
            Stopwatch clock = Stopwatch.StartNew();
            lock (jobs)
                while (draining && clock.ElapsedMilliseconds < milliseconds)
                    Monitor.Wait(jobs, (int)Math.Max(1, milliseconds - clock.ElapsedMilliseconds));
        }
        private void SetStatus(string value) {
            if (Status == value) return;
            Status = value; ChangedNow();
        }
        private ProcessStartInfo RealCommand() {
            if (!File.Exists(Path.Combine(options.Worktree, "tools", "modops.py")))
                throw new IOException("verification worktree lacks tools/modops.py");
            string[] python = PythonFinder.Find(options.Worktree);
            if (python == null) throw new IOException("Python 3 unavailable for verification service");
            var psi = new ProcessStartInfo(python[0], python[1] + PythonCache.Flag +
                "-u tools\\modops.py go --profile " +
                AddModsDialog.Quote(options.Profile) +
                " --wait-seconds " + options.WaitSeconds.ToString(CultureInfo.InvariantCulture));
            psi.WorkingDirectory = options.Worktree;
            return psi;
        }
        private string RunnerLog { get { return Path.Combine(options.Queue, "runner.log"); } }
        private static LegacyState DetectLegacyRunner() {
            // Unknown WMI state blocks consumption, but is distinguishable
            // from a confirmed legacy go-runner.ps1 process.
            try {
                using (var query = new ManagementObjectSearcher(
                    "SELECT CommandLine FROM Win32_Process WHERE Name='powershell.exe' OR Name='pwsh.exe'")) {
                    query.Options.Timeout = TimeSpan.FromSeconds(5); // a hung WMI must not hold up Stop or Exit
                    using (var rows = query.Get())
                        foreach (ManagementObject row in rows) {
                            string cmd = Convert.ToString(row["CommandLine"]) ?? "";
                            if (cmd.IndexOf("go-runner.ps1", StringComparison.OrdinalIgnoreCase) >= 0)
                                return LegacyState.Running;
                        }
                }
                return LegacyState.Clear;
            } catch (Exception) { return LegacyState.Unverified; }
        }
        private LegacyState CheckLegacy() {
            try {
                return LegacyRunning != null ?
                    (LegacyRunning() ? LegacyState.Running : LegacyState.Clear) :
                    LegacyCheck != null ? LegacyCheck() : LegacyState.Unverified;
            } catch (Exception) { return LegacyState.Unverified; }
        }
        private void NoteLegacy(LegacyState state) {
            legacyDeferred = state != LegacyState.Clear;
            nextLegacyCheck = DateTime.UtcNow.AddSeconds(LegacyRetrySeconds);
            if (state == LegacyState.Running)
                SetStatus("舊 runner 仍在執行");
            else if (state == LegacyState.Unverified)
                SetStatus("WMI 檢查失敗，暫停驗證");
        }
        private void Append(string file, string line) {
            // A single nonblocking attempt per poll. The next one-second tick
            // retries after a sharing violation. The lock keeps the worker and
            // a session-end marker from overwriting each other's line.
            if (AppendFault != null) AppendFault(file, line);
            lock (appendLock)
            using (var stream = new FileStream(file, FileMode.Append,
                    FileAccess.Write, FileShare.ReadWrite))
            using (var writer = new StreamWriter(stream, new UTF8Encoding(true))) {
                writer.NewLine = "\n"; writer.WriteLine(line);
            }
        }
        private void ReleaseQueueLock() {
            FileStream held = queueLock; queueLock = null;
            if (held != null) held.Dispose();
        }
        internal void Enable() { Command(EnableCore, 1); }
        private void EnableCore() {
            if (enabled || Running) return;
            try {
                Directory.CreateDirectory(options.Queue);
                queueLock = new FileStream(Path.Combine(options.Queue, "service.lock"),
                    FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
                LegacyState first = CheckLegacy(); // one check on Enable
                Append(RunnerLog, "[runner] started " + DateTime.Now +
                    (StartupTask.IsElevated() ? ", elevated" : ", standard user") +
                    (JobEscape.Blocked() ? ", in a job that blocks MO2 breakaway" : ""));
                enabled = true; StoppedByFile = false; stoppedRecorded = false;
                orphansChecked = false;
                if (first == LegacyState.Clear) RecoverInterrupted();
                NoteLegacy(first);
                if (first == LegacyState.Clear)
                    SetStatus("自動驗證：等待 request");
            } catch (Exception ex) {
                enabled = false;
                ReleaseQueueLock();
                SetStatus("自動驗證：服務鎖定或日誌不可用 " + ex.Message);
            }
        }
        // Call only while holding service.lock with no active run and no legacy
        // runner: then a run log without .exit cannot belong to a live run.
        private void RecoverInterrupted() {
            if (orphansChecked) return;
            var found = new List<string>();
            try {
                foreach (string log in Directory.GetFiles(options.Queue, "run-*.log")) {
                    string exit = Path.ChangeExtension(log, ".exit");
                    if (File.Exists(exit)) continue;
                    string name = Path.GetFileNameWithoutExtension(log);
                    NoteInterrupted(name, "exit -1; not relaunched");
                    File.WriteAllText(exit, "-1\n", Encoding.ASCII);
                    found.Add(name);
                }
                foreach (string claim in Directory.GetFiles(options.Queue, "request.*")) {
                    string[] parts = Path.GetFileName(claim).Split('.');
                    int pid;
                    if (parts.Length != 3 || !Int32.TryParse(parts[1], NumberStyles.None,
                            CultureInfo.InvariantCulture, out pid) || OwnerAlive(pid)) continue;
                    if (NoteInterrupted(Path.GetFileName(claim), "claim owner is gone; not requeued"))
                        found.Add(Path.GetFileName(claim));
                }
                orphansChecked = true;
            } catch (Exception ex) { // the next start or request retries; the ledger check prevents duplicates
                found.Add("recovery failed: " + ex.Message);
            }
            if (found.Count > 0) interrupted = "INTERRUPTED " + String.Join(", ", found.ToArray());
        }
        // False when the ledger already names this run or claim.
        private bool NoteInterrupted(string name, string detail) {
            string mark = "[runner] INTERRUPTED " + name + " ";
            if (File.Exists(RunnerLog) && File.ReadAllText(RunnerLog, Encoding.UTF8).Contains(mark)) return false;
            Append(RunnerLog, mark + detail);
            return true;
        }
        private static bool OwnerAlive(int pid) {
            try {
                using (Process owner = Process.GetProcessById(pid))
                using (Process self = Process.GetCurrentProcess()) // a reboot can give the PID to another program
                    return String.Equals(owner.ProcessName, self.ProcessName, StringComparison.OrdinalIgnoreCase);
            } catch (ArgumentException) { return false; }
            catch (InvalidOperationException) { return false; }
        }
        // Owner click only: queue one fresh request, or keep the one already waiting.
        internal void RequeueInterrupted() {
            string request = Path.Combine(options.Queue, "request");
            if (!File.Exists(request)) File.WriteAllText(request, "owner requeue\n", Encoding.ASCII);
            interrupted = null; ChangedNow();
        }
        internal void Disable() { Command(delegate { DisableCore(false); }, -1); }
        private void DisableCore(bool fromFile) {
            if (!enabled) return;
            enabled = false;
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
        internal static bool DesktopLeaseConfigured() {
            string[] keys = new[] {
                "DBW_LEASE_STATE_PATH",
                "DBW_LEASE_RUN_ID",
                "DBW_LEASE_ATTEMPT_ID",
                "DBW_LEASE_SESSION_ID",
                "DBW_LEASE_FENCE_PATH",
                "DBW_LEASE_HOLDER_PID",
                "DBW_LEASE_START_FILETIME"
            };
            foreach (string present in Environment.GetEnvironmentVariables().Keys) {
                if (Array.Exists(keys, key => String.Equals(key, present, StringComparison.OrdinalIgnoreCase)))
                    return true;
            }
            return false;
        }
        internal static bool VerifyDesktopLease(string pythonExe, string pyArgs, string toolsDir, out string error) {
            error = null;
            if (!DesktopLeaseConfigured()) return true;
            if (String.IsNullOrEmpty(pythonExe) || String.IsNullOrEmpty(toolsDir)) {
                error = "python executable or tools directory missing for lease check";
                return false;
            }
            string pyPrefix = (pyArgs != null && pyArgs.StartsWith("-3 ", StringComparison.Ordinal)) ? "-3 " : "";
            var check = new ProcessStartInfo(
                pythonExe,
                pyPrefix + "-B -c \"import sys; sys.path.insert(0, sys.argv[1]); import modops_shared; lease=modops_shared.require_desktop_lease('service_claim'); sys.exit(2) if lease is None else print('DBW_LEASE_VERIFIED')\" "
                    + AddModsDialog.Quote(toolsDir));
            check.UseShellExecute = false;
            check.CreateNoWindow = true;
            check.RedirectStandardOutput = true;
            check.RedirectStandardError = true;
            check.StandardOutputEncoding = Encoding.UTF8;
            check.StandardErrorEncoding = Encoding.UTF8;
            var output = new StringBuilder();
            var errBuf = new StringBuilder();
            var errSync = new object();
            var outEnd = new ManualResetEventSlim(); var errEnd = new ManualResetEventSlim();
            try {
                using (var proc = new Process { StartInfo = check }) {
                    proc.OutputDataReceived += (s, d) => {
                        if (d.Data != null) {
                            lock (errSync) output.AppendLine(d.Data);
                        } else outEnd.Set();
                    };
                    proc.ErrorDataReceived += (s, d) => {
                        if (d.Data != null) {
                            lock (errSync) errBuf.AppendLine(d.Data);
                        } else errEnd.Set();
                    };
                    if (!proc.Start()) {
                        error = "desktop lease helper did not start";
                        return false;
                    }
                    proc.BeginOutputReadLine();
                    proc.BeginErrorReadLine();
                    if (!proc.WaitForExit(5000)) {
                        try { if (!proc.HasExited) proc.Kill(); } catch (Exception) { }
                        error = "desktop lease check timed out";
                        return false;
                    }
                    GoStop.WaitProcessAndStreams(proc, outEnd, errEnd, 5000); // missing output fails the check below
                    if (proc.ExitCode != 0) {
                        string msg;
                        lock (errSync) msg = errBuf.ToString().Trim();
                        error = String.IsNullOrEmpty(msg) ? ("exit " + proc.ExitCode.ToString(CultureInfo.InvariantCulture)) : msg;
                        return false;
                    }
                    lock (errSync) {
                        if (output.ToString().Trim() != "DBW_LEASE_VERIFIED") {
                            error = "desktop lease helper did not verify a lease";
                            return false;
                        }
                    }
                    return true;
                }
            } catch (Exception ex) {
                error = ex.Message;
                return false;
            }
        }
        private string UniqueStamp() {
            string stamp = Stamp(), candidate = stamp; int duplicate = 0;
            while (File.Exists(Path.Combine(options.Queue, "run-" + candidate + ".log")) ||
                   File.Exists(Path.Combine(options.Queue, "run-" + candidate + ".exit"))) {
                duplicate++; candidate = stamp + "-" + duplicate.ToString("D2");
            }
            return candidate;
        }
        internal void Poll(bool allowConsume = true) {
            if (logUnavailableReason != null && !logBannerNoted) {
                logBannerNoted = true;
                SetStatus("log file unavailable: " + logUnavailableReason);
            }
            if (ledgerPending) {
                if (DateTime.UtcNow < nextLedgerRetryUtc) return;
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
            if (!enabled) {
                if (!stoppedRecorded && queueLock != null) RecordStopped();
                return;
            }
            if (!allowConsume || queueLock == null) return;
            if (File.Exists(Path.Combine(options.Queue, "stop"))) {
                DisableCore(true); return;
            }
            string request = Path.Combine(options.Queue, "request");
            if (!File.Exists(request)) {
                if (!legacyDeferred)
                    SetStatus(gate.Holder == "manual" ?
                        "自動驗證：等待手動執行結束" : "自動驗證：等待 request");
                return;
            }
            // WMI is never queried during an idle tick. When a request is
            // pending behind a legacy runner, recheck at most every five seconds.
            if (legacyDeferred && DateTime.UtcNow < nextLegacyCheck) return;
            LegacyState legacy = CheckLegacy();
            NoteLegacy(legacy);
            if (legacy != LegacyState.Clear) return;
            RecoverInterrupted();
            if (!gate.TryClaim("service")) {
                SetStatus("自動驗證：等待手動執行結束"); return;
            }
            string reservedLog = null;
            bool ledgerStarted = false, claimSucceeded = false;
            try {
                var psi = factory(); // fails before consuming request
                string leaseError;
                if (!VerifyDesktopLease(psi.FileName, psi.Arguments, Path.Combine(options.Worktree, "tools"), out leaseError)) {
                    DisableCore(true);
                    SetStatus("自動驗證：租約已失效");
                    return;
                }
                psi.UseShellExecute = false; psi.CreateNoWindow = true;
                psi.RedirectStandardOutput = true; psi.RedirectStandardError = true;
                psi.StandardOutputEncoding = Encoding.UTF8;
                psi.StandardErrorEncoding = Encoding.UTF8;
                psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
                // The checks above can take seconds: honour a stop, an exit or an
                // open confirmation that arrived meanwhile. The request stays queued.
                if (wanted < 0 || (mayClaim != null && !mayClaim())) return;
                // Claim first: losing a race with the old runner must never
                // produce a synthetic run N -> / exit -1 controller record.
                claimedRequest = Path.Combine(options.Queue,
                    "request." + Process.GetCurrentProcess().Id.ToString(
                        CultureInfo.InvariantCulture) + "." + Guid.NewGuid().ToString("N"));
                if (BeforeClaim != null) BeforeClaim(request); // synthetic race only
                File.Move(request, claimedRequest);
                claimSucceeded = true;
                string stamp = UniqueStamp();
                reservedLog = Path.Combine(options.Queue, "run-" + stamp + ".log");
                string completed = Path.Combine(options.Queue, "run-" + stamp + ".exit");
                using (var reserved = new FileStream(reservedLog, FileMode.CreateNew,
                                                      FileAccess.Write, FileShare.Read)) { }
                int nextRun = runs + 1;
                Append(RunnerLog, "[runner] run " + nextRun + " -> " + reservedLog);
                runs = nextRun; logFile = reservedLog; exitFile = completed;
                ledgerStarted = true;
                output = new StreamWriter(
                    new FileStream(reservedLog, FileMode.Append, FileAccess.Write,
                                   FileShare.ReadWrite), new UTF8Encoding(true)) {
                    AutoFlush = true, NewLine = "\n" };
                active = new Process { StartInfo = psi };
                var outEnd = new ManualResetEventSlim(); var errEnd = new ManualResetEventSlim();
                outDone = outEnd; errDone = errEnd;
                // A surviving grandchild may write late: never into the next run's log.
                active.OutputDataReceived += (sender, data) => {
                    if (data.Data == null) outEnd.Set();
                    else if (sender == active) WriteChildLine(data.Data);
                };
                active.ErrorDataReceived += (sender, data) => {
                    if (data.Data == null) errEnd.Set();
                    else if (sender == active) WriteChildLine(data.Data);
                };
                active.Start();
                try { OwnedJob.Assign(active); }
                catch {
                    try { if (!active.HasExited) active.Kill(); } catch (Exception) { }
                    throw; // refuse an unowned process
                }
                active.BeginOutputReadLine(); active.BeginErrorReadLine();
                File.Delete(claimedRequest);
                claimedRequest = null;
                interrupted = null; // superseded by this run
                SetStatus("自動驗證：執行中（第 " + runs + " 次）");
            } catch (Exception ex) {
                string retainedClaim = null;
                bool restoreFailed = false;
                try {
                    if (active != null) {
                        try { if (!active.HasExited) active.Kill(); } catch (Exception) { }
                        active.Dispose(); active = null;
                    }
                    OwnedJob.Close();
                    lock (outputLock) {
                        if (output != null) { output.Dispose(); output = null; }
                    }
                    if (claimedRequest != null && File.Exists(claimedRequest)) {
                        if (!File.Exists(request)) File.Move(claimedRequest, request);
                        else {
                            // Another controller request arrived meanwhile:
                            // retain this claim and stop instead of losing it.
                            enabled = false;
                            retainedClaim = claimedRequest;
                        }
                    }
                    if (!ledgerStarted && reservedLog != null &&
                        File.Exists(reservedLog)) File.Delete(reservedLog);
                } catch (Exception) {
                    enabled = false; // never consume while claim recovery is uncertain
                    restoreFailed = true;
                    if (claimedRequest != null && File.Exists(claimedRequest))
                        retainedClaim = claimedRequest;
                } finally {
                    if (ledgerStarted) {
                        completedCode = -1; exitWritten = false; ledgerPending = true;
                        FlushCompletion();
                    } else {
                        logFile = null; exitFile = null;
                        if (!enabled) { RecordStopped(); ReleaseQueueLock(); }
                    }
                    claimedRequest = null;
                    if (retainedClaim != null)
                        SetStatus("自動驗證：已停止；保留請求 " +
                            Path.GetFileName(retainedClaim) +
                            "（需手動重新排隊）；原因：" + ex.Message);
                    else if (restoreFailed)
                        SetStatus("自動驗證：已停止；請求還原狀態不明：" + ex.Message);
                    else if (!claimSucceeded && File.Exists(request))
                        SetStatus("自動驗證：啟動未完成 " + ex.GetType().Name +
                                  ": " + ex.Message + "；request 仍在佇列");
                    else if (!claimSucceeded)
                        SetStatus("自動驗證：request 已由其他程序取得");
                    else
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
                    catch (IOException error) {
                        logWriteFailed = true;
                        logUnavailableReason = error.Message;
                        // Logging is auxiliary. A broken disk or sharing
                        // violation must NEVER close the kill-on-close Job.
                        StreamWriter failed = output;
                        output = null;
                        try { failed.Dispose(); }
                        catch (IOException) { }
                        catch (ObjectDisposedException) { }
                    }
                }
            }
        }
        private void Finish() {
            int code = -1;
            Process finished = active;
            try {
                if (!GoStop.WaitProcessAndStreams(finished, outDone, errDone, 5000))
                    WriteChildLine("[runner] output pipes still held after exit; this log may be incomplete");
                code = finished.ExitCode;
            }
            catch (Exception) { }
            finally {
                try {
                    lock (outputLock) {
                        if (output != null) { output.Dispose(); output = null; }
                    }
                } catch (Exception) { logWriteFailed = true; }
                try { finished.Dispose(); } catch (Exception) { }
                // Pending before inactive: Running never reads false in between.
                completedCode = code; exitWritten = false; ledgerPending = true;
                nextLedgerRetryUtc = DateTime.MinValue;
                active = null;
                OwnedJob.Close();
                if (gate.Holder == "service") gate.Release("service");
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
                    Append(RunnerLog, "[runner] snapshot restore hint: inspect [snapshot] in " +
                        logFile + "; restore before a new go");
                    snapshotNoted = true;
                }
                ledgerPending = false;
                logFile = null; exitFile = null;
                forcedByOwner = false;
                logWriteFailed = false;
                logUnavailableReason = null;
                logBannerNoted = false;
                forcedNoted = false;
                snapshotNoted = false;
                logFailureNoted = false;
                if (!enabled) {
                    RecordStopped(); ReleaseQueueLock();
                    SetStatus("自動驗證：已停止");
                } else SetStatus("自動驗證：本次結束 " + completedCode);
            } catch (Exception) {
                // One attempt per tick; retry after a delay instead of a
                // Thread.Sleep loop on the WinForms UI message pump.
                nextLedgerRetryUtc = DateTime.UtcNow.AddMilliseconds(
                    LedgerRetryMilliseconds);
                SetStatus("自動驗證：已結束，退出日誌待重試");
            }
        }
        internal void StopActiveForExit() {
            Process current = active;
            if (current == null || forcedByOwner) return;
            forcedByOwner = true;
            ThreadPool.QueueUserWorkItem(delegate { GoStop.StopTree(current); });
        }
        private void NoteSessionEnd(string cause) {
            if (shutdownNoted) return;
            shutdownNoted = true;
            if (active != null || ledgerPending) {
                try {
                    Append(RunnerLog, "[runner] run " + runs +
                        " interrupted by " + cause);
                } catch (Exception) { }
            }
            Disable();
            WaitIdle(1500); // Windows waits for this handler: stay under two seconds
        }
        internal void NoteWindowsShutdown() {
            NoteSessionEnd("Windows shutdown");
        }
        internal void NoteTaskManagerClose() {
            NoteSessionEnd("Task Manager");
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
        private volatile bool exiting, systemClosing, confirming; // read by the runner's worker
        internal bool HasActiveOwnedRun {
            get {
                return runner != null && runner.Running ||
                    window != null && !window.IsDisposed && window.ManualRunning;
            }
        }
        internal string RollbackWarningText() {
            if (window != null && !window.IsDisposed)
                return window.RollbackWarningText();
            return L.Get("rollback", "zh") + "\n" +
                "(see the [snapshot] line in the verification run log)";
        }

        internal VerificationApplication(string repo, bool startAsService) {
            root = repo; serviceMode = startAsService;
            var settings = LauncherSettings.Load(root, LauncherSettings.UserFile);
            // An unattended service must not run on default paths.
            if (startAsService && settings.Problem != null) throw new InvalidDataException(settings.Problem);
            runner = new VerificationRunner(settings.Service, gate) { SettingsProblem = settings.Problem };
            var ui = new WindowsFormsSynchronizationContext();
            runner.StartWorker(work => {
                try { ui.Post(delegate { work(); }, null); }
                catch (InvalidOperationException) { } // message loop already gone
            });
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
                if ((exiting || (serviceMode && runner.StoppedByFile && window == null)) &&
                    !runner.Running && !runner.Busy) { Shutdown(); return; }
                runner.PollAsync(() => !exiting && !systemClosing && !confirming);
            };
            timer.Start();
            if (startAsService) runner.Enable();
            else OpenWindow();
        }
        internal static bool ActualSessionEnd(int msg, IntPtr wParam) {
            return msg == 0x0016 && wParam != IntPtr.Zero;
        }
        private sealed class ActivationWindow : NativeWindow {
            private readonly VerificationApplication owner;
            internal ActivationWindow(VerificationApplication app) {
                owner = app; CreateHandle(new CreateParams { Caption = "DragonBreakActivation" });
            }
            protected override void WndProc(ref Message message) {
                // WM_QUERYENDSESSION must not disable the runner: another app
                // can veto shutdown, and ENDSESSION(FALSE) cancels it.
                if (message.Msg == 0x0011) {
                    message.Result = new IntPtr(1);
                    return;
                }
                if (VerificationApplication.ActualSessionEnd(
                        message.Msg, message.WParam)) {
                    owner.systemClosing = true;
                    owner.runner.NoteWindowsShutdown();
                }
                if (message.Msg == Program.ActivateMessage) { owner.OpenWindow(); return; }
                base.WndProc(ref message);
            }
        }
        private void OpenWindow() {
            if (window == null || window.IsDisposed) {
                window = new LauncherForm(root, false, runner, gate, serviceMode);
                window.FormClosing += (sender, e) => {
                    if (e.CloseReason == CloseReason.WindowsShutDown) {
                        // WM_ENDSESSION(TRUE) on ActivationWindow is the sole
                        // authority; FormClosing may run during a query.
                        return;
                    }
                    if (e.CloseReason == CloseReason.TaskManagerClosing) {
                        systemClosing = true; runner.NoteTaskManagerClose(); return;
                    }
                    if (e.Cancel || exiting) return;
                    if (serviceMode || runner.Enabled || runner.Running) {
                        e.Cancel = true; window.Hide(); window.ShowInTaskbar = false;
                    }
                };
                window.FormClosed += (sender, e) => {
                    window = null;
                    if (systemClosing || (!runner.Enabled && !runner.Running)) {
                        exiting = true; Shutdown(); // the timer finishes this if the worker is busy
                    }
                };
            }
            window.ShowInTaskbar = true; window.Show();
            if (window.WindowState == FormWindowState.Minimized)
                window.WindowState = FormWindowState.Normal;
            window.Activate();
        }
        private bool Confirm(string message, MessageBoxIcon icon) {
            // Nested modal message loops can tick the UI timer. No new request
            // may be claimed until the owner answers Yes or No.
            if (confirming) return false;
            confirming = true;
            try {
                return MessageBox.Show(message, "Dragon Break Workshop",
                    MessageBoxButtons.YesNo, icon) == DialogResult.Yes;
            } finally { confirming = false; }
        }
        private void RequestForcedStop() {
            // An owner can escalate after choosing graceful Exit while a run
            // remains active. This menu item stays available until completion.
            if (!runner.Running || confirming) return;
            if (!Confirm("強制停止會直接終止 go 程序樹。仍要強制停止？\n" +
                         RollbackWarningText(),
                         MessageBoxIcon.Warning)) return;
            exiting = true;
            runner.Disable();
            runner.StopActiveForExit();
        }
        private void RequestExit() {
            if (exiting || confirming) return;
            if (runner.Running) {
                if (!Confirm("驗證執行中。結束於本次執行完成後，不會強制終止 go。確定？",
                             MessageBoxIcon.Information)) return;
                exiting = true; runner.Disable(); return;
            }
            if (window != null && window.ManualRunning) {
                confirming = true;
                try {
                    if (window.RequestManualExit()) {
                        runner.Disable(); exiting = true;
                    }
                } finally { confirming = false; }
                return;
            }
            exiting = true; runner.Disable(); Shutdown();
        }
        private void Shutdown() {
            if (!systemClosing && (runner.Running || runner.Busy ||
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
        private static void CheckInterrupted(string queue, string worktree, Func<ProcessStartInfo> fakeGo) {
            Directory.CreateDirectory(queue);
            var settings = new ServiceOptions { Queue = queue, Worktree = worktree, Profile = "Synthetic" };
            string request = Path.Combine(queue, "request"), ledger = Path.Combine(queue, "runner.log");
            string orphan = Path.Combine(queue, "run-20261222-002052"), done = Path.Combine(queue, "run-20261221-000000");
            string dead = Path.Combine(queue, "request.2147483644." + Guid.NewGuid().ToString("N"));
            string live = Path.Combine(queue, "request." + Process.GetCurrentProcess().Id.ToString(
                CultureInfo.InvariantCulture) + "." + Guid.NewGuid().ToString("N"));
            File.WriteAllText(orphan + ".log", "cut short\n");
            File.WriteAllText(done + ".log", "finished\n"); File.WriteAllText(done + ".exit", "7\n");
            File.WriteAllText(dead, "dead\n"); File.WriteAllText(live, "live\n");
            Func<VerificationRunner> create = () => new VerificationRunner(settings, new GoGate(), fakeGo) {
                LegacyRunning = () => false, LegacyRetrySeconds = 0 };
            using (new FileStream(Path.Combine(queue, "service.lock"), FileMode.OpenOrCreate,
                                  FileAccess.ReadWrite, FileShare.None)) {
                VerificationRunner rival = create(); rival.Enable();
                Check(!rival.Enabled && rival.Interrupted == null && !File.Exists(orphan + ".exit") &&
                      !File.Exists(ledger), "a second instance never marks a live run");
            }
            VerificationRunner blocked = create(); blocked.LegacyRunning = () => true;
            blocked.Enable(); blocked.Disable();
            Check(!File.Exists(orphan + ".exit"), "a legacy runner's live run is never marked");
            string first = null;
            for (int start = 0; start < 2; start++) {
                VerificationRunner service = create(); service.Enable(); service.Poll(); service.Poll();
                string text = File.ReadAllText(ledger, Encoding.UTF8);
                Check(service.Enabled && service.Runs == 0 && !service.Running && !File.Exists(request) &&
                      File.Exists(dead) && File.Exists(live), "interrupted work is never relaunched or requeued");
                Check(File.ReadAllText(orphan + ".exit") == "-1\n" && File.ReadAllText(done + ".exit") == "7\n",
                      "only the orphan gets exit -1");
                Check(text.Split(new[] { "INTERRUPTED" }, StringSplitOptions.None).Length == 3 &&
                      text.Contains("INTERRUPTED run-20261222-002052 ") &&
                      text.Contains("INTERRUPTED " + Path.GetFileName(dead) + " "),
                      "each interruption is recorded once across starts");
                if (start == 0) first = service.Interrupted;
                else Check(service.Interrupted == null, "a recorded interruption is not reported again");
                service.Disable();
            }
            Check(first != null && first.Contains("run-20261222-002052") && first.Contains(Path.GetFileName(dead)),
                  "interruption is visible to the window");
            File.Delete(orphan + ".exit"); // e.g. .exit was not writable: marked again without a second line
            VerificationRunner resumed = create(); resumed.Enable();
            Check(resumed.Interrupted != null && File.Exists(orphan + ".exit") &&
                  File.ReadAllText(ledger, Encoding.UTF8).Split(new[] { "INTERRUPTED" },
                      StringSplitOptions.None).Length == 3, "a retried recovery adds no duplicate line");
            resumed.RequeueInterrupted();
            Check(resumed.Interrupted == null && File.Exists(request) && resumed.Runs == 0, "owner click queues one request");
            resumed.Poll();
            Check(resumed.Runs == 1 && !File.Exists(request), "requeued request runs normally");
            Until(resumed, () => !resumed.Running);
            resumed.Disable();
        }
        internal static int Run() {
            string temp = Path.Combine(Path.GetTempPath(), "DragonBreak-service-" +
                                       Guid.NewGuid().ToString("N"));
            try {
                Check(!VerificationApplication.ActualSessionEnd(0x0011, new IntPtr(1)) &&
                      !VerificationApplication.ActualSessionEnd(0x0016, IntPtr.Zero) &&
                      VerificationApplication.ActualSessionEnd(0x0016, new IntPtr(1)),
                      "only accepted WM_ENDSESSION disables service; query/cancel do not");
                var defaults = ServiceOptions.Read(new Dictionary<string, object>());
                Check(defaults.Queue == ServiceOptions.DefaultQueue &&
                      defaults.Queue.StartsWith(Environment.GetFolderPath(
                          Environment.SpecialFolder.LocalApplicationData), StringComparison.OrdinalIgnoreCase) &&
                      defaults.Worktree == AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/') &&
                      defaults.Profile == "ModOps-Main" && defaults.WaitSeconds == 900,
                      "service default settings");
                var custom = ServiceOptions.Read(new Dictionary<string, object> {
                    {"service", new Dictionary<string, object> {
                        {"queue", Path.Combine(temp, "queue")},
                        {"worktree", Path.Combine(temp, "worktree")},
                        {"profile", "Synthetic"}, {"wait_seconds", 3} }} });
                Check(custom.Profile == "Synthetic" && custom.WaitSeconds == 3,
                      "service settings override");
                string fakeRoot = Path.Combine(temp, "settings");
                string fakeUi = Path.Combine(temp, "launcher-settings.json");
                var preference = new LauncherSettings { ServiceAutostart = false };
                preference.Save(fakeRoot, fakeUi);
                Check(!StartupTask.Preferred(JsonStore.Read(Path.Combine(
                      fakeRoot, "config", "local-settings.json"))) &&
                      !LauncherSettings.Load(fakeRoot, fakeUi).ServiceAutostart,
                      "owner opt-out persists false in local-settings.json");
                preference.ServiceAutostart = true;
                preference.Save(fakeRoot, fakeUi);
                Check(LauncherSettings.Load(fakeRoot, fakeUi).ServiceAutostart,
                      "owner opt-in persists true");
                try {
                    ServiceOptions.Read(new Dictionary<string, object> {
                        {"service", new Dictionary<string, object> {{"wait_seconds", -3}}} });
                    throw new Exception("accepted invalid wait_seconds");
                } catch (InvalidDataException) { }

                // Every scheduler operation is injected. No real Task Scheduler,
                // queue, runner or game is contacted by this self-test.
                string exe = @"C:\Program Files\Dragon Break\DragonBreak.exe";
                string movedExe = @"C:\Moved Dragon Break\DragonBreak.exe";
                string account = @"LAB\Owner";
                string expected = StartupTask.TaskXml(exe, account);
                var doc = new XmlDocument();
                doc.XmlResolver = null; doc.LoadXml(expected);
                Check(doc.GetElementsByTagName("LogonTrigger", "*").Count == 1 &&
                      doc.GetElementsByTagName("ExecutionTimeLimit", "*")[0].InnerText == "PT0S" &&
                      doc.GetElementsByTagName("RunLevel", "*")[0].InnerText == "LeastPrivilege" &&
                      doc.GetElementsByTagName("MultipleInstancesPolicy", "*")[0].InnerText == "IgnoreNew" &&
                      doc.GetElementsByTagName("DisallowStartIfOnBatteries", "*")[0].InnerText == "false" &&
                      doc.GetElementsByTagName("StopIfGoingOnBatteries", "*")[0].InnerText == "false" &&
                      doc.GetElementsByTagName("Interval", "*")[0].InnerText == "PT1M" &&
                      doc.GetElementsByTagName("Count", "*")[0].InnerText == "3" &&
                      doc.GetElementsByTagName("LogonType", "*")[0].InnerText == "InteractiveToken" &&
                      doc.GetElementsByTagName("Command", "*")[0].InnerText == exe &&
                      doc.GetElementsByTagName("Arguments", "*")[0].InnerText == "--service" &&
                      doc.GetElementsByTagName("WorkingDirectory", "*")[0].InnerText ==
                          Path.GetDirectoryName(exe), "full logon task XML policy and path with spaces");
                string sampleXml = Path.Combine(Path.GetTempPath(), "task with spaces.xml");
                string[] argsCreate = StartupTask.RegisterArgs(sampleXml);
                Check(argsCreate[0] == "/Create" && Array.IndexOf(argsCreate, "/XML") >= 0 &&
                      Array.IndexOf(argsCreate, "/F") >= 0 &&
                      StartupTask.EncodeArgs(argsCreate).Contains("\"" + sampleXml + "\""),
                      "XML registration uses quoted absolute temp file");
                Check(StartupTask.Preferred(new Dictionary<string, object>()) &&
                      !StartupTask.Preferred(new Dictionary<string, object> {
                          {"service_autostart", false}}), "default-on and explicit opt-out");
                var started = new List<string>(); int sleeps = 0;
                Check(!JobEscape.Relaunch(() => false, (e, a) => started.Add(a), ms => sleeps++,
                                          () => false) &&
                      started.Count == 0, "no scheduler job: service stays in place");
                Check(JobEscape.Relaunch(() => true, (e, a) => started.Add(a), ms => sleeps++,
                                         () => started.Count > 0) &&
                      started.Count == 1 && started[0] == "--service-detached" && sleeps == 0,
                      "scheduler job: one detached relaunch through the shell");
                started.Clear();
                Check(JobEscape.Relaunch(() => true, (e, a) => started.Add(a), ms => sleeps++,
                                         () => true) && started.Count == 0,
                      "service already running: no second relaunch");
                sleeps = 0;
                Check(!JobEscape.Relaunch(() => true, (e, a) => { throw new IOException("no shell"); },
                                          ms => sleeps++, () => false) && sleeps == 12,
                      "shell unavailable: bounded retries, then keep running");
                started.Clear(); sleeps = 0;
                Check(!JobEscape.Relaunch(() => true, (e, a) => started.Add(a), ms => sleeps++,
                                          () => false) && started.Count == 12 && sleeps == 360,
                      "handoff that never takes the mutex: retried, then keep running");
                try {
                    StartupTask.Preferred(new Dictionary<string, object> {
                        {"service_autostart", "false"}});
                    throw new Exception("accepted non-boolean opt-out");
                } catch (InvalidDataException) { }
                var commands = new List<string[]>();
                string installedXml = null, lastTempXml = null;
                Func<string[], StartupTask.Reply> fakeScheduler = args => {
                    commands.Add(args);
                    if (args[0] == "/Query")
                        return installedXml == null ?
                            new StartupTask.Reply(1, "ERROR: The system cannot find the file specified.") :
                            new StartupTask.Reply(0, installedXml);
                    if (args[0] == "/Create") {
                        int at = Array.IndexOf(args, "/XML");
                        Check(at >= 0 && at + 1 < args.Length && File.Exists(args[at + 1]),
                              "registration XML exists only during fake runner call");
                        lastTempXml = args[at + 1];
                        byte[] raw = File.ReadAllBytes(lastTempXml);
                        Check(raw.Length > 2 && raw[0] == 0xFF && raw[1] == 0xFE,
                              "task XML is UTF-16 as schtasks /XML requires");
                        // Like a real export: the default RunLevel element is omitted.
                        installedXml = File.ReadAllText(lastTempXml, Encoding.Unicode)
                            .Replace("<RunLevel>LeastPrivilege</RunLevel>", "");
                    }
                    if (args[0] == "/Delete") installedXml = null;
                    return new StartupTask.Reply(0, "SUCCESS");
                };
                Check(commands.Count == 0, "no scheduler calls on preference parse");
                StartupTask.Inspection first = StartupTask.Ensure(
                    true, true, exe, account, fakeScheduler);
                Check(first.State == StartupTask.TaskState.Matched &&
                      commands.Count == 3 && commands[0][0] == "/Query" &&
                      commands[1][0] == "/Create" && commands[2][0] == "/Query" &&
                      !File.Exists(lastTempXml), "first start registers and removes XML");
                int beforeMatched = commands.Count;
                Check(StartupTask.Ensure(true, true, exe, account, fakeScheduler).State ==
                      StartupTask.TaskState.Matched &&
                      commands.Count == beforeMatched + 1 &&
                      commands[beforeMatched][0] == "/Query",
                      "matched startup is read-only");
                Check(StartupTask.Ensure(true, true, movedExe, account, fakeScheduler).State ==
                      StartupTask.TaskState.Matched &&
                      commands[beforeMatched + 2][0] == "/Create" &&
                      installedXml.Contains(movedExe) && !File.Exists(lastTempXml),
                      "moved executable repairs task from new XML");
                int beforeRunning = commands.Count;
                Check(StartupTask.EnsureRunning(true, StartupTask.TaskState.Matched,
                      () => true, fakeScheduler) == "" &&
                      commands.Count == beforeRunning,
                      "held service mutex suppresses task /Run");
                Check(StartupTask.EnsureRunning(true, StartupTask.TaskState.Matched,
                      () => false, fakeScheduler) == "" &&
                      commands.Count == beforeRunning + 1 &&
                      commands[beforeRunning][0] == "/Run" &&
                      commands[beforeRunning][2] == StartupTask.Name,
                      "UI start with no service launches via task once");
                Check(StartupTask.EnsureRunning(false, StartupTask.TaskState.Matched,
                      () => false, fakeScheduler) == "" &&
                      commands.Count == beforeRunning + 1,
                      "owner opt-out suppresses /Run");
                StartupTask.Set(false, movedExe, fakeScheduler);
                Check(installedXml == null &&
                      StartupTask.InspectDetail(fakeScheduler, movedExe, account).State ==
                      StartupTask.TaskState.Missing, "owner opt-out deletes task");
                int beforeDisabled = commands.Count;
                Check(StartupTask.Ensure(false, true, movedExe, account, fakeScheduler).State ==
                      StartupTask.TaskState.Missing && commands.Count == beforeDisabled,
                      "opted-out future starts do not register or query");
                int unknownCalls = 0;
                Func<string[], StartupTask.Reply> denied = args => {
                    unknownCalls++;
                    return new StartupTask.Reply(5, "Access is denied by synthetic policy");
                };
                Check(StartupTask.Ensure(true, true, exe, account, denied).State ==
                      StartupTask.TaskState.Unknown && unknownCalls == 1,
                      "unknown query never creates or deletes");
                try {
                    StartupTask.Set(false, exe, denied);
                    throw new Exception("unknown scheduler state was deleted");
                } catch (IOException) { }
                Check(unknownCalls == 2, "unknown opt-out queried only, never deleted");
                string failedTemp = null;
                Func<string[], StartupTask.Reply> failedCreate = args => {
                    if (args[0] == "/Create") {
                        int at = Array.IndexOf(args, "/XML");
                        failedTemp = args[at + 1];
                        Check(File.Exists(failedTemp), "failed registration temporary XML visible");
                        return new StartupTask.Reply(1, "synthetic registration denied");
                    }
                    return new StartupTask.Reply(1, "ERROR: The system cannot find the file specified.");
                };
                Check(StartupTask.Ensure(true, true, exe, account, failedCreate).State ==
                      StartupTask.TaskState.Unknown &&
                      failedTemp != null && !File.Exists(failedTemp),
                      "registration failure removes temporary XML");

                Directory.CreateDirectory(custom.Worktree);
                var gate = new GoGate();
                Func<ProcessStartInfo> fakeGo = () =>
                    new ProcessStartInfo(Application.ExecutablePath, "--service-fake-child") {
                        WorkingDirectory = custom.Worktree
                    };
                var service = new VerificationRunner(custom, gate, fakeGo);
                service.LegacyRunning = () => false; // NEVER query real processes in tests
                service.LegacyRetrySeconds = 0;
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
                forced.Disable(); // graceful Exit was chosen; force is still available
                forced.StopActiveForExit();
                Until(forced, () => !forced.Running);
                string forcedLedger = File.ReadAllText(
                    Path.Combine(forcedSettings.Queue, "runner.log"), Encoding.UTF8);
                Check(forcedLedger.Contains(" stopped by owner (forced)") &&
                      forcedLedger.Contains("snapshot restore hint") &&
                      forcedLedger.Contains("run-") &&
                      forcedLedger.Contains(".log; restore before a new go"),
                      "forced run has real per-run log filename and restore hint");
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
                string[] logFaultExits = Directory.GetFiles(
                    logSettings.Queue, "run-*.exit");
                Check(logFaultExits.Length == 1 &&
                      File.ReadAllText(logFaultExits[0], Encoding.ASCII).Trim() == "7",
                      "a service logfile IOException must not kill the owned child");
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

                var claimSettings = new ServiceOptions {
                    Queue = Path.Combine(temp, "unique-claim"),
                    Worktree = custom.Worktree, Profile = "Synthetic" };
                var claimGate = new GoGate();
                var claimRunner = new VerificationRunner(claimSettings, claimGate, fakeGo);
                claimRunner.LegacyRunning = () => false;
                claimRunner.Enable();
                string stale = Path.Combine(claimSettings.Queue, "request." +
                    Process.GetCurrentProcess().Id.ToString(CultureInfo.InvariantCulture));
                File.WriteAllText(stale, "old abandoned claim\n");
                string uniqueRequest = Path.Combine(claimSettings.Queue, "request");
                File.WriteAllText(uniqueRequest, "real controller request\n");
                claimRunner.Poll();
                Check(claimRunner.Runs == 1 && claimRunner.Running &&
                      File.Exists(stale) && !File.Exists(uniqueRequest),
                      "pre-existing request.pid never blocks unique claim");
                Until(claimRunner, () => !claimRunner.Running);
                claimRunner.Disable();

                var lostSettings = new ServiceOptions {
                    Queue = Path.Combine(temp, "lost-race"),
                    Worktree = custom.Worktree, Profile = "Synthetic" };
                var lostGate = new GoGate();
                var lost = new VerificationRunner(lostSettings, lostGate, fakeGo);
                int wmiChecks = 0;
                lost.LegacyRunning = () => { wmiChecks++; return false; };
                lost.Enable();
                int initialWmiChecks = wmiChecks;
                lost.Poll(); lost.Poll();
                Check(wmiChecks == initialWmiChecks, "idle ticks never query WMI");
                string vanished = Path.Combine(lostSettings.Queue, "request");
                File.WriteAllText(vanished, "claimed by other runner\n");
                lost.BeforeClaim = file => File.Delete(file); // deterministic race
                lost.Poll();
                lost.Poll();
                string noRunLedger = File.ReadAllText(
                    Path.Combine(lostSettings.Queue, "runner.log"), Encoding.UTF8);
                Check(lost.Runs == 0 && !lost.Running && lostGate.Holder == null &&
                      !noRunLedger.Contains("[runner] run 1 ->") &&
                      !noRunLedger.Contains("exit -1") &&
                      Directory.GetFiles(lostSettings.Queue, "run-*.log").Length == 0,
                      "lost request race records no phantom runs or exit ledger");
                lost.BeforeClaim = null;
                File.WriteAllText(vanished, "fresh request\n");
                lost.Poll();
                Check(lost.Runs == 1 && lost.Running &&
                      Directory.GetFiles(lostSettings.Queue, "run-*.log").Length == 1,
                      "subsequent valid request completes a unique claim");
                Until(lost, () => !lost.Running);
                lost.Disable();

                var legacySettings = new ServiceOptions {
                    Queue = Path.Combine(temp, "legacy-retry"),
                    Worktree = custom.Worktree, Profile = "Synthetic" };
                var legacy = new VerificationRunner(legacySettings, new GoGate(), fakeGo);
                int legacyChecks = 0;
                legacy.LegacyRetrySeconds = 0;
                legacy.LegacyCheck = () => ++legacyChecks == 1 ?
                    VerificationRunner.LegacyState.Unverified :
                    VerificationRunner.LegacyState.Clear;
                legacy.Enable();
                Check(legacy.Enabled && legacy.Status.Contains("WMI 檢查失敗"),
                      "WMI failure defers service without misleading legacy-alive label");
                legacy.Poll();
                Check(legacyChecks == 1, "deferred idle does not poll WMI repeatedly");
                File.WriteAllText(Path.Combine(legacySettings.Queue, "request"),
                                  "retry after WMI recovery\n");
                legacy.Poll();
                Check(legacyChecks == 2 && legacy.Running && legacy.Runs == 1,
                      "WMI unverified state retries when request exists");
                Until(legacy, () => !legacy.Running);
                legacy.Disable();

                var taskmgrSettings = new ServiceOptions {
                    Queue = Path.Combine(temp, "task-manager"),
                    Worktree = custom.Worktree, Profile = "Synthetic" };
                var taskmgr = new VerificationRunner(taskmgrSettings, new GoGate(), fakeGo);
                taskmgr.LegacyRunning = () => false;
                taskmgr.Enable();
                File.WriteAllText(Path.Combine(taskmgrSettings.Queue, "request"),
                                  "task manager close\n");
                taskmgr.Poll();
                taskmgr.NoteTaskManagerClose();
                Until(taskmgr, () => !taskmgr.Running);
                string taskLedger = File.ReadAllText(
                    Path.Combine(taskmgrSettings.Queue, "runner.log"), Encoding.UTF8);
                Check(taskLedger.Contains(" interrupted by Task Manager") &&
                      !taskLedger.Contains("interrupted by Windows shutdown"),
                      "Task Manager cause has a distinct ledger marker");

                var holdSettings = new ServiceOptions {
                    Queue = Path.Combine(temp, "retained-claim"),
                    Worktree = custom.Worktree, Profile = "Synthetic" };
                var hold = new VerificationRunner(holdSettings, new GoGate(), fakeGo);
                hold.LegacyRunning = () => false;
                hold.Enable();
                string holdRequest = Path.Combine(holdSettings.Queue, "request");
                File.WriteAllText(holdRequest, "old controller request\n");
                hold.AppendFault = (file, line) => {
                    if (line.Contains(" -> ")) {
                        File.WriteAllText(holdRequest, "new controller request\n");
                        throw new IOException("synthetic locked ledger");
                    }
                };
                hold.Poll();
                string[] retained = Array.FindAll(
                    Directory.GetFiles(holdSettings.Queue, "request.*"),
                    file => !String.Equals(Path.GetFileName(file), "request",
                                           StringComparison.OrdinalIgnoreCase));
                Check(!hold.Enabled && retained.Length == 1 &&
                      hold.Status.Contains("已停止") &&
                      hold.Status.Contains(Path.GetFileName(retained[0])) &&
                      hold.Status.Contains("手動重新排隊") &&
                      File.Exists(holdRequest),
                      "retained claim name and stopped status; enabled=" +
                      hold.Enabled + " count=" + retained.Length +
                      " status=" + hold.Status + " files=" +
                      String.Join(",", retained));

                var failureSettings = new ServiceOptions {
                    Queue = Path.Combine(temp, "factory-failure"),
                    Worktree = custom.Worktree, Profile = "Synthetic" };
                var failure = new VerificationRunner(failureSettings, new GoGate(),
                    () => { throw new IOException("synthetic factory error"); });
                failure.LegacyRunning = () => false;
                failure.Enable();
                string failureRequest = Path.Combine(failureSettings.Queue, "request");
                File.WriteAllText(failureRequest, "factory request\n");
                failure.Poll();
                Check(File.Exists(failureRequest) &&
                      failure.Status.Contains("synthetic factory error") &&
                      failure.Status.Contains("request 仍在佇列") &&
                      !failure.Status.Contains("已由其他程序取得"),
                      "factory error keeps request with precise cause");
                failure.Disable();

                var sharingSettings = new ServiceOptions {
                    Queue = Path.Combine(temp, "sharing-failure"),
                    Worktree = custom.Worktree, Profile = "Synthetic" };
                var sharing = new VerificationRunner(sharingSettings, new GoGate(), fakeGo);
                sharing.LegacyRunning = () => false;
                sharing.Enable();
                string sharingRequest = Path.Combine(sharingSettings.Queue, "request");
                File.WriteAllText(sharingRequest, "sharing request\n");
                FileStream exclusive = null;
                sharing.BeforeClaim = file => {
                    exclusive = new FileStream(file, FileMode.Open,
                                               FileAccess.Read, FileShare.None);
                };
                try { sharing.Poll(); }
                finally { if (exclusive != null) exclusive.Dispose(); }
                Check(File.Exists(sharingRequest) &&
                      sharing.Status.Contains("request 仍在佇列") &&
                      !sharing.Status.Contains("已由其他程序取得"),
                      "sharing violation reports actual retained request");
                sharing.Disable();

                var ledgerSettings = new ServiceOptions {
                    Queue = Path.Combine(temp, "nonblocking-ledger"),
                    Worktree = custom.Worktree, Profile = "Synthetic" };
                var ledgerRunner = new VerificationRunner(ledgerSettings, new GoGate(), fakeGo);
                ledgerRunner.LegacyRunning = () => false;
                ledgerRunner.Enable();
                string ledgerRequest = Path.Combine(ledgerSettings.Queue, "request");
                File.WriteAllText(ledgerRequest, "ledger request\n");
                ledgerRunner.AppendFault = (file, line) => {
                    if (line.Contains(" -> "))
                        throw new IOException("synthetic ledger sharing violation");
                };
                Stopwatch stopwatch = Stopwatch.StartNew();
                ledgerRunner.Poll();
                stopwatch.Stop();
                Check(stopwatch.ElapsedMilliseconds < 450 &&
                      File.Exists(ledgerRequest) && !ledgerRunner.Running,
                      "one ledger attempt per tick, no 2s UI blocking loop");
                ledgerRunner.AppendFault = null;
                ledgerRunner.Poll();
                Check(ledgerRunner.Running, "ledger recovers after external lock is lifted");
                Until(ledgerRunner, () => !ledgerRunner.Running);
                ledgerRunner.Disable();

                CheckInterrupted(Path.Combine(temp, "interrupted"), custom.Worktree, fakeGo);
                Console.WriteLine("SERVICE-SELF-TEST PASS: interrupted runs, session end, claimed request status, sharing, nonblocking ledger, OS queue");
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
