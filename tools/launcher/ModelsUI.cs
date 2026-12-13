using System; using System.Collections.Generic; using System.Diagnostics; using System.Drawing;
using System.Text; using System.Text.RegularExpressions; using System.Threading;
using System.Web.Script.Serialization; using System.Windows.Forms;
namespace DragonBreak {
    internal sealed class ModelPreset {
        internal readonly string Id, Label, Protocol, BaseUrl, Model, KeyEnv, Executable, Argv, Hint;
        internal readonly bool Vision;
        internal ModelPreset(string id, string label, string protocol, string baseUrl, string model,
                             string keyEnv, bool vision, string executable, string argv, string hint) {
            Id = id; Label = label; Protocol = protocol; BaseUrl = baseUrl; Model = model; KeyEnv = keyEnv;
            Vision = vision; Executable = executable; Argv = argv; Hint = hint; }
        public override string ToString() { return Label; } }

    // Preset tables and argv builders; every config write goes through tools/modops.py models.
    internal static class ModelsUI {
        internal const string PaidGate = "MODOPS_ALLOW_PAID_API";
        internal static readonly string[] Jobs = { "translate", "vision", "screen", "triage", "choice" };
        internal static readonly string[] Protocols = { "openai", "anthropic", "ollama", "gemini" };
        internal static readonly string[] BuiltInHarnesses = { "claude-cli", "agy", "omp" };
        private static readonly Regex EnvName = new Regex("^[A-Z][A-Z0-9_]{2,63}$");
        internal static readonly ModelPreset[] LocalPresets = {
            Engine("strata", "Strata (8080)", "openai", "http://127.0.0.1:8080/v1", "", false),
            Engine("abyss", "Abyss (8095)", "openai", "http://127.0.0.1:8095/v1", "", true),
            Engine("ollama", "Ollama (11434)", "ollama", "http://127.0.0.1:11434", "qwen2.5:14b", true),
            Engine("lm-studio", "LM Studio (1234)", "openai", "http://127.0.0.1:1234/v1", "", true),
            Engine("llamacpp", "llama.cpp (8080)", "openai", "http://127.0.0.1:8080/v1", "", false),
            Engine("vllm", "vLLM (8000)", "openai", "http://127.0.0.1:8000/v1", "", false),
            Engine("tabbyapi", "TabbyAPI (5000)", "openai", "http://127.0.0.1:5000/v1", "", false),
            Engine("custom-local", "Custom Local", "openai", "http://127.0.0.1:8080/v1", "", false) };
        internal static readonly ModelPreset[] CloudPresets = {
            Cloud("openai", "OpenAI", "openai", "https://api.openai.com/v1", "gpt-5", "OPENAI_API_KEY", true),
            Cloud("anthropic", "Anthropic", "anthropic", "https://api.anthropic.com", "claude-sonnet-5-5",
                  "ANTHROPIC_API_KEY", true),
            Cloud("gemini", "Gemini", "gemini", "https://generativelanguage.googleapis.com", "gemini-4-neon",
                  "GEMINI_API_KEY", true),
            Cloud("openrouter", "OpenRouter", "openai", "https://openrouter.ai/api/v1", "openai/gpt-5",
                  "OPENROUTER_API_KEY", true),
            Cloud("deepseek", "DeepSeek", "openai", "https://api.deepseek.com/v1", "deepseek-chat",
                  "DEEPSEEK_API_KEY", false),
            Cloud("custom", "Custom HTTPS", "openai", "https://", "", "", false) };
        internal static readonly ModelPreset[] HarnessPresets = {
            Harness("pi", "pi", "", "Python selects pi's verified no-tools flags."),
            Harness("claude-cli", "claude", "", "Built in: install Claude Code and sign in, or Browse to claude.exe."),
            Harness("agy", "agy", "", "Built in: press Run AGY Canary once to verify no-tools mode."),
            Harness("omp", "omp", "", "Built in: run once in a terminal: omp --profile=modops login openai-codex"),
            Harness("opencode", "opencode", "[\"run\",\"--no-tools\"]", ""),
            Harness("gemini-cli", "gemini", "[\"--no-tools\"]", ""),
            Harness("aider", "aider", "[\"--no-tools\"]", ""),
            Harness("custom", "", "[\"--no-tools\"]", "Custom CLI: keep a no-tools flag in the argv.") };
        private static ModelPreset Engine(string id, string label, string protocol, string url, string model,
                                          bool vision) {
            return new ModelPreset(id, label, protocol, url, model, "", vision, "", "", ""); }
        private static ModelPreset Cloud(string id, string label, string protocol, string url, string model,
                                         string keyEnv, bool vision) {
            return new ModelPreset(id, label, protocol, url, model, keyEnv, vision, "", "", ""); }
        private static ModelPreset Harness(string id, string exe, string argv, string hint) {
            return new ModelPreset(id, id, "", "", "", "", false, exe, argv, hint); }

