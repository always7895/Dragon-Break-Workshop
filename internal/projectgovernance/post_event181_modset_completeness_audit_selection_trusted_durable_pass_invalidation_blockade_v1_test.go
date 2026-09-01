package projectgovernance

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const mscaContract = "config/post-event181-modset-completeness-audit-selection-trusted-durable-pass-invalidation-blockade-v1-contract.json"
const mscaReceipt = "config/post-event181-modset-completeness-audit-selection-trusted-durable-pass-invalidation-blockade-v1-validation-receipt.json"
const mscaWorkflow = ".github/workflows/pr-post-event181-modset-completeness-audit-selection-trusted-durable-pass-invalidation-blockade-v1-self-hosted-validation.yml"
const mscaSource = "internal/modsetcompleteness/selection_trusted_durable_pass_invalidation_blockade.go"
const mscaSourceTest = "internal/modsetcompleteness/selection_trusted_durable_pass_invalidation_blockade_test.go"
const mscaGovernance = "internal/projectgovernance/post_event181_modset_completeness_audit_selection_trusted_durable_pass_invalidation_blockade_v1_test.go"

func TestPostEvent181ModSetCompletenessAuditSelectionTrustedDurablePASSInvalidationBlockadeV1ContractAndOptionalReceipt(t *testing.T) {
	raw, err := os.ReadFile(mscaPath(t, mscaContract))
	if err != nil {
		t.Fatal(err)
	}
	contract := decodeMSCA(t, raw, mscaContractKeys())
	assertStringMSCA(t, contract, "schema_version", "modops.post-event181-modset-completeness-audit-selection-trusted-durable-pass-invalidation-blockade-contract.v1")
	assertStringMSCA(t, contract, "scope", "DEVELOPMENT_ONLY_POST_EVENT181_MODSET_COMPLETENESS_AUDIT_SELECTION_TRUSTED_DURABLE_PASS_INVALIDATION_BLOCKADE_V1")
	assertStringMSCA(t, contract, "gap_item", "MOD_SET_COMPLETENESS_AUDIT")
	assertStringMSCA(t, contract, "status", "VALIDATION_REQUIRED")
	if contract["canonical_gap_register_issue"].(float64) != 120 {
		t.Fatal("gap register drifted")
	}
	trueKeys := []string{
		"development_only", "planning_only", "read_only", "selection_trusted_predecessor_required",
		"historical_modset_companion_coverage_checkpoint_binding_required", "canonical_mod_set_evidence_required",
		"exact_missing_feature_companion_binding_evidence_required", "exact_companion_set_usage_evidence_required",
		"canonical_companion_feature_order_evidence_required", "companion_assignment_identity_binding_evidence_required",
		"modset_completeness_fail_closed_required", "exact_contract_top_level_fields_required",
		"exact_receipt_top_level_fields_required", "exact_validation_lanes_required", "exact_safety_boundary_required",
		"full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required",
		"utf16_secret_scan_required", "reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required",
		"self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required",
	}
	falseKeys := []string{
		"consumes_event_identity", "historical_modlifecycle_evaluator_invocation_authorized",
		"mod_set_policy_ingestion_authorized", "canonical_mod_set_inventory_ingestion_authorized",
		"candidate_mod_inventory_ingestion_authorized", "replacement_set_graph_ingestion_authorized",
		"feature_ontology_ingestion_authorized", "companion_coverage_ingestion_authorized",
		"modset_completeness_audit_authorized", "modset_completeness_claim_authorized",
		"replacement_admission_authorized", "durable_pass_invalidation_authorized", "stale_pass_retirement_authorized",
		"operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted",
		"capture_authority_granted", "mutation_authority_granted", "event182_authorized", "production_merge_authorized",
		"public_release_authorized", "source_promotion_authorized",
	}
	for _, key := range trueKeys {
		if contract[key] != true {
			t.Fatalf("required control drifted: %s", key)
		}
	}
	for _, key := range falseKeys {
		if contract[key] != false {
			t.Fatalf("authority drifted: %s", key)
		}
	}
	assertStringMSCA(t, contract, "predecessor_receipt_head", "36f4dce68f319792d1a2c3412496dd37b6f474a3")
	assertStringMSCA(t, contract, "predecessor_receipt_sha256", "303BB5D479438D823827095E4117AB8172DDA68F756A7E1841127343636C1E07")
	assertStringMSCA(t, contract, "historical_modset_receipt_head", "194ca4adc081a8353bf6bcfb81b821d88cfffb6b")
	assertStringMSCA(t, contract, "historical_modset_receipt_sha256", "BCCE151E7E365EAF69FF16DFC2FA6FFBA19F4B23CDBADCE1CAE8434045F6B1B2")
	paths := stringsFromMSCA(t, contract["implementation_paths"])
	wantPaths := []string{mscaContract, mscaSource, mscaSourceTest, mscaGovernance}
	if !reflect.DeepEqual(paths, wantPaths) {
		t.Fatal("implementation paths drifted")
	}
	verifyBlobMapMSCA(t, "36f4dce68f319792d1a2c3412496dd37b6f474a3", contract["predecessor_blobs"], 6)
	verifyBlobMapMSCA(t, "194ca4adc081a8353bf6bcfb81b821d88cfffb6b", contract["historical_modset_blobs"], 9)
	bound := stringMapMSCA(t, contract["bound_file_sha256"])
	wantBound := []string{mscaWorkflow, mscaSource, mscaSourceTest, mscaGovernance}
	if len(bound) != len(wantBound) {
		t.Fatal("bound-file cardinality drifted")
	}
	for _, path := range wantBound {
		if bound[path] != fileHashMSCA(t, path) {
			t.Fatalf("bound file drifted: %s", path)
		}
	}
	assertSafetyMSCA(t, contract["safety_boundary"])
	if _, err := os.Stat(mscaPath(t, mscaReceipt)); os.IsNotExist(err) {
		return
	} else if err != nil {
		t.Fatal(err)
	}
	validateReceiptMSCA(t, contract)
}

