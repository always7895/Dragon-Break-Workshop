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
	migrationInvalidationV1Contract = "config/post-event181-migration-invalidation-disposition-binding-v1-contract.json"
	migrationInvalidationV1Receipt  = "config/post-event181-migration-invalidation-disposition-binding-v1-validation-receipt.json"
	migrationInvalidationV1Workflow = ".github/workflows/pr-post-event181-migration-invalidation-disposition-binding-v1-self-hosted-validation.yml"
	migrationInvalidationV1Test     = "internal/projectgovernance/post_event181_migration_invalidation_disposition_binding_v1_test.go"
	migrationInvalidationV1Source   = "internal/modexpansion/migration_invalidation.go"
	migrationInvalidationV1SourceT  = "internal/modexpansion/migration_invalidation_test.go"
	migrationInvalidationV1Pred     = "config/post-event181-windows-race-qualification-blockade-v2-validation-receipt.json"
	migrationInvalidationV1PredHash = "6DAEE3506C72D821DA969B4CD279D3919D9AFA5BC80119DEAFD2EA525B9873D9"
)

var migrationInvalidationV1ContractKeys = []string{
	"bound_file_sha256", "canonical_gap_register_issue", "capture_authority_granted",
	"class_entry_disposition_binding_required", "class_summary_not_applicable_for_empty_class_required",
	"consumes_event_identity", "development_only", "duplicate_key_rejection_required",
	"event182_authorized", "exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
	"exact_safety_boundary_required", "exact_validation_lanes_required", "execution_authority_granted",
	"full_repository_regression_required", "game_or_mo2_access_authorized", "gap_item",
	"go_mod_verify_required", "go_vet_required", "governance_test_path", "implementation_paths",
	"mutation_authority_granted", "operational_capacity_consumption_authorized", "planning_only",
	"predecessor_receipt_path", "predecessor_receipt_sha256", "production_merge_authorized",
	"public_release_authorized", "public_release_boundary", "read_only",
	"read_only_hardware_validation_required", "receipt_head_revalidation_required",
	"receipt_only_child_required", "reproducible_windows_runtime_identity_required", "safety_boundary",
	"schema_version", "scope", "self_hosted_codeql_sarif_required", "source_promotion_authorized",
	"status", "strict_unknown_field_rejection_required", "utf16_secret_scan_required",
	"utf8_secret_scan_required", "workflow_path",
}

var migrationInvalidationV1ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized",
	"predecessor_receipt_sha256", "production_merge_authorized", "public_release_authorized",
	"public_release_boundary", "receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation", "safety_boundary", "schema_version",
	"scope", "source_promotion_authorized", "status", "validation_lanes",
}

var migrationInvalidationV1LaneKeys = []string{
	"canonical_formatting", "class_entry_disposition_binding", "clean_tree", "codeql_sarif",
	"duplicate_key_rejection", "event182_authorized", "exact_contract_top_level_fields",
	"exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary",
	"exact_validation_lanes", "full_repository_regression_without_receipt_test_skips",
	"game_or_mo2_access_authorized", "go_mod_verify", "go_vet",
	"legacy_3000_5000_scale_continuity", "operational_capacity_consumption_authorized",
	"predecessor_receipt_continuity", "production_merge_authorized", "public_release_authorized",
	"public_snapshot_authorized", "read_only_hardware_validation", "reproducible_windows_runtime_identity",
	"runtime_execution_capture_or_mutation_authority_granted", "scheme_b_isolation",
	"source_promotion_authorized", "strict_unknown_field_rejection", "utf16_secret_scan",
	"utf8_secret_scan", "windows_race", "windows_race_pass_claimed", "windows_race_tests_executed",
}

