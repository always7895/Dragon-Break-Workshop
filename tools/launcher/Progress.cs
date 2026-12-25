using System; using System.Collections.Generic; using System.Globalization; using System.IO; using System.Text.RegularExpressions;
namespace DragonBreak {
    // How far a go is, read from its own log lines. Percent never goes back.
    internal sealed class RunProgress {
        // What stopped a run: the marker in the log, then what the owner can do about it.
        private static readonly string[][] Reasons = {
            new[]{"MO2_ALREADY_RUNNING|ModOrganizer\\.exe is already running","請先關閉 Mod Organizer 2。","Mod Organizer 2 is open. Close it."},
            new[]{"SKYRIM_ALREADY_RUNNING","遊戲還開著，請先結束遊戲。","The game is still running. Quit it first."},
            new[]{"game launch refused|GPU_BUSY|GPU_LEASE_REFUSED|cannot read VRAM","顯示卡或記憶體不足，正被其他程式占用。","Another program is using the graphics card or memory."},
            new[]{"host lock busy|another go is running","另一個安裝或測試還在執行。","Another install or test is still running."},
            new[]{"manually clicked Nexus downloads|did not arrive within","還有檔案沒下載，請開啟下載頁點擊。","Some downloads are missing. Open the download page."},
            new[]{"No space left on device|WinError 112|Not enough disk space|磁碟空間不足","磁碟空間不足。","The disk is full."},
            new[]{"GAME_NOT_LAUNCHED","遊戲沒有啟動。","The game did not start."} };
        // Marker, regular percent, words. `[timing] x` closes step x of run_go in modops.py.
        private static readonly string[][] Phases = {
            new[]{@"\[(?:build|plan|lean|save-check)\]","1","正在規劃","Planning"}, new[]{@"\[timing\] decide ","10","正在安裝","Installing"},
            new[]{@"\[timing\] install ","20","正在排列模組","Ordering the mods"}, new[]{@"\[timing\] sort ","24","正在檢查貼圖","Checking textures"},
            new[]{@"\[timing\] texture_qa ","28","正在產生動作與外觀","Building animations and bodies"}, new[]{@"\[timing\] generate ","34","正在修補衝突","Patching conflicts"},
            new[]{@"\[timing\] conflict_patch ","38","正在第一次開啟遊戲","Opening the game once"}, new[]{@"\[timing\] first_start ","39","正在產生草地","Building grass"}, new[]{@"\[timing\] grass ","44","正在產生遠景","Building distant terrain"},
            new[]{@"\[timing\] lod_patch ","57","正在翻譯","Translating"}, new[]{@"\[timing\] cht_fill ","62","正在修復臉部","Repairing faces"},
            new[]{@"\[timing\] face_forward ","66","正在檢查檔案","Checking files"}, new[]{@"\[timing\] final_scan ","70","正在等顯示卡空出來","Waiting for the graphics card"},
            new[]{@"\[timing\] gpu_wait ","72","正在遊戲裡測試","Testing in the game"}, new[]{@"\[timing\] game ","86","正在測試畫質","Testing the graphics"},
            new[]{@"\[timing\] quality ","93","正在測試新遊戲","Testing a new game"}, new[]{@"\[timing\] new_game ","98","正在收尾","Finishing"} };
        private static readonly Regex Page = new Regex(@"^\[(?:acquire\] opening|bootstrap\] Owner download required:) (.+?\.html)\b", RegexOptions.IgnoreCase),
            Count = new Regex(@"^\[plan\]\s+(\d+)\s+selected catalogue entries"), Installed = new Regex(@"^\[install\]\s+(?:existing\s+(.+?)\s*$|(.+?):\s+SHA256\s+[0-9a-fA-F]{8,})"),
            Found = new Regex(@"^\[acquire\] identified (\d+)/(\d+) Nexus archives by MD5"), Part = new Regex(@"(\d{1,3})%"), Chinese = new Regex("[\u4e00-\u9fff]"),
            Stopped = new Regex(@"^\[go\] (?:停在|stopped at)[「“ ](.+?)[」”]?[：:] ?(.+?)[。.]?(?:已完成的部分都保留.*| ?What is done is kept.*)?$"), Cost = new Regex(@"\d GB.*(?:點|清單|click|list)|(?:點|click).*\d GB|點擊約 \d", RegexOptions.IgnoreCase);
        private static readonly Regex[] Marks = Array.ConvertAll(Phases, p => new Regex("^" + p[0]));
        private readonly HashSet<string> names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private int fresh; private DateTime firstFresh; private float best; private string[] reason, phase;
        internal int Planned, Missing; // Missing: files that wait for a click on the download page
        internal bool Failed; internal string DownloadPage;
        internal string Ahead = ""; private string told = "", english = ""; // what a first installation will take; the last sentence the tools wrote for the owner
        internal string Told(string lang) { return lang == "en" ? english : told; }
        private void Tell(string text, bool isEnglish = false) {
            string[] both = text.Split(new[] { " / " }, StringSplitOptions.None);
            bool enOnly = both.Length == 1 && (isEnglish || Regex.IsMatch(text, @"^[A-Za-z]{2,}\s+[A-Za-z]") && !Regex.IsMatch(text, "[，。；：「」]"));
            told = both.Length > 1 || !enOnly && Chinese.IsMatch(both[0]) ? both[0] : "";
            english = both.Length > 1 ? both[both.Length - 1] : (enOnly || !Chinese.IsMatch(text) ? text : "");
        } // some lines carry both languages
        internal bool Asks { get { return Missing > 0 || !Started && Regex.IsMatch(told + english, "請|please|press|choose|sign in|install it|turn it", RegexOptions.IgnoreCase); } } // waits for the owner
        internal Func<DateTime> Clock = () => DateTime.UtcNow;
        internal int InstalledCount { get { return names.Count; } }
        internal bool Started { get { return phase != null; } }
        internal bool Installing { get { return phase == Phases[1] && Planned > 0 && names.Count > 0; } }
        internal string Phase(string lang) { return phase == null ? "" : phase[lang == "en" ? 3 : 2]; }
        internal string Reason(string lang) { return reason != null ? reason[lang == "en" ? 2 : 1] : Told(lang); }
        internal float Percent { get {
            if (phase == null) { Match m = Part.Match(told + english); return m.Success ? Math.Min(100, Int32.Parse(m.Groups[1].Value)) : 0; }
            // A first installation is nearly all installing; a later run is nearly all testing.
            bool first = fresh * 2 > names.Count; float at = Single.Parse(phase[1], CultureInfo.InvariantCulture);
            if (Installing) at += (first ? 78 : 10) * Math.Min(1f, names.Count / (float)Planned);
            else if (first && at >= 20) at = 88 + (at - 20) * .15f;
            return best = Math.Max(best, Math.Min(99, at)); } }
        // Minutes left of the installation, once enough files were really installed to tell; else 0.
        internal int MinutesLeft { get {
            double minutes = (Clock() - firstFresh).TotalMinutes;
            return !Installing || fresh < 20 || minutes < 1 ? 0 : Math.Max(1, (int)Math.Round((Planned - names.Count) * minutes / fresh)); } }
        internal void Feed(string line) {
            line = line.TrimStart('\uFEFF'); Match m; bool bootstrap = line.StartsWith("[bootstrap] ", StringComparison.Ordinal);
            for (int i = Array.IndexOf(Phases, phase) + 1; i < Phases.Length; i++) if (Marks[i].IsMatch(line) && (phase == null || phase[0] != Phases[i][0])) {
                if (phase != null) best = Percent; // the share of a preparing download does not count
                phase = Phases[i]; Tell(""); if (i > 1) Missing = 0; break; }
            // A new PC tests a small list first and grows afterwards: the next go in the same log starts the ring again.
            if (line.StartsWith("[timing] preconditions ", StringComparison.Ordinal) && phase != Phases[0]) { phase = Phases[0]; best = Planned = fresh = Missing = 0; names.Clear(); }
            if ((m = Count.Match(line)).Success) Planned = Int32.Parse(m.Groups[1].Value);
            if ((m = Installed.Match(line)).Success && names.Add(m.Groups[1].Value + m.Groups[2].Value) && m.Groups[2].Length > 0 && fresh++ == 0) firstFresh = Clock();
            if ((m = Found.Match(line)).Success) Missing = Math.Max(0, Int32.Parse(m.Groups[2].Value) - Int32.Parse(m.Groups[1].Value));
            if ((m = Page.Match(line)).Success) { DownloadPage = m.Groups[1].Value; Missing = Math.Max(1, Missing); }
            else if (line.StartsWith("[acquire] DEFERRED ", StringComparison.Ordinal) || bootstrap && line.Contains("Skyrim 1.7.104")) Missing = 0;
            foreach (string[] known in Reasons) if (Regex.IsMatch(line, known[0])) reason = known;
            bool error = line.StartsWith("ERROR:", StringComparison.OrdinalIgnoreCase);
            if ((error || bootstrap || line.StartsWith("[launcher] ", StringComparison.Ordinal)) && (error || Chinese.IsMatch(line) || bootstrap && !line.Contains("Owner download required"))) Tell(line.Substring(line.IndexOf(' ') + 1).Replace("（waiting for the files）", ""));
            if ((m = Stopped.Match(line)).Success && (Chinese.IsMatch(m.Groups[2].Value) || line.StartsWith("[go] stopped", StringComparison.Ordinal))) Tell(m.Groups[2].Value, line.StartsWith("[go] stopped", StringComparison.Ordinal));
            if (bootstrap && !Part.IsMatch(line) && Cost.IsMatch(line)) Ahead = line.Substring(12);
            if (error || line.StartsWith("[go] failure", StringComparison.OrdinalIgnoreCase)) Failed = true; }
    }
    // What the workshop knows about the installed list without asking Python.
    internal sealed class Facts {
        internal bool Installed; internal int Mods; internal DateTime? Tested, Saved; internal string Snapshot, Removed; internal int Waiting; // updates that wait for a new game
        internal static Facts Read(LauncherSettings s) {
            var f = new Facts(); string profile = Path.Combine(s.Mo2Root, "profiles", s.Service.Profile), done = Path.Combine(profile, "modops-done.json"), added = Path.Combine(profile, "modops-add.json");
            try {
                f.Installed = File.Exists(Path.Combine(profile, "plugins.txt"));
                if (f.Installed) foreach (string line in File.ReadLines(Path.Combine(profile, "modlist.txt")))
                    if (line.StartsWith("+", StringComparison.Ordinal) && !line.EndsWith("_separator", StringComparison.Ordinal)) f.Mods++;
                if (File.Exists(done)) f.Tested = File.GetLastWriteTime(done);
                // The newest state from before a go: later snapshots of the same go hold only a few files.
                string folder = s.BackupDir.Length > 0 ? s.BackupDir : Path.Combine(Path.GetDirectoryName(s.Mo2Root.TrimEnd('\\', '/')) ?? "", "ModOps-Backups"); // modops.py's default
                string[] all = Directory.Exists(folder) ? Directory.GetDirectories(folder, "snapshot-2*") : new string[0]; Array.Sort(all, StringComparer.Ordinal); Array.Reverse(all);
                Predicate<string> whole = p => File.Exists(Path.Combine(p, "manifest.json")), before = p => whole(p) && Regex.IsMatch(File.ReadAllText(Path.Combine(p, "manifest.json")), "\"root\":\\s*\"game\"");
                f.Snapshot = Array.Find(all, before) ?? Array.Find(all, whole); DateTime at;
                if (f.Snapshot != null && DateTime.TryParseExact(Path.GetFileName(f.Snapshot).Substring(9, 15), "yyyyMMddTHHmmss", CultureInfo.InvariantCulture, DateTimeStyles.AssumeUniversal, out at)) f.Saved = at;
                object raw; if (JsonStore.Read(Path.Combine(profile, "modops-saves.json")).TryGetValue("waiting", out raw) && raw is Dictionary<string, object>) f.Waiting = ((Dictionary<string, object>)raw).Count;
                if (File.Exists(added) && DateTime.Now - File.GetLastWriteTime(added) < TimeSpan.FromDays(1) && JsonStore.Read(added).TryGetValue("removed", out raw)) {
                    var rows = raw as object[]; if (rows != null && rows.Length > 0) { var last = (Dictionary<string, object>)rows[rows.Length - 1]; object msg; f.Removed = Convert.ToString(s.Language == "en" && last.TryGetValue("en", out msg) ? msg : last["zh"]); } }
            } catch (Exception) { } // a file in use or damaged: `due` tells what is wrong, this is only decoration
            return f; }
        // The report of the last run, or the log of a run that wrote none.
        internal static string Newest(LauncherSettings s) {
            string report = Path.Combine(s.Mo2Root, "profiles", s.Service.Profile, "modops-report.txt"); string[] logs = Directory.GetFiles(Directory.CreateDirectory(s.Service.Queue).FullName, "run-*.log"); Array.Sort(logs, StringComparer.Ordinal);
            string log = logs.Length == 0 ? null : logs[logs.Length - 1]; return File.Exists(report) && (log == null || File.GetLastWriteTimeUtc(report) >= File.GetCreationTimeUtc(log)) ? report : log ?? s.Service.Queue; }
    }
    // The three lines inside the ring, how much of it is lit, and the first word of the menu.
    internal sealed class Ring {
        internal string Head = "", Sub = "", Small = "", Action = "start"; internal bool Big; internal float Lit;
        internal string Sentence { get { return String.Join(" ", Array.FindAll(new[] { Head.Replace("{", "").Replace("}", ""), Sub, Small }, s => s.Length > 0)); } }
        internal bool Warns; // the small line is something the owner must know
        internal static Func<bool> OnDesktop = () => File.Exists(Mo2Link.Link), OnBattery = () => System.Windows.Forms.SystemInformation.PowerStatus.PowerLineStatus == System.Windows.Forms.PowerLineStatus.Offline;
        // A sentence of the tools: its first clause is the headline.
        private Ring Split(string text) {
            text = text.Trim(); Match m = Regex.Match(text, @"^(.{2,16}?)[，；：。]\s*(.+)$"); if (!m.Success) m = Regex.Match(text, @"^([^\u4e00-\u9fff]{2,44}?)[.;:] (.+)$");
            if (m.Success) { Head = m.Groups[1].Value; Sub = Plain(m.Groups[2].Value); } else if (text.Length <= 16) Head = Plain(text); else Sub = Plain(text);
            return this; }
        private static string Plain(string text) { return text.IndexOf('。') == text.Length - 1 ? text.TrimEnd('。') : text; } // one sentence needs no full stop
        internal static string When(DateTime at, string lang) {
            int days = (DateTime.Today - at.Date).Days; string time = at.ToString("HH:mm", CultureInfo.InvariantCulture);
            return (days == 0 ? L.Get("today", lang) : days == 1 ? L.Get("yesterday", lang) : lang == "en" ? at.ToString("d MMM", CultureInfo.InvariantCulture) : at.Month + " 月 " + at.Day + " 日") + " " + time; }
        private static string Number(int n) { return n.ToString("N0", CultureInfo.InvariantCulture); }
        private static string Since(ToolRun run, string lang) { return String.Format(L.Get("since", lang), Math.Max(1, (int)run.Clock.Elapsed.TotalMinutes)); }
        private static Ring Clicks(string number, string lang) {
            return new Ring { Head = String.Format(L.Get(number == "1" ? "click" : "clicks", lang), number), Sub = L.Get("clickSub", lang), Small = L.Get("clickSmall", lang), Action = "page" }; }
        internal static Ring Of(ToolRun run, Report said, Facts facts, string lang) {
            bool running = run != null && !run.Ended;
            if (running && run.Stages.Missing > 0) { RunProgress pm = run.Stages; Ring wait = Clicks(pm.Missing.ToString(), lang); wait.Lit = pm.Started ? pm.Percent : 0; if (pm.Ahead.Length > 0) wait.Sub = Plain(pm.Ahead); return wait; }
            if (running && run.Tool != null) return new Ring { Head = L.Get(run.Tool, lang), Sub = L.Get(run.Tool + "Sub", lang), Small = Since(run, lang), Action = run.Tool == "restore" ? "" : "stop" };
            if (running) {
                RunProgress p = run.Stages; float percent = p.Percent;
                if (p.Missing > 0) { Ring wait = Clicks(p.Missing.ToString(), lang); wait.Lit = p.Started ? percent : 0; if (p.Ahead.Length > 0) wait.Sub = Plain(p.Ahead); return wait; }
                if (!p.Started && percent == 0) { Ring first = new Ring { Head = L.Get("prepare", lang), Action = "stop" };
                    first.Sub = Plain(p.Told(lang)); first.Small = Since(run, lang); return first; }
                var ring = new Ring { Head = Math.Round(percent) + "%", Big = true, Lit = percent, Sub = p.Phase(lang), Small = Since(run, lang), Action = "stop" };
                if (!p.Started) { Match m = Regex.Match(p.Told(lang), @"^(.+?)[：:] ?\d+%[。.]? ?(.*?)[。.]?$"); ring.Sub = m.Groups[1].Value; ring.Small = m.Groups[2].Value; }
                else if (p.Installing) ring.Small = Number(p.InstalledCount) + " / " + Number(p.Planned) + (p.MinutesLeft > 0 ? "・" + String.Format(L.Get("left", lang), p.MinutesLeft) : "");
                return ring; }
            if (run != null && run.At > said.At) {
                if (run.Stopped) return new Ring { Head = L.Get(run.Tool == null ? "stopped" : "cancelled", lang), Sub = L.Get("stoppedSub", lang), Small = L.Get("stoppedSmall", lang), Action = "now" };
                if (!run.Succeeded) return new Ring { Head = L.Get("failed", lang), Sub = Plain(run.Stages.Reason(lang).Length > 0 ? run.Stages.Reason(lang) : L.Get("noReason", lang)),
                    Small = (run.Stages.Started ? (lang == "en" ? "while " + run.Stages.Phase(lang).ToLowerInvariant() : run.Stages.Phase(lang).Replace("正在", "停在")) + "・" : "") + When(run.At.ToLocalTime(), lang), Action = "retry" };
                return new Ring { Head = L.Get(run.Tool == "restore" ? "restored" : "finished", lang), Sub = L.Get(run.Tool == "restore" ? "stoppedSub" : "finishedSub", lang), Action = run.Tool == "restore" ? "now" : "" }; }
            string history = facts.Mods == 0 ? "" : String.Format(L.Get("mods", lang), Number(facts.Mods));
            if (said.Reason == "FIRST_FAILED") return new Ring { Head = L.Get("failed", lang), Sub = Plain(said.Zh), Small = When(said.At.ToLocalTime(), lang), Action = "retry" };
            if (said.Reason == "READY") return new Ring { Head = L.Get("play", lang), Sub = L.Get(OnDesktop() ? "playDesk" : "playSub", lang), Action = "update", Warns = said.Note.Length > 0,
                Small = said.Note.Length > 0 ? Plain(said.Note) : history + (history.Length > 0 && facts.Tested != null ? "・" : "") + (facts.Tested == null ? "" : String.Format(L.Get("passed", lang), When(facts.Tested.Value, lang))) };
            if (said.Reason == "PLAYED") return new Ring { Head = L.Get("play", lang), Sub = Plain(said.Zh), Small = history, Action = "update" };
            if (said.Reason == "BACKUP_FAILED") return new Ring { Head = L.Get("failed", lang), Sub = Plain(said.Zh), Small = history, Action = "retry", Warns = true };
            if (said.Reason == "NOT_INSTALLED" || said.Reason.Length == 0 && !facts.Installed) return new Ring { Head = L.Get("fresh", lang), Sub = L.Get("freshSub", lang), Small = L.Get("freshSmall", lang) };
            if (said.Reason.Length == 0) return new Ring { Head = L.Get("look", lang), Sub = L.Get("lookSub", lang), Small = history };
            if (said.Reason == "NEXUS_DOWNLOADS") { string number = Regex.Match(said.Zh, @"\d+").Value; return Clicks(number.Length > 0 ? number : "1", lang); }
            // Work is due and waits. On mains power the service keeps the PC awake for it; on battery the owner starts it.
            bool held = Runner.Holds(said.Reason);
            return new Ring { Small = held && OnBattery() ? L.Get("battery", lang) : history, Action = said.Reason == "MO2_OPEN" || said.Reason == "GAME_RUNNING" ? "update" : !held && Regex.IsMatch(said.Reason, "^(TRIES_USED|CHECK_ERROR|DBW_.*)$") ? "retry" : "now" }.Split(said.Zh); }
    }
}
