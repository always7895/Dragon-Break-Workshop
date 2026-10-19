// Consent is written only by the user's Save or Withdraw click. Page loads only ask Python for status.
using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Windows.Forms;

namespace SkyrimModOps
{
    public sealed class AutonomyPage
    {
        readonly MainForm host;
        readonly Dictionary<string, CheckBox> boxes = new Dictionary<string, CheckBox>();
        readonly Dictionary<string, Label> texts = new Dictionary<string, Label>();
        readonly Dictionary<string, Label> translations = new Dictionary<string, Label>();
        readonly Dictionary<string, Label> reasons = new Dictionary<string, Label>();
        Dictionary<string, string> statements;
        FlowLayoutPanel page;
        Label summary;
        Button saveButton, withdrawButton;
        int generation;
        bool rooted;

        public AutonomyPage(MainForm host) { this.host = host; }

        public void Render(FlowLayoutPanel flow, int width)
        {
            page = flow;
            rooted = System.IO.Path.IsPathRooted(Places.Config) && System.IO.Path.IsPathRooted(AutonomyConsent.Path);
            int inner = width - Ui.S(40);
            FlowLayoutPanel card = Theme.Card(flow, Lang.T("nav.autonomy"), width);
            card.Controls.Add(Theme.Muted(Lang.T("autonomy.intro"), inner));
            summary = Theme.Line(Lang.T("state.running"), Theme.Text, inner);
            card.Controls.Add(summary);
            if (!rooted) { card.Controls.Add(Theme.Line(Lang.T("autonomy.path"), Theme.Text, inner)); }
            foreach (string name in AutonomyConsent.Names)
            {
                FlowLayoutPanel consent = Theme.Card(flow, name, width);
                texts[name] = Theme.Line("", Theme.Text, inner);
                translations[name] = Theme.Muted("", inner);
                reasons[name] = Theme.Muted("STATUS_UNREADABLE", inner);
                CheckBox box = new CheckBox { Text = Lang.F("autonomy.confirm", name), Checked = false,
                    Enabled = false, AutoSize = true, ForeColor = Theme.Text, Margin = Ui.Pd(0, 4, 0, 4) };
                boxes[name] = box;
                consent.Controls.Add(texts[name]); consent.Controls.Add(translations[name]);
                consent.Controls.Add(box); consent.Controls.Add(reasons[name]);
            }
            FlowLayoutPanel actions = Theme.Card(flow, "", width);
            FlowLayoutPanel row = Theme.Row();
            saveButton = Theme.Secondary(Lang.T("autonomy.save"));
            saveButton.Enabled = false;
            withdrawButton = Theme.Secondary(Lang.T("autonomy.withdraw"));
            withdrawButton.Enabled = rooted;
            Button refreshButton = Theme.Secondary(Lang.T("autonomy.refresh"));
            saveButton.Click += delegate {
                host.ConsentClicked();
                if (!rooted || statements == null || !saveButton.Enabled) { return; }
                try {
                    HashSet<string> granted = new HashSet<string>(StringComparer.Ordinal);
                    foreach (string name in AutonomyConsent.Names) { if (boxes[name].Checked) { granted.Add(name); } }
                    AutonomyConsent.Save(AutonomyConsent.Path, AutonomyConsent.Build(statements, granted, DateTime.UtcNow));
                    Refresh();
                } catch (Exception ex) { Refuse(Lang.T("autonomy.write_failed") + ex.Message); }
            };
            withdrawButton.Click += delegate {
                host.ConsentClicked();
                if (!rooted) { return; }
                try {
                    AutonomyConsent.Save(AutonomyConsent.Path, AutonomyConsent.Withdraw());
                    Refresh();
                } catch (Exception ex) { Refuse(Lang.T("autonomy.write_failed") + ex.Message); }
            };
            refreshButton.Click += delegate { Refresh(); };
            row.Controls.Add(saveButton); row.Controls.Add(withdrawButton); row.Controls.Add(refreshButton);
            actions.Controls.Add(row);
            Refresh();
        }

