using System;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Drawing.Imaging;
using System.IO;
using System.Reflection;
using System.Windows.Forms;

namespace DragonBreak {
    // One owner-approved PNG supplies the application icon, header, previews
    // and taskbar/tray. The installer ICO is embedded as the Win32 icon.
    internal static class DragonMascot {
        private const string Resource = "DragonBreakMascot";
        private static Bitmap Source() {
            using (Stream content = Assembly.GetExecutingAssembly()
                   .GetManifestResourceStream(Resource)) {
                if (content == null)
                    throw new InvalidDataException("Embedded approved dragon mascot missing");
                using (var image = new Bitmap(content))
                    return new Bitmap(image);
            }
        }
        private static int Clamp(int value) {
            return value < 0 ? 0 : value > 255 ? 255 : value;
        }
        private static Bitmap SharpenSmall(Bitmap original) {
            var enhanced = new Bitmap(original.Width, original.Height,
                                      PixelFormat.Format32bppArgb);
            // Mild unsharp mask at 16/24/32 physical pixels: keep original
            // alpha while increasing eye/rim definition without hard edges.
            for (int y = 0; y < original.Height; y++)
                for (int x = 0; x < original.Width; x++) {
                    Color pixel = original.GetPixel(x, y);
                    if (pixel.A == 0) { enhanced.SetPixel(x, y, Color.Transparent); continue; }
                    int r = 0, g = 0, b = 0, count = 0;
                    for (int dy = -1; dy <= 1; dy++)
                        for (int dx = -1; dx <= 1; dx++) {
                            int xx = Math.Max(0, Math.Min(original.Width - 1, x + dx));
                            int yy = Math.Max(0, Math.Min(original.Height - 1, y + dy));
                            Color sample = original.GetPixel(xx, yy);
                            r += sample.R; g += sample.G; b += sample.B; count++;
                        }
                    enhanced.SetPixel(x, y, Color.FromArgb(pixel.A,
                        Clamp((int)Math.Round(pixel.R * 1.3 - r * .3 / count)),
                        Clamp((int)Math.Round(pixel.G * 1.3 - g * .3 / count)),
                        Clamp((int)Math.Round(pixel.B * 1.3 - b * .3 / count))));
                }
            return enhanced;
        }
        private static Bitmap RimSmall(Bitmap original) {
            // One-pixel warm, semi-transparent edge for dark taskbars, only at
            // physical 16/24 px. The larger mascot retains its exact artwork.
            var outlined = new Bitmap(original.Width, original.Height,
                                      PixelFormat.Format32bppArgb);
            for (int y = 0; y < original.Height; ++y)
                for (int x = 0; x < original.Width; ++x) {
                    Color existing = original.GetPixel(x, y);
                    if (existing.A > 32) {
                        outlined.SetPixel(x, y, existing);
                        continue;
                    }
                    bool neighbor = false;
                    for (int dy = -1; dy <= 1 && !neighbor; ++dy)
                        for (int dx = -1; dx <= 1; ++dx) {
                            if (dx == 0 && dy == 0) continue;
                            int xx = x + dx, yy = y + dy;
                            if (xx < 0 || yy < 0 ||
                                xx >= original.Width || yy >= original.Height)
                                continue;
                            if (original.GetPixel(xx, yy).A >= 112) {
                                neighbor = true; break;
                            }
                        }
                    outlined.SetPixel(x, y, neighbor
                        ? Color.FromArgb(153, 244, 232, 213) : existing);
                }
            return outlined;
        }
        internal static Bitmap Render(int size) {
            if (size < 1 || size > 4096)
                throw new ArgumentOutOfRangeException("size");
            using (Bitmap source = Source()) {
                var output = new Bitmap(size, size, PixelFormat.Format32bppArgb);
                using (Graphics g = Graphics.FromImage(output)) {
                    g.Clear(Color.Transparent);
                    g.CompositingMode = CompositingMode.SourceCopy;
                    g.InterpolationMode = InterpolationMode.HighQualityBicubic;
                    g.PixelOffsetMode = PixelOffsetMode.HighQuality;
                    g.DrawImage(source, new Rectangle(0, 0, size, size),
                                new Rectangle(0, 0, source.Width, source.Height),
                                GraphicsUnit.Pixel);
                }
                if (size > 32) return output;
                using (output)
                using (Bitmap sharpened = SharpenSmall(output)) {
                    return (size == 16 || size == 24)
                        ? RimSmall(sharpened) : new Bitmap(sharpened);
                }
            }
        }
        internal static void Draw(Graphics g, int size) {
            using (Bitmap image = Render(size))
                g.DrawImage(image, 0, 0, size, size);
        }
        internal static Icon CreateIcon() {
            // Extract the icon from this executable's Win32 resource; never
            // require a writable or discoverable source path at runtime.
            using (Icon embedded = Icon.ExtractAssociatedIcon(Application.ExecutablePath)) {
                if (embedded == null)
                    throw new InvalidDataException("Embedded Win32 dragon ICO unavailable");
                return (Icon)embedded.Clone();
            }
        }
        private static byte[] DIB(Bitmap bitmap) {
            int size = bitmap.Width;
            int maskRow = ((size + 31) / 32) * 4;
            using (var mem = new MemoryStream())
            using (var writer = new BinaryWriter(mem)) {
                writer.Write(40); writer.Write(size); writer.Write(size * 2);
                writer.Write((ushort)1); writer.Write((ushort)32);
                writer.Write(0); writer.Write(size * size * 4 + maskRow * size);
                writer.Write(0); writer.Write(0); writer.Write(0); writer.Write(0);
                for (int y = size - 1; y >= 0; --y)
                    for (int x = 0; x < size; ++x) {
                        Color c = bitmap.GetPixel(x, y);
                        writer.Write(c.B); writer.Write(c.G);
                        writer.Write(c.R); writer.Write(c.A);
                    }
                for (int y = size - 1; y >= 0; --y) {
                    var row = new byte[maskRow];
                    for (int x = 0; x < size; ++x)
                        if (bitmap.GetPixel(x, y).A < 16)
                            row[x / 8] |= (byte)(0x80 >> (x % 8));
                    writer.Write(row);
                }
                return mem.ToArray();
            }
        }
        internal static void WriteIco(string target) {
            int[] sizes = {16, 24, 32, 48, 64, 256};
            var entries = new byte[sizes.Length][];
            for (int i = 0; i < sizes.Length; i++) {
                using (Bitmap bitmap = Render(sizes[i])) {
                    if (sizes[i] == 256) {
                        using (var mem = new MemoryStream()) {
                            bitmap.Save(mem, ImageFormat.Png);
                            entries[i] = mem.ToArray();
                        }
                    } else entries[i] = DIB(bitmap);
                }
            }
            string folder = Path.GetDirectoryName(Path.GetFullPath(target));
            Directory.CreateDirectory(folder);
            using (var writer = new BinaryWriter(File.Create(target))) {
                writer.Write((ushort)0); writer.Write((ushort)1);
                writer.Write((ushort)sizes.Length);
                int offset = 6 + sizes.Length * 16;
                for (int i = 0; i < sizes.Length; ++i) {
                    writer.Write((byte)(sizes[i] == 256 ? 0 : sizes[i]));
                    writer.Write((byte)(sizes[i] == 256 ? 0 : sizes[i]));
                    writer.Write((byte)0); writer.Write((byte)0);
                    writer.Write((ushort)1); writer.Write((ushort)32);
                    writer.Write(entries[i].Length); writer.Write(offset);
                    offset += entries[i].Length;
                }
                foreach (byte[] entry in entries) writer.Write(entry);
            }
        }
        internal static void RenderSheet(string output) {
            using (var bitmap = new Bitmap(512, 512, PixelFormat.Format32bppArgb))
            using (Graphics g = Graphics.FromImage(bitmap)) {
                g.Clear(Color.FromArgb(20, 22, 26));
                int[] sizes = {256, 64, 48, 32, 24, 16};
                Point[] origin = {new Point(18, 72), new Point(325, 74),
                                  new Point(337, 177), new Point(342, 257),
                                  new Point(347, 335), new Point(354, 397)};
                using (var label = new Font("Segoe UI", 10))
                using (var pen = new SolidBrush(Color.FromArgb(230, 225, 214))) {
                    g.DrawString("DRAGON BREAK WORKSHOP", new Font("Segoe UI", 18,
                                 FontStyle.Bold), pen, 18, 17);
                    for (int i = 0; i < sizes.Length; i++) {
                        using (Bitmap icon = Render(sizes[i]))
                            g.DrawImage(icon, origin[i].X, origin[i].Y, sizes[i], sizes[i]);
                        g.DrawString(sizes[i] + " px", label, pen, origin[i].X,
                                     origin[i].Y + sizes[i] + 3);
                    }
                }
                bitmap.Save(output, ImageFormat.Png);
            }
        }
        internal static void RenderStrip(string output) {
            using (var bitmap = new Bitmap(240, 110, PixelFormat.Format32bppArgb))
            using (Graphics g = Graphics.FromImage(bitmap))
            using (var label = new Font("Segoe UI", 10))
            using (var brush = new SolidBrush(Color.FromArgb(230, 225, 214))) {
                g.Clear(Color.FromArgb(20, 22, 26));
                int[] sizes = {16, 32, 48}, xpos = {32, 99, 169};
                for (int i = 0; i < sizes.Length; i++) {
                    using (Bitmap icon = Render(sizes[i]))
                        g.DrawImage(icon, xpos[i], 19, sizes[i], sizes[i]);
                    g.DrawString(sizes[i] + " px", label, brush, xpos[i] - 8, 78);
                }
                bitmap.Save(output, ImageFormat.Png);
            }
        }
    }
}
