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

func TestEvent143PreDeleteDevelopmentClosureOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptRelative := "config/event143-predelete-deletion-development-closure-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptRelative)))
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatalf("read development closure validation receipt: %v", err)
	}
	var receipt struct {
		SchemaVersion                                      string `json:"schema_version"`
		Event                                              int    `json:"event"`
		ParentEvent                                        int    `json:"parent_event"`
		Scope                                              string `json:"scope"`
		DevelopmentOnly                                    bool   `json:"development_only"`
		PlanningOnly                                       bool   `json:"planning_only"`
		ProductionScopeIncluded                            bool   `json:"production_scope_included"`
		Status                                             string `json:"status"`
		NonSelfValidatingReceipt                           bool   `json:"non_self_validating_receipt"`
		ImplementationValidationCompletedBeforeReceipt     bool   `json:"implementation_validation_completed_before_receipt_creation"`
		ReceiptCommitValidatesItself                       bool   `json:"receipt_commit_validates_itself"`
		ReceiptContainingHeadRequiresIndependentValidation bool   `json:"receipt_containing_head_requires_independent_revalidation"`
		ImplementationValidationHead                       string `json:"implementation_validation_head"`
		ImplementationTreeSHA                              string `json:"implementation_tree_sha"`
		RoutingBaseHead                                    string `json:"routing_base_head"`
		ImplementationValidationRun                        struct {
			WorkflowRunID                    int64  `json:"workflow_run_id"`
			PullRequestNumber                int    `json:"pull_request_number"`
			ExactHeadQualityJobID            int64  `json:"exact_head_quality_job_id"`
			ReproducibleWindowsHardwareJobID int64  `json:"reproducible_windows_and_hardware_job_id"`
			CodeQLSelfHostedJobID            int64  `json:"codeql_self_hosted_job_id"`
			AllRequiredJobs                  string `json:"all_required_jobs"`
		} `json:"implementation_validation_run"`
		ClosureGate struct {
			ExecutionBlockedByStandingPolicy bool `json:"execution_blocked_by_standing_policy"`
			ExplicitPolicyChangeRequired     bool `json:"explicit_policy_change_required"`
			SeparateExecutionGateRequired    bool `json:"separate_execution_gate_required"`
			TransactionReadyForExecution     bool `json:"transaction_ready_for_execution"`
			DeletionAuthorized               bool `json:"deletion_authorized"`
			FilesystemMutationAuthorized     bool `json:"filesystem_mutation_authorized"`
			DeletionExecutorIncluded         bool `json:"deletion_executor_included"`
		} `json:"development_closure_gate"`
		BoundFiles map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &receipt); err != nil {
		t.Fatalf("decode development closure validation receipt: %v", err)
	}
	if receipt.SchemaVersion != "modops.event143-predelete-deletion-development-closure-validation-receipt.v1" || receipt.Event != EventNumber || receipt.ParentEvent != ParentEventNumber || receipt.Scope != "EXECUTION_NEUTRAL_PREDELETE_DEVELOPMENT_CLOSURE" {
		t.Fatal("unexpected development closure validation receipt identity")
	}
	if !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceipt || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentValidation {
		t.Fatal("development closure validation receipt governance boundary is invalid")
	}
	gate := receipt.ClosureGate
	if !gate.ExecutionBlockedByStandingPolicy || !gate.ExplicitPolicyChangeRequired || !gate.SeparateExecutionGateRequired || gate.TransactionReadyForExecution || gate.DeletionAuthorized || gate.FilesystemMutationAuthorized || gate.DeletionExecutorIncluded {
		t.Fatal("development closure validation receipt widens execution authority")
	}
	for name, opened := range receipt.SafetyBoundary {
		if opened {
			t.Fatalf("development closure validation receipt opens safety boundary %s", name)
		}
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	if !sha40.MatchString(receipt.ImplementationValidationHead) || !sha40.MatchString(receipt.ImplementationTreeSHA) || !sha40.MatchString(receipt.RoutingBaseHead) {
		t.Fatal("development closure validation receipt contains invalid Git identities")
	}
	run := receipt.ImplementationValidationRun
	if run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactHeadQualityJobID <= 0 || run.ReproducibleWindowsHardwareJobID <= 0 || run.CodeQLSelfHostedJobID <= 0 || run.AllRequiredJobs != "PASS" {
		t.Fatal("development closure validation receipt lacks complete implementation validation evidence")
	}
	if len(receipt.BoundFiles) < 6 {
		t.Fatal("development closure validation receipt bound-file coverage is incomplete")
	}
	if _, selfBound := receipt.BoundFiles[receiptRelative]; selfBound {
		t.Fatal("development closure validation receipt may not bind itself")
	}

	gitText := func(args ...string) string {
		t.Helper()
		cmd := exec.Command("git", append([]string{"-C", root}, args...)...)
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("git %s failed: %v", strings.Join(args, " "), err)
		}
		return strings.TrimSpace(string(out))
	}
	if gitText("rev-parse", receipt.ImplementationValidationHead+"^{tree}") != receipt.ImplementationTreeSHA {
		t.Fatal("development closure receipt implementation-tree binding mismatch")
	}

	head := gitText("rev-parse", "HEAD")
	var receiptCommit string
	for _, candidate := range strings.Fields(gitText("log", "--format=%H", "--", receiptRelative)) {
		parents := strings.Fields(gitText("rev-list", "--parents", "-n", "1", candidate))
		if len(parents) != 2 || parents[1] != receipt.ImplementationValidationHead {
			continue
		}
		changed := strings.Fields(gitText("diff-tree", "--no-commit-id", "--name-only", "-r", receipt.ImplementationValidationHead, candidate))
		if len(changed) != 1 || filepath.ToSlash(changed[0]) != receiptRelative {
			continue
		}
		if receiptCommit != "" {
			t.Fatal("development closure receipt lineage is ambiguous")
		}
		receiptCommit = candidate
	}
	if receiptCommit == "" {
		t.Fatal("development closure receipt-only commit was not found from recorded implementation lineage")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, head).Run() != nil {
		t.Fatal("development closure receipt commit is not an ancestor of the current development head")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receipt.RoutingBaseHead, receiptCommit).Run() != nil {
		t.Fatal("development closure receipt commit is not descended from the recorded routing base")
	}
	if gitText("rev-parse", "HEAD:"+receiptRelative) != gitText("rev-parse", receiptCommit+":"+receiptRelative) {
		t.Fatal("development closure receipt bytes changed after the receipt-only commit")
	}
	for relative, binding := range receipt.BoundFiles {
		clean := filepath.ToSlash(relative)
		if !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("development closure validation receipt contains unsafe bound file %q", relative)
		}
		if historicalBlob := gitText("rev-parse", receiptCommit+":"+clean); historicalBlob != binding.GitBlobSHA {
			t.Fatalf("development closure receipt historical bound blob mismatch for %s", relative)
		}
	}
}
