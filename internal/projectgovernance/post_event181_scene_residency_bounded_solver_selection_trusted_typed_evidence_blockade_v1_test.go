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
	sceneResidencySolverSelectionV1Contract                = "config/post-event181-scene-residency-bounded-solver-selection-trusted-typed-evidence-blockade-v1-contract.json"
	sceneResidencySolverSelectionV1Receipt                 = "config/post-event181-scene-residency-bounded-solver-selection-trusted-typed-evidence-blockade-v1-validation-receipt.json"
	sceneResidencySolverSelectionV1Workflow                = ".github/workflows/pr-post-event181-scene-residency-bounded-solver-selection-trusted-typed-evidence-blockade-v1-self-hosted-validation.yml"
	sceneResidencySolverSelectionV1Test                    = "internal/projectgovernance/post_event181_scene_residency_bounded_solver_selection_trusted_typed_evidence_blockade_v1_test.go"
	sceneResidencySolverSelectionV1Source                  = "internal/qualification/selection_trusted_typed_evidence_scene_residency_bounded_solver_blockade.go"
	sceneResidencySolverSelectionV1SourceTest              = "internal/qualification/selection_trusted_typed_evidence_scene_residency_bounded_solver_blockade_test.go"
	sceneResidencySolverSelectionV1Pred                    = "config/post-event181-typed-evidence-trust-freshness-selection-trusted-replacement-set-feature-ontology-blockade-v1-validation-receipt.json"
	sceneResidencySolverSelectionV1PredHead                = "ecfa836d76678aab3477db105e480d8c2df29a7e"
	sceneResidencySolverSelectionV1PredHash                = "B57B492F760A7C57CC6EB4E9E08EE7519CA609BFFCB94C4287CC3900E434CDCF"
	sceneResidencySolverSelectionV1PredecessorContract     = "config/post-event181-typed-evidence-trust-freshness-selection-trusted-replacement-set-feature-ontology-blockade-v1-contract.json"
	sceneResidencySolverSelectionV1PredecessorSource       = "internal/progressiveqa/selection_trusted_replacement_set_feature_ontology_typed_evidence_trust_freshness_blockade.go"
	sceneResidencySolverSelectionV1PredecessorTest         = "internal/progressiveqa/selection_trusted_replacement_set_feature_ontology_typed_evidence_trust_freshness_blockade_test.go"
	sceneResidencySolverSelectionV1PredecessorGov          = "internal/projectgovernance/post_event181_typed_evidence_trust_freshness_selection_trusted_replacement_set_feature_ontology_blockade_v1_test.go"
	sceneResidencySolverSelectionV1HistoricalSolver        = "internal/modexpansion/solver.go"
	sceneResidencySolverSelectionV1HistoricalSolverTest    = "internal/modexpansion/solver_test.go"
	sceneResidencySolverSelectionV1HistoricalCanary        = "internal/modexpansion/canary.go"
	sceneResidencySolverSelectionV1HistoricalCanaryTest    = "internal/modexpansion/canary_test.go"
	sceneResidencySolverSelectionV1HistoricalContract      = "config/post-event181-pressure-plan-downstream-revalidation-v1-contract.json"
	sceneResidencySolverSelectionV1HistoricalReceipt       = "config/post-event181-pressure-plan-downstream-revalidation-v1-validation-receipt.json"
	sceneResidencySolverSelectionV1HistoricalWorkflow      = ".github/workflows/pr-post-event181-pressure-plan-downstream-revalidation-v1-self-hosted-validation.yml"
	sceneResidencySolverSelectionV1HistoricalGov           = "internal/projectgovernance/post_event181_pressure_plan_downstream_revalidation_v1_test.go"
	sceneResidencySolverSelectionV1HistoricalSolverReceipt = "config/event142-bounded-solver-validation-receipt.json"
)

var sceneResidencySolverSelectionV1Implementation = []string{
	sceneResidencySolverSelectionV1Contract,
	sceneResidencySolverSelectionV1Source,
	sceneResidencySolverSelectionV1SourceTest,
	sceneResidencySolverSelectionV1Test,
}

