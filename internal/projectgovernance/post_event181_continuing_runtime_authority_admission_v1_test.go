package projectgovernance

import (
	"bytes"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	runtimeAuthorityContract = "config/post-event181-continuing-runtime-authority-admission-v1-contract.json"
	runtimeAuthorityAttest   = "config/post-event181-continuing-runtime-authority-admission-v1-attestation.json"
	runtimeAuthorityReceipt  = "config/post-event181-continuing-runtime-authority-admission-v1-validation-receipt.json"
	runtimeAuthorityWorkflow = ".github/workflows/pr-post-event181-continuing-runtime-authority-admission-v1-self-hosted-validation.yml"
	runtimeAuthorityTest     = "internal/projectgovernance/post_event181_continuing_runtime_authority_admission_v1_test.go"
	runtimeAuthorityPred     = "config/post-event181-phase-b-real-local-capability-qualification-v4-validation-receipt.json"
	runtimeAuthorityPredHead = "49ff041907631741246fcdcbb5801bda51d7af31"
	runtimeAuthorityPredImpl = "6ed7d9896c3df6468e89ed4bd0ae123ae52b1293"
	runtimeAuthorityPredHash = "4F3B581F1E651F1B72D3BDDF0AC7D4424B234325FEF579B8713E9A90DC591D4F"
	runtimeAuthorityIndex    = "7DFE2E38EF85FF533E386407C6CF2B1ECBD8D67F9B8172FBDD750D80E9A06EC3"
)

var runtimeAuthorityImplementationPaths = []string{
	".codex/AGENTS.md",
	"AGENTS.md",
	runtimeAuthorityAttest,
	runtimeAuthorityContract,
	"docs/PROJECT_GOVERNANCE.md",
	runtimeAuthorityTest,
}

var runtimeAuthorityBoundPaths = []string{
	runtimeAuthorityWorkflow,
	".codex/AGENTS.md",
	"AGENTS.md",
	runtimeAuthorityAttest,
	"docs/PROJECT_GOVERNANCE.md",
	runtimeAuthorityTest,
}

var runtimeAuthorityContractKeys = strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_path predecessor_receipt_sha256 workflow_path attestation_path governance_test_path governance_document_path agent_instruction_paths implementation_paths bound_file_sha256 private_evidence_index_sha256 private_evidence_index_entry_count private_evidence_retained_outside_repository ongoing_runtime_authority_admitted ongoing_until_explicitly_revoked phase_e_runtime_status phase_f_runtime_status phase_g_runtime_status event182_authorized event182_allocated phase_h_authorized duplicate_key_rejection_required strict_unknown_field_rejection_required missing_field_rejection_required exact_contract_top_level_fields_required exact_attestation_top_level_fields_required exact_receipt_top_level_fields_required exact_validation_lanes_required exact_safety_boundary_required exact_scope_constraints_required historical_receipt_immutability_required full_repository_regression_required go_mod_verify_required go_vet_required utf8_secret_scan_required utf16_secret_scan_required windows_race_required reproducible_windows_runtime_identity_required read_only_hardware_validation_required self_hosted_codeql_sarif_required receipt_only_child_required receipt_head_revalidation_required production_merge_authorized public_release_authorized source_promotion_authorized authority scope_constraints public_release_boundary safety_boundary")

var runtimeAuthorityAttestationKeys = strings.Fields("schema_version scope status development_only consumes_event_identity ongoing_until_explicitly_revoked authority_source private_evidence_index_sha256 private_evidence_index_entry_count private_evidence_retained_outside_repository phase_status authority scope_constraints production_merge_authorized public_release_authorized source_promotion_authorized public_release_boundary safety_boundary")

