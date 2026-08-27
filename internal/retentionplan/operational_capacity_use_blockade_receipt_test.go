package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"
)

func TestEvent154OperationalCapacityUseBlockadeOptionalReceiptStructure(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event154-operational-capacity-use-blockade-validation-receipt.json")
	raw, err := os.ReadFile(path)
	if os.IsNotExist(err) { return }
	if err != nil { t.Fatalf("read Event154 receipt: %v", err) }
	var r struct {
		SchemaVersion string `json:"schema_version"`; Event int `json:"event"`; ParentEvent int `json:"parent_event"`; Scope string `json:"scope"`
		DevelopmentOnly bool `json:"development_only"`; PlanningOnly bool `json:"planning_only"`; ProductionScopeIncluded bool `json:"production_scope_included"`
		Status string `json:"status"`; NonSelfValidatingReceipt bool `json:"non_self_validating_receipt"`; ImplementationValidationCompletedBeforeReceipt bool `json:"implementation_validation_completed_before_receipt_creation"`; ReceiptCommitValidatesItself bool `json:"receipt_commit_validates_itself"`; ReceiptContainingHeadRequiresIndependentValidation bool `json:"receipt_containing_head_requires_independent_revalidation"`
		BlockadeGate struct { ExactEvent153AdmissionBinding bool `json:"exact_event153_admission_binding"`; UpstreamAuthorizationEvidenceAdmissible bool `json:"upstream_authorization_evidence_admissible"`; UpstreamAuthorizationFreshnessExtended bool `json:"upstream_authorization_freshness_extended"`; ExplicitPolicyChangeStillRequired bool `json:"explicit_policy_change_still_required"`; FreshOperationalUseAuthorizationRequired bool `json:"fresh_operational_use_authorization_required"`; SeparateOperationalCapacityUseGateRequired bool `json:"separate_operational_capacity_use_gate_required"`; OperationalCapacityUseAuthorizedByGate bool `json:"operational_capacity_use_authorized_by_gate"`; CapacityUsableForInstallation bool `json:"capacity_usable_for_installation"`; RuntimeCapacityClaimAuthorized bool `json:"runtime_capacity_claim_authorized"`; ProductionCapacityAuthorized bool `json:"production_capacity_authorized"`; BlockadeLogicValidated bool `json:"blockade_logic_validated"` } `json:"operational_capacity_use_blockade_gate"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &r); err != nil { t.Fatalf("decode Event154 receipt: %v", err) }
	if r.SchemaVersion != "modops.event154-operational-capacity-use-blockade-validation-receipt.v1" || r.Event != 154 || r.ParentEvent != 153 || r.Scope != "DEVELOPMENT_ONLY_OPERATIONAL_CAPACITY_USE_BLOCKADE_CLOSURE" { t.Fatal("unexpected Event154 receipt identity") }
	if !r.DevelopmentOnly || !r.PlanningOnly || r.ProductionScopeIncluded || r.Status != "VALIDATED_IMPLEMENTATION_PENDING_RECEIPT_HEAD_REVALIDATION" || !r.NonSelfValidatingReceipt || !r.ImplementationValidationCompletedBeforeReceipt || r.ReceiptCommitValidatesItself || !r.ReceiptContainingHeadRequiresIndependentValidation { t.Fatal("Event154 receipt governance invalid") }
	g := r.BlockadeGate
	if !g.ExactEvent153AdmissionBinding || !g.UpstreamAuthorizationEvidenceAdmissible || g.UpstreamAuthorizationFreshnessExtended || !g.ExplicitPolicyChangeStillRequired || !g.FreshOperationalUseAuthorizationRequired || !g.SeparateOperationalCapacityUseGateRequired || g.OperationalCapacityUseAuthorizedByGate || g.CapacityUsableForInstallation || g.RuntimeCapacityClaimAuthorized || g.ProductionCapacityAuthorized || !g.BlockadeLogicValidated { t.Fatal("Event154 receipt widened operational authority") }
	for name, opened := range r.SafetyBoundary { if opened { t.Fatalf("Event154 receipt safety boundary opened: %s", name) } }
}
