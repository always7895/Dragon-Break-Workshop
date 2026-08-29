package projectgovernance

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const (
	event174ExecutionGateAllocationContractPath = "config/event174-runtime-operational-execution-gate-allocation-governance-v1-contract.json"
	event174ExecutionGateAllocationReceiptPath  = "config/event174-runtime-operational-execution-gate-allocation-governance-v1-validation-receipt.json"
	event174ExecutionGateAllocationWorkflowPath = ".github/workflows/pr-event174-runtime-operational-execution-gate-allocation-v1-self-hosted-validation.yml"
	event174ExecutionGateAllocationTestPath     = "internal/projectgovernance/event174_runtime_operational_execution_gate_allocation_v1_test.go"
	event173AdmissionImplementationReceiptPath  = "config/event173-runtime-operational-execution-fresh-runtime-use-authorization-admission-implementation-validation-receipt.json"
)

func TestEvent174RuntimeOperationalExecutionGateAllocationGovernanceV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	contract := event172V3ReadObject(t, filepath.Join(root, filepath.FromSlash(event174ExecutionGateAllocationContractPath)))
	event172V3RequireKeys(t, contract, []string{
		"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "production_scope_included",
		"track_id", "first_event", "last_event", "latest_independently_validated_event", "historical_last_event", "next_unallocated_event",
		"scope_approved_for_development_allocation", "exact_predecessor_receipt_head", "canonical_predecessor_receipt_path",
		"historical_event173_allocation_receipt_path", "routing_base_head", "workflow_path", "registry_path", "governance_document_path",
		"allocation_test_path", "historical_event173_allocation_test_path", "registry_test_path", "machine_allocation_mutation_performed",
		"runtime_operational_execution_gate_implementation_only", "event173_functional_authorization_admission_required_before_runtime_execution",
		"real_external_runtime_use_authorization_required_before_runtime_execution", "exact_event173_admission_binding_required",
		"bounded_operational_capacity_binding_required", "exclusive_runtime_ownership_required", "deterministic_preflight_required",
		"rollback_required", "post_write_verification_required", "replay_safety_required", "runtime_operational_execution_authorized_by_allocation",
		"runtime_operational_execution_performed", "operational_capacity_consumed", "capacity_usable_for_installation",
		"filesystem_observation_authorized", "filesystem_mutation_authorized", "strict_unknown_field_rejection_required",
		"duplicate_key_rejection_required", "canonical_input_order_required", "contiguous_ranges_required", "full_repository_regression_required",
		"go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required", "self_hosted_codeql_sarif_required",
		"non_self_validating_receipt_required_after_implementation_validation", "windows_race_without_gcc", "bound_files", "receipt_binding",
		"public_release_boundary", "safety_boundary",
	})

	const (
		scope = "DEVELOPMENT_ONLY_EVENT174_RUNTIME_OPERATIONAL_EXECUTION_GATE_MACHINE_ALLOCATION"
		track = "event174-runtime-operational-execution-gate"
	)
	if event172V3String(t, contract, "schema_version") != "modops.event174-runtime-operational-execution-gate-allocation-governance-contract.v1" || event172V3Int(t, contract, "event") != 174 || event172V3Int(t, contract, "parent_event") != 173 || event172V3String(t, contract, "scope") != scope || !event172V3Bool(t, contract, "development_only") || !event172V3Bool(t, contract, "planning_only") || event172V3Bool(t, contract, "production_scope_included") {
		t.Fatal("Event174 allocation identity or authority boundary drifted")
	}
	if event172V3String(t, contract, "track_id") != track || event172V3Int(t, contract, "first_event") != 174 || event172V3Int(t, contract, "last_event") != 174 || event172V3Int(t, contract, "latest_independently_validated_event") != 172 || event172V3Int(t, contract, "historical_last_event") != 172 || event172V3Int(t, contract, "next_unallocated_event") != 175 || !event172V3Bool(t, contract, "scope_approved_for_development_allocation") || !event172V3Bool(t, contract, "machine_allocation_mutation_performed") {
		t.Fatal("Event174 machine allocation semantics drifted")
	}
	for _, field := range []string{
		"runtime_operational_execution_gate_implementation_only", "event173_functional_authorization_admission_required_before_runtime_execution",
		"real_external_runtime_use_authorization_required_before_runtime_execution", "exact_event173_admission_binding_required",
		"bounded_operational_capacity_binding_required", "exclusive_runtime_ownership_required", "deterministic_preflight_required", "rollback_required",
		"post_write_verification_required", "replay_safety_required", "strict_unknown_field_rejection_required", "duplicate_key_rejection_required",
		"canonical_input_order_required", "contiguous_ranges_required", "full_repository_regression_required", "go_mod_verify_required", "go_vet_required",
		"utf8_secret_scan_required", "utf16_secret_scan_required", "reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "non_self_validating_receipt_required_after_implementation_validation",
	} {
		if !event172V3Bool(t, contract, field) {
			t.Fatalf("Event174 required fail-closed field is false: %s", field)
		}
	}
	for _, field := range []string{
		"runtime_operational_execution_authorized_by_allocation", "runtime_operational_execution_performed", "operational_capacity_consumed",
		"capacity_usable_for_installation", "filesystem_observation_authorized", "filesystem_mutation_authorized",
	} {
		if event172V3Bool(t, contract, field) {
			t.Fatalf("Event174 allocation widened runtime authority: %s", field)
		}
	}
	if event172V3String(t, contract, "canonical_predecessor_receipt_path") != event173AdmissionImplementationReceiptPath || event172V3String(t, contract, "historical_event173_allocation_receipt_path") != event173AuthorizationAdmissionReceiptPath || event172V3String(t, contract, "workflow_path") != event174ExecutionGateAllocationWorkflowPath || event172V3String(t, contract, "registry_path") != registryPath || event172V3String(t, contract, "governance_document_path") != governanceDocPath || event172V3String(t, contract, "allocation_test_path") != event174ExecutionGateAllocationTestPath || event172V3String(t, contract, "historical_event173_allocation_test_path") != event173AuthorizationAdmissionTestPath || event172V3String(t, contract, "registry_test_path") != registryTestPath {
		t.Fatal("Event174 path binding drifted")
	}

	race := event172V3Object(t, contract, "windows_race_without_gcc")
	event172V3RequireKeys(t, race, []string{"classification", "tests_executed", "pass_claimed"})
	if event172V3String(t, race, "classification") != "DEFERRED_NO_GCC" || event172V3Bool(t, race, "tests_executed") || event172V3Bool(t, race, "pass_claimed") {
		t.Fatal("Event174 Windows race evidence is untruthful")
	}
	event172V3RequireClosedPublicBoundary(t, event172V3Object(t, contract, "public_release_boundary"))
	event172V3RequireClosedSafetyBoundary(t, event172V3Object(t, contract, "safety_boundary"))

	predecessorTouching := strings.Fields(gitOutput(t, root, "log", "--format=%H", "--", event173AdmissionImplementationReceiptPath))
	if len(predecessorTouching) != 1 || predecessorTouching[0] != event172V3String(t, contract, "exact_predecessor_receipt_head") {
		t.Fatal("Event174 predecessor is not the unique Event173 admission implementation receipt introduction")
	}
	allocationTouching := strings.Fields(gitOutput(t, root, "log", "--format=%H", "--", event173AuthorizationAdmissionReceiptPath))
	if len(allocationTouching) != 1 {
		t.Fatal("Event173 allocation receipt introduction is not unique")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", allocationTouching[0], predecessorTouching[0])

	routingHead := event172V3String(t, contract, "routing_base_head")
	if !lowercaseGitSHA.MatchString(routingHead) {
		t.Fatal("Event174 routing base identity invalid")
	}
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routingHead))
	if len(routingParents) != 2 || routingParents[1] != predecessorTouching[0] {
		t.Fatal("Event174 routing base is not a one-parent child of the Event173 admission implementation receipt")
	}
	routingChanged := strings.Fields(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predecessorTouching[0], routingHead))
	if len(routingChanged) != 1 || filepath.ToSlash(routingChanged[0]) != event174ExecutionGateAllocationWorkflowPath {
		t.Fatal("Event174 routing base is not workflow-only")
	}

	bindingPolicy := event172V3Object(t, contract, "receipt_binding")
	event172V3RequireKeys(t, bindingPolicy, []string{"receipt_path", "receipt_may_not_bind_itself", "implementation_evidence_is_bound_to_pre_receipt_head", "independent_receipt_head_revalidation_required"})
	if event172V3String(t, bindingPolicy, "receipt_path") != event174ExecutionGateAllocationReceiptPath || !event172V3Bool(t, bindingPolicy, "receipt_may_not_bind_itself") || !event172V3Bool(t, bindingPolicy, "implementation_evidence_is_bound_to_pre_receipt_head") || !event172V3Bool(t, bindingPolicy, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event174 receipt binding policy drifted")
	}

	contractBindings := event172V3Object(t, contract, "bound_files")
	expectedBindings := []string{
		event174ExecutionGateAllocationWorkflowPath,
		registryPath,
		governanceDocPath,
		event174ExecutionGateAllocationTestPath,
		registryTestPath,
		event173AdmissionImplementationReceiptPath,
		event173AuthorizationAdmissionReceiptPath,
	}
	event172V3RequireKeys(t, contractBindings, expectedBindings)

	receiptFile := filepath.Join(root, filepath.FromSlash(event174ExecutionGateAllocationReceiptPath))
	receipt, err := event172V3ReadOptionalObject(receiptFile)
	if err != nil {
		if !errors.Is(err, os.ErrNotExist) {
			t.Fatal(err)
		}
		var registry projectEventRegistry
		strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &registry)
		event174RequireRegistryState(t, registry, track)
		for _, path := range expectedBindings {
			if event172V3BlobSHA(t, contractBindings, path) != gitOutput(t, root, "rev-parse", "HEAD:"+path) {
				t.Fatalf("Event174 implementation binding mismatch: %s", path)
			}
		}
		return
	}

	event172V3RequireKeys(t, receipt, []string{
		"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "production_scope_included", "status",
		"non_self_validating_receipt", "implementation_validation_completed_before_receipt_creation", "receipt_commit_validates_itself",
		"receipt_containing_head_requires_independent_revalidation", "implementation_validation_head", "routing_base_head", "track_id", "first_event", "last_event",
		"next_unallocated_event", "exact_predecessor_receipt_head", "implementation_validation_run", "validation_lanes", "bound_files", "receipt_binding",
		"public_release_boundary", "safety_boundary",
	})
	if event172V3String(t, receipt, "schema_version") != "modops.event174-runtime-operational-execution-gate-allocation-governance-validation-receipt.v1" || event172V3Int(t, receipt, "event") != 174 || event172V3Int(t, receipt, "parent_event") != 173 || event172V3String(t, receipt, "scope") != scope || !event172V3Bool(t, receipt, "development_only") || !event172V3Bool(t, receipt, "planning_only") || event172V3Bool(t, receipt, "production_scope_included") || event172V3String(t, receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !event172V3Bool(t, receipt, "non_self_validating_receipt") || !event172V3Bool(t, receipt, "implementation_validation_completed_before_receipt_creation") || event172V3Bool(t, receipt, "receipt_commit_validates_itself") || !event172V3Bool(t, receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event174 receipt sequencing drifted")
	}
	implementationHead := event172V3String(t, receipt, "implementation_validation_head")
	if !lowercaseGitSHA.MatchString(implementationHead) || event172V3String(t, receipt, "routing_base_head") != routingHead || event172V3String(t, receipt, "track_id") != track || event172V3Int(t, receipt, "first_event") != 174 || event172V3Int(t, receipt, "last_event") != 174 || event172V3Int(t, receipt, "next_unallocated_event") != 175 || event172V3String(t, receipt, "exact_predecessor_receipt_head") != predecessorTouching[0] {
		t.Fatal("Event174 receipt immutable evidence drifted")
	}
	registryRaw := []byte(gitOutput(t, root, "show", implementationHead+":"+registryPath))
	if err := rejectDuplicateJSONKeys(registryRaw); err != nil {
		t.Fatal(err)
	}
	var registry projectEventRegistry
	if err := json.Unmarshal(registryRaw, &registry); err != nil {
		t.Fatal(err)
	}
	event174RequireRegistryState(t, registry, track)

	run := event172V3Object(t, receipt, "implementation_validation_run")
	event172V3RequireKeys(t, run, []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id", "all_required_jobs"})
	for _, field := range []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id"} {
		if event172V3Int64(t, run, field) <= 0 {
			t.Fatalf("Event174 receipt run field invalid: %s", field)
		}
	}
	if event172V3String(t, run, "all_required_jobs") != "PASS" {
		t.Fatal("Event174 implementation validation was not complete")
	}
	lanes := event172V3Object(t, receipt, "validation_lanes")
	for _, lane := range []string{"exact_head_checkout", "scheme_b_isolation", "event173_admission_implementation_receipt_continuity", "event173_allocation_receipt_continuity", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event174_runtime_operational_execution_gate_machine_allocation", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if event172V3String(t, lanes, lane) != "PASS" {
			t.Fatalf("Event174 receipt lane is not PASS: %s", lane)
		}
	}
	if event172V3String(t, lanes, "windows_race") != "DEFERRED_NO_GCC" || event172V3Bool(t, lanes, "windows_race_tests_executed") || event172V3Bool(t, lanes, "windows_race_pass_claimed") {
		t.Fatal("Event174 receipt Windows race evidence is untruthful")
	}
	event172V3RequireClosedPublicBoundary(t, event172V3Object(t, receipt, "public_release_boundary"))
	event172V3RequireClosedSafetyBoundary(t, event172V3Object(t, receipt, "safety_boundary"))

	receiptBindings := event172V3Object(t, receipt, "bound_files")
	expectedReceiptBindings := append(append([]string{}, expectedBindings...), event174ExecutionGateAllocationContractPath)
	event172V3RequireKeys(t, receiptBindings, expectedReceiptBindings)
	if _, exists := receiptBindings[event174ExecutionGateAllocationReceiptPath]; exists {
		t.Fatal("Event174 receipt self-binds")
	}
	for _, path := range expectedReceiptBindings {
		if event172V3BlobSHA(t, receiptBindings, path) != gitOutput(t, root, "rev-parse", implementationHead+":"+path) {
			t.Fatalf("Event174 receipt binding mismatch: %s", path)
		}
	}

	receiptTouching := strings.Fields(gitOutput(t, root, "log", "--format=%H", "--", event174ExecutionGateAllocationReceiptPath))
	if len(receiptTouching) != 1 {
		t.Fatal("Event174 receipt introduction is not unique")
	}
	receiptCommit := receiptTouching[0]
	receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(receiptParents) != 2 || receiptParents[1] != implementationHead {
		t.Fatal("Event174 receipt is not a one-parent child of its implementation head")
	}
	receiptChanged := strings.Fields(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementationHead, receiptCommit))
	if len(receiptChanged) != 1 || filepath.ToSlash(receiptChanged[0]) != event174ExecutionGateAllocationReceiptPath {
		t.Fatal("Event174 receipt commit is not receipt-only")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")
}