        internal static bool IsEnvName(string value) { return value != null && EnvName.IsMatch(value); }
        internal static bool IsBuiltIn(string harness) { return Array.IndexOf(BuiltInHarnesses, harness) >= 0; }
        // Presets the CLI knows only as "custom".
        internal static string CliPreset(string id) { return id == "custom-local" ? "custom" : id; }

        internal static List<string> BuildAddProviderArgs(string preset, string name, string protocol,
                string baseUrl, string model, string keyEnv, bool allowPaid, bool vision, IList<string> jobs) {
            if (!string.IsNullOrEmpty(keyEnv) && !IsEnvName(keyEnv))
                throw new ArgumentException("API key env var name must match ^[A-Z][A-Z0-9_]{2,63}$");
            var a = new List<string> { "--add-provider", CliPreset(preset), "--name", Need(name, "name"),
                "--protocol", Need(protocol, "protocol"), "--base-url", Need(baseUrl, "base URL") };
            if (!string.IsNullOrEmpty(model)) { a.Add("--model"); a.Add(model); }
            if (!string.IsNullOrEmpty(keyEnv)) { a.Add("--api-key-env"); a.Add(keyEnv); }
            if (allowPaid) a.Add("--allow-paid");
            return Tail(a, vision, jobs); }
        internal static List<string> BuildAddHarnessArgs(string preset, string name, string executable,
                string argvJson, string model, bool vision, IList<string> jobs) {
            if (IsBuiltIn(preset)) throw new ArgumentException(preset + " is built in; use --set-executable");
            var a = new List<string> { "--add-harness", preset, "--name", Need(name, "name") };
            if (!string.IsNullOrEmpty(executable)) { a.Add("--executable"); a.Add(executable); }
            string argv = NormalizeArgv(argvJson);
            if (argv != null) { a.Add("--argv-json"); a.Add(argv); }
            if (!string.IsNullOrEmpty(model)) { a.Add("--model"); a.Add(model); }
            return Tail(a, vision, jobs); }
        internal static List<string> BuildProbeUrlArgs(string url, string protocol) {
            return new List<string> { "--probe-url", Need(url, "base URL"), "--protocol", Need(protocol, "protocol") }; }
        internal static List<string> BuildTestArgs(string backend, string model) {
            var a = new List<string> { "--test", "--backend", Need(backend, "backend") };
            if (!string.IsNullOrEmpty(model)) { a.Add("--model"); a.Add(model); }
            a.Add("--json"); return a; }
        internal static List<string> BuildRemoveArgs(string target) {
            return new List<string> { "--remove", Need(target, "backend") }; }
        internal static List<string> BuildSetExecutableArgs(string backend, string executable) {
            return new List<string> { "--set-executable", Need(backend, "backend"),
                                      "--executable", Need(executable, "executable") }; }
        private static List<string> Tail(List<string> a, bool vision, IList<string> jobs) {
            a.Add(vision ? "--vision" : "--no-vision");
            if (jobs != null && jobs.Count > 0) { a.Add("--jobs"); a.AddRange(jobs); }
            return a; }
        private static string Need(string value, string what) {
            if (string.IsNullOrEmpty(value) || value.Trim().Length == 0) throw new ArgumentException(what + " is required");
            return value.Trim(); }
        internal static string NormalizeArgv(string json) {
            if (string.IsNullOrEmpty(json) || json.Trim().Length == 0) return null;
            var items = new JavaScriptSerializer().DeserializeObject(json) as object[];
            if (items == null) throw new ArgumentException("Custom args must be a JSON array of strings");
            foreach (object item in items)
                if (!(item is string)) throw new ArgumentException("Custom args must be a JSON array of strings");
            return new JavaScriptSerializer().Serialize(items); }
        // Windows argv quoting (CommandLineToArgvW rules) for every argument.
        internal static string Quote(string value) {
            var b = new StringBuilder("\""); int slashes = 0;
            foreach (char c in value) {
                if (c == '\\') { slashes++; continue; }
                b.Append('\\', c == '"' ? slashes * 2 + 1 : slashes); slashes = 0; b.Append(c); }
            return b.Append('\\', slashes * 2).Append('"').ToString(); }
        internal static string CommandLine(IList<string> args) {
            var b = new StringBuilder("-B tools/modops.py models");
            foreach (string a in args) b.Append(' ').Append(Quote(a));
            return b.ToString(); }

        // The key goes only to the Windows user environment and this process, never to JSON or argv.
        internal static void StoreSecret(string env, string secret) {
            if (!IsEnvName(env) || env == PaidGate) throw new ArgumentException("invalid env var name");
            if (string.IsNullOrEmpty(secret)) throw new ArgumentException("empty key");
            foreach (var target in new[] { EnvironmentVariableTarget.User, EnvironmentVariableTarget.Process }) {
                Environment.SetEnvironmentVariable(env, secret, target);
                Environment.SetEnvironmentVariable(PaidGate, "1", target); } }

