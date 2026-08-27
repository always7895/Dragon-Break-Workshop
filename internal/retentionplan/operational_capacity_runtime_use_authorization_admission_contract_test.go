package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"testing"
)

func TestEvent165OperationalCapacityRuntimeUseAuthorizationAdmissionContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event165-operational-capacity-runtime-use-authorization-admission-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event165 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                        string   `json:"schema_version"`
		Event                                                int      `json:"event"`
		ParentEvent                                          int      `json:"parent_event"`
		DevelopmentOnly                                      bool     `json:"development_only"`
		PlanningOnly                                         bool     `json:"planning_only"`
		ProductionScopeIncluded                              bool     `json:"production_scope_included"`
		ValidatedEvent164ReceiptRequired                     bool     `json:"validated_event164_runtime_use_authorization_request_receipt_required"`
		ExactEvent164RequestReconstructionRequired           bool     `json:"exact_event164_request_reconstruction_required"`
		StrictExternalEvidenceAdmissionRequired              bool     `json:"strict_external_runtime_use_authorization_evidence_admission_required"`
		FreshExternalEvidenceRequired                        bool     `json:"fresh_external_runtime_use_authorization_evidence_required"`
		IndependentReviewRequired                            bool     `json:"independent_runtime_use_authorization_review_required"`
		FullBoundedCapacityAuthorizationRequired             bool     `json:"full_bounded_capacity_authorization_required"`
		SeparateRuntimeOperationalUseGateRequired            bool     `json:"separate_runtime_operational_use_gate_required"`
		DirectRuntimeOperationalUseAuthorizedByGate          bool     `json:"direct_runtime_operational_use_authorized_by_gate"`
		OperationalCapacityUsePerformedByGate                bool     `json:"operational_capacity_use_performed_by_gate"`
		CapacityUsableForInstallation                        bool     `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                       bool     `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                         bool     `json:"production_capacity_authorized"`
		FilesystemObservationAuthorizedByGate                bool     `json:"filesystem_observation_authorized_by_gate"`
		FilesystemMutationAuthorizedByGate                   bool     `json:"filesystem_mutation_authorized_by_gate"`
		RuntimeActionAuthorizedByGate                        bool     `json:"runtime_action_authorized_by_gate"`
		DeletionAuthorizedByGate                             bool     `json:"deletion_authorized_by_gate"`
		SchemeBRoutingIsolationRequired                      bool     `json:"scheme_b_routing_isolation_required"`
		ExactWorkflowAllowlistSize                           int      `json:"exact_workflow_allowlist_size"`
		DedicatedAutomaticValidatorCount                     int      `json:"dedicated_automatic_validator_count"`
		ProtectedHistoricalValidatorCount                    int      `json:"protected_historical_validator_count"`
		ProtectedManualOnlyCompatibilityWorkflowCount        int      `json:"protected_manual_only_compatibility_workflow_count"`
		RoutingHeadWorkflowTreeEqualityRequired              bool     `json:"routing_head_workflow_tree_equality_required"`
		ValidationReceiptRequiredOnlyAfterImplementation     bool     `json:"validation_receipt_required_only_after_implementation_validation"`
		ReceiptContainingHeadRequiresIndependentRevalidation bool     `json:"receipt_containing_head_requires_independent_revalidation"`
		RequiredTests                                        []string `json:"required_tests"`
		BoundFiles                                           map[string]struct {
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
		t.Fatalf("decode Event165 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event165-operational-capacity-runtime-use-authorization-admission-contract.v1" || contract.Event != 165 || contract.ParentEvent != 164 || !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded {
		t.Fatal("unexpected Event165 contract identity or development boundary")
	}
	if !contract.ValidatedEvent164ReceiptRequired || !contract.ExactEvent164RequestReconstructionRequired || !contract.StrictExternalEvidenceAdmissionRequired || !contract.FreshExternalEvidenceRequired || !contract.IndependentReviewRequired || !contract.FullBoundedCapacityAuthorizationRequired || !contract.SeparateRuntimeOperationalUseGateRequired {
		t.Fatal("Event165 contract omits required evidence prerequisites")
	}
	if contract.DirectRuntimeOperationalUseAuthorizedByGate || contract.OperationalCapacityUsePerformedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized || contract.FilesystemObservationAuthorizedByGate || contract.FilesystemMutationAuthorizedByGate || contract.RuntimeActionAuthorizedByGate || contract.DeletionAuthorizedByGate {
		t.Fatal("Event165 contract widens operational authority")
	}
	if !contract.SchemeBRoutingIsolationRequired || contract.ExactWorkflowAllowlistSize != 20 || contract.DedicatedAutomaticValidatorCount != 1 || contract.ProtectedHistoricalValidatorCount != 15 || contract.ProtectedManualOnlyCompatibilityWorkflowCount != 4 || !contract.RoutingHeadWorkflowTreeEqualityRequired || !contract.ValidationReceiptRequiredOnlyAfterImplementation || !contract.ReceiptContainingHeadRequiresIndependentRevalidation {
		t.Fatal("Event165 contract routing or receipt governance is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event165 contract opens safety boundary %s", name)
		}
	}
	publicRelease := contract.PublicReleaseBoundary
	if publicRelease.PublicSnapshotAuthorized || !publicRelease.CleanExportWithoutInheritedGitHistoryRequired || publicRelease.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !publicRelease.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event165 contract public-release boundary is incomplete")
	}
	requiredTests := map[string]struct{}{
		"TestAdmitOperationalCapacityRuntimeUseAuthorizationRecordsBoundedAuthorizationWithoutOperationalUse":              {},
		"TestAdmitOperationalCapacityRuntimeUseAuthorizationRejectsSyntheticRevokedPartialExpiredOrNonIndependentEvidence": {},
		"TestAdmitOperationalCapacityRuntimeUseAuthorizationRejectsForgedRequestUnknownFieldsAndEvidenceReuse":             {},
		"TestEvent165OperationalCapacityRuntimeUseAuthorizationAdmissionContractBindings":                                  {},
		"TestEvent165OperationalCapacityRuntimeUseAuthorizationAdmissionOptionalReceiptStructure":                          {},
	}
	if len(contract.RequiredTests) != len(requiredTests) {
		t.Fatal("Event165 contract required-test set is not exact")
	}
	for _, name := range contract.RequiredTests {
		if _, ok := requiredTests[name]; !ok {
			t.Fatalf("Event165 contract contains unexpected required test %s", name)
		}
		delete(requiredTests, name)
	}
	if len(requiredTests) != 0 {
		t.Fatal("Event165 contract required-test coverage is incomplete")
	}
	requiredBoundFiles := map[string]struct{}{
		".github/workflows/pr-event165-operational-capacity-runtime-use-authorization-admission-self-hosted-validation.yml": {},
		"config/event165-operational-capacity-runtime-use-authorization-admission-policy.json":                              {},
		"internal/retentionplan/operational_capacity_runtime_use_authorization_admission.go":                                {},
		"internal/retentionplan/operational_capacity_runtime_use_authorization_admission_test.go":                           {},
		"internal/retentionplan/operational_capacity_runtime_use_authorization_admission_contract_test.go":                  {},
		"internal/retentionplan/operational_capacity_runtime_use_authorization_admission_receipt_test.go":                   {},
		"validation/checkpoints/event165-operational-capacity-runtime-use-authorization-admission-v1.json":                  {},
		"config/event164-operational-capacity-runtime-use-authorization-request-validation-receipt.json":                    {},
		"config/event164-operational-capacity-runtime-use-authorization-request-contract.json":                              {},
		"internal/retentionplan/operational_capacity_runtime_use_authorization_request.go":                                  {},
		"internal/retentionplan/operational_capacity_runtime_use_authorization_request_test.go":                             {},
	}
	if len(contract.BoundFiles) != len(requiredBoundFiles) {
		t.Fatal("Event165 contract bound-file set is not exact")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative := range requiredBoundFiles {
		binding, ok := contract.BoundFiles[relative]
		if !ok || !sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("Event165 contract missing or invalid bound file %s", relative)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(relative)))
		if err != nil {
			t.Fatalf("read Event165 contract-bound file %s: %v", relative, err)
		}
		if actual := gitBlobSHA1(data); actual != binding.GitBlobSHA {
			t.Fatalf("Event165 contract-bound blob mismatch for %s", relative)
		}
	}
}
