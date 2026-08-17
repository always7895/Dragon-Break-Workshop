package supervisor

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/outputx"
)

type RunResult struct {
	Report    PipelineReport
	Published outputx.Published
	ExitCode  int
}

func RunPipeline(planPath, packageRoot, policyPath, out string) (RunResult, error) {
	var result RunResult
	policy, err := LoadPolicy(policyPath)
	if err != nil {
		return result, fmt.Errorf("load supervisor policy: %w", err)
	}
	plan, planBytes, err := LoadPlan(planPath)
	if err != nil {
		return result, fmt.Errorf("load supervisor plan: %w", err)
	}
	packageAbs, _, err := filex.RequireDirectory(packageRoot)
	if err != nil {
		return result, fmt.Errorf("resolve package root: %w", err)
	}
	if strings.TrimSpace(out) == "" {
		out = filepath.Join(filepath.Dir(packageAbs), "ModOps-Supervisor-Pipeline-"+time.Now().Format("20060102-150405.000"))
	}
	if err := preflightArtifactIsolation(planPath, packageAbs, out, plan); err != nil {
		return result, err
	}
	tx, err := outputx.Begin(out, "SUPERVISOR_EXECUTOR_TEST_COUNCIL_REVIEW_DECISION")
	if err != nil {
		return result, err
	}
	defer tx.Abort()
	if err := os.MkdirAll(filepath.Join(tx.WorkDir, "sandbox"), 0o700); err != nil {
		return result, err
	}
	if err := os.MkdirAll(filepath.Join(tx.WorkDir, "logs"), 0o700); err != nil {
		return result, err
	}
	resolved, err := ResolvePlan(planPath, packageRoot, filepath.Join(tx.WorkDir, "sandbox"), plan, policy)
	if err != nil {
		return result, fmt.Errorf("validate supervisor plan: %w", err)
	}
	var journal Journal
	_ = journal.Add("SUPERVISOR", "PLAN_ACCEPTED", resolved.Plan.JobID)
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "supervisor-plan-resolved.json"), resolved); err != nil {
		return result, err
	}
	before := CaptureSnapshotsWithRetries(resolved.Resolved.Protected, policy.SnapshotStableReadRetries)
	_ = journal.Add("SUPERVISOR", "PROTECTED_SNAPSHOT_BEFORE", fmt.Sprintf("targets=%d", len(before.Targets)))
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "protected-before.json"), before); err != nil {
		return result, err
	}

	_ = journal.Add("EXECUTOR", "START", resolved.Resolved.Executor.ID)
	executor := RunStep(resolved.Resolved.Executor, "executor", filepath.Join(tx.WorkDir, "logs"), policy.MaxCapturedOutputBytesPerStep)
	_ = journal.Add("EXECUTOR", "FINISH", fmt.Sprintf("id=%s passed=%v exit=%d", executor.ID, executor.Passed, executor.ExitCode))
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "executor-result.json"), executor); err != nil {
		return result, err
	}

	tests := make([]StepResult, 0, len(resolved.Resolved.Tests))
	for _, step := range resolved.Resolved.Tests {
		_ = journal.Add("AUTOMATED_TEST", "START", step.ID)
		var test StepResult
		if executor.HardFailure {
			test = StepResult{ID: step.ID, Phase: "automated-test", AccessMode: step.AccessMode, Passed: false, HardFailure: true, Problems: []string{"skipped because executor produced a hard failure"}}
		} else {
			test = RunStep(step, "automated-test", filepath.Join(tx.WorkDir, "logs"), policy.MaxCapturedOutputBytesPerStep)
		}
		tests = append(tests, test)
		_ = journal.Add("AUTOMATED_TEST", "FINISH", fmt.Sprintf("id=%s passed=%v exit=%d", test.ID, test.Passed, test.ExitCode))
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "automated-test-results.json"), tests); err != nil {
		return result, err
	}

	mid := CaptureSnapshotsWithRetries(resolved.Resolved.Protected, policy.SnapshotStableReadRetries)
	midOK, midProblems := CompareSnapshots(before, mid)
	_ = journal.Add("SUPERVISOR", "PROTECTED_SNAPSHOT_AFTER_TESTS", fmt.Sprintf("unchanged=%v", midOK))

	_ = journal.Add("ADVISORY_COUNCIL", "START", resolved.Plan.AgentCouncil.Mode)
	council := RunAgentCouncil(resolved, executor, tests, before, mid, tx.WorkDir, policy)
	_ = journal.Add("ADVISORY_COUNCIL", "FINISH", fmt.Sprintf("disposition=%s receipts=%d cloud=%v", council.Disposition, council.ReceiptsAvailable, council.CloudUsed))
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "agent-council-result.json"), council); err != nil {
		return result, err
	}

	postCouncil := CaptureSnapshotsWithRetries(resolved.Resolved.Protected, policy.SnapshotStableReadRetries)
	postCouncilOK, postCouncilProblems := CompareSnapshots(before, postCouncil)
	_ = journal.Add("SUPERVISOR", "PROTECTED_SNAPSHOT_AFTER_COUNCIL", fmt.Sprintf("unchanged=%v", postCouncilOK))

	_ = journal.Add("READ_ONLY_REVIEWER", "START", resolved.Plan.Reviewer.Mode)
	review := Review(resolved, executor, tests, council, before, postCouncil, tx.WorkDir, policy.MaxCapturedOutputBytesPerStep)
	_ = journal.Add("READ_ONLY_REVIEWER", "FINISH", fmt.Sprintf("disposition=%s arbitration=%v", review.Disposition, review.RequiresArbitration))
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "read-only-review.json"), review); err != nil {
		return result, err
	}

	after := CaptureSnapshotsWithRetries(resolved.Resolved.Protected, policy.SnapshotStableReadRetries)
	protectedOK, protectedProblems := CompareSnapshots(before, after)
	_ = journal.Add("SUPERVISOR", "PROTECTED_SNAPSHOT_AFTER", fmt.Sprintf("unchanged=%v", protectedOK))
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "protected-after.json"), after); err != nil {
		return result, err
	}

	allProtectedProblems := uniqueStrings(append(append(midProblems, postCouncilProblems...), protectedProblems...))
	decision := decide(executor, tests, council, review, protectedOK, allProtectedProblems, policy, resolved.Plan.Arbitration)
	_ = journal.Add("SUPERVISOR", "DECISION", decision.DecisionClass)
	if err := journal.Verify(); err != nil {
		return result, err
	}
	journalBytes, err := journal.Bytes()
	if err != nil {
		return result, err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "pipeline-journal.jsonl"), journalBytes, 0o600); err != nil {
		return result, err
	}

	report := PipelineReport{
		SchemaVersion: "modops.supervisor-pipeline-report.v2", Version: buildinfo.Version,
		JobID: resolved.Plan.JobID, GeneratedAt: time.Now().UTC(), Mode: resolved.Plan.Mode,
		PlanSHA256: hashx.Bytes(planBytes), Executor: executor, Tests: tests, Council: council, Reviewer: review,
		ProtectedBefore: before, ProtectedAfter: after, ProtectedUnchanged: protectedOK,
		Decision: decision, JournalFinalHash: journal.FinalHash(), CurrentWorkInterference: !protectedOK,
		FormalWriteAttempted: false, ExceptionProviderInvoked: false, CodexInvoked: false,
	}
	report.Problems = append(report.Problems, allProtectedProblems...)
	report.Problems = append(report.Problems, council.Problems...)
	report.Problems = uniqueStrings(report.Problems)
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "pipeline-decision.json"), decision); err != nil {
		return result, err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "pipeline-report.json"), report); err != nil {
		return result, err
	}
	if decision.ExceptionArbitrationRequired {
		request := buildArbitrationRequest(report, resolved.Plan.Arbitration)
		if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "exception-arbitration-request.json"), request); err != nil {
			return result, err
		}
		// Compatibility alias for legacy Codex-only automation. The content remains
		// provider-neutral and never authorises automatic invocation.
		if containsFold(request.AllowedProviders, "openai-codex-cli") {
			if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "codex-arbitration-request.json"), request); err != nil {
				return result, err
			}
		}
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "pipeline-summary.md"), []byte(markdownSummary(report)), 0o600); err != nil {
		return result, err
	}
	published, err := tx.Commit()
	if err != nil {
		return result, err
	}
	result.Report = report
	result.Published = published
	switch {
	case decision.Passed:
		result.ExitCode = 0
	case decision.ExceptionArbitrationRequired:
		result.ExitCode = 10
	default:
		result.ExitCode = 1
	}
	return result, nil
}

