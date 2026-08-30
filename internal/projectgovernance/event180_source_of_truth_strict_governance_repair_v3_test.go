package projectgovernance

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"strings"
	"testing"
)

const (
	strictRepairContract = "config/event180-source-of-truth-strict-governance-repair-v3-contract.json"
	strictRepairReceipt  = "config/event180-source-of-truth-strict-governance-repair-v3-validation-receipt.json"
	strictRepairWorkflow = ".github/workflows/pr-event180-source-of-truth-strict-governance-repair-v3-self-hosted-validation.yml"
	strictRepairTest     = "internal/projectgovernance/event180_source_of_truth_strict_governance_repair_v3_test.go"
	strictRepairSyncTest = "internal/projectgovernance/event180_source_of_truth_governance_sync_v1_test.go"
	strictRepairPred     = "config/event180-source-of-truth-governance-sync-v1-validation-receipt.json"
	strictRepairDoc      = "docs/PROJECT_GOVERNANCE.md"
)

var strictRepairAuthorityKeys = []string{
	"automatic_mod_deletion_authorized", "cloud_automatic_invocation_authorized", "config_or_driver_write_authorized",
	"event182_authorized", "filesystem_mutation_authorized", "formal_profile_write_authorized",
	"game_or_mo2_access_authorized", "game_or_mo2_execution_authorized", "installation_authorized",
	"loot_or_load_order_apply_authorized", "mod_activation_authorized", "operational_capacity_consumption_authorized",
	"process_termination_authorized", "production_merge_authorized", "public_release_authorized",
	"runtime_action_authorized", "runtime_capture_authorized", "runtime_input_authorized", "runtime_launch_authorized",
	"runtime_operational_execution_authorized", "save_or_cosave_write_authorized", "shader_or_postprocess_injection_authorized",
	"skse_launch_authorized", "source_promotion_authorized",
}

var strictRepairContractKeys = []string{
	"authority_boundary", "bound_file_sha256", "consumes_event_identity", "development_only",
	"event181_allocation_eligible_after_independent_revalidation", "event181_allocation_must_remain_model_only",
	"event181_may_claim_runtime_authorization_or_runtime_evidence", "governance_document_path", "machine_registry_path",
	"predecessor_receipt_path", "predecessor_receipt_sha256", "public_release_boundary", "receipt_binding",
	"schema_version", "scope", "strict_json_requirements", "workflow_path",
}

var strictRepairReceiptKeys = []string{
	"authority_boundary", "development_only", "implementation_file_sha256",
	"implementation_validation_completed_before_receipt_creation", "non_self_validating_receipt",
	"predecessor_receipt_sha256", "public_release_boundary", "receipt_commit_validates_itself",
	"receipt_containing_head_requires_independent_revalidation", "schema_version", "scope", "status", "validation_lanes",
}

var strictRepairLaneKeys = []string{
	"canonical_formatting", "duplicate_key_rejection", "event181_allocation_authorized", "event182_authorized",
	"exact_contract_top_level_fields", "exact_head_checkout", "exact_receipt_top_level_fields",
	"exact_safety_boundary", "exact_validation_lanes", "full_repository_regression_without_receipt_test_skips",
	"go_mod_verify", "go_vet", "legacy_3000_5000_scale_continuity", "operational_capacity_consumption_authorized",
	"game_or_mo2_access_authorized", "read_only_hardware_validation", "reproducible_windows_runtime_identity",
	"scheme_b_isolation", "self_hosted_codeql_sarif", "source_of_truth_receipt_continuity",
	"successor_aware_governance_registry_drift_regression", "strict_unknown_field_rejection",
	"utf16_secret_scan", "utf8_secret_scan", "windows_race", "windows_race_pass_claimed", "windows_race_tests_executed",
}

var strictRepairPublicKeys = []string{
	"clean_export_without_inherited_git_history_required_before_future_public_snapshot",
	"development_commit_identity_allowed_in_public_facing_output",
	"development_repository_identity_allowed_in_public_facing_output",
	"local_absolute_path_allowed_in_public_facing_output", "privacy_or_secret_finding_fails_closed",
	"public_snapshot_authorized", "required_privacy_check", "workflow_job_check_artifact_identity_allowed_in_public_facing_output",
}

