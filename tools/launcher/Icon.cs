using System; using System.Drawing; using System.Drawing.Drawing2D;
using System.Drawing.Imaging; using System.IO; using System.Runtime.InteropServices;
using System.Text; namespace DragonBreak {
    // Original vector mascot: a grumpy-cute, dragon-crowned workshop guardian.
    // Draw works at any square resolution; tiny icons retain only the silhouette and eyes.
    internal static class DragonMascot {
        private static readonly Color Ink = ColorTranslator.FromHtml("#1B1C20");
        private static readonly Color Slate = ColorTranslator.FromHtml("#3A3D45");
        private static readonly Color Membrane = ColorTranslator.FromHtml("#2A2C33");
        private static readonly Color Brass = ColorTranslator.FromHtml("#C8A96A");
        private static readonly Color Ember = ColorTranslator.FromHtml("#E0452B");
        private static readonly Color Glow = ColorTranslator.FromHtml("#F2A03D");
        private static readonly Color Ivory = ColorTranslator.FromHtml("#F6F0DF");
        [DllImport("user32.dll", SetLastError = true)]
        private static extern bool DestroyIcon(IntPtr icon);
        private static PointF[] Points(params float[] xy) {
            var points = new PointF[xy.Length / 2]; for (int i = 0; i < points.Length; i++)
                points[i] = new PointF(xy[i * 2], xy[i * 2 + 1]); return points; }
        private static void Polygon(Graphics g, Brush brush, params float[] xy) {
            g.FillPolygon(brush, Points(xy)); }
        private static void Stroke(Graphics g, Pen pen, params float[] xy) {
            g.DrawLines(pen, Points(xy)); }
        // Snap icon-scale geometry to physical pixels instead of relying on subpixel lines.
        private static float Snap(float value, int size) {
            return (float)Math.Round(value * size / 100f) * 100f / size; }
        private static PointF[] MiniPoints(int size, params float[] xy) {
            var points = Points(xy); for (int i = 0; i < points.Length; i++)
                points[i] = new PointF(Snap(points[i].X, size), Snap(points[i].Y, size));
            return points; } private static void Mini(Graphics g, int size) {
            // Pixel snapped horns, head and large ember eyes. The 16 px eyes are
            // each four physical pixels wide, remaining legible in Explorer.
            using (var black = new SolidBrush(Ink))
            using (var slate = new SolidBrush(Color.FromArgb(107, 112, 128)))
            using (var bone = new SolidBrush(Color.FromArgb(207, 198, 176)))
            using (var red = new SolidBrush(Color.FromArgb(224, 69, 43)))
            using (var redRim = new SolidBrush(Color.FromArgb(158, 42, 26)))
            using (var iris = new SolidBrush(Color.FromArgb(242, 160, 61)))
            using (var tooth = new SolidBrush(Ivory)) {
                g.FillPolygon(black, MiniPoints(size, 28, 43, 7, 5, 4, 0, 20, 16, 16, 1, 42, 38));
                g.FillPolygon(black, MiniPoints(size, 57, 37, 78, 13, 97, 0, 86, 21, 99, 7, 77, 44));
                g.FillPolygon(bone, MiniPoints(size, 4, 1, 16, 1, 22, 17, 11, 13));
                g.FillPolygon(bone, MiniPoints(size, 97, 1, 87, 8, 83, 19, 93, 13));
                using (var rim = new Pen(Color.FromArgb(107, 112, 128),
                                        size == 16 ? 7f : size == 24 ? 5f : 3.4f)) {
                    rim.LineJoin = LineJoin.Round;
                    g.DrawLines(rim, MiniPoints(size, 5, 7, 17, 28, 28, 36));
                    g.DrawLines(rim, MiniPoints(size, 96, 4, 78, 24, 70, 34)); }
                var head = MiniPoints(size, 18, 36, 84, 36, 88, 78, 16, 80);
                g.FillEllipse(black, Snap(16, size), Snap(30, size),
                    Snap(72, size), Snap(54, size));
                using (var rim = new Pen(Color.FromArgb(107, 112, 128),
                                         size == 16 ? 7f : size == 24 ? 5f : 3.3f)) {
                    rim.StartCap = LineCap.Round; rim.EndCap = LineCap.Round;
                    g.DrawLines(rim, MiniPoints(size, 19, 48, 22, 39, 34, 33, 49, 33)); }
                if (size == 32) {
                    g.FillPolygon(slate, MiniPoints(size, 25, 67, 33, 70, 35, 74, 28, 75));
                    g.FillPolygon(slate, MiniPoints(size, 68, 68, 76, 68, 71, 75, 66, 75));
                    g.FillPolygon(tooth, MiniPoints(size, 43, 76, 50, 76, 47, 85));
                    g.FillPolygon(tooth, MiniPoints(size, 67, 75, 72, 73, 70, 83)); }
                float x1=Snap(25,size), x2=Snap(57,size), y=Snap(43,size);
                float width=Snap(25,size), height=Snap(25,size);
                g.FillEllipse(redRim, x1, y, width, height);
                g.FillEllipse(redRim, x2, y, width, height); float inset=Snap(3,size);
                g.FillEllipse(red, x1+inset, y+inset, width-2*inset, height-2*inset);
                g.FillEllipse(red, x2+inset, y+inset, width-2*inset, height-2*inset);
                float center=Snap(10,size), irisSize=Snap(9,size);
                g.FillEllipse(iris, x1+center, y+center, irisSize, irisSize);
                g.FillEllipse(iris, x2+center, y+center, irisSize, irisSize);
                if (size == 32) {
                    g.FillEllipse(tooth, x1+Snap(6,size), y+Snap(5,size), Snap(4,size), Snap(4,size));
                    g.FillEllipse(tooth, x2+Snap(6,size), y+Snap(5,size), Snap(4,size), Snap(4,size));
                } } } internal static void Draw(Graphics g, int size) {
            if (size < 1) throw new ArgumentOutOfRangeException("size");
            GraphicsState saved = g.Save(); try { g.SmoothingMode = SmoothingMode.AntiAlias;
                g.PixelOffsetMode = PixelOffsetMode.HighQuality;
                g.ScaleTransform(size / 100f, size / 100f);
                using (var plate = new GraphicsPath())
                using (var surface = new SolidBrush(Color.FromArgb(20, 22, 26)))
                using (var border = new Pen(Brass, size <= 24 ? 2.4f : 1.5f)) {
                    plate.AddArc(2, 2, 22, 22, 180, 90);
                    plate.AddArc(76, 2, 22, 22, 270, 90);
                    plate.AddArc(76, 76, 22, 22, 0, 90);
                    plate.AddArc(2, 76, 22, 22, 90, 90); plate.CloseFigure();
                    g.FillPath(surface, plate);
                    // A soft 55%-opacity #7A2A1C ember halo, clipped to the plate,
                    // shines between the nearly black dragon and the background.
                    using (var gradientShape = new GraphicsPath()) {
                        gradientShape.AddEllipse(7, 9, 86, 84);
                        using (var radial = new PathGradientBrush(gradientShape)) {
                            radial.CenterPoint = new PointF(50, 51);
                            radial.CenterColor = Color.FromArgb(140, 122, 42, 28);
                            radial.SurroundColors = new[] { Color.FromArgb(0, 122, 42, 28) };
                            GraphicsState clipping = g.Save(); g.SetClip(plate);
                            g.FillEllipse(radial, 7, 9, 86, 84); g.Restore(clipping); } }
                    // Three clearly separated brass arcs; jagged splits disrupt the timeline.
                    if (size >= 32) { using (var broken = new Pen(Brass, 3f)) {
                            broken.StartCap = LineCap.Round; broken.EndCap = LineCap.Round;
                            g.DrawArc(broken, 12, 12, 76, 76, 4, 85);
                            g.DrawArc(broken, 12, 12, 76, 76, 106, 103);
                            g.DrawArc(broken, 12, 12, 76, 76, 226, 115);
                            Stroke(g, broken, 42, 87, 49, 82, 54, 90);
                            Stroke(g, broken, 20, 28, 25, 25, 22, 20);
                            Stroke(g, broken, 87, 42, 81, 48, 91, 50); } }
                    g.DrawPath(border, plate); } if (size <= 32) { Mini(g, size); return; }
                using (var black = new SolidBrush(Ink))
                using (var slate = new SolidBrush(Slate))
                using (var cheek = new SolidBrush(Color.FromArgb(42, 44, 51)))
                using (var darkRed = new SolidBrush(Color.FromArgb(158, 42, 26)))
                using (var red = new SolidBrush(Ember))
                using (var amber = new SolidBrush(Glow))
                using (var yellow = new SolidBrush(Color.FromArgb(255, 209, 102)))
                using (var bone = new SolidBrush(Color.FromArgb(207, 198, 176)))
                using (var tooth = new SolidBrush(Ivory))
                using (var wing = new SolidBrush(Membrane))
                using (var rim = new Pen(Color.FromArgb(107, 112, 128), 2.5f))
                using (var dark = new Pen(Color.FromArgb(11, 12, 16), 2.8f)) {
                    rim.StartCap=LineCap.Round; rim.EndCap=LineCap.Round;
                    rim.LineJoin=LineJoin.Round;
                    // Folded bat wings and an upper-left directional rim light.
                    Polygon(g, wing, 33, 70, 18, 62, 5, 45, 14, 69, 24, 66, 29, 80, 40, 85);
                    Polygon(g, wing, 66, 69, 79, 55, 95, 45, 86, 67, 78, 63, 77, 81, 62, 85);
                    Stroke(g, rim, 8, 48, 18, 62, 33, 72);
                    Stroke(g, rim, 79, 55, 90, 47, 87, 58);
                    g.FillEllipse(black, 26, 69, 49, 26);
                    Polygon(g, slate, 37, 77, 46, 82, 59, 80, 68, 77, 59, 89, 42, 89);
                    // Long backward-swept crown horns extend beyond the broken circle.
                    Polygon(g, black, 29, 40, 12, 25, 1, 3, 18, 17, 14, 0, 32, 18, 42, 36);
                    Polygon(g, black, 59, 35, 73, 19, 97, 0, 85, 21, 99, 7, 85, 40, 70, 45);
                    Polygon(g, slate, 18, 20, 8, 6, 24, 24, 34, 36, 28, 33);
                    Polygon(g, slate, 79, 23, 93, 6, 76, 32, 66, 39);
                    Polygon(g, bone, 1, 3, 14, 0, 20, 16, 10, 14);
                    Polygon(g, bone, 97, 0, 99, 7, 85, 20, 82, 15);
                    Stroke(g, rim, 3, 5, 16, 27, 28, 37);
                    Stroke(g, rim, 94, 4, 74, 25, 69, 35);
                    // The large rounded head covers approximately 78% of the plate.
                    using (var skull = new GraphicsPath()) {
                        skull.AddBezier(19, 43, 24, 27, 43, 24, 61, 29);
                        skull.AddBezier(61, 29, 82, 30, 91, 43, 87, 61);
                        skull.AddBezier(87, 61, 77, 77, 64, 81, 43, 79);
                        skull.AddBezier(43, 79, 14, 77, 13, 54, 19, 43);
                        skull.CloseFigure(); g.FillPath(black, skull);
                        g.DrawBezier(rim, 19, 49, 19, 34, 35, 27, 52, 28); }
                    // Three brow-ridge spikes remain distinct from the larger horns.
                    Polygon(g, black, 35, 34, 33, 19, 45, 31, 49, 34);
                    Polygon(g, black, 48, 30, 52, 16, 59, 32, 63, 35);
                    Polygon(g, black, 62, 34, 73, 23, 70, 43, 62, 41);
                    Polygon(g, cheek, 22, 62, 33, 63, 40, 71, 31, 75, 22, 70);
                    Polygon(g, cheek, 69, 64, 78, 61, 83, 69, 73, 75, 65, 72);
                    Polygon(g, slate, 51, 61, 66, 55, 80, 60, 78, 68, 61, 71, 48, 68);
                    Stroke(g, rim, 26, 42, 40, 35, 54, 38);
                    using (var brow = new Pen(Color.FromArgb(9,10,12), 4.4f)) {
                        Stroke(g, brow, 27, 46, 44, 43); Stroke(g, brow, 55, 41, 77, 45); }
                    // Larger ember eyes, dark red rim, amber iris and white glint.
                    g.FillEllipse(darkRed, 27, 47, 20, 20);
                    g.FillEllipse(darkRed, 57, 46, 21, 21);
                    g.FillEllipse(red, 29, 49, 16, 16); g.FillEllipse(red, 59, 48, 17, 17);
                    g.FillEllipse(amber, 35, 54, 9, 9); g.FillEllipse(amber, 65, 53, 9, 9);
                    g.FillEllipse(tooth, 34, 50, 3.5f, 3.5f);
                    g.FillEllipse(tooth, 64, 49, 3.5f, 3.5f);
                    // Short snout, faint nostrils, little snarl and two fangs.
                    g.FillEllipse(black, 70, 61, 3, 2.5f);
                    g.FillEllipse(black, 76, 62, 3, 2.5f);
                    Stroke(g, dark, 52, 71, 63, 74, 79, 70);
                    Polygon(g, tooth, 54, 71, 60, 72, 57, 77);
                    Polygon(g, tooth, 71, 72, 76, 70, 74, 77);
                    // Flame emerges from the outer mouth corner, crossing plate edge.
                    Polygon(g, red, 78, 72, 86, 64, 94, 54, 93, 68, 100, 65, 95, 79,
                                   100, 88, 89, 82, 82, 80);
                    Polygon(g, amber, 82, 73, 89, 65, 92, 62, 91, 75, 97, 74, 91, 82, 85, 79);
                    Polygon(g, yellow, 84, 74, 90, 70, 89, 79, 86, 78); } }
            finally { g.Restore(saved); } } internal static Bitmap Render(int size) {
            var bitmap = new Bitmap(size, size, PixelFormat.Format32bppArgb);
            using (var g = Graphics.FromImage(bitmap)) Draw(g, size); return bitmap; }
        internal static void WriteIco(string target) {
            int[] sizes = { 16, 24, 32, 48, 64, 256 };
            var entries = new byte[sizes.Length][]; for (int i = 0; i < sizes.Length; i++) {
                using (var bitmap = Render(sizes[i]))
                using (var buffer = new MemoryStream()) {
                    bitmap.Save(buffer, ImageFormat.Png); entries[i] = buffer.ToArray(); } }
            string folder = Path.GetDirectoryName(Path.GetFullPath(target));
            Directory.CreateDirectory(folder);
            using (var writer = new BinaryWriter(File.Create(target))) {
                writer.Write((ushort)0); writer.Write((ushort)1);
                writer.Write((ushort)sizes.Length); int offset = 6 + sizes.Length * 16;
                for (int i = 0; i < sizes.Length; i++) {
                    writer.Write((byte)(sizes[i] == 256 ? 0 : sizes[i]));
                    writer.Write((byte)(sizes[i] == 256 ? 0 : sizes[i]));
                    writer.Write((byte)0); writer.Write((byte)0);
                    writer.Write((ushort)1); writer.Write((ushort)32);
                    writer.Write(entries[i].Length); writer.Write(offset);
                    offset += entries[i].Length; }
                foreach (byte[] entry in entries) writer.Write(entry); } }
        internal static Icon CreateIcon() { using (var bitmap = Render(32)) {
                IntPtr hicon = bitmap.GetHicon(); try {
                    using (var borrowed = Icon.FromHandle(hicon))
                        return (Icon)borrowed.Clone(); } finally { DestroyIcon(hicon); } } }
        internal static void RenderSheet(string output) {
            using (var image = new Bitmap(512, 512, PixelFormat.Format32bppArgb))
            using (var g = Graphics.FromImage(image)) { g.Clear(Color.FromArgb(20, 22, 26));
                int[] sizes = {256, 64, 48, 32, 24, 16};
                Point[] pos = {new Point(22, 90), new Point(334, 74), new Point(346, 190),
                               new Point(354, 290), new Point(359, 362), new Point(363, 418)};
                for (int i = 0; i < sizes.Length; i++) { GraphicsState saved = g.Save();
                    g.TranslateTransform(pos[i].X, pos[i].Y); Draw(g, sizes[i]);
                    g.Restore(saved); } using (var label = new Font("Segoe UI", 11))
                using (var color = new SolidBrush(Color.FromArgb(230,225,214))) {
                    g.DrawString("DRAGON BREAK WORKSHOP", new Font("Constantia", 18, FontStyle.Bold),
                                 color, 20, 18); for (int i = 0; i < sizes.Length; i++)
                        g.DrawString(sizes[i] + " px", label, color,
                                     pos[i].X, pos[i].Y + sizes[i] + 4); }
                image.Save(output, ImageFormat.Png); } } } }