var sceneResidencySolverSelectionV1ContractKeys = []string{
	"authority_widened_typed_evidence_trust_freshness_blockade_rejected", "bound_file_sha256", "canonical_formatting_required", "canonical_gap_register_issue",
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required", "exact_safety_boundary_required", "exact_validation_lanes_required",
	"execution_authority_granted", "full_repository_regression_required", "game_or_mo2_access_authorized", "gap_item",
	"go_mod_verify_required", "go_vet_required", "governance_test_path",
	"historical_bounded_solver_implementation_continuity_required", "historical_bounded_solver_receipt_continuity_required",
	"historical_downstream_canary_continuity_required", "historical_pressure_plan_contract_receipt_continuity_required",
	"implementation_paths", "missing_or_drifted_typed_evidence_trust_freshness_blockade_rejected", "mutation_authority_granted",
	"operational_capacity_consumption_authorized", "planning_only", "predecessor_receipt_path", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary", "read_only",
	"read_only_hardware_validation_required", "receipt_head_revalidation_required", "receipt_only_child_required", "reproducible_windows_runtime_identity_required",
	"safety_boundary", "scene_residency_evidence_solver_canary_authority_denied_required", "schema_version", "scope",
	"selection_trusted_typed_evidence_trust_freshness_blockade_required", "self_hosted_codeql_sarif_required", "source_promotion_authorized", "status",
	"typed_evidence_trust_freshness_blockade_binding_identity_required", "upstream_selection_trust_lineage_identity_required",
	"utf16_secret_scan_required", "utf8_secret_scan_required", "workflow_path",
}

var sceneResidencySolverSelectionV1ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized", "execution_authority_granted",
	"game_or_mo2_access_authorized", "implementation_file_sha256", "implementation_validation_completed_before_receipt_creation",
	"mutation_authority_granted", "non_self_validating_receipt", "operational_capacity_consumption_authorized", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary", "receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation", "safety_boundary", "schema_version", "scope", "source_promotion_authorized", "status", "validation_lanes",
}

var sceneResidencySolverSelectionV1LaneKeys = []string{
	"authority_widened_typed_evidence_trust_freshness_blockade_rejection", "canonical_formatting", "clean_tree", "codeql_sarif",
	"event182_authorized", "exact_contract_top_level_fields", "exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized", "go_mod_verify", "go_vet",
	"historical_bounded_solver_implementation_continuity", "historical_bounded_solver_receipt_continuity", "historical_downstream_canary_continuity",
	"historical_pressure_plan_contract_receipt_continuity", "legacy_3000_5000_scale_continuity",
	"missing_or_drifted_typed_evidence_trust_freshness_blockade_rejection", "operational_capacity_consumption_authorized", "predecessor_receipt_continuity",
	"production_merge_authorized", "public_release_authorized", "public_snapshot_authorized", "read_only_hardware_validation", "reproducible_windows_runtime_identity",
	"runtime_execution_capture_or_mutation_authority_granted", "scene_residency_bounded_solver_selection_trusted_typed_evidence_blockade",
	"scene_residency_evidence_solver_canary_authority_denied", "scheme_b_isolation", "selection_trusted_typed_evidence_trust_freshness_blockade",
	"source_promotion_authorized", "typed_evidence_trust_freshness_blockade_binding_identity", "upstream_selection_trust_lineage_identity",
	"utf16_secret_scan", "utf8_secret_scan", "windows_race", "windows_race_pass_claimed", "windows_race_tests_executed",
}

