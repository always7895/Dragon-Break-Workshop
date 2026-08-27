package retentionplan

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func TestEvent160OperationalCapacityExecutionAuthorizationRequestContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event160-operational-capacity-execution-authorization-request-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event160 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                    string   `json:"schema_version"`
		Event                                            int      `json:"event"`
		ParentEvent                                      int      `json:"parent_event"`
		DevelopmentOnly                                  bool     `json:"development_only"`
		PlanningOnly                                     bool     `json:"planning_only"`
		ProductionScopeIncluded                          bool     `json:"production_scope_included"`
		ValidatedEvent159PlanReceiptRequired             bool     `json:"validated_event159_plan_receipt_required"`
		ExactEvent159PlanReconstructionRequired          bool     `json:"exact_event159_plan_reconstruction_required"`
		PlanFreshnessAtRequestTimeRequired               bool     `json:"plan_freshness_at_request_time_required"`
		ExactBoundedCapacityBindingRequired              bool     `json:"exact_bounded_capacity_binding_required"`
		MaxRequestTTLSeconds                             int64    `json:"max_request_ttl_seconds"`
		FreshExternalExecutionAuthorizationRequired      bool     `json:"fresh_external_execution_authorization_required"`
		IndependentExecutionAuthorizationReviewRequired  bool     `json:"independent_execution_authorization_review_required"`
		SeparateExecutionAuthorizationAdmissionRequired  bool     `json:"separate_execution_authorization_admission_gate_required"`
		SeparateOperationalExecutionGateRequired         bool     `json:"separate_operational_execution_gate_required"`
		OperationalCapacityUseAuthorizedByGate           bool     `json:"operational_capacity_use_authorized_by_gate"`
		OperationalCapacityUsePerformedByGate            bool     `json:"operational_capacity_use_performed_by_gate"`
		CapacityUsableForInstallation                    bool     `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                   bool     `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                     bool     `json:"production_capacity_authorized"`
		FilesystemObservationAuthorizedByGate            bool     `json:"filesystem_observation_authorized_by_gate"`
		FilesystemMutationAuthorizedByGate               bool     `json:"filesystem_mutation_authorized_by_gate"`
		RuntimeActionAuthorizedByGate                    bool     `json:"runtime_action_authorized_by_gate"`
		DeletionAuthorizedByGate                         bool     `json:"deletion_authorized_by_gate"`
		SchemeBRoutingIsolationRequired                  bool     `json:"scheme_b_routing_isolation_required"`
		ExactWorkflowAllowlistSize                       int      `json:"exact_workflow_allowlist_size"`
		DedicatedAutomaticValidatorCount                 int      `json:"dedicated_automatic_validator_count"`
		ProtectedHistoricalValidatorCount                int      `json:"protected_historical_validator_count"`
		ProtectedManualOnlyCompatibilityWorkflowCount    int      `json:"protected_manual_only_compatibility_workflow_count"`
		RoutingHeadWorkflowTreeEqualityRequired          bool     `json:"routing_head_workflow_tree_equality_required"`
		ValidationHeadRoutingBaseAncestryRequired        bool     `json:"validation_head_routing_base_ancestry_required"`
		IsolatedEvent160DeltaRequired                    bool     `json:"isolated_event160_delta_required"`
		AutomaticPushProhibited                          bool     `json:"automatic_push_prohibited"`
		AutomaticScheduleProhibited                      bool     `json:"automatic_schedule_prohibited"`
		ValidationReceiptRequiredOnlyAfterImplementation bool     `json:"validation_receipt_required_only_after_implementation_validation"`
		ReceiptHeadIndependentRevalidationRequired       bool     `json:"receipt_containing_head_requires_independent_revalidation"`
		ReceiptCompleteValidationLaneEvidenceRequired    bool     `json:"receipt_complete_validation_lane_evidence_required"`
		ReceiptRoutingBaseAncestryRequired               bool     `json:"receipt_routing_base_ancestry_required"`
		ReceiptCompleteBoundFileCoverageRequired         bool     `json:"receipt_complete_bound_file_coverage_required"`
		RequiredTests                                    []string `json:"required_tests"`
		BoundFiles                                       map[string]struct {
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
		t.Fatalf("decode Event160 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event160-operational-capacity-execution-authorization-request-contract.v1" || contract.Event != 160 || contract.ParentEvent != 159 {
		t.Fatal("unexpected Event160 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ValidatedEvent159PlanReceiptRequired || !contract.ExactEvent159PlanReconstructionRequired || !contract.PlanFreshnessAtRequestTimeRequired || !contract.ExactBoundedCapacityBindingRequired || contract.MaxRequestTTLSeconds != OperationalCapacityExecutionAuthorizationRequestMaxTTLSeconds || !contract.FreshExternalExecutionAuthorizationRequired || !contract.IndependentExecutionAuthorizationReviewRequired || !contract.SeparateExecutionAuthorizationAdmissionRequired || !contract.SeparateOperationalExecutionGateRequired {
		t.Fatal("Event160 contract fail-closed prerequisites are incomplete")
	}
	if contract.OperationalCapacityUseAuthorizedByGate || contract.OperationalCapacityUsePerformedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized || contract.FilesystemObservationAuthorizedByGate || contract.FilesystemMutationAuthorizedByGate || contract.RuntimeActionAuthorizedByGate || contract.DeletionAuthorizedByGate {
		t.Fatal("Event160 contract widens operational authority")
	}
	if !contract.SchemeBRoutingIsolationRequired || contract.ExactWorkflowAllowlistSize != 15 || contract.DedicatedAutomaticValidatorCount != 1 || contract.ProtectedHistoricalValidatorCount != 10 || contract.ProtectedManualOnlyCompatibilityWorkflowCount != 4 || !contract.RoutingHeadWorkflowTreeEqualityRequired || !contract.ValidationHeadRoutingBaseAncestryRequired || !contract.IsolatedEvent160DeltaRequired || !contract.AutomaticPushProhibited || !contract.AutomaticScheduleProhibited || !contract.ValidationReceiptRequiredOnlyAfterImplementation || !contract.ReceiptHeadIndependentRevalidationRequired || !contract.ReceiptCompleteValidationLaneEvidenceRequired || !contract.ReceiptRoutingBaseAncestryRequired || !contract.ReceiptCompleteBoundFileCoverageRequired {
		t.Fatal("Event160 Scheme-B or receipt contract is incomplete")
	}
	publicRelease := contract.PublicReleaseBoundary
	if publicRelease.PublicSnapshotAuthorized || !publicRelease.CleanExportWithoutInheritedGitHistoryRequired || publicRelease.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !publicRelease.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event160 contract public-release boundary is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event160 contract opens safety boundary %s", name)
		}
	}
	required := map[string]bool{
		"TestBuildOperationalCapacityExecutionAuthorizationRequestRecordsFreshExecutionNeutralRequest":  false,
		"TestBuildOperationalCapacityExecutionAuthorizationRequestRejectsExpiredOrForgedPlan":           false,
		"TestBuildOperationalCapacityExecutionAuthorizationRequestRejectsUnknownFieldsAndInvalidWindow": false,
		"TestEvent160OperationalCapacityExecutionAuthorizationRequestContractBindings":                  false,
		"TestEvent160OperationalCapacityExecutionAuthorizationRequestOptionalReceiptStructure":          false,
	}
	if len(contract.RequiredTests) != len(required) {
		t.Fatal("Event160 contract required-test coverage is not exact")
	}
	for _, name := range contract.RequiredTests {
		found, ok := required[name]
		if !ok {
			t.Fatalf("Event160 contract contains unexpected required test %s", name)
		}
		if found {
			t.Fatalf("Event160 contract contains duplicate required test %s", name)
		}
		required[name] = true
	}
	for name, found := range required {
		if !found {
			t.Fatalf("Event160 contract missing required test %s", name)
		}
	}
	requiredBoundFiles := map[string]struct{}{
		".github/workflows/pr-event160-operational-capacity-execution-authorization-request-self-hosted-validation.yml": {},
		"config/event160-operational-capacity-execution-authorization-request-policy.json":                              {},
		"internal/retentionplan/operational_capacity_execution_authorization_request.go":                                {},
		"internal/retentionplan/operational_capacity_execution_authorization_request_test.go":                           {},
		"internal/retentionplan/operational_capacity_execution_authorization_request_contract_test.go":                  {},
		"internal/retentionplan/operational_capacity_execution_authorization_request_receipt_test.go":                   {},
		"validation/checkpoints/event160-operational-capacity-execution-authorization-request-v1.json":                  {},
		"config/event159-operational-capacity-use-plan-validation-receipt.json":                                         {},
		"config/event159-operational-capacity-use-plan-contract.json":                                                   {},
		"internal/retentionplan/operational_capacity_use_plan.go":                                                       {},
		"internal/retentionplan/operational_capacity_use_plan_test.go":                                                  {},
	}
	if len(contract.BoundFiles) != len(requiredBoundFiles) {
		t.Fatal("Event160 contract bound-file coverage is not exact")
	}
	for requiredPath := range requiredBoundFiles {
		if _, ok := contract.BoundFiles[requiredPath]; !ok {
			t.Fatalf("Event160 contract missing required bound file %s", requiredPath)
		}
	}
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		if relative == "" || relative != clean || len(binding.GitBlobSHA) != 40 || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("unsafe Event160 bound path %q", relative)
		}
		if _, err := os.Stat(filepath.Join(root, filepath.FromSlash(relative))); err != nil {
			t.Fatalf("missing Event160 bound file %s: %v", relative, err)
		}
		out, err := exec.Command("git", "-C", root, "hash-object", "--", relative).Output()
		if err != nil {
			t.Fatalf("hash Event160 bound file %s: %v", relative, err)
		}
		if strings.TrimSpace(string(out)) != binding.GitBlobSHA {
			t.Fatalf("Event160 bound blob mismatch for %s", relative)
		}
	}
}
