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
	guidanceSyncV1Contract = "config/post-event181-development-guidance-sync-v1-contract.json"
	guidanceSyncV1Receipt  = "config/post-event181-development-guidance-sync-v1-validation-receipt.json"
	guidanceSyncV1Workflow = ".github/workflows/pr-post-event181-development-guidance-sync-v1-self-hosted-validation.yml"
	guidanceSyncV1Test     = "internal/projectgovernance/post_event181_development_guidance_sync_v1_test.go"
	guidanceSyncV1Guidance = "AGENTS.md"
	guidanceSyncV1Pred     = "config/post-event181-clean-public-export-qualification-blockade-v1-validation-receipt.json"
	guidanceSyncV1PredHash = "C4D05E661574986171FEBCC196AD78FEABAD1D0A38B0D0AC6D735AFA6CA7264C"
	guidanceSyncV1PredHead = "f3e711b37e9f929baceb894444fe888c9ae9e265"
)

var guidanceSyncV1ContractKeys = []string{
	"bound_file_sha256", "canonical_gap_register_issue", "capture_authority_granted",
	"consumes_event_identity", "current_guidance_path", "current_source_tree_privacy_scan_status",
	"development_only", "duplicate_key_rejection_required", "event182_authorized",
	"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
	"exact_safety_boundary_required", "exact_validation_lanes_required", "execution_authority_granted",
	"full_repository_regression_required", "game_or_mo2_access_authorized", "gap_item",
	"go_mod_verify_required", "go_vet_required", "governance_test_path", "mutation_authority_granted",
	"operational_capacity_consumption_authorized", "planning_only", "predecessor_receipt_path",
	"predecessor_receipt_sha256", "production_merge_authorized", "public_release_authorized",
	"public_release_boundary", "public_snapshot_authorized", "read_only",
	"read_only_hardware_validation_required", "receipt_head_revalidation_required",
	"receipt_only_child_required", "reproducible_windows_runtime_identity_required", "safety_boundary",
	"schema_version", "scope", "self_hosted_codeql_sarif_required", "source_promotion_authorized",
	"status", "strict_unknown_field_rejection_required", "utf16_secret_scan_required",
	"utf8_secret_scan_required", "workflow_path",
}

var guidanceSyncV1ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized",
	"predecessor_receipt_sha256", "production_merge_authorized", "public_release_authorized",
	"public_release_boundary", "receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation", "safety_boundary", "schema_version",
	"scope", "source_promotion_authorized", "status", "validation_lanes",
}

var guidanceSyncV1LaneKeys = []string{
	"canonical_formatting", "clean_tree", "codeql_sarif", "duplicate_key_rejection",
	"event182_authorized", "exact_contract_top_level_fields", "exact_guidance_markers",
	"exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary",
	"exact_validation_lanes", "full_repository_regression_without_receipt_test_skips",
	"game_or_mo2_access_authorized", "go_mod_verify", "go_vet",
	"legacy_3000_5000_scale_continuity", "operational_capacity_consumption_authorized",
	"predecessor_receipt_continuity", "production_merge_authorized", "public_release_authorized",
	"public_snapshot_authorized", "read_only_hardware_validation",
	"reproducible_windows_runtime_identity", "runtime_execution_capture_or_mutation_authority_granted",
	"scheme_b_isolation", "source_promotion_authorized", "strict_unknown_field_rejection",
	"utf16_secret_scan", "utf8_secret_scan", "windows_race", "windows_race_pass_claimed",
	"windows_race_tests_executed",
}

