package retentionplan

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
)

func TestEvent156OperationalCapacityPolicyDecisionAdmissionContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event156-operational-capacity-policy-decision-admission-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event156 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                      string   `json:"schema_version"`
		Event                                              int      `json:"event"`
		ParentEvent                                        int      `json:"parent_event"`
		DevelopmentOnly                                    bool     `json:"development_only"`
		PlanningOnly                                       bool     `json:"planning_only"`
		ProductionScopeIncluded                            bool     `json:"production_scope_included"`
		ValidatedEvent155RequestReceiptRequired            bool     `json:"validated_event155_request_receipt_required"`
		ExactEvent155RequestReconstructionRequired         bool     `json:"exact_event155_request_reconstruction_required"`
		StrictExternalPolicyDecisionEvidenceRequired       bool     `json:"strict_external_policy_decision_evidence_required"`
		IndependentPolicyDecisionReviewRequired            bool     `json:"independent_policy_decision_review_required"`
		FreshOperationalUseAuthorizationStillRequired      bool     `json:"fresh_operational_use_authorization_still_required"`
		SeparateOperationalCapacityUseGateRequired         bool     `json:"separate_operational_capacity_use_gate_required"`
		SyntheticPolicyDecisionEvidenceAccepted            bool     `json:"synthetic_policy_decision_evidence_accepted"`
		RevokedPolicyDecisionEvidenceAccepted              bool     `json:"revoked_policy_decision_evidence_accepted"`
		PolicyChangeAppliedByGate                          bool     `json:"policy_change_applied_by_gate"`
		OperationalCapacityUseAuthorizedByGate             bool     `json:"operational_capacity_use_authorized_by_gate"`
		CapacityUsableForInstallation                      bool     `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                     bool     `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                       bool     `json:"production_capacity_authorized"`
		SchemeBRoutingIsolationRequired                    bool     `json:"scheme_b_routing_isolation_required"`
		ExactWorkflowAllowlistSize                         int      `json:"exact_workflow_allowlist_size"`
		DedicatedAutomaticValidatorCount                   int      `json:"dedicated_automatic_validator_count"`
		ProtectedHistoricalValidatorCount                  int      `json:"protected_historical_validator_count"`
		ProtectedManualOnlyCompatibilityWorkflowCount      int      `json:"protected_manual_only_compatibility_workflow_count"`
		RoutingHeadWorkflowTreeEqualityRequired            bool     `json:"routing_head_workflow_tree_equality_required"`
		ValidationHeadRoutingBaseAncestryRequired          bool     `json:"validation_head_routing_base_ancestry_required"`
		IsolatedEvent156DeltaRequired                      bool     `json:"isolated_event156_delta_required"`
		AutomaticPushProhibited                            bool     `json:"automatic_push_prohibited"`
		AutomaticScheduleProhibited                        bool     `json:"automatic_schedule_prohibited"`
		ValidationReceiptRequiredOnlyAfterImplementation   bool     `json:"validation_receipt_required_only_after_implementation_validation"`
		ReceiptContainingHeadRequiresIndependentValidation bool     `json:"receipt_containing_head_requires_independent_revalidation"`
		RequiredTests                                      []string `json:"required_tests"`
		BoundFiles                                         map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event156 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event156-operational-capacity-policy-decision-admission-contract.v1" || contract.Event != 156 || contract.ParentEvent != 155 {
		t.Fatal("unexpected Event156 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ValidatedEvent155RequestReceiptRequired || !contract.ExactEvent155RequestReconstructionRequired || !contract.StrictExternalPolicyDecisionEvidenceRequired || !contract.IndependentPolicyDecisionReviewRequired || !contract.FreshOperationalUseAuthorizationStillRequired || !contract.SeparateOperationalCapacityUseGateRequired {
		t.Fatal("Event156 contract fail-closed prerequisites are incomplete")
	}
	if contract.SyntheticPolicyDecisionEvidenceAccepted || contract.RevokedPolicyDecisionEvidenceAccepted || contract.PolicyChangeAppliedByGate || contract.OperationalCapacityUseAuthorizedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized {
		t.Fatal("Event156 contract widens policy or operational authority")
	}
	if !contract.SchemeBRoutingIsolationRequired || contract.ExactWorkflowAllowlistSize != 11 || contract.DedicatedAutomaticValidatorCount != 1 || contract.ProtectedHistoricalValidatorCount != 6 || contract.ProtectedManualOnlyCompatibilityWorkflowCount != 4 || !contract.RoutingHeadWorkflowTreeEqualityRequired || !contract.ValidationHeadRoutingBaseAncestryRequired || !contract.IsolatedEvent156DeltaRequired || !contract.AutomaticPushProhibited || !contract.AutomaticScheduleProhibited || !contract.ValidationReceiptRequiredOnlyAfterImplementation || !contract.ReceiptContainingHeadRequiresIndependentValidation {
		t.Fatal("Event156 Scheme-B or receipt contract is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event156 contract opens safety boundary %s", name)
		}
	}
	requiredTests := map[string]bool{
		"TestAdmitOperationalCapacityPolicyDecisionAcceptsExactReviewedEvidenceWithoutOperationalAuthority": false,
		"TestAdmitOperationalCapacityPolicyDecisionRejectsForgedRequestAndEvidenceReuse":                    false,
		"TestAdmitOperationalCapacityPolicyDecisionRejectsUnknownFieldsFreshnessAndAuthorityWidening":       false,
		"TestEvent156OperationalCapacityPolicyDecisionAdmissionContractBindings":                            false,
		"TestEvent156OperationalCapacityPolicyDecisionAdmissionOptionalReceiptStructure":                    false,
	}
	for _, name := range contract.RequiredTests {
		if _, ok := requiredTests[name]; ok {
			requiredTests[name] = true
		}
	}
	for name, found := range requiredTests {
		if !found {
			t.Fatalf("Event156 contract missing required test %s", name)
		}
	}
	if len(contract.BoundFiles) < 10 {
		t.Fatal("Event156 contract bound-file coverage is incomplete")
	}
	for relative, binding := range contract.BoundFiles {
		full := filepath.Join(root, filepath.FromSlash(relative))
		if _, err := os.Stat(full); err != nil {
			t.Fatalf("missing Event156 bound file %s: %v", relative, err)
		}
		cmd := exec.Command("git", "-C", root, "hash-object", "--", relative)
		out, err := cmd.Output()
		if err != nil {
			t.Fatalf("hash Event156 bound file %s: %v", relative, err)
		}
		actual := string(out)
		if len(actual) > 0 && actual[len(actual)-1] == '\n' {
			actual = actual[:len(actual)-1]
		}
		if len(actual) > 0 && actual[len(actual)-1] == '\r' {
			actual = actual[:len(actual)-1]
		}
		if actual != binding.GitBlobSHA {
			t.Fatalf("Event156 bound blob mismatch for %s", relative)
		}
	}
}
