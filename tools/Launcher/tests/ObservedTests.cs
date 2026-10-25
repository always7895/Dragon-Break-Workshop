// Checks for the observed-launch launcher logic (S5a-5): dedicated root settings, the single-run session, summary v4, alarms and result texts, the enable guards,
// the dedicated-instance marker, the recovery command, the termination cases and the consent and wording pins. Synthetic folders only; called from CoreTests.Main.
// No test starts MO2, the game, Steam or the toolkit's CLI; no marker, consent or settings file is written outside the test's own temp folder.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;

namespace SkyrimModOps
{
    public static class ObservedTests
    {
        static int failures;
        const string B = "\\";  // one backslash; Windows paths below are built from it, so no line holds a literal drive path or looks like a UNC path
        const string Drive = "C" + ":";
        static string Rec(string leaf) { return "RecordFolder" + B + leaf; }
        const string GoldenRoot = "/ModOpsGolden/MO2-Autopilot";
        const string ConsentHash = "e7d47d5a350c7c47b6ee776297ec5c1e91b61164ae0287cae99430eb4ba534d3";
        const string RuleHash = "230e4a58074791dae328554736aed4fd88a7c0a0d7ba67ed325b5aabd6fb50f6";

        static void Check(bool ok, string what)
        {
            Console.WriteLine((ok ? "PASS " : "FAIL ") + what);
            if (!ok) { failures++; }
        }

        static bool Throws(Action a)
        {
            try { a(); return false; } catch (Exception) { return true; }
        }

        static string ThrowsWith(Action a)
        {
            try { a(); return null; } catch (Exception ex) { return ex.Message; }
        }

        // "<type>:<message>" of what a throws, or null; a refusal that must be an InvalidOperationException is told from any other exception type
        static string Thrown(Action a)
        {
            try { a(); return null; } catch (Exception ex) { return ex.GetType().Name + ":" + ex.Message; }
        }

        // the code of AutopilotRootProblem, or "THROWS <type>" when the path code escapes (a refusal must be a code, never an exception)
        static string RootCode(string mo2Root, string dedicated)
        {
            try { return Settings.AutopilotRootProblem(mo2Root, dedicated) ?? "OK"; } catch (Exception ex) { return "THROWS " + ex.GetType().Name; }
        }

        // a group never crashes the run: whatever escapes it is one FAIL line that names the group and the exception type
        static void Group(string name, Action body)
        {
            try { body(); }
            catch (Exception ex) { Check(false, name + ": unexpected " + ex.GetType().Name); }
        }

        static void BothLanguages(Action<bool> body)
        {
            bool old = Lang.English;
            try { foreach (bool english in new[] { true, false }) { Lang.English = english; body(english); } }
            finally { Lang.English = old; }
        }

        static byte[] Golden(string goldens, string name) { return File.ReadAllBytes(Path.Combine(goldens, name)); }

        static string GoldenText(string goldens, string name) { return Encoding.UTF8.GetString(Golden(goldens, name)); }

        static Dictionary<string, object> Parse(string text, int exit) { return AutopilotRun.ParseObservedSummary(Encoding.UTF8.GetBytes(text), exit); }

        static string V4(string goldens, string name) { return GoldenText(goldens, "autopilot-summary-v4-" + name + ".json"); }

        static Dictionary<string, object> Dict(params object[] pairs)
        {
            Dictionary<string, object> d = new Dictionary<string, object>();
            for (int i = 0; i < pairs.Length; i += 2) { d[(string)pairs[i]] = pairs[i + 1]; }
            return d;
        }

        public static int Run(string root, string goldens, string self, Func<string, bool> wanted)
        {
            failures = 0;
            Directory.CreateDirectory(root);  // a group may run alone (the mutation campaign's subsets), so none may rely on another having made the test folder
            if (wanted("DEDSET")) { Group("DEDSET", delegate { DedicatedSettings(root); }); }
            if (wanted("OBSSESS")) { Group("OBSSESS", delegate { Sessions(root, goldens); }); }
            if (wanted("OBSSUM")) { Group("OBSSUM", delegate { Summaries(goldens); }); }
            if (wanted("OBSRES")) { Group("OBSRES", delegate { Results(root, goldens); }); }
            if (wanted("OBSGUARD")) { Group("OBSGUARD", delegate { Guards(); }); }
            if (wanted("DEDMARK")) { Group("DEDMARK", delegate { Marker(root, goldens); }); }
            if (wanted("RECOV")) { Group("RECOV", delegate { Recovery(root); }); }
            if (wanted("TERM")) { Group("TERM", delegate { Termination(root, self); }); }
            if (wanted("CONS")) { Group("CONS", delegate { Consent(); }); }
            if (wanted("TEXTS")) { Group("TEXTS", delegate { Texts(); }); }
            return failures;
        }

        // ------------------------------------------------------------------ dedicated root setting (LAUNCH-7)

        static void DedicatedSettings(string root)
        {
            string real = "C:" + B + "Synthetic" + B + "MO2";
            Check(Settings.Relation(real, real) == 1 && Settings.Relation(real + B, real) == 1 && Settings.Relation(real.ToUpperInvariant(), real) == 1 &&
                  Settings.Relation(real.Replace(B, "/"), real) == 1 && Settings.Relation("C:" + B + "Synthetic" + B + "x" + B + ".." + B + "MO2", real) == 1, "the same folder in every spelling");
            Check(Settings.Relation(real + B + "inner", real) == 2 && Settings.Relation(real, real + B + "inner") == 3, "nested and containing are told apart");
            Check(Settings.Relation(real + "-Autopilot", real) == 0 && Settings.Relation(real, real + "-Autopilot") == 0 && Settings.Relation("D:" + B + "Synthetic" + B + "MO2", real) == 0,
                  "a sibling that shares a name prefix, or another drive, is apart (never a string-prefix test)");
            Check(Settings.Overlaps(real, real + B + "a") && !Settings.Overlaps(real, real + "2"), "Overlaps is Relation != 0");
            Check(Settings.AutopilotRootProblem(real, "") == null && Settings.AutopilotRootProblem(real, null) == null && Settings.AutopilotRootProblem("", real) == null, "an unset dedicated root is allowed");
            Check(Settings.AutopilotRootProblem(real, "relative" + B + "dir") == "ABSOLUTE", "a relative dedicated root is refused");
            // repair 1 (#3): only a full local drive path (a drive letter, ':' and a separator) qualifies; every refusal is the code ABSOLUTE and never an exception
            string quoted = "\"" + Drive + B + "Synthetic" + B + "Dedicated" + "\"", malformed = Drive + B + "a" + ":" + "b";
            Check(RootCode(real, quoted) == "ABSOLUTE", "a quoted dedicated root (Copy as path) is refused with the code ABSOLUTE");
            Check(RootCode(real, "D" + ":" + "x") == "ABSOLUTE", "a drive-relative dedicated root is refused");
            Check(RootCode(real, B + "x" + B + "y") == "ABSOLUTE", "a root-relative dedicated root is refused");
            Check(RootCode(real, B + B + "server" + B + "share" + B + "x") == "ABSOLUTE", "a UNC or network dedicated root is refused");
            Check(RootCode(real, malformed) == "ABSOLUTE" && RootCode("", malformed) == "ABSOLUTE", "a malformed dedicated root with a second colon is refused, with or without the real instance set");
            Check(RootCode(real, Drive + B + new string('a', 300)) == "ABSOLUTE" && RootCode("", Drive + B + new string('a', 300)) == "ABSOLUTE", "an over-long dedicated root is refused, with or without the real instance set");
            Check(RootCode(real, Drive + B + "x" + "\"" + "y") == "ABSOLUTE" && RootCode("", Drive + B + "x" + "\"" + "y") == "ABSOLUTE", "a dedicated root with a quote inside is refused, with or without the real instance set");
            Check(RootCode(real, Drive + "/" + "Synthetic" + "/" + "Other") == "OK" && RootCode(real, "d" + ":" + B + "Synthetic" + B + "Other") == "OK", "a full local drive path is accepted, with either separator and either case");
            Check(Settings.AutopilotRootProblem(real, real) == "EQUAL" && Settings.AutopilotRootProblem(real, real + B) == "EQUAL", "equal to the real instance is refused");
            Check(Settings.AutopilotRootProblem(real, real + B + "dedicated") == "NESTED", "inside the real instance is refused");
            Check(Settings.AutopilotRootProblem(real, "C:" + B + "Synthetic") == "CONTAINS", "around the real instance is refused");
            Check(Settings.AutopilotRootProblem(real, real + "-Autopilot") == null, "a prefix sibling is accepted");

            // where a recovery record may go (the CLI refuses the two settings folders and private-evidence/project-final)
            string local = "L" + ":" + B + "Synthetic" + B + "Local", roaming = "R" + ":" + B + "Synthetic" + B + "Roaming", evidence = "E" + ":" + B + "Synthetic" + B + "Checkout" + B + "private-evidence";
            string installed = Places.RecoveryRootFor(false, evidence, local), beside = Places.RecoveryRootFor(true, evidence, local);
            Check(installed == local + B + "SkyrimModOps-LaunchRecovery" && !Settings.Overlaps(installed, local + B + "SkyrimModOps") && !Settings.Overlaps(installed, roaming + B + "SkyrimModOps"),
                  "installed mode: the recovery folder is a sibling of the settings folder, never inside it");
            Check(beside == evidence + B + "launch-recovery" && !Settings.Overlaps(beside, evidence + B + "project-final"), "dev mode: beside the other evidence, apart from project-final");

            string oldRoot = Places.Root;
            bool oldDev = Places.DevMode;
            try
            {
                string dev = Path.Combine(root, "dev-checkout");
                Directory.CreateDirectory(Path.Combine(dev, "config"));
                Places.Root = dev; Places.DevMode = true;
                string file = Places.SettingsFile;
                string mo2 = Path.Combine(root, "dedset-real"), ded = Path.Combine(root, "dedset-ded");
                File.WriteAllText(file, "{\"decider_dir\": \"keep-me\", \"extra_key\": \"kept\"}", new UTF8Encoding(false));
                Settings s = Settings.Load();
                s.Mo2Root = mo2; s.AutopilotMo2Root = ded;
                Check(!Throws(s.Save), "Save accepts a usable dedicated root");
                Settings back = Settings.Load();
                Check(back.AutopilotMo2Root == ded && back.Mo2Root == mo2 && back.SystemOneDir == "", "the dedicated root round-trips with the other settings");
                Dictionary<string, object> keptKeys = Json.ReadStringObject(file);
                Check(keptKeys != null && Json.Str(keptKeys, "decider_dir") == "keep-me" && Json.Str(keptKeys, "extra_key") == "kept",
                      "an old decider_dir stays in the file as an unknown string key and is never read as the System One folder");
                Check(File.ReadAllText(file).Contains("\"autopilot_mo2_root\"") && File.ReadAllText(file).Contains("\"extra_key\""), "the key name is the one tools/modops.py reads and unknown string keys survive");
                byte[] before = File.ReadAllBytes(file);
                foreach (string bad in new[] { Path.Combine(mo2, "inner"), mo2, Path.GetDirectoryName(mo2), "relative" })
                {
                    s.AutopilotMo2Root = bad;
                    Check(Throws(s.Save) && Same(File.ReadAllBytes(file), before), "Save refuses an unusable dedicated root and leaves the file unchanged: " + Path.GetFileName(bad));
                }
                s.AutopilotMo2Root = ded;
                string pending = Path.Combine(ded, "modops", "launch-restore-pending.json");
                Directory.CreateDirectory(Path.GetDirectoryName(pending));
                File.WriteAllText(pending, "{}");
                s.AutopilotMo2Root = Path.Combine(root, "dedset-other");
                Check(ThrowsWith(s.Save) == "PENDING_MARKER" && Settings.Load().AutopilotMo2Root == ded, "Save refuses to change the dedicated root while the old one holds a pending marker");
                s.AutopilotMo2Root = "";
                Check(ThrowsWith(s.Save) == "PENDING_MARKER" && Settings.Load().AutopilotMo2Root == ded, "nor to clear it");
                s.AutopilotMo2Root = ded;
                Check(!Throws(s.Save), "an unchanged dedicated root saves even while a marker is pending");
                File.Delete(pending);
                s.AutopilotMo2Root = "";
                Check(!Throws(s.Save), "clearing the dedicated root saves once nothing is pending");
                Check(Settings.Load().AutopilotMo2Root == "" && !File.ReadAllText(file).Contains("autopilot_mo2_root"), "clearing the dedicated root drops the key once nothing is pending");

                // repair 1 (#3, #4): Save maps every refusal of the path code to InvalidOperationException ABSOLUTE and leaves the file as it was
                s.AutopilotMo2Root = ded;
                Check(!Throws(s.Save), "the dedicated root is set again");
                byte[] kept = File.ReadAllBytes(file);
                string[] shapeNames = { "quoted", "drive-relative", "root-relative", "UNC", "malformed", "over-long" };
                string[] shapes = { quoted, "D" + ":" + "x", B + "x" + B + "y", B + B + "server" + B + "share" + B + "x", malformed, Drive + B + new string('a', 300) };
                for (int i = 0; i < shapes.Length; i++)
                {
                    s.AutopilotMo2Root = shapes[i];
                    Check(Thrown(s.Save) == "InvalidOperationException:ABSOLUTE" && Same(File.ReadAllBytes(file), kept), "Save refuses the " + shapeNames[i] + " dedicated root as ABSOLUTE, an InvalidOperationException, and leaves the file unchanged");
                }
                s.Mo2Root = "";
                s.AutopilotMo2Root = malformed;
                Check(Thrown(s.Save) == "InvalidOperationException:ABSOLUTE" && Same(File.ReadAllBytes(file), kept), "a malformed dedicated root with the real instance unset, over a saved dedicated root, is ABSOLUTE and not another exception");
                Directory.CreateDirectory(Path.GetDirectoryName(pending));
                File.WriteAllText(pending, "{}");
                Check(Thrown(s.Save) == "InvalidOperationException:ABSOLUTE" && Same(File.ReadAllBytes(file), kept), "and so it is while a marker is pending: the marker test never runs on a root that is not valid");
                File.Delete(pending);
                s.Mo2Root = mo2;
                // a saved root that the path code refuses (written by hand) never escapes Save as another exception type
                File.WriteAllText(file, "{\"autopilot_mo2_root\": \"" + "\\\"" + "unusable" + "\\\"" + "\"}", new UTF8Encoding(false));
                byte[] odd = File.ReadAllBytes(file);
                s.AutopilotMo2Root = ded;
                Check(Thrown(s.Save) == "InvalidOperationException:ABSOLUTE" && Same(File.ReadAllBytes(file), odd), "a hand-written saved root that cannot be read as a path is refused as ABSOLUTE and not as another exception type");
                File.WriteAllBytes(file, kept);

                // repair 1 (#8): while the host is busy the dedicated root can neither change nor be cleared, and the other settings still save
                s.AutopilotMo2Root = Path.Combine(root, "dedset-other");
                Check(Thrown(() => s.Save(true)) == "InvalidOperationException:BUSY" && Same(File.ReadAllBytes(file), kept), "busy: the dedicated root cannot be changed and the file stays as it was");
                s.AutopilotMo2Root = "";
                Check(Thrown(() => s.Save(true)) == "InvalidOperationException:BUSY" && Same(File.ReadAllBytes(file), kept), "busy: the dedicated root cannot be cleared");
                s.AutopilotMo2Root = ded + B;
                s.GameData = "game-while-busy";
                Check(!Throws(() => s.Save(true)) && Settings.Load().GameData == "game-while-busy" && Settings.Load().AutopilotMo2Root == ded + B, "busy: the other settings save while the dedicated root is the same folder");
                s.AutopilotMo2Root = Path.Combine(root, "dedset-other");
                Check(!Throws(() => s.Save(false)) && Settings.Load().AutopilotMo2Root == Path.Combine(root, "dedset-other"), "not busy: the dedicated root can be changed");
                File.WriteAllText(file, "{\"decider_dir\": \"keep-me\"}", new UTF8Encoding(false));
                byte[] unset = File.ReadAllBytes(file);
                s.AutopilotMo2Root = ded;
                Check(Thrown(() => s.Save(true)) == "InvalidOperationException:BUSY" && Same(File.ReadAllBytes(file), unset), "busy: an unset dedicated root cannot be set either");
                Check(!Throws(() => s.Save(false)) && Settings.Load().AutopilotMo2Root == ded, "not busy: it can");
                Check(Settings.Load().SystemOneDir == "" && Json.Str(Json.ReadStringObject(file), "decider_dir") == "keep-me", "the old decider_dir survives the save as an unknown key and SystemOneDir stays empty");
                s.AutopilotMo2Root = "";
                Check(!Throws(s.Save), "the dedicated root is cleared again");

                string one = Path.Combine(root, "dedset-one"), two = Path.Combine(root, "dedset-two");
                foreach (string dir in new[] { one, two }) { Directory.CreateDirectory(Path.Combine(dir, "profiles")); File.WriteAllText(Path.Combine(dir, "ModOrganizer.exe"), ""); }
                Check(!Settings.Excluded(one, "") && !Settings.Excluded(one, two) && !Settings.Excluded(one, null), "a plain MO2 folder is a candidate");
                Check(Settings.Excluded(one, one) && Settings.Excluded(one, one + B), "the dedicated root itself is never a candidate");
                Directory.CreateDirectory(Path.Combine(one, "modops"));
                File.WriteAllText(Path.Combine(one, "modops", "dedicated-instance.json"), "{}");
                Check(Settings.Excluded(one, "") && Settings.HoldsMarker(one) && !Settings.HoldsPendingMarker(one), "a folder holding the dedicated marker is excluded");
                File.Delete(Path.Combine(one, "modops", "dedicated-instance.json"));
                Directory.CreateDirectory(Path.Combine(one, "modops", "dedicated-instance.json"));
                Check(Settings.Excluded(one, ""), "a marker of any entry kind counts");
                Directory.Delete(Path.Combine(one, "modops", "dedicated-instance.json"));
                File.WriteAllText(Path.Combine(one, "modops", "launch-restore-pending.json"), "{}");
                Check(Settings.Excluded(one, "") && Settings.HoldsPendingMarker(one), "a pending launch-restore marker excludes it too");
            }
            finally { Places.Root = oldRoot; Places.DevMode = oldDev; }
        }

