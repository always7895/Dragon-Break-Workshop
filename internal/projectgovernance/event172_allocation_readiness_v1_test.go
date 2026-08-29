package projectgovernance

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const (
	event172ReadinessContractPath        = "config/event172-allocation-readiness-v1-contract.json"
	event172ReadinessReceiptPath         = "config/event172-allocation-readiness-v1-validation-receipt.json"
	event172ReadinessWorkflowPath        = ".github/workflows/pr-event172-allocation-readiness-v1-self-hosted-validation.yml"
	event172ReadinessTestPath            = "internal/projectgovernance/event172_allocation_readiness_v1_test.go"
	event172ReadinessRegistryPath        = "config/project-event-registry.json"
	event172ReadinessGovernancePath      = "docs/PROJECT_GOVERNANCE.md"
	event172PredecessorReceiptPath       = "config/event171-runtime-operational-execution-policy-decision-validation-receipt.json"
	event172PredecessorContractPath      = "config/event171-runtime-operational-execution-policy-decision-contract.json"
	event172PredecessorAllocationReceipt = "config/event171-policy-decision-allocation-v1-validation-receipt.json"
)

func TestEvent172AllocationReadinessV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := event171V4Root(t)
	contract := event171V4ReadMap(t, filepath.Join(root, filepath.FromSlash(event172ReadinessContractPath)))
	event171V4RequireKeys(t, contract, []string{
		"schema_version", "scope", "development_only", "planning_only", "production_scope_included",
		"event_identity_allocated", "allocation_action_authorized", "latest_registry_validated_event_must_remain",
		"next_unallocated_event_must_remain", "active_allocation_event_must_remain", "active_allocation_track_must_remain",
		"validated_predecessor_receipt_path", "validated_predecessor_receipt_independently_revalidated",
		"canonical_event171_policy_decision_contract_path", "canonical_event171_allocation_receipt_path",
		"policy_decision_future_gate_eligibility_required", "fresh_runtime_use_authorization_still_required",
		"independent_runtime_use_authorization_review_still_required", "separate_runtime_operational_execution_gate_still_required",
		"bound_files", "receipt_binding", "public_release_boundary", "safety_boundary",
	})
	if event171V4String(t, contract, "schema_version") != "modops.event172-allocation-readiness-contract.v1" ||
		event171V4String(t, contract, "scope") != "DEVELOPMENT_ONLY_EVENT172_ALLOCATION_READINESS" ||
		!event171V4Bool(t, contract, "development_only") || !event171V4Bool(t, contract, "planning_only") ||
		event171V4Bool(t, contract, "production_scope_included") || event171V4Bool(t, contract, "event_identity_allocated") ||
		event171V4Bool(t, contract, "allocation_action_authorized") {
		t.Fatal("Event172 readiness contract identity or authority boundary invalid")
	}
	if event171V4Int(t, contract, "latest_registry_validated_event_must_remain") != 170 ||
		event171V4Int(t, contract, "next_unallocated_event_must_remain") != 172 ||
		event171V4Int(t, contract, "active_allocation_event_must_remain") != 171 ||
		event171V4String(t, contract, "active_allocation_track_must_remain") != "event171-runtime-operational-execution-policy-decision" {
		t.Fatal("Event172 readiness allocation boundary invalid")
	}
	if event171V4String(t, contract, "validated_predecessor_receipt_path") != event172PredecessorReceiptPath ||
		!event171V4Bool(t, contract, "validated_predecessor_receipt_independently_revalidated") ||
		event171V4String(t, contract, "canonical_event171_policy_decision_contract_path") != event172PredecessorContractPath ||
		event171V4String(t, contract, "canonical_event171_allocation_receipt_path") != event172PredecessorAllocationReceipt ||
		!event171V4Bool(t, contract, "policy_decision_future_gate_eligibility_required") ||
		!event171V4Bool(t, contract, "fresh_runtime_use_authorization_still_required") ||
		!event171V4Bool(t, contract, "independent_runtime_use_authorization_review_still_required") ||
		!event171V4Bool(t, contract, "separate_runtime_operational_execution_gate_still_required") {
		t.Fatal("Event172 readiness predecessor requirements invalid")
	}
	event171V4ValidateClosedBoundary(t, event171V4Map(t, contract, "public_release_boundary"), event171V4Map(t, contract, "safety_boundary"))
	binding := event171V4Map(t, contract, "receipt_binding")
	event171V4RequireKeys(t, binding, []string{"receipt_path", "receipt_may_not_bind_itself", "implementation_evidence_is_bound_to_pre_receipt_head", "independent_receipt_head_revalidation_required"})
	if event171V4String(t, binding, "receipt_path") != event172ReadinessReceiptPath || !event171V4Bool(t, binding, "receipt_may_not_bind_itself") || !event171V4Bool(t, binding, "implementation_evidence_is_bound_to_pre_receipt_head") || !event171V4Bool(t, binding, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event172 readiness receipt-binding policy invalid")
	}

	historicalReceipt := event171V4ReadMap(t, filepath.Join(root, filepath.FromSlash(event172ReadinessReceiptPath)))
	historicalBindingRef := event171V4String(t, historicalReceipt, "implementation_validation_head")
	if !event171V4SHA40.MatchString(historicalBindingRef) {
		t.Fatal("Event172 readiness historical implementation binding is invalid")
	}
	registry := event171V4ReadMapFromGit(t, root, historicalBindingRef, event172ReadinessRegistryPath)
	if event171V4String(t, registry, "schema_version") != "modops.project-event-registry.v2" || !event171V4Bool(t, registry, "development_only") ||
		event171V4Int(t, registry, "latest_independently_validated_event") != 170 || event171V4Int(t, registry, "next_unallocated_event") != 172 ||
		!event171V4SHA40.MatchString(event171V4String(t, registry, "latest_independently_validated_receipt_sha")) {
		t.Fatal("Event172 readiness historical pre-allocation registry binding drifted")
	}
	activeRaw, ok := registry["active_allocations"].([]any)
	if !ok || len(activeRaw) != 1 {
		t.Fatal("Event172 readiness requires exactly one active allocation")
	}
	active, ok := activeRaw[0].(map[string]any)
	if !ok || event171V4String(t, active, "track_id") != "event171-runtime-operational-execution-policy-decision" || event171V4Int(t, active, "first_event") != 171 || event171V4Int(t, active, "last_event") != 171 {
		t.Fatal("Event172 historical readiness state did not keep Event172 unallocated")
	}

	predecessorCommit := event171V4UniqueIntroduction(t, root, event172PredecessorReceiptPath)
	event171V4Git(t, root, "merge-base", "--is-ancestor", predecessorCommit, "HEAD")
	predecessor := event171V4ReadMap(t, filepath.Join(root, filepath.FromSlash(event172PredecessorReceiptPath)))
	if event171V4String(t, predecessor, "schema_version") != "modops.event171-runtime-operational-execution-policy-decision-validation-receipt.v1" ||
		event171V4String(t, predecessor, "scope") != "DEVELOPMENT_ONLY_RUNTIME_OPERATIONAL_EXECUTION_POLICY_DECISION" ||
		!event171V4Bool(t, predecessor, "development_only") || !event171V4Bool(t, predecessor, "planning_only") || event171V4Bool(t, predecessor, "production_scope_included") ||
		event171V4String(t, predecessor, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event171V4Bool(t, predecessor, "non_self_validating_receipt") || !event171V4Bool(t, predecessor, "implementation_validation_completed_before_receipt_creation") ||
		event171V4Bool(t, predecessor, "receipt_commit_validates_itself") || !event171V4Bool(t, predecessor, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("validated Event171 policy-decision receipt governance drifted")
	}
	predecessorContract := event171V4ReadMap(t, filepath.Join(root, filepath.FromSlash(event172PredecessorContractPath)))
	if event171V4String(t, predecessorContract, "schema_version") != "modops.event171-runtime-operational-execution-policy-decision-contract.v1" ||
		!event171V4Bool(t, predecessorContract, "policy_change_granted_for_future_gate_eligibility_by_decision") ||
		!event171V4Bool(t, predecessorContract, "future_runtime_operational_execution_gate_eligibility_approved") ||
		!event171V4Bool(t, predecessorContract, "fresh_runtime_use_authorization_still_required") ||
		!event171V4Bool(t, predecessorContract, "independent_runtime_use_authorization_review_still_required") ||
		!event171V4Bool(t, predecessorContract, "separate_runtime_operational_execution_gate_required") ||
		event171V4Bool(t, predecessorContract, "runtime_operational_execution_authorized_by_gate") ||
		event171V4Bool(t, predecessorContract, "operational_capacity_consumption_authorized_by_gate") {
		t.Fatal("Event171 policy decision is not a fail-closed predecessor for Event172 readiness")
	}

	expected := []string{
		event172ReadinessRegistryPath, event172ReadinessGovernancePath, event172ReadinessWorkflowPath,
		event172PredecessorReceiptPath, event172PredecessorContractPath, event172PredecessorAllocationReceipt,
		event172ReadinessTestPath,
	}
	receiptFile := filepath.Join(root, filepath.FromSlash(event172ReadinessReceiptPath))
	receipt, err := event171V4ReadMapOptional(receiptFile)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			event171V4ValidateBindings(t, root, event171V4Map(t, contract, "bound_files"), expected, "HEAD")
			return
		}
		t.Fatal(err)
	}

	event171V4RequireKeys(t, receipt, []string{
		"schema_version", "scope", "development_only", "planning_only", "production_scope_included", "status",
		"non_self_validating_receipt", "implementation_validation_completed_before_receipt_creation", "receipt_commit_validates_itself",
		"receipt_containing_head_requires_independent_revalidation", "implementation_validation_head", "implementation_tree_sha", "routing_base_head",
		"workflow_tree_sha", "implementation_validation_run", "validation_lanes", "bound_files", "receipt_binding", "public_release_boundary", "safety_boundary",
	})
	if event171V4String(t, receipt, "schema_version") != "modops.event172-allocation-readiness-validation-receipt.v1" ||
		event171V4String(t, receipt, "scope") != "DEVELOPMENT_ONLY_EVENT172_ALLOCATION_READINESS" ||
		!event171V4Bool(t, receipt, "development_only") || !event171V4Bool(t, receipt, "planning_only") || event171V4Bool(t, receipt, "production_scope_included") ||
		event171V4String(t, receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event171V4Bool(t, receipt, "non_self_validating_receipt") || !event171V4Bool(t, receipt, "implementation_validation_completed_before_receipt_creation") ||
		event171V4Bool(t, receipt, "receipt_commit_validates_itself") || !event171V4Bool(t, receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event172 readiness receipt governance invalid")
	}
	implementationHead := event171V4String(t, receipt, "implementation_validation_head")
	routingHead := event171V4String(t, receipt, "routing_base_head")
	if !event171V4SHA40.MatchString(implementationHead) || !event171V4SHA40.MatchString(routingHead) || !event171V4SHA40.MatchString(event171V4String(t, receipt, "implementation_tree_sha")) || !event171V4SHA40.MatchString(event171V4String(t, receipt, "workflow_tree_sha")) {
		t.Fatal("Event172 readiness receipt Git identity invalid")
	}
	if event171V4Git(t, root, "rev-parse", implementationHead+"^{tree}") != event171V4String(t, receipt, "implementation_tree_sha") ||
		event171V4Git(t, root, "rev-parse", routingHead+":.github/workflows") != event171V4String(t, receipt, "workflow_tree_sha") ||
		event171V4Git(t, root, "rev-parse", implementationHead+":.github/workflows") != event171V4String(t, receipt, "workflow_tree_sha") {
		t.Fatal("Event172 readiness receipt tree binding invalid")
	}
	routingParents := strings.Fields(event171V4Git(t, root, "rev-list", "--parents", "-n", "1", routingHead))
	if len(routingParents) != 2 || routingParents[1] != predecessorCommit {
		t.Fatal("Event172 readiness routing predecessor drifted")
	}
	implementationParents := strings.Fields(event171V4Git(t, root, "rev-list", "--parents", "-n", "1", implementationHead))
	if len(implementationParents) != 2 || implementationParents[1] != routingHead {
		t.Fatal("Event172 readiness implementation parent drifted")
	}
	run := event171V4Map(t, receipt, "implementation_validation_run")
	event171V4RequireKeys(t, run, []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id", "all_required_jobs"})
	for _, key := range []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id"} {
		if event171V4Int64(t, run, key) <= 0 {
			t.Fatalf("Event172 readiness receipt run identity %s invalid", key)
		}
	}
	if event171V4String(t, run, "all_required_jobs") != "PASS" {
		t.Fatal("Event172 readiness receipt required jobs not PASS")
	}
	lanes := event171V4Map(t, receipt, "validation_lanes")
	for _, key := range []string{
		"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "go_mod_verify",
		"full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan",
		"event171_policy_decision_receipt_continuity", "event171_policy_decision_contract_continuity", "event171_allocation_receipt_continuity",
		"event172_remains_unallocated", "event172_allocation_readiness", "legacy_3000_5000_scale_continuity", "go_vet",
		"reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif",
	} {
		if event171V4String(t, lanes, key) != "PASS" {
			t.Fatalf("Event172 readiness receipt lane %s invalid", key)
		}
	}
	if event171V4String(t, lanes, "windows_race") != "DEFERRED_NO_GCC" || event171V4Bool(t, lanes, "windows_race_tests_executed") || event171V4Bool(t, lanes, "windows_race_pass_claimed") {
		t.Fatal("Event172 readiness Windows race evidence invalid")
	}
	event171V4ValidateClosedBoundary(t, event171V4Map(t, receipt, "public_release_boundary"), event171V4Map(t, receipt, "safety_boundary"))
	receiptBinding := event171V4Map(t, receipt, "receipt_binding")
	event171V4RequireKeys(t, receiptBinding, []string{"receipt_path", "receipt_may_not_bind_itself", "implementation_evidence_is_bound_to_pre_receipt_head", "independent_receipt_head_revalidation_required"})
	if event171V4String(t, receiptBinding, "receipt_path") != event172ReadinessReceiptPath || !event171V4Bool(t, receiptBinding, "receipt_may_not_bind_itself") || !event171V4Bool(t, receiptBinding, "implementation_evidence_is_bound_to_pre_receipt_head") || !event171V4Bool(t, receiptBinding, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event172 readiness receipt binding governance invalid")
	}

	event171V4ValidateBindings(t, root, event171V4Map(t, contract, "bound_files"), expected, implementationHead)
	expectedReceipt := append(append([]string{}, expected...), event172ReadinessContractPath)
	event171V4ValidateBindings(t, root, event171V4Map(t, receipt, "bound_files"), expectedReceipt, implementationHead)
	if _, ok := event171V4Map(t, receipt, "bound_files")[event172ReadinessReceiptPath]; ok {
		t.Fatal("Event172 readiness receipt self-bound")
	}
	receiptCommit := event171V4UniqueIntroduction(t, root, event172ReadinessReceiptPath)
	receiptParents := strings.Fields(event171V4Git(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(receiptParents) != 2 || receiptParents[1] != implementationHead {
		t.Fatal("Event172 readiness receipt parent lineage invalid")
	}
	changed := event171V4NonEmpty(event171V4Git(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementationHead, receiptCommit))
	if len(changed) != 1 || changed[0] != event172ReadinessReceiptPath {
		t.Fatalf("Event172 readiness receipt must be receipt-only: %v", changed)
	}
	event171V4Git(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")
}
