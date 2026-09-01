package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"os/exec"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	dependencyAttestationBindingV1Contract = "config/post-event181-dependency-sbom-license-artifact-attestation-selection-trusted-coverage-static-analysis-baseline-blockade-v1-contract.json"
	dependencyAttestationBindingV1Receipt  = "config/post-event181-dependency-sbom-license-artifact-attestation-selection-trusted-coverage-static-analysis-baseline-blockade-v1-validation-receipt.json"
	dependencyAttestationBindingV1Workflow = ".github/workflows/pr-post-event181-dependency-sbom-license-artifact-attestation-selection-trusted-coverage-static-analysis-baseline-blockade-v1-retry1-self-hosted-validation.yml"
	dependencyAttestationBindingV1Test     = "internal/projectgovernance/post_event181_dependency_sbom_license_artifact_attestation_selection_trusted_coverage_static_analysis_baseline_blockade_v1_test.go"
	dependencyAttestationBindingV1Source   = "internal/releaseattestation/selection_trusted_coverage_static_analysis_baseline_dependency_sbom_license_artifact_attestation_blockade.go"
	dependencyAttestationBindingV1SourceT  = "internal/releaseattestation/selection_trusted_coverage_static_analysis_baseline_dependency_sbom_license_artifact_attestation_blockade_test.go"
	dependencyAttestationBindingV1Pred     = "config/post-event181-coverage-static-analysis-baseline-selection-trusted-branch-evidence-retention-plan-blockade-v1-validation-receipt.json"
	dependencyAttestationBindingV1PredHead = "5138f6a464cc3f28aac6943ebb4a5e1ba38ad184"
	dependencyAttestationBindingV1PredHash = "980B3C7FE4A4ED3081C3861E139BF2227A1981562D772BF6DEBBACFB9E71B19E"
)

var dependencyAttestationBindingV1Implementation = []string{
	dependencyAttestationBindingV1Contract,
	dependencyAttestationBindingV1Source,
	dependencyAttestationBindingV1SourceT,
	dependencyAttestationBindingV1Test,
}

var dependencyAttestationBindingV1ContractKeys = []string{
	"authority_widened_coverage_static_analysis_baseline_blockade_rejected",
	"bound_file_sha256",
	"canonical_formatting_required",
	"canonical_gap_register_issue",
	"capture_authority_granted",
	"consumes_event_identity",
	"development_only",
	"event182_authorized",
	"exact_contract_top_level_fields_required",
	"exact_receipt_top_level_fields_required",
	"exact_safety_boundary_required",
	"exact_validation_lanes_required",
	"execution_authority_granted",
	"full_repository_regression_required",
	"game_or_mo2_access_authorized",
	"gap_item",
	"go_mod_verify_required",
	"go_vet_required",
	"governance_test_path",
	"historical_releaseattestation_verify_decode_apis_unchanged_required",
	"implementation_paths",
	"missing_or_drifted_coverage_static_analysis_baseline_blockade_rejected",
	"mutation_authority_granted",
	"operational_capacity_consumption_authorized",
	"planning_only",
	"predecessor_receipt_path",
	"predecessor_receipt_sha256",
	"production_merge_authorized",
	"public_release_authorized",
	"public_release_boundary",
	"read_only",
	"read_only_hardware_validation_required",
	"receipt_head_revalidation_required",
	"receipt_only_child_required",
	"reproducible_windows_runtime_identity_required",
	"vulnerability_scanner_advisory_data_identity_dependency_inventory_sbom_license_provenance_artifact_checksum_reproducible_build_signing_attestation_policy_release_qualification_authority_denied_required",
	"safety_boundary",
	"schema_version",
	"scope",
	"selection_trusted_coverage_static_analysis_baseline_blockade_required",
	"self_hosted_codeql_sarif_required",
	"source_promotion_authorized",
	"status",
	"upstream_selection_trust_lineage_identity_required",
	"utf16_secret_scan_required",
	"utf8_secret_scan_required",
	"coverage_static_analysis_baseline_blockade_binding_identity_required",
	"workflow_path",
}

