package projectgovernance

import (
	"bytes"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	phaseFRuntimeContract = "config/post-event181-phase-f-real-runtime-qualification-v1-contract.json"
	phaseFRuntimeAttest   = "config/post-event181-phase-f-real-runtime-qualification-v1-attestation.json"
	phaseFRuntimeReceipt  = "config/post-event181-phase-f-real-runtime-qualification-v1-validation-receipt.json"
	phaseFRuntimeWorkflow = ".github/workflows/pr-post-event181-phase-f-real-runtime-qualification-v1-self-hosted-validation.yml"
	phaseFRuntimeTest     = "internal/projectgovernance/post_event181_phase_f_real_runtime_qualification_v1_test.go"
	phaseFRuntimePred     = "config/post-event181-continuing-runtime-authority-admission-v1-validation-receipt.json"
	phaseFRuntimePredHead = "032753d4a8d81e4932ef0478f277dea2f61f1ccb"
	phaseFRuntimePredImpl = "c96b59f22dfb566e9efec046f32d20ff63a7723d"
	phaseFRuntimePredHash = "5F8639341AFD6CB5DB833CB8AFADEC5D3931B9767DEEA7F681293361D702126A"
	phaseFRuntimeIndex    = "99504FE018167F5FCCFA149939FE2794D42B417F8EF403DBC71D12F8E04D4D49"
)

var phaseFRuntimeImplementationPaths = []string{
	".codex/AGENTS.md",
	"AGENTS.md",
	phaseFRuntimeAttest,
	phaseFRuntimeContract,
	"docs/PROJECT_GOVERNANCE.md",
	phaseFRuntimeTest,
}

var phaseFRuntimeBoundPaths = []string{
	phaseFRuntimeWorkflow,
	".codex/AGENTS.md",
	"AGENTS.md",
	phaseFRuntimeAttest,
	"docs/PROJECT_GOVERNANCE.md",
	phaseFRuntimeTest,
}

var phaseFRuntimeContractKeys = strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_path predecessor_receipt_sha256 workflow_path attestation_path governance_test_path governance_document_path agent_instruction_paths implementation_paths bound_file_sha256 private_evidence_index_sha256 private_evidence_index_entry_count private_evidence_retained_outside_repository ongoing_runtime_authority_admitted ongoing_until_explicitly_revoked phase_e_runtime_status phase_f_runtime_status phase_g_runtime_status event182_authorized event182_allocated phase_h_authorized duplicate_key_rejection_required strict_unknown_field_rejection_required missing_field_rejection_required exact_contract_top_level_fields_required exact_attestation_top_level_fields_required exact_receipt_top_level_fields_required exact_validation_lanes_required exact_safety_boundary_required exact_scope_constraints_required historical_receipt_immutability_required full_repository_regression_required go_mod_verify_required go_vet_required utf8_secret_scan_required utf16_secret_scan_required windows_race_required reproducible_windows_runtime_identity_required read_only_hardware_validation_required self_hosted_codeql_sarif_required receipt_only_child_required receipt_head_revalidation_required production_merge_authorized public_release_authorized source_promotion_authorized authority scope_constraints public_release_boundary safety_boundary")

var phaseFRuntimeAttestationKeys = strings.Fields("schema_version scope status development_only consumes_event_identity ongoing_until_explicitly_revoked authority_source private_evidence_index_sha256 private_evidence_index_entry_count private_evidence_retained_outside_repository phase_status authority scope_constraints production_merge_authorized public_release_authorized source_promotion_authorized public_release_boundary safety_boundary")

var phaseFRuntimeReceiptKeys = strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_sha256 non_self_validating_receipt implementation_validation_completed_before_receipt_creation receipt_commit_validates_itself receipt_containing_head_requires_independent_revalidation implementation_validation_head implementation_validation_run implementation_file_sha256 validation_lanes private_evidence_index_sha256 ongoing_runtime_authority_admitted ongoing_until_explicitly_revoked phase_e_runtime_status phase_f_runtime_status phase_g_runtime_status event182_authorized event182_allocated phase_h_authorized production_merge_authorized public_release_authorized source_promotion_authorized authority scope_constraints public_release_boundary safety_boundary")

