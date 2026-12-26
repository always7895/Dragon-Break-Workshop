using System; using System.Collections.Generic; using System.Drawing; using System.Drawing.Drawing2D; using System.IO;
using System.Runtime.InteropServices; using System.Threading; using System.Windows.Forms;
namespace DragonBreak {
    internal static class L {
        // Every word of the window: Traditional Chinese (Taiwan) / English. Empty Chinese: Python writes that sentence.
        private static readonly Dictionary<string, string[]> Values = new Dictionary<string, string[]> {
            {"name",new[]{"龍破工坊","Dragon Break Workshop"}}, {"start",new[]{"安裝並測試","Install and test"}}, {"stop",new[]{"停止","Stop"}},
            {"page",new[]{"開啟下載頁","Open download page"}}, {"retry",new[]{"再試一次","Try again"}}, {"update",new[]{"檢查更新","Check for updates"}},
            {"add",new[]{"加入模組","Add a mod"}}, {"set",new[]{"設定","Settings"}}, {"open",new[]{"開啟","Open"}}, {"exit",new[]{"結束","Exit"}},
            {"now",new[]{"現在開始","Start now"}}, {"battery",new[]{"正在用電池：插上電源，或現在開始","On battery: plug in, or start now"}}, {"sure",new[]{"確定停止？","Really stop?"}}, {"today",new[]{"今天","today"}}, {"yesterday",new[]{"昨天","yesterday"}},
            {"play",new[]{"可以玩了","Ready to play"}}, {"playDesk",new[]{"從桌面的 Mod Organizer 2 開啟","Open Mod Organizer 2 on the desktop"}}, {"playSub",new[]{"開啟 Mod Organizer 2，按「執行」","Open Mod Organizer 2 and press Run"}},
            {"mods",new[]{"{0} 個模組","{0} mods"}}, {"passed",new[]{"{0} 測試通過","tested {0}"}},
            {"fresh",new[]{"還沒安裝","Not installed yet"}}, {"freshSub",new[]{"按一下，其餘自動完成","One press does the rest"}}, {"freshSmall",new[]{"下載、安裝、翻譯、測試","Download, install, translate, test"}},
            {"look",new[]{"正在確認","Checking"}}, {"lookSub",new[]{"看看有沒有要做的事","Looking for something to do"}},
            {"prepare",new[]{"正在準備","Preparing"}}, {"since",new[]{"已進行 {0} 分鐘","{0} min so far"}}, {"left",new[]{"安裝還要約 {0} 分鐘","about {0} min to install"}},
            {"click",new[]{"還差 {{{0}}} 個下載","{{{0}}} download left"}}, {"clicks",new[]{"還差 {{{0}}} 個下載","{{{0}}} downloads left"}},
            {"clickSub",new[]{"在 Nexus 網頁各按一次下載","Click download on each Nexus page"}}, {"clickSmall",new[]{"抓到檔案後會自己繼續","It goes on when the files arrive"}},
            {"stopped",new[]{"已停止","Stopped"}}, {"cancelled",new[]{"已停止","Stopped"}}, {"stoppedSub",new[]{"按「現在開始」或重新登入 Windows 後才會繼續","Continues when you press Start now or sign in again"}}, {"stoppedSmall",new[]{"已完成的部分會保留","Finished work is kept"}},
            {"failed",new[]{"沒有完成","Not finished"}}, {"noReason",new[]{"原因請看：設定 → 執行報告","See Settings → Report"}},
            {"finished",new[]{"完成了","Finished"}}, {"finishedSub",new[]{"正在做最後確認","One last check"}}, {"restored",new[]{"已還原","Restored"}},
            {"restore",new[]{"正在還原","Restoring"}}, {"restoreSub",new[]{"模組與設定回到上一版","Mods and settings go back"}}, {"updateSub",new[]{"逐一比對模組的新版本","Comparing every mod"}}, {"tour",new[]{"正在巡迴檢查","World tour"}}, {"tourSub",new[]{"到遊戲各地看畫面有沒有問題","Looking at places all over the game"}},
            {"footRun",new[]{"可以關掉這個視窗，完成後會通知你","You can close this window. A message tells you when it is done."}},
            {"footFresh",new[]{"需要的程式都會自動準備好","Every program it needs is set up by itself"}}, {"noPage",new[]{"目前沒有要下載的檔案","There is nothing to download now"}},
            {"fault",new[]{"視窗顯示出了問題，執行中的工作不受影響","The window had a display error. A running job goes on."}}, {"notSaved",new[]{"設定沒有存下來，檔案正被其他程式使用","Not saved: another program uses the file"}},
            {"aiNone",new[]{"","AI: none found (optional)"}}, {"aiSome",new[]{"","AI automatic: "}}, {"aiLocal",new[]{"","{0} local"}},
            {"kPick",new[]{"選擇","Select"}}, {"kDo",new[]{"確定","Confirm"}}, {"kTurn",new[]{"更改","Change"}}, {"kBack",new[]{"返回","Back"}}, {"kAdd",new[]{"加入","Add"}}, {"kJudge",new[]{"判斷","Check"}},
            {"addAsk",new[]{"貼上連結、檔案或名稱","Paste a link, a file or a name"}}, {"addWho",new[]{"適不適合，由工坊判斷","The workshop decides if it fits"}},
            {"addWait",new[]{"正在判斷","Checking"}}, {"addWaitSmall",new[]{"比對你的模組清單，請稍等","Comparing it with your list"}}, {"addNow",new[]{"加入","Add"}}, {"addReplace",new[]{"取代並加入","Replace and add"}},
            {"addFoot",new[]{"加入後會自動安裝並測試；有問題會自己移除","It is installed and tested by itself, and removed if it causes trouble"}},
            {"addBusy",new[]{"現在無法判斷","Cannot check now"}}, {"addBusyText",new[]{"另一個安裝或測試還在執行，結束後再試一次。","Another install or test is running. Try again when it ends."}},
            {"addFail",new[]{"這次沒有判斷出來","No answer this time"}}, {"addFailText",new[]{"請確認連結或檔案正確，稍後再按一次 Enter。","Check the link or file, then press Enter again."}},
            {"addField",new[]{"模組的連結、檔案或名稱","Link, file or name of a mod"}}, {"addSize",new[]{"大小 {0}","{0}"}}, {"addTime",new[]{"約 {0} 分鐘","about {0} min"}},
            {"setSub",new[]{"平常不用改","Nothing here needs a change"}}, {"setSmall",new[]{"都會依這台電腦自動決定","Chosen automatically for this PC"}},
            {"rowMods",new[]{"模組數量","Number of mods"}}, {"rowLanguage",new[]{"語言","Language"}}, {"rowAuto",new[]{"自動執行","Automatic runs"}}, {"rowRestore",new[]{"還原上一版","Go back one version"}}, {"rowLog",new[]{"執行報告","Report"}},
            {"auto",new[]{"自動","Automatic"}}, {"on",new[]{"開","On"}}, {"off",new[]{"關","Off"}}, {"none",new[]{"沒有","None"}}, {"again",new[]{"再按一次確定","Press again"}}, {"this",new[]{"繁體中文","English"}},
            {"noteMods",new[]{"數量依顯示卡、記憶體和硬碟決定。改成別的數量，下次執行時生效。","The graphics card, memory and disk decide the number. A change counts from the next run."}},
            {"noteLess",new[]{"下次執行會停用約 {0} 個模組，存檔不會動。改回自動就保持現在的數量。","The next run switches off about {0} mods. Saves stay. Automatic keeps the present number."}},
            {"noteNew",new[]{"這個數量還沒有完整測試過，下次執行時生效。","This number has no complete test yet. It counts from the next run."}},
            {"noteLanguage",new[]{"視窗、遊戲文字、Mod Organizer 2 和報告一起改，下次執行時套用。","Window, game text, Mod Organizer 2 and reports. The next run applies it."}},
            {"noteAuto",new[]{"登入 Windows 後在背景待命，電腦閒置時安裝並測試。","Waits in the background after sign-in, then installs and tests while the PC is idle."}},
            {"noteRestore",new[]{"模組、清單和設定回到上次執行之前，並且留在那裡。存檔不會動。","Mods, list and settings go back to before the last run and stay there. Saves are not touched."}},
            {"rowWaiting",new[]{"套用等待中的更新","Apply waiting updates"}}, {"noteWaiting",new[]{"這些更新會動到正在玩的存檔。套用後請開始新遊戲。","These updates change the game you are playing. Start a new game afterwards."}},
            {"dbwSettings",new[]{"設定檔壞了，請修好 config/local-settings.json 再試一次。","Settings file is damaged. Repair config/local-settings.json, then try again."}}, {"dbwService",new[]{"無法自動執行，可能有另一個龍破工坊開著。","Automatic runs are off. Another copy of the workshop may be open."}},
            {"dbwDrive",new[]{"找不到 Mod Organizer 2 所在的磁碟機，接上後會自動繼續。","The drive with Mod Organizer 2 is missing. Work goes on when it is back."}}, {"dbwResume",new[]{"安裝被重新開機打斷，電腦閒置後會自動接著做。","A restart cut the installation. It goes on when the PC is idle."}}, {"dbwCheck",new[]{"暫時無法檢查，五分鐘後會再試。","Cannot check now. It tries again in five minutes."}},
            {"noteLog",new[]{"開啟最近一次執行的報告；那次沒有報告時，開啟它的執行紀錄。","Opens the report of the last run, or its log when that run wrote no report."}} };
        internal static string Get(string key, string lang) { string[] pair;
            return Values.TryGetValue(key, out pair) ? pair[lang == "en" ? 1 : 0] : key; }
        internal static IEnumerable<string> Keys { get { return Values.Keys; } } }
    // One word or line of the window: painted on the picture, but a real element for keyboard and screen reader.
    internal sealed class Word : Control {
        internal RectangleF Place { get; private set; } internal Action<Graphics, bool> Paints; internal Action Press; internal Action<int> Turn;
        internal string Note = ""; internal int Arrow; private bool over; // Arrow: where the left one was painted
        internal Word(string name, RectangleF place, Action<Graphics, bool> paints) {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint | ControlStyles.Opaque, true);
            SetStyle(ControlStyles.StandardDoubleClick | ControlStyles.Selectable, false);
            AccessibleName = name; Place = place; Paints = paints; TabStop = false; AccessibleRole = AccessibleRole.StaticText; }
        internal Word Does(Action press, Action<int> turn, bool tab) {
            Press = press; Turn = turn; TabStop = tab; SetStyle(ControlStyles.Selectable, true); Cursor = Cursors.Hand; AccessibleRole = AccessibleRole.PushButton; return this; }
        internal void Say(string name) { if (AccessibleName == name) return; AccessibleName = name; if (IsHandleCreated) AccessibilityNotifyClients(AccessibleEvents.NameChange, -1); }
        private bool Chosen { get { Form form = FindForm(); return Press != null && (over || form != null && form.ActiveControl == this); } }
        protected override void OnPaint(PaintEventArgs e) {
            var window = (LauncherForm)Parent;
            e.Graphics.DrawImage(window.Scene.Picture, ClientRectangle, Bounds, GraphicsUnit.Pixel);
            e.Graphics.TranslateTransform(-Left, -Top); Paints(Print.Prepare(e.Graphics), Chosen && Enabled); }
        protected override void OnMouseEnter(EventArgs e) { over = Enabled; if (TabStop && !(FindForm().ActiveControl is TextBox)) Focus(); Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { over = false; Invalidate(); base.OnMouseLeave(e); }
        protected override void OnGotFocus(EventArgs e) { base.OnGotFocus(e); Invalidate(); }
        protected override void OnLostFocus(EventArgs e) { base.OnLostFocus(e); Invalidate(); }
        protected override void OnMouseClick(MouseEventArgs e) { base.OnMouseClick(e); if (e.Button != MouseButtons.Left || Press == null) return;
            ClickAt(e.X); }
        internal void ClickAt(int x) { // only the arrows turn a value
            if (Turn == null) Press(); else if (x > Width - Height / 3) Turn(1); else if (Math.Abs(x - Arrow) < Height / 3) Turn(-1); }
        protected override AccessibleObject CreateAccessibilityInstance() { return new Access(this); }
        private sealed class Access : ControlAccessibleObject {
            private readonly Word word; internal Access(Word owner) : base(owner) { word = owner; }
            public override string DefaultAction { get { return word.Press == null ? null : "Press"; } }
            public override void DoDefaultAction() { if (word.Press != null && word.Enabled) word.BeginInvoke(word.Press); } }
    }
    internal sealed class LauncherForm : Form {
        [DllImport("dwmapi.dll")] private static extern int DwmSetWindowAttribute(IntPtr window, int attribute, ref int value, int size);
        [DllImport("user32.dll")] private static extern int GetDpiForWindow(IntPtr window);
        private readonly string root; private readonly Runner runner; internal Runner Runner { get { return runner; } } internal LauncherSettings Settings { get { return settings; } } private readonly bool service, preview;
        private readonly System.Windows.Forms.Timer clock = new System.Windows.Forms.Timer { Interval = 500 }; // only while a run is on screen
        private readonly List<Word> words = new List<Word>();
        private LauncherSettings settings; private SizeInventory sizes; private ToolRun wasRun; private bool wasRunning;
        private Word centre, first, foot, lang; private TextBox field; private string page = "main", asking = "", trouble = ""; private DateTime askedAt; internal Func<DateTime> Clock = () => DateTime.UtcNow; internal Action Changed;
        private Verdict verdict; private bool judging, replaceMode; private int asked; // asked: only the newest answer counts
        internal Scene Scene; internal Facts Facts = new Facts(); internal Ring Ring = new Ring(); internal string Ai = "";
        internal LauncherForm(string repository, Runner owner, bool asService, LauncherSettings shown) {
            root = repository; runner = owner; service = asService; preview = shown != null;
            settings = shown ?? LauncherSettings.Load(root, LauncherSettings.UserFile); if (!preview) Ai = runner.Ai;
            Text = L.Get("name", settings.Language); BackColor = Ink.Night; ForeColor = Ink.Bright; DoubleBuffered = true; KeyPreview = true;
            Icon = Scene.Icon(32); AutoScaleMode = AutoScaleMode.None; StartPosition = FormStartPosition.CenterScreen; AllowDrop = true;
            int dpi = 96; try { dpi = GetDpiForWindow(Handle); } catch (EntryPointNotFoundException) { } Fit(dpi / 96f); // before Windows 10 1607
            clock.Tick += (s, e) => Sync(false);
            DragEnter += (s, e) => { if (Dropped(e.Data).Length > 0) e.Effect = DragDropEffects.Copy; };
            DragDrop += (s, e) => { string text = Dropped(e.Data); if (text.Length > 0 && Print.Ready) { Show("add"); field.Text = text; Judge(); } };
            FormClosed += (s, e) => { clock.Dispose(); if (Scene != null) Scene.Dispose(); };
            // The picture is there at once; the words follow when the fonts are.
            if (Print.Ready) Show("main"); else Arrange();
            Shown += (s, e) => { Ask(); if (centre == null) Later(delegate { Print.Warm(); return "main"; }, first => { Scene.Mark(); Show(first); }); }; }
        // The design at the scale of the monitor, or smaller when the screen is.
        private void Fit(float scale) {
            Rectangle area = Screen.FromControl(this).WorkingArea; Size edge = SizeFromClientSize(Size.Empty);
            scale = Math.Min(scale, Math.Min((area.Width - edge.Width) / (float)Scene.Width, (area.Height - edge.Height) / (float)Scene.Height));
            ClientSize = new Size((int)(Scene.Width * scale), (int)(Scene.Height * scale)); MinimumSize = SizeFromClientSize(new Size(Scene.Width * 6 / 10, Scene.Height * 6 / 10)); }
        protected override void OnHandleCreated(EventArgs e) { base.OnHandleCreated(e);
            try { int dark = 1, night = 0x0F0C0A, dim = 0x99958F;
                DwmSetWindowAttribute(Handle, 20, ref dark, 4); DwmSetWindowAttribute(Handle, 35, ref night, 4); DwmSetWindowAttribute(Handle, 36, ref dim, 4); }
            catch (DllNotFoundException) { } catch (EntryPointNotFoundException) { } }
        // What Python and the disk know, asked in the background each time the window opens.
        private void Ask() {
            Later(() => Facts.Read(settings), f => { Facts = f; Sync(false); });
            if (!runner.Running) Later(() => Python.Models(root), ai => { if (ai == null) return; Ai = runner.Ai = ai; Sync(false); }); }
        private void Later<T>(Func<T> work, Action<T> done) {
            if (preview) return;
            ThreadPool.QueueUserWorkItem(delegate {
                T result; try { result = work(); } catch (Exception) { result = default(T); }
                try { if (!IsDisposed && IsHandleCreated) BeginInvoke((Action)(() => { if (!IsDisposed && result != null) done(result); })); } catch (InvalidOperationException) { } }); }
        private string T(string key) { return L.Get(key, settings.Language); }
        private bool English { get { return settings.Language == "en"; } }