        internal static string Exec(string root, IList<string> args, int timeoutMs, out int code) {
            code = -1; string[] python = PythonFinder.Find(root);
            if (python == null) throw new InvalidOperationException("Python 3 was not found.");
            var psi = new ProcessStartInfo(python[0], python[1] + CommandLine(args));
            psi.WorkingDirectory = root; psi.UseShellExecute = false; psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true; psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.UTF8; psi.StandardErrorEncoding = Encoding.UTF8;
            psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            using (Process proc = Process.Start(psi)) {
                var stdout = proc.StandardOutput.ReadToEndAsync(); var stderr = proc.StandardError.ReadToEndAsync();
                if (!proc.WaitForExit(timeoutMs)) {
                    try { proc.Kill(); proc.WaitForExit(3000); } catch (InvalidOperationException) { }
                    return "timed out after " + (timeoutMs / 1000) + " s"; }
                proc.WaitForExit(); code = proc.ExitCode;
                string output = stdout.Result.Trim(), error = stderr.Result.Trim();
                return output.Length > 0 || code == 0 ? output : error; } }
        internal static object Parse(string text) {
            try { return new JavaScriptSerializer().DeserializeObject(text); } catch (ArgumentException) { return null; } }
        internal static object Get(object row, string key) {
            var d = row as Dictionary<string, object>; object v;
            return d != null && d.TryGetValue(key, out v) ? v : null; }
        internal static string Field(object row, string key) {
            object v = Get(row, key); return v == null ? "" : Convert.ToString(v); }
        internal static List<string> ModelIds(object models) {
            var list = new List<string>(); var items = models as object[];
            if (items == null) return list;
            foreach (object m in items) { string id = m is string ? (string)m : Field(m, "id"); if (id.Length > 0) list.Add(id); }
            return list; }

        internal static void SelfTest() {
            foreach (string id in new[] { "strata", "abyss", "ollama", "custom-local" }) Has(LocalPresets, id);
            foreach (string id in new[] { "openai", "anthropic", "gemini", "openrouter", "deepseek", "custom" }) Has(CloudPresets, id);
            foreach (string id in new[] { "pi", "claude-cli", "agy", "omp", "opencode", "gemini-cli", "aider", "custom" }) Has(HarnessPresets, id);
            string p = string.Join(" ", BuildAddProviderArgs("custom-local", "abyss2", "openai", "http://127.0.0.1:8095/v1",
                "deepseek", "", false, true, new[] { "translate", "vision" }));
            Check(p == "--add-provider custom --name abyss2 --protocol openai --base-url http://127.0.0.1:8095/v1 " +
                       "--model deepseek --vision --jobs translate vision", "BuildAddProviderArgs local: " + p);
            p = string.Join(" ", BuildAddProviderArgs("openai", "openai", "openai", "https://api.openai.com/v1", "gpt-5",
                "OPENAI_API_KEY", true, false, new string[0]));
            Check(p.Contains("--api-key-env OPENAI_API_KEY --allow-paid --no-vision") && !p.Contains("--jobs"),
                  "BuildAddProviderArgs cloud: " + p);
            Throws(delegate { BuildAddProviderArgs("openai", "o", "openai", "https://x", "", "sk-proj-abc123", true, false, null); },
                   "raw key refused as env name");
            Check(!IsEnvName("sk-abc") && !IsEnvName("AIzaSyX-1") && IsEnvName("OPENAI_API_KEY"), "env name regex");
            p = string.Join(" ", BuildAddHarnessArgs("opencode", "oc", "C:\\x\\opencode.cmd", "[ \"run\", \"--no-tools\" ]",
                "", false, new[] { "translate" }));
            Check(p == "--add-harness opencode --name oc --executable C:\\x\\opencode.cmd --argv-json [\"run\",\"--no-tools\"] " +
                       "--no-vision --jobs translate", "BuildAddHarnessArgs: " + p);
            Throws(delegate { BuildAddHarnessArgs("custom", "c", "", "{\"a\":1}", "", false, null); }, "argv must be array");
            Throws(delegate { BuildAddHarnessArgs("agy", "agy", "", "", "", false, null); }, "built-in harness uses set-executable");
            Check(string.Join(" ", BuildTestArgs("provider:abyss", "m")) == "--test --backend provider:abyss --model m --json" &&
                  string.Join(" ", BuildTestArgs("agy", null)) == "--test --backend agy --json", "BuildTestArgs");
            Check(string.Join(" ", BuildProbeUrlArgs("http://127.0.0.1:1234/v1", "openai")) ==
                  "--probe-url http://127.0.0.1:1234/v1 --protocol openai", "BuildProbeUrlArgs");
            Check(string.Join(" ", BuildRemoveArgs("pi")) == "--remove pi" &&
                  string.Join(" ", BuildSetExecutableArgs("agy", "D:\\a b\\agy.exe")) ==
                  "--set-executable agy --executable D:\\a b\\agy.exe", "remove/set-executable");
            Check(Quote("a\"b\\") == "\"a\\\"b\\\\\"" && Quote("C:\\p q\\") == "\"C:\\p q\\\\\"", "argv quoting");
            Check(CommandLine(BuildRemoveArgs("x")) == "-B tools/modops.py models \"--remove\" \"x\"", "command line");
            Check(ModelIds(Parse("[\"a\",{\"id\":\"b\"}]")).Count == 2, "model id parsing");
            using (var dialog = new ModelsDialog(new LauncherSettings(), Environment.CurrentDirectory, "en"))
                Check(dialog.Controls.Count > 0, "ModelsDialog constructor"); }
        private static void Has(ModelPreset[] table, string id) {
            foreach (var p in table) if (p.Id == id) return;
            throw new InvalidOperationException("missing preset " + id); }
        private static void Throws(Action action, string label) {
            try { action(); } catch (ArgumentException) { return; }
            throw new InvalidOperationException(label); }
        private static void Check(bool ok, string label) { if (!ok) throw new InvalidOperationException(label); } }

