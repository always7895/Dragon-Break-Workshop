// Checks for the launcher's non-UI logic on synthetic folders; built and run by Test-Launcher.ps1. Exit 0 when all pass.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;

namespace SkyrimModOps
{
    public static class CoreTests
    {
        static int failures;
        const string B = "\\";  // one backslash; JSON escapes are built from it so no line looks like a UNC path

        static void Check(bool ok, string what)
        {
            Console.WriteLine((ok ? "PASS " : "FAIL ") + what);
            if (!ok) { failures++; }
        }

        static bool Throws(Action a)
        {
            try { a(); return false; } catch (Exception) { return true; }
        }

        // Roles for the orphan check: --parent starts --child and sleeps; --child starts a long ping, records its PID and exits,
        // so the ping's parent is gone before Stop, the case taskkill /T missed (review 2026-09-28).
        public static int Main(string[] args)
        {
            string self = Process.GetCurrentProcess().MainModule.FileName;
            if (args.Length == 2 && args[0] == "--parent")
            {
                Process.Start(new ProcessStartInfo(self, "--child \"" + args[1] + "\"") { UseShellExecute = false, CreateNoWindow = true }).WaitForExit();
                System.Threading.Thread.Sleep(60000);
                return 0;
            }
            if (args.Length == 1 && args[0] == "--holder")
            {
                // a descendant that inherits this process's stdout and stderr and outlives it
                Process.Start(new ProcessStartInfo("ping", "-n 60 127.0.0.1") { UseShellExecute = false });
                Console.WriteLine("holder started");
                return 1;
            }
            if (args.Length == 3 && args[0] == "auth" && args[1] == "status" && args[2] == "--json")
            {
                string pidFile = Environment.GetEnvironmentVariable("MODOPS_FAKE_AUTH_PID");
                if (pidFile != null)  // a probe that hangs, for the stop and parent-termination checks
                {
                    File.WriteAllText(pidFile, Process.GetCurrentProcess().Id.ToString());
                    System.Threading.Thread.Sleep(120000);
                }
                // stands in for `claude auth status --json`, identity fields included, so ReadStatus is seen to drop them. Like CLI
                // 2.1.283, without restricted and safe mode an API key in the user's settings replaces the subscription sign-in.
                bool isolated = Environment.GetEnvironmentVariable("CLAUDE_CODE_RESTRICTED") == "1" && Environment.GetEnvironmentVariable("CLAUDE_CODE_SAFE_MODE") == "1";
                Console.WriteLine(isolated ? "{\"loggedIn\": true, \"authMethod\": \"claude.ai\", \"apiProvider\": \"firstParty\", \"email\": \"owner@example.invalid\","
                                           : "{\"loggedIn\": true, \"authMethod\": \"api_key\", \"apiProvider\": \"firstParty\", \"email\": \"owner@example.invalid\",");
                Console.WriteLine(" \"orgName\": \"Example Org\", \"subscriptionType\": " + (isolated ? "\"max\"}" : "null}"));
                Console.Error.WriteLine("signed in as owner@example.invalid");
                string exit = Environment.GetEnvironmentVariable("MODOPS_FAKE_AUTH_EXIT");
                return exit == null ? 0 : int.Parse(exit);
            }
            if (args.Length == 1 && args[0] == "--probe-host")
            {
                // a stand-in launcher: runs the sign-in check against the hanging fake and is then killed by the test
                string problem;
                ClaudeSubscription.ReadStatus(self, out problem);
                return 0;
            }
            if (args.Length == 2 && args[0] == "--child")
            {
                Process ping = Process.Start(new ProcessStartInfo("ping", "-n 60 127.0.0.1") { UseShellExecute = false, CreateNoWindow = true });
                File.WriteAllText(args[1], ping.Id.ToString());
                return 0;
            }
            string root = Path.Combine(Path.GetTempPath(), "modops-launcher-tests-" + Guid.NewGuid().ToString("N"));
            try
            {
                QaProfile(root);
                Settings(root);
                JsonRules(root);
                Autonomy(root);
                FullQa(root);
                ObservedLaunch(root);
                Orphans(root);
                Claude(self);
                Gemini();
            }
            finally { Directory.Delete(root, true); }
            Console.WriteLine(failures == 0 ? "LAUNCHER_CORE_TESTS=PASS" : "LAUNCHER_CORE_TESTS=FAIL " + failures);
            return failures == 0 ? 0 : 1;
        }

