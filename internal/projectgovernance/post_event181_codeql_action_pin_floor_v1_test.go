package projectgovernance

import (
	"fmt"
	"regexp"
	"strings"
	"testing"
)

const (
	capfContract       = "config/post-event181-codeql-action-pin-floor-v1-contract.json"
	capfReceipt        = "config/post-event181-codeql-action-pin-floor-v1-validation-receipt.json"
	capfWorkflow       = ".github/workflows/pr-post-event181-codeql-action-pin-floor-v1-self-hosted-validation.yml"
	capfTest           = "internal/projectgovernance/post_event181_codeql_action_pin_floor_v1_test.go"
	capfPredReceipt    = "config/post-event181-development-governance-closure-sync-v1-validation-receipt.json"
	capfPredHash       = "2EB219F57B47D506A4ECD9937CC442B640772AF81AF4C2BAFDEBF37A5CC87C0F"
	capfPredHead       = "d6e6b8fdf1d066aad9d89a53366da9b2ee954b7c"
	capfPredWorkflow   = "873b2b3d6b22dddcc46ca6ba11a4507ef0bbf8a3"
	capfLegacyPin      = "ff2f1c621b7f889edc0d3c761ac2e6a3f8cdb0dd"
	capfTargetPin      = "cdf488f595d80d6e07e03d4674febd5ab45fa938"
	capfAnnotatedTag   = "a35ac6e6798d72df5475948b28efb89edc2e19ca"
	capfLegacyFiles    = 148
	capfLegacyPins     = 444
	capfDiagnosticRuns = 9
	capfZeroStepJobs   = 15
)

var capfContractKeys = strings.Fields("schema_version scope development_only planning_only read_only consumes_event_identity canonical_gap_register_issue gap_item status official_codeql_action_binding predecessor_legacy_baseline future_pin_policy diagnostic_dependabot_evidence duplicate_key_rejection_required strict_unknown_field_rejection_required exact_contract_top_level_fields_required exact_receipt_top_level_fields_required exact_validation_lanes_required exact_safety_boundary_required future_workflow_pin_floor_regression_required historical_workflow_bytes_preserved_required zero_step_jobs_never_pass_required full_repository_regression_required go_mod_verify_required go_vet_required utf8_secret_scan_required utf16_secret_scan_required reproducible_windows_runtime_identity_required read_only_hardware_validation_required self_hosted_codeql_sarif_required receipt_only_child_required receipt_head_revalidation_required operational_capacity_consumption_authorized game_or_mo2_access_authorized execution_authority_granted capture_authority_granted mutation_authority_granted event182_authorized production_merge_authorized public_release_authorized source_promotion_authorized predecessor_receipt_path predecessor_receipt_sha256 workflow_path governance_test_path implementation_paths bound_file_sha256 safety_boundary")

var capfReceiptKeys = strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_sha256 official_codeql_action_target_commit non_self_validating_receipt implementation_validation_completed_before_receipt_creation receipt_commit_validates_itself receipt_containing_head_requires_independent_revalidation implementation_file_sha256 validation_lanes operational_capacity_consumption_authorized game_or_mo2_access_authorized execution_authority_granted capture_authority_granted mutation_authority_granted event182_authorized production_merge_authorized public_release_authorized source_promotion_authorized safety_boundary")

var capfLaneKeys = strings.Fields("canonical_formatting clean_tree codeql_sarif diagnostic_zero_step_jobs_not_pass duplicate_key_rejection event182_authorized exact_contract_top_level_fields exact_head_checkout exact_receipt_top_level_fields exact_safety_boundary exact_validation_lanes full_repository_regression_without_receipt_test_skips future_workflow_pin_floor game_or_mo2_access_authorized go_mod_verify go_vet historical_workflow_bytes_preserved legacy_3000_5000_scale_continuity official_tag_to_commit_binding operational_capacity_consumption_authorized predecessor_legacy_baseline predecessor_receipt_continuity production_merge_authorized public_release_authorized read_only_hardware_validation reproducible_windows_runtime_identity runtime_execution_capture_or_mutation_authority_granted scheme_b_isolation source_promotion_authorized strict_unknown_field_rejection utf16_secret_scan utf8_secret_scan windows_race windows_race_pass_claimed windows_race_tests_executed")

