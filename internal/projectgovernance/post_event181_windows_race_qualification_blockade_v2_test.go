package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	windowsRaceV2Contract = "config/post-event181-windows-race-qualification-blockade-v2-contract.json"
	windowsRaceV2Receipt  = "config/post-event181-windows-race-qualification-blockade-v2-validation-receipt.json"
	windowsRaceV2Workflow = ".github/workflows/pr-post-event181-windows-race-qualification-blockade-v2-self-hosted-validation.yml"
	windowsRaceV2Test     = "internal/projectgovernance/post_event181_windows_race_qualification_blockade_v2_test.go"
	windowsRaceV2Pred     = "config/post-event181-development-guidance-sync-v1-validation-receipt.json"
	windowsRaceV2PredHash = "1DCB79E0072D98D431381A2C447F92FAC8527B41359D1DD45D3AB5DF3BC7F74D"
)

var windowsRaceV2ContractKeys = []string{
	"bound_file_sha256", "canonical_gap_register_issue", "capture_authority_granted",
	"consumes_event_identity", "development_only", "duplicate_key_rejection_required",
	"event182_authorized", "exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
	"exact_safety_boundary_required", "exact_validation_lanes_required", "execution_authority_granted",
	"full_repository_regression_required", "future_toolchain_attestation_requirements",
	"game_or_mo2_access_authorized", "gap_item", "go_environment", "go_mod_verify_required",
	"go_vet_required", "governance_test_path", "mutation_authority_granted",
	"operational_capacity_consumption_authorized", "planning_only", "predecessor_receipt_path",
	"predecessor_receipt_sha256", "production_merge_authorized", "public_release_authorized",
	"public_release_boundary", "qualified_package_set", "read_only",
	"read_only_hardware_validation_required", "receipt_head_revalidation_required",
	"receipt_only_child_required", "reproducible_windows_runtime_identity_required",
	"runner_maintenance_authorized", "safety_boundary", "schema_version", "scope",
	"self_hosted_codeql_sarif_required", "source_promotion_authorized", "status",
	"strict_unknown_field_rejection_required", "toolchain_discovery_scope",
	"toolchain_installation_authorized", "utf16_secret_scan_required", "utf8_secret_scan_required",
	"windows_race_pass_claimed", "windows_race_tests_executed", "workflow_path",
}

var windowsRaceV2ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "mutation_authority_granted",
	"non_self_validating_receipt", "operational_capacity_consumption_authorized",
	"predecessor_receipt_sha256", "production_merge_authorized", "public_release_authorized",
	"public_release_boundary", "receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation", "runner_maintenance_authorized",
	"safety_boundary", "schema_version", "scope", "source_promotion_authorized", "status",
	"toolchain_installation_authorized", "validation_lanes", "windows_race_pass_claimed",
	"windows_race_tests_executed",
}

var windowsRaceV2LaneKeys = []string{
	"canonical_formatting", "cgo_disabled_observed", "clean_tree", "codeql_sarif",
	"compiler_command_resolution_absent", "duplicate_key_rejection", "event182_authorized",
	"exact_contract_top_level_fields", "exact_head_checkout", "exact_receipt_top_level_fields",
	"exact_safety_boundary", "exact_toolchain_attestation_requirements", "exact_validation_lanes",
	"full_repository_regression_without_receipt_test_skips", "game_or_mo2_access_authorized",
	"go_mod_verify", "go_vet", "legacy_3000_5000_scale_continuity",
	"operational_capacity_consumption_authorized", "predecessor_receipt_continuity",
	"privacy_safe_toolchain_discovery", "production_merge_authorized", "public_release_authorized",
	"public_snapshot_authorized", "read_only_hardware_validation",
	"reproducible_windows_runtime_identity", "runtime_execution_capture_or_mutation_authority_granted",
	"scheme_b_isolation", "source_promotion_authorized", "strict_unknown_field_rejection",
	"toolchain_installation_authorized", "utf16_secret_scan", "utf8_secret_scan", "windows_race",
	"windows_race_pass_claimed", "windows_race_tests_executed",
}