        static bool Same(byte[] a, byte[] b)
        {
            if (a.Length != b.Length) { return false; }
            for (int i = 0; i < a.Length; i++) { if (a[i] != b[i]) { return false; } }
            return true;
        }

        // ------------------------------------------------------------------ the single run, its argv, record and restored orphans (LAUNCH-1, LAUNCH-6)

        static string V3Text()
        {
            return "{\"schema\":\"modops.autopilot-summary.v3\",\"honesty\":\"" + AutopilotRun.HONESTY + "\",\"phase\":\"FINAL\",\"terminal\":\"TRIAL_INSTALLED_AUDITED\",\"recorded_terminal\":null," +
                "\"exit\":0,\"code\":\"TRIAL_INSTALLED_AUDITED\",\"runtime\":\"NOT_RUN\",\"finalized\":true,\"run_reusable\":false,\"details\":null,\"formal_saves\":{\"status\":\"PASS\"}," +
                "\"formal_baseline_source\":\"checkout\",\"counters\":{\"network_requests\":1,\"network_bytes\":20,\"nexus_requests\":300,\"disk_bytes\":4000}}";
        }

        static void Sessions(string root, string goldens)
        {
            string data = Path.Combine(root, "obs-data"), ded = Path.Combine(root, "obs-ded"), downloads = Path.Combine(root, "obs-downloads");
            DateTime now = new DateTime(2026, 10, 13, 1, 2, 3, 456, DateTimeKind.Utc);
            AutopilotRun.Session plain = AutopilotRun.NewSession(data, root, downloads, now);
            AutopilotRun.Session obs = AutopilotRun.NewObservedSession(data, ded, downloads, now);
            Check(obs.ObservedLaunch && obs.SeriesSpent == null && obs.Target == ded && obs.Downloads == downloads && obs.RunDir.StartsWith(Path.Combine(data, "autopilot") + B), "the observed session targets the dedicated root and carries no series budget");
            Check(!plain.ObservedLaunch && plain.SeriesSpent == null, "an ordinary session is not observed");
            obs.RunDir = plain.RunDir; obs.SummaryPath = plain.SummaryPath; obs.Label = plain.Label;
            string off = AutopilotRun.Arguments(plain);
            Check(!off.Contains("--observed-launch") && !off.Contains("--runtime") && !off.Contains("--series-spent"), "toggle-off argv carries no observed flag");
            string on = AutopilotRun.Arguments(obs);
            Check(on.EndsWith(" --observed-launch") && on == off.Replace(CommandLine.Quote(root), CommandLine.Quote(ded)) + " --observed-launch", "toggle-on argv is the same command with the dedicated target and --observed-launch last");
            Check(!on.Contains("--series-spent") && !on.Contains("--runtime") && on.IndexOf("--observed-launch") == on.LastIndexOf("--observed-launch"), "the observed argv has no series flags and no --runtime");
            AutopilotRun.Session both = AutopilotRun.NewObservedSession(data, ded, downloads, now);
            both.SeriesSpent = AutopilotRun.Spend.Zero;
            Check(Throws(() => AutopilotRun.Arguments(both)), "a run that requests a launch is never given a series budget");
            Check(Throws(() => new AutopilotSeries(new object(), obs)), "no series can adopt an observed session");

            DateTime created = now.AddSeconds(1);
            Dictionary<string, object> recordOff = LauncherState.AutopilotRecord(plain, 7, created), recordOn = LauncherState.AutopilotRecord(obs, 7, created);
            string[] oldKeys = { "run_id", "pid", "created_utc", "started_utc", "label", "target", "downloads", "summary_absent" };
            Check(recordOff.Count == oldKeys.Length && Array.TrueForAll(oldKeys, recordOff.ContainsKey), "the toggle-off record keeps exactly its old keys");
            Check(recordOn.Count == oldKeys.Length + 1 && recordOn.ContainsKey("observed_launch") && recordOn["observed_launch"] is bool && (bool)recordOn["observed_launch"], "the observed record carries observed_launch = true");
            plain.SummaryAbsent = true; obs.SummaryAbsent = true;
            AutopilotRun.Session backOn = LauncherState.AutopilotSession(LauncherState.AutopilotRecord(obs, 7, created), data);
            AutopilotRun.Session backOff = LauncherState.AutopilotSession(LauncherState.AutopilotRecord(plain, 7, created), data);
            Check(backOn.ObservedLaunch && backOn.Orphan && !backOff.ObservedLaunch && backOff.Orphan, "a restored record keeps the observed flag; a missing key means false");
            foreach (object wrong in new object[] { "true", "false", 1, 0, null })
            {
                Dictionary<string, object> record = LauncherState.AutopilotRecord(obs, 7, created);
                record["observed_launch"] = wrong;
                Check(Throws(() => LauncherState.AutopilotSession(record, data)), "a non-bool observed_launch refuses: " + (wrong == null ? "null" : wrong.ToString()));
            }
            Dictionary<string, object> explicitFalse = LauncherState.AutopilotRecord(plain, 7, created);
            explicitFalse["observed_launch"] = false;
            Check(!LauncherState.AutopilotSession(explicitFalse, data).ObservedLaunch, "an explicit false is read as false");

            // restored orphans route summary parsing on the flag
            AutopilotRun.Session orphanObs = AutopilotRun.NewObservedSession(Path.Combine(root, "obs-orphan"), ded, downloads, now), orphanPlain = AutopilotRun.NewSession(Path.Combine(root, "obs-orphan"), root, downloads, now.AddSeconds(2));
            foreach (AutopilotRun.Session o in new[] { orphanObs, orphanPlain }) { AutopilotRun.Prepare(o); o.Orphan = true; }
            File.WriteAllBytes(orphanObs.SummaryPath, Golden(goldens, "autopilot-summary-v4-FINAL-CRASH.json"));
            File.WriteAllBytes(orphanPlain.SummaryPath, Golden(goldens, "autopilot-summary-v4-FINAL-CRASH.json"));
            Dictionary<string, object> crash = AutopilotRun.ReadSummary(orphanObs, 120);
            Check(crash != null && Json.Str(crash, "schema") == AutopilotRun.SUMMARY_V4 && AutopilotRun.ReadSummary(orphanPlain, 120) == null, "a restored observed orphan reads its v4 summary; an ordinary orphan refuses v4");
            File.WriteAllText(orphanObs.SummaryPath, V3Text(), new UTF8Encoding(false)); File.WriteAllText(orphanPlain.SummaryPath, V3Text(), new UTF8Encoding(false));
            Check(AutopilotRun.ReadSummary(orphanObs, 120) == null && AutopilotRun.ReadSummary(orphanPlain, 120) != null, "an observed orphan refuses a v3 summary; an ordinary one still reads it");
            orphanObs.Orphan = false;
            File.WriteAllBytes(orphanObs.SummaryPath, Golden(goldens, "autopilot-summary-v4-FINAL-SIGNALS.json"));
            Check(AutopilotRun.ReadSummary(orphanObs, 3) != null && AutopilotRun.ReadSummary(orphanObs, 4) == null, "a live observed session reads v4 with the observed exit only");
        }

        // ------------------------------------------------------------------ summary v4 (LAUNCH-5, hand-offs 1, 2, 5)

