package projectgovernance

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	event172AllocationGovernanceV3ContractPath = "config/event172-allocation-governance-v3-contract.json"
	event172AllocationGovernanceV3ReceiptPath  = "config/event172-allocation-governance-v3-validation-receipt.json"
	event172AllocationGovernanceV3WorkflowPath = ".github/workflows/pr-event172-authorization-request-allocation-governance-v4-self-hosted-validation.yml"
	event172AllocationGovernanceV3TestPath     = "internal/projectgovernance/event172_allocation_governance_v3_test.go"
	event172LegacyPreflightTestPath            = "internal/projectgovernance/event172_allocation_mutation_execution_preflight_v1_test.go"
	event172PreflightHardeningReceiptPath      = "config/event172-allocation-preflight-registry-binding-descendant-hardening-v1-validation-receipt.json"
	event171FunctionalDecisionReceiptPath      = "config/event171-runtime-operational-execution-policy-decision-validation-receipt.json"
)

func TestEvent172AuthorizationRequestAllocationGovernanceV3ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := repositoryRoot(t)
	contract := event172V3ReadObject(t, filepath.Join(root, filepath.FromSlash(event172AllocationGovernanceV3ContractPath)))
	event172V3RequireKeys(t, contract, []string{
		"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "production_scope_included",
		"track_id", "first_event", "last_event", "latest_independently_validated_event", "historical_last_event", "next_unallocated_event",
		"canonical_event171_receipt_sha", "canonical_event171_receipt_path", "canonical_event171_receipt_blob_sha",
		"exact_predecessor_head", "exact_predecessor_receipt_path", "exact_predecessor_receipt_blob_sha", "routing_base_head",
		"workflow_path", "workflow_git_blob_sha", "registry_path", "governance_document_path", "registry_test_path", "legacy_preflight_test_path", "allocation_test_path",
		"machine_allocation_mutation_performed", "request_only_scope", "historical_preflight_assertion_bound_to_validated_state",
		"fresh_external_runtime_use_authorization_still_required", "independent_runtime_use_authorization_review_still_required",
		"separate_authorization_admission_gate_still_required", "separate_runtime_operational_execution_gate_still_required",
		"strict_unknown_field_rejection_required", "duplicate_key_rejection_required", "canonical_input_order_required", "contiguous_ranges_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required", "self_hosted_codeql_sarif_required",
		"non_self_validating_receipt_required_after_implementation_validation", "windows_race_without_gcc", "bound_files", "receipt_binding",
		"public_release_boundary", "safety_boundary",
	})

	const (
		scope = "DEVELOPMENT_ONLY_EVENT172_AUTHORIZATION_REQUEST_ALLOCATION_GOVERNANCE_V3"
		track = "event172-runtime-operational-execution-fresh-runtime-use-authorization-request"
	)
	if event172V3String(t, contract, "schema_version") != "modops.event172-allocation-governance-v3-contract.v1" || event172V3Int(t, contract, "event") != 172 || event172V3Int(t, contract, "parent_event") != 171 || event172V3String(t, contract, "scope") != scope || !event172V3Bool(t, contract, "development_only") || !event172V3Bool(t, contract, "planning_only") || event172V3Bool(t, contract, "production_scope_included") {
		t.Fatal("Event172 allocation governance v3 identity or authority boundary drifted")
	}
	if event172V3String(t, contract, "track_id") != track || event172V3Int(t, contract, "first_event") != 172 || event172V3Int(t, contract, "last_event") != 172 || event172V3Int(t, contract, "latest_independently_validated_event") != 171 || event172V3Int(t, contract, "historical_last_event") != 171 || event172V3Int(t, contract, "next_unallocated_event") != 173 || !event172V3Bool(t, contract, "machine_allocation_mutation_performed") || !event172V3Bool(t, contract, "request_only_scope") || !event172V3Bool(t, contract, "historical_preflight_assertion_bound_to_validated_state") {
		t.Fatal("Event172 allocation governance v3 machine allocation semantics drifted")
	}
	for _, field := range []string{"fresh_external_runtime_use_authorization_still_required", "independent_runtime_use_authorization_review_still_required", "separate_authorization_admission_gate_still_required", "separate_runtime_operational_execution_gate_still_required", "strict_unknown_field_rejection_required", "duplicate_key_rejection_required", "canonical_input_order_required", "contiguous_ranges_required", "full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required", "reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required", "self_hosted_codeql_sarif_required", "non_self_validating_receipt_required_after_implementation_validation"} {
		if !event172V3Bool(t, contract, field) {
			t.Fatalf("Event172 allocation governance v3 required field is false: %s", field)
		}
	}
	if event172V3String(t, contract, "canonical_event171_receipt_sha") != "65066604ef0cac2158725367277b221591c084f7" || event172V3String(t, contract, "canonical_event171_receipt_path") != event171FunctionalDecisionReceiptPath || event172V3String(t, contract, "canonical_event171_receipt_blob_sha") != "7820a60d93ef8cdbc8b5b3fe70f37678bd3a611d" {
		t.Fatal("Event172 allocation governance v3 canonical Event171 binding drifted")
	}
	if event172V3String(t, contract, "exact_predecessor_head") != "fcf316bb69c9b395a207e0fa9d3ea6d2b7233905" || event172V3String(t, contract, "exact_predecessor_receipt_path") != event172PreflightHardeningReceiptPath || event172V3String(t, contract, "exact_predecessor_receipt_blob_sha") != "1c15831043ebfb665b712a47d1e567b8a4d16afe" || event172V3String(t, contract, "routing_base_head") != "63faa95f7478d12eafe1cad67e7187aba9b11bae" {
		t.Fatal("Event172 allocation governance v3 exact predecessor binding drifted")
	}
	if event172V3String(t, contract, "workflow_path") != event172AllocationGovernanceV3WorkflowPath || event172V3String(t, contract, "workflow_git_blob_sha") != "73b282c84b3c9ec9e4e29dcc3011ee04f0596353" || event172V3String(t, contract, "registry_path") != registryPath || event172V3String(t, contract, "governance_document_path") != governanceDocPath || event172V3String(t, contract, "registry_test_path") != registryTestPath || event172V3String(t, contract, "legacy_preflight_test_path") != event172LegacyPreflightTestPath || event172V3String(t, contract, "allocation_test_path") != event172AllocationGovernanceV3TestPath {
		t.Fatal("Event172 allocation governance v3 path binding drifted")
	}

	race := event172V3Object(t, contract, "windows_race_without_gcc")
	event172V3RequireKeys(t, race, []string{"classification", "tests_executed", "pass_claimed"})
	if event172V3String(t, race, "classification") != "DEFERRED_NO_GCC" || event172V3Bool(t, race, "tests_executed") || event172V3Bool(t, race, "pass_claimed") {
		t.Fatal("Event172 allocation governance v3 Windows race evidence is untruthful")
	}
	event172V3RequireClosedPublicBoundary(t, event172V3Object(t, contract, "public_release_boundary"))
	event172V3RequireClosedSafetyBoundary(t, event172V3Object(t, contract, "safety_boundary"))
	bindingPolicy := event172V3Object(t, contract, "receipt_binding")
	event172V3RequireKeys(t, bindingPolicy, []string{"receipt_path", "receipt_may_not_bind_itself", "implementation_evidence_is_bound_to_pre_receipt_head", "independent_receipt_head_revalidation_required"})
	if event172V3String(t, bindingPolicy, "receipt_path") != event172AllocationGovernanceV3ReceiptPath || !event172V3Bool(t, bindingPolicy, "receipt_may_not_bind_itself") || !event172V3Bool(t, bindingPolicy, "implementation_evidence_is_bound_to_pre_receipt_head") || !event172V3Bool(t, bindingPolicy, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event172 allocation governance v3 receipt binding policy drifted")
	}

	contractBindings := event172V3Object(t, contract, "bound_files")
	expectedContractBindings := []string{
		event172AllocationGovernanceV3WorkflowPath,
		registryPath,
		governanceDocPath,
		registryTestPath,
		event172LegacyPreflightTestPath,
		"internal/projectgovernance/event172_allocation_mutation_candidate_receipt_descendant_hardening_v1_test.go",
		"internal/projectgovernance/event172_allocation_readiness_v1_test.go",
		"internal/projectgovernance/event172_authorization_request_allocation_execution_plan_v1_test.go",
		"internal/projectgovernance/event172_authorization_request_allocation_mutation_candidate_v1_test.go",
		"internal/projectgovernance/event172_authorization_request_allocation_proposal_v1_test.go",
		event172AllocationGovernanceV3TestPath,
		event171FunctionalDecisionReceiptPath,
		event172PreflightHardeningReceiptPath,
	}
	event172V3RequireKeys(t, contractBindings, expectedContractBindings)

	receiptFile := filepath.Join(root, filepath.FromSlash(event172AllocationGovernanceV3ReceiptPath))
	receipt, err := event172V3ReadOptionalObject(receiptFile)
	if err != nil {
		if !errors.Is(err, os.ErrNotExist) {
			t.Fatal(err)
		}
		var registry projectEventRegistry
		strictJSONFile(t, filepath.Join(root, filepath.FromSlash(registryPath)), &registry)
		event172V3RequireRegistryState(t, registry, contract, track)
		for _, path := range expectedContractBindings {
			if event172V3BlobSHA(t, contractBindings, path) != gitOutput(t, root, "rev-parse", "HEAD:"+path) {
				t.Fatalf("Event172 allocation governance v3 implementation binding mismatch: %s", path)
			}
		}
		return
	}

	event172V3RequireKeys(t, receipt, []string{"schema_version", "event", "parent_event", "scope", "development_only", "planning_only", "production_scope_included", "status", "non_self_validating_receipt", "implementation_validation_completed_before_receipt_creation", "receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation", "implementation_validation_head", "routing_base_head", "track_id", "first_event", "last_event", "next_unallocated_event", "canonical_event171_receipt_sha", "exact_predecessor_head", "implementation_validation_run", "validation_lanes", "bound_files", "receipt_binding", "public_release_boundary", "safety_boundary"})
	if event172V3String(t, receipt, "schema_version") != "modops.event172-allocation-governance-v3-validation-receipt.v1" || event172V3Int(t, receipt, "event") != 172 || event172V3Int(t, receipt, "parent_event") != 171 || event172V3String(t, receipt, "scope") != scope || !event172V3Bool(t, receipt, "development_only") || !event172V3Bool(t, receipt, "planning_only") || event172V3Bool(t, receipt, "production_scope_included") || event172V3String(t, receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !event172V3Bool(t, receipt, "non_self_validating_receipt") || !event172V3Bool(t, receipt, "implementation_validation_completed_before_receipt_creation") || event172V3Bool(t, receipt, "receipt_commit_validates_itself") || !event172V3Bool(t, receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event172 allocation governance v3 receipt sequencing drifted")
	}
	implementationHead := event172V3String(t, receipt, "implementation_validation_head")
	if !lowercaseGitSHA.MatchString(implementationHead) || event172V3String(t, receipt, "routing_base_head") != event172V3String(t, contract, "routing_base_head") || event172V3String(t, receipt, "track_id") != track || event172V3Int(t, receipt, "first_event") != 172 || event172V3Int(t, receipt, "last_event") != 172 || event172V3Int(t, receipt, "next_unallocated_event") != 173 || event172V3String(t, receipt, "canonical_event171_receipt_sha") != event172V3String(t, contract, "canonical_event171_receipt_sha") || event172V3String(t, receipt, "exact_predecessor_head") != event172V3String(t, contract, "exact_predecessor_head") {
		t.Fatal("Event172 allocation governance v3 receipt immutable evidence drifted")
	}
	registryRaw := []byte(gitOutput(t, root, "show", implementationHead+":"+registryPath))
	if err := rejectDuplicateJSONKeys(registryRaw); err != nil {
		t.Fatal(err)
	}
	var registry projectEventRegistry
	if err := json.Unmarshal(registryRaw, &registry); err != nil {
		t.Fatal(err)
	}
	event172V3RequireRegistryState(t, registry, contract, track)

	run := event172V3Object(t, receipt, "implementation_validation_run")
	event172V3RequireKeys(t, run, []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id", "all_required_jobs"})
	for _, field := range []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id"} {
		if event172V3Int64(t, run, field) <= 0 {
			t.Fatalf("Event172 allocation governance v3 receipt run field is invalid: %s", field)
		}
	}
	if event172V3String(t, run, "all_required_jobs") != "PASS" {
		t.Fatal("Event172 allocation governance v3 implementation validation was not complete")
	}
	lanes := event172V3Object(t, receipt, "validation_lanes")
	for _, lane := range []string{"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event172_machine_allocation_semantics", "event172_predecessor_receipt_continuity", "event172_historical_preflight_binding", "event172_public_release_boundary", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if event172V3String(t, lanes, lane) != "PASS" {
			t.Fatalf("Event172 allocation governance v3 receipt lane is not PASS: %s", lane)
		}
	}
	if event172V3String(t, lanes, "windows_race") != "DEFERRED_NO_GCC" || event172V3Bool(t, lanes, "windows_race_tests_executed") || event172V3Bool(t, lanes, "windows_race_pass_claimed") {
		t.Fatal("Event172 allocation governance v3 receipt Windows race evidence is untruthful")
	}
	event172V3RequireClosedPublicBoundary(t, event172V3Object(t, receipt, "public_release_boundary"))
	event172V3RequireClosedSafetyBoundary(t, event172V3Object(t, receipt, "safety_boundary"))

	receiptCommit := event172V3UniqueIntroduction(t, root, event172AllocationGovernanceV3ReceiptPath)
	fields := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(fields) != 2 || fields[1] != implementationHead {
		t.Fatal("Event172 allocation governance v3 receipt parent is not implementation head")
	}
	if changed := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementationHead, receiptCommit)); len(changed) != 1 || changed[0] != event172AllocationGovernanceV3ReceiptPath {
		t.Fatal("Event172 allocation governance v3 receipt commit is not receipt-only")
	}
	gitOutput(t, root, "merge-base", "--is-ancestor", event172V3String(t, receipt, "exact_predecessor_head"), implementationHead)
	gitOutput(t, root, "merge-base", "--is-ancestor", implementationHead, receiptCommit)
	gitOutput(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")
	if gitOutput(t, root, "rev-parse", receiptCommit+":"+event172AllocationGovernanceV3ReceiptPath) != gitOutput(t, root, "rev-parse", "HEAD:"+event172AllocationGovernanceV3ReceiptPath) {
		t.Fatal("Event172 allocation governance v3 receipt bytes changed after introduction")
	}

	receiptBindings := event172V3Object(t, receipt, "bound_files")
	expectedReceiptBindings := append(append([]string{}, expectedContractBindings...), event172AllocationGovernanceV3ContractPath)
	event172V3RequireKeys(t, receiptBindings, expectedReceiptBindings)
	for _, path := range expectedContractBindings {
		actual := gitOutput(t, root, "rev-parse", implementationHead+":"+path)
		if event172V3BlobSHA(t, contractBindings, path) != actual || event172V3BlobSHA(t, receiptBindings, path) != actual {
			t.Fatalf("Event172 allocation governance v3 historical binding mismatch: %s", path)
		}
	}
	if event172V3BlobSHA(t, receiptBindings, event172AllocationGovernanceV3ContractPath) != gitOutput(t, root, "rev-parse", implementationHead+":"+event172AllocationGovernanceV3ContractPath) {
		t.Fatal("Event172 allocation governance v3 receipt contract binding mismatch")
	}
}

