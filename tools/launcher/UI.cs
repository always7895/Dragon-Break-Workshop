using System; using System.Collections.Generic; using System.Diagnostics; using System.Drawing;
using System.Drawing.Drawing2D; using System.IO; using System.Runtime.InteropServices; using System.Text;
using System.Text.RegularExpressions; using System.Threading; using System.Windows.Forms;
namespace DragonBreak {
    // Names used by the Add Mods and AI Models dialogs; the colours live in Theme.
    internal static class Look {
        internal static readonly Color Background = Theme.Bg, Surface = Theme.Surface, Line = Theme.Border,
            Text = Theme.Text, Muted = Theme.Muted, Brass = Theme.Gold, Hover = Theme.GoldBright,
            Success = Theme.Ok, Failure = Theme.Err;
        // A new instance each time: the dialogs scale it themselves.
        internal static Font Body(string language, float size) {
            return new Font(Theme.BodyFamily(language), size); } }
    internal static class L {
        // One bilingual UI string table: Traditional Chinese / English.
        private static readonly Dictionary<string, string[]> Values = new Dictionary<string, string[]> {
            {"ready",new[]{"待命","Ready"}}, {"running",new[]{"執行中","Running"}},
            {"done",new[]{"完成","Done"}}, {"failed",new[]{"失敗","Failed"}},
            {"start",new[]{"開始遊玩","Play"}}, {"retry",new[]{"重試","Retry"}}, {"stop",new[]{"停止","Stop"}},
            {"settings",new[]{"設定","Settings"}}, {"openLogs",new[]{"開啟日誌資料夾","Open log folder"}},
            {"addMods",new[]{"加入模組","Add mods"}}, {"toolsMenu",new[]{"維護工具","Tools"}}, {"doctor",new[]{"全系統健檢","Health Check"}},
            {"optimize",new[]{"系統與遊戲最佳化","Optimize"}}, {"update",new[]{"更新模組","Update Mods"}}, {"tierExpand",new[]{"擴充模組規模","Expand Tier"}}, {"models",new[]{"AI 模型與 Harness","AI Models & Harnesses"}},
            {"updateRenew",new[]{"更新並替換","Update & Renew"}},
            {"updateRenewTip",new[]{"維持相同模組數量：更新已安裝模組、以同類更佳模組替換，並回報工具更新","Keep the same mod count: update installed mods, replace them with better ones of the same category, and report tool updates"}},
            {"askRebuild",new[]{"更新並替換已完成。現在重新建置並驗證？（等同按下「開始遊玩」）","Update & Renew is done. Rebuild and verify now? (Same as pressing Play)"}},
            {"autoVerify",new[]{"自動驗證","Auto verification"}},
            {"stopVerify",new[]{"停止自動驗證","Stop auto verification"}},
            {"signInService",new[]{"登入 Windows 時自動啟動驗證服務","Start verification service when signing in to Windows"}},
            {"log",new[]{"執行日誌","Run log"}}, {"advanced",new[]{"進階","Advanced"}},
            {"nexus",new[]{"部分 Nexus 檔案尚缺，須由使用者手動下載。","Some Nexus files need manual downloads."}},
            {"openPage",new[]{"開啟下載頁","Open download page"}},
            {"askStop",new[]{"確定要停止執行？將終止本次啟動的程序樹。","Stop this run and terminate its owned process tree?"}},
            {"askClose",new[]{"仍在執行。停止後關閉視窗？","A run is active. Stop it before closing?"}},
            {"warning",new[]{"確認操作","Confirm"}}, {"save",new[]{"儲存","Save"}},
            {"cancel",new[]{"取消","Cancel"}}, {"profile",new[]{"設定檔名稱","Profile name"}},
            {"mo2",new[]{"MO2 資料夾","MO2 folder"}}, {"gameData",new[]{"遊戲 Data 資料夾","Game Data folder"}},
            {"backup",new[]{"備份資料夾","Backup folder"}}, {"language",new[]{"語言","Language"}},
            {"play",new[]{"最後檢查後保持遊戲開啟 (--play)","Keep game open after final check (--play)"}},
            {"browse",new[]{"選擇…","Browse…"}}, {"badProfile",new[]{"設定檔名稱不可包含路徑或特殊字元。","The profile name contains invalid path characters."}},
            {"noPython",new[]{"找不到 Python 3。請安裝 Python，或設定 py -3 / python。","Python 3 was not found. Install Python or configure py -3 / python."}},
            {"badRepo",new[]{"找不到 tools/modops.py。","Cannot locate tools/modops.py."}},
            {"logMissing",new[]{"目前找不到下載清單；請先查看執行日誌。","Download page is not available yet. Check the run log."}},
            {"killFail",new[]{"無法確認子程序已停止；保持視窗開啟，請手動處理。","The child process has not verifiably exited. This window will remain open."}},
            {"install",new[]{"安裝進度","Install progress"}},
            {"modlistSize",new[]{"模組規模","Modlist size"}},
            {"unbuilt",new[]{"（清單尚未建立）"," (list not built yet)"}}, {"unverified",new[]{"（UNVERIFIED：未經靜態安裝稽核）"," (UNVERIFIED)"}},
            {"listingUnknown",new[]{"（未知：讀取失敗）"," (unknown: listing failed)"}},
            {"health",new[]{"健康檢查","Health"}}, {"notChecked",new[]{"尚未檢查","Not checked"}},
            {"healthy",new[]{"可以遊玩","Ready to play"}}, {"unhealthy",new[]{"需要處理","Needs attention"}},
            {"hardware",new[]{"硬體","Hardware"}}, {"hardwareAuto",new[]{"自動 4K / HDR","Auto 4K / HDR"}},
            {"aiModels",new[]{"AI 模型","AI Models"}}, {"manage",new[]{"管理","Manage"}},
            {"more",new[]{"更多","More"}}, {"saving",new[]{"儲存中…","Saving…"}},
            {"restore",new[]{"還原上次快照","Restore last snapshot"}},
            {"askRestore",new[]{"以下列快照覆寫目前的設定檔、INI 與模組檔案？","Overwrite the current profile, INI and mod files with this snapshot?"}},
            {"noSnapshot",new[]{"找不到可還原的快照。","No snapshot to restore was found."}},
            {"askOptimize",new[]{"偵測硬體並套用建議的系統與遊戲設定？","Detect the hardware and apply the recommended system and game settings?"}},
            {"settingsReset",new[]{"設定檔無法讀取，目前使用預設值；儲存設定時會先備份損毀的檔案。","Settings are unreadable, so defaults are in use. Saving settings first backs up a damaged file."}},
            {"settingsRestart",new[]{"設定已儲存；請結束並重新啟動龍破工坊，才能使用自動驗證。","Settings saved. Exit and restart Dragon Break Workshop to use automatic verification."}},
            {"stopped",new[]{"已停止","Stopped"}}, {"empty",new[]{"按「開始遊玩」即可從零安裝到可遊玩","Press Play to install everything and launch the game"}},
            {"rollback",new[]{"強制停止未執行回復；請檢查並還原下列快照：","A forced stop skips rollback. Inspect and restore this snapshot:"}},
            {"stage0",new[]{"規劃","Plan"}}, {"stage1",new[]{"下載","Download"}},
            {"stage2",new[]{"安裝","Install"}}, {"stage3",new[]{"排序","Sort"}},
            {"stage4",new[]{"修補","Patch"}}, {"stage5",new[]{"翻譯","Translate"}},
            {"stage6",new[]{"測試","Test"}}, {"stage7",new[]{"啟動","Launch"}} };
        internal static string Get(string key, string lang) { string[] pair;
            return Values.TryGetValue(key, out pair) ? pair[lang == "en" ? 1 : 0] : key; } }    internal sealed class FlatButton : Button { private bool hover; internal Color Fill = Look.Surface;
        internal Color Ink = Look.Text; internal bool Primary; internal FlatButton() {
            FlatStyle = FlatStyle.Flat; FlatAppearance.BorderSize = 0; Cursor = Cursors.Hand; TabStop = true;
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                     ControlStyles.UserPaint, true); }
        protected override void OnPaint(PaintEventArgs e) {
            e.Graphics.Clear(Theme.Backdrop(this)); e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            var rect = new Rectangle(1, 1, Math.Max(5, Width - 3), Math.Max(5, Height - 3));
            Color fill = !Enabled ? Theme.Card : Primary ? (hover ? Look.Hover : Look.Brass) : hover ? Look.Line : Fill;
            using (var shape = Theme.RoundRect(rect, Theme.Px(6)))
            using (var brush = new SolidBrush(fill))
            using (var pen = new Pen(Primary && Enabled ? Look.Brass : Look.Line)) {
                e.Graphics.FillPath(brush, shape); e.Graphics.DrawPath(pen, shape); }
            TextRenderer.DrawText(e.Graphics, Text, Font, ClientRectangle,
                !Enabled ? Look.Muted : Primary ? Look.Background : Ink,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis);
            if (Focused) ControlPaint.DrawFocusRectangle(e.Graphics,
                new Rectangle(5, 5, Width - 10, Height - 10), Look.Text, Color.Transparent); }
        protected override void OnMouseEnter(EventArgs e) { hover = true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { hover = false; Invalidate(); base.OnMouseLeave(e); }
        protected override void OnGotFocus(EventArgs e) { base.OnGotFocus(e); Invalidate(); }
        protected override void OnLostFocus(EventArgs e) { base.OnLostFocus(e); Invalidate(); } }
    internal sealed class Heading : Control {
        internal Heading() {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                     ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);
            Dock = DockStyle.Fill; BackColor = Theme.Bg; }
        protected override void OnPaint(PaintEventArgs e) {
            int mark = Theme.Px(48), top = (Height - mark) / 2, left = mark + Theme.Px(14);
            GraphicsState state = e.Graphics.Save();
            e.Graphics.TranslateTransform(0, top); DragonMascot.Draw(e.Graphics, mark); e.Graphics.Restore(state);
            TextRenderer.DrawText(e.Graphics, "Dragon Break", Theme.Font("Segoe UI Semibold", 17),
                new Rectangle(left, top - Theme.Px(3), Width - left, Theme.Px(31)), Theme.Text,
                TextFormatFlags.NoPadding | TextFormatFlags.VerticalCenter);
            TextRenderer.DrawText(e.Graphics, "WORKSHOP · 龍破工坊", Theme.Font(9),
                new Rectangle(left, top + Theme.Px(28), Width - left, Theme.Px(20)), Theme.Gold,
                TextFormatFlags.NoPadding | TextFormatFlags.VerticalCenter); } }
    internal sealed class StageRail : Control { internal StageTracker Tracker = new StageTracker();
        internal string Language = "zh"; internal StageRail() {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                     ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);
            Dock = DockStyle.Fill; BackColor = Theme.Card; }
        protected override void OnPaint(PaintEventArgs e) {
            Graphics g = e.Graphics; g.SmoothingMode = SmoothingMode.AntiAlias;
            float cell = Width / 8f, y = Theme.Px(12), d = Theme.Px(5);
            for (int i = 0; i < 8; i++) {
                int state = Tracker.State[i]; float x = cell * (i + .5f);
                Color color = state == 3 ? Theme.Err : state == 2 ? Theme.Ok : state == 1 ? Theme.Gold : Theme.Border;
                if (i > 0) using (var line = new Pen(Tracker.State[i - 1] == 2 ? Theme.Ok : Theme.Border, Theme.Scale))
                    g.DrawLine(line, x - cell + d * 2, y, x - d * 2, y);
                PointF[] diamond = { new PointF(x, y - d), new PointF(x + d, y), new PointF(x, y + d), new PointF(x - d, y) };
                using (var brush = new SolidBrush(color)) g.FillPolygon(brush, diamond);
                TextRenderer.DrawText(g, L.Get("stage" + i, Language), Theme.Font(Theme.BodyFamily(Language), 9),
                    new Rectangle((int)(cell * i), Theme.Px(22), (int)cell, Height - Theme.Px(22)),
                    state == 1 || state == 3 ? Theme.Text : Theme.Muted,
                    TextFormatFlags.HorizontalCenter | TextFormatFlags.Top | TextFormatFlags.EndEllipsis); } } }
    internal sealed class MenuColors : ProfessionalColorTable {
        public override Color ToolStripDropDownBackground { get { return Theme.Surface; } }
        public override Color MenuBorder { get { return Theme.Border; } }
        public override Color MenuItemBorder { get { return Theme.GoldDark; } }
        public override Color MenuItemSelected { get { return Theme.Border; } }
        public override Color SeparatorDark { get { return Theme.Border; } } }
    internal sealed class SizeChoice {
        internal int Value; internal bool Built, Unknown; internal string Language;
        public override string ToString() {
            if (Value == 0) return "Smoke test";
            return Value.ToString() + (Value > 1000 ? L.Get("unverified", Language) : "") + (Unknown ? L.Get("listingUnknown", Language)
                   : Built ? "" : L.Get("unbuilt", Language)); }
    }    internal sealed partial class SettingsDialog : Form { internal LauncherSettings Result;
        private readonly LauncherSettings initial;
        private readonly TextBox profile = new TextBox(), mo2 = new TextBox(),
                                 game = new TextBox(), backup = new TextBox();
        private readonly ComboBox language = new ComboBox(), sizeBox = new ComboBox();
        private readonly CheckBox play = new CheckBox(); private int selectedSize;
        private readonly Dictionary<int,int> tierCounts = new Dictionary<int,int>();
        private readonly TableLayoutPanel paths = Grid(6);
        private readonly SubtleButton advanced = new SubtleButton();
        private readonly string lang; internal SettingsDialog(LauncherSettings source, string root) {
            initial = source; lang = source.Language; Text = BuildInfo.DisplayName + " · " + L.Get("settings", lang);
            BackColor = Theme.Bg; ForeColor = Theme.Text; Font = Theme.Font(Theme.BodyFamily(lang), 10);
            AutoScaleMode = AutoScaleMode.None; StartPosition = FormStartPosition.CenterParent;
            FormBorderStyle = FormBorderStyle.FixedDialog; MaximizeBox = false; MinimizeBox = false; ShowInTaskbar = false;
            TableLayoutPanel basic = Grid(2);
            AddLabel(basic, 0, "language"); AddLabel(basic, 1, "modlistSize");
            language.Items.AddRange(new object[] { "繁體中文", "English" });
            foreach (var box in new[] { language, sizeBox }) { box.DropDownStyle = ComboBoxStyle.DropDownList;
                box.FlatStyle = FlatStyle.Flat; box.Dock = DockStyle.Fill; box.Margin = new Padding(0, Theme.Px(6), 0, 0);
                box.BackColor = Theme.Surface; box.ForeColor = Theme.Text; }
            sizeBox.DrawMode = DrawMode.OwnerDrawFixed; sizeBox.ItemHeight = Theme.Px(22);
            language.AccessibleName = L.Get("language", lang); sizeBox.AccessibleName = L.Get("modlistSize", lang);
            // Fill on the Shown event: no Python probes on the WinForms UI thread.
            sizeBox.Items.Add(new SizeChoice { Value=0, Built=true, Language=lang });
            for (int n=1000; n<=10000; n+=500) sizeBox.Items.Add(new SizeChoice {
                Value=n, Built=false, Unknown=true, Language=lang });
            selectedSize = source.Size; // never silently reset a saved 1500 to 1000
            sizeBox.SelectedIndex = selectedSize == 0 ? 0 : 1 + (selectedSize-1000)/500;
            Shown += (sender, e) => ThreadPool.QueueUserWorkItem(delegate {
                SizeInventory inventory = SizeListing.Read(root);
                // The old SizeListing.Built(root) API remains for consumers;
                // Read supplies success/failure and tier counts together.
                try { if (IsHandleCreated && !IsDisposed) BeginInvoke((Action)(() => {
                    foreach (SizeChoice item in sizeBox.Items) {
                        item.Built = item.Value == 0 || inventory.Built.Contains(item.Value);
                        item.Unknown = !inventory.Available;
                    }
                    tierCounts.Clear();
                    foreach (var pair in inventory.Counts) tierCounts[pair.Key] = pair.Value;
                    sizeBox.Invalidate();
                })); } catch (InvalidOperationException) { }
            });
            sizeBox.DrawItem += (sender,e) => { if(e.Index<0) return;
                var choice=(SizeChoice)sizeBox.Items[e.Index];
                e.DrawBackground(); TextRenderer.DrawText(e.Graphics,choice.ToString(),sizeBox.Font,
                    e.Bounds,choice.Built ? Look.Text : Look.Muted,
                    TextFormatFlags.VerticalCenter | TextFormatFlags.Left); e.DrawFocusRectangle(); };
            sizeBox.SelectedIndexChanged += (sender,e) => {
                var choice=sizeBox.SelectedItem as SizeChoice;
                if (choice != null && (choice.Built || choice.Value == selectedSize))
                    selectedSize = choice.Value;
                else sizeBox.SelectedIndex=selectedSize == 0 ? 0 : 1 + (selectedSize-1000)/500;
                play.Enabled = selectedSize != 0;
                if (!play.Enabled) play.Checked = false; };
            basic.Controls.Add(language, 1, 0); basic.SetColumnSpan(language, 2);
            basic.Controls.Add(sizeBox, 1, 1); basic.SetColumnSpan(sizeBox, 2);
            AddField(0, "profile", profile, false); AddField(1, "mo2", mo2, true);
            AddField(2, "gameData", game, true); AddField(3, "backup", backup, true);
            play.Text = L.Get("play", lang); play.ForeColor = Theme.Text; play.Dock = DockStyle.Fill;
            paths.Controls.Add(play, 1, 4); paths.SetColumnSpan(play, 2); InitStartupCheck(paths, 5);
            var middle = new Panel { Dock = DockStyle.Top, Height = Theme.Px(48), Padding = new Padding(Theme.Px(21), Theme.Px(5), 0, Theme.Px(5)) };
            advanced.Dock = DockStyle.Left; advanced.Text = L.Get("advanced", lang); advanced.Font = Font;
            advanced.Click += (s, e) => ShowAdvanced(!paths.Visible); middle.Controls.Add(advanced);
            var foot = new FlowLayoutPanel { Dock = DockStyle.Bottom, Height = Theme.Px(62), FlowDirection = FlowDirection.RightToLeft,
                Padding = new Padding(0, Theme.Px(6), Theme.Px(18), 0) };
            var save = new FlatButton { Primary = true, Text = L.Get("save", lang) };
            var cancel = new FlatButton { Text = L.Get("cancel", lang) };
            save.Size = cancel.Size = new Size(Theme.Px(120), Theme.Px(40));
            foot.Controls.Add(cancel); foot.Controls.Add(save); save.TabIndex = 0; cancel.TabIndex = 1;
            save.Click += (s, e) => Save();
            cancel.Click += (s, e) => { DialogResult = DialogResult.Cancel; Close(); };
            AcceptButton = save; CancelButton = cancel;
            // Docking runs from the last control added to the first.
            Controls.Add(foot); Controls.Add(paths); Controls.Add(middle); Controls.Add(basic);
            basic.TabIndex = 0; middle.TabIndex = 1; paths.TabIndex = 2; foot.TabIndex = 3;
            profile.Text = source.Profile; mo2.Text = source.Mo2Root;
            game.Text = source.GameData; backup.Text = source.BackupDir;
            language.SelectedIndex = source.Language == "en" ? 1 : 0;
            play.Enabled = source.Size != 0; play.Checked = source.Play && play.Enabled; ShowAdvanced(false); }
        private static TableLayoutPanel Grid(int rows) {
            var grid = new TableLayoutPanel { Dock = DockStyle.Top, ColumnCount = 3, RowCount = rows,
                Height = Theme.Px(42 * rows + 12), Padding = new Padding(Theme.Px(24), Theme.Px(12), Theme.Px(24), 0) };
            grid.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, Theme.Px(150)));
            grid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            grid.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, Theme.Px(96)));
            for (int i = 0; i < rows; i++) grid.RowStyles.Add(new RowStyle(SizeType.Absolute, Theme.Px(42)));
            return grid; }
        private void ShowAdvanced(bool open) {
            paths.Visible = open; advanced.Glyph = open ? "\uE70E" : "\uE70D";
            ClientSize = new Size(Theme.Px(660), Theme.Px(96 + 48 + 62 + 8 + (open ? 264 : 0))); }
        private void AddLabel(TableLayoutPanel grid, int row, string key) {
            grid.Controls.Add(new Label { Text = L.Get(key, lang), Dock = DockStyle.Fill,
                TextAlign = ContentAlignment.MiddleLeft, ForeColor = Theme.Muted }, 0, row); }
        private void AddField(int row, string key, TextBox text, bool folder) {
            AddLabel(paths, row, key); text.AccessibleName = L.Get(key, lang);
            text.BorderStyle = BorderStyle.FixedSingle; text.BackColor = Theme.Surface; text.ForeColor = Theme.Text;
            text.Dock = DockStyle.Fill; text.Margin = new Padding(0, Theme.Px(7), Theme.Px(7), 0);
            paths.Controls.Add(text, 1, row); if (folder) {
                var browse = new FlatButton { Text = L.Get("browse", lang), Dock = DockStyle.Fill,
                    AccessibleName = L.Get("browse", lang) + " " + L.Get(key, lang) };
                browse.Click += (s, e) => { using (var picker = new FolderBrowserDialog()) {
                        picker.Description = L.Get(key, lang);
                        if (Directory.Exists(text.Text)) picker.SelectedPath = text.Text;
                        if (picker.ShowDialog(this) == DialogResult.OK) text.Text = picker.SelectedPath; } };
                paths.Controls.Add(browse, 2, row); } }
        private void Save() {
            string name = profile.Text.Trim(); if (name.Length == 0 || name == "." || name == ".." ||
                name.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
                name.EndsWith(".") || name.Contains("/") || name.Contains("\\")) {
                ShowAdvanced(true); MessageBox.Show(this, L.Get("badProfile", lang), "Dragon Break Workshop"); return; }
            if (selectedSize < initial.Size) {
                int affected = 0;
                foreach (var tier in tierCounts)
                    if (tier.Key > selectedSize && tier.Key <= initial.Size)
                        affected += tier.Value;
                string warning = lang == "zh" ?
                    "從 " + (initial.Size == 0 ? "Smoke test" : initial.Size.ToString()) + " 縮小至 " + (selectedSize == 0 ? "Smoke test" : selectedSize.ToString()) +
                    " 將停用約 " + affected + " 個模組。確切名單將列於 go 日誌。確定繼續？" :
                    "Reduce size from " + (initial.Size == 0 ? "Smoke test" : initial.Size.ToString()) + " to " + (selectedSize == 0 ? "Smoke test" : selectedSize.ToString()) +
                    "? This disables about " + affected + " mods. The go log lists exact names. Continue?";
                if (MessageBox.Show(this, warning, "Dragon Break Workshop",
                    MessageBoxButtons.YesNo, MessageBoxIcon.Warning) != DialogResult.Yes) return;
            }
            Result = new LauncherSettings { Profile = name, Mo2Root = mo2.Text.Trim(),
                GameData = game.Text.Trim(), BackupDir = backup.Text.Trim(),
                Language = language.SelectedIndex == 1 ? "en" : "zh", Play = selectedSize != 0 && play.Checked,
                Size = selectedSize, Service = initial.Service, ServiceAutostart = startup.Checked,
                Problem = initial.Problem }; // Save then backs up the files
            DialogResult = DialogResult.OK; Close(); } }
    internal sealed partial class LauncherForm : Form {
        [DllImport("dwmapi.dll")] private static extern int DwmSetWindowAttribute(
            IntPtr window, int attribute, ref int value, int size);
        private const int LogKeep = 2000, LinesPerTick = 300, MillisecondsPerTick = 15;
        private readonly string root;
        private LauncherSettings settings; private StageTracker stages = new StageTracker();
        private Process child;
        private volatile Process reading; // only this run's output is accepted
        private ManualResetEventSlim outDone, errDone;
        private int? exitCode; // set once the run has ended; the last lines are still shown first
        private StreamWriter output;
        private readonly object outputLock = new object();
        private int logLines, logUnavailableSeen, exitCallbackFailed;
        private bool stopping, closeAfterStop, finished, searchingPython, forcedKill, logOpen, noticeShown, bannerShown;
        private readonly bool previewing, hideOnClose;
        private string logPath, lastMessage = "", lastSnapshot = "", outcome, sizeStateError, restorePath;
        private readonly Stopwatch elapsed = new Stopwatch();
        private readonly object queueLock = new object();
        private readonly Queue<string> pending = new Queue<string>(), recent = new Queue<string>();
        private readonly System.Windows.Forms.Timer refresh = new System.Windows.Forms.Timer();
        private readonly StatusDisplay status = new StatusDisplay();
        private readonly StageRail rail = new StageRail();
        private readonly SmoothProgressBar progress = new SmoothProgressBar();
        private readonly HeroButton start = new HeroButton();
        private readonly SubtleButton options = new SubtleButton(), tools = new SubtleButton(), nexus = new SubtleButton(),
                                      logToggle = new SubtleButton(), logs = new SubtleButton();
        private readonly StatusBadge health = new StatusBadge(), hardware = new StatusBadge(), models = new StatusBadge();
        private readonly ContextMenuStrip menu = new ContextMenuStrip(); private string toolCommand;
        private readonly ToolStripMenuItem addMods = new ToolStripMenuItem(), serviceToggle = new ToolStripMenuItem();
        private readonly ToolTip tips = new ToolTip();
        private readonly CardPanel hero = new CardPanel { Accent = true, Dock = DockStyle.Fill };
        private readonly TableLayoutPanel shell = Table(1, 6), header = Table(3, 1), stack = Table(1, 8),
                                          banner = Table(2, 1), badges = Table(3, 1), drawer = Table(3, 1);
        private readonly Label count = Caption(ContentAlignment.TopCenter), bannerText = Caption(ContentAlignment.MiddleLeft),
                               logSummary = Caption(ContentAlignment.MiddleLeft), notice = Caption(ContentAlignment.MiddleLeft);
        private readonly RichTextBox log = new RichTextBox();
        private readonly VerificationRunner service;
        private readonly GoGate gate;
        private bool allowClosingAfterManualStop;
        private bool? healthy; // null until a health check has reported
        internal bool ManualRunning { get { return child != null || searchingPython; } }
        private static TableLayoutPanel Table(int columns, int rows) {
            var table = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = columns, RowCount = rows, Margin = Padding.Empty };
            for (int i = 0; i < columns; i++) table.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100f / columns));
            for (int i = 0; i < rows; i++) table.RowStyles.Add(new RowStyle(SizeType.Percent, 100f / rows));
            Theme.EnableDoubleBuffer(table); return table; }
        private static Label Caption(ContentAlignment align) { return new Label { Dock = DockStyle.Fill, TextAlign = align,
            ForeColor = Theme.Muted, AutoEllipsis = true, UseMnemonic = false, Margin = Padding.Empty }; }
        internal LauncherForm(string repository, bool preview = false,
                              VerificationRunner background = null, GoGate ownership = null,
                              bool serviceWindow = false) {
            root = repository; previewing = preview; service = background;
            gate = ownership ?? new GoGate(); hideOnClose = serviceWindow;
            settings = preview ? new LauncherSettings() :
                       LauncherSettings.Load(root, LauncherSettings.UserFile);
            if (!preview) {
                try { settings.Size = SizeListing.ProfileSize(settings); }
                catch (InvalidDataException ex) { sizeStateError = ex.Message; }
                catch (IOException ex) { sizeStateError = ex.Message; }
                catch (UnauthorizedAccessException ex) { sizeStateError = ex.Message; }
                catch (ArgumentException ex) { sizeStateError = ex.Message; } // a path in the settings is malformed
            }
            Text = BuildInfo.DisplayName; BackColor = Theme.Bg; ForeColor = Theme.Text; DoubleBuffered = true;
            Icon = DragonMascot.CreateIcon(); AutoScaleMode = AutoScaleMode.None; StartPosition = FormStartPosition.CenterScreen;
            rail.Tracker = stages; options.Glyph = "\uE713"; tools.Glyph = "\uE712";
            header.Controls.Add(new Heading(), 0, 0); header.Controls.Add(options, 1, 0); header.Controls.Add(tools, 2, 0);
            banner.Controls.Add(bannerText, 0, 0); banner.Controls.Add(nexus, 1, 0); bannerText.ForeColor = Theme.Gold;
            stack.BackColor = Theme.Card; stack.Controls.Add(status, 0, 1); stack.Controls.Add(rail, 0, 2);
            stack.Controls.Add(progress, 0, 3); stack.Controls.Add(count, 0, 4);
            stack.Controls.Add(start, 0, 5); stack.Controls.Add(banner, 0, 6); hero.Controls.Add(stack);
            badges.Controls.Add(health, 0, 0); badges.Controls.Add(hardware, 1, 0); badges.Controls.Add(models, 2, 0);
            drawer.Controls.Add(logToggle, 0, 0); drawer.Controls.Add(logSummary, 1, 0); drawer.Controls.Add(logs, 2, 0);
            foreach (Control c in new Control[] { options, tools, nexus, logToggle, logs, health, hardware, models }) c.Dock = DockStyle.Fill;
            start.Anchor = AnchorStyles.None; progress.Dock = DockStyle.Fill; notice.ForeColor = Theme.Err;
            log.ReadOnly = true; log.WordWrap = false; log.ScrollBars = RichTextBoxScrollBars.Both;
            log.BorderStyle = BorderStyle.None; log.BackColor = Theme.Card; log.ForeColor = Theme.Text;
            log.Dock = DockStyle.Fill; log.DetectUrls = false; log.Margin = Padding.Empty;
            shell.Controls.Add(header, 0, 0); shell.Controls.Add(notice, 0, 1); shell.Controls.Add(hero, 0, 2);
            shell.Controls.Add(badges, 0, 3); shell.Controls.Add(drawer, 0, 4); shell.Controls.Add(log, 0, 5);
            Controls.Add(shell); AcceptButton = start; ActiveControl = start;
            shell.TabIndex = 0; hero.TabIndex = 0; header.TabIndex = 1; badges.TabIndex = 2; drawer.TabIndex = 3; log.TabIndex = 4;
            start.Click += (s, e) => { if (child == null) StartRun(); else StopRun(true); };
            options.Click += (s, e) => OpenSettings(); logs.Click += (s, e) => OpenFolder();
            tools.Click += (s, e) => menu.Show(tools, 0, tools.Height);
            nexus.Click += (s, e) => OpenDownloadPage(); logToggle.Click += (s, e) => ToggleLog();
            health.Click += (s, e) => StartRun("doctor"); models.Click += (s, e) => OpenModels();
            hardware.Click += (s, e) => { if (Confirmed("askOptimize", null)) StartRun("optimize"); };
            addMods.Click += (s, e) => OpenAddMods(); ConfigureVerificationToggle();
            menu.ShowImageMargin = false; menu.ShowCheckMargin = false; menu.BackColor = Theme.Surface;
            menu.Renderer = new ToolStripProfessionalRenderer(new MenuColors());
            Size = new Size(Theme.Px(980), Theme.Px(680)); UpdateLabels(); SetStatus(L.Get("ready", settings.Language));
            refresh.Interval = 100; refresh.Tick += (s, e) => FlushPending(); refresh.Start();
            ShowSettingsNotice();
            ServiceChanged(); if (sizeStateError != null) { start.Enabled = false; health.Enabled = false; hardware.Enabled = false;
                addMods.Enabled = false; tools.Enabled = false;
                SetStatus("INVALID modops-size.json — Start/Add disabled"); }
            FormClosing += OnClosingRun;
            FormClosed += (s, e) => { refresh.Stop(); refresh.Dispose(); menu.Dispose(); tips.Dispose(); };
            Shown += (s, e) => {
                try { int dark = 1; DwmSetWindowAttribute(Handle, 20, ref dark, 4); }
                catch (DllNotFoundException) { } catch (EntryPointNotFoundException) { }
                // Task Scheduler can take 45 s; the window is already usable meanwhile.
                if (!previewing && !hideOnClose) StartupTask.PrepareProcessAsync(root, false, error => PostUi(ServiceChanged));
                if (sizeStateError != null) MessageBox.Show(this, sizeStateError,
                    "Dragon Break Workshop", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }; }
        // Every size and font: runs at start, on a language change and on WM_DPICHANGED.
        private void ApplyMetrics() {
            string family = Theme.BodyFamily(settings.Language); Rectangle area = Screen.PrimaryScreen.WorkingArea;
            SuspendLayout(); shell.SuspendLayout(); Font = Theme.Font(family, 10); menu.Font = Font;
            MinimumSize = new Size(Math.Min(Theme.Px(880), area.Width), Math.Min(Theme.Px(640), area.Height));
            shell.Padding = new Padding(Theme.Px(20), Theme.Px(6), Theme.Px(20), Theme.Px(12));
            hero.Padding = new Padding(Theme.Px(20), Theme.Px(14), Theme.Px(20), Theme.Px(14));
            hero.Margin = new Padding(Theme.Px(3), 0, Theme.Px(3), 0); log.Margin = hero.Margin;
            Columns(header, 0, 52, 52); Columns(banner, 0, 190); Columns(drawer, 150, 0, 210);
            Rows(stack, 0, 40, 48, 20, 24, 78, 0, 0);
            options.Margin = tools.Margin = new Padding(Theme.Px(2), Theme.Px(14), Theme.Px(2), Theme.Px(14));
            nexus.Margin = logToggle.Margin = logs.Margin = new Padding(0, Theme.Px(3), 0, Theme.Px(3));
            badges.Margin = new Padding(0, Theme.Px(9), 0, Theme.Px(5));
            health.Margin = hardware.Margin = models.Margin = Padding.Empty;
            progress.Margin = new Padding(Theme.Px(24), Theme.Px(6), Theme.Px(24), Theme.Px(6));
            start.Size = new Size(Theme.Px(300), Theme.Px(70)); start.Font = Theme.Font(family, 15, FontStyle.Bold);
            foreach (var button in new[] { options, tools, nexus, logToggle, logs }) button.Font = Font;
            count.Font = logSummary.Font = Theme.Font(family, 9); logSummary.Padding = new Padding(Theme.Px(10), 0, Theme.Px(10), 0);
            log.Font = Theme.Font("Consolas", 9.5f); logLines = 0; if (logOpen) AppendLog(recent);
            Arrange(); shell.ResumeLayout(); ResumeLayout(true); Invalidate(true); }
        // Logical pixels; 0 takes an equal share of what is left.
        private static void Columns(TableLayoutPanel table, params int[] widths) {
            for (int i = 0; i < widths.Length; i++) table.ColumnStyles[i] = widths[i] == 0 ?
                new ColumnStyle(SizeType.Percent, 100) : new ColumnStyle(SizeType.Absolute, Theme.Px(widths[i])); }
        private static void Rows(TableLayoutPanel table, params int[] heights) {
            for (int i = 0; i < heights.Length; i++) table.RowStyles[i] = heights[i] == 0 ?
                new RowStyle(SizeType.Percent, 100) : new RowStyle(SizeType.Absolute, Theme.Px(heights[i])); }
        private void Arrange() {
            bool needNexus = stages.MissingNexus; shell.SuspendLayout();
            banner.Visible = bannerShown = needNexus; log.Visible = logOpen; notice.Visible = noticeShown;
            stack.RowStyles[6] = new RowStyle(SizeType.Absolute, needNexus ? Theme.Px(48) : 0);
            Rows(shell, 72, 30, logOpen ? (needNexus ? 288 : 240) : 0, 78, 44, 0);
            if (!noticeShown) shell.RowStyles[1] = new RowStyle(SizeType.Absolute, 0);
            if (!logOpen) shell.RowStyles[5] = new RowStyle(SizeType.Absolute, 0);
            shell.ResumeLayout(true); }
        private void UpdateLabels() { string lang = settings.Language; ApplyMetrics();
            rail.Language = status.Language = lang; rail.Invalidate(); status.Invalidate();
            start.Text = L.Get(child != null || previewing && stages.Active >= 0 ? "stop" : finished && stages.Failed && toolCommand == null ? "retry" : "start", lang);
            start.AccessibleName = start.Text;
            options.AccessibleName = L.Get("settings", lang); tools.AccessibleName = L.Get("more", lang);
            tips.SetToolTip(options, options.AccessibleName); tips.SetToolTip(tools, tools.AccessibleName);
            nexus.Text = L.Get("openPage", lang); bannerText.Text = L.Get("nexus", lang);
            logs.Text = L.Get("openLogs", lang); logToggle.Text = L.Get("log", lang); logToggle.Glyph = logOpen ? "\uE70D" : "\uE70E";
            health.Title = L.Get("health", lang); ShowHealth();
            hardware.Title = L.Get("hardware", lang); hardware.SetStatus(StatusKind.Muted, L.Get("hardwareAuto", lang));
            models.Title = L.Get("aiModels", lang); models.SetStatus(StatusKind.Muted, L.Get("manage", lang));
            tips.SetToolTip(health, L.Get("doctor", lang)); tips.SetToolTip(hardware, L.Get("optimize", lang));
            tips.SetToolTip(models, L.Get("models", lang)); addMods.Text = L.Get("addMods", lang); RefreshToggleLabel();
            menu.Items.Clear(); menu.Items.Add(addMods);
            foreach (string key in ToolKeys) if (key != "doctor" && key != "optimize") // these two are badges
                menu.Items.Add(ToolLabel(key, lang).Replace("&", "&&"), null, (s, e) => StartRun(key)).ToolTipText = key == "update" ? L.Get("updateRenewTip", lang) : null;
            menu.Items.Add(L.Get("restore", lang), null, (s, e) => RestoreSnapshot());
            menu.Items.Add(new ToolStripSeparator()); menu.Items.Add(serviceToggle);
            menu.Items.Add(L.Get("openLogs", lang), null, (s, e) => OpenFolder());
            foreach (ToolStripItem item in menu.Items) { item.ForeColor = Theme.Text; item.Padding = new Padding(0, Theme.Px(4), 0, Theme.Px(4)); }
            if (lastMessage.Length == 0) logSummary.Text = L.Get("empty", lang); }
        private void ShowHealth() {
            health.SetStatus(healthy == null ? StatusKind.Muted : healthy.Value ? StatusKind.Ok : StatusKind.Err,
                L.Get(healthy == null ? "notChecked" : healthy.Value ? "healthy" : "unhealthy", settings.Language)); }
        private void ShowNotice(string value) { notice.Text = value; tips.SetToolTip(notice, value);
            noticeShown = true; Arrange(); }
        private void OpenModels() { string lang = settings.Language;
            using (var dialog = new ModelsDialog(settings, root, lang)) dialog.ShowDialog(this); }
        private bool Confirmed(string key, string detail) {
            return MessageBox.Show(this, L.Get(key, settings.Language) + (detail == null ? "" : "\n" + detail),
                L.Get("warning", settings.Language), MessageBoxButtons.YesNo, MessageBoxIcon.Warning) == DialogResult.Yes; }
        private string SizeName { get { return settings.Size == 0 ? "Smoke test" : settings.Size.ToString(); } }
        private void SetStatus(string value) { status.Set(value + " · " + SizeName, "", ""); }
        private void RunningStatus() {
            status.Set(toolCommand != null ? ToolLabel(toolCommand, settings.Language) + " " :
                           L.Get("running", settings.Language) + " " + SizeName + ": ",
                       toolCommand != null ? "" : L.Get("stage" + Math.Max(0, stages.Active), settings.Language),
                       "   " + (elapsed.IsRunning ? elapsed.Elapsed.ToString(@"hh\:mm\:ss") : "00:00:00")); }
        private void OpenFolder() { string path = Path.Combine(root, "logs"); Directory.CreateDirectory(path);
            Process.Start(new ProcessStartInfo(path) { UseShellExecute = true }); }
        private void OpenDownloadPage() {
            string ignored = null; // an unreadable file only costs the custom folder and browser
            var local = JsonStore.ReadOrDefault(Path.Combine(root, "config", "local-settings.json"), ref ignored);
            object configured;
            string folder = local.TryGetValue("downloads_dir", out configured) && configured is string
                && !String.IsNullOrWhiteSpace((string)configured)
                ? (string)configured : Path.Combine(settings.Mo2Root, "downloads");
            string path = Path.Combine(folder, "modops-nexus-click.html"); if (!File.Exists(path)) {
                MessageBox.Show(this, L.Get("logMissing", settings.Language), "Dragon Break Workshop"); return; }
            object browser; string exe = Environment.GetEnvironmentVariable("MODOPS_BROWSER");
            if (String.IsNullOrWhiteSpace(exe) && local.TryGetValue("browser", out browser) && browser is string) exe = (string)browser;
            if (!String.IsNullOrWhiteSpace(exe) && Regex.IsMatch(exe, @"^([A-Za-z]:\\|\\\\).+\.exe$", RegexOptions.IgnoreCase) && File.Exists(exe)) { try {
                Process.Start(new ProcessStartInfo(exe, "\"" + new Uri(path).AbsoluteUri + "\"") { UseShellExecute = false }); return; } catch (Exception) { } }
            Process.Start(new ProcessStartInfo(path) { UseShellExecute = true }); }
        private void ToggleLog() {
            logOpen = !logOpen; logToggle.Glyph = logOpen ? "\uE70D" : "\uE70E"; Arrange();
            if (logOpen) { logLines = 0; AppendLog(recent); } }
        private static string Q(string value) {
            return "\"" + value.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\""; }
        private void PostUi(Action action) { try { if (IsHandleCreated && !IsDisposed) BeginInvoke(action); }
            catch (ObjectDisposedException) { } catch (InvalidOperationException) { } }
        internal static readonly string[] ToolKeys = { "doctor", "optimize", "update", "tierExpand" };
        internal static string ToolLabel(string key, string lang) { return L.Get(key == "update" ? "updateRenew" : key, lang); }
        internal static int NextTier(int size) { return Math.Min(10000, Math.Max(2000, size + 500)); }
        internal static string ToolArgs(string key, string profile, int size) { string p = " --profile " + Q(profile);
            if (key == "doctor") return "doctor" + p; if (key == "optimize") return "optimize" + p + " --apply";
            if (key == "update") return "update" + p + " --apply" + " --include-tools" + " --renew";
            if (key == "tierExpand") { int target = size >= 2000 ? Math.Min(10000, size) : NextTier(size);  // 2000+ refills its own tier
                return "tier-expand" + p + " --curate-to " + target + " --include-tier-upgrades --zero-full-slots --apply"; }
            throw new ArgumentException("unknown tool " + key); }
        // tool: a maintenance subcommand from ToolKeys; null runs go.
        private void StartRun(string tool = null) { if (child != null || searchingPython) return;
            if (!gate.TryClaim("manual")) {
                SetStatus("手動執行等待自動驗證結束"); return;
            }
            if (!File.Exists(Path.Combine(root, "tools", "modops.py"))) {
                gate.Release("manual");
                MessageBox.Show(this, L.Get("badRepo", settings.Language), "Dragon Break Workshop"); return; }
            toolCommand = tool; searchingPython = true; start.Enabled = false; ThreadPool.QueueUserWorkItem(delegate {
                string[] python = null; string bootstrapError = null;
                try { python = PythonBootstrap.Ensure(root, message => PostUi(() => SetStatus(message))); }
                catch (Exception ex) { bootstrapError = ex.Message; }
                PostUi(() => {
                    searchingPython = false; start.Enabled = true;
                    if (python == null) {
                        gate.Release("manual");
                        MessageBox.Show(this, bootstrapError ?? L.Get("noPython", settings.Language),
                                        "Dragon Break Workshop");
                        ServiceChanged();
                    } else Launch(python); }); }); } private void Launch(string[] python) {
            Program.ResetThreadExceptionDialog();
            bool stdoutReaderStarted = false, stderrReaderStarted = false;
            stages = new StageTracker(); rail.Tracker = stages; exitCode = null; outcome = null;
            finished = false; stopping = false; closeAfterStop = false; forcedKill = false;
            logUnavailableSeen = 0; exitCallbackFailed = 0; noticeShown = false;
            logLines = 0; log.Clear(); recent.Clear(); lastMessage = ""; lastSnapshot = ""; elapsed.Reset();
            if (toolCommand == "doctor") healthy = null;
            ShowProgress();
            try {
                string folder = Path.Combine(root, "logs");
                logPath = Path.Combine(folder, (toolCommand ?? "go") + "-" +
                    DateTime.Now.ToString("yyyyMMdd-HHmmss") + ".log");
                try {
                    Directory.CreateDirectory(folder);
                    output = new StreamWriter(logPath, false, new UTF8Encoding(false)) {
                        AutoFlush = true, NewLine = "\n"
                    };
                }
                catch (IOException ex) { LogFileUnavailable(ex); }
                catch (UnauthorizedAccessException ex) { LogFileUnavailable(ex); }
                var psi = new ProcessStartInfo(python[0], toolCommand != null ? python[1] + PythonCache.Flag + "-B -u tools/modops.py " + // -B still reads the cache
                    (toolCommand == "restore" ? "restore --snapshot " + AddModsDialog.Quote(restorePath) :
                     ToolArgs(toolCommand, settings.Profile, settings.Size)) :
                    python[1] + PythonCache.Flag + "-u tools/modops_bootstrap.py go --profile " + Q(settings.Profile) +
                    " --size " + (settings.Size == 0 ? "smoke" : settings.Size.ToString()) + (settings.Play && settings.Size != 0 ? " --play" : ""));
                psi.WorkingDirectory = root; psi.UseShellExecute = false;
                psi.CreateNoWindow = true; psi.RedirectStandardOutput = true;
                psi.RedirectStandardError = true; psi.StandardOutputEncoding = Encoding.UTF8;
                psi.StandardErrorEncoding = Encoding.UTF8;
                psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
                child = new Process { StartInfo = psi, EnableRaisingEvents = true }; Process mine = child;
                ManualResetEventSlim outEnd = outDone = new ManualResetEventSlim(), errEnd = errDone = new ManualResetEventSlim();
                reading = mine;
                mine.OutputDataReceived += (sender, line) => {
                    if (line.Data == null) outEnd.Set(); else if (reading == mine) AcceptLine(line.Data); };
                mine.ErrorDataReceived += (sender, line) => {
                    if (line.Data == null) errEnd.Set(); else if (reading == mine) AcceptLine(line.Data); };
                mine.Exited += (sender, e) => AwaitExit(mine, outEnd, errEnd);
                mine.Start();
                try { OwnedJob.Assign(mine); } catch {
                    try { if (!mine.HasExited) { mine.Kill(); mine.WaitForExit(5000); } }
                    catch (InvalidOperationException) { }
                    throw; // fail closed rather than running without a kill-on-close Job.
                }
                mine.BeginOutputReadLine();
                stdoutReaderStarted = true;
                mine.BeginErrorReadLine();
                stderrReaderStarted = true;
                elapsed.Start(); UpdateLabels(); ShowProgress(); RunningStatus();
                options.Enabled = false; health.Enabled = false; hardware.Enabled = false; models.Enabled = false;
                addMods.Enabled = false; tools.Enabled = false;
            }
            catch (Exception ex) {
                bool alive = false;
                try { alive = child != null && !child.HasExited; }
                catch (InvalidOperationException) { }
                if (alive) {
                    if (OwnedJob.HasOwnedProcess &&
                            !MustStopUnreadPipes(stdoutReaderStarted, stderrReaderStarted)) {
                        // Both async pipes are drained; a later UI failure
                        // must not kill a still healthy owned go.
                        SetStatus("launcher UI unavailable; go is still running");
                        MessageBox.Show(this, "go is still running. " + ex.Message,
                                        "Dragon Break Workshop");
                    }
                    else {
                        // Incomplete stdout/stderr setup can deadlock Python
                        // on a full pipe. Stop fail-closed, with a restore hint.
                        forcedKill = true;
                        StopRun(false);
                        MessageBox.Show(this, "go startup incomplete; stopping run.\n" +
                            ex.Message + "\n" + RollbackWarningText(),
                            "Dragon Break Workshop", MessageBoxButtons.OK,
                            MessageBoxIcon.Warning);
                    }
                    return;
                }
                // This branch is reached only when there is no live go.
                OwnedJob.Close();
                CloseLogWriter();
                if (child != null) { child.Dispose(); child = null; }
                if (gate.Holder == "manual") gate.Release("manual");
                stages.Fail();
                UpdateLabels();
                outcome = L.Get("failed", settings.Language) + ": " + stages.FailureStage; SetStatus(outcome); ShowProgress();
                MessageBox.Show(this, ex.Message, "Dragon Break Workshop");
            }
        }
        // Runs on a pool thread. A surviving grandchild can hold the redirected pipes
        // open for ever, so the run ends at most five seconds after its process.
        private void AwaitExit(Process run, ManualResetEventSlim outEnd, ManualResetEventSlim errEnd) {
            int code = -1; bool ended = false, held = false;
            try {
                held = !GoStop.WaitProcessAndStreams(run, outEnd, errEnd, 5000);
                ended = run.HasExited; code = run.ExitCode;
            } catch (Exception) { }
            // Never report a live go as finished; the UI timer tries again.
            if (!ended) { PostUi(() => { if (child == run) exitCallbackFailed = 1; }); return; }
            if (reading != run) return; // a stale retry must not touch a newer run
            if (held) AcceptLine("[launcher] output pipes still held after exit; this log may be incomplete");
            reading = null;
            PostUi(() => { if (child == run) { exitCode = code; refresh.Interval = 15; FlushPending(); } });
        }
        private void AcceptLine(string line) {
            if (line == null) return;
            WriteLogLine(line);
            lock (queueLock) pending.Enqueue(line);
        }
        private void LogFileUnavailable(Exception error) {
            StreamWriter bad;
            lock (outputLock) {
                bad = output;
                output = null; // Never write this run's logfile again.
            }
            if (bad != null) {
                try { bad.Dispose(); }
                catch (IOException) { }
                catch (ObjectDisposedException) { }
            }
            if (Interlocked.Exchange(ref logUnavailableSeen, 1) != 0) return;
            string reason = error.Message.Replace("\r", " ").Replace("\n", " ");
            string bannerLine = "log file unavailable: " + reason;
            lock (queueLock) pending.Enqueue("[launcher] " + bannerLine);
            Action show = () => {
                if (IsDisposed) return;
                ShowNotice(bannerLine);
            };
            if (InvokeRequired) PostUi(show);
            else show();
        }
        internal string PreviewLogWriteFailure() {
            if (!previewing) throw new InvalidOperationException("preview-only test");
            LogFileUnavailable(new IOException("synthetic disk full"));
            return notice.Text;
        }
        // Lines still queued after one timer tick, then lines kept after draining all of them.
        internal int[] PreviewFlood(int lines) {
            for (int i = 0; i < lines; i++) AcceptLine("[install] existing Flood " + i);
            FlushPending(); int left = pending.Count;
            while (pending.Count > 0) FlushPending();
            return new[] { left, recent.Count, log.TextLength };
        }
        internal int PreviewLogFailureCount { get { return logUnavailableSeen; } }
        internal string PreviewNotice { get { return notice.Text; } }
        internal void PreviewRefreshLabels() { UpdateLabels(); }
        internal void PreviewLine(string line) { FeedLine(line); ShowProgress(); }
        internal void ReportUiException(string message) {
            if (IsDisposed) return;
            string reason = (message ?? "unknown").Replace("\r", " ").Replace("\n", " ");
            ShowNotice("launcher UI failure: " + reason); SetStatus(notice.Text);
        }
        internal static bool MustStopUnreadPipes(bool stdoutStarted, bool stderrStarted) {
            return !stdoutStarted || !stderrStarted;
        }
        private void WriteLogLine(string line) {
            Exception failure = null;
            lock (outputLock) {
                if (output == null) return;
                try { output.WriteLine(line); }
                catch (IOException ex) { failure = ex; }
                catch (UnauthorizedAccessException ex) { failure = ex; }
            }
            if (failure != null) LogFileUnavailable(failure);
        }
        private void CloseLogWriter(int? exitCode = null) {
            Exception failure = null;
            lock (outputLock) {
                StreamWriter closing = output;
                output = null;
                if (closing != null) {
                    try {
                        if (exitCode.HasValue)
                            closing.WriteLine("[launcher] exit=" + exitCode.Value);
                    }
                    catch (IOException ex) { failure = ex; }
                    catch (UnauthorizedAccessException ex) { failure = ex; }
                    try { closing.Dispose(); }
                    catch (IOException ex) { if (failure == null) failure = ex; }
                    catch (ObjectDisposedException) { }
                }
            }
            if (failure != null) LogFileUnavailable(failure);
        }
        // One timer tick. The cap keeps the window responsive under a log flood.
        private void FlushPending() {
            Stopwatch clock = Stopwatch.StartNew(); var batch = new List<string>(); bool drained = false;
            while (batch.Count < LinesPerTick && clock.ElapsedMilliseconds < MillisecondsPerTick) {
                string line;
                lock (queueLock) {
                    if (pending.Count == 0) { drained = true; break; }
                    line = pending.Dequeue();
                }
                batch.Add(FeedLine(line));
            }
            if (batch.Count > 0) { ShowProgress(); if (logOpen) AppendLog(batch); }
            else if (child != null && !finished && !StageFailed && !stopping) RunningStatus();
            if (exitCode.HasValue && drained) { RunFinished(exitCode.Value); return; }
            if (child != null && !finished && Interlocked.Exchange(ref exitCallbackFailed, 0) != 0) {
                Process run = child; ManualResetEventSlim outEnd = outDone, errEnd = errDone;
                ThreadPool.QueueUserWorkItem(delegate { AwaitExit(run, outEnd, errEnd); });
            }
        }
        private string FeedLine(string line) {
            stages.Feed(line);
            if (line.StartsWith("[snapshot] ", StringComparison.OrdinalIgnoreCase)) {
                string path = line.Substring(11);
                int index = path.LastIndexOf(" (", StringComparison.Ordinal);
                lastSnapshot = index < 0 ? path : path.Substring(0, index); }
            if (line.StartsWith("[doctor] ready to play: ", StringComparison.Ordinal)) {
                healthy = line.StartsWith("[doctor] ready to play: YES", StringComparison.Ordinal); ShowHealth(); }
            if (line.Length > 2000) line = line.Substring(0, 2000) + "…"; // the log file has the full line
            recent.Enqueue(line); if (recent.Count > LogKeep) recent.Dequeue();
            return lastMessage = line; }
        // Maintenance tools have no go stages, so an ERROR line of theirs names none.
        private bool StageFailed { get { return stages.Failed && toolCommand == null; } }
        private void ShowProgress() {
            bool active = child != null && !finished, installing = stages.Active == 2 && stages.Total > 0;
            logSummary.Text = lastMessage.Length > 0 ? lastMessage : L.Get("empty", settings.Language); rail.Invalidate();
            progress.Indeterminate = active && !installing && !stages.Failed; progress.Running = active;
            progress.Value = finished && !stages.Failed && !stopping ? 100 : stages.Total > 0 ? 100f * stages.InstallProgress / stages.Total : 0;
            count.Text = stages.InstalledCount == 0 && !installing ? "" :
                L.Get("install", settings.Language) + "  " + stages.InstallProgress + " / " + (stages.Total > 0 ? stages.Total.ToString() : "—");
            if (bannerShown != stages.MissingNexus) Arrange();
            if (StageFailed) status.Set(L.Get("failed", settings.Language) + ": ", stages.FailureStage, "");
            else if (active || previewing && stages.Active >= 0) RunningStatus(); }
        private static Color LineColor(string line) {
            if (line.IndexOf("ERROR", StringComparison.OrdinalIgnoreCase) >= 0) return Look.Failure;
            if (line.IndexOf("WARNING", StringComparison.OrdinalIgnoreCase) >= 0) return Look.Brass;
            if (line.IndexOf("PASS", StringComparison.OrdinalIgnoreCase) >= 0 ||
                line.IndexOf("BOOTED", StringComparison.OrdinalIgnoreCase) >= 0) return Look.Success;
            return Look.Text; }
        private void AppendLog(IReadOnlyCollection<string> lines) {
            Theme.SetRedraw(log, false);
            try {
                // Refill from the newest lines instead of trimming: deleting text
                // from a read-only RichTextBox beeps and does nothing.
                if (logLines == 0 || logLines + lines.Count > LogKeep * 2) { log.Clear(); logLines = 0; lines = recent; }
                if (lines.Count == 0) return;
                log.Select(log.TextLength, 0); log.SelectedRtf = ToRtf(lines, log.Font); logLines += lines.Count;
                log.Select(log.TextLength, 0); log.ScrollToCaret();
            } finally { Theme.SetRedraw(log, true); } }
        // One RTF block per batch: colouring runs one by one took up to 300 ms.
        private static string ToRtf(IEnumerable<string> lines, Font font) {
            var colors = new[] { Look.Text, Look.Brass, Look.Success, Look.Failure };
            var rtf = new StringBuilder("{\\rtf1\\ansi\\uc1{\\fonttbl{\\f0 " + font.Name + ";}}{\\colortbl;");
            foreach (Color c in colors) rtf.AppendFormat("\\red{0}\\green{1}\\blue{2};", c.R, c.G, c.B);
            rtf.Append("}\\f0\\fs").Append((int)Math.Round(font.SizeInPoints * 2)).Append(' ');
            foreach (string line in lines) {
                rtf.Append("\\cf").Append(Array.IndexOf(colors, LineColor(line)) + 1).Append(' ');
                foreach (char c in line) {
                    if (c == '\\' || c == '{' || c == '}') rtf.Append('\\').Append(c);
                    else if (c > 126) rtf.Append("\\u").Append((int)(short)c).Append('?');
                    else rtf.Append(c < ' ' && c != '\t' ? ' ' : c); }
                rtf.Append("\\par\n"); }
            return rtf.Append('}').ToString(); }
        private void RunFinished(int code) {
            if (finished) return;
            finished = true; exitCode = null; refresh.Interval = 100;
            elapsed.Stop();
            // Exit status and completion must not fail due to logfile I/O.
            CloseLogWriter(code);
            bool stoppedByUser = stopping;
            bool success = code == 0 && (toolCommand != null || stages.Booted) &&
                           !stages.Failed && !stoppedByUser;
            if (!stoppedByUser && (toolCommand == null || !success)) stages.Complete(success);
            // No process remains alive by the time RunFinished is invoked.
            OwnedJob.Close();
            if (child != null) { child.Dispose(); child = null; }
            if (gate.Holder == "manual") gate.Release("manual");
            ShowProgress(); stopping = false;
            outcome = stoppedByUser ? L.Get("stopped", settings.Language) : success ? L.Get("done", settings.Language) :
                L.Get("failed", settings.Language) + ": " + (toolCommand != null ? ToolLabel(toolCommand, settings.Language) : stages.FailureStage);
            SetStatus(outcome);
            start.Enabled = true; options.Enabled = true; health.Enabled = true; hardware.Enabled = true; models.Enabled = true;
            addMods.Enabled = true; tools.Enabled = true;
            UpdateLabels();
            ServiceChanged();
            if (stoppedByUser && forcedKill)
                MessageBox.Show(this, RollbackWarningText(),
                    "Dragon Break Workshop", MessageBoxButtons.OK,
                    MessageBoxIcon.Warning);
            if (closeAfterStop) { closeAfterStop = false; Close(); return; }
            if (success && toolCommand == "update") { string toolNews = null;
                foreach (string line in recent) if (line.StartsWith("[update] tool updates available: ", StringComparison.Ordinal)) toolNews = line;
                if (Confirmed("askRebuild", toolNews) && !IsDisposed) StartRun(); }
        }
        protected override void WndProc(ref Message msg) {
            if (msg.Msg == Program.ActivateMessage) {
                if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
                Show(); Activate(); return; }
            if (msg.Msg == 0x02E0) { // WM_DPICHANGED: moved to a monitor with another scale
                var r = new int[4]; Marshal.Copy(msg.LParam, r, 0, 4);
                Theme.SetDpi((int)(msg.WParam.ToInt64() & 0xFFFF)); ApplyMetrics();
                SetBounds(r[0], r[1], r[2] - r[0], r[3] - r[1]); return; }
            base.WndProc(ref msg); }
    } }
