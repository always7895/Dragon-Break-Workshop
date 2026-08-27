package retentionplan

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func TestEvent159OperationalCapacityUsePlanContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event159-operational-capacity-use-plan-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event159 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                      string   `json:"schema_version"`
		Event                                              int      `json:"event"`
		ParentEvent                                        int      `json:"parent_event"`
		DevelopmentOnly                                    bool     `json:"development_only"`
		PlanningOnly                                       bool     `json:"planning_only"`
		ProductionScopeIncluded                            bool     `json:"production_scope_included"`
		ValidatedEvent158ReceiptRequired                   bool     `json:"validated_event158_authorization_admission_receipt_required"`
		ExactEvent158AdmissionReconstructionRequired       bool     `json:"exact_event158_authorization_admission_reconstruction_required"`
		AuthorizationFreshnessAtPlanTimeRequired           bool     `json:"authorization_freshness_at_plan_time_required"`
		ExactBoundedCapacityBindingRequired                bool     `json:"exact_bounded_capacity_binding_required"`
		ExecutionNeutralPlanOnly                           bool     `json:"execution_neutral_plan_only"`
		SeparateOperationalExecutionGateRequired           bool     `json:"separate_operational_execution_gate_required"`
		OperationalCapacityUsePerformedByGate              bool     `json:"operational_capacity_use_performed_by_gate"`
		CapacityUsableForInstallation                      bool     `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                     bool     `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                       bool     `json:"production_capacity_authorized"`
		FilesystemObservationAuthorizedByGate              bool     `json:"filesystem_observation_authorized_by_gate"`
		FilesystemMutationAuthorizedByGate                 bool     `json:"filesystem_mutation_authorized_by_gate"`
		RuntimeActionAuthorizedByGate                      bool     `json:"runtime_action_authorized_by_gate"`
		SchemeBRoutingIsolationRequired                    bool     `json:"scheme_b_routing_isolation_required"`
		ExactWorkflowAllowlistSize                         int      `json:"exact_workflow_allowlist_size"`
		DedicatedAutomaticValidatorCount                   int      `json:"dedicated_automatic_validator_count"`
		ProtectedHistoricalValidatorCount                  int      `json:"protected_historical_validator_count"`
		ProtectedManualOnlyCompatibilityWorkflowCount      int      `json:"protected_manual_only_compatibility_workflow_count"`
		RoutingHeadWorkflowTreeEqualityRequired            bool     `json:"routing_head_workflow_tree_equality_required"`
		ValidationHeadRoutingBaseAncestryRequired          bool     `json:"validation_head_routing_base_ancestry_required"`
		IsolatedEvent159DeltaRequired                      bool     `json:"isolated_event159_delta_required"`
		AutomaticPushProhibited                            bool     `json:"automatic_push_prohibited"`
		AutomaticScheduleProhibited                        bool     `json:"automatic_schedule_prohibited"`
		ValidationReceiptRequiredOnlyAfterImplementation   bool     `json:"validation_receipt_required_only_after_implementation_validation"`
		ReceiptHeadIndependentRevalidationRequired         bool     `json:"receipt_containing_head_requires_independent_revalidation"`
		RequiredTests                                      []string `json:"required_tests"`
		BoundFiles                                         map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event159 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event159-operational-capacity-use-plan-contract.v1" || contract.Event != 159 || contract.ParentEvent != 158 {
		t.Fatal("unexpected Event159 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ValidatedEvent158ReceiptRequired || !contract.ExactEvent158AdmissionReconstructionRequired || !contract.AuthorizationFreshnessAtPlanTimeRequired || !contract.ExactBoundedCapacityBindingRequired || !contract.ExecutionNeutralPlanOnly || !contract.SeparateOperationalExecutionGateRequired {
		t.Fatal("Event159 contract fail-closed prerequisites are incomplete")
	}
	if contract.OperationalCapacityUsePerformedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized || contract.FilesystemObservationAuthorizedByGate || contract.FilesystemMutationAuthorizedByGate || contract.RuntimeActionAuthorizedByGate {
		t.Fatal("Event159 contract widens operational authority")
	}
	if !contract.SchemeBRoutingIsolationRequired || contract.ExactWorkflowAllowlistSize != 14 || contract.DedicatedAutomaticValidatorCount != 1 || contract.ProtectedHistoricalValidatorCount != 9 || contract.ProtectedManualOnlyCompatibilityWorkflowCount != 4 || !contract.RoutingHeadWorkflowTreeEqualityRequired || !contract.ValidationHeadRoutingBaseAncestryRequired || !contract.IsolatedEvent159DeltaRequired || !contract.AutomaticPushProhibited || !contract.AutomaticScheduleProhibited || !contract.ValidationReceiptRequiredOnlyAfterImplementation || !contract.ReceiptHeadIndependentRevalidationRequired {
		t.Fatal("Event159 Scheme-B or receipt contract is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event159 contract opens safety boundary %s", name)
		}
	}
	required := map[string]bool{
		"TestBuildOperationalCapacityUsePlanRecordsExecutionNeutralBoundedPlan":                  false,
		"TestBuildOperationalCapacityUsePlanRejectsExpiredOrForgedAdmission":                    false,
		"TestBuildOperationalCapacityUsePlanRejectsUnknownFieldsAndEvidenceSubstitution":        false,
		"TestEvent159OperationalCapacityUsePlanContractBindings":                                false,
		"TestEvent159OperationalCapacityUsePlanOptionalReceiptStructure":                        false,
	}
	for _, name := range contract.RequiredTests {
		if _, ok := required[name]; ok {
			required[name] = true
		}
	}
	for name, found := range required {
		if !found {
			t.Fatalf("Event159 contract missing required test %s", name)
		}
	}
	if len(contract.BoundFiles) < 10 {
		t.Fatal("Event159 contract bound-file coverage is incomplete")
	}
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		if filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("unsafe Event159 bound path %q", relative)
		}
		if _, err := os.Stat(filepath.Join(root, filepath.FromSlash(relative))); err != nil {
			t.Fatalf("missing Event159 bound file %s: %v", relative, err)
		}
		out, err := exec.Command("git", "-C", root, "hash-object", "--", relative).Output()
		if err != nil {
			t.Fatalf("hash Event159 bound file %s: %v", relative, err)
		}
		if strings.TrimSpace(string(out)) != binding.GitBlobSHA {
			t.Fatalf("Event159 bound blob mismatch for %s", relative)
		}
	}
}