func event172V3RequireRegistryState(t *testing.T, registry projectEventRegistry, contract map[string]any, track string) {
	t.Helper()
	if registry.LatestValidatedEvent != 171 || registry.LatestValidatedReceiptSHA != event172V3String(t, contract, "canonical_event171_receipt_sha") || registry.HistoricalEventRange.FirstEvent != 1 || registry.HistoricalEventRange.LastEvent != 171 || !registry.HistoricalEventRange.ReallocationProhibited || len(registry.ActiveAllocations) != 1 || registry.ActiveAllocations[0].TrackID != track || registry.ActiveAllocations[0].FirstEvent != 172 || registry.ActiveAllocations[0].LastEvent != 172 || registry.NextUnallocatedEvent != 173 || registry.SafetyBoundary.anyAuthorized() {
		t.Fatal("Event172 allocation governance v3 canonical registry mutation is not exact")
	}
}

func event172V3ReadObject(t *testing.T, path string) map[string]any {
	t.Helper()
	object, err := event172V3ReadOptionalObject(path)
	if err != nil {
		t.Fatal(err)
	}
	return object
}

func event172V3ReadOptionalObject(path string) (map[string]any, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	if err := rejectDuplicateJSONKeys(raw); err != nil {
		return nil, err
	}
	var object map[string]any
	if err := json.Unmarshal(raw, &object); err != nil {
		return nil, err
	}
	return object, nil
}

