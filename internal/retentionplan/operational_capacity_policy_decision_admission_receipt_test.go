package retentionplan

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

func TestEvent156OperationalCapacityPolicyDecisionAdmissionOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptRelative := "config/event156-operational-capacity-policy-decision-admission-validation-receipt.json"
	receiptPath := filepath.Join(root, filepath.FromSlash(receiptRelative))
	raw, err := os.ReadFile(receiptPath)
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatalf("read Event156 validation receipt: %v", err)
	}
	var receipt struct {
		SchemaVersion                                      string `json:"schema_version"`
		Event                                              int    `json:"event"`
		ParentEvent                                        int    `json:"parent_event"`
		Scope                                              string `json:"scope"`
		DevelopmentOnly                                    bool   `json:"development_only"`
		PlanningOnly                                       bool   `json:"planning_only"`
		ProductionScopeIncluded                            bool   `json:"production_scope_included"`
		Status                                             string `json:"status"`
		NonSelfValidatingReceipt                           bool   `json:"non_self_validating_receipt"`
		ImplementationValidationCompletedBeforeReceipt     bool   `json:"implementation_validation_completed_before_receipt_creation"`
		ReceiptCommitValidatesItself                       bool   `json:"receipt_commit_validates_itself"`
		ReceiptContainingHeadRequiresIndependentValidation bool   `json:"receipt_containing_head_requires_independent_revalidation"`
		ImplementationValidationHead                       string `json:"implementation_validation_head"`
		ImplementationTreeSHA                              string `json:"implementation_tree_sha"`
		RoutingBaseHead                                    string `json:"routing_base_head"`
		WorkflowTreeSHA                                    string `json:"workflow_tree_sha"`
		ImplementationValidationRun                        struct {
			WorkflowRunID                    int64  `json:"workflow_run_id"`
			PullRequestNumber                int    `json:"pull_request_number"`
			ExactHeadQualityJobID            int64  `json:"exact_head_quality_job_id"`
			ReproducibleWindowsHardwareJobID int64  `json:"reproducible_windows_and_hardware_job_id"`
			CodeQLSelfHostedJobID            int64  `json:"codeql_self_hosted_job_id"`
			AllRequiredJobs                  string `json:"all_required_jobs"`
		} `json:"implementation_validation_run"`
		ValidationLanes struct {
			ExactHeadCheckout                  string `json:"exact_head_checkout"`
			FullRepositoryRegression           string `json:"full_repository_regression"`
			UTF8SecretScan                     string `json:"utf8_secret_scan"`
			UTF16SecretScan                    string `json:"utf16_secret_scan"`
			Event156PolicyDecisionAdmission    string `json:"event156_policy_decision_admission"`
			Event155Continuity                 string `json:"event155_continuity"`
			Event154Continuity                 string `json:"event154_continuity"`
			Event153Continuity                 string `json:"event153_continuity"`
			Event152Continuity                 string `json:"event152_continuity"`
			Event151Continuity                 string `json:"event151_continuity"`
			LegacyScaleContinuity              string `json:"legacy_3000_5000_scale_continuity"`
			GoVet                              string `json:"go_vet"`
			WindowsRace                        string `json:"windows_race"`
			WindowsRaceTestsExecuted           bool   `json:"windows_race_tests_executed"`
			WindowsRacePassClaimed             bool   `json:"windows_race_pass_claimed"`
			ReproducibleWindowsRuntimeIdentity string `json:"reproducible_windows_runtime_identity"`
			ReadOnlyHardwareValidation         string `json:"read_only_hardware_validation"`
			SelfHostedCodeQLSARIF              string `json:"self_hosted_codeql_sarif"`
		} `json:"validation_lanes"`
		PolicyDecisionGate struct {
			ExactEvent155RequestReconstruction            bool `json:"exact_event155_request_reconstruction"`
			StrictExternalPolicyDecisionEvidence          bool `json:"strict_external_policy_decision_evidence"`
			IndependentPolicyDecisionReview               bool `json:"independent_policy_decision_review"`
			ExternalPolicyDecisionEvidenceAdmissible      bool `json:"external_policy_decision_evidence_admissible"`
			FutureBoundedGateEligibilityDecisionRecorded  bool `json:"future_bounded_gate_eligibility_decision_recorded"`
			FreshOperationalUseAuthorizationStillRequired bool `json:"fresh_operational_use_authorization_still_required"`
			SeparateOperationalCapacityUseGateRequired    bool `json:"separate_operational_capacity_use_gate_required"`
			PolicyChangeAppliedByGate                     bool `json:"policy_change_applied_by_gate"`
			OperationalCapacityUseAuthorizedByGate        bool `json:"operational_capacity_use_authorized_by_gate"`
			CapacityUsableForInstallation                 bool `json:"capacity_usable_for_installation"`
			RuntimeCapacityClaimAuthorized                bool `json:"runtime_capacity_claim_authorized"`
			ProductionCapacityAuthorized                  bool `json:"production_capacity_authorized"`
		} `json:"operational_capacity_policy_decision_gate"`
		BoundFiles map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &receipt); err != nil {
		t.Fatalf("decode Event156 validation receipt: %v", err)
	}
	if receipt.SchemaVersion != "modops.event156-operational-capacity-policy-decision-admission-validation-receipt.v1" || receipt.Event != 156 || receipt.ParentEvent != 155 || receipt.Scope != "DEVELOPMENT_ONLY_OPERATIONAL_CAPACITY_POLICY_DECISION_EVIDENCE_ADMISSION" {
		t.Fatal("unexpected Event156 validation receipt identity")
	}
	if !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceipt || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentValidation {
		t.Fatal("Event156 validation receipt governance boundary is invalid")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	if !sha40.MatchString(receipt.ImplementationValidationHead) || !sha40.MatchString(receipt.ImplementationTreeSHA) || !sha40.MatchString(receipt.RoutingBaseHead) || !sha40.MatchString(receipt.WorkflowTreeSHA) {
		t.Fatal("Event156 validation receipt contains invalid Git identities")
	}
	run := receipt.ImplementationValidationRun
	if run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactHeadQualityJobID <= 0 || run.ReproducibleWindowsHardwareJobID <= 0 || run.CodeQLSelfHostedJobID <= 0 || run.AllRequiredJobs != "PASS" {
		t.Fatal("Event156 validation receipt lacks complete implementation validation evidence")
	}
	lanes := receipt.ValidationLanes
	for name, value := range map[string]string{
		"exact-head":           lanes.ExactHeadCheckout,
		"repository":           lanes.FullRepositoryRegression,
		"utf8":                 lanes.UTF8SecretScan,
		"utf16":                lanes.UTF16SecretScan,
		"event156":             lanes.Event156PolicyDecisionAdmission,
		"event155":             lanes.Event155Continuity,
		"event154":             lanes.Event154Continuity,
		"event153":             lanes.Event153Continuity,
		"event152":             lanes.Event152Continuity,
		"event151":             lanes.Event151Continuity,
		"scale":                lanes.LegacyScaleContinuity,
		"vet":                  lanes.GoVet,
		"reproducible-windows": lanes.ReproducibleWindowsRuntimeIdentity,
		"hardware":             lanes.ReadOnlyHardwareValidation,
		"codeql":               lanes.SelfHostedCodeQLSARIF,
	} {
		if value != "PASS" {
			t.Fatalf("Event156 receipt lane %s is not PASS", name)
		}
	}
	if lanes.WindowsRace != "DEFERRED_NO_GCC" || lanes.WindowsRaceTestsExecuted || lanes.WindowsRacePassClaimed {
		t.Fatal("Event156 receipt misstates Windows race evidence")
	}
	gate := receipt.PolicyDecisionGate
	if !gate.ExactEvent155RequestReconstruction || !gate.StrictExternalPolicyDecisionEvidence || !gate.IndependentPolicyDecisionReview || !gate.ExternalPolicyDecisionEvidenceAdmissible || !gate.FutureBoundedGateEligibilityDecisionRecorded || !gate.FreshOperationalUseAuthorizationStillRequired || !gate.SeparateOperationalCapacityUseGateRequired || gate.PolicyChangeAppliedByGate || gate.OperationalCapacityUseAuthorizedByGate || gate.CapacityUsableForInstallation || gate.RuntimeCapacityClaimAuthorized || gate.ProductionCapacityAuthorized {
		t.Fatal("Event156 validation receipt widens policy or operational authority")
	}
	for name, opened := range receipt.SafetyBoundary {
		if opened {
			t.Fatalf("Event156 validation receipt opens safety boundary %s", name)
		}
	}
	if len(receipt.BoundFiles) < 10 {
		t.Fatal("Event156 validation receipt bound-file coverage is incomplete")
	}
	if _, selfBound := receipt.BoundFiles[receiptRelative]; selfBound {
		t.Fatal("Event156 validation receipt may not bind itself")
	}

	gitText := func(args ...string) string {
		t.Helper()
		cmd := exec.Command("git", append([]string{"-C", root}, args...)...)
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("git %s failed: %v", strings.Join(args, " "), err)
		}
		return strings.TrimSpace(string(out))
	}
	head := gitText("rev-parse", "HEAD")
	if gitText("rev-parse", receipt.ImplementationValidationHead+"^{tree}") != receipt.ImplementationTreeSHA {
		t.Fatal("Event156 receipt implementation-tree binding mismatch")
	}
	var receiptCommit string
	for _, candidate := range strings.Fields(gitText("log", "--format=%H", "--", receiptRelative)) {
		parents := strings.Fields(gitText("rev-list", "--parents", "-n", "1", candidate))
		if len(parents) != 2 || parents[1] != receipt.ImplementationValidationHead {
			continue
		}
		changed := strings.Fields(gitText("diff-tree", "--no-commit-id", "--name-only", "-r", receipt.ImplementationValidationHead, candidate))
		if len(changed) != 1 || filepath.ToSlash(changed[0]) != receiptRelative {
			continue
		}
		if receiptCommit != "" {
			t.Fatal("Event156 receipt lineage is ambiguous")
		}
		receiptCommit = candidate
	}
	if receiptCommit == "" {
		t.Fatal("Event156 receipt-only commit was not found from recorded implementation lineage")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, head).Run() != nil {
		t.Fatal("Event156 receipt commit is not an ancestor of the current development head")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receipt.RoutingBaseHead, receiptCommit).Run() != nil {
		t.Fatal("Event156 receipt commit is not descended from recorded routing base")
	}
	if gitText("rev-parse", receiptCommit+":.github/workflows") != receipt.WorkflowTreeSHA {
		t.Fatal("Event156 receipt workflow-tree binding mismatch")
	}
	if gitText("rev-parse", "HEAD:"+receiptRelative) != gitText("rev-parse", receiptCommit+":"+receiptRelative) {
		t.Fatal("Event156 receipt bytes changed after receipt-only commit")
	}
	for relative, binding := range receipt.BoundFiles {
		clean := filepath.ToSlash(relative)
		if !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("Event156 receipt contains unsafe bound file %q", relative)
		}
		if gitText("rev-parse", receiptCommit+":"+clean) != binding.GitBlobSHA {
			t.Fatalf("Event156 receipt historical bound blob mismatch for %s", relative)
		}
	}
}
