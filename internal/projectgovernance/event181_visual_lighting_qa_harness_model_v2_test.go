package projectgovernance

import (
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	event181PhaseGModelContractPath       = "config/event181-visual-lighting-qa-harness-model-v2-contract.json"
	event181PhaseGModelReceiptPath        = "config/event181-visual-lighting-qa-harness-model-v2-validation-receipt.json"
	event181PhaseGModelWorkflowPath       = ".github/workflows/pr-event181-visual-lighting-qa-harness-model-source-truth-v2-self-hosted-validation.yml"
	event181PhaseGModelSourcePath         = "internal/visuallightingqaharness/model.go"
	event181PhaseGModelUnitTestPath       = "internal/visuallightingqaharness/model_test.go"
	event181PhaseGModelGovTestPath        = "internal/projectgovernance/event181_visual_lighting_qa_harness_model_v2_test.go"
	event181PhaseGModelScope              = "DEVELOPMENT_ONLY_EVENT181_VISUAL_LIGHTING_QA_HARNESS_MODEL_SOURCE_TRUTH_V2"
	event181PhaseGModelPredReceiptPath    = "config/event181-post-allocation-source-of-truth-governance-sync-v4-validation-receipt.json"
	event181PhaseGModelPredReceiptSHA256  = "C738047DB9975AF9C508361640976973520BF7D805BB324B426C184E2EF73FA0"
	event181PhaseGAllocationReceiptPath   = "config/event181-visual-lighting-qa-harness-allocation-governance-v2-validation-receipt.json"
	event181PhaseGAllocationReceiptSHA256 = "3CAB837CE7F05877FA9CFC535F43F72FE3DF219E2553069FDC317AC8F112E2A8"
)

var event181PhaseGModelContractKeys = []string{
	"allocation_receipt_path", "allocation_receipt_sha256", "automatic_mod_deletion_authorized",
	"bound_file_sha256", "canonical_input_order_required", "capture_authority_granted", "cloud_interaction_authorized",
	"config_or_driver_write_authorized", "consumes_event_identity", "development_only",
	"direct_implementation_child_of_routing_required", "duplicate_key_rejection_required", "event", "event182_authorized",
	"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required", "exact_safety_boundary_required",
	"exact_validation_lanes_required", "execution_authority_granted", "filesystem_mutation_authorized",
	"formal_profile_write_authorized", "full_repository_regression_required", "game_or_mo2_access_authorized",
	"game_or_mo2_execution_authorized", "go_mod_verify_required", "go_vet_required", "governance_test_path",
	"installation_authorized", "loot_or_load_order_apply_authorized", "model_only", "mod_activation_authorized",
	"mutation_authority_granted", "operational_capacity_consumption_authorized", "parent_event",
	"phase_b_real_local_capability_evidence_status", "phase_b_runtime_evidence_substitution_allowed",
	"phase_e_runtime_evidence_status", "phase_f_runtime_evidence_status", "phase_g_model_scope",
	"phase_g_runtime_evidence_status", "planning_only", "predecessor_governance_receipt_path",
	"predecessor_governance_receipt_sha256", "process_termination_authorized", "production_merge_authorized",
	"production_scope_included", "public_release_authorized", "public_release_boundary",
	"read_only_hardware_validation_required", "receipt_binding", "receipt_only_child_required",
	"reproducible_windows_runtime_identity_required", "required_component_roles", "required_model_controls",
	"required_package", "required_profile_classes", "required_scene_classes", "runtime_capture_authorized",
	"runtime_execution_authorized", "runtime_input_authorized", "safety_boundary", "save_or_cosave_write_authorized",
	"schema_version", "scope", "self_hosted_codeql_sarif_required", "shader_or_cache_cleanup_authorized",
	"shader_or_postprocess_injection_authorized", "skse_launch_authorized", "source_path",
	"source_promotion_authorized", "static_or_synthetic_evidence_may_substitute_runtime_evidence",
	"strict_unknown_field_rejection_required", "unit_test_path", "utf16_secret_scan_required",
	"utf8_secret_scan_required", "workflow_path", "workflow_tree_equality_required",
}

