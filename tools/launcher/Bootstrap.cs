using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;
using Microsoft.Win32;

namespace DragonBreak {
    // Bytecode goes to LocalAppData, never beside the sources. The managed Python has a ._pth file and
    // ignores PYTHONPYCACHEPREFIX, so its command-line form is used. -B if the folder is unavailable.
    internal static class PythonCache {
        internal static readonly string Flag = Create();
        private static string Create() {
            try {
                string local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
                if (local.Length == 0) return "-B ";
                string folder = Path.Combine(local, "DragonBreak", "pycache");
                Directory.CreateDirectory(folder);
                return "-X \"pycache_prefix=" + folder + "\" ";
            } catch (IOException) { return "-B "; }
              catch (UnauthorizedAccessException) { return "-B "; }
        }
    }
    // Start may download; finder consumers only reuse a fully verified cache.
    internal static class PythonBootstrap {
        private sealed class Pin {
            internal string Url, Hash, Version, Filename;
            internal string Stem { get {
                string[] parts = Version.Split('.'); return "python" + parts[0] + parts[1];
            } }
            internal string Paths { get { return Stem + ".zip\n.\n../../tools\n"; } }
        }

        internal static string[] Ensure(string root, Action<string> progress) {
            return Ensure(root, FindInstalled, Download, ProbeFile, progress);
        }

        internal static string[] Ensure(string root, Func<string[]> find,
            Action<string, string> fetch, Func<string, bool> probe, Action<string> progress) {
            return EnsureCore(root, find, fetch, probe, progress, true);
        }

        internal static string[] Find(string root) { return Find(root, FindInstalled, ProbeFile); }
        internal static string[] Find(string root, Func<string[]> find, Func<string, bool> probe) {
            try { return EnsureCore(root, find, null, probe, null, false); }
            catch (IOException) { return null; }
            catch (UnauthorizedAccessException) { return null; }
            catch (ArgumentException) { return null; }
            // No verified cache or a bad pin file: a finder reports "no Python", only Ensure explains why.
            catch (InvalidDataException) { return null; }
            catch (KeyNotFoundException) { return null; }
        }

        private static string[] EnsureCore(string root, Func<string[]> find,
            Action<string, string> fetch, Func<string, bool> probe, Action<string> progress, bool download) {
            string[] installed = find();
            if (installed != null && !IsManaged(installed[0])) return installed;
            root = CanonicalPath(root);
            string owned = Path.Combine(root, ".bootstrap");
            NoLinks(owned);
            Pin pin = ReadPin(Path.Combine(root, "config", "bootstrap-lock.json"));
            string archive = Path.Combine(owned, "downloads", pin.Filename);
            string runtime = Path.Combine(owned, "python-" + pin.Version);
            NoLinks(archive); NoLinks(runtime);
            if (!File.Exists(archive) || HashFile(archive) != pin.Hash) {
                if (!download) throw new InvalidDataException("Verified Python cache unavailable; press Start");
                if (progress != null) progress("Downloading verified Python " + pin.Version);
                Directory.CreateDirectory(Path.GetDirectoryName(archive));
                string temp = archive + "." + Guid.NewGuid().ToString("N") + ".download";
                try {
                    fetch(pin.Url, temp);
                    if (HashFile(temp) != pin.Hash) throw new InvalidDataException("Python SHA-256 mismatch");
                    if (File.Exists(archive)) File.Replace(temp, archive, null);
                    else File.Move(temp, archive);
                } finally { if (File.Exists(temp)) File.Delete(temp); }
            }
            if (!ValidRuntime(runtime, archive, pin)) {
                string stage = Path.Combine(owned, "python-stage-" + Guid.NewGuid().ToString("N"));
                Directory.CreateDirectory(stage);
                try {
                    Extract(archive, stage);
                    File.WriteAllText(Path.Combine(stage, pin.Stem + "._pth"), pin.Paths, new UTF8Encoding(false));
                    if (!ValidRuntime(stage, archive, pin)) throw new InvalidDataException("Python extraction verification failed");
                    if (Directory.Exists(runtime)) {
                        string previous = runtime + ".unverified-" + Guid.NewGuid().ToString("N");
                        OwnedPath(owned, runtime); OwnedPath(owned, previous);
                        Directory.Move(runtime, previous); // recoverable quarantine, never delete an old runtime
                    }
                    OwnedPath(owned, stage); OwnedPath(owned, runtime);
                    Directory.Move(stage, runtime);
                } finally {
                    if (Directory.Exists(stage)) { OwnedPath(owned, stage); Directory.Delete(stage, true); }
                }
            }
            string exe = Path.Combine(runtime, "python.exe");
            if (!probe(exe)) throw new InvalidDataException("Pinned Python did not pass the compatibility probe");
            if (progress != null) progress("Python " + pin.Version + " ready");
            return new[] { exe, "" };
        }

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern uint GetLongPathName(string path, StringBuilder result, uint size);
        internal static string CanonicalPath(string path) {
            string existing = Path.GetFullPath(path);
            var missing = new Stack<string>();
            while (!Directory.Exists(existing) && !File.Exists(existing)) {
                missing.Push(Path.GetFileName(existing));
                string parent = Path.GetDirectoryName(existing);
                if (String.IsNullOrEmpty(parent)) throw new IOException("Cannot canonicalize Python path");
                existing = parent;
            }
            var buffer = new StringBuilder(32768);
            uint size = GetLongPathName(existing, buffer, (uint)buffer.Capacity);
            if (size == 0 || size >= buffer.Capacity) throw new IOException("Cannot expand Python path");
            existing = buffer.ToString();
            while (missing.Count != 0) existing = Path.Combine(existing, missing.Pop());
            return existing;
        }
        private static bool IsManaged(string path) {
            foreach (string part in CanonicalPath(path).Split(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar))
                if (String.Equals(part, ".bootstrap", StringComparison.OrdinalIgnoreCase)) return true;
            return false;
        }