        static void QaProfile(string root)
        {
            string mo2 = Path.Combine(root, "MO2");
            string main = Path.Combine(mo2, "profiles", "Main");
            Directory.CreateDirectory(Path.Combine(main, "saves"));
            File.WriteAllText(Path.Combine(mo2, "ModOrganizer.exe"), "");
            File.WriteAllText(Path.Combine(main, "modlist.txt"), "+A\r\n");
            File.WriteAllText(Path.Combine(main, "plugins.txt"), "*A.esp\r\n");
            File.WriteAllText(Path.Combine(main, "settings.ini"), "[general]\r\nLocalSaves = false\r\nLocalSettings=true\r\nlocalsaves=false\r\n");
            File.WriteAllText(Path.Combine(main, "savepath.ini"), "[General]\r\nsLocalSavePath=__MAIN" + Path.DirectorySeparatorChar + "\r\n");
            File.WriteAllText(Path.Combine(main, "saves", "formal.ess"), "formal");
            File.WriteAllText(Path.Combine(main, "notes.bin"), "other");

            Check(SkyrimModOps.Settings.IsMo2(mo2), "a folder with ModOrganizer.exe and profiles is an MO2 instance");
            Check(!SkyrimModOps.Settings.IsMo2(root), "a folder without them is not");
            if (System.Diagnostics.Process.GetProcessesByName("ModOrganizer").Length > 0)
            {
                Check(Throws(() => SkyrimModOps.Settings.CreateQaProfile(mo2, "Main")), "no QA profile is created while MO2 runs");
                Console.WriteLine("SKIP the copy checks: MO2 is running on this machine");
                return;
            }
            string made = SkyrimModOps.Settings.CreateQaProfile(mo2, "Main");
            string qa = Path.Combine(mo2, "profiles", made);
            Check(made == "Main - ModOps QA", "the QA profile is named after the main one");
            Check(File.ReadAllText(Path.Combine(qa, "modlist.txt")) == "+A\r\n" && File.Exists(Path.Combine(qa, "plugins.txt")), "lists are copied");
            Check(Directory.Exists(Path.Combine(qa, "saves")) && Directory.GetFiles(Path.Combine(qa, "saves")).Length == 0, "saves are not copied; an empty saves folder exists");
            Check(!File.Exists(Path.Combine(qa, "savepath.ini")), "savepath.ini is not shared");
            Check(!File.Exists(Path.Combine(qa, "notes.bin")), "only .txt and .ini files are copied");
            string settings = File.ReadAllText(Path.Combine(qa, "settings.ini"));
            Check(SkyrimModOps.Settings.UsesLocalSaves(mo2, made) && !settings.Contains("false") && settings.Contains("LocalSettings=true"),
                  "every LocalSaves spelling is replaced by one LocalSaves=true and other settings stay");
            Check(File.ReadAllText(Path.Combine(main, "settings.ini")) == "[general]\r\nLocalSaves = false\r\nLocalSettings=true\r\nlocalsaves=false\r\n", "the main profile is untouched");
            Check(Throws(() => SkyrimModOps.Settings.CreateQaProfile(mo2, "Main")), "an existing QA profile is never replaced");
            Check(Throws(() => SkyrimModOps.Settings.CreateQaProfile(mo2, "Missing")), "a missing main profile is refused");
            Check(SkyrimModOps.Settings.Profiles(mo2).Count == 2, "profiles are listed");
            string trial = SkyrimModOps.Settings.CreateProfileCopy(mo2, "Main", "Main - ModOps Trial");
            Check(SkyrimModOps.Settings.UsesLocalSaves(mo2, trial) && !File.Exists(Path.Combine(mo2, "profiles", trial, "savepath.ini")),
                  "a trial profile is the same safe copy");
            Check(Throws(() => SkyrimModOps.Settings.CreateProfileCopy(mo2, "Main", "bad:name")) && Throws(() => SkyrimModOps.Settings.CreateProfileCopy(mo2, "Main", " ")),
                  "a profile name Windows cannot hold is refused");
        }

        static void Settings(string root)
        {
            string mo2 = Path.Combine(root, "MO2");
            string game = Path.Combine(root, "Game Root");
            Directory.CreateDirectory(Path.Combine(game, "Data"));
            File.WriteAllText(Path.Combine(mo2, "ModOrganizer.ini"), "[General]\r\ngamePath=@ByteArray(" + game.Replace("\\", "\\\\") + ")\r\n");
            Check(SkyrimModOps.Settings.DetectGameData(mo2) == Path.Combine(game, "Data"), "the game Data folder comes from ModOrganizer.ini");
            Check(!SkyrimModOps.Settings.DeciderOk(root) && !SkyrimModOps.Settings.DeciderOk(""), "a folder without .venv and model is no decider");

            string profile = Path.Combine(mo2, "profiles", "Iso");
            Directory.CreateDirectory(profile);
            File.WriteAllText(Path.Combine(profile, "settings.ini"), "[custom]\r\nLocalSaves=true\r\n[General]\r\nLocalSaves=false\r\n");
            Check(!SkyrimModOps.Settings.UsesLocalSaves(mo2, "Iso"), "LocalSaves counts only under [General]");
            File.WriteAllText(Path.Combine(profile, "settings.ini"), "[General]\r\nLocalSaves = true\r\n");
            Check(SkyrimModOps.Settings.UsesLocalSaves(mo2, "Iso"), "LocalSaves=true under [General] keeps saves local");
            Check(!SkyrimModOps.Settings.UsesLocalSaves(mo2, "Nope"), "a profile without settings.ini does not");
            File.WriteAllText(Path.Combine(profile, "settings.ini"), "[General]\r\nLocalSaves=true\r\nLocalSaves = false\r\n");
            Check(!SkyrimModOps.Settings.UsesLocalSaves(mo2, "Iso"), "a later LocalSaves = false wins, as in MO2");
            File.WriteAllText(Path.Combine(profile, "settings.ini"), "[General]\r\nLocalSaves=True\r\nlocalsaves=false\r\n");
            Check(!SkyrimModOps.Settings.UsesLocalSaves(mo2, "Iso"), "key and value compare case-insensitively, as in PowerShell");
        }

        static void Gemini()
        {
            Check(string.Join(",", GeminiSubscription.Models) == "flash,pro", "only the Flash and Pro aliases are offered");
            Check(Throws(() => GeminiSubscription.Choice("auto")) && Throws(() => GeminiSubscription.Choice("gemini-2.5-pro"))
                  && Throws(() => GeminiSubscription.Choice("flash-lite")) && Throws(() => GeminiSubscription.Choice("")),
                  "the router alias, full model ids and other models are refused");
            Dictionary<string, object> c = GeminiSubscription.Choice("pro");
            Check(Json.Str(c, "base_url") == "gemini-cli:google-account" && Json.Str(c, "provider") == "gemini-subscription" && Json.Str(c, "model") == "pro"
                  && (bool)c["remote"] && !c.ContainsKey("api_key_dpapi"), "the saved choice carries remote consent, never a key");
        }