    internal sealed class ModelsDialog : Form {
        private static readonly Dictionary<string, string[]> Words = new Dictionary<string, string[]> {
            {"title",new[]{"AI 模型與 Harness","AI Models & Harnesses"}}, {"refresh",new[]{"重新整理","Refresh"}},
            {"test",new[]{"測試所選","Test Selected"}}, {"remove",new[]{"移除所選","Remove Selected"}},
            {"canary",new[]{"執行 AGY Canary","Run AGY Canary"}}, {"close",new[]{"關閉","Close"}},
            {"local",new[]{"本地／自訂引擎","Local / Custom Engine"}}, {"cloud",new[]{"雲端模型","Cloud API"}},
            {"cli",new[]{"CLI Harness","CLI Harness"}}, {"preset",new[]{"預設","Preset"}},
            {"name",new[]{"名稱 ID","Name ID"}}, {"protocol",new[]{"協定","Protocol"}},
            {"url",new[]{"Base URL","Base URL"}}, {"model",new[]{"模型","Model"}},
            {"scan",new[]{"掃描本機模型","Scan Local Models"}}, {"vision",new[]{"支援影像（vision）","Supports vision"}},
            {"jobs",new[]{"工作分派","Job routing"}}, {"saveConnect",new[]{"儲存並接入","Save & Connect"}},
            {"save",new[]{"儲存","Save"}}, {"keyEnv",new[]{"API Key 環境變數名","API key env var"}},
            {"keyValue",new[]{"API Key（不寫入檔案）","API key (never saved to files)"}},
            {"saveEnv",new[]{"寫入 Windows 使用者環境變數（含啟用付費門檻）","Save to Windows user env (enables paid gate)"}},
            {"allowPaid",new[]{"允許付費 API","Allow paid API"}}, {"exe",new[]{"執行檔","Executable"}},
            {"browse",new[]{"瀏覽…","Browse…"}}, {"argv",new[]{"自訂參數 JSON","Custom args JSON"}},
            {"hint",new[]{"說明","Hint"}}, {"busy",new[]{"執行中，請稍候…","Working, please wait…"}},
            {"pick",new[]{"請先在清單中選取一列。","Select a row in the list first."}},
            {"confirmRemove",new[]{"確定移除 {0}？","Remove {0}?"}}, {"ok",new[]{"完成","Done"}},
            {"available",new[]{"可用後端：{0}／{1}","Available backends: {0} of {1}"}},
            {"envSaved",new[]{"已寫入使用者環境變數 {0} 與 MODOPS_ALLOW_PAID_API=1；金鑰欄已清空。",
                              "Saved user env var {0} and MODOPS_ALLOW_PAID_API=1; the key box was cleared."}},
            {"badEnv",new[]{"環境變數名稱須符合 ^[A-Z][A-Z0-9_]{2,63}$，且不能是金鑰本身。",
                            "Env var name must match ^[A-Z][A-Z0-9_]{2,63}$ and must not be the key itself."}},
            {"noKey",new[]{"請輸入 API Key。","Enter the API key."}},
            {"needExe",new[]{"內建 Harness：請瀏覽選擇執行檔，或依說明操作。","Built-in harness: browse to its executable, or follow the hint."}},
            {"scanned",new[]{"找到 {0} 個模型","Found {0} models"}} };
        private readonly string root, lang; private bool busy;
        private readonly ListView list = new ListView();
        private readonly Label banner = new Label(); private readonly TextBox hint = Box();
        private readonly List<FlatButton> actions = new List<FlatButton>();
        private readonly FlatButton[] modes = new FlatButton[3]; private readonly Panel[] pages = new Panel[3];
        private readonly ComboBox localPreset = Combo(false), localProtocol = Combo(false), localModel = Combo(true),
            cloudPreset = Combo(false), cloudProtocol = Combo(false), harnessPreset = Combo(false);
        private readonly TextBox localName = Box(), localUrl = Box(), cloudName = Box(), cloudUrl = Box(),
            cloudModel = Box(), cloudEnv = Box(), cloudKey = Box(), harnessName = Box(), harnessExe = Box(),
            harnessArgs = Box(), harnessModel = Box();
        private readonly CheckBox localVision, cloudVision, cloudPaid, harnessVision;
        private readonly FlowLayoutPanel localJobs = JobBoxes(), cloudJobs = JobBoxes(), harnessJobs = JobBoxes();

