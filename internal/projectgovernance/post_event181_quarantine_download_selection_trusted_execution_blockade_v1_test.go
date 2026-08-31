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
	quarantineDownloadSelectionTrustedExecutionBlockadeV1Contract = "config/post-event181-quarantine-download-selection-trusted-execution-blockade-v1-contract.json"
	quarantineDownloadSelectionTrustedExecutionBlockadeV1Receipt  = "config/post-event181-quarantine-download-selection-trusted-execution-blockade-v1-validation-receipt.json"
	quarantineDownloadSelectionTrustedExecutionBlockadeV1Workflow = ".github/workflows/pr-post-event181-quarantine-download-selection-trusted-execution-blockade-v1-self-hosted-validation.yml"
	quarantineDownloadSelectionTrustedExecutionBlockadeV1Test     = "internal/projectgovernance/post_event181_quarantine_download_selection_trusted_execution_blockade_v1_test.go"
	quarantineDownloadSelectionTrustedExecutionBlockadeV1Source   = "internal/quarantinedownload/adaptive_selection_trusted_execution_blockade.go"
	quarantineDownloadSelectionTrustedExecutionBlockadeV1SourceT  = "internal/quarantinedownload/adaptive_selection_trusted_execution_blockade_test.go"
	quarantineDownloadSelectionTrustedExecutionBlockadeV1Pred     = "config/post-event181-download-plan-selection-trusted-manifest-binding-v1-validation-receipt.json"
	quarantineDownloadSelectionTrustedExecutionBlockadeV1PredHead = "1789bb8d8cd99c0cae47ce4c0ad46ab9ec46286c"
	quarantineDownloadSelectionTrustedExecutionBlockadeV1PredHash = "E810036342185AC7C6550A9338F0D62DE3DA9850FB0717839B48FFB8871F6F81"
)

var quarantineDownloadSelectionTrustedExecutionBlockadeV1Implementation = []string{
	quarantineDownloadSelectionTrustedExecutionBlockadeV1Contract,
	quarantineDownloadSelectionTrustedExecutionBlockadeV1Source,
	quarantineDownloadSelectionTrustedExecutionBlockadeV1SourceT,
	quarantineDownloadSelectionTrustedExecutionBlockadeV1Test,
}

var quarantineDownloadSelectionTrustedExecutionBlockadeV1ContractKeys = []string{
	"acquisition_manifest_document_identity_required", "adaptive_trusted_plan_binding_identity_required", "authority_widened_selection_trusted_plan_rejected",
	"bound_file_sha256", "canonical_download_plan_bytes_required", "canonical_gap_register_issue", "capture_authority_granted", "consumes_event_identity",
	"development_only", "download_plan_document_identity_required", "event182_authorized", "execution_authority_granted",
	"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required", "exact_safety_boundary_required", "exact_validation_lanes_required",
	"file_selection_evidence_trust_binding_identity_required", "full_repository_regression_required", "game_or_mo2_access_authorized", "gap_item",
	"go_mod_verify_required", "go_vet_required", "governance_test_path", "historical_adaptive_execution_blockade_api_unchanged_required",
	"implementation_paths", "link_resolution_trust_continuity_required", "missing_or_untrusted_selection_trusted_plan_rejected", "mutation_authority_granted",
	"operational_capacity_consumption_authorized", "planning_only", "predecessor_receipt_path", "predecessor_receipt_sha256", "production_merge_authorized",
	"public_release_authorized", "public_release_boundary", "read_only", "read_only_hardware_validation_required", "receipt_head_revalidation_required",
	"receipt_only_child_required", "reproducible_windows_runtime_identity_required", "runtime_execution_capture_or_mutation_authority_denied_required",
	"safety_boundary", "schema_version", "scope", "selection_trusted_manifest_binding_identity_required", "selection_trusted_plan_binding_identity_required",
	"selection_trusted_plan_required", "self_hosted_codeql_sarif_required", "source_promotion_authorized", "status", "utf16_secret_scan_required",
	"utf8_secret_scan_required", "workflow_path",
}