func TestPostEvent181WindowsRaceQualificationBlockadeV2ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := windowsRaceV2Topology(t, root)

	raw := event176GitFileBytes(t, root, bindingRef, windowsRaceV2Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, windowsRaceV2ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-windows-race-qualification-blockade-contract.v2" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_WINDOWS_RACE_QUALIFICATION_BLOCKADE_V2" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "WINDOWS_RACE_QUALIFICATION" ||
		strictRepairString(contract, "status") != "BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN" ||
		strictRepairBool(contract, "windows_race_tests_executed") ||
		strictRepairBool(contract, "windows_race_pass_claimed") ||
		strictRepairBool(contract, "toolchain_installation_authorized") ||
		strictRepairBool(contract, "runner_maintenance_authorized") {
		t.Fatal("Windows-race V2 blockade identity or status drifted")
	}

	discovery := strictRepairMap(contract, "toolchain_discovery_scope")
	if err := strictRepairExactKeys(discovery, []string{
		"absolute_path_or_profile_identity_persisted", "command_resolution_names", "environment_scope",
		"exhaustive_disk_absence_claimed", "supported_compiler_command_found",
	}); err != nil {
		t.Fatal(err)
	}
	if strictRepairString(discovery, "environment_scope") != "SELF_HOSTED_WINDOWS_VALIDATION_CONTEXT" ||
		strictRepairBool(discovery, "absolute_path_or_profile_identity_persisted") ||
		strictRepairBool(discovery, "exhaustive_disk_absence_claimed") ||
		strictRepairBool(discovery, "supported_compiler_command_found") {
		t.Fatal("Windows-race V2 discovery scope widened or persisted local identity")
	}
	if got := event176NonOverlapStrings(t, discovery, "command_resolution_names"); !reflect.DeepEqual(got, []string{"cc", "cl", "clang", "gcc", "zig"}) {
		t.Fatalf("Windows-race V2 command-resolution set drifted: %v", got)
	}

	goenv := strictRepairMap(contract, "go_environment")
	if err := strictRepairExactKeys(goenv, []string{"cc", "cgo_enabled", "cxx", "go_version", "goarch", "goos"}); err != nil {
		t.Fatal(err)
	}
	if strictRepairString(goenv, "go_version") != "go1.26.5" ||
		strictRepairString(goenv, "goos") != "windows" ||
		strictRepairString(goenv, "goarch") != "amd64" ||
		strictRepairString(goenv, "cgo_enabled") != "0" ||
		strictRepairString(goenv, "cc") != "gcc" ||
		strictRepairString(goenv, "cxx") != "g++" {
		t.Fatal("Windows-race V2 Go environment binding drifted")
	}

	requirements := strictRepairMap(contract, "future_toolchain_attestation_requirements")
	reqKeys := []string{
		"absence_unknown_or_zero_step_never_pass", "assembler_executable_identity_required",
		"compiler_executable_identity_required", "first_successful_run_independent_revalidation_required",
		"go_toolchain_identity_required", "installation_and_maintenance_separate_authority_required",
		"license_required", "linker_executable_identity_required", "provenance_required",
		"qualified_package_set_binding_required", "sha256_required", "version_required",
	}
	if err := strictRepairExactKeys(requirements, reqKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range reqKeys {
		if !strictRepairBool(requirements, key) {
			t.Fatalf("Windows-race V2 future attestation requirement disabled: %s", key)
		}
	}

	wantPackages := []string{
		"./internal/releaseattestation",
		"./internal/coveragebaseline",
		"./internal/visuallightingqaharness",
		"./internal/actionanimationscenariorunner",
		"./internal/gamecanarysupervisor",
		"./internal/mcmconfigadapter",
		"./internal/runtimesettingscontract",
		"./internal/localtoolattestation",
		"./internal/localtoolregistry",
	}
	if got := event176NonOverlapStrings(t, contract, "qualified_package_set"); !reflect.DeepEqual(got, wantPackages) {
		t.Fatalf("Windows-race V2 qualified package set drifted: %v", got)
	}

	for _, key := range []string{
		"duplicate_key_rejection_required", "strict_unknown_field_rejection_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required", "exact_safety_boundary_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required",
		"utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required",
		"receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("Windows-race V2 validation control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized",
		"source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("Windows-race V2 authority widened: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))

	if strictRepairString(contract, "predecessor_receipt_path") != windowsRaceV2Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != windowsRaceV2PredHash ||
		windowsRaceV2SHA256(event176CapabilityReadFile(t, root, windowsRaceV2Pred)) != windowsRaceV2PredHash ||
		strictRepairString(contract, "workflow_path") != windowsRaceV2Workflow ||
		strictRepairString(contract, "governance_test_path") != windowsRaceV2Test {
		t.Fatal("Windows-race V2 predecessor or path binding drifted")
	}

	bound := strictRepairMap(contract, "bound_file_sha256")
	wantBound := []string{windowsRaceV2Workflow, windowsRaceV2Test}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) ||
			windowsRaceV2SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("Windows-race V2 bound file hash drifted: %s", path)
		}
	}

	if receiptHead == "" {
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, windowsRaceV2Receipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	receipt, err := strictRepairObject(receiptRaw, windowsRaceV2ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-windows-race-qualification-blockade-validation-receipt.v2" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_BLOCKADE_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") ||
		!strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != windowsRaceV2PredHash ||
		strictRepairBool(receipt, "windows_race_tests_executed") ||
		strictRepairBool(receipt, "windows_race_pass_claimed") ||
		strictRepairBool(receipt, "toolchain_installation_authorized") ||
		strictRepairBool(receipt, "runner_maintenance_authorized") {
		t.Fatal("Windows-race V2 receipt sequencing or blockade state drifted")
	}
	for _, key := range []string{
		"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized",
		"game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted",
		"mutation_authority_granted", "production_merge_authorized", "public_release_authorized",
		"source_promotion_authorized",
	} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("Windows-race V2 receipt widened authority: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))

	files := strictRepairMap(receipt, "implementation_file_sha256")
	wantFiles := []string{windowsRaceV2Contract, windowsRaceV2Test}
	if err := strictRepairExactKeys(files, wantFiles); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantFiles {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) ||
			windowsRaceV2SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("Windows-race V2 receipt implementation binding drifted: %s", path)
		}
	}

	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, windowsRaceV2LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range windowsRaceV2LaneKeys {
		switch key {
		case "event182_authorized", "game_or_mo2_access_authorized",
			"operational_capacity_consumption_authorized", "production_merge_authorized",
			"public_release_authorized", "public_snapshot_authorized",
			"runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized",
			"toolchain_installation_authorized", "windows_race_pass_claimed", "windows_race_tests_executed":
			if strictRepairBool(lanes, key) {
				t.Fatalf("Windows-race V2 receipt lane widened: %s", key)
			}
		case "windows_race":
			if strictRepairString(lanes, key) != "BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN" {
				t.Fatalf("Windows-race V2 lane status drifted: %s", strictRepairString(lanes, key))
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("Windows-race V2 receipt lane %s is not PASS", key)
			}
		}
	}
}

