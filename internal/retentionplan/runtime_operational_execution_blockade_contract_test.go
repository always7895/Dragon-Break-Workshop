package retentionplan

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

func TestEvent168RuntimeOperationalExecutionBlockadeContract(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event168-runtime-operational-execution-blockade-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event168 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                   string   `json:"schema_version"`
		Event                                           int      `json:"event"`
		ParentEvent                                     int      `json:"parent_event"`
		DevelopmentOnly                                 bool     `json:"development_only"`
		PlanningOnly                                    bool     `json:"planning_only"`
		ProductionScopeIncluded                         bool     `json:"production_scope_included"`
		ValidatedEvent167ReceiptRequired                bool     `json:"validated_event167_runtime_use_commit_receipt_required"`
		ExactEvent167CommitSemanticBindingRequired      bool     `json:"exact_event167_commit_semantic_binding_required"`
		UpstreamRuntimeUseCommitDevelopmentEvidence     bool     `json:"upstream_runtime_use_commit_may_be_recorded_as_development_evidence"`
		UpstreamAuthorizationFreshnessMayBeExtended     bool     `json:"upstream_authorization_freshness_may_be_extended"`
		StandingEvent90DevelopmentOnlyPolicyApplied     bool     `json:"standing_event90_development_only_policy_applied"`
		ExplicitRuntimeExecutionPolicyChangeRequired    bool     `json:"explicit_runtime_execution_policy_change_required"`
		FreshRuntimeUseAuthorizationRequired            bool     `json:"fresh_runtime_use_authorization_required"`
		SeparateRuntimeOperationalExecutionGateRequired bool     `json:"separate_runtime_operational_execution_gate_required"`
		RuntimeOperationalExecutionAuthorizedByGate     bool     `json:"runtime_operational_execution_authorized_by_gate"`
		RuntimeOperationalExecutionPerformedByGate      bool     `json:"runtime_operational_execution_performed_by_gate"`
		OperationalCapacityConsumptionAuthorizedByGate  bool     `json:"operational_capacity_consumption_authorized_by_gate"`
		CapacityUsableForInstallation                   bool     `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                  bool     `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                    bool     `json:"production_capacity_authorized"`
		SchemeBRoutingIsolationRequired                 bool     `json:"scheme_b_routing_isolation_required"`
		ExactWorkflowAllowlistSize                      int      `json:"exact_workflow_allowlist_size"`
		DedicatedAutomaticValidatorCount                int      `json:"dedicated_automatic_validator_count"`
		ProtectedHistoricalValidatorCount               int      `json:"protected_historical_validator_count"`
		ProtectedManualOnlyCompatibilityWorkflowCount   int      `json:"protected_manual_only_compatibility_workflow_count"`
		RoutingHeadWorkflowTreeEqualityRequired         bool     `json:"routing_head_workflow_tree_equality_required"`
		ValidationHeadRoutingBaseAncestryRequired       bool     `json:"validation_head_routing_base_ancestry_required"`
		IsolatedEvent168DeltaRequired                   bool     `json:"isolated_event168_delta_required"`
		AutomaticPushProhibited                         bool     `json:"automatic_push_prohibited"`
		AutomaticScheduleProhibited                     bool     `json:"automatic_schedule_prohibited"`
		AutomaticPullRequestTargetProhibited            bool     `json:"automatic_pull_request_target_prohibited"`
		ValidationReceiptPath                           string   `json:"validation_receipt_path"`
		ValidationReceiptRequiredOnlyAfterValidation    bool     `json:"validation_receipt_required_only_after_implementation_validation"`
		NonSelfValidatingReceiptRequired                bool     `json:"non_self_validating_receipt_required"`
		ReceiptContainingHeadRequiresRevalidation       bool     `json:"receipt_containing_head_requires_independent_revalidation"`
		RequiredPackage                                 string   `json:"required_package"`
		RequiredTests                                   []string `json:"required_tests"`
		BoundFiles                                      map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		PublicReleaseBoundary map[string]any  `json:"public_release_boundary"`
		SafetyBoundary        map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event168 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event168-runtime-operational-execution-blockade-contract.v1" || contract.Event != 168 || contract.ParentEvent != 167 {
		t.Fatal("unexpected Event168 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ValidatedEvent167ReceiptRequired || !contract.ExactEvent167CommitSemanticBindingRequired || !contract.UpstreamRuntimeUseCommitDevelopmentEvidence || contract.UpstreamAuthorizationFreshnessMayBeExtended || !contract.StandingEvent90DevelopmentOnlyPolicyApplied || !contract.ExplicitRuntimeExecutionPolicyChangeRequired || !contract.FreshRuntimeUseAuthorizationRequired || !contract.SeparateRuntimeOperationalExecutionGateRequired || !contract.ValidationReceiptRequiredOnlyAfterValidation || !contract.NonSelfValidatingReceiptRequired || !contract.ReceiptContainingHeadRequiresRevalidation {
		t.Fatal("Event168 contract fail-closed blockade boundary is incomplete")
	}
	if contract.RuntimeOperationalExecutionAuthorizedByGate || contract.RuntimeOperationalExecutionPerformedByGate || contract.OperationalCapacityConsumptionAuthorizedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized {
		t.Fatal("Event168 contract widened operational authority")
	}
	if !contract.SchemeBRoutingIsolationRequired || contract.ExactWorkflowAllowlistSize != 23 || contract.DedicatedAutomaticValidatorCount != 1 || contract.ProtectedHistoricalValidatorCount != 18 || contract.ProtectedManualOnlyCompatibilityWorkflowCount != 4 || !contract.RoutingHeadWorkflowTreeEqualityRequired || !contract.ValidationHeadRoutingBaseAncestryRequired || !contract.IsolatedEvent168DeltaRequired || !contract.AutomaticPushProhibited || !contract.AutomaticScheduleProhibited || !contract.AutomaticPullRequestTargetProhibited {
		t.Fatal("Event168 Scheme-B contract is incomplete")
	}
	if contract.ValidationReceiptPath != "config/event168-runtime-operational-execution-blockade-validation-receipt.json" || contract.RequiredPackage != "./internal/retentionplan" {
		t.Fatal("Event168 validation paths drifted")
	}
	requiredTests := map[string]bool{
		"TestBuildRuntimeOperationalExecutionBlockadeClosesRuntimeUseAtEvent90Boundary":        true,
		"TestBuildRuntimeOperationalExecutionBlockadeRejectsDriftedOrIncompleteCommit":         true,
		"TestBuildRuntimeOperationalExecutionBlockadeRejectsUnknownFieldsAndAuthorityWidening": true,
		"TestEvent168RuntimeOperationalExecutionBlockadeContract":                              true,
		"TestEvent168RuntimeOperationalExecutionBlockadeOptionalReceiptStructure":              true,
	}
	if len(contract.RequiredTests) != len(requiredTests) {
		t.Fatal("Event168 required-test coverage mismatch")
	}
	for _, name := range contract.RequiredTests {
		if !requiredTests[name] {
			t.Fatalf("Event168 unexpected required test %s", name)
		}
		delete(requiredTests, name)
	}
	if len(requiredTests) != 0 {
		t.Fatal("Event168 required-test coverage is incomplete")
	}
	if len(contract.BoundFiles) != 11 {
		t.Fatal("Event168 contract bound-file coverage mismatch")
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		if relative == "" || relative != clean || filepath.IsAbs(filepath.FromSlash(clean)) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") || !sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("Event168 contract contains unsafe bound file %q", relative)
		}
		out, err := exec.Command("git", "-C", root, "hash-object", "--", clean).CombinedOutput()
		if err != nil {
			t.Fatalf("hash Event168 bound file %s: %v", relative, err)
		}
		if strings.TrimSpace(string(out)) != binding.GitBlobSHA {
			t.Fatalf("Event168 bound blob mismatch for %s", relative)
		}
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event168 contract opens safety boundary %s", name)
		}
	}
	public := contract.PublicReleaseBoundary
	if authorized, ok := public["public_snapshot_authorized"].(bool); !ok || authorized {
		t.Fatal("Event168 public snapshot boundary widened")
	}
	if required, ok := public["clean_export_without_inherited_git_history_required_before_future_public_snapshot"].(bool); !ok || !required {
		t.Fatal("Event168 clean-export requirement missing")
	}
	if check, ok := public["required_privacy_check"].(string); !ok || check != "scripts/check_public_privacy.py" {
		t.Fatal("Event168 privacy-check requirement drifted")
	}
	if closed, ok := public["privacy_or_secret_finding_fails_closed"].(bool); !ok || !closed {
		t.Fatal("Event168 privacy fail-closed requirement missing")
	}
}
