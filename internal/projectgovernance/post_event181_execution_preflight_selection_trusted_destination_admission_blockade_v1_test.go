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
	executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Contract = "config/post-event181-execution-preflight-selection-trusted-destination-admission-blockade-v1-contract.json"
	executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Receipt  = "config/post-event181-execution-preflight-selection-trusted-destination-admission-blockade-v1-validation-receipt.json"
	executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Workflow = ".github/workflows/pr-post-event181-execution-preflight-selection-trusted-destination-admission-blockade-v1-self-hosted-validation.yml"
	executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Test     = "internal/projectgovernance/post_event181_execution_preflight_selection_trusted_destination_admission_blockade_v1_test.go"
	executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Source   = "internal/executionpreflight/selection_trusted_execution_preflight_blockade.go"
	executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1SourceT  = "internal/executionpreflight/selection_trusted_execution_preflight_blockade_test.go"
	executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Pred     = "config/post-event181-destination-admission-selection-trusted-materialization-plan-blockade-v1-validation-receipt.json"
	executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1PredHead = "e52d248c91703f5a7ac87c248811976910f5130b"
	executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1PredHash = "B8D184F22E6E0C1A26D50C7812FA37FA4B9476B1575779A7FF4A8CF57D5CE44B"
)

var executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Implementation = []string{
	executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Contract,
	executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Source,
	executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1SourceT,
	executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Test,
}

var executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1ContractKeys = []string{
	"acquisition_manifest_document_identity_required", "adaptive_trusted_plan_binding_identity_required", "authority_widened_destination_admission_blockade_rejected",
	"bound_file_sha256", "canonical_download_plan_bytes_required", "canonical_gap_register_issue", "capture_authority_granted", "consumes_event_identity",
	"destination_admission_blockade_binding_identity_required", "development_only", "download_execution_blockade_binding_identity_required", "download_plan_document_identity_required",
	"event182_authorized", "exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required", "exact_safety_boundary_required", "exact_validation_lanes_required",
	"execution_authority_granted", "execution_preflight_document_ingestion_staging_traversal_and_filesystem_authority_denied_required",
	"file_selection_evidence_trust_binding_identity_required", "full_repository_regression_required", "game_or_mo2_access_authorized", "gap_item",
	"go_mod_verify_required", "go_vet_required", "governance_test_path", "historical_execution_preflight_inspect_api_unchanged_required", "implementation_paths",
	"layout_preflight_blockade_binding_identity_required", "layout_resolution_blockade_binding_identity_required", "link_resolution_trust_continuity_required",
	"materialization_plan_blockade_binding_identity_required", "missing_or_drifted_destination_admission_blockade_rejected", "mutation_authority_granted",
	"operational_capacity_consumption_authorized", "payload_admission_blockade_binding_identity_required", "planning_only", "predecessor_receipt_path",
	"predecessor_receipt_sha256", "production_merge_authorized", "public_release_authorized", "public_release_boundary", "quarantine_extraction_blockade_binding_identity_required",
	"quarantine_verification_blockade_binding_identity_required", "read_only", "read_only_hardware_validation_required", "receipt_head_revalidation_required",
	"receipt_only_child_required", "reproducible_windows_runtime_identity_required", "safety_boundary", "schema_version", "scope",
	"selection_trusted_destination_admission_blockade_required", "selection_trusted_manifest_binding_identity_required", "self_hosted_codeql_sarif_required",
	"source_promotion_authorized", "staged_content_inventory_blockade_binding_identity_required", "static_layout_blockade_binding_identity_required",
	"status", "utf16_secret_scan_required", "utf8_secret_scan_required", "workflow_path",
}

var executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized", "execution_authority_granted",
	"game_or_mo2_access_authorized", "implementation_file_sha256", "implementation_validation_completed_before_receipt_creation",
	"mutation_authority_granted", "non_self_validating_receipt", "operational_capacity_consumption_authorized", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary", "receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation", "safety_boundary", "schema_version", "scope", "source_promotion_authorized",
	"status", "validation_lanes",
}

var executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1LaneKeys = []string{
	"acquisition_manifest_document_identity", "adaptive_trusted_plan_binding_identity", "authority_widened_destination_admission_blockade_rejection",
	"canonical_download_plan_bytes", "canonical_formatting", "clean_tree", "codeql_sarif", "destination_admission_blockade_binding_identity",
	"download_execution_blockade_binding_identity", "download_plan_document_identity", "event182_authorized", "exact_contract_top_level_fields",
	"exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
	"execution_preflight_document_ingestion_staging_traversal_and_filesystem_authority_denied", "file_selection_evidence_trust_binding_identity",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized", "go_mod_verify", "go_vet",
	"historical_execution_preflight_inspect_api_continuity", "layout_preflight_blockade_binding_identity", "layout_resolution_blockade_binding_identity",
	"legacy_3000_5000_scale_continuity", "link_resolution_trust_continuity", "materialization_plan_blockade_binding_identity",
	"missing_or_drifted_destination_admission_blockade_rejection", "operational_capacity_consumption_authorized", "payload_admission_blockade_binding_identity",
	"predecessor_receipt_continuity", "production_merge_authorized", "public_release_authorized", "public_snapshot_authorized",
	"quarantine_extraction_blockade_binding_identity", "quarantine_verification_blockade_binding_identity", "read_only_hardware_validation",
	"reproducible_windows_runtime_identity", "runtime_execution_capture_or_mutation_authority_granted", "scheme_b_isolation",
	"selection_trusted_destination_admission_blockade", "selection_trusted_manifest_binding_identity", "source_promotion_authorized",
	"staged_content_inventory_blockade_binding_identity", "static_layout_blockade_binding_identity", "utf16_secret_scan", "utf8_secret_scan",
	"windows_race", "windows_race_pass_claimed", "windows_race_tests_executed",
}

func TestPostEvent181ExecutionPreflightSelectionTrustedDestinationAdmissionBlockadeV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Topology(t, root)
	raw := event176GitFileBytes(t, root, bindingRef, executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-execution-preflight-selection-trusted-destination-admission-blockade-v1-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_EXECUTION_PREFLIGHT_SELECTION_TRUSTED_DESTINATION_ADMISSION_BLOCKADE_V1" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") || !strictRepairBool(contract, "read_only") ||
		strictRepairBool(contract, "consumes_event_identity") || fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "EXECUTION_PREFLIGHT_SELECTION_TRUSTED_DESTINATION_ADMISSION_BLOCKADE_V1" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" {
		t.Fatal("selection-trusted execution-preflight blockade checkpoint identity drifted")
	}
	for _, key := range []string{
		"selection_trusted_destination_admission_blockade_required", "destination_admission_blockade_binding_identity_required",
		"materialization_plan_blockade_binding_identity_required", "layout_preflight_blockade_binding_identity_required",
		"layout_resolution_blockade_binding_identity_required", "static_layout_blockade_binding_identity_required", "payload_admission_blockade_binding_identity_required",
		"staged_content_inventory_blockade_binding_identity_required", "quarantine_extraction_blockade_binding_identity_required",
		"quarantine_verification_blockade_binding_identity_required", "download_execution_blockade_binding_identity_required",
		"adaptive_trusted_plan_binding_identity_required", "selection_trusted_manifest_binding_identity_required",
		"file_selection_evidence_trust_binding_identity_required", "acquisition_manifest_document_identity_required",
		"link_resolution_trust_continuity_required", "download_plan_document_identity_required", "canonical_download_plan_bytes_required",
		"missing_or_drifted_destination_admission_blockade_rejected", "authority_widened_destination_admission_blockade_rejected",
		"historical_execution_preflight_inspect_api_unchanged_required", "execution_preflight_document_ingestion_staging_traversal_and_filesystem_authority_denied_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required", "exact_validation_lanes_required", "exact_safety_boundary_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required", "self_hosted_codeql_sarif_required",
		"receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("selection-trusted execution-preflight blockade control disabled: %s", key)
		}
	}
	for _, key := range []string{"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if strictRepairBool(contract, key) {
			t.Fatalf("selection-trusted execution-preflight blockade authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1PredHash ||
		executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1SHA256(event176CapabilityReadFile(t, root, executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Pred)) != executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1PredHash ||
		strictRepairString(contract, "workflow_path") != executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Workflow ||
		strictRepairString(contract, "governance_test_path") != executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Test {
		t.Fatal("selection-trusted execution-preflight blockade predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Workflow, executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-execution-preflight-selection-trusted-destination-admission-blockade-v1-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") || strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") || strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1PredHash {
		t.Fatal("selection-trusted execution-preflight blockade receipt sequencing drifted")
	}
	for _, key := range []string{"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("receipt authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))
	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1LaneKeys {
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

func TestPostEvent181ExecutionPreflightSelectionTrustedDestinationAdmissionBlockadeV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Contract)
	for name, candidate := range map[string][]byte{
		"duplicate":  []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1)),
		"unknown":    []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
		"case alias": []byte(strings.Replace(string(raw), `"schema_version":`, `"Schema_Version":"alias","schema_version":`, 1)),
	} {
		if _, err := strictRepairObject(candidate, executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1ContractKeys); err == nil {
			t.Fatalf("%s JSON admitted", name)
		}
	}
}

func executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Pred))
	if len(predTouches) != 1 || predTouches[0] != executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1PredHead {
		t.Fatal("selection-trusted execution-preflight blockade predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("selection-trusted execution-preflight blockade workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predTouches[0] {
		t.Fatal("selection-trusted execution-preflight blockade routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("selection-trusted execution-preflight blockade receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func executionPreflightSelectionTrustedDestinationAdmissionBlockadeV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
