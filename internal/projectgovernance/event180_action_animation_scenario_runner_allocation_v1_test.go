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
	event180V1ContractPath          = "config/event180-action-animation-scenario-runner-allocation-governance-v1-contract.json"
	event180V1ReceiptPath           = "config/event180-action-animation-scenario-runner-allocation-governance-v1-validation-receipt.json"
	event180V1WorkflowPath          = ".github/workflows/pr-event180-action-animation-scenario-runner-allocation-v1-self-hosted-validation.yml"
	event180V1TestPath              = "internal/projectgovernance/event180_action_animation_scenario_runner_allocation_v1_test.go"
	event180V1LatestPredecessorPath = "config/event179-allocation-evidence-descendant-hardening-v1-validation-receipt.json"
	event180V1ScopeReceiptPath      = "config/event179-phase-e-to-phase-f-non-overlap-determination-v2-validation-receipt.json"
	event180V1TrackID               = "event180-action-animation-scenario-runner-phase-f"
	event180V1Scope                 = "DEVELOPMENT_ONLY_EVENT180_ACTION_ANIMATION_SCENARIO_RUNNER_PHASE_F_MACHINE_ALLOCATION_V1"
)

func TestEvent180ActionAnimationScenarioRunnerAllocationV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event180V1ContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)
	if event176NonOverlapString(t, m, "schema_version") != "modops.event180-action-animation-scenario-runner-allocation-governance-contract.v1" ||
		event176NonOverlapInt(t, m, "event") != 180 || event176NonOverlapInt(t, m, "parent_event") != 179 ||
		event176NonOverlapString(t, m, "scope") != event180V1Scope || !event176NonOverlapBool(t, m, "development_only") ||
		!event176NonOverlapBool(t, m, "planning_only") || !event176NonOverlapBool(t, m, "model_only") || event176NonOverlapBool(t, m, "production_scope_included") {
		t.Fatal("Event180 allocation identity or authority boundary drifted")
	}
	if event176NonOverlapString(t, m, "track_id") != event180V1TrackID || event176NonOverlapInt(t, m, "first_event") != 180 ||
		event176NonOverlapInt(t, m, "last_event") != 180 || event176NonOverlapInt(t, m, "next_unallocated_event") != 181 ||
		!event176NonOverlapBool(t, m, "scope_approved_for_development_allocation") || !event176NonOverlapBool(t, m, "phase_f_only") {
		t.Fatal("Event180 allocation range or phase binding drifted")
	}
	if event176NonOverlapString(t, m, "latest_validated_predecessor_receipt_path") != event180V1LatestPredecessorPath ||
		event176NonOverlapString(t, m, "scope_non_overlap_receipt_path") != event180V1ScopeReceiptPath ||
		event176NonOverlapString(t, m, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapBool(t, m, "phase_b_runtime_evidence_substitution_allowed") ||
		event176NonOverlapString(t, m, "phase_e_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_e_context_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_f_runtime_evidence_default") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_f_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, m, "phase_f_consumes_real_runtime_evidence") || event176NonOverlapBool(t, m, "phase_f_runtime_authority_granted") ||
		event176NonOverlapBool(t, m, "phase_f_game_or_mo2_or_skse_execution_authorized") || event176NonOverlapBool(t, m, "phase_f_filesystem_or_save_mutation_authorized") ||
		event176NonOverlapBool(t, m, "phase_f_process_termination_authorized") || event176NonOverlapBool(t, m, "phase_f_input_injection_authorized") ||
		event176NonOverlapBool(t, m, "phase_f_camera_control_authorized") || event176NonOverlapBool(t, m, "phase_f_runtime_capture_authorized") ||
		event176NonOverlapBool(t, m, "phase_f_papyrus_or_framework_event_injection_authorized") || event176NonOverlapString(t, m, "phase_f_missing_runtime_authorization_outcome") != "EXTERNAL_AUTHORIZATION_REQUIRED" {
		t.Fatal("Event180 runtime evidence or authority sequencing drifted")
	}
	wantSemantics := []string{
		"exact_behavior_engine_and_generator_output_identity_binding",
		"exact_animation_registry_package_and_skeleton_identity_binding",
		"exact_camera_combat_framework_and_input_map_identity_binding",
		"normalized_action_abstraction_bound_to_current_input_map",
		"reviewed_locomotion_dodge_sprint_combat_casting_interaction_camera_and_framework_scenarios",
		"synthetic_or_isolated_fixture_only_until_runtime_authorization",
		"high_risk_scenarios_require_disposable_test_cell_or_equivalent_fixture",
		"bounded_scenario_timeout_retry_and_recovery_budget",
		"t_pose_frozen_actor_missing_event_and_graph_timeout_classification",
		"camera_lock_input_lock_and_stuck_input_classification",
		"repeated_papyrus_fault_crash_and_process_hang_classification",
		"protected_profile_real_save_and_formal_profile_no_drift",
		"current_transaction_process_tree_ownership_only",
		"deterministic_scenario_receipt_plan",
		"replay_idempotency_and_fail_closed_unknown_state",
		"multiple_independent_runtime_pass_signals_required_when_runtime_is_separately_authorized",
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "required_semantics"), wantSemantics) {
		t.Fatal("Event180 required semantics drifted")
	}
	wantProhibited := []string{
		"GAME_LAUNCH",
		"MO2_LAUNCH",
		"SKSE_LAUNCH",
		"KEYBOARD_MOUSE_OR_CONTROLLER_INPUT_INJECTION",
		"PAPYRUS_MODEVENT_OR_FRAMEWORK_EVENT_INJECTION",
		"CAMERA_CONTROL",
		"RUNTIME_SCREENSHOT_OR_VIDEO_CAPTURE",
		"RUNTIME_LOG_OR_CRASH_CAPTURE",
		"SAVE_OR_COSAVE_WRITE",
		"PROCESS_TERMINATION",
		"CLOUD_INTERACTION",
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "prohibited_actions"), wantProhibited) {
		t.Fatal("Event180 prohibited actions drifted")
	}
	for _, key := range []string{"strict_unknown_field_rejection_required", "duplicate_key_rejection_required", "canonical_input_order_required", "contiguous_ranges_required", "full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required", "reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required", "self_hosted_codeql_sarif_required"} {
		if !event176NonOverlapBool(t, m, key) {
			t.Fatalf("Event180 required validation property is false: %s", key)
		}
	}
	if event176NonOverlapString(t, m, "workflow_path") != event180V1WorkflowPath || event176NonOverlapString(t, m, "registry_path") != registryPath ||
		event176NonOverlapString(t, m, "registry_test_path") != registryTestPath || event176NonOverlapString(t, m, "allocation_test_path") != event180V1TestPath {
		t.Fatal("Event180 path binding drifted")
	}
	rb := event176NonOverlapMap(t, m, "receipt_binding")
	if event176NonOverlapString(t, rb, "receipt_path") != event180V1ReceiptPath || event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") || !event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_pre_receipt_head") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") || event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("Event180 receipt binding drifted")
	}
	event176NonOverlapAssertBoundaries(t, m)

	var registry projectEventRegistry
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &registry)
	if len(registry.ActiveAllocations) < 8 || registry.NextUnallocatedEvent < 181 || registry.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event180 descendant registry continuity drifted")
	}
	a := registry.ActiveAllocations[7]
	if a.TrackID != event180V1TrackID || a.FirstEvent != 180 || a.LastEvent != 180 {
		t.Fatal("Event180 canonical registry allocation identity drifted")
	}

	predIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180V1LatestPredecessorPath))
	if len(predIntroductions) != 1 {
		t.Fatalf("Event179 latest predecessor receipt introduction is not unique: %v", predIntroductions)
	}
	scopeIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180V1ScopeReceiptPath))
	if len(scopeIntroductions) != 1 {
		t.Fatalf("Event179 Phase E-to-F scope receipt introduction is not unique: %v", scopeIntroductions)
	}
	workflowIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180V1WorkflowPath))
	if len(workflowIntroductions) != 1 {
		t.Fatalf("Event180 routing workflow introduction is not unique: %v", workflowIntroductions)
	}
	routingCommit := workflowIntroductions[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routingCommit))
	if len(routingParents) != 2 || routingParents[1] != predIntroductions[0] {
		t.Fatal("Event180 routing is not a direct child of the latest accepted Event179 receipt")
	}
	routingDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predIntroductions[0], routingCommit))
	if len(routingDelta) != 1 || routingDelta[0] != event180V1WorkflowPath {
		t.Fatalf("Event180 routing is not workflow-only: %v", routingDelta)
	}

	bindingRef := "HEAD"
	receiptIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180V1ReceiptPath))
	if len(receiptIntroductions) > 1 {
		t.Fatalf("Event180 receipt introductions: %v", receiptIntroductions)
	}
	if len(receiptIntroductions) == 1 {
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptIntroductions[0]))
		if len(parents) != 2 {
			t.Fatal("Event180 receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptIntroductions[0])); len(delta) != 1 || delta[0] != event180V1ReceiptPath {
			t.Fatalf("Event180 receipt is not receipt-only: %v", delta)
		}
	}

	var historicalRegistry projectEventRegistry
	event175DecodeStrictJSON(t, event176GitFileBytes(t, root, bindingRef, registryPath), &historicalRegistry)
	if len(historicalRegistry.ActiveAllocations) != 8 || historicalRegistry.NextUnallocatedEvent != 181 || historicalRegistry.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event180 historical implementation registry allocation state drifted")
	}
	historicalAllocation := historicalRegistry.ActiveAllocations[7]
	if historicalAllocation.TrackID != event180V1TrackID || historicalAllocation.FirstEvent != 180 || historicalAllocation.LastEvent != 180 {
		t.Fatal("Event180 historical registry allocation identity drifted")
	}

	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routingCommit {
		t.Fatal("Event180 implementation is not direct child of routing")
	}
	wantDelta := []string{event180V1ContractPath, registryPath, registryTestPath, event180V1TestPath}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routingCommit, bindingRef))
	if len(delta) != len(wantDelta) {
		t.Fatalf("Event180 implementation delta cardinality drifted: %v", delta)
	}
	for _, p := range wantDelta {
		if !contains(delta, p) {
			t.Fatalf("Event180 implementation delta missing %s", p)
		}
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event180V1ReceiptPath)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	r := event176NonOverlapObject(t, receiptRaw)
	if event176NonOverlapString(t, r, "schema_version") != "modops.event180-action-animation-scenario-runner-allocation-governance-validation-receipt.v1" ||
		event176NonOverlapInt(t, r, "event") != 180 || event176NonOverlapInt(t, r, "parent_event") != 179 || event176NonOverlapString(t, r, "scope") != event180V1Scope ||
		event176NonOverlapString(t, r, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !event176NonOverlapBool(t, r, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, r, "implementation_validation_completed_before_receipt_creation") || event176NonOverlapBool(t, r, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, r, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event180 receipt identity or sequencing drifted")
	}
	files := event176NonOverlapMap(t, r, "implementation_file_sha256")
	wantFiles := []string{event180V1WorkflowPath, event180V1LatestPredecessorPath, event180V1ScopeReceiptPath, registryPath, registryTestPath, event180V1TestPath, event180V1ContractPath}
	event176NonOverlapKeys(t, files, wantFiles)
	for _, p := range wantFiles {
		want := event176NonOverlapString(t, files, p)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, bindingRef, p)) != want {
			t.Fatalf("Event180 receipt byte binding mismatch: %s", p)
		}
	}
	lanes := event176NonOverlapMap(t, r, "validation_lanes")
	for _, k := range []string{"exact_head_checkout", "scheme_b_isolation", "event179_latest_receipt_continuity", "event179_phase_e_to_f_scope_receipt_continuity", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event180_machine_allocation_semantics", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if event176NonOverlapString(t, lanes, k) != "PASS" {
			t.Fatalf("Event180 receipt lane %s is not PASS", k)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_e_runtime_evidence") != "RUNTIME_UNKNOWN" || event176NonOverlapString(t, lanes, "phase_e_context_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_f_runtime_evidence") != "RUNTIME_UNKNOWN" || event176NonOverlapString(t, lanes, "phase_f_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_input_capture_write_or_launch_authority_granted") {
		t.Fatal("Event180 receipt widens runtime evidence or authority")
	}
	if event176NonOverlapString(t, lanes, "windows_race") == "DEFERRED_NO_GCC" && (event176NonOverlapBool(t, lanes, "windows_race_tests_executed") || event176NonOverlapBool(t, lanes, "windows_race_pass_claimed")) {
		t.Fatal("Event180 deferred race lane overclaims execution")
	}
	event176NonOverlapAssertBoundaries(t, r)
}