var dependencyAttestationBindingV1ReceiptKeys = []string{
	"capture_authority_granted",
	"consumes_event_identity",
	"development_only",
	"event182_authorized",
	"execution_authority_granted",
	"game_or_mo2_access_authorized",
	"implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation",
	"mutation_authority_granted",
	"non_self_validating_receipt",
	"operational_capacity_consumption_authorized",
	"predecessor_receipt_sha256",
	"production_merge_authorized",
	"public_release_authorized",
	"public_release_boundary",
	"receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation",
	"safety_boundary",
	"schema_version",
	"scope",
	"source_promotion_authorized",
	"status",
	"validation_lanes",
}

var dependencyAttestationBindingV1LaneKeys = []string{
	"authority_widened_coverage_static_analysis_baseline_blockade_rejection",
	"canonical_formatting",
	"clean_tree",
	"codeql_sarif",
	"event182_authorized",
	"exact_contract_top_level_fields",
	"exact_head_checkout",
	"exact_receipt_top_level_fields",
	"exact_safety_boundary",
	"exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips",
	"game_or_mo2_access_authorized",
	"go_mod_verify",
	"go_vet",
	"historical_releaseattestation_verify_decode_api_continuity",
	"legacy_3000_5000_scale_continuity",
	"missing_or_drifted_coverage_static_analysis_baseline_blockade_rejection",
	"operational_capacity_consumption_authorized",
	"predecessor_receipt_continuity",
	"production_merge_authorized",
	"public_release_authorized",
	"public_snapshot_authorized",
	"read_only_hardware_validation",
	"reproducible_windows_runtime_identity",
	"vulnerability_scanner_advisory_data_identity_dependency_inventory_sbom_license_provenance_artifact_checksum_reproducible_build_signing_attestation_policy_release_qualification_authority_denied",
	"runtime_execution_capture_or_mutation_authority_granted",
	"scheme_b_isolation",
	"selection_trusted_coverage_static_analysis_baseline_blockade",
	"source_promotion_authorized",
	"upstream_selection_trust_lineage_identity",
	"utf16_secret_scan",
	"utf8_secret_scan",
	"windows_race",
	"windows_race_pass_claimed",
	"windows_race_tests_executed",
	"coverage_static_analysis_baseline_blockade_binding_identity",
}

