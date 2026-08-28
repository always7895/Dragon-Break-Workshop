package retentionplan

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

func TestEvent168RuntimeOperationalExecutionBlockadeOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptPath := "config/event168-runtime-operational-execution-blockade-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptPath)))
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	var r map[string]any
	if err := json.Unmarshal(raw, &r); err != nil {
		t.Fatal(err)
	}
	str := func(m map[string]any, key string) string {
		v, ok := m[key].(string)
		if !ok {
			t.Fatalf("Event168 receipt field %s is not a string", key)
		}
		return v
	}
	boolean := func(m map[string]any, key string) bool {
		v, ok := m[key].(bool)
		if !ok {
			t.Fatalf("Event168 receipt field %s is not a bool", key)
		}
		return v
	}
	object := func(m map[string]any, key string) map[string]any {
		v, ok := m[key].(map[string]any)
		if !ok {
			t.Fatalf("Event168 receipt field %s is not an object", key)
		}
		return v
	}
	number := func(m map[string]any, key string) int64 {
		v, ok := m[key].(float64)
		if !ok || v <= 0 || v != float64(int64(v)) {
			t.Fatalf("Event168 receipt field %s is not a positive integer", key)
		}
		return int64(v)
	}
	if str(r, "schema_version") != "modops.event168-runtime-operational-execution-blockade-validation-receipt.v1" || number(r, "event") != 168 || number(r, "parent_event") != 167 || str(r, "scope") != "DEVELOPMENT_ONLY_RUNTIME_OPERATIONAL_EXECUTION_BLOCKADE" {
		t.Fatal("unexpected Event168 receipt identity")
	}
	if !boolean(r, "development_only") || !boolean(r, "planning_only") || boolean(r, "production_scope_included") || str(r, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !boolean(r, "non_self_validating_receipt") || !boolean(r, "implementation_validation_completed_before_receipt_creation") || boolean(r, "receipt_commit_validates_itself") || !boolean(r, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event168 receipt governance boundary mismatch")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	implementationHead := str(r, "implementation_validation_head")
	implementationTree := str(r, "implementation_tree_sha")
	routingBase := str(r, "routing_base_head")
	workflowTree := str(r, "workflow_tree_sha")
	for _, value := range []string{implementationHead, implementationTree, routingBase, workflowTree} {
		if !sha40.MatchString(value) {
			t.Fatal("Event168 receipt contains invalid Git identity")
		}
	}
	run := object(r, "implementation_validation_run")
	for _, key := range []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id"} {
		number(run, key)
	}
	if str(run, "all_required_jobs") != "PASS" {
		t.Fatal("Event168 receipt implementation validation is incomplete")
	}
	lanes := object(r, "validation_lanes")
	for _, key := range []string{
		"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "full_repository_regression", "utf8_secret_scan", "utf16_secret_scan", "event168_runtime_operational_execution_blockade", "event167_continuity", "event166_continuity", "event165_continuity", "event164_continuity", "event163_continuity", "event162_continuity", "event161_continuity", "event160_continuity", "event159_continuity", "event158_continuity", "event157_continuity", "event156_continuity", "event155_continuity", "event154_continuity", "event153_continuity", "event152_continuity", "event151_continuity", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif",
	} {
		if str(lanes, key) != "PASS" {
			t.Fatalf("Event168 receipt lane %s is not PASS", key)
		}
	}
	if str(lanes, "windows_race") != "DEFERRED_NO_GCC" || boolean(lanes, "windows_race_tests_executed") || boolean(lanes, "windows_race_pass_claimed") {
		t.Fatal("Event168 receipt misstates Windows race evidence")
	}
	gate := object(r, "runtime_operational_execution_blockade")
	for _, key := range []string{"upstream_runtime_use_commit_recorded", "standing_event90_development_only_policy_applied", "explicit_runtime_execution_policy_change_required", "fresh_runtime_use_authorization_required", "separate_runtime_operational_execution_gate_required"} {
		if !boolean(gate, key) {
			t.Fatalf("Event168 receipt blockade missing %s", key)
		}
	}
	for _, key := range []string{"upstream_authorization_freshness_extended", "runtime_operational_execution_authorized", "runtime_operational_execution_performed", "operational_capacity_consumed", "capacity_usable_for_installation", "runtime_capacity_claim_authorized", "production_capacity_authorized"} {
		if boolean(gate, key) {
			t.Fatalf("Event168 receipt widens authority through %s", key)
		}
	}
	for name, value := range object(r, "safety_boundary") {
		opened, ok := value.(bool)
		if !ok || opened {
			t.Fatalf("Event168 receipt safety boundary %s is invalid", name)
		}
	}
	bound := object(r, "bound_files")
	required := []string{
		"config/event168-runtime-operational-execution-blockade-contract.json",
		".github/workflows/pr-event168-runtime-operational-execution-blockade-self-hosted-validation.yml",
		"config/event168-runtime-operational-execution-blockade-policy.json",
		"internal/retentionplan/runtime_operational_execution_blockade.go",
		"internal/retentionplan/runtime_operational_execution_blockade_test.go",
		"internal/retentionplan/runtime_operational_execution_blockade_contract_test.go",
		"internal/retentionplan/runtime_operational_execution_blockade_receipt_test.go",
		"validation/checkpoints/event168-runtime-operational-execution-blockade-v1.json",
		"config/event167-operational-capacity-runtime-use-commit-validation-receipt.json",
		"config/event167-operational-capacity-runtime-use-commit-contract.json",
		"internal/retentionplan/operational_capacity_runtime_use_commit.go",
	}
	if len(bound) != len(required) {
		t.Fatal("Event168 receipt bound-file coverage mismatch")
	}
	if _, ok := bound[receiptPath]; ok {
		t.Fatal("Event168 receipt may not bind itself")
	}
	gitText := func(args ...string) string {
		t.Helper()
		out, err := exec.Command("git", append([]string{"-C", root}, args...)...).CombinedOutput()
		if err != nil {
			t.Fatalf("git %s failed: %v", strings.Join(args, " "), err)
		}
		return strings.TrimSpace(string(out))
	}
	for _, path := range required {
		entry, ok := bound[path].(map[string]any)
		if !ok {
			t.Fatalf("Event168 receipt missing bound file %s", path)
		}
		blob := str(entry, "git_blob_sha")
		if !sha40.MatchString(blob) || filepath.IsAbs(path) || strings.Contains(path, "..") || strings.Contains(path, ":") {
			t.Fatalf("Event168 receipt has unsafe binding %s", path)
		}
		if gitText("rev-parse", implementationHead+":"+filepath.ToSlash(path)) != blob {
			t.Fatalf("Event168 receipt bound blob mismatch for %s", path)
		}
	}
	binding := object(r, "receipt_binding")
	if str(binding, "receipt_path") != receiptPath || !boolean(binding, "receipt_may_not_bind_itself") || !boolean(binding, "implementation_evidence_is_bound_to_pre_receipt_head") || !boolean(binding, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event168 receipt binding policy mismatch")
	}
	public := object(r, "public_release_boundary")
	if boolean(public, "public_snapshot_authorized") || !boolean(public, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") || str(public, "required_privacy_check") != "scripts/check_public_privacy.py" || !boolean(public, "privacy_or_secret_finding_fails_closed") {
		t.Fatal("Event168 receipt public-release boundary mismatch")
	}
	head := gitText("rev-parse", "HEAD")
	if gitText("rev-parse", implementationHead+"^{tree}") != implementationTree {
		t.Fatal("Event168 receipt implementation-tree binding mismatch")
	}
	var receiptCommit string
	for _, candidate := range strings.Fields(gitText("log", "--format=%H", "--", receiptPath)) {
		parents := strings.Fields(gitText("rev-list", "--parents", "-n", "1", candidate))
		if len(parents) != 2 || parents[1] != implementationHead {
			continue
		}
		changed := strings.Fields(gitText("diff-tree", "--no-commit-id", "--name-only", "-r", implementationHead, candidate))
		if len(changed) != 1 || filepath.ToSlash(changed[0]) != receiptPath {
			continue
		}
		if receiptCommit != "" {
			t.Fatal("Event168 validation receipt lineage is ambiguous")
		}
		receiptCommit = candidate
	}
	if receiptCommit == "" {
		t.Fatal("Event168 validation receipt-only commit was not found")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, head).Run() != nil {
		t.Fatal("Event168 validation receipt commit is not an ancestor of current development head")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", routingBase, receiptCommit).Run() != nil {
		t.Fatal("Event168 validation receipt is not descended from routing base")
	}
	if gitText("rev-parse", receiptCommit+":.github/workflows") != workflowTree {
		t.Fatal("Event168 validation receipt workflow-tree binding mismatch")
	}
	if gitText("rev-parse", "HEAD:"+receiptPath) != gitText("rev-parse", receiptCommit+":"+receiptPath) {
		t.Fatal("Event168 validation receipt bytes changed after receipt-only commit")
	}
}