        static void Claude(string self)
        {
            Dictionary<string, object> s = ClaudeSubscription.ParseStatus("{\"loggedIn\":true,\"authMethod\":\"claude.ai\",\"apiProvider\":\"firstParty\",\"subscriptionType\":\"pro\",\"email\":\"a@b.invalid\"}");
            Check(s != null && s.Count == 4 && !s.ContainsKey("email") && ClaudeSubscription.Problem(s) == null, "a claude.ai Pro sign-in suits the translator and the email is dropped");
            s["subscriptionType"] = "enterprise";
            Check(ClaudeSubscription.Problem(s) == "claude.notsub", "another plan is refused");
            Check(ClaudeSubscription.Problem(ClaudeSubscription.ParseStatus("{\"loggedIn\":true,\"authMethod\":\"console\",\"apiProvider\":\"firstParty\",\"subscriptionType\":\"max\"}")) == "claude.notsub"
                  && ClaudeSubscription.Problem(ClaudeSubscription.ParseStatus("{\"loggedIn\":true,\"authMethod\":\"claude.ai\",\"apiProvider\":\"bedrock\",\"subscriptionType\":\"max\"}")) == "claude.notsub",
                  "an API-key sign-in or another provider is refused");
            Check(ClaudeSubscription.Problem(ClaudeSubscription.ParseStatus("{\"loggedIn\":false}")) == "claude.signin"
                  && ClaudeSubscription.Problem(ClaudeSubscription.ParseStatus("not json")) == "claude.unreadable"
                  && ClaudeSubscription.Problem(ClaudeSubscription.ParseStatus("{\"loggedIn\":\"true\"}")) == "claude.signin", "signed out, unreadable or odd output is refused");

            Check(Throws(() => ClaudeSubscription.Choice("haiku", false, DateTime.UtcNow)), "no subscription choice without the usage-credit statement");
            Check(Throws(() => ClaudeSubscription.Choice("fable", true, DateTime.UtcNow)) && Throws(() => ClaudeSubscription.Choice("opus", true, DateTime.UtcNow))
                  && Throws(() => ClaudeSubscription.Choice("sonnet[1m]", true, DateTime.UtcNow)) && Throws(() => ClaudeSubscription.Choice("claude-fable-5-1", true, DateTime.UtcNow)),
                  "Fable, Opus and 1M-context models are refused");
            Dictionary<string, object> c = ClaudeSubscription.Choice("haiku", true, new DateTime(2026, 9, 28, 1, 2, 3, DateTimeKind.Utc));
            Check(Json.Str(c, "base_url") == "claude-code:subscription" && Json.Str(c, "provider") == "claude-subscription" && (bool)c["remote"]
                  && (bool)c["usage_credits_disabled_attested"] && (bool)c["residual_risk_accepted"] && Json.Str(c, "attested_at") == "2026-09-28T01:02:03Z"
                  && !c.ContainsKey("api_key_dpapi"), "the saved choice carries the statement and remote consent, never a key");

            System.Collections.Hashtable env = new System.Collections.Hashtable { { "ANTHROPIC_API_KEY", "x" }, { "claude_code_use_bedrock", "1" },
                { "CLAUDECODE", "1" }, { "CLAUDE_CODE_ENTRYPOINT", "cli" }, { "ANTHROPIC_MODEL", "" }, { "PATH", "x" } };
            Check(string.Join(",", ClaudeSubscription.Overrides(env).ToArray()) == "ANTHROPIC_API_KEY,claude_code_use_bedrock",
                  "API keys and provider switches are refused; Claude Code's own session variables and empty values are not");

            string problem;
            string saved = Environment.GetEnvironmentVariable("ANTHROPIC_API_KEY");
            Environment.SetEnvironmentVariable("ANTHROPIC_API_KEY", null);
            try
            {
                Dictionary<string, object> st = ClaudeSubscription.ReadStatus(self, out problem);
                Check(problem == null && st.Count == 4 && Json.Str(st, "subscriptionType") == "max" && !st.ContainsKey("email"),
                      "auth status is read in a job and only the four fields are kept");
                Environment.SetEnvironmentVariable("ANTHROPIC_API_KEY", "sk-test");
                Check(ClaudeSubscription.ReadStatus(self, out problem) == null && problem == "claude.env", "an inherited API key stops the check before the CLI runs");
            }
            finally { Environment.SetEnvironmentVariable("ANTHROPIC_API_KEY", saved); }

            Environment.SetEnvironmentVariable("MODOPS_FAKE_AUTH_EXIT", "1");
            try
            {
                Check(ClaudeSubscription.ReadStatus(self, out problem) != null && problem == "claude.signin", "valid fields with a nonzero exit are not a sign-in");
            }
            finally { Environment.SetEnvironmentVariable("MODOPS_FAKE_AUTH_EXIT", null); }

            string root = Path.Combine(Path.GetTempPath(), "modops-claude-tests-" + Guid.NewGuid().ToString("N"));
            string pidFile = Path.Combine(root, "probe.pid");
            string savedDir = ClaudeSubscription.PolicyDir, savedKey = ClaudeSubscription.PolicyKey;
            Directory.CreateDirectory(root);
            try
            {
                ClaudeSubscription.PolicyDir = Path.Combine(root, "ClaudeCode");
                ClaudeSubscription.PolicyKey = @"SOFTWARE\SkyrimModOpsTests\" + Guid.NewGuid().ToString("N");
                Environment.SetEnvironmentVariable("MODOPS_FAKE_AUTH_PID", pidFile);  // would record a start
                Check(ClaudeSubscription.ManagedPolicy().Count == 0, "no policy in the test places");
                foreach (string name in new[] { "managed-settings.json", "managed-settings.d", "managed-mcp.json" })
                {
                    Directory.CreateDirectory(ClaudeSubscription.PolicyDir);
                    if (name.EndsWith(".d")) { Directory.CreateDirectory(Path.Combine(ClaudeSubscription.PolicyDir, name)); }
                    else { File.WriteAllText(Path.Combine(ClaudeSubscription.PolicyDir, name), "{}"); }
                    Check(ClaudeSubscription.ReadStatus(self, out problem) == null && problem == "claude.policy", "a managed " + name + " stops the check before the CLI runs");
                    Directory.Delete(ClaudeSubscription.PolicyDir, true);
                }
                Microsoft.Win32.Registry.CurrentUser.CreateSubKey(ClaudeSubscription.PolicyKey).Dispose();
                try { Check(ClaudeSubscription.ReadStatus(self, out problem) == null && problem == "claude.policy", "a registry policy stops the check"); }
                finally { Microsoft.Win32.Registry.CurrentUser.DeleteSubKeyTree(ClaudeSubscription.PolicyKey); }
                ClaudeSubscription.PolicyDir = root + B + "a<b";  // not Path.Combine: it refuses the name itself
                Check(ClaudeSubscription.ReadStatus(self, out problem) == null && problem == "claude.policy", "a policy place that cannot be checked stops the check");
                Check(!File.Exists(pidFile), "the CLI never started while a policy was present");
                ClaudeSubscription.PolicyDir = Path.Combine(root, "ClaudeCode");

                // Review 2026-09-28: closing the launcher ends a sign-in check that still runs
                string stopped = null;
                System.Threading.Thread probe = new System.Threading.Thread(delegate() { string p; ClaudeSubscription.ReadStatus(self, out p); stopped = p; }) { IsBackground = true };
                probe.Start();
                int pid = WaitPid(pidFile);
                ClaudeSubscription.StopProbes();
                Check(pid > 0 && probe.Join(10000) && stopped != null && Gone(pid, 5000), "StopProbes ends a running sign-in check and its process");

                // and a launcher that dies (killed, crashed) takes its sign-in check with it: the job is kill-on-close
                File.Delete(pidFile);
                ProcessStartInfo hostInfo = new ProcessStartInfo(self, "--probe-host") { UseShellExecute = false, CreateNoWindow = true };
                hostInfo.EnvironmentVariables["TMP"] = root;  // the killed launcher cannot remove its empty folder; the test does
                Process host = Process.Start(hostInfo);
                pid = WaitPid(pidFile);
                Check(pid > 0 && !Gone(pid, 0), "the stand-in launcher's sign-in check runs");
                host.Kill();
                host.WaitForExit();
                Check(Gone(pid, 5000), "killing the launcher ends its sign-in check, not orphaning it");
            }
            finally
            {
                Environment.SetEnvironmentVariable("MODOPS_FAKE_AUTH_PID", null);
                ClaudeSubscription.PolicyDir = savedDir; ClaudeSubscription.PolicyKey = savedKey;
                Directory.Delete(root, true);
            }
        }