var runtimeAuthorityReceiptKeys = strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_sha256 non_self_validating_receipt implementation_validation_completed_before_receipt_creation receipt_commit_validates_itself receipt_containing_head_requires_independent_revalidation implementation_validation_head implementation_validation_run implementation_file_sha256 validation_lanes private_evidence_index_sha256 ongoing_runtime_authority_admitted ongoing_until_explicitly_revoked phase_e_runtime_status phase_f_runtime_status phase_g_runtime_status event182_authorized event182_allocated phase_h_authorized production_merge_authorized public_release_authorized source_promotion_authorized authority scope_constraints public_release_boundary safety_boundary")

var runtimeAuthorityLaneKeys = strings.Fields("authority_admission canonical_formatting clean_tree codeql_sarif duplicate_key_rejection event182_authorized event182_not_allocated exact_attestation_top_level_fields exact_contract_top_level_fields exact_head_checkout exact_receipt_top_level_fields exact_safety_boundary exact_scope_constraints exact_validation_lanes full_repository_regression_without_receipt_test_skips go_mod_verify go_vet historical_receipt_immutability implementation_first missing_field_rejection ongoing_runtime_authority_admitted operational_capacity_consumption_authorized phase_e_private_evidence_replay phase_e_runtime_passed phase_f_input_lock_preserved phase_f_runtime_pass_claimed phase_g_runtime_pass_claimed predecessor_receipt_continuity production_merge_authorized public_release_authorized read_only_hardware_validation receipt_only_child reproducible_windows_runtime_identity source_promotion_authorized strict_unknown_field_rejection utf16_secret_scan utf8_secret_scan windows_race zero_step_or_startup_failure_not_pass")

var runtimeAuthorityKeys = strings.Fields("automated_input dependency_installation event182 game_mo2_skse_ck_papyrus_access_and_launch isolated_profile_and_save main_modification ongoing_until_explicitly_revoked operational_capacity_consumption phase_e_runtime phase_f_runtime phase_g_runtime phase_h process_termination production_merge public_release repository_branch_commit_pr_workflow_actions reversible_mutation runtime_capture_and_logs")

var runtimeAuthorityScopeKeys = strings.Fields("ambiguous_runtime_acknowledgement_fails_closed credential_entry_authorized destructive_branch_cleanup_authorized formal_profile_write_authorized historical_receipt_rewrite_authorized isolation_preferred main_modification_authorized managed_workspace_or_explicitly_scoped_local_runtime_only production_environment_promotion_authorized protected_source_profile_mutation_authorized rollback_evidence_required unrelated_cloud_provider_invocation_authorized")

