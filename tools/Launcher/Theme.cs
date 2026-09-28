// The launcher's look: a dark navigation column, a light content area with white cards, one blue accent for the action
// that matters on each page. Every size goes through Ui.S so the window stays sharp and proportioned at any DPI.
using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;

namespace SkyrimModOps
{
    public static class Theme
    {
        public static readonly Color Nav = Color.FromArgb(30, 35, 48);
        public static readonly Color NavHover = Color.FromArgb(42, 49, 66);
        public static readonly Color NavText = Color.FromArgb(203, 213, 225);
        public static readonly Color Page = Color.FromArgb(245, 246, 248);
        public static readonly Color Surface = Color.White;
        public static readonly Color Border = Color.FromArgb(226, 229, 235);
        public static readonly Color Text = Color.FromArgb(31, 41, 55);
        public static readonly Color Grey = Color.FromArgb(107, 114, 128);
        public static readonly Color Accent = Color.FromArgb(37, 99, 235);
        public static readonly Color AccentDark = Color.FromArgb(29, 78, 216);
        public static readonly Color Good = Color.FromArgb(22, 163, 74);
        public static readonly Color Warn = Color.FromArgb(217, 119, 6);
        public static readonly Color Bad = Color.FromArgb(220, 38, 38);

        public static string FontName { get { return Lang.English ? "Segoe UI" : "Microsoft JhengHei UI"; } }
        public static Font Body { get { return new Font(FontName, 10F); } }
        public static Font Small { get { return new Font(FontName, 9F); } }
        public static Font Heading { get { return new Font(FontName, 17F, FontStyle.Bold); } }
        public static Font CardTitle { get { return new Font(FontName, 11.5F, FontStyle.Bold); } }

        public static Button Primary(string text)
        {
            Button b = Flat(text, Accent, Color.White, Accent);
            b.FlatAppearance.MouseOverBackColor = AccentDark;
            b.Font = new Font(FontName, 10.5F, FontStyle.Bold);
            return b;
        }

        public static Button Secondary(string text)
        {
            Button b = Flat(text, Surface, Text, Border);
            b.FlatAppearance.MouseOverBackColor = Color.FromArgb(240, 243, 248);
            return b;
        }

        static Button Flat(string text, Color back, Color fore, Color border)
        {
            Button b = new Button { Text = text, FlatStyle = FlatStyle.Flat, BackColor = back, ForeColor = fore, AutoSize = true,
                                    Padding = Ui.Pd(14, 6, 14, 6), Margin = Ui.Pd(0, 0, 8, 0), Cursor = Cursors.Hand, UseVisualStyleBackColor = false };
            b.FlatAppearance.BorderColor = border;
            b.FlatAppearance.BorderSize = 1;
            return b;
        }

        public static Label Title(string text) { return new Label { Text = text, AutoSize = true, Font = Heading, ForeColor = Text, Margin = Ui.Pd(0, 0, 0, 4) }; }

        public static Label Muted(string text, int width)
        {
            return new Label { Text = text, AutoSize = true, ForeColor = Grey, Font = Small, MaximumSize = new Size(width, 0), Margin = Ui.Pd(0, 0, 0, 8), Tag = "flex" };
        }

        public static Label Line(string text, Color color, int width)
        {
            return new Label { Text = text, AutoSize = true, ForeColor = color, MaximumSize = new Size(width, 0), Margin = Ui.Pd(0, 2, 0, 2), Tag = "flex" };
        }

        // A white card with a title: a padded top-down flow that draws its own border; controls go straight into it.
        public static FlowLayoutPanel Card(Control parent, string title, int width)
        {
            CardPanel card = new CardPanel { FlowDirection = FlowDirection.TopDown, WrapContents = false, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
                                             Padding = Ui.Pd(20, 16, 20, 18), Margin = Ui.Pd(0, 0, 0, 16), BackColor = Surface,
                                             MinimumSize = new Size(width, 0), MaximumSize = new Size(width, 0) };
            if (!string.IsNullOrEmpty(title)) { card.Controls.Add(new Label { Text = title, AutoSize = true, Font = CardTitle, ForeColor = Text, Margin = Ui.Pd(0, 0, 0, 8) }); }
            card.Tag = "card";  // MainForm.ResizeCards finds cards by this
            parent.Controls.Add(card);
            return card;
        }

        public static FlowLayoutPanel Row()
        {
            return new FlowLayoutPanel { AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, WrapContents = false, Margin = Ui.Pd(0, 6, 0, 2), BackColor = Color.Transparent };
        }

        // A small rounded label such as a verdict.
        public static Label Badge(string text, Color color)
        {
            return new Label { Text = " " + text + " ", AutoSize = true, BackColor = color, ForeColor = Color.White, Font = new Font(FontName, 10F, FontStyle.Bold),
                               Padding = Ui.Pd(6, 3, 6, 3), Margin = Ui.Pd(0, 4, 8, 4) };
        }

        sealed class CardPanel : FlowLayoutPanel
        {
            public CardPanel() { DoubleBuffered = true; }

            protected override void OnPaint(PaintEventArgs e)
            {
                base.OnPaint(e);
                using (Pen pen = new Pen(Border)) { e.Graphics.DrawRectangle(pen, 0, 0, Width - 1, Height - 1); }
            }
        }
    }

    // One entry of the navigation column: text, a selected bar on the left.
    public sealed class NavButton : Button
    {
        bool selected;

        public NavButton(string text)
        {
            Text = "   " + text;
            FlatStyle = FlatStyle.Flat;
            FlatAppearance.BorderSize = 0;
            FlatAppearance.MouseOverBackColor = Theme.NavHover;
            BackColor = Theme.Nav; ForeColor = Theme.NavText;
            TextAlign = ContentAlignment.MiddleLeft;
            Font = new Font(Theme.FontName, 11F);
            Height = Ui.S(44); Dock = DockStyle.Top; Cursor = Cursors.Hand;
            UseVisualStyleBackColor = false;
        }

        public bool Selected
        {
            get { return selected; }
            set { selected = value; BackColor = value ? Theme.NavHover : Theme.Nav; ForeColor = value ? Color.White : Theme.NavText; Invalidate(); }
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            if (selected) { using (SolidBrush b = new SolidBrush(Theme.Accent)) { e.Graphics.FillRectangle(b, 0, Ui.S(8), Ui.S(4), Height - Ui.S(16)); } }
        }
    }
}
