using System; using System.ComponentModel; using System.Diagnostics; using System.Drawing;
using System.Drawing.Imaging; using System.IO;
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
        private string label = "", stage = "", time = ""; internal string Language = "zh";
        internal StatusDisplay() {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint |
                     ControlStyles.OptimizedDoubleBuffer | ControlStyles.ResizeRedraw, true);
            Dock = DockStyle.Fill; BackColor = Theme.Card; }
        // Called ten times a second: repaints only when the text changed.
        internal void Set(string newLabel, string newStage, string newTime) {
            if (label == newLabel && stage == newStage && time == newTime) return;
            label = newLabel; stage = newStage; time = newTime; AccessibleName = label + stage; Invalidate(); }
        protected override void OnPaint(PaintEventArgs e) {
            Font font = Theme.Font(Theme.BodyFamily(Language), 14, FontStyle.Bold);
            const TextFormatFlags flags = TextFormatFlags.NoPadding | TextFormatFlags.NoPrefix | TextFormatFlags.SingleLine |
                                          TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis;
            string[] parts = { label, stage, time }; Color[] inks = { Theme.Text, Theme.Gold, Theme.Muted };
            var widths = new int[3]; int total = 0;
            for (int i = 0; i < 3; i++) total += widths[i] = TextRenderer.MeasureText(e.Graphics, parts[i], font, new Size(int.MaxValue, Height), flags).Width;
            int x = Math.Max(0, (Width - total) / 2);
            for (int i = 0; i < 3 && x < Width; x += widths[i++]) TextRenderer.DrawText(e.Graphics, parts[i], font,
                new Rectangle(x, 0, Math.Min(widths[i], Width - x), Height), inks[i], flags); } }
    internal static class PreviewCapture {
        [DllImport("user32.dll")] private static extern bool SetWindowPos(
            IntPtr hwnd, IntPtr after, int x, int y, int width, int height, uint flags);
        // The real controls at the requested DPI. A form that is not top-level and has no
        // parent stays off screen, and is not clamped to a small service desktop.
        internal static void Save(string repo, string png, string log, int dpi) {
            Theme.SetDpi(dpi); int width = Theme.Px(1100), height = Theme.Px(710);
            using (var form = new LauncherForm(repo, true)) {
                form.FormBorderStyle = FormBorderStyle.None; form.TopLevel = false;
                if (log != null) { int count = 0; foreach (string line in File.ReadLines(log, Encoding.UTF8))
                    { form.PreviewLine(line); if (++count >= 400) break; } }
                form.PreviewRefreshLabels(); form.Visible = true;
                SetWindowPos(form.Handle, IntPtr.Zero, 0, 0, width, height, 0x0002 | 0x0004 | 0x0010);
                if (form.Width != width || form.Height != height)
                    throw new InvalidOperationException("preview size " + form.Size);
                form.PerformLayout();
                using (var bitmap = new Bitmap(width, height)) {
                    form.DrawToBitmap(bitmap, new Rectangle(0, 0, width, height));
                    bitmap.Save(png, ImageFormat.Png); } } } } }
