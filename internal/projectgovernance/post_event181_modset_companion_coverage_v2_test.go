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
	modsetCoverageV2Contract = "config/post-event181-modset-companion-coverage-v2-contract.json"
	modsetCoverageV2Receipt  = "config/post-event181-modset-companion-coverage-v2-validation-receipt.json"
	modsetCoverageV2Workflow = ".github/workflows/pr-post-event181-modset-companion-coverage-v2-self-hosted-validation.yml"
	modsetCoverageV2Test     = "internal/projectgovernance/post_event181_modset_companion_coverage_v2_test.go"
	modsetCoverageV2Types    = "internal/modlifecycle/types.go"
	modsetCoverageV2Validate = "internal/modlifecycle/validate_input.go"
	modsetCoverageV2Identity = "internal/modlifecycle/identity.go"
	modsetCoverageV2LegacyT  = "internal/modlifecycle/replacement_test.go"
	modsetCoverageV2SourceT  = "internal/modlifecycle/companion_coverage_test.go"
	modsetCoverageV2Pred     = "config/post-event181-localization-json-admission-v1-validation-receipt.json"
	modsetCoverageV2PredHash = "72340007ABFE5120CF97C55103B2B3BE5244C422C7385483A50E0AEA01E75E56"
)

var modsetCoverageV2Implementation = []string{
	modsetCoverageV2Contract, modsetCoverageV2Types, modsetCoverageV2Validate,
	modsetCoverageV2Identity, modsetCoverageV2LegacyT, modsetCoverageV2SourceT, modsetCoverageV2Test,
}

var modsetCoverageV2ContractKeys = []string{
	"bound_file_sha256", "canonical_companion_feature_order_required", "canonical_gap_register_issue",
	"capture_authority_granted", "companion_assignment_identity_binding_required", "consumes_event_identity",
	"development_only", "event182_authorized", "exact_companion_set_usage_required",
	"exact_contract_top_level_fields_required", "exact_missing_feature_companion_binding_required",
	"exact_receipt_top_level_fields_required", "exact_safety_boundary_required", "exact_validation_lanes_required",
	"execution_authority_granted", "full_repository_regression_required", "game_or_mo2_access_authorized",
	"gap_item", "go_mod_verify_required", "go_vet_required", "governance_test_path", "implementation_paths",
	"modset_completeness_fail_closed_required", "mutation_authority_granted",
	"operational_capacity_consumption_authorized", "planning_only", "predecessor_receipt_path",
	"predecessor_receipt_sha256", "production_merge_authorized", "public_release_authorized",
	"public_release_boundary", "read_only", "read_only_hardware_validation_required",
	"receipt_head_revalidation_required", "receipt_only_child_required",
	"reproducible_windows_runtime_identity_required", "safety_boundary", "schema_version", "scope",
	"self_hosted_codeql_sarif_required", "source_promotion_authorized", "status",
	"utf16_secret_scan_required", "utf8_secret_scan_required", "workflow_path",
}

var modsetCoverageV2ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized",
	"predecessor_receipt_sha256", "production_merge_authorized", "public_release_authorized",
	"public_release_boundary", "receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation", "safety_boundary", "schema_version",
	"scope", "source_promotion_authorized", "status", "validation_lanes",
}

var modsetCoverageV2LaneKeys = []string{
	"canonical_companion_feature_order", "canonical_formatting", "clean_tree", "codeql_sarif",
	"companion_assignment_identity_binding", "event182_authorized", "exact_companion_set_usage",
	"exact_contract_top_level_fields", "exact_head_checkout", "exact_missing_feature_companion_binding",
	"exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized",
	"go_mod_verify", "go_vet", "legacy_3000_5000_scale_continuity",
	"modset_completeness_fail_closed", "operational_capacity_consumption_authorized",
	"predecessor_receipt_continuity", "production_merge_authorized", "public_release_authorized",
	"public_snapshot_authorized", "read_only_hardware_validation", "reproducible_windows_runtime_identity",
	"runtime_execution_capture_or_mutation_authority_granted", "scheme_b_isolation", "source_promotion_authorized",
	"utf16_secret_scan", "utf8_secret_scan", "windows_race", "windows_race_pass_claimed",
	"windows_race_tests_executed",
}

func TestPostEvent181ModsetCompanionCoverageV2ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	routing, bindingRef, receiptHead := modsetCoverageV2Topology(t, root)
	raw := event176GitFileBytes(t, root, bindingRef, modsetCoverageV2Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, modsetCoverageV2ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-modset-companion-coverage-contract.v2" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_MODSET_COMPANION_COVERAGE_V2" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "MOD_SET_COMPLETENESS" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" {
		t.Fatal("mod-set companion coverage V2 identity drifted")
	}
	for _, key := range []string{
		"exact_missing_feature_companion_binding_required", "exact_companion_set_usage_required",
		"canonical_companion_feature_order_required", "companion_assignment_identity_binding_required",
		"modset_completeness_fail_closed_required", "exact_contract_top_level_fields_required",
		"exact_receipt_top_level_fields_required", "exact_validation_lanes_required",
		"exact_safety_boundary_required", "full_repository_regression_required", "go_mod_verify_required",
		"go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("mod-set companion coverage V2 control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("mod-set companion coverage V2 authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, modsetCoverageV2Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, modsetCoverageV2Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != modsetCoverageV2Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != modsetCoverageV2PredHash ||
		modsetCoverageV2SHA256(event176CapabilityReadFile(t, root, modsetCoverageV2Pred)) != modsetCoverageV2PredHash ||
		strictRepairString(contract, "workflow_path") != modsetCoverageV2Workflow ||
		strictRepairString(contract, "governance_test_path") != modsetCoverageV2Test {
		t.Fatal("mod-set companion coverage V2 predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{modsetCoverageV2Workflow, modsetCoverageV2Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || modsetCoverageV2SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		_ = routing
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, modsetCoverageV2Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, modsetCoverageV2ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-modset-companion-coverage-validation-receipt.v2" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != modsetCoverageV2PredHash {
		t.Fatal("mod-set companion coverage V2 receipt sequencing drifted")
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
	if err := strictRepairExactKeys(files, modsetCoverageV2Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range modsetCoverageV2Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || modsetCoverageV2SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, modsetCoverageV2LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range modsetCoverageV2LaneKeys {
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
				t.Fatalf("Windows-race status drifted")
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("receipt lane %s is not PASS", key)
			}
		}
	}
}

func modsetCoverageV2Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", modsetCoverageV2Pred))
	if len(predTouches) != 1 || predTouches[0] != "c524b352ae05667f9d278698edd87049246e57ec" {
		t.Fatal("mod-set companion coverage V2 predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", modsetCoverageV2Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("mod-set companion coverage V2 workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predTouches[0] {
		t.Fatal("mod-set companion coverage V2 routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != modsetCoverageV2Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", modsetCoverageV2Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("mod-set companion coverage V2 receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != modsetCoverageV2Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), modsetCoverageV2Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func modsetCoverageV2SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
