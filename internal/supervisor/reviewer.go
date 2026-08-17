package supervisor

import (
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/jsonx"
)

func Review(plan ResolvedPlan, executor StepResult, tests []StepResult, council AgentCouncilResult, before, after SnapshotSet, artifactWorkDir string, maxOutput int64) ReviewResult {
	result := ReviewResult{Mode: plan.Plan.Reviewer.Mode, Disposition: ReviewPass, ProtectedUnchanged: true}
	protectedOK, snapshotProblems := CompareSnapshots(before, after)
	result.ProtectedUnchanged = protectedOK
	if !protectedOK {
		result.Disposition = ReviewFail
		for _, problem := range snapshotProblems {
			result.Findings = append(result.Findings, ReviewFinding{Code: "PROTECTED_STATE_DRIFT", Severity: "CRITICAL", Message: problem, EvidenceRefs: []string{"protected-before.json", "protected-after.json"}})
		}
	}
	if !executor.Passed {
		result.Disposition = ReviewFail
		result.Findings = append(result.Findings, ReviewFinding{Code: "EXECUTOR_FAILED", Severity: "ERROR", Message: strings.Join(executor.Problems, "; "), EvidenceRefs: []string{"executor-result.json", executor.StdoutPath, executor.StderrPath}})
	}
	for _, test := range tests {
		if !test.Passed {
			result.Disposition = ReviewFail
			result.Findings = append(result.Findings, ReviewFinding{Code: "AUTOMATED_TEST_FAILED", Severity: "ERROR", Message: test.ID + ": " + strings.Join(test.Problems, "; "), EvidenceRefs: []string{"automated-test-results.json", test.StdoutPath, test.StderrPath}})
		}
	}
	// AI agents are advisory. Their disagreement can make a clean deterministic case
	// inconclusive, but it can never create or override a deterministic hard failure.
	if result.Disposition != ReviewFail && council.Enabled {
		switch council.Disposition {
		case CouncilPass:
			// No change. Deterministic review remains authoritative.
		case CouncilFail:
			result.Disposition = ReviewInconclusive
			result.RequiresArbitration = true
			result.Findings = append(result.Findings, ReviewFinding{
				Code: "AGENT_COUNCIL_ADVISORY_FAIL", Severity: "WARN",
				Message:      "one or more advisory agents reported FAIL; deterministic hard-failure gates did not independently confirm it",
				EvidenceRefs: []string{"agent-council-result.json"},
			})
		case CouncilDefer:
			result.Disposition = ReviewInconclusive
			result.RequiresArbitration = true
			result.Findings = append(result.Findings, ReviewFinding{
				Code: "AGENT_COUNCIL_INCONCLUSIVE", Severity: "WARN",
				Message: strings.Join(council.Problems, "; "), EvidenceRefs: []string{"agent-council-result.json"},
			})
		default:
			result.Disposition = ReviewInconclusive
			result.RequiresArbitration = true
			result.Findings = append(result.Findings, ReviewFinding{Code: "AGENT_COUNCIL_INVALID_DISPOSITION", Severity: "WARN", Message: council.Disposition, EvidenceRefs: []string{"agent-council-result.json"}})
		}
	}
	for _, raw := range plan.Plan.Reviewer.RequiredEvidence {
		path := expand(raw, map[string]string{"PACKAGE_ROOT": plan.PackageRoot, "PLAN_DIR": filepath.Dir(plan.PlanPath), "SANDBOX_ROOT": plan.SandboxRoot})
		if !filepath.IsAbs(path) {
			path = filepath.Join(plan.SandboxRoot, path)
		}
		abs, err := filepath.Abs(path)
		if err != nil {
			result.Disposition = ReviewFail
			result.Findings = append(result.Findings, ReviewFinding{Code: "EVIDENCE_PATH_INVALID", Severity: "ERROR", Message: err.Error()})
			continue
		}
		if _, _, err := filex.RequireRegular(abs); err != nil {
			result.Disposition = ReviewInconclusive
			result.RequiresArbitration = true
			result.Findings = append(result.Findings, ReviewFinding{Code: "REQUIRED_EVIDENCE_MISSING", Severity: "WARN", Message: abs + ": " + err.Error()})
		}
	}
	if plan.Plan.Reviewer.Mode == "EXTERNAL_READ_ONLY_JSON" && plan.Resolved.Reviewer != nil {
		external := RunStep(*plan.Resolved.Reviewer, "reviewer", filepath.Join(artifactWorkDir, "logs"), maxOutput)
		result.ExternalStep = &external
		if !external.Passed {
			result.Disposition = ReviewInconclusive
			result.RequiresArbitration = true
			result.Findings = append(result.Findings, ReviewFinding{Code: "REVIEWER_EXECUTION_FAILED", Severity: "WARN", Message: strings.Join(external.Problems, "; "), EvidenceRefs: []string{external.StdoutPath, external.StderrPath}})
		} else {
			stdoutPath := filepath.Join(artifactWorkDir, filepath.FromSlash(external.StdoutPath))
			data, err := os.ReadFile(stdoutPath)
			if err != nil {
				result.Disposition = ReviewInconclusive
				result.RequiresArbitration = true
				result.Findings = append(result.Findings, ReviewFinding{Code: "REVIEWER_OUTPUT_UNAVAILABLE", Severity: "WARN", Message: err.Error()})
			} else {
				var receipt ReviewerReceipt
				if err := jsonx.DecodeOneUnique(extractJSONObject(data), &receipt, true, true); err != nil || receipt.SchemaVersion != ReviewerReceiptSchema {
					result.Disposition = ReviewInconclusive
					result.RequiresArbitration = true
					message := "reviewer receipt schema/JSON invalid"
					if err != nil {
						message += ": " + err.Error()
					}
					result.Findings = append(result.Findings, ReviewFinding{Code: "REVIEWER_OUTPUT_INVALID", Severity: "WARN", Message: message, EvidenceRefs: []string{external.StdoutPath}})
				} else {
					applyReviewerReceipt(&result, receipt)
				}
			}
		}
	}
	if len(result.Findings) > plan.Plan.Reviewer.MaxFindings {
		result.Findings = result.Findings[:plan.Plan.Reviewer.MaxFindings]
		result.Problems = append(result.Problems, "review findings exceeded configured limit")
		result.Disposition = ReviewFail
	}
	refSet := map[string]bool{}
	for _, ref := range result.EvidenceRefs {
		if strings.TrimSpace(ref) != "" {
			refSet[ref] = true
		}
	}
	for _, finding := range result.Findings {
		for _, ref := range finding.EvidenceRefs {
			if strings.TrimSpace(ref) != "" {
				refSet[ref] = true
			}
		}
	}
	for _, ref := range plan.Plan.Reviewer.RequiredEvidenceRefs {
		refSet[ref] = true
	}
	result.EvidenceRefs = result.EvidenceRefs[:0]
	for ref := range refSet {
		result.EvidenceRefs = append(result.EvidenceRefs, ref)
	}
	sort.Strings(result.EvidenceRefs)
	switch result.Disposition {
	case ReviewPass:
		result.Passed = true
		if council.NoAIFallbackUsed {
			result.Summary = "deterministic no-AI executor, tests, protected-state snapshots, and reviewer passed"
		} else {
			result.Summary = "executor, automated tests, advisory council, protected-state snapshots, and read-only review passed"
		}
	case ReviewFail:
		result.Passed = false
		result.Summary = "read-only reviewer found a deterministic failure"
	case ReviewInconclusive:
		result.Passed = false
		result.RequiresArbitration = true
		result.Summary = "read-only review remained inconclusive; optional exception arbitration may be requested"
	default:
		result.Passed = false
		result.RequiresArbitration = true
		result.Problems = append(result.Problems, "invalid review disposition")
		result.Disposition = ReviewInconclusive
	}
	return result
}

func applyReviewerReceipt(result *ReviewResult, receipt ReviewerReceipt) {
	result.Findings = append(result.Findings, receipt.Findings...)
	result.EvidenceRefs = append(result.EvidenceRefs, receipt.EvidenceRefs...)
	switch receipt.Disposition {
	case ReviewPass:
		if result.Disposition == ReviewPass {
			result.Summary = receipt.Summary
		}
	case ReviewFail:
		result.Disposition = ReviewFail
		result.Summary = receipt.Summary
	case ReviewInconclusive:
		if result.Disposition != ReviewFail {
			result.Disposition = ReviewInconclusive
		}
		result.RequiresArbitration = true
		result.Summary = receipt.Summary
	default:
		result.Disposition = ReviewInconclusive
		result.RequiresArbitration = true
		result.Problems = append(result.Problems, fmt.Sprintf("unsupported reviewer disposition: %s", receipt.Disposition))
	}
	if receipt.RequiresArbitration {
		result.RequiresArbitration = true
		if result.Disposition == ReviewPass {
			result.Disposition = ReviewInconclusive
		}
	}
}