func TestPostEvent181MigrationInvalidationDispositionBindingV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := migrationInvalidationV1Topology(t, root)

	raw := event176GitFileBytes(t, root, bindingRef, migrationInvalidationV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, migrationInvalidationV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-migration-invalidation-disposition-binding-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_MIGRATION_INVALIDATION_DISPOSITION_BINDING_V1" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "DURABLE_PASS_INVALIDATION" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" ||
		!strictRepairBool(contract, "class_entry_disposition_binding_required") ||
		!strictRepairBool(contract, "class_summary_not_applicable_for_empty_class_required") {
		t.Fatal("migration invalidation V1 identity or binding requirement drifted")
	}

	for _, key := range []string{
		"duplicate_key_rejection_required", "strict_unknown_field_rejection_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required", "exact_safety_boundary_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required",
		"utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required",
		"receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("migration invalidation V1 validation control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized",
		"source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("migration invalidation V1 authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))

	wantImplementation := []string{
		migrationInvalidationV1Contract,
		migrationInvalidationV1Source,
		migrationInvalidationV1SourceT,
		migrationInvalidationV1Test,
	}
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, wantImplementation) {
		t.Fatalf("migration invalidation V1 implementation paths = %v, want %v", got, wantImplementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != migrationInvalidationV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != migrationInvalidationV1PredHash ||
		migrationInvalidationV1SHA256(event176CapabilityReadFile(t, root, migrationInvalidationV1Pred)) != migrationInvalidationV1PredHash ||
		strictRepairString(contract, "workflow_path") != migrationInvalidationV1Workflow ||
		strictRepairString(contract, "governance_test_path") != migrationInvalidationV1Test {
		t.Fatal("migration invalidation V1 predecessor or path binding drifted")
	}

	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{migrationInvalidationV1Workflow, migrationInvalidationV1Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || migrationInvalidationV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("migration invalidation V1 bound file hash drifted: %s", path)
		}
	}

	if receiptHead == "" {
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, migrationInvalidationV1Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, migrationInvalidationV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-migration-invalidation-disposition-binding-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") ||
		!strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != migrationInvalidationV1PredHash {
		t.Fatal("migration invalidation V1 receipt sequencing drifted")
	}
	for _, key := range []string{
		"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized",
		"game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted",
		"mutation_authority_granted", "production_merge_authorized", "public_release_authorized",
		"source_promotion_authorized",
	} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("migration invalidation V1 receipt widened authority: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))

	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, wantImplementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantImplementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || migrationInvalidationV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("migration invalidation V1 receipt implementation binding drifted: %s", path)
		}
	}

	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, migrationInvalidationV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range migrationInvalidationV1LaneKeys {
		switch key {
		case "event182_authorized", "game_or_mo2_access_authorized",
			"operational_capacity_consumption_authorized", "production_merge_authorized",
			"public_release_authorized", "public_snapshot_authorized",
			"runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized",
			"windows_race_pass_claimed", "windows_race_tests_executed":
			if strictRepairBool(lanes, key) {
				t.Fatalf("migration invalidation V1 receipt lane widened: %s", key)
			}
		case "windows_race":
			if strictRepairString(lanes, key) != "BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN" {
				t.Fatalf("migration invalidation V1 Windows-race status drifted: %s", strictRepairString(lanes, key))
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("migration invalidation V1 receipt lane %s is not PASS", key)
			}
		}
	}
}

func TestPostEvent181MigrationInvalidationDispositionBindingV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, migrationInvalidationV1Contract)
	for label, malformed := range map[string][]byte{
		"case-fold duplicate": []byte(strings.Replace(string(raw), `"schema_version":`, `"Schema_Version":"duplicate","schema_version":`, 1)),
		"unknown field":       []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
	} {
		if _, err := strictRepairObject(malformed, migrationInvalidationV1ContractKeys); err == nil {
			t.Fatalf("%s was accepted", label)
		}
	}
}

func migrationInvalidationV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", migrationInvalidationV1Pred))
	if len(predTouches) != 1 {
		t.Fatalf("migration invalidation V1 predecessor receipt introductions = %d, want 1", len(predTouches))
	}
	pred := predTouches[0]
	if pred != "c5a74be3eca5a495cbc125bed0da1beeab48c82c" || migrationInvalidationV1SHA256(event176GitFileBytes(t, root, pred, migrationInvalidationV1Pred)) != migrationInvalidationV1PredHash {
		t.Fatal("migration invalidation V1 predecessor identity or bytes drifted")
	}

	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", migrationInvalidationV1Workflow))
	if len(workflowTouch) != 1 {
		t.Fatalf("migration invalidation V1 workflow introduction count = %d, want 1", len(workflowTouch))
	}
	routing = workflowTouch[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(parents) != 2 || parents[1] != pred {
		t.Fatal("migration invalidation V1 routing is not a direct predecessor-receipt child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", pred, routing)); len(delta) != 1 || delta[0] != migrationInvalidationV1Workflow {
		t.Fatalf("migration invalidation V1 routing delta = %v", delta)
	}

	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", migrationInvalidationV1Receipt))
	if len(receiptTouch) > 1 {
		t.Fatal("migration invalidation V1 receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouch) == 1 {
		receiptHead = receiptTouch[0]
		receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(receiptParents) != 2 {
			t.Fatal("migration invalidation V1 receipt must have exactly one parent")
		}
		bindingRef = receiptParents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != migrationInvalidationV1Receipt {
			t.Fatalf("migration invalidation V1 receipt delta = %v", delta)
		}
	}

	implParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(implParents) != 2 || implParents[1] != routing {
		t.Fatal("migration invalidation V1 implementation is not exactly one direct routing child")
	}
	implDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(implDelta)
	wantImpl := []string{migrationInvalidationV1Contract, migrationInvalidationV1Source, migrationInvalidationV1SourceT, migrationInvalidationV1Test}
	sort.Strings(wantImpl)
	if !reflect.DeepEqual(implDelta, wantImpl) {
		t.Fatalf("migration invalidation V1 implementation delta = %v, want %v", implDelta, wantImpl)
	}
	return routing, bindingRef, receiptHead
}

func migrationInvalidationV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
