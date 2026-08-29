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

type event174ExecutionGateReceipt struct {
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
	ValidationLanes map[string]any  `json:"validation_lanes"`
	ExecutionGate   map[string]bool `json:"runtime_operational_execution_gate"`
	BoundFiles      map[string]struct {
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

func TestEvent174RuntimeOperationalExecutionGateImplementationOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptRelative := "config/event174-runtime-operational-execution-gate-implementation-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptRelative)))
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	var r event174ExecutionGateReceipt
	if err := json.Unmarshal(raw, &r); err != nil {
		t.Fatal(err)
	}
	if r.SchemaVersion != "modops.event174-runtime-operational-execution-gate-implementation-validation-receipt.v1" || r.Event != 174 || r.ParentEvent != 173 || r.Scope != "DEVELOPMENT_ONLY_EVENT174_RUNTIME_OPERATIONAL_EXECUTION_GATE_IMPLEMENTATION" || !r.DevelopmentOnly || !r.PlanningOnly || r.ProductionScopeIncluded || r.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !r.NonSelfValidatingReceipt || !r.ImplementationValidationCompletedBeforeReceipt || r.ReceiptCommitValidatesItself || !r.ReceiptContainingHeadRequiresIndependentValidation || r.FunctionalRuntimeExecutionCompleted || r.RealExternalAuthorizationEvidenceObtained || !r.PermitEligibilityLogicValidated {
		t.Fatal("Event174 execution gate receipt governance boundary is invalid")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	if !sha40.MatchString(r.ImplementationValidationHead) || !sha40.MatchString(r.RoutingBaseHead) {
		t.Fatal("invalid Git identities")
	}
	run := r.ImplementationValidationRun
	if run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactHeadQualityJobID <= 0 || run.ReproducibleWindowsHardwareJobID <= 0 || run.CodeQLSelfHostedJobID <= 0 || run.AllRequiredJobs != "PASS" {
		t.Fatal("incomplete implementation run evidence")
	}

	passKeys := []string{"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "go_mod_verify", "full_repository_regression", "utf8_secret_scan", "utf16_secret_scan", "event174_runtime_operational_execution_gate_implementation", "event174_allocation_receipt_continuity", "event173_authorization_admission_implementation_continuity", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"}
	for _, key := range passKeys {
		if r.ValidationLanes[key] != "PASS" {
			t.Fatalf("validation lane %s is not PASS", key)
		}
	}
	if r.ValidationLanes["windows_race"] != "DEFERRED_NO_GCC" || r.ValidationLanes["windows_race_tests_executed"] != false || r.ValidationLanes["windows_race_pass_claimed"] != false {
		t.Fatal("Windows race evidence misstated")
	}

	requiredTrue := []string{"exact_event173_admission_reconstruction_required", "fresh_external_authorization_window_required", "exact_bounded_capacity_binding_required", "exclusive_runtime_ownership_required", "deterministic_preflight_required", "rollback_readiness_required", "post_write_verification_readiness_required", "replay_safety_required", "supervisor_safety_invariants_required", "runtime_operational_execution_permit_eligibility_logic_validated", "separate_runtime_invoker_required"}
	for _, key := range requiredTrue {
		if !r.ExecutionGate[key] {
			t.Fatalf("execution gate prerequisite %s missing", key)
		}
	}
	requiredFalse := []string{"direct_runtime_operational_execution_authorized_by_gate", "functional_runtime_execution_completed", "operational_capacity_consumed_by_gate", "capacity_usable_for_installation", "production_capacity_authorized"}
	for _, key := range requiredFalse {
		if r.ExecutionGate[key] {
			t.Fatalf("execution gate authority %s widened", key)
		}
	}
	for name, opened := range r.SafetyBoundary {
		if opened {
			t.Fatalf("safety boundary opened: %s", name)
		}
	}
	p := r.PublicReleaseBoundary
	if p.PublicSnapshotAuthorized || !p.CleanExportWithoutInheritedGitHistoryRequired || p.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !p.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("public-release boundary incomplete")
	}

	files := []string{
		"config/event174-runtime-operational-execution-gate-implementation-contract.json",
		".github/workflows/pr-event174-runtime-operational-execution-gate-implementation-v1-validation.yml",
		"internal/retentionplan/runtime_operational_execution_gate.go",
		"internal/retentionplan/runtime_operational_execution_gate_test.go",
		"internal/retentionplan/runtime_operational_execution_gate_contract_test.go",
		"internal/retentionplan/runtime_operational_execution_gate_receipt_test.go",
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_admission.go",
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_admission_test.go",
		"config/event173-runtime-operational-execution-fresh-runtime-use-authorization-admission-implementation-validation-receipt.json",
		"config/event174-runtime-operational-execution-gate-allocation-governance-v1-validation-receipt.json",
	}
	if len(r.BoundFiles) != len(files) {
		t.Fatal("receipt bound-file set is not exact")
	}
	for _, relative := range files {
		binding, ok := r.BoundFiles[relative]
		if !ok || !sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("missing bound file %s", relative)
		}
	}
	if _, selfBound := r.BoundFiles[receiptRelative]; selfBound {
		t.Fatal("receipt may not bind itself")
	}
	b := r.ReceiptBinding
	if b.ReceiptPath != receiptRelative || !b.ReceiptMayNotBindItself || !b.ImplementationEvidenceBoundToPreReceipt || !b.IndependentReceiptHeadValidationRequired {
		t.Fatal("receipt binding policy incomplete")
	}

	gitText := func(args ...string) string {
		t.Helper()
		out, err := exec.Command("git", append([]string{"-C", root}, args...)...).CombinedOutput()
		if err != nil {
			t.Fatalf("git %s failed: %v", strings.Join(args, " "), err)
		}
		return strings.TrimSpace(string(out))
	}
	touching := strings.Fields(gitText("log", "--format=%H", "--", receiptRelative))
	if len(touching) != 1 {
		t.Fatal("receipt introduction is not unique")
	}
	receiptCommit := touching[0]
	parents := strings.Fields(gitText("rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[1] != r.ImplementationValidationHead {
		t.Fatal("receipt is not one-parent child of implementation head")
	}
	changed := strings.Fields(gitText("diff-tree", "--no-commit-id", "--name-only", "-r", r.ImplementationValidationHead, receiptCommit))
	if len(changed) != 1 || filepath.ToSlash(changed[0]) != receiptRelative {
		t.Fatal("receipt commit is not receipt-only")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, "HEAD").Run() != nil || exec.Command("git", "-C", root, "merge-base", "--is-ancestor", r.RoutingBaseHead, receiptCommit).Run() != nil {
		t.Fatal("receipt ancestry invalid")
	}
	for relative, binding := range r.BoundFiles {
		clean := filepath.ToSlash(relative)
		if relative == "" || relative != clean || !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("unsafe bound file %q", relative)
		}
		if gitText("rev-parse", r.ImplementationValidationHead+":"+clean) != binding.GitBlobSHA {
			t.Fatalf("historical bound blob mismatch for %s", relative)
		}
	}
}