        // Pages
        internal void Show(string name) {
            SuspendLayout(); page = name; asking = trouble = ""; field = null; first = null; asked++; judging = false; replaceMode = false; verdict = null;
            if (Scene != null) Scene.Light(-1);
            foreach (Control c in new System.Collections.ArrayList(Controls)) c.Dispose();
            words.Clear(); Ring = Now();
            centre = Add(new Word(Ring.Sentence, new RectangleF(243, 206, 280, 240), PaintCentre));
            foot = Add(new Word(Foot(), new RectangleF(146, 684, name == "set" ? 594 : 788, 34), delegate(Graphics g, bool on) {
                float px = 12.5f, k = Scene.Scale, wide = (foot.Place.Width - 4) * k; while (px > 11.5f && Print.Width(foot.AccessibleName, Print.Get(Face.Sans, px * k), .5f * k) > wide) px -= .5f;
                List<string> all = Print.Wrap(foot.AccessibleName, Print.Get(Face.Sans, px * k), .5f * k, wide, 2, 0); FootFits = !String.Concat(all.ToArray()).Contains("…");
                for (int i = 0; i < all.Count; i++) Draw(g, all[i], Face.Sans, px, Ink.Dim, 146, 701 + (i * 2 - all.Count + 1) * 7.5f, .5f, 0); }));
            string lCap = English ? "ZH" : "EN", lText = L.Get("this", English ? "zh" : "en");
            float lWide = Print.Width(lText, Print.Get(Face.Sans, 12.5f * 4), 2) / 4, lBox = (float)Math.Ceiling(Print.Width(lCap, Print.Get(Face.Keys, 11 * 4), 0) / 4) + 14;
            lang = Add(new Word(lCap + " " + lText, new RectangleF(38, 688, lBox + 7 + lWide + 4, 26), delegate(Graphics g, bool on) {
                using (var brush = new SolidBrush(on ? Ink.Bright : Ink.Key)) using (GraphicsPath cut = Rounded(Scene.Box(40, 691, lBox, 21), 2 * Scene.Scale)) g.FillPath(brush, cut);
                Draw(g, lCap, Face.Keys, 11, Ink.KeyText, 40 + lBox / 2, 701, 0, .5f); Draw(g, lText, Face.Sans, 12.5f, on ? Ink.Bright : Ink.Dim, 40 + lBox + 7, 701, .5f, 0); })).Does(() => Change(() => settings.Language = English ? "zh" : "en", true), null, false);
            if (name == "main") {
                first = Item(T(Ring.Action), 218, 758, 330, FirstWord); first.LostFocus += (s, e) => { if (asking.Length > 0) { asking = ""; Sync(false); } }; Item(T("add"), 281, 758, 330, () => Show("add")); Item(T("set"), 344, 758, 330, () => Show("set"));
                Hints("↑ ↓", "kPick", "Enter", "kDo"); }
            else if (name == "set") SettingsPage(); else AddPage();
            Arrange(); ResumeLayout(); Sync(true);
            foreach (Word w in words) if (w.TabStop && w.Enabled && field == null) { ActiveControl = w; break; }
            if (field != null) ActiveControl = field; Invalidate(true); }
        private Word Add(Word word) { words.Add(word); Controls.Add(word); word.TabIndex = words.Count; return word; }
        private void Draw(Graphics g, string text, Face face, float px, Color colour, float x, float y, float spacing, float align) { Scene.Text(g, text, face, px, colour, x, y, spacing, align); }
        private void Rule(Graphics g, float x, float y, float w, bool fromLeft) {
            Rectangle r = Scene.Box(x, y, w, 1); r.Height = Math.Max(1, r.Height); var none = Color.FromArgb(0, Ink.Line);
            using (var brush = new LinearGradientBrush(Rectangle.Inflate(r, 1, 1), none, none, 0f)) {
                brush.InterpolationColors = fromLeft ? new ColorBlend { Positions = new[] { 0f, 1 }, Colors = new[] { Ink.Line, none } } :
                    new ColorBlend { Positions = new[] { 0, .22f, .78f, 1 }, Colors = new[] { none, Ink.Line, Ink.Line, none } };
                g.FillRectangle(brush, r); } }
        private void Gem(Graphics g, float x, float y, float side, Color colour) {
            float r = side * .7071f; RectangleF b = Scene.Box(x - r, y - r, 2 * r, 2 * r); float cx = b.X + b.Width / 2, cy = b.Y + b.Height / 2, d = r * Scene.Scale;
            using (var brush = new SolidBrush(colour)) g.FillPolygon(brush, new[] { new PointF(cx, cy - d), new PointF(cx + d, cy), new PointF(cx, cy + d), new PointF(cx - d, cy) }); }
        private Word Item(string text, float y, float x, float w, Action press) {
            Word word = null;
            word = Add(new Word(text, new RectangleF(x, y - 5, w, 63), delegate(Graphics g, bool on) {
                float px = 25, space = English ? 1.5f : 5; string s = word.AccessibleName;
                while (px > 17 && Print.Width(s, Print.Get(Face.SerifStrong, px * Scene.Scale), space * Scene.Scale) > (w - 16) * Scene.Scale) px--;
                Draw(g, s, on ? Face.SerifStrong : Face.Serif, px, on ? Ink.Bright : Ink.Dim, x + w / 2, y + 28.5f, space, .5f);
                if (on) { Rule(g, x, y, w, false); Rule(g, x, y + 56, w, false); Gem(g, x + w / 2, y + .5f, 7, Ink.Gem); } }));
            return word.Does(press, null, true); }
        // Key caps at the lower right; the one for Esc can be clicked.
        private void Hints(params string[] pairs) {
            float right = 1140;
            for (int i = pairs.Length - 2; i >= 0; i -= 2) {
                string cap = pairs[i], text = T(pairs[i + 1]); float end = right;
                float label = Print.Width(text, Print.Get(Face.Sans, 12.5f * 4), 2) / 4, box = (float)Math.Ceiling(Print.Width(cap, Print.Get(Face.Keys, 11 * 4), 0) / 4) + 14, left = end - label - 7 - box;
                Word word = Add(new Word(cap + " " + text, new RectangleF(left - 2, 688, end - left + 4, 26), delegate(Graphics g, bool on) {
                    using (var brush = new SolidBrush(on ? Ink.Bright : Ink.Key)) using (GraphicsPath cut = Rounded(Scene.Box(left, 691, box, 21), 2 * Scene.Scale)) g.FillPath(brush, cut);
                    Draw(g, cap, Face.Keys, 11, Ink.KeyText, left + box / 2, 701, 0, .5f); Draw(g, text, Face.Sans, 12.5f, on ? Ink.Bright : Ink.Dim, end, 701, .5f, 1); }));
                if (cap == "Esc") word.Does(Back, null, false);
                right = left - 18; } }
        private static GraphicsPath Rounded(Rectangle r, float radius) {
            float d = Math.Max(1, radius * 2); var path = new GraphicsPath();
            path.AddArc(r.X, r.Y, d, d, 180, 90); path.AddArc(r.Right - d, r.Y, d, d, 270, 90); path.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90); path.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            path.CloseFigure(); return path; }
        // The lines inside the ring, centred as one block; long sentences wrap inside the circle.
        private void PaintCentre(Graphics g, bool on) {
            Ring r = Ring; float head = r.Big ? 64 : 30, k = Scene.Scale;
            Font font = Print.Get(Face.SerifStrong, head * k); string plain = r.Head.Replace("{", "").Replace("}", ""); float space = English || r.Big ? .6f : 2.4f;
            while (!r.Big && head > 22 && Print.Width(plain, font, space * k) > 268 * k) font = Print.Get(Face.SerifStrong, --head * k);
            Font body = Print.Get(Face.Sans, 16 * k); float size = 16, step = 23;
            List<string> heads = Print.Width(plain, font, space * k) <= 268 * k ? new List<string> { r.Head } : Print.Wrap(r.Head, font, space * k, 268 * k, 2, .6f), subs = Print.Wrap(r.Sub, body, k, 264 * k, 99, .5f), smalls;
            if (subs.Count > 3) { size = 14; step = 20.5f; subs = Print.Wrap(r.Sub, Print.Get(Face.Sans, 14 * k), .4f * k, 252 * k, 7, .3f); }
            float line = r.Big ? 64 : head * 1.45f, top = r.Head.Length > 0 ? heads.Count * line + 10 : 0, middle = subs.Count > 0 ? subs.Count * step + 8 : 0;
            double low = Math.Min(130, (top + middle) / 2 + 24); // the circle is narrower down there
            smalls = Print.Wrap(r.Small, Print.Get(Face.Sans, 13.5f * k), .7f * k, (float)Math.Min(250, 2 * Math.Sqrt(142 * 142 - low * low) - 12) * k, r.Warns ? 6 : 2, .5f);
            if (subs.Count > 5) smalls.Clear(); // a long reason needs the room
            float height = top + middle + smalls.Count * 19 - 1, y = 326 + Math.Max(0, height - 125) / 5 - height / 2;
            Fits = y >= 206 && y + height <= 444 && !String.Concat(String.Concat(heads.ToArray()), String.Concat(subs.ToArray()), String.Concat(smalls.ToArray())).Contains("…");
            if (r.Head.Length > 0) { foreach (string h in heads) { PaintHead(g, h, head, space, y + line / 2, r.Big); y += line; } y += 10; }
            foreach (string s in subs) { Draw(g, s, Face.Sans, size, Ink.Body, 383, y + 10.5f, size > 15 ? 1 : .4f, .5f); y += step; }
            if (subs.Count > 0) y += 8; foreach (string s in smalls) { Draw(g, s, Face.Sans, 13.5f, r.Warns ? Ink.Body : Ink.Dim, 383, y + 9, .7f, .5f); y += 19; } }
        private void PaintHead(Graphics g, string text, float px, float space, float y, bool big) {
            string[] parts = big ? new[] { text.TrimEnd('%'), "%" } : text.Split('{', '}'); var width = new float[parts.Length]; float x = 383, k = Scene.Scale;
            for (int i = 0; i < parts.Length; i++) { width[i] = Print.Width(parts[i], Print.Get(Face.SerifStrong, (big && i == 1 ? 30 : px) * k), space * k) / k + space; x -= width[i] / 2; }
            for (int i = 0; i < parts.Length; x += width[i++]) Draw(g, parts[i], Face.SerifStrong, big && i == 1 ? 30 : px, !big && i == 1 ? Ink.Ember : Ink.Bright, x, big && i == 1 ? y + 12.5f : y, space, 0); }

