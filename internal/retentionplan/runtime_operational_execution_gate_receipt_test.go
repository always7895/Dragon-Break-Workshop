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

func TestEvent174RuntimeOperationalExecutionGateImplementationOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptRelative := "config/event174-runtime-operational-execution-gate-implementation-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptRelative)))
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatalf("read Event174 execution gate implementation validation receipt: %v", err)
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
		FunctionalRuntimeExecutionCompleted                bool   `json:"functional_runtime_execution_completed"`
		RealExternalAuthorizationEvidenceObtained          bool   `json:"real_external_authorization_evidence_obtained"`
		PermitEligibilityLogicValidated                    bool   `json:"runtime_operational_execution_permit_eligibility_logic_validated"`
		ImplementationValidationHead                       string `json:"implementation_validation_head"`
		RoutingBaseHead                                    string `json:"routing_base_head"`
		ImplementationValidationRun                        struct {
			WorkflowRunID                    int64  `json:"workflow_run_id"`
			PullRequestNumber                int    `json:"pull_request_number"`
			ExactHeadQualityJobID            int64  `json:"exact_head_quality_job_id"`
			ReproducibleWindowsHardwareJobID int64  `json:"reproducible_windows_and_hardware_job_id"`
			CodeQLSelfHostedJobID            int64  `json:"codeql_self_hosted_job_id"`
			AllRequiredJobs                  string `json:"all_required_jobs"`
		} `json:"implementation_validation_run"`
		ValidationLanes struct {
			ExactHeadCheckout                    string `json:"exact_head_checkout"`
			SchemeBIsolation                     string `json:"scheme_b_isolation"`
			CanonicalFormatting                  string `json:"canonical_formatting"`
			GoModVerify                          string `json:"go_mod_verify"`
			FullRepositoryRegression             string `json:"full_repository_regression"`
			UTF8SecretScan                       string `json:"utf8_secret_scan"`
			UTF16SecretScan                      string `json:"utf16_secret_scan"`
			Event174ExecutionGateImplementation  string `json:"event174_runtime_operational_execution_gate_implementation"`
			Event174AllocationReceiptContinuity  string `json:"event174_allocation_receipt_continuity"`
			Event173AdmissionContinuity          string `json:"event173_authorization_admission_implementation_continuity"`
			LegacyScaleContinuity                string `json:"legacy_3000_5000_scale_continuity"`
			GoVet                                string `json:"go_vet"`
			WindowsRace                          string `json:"windows_race"`
			WindowsRaceTestsExecuted             bool   `json:"windows_race_tests_executed"`
			WindowsRacePassClaimed               bool   `json:"windows_race_pass_claimed"`
			ReproducibleWindowsRuntimeIdentity   string `json:"reproducible_windows_runtime_identity"`
			ReadOnlyHardwareValidation           string `json:"read_only_hardware_validation"`
			SelfHostedCodeQLSARIF                string `json:"self_hosted_codeql_sarif"`
		} `json:"validation_lanes"`
		ExecutionGate struct {
			ExactEvent173AdmissionReconstructionRequired bool `json:"exact_event173_admission_reconstruction_required"`
			FreshExternalAuthorizationWindowRequired     bool `json:"fresh_external_authorization_window_required"`
			ExactBoundedCapacityBindingRequired          bool `json:"exact_bounded_capacity_binding_required"`
			ExclusiveRuntimeOwnershipRequired            bool `json:"exclusive_runtime_ownership_required"`
			DeterministicPreflightRequired               bool `json:"deterministic_preflight_required"`
			RollbackReadinessRequired                    bool `json:"rollback_readiness_required"`
			PostWriteVerificationReadinessRequired       bool `json:"post_write_verification_readiness_required"`
			ReplaySafetyRequired                         bool `json:"replay_safety_required"`
			SupervisorSafetyInvariantsRequired           bool `json:"supervisor_safety_invariants_required"`
			PermitEligibilityLogicValidated              bool `json:"runtime_operational_execution_permit_eligibility_logic_validated"`
			DirectRuntimeExecutionAuthorizedByGate       bool `json:"direct_runtime_operational_execution_authorized_by_gate"`
			SeparateRuntimeInvokerRequired               bool `json:"separate_runtime_invoker_required"`
			FunctionalRuntimeExecutionCompleted          bool `json:"functional_runtime_execution_completed"`
			OperationalCapacityConsumedByGate            bool `json:"operational_capacity_consumed_by_gate"`
			CapacityUsableForInstallation                bool `json:"capacity_usable_for_installation"`
			ProductionCapacityAuthorized                 bool `json:"production_capacity_authorized"`
		} `json:"runtime_operational_execution_gate"`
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
		t.Fatalf("decode Event174 execution gate implementation validation receipt: %v", err)
	}
	if receipt.SchemaVersion != "modops.event174-runtime-operational-execution-gate-implementation-validation-receipt.v1" || receipt.Event != 174 || receipt.ParentEvent != 173 || receipt.Scope != "DEVELOPMENT_ONLY_EVENT174_RUNTIME_OPERATIONAL_EXECUTION_GATE_IMPLEMENTATION" {
		t.Fatal("unexpected Event174 execution gate implementation validation receipt identity")
	}
	if !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceipt || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentValidation || receipt.FunctionalRuntimeExecutionCompleted || receipt.RealExternalAuthorizationEvidenceObtained || !receipt.PermitEligibilityLogicValidated {
		t.Fatal("Event174 execution gate implementation validation receipt governance boundary is invalid")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	if !sha40.MatchString(receipt.ImplementationValidationHead) || !sha40.MatchString(receipt.RoutingBaseHead) {
		t.Fatal("Event174 execution gate implementation validation receipt contains invalid Git identities")
	}
	run := receipt.ImplementationValidationRun
	if run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactHeadQualityJobID <= 0 || run.ReproducibleWindowsHardwareJobID <= 0 || run.CodeQLSelfHostedJobID <= 0 || run.AllRequiredJobs != "PASS" {
		t.Fatal("Event174 execution gate implementation validation receipt lacks complete implementation evidence")
	}
	lanes := receipt.ValidationLanes
	passes := []string{lanes.ExactHeadCheckout, lanes.SchemeBIsolation, lanes.CanonicalFormatting, lanes.GoModVerify, lanes.FullRepositoryRegression, lanes.UTF8SecretScan, lanes.UTF16SecretScan, lanes.Event174ExecutionGateImplementation, lanes.Event174AllocationReceiptContinuity, lanes.Event173AdmissionContinuity, lanes.LegacyScaleContinuity, lanes.GoVet, lanes.ReproducibleWindowsRuntimeIdentity, lanes.ReadOnlyHardwareValidation, lanes.SelfHostedCodeQLSARIF}
	for _, value := range passes {
		if value != "PASS" {
			t.Fatal("Event174 execution gate implementation validation receipt has an incomplete validation lane")
		}
	}
	if lanes.WindowsRace != "DEFERRED_NO_GCC" || lanes.WindowsRaceTestsExecuted || lanes.WindowsRacePassClaimed {
		t.Fatal("Event174 execution gate implementation validation receipt misstates Windows race evidence")
	}
	gate := receipt.ExecutionGate
	if !gate.ExactEvent173AdmissionReconstructionRequired || !gate.FreshExternalAuthorizationWindowRequired || !gate.ExactBoundedCapacityBindingRequired || !gate.ExclusiveRuntimeOwnershipRequired || !gate.DeterministicPreflightRequired || !gate.RollbackReadinessRequired || !gate.PostWriteVerificationReadinessRequired || !gate.ReplaySafetyRequired || !gate.SupervisorSafetyInvariantsRequired || !gate.PermitEligibilityLogicValidated || gate.DirectRuntimeExecutionAuthorizedByGate || !gate.SeparateRuntimeInvokerRequired || gate.FunctionalRuntimeExecutionCompleted || gate.OperationalCapacityConsumedByGate || gate.CapacityUsableForInstallation || gate.ProductionCapacityAuthorized {
		t.Fatal("Event174 execution gate implementation validation receipt widens runtime authority or omits prerequisites")
	}
	for name, opened := range receipt.SafetyBoundary {
		if opened {
			t.Fatalf("Event174 execution gate implementation validation receipt opens safety boundary %s", name)
		}
	}
	publicRelease := receipt.PublicReleaseBoundary
	if publicRelease.PublicSnapshotAuthorized || !publicRelease.CleanExportWithoutInheritedGitHistoryRequired || publicRelease.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !publicRelease.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event174 execution gate implementation validation receipt public-release boundary is incomplete")
	}
	requiredBoundFiles := map[string]struct{}{
		"config/event174-runtime-operational-execution-gate-implementation-contract.json":                                      {},
		".github/workflows/pr-event174-runtime-operational-execution-gate-implementation-v1-validation.yml":                    {},
		"internal/retentionplan/runtime_operational_execution_gate.go":                                                          {},
		"internal/retentionplan/runtime_operational_execution_gate_test.go":                                                     {},
		"internal/retentionplan/runtime_operational_execution_gate_contract_test.go":                                            {},
		"internal/retentionplan/runtime_operational_execution_gate_receipt_test.go":                                             {},
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_admission.go":                     {},
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_admission_test.go":                {},
		"config/event173-runtime-operational-execution-fresh-runtime-use-authorization-admission-implementation-validation-receipt.json": {},
		"config/event174-runtime-operational-execution-gate-allocation-governance-v1-validation-receipt.json":                  {},
	}
	if len(receipt.BoundFiles) != len(requiredBoundFiles) {
		t.Fatal("Event174 execution gate implementation validation receipt bound-file coverage is not exact")
	}
	for requiredPath := range requiredBoundFiles {
		binding, ok := receipt.BoundFiles[requiredPath]
		if !ok || !sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("Event174 execution gate implementation validation receipt missing or invalid bound file %s", requiredPath)
		}
	}
	if _, selfBound := receipt.BoundFiles[receiptRelative]; selfBound {
		t.Fatal("Event174 execution gate implementation validation receipt may not bind itself")
	}
	binding := receipt.ReceiptBinding
	if binding.ReceiptPath != receiptRelative || !binding.ReceiptMayNotBindItself || !binding.ImplementationEvidenceBoundToPreReceipt || !binding.IndependentReceiptHeadValidationRequired {
		t.Fatal("Event174 execution gate implementation validation receipt binding policy is incomplete")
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
	receiptTouching := strings.Fields(gitText("log", "--format=%H", "--", receiptRelative))
	if len(receiptTouching) != 1 {
		t.Fatal("Event174 execution gate implementation validation receipt introduction is not unique")
	}
	receiptCommit := receiptTouching[0]
	parents := strings.Fields(gitText("rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[1] != receipt.ImplementationValidationHead {
		t.Fatal("Event174 execution gate implementation validation receipt is not a one-parent child of the implementation head")
	}
	changed := strings.Fields(gitText("diff-tree", "--no-commit-id", "--name-only", "-r", receipt.ImplementationValidationHead, receiptCommit))
	if len(changed) != 1 || filepath.ToSlash(changed[0]) != receiptRelative {
		t.Fatal("Event174 execution gate implementation validation receipt commit is not receipt-only")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, "HEAD").Run() != nil || exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receipt.RoutingBaseHead, receiptCommit).Run() != nil {
		t.Fatal("Event174 execution gate implementation validation receipt ancestry is invalid")
	}
	for relative, fileBinding := range receipt.BoundFiles {
		clean := filepath.ToSlash(relative)
		if relative == "" || relative != clean || !sha40.MatchString(fileBinding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("Event174 execution gate implementation validation receipt contains unsafe bound file %q", relative)
		}
		if gitText("rev-parse", receipt.ImplementationValidationHead+":"+clean) != fileBinding.GitBlobSHA {
			t.Fatalf("Event174 execution gate implementation historical bound blob mismatch for %s", relative)
		}
	}
}
