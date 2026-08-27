package retentionplan

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func TestEvent157OperationalCapacityUseAuthorizationRequestContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event157-operational-capacity-use-authorization-request-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event157 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                    string   `json:"schema_version"`
		Event                                            int      `json:"event"`
		ParentEvent                                      int      `json:"parent_event"`
		DevelopmentOnly                                  bool     `json:"development_only"`
		PlanningOnly                                     bool     `json:"planning_only"`
		ProductionScopeIncluded                          bool     `json:"production_scope_included"`
		ValidatedEvent156ReceiptRequired                 bool     `json:"validated_event156_policy_decision_receipt_required"`
		ExactEvent156ReconstructionRequired              bool     `json:"exact_event156_policy_decision_reconstruction_required"`
		PolicyDecisionFreshnessMustCoverRequest          bool     `json:"policy_decision_freshness_must_cover_request"`
		PolicyDecisionFreshnessExtensionAllowed          bool     `json:"policy_decision_freshness_extension_allowed"`
		FreshExternalAuthorizationRequired               bool     `json:"fresh_external_operational_use_authorization_required"`
		IndependentAuthorizationReviewRequired           bool     `json:"independent_operational_authorization_review_required"`
		SeparateUseGateRequired                          bool     `json:"separate_operational_capacity_use_gate_required"`
		PolicyChangeAppliedByGate                        bool     `json:"policy_change_applied_by_gate"`
		OperationalCapacityUseAuthorizedByGate           bool     `json:"operational_capacity_use_authorized_by_gate"`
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
		IsolatedEvent157DeltaRequired                    bool     `json:"isolated_event157_delta_required"`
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
		t.Fatalf("decode Event157 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event157-operational-capacity-use-authorization-request-contract.v1" || contract.Event != 157 || contract.ParentEvent != 156 {
		t.Fatal("unexpected Event157 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ValidatedEvent156ReceiptRequired || !contract.ExactEvent156ReconstructionRequired || !contract.PolicyDecisionFreshnessMustCoverRequest || contract.PolicyDecisionFreshnessExtensionAllowed || !contract.FreshExternalAuthorizationRequired || !contract.IndependentAuthorizationReviewRequired || !contract.SeparateUseGateRequired {
		t.Fatal("Event157 contract fail-closed prerequisites are incomplete")
	}
	if contract.PolicyChangeAppliedByGate || contract.OperationalCapacityUseAuthorizedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized {
		t.Fatal("Event157 contract widens operational authority")
	}
	if !contract.SchemeBRoutingIsolationRequired || contract.ExactWorkflowAllowlistSize != 12 || contract.DedicatedAutomaticValidatorCount != 1 || contract.ProtectedHistoricalValidatorCount != 7 || contract.ProtectedManualOnlyCompatibilityWorkflowCount != 4 || !contract.RoutingHeadWorkflowTreeEqualityRequired || !contract.ValidationHeadRoutingBaseAncestryRequired || !contract.IsolatedEvent157DeltaRequired || !contract.AutomaticPushProhibited || !contract.AutomaticScheduleProhibited || !contract.ValidationReceiptRequiredOnlyAfterImplementation || !contract.ReceiptHeadIndependentRevalidationRequired {
		t.Fatal("Event157 Scheme-B or receipt contract is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event157 contract opens safety boundary %s", name)
		}
	}
	required := map[string]bool{
		"TestBuildOperationalCapacityUseAuthorizationRequestAcceptsExactDecisionWithoutOperationalAuthority": false,
		"TestBuildOperationalCapacityUseAuthorizationRequestRejectsForgedAdmissionAndStaleWindow":             false,
		"TestBuildOperationalCapacityUseAuthorizationRequestRejectsUnknownOrWidenedAdmission":                false,
		"TestEvent157OperationalCapacityUseAuthorizationRequestContractBindings":                              false,
		"TestEvent157OperationalCapacityUseAuthorizationRequestOptionalReceiptStructure":                      false,
	}
	for _, name := range contract.RequiredTests {
		if _, ok := required[name]; ok {
			required[name] = true
		}
	}
	for name, found := range required {
		if !found {
			t.Fatalf("Event157 contract missing required test %s", name)
		}
	}
	if len(contract.BoundFiles) < 10 {
		t.Fatal("Event157 contract bound-file coverage is incomplete")
	}
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		if filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("unsafe Event157 bound path %q", relative)
		}
		if _, err := os.Stat(filepath.Join(root, filepath.FromSlash(relative))); err != nil {
			t.Fatalf("missing Event157 bound file %s: %v", relative, err)
		}
		out, err := exec.Command("git", "-C", root, "hash-object", "--", relative).Output()
		if err != nil {
			t.Fatalf("hash Event157 bound file %s: %v", relative, err)
		}
		if strings.TrimSpace(string(out)) != binding.GitBlobSHA {
			t.Fatalf("Event157 bound blob mismatch for %s", relative)
		}
	}
}
