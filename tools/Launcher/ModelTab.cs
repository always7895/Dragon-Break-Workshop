// The models page: the text model the toolkit translates with (local servers found on their usual ports, any local endpoint,
// a cloud provider with the user's own key, the Claude subscription through the official Claude Code CLI, or a Google account
// through the official Gemini CLI; saved to %APPDATA%\SkyrimModOps\model.json, which tools/modops.py reads) and
// the System-One vision model runtime QA drives the game with.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Net;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace SkyrimModOps
{
    public class Candidate
    {
        public string Source, BaseUrl, Model, Provider;
        public bool Remote;
    }

    public static class Net
    {
        public static string Request(string url, string method, string body, string apiKey, string provider, int timeoutMs)
        {
            HttpWebRequest req = (HttpWebRequest)WebRequest.Create(url);
            req.Method = method; req.Timeout = timeoutMs; req.ReadWriteTimeout = timeoutMs; req.Proxy = null;
            req.UserAgent = "skyrim-modops-launcher/1";
            if (!string.IsNullOrEmpty(apiKey))
            {
                req.Headers["Authorization"] = "Bearer " + apiKey;
                if (provider == "Anthropic") { req.Headers["x-api-key"] = apiKey; req.Headers["anthropic-version"] = "2023-06-01"; }
            }
            if (body != null)
            {
                byte[] data = Encoding.UTF8.GetBytes(body);
                req.ContentType = "application/json"; req.ContentLength = data.Length;
                using (Stream s = req.GetRequestStream()) { s.Write(data, 0, data.Length); }
            }
            using (HttpWebResponse resp = (HttpWebResponse)req.GetResponse())
            using (StreamReader reader = new StreamReader(resp.GetResponseStream(), Encoding.UTF8)) { return reader.ReadToEnd(); }
        }

        public static List<string> ModelIds(string json)
        {
            List<string> ids = new List<string>();
            Dictionary<string, object> root = new JavaScriptSerializer { MaxJsonLength = int.MaxValue }.Deserialize<Dictionary<string, object>>(json);
            foreach (string listKey in new[] { "data", "models" })
            {
                object list;
                if (ids.Count > 0 || root == null || !root.TryGetValue(listKey, out list) || !(list is System.Collections.ArrayList)) { continue; }
                foreach (object item in (System.Collections.ArrayList)list)
                {
                    Dictionary<string, object> m = item as Dictionary<string, object>;
                    object id;
                    if (m != null && m.TryGetValue(listKey == "data" ? "id" : "name", out id) && id != null) { ids.Add(id.ToString()); }
                }
            }
            return ids;
        }
    }

    public class ModelTab
    {
        // Local OpenAI-compatible servers probed on 127.0.0.1 (name, port): their well-known default ports.
        static readonly string[][] LocalServers = {
            new[] { "Ollama", "11434" }, new[] { "LM Studio", "1234" }, new[] { "TabbyAPI / text-generation-webui", "5000" },
            new[] { "KoboldCpp", "5001" }, new[] { "vLLM", "8000" }, new[] { "llama.cpp / LocalAI", "8080" }, new[] { "Jan", "1337" } };
        static readonly string[][] CloudProviders = {
            new[] { "OpenAI", "https://api.openai.com/v1" }, new[] { "Anthropic", "https://api.anthropic.com/v1" },
            new[] { "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai" },
            new[] { "OpenRouter", "https://openrouter.ai/api/v1" }, new[] { "DeepSeek", "https://api.deepseek.com/v1" },
            new[] { "Groq", "https://api.groq.com/openai/v1" }, new[] { "", "" } };
        static string ConfigPath { get { return Path.Combine(Places.Config, "model.json"); } }

        readonly MainForm host;
        readonly ListView localList = new ListView();
        readonly ComboBox providerBox = new ComboBox();
        readonly TextBox baseUrlBox = new TextBox();
        readonly ComboBox cloudModelBox = new ComboBox();
        readonly TextBox keyBox = new TextBox();
        readonly TextBox customBox = new TextBox();
        readonly ComboBox claudeModelBox = new ComboBox();
        readonly CheckBox attestBox = new CheckBox();
        readonly ComboBox geminiModelBox = new ComboBox();
        readonly Label currentLabel = new Label();
        readonly Label sidecarLabel = new Label();
        volatile bool checkingSidecar;
        Candidate selected;
        string savedKeyBlob;

        public ModelTab(MainForm host) { this.host = host; }

        public void Render(FlowLayoutPanel flow, int width)
        {
            int inner = width - Ui.S(40);
            FlowLayoutPanel text = Theme.Card(flow, Lang.T("model.text"), width);
            text.Controls.Add(Theme.Muted(Lang.T("model.text.intro"), inner));
            currentLabel.AutoSize = true; currentLabel.ForeColor = Theme.Text; currentLabel.Font = new Font(Theme.FontName, 10F, FontStyle.Bold);
            currentLabel.MaximumSize = new Size(inner, 0); currentLabel.Margin = Ui.Pd(0, 0, 0, 8); currentLabel.Tag = "flex";
            text.Controls.Add(currentLabel);

            text.Controls.Add(Section(Lang.T("model.local")));
            localList.View = View.Details; localList.FullRowSelect = true; localList.MultiSelect = false; localList.HideSelection = false;
            localList.Size = new Size(inner, Ui.S(150)); localList.BorderStyle = BorderStyle.FixedSingle; localList.Tag = "flex";
            localList.Columns.Add(Lang.T("model.col.source"), Ui.S(230)); localList.Columns.Add(Lang.T("model.col.endpoint"), Ui.S(240));
            localList.Columns.Add(Lang.T("model.col.model"), Math.Max(Ui.S(200), inner - Ui.S(480)));
            localList.SelectedIndexChanged += delegate { if (localList.SelectedItems.Count == 1) { Select((Candidate)localList.SelectedItems[0].Tag); } };
            text.Controls.Add(localList);
            FlowLayoutPanel localRow = Theme.Row();
            Button detect = Theme.Secondary(Lang.T("model.redetect"));
            detect.Click += delegate { Detect(); };
            customBox.Width = Math.Max(Ui.S(140), Math.Min(Ui.S(300), inner - Ui.S(400))); customBox.Text = "http://127.0.0.1:"; customBox.Tag = "flex";
            Button probe = Theme.Secondary(Lang.T("model.probe"));
            probe.Click += delegate { Probe(customBox.Text.Trim().TrimEnd('/'), Lang.T("model.customsrc")); };
            localRow.Controls.Add(detect);
            localRow.Controls.Add(new Label { Text = Lang.T("model.custom.local"), AutoSize = true, ForeColor = Theme.Text, Margin = Ui.Pd(12, 8, 6, 0) });
            localRow.Controls.Add(customBox); localRow.Controls.Add(probe);
            text.Controls.Add(localRow);

            text.Controls.Add(Section(Lang.T("model.cloud")));
            FlowLayoutPanel cloudRow = Theme.Row();
            providerBox.DropDownStyle = ComboBoxStyle.DropDownList; providerBox.Width = Ui.S(200);
            foreach (string[] p in CloudProviders) { providerBox.Items.Add(p[0].Length > 0 ? p[0] : Lang.T("model.custom")); }
            providerBox.SelectedIndexChanged += delegate { baseUrlBox.Text = CloudProviders[providerBox.SelectedIndex][1]; };
            baseUrlBox.Width = Math.Max(Ui.S(260), inner - Ui.S(260)); baseUrlBox.Tag = "flex";
            cloudRow.Controls.Add(providerBox); cloudRow.Controls.Add(baseUrlBox);
            text.Controls.Add(cloudRow);
            FlowLayoutPanel keyRow = Theme.Row();
            keyBox.UseSystemPasswordChar = true; keyBox.Width = Math.Max(Ui.S(140), Math.Min(Ui.S(320), inner - Ui.S(260))); keyBox.Tag = "flex";
            Button listModels = Theme.Secondary(Lang.T("model.list"));
            listModels.Click += delegate { LoadCloudModels(); };
            keyRow.Controls.Add(new Label { Text = Lang.T("model.key"), AutoSize = true, ForeColor = Theme.Text, Margin = Ui.Pd(0, 8, 6, 0) });
            keyRow.Controls.Add(keyBox); keyRow.Controls.Add(listModels);
            text.Controls.Add(keyRow);
            FlowLayoutPanel useRow = Theme.Row();
            cloudModelBox.Width = Math.Max(Ui.S(160), Math.Min(Ui.S(420), inner - Ui.S(240))); cloudModelBox.Tag = "flex";
            Button useCloud = Theme.Secondary(Lang.T("model.usecloud"));
            useCloud.Click += delegate { UseCloud(); };
            useRow.Controls.Add(cloudModelBox); useRow.Controls.Add(useCloud);
            text.Controls.Add(useRow);

            text.Controls.Add(Section(Lang.T("model.claude")));
            text.Controls.Add(Theme.Muted(Lang.T("model.claude.intro"), inner));
            // The full statement wraps in a label (a CheckBox does not wrap); the short box below it confirms it.
            text.Controls.Add(Theme.Line(Lang.T("model.claude.attest"), Theme.Text, inner));
            // Starts unchecked on every visit: saving the subscription always takes a fresh statement.
            attestBox.Text = Lang.T("model.claude.attestbox"); attestBox.Checked = false; attestBox.AutoSize = true; attestBox.ForeColor = Theme.Text;
            attestBox.Margin = Ui.Pd(0, 2, 0, 4);
            text.Controls.Add(attestBox);
            FlowLayoutPanel claudeRow = Theme.Row();
            claudeModelBox.DropDownStyle = ComboBoxStyle.DropDownList; claudeModelBox.Width = Ui.S(140);
            foreach (string m in ClaudeSubscription.Models) { claudeModelBox.Items.Add(m); }
            claudeModelBox.SelectedIndex = 0;
            Button checkClaude = Theme.Secondary(Lang.T("model.claude.check"));
            checkClaude.Click += delegate { CheckClaude(); };
            Button useClaude = Theme.Secondary(Lang.T("model.claude.use"));
            useClaude.Click += delegate { UseClaude(); };
            claudeRow.Controls.Add(claudeModelBox); claudeRow.Controls.Add(checkClaude); claudeRow.Controls.Add(useClaude);
            text.Controls.Add(claudeRow);

            text.Controls.Add(Section(Lang.T("model.gemini")));
            text.Controls.Add(Theme.Muted(Lang.T("model.gemini.intro"), inner));
            FlowLayoutPanel geminiRow = Theme.Row();
            geminiModelBox.DropDownStyle = ComboBoxStyle.DropDownList; geminiModelBox.Width = Ui.S(140);
            foreach (string m in GeminiSubscription.Models) { geminiModelBox.Items.Add(m); }
            geminiModelBox.SelectedIndex = 0;
            Button checkGemini = Theme.Secondary(Lang.T("model.gemini.check"));
            checkGemini.Click += delegate { CheckGemini(); };
            Button useGemini = Theme.Secondary(Lang.T("model.gemini.use"));
            useGemini.Click += delegate { UseGemini(); };
            geminiRow.Controls.Add(geminiModelBox); geminiRow.Controls.Add(checkGemini); geminiRow.Controls.Add(useGemini);
            text.Controls.Add(geminiRow);
            // Codex stays a statement only: nothing to pick until a Codex adapter's isolation is qualified.
            text.Controls.Add(Theme.Muted(Lang.T("model.codex.none"), inner));

            FlowLayoutPanel buttons = Theme.Row();
            buttons.Margin = Ui.Pd(0, 14, 0, 0);
            Button save = Theme.Primary(Lang.T("model.save")); save.Click += delegate { Save(); };
            Button test = Theme.Secondary(Lang.T("model.test")); test.Click += delegate { TestSelected(); };
            buttons.Controls.Add(save); buttons.Controls.Add(test);
            text.Controls.Add(buttons);
            providerBox.SelectedIndex = 0;
            LoadConfig();
            Detect();

            FlowLayoutPanel vision = Theme.Card(flow, Lang.T("model.vision"), width);
            vision.Controls.Add(Theme.Muted(Lang.T("model.vision.intro"), inner));
            Settings s = Settings.Load();
            string dir = s.SystemOneDir;
            bool hasDir = dir.Length > 0 && Directory.Exists(dir);
            bool hasFolder, hasModel, hasProjector;
            Settings.SystemOneParts(dir, out hasFolder, out hasModel, out hasProjector);
            bool urlOk = s.SystemOneUrl.Length == 0 || SystemOneUrl.Normalize(s.SystemOneUrl) != null;
            List<string> missing = new List<string>();
            if (!hasFolder) { missing.Add(Lang.T("model.vision.nomodels")); }
            else
            {
                if (!hasModel) { missing.Add(Lang.T("model.vision.nomodel")); }
                if (!hasProjector) { missing.Add(Lang.T("model.vision.noprojector")); }
            }
            vision.Controls.Add(Theme.Line("●  " + Lang.T("model.vision.dir") + "：" + (dir.Length > 0 ? dir : Lang.T("missing")), hasDir ? Theme.Good : Theme.Grey, inner));
            vision.Controls.Add(Theme.Line("●  " + Lang.T("model.vision.models") + (missing.Count > 0 ? "：" + string.Join("、", missing.ToArray()) : ""),
                                           hasFolder && hasModel && hasProjector ? Theme.Good : Theme.Grey, inner));
            vision.Controls.Add(Theme.Line("●  " + Lang.T("model.vision.url") + "：" + (s.SystemOneUrl.Length > 0 ? s.SystemOneUrl : SystemOneUrl.Default + "（" + Lang.T("model.vision.default") + "）"),
                                           urlOk ? Theme.Good : Theme.Bad, inner));
            sidecarLabel.AutoSize = true; sidecarLabel.ForeColor = Theme.Text; sidecarLabel.MaximumSize = new Size(inner, 0); sidecarLabel.Margin = Ui.Pd(0, 4, 0, 4); sidecarLabel.Tag = "flex";
            sidecarLabel.Text = "";
            vision.Controls.Add(sidecarLabel);
            FlowLayoutPanel visionRow = Theme.Row();
            Button pick = Theme.Secondary(Lang.T("model.vision.pick"));
            pick.Click += delegate
            {
                using (FolderBrowserDialog d = new FolderBrowserDialog { SelectedPath = dir })
                {
                    if (d.ShowDialog() != DialogResult.OK) { return; }
                    Settings current = Settings.Load();
                    if (current.Invalid) { host.Log(Lang.T("settings.invalid") + Places.SettingsFile); return; }
                    current.SystemOneDir = d.SelectedPath;
                    current.Save();
                    host.ShowPage("models");
                }
            };
            // Reads the sidecar's status through the client; it never starts, stops or kills the server (the card says so).
            Button check = Theme.Secondary(Lang.T("model.vision.check"));
            check.Click += delegate { CheckSidecar(); };
            Button qa = Theme.Secondary(Lang.T("model.vision.qa"));
            qa.Click += delegate { host.ShowPage("qa"); };
            visionRow.Controls.Add(pick); visionRow.Controls.Add(check); visionRow.Controls.Add(qa);
            vision.Controls.Add(visionRow);
            vision.Controls.Add(Theme.Muted(Lang.T("model.vision.check.note"), inner));
        }

        // Runs `python tools\system_one_client.py status` through the bounded child-process path (SystemOneSidecar: its own kill-on-close job, at most 20 s) and
        // shows ready or unavailable with the server's model_path. It starts, stops and kills nothing of the sidecar and sends no image.
        void CheckSidecar()
        {
            string python = host.PythonExe, root = Places.Root;
            if (python == null) { host.Log(Lang.T("check.python") + "：" + Lang.T("notfound")); host.ShowLog(); return; }
            if (root == null) { host.Log("toolkit: " + Lang.T("notfound")); host.ShowLog(); return; }
            if (Settings.Load().Invalid) { host.Log(Lang.T("settings.invalid") + Places.SettingsFile); host.ShowLog(); return; }
            if (checkingSidecar) { return; }   // one check at a time
            checkingSidecar = true;
            string settingsFile = Places.SettingsFile;
            host.Log(Lang.T("model.vision.checking"));
            sidecarLabel.Text = Lang.T("model.vision.checking");
            ThreadPool.QueueUserWorkItem(delegate
            {
                string text;
                try { text = SystemOneSidecar.Run(python, root, settingsFile).Text(); }
                catch (Exception ex) { text = Lang.T("model.fail") + ex.Message; }
                finally { checkingSidecar = false; }
                host.Log(text);
                try { if (sidecarLabel.IsHandleCreated && !sidecarLabel.IsDisposed) { sidecarLabel.BeginInvoke(new Action(delegate { sidecarLabel.Text = text; })); } }
                catch (Exception) { }
            });
        }

        static Label Section(string text)
        {
            return new Label { Text = text, AutoSize = true, ForeColor = Theme.Text, Font = new Font(Theme.FontName, 10F, FontStyle.Bold), Margin = Ui.Pd(0, 12, 0, 4) };
        }

        void Select(Candidate c)
        {
            selected = c;
            currentLabel.Text = Lang.T("model.current") + (c == null ? Lang.T("model.none")
                : c.Source + "｜" + c.Model + "｜" + c.BaseUrl + (c.Remote ? Lang.T("model.cloudtag") : Lang.T("model.localtag")));
        }

        void Detect()
        {
            localList.Items.Clear();
            foreach (string[] server in LocalServers) { Probe("http://127.0.0.1:" + server[1] + "/v1", server[0]); }
        }

        // Lists the models an OpenAI-compatible endpoint serves; only loopback addresses count as local.
        void Probe(string baseUrl, string source)
        {
            Uri uri;
            if (!Uri.TryCreate(baseUrl, UriKind.Absolute, out uri) || !uri.IsLoopback) { host.Log(Lang.T("model.notlocal")); return; }
            if (!baseUrl.EndsWith("/v1")) { baseUrl += "/v1"; }
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    foreach (string id in Net.ModelIds(Net.Request(baseUrl + "/models", "GET", null, null, null, 1500)))
                    {
                        Candidate c = new Candidate { Source = source, BaseUrl = baseUrl, Model = id, Remote = false, Provider = "local" };
                        if (localList.IsHandleCreated) { localList.BeginInvoke(new Action(delegate { localList.Items.Add(new ListViewItem(new[] { c.Source, c.BaseUrl, c.Model }) { Tag = c }); })); }
                    }
                }
                catch (Exception) { if (source == Lang.T("model.customsrc")) { host.Log(Lang.T("model.fail") + baseUrl); } }
            });
        }

        string ProviderName() { return providerBox.SelectedIndex >= 0 ? CloudProviders[providerBox.SelectedIndex][0] : ""; }

        string CloudKey()
        {
            if (keyBox.Text.Length > 0) { return keyBox.Text; }
            return savedKeyBlob != null ? LauncherState.Unprotect(savedKeyBlob) ?? "" : "";
        }

        void LoadCloudModels()
        {
            string baseUrl = baseUrlBox.Text.TrimEnd('/'), key = CloudKey(), provider = ProviderName();
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    List<string> ids = Net.ModelIds(Net.Request(baseUrl + "/models", "GET", null, key, provider, 15000));
                    ids.Sort(StringComparer.OrdinalIgnoreCase);
                    cloudModelBox.BeginInvoke(new Action(delegate { cloudModelBox.Items.Clear(); foreach (string id in ids) { cloudModelBox.Items.Add(id); } }));
                    host.Log(Lang.F("model.found", ids.Count));
                }
                catch (Exception ex) { host.Log(Lang.T("model.fail") + ex.Message); }
            });
        }

        void UseCloud()
        {
            if (cloudModelBox.Text.Trim().Length == 0 || baseUrlBox.Text.Trim().Length == 0) { host.Log(Lang.T("model.fill")); return; }
            string name = ProviderName().Length > 0 ? ProviderName() : "custom";
            Select(new Candidate { Source = name, BaseUrl = baseUrlBox.Text.Trim().TrimEnd('/'), Model = cloudModelBox.Text.Trim(), Remote = true, Provider = name });
        }

        void UseClaude()
        {
            if (!attestBox.Checked) { host.Log(Lang.T("model.claude.needattest")); return; }
            Select(new Candidate { Source = "Claude subscription", BaseUrl = ClaudeSubscription.Endpoint, Model = (string)claudeModelBox.SelectedItem,
                                   Remote = true, Provider = "claude-subscription" });
        }

        // Reads the CLI's sign-in state only; never a model request, never a sign-in.
        void CheckClaude()
        {
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string exe = ClaudeSubscription.FindExe();
                    if (exe == null) { host.Log(Lang.T("claude.missing")); return; }
                    string problem;
                    Dictionary<string, object> s = ClaudeSubscription.ReadStatus(exe, out problem);
                    host.Log(problem == null ? Lang.F("model.claude.ok", Json.Str(s, "subscriptionType")) : Lang.T(problem));
                }
                catch (Exception ex) { host.Log(Lang.T("model.fail") + ex.Message); }
            });
        }

        void UseGemini()
        {
            Select(new Candidate { Source = "Gemini (Google account)", BaseUrl = GeminiSubscription.Endpoint, Model = (string)geminiModelBox.SelectedItem,
                                   Remote = true, Provider = "gemini-subscription" });
        }

        // modops.py gemini-status writes the locked settings into the toolkit's Gemini home and reports; it starts no CLI,
        // sends nothing and never signs in, and a saved sign-in it finds is reported as unverified.
        void CheckGemini()
        {
            host.ShowLog();
            host.RunModops("gemini-status", null);
        }

        void TestSelected()
        {
            if (selected == null) { host.Log(Lang.T("model.pick")); return; }
            if (selected.Provider == "claude-subscription") { CheckClaude(); return; }
            if (selected.Provider == "gemini-subscription") { CheckGemini(); return; }
            Candidate c = selected;
            string key = c.Remote ? CloudKey() : null;
            ThreadPool.QueueUserWorkItem(delegate
            {
                try
                {
                    string body = new JavaScriptSerializer().Serialize(new Dictionary<string, object> {
                        { "model", c.Model }, { "max_tokens", 16 }, { "temperature", 0 },
                        { "messages", new object[] { new Dictionary<string, object> { { "role", "user" }, { "content", Lang.T("model.prompt") } } } } });
                    Stopwatch sw = Stopwatch.StartNew();
                    string reply = Net.Request(c.BaseUrl + "/chat/completions", "POST", body, key, c.Provider, 60000);
                    string text = reply;
                    try
                    {
                        Dictionary<string, object> root = new JavaScriptSerializer().Deserialize<Dictionary<string, object>>(reply);
                        System.Collections.ArrayList choices = (System.Collections.ArrayList)root["choices"];
                        text = Convert.ToString(((Dictionary<string, object>)((Dictionary<string, object>)choices[0])["message"])["content"]);
                    }
                    catch (Exception) { }
                    host.Log(Lang.F("model.ok", sw.ElapsedMilliseconds) + text.Trim());
                }
                catch (Exception ex) { host.Log(Lang.T("model.fail") + ex.Message); }
            });
        }

        void Save()
        {
            if (selected == null) { host.Log(Lang.T("model.pick")); return; }
            if (selected.Provider == "claude-subscription")
            {
                if (!attestBox.Checked) { host.Log(Lang.T("model.claude.needattest")); return; }
                Json.WriteObject(ConfigPath, ClaudeSubscription.Choice(selected.Model, attestBox.Checked, DateTime.UtcNow));
                host.Log(Lang.T("model.saved") + ConfigPath);
                return;
            }
            if (selected.Provider == "gemini-subscription")  // never with the cloud key below
            {
                Json.WriteObject(ConfigPath, GeminiSubscription.Choice(selected.Model));
                host.Log(Lang.T("model.saved") + ConfigPath);
                return;
            }
            Dictionary<string, object> cfg = new Dictionary<string, object> {
                { "schema", "modops.model-choice.v1" }, { "provider", selected.Provider }, { "source", selected.Source },
                { "base_url", selected.BaseUrl }, { "model", selected.Model }, { "remote", selected.Remote } };
            if (selected.Remote)
            {
                if (keyBox.Text.Length > 0) { savedKeyBlob = LauncherState.Protect(keyBox.Text); keyBox.Text = ""; }
                if (savedKeyBlob != null) { cfg["api_key_dpapi"] = savedKeyBlob; }
            }
            Json.WriteObject(ConfigPath, cfg);
            host.Log(Lang.T("model.saved") + ConfigPath);
        }

        void LoadConfig()
        {
            Select(null);
            Dictionary<string, object> cfg = Json.ReadObject(ConfigPath);
            if (cfg == null || !cfg.ContainsKey("base_url") || !cfg.ContainsKey("model")) { return; }
            object blob;
            if (cfg.TryGetValue("api_key_dpapi", out blob) && blob != null) { savedKeyBlob = blob.ToString(); }
            Select(new Candidate {
                Source = Json.Str(cfg, "source"), BaseUrl = Json.Str(cfg, "base_url"), Model = Json.Str(cfg, "model"),
                Remote = cfg.ContainsKey("remote") && Convert.ToBoolean(cfg["remote"]),
                Provider = Json.Str(cfg, "provider").Length > 0 ? Json.Str(cfg, "provider") : "local" });
        }
    }
}
