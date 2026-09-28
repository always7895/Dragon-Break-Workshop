// Skyrim ModOps model picker: choose the text model the toolkit uses (local servers are detected automatically, cloud
// providers take the owner's own API key). Writes %APPDATA%\SkyrimModOps\model.json, which tools/modops.py reads.
// Built with the C# 5 compiler that ships with Windows (.NET Framework 4.x); no third-party packages.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace SkyrimModOps
{
    public class Candidate
    {
        public string Source;
        public string BaseUrl;
        public string Model;
        public bool Remote;
        public string Provider;
    }

    public static class Net
    {
        public static string Request(string url, string method, string body, string apiKey, string provider, int timeoutMs)
        {
            HttpWebRequest req = (HttpWebRequest)WebRequest.Create(url);
            req.Method = method;
            req.Timeout = timeoutMs;
            req.ReadWriteTimeout = timeoutMs;
            req.Proxy = null;
            req.UserAgent = "skyrim-modops-model-picker/1";
            if (!string.IsNullOrEmpty(apiKey))
            {
                req.Headers["Authorization"] = "Bearer " + apiKey;
                if (provider == "Anthropic")
                {
                    req.Headers["x-api-key"] = apiKey;
                    req.Headers["anthropic-version"] = "2023-06-01";
                }
            }
            if (body != null)
            {
                byte[] data = Encoding.UTF8.GetBytes(body);
                req.ContentType = "application/json";
                req.ContentLength = data.Length;
                using (Stream s = req.GetRequestStream()) { s.Write(data, 0, data.Length); }
            }
            using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
            using (StreamReader reader = new StreamReader(resp.GetResponseStream(), Encoding.UTF8))
            {
                return reader.ReadToEnd();
            }
        }

        public static List<string> ModelIds(string json)
        {
            List<string> ids = new List<string>();
            JavaScriptSerializer js = new JavaScriptSerializer();
            js.MaxJsonLength = int.MaxValue;
            Dictionary<string, object> root = js.Deserialize<Dictionary<string, object>>(json);
            object data;
            if (root != null && root.TryGetValue("data", out data) && data is System.Collections.ArrayList)
            {
                foreach (object item in (System.Collections.ArrayList)data)
                {
                    Dictionary<string, object> m = item as Dictionary<string, object>;
                    object id;
                    if (m != null && m.TryGetValue("id", out id) && id != null) { ids.Add(id.ToString()); }
                }
            }
            object models;
            if (ids.Count == 0 && root != null && root.TryGetValue("models", out models) && models is System.Collections.ArrayList)
            {
                foreach (object item in (System.Collections.ArrayList)models)
                {
                    Dictionary<string, object> m = item as Dictionary<string, object>;
                    object name;
                    if (m != null && m.TryGetValue("name", out name) && name != null) { ids.Add(name.ToString()); }
                }
            }
            return ids;
        }
    }

    public class PickerForm : Form
    {
        // Local OpenAI-compatible servers probed on 127.0.0.1 (name, port).
        static readonly string[][] LocalServers = new string[][] {
            new string[] { "Ollama", "11434" }, new string[] { "LM Studio", "1234" }, new string[] { "TabbyAPI / text-generation-webui", "5000" },
            new string[] { "KoboldCpp", "5001" }, new string[] { "vLLM", "8000" }, new string[] { "ninfer / llama.cpp / LocalAI", "8080" },
            new string[] { "Jan", "1337" } };
        // Cloud providers with OpenAI-compatible endpoints (the owner's own key; usage may cost money).
        static readonly string[][] CloudProviders = new string[][] {
            new string[] { "OpenAI", "https://api.openai.com/v1" }, new string[] { "Anthropic", "https://api.anthropic.com/v1" },
            new string[] { "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai" },
            new string[] { "OpenRouter", "https://openrouter.ai/api/v1" }, new string[] { "DeepSeek", "https://api.deepseek.com/v1" },
            new string[] { "Groq", "https://api.groq.com/openai/v1" }, new string[] { "自訂 (OpenAI 相容)", "" } };

        static readonly string ConfigDir = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "SkyrimModOps");
        static readonly string ConfigPath = Path.Combine(ConfigDir, "model.json");
        static readonly string DeciderDir = LocalSetting("MODOPS_DECIDER_DIR", "decider_dir");

        // A machine path: the environment variable, else the key in config/local-settings.json (untracked), else null.
        static string LocalSetting(string env, string key)
        {
            string value = Environment.GetEnvironmentVariable(env);
            if (!string.IsNullOrEmpty(value)) { return value; }
            string root = RepoRoot();
            string file = Environment.GetEnvironmentVariable("MODOPS_LOCAL_SETTINGS");
            if (string.IsNullOrEmpty(file)) { file = root == null ? null : Path.Combine(root, Path.Combine("config", "local-settings.json")); }
            if (file == null || !File.Exists(file)) { return null; }
            try
            {
                // UTF-8 only, as tools/modops.py and SkyrimQa.ps1 read it: UTF-16 has NUL bytes, invalid UTF-8 throws
                byte[] bytes = File.ReadAllBytes(file);
                if (Array.IndexOf(bytes, (byte)0) >= 0) { return null; }
                int skip = bytes.Length >= 3 && bytes[0] == 0xEF && bytes[1] == 0xBB && bytes[2] == 0xBF ? 3 : 0;
                string text = new UTF8Encoding(false, true).GetString(bytes, skip, bytes.Length - skip);
                Dictionary<string, object> settings = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(text);
                object v;
                return settings != null && settings.TryGetValue(key, out v) ? v as string : null;
            }
            catch (ArgumentException) { return null; }
            catch (InvalidOperationException) { return null; }
        }

        ListView localList = new ListView();
        ComboBox providerBox = new ComboBox();
        TextBox baseUrlBox = new TextBox();
        ComboBox cloudModelBox = new ComboBox();
        TextBox keyBox = new TextBox();
        Label currentLabel = new Label();
        Label deciderLabel = new Label();
        TextBox output = new TextBox();
        Candidate selected;
        string savedKeyBlob;

        public PickerForm()
        {
            Text = "Skyrim ModOps 模型選擇器";
            Font = new Font("Microsoft JhengHei UI", 10F);
            ClientSize = new Size(900, 700);
            StartPosition = FormStartPosition.CenterScreen;
            MinimumSize = new Size(760, 600);

            GroupBox local = new GroupBox { Text = "本機模型（自動偵測）", Location = new Point(12, 8), Size = new Size(876, 210), Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right };
            localList.View = View.Details; localList.FullRowSelect = true; localList.MultiSelect = false; localList.HideSelection = false;
            localList.Location = new Point(10, 24); localList.Size = new Size(740, 176); localList.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;
            localList.Columns.Add("來源", 230); localList.Columns.Add("端點", 220); localList.Columns.Add("模型", 280);
            localList.SelectedIndexChanged += delegate { if (localList.SelectedItems.Count == 1) { Select((Candidate)localList.SelectedItems[0].Tag); } };
            Button detect = new Button { Text = "重新偵測", Location = new Point(760, 24), Size = new Size(106, 32), Anchor = AnchorStyles.Top | AnchorStyles.Right };
            detect.Click += delegate { Detect(); };
            local.Controls.Add(localList); local.Controls.Add(detect);

            GroupBox cloud = new GroupBox { Text = "雲端模型（使用您自己的 API 金鑰，可能產生費用）", Location = new Point(12, 224), Size = new Size(876, 150), Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right };
            cloud.Controls.Add(new Label { Text = "供應商", Location = new Point(10, 30), AutoSize = true });
            providerBox.DropDownStyle = ComboBoxStyle.DropDownList; providerBox.Location = new Point(100, 26); providerBox.Size = new Size(220, 28);
            foreach (string[] p in CloudProviders) { providerBox.Items.Add(p[0]); }
            providerBox.SelectedIndexChanged += delegate { baseUrlBox.Text = CloudProviders[providerBox.SelectedIndex][1]; };
            cloud.Controls.Add(new Label { Text = "端點", Location = new Point(340, 30), AutoSize = true });
            baseUrlBox.Location = new Point(390, 26); baseUrlBox.Size = new Size(476, 28); baseUrlBox.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;
            cloud.Controls.Add(new Label { Text = "API 金鑰", Location = new Point(10, 66), AutoSize = true });
            keyBox.UseSystemPasswordChar = true; keyBox.Location = new Point(100, 62); keyBox.Size = new Size(400, 28);
            Button listModels = new Button { Text = "載入模型清單", Location = new Point(510, 60), Size = new Size(130, 32) };
            listModels.Click += delegate { LoadCloudModels(); };
            cloud.Controls.Add(new Label { Text = "模型", Location = new Point(10, 104), AutoSize = true });
            cloudModelBox.Location = new Point(100, 100); cloudModelBox.Size = new Size(540, 28);
            Button useCloud = new Button { Text = "選用此雲端模型", Location = new Point(650, 98), Size = new Size(150, 32) };
            useCloud.Click += delegate { UseCloud(); };
            cloud.Controls.Add(providerBox); cloud.Controls.Add(baseUrlBox); cloud.Controls.Add(keyBox); cloud.Controls.Add(listModels);
            cloud.Controls.Add(cloudModelBox); cloud.Controls.Add(useCloud);

            currentLabel.Location = new Point(12, 382); currentLabel.Size = new Size(876, 24); currentLabel.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;
            deciderLabel.Location = new Point(12, 408); deciderLabel.Size = new Size(876, 24);
            deciderLabel.Text = DeciderDir != null && Directory.Exists(DeciderDir) ? "視覺模型 System-One decider-2b-vision：已安裝（實機測試使用）" : "視覺模型 System-One decider-2b-vision：未找到";

            FlowLayoutPanel buttons = new FlowLayoutPanel { Location = new Point(12, 436), Size = new Size(876, 40), Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right };
            Button test = new Button { Text = "測試連線", Size = new Size(120, 32) }; test.Click += delegate { TestSelected(); };
            Button save = new Button { Text = "儲存為目前模型", Size = new Size(150, 32) }; save.Click += delegate { Save(); };
            Button status = new Button { Text = "執行 status", Size = new Size(120, 32) }; status.Click += delegate { RunModops("status"); };
            Button next = new Button { Text = "執行 next", Size = new Size(120, 32) }; next.Click += delegate { RunModops("next"); };
            Button hardware = new Button { Text = "偵測硬體", Size = new Size(120, 32) }; hardware.Click += delegate { RunModops("hardware"); };
            Button auto = new Button { Text = "全自動更新", Size = new Size(130, 32) };
            auto.Click += delegate {
                if (MessageBox.Show(this, "偵測硬體、檢查 Nexus 更新並執行完整更新流程（安裝、修補、生成、實機測試）。\n需要手動下載的檔案會列出連結，下載後再按一次即可接續。\n\n開始？",
                                    "全自動更新", MessageBoxButtons.OKCancel, MessageBoxIcon.Question) == DialogResult.OK) { RunModops("auto", AfterAuto); }
            };
            buttons.Controls.AddRange(new Control[] { test, save, status, next, hardware, auto });

            output.Multiline = true; output.ReadOnly = true; output.ScrollBars = ScrollBars.Both; output.WordWrap = false;
            output.Font = new Font("Consolas", 9.5F); output.Location = new Point(12, 482); output.Size = new Size(876, 206);
            output.Anchor = AnchorStyles.Top | AnchorStyles.Bottom | AnchorStyles.Left | AnchorStyles.Right;

            Controls.AddRange(new Control[] { local, cloud, currentLabel, deciderLabel, buttons, output });
            providerBox.SelectedIndex = 0;
            LoadConfig();
            Shown += delegate { Detect(); };
        }

        void Log(string text)
        {
            if (InvokeRequired) { BeginInvoke(new Action<string>(Log), text); return; }
            output.AppendText(text.Replace("\n", "\r\n").Replace("\r\r\n", "\r\n") + "\r\n");
        }

        void Select(Candidate c)
        {
            selected = c;
            currentLabel.Text = c == null ? "目前選擇：（無）" : "目前選擇：" + c.Source + "｜" + c.Model + "｜" + c.BaseUrl + (c.Remote ? "（雲端）" : "（本機）");
        }

        void Detect()
        {
            localList.Items.Clear();
            Log("偵測本機模型伺服器…");
            ThreadPool.QueueUserWorkItem(delegate
            {
                int found = 0;
                foreach (string[] server in LocalServers)
                {
                    string baseUrl = "http://127.0.0.1:" + server[1] + "/v1";
                    try
                    {
                        List<string> ids = Net.ModelIds(Net.Request(baseUrl + "/models", "GET", null, null, null, 1500));
                        foreach (string id in ids)
                        {
                            Candidate c = new Candidate { Source = server[0], BaseUrl = baseUrl, Model = id, Remote = false, Provider = "local" };
                            found++;
                            BeginInvoke(new Action(delegate
                            {
                                ListViewItem item = new ListViewItem(new string[] { c.Source, c.BaseUrl, c.Model }) { Tag = c };
                                localList.Items.Add(item);
                            }));
                        }
                    }
                    catch (Exception) { }
                }
                Log(found == 0 ? "沒有偵測到本機模型伺服器（請先啟動 Ollama、LM Studio、TabbyAPI 等）。" : "偵測到 " + found + " 個本機模型。");
            });
        }

        string ProviderName() { return providerBox.SelectedIndex >= 0 ? CloudProviders[providerBox.SelectedIndex][0] : ""; }

        string CloudKey()
        {
            if (keyBox.Text.Length > 0) { return keyBox.Text; }
            if (savedKeyBlob != null) { return Encoding.UTF8.GetString(ProtectedData.Unprotect(Convert.FromBase64String(savedKeyBlob), null, DataProtectionScope.CurrentUser)); }
            return "";
        }

        void LoadCloudModels()
        {
            string baseUrl = baseUrlBox.Text.TrimEnd('/');
            string key = CloudKey(); string provider = ProviderName();
            Log("讀取 " + provider + " 的模型清單…");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    List<string> ids = Net.ModelIds(Net.Request(baseUrl + "/models", "GET", null, key, provider, 15000));
                    ids.Sort(StringComparer.OrdinalIgnoreCase);
                    BeginInvoke(new Action(delegate { cloudModelBox.Items.Clear(); foreach (string id in ids) { cloudModelBox.Items.Add(id); } }));
                    Log("找到 " + ids.Count + " 個模型。");
                }
                catch (Exception ex) { Log("讀取失敗：" + ex.Message); }
            });
        }

        void UseCloud()
        {
            if (cloudModelBox.Text.Trim().Length == 0 || baseUrlBox.Text.Trim().Length == 0) { Log("請先填寫端點並選擇模型。"); return; }
            Select(new Candidate { Source = ProviderName(), BaseUrl = baseUrlBox.Text.Trim().TrimEnd('/'), Model = cloudModelBox.Text.Trim(), Remote = true, Provider = ProviderName() });
        }

        void TestSelected()
        {
            if (selected == null) { Log("請先選擇模型。"); return; }
            Candidate c = selected;
            string key = c.Remote ? CloudKey() : null;
            Log("測試 " + c.Model + " …");
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string body = new JavaScriptSerializer().Serialize(new Dictionary<string, object> {
                        { "model", c.Model }, { "max_tokens", 16 }, { "temperature", 0 },
                        { "messages", new object[] { new Dictionary<string, object> { { "role", "user" }, { "content", "把 Iron Sword 翻成繁體中文，只回答譯名。" } } } } });
                    Stopwatch sw = Stopwatch.StartNew();
                    string reply = Net.Request(c.BaseUrl + "/chat/completions", "POST", body, key, c.Provider, 60000);
                    Dictionary<string, object> root = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(reply);
                    string text = reply;
                    try
                    {
                        System.Collections.ArrayList choices = (System.Collections.ArrayList)root["choices"];
                        Dictionary<string, object> msg = (Dictionary<string, object>)((Dictionary<string, object>)choices[0])["message"];
                        text = Convert.ToString(msg["content"]);
                    }
                    catch (Exception) { }
                    Log("連線成功（" + sw.ElapsedMilliseconds + " ms）：" + text.Trim());
                }
                catch (Exception ex) { Log("連線失敗：" + ex.Message); }
            });
        }

        void Save()
        {
            if (selected == null) { Log("請先選擇模型。"); return; }
            Dictionary<string, object> cfg = new Dictionary<string, object> {
                { "schema", "modops.model-choice.v1" }, { "provider", selected.Provider }, { "source", selected.Source },
                { "base_url", selected.BaseUrl }, { "model", selected.Model }, { "remote", selected.Remote } };
            if (selected.Remote)
            {
                if (keyBox.Text.Length > 0)
                {
                    savedKeyBlob = Convert.ToBase64String(ProtectedData.Protect(Encoding.UTF8.GetBytes(keyBox.Text), null, DataProtectionScope.CurrentUser));
                    keyBox.Text = "";
                }
                if (savedKeyBlob != null) { cfg["api_key_dpapi"] = savedKeyBlob; }
            }
            Directory.CreateDirectory(ConfigDir);
            File.WriteAllText(ConfigPath, new JavaScriptSerializer().Serialize(cfg), new UTF8Encoding(false));
            Log("已儲存：" + ConfigPath + (selected.Remote ? "（金鑰以 Windows DPAPI 加密，只有目前的 Windows 使用者能解開）" : ""));
        }

        void LoadConfig()
        {
            Select(null);
            if (!File.Exists(ConfigPath)) { return; }
            try
            {
                Dictionary<string, object> cfg = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(File.ReadAllText(ConfigPath, Encoding.UTF8));
                object blob;
                if (cfg.TryGetValue("api_key_dpapi", out blob) && blob != null) { savedKeyBlob = blob.ToString(); }
                Select(new Candidate {
                    Source = Convert.ToString(cfg.ContainsKey("source") ? cfg["source"] : ""), BaseUrl = Convert.ToString(cfg["base_url"]),
                    Model = Convert.ToString(cfg["model"]), Remote = cfg.ContainsKey("remote") && Convert.ToBoolean(cfg["remote"]),
                    Provider = Convert.ToString(cfg.ContainsKey("provider") ? cfg["provider"] : "local") });
            }
            catch (Exception ex) { Log("讀取已存設定失敗：" + ex.Message); }
        }

        static string RepoRoot()
        {
            string dir = AppDomain.CurrentDomain.BaseDirectory;
            for (int i = 0; i < 6 && dir != null; i++)
            {
                if (File.Exists(Path.Combine(dir, Path.Combine("tools", "modops.py")))) { return dir; }
                DirectoryInfo parent = Directory.GetParent(dir.TrimEnd('\\'));
                dir = parent == null ? null : parent.FullName;
            }
            return Environment.GetEnvironmentVariable("MODOPS_REPO");
        }

        void AfterAuto(int exitCode)
        {
            if (InvokeRequired) { BeginInvoke(new Action<int>(AfterAuto), exitCode); return; }
            // exit 3: the cycle waits for a person, usually Nexus files that only the website hands out without Premium
            if (exitCode == 3 && MessageBox.Show(this, "有檔案需要從 Nexus 網站手動下載。\n要在瀏覽器開啟這些檔案的頁面嗎？\n下載到「下載」資料夾後，再按一次「全自動更新」即可接續。",
                                                 "需要下載", MessageBoxButtons.YesNo, MessageBoxIcon.Information) == DialogResult.Yes)
            {
                RunModops("open-downloads");
            }
        }

        void RunModops(string command)
        {
            RunModops(command, null);
        }

        void RunModops(string command, Action<int> onExit)
        {
            string root = RepoRoot();
            if (root == null) { Log("找不到 tools\\modops.py（請把本程式放在專案資料夾內，或設定 MODOPS_REPO）。"); return; }
            Log("> python tools\\modops.py " + command);
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    ProcessStartInfo psi = new ProcessStartInfo("python", "-B tools\\modops.py " + command) {
                        WorkingDirectory = root, UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true,
                        CreateNoWindow = true, StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8 };
                    psi.EnvironmentVariables["PYTHONIOENCODING"] = "utf-8";
                    using (Process p = new Process { StartInfo = psi })
                    {
                        // streamed line by line: auto runs for many minutes
                        p.OutputDataReceived += (s, e) => { if (e.Data != null) { Log(e.Data); } };
                        p.ErrorDataReceived += (s, e) => { if (e.Data != null) { Log(e.Data); } };
                        p.Start();
                        p.BeginOutputReadLine();
                        p.BeginErrorReadLine();
                        p.WaitForExit();
                        Log("（結束代碼 " + p.ExitCode + "：" + ExitMeaning(p.ExitCode) + "）");
                        if (onExit != null) { onExit(p.ExitCode); }
                    }
                }
                catch (Exception ex) { Log("執行失敗：" + ex.Message); }
            });
        }

        static string ExitMeaning(int code)
        {
            switch (code)
            {
                case 0: return "完成";
                case 1: return "失敗，請看上方訊息";
                case 2: return "參數錯誤";
                case 3: return "需要你處理（例如手動下載），完成後再執行一次";
                case 4: return "延後（例如你正在使用電腦），稍後再執行";
                case 5: return "還原失敗，請立即查看";
                default: return "未知";
            }
        }

        [STAThread]
        public static void Main()
        {
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.Run(new PickerForm());
        }
    }
}
