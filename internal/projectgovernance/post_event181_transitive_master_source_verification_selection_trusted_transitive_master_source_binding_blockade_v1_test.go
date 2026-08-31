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
	transitiveMasterSourceVerificationBindingV1Contract = "config/post-event181-transitive-master-source-verification-selection-trusted-transitive-master-source-binding-blockade-v1-contract.json"
	transitiveMasterSourceVerificationBindingV1Receipt  = "config/post-event181-transitive-master-source-verification-selection-trusted-transitive-master-source-binding-blockade-v1-validation-receipt.json"
	transitiveMasterSourceVerificationBindingV1Workflow = ".github/workflows/pr-post-event181-transitive-master-source-verification-selection-trusted-transitive-master-source-binding-blockade-v1-self-hosted-validation.yml"
	transitiveMasterSourceVerificationBindingV1Test     = "internal/projectgovernance/post_event181_transitive_master_source_verification_selection_trusted_transitive_master_source_binding_blockade_v1_test.go"
	transitiveMasterSourceVerificationBindingV1Source   = "internal/transitivemastersourceverify/selection_trusted_transitive_master_source_binding_transitive_master_source_verification_blockade.go"
	transitiveMasterSourceVerificationBindingV1SourceT  = "internal/transitivemastersourceverify/selection_trusted_transitive_master_source_binding_transitive_master_source_verification_blockade_test.go"
	transitiveMasterSourceVerificationBindingV1Pred     = "config/post-event181-transitive-master-source-binding-selection-trusted-transitive-master-requirements-blockade-v1-validation-receipt.json"
	transitiveMasterSourceVerificationBindingV1PredHead = "3d1b8a7ac68e33c1df95d5c607cc39ac81b0d12a"
	transitiveMasterSourceVerificationBindingV1PredHash = "94B96E292CCB603DC6203C0D2D503DF7C4ACFFA6A9FD06528E0A163C85D6979B"
)

var transitiveMasterSourceVerificationBindingV1Implementation = []string{
	transitiveMasterSourceVerificationBindingV1Contract,
	transitiveMasterSourceVerificationBindingV1Source,
	transitiveMasterSourceVerificationBindingV1SourceT,
	transitiveMasterSourceVerificationBindingV1Test,
}

var transitiveMasterSourceVerificationBindingV1ContractKeys = []string{
	"authority_widened_transitive_master_source_binding_blockade_rejected",
	"bound_file_sha256",
	"canonical_formatting_required",
	"canonical_gap_register_issue",
	"capture_authority_granted",
	"consumes_event_identity",
	"development_only",
	"event182_authorized",
	"exact_contract_top_level_fields_required",
	"exact_receipt_top_level_fields_required",
	"exact_safety_boundary_required",
	"exact_validation_lanes_required",
	"execution_authority_granted",
	"transitive_master_source_binding_document_ingestion_staging_root_access_filesystem_read_path_symlink_inspection_staged_source_byte_verification_and_verification_emission_authority_denied_required",
	"transitive_master_source_binding_blockade_binding_identity_required",
	"full_repository_regression_required",
	"game_or_mo2_access_authorized",
	"gap_item",
	"go_mod_verify_required",
	"go_vet_required",
	"governance_test_path",
	"historical_event131_operational_verifier_not_imported_or_invoked_required",
	"implementation_paths",
	"missing_or_drifted_transitive_master_source_binding_blockade_rejected",
	"mutation_authority_granted",
	"operational_capacity_consumption_authorized",
	"planning_only",
	"predecessor_receipt_path",
	"predecessor_receipt_sha256",
	"production_merge_authorized",
	"public_release_authorized",
	"public_release_boundary",
	"read_only",
	"read_only_hardware_validation_required",
	"receipt_head_revalidation_required",
	"receipt_only_child_required",
	"reproducible_windows_runtime_identity_required",
	"safety_boundary",
	"schema_version",
	"scope",
	"selection_trusted_transitive_master_source_binding_blockade_required",
	"self_hosted_codeql_sarif_required",
	"source_promotion_authorized",
	"status",
	"upstream_selection_trust_lineage_identity_required",
	"utf16_secret_scan_required",
	"utf8_secret_scan_required",
	"workflow_path",
}

