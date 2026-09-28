// The mod advisor page: paste a Nexus mod, get the facts and the verdict tools/modops.py mod-check derives from them, then
// act on its recommendation: install through the full update cycle (QA profile, synced to the main profile only after QA
// passes), check each missing requirement first, enable a mod MO2 already has, or prepare a separate trial profile. No model
// decides anything here; every reason comes from code.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Text.RegularExpressions;
using System.Windows.Forms;

namespace SkyrimModOps
{
    public partial class MainForm
    {
        string advisorInput = "";
        Dictionary<string, object> advisorResult;
        string advisorList;

        void AdvisorPage(FlowLayoutPanel flow, int width)
        {
            FlowLayoutPanel ask = Theme.Card(flow, Lang.T("advisor.ask"), width);
            ask.Controls.Add(Theme.Muted(Lang.T("advisor.intro"), width - Ui.S(40)));
            FlowLayoutPanel row = Theme.Row();
            TextBox box = new TextBox { Width = Math.Min(Ui.S(620), width - Ui.S(200)), Text = advisorInput, Tag = "flex" };
            Button check = Theme.Primary(Lang.T("advisor.check"));
            check.Click += delegate { RunAdvisor(box.Text); };
            box.KeyDown += (s, e) => { if (e.KeyCode == Keys.Enter) { e.SuppressKeyPress = true; RunAdvisor(box.Text); } };
            row.Controls.Add(box); row.Controls.Add(check);
            ask.Controls.Add(row);
            if (advisorResult != null) { AdvisorResult(flow, width, advisorResult); }
        }

        void RunAdvisor(string input)
        {
            // only what a Nexus URL or a mod number holds: nothing that could end or add a command-line argument
            advisorInput = Regex.Replace(input ?? "", @"[^A-Za-z0-9:/?=&._%#-]", "");
            if (advisorInput.Length == 0) { return; }
            string dir = Path.Combine(Places.Data, "advisor");
            Directory.CreateDirectory(dir);
            string stamp = DateTime.UtcNow.ToString("yyyyMMddTHHmmssZ");
            string json = Path.Combine(dir, stamp + ".json");
            string list = Path.Combine(dir, stamp + "-list.json");
            advisorResult = null;
            RunModops("mod-check \"" + advisorInput + "\" --json \"" + json + "\" --list-out \"" + list + "\"", delegate(int code)
            {
                if (code == 0) { advisorResult = Json.ReadObject(json); advisorList = list; } else { ShowLog(); }
                ShowPage("advisor");
            });
        }

        void AdvisorResult(FlowLayoutPanel flow, int width, Dictionary<string, object> r)
        {
            int inner = width - Ui.S(40);
            Dictionary<string, object> mod = r["mod"] as Dictionary<string, object> ?? new Dictionary<string, object>();
            string verdict = Json.Str(r, "verdict"), rec = Json.Str(r, "recommendation");
            FlowLayoutPanel card = Theme.Card(flow, Json.Str(mod, "name"), width);
            FlowLayoutPanel head = Theme.Row();
            Color color = verdict == "OK" ? Theme.Good : verdict == "CAUTION" ? Theme.Warn : Theme.Bad;
            head.Controls.Add(Theme.Badge(Lang.T("verdict." + verdict), color));
            head.Controls.Add(new Label { Text = Json.Str(mod, "category") + "  ·  " + Json.Str(mod, "author") + "  ·  " + Json.Str(mod, "updated").Split('T')[0],
                                          AutoSize = true, ForeColor = Theme.Grey, Margin = Ui.Pd(0, 8, 0, 0) });
            card.Controls.Add(head);
            string summary = Json.Str(mod, "summary");
            if (summary.Length > 0) { card.Controls.Add(Theme.Muted(summary, inner)); }
            foreach (Dictionary<string, object> reason in Items(r, "reasons"))
            {
                string level = Json.Str(reason, "level");
                Color c = level == "block" ? Theme.Bad : level == "caution" ? Theme.Warn : Theme.Good;
                card.Controls.Add(Theme.Line((level == "info" ? "✔  " : level == "caution" ? "!  " : "✘  ") + ReasonText(reason), c, inner));
            }
            card.Controls.Add(new Label { Text = Lang.T("rec." + rec), AutoSize = true, Font = Theme.CardTitle, ForeColor = Theme.Text,
                                          MaximumSize = new Size(inner, 0), Margin = Ui.Pd(0, 12, 0, 6), Tag = "flex" });
            FlowLayoutPanel actions = Theme.Row();
            bool listed = advisorList != null && File.Exists(advisorList) && new FileInfo(advisorList).Length > 4;
            if ((rec == "install_qa" || rec == "trial_profile") && listed)
            {
                Button qa = rec == "install_qa" ? Theme.Primary(Lang.T("advisor.install")) : Theme.Secondary(Lang.T("advisor.install"));
                qa.Click += delegate { ShowLog(); InstallToQa(); };
                Button trial = rec == "trial_profile" ? Theme.Primary(Lang.T("advisor.trial")) : Theme.Secondary(Lang.T("advisor.trial"));
                trial.Click += delegate { PrepareTrial(); };
                actions.Controls.Add(rec == "trial_profile" ? trial : qa);
                actions.Controls.Add(rec == "trial_profile" ? qa : trial);
            }
            if (rec == "requirements_first")
            {
                // each missing requirement goes through its own check (and its own requirements) before this mod
                foreach (Dictionary<string, object> req in Items(r, "requirements"))
                {
                    object id;
                    string reqState = Json.Str(req, "state");
                    if ((reqState != "missing" && reqState != "disabled") || !req.TryGetValue("mod_id", out id) || !(id is int)) { continue; }
                    string target = ((int)id).ToString();
                    Button b = Theme.Secondary(Lang.F("advisor.checkreq", Json.Str(req, "name")));
                    b.Margin = Ui.Pd(0, 0, 8, 8);
                    b.Click += delegate { RunAdvisor(target); };
                    card.Controls.Add(b);
                }
            }
            if (rec == "update")
            {
                Button home = Theme.Primary(Lang.T("advisor.gohome"));
                home.Click += delegate { ShowPage("home"); };
                actions.Controls.Add(home);
            }
            string url = Json.Str(mod, "url");
            Button nexus = Theme.Secondary(Lang.T("advisor.open"));
            nexus.Click += delegate { if (url.StartsWith("https://www.nexusmods.com/")) { Process.Start(new ProcessStartInfo(url) { UseShellExecute = true }); } };
            actions.Controls.Add(nexus);
            card.Controls.Add(actions);
            card.Controls.Add(Theme.Muted(Lang.T("advisor.note"), inner));
        }

