using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;

namespace DragonBreak {
    internal enum StatusKind { Muted, Ok, Warn, Err }

    internal sealed class CardPanel : Panel {
        private bool accent;
        internal CardPanel() {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                     ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);
            BackColor = Theme.Card;
            ForeColor = Theme.Text;
        }
        internal bool Accent {
            get { return accent; }
            set { if (accent != value) { accent = value; Invalidate(); } }
        }
        protected override void OnPaintBackground(PaintEventArgs e) {
            Graphics g = e.Graphics;
            g.Clear(Theme.Backdrop(this));
            if (Width < 3 || Height < 3) return;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            using (GraphicsPath shape = Theme.RoundRect(new RectangleF(0, 0, Width - 1, Height - 1), Theme.Px(10)))
            using (var fill = new SolidBrush(BackColor))
            using (var edge = new Pen(Theme.Border)) {
                g.FillPath(fill, shape);
                g.DrawPath(edge, shape);
            }
            int inset = Theme.Px(14);
            if (!accent || Width <= inset * 2) return;
            var line = new Rectangle(inset, 0, Width - inset * 2, Math.Max(1, Theme.Px(1)));
            using (var brush = new LinearGradientBrush(line, Color.FromArgb(0, Theme.Gold), Theme.Gold,
                                                       LinearGradientMode.Horizontal)) {
                brush.SetBlendTriangularShape(.5f);
                g.SmoothingMode = SmoothingMode.None;
                g.FillRectangle(brush, line);
            }
        }
    }

    // Button supplies click, Enter/Space, DialogResult and accessibility.
    internal abstract class ThemeButton : Button {
        protected bool Hover, Pressed;
        protected ThemeButton() {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                     ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);
            FlatStyle = FlatStyle.Flat;
            FlatAppearance.BorderSize = 0;
            UseMnemonic = false;
            Cursor = Cursors.Hand;
            ForeColor = Theme.Text;
        }
        protected abstract void PaintFace(Graphics g, Rectangle face);
        protected override void OnPaint(PaintEventArgs e) {
            Graphics g = e.Graphics;
            g.Clear(Theme.Backdrop(this));
            g.SmoothingMode = SmoothingMode.AntiAlias;
            // Outer gap is reserved so the focus ring never moves the face.
            int gap = Theme.Px(3);
            var face = new Rectangle(gap, gap, Width - gap * 2 - 1, Height - gap * 2 - 1);
            if (face.Width < 4 || face.Height < 4) return;
            PaintFace(g, face);
            if (!Focused || !ShowFocusCues) return;
            float width = 1.5f * Theme.Scale;
            using (GraphicsPath ring = Theme.RoundRect(new RectangleF(width / 2, width / 2,
                       Width - 1 - width, Height - 1 - width), Radius + gap))
            using (var pen = new Pen(Theme.GoldBright, width)) g.DrawPath(pen, ring);
        }
        protected virtual float Radius { get { return Theme.Px(6); } }
        protected void PaintPlate(Graphics g, Rectangle face, Color fill, Color edge) {
            using (GraphicsPath shape = Theme.RoundRect(face, Radius))
            using (var brush = new SolidBrush(fill))
            using (var pen = new Pen(edge)) {
                g.FillPath(brush, shape);
                g.DrawPath(pen, shape);
            }
        }
        protected void PaintQuietPlate(Graphics g, Rectangle face) {
            bool lit = Enabled && Hover;
            PaintPlate(g, face, !Enabled ? Theme.Card : Pressed ? Theme.Card :
                                lit ? Theme.Border : Theme.Surface,
                       lit ? Theme.GoldDark : Theme.Border);
        }
        protected static void PaintText(Graphics g, string text, Font font, Rectangle area,
                                        Color ink, TextFormatFlags align) {
            TextRenderer.DrawText(g, text, font, area, ink, align | TextFormatFlags.VerticalCenter |
                TextFormatFlags.SingleLine | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix |
                TextFormatFlags.NoPadding);
        }
        private void Track(bool hover, bool pressed) { Hover = hover; Pressed = pressed; Invalidate(); }
        protected override void OnMouseEnter(EventArgs e) { Track(true, Pressed); base.OnMouseEnter(e); }
        protected override void OnMouseLeave(EventArgs e) { Track(false, false); base.OnMouseLeave(e); }
        protected override void OnMouseDown(MouseEventArgs e) {
            if (e.Button == MouseButtons.Left) Track(Hover, true);
            base.OnMouseDown(e);
        }
        // State is reset before base, which raises Click and may open a dialog.
        protected override void OnMouseUp(MouseEventArgs e) { Track(Hover, false); base.OnMouseUp(e); }
        protected override void OnKeyDown(KeyEventArgs e) {
            if (e.KeyCode == Keys.Space) Track(Hover, true);
            base.OnKeyDown(e);
        }
        protected override void OnKeyUp(KeyEventArgs e) { Track(Hover, false); base.OnKeyUp(e); }
        protected override void OnGotFocus(EventArgs e) { base.OnGotFocus(e); Invalidate(); }
        protected override void OnLostFocus(EventArgs e) { Track(Hover, false); base.OnLostFocus(e); }
        protected override void OnEnabledChanged(EventArgs e) { Track(false, false); base.OnEnabledChanged(e); }
    }

    internal sealed class HeroButton : ThemeButton {
        internal HeroButton() { Font = Theme.Font(15, FontStyle.Bold); Size = new Size(Theme.Px(240), Theme.Px(64)); }
        protected override float Radius { get { return Theme.Px(10); } }
        protected override void PaintFace(Graphics g, Rectangle face) {
            if (!Enabled) PaintPlate(g, face, Theme.Surface, Theme.Border);
            else {
                Color top = Pressed ? Theme.Gold : Hover ? Theme.Blend(Theme.GoldBright, Theme.Text, .4f) : Theme.GoldBright;
                Color bottom = Pressed ? Theme.GoldDark : Hover ? Theme.GoldBright : Theme.Gold;
                // One pixel larger: a gradient brush wraps at its own edges.
                using (var brush = new LinearGradientBrush(Rectangle.Inflate(face, 1, 1), top, bottom,
                                                           LinearGradientMode.Vertical))
                using (GraphicsPath shape = Theme.RoundRect(face, Radius))
                using (var edge = new Pen(Theme.GoldDark)) {
                    g.FillPath(brush, shape);
                    g.DrawPath(edge, shape);
                }
            }
            var area = Rectangle.Inflate(face, -Theme.Px(10), 0);
            if (Enabled && Pressed) area.Offset(0, Theme.Px(1));
            PaintText(g, Text, Font, area, Enabled ? Theme.Bg : Theme.Muted, TextFormatFlags.HorizontalCenter);
        }
    }

    // Glyph is an optional Segoe MDL2 Assets character. A glyph-only button
    // needs AccessibleName from its owner.
    internal sealed class SubtleButton : ThemeButton {
        private string glyph = "";
        internal SubtleButton() { Font = Theme.Font(10); Size = new Size(Theme.Px(120), Theme.Px(38)); }
        internal string Glyph {
            get { return glyph; }
            set { glyph = value ?? ""; Invalidate(); }
        }
        protected override void PaintFace(Graphics g, Rectangle face) {
            PaintQuietPlate(g, face);
            Color ink = Enabled ? ForeColor : Theme.Blend(Theme.Card, Theme.Muted, .6f);
            var area = Rectangle.Inflate(face, -Theme.Px(6), 0);
            if (glyph.Length > 0) {
                Font icons = Theme.Font("Segoe MDL2 Assets", 11);
                Color tint = Enabled ? Theme.Gold : ink;
                if (Text.Length == 0) {
                    PaintText(g, glyph, icons, area, tint, TextFormatFlags.HorizontalCenter);
                    return;
                }
                int icon = Theme.Px(22);
                int words = TextRenderer.MeasureText(g, Text, Font, area.Size,
                    TextFormatFlags.NoPrefix | TextFormatFlags.SingleLine | TextFormatFlags.NoPadding).Width;
                int left = area.X + Math.Max(0, (area.Width - icon - words) / 2);
                PaintText(g, glyph, icons, new Rectangle(left, area.Y, icon, area.Height), tint, TextFormatFlags.Left);
                PaintText(g, Text, Font, new Rectangle(left + icon, area.Y, Math.Max(1, area.Right - left - icon),
                          area.Height), ink, TextFormatFlags.Left);
                return;
            }
            PaintText(g, Text, Font, area, ink, TextFormatFlags.HorizontalCenter);
        }
    }

    // Two stacked lines at 40 logical px or taller, otherwise one line.
    internal sealed class StatusBadge : ThemeButton {
        private string title = "", status = "";
        private StatusKind kind;
        internal StatusBadge() { Size = new Size(Theme.Px(170), Theme.Px(56)); }
        internal string Title { get { return title; } set { title = value ?? ""; Sync(); } }
        internal string Value { get { return status; } set { status = value ?? ""; Sync(); } }
        internal StatusKind Kind { get { return kind; } set { kind = value; Invalidate(); } }
        internal void SetStatus(StatusKind newKind, string value) { Kind = newKind; Value = value; }
        internal static Color ColorOf(StatusKind kind) {
            return kind == StatusKind.Ok ? Theme.Ok : kind == StatusKind.Warn ? Theme.Warn :
                   kind == StatusKind.Err ? Theme.Err : Theme.Muted;
        }
        // Text is what screen readers announce for a button.
        private void Sync() { Text = title + ": " + status; Invalidate(); }
        protected override float Radius { get { return Theme.Px(8); } }
        protected override void PaintFace(Graphics g, Rectangle face) {
            PaintQuietPlate(g, face);
            Color color = ColorOf(kind);
            float d = Theme.Px(8), x = face.X + Theme.Px(12), y = face.Y + (face.Height - d) / 2f;
            float halo = Theme.Px(3);
            using (var glow = new SolidBrush(Color.FromArgb(48, color)))
                g.FillEllipse(glow, x - halo, y - halo, d + halo * 2, d + halo * 2);
            using (var dot = new SolidBrush(color)) g.FillEllipse(dot, x, y, d, d);
            int left = face.X + Theme.Px(30);
            var area = new Rectangle(left, face.Y, Math.Max(1, face.Right - left - Theme.Px(8)), face.Height);
            Font small = Theme.Font(8.5f), strong = Theme.Font(10, FontStyle.Bold);
            Color ink = Enabled ? Theme.Text : Theme.Muted;
            if (Height >= Theme.Px(40)) {
                int pad = Theme.Px(4), half = (area.Height - pad * 2) / 2;
                PaintText(g, title, small, new Rectangle(left, area.Y + pad, area.Width, half),
                          Theme.Muted, TextFormatFlags.Left);
                PaintText(g, status, strong, new Rectangle(left, area.Y + pad + half, area.Width, half),
                          ink, TextFormatFlags.Left);
                return;
            }
            int used = Math.Min(area.Width - 1, TextRenderer.MeasureText(g, title, small, area.Size,
                TextFormatFlags.NoPrefix | TextFormatFlags.SingleLine | TextFormatFlags.NoPadding).Width + Theme.Px(8));
            PaintText(g, title, small, area, Theme.Muted, TextFormatFlags.Left);
            PaintText(g, status, strong, new Rectangle(left + used, area.Y, area.Width - used, area.Height),
                      ink, TextFormatFlags.Left);
        }
    }

    internal sealed class SmoothProgressBar : Control {
        private readonly Timer timer = new Timer();
        private float target, shown, phase;
        private bool running, indeterminate;
        internal SmoothProgressBar() {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.OptimizedDoubleBuffer |
                     ControlStyles.UserPaint | ControlStyles.ResizeRedraw, true);
            SetStyle(ControlStyles.Selectable, false);
            TabStop = false;
            AccessibleRole = AccessibleRole.ProgressBar;
            Size = new Size(Theme.Px(240), Theme.Px(8));
            timer.Interval = 33;
            timer.Tick += delegate { Step(); };
        }
        // Percent, 0..100.
        internal float Value {
            get { return target; }
            set {
                target = float.IsNaN(value) ? 0 : Math.Max(0, Math.Min(100, value));
                UpdateTimer();
            }
        }
        internal bool Running {
            get { return running; }
            set { if (running != value) { running = value; UpdateTimer(); } }
        }
        internal bool Indeterminate {
            get { return indeterminate; }
            set { if (indeterminate != value) { indeterminate = value; phase = 0; UpdateTimer(); } }
        }
        internal bool Animating { get { return timer.Enabled; } }
        private void UpdateTimer() {
            bool live = running && Visible && !Disposing && !IsDisposed;
            if (!live) shown = target;
            bool animate = live && (indeterminate || shown != target);
            if (timer.Enabled != animate) timer.Enabled = animate;
            Invalidate();
        }
        private void Step() {
            if (indeterminate) phase = (phase + .022f) % 1f;
            else {
                shown += (target - shown) * .2f;
                if (Math.Abs(target - shown) < .1f) shown = target;
            }
            UpdateTimer();
        }
        protected override void OnVisibleChanged(EventArgs e) { base.OnVisibleChanged(e); UpdateTimer(); }
        protected override void Dispose(bool disposing) {
            if (disposing) timer.Dispose();
            base.Dispose(disposing);
        }
        protected override void OnPaint(PaintEventArgs e) {
            Graphics g = e.Graphics;
            g.Clear(Theme.Backdrop(this));
            var track = new RectangleF(0, 0, Width - 1, Height - 1);
            if (track.Width < 2 || track.Height < 2) return;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            float radius = track.Height / 2;
            using (GraphicsPath shape = Theme.RoundRect(track, radius)) {
                using (var brush = new SolidBrush(Theme.Border)) g.FillPath(brush, shape);
                if (indeterminate) {
                    if (!running) return;
                    float width = Math.Max(8, track.Width * .38f);
                    var band = new RectangleF(-width + phase * (track.Width + width), 0, width, Height);
                    using (var brush = new LinearGradientBrush(band, Theme.Border, Theme.Border,
                                                               LinearGradientMode.Horizontal)) {
                        var blend = new ColorBlend(3);
                        blend.Colors = new Color[] { Theme.Border, Theme.GoldBright, Theme.Border };
                        blend.Positions = new float[] { 0, .5f, 1 };
                        brush.InterpolationColors = blend;
                        g.SetClip(band, CombineMode.Intersect);
                        g.FillPath(brush, shape);
                    }
                    return;
                }
            }
            if (shown <= 0) return;
            // Never narrower than the bar is tall, so the caps stay round.
            var fill = new RectangleF(0, 0, Math.Max(track.Height, track.Width * shown / 100f), track.Height);
            using (GraphicsPath shape = Theme.RoundRect(fill, radius))
            using (var brush = new LinearGradientBrush(RectangleF.Inflate(fill, 1, 1), Theme.GoldDark,
                                                       Theme.GoldBright, LinearGradientMode.Horizontal))
                g.FillPath(brush, shape);
        }
    }
}
