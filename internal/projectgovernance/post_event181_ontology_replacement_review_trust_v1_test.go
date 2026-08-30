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
	ontologyReplacementTrustV1Contract = "config/post-event181-ontology-replacement-review-trust-v1-contract.json"
	ontologyReplacementTrustV1Receipt  = "config/post-event181-ontology-replacement-review-trust-v1-validation-receipt.json"
	ontologyReplacementTrustV1Workflow = ".github/workflows/pr-post-event181-ontology-replacement-review-trust-v1-self-hosted-validation.yml"
	ontologyReplacementTrustV1Test     = "internal/projectgovernance/post_event181_ontology_replacement_review_trust_v1_test.go"
	ontologyReplacementTrustV1Source   = "internal/modexpansion/ontology_replacement_trust.go"
	ontologyReplacementTrustV1SourceT  = "internal/modexpansion/ontology_replacement_trust_test.go"
	ontologyReplacementTrustV1Pred     = "config/post-event181-progressive-qa-evidence-trust-freshness-v1-validation-receipt.json"
	ontologyReplacementTrustV1PredHash = "85B455B88BCCFFD88602CF1E1B4549E9C5AA61B6AFF74A22596A5E715E28E4A0"
	ontologyReplacementTrustV1PredHead = "5130f5a6e94dae59e9a00ed3e8f86960930d55e5"
)

var ontologyReplacementTrustV1Implementation = []string{
	ontologyReplacementTrustV1Contract, ontologyReplacementTrustV1Source, ontologyReplacementTrustV1SourceT, ontologyReplacementTrustV1Test,
}

var ontologyReplacementTrustV1ContractKeys = []string{
	"bound_file_sha256", "canonical_gap_register_issue", "canonical_trust_policy_identity_required",
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"exact_contract_top_level_fields_required", "exact_review_evidence_bytes_binding_required",
	"exact_receipt_top_level_fields_required", "exact_safety_boundary_required",
	"exact_typed_review_subject_coverage_required", "exact_validation_lanes_required",
	"execution_authority_granted", "full_repository_regression_required", "game_or_mo2_access_authorized",
	"gap_item", "go_mod_verify_required", "go_vet_required", "governance_test_path",
	"historical_ontology_and_replacement_trust_assertions_not_sufficient", "implementation_paths",
	"independent_review_chronology_required", "subject_specific_maximum_freshness_required",
	"ontology_and_graph_identity_binding_required", "mutation_authority_granted",
	"operational_capacity_consumption_authorized", "planning_only", "predecessor_receipt_path",
	"predecessor_receipt_sha256", "producer_reviewer_independence_required", "production_merge_authorized",
	"public_release_authorized", "public_release_boundary", "read_only", "read_only_hardware_validation_required",
	"receipt_head_revalidation_required", "receipt_only_child_required", "rehashed_caller_assertions_rejected",
	"reproducible_windows_runtime_identity_required", "runtime_execution_capture_or_mutation_authority_denied_required",
	"untrusted_or_missing_review_evidence_never_pass", "safety_boundary", "schema_version",
	"scope", "self_hosted_codeql_sarif_required", "source_promotion_authorized", "status",
	"self_asserted_trust_cannot_claim_independent_review", "trust_root_identity_required",
	"trusted_producer_allowlist_required", "trusted_reviewer_allowlist_required",
	"utf16_secret_scan_required", "utf8_secret_scan_required", "workflow_path",
}

var ontologyReplacementTrustV1ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary",
	"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation",
	"safety_boundary", "schema_version", "scope", "source_promotion_authorized", "status", "validation_lanes",
}

var ontologyReplacementTrustV1LaneKeys = []string{
	"canonical_formatting", "canonical_trust_policy_identity", "clean_tree", "codeql_sarif",
	"event182_authorized", "exact_contract_top_level_fields", "exact_review_evidence_bytes_binding",
	"exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary",
	"exact_typed_review_subject_coverage", "exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized",
	"go_mod_verify", "go_vet", "historical_ontology_and_replacement_trust_assertions_not_sufficient",
	"independent_review_chronology", "subject_specific_maximum_freshness",
	"ontology_and_graph_identity_binding", "legacy_3000_5000_scale_continuity",
	"operational_capacity_consumption_authorized", "predecessor_receipt_continuity",
	"producer_reviewer_independence", "production_merge_authorized", "public_release_authorized",
	"public_snapshot_authorized", "read_only_hardware_validation", "rehashed_caller_assertions_rejection",
	"reproducible_windows_runtime_identity", "runtime_execution_capture_or_mutation_authority_denied",
	"runtime_execution_capture_or_mutation_authority_granted", "untrusted_or_missing_review_evidence_never_pass",
	"scheme_b_isolation", "source_promotion_authorized", "self_asserted_trust_cannot_claim_independent_review",
	"trust_root_identity", "trusted_producer_allowlist", "trusted_reviewer_allowlist",
	"utf16_secret_scan", "utf8_secret_scan", "windows_race", "windows_race_pass_claimed",
	"windows_race_tests_executed",
}

