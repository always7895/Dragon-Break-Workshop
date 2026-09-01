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
	archiveIdentitySelectionV1Contract            = "config/post-event181-deterministic-archive-identity-selection-trusted-scene-residency-bounded-solver-blockade-v1-contract.json"
	archiveIdentitySelectionV1Receipt             = "config/post-event181-deterministic-archive-identity-selection-trusted-scene-residency-bounded-solver-blockade-v1-validation-receipt.json"
	archiveIdentitySelectionV1Workflow            = ".github/workflows/pr-post-event181-deterministic-archive-identity-selection-trusted-scene-residency-bounded-solver-blockade-v1-self-hosted-validation.yml"
	archiveIdentitySelectionV1Test                = "internal/projectgovernance/post_event181_deterministic_archive_identity_selection_trusted_scene_residency_bounded_solver_blockade_v1_test.go"
	archiveIdentitySelectionV1Source              = "internal/modarchive/selection_trusted_scene_residency_bounded_solver_deterministic_archive_identity_blockade.go"
	archiveIdentitySelectionV1SourceTest          = "internal/modarchive/selection_trusted_scene_residency_bounded_solver_deterministic_archive_identity_blockade_test.go"
	archiveIdentitySelectionV1Pred                = "config/post-event181-scene-residency-bounded-solver-selection-trusted-typed-evidence-blockade-v1-validation-receipt.json"
	archiveIdentitySelectionV1PredHead            = "03c08db57fc0c630615d2a69930add1a12532d55"
	archiveIdentitySelectionV1PredHash            = "A581C7BAFCA4FAE535888848BB038BD74A195ED4E7E7CFABA0308EC0EA28CB02"
	archiveIdentitySelectionV1PredecessorContract = "config/post-event181-scene-residency-bounded-solver-selection-trusted-typed-evidence-blockade-v1-contract.json"
	archiveIdentitySelectionV1PredecessorSource   = "internal/qualification/selection_trusted_typed_evidence_scene_residency_bounded_solver_blockade.go"
	archiveIdentitySelectionV1PredecessorTest     = "internal/qualification/selection_trusted_typed_evidence_scene_residency_bounded_solver_blockade_test.go"
	archiveIdentitySelectionV1PredecessorGov      = "internal/projectgovernance/post_event181_scene_residency_bounded_solver_selection_trusted_typed_evidence_blockade_v1_test.go"
	archiveIdentitySelectionV1HistoricalSource    = "internal/modarchive/archive.go"
	archiveIdentitySelectionV1HistoricalTest      = "internal/modarchive/realtransaction_test.go"
	archiveIdentitySelectionV1HistoricalContract  = "config/post-event181-archive-content-identity-canonical-v1-contract.json"
	archiveIdentitySelectionV1HistoricalReceipt   = "config/post-event181-archive-content-identity-canonical-v1-validation-receipt.json"
	archiveIdentitySelectionV1HistoricalWorkflow  = ".github/workflows/pr-post-event181-archive-content-identity-canonical-v1-self-hosted-validation.yml"
	archiveIdentitySelectionV1HistoricalGov       = "internal/projectgovernance/post_event181_archive_content_identity_canonical_v1_test.go"
)

var archiveIdentitySelectionV1Implementation = []string{
	archiveIdentitySelectionV1Contract,
	archiveIdentitySelectionV1Source,
	archiveIdentitySelectionV1SourceTest,
	archiveIdentitySelectionV1Test,
}

var archiveIdentitySelectionV1ContractKeys = []string{
	"authority_widened_scene_residency_bounded_solver_blockade_rejected", "bound_file_sha256", "canonical_formatting_required", "canonical_gap_register_issue",
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required", "exact_safety_boundary_required", "exact_validation_lanes_required",
	"execution_authority_granted", "full_repository_regression_required", "game_or_mo2_access_authorized", "gap_item",
	"go_mod_verify_required", "go_vet_required", "governance_test_path",
	"historical_archive_identity_implementation_continuity_required", "historical_archive_identity_receipt_continuity_required",
	"historical_archive_identity_regression_continuity_required", "historical_archive_identity_contract_workflow_governance_continuity_required",
	"implementation_paths", "missing_or_drifted_scene_residency_bounded_solver_blockade_rejected", "mutation_authority_granted",
	"operational_capacity_consumption_authorized", "planning_only", "predecessor_receipt_path", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary", "read_only",
	"read_only_hardware_validation_required", "receipt_head_revalidation_required", "receipt_only_child_required", "reproducible_windows_runtime_identity_required",
	"safety_boundary", "archive_read_identity_content_lock_transaction_authority_denied_required", "schema_version", "scope",
	"selection_trusted_scene_residency_bounded_solver_blockade_required", "self_hosted_codeql_sarif_required", "source_promotion_authorized", "status",
	"scene_residency_bounded_solver_blockade_binding_identity_required", "upstream_selection_trust_lineage_identity_required",
	"utf16_secret_scan_required", "utf8_secret_scan_required", "workflow_path",
}