var phaseFRuntimeLaneKeys = strings.Fields("authority_admission baseline_log_fault_disclosure canonical_formatting clean_tree codeql_sarif duplicate_key_rejection event182_authorized event182_not_allocated exact_attestation_top_level_fields exact_contract_top_level_fields exact_head_checkout exact_receipt_top_level_fields exact_safety_boundary exact_scope_constraints exact_validation_lanes full_repository_regression_without_receipt_test_skips go_mod_verify go_vet historical_receipt_immutability implementation_first missing_field_rejection ongoing_runtime_authority_admitted operational_capacity_consumption_authorized phase_f_private_evidence_replay phase_f_prior_input_lock_failure_preserved phase_f_runtime_pass_claimed phase_f_runtime_passed phase_g_runtime_pass_claimed predecessor_receipt_continuity production_merge_authorized public_release_authorized read_only_hardware_validation receipt_only_child reproducible_windows_runtime_identity source_promotion_authorized strict_unknown_field_rejection utf16_secret_scan utf8_secret_scan windows_race zero_step_or_startup_failure_not_pass")

var phaseFRuntimeKeys = strings.Fields("automated_input dependency_installation event182 game_mo2_skse_ck_papyrus_access_and_launch isolated_profile_and_save main_modification ongoing_until_explicitly_revoked operational_capacity_consumption phase_e_runtime phase_f_runtime phase_g_runtime phase_h process_termination production_merge public_release repository_branch_commit_pr_workflow_actions reversible_mutation runtime_capture_and_logs")

var phaseFRuntimeScopeKeys = strings.Fields("ambiguous_runtime_acknowledgement_fails_closed credential_entry_authorized destructive_branch_cleanup_authorized formal_profile_write_authorized historical_receipt_rewrite_authorized isolation_preferred main_modification_authorized managed_workspace_or_explicitly_scoped_local_runtime_only production_environment_promotion_authorized protected_source_profile_mutation_authorized rollback_evidence_required unrelated_cloud_provider_invocation_authorized")

