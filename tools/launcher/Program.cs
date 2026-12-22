using System; using System.Collections.Generic; using System.Collections; using System.Diagnostics;
using System.Drawing; using System.Drawing.Imaging; using System.IO; using System.Runtime.InteropServices;
using System.Text; using System.Text.RegularExpressions; using System.Web.Script.Serialization;
using System.Windows.Forms;
[assembly: System.Reflection.AssemblyTitle("Dragon Break Workshop")]
[assembly: System.Reflection.AssemblyProduct("Dragon Break Workshop")]
[assembly: System.Reflection.AssemblyDescription("龍破工坊 — Every mod, one timeline")]
namespace DragonBreak { internal static class Program {
        [DllImport("user32.dll", CharSet = CharSet.Unicode)]
        private static extern uint RegisterWindowMessage(string name);
        [DllImport("user32.dll")] private static extern bool PostMessage(
            IntPtr hwnd, uint message, IntPtr wParam, IntPtr lParam);
        internal static readonly uint ActivateMessage =
            RegisterWindowMessage("DragonBreak.Activate.20261110");
        private static int threadExceptionDialogShown;
        internal static bool FirstThreadException() {
            return System.Threading.Interlocked.Exchange(
                ref threadExceptionDialogShown, 1) == 0;
        }
        internal static void ResetThreadExceptionDialog() {
            System.Threading.Interlocked.Exchange(ref threadExceptionDialogShown, 0);
        }
        [STAThread]
        private static int Main(string[] args) {
            // Version is always headless: no settings, mutex, service or game access.
            if (args.Length == 1 && args[0] == "--version") {
                Console.WriteLine(BuildInfo.CommitSha); return 0;
            }
            // Self-test runs before UI, repo detection, and mutex handling.
            if (args.Length == 1 && args[0] == "--self-test") return SelfTest.Run();
            if (args.Length == 1 && Environment.GetEnvironmentVariable("DRAGONBREAK_SELFTEST") == "1") {
                if (args[0] == "--service-self-test") return ServiceSelfTest.Run();
                if (args[0] == "--service-fake-child") return ServiceSelfTest.FakeChild();
            }
            if (args.Length == 2 && args[0] == "--write-icon")
            { DragonMascot.WriteIco(args[1]); return 0; }
            if (args.Length == 2 && args[0] == "--render-icon")
            { DragonMascot.RenderSheet(args[1]); return 0; }
            if (args.Length == 2 && args[0] == "--render-icon-strip")
            { DragonMascot.RenderStrip(args[1]); return 0; }
            if (args.Length > 0 && args[0] == "--render" &&
                Array.IndexOf(args, "--render-dpi") >= 0) return ServicePreview.RenderDpi(args);
            if (args.Length > 0 && args[0] == "--render") return Render(args);
            bool detached = args.Length == 1 && args[0] == "--service-detached", serviceMode = detached || args.Length == 1 && args[0] == "--service", installMode = args.Length == 1 && args[0] == "--install-service";
            if (args.Length != 0 && !serviceMode && !installMode) return 2;
            string root = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            if (!File.Exists(Path.Combine(root, "tools", "modops.py"))) {
                MessageBox.Show("DragonBreak.exe must be beside tools\\modops.py.", "Dragon Break Workshop");
                return 2; }
            if (installMode) return StartupTask.Install(root);
            if (serviceMode && !JobEscape.CanStartService(detached)) return 2;
            // The interactive window repairs the logon task in the background (LauncherForm.Shown).
            if (serviceMode && !detached) StartupTask.PrepareProcess(root, serviceMode);
            if (serviceMode && !detached && JobEscape.RelaunchUnmanaged()) return 0;
            bool owner;
            using (var mutex = new System.Threading.Mutex(true, serviceMode ?
                    StartupTask.ServiceMutex : @"Local\DragonBreak-Launcher", out owner)) {
                if (!owner) { if (!serviceMode) PostMessage(new IntPtr(65535), ActivateMessage, IntPtr.Zero, IntPtr.Zero); return 0; }
                VerificationApplication application = null;
                Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
                Application.ThreadException += (s, e) => {
                    // A repeated paint/timer fault must not open nested modal
                    // dialogs while a go process remains alive.
                    bool alive = application != null && application.HasActiveOwnedRun;
                    string message = e.Exception == null ? "unknown UI error" :
                                     e.Exception.Message;
                    if (FirstThreadException()) {
                        try {
                            MessageBox.Show(alive
                                ? "Launcher UI failure; go is still running. " + message
                                : "Launcher UI failure: " + message,
                                "Dragon Break Workshop", MessageBoxButtons.OK,
                                MessageBoxIcon.Warning);
                        }
                        catch (Exception) { }
                    } else {
                        try {
                            bool shown = false;
                            foreach (Form form in Application.OpenForms) {
                                var window = form as LauncherForm;
                                if (window == null || window.IsDisposed) continue;
                                window.ReportUiException(message);
                                shown = true;
                                break;
                            }
                            if (!shown) Console.Error.WriteLine("Launcher UI failure: " + message);
                        }
                        catch (Exception) { }
                    }
                    if (!alive) Application.Exit();
                };
                AppDomain.CurrentDomain.UnhandledException += (s, e) => {
                    // The CLR is truly terminating; ProcessExit will close
                    // its job. Warn with the snapshot before that happens.
                    try {
                        if (application != null && application.HasActiveOwnedRun)
                            MessageBox.Show(
                                "Unrecoverable launcher error. go may be terminated as " +
                                "the launcher exits.\n" + application.RollbackWarningText(),
                                "Dragon Break Workshop", MessageBoxButtons.OK,
                                MessageBoxIcon.Warning);
                    } catch (Exception) { }
                };
                AppDomain.CurrentDomain.ProcessExit += (s, e) => OwnedJob.Close();
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                try {
                    // Only the window may fall back to defaults: an unattended service must not guess.
                    if (serviceMode) ServiceOptions.Read(JsonStore.Read(Path.Combine(root, "config", "local-settings.json")));
                    application = new VerificationApplication(root, serviceMode);
                } catch (Exception ex) {
                    MessageBox.Show("Cannot load verification settings. No settings were changed.\n" +
                                    ex.Message, "Dragon Break Workshop"); return 3;
                } Application.Run(application); }
            return 0; }
        private static int Render(string[] args) {
            if (args.Length != 2 && !(args.Length == 4 && args[2] == "--render-log")) return 2;
            return RenderPreview(args[1], args.Length == 4 ? args[3] : null, 96); }
        internal static int RenderPreview(string png, string log, int dpi) {
            if (!png.EndsWith(".png", StringComparison.OrdinalIgnoreCase)) return 2;
            string repo = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            if (!File.Exists(Path.Combine(repo, "tools", "modops.py"))) repo = Environment.CurrentDirectory;
            if (!File.Exists(Path.Combine(repo, "tools", "modops.py"))) return 2;
            try { Application.EnableVisualStyles(); Application.SetCompatibleTextRenderingDefault(false);
                PreviewCapture.Save(repo, png, log, dpi);
                Console.WriteLine("RENDERED " + png); return 0; }
            catch (Exception ex) { Console.Error.WriteLine("RENDER FAILED " + ex); return 1; } } }
    internal sealed class StageTracker { internal static readonly string[] Names =
            { "Plan", "Download", "Install", "Sort", "Patch", "Translate", "Test", "Launch" };
        private static readonly Dictionary<string, int> Tags =
            new Dictionary<string, int>(StringComparer.OrdinalIgnoreCase) {
                {"capacity-preflight",0}, {"tools",0}, {"plan",0}, {"disk-preflight",0}, {"acquire",1},
                {"snapshot",2}, {"install",2}, {"acl",2},
                {"sort",3}, {"loot",3}, {"conflicts",3}, {"capacity",3},
                {"generate",4}, {"xedit",4}, {"xedit-check",4}, {"synthesis",4}, {"grass",4},
                {"cht",5}, {"localize",5}, {"mcm",5}, {"skse",6}, {"skse-scan",6}, {"compat",6},
                {"soak",6}, {"world",6}, {"worldqa",6}, {"baseline",6}, {"launch",7}, {"prune",7} };
        private static readonly Regex Prefix = new Regex(@"^\[([A-Za-z0-9-]+)\]\s*");
        private static readonly Regex Count =
            new Regex(@"\[plan\]\s+(\d+)\s+selected catalogue entries", RegexOptions.IgnoreCase);
        private static readonly Regex Installed =
            new Regex(@"^\[install\]\s+(.+?):\s+SHA256\s+[0-9a-fA-F]{8,}", RegexOptions.IgnoreCase);
        private static readonly Regex Existing =
            new Regex(@"^\[install\] existing\s+(.+?)\s*$", RegexOptions.IgnoreCase);
        private static readonly Regex NexusTotal =
            new Regex(@"^\[acquire\]\s+(\d+) Nexus files; manual download only");
        private static readonly Regex NexusProgress =
            new Regex(@"^\[acquire\] identified (\d+)/(\d+) Nexus archives by MD5");
        internal readonly int[] State = new int[8]; // pending / active / done / failed
        internal int Active = -1, Planned = 0, ArchiveTotal = 0, InstalledCount = 0;
        private readonly HashSet<string> installedNames =
            new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private bool acquireComplete;
        internal int Total { get { return Planned; } }
        internal int InstallProgress {
            get {
                if (Planned <= 0) return 0;
                // Installation cannot show 100% until its stage truly ends.
                if (!Failed && State[2] == 2 && Active > 2) return Planned;
                return Math.Min(InstalledCount, Planned - 1);
            }
        }
        internal bool Booted, Failed, MissingNexus;
        internal string FailureStage = "";
        internal void Feed(string line) {
            if (line == null) return;
            line = line.TrimStart('\uFEFF');
            Match m = Prefix.Match(line);
            string tag = m.Success ? m.Groups[1].Value : "";
            int next;
            if (Tags.TryGetValue(tag, out next) && next != Active && (next > 0 || Active < 0) && !Failed) { // late [plan] lines never rewind
                if (Active >= 0 && State[Active] == 1) State[Active] = 2;
                Active = next;
                State[Active] = 1;
            }
            // Snapshot precedes acquisition in the real go pipeline.
            // Only verified N/N acquisition or a later stage can finish it.
            if (next >= 3 && Active >= 3 && !Failed) {
                acquireComplete = true;
                MissingNexus = false;
            }
            Match number = Count.Match(line);
            if (number.Success) int.TryParse(number.Groups[1].Value, out Planned);
            Match installed = Installed.Match(line);
            Match existing = Existing.Match(line);
            if (installed.Success)
                installedNames.Add(installed.Groups[1].Value.Trim());
            else if (existing.Success)
                installedNames.Add(existing.Groups[1].Value.Trim());
            InstalledCount = installedNames.Count;
            Match count = NexusTotal.Match(line);
            if (count.Success) int.TryParse(count.Groups[1].Value, out ArchiveTotal);
            Match discovered = NexusProgress.Match(line);
            if (discovered.Success) {
                int found, expected;
                if (int.TryParse(discovered.Groups[1].Value, out found) &&
                    int.TryParse(discovered.Groups[2].Value, out expected)) {
                    acquireComplete = expected > 0 && found == expected;
                    MissingNexus = found < expected;
                }
            }
            if (acquireComplete && tag.Equals("install", StringComparison.OrdinalIgnoreCase))
                MissingNexus = false;
            if (tag.Equals("launch", StringComparison.OrdinalIgnoreCase) &&
                line.IndexOf("BOOTED", StringComparison.OrdinalIgnoreCase) >= 0)
                Booted = true;
            string lower = line.ToLowerInvariant();
            if (line.StartsWith("[acquire] opening ", StringComparison.OrdinalIgnoreCase) &&
                line.IndexOf("modops-nexus-click.html", StringComparison.OrdinalIgnoreCase) >= 0)
                MissingNexus = true;
            // Actual error is "ERROR: waiting for ..." and is already
            // handled by the explicit ERROR: failure branch below.
            if (line.StartsWith("ERROR:", StringComparison.OrdinalIgnoreCase) ||
                lower.StartsWith("[go] failure")) Fail();
        }
        internal void Fail() {
            if (Failed) return;
            Failed = true;
            FailureStage = Active >= 0 ? Names[Active] : "Plan";
            if (Active >= 0) State[Active] = 3;
        }
        internal void Complete(bool okay) {
            if (!okay) { Fail(); return; }
            for (int i = 0; i < State.Length; i++) State[i] = 2;
        }
        internal static int StageOf(string tag) {
            int stage;
            return Tags.TryGetValue(tag, out stage) ? stage : -1;
        }
    } internal sealed class LauncherSettings {
        internal string Profile = "ModOps-Main"; internal string Mo2Root = Path.Combine(ServiceOptions.AppRoot, "MO2");
        internal string GameData = ""; internal string BackupDir = ""; internal string Language = "zh";
        internal string Problem; // why defaults are in use, or null
        internal bool Play; internal int Size = 1000; internal bool ServiceAutostart = true;
        internal ServiceOptions Service = new ServiceOptions(); internal static string UserFile {
            get { return Path.Combine(Environment.GetFolderPath(
                Environment.SpecialFolder.LocalApplicationData), "DragonBreak", "launcher.json"); } }
        private static string Value(Dictionary<string, object> raw, string key, string fallback) {
            object found; return raw.TryGetValue(key, out found) && found != null ?
                Convert.ToString(found) : fallback; }
        internal static LauncherSettings Load(string root, string userFile) { var s = new LauncherSettings();
            var local = JsonStore.ReadOrDefault(Path.Combine(root, "config", "local-settings.json"), ref s.Problem);
            var ui = JsonStore.ReadOrDefault(userFile, ref s.Problem);
            if (ui.Count == 0 && !File.Exists(userFile) &&
                String.Equals(userFile, UserFile, StringComparison.OrdinalIgnoreCase))
            {
                string oldSettings = Path.Combine(Environment.GetFolderPath(
                    Environment.SpecialFolder.LocalApplicationData), "SkyrimModOps", "launcher.json");
                if (File.Exists(oldSettings)) ui = JsonStore.ReadOrDefault(oldSettings, ref s.Problem); // read-only migration
            }
            try { s.ServiceAutostart = StartupTask.Preferred(local); s.Service = ServiceOptions.Read(local); }
            catch (InvalidDataException ex) { s.Problem = ex.Message; }
            catch (ArgumentException ex) { s.Problem = ex.Message; }
            s.Mo2Root = Value(local, "mo2_root", Path.Combine(root, "MO2"));
            s.BackupDir = Value(local, "backup_dir", ""); s.GameData = Value(local, "game_data", "");
            if (String.IsNullOrWhiteSpace(s.GameData)) { string gameRoot = Value(local, "game_root", "");
                if (!String.IsNullOrWhiteSpace(gameRoot)) s.GameData = Path.Combine(gameRoot, "Data"); }
            s.Profile = Value(ui, "profile", s.Profile);
            s.Language = Value(ui, "language", "zh") == "en" ? "en" : "zh"; object play;
            s.Play = ui.TryGetValue("play", out play) && play is bool && (bool)play;
            object selected; int size;
            if (ui.TryGetValue("size", out selected) && int.TryParse(Convert.ToString(selected), out size)
                && (size == 0 || (size >= 1000 && size <= 10000 && size % 500 == 0))) s.Size = size;
            return s; }
        internal void Save(string root, string userFile) {
            string localFile = Path.Combine(root, "config", "local-settings.json");
            var local = JsonStore.ReadForSave(localFile, Problem != null);
            if (!String.IsNullOrWhiteSpace(Mo2Root)) local["mo2_root"] = Mo2Root;
            if (!String.IsNullOrWhiteSpace(GameData)) local["game_data"] = GameData;
            if (!String.IsNullOrWhiteSpace(BackupDir)) local["backup_dir"] = BackupDir;
            if (!String.IsNullOrWhiteSpace(GameData) &&
                String.Equals(Path.GetFileName(GameData.TrimEnd('\\', '/')), "Data",
                              StringComparison.OrdinalIgnoreCase))
                local["game_root"] = Path.GetDirectoryName(GameData.TrimEnd('\\', '/'));
            local["service_autostart"] = ServiceAutostart; local["language"] = Language;
            JsonStore.Write(localFile, local); var ui = JsonStore.ReadForSave(userFile, Problem != null);
            ui["profile"] = Profile; ui["language"] = Language; ui["play"] = Play;
            ui["size"] = Size; JsonStore.Write(userFile, ui); } } internal static class JsonStore {
        internal static Dictionary<string, object> Read(string path) {
            if (!File.Exists(path)) return new Dictionary<string, object>();
            string text = File.ReadAllText(path, Encoding.UTF8); // I/O errors are not a damaged file
            try {
                var data = new JavaScriptSerializer().DeserializeObject(text) as Dictionary<string, object>;
                if (data == null) throw new InvalidDataException("Root must be a JSON object"); return data; }
            catch (Exception ex) { throw new InvalidDataException("Invalid settings JSON: " + path + ". " + ex.Message, ex); } }
        // Never blocks startup: an unreadable file gives defaults and the reason. The file is not touched.
        internal static Dictionary<string, object> ReadOrDefault(string path, ref string problem) {
            try { return Read(path); }
            catch (InvalidDataException ex) { problem = ex.Message; }
            catch (IOException ex) { problem = ex.Message; }
            catch (UnauthorizedAccessException ex) { problem = ex.Message; }
            return new Dictionary<string, object>(); }
        // Keeps a copy of a damaged file, or of any file (backup) when the values being saved
        // may be defaults because it could not be read earlier. A locked file still throws.
        internal static Dictionary<string, object> ReadForSave(string path, bool backup) {
            Dictionary<string, object> data;
            try { data = Read(path); }
            catch (InvalidDataException) { data = new Dictionary<string, object>(); backup = true; }
            if (backup && File.Exists(path))
                File.Copy(path, path + ".corrupt-" + DateTime.Now.ToString("yyyyMMdd-HHmmssfff") + "-" + Guid.NewGuid().ToString("N"));
            return data; }
        internal static void Write(string path, Dictionary<string, object> data) {
            string folder = Path.GetDirectoryName(path); Directory.CreateDirectory(folder);
            string temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp"; try {
                string payload = new JavaScriptSerializer().Serialize(data).Replace("\r\n", "\n") + "\n";
                File.WriteAllText(temp, payload, new UTF8Encoding(false));
                if (File.Exists(path)) File.Replace(temp, path, null); else File.Move(temp, path); }
            finally { if (File.Exists(temp)) File.Delete(temp); } } } internal static class PythonFinder {
        internal static string[] Find(string root) { return PythonBootstrap.Find(root); }
    }     internal sealed class SizeInventory {
        internal bool Available;
        internal readonly HashSet<int> Built = new HashSet<int>();
        internal readonly Dictionary<int,int> Counts = new Dictionary<int,int>();
    }
    internal static class SizeListing {
        internal static int ProfileSize(LauncherSettings settings) {
            string state = Path.Combine(settings.Mo2Root ?? "", "profiles",
                                        settings.Profile, "modops-size.json");
            if (!File.Exists(state)) return settings.Size;
            var data = JsonStore.Read(state); object raw;
            if (!data.TryGetValue("schema", out raw) ||
                Convert.ToString(raw) != "modops.size.v1" ||
                !data.TryGetValue("size", out raw))
                throw new InvalidDataException("Invalid modops-size.json schema: " + state);
            int size;
            if (Convert.ToString(raw) == "smoke") return 0;
            if (!Int32.TryParse(Convert.ToString(raw), out size) ||
                size < 1000 || size > 10000 || size % 500 != 0)
                throw new InvalidDataException("Invalid saved profile size: " + state);
            return size;
        }
        internal static SizeInventory Read(string root) {
            var result = new SizeInventory();
            string[] python = PythonFinder.Find(root);
            if (python == null) return result;
            try {
                var psi = new ProcessStartInfo(python[0],
                    python[1] + PythonCache.Flag + "tools/modops.py plan --sizes-json");
                psi.WorkingDirectory = root; psi.UseShellExecute = false;
                psi.CreateNoWindow = true; psi.RedirectStandardOutput = true;
                psi.RedirectStandardError = true;
                using (Process proc = Process.Start(psi)) {
                    var stdout = proc.StandardOutput.ReadToEndAsync();
                    var stderr = proc.StandardError.ReadToEndAsync();
                    if (!proc.WaitForExit(10000)) {
                        try { proc.Kill(); proc.WaitForExit(3000); }
                        catch (InvalidOperationException) { }
                        return result;
                    }
                    if (proc.ExitCode != 0) return result;
                    string output = stdout.Result;
                    string ignored = stderr.Result;
                    var parsed = new JavaScriptSerializer().DeserializeObject(output)
                                  as Dictionary<string,object>;
                    object tiersObject;
                    if (parsed == null || !parsed.TryGetValue("tiers", out tiersObject))
                        return result;
                    var tiers = tiersObject as Dictionary<string,object>;
                    if (tiers == null) return result;
                    foreach (var pair in tiers) {
                        int size, count;
                        if (Int32.TryParse(pair.Key, out size) &&
                            Int32.TryParse(Convert.ToString(pair.Value), out count) &&
                            size >= 1000 && size <= 10000 && size % 500 == 0 &&
                            count > 0) {
                            result.Built.Add(size); result.Counts[size] = count;
                        }
                    }
                    result.Available = true;
                }
            }
            catch (Exception) { return new SizeInventory(); }
            return result;
        }
        internal static HashSet<int> Built(string root) { return Read(root).Built; }
    }
