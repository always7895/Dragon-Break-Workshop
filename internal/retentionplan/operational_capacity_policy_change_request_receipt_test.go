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

func TestEvent155OperationalCapacityPolicyChangeRequestOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptRelative := "config/event155-operational-capacity-policy-change-request-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptRelative)))
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatalf("read Event155 validation receipt: %v", err)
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
			Event155PolicyChangeRequest        string `json:"event155_operational_capacity_policy_change_request"`
			Event154Continuity                 string `json:"event154_continuity"`
			Event153Continuity                 string `json:"event153_continuity"`
			Event152Continuity                 string `json:"event152_continuity"`
			Event151Continuity                 string `json:"event151_continuity"`
			Legacy30005000ScaleContinuity      string `json:"legacy_3000_5000_scale_continuity"`
			GoVet                              string `json:"go_vet"`
			WindowsRace                        string `json:"windows_race"`
			WindowsRaceTestsExecuted           bool   `json:"windows_race_tests_executed"`
			WindowsRacePassClaimed             bool   `json:"windows_race_pass_claimed"`
			ReproducibleWindowsRuntimeIdentity string `json:"reproducible_windows_runtime_identity"`
			ReadOnlyHardwareValidation         string `json:"read_only_hardware_validation"`
			SelfHostedCodeQLSARIF              string `json:"self_hosted_codeql_sarif"`
		} `json:"validation_lanes"`
		PolicyRequestGate struct {
			ExactEvent154BlockadeBinding                      bool   `json:"exact_event154_blockade_binding"`
			RequestedPolicyScope                              string `json:"requested_policy_scope"`
			UpstreamAuthorizationFreshnessExtended            bool   `json:"upstream_authorization_freshness_extended"`
			ExplicitPolicyDecisionRequired                    bool   `json:"explicit_policy_decision_required"`
			FreshOperationalUseAuthorizationStillRequired     bool   `json:"fresh_operational_use_authorization_still_required"`
			IndependentPolicyDecisionRequired                 bool   `json:"independent_policy_decision_required"`
			IndependentOperationalAuthorizationReviewRequired bool   `json:"independent_operational_authorization_review_required"`
			SeparateOperationalCapacityUseGateRequired        bool   `json:"separate_operational_capacity_use_gate_required"`
			RequestLogicValidated                             bool   `json:"request_logic_validated"`
			RequestAdmissibleAsDevelopmentEvidence            bool   `json:"request_admissible_as_development_evidence"`
			PolicyChangeGrantedByGate                         bool   `json:"policy_change_granted_by_gate"`
			OperationalCapacityUseAuthorizedByGate            bool   `json:"operational_capacity_use_authorized_by_gate"`
			CapacityUsableForInstallation                     bool   `json:"capacity_usable_for_installation"`
			RuntimeCapacityClaimAuthorized                    bool   `json:"runtime_capacity_claim_authorized"`
			ProductionCapacityAuthorized                      bool   `json:"production_capacity_authorized"`
		} `json:"operational_capacity_policy_change_request_gate"`
		BoundFiles map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		ReceiptBinding struct {
			ReceiptPath                              string `json:"receipt_path"`
			ReceiptMayNotBindItself                  bool   `json:"receipt_may_not_bind_itself"`
			ImplementationEvidenceBoundToPreReceipt  bool   `json:"implementation_evidence_is_bound_to_pre_receipt_head"`
			IndependentReceiptHeadValidationRequired bool   `json:"independent_receipt_head_revalidation_required"`
		} `json:"receipt_binding"`
		PublicReleaseBoundary struct {
			PublicSnapshotAuthorized                      bool   `json:"public_snapshot_authorized"`
			CleanExportWithoutInheritedGitHistoryRequired bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
			RequiredPrivacyCheck                          string `json:"required_privacy_check"`
			PrivacyOrSecretFindingFailsClosed             bool   `json:"privacy_or_secret_finding_fails_closed"`
		} `json:"public_release_boundary"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &receipt); err != nil {
		t.Fatalf("decode Event155 validation receipt: %v", err)
	}
	if receipt.SchemaVersion != "modops.event155-operational-capacity-policy-change-request-validation-receipt.v1" || receipt.Event != 155 || receipt.ParentEvent != 154 || receipt.Scope != "DEVELOPMENT_ONLY_OPERATIONAL_CAPACITY_POLICY_CHANGE_REQUEST" {
		t.Fatal("unexpected Event155 validation receipt identity")
	}
	if !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceipt || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentValidation {
		t.Fatal("Event155 validation receipt governance boundary is invalid")
	}
	gate := receipt.PolicyRequestGate
	if !gate.ExactEvent154BlockadeBinding || gate.RequestedPolicyScope != OperationalCapacityPolicyChangeRequestedScope || gate.UpstreamAuthorizationFreshnessExtended || !gate.ExplicitPolicyDecisionRequired || !gate.FreshOperationalUseAuthorizationStillRequired || !gate.IndependentPolicyDecisionRequired || !gate.SeparateOperationalCapacityUseGateRequired || !gate.RequestLogicValidated || gate.PolicyChangeGrantedByGate || gate.OperationalCapacityUseAuthorizedByGate || gate.CapacityUsableForInstallation || gate.RuntimeCapacityClaimAuthorized || gate.ProductionCapacityAuthorized {
		t.Fatal("Event155 validation receipt widened operational authority or weakened request semantics")
	}
	if !gate.IndependentOperationalAuthorizationReviewRequired || !gate.RequestAdmissibleAsDevelopmentEvidence {
		t.Fatal("Event155 validation receipt omitted independent authorization review or development-evidence admissibility")
	}
	lanes := receipt.ValidationLanes
	for name, value := range map[string]string{
		"exact_head_checkout":        lanes.ExactHeadCheckout,
		"full_repository_regression": lanes.FullRepositoryRegression,
		"utf8_secret_scan":           lanes.UTF8SecretScan,
		"utf16_secret_scan":          lanes.UTF16SecretScan,
		"event155_operational_capacity_policy_change_request": lanes.Event155PolicyChangeRequest,
		"event154_continuity":                   lanes.Event154Continuity,
		"event153_continuity":                   lanes.Event153Continuity,
		"event152_continuity":                   lanes.Event152Continuity,
		"event151_continuity":                   lanes.Event151Continuity,
		"legacy_3000_5000_scale_continuity":     lanes.Legacy30005000ScaleContinuity,
		"go_vet":                                lanes.GoVet,
		"reproducible_windows_runtime_identity": lanes.ReproducibleWindowsRuntimeIdentity,
		"read_only_hardware_validation":         lanes.ReadOnlyHardwareValidation,
		"self_hosted_codeql_sarif":              lanes.SelfHostedCodeQLSARIF,
	} {
		if value != "PASS" {
			t.Fatalf("Event155 validation receipt lane %s is %q", name, value)
		}
	}
	if lanes.WindowsRace != "DEFERRED_NO_GCC" || lanes.WindowsRaceTestsExecuted || lanes.WindowsRacePassClaimed {
		t.Fatal("Event155 validation receipt misstates Windows race evidence")
	}
	for name, opened := range receipt.SafetyBoundary {
		if opened {
			t.Fatalf("Event155 validation receipt opens safety boundary %s", name)
		}
	}
	public := receipt.PublicReleaseBoundary
	if public.PublicSnapshotAuthorized || !public.CleanExportWithoutInheritedGitHistoryRequired || public.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !public.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event155 validation receipt public-release boundary is incomplete")
	}

	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	if !sha40.MatchString(receipt.ImplementationValidationHead) || !sha40.MatchString(receipt.ImplementationTreeSHA) || !sha40.MatchString(receipt.RoutingBaseHead) || !sha40.MatchString(receipt.WorkflowTreeSHA) {
		t.Fatal("Event155 validation receipt contains invalid Git identities")
	}
	run := receipt.ImplementationValidationRun
	if run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactHeadQualityJobID <= 0 || run.ReproducibleWindowsHardwareJobID <= 0 || run.CodeQLSelfHostedJobID <= 0 || run.AllRequiredJobs != "PASS" {
		t.Fatal("Event155 validation receipt lacks complete implementation validation evidence")
	}
	if len(receipt.BoundFiles) < 11 {
		t.Fatal("Event155 validation receipt bound-file coverage is incomplete")
	}
	for _, required := range []string{
		"config/event155-operational-capacity-policy-change-request-contract.json",
		".github/workflows/pr-event155-operational-capacity-policy-change-request-self-hosted-validation.yml",
		"internal/retentionplan/operational_capacity_policy_change_request.go",
		"internal/retentionplan/operational_capacity_policy_change_request_test.go",
		"internal/retentionplan/operational_capacity_policy_change_request_contract_test.go",
		"internal/retentionplan/operational_capacity_policy_change_request_receipt_test.go",
		"config/event155-operational-capacity-policy-change-request-policy.json",
		"validation/checkpoints/event155-operational-capacity-policy-change-request-v1.json",
		"config/event154-operational-capacity-use-blockade-validation-receipt.json",
		"config/event154-operational-capacity-use-blockade-contract.json",
		"internal/retentionplan/operational_capacity_use_blockade.go",
	} {
		if _, ok := receipt.BoundFiles[required]; !ok {
			t.Fatalf("Event155 validation receipt missing required bound file %s", required)
		}
	}
	if _, selfBound := receipt.BoundFiles[receiptRelative]; selfBound {
		t.Fatal("Event155 validation receipt may not bind itself")
	}
	binding := receipt.ReceiptBinding
	if binding.ReceiptPath != receiptRelative || !binding.ReceiptMayNotBindItself || !binding.ImplementationEvidenceBoundToPreReceipt || !binding.IndependentReceiptHeadValidationRequired {
		t.Fatal("Event155 validation receipt binding policy is incomplete")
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
		t.Fatal("Event155 receipt implementation-tree binding mismatch")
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
			t.Fatal("Event155 validation receipt lineage is ambiguous")
		}
		receiptCommit = candidate
	}
	if receiptCommit == "" {
		t.Fatal("Event155 validation receipt-only commit was not found")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, head).Run() != nil {
		t.Fatal("Event155 validation receipt commit is not an ancestor of current development head")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receipt.RoutingBaseHead, receiptCommit).Run() != nil {
		t.Fatal("Event155 validation receipt is not descended from routing base")
	}
	if gitText("rev-parse", receiptCommit+":.github/workflows") != receipt.WorkflowTreeSHA {
		t.Fatal("Event155 validation receipt workflow-tree binding mismatch")
	}
	if gitText("rev-parse", "HEAD:"+receiptRelative) != gitText("rev-parse", receiptCommit+":"+receiptRelative) {
		t.Fatal("Event155 validation receipt bytes changed after receipt-only commit")
	}
	for relative, fileBinding := range receipt.BoundFiles {
		clean := filepath.ToSlash(relative)
		if !sha40.MatchString(fileBinding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("Event155 validation receipt contains unsafe bound file %q", relative)
		}
		if historicalBlob := gitText("rev-parse", receiptCommit+":"+clean); historicalBlob != fileBinding.GitBlobSHA {
			t.Fatalf("Event155 validation receipt historical bound blob mismatch for %s", relative)
		}
	}
}
