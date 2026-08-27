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

func TestEvent152OperationalCapacityRenewalRequestContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event152-operational-capacity-renewal-request-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event152 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                    string `json:"schema_version"`
		Event                                            int    `json:"event"`
		ParentEvent                                      int    `json:"parent_event"`
		DevelopmentOnly                                  bool   `json:"development_only"`
		PlanningOnly                                     bool   `json:"planning_only"`
		ProductionScopeIncluded                          bool   `json:"production_scope_included"`
		ValidatedEvent151ClosureReceiptRequired          bool   `json:"validated_event151_closure_receipt_required"`
		ExactEvent151ClosureBindingRequired              bool   `json:"exact_event151_closure_binding_required"`
		FullAuthorizedCapacityPreservationRequired       bool   `json:"full_authorized_capacity_preservation_required"`
		FreshExternalAuthorizationRequired               bool   `json:"fresh_external_authorization_required"`
		IndependentReviewRequired                        bool   `json:"independent_review_required"`
		ExplicitPolicyChangeRequiredBeforeOperationalUse bool   `json:"explicit_policy_change_required_before_operational_use"`
		MaxRequestTTLSeconds                             int64  `json:"max_request_ttl_seconds"`
		OperationalCapacityUseAuthorized                 bool   `json:"operational_capacity_use_authorized"`
		CapacityUsableForInstallation                    bool   `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                   bool   `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                     bool   `json:"production_capacity_authorized"`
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
		t.Fatalf("decode Event152 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event152-operational-capacity-renewal-request-contract.v1" || contract.Event != 152 || contract.ParentEvent != 151 {
		t.Fatal("unexpected Event152 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ValidatedEvent151ClosureReceiptRequired || !contract.ExactEvent151ClosureBindingRequired || !contract.FullAuthorizedCapacityPreservationRequired || !contract.FreshExternalAuthorizationRequired || !contract.IndependentReviewRequired || !contract.ExplicitPolicyChangeRequiredBeforeOperationalUse || contract.MaxRequestTTLSeconds != OperationalCapacityRenewalRequestMaxTTLSeconds || !contract.ValidationReceiptRequiredOnlyAfterValidation {
		t.Fatal("Event152 contract fail-closed renewal boundary is incomplete")
	}
	if contract.OperationalCapacityUseAuthorized || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized {
		t.Fatal("Event152 contract widened operational authority")
	}
	if contract.RequiredValidationRequest != "validation/checkpoints/event152-operational-capacity-renewal-request-v1.json" {
		t.Fatal("Event152 validation-request path drifted")
	}
	public := contract.PublicReleaseBoundary
	if public.PublicSnapshotAuthorized || !public.CleanExportWithoutInheritedGitHistoryRequired || public.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !public.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event152 public-release boundary is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event152 contract opens safety boundary %s", name)
		}
	}
	if len(contract.BoundFiles) < 10 {
		t.Fatal("Event152 contract bound-file coverage is incomplete")
	}
	for _, required := range []string{
		".github/workflows/pr-event152-operational-capacity-renewal-request-self-hosted-validation.yml",
		"internal/retentionplan/operational_capacity_renewal_request.go",
		"internal/retentionplan/operational_capacity_renewal_request_test.go",
		"internal/retentionplan/operational_capacity_renewal_request_contract_test.go",
		"internal/retentionplan/operational_capacity_renewal_request_receipt_test.go",
		"config/event152-operational-capacity-renewal-request-policy.json",
		"validation/checkpoints/event152-operational-capacity-renewal-request-v1.json",
		"config/event151-operational-capacity-development-closure-validation-receipt.json",
		"config/event151-operational-capacity-development-closure-contract.json",
		"internal/retentionplan/operational_capacity_development_closure.go",
	} {
		if _, ok := contract.BoundFiles[required]; !ok {
			t.Fatalf("Event152 contract missing required bound file %s", required)
		}
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		if relative == "" || relative != clean || filepath.IsAbs(filepath.FromSlash(clean)) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") || !sha40.MatchString(binding.GitBlobSHA) {
			t.Fatalf("Event152 contract contains unsafe bound file %q", relative)
		}
		cmd := exec.Command("git", "-C", root, "hash-object", "--", clean)
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("hash Event152 bound file %s: %v", relative, err)
		}
		if strings.TrimSpace(string(out)) != binding.GitBlobSHA {
			t.Fatalf("Event152 bound blob mismatch for %s", relative)
		}
	}
}
