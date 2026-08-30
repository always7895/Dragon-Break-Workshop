package projectgovernance

import (
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	event180PhaseGNonOverlapV3ContractPath  = "config/event180-phase-f-to-phase-g-non-overlap-determination-v3-contract.json"
	event180PhaseGNonOverlapV3ReceiptPath   = "config/event180-phase-f-to-phase-g-non-overlap-determination-v3-validation-receipt.json"
	event180PhaseGWorkflowV3Path            = ".github/workflows/pr-event180-phase-f-to-phase-g-non-overlap-determination-v3-self-hosted-validation.yml"
	event180PhaseGTestV3Path                = "internal/projectgovernance/event180_phase_f_to_phase_g_non_overlap_determination_v3_test.go"
	event180PhaseGPredecessorReceiptPathV3  = "config/event180-action-animation-scenario-runner-model-v1-validation-receipt.json"
	event180PhaseGPredecessorContractPathV3 = "config/event180-action-animation-scenario-runner-model-v1-contract.json"
	event180PhaseGPredecessorWorkflowPathV3 = ".github/workflows/pr-event180-phase-f-scenario-runner-model-v1-self-hosted-validation.yml"
	event180PhaseGAllocationReceiptPathV3   = "config/event180-action-animation-scenario-runner-allocation-governance-v1-validation-receipt.json"
)