        static void Summaries(string goldens)
        {
            string[][] rows = {
                new[] { "EXISTING", "3", "EXISTING", null, "AUTOPILOT_RUN_EXISTS", "CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY" },
                new[] { "FINAL-CRASH", "1", "FINAL", "HARD_STOP", "RUNTIME_CRASH", "RESTORE_PENDING", "MARKER_RETAINED" },
                new[] { "FINAL-SIGNALS", "3", "FINAL", "TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY" },
                new[] { "INTERRUPTED", "1", "INTERRUPTED", null, "HARD_STOP_INTERRUPTED", "RESTORE_PENDING", "MARKER_STATE_UNKNOWN" },
                new[] { "LIMIT", "3", "FINAL", "TRIAL_CODE_SIGNALS_ONLY", "TRIAL_CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY" },
                new[] { "REFUSED-DEFER", "4", "REFUSED", "DEFER", "RUNTIME_OWNER_ACTIVE", "DEFERRED", "OWNER_ACTIVE" } };
            foreach (string[] row in rows)
            {
                int exit = int.Parse(row[1]);
                byte[] bytes = Golden(goldens, "autopilot-summary-v4-" + row[0] + ".json");
                Dictionary<string, object> d = AutopilotRun.ParseObservedSummary(bytes, exit);
                Check(d != null && Json.Str(d, "phase") == row[2] && Json.Str(d, "terminal") == (row[3] ?? "") && Json.Str(d, "code") == row[4] && Json.Str(d, "runtime") == row[5] && Json.Str(d, "runtime_reason") == row[6],
                      "golden v4 " + row[0] + " parses with its runtime pair");
                Check(AutopilotRun.ParseObservedSummary(bytes, exit == 3 ? 1 : 3) == null, "golden v4 " + row[0] + " refuses another observed exit");
                Check(AutopilotRun.ParseSummary(bytes, exit) == null && AutopilotRun.ParseLegacySummary(bytes, exit) == null, "golden v4 " + row[0] + " is not read as v3 or v2");
                Check(d != null && Array.IndexOf(AutopilotRun.SUMMARY_CODES, row[4]) >= 0, "golden v4 " + row[0] + " code is in SUMMARY_CODES");
            }
            Check(Golden(goldens, "autopilot-summary-v4-LIMIT.json").Length == 4096, "the limit golden is exactly 4096 bytes");
            byte[] over = new byte[4097];
            Array.Copy(Golden(goldens, "autopilot-summary-v4-LIMIT.json"), over, 4096); over[4096] = (byte)' ';
            Check(AutopilotRun.ParseObservedSummary(over, 3) == null, "one byte over 4096 is refused");
            Check(Array.IndexOf(AutopilotRun.SUMMARY_CODES, "RUNTIME_CLOSURE_UNOBSERVED") >= 0, "RUNTIME_CLOSURE_UNOBSERVED is mirrored (hand-off 1)");

            string valid = V4(goldens, "FINAL-SIGNALS"), interrupted = V4(goldens, "INTERRUPTED");
            Check(Parse(valid, 3) != null, "the signals golden is valid text");
            string reusable = valid.Replace("\"run_reusable\":false", "\"run_reusable\":true");
            string zero = valid.Replace("\"code\":\"TRIAL_CODE_SIGNALS_ONLY\"", "\"code\":\"TRIAL_INSTALLED_AUDITED\"").Replace("\"exit\":3", "\"exit\":0").Replace("\"terminal\":\"TRIAL_CODE_SIGNALS_ONLY\"", "\"terminal\":\"TRIAL_INSTALLED_AUDITED\"")
                .Replace("\"runtime\":\"CODE_SIGNALS_ONLY\"", "\"runtime\":\"NOT_RUN\"").Replace("\"runtime_reason\":\"CODE_SIGNALS_ONLY\"", "\"runtime_reason\":\"NOT_REACHED\"");
            Check(Parse(zero, 0) == null && Parse(zero.Replace("\"exit\":0", "\"exit\":3"), 3) == null, "an observed summary with exit 0 is refused (a launch-requested run never exits 0)");
            Check(Parse(reusable, 3) == null, "a FINAL observed summary is never reusable");
            string crash = V4(goldens, "FINAL-CRASH");
            List<KeyValuePair<string, string>> negatives = new List<KeyValuePair<string, string>> {
                new KeyValuePair<string, string>("schema v3", valid.Replace("summary.v4", "summary.v3")),
                new KeyValuePair<string, string>("schema v2", valid.Replace("summary.v4", "summary.v2")),
                new KeyValuePair<string, string>("an extra counters key", valid.Replace("\"details\":null", "\"counters\":null,\"details\":null")),
                new KeyValuePair<string, string>("missing runtime_reason", valid.Replace("\"runtime_reason\":\"CODE_SIGNALS_ONLY\",", "")),
                new KeyValuePair<string, string>("an unknown runtime", valid.Replace("\"runtime\":\"CODE_SIGNALS_ONLY\"", "\"runtime\":\"PASS\"")),
                new KeyValuePair<string, string>("an unknown reason", valid.Replace("\"runtime_reason\":\"CODE_SIGNALS_ONLY\"", "\"runtime_reason\":\"NOPE\"")),
                new KeyValuePair<string, string>("a 65-character reason", valid.Replace("\"runtime_reason\":\"CODE_SIGNALS_ONLY\"", "\"runtime_reason\":\"" + new string('A', 65) + "\"")),
                new KeyValuePair<string, string>("a reason with the wrong state", valid.Replace("\"runtime\":\"CODE_SIGNALS_ONLY\"", "\"runtime\":\"NOT_RUN\"")),
                new KeyValuePair<string, string>("the signals terminal beside another pair", valid.Replace("\"runtime\":\"CODE_SIGNALS_ONLY\",\"runtime_reason\":\"CODE_SIGNALS_ONLY\"", "\"runtime\":\"STOPPED\",\"runtime_reason\":\"STOPPED\"")),
                new KeyValuePair<string, string>("the signals pair beside another terminal", valid.Replace("\"terminal\":\"TRIAL_CODE_SIGNALS_ONLY\"", "\"terminal\":\"STOPPED\"").Replace("\"code\":\"TRIAL_CODE_SIGNALS_ONLY\"", "\"code\":\"STOPPED\"")),
                new KeyValuePair<string, string>("wrong honesty", valid.Replace(AutopilotRun.HONESTY, "audited")),
                new KeyValuePair<string, string>("a BOM", "\ufeff" + valid),
                new KeyValuePair<string, string>("a duplicate key", valid.Replace("\"exit\":3", "\"exit\":3,\"exit\":3")),
                new KeyValuePair<string, string>("exit as text", valid.Replace("\"exit\":3", "\"exit\":\"3\"")),
                new KeyValuePair<string, string>("finalized wrong", valid.Replace("\"finalized\":true", "\"finalized\":false")),
                new KeyValuePair<string, string>("reusable as text", valid.Replace("\"run_reusable\":false", "\"run_reusable\":\"false\"")),
                new KeyValuePair<string, string>("an unknown code", valid.Replace("\"code\":\"TRIAL_CODE_SIGNALS_ONLY\"", "\"code\":\"UNLISTED\"")),
                new KeyValuePair<string, string>("an unknown baseline source", valid.Replace("\"checkout\"", "\"elsewhere\"")),
                new KeyValuePair<string, string>("an unknown formal status", valid.Replace("\"PASS\"", "\"GREAT\"")),
                new KeyValuePair<string, string>("trailing bytes", valid + new string(' ', 4097)) };
            foreach (KeyValuePair<string, string> negative in negatives) { Check(Parse(negative.Value, 3) == null, "v4 negative: " + negative.Key); }
            string pendingOk = crash.Replace("\"terminal\":\"HARD_STOP\"", "\"terminal\":\"STOPPED\"").Replace("\"code\":\"RUNTIME_CRASH\"", "\"code\":\"STOPPED\"").Replace("\"exit\":1", "\"exit\":3");
            Check(Parse(pendingOk, 3) == null, "RESTORE_PENDING beside a non-failure terminal is refused");
            Check(Parse(crash, 1) != null && Parse(crash.Replace("RESTORE_PENDING", "RESTORE_FAILED").Replace("MARKER_RETAINED", "RESTORE_FAILED"), 1) != null, "RESTORE_PENDING and RESTORE_FAILED are accepted beside HARD_STOP");
            // review S0-3 H1: the one non-failure terminal beside RESTORE_PENDING is the restore deferral (owner or modlist activity at the rollback entry): DEFER, exit 4, no alarm, not retryable
            string deferral = crash.Replace("\"terminal\":\"HARD_STOP\"", "\"terminal\":\"DEFER\"").Replace("\"code\":\"RUNTIME_CRASH\"", "\"code\":\"RUNTIME_RESTORE_DEFERRED\"").Replace("\"exit\":1", "\"exit\":4");
            Dictionary<string, object> restoreDeferral = Parse(deferral, 4);
            Check(restoreDeferral != null && AutopilotRun.IsRestoreDeferral(restoreDeferral), "RESTORE_PENDING beside the DEFER RUNTIME_RESTORE_DEFERRED is a valid observed summary");
            Check(restoreDeferral != null && !AutopilotRun.Alarm(restoreDeferral, 4) && !AutopilotRun.Alarm(new AutopilotRun.Session { ObservedLaunch = true, Outcome = restoreDeferral, ExitCode = 4, Finished = true }) && !AutopilotRun.RetryableOutcome(restoreDeferral),
                  "the restore deferral raises no alarm (summary or session) and is never a retryable deferral");
            Check(Parse(deferral.Replace("RUNTIME_RESTORE_DEFERRED", "RUNTIME_OWNER_ACTIVE"), 4) == null && Parse(deferral.Replace("RUNTIME_RESTORE_DEFERRED", "STOPPED"), 4) == null,
                  "RESTORE_PENDING beside any other non-failure code is still refused");
            Check(Parse(deferral.Replace("RESTORE_PENDING", "RESTORE_FAILED").Replace("MARKER_RETAINED", "RESTORE_FAILED"), 4) == null, "RESTORE_FAILED beside the restore deferral is refused");
            Check(Parse(deferral.Replace("MARKER_RETAINED", "MARKER_STATE_UNKNOWN"), 4) != null && !AutopilotRun.IsRestoreDeferral(Parse(deferral.Replace("MARKER_RETAINED", "MARKER_STATE_UNKNOWN"), 4)) &&
                  AutopilotRun.Alarm(Parse(deferral.Replace("MARKER_RETAINED", "MARKER_STATE_UNKNOWN"), 4), 4),
                  "a pending marker in an unknown state beside the deferral is not the restore deferral and alarms");
            if (restoreDeferral != null)
            {
                string deferralText = AutopilotRun.ResultText(restoreDeferral, 4);
                Check(deferralText.Contains(Lang.T("ap.defer.restore")) && deferralText.Contains(AutopilotRun.Guidance("ap.guidance.pending")) && !deferralText.Contains(Lang.T("ap.defer.unknown")),
                      "the page says that Restore was deferred and points at Restore, and does not claim that the launch is unknown");
            }
            Check(Parse(crash.Replace("\"terminal\":\"HARD_STOP\"", "\"terminal\":\"FAIL\""), 1) != null && Parse(crash.Replace("\"terminal\":\"HARD_STOP\"", "\"terminal\":\"ROLLBACK_FAILED\"").Replace("\"exit\":1", "\"exit\":5"), 5) != null,
                  "FAIL and ROLLBACK_FAILED are failure terminals too");

            // every (reason, state) pair of the closed table, through an INTERRUPTED summary (which carries no terminal rule)
            foreach (string reason in AutopilotRun.RUNTIME_REASONS.Keys)
            {
                foreach (string state in AutopilotRun.RUNTIME_STATES)
                {
                    string text = interrupted.Replace("\"runtime\":\"RESTORE_PENDING\"", "\"runtime\":\"" + state + "\"").Replace("\"runtime_reason\":\"MARKER_STATE_UNKNOWN\"", "\"runtime_reason\":\"" + reason + "\"");
                    bool allowed = Array.IndexOf(AutopilotRun.RUNTIME_REASONS[reason], state) >= 0;
                    Check((Parse(text, 1) != null) == allowed, "pair " + state + "/" + reason + (allowed ? " is accepted" : " is refused"));
                }
            }
            // spelled out, not read from the mirror: a few pairs that must be refused and a few that must be accepted
            foreach (string[] pair in new[] { new[] { "STOPPED", "MARKER_RETAINED" }, new[] { "RESTORE_PENDING", "RESTORE_FAILED" }, new[] { "DEFERRED", "CODE_SIGNALS_ONLY" }, new[] { "NOT_RUN", "OWNER_ACTIVE" },
                                              new[] { "RESTORE_FAILED", "MARKER_STATE_UNKNOWN" } })
            { Check(Parse(interrupted.Replace("RESTORE_PENDING", pair[0]).Replace("MARKER_STATE_UNKNOWN", pair[1]), 1) == null, "pair " + pair[0] + "/" + pair[1] + " is refused (literal)"); }
            foreach (string[] pair in new[] { new[] { "RESTORE_FAILED", "RESTORE_NOT_VERIFIED" }, new[] { "DEFERRED", "OWNER_INTERFERED" }, new[] { "STOPPED", "CAP_REACHED_AFTER_LAUNCH" }, new[] { "NOT_RUN", "PREPARE_REFUSED" } })
            { Check(Parse(interrupted.Replace("RESTORE_PENDING", pair[0]).Replace("MARKER_STATE_UNKNOWN", pair[1]), 1) != null, "pair " + pair[0] + "/" + pair[1] + " is accepted (literal)"); }
            foreach (string state in new[] { "CODE_SIGNALS_ONLY", "DEFERRED", "STOPPED" })
            {
                foreach (string reason in new[] { "CLOSURE_UNOBSERVED", "CLOSURE_FAILED" })
                { Check(Parse(interrupted.Replace("RESTORE_PENDING", state).Replace("MARKER_STATE_UNKNOWN", reason), 1) != null, "the closure reasons also pair with " + state); }
            }
            string refusal;
            Check(AutopilotRun.ParseSummary(Encoding.UTF8.GetBytes(valid), 3, out refusal) == null && refusal == "SUMMARY_INVALID", "ParseSummary stays v3-only");
            AutopilotRun.Session deferred = new AutopilotRun.Session { Finished = true, ExitCode = 4, Outcome = Parse(V4(goldens, "REFUSED-DEFER").Replace("\"run_reusable\":false", "\"run_reusable\":true"), 4) };
            Check(deferred.Outcome != null && !AutopilotRun.CanRetry(deferred), "CanRetry refuses a v4 summary even when it is reusable text");
        }

        // ------------------------------------------------------------------ alarms and result texts (LAUNCH-5, LAUNCH-13, R3 finding 13)

        static AutopilotRun.Session Observed(string root, string name, bool observed)
        {
            string data = Path.Combine(root, "res-" + name);
            AutopilotRun.Session s = observed ? AutopilotRun.NewObservedSession(data, root, root, DateTime.UtcNow) : AutopilotRun.NewSession(data, root, root, DateTime.UtcNow);
            AutopilotRun.Prepare(s);
            return s;
        }