func TestPostEvent181ModSetCompletenessAuditSelectionTrustedDurablePASSInvalidationBlockadeV1RejectsMalformedJSON(t *testing.T) {
	raw, err := os.ReadFile(mscaPath(t, mscaContract))
	if err != nil {
		t.Fatal(err)
	}
	for name, candidate := range malformedMSCA(raw) {
		t.Run(name, func(t *testing.T) {
			if parseMSCA(candidate, mscaContractKeys()) == nil {
				t.Fatal("malformed contract admitted")
			}
		})
	}
	if raw, err = os.ReadFile(mscaPath(t, mscaReceipt)); os.IsNotExist(err) {
		return
	} else if err != nil {
		t.Fatal(err)
	}
	for name, candidate := range malformedMSCA(raw) {
		t.Run("receipt-"+name, func(t *testing.T) {
			if parseMSCA(candidate, mscaReceiptKeys()) == nil {
				t.Fatal("malformed receipt admitted")
			}
		})
	}
}

func validateReceiptMSCA(t *testing.T, contract map[string]any) {
	raw, err := os.ReadFile(mscaPath(t, mscaReceipt))
	if err != nil {
		t.Fatal(err)
	}
	receipt := decodeMSCA(t, raw, mscaReceiptKeys())
	assertStringMSCA(t, receipt, "schema_version", "modops.post-event181-modset-completeness-audit-selection-trusted-durable-pass-invalidation-blockade-validation-receipt.v1")
	assertStringMSCA(t, receipt, "scope", contract["scope"].(string))
	assertStringMSCA(t, receipt, "status", "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION")
	for _, key := range []string{"predecessor_receipt_head", "predecessor_receipt_sha256", "historical_modset_receipt_head", "historical_modset_receipt_sha256"} {
		assertStringMSCA(t, receipt, key, contract[key].(string))
	}
	for _, key := range []string{"development_only", "non_self_validating_receipt", "implementation_validation_completed_before_receipt_creation", "receipt_containing_head_requires_independent_revalidation"} {
		if receipt[key] != true {
			t.Fatalf("receipt chronology drifted: %s", key)
		}
	}
	for _, key := range []string{"consumes_event_identity", "receipt_commit_validates_itself", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if receipt[key] != false {
			t.Fatalf("receipt authority drifted: %s", key)
		}
	}
	hashes := stringMapMSCA(t, receipt["implementation_file_sha256"])
	paths := stringsFromMSCA(t, contract["implementation_paths"])
	if len(hashes) != len(paths) {
		t.Fatal("implementation hash cardinality drifted")
	}
	for _, path := range paths {
		if hashes[path] != fileHashMSCA(t, path) {
			t.Fatalf("receipt hash drifted: %s", path)
		}
	}
	lanes := receipt["validation_lanes"].(map[string]any)
	pass := []string{"canonical_companion_feature_order_binding", "canonical_formatting", "clean_tree", "codeql_sarif", "companion_assignment_identity_binding", "companion_coverage_completeness_audit_blockade", "durable_pass_invalidation_blockade", "exact_companion_set_usage_binding", "exact_contract_top_level_fields", "exact_head_checkout", "exact_missing_feature_companion_binding", "exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes", "full_repository_regression_without_receipt_test_skips", "go_mod_verify", "go_vet", "historical_modset_companion_coverage_binding", "legacy_3000_5000_scale_continuity", "modset_completeness_audit_blockade", "predecessor_receipt_continuity", "read_only_hardware_validation", "reproducible_windows_runtime_identity", "scheme_b_isolation", "utf16_secret_scan", "utf8_secret_scan"}
	denied := []string{"canonical_mod_set_inventory_ingestion_authorized", "companion_coverage_ingestion_authorized", "durable_pass_invalidation_authorized", "event182_authorized", "game_or_mo2_access_authorized", "historical_modlifecycle_evaluator_invocation_authorized", "modset_completeness_audit_authorized", "modset_completeness_claim_authorized", "operational_capacity_consumption_authorized", "production_merge_authorized", "public_release_authorized", "public_snapshot_authorized", "replacement_admission_authorized", "runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized", "windows_race_pass_claimed", "windows_race_tests_executed"}
	if len(lanes) != len(pass)+len(denied)+1 {
		t.Fatal("validation lane cardinality drifted")
	}
	for _, key := range pass {
		if lanes[key] != "PASS" {
			t.Fatalf("lane drifted: %s", key)
		}
	}
	for _, key := range denied {
		if lanes[key] != false {
			t.Fatalf("lane authority drifted: %s", key)
		}
	}
	if lanes["windows_race"] != "BLOCKED_NO_PINNED_ATTESTED_WINDOWS_C_TOOLCHAIN" {
		t.Fatal("race truth drifted")
	}
	assertSafetyMSCA(t, receipt["safety_boundary"])
}

