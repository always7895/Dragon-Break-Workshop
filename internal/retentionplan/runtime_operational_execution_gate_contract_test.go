package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"testing"
)

func TestEvent174RuntimeOperationalExecutionGateImplementationContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event174-runtime-operational-execution-gate-implementation-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event174 execution gate implementation contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                      string   `json:"schema_version"`
		Event                                              int      `json:"event"`
		ParentEvent                                        int      `json:"parent_event"`
		Scope                                              string   `json:"scope"`
		DevelopmentOnly                                    bool     `json:"development_only"`
		PlanningOnly                                       bool     `json:"planning_only"`
		ProductionScopeIncluded                            bool     `json:"production_scope_included"`
		ImplementationOnly                                 bool     `json:"implementation_only"`
		FunctionalRuntimeExecutionCompleted                bool     `json:"functional_runtime_execution_completed"`
		RealExternalAuthorizationEvidenceObtained          bool     `json:"real_external_authorization_evidence_obtained"`
		UnitTestFixturesAreNotRuntimeAuthority              bool     `json:"unit_test_fixtures_are_not_runtime_authority"`
		ValidatedEvent174AllocationReceiptRequired         bool     `json:"validated_event174_allocation_receipt_required"`
		ValidatedEvent173AdmissionReceiptRequired          bool     `json:"validated_event173_admission_implementation_receipt_required"`
		ExactEvent173AdmissionReconstructionRequired       bool     `json:"exact_event173_admission_reconstruction_required"`
		FreshExternalAuthorizationWindowRequired           bool     `json:"fresh_external_authorization_window_required"`
		ExactBoundedCapacityBindingRequired                bool     `json:"exact_bounded_capacity_binding_required"`
		ExclusiveRuntimeOwnershipRequired                  bool     `json:"exclusive_runtime_ownership_required"`
		DeterministicPreflightRequired                     bool     `json:"deterministic_preflight_required"`
		RollbackReadinessRequired                          bool     `json:"rollback_readiness_required"`
		PostWriteVerificationReadinessRequired             bool     `json:"post_write_verification_readiness_required"`
		ReplaySafetyRequired                               bool     `json:"replay_safety_required"`
		SupervisorSafetyInvariantsRequired                 bool     `json:"supervisor_safety_invariants_required"`
		PermitEligibilityLogicValidated                    bool     `json:"runtime_operational_execution_permit_eligibility_logic_validated"`
		DirectRuntimeOperationalExecutionAuthorizedByGate  bool     `json:"direct_runtime_operational_execution_authorized_by_gate"`
		SeparateRuntimeInvokerRequired                     bool     `json:"separate_runtime_invoker_required"`
		RuntimeOperationalExecutionPerformedByGate         bool     `json:"runtime_operational_execution_performed_by_gate"`
		OperationalCapacityConsumedByGate                  bool     `json:"operational_capacity_consumed_by_gate"`
		CapacityUsableForInstallation                      bool     `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                     bool     `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                       bool     `json:"production_capacity_authorized"`
		FilesystemObservationAuthorizedByGate              bool     `json:"filesystem_observation_authorized_by_gate"`
		FilesystemMutationAuthorizedByGate                 bool     `json:"filesystem_mutation_authorized_by_gate"`
		RuntimeActionAuthorizedByGate                      bool     `json:"runtime_action_authorized_by_gate"`
		DeletionAuthorizedByGate                           bool     `json:"deletion_authorized_by_gate"`
		SchemeBRoutingIsolationRequired                    bool     `json:"scheme_b_routing_isolation_required"`
		ReceiptRequiredAfterImplementationValidation       bool     `json:"implementation_validation_receipt_required_after_implementation_validation"`
		ReceiptContainingHeadRequiresIndependentValidation bool     `json:"receipt_containing_head_requires_independent_revalidation"`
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
		t.Fatalf("decode Event174 execution gate implementation contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event174-runtime-operational-execution-gate-implementation-contract.v1" || contract.Event != 174 || contract.ParentEvent != 173 || contract.Scope != "DEVELOPMENT_ONLY_EVENT174_RUNTIME_OPERATIONAL_EXECUTION_GATE_IMPLEMENTATION" || !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ImplementationOnly || contract.FunctionalRuntimeExecutionCompleted || contract.RealExternalAuthorizationEvidenceObtained || !contract.UnitTestFixturesAreNotRuntimeAuthority {
		t.Fatal("unexpected Event174 execution gate implementation contract identity or evidence boundary")
	}
	if !contract.ValidatedEvent174AllocationReceiptRequired || !contract.ValidatedEvent173AdmissionReceiptRequired || !contract.ExactEvent173AdmissionReconstructionRequired || !contract.FreshExternalAuthorizationWindowRequired || !contract.ExactBoundedCapacityBindingRequired || !contract.ExclusiveRuntimeOwnershipRequired || !contract.DeterministicPreflightRequired || !contract.RollbackReadinessRequired || !contract.PostWriteVerificationReadinessRequired || !contract.ReplaySafetyRequired || !contract.SupervisorSafetyInvariantsRequired || !contract.PermitEligibilityLogicValidated || !contract.SeparateRuntimeInvokerRequired {
		t.Fatal("Event174 execution gate implementation contract omits required fail-closed prerequisites")
	}
	if contract.DirectRuntimeOperationalExecutionAuthorizedByGate || contract.RuntimeOperationalExecutionPerformedByGate || contract.OperationalCapacityConsumedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized || contract.FilesystemObservationAuthorizedByGate || contract.FilesystemMutationAuthorizedByGate || contract.RuntimeActionAuthorizedByGate || contract.DeletionAuthorizedByGate {
		t.Fatal("Event174 execution gate implementation contract widens runtime authority")
	}
	if !contract.SchemeBRoutingIsolationRequired || !contract.ReceiptRequiredAfterImplementationValidation || !contract.ReceiptContainingHeadRequiresIndependentValidation {
		t.Fatal("Event174 execution gate implementation routing or receipt governance is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event174 execution gate implementation contract opens safety boundary %s", name)
		}
	}
	publicRelease := contract.PublicReleaseBoundary
	if publicRelease.PublicSnapshotAuthorized || !publicRelease.CleanExportWithoutInheritedGitHistoryRequired || publicRelease.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !publicRelease.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event174 execution gate implementation public-release boundary is incomplete")
	}
	requiredTests := map[string]struct{}{
		"TestEvaluateRuntimeOperationalExecutionGateRecordsOnlyBoundedDevelopmentPermitEligibility":             {},
		"TestEvaluateRuntimeOperationalExecutionGateRejectsExpiredDriftedOrUnsafeEvidence":                     {},
		"TestEvaluateRuntimeOperationalExecutionGateRejectsForgedAdmissionUnknownFieldsAndReplayWidening":       {},
		"TestEvent174RuntimeOperationalExecutionGateImplementationContractBindings":                             {},
		"TestEvent174RuntimeOperationalExecutionGateImplementationOptionalReceiptStructure":                     {},
	}
	if len(contract.RequiredTests) != len(requiredTests) {
		t.Fatal("Event174 execution gate implementation required-test set is not exact")
	}
	for _, name := range contract.RequiredTests {
		if _, ok := requiredTests[name]; !ok {
			t.Fatalf("Event174 execution gate implementation contract contains unexpected required test %s", name)
		}
		delete(requiredTests, name)
	}
	if len(requiredTests) != 0 {
		t.Fatal("Event174 execution gate implementation required-test coverage is incomplete")
	}
	requiredBoundFiles := map[string]struct{}{
		".github/workflows/pr-event174-runtime-operational-execution-gate-implementation-v1-validation.yml":                         {},
		"internal/retentionplan/runtime_operational_execution_gate.go":                                                               {},
		"internal/retentionplan/runtime_operational_execution_gate_test.go":                                                          {},
		"internal/retentionplan/runtime_operational_execution_gate_contract_test.go":                                                 {},
		"internal/retentionplan/runtime_operational_execution_gate_receipt_test.go":                                                  {},
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_admission.go":                          {},
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_admission_test.go":                     {},
		"config/event173-runtime-operational-execution-fresh-runtime-use-authorization-admission-implementation-validation-receipt.json": {},
		"config/event174-runtime-operational-execution-gate-allocation-governance-v1-validation-receipt.json":                       {},
	}
	if len(contract.BoundFiles) != len(requiredBoundFiles) {
		t.Fatal("Event174 execution gate implementation bound-file set is not exact")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative := range requiredBoundFiles {
		binding, ok := contract.BoundFiles[relative]
		if !ok || !sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("Event174 execution gate implementation contract missing or invalid bound file %s", relative)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(relative)))
		if err != nil {
			t.Fatalf("read Event174 execution gate implementation contract-bound file %s: %v", relative, err)
		}
		if actual := gitBlobSHA1(data); actual != binding.GitBlobSHA {
			t.Fatalf("Event174 execution gate implementation contract-bound blob mismatch for %s", relative)
		}
	}
}
