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

func TestEvent146PostDeleteEvidenceAdmissionOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptRelative := "config/event146-post-delete-evidence-admission-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptRelative)))
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatalf("read Event146 validation receipt: %v", err)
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
			Event146PostDeleteAdmission   string `json:"event146_post_delete_evidence_admission"`
			Event145PostDeleteRequest     string `json:"event145_post_delete_evidence_request"`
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
		AdmissionGate struct {
			ExactEvent145RequestBinding       bool   `json:"exact_event145_request_binding"`
			AdmissionLogicValidated           bool   `json:"admission_logic_validated"`
			RealExternalEvidenceAdmitted      bool   `json:"real_external_evidence_admitted"`
			SyntheticFixtureIsRuntimeEvidence bool   `json:"synthetic_fixture_is_runtime_evidence"`
			ConfirmedReclaimIsEvidenceOnly    bool   `json:"confirmed_reclaim_is_development_evidence_only"`
			CapacityCreditBytes               uint64 `json:"capacity_credit_bytes"`
			CapacityCreditAuthorizedByGate    bool   `json:"capacity_credit_authorized_by_gate"`
			DeletionObservedByGate            bool   `json:"deletion_observed_by_gate"`
			FilesystemObservationByGate       bool   `json:"filesystem_observation_by_gate"`
			FilesystemMutationAuthorized      bool   `json:"filesystem_mutation_authorized_by_gate"`
			SeparateExternalEvidenceRequired  bool   `json:"separate_external_evidence_required"`
			SeparateCapacitySettlement        bool   `json:"separate_capacity_settlement_required"`
		} `json:"post_delete_evidence_admission_gate"`
		BoundFiles map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &receipt); err != nil {
		t.Fatalf("decode Event146 validation receipt: %v", err)
	}
	if receipt.SchemaVersion != "modops.event146-post-delete-evidence-admission-validation-receipt.v1" || receipt.Event != PostDeleteEvidenceAdmissionEventNumber || receipt.ParentEvent != PostDeleteEvidenceAdmissionParentEventNumber || receipt.Scope != "EXECUTION_NEUTRAL_POST_DELETE_EVIDENCE_ADMISSION_ONLY" {
		t.Fatal("unexpected Event146 validation receipt identity")
	}
	if !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceipt || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentValidation {
		t.Fatal("Event146 validation receipt governance boundary is invalid")
	}
	gate := receipt.AdmissionGate
	if !gate.ExactEvent145RequestBinding || !gate.AdmissionLogicValidated || gate.RealExternalEvidenceAdmitted || gate.SyntheticFixtureIsRuntimeEvidence || !gate.ConfirmedReclaimIsEvidenceOnly || gate.CapacityCreditBytes != 0 || gate.CapacityCreditAuthorizedByGate || gate.DeletionObservedByGate || gate.FilesystemObservationByGate || gate.FilesystemMutationAuthorized || !gate.SeparateExternalEvidenceRequired || !gate.SeparateCapacitySettlement {
		t.Fatal("Event146 validation receipt widened external-evidence, observation, mutation, or capacity authority")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	if !sha40.MatchString(receipt.ImplementationValidationHead) || !sha40.MatchString(receipt.ImplementationTreeSHA) || !sha40.MatchString(receipt.RoutingBaseHead) || !sha40.MatchString(receipt.WorkflowTreeSHA) {
		t.Fatal("Event146 validation receipt contains invalid Git identities")
	}
	run := receipt.ImplementationValidationRun
	if run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactHeadQualityJobID <= 0 || run.ReproducibleWindowsHardwareJobID <= 0 || run.CodeQLSelfHostedJobID <= 0 || run.AllRequiredJobs != "PASS" {
		t.Fatal("Event146 validation receipt lacks complete implementation validation evidence")
	}
	lanes := receipt.ValidationLanes
	for _, value := range []string{lanes.ExactHeadCheckout, lanes.FullRepositoryRegression, lanes.UTF8SecretScan, lanes.UTF16SecretScan, lanes.Event146PostDeleteAdmission, lanes.Event145PostDeleteRequest, lanes.Event144DeferredReclaim, lanes.Event143Continuity, lanes.Event142Continuity, lanes.Legacy30005000ScaleContinuity, lanes.GoVet, lanes.ReproducibleWindowsRuntime, lanes.ReadOnlyHardwareValidation, lanes.SelfHostedCodeQLSARIF} {
		if value != "PASS" {
			t.Fatalf("Event146 validation receipt required PASS lane is %q", value)
		}
	}
	if lanes.WindowsRace != "DEFERRED_NO_GCC" || lanes.WindowsRaceTestsExecuted || lanes.WindowsRacePassClaimed {
		t.Fatal("Event146 validation receipt misstates Windows race evidence")
	}
	for name, opened := range receipt.SafetyBoundary {
		if opened {
			t.Fatalf("Event146 validation receipt opens safety boundary %s", name)
		}
	}
	if len(receipt.BoundFiles) < 9 {
		t.Fatal("Event146 validation receipt bound-file coverage is incomplete")
	}
	if _, selfBound := receipt.BoundFiles[receiptRelative]; selfBound {
		t.Fatal("Event146 validation receipt may not bind itself")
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
		t.Fatal("Event146 validation receipt implementation-tree binding mismatch")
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
			t.Fatal("Event146 validation receipt lineage is ambiguous")
		}
		receiptCommit = candidate
	}
	if receiptCommit == "" {
		t.Fatal("Event146 validation receipt-only commit was not found")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, head).Run() != nil {
		t.Fatal("Event146 validation receipt commit is not an ancestor of current development head")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receipt.RoutingBaseHead, receiptCommit).Run() != nil {
		t.Fatal("Event146 validation receipt is not descended from routing base")
	}
	if gitText("rev-parse", receiptCommit+":.github/workflows") != receipt.WorkflowTreeSHA {
		t.Fatal("Event146 validation receipt workflow-tree binding mismatch")
	}
	if gitText("rev-parse", "HEAD:"+receiptRelative) != gitText("rev-parse", receiptCommit+":"+receiptRelative) {
		t.Fatal("Event146 validation receipt bytes changed after receipt-only commit")
	}
	for relative, binding := range receipt.BoundFiles {
		clean := filepath.ToSlash(relative)
		if !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("Event146 validation receipt contains unsafe bound file %q", relative)
		}
		if historicalBlob := gitText("rev-parse", receiptCommit+":"+clean); historicalBlob != binding.GitBlobSHA {
			t.Fatalf("Event146 validation receipt historical bound blob mismatch for %s", relative)
		}
	}
}