        static int WaitPid(string file)
        {
            for (int i = 0; i < 200; i++)
            {
                try { if (File.Exists(file)) { return int.Parse(File.ReadAllText(file)); } } catch (Exception) { }
                System.Threading.Thread.Sleep(100);
            }
            return -1;
        }

        static bool Gone(int pid, int ms)
        {
            try { using (Process p = Process.GetProcessById(pid)) { return p.WaitForExit(ms); } }
            catch (ArgumentException) { return true; }
        }

        static void Orphans(string root)
        {
            string pidFile = Path.Combine(root, "grandchild.pid");
            string self = Process.GetCurrentProcess().MainModule.FileName;
            using (JobObject job = new JobObject())
            {
                ChildProcess parent = ChildProcess.Start(self, "--parent \"" + pidFile + "\"", root, new ProcessStartInfo().EnvironmentVariables, job);
                for (int i = 0; i < 200 && !File.Exists(pidFile); i++) { System.Threading.Thread.Sleep(100); }
                System.Threading.Thread.Sleep(300);
                int pid = File.Exists(pidFile) ? int.Parse(File.ReadAllText(pidFile)) : -1;
                Check(pid > 0 && job.Active >= 2, "the grandchild runs in the job after its own parent exited");
                Check(job.Terminate(10000), "Stop ends every process in the job");
                bool gone;
                try { gone = Process.GetProcessById(pid).WaitForExit(5000); } catch (ArgumentException) { gone = true; }
                Check(gone && parent.WaitForExit() != 0, "the orphaned grandchild is gone, not only the direct child");
                parent.Dispose();
            }
            using (JobObject job = new JobObject())
            {
                // Review 2026-09-28: the exit comes from the process handle even while a descendant holds the output pipes open;
                // ending the job then closes them, so the readers finish.
                ChildProcess holder = ChildProcess.Start(self, "--holder", root, new ProcessStartInfo().EnvironmentVariables, job);
                List<string> lines = new List<string>();
                System.Threading.Thread pump = ChildProcess.Pump(holder.Output, l => { lock (lines) { lines.Add(l); } });
                System.Threading.Thread errPump = ChildProcess.Pump(holder.Error, l => { });
                System.Threading.Tasks.Task<int> exit = System.Threading.Tasks.Task.Run(() => holder.WaitForExit());
                Check(exit.Wait(20000) && exit.Result == 1, "the exit code arrives while a descendant still holds stdout");
                Check(pump.IsAlive, "the descendant really holds the pipe open");
                Check(job.Terminate(10000), "ending the job ends the descendant");
                Check(pump.Join(5000) && errPump.Join(5000) && lines.Contains("holder started"), "then both readers reach the end");
                holder.Dispose();
            }
            using (JobObject job = new JobObject())
            {
                System.Collections.Specialized.StringDictionary env = new ProcessStartInfo().EnvironmentVariables;
                env["MODOPS_LAUNCHER_TEST"] = "value with spaces";
                ChildProcess cmd = ChildProcess.Start(Path.Combine(Environment.SystemDirectory, "cmd.exe"),
                                                      "/c echo out %MODOPS_LAUNCHER_TEST% & echo err 1>&2 & exit 7", root, env, job);
                string output = cmd.Output.ReadToEnd(), error = cmd.Error.ReadToEnd();
                Check(cmd.WaitForExit() == 7, "the exit code comes back");
                Check(output.Trim() == "out value with spaces" && error.Trim() == "err", "stdout, stderr and the environment reach the command");
                cmd.Dispose();
            }
        }

