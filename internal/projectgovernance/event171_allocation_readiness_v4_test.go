package projectgovernance

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"testing"
)

const event171V4ContractPath = "config/event171-allocation-readiness-contract.json"
const event171V4ReceiptPath = "config/event171-allocation-readiness-v4-validation-receipt.json"
const event171V4WorkflowPath = ".github/workflows/pr-event171-allocation-readiness-v4-self-hosted-validation.yml"
const event171V4TestPath = "internal/projectgovernance/event171_allocation_readiness_v4_test.go"
const event171V4RegistryPath = "config/project-event-registry.json"
const event171V4GovernancePath = "docs/PROJECT_GOVERNANCE.md"
const event171V4HardeningReceiptPath = "config/event170-v6-receipt-descendant-hardening-v2-validation-receipt.json"
const event171V4FunctionalReceiptPath = "config/event170-runtime-operational-execution-policy-change-review-validation-receipt.json"
const event171V4Event170ReceiptTestPath = "internal/retentionplan/runtime_operational_execution_policy_change_review_receipt_test.go"
const event171V4Event170ContractTestPath = "internal/retentionplan/runtime_operational_execution_policy_change_review_contract_test.go"

var event171V4SHA40 = regexp.MustCompile(`^[0-9a-f]{40}$`)

func TestEvent171AllocationReadinessV4ContractAndOptionalReceiptIntegrity(t *testing.T) {
	root := event171V4Root(t)
	const canonicalImplementation = "ea407068b0b8050aab09f52da5be355f7773a2c9"
	if event171V4Git(t, root, "rev-parse", canonicalImplementation+"^{tree}") != "60ca53f94b16bb80fb50836c34f42c3c3f685277" || event171V4Git(t, root, "rev-parse", canonicalImplementation+"^") != "5460687baf65d3135b1dacd59b35cda34e7a19a0" {
		t.Fatal("canonical Event171 readiness implementation identity drifted")
	}
	contract := event171V4ReadMapFromGit(t, root, canonicalImplementation, event171V4ContractPath)
	event171V4RequireKeys(t, contract, []string{
		"schema_version", "scope", "development_only", "planning_only", "production_scope_included",
		"event_identity_allocated", "allocation_action_authorized", "next_unallocated_event_must_remain",
		"active_allocation_event_must_remain", "active_allocation_track_must_remain",
		"validated_predecessor_receipt_path", "validated_predecessor_receipt_independently_revalidated",
		"canonical_event170_receipt_path", "future_runtime_execution_requires_fresh_authorization",
		"future_runtime_execution_requires_independent_gate", "bound_files", "receipt_binding",
		"public_release_boundary", "safety_boundary",
	})
	if event171V4String(t, contract, "schema_version") != "modops.event171-allocation-readiness-contract.v3" ||
		event171V4String(t, contract, "scope") != "DEVELOPMENT_ONLY_EVENT171_ALLOCATION_READINESS" ||
		!event171V4Bool(t, contract, "development_only") || !event171V4Bool(t, contract, "planning_only") ||
		event171V4Bool(t, contract, "production_scope_included") || event171V4Bool(t, contract, "event_identity_allocated") ||
		event171V4Bool(t, contract, "allocation_action_authorized") {
		t.Fatal("Event171 readiness contract identity or authority boundary invalid")
	}
	if event171V4Int(t, contract, "next_unallocated_event_must_remain") != 171 ||
		event171V4Int(t, contract, "active_allocation_event_must_remain") != 170 ||
		event171V4String(t, contract, "active_allocation_track_must_remain") != "event170-runtime-operational-execution-policy-change-review" {
		t.Fatal("Event171 readiness allocation boundary invalid")
	}
	if event171V4String(t, contract, "validated_predecessor_receipt_path") != event171V4HardeningReceiptPath ||
		!event171V4Bool(t, contract, "validated_predecessor_receipt_independently_revalidated") ||
		event171V4String(t, contract, "canonical_event170_receipt_path") != event171V4FunctionalReceiptPath ||
		!event171V4Bool(t, contract, "future_runtime_execution_requires_fresh_authorization") ||
		!event171V4Bool(t, contract, "future_runtime_execution_requires_independent_gate") {
		t.Fatal("Event171 readiness predecessor requirements invalid")
	}

	event171V4ValidateClosedBoundary(t, event171V4Map(t, contract, "public_release_boundary"), event171V4Map(t, contract, "safety_boundary"))
	binding := event171V4Map(t, contract, "receipt_binding")
	event171V4RequireKeys(t, binding, []string{"receipt_path", "receipt_may_not_bind_itself", "implementation_evidence_is_bound_to_pre_receipt_head", "independent_receipt_head_revalidation_required"})
	if event171V4String(t, binding, "receipt_path") != event171V4ReceiptPath || !event171V4Bool(t, binding, "receipt_may_not_bind_itself") || !event171V4Bool(t, binding, "implementation_evidence_is_bound_to_pre_receipt_head") || !event171V4Bool(t, binding, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event171 readiness receipt binding invalid")
	}

	registry := event171V4ReadMapFromGit(t, root, canonicalImplementation, event171V4RegistryPath)
	if event171V4String(t, registry, "schema_version") != "modops.project-event-registry.v2" || !event171V4Bool(t, registry, "development_only") || event171V4Int(t, registry, "latest_independently_validated_event") != 169 || event171V4Int(t, registry, "next_unallocated_event") != 171 || !event171V4SHA40.MatchString(event171V4String(t, registry, "latest_independently_validated_receipt_sha")) {
		t.Fatal("Event171 readiness requires canonical pre-allocation registry state")
	}
	activeRaw, ok := registry["active_allocations"].([]any)
	if !ok || len(activeRaw) != 1 {
		t.Fatal("Event171 readiness requires exactly one active allocation")
	}
	active, ok := activeRaw[0].(map[string]any)
	if !ok || event171V4String(t, active, "track_id") != "event170-runtime-operational-execution-policy-change-review" || event171V4Int(t, active, "first_event") != 170 || event171V4Int(t, active, "last_event") != 170 {
		t.Fatal("Event171 is not safely unallocated")
	}

	hardeningCommit := event171V4UniqueIntroduction(t, root, event171V4HardeningReceiptPath)
	functionalCommit := event171V4UniqueIntroduction(t, root, event171V4FunctionalReceiptPath)
	event171V4Git(t, root, "merge-base", "--is-ancestor", functionalCommit, hardeningCommit)
	event171V4Git(t, root, "merge-base", "--is-ancestor", hardeningCommit, "HEAD")
	hardening := event171V4ReadMap(t, filepath.Join(root, filepath.FromSlash(event171V4HardeningReceiptPath)))
	if event171V4String(t, hardening, "schema_version") != "modops.event170-v6-receipt-descendant-hardening-v2-validation-receipt.v1" ||
		!event171V4Bool(t, hardening, "development_only") || !event171V4Bool(t, hardening, "planning_only") || event171V4Bool(t, hardening, "production_scope_included") ||
		event171V4String(t, hardening, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" ||
		!event171V4Bool(t, hardening, "non_self_validating_receipt") || !event171V4Bool(t, hardening, "implementation_validation_completed_before_receipt_creation") ||
		event171V4Bool(t, hardening, "receipt_commit_validates_itself") || !event171V4Bool(t, hardening, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("validated Event170 descendant-hardening receipt governance drifted")
	}

	expected := []string{
		event171V4RegistryPath, event171V4GovernancePath, event171V4WorkflowPath, event171V4HardeningReceiptPath,
		event171V4FunctionalReceiptPath, event171V4Event170ReceiptTestPath, event171V4Event170ContractTestPath, event171V4TestPath,
	}
	event171V4ValidateBindings(t, root, event171V4Map(t, contract, "bound_files"), expected, canonicalImplementation)

	receiptFile := filepath.Join(root, filepath.FromSlash(event171V4ReceiptPath))
	receipt, err := event171V4ReadMapOptional(receiptFile)
	if err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return
		}
		t.Fatal(err)
	}
	event171V4RequireKeys(t, receipt, []string{
		"schema_version", "scope", "development_only", "planning_only", "production_scope_included", "status",
		"non_self_validating_receipt", "implementation_validation_completed_before_receipt_creation", "receipt_commit_validates_itself",
		"receipt_containing_head_requires_independent_revalidation", "implementation_validation_head", "implementation_tree_sha", "routing_base_head",
		"workflow_tree_sha", "implementation_validation_run", "validation_lanes", "bound_files", "receipt_binding", "public_release_boundary", "safety_boundary",
	})
	if event171V4String(t, receipt, "schema_version") != "modops.event171-allocation-readiness-validation-receipt.v3" || event171V4String(t, receipt, "scope") != "DEVELOPMENT_ONLY_EVENT171_ALLOCATION_READINESS" || !event171V4Bool(t, receipt, "development_only") || !event171V4Bool(t, receipt, "planning_only") || event171V4Bool(t, receipt, "production_scope_included") || event171V4String(t, receipt, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !event171V4Bool(t, receipt, "non_self_validating_receipt") || !event171V4Bool(t, receipt, "implementation_validation_completed_before_receipt_creation") || event171V4Bool(t, receipt, "receipt_commit_validates_itself") || !event171V4Bool(t, receipt, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event171 readiness receipt governance invalid")
	}
	implementationHead := event171V4String(t, receipt, "implementation_validation_head")
	routingHead := event171V4String(t, receipt, "routing_base_head")
	if !event171V4SHA40.MatchString(implementationHead) || !event171V4SHA40.MatchString(routingHead) || !event171V4SHA40.MatchString(event171V4String(t, receipt, "implementation_tree_sha")) || !event171V4SHA40.MatchString(event171V4String(t, receipt, "workflow_tree_sha")) {
		t.Fatal("Event171 readiness receipt Git identity invalid")
	}
	if event171V4Git(t, root, "rev-parse", implementationHead+"^{tree}") != event171V4String(t, receipt, "implementation_tree_sha") || event171V4Git(t, root, "rev-parse", routingHead+":.github/workflows") != event171V4String(t, receipt, "workflow_tree_sha") || event171V4Git(t, root, "rev-parse", implementationHead+":.github/workflows") != event171V4String(t, receipt, "workflow_tree_sha") {
		t.Fatal("Event171 readiness receipt tree binding invalid")
	}
	parents := strings.Fields(event171V4Git(t, root, "rev-list", "--parents", "-n", "1", routingHead))
	if len(parents) != 2 || parents[1] != hardeningCommit {
		t.Fatal("Event171 readiness routing predecessor drifted")
	}
	run := event171V4Map(t, receipt, "implementation_validation_run")
	event171V4RequireKeys(t, run, []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id", "all_required_jobs"})
	for _, key := range []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id"} {
		if event171V4Int64(t, run, key) <= 0 {
			t.Fatalf("Event171 readiness receipt run identity %s invalid", key)
		}
	}
	if event171V4String(t, run, "all_required_jobs") != "PASS" {
		t.Fatal("Event171 readiness receipt required jobs not PASS")
	}
	lanes := event171V4Map(t, receipt, "validation_lanes")
	for _, key := range []string{"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "go_mod_verify", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event170_hardening_predecessor_continuity", "event171_remains_unallocated", "event171_allocation_readiness", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if event171V4String(t, lanes, key) != "PASS" {
			t.Fatalf("Event171 readiness receipt lane %s invalid", key)
		}
	}
	if event171V4String(t, lanes, "windows_race") != "DEFERRED_NO_GCC" || event171V4Bool(t, lanes, "windows_race_tests_executed") || event171V4Bool(t, lanes, "windows_race_pass_claimed") {
		t.Fatal("Event171 readiness Windows race evidence invalid")
	}
	event171V4ValidateClosedBoundary(t, event171V4Map(t, receipt, "public_release_boundary"), event171V4Map(t, receipt, "safety_boundary"))
	receiptBinding := event171V4Map(t, receipt, "receipt_binding")
	event171V4RequireKeys(t, receiptBinding, []string{"receipt_path", "receipt_may_not_bind_itself", "implementation_evidence_is_bound_to_pre_receipt_head", "independent_receipt_head_revalidation_required"})
	if event171V4String(t, receiptBinding, "receipt_path") != event171V4ReceiptPath || !event171V4Bool(t, receiptBinding, "receipt_may_not_bind_itself") || !event171V4Bool(t, receiptBinding, "implementation_evidence_is_bound_to_pre_receipt_head") || !event171V4Bool(t, receiptBinding, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event171 readiness receipt binding governance invalid")
	}

	receiptCommit := event171V4UniqueIntroduction(t, root, event171V4ReceiptPath)
	receiptParents := strings.Fields(event171V4Git(t, root, "rev-list", "--parents", "-n", "1", receiptCommit))
	if len(receiptParents) != 2 || receiptParents[1] != implementationHead {
		t.Fatal("Event171 readiness receipt parent lineage invalid")
	}
	changed := event171V4NonEmpty(event171V4Git(t, root, "diff-tree", "--no-commit-id", "--name-only", "-r", implementationHead, receiptCommit))
	if len(changed) != 1 || changed[0] != event171V4ReceiptPath {
		t.Fatalf("Event171 readiness receipt must be receipt-only: %v", changed)
	}
	event171V4Git(t, root, "merge-base", "--is-ancestor", receiptCommit, "HEAD")
	expectedReceipt := append(append([]string{}, expected...), event171V4ContractPath)
	event171V4ValidateBindings(t, root, event171V4Map(t, receipt, "bound_files"), expectedReceipt, implementationHead)
	if _, ok := event171V4Map(t, receipt, "bound_files")[event171V4ReceiptPath]; ok {
		t.Fatal("Event171 readiness receipt self-bound")
	}
}