        // Settings: left and right change a value at once.
        private void SettingsPage() {
            Title("set");
            Row(0, "rowMods", ModsText, "noteMods", Turn, () => { }); Row(1, "rowLanguage", () => T("this"), "noteLanguage", d => Change(() => settings.Language = English ? "zh" : "en", true), null);
            Row(2, "rowAuto", () => T(settings.ServiceAutostart ? "on" : "off"), "noteAuto", d => Change(() => settings.ServiceAutostart = !settings.ServiceAutostart, false), null);
            Row(3, "rowRestore", () => asking == "restore" ? T("again") : Facts.Snapshot == null ? T("none") : Facts.Saved == null ? "" : Ring.When(Facts.Saved.Value, settings.Language), "noteRestore", null, Restore);
            int last = 4; if (Facts.Waiting > 0) Row(last++, "rowWaiting", () => asking == "waiting" ? T("again") : Facts.Waiting.ToString(), "noteWaiting", null, () => { if (!runner.Running && Sure("waiting")) { StartGo(" --allow-save-loss"); Show("main"); } });
            Row(last, "rowLog", () => T("open"), "noteLog", null, () => { string file = Facts.Newest(settings); if (file != null) System.Diagnostics.Process.Start(file); });
            Word note = null; note = Add(new Word("", new RectangleF(672, 220 + last * 48, 430, 76), delegate(Graphics g, bool on) { float y = 237 + last * 48;
                foreach (string s in Print.Wrap(note.AccessibleName, Print.Get(Face.Sans, 13 * Scene.Scale), .4f * Scene.Scale, 428 * Scene.Scale, 3, .2f)) { Draw(g, s, Face.Sans, 13, Ink.Dim, 672, y, .4f, 0); y += 22; } }));
            note.Tag = "note"; Hints("↑ ↓", "kPick", "← →", "kTurn", "Enter", "kDo", "Esc", "kBack");
            Later(() => SizeListing.Read(root), found => { sizes = found; Sync(true); }); }
        private void Title(string key) { Add(new Word(T(key), new RectangleF(672, 114, 430, 48), (g, on) => {
            Draw(g, T(key), Face.SerifStrong, 22, Ink.Bright, 672, 131, English ? 1.4f : 4.4f, 0); Rule(g, 672, 158, 430, true); })); }
        private void Row(int index, string key, Func<string> value, string note, Action<int> change, Action press) {
            float y = 167 + index * 48; Word word = null;
            word = Add(new Word("", new RectangleF(672, y, 430, 48), delegate(Graphics g, bool on) {
                if (on) { Rectangle r = Scene.Box(672, y, 430, 48);
                    using (var brush = new LinearGradientBrush(Rectangle.Inflate(r, 1, 0), Color.FromArgb(28, 220, 226, 230), Color.FromArgb(0, 220, 226, 230), 0f)) g.FillRectangle(brush, r); }
                float right = 1099, space = English ? .4f : 1, middle = y + 24; Color dim = on ? Ink.Body : Ink.Dim;
                Draw(g, T(key), Face.SerifStrong, 17, Ink.Bright, 674, middle, space, 0);
                if (change != null) right -= Scene.Text(g, "›", Face.Serif, 17, dim, right, middle, 0, 1) + 7;
                right -= Scene.Text(g, value(), Face.SerifStrong, 17, Ink.Bright, right, middle, space, 1);
                if (change != null) { Draw(g, "‹", Face.Serif, 17, dim, right - 7, middle, 0, 1); word.Arrow = Scene.Box(right - 10, y, 1, 1).X - word.Left; } }));
            word.Tag = value; word.Name = T(key); word.Note = note; word.Does(press ?? (() => change(1)), change, true); word.GotFocus += (s, e) => { if (asking.Length > 0) { asking = ""; } Sync(true); };
            word.AccessibleRole = change != null ? AccessibleRole.SpinButton : AccessibleRole.PushButton; }
        private string ModsText() {
            int count = 0; if (sizes != null) sizes.Counts.TryGetValue(settings.Mods, out count);
            if (settings.Mods > 0) return (count > 0 ? count : settings.Mods).ToString("N0");
            return T("auto") + (Facts.Mods > 0 ? "・" + Facts.Mods.ToString("N0") : ""); }
        private void Turn(int step) {
            var all = new List<int> { 0 }; if (sizes != null) { var built = new List<int>(sizes.Built); built.Sort(); all.AddRange(built); }
            if (!all.Contains(settings.Mods)) all.Add(settings.Mods); all.Sort();
            int next = all[Math.Max(0, Math.Min(all.Count - 1, all.IndexOf(settings.Mods) + step))]; if (next != settings.Mods) Change(() => settings.Mods = next, false); }
        // The second press of the same word, at least 0.6 s after the first; Key() drops the repeats of a held key.
        private bool Sure(string what) {
            if (asking != what) { asking = what; askedAt = Clock(); Sync(true); return false; }
            if (Clock() - askedAt < TimeSpan.FromSeconds(.6)) return false;
            asking = ""; return true; }
        private string NoteText(Word row) {
            if (row == null) return "";
            if (row.Note != "noteMods" || settings.Mods == 0) return T(row.Note);
            int count = 0; if (sizes != null) sizes.Counts.TryGetValue(settings.Mods, out count);
            return count > 0 && Facts.Mods > count + 20 ? String.Format(T("noteLess"), (Facts.Mods - count).ToString("N0")) : sizes != null && sizes.Unverified.Contains(settings.Mods) ? T("noteNew") : T("noteMods"); }
        private void Change(Action set, bool rebuild) {
            bool wasAuto = settings.ServiceAutostart; Word focused = ActiveControl as Word;
            string at = page, row = focused != null && focused.Note.Length > 0 ? focused.Note : "noteLanguage", typed = field != null ? field.Text : "";
            bool hadVerdict = verdict != null || judging;
            set(); if (!preview) try { settings.Save(root, LauncherSettings.UserFile); if (settings.ServiceAutostart != wasAuto) { Autostart.Set(settings.ServiceAutostart, Autostart.Link); if (!settings.ServiceAutostart) Autostart.RemoveOldTask(); } runner.Configure(settings, service); runner.Look(); runner.Tick(); Ask(); }
                catch (Exception) { trouble = T("notSaved"); }
            Text = T("name"); if (rebuild) { string kept = trouble; Show(at); trouble = kept;
                if (at == "set") { foreach (Word w in words) if (w.Note == row) ActiveControl = w; }
                else if (field != null && typed.Length > 0) { field.Text = typed; field.SelectionStart = typed.Length; if (hadVerdict) Judge(); } }
            Sync(true); if (Changed != null) Changed(); }
        private void Restore() {
            if (Facts.Snapshot == null || runner.Running || !Sure("restore")) return;
            runner.Start("restore", "tools/modops.py restore --snapshot " + PythonRun.Quote(Facts.Snapshot), true); Show("main"); }