        static void JsonRules(string root)
        {
            string file = Path.Combine(root, "settings.json");
            File.WriteAllText(file, "{\"mo2_root\": \"X\"}", new UTF8Encoding(true));
            Dictionary<string, object> d = Json.ReadObject(file);
            Check(d != null && Json.Str(d, "mo2_root") == "X", "UTF-8 with BOM is read");
            File.WriteAllText(file, "{\"mo2_root\": \"X\"}", Encoding.Unicode);
            Check(Json.ReadObject(file) == null, "UTF-16 is refused, as tools/modops.py refuses it");
            foreach (string bad in new[] { "{'mo2_root': 'X'}", "{\"mo2_root\": X}", "{\"a\": \"b\",}", "{\"a\": \"b\"} x", "{\"a\": 1}", "{\"a\": \"b" + B + "q\"}" })
            {
                File.WriteAllText(file, bad, new UTF8Encoding(false));
                Check(Json.ReadStringObject(file) == null, "strict settings JSON refuses " + bad);
            }
            File.WriteAllText(file, " {\"a\": \"dir" + B + B + "x " + B + "u00e9\", \"a\": \"last\", \"b\": \"\"} ", new UTF8Encoding(false));
            Dictionary<string, object> strict = Json.ReadStringObject(file);
            Check(strict != null && Json.Str(strict, "a") == "last" && Json.Str(strict, "b") == "", "strict settings JSON takes what Python takes");
            File.WriteAllText(file, "[1, 2]", new UTF8Encoding(false));
            Check(Json.ReadObject(file) == null, "a JSON array is not a settings object");
            File.WriteAllText(file, "{\"mo2_root\": \"X\", \"extra\": false}", new UTF8Encoding(false));
            Check(!Json.AllStrings(Json.ReadObject(file)), "a non-string value is found, as tools/modops.py refuses it");
            Json.WriteObject(file, new Dictionary<string, object> { { "a", "b" } });
            Check(Json.Str(Json.ReadObject(file), "a") == "b", "written settings read back");
        }

        static bool SameConsentObject(Dictionary<string, object> left, Dictionary<string, object> right)
        {
            if (left == null || right == null || left.Count != right.Count) { return false; }
            foreach (KeyValuePair<string, object> entry in left)
            {
                object other;
                if (!right.TryGetValue(entry.Key, out other)) { return false; }
                Dictionary<string, object> child = entry.Value as Dictionary<string, object>;
                if (child != null ? !SameConsentObject(child, other as Dictionary<string, object>) : !object.Equals(entry.Value, other)) { return false; }
            }
            return true;
        }

