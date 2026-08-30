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
	event181PhaseHNonOverlapV2ContractPath  = "config/event181-phase-g-to-phase-h-non-overlap-determination-v2-contract.json"
	event181PhaseHNonOverlapV2ReceiptPath   = "config/event181-phase-g-to-phase-h-non-overlap-determination-v2-validation-receipt.json"
	event181PhaseHNonOverlapV2WorkflowPath  = ".github/workflows/pr-event181-phase-g-to-phase-h-non-overlap-source-truth-v2-self-hosted-validation.yml"
	event181PhaseHNonOverlapV2TestPath      = "internal/projectgovernance/event181_phase_g_to_phase_h_non_overlap_determination_v2_test.go"
	event181PhaseHPredecessorV2ReceiptPath  = "config/event181-visual-lighting-qa-harness-model-v2-validation-receipt.json"
	event181PhaseHPredecessorV2ContractPath = "config/event181-visual-lighting-qa-harness-model-v2-contract.json"
	event181PhaseHPredecessorV2WorkflowPath = ".github/workflows/pr-event181-visual-lighting-qa-harness-model-source-truth-v2-self-hosted-validation.yml"
)

func TestEvent181PhaseGToPhaseHNonOverlapDeterminationV2ContractAndTopology(t *testing.T) {
	root := repositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event181PhaseHNonOverlapV2ContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)

	if event176NonOverlapString(t, m, "schema_version") != "modops.event181-phase-g-to-phase-h-non-overlap-determination-contract.v2" ||
		event176NonOverlapInt(t, m, "event") != 181 ||
		event176NonOverlapInt(t, m, "successor_event") != 182 ||
		event176NonOverlapString(t, m, "scope") != "DEVELOPMENT_ONLY_EVENT181_PHASE_G_TO_PHASE_H_NON_OVERLAP_DETERMINATION_SOURCE_TRUTH_V2" ||
		!event176NonOverlapBool(t, m, "development_only") ||
		!event176NonOverlapBool(t, m, "determination_only") {
		t.Fatal("Phase G to H V2 determination identity is invalid")
	}

	for p, k := range map[string]string{
		event181PhaseHPredecessorV2ReceiptPath:  "predecessor_receipt_sha256",
		event181PhaseHPredecessorV2ContractPath: "predecessor_implementation_contract_sha256",
	} {
		want := event176NonOverlapString(t, m, k)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176CapabilityReadFile(t, root, p)) != want {
			t.Fatalf("Event181 Phase G predecessor byte binding mismatch: %s", p)
		}
	}
	if event176NonOverlapString(t, m, "predecessor_receipt_path") != event181PhaseHPredecessorV2ReceiptPath ||
		event176NonOverlapString(t, m, "predecessor_implementation_contract_path") != event181PhaseHPredecessorV2ContractPath {
		t.Fatal("Event181 Phase G predecessor paths drifted")
	}

	if event176NonOverlapString(t, m, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		!event176NonOverlapBool(t, m, "phase_b_real_local_capability_evidence_required_before_runtime_qualification") ||
		!event176NonOverlapBool(t, m, "phase_b_missing_evidence_may_not_be_promoted_by_static_evidence") ||
		event176NonOverlapString(t, m, "phase_g_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_g_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		!event176NonOverlapBool(t, m, "phase_g_runtime_evidence_may_not_be_promoted_by_static_evidence") {
		t.Fatal("missing Phase B/G evidence is being substituted")
	}

	if event176NonOverlapString(t, m, "phase_h_scope") != "RUNTIME_AUTOMATION_END_TO_END_QUALIFICATION_PLAN_AND_SYNTHETIC_MODEL_ONLY" ||
		!event176NonOverlapBool(t, m, "phase_h_model_only") ||
		!event176NonOverlapBool(t, m, "phase_h_synthetic_or_isolated_fixtures_only") ||
		event176NonOverlapBool(t, m, "phase_h_consumes_real_runtime_evidence") ||
		!event176NonOverlapBool(t, m, "phase_h_can_proceed_to_model_only_allocation_without_runtime_authorization") ||
		event176NonOverlapString(t, m, "phase_h_runtime_evidence_default") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_h_missing_runtime_authorization_outcome") != "EXTERNAL_AUTHORIZATION_REQUIRED" ||
		event176NonOverlapBool(t, m, "phase_h_runtime_launch_authorized") ||
		event176NonOverlapBool(t, m, "phase_h_runtime_capture_authorized") ||
		event176NonOverlapBool(t, m, "phase_h_runtime_input_authorized") ||
		event176NonOverlapBool(t, m, "phase_h_runtime_write_authorized") {
		t.Fatal("Phase H model-only boundary is invalid")
	}

	wantStates := []string{"STATIC_PASS", "AUTOMATED_RUNTIME_PASS", "RUNTIME_UNKNOWN", "AUTOMATION_GAP", "HUMAN_EVIDENCE_REQUIRED", "EXTERNAL_AUTHORIZATION_REQUIRED", "RUNTIME_FAIL"}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "phase_h_evidence_state_taxonomy"), wantStates) {
		t.Fatal("Phase H evidence-state taxonomy drifted")
	}
	wantCases := []string{"MCM_DRIFT", "UNAVAILABLE_API_FALLBACK", "FOCUS_LOSS", "UNEXPECTED_DIALOG", "PLUGIN_REGISTRATION_TIMEOUT", "ACTION_FAILURE", "SHADER_DELAY", "CRASH_RECOVERY", "SAVE_ISOLATION", "PRIVACY_SECRET_SCAN", "REPLAY_IDEMPOTENCY", "ROLLBACK"}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "phase_h_required_qualification_cases"), wantCases) {
		t.Fatal("Phase H qualification-case set drifted")
	}
	for _, key := range []string{
		"automated_runtime_pass_requires_separately_authorized_runtime",
		"automated_runtime_pass_requires_multiple_independent_signals",
		"static_or_synthetic_evidence_may_not_be_reported_as_automated_runtime_pass",
		"unknown_or_partial_state_fails_closed",
		"protected_profile_and_real_save_no_drift_required",
		"rollback_and_replay_idempotency_required",
		"privacy_and_secret_scans_required_for_durable_evidence",
		"predecessor_receipt_topology_required",
		"direct_implementation_child_of_routing_required",
		"receipt_only_child_required",
		"workflow_tree_equality_required",
		"historical_predecessor_receipt_bytes_immutable_required",
		"historical_predecessor_actions_chronology_required",
	} {
		if !event176NonOverlapBool(t, m, key) {
			t.Fatalf("fail-closed requirement disabled: %s", key)
		}
	}
	if !event176NonOverlapBool(t, m, "event182_allocation_allowed_after_independent_revalidation") ||
		!event176NonOverlapBool(t, m, "event182_allocation_must_remain_model_only") ||
		event176NonOverlapBool(t, m, "event182_may_claim_runtime_authorization_or_runtime_evidence") ||
		event176NonOverlapString(t, m, "workflow_path") != event181PhaseHNonOverlapV2WorkflowPath {
		t.Fatal("Event182 sequencing or workflow binding is widened")
	}

	wantProhibited := []string{
		"GAME_LAUNCH", "MO2_LAUNCH", "SKSE_LAUNCH", "RUNTIME_SCREENSHOT_OR_VIDEO_CAPTURE",
		"RUNTIME_LOG_OR_GPU_TRACE_CAPTURE", "INI_JSON_TOML_XML_OR_MCM_CONFIG_WRITE",
		"GRAPHICS_DRIVER_OR_DISPLAY_STATE_WRITE", "SHADER_OR_POSTPROCESS_INJECTION",
		"KEYBOARD_MOUSE_OR_CONTROLLER_INPUT_INJECTION", "SAVE_OR_COSAVE_WRITE",
		"PROCESS_TERMINATION", "CLOUD_INTERACTION", "PRODUCTION_ACTIVATION",
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "phase_h_prohibited_actions"), wantProhibited) {
		t.Fatal("Phase H prohibited-action set drifted")
	}

	bound := event176NonOverlapMap(t, m, "bound_file_sha256")
	event176NonOverlapKeys(t, bound, []string{event181PhaseHNonOverlapV2TestPath})
	wantTest := event176NonOverlapString(t, bound, event181PhaseHNonOverlapV2TestPath)
	if !event176CapabilityValidSHA256(wantTest) || event176CapabilitySHA256(event176CapabilityReadFile(t, root, event181PhaseHNonOverlapV2TestPath)) != wantTest {
		t.Fatal("Phase G-to-H V2 governance-test byte binding mismatch")
	}
	rb := event176NonOverlapMap(t, m, "receipt_binding")
	if event176NonOverlapString(t, rb, "receipt_path") != event181PhaseHNonOverlapV2ReceiptPath ||
		event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") ||
		!event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_receipt_parent") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") ||
		event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("Phase G-to-H V2 receipt binding policy is invalid")
	}
	event176NonOverlapAssertBoundaries(t, m)

	predIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event181PhaseHPredecessorV2ReceiptPath))
	if len(predIntroductions) != 1 {
		t.Fatalf("Phase G model receipt introductions: %v", predIntroductions)
	}
	pred := predIntroductions[0]
	predParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", pred))
	if len(predParents) != 2 {
		t.Fatal("Phase G model receipt is not single-parent")
	}
	predImpl := predParents[1]
	if d := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predImpl, pred)); len(d) != 1 || d[0] != event181PhaseHPredecessorV2ReceiptPath {
		t.Fatalf("Phase G model receipt is not receipt-only: %v", d)
	}
	predWorkflowIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event181PhaseHPredecessorV2WorkflowPath))
	if len(predWorkflowIntroductions) != 1 {
		t.Fatalf("Phase G model workflow introductions: %v", predWorkflowIntroductions)
	}
	predRouting := predWorkflowIntroductions[0]
	predImplParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", predImpl))
	if len(predImplParents) != 2 || predImplParents[1] != predRouting {
		t.Fatal("Phase G model implementation topology drifted")
	}
	workflowTree := gitOutput(t, root, "rev-parse", predRouting+":.github/workflows")
	if gitOutput(t, root, "rev-parse", predImpl+":.github/workflows") != workflowTree ||
		gitOutput(t, root, "rev-parse", pred+":.github/workflows") != workflowTree {
		t.Fatal("Phase G model workflow tree drifted")
	}
	if gitOutput(t, root, "rev-parse", pred+":"+event181PhaseHPredecessorV2ReceiptPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event181PhaseHPredecessorV2ReceiptPath) ||
		gitOutput(t, root, "rev-parse", pred+":"+event181PhaseHPredecessorV2ContractPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event181PhaseHPredecessorV2ContractPath) {
		t.Fatal("Phase G accepted bytes changed on descendant")
	}

	routeIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event181PhaseHNonOverlapV2WorkflowPath))
	if len(routeIntroductions) != 1 {
		t.Fatalf("Phase G-to-H V2 workflow introductions: %v", routeIntroductions)
	}
	routing := routeIntroductions[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != pred {
		t.Fatal("Phase G-to-H V2 routing is not a direct predecessor receipt child")
	}
	if d := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", pred, routing)); len(d) != 1 || d[0] != event181PhaseHNonOverlapV2WorkflowPath {
		t.Fatalf("Phase G-to-H V2 routing is not workflow-only: %v", d)
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event181PhaseHNonOverlapV2ReceiptPath)))
	receiptPresent := err == nil
	if err != nil && !errors.Is(err, os.ErrNotExist) {
		t.Fatal(err)
	}
	implementation := gitOutput(t, root, "rev-parse", "HEAD")
	var receiptCommit string
	if receiptPresent {
		introductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event181PhaseHNonOverlapV2ReceiptPath))
		if len(introductions) != 1 {
			t.Fatalf("Phase G-to-H V2 receipt introductions: %v", introductions)
		}
		receiptCommit = introductions[0]
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
		if len(parents) != 2 {
			t.Fatal("Phase G-to-H V2 receipt is not single-parent")
		}
		implementation = parents[1]
		if d := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementation, receiptCommit)); len(d) != 1 || d[0] != event181PhaseHNonOverlapV2ReceiptPath {
			t.Fatalf("Phase G-to-H V2 receipt is not receipt-only: %v", d)
		}
	}
	implementationParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", implementation))
	if len(implementationParents) != 2 || implementationParents[1] != routing {
		t.Fatal("Phase G-to-H V2 implementation is not one direct routing child")
	}
	gotDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, implementation))
	sort.Strings(gotDelta)
	wantDelta := []string{event181PhaseHNonOverlapV2ContractPath, event181PhaseHNonOverlapV2TestPath}
	sort.Strings(wantDelta)
	if !reflect.DeepEqual(gotDelta, wantDelta) {
		t.Fatalf("Phase G-to-H V2 implementation delta = %v, want %v", gotDelta, wantDelta)
	}
	determinationWorkflowTree := gitOutput(t, root, "rev-parse", routing+":.github/workflows")
	if gitOutput(t, root, "rev-parse", implementation+":.github/workflows") != determinationWorkflowTree {
		t.Fatal("Phase G-to-H V2 implementation changed workflow tree")
	}

	if !receiptPresent {
		return
	}
	if gitOutput(t, root, "rev-parse", receiptCommit+":.github/workflows") != determinationWorkflowTree {
		t.Fatal("Phase G-to-H V2 receipt changed workflow tree")
	}
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt := event176NonOverlapObject(t, receiptRaw)
	if event176NonOverlapString(t, receipt, "schema_version") != "modops.event181-phase-g-to-phase-h-non-overlap-determination-validation-receipt.v2" ||
		event176NonOverlapInt(t, receipt, "event") != 181 ||
		event176NonOverlapInt(t, receipt, "successor_event") != 182 ||
		event176NonOverlapString(t, receipt, "scope") != "DEVELOPMENT_ONLY_EVENT181_PHASE_G_TO_PHASE_H_NON_OVERLAP_DETERMINATION_SOURCE_TRUTH_V2" ||
		event176NonOverlapString(t, receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, receipt, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, receipt, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, receipt, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, receipt, "receipt_containing_head_requires_independent_revalidation") ||
		event176NonOverlapBool(t, receipt, "event182_authorized") {
		t.Fatal("Phase G-to-H V2 receipt identity or sequencing drifted")
	}
	files := event176NonOverlapMap(t, receipt, "implementation_file_sha256")
	wantReceiptFiles := []string{event181PhaseHNonOverlapV2WorkflowPath, event181PhaseHPredecessorV2ReceiptPath, event181PhaseHPredecessorV2ContractPath, event181PhaseHNonOverlapV2ContractPath, event181PhaseHNonOverlapV2TestPath}
	event176NonOverlapKeys(t, files, wantReceiptFiles)
	if _, ok := files[event181PhaseHNonOverlapV2ReceiptPath]; ok {
		t.Fatal("Phase G-to-H V2 receipt may not bind itself")
	}
	for _, path := range wantReceiptFiles {
		want := event176NonOverlapString(t, files, path)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, implementation, path)) != want {
			t.Fatalf("Phase G-to-H V2 receipt implementation-parent binding mismatch: %s", path)
		}
	}
	lanes := event176NonOverlapMap(t, receipt, "validation_lanes")
	for _, lane := range []string{"exact_head_checkout", "scheme_b_isolation", "predecessor_topology", "predecessor_actions_chronology", "direct_implementation_topology", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "phase_g_to_phase_h_non_overlap_determination_v2", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if event176NonOverlapString(t, lanes, lane) != "PASS" {
			t.Fatalf("Phase G-to-H V2 receipt lane is not PASS: %s", lane)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_g_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_h_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_g_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_launch_capture_write_or_input_authority_granted") {
		t.Fatal("Phase G-to-H V2 receipt widened evidence or authority")
	}
	event176NonOverlapAssertBoundaries(t, receipt)
}