var event181PhaseGModelReceiptKeys = []string{
	"allocation_receipt_sha256", "capture_authority_granted", "consumes_event_identity", "development_only", "event",
	"event182_authorized", "execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "model_only", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized", "parent_event",
	"predecessor_governance_receipt_sha256", "public_release_boundary", "receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation", "safety_boundary", "schema_version", "scope", "status",
	"validation_lanes",
}

var event181PhaseGModelLaneKeys = []string{
	"canonical_formatting", "duplicate_key_rejection", "event182_authorized", "exact_contract_top_level_fields",
	"exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized", "go_mod_verify", "go_vet",
	"legacy_3000_5000_scale_continuity", "operational_capacity_consumption_authorized",
	"phase_b_real_local_capability_evidence", "phase_e_runtime_evidence", "phase_f_runtime_evidence",
	"phase_g_model_scope", "phase_g_runtime_evidence", "phase_g_visual_lighting_qa_harness_model_v2",
	"predecessor_actions_chronology", "predecessor_receipt_continuity", "read_only_hardware_validation",
	"reproducible_windows_runtime_identity", "runtime_execution_capture_or_mutation_authority_granted",
	"scheme_b_isolation", "self_hosted_codeql_sarif", "strict_unknown_field_rejection", "utf16_secret_scan",
	"utf8_secret_scan", "windows_race", "windows_race_pass_claimed", "windows_race_tests_executed",
}

var event181PhaseGModelControls = []string{
	"EXACT_PHASE_F_PLAN_BYTE_AND_SEAL_BINDING", "COMPLETE_RENDER_STACK_IDENTITY_BINDING",
	"EXACT_DISPLAY_CONTEXT_BINDING", "DETERMINISTIC_REFERENCE_SCENE_FIXTURE_CATALOG",
	"SHADER_WARMUP_SEPARATE_FROM_STEADY_STATE", "BOUNDED_PERFORMANCE_BUDGET_MODEL",
	"COMPATIBILITY_MUTUAL_EXCLUSION_GRAPH", "VISUAL_ANOMALY_CLASSIFICATION",
	"PRIVACY_REDACTED_CAPTURE_EVIDENCE_PLAN", "CONFIGURATION_READBACK_AND_BEFORE_AFTER_BYTE_BINDING",
	"PROTECTED_PROFILE_SAVE_DRIVER_AND_FORMAL_PROFILE_NO_DRIFT", "DETERMINISTIC_REPLAY",
	"MULTIPLE_INDEPENDENT_RUNTIME_SIGNALS", "AUTOMATIC_AESTHETIC_PASS_FORBIDDEN",
	"UNKNOWN_CONTEXT_LOW_CONFIDENCE_OR_PRIVACY_RISK_FAILS_CLOSED", "STRICT_PLAN_JSON_DECODE",
	"SEPARATE_RUNTIME_GATE",
}

