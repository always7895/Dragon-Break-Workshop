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

const dpiContract = "config/post-event181-durable-pass-invalidation-selection-trusted-localization-completeness-blockade-v1-retry2-contract.json"
const dpiReceipt = "config/post-event181-durable-pass-invalidation-selection-trusted-localization-completeness-blockade-v1-retry2-validation-receipt.json"
const dpiWorkflow = ".github/workflows/pr-post-event181-durable-pass-invalidation-selection-trusted-localization-completeness-blockade-v1-retry2-self-hosted-validation.yml"
const dpiSource = "internal/durablepassinvalidation/selection_trusted_localization_completeness_blockade.go"
const dpiSourceTest = "internal/durablepassinvalidation/selection_trusted_localization_completeness_blockade_test.go"
const dpiGov = "internal/projectgovernance/post_event181_durable_pass_invalidation_selection_trusted_localization_completeness_blockade_v1_test.go"

func TestPostEvent181DurablePASSInvalidationSelectionTrustedLocalizationCompletenessBlockadeV1ContractAndOptionalReceipt(t *testing.T) {
	raw, err := os.ReadFile(dpiPath(t, dpiContract))
	if err != nil {
		t.Fatal(err)
	}
	c := decodeDPI(t, raw, dpiContractKeys())
	assertStringDPI(t, c, "schema_version", "modops.post-event181-durable-pass-invalidation-selection-trusted-localization-completeness-blockade-contract.v1")
	assertStringDPI(t, c, "scope", "DEVELOPMENT_ONLY_POST_EVENT181_DURABLE_PASS_INVALIDATION_SELECTION_TRUSTED_LOCALIZATION_COMPLETENESS_BLOCKADE_V1_RETRY2")
	assertStringDPI(t, c, "gap_item", "DURABLE_PASS_INVALIDATION")
	assertStringDPI(t, c, "status", "VALIDATION_REQUIRED")
	if c["canonical_gap_register_issue"].(float64) != 120 {
		t.Fatal("gap register drifted")
	}
	trueKeys := []string{"development_only", "planning_only", "read_only", "selection_trusted_predecessor_required", "historical_durable_pass_checkpoint_binding_required", "invalidation_policy_evidence_required", "invalidation_trigger_evidence_required", "dependency_fanout_evidence_required", "evidence_revocation_handling_required", "stale_pass_retirement_required", "replacement_pass_requires_fresh_admission", "exact_contract_top_level_fields_required", "exact_receipt_top_level_fields_required", "exact_validation_lanes_required", "exact_safety_boundary_required", "full_repository_regression_required", "go_mod_verify_required", "go_vet_required", "utf8_secret_scan_required", "utf16_secret_scan_required", "reproducible_windows_runtime_identity_required", "read_only_hardware_validation_required", "self_hosted_codeql_sarif_required", "receipt_only_child_required", "receipt_head_revalidation_required"}
	falseKeys := []string{"consumes_event_identity", "implicit_partial_lane_reuse_authorized", "implicit_escalation_authorized", "durable_pass_invalidation_authorized", "durable_pass_state_mutation_authorized", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"}
	for _, key := range trueKeys {
		if c[key] != true {
			t.Fatalf("required control drifted: %s", key)
		}
	}
	for _, key := range falseKeys {
		if c[key] != false {
			t.Fatalf("authority drifted: %s", key)
		}
	}
	assertStringDPI(t, c, "predecessor_receipt_head", "a58b5006c5d225a8acb4184d87a667bbe32d4f4e")
	assertStringDPI(t, c, "predecessor_receipt_sha256", "CF8B93732593ACB869FFE08228A3508EEDF88896E3DD433714D17CB441DC576D")
	assertStringDPI(t, c, "historical_durable_pass_receipt_head", "117053164bb6a3777a2cd38a283715144d0e9ae3")
	assertStringDPI(t, c, "historical_durable_pass_receipt_sha256", "AA85A36771426A513EB8C3F0872E40C09E48B2F5DC5802A34CD857C242F0E0C4")
	paths := stringsFromDPI(t, c["implementation_paths"])
	wantPaths := []string{dpiContract, dpiSource, dpiSourceTest, dpiGov}
	if !reflect.DeepEqual(paths, wantPaths) {
		t.Fatal("implementation paths drifted")
	}
	verifyBlobMapDPI(t, "a58b5006c5d225a8acb4184d87a667bbe32d4f4e", c["predecessor_blobs"], 6)
	verifyBlobMapDPI(t, "117053164bb6a3777a2cd38a283715144d0e9ae3", c["historical_durable_pass_blobs"], 6)
	bound := stringMapDPI(t, c["bound_file_sha256"])
	for _, path := range []string{dpiWorkflow, dpiSource, dpiSourceTest, dpiGov} {
		if bound[path] != fileHashDPI(t, path) {
			t.Fatalf("bound file drifted: %s", path)
		}
	}
	assertSafetyDPI(t, c["safety_boundary"])
	if _, err := os.Stat(dpiPath(t, dpiReceipt)); os.IsNotExist(err) {
		return
	} else if err != nil {
		t.Fatal(err)
	}
	validateReceiptDPI(t, c)
}

func TestPostEvent181DurablePASSInvalidationSelectionTrustedLocalizationCompletenessBlockadeV1RejectsMalformedJSON(t *testing.T) {
	raw, err := os.ReadFile(dpiPath(t, dpiContract))
	if err != nil {
		t.Fatal(err)
	}
	for name, candidate := range malformedDPI(raw) {
		t.Run(name, func(t *testing.T) {
			if parseDPI(candidate, dpiContractKeys()) == nil {
				t.Fatal("malformed contract admitted")
			}
		})
	}
	if raw, err = os.ReadFile(dpiPath(t, dpiReceipt)); os.IsNotExist(err) {
		return
	} else if err != nil {
		t.Fatal(err)
	}
	for name, candidate := range malformedDPI(raw) {
		t.Run("receipt-"+name, func(t *testing.T) {
			if parseDPI(candidate, dpiReceiptKeys()) == nil {
				t.Fatal("malformed receipt admitted")
			}
		})
	}
}

func validateReceiptDPI(t *testing.T, contract map[string]any) {
	raw, err := os.ReadFile(dpiPath(t, dpiReceipt))
	if err != nil {
		t.Fatal(err)
	}
	r := decodeDPI(t, raw, dpiReceiptKeys())
	assertStringDPI(t, r, "schema_version", "modops.post-event181-durable-pass-invalidation-selection-trusted-localization-completeness-blockade-validation-receipt.v1")
	assertStringDPI(t, r, "scope", contract["scope"].(string))
	assertStringDPI(t, r, "status", "VALIDATED_PENDING_RECEIPT_HEAD_REVALIDATION")
	assertStringDPI(t, r, "predecessor_receipt_head", contract["predecessor_receipt_head"].(string))
	assertStringDPI(t, r, "historical_durable_pass_receipt_head", contract["historical_durable_pass_receipt_head"].(string))
	for _, key := range []string{"development_only", "non_self_validating_receipt", "implementation_validation_completed_before_receipt_creation", "receipt_containing_head_requires_independent_revalidation"} {
		if r[key] != true {
			t.Fatalf("receipt chronology drifted: %s", key)
		}
	}
	for _, key := range []string{"consumes_event_identity", "receipt_commit_validates_itself", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "execution_authority_granted", "capture_authority_granted", "mutation_authority_granted", "event182_authorized", "production_merge_authorized", "public_release_authorized", "source_promotion_authorized"} {
		if r[key] != false {
			t.Fatalf("receipt authority drifted: %s", key)
		}
	}
	hashes := stringMapDPI(t, r["implementation_file_sha256"])
	for _, path := range stringsFromDPI(t, contract["implementation_paths"]) {
		if hashes[path] != fileHashDPI(t, path) {
			t.Fatalf("receipt hash drifted: %s", path)
		}
	}
	lanes := r["validation_lanes"].(map[string]any)
	pass := []string{"canonical_formatting", "clean_tree", "codeql_sarif", "dependency_fanout_blockade", "durable_pass_invalidation_blockade", "evidence_revocation_blockade", "exact_contract_top_level_fields", "exact_head_checkout", "exact_receipt_top_level_fields", "exact_safety_boundary", "exact_validation_lanes", "full_repository_regression_without_receipt_test_skips", "go_mod_verify", "go_vet", "historical_durable_pass_checkpoint_binding", "legacy_3000_5000_scale_continuity", "predecessor_receipt_continuity", "read_only_hardware_validation", "replacement_pass_fresh_admission_blockade", "reproducible_windows_runtime_identity", "scheme_b_isolation", "stale_pass_retirement_blockade", "utf16_secret_scan", "utf8_secret_scan"}
	denied := []string{"durable_pass_invalidation_authorized", "durable_pass_state_mutation_authorized", "event182_authorized", "game_or_mo2_access_authorized", "implicit_escalation_authorized", "implicit_partial_lane_reuse_authorized", "operational_capacity_consumption_authorized", "production_merge_authorized", "public_release_authorized", "public_snapshot_authorized", "runtime_execution_capture_or_mutation_authority_granted", "source_promotion_authorized", "windows_race_pass_claimed", "windows_race_tests_executed"}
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
	assertSafetyDPI(t, r["safety_boundary"])
}

func dpiContractKeys() []string {
	return strings.Fields("schema_version scope development_only planning_only read_only consumes_event_identity canonical_gap_register_issue gap_item status selection_trusted_predecessor_required historical_durable_pass_checkpoint_binding_required invalidation_policy_evidence_required invalidation_trigger_evidence_required dependency_fanout_evidence_required evidence_revocation_handling_required stale_pass_retirement_required replacement_pass_requires_fresh_admission implicit_partial_lane_reuse_authorized implicit_escalation_authorized durable_pass_invalidation_authorized durable_pass_state_mutation_authorized exact_contract_top_level_fields_required exact_receipt_top_level_fields_required exact_validation_lanes_required exact_safety_boundary_required full_repository_regression_required go_mod_verify_required go_vet_required utf8_secret_scan_required utf16_secret_scan_required reproducible_windows_runtime_identity_required read_only_hardware_validation_required self_hosted_codeql_sarif_required receipt_only_child_required receipt_head_revalidation_required operational_capacity_consumption_authorized game_or_mo2_access_authorized execution_authority_granted capture_authority_granted mutation_authority_granted event182_authorized production_merge_authorized public_release_authorized source_promotion_authorized predecessor_receipt_head predecessor_receipt_path predecessor_receipt_sha256 historical_durable_pass_receipt_head historical_durable_pass_receipt_path historical_durable_pass_receipt_sha256 workflow_path governance_test_path implementation_paths predecessor_blobs historical_durable_pass_blobs bound_file_sha256 safety_boundary")
}
func dpiReceiptKeys() []string {
	return strings.Fields("schema_version scope status development_only consumes_event_identity predecessor_receipt_head predecessor_receipt_sha256 historical_durable_pass_receipt_head historical_durable_pass_receipt_sha256 non_self_validating_receipt implementation_validation_completed_before_receipt_creation receipt_commit_validates_itself receipt_containing_head_requires_independent_revalidation implementation_file_sha256 validation_lanes operational_capacity_consumption_authorized game_or_mo2_access_authorized execution_authority_granted capture_authority_granted mutation_authority_granted event182_authorized production_merge_authorized public_release_authorized source_promotion_authorized safety_boundary")
}

func decodeDPI(t *testing.T, raw []byte, keys []string) map[string]any {
	t.Helper()
	if err := parseDPI(raw, keys); err != nil {
		t.Fatal(err)
	}
	var v map[string]any
	if err := json.Unmarshal(raw, &v); err != nil {
		t.Fatal(err)
	}
	return v
}
func parseDPI(raw []byte, keys []string) error {
	if err := rejectDuplicateJSONKeys(raw); err != nil {
		return err
	}
	var v map[string]json.RawMessage
	if err := json.Unmarshal(raw, &v); err != nil {
		return err
	}
	got := make([]string, 0, len(v))
	for k := range v {
		got = append(got, k)
	}
	sort.Strings(got)
	keys = append([]string(nil), keys...)
	sort.Strings(keys)
	if !reflect.DeepEqual(got, keys) {
		return fmt.Errorf("exact key mismatch")
	}
	return nil
}
func malformedDPI(raw []byte) map[string][]byte {
	return map[string][]byte{"duplicate": append([]byte(`{"scope":"duplicate",`), raw[1:]...), "unknown": append([]byte(`{"unknown":false,`), raw[1:]...), "missing": []byte(strings.Replace(string(raw), `"scope"`, `"scope_removed"`, 1))}
}
func assertStringDPI(t *testing.T, v map[string]any, key, want string) {
	t.Helper()
	if v[key] != want {
		t.Fatalf("%s drifted", key)
	}
}
func stringsFromDPI(t *testing.T, value any) []string {
	t.Helper()
	a, ok := value.([]any)
	if !ok {
		t.Fatal("not string array")
	}
	out := make([]string, len(a))
	for i, v := range a {
		var ok bool
		out[i], ok = v.(string)
		if !ok {
			t.Fatal("not string")
		}
	}
	return out
}
func stringMapDPI(t *testing.T, value any) map[string]string {
	t.Helper()
	m, ok := value.(map[string]any)
	if !ok {
		t.Fatal("not object")
	}
	out := map[string]string{}
	for k, v := range m {
		s, ok := v.(string)
		if !ok {
			t.Fatal("not string map")
		}
		out[k] = s
	}
	return out
}
func verifyBlobMapDPI(t *testing.T, commit string, value any, count int) {
	t.Helper()
	m := stringMapDPI(t, value)
	if len(m) != count {
		t.Fatal("blob cardinality")
	}
	for p, w := range m {
		cmd := exec.Command("git", "rev-parse", fmt.Sprintf("%s:%s", commit, p))
		cmd.Dir = repositoryRoot(t)
		out, err := cmd.Output()
		if err != nil || strings.TrimSpace(string(out)) != w {
			t.Fatalf("blob drifted: %s", p)
		}
	}
}
func fileHashDPI(t *testing.T, path string) string {
	t.Helper()
	raw, err := os.ReadFile(dpiPath(t, path))
	if err != nil {
		t.Fatal(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
func assertSafetyDPI(t *testing.T, value any) {
	t.Helper()
	m, ok := value.(map[string]any)
	if !ok || len(m) != 24 {
		t.Fatal("safety cardinality")
	}
	for k, v := range m {
		if v != false {
			t.Fatalf("safety authority: %s", k)
		}
	}
}

func dpiPath(t *testing.T, path string) string {
	t.Helper()
	return filepath.Join(repositoryRoot(t), filepath.FromSlash(path))
}