        // Add one mod: one line in, one verdict out.
        private void AddPage() {
            Title("add");
            field = new TextBox { BorderStyle = BorderStyle.None, ForeColor = Ink.Bright, BackColor = Ink.Night, MaxLength = 2000, AccessibleName = T("addField"), TabIndex = 0 };
            Controls.Add(field); field.TextChanged += (s, e) => { if (verdict != null || judging || replaceMode) { verdict = null; judging = false; replaceMode = false; asked++; Verdicts(); } };
            Add(new Word("", new RectangleF(672, 209, 430, 3), (g, on) => { using (var brush = new SolidBrush(Ink.Line)) { Rectangle r = Scene.Box(672, 210, 430, 1); r.Height = Math.Max(1, r.Height); g.FillRectangle(brush, r); } })).AccessibleRole = AccessibleRole.Separator;
            Verdicts(); }
        private void Verdicts() {
            for (int i = words.Count - 1; i >= 0; i--) if (words[i].Place.Y > 212 && words[i] != centre && words[i] != foot && words[i] != lang) { Word gone = words[i]; words.RemoveAt(i); gone.Dispose(); }
            if (verdict != null) { Verdict v = verdict;
                var lines = new List<string>(); string head = v.Text; List<string> heads = Print.Wrap(head, Print.Get(Face.SerifStrong, 24 * 2), English ? 1 : 3, 400 * 2, 2, .2f);
                foreach (string s in v.Lines) lines.AddRange(Print.Wrap(s, Print.Get(Face.Sans, 15 * 2), 0, 428 * 2, 3, .16f));
                float top = 233, below = top + heads.Count * 34 + 10, end = below + lines.Count * 29.25f;
                Add(new Word(head + "。" + String.Join(" ", v.Lines), new RectangleF(672, top - 2, 430, end - top + 4), delegate(Graphics g, bool on) { float y = top + 17;
                    Gem(g, 679, y, 8, v.Kind == "no" || v.Kind == "have" || v.Kind.Length == 0 ? Ink.Dim : Ink.Ember);
                    foreach (string s in heads) { Draw(g, s, Face.SerifStrong, 24, Ink.Bright, 696, y, English ? .5f : 1.5f, 0); y += 34; }
                    y = below + 14.6f; foreach (string s in lines) { Draw(g, s, Face.Sans, 15, Ink.Body, 672, y, 0, 0); y += 29.25f; } }));
                if (v.Token != null) Item(T(replaceMode ? "addReplace" : "addNow"), Math.Min(end + 26, 616), 672, 430, Accept);
                else if (v.Kind == "better") Item(T("addReplace"), Math.Min(end + 26, 616), 672, 430, () => Judge(true)); }
            Hints(verdict == null || verdict.Token == null ? new[] { "Enter", "kJudge", "Esc", "kBack" } : new[] { "Enter", "kAdd", "Esc", "kBack" });
            Arrange(); Sync(true); if (verdict != null && verdict.Token != null) foreach (Word w in words) if (w.TabStop) ActiveControl = w; }
        private void Judge(bool replace = false) {
            string text = field.Text.Trim(); if (text.Length == 0 || judging) return;
            if (runner.Running) { verdict = Verdict.Problem(T("addBusy"), T("addBusyText")); Verdicts(); return; }
            verdict = null; judging = true; replaceMode = replace; int mine = ++asked; Verdicts();
            Later(() => Python.Add(root, settings, "-- " + PythonRun.Quote(text), replace), found => { if (mine != asked) return; judging = false;
                verdict = found.Busy ? Verdict.Problem(T("addBusy"), T("addBusyText")) : found.Failed ? Verdict.Problem(T("addFail"), T("addFailText")) : found; Verdicts(); }); }
        // The list may have changed since the check (Token refused): the same text is checked again.
        private void Accept() {
            string token = verdict.Token; bool rep = replaceMode; judging = true; int mine = ++asked; Sync(true);
            Later(() => Python.Add(root, settings, "--accept " + PythonRun.Quote(token), rep), found => { if (mine != asked) return; judging = false;
                if (found.Busy) { verdict = Verdict.Problem(T("addBusy"), T("addBusyText")); Verdicts(); } else if (found.Failed) Judge(rep); else { StartGo(""); Show("main"); } }); }
        private static string Dropped(IDataObject data) {
            var files = data.GetData(DataFormats.FileDrop) as string[]; if (files != null && files.Length > 0) return files[0];
            string text = data.GetData(DataFormats.UnicodeText) as string ?? ""; text = text.Trim(); int end = text.IndexOfAny(new[] { '\r', '\n' }); return end < 0 ? text : text.Substring(0, end); }

