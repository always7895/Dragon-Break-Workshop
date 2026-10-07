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
                Check(run.Phase == "acquire" && run.PlanPath == plan.ArtifactPath, "plan output is hash-bound before acquisition");

                NewModlistStep acquireWait = run.PrepareStep();
                Check(acquireWait.Command == "acquire-new-modlist" && acquireWait.Arguments.Contains("--execute") && acquireWait.Arguments.Contains("--local"), "acquisition executes only existing command with optional local downloads");
                Write(acquireWait.ArtifactPath, "{\"schema\":\"modops.new-modlist-acquisition.v1\",\"status\":\"INCOMPLETE\"}");
                CompleteWithArtifact(run, acquireWait, "acquire-new-modlist", acquireWait.ArtifactPath, 4, "NEEDS_HUMAN", "modops.new-modlist-acquisition.v1");
                Check(run.Phase == "acquire" && run.CanResumeAcquisition && run.LastMessage.Contains("Supply the exact archive locally"), "download wait shows the backend reason, halts progression, and allows explicit acquisition retry");
                NewModlistStep acquire = run.PrepareStep();
                Check(acquire.ReportPath != acquireWait.ReportPath && acquire.ArtifactPath != acquireWait.ArtifactPath, "retry has unique report and manifest; old attempt remains");
                Write(acquire.ArtifactPath, "{\"schema\":\"modops.new-modlist-acquisition.v1\",\"status\":\"COMPLETE\"}");
                CompleteWithArtifact(run, acquire, "acquire-new-modlist", acquire.ArtifactPath, 0, "PASS", "modops.new-modlist-acquisition.v1");
                Check(run.Phase == "install", "only complete acquisition advances to install");

                NewModlistStep installWait = run.PrepareStep();
                Check(installWait.Command == "install-new-modlist" && installWait.Arguments.Contains("--execute") && installWait.Arguments.Contains("\"--trial\" \"Trial label\""), "install routes to guarded command and fixed trial");
                WriteReport(installWait.ReportPath, "install-new-modlist", "ROLLBACK_FAILED", null, null);
                Check(!run.CompleteStep(5, installWait.ReportPath) && run.Phase == "install" && run.CanResumeCurrentStep, "failed install halts progression but permits explicit replay-safe retry");
                NewModlistRun resumed = NewModlistRun.Load(run.StatePath, target, game);
                NewModlistStep install = resumed.PrepareStep();
                Check(install.ReportPath != installWait.ReportPath && install.Arguments.Contains(run.PlanPath) && install.Arguments.Contains(acquire.ArtifactPath), "resumed install gets fresh evidence paths and reuses verified plan/manifest");
                string installId = "0123456789ab";
                string receipt = Path.Combine(target, "modops", "new-installs", installId, "receipt.json");
                Directory.CreateDirectory(Path.GetDirectoryName(receipt));
                Write(receipt, "{\"schema\":\"modops.new-modlist-install.v1\",\"status\":\"COMPLETE\",\"install_id\":\"" + installId + "\"}");
                WriteReport(install.ReportPath, "install-new-modlist", "PASS", null, new Dictionary<string, string> { { receipt, Hash(receipt) } });
                Check(resumed.CompleteStep(0, install.ReportPath) && resumed.Phase == "audit" && resumed.ReceiptPath == receipt, "install receipt is accepted only from exact target output + report hash");
                run = resumed;
                var saved = Json.ReadObject(run.StatePath);
                HashSet<string> reports = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                foreach (object entry in (System.Collections.IEnumerable)saved["reports"])
                    reports.Add(Convert.ToString(((Dictionary<string, object>)entry)["path"]));
                Check(reports.SetEquals(new[] { hw.ReportPath, plan.ReportPath, acquireWait.ReportPath, acquire.ReportPath, installWait.ReportPath, install.ReportPath }),
                    "normal resume appends the new report without losing the five prior report bindings");

                NewModlistStep audit = run.PrepareStep();
                Check(audit.Command == "audit-new-trial" && audit.Arguments.Contains("--record-overrides") && audit.Arguments.Contains(receipt), "audit uses receipt and records raw overrides");
                WriteReport(audit.ReportPath, "audit-new-trial", "FAIL", null, null);
                // A failed audit stops progression, but is not a completed run eligible for observation hand-over.
                // Only an explicit retry with a receipt-bound PASS may finish this no-optional-stages pipeline.
                Check(!run.CompleteStep(1, audit.ReportPath) && run.Phase == "audit" && run.LastMessage.Contains("FAIL") &&
                    run.CanResumeCurrentStep && !run.SealCompleted(), "failed audit stops progression and remains explicitly retryable, never completed/sealed");
                CheckNoAcceptance(run);
                NewModlistRun loaded = NewModlistRun.Load(run.StatePath, target, game);
                Check(loaded.Phase == "audit" && loaded.ReceiptPath == receipt && loaded.CanResumeCurrentStep,
                    "Load preserves the failed audit stop and fixed receipt binding");
                run = loaded;

                NewModlistStep bareAudit = run.PrepareStep();
                Check(bareAudit.ReportPath != audit.ReportPath && Hash(audit.ReportPath) == BoundReportHash(run, audit.ReportPath),
                    "explicit audit retry uses fresh evidence and preserves the failed report");
                WriteReport(bareAudit.ReportPath, "audit-new-trial", "PASS", null, null);
                Check(!run.CompleteStep(0, bareAudit.ReportPath) && run.Phase == "audit" && run.LastMessage.Contains("matching successful audit section"),
                    "bare audit PASS cannot complete the pipeline");

                NewModlistStep wrongReceiptAudit = run.PrepareStep();
                WriteAuditReport(wrongReceiptAudit.ReportPath, Path.Combine(target, "other-receipt.json"), Hash(receipt));
                Check(!run.CompleteStep(0, wrongReceiptAudit.ReportPath) && run.Phase == "audit" && run.LastMessage.Contains("does not bind"),
                    "audit PASS for another receipt cannot complete the pipeline");
                NewModlistStep wrongHashAudit = run.PrepareStep();
                WriteAuditReport(wrongHashAudit.ReportPath, receipt, new string('0', 64));
                Check(!run.CompleteStep(0, wrongHashAudit.ReportPath) && run.Phase == "audit" && run.LastMessage.Contains("does not bind"),
                    "audit PASS with another receipt digest cannot complete the pipeline");
                CheckNoAcceptance(run);

                NewModlistStep passedAudit = run.PrepareStep();
                WriteAuditReport(passedAudit.ReportPath, receipt, Hash(receipt));
                Check(!run.CompleteStep(0, passedAudit.ReportPath) && run.Phase == "complete" && !run.CanResumeCurrentStep &&
                    run.LastMessage.Contains("full automation is NOT established"), "receipt-bound audit PASS is terminal without optional stages and makes no acceptance claim");
                CheckNoAcceptance(run);
                loaded = NewModlistRun.Load(run.StatePath, target, game);
                saved = Json.ReadObject(loaded.StatePath);
                Check(loaded.Phase == "complete" && loaded.ReceiptPath == receipt &&
                    object.Equals(saved["audit_report_path"], passedAudit.ReportPath) && object.Equals(saved["audit_report_sha256"], Hash(passedAudit.ReportPath)),
                    "Load resumes fixed bindings and verifies accepted artifacts/reports");
                foreach (string bound in new[] { plan.ArtifactPath, receipt, audit.ReportPath, passedAudit.ReportPath })
                {
                    byte[] original = File.ReadAllBytes(bound);
                    try
                    {
                        File.AppendAllText(bound, "\n", new UTF8Encoding(false));
                        bool refused = false;
                        try { NewModlistRun.Load(run.StatePath, target, game); }
                        catch (InvalidOperationException) { refused = true; }
                        Check(refused, "Load refuses changed bound artifact/report: " + Path.GetFileName(bound));
                    }
                    finally { File.WriteAllBytes(bound, original); }
                }
                Check(NewModlistRun.Load(run.StatePath, target, game).Phase == "complete", "byte-exact restored fixtures resume again");
            }
            catch (Exception ex) { failures++; Console.Error.WriteLine("FAIL unexpected: " + ex); }
            finally
            {
                Places.DevMode = false; Places.Root = null;
                try { if (Directory.Exists(temp)) Directory.Delete(temp, true); } catch { }
            }
            if (failures != 0) { Environment.ExitCode = 1; Console.Error.WriteLine(failures + " new-list check(s) failed"); }
            else Console.WriteLine("PASS normal new-list launcher flow, guarded command arguments, retry, receipt binding, audit terminal state, and resume bindings");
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