var capfActionRef = regexp.MustCompile(`github/codeql-action/(init|autobuild|analyze)@([A-Za-z0-9._/-]+)`)

func TestPostEvent181CodeQLActionPinFloorV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	routing, bindingRef, receiptHead := capfTopology(t, root)

	contract, err := strictRepairObject(event176GitFileBytes(t, root, bindingRef, capfContract), capfContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-codeql-action-pin-floor-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_CODEQL_ACTION_PIN_FLOOR_V1" ||
		!strictRepairBool(contract, "development_only") || !strictRepairBool(contract, "planning_only") ||
		!strictRepairBool(contract, "read_only") || strictRepairBool(contract, "consumes_event_identity") ||
		fmt.Sprint(contract["canonical_gap_register_issue"]) != "120" ||
		strictRepairString(contract, "gap_item") != "FUTURE_CODEQL_ACTION_IMMUTABLE_PIN_FLOOR" ||
		strictRepairString(contract, "status") != "FUTURE_PIN_FLOOR_VALIDATION_REQUIRED" {
		t.Fatal("CodeQL pin-floor identity drifted")
	}
	for _, key := range []string{
		"duplicate_key_rejection_required", "strict_unknown_field_rejection_required",
		"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required", "exact_safety_boundary_required",
		"future_workflow_pin_floor_regression_required", "historical_workflow_bytes_preserved_required",
		"zero_step_jobs_never_pass_required", "full_repository_regression_required", "go_mod_verify_required",
		"go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("required control disabled: %s", key)
		}
	}
	capfAssertNoAuthority(t, contract, "contract")
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))

	official := strictRepairMap(contract, "official_codeql_action_binding")
	if err := strictRepairExactKeys(official, strings.Fields("upstream_repository version annotated_tag_object_sha target_commit_sha predecessor_commit_sha compare_status compare_ahead_by tag_to_commit_binding_verified")); err != nil {
		t.Fatal(err)
	}
	if strictRepairString(official, "upstream_repository") != "github/codeql-action" ||
		strictRepairString(official, "version") != "v4.37.9" ||
		strictRepairString(official, "annotated_tag_object_sha") != capfAnnotatedTag ||
		strictRepairString(official, "target_commit_sha") != capfTargetPin ||
		strictRepairString(official, "predecessor_commit_sha") != capfLegacyPin ||
		strictRepairString(official, "compare_status") != "ahead" ||
		fmt.Sprint(official["compare_ahead_by"]) != "52" || !strictRepairBool(official, "tag_to_commit_binding_verified") {
		t.Fatal("official CodeQL tag-to-commit binding drifted")
	}

	baseline := strictRepairMap(contract, "predecessor_legacy_baseline")
	if err := strictRepairExactKeys(baseline, strings.Fields("predecessor_receipt_head predecessor_workflow_tree_sha legacy_pin_commit_sha legacy_pin_file_count legacy_pin_occurrence_count baseline_match_unit")); err != nil {
		t.Fatal(err)
	}
	if strictRepairString(baseline, "predecessor_receipt_head") != capfPredHead ||
		strictRepairString(baseline, "predecessor_workflow_tree_sha") != capfPredWorkflow ||
		strictRepairString(baseline, "legacy_pin_commit_sha") != capfLegacyPin ||
		fmt.Sprint(baseline["legacy_pin_file_count"]) != fmt.Sprint(capfLegacyFiles) ||
		fmt.Sprint(baseline["legacy_pin_occurrence_count"]) != fmt.Sprint(capfLegacyPins) ||
		strictRepairString(baseline, "baseline_match_unit") != "WORKFLOW_PATH_AND_CODEQL_ACTION_COMPONENT_OCCURRENCE" {
		t.Fatal("predecessor legacy baseline drifted")
	}

	policy := strictRepairMap(contract, "future_pin_policy")
	if err := strictRepairExactKeys(policy, strings.Fields("new_workflow_codeql_action_refs_must_use_target_commit legacy_occurrences_may_only_decrease historical_workflow_rewrite_required historical_workflow_rewrite_authorized tag_or_moving_ref_allowed full_length_commit_sha_required future_pin_upgrade_requires_separate_verified_binding")); err != nil {
		t.Fatal(err)
	}
	for _, key := range []string{"new_workflow_codeql_action_refs_must_use_target_commit", "legacy_occurrences_may_only_decrease", "full_length_commit_sha_required", "future_pin_upgrade_requires_separate_verified_binding"} {
		if !strictRepairBool(policy, key) {
			t.Fatalf("future pin policy disabled: %s", key)
		}
	}
	for _, key := range []string{"historical_workflow_rewrite_required", "historical_workflow_rewrite_authorized", "tag_or_moving_ref_allowed"} {
		if strictRepairBool(policy, key) {
			t.Fatalf("future pin policy widened: %s", key)
		}
	}

	diagnostic := strictRepairMap(contract, "diagnostic_dependabot_evidence")
	if err := strictRepairExactKeys(diagnostic, strings.Fields("pr_numbers base_branch head_action_components terminal_failure_run_count zero_step_job_count pass_claimed accepted_predecessor_authority merge_authorized branch_deletion_authorized status")); err != nil {
		t.Fatal(err)
	}
	if got := capfNumbers(t, diagnostic["pr_numbers"]); !dgcsSameStrings(got, []string{"372", "373", "374"}) ||
		strictRepairString(diagnostic, "base_branch") != "main" ||
		!dgcsSameStrings(dgcsStrings(t, diagnostic["head_action_components"]), []string{"init", "analyze", "autobuild"}) ||
		fmt.Sprint(diagnostic["terminal_failure_run_count"]) != fmt.Sprint(capfDiagnosticRuns) ||
		fmt.Sprint(diagnostic["zero_step_job_count"]) != fmt.Sprint(capfZeroStepJobs) ||
		strictRepairBool(diagnostic, "pass_claimed") || strictRepairBool(diagnostic, "accepted_predecessor_authority") ||
		strictRepairBool(diagnostic, "merge_authorized") || strictRepairBool(diagnostic, "branch_deletion_authorized") ||
		strictRepairString(diagnostic, "status") != "DIAGNOSTIC_ZERO_STEP_NOT_PASS" {
		t.Fatal("diagnostic zero-step evidence drifted")
	}

	if strictRepairString(contract, "predecessor_receipt_path") != capfPredReceipt ||
		strictRepairString(contract, "predecessor_receipt_sha256") != capfPredHash ||
		strictRepairString(contract, "workflow_path") != capfWorkflow ||
		strictRepairString(contract, "governance_test_path") != capfTest {
		t.Fatal("checkpoint path or predecessor binding drifted")
	}
	if dgcsSHA256(event176CapabilityReadFile(t, root, capfPredReceipt)) != capfPredHash {
		t.Fatal("predecessor receipt bytes drifted")
	}
	wantImplementation := []string{capfContract, capfTest}
	if got := dgcsStrings(t, contract["implementation_paths"]); !dgcsSameStrings(got, wantImplementation) {
		t.Fatalf("implementation paths = %v", got)
	}
	bound := strictRepairMap(contract, "bound_file_sha256")
	for _, path := range []string{capfWorkflow, capfTest} {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || dgcsSHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("bound file drifted: %s", path)
		}
	}
	if err := strictRepairExactKeys(bound, []string{capfWorkflow, capfTest}); err != nil {
		t.Fatal(err)
	}

	if got := strings.TrimSpace(gitOutput(t, root, "rev-parse", capfPredHead+":.github/workflows")); got != capfPredWorkflow {
		t.Fatalf("predecessor workflow tree = %s", got)
	}
	capfAssertHistoricalWorkflowBytesPreserved(t, root, routing)
	capfAssertCurrentPinFloor(t, root)

	if receiptHead == "" {
		return
	}
	receipt, err := strictRepairObject(event176GitFileBytes(t, root, receiptHead, capfReceipt), capfReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-codeql-action-pin-floor-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || strictRepairBool(receipt, "consumes_event_identity") ||
		strictRepairString(receipt, "predecessor_receipt_head") != capfPredHead ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != capfPredHash ||
		strictRepairString(receipt, "official_codeql_action_target_commit") != capfTargetPin ||
		!strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("receipt identity or chronology drifted")
	}
	capfAssertNoAuthority(t, receipt, "receipt")
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, wantImplementation); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantImplementation {
		if dgcsSHA256(event176GitFileBytes(t, root, bindingRef, path)) != strictRepairString(files, path) {
			t.Fatalf("receipt implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, capfLaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range capfLaneKeys {
		switch key {
		case "event182_authorized", "game_or_mo2_access_authorized", "operational_capacity_consumption_authorized",
			"production_merge_authorized", "public_release_authorized",
			"runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized",
			"windows_race_pass_claimed", "windows_race_tests_executed":
			if strictRepairBool(lanes, key) {
				t.Fatalf("receipt lane widened: %s", key)
			}
		case "windows_race":
			if strictRepairString(lanes, key) != "BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN" {
				t.Fatal("receipt race truth drifted")
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("receipt lane %s is not PASS", key)
			}
		}
	}
}

func TestPostEvent181CodeQLActionPinFloorV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, capfContract)
	for label, malformed := range map[string][]byte{
		"duplicate": []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1)),
		"unknown":   []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
		"missing":   []byte(strings.Replace(string(raw), `"scope"`, `"scope_removed"`, 1)),
	} {
		if _, err := strictRepairObject(malformed, capfContractKeys); err == nil {
			t.Fatalf("%s contract was admitted", label)
		}
	}
	if _, _, receiptHead := capfTopology(t, root); receiptHead != "" {
		raw = event176CapabilityReadFile(t, root, capfReceipt)
		for label, malformed := range map[string][]byte{
			"duplicate": []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1)),
			"unknown":   []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
			"missing":   []byte(strings.Replace(string(raw), `"scope"`, `"scope_removed"`, 1)),
		} {
			if _, err := strictRepairObject(malformed, capfReceiptKeys); err == nil {
				t.Fatalf("%s receipt was admitted", label)
			}
		}
	}
}