        internal ModelsDialog(LauncherSettings settings, string repoRoot, string language) {
            root = repoRoot; lang = language == "en" ? "en" : "zh";
            Text = BuildInfo.DisplayName + " · " + W("title"); BackColor = Look.Background; ForeColor = Look.Text;
            Font = Look.Body(lang, 9.5f); AutoScaleMode = AutoScaleMode.Dpi; Size = new Size(980, 860);
            MinimumSize = new Size(820, 720); StartPosition = FormStartPosition.CenterParent;
            ShowInTaskbar = false; MinimizeBox = false;
            localVision = Tick(W("vision")); cloudVision = Tick(W("vision"));
            cloudPaid = Tick(W("allowPaid")); harnessVision = Tick(W("vision"));
            cloudKey.UseSystemPasswordChar = true; cloudKey.AccessibleName = W("keyValue");

            list.View = View.Details; list.FullRowSelect = true; list.MultiSelect = false; list.HideSelection = false;
            list.BackColor = Look.Surface; list.ForeColor = Look.Text; list.BorderStyle = BorderStyle.None;
            list.Dock = DockStyle.Fill; list.OwnerDraw = true; list.AccessibleName = W("title");
            list.Columns.Add("Backend", 220); list.Columns.Add("Status", 130); list.Columns.Add("Reason", 260);
            list.Columns.Add("Models", 300);
            list.DrawColumnHeader += (s, e) => {
                using (var fill = new SolidBrush(Look.Line)) e.Graphics.FillRectangle(fill, e.Bounds);
                TextRenderer.DrawText(e.Graphics, e.Header.Text, list.Font, e.Bounds, Look.Brass,
                    TextFormatFlags.VerticalCenter | TextFormatFlags.Left); };
            list.DrawItem += (s, e) => { e.DrawDefault = true; };
            list.DrawSubItem += (s, e) => { e.DrawDefault = true; };
            var bar = new FlowLayoutPanel { Dock = DockStyle.Bottom, Height = 44, BackColor = Look.Background,
                                            Padding = new Padding(0, 6, 0, 0) };
            bar.Controls.Add(Act(W("refresh"), true, delegate { RefreshList(); }));
            bar.Controls.Add(Act(W("test"), false, delegate { TestSelected(); }));
            bar.Controls.Add(Act(W("remove"), false, delegate { RemoveSelected(); }));
            bar.Controls.Add(Act(W("canary"), false, delegate { Canary(); }));
            banner.Dock = DockStyle.Bottom; banner.Height = 44; banner.ForeColor = Look.Brass;
            banner.BackColor = Look.Surface; banner.Padding = new Padding(10, 4, 10, 4);
            banner.TextAlign = ContentAlignment.MiddleLeft; banner.AutoEllipsis = true;
            var top = new Panel { Dock = DockStyle.Top, Height = 290, Padding = new Padding(14, 12, 14, 6),
                                  BackColor = Look.Background };
            top.Controls.Add(list); top.Controls.Add(banner); top.Controls.Add(bar); list.BringToFront();

            var modeBar = new FlowLayoutPanel { Dock = DockStyle.Top, Height = 46, BackColor = Look.Background,
                                                Padding = new Padding(12, 6, 0, 0) };
            string[] modeKeys = { "local", "cloud", "cli" };
            for (int i = 0; i < 3; i++) { int index = i;
                modes[i] = new FlatButton { Text = W(modeKeys[i]), Size = new Size(190, 32) };
                modes[i].Click += delegate { ShowPage(index); }; modeBar.Controls.Add(modes[i]); }
            var host = new Panel { Dock = DockStyle.Fill, BackColor = Look.Background };
            pages[0] = LocalPage(); pages[1] = CloudPage(); pages[2] = HarnessPage();
            foreach (var page in pages) host.Controls.Add(page);
            var foot = new Panel { Dock = DockStyle.Bottom, Height = 52, BackColor = Look.Background };
            foot.Padding = new Padding(0, 9, 20, 9);
            var close = new FlatButton { Text = W("close"), Width = 120, Dock = DockStyle.Right };
            close.Click += delegate { Close(); };
            foot.Controls.Add(close); CancelButton = close;
            Controls.Add(host); Controls.Add(foot); Controls.Add(modeBar); Controls.Add(top); host.BringToFront();
            Fill(localPreset, ModelsUI.LocalPresets); Fill(cloudPreset, ModelsUI.CloudPresets);
            Fill(harnessPreset, ModelsUI.HarnessPresets);
            localProtocol.Items.AddRange(ModelsUI.Protocols); cloudProtocol.Items.AddRange(ModelsUI.Protocols);
            localPreset.SelectedIndexChanged += delegate { ApplyLocal(); };
            cloudPreset.SelectedIndexChanged += delegate { ApplyCloud(); };
            harnessPreset.SelectedIndexChanged += delegate { ApplyHarness(); };
            localPreset.SelectedIndex = 0; cloudPreset.SelectedIndex = 0; harnessPreset.SelectedIndex = 0;
            ShowPage(0); Shown += delegate { RefreshList(); }; }