func event171V4ValidateClosedBoundary(t *testing.T, public, safety map[string]any) {
	t.Helper()
	event171V4RequireKeys(t, public, []string{"public_snapshot_authorized", "clean_export_without_inherited_git_history_required_before_future_public_snapshot", "required_privacy_check", "privacy_or_secret_finding_fails_closed", "development_repository_identity_allowed_in_public_facing_output", "development_commit_identity_allowed_in_public_facing_output", "local_absolute_path_allowed_in_public_facing_output", "profile_name_allowed_in_public_facing_output", "os_account_name_allowed_in_public_facing_output", "installation_identity_allowed_in_public_facing_output", "workflow_job_check_artifact_identity_allowed_in_public_facing_output"})
	if event171V4Bool(t, public, "public_snapshot_authorized") || !event171V4Bool(t, public, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") || event171V4String(t, public, "required_privacy_check") != "scripts/check_public_privacy.py" || !event171V4Bool(t, public, "privacy_or_secret_finding_fails_closed") {
		t.Fatal("public-release boundary invalid")
	}
	for _, key := range []string{"development_repository_identity_allowed_in_public_facing_output", "development_commit_identity_allowed_in_public_facing_output", "local_absolute_path_allowed_in_public_facing_output", "profile_name_allowed_in_public_facing_output", "os_account_name_allowed_in_public_facing_output", "installation_identity_allowed_in_public_facing_output", "workflow_job_check_artifact_identity_allowed_in_public_facing_output"} {
		if event171V4Bool(t, public, key) {
			t.Fatalf("public-release identity boundary widened: %s", key)
		}
	}
	event171V4RequireKeys(t, safety, []string{"source_promotion_authorized", "production_merge_authorized", "runtime_action_authorized", "runtime_operational_execution_authorized", "operational_capacity_consumption_authorized", "game_or_mo2_access_authorized", "filesystem_mutation_authorized", "installation_authorized", "mod_activation_authorized", "automatic_mod_deletion_authorized", "loot_or_load_order_apply_authorized", "formal_profile_write_authorized", "cloud_automatic_invocation_authorized", "public_release_authorized"})
	for key, value := range safety {
		b, ok := value.(bool)
		if !ok || b {
			t.Fatalf("safety boundary widened or malformed: %s", key)
		}
	}
}