func TestPostEvent181OntologyReplacementReviewTrustV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := ontologyReplacementTrustV1Topology(t, root)
	raw := event176GitFileBytes(t, root, bindingRef, ontologyReplacementTrustV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, ontologyReplacementTrustV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-ontology-replacement-review-trust-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_ONTOLOGY_REPLACEMENT_REVIEW_TRUST_V1" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "ONTOLOGY_REPLACEMENT_REVIEW_TRUST" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" {
		t.Fatal("ontology replacement review trust checkpoint identity drifted")
	}
	for _, key := range []string{
		"historical_ontology_and_replacement_trust_assertions_not_sufficient",
		"exact_typed_review_subject_coverage_required", "exact_review_evidence_bytes_binding_required",
		"canonical_trust_policy_identity_required", "trust_root_identity_required",
		"trusted_producer_allowlist_required", "trusted_reviewer_allowlist_required",
		"producer_reviewer_independence_required", "independent_review_chronology_required",
		"subject_specific_maximum_freshness_required", "ontology_and_graph_identity_binding_required",
		"runtime_execution_capture_or_mutation_authority_denied_required", "rehashed_caller_assertions_rejected",
		"untrusted_or_missing_review_evidence_never_pass", "self_asserted_trust_cannot_claim_independent_review",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required", "exact_safety_boundary_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required",
		"utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("ontology replacement review trust control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("ontology replacement review trust authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, ontologyReplacementTrustV1Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, ontologyReplacementTrustV1Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != ontologyReplacementTrustV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != ontologyReplacementTrustV1PredHash ||
		ontologyReplacementTrustV1SHA256(event176CapabilityReadFile(t, root, ontologyReplacementTrustV1Pred)) != ontologyReplacementTrustV1PredHash ||
		strictRepairString(contract, "workflow_path") != ontologyReplacementTrustV1Workflow ||
		strictRepairString(contract, "governance_test_path") != ontologyReplacementTrustV1Test {
		t.Fatal("ontology replacement review trust predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{ontologyReplacementTrustV1Workflow, ontologyReplacementTrustV1Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || ontologyReplacementTrustV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, ontologyReplacementTrustV1Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, ontologyReplacementTrustV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-ontology-replacement-review-trust-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != ontologyReplacementTrustV1PredHash {
		t.Fatal("ontology replacement review trust receipt sequencing drifted")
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
	if err := strictRepairExactKeys(files, ontologyReplacementTrustV1Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range ontologyReplacementTrustV1Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || ontologyReplacementTrustV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, ontologyReplacementTrustV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range ontologyReplacementTrustV1LaneKeys {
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

func TestPostEvent181OntologyReplacementReviewTrustV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, ontologyReplacementTrustV1Contract)
	cases := map[string][]byte{
		"duplicate":  []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1)),
		"unknown":    []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
		"case alias": []byte(strings.Replace(string(raw), `"schema_version":`, `"Schema_Version":"alias","schema_version":`, 1)),
	}
	for name, candidate := range cases {
		if _, err := strictRepairObject(candidate, ontologyReplacementTrustV1ContractKeys); err == nil {
			t.Fatalf("%s JSON admitted", name)
		}
	}
}

func ontologyReplacementTrustV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", ontologyReplacementTrustV1Pred))
	if len(predTouches) != 1 || predTouches[0] != ontologyReplacementTrustV1PredHead {
		t.Fatal("ontology replacement review trust predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", ontologyReplacementTrustV1Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("ontology replacement review trust workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != predTouches[0] {
		t.Fatal("ontology replacement review trust routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != ontologyReplacementTrustV1Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", ontologyReplacementTrustV1Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("ontology replacement review trust receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != ontologyReplacementTrustV1Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), ontologyReplacementTrustV1Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func ontologyReplacementTrustV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