func TestPostEvent181WindowsRaceQualificationBlockadeV2RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, windowsRaceV2Contract)
	for label, malformed := range map[string][]byte{
		"case-fold duplicate": []byte(strings.Replace(string(raw), `"schema_version":`, `"Schema_Version":"duplicate","schema_version":`, 1)),
		"unknown field":       []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
	} {
		if _, err := strictRepairObject(malformed, windowsRaceV2ContractKeys); err == nil {
			t.Fatalf("%s was accepted", label)
		}
	}
}

func windowsRaceV2Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()

	predTouches := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", windowsRaceV2Pred))
	if len(predTouches) != 1 {
		t.Fatalf("Windows-race V2 predecessor receipt introductions = %d, want 1", len(predTouches))
	}
	pred := predTouches[0]
	if windowsRaceV2SHA256(event176GitFileBytes(t, root, pred, windowsRaceV2Pred)) != windowsRaceV2PredHash {
		t.Fatal("Windows-race V2 predecessor receipt bytes drifted")
	}

	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", windowsRaceV2Workflow))
	if len(workflowTouch) != 1 {
		t.Fatalf("Windows-race V2 workflow introduction count = %d, want 1", len(workflowTouch))
	}
	routing = workflowTouch[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(parents) != 2 || parents[1] != pred {
		t.Fatal("Windows-race V2 routing is not a direct accepted predecessor-receipt child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", pred, routing)); len(delta) != 1 || delta[0] != windowsRaceV2Workflow {
		t.Fatalf("Windows-race V2 routing delta = %v", delta)
	}

	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", windowsRaceV2Receipt))
	if len(receiptTouch) > 1 {
		t.Fatal("Windows-race V2 receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouch) == 1 {
		receiptHead = receiptTouch[0]
		receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(receiptParents) != 2 {
			t.Fatal("Windows-race V2 receipt must have exactly one parent")
		}
		bindingRef = receiptParents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != windowsRaceV2Receipt {
			t.Fatalf("Windows-race V2 receipt delta = %v", delta)
		}
	}

	implParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(implParents) != 2 || implParents[1] != routing {
		t.Fatal("Windows-race V2 implementation is not exactly one direct routing child")
	}
	implDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(implDelta)
	wantImpl := []string{windowsRaceV2Contract, windowsRaceV2Test}
	sort.Strings(wantImpl)
	if !reflect.DeepEqual(implDelta, wantImpl) {
		t.Fatalf("Windows-race V2 implementation delta = %v, want %v", implDelta, wantImpl)
	}
	return routing, bindingRef, receiptHead
}

func windowsRaceV2SHA256(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
