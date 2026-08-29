package projectgovernance

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

const event172MutationCandidateContractPath = "config/event172-authorization-request-allocation-mutation-candidate-v1-contract.json"
const event172MutationCandidateReceiptPath = "config/event172-authorization-request-allocation-mutation-candidate-v1-validation-receipt.json"
const event172MutationCandidateWorkflowPath = ".github/workflows/pr-event172-authorization-request-allocation-mutation-candidate-v1-self-hosted-validation.yml"
const event172ExecutionPlanContractPathV1 = "config/event172-authorization-request-allocation-execution-plan-v1-contract.json"
const event172ExecutionPlanReceiptPathV1 = "config/event172-authorization-request-allocation-execution-plan-v1-validation-receipt.json"
const event171PolicyDecisionReceiptPathV1 = "config/event171-runtime-operational-execution-policy-decision-validation-receipt.json"

var event172MutationCandidateSHA40 = regexp.MustCompile(`^[0-9a-f]{40}$`)

func TestEvent172AuthorizationRequestAllocationMutationCandidateV1ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	contract := event172ReadObject(t, filepath.Join(root, filepath.FromSlash(event172MutationCandidateContractPath)))
	if event172String(t, contract, "schema_version") != "modops.event172-authorization-request-allocation-mutation-candidate-v1-contract.v1" || event172String(t, contract, "scope") != "DEVELOPMENT_ONLY_EVENT172_AUTHORIZATION_REQUEST_ALLOCATION_MUTATION_CANDIDATE" || !event172Bool(t, contract, "development_only") || !event172Bool(t, contract, "planning_only") || event172Bool(t, contract, "production_scope_included") || !event172Bool(t, contract, "candidate_only") || event172Bool(t, contract, "registry_mutation_performed") || event172Bool(t, contract, "allocation_action_authorized") || event172Bool(t, contract, "allocation_execution_authorized_by_this_candidate") {
		t.Fatal("Event172 mutation-candidate identity or authority boundary drifted")
	}
	if event172Int(t, contract, "proposed_event") != 172 || event172String(t, contract, "proposed_track_id") != "event172-runtime-operational-execution-fresh-runtime-use-authorization-request" {
		t.Fatal("Event172 mutation-candidate target identity drifted")
	}
	if event172String(t, contract, "validated_execution_plan_receipt_path") != event172ExecutionPlanReceiptPathV1 || event172String(t, contract, "validated_execution_plan_receipt_commit_sha") != "1be03feec9168f5d10eefda9db61966564b0344e" || event172String(t, contract, "validated_execution_plan_receipt_blob_sha") != "779e3f6ffe2a1d54140b746c396cf5281ab715db" || !event172Bool(t, contract, "validated_execution_plan_receipt_independently_revalidated") {
		t.Fatal("Event172 execution-plan predecessor binding drifted")
	}
	if event172String(t, contract, "validated_event171_policy_decision_receipt_path") != event171PolicyDecisionReceiptPathV1 || event172String(t, contract, "validated_event171_policy_decision_receipt_commit_sha") != "65066604ef0cac2158725367277b221591c084f7" || event172String(t, contract, "validated_event171_policy_decision_receipt_blob_sha") != "7820a60d93ef8cdbc8b5b3fe70f37678bd3a611d" {
		t.Fatal("Event171 policy-decision predecessor binding drifted")
	}
	for _, key := range []string{"atomic_registry_mutation_still_required", "post_mutation_independent_validation_required", "fresh_external_runtime_use_authorization_still_required", "independent_runtime_use_authorization_review_still_required", "separate_authorization_admission_gate_still_required", "separate_runtime_operational_execution_gate_still_required"} {
		if !event172Bool(t, contract, key) {
			t.Fatalf("required fail-closed successor gate disabled: %s", key)
		}
	}
	event172AssertBoundaryClosed(t, event172Object(t, contract, "public_release_boundary"), event172Object(t, contract, "safety_boundary"))
	event172AssertReceiptBinding(t, event172Object(t, contract, "receipt_binding"))

	historicalReceipt := event172ReadObject(t, filepath.Join(root, filepath.FromSlash(event172MutationCandidateReceiptPath)))
	historicalBindingRef := event172String(t, historicalReceipt, "implementation_validation_head")
	if !event172MutationCandidateSHA40.MatchString(historicalBindingRef) {
		t.Fatal("Event172 mutation-candidate historical implementation binding is invalid")
	}

	expectedBindings := map[string]string{
		registryPath:                          "4df0c9cee4c20bef9c2271f8c5cc134933b5460a",
		event172ExecutionPlanReceiptPathV1:    "779e3f6ffe2a1d54140b746c396cf5281ab715db",
		event172ExecutionPlanContractPathV1:   "6c7ddfd8797161f08540a6b20fa92d84c6f6e3a1",
		event171PolicyDecisionReceiptPathV1:   "7820a60d93ef8cdbc8b5b3fe70f37678bd3a611d",
		event172MutationCandidateWorkflowPath: "4151c34177097cacffe654149a74cc5dc282deeb",
	}
	bindings := event172Object(t, contract, "bound_files")
	if len(bindings) != len(expectedBindings) {
		t.Fatal("Event172 mutation-candidate bound-file cardinality drifted")
	}
	for path, want := range expectedBindings {
		if event172String(t, event172Object(t, bindings, path), "git_blob_sha") != want || gitOutput(t, root, "rev-parse", historicalBindingRef+":"+path) != want {
			t.Fatalf("Event172 mutation-candidate historical bound blob drifted: %s", path)
		}
	}
	if introductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event172ExecutionPlanReceiptPathV1)); len(introductions) != 1 || introductions[0] != event172String(t, contract, "validated_execution_plan_receipt_commit_sha") {
		t.Fatal("Event172 execution-plan receipt introduction topology drifted")
	}
	if introductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event171PolicyDecisionReceiptPathV1)); len(introductions) != 1 || introductions[0] != event172String(t, contract, "validated_event171_policy_decision_receipt_commit_sha") {
		t.Fatal("Event171 policy-decision receipt introduction topology drifted")
	}

	current := event172Object(t, contract, "current_registry")
	target := event172Object(t, contract, "target_registry_candidate")
	currentAllocation := event172Object(t, current, "active_allocation")
	targetAllocation := event172Object(t, target, "active_allocation")
	if event172Int(t, current, "latest_independently_validated_event") != 170 || event172Int(t, current, "historical_last_event") != 170 || event172String(t, currentAllocation, "track_id") != "event171-runtime-operational-execution-policy-decision" || event172Int(t, currentAllocation, "first_event") != 171 || event172Int(t, currentAllocation, "last_event") != 171 || event172Int(t, current, "next_unallocated_event") != 172 {
		t.Fatal("current registry expectation drifted")
	}
	if event172Int(t, target, "latest_independently_validated_event") != 171 || event172Int(t, target, "historical_last_event") != 171 || event172String(t, targetAllocation, "track_id") != event172String(t, contract, "proposed_track_id") || event172Int(t, targetAllocation, "first_event") != 172 || event172Int(t, targetAllocation, "last_event") != 172 || event172Int(t, target, "next_unallocated_event") != 173 {
		t.Fatal("target registry candidate drifted")
	}

	var registry projectEventRegistry
	historicalRegistryBytes := []byte(gitOutput(t, root, "show", historicalBindingRef+":"+registryPath))
	if err := decodeStrictJSON(historicalRegistryBytes, &registry); err != nil {
		t.Fatalf("decode historical canonical registry: %v", err)
	}
	if registry.LatestValidatedEvent != 170 || registry.HistoricalEventRange.LastEvent != 170 || len(registry.ActiveAllocations) != 1 || registry.ActiveAllocations[0].TrackID != "event171-runtime-operational-execution-policy-decision" || registry.ActiveAllocations[0].FirstEvent != 171 || registry.ActiveAllocations[0].LastEvent != 171 || registry.NextUnallocatedEvent != 172 || registry.SafetyBoundary.anyAuthorized() {
		t.Fatal("historically bound canonical registry drifted before authorized atomic mutation")
	}
	candidate := registry
	candidate.LatestValidatedEvent = 171
	candidate.LatestValidatedReceiptSHA = event172String(t, contract, "validated_event171_policy_decision_receipt_commit_sha")
	candidate.HistoricalEventRange.LastEvent = 171
	candidate.ActiveAllocations = []eventAllocation{{TrackID: event172String(t, targetAllocation, "track_id"), FirstEvent: 172, LastEvent: 172}}
	candidate.NextUnallocatedEvent = 173
	if err := validateAllocations(candidate.ActiveAllocations, candidate.HistoricalEventRange.LastEvent); err != nil {
		t.Fatalf("target Event172 allocation candidate is invalid: %v", err)
	}
	if err := validateNextUnallocatedEvent(candidate); err != nil {
		t.Fatalf("target Event172 next-event candidate is invalid: %v", err)
	}
	if candidate.SafetyBoundary.anyAuthorized() {
		t.Fatal("target Event172 registry candidate widened runtime authority")
	}
	if _, err := os.Stat(filepath.Join(root, filepath.FromSlash("scripts/check_public_privacy.py"))); err != nil {
		t.Fatalf("required future public-snapshot privacy checker is unavailable: %v", err)
	}

	receiptFile := filepath.Join(root, filepath.FromSlash(event172MutationCandidateReceiptPath))
	if _, err := os.Stat(receiptFile); err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return
		}
		t.Fatalf("stat optional Event172 mutation-candidate receipt: %v", err)
	}
	receipt := event172ReadObject(t, receiptFile)
	if event172String(t, receipt, "schema_version") != "modops.event172-authorization-request-allocation-mutation-candidate-v1-validation-receipt.v1" || event172String(t, receipt, "scope") != event172String(t, contract, "scope") || !event172Bool(t, receipt, "development_only") || !event172Bool(t, receipt, "planning_only") || event172Bool(t, receipt, "production_scope_included") || event172String(t, receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !event172Bool(t, receipt, "non_self_validating_receipt") || !event172Bool(t, receipt, "implementation_validation_completed_before_receipt_creation") || event172Bool(t, receipt, "receipt_commit_validates_itself") || !event172Bool(t, receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event172 mutation-candidate receipt identity or sequencing drifted")
	}
	implementationHead := event172String(t, receipt, "implementation_validation_head")
	routingHead := event172String(t, receipt, "routing_base_head")
	if !event172MutationCandidateSHA40.MatchString(implementationHead) || !event172MutationCandidateSHA40.MatchString(routingHead) {
		t.Fatal("Event172 mutation-candidate receipt Git identity is invalid")
	}
	event172AssertBoundaryClosed(t, event172Object(t, receipt, "public_release_boundary"), event172Object(t, receipt, "safety_boundary"))
	event172AssertReceiptBinding(t, event172Object(t, receipt, "receipt_binding"))
	lanes := event172Object(t, receipt, "validation_lanes")
	for _, lane := range []string{"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event172_execution_plan_receipt_continuity", "event172_registry_unchanged", "event172_target_registry_candidate_semantics", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if event172String(t, lanes, lane) != "PASS" {
			t.Fatalf("Event172 mutation-candidate receipt lane %s is not PASS", lane)
		}
	}
	if event172String(t, lanes, "windows_race") != "DEFERRED_NO_GCC" || event172Bool(t, lanes, "windows_race_tests_executed") || event172Bool(t, lanes, "windows_race_pass_claimed") {
		t.Fatal("Event172 mutation-candidate Windows race evidence is untruthful")
	}
	receiptBindings := event172Object(t, receipt, "bound_files")
	if _, selfBound := receiptBindings[event172MutationCandidateReceiptPath]; selfBound {
		t.Fatal("Event172 mutation-candidate receipt must not bind itself")
	}
	for path := range receiptBindings {
		blob := event172String(t, event172Object(t, receiptBindings, path), "git_blob_sha")
		if !event172MutationCandidateSHA40.MatchString(blob) || gitOutput(t, root, "rev-parse", implementationHead+":"+path) != blob {
			t.Fatalf("Event172 mutation-candidate receipt bound blob drifted: %s", path)
		}
	}
	introductions := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", event172MutationCandidateReceiptPath))
	if len(introductions) != 1 {
		t.Fatalf("Event172 mutation-candidate receipt introductions: %v", introductions)
	}
	receiptCommit := introductions[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[1] != implementationHead {
		t.Fatal("Event172 mutation-candidate receipt parent drifted")
	}
	implementationParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", implementationHead))
	if len(implementationParents) != 2 || implementationParents[1] != routingHead {
		t.Fatal("Event172 mutation-candidate implementation topology drifted")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementationHead, receiptCommit)); len(delta) != 1 || delta[0] != event172MutationCandidateReceiptPath {
		t.Fatalf("Event172 mutation-candidate receipt is not receipt-only: %v", delta)
	}
	if gitOutput(t, root, "rev-parse", receiptCommit+":"+event172MutationCandidateReceiptPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event172MutationCandidateReceiptPath) {
		t.Fatal("Event172 mutation-candidate receipt bytes changed after introduction")
	}
}