var archiveIdentitySelectionV1ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized", "execution_authority_granted",
	"game_or_mo2_access_authorized", "implementation_file_sha256", "implementation_validation_completed_before_receipt_creation",
	"mutation_authority_granted", "non_self_validating_receipt", "operational_capacity_consumption_authorized", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary", "receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation", "safety_boundary", "schema_version", "scope", "source_promotion_authorized", "status", "validation_lanes",
}

var archiveIdentitySelectionV1LaneKeys = []string{
	"authority_widened_scene_residency_bounded_solver_blockade_rejection", "canonical_formatting", "clean_tree", "codeql_sarif",
	"event182_authorized", "exact_contract_top_level_fields", "exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized", "go_mod_verify", "go_vet",
	"historical_archive_identity_implementation_continuity", "historical_archive_identity_receipt_continuity", "historical_archive_identity_regression_continuity",
	"historical_archive_identity_contract_workflow_governance_continuity", "legacy_3000_5000_scale_continuity",
	"missing_or_drifted_scene_residency_bounded_solver_blockade_rejection", "operational_capacity_consumption_authorized", "predecessor_receipt_continuity",
	"production_merge_authorized", "public_release_authorized", "public_snapshot_authorized", "read_only_hardware_validation", "reproducible_windows_runtime_identity",
	"runtime_execution_capture_or_mutation_authority_granted", "deterministic_archive_identity_selection_trusted_scene_residency_bounded_solver_blockade",
	"archive_read_identity_content_lock_transaction_authority_denied", "scheme_b_isolation", "selection_trusted_scene_residency_bounded_solver_blockade",
	"source_promotion_authorized", "scene_residency_bounded_solver_blockade_binding_identity", "upstream_selection_trust_lineage_identity",
	"utf16_secret_scan", "utf8_secret_scan", "windows_race", "windows_race_pass_claimed", "windows_race_tests_executed",
}