func TestPostEvent181ContinuingRuntimeAuthorityAdmissionV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := runtimeAuthorityTopology(t, root)

	contract, err := strictRepairObject(event176GitFileBytes(t, root, bindingRef, runtimeAuthorityContract), runtimeAuthorityContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-continuing-runtime-authority-admission-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_CONTINUING_RUNTIME_AUTHORITY_ADMISSION_V1" ||
		strictRepairString(contract, "status") != "LOCAL_CANDIDATE_REQUIRED_JOBS_PENDING" ||
		!strictRepairBool(contract, "development_only") || strictRepairBool(contract, "consumes_event_identity") ||
		!strictRepairBool(contract, "ongoing_runtime_authority_admitted") || !strictRepairBool(contract, "ongoing_until_explicitly_revoked") ||
		strictRepairString(contract, "phase_e_runtime_status") != "PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS" ||
		strictRepairString(contract, "phase_f_runtime_status") != "FAIL_CLOSED_INPUT_LOCK" ||
		strictRepairString(contract, "phase_g_runtime_status") != "RUNTIME_UNKNOWN" ||
		!strictRepairBool(contract, "event182_authorized") || strictRepairBool(contract, "event182_allocated") ||
		!strictRepairBool(contract, "phase_h_authorized") || strictRepairBool(contract, "production_merge_authorized") ||
		strictRepairBool(contract, "public_release_authorized") || strictRepairBool(contract, "source_promotion_authorized") ||
		strictRepairString(contract, "private_evidence_index_sha256") != runtimeAuthorityIndex ||
		strictRepairNumber(contract, "private_evidence_index_entry_count") != "4" ||
		!strictRepairBool(contract, "private_evidence_retained_outside_repository") {
		t.Fatal("continuing runtime authority contract identity or classification drifted")
	}
	for _, key := range []string{
		"duplicate_key_rejection_required", "strict_unknown_field_rejection_required", "missing_field_rejection_required",
		"exact_contract_top_level_fields_required", "exact_attestation_top_level_fields_required", "exact_receipt_top_level_fields_required",
		"exact_validation_lanes_required", "exact_safety_boundary_required", "exact_scope_constraints_required",
		"historical_receipt_immutability_required", "full_repository_regression_required", "go_mod_verify_required",
		"go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required", "windows_race_required",
		"reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	} {
		if !strictRepairBool(contract, key) {
			t.Fatalf("continuing runtime authority control disabled: %s", key)
		}
	}
	if strictRepairString(contract, "predecessor_receipt_head") != runtimeAuthorityPredHead ||
		strictRepairString(contract, "predecessor_receipt_path") != runtimeAuthorityPred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != runtimeAuthorityPredHash ||
		strictRepairString(contract, "workflow_path") != runtimeAuthorityWorkflow ||
		strictRepairString(contract, "attestation_path") != runtimeAuthorityAttest ||
		strictRepairString(contract, "governance_test_path") != runtimeAuthorityTest ||
		strictRepairString(contract, "governance_document_path") != governanceDocPath {
		t.Fatal("continuing runtime authority path or predecessor binding drifted")
	}
	if windowsRaceV3SHA256(event176CapabilityReadFile(t, root, runtimeAuthorityPred)) != runtimeAuthorityPredHash {
		t.Fatal("continuing runtime authority predecessor receipt bytes drifted")
	}
	if got := event176NonOverlapStrings(t, contract, "agent_instruction_paths"); !reflect.DeepEqual(got, []string{".codex/AGENTS.md", "AGENTS.md"}) {
		t.Fatalf("agent instruction paths = %v", got)
	}
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, runtimeAuthorityImplementationPaths) {
		t.Fatalf("implementation paths = %v", got)
	}
	runtimeAuthorityRequireAuthority(t, strictRepairMap(contract, "authority"))
	runtimeAuthorityRequireScope(t, strictRepairMap(contract, "scope_constraints"))
	runtimeAuthorityRequireSafety(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	bound := strictRepairMap(contract, "bound_file_sha256")
	if err := strictRepairExactKeys(bound, runtimeAuthorityBoundPaths); err != nil {
		t.Fatal(err)
	}
	for _, path := range runtimeAuthorityBoundPaths {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || windowsRaceV3SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("continuing runtime authority bound file drifted: %s", path)
		}
	}

	runtimeAuthorityValidateAttestation(t, event176GitFileBytes(t, root, bindingRef, runtimeAuthorityAttest))
	guidance := string(event176GitFileBytes(t, root, bindingRef, "AGENTS.md")) + string(event176GitFileBytes(t, root, bindingRef, ".codex/AGENTS.md")) + string(event176GitFileBytes(t, root, bindingRef, governanceDocPath))
	for _, marker := range []string{"PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS", "FAIL_CLOSED_INPUT_LOCK", "Event182 remains unallocated", "source promotion", "public release"} {
		if !strings.Contains(guidance, marker) {
			t.Fatalf("continuing runtime authority governance marker absent: %s", marker)
		}
	}

	if receiptHead == "" {
		return
	}
	receipt, err := strictRepairObject(event176GitFileBytes(t, root, receiptHead, runtimeAuthorityReceipt), runtimeAuthorityReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-continuing-runtime-authority-admission-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || strictRepairBool(receipt, "consumes_event_identity") ||
		strictRepairString(receipt, "predecessor_receipt_head") != runtimeAuthorityPredHead ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != runtimeAuthorityPredHash ||
		!strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "implementation_validation_head") != bindingRef ||
		strictRepairString(receipt, "private_evidence_index_sha256") != runtimeAuthorityIndex ||
		!strictRepairBool(receipt, "ongoing_runtime_authority_admitted") || !strictRepairBool(receipt, "ongoing_until_explicitly_revoked") ||
		strictRepairString(receipt, "phase_e_runtime_status") != "PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS" ||
		strictRepairString(receipt, "phase_f_runtime_status") != "FAIL_CLOSED_INPUT_LOCK" ||
		strictRepairString(receipt, "phase_g_runtime_status") != "RUNTIME_UNKNOWN" ||
		!strictRepairBool(receipt, "event182_authorized") || strictRepairBool(receipt, "event182_allocated") ||
		!strictRepairBool(receipt, "phase_h_authorized") || strictRepairBool(receipt, "production_merge_authorized") ||
		strictRepairBool(receipt, "public_release_authorized") || strictRepairBool(receipt, "source_promotion_authorized") {
		t.Fatal("continuing runtime authority receipt identity or chronology drifted")
	}
	runtimeAuthorityRequireAuthority(t, strictRepairMap(receipt, "authority"))
	runtimeAuthorityRequireScope(t, strictRepairMap(receipt, "scope_constraints"))
	runtimeAuthorityRequireSafety(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))
	run := strictRepairMap(receipt, "implementation_validation_run")
	if err := strictRepairExactKeys(run, []string{"all_required_jobs", "codeql_self_hosted_job_id", "exact_head_quality_job_id", "pull_request_number", "reproducible_windows_and_hardware_job_id", "workflow_run_id"}); err != nil {
		t.Fatal(err)
	}
	if strictRepairString(run, "all_required_jobs") != "PASS" {
		t.Fatal("continuing runtime authority implementation jobs are not PASS")
	}
	for _, key := range []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id"} {
		if strictRepairNumber(run, key) == "0" {
			t.Fatalf("continuing runtime authority run identity absent: %s", key)
		}
	}
	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, runtimeAuthorityImplementationPaths); err != nil {
		t.Fatal(err)
	}
	for _, path := range runtimeAuthorityImplementationPaths {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || windowsRaceV3SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("continuing runtime authority implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, runtimeAuthorityLaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range runtimeAuthorityLaneKeys {
		switch key {
		case "event182_authorized", "ongoing_runtime_authority_admitted", "operational_capacity_consumption_authorized", "phase_e_runtime_passed":
			if !strictRepairBool(lanes, key) {
				t.Fatalf("continuing runtime authority receipt lane is false: %s", key)
			}
		case "phase_f_runtime_pass_claimed", "phase_g_runtime_pass_claimed", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized":
			if strictRepairBool(lanes, key) {
				t.Fatalf("continuing runtime authority receipt lane overstated: %s", key)
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("continuing runtime authority receipt lane %s is not PASS", key)
			}
		}
	}
}