func TestEvent180SourceOfTruthStrictGovernanceRepairV3ContractAndOptionalReceipt(t *testing.T) {
	root := repositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, strictRepairContract)
	m, err := strictRepairObject(raw, strictRepairContractKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(m, "schema_version") != "modops.event180-source-of-truth-strict-governance-repair-contract.v3" ||
		strictRepairString(m, "scope") != "DEVELOPMENT_ONLY_POST_EVENT180_SOURCE_OF_TRUTH_STRICT_GOVERNANCE_REPAIR_V3" ||
		!strictRepairBool(m, "development_only") || strictRepairBool(m, "consumes_event_identity") ||
		!strictRepairBool(m, "event181_allocation_eligible_after_independent_revalidation") ||
		!strictRepairBool(m, "event181_allocation_must_remain_model_only") ||
		strictRepairBool(m, "event181_may_claim_runtime_authorization_or_runtime_evidence") {
		t.Fatal("strict repair identity or Event181 sequencing drifted")
	}
	if strictRepairString(m, "predecessor_receipt_path") != strictRepairPred ||
		strictRepairString(m, "workflow_path") != strictRepairWorkflow ||
		strictRepairString(m, "governance_document_path") != strictRepairDoc ||
		strictRepairString(m, "machine_registry_path") != "config/project-event-registry.json" {
		t.Fatal("strict repair path binding drifted")
	}
	assertStrictRepairHash(t, root, strictRepairString(m, "predecessor_receipt_sha256"), strictRepairPred)
	assertStrictRepairTrueMap(t, strictRepairMap(m, "strict_json_requirements"), []string{
		"duplicate_key_rejection", "exact_contract_top_level_fields", "exact_receipt_top_level_fields",
		"exact_safety_boundary", "exact_validation_lanes", "strict_unknown_field_rejection",
		"successor_aware_governance_registry_drift_regression",
	})
	assertStrictRepairClosed(t, strictRepairMap(m, "authority_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(m, "public_release_boundary"))
	bound := strictRepairMap(m, "bound_file_sha256")
	wantBound := []string{strictRepairWorkflow, strictRepairPred, strictRepairDoc, strictRepairTest, strictRepairSyncTest}
	if err := strictRepairExactKeys(bound, wantBound); err != nil {
		t.Fatal(err)
	}
	bindingRef := "HEAD"
	receiptTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", strictRepairReceipt))
	if len(receiptTouch) > 1 {
		t.Fatal("strict repair receipt introduction is not unique")
	}
	if len(receiptTouch) == 1 {
		receiptParents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptTouch[0]))
		if len(receiptParents) != 2 {
			t.Fatal("strict repair receipt must have one parent")
		}
		bindingRef = receiptParents[1]
	}
	for _, path := range wantBound {
		want := strictRepairString(bound, path)
		if !event176CapabilityValidSHA256(want) || event176CapabilitySHA256(event176GitFileBytes(t, root, bindingRef, path)) != want {
			t.Fatalf("strict repair implementation-parent SHA-256 mismatch: %s", path)
		}
	}

	workflowTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", strictRepairWorkflow))
	predTouch := nonEmptyLines(gitOutput(t, root, "log", "--format=%H", "--", strictRepairPred))
	if len(workflowTouch) != 1 || len(predTouch) != 1 {
		t.Fatal("strict repair workflow or predecessor introduction is not unique")
	}
	routing := workflowTouch[0]
	parents := strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", routing))
	if len(parents) != 2 || parents[1] != predTouch[0] {
		t.Fatal("strict repair routing is not direct predecessor receipt child")
	}
	if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", predTouch[0], routing)); len(delta) != 1 || delta[0] != strictRepairWorkflow {
		t.Fatalf("strict repair routing delta: %v", delta)
	}

	if len(receiptTouch) == 1 {
		parents = strings.Fields(gitOutput(t, root, "rev-list", "--parents", "-n", "1", receiptTouch[0]))
		if len(parents) != 2 {
			t.Fatal("strict repair receipt must have one parent")
		}
		bindingRef = parents[1]
		if delta := nonEmptyLines(gitOutput(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", bindingRef, receiptTouch[0])); len(delta) != 1 || delta[0] != strictRepairReceipt {
			t.Fatalf("strict repair receipt delta: %v", delta)
		}
	}
	implDelta := nonEmptyLines(gitOutput(t, root, "diff", "--name-only", routing+".."+bindingRef))
	sort.Strings(implDelta)
	wantImpl := []string{strictRepairContract, strictRepairDoc, strictRepairTest, strictRepairSyncTest}
	sort.Strings(wantImpl)
	if !reflect.DeepEqual(implDelta, wantImpl) {
		t.Fatalf("strict repair implementation delta: %v", implDelta)
	}

	receiptRaw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(strictRepairReceipt)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	r, err := strictRepairObject(receiptRaw, strictRepairReceiptKeys)
	if err != nil {
		t.Fatal(err)
	}
	if strictRepairString(r, "status") != "VALIDATED_STRICT_GOVERNANCE_REPAIR_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!strictRepairBool(r, "non_self_validating_receipt") ||
		!strictRepairBool(r, "implementation_validation_completed_before_receipt_creation") ||
		strictRepairBool(r, "receipt_commit_validates_itself") ||
		!strictRepairBool(r, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("strict repair receipt sequencing drifted")
	}
	files := strictRepairMap(r, "implementation_file_sha256")
	wantFiles := []string{strictRepairWorkflow, strictRepairPred, strictRepairDoc, strictRepairTest, strictRepairSyncTest, strictRepairContract}
	if err := strictRepairExactKeys(files, wantFiles); err != nil {
		t.Fatal(err)
	}
	for _, path := range wantFiles {
		want := strictRepairString(files, path)
		got := event176CapabilitySHA256(event176GitFileBytes(t, root, bindingRef, path))
		if got != want {
			t.Fatalf("receipt binding mismatch: %s", path)
		}
	}
	lanes := strictRepairMap(r, "validation_lanes")
	if err := strictRepairExactKeys(lanes, strictRepairLaneKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range strictRepairLaneKeys {
		switch key {
		case "windows_race":
			if strictRepairString(lanes, key) != "PASS" && strictRepairString(lanes, key) != "DEFERRED_NO_GCC" {
				t.Fatal("invalid race classification")
			}
		case "windows_race_tests_executed", "windows_race_pass_claimed", "operational_capacity_consumption_authorized",
			"game_or_mo2_access_authorized", "event181_allocation_authorized", "event182_authorized":
			if strictRepairBool(lanes, key) {
				t.Fatalf("lane %s widened authority", key)
			}
		default:
			if strictRepairString(lanes, key) != "PASS" {
				t.Fatalf("lane %s is not PASS", key)
			}
		}
	}
	assertStrictRepairClosed(t, strictRepairMap(r, "authority_boundary"))
	assertStrictRepairPublic(t, strictRepairMap(r, "public_release_boundary"))
}

func TestEvent180SourceOfTruthStrictGovernanceRepairV3RejectsMalformedJSON(t *testing.T) {
	root := repositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, strictRepairContract)
	duplicate := bytes.Replace(raw, []byte(`"scope":`), []byte(`"scope":"duplicate","scope":`), 1)
	if _, err := strictRepairObject(duplicate, strictRepairContractKeys); err == nil {
		t.Fatal("duplicate Contract key accepted")
	}
	var m map[string]any
	if err := json.Unmarshal(raw, &m); err != nil {
		t.Fatal(err)
	}
	m["unknown_top_level"] = true
	mutated, _ := json.Marshal(m)
	if _, err := strictRepairObject(mutated, strictRepairContractKeys); err == nil {
		t.Fatal("unknown Contract key accepted")
	}
	m = map[string]any{}
	if err := json.Unmarshal(raw, &m); err != nil {
		t.Fatal(err)
	}
	m["authority_boundary"].(map[string]any)["unknown_authority"] = false
	mutated, _ = json.Marshal(m)
	if parsed, err := strictRepairObject(mutated, strictRepairContractKeys); err == nil {
		if strictRepairExactKeys(strictRepairMap(parsed, "authority_boundary"), strictRepairAuthorityKeys) == nil {
			t.Fatal("unknown authority key accepted")
		}
	}
}