var quarantineDownloadSelectionTrustedExecutionBlockadeV1ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized", "execution_authority_granted",
	"game_or_mo2_access_authorized", "implementation_file_sha256", "implementation_validation_completed_before_receipt_creation",
	"mutation_authority_granted", "non_self_validating_receipt", "operational_capacity_consumption_authorized", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary", "receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation", "safety_boundary", "schema_version", "scope", "source_promotion_authorized",
	"status", "validation_lanes",
}

var quarantineDownloadSelectionTrustedExecutionBlockadeV1LaneKeys = []string{
	"acquisition_manifest_document_identity", "adaptive_trusted_plan_binding_identity", "authority_widened_selection_trusted_plan_rejection",
	"canonical_download_plan_bytes", "canonical_formatting", "clean_tree", "codeql_sarif", "download_plan_document_identity", "event182_authorized",
	"exact_contract_top_level_fields", "exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
	"file_selection_evidence_trust_binding_identity", "full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized",
	"go_mod_verify", "go_vet", "historical_adaptive_execution_blockade_api_continuity", "legacy_3000_5000_scale_continuity",
	"link_resolution_trust_continuity", "missing_or_untrusted_selection_trusted_plan_rejection", "operational_capacity_consumption_authorized",
	"predecessor_receipt_continuity", "production_merge_authorized", "public_release_authorized", "public_snapshot_authorized",
	"read_only_hardware_validation", "reproducible_windows_runtime_identity", "runtime_execution_capture_or_mutation_authority_denied",
	"runtime_execution_capture_or_mutation_authority_granted", "scheme_b_isolation", "selection_trusted_manifest_binding_identity",
	"selection_trusted_plan", "selection_trusted_plan_binding_identity", "source_promotion_authorized", "utf16_secret_scan", "utf8_secret_scan",
	"windows_race", "windows_race_pass_claimed", "windows_race_tests_executed",
}

