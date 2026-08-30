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
	lifecycleQualificationTrustV1Contract = "config/post-event181-lifecycle-qualification-evidence-trust-v1-contract.json"
	lifecycleQualificationTrustV1Receipt  = "config/post-event181-lifecycle-qualification-evidence-trust-v1-validation-receipt.json"
	lifecycleQualificationTrustV1Workflow = ".github/workflows/pr-post-event181-lifecycle-qualification-evidence-trust-v1-self-hosted-validation.yml"
	lifecycleQualificationTrustV1Test     = "internal/projectgovernance/post_event181_lifecycle_qualification_evidence_trust_v1_test.go"
	lifecycleQualificationTrustV1Source   = "internal/modlifecycle/qualification_evidence_trust.go"
	lifecycleQualificationTrustV1SourceT  = "internal/modlifecycle/qualification_evidence_trust_test.go"
	lifecycleQualificationTrustV1Pred     = "config/post-event181-ontology-replacement-review-trust-v1-validation-receipt.json"
	lifecycleQualificationTrustV1PredHash = "826020D19051208C974A575EB8C1661399CE8658676908CE28D55ACBA3248100"
	lifecycleQualificationTrustV1PredHead = "3072e7b75f0e75ee148129c2dfd584bf07846940"
)

var lifecycleQualificationTrustV1Implementation = []string{
	lifecycleQualificationTrustV1Contract, lifecycleQualificationTrustV1Source, lifecycleQualificationTrustV1SourceT, lifecycleQualificationTrustV1Test,
}

var lifecycleQualificationTrustV1ContractKeys = []string{
	"bound_file_sha256", "canonical_gap_register_issue", "canonical_trust_policy_identity_required",
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"exact_contract_top_level_fields_required", "exact_qualification_evidence_bytes_binding_required",
	"exact_receipt_top_level_fields_required", "exact_safety_boundary_required",
	"exact_typed_qualification_subject_coverage_required", "exact_validation_lanes_required",
	"execution_authority_granted", "full_repository_regression_required", "game_or_mo2_access_authorized",
	"gap_item", "go_mod_verify_required", "go_vet_required", "governance_test_path",
	"historical_lifecycle_qualification_hashes_not_sufficient", "implementation_paths",
	"independent_review_chronology_required", "subject_specific_maximum_freshness_required",
	"input_decision_and_claim_set_identity_binding_required", "mutation_authority_granted",
	"operational_capacity_consumption_authorized", "planning_only", "predecessor_receipt_path",
	"predecessor_receipt_sha256", "producer_reviewer_independence_required", "production_merge_authorized",
	"public_release_authorized", "public_release_boundary", "read_only", "read_only_hardware_validation_required",
	"receipt_head_revalidation_required", "receipt_only_child_required", "rehashed_caller_qualification_assertions_rejected",
	"reproducible_windows_runtime_identity_required", "runtime_execution_capture_or_mutation_authority_denied_required",
	"untrusted_or_missing_qualification_evidence_never_pass", "safety_boundary", "schema_version",
	"scope", "self_hosted_codeql_sarif_required", "source_promotion_authorized", "status",
	"self_asserted_qualification_cannot_claim_independent_review", "trust_root_identity_required",
	"trusted_producer_allowlist_required", "trusted_reviewer_allowlist_required",
	"utf16_secret_scan_required", "utf8_secret_scan_required", "workflow_path",
}

var lifecycleQualificationTrustV1ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary",
	"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation",
	"safety_boundary", "schema_version", "scope", "source_promotion_authorized", "status", "validation_lanes",
}

var lifecycleQualificationTrustV1LaneKeys = []string{
	"canonical_formatting", "canonical_trust_policy_identity", "clean_tree", "codeql_sarif",
	"event182_authorized", "exact_contract_top_level_fields", "exact_qualification_evidence_bytes_binding",
	"exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary",
	"exact_typed_qualification_subject_coverage", "exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized",
	"go_mod_verify", "go_vet", "historical_lifecycle_qualification_hashes_not_sufficient",
	"independent_review_chronology", "subject_specific_maximum_freshness",
	"input_decision_and_claim_set_identity_binding", "legacy_3000_5000_scale_continuity",
	"operational_capacity_consumption_authorized", "predecessor_receipt_continuity",
	"producer_reviewer_independence", "production_merge_authorized", "public_release_authorized",
	"public_snapshot_authorized", "read_only_hardware_validation", "rehashed_caller_qualification_assertions_rejection",
	"reproducible_windows_runtime_identity", "runtime_execution_capture_or_mutation_authority_denied",
	"runtime_execution_capture_or_mutation_authority_granted", "untrusted_or_missing_qualification_evidence_never_pass",
	"scheme_b_isolation", "source_promotion_authorized", "self_asserted_qualification_cannot_claim_independent_review",
	"trust_root_identity", "trusted_producer_allowlist", "trusted_reviewer_allowlist",
	"utf16_secret_scan", "utf8_secret_scan", "windows_race", "windows_race_pass_claimed",
	"windows_race_tests_executed",
}

