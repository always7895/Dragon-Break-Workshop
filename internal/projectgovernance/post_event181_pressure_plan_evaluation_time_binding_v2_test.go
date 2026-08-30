package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	pressureEvaluationV2Contract = "config/post-event181-pressure-plan-evaluation-time-binding-v2-contract.json"
	pressureEvaluationV2Receipt  = "config/post-event181-pressure-plan-evaluation-time-binding-v2-validation-receipt.json"
	pressureEvaluationV2Workflow = ".github/workflows/pr-post-event181-pressure-plan-evaluation-time-binding-v2-self-hosted-validation.yml"
	pressureEvaluationV2Test     = "internal/projectgovernance/post_event181_pressure_plan_evaluation_time_binding_v2_test.go"
	pressureEvaluationV2Source   = "internal/modexpansion/pressure_evaluation_binding.go"
	pressureEvaluationV2SourceT  = "internal/modexpansion/pressure_evaluation_binding_test.go"
	pressureEvaluationV2Pred     = "config/post-event181-progressive-qa-runtime-signal-identity-v1-validation-receipt.json"
	pressureEvaluationV2PredHash = "F4C724E5883E6837650314D91C894782F1F93B5E6E274A3C9B7011A2F5AEBFA7"
	pressureEvaluationV2PredHead = "e94576083aa12f03ff2c5bcb8d930cf7dd233f60"
)

var pressureEvaluationV2Implementation = []string{
	pressureEvaluationV2Contract,
	pressureEvaluationV2Source,
	pressureEvaluationV2SourceT,
	pressureEvaluationV2Test,
}

var pressureEvaluationV2ContractKeys = []string{
	"bound_file_sha256", "canonical_gap_register_issue", "canonical_semantic_input_payload_required",
	"canary_evaluation_time_exact_match_required", "capture_authority_granted", "consumes_event_identity",
	"development_only", "direct_legacy_proposal_not_evaluation_time_qualified",
	"evaluation_binding_identity_required", "evaluation_bound_canary_proposal_required", "event182_authorized",
	"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
	"exact_safety_boundary_required", "exact_validation_lanes_required", "execution_authority_granted",
	"full_repository_regression_required", "game_or_mo2_access_authorized", "gap_item",
	"go_mod_verify_required", "go_vet_required", "governance_test_path",
	"historical_event142_bytes_immutable_required", "implementation_paths", "mutation_authority_granted",
	"operational_capacity_consumption_authorized", "original_request_evaluation_time_binding_required",
	"planning_only", "post_event_overlay_required", "predecessor_receipt_path", "predecessor_receipt_sha256",
	"pressure_plan_semantic_input_revalidation_required", "production_merge_authorized",
	"public_release_authorized", "public_release_boundary", "read_only", "read_only_hardware_validation_required",
	"receipt_head_revalidation_required", "receipt_only_child_required",
	"reproducible_windows_runtime_identity_required", "safety_boundary", "schema_version", "scope",
	"self_hosted_codeql_sarif_required", "source_promotion_authorized", "status",
	"utf16_secret_scan_required", "utf8_secret_scan_required", "workflow_path",
}

var pressureEvaluationV2ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary",
	"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation",
	"safety_boundary", "schema_version", "scope", "source_promotion_authorized", "status", "validation_lanes",
}

var pressureEvaluationV2LaneKeys = []string{
	"canonical_formatting", "canonical_semantic_input_payload", "canary_evaluation_time_exact_match",
	"clean_tree", "codeql_sarif", "direct_legacy_proposal_not_evaluation_time_qualified",
	"evaluation_binding_identity", "evaluation_bound_canary_proposal", "event182_authorized",
	"exact_contract_top_level_fields", "exact_head_checkout", "exact_receipt_top_level_fields",
	"exact_safety_boundary", "exact_validation_lanes", "full_repository_regression_without_receipt_test_skips",
	"game_or_mo2_access_authorized", "go_mod_verify", "go_vet", "historical_event142_bytes_immutable",
	"legacy_3000_5000_scale_continuity", "operational_capacity_consumption_authorized",
	"original_request_evaluation_time_binding", "post_event_overlay", "predecessor_receipt_continuity",
	"pressure_plan_semantic_input_revalidation", "production_merge_authorized", "public_release_authorized",
	"public_snapshot_authorized", "read_only_hardware_validation", "rehashed_candidate_binding_drift_rejection",
	"rehashed_shifted_evaluation_time_rejection", "reproducible_windows_runtime_identity",
	"runtime_execution_capture_or_mutation_authority_granted", "scheme_b_isolation", "source_promotion_authorized",
	"utf16_secret_scan", "utf8_secret_scan", "windows_race", "windows_race_pass_claimed",
	"windows_race_tests_executed",
}

