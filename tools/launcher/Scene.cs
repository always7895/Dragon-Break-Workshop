using System; using System.Collections.Generic; using System.Drawing; using System.Drawing.Drawing2D;
using System.Drawing.Imaging; using System.Drawing.Text; using System.Globalization; using System.IO; using System.Runtime.InteropServices;
namespace DragonBreak {
    // Colours, type and the picture behind the words. Design space: 1180 x 720, scaled as a whole.
    internal static class Ink {
        internal static readonly Color Bright = Color.FromArgb(0xEC, 0xEA, 0xE3), Body = Color.FromArgb(0xC3, 0xC7, 0xC9),
            Dim = Color.FromArgb(0x8F, 0x95, 0x99), Ember = Color.FromArgb(0xE9, 0xC9, 0x8A), Night = Color.FromArgb(10, 12, 15),
            Gem = Color.FromArgb(0xCF, 0xD3, 0xD4), Line = Color.FromArgb(87, 214, 218, 220), Key = Color.FromArgb(0xA9, 0xAE, 0xB1),
            KeyText = Color.FromArgb(0x0D, 0x10, 0x13);
    }
    internal enum Face { Serif, SerifStrong, Sans, Keys, SerifSmall }
    // GDI+ has no letter spacing: spaced text is drawn one character at a time on whole pixels.
    internal static class Print {
        private static readonly Dictionary<string, Font> fonts = new Dictionary<string, Font>();
        private static readonly Dictionary<string, float> widths = new Dictionary<string, float>();
        private static readonly StringFormat plain = new StringFormat(StringFormat.GenericTypographic) {
            FormatFlags = StringFormat.GenericTypographic.FormatFlags | StringFormatFlags.MeasureTrailingSpaces | StringFormatFlags.NoWrap };
        private static readonly Graphics ruler = Prepare(Graphics.FromImage(new Bitmap(1, 1)));
        // New Windows 11 has Noto Serif TC; every other Windows has JhengHei.
        private static readonly string[][] families = {
            new[] { "Noto Serif TC", "Microsoft JhengHei UI Light", "Microsoft JhengHei UI" },
            new[] { "Noto Serif TC Medium", "Microsoft JhengHei UI" }, new[] { "Microsoft JhengHei UI", "Segoe UI" }, new[] { "Segoe UI Semibold", "Segoe UI" },
            new[] { "Noto Serif TC SemiBold", "Microsoft JhengHei UI" } };
        // The first font of a process makes GDI+ read every installed font, which takes a second or more: done on a pool thread.
        internal static volatile bool Ready;
        internal static void Warm() { lock (fonts) { if (Ready) return; foreach (Face face in Enum.GetValues(typeof(Face))) Width("龍 a", Get(face, 16), 0); Ready = true; } }
        internal static Graphics Prepare(Graphics g) {
            g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit; g.TextContrast = 0; g.SmoothingMode = SmoothingMode.AntiAlias; return g; }
        internal static Font Get(Face face, float px) {
            if (face == Face.SerifStrong && px < 20) face = Face.SerifSmall; // thin strokes vanish at small sizes
            string key = face + "|" + px.ToString("0.0", CultureInfo.InvariantCulture); Font font;
            if (fonts.TryGetValue(key, out font)) return font;
            foreach (string name in families[(int)face]) {
                font = new Font(name, px, FontStyle.Regular, GraphicsUnit.Pixel);
                if (font.Name == name) break; }
            return fonts[key] = font; }
        private static float Glyph(string text, Font font) {
            string key = text + "\n" + font.Name + font.Size; float width;
            if (!widths.TryGetValue(key, out width)) {
                if (widths.Count > 4000) widths.Clear();
                widths[key] = width = ruler.MeasureString(text, font, PointF.Empty, plain).Width; }
            return width; }
        private static IEnumerable<string> Letters(string text) {
            var e = StringInfo.GetTextElementEnumerator(text); while (e.MoveNext()) yield return e.GetTextElement(); }
        internal static float Width(string text, Font font, float spacing) {
            if (spacing == 0) return Glyph(text, font);
            float width = 0; foreach (string c in Letters(text)) width += Glyph(c, font) + spacing;
            return Math.Max(0, width - spacing); }
        // y is the middle of the line; align 0 left, 0.5 centre, 1 right of x.
        internal static float Draw(Graphics g, string text, Font font, Color color, float x, float y, float spacing, float align) {
            float width = Width(text, font, spacing), top = (float)Math.Round(y - font.GetHeight(g) / 2);
            x = (float)Math.Round(x - width * align);
            using (var brush = new SolidBrush(color)) {
                if (spacing == 0) g.DrawString(text, font, brush, x, top, plain);
                else foreach (string c in Letters(text)) { g.DrawString(c, font, brush, (float)Math.Round(x), top, plain); x += Glyph(c, font) + spacing; } }
            return width; }
        private const string NoStart = "。，、；：！？）」』】》・,.;:!?)%", NoEnd = "（「『【《(";
        private static bool Loose(string c) { return c[0] > 0x2E7F || c[0] == ' ' || c[0] == '/' || c[0] == '\\'; }
        // Breaks between Chinese characters and between words. Too long: whole sentences go first, then … ends the line.
        // `even`: how full the last line must be, so that no single word is left alone.
        internal static List<string> Wrap(string text, Font font, float spacing, float width, int most, float even) {
            List<string> best = Wrap(text, font, spacing, width, most); if (best.Count < 2) return best;
            if (best.Count == 2) foreach (char stop in "・。；，") for (int at = text.LastIndexOf(stop, text.Length - 5 < 0 ? 0 : text.Length - 5); at > 2; at = text.LastIndexOf(stop, at - 1)) { // two lines read best when they part at a stop
                string[] pair = { text.Substring(0, stop == '・' ? at : at + 1), text.Substring(at + 1) };
                if (Width(pair[0], font, spacing) <= width && Width(pair[1], font, spacing) <= width) return new List<string>(pair); }
            for (float w = width; w > width * .55f; w -= font.Size / 2) { List<string> next = Wrap(text, font, spacing, w, 99);
                if (next.Count > best.Count) break; best = next; if (Width(best[best.Count - 1], font, spacing) >= even * w) break; }
            return best; }
        private static List<string> Wrap(string text, Font font, float spacing, float width, int most) {
            var units = new List<string>(); var lines = new List<string>(); string last = "", line = "";
            foreach (string c in Letters(text)) {
                int n = units.Count - 1;
                if (n < 0 || (Loose(last) || Loose(c)) && NoStart.IndexOf(c[0]) < 0 && NoEnd.IndexOf(last[0]) < 0 || Width(units[n] + c, font, spacing) > width) units.Add(c);
                else units[n] += c;
                last = c; }
            foreach (string unit in units)
                if (line.Length > 0 && Width((line + unit).TrimEnd(), font, spacing) > width) { lines.Add(line.TrimEnd()); line = unit.TrimStart(); }
                else line += unit;
            if (line.Length > 0) lines.Add(line.TrimEnd());
            if (lines.Count <= most) return lines;
            int stop = text.TrimEnd('。').LastIndexOf('。');
            if (stop > 0) return Wrap(text.Substring(0, stop + 1), font, spacing, width, most);
            string tail = lines[most - 1];
            while (tail.Length > 1 && Width(tail + "…", font, spacing) > width) tail = tail.Substring(0, tail.Length - 1);
            lines[most - 1] = tail + "…"; return lines.GetRange(0, most); }
    }
    // Mist, ruins and the dragon ring: scaled once per window size; only the lit part of the ring is drawn again.
    internal sealed class Scene : IDisposable {
        internal const int Width = 1180, Height = 720;
        private const float CentreX = 383, CentreY = 313, Band = 181, Break = -37, Sweep = 318; // the ring in design space
        internal readonly float Scale; private readonly PointF origin;
        private readonly Bitmap still, lit; private readonly Rectangle ring;
        internal readonly Bitmap Picture; // what the words are drawn on
        private float shown = -1;
        internal static Stream Asset(string name) { return typeof(Scene).Assembly.GetManifestResourceStream(name); }
        internal static Icon Icon(int size) { using (Stream s = Asset("icon")) return new Icon(s, size, size); }
        internal Scene(Size size) {
            Scale = Math.Min(size.Width / (float)Width, size.Height / (float)Height);
            origin = new PointF((size.Width - Width * Scale) / 2, (size.Height - Height * Scale) / 2);
            still = new Bitmap(size.Width, size.Height, PixelFormat.Format32bppPArgb); Picture = new Bitmap(size.Width, size.Height, PixelFormat.Format32bppPArgb);
            ring = Box(78, 58, 540, 540); lit = new Bitmap(ring.Width, ring.Height, PixelFormat.Format32bppPArgb);
            using (Graphics g = Graphics.FromImage(still)) {
                g.InterpolationMode = InterpolationMode.HighQualityBilinear; g.PixelOffsetMode = PixelOffsetMode.HighQuality; g.Clear(Ink.Night);
                using (var land = new Bitmap(Asset("background"))) {
                    float zoom = Math.Max(size.Width * 1.18f / land.Width, size.Height * 1.0878f / land.Height), w = land.Width * zoom, h = land.Height * zoom;
                    const float b = .74f, s = .9f, r = (1 - s) * .213f * b, n = (1 - s) * .715f * b, u = (1 - s) * .072f * b;
                    Paint(g, land, new RectangleF(size.Width - w, (size.Height - h) * .6f, w, h), new ColorMatrix(new[] {
                        new[] { r + s * b, r, r, 0, 0 }, new[] { n, n + s * b, n, 0, 0 }, new[] { u, u, u + s * b, 0, 0 }, new[] { 0, 0, 0, 1f, 0 }, new[] { 0, 0, 0, 0, 1f } })); }
                Veil(g, new RectangleF(0, 0, size.Width, size.Height), 0, new[] { .62f, .18f, .70f, .82f }, new[] { 0, .46f, .78f, 1 }, Color.FromArgb(7, 9, 11));
                Veil(g, new RectangleF(0, size.Height * .76f, size.Width, size.Height * .24f), 90, new[] { 0f, .86f }, new[] { 0f, 1 }, Color.FromArgb(6, 8, 10));
                using (var emblem = new Bitmap(Asset("emblem"))) using (var sized = new Bitmap(ring.Width, ring.Height, PixelFormat.Format32bppPArgb)) {
                    using (Graphics once = Graphics.FromImage(sized)) { once.InterpolationMode = InterpolationMode.HighQualityBicubic; once.PixelOffsetMode = PixelOffsetMode.HighQuality; once.DrawImage(emblem, 0, 0, ring.Width, ring.Height); }
                    g.DrawImageUnscaled(sized, ring.Location);
                    using (Graphics l = Graphics.FromImage(lit)) { l.InterpolationMode = InterpolationMode.NearestNeighbor; l.PixelOffsetMode = PixelOffsetMode.Half;
                        Paint(l, sized, new RectangleF(0, 0, ring.Width, ring.Height), new ColorMatrix(new[] {
                            new[] { 1.58f, 0, 0, 0, 0 }, new[] { 0, 1.52f, 0, 0, 0 }, new[] { 0, 0, 1.40f, 0, 0 }, new[] { 0, 0, 0, 1f, 0 }, new[] { .03f, .024f, .012f, 0, 1f } })); } }
            }
            Light(0); if (Print.Ready) Mark(); }
        internal void Mark() {
            foreach (Bitmap on in new[] { still, Picture }) using (Graphics g = Print.Prepare(Graphics.FromImage(on))) {
                Text(g, "龍破工坊", Face.SerifStrong, 20, Color.FromArgb(0xD9, 0xD8, 0xD1), CentreX, 622, 12.4f, .5f);
                Text(g, "DRAGON BREAK WORKSHOP", Face.Keys, 10.5f, Ink.Dim, CentreX, 648, 4.6f, .5f); } }
        private static void Paint(Graphics g, Image image, RectangleF to, ColorMatrix colours) {
            using (var how = new ImageAttributes()) { how.SetColorMatrix(colours); how.SetWrapMode(WrapMode.TileFlipXY);
                g.DrawImage(image, new[] { to.Location, new PointF(to.Right, to.Top), new PointF(to.Left, to.Bottom) }, new RectangleF(0, 0, image.Width, image.Height), GraphicsUnit.Pixel, how); } }
        private static void Veil(Graphics g, RectangleF area, float angle, float[] alpha, float[] at, Color colour) {
            var around = RectangleF.Inflate(area, 1, 1); // a gradient brush repeats its first pixel at the edge
            using (var brush = new LinearGradientBrush(around, colour, colour, angle)) {
                brush.InterpolationColors = new ColorBlend { Positions = at, Colors = Array.ConvertAll(alpha, a => Color.FromArgb((int)(a * 255), colour)) };
                g.FillRectangle(brush, area); } }
        internal Rectangle Box(float x, float y, float w, float h) {
            int left = (int)Math.Round(origin.X + x * Scale), top = (int)Math.Round(origin.Y + y * Scale);
            return new Rectangle(left, top, (int)Math.Round(origin.X + (x + w) * Scale) - left, (int)Math.Round(origin.Y + (y + h) * Scale) - top); }
        // Text in design units on the whole picture.
        internal float Text(Graphics g, string text, Face face, float px, Color colour, float x, float y, float spacing, float align) {
            return Print.Draw(g, text, Print.Get(face, px * Scale), colour, origin.X + x * Scale, origin.Y + y * Scale, spacing * Scale, align) / Scale; }
        // Lights the knotwork clockwise from the break; returns the changed area.
        internal Rectangle Light(float percent) {
            if (percent < 0) shown = -1;
            percent = Math.Max(0, Math.Min(100, percent));
            if (Math.Abs(percent - shown) < .1f) return Rectangle.Empty;
            using (Graphics g = Graphics.FromImage(Picture)) {
                g.CompositingMode = CompositingMode.SourceCopy;
                if (shown < 0) g.DrawImageUnscaled(still, 0, 0); else g.DrawImage(still, ring, ring, GraphicsUnit.Pixel);
                g.CompositingMode = CompositingMode.SourceOver; g.SmoothingMode = SmoothingMode.AntiAlias;
                float end = Sweep * percent / 100, soft = Math.Min(14, end); var centre = Centre();
                if (percent > 0) {
                    using (var brush = new TextureBrush(lit)) { brush.TranslateTransform(ring.X, ring.Y); Pie(g, brush, centre, Break, end - soft); }
                    for (int i = 0; i < 14; i++) using (var how = new ImageAttributes()) { // the last degrees fade in
                        how.SetColorMatrix(new ColorMatrix { Matrix33 = 1 - (i + .5f) / 14 });
                        using (var brush = new TextureBrush(lit, new Rectangle(0, 0, lit.Width, lit.Height), how)) { brush.TranslateTransform(ring.X, ring.Y); Pie(g, brush, centre, Break + end - soft + soft * i / 14, soft / 14); } }
                    double tip = (Break + end - soft / 2) * Math.PI / 180;
                    Glow(g, new PointF(centre.X + (float)Math.Cos(tip) * Band * Scale, centre.Y + (float)Math.Sin(tip) * Band * Scale), 44 * Scale, 84);
                    Glow(g, new PointF(centre.X + (float)Math.Cos(tip) * Band * Scale, centre.Y + (float)Math.Sin(tip) * Band * Scale), 13 * Scale, 200); } }
            shown = percent; return ring; }
        // A plain field under an edit box, which cannot be transparent; fades into the picture. Light(-1) removes it.
        internal Color Calm(Rectangle area) {
            int soft = (int)(40 * Scale); Rectangle all = Rectangle.Intersect(Rectangle.Inflate(area, soft, soft / 2), new Rectangle(Point.Empty, Picture.Size));
            BitmapData data = Picture.LockBits(all, ImageLockMode.ReadWrite, PixelFormat.Format32bppPArgb); var p = new byte[data.Stride * all.Height]; Marshal.Copy(data.Scan0, p, 0, p.Length);
            var sum = new long[3]; long n = 0;
            for (int y = area.Top - all.Top; y < area.Bottom - all.Top; y++) for (int x = area.Left - all.Left; x < area.Right - all.Left; x++, n++) for (int c = 0; c < 3; c++) sum[c] += p[y * data.Stride + 4 * x + c];
            for (int y = 0; y < all.Height; y++) for (int x = 0; x < all.Width; x++) {
                float dx = Math.Max(0, Math.Max(area.Left - all.Left - x, x - (area.Right - 1 - all.Left))) / (float)soft, dy = 2f * Math.Max(0, Math.Max(area.Top - all.Top - y, y - (area.Bottom - 1 - all.Top))) / soft;
                float t = Math.Max(0, 1 - (float)Math.Sqrt(dx * dx + dy * dy)); t = t * t * (3 - 2 * t);
                for (int c = 0; c < 3; c++) { int at = y * data.Stride + 4 * x + c; p[at] = (byte)(p[at] + (sum[c] / n - p[at]) * t + .5f); } }
            Marshal.Copy(p, 0, data.Scan0, p.Length); Picture.UnlockBits(data); return Color.FromArgb((int)(sum[2] / n), (int)(sum[1] / n), (int)(sum[0] / n)); }
        private PointF Centre() { return new PointF(origin.X + CentreX * Scale, origin.Y + CentreY * Scale); }
        private void Pie(Graphics g, Brush brush, PointF c, float from, float sweep) {
            float r = 300 * Scale; if (sweep > 0) g.FillPie(brush, c.X - r, c.Y - r, 2 * r, 2 * r, from, sweep); }
        private static void Glow(Graphics g, PointF at, float r, int alpha) {
            using (var path = new GraphicsPath()) { path.AddEllipse(at.X - r, at.Y - r, 2 * r, 2 * r);
                using (var brush = new PathGradientBrush(path) { CenterPoint = at, CenterColor = Color.FromArgb(alpha, 255, 226, 170), SurroundColors = new[] { Color.FromArgb(0, 233, 201, 138) } }) {
                    brush.SetSigmaBellShape(1f); g.FillPath(brush, path); } } }
        public void Dispose() { still.Dispose(); lit.Dispose(); Picture.Dispose(); }
    }
}
