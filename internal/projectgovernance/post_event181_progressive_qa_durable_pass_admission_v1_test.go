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
	progressiveQAV1Contract = "config/post-event181-progressive-qa-durable-pass-admission-v1-contract.json"
	progressiveQAV1Receipt  = "config/post-event181-progressive-qa-durable-pass-admission-v1-validation-receipt.json"
	progressiveQAV1Workflow = ".github/workflows/pr-post-event181-progressive-qa-durable-pass-admission-v1-self-hosted-validation.yml"
	progressiveQAV1Test     = "internal/projectgovernance/post_event181_progressive_qa_durable_pass_admission_v1_test.go"
	progressiveQAV1Source   = "internal/progressiveqa/model.go"
	progressiveQAV1SourceT  = "internal/progressiveqa/model_test.go"
	progressiveQAV1Pred     = "config/post-event181-archive-content-identity-canonical-v1-validation-receipt.json"
	progressiveQAV1PredHash = "177C609707881478FC992AB607826C39D74D191BABD8303D81FF300F7CA74349"
	progressiveQAV1PredHead = "e7f4591ac2bc75aed762fb62eae51e70b96e055f"
)

var progressiveQAV1Implementation = []string{
	progressiveQAV1Contract, progressiveQAV1Source, progressiveQAV1SourceT, progressiveQAV1Test,
}

var progressiveQAV1ContractKeys = []string{
	"automated_runtime_pass_requires_multiple_independent_signals",
	"automated_runtime_pass_requires_separate_runtime_authority", "bound_file_sha256",
	"canonical_gap_register_issue", "capture_authority_granted", "complete_identity_match_required",
	"consumes_event_identity", "deterministic_escalation_required", "development_only",
	"durable_pass_expiry_required", "event182_authorized", "exact_contract_top_level_fields_required",
	"exact_progressive_qa_lanes_required", "exact_receipt_top_level_fields_required",
	"exact_safety_boundary_required", "exact_validation_lanes_required", "execution_authority_granted",
	"full_repository_regression_required", "future_dated_evidence_rejected", "game_or_mo2_access_authorized",
	"gap_item", "go_mod_verify_required", "go_vet_required", "governance_test_path", "implementation_paths",
	"mutation_authority_granted", "operational_capacity_consumption_authorized", "planning_only",
	"predecessor_receipt_path", "predecessor_receipt_sha256", "production_merge_authorized",
	"public_release_authorized", "public_release_boundary", "read_only", "read_only_hardware_validation_required",
	"receipt_head_revalidation_required", "receipt_only_child_required",
	"reproducible_windows_runtime_identity_required", "runtime_unknown_or_automation_gap_never_pass",
	"safety_boundary", "schema_version", "scope", "self_hosted_codeql_sarif_required",
	"source_promotion_authorized", "static_pass_cannot_substitute_for_runtime_pass", "status",
	"synthetic_evidence_cannot_claim_runtime_pass", "utf16_secret_scan_required", "utf8_secret_scan_required",
	"workflow_path",
}

var progressiveQAV1ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary",
	"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation",
	"safety_boundary", "schema_version", "scope", "source_promotion_authorized", "status", "validation_lanes",
}

var progressiveQAV1LaneKeys = []string{
	"automated_runtime_pass_requires_multiple_independent_signals",
	"automated_runtime_pass_requires_separate_runtime_authority", "canonical_formatting", "clean_tree",
	"codeql_sarif", "complete_identity_match", "deterministic_escalation", "durable_pass_expiry",
	"event182_authorized", "exact_contract_top_level_fields", "exact_head_checkout",
	"exact_progressive_qa_lanes", "exact_receipt_top_level_fields", "exact_safety_boundary",
	"exact_validation_lanes", "full_repository_regression_without_receipt_test_skips",
	"future_dated_evidence_rejection", "game_or_mo2_access_authorized", "go_mod_verify", "go_vet",
	"legacy_3000_5000_scale_continuity", "operational_capacity_consumption_authorized",
	"predecessor_receipt_continuity", "production_merge_authorized", "public_release_authorized",
	"public_snapshot_authorized", "read_only_hardware_validation", "reproducible_windows_runtime_identity",
	"runtime_execution_capture_or_mutation_authority_granted", "runtime_unknown_or_automation_gap_never_pass",
	"scheme_b_isolation", "source_promotion_authorized", "static_pass_cannot_substitute_for_runtime_pass",
	"synthetic_evidence_cannot_claim_runtime_pass", "utf16_secret_scan", "utf8_secret_scan", "windows_race",
	"windows_race_pass_claimed", "windows_race_tests_executed",
}

func TestPostEvent181ProgressiveQADurablePASSAdmissionV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := progressiveQAV1Topology(t, root)
	raw := event176GitFileBytes(t, root, bindingRef, progressiveQAV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, progressiveQAV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-progressive-qa-durable-pass-admission-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_PROGRESSIVE_QA_DURABLE_PASS_ADMISSION_V1" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "PROGRESSIVE_QA_AND_DURABLE_PASS_REUSE" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" {
		t.Fatal("progressive QA durable PASS V1 identity drifted")
	}
	for _, key := range []string{
		"exact_progressive_qa_lanes_required", "complete_identity_match_required", "durable_pass_expiry_required",
		"future_dated_evidence_rejected", "deterministic_escalation_required",
		"static_pass_cannot_substitute_for_runtime_pass", "runtime_unknown_or_automation_gap_never_pass",
		"automated_runtime_pass_requires_separate_runtime_authority",
		"automated_runtime_pass_requires_multiple_independent_signals",
		"synthetic_evidence_cannot_claim_runtime_pass", "exact_contract_top_level_fields_required",
		"exact_receipt_top_level_fields_required", "exact_validation_lanes_required",
		"exact_safety_boundary_required", "full_repository_regression_required", "go_mod_verify_required",
		"go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("progressive QA control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted",
		"capture_authority_granted", "mutation_authority_granted", "event182_authorized",
		"production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("progressive QA authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, progressiveQAV1Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, progressiveQAV1Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != progressiveQAV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != progressiveQAV1PredHash ||
		progressiveQAV1SHA256(event176CapabilityReadFile(t, root, progressiveQAV1Pred)) != progressiveQAV1PredHash ||
		strictRepairString(contract, "workflow_path") != progressiveQAV1Workflow ||
		strictRepairString(contract, "governance_test_path") != progressiveQAV1Test {
		t.Fatal("progressive QA predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{progressiveQAV1Workflow, progressiveQAV1Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || progressiveQAV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, progressiveQAV1Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, progressiveQAV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-progressive-qa-durable-pass-admission-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != progressiveQAV1PredHash {
		t.Fatal("progressive QA receipt sequencing drifted")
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
	if err := strictRepairExactKeys(files, progressiveQAV1Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range progressiveQAV1Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || progressiveQAV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, progressiveQAV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range progressiveQAV1LaneKeys {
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

func progressiveQAV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", progressiveQAV1Pred))
	if len(predTouches) != 1 || predTouches[0] != progressiveQAV1PredHead {
		t.Fatal("progressive QA predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", progressiveQAV1Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("progressive QA workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predTouches[0] {
		t.Fatal("progressive QA routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != progressiveQAV1Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", progressiveQAV1Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("progressive QA receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != progressiveQAV1Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), progressiveQAV1Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func progressiveQAV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