func TestEvent181VisualLightingQAHarnessModelV2ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event181PhaseGModelContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event181PhaseGModelV2StrictObject(t, raw, event181PhaseGModelContractKeys)

	if event176NonOverlapString(t, m, "schema_version") != "modops.event181-visual-lighting-qa-harness-model-contract.v2" ||
		event176NonOverlapInt(t, m, "event") != 181 || event176NonOverlapInt(t, m, "parent_event") != 180 ||
		event176NonOverlapString(t, m, "scope") != event181PhaseGModelScope || !event176NonOverlapBool(t, m, "development_only") ||
		!event176NonOverlapBool(t, m, "planning_only") || !event176NonOverlapBool(t, m, "model_only") ||
		event176NonOverlapBool(t, m, "production_scope_included") || event176NonOverlapBool(t, m, "consumes_event_identity") {
		t.Fatal("Event181 Phase G model V2 identity or development boundary drifted")
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted",
		"capture_authority_granted", "mutation_authority_granted", "runtime_execution_authorized",
		"game_or_mo2_execution_authorized", "skse_launch_authorized", "runtime_input_authorized",
		"runtime_capture_authorized", "config_or_driver_write_authorized", "shader_or_postprocess_injection_authorized",
		"save_or_cosave_write_authorized", "filesystem_mutation_authorized", "process_termination_authorized",
		"shader_or_cache_cleanup_authorized", "cloud_interaction_authorized", "formal_profile_write_authorized",
		"installation_authorized", "mod_activation_authorized", "automatic_mod_deletion_authorized",
		"loot_or_load_order_apply_authorized", "source_promotion_authorized", "production_merge_authorized",
		"public_release_authorized", "event182_authorized", "phase_b_runtime_evidence_substitution_allowed",
		"static_or_synthetic_evidence_may_substitute_runtime_evidence",
	} {
		if event176NonOverlapBool(t, m, key) {
			t.Fatalf("Event181 Phase G model V2 widened authority or evidence: %s", key)
		}
	}
	if event176NonOverlapString(t, m, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, m, "phase_e_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_f_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_g_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_g_model_scope") != "SYNTHETIC_ISOLATED_ONLY" {
		t.Fatal("Event181 Phase G model V2 evidence boundary drifted")
	}
	for _, key := range []string{
		"canonical_input_order_required", "direct_implementation_child_of_routing_required", "duplicate_key_rejection_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required", "exact_safety_boundary_required",
		"exact_validation_lanes_required", "full_repository_regression_required", "go_mod_verify_required", "go_vet_required",
		"read_only_hardware_validation_required", "receipt_only_child_required",
		"reproducible_windows_runtime_identity_required", "self_hosted_codeql_sarif_required",
		"strict_unknown_field_rejection_required", "utf16_secret_scan_required", "utf8_secret_scan_required",
		"workflow_tree_equality_required",
	} {
		if !event176NonOverlapBool(t, m, key) {
			t.Fatalf("Event181 Phase G model V2 invariant disabled: %s", key)
		}
	}
	if event176NonOverlapString(t, m, "predecessor_governance_receipt_path") != event181PhaseGModelPredReceiptPath ||
		event176NonOverlapString(t, m, "predecessor_governance_receipt_sha256") != event181PhaseGModelPredReceiptSHA256 ||
		event176NonOverlapString(t, m, "allocation_receipt_path") != event181PhaseGAllocationReceiptPath ||
		event176NonOverlapString(t, m, "allocation_receipt_sha256") != event181PhaseGAllocationReceiptSHA256 {
		t.Fatal("Event181 Phase G model V2 predecessor binding drifted")
	}
	if event176CapabilitySHA256(event176CapabilityReadFile(t, root, event181PhaseGModelPredReceiptPath)) != event181PhaseGModelPredReceiptSHA256 ||
		event176CapabilitySHA256(event176CapabilityReadFile(t, root, event181PhaseGAllocationReceiptPath)) != event181PhaseGAllocationReceiptSHA256 {
		t.Fatal("Event181 Phase G model V2 predecessor receipt bytes drifted")
	}
	if event176NonOverlapString(t, m, "workflow_path") != event181PhaseGModelWorkflowPath ||
		event176NonOverlapString(t, m, "required_package") != "./internal/visuallightingqaharness" ||
		event176NonOverlapString(t, m, "source_path") != event181PhaseGModelSourcePath ||
		event176NonOverlapString(t, m, "unit_test_path") != event181PhaseGModelUnitTestPath ||
		event176NonOverlapString(t, m, "governance_test_path") != event181PhaseGModelGovTestPath {
		t.Fatal("Event181 Phase G model V2 path binding drifted")
	}
	wantRoles := []string{"RENDERER", "SHADER", "WEATHER", "LIGHTING", "POSTPROCESS", "PBR", "UPSCALER", "SHADOW", "VOLUMETRIC", "GRASS", "LOD", "FRAME_GENERATION", "COLOR_PROFILE", "DRIVER_OVERRIDE"}
	wantScenes := []string{"INTERIOR_STATIC", "EXTERIOR_DAY", "EXTERIOR_NIGHT", "WEATHER_STRESS"}
	wantProfiles := []string{"STABILITY", "BALANCED", "QUALITY", "PERFORMANCE"}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "required_component_roles"), wantRoles) ||
		!reflect.DeepEqual(event176NonOverlapStrings(t, m, "required_scene_classes"), wantScenes) ||
		!reflect.DeepEqual(event176NonOverlapStrings(t, m, "required_profile_classes"), wantProfiles) ||
		!reflect.DeepEqual(event176NonOverlapStrings(t, m, "required_model_controls"), event181PhaseGModelControls) {
		t.Fatal("Event181 Phase G model V2 semantic matrix drifted")
	}
	assertStrictRepairClosed(t, strictRepairMap(m, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(m, "public_release_boundary"))

	rb := strictRepairMap(m, "receipt_binding")
	if err := strictRepairExactKeys(rb, []string{
		"algorithm", "commit_or_workflow_ids_persisted_in_receipt", "implementation_bytes_bound_to_receipt_parent",
		"independent_receipt_head_revalidation_required", "receipt_may_not_bind_itself", "receipt_path",
	}); err != nil {
		t.Fatal(err)
	}
	if event176NonOverlapString(t, rb, "receipt_path") != event181PhaseGModelReceiptPath ||
		event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") ||
		!event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_receipt_parent") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") ||
		event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("Event181 Phase G model V2 receipt binding policy drifted")
	}

	pred := event181PhaseGModelV2StrictObject(t, event176CapabilityReadFile(t, root, event181PhaseGModelPredReceiptPath), event181SyncV4ReceiptKeys)
	if event176NonOverlapString(t, pred, "status") != "VALIDATED_GOVERNANCE_SYNC_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, pred, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, pred, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, pred, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, pred, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event181 Phase G model V2 canonical governance receipt sequencing drifted")
	}
	if err := strictRepairExactKeys(strictRepairMap(pred, "validation_lanes"), event181SyncV4LaneKeys); err != nil {
		t.Fatal(err)
	}
	assertStrictRepairClosed(t, strictRepairMap(pred, "safety_boundary"))

	allocation := event181PhaseGModelV2StrictObject(t, event176CapabilityReadFile(t, root, event181PhaseGAllocationReceiptPath), event181V2ReceiptKeys)
	if event176NonOverlapString(t, allocation, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		event176NonOverlapInt(t, allocation, "event") != 181 ||
		!event176NonOverlapBool(t, allocation, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, allocation, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, allocation, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, allocation, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event181 Phase G model V2 allocation receipt sequencing drifted")
	}
	if err := strictRepairExactKeys(strictRepairMap(allocation, "validation_lanes"), event181V2LaneKeys); err != nil {
		t.Fatal(err)
	}
	assertStrictRepairClosed(t, strictRepairMap(allocation, "safety_boundary"))

	predTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event181PhaseGModelPredReceiptPath))
	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event181PhaseGModelWorkflowPath))
	if len(predTouch) != 1 || len(workflowTouch) != 1 {
		t.Fatal("Event181 Phase G model V2 predecessor or workflow introduction is not unique")
	}
	predCommit := predTouch[0]
	predParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", predCommit))
	if len(predParents) != 2 {
		t.Fatal("Event181 Phase G model V2 predecessor receipt is not single-parent")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predParents[1], predCommit)); len(delta) != 1 || delta[0] != event181PhaseGModelPredReceiptPath {
		t.Fatalf("Event181 Phase G model V2 predecessor is not receipt-only: %v", delta)
	}
	routing := workflowTouch[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predCommit {
		t.Fatal("Event181 Phase G model V2 routing is not a direct canonical governance receipt child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predCommit, routing)); len(delta) != 1 || delta[0] != event181PhaseGModelWorkflowPath {
		t.Fatalf("Event181 Phase G model V2 routing is not workflow-only: %v", delta)
	}
	if gitOutput(t, root, "rev-parse", predCommit+":"+event181PhaseGModelPredReceiptPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event181PhaseGModelPredReceiptPath) ||
		gitOutput(t, root, "rev-parse", predCommit+":"+event181PhaseGAllocationReceiptPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event181PhaseGAllocationReceiptPath) {
		t.Fatal("Event181 Phase G model V2 predecessor receipt bytes changed on descendant")
	}

	bindingRef := "HEAD"
	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event181PhaseGModelReceiptPath))
	if len(receiptTouch) > 1 {
		t.Fatal("Event181 Phase G model V2 receipt introduction is not unique")
	}
	if len(receiptTouch) == 1 {
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptTouch[0]))
		if len(parents) != 2 {
			t.Fatal("Event181 Phase G model V2 receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptTouch[0])); len(delta) != 1 || delta[0] != event181PhaseGModelReceiptPath {
			t.Fatalf("Event181 Phase G model V2 receipt is not receipt-only: %v", delta)
		}
	}
	implementationParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(implementationParents) != 2 || implementationParents[1] != routing {
		t.Fatal("Event181 Phase G model V2 implementation is not one direct routing child")
	}
	wantDelta := []string{event181PhaseGModelContractPath, event181PhaseGModelGovTestPath, event181PhaseGModelSourcePath, event181PhaseGModelUnitTestPath}
	gotDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(wantDelta)
	sort.Strings(gotDelta)
	if !reflect.DeepEqual(gotDelta, wantDelta) {
		t.Fatalf("Event181 Phase G model V2 implementation delta = %v, want %v", gotDelta, wantDelta)
	}
	workflowTree := gitOutput(t, root, "rev-parse", routing+":.github/workflows")
	if gitOutput(t, root, "rev-parse", bindingRef+":.github/workflows") != workflowTree ||
		(len(receiptTouch) == 1 && gitOutput(t, root, "rev-parse", receiptTouch[0]+":.github/workflows") != workflowTree) {
		t.Fatal("Event181 Phase G model V2 workflow tree drifted after routing")
	}

	bound := strictRepairMap(m, "bound_file_sha256")
	wantBound := []string{event181PhaseGModelWorkflowPath, event181PhaseGModelPredReceiptPath, event181PhaseGAllocationReceiptPath, event181PhaseGModelSourcePath, event181PhaseGModelUnitTestPath, event181PhaseGModelGovTestPath}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := event176NonOverlapString(t, bound, path)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("Event181 Phase G model V2 contract byte binding mismatch: %s", path)
		}
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event181PhaseGModelReceiptPath)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	r := event181PhaseGModelV2StrictObject(t, receiptRaw, event181PhaseGModelReceiptKeys)
	if event176NonOverlapString(t, r, "schema_version") != "modops.event181-visual-lighting-qa-harness-model-validation-receipt.v2" ||
		event176NonOverlapInt(t, r, "event") != 181 || event176NonOverlapInt(t, r, "parent_event") != 180 ||
		event176NonOverlapString(t, r, "scope") != event181PhaseGModelScope || !event176NonOverlapBool(t, r, "development_only") ||
		!event176NonOverlapBool(t, r, "model_only") || event176NonOverlapBool(t, r, "consumes_event_identity") ||
		event176NonOverlapString(t, r, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, r, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, r, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, r, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, r, "receipt_containing_head_requires_independent_revalidation") ||
		event176NonOverlapString(t, r, "predecessor_governance_receipt_sha256") != event181PhaseGModelPredReceiptSHA256 ||
		event176NonOverlapString(t, r, "allocation_receipt_sha256") != event181PhaseGAllocationReceiptSHA256 {
		t.Fatal("Event181 Phase G model V2 receipt identity or sequencing drifted")
	}
	for _, key := range []string{"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "event182_authorized"} {
		if event176NonOverlapBool(t, r, key) {
			t.Fatalf("Event181 Phase G model V2 receipt widened authority: %s", key)
		}
	}
	files := strictRepairMap(r, "implementation_file_sha256")
	wantFiles := []string{event181PhaseGModelWorkflowPath, event181PhaseGModelPredReceiptPath, event181PhaseGAllocationReceiptPath, event181PhaseGModelContractPath, event181PhaseGModelSourcePath, event181PhaseGModelUnitTestPath, event181PhaseGModelGovTestPath}
	if err := strictRepairExactKeys(files, wantFiles); err != nil {
		t.Fatal(err)
	}
	if _, ok := files[event181PhaseGModelReceiptPath]; ok {
		t.Fatal("Event181 Phase G model V2 receipt may not bind itself")
	}
	for _, path := range wantFiles {
		want := event176NonOverlapString(t, files, path)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("Event181 Phase G model V2 receipt-parent binding mismatch: %s", path)
		}
	}
	lanes := strictRepairMap(r, "validation_lanes")
	if err := strictRepairExactKeys(lanes, event181PhaseGModelLaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range []string{
		"canonical_formatting", "duplicate_key_rejection", "exact_contract_top_level_fields", "exact_head_checkout",
		"exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
		"full_repository_regression_without_receipt_test_skips", "go_mod_verify", "go_vet",
		"legacy_3000_5000_scale_continuity", "phase_g_visual_lighting_qa_harness_model_v2",
		"predecessor_actions_chronology", "predecessor_receipt_continuity", "read_only_hardware_validation",
		"reproducible_windows_runtime_identity", "scheme_b_isolation", "self_hosted_codeql_sarif",
		"strict_unknown_field_rejection", "utf16_secret_scan", "utf8_secret_scan",
	} {
		if event176NonOverlapString(t, lanes, key) != "PASS" {
			t.Fatalf("Event181 Phase G model V2 receipt lane %s is not PASS", key)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_e_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_f_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_g_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_g_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_execution_capture_or_mutation_authority_granted") ||
		event176NonOverlapBool(t, lanes, "game_or_mo2_access_authorized") ||
		event176NonOverlapBool(t, lanes, "operational_capacity_consumption_authorized") ||
		event176NonOverlapBool(t, lanes, "event182_authorized") {
		t.Fatal("Event181 Phase G model V2 receipt widened evidence or authority")
	}
	if event176NonOverlapString(t, lanes, "windows_race") == "DEFERRED_NO_GCC" &&
		(event176NonOverlapBool(t, lanes, "windows_race_tests_executed") || event176NonOverlapBool(t, lanes, "windows_race_pass_claimed")) {
		t.Fatal("Event181 Phase G model V2 deferred race lane overclaims execution")
	}
	assertStrictRepairClosed(t, strictRepairMap(r, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(r, "public_release_boundary"))
}

func TestEvent181VisualLightingQAHarnessModelV2RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event181PhaseGModelContractPath)

	duplicate := []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1))
	if _, err := strictRepairObject(duplicate, event181PhaseGModelContractKeys); err == nil {
		t.Fatal("Event181 Phase G model V2 accepted a duplicate JSON key")
	}
	unknownTop := []byte(strings.Replace(string(raw), `"workflow_path":`, `"unknown_top_level":false,"workflow_path":`, 1))
	if _, err := strictRepairObject(unknownTop, event181PhaseGModelContractKeys); err == nil {
		t.Fatal("Event181 Phase G model V2 accepted an unknown top-level field")
	}
	unknownSafety := []byte(strings.Replace(string(raw), `"source_promotion_authorized":`, `"unknown_authority":false,"source_promotion_authorized":`, 1))
	parsed, err := strictRepairObject(unknownSafety, event181PhaseGModelContractKeys)
	if err == nil && strictRepairExactKeys(strictRepairMap(parsed, "safety_boundary"), strictRepairAuthorityKeys) == nil {
		t.Fatal("Event181 Phase G model V2 accepted an unknown safety-boundary field")
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event181PhaseGModelReceiptPath)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	duplicateReceipt := []byte(strings.Replace(string(receiptRaw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1))
	if _, err := strictRepairObject(duplicateReceipt, event181PhaseGModelReceiptKeys); err == nil {
		t.Fatal("Event181 Phase G model V2 accepted a duplicate receipt key")
	}
	unknownReceipt := []byte(strings.Replace(string(receiptRaw), `"status":`, `"unknown_receipt_field":false,"status":`, 1))
	if _, err := strictRepairObject(unknownReceipt, event181PhaseGModelReceiptKeys); err == nil {
		t.Fatal("Event181 Phase G model V2 accepted an unknown receipt field")
	}
}

func event181PhaseGModelV2StrictObject(t *testing.T, raw []byte, keys []string) map[string]any {
	t.Helper()
	if _, err := strictRepairObject(raw, keys); err != nil {
		t.Fatal(err)
	}
	return event176NonOverlapObject(t, raw)
}
