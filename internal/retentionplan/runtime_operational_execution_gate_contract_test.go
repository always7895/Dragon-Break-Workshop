package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"testing"
)

type event174ExecutionGateContract struct {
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
	UnitTestFixturesAreNotRuntimeAuthority             bool     `json:"unit_test_fixtures_are_not_runtime_authority"`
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

func TestEvent174RuntimeOperationalExecutionGateImplementationContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	raw, err := os.ReadFile(filepath.Join(root, "config", "event174-runtime-operational-execution-gate-implementation-contract.json"))
	if err != nil {
		t.Fatal(err)
	}
	var c event174ExecutionGateContract
	if err := json.Unmarshal(raw, &c); err != nil {
		t.Fatal(err)
	}
	if c.SchemaVersion != "modops.event174-runtime-operational-execution-gate-implementation-contract.v1" || c.Event != 174 || c.ParentEvent != 173 || c.Scope != "DEVELOPMENT_ONLY_EVENT174_RUNTIME_OPERATIONAL_EXECUTION_GATE_IMPLEMENTATION" || !c.DevelopmentOnly || !c.PlanningOnly || c.ProductionScopeIncluded || !c.ImplementationOnly || c.FunctionalRuntimeExecutionCompleted || c.RealExternalAuthorizationEvidenceObtained || !c.UnitTestFixturesAreNotRuntimeAuthority {
		t.Fatal("unexpected Event174 execution gate implementation contract identity or evidence boundary")
	}
	if !c.ValidatedEvent174AllocationReceiptRequired || !c.ValidatedEvent173AdmissionReceiptRequired || !c.ExactEvent173AdmissionReconstructionRequired || !c.FreshExternalAuthorizationWindowRequired || !c.ExactBoundedCapacityBindingRequired || !c.ExclusiveRuntimeOwnershipRequired || !c.DeterministicPreflightRequired || !c.RollbackReadinessRequired || !c.PostWriteVerificationReadinessRequired || !c.ReplaySafetyRequired || !c.SupervisorSafetyInvariantsRequired || !c.PermitEligibilityLogicValidated || !c.SeparateRuntimeInvokerRequired || !c.SchemeBRoutingIsolationRequired || !c.ReceiptRequiredAfterImplementationValidation || !c.ReceiptContainingHeadRequiresIndependentValidation {
		t.Fatal("Event174 execution gate implementation contract omits fail-closed prerequisites")
	}
	if c.DirectRuntimeOperationalExecutionAuthorizedByGate || c.RuntimeOperationalExecutionPerformedByGate || c.OperationalCapacityConsumedByGate || c.CapacityUsableForInstallation || c.RuntimeCapacityClaimAuthorized || c.ProductionCapacityAuthorized || c.FilesystemObservationAuthorizedByGate || c.FilesystemMutationAuthorizedByGate || c.RuntimeActionAuthorizedByGate || c.DeletionAuthorizedByGate {
		t.Fatal("Event174 execution gate implementation contract widens runtime authority")
	}
	for name, opened := range c.SafetyBoundary {
		if opened {
			t.Fatalf("safety boundary opened: %s", name)
		}
	}
	p := c.PublicReleaseBoundary
	if p.PublicSnapshotAuthorized || !p.CleanExportWithoutInheritedGitHistoryRequired || p.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !p.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("public-release boundary incomplete")
	}

	tests := map[string]struct{}{
		"TestEvaluateRuntimeOperationalExecutionGateRecordsOnlyBoundedDevelopmentPermitEligibility":       {},
		"TestEvaluateRuntimeOperationalExecutionGateRejectsExpiredDriftedOrUnsafeEvidence":                {},
		"TestEvaluateRuntimeOperationalExecutionGateRejectsForgedAdmissionUnknownFieldsAndReplayWidening": {},
		"TestEvent174RuntimeOperationalExecutionGateImplementationContractBindings":                       {},
		"TestEvent174RuntimeOperationalExecutionGateImplementationOptionalReceiptStructure":               {},
	}
	if len(c.RequiredTests) != len(tests) {
		t.Fatal("required-test set is not exact")
	}
	for _, name := range c.RequiredTests {
		if _, ok := tests[name]; !ok {
			t.Fatalf("unexpected required test %s", name)
		}
		delete(tests, name)
	}
	if len(tests) != 0 {
		t.Fatal("required-test coverage incomplete")
	}

	files := []string{
		".github/workflows/pr-event174-runtime-operational-execution-gate-implementation-v1-validation.yml",
		"internal/retentionplan/runtime_operational_execution_gate.go",
		"internal/retentionplan/runtime_operational_execution_gate_test.go",
		"internal/retentionplan/runtime_operational_execution_gate_contract_test.go",
		"internal/retentionplan/runtime_operational_execution_gate_receipt_test.go",
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_admission.go",
		"internal/retentionplan/runtime_operational_execution_fresh_runtime_use_authorization_admission_test.go",
		"config/event173-runtime-operational-execution-fresh-runtime-use-authorization-admission-implementation-validation-receipt.json",
		"config/event174-runtime-operational-execution-gate-allocation-governance-v1-validation-receipt.json",
	}
	if len(c.BoundFiles) != len(files) {
		t.Fatal("bound-file set is not exact")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for _, relative := range files {
		binding, ok := c.BoundFiles[relative]
		if !ok || !sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("missing or invalid bound file %s", relative)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(relative)))
		if err != nil {
			t.Fatal(err)
		}
		if gitBlobSHA1(data) != binding.GitBlobSHA {
			t.Fatalf("bound blob mismatch for %s", relative)
		}
	}
}
