using System; using System.Collections.Generic; using System.Diagnostics; using System.Drawing;
using System.Drawing.Drawing2D; using System.IO; using System.Runtime.InteropServices; using System.Text;
using System.Text.RegularExpressions; using System.Threading; using System.Windows.Forms;
namespace DragonBreak { internal static class Look {
        internal static readonly Color Background = ColorTranslator.FromHtml("#14161A");
        internal static readonly Color Surface = ColorTranslator.FromHtml("#1E2228");
        internal static readonly Color Line = ColorTranslator.FromHtml("#2E343D");
        internal static readonly Color Text = ColorTranslator.FromHtml("#E6E1D6");
        internal static readonly Color Muted = ColorTranslator.FromHtml("#9A968C");
        internal static readonly Color Brass = ColorTranslator.FromHtml("#C8A96A");
        internal static readonly Color Hover = ColorTranslator.FromHtml("#D9BC82");
        internal static readonly Color Success = ColorTranslator.FromHtml("#7FA36B");
        internal static readonly Color Failure = ColorTranslator.FromHtml("#B5533F");
        internal static Font Body(string language, float size) {
            return new Font(language == "zh" ? "Microsoft JhengHei UI" : "Segoe UI", size); } }
    internal static class L {
        // One bilingual UI string table: Traditional Chinese / English.
        private static readonly Dictionary<string, string[]> Values = new Dictionary<string, string[]> {
            {"tagline",new[]{"讓所有時間線的模組，同時成真","Every mod, one timeline"}},
            {"ready",new[]{"待命","Ready"}}, {"running",new[]{"執行中","Running"}},
            {"done",new[]{"完成","Done"}}, {"failed",new[]{"失敗","Failed"}},
            {"start",new[]{"開始","Start"}}, {"stop",new[]{"停止","Stop"}},
            {"settings",new[]{"設定","Settings"}}, {"openLogs",new[]{"開啟日誌資料夾","Open log folder"}},
            {"addMods",new[]{"加入模組","Add mods"}}, {"toolsMenu",new[]{"維護工具","Tools"}}, {"doctor",new[]{"全系統健檢","Health Check"}},
            {"optimize",new[]{"系統與遊戲最佳化","Optimize"}}, {"update",new[]{"更新模組","Update Mods"}}, {"tierExpand",new[]{"擴充模組規模","Expand Tier"}}, {"models",new[]{"AI 模型與 Harness","AI Models & Harnesses"}},
            {"autoVerify",new[]{"自動驗證","Auto verification"}},
            {"stopVerify",new[]{"停止自動驗證","Stop auto verification"}},
            {"signInService",new[]{"登入 Windows 時自動啟動驗證服務","Start verification service when signing in to Windows"}},
            {"log",new[]{"執行日誌","Run log"}}, {"hide",new[]{"收合","Collapse"}},
            {"show",new[]{"展開","Expand"}}, {"nexus",new[]{"部分 Nexus 檔案尚缺，須由使用者手動下載。","Some Nexus files need manual downloads."}},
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
            {"pending",new[]{"待處理","PENDING"}}, {"active",new[]{"進行中","ACTIVE"}},
            {"complete",new[]{"完成","DONE"}}, {"error",new[]{"失敗","FAILED"}},
            {"stopped",new[]{"已停止","Stopped"}}, {"empty",new[]{"按「開始」即可從零安裝到可遊玩","Press Start to install everything and launch the game"}},
            {"rollback",new[]{"強制停止未執行回復；請檢查並還原下列快照：","A forced stop skips rollback. Inspect and restore this snapshot:"}},
            {"stage0",new[]{"規劃","Plan"}}, {"stage1",new[]{"下載","Download"}},
            {"stage2",new[]{"安裝","Install"}}, {"stage3",new[]{"排序","Sort"}},
            {"stage4",new[]{"修補","Patch"}}, {"stage5",new[]{"翻譯","Translate"}},
            {"stage6",new[]{"測試","Test"}}, {"stage7",new[]{"啟動","Launch"}} };
        internal static string Get(string key, string lang) { string[] pair;
            return Values.TryGetValue(key, out pair) ? pair[lang == "en" ? 1 : 0] : key; } }
    internal sealed class FlatButton : Button { private bool hover; internal Color Fill = Look.Surface;
        internal Color Ink = Look.Text; internal bool Primary, TextOnly; internal FlatButton() {
            FlatStyle = FlatStyle.Flat; FlatAppearance.BorderSize = 0; Cursor = Cursors.Hand; TabStop = true;
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                     ControlStyles.UserPaint, true); }
        private static GraphicsPath Rounded(Rectangle r, int radius) { var path = new GraphicsPath();
            int d = radius * 2; path.AddArc(r.X, r.Y, d, d, 180, 90);
            path.AddArc(r.Right - d, r.Y, d, d, 270, 90); path.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            path.AddArc(r.X, r.Bottom - d, d, d, 90, 90); path.CloseFigure(); return path; }
        protected override void OnPaint(PaintEventArgs e) {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias; if (TextOnly) {
                e.Graphics.Clear(Parent == null ? Look.Surface : Parent.BackColor);
                TextRenderer.DrawText(e.Graphics, Text, Font, ClientRectangle,
                    hover ? Look.Brass : Look.Muted, TextFormatFlags.HorizontalCenter |
                    TextFormatFlags.VerticalCenter); return; }
            var rect = new Rectangle(1, 1, Math.Max(5, Width - 3), Math.Max(5, Height - 3));
            using (var shape = Rounded(rect, 4))
            using (var brush = new SolidBrush(Primary ? (hover ? Look.Hover : Look.Brass) :
                                                      (hover ? Look.Line : Fill)))
            using (var pen = new Pen(Primary ? Look.Brass : Look.Line)) { e.Graphics.FillPath(brush, shape);
                e.Graphics.DrawPath(pen, shape); }
            TextRenderer.DrawText(e.Graphics, Text, Font, ClientRectangle, Primary ? Look.Background : Ink,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter |
                TextFormatFlags.EndEllipsis); if (Focused) ControlPaint.DrawFocusRectangle(e.Graphics,
                new Rectangle(5, 5, Width - 10, Height - 10), Look.Text, Color.Transparent); }
        protected override void OnMouseEnter(EventArgs e) { hover = true; Invalidate(); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { hover = false; Invalidate(); base.OnMouseLeave(e); }
        protected override void OnGotFocus(EventArgs e) { base.OnGotFocus(e); Invalidate(); }
        protected override void OnLostFocus(EventArgs e) { base.OnLostFocus(e); Invalidate(); } }
    internal sealed class Heading : Control
    {
        internal string Language = "zh";
        internal Heading()
        {
            SetStyle(ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint, true);
            BackColor = Look.Background;
        }
        protected override void OnPaint(PaintEventArgs e)
        {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias;
            float scale = e.Graphics.DpiX / 96f;
            GraphicsState state = e.Graphics.Save();
            e.Graphics.TranslateTransform(24 * scale, 15 * scale);
            DragonMascot.Draw(e.Graphics, (int)(64 * scale));
            e.Graphics.Restore(state);
            using (var title = new Font("Constantia", 24, FontStyle.Bold))
            using (var sub = Look.Body(Language, 12))
            using (var small = Look.Body(Language, 9))
            using (var ink = new SolidBrush(Look.Text))
            using (var brass = new SolidBrush(Look.Brass))
            using (var grey = new SolidBrush(Look.Muted))
            {
                float x = 106 * scale;
                foreach (char character in "DRAGON BREAK")
                {
                    string letter = character.ToString();
                    e.Graphics.DrawString(letter, title, ink, x, 5 * scale);
                    x += e.Graphics.MeasureString(letter, title).Width - 5 + 1.7f * scale;
                }
                e.Graphics.DrawString("WORKSHOP · 龍破工坊", sub, brass, 109 * scale, 48 * scale);
                e.Graphics.DrawString(L.Get("tagline", Language), small, grey, 109 * scale, 77 * scale);
            }
            float mid = Width / 2f, y = Height - 3 * scale, d = 4 * scale;
            using (var rule = new Pen(Look.Brass, 1))
            using (var fill = new SolidBrush(Look.Brass))
            {
                e.Graphics.DrawLine(rule, 26 * scale, y, mid - 12 * scale, y);
                e.Graphics.DrawLine(rule, mid + 12 * scale, y, Width - 26 * scale, y);
                e.Graphics.FillPolygon(fill, new PointF[] {
                    new PointF(mid, y-d), new PointF(mid+d,y),
                    new PointF(mid,y+d), new PointF(mid-d,y) });
            }
        }
    }
    internal sealed class StageRail : Control { internal StageTracker Tracker = new StageTracker();
        internal string Language = "zh"; internal StageRail() {
            SetStyle(ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint, true);
            BackColor = Look.Surface; } protected override void OnPaint(PaintEventArgs e) {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias; float scale = e.Graphics.DpiX / 96f;
            using (var titleFont = Look.Body(Language, 10.2f)) using (var note = Look.Body(Language, 8.3f)) {
                float x = 33 * scale, start = 38 * scale; float fontHeight = titleFont.GetHeight(e.Graphics);
                float stateHeight = note.GetHeight(e.Graphics);
                float room = Height - start - (fontHeight + stateHeight + 16 * scale);
                float spacing = Math.Max(fontHeight + stateHeight + 4 * scale, room / 7);
                using (var line = new Pen(Look.Line, 1.2f * scale))
                    e.Graphics.DrawLine(line, x, start, x, start + spacing * 7); for (int i = 0; i < 8; i++) {
                    float y = start + i * spacing; int state = Tracker.State[i];
                    Color color = state == 3 ? Look.Failure : state == 2 ? Look.Success :
                                  state == 1 ? Look.Brass : Look.Line; float d = 7 * scale;
                    PointF[] diamond = { new PointF(x, y-d), new PointF(x+d, y),
                                         new PointF(x, y+d), new PointF(x-d, y) };
                    using (var brush = new SolidBrush(state == 0 ? Look.Surface : color))
                    using (var border = new Pen(state == 0 ? Look.Muted : color, 1.3f * scale)) {
                        e.Graphics.FillPolygon(brush, diamond); e.Graphics.DrawPolygon(border, diamond); }
                    float titleX = x + 23 * scale;
                    using (var brush = new SolidBrush(state == 1 ? Look.Text : Look.Muted))
                        e.Graphics.DrawString(L.Get("stage" + i, Language),
                                              titleFont, brush, titleX, y - fontHeight * .75f);
                    string stateName = L.Get(state == 3 ? "error" : state == 2 ? "complete" :
                                             state == 1 ? "active" : "pending", Language);
                    using (var brush = new SolidBrush(state == 3 ? Look.Failure :
                                    state == 1 ? Look.Brass : state == 2 ? Look.Success : Look.Muted))
                        e.Graphics.DrawString(stateName, note, brush, titleX, y + fontHeight * .22f); } } } }
    internal sealed class InstallMeter : Control { internal int Current, Total;
        internal string Language = "zh"; internal InstallMeter() { BackColor = Look.Background;
            SetStyle(ControlStyles.UserPaint | ControlStyles.OptimizedDoubleBuffer, true); }
        protected override void OnPaint(PaintEventArgs e) {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias; float scale = e.Graphics.DpiX / 96f;
            int left = (int)(185 * scale), top = (int)(13 * scale);
            int trackWidth = Math.Max(1, Width - left - (int)(112 * scale));
            Rectangle track = new Rectangle(left, top, trackWidth, Math.Max(5, (int)(8 * scale)));
            using (var brush = new SolidBrush(Look.Line)) e.Graphics.FillRectangle(brush, track);
            float pct = Total > 0 ? Math.Min(1f, Current / (float)Total) : 0;
            using (var brush = new SolidBrush(Look.Brass))
                e.Graphics.FillRectangle(brush, new Rectangle(track.X, track.Y,
                                            (int)(track.Width * pct), track.Height));
            using (var font = Look.Body(Language, 9.2f)) {
                TextRenderer.DrawText(e.Graphics, L.Get("install", Language), font,
                    new Rectangle((int)(26 * scale), 0, left - (int)(40 * scale), Height),
                    Look.Muted, TextFormatFlags.VerticalCenter | TextFormatFlags.Left);
                TextRenderer.DrawText(e.Graphics,
                    Math.Min(Current, Total > 0 ? Total : Current) + " / " +
                    (Total > 0 ? Total.ToString() : "—"), font,
                    new Rectangle(track.Right + (int)(12*scale), 0,
                                  Math.Max(40, Width - track.Right - (int)(18*scale)), Height),
                    Look.Text, TextFormatFlags.VerticalCenter | TextFormatFlags.Right); } } }
    internal sealed class SizeChoice {
        internal int Value; internal bool Built, Unknown; internal string Language;
        public override string ToString() {
            if (Value == 0) return "Smoke test";
            return Value.ToString() + (Value > 1000 ? L.Get("unverified", Language) : "") + (Unknown ? L.Get("listingUnknown", Language)
                   : Built ? "" : L.Get("unbuilt", Language)); }
    }
    internal sealed partial class SettingsDialog : Form { internal LauncherSettings Result;
        private readonly LauncherSettings initial;
        private readonly TextBox profile = new TextBox(), mo2 = new TextBox(),
                                 game = new TextBox(), backup = new TextBox();
        private readonly ComboBox language = new ComboBox(), sizeBox = new ComboBox();
        private readonly CheckBox play = new CheckBox(); private int selectedSize;
        private readonly Dictionary<int,int> tierCounts = new Dictionary<int,int>();
        private readonly string lang; internal SettingsDialog(LauncherSettings source, string root) {
            initial = source; lang = source.Language; Text = BuildInfo.DisplayName + " · " + L.Get("settings", lang);
            BackColor = Look.Background; ForeColor = Look.Text;
            Font = Look.Body(lang, 10); Size = new Size(730, 540);
            MinimumSize = new Size(700, 520); StartPosition = FormStartPosition.CenterParent;
            FormBorderStyle = FormBorderStyle.FixedDialog; MaximizeBox = false; MinimizeBox = false;
            AutoScaleMode = AutoScaleMode.Dpi; AutoScaleDimensions = new SizeF(96F, 96F);
            var grid = new TableLayoutPanel { Dock = DockStyle.Top, Height = 382,
                Padding = new Padding(24, 24, 24, 0), ColumnCount = 3, RowCount = 8,
                BackColor = Look.Background }; grid.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 173));
            grid.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            grid.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 96));
            for (int i = 0; i < 8; i++) grid.RowStyles.Add(new RowStyle(SizeType.Absolute, 42));
            AddField(grid, 0, "profile", profile, false); AddField(grid, 1, "mo2", mo2, true);
            AddField(grid, 2, "gameData", game, true); AddField(grid, 3, "backup", backup, true);
            var sized = new Label { Text = L.Get("modlistSize", lang), Dock = DockStyle.Fill,
                TextAlign = ContentAlignment.MiddleLeft, ForeColor = Look.Text };
            grid.Controls.Add(sized, 0, 4);
            sizeBox.Dock = DockStyle.Fill; sizeBox.BackColor = Look.Surface; sizeBox.ForeColor = Look.Text;
            sizeBox.DropDownStyle = ComboBoxStyle.DropDownList; sizeBox.DrawMode = DrawMode.OwnerDrawFixed;
            sizeBox.AccessibleName = L.Get("modlistSize", lang);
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
                e.DrawBackground(); TextRenderer.DrawText(e.Graphics,choice.ToString(),Font,
                    e.Bounds,choice.Built ? Look.Text : Look.Muted,
                    TextFormatFlags.VerticalCenter | TextFormatFlags.Left); e.DrawFocusRectangle(); };
            sizeBox.SelectedIndexChanged += (sender,e) => {
                var choice=sizeBox.SelectedItem as SizeChoice;
                if (choice != null && (choice.Built || choice.Value == selectedSize))
                    selectedSize = choice.Value;
                else sizeBox.SelectedIndex=selectedSize == 0 ? 0 : 1 + (selectedSize-1000)/500;
                play.Enabled = selectedSize != 0;
                if (!play.Enabled) play.Checked = false; };
            grid.Controls.Add(sizeBox, 1, 4);
            var l = new Label { Text = L.Get("language", lang), Dock = DockStyle.Fill,
                TextAlign = ContentAlignment.MiddleLeft, ForeColor = Look.Text }; grid.Controls.Add(l, 0, 5);
            language.Items.AddRange(new object[] { "繁體中文", "English" });
            language.DropDownStyle = ComboBoxStyle.DropDownList;
            language.BackColor = Look.Surface; language.ForeColor = Look.Text; language.Dock = DockStyle.Fill;
            grid.Controls.Add(language, 1, 5); play.Text = L.Get("play", lang); play.ForeColor = Look.Text;
            play.Dock = DockStyle.Fill; play.BackColor = Look.Background;
            grid.Controls.Add(play, 1, 6); grid.SetColumnSpan(play, 2);
            InitStartupCheck(grid); Controls.Add(grid);
            var foot = new Panel { Dock = DockStyle.Bottom, Height = 70, BackColor = Look.Background };
            var save = new FlatButton { Primary = true, Text = L.Get("save", lang),
                Size = new Size(120, 40), Anchor = AnchorStyles.Right | AnchorStyles.Bottom };
            var cancel = new FlatButton { Text = L.Get("cancel", lang),
                Size = new Size(120, 40), Anchor = AnchorStyles.Right | AnchorStyles.Bottom };
            foot.Controls.Add(save); foot.Controls.Add(cancel);
            foot.Resize += (s, e) => { cancel.Location = new Point(foot.Width - 142, 10);
                                      save.Location = new Point(foot.Width - 272, 10); }; Controls.Add(foot);
            save.Click += (s, e) => Save();
            cancel.Click += (s, e) => { DialogResult = DialogResult.Cancel; Close(); };
            AcceptButton = save; CancelButton = cancel;
            save.AccessibleName = L.Get("save", lang); cancel.AccessibleName = L.Get("cancel", lang);
            profile.TabIndex = 0; mo2.TabIndex = 1; game.TabIndex = 2;
            backup.TabIndex = 3; sizeBox.TabIndex = 4; language.TabIndex = 5; play.TabIndex = 6;
            save.TabIndex = 8; cancel.TabIndex = 9; profile.Text = source.Profile; mo2.Text = source.Mo2Root;
            game.Text = source.GameData; backup.Text = source.BackupDir;
            language.SelectedIndex = source.Language == "en" ? 1 : 0;
            play.Enabled = source.Size != 0; play.Checked = source.Play && play.Enabled; }
        private void AddField(TableLayoutPanel grid, int row, string key, TextBox text, bool folder) {
            var label = new Label { Text = L.Get(key, lang), TextAlign = ContentAlignment.MiddleLeft,
                ForeColor = Look.Text, Dock = DockStyle.Fill }; text.AccessibleName = L.Get(key, lang);
            text.BorderStyle = BorderStyle.FixedSingle; text.BackColor = Look.Surface;
            text.ForeColor = Look.Text; text.Dock = DockStyle.Fill; text.Margin = new Padding(0, 5, 7, 5);
            grid.Controls.Add(label, 0, row); grid.Controls.Add(text, 1, row); if (folder) {
                var browse = new FlatButton { Text = L.Get("browse", lang), Dock = DockStyle.Fill,
                    AccessibleName = L.Get("browse", lang) + " " + L.Get(key, lang) };
                browse.Click += (s, e) => { using (var picker = new FolderBrowserDialog()) {
                        picker.Description = L.Get(key, lang);
                        if (Directory.Exists(text.Text)) picker.SelectedPath = text.Text;
                        if (picker.ShowDialog(this) == DialogResult.OK) text.Text = picker.SelectedPath; } };
                grid.Controls.Add(browse, 2, row); } } private void Save() {
            string name = profile.Text.Trim(); if (name.Length == 0 || name == "." || name == ".." ||
                name.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
                name.EndsWith(".") || name.Contains("/") || name.Contains("\\")) {
                MessageBox.Show(this, L.Get("badProfile", lang), "Dragon Break Workshop"); return; }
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
            if (!ApplyStartupPreference()) return;
            Result = new LauncherSettings { Profile = name, Mo2Root = mo2.Text.Trim(),
                GameData = game.Text.Trim(), BackupDir = backup.Text.Trim(),
                Language = language.SelectedIndex == 1 ? "en" : "zh", Play = selectedSize != 0 && play.Checked,
                Size = selectedSize, Service = initial.Service,
                ServiceAutostart = startup.Checked };
            DialogResult = DialogResult.OK; Close(); } } internal sealed partial class LauncherForm : Form {
        [DllImport("dwmapi.dll")] private static extern int DwmSetWindowAttribute(
            IntPtr window, int attribute, ref int value, int size); private readonly string root;
        private LauncherSettings settings; private StageTracker stages = new StageTracker();
        private Process child;
        private StreamWriter output;
        private readonly object outputLock = new object();
        private readonly Dictionary<string, Font> languageFonts =
            new Dictionary<string, Font>(StringComparer.Ordinal);
        private int logLines;
        private int logUnavailableSeen;
        private int exitCallbackFailed;
        private bool stopping, closeAfterStop, finished, searchingPython, forcedKill;
        private bool previewing; private string logPath, lastMessage = "", lastSnapshot = "";
        private readonly List<string> previewLines = new List<string>();
        private readonly Stopwatch elapsed = new Stopwatch();
        private readonly object queueLock = new object();
        private readonly Queue<string> pending = new Queue<string>();
        private readonly System.Windows.Forms.Timer refresh = new System.Windows.Forms.Timer();
        private readonly StatusDisplay status = new StatusDisplay();
        private readonly Heading heading = new Heading();
        private readonly FlatButton start = new FlatButton(), options = new FlatButton(),
                                    logs = new FlatButton(), page = new FlatButton(),
                                    toggle = new FlatButton(), addMods = new FlatButton(),
                                    serviceToggle = new FlatButton(), tools = new FlatButton();
        private readonly ContextMenuStrip toolMenu = new ContextMenuStrip(); private string toolCommand;
        private readonly Panel banner = new Panel(), logTop = new Panel(), logFrame = new Panel(),
                               logInner = new Panel();
        private readonly Label bannerText = new Label(), logLabel = new Label(),
                               logSummary = new Label(), logWarningNotice = new Label();
        private readonly RichTextBox log = new RichTextBox();
        private readonly SplitContainer split = new SplitContainer();
        private readonly StageRail rail = new StageRail();
        private readonly InstallMeter meter = new InstallMeter(); private bool logHidden;
        private string sizeStateError;
        private readonly VerificationRunner service;
        private readonly GoGate gate;
        private readonly bool hideOnClose;
        private bool allowClosingAfterManualStop;
        private Font LanguageFont(string language, bool bold) {
            string key = language + (bold ? "-primary" : "-body");
            Font cached;
            if (languageFonts.TryGetValue(key, out cached)) return cached;
            cached = bold
                ? new Font(language == "zh" ? "Microsoft JhengHei UI" : "Segoe UI",
                           14, FontStyle.Bold)
                : Look.Body(language, 10);
            languageFonts[key] = cached;
            return cached;
        }
        internal bool ManualRunning { get { return child != null || searchingPython; } }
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
            }
            Text = BuildInfo.DisplayName; BackColor = Look.Background; ForeColor = Look.Text;
            Icon = DragonMascot.CreateIcon(); MinimumSize = new Size(880, 560); Size = new Size(1090, 700);
            Font = LanguageFont(settings.Language, false); AutoScaleMode = AutoScaleMode.Dpi;
            AutoScaleDimensions = new SizeF(96F, 96F); StartPosition = FormStartPosition.CenterScreen;
            heading.Dock = DockStyle.Top; heading.Height = 111; heading.Language = settings.Language;
            var statusPanel = new Panel { Dock = DockStyle.Top, Height = 53, BackColor = Look.Background };
            status.Dock = DockStyle.Fill; status.Language = settings.Language;
            statusPanel.Controls.Add(status);
            var actions = new Panel { Dock = DockStyle.Top, Height = 76, BackColor = Look.Background };
            start.Primary = true; start.Location = new Point(25, 9); start.Size = new Size(220, 52);
            start.Font = LanguageFont(settings.Language, true);
            options.Location = new Point(261, 16); options.Size = new Size(119, 36);
            logs.Location = new Point(390, 16); logs.Size = new Size(192, 36);
            addMods.Location = new Point(592, 16); addMods.Size = new Size(155, 36);
            start.TabIndex = 0; options.TabIndex = 1; logs.TabIndex = 2;
            addMods.TabIndex = 3;
            start.AccessibleName = L.Get("start", settings.Language);
            options.AccessibleName = L.Get("settings", settings.Language);
            logs.AccessibleName = L.Get("openLogs", settings.Language); AcceptButton = start;
            actions.Controls.Add(start); actions.Controls.Add(options); actions.Controls.Add(logs);
            actions.Controls.Add(addMods); ConfigureVerificationToggle(actions);
            start.Click += (s, e) => { if (child == null) StartRun(); else StopRun(true); };
            options.Click += (s, e) => OpenSettings(); logs.Click += (s, e) => OpenFolder();
            addMods.Click += (s, e) => OpenAddMods(); tools.Location = new Point(968, 16); tools.Size = new Size(100, 36);
            tools.TabIndex = 5; actions.Controls.Add(tools); tools.Click += (s, e) => toolMenu.Show(tools, 0, tools.Height);
            toolMenu.ShowImageMargin = false; toolMenu.BackColor = Look.Surface; toolMenu.ForeColor = Look.Text;
            banner.Dock = DockStyle.Top; banner.Height = 51; banner.BackColor = Look.Surface;
            bannerText.Location = new Point(26, 7); bannerText.AutoSize = false;
            bannerText.Size = new Size(510, 39); bannerText.ForeColor = Look.Brass;
            bannerText.TextAlign = ContentAlignment.MiddleLeft; bannerText.Anchor = AnchorStyles.Left | AnchorStyles.Right;
            page.Size = new Size(200, 35); page.Anchor = AnchorStyles.Top | AnchorStyles.Right;
            page.AccessibleName = L.Get("openPage", settings.Language); page.TabIndex = 3;
            banner.Controls.Add(bannerText); banner.Controls.Add(page);
            banner.Resize += (s, e) => { page.Location = new Point(banner.Width - 225, 8);
                bannerText.Width = Math.Max(200, banner.Width - 255); };
            page.Click += (s, e) => OpenDownloadPage();
            meter.Dock = DockStyle.Top; meter.Height = 39; meter.Language = settings.Language;
            split.Size = new Size(930, 480);
            split.Dock = DockStyle.Fill; split.BackColor = Look.Line; split.SplitterWidth = 1;
            split.FixedPanel = FixedPanel.Panel1; split.Panel1MinSize = 215; split.Panel2MinSize = 180;
            split.SplitterDistance = 257; split.Panel1.BackColor = Look.Surface;
            split.Panel2.BackColor = Look.Surface;
            rail.Dock = DockStyle.Fill; rail.Tracker = stages; split.Panel1.Controls.Add(rail);
            logTop.Dock = DockStyle.Top; logTop.Height = 45; logTop.BackColor = Look.Surface;
            logLabel.Location = new Point(18, 8); logLabel.Size = new Size(170, 30);
            logLabel.ForeColor = Look.Muted; logLabel.TextAlign = ContentAlignment.MiddleLeft;
            toggle.Size = new Size(85, 28); toggle.Anchor = AnchorStyles.Top | AnchorStyles.Right;
            toggle.TextOnly = true; toggle.TabIndex = 4;
            toggle.AccessibleName = L.Get("hide", settings.Language);
            logTop.Controls.Add(logLabel); logTop.Controls.Add(toggle);
            logTop.Resize += (s, e) => toggle.Location = new Point(logTop.Width - 103, 8);
            toggle.Click += (s, e) => ToggleLog();
            log.ReadOnly = true; log.Multiline = true; log.WordWrap = false;
            log.ScrollBars = RichTextBoxScrollBars.Vertical; log.BorderStyle = BorderStyle.None;
            log.BackColor = ColorTranslator.FromHtml("#111316"); log.ForeColor = Look.Text;
            log.Font = new Font("Consolas", 9.5f); log.Dock = DockStyle.Fill;
            logFrame.Dock = DockStyle.Fill; logFrame.BackColor = Look.Line; logFrame.Padding = new Padding(1);
            logInner.Dock = DockStyle.Fill; logInner.BackColor = Look.Surface;
            logInner.Padding = new Padding(12); logInner.Controls.Add(log); logFrame.Controls.Add(logInner);
            logSummary.Dock = DockStyle.Fill; logSummary.Visible = false;
            logSummary.Padding = new Padding(18, 8, 18, 0); logSummary.ForeColor = Look.Muted;
            logSummary.AutoEllipsis = true; logSummary.TextAlign = ContentAlignment.TopLeft;
            split.Panel2.Controls.Add(logSummary); split.Panel2.Controls.Add(logFrame);
            split.Panel2.Controls.Add(logTop);
            logWarningNotice.Dock = DockStyle.Top; logWarningNotice.Height = 29; logWarningNotice.BackColor = Look.Surface;
            logWarningNotice.ForeColor = Look.Failure; logWarningNotice.TextAlign = ContentAlignment.MiddleLeft;
            logWarningNotice.Padding = new Padding(24, 0, 8, 0); logWarningNotice.AutoEllipsis = true;
            Controls.Add(split); Controls.Add(meter); Controls.Add(logWarningNotice); Controls.Add(banner);
            Controls.Add(actions); Controls.Add(statusPanel); Controls.Add(heading);
            banner.Visible = false; meter.Visible = false; logWarningNotice.Visible = false;
            refresh.Interval = 100; refresh.Tick += (s, e) => FlushPending(); refresh.Start();
            log.Text = L.Get("empty", settings.Language); log.ForeColor = Look.Muted;
            UpdateLabels(); SetStatus(L.Get("ready", settings.Language));
            ServiceChanged(); if (sizeStateError != null) { start.Enabled = false;
                addMods.Enabled = false; tools.Enabled = false;
                SetStatus("INVALID modops-size.json — Start/Add disabled"); }
            FormClosing += OnClosingRun;
            FormClosed += (s, e) => { refresh.Stop(); refresh.Dispose(); toolMenu.Dispose();
                foreach (Font font in languageFonts.Values) font.Dispose();
                languageFonts.Clear(); };
            Shown += (s, e) => {
                try { int dark = 1; DwmSetWindowAttribute(Handle, 20, ref dark, 4); }
                catch (DllNotFoundException) { } catch (EntryPointNotFoundException) { }
                if (sizeStateError != null) MessageBox.Show(this, sizeStateError,
                    "Dragon Break Workshop", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }; }
        private void UpdateLabels() { string lang = settings.Language;
            Font = LanguageFont(lang, false);
            rail.Language = lang;
            rail.Invalidate();
            heading.Language = lang;
            heading.Invalidate();
            status.Language = lang;
            meter.Language = lang;
            start.Font = LanguageFont(lang, true);
            status.Invalidate(); meter.Invalidate();
            start.Text = child == null ? L.Get("start", lang) : L.Get("stop", lang);
            RefreshToggleLabel();
            options.Text = L.Get("settings", lang); logs.Text = L.Get("openLogs", lang);
            addMods.Text = L.Get("addMods", lang); addMods.AccessibleName = addMods.Text;
            tools.Text = L.Get("toolsMenu", lang); tools.AccessibleName = tools.Text; toolMenu.Items.Clear(); toolMenu.Font = Font;
            foreach (string key in ToolKeys) toolMenu.Items.Add(L.Get(key, lang), null, (s, e) => StartRun(key)); toolMenu.Items.Add(L.Get("models", lang).Replace("&", "&&"), null, (s, e) => { using (var d = new ModelsDialog(settings, root, lang)) d.ShowDialog(this); });
            page.Text = L.Get("openPage", lang); bannerText.Text = L.Get("nexus", lang);
            logLabel.Text = L.Get("log", lang); toggle.Text = L.Get(logHidden ? "show" : "hide", lang);
            start.AccessibleName = start.Text; options.AccessibleName = options.Text;
            logs.AccessibleName = logs.Text; page.AccessibleName = page.Text;
            toggle.AccessibleName = toggle.Text; if (logLines == 0) log.Text = L.Get("empty", lang); }
        private void SetStatus(string value) { status.Label = value + " · " + (settings.Size == 0 ? "Smoke test" : settings.Size.ToString()); status.Stage = ""; status.Elapsed = "";
            status.Invalidate(); } private void RunningStatus() {
            status.Label = L.Get("running", settings.Language) + " " + (settings.Size == 0 ? "Smoke test" : settings.Size.ToString()) + ": ";
            status.Stage = L.Get("stage" + Math.Max(0, stages.Active), settings.Language);
            status.Elapsed = elapsed.IsRunning ? elapsed.Elapsed.ToString(@"hh\:mm\:ss") : "00:00:00";
            status.Invalidate(); } private void OpenFolder() { string path = Path.Combine(root, "logs"); Directory.CreateDirectory(path);
            Process.Start(new ProcessStartInfo(path) { UseShellExecute = true }); }
        private void OpenDownloadPage() {
            var local = JsonStore.Read(Path.Combine(root, "config", "local-settings.json"));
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
            Process.Start(new ProcessStartInfo(path) { UseShellExecute = true }); } private void ToggleLog() {
            logHidden = !logHidden; logFrame.Visible = !logHidden; logSummary.Visible = logHidden;
            logSummary.Text = lastMessage.Length > 0 ? lastMessage : L.Get("empty", settings.Language);
            toggle.Text = L.Get(logHidden ? "show" : "hide", settings.Language); }
        private static string Q(string value) {
            return "\"" + value.Replace("\\", "\\\\").Replace("\"", "\\\"") + "\""; }
        private void PostUi(Action action) { try { if (IsHandleCreated && !IsDisposed) BeginInvoke(action); }
            catch (ObjectDisposedException) { } catch (InvalidOperationException) { } }
        internal static readonly string[] ToolKeys = { "doctor", "optimize", "update", "tierExpand" };
        internal static int NextTier(int size) { return Math.Min(10000, Math.Max(2000, size + 500)); }
        internal static string ToolArgs(string key, string profile, int size) { string p = " --profile " + Q(profile);
            if (key == "doctor") return "doctor" + p; if (key == "optimize") return "optimize" + p + " --apply";
            if (key == "update") return "update" + p + " --apply";
            if (key == "tierExpand") { int target = size >= 2000 ? Math.Min(10000, size) : NextTier(size);  // 2000+ refills its own tier
                return "tier-expand" + p + " --curate-to " + target + " --include-tier-upgrades --zero-full-slots --apply"; }
            throw new ArgumentException("unknown tool " + key); }
        // tool: a maintenance subcommand from ToolKeys; null runs go.
        private void StartRun(string tool = null) { if (child != null || searchingPython) return; toolCommand = tool;
            if (!gate.TryClaim("manual")) {
                SetStatus("手動執行等待自動驗證結束"); return;
            }
            if (!File.Exists(Path.Combine(root, "tools", "modops.py"))) {
                gate.Release("manual");
                MessageBox.Show(this, L.Get("badRepo", settings.Language), "Dragon Break Workshop"); return; }
            searchingPython = true; start.Enabled = false; ThreadPool.QueueUserWorkItem(delegate {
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
            stages = new StageTracker(); rail.Tracker = stages; rail.Invalidate();
            banner.Visible = false; meter.Visible = false; meter.Current = 0; meter.Total = 0;
            finished = false; stopping = false; closeAfterStop = false; forcedKill = false;
            logUnavailableSeen = 0; exitCallbackFailed = 0; logWarningNotice.Visible = false;
            logLines = 0; log.Clear(); lastMessage = ""; lastSnapshot = ""; elapsed.Reset();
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
                var psi = new ProcessStartInfo(python[0], toolCommand != null ? python[1] + "-B -u tools/modops.py " +
                    ToolArgs(toolCommand, settings.Profile, settings.Size) :
                    python[1] + "-B -u tools/modops_bootstrap.py go --profile " + Q(settings.Profile) +
                    " --size " + (settings.Size == 0 ? "smoke" : settings.Size.ToString()) + (settings.Play && settings.Size != 0 ? " --play" : ""));
                psi.WorkingDirectory = root; psi.UseShellExecute = false;
                psi.CreateNoWindow = true; psi.RedirectStandardOutput = true;
                psi.RedirectStandardError = true; psi.StandardOutputEncoding = Encoding.UTF8;
                psi.StandardErrorEncoding = Encoding.UTF8;
                psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                psi.EnvironmentVariables["PYTHONUNBUFFERED"] = "1";
                child = new Process { StartInfo = psi, EnableRaisingEvents = true }; Process mine = child;
                mine.OutputDataReceived += (sender, line) => AcceptLine(line.Data);
                mine.ErrorDataReceived += (sender, line) => AcceptLine(line.Data);
                mine.Exited += (sender, e) => {
                    try {
                        mine.WaitForExit(); // Both redirected pipes must finish first.
                        int exitCode = mine.ExitCode;
                        PostUi(() => { FlushPending(); RunFinished(exitCode); });
                    }
                    catch (Exception ex) {
                        // A failed event callback cannot kill a still-live go.
                        // The UI timer independently checks for actual exit.
                        Interlocked.Exchange(ref exitCallbackFailed, 1);
                        PostUi(() => {
                            if (!IsDisposed)
                                SetStatus("exit notification unavailable: " + ex.Message);
                        });
                    }
                };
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
                elapsed.Start(); UpdateLabels(); RunningStatus(); options.Enabled = false;
                addMods.Enabled = false; tools.Enabled = false; rail.Invalidate();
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
                SetStatus(L.Get("failed", settings.Language) + ": " + stages.FailureStage);
                MessageBox.Show(this, ex.Message, "Dragon Break Workshop");
            }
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
                logWarningNotice.Text = bannerLine;
                logWarningNotice.Visible = true;
            };
            if (InvokeRequired) PostUi(show);
            else show();
        }
        internal string PreviewLogWriteFailure() {
            if (!previewing) throw new InvalidOperationException("preview-only test");
            LogFileUnavailable(new IOException("synthetic disk full"));
            return logWarningNotice.Text;
        }
        internal int PreviewLogFailureCount { get { return logUnavailableSeen; } }
        internal int PreviewFontCount { get { return languageFonts.Count; } }
        internal string PreviewNotice { get { return logWarningNotice.Text; } }
        internal void PreviewRefreshLabels() { UpdateLabels(); }
        internal void ReportUiException(string message) {
            if (IsDisposed) return;
            string reason = (message ?? "unknown").Replace("\r", " ").Replace("\n", " ");
            string notice = "launcher UI failure: " + reason;
            logWarningNotice.Text = notice;
            logWarningNotice.Visible = true;
            SetStatus(notice);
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
        private void FlushPending() {
            var batch = new List<string>();
            lock (queueLock) {
                while (pending.Count > 0) batch.Add(pending.Dequeue());
            }
            if (batch.Count > 0) ReceiveLines(batch);
            else if (child != null && !finished && !stages.Failed && !stopping)
                RunningStatus();
            // A broken Exited callback cannot close the Job while go lives.
            // Finalize only after HasExited independently confirms completion.
            if (exitCallbackFailed != 0 && child != null && !finished) {
                bool ended = false;
                try { ended = child.HasExited; }
                catch (InvalidOperationException) { }
                if (ended) {
                    int code = -1;
                    try { child.WaitForExit(); code = child.ExitCode; }
                    catch (Exception) { }
                    RunFinished(code);
                }
            }
        }
        internal void PreviewLine(string line) { previewing = true; previewLines.Add(line);
            ReceiveLines(new List<string> { line }); }
        internal StageTracker PreviewStages { get { return stages; } }
        internal string PreviewLanguage { get { return settings.Language; } }
        internal IList<string> PreviewLog { get { return previewLines.AsReadOnly(); } }
        private static Color LineColor(string line) {
            if (line.IndexOf("ERROR", StringComparison.OrdinalIgnoreCase) >= 0) return Look.Failure;
            if (line.IndexOf("WARNING", StringComparison.OrdinalIgnoreCase) >= 0) return Look.Brass;
            if (line.IndexOf("PASS", StringComparison.OrdinalIgnoreCase) >= 0 ||
                line.IndexOf("BOOTED", StringComparison.OrdinalIgnoreCase) >= 0) return Look.Success;
            return Look.Text; } private void ReceiveLines(List<string> batch) {
            if (IsDisposed || batch.Count == 0) return; foreach (string line in batch) { stages.Feed(line);
                if (line.StartsWith("[snapshot] ", StringComparison.OrdinalIgnoreCase)) {
                    string path = line.Substring(11);
                    int index = path.LastIndexOf(" (", StringComparison.Ordinal);
                    lastSnapshot = index < 0 ? path : path.Substring(0, index); } }
            lastMessage = batch[batch.Count - 1]; logSummary.Text = lastMessage;
            banner.Visible = stages.MissingNexus; rail.Invalidate();
            meter.Total = stages.Total; meter.Current = stages.InstallProgress;
            meter.Visible = stages.Active == 2 || stages.InstalledCount > 0; meter.Invalidate();
            if (stages.Failed) { status.Label = L.Get("failed", settings.Language) + ": ";
                status.Stage = stages.FailureStage; status.Invalidate(); }
            else if (child != null || previewing) RunningStatus();
            var visible = batch.Count > 2000 ? batch.GetRange(batch.Count - 2000, 2000) : batch;
            if (logLines == 0 && log.Text == L.Get("empty", settings.Language)) log.Clear();
            int excess = logLines + visible.Count - 2000; if (excess > 0) {
                int at = log.GetFirstCharIndexFromLine(excess); if (at > 0 && excess < logLines) {
                    log.Select(0, at); log.SelectedText = ""; logLines -= excess; }
                else { log.Clear(); logLines = 0; } } var group = new StringBuilder();
            Color previous = Look.Text; foreach (string line in visible) { Color color = LineColor(line);
                if (group.Length > 0 && color != previous) { AppendGroup(group, previous); group.Clear(); }
                group.Append(line).Append('\n'); previous = color; }
            if (group.Length > 0) AppendGroup(group, previous); logLines += visible.Count;
            log.SelectionStart = log.TextLength; log.ScrollToCaret(); }
        private void AppendGroup(StringBuilder lines, Color color) {
            log.SelectionStart = log.TextLength; log.SelectionLength = 0;
            log.SelectionColor = color; log.AppendText(lines.ToString()); log.SelectionColor = Look.Text; }
        private void RunFinished(int exitCode) {
            if (finished) return;
            finished = true;
            elapsed.Stop();
            FlushPending();
            // Exit status and completion must not fail due to logfile I/O.
            CloseLogWriter(exitCode);
            bool stoppedByUser = stopping;
            bool success = exitCode == 0 && (toolCommand != null || stages.Booted) &&
                           !stages.Failed && !stoppedByUser;
            if (!stoppedByUser) stages.Complete(success);
            rail.Invalidate();
            if (stoppedByUser) SetStatus(L.Get("stopped", settings.Language));
            else SetStatus(success ? L.Get("done", settings.Language) :
                L.Get("failed", settings.Language) + ": " + stages.FailureStage);
            // No process remains alive by the time RunFinished is invoked.
            OwnedJob.Close();
            if (child != null) { child.Dispose(); child = null; }
            if (gate.Holder == "manual") gate.Release("manual");
            stopping = false;
            start.Enabled = true;
            options.Enabled = true;
            addMods.Enabled = true; tools.Enabled = true;
            UpdateLabels();
            ServiceChanged();
            if (stoppedByUser && forcedKill)
                MessageBox.Show(this, RollbackWarningText(),
                    "Dragon Break Workshop", MessageBoxButtons.OK,
                    MessageBoxIcon.Warning);
            if (closeAfterStop) { closeAfterStop = false; Close(); }
        }
        internal bool PreviewShows(Control control) { if (control == banner) return stages.MissingNexus;
            if (control == meter) return stages.InstalledCount > 0;
            if (control == logSummary) return logHidden; if (control == logFrame) return !logHidden;
            return true; } protected override void WndProc(ref Message msg) {
            if (msg.Msg == Program.ActivateMessage) {
                if (WindowState == FormWindowState.Minimized) WindowState = FormWindowState.Normal;
                Show(); Activate(); return; } base.WndProc(ref msg); }
    } }