func TestPostEvent181DeterministicArchiveIdentitySelectionTrustedSceneResidencyBoundedSolverBlockadeV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := archiveIdentitySelectionV1Topology(t, root)
	raw := archiveIdentitySelectionV1GitFileBytes(t, root, bindingRef, archiveIdentitySelectionV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, archiveIdentitySelectionV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-deterministic-archive-identity-selection-trusted-scene-residency-bounded-solver-blockade-v1-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_DETERMINISTIC_ARCHIVE_IDENTITY_SELECTION_TRUSTED_SCENE_RESIDENCY_BOUNDED_SOLVER_BLOCKADE_V1" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") || !strictRepairBool(contract, "read_only") ||
		strictRepairBool(contract, "consumes_event_identity") || fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "DETERMINISTIC_ARCHIVE_IDENTITY" {
		t.Fatal("deterministic archive identity selection checkpoint identity drifted")
	}
	for _, key := range []string{
		"selection_trusted_scene_residency_bounded_solver_blockade_required",
		"scene_residency_bounded_solver_blockade_binding_identity_required",
		"missing_or_drifted_scene_residency_bounded_solver_blockade_rejected",
		"authority_widened_scene_residency_bounded_solver_blockade_rejected",
		"upstream_selection_trust_lineage_identity_required",
		"historical_archive_identity_implementation_continuity_required", "historical_archive_identity_receipt_continuity_required",
		"historical_archive_identity_regression_continuity_required", "historical_archive_identity_contract_workflow_governance_continuity_required",
		"archive_read_identity_content_lock_transaction_authority_denied_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required", "exact_validation_lanes_required", "exact_safety_boundary_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required", "self_hosted_codeql_sarif_required",
		"receipt_only_child_required", "receipt_head_revalidation_required", "canonical_formatting_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("deterministic archive identity selection control disabled: %s", key)
		}
	}
	for _, key := range []string{"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if strictRepairBool(contract, key) {
			t.Fatalf("deterministic archive identity selection authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, archiveIdentitySelectionV1Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, archiveIdentitySelectionV1Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != archiveIdentitySelectionV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != archiveIdentitySelectionV1PredHash ||
		archiveIdentitySelectionV1SHA256(event176CapabilityReadFile(t, root, archiveIdentitySelectionV1Pred)) != archiveIdentitySelectionV1PredHash ||
		strictRepairString(contract, "workflow_path") != archiveIdentitySelectionV1Workflow ||
		strictRepairString(contract, "governance_test_path") != archiveIdentitySelectionV1Test {
		t.Fatal("deterministic archive identity selection predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{
		archiveIdentitySelectionV1Workflow, archiveIdentitySelectionV1Test,
		archiveIdentitySelectionV1PredecessorContract, archiveIdentitySelectionV1PredecessorSource,
		archiveIdentitySelectionV1PredecessorTest, archiveIdentitySelectionV1PredecessorGov, archiveIdentitySelectionV1Pred,
		archiveIdentitySelectionV1HistoricalSource, archiveIdentitySelectionV1HistoricalTest,
		archiveIdentitySelectionV1HistoricalContract, archiveIdentitySelectionV1HistoricalReceipt,
		archiveIdentitySelectionV1HistoricalWorkflow, archiveIdentitySelectionV1HistoricalGov,
	}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		boundRaw := event176CapabilityReadFile(t, root, path)
		if path == archiveIdentitySelectionV1Test {
			boundRaw = archiveIdentitySelectionV1GitFileBytes(t, root, bindingRef, path)
		}
		if !event176CapabilityValidSHA256(want) || archiveIdentitySelectionV1SHA256(boundRaw) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		return
	}
	receiptRaw := archiveIdentitySelectionV1GitFileBytes(t, root, receiptHead, archiveIdentitySelectionV1Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, archiveIdentitySelectionV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-deterministic-archive-identity-selection-trusted-scene-residency-bounded-solver-blockade-v1-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") || strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") || strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") || strictRepairString(receipt, "predecessor_receipt_sha256") != archiveIdentitySelectionV1PredHash {
		t.Fatal("deterministic archive identity selection receipt sequencing drifted")
	}
	for _, key := range []string{"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("receipt authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))
	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, archiveIdentitySelectionV1Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range archiveIdentitySelectionV1Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || archiveIdentitySelectionV1SHA256(archiveIdentitySelectionV1GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, archiveIdentitySelectionV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range archiveIdentitySelectionV1LaneKeys {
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

func TestPostEvent181DeterministicArchiveIdentitySelectionTrustedSceneResidencyBoundedSolverBlockadeV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, archiveIdentitySelectionV1Contract)
	for name, candidate := range map[string][]byte{
		"duplicate":  []byte(strings.Replace(string(raw), "\"schema_version\":", "\"schema_version\":\"duplicate\",\"schema_version\":", 1)),
		"unknown":    []byte(strings.Replace(string(raw), "\"schema_version\":", "\"unknown\":false,\"schema_version\":", 1)),
		"case alias": []byte(strings.Replace(string(raw), "\"schema_version\":", "\"Schema_Version\":\"alias\",\"schema_version\":", 1)),
	} {
		if _, err := strictRepairObject(candidate, archiveIdentitySelectionV1ContractKeys); err == nil {
			t.Fatalf("%s JSON admitted", name)
		}
	}
}

func archiveIdentitySelectionV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", archiveIdentitySelectionV1Pred))
	if len(predTouches) != 1 || predTouches[0] != archiveIdentitySelectionV1PredHead {
		t.Fatal("scene-residency bounded-solver predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", archiveIdentitySelectionV1Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("deterministic archive identity selection workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(parents) != 2 || parents[1] != predTouches[0] {
		t.Fatal("scene-residency bounded-solver selection routing parent drifted")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != archiveIdentitySelectionV1Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", archiveIdentitySelectionV1Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("deterministic archive identity selection receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents = strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != archiveIdentitySelectionV1Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents = strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), archiveIdentitySelectionV1Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func archiveIdentitySelectionV1GitFileBytes(t *testing.T, root, commit, path string) []byte {
	t.Helper()
	output, err := exec.Command("git", "-C", root, "cat-file", "blob", commit+":"+path).Output()
	if err != nil {
		t.Fatalf("read historical blob %s: %v", path, err)
	}
	return output
}

func archiveIdentitySelectionV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
