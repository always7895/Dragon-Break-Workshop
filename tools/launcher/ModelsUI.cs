using System; using System.Collections.Generic; using System.Diagnostics; using System.Drawing; using System.Globalization;
using System.IO; using System.Text; using System.Text.RegularExpressions; using System.Threading; using System.Threading.Tasks;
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
        internal static readonly string[] BuiltInHarnesses = { "claude-cli", "codex-cli", "agy", "omp" };
        private static readonly Regex EnvName = new Regex("^[A-Z][A-Z0-9_]{2,63}$");
        // A key must never overwrite a system or toolkit variable, and a raw key pasted as a name is refused.
        private static readonly string[] ReservedEnv = { "PATH", "PATHEXT", "TEMP", "TMP", "APPDATA", "LOCALAPPDATA",
            "USERPROFILE", "SYSTEMROOT", "WINDIR", "COMSPEC", "PYTHONPATH", "PYTHONHOME", "HOME", "HOMEDRIVE", "HOMEPATH",
            "OS", "USERNAME", "PROCESSOR_ARCHITECTURE", PaidGate };
        private static readonly string[] KeyPrefixes = { "SK_", "AIZA", "GSK_", "XAI_", "HF_", "GHP_" };
        internal static readonly ModelPreset[] LocalPresets = {
            Engine("strata", "Strata (8080)", "openai", "http://127.0.0.1:8080/v1", "", true),
            Engine("abyss", "Abyss (8095)", "openai", "http://127.0.0.1:8095/v1", "", true),
            Engine("basalt", "Basalt (8001)", "openai", "http://127.0.0.1:8001/v1", "mistral-5-nano-uncensored", true),
            Engine("ollama", "Ollama (11434)", "ollama", "http://127.0.0.1:11434", "qwen2.5:14b", true),
            Engine("lm-studio", "LM Studio (1234)", "openai", "http://127.0.0.1:1234/v1", "", true),
            Engine("llamacpp", "llama.cpp (8080)", "openai", "http://127.0.0.1:8080/v1", "", false),
            Engine("vllm", "vLLM (8000)", "openai", "http://127.0.0.1:8000/v1", "", false),
            Engine("tabbyapi", "TabbyAPI (5000)", "openai", "http://127.0.0.1:5000/v1", "", false),
            Engine("sglang", "SGLang (30000)", "openai", "http://127.0.0.1:30000/v1", "", true),
            Engine("koboldcpp", "KoboldCpp (5001)", "openai", "http://127.0.0.1:5001/v1", "", false),
            Engine("jan", "Jan (1337)", "openai", "http://127.0.0.1:1337/v1", "", true),
            Engine("localai", "LocalAI (8081)", "openai", "http://127.0.0.1:8081/v1", "", true),
            Engine("foundry-local", "Foundry Local (5272)", "openai", "http://127.0.0.1:5272/v1", "", false),
            Engine("oobabooga", "text-generation-webui (5000)", "openai", "http://127.0.0.1:5000/v1", "", false),
            Engine("gpt4all", "GPT4All (4891)", "openai", "http://127.0.0.1:4891/v1", "", false),
            Engine("docker-model", "Docker Model Runner (12434)", "openai", "http://127.0.0.1:12434/v1", "", true),
            Engine("litellm-local", "LiteLLM Proxy (4000)", "openai", "http://127.0.0.1:4000/v1", "", true),
            Engine("custom-local", "Custom Local", "openai", "http://127.0.0.1:8080/v1", "", true) };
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
            Cloud("xai", "xAI Grok", "openai", "https://api.x.ai/v1", "grok-4", "XAI_API_KEY", true),
            Cloud("groq", "Groq", "openai", "https://api.groq.com/openai/v1", "llama-3.3-70b-versatile", "GROQ_API_KEY", false),
            Cloud("mistral", "Mistral", "openai", "https://api.mistral.ai/v1", "mistral-large-latest", "MISTRAL_API_KEY", true),
            Cloud("together", "Together AI", "openai", "https://api.together.xyz/v1", "meta-llama/Llama-3.3-70B-Instruct-Turbo",
                  "TOGETHER_API_KEY", true),
            Cloud("fireworks", "Fireworks AI", "openai", "https://api.fireworks.ai/inference/v1",
                  "accounts/fireworks/models/deepseek-v3", "FIREWORKS_API_KEY", true),
            Cloud("perplexity", "Perplexity", "openai", "https://api.perplexity.ai", "sonar-pro", "PERPLEXITY_API_KEY", false),
            Cloud("cohere", "Cohere", "openai", "https://api.cohere.ai/compatibility/v1", "command-a-03-2025", "COHERE_API_KEY", false),
            Cloud("cerebras", "Cerebras", "openai", "https://api.cerebras.ai/v1", "llama-3.3-70b", "CEREBRAS_API_KEY", false),
            Cloud("sambanova", "SambaNova", "openai", "https://api.sambanova.ai/v1", "Meta-Llama-3.3-70B-Instruct",
                  "SAMBANOVA_API_KEY", false),
            Cloud("nvidia-nim", "NVIDIA NIM", "openai", "https://integrate.api.nvidia.com/v1", "meta/llama-3.3-70b-instruct",
                  "NVIDIA_API_KEY", true),
            Cloud("github-models", "GitHub Models", "openai", "https://models.inference.ai.azure.com", "gpt-4o", "GITHUB_TOKEN", true),
            Cloud("huggingface", "Hugging Face", "openai", "https://router.huggingface.co/v1", "Qwen/Qwen2.5-72B-Instruct",
                  "HF_TOKEN", true),
            Cloud("qwen", "Qwen (DashScope)", "openai", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "qwen-max",
                  "DASHSCOPE_API_KEY", true),
            Cloud("moonshot", "Moonshot Kimi", "openai", "https://api.moonshot.ai/v1", "kimi-k2", "MOONSHOT_API_KEY", true),
            Cloud("zhipu", "Zhipu GLM", "openai", "https://open.bigmodel.cn/api/paas/v4", "glm-4-plus", "ZHIPU_API_KEY", true),
            Cloud("minimax", "MiniMax", "openai", "https://api.minimax.io/v1", "MiniMax-M1", "MINIMAX_API_KEY", false),
            Cloud("siliconflow", "SiliconFlow", "openai", "https://api.siliconflow.cn/v1", "deepseek-ai/DeepSeek-V3",
                  "SILICONFLOW_API_KEY", true),
            Cloud("custom", "Custom HTTPS", "openai", "https://", "", "", false) };
        internal static readonly ModelPreset[] HarnessPresets = {
            Harness("pi", "pi", "", "Python selects pi's verified no-tools flags."),
            Harness("claude-cli", "claude", "", "Built in: install Claude Code and sign in, or Browse to claude.exe."),
            Harness("codex-cli", "codex", "", "Built in: install the Codex CLI and sign in, or Browse to codex.exe."),
            Harness("agy", "agy", "", "Built in: press Run AGY Canary once to verify no-tools mode."),
            Harness("omp", "omp", "", "Built in: run once in a terminal: omp --profile=modops login openai-codex"),
            Harness("opencode", "opencode", "[\"run\",\"--no-tools\"]", ""),
            Harness("gemini-cli", "gemini", "[\"--no-tools\"]", ""),
            Harness("aider", "aider", "[\"--no-tools\"]", ""),
            Harness("goose", "goose", "[\"run\",\"--no-tools\"]", ""),
            Harness("cline", "cline", "[\"--no-tools\"]", ""),
            Harness("qwen-code", "qwen", "[\"--no-tools\"]", ""),
            Harness("kimi-cli", "kimi", "[\"--no-tools\"]", ""),
            Harness("copilot-cli", "copilot", "[\"--no-tools\"]", ""),
            Harness("cursor-agent", "cursor-agent", "[\"--no-tools\"]", ""),
            Harness("amp", "amp", "[\"--no-tools\"]", ""),
            Harness("kilo", "kilo", "[\"--no-tools\"]", ""),
            Harness("droid", "droid", "[\"--no-tools\"]", ""),
            Harness("custom", "", "[\"--no-tools\"]", "Custom CLI: keep a no-tools flag in the argv.") };
        private static ModelPreset Engine(string id, string label, string protocol, string url, string model,
                                          bool vision) {
            return new ModelPreset(id, label, protocol, url, model, "", vision, "", "", ""); }
        private static ModelPreset Cloud(string id, string label, string protocol, string url, string model,
                                         string keyEnv, bool vision) {
            return new ModelPreset(id, label, protocol, url, model, keyEnv, vision, "", "", ""); }
        private static ModelPreset Harness(string id, string exe, string argv, string hint) {
            // pi is the only harness preset modops_models.py marks supports_vision.
            return new ModelPreset(id, id, "", "", "", "", id == "pi", exe, argv, hint); }

        internal static bool IsEnvName(string value) {
            if (value == null || !EnvName.IsMatch(value)) return false;
            string upper = value.ToUpperInvariant();
            if (Array.IndexOf(ReservedEnv, upper) >= 0) return false;
            // Shipped preset names such as HF_TOKEN and XAI_API_KEY are env names, not pasted keys.
            foreach (ModelPreset p in CloudPresets) if (p.KeyEnv == value) return true;
            foreach (string prefix in KeyPrefixes) if (upper.StartsWith(prefix, StringComparison.Ordinal)) return false;
            return true; }
        internal static bool IsBuiltIn(string harness) { return Array.IndexOf(BuiltInHarnesses, harness) >= 0; }
        internal static bool IsCloudPreset(string id) {
            foreach (ModelPreset p in CloudPresets) if (p.Id == id && p.Id != "custom") return true;
            return false; }
        // Presets the CLI knows only as "custom".
        internal static string CliPreset(string id) { return id == "custom-local" ? "custom" : id; }

        internal static List<string> BuildAddProviderArgs(string preset, string name, string protocol,
                string baseUrl, string model, string keyEnv, bool allowPaid, bool vision, IList<string> jobs) {
            if (!string.IsNullOrEmpty(keyEnv) && !IsEnvName(keyEnv))
                throw new ArgumentException("API key env var name must match ^[A-Z][A-Z0-9_]{2,63}$ and not be reserved");
            bool cloud = IsCloudPreset(preset);
            string cliPreset = (cloud && string.IsNullOrEmpty(keyEnv)) ? "custom" : CliPreset(preset);
            var a = new List<string> { "--add-provider", cliPreset, "--name", Need(name, "name"),
                "--protocol", Need(protocol, "protocol"), "--base-url", Need(baseUrl, "base URL") };
            if (!string.IsNullOrEmpty(model)) { a.Add("--model"); a.Add(model); }
            if (!string.IsNullOrEmpty(keyEnv)) { a.Add("--api-key-env"); a.Add(keyEnv); }
            // Explicit both ways, so unticking "Allow paid API" clears allow_paid in the saved provider.
            if (cloud || !string.IsNullOrEmpty(keyEnv) || allowPaid) a.Add(allowPaid ? "--allow-paid" : "--no-allow-paid");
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
        internal static List<string> BuildTestArgs(string backend, string model, string profileDir) {
            var a = new List<string> { "--test", "--backend", Need(backend, "backend") };
            if (!string.IsNullOrEmpty(model)) { a.Add("--model"); a.Add(model); }
            a.Add("--json"); return WithProfile(a, profileDir); }
        internal static List<string> BuildListArgs(string profileDir) { return WithProfile(new List<string> { "--json" }, profileDir); }
        internal static List<string> BuildCanaryArgs(string profileDir) {
            return WithProfile(new List<string> { "--agy-canary" }, profileDir); }
        // The AGY canary record and the backend status live in the MO2 profile go uses.
        internal static List<string> WithProfile(List<string> a, string profileDir) {
            if (!string.IsNullOrEmpty(profileDir)) { a.Add("--profile-dir"); a.Add(profileDir); }
            return a; }
        internal static string ProfileDir(LauncherSettings s) {
            if (s == null || string.IsNullOrEmpty(s.Mo2Root) || string.IsNullOrEmpty(s.Profile)) return null;
            string dir = Path.Combine(s.Mo2Root, "profiles", s.Profile);
            return Directory.Exists(dir) ? dir : null; }
        internal static List<string> BuildAutoDetectArgs() { return new List<string> { "--auto-detect" }; }
        // Paid clouds also need MODOPS_ALLOW_PAID_API=1 and their key env var; Python checks both.
        internal static List<string> BuildAutoConnectArgs(bool allowPaid) {
            var a = new List<string> { "--auto-connect" }; if (allowPaid) a.Add("--allow-paid"); return a; }
        // Detected rows name what Python connects for them: built-in/pi -> bare name, other cli:<id> -> harness:<id>, local/cloud -> provider:<id>.
        internal static List<string> BuildAllowExtensionsArgs(bool allow) {
            return new List<string> { allow ? "--allow-extensions" : "--no-allow-extensions" }; }
        internal static List<string> BuildUseBackendArgs(string backend) {
            string b = Need(backend, "backend");
            if (b.StartsWith("cli:", StringComparison.Ordinal)) {
                string sub = b.Substring(4);
                b = (IsBuiltIn(sub) || sub == "pi") ? sub : "harness:" + sub; }
            else if (b.StartsWith("local:", StringComparison.Ordinal) || b.StartsWith("cloud:", StringComparison.Ordinal)) b = "provider:" + b.Substring(6);
            return new List<string> { "--use-backend", b }; }
        private static readonly Dictionary<string, string[]> Billing = new Dictionary<string, string[]> {
            {"OAUTH_SUBSCRIPTION",new[]{"OAuth 訂閱額度","OAuth Subscription"}}, {"LOCAL_FREE",new[]{"本機免費","Local Free"}},
            {"LOCAL_OR_SUBSCRIPTION",new[]{"本機／訂閱","Local / Subscription"}}, {"PAID_API",new[]{"付費 API","Paid API"}} };
        internal static string BillingLabel(string mode, string lang) {
            string[] pair; return mode != null && Billing.TryGetValue(mode, out pair) ? pair[lang == "en" ? 1 : 0] : ""; }
        // The default view keeps rows the owner can pick now: OAuth/local CLIs, running engines, configured backends (unconfigured paid clouds stay in Show All / Advanced).
        internal static bool IsEssentialRow(string name, string status, string reason) {
            if (status == "CONFIGURED" || name.StartsWith("cli:", StringComparison.Ordinal) || name.StartsWith("cloud:", StringComparison.Ordinal)) return false;
            if (name == "nemotron-decision" || name == "piccolo-vl" || status == "AVAILABLE" || name.StartsWith("provider:", StringComparison.Ordinal) || name.StartsWith("harness:", StringComparison.Ordinal) ||
                name.StartsWith("command:", StringComparison.Ordinal) || name.StartsWith("local:", StringComparison.Ordinal)) return true;
            if (reason == "NOT_INSTALLED" || reason == "LOCAL_PORT_CLOSED" || reason == "LOCAL_CPU_SERVICE_DOWN") return false;
            return IsBuiltIn(name) || name == "pi" || name == "systemone" || name.StartsWith("openai-compatible:", StringComparison.Ordinal); }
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
            var b = new StringBuilder("tools/modops.py models");
            foreach (string a in args) b.Append(' ').Append(Quote(a));
            return b.ToString(); }

        // The key goes only to the Windows user environment and this process, never to JSON or argv.
        // Process first, so a slow User write (WM_SETTINGCHANGE broadcast) never leaves this process behind.
        internal static void StoreSecret(string env, string secret, bool allowPaid) {
            if (!IsEnvName(env)) throw new ArgumentException("invalid env var name");
            if (string.IsNullOrEmpty(secret)) throw new ArgumentException("empty key");
            foreach (var target in new[] { EnvironmentVariableTarget.Process, EnvironmentVariableTarget.User }) {
                Environment.SetEnvironmentVariable(env, secret, target);
                Environment.SetEnvironmentVariable(PaidGate, allowPaid ? "1" : null, target); } }

        internal static string Exec(string root, IList<string> args, int timeoutMs, out int code) {
            code = -1; string[] python = PythonFinder.Find(root);
            if (python == null) throw new InvalidOperationException("Python 3 was not found.");
            var psi = new ProcessStartInfo(python[0], python[1] + PythonCache.Flag + CommandLine(args));
            psi.WorkingDirectory = root; psi.UseShellExecute = false; psi.CreateNoWindow = true;
            psi.RedirectStandardOutput = true; psi.RedirectStandardError = true;
            psi.StandardOutputEncoding = Encoding.UTF8; psi.StandardErrorEncoding = Encoding.UTF8;
            psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
            using (Process proc = Process.Start(psi)) {
                StringBuilder stdout = new StringBuilder(), stderr = new StringBuilder();
                Task outDone = Drain(proc.StandardOutput, stdout), errDone = Drain(proc.StandardError, stderr);
                if (!proc.WaitForExit(timeoutMs)) {
                    try { proc.Kill(); proc.WaitForExit(3000); } catch (InvalidOperationException) { }
                    return "timed out after " + (timeoutMs / 1000) + " s"; }
                Task.WaitAll(new[] { outDone, errDone }, 3000); code = proc.ExitCode;  // a grandchild may hold the pipes open
                string output, error; lock (stdout) output = stdout.ToString().Trim(); lock (stderr) error = stderr.ToString().Trim();
                return output.Length > 0 || code == 0 ? output : error; } }
        // Keeps what already arrived even when the pipe never closes; its own thread, so a held pipe cannot starve the pool.
        private static Task Drain(StreamReader reader, StringBuilder into) {
            return Task.Factory.StartNew(delegate { var buffer = new char[4096]; int n;
                while ((n = reader.Read(buffer, 0, buffer.Length)) > 0) lock (into) into.Append(buffer, 0, n); }, TaskCreationOptions.LongRunning); }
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
        private static object[] Items(object row, string key) { return Get(row, key) as object[] ?? new object[0]; }
        internal static object Find(object found, string list, string key, string value) {
            foreach (object row in Items(found, list)) if (Field(row, key) == value) return row;
            return null; }
        internal static int Count(object found, string key) {
            int n; return int.TryParse(Field(Get(found, "summary"), key), out n) ? n : 0; }
        internal static int UnconfiguredCloudReadyCount(object found) {
            int n = 0;
            foreach (object c in Items(found, "cloud_providers"))
                if (Field(c, "ready") == "True" && Field(c, "configured") != "True") n++;
            return n; }
        internal static string SafeDetectedExe(object found, string id) {
            object h = Find(found, "harnesses", "id", id);
            return Field(h, "direct_safe") == "True" ? Field(h, "detected_path") : ""; }
        // List rows from "models --auto-detect": running engines, cloud keys set in env (presence only), installed CLIs.
        internal static List<string[]> DetectedRows(object found) {
            var rows = new List<string[]>();
            foreach (object s in Items(found, "local_services")) if (Field(s, "reachable") == "True")
                rows.Add(new[] { "local:" + Field(s, "kind"), Field(s, "configured") == "True" ? "CONFIGURED" : "DETECTED",
                    Field(s, "base_url"), string.Join(", ", ModelIds(Get(s, "models")).ToArray()), Field(s, "billing_mode") });
            foreach (object c in Items(found, "cloud_providers")) if (Field(c, "env_set") == "True")
                rows.Add(new[] { "cloud:" + Field(c, "id"), Field(c, "configured") == "True" ? "CONFIGURED" :
                    Field(c, "ready") == "True" ? "KEY_SET_READY" : "KEY_SET", Field(c, "api_key_env"), Field(c, "default_model"), "PAID_API" });  // cloud rows keep a presence-only field set
            foreach (object h in Items(found, "harnesses")) if (Field(h, "installed") == "True")
                rows.Add(new[] { "cli:" + Field(h, "id"), Field(h, "configured") == "True" ? "CONFIGURED" : "INSTALLED",
                    Field(h, "detected_path"), "", Field(h, "billing_mode") });
            return rows; }
        // One banner line from "models --test --json"; null when the output has no tests row.
        internal static string TestLine(string output) {
            var tests = Get(Parse(output), "tests") as object[];
            if (tests == null || tests.Length == 0) return null;
            object t = tests[0], seconds = Get(t, "seconds");
            string reason = Field(t, "reason").Split('\n')[0].Trim();
            string detail = reason.Length > 0 ? reason : seconds == null ? "" :
                Convert.ToDouble(seconds, CultureInfo.InvariantCulture).ToString("0.##", CultureInfo.InvariantCulture) + "s";
            return Field(t, "backend") + ": " + Field(t, "status") + (detail.Length > 0 ? " (" + detail + ")" : ""); }

        internal static void SelfTest() {
            foreach (string id in new[] { "strata", "abyss", "basalt", "ollama", "custom-local", "sglang", "jan", "localai", "docker-model",
                    "litellm-local", "lm-studio" }) Check(Has(LocalPresets, id).Vision, "vision " + id);
            foreach (string id in new[] { "llamacpp", "vllm", "tabbyapi", "koboldcpp", "foundry-local", "oobabooga", "gpt4all" })
                Check(!Has(LocalPresets, id).Vision, "no vision " + id);
            Check(LocalPresets.Length == 18 && CloudPresets.Length == 23 && HarnessPresets.Length == 18, "preset counts");
            foreach (ModelPreset mp in LocalPresets) Check(mp.BaseUrl.StartsWith("http://127.0.0.1:", StringComparison.Ordinal), "local url " + mp.Id);
            foreach (ModelPreset mp in CloudPresets)
                Check(mp.Id == "custom" || mp.BaseUrl.StartsWith("https://", StringComparison.Ordinal) && IsEnvName(mp.KeyEnv) && IsCloudPreset(mp.Id),
                      "cloud preset " + mp.Id);
            foreach (string id in new[] { "pi", "claude-cli", "codex-cli", "agy", "omp", "opencode", "gemini-cli", "aider", "goose", "cline",
                    "qwen-code", "kimi-cli", "copilot-cli", "cursor-agent", "amp", "kilo", "droid", "custom" })
                Check(Has(HarnessPresets, id).Vision == (id == "pi"), "harness vision " + id);
            foreach (ModelPreset mp in HarnessPresets) Check(IsBuiltIn(mp.Id) || mp.Id == "pi" || NormalizeArgv(mp.Argv).Contains("--no-tools"), "no-tools " + mp.Id);
            Check(IsBuiltIn("codex-cli") && !IsBuiltIn("pi"), "built-in harnesses");
            Check(IsEnvName("HF_TOKEN") && IsEnvName("XAI_API_KEY") && IsEnvName("GITHUB_TOKEN") && !IsEnvName("HF_ABC"), "preset key env names");
            Check(string.Join(" ", BuildAutoDetectArgs()) == "--auto-detect" && string.Join(" ", BuildAutoConnectArgs(false)) == "--auto-connect" &&
                  string.Join(" ", BuildAutoConnectArgs(true)) == "--auto-connect --allow-paid", "auto-detect/connect args");
            object found = Parse("{\"local_services\":[{\"kind\":\"ollama\",\"base_url\":\"http://127.0.0.1:11434\",\"reachable\":true," +
                "\"configured\":false,\"models\":[\"qwen3\",\"llava\"],\"billing_mode\":\"LOCAL_FREE\"},{\"kind\":\"vllm\",\"reachable\":false,\"models\":[]}]," +
                "\"cloud_providers\":[{\"id\":\"groq\",\"api_key_env\":\"GROQ_API_KEY\",\"env_set\":true,\"ready\":false,\"configured\":false}," +
                "{\"id\":\"openai\",\"api_key_env\":\"OPENAI_API_KEY\",\"env_set\":true,\"ready\":true,\"configured\":true}," +
                "{\"id\":\"xai\",\"env_set\":false}],\"harnesses\":[{\"id\":\"pi\",\"installed\":true,\"direct_safe\":true,\"configured\":true," +
                "\"detected_path\":\"C:\\\\u\\\\pi.cmd\"},{\"id\":\"gemini-cli\",\"installed\":true,\"direct_safe\":false,\"configured\":false," +
                "\"detected_path\":\"C:\\\\u\\\\gemini.cmd\"},{\"id\":\"amp\",\"installed\":false}],\"summary\":{\"local_reachable\":1,\"cloud_ready\":1}}");
            var rows = DetectedRows(found);
            Check(rows.Count == 5 && string.Join("|", rows[0]) == "local:ollama|DETECTED|http://127.0.0.1:11434|qwen3, llava|LOCAL_FREE" &&
                  string.Join("|", rows[1]) == "cloud:groq|KEY_SET|GROQ_API_KEY||PAID_API" && string.Join("|", rows[3]) == "cli:pi|CONFIGURED|C:\\u\\pi.cmd||",
                  "DetectedRows: " + (rows.Count > 0 ? string.Join("|", rows[0]) : ""));
            Check(string.Join(" ", BuildUseBackendArgs(" agy ")) == "--use-backend agy" && string.Join(" ", BuildUseBackendArgs("cli:pi")) == "--use-backend pi" &&
                  string.Join(" ", BuildUseBackendArgs("cli:agy")) == "--use-backend agy" && string.Join(" ", BuildUseBackendArgs("cli:opencode")) == "--use-backend harness:opencode" &&
                  string.Join(" ", BuildUseBackendArgs("local:ollama")) == "--use-backend provider:ollama" &&
                  string.Join(" ", BuildUseBackendArgs("cloud:groq")) == "--use-backend provider:groq", "BuildUseBackendArgs");
            Throws(delegate { BuildUseBackendArgs(" "); }, "use-backend needs a name");
            Check(BillingLabel("OAUTH_SUBSCRIPTION", "zh") == "OAuth 訂閱額度" && BillingLabel("OAUTH_SUBSCRIPTION", "en") == "OAuth Subscription" &&
                  BillingLabel("LOCAL_FREE", "en") == "Local Free" && BillingLabel("LOCAL_OR_SUBSCRIPTION", "zh") == "本機／訂閱" &&
                  BillingLabel("PAID_API", "en") == "Paid API" && BillingLabel(null, "en") == "" && BillingLabel("X", "zh") == "", "BillingLabel");
            Check(IsEssentialRow("agy", "UNSAFE_TOOLS", "AGY_CANARY_NOT_VERIFIED") && IsEssentialRow("claude-cli", "AVAILABLE", "FOUND_ON_PATH") &&
                  IsEssentialRow("pi", "UNSAFE_TOOLS", "NO_VERIFIED_NO_TOOLS_MODE") && IsEssentialRow("provider:x", "UNAVAILABLE", "UNSAFE_PROVIDER_URL") &&
                  IsEssentialRow("local:ollama", "DETECTED", "u") && !IsEssentialRow("cloud:openai", "KEY_SET_READY", "OPENAI_API_KEY") &&
                  IsEssentialRow("openai-compatible:1234", "UNAVAILABLE", "GPU_RESERVED_CPU_ONLY_UNVERIFIED") &&
                  !IsEssentialRow("codex-cli", "UNAVAILABLE", "NOT_INSTALLED") && !IsEssentialRow("openai-compatible:1234", "UNAVAILABLE", "LOCAL_PORT_CLOSED") &&
                  !IsEssentialRow("systemone", "UNAVAILABLE", "LOCAL_CPU_SERVICE_DOWN") && !IsEssentialRow("dsh", "UNSAFE_TOOLS", "NO_VERIFIED_NO_TOOLS_MODE") &&
                  IsEssentialRow("nemotron-decision", "UNAVAILABLE", "LOCAL_CPU_SERVICE_DOWN") && IsEssentialRow("piccolo-vl", "…", "") &&
                  !IsEssentialRow("cli:agy", "INSTALLED", "p") && !IsEssentialRow("local:x", "CONFIGURED", "u") &&
                  !IsEssentialRow("cloud:groq", "KEY_SET", "GROQ_API_KEY"), "IsEssentialRow");
            Check(SafeDetectedExe(found, "pi") == "C:\\u\\pi.cmd" && SafeDetectedExe(found, "gemini-cli") == "" &&
                  UnconfiguredCloudReadyCount(found) == 0 && Find(null, "harnesses", "id", "pi") == null &&
                  Count(found, "local_reachable") == 1 && Count(null, "cloud_ready") == 0, "Find/Count/SafeDetectedExe");
            Check(UnconfiguredCloudReadyCount(Parse("{\"cloud_providers\":[{\"id\":\"groq\",\"ready\":true,\"configured\":false}]}")) == 1,
                  "UnconfiguredCloudReadyCount");
            string p = string.Join(" ", BuildAddProviderArgs("custom-local", "abyss2", "openai", "http://127.0.0.1:8095/v1",
                "deepseek", "", false, true, new[] { "translate", "vision" }));
            Check(p == "--add-provider custom --name abyss2 --protocol openai --base-url http://127.0.0.1:8095/v1 " +
                       "--model deepseek --vision --jobs translate vision", "BuildAddProviderArgs local: " + p);
            p = string.Join(" ", BuildAddProviderArgs("openai", "openai", "openai", "https://api.openai.com/v1", "gpt-5",
                "OPENAI_API_KEY", true, false, new string[0]));
            Check(p.Contains("--api-key-env OPENAI_API_KEY --allow-paid --no-vision") && !p.Contains("--jobs"),
                  "BuildAddProviderArgs cloud: " + p);
            p = string.Join(" ", BuildAddProviderArgs("openai", "openai", "openai", "https://api.openai.com/v1", "gpt-5",
                "OPENAI_API_KEY", false, false, null));
            Check(p.Contains("--api-key-env OPENAI_API_KEY --no-allow-paid --no-vision"), "unticked paid gate: " + p);
            p = string.Join(" ", BuildAddProviderArgs("openai", "proxy", "openai", "https://proxy.example/v1", "gpt-5",
                "", false, false, null));
            Check(p.StartsWith("--add-provider custom ", StringComparison.Ordinal) && p.Contains("--no-allow-paid") &&
                  !p.Contains("--api-key-env"), "cloud preset cleared keyEnv downgrades to custom: " + p);
            Throws(delegate { BuildAddProviderArgs("openai", "o", "openai", "https://x", "", "sk-proj-abc123", true, false, null); },
                   "raw key refused as env name");
            Check(!IsEnvName("sk-abc") && !IsEnvName("AIzaSyX-1") && IsEnvName("OPENAI_API_KEY"), "env name regex");
            foreach (string bad in new[] { "PATH", "PATHEXT", "TEMP", "TMP", "APPDATA", "LOCALAPPDATA", "USERPROFILE", "SYSTEMROOT",
                    "WINDIR", "COMSPEC", "PYTHONPATH", "PYTHONHOME", "HOME", "HOMEDRIVE", "HOMEPATH", "OS", "USERNAME",
                    "PROCESSOR_ARCHITECTURE", PaidGate, "SK_PROJ_ABC", "AIZASYABC", "GSK_ABC", "XAI_ABC", "HF_ABC", "GHP_ABC" }) {
                string name = bad;
                Check(!IsEnvName(name), "reserved env name " + name);
                Throws(delegate { StoreSecret(name, "x", false); }, "StoreSecret refuses " + name); }
            Throws(delegate { StoreSecret("OPENAI_API_KEY", "", true); }, "StoreSecret refuses an empty key");
            p = string.Join(" ", BuildAddHarnessArgs("opencode", "oc", "C:\\x\\opencode.cmd", "[ \"run\", \"--no-tools\" ]",
                "", false, new[] { "translate" }));
            Check(p == "--add-harness opencode --name oc --executable C:\\x\\opencode.cmd --argv-json [\"run\",\"--no-tools\"] " +
                       "--no-vision --jobs translate", "BuildAddHarnessArgs: " + p);
            Throws(delegate { BuildAddHarnessArgs("custom", "c", "", "{\"a\":1}", "", false, null); }, "argv must be array");
            Throws(delegate { BuildAddHarnessArgs("agy", "agy", "", "", "", false, null); }, "built-in harness uses set-executable");
            Check(string.Join(" ", BuildTestArgs("provider:abyss", "m", null)) == "--test --backend provider:abyss --model m --json" &&
                  string.Join(" ", BuildTestArgs("agy", null, "D:\\MO2\\profiles\\Main")) ==
                  "--test --backend agy --json --profile-dir D:\\MO2\\profiles\\Main", "BuildTestArgs");
            Check(string.Join(" ", BuildListArgs("P")) == "--json --profile-dir P" && string.Join(" ", BuildListArgs(null)) == "--json" &&
                  string.Join(" ", BuildCanaryArgs("P")) == "--agy-canary --profile-dir P" &&
                  string.Join(" ", BuildCanaryArgs("")) == "--agy-canary", "list/canary profile args");
            string mo2 = Path.Combine(Path.GetTempPath(), "dbw-models-" + Guid.NewGuid().ToString("N"));
            var profiled = new LauncherSettings { Mo2Root = mo2, Profile = "Main" };
            Check(ProfileDir(profiled) == null && ProfileDir(null) == null, "missing profile dir is not passed");
            Directory.CreateDirectory(Path.Combine(mo2, "profiles", "Main"));
            try { Check(ProfileDir(profiled) == Path.Combine(mo2, "profiles", "Main"), "profile dir"); }
            finally { Directory.Delete(mo2, true); }
            Check(TestLine("{\"tests\":[{\"backend\":\"provider:strata\",\"status\":\"OK\",\"seconds\":0.312,\"reason\":null}]}") ==
                  "provider:strata: OK (0.31s)" &&
                  TestLine("{\"tests\":[{\"backend\":\"provider:strata\",\"status\":\"UNAVAILABLE\",\"seconds\":null," +
                           "\"reason\":\"LOCAL_PORT_CLOSED\\nmore\"}]}") == "provider:strata: UNAVAILABLE (LOCAL_PORT_CLOSED)" &&
                  TestLine("{\"tests\":[]}") == null && TestLine("not json") == null, "TestLine");
            Check(string.Join(" ", BuildProbeUrlArgs("http://127.0.0.1:1234/v1", "openai")) ==
                  "--probe-url http://127.0.0.1:1234/v1 --protocol openai", "BuildProbeUrlArgs");
            Check(string.Join(" ", BuildRemoveArgs("pi")) == "--remove pi" &&
                  string.Join(" ", BuildSetExecutableArgs("agy", "D:\\a b\\agy.exe")) ==
                  "--set-executable agy --executable D:\\a b\\agy.exe", "remove/set-executable");
            Check(BuildAllowExtensionsArgs(true)[0] == "--allow-extensions" &&
                  BuildAllowExtensionsArgs(false)[0] == "--no-allow-extensions", "BuildAllowExtensionsArgs");
            Check(Quote("a\"b\\") == "\"a\\\"b\\\\\"" && Quote("C:\\p q\\") == "\"C:\\p q\\\\\"", "argv quoting");
            Check(CommandLine(BuildRemoveArgs("x")) == "tools/modops.py models \"--remove\" \"x\"", "command line");
            Check(ModelIds(Parse("[\"a\",{\"id\":\"b\"}]")).Count == 2, "model id parsing");
            using (var dialog = new ModelsDialog(new LauncherSettings(), Environment.CurrentDirectory, "en"))
                Check(dialog.Controls.Count > 0, "ModelsDialog constructor"); }
        private static ModelPreset Has(ModelPreset[] table, string id) {
            foreach (var p in table) if (p.Id == id) return p;
            throw new InvalidOperationException("missing preset " + id); }
        private static void Throws(Action action, string label) {
            try { action(); } catch (ArgumentException) { return; }
            throw new InvalidOperationException(label); }
        private static void Check(bool ok, string label) { if (!ok) throw new InvalidOperationException(label); } }

    internal sealed class ModelsDialog : Form {
        // Obsidian/gold palette; shadows DragonBreak.Look inside this dialog only.
        private static class Look {
            internal static readonly Color Background = ColorTranslator.FromHtml("#0E1014"), Card = ColorTranslator.FromHtml("#171A20"),
                Surface = ColorTranslator.FromHtml("#20252D"), Line = ColorTranslator.FromHtml("#2D333D"), Text = ColorTranslator.FromHtml("#ECE6D8"),
                Muted = ColorTranslator.FromHtml("#A39E92"), Brass = ColorTranslator.FromHtml("#C9A35C"),
                Success = DragonBreak.Look.Success, Failure = DragonBreak.Look.Failure; }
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
            {"saveEnv",new[]{"寫入 Windows 使用者環境變數（付費門檻依勾選）","Save to Windows user env (paid gate follows the box)"}},
            {"extensions",new[]{"開放 MCP / Extension / Package","Allow MCP / Extensions / Packages"}},
            {"allowPaid",new[]{"允許付費 API","Allow paid API"}}, {"exe",new[]{"執行檔","Executable"}},
            {"browse",new[]{"瀏覽…","Browse…"}}, {"argv",new[]{"自訂參數 JSON","Custom args JSON"}},
            {"hint",new[]{"說明","Hint"}}, {"busy",new[]{"執行中，請稍候…","Working, please wait…"}},
            {"scanning",new[]{"背景偵測中…","Scanning in background…"}},
            {"pick",new[]{"請先在清單中選取一列。","Select a row in the list first."}},
            {"confirmRemove",new[]{"確定移除 {0}？","Remove {0}?"}}, {"ok",new[]{"完成","Done"}},
            {"available",new[]{"可用後端：{0}／{1}","Available backends: {0} of {1}"}},
            {"envSaved",new[]{"已寫入使用者環境變數 {0}；MODOPS_ALLOW_PAID_API：{1}；金鑰欄已清空。",
                              "Saved user env var {0}; MODOPS_ALLOW_PAID_API: {1}; the key box was cleared."}},
            {"paidOn",new[]{"1","1"}}, {"paidOff",new[]{"已清除","cleared"}},
            {"badEnv",new[]{"環境變數名稱須符合 ^[A-Z][A-Z0-9_]{2,63}$，不能是系統保留名稱或金鑰本身。",
                            "Env var name must match ^[A-Z][A-Z0-9_]{2,63}$ and must not be a reserved name or the key itself."}},
            {"noKey",new[]{"請輸入 API Key。","Enter the API key."}},
            {"needExe",new[]{"內建 Harness：請瀏覽選擇執行檔，或依說明操作。","Built-in harness: browse to its executable, or follow the hint."}},
            {"scanned",new[]{"找到 {0} 個模型","Found {0} models"}}, {"noModels",new[]{"未偵測到本機模型","No local models found"}},
            {"detect",new[]{"自動偵測全部","Auto-Detect All"}}, {"connect",new[]{"一鍵接入偵測項目","Auto-Connect Detected"}},
            {"detected",new[]{"自動偵測：本機引擎 {0} 個（{1} 個模型）、已設金鑰的雲端 {2} 個、已安裝 CLI {3} 個",
                              "Auto-detect: {0} local engines ({1} models), {2} cloud keys set, {3} CLIs installed"}},
            {"detectedRow",new[]{"這是偵測項目：按「一鍵接入偵測項目」或用下方表單接入。",
                                 "Detected item: press Auto-Connect Detected or use the form below."}},
            {"connected",new[]{"已接入 {0} 項，略過 {1} 項","Connected {0}, skipped {1}"}},
            {"confirmPaid",new[]{"偵測到已設金鑰且已開付費門檻的雲端 API，也一併接入（可能產生費用）？",
                                 "Cloud APIs with keys and the paid gate set were found. Connect them too (may cost money)?"}},
            {"keyFound",new[]{"已偵測到 Windows 環境變數 {0}（不顯示金鑰）","Detected Windows env var {0} (key not shown)"}},
            {"keyMissing",new[]{"未偵測到環境變數 {0}","Env var {0} not detected"}},
            {"use",new[]{"設為預設 Agent","Use Selected"}}, {"showAll",new[]{"顯示全部","Show All"}},
            {"advanced",new[]{"進階自訂 ▸","Advanced ▸"}}, {"billing",new[]{"額度","Billing"}},
            {"useDone",new[]{"預設 Agent：{0}（{1}），工作：{2}","Default agent: {0} ({1}), jobs: {2}"}} };
        private readonly string root, lang, profileDir; private bool busy, detectPending = true, showAll = false, advancedOpen = false;
        private object detected;  // last "models --auto-detect" result
        private object[] lastRows = Array.ConvertAll<string, object>(  // last "models --json" backends; known names until the first list arrives
            new[] { "claude-cli", "codex-cli", "agy", "omp", "pi", "nemotron-decision", "piccolo-vl" },
            name => new Dictionary<string, object> { {"name", name}, {"status", "…"} });
        private readonly int[] tickets = new int[4], pending = new int[4];  // per Run slot: newest request, requests in flight
        private readonly Label scan = new Label(); private string scanText = "";
        private readonly ListView list = new ListView();
        private readonly Panel top = new Panel(), host = new Panel(); private readonly FlowLayoutPanel modeBar = new FlowLayoutPanel();
        private FlatButton showAllButton, advancedButton;
        private readonly Label banner = new Label(); private readonly TextBox hint = Box();
        private readonly List<FlatButton> actions = new List<FlatButton>();
        private readonly FlatButton[] modes = new FlatButton[3]; private readonly Panel[] pages = new Panel[3];
        private readonly ComboBox localPreset = Combo(false), localProtocol = Combo(false), localModel = Combo(true),
            cloudPreset = Combo(false), cloudProtocol = Combo(false), harnessPreset = Combo(false);
        private readonly TextBox localName = Box(), localUrl = Box(), cloudName = Box(), cloudUrl = Box(),
            cloudModel = Box(), cloudEnv = Box(), cloudKey = Box(), harnessName = Box(), harnessExe = Box(),
            harnessArgs = Box(), harnessModel = Box();
        private readonly CheckBox localVision, cloudVision, cloudPaid, harnessVision, extensions;
        private readonly FlowLayoutPanel localJobs = JobBoxes(), cloudJobs = JobBoxes(), harnessJobs = JobBoxes();

        internal ModelsDialog(LauncherSettings settings, string repoRoot, string language) {
            root = repoRoot; lang = language == "en" ? "en" : "zh"; profileDir = ModelsUI.ProfileDir(settings);
            Text = BuildInfo.DisplayName + " · " + W("title"); BackColor = Look.Background; ForeColor = Look.Text;
            SuspendLayout(); AutoScaleDimensions = new SizeF(96F, 96F); AutoScaleMode = AutoScaleMode.Dpi; DoubleBuffered = true;
            Font = DragonBreak.Look.Body(lang, 9.5f); StartPosition = FormStartPosition.CenterParent;
            ShowInTaskbar = false; MinimizeBox = false;
            localVision = Tick(W("vision")); cloudVision = Tick(W("vision"));
            cloudPaid = Tick(W("allowPaid")); harnessVision = Tick(W("vision"));
            extensions = Tick(W("extensions")); extensions.Click += delegate { ToggleExtensions(); };
            cloudKey.UseSystemPasswordChar = true; cloudKey.AccessibleName = W("keyValue");

            list.View = View.Details; list.FullRowSelect = true; list.MultiSelect = false; list.HideSelection = false;
            list.BackColor = Look.Card; list.ForeColor = Look.Text; list.BorderStyle = BorderStyle.None;
            list.Dock = DockStyle.Fill; list.OwnerDraw = true; list.AccessibleName = W("title");
            list.Columns.Add("Backend", 210); list.Columns.Add("Status", 130); list.Columns.Add("Reason", 220);
            list.Columns.Add("Models", 230); list.Columns.Add(W("billing"), 150);
            list.ClientSizeChanged += delegate { list.Columns[4].Width = -2; };  // last column fills the rest: no white header gap or scroll bar
            list.DrawColumnHeader += (s, e) => {
                using (var fill = new SolidBrush(Look.Line)) e.Graphics.FillRectangle(fill, e.Bounds);
                TextRenderer.DrawText(e.Graphics, e.Header.Text, list.Font, e.Bounds, Look.Brass,
                    TextFormatFlags.VerticalCenter | TextFormatFlags.Left); };
            list.DrawSubItem += (s, e) => {
                using (var fill = new SolidBrush(e.Item.Selected ? Look.Line : Look.Card)) e.Graphics.FillRectangle(fill, e.Bounds);
                TextRenderer.DrawText(e.Graphics, e.SubItem.Text, list.Font, e.Bounds, e.Item.Selected ? Look.Text : e.Item.ForeColor,
                    TextFormatFlags.VerticalCenter | TextFormatFlags.Left | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix); };
            typeof(Control).GetProperty("DoubleBuffered", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic).SetValue(list, true, null);
            // Pick one row, press Use Selected: the minimal path. Everything else lives behind Advanced.
            var bar = new FlowLayoutPanel { Dock = DockStyle.Top, Height = 44, BackColor = Look.Background, AutoSize = true,
                                            AutoSizeMode = AutoSizeMode.GrowAndShrink, Padding = new Padding(0, 0, 0, 6) };  // buttons wrap when narrow
            bar.Controls.Add(Act(W("use"), true, delegate { UseSelected(); }));
            modeBar.Controls.Add(Act(W("test"), false, delegate { TestSelected(); }));
            bar.Controls.Add(Act(W("detect"), false, delegate { AutoDetect(); }));
            modeBar.Controls.Add(Act(W("connect"), false, delegate { AutoConnect(); }));
            modeBar.Controls.Add(Act(W("canary"), false, delegate { Canary(); }));
            modeBar.Controls.Add(showAllButton = Act(W("showAll"), false, delegate {
                showAll = !showAll; showAllButton.Primary = showAll; showAllButton.Invalidate(); Render(); })); modeBar.SetFlowBreak(showAllButton, true);
            bar.Controls.Add(advancedButton = Act(W("advanced"), false, delegate { SetAdvanced(!advancedOpen); }));
            banner.Dock = DockStyle.Bottom; banner.Height = 44; SetBanner(W("pick"), Look.Muted);
            banner.BackColor = Look.Card; banner.Padding = new Padding(10, 4, 10, 4);
            banner.TextAlign = ContentAlignment.MiddleLeft; banner.AutoEllipsis = true;
            top.Height = 290; top.Padding = new Padding(14, 12, 14, 6); top.BackColor = Look.Background;
            top.Controls.Add(list); top.Controls.Add(banner); top.Controls.Add(bar); list.BringToFront();

            modeBar.Dock = DockStyle.Top; modeBar.AutoSize = true; modeBar.AutoSizeMode = AutoSizeMode.GrowAndShrink;
            modeBar.MinimumSize = new Size(0, 46); modeBar.BackColor = Look.Background; modeBar.Padding = new Padding(12, 6, 0, 0);
            string[] modeKeys = { "local", "cloud", "cli" };
            for (int i = 0; i < 3; i++) { int index = i;
                modes[i] = new FlatButton { Text = W(modeKeys[i]), Size = new Size(190, 32), Fill = Look.Surface, Ink = Look.Text };
                modes[i].Click += delegate { ShowPage(index); }; modeBar.Controls.Add(modes[i]); }
            modeBar.Controls.Add(Act(W("refresh"), false, delegate { if (pending[1] == 0) RefreshList(); }));
            modeBar.Controls.Add(Act(W("remove"), false, delegate { RemoveSelected(); }));
            modeBar.Controls.Add(extensions);
            host.Size = new Size(980, 400); host.Dock = DockStyle.Fill;  // real width before DPI scaling, or narrow cells shrink the buttons for good
            host.BackColor = Look.Background;
            pages[0] = LocalPage(); pages[1] = CloudPage(); pages[2] = HarnessPage();
            foreach (var page in pages) host.Controls.Add(page);
            var foot = new Panel { Dock = DockStyle.Bottom, Height = 52, BackColor = Look.Background };
            foot.Padding = new Padding(0, 9, 20, 9);
            var close = new FlatButton { Text = W("close"), Width = 120, Dock = DockStyle.Right, Fill = Look.Surface, Ink = Look.Text };
            close.Click += delegate { Close(); };
            scan.Dock = DockStyle.Fill; scan.ForeColor = Look.Muted; scan.AutoEllipsis = true; scan.Padding = new Padding(14, 0, 14, 0);
            scan.TextAlign = ContentAlignment.MiddleLeft; foot.Controls.Add(scan); foot.Controls.Add(close); CancelButton = close;
            Controls.Add(host); Controls.Add(foot); Controls.Add(modeBar); Controls.Add(top); host.BringToFront();
            Fill(localPreset, ModelsUI.LocalPresets); Fill(cloudPreset, ModelsUI.CloudPresets);
            Fill(harnessPreset, ModelsUI.HarnessPresets);
            localProtocol.Items.AddRange(ModelsUI.Protocols); cloudProtocol.Items.AddRange(ModelsUI.Protocols);
            localPreset.SelectedIndexChanged += delegate { ApplyLocal(); };
            cloudPreset.SelectedIndexChanged += delegate { ApplyCloud(); };
            harnessPreset.SelectedIndexChanged += delegate { ApplyHarness(); };
            localPreset.SelectedIndex = 0; cloudPreset.SelectedIndex = 0; harnessPreset.SelectedIndex = 0;
            ResumeLayout(true); expandedTopHeight = top.Height;  // controls are at screen DPI from here on
            foreach (ColumnHeader c in list.Columns) c.Width = Fit(new Size(c.Width, 0)).Width;
            Render(); ShowPage(0); SetAdvanced(false); Shown += delegate { RefreshList(); }; }
        // Collapsed: the list fills a compact dialog. Open: list on top, the Local / Cloud / CLI tabs below.
        private readonly int expandedTopHeight;
        private void SetAdvanced(bool open) {
            advancedOpen = open; modeBar.Visible = open; host.Visible = open;
            top.Dock = open ? DockStyle.Top : DockStyle.Fill;
            if (open) { top.Height = expandedTopHeight; top.SendToBack(); } else top.BringToFront();  // docking runs back to front: Fill must come last
            advancedButton.Text = W("advanced").Replace("▸", open ? "▾" : "▸");
            MinimumSize = open ? new Size(820, 720) : new Size(820, 420); Size = open ? new Size(980, 860) : new Size(980, 470);
            Size wanted = Fit(Size); MinimumSize = Fit(MinimumSize); Size = wanted; }
        // 96-DPI size to screen pixels, never larger than the working area.
        private Size Fit(Size s) {
            Size area = (IsHandleCreated ? Screen.FromControl(this) : Screen.PrimaryScreen).WorkingArea.Size; SizeF dpi = AutoScaleDimensions;
            return new Size(Math.Min(area.Width, (int)(s.Width * dpi.Width / 96F)), Math.Min(area.Height, (int)(s.Height * dpi.Height / 96F))); }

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
            var b = new FlatButton { Text = text.Replace("&", "&&"), Primary = primary, Size = new Size(Math.Max(150, text.Length * 9), 32), Fill = Look.Surface, Ink = Look.Text };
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
            localUrl.Text = p.BaseUrl; localModel.Items.Clear(); localModel.Text = p.Model; localVision.Checked = p.Vision;
            FillDetectedModels(); }
        // A running engine at the preset URL fills the model list with what it serves.
        private void FillDetectedModels() {
            object s = ModelsUI.Find(detected, "local_services", "base_url", localUrl.Text.TrimEnd('/'));
            var ids = ModelsUI.ModelIds(ModelsUI.Get(s, "models"));
            if (ids.Count == 0) return;
            localModel.Items.Clear(); localModel.Items.AddRange(ids.ToArray());
            if (!ids.Contains(localModel.Text)) localModel.Text = ids[0]; }
        private void ApplyCloud() {
            var p = (ModelPreset)cloudPreset.SelectedItem; cloudName.Text = p.Id == "custom" ? "custom-cloud" : p.Id;
            cloudProtocol.SelectedItem = p.Protocol; cloudUrl.Text = p.BaseUrl; cloudModel.Text = p.Model;
            cloudEnv.Text = p.KeyEnv; cloudVision.Checked = p.Vision; cloudPaid.Checked = true;
            object c = ModelsUI.Find(detected, "cloud_providers", "id", p.Id);
            if (c != null) SetBanner(string.Format(W(ModelsUI.Field(c, "env_set") == "True" ? "keyFound" : "keyMissing"), p.KeyEnv),
                                     ModelsUI.Field(c, "env_set") == "True" ? Look.Success : Look.Muted); }
        private void ApplyHarness() {
            var p = (ModelPreset)harnessPreset.SelectedItem; bool builtIn = ModelsUI.IsBuiltIn(p.Id);
            harnessName.Text = p.Id; harnessExe.Text = DetectedExe(p.Id); harnessArgs.Text = p.Argv;
            // pi keeps the verified no-tools flags Python selects; preset argv stays as shipped.
            harnessArgs.ReadOnly = builtIn || p.Id == "pi" || p.Id != "custom" && p.Argv.Length > 0;
            harnessName.ReadOnly = builtIn; harnessModel.Enabled = !builtIn; harnessVision.Checked = p.Vision;
            hint.Text = p.Hint; }

        private string DetectedExe(string id) { return ModelsUI.SafeDetectedExe(detected, id); }
        private void SetBanner(string text, Color color) { banner.Text = text; banner.ForeColor = color; }
        private void Post(Action action) {
            try { if (IsHandleCreated && !IsDisposed) BeginInvoke((Action)delegate { if (!IsDisposed) action(); }); }
            catch (ObjectDisposedException) { } catch (InvalidOperationException) { } }
        // One background job at a time; false when one is already running.
        private bool SetBusy(bool on) {
            if (on && busy) return false;
            busy = on; UseWaitCursor = on; foreach (var b in actions) b.Enabled = !on; extensions.Enabled = !on;
            if (on) SetBanner(W("busy"), Look.Muted);
            return true; }
        private void ShowScan(string text) {
            scanText = text; scan.Text = (pending[1] + pending[2] + pending[3] > 0 ? W("scanning") + "  " : "") + text; }
        // Runs modops.py models on a pool thread; the UI thread only formats the result.
        // Slot 0 = owner action, one at a time. Slots 1-3 = background list/diagnose/detect: nothing is locked, only the newest result counts.
        private void Run(List<string> args, int timeoutMs, Action<int, string> done, int slot = 0) {
            if (slot == 0 && !SetBusy(true)) return;
            int ticket = ++tickets[slot]; pending[slot]++; ShowScan(scanText);
            ThreadPool.QueueUserWorkItem(delegate {
                int code = -1; string output;
                try { output = ModelsUI.Exec(root, args, timeoutMs, out code); } catch (Exception ex) { output = ex.Message; }
                Post(delegate {
                    pending[slot]--; if (slot == 0) SetBusy(false);
                    if (ticket == tickets[slot]) done(code, output);
                    ShowScan(scanText); }); }); }
        private void Report(int code, string output, bool refresh) {
            object parsed = ModelsUI.Parse(output); string error = ModelsUI.Field(parsed, "error");
            bool ok = code == 0 && ModelsUI.Field(parsed, "ok") != "False";
            string text = error.Length > 0 ? error : ok ? W("ok") : output;
            SetBanner(text.Length > 400 ? text.Substring(0, 400) : text, ok ? Look.Success : Look.Failure);
            if (ok && refresh) RefreshList(); }
        private void Guarded(Action action) {
            try { action(); } catch (ArgumentException ex) { SetBanner(ex.Message, Look.Failure); } }

        private void RefreshList() {
            tickets[2]++;  // an older diagnose must not consume detectPending
            Run(ModelsUI.BuildListArgs(profileDir), 120000, (code, output) => {
                object listing = ModelsUI.Parse(output); var rows = ModelsUI.Get(listing, "backends") as object[];
                if (code != 0 || rows == null) { SetBanner(output, Look.Failure); return; }
                object allowed = ModelsUI.Get(listing, "allow_harness_extensions");
                if (allowed is bool && pending[0] == 0) extensions.Checked = (bool)allowed;  // never undo a click still being saved
                int available = 0; foreach (object row in rows) if (ModelsUI.Field(row, "status") == "AVAILABLE") available++;
                lastRows = rows; Render(); ShowScan(string.Format(W("available"), available, rows.Length));
                Run(ModelsUI.WithProfile(new List<string> { "--diagnose", "--json" }, profileDir), 120000, (dcode, doutput) => {
                    var steps = ModelsUI.Parse(doutput) as object[]; var lines = new List<string>();
                    lines.Add(string.Format(W("available"), available, rows.Length));
                    if (steps != null) foreach (object s in steps)
                        lines.Add(ModelsUI.Field(s, "backend") + ": " + ModelsUI.Field(s, "action"));
                    string prefix = string.Join("  ·  ", lines.ToArray()); ShowScan(prefix);
                    if (detectPending) { detectPending = false; AutoDetect(prefix); } }, 2); }, 1); }
        // Detection only reads: ports on 127.0.0.1, env var presence and install folders. Rows are tagged so Test/Remove skip them.
        private void AutoDetect(string prefix = null) {
            if (prefix == null && pending[3] > 0) return;  // already scanning
            Run(ModelsUI.BuildAutoDetectArgs(), 120000, (code, output) => {
                object found = ModelsUI.Parse(output);
                if (code != 0 || ModelsUI.Get(found, "summary") == null) { Report(code == 0 ? 1 : code, output, false); return; }
                detected = found; Render();
                if (localModel.Text == ((ModelPreset)localPreset.SelectedItem).Model) FillDetectedModels();  // keep what the owner typed
                if (harnessExe.Text.Length == 0) harnessExe.Text = DetectedExe(((ModelPreset)harnessPreset.SelectedItem).Id);
                string summary = string.Format(W("detected"), ModelsUI.Count(found, "local_reachable"), ModelsUI.Count(found, "local_models"),
                    ModelsUI.Count(found, "cloud_env_set"), ModelsUI.Count(found, "harnesses_installed"));
                ShowScan(string.IsNullOrEmpty(prefix) ? summary : summary + "  ·  " + prefix); }, 3); }
        // Show All lists every backend; the default view hides rows the owner cannot pick yet.
        private void Render() {
            string selected = list.SelectedItems.Count == 0 ? null : list.SelectedItems[0].Text;  // background scans must not drop the pick
            list.BeginUpdate(); list.Items.Clear();
            foreach (object row in lastRows) {
                string name = ModelsUI.Field(row, "name"), status = ModelsUI.Field(row, "status"), reason = ModelsUI.Field(row, "reason");
                if (!showAll && !ModelsUI.IsEssentialRow(name, status, reason)) continue;
                var models = ModelsUI.ModelIds(ModelsUI.Get(row, "models"));
                var item = new ListViewItem(new[] { name, status, reason,
                    string.Join(", ", models.GetRange(0, Math.Min(6, models.Count))) + (models.Count > 6 ? " …" : ""),
                    ModelsUI.BillingLabel(ModelsUI.Field(row, "billing_mode"), lang) });
                item.ForeColor = status == "AVAILABLE" ? Look.Success : Look.Muted; list.Items.Add(item); }
            AddDetectedRows();
            foreach (ListViewItem item in list.Items) if (item.Text == selected) { item.Selected = true; item.Focused = true; item.EnsureVisible(); break; }
            list.EndUpdate(); }
        private void AddDetectedRows() {
            foreach (string[] row in ModelsUI.DetectedRows(detected)) {
                if (!showAll && !ModelsUI.IsEssentialRow(row[0], row[1], row[2])) continue;
                row[4] = ModelsUI.BillingLabel(row[4], lang);
                list.Items.Add(new ListViewItem(row) { Tag = "detected", ForeColor = row[1] == "CONFIGURED" ? Look.Muted : Look.Brass }); } }
        // One click: the selected backend goes first in every job it serves; earlier choices stay as fallbacks.
        private void UseSelected() {
            if (list.SelectedItems.Count == 0) { SetBanner(W("pick"), Look.Failure); return; }
            string name = list.SelectedItems[0].Text;
            Guarded(delegate { Run(ModelsUI.WithProfile(ModelsUI.BuildUseBackendArgs(name), profileDir), 120000, (code, output) => {
                object parsed = ModelsUI.Parse(output); var jobs = ModelsUI.Get(parsed, "jobs_updated") as object[];
                if (code != 0 || jobs == null) { Report(code, output, false); return; }
                SetBanner(string.Format(W("useDone"), ModelsUI.Field(parsed, "backend"),
                    ModelsUI.BillingLabel(ModelsUI.Field(parsed, "billing_mode"), lang), string.Join(", ", Array.ConvertAll<object, string>(jobs, Convert.ToString))), Look.Success);
                detectPending = true; RefreshList(); }); }); }
        private void AutoConnect() {
            bool paid = ModelsUI.UnconfiguredCloudReadyCount(detected) > 0 && MessageBox.Show(this, W("confirmPaid"), W("title"),
                MessageBoxButtons.YesNo, MessageBoxIcon.Question) == DialogResult.Yes;
            Run(ModelsUI.WithProfile(ModelsUI.BuildAutoConnectArgs(paid), profileDir), 180000, (code, output) => {
                object parsed = ModelsUI.Parse(output); var done = ModelsUI.Get(parsed, "connected") as object[];
                if (code != 0 || done == null) { Report(code, output, false); return; }
                var skipped = ModelsUI.Get(parsed, "skipped") as object[];
                SetBanner(string.Format(W("connected"), done.Length, skipped == null ? 0 : skipped.Length), Look.Success);
                detectPending = true; RefreshList(); }); }
        private string Selected() {
            if (list.SelectedItems.Count == 0) { SetBanner(W("pick"), Look.Failure); return null; }
            if ("detected".Equals(list.SelectedItems[0].Tag)) { SetBanner(W("detectedRow"), Look.Muted); return null; }
            return list.SelectedItems[0].Text; }
        private void TestSelected() {
            string name = Selected(); if (name == null) return;
            Run(ModelsUI.BuildTestArgs(name, null, profileDir), 180000, (code, output) => {
                string line = ModelsUI.TestLine(output);
                if (line == null) Report(code, output, false); else SetBanner(line, code == 0 ? Look.Success : Look.Failure); }); }
        private void RemoveSelected() {
            string name = Selected(); if (name == null) return;
            if (MessageBox.Show(this, string.Format(W("confirmRemove"), name), W("title"), MessageBoxButtons.YesNo,
                                MessageBoxIcon.Question) != DialogResult.Yes) return;
            Run(ModelsUI.BuildRemoveArgs(name), 60000, (code, output) => Report(code, output, true)); }
        private void ToggleExtensions() {
            Run(ModelsUI.BuildAllowExtensionsArgs(extensions.Checked), 60000, (code, output) => {
                if (code != 0) extensions.Checked = !extensions.Checked;
                Report(code, output, true); }); }
        private void Canary() {
            Run(ModelsUI.BuildCanaryArgs(profileDir), 300000, (code, output) => Report(code, output, true)); }
        private void ScanModels() {
            Guarded(delegate {
                Run(ModelsUI.BuildProbeUrlArgs(localUrl.Text, (string)localProtocol.SelectedItem), 60000, (code, output) => {
                    object found = ModelsUI.Get(ModelsUI.Parse(output), "models"); var models = ModelsUI.ModelIds(found);
                    if (models.Count == 0 && code == 0 && found is object[]) { SetBanner(W("noModels"), Look.Muted); return; }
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
            bool paid = cloudPaid.Checked;
            if (!ModelsUI.IsEnvName(env)) { SetBanner(W("badEnv"), Look.Failure); return; }
            if (secret.Length == 0) { SetBanner(W("noKey"), Look.Failure); return; }
            if (!SetBusy(true)) return;
            // SetEnvironmentVariable(User) broadcasts WM_SETTINGCHANGE and can block for seconds.
            ThreadPool.QueueUserWorkItem(delegate {
                string error = null;
                try { ModelsUI.StoreSecret(env, secret, paid); } catch (Exception ex) { error = ex.GetType().Name; }
                Post(delegate {
                    SetBusy(false);
                    if (error != null) { SetBanner(error, Look.Failure); return; }
                    SetBanner(string.Format(W("envSaved"), env, W(paid ? "paidOn" : "paidOff")), Look.Success); }); }); }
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