        static void Results(string root, string goldens)
        {
            Dictionary<string, object> signals = Parse(V4(goldens, "FINAL-SIGNALS"), 3);
            Check(signals != null && !AutopilotRun.Alarm(signals, 3), "the signals golden raises no alarm");
            // the plan's codes, spelled out here (not read from the mirror under test); review S0-3 H1: RUNTIME_RESTORE_DEFERRED (activity at the rollback entry) is a deferral, no alarm
            foreach (string code in new[] { "RUNTIME_CRASH", "RUNTIME_RESTORE_BLOCKED", "RUNTIME_CLEANUP_UNPROVEN", "RUNTIME_OUTSIDE_WRITE", "RUNTIME_INSTANCE_UNPROVEN", "RUNTIME_STEAM_IN_JOB" })
            {
                Dictionary<string, object> d = Parse(V4(goldens, "FINAL-SIGNALS"), 3);
                d["code"] = code;
                Dictionary<string, object> viaDetails = Parse(V4(goldens, "FINAL-SIGNALS"), 3);
                viaDetails["details"] = Dict("code", code);
                Check(AutopilotRun.Alarm(d, 1) && AutopilotRun.Alarm(viaDetails, 1), "alarm on " + code);
            }
            Check(AutopilotRun.ALARM_CODES.Length == 6 && Array.IndexOf(AutopilotRun.ALARM_CODES, "RUNTIME_RESTORE_DEFERRED") < 0, "the alarm list has the six codes (the restore deferral is no alarm code)");
            foreach (string code in AutopilotRun.ALARM_CODES) { Check(Array.IndexOf(AutopilotRun.SUMMARY_CODES, code) >= 0, "an alarm code is a summary code: " + code); }
            foreach (string runtime in new[] { "RESTORE_PENDING", "RESTORE_FAILED" })
            {
                Dictionary<string, object> d = Parse(V4(goldens, "FINAL-SIGNALS"), 3);
                d["runtime"] = runtime;
                Check(AutopilotRun.Alarm(d, 1), "alarm on runtime " + runtime);
            }
            Dictionary<string, object> control = Parse(V4(goldens, "FINAL-SIGNALS"), 3);
            control["code"] = "RUNTIME_OWNER_ACTIVE"; control["runtime"] = "STOPPED";
            Check(!AutopilotRun.Alarm(control, 4), "a listed-looking but unlisted code with a quiet runtime raises no alarm");
            Check(AutopilotRun.Alarm(Parse(V4(goldens, "FINAL-CRASH"), 1), 1) && AutopilotRun.Alarm(Parse(V4(goldens, "INTERRUPTED"), 1), 1), "the crash and interrupted goldens alarm");

            foreach (int exit in new[] { -1, 0, 1, 2, 5, 120, 3, 4 })
            {
                AutopilotRun.Session observedNo = new AutopilotRun.Session { ObservedLaunch = true }, plainNo = new AutopilotRun.Session { ObservedLaunch = false },
                    observedYes = new AutopilotRun.Session { ObservedLaunch = true, Outcome = signals };
                bool quiet = exit == 3 || exit == 4;
                Check(AutopilotRun.ObservedNoSummary(observedNo, exit) == !quiet && !AutopilotRun.ObservedNoSummary(plainNo, exit) && !AutopilotRun.ObservedNoSummary(observedYes, exit),
                      "an observed session with no summary alarms unless the exit is 3 or 4: exit " + exit);
            }
            Check(!AutopilotRun.ObservedNoSummary(null, 1), "no session, no alarm");
            Check(AutopilotRun.Alarm(new AutopilotRun.Session { ObservedLaunch = true, ExitCode = 0 }) && !AutopilotRun.Alarm(new AutopilotRun.Session { ObservedLaunch = true, ExitCode = 3 }) &&
                  !AutopilotRun.Alarm(new AutopilotRun.Session { ObservedLaunch = false, ExitCode = 1 }), "Alarm(session) adds the observed no-summary case to the summary alarms");

            BothLanguages(delegate(bool english)
            {
                string tag = english ? " (en)" : " (zh)";
                string text = AutopilotRun.ResultText(signals, 3);
                Check(text.Contains(Lang.T("ap.result.TRIAL_CODE_SIGNALS_ONLY")) && text.Contains(Lang.F("ap.runtime", "CODE_SIGNALS_ONLY", "CODE_SIGNALS_ONLY")) &&
                      !text.Contains("TRIAL_POLICY_PASSED") && !text.Contains(Lang.T("ap.restore.generic")), "the signals result names the runtime and routes nowhere" + tag);
                Dictionary<string, object> crash = Parse(V4(goldens, "FINAL-CRASH"), 1);
                string crashText = AutopilotRun.ResultText(crash, 1);
                Check(crashText.Contains(AutopilotRun.Guidance("ap.guidance.pending")) && crashText.Contains(Lang.F("ap.runtime", "RESTORE_PENDING", "MARKER_RETAINED")) &&
                      crashText.Contains(Lang.T("ap.result.HARD_STOP")), "a crash result points at Restore with the fixed guidance" + tag);
                string interruptedText = AutopilotRun.ResultText(Parse(V4(goldens, "INTERRUPTED"), 1), 1);
                Check(interruptedText.Contains(Lang.F("ap.earlier", "HARD_STOP")) && interruptedText.Contains(AutopilotRun.Guidance("ap.guidance.unknown")), "an interrupted result carries the unknown-marker guidance" + tag);
                string[][] pairs = { new[] { "RESTORE_PENDING", "MARKER_RETAINED", "ap.guidance.pending" }, new[] { "RESTORE_FAILED", "RESTORE_FAILED", "ap.guidance.pending" },
                    new[] { "RESTORE_PENDING", "MARKER_STATE_UNKNOWN", "ap.guidance.unknown" }, new[] { "RESTORE_FAILED", "RESTORE_NOT_VERIFIED", "ap.guidance.notverified" } };
                foreach (string[] pair in pairs)
                {
                    Dictionary<string, object> d = Parse(V4(goldens, "FINAL-CRASH"), 1);
                    d["runtime"] = pair[0]; d["runtime_reason"] = pair[1];
                    string t = AutopilotRun.ResultText(d, 1);
                    Check(t.Contains(AutopilotRun.Guidance(pair[2])) && !t.Contains(Lang.T("ap.restore.generic")), "guidance pair " + pair[0] + "/" + pair[1] + tag);
                }
                foreach (string code in new[] { "RUNTIME_RESTORE_BLOCKED", "RUNTIME_RESTORE_DEFERRED", "RUNTIME_RESTORE_FAILED", "RUNTIME_CLEANUP_UNPROVEN", "AUTOPILOT_LAUNCH_RESTORE_PENDING" })
                {
                    Dictionary<string, object> d = Parse(V4(goldens, "FINAL-CRASH"), 1);
                    d["code"] = code; d["runtime"] = "STOPPED"; d["runtime_reason"] = "STOPPED";
                    Check(AutopilotRun.ResultText(d, 1).Contains(Lang.T("ap.restore.generic")), "a pointer to Restore for " + code + tag);
                }
                Dictionary<string, object> blocked = Parse(V4(goldens, "FINAL-CRASH"), 1);
                blocked["runtime"] = "RESTORE_PENDING"; blocked["runtime_reason"] = "MARKER_RETAINED"; blocked["code"] = "RUNTIME_REGRESSION";
                Check(AutopilotRun.ResultText(blocked, 1).Contains(AutopilotRun.Guidance("ap.guidance.pending")), "every blocker with runtime RESTORE_PENDING points at Restore" + tag);

                foreach (string reason in new[] { "OWNER_ACTIVE", "STEAM_NOT_RUNNING", "SESSION_LOCKED", "JOB_BUSY" })
                {
                    Dictionary<string, object> d = Parse(V4(goldens, "REFUSED-DEFER"), 4);
                    d["runtime_reason"] = reason;
                    string t = AutopilotRun.ResultText(d, 4);
                    Check(t.Contains(Lang.T("ap.defer.notlaunched")) && t.Contains(english ? "installed and audited but not launched" : "已安裝並稽核，但沒有啟動遊戲") && !t.Contains(Lang.T("ap.defer.interfered")), "a proven non-start says so: " + reason + tag);
                }
                Dictionary<string, object> f6 = Parse(V4(goldens, "REFUSED-DEFER"), 4);
                f6["runtime_reason"] = "OWNER_INTERFERED";
                string f6Text = AutopilotRun.ResultText(f6, 4);
                Check(f6Text.Contains(Lang.T("ap.defer.interfered")) && !f6Text.Contains(Lang.T("ap.defer.notlaunched")) &&
                      (!english || f6Text.Contains("The trial was launched; observation was deferred because owner interference was recorded. This is not PASS. A new Start creates a new installation.")), "an F6 DEFER says the trial was launched" + tag);
                Dictionary<string, object> notRun = Parse(V4(goldens, "REFUSED-DEFER"), 4);
                notRun["runtime"] = "NOT_RUN"; notRun["runtime_reason"] = "NOT_REACHED";
                string notRunText = AutopilotRun.ResultText(notRun, 4);
                Check(notRunText.Contains(Lang.T("ap.result.DEFER")) && !notRunText.Contains(Lang.T("ap.defer.notlaunched")) && !notRunText.Contains(Lang.T("ap.defer.unknown")), "an earlier-stage DEFER claims nothing about the install" + tag);
                foreach (string[] unknown in new[] { new[] { "DEFERRED", "CLOSURE_FAILED" }, new[] { "STOPPED", "STOPPED" }, new[] { "CODE_SIGNALS_ONLY", "CLOSURE_UNOBSERVED" } })
                {
                    Dictionary<string, object> d = Parse(V4(goldens, "REFUSED-DEFER"), 4);
                    d["runtime"] = unknown[0]; d["runtime_reason"] = unknown[1];
                    string t = AutopilotRun.ResultText(d, 4);
                    Check(t.Contains(Lang.T("ap.defer.unknown")) && !t.Contains(Lang.T("ap.defer.notlaunched")) && !t.Contains(Lang.T("ap.defer.interfered")), "an unclear launch state is rendered as unknown: " + unknown[0] + "/" + unknown[1] + tag);
                }
                Dictionary<string, object> v3 = AutopilotRun.ParseSummary(Encoding.UTF8.GetBytes(V3Text()), 0);
                Check(v3 != null && AutopilotRun.ResultText(v3, 0) == Lang.T("ap.result.TRIAL_INSTALLED_AUDITED").Insert(0, "FINAL / TRIAL_INSTALLED_AUDITED (0)\n"), "a v3 result keeps its old text and gains no runtime line" + tag);

                // sessions
                AutopilotRun.Session noSummary = Observed(root, "nosum", true);
                noSummary.Finished = true; noSummary.ExitCode = 1;
                string noText = AutopilotRun.ResultText(noSummary);
                Check(noText.Contains(Lang.T("ap.summary.unreadable")) && noText.Contains(Lang.T("ap.restore.generic")) && AutopilotRun.Alarm(noSummary), "an observed run with no summary is an alarm that points at Restore" + tag);
                noSummary.ExitCode = 4;
                Check(AutopilotRun.ResultText(noSummary).Contains(Lang.T("ap.defer.unknown")) && !AutopilotRun.Alarm(noSummary), "an observed exit 4 with no summary is unknown, not a crash" + tag);
                AutopilotRun.Session plainNo = Observed(root, "plainno", false);
                plainNo.Finished = true; plainNo.ExitCode = 1;
                Check(AutopilotRun.ResultText(plainNo) == AutopilotRun.ResultText(null, 1, false), "an ordinary session without a summary keeps its old text" + tag);
                AutopilotRun.Session orphan = Observed(root, "orphan", true);
                orphan.Orphan = true; orphan.Finished = true; orphan.ExitCode = -1;
                Check(AutopilotRun.ResultText(orphan).Contains(Lang.T("ap.orphan.noresult")) && AutopilotRun.ResultText(orphan).Contains(Lang.T("ap.restore.generic")) && AutopilotRun.Alarm(orphan), "a restored observed orphan with no summary is an alarm that points at Restore" + tag);
            });

            // an exit-0 observed summary is unreadable, never a result
            AutopilotRun.Session zero = Observed(root, "zero", true);
            string zeroText = V4(goldens, "FINAL-SIGNALS").Replace("\"code\":\"TRIAL_CODE_SIGNALS_ONLY\"", "\"code\":\"TRIAL_INSTALLED_AUDITED\"").Replace("\"exit\":3", "\"exit\":0")
                .Replace("\"terminal\":\"TRIAL_CODE_SIGNALS_ONLY\"", "\"terminal\":\"TRIAL_INSTALLED_AUDITED\"").Replace("\"runtime\":\"CODE_SIGNALS_ONLY\"", "\"runtime\":\"NOT_RUN\"").Replace("\"runtime_reason\":\"CODE_SIGNALS_ONLY\"", "\"runtime_reason\":\"NOT_REACHED\"");
            File.WriteAllText(zero.SummaryPath, zeroText, new UTF8Encoding(false));
            zero.ExitCode = 0; zero.Outcome = AutopilotRun.ReadSummary(zero, 0); zero.Finished = true;
            Check(zero.Outcome == null && AutopilotRun.Alarm(zero) && AutopilotRun.ResultText(zero).Contains(Lang.T("ap.summary.unreadable")), "a v4 summary with exit 0 is shown as unreadable with the alarm");
        }

        // ------------------------------------------------------------------ the checkbox's enable guards (LAUNCH-1)

        static Dictionary<string, object> Status(object observed, bool withPaths)
        {
            Dictionary<string, object> paths = new Dictionary<string, object>();
            if (observed != null) { paths["observed_launch"] = Dict("honoured", observed, "reason", "X"); }
            return withPaths ? Dict("code_paths", paths) : new Dictionary<string, object>();
        }

