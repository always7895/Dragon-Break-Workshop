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

func TestEvent148CapacityApplicationOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptRelative := "config/event148-capacity-application-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptRelative)))
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatalf("read Event148 validation receipt: %v", err)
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
			ExactHeadCheckout           string `json:"exact_head_checkout"`
			FullRepositoryRegression    string `json:"full_repository_regression"`
			UTF8SecretScan              string `json:"utf8_secret_scan"`
			UTF16SecretScan             string `json:"utf16_secret_scan"`
			Event148CapacityApplication string `json:"event148_capacity_application"`
			Event147Continuity          string `json:"event147_continuity"`
			Event146Continuity          string `json:"event146_continuity"`
			Event145Continuity          string `json:"event145_continuity"`
			Event144Continuity          string `json:"event144_continuity"`
			Event143Continuity          string `json:"event143_continuity"`
			Event142Continuity          string `json:"event142_continuity"`
			LegacyScaleContinuity       string `json:"legacy_3000_5000_scale_continuity"`
			GoVet                       string `json:"go_vet"`
			WindowsRace                 string `json:"windows_race"`
			WindowsRaceTestsExecuted    bool   `json:"windows_race_tests_executed"`
			WindowsRacePassClaimed      bool   `json:"windows_race_pass_claimed"`
			ReproducibleWindowsRuntime  string `json:"reproducible_windows_runtime_identity"`
			ReadOnlyHardwareValidation  string `json:"read_only_hardware_validation"`
			SelfHostedCodeQLSARIF       string `json:"self_hosted_codeql_sarif"`
		} `json:"validation_lanes"`
		ApplicationGate struct {
			ExactEvent147SettlementBinding              bool `json:"exact_event147_settlement_binding"`
			ApplicationLogicValidated                   bool `json:"application_logic_validated"`
			RealExternalApplicationAdmitted             bool `json:"real_external_application_admitted"`
			SyntheticFixtureIsApplicationEvidence       bool `json:"synthetic_fixture_is_application_evidence"`
			DevelopmentPlanningApplicationMayBeRecorded bool `json:"development_planning_application_may_be_recorded"`
			CapacityUsableForInstallation               bool `json:"capacity_usable_for_installation"`
			RuntimeCapacityClaimAuthorized              bool `json:"runtime_capacity_claim_authorized"`
			ProductionCapacityAuthorized                bool `json:"production_capacity_authorized"`
			FurtherOperationalGateRequired              bool `json:"further_operational_capacity_gate_required"`
		} `json:"capacity_application_gate"`
		BoundFiles map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &receipt); err != nil {
		t.Fatalf("decode Event148 validation receipt: %v", err)
	}
	if receipt.SchemaVersion != "modops.event148-capacity-application-validation-receipt.v1" || receipt.Event != CapacityApplicationEventNumber || receipt.ParentEvent != CapacityApplicationParentEventNumber || receipt.Scope != "DEVELOPMENT_ONLY_CAPACITY_APPLICATION_ADMISSION" {
		t.Fatal("unexpected Event148 validation receipt identity")
	}
	if !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceipt || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentValidation {
		t.Fatal("Event148 validation receipt governance boundary is invalid")
	}
	gate := receipt.ApplicationGate
	if !gate.ExactEvent147SettlementBinding || !gate.ApplicationLogicValidated || gate.RealExternalApplicationAdmitted || gate.SyntheticFixtureIsApplicationEvidence || !gate.DevelopmentPlanningApplicationMayBeRecorded || gate.CapacityUsableForInstallation || gate.RuntimeCapacityClaimAuthorized || gate.ProductionCapacityAuthorized || !gate.FurtherOperationalGateRequired {
		t.Fatal("Event148 validation receipt widened operational capacity authority")
	}
	lanes := receipt.ValidationLanes
	for _, value := range []string{lanes.ExactHeadCheckout, lanes.FullRepositoryRegression, lanes.UTF8SecretScan, lanes.UTF16SecretScan, lanes.Event148CapacityApplication, lanes.Event147Continuity, lanes.Event146Continuity, lanes.Event145Continuity, lanes.Event144Continuity, lanes.Event143Continuity, lanes.Event142Continuity, lanes.LegacyScaleContinuity, lanes.GoVet, lanes.ReproducibleWindowsRuntime, lanes.ReadOnlyHardwareValidation, lanes.SelfHostedCodeQLSARIF} {
		if value != "PASS" {
			t.Fatalf("Event148 validation receipt required PASS lane is %q", value)
		}
	}
	if lanes.WindowsRace != "DEFERRED_NO_GCC" || lanes.WindowsRaceTestsExecuted || lanes.WindowsRacePassClaimed {
		t.Fatal("Event148 validation receipt misstates Windows race evidence")
	}
	for name, opened := range receipt.SafetyBoundary {
		if opened {
			t.Fatalf("Event148 validation receipt opens safety boundary %s", name)
		}
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	if !sha40.MatchString(receipt.ImplementationValidationHead) || !sha40.MatchString(receipt.ImplementationTreeSHA) || !sha40.MatchString(receipt.RoutingBaseHead) || !sha40.MatchString(receipt.WorkflowTreeSHA) {
		t.Fatal("Event148 validation receipt contains invalid Git identities")
	}
	run := receipt.ImplementationValidationRun
	if run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactHeadQualityJobID <= 0 || run.ReproducibleWindowsHardwareJobID <= 0 || run.CodeQLSelfHostedJobID <= 0 || run.AllRequiredJobs != "PASS" {
		t.Fatal("Event148 validation receipt lacks complete implementation validation evidence")
	}
	if _, selfBound := receipt.BoundFiles[receiptRelative]; selfBound {
		t.Fatal("Event148 validation receipt may not bind itself")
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
		t.Fatal("Event148 receipt implementation-tree binding mismatch")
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
			t.Fatal("Event148 validation receipt lineage is ambiguous")
		}
		receiptCommit = candidate
	}
	if receiptCommit == "" {
		t.Fatal("Event148 validation receipt-only commit was not found")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, head).Run() != nil {
		t.Fatal("Event148 validation receipt commit is not an ancestor of current development head")
	}
	if gitText("rev-parse", receiptCommit+":.github/workflows") != receipt.WorkflowTreeSHA {
		t.Fatal("Event148 validation receipt workflow-tree binding mismatch")
	}
	if gitText("rev-parse", "HEAD:"+receiptRelative) != gitText("rev-parse", receiptCommit+":"+receiptRelative) {
		t.Fatal("Event148 validation receipt bytes changed after receipt-only commit")
	}
	for relative, binding := range receipt.BoundFiles {
		clean := filepath.ToSlash(relative)
		if !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("Event148 validation receipt contains unsafe bound file %q", relative)
		}
		if historicalBlob := gitText("rev-parse", receiptCommit+":"+clean); historicalBlob != binding.GitBlobSHA {
			t.Fatalf("Event148 validation receipt historical bound blob mismatch for %s", relative)
		}
	}
}
