package projectgovernance

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

const event172MutationExecutionPreflightContractPath = "config/event172-allocation-mutation-execution-preflight-v1-contract.json"
const event172MutationExecutionPreflightReceiptPath = "config/event172-allocation-mutation-execution-preflight-v1-validation-receipt.json"
const event172MutationExecutionPreflightWorkflowPath = ".github/workflows/pr-event172-allocation-mutation-execution-preflight-v1-self-hosted-validation.yml"
const event172MutationCandidateHardeningReceiptPathV1 = "config/event172-allocation-mutation-candidate-receipt-descendant-hardening-v1-validation-receipt.json"

func TestEvent172AllocationMutationExecutionPreflightV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	contract := event172ReadObject(t, filepath.Join(root, filepath.FromSlash(event172MutationExecutionPreflightContractPath)))
	preflightReceipt := event172ReadObject(t, filepath.Join(root, filepath.FromSlash(event172MutationExecutionPreflightReceiptPath)))
	historicalBindingRef := event172String(t, preflightReceipt, "implementation_validation_head")
	if !event172MutationCandidateSHA40.MatchString(historicalBindingRef) {
		t.Fatal("Event172 mutation-execution preflight historical binding reference is invalid")
	}
	if event172String(t, contract, "schema_version") != "modops.event172-allocation-mutation-execution-preflight-v1-contract.v1" || event172String(t, contract, "scope") != "DEVELOPMENT_ONLY_EVENT172_ALLOCATION_MUTATION_EXECUTION_PREFLIGHT" || !event172Bool(t, contract, "development_only") || !event172Bool(t, contract, "planning_only") || event172Bool(t, contract, "production_scope_included") || !event172Bool(t, contract, "preflight_only") || event172Bool(t, contract, "registry_mutation_performed") || event172Bool(t, contract, "allocation_execution_authorized_by_this_preflight") {
		t.Fatal("Event172 allocation-mutation execution-preflight identity or authority boundary drifted")
	}
	if event172Int(t, contract, "proposed_event") != 172 || event172String(t, contract, "proposed_track_id") != "event172-runtime-operational-execution-fresh-runtime-use-authorization-request" {
		t.Fatal("Event172 allocation-mutation execution-preflight target identity drifted")
	}
	if event172String(t, contract, "validated_predecessor_hardening_receipt_path") != event172MutationCandidateHardeningReceiptPathV1 || event172String(t, contract, "validated_predecessor_hardening_receipt_commit_sha") != "607bbdf6169d76cd556568991b22b74385e3dd08" || event172String(t, contract, "validated_predecessor_hardening_receipt_blob_sha") != "4ea967e535f9cbd6a44efab6c65b0ef6883b8cee" || !event172Bool(t, contract, "validated_predecessor_hardening_receipt_independently_revalidated") {
		t.Fatal("Event172 predecessor hardening receipt binding drifted")
	}
	if event172String(t, contract, "validated_mutation_candidate_receipt_path") != event172MutationCandidateReceiptPath || event172String(t, contract, "validated_mutation_candidate_receipt_commit_sha") != "c51845adc9cb63b81180e38c58bae0b67830d7a2" || event172String(t, contract, "validated_mutation_candidate_receipt_blob_sha") != "b29b5b267e22fc91ec690e03400eb19c15f57f52" {
		t.Fatal("Event172 mutation-candidate receipt binding drifted")
	}
	if event172String(t, contract, "validated_event171_policy_decision_receipt_path") != event171PolicyDecisionReceiptPathV1 || event172String(t, contract, "validated_event171_policy_decision_receipt_commit_sha") != "65066604ef0cac2158725367277b221591c084f7" || event172String(t, contract, "validated_event171_policy_decision_receipt_blob_sha") != "7820a60d93ef8cdbc8b5b3fe70f37678bd3a611d" {
		t.Fatal("Event171 policy-decision receipt binding drifted")
	}
	for _, key := range []string{"atomic_registry_mutation_still_required", "post_mutation_independent_validation_required", "fresh_external_runtime_use_authorization_still_required", "independent_runtime_use_authorization_review_still_required", "separate_authorization_admission_gate_still_required", "separate_runtime_operational_execution_gate_still_required"} {
		if !event172Bool(t, contract, key) {
			t.Fatalf("required fail-closed successor gate disabled: %s", key)
		}
	}
	event172AssertBoundaryClosed(t, event172Object(t, contract, "public_release_boundary"), event172Object(t, contract, "safety_boundary"))
	event172AssertPreflightReceiptBinding(t, event172Object(t, contract, "receipt_binding"))

	expectedBindings := map[string]string{
		registryPath: "4df0c9cee4c20bef9c2271f8c5cc134933b5460a",
		event172MutationCandidateHardeningReceiptPathV1: "4ea967e535f9cbd6a44efab6c65b0ef6883b8cee",
		event172MutationCandidateReceiptPath:            "b29b5b267e22fc91ec690e03400eb19c15f57f52",
		event172MutationCandidateContractPath:           "ffe2f56cc08dd1bdfa835e34c00be38a93c89b30",
		event171PolicyDecisionReceiptPathV1:             "7820a60d93ef8cdbc8b5b3fe70f37678bd3a611d",
		event172MutationExecutionPreflightWorkflowPath:  "3c9908abd0b6b3d05a4445042f93768d42d90a01",
	}
	bindings := event172Object(t, contract, "bound_files")
	if len(bindings) != len(expectedBindings) {
		t.Fatal("Event172 mutation-execution preflight bound-file cardinality drifted")
	}
	for path, want := range expectedBindings {
		bindingRef := "HEAD"
		if path == registryPath {
			bindingRef = historicalBindingRef
		}
		if event172String(t, event172Object(t, bindings, path), "git_blob_sha") != want || gitOutput(t, root, "rev-parse", bindingRef+":"+path) != want {
			t.Fatalf("Event172 mutation-execution preflight bound blob drifted: %s", path)
		}
	}
	if introductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event172MutationCandidateHardeningReceiptPathV1)); len(introductions) != 1 || introductions[0] != event172String(t, contract, "validated_predecessor_hardening_receipt_commit_sha") {
		t.Fatal("Event172 predecessor hardening receipt introduction topology drifted")
	}
	if introductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event172MutationCandidateReceiptPath)); len(introductions) != 1 || introductions[0] != event172String(t, contract, "validated_mutation_candidate_receipt_commit_sha") {
		t.Fatal("Event172 mutation-candidate receipt introduction topology drifted")
	}

	current := event172Object(t, contract, "current_registry")
	target := event172Object(t, contract, "target_registry")
	currentAllocation := event172Object(t, current, "active_allocation")
	targetAllocation := event172Object(t, target, "active_allocation")
	if event172Int(t, current, "latest_independently_validated_event") != 170 || event172Int(t, current, "historical_last_event") != 170 || event172String(t, currentAllocation, "track_id") != "event171-runtime-operational-execution-policy-decision" || event172Int(t, currentAllocation, "first_event") != 171 || event172Int(t, currentAllocation, "last_event") != 171 || event172Int(t, current, "next_unallocated_event") != 172 {
		t.Fatal("current registry precondition drifted")
	}
	if event172Int(t, target, "latest_independently_validated_event") != 171 || event172String(t, target, "latest_independently_validated_receipt_sha") != event172String(t, contract, "validated_event171_policy_decision_receipt_commit_sha") || event172Int(t, target, "historical_last_event") != 171 || event172String(t, targetAllocation, "track_id") != event172String(t, contract, "proposed_track_id") || event172Int(t, targetAllocation, "first_event") != 172 || event172Int(t, targetAllocation, "last_event") != 172 || event172Int(t, target, "next_unallocated_event") != 173 {
		t.Fatal("target registry preflight state drifted")
	}

	var historicalRegistry projectEventRegistry
	historicalRegistryBytes := []byte(gitOutput(t, root, "show", historicalBindingRef+":"+registryPath))
	if err := decodeStrictJSON(historicalRegistryBytes, &historicalRegistry); err != nil {
		t.Fatalf("decode historical canonical registry: %v", err)
	}
	if historicalRegistry.LatestValidatedEvent != 170 || historicalRegistry.HistoricalEventRange.LastEvent != 170 || len(historicalRegistry.ActiveAllocations) != 1 || historicalRegistry.ActiveAllocations[0].TrackID != "event171-runtime-operational-execution-policy-decision" || historicalRegistry.ActiveAllocations[0].FirstEvent != 171 || historicalRegistry.ActiveAllocations[0].LastEvent != 171 || historicalRegistry.NextUnallocatedEvent != 172 || historicalRegistry.SafetyBoundary.anyAuthorized() {
		t.Fatal("historically bound canonical registry does not match validated pre-mutation state")
	}
	candidate := historicalRegistry
	candidate.LatestValidatedEvent = 171
	candidate.LatestValidatedReceiptSHA = event172String(t, target, "latest_independently_validated_receipt_sha")
	candidate.HistoricalEventRange.LastEvent = 171
	candidate.ActiveAllocations = []eventAllocation{{TrackID: event172String(t, targetAllocation, "track_id"), FirstEvent: 172, LastEvent: 172}}
	candidate.NextUnallocatedEvent = 173
	if err := validateAllocations(candidate.ActiveAllocations, candidate.HistoricalEventRange.LastEvent); err != nil {
		t.Fatalf("target Event172 allocation preflight is invalid: %v", err)
	}
	if err := validateNextUnallocatedEvent(candidate); err != nil {
		t.Fatalf("target Event172 next-event preflight is invalid: %v", err)
	}
	if candidate.SafetyBoundary.anyAuthorized() {
		t.Fatal("target Event172 registry preflight widened runtime authority")
	}
	if _, err := os.Stat(filepath.Join(root, filepath.FromSlash("scripts/check_public_privacy.py"))); err != nil {
		t.Fatalf("required future public-snapshot privacy checker is unavailable: %v", err)
	}

	receiptFile := filepath.Join(root, filepath.FromSlash(event172MutationExecutionPreflightReceiptPath))
	if _, err := os.Stat(receiptFile); err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return
		}
		t.Fatalf("stat optional Event172 mutation-execution preflight receipt: %v", err)
	}
	receipt := event172ReadObject(t, receiptFile)
	if event172String(t, receipt, "schema_version") != "modops.event172-allocation-mutation-execution-preflight-v1-validation-receipt.v1" || event172String(t, receipt, "scope") != event172String(t, contract, "scope") || !event172Bool(t, receipt, "development_only") || !event172Bool(t, receipt, "planning_only") || event172Bool(t, receipt, "production_scope_included") || event172String(t, receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !event172Bool(t, receipt, "non_self_validating_receipt") || !event172Bool(t, receipt, "implementation_validation_completed_before_receipt_creation") || event172Bool(t, receipt, "receipt_commit_validates_itself") || !event172Bool(t, receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event172 mutation-execution preflight receipt identity or sequencing drifted")
	}
	implementationHead := event172String(t, receipt, "implementation_validation_head")
	routingHead := event172String(t, receipt, "routing_base_head")
	if !event172MutationCandidateSHA40.MatchString(implementationHead) || !event172MutationCandidateSHA40.MatchString(routingHead) {
		t.Fatal("Event172 mutation-execution preflight receipt Git identity is invalid")
	}
	event172AssertBoundaryClosed(t, event172Object(t, receipt, "public_release_boundary"), event172Object(t, receipt, "safety_boundary"))
	event172AssertPreflightReceiptBinding(t, event172Object(t, receipt, "receipt_binding"))
	lanes := event172Object(t, receipt, "validation_lanes")
	for _, lane := range []string{"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event172_mutation_candidate_hardening_receipt_continuity", "event172_registry_unchanged", "event172_target_registry_preconditions", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if event172String(t, lanes, lane) != "PASS" {
			t.Fatalf("Event172 mutation-execution preflight receipt lane %s is not PASS", lane)
		}
	}
	if event172String(t, lanes, "windows_race") != "DEFERRED_NO_GCC" || event172Bool(t, lanes, "windows_race_tests_executed") || event172Bool(t, lanes, "windows_race_pass_claimed") {
		t.Fatal("Event172 mutation-execution preflight Windows race evidence is untruthful")
	}
	receiptBindings := event172Object(t, receipt, "bound_files")
	if _, selfBound := receiptBindings[event172MutationExecutionPreflightReceiptPath]; selfBound {
		t.Fatal("Event172 mutation-execution preflight receipt must not bind itself")
	}
	for path := range receiptBindings {
		blob := event172String(t, event172Object(t, receiptBindings, path), "git_blob_sha")
		if !event172MutationCandidateSHA40.MatchString(blob) || gitOutput(t, root, "rev-parse", implementationHead+":"+path) != blob {
			t.Fatalf("Event172 mutation-execution preflight receipt bound blob drifted: %s", path)
		}
	}
	introductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event172MutationExecutionPreflightReceiptPath))
	if len(introductions) != 1 {
		t.Fatalf("Event172 mutation-execution preflight receipt introductions: %v", introductions)
	}
	receiptCommit := introductions[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[1] != implementationHead {
		t.Fatal("Event172 mutation-execution preflight receipt parent drifted")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementationHead, receiptCommit)); len(delta) != 1 || delta[0] != event172MutationExecutionPreflightReceiptPath {
		t.Fatalf("Event172 mutation-execution preflight receipt is not receipt-only: %v", delta)
	}
	if gitOutput(t, root, "rev-parse", receiptCommit+":"+event172MutationExecutionPreflightReceiptPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event172MutationExecutionPreflightReceiptPath) {
		t.Fatal("Event172 mutation-execution preflight receipt bytes changed after introduction")
	}
}

func event172AssertPreflightReceiptBinding(t *testing.T, binding map[string]any) {
	t.Helper()
	if event172String(t, binding, "receipt_path") != event172MutationExecutionPreflightReceiptPath || !event172Bool(t, binding, "receipt_may_not_bind_itself") || !event172Bool(t, binding, "implementation_evidence_is_bound_to_pre_receipt_head") || !event172Bool(t, binding, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event172 mutation-execution preflight receipt binding policy drifted")
	}
}