        static void Guards()
        {
            Dictionary<string, object> good = Status(true, true);
            Check(AutopilotRun.ObservedGuard(good, true, true, false, false) == null, "all guards true: the checkbox may be on");
            Check(AutopilotRun.ObservedGuard(good, true, true, true, false) == "BUSY" && AutopilotRun.ObservedGuard(good, true, true, false, true) == "BUSY", "a run, another task or a series blocks it");
            Check(AutopilotRun.ObservedGuard(null, true, true, false, false) == "STATUS" && AutopilotRun.ObservedGuard(Status(true, false), true, true, false, false) == "STATUS", "an unreadable status blocks it");
            foreach (object wrong in new object[] { false, "true", 1, null })
            { Check(AutopilotRun.ObservedGuard(Status(wrong, true), true, true, false, false) == "NOT_HONOURED", "observed_launch not honoured blocks it: " + (wrong == null ? "missing" : wrong.ToString())); }
            Check(AutopilotRun.ObservedHonoured(good) && !AutopilotRun.ObservedHonoured(Status(false, true)) && !AutopilotRun.ObservedHonoured(null), "ObservedHonoured needs the bool true");
            Check(AutopilotRun.ObservedGuard(good, null, true, false, false) == "DEDICATED_UNSET", "no dedicated root or no check blocks it");
            Check(AutopilotRun.ObservedGuard(good, false, true, false, false) == "DEDICATED_INVALID", "a failed dedicated-instance check blocks it");
            Check(AutopilotRun.ObservedGuard(good, true, false, false, false) == "BASELINE", "a missing formal-save baseline blocks it");
            Check(AutopilotRun.ObservedGuard(Status(false, true), null, false, true, true) == "BUSY", "the first failing guard wins (BUSY before the rest)");
            Check(AutopilotRun.ObservedGuard(null, null, false, false, false) == "STATUS" && AutopilotRun.ObservedGuard(Status(false, true), null, false, false, false) == "NOT_HONOURED" &&
                  AutopilotRun.ObservedGuard(good, null, false, false, false) == "DEDICATED_UNSET" && AutopilotRun.ObservedGuard(good, false, false, false, false) == "DEDICATED_INVALID", "the guards are tried in a fixed order");
            Check(AutopilotRun.StartAllowed(good) == false, "the observed path alone never satisfies the three required paths");
            BothLanguages(delegate(bool english)
            {
                foreach (string code in new[] { "BUSY", "STATUS", "NOT_HONOURED", "DEDICATED_UNSET", "DEDICATED_INVALID", "BASELINE" })
                { Check(Lang.T("ap.observed.off." + code) != "ap.observed.off." + code, "guard text exists: " + code + (english ? " (en)" : " (zh)")); }
            });
        }

        // ------------------------------------------------------------------ the dedicated-instance marker (LAUNCH-7)

        static void Marker(string root, string goldens)
        {
            string check = GoldenText(goldens, "dedicated-check-for-mark.json");
            byte[] golden = Golden(goldens, "dedicated-instance-marker.golden.json"), marker;
            Check(DedicatedMark.ParseCheck(Encoding.UTF8.GetBytes(check), GoldenRoot, out marker) == null && marker != null && Same(marker, golden), "the real for-mark result yields exactly the golden marker bytes");
            Check(Encoding.ASCII.GetString(golden).Contains("caf\\u00e9.py") && golden[golden.Length - 1] == (byte)'\n', "the golden has a non-ASCII path escaped as Python does, and one newline");
            Check(Settings.Relation(GoldenRoot, GoldenRoot.ToLowerInvariant() + B) == 1, "the golden root compares equal in another spelling");
            byte[] none;
            Check(DedicatedMark.ParseCheck(Encoding.UTF8.GetBytes(check), GoldenRoot.ToLowerInvariant() + B, out none) == null, "the root is compared component-wise, case-insensitively");
            Check(DedicatedMark.ParseCheck(Encoding.UTF8.GetBytes(check), "C:" + B + "Elsewhere", out none) == "CHECK_ROOT" && none == null, "a marker for another root is refused");
            string failed = check.Replace("\"ok\": true", "\"ok\": false").Replace("\"failure\": null", "\"failure\": {\"row\":\"P8\",\"code\":\"RUNTIME_DEDICATED_ALREADY_MARKED\",\"detail\":\"a re-mark needs the owner to delete it by hand\"}");
            Check(DedicatedMark.ParseCheck(Encoding.UTF8.GetBytes(failed), GoldenRoot, out none) == "RUNTIME_DEDICATED_ALREADY_MARKED: a re-mark needs the owner to delete it by hand", "a failed row is returned as the check's own code and detail");
            List<KeyValuePair<string, string>> negatives = new List<KeyValuePair<string, string>> {
                new KeyValuePair<string, string>("CHECK_FAILURE", check.Replace("\"ok\": true", "\"ok\": false")),
                new KeyValuePair<string, string>("CHECK_FAILURE", check.Replace("\"failure\": null", "\"failure\": {\"row\":\"P8\",\"code\":\"X\",\"detail\":\"d\"}")),
                new KeyValuePair<string, string>("CHECK_OK", check.Replace("\"ok\": true", "\"ok\": 1")),
                new KeyValuePair<string, string>("CHECK_MODE", check.Replace("\"mode\": \"for-mark\"", "\"mode\": \"check\"")),
                new KeyValuePair<string, string>("CHECK_SCHEMA", check.Replace("modops.dedicated-instance-check.v1", "modops.dedicated-instance-check.v2")),
                new KeyValuePair<string, string>("CHECK_AUTHORIZES", check.Replace("\"authorizes\": \"NOTHING\"", "\"authorizes\": \"EVERYTHING\"")),
                new KeyValuePair<string, string>("CHECK_MARKER", check.Replace("\"portable_sha256\"", "\"portable\"")),
                new KeyValuePair<string, string>("CHECK_MARKER", check.Replace("\"real_instance\"", "\"extra\": 1, \"real_instance\"")),
                new KeyValuePair<string, string>("CHECK_MARKER", check.Replace("modops.dedicated-instance.v1", "modops.dedicated-instance.v0")),
                new KeyValuePair<string, string>("CHECK_ROOT_ID", check.Replace("\"12345\"", "\"0x1\"")),
                new KeyValuePair<string, string>("CHECK_ROOT_ID", check.Replace("\"12345\",", "\"12345\", \"1\",")),
                new KeyValuePair<string, string>("CHECK_REAL_INSTANCE", check.Replace("\"real_instance\": \"/ModOpsGolden/MO2\"", "\"real_instance\": \"\"")),
                new KeyValuePair<string, string>("CHECK_PORTABLE", check.Replace("e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", "E3B0")),
                new KeyValuePair<string, string>("CHECK_PROGRAM", check.Replace("\"count\": 7", "\"count\": 6")),
                new KeyValuePair<string, string>("CHECK_PROGRAM", check.Replace("\"count\": 7", "\"count\": \"7\"")),
                new KeyValuePair<string, string>("CHECK_PROGRAM", check.Replace("\"sha256\": \"18ac3e7343f016890c510e93f935261169d9e3f565436429830faf0934f4f8e4\"", "\"sha256\": \"zz\"")),
                new KeyValuePair<string, string>("CHECK_PROGRAM", check.Replace("\"bytes\": 1,", "\"bytes\": \"1\",")),
                new KeyValuePair<string, string>("CHECK_PROGRAM", check.Replace("\"path\": \"dlls/d.dll\"", "\"path\": \"dlls/d.dll\", \"more\": 1")),
                new KeyValuePair<string, string>("CHECK_UNREADABLE", check.Replace("\"count\": 7", "\"count\": NaN")),
                new KeyValuePair<string, string>("CHECK_UNREADABLE", check.Replace("\"mode\": \"for-mark\",", "\"mode\": \"for-mark\", \"mode\": \"for-mark\",")),
                new KeyValuePair<string, string>("CHECK_UNREADABLE", "\ufeff" + check),
                new KeyValuePair<string, string>("CHECK_UNREADABLE", "[]") };
            foreach (KeyValuePair<string, string> negative in negatives)
            {
                Check(DedicatedMark.ParseCheck(Encoding.UTF8.GetBytes(negative.Value), GoldenRoot, out none) == negative.Key && none == null, "check negative " + negative.Key + " (" + negative.Value.Length + " chars)");
            }
            Check(DedicatedMark.ParseCheck(new byte[DedicatedMark.CheckLimit + 1], GoldenRoot, out none) == "CHECK_UNREADABLE", "an oversize check result is refused");
            string emptyFiles = Regex.Replace(check, "\"files\": \\[.*?\\n   \\],", "\"files\": [],", RegexOptions.Singleline).Replace("\"count\": 7", "\"count\": 0");
            Check(emptyFiles != check && DedicatedMark.ParseCheck(Encoding.UTF8.GetBytes(emptyFiles), GoldenRoot, out none) == "CHECK_PROGRAM", "a program manifest with no files is refused");

            string plain = check.Replace("\"mode\": \"for-mark\"", "\"mode\": \"check\"");
            Check(DedicatedMark.CheckPassed(Encoding.UTF8.GetBytes(plain), GoldenRoot) && DedicatedMark.CheckPassed(Encoding.UTF8.GetBytes(plain), GoldenRoot.ToLowerInvariant() + B), "the check after the write passes for a plain ok result");
            Check(!DedicatedMark.CheckPassed(Encoding.UTF8.GetBytes(check), GoldenRoot) && !DedicatedMark.CheckPassed(null, GoldenRoot) && !DedicatedMark.CheckPassed(new byte[0], GoldenRoot) &&
                  !DedicatedMark.CheckPassed(Encoding.UTF8.GetBytes(plain), "C:" + B + "Elsewhere") && !DedicatedMark.CheckPassed(Encoding.UTF8.GetBytes(plain.Replace("\"ok\": true", "\"ok\": false")), GoldenRoot) &&
                  !DedicatedMark.CheckPassed(Encoding.UTF8.GetBytes(plain.Replace("\"failure\": null", "\"failure\": {}")), GoldenRoot) && !DedicatedMark.CheckPassed(Encoding.UTF8.GetBytes(plain.Replace("NOTHING", "ALL")), GoldenRoot),
                  "a for-mark result, a missing file, another root, ok false, a failure or another authorization does not pass");

            Dictionary<string, object> text = Dict("a", "x\n\"" + B + "\u0001\u00e9\u007f", "n", new List<object> { null, true, false });
            Check(Encoding.ASCII.GetString(DedicatedMark.MarkerBytes(text)) == "{\"a\":\"x" + B + "n" + B + "\"" + B + B + B + "u0001" + B + "u00e9" + B + "u007f\",\"n\":[null,true,false]}\n", "the marker writer escapes like Python's ensure_ascii and writes compact JSON");
            Check(Throws(() => DedicatedMark.MarkerBytes(Dict("x", 1.5))), "the marker writer knows no float");

            string instance = Path.Combine(root, "mark-instance");
            Directory.CreateDirectory(instance);
            DedicatedMark.WriteMarker(instance, golden);
            string path = DedicatedMark.MarkerPath(instance);
            Check(Same(File.ReadAllBytes(path), golden) && path == Path.Combine(instance, "modops", "dedicated-instance.json"), "the marker is written where the CLI reads it, with exactly the bytes");
            Check(Throws(() => DedicatedMark.WriteMarker(instance, new byte[] { 1 })) && Same(File.ReadAllBytes(path), golden), "the marker is never replaced");
            byte[] flipped = (byte[])golden.Clone();
            flipped[flipped.Length / 2] ^= 1;
            byte[] longer = new byte[golden.Length + 1];
            Array.Copy(golden, longer, golden.Length);
            Check(!DedicatedMark.RemoveOwn(instance, new byte[] { 1, 2, 3 }) && !DedicatedMark.RemoveOwn(instance, flipped) && !DedicatedMark.RemoveOwn(instance, longer) && File.Exists(path), "a marker with other bytes is not removed");
            Check(DedicatedMark.RemoveOwn(instance, golden) && !File.Exists(path) && !DedicatedMark.RemoveOwn(instance, golden), "the launcher removes only its own bytes, once");
            string notFolder = Path.Combine(root, "mark-modops-file");
            Directory.CreateDirectory(notFolder);
            File.WriteAllText(Path.Combine(notFolder, "modops"), "a file");
            Check(Throws(() => DedicatedMark.WriteMarker(notFolder, golden)), "a modops that is a file refuses");
            string pending = Path.Combine(root, "mark-pending");
            Directory.CreateDirectory(Path.Combine(pending, "modops"));
            File.WriteAllText(DedicatedMark.PendingPath(pending), "{}");
            Check(Throws(() => DedicatedMark.WriteMarker(pending, golden)) && !File.Exists(DedicatedMark.MarkerPath(pending)), "a pending launch-restore marker refuses the marking");
            Check(Throws(() => DedicatedMark.WriteMarker(Path.Combine(root, "mark-missing"), golden)), "an absent instance folder refuses");
            Check(Throws(() => DedicatedMark.WriteMarker(instance, new byte[0])) && Throws(() => DedicatedMark.WriteMarker(instance, new byte[DedicatedMark.MarkerLimit + 1])), "an empty or oversize marker refuses");
            Check(DedicatedMark.MarkerKeys.Length == 6 && DedicatedMark.ProgramKeys.Length == 4 && DedicatedMark.FileKeys.Length == 3, "the closed key lists");
        }

        // ------------------------------------------------------------------ restore (LAUNCH-11)

        const string PlanSha = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef";

        static string MarkerJson(string run)
        {
            return "{\"launch_plan_sha256\":\"" + PlanSha + "\",\"root_id\":[\"1\",\"2\"],\"run\":\"" + run.Replace("\\", "\\\\") + "\",\"snapshot_sha256\":\"" + PlanSha + "\"}";
        }

        static int Occurrences(string text, string part)
        {
            int count = 0, at = 0;
            while ((at = text.IndexOf(part, at, StringComparison.Ordinal)) >= 0) { count++; at += part.Length; }
            return count;
        }

        static LaunchRecovery.Result Parsed(int exit, params string[] lines) { return LaunchRecovery.Parse(lines, new string[0], exit); }