        // Actions
        private void StartGo(string more) { trouble = ""; runner.Start(null, "tools/modops_bootstrap.py " + Runner.Go(settings) + more, true); }
        private void FirstWord() {
            switch (Ring.Action) {
                case "stop": if (!Sure("stop")) return; runner.Stop(); break;
                case "page": if (!DownloadPage.Open(root, runner.Running ? runner.Current.Stages.DownloadPage : null)) trouble = T("noPage"); break;
                case "update": runner.Update(settings); break;
                case "retry": settings = LauncherSettings.Load(root, LauncherSettings.UserFile); if (settings.Problem == null) { runner.Configure(settings, service); StartGo(""); } break;
                case "start": case "now": StartGo(""); break; }
            Sync(true); }
        private void Back() { if (page != "main") Show("main"); }
        protected override void OnMouseUp(MouseEventArgs e) { base.OnMouseUp(e); if (e.Button == MouseButtons.XButton1) Back(); }
        protected override bool ProcessCmdKey(ref Message m, Keys key) { return Key(key, ((long)m.LParam & 0x40000000) != 0) || base.ProcessCmdKey(ref m, key); }
        internal bool Key(Keys key, bool held) {
            var word = ActiveControl as Word;
            if (key == Keys.Escape) { if (asking.Length > 0) { asking = ""; Sync(true); } else if (page == "main") Close(); else Back(); return true; }
            if (key == Keys.Up || key == Keys.Down) { SelectNextControl(ActiveControl, key == Keys.Down, true, false, true); return true; }
            if (word != null && (key == Keys.Left || key == Keys.Right) && word.Turn != null) { if (!held) word.Turn(key == Keys.Left ? -1 : 1); return true; }
            if (key == Keys.Enter || key == Keys.Space && word != null) { if (held) return true; if (word != null && word.Press != null) word.Press(); else if (field != null) Judge(); return true; }
            return false; }