func TestPostEvent181DevelopmentGuidanceSyncV1ContractGuidanceAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	routing, bindingRef, receiptHead := guidanceSyncV1Topology(t, root)

	raw := event176GitFileBytes(t, root, bindingRef, guidanceSyncV1Contract)
	contract, err := strictRepairObject(raw, guidanceSyncV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-development-guidance-sync-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_DEVELOPMENT_GUIDANCE_SYNC_V1" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "REPOSITORY_SOURCE_OF_TRUTH_GUIDANCE" ||
		strictRepairString(contract, "status") != "GUIDANCE_SYNC_ONLY" ||
		strictRepairString(contract, "current_guidance_path") != guidanceSyncV1Guidance ||
		strictRepairString(contract, "current_source_tree_privacy_scan_status") != "EXPECTED_FAIL_CLOSED" ||
		strictRepairBool(contract, "public_snapshot_authorized") {
		t.Fatal("development guidance identity or public state drifted")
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
			t.Fatalf("required validation control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized",
		"source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if strictRepairString(contract, "predecessor_receipt_path") != guidanceSyncV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != guidanceSyncV1PredHash ||
		guidanceSyncV1SHA256(event176CapabilityReadFile(t, root, guidanceSyncV1Pred)) != guidanceSyncV1PredHash ||
		strictRepairString(contract, "workflow_path") != guidanceSyncV1Workflow ||
		strictRepairString(contract, "governance_test_path") != guidanceSyncV1Test {
		t.Fatal("guidance predecessor or path binding drifted")
	}

	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{guidanceSyncV1Guidance, guidanceSyncV1Workflow, guidanceSyncV1Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) ||
			guidanceSyncV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("bound file hash drifted at implementation state: %s", path)
		}
	}

	guidance := string(event176GitFileBytes(t, root, bindingRef, guidanceSyncV1Guidance))
	for _, marker := range []string{
		"Event181 is allocated only to Phase G Visual and Lighting Configuration/QA Harness planning/model scope",
		"Event182 remains unallocated and unauthorized.",
		"Phase G to Phase H non-overlap determination has independently revalidated.",
		"Post-Event181 branch-evidence retention governance, coverage/static-analysis baseline, dependency/SBOM/license/artifact-attestation blockade, and clean-public-export qualification blockade have independently revalidated.",
		"config/post-event181-clean-public-export-qualification-blockade-v1-validation-receipt.json",
		"Windows race remains `DEFERRED_NO_GCC`",
		"`PUBLIC_SNAPSHOT_BLOCKED` / `EXPECTED_FAIL_CLOSED`",
		"CONTINUE_BOUNDED_NON_EVENT_GOVERNANCE_AND_QUALITY_ENGINEERING_ONLY_EVENT182_UNAUTHORIZED",
	} {
		if !strings.Contains(guidance, marker) {
			t.Fatalf("required guidance marker missing: %s", marker)
		}
	}
	for _, stale := range []string{
		"Event181 is the next unallocated product identity",
		"CONTINUE_EVENT181_PHASE_G_MODEL_DEVELOPMENT_ONLY_AFTER_CANONICAL_POST_ALLOCATION_GOVERNANCE_RECEIPT_REVALIDATION",
	} {
		if strings.Contains(guidance, stale) {
			t.Fatalf("stale guidance marker remains: %s", stale)
		}
	}

	if receiptHead == "" {
		_ = routing
		return
	}
	receipt, err := strictRepairObject(event176GitFileBytes(t, root, receiptHead, guidanceSyncV1Receipt), guidanceSyncV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-development-guidance-sync-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") ||
		!strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != guidanceSyncV1PredHash {
		t.Fatal("guidance receipt sequencing or predecessor drifted")
	}
	for _, key := range []string{
		"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized",
		"game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted",
		"mutation_authority_granted", "production_merge_authorized", "public_release_authorized",
		"source_promotion_authorized",
	} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("receipt widened authority: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))

	files := strictRepairMap(receipt, "implementation_file_sha256")
	wantFiles := []string{guidanceSyncV1Guidance, guidanceSyncV1Contract, guidanceSyncV1Test}
	if err := strictRepairExactKeys(files, wantFiles); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantFiles {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) ||
			guidanceSyncV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, guidanceSyncV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range guidanceSyncV1LaneKeys {
		switch key {
		case "event182_authorized", "game_or_mo2_access_authorized",
			"operational_capacity_consumption_authorized", "production_merge_authorized",
			"public_release_authorized", "public_snapshot_authorized",
			"runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized",
			"windows_race_pass_claimed", "windows_race_tests_executed":
			if strictRepairBool(lanes, key) {
				t.Fatalf("receipt lane widened: %s", key)
			}
		case "windows_race":
			got := strictRepairString(lanes, key)
			if got != "DEFERRED_NO_GCC" && got != "PASS" {
				t.Fatalf("receipt windows_race = %s", got)
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("receipt lane %s is not PASS", key)
			}
		}
	}
	_ = routing
}

func TestPostEvent181DevelopmentGuidanceSyncV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, guidanceSyncV1Contract)
	for label, malformed := range map[string][]byte{
		"case-fold duplicate": []byte(strings.Replace(string(raw), `"schema_version":`, `"Schema_Version":"duplicate","schema_version":`, 1)),
		"unknown field":       []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
	} {
		if _, err := strictRepairObject(malformed, guidanceSyncV1ContractKeys); err == nil {
			t.Fatalf("%s was accepted", label)
		}
	}
}

func guidanceSyncV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", guidanceSyncV1Workflow))
	if len(workflowTouch) != 1 {
		t.Fatalf("guidance workflow introduction count = %d, want 1", len(workflowTouch))
	}
	routing = workflowTouch[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(parents) != 2 || parents[1] != guidanceSyncV1PredHead {
		t.Fatal("guidance routing is not a direct accepted predecessor-receipt child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", guidanceSyncV1PredHead, routing)); len(delta) != 1 || delta[0] != guidanceSyncV1Workflow {
		t.Fatalf("guidance routing delta = %v", delta)
	}

	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", guidanceSyncV1Receipt))
	if len(receiptTouch) > 1 {
		t.Fatal("guidance receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouch) == 1 {
		receiptHead = receiptTouch[0]
		receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(receiptParents) != 2 {
			t.Fatal("guidance receipt must have exactly one parent")
		}
		bindingRef = receiptParents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != guidanceSyncV1Receipt {
			t.Fatalf("guidance receipt delta = %v", delta)
		}
	}

	implParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(implParents) != 2 || implParents[1] != routing {
		t.Fatal("guidance implementation is not exactly one direct routing child")
	}
	implDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(implDelta)
	wantImpl := []string{guidanceSyncV1Contract, guidanceSyncV1Guidance, guidanceSyncV1Test}
	sort.Strings(wantImpl)
	if !reflect.DeepEqual(implDelta, wantImpl) {
		t.Fatalf("guidance implementation delta = %v, want %v", implDelta, wantImpl)
	}
	return routing, bindingRef, receiptHead
}

func guidanceSyncV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