func event171V4ValidateBindings(t *testing.T, root string, bindings map[string]any, expected []string, ref string) {
	t.Helper()
	if len(bindings) != len(expected) {
		t.Fatalf("bound-file count = %d, want %d", len(bindings), len(expected))
	}
	for _, path := range expected {
		entryRaw, ok := bindings[path]
		if !ok {
			t.Fatalf("missing binding: %s", path)
		}
		entry, ok := entryRaw.(map[string]any)
		if !ok {
			t.Fatalf("invalid binding object: %s", path)
		}
		event171V4RequireKeys(t, entry, []string{"git_blob_sha"})
		sha := event171V4String(t, entry, "git_blob_sha")
		if !event171V4SHA40.MatchString(sha) || event171V4Git(t, root, "rev-parse", ref+":"+path) != sha {
			t.Fatalf("binding mismatch: %s", path)
		}
	}
}

func event171V4ReadMap(t *testing.T, path string) map[string]any {
	t.Helper()
	m, err := event171V4ReadMapOptional(path)
	if err != nil {
		t.Fatalf("decode %s: %v", path, err)
	}
	return m
}

func event171V4ReadMapOptional(path string) (map[string]any, error) {
	raw, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	return event171V4DecodeMap(raw)
}

func event171V4ReadMapFromGit(t *testing.T, root, ref, path string) map[string]any {
	t.Helper()
	raw := []byte(event171V4Git(t, root, "show", ref+":"+path))
	m, err := event171V4DecodeMap(raw)
	if err != nil {
		t.Fatalf("decode %s:%s: %v", ref, path, err)
	}
	return m
}

