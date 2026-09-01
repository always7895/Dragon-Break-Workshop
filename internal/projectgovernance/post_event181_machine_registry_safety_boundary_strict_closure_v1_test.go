package projectgovernance

import (
	"fmt"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	mrsbContract = "config/post-event181-machine-registry-safety-boundary-strict-closure-v1-contract.json"
	mrsbReceipt  = "config/post-event181-machine-registry-safety-boundary-strict-closure-v1-validation-receipt.json"
	mrsbWorkflow = ".github/workflows/pr-post-event181-machine-registry-safety-boundary-strict-closure-v1-self-hosted-validation.yml"
	mrsbTest     = "internal/projectgovernance/post_event181_machine_registry_safety_boundary_strict_closure_v1_test.go"
	mrsbPred     = "config/post-event181-windows-race-qualification-closure-sync-v1-validation-receipt.json"
	mrsbPredHead = "2e73bba09de0fe1949ffb3a5bc59d895429a868b"
	mrsbPredHash = "7A7367A5622FFB518CA1029EC68AD6D5B27E25C8DEF96D97E93E940A576A141B"
)

var mrsbImplementationPaths = []string{
	mrsbContract,
	"config/project-event-registry.json",
	"docs/PROJECT_GOVERNANCE.md",
	"internal/projectgovernance/event_registry_test.go",
	mrsbTest,
}

var mrsbBoundPaths = []string{
	mrsbWorkflow,
	"config/project-event-registry.json",
	"docs/PROJECT_GOVERNANCE.md",
	"internal/projectgovernance/event_registry_test.go",
	mrsbTest,
}

var mrsbContractKeys = strings.Fields("schema_version scope status development_only planning_only consumes_event_identity canonical_gap_register_issue canonical_evidence_comment_id canonical_evidence_comment_body_sha256 predecessor_receipt_head predecessor_receipt_path predecessor_receipt_sha256 workflow_path governance_test_path machine_registry_path governance_document_path registry_test_path implementation_paths bound_file_sha256 duplicate_key_rejection_required strict_unknown_field_rejection_required missing_field_rejection_required exact_contract_top_level_fields_required exact_receipt_top_level_fields_required exact_validation_lanes_required exact_registry_top_level_fields_required exact_registry_nested_fields_required exact_safety_boundary_required machine_registry_document_safety_mirror_required historical_receipt_immutability_required full_repository_regression_required go_mod_verify_required go_vet_required utf8_secret_scan_required utf16_secret_scan_required windows_race_required reproducible_windows_runtime_identity_required read_only_hardware_validation_required self_hosted_codeql_sarif_required receipt_only_child_required receipt_head_revalidation_required operational_capacity_consumption_authorized game_or_mo2_access_authorized execution_authority_granted capture_authority_granted mutation_authority_granted event182_authorized production_merge_authorized public_release_authorized source_promotion_authorized public_release_boundary safety_boundary")

var mrsbReceiptKeys = strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_sha256 non_self_validating_receipt implementation_validation_completed_before_receipt_creation receipt_commit_validates_itself receipt_containing_head_requires_independent_revalidation implementation_validation_head implementation_validation_run implementation_file_sha256 validation_lanes operational_capacity_consumption_authorized game_or_mo2_access_authorized execution_authority_granted capture_authority_granted mutation_authority_granted event182_authorized production_merge_authorized public_release_authorized source_promotion_authorized public_release_boundary safety_boundary")

var mrsbLaneKeys = strings.Fields("canonical_formatting clean_tree codeql_sarif duplicate_key_rejection event182_authorized exact_contract_top_level_fields exact_head_checkout exact_receipt_top_level_fields exact_registry_nested_fields exact_registry_safety_boundary exact_registry_top_level_fields exact_safety_boundary exact_validation_lanes full_repository_regression_without_receipt_test_skips game_or_mo2_access_authorized go_mod_verify go_vet historical_receipt_immutability implementation_first machine_registry_document_safety_mirror missing_field_rejection operational_capacity_consumption_authorized predecessor_receipt_continuity production_merge_authorized public_release_authorized read_only_hardware_validation receipt_only_child reproducible_windows_runtime_identity runtime_execution_capture_or_mutation_authority_granted scheme_b_isolation source_promotion_authorized strict_unknown_field_rejection utf16_secret_scan utf8_secret_scan windows_race zero_step_or_startup_failure_not_pass")