func TestPostEvent181LifecycleQualificationEvidenceTrustV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := lifecycleQualificationTrustV1Topology(t, root)
	raw := event176GitFileBytes(t, root, bindingRef, lifecycleQualificationTrustV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, lifecycleQualificationTrustV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-lifecycle-qualification-evidence-trust-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_LIFECYCLE_QUALIFICATION_EVIDENCE_TRUST_V1" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "LIFECYCLE_QUALIFICATION_EVIDENCE_TRUST" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" {
		t.Fatal("lifecycle qualification evidence trust checkpoint identity drifted")
	}
	for _, key := range []string{
		"historical_lifecycle_qualification_hashes_not_sufficient",
		"exact_typed_qualification_subject_coverage_required", "exact_qualification_evidence_bytes_binding_required",
		"canonical_trust_policy_identity_required", "trust_root_identity_required",
		"trusted_producer_allowlist_required", "trusted_reviewer_allowlist_required",
		"producer_reviewer_independence_required", "independent_review_chronology_required",
		"subject_specific_maximum_freshness_required", "input_decision_and_claim_set_identity_binding_required",
		"runtime_execution_capture_or_mutation_authority_denied_required", "rehashed_caller_qualification_assertions_rejected",
		"untrusted_or_missing_qualification_evidence_never_pass", "self_asserted_qualification_cannot_claim_independent_review",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required", "exact_safety_boundary_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required",
		"utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("lifecycle qualification evidence trust control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("lifecycle qualification evidence trust authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, lifecycleQualificationTrustV1Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, lifecycleQualificationTrustV1Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != lifecycleQualificationTrustV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != lifecycleQualificationTrustV1PredHash ||
		lifecycleQualificationTrustV1SHA256(event176CapabilityReadFile(t, root, lifecycleQualificationTrustV1Pred)) != lifecycleQualificationTrustV1PredHash ||
		strictRepairString(contract, "workflow_path") != lifecycleQualificationTrustV1Workflow ||
		strictRepairString(contract, "governance_test_path") != lifecycleQualificationTrustV1Test {
		t.Fatal("lifecycle qualification evidence trust predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{lifecycleQualificationTrustV1Workflow, lifecycleQualificationTrustV1Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || lifecycleQualificationTrustV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, lifecycleQualificationTrustV1Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, lifecycleQualificationTrustV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-lifecycle-qualification-evidence-trust-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != lifecycleQualificationTrustV1PredHash {
		t.Fatal("lifecycle qualification evidence trust receipt sequencing drifted")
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
	if err := strictRepairExactKeys(files, lifecycleQualificationTrustV1Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range lifecycleQualificationTrustV1Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || lifecycleQualificationTrustV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, lifecycleQualificationTrustV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range lifecycleQualificationTrustV1LaneKeys {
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

func TestPostEvent181LifecycleQualificationEvidenceTrustV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, lifecycleQualificationTrustV1Contract)
	cases := map[string][]byte{
		"duplicate":  []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1)),
		"unknown":    []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
		"case alias": []byte(strings.Replace(string(raw), `"schema_version":`, `"Schema_Version":"alias","schema_version":`, 1)),
	}
	for name, candidate := range cases {
		if _, err := strictRepairObject(candidate, lifecycleQualificationTrustV1ContractKeys); err == nil {
			t.Fatalf("%s JSON admitted", name)
		}
	}
}

func lifecycleQualificationTrustV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", lifecycleQualificationTrustV1Pred))
	if len(predTouches) != 1 || predTouches[0] != lifecycleQualificationTrustV1PredHead {
		t.Fatal("lifecycle qualification evidence trust predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", lifecycleQualificationTrustV1Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("lifecycle qualification evidence trust workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predTouches[0] {
		t.Fatal("lifecycle qualification evidence trust routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != lifecycleQualificationTrustV1Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", lifecycleQualificationTrustV1Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("lifecycle qualification evidence trust receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != lifecycleQualificationTrustV1Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), lifecycleQualificationTrustV1Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func lifecycleQualificationTrustV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
