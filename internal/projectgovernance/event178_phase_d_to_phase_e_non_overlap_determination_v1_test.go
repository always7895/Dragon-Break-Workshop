package projectgovernance

import (
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

const (
	event178PhaseENonOverlapContractPath  = "config/event178-phase-d-to-phase-e-non-overlap-determination-v1-contract.json"
	event178PhaseENonOverlapReceiptPath   = "config/event178-phase-d-to-phase-e-non-overlap-determination-v1-validation-receipt.json"
	event178PhaseEWorkflowPath            = ".github/workflows/pr-event178-phase-d-to-phase-e-non-overlap-determination-v1-self-hosted-validation.yml"
	event178PhaseEPredecessorReceiptPath  = "config/event178-mcm-config-adapter-engine-implementation-v2-validation-receipt.json"
	event178PhaseEPredecessorContractPath = "config/event178-mcm-config-adapter-engine-implementation-v2-contract.json"
	event178PhaseETestPath                = "internal/projectgovernance/event178_phase_d_to_phase_e_non_overlap_determination_v1_test.go"
)

func TestEvent178PhaseDToPhaseENonOverlapDeterminationV1Contract(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event178PhaseENonOverlapContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)
	event176NonOverlapKeys(t, m, []string{
		"schema_version", "event", "successor_event", "scope", "development_only", "determination_only",
		"predecessor_receipt_path", "predecessor_receipt_sha256", "predecessor_implementation_contract_path", "predecessor_implementation_contract_sha256",
		"phase_b_real_local_capability_evidence_status", "phase_b_real_local_capability_evidence_required_before_runtime_qualification",
		"phase_b_missing_evidence_may_not_be_promoted_by_static_evidence", "phase_c_runtime_evidence_status", "phase_c_runtime_evidence_may_not_be_promoted_by_static_evidence",
		"phase_d_runtime_evidence_status", "phase_d_model_scope", "phase_d_runtime_evidence_may_not_be_promoted_by_static_evidence",
		"phase_e_scope", "phase_e_model_only", "phase_e_synthetic_or_isolated_fixtures_only", "phase_e_consumes_real_runtime_evidence",
		"phase_e_can_proceed_to_model_only_allocation_without_runtime_authorization", "phase_e_runtime_evidence_default", "phase_e_missing_runtime_authorization_outcome",
		"phase_e_runtime_launch_authorized", "phase_e_game_or_mo2_execution_authorized", "phase_e_filesystem_or_save_mutation_authorized",
		"phase_e_process_termination_authorized", "phase_e_ui_input_authorized", "phase_e_runtime_capture_authorized", "phase_e_required_semantics",
		"phase_e_prohibited_actions", "event179_allocation_allowed_after_independent_revalidation", "event179_allocation_must_remain_model_only",
		"event179_may_claim_runtime_authorization_or_runtime_evidence", "workflow_path", "bound_file_sha256", "receipt_binding", "public_release_boundary", "safety_boundary",
	})
	if event176NonOverlapString(t, m, "schema_version") != "modops.event178-phase-d-to-phase-e-non-overlap-determination-contract.v1" ||
		event176NonOverlapInt(t, m, "event") != 178 ||
		event176NonOverlapInt(t, m, "successor_event") != 179 ||
		event176NonOverlapString(t, m, "scope") != "DEVELOPMENT_ONLY_EVENT178_PHASE_D_TO_PHASE_E_NON_OVERLAP_DETERMINATION" ||
		!event176NonOverlapBool(t, m, "development_only") ||
		!event176NonOverlapBool(t, m, "determination_only") {
		t.Fatal("non-overlap determination identity is invalid")
	}
	if event176NonOverlapString(t, m, "predecessor_receipt_path") != event178PhaseEPredecessorReceiptPath ||
		event176NonOverlapString(t, m, "predecessor_receipt_sha256") != "1C220C4C71A7CA62CD9B32594CF18F494EA2EBE0F5B71D0989B78F1F219CDC0B" ||
		event176NonOverlapString(t, m, "predecessor_implementation_contract_path") != event178PhaseEPredecessorContractPath ||
		event176NonOverlapString(t, m, "predecessor_implementation_contract_sha256") != "C7E278EE3F3E499ABCDF3338B5C39B129745301401DE473185BC742482AEA8FF" {
		t.Fatal("predecessor byte binding is invalid")
	}
	for p, k := range map[string]string{
		event178PhaseEPredecessorReceiptPath:  "predecessor_receipt_sha256",
		event178PhaseEPredecessorContractPath: "predecessor_implementation_contract_sha256",
	} {
		if event176CapabilitySHA256(event176CapabilityReadFile(t, root, p)) != event176NonOverlapString(t, m, k) {
			t.Fatalf("predecessor bytes drifted: %s", p)
		}
	}
	pred := event176NonOverlapObject(t, event176CapabilityReadFile(t, root, event178PhaseEPredecessorReceiptPath))
	lanes := event176NonOverlapMap(t, pred, "validation_lanes")
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_c_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_d_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_d_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_ui_or_write_authority_granted") {
		t.Fatal("predecessor runtime evidence boundary drifted")
	}
	if event176NonOverlapString(t, m, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		!event176NonOverlapBool(t, m, "phase_b_real_local_capability_evidence_required_before_runtime_qualification") ||
		!event176NonOverlapBool(t, m, "phase_b_missing_evidence_may_not_be_promoted_by_static_evidence") ||
		event176NonOverlapString(t, m, "phase_c_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		!event176NonOverlapBool(t, m, "phase_c_runtime_evidence_may_not_be_promoted_by_static_evidence") ||
		event176NonOverlapString(t, m, "phase_d_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_d_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		!event176NonOverlapBool(t, m, "phase_d_runtime_evidence_may_not_be_promoted_by_static_evidence") {
		t.Fatal("missing Phase B/C/D runtime evidence is being substituted")
	}
	if event176NonOverlapString(t, m, "phase_e_scope") != "ISOLATED_GAME_CANARY_SUPERVISOR_PLAN_AND_SYNTHETIC_MODEL_ONLY" ||
		!event176NonOverlapBool(t, m, "phase_e_model_only") ||
		!event176NonOverlapBool(t, m, "phase_e_synthetic_or_isolated_fixtures_only") ||
		event176NonOverlapBool(t, m, "phase_e_consumes_real_runtime_evidence") ||
		!event176NonOverlapBool(t, m, "phase_e_can_proceed_to_model_only_allocation_without_runtime_authorization") ||
		event176NonOverlapString(t, m, "phase_e_runtime_evidence_default") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_e_missing_runtime_authorization_outcome") != "EXTERNAL_AUTHORIZATION_REQUIRED" ||
		event176NonOverlapBool(t, m, "phase_e_runtime_launch_authorized") ||
		event176NonOverlapBool(t, m, "phase_e_game_or_mo2_execution_authorized") ||
		event176NonOverlapBool(t, m, "phase_e_filesystem_or_save_mutation_authorized") ||
		event176NonOverlapBool(t, m, "phase_e_process_termination_authorized") ||
		event176NonOverlapBool(t, m, "phase_e_ui_input_authorized") ||
		event176NonOverlapBool(t, m, "phase_e_runtime_capture_authorized") {
		t.Fatal("Phase E model-only boundary is invalid")
	}
	wantSemantics := []string{
		"disposable_profile_and_save_namespace_contract",
		"exclusive_transaction_and_process_tree_ownership",
		"fixed_window_display_input_context_binding",
		"skse_skyui_mcm_registration_wait_model",
		"bounded_timeout_retry_budget",
		"unexpected_dialog_focus_loss_and_protected_dialog_abort",
		"credential_eula_login_and_cloud_conflict_abort",
		"privacy_redacted_game_client_capture_plan",
		"protected_profile_and_real_save_no_drift_pre_post_manifest",
		"cloud_save_detection_fail_closed",
		"safe_shutdown_current_transaction_only",
		"rollback_and_replay_safety",
		"deterministic_receipt_plan",
		"multiple_independent_runtime_pass_signals_required",
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "phase_e_required_semantics"), wantSemantics) {
		t.Fatal("Phase E required semantics drifted")
	}
	wantProhibited := []string{
		"GAME_LAUNCH",
		"MO2_LAUNCH",
		"SKSE_LAUNCH",
		"UI_INPUT",
		"RUNTIME_SCREENSHOT_CAPTURE",
		"RUNTIME_LOG_CAPTURE",
		"SAVE_OR_COSAVE_WRITE",
		"PROCESS_TERMINATION",
		"CLOUD_INTERACTION",
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "phase_e_prohibited_actions"), wantProhibited) {
		t.Fatal("Phase E prohibited-action set drifted")
	}
	if !event176NonOverlapBool(t, m, "event179_allocation_allowed_after_independent_revalidation") ||
		!event176NonOverlapBool(t, m, "event179_allocation_must_remain_model_only") ||
		event176NonOverlapBool(t, m, "event179_may_claim_runtime_authorization_or_runtime_evidence") {
		t.Fatal("Event179 sequencing is widened")
	}
	if event176NonOverlapString(t, m, "workflow_path") != event178PhaseEWorkflowPath {
		t.Fatal("workflow path mismatch")
	}
	bound := event176NonOverlapMap(t, m, "bound_file_sha256")
	event176NonOverlapKeys(t, bound, []string{event178PhaseETestPath})
	wantTest := event176NonOverlapString(t, bound, event178PhaseETestPath)
	if got := event176CapabilitySHA256(event176CapabilityReadFile(t, root, event178PhaseETestPath)); got != wantTest || !event176CapabilityValidSHA256(wantTest) {
		t.Fatalf("test byte binding mismatch: got %s want %s", got, wantTest)
	}
	rb := event176NonOverlapMap(t, m, "receipt_binding")
	if event176NonOverlapString(t, rb, "receipt_path") != event178PhaseENonOverlapReceiptPath ||
		event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") ||
		!event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_receipt_parent") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") ||
		event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("receipt binding policy is invalid")
	}
	event176NonOverlapAssertBoundaries(t, m)
}

