package projectgovernance

import (
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	closureSyncV1Contract = "config/post-event181-windows-race-qualification-closure-sync-v1-contract.json"
	closureSyncV1Receipt  = "config/post-event181-windows-race-qualification-closure-sync-v1-validation-receipt.json"
	closureSyncV1Workflow = ".github/workflows/pr-post-event181-windows-race-qualification-closure-sync-v1-self-hosted-validation.yml"
	closureSyncV1Test     = "internal/projectgovernance/post_event181_windows_race_qualification_closure_sync_v1_test.go"
	closureSyncV1Pred     = "config/post-event181-windows-race-qualification-v3-validation-receipt.json"
	closureSyncV1PredHead = "f31c01589f23aece5eede995182a044a6b02b31a"
	closureSyncV1PredHash = "C25C455BDFC77D4F6912DD3206A8C8F2BEAA99486BB0A40D51AE625549D35395"
)

var closureSyncV1ImplementationPaths = []string{
	".codex/AGENTS.md",
	"AGENTS.md",
	closureSyncV1Contract,
	"docs/PROJECT_GOVERNANCE.md",
	closureSyncV1Test,
}

var closureSyncV1BoundPaths = []string{
	closureSyncV1Workflow,
	".codex/AGENTS.md",
	"AGENTS.md",
	"docs/PROJECT_GOVERNANCE.md",
	closureSyncV1Test,
}

var closureSyncV1ContractKeys = []string{
	"bound_file_sha256", "canonical_evidence_comment_body_sha256", "canonical_evidence_comment_id",
	"canonical_gap_register_issue", "capture_authority_granted", "consumes_event_identity", "development_only",
	"diagnostic_failures_remain_fail", "duplicate_key_rejection_required", "event182_authorized",
	"exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required",
	"exact_safety_boundary_required", "exact_validation_lanes_required", "execution_authority_granted",
	"full_repository_regression_required", "game_or_mo2_access_authorized", "go_mod_verify_required",
	"go_vet_required", "governance_test_path", "guidance_drift_regression_required",
	"historical_receipt_immutability_required", "implementation_paths", "mutation_authority_granted",
	"operational_capacity_consumption_authorized", "planning_only", "predecessor_receipt_path",
	"predecessor_receipt_sha256", "production_merge_authorized", "public_release_authorized",
	"public_release_boundary", "qualification_state", "read_only_hardware_validation_required",
	"receipt_head_revalidation_required", "receipt_only_child_required",
	"reproducible_windows_runtime_identity_required", "safety_boundary", "schema_version",
	"scope", "self_hosted_codeql_sarif_required", "source_promotion_authorized", "status",
	"strict_unknown_field_rejection_required", "utf16_secret_scan_required", "utf8_secret_scan_required",
	"windows_race_required", "workflow_path",
}

var closureSyncV1ReceiptKeys = []string{
	"capture_authority_granted", "consumes_event_identity", "development_only", "event182_authorized",
	"execution_authority_granted", "game_or_mo2_access_authorized", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "implementation_validation_head",
	"implementation_validation_run", "mutation_authority_granted", "non_self_validating_receipt",
	"operational_capacity_consumption_authorized", "predecessor_receipt_head", "predecessor_receipt_sha256",
	"production_merge_authorized", "public_release_authorized", "public_release_boundary", "qualification_state",
	"receipt_commit_validates_itself", "receipt_containing_head_requires_independent_revalidation",
	"safety_boundary", "schema_version", "scope", "source_promotion_authorized", "status", "validation_lanes",
}

var closureSyncV1LaneKeys = []string{
	"canonical_formatting", "clean_tree", "codeql_sarif", "diagnostic_failure_not_pass",
	"duplicate_key_rejection", "event182_authorized", "exact_contract_top_level_fields",
	"exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary",
	"exact_validation_lanes", "full_repository_regression_without_receipt_test_skips",
	"game_or_mo2_access_authorized", "go_mod_verify", "go_vet", "guidance_drift_regression",
	"historical_receipt_immutability", "implementation_first", "operational_capacity_consumption_authorized",
	"predecessor_receipt_continuity", "production_merge_authorized", "public_release_authorized",
	"read_only_hardware_validation", "receipt_only_child", "reproducible_windows_runtime_identity",
	"runtime_execution_capture_or_mutation_authority_granted", "scheme_b_isolation",
	"source_promotion_authorized", "strict_unknown_field_rejection", "utf16_secret_scan", "utf8_secret_scan",
	"windows_race", "zero_step_or_startup_failure_not_pass",
}