func TestProjectGovernanceMirrorTracksMachineRegistry(t *testing.T) {
	root := repositoryRoot(t)
	raw := event176CapabilityReadFile(t, root, "config/project-event-registry.json")
	registry, err := strictRepairObject(raw, []string{
		"active_allocations", "allocation_policy", "canonical_roadmaps", "development_only", "historical_event_range",
		"latest_independently_validated_event", "latest_independently_validated_receipt_sha", "next_unallocated_event",
		"safety_boundary", "schema_version",
	})
	if err != nil {
		t.Fatal(err)
	}
	allocations, ok := registry["active_allocations"].([]any)
	if !ok {
		t.Fatal("active_allocations is not array")
	}
	var mirror strings.Builder
	mirror.WriteString("<!-- BEGIN MACHINE-READABLE EVENT REGISTRY MIRROR -->\n")
	fmt.Fprintf(&mirror, "latest_independently_validated_event=%s\n", strictRepairNumber(registry, "latest_independently_validated_event"))
	for _, value := range allocations {
		a, ok := value.(map[string]any)
		if !ok {
			t.Fatal("allocation is not object")
		}
		if err := strictRepairExactKeys(a, []string{"first_event", "last_event", "track_id"}); err != nil {
			t.Fatal(err)
		}
		fmt.Fprintf(&mirror, "active_allocation=%s..%s:%s\n", strictRepairNumber(a, "first_event"), strictRepairNumber(a, "last_event"), strictRepairString(a, "track_id"))
	}
	fmt.Fprintf(&mirror, "next_unallocated_event=%s\n", strictRepairNumber(registry, "next_unallocated_event"))
	mirror.WriteString("<!-- END MACHINE-READABLE EVENT REGISTRY MIRROR -->")
	doc := string(event176CapabilityReadFile(t, root, strictRepairDoc))
	if strings.Count(doc, mirror.String()) != 1 {
		t.Fatal("PROJECT_GOVERNANCE mirror does not match current machine registry")
	}
}

