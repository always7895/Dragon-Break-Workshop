package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

func TestEvent161OperationalCapacityExecutionAuthorizationAdmissionContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event161-operational-capacity-execution-authorization-admission-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event161 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                       string   `json:"schema_version"`
		Event                                               int      `json:"event"`
		ParentEvent                                         int      `json:"parent_event"`
		DevelopmentOnly                                     bool     `json:"development_only"`
		PlanningOnly                                        bool     `json:"planning_only"`
		ProductionScopeIncluded                             bool     `json:"production_scope_included"`
		ValidatedEvent160RequestReceiptRequired             bool     `json:"validated_event160_request_receipt_required"`
		ExactEvent160RequestReconstructionRequired          bool     `json:"exact_event160_request_reconstruction_required"`
		FreshExternalExecutionAuthorizationEvidenceRequired bool     `json:"fresh_external_execution_authorization_evidence_required"`
		IndependentExecutionAuthorizationReviewRequired     bool     `json:"independent_execution_authorization_review_required"`
		ExactBoundedCapacityBindingRequired                 bool     `json:"exact_bounded_capacity_binding_required"`
		MaxEvidenceTTLSeconds                               int64    `json:"max_evidence_ttl_seconds"`
		SeparateOperationalExecutionGateRequired            bool     `json:"separate_operational_execution_gate_required"`
		OperationalCapacityUseAuthorizedByGate              bool     `json:"operational_capacity_use_authorized_by_gate"`
		OperationalCapacityUsePerformedByGate               bool     `json:"operational_capacity_use_performed_by_gate"`
		CapacityUsableForInstallation                       bool     `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                      bool     `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                        bool     `json:"production_capacity_authorized"`
		FilesystemObservationAuthorizedByGate               bool     `json:"filesystem_observation_authorized_by_gate"`
		FilesystemMutationAuthorizedByGate                  bool     `json:"filesystem_mutation_authorized_by_gate"`
		RuntimeActionAuthorizedByGate                       bool     `json:"runtime_action_authorized_by_gate"`
		DeletionAuthorizedByGate                            bool     `json:"deletion_authorized_by_gate"`
		SchemeBRoutingIsolationRequired                     bool     `json:"scheme_b_routing_isolation_required"`
		ExactWorkflowAllowlistSize                          int      `json:"exact_workflow_allowlist_size"`
		DedicatedAutomaticValidatorCount                    int      `json:"dedicated_automatic_validator_count"`
		ProtectedHistoricalValidatorCount                   int      `json:"protected_historical_validator_count"`
		ProtectedManualOnlyCompatibilityWorkflowCount       int      `json:"protected_manual_only_compatibility_workflow_count"`
		RoutingHeadWorkflowTreeEqualityRequired             bool     `json:"routing_head_workflow_tree_equality_required"`
		ValidationHeadRoutingBaseAncestryRequired           bool     `json:"validation_head_routing_base_ancestry_required"`
		IsolatedEvent161DeltaRequired                       bool     `json:"isolated_event161_delta_required"`
		AutomaticPushProhibited                             bool     `json:"automatic_push_prohibited"`
		AutomaticScheduleProhibited                         bool     `json:"automatic_schedule_prohibited"`
		ValidationReceiptRequiredOnlyAfterImplementation    bool     `json:"validation_receipt_required_only_after_implementation_validation"`
		ReceiptHeadIndependentRevalidationRequired          bool     `json:"receipt_containing_head_requires_independent_revalidation"`
		ReceiptCompleteValidationLaneEvidenceRequired       bool     `json:"receipt_complete_validation_lane_evidence_required"`
		ReceiptRoutingBaseAncestryRequired                  bool     `json:"receipt_routing_base_ancestry_required"`
		ReceiptCompleteBoundFileCoverageRequired            bool     `json:"receipt_complete_bound_file_coverage_required"`
		RequiredTests                                       []string `json:"required_tests"`
		BoundFiles                                          map[string]struct {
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
		t.Fatalf("decode Event161 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event161-operational-capacity-execution-authorization-admission-contract.v1" || contract.Event != 161 || contract.ParentEvent != 160 {
		t.Fatal("unexpected Event161 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ValidatedEvent160RequestReceiptRequired || !contract.ExactEvent160RequestReconstructionRequired || !contract.FreshExternalExecutionAuthorizationEvidenceRequired || !contract.IndependentExecutionAuthorizationReviewRequired || !contract.ExactBoundedCapacityBindingRequired || contract.MaxEvidenceTTLSeconds != OperationalCapacityExecutionAuthorizationEvidenceMaxTTLSeconds || !contract.SeparateOperationalExecutionGateRequired {
		t.Fatal("Event161 contract fail-closed prerequisites are incomplete")
	}
	if contract.OperationalCapacityUseAuthorizedByGate || contract.OperationalCapacityUsePerformedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized || contract.FilesystemObservationAuthorizedByGate || contract.FilesystemMutationAuthorizedByGate || contract.RuntimeActionAuthorizedByGate || contract.DeletionAuthorizedByGate {
		t.Fatal("Event161 contract widens operational authority")
	}
	if !contract.SchemeBRoutingIsolationRequired || contract.ExactWorkflowAllowlistSize != 16 || contract.DedicatedAutomaticValidatorCount != 1 || contract.ProtectedHistoricalValidatorCount != 11 || contract.ProtectedManualOnlyCompatibilityWorkflowCount != 4 || !contract.RoutingHeadWorkflowTreeEqualityRequired || !contract.ValidationHeadRoutingBaseAncestryRequired || !contract.IsolatedEvent161DeltaRequired || !contract.AutomaticPushProhibited || !contract.AutomaticScheduleProhibited || !contract.ValidationReceiptRequiredOnlyAfterImplementation || !contract.ReceiptHeadIndependentRevalidationRequired || !contract.ReceiptCompleteValidationLaneEvidenceRequired || !contract.ReceiptRoutingBaseAncestryRequired || !contract.ReceiptCompleteBoundFileCoverageRequired {
		t.Fatal("Event161 Scheme-B or receipt contract is incomplete")
	}
	publicRelease := contract.PublicReleaseBoundary
	if publicRelease.PublicSnapshotAuthorized || !publicRelease.CleanExportWithoutInheritedGitHistoryRequired || publicRelease.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !publicRelease.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event161 contract public-release boundary is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event161 contract opens safety boundary %s", name)
		}
	}
	requiredTests := map[string]bool{
		"TestAdmitOperationalCapacityExecutionAuthorizationRecordsBoundedAuthorizationWithoutOperationalUse":  false,
		"TestAdmitOperationalCapacityExecutionAuthorizationRejectsInvalidExternalEvidence":                    false,
		"TestAdmitOperationalCapacityExecutionAuthorizationRejectsForgedRequestUnknownFieldsAndEvidenceReuse": false,
		"TestEvent161OperationalCapacityExecutionAuthorizationAdmissionContractBindings":                      false,
		"TestEvent161OperationalCapacityExecutionAuthorizationAdmissionOptionalReceiptStructure":              false,
	}
	if len(contract.RequiredTests) != len(requiredTests) {
		t.Fatal("Event161 contract required-test coverage is not exact")
	}
	for _, name := range contract.RequiredTests {
		seen, ok := requiredTests[name]
		if !ok {
			t.Fatalf("Event161 contract contains unexpected required test %s", name)
		}
		if seen {
			t.Fatalf("Event161 contract contains duplicate required test %s", name)
		}
		requiredTests[name] = true
	}
	for name, seen := range requiredTests {
		if !seen {
			t.Fatalf("Event161 contract missing required test %s", name)
		}
	}
	requiredBoundFiles := map[string]struct{}{
		".github/workflows/pr-event161-operational-capacity-execution-authorization-admission-self-hosted-validation.yml": {},
		"config/event161-operational-capacity-execution-authorization-admission-policy.json":                              {},
		"internal/retentionplan/operational_capacity_execution_authorization_admission.go":                                {},
		"internal/retentionplan/operational_capacity_execution_authorization_admission_test.go":                           {},
		"internal/retentionplan/operational_capacity_execution_authorization_admission_contract_test.go":                  {},
		"internal/retentionplan/operational_capacity_execution_authorization_admission_receipt_test.go":                   {},
		"validation/checkpoints/event161-operational-capacity-execution-authorization-admission-v1.json":                  {},
		"config/event160-operational-capacity-execution-authorization-request-validation-receipt.json":                    {},
		"config/event160-operational-capacity-execution-authorization-request-contract.json":                              {},
		"internal/retentionplan/operational_capacity_execution_authorization_request.go":                                  {},
		"internal/retentionplan/operational_capacity_execution_authorization_request_test.go":                             {},
	}
	if len(contract.BoundFiles) != len(requiredBoundFiles) {
		t.Fatal("Event161 contract bound-file coverage is not exact")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for requiredPath := range requiredBoundFiles {
		binding, ok := contract.BoundFiles[requiredPath]
		if !ok {
			t.Fatalf("Event161 contract missing required bound file %s", requiredPath)
		}
		clean := filepath.ToSlash(requiredPath)
		if requiredPath != clean || filepath.IsAbs(requiredPath) || strings.Contains(clean, "..") || !sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("Event161 contract has unsafe bound file %s", requiredPath)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(requiredPath)))
		if err != nil {
			t.Fatalf("read Event161 bound file %s: %v", requiredPath, err)
		}
		if actual := gitBlobSHA1(data); actual != binding.GitBlobSHA {
			t.Fatalf("Event161 contract bound blob mismatch for %s", requiredPath)
		}
	}
}