func event174RequireRegistryState(t *testing.T, registry projectEventRegistry, track string) {
	t.Helper()
	if registry.LatestValidatedEvent != 172 || registry.LatestValidatedReceiptSHA != "5b05b733bb1cde201679d5593aaed114cbef8b80" || registry.HistoricalEventRange.FirstEvent != 1 || registry.HistoricalEventRange.LastEvent != 172 || !registry.HistoricalEventRange.ReallocationProhibited || len(registry.ActiveAllocations) != 2 || registry.NextUnallocatedEvent != 175 || registry.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event174 canonical registry mutation is not exact")
	}
	first := registry.ActiveAllocations[0]
	if first.TrackID != "event173-runtime-operational-execution-fresh-runtime-use-authorization-admission" || first.FirstEvent != 173 || first.LastEvent != 173 {
		t.Fatal("Event173 allocation drifted while allocating Event174")
	}
	second := registry.ActiveAllocations[1]
	if second.TrackID != track || second.FirstEvent != 174 || second.LastEvent != 174 {
		t.Fatal("Event174 allocation is not exact")
	}
	if err := validateAllocations(registry.ActiveAllocations, registry.HistoricalEventRange.LastEvent); err != nil {
		t.Fatal(err)
	}
	if err := validateNextUnallocatedEvent(registry); err != nil {
		t.Fatal(err)
	}
}
