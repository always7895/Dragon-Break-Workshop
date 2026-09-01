package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	windowsRaceV3Contract = "config/post-event181-windows-race-qualification-v3-contract.json"
	windowsRaceV3Receipt  = "config/post-event181-windows-race-qualification-v3-validation-receipt.json"
	windowsRaceV3Workflow = ".github/workflows/pr-post-event181-windows-race-qualification-v3-self-hosted-validation.yml"
	windowsRaceV3Test     = "internal/projectgovernance/post_event181_windows_race_qualification_v3_test.go"
	windowsRaceV3Pred     = "config/post-event181-codeql-action-pin-floor-v1-validation-receipt.json"
	windowsRaceV3PredHead = "e48e38659d0776424424aaad088f5b541b5d6b89"
	windowsRaceV3PredHash = "07F9458AB55D2C8FA7A705A453F65D5EE824EB9A1EAEDCD903AFBDFD7A584800"
)

var windowsRaceV3ImplementationPaths = []string{
	"AGENTS.md",
	windowsRaceV3Contract,
	"docs/PROJECT_GOVERNANCE.md",
	"internal/procctl/process_unix.go",
	"internal/procctl/process_windows.go",
	"internal/procctl/process_windows_test.go",
	"internal/procctl/run.go",
	windowsRaceV3Test,
}

var windowsRaceV3ContractKeys = []string{
	"bound_file_sha256", "canonical_candidate_comment_body_sha256", "canonical_candidate_comment_id",
	"canonical_gap_register_issue", "canonical_provisioning_comment_body_sha256", "canonical_provisioning_comment_id",
	"capture_authority_granted", "consumes_event_identity", "development_only", "duplicate_key_rejection_required",
	"event182_authorized", "exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
	"exact_safety_boundary_required", "exact_validation_lanes_required", "execution_authority_granted",
	"full_repository_regression_required", "game_or_mo2_access_authorized", "go_mod_verify_required",
	"go_vet_required", "governance_test_path", "implementation_paths", "mutation_authority_granted",
	"operational_capacity_consumption_authorized", "pid_reuse_repair", "planning_only",
	"predecessor_receipt_path", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary",
	"read_only_hardware_validation_required", "receipt_head_revalidation_required", "receipt_only_child_required",
	"reproducible_windows_runtime_identity_required", "safety_boundary", "schema_version", "scope",
	"self_hosted_codeql_sarif_required", "source_promotion_authorized", "status",
	"strict_unknown_field_rejection_required", "toolchain_attestation", "utf16_secret_scan_required",
	"utf8_secret_scan_required", "windows_race_local_ok_package_lines", "windows_race_local_package_result_lines",
	"windows_race_local_pass_claimed", "windows_race_required_jobs_pass_claimed",
	"windows_race_tests_executed_locally", "workflow_path",
}

var windowsRaceV3ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "implementation_validation_head",
	"implementation_validation_run", "mutation_authority_granted", "non_self_validating_receipt",
	"operational_capacity_consumption_authorized", "predecessor_receipt_head", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary",
	"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation",
	"safety_boundary", "schema_version", "scope", "source_promotion_authorized", "status",
	"validation_lanes", "windows_race_pass_claimed", "windows_race_tests_executed",
}

var windowsRaceV3LaneKeys = []string{
	"canonical_formatting", "clean_tree", "codeql_sarif", "diagnostic_failure_not_pass",
	"duplicate_key_rejection", "event182_authorized", "exact_contract_top_level_fields",
	"exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary",
	"exact_validation_lanes", "full_repository_regression_without_receipt_test_skips",
	"game_or_mo2_access_authorized", "go_mod_verify", "go_vet", "implementation_first",
	"legacy_3000_5000_scale_continuity", "operational_capacity_consumption_authorized",
	"pid_reuse_regression", "predecessor_receipt_continuity", "production_merge_authorized",
	"public_release_authorized", "read_only_hardware_validation", "receipt_only_child",
	"reproducible_windows_runtime_identity", "runtime_execution_capture_or_mutation_authority_granted",
	"scheme_b_isolation", "source_promotion_authorized", "strict_unknown_field_rejection",
	"toolchain_attestation", "utf16_secret_scan", "utf8_secret_scan", "windows_race",
	"windows_race_pass_claimed", "windows_race_tests_executed", "zero_step_or_startup_failure_not_pass",
}

