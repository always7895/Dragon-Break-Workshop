package retentionplan

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
)

func TestEvent150OperationalCapacityAuthorizationContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event150-operational-capacity-authorization-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event150 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                string `json:"schema_version"`
		Event                                        int    `json:"event"`
		ParentEvent                                  int    `json:"parent_event"`
		DevelopmentOnly                              bool   `json:"development_only"`
		PlanningOnly                                 bool   `json:"planning_only"`
		ProductionScopeIncluded                      bool   `json:"production_scope_included"`
		ValidatedEvent149ReceiptRequired             bool   `json:"validated_event149_operational_capacity_request_receipt_required"`
		ExactEvent149RequestBindingRequired          bool   `json:"exact_event149_request_binding_required"`
		FullRequestedCapacityAuthorizationRequired   bool   `json:"full_requested_capacity_authorization_required"`
		IndependentAuthorizationReviewRequired       bool   `json:"independent_authorization_review_required"`
		SyntheticEvidenceAccepted                    bool   `json:"synthetic_authorization_evidence_accepted"`
		RevokedEvidenceAccepted                      bool   `json:"revoked_authorization_evidence_accepted"`
		OperationalCapacityUseAuthorizedByGate       bool   `json:"operational_capacity_use_authorized_by_gate"`
		CapacityUsableForInstallation                bool   `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized               bool   `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                 bool   `json:"production_capacity_authorized"`
		SeparateOperationalCapacityUseGateRequired   bool   `json:"separate_operational_capacity_use_gate_required"`
		ValidationReceiptRequiredOnlyAfterValidation bool   `json:"validation_receipt_required_only_after_implementation_validation"`
		BoundFiles                                   map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event150 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event150-operational-capacity-authorization-contract.v1" || contract.Event != OperationalCapacityAuthorizationEventNumber || contract.ParentEvent != OperationalCapacityAuthorizationParentEventNumber {
		t.Fatal("unexpected Event150 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ValidatedEvent149ReceiptRequired || !contract.ExactEvent149RequestBindingRequired || !contract.FullRequestedCapacityAuthorizationRequired || !contract.IndependentAuthorizationReviewRequired || contract.SyntheticEvidenceAccepted || contract.RevokedEvidenceAccepted || !contract.SeparateOperationalCapacityUseGateRequired || !contract.ValidationReceiptRequiredOnlyAfterValidation {
		t.Fatal("Event150 contract development/evidence boundary is incomplete")
	}
	if contract.OperationalCapacityUseAuthorizedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized {
		t.Fatal("Event150 contract widened operational authority")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event150 contract opens safety boundary %s", name)
		}
	}
	if len(contract.BoundFiles) < 8 {
		t.Fatal("Event150 contract bound-file coverage is incomplete")
	}
	for relative, binding := range contract.BoundFiles {
		file := filepath.Join(root, filepath.FromSlash(relative))
		if _, err := os.Stat(file); err != nil {
			t.Fatalf("Event150 bound file %s is unavailable: %v", relative, err)
		}
		cmd := exec.Command("git", "-C", root, "hash-object", "--", relative)
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("hash Event150 bound file %s: %v", relative, err)
		}
		if len(out) < 40 || string(out[:40]) != binding.GitBlobSHA {
			t.Fatalf("Event150 bound blob mismatch for %s", relative)
		}
	}
}