func TestPostEvent181PressurePlanEvaluationTimeBindingV2ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := pressureEvaluationV2Topology(t, root)
	raw := event176GitFileBytes(t, root, bindingRef, pressureEvaluationV2Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, pressureEvaluationV2ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-pressure-plan-evaluation-time-binding-contract.v2" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_PRESSURE_PLAN_EVALUATION_TIME_BINDING_V2" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "PRESSURE_PLAN_EVALUATION_TIME_CONTINUITY" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" {
		t.Fatal("pressure-plan evaluation-time binding V2 identity drifted")
	}
	for _, key := range []string{
		"canonical_semantic_input_payload_required", "canary_evaluation_time_exact_match_required",
		"direct_legacy_proposal_not_evaluation_time_qualified", "evaluation_binding_identity_required",
		"evaluation_bound_canary_proposal_required", "historical_event142_bytes_immutable_required",
		"original_request_evaluation_time_binding_required", "post_event_overlay_required",
		"pressure_plan_semantic_input_revalidation_required", "exact_contract_top_level_fields_required",
		"exact_receipt_top_level_fields_required", "exact_validation_lanes_required",
		"exact_safety_boundary_required", "full_repository_regression_required", "go_mod_verify_required",
		"go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("pressure-plan evaluation-time control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("pressure-plan evaluation-time authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, pressureEvaluationV2Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, pressureEvaluationV2Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != pressureEvaluationV2Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != pressureEvaluationV2PredHash ||
		pressureEvaluationV2SHA256(event176CapabilityReadFile(t, root, pressureEvaluationV2Pred)) != pressureEvaluationV2PredHash ||
		strictRepairString(contract, "workflow_path") != pressureEvaluationV2Workflow ||
		strictRepairString(contract, "governance_test_path") != pressureEvaluationV2Test {
		t.Fatal("pressure-plan evaluation-time predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{pressureEvaluationV2Workflow, pressureEvaluationV2Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || pressureEvaluationV2SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		return
	}
	pressureEvaluationV2ValidateReceipt(t, root, bindingRef, receiptHead, contract)
}

func pressureEvaluationV2ValidateReceipt(t *testing.T, root, bindingRef, receiptHead string, contract map[string]any) {
	t.Helper()
	raw := event176GitFileBytes(t, root, receiptHead, pressureEvaluationV2Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	receipt, err := strictRepairObject(raw, pressureEvaluationV2ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-pressure-plan-evaluation-time-binding-validation-receipt.v2" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != pressureEvaluationV2PredHash {
		t.Fatal("pressure-plan evaluation-time receipt sequencing drifted")
	}
	for _, key := range []string{
		"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized",
		"game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted",
		"mutation_authority_granted", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("receipt authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))
	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, pressureEvaluationV2Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range pressureEvaluationV2Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || pressureEvaluationV2SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, pressureEvaluationV2LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range pressureEvaluationV2LaneKeys {
		switch key {
		case "event182_authorized", "game_or_mo2_access_authorized", "operational_capacity_consumption_authorized",
			"production_merge_authorized", "public_release_authorized", "public_snapshot_authorized",
			"runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized",
			"windows_race_pass_claimed", "windows_race_tests_executed":
			if strictRepairBool(lanes, key) {
				t.Fatalf("receipt lane widened: %s", key)
			}
		case "windows_race":
			if strictRepairString(lanes, key) != "BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN" {
				t.Fatal("Windows-race status drifted")
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("receipt lane %s is not PASS", key)
			}
		}
	}
}

func pressureEvaluationV2Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", pressureEvaluationV2Pred))
	if len(predTouches) != 1 || predTouches[0] != pressureEvaluationV2PredHead {
		t.Fatal("pressure-plan evaluation-time predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", pressureEvaluationV2Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("pressure-plan evaluation-time workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predTouches[0] {
		t.Fatal("pressure-plan evaluation-time routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != pressureEvaluationV2Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", pressureEvaluationV2Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("pressure-plan evaluation-time receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != pressureEvaluationV2Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), pressureEvaluationV2Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func pressureEvaluationV2SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
