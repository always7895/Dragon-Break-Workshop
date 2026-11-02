using System;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text;

namespace SkyrimModOps
{
    public static class NewModlistChecks
    {
        static int failures;
        static void Check(bool ok, string note) { if (!ok) { failures++; Console.Error.WriteLine("FAIL " + note); } }
        [System.Runtime.InteropServices.DllImport("kernel32.dll", CharSet = System.Runtime.InteropServices.CharSet.Unicode, SetLastError = true)]
        static extern bool CreateDirectory(string path, IntPtr securityAttributes);
        static string HashBytes(byte[] data) { using (SHA256 sha = SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(data)).Replace("-", "").ToLowerInvariant(); }
        static void Main()
        {
            string temp = Path.Combine(Path.GetTempPath(), "modops-new-list-" + Guid.NewGuid().ToString("N"));
            string evidence = Path.Combine(temp, "private-evidence");
            try
            {
                Directory.CreateDirectory(evidence);
                Places.DevMode = true; Places.Root = temp;
                string target = Path.Combine(temp, "MO2 target"); string game = Path.Combine(temp, "Game Data");
                Directory.CreateDirectory(target); Directory.CreateDirectory(game);
                string cat = Write(Path.Combine(temp, "reviewed candidates.json"), "catalogue bytes");
                string req = Write(Path.Combine(temp, "request.json"), "request bytes");
                string local = Path.Combine(temp, "Downloads"); Directory.CreateDirectory(local);
                CheckAutomatedRefusals(temp, target, game, cat, req, local);
                CheckRemovedTrackRefusals(target, game, cat, req, local);
                NewModlistRun run = NewModlistRun.Create(target, game, cat, req, "Trial label", local);
                Check(run.Phase == "hardware" && Directory.Exists(Path.GetDirectoryName(run.StatePath)), "Create makes fresh run under test evidence");
                NewModlistStep hw = run.PrepareStep();
                Check(hw.Command == "hardware" && hw.Arguments.Contains("--json") && !hw.Arguments.Contains("--mo2") && !hw.Arguments.Contains("--report"), "hardware command leaves global switches for host");
                Check(!hw.Arguments.Contains("--json \"" + target), "hardware output is not placed in target");
                Write(hw.ArtifactPath, "{\"schema\":\"modops.hardware.v1\"}");
                CompleteWithArtifact(run, hw, "hardware", hw.ArtifactPath, 0, "PASS", "modops.hardware.v1");
                Check(run.Phase == "plan", "hardware PASS advances to plan");

                NewModlistStep plan = run.PrepareStep();
                Check(plan.Command == "plan-new-modlist" && plan.Arguments.Contains("--target-mo2") && plan.Arguments.Contains("--out"), "plan uses fixed bound inputs and target");
                Write(plan.ArtifactPath, "{\"schema\":\"modops.new-modlist-plan.v1\",\"status\":\"SELECTED\"}");
                CompleteWithArtifact(run, plan, "plan-new-modlist", plan.ArtifactPath, 0, "PASS", "modops.new-modlist-plan.v1");
                // S6a: the entire legacy post-plan route is now terminal, without a seal.
                Check(run.Phase == "blocked" && run.PlanPath == plan.ArtifactPath &&
                    !run.CanResumeAcquisition && !run.CanResumeCurrentStep &&
                    run.LastMessage.Contains("Full automatic") && run.LastMessage.Contains("S5"),
                    "Legacy planning binds its output but stops with owned S4/S5 route guidance.");
                CheckNoAcceptance(run);
                string rootDir = Path.GetDirectoryName(run.StatePath);
                string cache = Path.Combine(rootDir, "cache");
                Check(!Directory.Exists(cache) && !File.Exists(cache), "Planning never starts an acquisition cache.");
                var saved = Json.ReadObject(run.StatePath);
                Check(Convert.ToInt32(saved["attempt"]) == 2 && run.ReceiptPath.Length == 0,
                    "Exactly the hardware and plan attempts exist; no installation receipt.");
                HashSet<string> reports = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (object entry in (System.Collections.IEnumerable)saved["reports"])
                    reports.Add(Convert.ToString(((Dictionary<string, object>)entry)["path"]));
                Check(reports.SetEquals(new[] { hw.ReportPath, plan.ReportPath }),
                    "The only bound reports are the hardware and planning reports.");
                byte[] endState = File.ReadAllBytes(run.StatePath);
                int endFiles = Directory.GetFiles(rootDir, "*", SearchOption.AllDirectories).Length;
                bool blocked = false;
                try { run.PrepareStep(); }
                catch (InvalidOperationException ex) { blocked = ex.Message.Contains("terminal") && ex.Message.Contains("Full automatic"); }
                Check(blocked && File.ReadAllBytes(run.StatePath).Length == endState.Length &&
                    Hash(run.StatePath) == HashBytes(endState) &&
                    Directory.GetFiles(rootDir, "*", SearchOption.AllDirectories).Length == endFiles &&
                    !Directory.Exists(cache),
                    "Terminal PrepareStep refuses before a new attempt, report, artifact, cache or state write.");
                NewModlistRun loaded = NewModlistRun.Load(run.StatePath, target, game);
                Check(loaded.Phase == "blocked" && loaded.PlanPath == plan.ArtifactPath &&
                    !loaded.CanResumeCurrentStep && loaded.LastMessage.Contains("Full automatic"),
                    "Restart preserves terminal plan evidence and owned-route guidance.");
                CheckFreshOwnerContinuation(temp, loaded, target, local);

                // Older state files frozen in any unsealed post-plan phase are no longer dispatchable.
                foreach (string phase in new[] { "acquire", "install", "audit",
                    "localization-export", "localization-translate", "localization-build" })
                {
                    try
                    {
                        var historical = Json.ReadObject(run.StatePath);
                        historical["phase"] = phase;
                        Json.WriteObject(run.StatePath, historical);
                        NewModlistRun stale = NewModlistRun.Load(run.StatePath, target, game);
                        int attempts = Convert.ToInt32(Json.ReadObject(run.StatePath)["attempt"]);
                        int count = Directory.GetFiles(rootDir, "*", SearchOption.AllDirectories).Length;
                        byte[] before = File.ReadAllBytes(run.StatePath);
                        bool refused = false;
                        try { stale.PrepareStep(); }
                        catch (InvalidOperationException ex) { refused = ex.Message.Contains("Full automatic"); }
                        Check(refused && !stale.CanResumeCurrentStep && !stale.CanResumeAcquisition &&
                            Hash(run.StatePath) == HashBytes(before) &&
                            Convert.ToInt32(Json.ReadObject(run.StatePath)["attempt"]) == attempts &&
                            Directory.GetFiles(rootDir, "*", SearchOption.AllDirectories).Length == count &&
                            !Directory.Exists(cache),
                            "Legacy " + phase + " refuses without any post-plan writes.");
                    }
                    finally { File.WriteAllBytes(run.StatePath, endState); }
                }

                foreach (string bound in new[] { hw.ReportPath, plan.ArtifactPath, plan.ReportPath })
                {
                    byte[] original = File.ReadAllBytes(bound);
                    try
                    {
                        File.AppendAllText(bound, "\n", new UTF8Encoding(false));
                        bool refused = false;
                        try { NewModlistRun.Load(run.StatePath, target, game); }
                        catch (InvalidOperationException) { refused = true; }
                        Check(refused, "Historical plan reader refuses changed bound artifact/report: " + Path.GetFileName(bound));
                    }
                    finally { File.WriteAllBytes(bound, original); }
                }
                Check(NewModlistRun.Load(run.StatePath, target, game).Phase == "blocked" &&
                    Hash(run.StatePath) == HashBytes(endState), "Restored read-only plan evidence loads byte-exactly.");
                Check(Directory.GetDirectories(target).Length == 0 && Directory.GetFiles(target).Length == 0,
                    "No MO2 target mutation from the legacy coordinator.");
            }
            catch (Exception ex) { failures++; Console.Error.WriteLine("FAIL unexpected: " + ex); }
            finally
            {
                Places.DevMode = false; Places.Root = null;
                try { if (Directory.Exists(temp)) Directory.Delete(temp, true); } catch { }
            }
            if (failures != 0) { Environment.ExitCode = 1; Console.Error.WriteLine(failures + " new-list check(s) failed"); }
            else Console.WriteLine("PASS S6a read-only legacy planning, terminal owned-route guidance, no cache or target writes, old-state refusals, binding checks");
        }
        static void CheckAutomatedRefusals(string temp, string target, string game, string cat, string req, string local)
        {
            string automated = Write(Path.Combine(temp, "automated.json"), "{\"schema\":\"modops.new-modlist-candidates.automated-policy.v1\"}");
            int before = Directory.GetDirectories(Places.Evidence).Length;
            bool refused = false;
            try { NewModlistRun.Create(target, game, automated, req, "Automatic", local); }
            catch (InvalidOperationException ex) { refused = ex.Message.Contains("Automated-policy"); }
            Check(refused && Directory.GetDirectories(Places.Evidence).Length == before, "automated catalogue refused before a run directory is created");
            foreach (string value in new[] { "null", "{\"kind\":\"automated-policy\",\"trial_only\":true}" })
            {
                NewModlistRun run = NewModlistRun.Create(target, game, cat, req, "Review test", local);
                NewModlistStep hw = run.PrepareStep();
                CompleteWithArtifact(run, hw, "hardware", hw.ArtifactPath, 0, "PASS", "modops.hardware.v1");
                NewModlistStep plan = run.PrepareStep();
                Write(plan.ArtifactPath, "{\"schema\":\"modops.new-modlist-plan.v1\",\"status\":\"SELECTED\",\"review\":" + value + "}");
                WriteReport(plan.ReportPath, "plan-new-modlist", "PASS", plan.ArtifactPath, null);
                Check(!run.CompleteStep(0, plan.ReportPath) && run.Phase == "plan" && run.PlanPath.Length == 0 &&
                    run.LastMessage.Contains("Automated-policy"), "SELECTED plan with review key refused before artifact acceptance: " + value);
                var state = Json.ReadObject(run.StatePath);
                state["plan_path"] = plan.ArtifactPath; state["plan_sha256"] = Hash(plan.ArtifactPath); state["phase"] = "acquire";
                Json.WriteObject(run.StatePath, state);
                refused = false;
                try { NewModlistRun.Load(run.StatePath, target, game); }
                catch (InvalidOperationException ex) { refused = ex.Message.Contains("Automated-policy"); }
                Check(refused, "resume also refuses a hash-bound automated plan");
            }
        }
        // The native generation and admission track, the input materializer and the semantic patch stage are gone. A saved run that still carries one of
        // their keys, phases or schemas is refused whole; the empty values older launchers always wrote still load, and a new run writes none of them.
        static void CheckRemovedTrackRefusals(string target, string game, string cat, string req, string local)
        {
            NewModlistRun fresh = NewModlistRun.Create(target, game, cat, req, "Removed track", local);
            string[] removedKeys = { "prepare_inputs", "patch_rules", "patch_rules_sha256", "game_data_provider", "materializer_packed_inputs", "materialized_root" };
            bool leftover = false;
            foreach (string key in Json.ReadObject(fresh.StatePath).Keys)
            {
                if (Array.IndexOf(removedKeys, key) >= 0) leftover = true;
                foreach (string prefix in new[] { "admission_", "native_", "semantic_", "materializer_" }) if (key.StartsWith(prefix, StringComparison.Ordinal)) leftover = true;
            }
            Check(!leftover, "a new run state carries no key of the removed native generation and admission track");
            var legacy = Json.ReadObject(fresh.StatePath);
            legacy["prepare_inputs"] = false; legacy["patch_rules"] = ""; legacy["patch_rules_sha256"] = ""; legacy["game_data_provider"] = false;
            legacy["native_enabled"] = false; legacy["native_baseline_path"] = ""; legacy["admission_continuation"] = false; legacy["pipeline_not_autorun"] = true;
            legacy["admission_input_files"] = new List<object>(); legacy["native_description"] = new Dictionary<string, object>();
            Json.WriteObject(fresh.StatePath, legacy);
            bool loads = false;
            try { loads = NewModlistRun.Load(fresh.StatePath, target, game).Phase == "hardware"; } catch (InvalidOperationException) { }
            Check(loads, "the empty legacy values of the removed track still load");
            foreach (KeyValuePair<string, object> row in new Dictionary<string, object> {
                { "prepare_inputs", true }, { "patch_rules", "rules.json" }, { "patch_rules_sha256", "0" }, { "game_data_provider", true },
                { "materializer_packed_inputs", true }, { "materialized_root", "saved-value" }, { "admission_source_root", "saved-value" }, { "admission_manifest_path", "saved-value" },
                { "native_enabled", true }, { "native_workspace", "saved-value" }, { "native_gid", "0123456789ab" }, { "semantic_manifest_path", "saved-value" },
                { "materializer_report_path", "saved-value" }, { "materializer_game_data_external_rows", 2 },
                { "admission_input_files", new List<object> { "saved-value" } }, { "native_description", new Dictionary<string, object> { { "k", "v" } } } })
            {
                var state = Json.ReadObject(fresh.StatePath);
                state[row.Key] = row.Value;
                Json.WriteObject(fresh.StatePath, state);
                Check(LoadRefused(fresh.StatePath, target, game, "removed native generation and admission track"), "Load refuses a saved run carrying " + row.Key);
                state.Remove(row.Key);
                Json.WriteObject(fresh.StatePath, state);
            }
            foreach (string phase in new[] { "admission", "materialize", "semantic", "native-tool", "native-context", "native-review", "native-await-review",
                                              "native-admit", "native-await-invocation", "native-execute", "native-inspect", "native-package" })
            {
                var state = Json.ReadObject(fresh.StatePath);
                state["phase"] = phase;
                Json.WriteObject(fresh.StatePath, state);
                Check(LoadRefused(fresh.StatePath, target, game, "removed native generation and admission track"), "Load refuses a saved run stopped at " + phase);
                state["phase"] = "hardware";
                Json.WriteObject(fresh.StatePath, state);
            }
            foreach (string schema in new[] { "modops.launcher-new-modlist.v3", "modops.launcher-new-modlist.v5" })
            {
                var state = Json.ReadObject(fresh.StatePath);
                state["schema"] = schema;
                Json.WriteObject(fresh.StatePath, state);
                Check(LoadRefused(fresh.StatePath, target, game, "game-Data provider"), "Load refuses the removed schema " + schema);
                state["schema"] = "modops.launcher-new-modlist.v1";
                Json.WriteObject(fresh.StatePath, state);
            }
            Check(NewModlistRun.Load(fresh.StatePath, target, game).Phase == "hardware", "the restored fixture loads again");
        }
        static bool LoadRefused(string statePath, string target, string game, string expected)
        {
            try { NewModlistRun.Load(statePath, target, game); }
            catch (InvalidOperationException ex) { return ex.Message.Contains(expected); }
            return false;
        }
        static void CheckNoAcceptance(NewModlistRun run)
        {
            var saved = Json.ReadObject(run.StatePath);
            Check(object.Equals(saved["runtime_qualified"], false) && object.Equals(saved["fully_automated"], false),
                "audit never grants runtime qualification or full automation");
        }
        static string BoundReportHash(NewModlistRun run, string path)
        {
            var saved = Json.ReadObject(run.StatePath);
            foreach (object entry in (System.Collections.IEnumerable)saved["reports"])
            {
                var binding = (Dictionary<string, object>)entry;
                if (object.Equals(binding["path"], path)) return Convert.ToString(binding["sha256"]);
            }
            return "";
        }
        static void WriteAuditReport(string path, string receipt, string sha256)
        {
            WriteReport(path, "audit-new-trial", "PASS", null, null);
            var report = Json.ReadObject(path);
            report["audit"] = new Dictionary<string, object> {
                { "schema", "modops.new-trial-audit.v1" }, { "result", "PASS" },
                { "receipt", new Dictionary<string, object> { { "path", receipt }, { "sha256", sha256 } } }
            };
            Json.WriteObject(path, report);
        }
        static void CheckFreshOwnerContinuation(string root, NewModlistRun legacy, string target, string downloads)
        {
            byte[] before = File.ReadAllBytes(legacy.StatePath);
            bool refused = false;
            try { AutopilotRun.NewOwnerContinuation(root, new string('a', 64), DateTime.UtcNow); }
            catch (IOException) { refused = true; }
            Check(refused && !legacy.CanResumeAcquisition && Hash(legacy.StatePath) == HashBytes(before),
                  "Fresh owner continuation requires a bound index; legacy state never resumes or changes.");
            var first = AutopilotRun.NewSession(root, target, downloads, DateTime.UtcNow);
            var next = AutopilotRun.NewSession(root, target, downloads, DateTime.UtcNow);
            Check(first.RunId != next.RunId && first.Label != next.Label && !Directory.Exists(first.RunDir) &&
                  !Directory.Exists(next.RunDir) && !first.ObservedLaunch && !next.ObservedLaunch,
                  "Owner continuations allocate fresh run/trial identities, not legacy acquisition or launch.");
            string boundRoot = Path.Combine(Path.GetTempPath(), "mn" + Guid.NewGuid().ToString("N").Substring(0, 8));
            if (!CreateDirectory(boundRoot, IntPtr.Zero))
                throw new System.ComponentModel.Win32Exception(System.Runtime.InteropServices.Marshal.GetLastWin32Error());
            try { CheckBoundOwnerContinuation(boundRoot, legacy, target, downloads, before); }
            finally { try { Directory.Delete(boundRoot, true); } catch { } }
        }
        static void CheckBoundOwnerContinuation(string boundRoot, NewModlistRun legacy, string target, string downloads, byte[] before)
        {
            var predecessor = AutopilotRun.NewSession(boundRoot, target, downloads, DateTime.UtcNow);
            predecessor.SeriesRunId = predecessor.RunId;
            string ledgerPath = AutopilotRun.LedgerPath(boundRoot, predecessor.RunId);
            Directory.CreateDirectory(Path.GetDirectoryName(ledgerPath));
            var caps = new AutopilotRun.Spend(10000, 1000000000, 10000, 1000000000, 1000000000, 10000, 10000, 100000).ToObject();
            var ledger = new Dictionary<string, object> {
                { "schema", "modops.acquisition-ledger.v2" }, { "series", new string('b', 64) },
                { "policy_sha256", DelegatedRoute.Sha(DelegatedRoute.Canon(caps)) }, { "caps", caps },
                { "counters", AutopilotRun.Spend.Zero.ToObject() }, { "stop", null }, { "sequence", 0 },
                { "carried_from", null }, { "lowered", new object[0] } };
            ledger["sha256"] = DelegatedRoute.Sha(DelegatedRoute.Canon(ledger));
            byte[] ledgerBytes = DelegatedRoute.Utf8(DelegatedRoute.Canon(ledger) + "\n");
            File.WriteAllBytes(ledgerPath, ledgerBytes);
            var handoff = new Dictionary<string, object> {
                { "schema", "modops.external-file-handoff.v1" }, { "reason", "SYNTHETIC" }, { "community", "synthetic" },
                { "author", "Synthetic Author" }, { "page_url", "https://example.org/mod" }, { "mod_id", "1" },
                { "mod_name", "Synthetic Mod" }, { "file_id", "2" }, { "file_name", "Synthetic" }, { "file_version", "1" },
                { "archive_name", "Synthetic.zip" }, { "destination", downloads },
                { "rights", new Dictionary<string, object> { { "retrieval", "allowed" }, { "install", "allowed" }, { "other", "unknown" } } },
                { "expected", new Dictionary<string, object> { { "type", "SHA256" }, { "value", new string('c', 64) } } },
                { "observed", "NOT_OBSERVED" }, { "integrity", new Dictionary<string, object> {
                    { "expected_sha256", new string('c', 64) }, { "nexus_md5", null }, { "publisher_integrity", "NOT_ESTABLISHED" } } },
                { "authority", "NONE" }, { "acquisition", "NOT_AUTHORIZED" } };
            byte[] handoffBytes = DelegatedRoute.Utf8(DelegatedRoute.Canon(handoff) + "\n");
            string handoffSha = DelegatedRoute.Sha(handoffBytes);
            string relative = "cache/handoffs/external-file-handoff-" + handoffSha + ".json";
            string handoffPath = Path.Combine(predecessor.RunDir, relative.Replace('/', Path.DirectorySeparatorChar));
            Directory.CreateDirectory(Path.GetDirectoryName(handoffPath)); File.WriteAllBytes(handoffPath, handoffBytes);
            var index = new Dictionary<string, object> {
                { "schema", "modops.acquisition-evidence-index.v1" }, { "run_id", predecessor.RunId }, { "series", new string('b', 64) },
                { "ledger", new Dictionary<string, object> { { "path", "work/acq-ledger/ledger.json" }, { "sha256", DelegatedRoute.Sha(ledgerBytes) } } },
                { "handoffs", new object[] { new Dictionary<string, object> { { "path", relative }, { "sha256", handoffSha } } } },
                { "quota", new object[0] } };
            byte[] indexBytes = DelegatedRoute.Utf8(DelegatedRoute.Canon(index) + "\n");
            File.WriteAllBytes(AutopilotRun.IndexPath(boundRoot, predecessor.RunId), indexBytes);
            var reference = new Dictionary<string, object> { { "run_id", predecessor.RunId }, { "series", new string('b', 64) },
                { "sha256", DelegatedRoute.Sha(ledgerBytes) }, { "index_sha256", DelegatedRoute.Sha(indexBytes) } };
            var prior = new Dictionary<string, object> { { "last_run_id", predecessor.RunId }, { "last_trial_id", predecessor.Label },
                { "last_terminal", "NEEDS_OWNER_ACTION" }, { "evidence_sha256", null }, { "ledger", reference }, { "handoff_sha256", null } };
            AutopilotRun.WriteContinuation(boundRoot, predecessor, AutopilotRun.Spend.Zero, prior);
            File.WriteAllText(Path.Combine(predecessor.RunDir, "run.json"),
                "{\"inputs\":{\"trial\":" + DelegatedRoute.Canon(predecessor.Label) + "}}", new UTF8Encoding(false));
            var ownerFirst = AutopilotRun.NewOwnerContinuation(boundRoot, handoffSha, DateTime.UtcNow);
            var ownerNext = AutopilotRun.NewOwnerContinuation(boundRoot, handoffSha, DateTime.UtcNow);
            string legacyRun = Path.GetFileName(Path.GetDirectoryName(legacy.StatePath));
            string legacyTrial = Convert.ToString(Json.ReadObject(legacy.StatePath)["trial"]);
            Check(ownerFirst.RunId != ownerNext.RunId && ownerFirst.Label != ownerNext.Label &&
                  ownerFirst.RunId != predecessor.RunId && ownerNext.RunId != predecessor.RunId &&
                  ownerFirst.Label != predecessor.Label && ownerNext.Label != predecessor.Label &&
                  ownerFirst.RunId != legacyRun && ownerNext.RunId != legacyRun &&
                  ownerFirst.Label != legacyTrial && ownerNext.Label != legacyTrial &&
                  !Directory.Exists(ownerFirst.RunDir) && !Directory.Exists(ownerNext.RunDir) &&
                  !ownerFirst.ObservedLaunch && !ownerNext.ObservedLaunch && Hash(legacy.StatePath) == HashBytes(before),
                  "Bound owner continuations allocate fresh identities without a run directory or launch.");
        }