func mscaContractKeys() []string {
	return strings.Fields("schema_version scope development_only planning_only read_only consumes_event_identity canonical_gap_register_issue gap_item status selection_trusted_predecessor_required historical_modset_companion_coverage_checkpoint_binding_required canonical_mod_set_evidence_required exact_missing_feature_companion_binding_evidence_required exact_companion_set_usage_evidence_required canonical_companion_feature_order_evidence_required companion_assignment_identity_binding_evidence_required modset_completeness_fail_closed_required historical_modlifecycle_evaluator_invocation_authorized mod_set_policy_ingestion_authorized canonical_mod_set_inventory_ingestion_authorized candidate_mod_inventory_ingestion_authorized replacement_set_graph_ingestion_authorized feature_ontology_ingestion_authorized companion_coverage_ingestion_authorized modset_completeness_audit_authorized modset_completeness_claim_authorized replacement_admission_authorized durable_pass_invalidation_authorized stale_pass_retirement_authorized exact_contract_top_level_fields_required exact_receipt_top_level_fields_required exact_validation_lanes_required exact_safety_boundary_required full_repository_regression_required go_mod_verify_required go_vet_required utf8_secret_scan_required utf16_secret_scan_required reproducible_windows_runtime_identity_required read_only_hardware_validation_required self_hosted_codeql_sarif_required receipt_only_child_required receipt_head_revalidation_required operational_capacity_consumption_authorized game_or_mo2_access_authorized execution_authority_granted capture_authority_granted mutation_authority_granted event182_authorized production_merge_authorized public_release_authorized source_promotion_authorized predecessor_receipt_head predecessor_receipt_path predecessor_receipt_sha256 historical_modset_receipt_head historical_modset_receipt_path historical_modset_receipt_sha256 workflow_path governance_test_path implementation_paths predecessor_blobs historical_modset_blobs bound_file_sha256 safety_boundary")
}

func mscaReceiptKeys() []string {
	return strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_sha256 historical_modset_receipt_head historical_modset_receipt_sha256 non_self_validating_receipt implementation_validation_completed_before_receipt_creation receipt_commit_validates_itself receipt_containing_head_requires_independent_revalidation implementation_file_sha256 validation_lanes operational_capacity_consumption_authorized game_or_mo2_access_authorized execution_authority_granted capture_authority_granted mutation_authority_granted event182_authorized production_merge_authorized public_release_authorized source_promotion_authorized safety_boundary")
}

