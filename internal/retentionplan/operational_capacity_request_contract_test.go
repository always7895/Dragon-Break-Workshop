package retentionplan

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"testing"
)

func TestEvent149OperationalCapacityRequestContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event149-operational-capacity-request-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event149 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                string `json:"schema_version"`
		Event                                        int    `json:"event"`
		ParentEvent                                  int    `json:"parent_event"`
		DevelopmentOnly                              bool   `json:"development_only"`
		PlanningOnly                                 bool   `json:"planning_only"`
		ProductionScopeIncluded                      bool   `json:"production_scope_included"`
		ValidatedEvent148ReceiptRequired             bool   `json:"validated_event148_capacity_application_receipt_required"`
		ExactEvent148ApplicationBindingRequired      bool   `json:"exact_event148_application_binding_required"`
		FullAppliedCapacityRequestRequired           bool   `json:"full_applied_capacity_request_required"`
		ExternalOperationalAuthorizationRequired     bool   `json:"external_operational_authorization_required"`
		IndependentOperationalReviewRequired         bool   `json:"independent_operational_review_required"`
		CapacityUsableForInstallation                bool   `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized               bool   `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                 bool   `json:"production_capacity_authorized"`
		OperationalCapacityUseAuthorizedByGate       bool   `json:"operational_capacity_use_authorized_by_gate"`
		FilesystemMutationAuthorizedByGate           bool   `json:"filesystem_mutation_authorized_by_gate"`
		RuntimeActionAuthorizedByGate                bool   `json:"runtime_action_authorized_by_gate"`
		ValidationReceiptRequiredOnlyAfterValidation bool   `json:"validation_receipt_required_only_after_implementation_validation"`
		BoundFiles                                   map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event149 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event149-operational-capacity-request-contract.v1" || contract.Event != OperationalCapacityUseRequestEventNumber || contract.ParentEvent != OperationalCapacityUseRequestParentEventNumber {
		t.Fatal("unexpected Event149 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded || !contract.ValidatedEvent148ReceiptRequired || !contract.ExactEvent148ApplicationBindingRequired || !contract.FullAppliedCapacityRequestRequired || !contract.ExternalOperationalAuthorizationRequired || !contract.IndependentOperationalReviewRequired || !contract.ValidationReceiptRequiredOnlyAfterValidation {
		t.Fatal("Event149 contract development/request boundary is incomplete")
	}
	if contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized || contract.OperationalCapacityUseAuthorizedByGate || contract.FilesystemMutationAuthorizedByGate || contract.RuntimeActionAuthorizedByGate {
		t.Fatal("Event149 contract widened operational authority")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event149 contract opens safety boundary %s", name)
		}
	}
	if len(contract.BoundFiles) < 8 {
		t.Fatal("Event149 contract bound-file coverage is incomplete")
	}
	for relative, binding := range contract.BoundFiles {
		file := filepath.Join(root, filepath.FromSlash(relative))
		if _, err := os.Stat(file); err != nil {
			t.Fatalf("Event149 bound file %s is unavailable: %v", relative, err)
		}
		cmd := exec.Command("git", "-C", root, "hash-object", "--", relative)
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("hash Event149 bound file %s: %v", relative, err)
		}
		actual := string(out)
		if len(actual) < 40 || actual[:40] != binding.GitBlobSHA {
			t.Fatalf("Event149 bound blob mismatch for %s", relative)
		}
	}
}
