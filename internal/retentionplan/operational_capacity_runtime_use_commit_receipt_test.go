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

func TestEvent167RuntimeUseCommitOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptPath := "config/event167-operational-capacity-runtime-use-commit-validation-receipt.json"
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
			t.Fatalf("Event167 receipt field %s is not a string", key)
		}
		return v
	}
	boolean := func(m map[string]any, key string) bool {
		v, ok := m[key].(bool)
		if !ok {
			t.Fatalf("Event167 receipt field %s is not a bool", key)
		}
		return v
	}
	object := func(m map[string]any, key string) map[string]any {
		v, ok := m[key].(map[string]any)
		if !ok {
			t.Fatalf("Event167 receipt field %s is not an object", key)
		}
		return v
	}
	number := func(m map[string]any, key string) int64 {
		v, ok := m[key].(float64)
		if !ok || v <= 0 || v != float64(int64(v)) {
			t.Fatalf("Event167 receipt field %s is not a positive integer", key)
		}
		return int64(v)
	}
	if str(r, "schema_version") != "modops.event167-operational-capacity-runtime-use-commit-validation-receipt.v1" || number(r, "event") != 167 || number(r, "parent_event") != 166 || str(r, "scope") != "DEVELOPMENT_ONLY_EXECUTION_NEUTRAL_RUNTIME_USE_COMMIT_RECORD" {
		t.Fatal("unexpected Event167 receipt identity")
	}
	if !boolean(r, "development_only") || !boolean(r, "planning_only") || boolean(r, "production_scope_included") || str(r, "status") != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !boolean(r, "non_self_validating_receipt") || !boolean(r, "implementation_validation_completed_before_receipt_creation") || boolean(r, "receipt_commit_validates_itself") || !boolean(r, "receipt_containing_head_requires_independent_revalidation") {
		t.Fatal("Event167 receipt governance boundary mismatch")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	implementationHead := str(r, "implementation_validation_head")
	implementationTree := str(r, "implementation_tree_sha")
	routingBase := str(r, "routing_base_head")
	workflowTree := str(r, "workflow_tree_sha")
	for _, value := range []string{implementationHead, implementationTree, routingBase, workflowTree} {
		if !sha40.MatchString(value) {
			t.Fatal("Event167 receipt contains invalid Git identity")
		}
	}
	run := object(r, "implementation_validation_run")
	for _, key := range []string{"workflow_run_id", "pull_request_number", "exact_head_quality_job_id", "reproducible_windows_and_hardware_job_id", "codeql_self_hosted_job_id"} {
		number(run, key)
	}
	if str(run, "all_required_jobs") != "PASS" {
		t.Fatal("Event167 receipt implementation validation is incomplete")
	}
	lanes := object(r, "validation_lanes")
	for _, key := range []string{
		"exact_head_checkout", "scheme_b_isolation", "canonical_formatting", "full_repository_regression", "utf8_secret_scan", "utf16_secret_scan", "event167_runtime_use_commit", "event166_continuity", "event165_continuity", "event164_continuity", "event163_continuity", "event162_continuity", "event161_continuity", "event160_continuity", "event159_continuity", "event158_continuity", "event157_continuity", "event156_continuity", "event155_continuity", "event154_continuity", "event153_continuity", "event152_continuity", "event151_continuity", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif",
	} {
		if str(lanes, key) != "PASS" {
			t.Fatalf("Event167 receipt lane %s is not PASS", key)
		}
	}
	if str(lanes, "windows_race") != "DEFERRED_NO_GCC" || boolean(lanes, "windows_race_tests_executed") || boolean(lanes, "windows_race_pass_claimed") {
		t.Fatal("Event167 receipt misstates Windows race evidence")
	}
	gate := object(r, "runtime_use_commit_gate")
	for _, key := range []string{"exact_event166_preflight_reconstruction", "authorization_window_open_at_commit", "exact_bounded_capacity_binding", "runtime_use_commit_recorded", "separate_runtime_operational_execution_gate_required"} {
		if !boolean(gate, key) {
			t.Fatalf("Event167 receipt commit gate missing %s", key)
		}
	}
	for _, key := range []string{"runtime_operational_use_authorized_by_gate", "runtime_operational_use_performed_by_gate", "capacity_usable_for_installation", "runtime_capacity_claim_authorized", "production_capacity_authorized"} {
		if boolean(gate, key) {
			t.Fatalf("Event167 receipt widens authority through %s", key)
		}
	}
	for name, value := range object(r, "safety_boundary") {
		opened, ok := value.(bool)
		if !ok || opened {
			t.Fatalf("Event167 receipt safety boundary %s is invalid", name)
		}
	}
	bound := object(r, "bound_files")
	required := []string{
		"config/event167-operational-capacity-runtime-use-commit-contract.json",
		".github/workflows/pr-event167-operational-capacity-runtime-use-commit-self-hosted-validation.yml",
		"config/event167-operational-capacity-runtime-use-commit-policy.json",
		"internal/retentionplan/operational_capacity_runtime_use_commit.go",
		"internal/retentionplan/operational_capacity_runtime_use_commit_test.go",
		"internal/retentionplan/operational_capacity_runtime_use_commit_contract_test.go",
		"internal/retentionplan/operational_capacity_runtime_use_commit_receipt_test.go",
		"validation/checkpoints/event167-operational-capacity-runtime-use-commit-v1.json",
		"config/event166-operational-capacity-runtime-use-preflight-validation-receipt.json",
		"config/event166-operational-capacity-runtime-use-preflight-contract.json",
		"internal/retentionplan/operational_capacity_runtime_use_preflight.go",
		"internal/retentionplan/operational_capacity_runtime_use_preflight_test.go",
	}
	if len(bound) != len(required) {
		t.Fatal("Event167 receipt bound-file coverage mismatch")
	}
	if _, ok := bound[receiptPath]; ok {
		t.Fatal("Event167 receipt may not bind itself")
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
			t.Fatalf("Event167 receipt missing bound file %s", path)
		}
		blob := str(entry, "git_blob_sha")
		if !sha40.MatchString(blob) || filepath.IsAbs(path) || strings.Contains(path, "..") || strings.Contains(path, ":") {
			t.Fatalf("Event167 receipt has unsafe binding %s", path)
		}
		if gitText("rev-parse", implementationHead+":"+filepath.ToSlash(path)) != blob {
			t.Fatalf("Event167 receipt bound blob mismatch for %s", path)
		}
	}
	binding := object(r, "receipt_binding")
	if str(binding, "receipt_path") != receiptPath || !boolean(binding, "receipt_may_not_bind_itself") || !boolean(binding, "implementation_evidence_is_bound_to_pre_receipt_head") || !boolean(binding, "independent_receipt_head_revalidation_required") {
		t.Fatal("Event167 receipt binding policy mismatch")
	}
	public := object(r, "public_release_boundary")
	if boolean(public, "public_snapshot_authorized") || !boolean(public, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") || str(public, "required_privacy_check") != "scripts/check_public_privacy.py" || !boolean(public, "privacy_or_secret_finding_fails_closed") {
		t.Fatal("Event167 receipt public-release boundary mismatch")
	}
	head := gitText("rev-parse", "HEAD")
	if gitText("rev-parse", implementationHead+"^{tree}") != implementationTree {
		t.Fatal("Event167 receipt implementation-tree binding mismatch")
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
			t.Fatal("Event167 validation receipt lineage is ambiguous")
		}
		receiptCommit = candidate
	}
	if receiptCommit == "" {
		t.Fatal("Event167 validation receipt-only commit was not found")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, head).Run() != nil {
		t.Fatal("Event167 validation receipt commit is not an ancestor of current development head")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", routingBase, receiptCommit).Run() != nil {
		t.Fatal("Event167 validation receipt is not descended from routing base")
	}
	if gitText("rev-parse", receiptCommit+":.github/workflows") != workflowTree {
		t.Fatal("Event167 validation receipt workflow-tree binding mismatch")
	}
	if gitText("rev-parse", "HEAD:"+receiptPath) != gitText("rev-parse", receiptCommit+":"+receiptPath) {
		t.Fatal("Event167 validation receipt bytes changed after receipt-only commit")
	}
}
