package projectgovernance

import (
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	event180PhaseFModelContractPath = "config/event180-action-animation-scenario-runner-model-v1-contract.json"
	event180PhaseFModelReceiptPath  = "config/event180-action-animation-scenario-runner-model-v1-validation-receipt.json"
	event180PhaseFModelWorkflowPath = ".github/workflows/pr-event180-phase-f-scenario-runner-model-v1-self-hosted-validation.yml"
	event180PhaseFModelSourcePath   = "internal/actionanimationscenariorunner/model.go"
	event180PhaseFModelUnitTestPath = "internal/actionanimationscenariorunner/model_test.go"
	event180PhaseFModelGovTestPath  = "internal/projectgovernance/event180_action_animation_scenario_runner_model_v1_test.go"
	event180PhaseFModelScope        = "DEVELOPMENT_ONLY_EVENT180_ACTION_ANIMATION_SCENARIO_RUNNER_MODEL_V1"

	event180PhaseFAllocationReceiptPath   = "config/event180-action-animation-scenario-runner-allocation-governance-v1-validation-receipt.json"
	event180PhaseFAllocationContractPath  = "config/event180-action-animation-scenario-runner-allocation-governance-v1-contract.json"
	event180PhaseFAllocationReceiptCommit = "9956d423afca8be06de8799fc5d675b365e18d8a"
)