        private string W(string key) { return Words[key][lang == "en" ? 1 : 0]; }
        private static ComboBox Combo(bool editable) {
            return new ComboBox { DropDownStyle = editable ? ComboBoxStyle.DropDown : ComboBoxStyle.DropDownList,
                FlatStyle = FlatStyle.Flat, BackColor = Look.Surface, ForeColor = Look.Text, Dock = DockStyle.Fill }; }
        private static TextBox Box() {
            return new TextBox { BorderStyle = BorderStyle.FixedSingle, BackColor = Look.Surface,
                                 ForeColor = Look.Text, Dock = DockStyle.Fill }; }
        private static CheckBox Tick(string text) {
            return new CheckBox { Text = text, ForeColor = Look.Text, AutoSize = true, Dock = DockStyle.Fill }; }
        private static FlowLayoutPanel JobBoxes() {
            var f = new FlowLayoutPanel { Dock = DockStyle.Fill, WrapContents = false };
            foreach (string job in ModelsUI.Jobs)
                f.Controls.Add(new CheckBox { Text = job, Tag = job, ForeColor = Look.Text, AutoSize = true });
            return f; }
        private static List<string> Checked(FlowLayoutPanel f) {
            var jobs = new List<string>();
            foreach (Control c in f.Controls) { var box = c as CheckBox; if (box != null && box.Checked) jobs.Add((string)box.Tag); }
            return jobs; }
        private static void Fill(ComboBox combo, ModelPreset[] table) { foreach (var p in table) combo.Items.Add(p); }
        private FlatButton Act(string text, bool primary, EventHandler click) {
            var b = new FlatButton { Text = text.Replace("&", "&&"), Primary = primary, Size = new Size(Math.Max(150, text.Length * 9), 32) };
            b.Click += click; actions.Add(b); return b; }
        private static Panel Pair(Control fill, Control right) {
            var p = new Panel { Dock = DockStyle.Fill }; right.Dock = DockStyle.Right; right.Width = 230;
            fill.Dock = DockStyle.Fill; p.Controls.Add(right); p.Controls.Add(fill); fill.BringToFront(); return p; }
        private static TableLayoutPanel Grid() {
            var g = new TableLayoutPanel { Dock = DockStyle.Fill, ColumnCount = 2, AutoScroll = true,
                                           BackColor = Look.Background, Padding = new Padding(14, 6, 14, 6) };
            g.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 200));
            g.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100)); return g; }
        private void Row(TableLayoutPanel g, string label, Control c) {
            int r = g.RowCount++; g.RowStyles.Add(new RowStyle(SizeType.Absolute, 34));
            g.Controls.Add(new Label { Text = label, ForeColor = Look.Muted, Dock = DockStyle.Fill,
                                       TextAlign = ContentAlignment.MiddleLeft }, 0, r);
            c.Margin = new Padding(0, 4, 0, 4); g.Controls.Add(c, 1, r);
            if (c is TextBox || c is ComboBox) c.AccessibleName = label; }

        private Panel LocalPage() {
            var g = Grid(); Row(g, W("preset"), localPreset); Row(g, W("name"), localName);
            Row(g, W("protocol"), localProtocol); Row(g, W("url"), localUrl);
            Row(g, W("model"), Pair(localModel, Act(W("scan"), false, delegate { ScanModels(); })));
            Row(g, "", localVision); Row(g, W("jobs"), localJobs);
            Row(g, "", Act(W("saveConnect"), true, delegate { SaveLocal(); })); return g; }
        private Panel CloudPage() {
            var g = Grid(); Row(g, W("preset"), cloudPreset); Row(g, W("name"), cloudName);
            Row(g, W("protocol"), cloudProtocol); Row(g, W("url"), cloudUrl); Row(g, W("model"), cloudModel);
            Row(g, W("keyEnv"), cloudEnv);
            var saveEnv = Act(W("saveEnv"), false, delegate { SaveSecret(); });
            Row(g, W("keyValue"), Pair(cloudKey, saveEnv)); saveEnv.Width = 380;
            Row(g, "", cloudPaid); Row(g, "", cloudVision); Row(g, W("jobs"), cloudJobs);
            Row(g, "", Act(W("saveConnect"), true, delegate { SaveCloud(); })); return g; }
        private Panel HarnessPage() {
            var g = Grid(); Row(g, W("preset"), harnessPreset); Row(g, W("name"), harnessName);
            Row(g, W("exe"), Pair(harnessExe, Act(W("browse"), false, delegate { BrowseExe(); })));
            Row(g, W("argv"), harnessArgs); hint.ForeColor = Look.Brass; hint.ReadOnly = true; Row(g, W("hint"), hint);
            Row(g, W("model"), harnessModel); Row(g, "", harnessVision); Row(g, W("jobs"), harnessJobs);
            var buttons = new FlowLayoutPanel { Dock = DockStyle.Fill, WrapContents = false, Margin = new Padding(0) };
            buttons.Controls.Add(Act(W("save"), true, delegate { SaveHarness(); }));
            buttons.Controls.Add(Act(W("canary"), false, delegate { Canary(); }));
            Row(g, "", buttons); g.RowStyles[g.RowStyles.Count - 1].Height = 42; return g; }
        private void ShowPage(int index) {
            for (int i = 0; i < 3; i++) { pages[i].Visible = i == index; modes[i].Primary = i == index; modes[i].Invalidate(); } }

        private void ApplyLocal() {
            var p = (ModelPreset)localPreset.SelectedItem; localName.Text = p.Id; localProtocol.SelectedItem = p.Protocol;
            localUrl.Text = p.BaseUrl; localModel.Items.Clear(); localModel.Text = p.Model; localVision.Checked = p.Vision; }
        private void ApplyCloud() {
            var p = (ModelPreset)cloudPreset.SelectedItem; cloudName.Text = p.Id == "custom" ? "custom-cloud" : p.Id;
            cloudProtocol.SelectedItem = p.Protocol; cloudUrl.Text = p.BaseUrl; cloudModel.Text = p.Model;
            cloudEnv.Text = p.KeyEnv; cloudVision.Checked = p.Vision; cloudPaid.Checked = true; }
        private void ApplyHarness() {
            var p = (ModelPreset)harnessPreset.SelectedItem; bool builtIn = ModelsUI.IsBuiltIn(p.Id);
            harnessName.Text = p.Id; harnessExe.Text = ""; harnessArgs.Text = p.Argv;
            harnessArgs.ReadOnly = builtIn || p.Id != "custom" && p.Argv.Length > 0;
            harnessName.ReadOnly = builtIn; harnessModel.Enabled = !builtIn;
            hint.Text = p.Hint; }

        private void SetBanner(string text, Color color) { banner.Text = text; banner.ForeColor = color; }
        private void Post(Action action) {
            try { if (IsHandleCreated && !IsDisposed) BeginInvoke(action); }
            catch (ObjectDisposedException) { } catch (InvalidOperationException) { } }
        // Runs modops.py models on a pool thread; the UI thread only formats the result.
        private void Run(List<string> args, int timeoutMs, Action<int, string> done) {
            if (busy) return; busy = true; SetBanner(W("busy"), Look.Muted);
            foreach (var b in actions) b.Enabled = false; UseWaitCursor = true;
            ThreadPool.QueueUserWorkItem(delegate {
                int code = -1; string output;
                try { output = ModelsUI.Exec(root, args, timeoutMs, out code); } catch (Exception ex) { output = ex.Message; }
                Post(delegate {
                    busy = false; UseWaitCursor = false; foreach (var b in actions) b.Enabled = true;
                    done(code, output); }); }); }
        private void Report(int code, string output, bool refresh) {
            object parsed = ModelsUI.Parse(output); string error = ModelsUI.Field(parsed, "error");
            bool ok = code == 0 && ModelsUI.Field(parsed, "ok") != "False";
            string text = error.Length > 0 ? error : ok ? W("ok") : output;
            SetBanner(text.Length > 400 ? text.Substring(0, 400) : text, ok ? Look.Success : Look.Failure);
            if (ok && refresh) RefreshList(); }
        private void Guarded(Action action) {
            try { action(); } catch (ArgumentException ex) { SetBanner(ex.Message, Look.Failure); } }

        private void RefreshList() {
            Run(new List<string> { "--json" }, 120000, (code, output) => {
                var rows = ModelsUI.Get(ModelsUI.Parse(output), "backends") as object[];
                if (code != 0 || rows == null) { SetBanner(output, Look.Failure); return; }
                list.BeginUpdate(); list.Items.Clear(); int available = 0;
                foreach (object row in rows) {
                    string status = ModelsUI.Field(row, "status"); if (status == "AVAILABLE") available++;
                    var models = ModelsUI.ModelIds(ModelsUI.Get(row, "models"));
                    var item = new ListViewItem(new[] { ModelsUI.Field(row, "name"), status, ModelsUI.Field(row, "reason"),
                        string.Join(", ", models.GetRange(0, Math.Min(6, models.Count))) + (models.Count > 6 ? " …" : "") });
                    item.ForeColor = status == "AVAILABLE" ? Look.Success : Look.Muted; list.Items.Add(item); }
                list.EndUpdate();
                SetBanner(string.Format(W("available"), available, rows.Length), Look.Brass);
                Run(new List<string> { "--diagnose", "--json" }, 120000, (dcode, doutput) => {
                    var steps = ModelsUI.Parse(doutput) as object[]; var lines = new List<string>();
                    lines.Add(string.Format(W("available"), available, rows.Length));
                    if (steps != null) foreach (object s in steps)
                        lines.Add(ModelsUI.Field(s, "backend") + ": " + ModelsUI.Field(s, "action"));
                    SetBanner(string.Join("  ·  ", lines.ToArray()), Look.Brass); }); }); }
        private string Selected() {
            if (list.SelectedItems.Count == 0) { SetBanner(W("pick"), Look.Failure); return null; }
            return list.SelectedItems[0].Text; }
        private void TestSelected() {
            string name = Selected(); if (name == null) return;
            Run(ModelsUI.BuildTestArgs(name, null), 180000, (code, output) => Report(code, output, false)); }
        private void RemoveSelected() {
            string name = Selected(); if (name == null) return;
            if (MessageBox.Show(this, string.Format(W("confirmRemove"), name), W("title"), MessageBoxButtons.YesNo,
                                MessageBoxIcon.Question) != DialogResult.Yes) return;
            Run(ModelsUI.BuildRemoveArgs(name), 60000, (code, output) => Report(code, output, true)); }
        private void Canary() {
            Run(new List<string> { "--agy-canary" }, 300000, (code, output) => Report(code, output, true)); }
        private void ScanModels() {
            Guarded(delegate {
                Run(ModelsUI.BuildProbeUrlArgs(localUrl.Text, (string)localProtocol.SelectedItem), 60000, (code, output) => {
                    var models = ModelsUI.ModelIds(ModelsUI.Get(ModelsUI.Parse(output), "models"));
                    if (models.Count == 0) { Report(code == 0 ? 1 : code, output, false); return; }
                    localModel.Items.Clear(); localModel.Items.AddRange(models.ToArray());
                    if (localModel.Text.Length == 0) localModel.Text = models[0];
                    SetBanner(string.Format(W("scanned"), models.Count), Look.Success); }); }); }
        private void SaveLocal() {
            Guarded(delegate { Run(ModelsUI.BuildAddProviderArgs(((ModelPreset)localPreset.SelectedItem).Id, localName.Text,
                (string)localProtocol.SelectedItem, localUrl.Text, localModel.Text.Trim(), "", false, localVision.Checked,
                Checked(localJobs)), 60000, (code, output) => Report(code, output, true)); }); }
        private void SaveCloud() {
            Guarded(delegate { Run(ModelsUI.BuildAddProviderArgs(((ModelPreset)cloudPreset.SelectedItem).Id, cloudName.Text,
                (string)cloudProtocol.SelectedItem, cloudUrl.Text, cloudModel.Text.Trim(), cloudEnv.Text.Trim(),
                cloudPaid.Checked, cloudVision.Checked, Checked(cloudJobs)), 60000, (code, output) => Report(code, output, true)); }); }
        private void SaveSecret() {
            string env = cloudEnv.Text.Trim(), secret = cloudKey.Text.Trim(); cloudKey.Text = "";
            if (!ModelsUI.IsEnvName(env) || env == ModelsUI.PaidGate) { SetBanner(W("badEnv"), Look.Failure); return; }
            if (secret.Length == 0) { SetBanner(W("noKey"), Look.Failure); return; }
            SetBanner(W("busy"), Look.Muted);
            // SetEnvironmentVariable(User) broadcasts WM_SETTINGCHANGE and can block for seconds.
            ThreadPool.QueueUserWorkItem(delegate {
                string error = null;
                try { ModelsUI.StoreSecret(env, secret); } catch (Exception ex) { error = ex.GetType().Name; }
                Post(delegate {
                    if (error != null) { SetBanner(error, Look.Failure); return; }
                    cloudPaid.Checked = true; SetBanner(string.Format(W("envSaved"), env), Look.Success); }); }); }
        private void SaveHarness() {
            string id = ((ModelPreset)harnessPreset.SelectedItem).Id, exe = harnessExe.Text.Trim();
            if (ModelsUI.IsBuiltIn(id)) {
                if (exe.Length == 0) { SetBanner(W("needExe") + "  " + hint.Text, Look.Failure); return; }
                Guarded(delegate { Run(ModelsUI.BuildSetExecutableArgs(id, exe), 60000,
                    (code, output) => Report(code, output, true)); }); return; }
            Guarded(delegate { Run(ModelsUI.BuildAddHarnessArgs(id, harnessName.Text, exe, harnessArgs.Text,
                harnessModel.Text.Trim(), harnessVision.Checked, Checked(harnessJobs)), 60000,
                (code, output) => Report(code, output, true)); }); }
        private void BrowseExe() {
            using (var dialog = new OpenFileDialog { Filter = "Programs (*.exe;*.cmd;*.bat)|*.exe;*.cmd;*.bat|All files (*.*)|*.*",
                                                     CheckFileExists = true })
                if (dialog.ShowDialog(this) == DialogResult.OK) harnessExe.Text = dialog.FileName; } } }