func event172V3RequireKeys(t *testing.T, object map[string]any, expected []string) {
	t.Helper()
	actual := make([]string, 0, len(object))
	for key := range object {
		actual = append(actual, key)
	}
	sort.Strings(actual)
	expectedCopy := append([]string{}, expected...)
	sort.Strings(expectedCopy)
	if !reflect.DeepEqual(actual, expectedCopy) {
		t.Fatalf("unexpected JSON keys: got %v want %v", actual, expectedCopy)
	}
}

func event172V3Object(t *testing.T, object map[string]any, key string) map[string]any {
	t.Helper()
	value, ok := object[key].(map[string]any)
	if !ok {
		t.Fatalf("%s is not an object", key)
	}
	return value
}

func event172V3String(t *testing.T, object map[string]any, key string) string {
	t.Helper()
	value, ok := object[key].(string)
	if !ok {
		t.Fatalf("%s is not a string", key)
	}
	return value
}

func event172V3Bool(t *testing.T, object map[string]any, key string) bool {
	t.Helper()
	value, ok := object[key].(bool)
	if !ok {
		t.Fatalf("%s is not a bool", key)
	}
	return value
}

func event172V3Int(t *testing.T, object map[string]any, key string) int {
	t.Helper()
	value, ok := object[key].(float64)
	if !ok || value != float64(int(value)) {
		t.Fatalf("%s is not an integer", key)
	}
	return int(value)
}