func TestEvent180ActionAnimationScenarioRunnerModelV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	contractRaw := event176CapabilityReadFile(t, root, event180PhaseFModelContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, contractRaw)
	contract := event176NonOverlapObject(t, contractRaw)
	event176NonOverlapKeys(t, contract, []string{
		"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "model_only", "production_scope_included",
		"predecessor_allocation_receipt_path", "predecessor_allocation_receipt_sha256",
		"predecessor_allocation_contract_path", "predecessor_allocation_contract_sha256",
		"phase_b_real_local_capability_evidence_status", "phase_e_runtime_evidence_status",
		"phase_f_runtime_evidence_status", "phase_f_model_scope", "runtime_evidence_substitution_allowed",
		"exact_phase_e_plan_byte_and_seal_binding_required", "exact_behavior_engine_output_animation_package_skeleton_graph_and_context_binding_required",
		"required_scenario_categories", "required_failure_detectors", "complete_one_to_one_scenario_category_coverage_required",
		"canonical_scenario_order_and_unique_identity_required", "bounded_per_step_per_scenario_and_total_budget_required",
		"multiple_independent_runtime_signals_required", "runtime_observation_defaults_to_unobserved",
		"strict_unknown_duplicate_case_fold_noncanonical_and_oversize_rejection_required",
		"separate_runtime_gate_required", "runtime_execution_authorized", "runtime_input_authorized", "runtime_capture_authorized",
		"filesystem_mutation_authorized", "game_or_mo2_execution_authorized",
		"workflow_path", "required_package", "required_tests", "bound_file_sha256", "receipt_binding",
		"public_release_boundary", "safety_boundary",
	})
	if event176NonOverlapString(t, contract, "schema_version") != "modops.event180-action-animation-scenario-runner-model-contract.v1" ||
		event176NonOverlapInt(t, contract, "event") != 180 ||
		event176NonOverlapInt(t, contract, "parent_event") != 179 ||
		event176NonOverlapString(t, contract, "scope") != event180PhaseFModelScope ||
		!event176NonOverlapBool(t, contract, "development_only") ||
		!event176NonOverlapBool(t, contract, "planning_only") ||
		!event176NonOverlapBool(t, contract, "model_only") ||
		event176NonOverlapBool(t, contract, "production_scope_included") {
		t.Fatal("Event180 Phase F model identity or development boundary drifted")
	}
	if event176NonOverlapString(t, contract, "predecessor_allocation_receipt_path") != event180PhaseFAllocationReceiptPath ||
		event176NonOverlapString(t, contract, "predecessor_allocation_contract_path") != event180PhaseFAllocationContractPath {
		t.Fatal("Event180 Phase F predecessor path binding drifted")
	}
	for path, key := range map[string]string{
		event180PhaseFAllocationReceiptPath:  "predecessor_allocation_receipt_sha256",
		event180PhaseFAllocationContractPath: "predecessor_allocation_contract_sha256",
	} {
		want := event176NonOverlapString(t, contract, key)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176CapabilityReadFile(t, root, path)) != want {
			t.Fatalf("Event180 Phase F predecessor bytes drifted: %s", path)
		}
	}
	if event176NonOverlapString(t, contract, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, contract, "phase_e_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, contract, "phase_f_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, contract, "phase_f_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, contract, "runtime_evidence_substitution_allowed") {
		t.Fatal("Event180 Phase F evidence classification drifted")
	}
	for _, key := range []string{
		"exact_phase_e_plan_byte_and_seal_binding_required",
		"exact_behavior_engine_output_animation_package_skeleton_graph_and_context_binding_required",
		"complete_one_to_one_scenario_category_coverage_required",
		"canonical_scenario_order_and_unique_identity_required",
		"bounded_per_step_per_scenario_and_total_budget_required",
		"multiple_independent_runtime_signals_required",
		"runtime_observation_defaults_to_unobserved",
		"strict_unknown_duplicate_case_fold_noncanonical_and_oversize_rejection_required",
		"separate_runtime_gate_required",
	} {
		if !event176NonOverlapBool(t, contract, key) {
			t.Fatalf("Event180 Phase F required control is disabled: %s", key)
		}
	}
	for _, key := range []string{
		"runtime_execution_authorized", "runtime_input_authorized", "runtime_capture_authorized",
		"filesystem_mutation_authorized", "game_or_mo2_execution_authorized",
	} {
		if event176NonOverlapBool(t, contract, key) {
			t.Fatalf("Event180 Phase F prohibited authority opened: %s", key)
		}
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, contract, "required_scenario_categories"), []string{
		"LOCOMOTION", "DODGE", "SPRINT", "COMBAT", "CASTING", "INTERACTION", "CAMERA", "FRAMEWORK_EVENT",
	}) {
		t.Fatal("Event180 Phase F scenario category matrix drifted")
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, contract, "required_failure_detectors"), []string{
		"T_POSE", "FROZEN_ACTOR", "MISSING_ANIMATION_EVENT", "GRAPH_TIMEOUT", "CAMERA_LOCK", "INPUT_LOCK", "REPEATED_PAPYRUS_FAULTS", "REPRODUCIBLE_CRASH",
	}) {
		t.Fatal("Event180 Phase F failure detector matrix drifted")
	}
	if event176NonOverlapString(t, contract, "workflow_path") != event180PhaseFModelWorkflowPath ||
		event176NonOverlapString(t, contract, "required_package") != "./internal/actionanimationscenariorunner" {
		t.Fatal("Event180 Phase F workflow or package binding drifted")
	}
	requiredTests := event176NonOverlapStrings(t, contract, "required_tests")
	wantTests := []string{
		"TestBuildPlanFromPhaseEBindingProducesCompleteFailClosedScenarioMatrix",
		"TestPlanRejectsMissingDuplicateAndOutOfOrderScenarioCoverage",
		"TestPlanRejectsScenarioBudgetStepAndEventTampering",
		"TestPlanRejectsToolchainEvidenceSubstitutionAndAuthorityWidening",
		"TestPlanRequiresCanonicalFailureDetectorsAndIndependentPassSignals",
		"TestPlanCanonicalDecodeRejectsUnknownDuplicateCaseFoldWhitespaceAndOversize",
		"TestBuildPlanRejectsInvalidPhaseEBytes",
	}
	if !reflect.DeepEqual(requiredTests, wantTests) {
		t.Fatalf("Event180 Phase F required tests = %#v, want %#v", requiredTests, wantTests)
	}
	bound := event176NonOverlapMap(t, contract, "bound_file_sha256")
	wantBoundPaths := []string{
		event180PhaseFModelWorkflowPath,
		event180PhaseFModelSourcePath,
		event180PhaseFModelUnitTestPath,
		event180PhaseFModelGovTestPath,
	}
	sort.Strings(wantBoundPaths)
	gotBoundPaths := make([]string, 0, len(bound))
	for path := range bound {
		gotBoundPaths = append(gotBoundPaths, path)
	}
	sort.Strings(gotBoundPaths)
	if !reflect.DeepEqual(gotBoundPaths, wantBoundPaths) {
		t.Fatalf("Event180 Phase F Contract bound files = %#v, want %#v", gotBoundPaths, wantBoundPaths)
	}
	for _, path := range wantBoundPaths {
		want := event176NonOverlapString(t, bound, path)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176CapabilityReadFile(t, root, path)) != want {
			t.Fatalf("Event180 Phase F Contract bound-file mismatch: %s", path)
		}
	}
	rb := event176NonOverlapMap(t, contract, "receipt_binding")
	if event176NonOverlapString(t, rb, "receipt_path") != event180PhaseFModelReceiptPath ||
		event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") ||
		!event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_pre_receipt_head") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") ||
		event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("Event180 Phase F receipt binding policy drifted")
	}
	event176NonOverlapAssertBoundaries(t, contract)

	allocationIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180PhaseFAllocationReceiptPath))
	if len(allocationIntroductions) != 1 || allocationIntroductions[0] != event180PhaseFAllocationReceiptCommit {
		t.Fatalf("Event180 allocation receipt introduction mismatch: %v", allocationIntroductions)
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", event180PhaseFAllocationReceiptCommit, "HEAD")
	if gitOutput(t, root, "rev-parse", event180PhaseFAllocationReceiptCommit+":"+event180PhaseFAllocationReceiptPath) !=
		gitOutput(t, root, "rev-parse", "HEAD:"+event180PhaseFAllocationReceiptPath) {
		t.Fatal("Event180 allocation receipt bytes changed on descendant")
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(event180PhaseFModelReceiptPath)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt := event176NonOverlapObject(t, receiptRaw)
	event176NonOverlapKeys(t, receipt, []string{
		"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "model_only", "production_scope_included",
		"status", "non_self_validating_receipt", "implementation_validation_completed_before_receipt_creation",
		"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation",
		"implementation_file_sha256", "validation_lanes", "public_release_boundary", "safety_boundary",
	})
	if event176NonOverlapString(t, receipt, "schema_version") != "modops.event180-action-animation-scenario-runner-model-validation-receipt.v1" ||
		event176NonOverlapInt(t, receipt, "event") != 180 ||
		event176NonOverlapInt(t, receipt, "parent_event") != 179 ||
		event176NonOverlapString(t, receipt, "scope") != event180PhaseFModelScope ||
		!event176NonOverlapBool(t, receipt, "development_only") ||
		!event176NonOverlapBool(t, receipt, "planning_only") ||
		!event176NonOverlapBool(t, receipt, "model_only") ||
		event176NonOverlapBool(t, receipt, "production_scope_included") ||
		event176NonOverlapString(t, receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, receipt, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, receipt, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, receipt, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event180 Phase F receipt identity or sequencing drifted")
	}
	event176NonOverlapAssertBoundaries(t, receipt)

	wantReceiptPaths := []string{
		event180PhaseFModelWorkflowPath,
		event180PhaseFAllocationReceiptPath,
		event180PhaseFAllocationContractPath,
		event180PhaseFModelContractPath,
		event180PhaseFModelSourcePath,
		event180PhaseFModelUnitTestPath,
		event180PhaseFModelGovTestPath,
	}
	sort.Strings(wantReceiptPaths)
	files := event176NonOverlapMap(t, receipt, "implementation_file_sha256")
	gotPaths := make([]string, 0, len(files))
	for path := range files {
		gotPaths = append(gotPaths, path)
	}
	sort.Strings(gotPaths)
	if !reflect.DeepEqual(gotPaths, wantReceiptPaths) {
		t.Fatalf("Event180 Phase F receipt file set = %#v, want %#v", gotPaths, wantReceiptPaths)
	}
	if _, selfBound := files[event180PhaseFModelReceiptPath]; selfBound {
		t.Fatal("Event180 Phase F receipt may not bind itself")
	}

	workflowIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180PhaseFModelWorkflowPath))
	if len(workflowIntroductions) != 1 {
		t.Fatalf("Event180 Phase F workflow introductions: %v", workflowIntroductions)
	}
	routingCommit := workflowIntroductions[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routingCommit))
	if len(routingParents) != 2 || routingParents[1] != event180PhaseFAllocationReceiptCommit {
		t.Fatal("Event180 Phase F routing is not a direct allocation-receipt child")
	}
	routingDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", event180PhaseFAllocationReceiptCommit, routingCommit))
	if len(routingDelta) != 1 || routingDelta[0] != event180PhaseFModelWorkflowPath {
		t.Fatalf("Event180 Phase F routing is not workflow-only: %v", routingDelta)
	}

	receiptIntroductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event180PhaseFModelReceiptPath))
	if len(receiptIntroductions) != 1 {
		t.Fatalf("Event180 Phase F receipt introductions: %v", receiptIntroductions)
	}
	receiptCommit := receiptIntroductions[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 {
		t.Fatal("Event180 Phase F receipt must have exactly one parent")
	}
	implementationParent := parents[1]
	implementationParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", implementationParent))
	if len(implementationParents) != 2 || implementationParents[1] != routingCommit {
		t.Fatal("Event180 Phase F implementation is not a direct routing child")
	}
	implementationDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routingCommit, implementationParent))
	sort.Strings(implementationDelta)
	wantImplementationDelta := []string{
		event180PhaseFModelContractPath,
		event180PhaseFModelSourcePath,
		event180PhaseFModelUnitTestPath,
		event180PhaseFModelGovTestPath,
	}
	sort.Strings(wantImplementationDelta)
	if !reflect.DeepEqual(implementationDelta, wantImplementationDelta) {
		t.Fatalf("Event180 Phase F implementation delta = %v, want %v", implementationDelta, wantImplementationDelta)
	}
	changed := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementationParent, receiptCommit))
	if len(changed) != 1 || changed[0] != event180PhaseFModelReceiptPath {
		t.Fatalf("Event180 Phase F receipt is not receipt-only: %v", changed)
	}
	workflowTree := gitOutput(t, root, "rev-parse", routingCommit+":.github/workflows")
	if gitOutput(t, root, "rev-parse", implementationParent+":.github/workflows") != workflowTree ||
		gitOutput(t, root, "rev-parse", receiptCommit+":.github/workflows") != workflowTree {
		t.Fatal("Event180 Phase F workflow tree drifted")
	}
	for _, path := range wantReceiptPaths {
		want := event176NonOverlapString(t, files, path)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, implementationParent, path)) != want {
			t.Fatalf("Event180 Phase F receipt parent binding mismatch: %s", path)
		}
	}
	if gitOutput(t, root, "rev-parse", receiptCommit+":"+event180PhaseFModelReceiptPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event180PhaseFModelReceiptPath) {
		t.Fatal("Event180 Phase F receipt bytes changed after introduction")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")

	lanes := event176NonOverlapMap(t, receipt, "validation_lanes")
	for _, lane := range []string{
		"exact_head_checkout", "scheme_b_isolation", "event180_allocation_receipt_continuity", "canonical_formatting", "go_mod_verify",
		"full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan",
		"phase_f_action_animation_scenario_model", "complete_scenario_category_coverage", "canonical_strict_plan_admission",
		"legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity",
		"read_only_hardware_validation", "self_hosted_codeql_sarif",
	} {
		if event176NonOverlapString(t, lanes, lane) != "PASS" {
			t.Fatalf("Event180 Phase F receipt lane is not PASS: %s", lane)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_e_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_f_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_f_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_input_capture_write_or_launch_authority_granted") {
		t.Fatal("Event180 Phase F receipt widened runtime evidence or authority")
	}
	race := event176NonOverlapString(t, lanes, "windows_race")
	executed := event176NonOverlapBool(t, lanes, "windows_race_tests_executed")
	claimed := event176NonOverlapBool(t, lanes, "windows_race_pass_claimed")
	if (race == "DEFERRED_NO_GCC" && (executed || claimed)) ||
		(race == "PASS" && (!executed || !claimed)) ||
		(race != "DEFERRED_NO_GCC" && race != "PASS") {
		t.Fatal("Event180 Phase F Windows race classification is untruthful")
	}
}
