package projectgovernance

import (
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

const (
	event179PhaseFNonOverlapV2ContractPath  = "config/event179-phase-e-to-phase-f-non-overlap-determination-v2-contract.json"
	event179PhaseFNonOverlapV2ReceiptPath   = "config/event179-phase-e-to-phase-f-non-overlap-determination-v2-validation-receipt.json"
	event179PhaseFWorkflowV2Path            = ".github/workflows/pr-event179-phase-e-to-phase-f-non-overlap-determination-v2-self-hosted-validation.yml"
	event179PhaseFPredecessorV2ReceiptPath  = "config/event179-isolated-game-canary-supervisor-hardening-v2-validation-receipt.json"
	event179PhaseFPredecessorV2ContractPath = "config/event179-isolated-game-canary-supervisor-hardening-v2-contract.json"
	event179PhaseFTestV2Path                = "internal/projectgovernance/event179_phase_e_to_phase_f_non_overlap_determination_v2_test.go"
)

func TestEvent179PhaseEToPhaseFNonOverlapDeterminationV2Contract(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event179PhaseFNonOverlapV2ContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)
	event176NonOverlapKeys(t, m, []string{
		"schema_version", "event", "successor_event", "scope", "development_only", "determination_only",
		"predecessor_receipt_path", "predecessor_receipt_sha256", "predecessor_implementation_contract_path", "predecessor_implementation_contract_sha256",
		"predecessor_hardening_supersedes_phase_e_v1_for_successor_dependency", "predecessor_hardening_closure_required",
		"phase_b_real_local_capability_evidence_status", "phase_b_real_local_capability_evidence_required_before_runtime_qualification",
		"phase_b_missing_evidence_may_not_be_promoted_by_static_evidence", "phase_c_runtime_evidence_status", "phase_c_runtime_evidence_may_not_be_promoted_by_static_evidence",
		"phase_d_runtime_evidence_status", "phase_d_model_scope", "phase_d_runtime_evidence_may_not_be_promoted_by_static_evidence",
		"phase_e_runtime_evidence_status", "phase_e_context_evidence_status", "phase_e_model_scope",
		"phase_e_runtime_evidence_may_not_be_promoted_by_static_evidence", "phase_e_context_evidence_may_not_be_promoted_by_static_evidence",
		"phase_f_scope", "phase_f_model_only", "phase_f_synthetic_or_isolated_fixtures_only", "phase_f_consumes_real_runtime_evidence",
		"phase_f_can_proceed_to_model_only_allocation_without_runtime_authorization", "phase_f_runtime_evidence_default", "phase_f_missing_runtime_authorization_outcome",
		"phase_f_runtime_launch_authorized", "phase_f_game_or_mo2_execution_authorized", "phase_f_ui_or_action_input_authorized",
		"phase_f_filesystem_or_save_mutation_authorized", "phase_f_process_termination_authorized", "phase_f_runtime_capture_authorized",
		"phase_f_required_semantics", "phase_f_prohibited_actions", "event180_allocation_allowed_after_independent_revalidation",
		"event180_allocation_must_remain_model_only", "event180_may_claim_runtime_authorization_or_runtime_evidence",
		"workflow_path", "bound_file_sha256", "receipt_binding", "public_release_boundary", "safety_boundary",
	})
	if event176NonOverlapString(t, m, "schema_version") != "modops.event179-phase-e-to-phase-f-non-overlap-determination-contract.v2" ||
		event176NonOverlapInt(t, m, "event") != 179 ||
		event176NonOverlapInt(t, m, "successor_event") != 180 ||
		event176NonOverlapString(t, m, "scope") != "DEVELOPMENT_ONLY_EVENT179_PHASE_E_TO_PHASE_F_NON_OVERLAP_DETERMINATION_V2" ||
		!event176NonOverlapBool(t, m, "development_only") ||
		!event176NonOverlapBool(t, m, "determination_only") {
		t.Fatal("V2 non-overlap determination identity is invalid")
	}
	if event176NonOverlapString(t, m, "predecessor_receipt_path") != event179PhaseFPredecessorV2ReceiptPath ||
		event176NonOverlapString(t, m, "predecessor_receipt_sha256") != "42A5F1C1D005E357646B49E8CB96229AECCEDABFA835F4093AE5459E086A68C0" ||
		event176NonOverlapString(t, m, "predecessor_implementation_contract_path") != event179PhaseFPredecessorV2ContractPath ||
		event176NonOverlapString(t, m, "predecessor_implementation_contract_sha256") != "C1739C4123705B2B3841B0E7B9185C01667AC12FDF51CF653AA7B53172E2B9C9" ||
		!event176NonOverlapBool(t, m, "predecessor_hardening_supersedes_phase_e_v1_for_successor_dependency") ||
		!event176NonOverlapBool(t, m, "predecessor_hardening_closure_required") {
		t.Fatal("V2 predecessor hardening binding is invalid")
	}
	for p, k := range map[string]string{
		event179PhaseFPredecessorV2ReceiptPath:  "predecessor_receipt_sha256",
		event179PhaseFPredecessorV2ContractPath: "predecessor_implementation_contract_sha256",
	} {
		if event176CapabilitySHA256(event176CapabilityReadFile(t, root, p)) != event176NonOverlapString(t, m, k) {
			t.Fatalf("V2 predecessor bytes drifted: %s", p)
		}
	}
	predContract := event176NonOverlapObject(t, event176CapabilityReadFile(t, root, event179PhaseFPredecessorV2ContractPath))
	if !event176NonOverlapBool(t, predContract, "supersedes_phase_e_v1_for_successor_dependency") ||
		event176NonOverlapString(t, predContract, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, predContract, "phase_e_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, predContract, "phase_e_context_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, predContract, "phase_e_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, predContract, "runtime_or_write_authority_granted") {
		t.Fatal("V2 predecessor hardening boundary drifted")
	}
	wantHardening := []string{
		"exact_game_runtime_skse_modlist_load_order_config_visual_generator_identity_binding",
		"fixed_monitor_display_resolution_refresh_dpi_hdr_window_ui_scale_placement_binding",
		"fixed_keyboard_ime_controller_overlay_accessibility_focus_owner_binding",
		"uac_or_protected_desktop_and_context_drift_fail_closed",
		"privacy_redacted_client_area_capture_method_and_scaling_binding",
		"raw_capture_ephemeral_only_and_no_durable_unredacted_retention",
		"disposable_save_namespace_ownership_manifest_and_exclusive_create",
		"skse_cosave_serialization_missing_form_changed_formid_and_script_stabilization_qualification",
		"bounded_critical_log_crash_persistence_output_cloud_and_save_ownership_signals",
		"admitted_base_plan_byte_binding_and_recomputed_seal_substitution_resistance",
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, predContract, "hardening_closes"), wantHardening) {
		t.Fatal("required Phase E hardening closure drifted")
	}
	pred := event176NonOverlapObject(t, event176CapabilityReadFile(t, root, event179PhaseFPredecessorV2ReceiptPath))
	lanes := event176NonOverlapMap(t, pred, "validation_lanes")
	for _, k := range []string{
		"exact_head_checkout", "scheme_b_isolation", "event179_v1_receipt_continuity", "canonical_formatting", "go_mod_verify",
		"full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "phase_e_v2_hardening_model",
		"legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif",
	} {
		if event176NonOverlapString(t, lanes, k) != "PASS" {
			t.Fatalf("predecessor V2 hardening lane %s is not PASS", k)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_e_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_e_context_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_e_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_input_capture_write_or_launch_authority_granted") {
		t.Fatal("predecessor V2 receipt widens runtime evidence or authority")
	}
	if event176NonOverlapString(t, lanes, "windows_race") == "DEFERRED_NO_GCC" {
		if event176NonOverlapBool(t, lanes, "windows_race_tests_executed") || event176NonOverlapBool(t, lanes, "windows_race_pass_claimed") {
			t.Fatal("predecessor deferred race claimed PASS")
		}
	}
	if event176NonOverlapString(t, m, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		!event176NonOverlapBool(t, m, "phase_b_real_local_capability_evidence_required_before_runtime_qualification") ||
		!event176NonOverlapBool(t, m, "phase_b_missing_evidence_may_not_be_promoted_by_static_evidence") ||
		event176NonOverlapString(t, m, "phase_c_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		!event176NonOverlapBool(t, m, "phase_c_runtime_evidence_may_not_be_promoted_by_static_evidence") ||
		event176NonOverlapString(t, m, "phase_d_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_d_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		!event176NonOverlapBool(t, m, "phase_d_runtime_evidence_may_not_be_promoted_by_static_evidence") ||
		event176NonOverlapString(t, m, "phase_e_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_e_context_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_e_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		!event176NonOverlapBool(t, m, "phase_e_runtime_evidence_may_not_be_promoted_by_static_evidence") ||
		!event176NonOverlapBool(t, m, "phase_e_context_evidence_may_not_be_promoted_by_static_evidence") {
		t.Fatal("missing Phase B/C/D/E evidence is being substituted")
	}
	if event176NonOverlapString(t, m, "phase_f_scope") != "ACTION_AND_ANIMATION_SCENARIO_RUNNER_PLAN_AND_SYNTHETIC_MODEL_ONLY" ||
		!event176NonOverlapBool(t, m, "phase_f_model_only") ||
		!event176NonOverlapBool(t, m, "phase_f_synthetic_or_isolated_fixtures_only") ||
		event176NonOverlapBool(t, m, "phase_f_consumes_real_runtime_evidence") ||
		!event176NonOverlapBool(t, m, "phase_f_can_proceed_to_model_only_allocation_without_runtime_authorization") ||
		event176NonOverlapString(t, m, "phase_f_runtime_evidence_default") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_f_missing_runtime_authorization_outcome") != "EXTERNAL_AUTHORIZATION_REQUIRED" ||
		event176NonOverlapBool(t, m, "phase_f_runtime_launch_authorized") ||
		event176NonOverlapBool(t, m, "phase_f_game_or_mo2_execution_authorized") ||
		event176NonOverlapBool(t, m, "phase_f_ui_or_action_input_authorized") ||
		event176NonOverlapBool(t, m, "phase_f_filesystem_or_save_mutation_authorized") ||
		event176NonOverlapBool(t, m, "phase_f_process_termination_authorized") ||
		event176NonOverlapBool(t, m, "phase_f_runtime_capture_authorized") {
		t.Fatal("Phase F model-only boundary is invalid")
	}
	wantSemantics := []string{
		"exact_behavior_engine_and_generator_output_binding",
		"exact_animation_package_registry_skeleton_and_framework_identity_binding",
		"normalized_action_abstraction_bound_to_current_input_map",
		"reviewed_scenario_catalog_locomotion_dodge_sprint_combat_casting_interaction_camera_framework_events",
		"deterministic_fixture_actor_and_camera_state_binding",
		"bounded_scenario_timeout_retry_and_recovery_model",
		"t_pose_frozen_actor_missing_event_and_graph_timeout_detection",
		"camera_and_input_lock_detection_and_recovery",
		"bounded_papyrus_fault_and_reproducible_crash_signal_classification",
		"process_hang_detection_without_unowned_process_termination",
		"disposable_test_cell_or_isolated_fixture_required_for_high_risk_scenarios",
		"privacy_redacted_capture_and_log_evidence_plan",
		"protected_profile_and_real_save_no_drift_required",
		"multiple_independent_runtime_pass_signals_required",
		"rollback_replay_and_safe_shutdown_contract",
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "phase_f_required_semantics"), wantSemantics) {
		t.Fatal("Phase F required semantics drifted")
	}
	wantProhibited := []string{
		"GAME_LAUNCH", "MO2_LAUNCH", "SKSE_LAUNCH", "UI_INPUT", "ACTION_INPUT_INJECTION",
		"CONTROLLER_INPUT_INJECTION", "PAPYRUS_OR_FRAMEWORK_EVENT_INJECTION", "CAMERA_CONTROL",
		"RUNTIME_SCREENSHOT_CAPTURE", "RUNTIME_LOG_CAPTURE", "SAVE_OR_COSAVE_WRITE", "PROCESS_TERMINATION", "CLOUD_INTERACTION",
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "phase_f_prohibited_actions"), wantProhibited) {
		t.Fatal("Phase F prohibited-action set drifted")
	}
	if !event176NonOverlapBool(t, m, "event180_allocation_allowed_after_independent_revalidation") ||
		!event176NonOverlapBool(t, m, "event180_allocation_must_remain_model_only") ||
		event176NonOverlapBool(t, m, "event180_may_claim_runtime_authorization_or_runtime_evidence") {
		t.Fatal("Event180 sequencing is widened")
	}
	if event176NonOverlapString(t, m, "workflow_path") != event179PhaseFWorkflowV2Path {
		t.Fatal("workflow path mismatch")
	}
	bound := event176NonOverlapMap(t, m, "bound_file_sha256")
	event176NonOverlapKeys(t, bound, []string{event179PhaseFTestV2Path})
	wantTest := event176NonOverlapString(t, bound, event179PhaseFTestV2Path)
	if got := event176CapabilitySHA256(event176CapabilityReadFile(t, root, event179PhaseFTestV2Path)); got != wantTest || !event176CapabilityValidSHA256(wantTest) {
		t.Fatalf("test byte binding mismatch: got %s want %s", got, wantTest)
	}
	rb := event176NonOverlapMap(t, m, "receipt_binding")
	if event176NonOverlapString(t, rb, "receipt_path") != event179PhaseFNonOverlapV2ReceiptPath ||
		event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") ||
		!event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_receipt_parent") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") ||
		event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("receipt binding policy is invalid")
	}
	event176NonOverlapAssertBoundaries(t, m)
}

