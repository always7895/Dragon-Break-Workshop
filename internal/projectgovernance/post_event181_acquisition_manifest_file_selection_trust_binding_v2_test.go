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
	acquisitionManifestFileSelectionTrustBindingV2Contract = "config/post-event181-acquisition-manifest-file-selection-trust-binding-v2-contract.json"
	acquisitionManifestFileSelectionTrustBindingV2Receipt  = "config/post-event181-acquisition-manifest-file-selection-trust-binding-v2-validation-receipt.json"
	acquisitionManifestFileSelectionTrustBindingV2Workflow = ".github/workflows/pr-post-event181-acquisition-manifest-file-selection-trust-binding-v2-self-hosted-validation.yml"
	acquisitionManifestFileSelectionTrustBindingV2Test     = "internal/projectgovernance/post_event181_acquisition_manifest_file_selection_trust_binding_v2_test.go"
	acquisitionManifestFileSelectionTrustBindingV2Source   = "internal/acquisitionmanifest/adaptive_selection_trusted_manifest.go"
	acquisitionManifestFileSelectionTrustBindingV2SourceT  = "internal/acquisitionmanifest/adaptive_selection_trusted_manifest_test.go"
	acquisitionManifestFileSelectionTrustBindingV2Pred     = "config/post-event181-quarantine-download-execution-blockade-v2-validation-receipt.json"
	acquisitionManifestFileSelectionTrustBindingV2PredHead = "f86496c16d467259b4109c04cba91b7cc87b4c0a"
	acquisitionManifestFileSelectionTrustBindingV2PredHash = "129E9F64F30D705762765945F2AB48AEAFE540BCCDA3638A4D55B7C3FF12BC0B"
)

var acquisitionManifestFileSelectionTrustBindingV2Implementation = []string{
	acquisitionManifestFileSelectionTrustBindingV2Contract,
	acquisitionManifestFileSelectionTrustBindingV2Source,
	acquisitionManifestFileSelectionTrustBindingV2SourceT,
	acquisitionManifestFileSelectionTrustBindingV2Test,
}

var acquisitionManifestFileSelectionTrustBindingV2ContractKeys = []string{
	"adaptive_trusted_manifest_required", "authority_widened_file_selection_trust_rejected", "bound_file_sha256",
	"canonical_gap_register_issue", "capture_authority_granted", "consumes_event_identity", "development_only",
	"event182_authorized", "execution_authority_granted", "exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
	"exact_safety_boundary_required", "exact_validation_lanes_required", "file_selection_evidence_trust_binding_required",
	"file_selection_trust_binding_identity_required", "file_selection_trust_evaluation_identity_required",
	"full_repository_regression_required", "game_or_mo2_access_authorized", "gap_item", "go_mod_verify_required",
	"go_vet_required", "governance_test_path", "historical_adaptive_manifest_api_unchanged_required", "implementation_paths",
	"missing_or_untrusted_file_selection_trust_rejected", "mutation_authority_granted",
	"operational_capacity_consumption_authorized", "planning_only", "predecessor_receipt_path",
	"predecessor_receipt_sha256", "production_merge_authorized", "public_release_authorized", "public_release_boundary",
	"read_only", "read_only_hardware_validation_required", "receipt_head_revalidation_required", "receipt_only_child_required",
	"reproducible_windows_runtime_identity_required", "runtime_execution_capture_or_mutation_authority_denied_required",
	"safety_boundary", "schema_version", "scope", "self_hosted_codeql_sarif_required", "source_promotion_authorized",
	"status", "utf16_secret_scan_required", "utf8_secret_scan_required", "workflow_path",
}

var acquisitionManifestFileSelectionTrustBindingV2ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary",
	"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation",
	"safety_boundary", "schema_version", "scope", "source_promotion_authorized", "status", "validation_lanes",
}

var acquisitionManifestFileSelectionTrustBindingV2LaneKeys = []string{
	"adaptive_trusted_manifest", "authority_widened_file_selection_trust_rejection", "canonical_formatting", "clean_tree",
	"codeql_sarif", "event182_authorized", "exact_contract_top_level_fields", "exact_head_checkout",
	"exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
	"file_selection_evidence_trust_binding", "file_selection_trust_binding_identity",
	"file_selection_trust_evaluation_identity", "full_repository_regression_without_receipt_test_skips",
	"game_or_mo2_access_authorized", "go_mod_verify", "go_vet", "historical_adaptive_manifest_api_continuity",
	"legacy_3000_5000_scale_continuity", "missing_or_untrusted_file_selection_trust_rejection",
	"operational_capacity_consumption_authorized", "predecessor_receipt_continuity", "production_merge_authorized",
	"public_release_authorized", "public_snapshot_authorized", "read_only_hardware_validation",
	"reproducible_windows_runtime_identity", "runtime_execution_capture_or_mutation_authority_denied",
	"runtime_execution_capture_or_mutation_authority_granted", "scheme_b_isolation", "source_promotion_authorized",
	"utf16_secret_scan", "utf8_secret_scan", "windows_race", "windows_race_pass_claimed", "windows_race_tests_executed",
}