func TestPostEvent181MachineRegistrySafetyBoundaryStrictClosureV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := mrsbTopology(t, root)

	contract, err := strictRepairObject(event176GitFileBytes(t, root, bindingRef, mrsbContract), mrsbContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-machine-registry-safety-boundary-strict-closure-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_MACHINE_REGISTRY_SAFETY_BOUNDARY_STRICT_CLOSURE_V1" ||
		strictRepairString(contract, "status") != "LOCAL_CANDIDATE_REQUIRED_JOBS_PENDING" ||
		!strictRepairBool(contract, "development_only") || strictRepairBool(contract, "planning_only") ||
		strictRepairBool(contract, "consumes_event_identity") || strictRepairNumber(contract, "canonical_gap_register_issue") != "120" ||
		strictRepairNumber(contract, "canonical_evidence_comment_id") != "5492756682" ||
		strictRepairString(contract, "canonical_evidence_comment_body_sha256") != "67D8EBA0E6363A33CF745DC4F379EB436943BBF913BF85F0D02D823983B0A725" {
		t.Fatal("machine-registry safety closure identity or evidence drifted")
	}
	for _, key := range []string{
		"duplicate_key_rejection_required", "strict_unknown_field_rejection_required", "missing_field_rejection_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required", "exact_registry_top_level_fields_required",
		"exact_registry_nested_fields_required", "exact_safety_boundary_required",
		"machine_registry_document_safety_mirror_required", "historical_receipt_immutability_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required",
		"utf8_secret_scan_required", "utf16_secret_scan_required", "windows_race_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("machine-registry safety closure control disabled: %s", key)
		}
	}
	mrsbRequireNoAuthority(t, contract)
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))

	if strictRepairString(contract, "predecessor_receipt_head") != mrsbPredHead ||
		strictRepairString(contract, "predecessor_receipt_path") != mrsbPred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != mrsbPredHash ||
		strictRepairString(contract, "workflow_path") != mrsbWorkflow ||
		strictRepairString(contract, "governance_test_path") != mrsbTest ||
		strictRepairString(contract, "machine_registry_path") != registryPath ||
		strictRepairString(contract, "governance_document_path") != governanceDocPath ||
		strictRepairString(contract, "registry_test_path") != registryTestPath {
		t.Fatal("machine-registry safety closure path or predecessor binding drifted")
	}
	if windowsRaceV3SHA256(event176CapabilityReadFile(t, root, mrsbPred)) != mrsbPredHash {
		t.Fatal("machine-registry safety closure predecessor receipt bytes drifted")
	}
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, mrsbImplementationPaths) {
		t.Fatalf("machine-registry safety closure implementation paths = %v", got)
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	if err := strictRepairExactKeys(bound, mrsbBoundPaths); err != nil {
		t.Fatal(err)
	}
	for _, path := range mrsbBoundPaths {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || windowsRaceV3SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("machine-registry safety closure binding drifted: %s", path)
		}
	}

	registryRaw := event176GitFileBytes(t, root, bindingRef, registryPath)
	registry := mrsbStrictRegistry(t, registryRaw)
	safety := strictRepairMap(registry, "safety_boundary")
	for _, key := range registrySafetyBoundaryKeys {
		if strictRepairBool(safety, key) {
			t.Fatalf("machine registry widened authority: %s", key)
		}
	}
	mrsbRequireSafetyMirror(t, string(event176GitFileBytes(t, root, bindingRef, governanceDocPath)), safety)

	if receiptHead == "" {
		return
	}
	receipt, err := strictRepairObject(event176GitFileBytes(t, root, receiptHead, mrsbReceipt), mrsbReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-machine-registry-safety-boundary-strict-closure-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || strictRepairBool(receipt, "consumes_event_identity") ||
		strictRepairString(receipt, "predecessor_receipt_head") != mrsbPredHead ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != mrsbPredHash ||
		!strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "implementation_validation_head") != bindingRef {
		t.Fatal("machine-registry safety closure receipt identity or chronology drifted")
	}
	mrsbRequireNoAuthority(t, receipt)
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))

	run := strictRepairMap(receipt, "implementation_validation_run")
	if err := strictRepairExactKeys(run, []string{"all_required_jobs", "codeql_self_hosted_job_id", "exact_head_quality_job_id", "pull_request_number", "reproducible_windows_and_hardware_job_id", "workflow_run_id"}); err != nil {
		t.Fatal(err)
	}
	if strictRepairString(run, "all_required_jobs") != "PASS" {
		t.Fatal("machine-registry safety closure implementation jobs are not PASS")
	}
	for _, key := range []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id"} {
		if strictRepairNumber(run, key) == "0" {
			t.Fatalf("machine-registry safety closure run identity absent: %s", key)
		}
	}
	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, mrsbImplementationPaths); err != nil {
		t.Fatal(err)
	}
	for _, path := range mrsbImplementationPaths {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || windowsRaceV3SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("machine-registry safety closure implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, mrsbLaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range mrsbLaneKeys {
		switch key {
		case "event182_authorized", "game_or_mo2_access_authorized", "operational_capacity_consumption_authorized",
			"production_merge_authorized", "public_release_authorized",
			"runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized":
			if strictRepairBool(lanes, key) {
				t.Fatalf("machine-registry safety closure receipt lane widened: %s", key)
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("machine-registry safety closure receipt lane %s is not PASS", key)
			}
		}
	}
}

