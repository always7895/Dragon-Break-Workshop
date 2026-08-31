package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

const (
	transitiveMasterSourceBindingV1Contract = "config/post-event181-transitive-master-source-binding-selection-trusted-transitive-master-requirements-blockade-v1-contract.json"
	transitiveMasterSourceBindingV1Receipt  = "config/post-event181-transitive-master-source-binding-selection-trusted-transitive-master-requirements-blockade-v1-validation-receipt.json"
	transitiveMasterSourceBindingV1Workflow = ".github/workflows/pr-post-event181-transitive-master-source-binding-selection-trusted-transitive-master-requirements-blockade-v1-self-hosted-validation.yml"
	transitiveMasterSourceBindingV1Test     = "internal/projectgovernance/post_event181_transitive_master_source_binding_selection_trusted_transitive_master_requirements_blockade_v1_test.go"
	transitiveMasterSourceBindingV1Source   = "internal/transitivemastersourcebinding/selection_trusted_transitive_master_requirements_transitive_master_source_binding_blockade.go"
	transitiveMasterSourceBindingV1SourceT  = "internal/transitivemastersourcebinding/selection_trusted_transitive_master_requirements_transitive_master_source_binding_blockade_test.go"
	transitiveMasterSourceBindingV1Pred     = "config/post-event181-transitive-master-requirements-selection-trusted-transitive-master-review-blockade-v1-validation-receipt.json"
	transitiveMasterSourceBindingV1PredHash = "75C42D95338BC2ECC1AA3E178E0A1CA04F18635CEA35DAD636D0920DD94D2EA5"
)

var transitiveMasterSourceBindingV1Implementation = []string{
	transitiveMasterSourceBindingV1Contract,
	transitiveMasterSourceBindingV1Source,
	transitiveMasterSourceBindingV1SourceT,
	transitiveMasterSourceBindingV1Test,
}

var transitiveMasterSourceBindingV1ContractKeys = []string{
	"authority_widened_transitive_master_requirements_blockade_rejected",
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
	"transitive_master_requirements_blockade_binding_identity_required",
	"full_repository_regression_required",
	"game_or_mo2_access_authorized",
	"gap_item",
	"go_mod_verify_required",
	"go_vet_required",
	"governance_test_path",
	"historical_transitivemastersourcebinding_build_api_unchanged_required",
	"implementation_paths",
	"missing_or_drifted_transitive_master_requirements_blockade_rejected",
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
	"selection_trusted_transitive_master_requirements_blockade_required",
	"self_hosted_codeql_sarif_required",
	"source_promotion_authorized",
	"status",
	"transitive_master_requirements_and_source_review_document_ingestion_review_coverage_requirements_and_source_identity_verification_limit_binding_build_emission_staged_source_bytes_verification_and_external_master_resolution_authority_denied_required",
	"upstream_selection_trust_lineage_identity_required",
	"utf16_secret_scan_required",
	"utf8_secret_scan_required",
	"workflow_path",
}