        static void Autonomy(string root)
        {
            // PLAN-R2 P2-4 shared literal: Python's load_consent reads these exact bytes in test_modops_autonomy.py.
            const string literal = "{\"schema\":\"modops.autonomy-consent.v1\",\"consents\":{\"network_capture\":{\"granted\":true,\"statement_sha256\":\"c27823f1fbc0b60165935cf125b38a610da4fe928c7611f6f70bf69edbad420e\",\"at\":\"2026-10-07T00:00:00Z\"}}}";
            const string network = "I allow Skyrim-ModOps to fetch public author pages and API facts (GitHub, Nexus) for candidate discovery and rights checks within the configured request and byte caps, without asking me at each fetch. It never signs in, solves challenges or buys anything.";
            const string hash = "c27823f1fbc0b60165935cf125b38a610da4fe928c7611f6f70bf69edbad420e";
            DateTime time = new DateTime(2026, 10, 7, 0, 0, 0, DateTimeKind.Utc);
            Dictionary<string, string> statements = new Dictionary<string, string> { { "network_capture", network } };
            HashSet<string> granted = new HashSet<string> { "network_capture" };
            Dictionary<string, object> expected = Json.ParseStrictObject(Encoding.UTF8.GetBytes(literal), 4096, 8, 100);
            Dictionary<string, object> built = AutonomyConsent.Build(statements, granted, time);
            Check(AutonomyConsent.StatementHash(network) == hash, "autonomy network_capture hash matches Python's pinned R5 text");
            Check(SameConsentObject(built, expected), "autonomy consent schema, nesting and invariant UTC timestamp match the shared literal");
            string path = Path.Combine(root, "autonomy", "consent.json");
            AutonomyConsent.Save(path, built);
            byte[] raw = File.ReadAllBytes(path);
            Check(raw.Length > 0 && raw[0] == (byte)'{' && SameConsentObject(Json.ParseStrictObject(raw, 4096, 8, 100), expected),
                  "autonomy Save creates directories and writes UTF-8 without a BOM to a synthetic path");
            Dictionary<string, object> withdraw = AutonomyConsent.Withdraw();
            Check(SameConsentObject(withdraw, Json.ParseStrictObject(Encoding.UTF8.GetBytes("{\"schema\":\"modops.autonomy-consent.v1\",\"consents\":{}}"), 4096, 8, 100)),
                  "autonomy Withdraw needs no statements and records no grants");
            AutonomyConsent.Save(path, withdraw);
            Check(SameConsentObject(Json.ParseStrictObject(File.ReadAllBytes(path), 4096, 8, 100), withdraw), "autonomy Save replaces an existing synthetic consent atomically");
            Check(!File.Exists(path + ".tmp"), "autonomy Save leaves no temporary after success");
            Check(Throws(() => AutonomyConsent.Save("relative.json", built)) && Throws(() => AutonomyConsent.Save("", built)), "autonomy non-rooted paths are refused");
            Check(Throws(() => AutonomyConsent.Build(new Dictionary<string, string>(), granted, time)), "autonomy empty statement map is refused");
            foreach (string name in new[] { "", "unknown", "automated_review" })
            {
                Check(Throws(() => AutonomyConsent.Build(new Dictionary<string, string> { { name, network } }, new HashSet<string>(), time)), "autonomy unknown or empty name refused: " + name);
            }
            Check(Throws(() => AutonomyConsent.Build(new Dictionary<string, string> { { "network_capture", "" } }, granted, time)), "autonomy empty text is refused");
            Check(Throws(() => AutonomyConsent.Build(statements, new HashSet<string> { "autopilot" }, time)), "autonomy grant must be a subset of statement keys");
            Check(!(bool)AutonomyConsent.Object(AutonomyConsent.Object(AutonomyConsent.Build(statements, new HashSet<string>(), time), "consents"), "network_capture")["granted"],
                  "autonomy Build records exactly the unchecked choice");
            Check(AutonomyConsent.Path == Path.Combine(Places.Config, "autonomy-consent.json"), "autonomy path uses the same RoamingAppData known folder as Python");

            foreach (string reason in new[] { "CONSENT_GRANTED", "CONSENT_STATEMENT_CHANGED", "CONSENT_ABSENT", "CONSENT_MALFORMED" })
            {
                Dictionary<string, object> status = new Dictionary<string, object> { { "consents", new Dictionary<string, object> {
                    { "network_capture", new Dictionary<string, object> { { "granted", reason == "CONSENT_GRANTED" }, { "reason", reason } } } } } };
                AutonomyConsent.State initial = AutonomyConsent.InitialState(status)["network_capture"];
                Check(initial.Checked == (reason == "CONSENT_GRANTED") && initial.Reason == reason, "autonomy initial state from Python: " + reason);
                status["policy_error"] = new Dictionary<string, object> { { "code", "POLICY_INVALID" } };
                initial = AutonomyConsent.InitialState(status)["network_capture"];
                Check(initial.Checked == (reason == "CONSENT_GRANTED") && initial.Reason == reason, "autonomy invalid policy still preserves Python's consent state: " + reason);
            }
            foreach (AutonomyConsent.State initial in AutonomyConsent.InitialState(new Dictionary<string, object>()).Values)
            { Check(!initial.Checked && initial.Reason == "STATUS_UNREADABLE", "autonomy missing consents cannot pre-check a box"); }
            Dictionary<string, object> rows = new Dictionary<string, object>();
            foreach (string name in AutonomyConsent.Names) { rows[name] = new Dictionary<string, object> { { "text", network }, { "sha256", hash } }; }
            Dictionary<string, object> doc = new Dictionary<string, object> { { "consent_statements", rows } };
            Check(AutonomyConsent.Statements(doc).Count == 4, "autonomy verifies all four received text/hash pairs");
            rows.Remove("autopilot");
            Check(Throws(() => AutonomyConsent.Statements(doc)), "autonomy missing statement refuses the whole set");
            rows["unknown"] = new Dictionary<string, object> { { "text", network }, { "sha256", hash } };
            Check(Throws(() => AutonomyConsent.Statements(doc)), "autonomy wrong name with four entries is refused");
            rows["autopilot"] = rows["unknown"];
            Check(Throws(() => AutonomyConsent.Statements(doc)), "autonomy extra statement is refused");
            rows.Remove("unknown");
            AutonomyConsent.Object(rows, "autopilot")["sha256"] = new string('0', 64);
            Check(Throws(() => AutonomyConsent.Statements(doc)), "autonomy text/hash mismatch is refused");
            Check(Throws(() => AutonomyConsent.Statements(new Dictionary<string, object>())), "autonomy missing statements refuses Save");
            bool english = Lang.English;
            try
            {
                Lang.English = false;
                Check(AutonomyConsent.Translation(hash).Contains("請求次數") && AutonomyConsent.Translation("network_capture") == "(無對應翻譯；以英文原文為準)",
                      "autonomy zh-TW translations are hash-keyed, never name-keyed");
                foreach (string pin in new[] { "be17b967f5e30338bea59f818c89c6dccf8a20942dc546f0f0af440d2726607d", "e6d118391832c90444e31b7ab8ad02168263f0cb0d9e9043c6e06b979817594e", "37cca36d8296c58939fb113a8433ca65419b0997eb2c2414797c0638adb3b37e" })
                { Check(AutonomyConsent.Translation(pin) != Lang.T("autonomy.translation.missing"), "autonomy current statement has a translation: " + pin); }
                Lang.English = true;
                Check(AutonomyConsent.Translation("stale") == "(translation unavailable; the English text is authoritative)", "autonomy stale hash has an explicit English translation miss");
            }
            finally { Lang.English = english; }
        }

        // What Invoke-QaLaunch leaves in a launch folder: verdict.json as qa-verdict writes it, and result.json (not_started
        // when the owner-presence gate kept the game from starting).
        static void Launch(string dir, string status, string profile, bool notStarted)
        {
            Directory.CreateDirectory(dir);
            string launch = Path.Combine(dir, "result.json").Replace(B, B + B);
            File.WriteAllText(Path.Combine(dir, "verdict.json"), "{\"schema\": \"modops.qa-verdict.v1\", \"status\": \"" + status + "\", \"profile\": \"" + profile +
                              "\", \"launch\": \"" + launch + "\"}", new UTF8Encoding(false));
            File.WriteAllText(Path.Combine(dir, "result.json"), notStarted ? "{\"not_started\": \"OWNER_ACTIVE\"}" : "{}", new UTF8Encoding(false));
        }

        static void Roundtrip(string file, string status, string before, string after)
        {
            File.WriteAllText(file, "{\"status\": \"" + status + "\", \"before\": \"" + before.Replace(B, B + B) + "\", \"after\": \"" + after.Replace(B, B + B) + "\"}",
                              new UTF8Encoding(false));
        }