func TestPostEvent181ContinuingRuntimeAuthorityAdmissionV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	for label, item := range map[string]struct {
		raw  []byte
		keys []string
	}{
		"contract":    {event176CapabilityReadFile(t, root, runtimeAuthorityContract), runtimeAuthorityContractKeys},
		"attestation": {event176CapabilityReadFile(t, root, runtimeAuthorityAttest), runtimeAuthorityAttestationKeys},
	} {
		trimmed := bytes.TrimSpace(item.raw)
		duplicate := append([]byte(`{"schema_version":"duplicate",`), trimmed[1:]...)
		if _, err := strictRepairObject(duplicate, item.keys); err == nil {
			t.Fatalf("%s duplicate key was accepted", label)
		}
		unknown := append([]byte(`{"unknown":false,`), trimmed[1:]...)
		if _, err := strictRepairObject(unknown, item.keys); err == nil {
			t.Fatalf("%s unknown field was accepted", label)
		}
	}
	attestationRaw := event176CapabilityReadFile(t, root, runtimeAuthorityAttest)
	for old, keys := range map[string][]string{
		`"authority": {`:         runtimeAuthorityKeys,
		`"scope_constraints": {`: runtimeAuthorityScopeKeys,
		`"safety_boundary": {`:   strictRepairAuthorityKeys,
	} {
		mutated := []byte(strings.Replace(string(attestationRaw), old, old+`"unknown_nested":false,`, 1))
		parsed, err := strictRepairObject(mutated, runtimeAuthorityAttestationKeys)
		if err != nil {
			t.Fatal(err)
		}
		field := strings.TrimSuffix(strings.TrimPrefix(old, `"`), `": {`)
		if err := strictRepairExactKeys(strictRepairMap(parsed, field), keys); err == nil {
			t.Fatalf("%s unknown nested field was accepted", field)
		}
	}
}

