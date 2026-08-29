package projectgovernance

import (
	"os"
	"path/filepath"
	"reflect"
	"testing"
)

const (
	event177PhaseDNonOverlapContractPath  = "config/event177-phase-c-to-phase-d-non-overlap-determination-v1-contract.json"
	event177PhaseDNonOverlapReceiptPath   = "config/event177-phase-c-to-phase-d-non-overlap-determination-v1-validation-receipt.json"
	event177PhaseDWorkflowPath            = ".github/workflows/pr-event177-phase-c-to-phase-d-non-overlap-determination-v1-self-hosted-validation.yml"
	event177PhaseDPredecessorReceiptPath  = "config/event177-unified-runtime-settings-contract-implementation-v1-validation-receipt.json"
	event177PhaseDPredecessorContractPath = "config/event177-unified-runtime-settings-contract-implementation-v1-contract.json"
	event177PhaseDTestPath                = "internal/projectgovernance/event177_phase_c_to_phase_d_non_overlap_determination_v1_test.go"
)

func TestEvent177PhaseCToPhaseDNonOverlapDeterminationV1Contract(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event177PhaseDNonOverlapContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)
	event176NonOverlapKeys(t, m, []string{
		"schema_version", "event", "successor_event", "scope", "development_only", "determination_only",
		"predecessor_receipt_path", "predecessor_receipt_sha256", "predecessor_implementation_contract_path", "predecessor_implementation_contract_sha256",
		"phase_b_real_local_capability_evidence_status", "phase_b_real_local_capability_evidence_required_before_runtime_qualification",
		"phase_b_missing_evidence_may_not_be_promoted_by_static_evidence", "phase_c_runtime_evidence_status", "phase_c_runtime_evidence_may_not_be_promoted_by_static_evidence",
		"phase_d_scope", "phase_d_model_only", "phase_d_synthetic_or_isolated_fixtures_only", "phase_d_consumes_real_phase_b_capability_evidence",
		"phase_d_requires_supported_creation_kit_capability", "phase_d_can_proceed_without_phase_b_local_probe", "phase_d_runtime_evidence_default",
		"phase_d_missing_capability_outcome", "phase_d_runtime_or_ui_or_write_authority_granted", "phase_d_adapter_ladder", "phase_d_required_semantics",
		"phase_d_prohibited_actions", "event178_allocation_allowed_after_independent_revalidation", "event178_allocation_must_remain_model_only",
		"event178_may_claim_phase_b_local_probe_complete", "workflow_path", "bound_file_sha256", "receipt_binding", "public_release_boundary", "safety_boundary",
	})
	if event176NonOverlapString(t, m, "schema_version") != "modops.event177-phase-c-to-phase-d-non-overlap-determination-contract.v1" ||
		event176NonOverlapInt(t, m, "event") != 177 ||
		event176NonOverlapInt(t, m, "successor_event") != 178 ||
		event176NonOverlapString(t, m, "scope") != "DEVELOPMENT_ONLY_EVENT177_PHASE_C_TO_PHASE_D_NON_OVERLAP_DETERMINATION" ||
		!event176NonOverlapBool(t, m, "development_only") ||
		!event176NonOverlapBool(t, m, "determination_only") {
		t.Fatal("non-overlap determination identity is invalid")
	}
	if event176NonOverlapString(t, m, "predecessor_receipt_path") != event177PhaseDPredecessorReceiptPath ||
		event176NonOverlapString(t, m, "predecessor_receipt_sha256") != "B7C352A2C96CB7280B3EDCBF35E236E1C130F58CDEC0FB11BAF990AF8C03C857" ||
		event176NonOverlapString(t, m, "predecessor_implementation_contract_path") != event177PhaseDPredecessorContractPath ||
		event176NonOverlapString(t, m, "predecessor_implementation_contract_sha256") != "E3210121FC826B297A0F41C8E4749C9732352F9E3403895323109056EBE9FAD4" {
		t.Fatal("predecessor byte binding is invalid")
	}
	for p, k := range map[string]string{
		event177PhaseDPredecessorReceiptPath:  "predecessor_receipt_sha256",
		event177PhaseDPredecessorContractPath: "predecessor_implementation_contract_sha256",
	} {
		if event176CapabilitySHA256(event176CapabilityReadFile(t, root, p)) != event176NonOverlapString(t, m, k) {
			t.Fatalf("predecessor bytes drifted: %s", p)
		}
	}
	pred := event176NonOverlapObject(t, event176CapabilityReadFile(t, root, event177PhaseDPredecessorReceiptPath))
	lanes := event176NonOverlapMap(t, pred, "validation_lanes")
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_c_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapBool(t, lanes, "runtime_or_write_authority_granted") {
		t.Fatal("predecessor runtime evidence boundary drifted")
	}
	if event176NonOverlapString(t, m, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		!event176NonOverlapBool(t, m, "phase_b_real_local_capability_evidence_required_before_runtime_qualification") ||
		!event176NonOverlapBool(t, m, "phase_b_missing_evidence_may_not_be_promoted_by_static_evidence") ||
		event176NonOverlapString(t, m, "phase_c_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		!event176NonOverlapBool(t, m, "phase_c_runtime_evidence_may_not_be_promoted_by_static_evidence") {
		t.Fatal("missing Phase B/Phase C runtime evidence is being substituted")
	}
	if event176NonOverlapString(t, m, "phase_d_scope") != "MCM_AND_CONFIG_ADAPTER_ENGINE_SYNTHETIC_ISOLATED_MODEL_ONLY" ||
		!event176NonOverlapBool(t, m, "phase_d_model_only") ||
		!event176NonOverlapBool(t, m, "phase_d_synthetic_or_isolated_fixtures_only") ||
		event176NonOverlapBool(t, m, "phase_d_consumes_real_phase_b_capability_evidence") ||
		event176NonOverlapBool(t, m, "phase_d_requires_supported_creation_kit_capability") ||
		!event176NonOverlapBool(t, m, "phase_d_can_proceed_without_phase_b_local_probe") ||
		event176NonOverlapString(t, m, "phase_d_runtime_evidence_default") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_d_missing_capability_outcome") != "AUTOMATION_GAP" ||
		event176NonOverlapBool(t, m, "phase_d_runtime_or_ui_or_write_authority_granted") {
		t.Fatal("Phase D model-only boundary is invalid")
	}
	wantLadder := []string{"OFFLINE_FILES", "DOCUMENTED_PAPYRUS_MODEVENT_API", "REVIEWED_MCM_PLAYBACK", "STATE_AWARE_UI_AUTOMATION"}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "phase_d_adapter_ladder"), wantLadder) {
		t.Fatal("Phase D adapter ladder drifted")
	}
	wantSemantics := []string{
		"adapter_classification",
		"deterministic_precedence_and_fallback",
		"exact_mod_plugin_script_menu_runtime_identity_preconditions",
		"observable_postcondition_required",
		"idempotency_and_replay_rules",
		"fail_closed_runtime_unknown",
		"fail_closed_automation_gap",
	}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "phase_d_required_semantics"), wantSemantics) {
		t.Fatal("Phase D required semantics drifted")
	}
	wantProhibited := []string{"PAPYRUS_CALL", "MODEVENT_CALL", "DOCUMENTED_API_CALL", "MCM_PLAYBACK", "UI_AUTOMATION", "CONFIG_WRITE"}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "phase_d_prohibited_actions"), wantProhibited) {
		t.Fatal("Phase D prohibited-action set drifted")
	}
	if !event176NonOverlapBool(t, m, "event178_allocation_allowed_after_independent_revalidation") ||
		!event176NonOverlapBool(t, m, "event178_allocation_must_remain_model_only") ||
		event176NonOverlapBool(t, m, "event178_may_claim_phase_b_local_probe_complete") {
		t.Fatal("Event178 sequencing is widened")
	}
	if event176NonOverlapString(t, m, "workflow_path") != event177PhaseDWorkflowPath {
		t.Fatal("workflow path mismatch")
	}
	bound := event176NonOverlapMap(t, m, "bound_file_sha256")
	event176NonOverlapKeys(t, bound, []string{event177PhaseDTestPath})
	wantTest := event176NonOverlapString(t, bound, event177PhaseDTestPath)
	if got := event176CapabilitySHA256(event176CapabilityReadFile(t, root, event177PhaseDTestPath)); got != wantTest || !event176CapabilityValidSHA256(wantTest) {
		t.Fatalf("test byte binding mismatch: got %s want %s", got, wantTest)
	}
	rb := event176NonOverlapMap(t, m, "receipt_binding")
	if event176NonOverlapString(t, rb, "receipt_path") != event177PhaseDNonOverlapReceiptPath ||
		event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") ||
		!event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_receipt_parent") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") ||
		event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("receipt binding policy is invalid")
	}
	event176NonOverlapAssertBoundaries(t, m)
}