func preflightArtifactIsolation(planPath, packageRoot, out string, plan Plan) error {
	outAbs, err := filepath.Abs(out)
	if err != nil {
		return err
	}
	for _, candidate := range []string{outAbs, outAbs + ".zip"} {
		if pathsOverlap(candidate, packageRoot) {
			return errors.New("artifact output must remain outside the immutable package root")
		}
	}
	planAbs, err := filepath.Abs(planPath)
	if err != nil {
		return err
	}
	vars, err := resolveVariables(plan.Variables, map[string]string{
		"PACKAGE_ROOT": packageRoot,
		"PLAN_DIR":     filepath.Dir(planAbs),
		"SANDBOX_ROOT": filepath.Join(filepath.Dir(outAbs), ".modops-preflight-sandbox"),
	})
	if err != nil {
		return err
	}
	for _, target := range plan.Protected {
		raw := expand(target.Path, vars)
		if strings.Contains(raw, "${") {
			// An unresolved protected target cannot safely be compared before the
			// artifact transaction creates its staging directory. Fail closed.
			return fmt.Errorf("protected target %s contains an unresolved variable during artifact isolation", target.ID)
		}
		if !filepath.IsAbs(raw) {
			raw = filepath.Join(filepath.Dir(planAbs), raw)
		}
		targetAbs, err := filepath.Abs(raw)
		if err != nil {
			return err
		}
		for _, candidate := range []string{outAbs, outAbs + ".zip"} {
			if pathsOverlap(candidate, targetAbs) {
				return fmt.Errorf("artifact output overlaps protected target %s", target.ID)
			}
		}
	}
	return nil
}

