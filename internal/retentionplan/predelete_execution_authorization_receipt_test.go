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

func TestEvent143DeletionExecutionAuthorizationOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptRelative := "config/event143-predelete-deletion-execution-authorization-validation-receipt.json"
	receiptPath := filepath.Join(root, filepath.FromSlash(receiptRelative))
	raw, err := os.ReadFile(receiptPath)
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatalf("read execution-authorization validation receipt: %v", err)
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
		WorkflowTreeSHA                                    string `json:"workflow_tree_sha"`
		ImplementationValidationRun                        struct {
			WorkflowRunID                    int64  `json:"workflow_run_id"`
			PullRequestNumber                int    `json:"pull_request_number"`
			ExactHeadQualityJobID            int64  `json:"exact_head_quality_job_id"`
			ReproducibleWindowsHardwareJobID int64  `json:"reproducible_windows_and_hardware_job_id"`
			CodeQLSelfHostedJobID            int64  `json:"codeql_self_hosted_job_id"`
			AllRequiredJobs                  string `json:"all_required_jobs"`
		} `json:"implementation_validation_run"`
		ValidationLanes struct {
			WindowsRace              string `json:"windows_race"`
			WindowsRaceTestsExecuted bool   `json:"windows_race_tests_executed"`
			WindowsRacePassClaimed   bool   `json:"windows_race_pass_claimed"`
		} `json:"validation_lanes"`
		AuthorizationGate struct {
			AuthorizationEvidenceAdmissible    bool `json:"authorization_evidence_admissible"`
			ExactRequestBinding                bool `json:"exact_request_binding"`
			IndependentAuthorizationReview     bool `json:"independent_authorization_review"`
			ExternalLeaseCASRequired           bool `json:"external_lease_cas_required"`
			FinalIdentityCompareStillRequired  bool `json:"final_identity_compare_still_required"`
			TransactionReadyForExecution       bool `json:"transaction_ready_for_execution"`
			DeletionAuthorizedByGate           bool `json:"deletion_authorized_by_gate"`
			FilesystemMutationAuthorizedByGate bool `json:"filesystem_mutation_authorized_by_gate"`
			DeletionExecutorIncluded           bool `json:"deletion_executor_included"`
		} `json:"execution_authorization_gate"`
		BoundFiles map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &receipt); err != nil {
		t.Fatalf("decode execution-authorization validation receipt: %v", err)
	}
	if receipt.SchemaVersion != "modops.event143-predelete-deletion-execution-authorization-validation-receipt.v1" || receipt.Event != EventNumber || receipt.ParentEvent != ParentEventNumber || receipt.Scope != "EXECUTION_NEUTRAL_EXTERNAL_DELETION_AUTHORIZATION_EVIDENCE_ADMISSION_ONLY" {
		t.Fatal("unexpected execution-authorization validation receipt identity")
	}
	if !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceipt || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentValidation {
		t.Fatal("execution-authorization validation receipt governance boundary is invalid")
	}
	gate := receipt.AuthorizationGate
	if !gate.AuthorizationEvidenceAdmissible || !gate.ExactRequestBinding || !gate.IndependentAuthorizationReview || !gate.ExternalLeaseCASRequired || !gate.FinalIdentityCompareStillRequired || gate.TransactionReadyForExecution || gate.DeletionAuthorizedByGate || gate.FilesystemMutationAuthorizedByGate || gate.DeletionExecutorIncluded {
		t.Fatal("execution-authorization validation receipt widens execution authority")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	if !sha40.MatchString(receipt.ImplementationValidationHead) || !sha40.MatchString(receipt.ImplementationTreeSHA) || !sha40.MatchString(receipt.RoutingBaseHead) || !sha40.MatchString(receipt.WorkflowTreeSHA) {
		t.Fatal("execution-authorization validation receipt contains invalid Git identities")
	}
	run := receipt.ImplementationValidationRun
	if run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactHeadQualityJobID <= 0 || run.ReproducibleWindowsHardwareJobID <= 0 || run.CodeQLSelfHostedJobID <= 0 || run.AllRequiredJobs != "PASS" {
		t.Fatal("execution-authorization validation receipt lacks complete implementation validation evidence")
	}
	if receipt.ValidationLanes.WindowsRace != "DEFERRED_NO_GCC" || receipt.ValidationLanes.WindowsRaceTestsExecuted || receipt.ValidationLanes.WindowsRacePassClaimed {
		t.Fatal("execution-authorization validation receipt misstates Windows race evidence")
	}
	for name, opened := range receipt.SafetyBoundary {
		if opened {
			t.Fatalf("execution-authorization validation receipt opens safety boundary %s", name)
		}
	}
	if len(receipt.BoundFiles) < 8 {
		t.Fatal("execution-authorization validation receipt bound-file coverage is incomplete")
	}
	if _, selfBound := receipt.BoundFiles[receiptRelative]; selfBound {
		t.Fatal("execution-authorization validation receipt may not bind itself")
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

	head := gitText("rev-parse", "HEAD")
	if gitText("rev-parse", receipt.ImplementationValidationHead+"^{tree}") != receipt.ImplementationTreeSHA {
		t.Fatal("execution-authorization receipt implementation-tree binding mismatch")
	}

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
			t.Fatal("execution-authorization receipt lineage is ambiguous")
		}
		receiptCommit = candidate
	}
	if receiptCommit == "" {
		t.Fatal("execution-authorization receipt-only commit was not found from recorded implementation lineage")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, head).Run() != nil {
		t.Fatal("execution-authorization receipt commit is not an ancestor of the current development head")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receipt.RoutingBaseHead, receiptCommit).Run() != nil {
		t.Fatal("execution-authorization receipt commit is not descended from the recorded routing base")
	}
	if gitText("rev-parse", receiptCommit+":.github/workflows") != receipt.WorkflowTreeSHA {
		t.Fatal("execution-authorization receipt historical workflow-tree binding mismatch")
	}
	if gitText("rev-parse", "HEAD:"+receiptRelative) != gitText("rev-parse", receiptCommit+":"+receiptRelative) {
		t.Fatal("execution-authorization receipt bytes changed after the validated receipt-only commit")
	}

	for relative, binding := range receipt.BoundFiles {
		clean := filepath.ToSlash(relative)
		if !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("execution-authorization validation receipt contains unsafe bound file %q", relative)
		}
		if historicalBlob := gitText("rev-parse", receiptCommit+":"+clean); historicalBlob != binding.GitBlobSHA {
			t.Fatalf("execution-authorization receipt historical bound blob mismatch for %s", relative)
		}
	}
}
