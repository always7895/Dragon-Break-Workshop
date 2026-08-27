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

func TestEvent161OperationalCapacityExecutionAuthorizationAdmissionOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptRelative := "config/event161-operational-capacity-execution-authorization-admission-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptRelative)))
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatalf("read Event161 validation receipt: %v", err)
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
			ExactHeadCheckout                          string `json:"exact_head_checkout"`
			FullRepositoryRegression                   string `json:"full_repository_regression"`
			UTF8SecretScan                             string `json:"utf8_secret_scan"`
			UTF16SecretScan                            string `json:"utf16_secret_scan"`
			Event161ExecutionAuthorizationAdmission     string `json:"event161_execution_authorization_admission"`
			Event160Continuity                         string `json:"event160_continuity"`
			Event159Continuity                         string `json:"event159_continuity"`
			Event158Continuity                         string `json:"event158_continuity"`
			Event157Continuity                         string `json:"event157_continuity"`
			Event156Continuity                         string `json:"event156_continuity"`
			Event155Continuity                         string `json:"event155_continuity"`
			Event154Continuity                         string `json:"event154_continuity"`
			Event153Continuity                         string `json:"event153_continuity"`
			Event152Continuity                         string `json:"event152_continuity"`
			Event151Continuity                         string `json:"event151_continuity"`
			LegacyScaleContinuity                      string `json:"legacy_3000_5000_scale_continuity"`
			GoVet                                      string `json:"go_vet"`
			WindowsRace                                string `json:"windows_race"`
			WindowsRaceTestsExecuted                   bool   `json:"windows_race_tests_executed"`
			WindowsRacePassClaimed                     bool   `json:"windows_race_pass_claimed"`
			ReproducibleWindowsRuntimeIdentity         string `json:"reproducible_windows_runtime_identity"`
			ReadOnlyHardwareValidation                 string `json:"read_only_hardware_validation"`
			SelfHostedCodeQLSARIF                      string `json:"self_hosted_codeql_sarif"`
		} `json:"validation_lanes"`
		AdmissionGate struct {
			FreshExternalExecutionAuthorizationEvidence      bool `json:"fresh_external_execution_authorization_evidence"`
			ExactEvent160RequestBinding                      bool `json:"exact_event160_request_binding"`
			ExactEvent159PlanBinding                         bool `json:"exact_event159_plan_binding"`
			FullRequestedCapacityAuthorization               bool `json:"full_requested_capacity_authorization"`
			IndependentExecutionAuthorizationReview          bool `json:"independent_execution_authorization_review"`
			ExternalExecutionAuthorizationEvidenceAdmissible bool `json:"external_execution_authorization_evidence_admissible"`
			BoundedOperationalExecutionAuthorizationRecorded bool `json:"bounded_operational_execution_authorization_recorded"`
			OperationalCapacityUseAuthorizedByGate           bool `json:"operational_capacity_use_authorized_by_gate"`
			OperationalCapacityUsePerformedByGate            bool `json:"operational_capacity_use_performed_by_gate"`
			SeparateOperationalExecutionGateRequired         bool `json:"separate_operational_execution_gate_required"`
			CapacityUsableForInstallation                    bool `json:"capacity_usable_for_installation"`
			RuntimeCapacityClaimAuthorized                   bool `json:"runtime_capacity_claim_authorized"`
			ProductionCapacityAuthorized                     bool `json:"production_capacity_authorized"`
		} `json:"operational_capacity_execution_authorization_admission_gate"`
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
		t.Fatalf("decode Event161 validation receipt: %v", err)
	}
	if receipt.SchemaVersion != "modops.event161-operational-capacity-execution-authorization-admission-validation-receipt.v1" || receipt.Event != 161 || receipt.ParentEvent != 160 || receipt.Scope != "DEVELOPMENT_ONLY_EXECUTION_NEUTRAL_OPERATIONAL_CAPACITY_EXECUTION_AUTHORIZATION_ADMISSION" {
		t.Fatal("unexpected Event161 validation receipt identity")
	}
	if !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceipt || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentValidation {
		t.Fatal("Event161 validation receipt governance boundary is invalid")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	if !sha40.MatchString(receipt.ImplementationValidationHead) || !sha40.MatchString(receipt.ImplementationTreeSHA) || !sha40.MatchString(receipt.RoutingBaseHead) || !sha40.MatchString(receipt.WorkflowTreeSHA) {
		t.Fatal("Event161 validation receipt contains invalid Git identities")
	}
	run := receipt.ImplementationValidationRun
	if run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactHeadQualityJobID <= 0 || run.ReproducibleWindowsHardwareJobID <= 0 || run.CodeQLSelfHostedJobID <= 0 || run.AllRequiredJobs != "PASS" {
		t.Fatal("Event161 validation receipt lacks complete implementation validation evidence")
	}
	lanes := receipt.ValidationLanes
	for name, value := range map[string]string{
		"exact-head":           lanes.ExactHeadCheckout,
		"repository":           lanes.FullRepositoryRegression,
		"utf8":                 lanes.UTF8SecretScan,
		"utf16":                lanes.UTF16SecretScan,
		"event161":             lanes.Event161ExecutionAuthorizationAdmission,
		"event160":             lanes.Event160Continuity,
		"event159":             lanes.Event159Continuity,
		"event158":             lanes.Event158Continuity,
		"event157":             lanes.Event157Continuity,
		"event156":             lanes.Event156Continuity,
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
			t.Fatalf("Event161 receipt lane %s is not PASS", name)
		}
	}
	if lanes.WindowsRace != "DEFERRED_NO_GCC" || lanes.WindowsRaceTestsExecuted || lanes.WindowsRacePassClaimed {
		t.Fatal("Event161 receipt misstates Windows race evidence")
	}
	gate := receipt.AdmissionGate
	if !gate.FreshExternalExecutionAuthorizationEvidence || !gate.ExactEvent160RequestBinding || !gate.ExactEvent159PlanBinding || !gate.FullRequestedCapacityAuthorization || !gate.IndependentExecutionAuthorizationReview || !gate.ExternalExecutionAuthorizationEvidenceAdmissible || !gate.BoundedOperationalExecutionAuthorizationRecorded || gate.OperationalCapacityUseAuthorizedByGate || gate.OperationalCapacityUsePerformedByGate || !gate.SeparateOperationalExecutionGateRequired || gate.CapacityUsableForInstallation || gate.RuntimeCapacityClaimAuthorized || gate.ProductionCapacityAuthorized {
		t.Fatal("Event161 receipt widens operational authority")
	}
	for name, opened := range receipt.SafetyBoundary {
		if opened {
			t.Fatalf("Event161 receipt opens safety boundary %s", name)
		}
	}
	requiredBoundFiles := map[string]struct{}{
		"config/event161-operational-capacity-execution-authorization-admission-contract.json":                              {},
		".github/workflows/pr-event161-operational-capacity-execution-authorization-admission-self-hosted-validation.yml": {},
		"config/event161-operational-capacity-execution-authorization-admission-policy.json":                                {},
		"internal/retentionplan/operational_capacity_execution_authorization_admission.go":                                  {},
		"internal/retentionplan/operational_capacity_execution_authorization_admission_test.go":                             {},
		"internal/retentionplan/operational_capacity_execution_authorization_admission_contract_test.go":                    {},
		"internal/retentionplan/operational_capacity_execution_authorization_admission_receipt_test.go":                     {},
		"validation/checkpoints/event161-operational-capacity-execution-authorization-admission-v1.json":                    {},
		"config/event160-operational-capacity-execution-authorization-request-validation-receipt.json":                      {},
		"config/event160-operational-capacity-execution-authorization-request-contract.json":                                {},
		"internal/retentionplan/operational_capacity_execution_authorization_request.go":                                     {},
		"internal/retentionplan/operational_capacity_execution_authorization_request_test.go":                                {},
	}
	if len(receipt.BoundFiles) != len(requiredBoundFiles) {
		t.Fatal("Event161 receipt bound-file coverage is not exact")
	}
	for requiredPath := range requiredBoundFiles {
		if _, ok := receipt.BoundFiles[requiredPath]; !ok {
			t.Fatalf("Event161 receipt missing required bound file %s", requiredPath)
		}
	}
	if _, selfBound := receipt.BoundFiles[receiptRelative]; selfBound {
		t.Fatal("Event161 validation receipt may not bind itself")
	}
	binding := receipt.ReceiptBinding
	if binding.ReceiptPath != receiptRelative || !binding.ReceiptMayNotBindItself || !binding.ImplementationEvidenceBoundToPreReceipt || !binding.IndependentReceiptHeadValidationRequired {
		t.Fatal("Event161 validation receipt binding policy is incomplete")
	}
	publicRelease := receipt.PublicReleaseBoundary
	if publicRelease.PublicSnapshotAuthorized || !publicRelease.CleanExportWithoutInheritedGitHistoryRequired || publicRelease.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !publicRelease.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event161 validation receipt public-release boundary is incomplete")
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
		t.Fatal("Event161 receipt implementation-tree binding mismatch")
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
			t.Fatal("Event161 receipt lineage is ambiguous")
		}
		receiptCommit = candidate
	}
	if receiptCommit == "" {
		t.Fatal("Event161 receipt-only commit was not found from recorded implementation lineage")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, head).Run() != nil || exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receipt.RoutingBaseHead, receiptCommit).Run() != nil {
		t.Fatal("Event161 receipt lineage ancestry is invalid")
	}
	if gitText("rev-parse", receiptCommit+":.github/workflows") != receipt.WorkflowTreeSHA || gitText("rev-parse", "HEAD:"+receiptRelative) != gitText("rev-parse", receiptCommit+":"+receiptRelative) {
		t.Fatal("Event161 receipt workflow or immutable-byte binding mismatch")
	}
	for relative, binding := range receipt.BoundFiles {
		clean := filepath.ToSlash(relative)
		if relative == "" || relative != clean || !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("Event161 receipt contains unsafe bound file %q", relative)
		}
		if gitText("rev-parse", receiptCommit+":"+clean) != binding.GitBlobSHA {
			t.Fatalf("Event161 receipt historical bound blob mismatch for %s", relative)
		}
	}
}
