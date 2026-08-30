package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"
)

const (
	localizationIDV7Contract = "config/post-event181-localization-id-canonical-uniqueness-v7-contract.json"
	localizationIDV7Receipt  = "config/post-event181-localization-id-canonical-uniqueness-v7-validation-receipt.json"
	localizationIDV7Workflow = ".github/workflows/pr-post-event181-localization-id-canonical-uniqueness-v7-self-hosted-validation.yml"
	localizationIDV7Test     = "internal/projectgovernance/post_event181_localization_id_canonical_uniqueness_v7_test.go"
	localizationIDV7Source   = "internal/localizationcoverage/coverage.go"
	localizationIDV7SourceT  = "internal/localizationcoverage/id_canonical_uniqueness_test.go"
	localizationIDV7Pred     = "config/post-event181-canary-review-evidence-trust-v1-validation-receipt.json"
	localizationIDV7PredHash = "7905FE7A285D6DC0D2ACEED9D3A24B5C7E308574671F16FCE3699F65FA26F5C7"
)

var localizationIDV7Implementation = []string{
	localizationIDV7Contract,
	localizationIDV7Source,
	localizationIDV7SourceT,
	localizationIDV7Test,
}

var localizationIDV7ContractKeys = []string{
	"bound_file_sha256", "canonical_gap_register_issue", "capture_authority_granted",
	"case_fold_equivalent_localization_id_rejection_required", "consumes_event_identity", "development_only",
	"event182_authorized", "exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
	"exact_safety_boundary_required", "exact_validation_lanes_required", "execution_authority_granted",
	"full_repository_regression_required", "game_or_mo2_access_authorized", "gap_item", "go_mod_verify_required",
	"go_vet_required", "governance_test_path", "implementation_paths", "localization_json_admission_continuity_required",
	"mutation_authority_granted", "non_canonical_localization_id_rejection_required",
	"operational_capacity_consumption_authorized", "planning_only", "predecessor_actions_chronology_required",
	"predecessor_receipt_path", "predecessor_receipt_sha256", "production_merge_authorized",
	"public_release_authorized", "public_release_boundary", "read_only", "read_only_hardware_validation_required",
	"receipt_head_revalidation_required", "receipt_only_child_required", "reproducible_windows_runtime_identity_required",
	"safety_boundary", "schema_version", "scope", "self_hosted_codeql_sarif_required", "source_promotion_authorized",
	"status", "utf16_secret_scan_required", "utf8_secret_scan_required", "workflow_path",
}

var localizationIDV7ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary",
	"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation",
	"safety_boundary", "schema_version", "scope", "source_promotion_authorized", "status", "validation_lanes",
}

var localizationIDV7LaneKeys = []string{
	"canonical_formatting", "case_fold_equivalent_localization_id_rejection", "clean_tree", "codeql_sarif",
	"event182_authorized", "exact_contract_top_level_fields", "exact_head_checkout", "exact_receipt_top_level_fields",
	"exact_safety_boundary", "exact_validation_lanes", "full_repository_regression_without_receipt_test_skips",
	"game_or_mo2_access_authorized", "go_mod_verify", "go_vet", "legacy_3000_5000_scale_continuity",
	"localization_json_admission_continuity", "non_canonical_localization_id_rejection",
	"operational_capacity_consumption_authorized", "predecessor_receipt_continuity", "production_merge_authorized",
	"public_release_authorized", "public_snapshot_authorized", "read_only_hardware_validation",
	"reproducible_windows_runtime_identity", "scheme_b_isolation", "source_promotion_authorized",
	"utf16_secret_scan", "utf8_secret_scan", "windows_race", "windows_race_pass_claimed", "windows_race_tests_executed",
}

func TestPostEvent181LocalizationIDCanonicalUniquenessV7ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, localizationIDV7Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, localizationIDV7ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-localization-id-canonical-uniqueness-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_LOCALIZATION_ID_CANONICAL_UNIQUENESS_V7" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" || strictRepairString(contract, "gap_item") != "LOCALIZATION_COMPLETENESS" {
		t.Fatal("localization ID canonical uniqueness V7 identity drifted")
	}
	for _, key := range []string{
		"non_canonical_localization_id_rejection_required", "case_fold_equivalent_localization_id_rejection_required",
		"localization_json_admission_continuity_required", "predecessor_actions_chronology_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required", "exact_safety_boundary_required", "full_repository_regression_required",
		"go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("required control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted",
		"capture_authority_granted", "mutation_authority_granted", "event182_authorized", "production_merge_authorized",
		"public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, localizationIDV7Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, localizationIDV7Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != localizationIDV7Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != localizationIDV7PredHash ||
		localizationIDV7SHA256(event176CapabilityReadFile(t, root, localizationIDV7Pred)) != localizationIDV7PredHash ||
		strictRepairString(contract, "workflow_path") != localizationIDV7Workflow ||
		strictRepairString(contract, "governance_test_path") != localizationIDV7Test {
		t.Fatal("predecessor or checkpoint path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	if err := strictRepairExactKeys(bound, []string{localizationIDV7Workflow}); err != nil {
		t.Fatal(err)
	}
	wantWorkflow := strictRepairString(bound, localizationIDV7Workflow)
	if !event176CapabilityValidSHA256(wantWorkflow) || localizationIDV7SHA256(event176CapabilityReadFile(t, root, localizationIDV7Workflow)) != wantWorkflow {
		t.Fatal("workflow SHA-256 binding drifted")
	}

	if _, err := os.Stat(filepath.Join(root, localizationIDV7Receipt)); os.IsNotExist(err) {
		return
	} else if err != nil {
		t.Fatal(err)
	}
	receiptRaw := event176CapabilityReadFile(t, root, localizationIDV7Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, localizationIDV7ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-localization-id-canonical-uniqueness-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		!strictRepairBool(receipt, "non_self_validating_receipt") || strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != localizationIDV7PredHash {
		t.Fatal("receipt sequencing or identity drifted")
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
	if err := strictRepairExactKeys(files, localizationIDV7Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range localizationIDV7Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || localizationIDV7SHA256(event176CapabilityReadFile(t, root, path)) != want {
			t.Fatalf("implementation SHA-256 binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, localizationIDV7LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range localizationIDV7LaneKeys {
		switch key {
		case "event182_authorized", "game_or_mo2_access_authorized", "operational_capacity_consumption_authorized",
			"production_merge_authorized", "public_release_authorized", "public_snapshot_authorized", "source_promotion_authorized",
			"windows_race_pass_claimed", "windows_race_tests_executed":
			if strictRepairBool(lanes, key) {
				t.Fatalf("receipt lane widened: %s", key)
			}
		case "windows_race":
			if strictRepairString(lanes, key) != "BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN" {
				t.Fatal("Windows race status drifted")
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("receipt lane %s is not PASS", key)
			}
		}
	}
}

func TestPostEvent181LocalizationIDCanonicalUniquenessV7RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, localizationIDV7Contract)
	cases := map[string][]byte{
		"duplicate":  []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1)),
		"unknown":    []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
		"case alias": []byte(strings.Replace(string(raw), `"schema_version":`, `"Schema_Version":"alias","schema_version":`, 1)),
	}
	for name, candidate := range cases {
		if _, err := strictRepairObject(candidate, localizationIDV7ContractKeys); err == nil {
			t.Fatalf("%s JSON admitted", name)
		}
	}
}

func localizationIDV7SHA256(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
