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
        [DllImport("user32.dll")] private static extern bool SetWindowPos(
            IntPtr hwnd, IntPtr after, int x, int y, int width, int height, uint flags);
        internal static readonly uint ActivateMessage =
            RegisterWindowMessage("DragonBreak.Activate.20261110"); [STAThread]
        private static int Main(string[] args) {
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
            if (installMode) return StartupTask.Install(root); if (!detached) StartupTask.PrepareProcess(root, serviceMode); if (serviceMode && !detached && JobEscape.Relaunch()) return 0; bool owner; // detached: the scheduler copy already repaired the task, take the mutex at once
            using (var mutex = new System.Threading.Mutex(true, serviceMode ?
                    StartupTask.ServiceMutex : @"Local\DragonBreak-Launcher", out owner)) {
                if (!owner) { if (!serviceMode) PostMessage(new IntPtr(65535), ActivateMessage, IntPtr.Zero, IntPtr.Zero); return 0; }
                Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
                Application.ThreadException += (s, e) => { OwnedJob.Close();
                    MessageBox.Show("Launcher failed; owned child processes were terminated. " +
                                    e.Exception.Message, "Dragon Break Workshop"); Application.Exit(); };
                AppDomain.CurrentDomain.UnhandledException += (s, e) => OwnedJob.Close();
                AppDomain.CurrentDomain.ProcessExit += (s, e) => OwnedJob.Close();
                Application.EnableVisualStyles(); Application.SetCompatibleTextRenderingDefault(false);
                VerificationApplication application; try {
                    application = new VerificationApplication(root, serviceMode);
                } catch (Exception ex) {
                    MessageBox.Show("Cannot load verification settings. No settings were changed.\\n" +
                                    ex.Message, "Dragon Break Workshop"); return 3;
                } Application.Run(application); }
            return 0; } internal static int Render(string[] args) {
            if (args.Length < 2 || !args[1].EndsWith(".png", StringComparison.OrdinalIgnoreCase)) return 2;
            string repo = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\', '/');
            if (!File.Exists(Path.Combine(repo, "tools", "modops.py"))) repo = Environment.CurrentDirectory;
            if (!File.Exists(Path.Combine(repo, "tools", "modops.py"))) return 2; string logFile = null;
            if (args.Length == 4 && args[2] == "--render-log") logFile = args[3];
            else if (args.Length != 2) return 2; try { Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                using (var form = new LauncherForm(repo, true)) { form.FormBorderStyle = FormBorderStyle.None;
                    // A top-level form is clamped to the screen (1044 wide on a service desktop),
                    // so the preview renders as a child window sized directly.
                    form.TopLevel = false; form.Size = new Size(1100, 710); form.CreateControl();
                    SetWindowPos(form.Handle, IntPtr.Zero, 0, 0, 1100, 710, 0x0002 | 0x0004 | 0x0010);
                    if (form.Width != 1100 || form.Height != 710)
                        throw new InvalidOperationException("preview size " + form.Size); if (logFile != null) {
                        int count = 0; foreach (string line in File.ReadLines(logFile, Encoding.UTF8))
                        { form.PreviewLine(line); if (++count >= 400) break; } } form.PerformLayout();
                    using (var bitmap = new Bitmap(form.Width, form.Height)) {
                        PreviewCapture.Render(form, bitmap); bitmap.Save(args[1], ImageFormat.Png); } }
                Console.WriteLine("RENDERED " + args[1]); return 0; }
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
            new Regex(@"^\[install\]\s+.+:\s+SHA256\s+[0-9a-fA-F]{8,}", RegexOptions.IgnoreCase);
        private static readonly Regex Existing =
            new Regex(@"^\[install\] existing\s+\S", RegexOptions.IgnoreCase);
        private static readonly Regex NexusTotal =
            new Regex(@"^\[acquire\]\s+(\d+) Nexus files; manual download only");
        private static readonly Regex NexusProgress =
            new Regex(@"^\[acquire\] identified (\d+)/(\d+) Nexus archives by MD5");
        internal readonly int[] State = new int[8]; // pending / active / done / failed
        internal int Active = -1, Planned = 0, ArchiveTotal = 0, InstalledCount = 0;
        internal int Total { get { return ArchiveTotal > 0 ? ArchiveTotal : Planned; } }
        internal bool Booted, Failed, MissingNexus; internal string FailureStage = "";
        internal void Feed(string line) { if (line == null) return; line = line.TrimStart('\uFEFF');
            Match m = Prefix.Match(line); string tag = m.Success ? m.Groups[1].Value : ""; int next;
            if (Tags.TryGetValue(tag, out next) && next != Active && !Failed) {
                if (Active >= 0 && State[Active] == 1) State[Active] = 2; Active = next; State[Active] = 1; }
            Match number = Count.Match(line);
            if (number.Success) int.TryParse(number.Groups[1].Value, out Planned);
            if (Installed.IsMatch(line) || Existing.IsMatch(line)) InstalledCount++;
            Match count = NexusTotal.Match(line);
            if (count.Success) int.TryParse(count.Groups[1].Value, out ArchiveTotal);
            Match discovered = NexusProgress.Match(line); if (discovered.Success) { int found, expected;
                if (int.TryParse(discovered.Groups[1].Value, out found) &&
                    int.TryParse(discovered.Groups[2].Value, out expected)) MissingNexus = found < expected; }
            if (line.StartsWith("[install]", StringComparison.OrdinalIgnoreCase)) MissingNexus = false;
            if (tag.Equals("launch", StringComparison.OrdinalIgnoreCase) &&
                line.IndexOf("BOOTED", StringComparison.OrdinalIgnoreCase) >= 0) Booted = true;
            string lower = line.ToLowerInvariant();
            if (line.StartsWith("[acquire] opening ", StringComparison.OrdinalIgnoreCase) &&
                line.IndexOf("modops-nexus-click.html", StringComparison.OrdinalIgnoreCase) >= 0)
                MissingNexus = true;
            if (line.StartsWith("waiting for ", StringComparison.OrdinalIgnoreCase) &&
                lower.Contains("manually clicked Nexus downloads")) MissingNexus = true;
            if (line.StartsWith("ERROR:", StringComparison.OrdinalIgnoreCase) ||
                lower.StartsWith("[go] failure")) Fail(); } internal void Fail() { if (Failed) return;
            Failed = true; FailureStage = Active >= 0 ? Names[Active] : "Plan";
            if (Active >= 0) State[Active] = 3; } internal void Complete(bool okay) {
            if (!okay) { Fail(); return; } for (int i = 0; i < State.Length; i++) State[i] = 2; }
        internal static int StageOf(string tag) { int stage;
            return Tags.TryGetValue(tag, out stage) ? stage : -1; } } internal sealed class LauncherSettings {
        internal string Profile = "ModOps-Main"; internal string Mo2Root = @"E:\Modding\Skyrim\MO2";
        internal string GameData = ""; internal string BackupDir = ""; internal string Language = "zh";
        internal bool Play; internal int Size = 1000; internal bool ServiceAutostart = true;
        internal ServiceOptions Service = new ServiceOptions(); internal static string UserFile {
            get { return Path.Combine(Environment.GetFolderPath(
                Environment.SpecialFolder.LocalApplicationData), "DragonBreak", "launcher.json"); } }
        private static string Value(Dictionary<string, object> raw, string key, string fallback) {
            object found; return raw.TryGetValue(key, out found) && found != null ?
                Convert.ToString(found) : fallback; }
        internal static LauncherSettings Load(string root, string userFile) { var s = new LauncherSettings();
            var local = JsonStore.Read(Path.Combine(root, "config", "local-settings.json")); var ui = JsonStore.Read(userFile);
            if (ui.Count == 0 && !File.Exists(userFile) &&
                String.Equals(userFile, UserFile, StringComparison.OrdinalIgnoreCase))
            {
                string oldSettings = Path.Combine(Environment.GetFolderPath(
                    Environment.SpecialFolder.LocalApplicationData), "SkyrimModOps", "launcher.json");
                if (File.Exists(oldSettings)) ui = JsonStore.Read(oldSettings); // read-only migration
            }
            s.Service = ServiceOptions.Read(local); s.ServiceAutostart = StartupTask.Preferred(local);
            s.Mo2Root = Value(local, "mo2_root", s.Mo2Root);
            s.BackupDir = Value(local, "backup_dir", ""); s.GameData = Value(local, "game_data", "");
            if (String.IsNullOrWhiteSpace(s.GameData)) { string gameRoot = Value(local, "game_root", "");
                if (!String.IsNullOrWhiteSpace(gameRoot)) s.GameData = Path.Combine(gameRoot, "Data"); }
            s.Profile = Value(ui, "profile", s.Profile);
            s.Language = Value(ui, "language", "zh") == "en" ? "en" : "zh"; object play;
            s.Play = ui.TryGetValue("play", out play) && play is bool && (bool)play;
            object selected; int size;
            if (ui.TryGetValue("size", out selected) && int.TryParse(Convert.ToString(selected), out size)
                && size >= 1000 && size <= 10000 && size % 500 == 0) s.Size = size;
            return s; }
        internal void Save(string root, string userFile) {
            string localFile = Path.Combine(root, "config", "local-settings.json");
            var local = JsonStore.Read(localFile); bool changed = false;
            if (!String.IsNullOrWhiteSpace(Mo2Root)) { local["mo2_root"] = Mo2Root; changed = true; }
            if (!String.IsNullOrWhiteSpace(GameData)) { local["game_data"] = GameData; changed = true; }
            if (!String.IsNullOrWhiteSpace(BackupDir)) { local["backup_dir"] = BackupDir; changed = true; }
            if (!String.IsNullOrWhiteSpace(GameData) &&
                String.Equals(Path.GetFileName(GameData.TrimEnd('\\', '/')), "Data",
                              StringComparison.OrdinalIgnoreCase)) {
                local["game_root"] = Path.GetDirectoryName(GameData.TrimEnd('\\', '/')); changed = true; }
            local["service_autostart"] = ServiceAutostart; changed = true;
            if (changed) JsonStore.Write(localFile, local); var ui = JsonStore.Read(userFile);
            ui["profile"] = Profile; ui["language"] = Language; ui["play"] = Play;
            ui["size"] = Size; JsonStore.Write(userFile, ui); } } internal static class JsonStore {
        internal static Dictionary<string, object> Read(string path) {
            if (!File.Exists(path)) return new Dictionary<string, object>(); try {
                object value = new JavaScriptSerializer().DeserializeObject(
                    File.ReadAllText(path, Encoding.UTF8)); var data = value as Dictionary<string, object>;
                if (data == null) throw new InvalidDataException("Root must be a JSON object"); return data; }
            catch (Exception ex) { if (ex is IOException) throw;
                throw new InvalidDataException("Invalid settings JSON: " + path +
                    ". Correct it manually; this launcher will not overwrite it.", ex); } }
        internal static void Write(string path, Dictionary<string, object> data) {
            string folder = Path.GetDirectoryName(path); Directory.CreateDirectory(folder);
            string temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp"; try {
                string payload = new JavaScriptSerializer().Serialize(data).Replace("\r\n", "\n") + "\n";
                File.WriteAllText(temp, payload, new UTF8Encoding(false));
                if (File.Exists(path)) File.Replace(temp, path, null); else File.Move(temp, path); }
            finally { if (File.Exists(temp)) File.Delete(temp); } } } internal static class PythonFinder {
        internal static string[] Find() { foreach (string command in new[] { "py", "python" }) {
                string[] prefix = command == "py" ? new[] { "-3" } : new string[0]; try {
                    var psi = new ProcessStartInfo(command,
                        (prefix.Length > 0 ? "-3 " : "") + "-c \"import sys; print(sys.executable) if sys.version_info[0] == 3 else sys.exit(1)\"");
                    psi.UseShellExecute = false; psi.CreateNoWindow = true; psi.RedirectStandardError = true; psi.RedirectStandardOutput = true; psi.StandardOutputEncoding = System.Text.Encoding.UTF8; psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                    using (Process probe = Process.Start(psi)) {
                        if (!probe.WaitForExit(5000)) { probe.Kill(); continue; } string exe = probe.StandardOutput.ReadToEnd().Trim(); // python.exe itself: py.exe adds a job that blocks MO2 breakaway
                        if (probe.ExitCode == 0) return File.Exists(exe) ? new[] { exe, "" } : new[] { command, prefix.Length > 0 ? "-3 " : "" }; } }
                catch (System.ComponentModel.Win32Exception) { } catch (InvalidOperationException) { } }
            return null; } }     internal sealed class SizeInventory {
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
            if (!Int32.TryParse(Convert.ToString(raw), out size) ||
                size < 1000 || size > 10000 || size % 500 != 0)
                throw new InvalidDataException("Invalid saved profile size: " + state);
            return size;
        }
        internal static SizeInventory Read(string root) {
            var result = new SizeInventory();
            string[] python = PythonFinder.Find();
            if (python == null) return result;
            try {
                var psi = new ProcessStartInfo(python[0],
                    python[1] + "-B tools/modops.py plan --sizes-json");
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
                t.Feed("[plan] 671 selected catalogue entries"); Check(t.Planned == 671, "plan count");
                t.Feed("[unknown] ignore tag");
                Check(t.Active == 0 && StageTracker.StageOf("unknown") == -1, "unknown tag");
                t.Feed("[acquire] 671 Nexus files; manual download only");
                Check(t.Active == 1 && !t.MissingNexus && t.Total == 671, "normal Nexus line");
                t.Feed("[acquire] identified 671/671 Nexus archives by MD5");
                Check(!t.MissingNexus, "all present");
                t.Feed("[acquire] identified 670/671 Nexus archives by MD5");
                Check(t.MissingNexus, "real missing report");
                t.Feed("[acquire] opening E:\\\\Modding\\\\Skyrim\\\\MO2\\\\downloads\\\\modops-nexus-click.html; click each file, go continues automatically");
                Check(t.MissingNexus, "real click-page report");
                t.Feed("\uFEFF[install] existing Already Installed");
                Check(t.Active == 2 && t.InstalledCount == 1 && !t.MissingNexus, "BOM and existing");
                t.Feed("[install] Test Mod: SHA256 abcdef1234");
                Check(t.InstalledCount == 2, "install SHA256 count"); t.Feed("[launch] BOOTED with SKSE");
                Check(t.Active == 7 && t.Booted, "booted"); t.Feed("ERROR: test failure");
                Check(t.Failed && t.State[7] == 3 && t.FailureStage == "Launch", "fail");
                Directory.CreateDirectory(Path.Combine(tmp, "config"));
                string config = Path.Combine(tmp, "config", "local-settings.json");
                string ui = Path.Combine(tmp, "ui", "launcher.json");
                JsonStore.Write(config, new Dictionary<string, object> {
                    {"unknown_key","preserved"}, {"game_root", @"C:\Test\Game"} });
                var s = LauncherSettings.Load(tmp, ui);
                Check(s.Profile == "ModOps-Main" && s.Language == "zh", "defaults");
                s.Profile = "Safe Profile"; s.Mo2Root = @"D:\Test\MO2";
                s.GameData = @"C:\Test\Game\Data"; s.BackupDir = @"D:\Test\Backups";
                s.Language = "en"; s.Play = true; s.Size = 1500;
                s.Save(tmp, ui); var again = LauncherSettings.Load(tmp, ui);
                Check(again.Size == 1500, "size settings roundtrip");
                Check(again.Profile == s.Profile && again.Mo2Root == s.Mo2Root &&
                      again.GameData == s.GameData && again.BackupDir == s.BackupDir &&
                      again.Language == "en" && again.Play, "settings roundtrip");
                var old = JsonStore.Read(config);
                Check(Convert.ToString(old["unknown_key"]) == "preserved", "unknown key");
                Check(Convert.ToString(old["game_root"]) == @"C:\Test\Game", "game root");
                s.Mo2Root = ""; s.GameData = ""; s.BackupDir = ""; s.Save(tmp, ui);
                var saved = JsonStore.Read(config);
                Check(Convert.ToString(saved["mo2_root"]) == @"D:\Test\MO2" &&
                      Convert.ToString(saved["game_data"]) == @"C:\Test\Game\Data" &&
                      Convert.ToString(saved["backup_dir"]) == @"D:\Test\Backups", "empty fields preserve keys");
                byte[] broken = Encoding.UTF8.GetBytes("{not valid json"); File.WriteAllBytes(config, broken);
                try { LauncherSettings.Load(tmp, ui); throw new Exception("accepted malformed JSON"); }
                catch (InvalidDataException) { }
                Check(StructuralComparisons.StructuralEqualityComparer.Equals(
                    File.ReadAllBytes(config), broken), "malformed config unchanged");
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
                using (var window = new LauncherForm(tmp, true))
                    Check(window.MinimumSize.Width >= 880, "WinForms constructor");
                Console.WriteLine("SELF-TEST PASS: stage parsing, progress, failure, UI and settings");
                return 0; }
            catch (Exception ex) { Console.Error.WriteLine("SELF-TEST FAIL: " + ex); return 1; } finally {
                try { if (Directory.Exists(tmp)) Directory.Delete(tmp, true); } catch (IOException) { } } }
        private static void Check(bool condition, string label) {
            if (!condition) throw new InvalidOperationException(label); } } }