        static void Recovery(string root)
        {
            string ded = Path.Combine(root, "rec-ded"), run = Path.Combine(root, "rec-data", "autopilot", "run-20261013T010203456Z-0123abcd");
            Directory.CreateDirectory(Path.Combine(ded, "modops"));
            LaunchRecovery.Marker marker;
            Check(LaunchRecovery.ReadMarker(ded, out marker) == LaunchRecovery.MarkerKind.Absent && marker == null, "no marker file: absent");
            File.WriteAllText(DedicatedMark.PendingPath(ded), MarkerJson(run), new UTF8Encoding(false));
            Check(LaunchRecovery.ReadMarker(ded, out marker) == LaunchRecovery.MarkerKind.Present && marker.RunDir == run && marker.RunId == "run-20261013T010203456Z-0123abcd", "a valid marker names the dead run's folder and id");
            // D5: the timer's read must never make the restore's final delete fail. The reader opens with ReadWrite | Delete: it still reads while another handle holds the
            // marker open for writing (a reader that asked for FileShare.Read only is refused then), and a handle opened that way lets the delete go through, where the old
            // FileShare.Read share blocks it.
            Check(LaunchRecovery.MarkerShare == (FileShare.ReadWrite | FileShare.Delete), "the marker reader opens with FileShare.ReadWrite | FileShare.Delete");
            using (FileStream writer = new FileStream(DedicatedMark.PendingPath(ded), FileMode.Open, FileAccess.ReadWrite, FileShare.ReadWrite | FileShare.Delete))
            {
                Check(LaunchRecovery.ReadMarker(ded, out marker) == LaunchRecovery.MarkerKind.Present && marker != null && marker.RunDir == run, "a marker another handle holds open for writing is still read");
            }
            string markerFile = DedicatedMark.PendingPath(ded);
            bool deletedWhileRead = false, oldShareBlocks = false;
            using (FileStream reader = new FileStream(markerFile, FileMode.Open, FileAccess.Read, LaunchRecovery.MarkerShare))
            {
                try { File.Delete(markerFile); deletedWhileRead = true; } catch (IOException) { }
            }
            Check(deletedWhileRead && !File.Exists(markerFile), "the final delete succeeds while a reader with the marker share holds the file");
            File.WriteAllText(markerFile, MarkerJson(run), new UTF8Encoding(false));
            using (FileStream oldReader = new FileStream(markerFile, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                try { File.Delete(markerFile); } catch (IOException) { oldShareBlocks = true; } catch (UnauthorizedAccessException) { oldShareBlocks = true; }
            }
            Check(oldShareBlocks, "control: a reader with the old FileShare.Read share blocks the delete");
            File.Delete(markerFile);
            File.WriteAllText(DedicatedMark.PendingPath(ded), MarkerJson(run), new UTF8Encoding(false));
            string[] bad = {
                "{}", "[]", "not json", MarkerJson(run).Replace("\"root_id\"", "\"extra\":1,\"root_id\""), MarkerJson(run).Replace(PlanSha, "ABC"), MarkerJson(run).Replace("\"snapshot_sha256\":\"" + PlanSha + "\"", "\"snapshot_sha256\":\"ABC\""),
                MarkerJson(run).Replace("\"launch_plan_sha256\":\"" + PlanSha + "\"", "\"launch_plan_sha256\":\"ABC\""), MarkerJson(run).Replace("[\"1\",\"2\"]", "[\"1\"]"),
                MarkerJson(run).Replace("[\"1\",\"2\"]", "[\"01\",\"2\"]"), MarkerJson(run).Replace("\"run\":\"" + run.Replace("\\", "\\\\") + "\"", "\"run\":\"\""),
                MarkerJson(run).Replace("\"run\":\"" + run.Replace("\\", "\\\\") + "\"", "\"run\":\"relative" + B + B + "run\""),
                MarkerJson(run).Replace("\"run\":\"" + run.Replace("\\", "\\\\") + "\"", "\"run\":\"" + Drive + B + B + new string('a', 1030) + "\""),
                MarkerJson(run).Replace("\"run\":\"" + run.Replace("\\", "\\\\") + "\"", "\"run\":7"), MarkerJson(run).Replace("\"run\":\"" + run.Replace("\\", "\\\\") + "\"", "\"run\":\"" + Drive + B + B + "\"") };
            for (int i = 0; i < bad.Length; i++)
            {
                File.WriteAllText(DedicatedMark.PendingPath(ded), bad[i], new UTF8Encoding(false));
                Check(LaunchRecovery.ReadMarker(ded, out marker) == LaunchRecovery.MarkerKind.Unreadable && marker == null, "an invalid marker is unreadable, not absent: " + i);
            }
            File.Delete(DedicatedMark.PendingPath(ded));
            Directory.CreateDirectory(DedicatedMark.PendingPath(ded));
            Check(LaunchRecovery.ReadMarker(ded, out marker) == LaunchRecovery.MarkerKind.Unreadable, "a marker that is a folder is unreadable");
            Directory.Delete(DedicatedMark.PendingPath(ded));
            Check(LaunchRecovery.ButtonVisible(LaunchRecovery.MarkerKind.Present, false) && !LaunchRecovery.ButtonVisible(LaunchRecovery.MarkerKind.Present, true) &&
                  !LaunchRecovery.ButtonVisible(LaunchRecovery.MarkerKind.Unreadable, false) && !LaunchRecovery.ButtonVisible(LaunchRecovery.MarkerKind.Absent, false), "the button needs a readable marker and an idle launcher");
            Check(LaunchRecovery.GuidanceVisible(LaunchRecovery.MarkerKind.Present) && LaunchRecovery.GuidanceVisible(LaunchRecovery.MarkerKind.Unreadable) && !LaunchRecovery.GuidanceVisible(LaunchRecovery.MarkerKind.Absent), "the guidance shows whenever a marker entry exists");

            string spaced = Drive + B + "a b" + B + "run", folderWithSlash = "D" + ":" + B + "out dir" + B + "x" + B;
            Check(LaunchRecovery.Arguments(spaced, folderWithSlash) == "autopilot --recover-launch \"" + spaced + "\" --out \"" + folderWithSlash + B + "\"", "the recovery argv is exact and quoted");
            Check(!LaunchRecovery.Arguments(run, ded).Contains("--runtime") && !LaunchRecovery.Arguments(run, ded).Contains("--observed-launch"), "the recovery takes only --out");
            DateTime utc = new DateTime(2026, 10, 13, 1, 2, 3, DateTimeKind.Utc);
            string recoveryRoot = Path.Combine(root, "rec-recovery");
            HashSet<string> seen = new HashSet<string>();
            bool shape = true;
            for (int i = 0; i < 1000; i++)
            {
                string folder = LaunchRecovery.NewOutFolder(recoveryRoot, "run-20261013T010203456Z-0123abcd", utc);
                shape &= seen.Add(folder) && Regex.IsMatch(folder.Substring(recoveryRoot.Length + 1), @"\Arun-20261013T010203456Z-0123abcd-20261013T010203Z-[0-9a-f]{8}\z");
            }
            Check(shape, "1000 out folders are distinct and shaped <run id>-<utc>-<8 hex>");
            Check(Throws(() => LaunchRecovery.NewOutFolder("relative", "x", utc)) && Throws(() => LaunchRecovery.NewOutFolder(recoveryRoot, "x", DateTime.Now)), "a relative root or a local time refuses");

            string[] protectedRoots = { ded, Path.Combine(root, "rec-real"), Path.Combine(root, "rec-config"), Path.Combine(root, "rec-data") };
            string fresh = LaunchRecovery.NewOutFolder(recoveryRoot, "r", utc);
            Check(LaunchRecovery.OutProblem(fresh, run, protectedRoots) == null, "a fresh folder apart from everything passes");
            Check(LaunchRecovery.OutProblem("relative", run, protectedRoots) == "NOT_ROOTED" && LaunchRecovery.OutProblem("", run, protectedRoots) == "NOT_ROOTED", "a relative or empty folder refuses");
            Directory.CreateDirectory(fresh);
            Check(LaunchRecovery.OutProblem(fresh, run, protectedRoots) == "EXISTS", "an existing folder refuses");
            Check(LaunchRecovery.OutProblem(Path.Combine(run, "out"), run, new string[0]) == "RUN_FOLDER" && LaunchRecovery.OutProblem(run, run, new string[0]) == "RUN_FOLDER" &&
                  LaunchRecovery.OutProblem(Path.GetDirectoryName(run), run, new string[0]) == "RUN_FOLDER", "inside, equal to or around the dead run's folder refuses");
            foreach (string folder in protectedRoots)
            {
                Check(LaunchRecovery.OutProblem(Path.Combine(folder, "launch-recovery", "x"), Path.Combine(root, "rec-else", "run"), protectedRoots) == "PROTECTED" &&
                      LaunchRecovery.OutProblem(folder, Path.Combine(root, "rec-else", "run"), protectedRoots) != null &&
                      LaunchRecovery.OutProblem(Path.Combine(root, "rec-around"), Path.Combine(root, "rec-else", "run"), new[] { Path.Combine(root, "rec-around", "inner") }) == "PROTECTED", "inside, equal to or around a protected folder refuses: " + Path.GetFileName(folder));
            }
            Check(LaunchRecovery.OutProblem(Path.GetDirectoryName(ded) + B + "rec-recovery" + B + "y", Path.Combine(root, "rec-else", "run"), protectedRoots) == null &&
                  LaunchRecovery.OutProblem(ded + "-recovery", Path.Combine(root, "rec-else", "run"), protectedRoots) == null, "a sibling that shares a name prefix is not inside");
            File.WriteAllText(Path.Combine(root, "rec-file"), "x");
            Check(LaunchRecovery.OutProblem(Path.Combine(root, "rec-file", "out"), Path.Combine(root, "rec-else", "run"), protectedRoots) == "ANCESTRY", "an ancestor that is a file refuses");

            string ok = "RECOVERED: RECOVERED; record: " + Rec("recovery-record.json");
            LaunchRecovery.Result recovered = Parsed(0, ok, Lang.En("ap.guidance.next"));
            Check(recovered.Recovered && recovered.Code == "RECOVERED" && recovered.Record == Rec("recovery-record.json") && recovered.GuidanceKey == "ap.guidance.next" && !recovered.FormalBlock && !LaunchRecovery.NeedsAlarm(recovered), "exit 0 and RECOVERED");
            Check(!Parsed(1, ok).Recovered && !Parsed(4, ok).Recovered && !Parsed(5, ok).Recovered && !Parsed(2, ok).Recovered && Parsed(1, ok).Kind == "INVALID", "RECOVERED with another exit is never RECOVERED");
            Check(Parsed(0, "RECOVERED: OTHER; record: not written").Kind == "INVALID" && Parsed(0, "HARD_STOP: RECOVERED; record: x").Kind == "INVALID", "the code RECOVERED belongs to the kind RECOVERED only");
            LaunchRecovery.Result formal = Parsed(1, "HARD_STOP: FORMAL_SAVE_CHANGED; record: " + Rec("x"), "reasons: FORMAL_AFTER:FORMAL_SAVE_CHANGED", Lang.En("ap.guidance.formal"));
            Check(formal.Kind == "HARD_STOP" && formal.Exit == 1 && formal.FormalBlock && formal.GuidanceKey == "ap.guidance.formal" && formal.Reasons == "reasons: FORMAL_AFTER:FORMAL_SAVE_CHANGED" && LaunchRecovery.NeedsAlarm(formal), "HARD_STOP with the formal sentence blocks new runs and alarms");
            // repair 1 (#1): a formal-save fact is the result code itself; the S7 guidance line is not needed for the block, the alarm or the text
            LaunchRecovery.Result formalChanged = Parsed(1, "HARD_STOP: FORMAL_SAVE_CHANGED; record: not written");
            Check(formalChanged.Kind == "HARD_STOP" && formalChanged.GuidanceKey == "" && formalChanged.FormalBlock && LaunchRecovery.NeedsAlarm(formalChanged), "HARD_STOP FORMAL_SAVE_CHANGED without a guidance line still blocks new runs and alarms");
            LaunchRecovery.Result formalProtection = Parsed(1, "HARD_STOP: FORMAL_SAVE_PROTECTION_FAILED; record: not written");
            Check(formalProtection.Kind == "HARD_STOP" && formalProtection.GuidanceKey == "" && formalProtection.FormalBlock && LaunchRecovery.NeedsAlarm(formalProtection), "HARD_STOP FORMAL_SAVE_PROTECTION_FAILED without a guidance line still blocks new runs and alarms");
            LaunchRecovery.Result formalReasons = Parsed(1, "HARD_STOP: FORMAL_SAVE_CHANGED; record: " + Rec("x"), "reasons: FORMAL_AFTER:FORMAL_SAVE_CHANGED");
            Check(formalReasons.FormalBlock && formalReasons.GuidanceKey == "" && LaunchRecovery.NeedsAlarm(formalReasons), "reasons without the guidance line change nothing");
            LaunchRecovery.Result hard = Parsed(1, "HARD_STOP: RECOVERY_BINDING_FAILED; record: not written", "reasons: PREPARED:PREIMAGE; OUTCOME:LAUNCH_ROWS");
            Check(hard.Kind == "HARD_STOP" && !hard.FormalBlock && !LaunchRecovery.NeedsAlarm(hard) && hard.Record == "not written" && hard.Reasons.Contains("PREPARED:PREIMAGE"), "a plain HARD_STOP shows its reasons as text");
            LaunchRecovery.Result held = Parsed(4, "DEFER: RECOVERY_GUARD_HELD; record: not written");
            Check(held.Kind == "DEFER" && held.LiveHolder && !held.Recovered && !LaunchRecovery.NeedsAlarm(held), "DEFER RECOVERY_GUARD_HELD is the live-holder refusal");
            Check(!Parsed(4, "DEFER: RECOVERY_OWNER_ACTIVE; record: not written").LiveHolder && !Parsed(4, "DEFER: RECOVERY_CENSUS_INCOMPLETE; record: not written").LiveHolder, "the other DEFER codes are not the live-holder refusal");
            LaunchRecovery.Result failedRestore = Parsed(5, "ROLLBACK_FAILED: RUNTIME_RESTORE_FAILED; record: " + Rec("x"), "warning: record NOT_WRITTEN: OSError");
            Check(failedRestore.Kind == "ROLLBACK_FAILED" && failedRestore.Warning == "warning: record NOT_WRITTEN: OSError" && LaunchRecovery.NeedsAlarm(failedRestore), "ROLLBACK_FAILED alarms and keeps the record warning");
            // repair 2 (L1): a failed rollback and an unreadable result are all-path blockers; new runs stay blocked with their own text, never the formal-save sentence
            LaunchRecovery.Result failedFormalAfter = Parsed(5, "ROLLBACK_FAILED: RUNTIME_RESTORE_FAILED; record: " + Rec("x"), "reasons: PREPARED:PREIMAGE; FORMAL_AFTER:FORMAL_SAVE_CHANGED");
            LaunchRecovery.Result unreadable = Parsed(1, "Traceback");
            Check(failedRestore.Kind == "ROLLBACK_FAILED" && !failedRestore.FormalBlock && LaunchRecovery.BlocksNewRuns(failedRestore) && LaunchRecovery.BlockKey(failedRestore) == "ap.restoreinstance.blocked", "a failed rollback blocks new runs with the general block text");
            Check(failedFormalAfter.Kind == "ROLLBACK_FAILED" && !failedFormalAfter.FormalBlock && LaunchRecovery.NeedsAlarm(failedFormalAfter) && LaunchRecovery.BlocksNewRuns(failedFormalAfter) && LaunchRecovery.BlockKey(failedFormalAfter) == "ap.restoreinstance.blocked",
                  "a failed rollback whose reasons name a formal-save fact blocks new runs too");
            Check(unreadable.Kind == "INVALID" && !unreadable.FormalBlock && LaunchRecovery.BlocksNewRuns(unreadable) && LaunchRecovery.BlockKey(unreadable) == "ap.restoreinstance.blocked", "an unreadable result blocks new runs");
            Check(formal.FormalBlock && LaunchRecovery.BlocksNewRuns(formal) && LaunchRecovery.BlockKey(formal) == "ap.restoreinstance.formal" && LaunchRecovery.BlockKey(formalChanged) == "ap.restoreinstance.formal", "a formal-save fact keeps the formal-save sentence");
            Check(!LaunchRecovery.BlocksNewRuns(recovered) && !LaunchRecovery.BlocksNewRuns(hard) && !LaunchRecovery.BlocksNewRuns(held) && !LaunchRecovery.BlocksNewRuns(Parsed(4, "DEFER: RECOVERY_OWNER_ACTIVE; record: not written")) && !LaunchRecovery.BlocksNewRuns(Parsed(2)) &&
                  LaunchRecovery.BlockKey(recovered) == null && LaunchRecovery.BlockKey(hard) == null, "a recovery, a plain HARD_STOP, a DEFER and a usage error do not block new runs");
            // repair 3 (row 1): the block that holds in this launcher window outlives the result that set it
            string generalKey = LaunchRecovery.StrongerBlockKey(null, LaunchRecovery.BlockKey(unreadable)), formalKey = LaunchRecovery.StrongerBlockKey(null, LaunchRecovery.BlockKey(formal));
            Check(generalKey == "ap.restoreinstance.blocked" && formalKey == "ap.restoreinstance.formal" && LaunchRecovery.StrongerBlockKey(generalKey, formalKey) == formalKey && LaunchRecovery.StrongerBlockKey(formalKey, generalKey) == formalKey &&
                  LaunchRecovery.StrongerBlockKey(generalKey, null) == generalKey && LaunchRecovery.StrongerBlockKey(formalKey, LaunchRecovery.BlockKey(recovered)) == formalKey && LaunchRecovery.StrongerBlockKey(null, LaunchRecovery.BlockKey(recovered)) == null,
                  "the formal block outranks the general block and no later result lowers or clears it");
            // repair 4 (row 1): a result text made in one language is not repeated after a switch to the other, in both directions and for both kinds of block;
            // the block appears exactly once, and each language's text really ends with its own sentence (so a row cannot pass without the comparison it pins)
            bool outerLanguage = Lang.English;
            try
            {
                foreach (LaunchRecovery.Result stored in new[] { unreadable, formal })
                {
                    string key = LaunchRecovery.BlockKey(stored), inEnglish, inChinese, englishThenChinese, chineseThenEnglish;
                    Lang.English = true; inEnglish = LaunchRecovery.Text(stored);
                    Lang.English = false; inChinese = LaunchRecovery.Text(stored); englishThenChinese = LaunchRecovery.WithBlock(inEnglish, key);
                    Lang.English = true; chineseThenEnglish = LaunchRecovery.WithBlock(inChinese, key);
                    Check(inEnglish.EndsWith(Lang.En(key), StringComparison.Ordinal) && inChinese.EndsWith(Lang.Zh(key), StringComparison.Ordinal) && Lang.En(key) != Lang.Zh(key) && Lang.Zh(key) != key,
                          "each language's result text ends with its own block sentence: " + key);
                    Check(englishThenChinese == inEnglish && Occurrences(englishThenChinese, Lang.En(key)) == 1 && Occurrences(englishThenChinese, Lang.Zh(key)) == 0, "an English result text is not repeated after a switch to zh-TW: " + key);
                    Check(chineseThenEnglish == inChinese && Occurrences(chineseThenEnglish, Lang.Zh(key)) == 1 && Occurrences(chineseThenEnglish, Lang.En(key)) == 0, "a zh-TW result text is not repeated after a switch to English: " + key);
                }
            }
            finally { Lang.English = outerLanguage; }
            Check(Parsed(2).Kind == "USAGE" && Parsed(2, "garbage").Kind == "USAGE" && !Parsed(2).Recovered, "exit 2 is a usage error");
            Check(Parsed(1).Kind == "INVALID" && Parsed(1, "").Kind == "INVALID" && Parsed(1, "Traceback").Kind == "INVALID" && LaunchRecovery.NeedsAlarm(Parsed(1)), "an empty or foreign stdout is an unreadable result with the alarm");
            Check(Parsed(0, "RECOVERED: recovered; record: x").Kind == "INVALID" && Parsed(0, "RECOVERED: RECOVERED;record: x").Kind == "INVALID" && Parsed(0, " RECOVERED: RECOVERED; record: x").Kind == "INVALID" && Parsed(0, "RECOVERED: RECOVERED; record: ").Kind == "INVALID", "the first line must match exactly");
            Check(Parsed(0, ok, Lang.En("ap.guidance.next") + " ").GuidanceKey == "" && Parsed(0, ok, "reasons: x", Lang.En("ap.guidance.formal")).GuidanceKey == "ap.guidance.formal", "a guidance line counts only when it equals the fixed sentence");
            Check(Parsed(0, ok, "reasons: " + new string('x', 5000)).Reasons.Length == 4096, "a very long reasons line is cut");
            Check(Parsed(4, "DEFER: RECOVERY_GUARD_HELD; record: not written", "reasons: a", "reasons: b").Reasons == "reasons: a", "only the first reasons line is kept");

            BothLanguages(delegate(bool english)
            {
                string tag = english ? " (en)" : " (zh)";
                Check(LaunchRecovery.Text(held).Contains(Lang.T("ap.restoreinstance.held")) && LaunchRecovery.Text(held).Contains(held.FirstLine), "the live-holder refusal is shown as such with the CLI's first line" + tag);
                Check(LaunchRecovery.Text(recovered).Contains(Lang.T("ap.restoreinstance.RECOVERED")) && LaunchRecovery.Text(recovered).Contains(AutopilotRun.Guidance("ap.guidance.next")) && LaunchRecovery.Text(recovered).Contains(Lang.En("ap.guidance.next")), "RECOVERED shows the next-action sentence verbatim" + tag);
                Check(LaunchRecovery.Text(formal).Contains(Lang.T("ap.restoreinstance.formalstop")) && LaunchRecovery.Text(formal).Contains(Lang.T("ap.restoreinstance.formal")) && LaunchRecovery.Text(formal).Contains(Lang.En("ap.guidance.formal")), "the formal case shows its sentence verbatim and the block" + tag);
                foreach (LaunchRecovery.Result fact in new[] { formal, formalChanged, formalProtection })
                {
                    string shown = LaunchRecovery.Text(fact);
                    Check(shown.Contains(Lang.T("ap.restoreinstance.formal")) && shown.Contains(Lang.T("ap.restoreinstance.formalstop")) && !shown.Contains(Lang.T("ap.restoreinstance.HARD_STOP")) && !shown.Contains(Lang.En("ap.restoreinstance.HARD_STOP")) && !shown.Contains("nothing further was changed"),
                          "a formal-save fact shows the block text and never says that nothing further was changed: " + fact.Code + (fact.GuidanceKey.Length > 0 ? " with its guidance line" : " without a guidance line") + tag);
                }
                Check(LaunchRecovery.Text(hard).Contains(Lang.T("ap.restoreinstance.HARD_STOP")) && LaunchRecovery.Text(hard).Contains(hard.Reasons), "HARD_STOP shows the reasons" + tag);
                Check(LaunchRecovery.Text(Parsed(4, "DEFER: RECOVERY_OWNER_ACTIVE; record: not written")).Contains(Lang.T("ap.restoreinstance.DEFER")), "another DEFER asks to close the tools" + tag);
                Check(LaunchRecovery.Text(failedRestore).Contains(Lang.T("ap.restoreinstance.ROLLBACK_FAILED")), "ROLLBACK_FAILED is shown as a failed restore" + tag);
                foreach (LaunchRecovery.Result stuck in new[] { failedRestore, failedFormalAfter, unreadable })
                {
                    string shown = LaunchRecovery.Text(stuck);
                    Check(shown.Contains(Lang.T("ap.restoreinstance.blocked")) && !shown.Contains(Lang.T("ap.restoreinstance.formal")) && shown.EndsWith(Lang.T("ap.restoreinstance.blocked")),
                          "a " + stuck.Kind + " result shows the general block text and not the formal-save sentence" + (stuck == failedFormalAfter ? " (reasons name a formal-save fact)" : "") + tag);
                }
                Check(LaunchRecovery.Text(formal).EndsWith(Lang.T("ap.restoreinstance.formal")) && !LaunchRecovery.Text(formal).Contains(Lang.T("ap.restoreinstance.blocked")), "a formal-save fact shows the formal-save sentence last and not the general block text" + tag);
                Check(!LaunchRecovery.Text(recovered).Contains(Lang.T("ap.restoreinstance.blocked")) && !LaunchRecovery.Text(recovered).Contains(Lang.T("ap.restoreinstance.formal")) && !LaunchRecovery.Text(hard).Contains(Lang.T("ap.restoreinstance.blocked")) &&
                      !LaunchRecovery.Text(held).Contains(Lang.T("ap.restoreinstance.blocked")) && !LaunchRecovery.Text(Parsed(2)).Contains(Lang.T("ap.restoreinstance.blocked")), "a result that does not block new runs shows no block text" + tag);
                string laterRecovered = LaunchRecovery.WithBlock(LaunchRecovery.Text(recovered), generalKey);
                Check(laterRecovered.StartsWith(LaunchRecovery.Text(recovered), StringComparison.Ordinal) && laterRecovered.EndsWith("\n" + Lang.T("ap.restoreinstance.blocked"), StringComparison.Ordinal), "a RECOVERED after a blocked result still shows the block" + tag);
                Check(LaunchRecovery.WithBlock(LaunchRecovery.Text(failedRestore), "ap.restoreinstance.blocked") == LaunchRecovery.Text(failedRestore) && LaunchRecovery.WithBlock(LaunchRecovery.Text(formal), formalKey) == LaunchRecovery.Text(formal),
                      "a result that already ends with the active block text does not repeat it" + tag);
                Check(LaunchRecovery.WithBlock(LaunchRecovery.Text(failedRestore), formalKey) == LaunchRecovery.Text(failedRestore) + "\n" + Lang.T("ap.restoreinstance.formal"), "a formal block that holds after a general result is added after it" + tag);
                Check(LaunchRecovery.WithBlock(LaunchRecovery.Text(recovered), null) == LaunchRecovery.Text(recovered) && LaunchRecovery.WithBlock(null, null) == "" && LaunchRecovery.WithBlock(null, generalKey) == Lang.T("ap.restoreinstance.blocked"),
                      "with no active block nothing is added, and an empty result shows the block alone" + tag);
                Check(LaunchRecovery.Text(Parsed(2)) == Lang.T("ap.restoreinstance.usage"), "a usage error is shown as such" + tag);
                Check(LaunchRecovery.Text(Parsed(1)) == Lang.F("ap.restoreinstance.unparsed", 1) + "\n" + Lang.T("ap.restoreinstance.blocked"), "an unreadable result is shown as unreadable, with the block text" + tag);
                Check(Lang.F("ap.restoreinstance.confirm", "run-x", "OutFolder").Contains("run-x") && Lang.F("ap.restoreinstance.confirm", "run-x", "OutFolder").Contains("OutFolder"), "the confirmation names the run and the record folder" + tag);
            });
        }

        // ------------------------------------------------------------------ the termination cases (ASTRA-13)

        static void Termination(string root, string self)
        {
            string pidFile = Path.Combine(root, "term-owned.pid");
            using (JobObject job = new JobObject(false))
            {
                ChildProcess parent = ChildProcess.Start(self, "--parent \"" + pidFile + "\"", root, new ProcessStartInfo().EnvironmentVariables, job);
                for (int i = 0; i < 200 && !File.Exists(pidFile); i++) { System.Threading.Thread.Sleep(100); }
                System.Threading.Thread.Sleep(300);
                int grandchild = File.Exists(pidFile) ? int.Parse(File.ReadAllText(pidFile)) : -1;
                Check(grandchild > 0 && job.Active >= 2, "a confirmed close: the owned tree runs in the job");
                Check(job.Terminate(10000) && Gone(grandchild, 5000) && parent.WaitForExit() != 0, "a confirmed close kills the owned tree, the orphaned grandchild included");
                parent.Dispose();
            }
            string pidFile2 = Path.Combine(root, "term-launcher.pid");
            int parentId = -1, orphanChild = -1;
            JobObject lost = new JobObject(false);  // the autopilot job: no kill-on-close
            ChildProcess survivor = ChildProcess.Start(self, "--parent \"" + pidFile2 + "\"", root, new ProcessStartInfo().EnvironmentVariables, lost);
            try
            {
                parentId = survivor.Id;
                for (int i = 0; i < 200 && !File.Exists(pidFile2); i++) { System.Threading.Thread.Sleep(100); }
                orphanChild = File.Exists(pidFile2) ? int.Parse(File.ReadAllText(pidFile2)) : -1;
                lost.Dispose();  // the launcher process dies: its handle to the job closes, nothing terminates the job
                System.Threading.Thread.Sleep(1500);
                Check(!Gone(parentId, 0) && !Gone(orphanChild, 0), "launcher-only termination leaves the autopilot process and its children running");
            }
            finally
            {
                foreach (int pid in new[] { parentId, orphanChild })
                {
                    try { using (Process p = Process.GetProcessById(pid)) { p.Kill(); p.WaitForExit(5000); } } catch (Exception) { }
                }
                survivor.Dispose();
            }
            // a killed Python process: no summary, an exit code the launcher never mapped, an interrupted run that needs Restore
            string pidFile3 = Path.Combine(root, "term-killed.pid");
            AutopilotRun.Session s = AutopilotRun.NewObservedSession(Path.Combine(root, "term-data"), root, root, DateTime.UtcNow);
            AutopilotRun.Prepare(s);
            using (JobObject job = new JobObject(false))
            {
                ChildProcess python = ChildProcess.Start(self, "--parent \"" + pidFile3 + "\"", root, new ProcessStartInfo().EnvironmentVariables, job);
                for (int i = 0; i < 200 && !File.Exists(pidFile3); i++) { System.Threading.Thread.Sleep(100); }
                using (Process p = Process.GetProcessById(python.Id)) { p.Kill(); p.WaitForExit(5000); }
                int exit = python.WaitForExit();
                job.Terminate(10000);
                s.ExitCode = exit; s.Outcome = AutopilotRun.ReadSummary(s, exit); s.Finished = true;
                Check(exit != 0 && s.Outcome == null && AutopilotRun.Alarm(s), "a killed Python process leaves no summary and an alarm");
                BothLanguages(delegate(bool english)
                { Check(AutopilotRun.ResultText(s).Contains(Lang.T("ap.restore.generic")), "the killed run's result points at Restore" + (english ? " (en)" : " (zh)")); });
                python.Dispose();
            }
            // ap.close names the lock DEFER and each observed-launch case, in both languages
            BothLanguages(delegate(bool english)
            {
                string close = Lang.T("ap.close");
                string[] tokens = english ? new[] { "AUTOPILOT_TARGET_LOCKED", "if this window owns the launch", "Restore", "neither kills nor adopts it", "only this launcher is killed", "a Windows shutdown or a PC crash leaves an interrupted run that needs Restore", "Close and terminate?" }
                                          : new[] { "AUTOPILOT_TARGET_LOCKED", "若此視窗擁有該次啟動", "還原", "既不會強制結束也不會接管它", "若只有此啟動器被強制終止", "Windows 關機或電腦當機會留下需要還原的中斷執行", "確定要關閉並終止嗎" };
                foreach (string token in tokens) { Check(close.Contains(token), "ap.close says " + token + (english ? " (en)" : " (zh)")); }
            });
        }

        static bool Gone(int pid, int ms)
        {
            try { using (Process p = Process.GetProcessById(pid)) { return p.WaitForExit(ms); } }
            catch (ArgumentException) { return true; }
        }

        // ------------------------------------------------------------------ consent translation (LAUNCH-3, LAUNCH-4)

        static void Consent()
        {
            bool english = Lang.English;
            try
            {
                Lang.English = false;
                string zh = AutonomyConsent.Translation(ConsentHash);
                Check(zh != Lang.T("autonomy.translation.missing") && zh.Contains(RuleHash), "the new observed_launch statement has a translation carrying the rule hash");
                foreach (string token in new[] { "webcache", "SKSE", "既不會強制結束也不會接管它", "在它結束之前還原會拒絕執行", "只回報程式訊號，絕不回報 PASS",
                                                 "不會等我停止使用鍵盤或滑鼠", "在這些情況下，該次執行改為延後結束", "這段期間若使用鍵盤或滑鼠，原本正常的執行會改為延後結束" })
                { Check(zh.Contains(token), "the zh-TW statement says " + token); }
                Check(!zh.Contains("等待") && !zh.Contains("10 分鐘"), "the zh-TW statement no longer describes a wait for the owner to be away (owner decision 2026-10-18)");
                string zhAutopilot = AutonomyConsent.Translation("8cf9391e64c5ba7baa0a31da5b3e87a6410edf1a08995011fa6903d58595bb6d");
                Check(zhAutopilot != Lang.T("autonomy.translation.missing"), "the new autopilot statement has a translation");
                foreach (string token in new[] { "來自任何模組網站的壓縮檔", "僅以其 SHA256 識別", "MO2 .meta 檔", "這既不能證明發布者是誰，也不能證明它是真品", "視為我自己下載、僅供個人使用" })
                { Check(zhAutopilot.Contains(token), "the zh-TW autopilot statement says " + token); }
                foreach (string earlier in new[] { "be17b967f5e30338bea59f818c89c6dccf8a20942dc546f0f0af440d2726607d", "a3eacd612645013a3745343b6f7090c7137424df94cfbf22ac6433e45ae545d1" })
                { Check(AutonomyConsent.Translation(earlier) == Lang.T("autonomy.translation.missing"), "the earlier statement hash no longer has a translation: " + earlier.Substring(0, 8)); }
                Check(AutonomyConsent.Translation("e6d118391832c90444e31b7ab8ad02168263f0cb0d9e9043c6e06b979817594e") == Lang.T("autonomy.translation.missing"), "the old statement hash no longer has a translation");
                Lang.English = true;
                Check(AutonomyConsent.Translation("stale") == "(translation unavailable; the English text is authoritative)", "a stale hash still shows the English miss");
            }
            finally { Lang.English = english; }
        }

        // ------------------------------------------------------------------ wording pins (LAUNCH-10)

        static void Texts()
        {
            bool old = Lang.English;
            try
            {
                Lang.English = true;
                Check(Lang.T("ap.observed") == "Observed launch (code signals only)", "the checkbox label");
                Check(Lang.T("ap.observed.idle") == "The game starts right after the install and audit; the run does not wait for the PC to be idle. Keep the PC unlocked with Steam running, and do not use the keyboard or mouse during the roughly two minutes the game runs: input then makes the result deferred.", "the idle note says the run does not wait (owner decision 2026-10-18)");
                Check(Lang.T("ap.dedicated.confirm") == "Never play in this instance; saves of disposable trial profiles here are exempt from formal-save baseline coverage (rule v1); it becomes the only automatic launch target.", "the mark dialog text is the plan's sentence");
                Check(Lang.T("ap.restoreinstance") == "Restore the dedicated MO2 instance after an interrupted launch", "the Restore label is the plan's");
                Check(Lang.T("ap.defer.interfered") == "The trial was launched; observation was deferred because owner interference was recorded. This is not PASS. A new Start creates a new installation.", "the F6 text is the plan's sentence");
                Check(Lang.T("ap.defer.notlaunched").Contains("installed and audited but not launched"), "the non-start text says installed and audited but not launched");
                string en = Lang.T("ap.result.TRIAL_CODE_SIGNALS_ONLY");
                Check(en.Contains("code signals only") && en.Contains("not PASS") && !en.Contains("success") && !en.Contains("passed") && !en.Contains("verified"), "the signals result (en): the required terms, none of the forbidden ones");
                Lang.English = false;
                string zh = Lang.T("ap.result.TRIAL_CODE_SIGNALS_ONLY");
                Check(zh.Contains("只看程式訊號") && zh.Contains("不是 PASS") && !zh.Contains("成功") && !zh.Contains("通過") && !zh.Contains("已驗證"), "the signals result (zh): the required terms, none of the forbidden ones");
            }
            finally { Lang.English = old; }
            List<string> keys = new List<string> { "ap.observed", "ap.observed.idle", "ap.start.observed", "ap.intro.observed", "ap.target.observed", "ap.dedicated.root", "ap.dedicated.root.bad", "ap.dedicated.root.busy", "ap.dedicated.root.pending", "ap.observed.notstarted", "ap.restoreinstance.formalstop", "ap.restoreinstance.blocked",
                "ap.dedicated.mark", "ap.dedicated.confirm.head", "ap.dedicated.confirm", "ap.dedicated.state.marked", "ap.dedicated.state.unmarked", "ap.dedicated.state.pending", "ap.dedicated.marked",
                "ap.dedicated.mark.failed", "ap.restoreinstance", "ap.restoreinstance.confirm", "ap.restoreinstance.held", "ap.restoreinstance.usage", "ap.restoreinstance.out", "ap.restoreinstance.unparsed", "ap.restoreinstance.formal",
                "ap.restoreinstance.marker.unreadable", "ap.guidance.pending", "ap.guidance.unknown", "ap.guidance.notverified", "ap.guidance.next", "ap.guidance.formal", "ap.runtime", "ap.defer.notlaunched",
                "ap.defer.interfered", "ap.defer.unknown", "ap.restore.generic", "ap.summary.unreadable", "ap.close" };
            foreach (string kind in LaunchRecovery.KINDS) { keys.Add("ap.restoreinstance." + kind); }
            foreach (string code in new[] { "BUSY", "STATUS", "NOT_HONOURED", "DEDICATED_UNSET", "DEDICATED_INVALID", "BASELINE" }) { keys.Add("ap.observed.off." + code); }
            string[] forbiddenEn = { "up to date", "success", "passed", "succeeded", "healthy", "stable", "all clear", "works" }, forbiddenZh = { "已是最新", "成功", "通過", "已驗證", "穩定" };
            BothLanguages(delegate(bool english)
            {
                foreach (string key in keys)
                {
                    string text = Lang.T(key);
                    bool clean = text != key && text.Trim().Length > 0;
                    foreach (string term in english ? forbiddenEn : forbiddenZh) { clean &= !text.Contains(term); }
                    Check(clean, "new text exists and holds no forbidden term: " + key + (english ? " (en)" : " (zh)"));
                }
            });
            Check(Lang.En("ap.guidance.next") == Lang.En("ap.guidance.next").Trim() && Lang.En("missing.key") == "missing.key", "Lang.En returns the English text or the key");
            // repair 1 (#7): the rule is worded as the rule is (a full path from a drive letter, not your own instance, neither around it nor inside it), with no example drive path
            string badEn = Lang.En("ap.dedicated.root.bad"), badZh = Lang.T("ap.dedicated.root.bad");
            bool oldLang = Lang.English;
            try { Lang.English = false; badZh = Lang.T("ap.dedicated.root.bad"); } finally { Lang.English = oldLang; }
            Check(badEn == "The dedicated MO2 instance must be a full folder path that starts with a drive letter, is not your own MO2 instance, and neither contains it nor lies inside it.", "the English rule text is the plan's sentence");
            Check(badZh.Contains("以磁碟機代號開頭的完整資料夾路徑") && badZh.Contains("不能是你自己的 MO2 實例"), "the zh-TW rule text names a full folder path that starts with a drive letter");
            Check(!Regex.IsMatch(badEn + badZh, "[A-Za-z]:[\\\\/]") && !badEn.Contains("absolute") && !badEn.Contains("not, contains"), "neither language holds an example drive path or the old reversed wording");
            string notStartedEn = Lang.En("ap.observed.notstarted");
            Check(notStartedEn.Contains("did not happen") && notStartedEn.Contains("No run was started"), "an aborted observed start says that it did not happen");
            // repair 3 (row 1 c): the unreadable-result text no longer promises that RECOVERED unblocks new runs (the language-switch rows are in Recovery, group RECOV)
            string unparsedEn = Lang.En("ap.restoreinstance.unparsed"), unparsedZh = Lang.Zh("ap.restoreinstance.unparsed");
            Check(unparsedEn.Contains("stays blocked until a restore reports RECOVERED") && unparsedEn.Contains("new runs stay blocked in this launcher window until it is restarted") && unparsedZh.Contains("RECOVERED") && unparsedZh.Contains("重新啟動啟動器"),
                  "the unreadable-result text says that new runs stay blocked until the launcher restarts, in both languages");
            string blockedEn = Lang.En("ap.restoreinstance.blocked");
            Check(blockedEn.Contains("blocked in this launcher window") && blockedEn.Contains("dedicated MO2 instance and the formal saves") && blockedEn.Contains("restarting the launcher clears the block") && !blockedEn.Contains("formal-save fact"),
                  "the general block text says what to check and that a restart clears the block, and is not the formal-save sentence");
            string stopEn = Lang.En("ap.restoreinstance.formalstop");
            Check(stopEn.Contains("formal-save fact") && !stopEn.Contains("nothing further was changed") && stopEn.Contains("partly changed"), "a restore that stopped on a formal-save fact does not say that nothing further was changed");
        }
    }
}
