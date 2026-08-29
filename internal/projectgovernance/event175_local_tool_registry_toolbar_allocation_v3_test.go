package projectgovernance

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const (
	event175PhaseAAllocationContractPath = "config/event175-local-tool-registry-toolbar-allocation-governance-v3-contract.json"
	event175PhaseAAllocationReceiptPath  = "config/event175-local-tool-registry-toolbar-allocation-governance-v3-validation-receipt.json"
	event175PhaseAAllocationWorkflowPath = ".github/workflows/pr-event175-local-tool-registry-toolbar-allocation-v3-self-hosted-validation.yml"
	event175PhaseAAllocationTestPath     = "internal/projectgovernance/event175_local_tool_registry_toolbar_allocation_v3_test.go"
	event174GateImplementationReceipt    = "config/event174-runtime-operational-execution-gate-implementation-validation-receipt.json"
	event174GateAllocationReceipt        = "config/event174-runtime-operational-execution-gate-allocation-governance-v1-validation-receipt.json"
)

func TestEvent175LocalToolRegistryToolbarAllocationGovernanceV3ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	contract := event172V3ReadObject(t, filepath.Join(root, filepath.FromSlash(event175PhaseAAllocationContractPath)))
	event172V3RequireKeys(t, contract, []string{
		"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "production_scope_included",
		"track_id", "first_event", "last_event", "latest_independently_validated_event", "historical_last_event", "next_unallocated_event",
		"scope_approved_for_development_allocation", "canonical_runtime_tooling_issue", "canonical_gap_register_issue", "phase_a_only",
		"typed_private_discovery_registration_only", "creation_kit_tool_type", "opaque_tool_and_root_identity_required",
		"executable_product_version_required", "pe_architecture_required", "signer_metadata_when_available", "size_sha256_required",
		"runtime_channel_required", "compiler_header_identity_required", "capability_specific_toolbar_actions_required", "drift_invalidates_affected_capabilities",
		"game_or_mo2_execution_authorized", "filesystem_mutation_authorized", "runtime_operational_execution_authorized", "installation_authorized",
		"exact_predecessor_receipt_head", "canonical_predecessor_receipt_path", "historical_event174_allocation_receipt_path", "routing_base_head",
		"workflow_path", "registry_path", "registry_test_path", "allocation_test_path", "machine_allocation_mutation_performed",
		"strict_unknown_field_rejection_required", "duplicate_key_rejection_required", "canonical_input_order_required", "contiguous_ranges_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required", "self_hosted_codeql_sarif_required",
		"non_self_validating_receipt_required_after_implementation_validation", "windows_race_without_gcc", "bound_files", "receipt_binding",
		"public_release_boundary", "safety_boundary",
	})

	const (
		scope = "DEVELOPMENT_ONLY_EVENT175_LOCAL_TOOL_REGISTRY_TOOLBAR_PHASE_A_MACHINE_ALLOCATION"
		track = "event175-local-tool-registry-toolbar-phase-a"
	)
	if event172V3String(t, contract, "schema_version") != "modops.event175-local-tool-registry-toolbar-allocation-governance-contract.v3" ||
		event172V3Int(t, contract, "event") != 175 || event172V3Int(t, contract, "parent_event") != 174 ||
		event172V3String(t, contract, "scope") != scope || !event172V3Bool(t, contract, "development_only") ||
		!event172V3Bool(t, contract, "planning_only") || event172V3Bool(t, contract, "production_scope_included") {
		t.Fatal("Event175 allocation identity or authority boundary drifted")
	}
	if event172V3String(t, contract, "track_id") != track || event172V3Int(t, contract, "first_event") != 175 ||
		event172V3Int(t, contract, "last_event") != 175 || event172V3Int(t, contract, "latest_independently_validated_event") != 172 ||
		event172V3Int(t, contract, "historical_last_event") != 172 || event172V3Int(t, contract, "next_unallocated_event") != 176 ||
		event172V3Int(t, contract, "canonical_runtime_tooling_issue") != 63 || event172V3Int(t, contract, "canonical_gap_register_issue") != 120 {
		t.Fatal("Event175 allocation range or canonical roadmap binding drifted")
	}
	for _, field := range []string{
		"scope_approved_for_development_allocation", "phase_a_only", "typed_private_discovery_registration_only",
		"opaque_tool_and_root_identity_required", "executable_product_version_required", "pe_architecture_required",
		"signer_metadata_when_available", "size_sha256_required", "runtime_channel_required", "compiler_header_identity_required",
		"capability_specific_toolbar_actions_required", "drift_invalidates_affected_capabilities", "machine_allocation_mutation_performed",
		"strict_unknown_field_rejection_required", "duplicate_key_rejection_required", "canonical_input_order_required", "contiguous_ranges_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required", "self_hosted_codeql_sarif_required",
		"non_self_validating_receipt_required_after_implementation_validation",
	} {
		if !event172V3Bool(t, contract, field) {
			t.Fatalf("Event175 required fail-closed field is false: %s", field)
		}
	}
	if event172V3String(t, contract, "creation_kit_tool_type") != "creation_kit_skyrim_se" {
		t.Fatal("Event175 Creation Kit tool type drifted")
	}
	for _, field := range []string{"game_or_mo2_execution_authorized", "filesystem_mutation_authorized", "runtime_operational_execution_authorized", "installation_authorized"} {
		if event172V3Bool(t, contract, field) {
			t.Fatalf("Event175 allocation widened runtime authority: %s", field)
		}
	}
	if event172V3String(t, contract, "canonical_predecessor_receipt_path") != event174GateImplementationReceipt ||
		event172V3String(t, contract, "historical_event174_allocation_receipt_path") != event174GateAllocationReceipt ||
		event172V3String(t, contract, "workflow_path") != event175PhaseAAllocationWorkflowPath ||
		event172V3String(t, contract, "registry_path") != registryPath || event172V3String(t, contract, "registry_test_path") != registryTestPath ||
		event172V3String(t, contract, "allocation_test_path") != event175PhaseAAllocationTestPath {
		t.Fatal("Event175 path binding drifted")
	}

	race := event172V3Object(t, contract, "windows_race_without_gcc")
	event172V3RequireKeys(t, race, []string{"classification", "tests_executed", "pass_claimed"})
	if event172V3String(t, race, "classification") != "DEFERRED_NO_GCC" || event172V3Bool(t, race, "tests_executed") || event172V3Bool(t, race, "pass_claimed") {
		t.Fatal("Event175 Windows race evidence is untruthful")
	}
	event172V3RequireClosedPublicBoundary(t, event172V3Object(t, contract, "public_release_boundary"))
	event172V3RequireClosedSafetyBoundary(t, event172V3Object(t, contract, "safety_boundary"))

	predecessorTouching := strings.Fields(gitOutput(t, root, "log", "--format=%H", "--", event174GateImplementationReceipt))
	if len(predecessorTouching) != 1 || predecessorTouching[0] != event172V3String(t, contract, "exact_predecessor_receipt_head") {
		t.Fatal("Event175 predecessor is not the unique Event174 implementation receipt introduction")
	}
	allocationTouching := strings.Fields(gitOutput(t, root, "log", "--format=%H", "--", event174GateAllocationReceipt))
	if len(allocationTouching) != 1 {
		t.Fatal("Event174 allocation receipt introduction is not unique")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", allocationTouching[0], predecessorTouching[0])

	routingHead := event172V3String(t, contract, "routing_base_head")
	if !lowercaseGitSHA.MatchString(routingHead) {
		t.Fatal("Event175 routing base identity invalid")
	}
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routingHead))
	if len(routingParents) != 2 || routingParents[1] != predecessorTouching[0] {
		t.Fatal("Event175 routing base is not a one-parent child of the Event174 implementation receipt")
	}
	routingChanged := strings.Fields(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predecessorTouching[0], routingHead))
	if len(routingChanged) != 1 || filepath.ToSlash(routingChanged[0]) != event175PhaseAAllocationWorkflowPath {
		t.Fatal("Event175 routing base is not workflow-only")
	}

	var registry projectEventRegistry
	strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &registry)
	if registry.LatestValidatedEvent != 172 || registry.HistoricalEventRange.LastEvent != 172 || len(registry.ActiveAllocations) != 3 || registry.NextUnallocatedEvent != 176 || !registry.CanonicalRoadmaps.RuntimeToolingEventNumbersBooked || registry.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event175 registry allocation state drifted")
	}
	allocation := registry.ActiveAllocations[2]
	if allocation.TrackID != track || allocation.FirstEvent != 175 || allocation.LastEvent != 175 {
		t.Fatal("Event175 registry allocation is not exact")
	}

	binding := event172V3Object(t, contract, "receipt_binding")
	event172V3RequireKeys(t, binding, []string{"receipt_path", "receipt_may_not_bind_itself", "implementation_evidence_is_bound_to_pre_receipt_head", "independent_receipt_head_revalidation_required"})
	if event172V3String(t, binding, "receipt_path") != event175PhaseAAllocationReceiptPath || !event172V3Bool(t, binding, "receipt_may_not_bind_itself") ||
		!event172V3Bool(t, binding, "implementation_evidence_is_bound_to_pre_receipt_head") || !event172V3Bool(t, binding, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event175 receipt binding policy drifted")
	}

	contractBindings := event172V3Object(t, contract, "bound_files")
	expectedContractBindings := []string{event175PhaseAAllocationWorkflowPath, registryPath, registryTestPath, event174GateImplementationReceipt, event174GateAllocationReceipt}
	event172V3RequireKeys(t, contractBindings, expectedContractBindings)

	receiptFile := filepath.Join(root, filepath.FromSlash(event175PhaseAAllocationReceiptPath))
	receipt, err := event172V3ReadOptionalObject(receiptFile)
	if err != nil {
		if !errors.Is(err, os.ErrNotExist) {
			t.Fatal(err)
		}
		for _, path := range expectedContractBindings {
			if event172V3BlobSHA(t, contractBindings, path) != gitOutput(t, root, "rev-parse", "HEAD:"+path) {
				t.Fatalf("Event175 implementation binding mismatch: %s", path)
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
	if event172V3String(t, receipt, "schema_version") != "modops.event175-local-tool-registry-toolbar-allocation-governance-validation-receipt.v3" ||
		event172V3Int(t, receipt, "event") != 175 || event172V3Int(t, receipt, "parent_event") != 174 || event172V3String(t, receipt, "scope") != scope ||
		!event172V3Bool(t, receipt, "development_only") || !event172V3Bool(t, receipt, "planning_only") || event172V3Bool(t, receipt, "production_scope_included") ||
		event172V3String(t, receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !event172V3Bool(t, receipt, "non_self_validating_receipt") ||
		!event172V3Bool(t, receipt, "implementation_validation_completed_before_receipt_creation") || event172V3Bool(t, receipt, "receipt_commit_validates_itself") ||
		!event172V3Bool(t, receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event175 receipt sequencing drifted")
	}
	implementationHead := event172V3String(t, receipt, "implementation_validation_head")
	if !lowercaseGitSHA.MatchString(implementationHead) || event172V3String(t, receipt, "routing_base_head") != routingHead ||
		event172V3String(t, receipt, "track_id") != track || event172V3Int(t, receipt, "first_event") != 175 || event172V3Int(t, receipt, "last_event") != 175 ||
		event172V3Int(t, receipt, "next_unallocated_event") != 176 || event172V3String(t, receipt, "exact_predecessor_receipt_head") != predecessorTouching[0] {
		t.Fatal("Event175 receipt immutable evidence drifted")
	}

	run := event172V3Object(t, receipt, "implementation_validation_run")
	event172V3RequireKeys(t, run, []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id", "all_required_jobs"})
	for _, field := range []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id"} {
		if event172V3Int64(t, run, field) <= 0 {
			t.Fatalf("Event175 receipt run field invalid: %s", field)
		}
	}
	if event172V3String(t, run, "all_required_jobs") != "PASS" {
		t.Fatal("Event175 implementation validation was not complete")
	}
	lanes := event172V3Object(t, receipt, "validation_lanes")
	for _, lane := range []string{"exact_head_checkout", "scheme_b_isolation", "event174_gate_implementation_receipt_continuity", "event174_allocation_receipt_continuity", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event175_phase_a_machine_allocation", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if event172V3String(t, lanes, lane) != "PASS" {
			t.Fatalf("Event175 receipt lane is not PASS: %s", lane)
		}
	}
	if event172V3String(t, lanes, "windows_race") != "DEFERRED_NO_GCC" || event172V3Bool(t, lanes, "windows_race_tests_executed") || event172V3Bool(t, lanes, "windows_race_pass_claimed") {
		t.Fatal("Event175 receipt Windows race evidence is untruthful")
	}
	event172V3RequireClosedPublicBoundary(t, event172V3Object(t, receipt, "public_release_boundary"))
	event172V3RequireClosedSafetyBoundary(t, event172V3Object(t, receipt, "safety_boundary"))

	receiptBinding := event172V3Object(t, receipt, "receipt_binding")
	event172V3RequireKeys(t, receiptBinding, []string{"receipt_path", "receipt_may_not_bind_itself", "implementation_evidence_is_bound_to_pre_receipt_head", "independent_receipt_head_revalidation_required"})
	if event172V3String(t, receiptBinding, "receipt_path") != event175PhaseAAllocationReceiptPath || !event172V3Bool(t, receiptBinding, "receipt_may_not_bind_itself") ||
		!event172V3Bool(t, receiptBinding, "implementation_evidence_is_bound_to_pre_receipt_head") || !event172V3Bool(t, receiptBinding, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event175 receipt self-binding policy drifted")
	}

	receiptBindings := event172V3Object(t, receipt, "bound_files")
	expectedReceiptBindings := []string{event175PhaseAAllocationWorkflowPath, registryPath, registryTestPath, event175PhaseAAllocationContractPath, event175PhaseAAllocationTestPath, event174GateImplementationReceipt, event174GateAllocationReceipt}
	event172V3RequireKeys(t, receiptBindings, expectedReceiptBindings)
	for _, path := range expectedContractBindings {
		if event172V3BlobSHA(t, contractBindings, path) != gitOutput(t, root, "rev-parse", implementationHead+":"+path) {
			t.Fatalf("Event175 contract historical binding mismatch: %s", path)
		}
	}
	for _, path := range expectedReceiptBindings {
		if event172V3BlobSHA(t, receiptBindings, path) != gitOutput(t, root, "rev-parse", implementationHead+":"+path) {
			t.Fatalf("Event175 receipt historical binding mismatch: %s", path)
		}
	}

	gitOutput(t, root, "merge-base", "--is-ancestor", routingHead, implementationHead)
	implementationDelta := nonEmptyLines(gitOutput(t, root, "diff", "--name-only", routingHead+".."+implementationHead))
	for _, path := range []string{registryPath, registryTestPath, event175PhaseAAllocationContractPath, event175PhaseAAllocationTestPath} {
		if !contains(implementationDelta, path) {
			t.Fatalf("Event175 implementation missing required path: %s", path)
		}
	}
	if len(implementationDelta) != 4 {
		t.Fatalf("Event175 implementation delta cardinality = %d, want 4", len(implementationDelta))
	}

	introductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event175PhaseAAllocationReceiptPath))
	if len(introductions) != 1 {
		t.Fatalf("Event175 receipt introductions: %v", introductions)
	}
	receiptCommit := introductions[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[1] != implementationHead {
		t.Fatal("Event175 receipt parent is not the validated implementation head")
	}
	changed := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementationHead, receiptCommit))
	if len(changed) != 1 || changed[0] != event175PhaseAAllocationReceiptPath {
		t.Fatal("Event175 receipt introduction is not receipt-only")
	}
	if gitOutput(t, root, "rev-parse", implementationHead+":.github/workflows") != gitOutput(t, root, "rev-parse", receiptCommit+":.github/workflows") {
		t.Fatal("Event175 receipt introduction changed workflow bytes")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")
	if gitOutput(t, root, "rev-parse", receiptCommit+":"+event175PhaseAAllocationReceiptPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event175PhaseAAllocationReceiptPath) {
		t.Fatal("Event175 receipt bytes changed after immutable introduction")
	}
}
