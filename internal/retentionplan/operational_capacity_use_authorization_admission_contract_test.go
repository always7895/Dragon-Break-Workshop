package retentionplan

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func TestEvent158OperationalCapacityUseAuthorizationAdmissionContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event158-operational-capacity-use-authorization-admission-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event158 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                    string   `json:"schema_version"`
		Event                                            int      `json:"event"`
		ParentEvent                                      int      `json:"parent_event"`
		DevelopmentOnly                                  bool     `json:"development_only"`
		PlanningOnly                                     bool     `json:"planning_only"`
		ProductionScopeIncluded                          bool     `json:"production_scope_included"`
		ValidatedEvent157ReceiptRequired                 bool     `json:"validated_event157_authorization_request_receipt_required"`
		ExactEvent157RequestReconstructionRequired       bool     `json:"exact_event157_request_reconstruction_required"`
		ExactEvent156ReconstructionRequired              bool     `json:"exact_event156_policy_decision_reconstruction_required"`
		FreshExternalAuthorizationEvidenceRequired       bool     `json:"fresh_external_operational_use_authorization_evidence_required"`
		IndependentAuthorizationReviewRequired           bool     `json:"independent_operational_authorization_review_required"`
		FullRequestedCapacityAuthorizationRequired       bool     `json:"full_requested_capacity_authorization_required"`
		BoundedUseAuthorizationRecordingAllowed          bool     `json:"bounded_operational_capacity_use_authorization_recording_allowed"`
		DirectOperationalCapacityUseAuthorizedByGate     bool     `json:"direct_operational_capacity_use_authorized_by_gate"`
		SeparateUseGateRequired                          bool     `json:"separate_operational_capacity_use_gate_required"`
		CapacityUsableForInstallation                    bool     `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                   bool     `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                     bool     `json:"production_capacity_authorized"`
		SchemeBRoutingIsolationRequired                  bool     `json:"scheme_b_routing_isolation_required"`
		ExactWorkflowAllowlistSize                       int      `json:"exact_workflow_allowlist_size"`
		DedicatedAutomaticValidatorCount                 int      `json:"dedicated_automatic_validator_count"`
		ProtectedHistoricalValidatorCount                int      `json:"protected_historical_validator_count"`
		ProtectedManualOnlyCompatibilityWorkflowCount    int      `json:"protected_manual_only_compatibility_workflow_count"`
		RoutingHeadWorkflowTreeEqualityRequired          bool     `json:"routing_head_workflow_tree_equality_required"`
		ValidationHeadRoutingBaseAncestryRequired        bool     `json:"validation_head_routing_base_ancestry_required"`
		IsolatedEvent158DeltaRequired                    bool     `json:"isolated_event158_delta_required"`
		AutomaticPushProhibited                          bool     `json:"automatic_push_prohibited"`
		AutomaticScheduleProhibited                      bool     `json:"automatic_schedule_prohibited"`
		ValidationReceiptRequiredOnlyAfterImplementation bool     `json:"validation_receipt_required_only_after_implementation_validation"`
		ReceiptHeadIndependentRevalidationRequired       bool     `json:"receipt_containing_head_requires_independent_revalidation"`
		RequiredTests                                    []string `json:"required_tests"`
		BoundFiles                                       map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event158 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event158-operational-capacity-use-authorization-admission-contract.v1" || contract.Event != 158 || contract.ParentEvent != 157 {
		t.Fatal("unexpected Event158 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ValidatedEvent157ReceiptRequired || !contract.ExactEvent157RequestReconstructionRequired || !contract.ExactEvent156ReconstructionRequired || !contract.FreshExternalAuthorizationEvidenceRequired || !contract.IndependentAuthorizationReviewRequired || !contract.FullRequestedCapacityAuthorizationRequired || !contract.BoundedUseAuthorizationRecordingAllowed || !contract.SeparateUseGateRequired {
		t.Fatal("Event158 contract fail-closed prerequisites are incomplete")
	}
	if contract.DirectOperationalCapacityUseAuthorizedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized {
		t.Fatal("Event158 contract widens operational authority")
	}
	if !contract.SchemeBRoutingIsolationRequired || contract.ExactWorkflowAllowlistSize != 13 || contract.DedicatedAutomaticValidatorCount != 1 || contract.ProtectedHistoricalValidatorCount != 8 || contract.ProtectedManualOnlyCompatibilityWorkflowCount != 4 || !contract.RoutingHeadWorkflowTreeEqualityRequired || !contract.ValidationHeadRoutingBaseAncestryRequired || !contract.IsolatedEvent158DeltaRequired || !contract.AutomaticPushProhibited || !contract.AutomaticScheduleProhibited || !contract.ValidationReceiptRequiredOnlyAfterImplementation || !contract.ReceiptHeadIndependentRevalidationRequired {
		t.Fatal("Event158 Scheme-B or receipt contract is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event158 contract opens safety boundary %s", name)
		}
	}
	required := map[string]bool{
		"TestAdmitOperationalCapacityUseAuthorizationRecordsBoundedAuthorizationWithoutOperationalUse":              false,
		"TestAdmitOperationalCapacityUseAuthorizationRejectsSyntheticRevokedPartialExpiredOrNonIndependentEvidence": false,
		"TestAdmitOperationalCapacityUseAuthorizationRejectsForgedRequestUnknownFieldsAndEvidenceReuse":             false,
		"TestEvent158OperationalCapacityUseAuthorizationAdmissionContractBindings":                                  false,
		"TestEvent158OperationalCapacityUseAuthorizationAdmissionOptionalReceiptStructure":                          false,
	}
	for _, name := range contract.RequiredTests {
		if _, ok := required[name]; ok {
			required[name] = true
		}
	}
	for name, found := range required {
		if !found {
			t.Fatalf("Event158 contract missing required test %s", name)
		}
	}
	if len(contract.BoundFiles) < 10 {
		t.Fatal("Event158 contract bound-file coverage is incomplete")
	}
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		if filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("unsafe Event158 bound path %q", relative)
		}
		if _, err := os.Stat(filepath.Join(root, filepath.FromSlash(relative))); err != nil {
			t.Fatalf("missing Event158 bound file %s: %v", relative, err)
		}
		out, err := exec.Command("git", "-C", root, "hash-object", "--", relative).Output()
		if err != nil {
			t.Fatalf("hash Event158 bound file %s: %v", relative, err)
		}
		if strings.TrimSpace(string(out)) != binding.GitBlobSHA {
			t.Fatalf("Event158 bound blob mismatch for %s", relative)
		}
	}
}