func TestPostEvent181PhaseFRealRuntimeQualificationV1ContractAndOptionalReceipt(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	_, bindingRef, receiptHead := phaseFRuntimeTopology(t, root)

	contract, err := strictRepairObject(event176GitFileBytes(t, root, bindingRef, phaseFRuntimeContract), phaseFRuntimeContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(contract, "schema_version") != "modops.post-event181-phase-f-real-runtime-qualification-contract.v1" ||
		strictRepairString(contract, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_F_REAL_RUNTIME_QUALIFICATION_V1" ||
		strictRepairString(contract, "status") != "LOCAL_CANDIDATE_REQUIRED_JOBS_PENDING" ||
		!strictRepairBool(contract, "development_only") || strictRepairBool(contract, "consumes_event_identity") ||
		!strictRepairBool(contract, "ongoing_runtime_authority_admitted") || !strictRepairBool(contract, "ongoing_until_explicitly_revoked") ||
		strictRepairString(contract, "phase_e_runtime_status") != "PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS" ||
		strictRepairString(contract, "phase_f_runtime_status") != "PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS" ||
		strictRepairString(contract, "phase_g_runtime_status") != "PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP" ||
		!strictRepairBool(contract, "event182_authorized") || strictRepairBool(contract, "event182_allocated") ||
		!strictRepairBool(contract, "phase_h_authorized") || strictRepairBool(contract, "production_merge_authorized") ||
		strictRepairBool(contract, "public_release_authorized") || strictRepairBool(contract, "source_promotion_authorized") ||
		strictRepairString(contract, "private_evidence_index_sha256") != phaseFRuntimeIndex ||
		strictRepairNumber(contract, "private_evidence_index_entry_count") != "9" ||
		!strictRepairBool(contract, "private_evidence_retained_outside_repository") {
		t.Fatal("Phase F real runtime qualification contract identity or classification drifted")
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
			t.Fatalf("Phase F real runtime qualification control disabled: %s", key)
		}
	}
	if strictRepairString(contract, "predecessor_receipt_head") != phaseFRuntimePredHead ||
		strictRepairString(contract, "predecessor_receipt_path") != phaseFRuntimePred ||
		strictRepairString(contract, "predecessor_receipt_sha256") != phaseFRuntimePredHash ||
		strictRepairString(contract, "workflow_path") != phaseFRuntimeWorkflow ||
		strictRepairString(contract, "attestation_path") != phaseFRuntimeAttest ||
		strictRepairString(contract, "governance_test_path") != phaseFRuntimeTest ||
		strictRepairString(contract, "governance_document_path") != governanceDocPath {
		t.Fatal("Phase F real runtime qualification path or predecessor binding drifted")
	}
	if windowsRaceV3SHA256(event176CapabilityReadFile(t, root, phaseFRuntimePred)) != phaseFRuntimePredHash {
		t.Fatal("Phase F real runtime qualification predecessor receipt bytes drifted")
	}
	if got := event176NonOverlapStrings(t, contract, "agent_instruction_paths"); !reflect.DeepEqual(got, []string{".codex/AGENTS.md", "AGENTS.md"}) {
		t.Fatalf("agent instruction paths = %v", got)
	}
	if got := event176NonOverlapStrings(t, contract, "implementation_paths"); !reflect.DeepEqual(got, phaseFRuntimeImplementationPaths) {
		t.Fatalf("implementation paths = %v", got)
	}
	phaseFRuntimeRequireAuthority(t, strictRepairMap(contract, "authority"))
	phaseFRuntimeRequireScope(t, strictRepairMap(contract, "scope_constraints"))
	phaseFRuntimeRequireSafety(t, strictRepairMap(contract, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(contract, "public_release_boundary"))
	bound := strictRepairMap(contract, "bound_file_sha256")
	if err := strictRepairExactKeys(bound, phaseFRuntimeBoundPaths); err != nil {
		t.Fatal(err)
	}
	for _, path := range phaseFRuntimeBoundPaths {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || windowsRaceV3SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("Phase F real runtime qualification bound file drifted: %s", path)
		}
	}

	phaseFRuntimeValidateAttestation(t, event176GitFileBytes(t, root, bindingRef, phaseFRuntimeAttest))
	guidance := string(event176GitFileBytes(t, root, bindingRef, "AGENTS.md")) + string(event176GitFileBytes(t, root, bindingRef, ".codex/AGENTS.md")) + string(event176GitFileBytes(t, root, bindingRef, governanceDocPath))
	for _, marker := range []string{"Phase F now has private real-runtime evidence classified `PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS`", "PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP", "Event182 remains unallocated", "source promotion", "public release"} {
		if !strings.Contains(guidance, marker) {
			t.Fatalf("Phase F real runtime qualification governance marker absent: %s", marker)
		}
	}

	if receiptHead == "" {
		return
	}
	receipt, err := strictRepairObject(event176GitFileBytes(t, root, receiptHead, phaseFRuntimeReceipt), phaseFRuntimeReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(receipt, "schema_version") != "modops.post-event181-phase-f-real-runtime-qualification-validation-receipt.v1" ||
		strictRepairString(receipt, "scope") != strictRepairString(contract, "scope") ||
		strictRepairString(receipt, "status") != "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(receipt, "development_only") || strictRepairBool(receipt, "consumes_event_identity") ||
		strictRepairString(receipt, "predecessor_receipt_head") != phaseFRuntimePredHead ||
		strictRepairString(receipt, "predecessor_receipt_sha256") != phaseFRuntimePredHash ||
		!strictRepairBool(receipt, "non_self_validating_receipt") ||
		!strictRepairBool(receipt, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(receipt, "receipt_commit_validates_itself") ||
		!strictRepairBool(receipt, "receipt_containing_head_requires_independent_revalidation") ||
		strictRepairString(receipt, "implementation_validation_head") != bindingRef ||
		strictRepairString(receipt, "private_evidence_index_sha256") != phaseFRuntimeIndex ||
		!strictRepairBool(receipt, "ongoing_runtime_authority_admitted") || !strictRepairBool(receipt, "ongoing_until_explicitly_revoked") ||
		strictRepairString(receipt, "phase_e_runtime_status") != "PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS" ||
		strictRepairString(receipt, "phase_f_runtime_status") != "PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS" ||
		strictRepairString(receipt, "phase_g_runtime_status") != "PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP" ||
		!strictRepairBool(receipt, "event182_authorized") || strictRepairBool(receipt, "event182_allocated") ||
		!strictRepairBool(receipt, "phase_h_authorized") || strictRepairBool(receipt, "production_merge_authorized") ||
		strictRepairBool(receipt, "public_release_authorized") || strictRepairBool(receipt, "source_promotion_authorized") {
		t.Fatal("Phase F real runtime qualification receipt identity or chronology drifted")
	}
	phaseFRuntimeRequireAuthority(t, strictRepairMap(receipt, "authority"))
	phaseFRuntimeRequireScope(t, strictRepairMap(receipt, "scope_constraints"))
	phaseFRuntimeRequireSafety(t, strictRepairMap(receipt, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(receipt, "public_release_boundary"))
	run := strictRepairMap(receipt, "implementation_validation_run")
	if err := strictRepairExactKeys(run, []string{"all_required_jobs", "codeql_self_hosted_job_id", "exact_head_quality_job_id", "pull_request_number", "reproducible_windows_and_hardware_job_id", "workflow_run_id"}); err != nil {
		t.Fatal(err)
	}
	if strictRepairString(run, "all_required_jobs") != "PASS" {
		t.Fatal("Phase F real runtime qualification implementation jobs are not PASS")
	}
	for _, key := range []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id"} {
		if strictRepairNumber(run, key) == "0" {
			t.Fatalf("Phase F real runtime qualification run identity absent: %s", key)
		}
	}
	files := strictRepairMap(receipt, "implementation_file_sha256")
	if err := strictRepairExactKeys(files, phaseFRuntimeImplementationPaths); err != nil {
		t.Fatal(err)
	}
	for _, path := range phaseFRuntimeImplementationPaths {
		want := strictRepairString(files, path)
		if !event176CapabilityValidSHA256(want) || windowsRaceV3SHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("Phase F real runtime qualification implementation binding drifted: %s", path)
		}
	}
	lanes := strictRepairMap(receipt, "validation_lanes")
	if err := strictRepairExactKeys(lanes, phaseFRuntimeLaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range phaseFRuntimeLaneKeys {
		switch key {
		case "event182_authorized", "ongoing_runtime_authority_admitted", "operational_capacity_consumption_authorized", "phase_f_runtime_pass_claimed", "phase_f_runtime_passed":
			if !strictRepairBool(lanes, key) {
				t.Fatalf("Phase F real runtime qualification receipt lane is false: %s", key)
			}
		case "phase_g_runtime_pass_claimed", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized":
			if strictRepairBool(lanes, key) {
				t.Fatalf("Phase F real runtime qualification receipt lane overstated: %s", key)
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("Phase F real runtime qualification receipt lane %s is not PASS", key)
			}
		}
	}
}

func TestPostEvent181PhaseFRealRuntimeQualificationV1RejectsMalformedJSON(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	for label, item := range map[string]struct {
		raw  []byte
		keys []string
	}{
		"contract":    {event176CapabilityReadFile(t, root, phaseFRuntimeContract), phaseFRuntimeContractKeys},
		"attestation": {event176CapabilityReadFile(t, root, phaseFRuntimeAttest), phaseFRuntimeAttestationKeys},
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
		missing := bytes.Replace(trimmed, []byte(`"development_only": true,`), nil, 1)
		if _, err := strictRepairObject(missing, item.keys); err == nil {
			t.Fatalf("%s missing field was accepted", label)
		}
	}
	attestationRaw := event176CapabilityReadFile(t, root, phaseFRuntimeAttest)
	nestedDuplicate := []byte(strings.Replace(string(attestationRaw), `"runtime_launch_authorized": true,`, `"runtime_launch_authorized": false,"runtime_launch_authorized": true,`, 1))
	if _, err := strictRepairObject(nestedDuplicate, phaseFRuntimeAttestationKeys); err == nil {
		t.Fatal("attestation nested duplicate field was accepted")
	}
	for old, keys := range map[string][]string{
		`"authority": {`:         phaseFRuntimeKeys,
		`"scope_constraints": {`: phaseFRuntimeScopeKeys,
		`"safety_boundary": {`:   strictRepairAuthorityKeys,
	} {
		mutated := []byte(strings.Replace(string(attestationRaw), old, old+`"unknown_nested":false,`, 1))
		parsed, err := strictRepairObject(mutated, phaseFRuntimeAttestationKeys)
		if err != nil {
			t.Fatal(err)
		}
		field := strings.TrimSuffix(strings.TrimPrefix(old, `"`), `": {`)
		if err := strictRepairExactKeys(strictRepairMap(parsed, field), keys); err == nil {
			t.Fatalf("%s unknown nested field was accepted", field)
		}
	}
}

func phaseFRuntimeValidateAttestation(t *testing.T, raw []byte) {
	t.Helper()
	object, err := strictRepairObject(raw, phaseFRuntimeAttestationKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(object, "schema_version") != "modops.post-event181-phase-f-real-runtime-qualification-attestation.v1" ||
		strictRepairString(object, "scope") != "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_F_REAL_RUNTIME_QUALIFICATION_V1" ||
		strictRepairString(object, "status") != "PHASE_F_REAL_RUNTIME_PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS" ||
		!strictRepairBool(object, "development_only") || strictRepairBool(object, "consumes_event_identity") ||
		!strictRepairBool(object, "ongoing_until_explicitly_revoked") ||
		strictRepairString(object, "authority_source") != "latest explicit user authorization in the active managed Codex task" ||
		strictRepairString(object, "private_evidence_index_sha256") != phaseFRuntimeIndex ||
		strictRepairNumber(object, "private_evidence_index_entry_count") != "9" ||
		!strictRepairBool(object, "private_evidence_retained_outside_repository") ||
		strictRepairBool(object, "production_merge_authorized") || strictRepairBool(object, "public_release_authorized") || strictRepairBool(object, "source_promotion_authorized") {
		t.Fatal("Phase F real runtime qualification attestation classification drifted")
	}
	phase := strictRepairMap(object, "phase_status")
	if err := strictRepairExactKeys(phase, []string{"event182", "phase_e", "phase_f", "phase_g", "phase_h"}); err != nil {
		t.Fatal(err)
	}
	if strictRepairString(phase, "event182") != "AUTHORIZED_NOT_YET_ALLOCATED" ||
		strictRepairString(phase, "phase_e") != "PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS" ||
		strictRepairString(phase, "phase_f") != "PASS_WITH_DISCLOSED_BASELINE_LOG_FAULTS" ||
		strictRepairString(phase, "phase_g") != "PARTIAL_PASS_FAIL_CLOSED_BUDGET_INSTRUMENTATION_GAP" ||
		strictRepairString(phase, "phase_h") != "AUTHORIZED_NOT_STARTED" {
		t.Fatal("Phase F real runtime qualification phase status drifted")
	}
	phaseFRuntimeRequireAuthority(t, strictRepairMap(object, "authority"))
	phaseFRuntimeRequireScope(t, strictRepairMap(object, "scope_constraints"))
	phaseFRuntimeRequireSafety(t, strictRepairMap(object, "safety_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(object, "public_release_boundary"))
	lower := strings.ToLower(string(raw))
	for _, forbidden := range []string{`c:\\users`, `e:\\`, "moon9", "skyrim-modops-codex-workspace", "always7895"} {
		if strings.Contains(lower, forbidden) {
			t.Fatalf("sanitized runtime authority attestation leaked a private marker: %s", forbidden)
		}
	}
}

func phaseFRuntimeRequireAuthority(t *testing.T, object map[string]any) {
	t.Helper()
	if err := strictRepairExactKeys(object, phaseFRuntimeKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range phaseFRuntimeKeys {
		want := key != "main_modification" && key != "production_merge" && key != "public_release"
		if strictRepairBool(object, key) != want {
			t.Fatalf("Phase F real runtime qualification %s = %t, want %t", key, strictRepairBool(object, key), want)
		}
	}
}

func phaseFRuntimeRequireScope(t *testing.T, object map[string]any) {
	t.Helper()
	if err := strictRepairExactKeys(object, phaseFRuntimeScopeKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range phaseFRuntimeScopeKeys {
		want := key == "ambiguous_runtime_acknowledgement_fails_closed" || key == "isolation_preferred" || key == "managed_workspace_or_explicitly_scoped_local_runtime_only" || key == "rollback_evidence_required"
		if strictRepairBool(object, key) != want {
			t.Fatalf("Phase F real runtime qualification scope %s = %t, want %t", key, strictRepairBool(object, key), want)
		}
	}
}

func phaseFRuntimeRequireSafety(t *testing.T, object map[string]any) {
	t.Helper()
	if err := strictRepairExactKeys(object, strictRepairAuthorityKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range strictRepairAuthorityKeys {
		want := key != "automatic_mod_deletion_authorized" && key != "cloud_automatic_invocation_authorized" && key != "formal_profile_write_authorized" && key != "production_merge_authorized" && key != "public_release_authorized" && key != "source_promotion_authorized"
		if strictRepairBool(object, key) != want {
			t.Fatalf("Phase F real runtime qualification safety boundary %s = %t, want %t", key, strictRepairBool(object, key), want)
		}
	}
}

func phaseFRuntimeTopology(t *testing.T, root string) (routing, bindingRef, receiptHead string) {
	t.Helper()
	if windowsRaceV3SHA256(event176CapabilityReadFile(t, root, phaseFRuntimePred)) != phaseFRuntimePredHash {
		t.Fatal("Phase F real runtime qualification predecessor receipt bytes drifted")
	}
	predParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", phaseFRuntimePredHead))
	if len(predParents) != 2 || predParents[1] != phaseFRuntimePredImpl {
		t.Fatal("Phase F real runtime qualification predecessor topology drifted")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", phaseFRuntimePredImpl, phaseFRuntimePredHead)); len(delta) != 1 || delta[0] != phaseFRuntimePred {
		t.Fatal("Phase F real runtime qualification predecessor is not receipt-only")
	}
	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", phaseFRuntimeWorkflow))
	if len(workflowTouch) != 1 {
		t.Fatalf("Phase F real runtime qualification workflow introduction count = %d", len(workflowTouch))
	}
	routing = workflowTouch[0]
	routingParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(routingParents) != 2 || routingParents[1] != phaseFRuntimePredHead {
		t.Fatal("Phase F real runtime qualification routing is not a direct predecessor child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", phaseFRuntimePredHead, routing)); len(delta) != 1 || delta[0] != phaseFRuntimeWorkflow {
		t.Fatal("Phase F real runtime qualification routing is not workflow-only")
	}
	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", phaseFRuntimeReceipt))
	if len(receiptTouch) > 1 {
		t.Fatal("Phase F real runtime qualification receipt introduction is not unique")
	}
	bindingRef = "HEAD"
	if len(receiptTouch) == 1 {
		receiptHead = receiptTouch[0]
		receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptHead))
		if len(receiptParents) != 2 {
			t.Fatal("Phase F real runtime qualification receipt must have exactly one parent")
		}
		bindingRef = receiptParents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptHead)); len(delta) != 1 || delta[0] != phaseFRuntimeReceipt {
			t.Fatal("Phase F real runtime qualification receipt is not receipt-only")
		}
	}
	implParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", bindingRef))
	if len(implParents) != 2 || implParents[1] != routing {
		t.Fatal("Phase F real runtime qualification implementation is not one direct routing child")
	}
	implDelta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", routing, bindingRef))
	sort.Strings(implDelta)
	want := append([]string(nil), phaseFRuntimeImplementationPaths...)
	sort.Strings(want)
	if !reflect.DeepEqual(implDelta, want) {
		t.Fatalf("Phase F real runtime qualification implementation delta = %v, want %v", implDelta, want)
	}
	return routing, bindingRef, receiptHead
}