        private static Pin ReadPin(string path) {
            NoLinks(path);
            var root = new JavaScriptSerializer().DeserializeObject(File.ReadAllText(path, Encoding.UTF8))
                       as Dictionary<string, object>;
            if (root == null || !root.ContainsKey("schema") ||
                Convert.ToString(root["schema"]) != "dragonbreak.bootstrap-lock.v1")
                throw new InvalidDataException("Invalid bootstrap lock schema");
            var artifacts = root["artifacts"] as Dictionary<string, object>;
            var data = artifacts == null ? null : artifacts["python"] as Dictionary<string, object>;
            if (data == null) throw new InvalidDataException("Python pin missing");
            var pin = new Pin { Url = Convert.ToString(data["url"]), Hash = Convert.ToString(data["sha256"]),
                Version = Convert.ToString(data["version"]), Filename = Convert.ToString(data["filename"]) };
            Uri uri;
            if (!Uri.TryCreate(pin.Url, UriKind.Absolute, out uri) || uri.Scheme != "https" ||
                uri.Host != "www.python.org" || !Regex.IsMatch(pin.Hash, "^[0-9a-f]{64}$") ||
                !Regex.IsMatch(pin.Version, "^[0-9]+\\.[0-9]+\\.[0-9]+$") ||
                !Regex.IsMatch(pin.Filename, "^[A-Za-z0-9_.-]+$") ||
                !uri.AbsolutePath.EndsWith("/" + pin.Filename, StringComparison.Ordinal))
                throw new InvalidDataException("Invalid official Python URL/hash/version pin");
            return pin;
        }

