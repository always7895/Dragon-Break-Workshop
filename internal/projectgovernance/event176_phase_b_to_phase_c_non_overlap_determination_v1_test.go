package projectgovernance

import (
	"encoding/json"
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"testing"
)

const (
	event176NonOverlapContract = "config/event176-phase-b-to-phase-c-non-overlap-determination-v1-contract.json"
	event176NonOverlapReceipt  = "config/event176-phase-b-to-phase-c-non-overlap-determination-v1-validation-receipt.json"
)

func TestEvent176PhaseBToPhaseCNonOverlapDeterminationV1Contract(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, event176NonOverlapContract)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)
	event176NonOverlapKeys(t, m, []string{
		"schema_version", "event", "successor_event", "scope", "development_only", "determination_only",
		"predecessor_receipt_path", "predecessor_receipt_sha256", "predecessor_implementation_contract_path", "predecessor_implementation_contract_sha256",
		"phase_b_real_local_capability_evidence_status", "phase_b_real_local_capability_evidence_required_before_runtime_qualification",
		"phase_b_missing_evidence_may_not_be_promoted_by_static_evidence", "determination_may_set_capability_supported",
		"phase_c_scope", "phase_c_plan_only", "phase_c_consumes_real_phase_b_capability_evidence", "phase_c_requires_supported_creation_kit_capability",
		"phase_c_can_proceed_without_phase_b_local_probe", "phase_c_runtime_evidence_default", "phase_c_runtime_or_write_authority_granted", "phase_c_required_semantics",
		"later_runtime_application_requires_separate_qualification", "event177_allocation_allowed_after_independent_revalidation", "event177_allocation_must_remain_plan_only",
		"event177_may_claim_phase_b_local_probe_complete", "workflow_path", "bound_file_sha256", "receipt_binding", "public_release_boundary", "safety_boundary",
	})
	if event176NonOverlapString(t, m, "schema_version") != "modops.event176-phase-b-to-phase-c-non-overlap-determination-contract.v1" || event176NonOverlapInt(t, m, "event") != 176 || event176NonOverlapInt(t, m, "successor_event") != 177 || event176NonOverlapString(t, m, "scope") != "DEVELOPMENT_ONLY_EVENT176_PHASE_B_TO_PHASE_C_NON_OVERLAP_DETERMINATION" || !event176NonOverlapBool(t, m, "development_only") || !event176NonOverlapBool(t, m, "determination_only") {
		t.Fatal("non-overlap determination identity is invalid")
	}
	predReceipt := event176NonOverlapString(t, m, "predecessor_receipt_path")
	predContract := event176NonOverlapString(t, m, "predecessor_implementation_contract_path")
	if predReceipt != event176CapabilityImplementationReceiptPath || event176NonOverlapString(t, m, "predecessor_receipt_sha256") != "0503C30BED14C4F9EFF96C020F611F8750D01027D5317B6C2135F50EDE905B36" || predContract != event176CapabilityImplementationContractPath || event176NonOverlapString(t, m, "predecessor_implementation_contract_sha256") != "C048D62A3316393EED7619E65009F745E60CCEED6C93F09A0372DF63BDD6E039" {
		t.Fatal("predecessor byte binding is invalid")
	}
	if event176CapabilitySHA256(event176CapabilityReadFile(t, root, predReceipt)) != event176NonOverlapString(t, m, "predecessor_receipt_sha256") || event176CapabilitySHA256(event176CapabilityReadFile(t, root, predContract)) != event176NonOverlapString(t, m, "predecessor_implementation_contract_sha256") {
		t.Fatal("predecessor bytes drifted")
	}
	pred := event176NonOverlapObject(t, event176CapabilityReadFile(t, root, predReceipt))
	lanes := event176NonOverlapMap(t, pred, "validation_lanes")
	if event176NonOverlapString(t, lanes, "real_local_capability_probe") != "NOT_RUN_DEVELOPMENT_ONLY" {
		t.Fatal("real local Phase B evidence was unexpectedly claimed")
	}
	if event176NonOverlapString(t, m, "phase_b_real_local_capability_evidence_status") != "OUTSTANDING_NOT_SUBSTITUTED" || !event176NonOverlapBool(t, m, "phase_b_real_local_capability_evidence_required_before_runtime_qualification") || !event176NonOverlapBool(t, m, "phase_b_missing_evidence_may_not_be_promoted_by_static_evidence") || event176NonOverlapBool(t, m, "determination_may_set_capability_supported") {
		t.Fatal("missing Phase B runtime evidence is being substituted")
	}
	if event176NonOverlapString(t, m, "phase_c_scope") != "UNIFIED_RUNTIME_SETTINGS_CONTRACT_PLAN_ONLY" || !event176NonOverlapBool(t, m, "phase_c_plan_only") || event176NonOverlapBool(t, m, "phase_c_consumes_real_phase_b_capability_evidence") || event176NonOverlapBool(t, m, "phase_c_requires_supported_creation_kit_capability") || !event176NonOverlapBool(t, m, "phase_c_can_proceed_without_phase_b_local_probe") || event176NonOverlapString(t, m, "phase_c_runtime_evidence_default") != "RUNTIME_UNKNOWN" || event176NonOverlapBool(t, m, "phase_c_runtime_or_write_authority_granted") || !event176NonOverlapBool(t, m, "later_runtime_application_requires_separate_qualification") {
		t.Fatal("Phase C non-overlap or plan-only boundary is invalid")
	}
	wantSemantics := []string{"typed_ini_toml_json_xml", "typed_mcm_visual_input_camera_animation_runtime_settings", "dependency_dag_and_ordering", "value_ranges_and_constraints", "persistence_scope", "application_phase", "effect_boundary", "reversibility", "readback_and_persistence_verification", "exact_before_after_byte_binding", "rollback_contract", "post_write_seal_contract"}
	if !reflect.DeepEqual(event176NonOverlapStrings(t, m, "phase_c_required_semantics"), wantSemantics) {
		t.Fatal("Phase C required semantics drifted")
	}
	if !event176NonOverlapBool(t, m, "event177_allocation_allowed_after_independent_revalidation") || !event176NonOverlapBool(t, m, "event177_allocation_must_remain_plan_only") || event176NonOverlapBool(t, m, "event177_may_claim_phase_b_local_probe_complete") {
		t.Fatal("Event177 allocation sequencing is widened")
	}
	if event176NonOverlapString(t, m, "workflow_path") != ".github/workflows/pr-event176-phase-b-to-phase-c-non-overlap-determination-v1-self-hosted-validation.yml" {
		t.Fatal("workflow path mismatch")
	}
	bound := event176NonOverlapMap(t, m, "bound_file_sha256")
	testPath := "internal/projectgovernance/event176_phase_b_to_phase_c_non_overlap_determination_v1_test.go"
	event176NonOverlapKeys(t, bound, []string{testPath})
	if got, want := event176CapabilitySHA256(event176CapabilityReadFile(t, root, testPath)), event176NonOverlapString(t, bound, testPath); got != want || !event176CapabilityValidSHA256(want) {
		t.Fatalf("test byte binding mismatch: got %s want %s", got, want)
	}
	rb := event176NonOverlapMap(t, m, "receipt_binding")
	if event176NonOverlapString(t, rb, "receipt_path") != event176NonOverlapReceipt || event176NonOverlapString(t, rb, "algorithm") != "SHA-256" || !event176NonOverlapBool(t, rb, "receipt_may_not_bind_itself") || !event176NonOverlapBool(t, rb, "implementation_bytes_bound_to_receipt_parent") || !event176NonOverlapBool(t, rb, "independent_receipt_head_revalidation_required") || event176NonOverlapBool(t, rb, "commit_or_workflow_ids_persisted_in_receipt") {
		t.Fatal("receipt binding policy is invalid")
	}
	event176NonOverlapAssertBoundaries(t, m)
}

