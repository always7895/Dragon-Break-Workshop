package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

func TestEvent163OperationalCapacityExecutionCommitContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	raw, err := os.ReadFile(filepath.Join(root, "config", "event163-operational-capacity-execution-commit-contract.json"))
	if err != nil {
		t.Fatalf("read Event163 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                   string   `json:"schema_version"`
		Event                                           int      `json:"event"`
		ParentEvent                                     int      `json:"parent_event"`
		DevelopmentOnly                                 bool     `json:"development_only"`
		PlanningOnly                                    bool     `json:"planning_only"`
		ProductionScopeIncluded                         bool     `json:"production_scope_included"`
		ValidatedEvent162PreflightReceiptRequired       bool     `json:"validated_event162_preflight_receipt_required"`
		ExactEvent162PreflightReconstructionRequired    bool     `json:"exact_event162_preflight_reconstruction_required"`
		AuthorizationWindowRevalidationRequired         bool     `json:"authorization_window_revalidation_required"`
		ExactBoundedCapacityBindingRequired             bool     `json:"exact_bounded_capacity_binding_required"`
		SeparateRuntimeOperationalUseGateRequired       bool     `json:"separate_runtime_operational_use_gate_required"`
		OperationalCapacityUseAuthorizedByGate          bool     `json:"operational_capacity_use_authorized_by_gate"`
		OperationalCapacityUsePerformedByGate           bool     `json:"operational_capacity_use_performed_by_gate"`
		CapacityUsableForInstallation                   bool     `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                  bool     `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                    bool     `json:"production_capacity_authorized"`
		FilesystemObservationAuthorizedByGate           bool     `json:"filesystem_observation_authorized_by_gate"`
		FilesystemMutationAuthorizedByGate              bool     `json:"filesystem_mutation_authorized_by_gate"`
		RuntimeActionAuthorizedByGate                   bool     `json:"runtime_action_authorized_by_gate"`
		DeletionAuthorizedByGate                        bool     `json:"deletion_authorized_by_gate"`
		SchemeBRoutingIsolationRequired                 bool     `json:"scheme_b_routing_isolation_required"`
		ExactWorkflowAllowlistSize                      int      `json:"exact_workflow_allowlist_size"`
		DedicatedAutomaticValidatorCount                int      `json:"dedicated_automatic_validator_count"`
		ProtectedHistoricalValidatorCount               int      `json:"protected_historical_validator_count"`
		ProtectedManualOnlyCompatibilityWorkflowCount   int      `json:"protected_manual_only_compatibility_workflow_count"`
		RoutingHeadWorkflowTreeEqualityRequired         bool     `json:"routing_head_workflow_tree_equality_required"`
		ValidationHeadRoutingBaseAncestryRequired       bool     `json:"validation_head_routing_base_ancestry_required"`
		IsolatedEvent163DeltaRequired                   bool     `json:"isolated_event163_delta_required"`
		AutomaticPushProhibited                         bool     `json:"automatic_push_prohibited"`
		AutomaticScheduleProhibited                     bool     `json:"automatic_schedule_prohibited"`
		ValidationReceiptRequiredOnlyAfterImplementation bool    `json:"validation_receipt_required_only_after_implementation_validation"`
		ReceiptHeadIndependentRevalidationRequired      bool     `json:"receipt_containing_head_requires_independent_revalidation"`
		RequiredTests                                   []string `json:"required_tests"`
		BoundFiles                                      map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		PublicReleaseBoundary struct {
			PublicSnapshotAuthorized                      bool   `json:"public_snapshot_authorized"`
			CleanExportWithoutInheritedGitHistoryRequired bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
			RequiredPrivacyCheck                          string `json:"required_privacy_check"`
			PrivacyOrSecretFindingFailsClosed             bool   `json:"privacy_or_secret_finding_fails_closed"`
		} `json:"public_release_boundary"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event163 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event163-operational-capacity-execution-commit-contract.v1" || contract.Event != 163 || contract.ParentEvent != 162 {
		t.Fatal("unexpected Event163 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ValidatedEvent162PreflightReceiptRequired || !contract.ExactEvent162PreflightReconstructionRequired || !contract.AuthorizationWindowRevalidationRequired || !contract.ExactBoundedCapacityBindingRequired || !contract.SeparateRuntimeOperationalUseGateRequired {
		t.Fatal("Event163 contract fail-closed prerequisites are incomplete")
	}
	if contract.OperationalCapacityUseAuthorizedByGate || contract.OperationalCapacityUsePerformedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized || contract.FilesystemObservationAuthorizedByGate || contract.FilesystemMutationAuthorizedByGate || contract.RuntimeActionAuthorizedByGate || contract.DeletionAuthorizedByGate {
		t.Fatal("Event163 contract widens operational authority")
	}
	if !contract.SchemeBRoutingIsolationRequired || contract.ExactWorkflowAllowlistSize != 18 || contract.DedicatedAutomaticValidatorCount != 1 || contract.ProtectedHistoricalValidatorCount != 13 || contract.ProtectedManualOnlyCompatibilityWorkflowCount != 4 || !contract.RoutingHeadWorkflowTreeEqualityRequired || !contract.ValidationHeadRoutingBaseAncestryRequired || !contract.IsolatedEvent163DeltaRequired || !contract.AutomaticPushProhibited || !contract.AutomaticScheduleProhibited || !contract.ValidationReceiptRequiredOnlyAfterImplementation || !contract.ReceiptHeadIndependentRevalidationRequired {
		t.Fatal("Event163 Scheme-B or receipt contract is incomplete")
	}
	publicRelease := contract.PublicReleaseBoundary
	if publicRelease.PublicSnapshotAuthorized || !publicRelease.CleanExportWithoutInheritedGitHistoryRequired || publicRelease.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !publicRelease.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event163 public-release boundary is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event163 contract opens safety boundary %s", name)
		}
	}
	requiredTests := map[string]bool{
		"TestBuildOperationalCapacityExecutionCommitRecordsBoundedDecisionWithoutOperationalUse": false,
		"TestBuildOperationalCapacityExecutionCommitRejectsExpiredOrDriftedPreflight":             false,
		"TestBuildOperationalCapacityExecutionCommitRejectsUnknownFieldsAndAuthorityWidening":    false,
		"TestEvent163OperationalCapacityExecutionCommitContractBindings":                          false,
		"TestEvent163OperationalCapacityExecutionCommitOptionalReceiptStructure":                  false,
	}
	if len(contract.RequiredTests) != len(requiredTests) {
		t.Fatal("Event163 contract required-test coverage is not exact")
	}
	for _, name := range contract.RequiredTests {
		seen, ok := requiredTests[name]
		if !ok || seen {
			t.Fatalf("Event163 contract has unexpected or duplicate required test %s", name)
		}
		requiredTests[name] = true
	}
	for name, seen := range requiredTests {
		if !seen {
			t.Fatalf("Event163 contract missing required test %s", name)
		}
	}
	requiredBoundFiles := map[string]struct{}{
		".github/workflows/pr-event163-operational-capacity-execution-commit-self-hosted-validation.yml": {},
		"config/event163-operational-capacity-execution-commit-policy.json":                              {},
		"internal/retentionplan/operational_capacity_execution_commit.go":                                {},
		"internal/retentionplan/operational_capacity_execution_commit_test.go":                           {},
		"internal/retentionplan/operational_capacity_execution_commit_contract_test.go":                  {},
		"internal/retentionplan/operational_capacity_execution_commit_receipt_test.go":                   {},
		"validation/checkpoints/event163-operational-capacity-execution-commit-v1.json":                  {},
		"config/event162-operational-capacity-execution-preflight-validation-receipt.json":               {},
		"config/event162-operational-capacity-execution-preflight-contract.json":                         {},
		"internal/retentionplan/operational_capacity_execution_preflight.go":                             {},
		"internal/retentionplan/operational_capacity_execution_preflight_test.go":                        {},
	}
	if len(contract.BoundFiles) != len(requiredBoundFiles) {
		t.Fatal("Event163 contract bound-file coverage is not exact")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for requiredPath := range requiredBoundFiles {
		binding, ok := contract.BoundFiles[requiredPath]
		if !ok || requiredPath != filepath.ToSlash(requiredPath) || filepath.IsAbs(requiredPath) || strings.Contains(requiredPath, "..") || !sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("Event163 contract missing or unsafe bound file %s", requiredPath)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(requiredPath)))
		if err != nil {
			t.Fatalf("read Event163 bound file %s: %v", requiredPath, err)
		}
		if actual := gitBlobSHA1(data); actual != binding.GitBlobSHA {
			t.Fatalf("Event163 contract bound blob mismatch for %s", requiredPath)
		}
	}
}