func event172ReadObject(t *testing.T, path string) map[string]any {
	t.Helper()
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read %s: %v", path, err)
	}
	if err := rejectDuplicateJSONKeys(raw); err != nil {
		t.Fatalf("noncanonical JSON in %s: %v", path, err)
	}
	var value map[string]any
	if err := json.Unmarshal(raw, &value); err != nil {
		t.Fatalf("decode %s: %v", path, err)
	}
	return value
}

func event172Object(t *testing.T, value map[string]any, key string) map[string]any {
	t.Helper()
	object, ok := value[key].(map[string]any)
	if !ok {
		t.Fatalf("%s is not an object", key)
	}
	return object
}

func event172String(t *testing.T, value map[string]any, key string) string {
	t.Helper()
	text, ok := value[key].(string)
	if !ok {
		t.Fatalf("%s is not a string", key)
	}
	return text
}

func event172Bool(t *testing.T, value map[string]any, key string) bool {
	t.Helper()
	flag, ok := value[key].(bool)
	if !ok {
		t.Fatalf("%s is not a bool", key)
	}
	return flag
}

func event172Int(t *testing.T, value map[string]any, key string) int {
	t.Helper()
	number, ok := value[key].(float64)
	if !ok || number != float64(int(number)) {
		t.Fatalf("%s is not an integer", key)
	}
	return int(number)
}

