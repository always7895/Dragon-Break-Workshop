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
                FullQa(root);
                ObservedLaunch(root);
                Orphans(root);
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