func capfTopology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	touch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", capfWorkflow))
	if len(touch) != 1 {
		t.Fatalf("workflow introduction count = %d", len(touch))
	}
	routing = touch[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(parents) != 2 || parents[1] != capfPredHead {
		t.Fatal("routing is not a direct accepted predecessor-receipt child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", capfPredHead, routing)); len(delta) != 1 || delta[0] != capfWorkflow {
		t.Fatalf("routing delta = %v", delta)
	}
	predParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", capfPredHead))
	if len(predParents) != 2 {
		t.Fatal("predecessor receipt must have one parent")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predParents[1], capfPredHead)); len(delta) != 1 || delta[0] != capfPredReceipt {
		t.Fatal("predecessor is not receipt-only")
	}
	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", capfReceipt))
	if len(receiptTouch) > 1 {
		t.Fatal("receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouch) == 1 {
		receiptHead = receiptTouch[0]
		hp := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(hp) != 2 {
			t.Fatal("receipt must have one parent")
		}
		bindingRef = hp[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != capfReceipt {
			t.Fatal("receipt head is not receipt-only")
		}
	}
	ip := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(ip) != 2 || ip[1] != routing {
		t.Fatal("implementation is not a direct routing child")
	}
	if got := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef)); !dgcsSameStrings(got, []string{capfContract, capfTest}) {
		t.Fatalf("implementation delta = %v", got)
	}
	if got, want := strings.TrimSpace(gitOutput(t, root, "rev-parse", bindingRef+":.github/workflows")), strings.TrimSpace(gitOutput(t, root, "rev-parse", routing+":.github/workflows")); got != want {
		t.Fatal("implementation changed the routing workflow tree")
	}
	return routing, bindingRef, receiptHead
}