func TestPostEvent181DependencySBOMLicenseArtifactAttestationSelectionTrustedCoverageStaticAnalysisBaselineBlockadeV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := dependencyAttestationBindingV1Topology(t, root)
	raw := dependencyAttestationBindingV1GitFileBytes(t, root, bindingRef, dependencyAttestationBindingV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, dependencyAttestationBindingV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-dependency-sbom-license-artifact-attestation-selection-trusted-coverage-static-analysis-baseline-blockade-v1-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_DEPENDENCY_SBOM_LICENSE_ARTIFACT_ATTESTATION_SELECTION_TRUSTED_COVERAGE_STATIC_ANALYSIS_BASELINE_BLOCKADE_V1" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") || !strictRepairBool(contract, "read_only") ||
		strictRepairBool(contract, "consumes_event_identity") || fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "DEPENDENCY_SBOM_LICENSE_ARTIFACT_ATTESTATION_SELECTION_TRUSTED_COVERAGE_STATIC_ANALYSIS_BASELINE_BLOCKADE_V1" {
		t.Fatal("dependency-attestation checkpoint identity drifted")
	}
	for _, key := range []string{
		"selection_trusted_coverage_static_analysis_baseline_blockade_required",
		"coverage_static_analysis_baseline_blockade_binding_identity_required",
		"missing_or_drifted_coverage_static_analysis_baseline_blockade_rejected",
		"authority_widened_coverage_static_analysis_baseline_blockade_rejected",
		"historical_releaseattestation_verify_decode_apis_unchanged_required",
		"vulnerability_scanner_advisory_data_identity_dependency_inventory_sbom_license_provenance_artifact_checksum_reproducible_build_signing_attestation_policy_release_qualification_authority_denied_required",
		"upstream_selection_trust_lineage_identity_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required", "exact_validation_lanes_required", "exact_safety_boundary_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required", "self_hosted_codeql_sarif_required",
		"receipt_only_child_required", "receipt_head_revalidation_required", "canonical_formatting_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("dependency-attestation control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted",
		"mutation_authority_granted", "event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("dependency-attestation authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, dependencyAttestationBindingV1Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, dependencyAttestationBindingV1Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != dependencyAttestationBindingV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != dependencyAttestationBindingV1PredHash ||
		dependencyAttestationBindingV1SHA256(event176CapabilityReadFile(t, root, dependencyAttestationBindingV1Pred)) != dependencyAttestationBindingV1PredHash ||
		strictRepairString(contract, "workflow_path") != dependencyAttestationBindingV1Workflow ||
		strictRepairString(contract, "governance_test_path") != dependencyAttestationBindingV1Test {
		t.Fatal("dependency-attestation predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{dependencyAttestationBindingV1Workflow, dependencyAttestationBindingV1Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		var boundRaw []byte
		if path == dependencyAttestationBindingV1Workflow {
			boundRaw = event176CapabilityReadFile(t, root, path)
		} else {
			boundRaw = dependencyAttestationBindingV1GitFileBytes(t, root, bindingRef, path)
		}
		if !event176CapabilityValidSHA256(want) || dependencyAttestationBindingV1SHA256(boundRaw) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		return
	}
	receiptRaw := dependencyAttestationBindingV1GitFileBytes(t, root, receiptHead, dependencyAttestationBindingV1Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, dependencyAttestationBindingV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-dependency-sbom-license-artifact-attestation-selection-trusted-coverage-static-analysis-baseline-blockade-v1-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") || strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != dependencyAttestationBindingV1PredHash {
		t.Fatal("dependency-attestation receipt sequencing drifted")
	}
	for _, key := range []string{
		"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "production_merge_authorized",
		"public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("receipt authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))
	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, dependencyAttestationBindingV1Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range dependencyAttestationBindingV1Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || dependencyAttestationBindingV1SHA256(dependencyAttestationBindingV1GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, dependencyAttestationBindingV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range dependencyAttestationBindingV1LaneKeys {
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

func TestPostEvent181DependencySBOMLicenseArtifactAttestationSelectionTrustedCoverageStaticAnalysisBaselineBlockadeV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, dependencyAttestationBindingV1Contract)
	for name, candidate := range map[string][]byte{
		"duplicate":  []byte(strings.Replace(string(raw), "\"schema_version\":", "\"schema_version\":\"duplicate\",\"schema_version\":", 1)),
		"unknown":    []byte(strings.Replace(string(raw), "\"schema_version\":", "\"unknown\":false,\"schema_version\":", 1)),
		"case alias": []byte(strings.Replace(string(raw), "\"schema_version\":", "\"Schema_Version\":\"alias\",\"schema_version\":", 1)),
	} {
		if _, err := strictRepairObject(candidate, dependencyAttestationBindingV1ContractKeys); err == nil {
			t.Fatalf("%s JSON admitted", name)
		}
	}
}

func dependencyAttestationBindingV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", dependencyAttestationBindingV1Pred))
	if len(predTouches) != 1 || predTouches[0] != dependencyAttestationBindingV1PredHead {
		t.Fatal("coverage-static-analysis-baseline predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", dependencyAttestationBindingV1Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("dependency-attestation workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(parents) != 2 || parents[1] != predTouches[0] {
		t.Fatal("dependency-attestation routing parent drifted")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != dependencyAttestationBindingV1Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", dependencyAttestationBindingV1Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("dependency-attestation receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents = strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != dependencyAttestationBindingV1Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents = strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), dependencyAttestationBindingV1Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func dependencyAttestationBindingV1GitFileBytes(t *testing.T, root, commit, path string) []byte {
	t.Helper()
	output, err := exec.Command("git", "-C", root, "cat-file", "blob", commit+":"+path).Output()
	if err != nil {
		t.Fatalf("read historical blob %s: %v", path, err)
	}
	return output
}
func dependencyAttestationBindingV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