func event172AssertReceiptBinding(t *testing.T, binding map[string]any) {
	t.Helper()
	if event172String(t, binding, "receipt_path") != event172MutationCandidateReceiptPath || !event172Bool(t, binding, "receipt_may_not_bind_itself") || !event172Bool(t, binding, "implementation_evidence_is_bound_to_pre_receipt_head") || !event172Bool(t, binding, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event172 mutation-candidate receipt binding policy drifted")
	}
}

func event172AssertBoundaryClosed(t *testing.T, public map[string]any, safety map[string]any) {
	t.Helper()
	if event172Bool(t, public, "public_snapshot_authorized") || !event172Bool(t, public, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") || event172String(t, public, "required_privacy_check") != "scripts/check_public_privacy.py" || !event172Bool(t, public, "privacy_or_secret_finding_fails_closed") {
		t.Fatal("Event172 mutation-candidate public-release boundary drifted")
	}
	for _, key := range []string{"development_repository_identity_allowed_in_public_facing_output", "development_commit_identity_allowed_in_public_facing_output", "local_absolute_path_allowed_in_public_facing_output", "profile_name_allowed_in_public_facing_output", "os_account_name_allowed_in_public_facing_output", "installation_identity_allowed_in_public_facing_output", "workflow_job_check_artifact_identity_allowed_in_public_facing_output"} {
		if event172Bool(t, public, key) {
			t.Fatalf("public-facing private identity allowance widened: %s", key)
		}
	}
	for key, raw := range safety {
		flag, ok := raw.(bool)
		if !ok || flag {
			t.Fatalf("safety boundary widened or malformed: %s=%v", key, raw)
		}
	}
}