        // The one-click automated checks: every step needs its exit code and its report to agree, a launch the owner-presence
        // gate kept from starting is retried in a new folder without rerunning an earlier step, stop ends the run, and a run
        // folder of these checks never enables the profile sync.
        static void FullQa(string root)
        {
            const string P = "QA";
            string dir = Path.Combine(root, "qa-launch");
            Check(QaSuite.LaunchStatus(dir, P, 0) == "FAIL", "a launch without a verdict counts as FAIL");
            Launch(dir, "PASS", P, false);
            Check(QaSuite.LaunchStatus(dir, P, 0) == "PASS", "a PASS report with exit 0 passes");
            Check(QaSuite.LaunchStatus(dir, P, 1) == "FAIL", "a PASS report with a nonzero exit fails");
            Check(QaSuite.LaunchStatus(dir, P, -1) == "FAIL" && QaSuite.LaunchStatus(dir, P, 4) == "FAIL", "a PASS report after a stopped or deferring script fails");
            Check(QaSuite.LaunchStatus(dir, "Other", 0) == "FAIL", "a verdict of another profile fails");
            Launch(dir, "FAIL", P, false);
            Check(QaSuite.LaunchStatus(dir, P, 0) == "FAIL" && QaSuite.LaunchStatus(dir, P, 1) == "FAIL", "a FAIL report fails whatever the exit");
            Launch(dir, "DEFER", P, false);
            Check(QaSuite.LaunchStatus(dir, P, 4) == "DEFER", "a DEFER report with exit 4 defers");
            Check(QaSuite.LaunchStatus(dir, P, 0) == "FAIL", "a DEFER report with exit 0 fails");
            Launch(dir, "NEEDS_HUMAN", P, false);
            Check(QaSuite.LaunchStatus(dir, P, 3) == "NEEDS_HUMAN" && QaSuite.LaunchStatus(dir, P, 1) == "FAIL", "NEEDS_HUMAN only with exit 3");
            Launch(dir, "MAYBE", P, false);
            Check(QaSuite.LaunchStatus(dir, P, 0) == "FAIL", "an unknown status fails");
            Launch(dir, "DEFER", P, true);
            Check(QaSuite.LaunchStatus(dir, P, 4) == "NOT_STARTED", "a launch the owner's presence kept from starting is recognised");
            Check(QaSuite.LaunchStatus(dir, P, 1) == "FAIL", "only with the DEFER exit code");
            Launch(dir, "PASS", P, false);
            File.WriteAllText(Path.Combine(dir, "verdict.json"), "{\"schema\": \"modops.qa-verdict.v1\", \"status\": \"PASS\", \"profile\": \"QA\", \"launch\": \"elsewhere\"}",
                              new UTF8Encoding(false));
            Check(QaSuite.LaunchStatus(dir, P, 0) == "FAIL", "a verdict about another launch's result.json fails");
            File.WriteAllText(Path.Combine(dir, "verdict.json"), "{\"status\": \"PASS\"}", new UTF8Encoding(false));
            Check(QaSuite.LaunchStatus(dir, P, 0) == "FAIL", "a bare PASS without the qa-verdict schema fails");

            string rt = Path.Combine(root, "roundtrip.json"), a = Path.Combine(root, "a", "result.json"), b = Path.Combine(root, "b", "result.json");
            Check(QaSuite.RoundtripStatus(rt, a, b, 0) == "FAIL", "a missing round trip fails");
            Roundtrip(rt, "PASS", a, b);
            Check(QaSuite.RoundtripStatus(rt, a, b, 0) == "PASS", "a PASS round trip with exit 0 passes");
            Check(QaSuite.RoundtripStatus(rt, a, b, 1) == "FAIL", "a PASS round trip with a nonzero exit fails");
            Check(QaSuite.RoundtripStatus(rt, b, a, 0) == "FAIL", "a round trip about other launches fails");
            Roundtrip(rt, "FAIL", a, b);
            Check(QaSuite.RoundtripStatus(rt, a, b, 0) == "FAIL" && QaSuite.RoundtripStatus(rt, a, b, 1) == "FAIL", "a FAIL round trip fails");

            // a whole run: launch 2 is kept from starting once and runs in its own new folder; launch 1 is not run again
            string runDir = Path.Combine(root, "qa-run");
            QaSuiteRun run = new QaSuiteRun(runDir, P, root);
            Check(run.Status == "RUNNING" && run.Current == Path.Combine(runDir, QaSuite.FirstDir), "the run starts with launch 1 in its folder");
            Launch(run.Current, "PASS", P, false);
            Check(run.AfterExit(0) == "next" && run.Step == 1 && run.Current == Path.Combine(runDir, QaSuite.SecondDir), "launch 1 passed: launch 2 follows");
            Launch(run.Current, "DEFER", P, true);
            Check(run.AfterExit(4) == "retry" && run.Step == 1 && run.LastStatus == "NOT_STARTED", "launch 2 kept from starting is tried again, not launch 1");
            Check(run.Current == Path.Combine(runDir, QaSuite.SecondDir + "-attempt-2") && Directory.Exists(Path.Combine(runDir, QaSuite.SecondDir)),
                  "the retry writes a new folder and keeps the first attempt's");
            Launch(run.Current, "PASS", P, false);
            Check(run.AfterExit(0) == "next" && run.Step == 2 && run.Current == Path.Combine(runDir, QaSuite.RoundtripFile), "launch 2 passed: the round trip follows");
            Check(run.LaunchResult(0) == Path.Combine(runDir, QaSuite.FirstDir, "result.json")
                  && run.LaunchResult(1) == Path.Combine(runDir, QaSuite.SecondDir + "-attempt-2", "result.json"), "the round trip compares the attempts that passed");
            Roundtrip(run.Current, "PASS", run.LaunchResult(0), run.LaunchResult(1));
            Check(run.AfterExit(0) == "done" && run.Status == "PASS", "all three steps passed");
            Check(run.AfterExit(0) == "done" && run.Status == "PASS", "a late exit after the end changes nothing");
            Dictionary<string, object> summary = run.Summary();
            Check(Json.Str(summary, "status") == "PASS" && summary["grants_profile_sync"] is bool && !(bool)summary["grants_profile_sync"]
                  && !(bool)summary["full_runtime_acceptance"] && Array.IndexOf(QaSuite.NotCovered, "T5 UI/MCM/zh-TW") >= 0,
                  "the summary says the checks are partial and grant no sync");
            Json.WriteObject(Path.Combine(runDir, QaSuite.SummaryFile), summary);
            Check(QaSuite.IsSuite(runDir) && QaSuite.SyncVerdict(runDir) == null, "a fully passing run of the checks never enables the sync");

            Check(new QaSuiteRun(Path.Combine(root, "r2"), P, root).AfterExit(0) == "done", "launch 1 without any report ends the run");
            QaSuiteRun failing = new QaSuiteRun(Path.Combine(root, "r3"), P, root);
            Launch(failing.Current, "PASS", P, false);
            Check(failing.AfterExit(1) == "done" && failing.Status == "FAIL", "a PASS report with a nonzero exit ends the run as FAIL");
            QaSuiteRun midDefer = new QaSuiteRun(Path.Combine(root, "r4"), P, root);
            Launch(midDefer.Current, "DEFER", P, false);
            Check(midDefer.AfterExit(4) == "done" && midDefer.Status == "DEFER", "a launch that started and then deferred is not retried");

            QaSuiteRun waiting = new QaSuiteRun(Path.Combine(root, "r5"), P, root);
            for (int i = 1; i < QaSuite.MaxAttempts; i++)
            {
                Launch(waiting.Current, "DEFER", P, true);
                if (waiting.AfterExit(4) != "retry") { break; }
            }
            Check(waiting.Attempt == QaSuite.MaxAttempts && !waiting.Finished, "retries continue up to the limit");
            Launch(waiting.Current, "DEFER", P, true);
            Check(waiting.AfterExit(4) == "done" && waiting.Status == "DEFER", "after the last attempt the run ends DEFER");

            QaSuiteRun stopRunning = new QaSuiteRun(Path.Combine(root, "r6"), P, root);
            stopRunning.Stop(true);
            Check(!stopRunning.Finished, "stop while a step runs waits for its exit");
            Launch(stopRunning.Current, "PASS", P, false);
            Check(stopRunning.AfterExit(0) == "done" && stopRunning.Status == "STOPPED", "that exit ends the run STOPPED even with a PASS report");
            QaSuiteRun stopWaiting = new QaSuiteRun(Path.Combine(root, "r7"), P, root);
            Launch(stopWaiting.Current, "DEFER", P, true);
            stopWaiting.AfterExit(4);
            stopWaiting.Stop(false);
            Check(stopWaiting.Finished && stopWaiting.Status == "STOPPED", "stop while waiting to retry ends the run at once");
            Check(stopWaiting.AfterExit(0) == "done" && stopWaiting.Status == "STOPPED", "and a late exit changes nothing");
            QaSuiteRun blocked = new QaSuiteRun(Path.Combine(root, "r8"), P, root);
            Check(blocked.CouldNotStart() == "done" && blocked.Status == "FAIL", "a step that cannot start ends the run as FAIL");
            Check(Json.Str(new QaSuiteRun(Path.Combine(root, "r9"), P, root).Summary(), "status") == "RUNNING", "an unfinished run is not a pass");

            string single = Path.Combine(root, "qa-single");
            Launch(single, "PASS", P, false);
            Check(QaSuite.SyncVerdict(single) == Path.Combine(single, "verdict.json"), "a single observed launch keeps its own verdict for the sync");
            Launch(single, "DEFER", P, false);
            Check(QaSuite.SyncVerdict(single) == null, "a single launch that did not pass is not synced");
            Launch(single, "PASS", P, false);
            Directory.CreateDirectory(Path.Combine(single, QaSuite.FirstDir));
            Check(QaSuite.SyncVerdict(single) == null, "a folder with a launch of the checks is never synced, whatever verdict.json says");
            Check(QaSuite.SecondPilots[0] == QaSuite.FirstPilots[0] && QaSuite.SecondPilots.Length == 4,
                  "launch 2 runs the accepted R16 scenarios, starting by continuing the save");
        }

