package projectgovernance

import (
	"os"
	"path/filepath"
	"testing"
)

const (
	event179HardeningContractPath       = "config/event179-isolated-game-canary-supervisor-hardening-v2-contract.json"
	event179HardeningReceiptPath        = "config/event179-isolated-game-canary-supervisor-hardening-v2-validation-receipt.json"
	event179HardeningWorkflowPath       = ".github/workflows/pr-event179-phase-e-supervisor-v2-hardening-self-hosted-validation.yml"
	event179HardeningCodePath           = "internal/gamecanarysupervisor/hardening_v2.go"
	event179HardeningModelTestPath      = "internal/gamecanarysupervisor/hardening_v2_test.go"
	event179HardeningGovernanceTestPath = "internal/projectgovernance/event179_isolated_game_canary_supervisor_hardening_v2_test.go"
	event179HardeningV1ReceiptPath      = "config/event179-isolated-game-canary-supervisor-model-v1-validation-receipt.json"
	event179HardeningV1ContractPath     = "config/event179-isolated-game-canary-supervisor-model-v1-contract.json"
)

func TestEvent179IsolatedGameCanarySupervisorHardeningV2ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event179HardeningContractPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)

	if event176NonOverlapString(t, m, "schema_version") != "modops.event179-isolated-game-canary-supervisor-hardening-v2-contract.v1" ||
		event176NonOverlapInt(t, m, "event") != 179 ||
		event176NonOverlapString(t, m, "scope") != "DEVELOPMENT_ONLY_EVENT179_PHASE_E_SUPERVISOR_V2_HARDENING" ||
		!event176NonOverlapBool(t, m, "development_only") ||
		!event176NonOverlapBool(t, m, "model_only") {
		t.Fatal("Event179 V2 hardening contract identity is invalid")
	}

	if event176NonOverlapString(t, m, "predecessor_receipt_path") != event179HardeningV1ReceiptPath ||
		event176NonOverlapString(t, m, "predecessor_receipt_sha256") != "B81067FAED2C366E5A22A3FC19A9EDCD23C9F0B27BF7DDD30B03F0EA32F504C5" ||
		event176NonOverlapString(t, m, "predecessor_contract_path") != event179HardeningV1ContractPath ||
		event176NonOverlapString(t, m, "predecessor_contract_sha256") != "10534C2098AB121AC4BFAE59EEBB9C2472DA8EB3534A560B96314C9E7D4B54F0" {
		t.Fatal("Event179 V1 predecessor byte binding is invalid")
	}
	for p, k := range map[string]string{
		event179HardeningV1ReceiptPath:  "predecessor_receipt_sha256",
		event179HardeningV1ContractPath: "predecessor_contract_sha256",
	} {
		if event176CapabilitySHA256(event176CapabilityReadFile(t, root, p)) != event176NonOverlapString(t, m, k) {
			t.Fatalf("predecessor bytes drifted: %s", p)
		}
	}

	if event176NonOverlapString(t, m, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, m, "phase_e_runtime_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_e_context_evidence_status") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, m, "phase_e_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, m, "runtime_or_write_authority_granted") {
		t.Fatal("Event179 V2 hardening widens evidence or runtime authority")
	}

	wantGaps := []string{
		"exact_game_runtime_skse_modlist_load_order_config_visual_generator_identity_binding",
		"fixed_monitor_display_resolution_refresh_dpi_hdr_window_ui_scale_placement_binding",
		"fixed_keyboard_ime_controller_overlay_accessibility_focus_owner_binding",
		"uac_or_protected_desktop_and_context_drift_fail_closed",
		"privacy_redacted_client_area_capture_method_and_scaling_binding",
		"raw_capture_ephemeral_only_and_no_durable_unredacted_retention",
		"disposable_save_namespace_ownership_manifest_and_exclusive_create",
		"skse_cosave_serialization_missing_form_changed_formid_and_script_stabilization_qualification",
		"bounded_critical_log_crash_persistence_output_cloud_and_save_ownership_signals",
		"admitted_base_plan_byte_binding_and_recomputed_seal_substitution_resistance",
	}
	if got := event176NonOverlapStrings(t, m, "hardening_closes"); !event179HardeningSameOrderedStrings(got, wantGaps) {
		t.Fatalf("Event179 V2 hardening gap set drifted: %v", got)
	}

	if event176NonOverlapString(t, m, "workflow_path") != event179HardeningWorkflowPath {
		t.Fatal("Event179 V2 hardening workflow path mismatch")
	}
	bound := event176NonOverlapMap(t, m, "bound_file_sha256")
	wantBound := map[string]string{
		event179HardeningCodePath:      "DEB63DFD905EF611438130301059A4ADC00C04A324EAC9EEAA98092CEE90D28C",
		event179HardeningModelTestPath: "11BC58F3DC10E9726ADB267A8661CCE78F7A16C770718349C9CEDDC3054FE676",
	}
	for p, want := range wantBound {
		if event176NonOverlapString(t, bound, p) != want {
			t.Fatalf("contract binding for %s drifted", p)
		}
		if got := event176CapabilitySHA256(event176CapabilityReadFile(t, root, p)); got != want {
			t.Fatalf("bound file bytes drifted for %s: %s", p, got)
		}
	}
	govWant := event176NonOverlapString(t, bound, event179HardeningGovernanceTestPath)
	if !event176CapabilityValidSHA256(govWant) || event176CapabilitySHA256(event176CapabilityReadFile(t, root, event179HardeningGovernanceTestPath)) != govWant {
		t.Fatal("governance test byte binding is invalid")
	}

	rb := event176NonOverlapMap(t, m, "receipt_binding")
	if event176NonOverlapString(t, rb, "receipt_path") != event179HardeningReceiptPath ||
		event176NonOverlapString(t, rb, "algorithm") != "SHA-256" ||
		!event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") ||
		!event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_receipt_parent") ||
		!event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") ||
		event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("Event179 V2 receipt binding policy is invalid")
	}
	event176NonOverlapAssertBoundaries(t, m)

	receiptFull := filepath.Join(root, filepath.FromSlash(event179HardeningReceiptPath))
	if _, err := os.Stat(receiptFull); err != nil {
		if os.IsNotExist(err) {
			return
		}
		t.Fatal(err)
	}
	receiptRaw := event176CapabilityReadFile(t, root, event179HardeningReceiptPath)
	event176CapabilityAssertPublicFacingPrivacyShape(t, receiptRaw)
	r := event176NonOverlapObject(t, receiptRaw)
	if event176NonOverlapString(t, r, "schema_version") != "modops.event179-isolated-game-canary-supervisor-hardening-v2-validation-receipt.v1" ||
		event176NonOverlapInt(t, r, "event") != 179 ||
		event176NonOverlapString(t, r, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event176NonOverlapBool(t, r, "non_self_validating_receipt") ||
		!event176NonOverlapBool(t, r, "implementation_validation_completed_before_receipt_creation") ||
		event176NonOverlapBool(t, r, "receipt_commit_validates_itself") ||
		!event176NonOverlapBool(t, r, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event179 V2 receipt identity is invalid")
	}

	files := event176NonOverlapMap(t, r, "implementation_file_sha256")
	wantFiles := []string{
		event179HardeningWorkflowPath,
		event179HardeningV1ReceiptPath,
		event179HardeningV1ContractPath,
		event179HardeningContractPath,
		event179HardeningCodePath,
		event179HardeningModelTestPath,
		event179HardeningGovernanceTestPath,
	}
	event176NonOverlapKeys(t, files, wantFiles)
	for _, p := range wantFiles {
		want := event176NonOverlapString(t, files, p)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176CapabilityReadFile(t, root, p)) != want {
			t.Fatalf("receipt binding mismatch for %s", p)
		}
	}

	lanes := event176NonOverlapMap(t, r, "validation_lanes")
	for _, k := range []string{
		"exact_head_checkout", "scheme_b_isolation", "event179_v1_receipt_continuity",
		"canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips",
		"utf8_secret_scan", "utf16_secret_scan", "phase_e_v2_hardening_model",
		"legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity",
		"read_only_hardware_validation", "self_hosted_codeql_sarif",
	} {
		if event176NonOverlapString(t, lanes, k) != "PASS" {
			t.Fatalf("receipt lane %s is not PASS", k)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_evidence") != "OUTSTANDING_NOT_SUBSTITUTED" ||
		event176NonOverlapString(t, lanes, "phase_e_runtime_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_e_context_evidence") != "RUNTIME_UNKNOWN" ||
		event176NonOverlapString(t, lanes, "phase_e_model_scope") != "SYNTHETIC_ISOLATED_ONLY" ||
		event176NonOverlapBool(t, lanes, "runtime_input_capture_write_or_launch_authority_granted") {
		t.Fatal("receipt widens runtime evidence or authority")
	}
	if event176NonOverlapString(t, lanes, "windows_race") == "DEFERRED_NO_GCC" &&
		(event176NonOverlapBool(t, lanes, "windows_race_tests_executed") || event176NonOverlapBool(t, lanes, "windows_race_pass_claimed")) {
		t.Fatal("deferred Windows race claimed PASS")
	}
	event176NonOverlapAssertBoundaries(t, r)
}

func event179HardeningSameOrderedStrings(a, b []string) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}