func TestEvent179PhaseEToPhaseFNonOverlapDeterminationV2OptionalReceiptIntegrity(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	if _, err := os.Stat(filepath.Join(root, filepath.FromSlash(event179PhaseFNonOverlapV2ReceiptPath))); err != nil {
		if os.IsNotExist(err) {
			return
		}
		t.Fatal(err)
	}
	raw := event176CapabilityReadFile(t, root, event179PhaseFNonOverlapV2ReceiptPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)
	if event176NonOverlapString(t, m, "schema_version") != "modops.event179-phase-e-to-phase-f-non-overlap-determination-validation-receipt.v2" ||
		event176NonOverlapInt(t, m, "event") != 179 ||
		event176NonOverlapInt(t, m, "successor_event") != 180 ||
		event176NonOverlapString(t, m, "status") != "VALIDATED_DETERMINATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, m, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, m, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, m, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, m, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("V2 receipt identity is invalid")
	}
	files := event176NonOverlapMap(t, m, "implementation_file_sha256")
	wantFiles := []string{
		event179PhaseFWorkflowV2Path,
		event179PhaseFPredecessorV2ContractPath,
		event179PhaseFPredecessorV2ReceiptPath,
		event179PhaseFNonOverlapV2ContractPath,
		event179PhaseFTestV2Path,
	}
	event176NonOverlapKeys(t, files, wantFiles)
	for _, p := range wantFiles {
		want := event176NonOverlapString(t, files, p)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176CapabilityReadFile(t, root, p)) != want {
			t.Fatalf("V2 receipt binding mismatch for %s", p)
		}
	}
	lanes := event176NonOverlapMap(t, m, "validation_lanes")
	for _, k := range []string{
		"exact_head_checkout", "scheme_b_isolation", "event179_v2_hardening_receipt_continuity", "canonical_formatting",
		"go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan",
		"phase_e_to_phase_f_non_overlap_determination_v2", "legacy_3000_5000_scale_continuity", "go_vet",
		"reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif",
	} {
		if event176NonOverlapString(t, lanes, k) != "PASS" {
			t.Fatalf("V2 receipt lane %s is not PASS", k)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_e_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_e_context_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_e_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapString(t, lanes, "phase_f_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_f_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_input_capture_write_or_launch_authority_granted") {
		t.Fatal("V2 receipt widens runtime evidence or authority")
	}
	if event176NonOverlapString(t, lanes, "windows_race") == "DEFERRED_NO_GCC" {
		if event176NonOverlapBool(t, lanes, "windows_race_tests_executed") || event176NonOverlapBool(t, lanes, "windows_race_pass_claimed") {
			t.Fatal("V2 deferred race claimed PASS")
		}
	}
	event176NonOverlapAssertBoundaries(t, m)
}