        // Review 2026-09-28: the legacy single observed launch (RunQa) writes a folder the sync judges as before. Its binding is
        // the one the sync requires, its folder is no run of the automated checks, and its launch runs no scenario.
        static void ObservedLaunch(string root)
        {
            string mo2 = Path.Combine(root, "MO2"), dir = Path.Combine(root, "qa-observed");
            Directory.CreateDirectory(dir);
            Json.WriteObject(Path.Combine(dir, QaObserved.BindingFile), QaObserved.Binding(mo2 + B + ".", "QA", "Main"));
            Dictionary<string, object> binding = Json.ReadObject(Path.Combine(dir, QaObserved.BindingFile));
            Check(QaObserved.Bound(binding, mo2, "QA", "Main") && QaObserved.Bound(binding, mo2.ToUpperInvariant(), "QA", "Main"),
                  "the observed launch's binding is the one the sync requires");
            Check(!QaObserved.Bound(binding, Path.Combine(root, "Other"), "QA", "Main") && !QaObserved.Bound(binding, mo2, "QA2", "Main")
                  && !QaObserved.Bound(binding, mo2, "QA", "Other") && !QaObserved.Bound(binding, "", "QA", "Main") && !QaObserved.Bound(null, mo2, "QA", "Main"),
                  "another instance, other profiles or no binding are refused");
            Check(QaSuite.SyncVerdict(dir) == null, "an observed launch without a verdict is not synced");
            Launch(dir, "PASS", "QA", false);
            Check(!QaSuite.IsSuite(dir) && QaSuite.SyncVerdict(dir) == Path.Combine(dir, "verdict.json"), "a passing observed launch keeps its own verdict for the sync");
            Launch(dir, "FAIL", "QA", false);
            Check(QaSuite.SyncVerdict(dir) == null, "a failing observed launch is not synced");
            string args = QaObserved.Arguments("S.ps1", "QA", dir, "base.json");
            Check(args.Contains("-File \"S.ps1\"") && args.Contains("-ProfileName \"QA\"") && args.Contains("-OutDir \"" + dir + "\"")
                  && args.Contains("-FormalSavesBaseline \"base.json\"") && !args.Contains("-Pilot"),
                  "the observed launch passes the formal-save baseline and runs no scenario");
        }
    }
}