func TestEvent177PhaseCToPhaseDNonOverlapDeterminationV1OptionalReceiptIntegrity(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	if _, err := os.Stat(filepath.Join(root, filepath.FromSlash(event177PhaseDNonOverlapReceiptPath))); err != nil {
		if os.IsNotExist(err) {
			return
		}
		t.Fatal(err)
	}
	raw := event176CapabilityReadFile(t, root, event177PhaseDNonOverlapReceiptPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)
	if event176NonOverlapString(t, m, "schema_version") != "modops.event177-phase-c-to-phase-d-non-overlap-determination-validation-receipt.v1" ||
		event176NonOverlapInt(t, m, "event") != 177 ||
		event176NonOverlapInt(t, m, "successor_event") != 178 ||
		event176NonOverlapString(t, m, "status") != "VALIDATED_DETERMINATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, m, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, m, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, m, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, m, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("receipt identity is invalid")
	}
	files := event176NonOverlapMap(t, m, "implementation_file_sha256")
	wantFiles := []string{
		event177PhaseDWorkflowPath,
		event177PhaseDPredecessorContractPath,
		event177PhaseDPredecessorReceiptPath,
		event177PhaseDNonOverlapContractPath,
		event177PhaseDTestPath,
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
		"event177_implementation_receipt_continuity",
		"canonical_formatting",
		"go_mod_verify",
		"full_repository_regression_without_receipt_test_skips",
		"utf8_secret_scan",
		"utf16_secret_scan",
		"phase_c_to_phase_d_non_overlap_determination",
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
		event176NonOverlapBool(t, lanes, "runtime_ui_or_write_authority_granted") {
		t.Fatal("receipt widens runtime evidence or authority")
	}
	if event176NonOverlapString(t, lanes, "windows_race") == "DEFERRED_NO_GCC" {
		if event176NonOverlapBool(t, lanes, "windows_race_tests_executed") || event176NonOverlapBool(t, lanes, "windows_race_pass_claimed") {
			t.Fatal("deferred race claimed PASS")
		}
	}
	event176NonOverlapAssertBoundaries(t, m)
}