        static void CompleteWithArtifact(NewModlistRun run, NewModlistStep step, string stage, string artifact, int code, string status, string schema)
        {
            if (code == 0) Write(artifact, "{\"schema\":\"" + schema + "\"" + (schema == "modops.new-modlist-acquisition.v1" ? ",\"status\":\"COMPLETE\"" : schema == "modops.new-modlist-plan.v1" ? ",\"status\":\"SELECTED\"" : "") + "}");
            WriteReport(step.ReportPath, stage, status, artifact, null);
            run.CompleteStep(code, step.ReportPath);
        }
        static void WriteReport(string path, string stage, string status, string artifact, Dictionary<string, string> extra)
        {
            Dictionary<string, object> outputs = new Dictionary<string, object>();
            if (artifact != null) outputs.Add(artifact, Hash(artifact));
            if (extra != null) foreach (KeyValuePair<string, string> pair in extra) outputs.Add(pair.Key, pair.Value);
            Dictionary<string, object> d = new Dictionary<string, object> {
                { "schema", "modops.stage-report.v1" }, { "stage", stage }, { "status", status },
                { "outputs", outputs }, { "findings", new object[0] },
                { "human_actions", status == "NEEDS_HUMAN" ? new object[] { new Dictionary<string, object> { { "code", "ARCHIVE_MISSING" }, { "text", "Supply the exact archive locally" } } } : new object[0] }
            };
            Json.WriteObject(path, d);
        }
        static string Write(string path, string text) { Directory.CreateDirectory(Path.GetDirectoryName(path)); File.WriteAllText(path, text, new UTF8Encoding(false)); return path; }
        static string Hash(string path) { using (SHA256 sha = SHA256.Create()) using (FileStream f = File.OpenRead(path)) return BitConverter.ToString(sha.ComputeHash(f)).Replace("-", "").ToLowerInvariant(); }
    }
}
