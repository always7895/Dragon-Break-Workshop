package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"testing"
)

func TestEvent166RuntimeUsePreflightContract(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event166-operational-capacity-runtime-use-preflight-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event166 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                      string `json:"schema_version"`
		Event                                              int    `json:"event"`
		ParentEvent                                        int    `json:"parent_event"`
		DevelopmentOnly                                    bool   `json:"development_only"`
		PlanningOnly                                       bool   `json:"planning_only"`
		ProductionScopeIncluded                            bool   `json:"production_scope_included"`
		ValidatedEvent165ReceiptRequired                   bool   `json:"validated_event165_runtime_use_authorization_admission_receipt_required"`
		ExactEvent165AdmissionReconstructionRequired       bool   `json:"exact_event165_admission_reconstruction_required"`
		AuthorizationWindowOpenAtPreflightRequired         bool   `json:"authorization_window_open_at_preflight_required"`
		ExactBoundedCapacityBindingRequired                bool   `json:"exact_bounded_capacity_binding_required"`
		RuntimeUsePreconditionsDevelopmentEvidenceOnly     bool   `json:"runtime_use_preconditions_development_evidence_only"`
		SeparateRuntimeOperationalUseCommitGateRequired    bool   `json:"separate_runtime_operational_use_commit_gate_required"`
		RuntimeOperationalUseAuthorizedByGate              bool   `json:"runtime_operational_use_authorized_by_gate"`
		RuntimeOperationalUsePerformedByGate               bool   `json:"runtime_operational_use_performed_by_gate"`
		CapacityUsableForInstallation                      bool   `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                     bool   `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                       bool   `json:"production_capacity_authorized"`
		FilesystemObservationAuthorizedByGate              bool   `json:"filesystem_observation_authorized_by_gate"`
		FilesystemMutationAuthorizedByGate                 bool   `json:"filesystem_mutation_authorized_by_gate"`
		RuntimeActionAuthorizedByGate                      bool   `json:"runtime_action_authorized_by_gate"`
		DeletionAuthorizedByGate                           bool   `json:"deletion_authorized_by_gate"`
		SchemeBRoutingIsolationRequired                    bool   `json:"scheme_b_routing_isolation_required"`
		ExactWorkflowAllowlistSize                         int    `json:"exact_workflow_allowlist_size"`
		DedicatedAutomaticValidatorCount                  int    `json:"dedicated_automatic_validator_count"`
		ProtectedHistoricalValidatorCount                 int    `json:"protected_historical_validator_count"`
		ProtectedManualOnlyCompatibilityWorkflowCount     int    `json:"protected_manual_only_compatibility_workflow_count"`
		RoutingHeadWorkflowTreeEqualityRequired            bool   `json:"routing_head_workflow_tree_equality_required"`
		ValidationReceiptPath                              string `json:"validation_receipt_path"`
		ValidationReceiptRequiredOnlyAfterImplementation   bool   `json:"validation_receipt_required_only_after_implementation_validation"`
		BoundFiles map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
		PublicReleaseBoundary struct {
			PublicSnapshotAuthorized                              bool   `json:"public_snapshot_authorized"`
			CleanExportWithoutInheritedGitHistoryRequired         bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
			RequiredPrivacyCheck                                  string `json:"required_privacy_check"`
			PrivacyOrSecretFindingFailsClosed                     bool   `json:"privacy_or_secret_finding_fails_closed"`
		} `json:"public_release_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event166 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event166-operational-capacity-runtime-use-preflight-contract.v1" || contract.Event != 166 || contract.ParentEvent != 165 {
		t.Fatal("unexpected Event166 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ValidatedEvent165ReceiptRequired || !contract.ExactEvent165AdmissionReconstructionRequired || !contract.AuthorizationWindowOpenAtPreflightRequired || !contract.ExactBoundedCapacityBindingRequired || !contract.RuntimeUsePreconditionsDevelopmentEvidenceOnly || !contract.SeparateRuntimeOperationalUseCommitGateRequired {
		t.Fatal("Event166 contract omits required fail-closed preflight semantics")
	}
	if contract.RuntimeOperationalUseAuthorizedByGate || contract.RuntimeOperationalUsePerformedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized || contract.FilesystemObservationAuthorizedByGate || contract.FilesystemMutationAuthorizedByGate || contract.RuntimeActionAuthorizedByGate || contract.DeletionAuthorizedByGate {
		t.Fatal("Event166 contract widens operational authority")
	}
	if !contract.SchemeBRoutingIsolationRequired || contract.ExactWorkflowAllowlistSize != 21 || contract.DedicatedAutomaticValidatorCount != 1 || contract.ProtectedHistoricalValidatorCount != 16 || contract.ProtectedManualOnlyCompatibilityWorkflowCount != 4 || !contract.RoutingHeadWorkflowTreeEqualityRequired {
		t.Fatal("Event166 Scheme-B governance mismatch")
	}
	if contract.ValidationReceiptPath != "config/event166-operational-capacity-runtime-use-preflight-validation-receipt.json" || !contract.ValidationReceiptRequiredOnlyAfterImplementation {
		t.Fatal("Event166 receipt protocol mismatch")
	}
	if contract.PublicReleaseBoundary.PublicSnapshotAuthorized || !contract.PublicReleaseBoundary.CleanExportWithoutInheritedGitHistoryRequired || contract.PublicReleaseBoundary.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !contract.PublicReleaseBoundary.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event166 public-release privacy boundary mismatch")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event166 safety boundary opened: %s", name)
		}
	}
	if len(contract.BoundFiles) < 9 {
		t.Fatal("Event166 contract bound-file coverage is incomplete")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative, binding := range contract.BoundFiles {
		if !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) {
			t.Fatalf("invalid Event166 bound-file identity: %s", relative)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(relative)))
		if err != nil {
			t.Fatalf("read Event166 bound file %s: %v", relative, err)
		}
		if actual := gitBlobSHA1(data); actual != binding.GitBlobSHA {
			t.Fatalf("Event166 bound blob mismatch for %s", relative)
		}
	}
}
