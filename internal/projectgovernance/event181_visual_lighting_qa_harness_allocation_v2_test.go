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
	event181V2ContractPath          = "config/event181-visual-lighting-qa-harness-allocation-governance-v2-contract.json"
	event181V2ReceiptPath           = "config/event181-visual-lighting-qa-harness-allocation-governance-v2-validation-receipt.json"
	event181V2WorkflowPath          = ".github/workflows/pr-event181-visual-lighting-qa-harness-allocation-source-truth-v2-self-hosted-validation.yml"
	event181V2TestPath              = "internal/projectgovernance/event181_visual_lighting_qa_harness_allocation_v2_test.go"
	event181V2LatestPredecessorPath = "config/event180-source-of-truth-successor-binding-repair-v4-validation-receipt.json"
	event181V2GovernancePath        = "docs/PROJECT_GOVERNANCE.md"
	event181V2TrackID               = "event181-visual-lighting-qa-harness-phase-g"
	event181V2Scope                 = "DEVELOPMENT_ONLY_EVENT181_VISUAL_LIGHTING_QA_HARNESS_PHASE_G_MACHINE_ALLOCATION_V2"
	event181V2PredecessorSHA256     = "401F74600A06215329F0A0658D67643FA12823BDB54245B4848854F14A18283C"
)

var event181V2ContractKeys = []string{
	"allocation_test_path", "bound_file_sha256", "canonical_input_order_required", "capture_authority_granted",
	"contiguous_ranges_required", "development_only", "duplicate_key_rejection_required", "event", "event182_authorized",
	"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required", "exact_safety_boundary_required",
	"exact_validation_lanes_required", "execution_authority_granted", "first_event", "full_repository_regression_required",
	"game_or_mo2_access_authorized", "go_mod_verify_required", "go_vet_required", "governance_document_path", "last_event",
	"latest_validated_predecessor_receipt_path", "latest_validated_predecessor_receipt_sha256", "model_only",
	"mutation_authority_granted", "next_unallocated_event", "operational_capacity_consumption_authorized", "parent_event",
	"phase_b_real_local_capability_evidence_status", "phase_b_runtime_evidence_substitution_allowed", "phase_f_runtime_evidence_status",
	"phase_g_config_or_driver_write_authorized", "phase_g_consumes_real_runtime_evidence", "phase_g_filesystem_or_save_mutation_authorized",
	"phase_g_game_or_mo2_or_skse_execution_authorized", "phase_g_input_injection_authorized", "phase_g_missing_runtime_authorization_outcome",
	"phase_g_model_scope", "phase_g_only", "phase_g_process_termination_authorized", "phase_g_runtime_authority_granted",
	"phase_g_runtime_capture_authorized", "phase_g_runtime_evidence_default", "phase_g_shader_or_postprocess_injection_authorized",
	"planning_only", "production_scope_included", "prohibited_actions", "public_release_boundary", "read_only_hardware_validation_required",
	"receipt_binding", "registry_path", "registry_test_path", "reproducible_windows_runtime_identity_required", "required_semantics",
	"safety_boundary", "schema_version", "scope", "scope_approved_for_development_allocation", "scope_non_overlap_receipt_path",
	"scope_non_overlap_receipt_sha256", "self_hosted_codeql_sarif_required", "strict_unknown_field_rejection_required",
	"successor_aware_governance_registry_drift_regression_required", "track_id", "utf16_secret_scan_required", "utf8_secret_scan_required",
	"workflow_path",
}

var event181V2ReceiptKeys = []string{
	"development_only", "event", "implementation_file_sha256", "implementation_validation_completed_before_receipt_creation",
	"non_self_validating_receipt", "parent_event", "predecessor_receipt_sha256", "public_release_boundary",
	"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation", "safety_boundary",
	"schema_version", "scope", "status", "validation_lanes",
}