func TestPostEvent181WindowsRaceQualificationClosureSyncV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := closureSyncV1Topology(t, root)

	raw := event176GitFileBytes(t, root, bindingRef, closureSyncV1Contract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	contract, err := strictRepairObject(raw, closureSyncV1ContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-windows-race-qualification-closure-sync-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_WINDOWS_RACE_QUALIFICATION_CLOSURE_SYNC_V1" ||
		strictRepairString(contract, "status") != "LOCAL_CANDIDATE_REQUIRED_JOBS_PENDING" ||
		strictRepairString(contract, "qualification_state") != "QUALIFIED_PINNED_ATTESTED_UCRT64" ||
		!strictRepairBool(contract, "development_only") || strictRepairBool(contract, "planning_only") ||
		strictRepairBool(contract, "consumes_event_identity") || strictRepairNumber(contract, "canonical_gap_register_issue") != "120" ||
		strictRepairNumber(contract, "canonical_evidence_comment_id") != "5492257233" ||
		strictRepairString(contract, "canonical_evidence_comment_body_sha256") != "9B6A98D7973C0264F79487BDC7527D38BABD8D8D7808FC1CA4346BF55EDF09AE" {
		t.Fatal("closure-sync V1 identity or canonical evidence drifted")
	}

	for _, key := range []string{
		"diagnostic_failures_remain_fail", "duplicate_key_rejection_required",
		"strict_unknown_field_rejection_required", "exact_contract_top_level_fields_required",
		"exact_receipt_top_level_fields_required", "exact_validation_lanes_required",
		"exact_safety_boundary_required", "full_repository_regression_required", "go_mod_verify_required",
		"go_vet_required", "guidance_drift_regression_required", "historical_receipt_immutability_required",
		"utf8_secret_scan_required", "utf16_secret_scan_required", "windows_race_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("closure-sync V1 control disabled: %s", key)
		}
	}
	for _, key := range []string{
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized",
		"execution_authority_granted", "capture_authority_granted", "mutation_authority_granted",
		"event182_authorized", "production_merge_authorized", "public_release_authorized",
		"source_promotion_authorized",
	} {
		if strictRepairBool(contract, key) {
			t.Fatalf("closure-sync V1 widened authority: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))

	if strictRepairString(contract, "predecessor_receipt_path") != closureSyncV1Pred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != closureSyncV1PredHash ||
		windowsRaceV3SHA256(event176CapabilityReadFile(t, root, closureSyncV1Pred)) != closureSyncV1PredHash ||
		strictRepairString(contract, "workflow_path") != closureSyncV1Workflow ||
		strictRepairString(contract, "governance_test_path") != closureSyncV1Test {
		t.Fatal("closure-sync V1 predecessor or path binding drifted")
	}
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, closureSyncV1ImplementationPaths) {
		t.Fatalf("implementation paths = %v", got)
	}

	bound := strictRepairMap(contract, "bound_file_sha256")
	if err := strictRepairExactKeys(bound, closureSyncV1BoundPaths); err != nil {
		t.Fatal(err)
	}
	for _, path := range closureSyncV1BoundPaths {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || windowsRaceV3SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("closure-sync V1 file binding drifted: %s", path)
		}
	}

	guidance := map[string]string{
		".codex/AGENTS.md":           string(event176CapabilityReadFile(t, root, ".codex/AGENTS.md")),
		"AGENTS.md":                  string(event176CapabilityReadFile(t, root, "AGENTS.md")),
		"docs/PROJECT_GOVERNANCE.md": string(event176CapabilityReadFile(t, root, "docs/PROJECT_GOVERNANCE.md")),
	}
	for path, text := range guidance {
		for _, marker := range []string{"QUALIFIED_PINNED_ATTESTED_UCRT64", closureSyncV1Pred, "Event182"} {
			if !strings.Contains(text, marker) {
				t.Fatalf("%s lacks closure marker %q", path, marker)
			}
		}
	}
	if strings.Contains(guidance[".codex/AGENTS.md"], "Windows race remains `BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN`") ||
		strings.Contains(guidance["AGENTS.md"], "The status becomes `QUALIFIED_PINNED_ATTESTED_UCRT64` only after") ||
		strings.Contains(guidance["docs/PROJECT_GOVERNANCE.md"], "The state becomes `QUALIFIED_PINNED_ATTESTED_UCRT64` only after") {
		t.Fatal("stale conditional Windows race guidance survived closure sync")
	}

	if receiptHead == "" {
		return
	}
	receiptRaw := event176GitFileBytes(t, root, receiptHead, closureSyncV1Receipt)
	receipt, err := strictRepairObject(receiptRaw, closureSyncV1ReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-windows-race-qualification-closure-sync-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		strictRepairString(receipt, "qualification_state") != "QUALIFIED_PINNED_ATTESTED_UCRT64" ||
		!strictRepairBool(receipt, "development_only") || !strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "predecessor_receipt_head") != closureSyncV1PredHead ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != closureSyncV1PredHash ||
		strictRepairString(receipt, "implementation_validation_head") != bindingRef {
		t.Fatal("closure-sync V1 receipt sequencing or state drifted")
	}
	for _, key := range []string{
		"consumes_event_identity", "event182_authorized", "operational_capacity_consumption_authorized",
		"game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted",
		"mutation_authority_granted", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized",
	} {
		if strictRepairBool(receipt, key) {
			t.Fatalf("closure-sync V1 receipt widened authority: %s", key)
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))

	run := strictRepairMap(receipt, "implementation_validation_run")
	if err := strictRepairExactKeys(run, []string{
		"all_required_jobs", "codeql_self_hosted_job_id", "exact_head_quality_job_id", "pull_request_number",
		"reproducible_windows_and_hardware_job_id", "workflow_run_id",
	}); err != nil {
		t.Fatal(err)
	}
	if strictRepairString(run, "all_required_jobs") != "PASS" {
		t.Fatal("closure-sync V1 receipt implementation jobs are not PASS")
	}
	for _, key := range []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id"} {
		if strictRepairNumber(run, key) == "0" {
			t.Fatalf("closure-sync V1 receipt run identity absent: %s", key)
		}
	}

	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, closureSyncV1ImplementationPaths); err != nil {
		t.Fatal(err)
	}
	for _, path := range closureSyncV1ImplementationPaths {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || windowsRaceV3SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("closure-sync V1 receipt implementation binding drifted: %s", path)
		}
	}

	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, closureSyncV1LaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range closureSyncV1LaneKeys {
		switch key {
		case "event182_authorized", "game_or_mo2_access_authorized", "operational_capacity_consumption_authorized",
			"production_merge_authorized", "public_release_authorized",
			"runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized":
			if strictRepairBool(lanes, key) {
				t.Fatalf("closure-sync V1 receipt lane widened: %s", key)
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("closure-sync V1 receipt lane %s is not PASS", key)
			}
		}
	}
}