func TestPostEvent181SceneResidencyBoundedSolverSelectionTrustedTypedEvidenceBlockadeV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := sceneResidencySolverSelectionV1Topology(t, root)
	raw := sceneResidencySolverSelectionV1GitFileBytes(t, root, bindingRef, sceneResidencySolverSelectionV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, sceneResidencySolverSelectionV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-scene-residency-bounded-solver-selection-trusted-typed-evidence-blockade-v1-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_SCENE_RESIDENCY_BOUNDED_SOLVER_SELECTION_TRUSTED_TYPED_EVIDENCE_BLOCKADE_V1" ||
		strictRepairString(contract, "status") != "VALIDATION_REQUIRED" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") || !strictRepairBool(contract, "read_only") ||
		strictRepairBool(contract, "consumes_event_identity") || fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "SCENE_RESIDENCY_AND_BOUNDED_SOLVER_EVIDENCE" {
		t.Fatal("scene-residency bounded-solver selection checkpoint identity drifted")
	}
	for _, key := range []string{
		"selection_trusted_typed_evidence_trust_freshness_blockade_required",
		"typed_evidence_trust_freshness_blockade_binding_identity_required",
		"missing_or_drifted_typed_evidence_trust_freshness_blockade_rejected",
		"authority_widened_typed_evidence_trust_freshness_blockade_rejected",
		"upstream_selection_trust_lineage_identity_required",
		"historical_bounded_solver_implementation_continuity_required", "historical_bounded_solver_receipt_continuity_required",
		"historical_downstream_canary_continuity_required", "historical_pressure_plan_contract_receipt_continuity_required",
		"scene_residency_evidence_solver_canary_authority_denied_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required", "exact_validation_lanes_required", "exact_safety_boundary_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required", "self_hosted_codeql_sarif_required",
		"receipt_only_child_required", "receipt_head_revalidation_required", "canonical_formatting_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("scene-residency bounded-solver selection control disabled: %s", key)
		}
	}
	for _, key := range []string{"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if strictRepairBool(contract, key) {
			t.Fatalf("scene-residency bounded-solver selection authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, sceneResidencySolverSelectionV1Implementation) {
		t.Fatalf("implementation paths = %v, want %v", got, sceneResidencySolverSelectionV1Implementation)
	}
	if strictRepairString(contract, "predecessor_receipt_path") != sceneResidencySolverSelectionV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != sceneResidencySolverSelectionV1PredHash ||
		sceneResidencySolverSelectionV1SHA256(event176CapabilityReadFile(t, root, sceneResidencySolverSelectionV1Pred)) != sceneResidencySolverSelectionV1PredHash ||
		strictRepairString(contract, "workflow_path") != sceneResidencySolverSelectionV1Workflow ||
		strictRepairString(contract, "governance_test_path") != sceneResidencySolverSelectionV1Test {
		t.Fatal("scene-residency bounded-solver selection predecessor or path binding drifted")
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{
		sceneResidencySolverSelectionV1Workflow, sceneResidencySolverSelectionV1Test,
		sceneResidencySolverSelectionV1PredecessorContract, sceneResidencySolverSelectionV1PredecessorSource,
		sceneResidencySolverSelectionV1PredecessorTest, sceneResidencySolverSelectionV1PredecessorGov, sceneResidencySolverSelectionV1Pred,
		sceneResidencySolverSelectionV1HistoricalSolver, sceneResidencySolverSelectionV1HistoricalSolverTest,
		sceneResidencySolverSelectionV1HistoricalCanary, sceneResidencySolverSelectionV1HistoricalCanaryTest,
		sceneResidencySolverSelectionV1HistoricalContract, sceneResidencySolverSelectionV1HistoricalReceipt,
		sceneResidencySolverSelectionV1HistoricalWorkflow, sceneResidencySolverSelectionV1HistoricalGov,
		sceneResidencySolverSelectionV1HistoricalSolverReceipt,
	}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		boundRaw := event176CapabilityReadFile(t, root, path)
		if path == sceneResidencySolverSelectionV1Test {
			boundRaw = sceneResidencySolverSelectionV1GitFileBytes(t, root, bindingRef, path)
		}
		if !event176CapabilityValidSHA256(want) || sceneResidencySolverSelectionV1SHA256(boundRaw) != want {
			t.Fatalf("bound file hash drifted: %s", path)
		}
	}
	if receiptHead == "" {
		return
	}
	receiptRaw := sceneResidencySolverSelectionV1GitFileBytes(t, root, receiptHead, sceneResidencySolverSelectionV1Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, sceneResidencySolverSelectionV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-scene-residency-bounded-solver-selection-trusted-typed-evidence-blockade-v1-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") || strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") || strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") || strictRepairString(receipt, "predecessor_receipt_sha256") != sceneResidencySolverSelectionV1PredHash {
		t.Fatal("scene-residency bounded-solver selection receipt sequencing drifted")
	}
	for _, key := range []string{"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("receipt authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))
	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, sceneResidencySolverSelectionV1Implementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range sceneResidencySolverSelectionV1Implementation {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || sceneResidencySolverSelectionV1SHA256(sceneResidencySolverSelectionV1GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, sceneResidencySolverSelectionV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range sceneResidencySolverSelectionV1LaneKeys {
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

func TestPostEvent181SceneResidencyBoundedSolverSelectionTrustedTypedEvidenceBlockadeV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, sceneResidencySolverSelectionV1Contract)
	for name, candidate := range map[string][]byte{
		"duplicate":  []byte(strings.Replace(string(raw), "\"schema_version\":", "\"schema_version\":\"duplicate\",\"schema_version\":", 1)),
		"unknown":    []byte(strings.Replace(string(raw), "\"schema_version\":", "\"unknown\":false,\"schema_version\":", 1)),
		"case alias": []byte(strings.Replace(string(raw), "\"schema_version\":", "\"Schema_Version\":\"alias\",\"schema_version\":", 1)),
	} {
		if _, err := strictRepairObject(candidate, sceneResidencySolverSelectionV1ContractKeys); err == nil {
			t.Fatalf("%s JSON admitted", name)
		}
	}
}

func sceneResidencySolverSelectionV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", sceneResidencySolverSelectionV1Pred))
	if len(predTouches) != 1 || predTouches[0] != sceneResidencySolverSelectionV1PredHead {
		t.Fatal("typed-evidence-trust-freshness predecessor is not unique and exact")
	}
	workflowTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", sceneResidencySolverSelectionV1Workflow))
	if len(workflowTouches) != 1 {
		t.Fatal("scene-residency bounded-solver selection workflow introduction is not unique")
	}
	routing = workflowTouches[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(parents) != 2 || parents[1] != predTouches[0] {
		t.Fatal("scene-residency bounded-solver selection routing parent drifted")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouches[0], routing)); len(delta) != 1 || delta[0] != sceneResidencySolverSelectionV1Workflow {
		t.Fatalf("routing delta = %v", delta)
	}
	receiptTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", sceneResidencySolverSelectionV1Receipt))
	if len(receiptTouches) > 1 {
		t.Fatal("scene-residency bounded-solver selection receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouches) == 1 {
		receiptHead = receiptTouches[0]
		parents = strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(parents) != 2 {
			t.Fatal("receipt must have exactly one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != sceneResidencySolverSelectionV1Receipt {
			t.Fatalf("receipt delta = %v", delta)
		}
	}
	parents = strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(parents) != 2 || parents[1] != routing {
		t.Fatal("implementation is not exactly one direct routing child")
	}
	delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(delta)
	want := append([]string(nil), sceneResidencySolverSelectionV1Implementation...)
	sort.Strings(want)
	if !reflect.DeepEqual(delta, want) {
		t.Fatalf("implementation delta = %v, want %v", delta, want)
	}
	return routing, bindingRef, receiptHead
}

func sceneResidencySolverSelectionV1GitFileBytes(t *testing.T, root, commit, path string) []byte {
	t.Helper()
	output, err := exec.Command("git", "-C", root, "cat-file", "blob", commit+":"+path).Output()
	if err != nil {
		t.Fatalf("read historical blob %s: %v", path, err)
	}
	return output
}

func sceneResidencySolverSelectionV1SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
