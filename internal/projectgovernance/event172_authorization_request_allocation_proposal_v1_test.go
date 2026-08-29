package projectgovernance

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const event172ProposalContractPath = "config/event172-authorization-request-allocation-proposal-v1-contract.json"
const event172ProposalReceiptPath = "config/event172-authorization-request-allocation-proposal-v1-validation-receipt.json"
const event172ProposalTestPath = "internal/projectgovernance/event172_authorization_request_allocation_proposal_v1_test.go"
const event172ProposalWorkflowPath = ".github/workflows/pr-event172-authorization-request-allocation-proposal-v1-self-hosted-validation.yml"
const event172ProposalRegistryPath = "config/project-event-registry.json"
const event172ProposalGovernance = "docs/PROJECT_GOVERNANCE.md"
const event172ProposalReadiness = "config/event172-allocation-readiness-v1-validation-receipt.json"
const event172ProposalReadyContract = "config/event172-allocation-readiness-v1-contract.json"
const event172ProposalPolicyReceipt = "config/event171-runtime-operational-execution-policy-decision-validation-receipt.json"
const event172ProposalAllocationReceipt = "config/event171-policy-decision-allocation-v1-validation-receipt.json"

func TestEvent172AuthorizationRequestAllocationProposalV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := event171V4Root(t)
	contract := event171V4ReadMap(t, filepath.Join(root, filepath.FromSlash(event172ProposalContractPath)))
	event171V4RequireKeys(t, contract, []string{
		"schema_version", "scope", "development_only", "planning_only", "production_scope_included",
		"event_identity_allocated", "allocation_action_authorized", "proposed_event", "proposed_track_id",
		"proposed_first_event", "proposed_last_event", "next_unallocated_event_if_later_allocated",
		"scope_approved_for_future_machine_allocation", "request_only_scope",
		"fresh_external_runtime_use_authorization_still_required", "independent_runtime_use_authorization_review_still_required",
		"separate_authorization_admission_gate_still_required", "separate_runtime_operational_execution_gate_still_required",
		"validated_predecessor_receipt_path", "canonical_event171_policy_decision_receipt_path",
		"canonical_event171_allocation_receipt_path", "bound_files", "receipt_binding", "public_release_boundary", "safety_boundary",
	})
	if event171V4String(t, contract, "schema_version") != "modops.event172-authorization-request-allocation-proposal-v1-contract.v1" ||
		event171V4String(t, contract, "scope") != "DEVELOPMENT_ONLY_EVENT172_AUTHORIZATION_REQUEST_ALLOCATION_PROPOSAL" ||
		!event171V4Bool(t, contract, "development_only") || !event171V4Bool(t, contract, "planning_only") ||
		event171V4Bool(t, contract, "production_scope_included") || event171V4Bool(t, contract, "event_identity_allocated") ||
		event171V4Bool(t, contract, "allocation_action_authorized") {
		t.Fatal("Event172 allocation proposal identity or authority boundary invalid")
	}
	if event171V4Int(t, contract, "proposed_event") != 172 ||
		event171V4String(t, contract, "proposed_track_id") != "event172-runtime-operational-execution-fresh-runtime-use-authorization-request" ||
		event171V4Int(t, contract, "proposed_first_event") != 172 || event171V4Int(t, contract, "proposed_last_event") != 172 ||
		event171V4Int(t, contract, "next_unallocated_event_if_later_allocated") != 173 ||
		!event171V4Bool(t, contract, "scope_approved_for_future_machine_allocation") || !event171V4Bool(t, contract, "request_only_scope") ||
		!event171V4Bool(t, contract, "fresh_external_runtime_use_authorization_still_required") ||
		!event171V4Bool(t, contract, "independent_runtime_use_authorization_review_still_required") ||
		!event171V4Bool(t, contract, "separate_authorization_admission_gate_still_required") ||
		!event171V4Bool(t, contract, "separate_runtime_operational_execution_gate_still_required") {
		t.Fatal("Event172 allocation proposal scope is not bounded request-only governance")
	}
	if event171V4String(t, contract, "validated_predecessor_receipt_path") != event172ProposalReadiness ||
		event171V4String(t, contract, "canonical_event171_policy_decision_receipt_path") != event172ProposalPolicyReceipt ||
		event171V4String(t, contract, "canonical_event171_allocation_receipt_path") != event172ProposalAllocationReceipt {
		t.Fatal("Event172 allocation proposal predecessor paths drifted")
	}
	event171V4ValidateClosedBoundary(t, event171V4Map(t, contract, "public_release_boundary"), event171V4Map(t, contract, "safety_boundary"))
	binding := event171V4Map(t, contract, "receipt_binding")
	event171V4RequireKeys(t, binding, []string{"receipt_path", "receipt_may_not_bind_itself", "implementation_evidence_is_bound_to_pre_receipt_head", "independent_receipt_head_revalidation_required"})
	if event171V4String(t, binding, "receipt_path") != event172ProposalReceiptPath || !event171V4Bool(t, binding, "receipt_may_not_bind_itself") || !event171V4Bool(t, binding, "implementation_evidence_is_bound_to_pre_receipt_head") || !event171V4Bool(t, binding, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event172 allocation proposal receipt-binding policy invalid")
	}

	historicalReceipt := event171V4ReadMap(t, filepath.Join(root, filepath.FromSlash(event172ProposalReceiptPath)))
	historicalBindingRef := event171V4String(t, historicalReceipt, "implementation_validation_head")
	if !event171V4SHA40.MatchString(historicalBindingRef) {
		t.Fatal("Event172 allocation proposal historical implementation binding is invalid")
	}
	registry := event171V4ReadMapFromGit(t, root, historicalBindingRef, event172ProposalRegistryPath)
	if event171V4String(t, registry, "schema_version") != "modops.project-event-registry.v2" || !event171V4Bool(t, registry, "development_only") ||
		event171V4Int(t, registry, "latest_independently_validated_event") != 170 || event171V4Int(t, registry, "next_unallocated_event") != 172 {
		t.Fatal("Event172 allocation proposal historical pre-allocation registry binding drifted")
	}
	activeRaw, ok := registry["active_allocations"].([]any)
	if !ok || len(activeRaw) != 1 {
		t.Fatal("Event172 allocation proposal requires exactly one existing active allocation")
	}
	active, ok := activeRaw[0].(map[string]any)
	if !ok || event171V4String(t, active, "track_id") != "event171-runtime-operational-execution-policy-decision" || event171V4Int(t, active, "first_event") != 171 || event171V4Int(t, active, "last_event") != 171 {
		t.Fatal("Event172 historical proposal state did not keep Event172 unallocated")
	}

	readinessCommit := event171V4UniqueIntroduction(t, root, event172ProposalReadiness)
	event171V4Git(t, root, "merge-base", "--is-ancestor", readinessCommit, "HEAD")
	readiness := event171V4ReadMap(t, filepath.Join(root, filepath.FromSlash(event172ProposalReadiness)))
	if event171V4String(t, readiness, "schema_version") != "modops.event172-allocation-readiness-validation-receipt.v1" ||
		event171V4String(t, readiness, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event171V4Bool(t, readiness, "non_self_validating_receipt") || !event171V4Bool(t, readiness, "implementation_validation_completed_before_receipt_creation") ||
		event171V4Bool(t, readiness, "receipt_commit_validates_itself") || !event171V4Bool(t, readiness, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event172 allocation proposal predecessor readiness evidence invalid")
	}

	expected := []string{
		event172ProposalRegistryPath, event172ProposalGovernance, event172ProposalWorkflowPath,
		event172ProposalReadiness, event172ProposalReadyContract, event172ProposalPolicyReceipt, event172ProposalAllocationReceipt,
	}
	event171V4ValidateBindings(t, root, event171V4Map(t, contract, "bound_files"), expected, historicalBindingRef)

	receipt, err := event171V4ReadMapOptional(filepath.Join(root, filepath.FromSlash(event172ProposalReceiptPath)))
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return
		}
		t.Fatal(err)
	}
	event171V4RequireKeys(t, receipt, []string{
		"schema_version", "scope", "development_only", "planning_only", "production_scope_included", "status",
		"non_self_validating_receipt", "implementation_validation_completed_before_receipt_creation", "receipt_commit_validates_itself",
		"receipt_containing_head_requires_independent_revalidation", "implementation_validation_head", "routing_base_head",
		"implementation_validation_run", "validation_lanes", "bound_files", "receipt_binding", "public_release_boundary", "safety_boundary",
	})
	if event171V4String(t, receipt, "schema_version") != "modops.event172-authorization-request-allocation-proposal-v1-validation-receipt.v1" ||
		event171V4String(t, receipt, "scope") != "DEVELOPMENT_ONLY_EVENT172_AUTHORIZATION_REQUEST_ALLOCATION_PROPOSAL" ||
		!event171V4Bool(t, receipt, "development_only") || !event171V4Bool(t, receipt, "planning_only") || event171V4Bool(t, receipt, "production_scope_included") ||
		event171V4String(t, receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event171V4Bool(t, receipt, "non_self_validating_receipt") || !event171V4Bool(t, receipt, "implementation_validation_completed_before_receipt_creation") ||
		event171V4Bool(t, receipt, "receipt_commit_validates_itself") || !event171V4Bool(t, receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event172 allocation proposal receipt governance invalid")
	}
	implementationHead := event171V4String(t, receipt, "implementation_validation_head")
	routingHead := event171V4String(t, receipt, "routing_base_head")
	if !event171V4SHA40.MatchString(implementationHead) || !event171V4SHA40.MatchString(routingHead) {
		t.Fatal("Event172 allocation proposal receipt Git identity invalid")
	}
	event171V4Git(t, root, "merge-base", "--is-ancestor", routingHead, implementationHead)
	implementationDelta := event171V4NonEmpty(event171V4Git(t, root, "diff", "--name-only", routingHead+"..."+implementationHead))
	if len(implementationDelta) != 2 || !event172ProposalContains(implementationDelta, event172ProposalContractPath) || !event172ProposalContains(implementationDelta, event172ProposalTestPath) {
		t.Fatalf("Event172 allocation proposal implementation delta invalid: %v", implementationDelta)
	}
	run := event171V4Map(t, receipt, "implementation_validation_run")
	event171V4RequireKeys(t, run, []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id", "all_required_jobs"})
	for _, key := range []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id"} {
		if event171V4Int64(t, run, key) <= 0 {
			t.Fatalf("Event172 allocation proposal run identity %s invalid", key)
		}
	}
	if event171V4String(t, run, "all_required_jobs") != "PASS" {
		t.Fatal("Event172 allocation proposal implementation jobs not PASS")
	}
	lanes := event171V4Map(t, receipt, "validation_lanes")
	for _, key := range []string{
		"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "go_mod_verify",
		"full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan",
		"event171_policy_decision_receipt_continuity", "event172_readiness_receipt_continuity",
		"event172_remains_unallocated", "event172_allocation_proposal_scope", "legacy_3000_5000_scale_continuity", "go_vet",
		"reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif",
	} {
		if event171V4String(t, lanes, key) != "PASS" {
			t.Fatalf("Event172 allocation proposal receipt lane %s invalid", key)
		}
	}
	if event171V4String(t, lanes, "windows_race") != "DEFERRED_NO_GCC" || event171V4Bool(t, lanes, "windows_race_tests_executed") || event171V4Bool(t, lanes, "windows_race_pass_claimed") {
		t.Fatal("Event172 allocation proposal Windows race evidence invalid")
	}
	event171V4ValidateClosedBoundary(t, event171V4Map(t, receipt, "public_release_boundary"), event171V4Map(t, receipt, "safety_boundary"))
	receiptBinding := event171V4Map(t, receipt, "receipt_binding")
	if event171V4String(t, receiptBinding, "receipt_path") != event172ProposalReceiptPath || !event171V4Bool(t, receiptBinding, "receipt_may_not_bind_itself") || !event171V4Bool(t, receiptBinding, "implementation_evidence_is_bound_to_pre_receipt_head") || !event171V4Bool(t, receiptBinding, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event172 allocation proposal receipt binding governance invalid")
	}
	expectedReceipt := append(append([]string{}, expected...), event172ProposalContractPath, event172ProposalTestPath)
	event171V4ValidateBindings(t, root, event171V4Map(t, receipt, "bound_files"), expectedReceipt, implementationHead)
	if _, ok := event171V4Map(t, receipt, "bound_files")[event172ProposalReceiptPath]; ok {
		t.Fatal("Event172 allocation proposal receipt self-bound")
	}
	receiptCommit := event171V4UniqueIntroduction(t, root, event172ProposalReceiptPath)
	parents := strings.Fields(event171V4Git(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[1] != implementationHead {
		t.Fatal("Event172 allocation proposal receipt parent invalid")
	}
	changed := event171V4NonEmpty(event171V4Git(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementationHead, receiptCommit))
	if len(changed) != 1 || changed[0] != event172ProposalReceiptPath {
		t.Fatalf("Event172 allocation proposal receipt must be receipt-only: %v", changed)
	}
	event171V4Git(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")
}

func event172ProposalContains(values []string, target string) bool {
	for _, value := range values {
		if value == target {
			return true
		}
	}
	return false
}
