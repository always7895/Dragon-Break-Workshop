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

func TestEvent155OperationalCapacityPolicyChangeRequestContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event155-operational-capacity-policy-change-request-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event155 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                     string   `json:"schema_version"`
		Event                                             int      `json:"event"`
		ParentEvent                                       int      `json:"parent_event"`
		DevelopmentOnly                                   bool     `json:"development_only"`
		PlanningOnly                                      bool     `json:"planning_only"`
		ProductionScopeIncluded                           bool     `json:"production_scope_included"`
		ValidatedEvent154BlockadeReceiptRequired          bool     `json:"validated_event154_blockade_receipt_required"`
		ValidatedEvent154BlockadeReceiptPath              string   `json:"validated_event154_blockade_receipt_path"`
		ExactEvent154BlockadeBindingRequired              bool     `json:"exact_event154_blockade_binding_required"`
		UpstreamAuthorizationFreshnessMayBeExtended       bool     `json:"upstream_authorization_freshness_may_be_extended"`
		ExplicitPolicyDecisionRequired                    bool     `json:"explicit_policy_decision_required"`
		FreshOperationalUseAuthorizationStillRequired     bool     `json:"fresh_operational_use_authorization_still_required"`
		IndependentPolicyDecisionRequired                 bool     `json:"independent_policy_decision_required"`
		IndependentOperationalAuthorizationReviewRequired bool     `json:"independent_operational_authorization_review_required"`
		SeparateOperationalCapacityUseGateRequired        bool     `json:"separate_operational_capacity_use_gate_required"`
		RequestedPolicyScope                              string   `json:"requested_policy_scope"`
		PolicyChangeGrantedByGate                         bool     `json:"policy_change_granted_by_gate"`
		OperationalCapacityUseAuthorizedByGate            bool     `json:"operational_capacity_use_authorized_by_gate"`
		CapacityUsableForInstallation                     bool     `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                    bool     `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                      bool     `json:"production_capacity_authorized"`
		FilesystemObservationPerformedByGate              bool     `json:"filesystem_observation_performed_by_gate"`
		FilesystemMutationAuthorizedByGate                bool     `json:"filesystem_mutation_authorized_by_gate"`
		RuntimeActionAuthorizedByGate                     bool     `json:"runtime_action_authorized_by_gate"`
		DeletionAuthorizedByGate                          bool     `json:"deletion_authorized_by_gate"`
		SchemeBRoutingIsolationRequired                   bool     `json:"scheme_b_routing_isolation_required"`
		ExactWorkflowAllowlistSize                        int      `json:"exact_workflow_allowlist_size"`
		DedicatedAutomaticValidatorCount                  int      `json:"dedicated_automatic_validator_count"`
		ProtectedHistoricalValidatorCount                 int      `json:"protected_historical_validator_count"`
		ProtectedManualOnlyCompatibilityWorkflowCount     int      `json:"protected_manual_only_compatibility_workflow_count"`
		RoutingHeadWorkflowTreeEqualityRequired           bool     `json:"routing_head_workflow_tree_equality_required"`
		ValidationHeadRoutingBaseAncestryRequired         bool     `json:"validation_head_routing_base_ancestry_required"`
		IsolatedEvent155DeltaRequired                     bool     `json:"isolated_event155_delta_required"`
		AutomaticPushProhibited                           bool     `json:"automatic_push_prohibited"`
		AutomaticScheduleProhibited                       bool     `json:"automatic_schedule_prohibited"`
		ValidationReceiptRequiredOnlyAfterValidation      bool     `json:"validation_receipt_required_only_after_implementation_validation"`
		ValidationReceiptPath                             string   `json:"validation_receipt_path"`
		ReceiptCompleteValidationLaneEvidenceRequired     bool     `json:"receipt_complete_validation_lane_evidence_required"`
		ReceiptRoutingBaseAncestryRequired                bool     `json:"receipt_routing_base_ancestry_required"`
		ReceiptCompleteBoundFileCoverageRequired          bool     `json:"receipt_complete_bound_file_coverage_required"`
		RequiredValidationRequest                         string   `json:"required_validation_request"`
		RequiredTests                                     []string `json:"required_tests"`
		BoundFiles                                        map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		PublicReleaseBoundary struct {
			PublicSnapshotAuthorized                                    bool   `json:"public_snapshot_authorized"`
			CleanExportWithoutInheritedGitHistoryRequired               bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
			RequiredPrivacyCheck                                        string `json:"required_privacy_check"`
			PrivacyOrSecretFindingFailsClosed                           bool   `json:"privacy_or_secret_finding_fails_closed"`
			DevelopmentRepositoryIdentityAllowedInPublicFacingOutput    bool   `json:"development_repository_identity_allowed_in_public_facing_output"`
			DevelopmentCommitIdentityAllowedInPublicFacingOutput        bool   `json:"development_commit_identity_allowed_in_public_facing_output"`
			LocalAbsolutePathAllowedInPublicFacingOutput                bool   `json:"local_absolute_path_allowed_in_public_facing_output"`
			ProfileNameAllowedInPublicFacingOutput                      bool   `json:"profile_name_allowed_in_public_facing_output"`
			OSAccountNameAllowedInPublicFacingOutput                    bool   `json:"os_account_name_allowed_in_public_facing_output"`
			InstallationIdentityAllowedInPublicFacingOutput             bool   `json:"installation_identity_allowed_in_public_facing_output"`
			WorkflowJobCheckArtifactIdentityAllowedInPublicFacingOutput bool   `json:"workflow_job_check_artifact_identity_allowed_in_public_facing_output"`
		} `json:"public_release_boundary"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event155 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event155-operational-capacity-policy-change-request-contract.v1" || contract.Event != 155 || contract.ParentEvent != 154 {
		t.Fatal("unexpected Event155 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded ||
		!contract.ValidatedEvent154BlockadeReceiptRequired ||
		!contract.ExactEvent154BlockadeBindingRequired ||
		contract.UpstreamAuthorizationFreshnessMayBeExtended ||
		!contract.ExplicitPolicyDecisionRequired ||
		!contract.FreshOperationalUseAuthorizationStillRequired ||
		!contract.IndependentPolicyDecisionRequired ||
		!contract.IndependentOperationalAuthorizationReviewRequired ||
		!contract.SeparateOperationalCapacityUseGateRequired ||
		contract.RequestedPolicyScope != OperationalCapacityPolicyChangeRequestedScope ||
		!contract.ValidationReceiptRequiredOnlyAfterValidation {
		t.Fatal("Event155 contract fail-closed request boundary is incomplete")
	}
	if contract.ValidatedEvent154BlockadeReceiptPath != "config/event154-operational-capacity-use-blockade-validation-receipt.json" ||
		!contract.ValidationHeadRoutingBaseAncestryRequired ||
		!contract.IsolatedEvent155DeltaRequired ||
		!contract.AutomaticPushProhibited ||
		!contract.AutomaticScheduleProhibited ||
		contract.ValidationReceiptPath != "config/event155-operational-capacity-policy-change-request-validation-receipt.json" ||
		!contract.ReceiptCompleteValidationLaneEvidenceRequired ||
		!contract.ReceiptRoutingBaseAncestryRequired ||
		!contract.ReceiptCompleteBoundFileCoverageRequired {
		t.Fatal("Event155 Contract governance and receipt-evidence boundary is incomplete")
	}
	if contract.FilesystemObservationPerformedByGate || contract.FilesystemMutationAuthorizedByGate || contract.RuntimeActionAuthorizedByGate || contract.DeletionAuthorizedByGate {
		t.Fatal("Event155 Contract widened filesystem, runtime, or deletion authority")
	}
	if contract.PolicyChangeGrantedByGate || contract.OperationalCapacityUseAuthorizedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized {
		t.Fatal("Event155 contract widened operational authority")
	}
	if !contract.SchemeBRoutingIsolationRequired ||
		contract.ExactWorkflowAllowlistSize != 10 ||
		contract.DedicatedAutomaticValidatorCount != 1 ||
		contract.ProtectedHistoricalValidatorCount != 5 ||
		contract.ProtectedManualOnlyCompatibilityWorkflowCount != 4 ||
		!contract.RoutingHeadWorkflowTreeEqualityRequired {
		t.Fatal("Event155 Scheme-B contract is incomplete")
	}
	if contract.RequiredValidationRequest != "validation/checkpoints/event155-operational-capacity-policy-change-request-v1.json" {
		t.Fatal("Event155 validation-request path drifted")
	}
	requiredTests := map[string]struct{}{
		"TestBuildOperationalCapacityPolicyChangeRequestAcceptsExactBlockadeWithoutGrantingAuthority": {},
		"TestBuildOperationalCapacityPolicyChangeRequestRejectsBlockadeDriftAndAuthorityWidening":     {},
		"TestBuildOperationalCapacityPolicyChangeRequestRejectsUnknownFieldsAndInvalidWindow":         {},
		"TestEvent155OperationalCapacityPolicyChangeRequestContractBindings":                          {},
		"TestEvent155OperationalCapacityPolicyChangeRequestOptionalReceiptStructure":                  {},
	}
	if len(contract.RequiredTests) != len(requiredTests) {
		t.Fatal("Event155 Contract required-test coverage is incomplete")
	}
	for _, name := range contract.RequiredTests {
		if _, ok := requiredTests[name]; !ok {
			t.Fatalf("Event155 Contract contains unexpected required test %q", name)
		}
		delete(requiredTests, name)
	}
	if len(requiredTests) != 0 {
		t.Fatal("Event155 Contract omitted a required test")
	}
	public := contract.PublicReleaseBoundary
	if public.PublicSnapshotAuthorized || !public.CleanExportWithoutInheritedGitHistoryRequired || public.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !public.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event155 public-release boundary is incomplete")
	}
	if public.DevelopmentRepositoryIdentityAllowedInPublicFacingOutput ||
		public.DevelopmentCommitIdentityAllowedInPublicFacingOutput ||
		public.LocalAbsolutePathAllowedInPublicFacingOutput ||
		public.ProfileNameAllowedInPublicFacingOutput ||
		public.OSAccountNameAllowedInPublicFacingOutput ||
		public.InstallationIdentityAllowedInPublicFacingOutput ||
		public.WorkflowJobCheckArtifactIdentityAllowedInPublicFacingOutput {
		t.Fatal("Event155 Contract permits private development identity in public-facing output")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event155 contract opens safety boundary %s", name)
		}
	}
	if len(contract.BoundFiles) < 10 {
		t.Fatal("Event155 contract bound-file coverage is incomplete")
	}
	for _, required := range []string{
		".github/workflows/pr-event155-operational-capacity-policy-change-request-self-hosted-validation.yml",
		"internal/retentionplan/operational_capacity_policy_change_request.go",
		"internal/retentionplan/operational_capacity_policy_change_request_test.go",
		"internal/retentionplan/operational_capacity_policy_change_request_contract_test.go",
		"internal/retentionplan/operational_capacity_policy_change_request_receipt_test.go",
		"config/event155-operational-capacity-policy-change-request-policy.json",
		"validation/checkpoints/event155-operational-capacity-policy-change-request-v1.json",
		"config/event154-operational-capacity-use-blockade-validation-receipt.json",
		"config/event154-operational-capacity-use-blockade-contract.json",
		"internal/retentionplan/operational_capacity_use_blockade.go",
	} {
		if _, ok := contract.BoundFiles[required]; !ok {
			t.Fatalf("Event155 contract missing required bound file %s", required)
		}
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		if relative == "" || relative != clean || filepath.IsAbs(filepath.FromSlash(clean)) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") || !sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("Event155 contract contains unsafe bound file %q", relative)
		}
		cmd := exec.Command("git", "-C", root, "hash-object", "--", clean)
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("hash Event155 bound file %s: %v", relative, err)
		}
		if strings.TrimSpace(string(out)) != binding.GitBlobSHA {
			t.Fatalf("Event155 bound blob mismatch for %s", relative)
		}
	}
}
