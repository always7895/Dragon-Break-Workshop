using System; using System.Collections.Generic; using System.Diagnostics; using System.Globalization; using System.IO;
using System.IO.Compression; using System.Linq; using System.Runtime.InteropServices; using System.Security.Principal;
using System.Text; using System.Text.RegularExpressions; using System.Threading; using System.Web.Script.Serialization;
using System.Windows.Forms;
namespace DragonBreak {
    // The newest answer of `modops.py due`, or what kept it from answering (DBW_ reasons).
    internal sealed class Report {
        internal readonly string Reason, Zh; internal string Note = ""; internal bool Run; // Note: the warning below "Ready to play"
        internal DateTime At = DateTime.UtcNow;
        internal Report(string reason, string zh) { Reason = reason; Zh = zh; }
    }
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
                if (String.IsNullOrWhiteSpace(options.Profile) || options.Profile == "." || options.Profile == ".." ||
                    options.Profile.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0)
                    throw new InvalidDataException("local-settings.service.profile is invalid");
            }
            if (data.TryGetValue("wait_seconds", out raw) &&
                (!Int32.TryParse(Convert.ToString(raw), out options.WaitSeconds) ||
                 options.WaitSeconds < 0 || options.WaitSeconds > 86400))
                throw new InvalidDataException("local-settings.service.wait_seconds must be 0..86400");
            return options;
        }
        private static string ReadPath(object raw, string name) {
            string value = raw as string;
            if (String.IsNullOrWhiteSpace(value) || value.IndexOfAny(Path.GetInvalidPathChars()) >= 0 || !Path.IsPathRooted(value))
                throw new InvalidDataException("local-settings.service." + name + " must be an absolute path");
            return Path.GetFullPath(value);
        }
    }

    // MO2 starts every tool with CREATE_BREAKAWAY_FROM_JOB, and an elevated MO2 would own the
    // game and the saves. A copy started by a browser, a scheduler or an elevated shell therefore
    // hands itself to Explorer: the signed-in user's own token, no foreign job.
    internal static class CleanStart {
        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool IsProcessInJob(IntPtr process, IntPtr job, out bool result);
        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool QueryInformationJobObject(IntPtr job, int infoClass, byte[] info, int length, IntPtr returned);
        [DllImport("kernel32.dll")] private static extern IntPtr GetCurrentProcess();
        // Same test as modops.require_job_breakaway: the innermost job must
        // allow JOB_OBJECT_LIMIT_BREAKAWAY_OK (0x800).
        internal static bool JobBlocksMo2() {
            bool inJob;
            if (!IsProcessInJob(GetCurrentProcess(), IntPtr.Zero, out inJob) || !inJob) return false;
            var info = new byte[144]; // JOBOBJECT_EXTENDED_LIMIT_INFORMATION (x64)
            return QueryInformationJobObject(IntPtr.Zero, 9, info, info.Length, IntPtr.Zero) &&
                (BitConverter.ToInt32(info, 16) & 0x800) == 0;
        }
        internal static bool IsElevated() {
            using (var user = WindowsIdentity.GetCurrent())
                return new WindowsPrincipal(user).IsInRole(WindowsBuiltInRole.Administrator);
        }
        // Once only: with UAC switched off Explorer itself is elevated.
        internal static bool Needed(bool blocked, bool elevated, bool restarted) { return (blocked || elevated) && !restarted; }
        internal static string Target = Application.ExecutablePath; // the exe that every shortcut opens
        internal static bool Start(string arguments) {
            // explorer.exe takes no arguments for the program it opens; a shortcut carries them.
            string link = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                       "DragonBreak", "verification-service.lnk");
            try {
                int session = Process.GetCurrentProcess().SessionId;
                if (!Array.Exists(Process.GetProcessesByName("explorer"), p => p.SessionId == session)) return false;
                WriteLink(link, Target, arguments);
                using (Process.Start(new ProcessStartInfo("explorer.exe", "\"" + link + "\"") { UseShellExecute = false })) { }
                return true;
            } catch (Exception) { return false; }
        }
        internal static void WriteLink(string path, string target, string arguments) {
            Directory.CreateDirectory(Path.GetDirectoryName(path));
            dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("WScript.Shell", true));
            dynamic link = shell.CreateShortcut(path);
            link.TargetPath = target; link.Arguments = arguments;
            link.WorkingDirectory = Path.GetDirectoryName(target);
            link.Save();
        }
    }

    // The program lives in one folder of its user. A copy opened in Downloads, on a stick or in the preview of a zip moves there first.
    internal static class Home {
        internal static string Folder { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Programs", "DragonBreak"); } }
        // The exe that goes on instead of this one, or null: this one stays.
        internal static string Move(string root, string exe, string home, IEnumerable<string> downloads, Func<string, bool> install) {
            string there = Path.Combine(home, "DragonBreak.exe"), git = Path.Combine(root, ".git"), unpacked = null;
            if (String.Equals(root, home, StringComparison.OrdinalIgnoreCase) || File.Exists(git) || Directory.Exists(git)) return null;
            if (new[] { "DragonBreak.exe", @"tools\modops.py", @"config\modlist-catalog.json" }.All(part => File.Exists(Path.Combine(home, part)))) return there; // it renews itself
            try { // Explorer's preview unpacks only the exe: find the zip that holds the same one
                if (!File.Exists(Path.Combine(root, "tools", "setup.ps1"))) root = unpacked = Unpack(exe, downloads);
                return root != null && install(root) && File.Exists(there) ? there : null;
            } catch (Exception ex) { Console.Error.WriteLine("Fixed folder: " + ex.Message); return null; }
            finally { try { if (unpacked != null) Directory.Delete(unpacked, true); } catch (IOException) { } } }
        // A power cut in the middle of an update (modops_selfupdate.swap): the old version comes back. The exe goes last, so with it the new one is whole.
        internal static void Repair(string home) {
            string work = Path.Combine(home, ".update"), mark = Path.Combine(work, "swapping"), exe = "DragonBreak.exe"; if (!File.Exists(mark)) return;
            if (!File.Exists(Path.Combine(home, exe)) || !File.Exists(Path.Combine(work, "old", exe)))
                foreach (string old in Directory.GetFileSystemEntries(Path.Combine(work, "old"))) {
                    string name = Path.GetFileName(old), here = Path.Combine(home, name);
                    if (File.Exists(here) || Directory.Exists(here)) Directory.Move(here, Path.Combine(work, "new", name)); // moves files too
                    Directory.Move(old, here); }
            File.Delete(mark); }
        private static string Unpack(string exe, IEnumerable<string> folders) {
            byte[] self = File.ReadAllBytes(exe); string to = Path.Combine(Path.GetTempPath(), "DragonBreak-" + Guid.NewGuid().ToString("N"));
            foreach (string folder in folders) if (Directory.Exists(folder)) foreach (string zip in Directory.GetFiles(folder, "Dragon*.zip")) try {
                using (ZipArchive archive = ZipFile.OpenRead(zip)) using (var copy = new MemoryStream()) {
                    ZipArchiveEntry entry = archive.GetEntry("DragonBreak.exe"); if (entry == null || entry.Length != self.Length) continue;
                    using (Stream packed = entry.Open()) packed.CopyTo(copy);
                    if (copy.ToArray().SequenceEqual(self)) { archive.ExtractToDirectory(to); return to; } }
            } catch (InvalidDataException) { } catch (IOException) { } // half a download, or one still being written
            return null; }
        internal static IEnumerable<string> Downloads() {
            dynamic shell = Activator.CreateInstance(Type.GetTypeFromProgID("Shell.Application", true)); // also a moved Downloads folder
            foreach (string name in new[] { "shell:Downloads", "shell:Desktop", "shell:Personal" }) yield return (string)shell.NameSpace(name).Self.Path; }
        internal static bool Install(string from) {
            using (Process setup = Process.Start(new ProcessStartInfo("powershell.exe", "-NoProfile -ExecutionPolicy Bypass -File \"" + Path.Combine(from, "tools", "setup.ps1") + "\" -Apply") {
                UseShellExecute = false, CreateNoWindow = true })) return setup.WaitForExit(300000) && setup.ExitCode == 0; }
    }
    // Where the owner plays: one desktop shortcut to Mod Organizer 2, written once. Who deletes it does not want it.
    internal static class Mo2Link {
        internal static string Link { get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.DesktopDirectory), "Mod Organizer 2.lnk"); } }
        internal static void Put(string mo2Root, string link, string userFile) {
            string exe = Path.Combine(mo2Root, "ModOrganizer.exe"), problem = null; var ui = JsonStore.ReadOrDefault(userFile, ref problem);
            if (problem != null || ui.ContainsKey("mo2_shortcut") || !File.Exists(exe)) return;
            if (!File.Exists(link)) CleanStart.WriteLink(link, exe, "");
            ui["mo2_shortcut"] = true; JsonStore.Write(userFile, ui);
        }
    }

    // A shortcut in the owner's Startup folder: Explorer opens it at sign-in, as the normal user.
    internal static class Autostart {
        internal const string MutexName = @"Local\DragonBreak-Launcher";
        internal static string Link { get { return Path.Combine(Environment.GetFolderPath(
            Environment.SpecialFolder.Startup), "Dragon Break Workshop.lnk"); } }
        internal static bool Preferred(Dictionary<string, object> local) {
            object value;
            if (!local.TryGetValue("service_autostart", out value)) return true;
            if (!(value is bool)) throw new InvalidDataException("local-settings.service_autostart must be boolean");
            return (bool)value;
        }
        internal static void Set(bool on, string link) {
            if (on) CleanStart.WriteLink(link, CleanStart.Target, "--service");
            else if (File.Exists(link)) File.Delete(link);
        }
        // Up to v1.10 a scheduled task did this job; without it an opt-out stays an opt-out.
        internal static void RemoveOldTask() {
            using (Process.Start(new ProcessStartInfo("schtasks.exe", "/Delete /TN \"DragonBreak Verification Service\" /F") {
                UseShellExecute = false, CreateNoWindow = true })) { }
        }
        internal static bool Running() {
            Mutex held;
            if (!Mutex.TryOpenExisting(MutexName, out held)) return false;
            held.Dispose(); return true;
        }
        // `DragonBreak.exe --install-service`: headless, no elevation.
        internal static int Install(string root, string link, Func<string, bool> start, Func<bool> running) {
            string problem = "";
            try {
                bool on = Preferred(JsonStore.Read(Path.Combine(root, "config", "local-settings.json")));
                Set(on, link);
                if (!on) { Console.WriteLine("SERVICE-INSTALL SKIPPED: service_autostart=false"); return 1; }
                if (!running() && !start("--service")) problem = "Explorer could not start the service";
                for (int wait = 0; wait < 60 && problem.Length == 0 && !running(); wait++) Thread.Sleep(250);
                if (problem.Length == 0 && !running()) problem = "the service did not start";
            } catch (Exception ex) { problem = ex.Message; }
            Console.WriteLine(problem.Length == 0 ? "SERVICE-INSTALL OK" : "SERVICE-INSTALL PROBLEM: " + problem);
            return problem.Length == 0 ? 0 : 1;
        }
    }

    // One go, update or restore: its process, kill-on-close job, log file and how far it is.
    internal sealed class ToolRun {
        internal readonly string Tool, LogPath; // Tool null: go
        internal readonly RunProgress Stages = new RunProgress();
        internal readonly Stopwatch Clock = new Stopwatch();
        internal volatile bool Stopped;
        internal volatile string Problem, LastLine = "";
        internal DateTime At = DateTime.MinValue; // when it ended
        private readonly object sync = new object();
        private readonly ManualResetEventSlim outEnd = new ManualResetEventSlim(), errEnd = new ManualResetEventSlim();
        private StreamWriter log;
        private Process process;
        private volatile object exitCode; // boxed int once the run has ended
        internal bool Ended { get { return exitCode != null; } }
        internal bool Succeeded { get { object code = exitCode; return code != null && (int)code == 0 && !Stopped && !Stages.Failed; } }
        internal ToolRun(string tool, string logPath) {
            Tool = tool; LogPath = logPath;
            if (logPath != null) WriteLog(delegate {
                Directory.CreateDirectory(Path.GetDirectoryName(logPath));
                log = new StreamWriter(new FileStream(logPath, FileMode.CreateNew, FileAccess.Write, FileShare.ReadWrite),
                                       new UTF8Encoding(true)) { AutoFlush = true, NewLine = "\n" };
            });
        }
        // Logging is auxiliary: a full disk or a locked file ends the log, never the run.
        internal void WriteLog(Action write) {
            try { write(); } catch (SystemException ex) { // I/O or access rights
                Problem = ex.Message; StreamWriter bad = log; log = null;
                try { if (bad != null) bad.Dispose(); } catch (IOException) { } }
        }
        internal void Feed(string line) {
            lock (sync) {
                if (Ended) return; // a surviving grandchild may still write
                WriteLog(delegate { if (log != null) log.WriteLine(line); }); Stages.Feed(line); LastLine = line; }
        }
        internal void Start(ProcessStartInfo psi, Action<int> ended) {
            process = new Process { StartInfo = psi };
            process.OutputDataReceived += (s, d) => { if (d.Data == null) outEnd.Set(); else Feed(d.Data); };
            process.ErrorDataReceived += (s, d) => { if (d.Data == null) errEnd.Set(); else Feed(d.Data); };
            process.Start();
            OwnedJob job = null;
            try {
                job = new OwnedJob(process); // never a go that would outlive a crashed launcher
                process.BeginOutputReadLine(); process.BeginErrorReadLine();
            } catch {
                try { process.Kill(); } catch (InvalidOperationException) { }
                if (job != null) job.Dispose();
                throw;
            }
            Clock.Start();
            new Thread(delegate() {
                process.WaitForExit(Int32.MaxValue); // the parameterless form also waits for pipes a grandchild may hold
                if (!outEnd.Wait(5000) || !errEnd.Wait(5000))
                    Feed("[launcher] output pipes still held after exit; this log may be incomplete");
                Finish(process.ExitCode, ended);
                job.Dispose(); process.Dispose();
            }) { IsBackground = true }.Start();
        }
        internal void Finish(int code, Action<int> ended) {
            Clock.Stop();
            lock (sync) WriteLog(delegate { if (log != null) { log.WriteLine("[launcher] exit=" + code); log.Dispose(); log = null; } });
            At = DateTime.UtcNow;
            try { ended(code); } finally { exitCode = code; }
        }
        // taskkill also reaches MO2 and the game, which break away from the job.
        internal void Stop() {
            Stopped = true;
            Process running = process;
            if (running == null) return; // still looking for Python; Start then never begins
            ThreadPool.QueueUserWorkItem(delegate {
                try {
                    using (Process killer = Process.Start(new ProcessStartInfo("taskkill", "/PID " + running.Id + " /T /F") {
                            CreateNoWindow = true, UseShellExecute = false })) killer.WaitForExit(25000);
                    if (!running.WaitForExit(25000)) Problem = "the run has not verifiably stopped";
                } catch (InvalidOperationException) { } // already gone
            });
        }
    }

    // One go at a time, asked for by the owner, by a `request` file or by `modops.py due`.
    internal sealed class Runner {
        internal Func<string, string, ProcessStartInfo> Command = (folder, arguments) => PythonRun.Command(folder, arguments, true); // the self-test starts a fake child
        internal Func<bool> GameRunning = delegate { return Process.GetProcessesByName("SkyrimSE").Length > 0; };
        internal Func<double> IdleSeconds = delegate {
            var last = new uint[] { 8, 0 }; return GetLastInputInfo(last) ? unchecked((uint)Environment.TickCount - last[1]) / 1000.0 : 0; };
        [DllImport("user32.dll")] private static extern bool GetLastInputInfo([In, Out] uint[] info);
        internal int DueSeconds = 300, SettleSeconds = 30, TourCooldownSeconds = 600, TourIdleSeconds = 600, LeanHours = 24;
        private readonly string root;
        private readonly Func<string, string, ProcessStartInfo> defaultCommand;
        private readonly object sync = new object();
        private ServiceOptions options = new ServiceOptions(); private LauncherSettings settings = new LauncherSettings();
        private FileStream queueLock;
        private DateTime nextDue = DateTime.MinValue, nextTour = DateTime.MinValue;
        private int busy, runs;
        private bool gameSeen;
        private DateTime nextRenewal = DateTime.MinValue, nextLean = DateTime.MinValue; private volatile bool renewing; // own update and periodic lean, once a day
        internal bool Asked { get { return asked && !paused; } }
        private volatile bool asked, updated; // one check although automatic runs are off; start what an update left to do
        private volatile ToolRun current;
        private volatile bool enabled, paused;
        internal volatile bool WindowsEnding; // a run cut short by Windows stays unrecorded, so the next start repeats it
        internal volatile Report Said = new Report("", "");
        internal volatile bool GameLive; // a game is on screen: the window stands still
        internal Func<bool> Drive, Installed; // before the first installation there is nothing to ask Python
        internal string Notice { get { return Said.Zh; } }
        internal ToolRun Current { get { return current; } set { current = value; } }
        internal bool Running { get { ToolRun run = current; return run != null && !run.Ended; } }
        internal bool Enabled { get { return enabled; } }
        internal bool WantsDownload { get { return Said.Reason == "NEXUS_DOWNLOADS"; } } // `due` waits for a Nexus click
        internal Runner(string repository) {
            root = repository;
            defaultCommand = Command;
            Drive = () => Directory.Exists(Path.GetPathRoot(LauncherSettings.Load(root, LauncherSettings.UserFile).Mo2Root));
            Installed = () => File.Exists(Path.Combine(
                LauncherSettings.Load(root, LauncherSettings.UserFile).Mo2Root, "profiles", options.Profile, "plugins.txt"));
        }
        private Report Own(string reason, string key) { return new Report(reason, L.Get(key, settings.Language)); }
        // Work that waits for time alone: worth keeping the PC awake.
        internal static bool Holds(string reason) { return reason == "DBW_RESUME" || reason == "OWNER_ACTIVE" || reason == "DOWNLOADING" || reason == "HOST_BUSY"; }
        internal bool Awake { get { return enabled && !paused && !Running && !GameLive && Holds(Said.Reason); } }
        // A changed setting: ask `due` now instead of in five minutes.
        internal void Look() { nextDue = DateTime.MinValue; asked = true; }
        // The arguments of a go; without a number the profile or, the first time, the hardware decides.
        internal static string Go(LauncherSettings s) { return "go --profile " + PythonRun.Quote(s.Service.Profile) + (s.Mods > 0 ? " --size " + s.Mods : ""); }
        private string InQueue(string name) { return Path.Combine(options.Queue, name); }
        internal void Configure(LauncherSettings chosen, bool service) {
            bool keepLock = Running && queueLock != null && (service || chosen.ServiceAutostart) && options.Queue == chosen.Service.Queue;
            if (!keepLock) Release();
            settings = chosen; options = settings.Service;
            if (Said.Reason.StartsWith("DBW_", StringComparison.Ordinal)) Said = new Report("", "");
            if (settings.Problem != null) { Said = Own("DBW_SETTINGS", "dbwSettings"); return; }
            Recall();
            if (!service && !settings.ServiceAutostart) return;
            if (keepLock) { enabled = true; return; }
            try {
                Directory.CreateDirectory(options.Queue);
                queueLock = new FileStream(InQueue("service.lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
                Append("[runner] started " + DateTime.Now + (CleanStart.IsElevated() ? ", elevated" : ", standard user") +
                       (CleanStart.JobBlocksMo2() ? ", in a job that blocks MO2 breakaway" : ""));
                if (!Running) Recover();
                enabled = true;
            } catch (Exception ex) {
                Release();
                Console.Error.WriteLine("Automatic runs: " + ex.Message);
                Said = Own("DBW_SERVICE", "dbwService");
            }
        }
        internal void Release() {
            if (queueLock == null) return;
            enabled = false;
            try { Append("[runner] stopped " + DateTime.Now); } catch (Exception) { }
            queueLock.Dispose(); queueLock = null;
        }
        // The last answer, shown at once the next time the window opens.
        internal string Ai { get { return ai; } set { ai = value; Remember(); } }
        private volatile string ai = "";
        private string Memory { get { return InQueue("last.json"); } }
        private string unsaved = "", newest = ""; private List<string> known = new List<string>(); // unsaved: the failed save backup, until one works
        // The sentences after "Ready to play" are warnings: a failed backup stands first, else the one that came last.
        private Report Warn(Report now) {
            var notes = new List<string>(Regex.Split(now.Zh.Trim(), @"(?<=。)(?!存檔裡用到它)|(?<=\.) +(?!Your save uses|Close it|Until then|Translation cont|Please make)(?=[A-Z\d])").Where(n => n.Trim().Length > 0).Skip(1));
            newest = notes.FindLast(n => !known.Contains(n)) ?? (notes.Contains(newest) ? newest : notes.LastOrDefault() ?? "");
            known = notes; now.Note = unsaved.Length > 0 ? unsaved : newest; return now;
        }
        private void Recall() {
            try {
                var data = JsonStore.Read(Memory); object reason, zh, line;
                if (data.TryGetValue("reason", out reason) && data.TryGetValue("zh", out zh) && Said.Reason.Length == 0) Said = new Report((string)reason, (string)zh) { At = File.GetLastWriteTimeUtc(Memory) };
                if (data.TryGetValue("ai", out line)) ai = Convert.ToString(line);
                if (data.TryGetValue("unsaved", out line)) unsaved = Convert.ToString(line);
                if (Said.Reason == "READY") Warn(Said);
            } catch (Exception) { } // only a memory
            asked = Said.Reason.Length == 0;
        }
        private void Remember() {
            Report now = Said; if (now.Reason.StartsWith("DBW_", StringComparison.Ordinal)) return;
            try { JsonStore.Write(Memory, new Dictionary<string, object> { {"reason", now.Reason}, {"zh", now.Zh}, {"ai", ai}, {"unsaved", unsaved} }); } catch (Exception) { }
        }
        private void Append(string line) {
            for (int attempt = 0; ; attempt++) {
                try { File.AppendAllText(InQueue("runner.log"), line + "\n", new UTF8Encoding(true)); return; }
                catch (IOException) { if (attempt == 4) throw; }
                Thread.Sleep(200); // a reader holds the file for a moment
            }
        }
        // Call only while holding service.lock: then a run log without .exit belongs to a run that a
        // reboot or a crash cut short. It is queued again, but not twice in a row.
        private void Recover() {
            string[] logs = Directory.GetFiles(options.Queue, "run-*.log");
            Array.Sort(logs, StringComparer.OrdinalIgnoreCase);
            bool again = false;
            for (int i = 0; i < logs.Length; i++) {
                string exit = Path.ChangeExtension(logs[i], ".exit");
                if (File.Exists(exit)) { again = false; continue; }
                string before = i == 0 ? "" : Path.ChangeExtension(logs[i - 1], ".exit");
                again = i == 0 || File.ReadAllText(before).Trim() != "-1";
                Append("[runner] INTERRUPTED " + Path.GetFileNameWithoutExtension(logs[i]) + " exit -1");
                File.WriteAllText(exit, "-1\n", Encoding.ASCII);
            }
            if (again && !File.Exists(InQueue("request"))) File.WriteAllText(InQueue("request"), "INTERRUPTED\n", Encoding.ASCII);
        }
        // Ticks come from the window thread; the work never runs there.
        internal void Tick() {
            if (Interlocked.CompareExchange(ref busy, 1, 0) != 0) return;
            ThreadPool.QueueUserWorkItem(delegate {
                try { Poll(); }
                catch (Exception ex) { Console.Error.WriteLine("Automatic check: " + ex.Message); Said = Own("DBW_CHECK", "dbwCheck"); }
                finally { busy = 0; }
            });
        }
        internal void Poll() {
            GameLive = GameRunning();
            if (Running || !enabled && !asked) return;
            if (GameLive) {
                if (!gameSeen) { gameSeen = true; Background("tools/modops_hostlock.py play", null); }
                return; // no check and no notice while the owner plays
            }
            if (gameSeen) { // the owner stopped playing: back up the saves and read the crash log
                gameSeen = false; Report played = Ask("after-play"); if (played != null) { unsaved = played.Reason == "BACKUP_FAILED" ? played.Zh : ""; Remember(); }
                if (played != null && played.Zh.Length > 0) { Said = played; nextDue = DateTime.UtcNow.AddSeconds(60); return; } }
            if (enabled && File.Exists(InQueue("stop"))) { Release(); return; }
            if (renewing) return; // no run begins on files that are being replaced
            string request = InQueue("request");
            // A run that a restart cut short waits for `due` like every other: nobody wants a test seconds after sign-in.
            bool resume = enabled && File.Exists(request) && File.ReadAllText(request).Trim() == "INTERRUPTED";
            if (enabled && !resume && File.Exists(request)) {
                File.Delete(request);
                Start(null, "tools/modops_bootstrap.py " + Go(settings) + " --wait-seconds " + options.WaitSeconds.ToString(CultureInfo.InvariantCulture), false);
                return;
            }
            if (paused || DateTime.UtcNow < nextDue) return;
            nextDue = DateTime.UtcNow.AddSeconds(DueSeconds); bool owner = updated; asked = updated = false;
            if (!Installed()) { // `due` has no answer yet: a first installation goes on when the PC is idle
                if (!Drive()) { Said = Own("DBW_DRIVE", "dbwDrive"); nextDue = DateTime.UtcNow.AddSeconds(30); return; } // unplugged or locked is not "not installed"
                ToolRun last = current; bool lost = last != null && last.Tool == null && !last.Succeeded && !last.Stopped;
                if (!resume && lost && Said.Reason != "FIRST_FAILED") { // the reason stays, also after a restart, until the next start
                    string why = last.Stages.Reason(settings.Language); Said = new Report("FIRST_FAILED", why.Length > 0 ? why : L.Get("noReason", settings.Language)) { At = last.At }; Remember(); }
                if (!resume) { if (Said.Reason != "FIRST_FAILED") Said = new Report("NOT_INSTALLED", ""); return; }
                if (IdleSeconds() >= 600) File.WriteAllText(request, "NOT_INSTALLED\n", Encoding.ASCII); else { Said = Own("DBW_RESUME", "dbwResume"); nextDue = DateTime.UtcNow.AddSeconds(30); }
                return; }
            Report answer = Ask("due");
            if (answer == null) { Said = Own("DBW_CHECK", "dbwCheck"); return; }
            Said = answer.Reason == "READY" ? Warn(answer) : answer; Remember();
            if (resume && answer.Reason == "READY") File.Delete(request);
            if (answer.Reason == "TOUR" && enabled && !paused) {
                if (DateTime.UtcNow >= nextTour && IdleSeconds() >= TourIdleSeconds)
                    Start("tour", "tools/modops.py tour --profile " + PythonRun.Quote(options.Profile), false);
                return;
            }
            if (!answer.Run && enabled && !resume && DateTime.UtcNow >= nextRenewal && IdleSeconds() >= 600) {
                nextRenewal = DateTime.UtcNow.AddHours(24); renewing = true; Background("tools/modops_selfupdate.py", delegate { renewing = false; }); } // TrayApp.NewBuild restarts
            if (!answer.Run && enabled && !resume && DateTime.UtcNow >= nextLean && IdleSeconds() >= 600) RunLean();
            if (!answer.Run || Running || paused) return;
            if (owner) Start(null, "tools/modops_bootstrap.py " + Go(settings), true);
            else if (enabled) File.WriteAllText(request, answer.Reason + "\n", Encoding.ASCII);
        }
        private Report Ask(string question) {
            int code; string error;
            var psi = Command(options.Worktree, "tools/modops.py " + question + " --profile " + PythonRun.Quote(options.Profile) + (question == "due" && settings.Mods > 0 ? " --size " + settings.Mods : ""));
            psi.EnvironmentVariables["MODOPS_LANG"] = settings.Language;
            var answer = Answer(PythonRun.Capture(psi, 120000, out code, out error));
            if (answer != null && Convert.ToString(answer["reason"]) == "CHECK_ERROR") return Own("CHECK_ERROR", "dbwCheck"); // the settings may be what it could not read
            return answer == null ? null : new Report(Convert.ToString(answer["reason"]), Convert.ToString(answer["zh"])) { Run = Convert.ToString(answer["action"]) == "RUN" };
        }
        // The last JSON line of `due`: action RUN, WAIT or READY, a reason id and one sentence for the owner.
        internal static Dictionary<string, object> Answer(string output) {
            string[] lines = output.Trim().Split('\n');
            try {
                var data = new JavaScriptSerializer().DeserializeObject(lines[lines.Length - 1]) as Dictionary<string, object>;
                return data != null && data.ContainsKey("action") && data.ContainsKey("reason") && data.ContainsKey("zh") ? data : null;
            } catch (ArgumentException) { return null; } catch (InvalidOperationException) { return null; }
        }
        private void RunLean() {
            nextLean = DateTime.UtcNow.AddHours(LeanHours);
            Background("tools/modops.py lean --profile " + PythonRun.Quote(options.Profile), null);
        }
        // While the owner plays from MO2, `play` frees the GPU as QA does before a launch. No time limit and no job: an update outlives this program.
        private void Background(string script, Action done) {
            var psi = Command(script.Contains("modops_selfupdate.py") ? root : options.Worktree, script);
            new Thread(delegate() {
                int code; string error;
                try { PythonRun.Capture(psi, Int32.MaxValue, out code, out error); } catch (Exception) { }
                if (done != null) done();
            }) { IsBackground = true }.Start();
        }
        internal bool Start(string tool, string arguments, bool manual) {
            ToolRun run; string exit = null;
            lock (sync) {
                if (Running) return false;
                string stamp = DateTime.Now.ToString("yyyyMMdd-HHmmss-fff"), log = tool == null ?
                    InQueue("run-" + stamp + ".log") : Path.Combine(root, "logs", tool + "-" + stamp + ".log");
                current = run = new ToolRun(tool, log);
                if (tool == null) { exit = Path.ChangeExtension(log, ".exit"); runs++; }
            }
            if (manual) paused = tool == "restore";
            if (tool == null && Said.Reason == "FIRST_FAILED") { Said = new Report("NOT_INSTALLED", ""); Remember(); }
            Action<int> ended = delegate(int code) {
                if (tool == "restore" && code != 0) paused = false;
                if (tool == null && !run.Stopped) nextTour = DateTime.UtcNow.AddSeconds(TourCooldownSeconds);
                if (tool == null && code == 0 && !run.Stopped) RunLean();
                nextDue = DateTime.UtcNow.AddSeconds(SettleSeconds); asked = true; updated = tool == "update" && code == 0 && !run.Stopped;
                if (exit == null || WindowsEnding) return;
                try {
                    File.WriteAllText(exit, code.ToString(CultureInfo.InvariantCulture) + "\n", Encoding.ASCII);
                    Append("[runner] run " + runs + " exit " + code + (run.Stopped ? " stopped by owner" : ""));
                } catch (IOException ex) { run.Problem = ex.Message; }
            };
            ThreadPool.QueueUserWorkItem(delegate {
                try {
                    if (exit != null) Append("[runner] run " + runs + " -> " + run.LogPath);
                    if (manual || Command == defaultCommand)
                        PythonBootstrap.Ensure(root, line => {
                            if (run.Stopped) throw new OperationCanceledException("已停止 / stopped");
                            run.Feed(line);
                        }); // may download the pinned Python
                    ProcessStartInfo psi = Command(options.Worktree, "-u " + arguments);
                    psi.EnvironmentVariables["MODOPS_LANG"] = settings.Language;
                    if (manual) psi.EnvironmentVariables["DBW_OWNER_CLICK"] = "1"; // someone is here to answer UAC
                    if (run.Stopped) throw new OperationCanceledException("已停止 / stopped");
                    run.Start(psi, ended);
                } catch (Exception ex) { run.Feed("ERROR: " + ex.Message); run.Finish(-1, ended); }
            });
            return true;
        }
        internal void Update(LauncherSettings s) { Start("update", "tools/modops.py update --profile " + PythonRun.Quote(s.Service.Profile) + " --mo2 " + PythonRun.Quote(s.Mo2Root) + (s.Mods > 0 ? " --size " + s.Mods : "") + " --apply --include-tools --renew", true); }
        // The owner's stop also holds the automatic runs until the next manual start or launcher start.
        internal void Stop() { paused = true; ToolRun run = current; if (run != null && !run.Ended) run.Stop(); }
    }

    // The tray icon and message pump; the window is created when opened and dropped when closed.
    internal sealed class TrayApp : ApplicationContext {
        private readonly string root;
        private readonly bool service;
        private readonly Runner runner;
        private readonly NotifyIcon tray;
        private readonly System.Windows.Forms.Timer timer = new System.Windows.Forms.Timer { Interval = 2000 };
        private readonly Receiver receiver;
        private readonly DateTime build = File.GetLastWriteTimeUtc(Application.ExecutablePath);
        private LauncherForm window;
        private string waiting = ""; private DateTime since; private bool linked;
        private string told, toldReason = "", toldLang = "zh"; private DateTime spoke; private readonly DateTime started = DateTime.UtcNow; // the last message must stay readable
        private bool leaving;
        internal string Next; // arguments that start a newer build, or null
        internal TrayApp(string repo, bool asService, bool open) {
            root = repo; service = asService; runner = new Runner(root);
            var settings = LauncherSettings.Load(root, LauncherSettings.UserFile); toldLang = settings.Language;
            var menu = new ContextMenuStrip { ShowImageMargin = false };
            menu.Items.Add(L.Get("open", toldLang), null, (s, e) => OpenWindow()); menu.Items.Add(L.Get("exit", toldLang), null, (s, e) => RequestExit());
            menu.Opening += (s, e) => { string lang = Language; menu.Items[0].Text = L.Get("open", lang); menu.Items[1].Text = L.Get("exit", lang); };
            tray = new NotifyIcon { Icon = Scene.Icon(SystemInformation.SmallIconSize.Width), Text = L.Get("name", toldLang), Visible = true, ContextMenuStrip = menu };
            tray.MouseClick += (s, e) => { if (e.Button == MouseButtons.Left) OpenWindow(); };
            tray.BalloonTipClicked += (s, e) => { if (!(runner.Running ? runner.Current.Stages.Missing > 0 : runner.WantsDownload) || !DownloadPage.Open(root, null)) OpenWindow(); };
            receiver = new Receiver(this); ThreadPool.QueueUserWorkItem(delegate { Print.Warm(); });
            runner.Configure(settings, service);
            try { if (settings.Problem == null && !settings.Chosen) settings.Save(root, LauncherSettings.UserFile); } catch (Exception) { } // Python reads the same switch
            try { if (settings.Problem == null && settings.ServiceAutostart) Autostart.Set(true, Autostart.Link); } // repairs a moved exe
            catch (Exception ex) { Console.Error.WriteLine("Startup shortcut: " + ex.Message); }
            RegisterApplicationRestart("--service", 12); // after a crash or hang Windows starts the service again; after a reboot the shortcut does
            timer.Tick += (s, e) => Tick();
            timer.Start();
            if (open) OpenWindow();
        }
        private string Language { get { return window != null && !window.IsDisposed ? window.Settings.Language : LauncherSettings.Load(root, LauncherSettings.UserFile).Language; } }
        [DllImport("kernel32.dll")] private static extern uint SetThreadExecutionState(uint flags);
        private uint awake;
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode)] private static extern int RegisterApplicationRestart(string arguments, int flags);
        // On mains power the PC and its screen stay awake while work waits for the owner to leave; on battery never.
        private void StayAwake() {
            uint want = !runner.Awake || Ring.OnBattery() ? 0x80000000 : runner.Said.Reason != "DOWNLOADING" && runner.Said.Reason != "HOST_BUSY" ? 0x80000003 : 0x80000001;
            if (want != awake) SetThreadExecutionState(awake = want);
        }
        private void Tick() {
            // Asked to exit, or nothing left to do or say (window closed and opted out, or a `stop` file).
            if (!runner.Running && (leaving || window == null && !runner.Enabled && !runner.Asked && DateTime.UtcNow - spoke > TimeSpan.FromSeconds(60))) { Leave(); return; }
            if (!runner.Running && NewBuild()) {
                Next = (service || window == null ? "--service " : "") + (window == null ? "" : "--open");
                Leave(); return;
            }
            if (leaving) { if (!runner.Current.Stopped) runner.Stop(); return; }
            runner.Tick(); StayAwake();
            if (window != null) window.Sync(false);
            string lang = Language; string tip = RefreshTray(lang);
            Report said = runner.Said; ToolRun run = runner.Current;
            if (runner.Running) { // every finished run is news again; a run that needs the owner says so once
                string wait = !run.Stages.Asks ? "" : run.Stages.Missing > 0 ? "clicks" : run.Stages.Told(lang); told = toldReason = ""; toldLang = lang;
                if (wait != waiting) { waiting = wait; since = DateTime.UtcNow; }
                else if (wait.Length > 0 && since != DateTime.MaxValue && DateTime.UtcNow - since > TimeSpan.FromSeconds(20)) { since = DateTime.MaxValue; if (window == null || !window.ContainsFocus) tray.ShowBalloonTip(10000, L.Get("name", lang), tip, ToolTipIcon.Info); }
                return; }
            if (run != null && run.At > said.At) return; // not asked again yet
            if (said.Reason == "READY" && !linked) { linked = true; try { Mo2Link.Put(LauncherSettings.Load(root, LauncherSettings.UserFile).Mo2Root, Mo2Link.Link, LauncherSettings.UserFile); } catch (Exception ex) { Console.Error.WriteLine("Desktop shortcut: " + ex.Message); } }
            if (said.Zh == told) return;
            bool first = told == null, translated = !first && lang != toldLang && said.Reason == toldReason;
            told = said.Zh; toldReason = said.Reason; toldLang = lang; // what the last session or a language switch already said is not news
            if (!translated && told.Length > 0 && !(first && said.At < started) && !said.Run && said.Reason != "TOUR") { spoke = DateTime.UtcNow; tray.ShowBalloonTip(10000, L.Get("name", lang), told, said.Reason == "BACKUP_FAILED" || said.Reason == "FIRST_FAILED" ? ToolTipIcon.Warning : ToolTipIcon.Info); }
        }
        // build.ps1 renames a running exe and writes the new one beside it.
        private bool NewBuild() {
            DateTime now = File.GetLastWriteTimeUtc(Application.ExecutablePath);
            return File.Exists(Application.ExecutablePath) && now != build && DateTime.UtcNow - now > TimeSpan.FromSeconds(10);
        }
        private string RefreshTray(string lang) {
            string text = Ring.Of(runner.Current, runner.Said, window != null && !window.IsDisposed ? window.Facts : new Facts { Installed = true }, lang).Sentence;
            tray.Text = text.Length > 63 ? text.Substring(0, 62) + "…" : text; // NotifyIcon's limit
            tray.ContextMenuStrip.Items[0].Text = L.Get("open", lang); tray.ContextMenuStrip.Items[1].Text = L.Get("exit", lang);
            return text;
        }
        private void OpenWindow() {
            if (window == null) {
                window = new LauncherForm(root, runner, service, null) { Changed = () => RefreshTray(Language) };
                window.FormClosed += (s, e) => { window = null; };
            }
            window.Show();
            if (window.WindowState == FormWindowState.Minimized) window.WindowState = FormWindowState.Normal;
            window.Activate();
        }
        // No question: a run that is cut short here stays unrecorded, so the next start repeats it.
        private void RequestExit() {
            runner.WindowsEnding = true;
            leaving = true; runner.Stop(); runner.Release();
            if (window != null) window.Close(); // the timer leaves once the run has ended
        }
        private void Leave() {
            timer.Dispose(); runner.Release(); tray.Visible = false; tray.Dispose();
            if (window != null) window.Dispose();
            receiver.DestroyHandle(); ExitThread();
        }
        private sealed class Receiver : NativeWindow {
            private readonly TrayApp owner;
            internal Receiver(TrayApp app) { owner = app; CreateHandle(new CreateParams { Caption = "DragonBreakActivation" }); }
            protected override void WndProc(ref Message message) {
                if (message.Msg == Program.ActivateMessage) { owner.OpenWindow(); return; }
                // WM_QUERYENDSESSION, then WM_ENDSESSION with FALSE when another program refused.
                if (message.Msg == 0x0011) owner.runner.WindowsEnding = true;
                if (message.Msg == 0x0016) owner.runner.WindowsEnding = message.WParam != IntPtr.Zero;
                base.WndProc(ref message);
            }
        }
    }

    // Works only in TEMP with a fake child of this executable: no Python, MO2, game, Startup folder or Explorer.
    internal static class ServiceSelfTest {
        private static void Check(bool condition, string label) { if (!condition) throw new InvalidOperationException(label); }
        private static void Until(Func<bool> ready, string label) {
            for (int i = 0; i < 1200; i++) { if (ready()) return; Thread.Sleep(50); } // a busy PC needs half a minute to end a process
            throw new TimeoutException(label);
        }
        // Acts as `due` (prints due.json), as the play guard, or as a go that ends with 7.
        internal static int FakeChild(string[] args) {
            Console.SetOut(new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)) { AutoFlush = true });
            string line = String.Join(" ", args);
            if (line.Contains(" due ")) { Console.WriteLine("noise\n" + File.ReadAllText("due.json")); return 0; }
            if (line.Contains(" after-play ")) { Console.WriteLine("{\"action\":\"WAIT\",\"reason\":\"PLAYED\",\"zh\":\"\u5df2\u5099\u4efd\"}"); return 0; }
            if (line.Contains("modops_selfupdate.py")) { File.AppendAllText("renew.txt", "x"); return 0; }
            if (line.Contains(" lean ")) { File.AppendAllText("lean.txt", "x"); return 0; }
            if (line.Contains("modops_hostlock.py play")) { File.AppendAllText("play.txt", "x"); return 0; }
            Console.WriteLine("[fake-go] " + line); Console.Error.WriteLine("ERROR: MO2_ALREADY_RUNNING");
            Thread.Sleep(line.Contains("Slow") ? 20000 : 300);
            Console.WriteLine("[fake-go] finished");
            return 7;
        }
        private static string Text(string file) {
            using (var reader = new StreamReader(new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))) return reader.ReadToEnd();
        }
        internal static int Run() {
            string temp = Path.Combine(Path.GetTempPath(), "DragonBreak-service-" + Guid.NewGuid().ToString("N"));
            try {
                Directory.CreateDirectory(temp);
                TestSettings(temp); TestAutostart(temp); TestHome(temp); TestRunner(temp);
                Console.WriteLine("SERVICE-SELF-TEST PASS: settings, autostart, fixed folder, own update, due checks, queue, interrupted runs, stop, play guard");
                return 0;
            }
            catch (Exception ex) { Console.Error.WriteLine("SERVICE-SELF-TEST FAIL: " + ex); return 1; }
            finally { try { Directory.Delete(temp, true); } catch (IOException) { } }
        }
        private static void TestSettings(string temp) {
            var defaults = ServiceOptions.Read(new Dictionary<string, object>());
            Check(defaults.Queue == ServiceOptions.DefaultQueue && defaults.Worktree == ServiceOptions.AppRoot &&
                  defaults.Profile == "ModOps-Main" && defaults.WaitSeconds == 900, "service default settings");
            foreach (var bad in new[] { new KeyValuePair<string, object>("wait_seconds", -3), new KeyValuePair<string, object>("wait_seconds", null),
                    new KeyValuePair<string, object>("profile", @"a\b"), new KeyValuePair<string, object>("profile", ".."),
                    new KeyValuePair<string, object>("queue", "relative") }) {
                bool refused = false;
                try { ServiceOptions.Read(new Dictionary<string, object> { {"service", new Dictionary<string, object> { {bad.Key, bad.Value} }} }); }
                catch (InvalidDataException) { refused = true; }
                Check(refused, "invalid service setting " + bad.Key + "=" + bad.Value);
            }
            string ui = Path.Combine(temp, "launcher.json");
            foreach (bool on in new[] { false, true }) {
                new LauncherSettings { ServiceAutostart = on }.Save(temp, ui);
                Check(LauncherSettings.Load(temp, ui).ServiceAutostart == on, "autostart choice persists");
            }
            foreach (string good in new[] { "{\"action\":\"WAIT\",\"reason\":\"a\",\"zh\":\"b\"}", "x\r\n{\"action\":\"RUN\",\"reason\":\"a\",\"zh\":\"b\"}\r\n" })
                Check(Runner.Answer(good) != null, "due answer");
            foreach (string bad in new[] { "", "no json", "[1]", "{\"action\":\"RUN\"}", "{\"action\":" }) Check(Runner.Answer(bad) == null, "not a due answer: " + bad);
        }
        private static void TestAutostart(string temp) {
            Check(!CleanStart.Needed(false, false, false) && CleanStart.Needed(true, false, false) && CleanStart.Needed(false, true, false) &&
                  !CleanStart.Needed(true, true, true), "a foreign job or an elevated shell is left exactly once");
            string link = Path.Combine(temp, "Startup", "x.lnk"), config = Path.Combine(temp, "config", "local-settings.json");
            var started = new List<string>(); bool up = false;
            Func<string, bool> start = delegate(string a) { started.Add(a); up = true; return true; };
            JsonStore.Write(config, new Dictionary<string, object> { {"service_autostart", true} });
            Check(Autostart.Install(temp, link, start, () => up) == 0 && File.Exists(link) && String.Join("|", started) == "--service", "install writes the shortcut and starts the service");
            Check(Autostart.Install(temp, link, start, () => up) == 0 && started.Count == 1, "a running service is not started twice");
            Check(Autostart.Install(temp, link, a => false, () => false) == 1, "a service that did not start is a problem");
            JsonStore.Write(config, new Dictionary<string, object> { {"service_autostart", false} });
            Check(Autostart.Install(temp, link, start, () => true) == 1 && !File.Exists(link) && started.Count == 1, "opted out: nothing installed, and it says so");
            string mo2 = Path.Combine(temp, "Mo2"), desk = Path.Combine(temp, "Desk", "m.lnk"), ui = Path.Combine(temp, "desk.json"); Mo2Link.Put(mo2, desk, ui); Check(!File.Exists(ui), "no shortcut to nothing");
            Directory.CreateDirectory(mo2); File.WriteAllText(Path.Combine(mo2, "ModOrganizer.exe"), ""); Mo2Link.Put(mo2, desk, ui); Check(File.Exists(desk), "a desktop shortcut to Mod Organizer 2"); File.Delete(desk); Mo2Link.Put(mo2, desk, ui); Check(!File.Exists(desk), "never again once it was deleted");
        }
        private static void TestHome(string temp) {
            string home = Path.Combine(temp, "home"), there = Path.Combine(home, "DragonBreak.exe"), open = Path.Combine(temp, "open"), preview = Path.Combine(temp, "preview"), loads = Path.Combine(temp, "loads"), from = null;
            foreach (string folder in new[] { preview, loads, Path.Combine(open, "tools") }) Directory.CreateDirectory(folder);
            foreach (string file in new[] { Path.Combine(preview, "DragonBreak.exe"), Path.Combine(open, "DragonBreak.exe"), Path.Combine(open, "tools", "setup.ps1"), Path.Combine(loads, "Dragon-half.zip") }) File.WriteAllText(file, "mine");
            Func<string, bool> install = f => { from = f; Check(File.Exists(Path.Combine(f, "tools", "setup.ps1")), "a whole program"); foreach (string part in new[] { @"tools\modops.py", @"config\modlist-catalog.json", "DragonBreak.exe" }) { Directory.CreateDirectory(Path.GetDirectoryName(Path.Combine(home, part))); File.WriteAllText(Path.Combine(home, part), "mine"); } return true; };
            Func<string, string> move = root => Home.Move(root, Path.Combine(root, "DragonBreak.exe"), home, new[] { Path.Combine(temp, "none"), loads }, install);
            Check(move(home) == null && move(open) == there && from == open, "Downloads: moves once"); from = null; Check(move(open) == there && from == null, "then the installed one opens");
            Directory.Delete(Path.Combine(home, "tools"), true); Check(move(open) == there && from == open && File.Exists(Path.Combine(home, "tools", "modops.py")), "an exe without its tools is not a program");
            string[] parts = { "go.cmd", "tools", "config", "DragonBreak.exe" }; for (int cut = 0; cut <= 2 * parts.Length; cut++) { // the power fails after each rename
                string cold = Path.Combine(temp, "cut" + cut), work = Path.Combine(cold, ".update"); Directory.CreateDirectory(Path.Combine(work, "old")); Directory.CreateDirectory(Path.Combine(work, "new")); File.WriteAllText(Path.Combine(work, "swapping"), "");
                foreach (string part in parts) foreach (string side in new[] { cold, Path.Combine(work, "new") }) { string at = Path.Combine(side, part); if (part.Contains(".")) File.WriteAllText(at, side == cold ? "old" : "new"); else { Directory.CreateDirectory(at); File.WriteAllText(Path.Combine(at, "x"), side == cold ? "old" : "new"); } }
                for (int i = 0; i < cut; i++) Directory.Move(Path.Combine(i % 2 == 0 ? cold : Path.Combine(work, "new"), parts[i / 2]), Path.Combine(i % 2 == 0 ? Path.Combine(work, "old") : cold, parts[i / 2]));
                Home.Repair(cold); Check(parts.All(part => File.ReadAllText(Path.Combine(cold, part.Contains(".") ? part : part + "\\x")) == (cut < 2 * parts.Length ? "old" : "new")) && !File.Exists(Path.Combine(work, "swapping")), "whole again after a power cut at rename " + cut); }
            Directory.Delete(home, true); Check(move(preview) == null && !Directory.Exists(home), "a zip that cannot be found changes nothing"); ZipFile.CreateFromDirectory(open, Path.Combine(loads, "DragonBreak-Workshop-v2.0.0.zip"));
            Check(move(preview) == there && !Directory.Exists(from), "zip preview: the whole zip moves and leaves no copy behind"); Directory.Delete(home, true); File.WriteAllText(Path.Combine(open, ".git"), "");
            Check(move(open) == null && Home.Move(preview, Path.Combine(preview, "DragonBreak.exe"), home, new[] { loads }, f => false) == null, "a development tree stays; so does a copy whose setup failed"); }
        private static void TestRunner(string temp) {
            var settings = new LauncherSettings { Service = new ServiceOptions { Queue = Path.Combine(temp, "queue"), Worktree = temp } };
            string queue = settings.Service.Queue, request = Path.Combine(queue, "request"), ledger = Path.Combine(queue, "runner.log"),
                   due = Path.Combine(temp, "due.json");
            Func<int> logs = () => Directory.GetFiles(queue, "run-*.log").Length;
            bool playing = false; double away = 0; string renewed = Path.Combine(temp, "renew.txt"), leaned = Path.Combine(temp, "lean.txt");
            Func<Runner> create = () => new Runner(temp) { SettleSeconds = 0, GameRunning = () => playing, IdleSeconds = () => away,
                Installed = () => true, Command = (folder, arguments) => PythonRun.Prepare(new ProcessStartInfo(Application.ExecutablePath, "--service-fake-child " + arguments) { WorkingDirectory = folder }) };
            Runner first = create(); settings.ServiceAutostart = false; first.Configure(settings, false);
            Check(!first.Enabled, "opted out: the window alone starts nothing by itself");
            first.Configure(settings, true);
            Runner rival = create(); rival.Configure(settings, true);
            Check(first.Enabled && !rival.Enabled && rival.Notice.Length > 0, "one queue owner");
            File.WriteAllText(due, "{\"action\":\"WAIT\",\"reason\":\"NEXUS_DOWNLOADS\",\"zh\":\"\\u9084\\u5dee 1\"}");
            first.Poll();
            Check(first.Notice == "還差 1" && !File.Exists(request) && first.WantsDownload, "WAIT only tells the owner");
            File.WriteAllText(due, "{\"action\":\"RUN\",\"reason\":\"CATALOGUE_CHANGED\",\"zh\":\"x\"}");
            first.Poll();
            Check(!File.Exists(request), "no second check before its time");
            first.DueSeconds = 0; first.Configure(settings, true); // a saved setting keeps the runner alive
            System.Reflection.FieldInfo next = typeof(Runner).GetField("nextDue", System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance);
            next.SetValue(first, DateTime.MinValue); first.Poll();
            Check(File.ReadAllText(request) == "CATALOGUE_CHANGED\n" && !first.WantsDownload && logs() == 0, "RUN queues one go");
            first.Poll();
            Check(first.Running && !File.Exists(request) && !first.Start("update", "x", true), "the request is used once; one run at a time");
            Until(() => !first.Running, "go ends");
            ToolRun run = first.Current;
            string exit = Path.ChangeExtension(run.LogPath, ".exit");
            Check(!run.Succeeded && File.ReadAllText(exit) == "7\n" && Text(run.LogPath).Contains("go --profile ModOps-Main --wait-seconds 900") &&
                  Text(run.LogPath).Contains("[fake-go] finished") && run.Stages.Reason("zh").Contains("Mod Organizer 2"), "log, exit code and a reason in Chinese");
            Check(Text(ledger).Contains("[runner] run 1 -> " + run.LogPath) && Text(ledger).Contains("[runner] run 1 exit 7"), "controller log format");
            var flags = System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance;
            System.Reflection.FieldInfo tourAt = typeof(Runner).GetField("nextTour", flags);
            File.WriteAllText(due, "{\"action\":\"TOUR\",\"reason\":\"TOUR\",\"zh\":\"x\"}"); next.SetValue(first, DateTime.MinValue); first.Poll();
            Check(!first.Running && first.Current.Tool != "tour", "TOUR waits through post-go cooldown");
            tourAt.SetValue(first, DateTime.MinValue); next.SetValue(first, DateTime.MinValue); first.Poll();
            Check(!first.Running && first.Current.Tool != "tour", "TOUR waits until owner is idle");
            away = 900; next.SetValue(first, DateTime.MinValue); first.Poll(); Until(() => !first.Running, "tour ends"); away = 0;
            Check(first.Current.Tool == "tour" && Text(first.Current.LogPath).Contains("tour --profile ModOps-Main") && !File.Exists(request) && logs() == 1, "TOUR starts the world tour, not a go");
            playing = true; first.Poll(); first.Poll();
            Until(() => { try { return File.ReadAllText(Path.Combine(temp, "play.txt")) == "x"; } catch (IOException) { return false; } }, "play guard"); // the child may still be writing it
            Check(!File.Exists(request) && !first.Running, "a game outside go frees the GPU once and starts nothing");
            playing = false; first.Poll(); Check(first.Said.Reason == "PLAYED" && first.Notice == "已備份" && !first.Running, "after playing: saves are backed up and it is said");
            File.WriteAllText(due, "{\"action\":\"READY\",\"reason\":\"READY\",\"zh\":\"x\"}"); next.SetValue(first, DateTime.MinValue); first.Poll(); Check(!File.Exists(renewed) && !File.Exists(leaned), "no own update or lean while someone uses the PC");
            away = 900; next.SetValue(first, DateTime.MinValue); first.Poll(); Until(() => File.Exists(renewed) && File.Exists(leaned), "own update and periodic lean"); for (int i = 0; i < 3; i++) { Thread.Sleep(300); next.SetValue(first, DateTime.MinValue); first.Poll(); }
            Check(File.ReadAllText(renewed) == "x" && File.ReadAllText(leaned) == "x" && first.Said.Reason == "READY" && !first.Running, "the program renews and leans itself once a day"); away = 0;
            Action<string> say = zh => { File.WriteAllText(due, "{\"action\":\"READY\",\"reason\":\"READY\",\"zh\":\"" + zh + "\"}"); next.SetValue(first, DateTime.MinValue); first.Poll(); };
            say("可以玩。磁碟快滿。"); Check(first.Said.Note == "磁碟快滿。", "a warning stays with READY"); say("可以玩。請開新遊戲。磁碟快滿。"); Check(first.Said.Note == "請開新遊戲。", "the newest one shows"); say("Ready. Drive C: is full. Please make room."); Check(first.Said.Note == "Drive C: is full. Please make room.", "in English too");
            typeof(Runner).GetField("unsaved", System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance).SetValue(first, "備份失敗。"); say("可以玩。磁碟快滿。"); Check(first.Said.Note == "備份失敗。", "a failed backup stands before all"); say("可以玩。");
            first.Installed = () => false; File.WriteAllText(request, "x"); first.Poll(); Until(() => !first.Running, "a first installation fails"); for (int i = 0; i < 3; i++) { next.SetValue(first, DateTime.MinValue); first.Poll(); }
            Check(first.Said.Reason == "FIRST_FAILED" && first.Notice.Contains("Mod Organizer 2") && Ring.Of(first.Current, first.Said, new Facts(), "zh").Action == "retry", "its reason stays"); File.WriteAllText(request, "x"); first.Poll(); Check(first.Said.Reason == "NOT_INSTALLED", "until the next start"); Until(() => !first.Running, "second try"); first.Installed = () => true;
            Check(Runner.Holds("OWNER_ACTIVE") && !Runner.Holds("GPU_BUSY") && !Runner.Holds("READY"), "awake only for work that time alone releases");
            settings.Service.Profile = "Slow"; File.WriteAllText(request, "x"); first.Poll(); // a broken log never ends the run
            Until(() => first.Current.LastLine.Length > 0, "slow go starts");
            first.Current.WriteLog(delegate { throw new IOException("synthetic disk full"); });
            Check(first.Running && first.Current.Problem.Contains("synthetic disk full"), "a log failure is shown and the run goes on");
            first.Stop(); Until(() => !first.Running, "stop");
            Check(!first.Current.Succeeded && Text(ledger).Contains("stopped by owner"), "the owner's stop is recorded");
            next.SetValue(first, DateTime.MinValue); first.Poll();
            Check(!File.Exists(request), "stopped means stopped until the owner starts again");
            File.WriteAllText(request, "x"); first.Poll(); first.WindowsEnding = true; first.Current.Stop();
            Until(() => !first.Running, "Windows ends the run"); first.Release();
            settings.Service.Profile = "ModOps-Main";
            Runner second = create(); second.Configure(settings, true);
            Check(File.ReadAllText(request) == "INTERRUPTED\n" && Text(ledger).Contains("[runner] INTERRUPTED run-"), "an interrupted run is queued again");
            next.SetValue(second, DateTime.MinValue); File.WriteAllText(due, "{\"action\":\"WAIT\",\"reason\":\"OWNER_ACTIVE\",\"zh\":\"x\"}"); second.Poll();
            Check(!second.Running && File.Exists(request) && second.Awake, "but not while the owner uses the PC");
            second.Installed = () => false; double idle = 5; second.IdleSeconds = () => idle; second.Drive = () => false; next.SetValue(second, DateTime.MinValue); second.Poll(); Check(second.Said.Reason == "DBW_DRIVE", "a missing drive is not a missing installation"); second.Drive = () => true; next.SetValue(second, DateTime.MinValue); second.Poll(); second.Poll();
            Check(!second.Running && second.Said.Reason == "DBW_RESUME", "nor a first installation"); idle = 900; next.SetValue(second, DateTime.MinValue); second.Poll();
            Check(File.ReadAllText(request) == "NOT_INSTALLED\n", "which goes on when the PC is idle"); File.WriteAllText(request, "INTERRUPTED\n"); second.Installed = () => true;
            File.WriteAllText(due, "{\"action\":\"RUN\",\"reason\":\"DONE_ROWS\",\"zh\":\"x\"}"); next.SetValue(second, DateTime.MinValue); second.Poll(); Check(!second.Running && File.ReadAllText(request) == "DONE_ROWS\n", "`due` lets it go on");
            second.Poll(); Check(second.Running, "resumed"); second.WindowsEnding = true; second.Current.Stop(); Until(() => !second.Running, "cut short again"); second.Release();
            Runner third = create(); third.Configure(settings, true);
            Check(!File.Exists(request) && third.Enabled, "but not twice in a row");
            File.WriteAllText(Path.Combine(queue, "stop"), "x"); File.WriteAllText(request, "x"); third.Poll();
            Check(!third.Enabled && File.Exists(request) && File.Exists(Path.Combine(queue, "stop")), "a stop file ends the service and stays");
        }
    }
}
