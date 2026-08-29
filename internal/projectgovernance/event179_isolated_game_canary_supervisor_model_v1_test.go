package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

const (
	event179PhaseEModelContractPath = "config/event179-isolated-game-canary-supervisor-model-v1-contract.json"
	event179PhaseEModelReceiptPath  = "config/event179-isolated-game-canary-supervisor-model-v1-validation-receipt.json"
	event179PhaseEModelWorkflowPath = ".github/workflows/pr-event179-phase-e-supervisor-model-v1-self-hosted-validation.yml"
	event179PhaseEModelSourcePath   = "internal/gamecanarysupervisor/model.go"
	event179PhaseEModelTestPath     = "internal/gamecanarysupervisor/model_test.go"
	event179PhaseEModelGovTestPath  = "internal/projectgovernance/event179_isolated_game_canary_supervisor_model_v1_test.go"
	event179PhaseEAllocationReceipt = "config/event179-isolated-game-canary-supervisor-allocation-governance-v1-validation-receipt.json"
	event179PhaseEModelScope        = "DEVELOPMENT_ONLY_EVENT179_ISOLATED_GAME_CANARY_SUPERVISOR_PHASE_E_MODEL_V1"
)

func TestEvent179IsolatedGameCanarySupervisorModelV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event179PhaseEModelContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)
	event178AssertExactObjectKeys(t, raw, []string{
		"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "model_only", "phase_e_only",
		"phase_b_real_local_capability_evidence_status", "phase_b_runtime_evidence_substitution_allowed",
		"phase_c_runtime_evidence_status", "phase_d_runtime_evidence_status", "phase_e_runtime_evidence_default", "phase_e_model_scope",
		"phase_d_canonical_admission_required", "phase_d_revalidation_against_phase_c_required", "required_semantics",
		"strict_unknown_field_rejection_required", "duplicate_json_key_rejection_required", "case_fold_equivalent_json_key_rejection_required",
		"canonical_plan_bytes_required", "max_raw_plan_bytes", "disposable_profile_and_save_namespace_required",
		"exclusive_transaction_and_process_tree_ownership_required", "fixed_window_display_input_context_binding_required",
		"mcm_registration_wait_model_required", "bounded_timeout_retry_budget_required", "unsafe_dialog_focus_or_cloud_abort_required",
		"privacy_redacted_game_client_capture_plan_required", "protected_profile_and_real_save_no_drift_required",
		"cloud_save_detection_fail_closed_required", "safe_shutdown_current_transaction_only_required", "rollback_and_replay_safety_required",
		"deterministic_plan_seal_required", "multiple_independent_runtime_pass_signals_required", "required_independent_runtime_pass_signal_count",
		"runtime_execution_authorized", "game_or_mo2_execution_authorized", "skse_execution_authorized", "ui_input_authorized",
		"runtime_capture_authorized", "save_or_cosave_write_authorized", "process_termination_authorized", "filesystem_mutation_authorized",
		"cloud_interaction_authorized", "formal_profile_write_authorized", "separate_runtime_gate_required", "workflow_path",
		"predecessor_allocation_receipt_path", "required_validation_jobs", "receipt_binding", "public_release_boundary", "safety_boundary",
	})

	if event176NonOverlapString(t, m, "schema_version") != "modops.event179-isolated-game-canary-supervisor-model-contract.v1" ||
		event176NonOverlapInt(t, m, "event") != 179 || event176NonOverlapInt(t, m, "parent_event") != 178 ||
		event176NonOverlapString(t, m, "scope") != event179PhaseEModelScope || !event176NonOverlapBool(t, m, "development_only") ||
		!event176NonOverlapBool(t, m, "planning_only") || !event176NonOverlapBool(t, m, "model_only") || !event176NonOverlapBool(t, m, "phase_e_only") {
		t.Fatal("Event179 Phase E model identity drifted")
	}
	if event176NonOverlapString(t, m, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapBool(t, m, "phase_b_runtime_evidence_substitution_allowed") ||
		event176NonOverlapString(t, m, "phase_c_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_d_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_e_runtime_evidence_default") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_e_model_scope") != "SYNTHETIC_ISOLATED_ONLY" {
		t.Fatal("Event179 Phase E evidence boundary drifted")
	}

	wantSemantics := []string{
		"disposable_profile_and_save_namespace_contract",
		"exclusive_transaction_and_process_tree_ownership",
		"fixed_window_display_input_context_binding",
		"skse_skyui_mcm_registration_wait_model",
		"bounded_timeout_retry_budget",
		"unexpected_dialog_focus_loss_and_protected_dialog_abort",
		"credential_eula_login_and_cloud_conflict_abort",
		"privacy_redacted_game_client_capture_plan",
		"protected_profile_and_real_save_no_drift_pre_post_manifest",
		"cloud_save_detection_fail_closed",
		"safe_shutdown_current_transaction_only",
		"rollback_and_replay_safety",
		"deterministic_receipt_plan",
		"multiple_independent_runtime_pass_signals_required",
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "required_semantics"), wantSemantics) {
		t.Fatal("Event179 Phase E required semantics drifted")
	}
	for _, key := range []string{
		"phase_d_canonical_admission_required", "phase_d_revalidation_against_phase_c_required", "strict_unknown_field_rejection_required",
		"duplicate_json_key_rejection_required", "case_fold_equivalent_json_key_rejection_required", "canonical_plan_bytes_required",
		"disposable_profile_and_save_namespace_required", "exclusive_transaction_and_process_tree_ownership_required",
		"fixed_window_display_input_context_binding_required", "mcm_registration_wait_model_required", "bounded_timeout_retry_budget_required",
		"unsafe_dialog_focus_or_cloud_abort_required", "privacy_redacted_game_client_capture_plan_required",
		"protected_profile_and_real_save_no_drift_required", "cloud_save_detection_fail_closed_required",
		"safe_shutdown_current_transaction_only_required", "rollback_and_replay_safety_required", "deterministic_plan_seal_required",
		"multiple_independent_runtime_pass_signals_required", "separate_runtime_gate_required",
	} {
		if !event176NonOverlapBool(t, m, key) {
			t.Fatalf("Event179 Phase E required model property is false: %s", key)
		}
	}
	if event176NonOverlapInt(t, m, "max_raw_plan_bytes") != 262144 || event176NonOverlapInt(t, m, "required_independent_runtime_pass_signal_count") != 5 {
		t.Fatal("Event179 Phase E bounded plan or signal count drifted")
	}
	for _, key := range []string{
		"runtime_execution_authorized", "game_or_mo2_execution_authorized", "skse_execution_authorized", "ui_input_authorized",
		"runtime_capture_authorized", "save_or_cosave_write_authorized", "process_termination_authorized", "filesystem_mutation_authorized",
		"cloud_interaction_authorized", "formal_profile_write_authorized",
	} {
		if event176NonOverlapBool(t, m, key) {
			t.Fatalf("Event179 Phase E model unexpectedly authorizes %s", key)
		}
	}
	if event176NonOverlapString(t, m, "workflow_path") != event179PhaseEModelWorkflowPath ||
		event176NonOverlapString(t, m, "predecessor_allocation_receipt_path") != event179PhaseEAllocationReceipt {
		t.Fatal("Event179 Phase E model path binding drifted")
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "required_validation_jobs"), []string{"exact-head-quality", "reproducible-windows-and-hardware", "codeql-self-hosted"}) {
		t.Fatal("Event179 Phase E required validation lanes drifted")
	}

	rb := event176NonOverlapMap(t, m, "receipt_binding")
	event178AssertExactObjectKeys(t, rb, []string{
		"receipt_path", "algorithm", "receipt_may_not_bind_itself", "receipt_single_parent_required",
		"implementation_bytes_bound_to_receipt_parent", "independent_receipt_head_revalidation_required",
		"commit_or_workflow_ids_persisted_in_receipt", "validation_run_and_required_job_ids_persisted_in_receipt",
	})
	if event176NonOverlapString(t, rb, "receipt_path") != event179PhaseEModelReceiptPath || event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") || !event176NonOverlapBool(t, rb, "receipt_single_parent_required") ||
		!event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_receipt_parent") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") ||
		event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") || event176NonOverlapBool(t, rb, "validation_run_and_required_job_ids_persisted_in_receipt") {
		t.Fatal("Event179 Phase E receipt binding drifted")
	}
	event176NonOverlapAssertBoundaries(t, m)

	allocationIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event179PhaseEAllocationReceipt))
	if len(allocationIntroductions) != 1 {
		t.Fatalf("Event179 allocation receipt introduction is not unique: %v", allocationIntroductions)
	}
	workflowIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event179PhaseEModelWorkflowPath))
	if len(workflowIntroductions) != 1 {
		t.Fatalf("Event179 Phase E model workflow introduction is not unique: %v", workflowIntroductions)
	}
	routingCommit := workflowIntroductions[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routingCommit))
	if len(routingParents) != 2 || routingParents[1] != allocationIntroductions[0] {
		t.Fatal("Event179 Phase E model routing is not a direct child of the validated allocation receipt")
	}
	routingDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", allocationIntroductions[0], routingCommit))
	if len(routingDelta) != 1 || routingDelta[0] != event179PhaseEModelWorkflowPath {
		t.Fatalf("Event179 Phase E model routing is not workflow-only: %v", routingDelta)
	}

	bindingRef := "HEAD"
	receiptIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event179PhaseEModelReceiptPath))
	if len(receiptIntroductions) > 1 {
		t.Fatalf("Event179 Phase E model receipt introductions: %v", receiptIntroductions)
	}
	if len(receiptIntroductions) == 1 {
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptIntroductions[0]))
		if len(parents) != 2 {
			t.Fatal("Event179 Phase E model receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptIntroductions[0])); len(delta) != 1 || delta[0] != event179PhaseEModelReceiptPath {
			t.Fatalf("Event179 Phase E model receipt is not receipt-only: %v", delta)
		}
	}
	wantImplementation := []string{event179PhaseEModelContractPath, event179PhaseEModelSourcePath, event179PhaseEModelTestPath, event179PhaseEModelGovTestPath}
	delta := nonEmptyLines(gitOutput(t, root, "diff", "--name-only", routingCommit+"..."+bindingRef))
	if len(delta) != len(wantImplementation) {
		t.Fatalf("Event179 Phase E implementation delta cardinality drifted: %v", delta)
	}
	for _, p := range wantImplementation {
		if !contains(delta, p) {
			t.Fatalf("Event179 Phase E implementation delta missing %s", p)
		}
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event179PhaseEModelReceiptPath)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	r := event176NonOverlapObject(t, receiptRaw)
	event178AssertExactObjectKeys(t, receiptRaw, []string{
		"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "model_only", "status",
		"non_self_validating_receipt", "implementation_validation_completed_before_receipt_creation", "receipt_commit_validates_itself",
		"receipt_containing_head_requires_independent_revalidation", "phase_b_real_local_capability_evidence_status",
		"phase_b_runtime_evidence_substitution_allowed", "phase_e_runtime_evidence_status", "phase_e_model_scope",
		"runtime_or_write_authority_granted", "implementation_file_sha256", "validation_lanes", "public_release_boundary", "safety_boundary",
	})
	if event176NonOverlapString(t, r, "schema_version") != "modops.event179-isolated-game-canary-supervisor-model-validation-receipt.v1" ||
		event176NonOverlapInt(t, r, "event") != 179 || event176NonOverlapInt(t, r, "parent_event") != 178 || event176NonOverlapString(t, r, "scope") != event179PhaseEModelScope ||
		!event176NonOverlapBool(t, r, "development_only") || !event176NonOverlapBool(t, r, "planning_only") || !event176NonOverlapBool(t, r, "model_only") ||
		event176NonOverlapString(t, r, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, r, "non_self_validating_receipt") || !event176NonOverlapBool(t, r, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, r, "receipt_commit_validates_itself") || !event176NonOverlapBool(t, r, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event179 Phase E model receipt identity or chronology drifted")
	}
	if event176NonOverlapString(t, r, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapBool(t, r, "phase_b_runtime_evidence_substitution_allowed") || event176NonOverlapString(t, r, "phase_e_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, r, "phase_e_model_scope") != "SYNTHETIC_ISOLATED_ONLY" || event176NonOverlapBool(t, r, "runtime_or_write_authority_granted") {
		t.Fatal("Event179 Phase E model receipt widens evidence or authority")
	}

	files := event176NonOverlapMap(t, r, "implementation_file_sha256")
	wantFiles := []string{event179PhaseEModelWorkflowPath, event179PhaseEAllocationReceipt, event179PhaseEModelContractPath, event179PhaseEModelSourcePath, event179PhaseEModelTestPath, event179PhaseEModelGovTestPath}
	event176NonOverlapKeys(t, files, wantFiles)
	for _, p := range wantFiles {
		want := event176NonOverlapString(t, files, p)
		if !event176CapabilityValidSHA256(want) {
			t.Fatalf("Event179 Phase E receipt SHA-256 is invalid: %s", p)
		}
		got := event179PhaseEGitObjectSHA256(t, root, bindingRef, p)
		if got != want {
			t.Fatalf("Event179 Phase E receipt byte binding mismatch: %s", p)
		}
	}

	lanes := event176NonOverlapMap(t, r, "validation_lanes")
	for _, k := range []string{
		"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips",
		"utf8_secret_scan", "utf16_secret_scan", "phase_e_supervisor_model_semantics", "legacy_3000_5000_scale_continuity", "go_vet",
		"reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif",
	} {
		if event176NonOverlapString(t, lanes, k) != "PASS" {
			t.Fatalf("Event179 Phase E model receipt lane %s is not PASS", k)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_e_runtime_evidence") != "RUNTIME_UNKNOWN" || event176NonOverlapString(t, lanes, "phase_e_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_launch_ui_capture_write_or_termination_authority_granted") {
		t.Fatal("Event179 Phase E receipt runtime evidence boundary drifted")
	}
	if event176NonOverlapString(t, lanes, "windows_race") == "DEFERRED_NO_GCC" &&
		(event176NonOverlapBool(t, lanes, "windows_race_tests_executed") || event176NonOverlapBool(t, lanes, "windows_race_pass_claimed")) {
		t.Fatal("Event179 Phase E deferred race claimed PASS")
	}
	event176NonOverlapAssertBoundaries(t, r)
}

func event179PhaseEGitObjectSHA256(t *testing.T, root, ref, path string) string {
	t.Helper()
	cmd := exec.Command("git", "show", ref+":"+path)
	cmd.Dir = root
	b, err := cmd.Output()
	if err != nil {
		t.Fatalf("read immutable git object %s: %v", path, err)
	}
	sum := sha256.Sum256(b)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
