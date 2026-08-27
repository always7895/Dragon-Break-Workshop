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
	raw, err := os.ReadFile(filepath.Join(root, "config", "event154-operational-capacity-use-blockade-contract.json"))
	if err != nil { t.Fatalf("read Event154 contract: %v", err) }
	var c struct {
		SchemaVersion string `json:"schema_version"`; Event int `json:"event"`; ParentEvent int `json:"parent_event"`
		DevelopmentOnly bool `json:"development_only"`; PlanningOnly bool `json:"planning_only"`; ProductionScopeIncluded bool `json:"production_scope_included"`
		ValidatedEvent153ReceiptRequired bool `json:"validated_event153_renewal_authorization_receipt_required"`
		ExactEvent153AdmissionBindingRequired bool `json:"exact_event153_admission_binding_required"`
		UpstreamAuthorizationEvidenceDevelopmentEvidence bool `json:"upstream_authorization_evidence_may_be_recorded_as_development_evidence"`
		UpstreamAuthorizationFreshnessMayBeExtended bool `json:"upstream_authorization_freshness_may_be_extended"`
		ExplicitPolicyChangeStillRequired bool `json:"explicit_policy_change_still_required"`
		FreshOperationalUseAuthorizationRequired bool `json:"fresh_operational_use_authorization_required"`
		SeparateOperationalCapacityUseGateRequired bool `json:"separate_operational_capacity_use_gate_required"`
		OperationalCapacityUseAuthorizedByGate bool `json:"operational_capacity_use_authorized_by_gate"`
		CapacityUsableForInstallation bool `json:"capacity_usable_for_installation"`; RuntimeCapacityClaimAuthorized bool `json:"runtime_capacity_claim_authorized"`; ProductionCapacityAuthorized bool `json:"production_capacity_authorized"`
		ExactWorkflowAllowlistSize int `json:"exact_workflow_allowlist_size"`; DedicatedAutomaticValidatorCount int `json:"dedicated_automatic_validator_count"`; ProtectedHistoricalValidatorCount int `json:"protected_historical_validator_count"`; ProtectedManualOnlyCompatibilityWorkflowCount int `json:"protected_manual_only_compatibility_workflow_count"`
		ValidationReceiptRequiredOnlyAfterValidation bool `json:"validation_receipt_required_only_after_implementation_validation"`
		RequiredValidationRequest string `json:"required_validation_request"`
		BoundFiles map[string]struct{ GitBlobSHA string `json:"git_blob_sha"` } `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &c); err != nil { t.Fatalf("decode Event154 contract: %v", err) }
	if c.SchemaVersion != "modops.event154-operational-capacity-use-blockade-contract.v1" || c.Event != 154 || c.ParentEvent != 153 { t.Fatal("unexpected Event154 contract identity") }
	if !c.DevelopmentOnly || !c.PlanningOnly || c.ProductionScopeIncluded || !c.ValidatedEvent153ReceiptRequired || !c.ExactEvent153AdmissionBindingRequired || !c.UpstreamAuthorizationEvidenceDevelopmentEvidence || c.UpstreamAuthorizationFreshnessMayBeExtended || !c.ExplicitPolicyChangeStillRequired || !c.FreshOperationalUseAuthorizationRequired || !c.SeparateOperationalCapacityUseGateRequired || !c.ValidationReceiptRequiredOnlyAfterValidation { t.Fatal("Event154 fail-closed contract incomplete") }
	if c.OperationalCapacityUseAuthorizedByGate || c.CapacityUsableForInstallation || c.RuntimeCapacityClaimAuthorized || c.ProductionCapacityAuthorized { t.Fatal("Event154 contract widened operational authority") }
	if c.ExactWorkflowAllowlistSize != 9 || c.DedicatedAutomaticValidatorCount != 1 || c.ProtectedHistoricalValidatorCount != 4 || c.ProtectedManualOnlyCompatibilityWorkflowCount != 4 { t.Fatal("Event154 workflow cardinality mismatch") }
	if c.RequiredValidationRequest != "validation/checkpoints/event154-operational-capacity-use-blockade-v1.json" { t.Fatal("Event154 validation request drifted") }
	for name, opened := range c.SafetyBoundary { if opened { t.Fatalf("Event154 safety boundary opened: %s", name) } }
	if len(c.BoundFiles) < 11 { t.Fatal("Event154 bound-file coverage incomplete") }
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for rel, b := range c.BoundFiles {
		clean := filepath.ToSlash(rel)
		if rel == "" || rel != clean || filepath.IsAbs(filepath.FromSlash(clean)) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") || !sha40.MatchString(b.GitBlobSHA) { t.Fatalf("unsafe Event154 bound file %q", rel) }
		out, err := exec.Command("git", "-C", root, "hash-object", "--", clean).CombinedOutput(); if err != nil { t.Fatalf("hash bound file %s: %v", rel, err) }
		if strings.TrimSpace(string(out)) != b.GitBlobSHA { t.Fatalf("Event154 bound blob mismatch for %s", rel) }
	}
}