func pathsOverlap(a, b string) bool {
	return isWithin(a, b) || isWithin(b, a)
}

func decide(executor StepResult, tests []StepResult, council AgentCouncilResult, review ReviewResult, protectedOK bool, protectedProblems []string, policy Policy, arbitration ArbitrationPolicy) Decision {
	decision := Decision{
		Decision: DecisionFail, DecisionClass: "HARD_FAILURE",
		ExceptionAutomaticInvocation: false, CodexAutomaticInvocation: false,
	}
	var hard []string
	if executor.HardFailure || !executor.Passed {
		hard = append(hard, "executor did not pass")
	}
	for _, test := range tests {
		if test.HardFailure || !test.Passed {
			hard = append(hard, "automated test did not pass: "+test.ID)
		}
	}
	if !protectedOK {
		hard = append(hard, protectedProblems...)
	}
	if review.Disposition == ReviewFail {
		hard = append(hard, "read-only reviewer returned FAIL")
	}
	if len(hard) > 0 {
		decision.HardFailure = true
		decision.ExceptionArbitrationRequired = false
		decision.ExceptionMayOverride = false
		decision.CodexArbitrationRequired = false
		decision.CodexMayOverride = false
		decision.Reasons = uniqueStrings(hard)
		return decision
	}
	if council.AdvisoryQuorumRequired && (council.Disposition != CouncilPass || !council.AgreementReached) {
		decision.DecisionClass = "PENDING_REQUIRED_ADVISORY_QUORUM"
		decision.ExceptionArbitrationRequired = true
		decision.ExceptionMayOverride = true
		decision.CodexArbitrationRequired = containsFold(arbitration.AllowedProviders, "openai-codex-cli")
		decision.CodexMayOverride = decision.CodexArbitrationRequired
		decision.Reasons = uniqueStrings(append([]string{"explicit live-local qualification required an advisory quorum that was not reached"}, council.Problems...))
		return decision
	}
	if review.Disposition == ReviewPass && review.Passed {
		decision.Decision = DecisionPass
		decision.Passed = true
		switch {
		case council.NoAIFallbackUsed:
			decision.DecisionClass = "DETERMINISTIC_NO_AI_PASS"
		case council.CloudUsed:
			decision.DecisionClass = "HYBRID_MULTI_AGENT_PASS"
		case council.ReceiptsAvailable > 1:
			decision.DecisionClass = "LOCAL_MULTI_AGENT_PASS"
		default:
			decision.DecisionClass = "DETERMINISTIC_PASS"
		}
		decision.Reasons = []string{"executor passed", "all automated tests passed", "protected targets remained unchanged", "read-only reviewer passed", "AI remained advisory"}
		return decision
	}
	decision.DecisionClass = "PENDING_EXCEPTION_ARBITRATION"
	decision.ExceptionArbitrationRequired = true
	decision.ExceptionMayOverride = true
	decision.CodexArbitrationRequired = containsFold(arbitration.AllowedProviders, "openai-codex-cli")
	decision.CodexMayOverride = decision.CodexArbitrationRequired
	decision.Reasons = []string{"deterministic stages did not prove a hard failure, but advisory/reviewer evidence remained inconclusive"}
	_ = policy
	return decision
}