func TestPostEvent181AcquisitionManifestFileSelectionTrustBindingV2ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := acquisitionManifestFileSelectionTrustBindingV2Topology(t, root)
	raw := event176GitFileBytes(t, root, bindingRef, acquisitionManifestFileSelectionTrustBindingV2Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, acquisitionManifestFileSelectionTrustBindingV2ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-acquisition-manifest-file-selection-trust-binding-v2-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_ACQUISITION_MANIFEST_FILE_SELECTION_TRUST_BINDING_V2" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "ACQUISITION_MANIFEST_FILE_SELECTION_TRUST_BINDING_V2" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" {
		t.Fatal("acquisition manifest file-selection trust binding checkpoint identity drifted")
	}
	for _, key := range []string{
		"adaptive_trusted_manifest_required", "file_selection_evidence_trust_binding_required",
		"file_selection_trust_binding_identity_required", "file_selection_trust_evaluation_identity_required",
		"missing_or_untrusted_file_selection_trust_rejected", "authority_widened_file_selection_trust_rejected",
		"historical_adaptive_manifest_api_unchanged_required",
		"runtime_execution_capture_or_mutation_authority_denied_required", "exact_contract_top_level_fields_required",
		"exact_receipt_top_level_fields_required", "exact_validation_lanes_required", "exact_safety_boundary_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required",
		"utf16_secret_scan_required", "reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("acquisition manifest file-selection trust control disabled: %s", key)
		}
	}
	for _, key := range []string{"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if strictRepairBool(contract, key) {
			t.Fatalf("acquisition manifest file-selection trust authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, acquisitionManifestFileSelectionTrustBindingV2Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, acquisitionManifestFileSelectionTrustBindingV2Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != acquisitionManifestFileSelectionTrustBindingV2Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != acquisitionManifestFileSelectionTrustBindingV2PredHash ||
		acquisitionManifestFileSelectionTrustBindingV2SHA256(event176CapabilityReadFile(t, root, acquisitionManifestFileSelectionTrustBindingV2Pred)) != acquisitionManifestFileSelectionTrustBindingV2PredHash ||
		strictRepairString(contract, "workflow_path") != acquisitionManifestFileSelectionTrustBindingV2Workflow ||
		strictRepairString(contract, "governance_test_path") != acquisitionManifestFileSelectionTrustBindingV2Test {
		t.Fatal("acquisition manifest file-selection trust predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{acquisitionManifestFileSelectionTrustBindingV2Workflow, acquisitionManifestFileSelectionTrustBindingV2Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || acquisitionManifestFileSelectionTrustBindingV2SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, acquisitionManifestFileSelectionTrustBindingV2Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, acquisitionManifestFileSelectionTrustBindingV2ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-acquisition-manifest-file-selection-trust-binding-v2-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != acquisitionManifestFileSelectionTrustBindingV2PredHash {
		t.Fatal("acquisition manifest file-selection trust receipt sequencing drifted")
	}
	for _, key := range []string{"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("receipt authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))
	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, acquisitionManifestFileSelectionTrustBindingV2Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range acquisitionManifestFileSelectionTrustBindingV2Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || acquisitionManifestFileSelectionTrustBindingV2SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, acquisitionManifestFileSelectionTrustBindingV2LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range acquisitionManifestFileSelectionTrustBindingV2LaneKeys {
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

func TestPostEvent181AcquisitionManifestFileSelectionTrustBindingV2RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, acquisitionManifestFileSelectionTrustBindingV2Contract)
	for name, candidate := range map[string][]byte{
		"duplicate":  []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1)),
		"unknown":    []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
		"case alias": []byte(strings.Replace(string(raw), `"schema_version":`, `"Schema_Version":"alias","schema_version":`, 1)),
	} {
		if _, err := strictRepairObject(candidate, acquisitionManifestFileSelectionTrustBindingV2ContractKeys); err == nil {
			t.Fatalf("%s JSON admitted", name)
		}
	}
}

func acquisitionManifestFileSelectionTrustBindingV2Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", acquisitionManifestFileSelectionTrustBindingV2Pred))
	if len(predTouches) != 1 || predTouches[0] != acquisitionManifestFileSelectionTrustBindingV2PredHead {
		t.Fatal("acquisition manifest file-selection trust predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", acquisitionManifestFileSelectionTrustBindingV2Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("acquisition manifest file-selection trust workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predTouches[0] {
		t.Fatal("acquisition manifest file-selection trust routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != acquisitionManifestFileSelectionTrustBindingV2Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", acquisitionManifestFileSelectionTrustBindingV2Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("acquisition manifest file-selection trust receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != acquisitionManifestFileSelectionTrustBindingV2Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), acquisitionManifestFileSelectionTrustBindingV2Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func acquisitionManifestFileSelectionTrustBindingV2SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
