package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

func TestEvent148CapacityApplicationContractBindsExactDevelopmentFiles(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	raw, err := os.ReadFile(filepath.Join(root, "config", "event148-capacity-application-contract.json"))
	if err != nil {
		t.Fatalf("read Event148 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                               string `json:"schema_version"`
		Event                                       int    `json:"event"`
		ParentEvent                                 int    `json:"parent_event"`
		DevelopmentOnly                             bool   `json:"development_only"`
		PlanningOnly                                bool   `json:"planning_only"`
		ValidatedEvent147ReceiptRequired            bool   `json:"validated_event147_capacity_settlement_receipt_required"`
		ExactEvent147SettlementBindingRequired      bool   `json:"exact_event147_settlement_binding_required"`
		StrictRawApplicationAdmissionRequired       bool   `json:"strict_raw_json_application_admission_required"`
		FullCreditApplicationRequired               bool   `json:"full_settled_credit_application_required"`
		DevelopmentPlanningApplicationMayBeRecorded bool   `json:"development_planning_application_may_be_recorded"`
		CapacityUsableForInstallation               bool   `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized              bool   `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                bool   `json:"production_capacity_authorized"`
		FurtherOperationalGateRequired              bool   `json:"further_operational_capacity_gate_required"`
		BoundFiles                                  map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event148 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event148-capacity-application-contract.v1" || contract.Event != CapacityApplicationEventNumber || contract.ParentEvent != CapacityApplicationParentEventNumber || !contract.DevelopmentOnly || !contract.PlanningOnly || !contract.ValidatedEvent147ReceiptRequired || !contract.ExactEvent147SettlementBindingRequired || !contract.StrictRawApplicationAdmissionRequired || !contract.FullCreditApplicationRequired || !contract.DevelopmentPlanningApplicationMayBeRecorded || !contract.FurtherOperationalGateRequired {
		t.Fatal("unexpected Event148 contract identity or parent binding")
	}
	if contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized {
		t.Fatal("Event148 contract widened operational capacity authority")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event148 contract opens safety boundary %s", name)
		}
	}
	if len(contract.BoundFiles) < 7 {
		t.Fatalf("Event148 contract bound-file coverage is incomplete: %d", len(contract.BoundFiles))
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		if !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("Event148 contract contains unsafe bound file %q", relative)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(relative)))
		if err != nil {
			t.Fatalf("read Event148 bound file %s: %v", relative, err)
		}
		if actual := gitBlobSHA1(data); actual != binding.GitBlobSHA {
			t.Fatalf("Event148 bound blob mismatch for %s", relative)
		}
	}
}
