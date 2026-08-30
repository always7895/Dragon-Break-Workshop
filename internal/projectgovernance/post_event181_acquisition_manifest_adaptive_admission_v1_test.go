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
	acquisitionManifestAdaptiveAdmissionV1Contract = "config/post-event181-acquisition-manifest-adaptive-admission-v1-contract.json"
	acquisitionManifestAdaptiveAdmissionV1Receipt  = "config/post-event181-acquisition-manifest-adaptive-admission-v1-validation-receipt.json"
	acquisitionManifestAdaptiveAdmissionV1Workflow = ".github/workflows/pr-post-event181-acquisition-manifest-adaptive-admission-v1-self-hosted-validation.yml"
	acquisitionManifestAdaptiveAdmissionV1Test     = "internal/projectgovernance/post_event181_acquisition_manifest_adaptive_admission_v1_test.go"
	acquisitionManifestAdaptiveAdmissionV1Source   = "internal/acquisitionmanifest/adaptive_trusted_manifest.go"
	acquisitionManifestAdaptiveAdmissionV1SourceT  = "internal/acquisitionmanifest/adaptive_trusted_manifest_test.go"
	acquisitionManifestAdaptiveAdmissionV1Pred     = "config/post-event181-development-guidance-lineage-sync-v3-validation-receipt.json"
	acquisitionManifestAdaptiveAdmissionV1PredHead = "535cc41a6c8826cedcc839820d16031536faa0a7"
	acquisitionManifestAdaptiveAdmissionV1PredHash = "FA569EE91962F448C7BE0F2EA0D7C37189C376DE191E0BB119096F5FA68D90DF"
)

var acquisitionManifestAdaptiveAdmissionV1Implementation = []string{
	acquisitionManifestAdaptiveAdmissionV1Contract,
	acquisitionManifestAdaptiveAdmissionV1Source,
	acquisitionManifestAdaptiveAdmissionV1SourceT,
	acquisitionManifestAdaptiveAdmissionV1Test,
}

var acquisitionManifestAdaptiveAdmissionV1ContractKeys = []string{
	"ambiguous_or_duplicate_json_rejected", "bound_file_sha256", "canonical_gap_register_issue", "capture_authority_granted",
	"consumes_event_identity", "development_only", "event182_authorized",
	"exact_admission_proposal_selection_manifest_and_evaluation_identity_required", "exact_contract_top_level_fields_required",
	"exact_receipt_top_level_fields_required", "exact_safety_boundary_required", "exact_validation_lanes_required",
	"execution_authority_granted", "full_repository_regression_required", "game_or_mo2_access_authorized",
	"gap_item", "go_mod_verify_required", "go_vet_required", "governance_test_path", "implementation_paths",
	"legacy_and_adaptive_selection_drift_rejected", "mutation_authority_granted", "operational_capacity_consumption_authorized",
	"planning_only", "predecessor_receipt_path", "predecessor_receipt_sha256", "production_merge_authorized",
	"public_release_authorized", "public_release_boundary", "read_only", "read_only_hardware_validation_required",
	"receipt_head_revalidation_required", "receipt_only_child_required",
	"reproducible_windows_runtime_identity_required", "runtime_execution_capture_or_mutation_authority_denied_required",
	"safety_boundary", "schema_version", "scope", "self_hosted_codeql_sarif_required", "source_promotion_authorized",
	"status", "adaptive_trusted_admission_required", "acquisition_manifest_binding_identity_required", "unvalidated_adaptive_admission_rejected",
	"utf16_secret_scan_required", "utf8_secret_scan_required", "workflow_path",
}

var acquisitionManifestAdaptiveAdmissionV1ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary",
	"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation",
	"safety_boundary", "schema_version", "scope", "source_promotion_authorized", "status", "validation_lanes",
}

var acquisitionManifestAdaptiveAdmissionV1LaneKeys = []string{
	"ambiguous_or_duplicate_json_rejection", "canonical_formatting", "clean_tree", "codeql_sarif", "event182_authorized",
	"exact_admission_proposal_selection_manifest_and_evaluation_identity", "exact_contract_top_level_fields", "exact_head_checkout",
	"exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized",
	"go_mod_verify", "go_vet", "legacy_3000_5000_scale_continuity",
	"legacy_and_adaptive_selection_drift_rejection", "operational_capacity_consumption_authorized",
	"predecessor_receipt_continuity", "production_merge_authorized", "public_release_authorized",
	"public_snapshot_authorized", "read_only_hardware_validation",
	"reproducible_windows_runtime_identity", "runtime_execution_capture_or_mutation_authority_denied",
	"runtime_execution_capture_or_mutation_authority_granted", "scheme_b_isolation", "source_promotion_authorized",
	"adaptive_trusted_admission", "acquisition_manifest_binding_identity", "unvalidated_adaptive_admission_rejection",
	"utf16_secret_scan", "utf8_secret_scan", "windows_race", "windows_race_pass_claimed", "windows_race_tests_executed",
}