var transitiveMasterSourceVerificationBindingV1ReceiptKeys = []string{
	"capture_authority_granted",
	"consumes_event_identity",
	"development_only",
	"event182_authorized",
	"execution_authority_granted",
	"game_or_mo2_access_authorized",
	"implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation",
	"mutation_authority_granted",
	"non_self_validating_receipt",
	"operational_capacity_consumption_authorized",
	"predecessor_receipt_sha256",
	"production_merge_authorized",
	"public_release_authorized",
	"public_release_boundary",
	"receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation",
	"safety_boundary",
	"schema_version",
	"scope",
	"source_promotion_authorized",
	"status",
	"validation_lanes",
}

var transitiveMasterSourceVerificationBindingV1LaneKeys = []string{
	"authority_widened_transitive_master_source_binding_blockade_rejection",
	"canonical_formatting",
	"clean_tree",
	"codeql_sarif",
	"event182_authorized",
	"exact_contract_top_level_fields",
	"exact_head_checkout",
	"exact_receipt_top_level_fields",
	"exact_safety_boundary",
	"exact_validation_lanes",
	"transitive_master_source_binding_document_ingestion_staging_root_access_filesystem_read_path_symlink_inspection_staged_source_byte_verification_and_verification_emission_authority_denied",
	"transitive_master_source_binding_blockade_binding_identity",
	"full_repository_regression_without_receipt_test_skips",
	"game_or_mo2_access_authorized",
	"go_mod_verify",
	"go_vet",
	"historical_event131_operational_verifier_not_imported_or_invoked",
	"legacy_3000_5000_scale_continuity",
	"missing_or_drifted_transitive_master_source_binding_blockade_rejection",
	"operational_capacity_consumption_authorized",
	"predecessor_receipt_continuity",
	"production_merge_authorized",
	"public_release_authorized",
	"public_snapshot_authorized",
	"read_only_hardware_validation",
	"reproducible_windows_runtime_identity",
	"runtime_execution_capture_or_mutation_authority_granted",
	"scheme_b_isolation",
	"selection_trusted_transitive_master_source_binding_blockade",
	"source_promotion_authorized",
	"upstream_selection_trust_lineage_identity",
	"utf16_secret_scan",
	"utf8_secret_scan",
	"windows_race",
	"windows_race_pass_claimed",
	"windows_race_tests_executed",
}

