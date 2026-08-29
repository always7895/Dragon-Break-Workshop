package projectgovernance

import (
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

const (
	event179V1ContractPath    = "config/event179-isolated-game-canary-supervisor-allocation-governance-v1-contract.json"
	event179V1ReceiptPath     = "config/event179-isolated-game-canary-supervisor-allocation-governance-v1-validation-receipt.json"
	event179V1WorkflowPath    = ".github/workflows/pr-event179-isolated-game-canary-supervisor-allocation-v1-self-hosted-validation.yml"
	event179V1TestPath        = "internal/projectgovernance/event179_isolated_game_canary_supervisor_allocation_v1_test.go"
	event179V1PredecessorPath = "config/event178-phase-d-to-phase-e-non-overlap-determination-v1-validation-receipt.json"
	event179V1TrackID         = "event179-isolated-game-canary-supervisor-phase-e"
	event179V1Scope           = "DEVELOPMENT_ONLY_EVENT179_ISOLATED_GAME_CANARY_SUPERVISOR_PHASE_E_MACHINE_ALLOCATION_V1"
)

func TestEvent179IsolatedGameCanarySupervisorAllocationV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event179V1ContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)
	if event176NonOverlapString(t, m, "schema_version") != "modops.event179-isolated-game-canary-supervisor-allocation-governance-contract.v1" ||
		event176NonOverlapInt(t, m, "event") != 179 || event176NonOverlapInt(t, m, "parent_event") != 178 ||
		event176NonOverlapString(t, m, "scope") != event179V1Scope || !event176NonOverlapBool(t, m, "development_only") ||
		!event176NonOverlapBool(t, m, "planning_only") || !event176NonOverlapBool(t, m, "model_only") || event176NonOverlapBool(t, m, "production_scope_included") {
		t.Fatal("Event179 allocation identity or authority boundary drifted")
	}
	if event176NonOverlapString(t, m, "track_id") != event179V1TrackID || event176NonOverlapInt(t, m, "first_event") != 179 ||
		event176NonOverlapInt(t, m, "last_event") != 179 || event176NonOverlapInt(t, m, "next_unallocated_event") != 180 ||
		!event176NonOverlapBool(t, m, "scope_approved_for_development_allocation") || !event176NonOverlapBool(t, m, "phase_e_only") {
		t.Fatal("Event179 allocation range or phase binding drifted")
	}
	if event176NonOverlapString(t, m, "scope_non_overlap_receipt_path") != event179V1PredecessorPath ||
		event176NonOverlapString(t, m, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapBool(t, m, "phase_b_runtime_evidence_substitution_allowed") ||
		event176NonOverlapString(t, m, "phase_c_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_d_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_d_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapString(t, m, "phase_e_runtime_evidence_default") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_e_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, m, "phase_e_consumes_real_runtime_evidence") || event176NonOverlapBool(t, m, "phase_e_runtime_authority_granted") ||
		event176NonOverlapBool(t, m, "phase_e_game_or_mo2_execution_authorized") || event176NonOverlapBool(t, m, "phase_e_filesystem_or_save_mutation_authorized") ||
		event176NonOverlapBool(t, m, "phase_e_process_termination_authorized") || event176NonOverlapBool(t, m, "phase_e_ui_input_authorized") ||
		event176NonOverlapBool(t, m, "phase_e_runtime_capture_authorized") || event176NonOverlapString(t, m, "phase_e_missing_runtime_authorization_outcome") != "EXTERNAL_AUTHORIZATION_REQUIRED" {
		t.Fatal("Event179 runtime evidence or authority sequencing drifted")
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
		t.Fatal("Event179 required semantics drifted")
	}
	wantProhibited := []string{"GAME_LAUNCH", "MO2_LAUNCH", "SKSE_LAUNCH", "UI_INPUT", "RUNTIME_SCREENSHOT_CAPTURE", "RUNTIME_LOG_CAPTURE", "SAVE_OR_COSAVE_WRITE", "PROCESS_TERMINATION", "CLOUD_INTERACTION"}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "prohibited_actions"), wantProhibited) {
		t.Fatal("Event179 prohibited actions drifted")
	}
	for _, key := range []string{"strict_unknown_field_rejection_required", "duplicate_key_rejection_required", "canonical_input_order_required", "contiguous_ranges_required", "full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required", "reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required", "self_hosted_codeql_sarif_required"} {
		if !event176NonOverlapBool(t, m, key) {
			t.Fatalf("Event179 required validation property is false: %s", key)
		}
	}
	if event176NonOverlapString(t, m, "workflow_path") != event179V1WorkflowPath || event176NonOverlapString(t, m, "registry_path") != registryPath ||
		event176NonOverlapString(t, m, "registry_test_path") != registryTestPath || event176NonOverlapString(t, m, "allocation_test_path") != event179V1TestPath {
		t.Fatal("Event179 path binding drifted")
	}
	rb := event176NonOverlapMap(t, m, "receipt_binding")
	if event176NonOverlapString(t, rb, "receipt_path") != event179V1ReceiptPath || event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") || !event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_pre_receipt_head") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") || event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("Event179 receipt binding drifted")
	}
	event176NonOverlapAssertBoundaries(t, m)

	var registry projectEventRegistry
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &registry)
	if len(registry.ActiveAllocations) < 7 || registry.NextUnallocatedEvent < 180 || registry.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event179 descendant registry continuity drifted")
	}
	a := registry.ActiveAllocations[6]
	if a.TrackID != event179V1TrackID || a.FirstEvent != 179 || a.LastEvent != 179 {
		t.Fatal("Event179 canonical registry allocation identity drifted")
	}

	predIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event179V1PredecessorPath))
	if len(predIntroductions) != 1 {
		t.Fatalf("Event178 Phase E non-overlap receipt introduction is not unique: %v", predIntroductions)
	}
	workflowIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event179V1WorkflowPath))
	if len(workflowIntroductions) != 1 {
		t.Fatalf("Event179 routing workflow introduction is not unique: %v", workflowIntroductions)
	}
	routingCommit := workflowIntroductions[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routingCommit))
	if len(routingParents) != 2 || routingParents[1] != predIntroductions[0] {
		t.Fatal("Event179 routing is not a direct child of the predecessor receipt")
	}
	routingDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predIntroductions[0], routingCommit))
	if len(routingDelta) != 1 || routingDelta[0] != event179V1WorkflowPath {
		t.Fatalf("Event179 routing is not workflow-only: %v", routingDelta)
	}

	bindingRef := "HEAD"
	receiptIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event179V1ReceiptPath))
	if len(receiptIntroductions) > 1 {
		t.Fatalf("Event179 receipt introductions: %v", receiptIntroductions)
	}
	if len(receiptIntroductions) == 1 {
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptIntroductions[0]))
		if len(parents) != 2 {
			t.Fatal("Event179 receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptIntroductions[0])); len(delta) != 1 || delta[0] != event179V1ReceiptPath {
			t.Fatalf("Event179 receipt is not receipt-only: %v", delta)
		}
	}

	var historicalRegistry projectEventRegistry
	event175DecodeStrictJSON(t, event176GitFileBytes(t, root, bindingRef, registryPath), &historicalRegistry)
	if len(historicalRegistry.ActiveAllocations) != 7 || historicalRegistry.NextUnallocatedEvent != 180 || historicalRegistry.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event179 historical implementation registry allocation state drifted")
	}
	historicalAllocation := historicalRegistry.ActiveAllocations[6]
	if historicalAllocation.TrackID != event179V1TrackID || historicalAllocation.FirstEvent != 179 || historicalAllocation.LastEvent != 179 {
		t.Fatal("Event179 historical registry allocation identity drifted")
	}

	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routingCommit {
		t.Fatal("Event179 implementation is not direct child of routing")
	}
	wantDelta := []string{event179V1ContractPath, registryPath, registryTestPath, event179V1TestPath}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routingCommit, bindingRef))
	if len(delta) != len(wantDelta) {
		t.Fatalf("Event179 implementation delta cardinality drifted: %v", delta)
	}
	for _, p := range wantDelta {
		if !contains(delta, p) {
			t.Fatalf("Event179 implementation delta missing %s", p)
		}
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event179V1ReceiptPath)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	r := event176NonOverlapObject(t, receiptRaw)
	if event176NonOverlapString(t, r, "schema_version") != "modops.event179-isolated-game-canary-supervisor-allocation-governance-validation-receipt.v1" ||
		event176NonOverlapInt(t, r, "event") != 179 || event176NonOverlapInt(t, r, "parent_event") != 178 || event176NonOverlapString(t, r, "scope") != event179V1Scope ||
		event176NonOverlapString(t, r, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !event176NonOverlapBool(t, r, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, r, "implementation_validation_completed_before_receipt_creation") || event176NonOverlapBool(t, r, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, r, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event179 receipt identity or sequencing drifted")
	}
	files := event176NonOverlapMap(t, r, "implementation_file_sha256")
	wantFiles := []string{event179V1WorkflowPath, event179V1PredecessorPath, registryPath, registryTestPath, event179V1TestPath, event179V1ContractPath}
	event176NonOverlapKeys(t, files, wantFiles)
	for _, p := range wantFiles {
		want := event176NonOverlapString(t, files, p)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, bindingRef, p)) != want {
			t.Fatalf("Event179 receipt byte binding mismatch: %s", p)
		}
	}
	lanes := event176NonOverlapMap(t, r, "validation_lanes")
	for _, k := range []string{"exact_head_checkout", "scheme_b_isolation", "event178_phase_e_non_overlap_receipt_continuity", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event179_machine_allocation_semantics", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if event176NonOverlapString(t, lanes, k) != "PASS" {
			t.Fatalf("Event179 receipt lane %s is not PASS", k)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_c_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_d_runtime_evidence") != "RUNTIME_UNKNOWN" || event176NonOverlapString(t, lanes, "phase_d_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapString(t, lanes, "phase_e_runtime_evidence") != "RUNTIME_UNKNOWN" || event176NonOverlapString(t, lanes, "phase_e_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_ui_write_or_launch_authority_granted") {
		t.Fatal("Event179 receipt widens runtime evidence or authority")
	}
	if event176NonOverlapString(t, lanes, "windows_race") == "DEFERRED_NO_GCC" && (event176NonOverlapBool(t, lanes, "windows_race_tests_executed") || event176NonOverlapBool(t, lanes, "windows_race_pass_claimed")) {
		t.Fatal("Event179 deferred race claimed PASS")
	}
	event176NonOverlapAssertBoundaries(t, r)
}