func capfAssertHistoricalWorkflowBytesPreserved(t *testing.T, root, routing string) {
	t.Helper()
	paths := nonEmptyLines(gitOutput(t, root, "ls-tree", "-r", "--name-only", capfPredHead, "--", ".github/workflows"))
	for _, path := range paths {
		pred := strings.TrimSpace(gitOutput(t, root, "rev-parse", capfPredHead+":"+path))
		got := strings.TrimSpace(gitOutput(t, root, "rev-parse", routing+":"+path))
		if got != pred {
			t.Fatalf("historical workflow bytes were rewritten: %s", path)
		}
	}
}

func capfAssertCurrentPinFloor(t *testing.T, root string) {
	t.Helper()
	components := []string{"init", "autobuild", "analyze"}
	baseline := map[string]int{}
	legacyFiles := map[string]bool{}
	legacyPins := 0
	for _, path := range nonEmptyLines(gitOutput(t, root, "ls-tree", "-r", "--name-only", capfPredHead, "--", ".github/workflows")) {
		raw := gitOutput(t, root, "cat-file", "blob", capfPredHead+":"+path)
		for _, component := range components {
			count := strings.Count(raw, "github/codeql-action/"+component+"@"+capfLegacyPin)
			if count > 0 {
				baseline[path+"\x00"+component] = count
				legacyFiles[path] = true
				legacyPins += count
			}
		}
	}
	if len(legacyFiles) != capfLegacyFiles || legacyPins != capfLegacyPins {
		t.Fatalf("legacy baseline = %d files / %d pins", len(legacyFiles), legacyPins)
	}

	currentLegacy := map[string]int{}
	targetPins := 0
	routePins := 0
	for _, path := range nonEmptyLines(gitOutput(t, root, "ls-files", "--", ".github/workflows")) {
		raw := string(event176CapabilityReadFile(t, root, path))
		for _, match := range capfActionRef.FindAllStringSubmatch(raw, -1) {
			component, ref := match[1], match[2]
			key := path + "\x00" + component
			switch ref {
			case capfLegacyPin:
				currentLegacy[key]++
			case capfTargetPin:
				targetPins++
				if path == capfWorkflow {
					routePins++
				}
			default:
				t.Fatalf("unverified CodeQL action ref in %s: %s@%s", path, component, ref)
			}
		}
	}
	for key, count := range currentLegacy {
		if count > baseline[key] {
			t.Fatalf("new legacy CodeQL pin occurrence: %q = %d > %d", key, count, baseline[key])
		}
	}
	if targetPins < 3 || routePins != 3 {
		t.Fatalf("verified target pins = %d; routing pins = %d", targetPins, routePins)
	}
}

func capfAssertNoAuthority(t *testing.T, object map[string]any, label string) {
	t.Helper()
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(object, key) {
			t.Fatalf("%s authority widened: %s", label, key)
		}
	}
}

func capfNumbers(t *testing.T, value any) []string {
	t.Helper()
	items, ok := value.([]any)
	if !ok {
		t.Fatal("value is not an array")
	}
	out := make([]string, len(items))
	for i, item := range items {
		out[i] = fmt.Sprint(item)
	}
	return out
}
