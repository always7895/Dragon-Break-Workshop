using System; using System.Collections.Generic; using System.ComponentModel; using System.Diagnostics; using System.Drawing;
using System.Drawing.Imaging; using System.IO; using System.Runtime.InteropServices; using System.Text.RegularExpressions;
using System.Web.Script.Serialization; using System.Windows.Forms;
namespace DragonBreak {
    // A kill-on-close job prevents an orphan Python process if the launcher crashes.
    internal sealed class OwnedJob : IDisposable {
        private readonly IntPtr handle;
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern IntPtr CreateJobObject(IntPtr security, string name);
        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool SetInformationJobObject(IntPtr job, int kind, IntPtr info, int length);
        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool CloseHandle(IntPtr handle);
        internal OwnedJob(Process process) {
            IntPtr job = CreateJobObject(IntPtr.Zero, null);
            if (job == IntPtr.Zero) throw new Win32Exception(Marshal.GetLastWin32Error());
            IntPtr limit = Marshal.AllocHGlobal(144); // JOBOBJECT_EXTENDED_LIMIT_INFORMATION on x64
            try { for (int offset = 0; offset < 144; offset += 4) Marshal.WriteInt32(limit, offset, 0);
                Marshal.WriteInt32(limit, 16, 0x2800); // KILL_ON_JOB_CLOSE | BREAKAWAY_OK (MO2)
                if (!SetInformationJobObject(job, 9, limit, 144) ||
                    !AssignProcessToJobObject(job, process.Handle))
                    throw new Win32Exception(Marshal.GetLastWin32Error()); handle = job; }
            catch { CloseHandle(job); throw; } finally { Marshal.FreeHGlobal(limit); } }
        public void Dispose() { CloseHandle(handle); } }
    // The answer of `modops.py add`: does this mod fit?
    internal sealed class Verdict {
        internal string Kind = "", Title = "", Token, Text = ""; internal string[] Lines = new string[0];
        internal bool Failed, Busy; private int? size, minutes;
        internal static Verdict Problem(string head, string line) { return new Verdict { Text = head, Lines = new[] { line } }; }
        private static object Value(Dictionary<string, object> data, string key) { object raw; return data.TryGetValue(key, out raw) ? raw : null; }
        internal static Verdict Parse(string output) {
            string[] rows = output.Trim().Split('\n'); var data = (Dictionary<string, object>)new JavaScriptSerializer().DeserializeObject(rows[rows.Length - 1]);
            var v = new Verdict { Kind = Convert.ToString(Value(data, "kind")), Title = Convert.ToString(Value(data, "title")), Text = Convert.ToString(Value(data, "verdict")), Token = Value(data, "token") as string };
            v.Lines = Array.ConvertAll(Value(data, "zh") as object[] ?? new object[0], Convert.ToString);
            v.size = Value(data, "disk_mb") as int?; v.minutes = Value(data, "minutes") as int?; return v; }
        internal string Cost(string lang) {
            var parts = new List<string>(); if (size != null) parts.Add(String.Format(L.Get("addSize", lang), size >= 1024 ? (size.Value / 1024.0).ToString("0.0") + " GB" : size + " MB"));
            if (minutes != null) parts.Add(String.Format(L.Get("addTime", lang), minutes)); return String.Join("・", parts.ToArray()); }
    }
    // The questions the window asks modops.py; always from a pool thread.
    internal static class Python {
        internal static string Models(string root) {
            int code; string error, output = PythonRun.Capture(PythonRun.Command(root, "tools/modops.py models --json"), 60000, out code, out error);
            var data = code == 0 ? new JavaScriptSerializer().DeserializeObject(output) as Dictionary<string, object> : null;
            return data != null && data.ContainsKey("zh") ? output : null; }
        // The line at the lower left, from that JSON.
        internal static string Line(string json, string lang) {
            try { var data = (Dictionary<string, object>)new JavaScriptSerializer().DeserializeObject(json);
                if (lang != "en") return Convert.ToString(data["zh"]);
                var names = new List<string>(); int local = 0; object rows;
                if (data.TryGetValue("ready", out rows)) foreach (Dictionary<string, object> row in (object[])rows) if (Convert.ToString(row["kind"]) == "local") local++; else names.Add(Convert.ToString(row["zh"]).Replace("（付費 API）", " (paid API)"));
                if (local > 0) names.Add(String.Format(L.Get("aiLocal", lang), local));
                return names.Count == 0 ? L.Get("aiNone", lang) : L.Get("aiSome", lang) + String.Join(", ", names.ToArray());
            } catch (Exception) { return ""; } }
        internal static Verdict Add(string root, LauncherSettings s, string what, bool replace = false) {
            int code; string error;
            string sizeArg = s.Mods > 0 ? " --size " + s.Mods : "";
            string replaceArg = replace ? " --replace" : "";
            string args = "-u tools/modops.py add --json --profile " + PythonRun.Quote(s.Service.Profile) + " --mo2 "
                + PythonRun.Quote(s.Mo2Root) + sizeArg + replaceArg + " " + what;
            var psi = PythonRun.Command(root, args);
            psi.EnvironmentVariables["MODOPS_LANG"] = s.Language;
            string output = PythonRun.Capture(psi, 600000, out code, out error);
            if (code == 3) return new Verdict { Busy = true }; // the host lock belongs to a run
            try { return code == 0 ? Verdict.Parse(output) : new Verdict { Failed = true }; } catch (Exception) { return new Verdict { Failed = true }; } }
    }
    // Opens the click page the current run waits on, else the newest one, in the owner's browser.
    internal static class DownloadPage {
        internal static bool Open(string root, string wanted) {
            string ignored = null; // an unreadable file only costs the custom folder and browser
            var local = JsonStore.ReadOrDefault(Path.Combine(root, "config", "local-settings.json"), ref ignored);
            var settings = LauncherSettings.Load(root, LauncherSettings.UserFile); object raw;
            string folder = local.TryGetValue("downloads_dir", out raw) && !String.IsNullOrWhiteSpace(raw as string) ?
                (string)raw : Path.Combine(settings.Mo2Root, "downloads");
            string page = Array.Find(new[] { wanted, Path.Combine(folder, "modops-nexus-click.html"),
                                             Path.Combine(folder, "modops-bootstrap-downloads.html") }, File.Exists);
            if (page == null) return false;
            string exe = Environment.GetEnvironmentVariable("MODOPS_BROWSER");
            if (String.IsNullOrWhiteSpace(exe) && local.TryGetValue("browser", out raw)) exe = raw as string;
            if (!String.IsNullOrWhiteSpace(exe) && Regex.IsMatch(exe, @"^([A-Za-z]:\\|\\\\).+\.exe$", RegexOptions.IgnoreCase) && File.Exists(exe)) { try {
                Process.Start(new ProcessStartInfo(exe, "\"" + new Uri(page).AbsoluteUri + "\"") { UseShellExecute = false }); return true; } catch (Exception) { } }
            Process.Start(new ProcessStartInfo(page) { UseShellExecute = true }); return true; }
    }
    // Every page and state as a picture, without a window: a form that is not top-level and has no
    // parent stays off screen, and is not clamped to a small service desktop.
    internal static class PreviewCapture {
        [DllImport("user32.dll")] private static extern bool SetWindowPos(IntPtr hwnd, IntPtr after, int x, int y, int width, int height, uint flags);
        internal sealed class Shot { internal string Name, Page = "main", Text = "", Row; internal ToolRun Run; internal Report Said = new Report("READY", "可以從 MO2 直接玩了。"); internal Verdict Verdict; internal bool Fresh; internal string Removed; internal int Waiting; internal string Note = ""; }
        private const string AiLine = "{\"zh\":\"AI：自動（Claude、Codex、本機 2 個）\",\"ready\":[{\"zh\":\"Claude\",\"kind\":\"harness\"},{\"zh\":\"Codex\",\"kind\":\"harness\"},{\"zh\":\"a\",\"kind\":\"local\"},{\"zh\":\"b\",\"kind\":\"local\"}]}";
        internal static ToolRun Run(int code, params string[] lines) {
            var run = new ToolRun(null, null); DateTime now = DateTime.UtcNow; run.Stages.Clock = () => now;
            foreach (string line in lines) if (line.StartsWith("+", StringComparison.Ordinal)) { int n = Int32.Parse(line.Substring(1)); for (int i = 0; i < n; i++) { run.Feed("[install] Mod " + i + ": SHA256 0123456789"); if (i == 0) now = now.AddMinutes(15.3); } } else run.Feed(line);
            if (code >= 0) run.Finish(code, c => { }); return run; }
        internal static List<Shot> Shots(string lang) {
            Func<string, string, string> say = (zh, en) => lang == "en" ? en : zh;
            string plan = "[plan] 2756 selected catalogue entries", install = "[timing] decide 1.0s"; var none = new Report("", "");
            var shots = new List<Shot> {
                new Shot { Name = "ready" }, new Shot { Name = "ready-note", Note = say("這次換掉了很多模組，舊存檔接不上，請開始新遊戲。", "Many mods were replaced and the old save no longer fits; please start a new game.") }, new Shot { Name = "run", Run = Run(-1, plan, install, "+1268") }, new Shot { Name = "click", Said = new Report("NEXUS_DOWNLOADS", say("還差 2 個 Nexus 下載，點這裡開啟下載頁。", "2 Nexus downloads are missing. Click here for the download page.")) },
                new Shot { Name = "fresh", Said = none, Fresh = true }, new Shot { Name = "prepare", Fresh = true, Said = none, Run = Run(-1, "[bootstrap] " + say("Steam 還沒有開始下載。如果 Steam 問安裝位置，請按「安裝」；如果出現購買頁，這個帳號要先擁有 Skyrim Special Edition。", "Steam has not started the download. If Steam asks where to install, press “Install”; if a store page appears, this account must first own Skyrim Special Edition.")) },
                new Shot { Name = "first", Fresh = true, Said = none, Run = Run(-1, say("[bootstrap] 第一步：基本清單，免費帳號要點擊約 15 個檔案，測試通過就能玩。之後會在背景逐步增加模組：全部約 902 次點擊、至少 43 GB；點多少就裝多少。", "[bootstrap] Step one: the basic list, about 15 clicks with a free account. You can play once it passes the test. Then it adds mods in the background: about 902 clicks and at least 43 GB in all; it installs whatever you clicked."), "[acquire] identified 0/902 Nexus archives by MD5") },
                new Shot { Name = "owner", Said = new Report("OWNER_ACTIVE", say("電腦使用中，閒置十分鐘後會自動繼續測試。", "The PC is in use. Testing continues after ten idle minutes.")) }, new Shot { Name = "steam", Fresh = true, Said = none, Run = Run(-1, "[bootstrap] " + say("Steam 正在下載 Skyrim：42%。可以離開，完成後會自動繼續。", "Steam is downloading Skyrim: 42%. You can leave; this continues when it is done.")) },
                new Shot { Name = "test", Run = Run(-1, plan, install, "+2756", "[timing] install 60.0s", "[timing] gpu_wait 1.0s") }, new Shot { Name = "stopped", Run = Run(0, plan) },
                new Shot { Name = "failed", Run = Run(1, plan, "[timing] texture_qa 1.0s", "ERROR: world MO2_ALREADY_RUNNING") },
                new Shot { Name = "first-failed", Fresh = true, Said = new Report("FIRST_FAILED", say("最適合的磁碟只剩 12 GB，至少需要 45 GB。清出空間後再按「再試一次」。（還沒有下載或更改任何東西。）", "The best drive has only 12 GB left; at least 45 GB is needed. Free some space and press “Try again”. (Nothing was downloaded or changed.)")) },
                new Shot { Name = "tries", Said = new Report("TRIES_USED", say("同樣的內容已試過兩次仍未通過，等內容有變動再測試；原因寫在完成報告裡。", "The same content failed twice. It is tested again when something changes; the report says why.")) }, new Shot { Name = "gpu", Said = new Report("GPU_BUSY", say("顯示卡記憶體被其他程式占用，釋出後會自動繼續測試。", "Another program uses the graphics memory. Testing continues when it is free.")), Removed = say("「Better Third Person Selection 0.7.4」已自動移除：遊戲測試時它造成錯誤。", "“Better Third Person Selection 0.7.4” was removed automatically: it caused an error during game testing.") },
                new Shot { Name = "add", Page = "add" }, new Shot { Name = "add-wait", Page = "add", Text = "Immersive Armors" },
                new Shot { Name = "add-fits", Page = "add", Text = "nexusmods.com/skyrimspecialedition/mods/64339", Verdict = Verdict.Parse(say("{\"kind\":\"fits\",\"verdict\":\"適合\",\"title\":\"\",\"zh\":[\"第三人稱時，準星更容易選到你看的東西。\",\"和現有鏡頭、鎖定模組不衝突，不取代任何檔案。\",\"大小 1 MB，現有存檔可以直接用。\"],\"token\":\"t\"}", "{\"kind\":\"fits\",\"verdict\":\"It fits\",\"title\":\"\",\"zh\":[\"In third person the crosshair selects what you look at.\",\"It gets along with your camera and lock-on mods and replaces no file.\",\"1 MB. Your save keeps working.\"],\"token\":\"t\"}")) },
                new Shot { Name = "add-long", Page = "add", Text = "https://www.nexusmods.com/skyrimspecialedition/mods/12345?tab=files", Verdict = Verdict.Parse(say("{\"kind\":\"replaces\",\"verdict\":\"適合，但會取代 Realistic Water Two - Resources 5.6.1\",\"title\":\"Water for ENB (Shades of Skyrim) - Community Shaders Edition 1.42\",\"replaces\":[\"Realistic Water Two - Resources 5.6.1\"],\"disk_mb\":2355,\"minutes\":25,\"zh\":[\"這是水面外觀模組：河流、湖泊和海面的顏色、透明度與波紋都會重做，瀑布與濺起的水花也會一起換新。\",\"會取代「Realistic Water Two - Resources 5.6.1」，另外 3 個只為它做的補丁也會停用。\",\"需要在 Nexus 網頁點 2 次下載；安裝後要重新產生遠景，約 25 分鐘。\",\"大小 2.3 GB，顯示卡記憶體多用約 300 MB，現有存檔可以直接用。\"],\"token\":\"t\"}", "{\"kind\":\"replaces\",\"verdict\":\"Fits, replaces Realistic Water Two - Resources 5.6.1\",\"title\":\"Water for ENB (Shades of Skyrim) - Community Shaders Edition 1.42\",\"replaces\":[\"Realistic Water Two - Resources 5.6.1\"],\"disk_mb\":2355,\"minutes\":25,\"zh\":[\"Redoes water visuals across rivers, lakes and sea, including waterfalls and splashes.\",\"Replaces Realistic Water Two - Resources 5.6.1 and disables 3 patches made only for it.\",\"2 clicks on Nexus; rebuilds distant terrain in about 25 min.\",\"2.3 GB on disk, about 300 MB more VRAM. Your save keeps working.\"],\"token\":\"t\"}")) },
                new Shot { Name = "add-no", Page = "add", Text = "SkyUI 5.2", Verdict = Verdict.Parse("{\"kind\":\"no\",\"verdict\":\"" + say("不適合：這是舊版 Skyrim 的模組", "Cannot check now: Nexus does not answer") + "\",\"title\":\"SkyUI 5.1\",\"zh\":[\"" + say("它是給 2011 年舊版 Skyrim 用的，特別版無法載入。\",\"特別版的同名模組你已經有了。", "Try again in a few minutes. Nothing was changed.") + "\"],\"token\":null}") } };
            shots.Find(s => s.Name == "stopped").Run.Stop();
            foreach (string row in new[] { "noteMods", "noteLanguage", "noteAuto", "noteRestore", "noteWaiting", "noteLog" }) shots.Add(new Shot { Name = "set" + (row == "noteMods" ? "" : "-" + row.Substring(4).ToLowerInvariant()), Page = "set", Row = row, Waiting = row == "noteWaiting" ? 12 : 0 });
            return shots; }
        internal static LauncherForm Form(string lang, float scale) {
            Print.Warm(); Ring.OnDesktop = () => true;
            var form = new LauncherForm(ServiceOptions.AppRoot, new Runner(ServiceOptions.AppRoot), false, new LauncherSettings { Language = lang }) { FormBorderStyle = FormBorderStyle.None, TopLevel = false, Visible = true, Ai = AiLine };
            int width = (int)(Scene.Width * scale), height = (int)(Scene.Height * scale);
            SetWindowPos(form.Handle, IntPtr.Zero, 0, 0, width, height, 0x0002 | 0x0004 | 0x0010);
            if (form.Width != width || form.Height != height) throw new InvalidOperationException("preview size " + form.Size);
            return form; }
        internal static void Pose(LauncherForm form, Shot shot) {
            form.Runner.Current = shot.Run; form.Runner.Said = shot.Said; shot.Said.Note = shot.Note; if (shot.Run != null) form.Runner.Said.At = DateTime.MinValue;
            form.Facts = new Facts { Installed = !shot.Fresh, Mods = shot.Fresh ? 0 : 2756, Tested = DateTime.Today.AddHours(20.24), Saved = DateTime.Today.AddHours(17.27), Snapshot = "x", Removed = shot.Removed, Waiting = shot.Waiting };
            var sizes = new SizeInventory(); sizes.Built.Add(1000); sizes.Counts[1000] = 1029; form.Preview(shot.Page, shot.Text, shot.Verdict, sizes, shot.Row); }
        internal static void Save(string folder, string only, string shotName = null) {
            Directory.CreateDirectory(folder);
            foreach (int dpi in new[] { 96, 144, 192 }) if (only == null || only == dpi.ToString()) foreach (string lang in new[] { "zh", "en" }) using (LauncherForm form = Form(lang, dpi / 96f)) foreach (Shot shot in Shots(lang)) if (shotName == null || shot.Name == shotName) {
                Pose(form, shot);
                using (var bitmap = new Bitmap(form.Width, form.Height)) { form.DrawToBitmap(bitmap, new Rectangle(Point.Empty, form.Size)); bitmap.Save(Path.Combine(folder, shot.Name + "-" + lang + "-" + dpi + ".png"), ImageFormat.Png); } } }
    }
}
