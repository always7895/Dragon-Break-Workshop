package retentionplan

import (
	"encoding/json"
	"errors"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

func TestEvent172RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptPath := "config/event172-runtime-operational-execution-fresh-runtime-use-authorization-request-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptPath)))
	if errors.Is(err, os.ErrNotExist) {
		return
	}
	if err != nil {
		t.Fatal(err)
	}
	var receipt struct {
		SchemaVersion       string `json:"schema_version"`
		Scope               string `json:"scope"`
		DevelopmentOnly     bool   `json:"development_only"`
		PlanningOnly        bool   `json:"planning_only"`
		Production          bool   `json:"production_scope_included"`
		Status              string `json:"status"`
		NonSelf             bool   `json:"non_self_validating_receipt"`
		ImplementationFirst bool   `json:"implementation_validation_completed_before_receipt_creation"`
		SelfValidates       bool   `json:"receipt_commit_validates_itself"`
		Revalidation        bool   `json:"receipt_containing_head_requires_independent_revalidation"`
		ImplementationHead  string `json:"implementation_validation_head"`
		RoutingHead         string `json:"routing_base_head"`
		WorkflowTree        string `json:"workflow_tree_sha"`
		Run                 struct {
			WorkflowRunID int64  `json:"workflow_run_id"`
			ExactJobID    int64  `json:"exact_head_job_id"`
			WindowsJobID  int64  `json:"reproducible_windows_and_hardware_job_id"`
			CodeQLJobID   int64  `json:"codeql_self_hosted_job_id"`
			AllJobs       string `json:"all_required_jobs"`
		} `json:"implementation_validation_run"`
		Lanes      map[string]any `json:"validation_lanes"`
		BoundFiles map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		ReceiptBinding struct {
			ReceiptPath string `json:"receipt_path"`
			NoSelf      bool   `json:"receipt_not_self_bound"`
			PreReceipt  bool   `json:"bound_to_pre_receipt_implementation"`
			Revalidate  bool   `json:"independent_receipt_head_revalidation_required"`
		} `json:"receipt_binding"`
		Public map[string]any `json:"public_release_boundary"`
		Safety map[string]any `json:"safety_boundary"`
	}
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&receipt); err != nil {
		t.Fatalf("decode Event172 receipt: %v", err)
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	if receipt.SchemaVersion != "modops.event172-runtime-operational-execution-fresh-runtime-use-authorization-request-validation-receipt.v2" || receipt.Scope != "DEVELOPMENT_ONLY_RUNTIME_OPERATIONAL_EXECUTION_FRESH_RUNTIME_USE_AUTHORIZATION_REQUEST" || !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.Production || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelf || !receipt.ImplementationFirst || receipt.SelfValidates || !receipt.Revalidation || !sha40.MatchString(receipt.ImplementationHead) || !sha40.MatchString(receipt.RoutingHead) || !sha40.MatchString(receipt.WorkflowTree) {
		t.Fatal("Event172 receipt governance invalid")
	}
	if receipt.Run.WorkflowRunID <= 0 || receipt.Run.ExactJobID <= 0 || receipt.Run.WindowsJobID <= 0 || receipt.Run.CodeQLJobID <= 0 || receipt.Run.AllJobs != "PASS" {
		t.Fatal("Event172 receipt run evidence invalid")
	}
	for _, key := range []string{"exact_head_checkout", "scheme_b_isolation", "event172_machine_allocation_continuity", "event171_policy_decision_receipt_continuity", "canonical_formatting", "full_repository_regression_without_receipt_test_skips", "utf8_secret_scan", "utf16_secret_scan", "event172_fresh_runtime_use_authorization_request_semantics", "legacy_3000_5000_scale_continuity", "go_vet", "reproducible_windows_runtime_identity", "read_only_hardware_validation", "self_hosted_codeql_sarif"} {
		if value, ok := receipt.Lanes[key].(string); !ok || value != "PASS" {
			t.Fatalf("Event172 receipt lane %s invalid", key)
		}
	}
	if value, ok := receipt.Lanes["windows_race"].(string); !ok || value != "DEFERRED_NO_GCC" {
		t.Fatal("Event172 receipt Windows race status invalid")
	}
	if value, ok := receipt.Lanes["windows_race_tests_executed"].(bool); !ok || value {
		t.Fatal("Event172 receipt race execution claim invalid")
	}
	if value, ok := receipt.Lanes["windows_race_pass_claimed"].(bool); !ok || value {
		t.Fatal("Event172 receipt race PASS claim invalid")
	}
	if receipt.ReceiptBinding.ReceiptPath != receiptPath || !receipt.ReceiptBinding.NoSelf || !receipt.ReceiptBinding.PreReceipt || !receipt.ReceiptBinding.Revalidate {
		t.Fatal("Event172 receipt binding governance invalid")
	}
	if _, ok := receipt.BoundFiles[receiptPath]; ok || len(receipt.BoundFiles) != 18 {
		t.Fatal("Event172 receipt bound-file coverage or self-binding invalid")
	}
	git := func(args ...string) string {
		out, err := exec.Command("git", append([]string{"-C", root}, args...)...).CombinedOutput()
		if err != nil {
			t.Fatalf("git %s: %v\n%s", strings.Join(args, " "), err, out)
		}
		return strings.TrimSpace(string(out))
	}
	touching := strings.Fields(git("log", "--format=%H", "--", receiptPath))
	if len(touching) != 1 {
		t.Fatal("Event172 receipt must have one immutable introduction")
	}
	receiptCommit := touching[0]
	parents := strings.Fields(git("rev-list", "--parents", "-n", "1", receiptCommit))
	if len(parents) != 2 || parents[1] != receipt.ImplementationHead {
		t.Fatal("Event172 receipt parent is not implementation head")
	}
	changed := strings.Fields(git("diff-tree", "--no-commit-id", "--name-only", "-r", receipt.ImplementationHead, receiptCommit))
	if len(changed) != 1 || filepath.ToSlash(changed[0]) != receiptPath {
		t.Fatal("Event172 receipt commit is not receipt-only")
	}
	git("merge-base", "--is-ancestor", receipt.RoutingHead, receiptCommit)
	git("merge-base", "--is-ancestor", receiptCommit, "HEAD")
	if git("rev-parse", receipt.ImplementationHead+":.github/workflows") != receipt.WorkflowTree || git("rev-parse", receiptCommit+":.github/workflows") != receipt.WorkflowTree {
		t.Fatal("Event172 receipt workflow tree binding drifted")
	}
	for path, binding := range receipt.BoundFiles {
		if !sha40.MatchString(binding.GitBlobSHA) || git("rev-parse", receipt.ImplementationHead+":"+path) != binding.GitBlobSHA {
			t.Fatalf("Event172 receipt bound blob mismatch: %s", path)
		}
	}
	if receipt.Public["public_snapshot_authorized"] != false || receipt.Public["clean_export_without_inherited_git_history_required_before_future_public_snapshot"] != true || receipt.Public["required_privacy_check"] != "scripts/check_public_privacy.py" || receipt.Public["privacy_or_secret_finding_fails_closed"] != true || receipt.Public["development_repository_identity_allowed_in_public_facing_output"] != false || receipt.Public["development_commit_identity_allowed_in_public_facing_output"] != false || receipt.Public["local_absolute_path_allowed_in_public_facing_output"] != false || receipt.Public["profile_name_allowed_in_public_facing_output"] != false || receipt.Public["os_account_name_allowed_in_public_facing_output"] != false || receipt.Public["installation_identity_allowed_in_public_facing_output"] != false || receipt.Public["workflow_job_check_artifact_identity_allowed_in_public_facing_output"] != false {
		t.Fatal("Event172 receipt public-release boundary invalid")
	}
	for name, value := range receipt.Safety {
		opened, ok := value.(bool)
		if !ok || opened {
			t.Fatalf("Event172 receipt opens safety boundary %s", name)
		}
	}
}