func buildArbitrationRequest(report PipelineReport, policy ArbitrationPolicy) ArbitrationRequest {
	refs := append([]string(nil), report.Reviewer.EvidenceRefs...)
	refs = append(refs, "pipeline-report.json", "pipeline-decision.json", "pipeline-journal.jsonl", "agent-council-result.json")
	refs = uniqueStrings(refs)
	sort.Strings(refs)
	providers := uniqueStrings(policy.AllowedProviders)
	return ArbitrationRequest{
		SchemaVersion: "modops.exception-arbitration-request.v1", JobID: report.JobID,
		PipelineDecision: report.Decision.Decision, DecisionClass: report.Decision.DecisionClass,
		HardFailure: report.Decision.HardFailure, AllowedDecisions: []string{"PASS", "FAIL"},
		EvidenceRefs: refs, AutomaticInvocation: false, AllowedProviders: providers,
		Instructions: "Exception-only final arbitration. Review only immutable cited evidence. Do not execute tools, modify files, or override a deterministic hard failure. Return one JSON receipt matching modops.exception-arbitration-receipt.v1. Approved interfaces may include Codex, Claude Code, Gemini CLI, GitHub Copilot CLI, OpenCode, or another allowlisted provider.",
	}
}

func markdownSummary(report PipelineReport) string {
	return fmt.Sprintf(`# Skyrim ModOps TW v4.4.0 RC1 Integrated Attested Operational Hardening Pipeline

`+
		"```text\nJOB_ID=%s\nDECISION=%s\nDECISION_CLASS=%s\nEXECUTOR_PASS=%v\nAUTOMATED_TESTS=%d\nAGENT_COUNCIL=%s\nAGENT_RECEIPTS=%d\nNO_AI_FALLBACK_USED=%v\nCLOUD_USED=%v\nREVIEWER=%s\nPROTECTED_UNCHANGED=%v\nCURRENT_WORK_INTERFERENCE=%v\nEXCEPTION_ARBITRATION_REQUIRED=%v\nCLOUD_AUTOMATIC_INVOCATION=false\nFORMAL_WRITE_ATTEMPTED=false\n```\n",
		report.JobID, report.Decision.Decision, report.Decision.DecisionClass, report.Executor.Passed,
		len(report.Tests), report.Council.Disposition, report.Council.ReceiptsAvailable, report.Council.NoAIFallbackUsed,
		report.Council.CloudUsed, report.Reviewer.Disposition, report.ProtectedUnchanged,
		report.CurrentWorkInterference, report.Decision.ExceptionArbitrationRequired)
}

func uniqueStrings(values []string) []string {
	seen := map[string]bool{}
	out := make([]string, 0, len(values))
	for _, value := range values {
		value = strings.TrimSpace(value)
		if value == "" || seen[strings.ToLower(value)] {
			continue
		}
		seen[strings.ToLower(value)] = true
		out = append(out, value)
	}
	sort.Slice(out, func(i, j int) bool { return strings.ToLower(out[i]) < strings.ToLower(out[j]) })
	return out
}

func containsFold(values []string, target string) bool {
	for _, value := range values {
		if strings.EqualFold(value, target) {
			return true
		}
	}
	return false
}