var event181V2LaneKeys = []string{
	"canonical_formatting", "duplicate_key_rejection", "event182_authorized", "exact_contract_top_level_fields", "exact_head_checkout",
	"exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized", "go_mod_verify", "go_vet",
	"governance_registry_drift_regression", "legacy_3000_5000_scale_continuity", "operational_capacity_consumption_authorized",
	"phase_b_real_local_capability_evidence", "phase_f_runtime_evidence", "phase_g_model_scope", "phase_g_runtime_evidence",
	"read_only_hardware_validation", "reproducible_windows_runtime_identity",
	"runtime_launch_capture_config_driver_shader_input_write_or_termination_authority_granted", "scheme_b_isolation",
	"self_hosted_codeql_sarif", "source_of_truth_strict_governance_receipt_continuity", "strict_unknown_field_rejection",
	"utf16_secret_scan", "utf8_secret_scan", "windows_race", "windows_race_pass_claimed", "windows_race_tests_executed",
}

func TestEvent181VisualLightingQAHarnessAllocationV2ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event181V2ContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event181V2StrictObject(t, raw, event181V2ContractKeys)

	if event176NonOverlapString(t, m, "schema_version") != "modops.event181-visual-lighting-qa-harness-allocation-governance-contract.v2" ||
		event176NonOverlapInt(t, m, "event") != 181 || event176NonOverlapInt(t, m, "parent_event") != 180 ||
		event176NonOverlapString(t, m, "scope") != event181V2Scope || !event176NonOverlapBool(t, m, "development_only") ||
		!event176NonOverlapBool(t, m, "planning_only") || !event176NonOverlapBool(t, m, "model_only") || event176NonOverlapBool(t, m, "production_scope_included") {
		t.Fatal("Event181 V2 allocation identity or authority boundary drifted")
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted",
		"capture_authority_granted", "mutation_authority_granted", "event182_authorized",
	} {
		if event176NonOverlapBool(t, m, key) {
			t.Fatalf("Event181 V2 widened explicit authority: %s", key)
		}
	}
	if event176NonOverlapString(t, m, "track_id") != event181V2TrackID || event176NonOverlapInt(t, m, "first_event") != 181 ||
		event176NonOverlapInt(t, m, "last_event") != 181 || event176NonOverlapInt(t, m, "next_unallocated_event") != 182 ||
		!event176NonOverlapBool(t, m, "scope_approved_for_development_allocation") || !event176NonOverlapBool(t, m, "phase_g_only") {
		t.Fatal("Event181 V2 allocation range or phase binding drifted")
	}
	if event176NonOverlapString(t, m, "latest_validated_predecessor_receipt_path") != event181V2LatestPredecessorPath ||
		event176NonOverlapString(t, m, "scope_non_overlap_receipt_path") != event181V2LatestPredecessorPath ||
		event176NonOverlapString(t, m, "latest_validated_predecessor_receipt_sha256") != event181V2PredecessorSHA256 ||
		event176NonOverlapString(t, m, "scope_non_overlap_receipt_sha256") != event181V2PredecessorSHA256 ||
		event176CapabilitySHA256(event176CapabilityReadFile(t, root, event181V2LatestPredecessorPath)) != event181V2PredecessorSHA256 {
		t.Fatal("Event181 V2 accepted predecessor receipt binding drifted")
	}

	pred := event181V2StrictObject(t, event176CapabilityReadFile(t, root, event181V2LatestPredecessorPath), strictRepairReceiptKeys)
	if event176NonOverlapString(t, pred, "status") != "VALIDATED_SUCCESSOR_BINDING_REPAIR_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, pred, "non_self_validating_receipt") || !event176NonOverlapBool(t, pred, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, pred, "receipt_commit_validates_itself") || !event176NonOverlapBool(t, pred, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event181 V2 predecessor receipt sequencing drifted")
	}
	predLanes := event176NonOverlapMap(t, pred, "validation_lanes")
	if err := strictRepairExactKeys(predLanes, strictRepairLaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range strictRepairLaneKeys {
		switch key {
		case "event181_allocation_authorized", "event182_authorized", "game_or_mo2_access_authorized", "operational_capacity_consumption_authorized", "windows_race_pass_claimed", "windows_race_tests_executed":
			if event176NonOverlapBool(t, predLanes, key) {
				t.Fatalf("Event181 V2 predecessor widened %s", key)
			}
		case "windows_race":
			if got := event176NonOverlapString(t, predLanes, key); got != "PASS" && got != "DEFERRED_NO_GCC" {
				t.Fatalf("Event181 V2 predecessor lane %s = %s", key, got)
			}
		default:
			if event176NonOverlapString(t, predLanes, key) != "PASS" {
				t.Fatalf("Event181 V2 predecessor lane %s is not PASS", key)
			}
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(pred, "authority_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(pred, "public_release_boundary"))

	if event176NonOverlapString(t, m, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapBool(t, m, "phase_b_runtime_evidence_substitution_allowed") || event176NonOverlapString(t, m, "phase_f_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_g_runtime_evidence_default") != "RUNTIME_UNKNOWN" || event176NonOverlapString(t, m, "phase_g_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, m, "phase_g_consumes_real_runtime_evidence") || event176NonOverlapBool(t, m, "phase_g_runtime_authority_granted") ||
		event176NonOverlapBool(t, m, "phase_g_game_or_mo2_or_skse_execution_authorized") || event176NonOverlapBool(t, m, "phase_g_filesystem_or_save_mutation_authorized") ||
		event176NonOverlapBool(t, m, "phase_g_process_termination_authorized") || event176NonOverlapBool(t, m, "phase_g_input_injection_authorized") ||
		event176NonOverlapBool(t, m, "phase_g_runtime_capture_authorized") || event176NonOverlapBool(t, m, "phase_g_config_or_driver_write_authorized") ||
		event176NonOverlapBool(t, m, "phase_g_shader_or_postprocess_injection_authorized") || event176NonOverlapString(t, m, "phase_g_missing_runtime_authorization_outcome") != "EXTERNAL_AUTHORIZATION_REQUIRED" {
		t.Fatal("Event181 V2 runtime evidence or authority sequencing drifted")
	}

	wantSemantics := []string{
		"exact_renderer_shader_weather_lighting_postprocess_and_pbr_identity_binding",
		"exact_display_monitor_resolution_refresh_hdr_sdr_dpi_ui_scale_window_mode_and_multimonitor_context_binding",
		"exact_upscaler_shadow_volumetric_grass_lod_frame_generation_color_profile_and_driver_override_identity_binding",
		"deterministic_reference_scene_cell_weather_time_camera_player_npc_rng_particle_and_warmup_fixture_catalog",
		"synthetic_or_isolated_fixture_only_until_runtime_authorization",
		"reviewed_stability_balanced_quality_and_performance_profile_models",
		"visual_reference_expectations_bound_to_configuration_bytes_and_asset_identity",
		"pbr_material_normal_parallax_reflection_shadow_and_light_consistency_qa_model",
		"missing_texture_black_face_seam_z_fighting_flicker_clipping_exposure_and_deterministic_scene_drift_classification",
		"aesthetic_color_grading_and_subtle_lighting_intent_remain_reviewed_unless_exact_baseline_is_supplied",
		"repeated_samples_with_explicit_tolerance_confidence_and_nondeterminism_policy",
		"shader_compilation_warmup_separated_from_steady_state_measurement",
		"bounded_frame_time_fps_vram_ram_draw_call_and_shader_compilation_budget_model",
		"enb_reshade_community_shaders_upscaler_hdr_frame_generation_color_profile_and_driver_compatibility_mutual_exclusion_graph",
		"shader_and_cache_outputs_isolated_and_cleanup_requires_separate_evidence_bound_plan",
		"privacy_redacted_client_area_capture_evidence_plan_without_runtime_capture_authority",
		"configuration_readback_and_before_after_byte_binding_plan_without_write_authority",
		"protected_profile_real_save_driver_state_and_formal_profile_no_drift",
		"deterministic_qa_receipt_plan_and_replay_idempotency",
		"multiple_independent_runtime_visual_and_performance_signals_required_when_runtime_is_separately_authorized",
		"single_screenshot_single_fps_sample_or_visual_difference_alone_never_constitutes_automatic_aesthetic_pass",
		"fail_closed_unknown_context_drift_low_confidence_or_privacy_risk_state",
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "required_semantics"), wantSemantics) {
		t.Fatal("Event181 V2 required semantics drifted")
	}
	wantProhibited := []string{
		"GAME_LAUNCH", "MO2_LAUNCH", "SKSE_LAUNCH", "RUNTIME_SCREENSHOT_OR_VIDEO_CAPTURE", "RUNTIME_LOG_OR_GPU_TRACE_CAPTURE",
		"INI_JSON_TOML_XML_OR_MCM_CONFIG_WRITE", "GRAPHICS_DRIVER_OR_DISPLAY_STATE_WRITE", "SHADER_OR_POSTPROCESS_INJECTION",
		"KEYBOARD_MOUSE_OR_CONTROLLER_INPUT_INJECTION", "SAVE_OR_COSAVE_WRITE", "PROCESS_TERMINATION", "SHADER_OR_CACHE_CLEANUP", "CLOUD_INTERACTION",
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "prohibited_actions"), wantProhibited) {
		t.Fatal("Event181 V2 prohibited actions drifted")
	}
	for _, key := range []string{
		"strict_unknown_field_rejection_required", "duplicate_key_rejection_required", "canonical_input_order_required", "contiguous_ranges_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required", "self_hosted_codeql_sarif_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required", "exact_validation_lanes_required",
		"exact_safety_boundary_required", "successor_aware_governance_registry_drift_regression_required",
	} {
		if !event176NonOverlapBool(t, m, key) {
			t.Fatalf("Event181 V2 required validation property is false: %s", key)
		}
	}
	if event176NonOverlapString(t, m, "workflow_path") != event181V2WorkflowPath || event176NonOverlapString(t, m, "registry_path") != registryPath ||
		event176NonOverlapString(t, m, "registry_test_path") != registryTestPath || event176NonOverlapString(t, m, "allocation_test_path") != event181V2TestPath ||
		event176NonOverlapString(t, m, "governance_document_path") != event181V2GovernancePath {
		t.Fatal("Event181 V2 path binding drifted")
	}
	allocationBindingRef := "HEAD"
	receiptIntroductionsForBinding := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event181V2ReceiptPath))
	if len(receiptIntroductionsForBinding) > 1 {
		t.Fatalf("Event181 V2 receipt introductions: %v", receiptIntroductionsForBinding)
	}
	if len(receiptIntroductionsForBinding) == 1 {
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptIntroductionsForBinding[0]))
		if len(parents) != 2 {
			t.Fatal("Event181 V2 receipt must have exactly one parent")
		}
		allocationBindingRef = parents[1]
	}
	bound := event176NonOverlapMap(t, m, "bound_file_sha256")
	wantBound := []string{event181V2WorkflowPath, event181V2LatestPredecessorPath, registryPath, event181V2GovernancePath, event181V2TestPath, registryTestPath}
	event176NonOverlapKeys(t, bound, wantBound)
	for _, p := range wantBound {
		want := event176NonOverlapString(t, bound, p)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, allocationBindingRef, p)) != want {
			t.Fatalf("Event181 V2 contract byte binding mismatch: %s", p)
		}
	}
	rb := event176NonOverlapMap(t, m, "receipt_binding")
	if event176NonOverlapString(t, rb, "receipt_path") != event181V2ReceiptPath || event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") || !event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_pre_receipt_head") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") || event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("Event181 V2 receipt binding drifted")
	}
	assertStrictRepairClosed(t, strictRepairMap(m, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(m, "public_release_boundary"))

	var registry projectEventRegistry
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &registry)
	if len(registry.ActiveAllocations) != 9 || registry.NextUnallocatedEvent != 182 || registry.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event181 V2 canonical registry allocation state drifted")
	}
	a := registry.ActiveAllocations[8]
	if a.TrackID != event181V2TrackID || a.FirstEvent != 181 || a.LastEvent != 181 {
		t.Fatal("Event181 V2 canonical registry allocation identity drifted")
	}

	predIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event181V2LatestPredecessorPath))
	if len(predIntroductions) != 1 {
		t.Fatalf("Event180 successor-binding V4 predecessor receipt introduction is not unique: %v", predIntroductions)
	}
	workflowIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event181V2WorkflowPath))
	if len(workflowIntroductions) != 1 {
		t.Fatalf("Event181 V2 routing workflow introduction is not unique: %v", workflowIntroductions)
	}
	routingCommit := workflowIntroductions[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routingCommit))
	if len(routingParents) != 2 || routingParents[1] != predIntroductions[0] {
		t.Fatal("Event181 V2 routing is not a direct child of the accepted Event180 Phase F-to-G V2 receipt")
	}
	routingDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predIntroductions[0], routingCommit))
	if len(routingDelta) != 1 || routingDelta[0] != event181V2WorkflowPath {
		t.Fatalf("Event181 V2 routing is not workflow-only: %v", routingDelta)
	}

	bindingRef := allocationBindingRef
	receiptIntroductions := receiptIntroductionsForBinding
	if len(receiptIntroductions) > 1 {
		t.Fatalf("Event181 V2 receipt introductions: %v", receiptIntroductions)
	}
	if len(receiptIntroductions) == 1 {
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptIntroductions[0]))
		if len(parents) != 2 {
			t.Fatal("Event181 V2 receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptIntroductions[0])); len(delta) != 1 || delta[0] != event181V2ReceiptPath {
			t.Fatalf("Event181 V2 receipt is not receipt-only: %v", delta)
		}
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", routingCommit, bindingRef)
	wantDelta := []string{event181V2ContractPath, registryPath, event181V2GovernancePath, registryTestPath, event181V2TestPath}
	delta := nonEmptyLines(gitOutput(t, root, "diff", "--name-only", routingCommit+".."+bindingRef))
	if len(delta) != len(wantDelta) {
		t.Fatalf("Event181 V2 implementation delta cardinality drifted: %v", delta)
	}
	for _, p := range wantDelta {
		if !contains(delta, p) {
			t.Fatalf("Event181 V2 implementation delta missing %s", p)
		}
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event181V2ReceiptPath)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	r := event181V2StrictObject(t, receiptRaw, event181V2ReceiptKeys)
	if event176NonOverlapString(t, r, "schema_version") != "modops.event181-visual-lighting-qa-harness-allocation-governance-validation-receipt.v2" ||
		event176NonOverlapInt(t, r, "event") != 181 || event176NonOverlapInt(t, r, "parent_event") != 180 || event176NonOverlapString(t, r, "scope") != event181V2Scope ||
		!event176NonOverlapBool(t, r, "development_only") ||
		event176NonOverlapString(t, r, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !event176NonOverlapBool(t, r, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, r, "implementation_validation_completed_before_receipt_creation") || event176NonOverlapBool(t, r, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, r, "receipt_containing_head_requires_independent_revalidation") ||
		event176NonOverlapString(t, r, "predecessor_receipt_sha256") != event181V2PredecessorSHA256 {
		t.Fatal("Event181 V2 receipt identity or sequencing drifted")
	}
	files := event176NonOverlapMap(t, r, "implementation_file_sha256")
	wantFiles := []string{event181V2WorkflowPath, event181V2LatestPredecessorPath, registryPath, event181V2GovernancePath, registryTestPath, event181V2TestPath, event181V2ContractPath}
	event176NonOverlapKeys(t, files, wantFiles)
	for _, p := range wantFiles {
		want := event176NonOverlapString(t, files, p)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, bindingRef, p)) != want {
			t.Fatalf("Event181 V2 receipt byte binding mismatch: %s", p)
		}
	}
	lanes := event176NonOverlapMap(t, r, "validation_lanes")
	if err := strictRepairExactKeys(lanes, event181V2LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, k := range []string{
		"canonical_formatting", "duplicate_key_rejection", "exact_contract_top_level_fields", "exact_head_checkout",
		"exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
		"full_repository_regression_without_receipt_test_skips", "go_mod_verify", "go_vet", "governance_registry_drift_regression",
		"legacy_3000_5000_scale_continuity", "read_only_hardware_validation", "reproducible_windows_runtime_identity",
		"scheme_b_isolation", "self_hosted_codeql_sarif", "source_of_truth_strict_governance_receipt_continuity",
		"strict_unknown_field_rejection", "utf16_secret_scan", "utf8_secret_scan",
	} {
		if event176NonOverlapString(t, lanes, k) != "PASS" {
			t.Fatalf("Event181 V2 receipt lane %s is not PASS", k)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_f_runtime_evidence") != "RUNTIME_UNKNOWN" || event176NonOverlapString(t, lanes, "phase_g_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_g_model_scope") != "SYNTHETIC_ISOLATED_ONLY" || event176NonOverlapBool(t, lanes, "runtime_launch_capture_config_driver_shader_input_write_or_termination_authority_granted") ||
		event176NonOverlapBool(t, lanes, "game_or_mo2_access_authorized") || event176NonOverlapBool(t, lanes, "operational_capacity_consumption_authorized") ||
		event176NonOverlapBool(t, lanes, "event182_authorized") {
		t.Fatal("Event181 V2 receipt widens runtime evidence or authority")
	}
	if event176NonOverlapString(t, lanes, "windows_race") == "DEFERRED_NO_GCC" &&
		(event176NonOverlapBool(t, lanes, "windows_race_tests_executed") || event176NonOverlapBool(t, lanes, "windows_race_pass_claimed")) {
		t.Fatal("Event181 V2 deferred race lane overclaims execution")
	}
	assertStrictRepairClosed(t, strictRepairMap(r, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(r, "public_release_boundary"))
}

func TestEvent181VisualLightingQAHarnessAllocationV2RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event181V2ContractPath)

	duplicate := []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1))
	if _, err := strictRepairObject(duplicate, event181V2ContractKeys); err == nil {
		t.Fatal("Event181 V2 accepted a duplicate JSON key")
	}

	unknownTop := []byte(strings.Replace(string(raw), `"workflow_path":`, `"unknown_top_level":false,"workflow_path":`, 1))
	if _, err := strictRepairObject(unknownTop, event181V2ContractKeys); err == nil {
		t.Fatal("Event181 V2 accepted an unknown top-level field")
	}

	unknownSafety := []byte(strings.Replace(string(raw), `"source_promotion_authorized":`, `"unknown_authority":false,"source_promotion_authorized":`, 1))
	parsed, err := strictRepairObject(unknownSafety, event181V2ContractKeys)
	if err == nil && strictRepairExactKeys(strictRepairMap(parsed, "safety_boundary"), strictRepairAuthorityKeys) == nil {
		t.Fatal("Event181 V2 accepted an unknown safety-boundary field")
	}
}

func event181V2StrictObject(t *testing.T, raw []byte, keys []string) map[string]any {
	t.Helper()
	_, err := strictRepairObject(raw, keys)
	if err != nil {
		t.Fatal(err)
	}
	return event176NonOverlapObject(t, raw)
}