        private static string Hash(Stream stream) {
            using (var hash = SHA256.Create()) return BitConverter.ToString(hash.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
        }
        private static string HashFile(string file) {
            NoLinks(file); using (var stream = File.OpenRead(file)) return Hash(stream);
        }
        private static string EntryPath(string directory, string name) {
            if (name.StartsWith("/", StringComparison.Ordinal) || name.Contains("\\") || name.Contains(":") ||
                Regex.IsMatch(name, "(^|/)\\.\\.?(/|$)")) throw new InvalidDataException("Unsafe Python ZIP path");
            string target = Path.GetFullPath(Path.Combine(directory, name.Replace('/', Path.DirectorySeparatorChar)));
            OwnedPath(directory, target);
            return target;
        }
        private static void OwnedPath(string root, string path) {
            string prefix = Path.GetFullPath(root).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
            if (!Path.GetFullPath(path).StartsWith(prefix, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Python staging path escaped its owned directory");
            NoLinks(path);
        }
        private static void NoLinks(string path) {
            string current = Path.GetFullPath(path);
            while (!String.IsNullOrEmpty(current)) {
                if ((File.Exists(current) || Directory.Exists(current)) &&
                    (File.GetAttributes(current) & FileAttributes.ReparsePoint) != 0)
                    throw new InvalidDataException("Python bootstrap refuses reparse points: " + current);
                current = Path.GetDirectoryName(current);
            }
        }
        private static void CheckEntry(ZipArchiveEntry entry) {
            if (((entry.ExternalAttributes >> 16) & 0xF000) == 0xA000)
                throw new InvalidDataException("Python ZIP contains a symbolic link");
        }
        private static void Extract(string archive, string stage) {
            using (var zip = ZipFile.OpenRead(archive)) {
                var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (var entry in zip.Entries) {
                    CheckEntry(entry);
                    string dest = EntryPath(stage, entry.FullName.TrimEnd('/'));
                    if (!names.Add(dest)) throw new InvalidDataException("Duplicate Python ZIP path");
                    if (entry.FullName.EndsWith("/", StringComparison.Ordinal)) Directory.CreateDirectory(dest);
                    else {
                        Directory.CreateDirectory(Path.GetDirectoryName(dest));
                        using (var source = entry.Open()) using (var target = new FileStream(dest, FileMode.CreateNew)) source.CopyTo(target);
                    }
                }
            }
        }
        private static bool ValidRuntime(string directory, string archive, Pin pin) {
            if (!Directory.Exists(directory)) return false;
            NoLinks(directory);
            using (var zip = ZipFile.OpenRead(archive)) {
                if (zip.GetEntry("python.exe") == null || zip.GetEntry(pin.Stem + ".zip") == null ||
                    zip.GetEntry(pin.Stem + ".dll") == null) throw new InvalidDataException("Incomplete embeddable Python ZIP");
                foreach (var entry in zip.Entries) {
                    CheckEntry(entry);
                    string path = EntryPath(directory, entry.FullName.TrimEnd('/'));
                    if (entry.FullName.EndsWith("/", StringComparison.Ordinal)) continue;
                    if (!File.Exists(path)) return false;
                    if (entry.FullName == pin.Stem + "._pth") {
                        if (File.ReadAllText(path).Replace("\r\n", "\n") != pin.Paths) return false;
                    } else using (var original = entry.Open()) {
                        if (Hash(original) != HashFile(path)) return false;
                    }
                }
            }
            return true;
        }

        private static void Download(string url, string file) {
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            using (var client = new WebClient()) {
                client.Headers[HttpRequestHeader.UserAgent] = "DragonBreak-Workshop";
                client.DownloadFile(url, file);
            }
        }
        private static string Probe(string command, string prefix) {
            try {
                var psi = new ProcessStartInfo(command, prefix +
                    "-I -c \"import sys; print(sys.executable) if sys.version_info >= (3,12) and sys.maxsize > 2**32 else sys.exit(1)\"");
                psi.UseShellExecute = false; psi.CreateNoWindow = true;
                psi.RedirectStandardOutput = true; psi.RedirectStandardError = true;
                using (var child = Process.Start(psi)) {
                    if (!child.WaitForExit(5000)) { child.Kill(); return null; }
                    string exe = child.StandardOutput.ReadToEnd().Trim();
                    return child.ExitCode == 0 && File.Exists(exe) ? exe : null;
                }
            } catch (System.ComponentModel.Win32Exception) { return null; }
              catch (InvalidOperationException) { return null; }
        }
        private static bool ProbeFile(string exe) { return Probe(exe, "") != null; }
        private static string[] FindInstalled() { return FindInstalled(InstalledCandidates(), exe => Probe(exe, "")); }
        internal static string[] FindInstalled(IEnumerable<string> candidates, Func<string, string> probe) {
            foreach (string candidate in candidates) {
                try {
                    string full = CanonicalPath(candidate);
                    if (IsManaged(full) || !File.Exists(full)) continue;
                    NoLinks(full);
                    string found = probe(full);
                    if (found != null && !IsManaged(found)) return new[] { CanonicalPath(found), "" };
                } catch (IOException) { }
                  catch (UnauthorizedAccessException) { }
                  catch (ArgumentException) { }
            }
            return null;
        }
        private static IEnumerable<string> InstalledCandidates() {
            var result = new List<string>();
            // Do not execute py.exe to discover its selected interpreter: it
            // could delegate to an unverified managed runtime before hashing.
            foreach (string raw in (Environment.GetEnvironmentVariable("PATH") ?? "").Split(';')) {
                string folder = raw.Trim().Trim('"');
                if (String.IsNullOrWhiteSpace(folder) || folder.IndexOf("WindowsApps", StringComparison.OrdinalIgnoreCase) >= 0) continue;
                try { result.Add(Path.Combine(folder, "python.exe")); } catch (ArgumentException) { }
            }
            foreach (RegistryHive hive in new[] { RegistryHive.CurrentUser, RegistryHive.LocalMachine })
                foreach (RegistryView view in new[] { RegistryView.Registry64, RegistryView.Registry32 }) {
                    try {
                        using (var registry = RegistryKey.OpenBaseKey(hive, view))
                        using (var core = registry.OpenSubKey(@"Software\Python\PythonCore")) {
                            if (core == null) continue;
                            foreach (string version in core.GetSubKeyNames())
                                using (var install = core.OpenSubKey(version + @"\InstallPath")) {
                                    if (install == null) continue;
                                    string exe = Convert.ToString(install.GetValue("ExecutablePath"));
                                    string directory = Convert.ToString(install.GetValue(""));
                                    if (!String.IsNullOrWhiteSpace(exe)) result.Add(exe);
                                    else if (!String.IsNullOrWhiteSpace(directory)) result.Add(Path.Combine(directory, "python.exe"));
                                }
                        }
                    } catch (System.Security.SecurityException) { }
                      catch (UnauthorizedAccessException) { }
                }
            return result;
        }
    }
}