func TestPostEvent181WindowsRaceQualificationClosureSyncV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, closureSyncV1Contract)
	for label, malformed := range map[string][]byte{
		"duplicate key": []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"duplicate","schema_version":`, 1)),
		"unknown field": []byte(strings.Replace(string(raw), `"schema_version":`, `"unknown":false,"schema_version":`, 1)),
	} {
		if _, err := strictRepairObject(malformed, closureSyncV1ContractKeys); err == nil {
			t.Fatalf("%s was accepted", label)
		}
	}
}

func closureSyncV1Topology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	if windowsRaceV3SHA256(event176CapabilityReadFile(t, root, closureSyncV1Pred)) != closureSyncV1PredHash {
		t.Fatal("closure-sync V1 predecessor receipt bytes drifted")
	}
	predParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", closureSyncV1PredHead))
	if len(predParents) != 2 {
		t.Fatal("closure-sync V1 predecessor receipt is not single-parent")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predParents[1], closureSyncV1PredHead)); len(delta) != 1 || delta[0] != closureSyncV1Pred {
		t.Fatal("closure-sync V1 predecessor is not receipt-only")
	}

	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", closureSyncV1Workflow))
	if len(workflowTouch) != 1 {
		t.Fatalf("closure-sync V1 workflow introduction count = %d, want 1", len(workflowTouch))
	}
	routing = workflowTouch[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != closureSyncV1PredHead {
		t.Fatal("closure-sync V1 routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", closureSyncV1PredHead, routing)); len(delta) != 1 || delta[0] != closureSyncV1Workflow {
		t.Fatal("closure-sync V1 routing is not workflow-only")
	}

	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", closureSyncV1Receipt))
	if len(receiptTouch) > 1 {
		t.Fatal("closure-sync V1 receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouch) == 1 {
		receiptHead = receiptTouch[0]
		receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(receiptParents) != 2 {
			t.Fatal("closure-sync V1 receipt must have exactly one parent")
		}
		bindingRef = receiptParents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != closureSyncV1Receipt {
			t.Fatal("closure-sync V1 receipt is not receipt-only")
		}
	}

	implParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(implParents) != 2 || implParents[1] != routing {
		t.Fatal("closure-sync V1 implementation is not one direct routing child")
	}
	implDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(implDelta)
	want := append([]string(nil), closureSyncV1ImplementationPaths...)
	sort.Strings(want)
	if !reflect.DeepEqual(implDelta, want) {
		t.Fatalf("closure-sync V1 implementation delta = %v, want %v", implDelta, want)
	}
	return routing, bindingRef, receiptHead
}