func TestPostEvent181MachineRegistrySafetyBoundaryStrictClosureV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	contractRaw := event176CapabilityReadFile(t, root, mrsbContract)
	for label, malformed := range map[string][]byte{
		"contract duplicate key": []byte(strings.Replace(string(contractRaw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1)),
		"contract unknown field": []byte(strings.Replace(string(contractRaw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
	} {
		if _, err := strictRepairObject(malformed, mrsbContractKeys); err == nil {
			t.Fatalf("%s was accepted", label)
		}
	}

	registryRaw := event176CapabilityReadFile(t, root, registryPath)
	malformedRegistry := map[string][]byte{
		"registry duplicate nested key": []byte(strings.Replace(string(registryRaw), `"operational_capacity_consumption_authorized": false,`, `"operational_capacity_consumption_authorized": false,"operational_capacity_consumption_authorized": false,`, 1)),
		"registry unknown nested field": []byte(strings.Replace(string(registryRaw), `"operational_capacity_consumption_authorized": false,`, `"unknown_authority": false,"operational_capacity_consumption_authorized": false,`, 1)),
		"registry missing nested field": []byte(strings.Replace(string(registryRaw), `    "operational_capacity_consumption_authorized": false,`+"\n", "", 1)),
	}
	for label, malformed := range malformedRegistry {
		if mrsbRegistryAccepted(malformed) {
			t.Fatalf("%s was accepted", label)
		}
	}
}

func mrsbStrictRegistry(t *testing.T, raw []byte) map[string]any {
	t.Helper()
	registry, err := strictRepairObject(raw, registryTopLevelKeys)
	if err != nil {
		t.Fatal(err)
	}
	if !mrsbRegistryNestedKeysValid(registry) {
		t.Fatal("machine registry nested exact key sets drifted")
	}
	return registry
}

func mrsbRegistryAccepted(raw []byte) bool {
	registry, err := strictRepairObject(raw, registryTopLevelKeys)
	return err == nil && mrsbRegistryNestedKeysValid(registry)
}

func mrsbRegistryNestedKeysValid(registry map[string]any) bool {
	for key, expected := range map[string][]string{
		"historical_event_range": {"first_event", "last_event", "reallocation_prohibited"},
		"allocation_policy":      {"draft_unmerged_validation_required", "exact_predecessor_receipt_required", "non_overlapping_ranges_required", "preallocation_without_approved_scope_prohibited", "receipt_head_independent_revalidation_required"},
		"canonical_roadmaps":     {"gap_register_issue", "runtime_tooling_event_numbers_allocated", "runtime_tooling_issue"},
		"safety_boundary":        registrySafetyBoundaryKeys,
	} {
		value, ok := registry[key].(map[string]any)
		if !ok || strictRepairExactKeys(value, expected) != nil {
			return false
		}
	}
	allocations, ok := registry["active_allocations"].([]any)
	if !ok || len(allocations) != 9 {
		return false
	}
	for _, value := range allocations {
		allocation, ok := value.(map[string]any)
		if !ok || strictRepairExactKeys(allocation, []string{"first_event", "last_event", "track_id"}) != nil {
			return false
		}
	}
	return true
}

func mrsbRequireSafetyMirror(t *testing.T, doc string, safety map[string]any) {
	t.Helper()
	var mirror strings.Builder
	mirror.WriteString("<!-- BEGIN MACHINE-READABLE SAFETY BOUNDARY MIRROR -->\n")
	for _, key := range registrySafetyBoundaryKeys {
		fmt.Fprintf(&mirror, "safety_boundary=%s:%t\n", key, strictRepairBool(safety, key))
	}
	mirror.WriteString("<!-- END MACHINE-READABLE SAFETY BOUNDARY MIRROR -->")
	if strings.Count(strings.ReplaceAll(doc, "\r\n", "\n"), mirror.String()) != 1 {
		t.Fatal("PROJECT_GOVERNANCE safety mirror does not exactly match machine registry")
	}
}

func mrsbRequireNoAuthority(t *testing.T, object map[string]any) {
	t.Helper()
	for _, key := range []string{
		"consumes_event_identity", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(object, key) {
			t.Fatalf("machine-registry safety closure widened authority: %s", key)
		}
	}
}

func mrsbTopology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	if windowsRaceV3SHA256(event176CapabilityReadFile(t, root, mrsbPred)) != mrsbPredHash {
		t.Fatal("machine-registry safety closure predecessor receipt bytes drifted")
	}
	predParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", mrsbPredHead))
	if len(predParents) != 2 {
		t.Fatal("machine-registry safety closure predecessor is not single-parent")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predParents[1], mrsbPredHead)); len(delta) != 1 || delta[0] != mrsbPred {
		t.Fatal("machine-registry safety closure predecessor is not receipt-only")
	}

	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", mrsbWorkflow))
	if len(workflowTouch) != 1 {
		t.Fatalf("machine-registry safety closure workflow introduction count = %d, want 1", len(workflowTouch))
	}
	routing = workflowTouch[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != mrsbPredHead {
		t.Fatal("machine-registry safety closure routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", mrsbPredHead, routing)); len(delta) != 1 || delta[0] != mrsbWorkflow {
		t.Fatal("machine-registry safety closure routing is not workflow-only")
	}

	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", mrsbReceipt))
	if len(receiptTouch) > 1 {
		t.Fatal("machine-registry safety closure receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouch) == 1 {
		receiptHead = receiptTouch[0]
		receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(receiptParents) != 2 {
			t.Fatal("machine-registry safety closure receipt must have exactly one parent")
		}
		bindingRef = receiptParents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != mrsbReceipt {
			t.Fatal("machine-registry safety closure receipt is not receipt-only")
		}
	}

	implParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(implParents) != 2 || implParents[1] != routing {
		t.Fatal("machine-registry safety closure implementation is not one direct routing child")
	}
	implDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(implDelta)
	want := append([]string(nil), mrsbImplementationPaths...)
	sort.Strings(want)
	if !reflect.DeepEqual(implDelta, want) {
		t.Fatalf("machine-registry safety closure implementation delta = %v, want %v", implDelta, want)
	}
	return routing, bindingRef, receiptHead
}