func TestEvent180PhaseFToPhaseGNonOverlapDeterminationV3ContractAndTopology(t *testing.T) {
	root := repositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event180PhaseGNonOverlapV3ContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)

	if event176NonOverlapString(t, m, "schema_version") != "modops.event180-phase-f-to-phase-g-non-overlap-determination-contract.v3" ||
		event176NonOverlapInt(t, m, "event") != 180 ||
		event176NonOverlapInt(t, m, "successor_event") != 181 ||
		event176NonOverlapString(t, m, "scope") != "DEVELOPMENT_ONLY_EVENT180_PHASE_F_TO_PHASE_G_NON_OVERLAP_DETERMINATION_V3" ||
		!event176NonOverlapBool(t, m, "development_only") ||
		!event176NonOverlapBool(t, m, "determination_only") {
		t.Fatal("Phase F to G V3 determination identity is invalid")
	}

	if event176NonOverlapString(t, m, "predecessor_receipt_path") != event180PhaseGPredecessorReceiptPathV3 ||
		event176NonOverlapString(t, m, "predecessor_receipt_sha256") != "69A73B96DB59675CE99E2305E7B6F8DFD7AC928521AB573B26895545BED30544" ||
		event176NonOverlapString(t, m, "predecessor_implementation_contract_path") != event180PhaseGPredecessorContractPathV3 ||
		event176NonOverlapString(t, m, "predecessor_implementation_contract_sha256") != "3C0081F5AA997530B7121FA0BB09C70828D283B6B106249CFDA0EDDC96CD35AE" {
		t.Fatal("Event180 Phase F model predecessor binding is invalid")
	}
	for p, k := range map[string]string{
		event180PhaseGPredecessorReceiptPathV3:  "predecessor_receipt_sha256",
		event180PhaseGPredecessorContractPathV3: "predecessor_implementation_contract_sha256",
	} {
		want := event176NonOverlapString(t, m, k)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176CapabilityReadFile(t, root, p)) != want {
			t.Fatalf("Event180 Phase F predecessor bytes drifted: %s", p)
		}
	}

	if event176NonOverlapString(t, m, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		!event176NonOverlapBool(t, m, "phase_b_real_local_capability_evidence_required_before_runtime_qualification") ||
		!event176NonOverlapBool(t, m, "phase_b_missing_evidence_may_not_be_promoted_by_static_evidence") ||
		event176NonOverlapString(t, m, "phase_f_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_f_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		!event176NonOverlapBool(t, m, "phase_f_runtime_evidence_may_not_be_promoted_by_static_evidence") {
		t.Fatal("missing Phase B/F evidence is being substituted")
	}

	if event176NonOverlapString(t, m, "phase_g_scope") != "VISUAL_AND_LIGHTING_CONFIGURATION_QA_HARNESS_PLAN_AND_SYNTHETIC_MODEL_ONLY" ||
		!event176NonOverlapBool(t, m, "phase_g_model_only") ||
		!event176NonOverlapBool(t, m, "phase_g_synthetic_or_isolated_fixtures_only") ||
		event176NonOverlapBool(t, m, "phase_g_consumes_real_runtime_evidence") ||
		!event176NonOverlapBool(t, m, "phase_g_can_proceed_to_model_only_allocation_without_runtime_authorization") ||
		event176NonOverlapString(t, m, "phase_g_runtime_evidence_default") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_g_missing_runtime_authorization_outcome") != "EXTERNAL_AUTHORIZATION_REQUIRED" ||
		event176NonOverlapBool(t, m, "phase_g_runtime_launch_authorized") ||
		event176NonOverlapBool(t, m, "phase_g_game_or_mo2_execution_authorized") ||
		event176NonOverlapBool(t, m, "phase_g_config_or_driver_write_authorized") ||
		event176NonOverlapBool(t, m, "phase_g_shader_or_postprocess_injection_authorized") ||
		event176NonOverlapBool(t, m, "phase_g_runtime_capture_authorized") ||
		event176NonOverlapBool(t, m, "phase_g_runtime_input_authorized") {
		t.Fatal("Phase G model-only boundary is invalid")
	}

	wantSemantics := []string{
		"exact_renderer_shader_weather_lighting_postprocess_and_pbr_identity_binding",
		"exact_display_resolution_refresh_hdr_dpi_ui_scale_and_window_context_binding",
		"deterministic_reference_scene_weather_time_of_day_interior_exterior_and_camera_fixture_catalog",
		"synthetic_or_isolated_fixture_only_until_runtime_authorization",
		"visual_reference_expectations_bound_to_configuration_bytes_and_asset_identity",
		"pbr_material_normal_parallax_reflection_shadow_and_light_consistency_qa_model",
		"seam_z_fighting_flicker_missing_texture_overbright_underbright_and_color_shift_classification",
		"bounded_frame_time_vram_draw_call_and_shader_compilation_budget_model",
		"privacy_redacted_capture_evidence_plan_without_runtime_capture_authority",
		"configuration_readback_and_before_after_byte_binding_plan_without_write_authority",
		"protected_profile_real_save_driver_state_and_formal_profile_no_drift",
		"deterministic_qa_receipt_plan_and_replay_idempotency",
		"multiple_independent_runtime_visual_and_performance_signals_required_when_separately_authorized",
		"fail_closed_unknown_or_context_drift_state",
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "phase_g_required_semantics"), wantSemantics) {
		t.Fatal("Phase G required semantics drifted")
	}
	wantProhibited := []string{
		"GAME_LAUNCH", "MO2_LAUNCH", "SKSE_LAUNCH", "RUNTIME_SCREENSHOT_OR_VIDEO_CAPTURE", "RUNTIME_LOG_OR_GPU_TRACE_CAPTURE",
		"INI_JSON_TOML_XML_OR_MCM_CONFIG_WRITE", "GRAPHICS_DRIVER_OR_DISPLAY_STATE_WRITE", "SHADER_OR_POSTPROCESS_INJECTION",
		"KEYBOARD_MOUSE_OR_CONTROLLER_INPUT_INJECTION", "SAVE_OR_COSAVE_WRITE", "PROCESS_TERMINATION", "CLOUD_INTERACTION",
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "phase_g_prohibited_actions"), wantProhibited) {
		t.Fatal("Phase G prohibited-action set drifted")
	}

	for _, key := range []string{
		"predecessor_receipt_topology_required",
		"direct_implementation_child_of_routing_required",
		"receipt_only_child_required",
		"workflow_tree_equality_required",
		"historical_predecessor_receipt_bytes_immutable_required",
		"historical_predecessor_actions_chronology_required",
	} {
		if !event176NonOverlapBool(t, m, key) {
			t.Fatalf("strict topology control is disabled: %s", key)
		}
	}
	if !event176NonOverlapBool(t, m, "event181_allocation_allowed_after_independent_revalidation") ||
		!event176NonOverlapBool(t, m, "event181_allocation_must_remain_model_only") ||
		event176NonOverlapBool(t, m, "event181_may_claim_runtime_authorization_or_runtime_evidence") ||
		event176NonOverlapString(t, m, "workflow_path") != event180PhaseGWorkflowV3Path {
		t.Fatal("Event181 sequencing or workflow binding is widened")
	}

	bound := event176NonOverlapMap(t, m, "bound_file_sha256")
	event176NonOverlapKeys(t, bound, []string{event180PhaseGTestV3Path})
	wantTest := event176NonOverlapString(t, bound, event180PhaseGTestV3Path)
	if !event176CapabilityValidSHA256(wantTest) || event176CapabilitySHA256(event176CapabilityReadFile(t, root, event180PhaseGTestV3Path)) != wantTest {
		t.Fatal("V3 governance-test byte binding mismatch")
	}
	rb := event176NonOverlapMap(t, m, "receipt_binding")
	if event176NonOverlapString(t, rb, "receipt_path") != event180PhaseGNonOverlapV3ReceiptPath ||
		event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") ||
		!event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_receipt_parent") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") ||
		event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("V3 receipt binding policy is invalid")
	}
	event176NonOverlapAssertBoundaries(t, m)

	phaseFReceiptIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180PhaseGPredecessorReceiptPathV3))
	if len(phaseFReceiptIntroductions) != 1 {
		t.Fatalf("Phase F model receipt introductions: %v", phaseFReceiptIntroductions)
	}
	phaseFReceiptCommit := phaseFReceiptIntroductions[0]
	phaseFReceiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", phaseFReceiptCommit))
	if len(phaseFReceiptParents) != 2 {
		t.Fatal("Phase F model receipt must have exactly one parent")
	}
	phaseFImplementation := phaseFReceiptParents[1]
	phaseFWorkflowIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180PhaseGPredecessorWorkflowPathV3))
	if len(phaseFWorkflowIntroductions) != 1 {
		t.Fatalf("Phase F workflow introductions: %v", phaseFWorkflowIntroductions)
	}
	phaseFRouting := phaseFWorkflowIntroductions[0]
	phaseFImplementationParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", phaseFImplementation))
	if len(phaseFImplementationParents) != 2 || phaseFImplementationParents[1] != phaseFRouting {
		t.Fatal("Phase F implementation is not a direct routing child")
	}
	phaseFAllocationIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180PhaseGAllocationReceiptPathV3))
	if len(phaseFAllocationIntroductions) != 1 {
		t.Fatalf("Phase F allocation receipt introductions: %v", phaseFAllocationIntroductions)
	}
	phaseFRoutingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", phaseFRouting))
	if len(phaseFRoutingParents) != 2 || phaseFRoutingParents[1] != phaseFAllocationIntroductions[0] {
		t.Fatal("Phase F routing is not a direct allocation-receipt child")
	}
	phaseFReceiptDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", phaseFImplementation, phaseFReceiptCommit))
	if len(phaseFReceiptDelta) != 1 || phaseFReceiptDelta[0] != event180PhaseGPredecessorReceiptPathV3 {
		t.Fatalf("Phase F model receipt is not receipt-only: %v", phaseFReceiptDelta)
	}
	phaseFWorkflowTree := gitOutput(t, root, "rev-parse", phaseFRouting+":.github/workflows")
	if gitOutput(t, root, "rev-parse", phaseFImplementation+":.github/workflows") != phaseFWorkflowTree ||
		gitOutput(t, root, "rev-parse", phaseFReceiptCommit+":.github/workflows") != phaseFWorkflowTree {
		t.Fatal("Phase F workflow tree drifted")
	}
	if gitOutput(t, root, "rev-parse", phaseFReceiptCommit+":"+event180PhaseGPredecessorReceiptPathV3) !=
		gitOutput(t, root, "rev-parse", "HEAD:"+event180PhaseGPredecessorReceiptPathV3) {
		t.Fatal("Phase F receipt bytes changed on descendant")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", phaseFReceiptCommit, "HEAD")

	v3WorkflowIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180PhaseGWorkflowV3Path))
	if len(v3WorkflowIntroductions) != 1 {
		t.Fatalf("V3 workflow introductions: %v", v3WorkflowIntroductions)
	}
	v3Routing := v3WorkflowIntroductions[0]
	v3RoutingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", v3Routing))
	if len(v3RoutingParents) != 2 || v3RoutingParents[1] != phaseFReceiptCommit {
		t.Fatal("V3 routing is not a direct Phase F receipt child")
	}
	v3RoutingDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", phaseFReceiptCommit, v3Routing))
	if len(v3RoutingDelta) != 1 || v3RoutingDelta[0] != event180PhaseGWorkflowV3Path {
		t.Fatalf("V3 routing is not workflow-only: %v", v3RoutingDelta)
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event180PhaseGNonOverlapV3ReceiptPath)))
	receiptPresent := err == nil
	if err != nil && !os.IsNotExist(err) {
		t.Fatal(err)
	}
	implementation := gitOutput(t, root, "rev-parse", "HEAD")
	var receiptCommit string
	if receiptPresent {
		receiptIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180PhaseGNonOverlapV3ReceiptPath))
		if len(receiptIntroductions) != 1 {
			t.Fatalf("V3 receipt introductions: %v", receiptIntroductions)
		}
		receiptCommit = receiptIntroductions[0]
		receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
		if len(receiptParents) != 2 {
			t.Fatal("V3 receipt must have exactly one parent")
		}
		implementation = receiptParents[1]
		changed := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementation, receiptCommit))
		if len(changed) != 1 || changed[0] != event180PhaseGNonOverlapV3ReceiptPath {
			t.Fatalf("V3 receipt is not receipt-only: %v", changed)
		}
		gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")
		if gitOutput(t, root, "rev-parse", receiptCommit+":"+event180PhaseGNonOverlapV3ReceiptPath) !=
			gitOutput(t, root, "rev-parse", "HEAD:"+event180PhaseGNonOverlapV3ReceiptPath) {
			t.Fatal("V3 receipt bytes changed after introduction")
		}
	}
	implementationParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", implementation))
	if len(implementationParents) != 2 || implementationParents[1] != v3Routing {
		t.Fatal("V3 implementation is not exactly one direct routing child")
	}
	implementationDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", v3Routing, implementation))
	sort.Strings(implementationDelta)
	wantImplementationDelta := []string{event180PhaseGNonOverlapV3ContractPath, event180PhaseGTestV3Path}
	sort.Strings(wantImplementationDelta)
	if !reflect.DeepEqual(implementationDelta, wantImplementationDelta) {
		t.Fatalf("V3 implementation delta = %v, want %v", implementationDelta, wantImplementationDelta)
	}
	v3WorkflowTree := gitOutput(t, root, "rev-parse", v3Routing+":.github/workflows")
	if gitOutput(t, root, "rev-parse", implementation+":.github/workflows") != v3WorkflowTree {
		t.Fatal("V3 implementation workflow tree drifted")
	}
	if receiptPresent && gitOutput(t, root, "rev-parse", receiptCommit+":.github/workflows") != v3WorkflowTree {
		t.Fatal("V3 receipt workflow tree drifted")
	}

	if !receiptPresent {
		return
	}
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt := event176NonOverlapObject(t, receiptRaw)
	if event176NonOverlapString(t, receipt, "schema_version") != "modops.event180-phase-f-to-phase-g-non-overlap-determination-validation-receipt.v3" ||
		event176NonOverlapInt(t, receipt, "event") != 180 ||
		event176NonOverlapInt(t, receipt, "successor_event") != 181 ||
		event176NonOverlapString(t, receipt, "status") != "VALIDATED_DETERMINATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, receipt, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, receipt, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, receipt, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("V3 receipt identity is invalid")
	}
	files := event176NonOverlapMap(t, receipt, "implementation_file_sha256")
	wantFiles := []string{
		event180PhaseGWorkflowV3Path,
		event180PhaseGPredecessorContractPathV3,
		event180PhaseGPredecessorReceiptPathV3,
		event180PhaseGNonOverlapV3ContractPath,
		event180PhaseGTestV3Path,
	}
	event176NonOverlapKeys(t, files, wantFiles)
	if _, selfBound := files[event180PhaseGNonOverlapV3ReceiptPath]; selfBound {
		t.Fatal("V3 receipt may not bind itself")
	}
	for _, p := range wantFiles {
		want := event176NonOverlapString(t, files, p)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, implementation, p)) != want {
			t.Fatalf("V3 receipt parent binding mismatch: %s", p)
		}
	}
	lanes := event176NonOverlapMap(t, receipt, "validation_lanes")
	for _, k := range []string{
		"exact_head_checkout", "scheme_b_isolation", "predecessor_topology", "predecessor_actions_chronology",
		"direct_implementation_topology", "canonical_formatting", "go_mod_verify",
		"full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan",
		"phase_f_to_phase_g_non_overlap_determination_v3", "legacy_3000_5000_scale_continuity", "go_vet",
		"reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif",
	} {
		if event176NonOverlapString(t, lanes, k) != "PASS" {
			t.Fatalf("V3 receipt lane %s is not PASS", k)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_f_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_g_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_g_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_input_capture_write_or_launch_authority_granted") {
		t.Fatal("V3 receipt widens runtime evidence or authority")
	}
	race := event176NonOverlapString(t, lanes, "windows_race")
	executed := event176NonOverlapBool(t, lanes, "windows_race_tests_executed")
	claimed := event176NonOverlapBool(t, lanes, "windows_race_pass_claimed")
	if (race == "DEFERRED_NO_GCC" && (executed || claimed)) ||
		(race == "PASS" && (!executed || !claimed)) ||
		(race != "DEFERRED_NO_GCC" && race != "PASS") {
		t.Fatal("V3 Windows race classification is untruthful")
	}
	if !event176NonOverlapBool(t, receipt, "event181_allocation_allowed_after_independent_revalidation") ||
		!event176NonOverlapBool(t, receipt, "event181_allocation_must_remain_model_only") ||
		event176NonOverlapBool(t, receipt, "event181_may_claim_runtime_authorization_or_runtime_evidence") {
		t.Fatal("V3 receipt widens Event181 sequencing")
	}
	event176NonOverlapAssertBoundaries(t, receipt)
}
