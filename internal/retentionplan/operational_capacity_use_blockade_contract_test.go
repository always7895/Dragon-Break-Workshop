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

func TestEvent154OperationalCapacityUseBlockadeContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event154-operational-capacity-use-blockade-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event154 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                    string `json:"schema_version"`
		Event                                            int    `json:"event"`
		ParentEvent                                      int    `json:"parent_event"`
		DevelopmentOnly                                  bool   `json:"development_only"`
		PlanningOnly                                     bool   `json:"planning_only"`
		ProductionScopeIncluded                          bool   `json:"production_scope_included"`
		ValidatedEvent153ReceiptRequired                 bool   `json:"validated_event153_renewal_authorization_receipt_required"`
		ExactEvent153AdmissionBindingRequired            bool   `json:"exact_event153_admission_binding_required"`
		UpstreamAuthorizationEvidenceDevelopmentEvidence bool   `json:"upstream_authorization_evidence_may_be_recorded_as_development_evidence"`
		UpstreamAuthorizationFreshnessMayBeExtended      bool   `json:"upstream_authorization_freshness_may_be_extended"`
		ExplicitPolicyChangeStillRequired                bool   `json:"explicit_policy_change_still_required"`
		FreshOperationalUseAuthorizationRequired         bool   `json:"fresh_operational_use_authorization_required"`
		SeparateOperationalCapacityUseGateRequired       bool   `json:"separate_operational_capacity_use_gate_required"`
		OperationalCapacityUseAuthorizedByGate           bool   `json:"operational_capacity_use_authorized_by_gate"`
		CapacityUsableForInstallation                    bool   `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                   bool   `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                     bool   `json:"production_capacity_authorized"`
		SchemeBRoutingIsolationRequired                  bool   `json:"scheme_b_routing_isolation_required"`
		ExactWorkflowAllowlistSize                       int    `json:"exact_workflow_allowlist_size"`
		DedicatedAutomaticValidatorCount                 int    `json:"dedicated_automatic_validator_count"`
		ProtectedHistoricalValidatorCount                int    `json:"protected_historical_validator_count"`
		ProtectedManualOnlyCompatibilityWorkflowCount    int    `json:"protected_manual_only_compatibility_workflow_count"`
		RoutingHeadWorkflowTreeEqualityRequired          bool   `json:"routing_head_workflow_tree_equality_required"`
		ValidationReceiptRequiredOnlyAfterValidation     bool   `json:"validation_receipt_required_only_after_implementation_validation"`
		RequiredValidationRequest                        string `json:"required_validation_request"`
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
		t.Fatalf("decode Event154 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event154-operational-capacity-use-blockade-contract.v1" || contract.Event != 154 || contract.ParentEvent != 153 {
		t.Fatal("unexpected Event154 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded ||
		!contract.ValidatedEvent153ReceiptRequired ||
		!contract.ExactEvent153AdmissionBindingRequired ||
		!contract.UpstreamAuthorizationEvidenceDevelopmentEvidence ||
		contract.UpstreamAuthorizationFreshnessMayBeExtended ||
		!contract.ExplicitPolicyChangeStillRequired ||
		!contract.FreshOperationalUseAuthorizationRequired ||
		!contract.SeparateOperationalCapacityUseGateRequired ||
		!contract.ValidationReceiptRequiredOnlyAfterValidation {
		t.Fatal("Event154 contract fail-closed blockade boundary is incomplete")
	}
	if contract.OperationalCapacityUseAuthorizedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized {
		t.Fatal("Event154 contract widened operational authority")
	}
	if !contract.SchemeBRoutingIsolationRequired ||
		contract.ExactWorkflowAllowlistSize != 9 ||
		contract.DedicatedAutomaticValidatorCount != 1 ||
		contract.ProtectedHistoricalValidatorCount != 4 ||
		contract.ProtectedManualOnlyCompatibilityWorkflowCount != 4 ||
		!contract.RoutingHeadWorkflowTreeEqualityRequired {
		t.Fatal("Event154 Scheme-B contract is incomplete")
	}
	if contract.RequiredValidationRequest != "validation/checkpoints/event154-operational-capacity-use-blockade-v1.json" {
		t.Fatal("Event154 validation-request path drifted")
	}
	public := contract.PublicReleaseBoundary
	if public.PublicSnapshotAuthorized ||
		!public.CleanExportWithoutInheritedGitHistoryRequired ||
		public.RequiredPrivacyCheck != "scripts/check_public_privacy.py" ||
		!public.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event154 public-release boundary is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event154 contract opens safety boundary %s", name)
		}
	}
	if len(contract.BoundFiles) < 11 {
		t.Fatal("Event154 contract bound-file coverage is incomplete")
	}
	for _, required := range []string{
		".github/workflows/pr-event154-operational-capacity-use-blockade-self-hosted-validation.yml",
		"internal/retentionplan/operational_capacity_use_blockade.go",
		"internal/retentionplan/operational_capacity_use_blockade_test.go",
		"internal/retentionplan/operational_capacity_use_blockade_contract_test.go",
		"internal/retentionplan/operational_capacity_use_blockade_receipt_test.go",
		"config/event154-operational-capacity-use-blockade-policy.json",
		"validation/checkpoints/event154-operational-capacity-use-blockade-v1.json",
		"config/event153-operational-capacity-renewal-authorization-validation-receipt.json",
		"config/event153-operational-capacity-renewal-authorization-contract.json",
		"config/event153-operational-capacity-renewal-authorization-policy.json",
		"internal/retentionplan/operational_capacity_renewal_authorization.go",
	} {
		if _, ok := contract.BoundFiles[required]; !ok {
			t.Fatalf("Event154 contract missing required bound file %s", required)
		}
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		if relative == "" ||
			relative != clean ||
			filepath.IsAbs(filepath.FromSlash(clean)) ||
			strings.HasPrefix(clean, "../") ||
			strings.Contains(clean, "/../") ||
			strings.Contains(clean, ":") ||
			!sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("Event154 contract contains unsafe bound file %q", relative)
		}
		cmd := exec.Command("git", "-C", root, "hash-object", "--", clean)
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("hash Event154 bound file %s: %v", relative, err)
		}
		if strings.TrimSpace(string(out)) != binding.GitBlobSHA {
			t.Fatalf("Event154 bound blob mismatch for %s", relative)
		}
	}
}