var transitiveMasterSourceBindingV1ReceiptKeys = []string{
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

var transitiveMasterSourceBindingV1LaneKeys = []string{
	"authority_widened_transitive_master_requirements_blockade_rejection",
	"canonical_formatting",
	"clean_tree",
	"codeql_sarif",
	"event182_authorized",
	"exact_contract_top_level_fields",
	"exact_head_checkout",
	"exact_receipt_top_level_fields",
	"exact_safety_boundary",
	"exact_validation_lanes",
	"transitive_master_requirements_blockade_binding_identity",
	"full_repository_regression_without_receipt_test_skips",
	"game_or_mo2_access_authorized",
	"go_mod_verify",
	"go_vet",
	"historical_transitivemastersourcebinding_build_api_continuity",
	"legacy_3000_5000_scale_continuity",
	"missing_or_drifted_transitive_master_requirements_blockade_rejection",
	"operational_capacity_consumption_authorized",
	"predecessor_receipt_continuity",
	"production_merge_authorized",
	"public_release_authorized",
	"public_snapshot_authorized",
	"read_only_hardware_validation",
	"reproducible_windows_runtime_identity",
	"runtime_execution_capture_or_mutation_authority_granted",
	"scheme_b_isolation",
	"selection_trusted_transitive_master_requirements_blockade",
	"source_promotion_authorized",
	"transitive_master_requirements_and_source_review_document_ingestion_review_coverage_requirements_and_source_identity_verification_limit_binding_build_emission_staged_source_bytes_verification_and_external_master_resolution_authority_denied",
	"upstream_selection_trust_lineage_identity",
	"utf16_secret_scan",
	"utf8_secret_scan",
	"windows_race",
	"windows_race_pass_claimed",
	"windows_race_tests_executed",
}

func TestPostEvent181TransitiveMasterSourceBindingSelectionTrustedTransitiveMasterRequirementsBlockadeV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, transitiveMasterSourceBindingV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, transitiveMasterSourceBindingV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-transitive-master-source-binding-selection-trusted-transitive-master-requirements-blockade-v1-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_TRANSITIVE_MASTER_SOURCE_BINDING_SELECTION_TRUSTED_TRANSITIVE_MASTER_REQUIREMENTS_BLOCKADE_V1" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") || !strictRepairBool(contract, "read_only") ||
		strictRepairBool(contract, "consumes_event_identity") ||
		strictRepairString(contract, "gap_item") != "TRANSITIVE_MASTER_SOURCE_BINDING_SELECTION_TRUSTED_TRANSITIVE_MASTER_REQUIREMENTS_BLOCKADE_V1" {
		t.Fatal("transitive-master-source-binding checkpoint identity drifted")
	}
	for _, key := range []string{
		"selection_trusted_transitive_master_requirements_blockade_required",
		"transitive_master_requirements_blockade_binding_identity_required",
		"missing_or_drifted_transitive_master_requirements_blockade_rejected",
		"authority_widened_transitive_master_requirements_blockade_rejected",
		"historical_transitivemastersourcebinding_build_api_unchanged_required",
		"transitive_master_requirements_and_source_review_document_ingestion_review_coverage_requirements_and_source_identity_verification_limit_binding_build_emission_staged_source_bytes_verification_and_external_master_resolution_authority_denied_required",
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
			t.Fatalf("transitive-master-source-binding control disabled: %s", key)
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
			t.Fatalf("transitive-master-source-binding authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, transitiveMasterSourceBindingV1Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, transitiveMasterSourceBindingV1Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != transitiveMasterSourceBindingV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != transitiveMasterSourceBindingV1PredHash ||
		transitiveMasterSourceBindingV1SHA256(event176CapabilityReadFile(t, root, transitiveMasterSourceBindingV1Pred)) != transitiveMasterSourceBindingV1PredHash ||
		strictRepairString(contract, "workflow_path") != transitiveMasterSourceBindingV1Workflow ||
		strictRepairString(contract, "governance_test_path") != transitiveMasterSourceBindingV1Test {
		t.Fatal("transitive-master-source-binding predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{transitiveMasterSourceBindingV1Workflow, transitiveMasterSourceBindingV1Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || transitiveMasterSourceBindingV1SHA256(event176CapabilityReadFile(t, root, path)) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}

	if _, err := os.Stat(filepath.Join(root, filepath.FromSlash(transitiveMasterSourceBindingV1Receipt))); os.IsNotExist(err) {
		return
	} else if err != nil {
		t.Fatal(err)
	}
	receiptRaw := event176CapabilityReadFile(t, root, transitiveMasterSourceBindingV1Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, transitiveMasterSourceBindingV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-transitive-master-source-binding-selection-trusted-transitive-master-requirements-blockade-v1-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") ||
		!strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != transitiveMasterSourceBindingV1PredHash {
		t.Fatal("transitive-master-source-binding receipt sequencing drifted")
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
	if err := strictRepairExactKeys(files, transitiveMasterSourceBindingV1Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range transitiveMasterSourceBindingV1Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || transitiveMasterSourceBindingV1SHA256(event176CapabilityReadFile(t, root, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, transitiveMasterSourceBindingV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range transitiveMasterSourceBindingV1LaneKeys {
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

func TestPostEvent181TransitiveMasterSourceBindingSelectionTrustedTransitiveMasterRequirementsBlockadeV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, transitiveMasterSourceBindingV1Contract)
	if _, err := strictRepairObject(append(raw, []byte("\n{}")...), transitiveMasterSourceBindingV1ContractKeys); err == nil {
		t.Fatal("trailing JSON admitted")
	}
	duplicate := []byte(strings.Replace(string(raw), "\"status\": \"VALIDATION_REQUIRED\",", "\"status\": \"VALIDATION_REQUIRED\",\\n  \"status\": \"VALIDATION_REQUIRED\",", 1))
	if _, err := strictRepairObject(duplicate, transitiveMasterSourceBindingV1ContractKeys); err == nil {
		t.Fatal("duplicate contract key admitted")
	}
	unknown := []byte(strings.Replace(string(raw), "\"canonical_formatting_required\": true", "\"unexpected_field\": false,\\n  \"canonical_formatting_required\": true", 1))
	if _, err := strictRepairObject(unknown, transitiveMasterSourceBindingV1ContractKeys); err == nil {
		t.Fatal("unknown contract key admitted")
	}
}

func transitiveMasterSourceBindingV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
