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
	operationalControlPlaneKernelBindingV1Contract = "config/post-event181-operational-control-plane-kernel-selection-trusted-verified-master-source-set-blockade-v1-contract.json"
	operationalControlPlaneKernelBindingV1Receipt  = "config/post-event181-operational-control-plane-kernel-selection-trusted-verified-master-source-set-blockade-v1-validation-receipt.json"
	operationalControlPlaneKernelBindingV1Workflow = ".github/workflows/pr-post-event181-operational-control-plane-kernel-selection-trusted-verified-master-source-set-blockade-v1-retry1-self-hosted-validation.yml"
	operationalControlPlaneKernelBindingV1Test     = "internal/projectgovernance/post_event181_operational_control_plane_kernel_selection_trusted_verified_master_source_set_blockade_v1_test.go"
	operationalControlPlaneKernelBindingV1Source   = "internal/controlplanekernel/selection_trusted_verified_master_source_set_operational_control_plane_kernel_blockade.go"
	operationalControlPlaneKernelBindingV1SourceT  = "internal/controlplanekernel/selection_trusted_verified_master_source_set_operational_control_plane_kernel_blockade_test.go"
	operationalControlPlaneKernelBindingV1Pred     = "config/post-event181-verified-master-source-set-selection-trusted-transitive-master-source-verification-blockade-v1-validation-receipt.json"
	operationalControlPlaneKernelBindingV1PredHead = "60dff747ec06cff72fb85576909bf5d66d646878"
	operationalControlPlaneKernelBindingV1PredHash = "48D798CD824A3795D4834BCDEC87931A7E4AFFFA2498F3EDF4C1939790572153"
)

var operationalControlPlaneKernelBindingV1Implementation = []string{
	operationalControlPlaneKernelBindingV1Contract,
	operationalControlPlaneKernelBindingV1Source,
	operationalControlPlaneKernelBindingV1SourceT,
	operationalControlPlaneKernelBindingV1Test,
}

var operationalControlPlaneKernelBindingV1ContractKeys = []string{
	"authority_widened_verified_master_source_set_blockade_rejected",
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
	"state_task_document_ingestion_option_state_task_validation_tier_selection_dispatch_read_only_dispatch_mutation_proposal_lease_proposal_lease_cas_failure_budget_dirty_scope_decision_build_emission_and_identity_claim_authority_denied_required",
	"verified_master_source_set_blockade_binding_identity_required",
	"full_repository_regression_required",
	"game_or_mo2_access_authorized",
	"gap_item",
	"go_mod_verify_required",
	"go_vet_required",
	"governance_test_path",
	"historical_controlplanekernel_build_api_unchanged_required",
	"implementation_paths",
	"missing_or_drifted_verified_master_source_set_blockade_rejected",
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
	"safety_boundary",
	"schema_version",
	"scope",
	"selection_trusted_verified_master_source_set_blockade_required",
	"self_hosted_codeql_sarif_required",
	"source_promotion_authorized",
	"status",
	"upstream_selection_trust_lineage_identity_required",
	"utf16_secret_scan_required",
	"utf8_secret_scan_required",
	"workflow_path",
}