func TestPostEvent181TransitiveMasterSourceVerificationSelectionTrustedTransitiveMasterSourceBindingBlockadeV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := transitiveMasterSourceVerificationBindingV1Topology(t, root)
	raw := event176GitFileBytes(t, root, bindingRef, transitiveMasterSourceVerificationBindingV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, transitiveMasterSourceVerificationBindingV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-transitive-master-source-verification-selection-trusted-transitive-master-source-binding-blockade-v1-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_TRANSITIVE_MASTER_SOURCE_VERIFICATION_SELECTION_TRUSTED_TRANSITIVE_MASTER_SOURCE_BINDING_BLOCKADE_V1" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") || !strictRepairBool(contract, "read_only") ||
		strictRepairBool(contract, "consumes_event_identity") || fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "TRANSITIVE_MASTER_SOURCE_VERIFICATION_SELECTION_TRUSTED_TRANSITIVE_MASTER_SOURCE_BINDING_BLOCKADE_V1" {
		t.Fatal("transitive-master-source-verification checkpoint identity drifted")
	}
	for _, key := range []string{
		"selection_trusted_transitive_master_source_binding_blockade_required",
		"transitive_master_source_binding_blockade_binding_identity_required",
		"missing_or_drifted_transitive_master_source_binding_blockade_rejected",
		"authority_widened_transitive_master_source_binding_blockade_rejected",
		"historical_event131_operational_verifier_not_imported_or_invoked_required",
		"transitive_master_source_binding_document_ingestion_staging_root_access_filesystem_read_path_symlink_inspection_staged_source_byte_verification_and_verification_emission_authority_denied_required",
		"upstream_selection_trust_lineage_identity_required",
		"exact_contract_top_level_fields_required",
		"exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required",
		"exact_safety_boundary_required",
		"full_repository_regression_required",
		"go_mod_verify_required",
		"go_vet_required",
		"utf8_secret_scan_required",
		"utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required",
		"read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required",
		"receipt_only_child_required",
		"receipt_head_revalidation_required",
		"canonical_formatting_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("transitive-master-source-verification control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized",
		"game_or_mo2_access_authorized",
		"execution_authority_granted",
		"capture_authority_granted",
		"mutation_authority_granted",
		"event182_authorized",
		"production_merge_authorized",
		"public_release_authorized",
		"source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("transitive-master-source-verification authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, transitiveMasterSourceVerificationBindingV1Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, transitiveMasterSourceVerificationBindingV1Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != transitiveMasterSourceVerificationBindingV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != transitiveMasterSourceVerificationBindingV1PredHash ||
		transitiveMasterSourceVerificationBindingV1SHA256(event176CapabilityReadFile(t, root, transitiveMasterSourceVerificationBindingV1Pred)) != transitiveMasterSourceVerificationBindingV1PredHash ||
		strictRepairString(contract, "workflow_path") != transitiveMasterSourceVerificationBindingV1Workflow ||
		strictRepairString(contract, "governance_test_path") != transitiveMasterSourceVerificationBindingV1Test {
		t.Fatal("transitive-master-source-verification predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{transitiveMasterSourceVerificationBindingV1Workflow, transitiveMasterSourceVerificationBindingV1Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		var boundRaw []byte
		if path == transitiveMasterSourceVerificationBindingV1Workflow {
			boundRaw = event176CapabilityReadFile(t, root, path)
		} else {
			boundRaw = event176GitFileBytes(t, root, bindingRef, path)
		}
		if !event176CapabilityValidSHA256(want) || transitiveMasterSourceVerificationBindingV1SHA256(boundRaw) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, transitiveMasterSourceVerificationBindingV1Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, transitiveMasterSourceVerificationBindingV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-transitive-master-source-verification-selection-trusted-transitive-master-source-binding-blockade-v1-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") ||
		!strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != transitiveMasterSourceVerificationBindingV1PredHash {
		t.Fatal("transitive-master-source-verification receipt sequencing drifted")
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
	if err := strictRepairExactKeys(files, transitiveMasterSourceVerificationBindingV1Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range transitiveMasterSourceVerificationBindingV1Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || transitiveMasterSourceVerificationBindingV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, transitiveMasterSourceVerificationBindingV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range transitiveMasterSourceVerificationBindingV1LaneKeys {
		switch key {
		case "event182_authorized", "game_or_mo2_access_authorized", "operational_capacity_consumption_authorized", "production_merge_authorized", "public_release_authorized", "public_snapshot_authorized", "runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized", "windows_race_pass_claimed", "windows_race_tests_executed":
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

func TestPostEvent181TransitiveMasterSourceVerificationSelectionTrustedTransitiveMasterSourceBindingBlockadeV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, transitiveMasterSourceVerificationBindingV1Contract)
	for name, candidate := range map[string][]byte{
		"duplicate":  []byte(strings.Replace(string(raw), "\"schema_version\":", "\"schema_version\":\"duplicate\",\"schema_version\":", 1)),
		"unknown":    []byte(strings.Replace(string(raw), "\"schema_version\":", "\"unknown\":false,\"schema_version\":", 1)),
		"case alias": []byte(strings.Replace(string(raw), "\"schema_version\":", "\"Schema_Version\":\"alias\",\"schema_version\":", 1)),
	} {
		if _, err := strictRepairObject(candidate, transitiveMasterSourceVerificationBindingV1ContractKeys); err == nil {
			t.Fatalf("%s JSON admitted", name)
		}
	}
}

func transitiveMasterSourceVerificationBindingV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", transitiveMasterSourceVerificationBindingV1Pred))
	if len(predTouches) != 1 || predTouches[0] != transitiveMasterSourceVerificationBindingV1PredHead {
		t.Fatal("transitive-master-source-binding predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", transitiveMasterSourceVerificationBindingV1Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("transitive-master-source-verification workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(parents) != 2 || parents[1] != predTouches[0] {
		t.Fatal("transitive-master-source-verification routing parent drifted")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != transitiveMasterSourceVerificationBindingV1Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", transitiveMasterSourceVerificationBindingV1Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("transitive-master-source-verification receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents = strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != transitiveMasterSourceVerificationBindingV1Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents = strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), transitiveMasterSourceVerificationBindingV1Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func transitiveMasterSourceVerificationBindingV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