func TestPostEvent181AcquisitionManifestAdaptiveAdmissionV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := acquisitionManifestAdaptiveAdmissionV1Topology(t, root)
	raw := event176GitFileBytes(t, root, bindingRef, acquisitionManifestAdaptiveAdmissionV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, acquisitionManifestAdaptiveAdmissionV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-acquisition-manifest-adaptive-admission-v1-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_ACQUISITION_MANIFEST_ADAPTIVE_ADMISSION_V1" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "ACQUISITION_MANIFEST_ADAPTIVE_ADMISSION_V1" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" {
		t.Fatal("acquisition manifest adaptive admission checkpoint identity drifted")
	}
	for _, key := range []string{
		"ambiguous_or_duplicate_json_rejected", "unvalidated_adaptive_admission_rejected",
		"adaptive_trusted_admission_required", "acquisition_manifest_binding_identity_required",
		"exact_admission_proposal_selection_manifest_and_evaluation_identity_required", "legacy_and_adaptive_selection_drift_rejected",
		"runtime_execution_capture_or_mutation_authority_denied_required", "exact_contract_top_level_fields_required",
		"exact_receipt_top_level_fields_required", "exact_validation_lanes_required", "exact_safety_boundary_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required",
		"utf16_secret_scan_required", "reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("acquisition manifest adaptive admission control disabled: %s", key)
		}
	}
	for _, key := range []string{"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if strictRepairBool(contract, key) {
			t.Fatalf("acquisition manifest adaptive admission authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, acquisitionManifestAdaptiveAdmissionV1Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, acquisitionManifestAdaptiveAdmissionV1Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != acquisitionManifestAdaptiveAdmissionV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != acquisitionManifestAdaptiveAdmissionV1PredHash ||
		acquisitionManifestAdaptiveAdmissionV1SHA256(event176CapabilityReadFile(t, root, acquisitionManifestAdaptiveAdmissionV1Pred)) != acquisitionManifestAdaptiveAdmissionV1PredHash ||
		strictRepairString(contract, "workflow_path") != acquisitionManifestAdaptiveAdmissionV1Workflow ||
		strictRepairString(contract, "governance_test_path") != acquisitionManifestAdaptiveAdmissionV1Test {
		t.Fatal("acquisition manifest adaptive admission predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{acquisitionManifestAdaptiveAdmissionV1Workflow, acquisitionManifestAdaptiveAdmissionV1Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || acquisitionManifestAdaptiveAdmissionV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, acquisitionManifestAdaptiveAdmissionV1Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, acquisitionManifestAdaptiveAdmissionV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-acquisition-manifest-adaptive-admission-v1-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != acquisitionManifestAdaptiveAdmissionV1PredHash {
		t.Fatal("acquisition manifest adaptive admission receipt sequencing drifted")
	}
	for _, key := range []string{"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("receipt authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))
	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, acquisitionManifestAdaptiveAdmissionV1Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range acquisitionManifestAdaptiveAdmissionV1Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || acquisitionManifestAdaptiveAdmissionV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, acquisitionManifestAdaptiveAdmissionV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range acquisitionManifestAdaptiveAdmissionV1LaneKeys {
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

func TestPostEvent181AcquisitionManifestAdaptiveAdmissionV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, acquisitionManifestAdaptiveAdmissionV1Contract)
	for name, candidate := range map[string][]byte{
		"duplicate":  []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1)),
		"unknown":    []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
		"case alias": []byte(strings.Replace(string(raw), `"schema_version":`, `"Schema_Version":"alias","schema_version":`, 1)),
	} {
		if _, err := strictRepairObject(candidate, acquisitionManifestAdaptiveAdmissionV1ContractKeys); err == nil {
			t.Fatalf("%s JSON admitted", name)
		}
	}
}

func acquisitionManifestAdaptiveAdmissionV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", acquisitionManifestAdaptiveAdmissionV1Pred))
	if len(predTouches) != 1 || predTouches[0] != acquisitionManifestAdaptiveAdmissionV1PredHead {
		t.Fatal("acquisition manifest adaptive admission predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", acquisitionManifestAdaptiveAdmissionV1Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("acquisition manifest adaptive admission workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predTouches[0] {
		t.Fatal("acquisition manifest adaptive admission routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != acquisitionManifestAdaptiveAdmissionV1Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", acquisitionManifestAdaptiveAdmissionV1Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("acquisition manifest adaptive admission receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != acquisitionManifestAdaptiveAdmissionV1Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), acquisitionManifestAdaptiveAdmissionV1Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func acquisitionManifestAdaptiveAdmissionV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