func TestPostEvent181QuarantineDownloadSelectionTrustedExecutionBlockadeV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := quarantineDownloadSelectionTrustedExecutionBlockadeV1Topology(t, root)
	raw := event176GitFileBytes(t, root, bindingRef, quarantineDownloadSelectionTrustedExecutionBlockadeV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, quarantineDownloadSelectionTrustedExecutionBlockadeV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-quarantine-download-selection-trusted-execution-blockade-v1-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_QUARANTINE_DOWNLOAD_SELECTION_TRUSTED_EXECUTION_BLOCKADE_V1" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") || !strictRepairBool(contract, "read_only") ||
		strictRepairBool(contract, "consumes_event_identity") || fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "QUARANTINE_DOWNLOAD_SELECTION_TRUSTED_EXECUTION_BLOCKADE_V1" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" {
		t.Fatal("selection-trusted quarantine execution blockade checkpoint identity drifted")
	}
	for _, key := range []string{
		"selection_trusted_plan_required", "selection_trusted_plan_binding_identity_required", "adaptive_trusted_plan_binding_identity_required",
		"selection_trusted_manifest_binding_identity_required", "file_selection_evidence_trust_binding_identity_required",
		"acquisition_manifest_document_identity_required", "link_resolution_trust_continuity_required", "download_plan_document_identity_required",
		"canonical_download_plan_bytes_required", "missing_or_untrusted_selection_trusted_plan_rejected",
		"authority_widened_selection_trusted_plan_rejected", "historical_adaptive_execution_blockade_api_unchanged_required",
		"runtime_execution_capture_or_mutation_authority_denied_required", "exact_contract_top_level_fields_required",
		"exact_receipt_top_level_fields_required", "exact_validation_lanes_required", "exact_safety_boundary_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required", "self_hosted_codeql_sarif_required",
		"receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("selection-trusted quarantine execution blockade control disabled: %s", key)
		}
	}
	for _, key := range []string{"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if strictRepairBool(contract, key) {
			t.Fatalf("selection-trusted quarantine execution blockade authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, quarantineDownloadSelectionTrustedExecutionBlockadeV1Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, quarantineDownloadSelectionTrustedExecutionBlockadeV1Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != quarantineDownloadSelectionTrustedExecutionBlockadeV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != quarantineDownloadSelectionTrustedExecutionBlockadeV1PredHash ||
		quarantineDownloadSelectionTrustedExecutionBlockadeV1SHA256(event176CapabilityReadFile(t, root, quarantineDownloadSelectionTrustedExecutionBlockadeV1Pred)) != quarantineDownloadSelectionTrustedExecutionBlockadeV1PredHash ||
		strictRepairString(contract, "workflow_path") != quarantineDownloadSelectionTrustedExecutionBlockadeV1Workflow ||
		strictRepairString(contract, "governance_test_path") != quarantineDownloadSelectionTrustedExecutionBlockadeV1Test {
		t.Fatal("selection-trusted quarantine execution blockade predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{quarantineDownloadSelectionTrustedExecutionBlockadeV1Workflow, quarantineDownloadSelectionTrustedExecutionBlockadeV1Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || quarantineDownloadSelectionTrustedExecutionBlockadeV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, quarantineDownloadSelectionTrustedExecutionBlockadeV1Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, quarantineDownloadSelectionTrustedExecutionBlockadeV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-quarantine-download-selection-trusted-execution-blockade-v1-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" || !strictRepairBool(receipt, "development_only") ||
		!strictRepairBool(receipt, "non_self_validating_receipt") || !strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") || !strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != quarantineDownloadSelectionTrustedExecutionBlockadeV1PredHash {
		t.Fatal("selection-trusted quarantine execution blockade receipt sequencing drifted")
	}
	for _, key := range []string{"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("receipt authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))
	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, quarantineDownloadSelectionTrustedExecutionBlockadeV1Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range quarantineDownloadSelectionTrustedExecutionBlockadeV1Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || quarantineDownloadSelectionTrustedExecutionBlockadeV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, quarantineDownloadSelectionTrustedExecutionBlockadeV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range quarantineDownloadSelectionTrustedExecutionBlockadeV1LaneKeys {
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

func TestPostEvent181QuarantineDownloadSelectionTrustedExecutionBlockadeV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, quarantineDownloadSelectionTrustedExecutionBlockadeV1Contract)
	for name, candidate := range map[string][]byte{
		"duplicate":  []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1)),
		"unknown":    []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
		"case alias": []byte(strings.Replace(string(raw), `"schema_version":`, `"Schema_Version":"alias","schema_version":`, 1)),
	} {
		if _, err := strictRepairObject(candidate, quarantineDownloadSelectionTrustedExecutionBlockadeV1ContractKeys); err == nil {
			t.Fatalf("%s JSON admitted", name)
		}
	}
}

func quarantineDownloadSelectionTrustedExecutionBlockadeV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", quarantineDownloadSelectionTrustedExecutionBlockadeV1Pred))
	if len(predTouches) != 1 || predTouches[0] != quarantineDownloadSelectionTrustedExecutionBlockadeV1PredHead {
		t.Fatal("selection-trusted quarantine execution blockade predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", quarantineDownloadSelectionTrustedExecutionBlockadeV1Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("selection-trusted quarantine execution blockade workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predTouches[0] {
		t.Fatal("selection-trusted quarantine execution blockade routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != quarantineDownloadSelectionTrustedExecutionBlockadeV1Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", quarantineDownloadSelectionTrustedExecutionBlockadeV1Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("selection-trusted quarantine execution blockade receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != quarantineDownloadSelectionTrustedExecutionBlockadeV1Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), quarantineDownloadSelectionTrustedExecutionBlockadeV1Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func quarantineDownloadSelectionTrustedExecutionBlockadeV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