        // State
        private Ring Now() {
            if (page == "set") return new Ring { Sub = T("setSub"), Small = T("setSmall") };
            if (page == "main") return Ring.Of(runner.Current, runner.Said, Facts, settings.Language);
            if (judging) return new Ring { Head = T("addWait"), Small = T("addWaitSmall") };
            if (verdict == null || verdict.Title.Length == 0) return new Ring { Sub = T("addAsk"), Small = T("addWho") };
            return new Ring { Sub = verdict.Title, Small = verdict.Cost(settings.Language) }; }
        private string Foot() {
            if (trouble.Length > 0) return trouble;
            if (page == "add") return T("addFoot");
            if (page == "main" && runner.Running) return runner.Current.Stages.Ahead.Length > 0 && Ring.Action == "stop" ? runner.Current.Stages.Ahead : T("footRun");
            if (page == "main" && Facts.Removed != null) return Facts.Removed;
            return Ai.Length > 0 ? Python.Line(Ai, settings.Language) : Facts.Installed || preview ? "" : T("footFresh"); }
        // Twice a second while a run is on screen, else when something happened. `still`: the game owns the machine now.
        internal void Sync(bool all) {
            if (centre == null) return;
            bool running = runner.Running;
            if (runner.Current != wasRun || running != wasRunning) { wasRun = runner.Current; wasRunning = running; asking = "";
                if (!running && !preview) { settings = LauncherSettings.Load(root, LauncherSettings.UserFile); Ask(); } } // the first installation chose its folders meanwhile
            bool watch = running && page == "main" && Visible && WindowState != FormWindowState.Minimized && !runner.GameLive; if (clock.Enabled != watch) clock.Enabled = watch;
            if (Scene == null || running && runner.GameLive && !all) return;
            Ring next = Now(); if (next.Sentence != Ring.Sentence || next.Head != Ring.Head || next.Action != Ring.Action || all) { Ring = next; centre.Say(next.Sentence); centre.Invalidate(); }
            Rectangle lit = Scene.Light(page == "main" ? next.Lit : 0); if (!lit.IsEmpty) { Invalidate(lit); centre.Invalidate(); }
            if (first != null) { string word = asking == "stop" ? T("sure") : next.Action.Length == 0 ? T("update") : T(next.Action); first.Enabled = next.Action.Length > 0; if (first.AccessibleName != word || all) { first.Say(word); first.Invalidate(); } }
            string line = Foot(); if (foot.AccessibleName != line || all) { foot.Say(line); foot.Invalidate(); }
            if (page != "set" || !all) return;
            var row = ActiveControl as Word;
            foreach (Word w in words) { var value = w.Tag as Func<string>; if (value != null) { w.Say(w.Name + "：" + value()); w.Invalidate(); } else if ("note".Equals(w.Tag)) { w.Say(NoteText(row != null && row.Note.Length > 0 ? row : null)); w.Invalidate(); } } }
        internal void ReportUiException(string message) { trouble = T("fault"); Console.Error.WriteLine("Launcher UI failure: " + message); }

