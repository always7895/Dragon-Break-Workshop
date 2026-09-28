// The translation model tab (formerly the separate model picker): local OpenAI-compatible servers are detected, cloud
// providers take the user's own key. Writes %APPDATA%\SkyrimModOps\model.json, which tools/modops.py reads.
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
        readonly Label currentLabel = new Label();
        Candidate selected;
        string savedKeyBlob;

        public ModelTab(MainForm host) { this.host = host; }

        public TabPage Page()
        {
            TabPage page = new TabPage(Lang.T("tab.model")) { Padding = Ui.Pd(10), AutoScroll = true };
            GroupBox local = new GroupBox { Text = Lang.T("model.local"), Location = Ui.Pt(10, 8), Size = Ui.Sz(920, 170), Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right };
            localList.View = View.Details; localList.FullRowSelect = true; localList.MultiSelect = false; localList.HideSelection = false;
            localList.Location = Ui.Pt(10, 24); localList.Size = Ui.Sz(760, 136); localList.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;
            // column widths are not part of Control.Scale, so they follow the screen's DPI here
            localList.Columns.Add(Lang.T("model.col.source"), Ui.S(230)); localList.Columns.Add(Lang.T("model.col.endpoint"), Ui.S(220));
            localList.Columns.Add(Lang.T("model.col.model"), Ui.S(280));
            localList.SelectedIndexChanged += delegate { if (localList.SelectedItems.Count == 1) { Select((Candidate)localList.SelectedItems[0].Tag); } };
            Button detect = new Button { Text = Lang.T("model.redetect"), Location = Ui.Pt(780, 24), Size = Ui.Sz(130, 32), Anchor = AnchorStyles.Top | AnchorStyles.Right };
            detect.Click += delegate { Detect(); };
            local.Controls.Add(localList); local.Controls.Add(detect);

            GroupBox cloud = new GroupBox { Text = Lang.T("model.cloud"), Location = Ui.Pt(10, 184), Size = Ui.Sz(920, 150), Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right };
            cloud.Controls.Add(new Label { Text = Lang.T("model.provider"), Location = Ui.Pt(10, 30), AutoSize = true });
            providerBox.DropDownStyle = ComboBoxStyle.DropDownList; providerBox.Location = Ui.Pt(110, 26); providerBox.Size = Ui.Sz(220, 28);
            foreach (string[] p in CloudProviders) { providerBox.Items.Add(p[0].Length > 0 ? p[0] : Lang.T("model.custom")); }
            providerBox.SelectedIndexChanged += delegate { baseUrlBox.Text = CloudProviders[providerBox.SelectedIndex][1]; };
            cloud.Controls.Add(new Label { Text = Lang.T("model.endpoint"), Location = Ui.Pt(345, 30), AutoSize = true });
            baseUrlBox.Location = Ui.Pt(420, 26); baseUrlBox.Size = Ui.Sz(490, 28); baseUrlBox.Anchor = AnchorStyles.Top | AnchorStyles.Left | AnchorStyles.Right;
            cloud.Controls.Add(new Label { Text = Lang.T("model.key"), Location = Ui.Pt(10, 66), AutoSize = true });
            keyBox.UseSystemPasswordChar = true; keyBox.Location = Ui.Pt(110, 62); keyBox.Size = Ui.Sz(400, 28);
            Button listModels = new Button { Text = Lang.T("model.list"), Location = Ui.Pt(520, 60), Size = Ui.Sz(150, 32) };
            listModels.Click += delegate { LoadCloudModels(); };
            cloud.Controls.Add(new Label { Text = Lang.T("model.model"), Location = Ui.Pt(10, 104), AutoSize = true });
            cloudModelBox.Location = Ui.Pt(110, 100); cloudModelBox.Size = Ui.Sz(560, 28);
            Button useCloud = new Button { Text = Lang.T("model.usecloud"), Location = Ui.Pt(680, 98), Size = Ui.Sz(200, 32) };
            useCloud.Click += delegate { UseCloud(); };
            cloud.Controls.AddRange(new Control[] { providerBox, baseUrlBox, keyBox, listModels, cloudModelBox, useCloud });

            currentLabel.Location = Ui.Pt(10, 342); currentLabel.Size = Ui.Sz(920, 24);
            FlowLayoutPanel buttons = new FlowLayoutPanel { Location = Ui.Pt(10, 370), Size = Ui.Sz(920, 40) };
            Button test = new Button { Text = Lang.T("model.test"), AutoSize = true }; test.Click += delegate { TestSelected(); };
            Button save = new Button { Text = Lang.T("model.save"), AutoSize = true }; save.Click += delegate { Save(); };
            buttons.Controls.Add(test); buttons.Controls.Add(save);
            page.Controls.AddRange(new Control[] { local, cloud, currentLabel, buttons });
            providerBox.SelectedIndex = 0;
            LoadConfig();
            page.Enter += delegate { if (localList.Items.Count == 0) { Detect(); } };
            return page;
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
            host.Log(Lang.T("model.detecting"));
            ThreadPool.QueueUserWorkItem(delegate
            {
                int found = 0;
                foreach (string[] server in LocalServers)
                {
                    string baseUrl = "http://127.0.0.1:" + server[1] + "/v1";
                    try
                    {
                        foreach (string id in Net.ModelIds(Net.Request(baseUrl + "/models", "GET", null, null, null, 1500)))
                        {
                            Candidate c = new Candidate { Source = server[0], BaseUrl = baseUrl, Model = id, Remote = false, Provider = "local" };
                            found++;
                            localList.BeginInvoke(new Action(delegate { localList.Items.Add(new ListViewItem(new[] { c.Source, c.BaseUrl, c.Model }) { Tag = c }); }));
                        }
                    }
                    catch (Exception) { }
                }
                host.Log(found == 0 ? Lang.T("model.nonefound") : Lang.F("model.found", found));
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

        void TestSelected()
        {
            if (selected == null) { host.Log(Lang.T("model.pick")); return; }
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