func strictRepairObject(raw []byte, keys []string) (map[string]any, error) {
	if err := strictRepairRejectDuplicates(raw); err != nil {
		return nil, err
	}
	d := json.NewDecoder(bytes.NewReader(raw))
	d.UseNumber()
	var m map[string]any
	if err := d.Decode(&m); err != nil {
		return nil, err
	}
	if err := d.Decode(&struct{}{}); err != io.EOF {
		return nil, errors.New("trailing JSON content")
	}
	if err := strictRepairExactKeys(m, keys); err != nil {
		return nil, err
	}
	return m, nil
}

func strictRepairRejectDuplicates(raw []byte) error {
	d := json.NewDecoder(bytes.NewReader(raw))
	d.UseNumber()
	if err := strictRepairWalk(d); err != nil {
		return err
	}
	if _, err := d.Token(); err != io.EOF {
		return errors.New("trailing JSON content")
	}
	return nil
}

func strictRepairWalk(d *json.Decoder) error {
	tok, err := d.Token()
	if err != nil {
		return err
	}
	delim, ok := tok.(json.Delim)
	if !ok {
		return nil
	}
	switch delim {
	case '{':
		seen := map[string]bool{}
		for d.More() {
			keyToken, err := d.Token()
			if err != nil {
				return err
			}
			key, ok := keyToken.(string)
			if !ok || seen[key] {
				return fmt.Errorf("duplicate or invalid object key %v", keyToken)
			}
			seen[key] = true
			if err := strictRepairWalk(d); err != nil {
				return err
			}
		}
	case '[':
		for d.More() {
			if err := strictRepairWalk(d); err != nil {
				return err
			}
		}
	default:
		return errors.New("unexpected JSON delimiter")
	}
	_, err = d.Token()
	return err
}

func strictRepairExactKeys(m map[string]any, want []string) error {
	got := make([]string, 0, len(m))
	for key := range m {
		got = append(got, key)
	}
	sort.Strings(got)
	w := append([]string(nil), want...)
	sort.Strings(w)
	if !reflect.DeepEqual(got, w) {
		return fmt.Errorf("keys = %v, want %v", got, w)
	}
	return nil
}

func strictRepairMap(m map[string]any, key string) map[string]any {
	v, ok := m[key].(map[string]any)
	if !ok {
		panic(key + " is not object")
	}
	return v
}

func strictRepairString(m map[string]any, key string) string {
	v, ok := m[key].(string)
	if !ok {
		panic(key + " is not string")
	}
	return v
}

func strictRepairBool(m map[string]any, key string) bool {
	v, ok := m[key].(bool)
	if !ok {
		panic(key + " is not bool")
	}
	return v
}

func strictRepairNumber(m map[string]any, key string) string {
	v, ok := m[key].(json.Number)
	if !ok {
		panic(key + " is not number")
	}
	return v.String()
}

func assertStrictRepairClosed(t *testing.T, m map[string]any) {
	t.Helper()
	if err := strictRepairExactKeys(m, strictRepairAuthorityKeys); err != nil {
		t.Fatal(err)
	}
	for _, key := range strictRepairAuthorityKeys {
		if strictRepairBool(m, key) {
			t.Fatalf("authority %s is open", key)
		}
	}
}

func assertStrictRepairTrueMap(t *testing.T, m map[string]any, keys []string) {
	t.Helper()
	if err := strictRepairExactKeys(m, keys); err != nil {
		t.Fatal(err)
	}
	for _, key := range keys {
		if !strictRepairBool(m, key) {
			t.Fatalf("%s is false", key)
		}
	}
}

func assertStrictRepairPublic(t *testing.T, m map[string]any) {
	t.Helper()
	if err := strictRepairExactKeys(m, strictRepairPublicKeys); err != nil {
		t.Fatal(err)
	}
	if strictRepairBool(m, "public_snapshot_authorized") ||
		!strictRepairBool(m, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") ||
		strictRepairString(m, "required_privacy_check") != "scripts/check_public_privacy.py" ||
		!strictRepairBool(m, "privacy_or_secret_finding_fails_closed") {
		t.Fatal("public boundary widened")
	}
}

func assertStrictRepairHash(t *testing.T, root, want, path string) {
	t.Helper()
	raw := event176CapabilityReadFile(t, root, path)
	digest := sha256.Sum256(raw)
	got := strings.ToUpper(hex.EncodeToString(digest[:]))
	if got != want {
		t.Fatalf("SHA-256 mismatch for %s: got %s want %s", path, got, want)
	}
}