internal static class SelfTest { internal static int Run() {
            string tmp = Path.Combine(Path.GetTempPath(), "DragonBreak-test-" +
                                      Guid.NewGuid().ToString("N")); try { var t = new StageTracker();
                t.Feed("[capacity-preflight] starting"); Check(t.Active == 0 && t.State[0] == 1, "plan tag");
                t.Feed("[plan] 1057 selected catalogue entries");
                Check(t.Planned == 1057 && t.Total == 1057, "planned-entry denominator");
                t.Feed("[snapshot] snapshot created");
                t.Feed("[install] import verified arrivals into original MO2/new owned profile");
                Check(!t.MissingNexus, "snapshot is before acquisition");
                t.Feed("[unknown] ignore tag");
                Check(t.Active == 2 && StageTracker.StageOf("unknown") == -1,
                      "unknown tag keeps install stage");
                t.Feed("[acquire] 671 Nexus files; manual download only");
                Check(t.Active == 1 && !t.MissingNexus &&
                      t.ArchiveTotal == 671 && t.Total == 1057, "Nexus vs plan totals");
                t.Feed("[acquire] identified 670/671 Nexus archives by MD5");
                Check(t.MissingNexus, "real missing report");
                t.Feed("[acquire] opening C:\\\\DBW\\\\MO2\\\\downloads\\\\modops-nexus-click.html; click each file, go continues automatically");
                Check(t.MissingNexus, "real click-page report");
                t.Feed("\uFEFF[install] existing Already Installed");
                Check(t.Active == 2 && t.InstalledCount == 1 && t.MissingNexus,
                      "install during Nexus wait keeps banner");
                t.Feed("[install] Test Mod: SHA256 abcdef1234");
                t.Feed("[install] Test Mod: SHA256 abcdef1234");
                Check(t.InstalledCount == 2 && t.InstallProgress == 2 &&
                      t.MissingNexus, "unique installs, no early banner clear");
                t.Feed("[acquire] identified 671/671 Nexus archives by MD5");
                Check(!t.MissingNexus, "all Nexus downloads present");
                t.Feed("[install] existing Other Mod");
                Check(!t.MissingNexus && t.InstalledCount == 3,
                      "post-acquire install retains completed banner state");
                var late = new StageTracker();
                late.Feed("[plan] 3 selected catalogue entries");
                late.Feed("[snapshot] saved before acquire");
                late.Feed("[acquire] identified 1/2 Nexus archives by MD5");
                late.Feed("[install] Test: SHA256 abcdef1234");
                Check(late.MissingNexus, "incomplete acquire still blocks after snapshot");
                late.Feed("[sort] deterministic order");
                Check(!late.MissingNexus, "later stage proves acquire complete");
                Check(t.InstallProgress < t.Total, "not 100 percent before sort");
                t.Feed("[sort] deterministic order"); t.Feed("[plan] late summary"); // must not rewind
                Check(t.Active == 3 && t.InstallProgress == t.Total && t.State[2] == 2,
                      "install meter completes only at end of stage");
                t.Feed("[launch] BOOTED with SKSE");
                Check(t.Active == 7 && t.Booted, "booted");
                t.Feed("ERROR: waiting for 1 manually clicked Nexus downloads");
                Check(t.Failed && t.State[7] == 3 && t.FailureStage == "Launch",
                      "real ERROR waiting-for line fails, no dead branch");
                Program.ResetThreadExceptionDialog();
                Check(Program.FirstThreadException() && !Program.FirstThreadException(),
                      "repeated UI errors show at most one modal");
                Program.ResetThreadExceptionDialog();
                Check(Program.FirstThreadException(), "new run resets modal guard");
                Check(LauncherForm.MustStopUnreadPipes(false, false) &&
                      LauncherForm.MustStopUnreadPipes(true, false) &&
                      LauncherForm.MustStopUnreadPipes(false, true) &&
                      !LauncherForm.MustStopUnreadPipes(true, true),
                      "missing async reader requires rollback stop");
                Check(LauncherForm.ToolArgs("update", "Main", 1000) == "update --profile \"Main\" --apply --include-tools --renew" &&
                      LauncherForm.ToolLabel("update", "zh") == "更新並替換" && LauncherForm.ToolLabel("update", "en") == "Update & Renew", "update renews and reports tool updates");
                Check(LauncherForm.ToolArgs("doctor", "Main", 0) == "doctor --profile \"Main\"" && LauncherForm.NextTier(0) == 2000 && LauncherForm.NextTier(1000) == 2000 &&
                      LauncherForm.ToolArgs("tierExpand", "Main", 1500) == "tier-expand --profile \"Main\" --curate-to 2000 --include-tier-upgrades --zero-full-slots --apply" &&
                      LauncherForm.ToolArgs("tierExpand", "Main", 4000) == "tier-expand --profile \"Main\" --curate-to 4000 --include-tier-upgrades --zero-full-slots --apply" &&
                      LauncherForm.ToolArgs("tierExpand", "Main", 20000).Contains(" --curate-to 10000 ") &&
                      LauncherForm.NextTier(10000) == 10000 && LauncherForm.ToolKeys.Length == 4, "maintenance tool commands");
                foreach (string key in LauncherForm.ToolKeys) Check(L.Get(key, "zh") != L.Get(key, "en") && L.Get(key, "en") != key, "tool label " + key);
                Directory.CreateDirectory(Path.Combine(tmp, "config"));
                string config = Path.Combine(tmp, "config", "local-settings.json");
                string ui = Path.Combine(tmp, "ui", "launcher.json");
                JsonStore.Write(config, new Dictionary<string, object> {
                    {"unknown_key","preserved"}, {"game_root", @"C:\Test\Game"} });
                var s = LauncherSettings.Load(tmp, ui);
                Check(s.Profile == "ModOps-Main" && s.Language == "zh" && s.Mo2Root == Path.Combine(tmp, "MO2"), "defaults");
                s.Profile = "Safe Profile"; s.Mo2Root = @"D:\Test\MO2";
                s.GameData = @"C:\Test\Game\Data"; s.BackupDir = @"D:\Test\Backups";
                s.Language = "en"; s.Play = true; s.Size = 1500;
                s.Save(tmp, ui); var again = LauncherSettings.Load(tmp, ui);
                Check(again.Size == 1500, "size settings roundtrip");
                Check(again.Profile == s.Profile && again.Mo2Root == s.Mo2Root &&
                      again.GameData == s.GameData && again.BackupDir == s.BackupDir &&
                      again.Language == "en" && again.Play, "settings roundtrip");
                Check(Convert.ToString(JsonStore.Read(config)["language"]) == "en", "language in local-settings.json");
                s.Size = 0; s.Save(tmp, ui);
                Check(LauncherSettings.Load(tmp, ui).Size == 0, "smoke settings roundtrip");
                var smokeSettings = new LauncherSettings { Mo2Root = Path.Combine(tmp, "mo2"),
                    Profile = "Smoke", Size = 1000 };
                string sizeFile = Path.Combine(smokeSettings.Mo2Root, "profiles", "Smoke", "modops-size.json");
                JsonStore.Write(sizeFile, new Dictionary<string, object> {
                    {"schema", "modops.size.v1"}, {"size", "smoke"} });
                Check(SizeListing.ProfileSize(smokeSettings) == 0, "saved smoke profile");
                Check(new SizeChoice { Value = 0 }.ToString() == "Smoke test", "smoke label");
                var old = JsonStore.Read(config);
                Check(Convert.ToString(old["unknown_key"]) == "preserved", "unknown key");
                Check(Convert.ToString(old["game_root"]) == @"C:\Test\Game", "game root");
                s.Mo2Root = ""; s.GameData = ""; s.BackupDir = ""; s.Save(tmp, ui);
                var saved = JsonStore.Read(config);
                Check(Convert.ToString(saved["mo2_root"]) == @"D:\Test\MO2" &&
                      Convert.ToString(saved["game_data"]) == @"C:\Test\Game\Data" &&
                      Convert.ToString(saved["backup_dir"]) == @"D:\Test\Backups", "empty fields preserve keys");
                byte[] broken = Encoding.UTF8.GetBytes("{not valid json"); File.WriteAllBytes(config, broken);
                var recovered = LauncherSettings.Load(tmp, ui);
                Check(recovered.Problem != null && recovered.Mo2Root == Path.Combine(tmp, "MO2") &&
                      recovered.Profile == "Safe Profile", "malformed config gives defaults and a reason");
                Check(StructuralComparisons.StructuralEqualityComparer.Equals(
                    File.ReadAllBytes(config), broken), "malformed config unchanged");
                recovered.Save(tmp, ui);
                string[] kept = Directory.GetFiles(Path.GetDirectoryName(config), "local-settings.json.corrupt-*");
                Check(LauncherSettings.Load(tmp, ui).Problem == null && kept.Length == 1 &&
                      File.ReadAllText(kept[0]) == "{not valid json", "saving keeps a copy of the malformed config");
                JsonStore.Write(config, new Dictionary<string, object> { {"service", 5} });
                Check(LauncherSettings.Load(tmp, ui).Problem != null, "invalid service settings do not block the window");
                JsonStore.Write(config, new Dictionary<string, object> { {"mo2_root", @"D:\Owner\MO2"} });
                LauncherSettings blocked;
                using (File.Open(config, FileMode.Open, FileAccess.Read, FileShare.None)) blocked = LauncherSettings.Load(tmp, ui);
                blocked.Save(tmp, ui); kept = Directory.GetFiles(Path.GetDirectoryName(config), "local-settings.json.corrupt-*");
                Check(blocked.Problem != null && kept.Length == 2 && Array.Exists(kept, copy => File.ReadAllText(copy).Contains("Owner")),
                      "defaults from a locked config never replace it without a copy");
                var outEnd = new System.Threading.ManualResetEventSlim(); var errEnd = new System.Threading.ManualResetEventSlim();
                // cmd ends at once; its ping child keeps both inherited pipes open for three seconds.
                using (var held = new Process { StartInfo = new ProcessStartInfo("cmd.exe", "/d /c start /b ping -n 4 127.0.0.1") {
                        UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true } }) {
                    held.OutputDataReceived += (o, d) => { if (d.Data == null) outEnd.Set(); };
                    held.ErrorDataReceived += (o, d) => { if (d.Data == null) errEnd.Set(); };
                    held.Start(); held.BeginOutputReadLine(); held.BeginErrorReadLine(); var clock = Stopwatch.StartNew();
                    Check(!GoStop.WaitProcessAndStreams(held, outEnd, errEnd, 1000) && held.HasExited &&
                          clock.ElapsedMilliseconds < 2500, "held pipes cannot block the end of a run");
                }
                foreach (int dimension in new[] {16, 256})
                {
                    using (var mascot = DragonMascot.Render(dimension))
                    {
                        var distinct = new HashSet<int>();
                        for (int y = 0; y < dimension; y++)
                            for (int x = 0; x < dimension; x++)
                                distinct.Add(mascot.GetPixel(x, y).ToArgb());
                        Check(distinct.Count > 3, "dragon icon has at least four colours");
                    }
                }
                Check(!AddModsDialog.IsSafeUrl("--apply") &&
                      !AddModsDialog.IsSafeUrl("https://x/y\" --apply") &&
                      AddModsDialog.IsSafeUrl("https://github.com/a/b"),
                      "untrusted URLs cannot become CLI flags");
                string slashQuote = AddModsDialog.Quote(@"https://example.com\x\");
                Check(slashQuote[slashQuote.Length-1] == '"' &&
                      slashQuote[slashQuote.Length-2] == '\\' &&
                      slashQuote[slashQuote.Length-3] == '\\',
                      "Windows trailing-backslash quote");
                string embeddedQuote = AddModsDialog.Quote("a\\\"b");
                int embeddedAt = embeddedQuote.IndexOf('"', 1);
                Check(embeddedAt >= 4 && embeddedQuote[embeddedAt-1] == '\\' &&
                      embeddedQuote[embeddedAt-2] == '\\' &&
                      embeddedQuote[embeddedAt-3] == '\\',
                      "Windows embedded quote with slash-run");
                using (var window = new LauncherForm(tmp, true)) {
                    Check(window.MinimumSize.Width >= 880, "WinForms constructor");
                    Check(ReferenceEquals(Theme.Font(10), Theme.Font(10)), "fonts are cached");
                    int[] flood = window.PreviewFlood(5000);
                    Check(flood[0] >= 4700 && flood[1] == 2000 && flood[2] == 0,
                          "a tick shows at most 300 lines; a closed log keeps 2000 and leaves the text box alone");
                    string warning = window.PreviewLogWriteFailure();
                    Check(warning.StartsWith("log file unavailable: synthetic disk full") &&
                          window.PreviewLogFailureCount == 1,
                          "log IO failure becomes one banner, not go termination");
                    window.PreviewLogWriteFailure();
                    Check(window.PreviewLogFailureCount == 1,
                          "repeated log IO failures do not duplicate banner");
                    window.ReportUiException("synthetic recurring paint fault");
                    Check(window.PreviewNotice.Contains("synthetic recurring paint fault"),
                          "repeated UI errors update a nonmodal notice");
                    Check(window.RollbackWarningText().Contains("[snapshot]"),
                          "fatal/forced rollback has a snapshot hint");
                } ModelsUI.SelfTest();
                Console.WriteLine("SELF-TEST PASS: stage parsing, progress, failure, UI and settings");
                return 0; }
            catch (Exception ex) { Console.Error.WriteLine("SELF-TEST FAIL: " + ex); return 1; } finally {
                try { if (Directory.Exists(tmp)) Directory.Delete(tmp, true); } catch (IOException) { } } }
        private static void Check(bool condition, string label) {
            if (!condition) throw new InvalidOperationException(label); } } }