func TestEvent176PhaseBToPhaseCNonOverlapDeterminationV1OptionalReceiptIntegrity(t *testing.T) {
	root := event176CapabilityImplementationRepositoryRoot(t)
	if _, err := os.Stat(filepath.Join(root, filepath.FromSlash(event176NonOverlapReceipt))); err != nil {
		if os.IsNotExist(err) {
			return
		}
		t.Fatal(err)
	}
	raw := event176CapabilityReadFile(t, root, event176NonOverlapReceipt)
	event176CapabilityAssertPublicFacingPrivacyShape(t, raw)
	m := event176NonOverlapObject(t, raw)
	if event176NonOverlapString(t, m, "schema_version") != "modops.event176-phase-b-to-phase-c-non-overlap-determination-validation-receipt.v1" || event176NonOverlapInt(t, m, "event") != 176 || event176NonOverlapInt(t, m, "successor_event") != 177 || event176NonOverlapString(t, m, "status") != "VALIDATED_DETERMINATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !event176NonOverlapBool(t, m, "non_self_validating_receipt") || !event176NonOverlapBool(t, m, "implementation_validation_completed_before_receipt_creation") || event176NonOverlapBool(t, m, "receipt_commit_validates_itself") || !event176NonOverlapBool(t, m, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("receipt identity is invalid")
	}
	files := event176NonOverlapMap(t, m, "implementation_file_sha256")
	wantFiles := []string{".github/workflows/pr-event176-phase-b-to-phase-c-non-overlap-determination-v1-self-hosted-validation.yml", "config/event176-creation-kit-papyrus-capability-attestation-implementation-v1-contract.json", "config/event176-creation-kit-papyrus-capability-attestation-implementation-v1-validation-receipt.json", event176NonOverlapContract, "internal/projectgovernance/event176_phase_b_to_phase_c_non_overlap_determination_v1_test.go"}
	event176NonOverlapKeys(t, files, wantFiles)
	for _, p := range wantFiles {
		want := event176NonOverlapString(t, files, p)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176CapabilityReadFile(t, root, p)) != want {
			t.Fatalf("receipt binding mismatch for %s", p)
		}
	}
	lanes := event176NonOverlapMap(t, m, "validation_lanes")
	for _, k := range []string{"exact_head_checkout", "scheme_b_isolation", "event176_implementation_receipt_continuity", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "phase_b_to_phase_c_non_overlap_determination", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if event176NonOverlapString(t, lanes, k) != "PASS" {
			t.Fatalf("receipt lane %s is not PASS", k)
		}
	}
	if event176NonOverlapString(t, lanes, "phase_b_real_local_capability_probe") != "OUTSTANDING_NOT_SUBSTITUTED" || event176NonOverlapString(t, lanes, "phase_b_runtime_evidence_substitution") != "PROHIBITED" {
		t.Fatal("receipt substitutes missing Phase B evidence")
	}
	if event176NonOverlapString(t, lanes, "windows_race") == "DEFERRED_NO_GCC" {
		if event176NonOverlapBool(t, lanes, "windows_race_tests_executed") || event176NonOverlapBool(t, lanes, "windows_race_pass_claimed") {
			t.Fatal("deferred race claimed PASS")
		}
	}
	event176NonOverlapAssertBoundaries(t, m)
}

