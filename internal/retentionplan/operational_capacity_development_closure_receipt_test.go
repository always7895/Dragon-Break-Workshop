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

func TestEvent151OperationalCapacityDevelopmentClosureOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	receiptRelative := "config/event151-operational-capacity-development-closure-validation-receipt.json"
	raw, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(receiptRelative)))
	if os.IsNotExist(err) {
		return
	}
	if err != nil {
		t.Fatalf("read Event151 validation receipt: %v", err)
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
			ExactHeadCheckout                  string `json:"exact_head_checkout"`
			FullRepositoryRegression           string `json:"full_repository_regression"`
			UTF8SecretScan                     string `json:"utf8_secret_scan"`
			UTF16SecretScan                    string `json:"utf16_secret_scan"`
			Event151DevelopmentClosure         string `json:"event151_operational_capacity_development_closure"`
			Event150Continuity                 string `json:"event150_continuity"`
			Event149Continuity                 string `json:"event149_continuity"`
			Event148Continuity                 string `json:"event148_continuity"`
			Event147Continuity                 string `json:"event147_continuity"`
			Event146Continuity                 string `json:"event146_continuity"`
			Event145Continuity                 string `json:"event145_continuity"`
			Event144Continuity                 string `json:"event144_continuity"`
			Event143Continuity                 string `json:"event143_continuity"`
			Event142Continuity                 string `json:"event142_continuity"`
			Legacy30005000ScaleContinuity      string `json:"legacy_3000_5000_scale_continuity"`
			GoVet                              string `json:"go_vet"`
			WindowsRace                        string `json:"windows_race"`
			WindowsRaceTestsExecuted           bool   `json:"windows_race_tests_executed"`
			WindowsRacePassClaimed             bool   `json:"windows_race_pass_claimed"`
			ReproducibleWindowsRuntimeIdentity string `json:"reproducible_windows_runtime_identity"`
			ReadOnlyHardwareValidation         string `json:"read_only_hardware_validation"`
			SelfHostedCodeQLSARIF              string `json:"self_hosted_codeql_sarif"`
		} `json:"validation_lanes"`
		ClosureGate struct {
			ExactEvent150AuthorizationChainReconstruction bool `json:"exact_event150_authorization_chain_reconstruction"`
			ExactUpstreamDocumentBindings                 bool `json:"exact_upstream_document_bindings"`
			ClosureLogicValidated                         bool `json:"closure_logic_validated"`
			ExternalAuthorizationFreshnessExtended        bool `json:"external_authorization_freshness_extended"`
			FreshOperationalAuthorizationRequired         bool `json:"fresh_operational_authorization_required_before_use"`
			RealExternalAuthorizationAdmitted             bool `json:"real_external_authorization_admitted"`
			RealOperationalCapacityChainClosed            bool `json:"real_operational_capacity_chain_closed"`
			OperationalCapacityUseAuthorized              bool `json:"operational_capacity_use_authorized"`
			CapacityUsableForInstallation                 bool `json:"capacity_usable_for_installation"`
			RuntimeCapacityClaimAuthorized                bool `json:"runtime_capacity_claim_authorized"`
			ProductionCapacityAuthorized                  bool `json:"production_capacity_authorized"`
			SeparateOperationalUseGateRequired            bool `json:"separate_operational_capacity_use_gate_required"`
		} `json:"operational_capacity_development_closure_gate"`
		BoundFiles map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		ReceiptBinding struct {
			ReceiptPath                              string `json:"receipt_path"`
			ReceiptMayNotBindItself                  bool   `json:"receipt_may_not_bind_itself"`
			ImplementationEvidenceBoundToPreReceipt  bool   `json:"implementation_evidence_is_bound_to_pre_receipt_head"`
			IndependentReceiptHeadValidationRequired bool   `json:"independent_receipt_head_revalidation_required"`
		} `json:"receipt_binding"`
		PublicReleaseBoundary struct {
			PublicSnapshotAuthorized                             bool   `json:"public_snapshot_authorized"`
			CleanExportWithoutInheritedGitHistoryRequired        bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
			RequiredPrivacyCheck                                 string `json:"required_privacy_check"`
			PrivacyOrSecretFindingFailsClosed                    bool   `json:"privacy_or_secret_finding_fails_closed"`
			PrivateDevelopmentMetadataIsNotPublicReleaseEvidence bool   `json:"private_development_metadata_is_not_public_release_evidence"`
		} `json:"public_release_boundary"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &receipt); err != nil {
		t.Fatalf("decode Event151 validation receipt: %v", err)
	}
	if receipt.SchemaVersion != "modops.event151-operational-capacity-development-closure-validation-receipt.v1" || receipt.Event != OperationalCapacityDevelopmentClosureEventNumber || receipt.ParentEvent != OperationalCapacityDevelopmentClosureParentEventNumber || receipt.Scope != "DEVELOPMENT_ONLY_OPERATIONAL_CAPACITY_CHAIN_CLOSURE" {
		t.Fatal("unexpected Event151 validation receipt identity")
	}
	if !receipt.DevelopmentOnly || !receipt.PlanningOnly || receipt.ProductionScopeIncluded || receipt.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !receipt.NonSelfValidatingReceipt || !receipt.ImplementationValidationCompletedBeforeReceipt || receipt.ReceiptCommitValidatesItself || !receipt.ReceiptContainingHeadRequiresIndependentValidation {
		t.Fatal("Event151 validation receipt governance boundary is invalid")
	}
	gate := receipt.ClosureGate
	if !gate.ExactEvent150AuthorizationChainReconstruction || !gate.ExactUpstreamDocumentBindings || !gate.ClosureLogicValidated || gate.ExternalAuthorizationFreshnessExtended || !gate.FreshOperationalAuthorizationRequired || gate.RealExternalAuthorizationAdmitted || gate.RealOperationalCapacityChainClosed || gate.OperationalCapacityUseAuthorized || gate.CapacityUsableForInstallation || gate.RuntimeCapacityClaimAuthorized || gate.ProductionCapacityAuthorized || !gate.SeparateOperationalUseGateRequired {
		t.Fatal("Event151 validation receipt widened operational authority or overstated real evidence")
	}
	lanes := receipt.ValidationLanes
	for name, value := range map[string]string{
		"exact_head_checkout":                               lanes.ExactHeadCheckout,
		"full_repository_regression":                        lanes.FullRepositoryRegression,
		"utf8_secret_scan":                                  lanes.UTF8SecretScan,
		"utf16_secret_scan":                                 lanes.UTF16SecretScan,
		"event151_operational_capacity_development_closure": lanes.Event151DevelopmentClosure,
		"event150_continuity":                               lanes.Event150Continuity,
		"event149_continuity":                               lanes.Event149Continuity,
		"event148_continuity":                               lanes.Event148Continuity,
		"event147_continuity":                               lanes.Event147Continuity,
		"event146_continuity":                               lanes.Event146Continuity,
		"event145_continuity":                               lanes.Event145Continuity,
		"event144_continuity":                               lanes.Event144Continuity,
		"event143_continuity":                               lanes.Event143Continuity,
		"event142_continuity":                               lanes.Event142Continuity,
		"legacy_3000_5000_scale_continuity":                 lanes.Legacy30005000ScaleContinuity,
		"go_vet":                                            lanes.GoVet,
		"reproducible_windows_runtime_identity":             lanes.ReproducibleWindowsRuntimeIdentity,
		"read_only_hardware_validation":                     lanes.ReadOnlyHardwareValidation,
		"self_hosted_codeql_sarif":                          lanes.SelfHostedCodeQLSARIF,
	} {
		if value != "PASS" {
			t.Fatalf("Event151 validation receipt lane %s is %q", name, value)
		}
	}
	if lanes.WindowsRace != "DEFERRED_NO_GCC" || lanes.WindowsRaceTestsExecuted || lanes.WindowsRacePassClaimed {
		t.Fatal("Event151 validation receipt misstates Windows race evidence")
	}
	for name, opened := range receipt.SafetyBoundary {
		if opened {
			t.Fatalf("Event151 validation receipt opens safety boundary %s", name)
		}
	}
	public := receipt.PublicReleaseBoundary
	if public.PublicSnapshotAuthorized || !public.CleanExportWithoutInheritedGitHistoryRequired || public.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !public.PrivacyOrSecretFindingFailsClosed || !public.PrivateDevelopmentMetadataIsNotPublicReleaseEvidence {
		t.Fatal("Event151 validation receipt public-release boundary is incomplete")
	}

	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	if !sha40.MatchString(receipt.ImplementationValidationHead) || !sha40.MatchString(receipt.ImplementationTreeSHA) || !sha40.MatchString(receipt.RoutingBaseHead) || !sha40.MatchString(receipt.WorkflowTreeSHA) {
		t.Fatal("Event151 validation receipt contains invalid Git identities")
	}
	run := receipt.ImplementationValidationRun
	if run.WorkflowRunID <= 0 || run.PullRequestNumber <= 0 || run.ExactHeadQualityJobID <= 0 || run.ReproducibleWindowsHardwareJobID <= 0 || run.CodeQLSelfHostedJobID <= 0 || run.AllRequiredJobs != "PASS" {
		t.Fatal("Event151 validation receipt lacks complete implementation validation evidence")
	}
	if len(receipt.BoundFiles) < 12 {
		t.Fatal("Event151 validation receipt bound-file coverage is incomplete")
	}
	if _, selfBound := receipt.BoundFiles[receiptRelative]; selfBound {
		t.Fatal("Event151 validation receipt may not bind itself")
	}
	binding := receipt.ReceiptBinding
	if binding.ReceiptPath != receiptRelative || !binding.ReceiptMayNotBindItself || !binding.ImplementationEvidenceBoundToPreReceipt || !binding.IndependentReceiptHeadValidationRequired {
		t.Fatal("Event151 validation receipt binding policy is incomplete")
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
		t.Fatal("Event151 receipt implementation-tree binding mismatch")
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
			t.Fatal("Event151 validation receipt lineage is ambiguous")
		}
		receiptCommit = candidate
	}
	if receiptCommit == "" {
		t.Fatal("Event151 validation receipt-only commit was not found")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receiptCommit, head).Run() != nil {
		t.Fatal("Event151 validation receipt commit is not an ancestor of current development head")
	}
	if exec.Command("git", "-C", root, "merge-base", "--is-ancestor", receipt.RoutingBaseHead, receiptCommit).Run() != nil {
		t.Fatal("Event151 validation receipt is not descended from the routing base")
	}
	if gitText("rev-parse", receiptCommit+":.github/workflows") != receipt.WorkflowTreeSHA {
		t.Fatal("Event151 validation receipt workflow-tree binding mismatch")
	}
	if gitText("rev-parse", "HEAD:"+receiptRelative) != gitText("rev-parse", receiptCommit+":"+receiptRelative) {
		t.Fatal("Event151 validation receipt bytes changed after receipt-only commit")
	}
	for relative, fileBinding := range receipt.BoundFiles {
		clean := filepath.ToSlash(relative)
		if !sha40.MatchString(fileBinding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("Event151 validation receipt contains unsafe bound file %q", relative)
		}
		if historicalBlob := gitText("rev-parse", receiptCommit+":"+clean); historicalBlob != fileBinding.GitBlobSHA {
			t.Fatalf("Event151 validation receipt historical bound blob mismatch for %s", relative)
		}
	}
}