func event171V4DecodeMap(raw []byte) (map[string]any, error) {
	if err := event171V4RejectDuplicateKeys(raw); err != nil {
		return nil, err
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.UseNumber()
	var m map[string]any
	if err := decoder.Decode(&m); err != nil {
		return nil, err
	}
	var trailing any
	if err := decoder.Decode(&trailing); err != io.EOF {
		if err == nil {
			return nil, errors.New("trailing JSON value")
		}
		return nil, err
	}
	return m, nil
}

func event171V4RejectDuplicateKeys(raw []byte) error {
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.UseNumber()
	var walk func() error
	walk = func() error {
		token, err := decoder.Token()
		if err != nil {
			return err
		}
		delim, ok := token.(json.Delim)
		if !ok {
			return nil
		}
		switch delim {
		case '{':
			seen := map[string]struct{}{}
			for decoder.More() {
				keyToken, err := decoder.Token()
				if err != nil {
					return err
				}
				key, ok := keyToken.(string)
				if !ok {
					return errors.New("object key is not a string")
				}
				if _, exists := seen[key]; exists {
					return fmt.Errorf("duplicate JSON key %q", key)
				}
				seen[key] = struct{}{}
				if err := walk(); err != nil {
					return err
				}
			}
			end, err := decoder.Token()
			if err != nil || end != json.Delim('}') {
				return errors.New("unterminated JSON object")
			}
		case '[':
			for decoder.More() {
				if err := walk(); err != nil {
					return err
				}
			}
			end, err := decoder.Token()
			if err != nil || end != json.Delim(']') {
				return errors.New("unterminated JSON array")
			}
		default:
			return errors.New("unexpected JSON delimiter")
		}
		return nil
	}
	if err := walk(); err != nil {
		return err
	}
	if _, err := decoder.Token(); err != io.EOF {
		if err == nil {
			return errors.New("trailing JSON token")
		}
		return err
	}
	return nil
}

func event171V4RequireKeys(t *testing.T, m map[string]any, expected []string) {
	t.Helper()
	actual := make([]string, 0, len(m))
	for key := range m {
		actual = append(actual, key)
	}
	sort.Strings(actual)
	want := append([]string(nil), expected...)
	sort.Strings(want)
	if strings.Join(actual, "\n") != strings.Join(want, "\n") {
		t.Fatalf("JSON key set mismatch: got %v want %v", actual, want)
	}
}

func event171V4Map(t *testing.T, m map[string]any, key string) map[string]any {
	t.Helper()
	v, ok := m[key].(map[string]any)
	if !ok {
		t.Fatalf("%s is not an object", key)
	}
	return v
}

func event171V4String(t *testing.T, m map[string]any, key string) string {
	t.Helper()
	v, ok := m[key].(string)
	if !ok {
		t.Fatalf("%s is not a string", key)
	}
	return v
}

func event171V4Bool(t *testing.T, m map[string]any, key string) bool {
	t.Helper()
	v, ok := m[key].(bool)
	if !ok {
		t.Fatalf("%s is not a bool", key)
	}
	return v
}

func event171V4Int(t *testing.T, m map[string]any, key string) int {
	t.Helper()
	return int(event171V4Int64(t, m, key))
}

func event171V4Int64(t *testing.T, m map[string]any, key string) int64 {
	t.Helper()
	v, ok := m[key].(json.Number)
	if !ok {
		t.Fatalf("%s is not a number", key)
	}
	n, err := v.Int64()
	if err != nil {
		t.Fatalf("%s is not an integer: %v", key, err)
	}
	return n
}

func event171V4UniqueIntroduction(t *testing.T, root, path string) string {
	t.Helper()
	lines := event171V4NonEmpty(event171V4Git(t, root, "log", "--format=%H", "--", path))
	if len(lines) != 1 {
		t.Fatalf("%s must have one immutable introduction commit: %v", path, lines)
	}
	return lines[0]
}

func event171V4Root(t *testing.T) string {
	t.Helper()
	root, err := filepath.Abs(filepath.Join("..", ".."))
	if err != nil {
		t.Fatal(err)
	}
	return root
}

func event171V4Git(t *testing.T, root string, args ...string) string {
	t.Helper()
	output, err := exec.Command("git", append([]string{"-C", root}, args...)...).CombinedOutput()
	if err != nil {
		t.Fatalf("git %s failed: %v\n%s", strings.Join(args, " "), err, output)
	}
	return strings.TrimSpace(string(output))
}

func event171V4NonEmpty(s string) []string {
	var out []string
	for _, line := range strings.Split(strings.ReplaceAll(s, "\r\n", "\n"), "\n") {
		if value := strings.TrimSpace(line); value != "" {
			out = append(out, filepath.ToSlash(value))
		}
	}
	return out
}