        static IEnumerable<Dictionary<string, object>> Items(Dictionary<string, object> r, string key)
        {
            object list;
            if (!r.TryGetValue(key, out list) || !(list is System.Collections.ArrayList)) { yield break; }
            foreach (object o in (System.Collections.ArrayList)list)
            {
                Dictionary<string, object> d = o as Dictionary<string, object>;
                if (d != null) { yield return d; }
            }
        }

        // A reason in the window's language: "reason.<CODE>" with {name} placeholders filled from its parameters.
        static string ReasonText(Dictionary<string, object> reason)
        {
            string code = Json.Str(reason, "code");
            string template = Lang.T("reason." + code);
            if (template == "reason." + code) { return Json.Str(reason, "text"); }
            object p;
            if (reason.TryGetValue("params", out p) && p is Dictionary<string, object>)
            {
                foreach (KeyValuePair<string, object> kv in (Dictionary<string, object>)p) { template = template.Replace("{" + kv.Key + "}", Convert.ToString(kv.Value)); }
            }
            return template;
        }

        // The full cycle on the QA profile: installs, verifies, then syncs to the main profile. Its evidence sits with auto's,
        // so the automatic update resumes it after downloads (auto refuses a cycle of other profiles).
        void InstallToQa()
        {
            string[] prof = Rules.Profiles();
            if (prof[0].Length == 0 || prof[1].Length == 0) { Log(Lang.T("settings.needprofiles")); return; }
            bool runtime = RuntimeWanted();
            string evidence = Path.Combine(AutoRoot, DateTime.UtcNow.ToString("yyyyMMddTHHmmssZ") + "-mod");
            string first = "update-cycle --list \"" + advisorList + "\" --qa-profile \"" + prof[0] + "\" --formal-profile \"" + prof[1] + "\" --evidence \"" + evidence + "\"" +
                           (runtime ? "" : " --no-runtime");
            StartCycle(first, "auto" + (runtime ? "" : " --no-runtime"), "open-downloads", Path.Combine(evidence, "cycle.json"), runtime);
        }

        // A trial profile is only prepared here: a copy of the main profile without saves that keeps its own saves. The mod
        // goes into it through MO2 itself, because this toolkit's install and reconcile also change instance-wide state
        // (executables, shared caches) that a trial must not touch (review 2026-09-28).
        void PrepareTrial()
        {
            // a command may be rewriting the main profile's lists right now (profile-sync): never copy a half-written profile
            if (busy || autoMode) { Log(Lang.T("busy")); ShowLog(); return; }
            string[] prof = Rules.Profiles();
            Settings s = Settings.Load();
            if (prof[1].Length == 0 || !Settings.IsMo2(s.Mo2Root)) { Log(Lang.T("settings.needprofiles")); ShowLog(); return; }
            string trial = prof[1] + " - ModOps Trial";
            try
            {
                if (Settings.Profiles(s.Mo2Root).Contains(trial))
                {
                    // an existing profile of that name is used only when it really keeps its own saves
                    if (!Settings.UsesLocalSaves(s.Mo2Root, trial)) { Log(Lang.F("trial.notisolated", trial)); ShowLog(); return; }
                }
                else
                {
                    Settings.CreateProfileCopy(s.Mo2Root, prof[1], trial);
                    Log(Lang.F("trial.created", trial, prof[1]));
                }
                SetState(Lang.F("trial.ready", trial));
                MessageBox.Show(this, Lang.F("trial.ready", trial), Lang.T("advisor.trial"), MessageBoxButtons.OK, MessageBoxIcon.Information);
            }
            catch (Exception ex) { Log(ex.Message); ShowLog(); }
        }
    }
}
