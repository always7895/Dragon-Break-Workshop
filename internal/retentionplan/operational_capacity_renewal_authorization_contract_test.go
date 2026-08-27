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

func TestEvent153OperationalCapacityRenewalAuthorizationContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event153-operational-capacity-renewal-authorization-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event153 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                      string `json:"schema_version"`
		Event                                              int    `json:"event"`
		ParentEvent                                        int    `json:"parent_event"`
		DevelopmentOnly                                    bool   `json:"development_only"`
		PlanningOnly                                       bool   `json:"planning_only"`
		ProductionScopeIncluded                            bool   `json:"production_scope_included"`
		ValidatedEvent152RenewalRequestReceiptRequired     bool   `json:"validated_event152_renewal_request_receipt_required"`
		ExactEvent152RequestBindingRequired                bool   `json:"exact_event152_request_binding_required"`
		ExactEvent151ClosureReconstructionRequired         bool   `json:"exact_event151_closure_reconstruction_required"`
		FullRequestedCapacityAuthorizationRequired         bool   `json:"full_requested_capacity_authorization_required"`
		IndependentAuthorizationReviewRequired             bool   `json:"independent_authorization_review_required"`
		SyntheticAuthorizationEvidenceAccepted             bool   `json:"synthetic_authorization_evidence_accepted"`
		RevokedAuthorizationEvidenceAccepted               bool   `json:"revoked_authorization_evidence_accepted"`
		CompletedReviewRequired                            bool   `json:"completed_review_required"`
		UpstreamEvidenceReuseRejected                      bool   `json:"upstream_evidence_reuse_rejected"`
		MaxAuthorizationTTLSeconds                         int64  `json:"max_authorization_ttl_seconds"`
		ExternalAuthorizationEvidenceDevelopmentEvidence  bool   `json:"external_authorization_evidence_may_be_recorded_as_development_evidence"`
		ExplicitPolicyChangeStillRequired                  bool   `json:"explicit_policy_change_still_required_before_operational_use"`
		OperationalCapacityUseAuthorizedByGate             bool   `json:"operational_capacity_use_authorized_by_gate"`
		CapacityUsableForInstallation                      bool   `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                     bool   `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                       bool   `json:"production_capacity_authorized"`
		SeparateOperationalCapacityUseGateRequired         bool   `json:"separate_operational_capacity_use_gate_required"`
		SchemeBRoutingIsolationRequired                    bool   `json:"scheme_b_routing_isolation_required"`
		ExactWorkflowAllowlistSize                         int    `json:"exact_workflow_allowlist_size"`
		DedicatedAutomaticValidatorCount                   int    `json:"dedicated_automatic_validator_count"`
		ProtectedHistoricalValidatorCount                  int    `json:"protected_historical_validator_count"`
		ProtectedManualOnlyCompatibilityWorkflowCount      int    `json:"protected_manual_only_compatibility_workflow_count"`
		RoutingHeadWorkflowTreeEqualityRequired            bool   `json:"routing_head_workflow_tree_equality_required"`
		ValidationReceiptRequiredOnlyAfterValidation       bool   `json:"validation_receipt_required_only_after_implementation_validation"`
		RequiredValidationRequest                          string `json:"required_validation_request"`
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
		t.Fatalf("decode Event153 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event153-operational-capacity-renewal-authorization-contract.v1" || contract.Event != 153 || contract.ParentEvent != 152 {
		t.Fatal("unexpected Event153 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ValidatedEvent152RenewalRequestReceiptRequired || !contract.ExactEvent152RequestBindingRequired || !contract.ExactEvent151ClosureReconstructionRequired || !contract.FullRequestedCapacityAuthorizationRequired || !contract.IndependentAuthorizationReviewRequired || contract.SyntheticAuthorizationEvidenceAccepted || contract.RevokedAuthorizationEvidenceAccepted || !contract.CompletedReviewRequired || !contract.UpstreamEvidenceReuseRejected || contract.MaxAuthorizationTTLSeconds != MaxOperationalCapacityRenewalAuthorizationTTLSeconds || !contract.ExternalAuthorizationEvidenceDevelopmentEvidence || !contract.ExplicitPolicyChangeStillRequired || !contract.SeparateOperationalCapacityUseGateRequired || !contract.ValidationReceiptRequiredOnlyAfterValidation {
		t.Fatal("Event153 contract fail-closed authorization boundary is incomplete")
	}
	if contract.OperationalCapacityUseAuthorizedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized {
		t.Fatal("Event153 contract widened operational authority")
	}
	if !contract.SchemeBRoutingIsolationRequired || contract.ExactWorkflowAllowlistSize != 8 || contract.DedicatedAutomaticValidatorCount != 1 || contract.ProtectedHistoricalValidatorCount != 3 || contract.ProtectedManualOnlyCompatibilityWorkflowCount != 4 || !contract.RoutingHeadWorkflowTreeEqualityRequired {
		t.Fatal("Event153 Scheme-B contract is incomplete")
	}
	if contract.RequiredValidationRequest != "validation/checkpoints/event153-operational-capacity-renewal-authorization-v1.json" {
		t.Fatal("Event153 validation-request path drifted")
	}
	public := contract.PublicReleaseBoundary
	if public.PublicSnapshotAuthorized || !public.CleanExportWithoutInheritedGitHistoryRequired || public.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !public.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event153 public-release boundary is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event153 contract opens safety boundary %s", name)
		}
	}
	if len(contract.BoundFiles) < 12 {
		t.Fatal("Event153 contract bound-file coverage is incomplete")
	}
	for _, required := range []string{
		".github/workflows/pr-event153-operational-capacity-renewal-authorization-self-hosted-validation.yml",
		"internal/retentionplan/operational_capacity_renewal_authorization.go",
		"internal/retentionplan/operational_capacity_renewal_authorization_test.go",
		"internal/retentionplan/operational_capacity_renewal_authorization_contract_test.go",
		"internal/retentionplan/operational_capacity_renewal_authorization_receipt_test.go",
		"config/event153-operational-capacity-renewal-authorization-policy.json",
		"validation/checkpoints/event153-operational-capacity-renewal-authorization-v1.json",
		"config/event152-operational-capacity-renewal-request-validation-receipt.json",
		"config/event152-operational-capacity-renewal-request-contract.json",
		"internal/retentionplan/operational_capacity_renewal_request.go",
		"config/event151-operational-capacity-development-closure-validation-receipt.json",
		"internal/retentionplan/operational_capacity_development_closure.go",
	} {
		if _, ok := contract.BoundFiles[required]; !ok {
			t.Fatalf("Event153 contract missing required bound file %s", required)
		}
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		if relative == "" || relative != clean || filepath.IsAbs(filepath.FromSlash(clean)) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") || !sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("Event153 contract contains unsafe bound file %q", relative)
		}
		cmd := exec.Command("git", "-C", root, "hash-object", "--", clean)
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("hash Event153 bound file %s: %v", relative, err)
		}
		if strings.TrimSpace(string(out)) != binding.GitBlobSHA {
			t.Fatalf("Event153 bound blob mismatch for %s", relative)
		}
	}
}
