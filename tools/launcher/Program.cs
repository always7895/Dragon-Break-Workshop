using System; using System.Collections; using System.Collections.Generic; using System.Diagnostics;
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
        [STAThread]
        private static int Main(string[] args) {
            string only = args.Length == 1 ? args[0] : "";
            // Headless first: no settings, mutex, service or game access.
            if (only == "--version") { Console.WriteLine(BuildInfo.CommitSha); return 0; }
            if (only == "--self-test") return SelfTest.Run();
            if (args.Length > 0 && Environment.GetEnvironmentVariable("DRAGONBREAK_SELFTEST") == "1") {
                if (only == "--service-self-test") return ServiceSelfTest.Run();
                if (args[0] == "--service-fake-child") return ServiceSelfTest.FakeChild(args);
            }
            // --render <folder> [96|144|192] [shot]: every page and state as a picture, without a window.
            if (args.Length >= 2 && args.Length <= 4 && args[0] == "--render") {
                try { Application.EnableVisualStyles(); Application.SetCompatibleTextRenderingDefault(false); PreviewCapture.Save(args[1], args.Length >= 3 ? args[2] : null, args.Length == 4 ? args[3] : null); Console.WriteLine("RENDERED " + args[1]); return 0; }
                catch (Exception ex) { Console.Error.WriteLine("RENDER FAILED " + ex); return 1; } }
            if (Array.Exists(args, a => a != "--service" && a != "--open" && a != "--restarted" && a != "--install-service")) return 2;
            Func<string, bool> has = name => Array.IndexOf(args, name) >= 0;
            string root = ServiceOptions.AppRoot;
            if (!Autostart.Running()) try { Home.Repair(root); Home.Repair(Home.Folder); } catch (Exception ex) { Console.Error.WriteLine("Repair: " + ex.Message); } // locked: the next start tries again
            string home = has("--install-service") ? null : Home.Move(root, Application.ExecutablePath, Home.Folder, Home.Downloads(), Home.Install);
            if (home != null) { CleanStart.Target = home; if (CleanStart.Start(String.Join(" ", args))) return 0; }
            if (!File.Exists(Path.Combine(root, "tools", "modops.py"))) {
                MessageBox.Show("請先把下載的 zip 全部解壓縮，再開啟裡面的 DragonBreak.exe。\nUnpack the whole zip first, then open DragonBreak.exe in it.", "龍破工坊");
                return 2; }
            if (has("--install-service")) return Autostart.Install(root, Autostart.Link, CleanStart.Start, Autostart.Running);
            bool service = has("--service"), open = !service || has("--open"), owner;
            if (CleanStart.Needed(CleanStart.JobBlocksMo2(), CleanStart.IsElevated(), has("--restarted"))) {
                if (CleanStart.Start(String.Join(" ", args) + " --restarted")) return 0;
                if (open) MessageBox.Show("請從檔案總管開啟 DragonBreak.exe，不要用瀏覽器或系統管理員身分開啟。\nOpen DragonBreak.exe from File Explorer, not from a browser or as administrator.", "龍破工坊");
                return 2; }
            string next = null;
            using (var mutex = new System.Threading.Mutex(true, Autostart.MutexName, out owner)) {
                if (!owner) { if (open) PostMessage(new IntPtr(65535), ActivateMessage, IntPtr.Zero, IntPtr.Zero); return 0; }
                Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
                // A paint or timer fault must not open a dialog on an unattended PC or end a running go.
                Application.ThreadException += (s, e) => {
                    foreach (Form form in Application.OpenForms) {
                        var window = form as LauncherForm;
                        if (window != null && !window.IsDisposed) { window.ReportUiException(e.Exception.Message); return; }
                    }
                    Console.Error.WriteLine("Launcher UI failure: " + e.Exception); };
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                var app = new TrayApp(root, service, open);
                Application.Run(app); next = app.Next;
            }
            if (next != null) CleanStart.Start(next); // a newer build is in place, and the mutex is free
            return 0; }
    }
    // The four choices of the settings page. Paths and tool options are chosen by the toolkit in config/local-settings.json.
    internal sealed class LauncherSettings {
        internal string Language = "zh", Mo2Root = Path.Combine(ServiceOptions.AppRoot, "MO2"), BackupDir = "";
        internal string Problem; // why local-settings.json cannot be used, or null
        internal int Mods; // 0: automatic
        internal bool ServiceAutostart = true; internal ServiceOptions Service = new ServiceOptions();
        internal static string UserFile { get { return Path.Combine(Environment.GetFolderPath(
            Environment.SpecialFolder.LocalApplicationData), "DragonBreak", "launcher.json"); } }
        private static string Value(Dictionary<string, object> raw, string key, string fallback) {
            object found; return raw.TryGetValue(key, out found) && found != null && Convert.ToString(found).Trim().Length > 0 ? Convert.ToString(found) : fallback; }
        internal bool Chosen; // local-settings.json names a language: one switch for window, game, MO2 and reports
        internal static LauncherSettings Load(string root, string userFile) {
            var s = new LauncherSettings(); string ignored = null;
            var local = JsonStore.ReadOrDefault(Path.Combine(root, "config", "local-settings.json"), ref s.Problem);
            s.Chosen = local.ContainsKey("language"); // until someone chooses: the language of Windows
            s.Language = Value(local, "language", System.Globalization.CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "zh" ? "zh" : "en") == "en" ? "en" : "zh";
            try { s.ServiceAutostart = Autostart.Preferred(local); s.Service = ServiceOptions.Read(local); }
            catch (SystemException ex) { s.Problem = ex.Message; } // not a boolean, a bad path or a bad character
            s.Mo2Root = Value(local, "mo2_root", Path.Combine(root, "MO2")); s.BackupDir = Value(local, "backup_dir", "");
            // "mods" is new: the old "size" was written without a choice and must never shrink a list.
            int mods; if (Int32.TryParse(Value(JsonStore.ReadOrDefault(userFile, ref ignored), "mods", "0"), out mods) && mods >= 1000 && mods <= SizeListing.Most && mods % 500 == 0) s.Mods = mods;
            return s; }
        // Only these keys change; a damaged local-settings.json throws and stays as it is.
        internal void Save(string root, string userFile) {
            string localFile = Path.Combine(root, "config", "local-settings.json"), ignored = null;
            var local = JsonStore.Read(localFile); local["service_autostart"] = ServiceAutostart; local["language"] = Language; JsonStore.Write(localFile, local);
            var ui = JsonStore.ReadOrDefault(userFile, ref ignored); ui["mods"] = Mods; JsonStore.Write(userFile, ui); } }
    internal static class JsonStore {
        internal static Dictionary<string, object> Read(string path) {
            if (!File.Exists(path)) return new Dictionary<string, object>();
            string text = File.ReadAllText(path, Encoding.UTF8); // I/O errors are not a damaged file
            try {
                var data = new JavaScriptSerializer { MaxJsonLength = Int32.MaxValue }.DeserializeObject(text) as Dictionary<string, object>;
                if (data == null) throw new InvalidDataException("Root must be a JSON object"); return data; }
            catch (Exception ex) { throw new InvalidDataException("Invalid settings JSON: " + path + ". " + ex.Message, ex); } }
        // Never blocks startup: an unreadable file gives defaults and the reason. The file is not touched.
        internal static Dictionary<string, object> ReadOrDefault(string path, ref string problem) {
            try { return Read(path); } catch (SystemException ex) { problem = ex.Message; return new Dictionary<string, object>(); } }
        internal static void Write(string path, Dictionary<string, object> data) {
            string folder = Path.GetDirectoryName(path); Directory.CreateDirectory(folder);
            string temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp"; try {
                string payload = new JavaScriptSerializer().Serialize(data).Replace("\r\n", "\n") + "\n";
                File.WriteAllText(temp, payload, new UTF8Encoding(false));
                if (File.Exists(path)) File.Replace(temp, path, null); else File.Move(temp, path); }
            finally { if (File.Exists(temp)) File.Delete(temp); } } }
    internal sealed class SizeInventory {
        internal readonly HashSet<int> Built = new HashSet<int>(), Unverified = new HashSet<int>();
        internal readonly Dictionary<int,int> Counts = new Dictionary<int,int>(); // mods up to and including the size
    }
    internal static class SizeListing {
        internal const int Most = 5000;
        internal static SizeInventory Read(string root) {
            int code; string error;
            try { return Parse(PythonRun.Capture(PythonRun.Command(root, "tools/modops.py plan --sizes-json"), 60000, out code, out error)); }
            catch (Exception) { return Offline(root); } // no Python yet
        }
        internal static SizeInventory Parse(string output) {
            var result = new SizeInventory(); int most, total = 0;
            var data = (Dictionary<string, object>)new JavaScriptSerializer().DeserializeObject(output);
            var tiers = (Dictionary<string, object>)data["tiers"]; object status, state = null;
            data.TryGetValue("status", out status);
            var states = status as Dictionary<string, object> ?? new Dictionary<string, object>();
            Int32.TryParse(Convert.ToString(data["verified_max"]), out most);
            for (int size = 1000; size <= Most; size += 500) {
                string key = size.ToString(); object count;
                if (!tiers.TryGetValue(key, out count)) continue;
                total += Convert.ToInt32(count); result.Built.Add(size); result.Counts[size] = total;
                if (states.TryGetValue(key, out state) ? Convert.ToString(state) != "VERIFIED" : size > most) result.Unverified.Add(size);
            }
            return result;
        }
        // The first start downloads Python; until then the sizes come from the shipped list itself. Every size can be chosen on every PC.
        internal static SizeInventory Offline(string root) {
            var result = new SizeInventory(); var counts = new SortedDictionary<int, int>(); object value; int most = 0, total = 0;
            try {
                foreach (object size in (object[])JsonStore.Read(Path.Combine(root, "config", "tier-expansion.json"))["verified_tiers"]) most = Math.Max(most, Convert.ToInt32(size));
                foreach (Dictionary<string, object> row in (object[])JsonStore.Read(Path.Combine(root, "config", "modlist-catalog.json"))["entries"]) {
                    if (row.TryGetValue("enabled", out value) && Equals(value, false)) continue;
                    int size = row.TryGetValue("tier", out value) ? Convert.ToInt32(value) : 1000, count; counts.TryGetValue(size, out count); counts[size] = count + 1; }
                foreach (var pair in counts) { result.Built.Add(pair.Key); result.Counts[pair.Key] = total += pair.Value; if (pair.Key > most) result.Unverified.Add(pair.Key); }
            } catch (Exception) { } // no list: only the saved size can be chosen
            return result;
        }
    }
    internal static class SelfTest {
        private static void Check(bool condition, string label) { if (!condition) throw new InvalidOperationException(label); }
        internal static int Run() {
            string temp = Path.Combine(Path.GetTempPath(), "DragonBreak-test-" + Guid.NewGuid().ToString("N"));
            try {
                Directory.CreateDirectory(temp); TestProgress(); TestRing(); TestSettings(temp); TestFacts(temp); TestRun(temp); TestVerdict(); TestPages(); TestPresses();
                Console.WriteLine("SELF-TEST PASS: progress, ring, settings, facts, verdict, pages, contrast"); return 0; }
            catch (Exception ex) { Console.Error.WriteLine("SELF-TEST FAIL: " + ex); return 1; }
            finally { try { Directory.Delete(temp, true); } catch (IOException) { } } }
        private static RunProgress Fed(params string[] lines) { var p = new RunProgress(); foreach (string line in lines) p.Feed(line); return p; }
        private static void TestProgress() {
            DateTime now = DateTime.UtcNow; var p = new RunProgress { Clock = () => now };
            p.Feed("\uFEFF[plan] texture tier 4K"); Check(p.Started && p.Percent == 1 && p.Phase("zh") == "正在規劃", "plan"); p.Feed("[timing] preconditions 0.1s"); p.Feed("[timing] recover 0.1s");
            p.Feed("[plan] 2756 selected catalogue entries"); p.Feed("[acquire] identified 670/671 Nexus archives by MD5"); Check(p.Planned == 2756 && p.Missing == 1, "one file missing");
            p.Feed(@"[acquire] opening C:\DBW\MO2\downloads\modops-nexus-click.html; click each file, go continues automatically"); Check(p.DownloadPage.EndsWith("modops-nexus-click.html") && p.Missing == 1, "click page");
            p.Feed("[acquire] DEFERRED 1 entry(s) pending download/FOMOD"); Check(p.Missing == 0, "a run that goes on without the file waits for nobody");
            p.Feed("[timing] plan 60.0s"); p.Feed("[timing] decide 1.0s"); float before = 0;
            for (int i = 0; i < 1268; i++) { p.Feed("[install] Mod " + i + ": SHA256 abcdef1234"); p.Feed("[install] Mod " + i + ": SHA256 abcdef1234"); if (i == 0) now = now.AddMinutes(15.3); Check(p.Percent >= before, "never back"); before = p.Percent; }
            Check(p.InstalledCount == 1268 && Math.Round(p.Percent) == 46 && p.MinutesLeft == 18, "half of a first installation: " + p.Percent + " " + p.MinutesLeft);
            p.Feed("[cht] stale translation x"); p.Feed("[lod] y"); Check(p.Phase("en") == "Installing", "a side job is not a new phase");
            foreach (string step in "install profile settings sort texture_qa generate conflict_patch first_start grass lod lod_patch cht_fill face_forward gates final_scan gpu_wait game quality new_game report".Split(' ')) {
                p.Feed("[timing] " + step + " 9.0s"); p.Feed("[plan] late"); Check(p.Percent >= before && p.Percent < 100, "never back: " + step); before = p.Percent; if (step == "gpu_wait") Check(p.Phase("zh") == "正在遊戲裡測試", "game test"); }
            Check(p.Phase("zh") == "正在收尾" && p.Percent == 99, "end"); p.Feed("[build] second list"); p.Feed("[timing] preconditions 0.1s"); Check(p.Percent == 1 && p.InstalledCount == 0, "the bigger list starts the ring again");
            p = Fed("[plan] 4 selected catalogue entries", "[timing] decide 1.0s", "[install] existing A", "[install] existing B"); Check(p.Percent == 15 && p.MinutesLeft == 0, "a later run spends its time on testing");
            p = Fed("[bootstrap] Steam 正在下載 Skyrim：42%。可以離開，完成後會自動繼續。"); Check(!p.Started && p.Percent == 42, "download of the game"); p.Feed("[build] commit x"); Check(p.Percent == 1, "then the run itself");
            p = Fed(@"[bootstrap] Owner download required: C:\D B\modops-bootstrap-downloads.html"); Check(p.Missing == 1 && p.DownloadPage == @"C:\D B\modops-bootstrap-downloads.html", "the SKSE page is a download page too");
            p.Feed("[bootstrap] 等待你點擊下載：skse（waiting for the files）"); p.Feed("[bootstrap] Steam 正在下載 Skyrim：3%。"); Check(p.Missing == 1, "still waiting while Steam works"); p.Feed("[bootstrap] 已找到 Skyrim 1.7.104"); Check(p.Missing == 0, "bootstrap goes on after the download");
            foreach (string mark in new[] { "ERROR: world MO2_ALREADY_RUNNING", "SKYRIM_ALREADY_RUNNING", "ERROR: game launch refused: free RAM 1.0 GB", "[hostlock] host lock busy: held by x",
                    "ERROR: waiting for 1 manually clicked Nexus downloads", "OSError: [WinError 112] x", "GAME_NOT_LAUNCHED" }) {
                p = Fed(mark); Check(p.Failed == mark.StartsWith("ERROR") && p.Reason("zh")[0] > 127 && p.Reason("en")[0] < 128, "reason for " + mark); }
            p = Fed("[bootstrap] 第一步：基本清單，免費帳號要點擊約 900 個檔案，測試通過就能玩。", "[bootstrap] 已找到 Skyrim 1.7.104，準備必要元件"); Check(p.Ahead.Contains("900") && p.Told("zh").StartsWith("已找到"), "what lies ahead stays");
            Check(Fed("[go] 停在「建立遠景 LOD」：磁碟 E: 太慢。已完成的部分都保留，下次會接著做。").Reason("zh") == "磁碟 E: 太慢" && Fed("[go] 停在「x」：KeyError 'a'。").Reason("zh") == "", "the step that stopped");
            Check(Fed("[x] y").Reason("zh") == "" && Fed("[bootstrap] 磁碟機 E: 太小").Reason("zh") == "磁碟機 E: 太小" && Fed("ERROR: english only").Reason("zh") == "", "only a real reason, only in Chinese"); p = Fed("ERROR: 網路中斷 / The network is down"); Check(p.Reason("zh") == "網路中斷" && p.Reason("en") == "The network is down", "both languages in one line"); }
        private static void TestRing() {
            var facts = new Facts { Installed = true, Mods = 2756, Tested = DateTime.Today.AddHours(20.24) };
            Func<bool> desk = Ring.OnDesktop; Ring.OnDesktop = () => true; Ring r = Ring.Of(null, new Report("READY", "x") { Note = "請開始新遊戲。" }, facts, "zh"); Check(r.Head == "可以玩了" && r.Sub == "從桌面的 Mod Organizer 2 開啟" && r.Small == "請開始新遊戲" && r.Warns, "a warning stands below Ready to play");
            Ring.OnDesktop = () => false; r = Ring.Of(null, new Report("READY", "x"), facts, "zh"); Ring.OnDesktop = desk; Check(r.Sentence == "可以玩了 開啟 Mod Organizer 2，按「執行」 2,756 個模組・今天 20:14 測試通過" && r.Action == "update", r.Sentence);
            r = Ring.Of(null, new Report("NEXUS_DOWNLOADS", "還差 12 個 Nexus 下載，點這裡開啟下載頁。"), facts, "zh"); Check(r.Head == "還差 {12} 個下載" && r.Action == "page", r.Head);
            Check(Ring.Of(null, new Report("", ""), new Facts(), "zh").Action == "start" && Ring.Of(null, new Report("TRIES_USED", "a，b"), facts, "zh").Action == "retry", "first and stuck");
            r = Ring.Of(null, new Report("OWNER_ACTIVE", "The PC is in use. Testing continues after ten idle minutes."), facts, "en"); Check(r.Head == "The PC is in use" && r.Sub.StartsWith("Testing continues") && r.Action == "now", r.Sentence);
            Func<bool> power = Ring.OnBattery; try { foreach (bool battery in new[] { true, false }) { Ring.OnBattery = () => battery; r = Ring.Of(null, new Report("OWNER_ACTIVE", "電腦使用中，閒置十分鐘後會自動繼續測試。"), facts, "zh"); Check(r.Action == "now" && r.Small.Contains("電池") == battery, "a laptop is never stuck"); } } finally { Ring.OnBattery = power; }
            r = Ring.Of(null, new Report("MO2_OPEN", "請關閉 MO2，測試會自動繼續。"), facts, "zh"); Check(r.Head == "請關閉 MO2" && r.Sub == "測試會自動繼續", r.Sentence);
            var failed = new ToolRun(null, null); failed.Feed("ERROR: MO2_ALREADY_RUNNING"); failed.Finish(1, c => { });
            Check(Ring.Of(failed, new Report("READY", "x") { At = DateTime.MinValue }, facts, "zh").Action == "retry" && Ring.Of(failed, new Report("READY", "x") { At = DateTime.MaxValue }, facts, "zh").Action == "update", "the newer news wins");
            foreach (string key in L.Keys) Check(L.Get(key, "en").Length > 0 && !Regex.IsMatch(L.Get(key, "en"), "[\u4e00-\u9fff]"), "English for " + key); }
        private static void TestSettings(string temp) {
            string config = Path.Combine(temp, "config", "local-settings.json"), ui = Path.Combine(temp, "ui", "launcher.json");
            JsonStore.Write(config, new Dictionary<string, object> { {"unknown_key", "preserved"}, {"mo2_root", @"D:\Owner\MO2"} }); JsonStore.Write(ui, new Dictionary<string, object> { {"size", 1500} });
            var s = LauncherSettings.Load(temp, ui); Check(s.Mods == 0 && !s.Chosen && s.Mo2Root == @"D:\Owner\MO2" && Runner.Go(s) == "go --profile \"ModOps-Main\"", "an old size never shrinks the list");
            s.Language = "en"; s.Mods = 1500; s.ServiceAutostart = false; s.Save(temp, ui); s = LauncherSettings.Load(temp, ui); var local = JsonStore.Read(config);
            Check(s.Mods == 1500 && s.Language == "en" && !s.ServiceAutostart && Runner.Go(s).EndsWith(" --size 1500") && (string)local["unknown_key"] == "preserved" && (string)local["language"] == "en", "settings roundtrip");
            File.WriteAllText(config, "{not valid json"); s = LauncherSettings.Load(temp, ui); bool refused = false; Check(s.Problem != null && s.Mods == 1500, "a damaged file gives a reason");
            try { s.Save(temp, ui); } catch (InvalidDataException) { refused = true; } Check(refused && File.ReadAllText(config) == "{not valid json", "and is never overwritten");
            JsonStore.Write(config, new Dictionary<string, object> { {"service", 5} }); Check(LauncherSettings.Load(temp, ui).Problem != null, "invalid service settings do not block the window");
            var sizes = SizeListing.Parse("{\"tiers\":{\"1000\":1065,\"1500\":1396,\"2000\":61,\"2500\":89},\"verified_max\":1500,\"status\":{\"2000\":\"VERIFIED\"}}");
            Check(sizes.Counts[2000] == 2522 && !sizes.Unverified.Contains(2000) && sizes.Unverified.Contains(2500) && !sizes.Unverified.Contains(1500) && !sizes.Built.Contains(3000), "real mod counts and the recorded status");
            JsonStore.Write(Path.Combine(temp, "config", "tier-expansion.json"), new Dictionary<string, object> { {"verified_tiers", new[] {1000, 1500}} });
            File.WriteAllText(Path.Combine(temp, "config", "modlist-catalog.json"), "{\"entries\":[{\"name\":\"a\"},{\"tier\":1500},{\"tier\":3000},{\"tier\":3000,\"enabled\":false}]}");
            sizes = SizeListing.Offline(temp); Check(sizes.Built.Count == 3 && sizes.Counts[3000] == 3 && sizes.Unverified.Contains(3000) && !sizes.Unverified.Contains(1500) && SizeListing.Offline(Path.Combine(temp, "none")).Built.Count == 0, "every size of the list can be chosen without Python"); }
        private static void TestFacts(string temp) {
            var s = new LauncherSettings { Mo2Root = Path.Combine(temp, "MO2") }; string profile = Path.Combine(s.Mo2Root, "profiles", "ModOps-Main"), saved = Path.Combine(temp, "ModOps-Backups");
            Check(!Facts.Read(s).Installed, "nothing installed"); Directory.CreateDirectory(profile);
            File.WriteAllText(Path.Combine(profile, "plugins.txt"), ""); File.WriteAllText(Path.Combine(profile, "modlist.txt"), "+A\n-B\n+Core_separator\n+C\n");
            foreach (string name in new[] { "snapshot-20261223T091622Z-aaaaaa|game", "snapshot-20261223T095000Z-bbbbbb|mods", "snapshot-mcm-20261224T080337Z|game" }) { string[] n = name.Split('|');
                Directory.CreateDirectory(Path.Combine(saved, n[0])); File.WriteAllText(Path.Combine(saved, n[0], "manifest.json"), "{\"records\":[{\"root\": \"" + n[1] + "\"}]}"); }
            Facts f = Facts.Read(s); Check(f.Installed && f.Mods == 2 && Path.GetFileName(f.Snapshot) == "snapshot-20261223T091622Z-aaaaaa" && f.Saved.Value.ToUniversalTime().Hour == 9, "mods and the state before the last go: " + f.Snapshot);
            JsonStore.Write(Path.Combine(profile, "modops-saves.json"), new Dictionary<string, object> { {"waiting", new Dictionary<string, object> { {"A", 1}, {"B", 2} }} }); Check(Facts.Read(s).Waiting == 2, "waiting updates");
            JsonStore.Write(Path.Combine(profile, "modops-add.json"), new Dictionary<string, object> { {"removed", new object[] { new Dictionary<string, object> { {"name", "x"}, {"zh", "「x」已自動移除"} } }} }); Check(Facts.Read(s).Removed == "「x」已自動移除", "a mod that was taken out"); }
        private static void TestRun(string temp) {
            // cmd ends at once; its ping child keeps both inherited pipes open for forty seconds.
            var held = new ToolRun(null, Path.Combine(temp, "logs", "held.log")); int heldCode = 0; var time = Stopwatch.StartNew();
            held.Start(PythonRun.Prepare(new ProcessStartInfo("cmd.exe", "/d /c start /b ping -n 41 127.0.0.1")), code => heldCode = code + 1);
            while (!held.Ended && time.ElapsedMilliseconds < 31000) System.Threading.Thread.Sleep(50);
            Check(held.Ended && heldCode == 1 && time.ElapsedMilliseconds < 30000, "held pipes cannot block the end of a run"); }
        private static void TestVerdict() {
            Verdict v = Verdict.Parse("noise\n{\"kind\":\"replaces\",\"verdict\":\"適合，但會取代 B\",\"title\":\"A 1.0\",\"zh\":[\"a\",\"b\"],\"replaces\":[\"B\"],\"disk_mb\":2048,\"minutes\":null,\"token\":\"t\"}");
            Check(v.Text == "適合，但會取代 B" && Verdict.Parse("{\"kind\":\"no\",\"verdict\":\"Cannot check now: Nexus does not answer\"}").Text.EndsWith("does not answer") && v.Lines.Length == 2 && v.Token == "t" && v.Cost("zh") == "大小 2.0 GB", "verdict");
            Check(Verdict.Parse("{\"kind\":\"no\",\"token\":null}").Token == null, "nothing to accept");
            string ai = "{\"zh\":\"AI：自動（Claude、本機 1 個）\",\"ready\":[{\"zh\":\"Claude\",\"kind\":\"harness\"},{\"zh\":\"Ollama\",\"kind\":\"local\"}]}";
            Check(Python.Line(ai, "zh") == "AI：自動（Claude、本機 1 個）" && Python.Line(ai, "en") == "AI automatic: Claude, 1 local" && Python.Line("x", "zh") == "", "AI line"); }
        // A held key and a double click never confirm; one click on a value changes nothing; numbers go one step and stop at the ends.
        private static void TestPresses() {
            using (LauncherForm form = PreviewCapture.Form("zh", 1)) { DateTime now = DateTime.UtcNow; form.Clock = () => now; var shots = PreviewCapture.Shots("zh"); PreviewCapture.Shot shot = shots.Find(s => s.Name == "run"); PreviewCapture.Pose(form, shot);
                Action<double> wait = s => now = now.AddSeconds(s); form.Key(Keys.Enter, false); wait(.3); form.Key(Keys.Enter, false); wait(5); for (int i = 0; i < 40; i++) form.Key(Keys.Enter, true); Check(!shot.Run.Stopped, "a held Enter and a double press do not stop a run");
                form.Key(Keys.Enter, false); Check(shot.Run.Stopped, "a second press does"); PreviewCapture.Pose(form, shots.Find(s => s.Name == "set")); Word mods = form.Words.Find(w => w.Note == "noteMods"); using (var b = new Bitmap(form.Width, form.Height)) form.DrawToBitmap(b, new Rectangle(Point.Empty, form.Size));
                foreach (int x in new[] { 5, mods.Width / 2, (mods.Arrow + mods.Width) / 2 }) mods.ClickAt(x); form.Key(Keys.Enter, false); mods.ClickAt(mods.Arrow); Check(form.Settings.Mods == 0, "a click on the value, and left of the first position, change nothing");
                mods.ClickAt(mods.Width - 3); form.Key(Keys.Right, true); form.Key(Keys.Right, false); Check(form.Settings.Mods == 1000, "one step, no wrap at the end"); form.Key(Keys.Left, false); Check(form.Settings.Mods == 0, "back to automatic");
                form.Words[2].ClickAt(10); Check(form.Settings.Language == "en" && ((Word)form.ActiveControl).Note == "noteMods" && form.Words[2].AccessibleName == "ZH 繁體中文", "switch on set preserves row");
                PreviewCapture.Pose(form, shots.Find(s => s.Name == "ready")); form.Words[2].ClickAt(10); Check(form.Settings.Language == "zh" && form.Words[3].AccessibleName == "檢查更新", "switch on main");
                PreviewCapture.Pose(form, shots.Find(s => s.Name == "add"));
                foreach (Control c in form.Controls) if (c is TextBox) ((TextBox)c).Text = "SkyUI";
                form.Words[2].ClickAt(10);
                Check(form.Settings.Language == "en" && form.ActiveControl is TextBox && ((TextBox)form.ActiveControl).Text == "SkyUI", "switch on add preserves field"); } }
        // Every page and state: named elements inside the window, no two on top of each other, contrast at least 4.5 to 1.
        private static void TestPages() {
            var time = Stopwatch.StartNew(); using (var form = new LauncherForm(ServiceOptions.AppRoot, new Runner(ServiceOptions.AppRoot), false, new LauncherSettings())) Console.Write("picture after " + time.ElapsedMilliseconds + " ms, ");
            time.Restart(); Print.Warm(); Console.Write("fonts " + time.ElapsedMilliseconds + " ms, "); time.Restart(); using (LauncherForm form = PreviewCapture.Form("zh", 1)) Console.WriteLine("then a page " + time.ElapsedMilliseconds + " ms");
            using (Icon small = Scene.Icon(16)) using (Icon large = Scene.Icon(32)) Check(small.Width == 16 && large.Width == 32, "icon sizes");
            foreach (string lang in new[] { "zh", "en" }) using (LauncherForm form = PreviewCapture.Form(lang, 1)) { List<PreviewCapture.Shot> samples = PreviewCapture.Shots(lang), rest = Sentences(lang); foreach (PreviewCapture.Shot shot in samples) {
                PreviewCapture.Pose(form, shot); string at = shot.Name + " " + lang + ": "; var inside = new Rectangle(Point.Empty, form.ClientSize);
                using (var bitmap = new Bitmap(form.Width, form.Height)) { form.DrawToBitmap(bitmap, inside); double[] shown = Light(bitmap), picture = Light(form.Scene.Picture);
                    foreach (Word w in form.Words) {
                        Check(inside.Contains(w.Bounds) && w.AccessibleRole != AccessibleRole.Default, at + "outside or without a role: " + w.AccessibleName); Check(w.AccessibleName.Length > 0 || w.Place.Height < 5 || w.TabStop == false, at + "no name");
                        foreach (Word o in form.Words) if (o != w && ((o.Place.X >= 640 && w.Place.X >= 640) || (o.Place.Y >= 680 && w.Place.Y >= 680))) { Rectangle both = Rectangle.Intersect(o.Bounds, w.Bounds); Check(both.Width < 3 || both.Height < 12, at + w.AccessibleName + " covers " + o.AccessibleName); }
                        if (w.AccessibleName.Length > 0 && w.AccessibleName != "…") Contrast(shown, picture, form.Width, w, at); } }
                Check(form.Fits && form.FootFits, at + "too much text: " + form.Ring.Sentence); Check(form.ActiveControl != null, at + "no focus"); }
                PreviewCapture.Pose(form, samples[0]); using (var bitmap = new Bitmap(form.Width, form.Height)) using (Graphics g = Print.Prepare(Graphics.FromImage(bitmap))) foreach (PreviewCapture.Shot shot in rest) {
                    form.Runner.Said = shot.Said; shot.Said.Note = shot.Note; form.Sync(true); foreach (Word w in form.Words.GetRange(0, 2)) w.Paints(g, false); Check(form.Fits && form.FootFits, shot.Name + " " + lang + ": too much text: " + form.Ring.Sentence); } } }
        // In a repository: every sentence `due` and the first installation can say, and every warning.
        private static List<PreviewCapture.Shot> Sentences(string lang) {
            var all = new List<PreviewCapture.Shot>(); string file = Path.Combine(Environment.CurrentDirectory, "config", "ready-messages.json"); if (!File.Exists(file)) return all;
            var text = JsonStore.Read(file); if (lang == "en") text = (Dictionary<string, object>)text["en"];
            foreach (var row in (Dictionary<string, object>)text["due"]) all.Add(new PreviewCapture.Shot { Name = row.Key, Said = new Report(row.Key, Regex.Replace((string)row.Value, @"\{\w*\}", "128")) });
            foreach (string part in new[] { "first_run", "steps", "saves", "ai" }) foreach (var row in (Dictionary<string, object>)text[part]) { string say = Regex.Replace(Convert.ToString(row.Value), @"\{\w*\}", "128").Trim(); if (!(row.Value is string) || row.Key.StartsWith("page_") || !Regex.IsMatch(say, @"[。.]$")) continue;
                bool note = part == "saves" || part == "ai"; all.Add(new PreviewCapture.Shot { Name = row.Key, Said = new Report(note ? "READY" : "FIRST_FAILED", say), Note = note ? say : "" }); }
            return all; }
        private static readonly double[] Linear = Array.ConvertAll(new byte[256], b => 0.0);
        // Luminance of every pixel, row by row.
        private static double[] Light(Bitmap picture) {
            for (int i = 0; i < 256; i++) { double x = i / 255.0; Linear[i] = x <= .03928 ? x / 12.92 : Math.Pow((x + .055) / 1.055, 2.4); }
            var data = picture.LockBits(new Rectangle(Point.Empty, picture.Size), System.Drawing.Imaging.ImageLockMode.ReadOnly, System.Drawing.Imaging.PixelFormat.Format32bppRgb); var raw = new byte[data.Stride * data.Height];
            Marshal.Copy(data.Scan0, raw, 0, raw.Length); picture.UnlockBits(data); var light = new double[raw.Length / 4];
            for (int i = 0; i < light.Length; i++) light[i] = .0722 * Linear[raw[4 * i]] + .7152 * Linear[raw[4 * i + 1]] + .2126 * Linear[raw[4 * i + 2]];
            return light; }
        // In every 24 x 12 tile that holds light text: the strongest text pixel against the mean of the picture behind the tile.
        private static void Contrast(double[] shown, double[] picture, int width, Word w, string at) {
            double worst = 99; int tiles = 0;
            for (int x = w.Left; x + 24 <= w.Right; x += 24) for (int y = w.Top; y + 12 <= w.Bottom; y += 12) {
                double best = 0, behind = 0; int marked = 0;
                for (int i = 0; i < 24; i++) for (int j = -6; j < 18; j++) { if (y + j < w.Top || y + j >= w.Bottom) continue; int p = (y + j) * width + x + i; bool text = shown[p] - picture[p] > .08; if (text) best = Math.Max(best, shown[p]); if (j < 0 || j > 11) continue; behind += picture[p]; if (text) marked++; } // a tile may cut a letter
                if (marked < 14) continue; tiles++; worst = Math.Min(worst, (best + .05) / (behind / 288 + .05)); }
            Check(tiles > 0 && worst >= 4.5, at + "contrast " + worst.ToString("0.0") + " of " + w.AccessibleName); }
    }
}
