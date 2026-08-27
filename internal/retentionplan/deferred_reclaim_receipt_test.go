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

func TestEvent144DeferredReclaimOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptRelative := "config/event144-deferred-reclaim-validation-receipt.json"
	receiptPath := filepath.Join(root, filepath.FromSlash(receiptRelative))
	raw, err := os.ReadFile(receiptPath)
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatalf("read Event144 deferred reclaim receipt: %v", err)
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
			ExactHeadCheckout             string `json:"exact_head_checkout"`
			FullRepositoryRegression      string `json:"full_repository_regression"`
			UTF8SecretScan                string `json:"utf8_secret_scan"`
			UTF16SecretScan               string `json:"utf16_secret_scan"`
			Event144DeferredReclaim       string `json:"event144_deferred_reclaim"`
			Event143Continuity            string `json:"event143_continuity"`
			Event142Continuity            string `json:"event142_continuity"`
			Legacy30005000ScaleContinuity string `json:"legacy_3000_5000_scale_continuity"`
			GoVet                         string `json:"go_vet"`
			WindowsRace                   string `json:"windows_race"`
			WindowsRaceTestsExecuted      bool   `json:"windows_race_tests_executed"`
			WindowsRacePassClaimed        bool   `json:"windows_race_pass_claimed"`
			ReproducibleWindowsRuntime    string `json:"reproducible_windows_runtime_identity"`
			ReadOnlyHardwareValidation    string `json:"read_only_hardware_validation"`
			SelfHostedCodeQLSARIF         string `json:"self_hosted_codeql_sarif"`
		} `json:"validation_lanes"`
		DeferredReclaimGate struct {
			ExactEvent143ParentBinding             bool   `json:"exact_event143_parent_binding"`
			DeferredReclaimLedgerValidated         bool   `json:"deferred_reclaim_ledger_validated"`
			ConfirmedReclaimBytes                  uint64 `json:"confirmed_reclaim_bytes"`
			CapacityCreditBytes                    uint64 `json:"capacity_credit_bytes"`
			DeletionObserved                       bool   `json:"deletion_observed"`
			CapacityCreditAuthorized               bool   `json:"capacity_credit_authorized"`
			NoCapacityAssumptionBeforeProof        bool   `json:"no_capacity_assumption_before_proof"`
			ExternalDeletionEvidenceRequired       bool   `json:"external_deletion_evidence_required"`
			SeparatePostDeleteEvidenceGateRequired bool   `json:"separate_post_delete_evidence_gate_required"`
		} `json:"deferred_reclaim_gate"`
		BoundFiles map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &receipt); err != nil {
		t.Fatalf("decode Event144 deferred reclaim receipt: %v", err)
	}
	if receipt.SchemaVersion != "modops.event144-deferred-reclaim-validation-receipt.v1" || receipt.Event != DeferredReclaimEventNumber || receipt.ParentEvent != DeferredReclaimParentEventNumber || receipt.Scope != "EXECUTION_NEUTRAL_DEFERRED_RECLAIM_ACCOUNTING_ONLY" {
		t.Fatal("unexpected Event144 deferred reclaim receipt identity")
	}
	if !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceipt || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentValidation {
		t.Fatal("Event144 deferred reclaim receipt governance boundary is invalid")
	}
	gate := receipt.DeferredReclaimGate
	if !gate.ExactEvent143ParentBinding || !gate.DeferredReclaimLedgerValidated || gate.ConfirmedReclaimBytes != 0 || gate.CapacityCreditBytes != 0 || gate.DeletionObserved || gate.CapacityCreditAuthorized || !gate.NoCapacityAssumptionBeforeProof || !gate.ExternalDeletionEvidenceRequired || !gate.SeparatePostDeleteEvidenceGateRequired {
		t.Fatal("Event144 deferred reclaim receipt widened capacity or execution authority")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	if !sha40.MatchString(receipt.ImplementationValidationHead) || !sha40.MatchString(receipt.ImplementationTreeSHA) || !sha40.MatchString(receipt.RoutingBaseHead) || !sha40.MatchString(receipt.WorkflowTreeSHA) {
		t.Fatal("Event144 deferred reclaim receipt contains invalid Git identities")
	}
	run := receipt.ImplementationValidationRun
	if run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactHeadQualityJobID <= 0 || run.ReproducibleWindowsHardwareJobID <= 0 || run.CodeQLSelfHostedJobID <= 0 || run.AllRequiredJobs != "PASS" {
		t.Fatal("Event144 deferred reclaim receipt lacks complete implementation validation evidence")
	}
	lanes := receipt.ValidationLanes
	for name, value := range map[string]string{
		"exact_head_checkout":                    lanes.ExactHeadCheckout,
		"full_repository_regression":             lanes.FullRepositoryRegression,
		"utf8_secret_scan":                       lanes.UTF8SecretScan,
		"utf16_secret_scan":                      lanes.UTF16SecretScan,
		"event144_deferred_reclaim":              lanes.Event144DeferredReclaim,
		"event143_continuity":                    lanes.Event143Continuity,
		"event142_continuity":                    lanes.Event142Continuity,
		"legacy_3000_5000_scale_continuity":      lanes.Legacy30005000ScaleContinuity,
		"go_vet":                                 lanes.GoVet,
		"reproducible_windows_runtime_identity":  lanes.ReproducibleWindowsRuntime,
		"read_only_hardware_validation":          lanes.ReadOnlyHardwareValidation,
		"self_hosted_codeql_sarif":               lanes.SelfHostedCodeQLSARIF,
	} {
		if value != "PASS" {
			t.Fatalf("Event144 deferred reclaim receipt lane %s is not PASS", name)
		}
	}
	if lanes.WindowsRace != "DEFERRED_NO_GCC" || lanes.WindowsRaceTestsExecuted || lanes.WindowsRacePassClaimed {
		t.Fatal("Event144 deferred reclaim receipt misstates Windows race evidence")
	}
	for name, opened := range receipt.SafetyBoundary {
		if opened {
			t.Fatalf("Event144 deferred reclaim receipt opens safety boundary %s", name)
		}
	}
	if len(receipt.BoundFiles) < 8 {
		t.Fatal("Event144 deferred reclaim receipt bound-file coverage is incomplete")
	}
	if _, selfBound := receipt.BoundFiles[receiptRelative]; selfBound {
		t.Fatal("Event144 deferred reclaim receipt may not bind itself")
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
		t.Fatal("Event144 deferred reclaim receipt implementation-tree binding mismatch")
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
			t.Fatal("Event144 deferred reclaim receipt lineage is ambiguous")
		}
		receiptCommit = candidate
	}
	if receiptCommit == "" {
		t.Fatal("Event144 deferred reclaim receipt-only commit was not found")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, head).Run() != nil {
		t.Fatal("Event144 deferred reclaim receipt commit is not an ancestor of current development head")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receipt.RoutingBaseHead, receiptCommit).Run() != nil {
		t.Fatal("Event144 deferred reclaim receipt is not descended from routing base")
	}
	if gitText("rev-parse", receiptCommit+":.github/workflows") != receipt.WorkflowTreeSHA {
		t.Fatal("Event144 deferred reclaim receipt workflow-tree binding mismatch")
	}
	if gitText("rev-parse", "HEAD:"+receiptRelative) != gitText("rev-parse", receiptCommit+":"+receiptRelative) {
		t.Fatal("Event144 deferred reclaim receipt bytes changed after receipt-only commit")
	}
	for relative, binding := range receipt.BoundFiles {
		clean := filepath.ToSlash(relative)
		if !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("Event144 deferred reclaim receipt contains unsafe bound file %q", relative)
		}
		if historicalBlob := gitText("rev-parse", receiptCommit+":"+clean); historicalBlob != binding.GitBlobSHA {
			t.Fatalf("Event144 deferred reclaim receipt historical bound blob mismatch for %s", relative)
		}
	}
}
