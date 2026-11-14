using System; using System.ComponentModel; using System.Diagnostics; using System.Drawing;
using System.Drawing.Drawing2D; using System.Drawing.Imaging; using System.IO;
using System.Runtime.InteropServices; using System.Text; using System.Windows.Forms; namespace DragonBreak {
    // A kill-on-close job prevents an orphan Python process if the launcher crashes.
    internal static class OwnedJob {
        private static IntPtr handle;
        internal static bool HasOwnedProcess {
            get { return handle != IntPtr.Zero; }
        }
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern IntPtr CreateJobObject(IntPtr security, string name);
        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool SetInformationJobObject(IntPtr job, int kind, IntPtr info, int length);
        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
        [DllImport("kernel32.dll", SetLastError = true)]
        private static extern bool CloseHandle(IntPtr handle); internal static void Assign(Process process) {
            Close(); IntPtr job = CreateJobObject(IntPtr.Zero, null);
            if (job == IntPtr.Zero) throw new Win32Exception(Marshal.GetLastWin32Error());
            IntPtr limit = Marshal.AllocHGlobal(144); // JOBOBJECT_EXTENDED_LIMIT_INFORMATION on x64
            try { for (int offset = 0; offset < 144; offset += 4) Marshal.WriteInt32(limit, offset, 0);
                Marshal.WriteInt32(limit, 16, 0x2800); // KILL_ON_JOB_CLOSE | BREAKAWAY_OK (MO2)
                if (!SetInformationJobObject(job, 9, limit, 144) ||
                    !AssignProcessToJobObject(job, process.Handle))
                    throw new Win32Exception(Marshal.GetLastWin32Error()); handle = job; }
            catch { CloseHandle(job); throw; } finally { Marshal.FreeHGlobal(limit); } }
        internal static void Close() {
            IntPtr old = System.Threading.Interlocked.Exchange(ref handle, IntPtr.Zero);
            if (old != IntPtr.Zero) CloseHandle(old); } } internal sealed class StatusDisplay : Control {
        internal string Label = "Ready", Stage = "", Elapsed = ""; internal string Language = "zh";
        internal StatusDisplay() { BackColor = Look.Background;
            SetStyle(ControlStyles.UserPaint | ControlStyles.OptimizedDoubleBuffer, true); }
        protected override void OnPaint(PaintEventArgs e) {
            e.Graphics.SmoothingMode = SmoothingMode.AntiAlias; using (var font = Look.Body(Language, 13))
            using (var text = new SolidBrush(Look.Text)) using (var brass = new SolidBrush(Look.Brass)) {
                float scale = e.Graphics.DpiX / 96f, left = 26 * scale;
                float y = (Height - font.GetHeight(e.Graphics)) / 2;
                e.Graphics.DrawString(Label, font, text, left, y);
                left += e.Graphics.MeasureString(Label, font).Width;
                if (Stage.Length > 0) e.Graphics.DrawString(Stage, font, brass, left, y);
                if (Elapsed.Length > 0) { float w = e.Graphics.MeasureString(Elapsed, font).Width;
                    e.Graphics.DrawString(Elapsed, font, text, Width - w - 28 * scale, y); } } } }
    // An unshown Form.DrawToBitmap omits native child controls. Retain the
    // Form call, then draw a deterministic GDI+ composition of the same UI state.
    internal static class PreviewCapture {
        private static void Label(Graphics g, string value, string family, float pt,
                                  Color color, float x, float y, FontStyle style = FontStyle.Regular) {
            using (var f = new Font(family, pt, style))
            using (var b = new SolidBrush(color)) g.DrawString(value, f, b, x, y); }
        private static void Diamond(Graphics g, float x, float y, float d, Color color, bool solid) {
            PointF[] points = {new PointF(x,y-d),new PointF(x+d,y), new PointF(x,y+d),new PointF(x-d,y)};
            using (var p = new Pen(color, 1.1f)) using (var b = new SolidBrush(color)) {
                if (solid) g.FillPolygon(b, points); else g.DrawPolygon(p, points); } }
        private static void Button(Graphics g, Rectangle rect, string caption, bool primary, string family) {
            using (var path = new GraphicsPath()) { int r = 4, d = r * 2;
                path.AddArc(rect.X,rect.Y,d,d,180,90); path.AddArc(rect.Right-d,rect.Y,d,d,270,90);
                path.AddArc(rect.Right-d,rect.Bottom-d,d,d,0,90); path.AddArc(rect.X,rect.Bottom-d,d,d,90,90);
                path.CloseFigure(); using (var b = new SolidBrush(primary ? Look.Brass : Look.Surface))
                using (var pen = new Pen(primary ? Look.Brass : Look.Line))
                { g.FillPath(b, path); g.DrawPath(pen, path); }
                using (var f = new Font(family,primary ? 14f : 10f,
                                         primary ? FontStyle.Bold : FontStyle.Regular))
                using (var text = new SolidBrush(primary ? Look.Background : Look.Text)) {
                    SizeF size = g.MeasureString(caption, f);
                    g.DrawString(caption,f,text,rect.X+(rect.Width-size.Width)/2,
                                 rect.Y+(rect.Height-size.Height)/2); } } }
        internal static void Render(LauncherForm form, Bitmap bitmap) {
            form.DrawToBitmap(bitmap, new Rectangle(0,0,bitmap.Width,bitmap.Height));
            StageTracker tracker = form.PreviewStages; string lang = form.PreviewLanguage;
            string family = lang == "zh" ? "Microsoft JhengHei UI" : "Segoe UI";
            bool running = tracker.Active >= 0; using (Graphics g = Graphics.FromImage(bitmap)) {
                g.SmoothingMode = SmoothingMode.AntiAlias; g.Clear(Look.Background); float x = 109;
                GraphicsState mascotPosition = g.Save();
                g.TranslateTransform(28, 15); DragonMascot.Draw(g, 64);
                g.Restore(mascotPosition);
                using (var f = new Font("Constantia", 25f, FontStyle.Bold))
                using (var brush = new SolidBrush(Look.Text)) foreach (char c in "DRAGON BREAK") {
                        string letter = c.ToString(); g.DrawString(letter, f, brush, x, 12);
                        x += g.MeasureString(letter,f).Width - 5f + 2f; }
                using (var p = new Pen(Look.Brass, 1)) {
                    g.DrawLine(p, 27, 109, 539, 109); g.DrawLine(p, 561, 109, 1073, 109); }
                Diamond(g,550,109,4,Look.Brass,true);
                Label(g,"WORKSHOP · 龍破工坊",family,12,Look.Brass,109,58);
                Label(g,L.Get("tagline",lang),family,9,Look.Muted,109,86);
                string prefix = running ? L.Get("running",lang) + ": " : L.Get("ready",lang);
                Label(g,prefix,family,13,Look.Text,28,129); if (running) {
                    Label(g,L.Get("stage" + Math.Max(0,tracker.Active),lang),
                          family,13,Look.Brass,lang=="zh" ? 98 : 108,129);
                    Label(g,"00:00:00",family,12,Look.Text,986,129); }
                Button(g,new Rectangle(27,169,220,52),L.Get(running ? "stop" : "start",lang),true,family);
                Button(g,new Rectangle(259,176,125,36),L.Get("settings",lang),false,family);
                Button(g,new Rectangle(394,176,205,36),L.Get("openLogs",lang),false,family);
                Button(g,new Rectangle(608,176,138,36),L.Get("addMods",lang),false,family);
                Button(g,new Rectangle(760,176,198,36),L.Get("autoVerify",lang),false,family);
                int top = running && tracker.InstallProgress > 0 ? 277 : 252; if (tracker.InstallProgress > 0) {
                    Label(g,L.Get("install",lang),family,9,Look.Muted,28,239);
                    using (var b = new SolidBrush(Look.Line)) g.FillRectangle(b,185,244,800,8);
                    float frac = tracker.Total > 0 ? Math.Min(1f,tracker.InstallProgress/(float)tracker.Total) : 0;
                    using (var b = new SolidBrush(Look.Brass)) g.FillRectangle(b,185,244,800*frac,8);
                    Label(g,Math.Min(tracker.InstallProgress,tracker.Total) + " / " +
                          tracker.Total,family,9,Look.Text,1007,235); } int height=710-top-25;
                using (var surface=new SolidBrush(Look.Surface)) { g.FillRectangle(surface,27,top,250,height);
                    g.FillRectangle(surface,289,top,784,height); } using (var edge = new Pen(Look.Line, 1))
                { g.DrawLine(edge,277,top,277,top+height); g.DrawRectangle(edge,307,top+61,746,height-78); }
                float step = (height-65)/7f; using (var line = new Pen(Look.Line,1.5f))
                    g.DrawLine(line,57,top+40,57,top+40+step*7); for (int i=0;i<8;i++) {
                    int state=tracker.State[i]; Color color=state==3?Look.Failure:state==2?Look.Success:
                                state==1?Look.Brass:Look.Muted; float y=top+40+i*step;
                    Diamond(g,57,y,7,color,state!=0); Label(g,L.Get("stage"+i,lang),family,10.5f,
                          state==1?Look.Text:Look.Muted,80,y-19);
                    Label(g,L.Get(state==3?"error":state==2?"complete":
                                  state==1?"active":"pending",lang),family,8.5f,color,80,y+3); }
                Label(g,L.Get("log",lang),family,10.5f,Look.Text,311,top+17);
                Label(g,L.Get("hide",lang),family,9,Look.Muted,1008,top+16);
                using (var black = new SolidBrush(Color.FromArgb(17,19,22)))
                    g.FillRectangle(black,308,top+62,744,height-79); var lines = form.PreviewLog;
                int available=Math.Max(1,(height-112)/20); int begin=Math.Max(0,lines.Count-available);
                if (lines.Count==0) Label(g,L.Get("empty",lang),family,10,Look.Muted,324,top+87); else {
                    float y=top+76; for (int i=begin;i<lines.Count;i++,y+=19) {
                        string text=lines[i].TrimStart('\uFEFF');
                        if (text.Length>99) text=text.Substring(0,99)+"…";
                        Color color=text.IndexOf("ERROR",StringComparison.OrdinalIgnoreCase)>=0?
                            Look.Failure:text.IndexOf("WARNING",StringComparison.OrdinalIgnoreCase)>=0?
                            Look.Brass:(text.IndexOf("PASS",StringComparison.OrdinalIgnoreCase)>=0 ||
                            text.IndexOf("BOOTED",StringComparison.OrdinalIgnoreCase)>=0)?
                            Look.Success:Look.Text; Label(g,text,"Consolas",9.2f,color,322,y); } } } } } }