func TestPostEvent181WindowsRaceQualificationV3ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := windowsRaceV3Topology(t, root)

	raw := event176GitFileBytes(t, root, bindingRef, windowsRaceV3Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, windowsRaceV3ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-windows-race-qualification-contract.v3" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_WINDOWS_RACE_QUALIFICATION_V3" ||
		strictRepairString(contract, "status") != "LOCAL_CANDIDATE_PASS_REQUIRED_JOBS_PENDING" ||
		!strictRepairBool(contract, "development_only") || strictRepairBool(contract, "planning_only") ||
		strictRepairBool(contract, "consumes_event_identity") ||
		strictRepairNumber(contract, "canonical_gap_register_issue") != "120" ||
		strictRepairNumber(contract, "canonical_provisioning_comment_id") != "5491310656" ||
		strictRepairString(contract, "canonical_provisioning_comment_body_sha256") != "7C637DAC62A7DE9E574089DB36BEC1C1084955CD2005B0460426BC36B563875D" ||
		strictRepairNumber(contract, "canonical_candidate_comment_id") != "5491455231" ||
		strictRepairString(contract, "canonical_candidate_comment_body_sha256") != "96F7901D621753CA3A21D1D13CD38448C6DD883371F100C1B7DF5E4134A93BE1" ||
		!strictRepairBool(contract, "windows_race_tests_executed_locally") ||
		!strictRepairBool(contract, "windows_race_local_pass_claimed") ||
		strictRepairBool(contract, "windows_race_required_jobs_pass_claimed") ||
		strictRepairNumber(contract, "windows_race_local_package_result_lines") != "180" ||
		strictRepairNumber(contract, "windows_race_local_ok_package_lines") != "111" {
		t.Fatal("Windows-race V3 candidate identity or local evidence drifted")
	}

	for _, key := range []string{
		"duplicate_key_rejection_required", "strict_unknown_field_rejection_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required", "exact_safety_boundary_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required",
		"utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("Windows-race V3 validation control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized",
		"source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("Windows-race V3 authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))

	repair := strictRepairMap(contract, "pid_reuse_repair")
	if err := strictRepairExactKeys(repair, []string{
		"exact_full_repository_command", "historical_failed_attempt_remains_fail",
		"isolated_race_regression_count", "new_or_reparented_lineage_remains_fail_closed",
		"prelaunch_pid_ppid_baseline_required", "unchanged_preexisting_lineage_rejected",
	}); err != nil {
		t.Fatal(err)
	}
	if strictRepairString(repair, "exact_full_repository_command") != "go test -race -count=1 ./..." ||
		strictRepairNumber(repair, "isolated_race_regression_count") != "20" {
		t.Fatal("PID-reuse repair command or count drifted")
	}
	for _, key := range []string{"historical_failed_attempt_remains_fail", "new_or_reparented_lineage_remains_fail_closed", "prelaunch_pid_ppid_baseline_required", "unchanged_preexisting_lineage_rejected"} {
		if !strictRepairBool(repair, key) {
			t.Fatalf("PID-reuse repair control disabled: %s", key)
		}
	}

	toolchain := strictRepairMap(contract, "toolchain_attestation")
	toolchainKeys := []string{
		"assembler_sha256", "base_archive_sha256", "compiler_sha256", "compiler_target",
		"compiler_version", "expected_path_count", "expected_path_manifest_sha256", "go_executable_sha256",
		"installed_byte_manifest_sha256", "linker_sha256", "package_count", "package_signature_manifest_sha256",
		"synchronization_library_sha256",
	}
	if err := strictRepairExactKeys(toolchain, toolchainKeys); err != nil {
		t.Fatal(err)
	}
	if strictRepairString(toolchain, "compiler_version") != "16.2.0" ||
		strictRepairString(toolchain, "compiler_target") != "x86_64-w64-mingw32" ||
		strictRepairNumber(toolchain, "package_count") != "17" ||
		strictRepairNumber(toolchain, "expected_path_count") != "84" ||
		strictRepairString(toolchain, "compiler_sha256") != "75E87953E9D04E8A5D81225397292E9F8AE599A0ED85F70ED175767577AAA9F6" ||
		strictRepairString(toolchain, "go_executable_sha256") != "D6A71E6DC9806CB3F1FCB817D562175C5A7B1505FC3F6638299648E0B9F0F74F" {
		t.Fatal("Pinned UCRT64 or Go identity drifted")
	}

	if strictRepairString(contract, "predecessor_receipt_path") != windowsRaceV3Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != windowsRaceV3PredHash ||
		windowsRaceV3SHA256(event176CapabilityReadFile(t, root, windowsRaceV3Pred)) != windowsRaceV3PredHash ||
		strictRepairString(contract, "workflow_path") != windowsRaceV3Workflow ||
		strictRepairString(contract, "governance_test_path") != windowsRaceV3Test {
		t.Fatal("Windows-race V3 predecessor or path binding drifted")
	}
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, windowsRaceV3ImplementationPaths) {
		t.Fatalf("implementation paths = %v", got)
	}

	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := append([]string{windowsRaceV3Workflow}, windowsRaceV3ImplementationPaths...)
	wantBound = removeWindowsRaceV3Path(wantBound, windowsRaceV3Contract)
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || windowsRaceV3SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("Windows-race V3 bound file hash drifted: %s", path)
		}
	}

	doc := string(event176GitFileBytes(t, root, bindingRef, "docs/PROJECT_GOVERNANCE.md"))
	agents := string(event176GitFileBytes(t, root, bindingRef, "AGENTS.md"))
	for _, marker := range []string{"## Windows race qualification state", "QUALIFIED_PINNED_ATTESTED_UCRT64", "local execution is diagnostic implementation evidence", "Event182 remains unallocated and unauthorized"} {
		if !strings.Contains(doc, marker) {
			t.Fatalf("governance marker missing: %s", marker)
		}
	}
	for _, marker := range []string{"Windows race qualification V3 is the only accepted path", "QUALIFIED_PINNED_ATTESTED_UCRT64", "Event182 remains unallocated and unauthorized"} {
		if !strings.Contains(agents, marker) {
			t.Fatalf("agent marker missing: %s", marker)
		}
	}

	if receiptHead == "" {
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, windowsRaceV3Receipt)
	receipt, err := strictRepairObject(receiptRaw, windowsRaceV3ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-windows-race-qualification-validation-receipt.v3" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		!strictRepairBool(receipt, "windows_race_tests_executed") || !strictRepairBool(receipt, "windows_race_pass_claimed") ||
		strictRepairString(receipt, "predecessor_receipt_head") != windowsRaceV3PredHead ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != windowsRaceV3PredHash {
		t.Fatal("Windows-race V3 receipt sequencing or PASS state drifted")
	}
	for _, key := range []string{
		"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized",
		"game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted",
		"mutation_authority_granted", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("Windows-race V3 receipt widened authority: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))

	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, windowsRaceV3ImplementationPaths); err != nil {
		t.Fatal(err)
	}
	for _, path := range windowsRaceV3ImplementationPaths {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || windowsRaceV3SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("Windows-race V3 receipt implementation binding drifted: %s", path)
		}
	}

	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, windowsRaceV3LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range windowsRaceV3LaneKeys {
		switch key {
		case "event182_authorized", "game_or_mo2_access_authorized", "operational_capacity_consumption_authorized",
			"production_merge_authorized", "public_release_authorized",
			"runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized":
			if strictRepairBool(lanes, key) {
				t.Fatalf("Windows-race V3 receipt lane widened: %s", key)
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("Windows-race V3 receipt lane %s is not PASS", key)
			}
		}
	}
}