        void Refuse(string message)
        {
            statements = null;
            saveButton.Enabled = false;
            foreach (CheckBox box in boxes.Values) { box.Checked = false; box.Enabled = false; }
            foreach (Label label in reasons.Values) { label.Text = "STATUS_UNREADABLE"; }
            summary.Text = message;
            // Withdrawal never depends on Python, statement availability or grant validity.
            withdrawButton.Enabled = rooted;
        }

        void Refresh()
        {
            int ticket = ++generation;
            Refuse(Lang.T("state.running"));
            string file = System.IO.Path.Combine(System.IO.Path.GetTempPath(), "modops-autonomy-" + Guid.NewGuid().ToString("N") + ".json");
            try
            {
                bool started = host.RunModops("autonomy-status --json \"" + file + "\"", delegate(int code) {
                    try {
                        if (ticket != generation || page.IsDisposed || page.Parent == null) { return; }
                        if (code != 0 && code != 2) { throw new InvalidDataException(); }
                        Dictionary<string, object> status;
                        using (FileStream stream = File.OpenRead(file))
                        using (MemoryStream bytes = new MemoryStream())
                        {
                            byte[] buffer = new byte[4096];
                            int count;
                            while ((count = stream.Read(buffer, 0, buffer.Length)) != 0)
                            {
                                if (bytes.Length + count > 65536) { throw new InvalidDataException(); }
                                bytes.Write(buffer, 0, count);
                            }
                            status = Json.ParseStrictObject(bytes.ToArray(), 65536, 12, 2048);
                        }
                        Display(status);
                    } catch (Exception) { if (ticket == generation && !page.IsDisposed) { Refuse(Lang.T("autonomy.unreadable")); } }
                    finally { DeleteStatus(file); }
                });
                if (!started) { DeleteStatus(file); Refuse(Lang.T("busy") + " " + Lang.T("autonomy.unreadable")); }
            }
            catch (Exception) { DeleteStatus(file); Refuse(Lang.T("autonomy.unreadable")); }
        }

        static void DeleteStatus(string path)
        {
            try { File.Delete(path); } catch (IOException) { } catch (UnauthorizedAccessException) { }
        }

        void Display(Dictionary<string, object> status)
        {
            Dictionary<string, string> verified = AutonomyConsent.Statements(status);
            Dictionary<string, AutonomyConsent.State> states = AutonomyConsent.InitialState(status);
            Dictionary<string, object> paths = AutonomyConsent.Object(status, "code_paths");
            Dictionary<string, object> limits = AutonomyConsent.Object(status, "limits");
            object bound;
            if (paths == null || limits == null || !status.TryGetValue("amendment_bound", out bound) || !(bound is bool))
            { throw new FormatException(); }
            List<string> lines = new List<string> { "AUTONOMY=" + Json.Str(status, "autonomy"),
                "amendment_bound=" + ((bool)bound ? "true" : "false") + " (" + Json.Str(status, "amendment_reason") + ")" };
            foreach (string name in new[] { "autopilot", "automated_review", "network_capture", "observed_launch", "localization_admission" })
            {
                Dictionary<string, object> path = AutonomyConsent.Object(paths, name);
                object honoured;
                if (path == null || !path.TryGetValue("honoured", out honoured) || !(honoured is bool)) { throw new FormatException(); }
                lines.Add(name + ": " + Lang.T((bool)honoured ? "autonomy.honoured" : "autonomy.not_honoured") + " (" + Json.Str(path, "reason") + ")");
            }
            foreach (string name in new[] { "consent", "amendment_bound", "ledger", "bundle_stamp" })
            {
                string limit = Json.Str(limits, name);
                if (limit.Length == 0) { throw new FormatException(); }
                lines.Add(limit);
            }
            summary.Text = string.Join("\n\n", lines.ToArray());
            foreach (string name in AutonomyConsent.Names)
            {
                texts[name].Text = verified[name];
                translations[name].Text = Lang.T("autonomy.translation") + AutonomyConsent.Translation(AutonomyConsent.StatementHash(verified[name]));
                boxes[name].Checked = states[name].Checked;
                boxes[name].Enabled = rooted;
                reasons[name].Text = states[name].Reason;
            }
            statements = verified;
            saveButton.Enabled = rooted;
        }
    }
}
