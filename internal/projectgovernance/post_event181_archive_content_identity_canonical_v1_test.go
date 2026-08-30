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
	archiveIdentityV1Contract = "config/post-event181-archive-content-identity-canonical-v1-contract.json"
	archiveIdentityV1Receipt  = "config/post-event181-archive-content-identity-canonical-v1-validation-receipt.json"
	archiveIdentityV1Workflow = ".github/workflows/pr-post-event181-archive-content-identity-canonical-v1-self-hosted-validation.yml"
	archiveIdentityV1Test     = "internal/projectgovernance/post_event181_archive_content_identity_canonical_v1_test.go"
	archiveIdentityV1Source   = "internal/modarchive/archive.go"
	archiveIdentityV1SourceT  = "internal/modarchive/realtransaction_test.go"
	archiveIdentityV1Pred     = "config/post-event181-modset-companion-coverage-v2-validation-receipt.json"
	archiveIdentityV1PredHash = "BCCE151E7E365EAF69FF16DFC2FA6FFBA19F4B23CDBADCE1CAE8434045F6B1B2"
	archiveIdentityV1PredHead = "194ca4adc081a8353bf6bcfb81b821d88cfffb6b"
)

var archiveIdentityV1Implementation = []string{
	archiveIdentityV1Contract, archiveIdentityV1Source, archiveIdentityV1SourceT, archiveIdentityV1Test,
}

var archiveIdentityV1ContractKeys = []string{
	"archive_content_lock_fail_closed_required", "bound_file_sha256", "canonical_archive_filename_required",
	"canonical_gap_register_issue", "capture_authority_granted", "consumes_event_identity",
	"cross_package_path_and_mtime_excluded", "development_only", "event182_authorized",
	"exact_archive_sha256_shape_required", "exact_contract_top_level_fields_required",
	"exact_receipt_top_level_fields_required", "exact_safety_boundary_required",
	"exact_validation_lanes_required", "execution_authority_granted", "full_repository_regression_required",
	"game_or_mo2_access_authorized", "gap_item", "go_mod_verify_required", "go_vet_required",
	"governance_test_path", "implementation_paths", "malformed_content_identity_rejected",
	"mutation_authority_granted", "operational_capacity_consumption_authorized", "planning_only",
	"positive_archive_size_required", "predecessor_receipt_path", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary", "read_only",
	"read_only_hardware_validation_required", "receipt_head_revalidation_required", "receipt_only_child_required",
	"reproducible_windows_runtime_identity_required", "safety_boundary", "schema_version",
	"scope", "self_hosted_codeql_sarif_required", "source_promotion_authorized",
	"stable_identity_required", "status", "utf16_secret_scan_required", "utf8_secret_scan_required",
	"workflow_path",
}

var archiveIdentityV1ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized",
	"predecessor_receipt_sha256", "production_merge_authorized", "public_release_authorized",
	"public_release_boundary", "receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation", "safety_boundary", "schema_version",
	"scope", "source_promotion_authorized", "status", "validation_lanes",
}

var archiveIdentityV1LaneKeys = []string{
	"archive_content_lock_fail_closed", "canonical_archive_filename", "canonical_formatting", "clean_tree",
	"codeql_sarif", "cross_package_path_and_mtime_exclusion", "event182_authorized",
	"exact_archive_sha256_shape", "exact_contract_top_level_fields", "exact_head_checkout",
	"exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized",
	"go_mod_verify", "go_vet", "legacy_3000_5000_scale_continuity",
	"malformed_content_identity_rejection", "operational_capacity_consumption_authorized",
	"positive_archive_size", "predecessor_receipt_continuity", "production_merge_authorized",
	"public_release_authorized", "public_snapshot_authorized", "read_only_hardware_validation",
	"reproducible_windows_runtime_identity", "runtime_execution_capture_or_mutation_authority_granted",
	"scheme_b_isolation", "source_promotion_authorized", "stable_archive_identity", "utf16_secret_scan",
	"utf8_secret_scan", "windows_race", "windows_race_pass_claimed", "windows_race_tests_executed",
}

func TestPostEvent181ArchiveContentIdentityCanonicalV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := archiveIdentityV1Topology(t, root)
	raw := event176GitFileBytes(t, root, bindingRef, archiveIdentityV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, archiveIdentityV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-archive-content-identity-canonical-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_ARCHIVE_CONTENT_IDENTITY_CANONICAL_V1" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "DETERMINISTIC_ARCHIVE_IDENTITY" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" {
		t.Fatal("archive content identity canonical V1 identity drifted")
	}
	for _, key := range []string{
		"archive_content_lock_fail_closed_required", "canonical_archive_filename_required",
		"exact_archive_sha256_shape_required", "positive_archive_size_required", "stable_identity_required",
		"malformed_content_identity_rejected", "cross_package_path_and_mtime_excluded",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required", "exact_safety_boundary_required", "full_repository_regression_required",
		"go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("archive identity control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("archive identity authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, archiveIdentityV1Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, archiveIdentityV1Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != archiveIdentityV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != archiveIdentityV1PredHash ||
		archiveIdentityV1SHA256(event176CapabilityReadFile(t, root, archiveIdentityV1Pred)) != archiveIdentityV1PredHash ||
		strictRepairString(contract, "workflow_path") != archiveIdentityV1Workflow ||
		strictRepairString(contract, "governance_test_path") != archiveIdentityV1Test {
		t.Fatal("archive identity predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{archiveIdentityV1Workflow, archiveIdentityV1Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || archiveIdentityV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, archiveIdentityV1Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, archiveIdentityV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-archive-content-identity-canonical-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != archiveIdentityV1PredHash {
		t.Fatal("archive identity receipt sequencing drifted")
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
	if err := strictRepairExactKeys(files, archiveIdentityV1Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range archiveIdentityV1Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || archiveIdentityV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, archiveIdentityV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range archiveIdentityV1LaneKeys {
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

func archiveIdentityV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", archiveIdentityV1Pred))
	if len(predTouches) != 1 || predTouches[0] != archiveIdentityV1PredHead {
		t.Fatal("archive identity predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", archiveIdentityV1Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("archive identity workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predTouches[0] {
		t.Fatal("archive identity routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != archiveIdentityV1Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", archiveIdentityV1Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("archive identity receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != archiveIdentityV1Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), archiveIdentityV1Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func archiveIdentityV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