func TestEvent178PhaseDToPhaseENonOverlapDeterminationV1OptionalReceiptIntegrity(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	if _, err := os.Stat(filepath.Join(root, filepath.FromSlash(event178PhaseENonOverlapReceiptPath))); err != nil {
		if os.IsNotExist(err) {
			return
		}
		t.Fatal(err)
	}
	raw := event176CapabilityReadFile(t, root, event178PhaseENonOverlapReceiptPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)
	if event176NonOverlapString(t, m, "schema_version") != "modops.event178-phase-d-to-phase-e-non-overlap-determination-validation-receipt.v1" ||
		event176NonOverlapInt(t, m, "event") != 178 ||
		event176NonOverlapInt(t, m, "successor_event") != 179 ||
		event176NonOverlapString(t, m, "status") != "VALIDATED_DETERMINATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, m, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, m, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, m, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, m, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("receipt identity is invalid")
	}
	files := event176NonOverlapMap(t, m, "implementation_file_sha256")
	wantFiles := []string{
		event178PhaseEWorkflowPath,
		event178PhaseEPredecessorContractPath,
		event178PhaseEPredecessorReceiptPath,
		event178PhaseENonOverlapContractPath,
		event178PhaseETestPath,
	}
	event176NonOverlapKeys(t, files, wantFiles)
	for _, p := range wantFiles {
		want := event176NonOverlapString(t, files, p)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176CapabilityReadFile(t, root, p)) != want {
			t.Fatalf("receipt binding mismatch for %s", p)
		}
	}
	lanes := event176NonOverlapMap(t, m, "validation_lanes")
	for _, k := range []string{
		"exact_head_checkout",
		"scheme_b_isolation",
		"event178_implementation_receipt_continuity",
		"canonical_formatting",
		"go_mod_verify",
		"full_repository_regression_without_receipt_test_skips",
		"utf8_secret_scan",
		"utf16_secret_scan",
		"phase_d_to_phase_e_non_overlap_determination",
		"legacy_3000_5000_scale_continuity",
		"go_vet",
		"reproducible_windows_runtime_identity",
		"read_only_hardware_validation",
		"self_hosted_codeql_sarif",
	} {
		if event176NonOverlapString(t, lanes, k) != "PASS" {
			t.Fatalf("receipt lane %s is not PASS", k)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_c_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_d_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_d_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapString(t, lanes, "phase_e_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_e_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_ui_write_or_launch_authority_granted") {
		t.Fatal("receipt widens runtime evidence or authority")
	}
	if event176NonOverlapString(t, lanes, "windows_race") == "DEFERRED_NO_GCC" {
		if event176NonOverlapBool(t, lanes, "windows_race_tests_executed") || event176NonOverlapBool(t, lanes, "windows_race_pass_claimed") {
			t.Fatal("deferred race claimed PASS")
		}
	}
	event176NonOverlapAssertBoundaries(t, m)
}