func TestPostEvent181WindowsRaceQualificationV3RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, windowsRaceV3Contract)
	for label, malformed := range map[string][]byte{
		"case-fold duplicate": []byte(strings.Replace(string(raw), `"schema_version":`, `"Schema_Version":"duplicate","schema_version":`, 1)),
		"unknown field":       []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
	} {
		if _, err := strictRepairObject(malformed, windowsRaceV3ContractKeys); err == nil {
			t.Fatalf("%s was accepted", label)
		}
	}
}

func windowsRaceV3Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	if windowsRaceV3SHA256(event176CapabilityReadFile(t, root, windowsRaceV3Pred)) != windowsRaceV3PredHash {
		t.Fatal("Windows-race V3 predecessor receipt bytes drifted")
	}
	predParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", windowsRaceV3PredHead))
	if len(predParents) != 2 {
		t.Fatal("Windows-race V3 predecessor receipt is not single-parent")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predParents[1], windowsRaceV3PredHead)); len(delta) != 1 || delta[0] != windowsRaceV3Pred {
		t.Fatal("Windows-race V3 predecessor is not receipt-only")
	}

	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", windowsRaceV3Workflow))
	if len(workflowTouch) != 1 {
		t.Fatalf("Windows-race V3 workflow introduction count = %d, want 1", len(workflowTouch))
	}
	routing = workflowTouch[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != windowsRaceV3PredHead {
		t.Fatal("Windows-race V3 routing is not a direct accepted predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", windowsRaceV3PredHead, routing)); len(delta) != 1 || delta[0] != windowsRaceV3Workflow {
		t.Fatal("Windows-race V3 routing is not workflow-only")
	}

	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", windowsRaceV3Receipt))
	if len(receiptTouch) > 1 {
		t.Fatal("Windows-race V3 receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouch) == 1 {
		receiptHead = receiptTouch[0]
		receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(receiptParents) != 2 {
			t.Fatal("Windows-race V3 receipt must have exactly one parent")
		}
		bindingRef = receiptParents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != windowsRaceV3Receipt {
			t.Fatal("Windows-race V3 receipt is not receipt-only")
		}
	}

	implParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(implParents) != 2 || implParents[1] != routing {
		t.Fatal("Windows-race V3 implementation is not exactly one direct routing child")
	}
	implDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(implDelta)
	want := append([]string(nil), windowsRaceV3ImplementationPaths...)
	sort.Strings(want)
	if !reflect.DeepEqual(implDelta, want) {
		t.Fatalf("Windows-race V3 implementation delta = %v, want %v", implDelta, want)
	}
	return routing, bindingRef, receiptHead
}

func removeWindowsRaceV3Path(paths []string, remove string) []string {
	result := make([]string, 0, len(paths)-1)
	for _, path := range paths {
		if path != remove {
			result = append(result, path)
		}
	}
	return result
}

func windowsRaceV3SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