func runtimeAuthorityValidateAttestation(t *testing.T, raw []byte) {
	t.Helper()
	object, err := strictRepairObject(raw, runtimeAuthorityAttestationKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(object, "schema_version") != "modops.post-event181-continuing-runtime-authority-admission-attestation.v1" ||
		strictRepairString(object, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_CONTINUING_RUNTIME_AUTHORITY_ADMISSION_V1" ||
		strictRepairString(object, "status") != "ONGOING_BOUNDED_RUNTIME_AUTHORITY_ADMITTED_PHASE_F_INPUT_LOCK_FAIL_CLOSED" ||
		!strictRepairBool(object, "development_only") || strictRepairBool(object, "consumes_event_identity") ||
		!strictRepairBool(object, "ongoing_until_explicitly_revoked") ||
		strictRepairString(object, "authority_source") != "latest explicit user authorization in the active managed Codex task" ||
		strictRepairString(object, "private_evidence_index_sha256") != runtimeAuthorityIndex ||
		strictRepairNumber(object, "private_evidence_index_entry_count") != "4" ||
		!strictRepairBool(object, "private_evidence_retained_outside_repository") ||
		strictRepairBool(object, "production_merge_authorized") || strictRepairBool(object, "public_release_authorized") || strictRepairBool(object, "source_promotion_authorized") {
		t.Fatal("continuing runtime authority attestation classification drifted")
	}
	phase := strictRepairMap(object, "phase_status")
	if err := strictRepairExactKeys(phase, []string{"event182", "phase_e", "phase_f", "phase_g", "phase_h"}); err != nil {
		t.Fatal(err)
	}
	if strictRepairString(phase, "event182") != "AUTHORIZED_NOT_YET_ALLOCATED" ||
		strictRepairString(phase, "phase_e") != "PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS" ||
		strictRepairString(phase, "phase_f") != "FAIL_CLOSED_INPUT_LOCK" ||
		strictRepairString(phase, "phase_g") != "NOT_STARTED_REAL_RUNTIME" ||
		strictRepairString(phase, "phase_h") != "AUTHORIZED_NOT_STARTED" {
		t.Fatal("continuing runtime authority phase status drifted")
	}
	runtimeAuthorityRequireAuthority(t, strictRepairMap(object, "authority"))
	runtimeAuthorityRequireScope(t, strictRepairMap(object, "scope_constraints"))
	runtimeAuthorityRequireSafety(t, strictRepairMap(object, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(object, "public_release_boundary"))
	lower := strings.ToLower(string(raw))
	for _, forbidden := range []string{`c:\\users`, `e:\\`, "moon9", "skyrim-modops-codex-workspace", "always7895"} {
		if strings.Contains(lower, forbidden) {
			t.Fatalf("sanitized runtime authority attestation leaked a private marker: %s", forbidden)
		}
	}
}

func runtimeAuthorityRequireAuthority(t *testing.T, object map[string]any) {
	t.Helper()
	if err := strictRepairExactKeys(object, runtimeAuthorityKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range runtimeAuthorityKeys {
		want := key != "main_modification" && key != "production_merge" && key != "public_release"
		if strictRepairBool(object, key) != want {
			t.Fatalf("continuing runtime authority %s = %t, want %t", key, strictRepairBool(object, key), want)
		}
	}
}

func runtimeAuthorityRequireScope(t *testing.T, object map[string]any) {
	t.Helper()
	if err := strictRepairExactKeys(object, runtimeAuthorityScopeKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range runtimeAuthorityScopeKeys {
		want := key == "ambiguous_runtime_acknowledgement_fails_closed" || key == "isolation_preferred" || key == "managed_workspace_or_explicitly_scoped_local_runtime_only" || key == "rollback_evidence_required"
		if strictRepairBool(object, key) != want {
			t.Fatalf("continuing runtime scope %s = %t, want %t", key, strictRepairBool(object, key), want)
		}
	}
}

func runtimeAuthorityRequireSafety(t *testing.T, object map[string]any) {
	t.Helper()
	if err := strictRepairExactKeys(object, strictRepairAuthorityKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range strictRepairAuthorityKeys {
		want := key != "automatic_mod_deletion_authorized" && key != "cloud_automatic_invocation_authorized" && key != "formal_profile_write_authorized" && key != "production_merge_authorized" && key != "public_release_authorized" && key != "source_promotion_authorized"
		if strictRepairBool(object, key) != want {
			t.Fatalf("continuing runtime safety boundary %s = %t, want %t", key, strictRepairBool(object, key), want)
		}
	}
}

func runtimeAuthorityTopology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	if windowsRaceV3SHA256(event176CapabilityReadFile(t, root, runtimeAuthorityPred)) != runtimeAuthorityPredHash {
		t.Fatal("continuing runtime authority predecessor receipt bytes drifted")
	}
	predParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", runtimeAuthorityPredHead))
	if len(predParents) != 2 || predParents[1] != runtimeAuthorityPredImpl {
		t.Fatal("continuing runtime authority predecessor topology drifted")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", runtimeAuthorityPredImpl, runtimeAuthorityPredHead)); len(delta) != 1 || delta[0] != runtimeAuthorityPred {
		t.Fatal("continuing runtime authority predecessor is not receipt-only")
	}
	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", runtimeAuthorityWorkflow))
	if len(workflowTouch) != 1 {
		t.Fatalf("continuing runtime authority workflow introduction count = %d", len(workflowTouch))
	}
	routing = workflowTouch[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != runtimeAuthorityPredHead {
		t.Fatal("continuing runtime authority routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", runtimeAuthorityPredHead, routing)); len(delta) != 1 || delta[0] != runtimeAuthorityWorkflow {
		t.Fatal("continuing runtime authority routing is not workflow-only")
	}
	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", runtimeAuthorityReceipt))
	if len(receiptTouch) > 1 {
		t.Fatal("continuing runtime authority receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouch) == 1 {
		receiptHead = receiptTouch[0]
		receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(receiptParents) != 2 {
			t.Fatal("continuing runtime authority receipt must have exactly one parent")
		}
		bindingRef = receiptParents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != runtimeAuthorityReceipt {
			t.Fatal("continuing runtime authority receipt is not receipt-only")
		}
	}
	implParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(implParents) != 2 || implParents[1] != routing {
		t.Fatal("continuing runtime authority implementation is not one direct routing child")
	}
	implDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(implDelta)
	want := append([]string(nil), runtimeAuthorityImplementationPaths...)
	sort.Strings(want)
	if !reflect.DeepEqual(implDelta, want) {
		t.Fatalf("continuing runtime authority implementation delta = %v, want %v", implDelta, want)
	}
	return routing, bindingRef, receiptHead
}