func FinalizeWithArbitration(pipelineDir, receiptPath, out string) (outputx.Published, Decision, error) {
	var final Decision
	if err := outputx.VerifyExtracted(pipelineDir); err != nil {
		return outputx.Published{}, final, fmt.Errorf("verify pipeline artifact: %w", err)
	}
	var report PipelineReport
	if err := jsonx.ReadFile(filepath.Join(pipelineDir, "pipeline-report.json"), 8*1024*1024, &report, true); err != nil {
		return outputx.Published{}, final, err
	}
	if !report.Decision.ExceptionArbitrationRequired || report.Decision.HardFailure || !report.Decision.ExceptionMayOverride {
		return outputx.Published{}, final, errors.New("pipeline is not eligible for exception arbitration")
	}
	requestPath := filepath.Join(pipelineDir, "exception-arbitration-request.json")
	if _, err := os.Stat(requestPath); err != nil {
		requestPath = filepath.Join(pipelineDir, "codex-arbitration-request.json")
	}
	var request ArbitrationRequest
	if err := jsonx.ReadFile(requestPath, 4*1024*1024, &request, true); err != nil {
		return outputx.Published{}, final, err
	}
	var receipt ArbitrationReceipt
	data, err := jsonx.ReadFileBytes(receiptPath, 4*1024*1024)
	if err != nil {
		return outputx.Published{}, final, err
	}
	if err := jsonx.DecodeOneUnique(data, &receipt, true, true); err != nil {
		return outputx.Published{}, final, err
	}
	if receipt.SchemaVersion != ArbitrationReceiptSchema && receipt.SchemaVersion != LegacyArbitrationSchema {
		return outputx.Published{}, final, errors.New("unsupported arbitration receipt schema")
	}
	if receipt.JobID != report.JobID || receipt.HardFailureOverride {
		return outputx.Published{}, final, errors.New("arbitration receipt identity/safety mismatch")
	}
	if receipt.Decision != DecisionPass && receipt.Decision != DecisionFail {
		return outputx.Published{}, final, errors.New("arbitration decision must be PASS or FAIL")
	}
	if !containsFold(request.AllowedProviders, receipt.Provider) {
		return outputx.Published{}, final, fmt.Errorf("arbitration provider is not allowed: %s", receipt.Provider)
	}
	zipPath := pipelineDir + ".zip"
	if _, err := os.Stat(zipPath); err != nil {
		return outputx.Published{}, final, errors.New("adjacent pipeline ZIP is required for arbitration pinning")
	}
	zipHash, err := hashx.File(zipPath)
	if err != nil {
		return outputx.Published{}, final, err
	}
	if !strings.EqualFold(zipHash, receipt.PipelineZIPSHA256) {
		return outputx.Published{}, final, errors.New("arbitration receipt pipeline ZIP SHA-256 mismatch")
	}
	allowedRefs := map[string]bool{}
	for _, ref := range request.EvidenceRefs {
		allowedRefs[ref] = true
	}
	if len(receipt.EvidenceRefs) == 0 {
		return outputx.Published{}, final, errors.New("arbitration receipt must cite evidence")
	}
	for _, ref := range receipt.EvidenceRefs {
		if !allowedRefs[ref] {
			return outputx.Published{}, final, fmt.Errorf("arbitration cited unknown evidence: %s", ref)
		}
	}
	final = Decision{
		Decision: receipt.Decision, DecisionClass: "EXCEPTION_ARBITRATION_" + strings.ToUpper(safeName(receipt.Provider)), Passed: receipt.Decision == DecisionPass,
		HardFailure: false, ExceptionArbitrationRequired: false, ExceptionAutomaticInvocation: false, ExceptionMayOverride: false,
		CodexArbitrationRequired: false, CodexAutomaticInvocation: false, CodexMayOverride: false,
		Reasons: []string{receipt.Summary},
	}
	if strings.TrimSpace(out) == "" {
		out = pipelineDir + "-Exception-Arbitration"
	}
	tx, err := outputx.Begin(out, "EXCEPTION_ONLY_FINAL_ARBITRATION")
	if err != nil {
		return outputx.Published{}, final, err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "exception-arbitration-receipt.json"), receipt); err != nil {
		return outputx.Published{}, final, err
	}
	if strings.Contains(strings.ToLower(receipt.Provider), "codex") {
		_ = atomicx.WriteJSON(filepath.Join(tx.WorkDir, "codex-arbitration-receipt.json"), receipt)
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "final-decision.json"), final); err != nil {
		return outputx.Published{}, final, err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "pipeline-reference.json"), map[string]any{
		"pipeline_directory": pipelineDir, "pipeline_zip_sha256": zipHash,
		"pipeline_report_sha256": hashOrEmpty(filepath.Join(pipelineDir, "pipeline-report.json")),
		"provider":               receipt.Provider, "automatic_invocation": false,
	}); err != nil {
		return outputx.Published{}, final, err
	}
	published, err := tx.Commit()
	return published, final, err
}

// FinalizeWithCodex is retained as a source-compatible alias for RC18 callers.
func FinalizeWithCodex(pipelineDir, receiptPath, out string) (outputx.Published, Decision, error) {
	return FinalizeWithArbitration(pipelineDir, receiptPath, out)
}

func hashOrEmpty(path string) string {
	h, _ := hashx.File(path)
	return h
}
