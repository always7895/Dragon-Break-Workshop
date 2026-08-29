package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"testing"
)

func TestEvent173FreshRuntimeUseAuthorizationAdmissionImplementationContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event173-runtime-operational-execution-fresh-runtime-use-authorization-admission-implementation-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event173 admission implementation contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                      string `json:"schema_version"`
		Event                                              int    `json:"event"`
		ParentEvent                                        int    `json:"parent_event"`
		Scope                                              string `json:"scope"`
		DevelopmentOnly                                    bool   `json:"development_only"`
		PlanningOnly                                       bool   `json:"planning_only"`
		ProductionScopeIncluded                            bool   `json:"production_scope_included"`
		ImplementationOnly                                 bool   `json:"implementation_only"`
		FunctionalAuthorizationAdmissionCompleted          bool   `json:"functional_authorization_admission_completed"`
		RealExternalAuthorizationEvidenceObtained          bool   `json:"real_external_runtime_use_authorization_evidence_obtained"`
		UnitTestFixturesAreNotExternalAuthorization        bool   `json:"unit_test_fixtures_are_not_external_authorization"`
		ValidatedEvent173AllocationReceiptRequired         bool   `json:"validated_event173_allocation_receipt_required"`
		ValidatedEvent172RequestReceiptRequired            bool   `json:"validated_event172_request_receipt_required"`
		ExactEvent172RequestReconstructionRequired         bool   `json:"exact_event172_request_reconstruction_required"`
		FreshExternalAuthorizationRequired                 bool   `json:"fresh_external_runtime_use_authorization_evidence_required"`
		IndependentAuthorizationReviewRequired             bool   `json:"independent_runtime_use_authorization_review_required"`
		FullBoundedCapacityAuthorizationRequired           bool   `json:"full_bounded_capacity_authorization_required"`
		SeparateRuntimeOperationalExecutionGateRequired    bool   `json:"separate_runtime_operational_execution_gate_required"`
		DirectRuntimeOperationalExecutionAuthorizedByGate  bool   `json:"direct_runtime_operational_execution_authorized_by_gate"`
		RuntimeOperationalExecutionPerformedByGate         bool   `json:"runtime_operational_execution_performed_by_gate"`
		OperationalCapacityConsumedByGate                  bool   `json:"operational_capacity_consumed_by_gate"`
		CapacityUsableForInstallation                      bool   `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                     bool   `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                       bool   `json:"production_capacity_authorized"`
		FilesystemObservationAuthorizedByGate              bool   `json:"filesystem_observation_authorized_by_gate"`
		FilesystemMutationAuthorizedByGate                 bool   `json:"filesystem_mutation_authorized_by_gate"`
		RuntimeActionAuthorizedByGate                      bool   `json:"runtime_action_authorized_by_gate"`
		DeletionAuthorizedByGate                           bool   `json:"deletion_authorized_by_gate"`
		SchemeBRoutingIsolationRequired                    bool   `json:"scheme_b_routing_isolation_required"`
		ReceiptRequiredAfterImplementationValidation       bool   `json:"implementation_validation_receipt_required_after_implementation_validation"`
		ReceiptContainingHeadRequiresIndependentValidation bool  `json:"receipt_containing_head_requires_independent_revalidation"`
		RequiredTests                                      []string `json:"required_tests"`
		BoundFiles                                         map[string]struct {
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
		t.Fatalf("decode Event173 admission implementation contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event173-runtime-operational-execution-fresh-runtime-use-authorization-admission-implementation-contract.v1" || contract.Event != 173 || contract.ParentEvent != 172 || contract.Scope != "DEVELOPMENT_ONLY_EVENT173_FRESH_RUNTIME_USE_AUTHORIZATION_ADMISSION_IMPLEMENTATION" || !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ImplementationOnly || contract.FunctionalAuthorizationAdmissionCompleted || contract.RealExternalAuthorizationEvidenceObtained || !contract.UnitTestFixturesAreNotExternalAuthorization {
		t.Fatal("unexpected Event173 admission implementation contract identity or evidence boundary")
	}
	if !contract.ValidatedEvent173AllocationReceiptRequired || !contract.ValidatedEvent172RequestReceiptRequired || !contract.ExactEvent172RequestReconstructionRequired || !contract.FreshExternalAuthorizationRequired || !contract.IndependentAuthorizationReviewRequired || !contract.FullBoundedCapacityAuthorizationRequired || !contract.SeparateRuntimeOperationalExecutionGateRequired {
		t.Fatal("Event173 admission implementation contract omits required fail-closed prerequisites")
	}
	if contract.DirectRuntimeOperationalExecutionAuthorizedByGate || contract.RuntimeOperationalExecutionPerformedByGate || contract.OperationalCapacityConsumedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized || contract.FilesystemObservationAuthorizedByGate || contract.FilesystemMutationAuthorizedByGate || contract.RuntimeActionAuthorizedByGate || contract.DeletionAuthorizedByGate {
		t.Fatal("Event173 admission implementation contract widens runtime authority")
	}
	if !contract.SchemeBRoutingIsolationRequired || !contract.ReceiptRequiredAfterImplementationValidation || !contract.ReceiptContainingHeadRequiresIndependentValidation {
		t.Fatal("Event173 admission implementation routing or receipt governance is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event173 admission implementation contract opens safety boundary %s", name)
		}
	}
	publicRelease := contract.PublicReleaseBoundary
	if publicRelease.PublicSnapshotAuthorized || !publicRelease.CleanExportWithoutInheritedGitHistoryRequired || publicRelease.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !publicRelease.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event173 admission implementation public-release boundary is incomplete")
	}
	requiredTests := map[string]struct{}{
		"TestAdmitRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRecordsOnlyBoundedDevelopmentEligibility":                    {},
		"TestAdmitRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRejectsSyntheticRevokedPartialExpiredOrNonIndependentEvidence": {},
		"TestAdmitRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRejectsForgedRequestUnknownFieldsAndEvidenceReuse":           {},
		"TestEvent173FreshRuntimeUseAuthorizationAdmissionImplementationContractBindings":                                             {},
		"TestEvent173FreshRuntimeUseAuthorizationAdmissionImplementationOptionalReceiptStructure":                                    {},
	}
	if len(contract.RequiredTests) != len(requiredTests) {
		t.Fatal("Event173 admission implementation required-test set is not exact")
	}
	for _, name := range contract.RequiredTests {
		if _, ok := requiredTests[name]; !ok {
			t.Fatalf("Event173 admission implementation contract contains unexpected required test %s", name)
		}
		delete(requiredTests, name)
	}
	if len(requiredTests) != 0 {
		t.Fatal("Event173 admission implementation required-test coverage is incomplete")
	}
	requiredBoundFiles := map[string]struct{}{
		".github/workflows/pr-event173-fresh-runtime-use-authorization-admission-implementation-v1-validation.yml":                    {},
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_admission.go":                            {},
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_admission_test.go":                       {},
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_admission_contract_test.go":              {},
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_admission_receipt_test.go":               {},
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_request.go":                              {},
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_request_test.go":                         {},
		"config/event172-runtime-operational-execution-fresh-runtime-use-authorization-request-validation-receipt.json":                {},
		"config/event173-authorization-admission-allocation-governance-v1-validation-receipt.json":                                    {},
	}
	if len(contract.BoundFiles) != len(requiredBoundFiles) {
		t.Fatal("Event173 admission implementation bound-file set is not exact")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative := range requiredBoundFiles {
		binding, ok := contract.BoundFiles[relative]
		if !ok || !sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("Event173 admission implementation contract missing or invalid bound file %s", relative)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(relative)))
		if err != nil {
			t.Fatalf("read Event173 admission implementation contract-bound file %s: %v", relative, err)
		}
		if actual := gitBlobSHA1(data); actual != binding.GitBlobSHA {
			t.Fatalf("Event173 admission implementation contract-bound blob mismatch for %s", relative)
		}
	}
}