func event172V3Int64(t *testing.T, object map[string]any, key string) int64 {
	t.Helper()
	value, ok := object[key].(float64)
	if !ok || value != float64(int64(value)) {
		t.Fatalf("%s is not an integer", key)
	}
	return int64(value)
}

func event172V3BlobSHA(t *testing.T, bindings map[string]any, path string) string {
	t.Helper()
	entry := event172V3Object(t, bindings, path)
	event172V3RequireKeys(t, entry, []string{"git_blob_sha"})
	sha := event172V3String(t, entry, "git_blob_sha")
	if !lowercaseGitSHA.MatchString(sha) {
		t.Fatalf("invalid Git blob SHA for %s", path)
	}
	return sha
}

func event172V3RequireClosedPublicBoundary(t *testing.T, boundary map[string]any) {
	t.Helper()
	event172V3RequireKeys(t, boundary, []string{"public_snapshot_authorized", "clean_export_without_inherited_git_history_required_before_future_public_snapshot", "required_privacy_check", "privacy_or_secret_finding_fails_closed", "development_repository_identity_allowed_in_public_facing_output", "development_commit_identity_allowed_in_public_facing_output", "local_absolute_path_allowed_in_public_facing_output", "profile_name_allowed_in_public_facing_output", "os_account_name_allowed_in_public_facing_output", "installation_identity_allowed_in_public_facing_output", "workflow_job_check_artifact_identity_allowed_in_public_facing_output"})
	if event172V3Bool(t, boundary, "public_snapshot_authorized") || !event172V3Bool(t, boundary, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") || event172V3String(t, boundary, "required_privacy_check") != "scripts/check_public_privacy.py" || !event172V3Bool(t, boundary, "privacy_or_secret_finding_fails_closed") {
		t.Fatal("Event172 allocation governance v3 public-release fail-closed boundary drifted")
	}
	for _, field := range []string{"development_repository_identity_allowed_in_public_facing_output", "development_commit_identity_allowed_in_public_facing_output", "local_absolute_path_allowed_in_public_facing_output", "profile_name_allowed_in_public_facing_output", "os_account_name_allowed_in_public_facing_output", "installation_identity_allowed_in_public_facing_output", "workflow_job_check_artifact_identity_allowed_in_public_facing_output"} {
		if event172V3Bool(t, boundary, field) {
			t.Fatalf("Event172 allocation governance v3 public identity exposure enabled: %s", field)
		}
	}
}

func event172V3RequireClosedSafetyBoundary(t *testing.T, boundary map[string]any) {
	t.Helper()
	fields := []string{"source_promotion_authorized", "production_merge_authorized", "runtime_action_authorized", "runtime_operational_execution_authorized", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "filesystem_mutation_authorized", "installation_authorized", "mod_activation_authorized", "automatic_mod_deletion_authorized", "loot_or_load_order_apply_authorized", "formal_profile_write_authorized", "cloud_automatic_invocation_authorized", "public_release_authorized"}
	event172V3RequireKeys(t, boundary, fields)
	for _, field := range fields {
		if event172V3Bool(t, boundary, field) {
			t.Fatalf("Event172 allocation governance v3 safety authority widened: %s", field)
		}
	}
}

func event172V3UniqueIntroduction(t *testing.T, root, path string) string {
	t.Helper()
	commits := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", path))
	if len(commits) != 1 {
		t.Fatalf("expected one immutable introduction for %s: %v", path, commits)
	}
	return commits[0]
}
