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

func TestEvent165OperationalCapacityRuntimeUseAuthorizationAdmissionOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptRelative := "config/event165-operational-capacity-runtime-use-authorization-admission-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptRelative)))
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatalf("read Event165 validation receipt: %v", err)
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
			Event165AuthorizationAdmission     string `json:"event165_runtime_use_authorization_admission"`
			Event164Continuity                 string `json:"event164_continuity"`
			Event163Continuity                 string `json:"event163_continuity"`
			Event162Continuity                 string `json:"event162_continuity"`
			Event161Continuity                 string `json:"event161_continuity"`
			Event160Continuity                 string `json:"event160_continuity"`
			Event159Continuity                 string `json:"event159_continuity"`
			Event158Continuity                 string `json:"event158_continuity"`
			Event157Continuity                 string `json:"event157_continuity"`
			Event156Continuity                 string `json:"event156_continuity"`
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
		AuthorizationGate struct {
			FreshExternalRuntimeUseAuthorizationEvidenceRequired             bool `json:"fresh_external_runtime_use_authorization_evidence_required"`
			RealExternalRuntimeUseAuthorizationEvidenceObtained              bool `json:"real_external_runtime_use_authorization_evidence_obtained"`
			ExactEvent164RequestBindingRequired                              bool `json:"exact_event164_request_binding_required"`
			ExactEvent163ExecutionCommitReconstructionRequired               bool `json:"exact_event163_execution_commit_reconstruction_required"`
			FullBoundedCapacityAuthorizationRequired                         bool `json:"full_bounded_capacity_authorization_required"`
			IndependentRuntimeUseAuthorizationReviewRequired                 bool `json:"independent_runtime_use_authorization_review_required"`
			ExternalRuntimeUseAuthorizationAdmissionLogicValidated           bool `json:"external_runtime_use_authorization_admission_logic_validated"`
			BoundedRuntimeUseAuthorizationMayBeRecordedAsDevelopmentEvidence bool `json:"bounded_runtime_use_authorization_may_be_recorded_as_development_evidence"`
			DirectRuntimeOperationalUseAuthorizedByGate                      bool `json:"direct_runtime_operational_use_authorized_by_gate"`
			SeparateRuntimeOperationalUseGateRequired                        bool `json:"separate_runtime_operational_use_gate_required"`
			OperationalCapacityUsePerformedByGate                            bool `json:"operational_capacity_use_performed_by_gate"`
			CapacityUsableForInstallation                                    bool `json:"capacity_usable_for_installation"`
			RuntimeCapacityClaimAuthorized                                   bool `json:"runtime_capacity_claim_authorized"`
			ProductionCapacityAuthorized                                     bool `json:"production_capacity_authorized"`
		} `json:"runtime_use_authorization_admission_gate"`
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
		t.Fatalf("decode Event165 validation receipt: %v", err)
	}
	if receipt.SchemaVersion != "modops.event165-operational-capacity-runtime-use-authorization-admission-validation-receipt.v1" || receipt.Event != 165 || receipt.ParentEvent != 164 || receipt.Scope != "DEVELOPMENT_ONLY_EXTERNAL_RUNTIME_USE_AUTHORIZATION_EVIDENCE_ADMISSION" {
		t.Fatal("unexpected Event165 validation receipt identity")
	}
	if !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceipt || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentValidation {
		t.Fatal("Event165 validation receipt governance boundary is invalid")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	if !sha40.MatchString(receipt.ImplementationValidationHead) || !sha40.MatchString(receipt.ImplementationTreeSHA) || !sha40.MatchString(receipt.RoutingBaseHead) || !sha40.MatchString(receipt.WorkflowTreeSHA) {
		t.Fatal("Event165 validation receipt contains invalid Git identities")
	}
	run := receipt.ImplementationValidationRun
	if run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactHeadQualityJobID <= 0 || run.ReproducibleWindowsHardwareJobID <= 0 || run.CodeQLSelfHostedJobID <= 0 || run.AllRequiredJobs != "PASS" {
		t.Fatal("Event165 validation receipt lacks complete implementation validation evidence")
	}
	lanes := receipt.ValidationLanes
	passes := []string{lanes.ExactHeadCheckout, lanes.FullRepositoryRegression, lanes.UTF8SecretScan, lanes.UTF16SecretScan, lanes.Event165AuthorizationAdmission, lanes.Event164Continuity, lanes.Event163Continuity, lanes.Event162Continuity, lanes.Event161Continuity, lanes.Event160Continuity, lanes.Event159Continuity, lanes.Event158Continuity, lanes.Event157Continuity, lanes.Event156Continuity, lanes.Event155Continuity, lanes.Event154Continuity, lanes.Event153Continuity, lanes.Event152Continuity, lanes.Event151Continuity, lanes.LegacyScaleContinuity, lanes.GoVet, lanes.ReproducibleWindowsRuntimeIdentity, lanes.ReadOnlyHardwareValidation, lanes.SelfHostedCodeQLSARIF}
	for _, value := range passes {
		if value != "PASS" {
			t.Fatal("Event165 validation receipt has an incomplete required validation lane")
		}
	}
	if lanes.WindowsRace != "DEFERRED_NO_GCC" || lanes.WindowsRaceTestsExecuted || lanes.WindowsRacePassClaimed {
		t.Fatal("Event165 validation receipt misstates Windows race evidence")
	}
	gate := receipt.AuthorizationGate
	if !gate.FreshExternalRuntimeUseAuthorizationEvidenceRequired || gate.RealExternalRuntimeUseAuthorizationEvidenceObtained || !gate.ExactEvent164RequestBindingRequired || !gate.ExactEvent163ExecutionCommitReconstructionRequired || !gate.FullBoundedCapacityAuthorizationRequired || !gate.IndependentRuntimeUseAuthorizationReviewRequired || !gate.ExternalRuntimeUseAuthorizationAdmissionLogicValidated || !gate.BoundedRuntimeUseAuthorizationMayBeRecordedAsDevelopmentEvidence || gate.DirectRuntimeOperationalUseAuthorizedByGate || !gate.SeparateRuntimeOperationalUseGateRequired || gate.OperationalCapacityUsePerformedByGate || gate.CapacityUsableForInstallation || gate.RuntimeCapacityClaimAuthorized || gate.ProductionCapacityAuthorized {
		t.Fatal("Event165 validation receipt widens operational authority")
	}
	for name, opened := range receipt.SafetyBoundary {
		if opened {
			t.Fatalf("Event165 validation receipt opens safety boundary %s", name)
		}
	}
	publicRelease := receipt.PublicReleaseBoundary
	if publicRelease.PublicSnapshotAuthorized || !publicRelease.CleanExportWithoutInheritedGitHistoryRequired || publicRelease.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !publicRelease.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event165 validation receipt public-release boundary is incomplete")
	}
	requiredBoundFiles := map[string]struct{}{
		"config/event165-operational-capacity-runtime-use-authorization-admission-contract.json":                            {},
		".github/workflows/pr-event165-operational-capacity-runtime-use-authorization-admission-self-hosted-validation.yml": {},
		"config/event165-operational-capacity-runtime-use-authorization-admission-policy.json":                              {},
		"internal/retentionplan/operational_capacity_runtime_use_authorization_admission.go":                                {},
		"internal/retentionplan/operational_capacity_runtime_use_authorization_admission_test.go":                           {},
		"internal/retentionplan/operational_capacity_runtime_use_authorization_admission_contract_test.go":                  {},
		"internal/retentionplan/operational_capacity_runtime_use_authorization_admission_receipt_test.go":                   {},
		"validation/checkpoints/event165-operational-capacity-runtime-use-authorization-admission-v1.json":                  {},
		"config/event164-operational-capacity-runtime-use-authorization-request-validation-receipt.json":                    {},
		"config/event164-operational-capacity-runtime-use-authorization-request-contract.json":                              {},
		"internal/retentionplan/operational_capacity_runtime_use_authorization_request.go":                                  {},
		"internal/retentionplan/operational_capacity_runtime_use_authorization_request_test.go":                             {},
	}
	if len(receipt.BoundFiles) != len(requiredBoundFiles) {
		t.Fatal("Event165 validation receipt bound-file coverage is not exact")
	}
	for requiredPath := range requiredBoundFiles {
		binding, ok := receipt.BoundFiles[requiredPath]
		if !ok || !sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("Event165 validation receipt missing or invalid bound file %s", requiredPath)
		}
	}
	if _, selfBound := receipt.BoundFiles[receiptRelative]; selfBound {
		t.Fatal("Event165 validation receipt may not bind itself")
	}
	binding := receipt.ReceiptBinding
	if binding.ReceiptPath != receiptRelative || !binding.ReceiptMayNotBindItself || !binding.ImplementationEvidenceBoundToPreReceipt || !binding.IndependentReceiptHeadValidationRequired {
		t.Fatal("Event165 validation receipt binding policy is incomplete")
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
		t.Fatal("Event165 receipt implementation-tree binding mismatch")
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
			t.Fatal("Event165 validation receipt lineage is ambiguous")
		}
		receiptCommit = candidate
	}
	if receiptCommit == "" {
		t.Fatal("Event165 validation receipt-only commit was not found")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, head).Run() != nil || exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receipt.RoutingBaseHead, receiptCommit).Run() != nil {
		t.Fatal("Event165 validation receipt lineage ancestry is invalid")
	}
	if gitText("rev-parse", receiptCommit+":.github/workflows") != receipt.WorkflowTreeSHA || gitText("rev-parse", "HEAD:"+receiptRelative) != gitText("rev-parse", receiptCommit+":"+receiptRelative) {
		t.Fatal("Event165 validation receipt workflow or immutable-byte binding mismatch")
	}
	for relative, binding := range receipt.BoundFiles {
		clean := filepath.ToSlash(relative)
		if relative == "" || relative != clean || !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("Event165 validation receipt contains unsafe bound file %q", relative)
		}
		if gitText("rev-parse", receiptCommit+":"+clean) != binding.GitBlobSHA {
			t.Fatalf("Event165 validation receipt historical bound blob mismatch for %s", relative)
		}
	}
}