var operationalControlPlaneKernelBindingV1ReceiptKeys = []string{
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

var operationalControlPlaneKernelBindingV1LaneKeys = []string{
	"authority_widened_verified_master_source_set_blockade_rejection",
	"canonical_formatting",
	"clean_tree",
	"codeql_sarif",
	"event182_authorized",
	"exact_contract_top_level_fields",
	"exact_head_checkout",
	"exact_receipt_top_level_fields",
	"exact_safety_boundary",
	"exact_validation_lanes",
	"state_task_document_ingestion_option_state_task_validation_tier_selection_dispatch_read_only_dispatch_mutation_proposal_lease_proposal_lease_cas_failure_budget_dirty_scope_decision_build_emission_and_identity_claim_authority_denied",
	"verified_master_source_set_blockade_binding_identity",
	"full_repository_regression_without_receipt_test_skips",
	"game_or_mo2_access_authorized",
	"go_mod_verify",
	"go_vet",
	"historical_controlplanekernel_build_api_continuity",
	"legacy_3000_5000_scale_continuity",
	"missing_or_drifted_verified_master_source_set_blockade_rejection",
	"operational_capacity_consumption_authorized",
	"predecessor_receipt_continuity",
	"production_merge_authorized",
	"public_release_authorized",
	"public_snapshot_authorized",
	"read_only_hardware_validation",
	"reproducible_windows_runtime_identity",
	"runtime_execution_capture_or_mutation_authority_granted",
	"scheme_b_isolation",
	"selection_trusted_verified_master_source_set_blockade",
	"source_promotion_authorized",
	"upstream_selection_trust_lineage_identity",
	"utf16_secret_scan",
	"utf8_secret_scan",
	"windows_race",
	"windows_race_pass_claimed",
	"windows_race_tests_executed",
}

func TestPostEvent181OperationalControlPlaneKernelSelectionTrustedVerifiedMasterSourceSetBlockadeV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := operationalControlPlaneKernelBindingV1Topology(t, root)
	raw := event176GitFileBytes(t, root, bindingRef, operationalControlPlaneKernelBindingV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, operationalControlPlaneKernelBindingV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-operational-control-plane-kernel-selection-trusted-verified-master-source-set-blockade-v1-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_OPERATIONAL_CONTROL_PLANE_KERNEL_SELECTION_TRUSTED_VERIFIED_MASTER_SOURCE_SET_BLOCKADE_V1" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") || !strictRepairBool(contract, "read_only") ||
		strictRepairBool(contract, "consumes_event_identity") || fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "OPERATIONAL_CONTROL_PLANE_KERNEL_SELECTION_TRUSTED_VERIFIED_MASTER_SOURCE_SET_BLOCKADE_V1" {
		t.Fatal("operational-control-plane-kernel checkpoint identity drifted")
	}
	for _, key := range []string{
		"selection_trusted_verified_master_source_set_blockade_required",
		"verified_master_source_set_blockade_binding_identity_required",
		"missing_or_drifted_verified_master_source_set_blockade_rejected",
		"authority_widened_verified_master_source_set_blockade_rejected",
		"historical_controlplanekernel_build_api_unchanged_required",
		"state_task_document_ingestion_option_state_task_validation_tier_selection_dispatch_read_only_dispatch_mutation_proposal_lease_proposal_lease_cas_failure_budget_dirty_scope_decision_build_emission_and_identity_claim_authority_denied_required",
		"upstream_selection_trust_lineage_identity_required",
		"exact_contract_top_level_fields_required",
		"exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required",
		"exact_safety_boundary_required",
		"full_repository_regression_required",
		"go_mod_verify_required",
		"go_vet_required",
		"utf8_secret_scan_required",
		"utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required",
		"read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required",
		"receipt_only_child_required",
		"receipt_head_revalidation_required",
		"canonical_formatting_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("operational-control-plane-kernel control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized",
		"game_or_mo2_access_authorized",
		"execution_authority_granted",
		"capture_authority_granted",
		"mutation_authority_granted",
		"event182_authorized",
		"production_merge_authorized",
		"public_release_authorized",
		"source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("operational-control-plane-kernel authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, operationalControlPlaneKernelBindingV1Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, operationalControlPlaneKernelBindingV1Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != operationalControlPlaneKernelBindingV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != operationalControlPlaneKernelBindingV1PredHash ||
		operationalControlPlaneKernelBindingV1SHA256(event176CapabilityReadFile(t, root, operationalControlPlaneKernelBindingV1Pred)) != operationalControlPlaneKernelBindingV1PredHash ||
		strictRepairString(contract, "workflow_path") != operationalControlPlaneKernelBindingV1Workflow ||
		strictRepairString(contract, "governance_test_path") != operationalControlPlaneKernelBindingV1Test {
		t.Fatal("operational-control-plane-kernel predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{operationalControlPlaneKernelBindingV1Workflow, operationalControlPlaneKernelBindingV1Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		var boundRaw []byte
		if path == operationalControlPlaneKernelBindingV1Workflow {
			boundRaw = event176CapabilityReadFile(t, root, path)
		} else {
			boundRaw = event176GitFileBytes(t, root, bindingRef, path)
		}
		if !event176CapabilityValidSHA256(want) || operationalControlPlaneKernelBindingV1SHA256(boundRaw) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, operationalControlPlaneKernelBindingV1Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, operationalControlPlaneKernelBindingV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-operational-control-plane-kernel-selection-trusted-verified-master-source-set-blockade-v1-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") ||
		!strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != operationalControlPlaneKernelBindingV1PredHash {
		t.Fatal("operational-control-plane-kernel receipt sequencing drifted")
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
	if err := strictRepairExactKeys(files, operationalControlPlaneKernelBindingV1Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range operationalControlPlaneKernelBindingV1Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || operationalControlPlaneKernelBindingV1SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, operationalControlPlaneKernelBindingV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range operationalControlPlaneKernelBindingV1LaneKeys {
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

func TestPostEvent181OperationalControlPlaneKernelSelectionTrustedVerifiedMasterSourceSetBlockadeV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, operationalControlPlaneKernelBindingV1Contract)
	for name, candidate := range map[string][]byte{
		"duplicate":  []byte(strings.Replace(string(raw), "\"schema_version\":", "\"schema_version\":\"duplicate\",\"schema_version\":", 1)),
		"unknown":    []byte(strings.Replace(string(raw), "\"schema_version\":", "\"unknown\":false,\"schema_version\":", 1)),
		"case alias": []byte(strings.Replace(string(raw), "\"schema_version\":", "\"Schema_Version\":\"alias\",\"schema_version\":", 1)),
	} {
		if _, err := strictRepairObject(candidate, operationalControlPlaneKernelBindingV1ContractKeys); err == nil {
			t.Fatalf("%s JSON admitted", name)
		}
	}
}

func operationalControlPlaneKernelBindingV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", operationalControlPlaneKernelBindingV1Pred))
	if len(predTouches) != 1 || predTouches[0] != operationalControlPlaneKernelBindingV1PredHead {
		t.Fatal("transitive-master-source-verification predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", operationalControlPlaneKernelBindingV1Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("operational-control-plane-kernel workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(parents) != 2 || parents[1] != predTouches[0] {
		t.Fatal("verified-master-source-set routing parent drifted")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != operationalControlPlaneKernelBindingV1Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", operationalControlPlaneKernelBindingV1Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("operational-control-plane-kernel receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents = strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != operationalControlPlaneKernelBindingV1Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents = strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), operationalControlPlaneKernelBindingV1Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func operationalControlPlaneKernelBindingV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