        // Layout and painting
        private void Arrange() {
            if (ClientSize.Width < 100 || ClientSize.Height < 60) return; // minimized
            if (Scene == null || Scene.Picture.Size != ClientSize) { if (Scene != null) Scene.Dispose(); Scene = new Scene(ClientSize); if (page == "main") Scene.Light(Ring.Lit); }
            foreach (Word w in words) w.Bounds = Scene.Box(w.Place.X, w.Place.Y, w.Place.Width, w.Place.Height);
            if (field == null) return;
            field.Font = Print.Get(Face.Sans, 16 * Scene.Scale); field.Bounds = Scene.Box(674, 176, 426, 26);
            Scene.Light(-1); field.BackColor = Scene.Calm(field.Bounds); }
        protected override void OnResize(EventArgs e) { base.OnResize(e); if (centre == null) return; Arrange(); Invalidate(true); Sync(true); }
        protected override void OnVisibleChanged(EventArgs e) { base.OnVisibleChanged(e); if (centre != null && Visible) Sync(true); }
        protected override void OnPaintBackground(PaintEventArgs e) { if (Scene == null) base.OnPaintBackground(e); else e.Graphics.DrawImage(Scene.Picture, e.ClipRectangle, e.ClipRectangle, GraphicsUnit.Pixel); }
        protected override void WndProc(ref Message m) {
            if (m.Msg == 0x02E0) { var r = new int[4]; Marshal.Copy(m.LParam, r, 0, 4); SetBounds(r[0], r[1], r[2] - r[0], r[3] - r[1]); return; } // WM_DPICHANGED
            base.WndProc(ref m); }
        internal List<Word> Words { get { return words; } } internal bool Fits, FootFits; // the ring and the line at the bottom hold every word
        internal void Preview(string name, string text, Verdict found, SizeInventory list, string row) { sizes = list; Show(name);
            if (field != null) { field.Text = text; verdict = found; judging = text.Length > 0 && found == null; Verdicts(); }
            foreach (Word w in words) if (row != null && w.Note == row) ActiveControl = w; Sync(true); }
    }
}