func event176NonOverlapObject(t *testing.T, raw []byte) map[string]any {
	t.Helper()
	var m map[string]any
	if err := json.Unmarshal(raw, &m); err != nil {
		t.Fatal(err)
	}
	return m
}
func event176NonOverlapMap(t *testing.T, m map[string]any, k string) map[string]any {
	t.Helper()
	v, ok := m[k].(map[string]any)
	if !ok {
		t.Fatalf("%s is not object", k)
	}
	return v
}
func event176NonOverlapString(t *testing.T, m map[string]any, k string) string {
	t.Helper()
	v, ok := m[k].(string)
	if !ok {
		t.Fatalf("%s is not string", k)
	}
	return v
}
func event176NonOverlapBool(t *testing.T, m map[string]any, k string) bool {
	t.Helper()
	v, ok := m[k].(bool)
	if !ok {
		t.Fatalf("%s is not bool", k)
	}
	return v
}
func event176NonOverlapInt(t *testing.T, m map[string]any, k string) int {
	t.Helper()
	v, ok := m[k].(float64)
	if !ok || v != float64(int(v)) {
		t.Fatalf("%s is not integer", k)
	}
	return int(v)
}
func event176NonOverlapStrings(t *testing.T, m map[string]any, k string) []string {
	t.Helper()
	a, ok := m[k].([]any)
	if !ok {
		t.Fatalf("%s is not array", k)
	}
	out := make([]string, len(a))
	for i, v := range a {
		s, ok := v.(string)
		if !ok {
			t.Fatalf("%s[%d] is not string", k, i)
		}
		out[i] = s
	}
	return out
}
func event176NonOverlapKeys(t *testing.T, m map[string]any, want []string) {
	t.Helper()
	got := make([]string, 0, len(m))
	for k := range m {
		got = append(got, k)
	}
	sort.Strings(got)
	want = append([]string(nil), want...)
	sort.Strings(want)
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("keys=%v want=%v", got, want)
	}
}
func event176NonOverlapAssertBoundaries(t *testing.T, m map[string]any) {
	t.Helper()
	p := event176NonOverlapMap(t, m, "public_release_boundary")
	if event176NonOverlapBool(t, p, "public_snapshot_authorized") || !event176NonOverlapBool(t, p, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") || event176NonOverlapString(t, p, "required_privacy_check") != "scripts/check_public_privacy.py" || !event176NonOverlapBool(t, p, "privacy_or_secret_finding_fails_closed") {
		t.Fatal("public-release boundary widened")
	}
	s := event176NonOverlapMap(t, m, "safety_boundary")
	for _, k := range []string{"source_promotion_authorized", "production_merge_authorized", "runtime_action_authorized", "runtime_operational_execution_authorized", "game_or_mo2_execution_authorized", "filesystem_mutation_authorized", "installation_authorized", "mod_activation_authorized", "automatic_mod_deletion_authorized", "loot_or_load_order_apply_authorized", "formal_profile_write_authorized", "cloud_automatic_invocation_authorized", "public_release_authorized"} {
		if event176NonOverlapBool(t, s, k) {
			t.Fatalf("forbidden authority %s opened", k)
		}
	}
}
