using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace DragonBreak {
    // Obsidian and antique-gold palette plus the DPI, font and paint helpers
    // shared by every launcher control.
    internal static class Theme {
        internal static readonly Color Bg = Color.FromArgb(0x0E, 0x10, 0x14);
        internal static readonly Color Card = Color.FromArgb(0x17, 0x1A, 0x20);
        internal static readonly Color Surface = Color.FromArgb(0x20, 0x25, 0x2D);
        internal static readonly Color Border = Color.FromArgb(0x2D, 0x33, 0x3D);
        internal static readonly Color Text = Color.FromArgb(0xEC, 0xE6, 0xD8);
        internal static readonly Color Muted = Color.FromArgb(0xA3, 0x9E, 0x92);
        internal static readonly Color Gold = Color.FromArgb(0xC9, 0xA3, 0x5C);
        internal static readonly Color GoldBright = Color.FromArgb(0xE2, 0xC0, 0x7C);
        internal static readonly Color GoldDark = Color.FromArgb(0x9A, 0x78, 0x38);
        internal static readonly Color Ok = Color.FromArgb(0x7F, 0xA3, 0x6B);
        internal static readonly Color Warn = Color.FromArgb(0xD8, 0xA1, 0x4B);
        internal static readonly Color Err = Color.FromArgb(0xD0, 0x6A, 0x52);

        private const int WM_SETREDRAW = 0x000B;
        private static readonly object fontGate = new object();
        private static readonly Dictionary<string, Font> fonts = new Dictionary<string, Font>();
        // shortcut: one DPI for the whole process, make it per window when two
        // launcher windows must stay open on monitors with different scaling.
        private static int dpi = SystemDpi();

        [DllImport("user32.dll")]
        private static extern IntPtr SendMessage(IntPtr window, int message, IntPtr wide, IntPtr low);

        private static int SystemDpi() {
            using (Graphics screen = Graphics.FromHwnd(IntPtr.Zero)) return (int)Math.Round(screen.DpiX);
        }
        internal static int Dpi { get { return dpi; } }
        internal static float Scale { get { return dpi / 96f; } }
        internal static int Px(float logical) { return (int)Math.Round(logical * Scale); }
        // For WM_DPICHANGED: pass the low word of wParam, then reassign Fonts.
        internal static void SetDpi(int value) {
            if (value < 48 || value == dpi) return;
            dpi = value;
            ClearFontCache();
            DragonMascot.ClearCache();
        }

        internal static string BodyFamily(string language) {
            return language == "zh" ? "Microsoft JhengHei UI" : "Segoe UI";
        }
        // JhengHei UI carries both Latin and Traditional Chinese glyphs.
        internal static Font Font(float pt, FontStyle style = FontStyle.Regular) {
            return Font(BodyFamily("zh"), pt, style);
        }
        // Cached and shared: callers must not dispose the result.
        internal static Font Font(string family, float pt, FontStyle style = FontStyle.Regular) {
            // Pixel units follow the monitor DPI; point units follow only the
            // system DPI, which is wrong after a per-monitor change.
            float pixels = pt * dpi / 72f;
            string key = family + "|" + pixels.ToString("R") + "|" + (int)style;
            lock (fontGate) {
                Font font;
                if (!fonts.TryGetValue(key, out font)) {
                    font = new Font(family, pixels, style, GraphicsUnit.Pixel);
                    fonts[key] = font;
                }
                return font;
            }
        }
        // Not disposed here: controls may still hold these fonts, and painting
        // with a disposed Font throws. The finalizer frees the few old ones.
        internal static void ClearFontCache() { lock (fontGate) fonts.Clear(); }

        internal static GraphicsPath RoundRect(RectangleF r, float radius) {
            var path = new GraphicsPath();
            float d = Math.Min(radius * 2, Math.Min(r.Width, r.Height));
            if (d <= 0) { path.AddRectangle(r); return path; }
            path.AddArc(r.X, r.Y, d, d, 180, 90);
            path.AddArc(r.Right - d, r.Y, d, d, 270, 90);
            path.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            path.AddArc(r.X, r.Bottom - d, d, d, 90, 90);
            path.CloseFigure();
            return path;
        }
        internal static Color Blend(Color from, Color to, float amount) {
            return Color.FromArgb((int)(from.R + (to.R - from.R) * amount),
                                  (int)(from.G + (to.G - from.G) * amount),
                                  (int)(from.B + (to.B - from.B) * amount));
        }
        // Colour behind a rounded control's corners.
        internal static Color Backdrop(Control c) {
            for (Control p = c.Parent; p != null; p = p.Parent)
                if (p.BackColor.A == 255) return p.BackColor;
            return Bg;
        }
        // For managed-paint controls (Panel, TableLayoutPanel...); native ones
        // such as RichTextBox need SetRedraw instead.
        internal static void EnableDoubleBuffer(Control c) {
            typeof(Control).GetProperty("DoubleBuffered", BindingFlags.Instance | BindingFlags.NonPublic)
                .SetValue(c, true, null);
        }
        // Pair off/on in try/finally around a batch of updates.
        internal static void SetRedraw(Control c, bool on) {
            // WM_SETREDRAW TRUE sets WS_VISIBLE, so it would reveal a hidden control.
            if (!c.IsHandleCreated || !c.Visible) return;
            SendMessage(c.Handle, WM_SETREDRAW, on ? new IntPtr(1) : IntPtr.Zero, IntPtr.Zero);
            if (on) c.Invalidate(true);
        }
    }

    // Cached painting for the mascot in Icon.cs: decoding the source PNG on
    // every Paint event cost tens of milliseconds.
    internal static partial class DragonMascot {
        private static readonly Dictionary<int, Bitmap> cache = new Dictionary<int, Bitmap>();
        internal static void Draw(Graphics g, int size) {
            // GDI+ bitmaps are not thread-safe, so the lock also covers drawing.
            lock (cache) {
                Bitmap image;
                if (!cache.TryGetValue(size, out image)) {
                    using (Bitmap fresh = Render(size))
                        image = fresh.Clone(new Rectangle(0, 0, size, size),
                                            PixelFormat.Format32bppPArgb);
                    cache[size] = image;
                }
                g.DrawImage(image, 0, 0, size, size);
            }
        }
        // Call on WM_DPICHANGED; the next Draw renders its new size once.
        internal static void ClearCache() {
            lock (cache) {
                foreach (Bitmap image in cache.Values) image.Dispose();
                cache.Clear();
            }
        }
    }
}