func decodeMSCA(t *testing.T, raw []byte, keys []string) map[string]any {
	t.Helper()
	if err := parseMSCA(raw, keys); err != nil {
		t.Fatal(err)
	}
	var value map[string]any
	if err := json.Unmarshal(raw, &value); err != nil {
		t.Fatal(err)
	}
	return value
}

func parseMSCA(raw []byte, keys []string) error {
	if err := rejectDuplicateJSONKeys(raw); err != nil {
		return err
	}
	var value map[string]json.RawMessage
	if err := json.Unmarshal(raw, &value); err != nil {
		return err
	}
	got := make([]string, 0, len(value))
	for key := range value {
		got = append(got, key)
	}
	sort.Strings(got)
	want := append([]string(nil), keys...)
	sort.Strings(want)
	if !reflect.DeepEqual(got, want) {
		return fmt.Errorf("exact key mismatch")
	}
	return nil
}

func malformedMSCA(raw []byte) map[string][]byte {
	return map[string][]byte{
		"duplicate": append([]byte(`{"scope":"duplicate",`), raw[1:]...),
		"unknown":   append([]byte(`{"unknown":false,`), raw[1:]...),
		"missing":   []byte(strings.Replace(string(raw), `"scope"`, `"scope_removed"`, 1)),
	}
}

func assertStringMSCA(t *testing.T, value map[string]any, key, want string) {
	t.Helper()
	if value[key] != want {
		t.Fatalf("%s drifted", key)
	}
}

func stringsFromMSCA(t *testing.T, value any) []string {
	t.Helper()
	array, ok := value.([]any)
	if !ok {
		t.Fatal("not string array")
	}
	out := make([]string, len(array))
	for i, item := range array {
		var ok bool
		out[i], ok = item.(string)
		if !ok {
			t.Fatal("not string")
		}
	}
	return out
}

func stringMapMSCA(t *testing.T, value any) map[string]string {
	t.Helper()
	object, ok := value.(map[string]any)
	if !ok {
		t.Fatal("not object")
	}
	out := make(map[string]string, len(object))
	for key, value := range object {
		text, ok := value.(string)
		if !ok {
			t.Fatal("not string map")
		}
		out[key] = text
	}
	return out
}

func verifyBlobMapMSCA(t *testing.T, commit string, value any, count int) {
	t.Helper()
	object := stringMapMSCA(t, value)
	if len(object) != count {
		t.Fatal("blob cardinality")
	}
	for path, want := range object {
		command := exec.Command("git", "rev-parse", fmt.Sprintf("%s:%s", commit, path))
		command.Dir = repositoryRoot(t)
		out, err := command.Output()
		if err != nil || strings.TrimSpace(string(out)) != want {
			t.Fatalf("blob drifted: %s", path)
		}
	}
}

func fileHashMSCA(t *testing.T, path string) string {
	t.Helper()
	raw, err := os.ReadFile(mscaPath(t, path))
	if err != nil {
		t.Fatal(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func assertSafetyMSCA(t *testing.T, value any) {
	t.Helper()
	object, ok := value.(map[string]any)
	if !ok {
		t.Fatal("safety boundary is not an object")
	}
	want := strings.Fields("automatic_mod_deletion_authorized cloud_automatic_invocation_authorized config_or_driver_write_authorized event182_authorized filesystem_mutation_authorized formal_profile_write_authorized game_or_mo2_access_authorized game_or_mo2_execution_authorized installation_authorized load_order_apply_authorized loot_apply_authorized mod_activation_authorized operational_capacity_consumption_authorized process_termination_authorized production_merge_authorized public_release_authorized runtime_action_authorized runtime_capture_authorized runtime_input_authorized runtime_launch_authorized runtime_operational_execution_authorized save_or_cosave_write_authorized skse_launch_authorized source_promotion_authorized")
	got := make([]string, 0, len(object))
	for key, value := range object {
		got = append(got, key)
		if value != false {
			t.Fatalf("safety authority: %s", key)
		}
	}
	sort.Strings(got)
	sort.Strings(want)
	if !reflect.DeepEqual(got, want) {
		t.Fatal("exact safety boundary drifted")
	}
}

func mscaPath(t *testing.T, path string) string {
	t.Helper()
	return filepath.Join(repositoryRoot(t), filepath.FromSlash(path))
}
