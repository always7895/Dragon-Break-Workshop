package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

func TestEvent147CapacitySettlementContractBindsExactDevelopmentFiles(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	raw, err := os.ReadFile(filepath.Join(root, "config", "event147-capacity-settlement-contract.json"))
	if err != nil {
		t.Fatalf("read Event147 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                 string `json:"schema_version"`
		Event                                         int    `json:"event"`
		ParentEvent                                   int    `json:"parent_event"`
		DevelopmentOnly                               bool   `json:"development_only"`
		PlanningOnly                                  bool   `json:"planning_only"`
		ValidatedEvent146ReceiptRequired              bool   `json:"validated_event146_post_delete_evidence_admission_receipt_required"`
		ExactEvent146AdmissionBindingRequired         bool   `json:"exact_event146_admission_binding_required"`
		StrictRawSettlementAdmissionRequired          bool   `json:"strict_raw_json_settlement_admission_required"`
		IndependentSettlementReviewRequired           bool   `json:"independent_settlement_authority_reviewer_required"`
		FullConfirmedReclaimSettlementRequired        bool   `json:"full_confirmed_reclaim_settlement_required"`
		DevelopmentCapacityCreditMayBeRecorded        bool   `json:"development_capacity_credit_may_be_recorded"`
		CapacityCreditUsableForInstallation           bool   `json:"capacity_credit_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                bool   `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityCreditAuthorized            bool   `json:"production_capacity_credit_authorized"`
		SeparateCapacityApplicationGateRequired       bool   `json:"separate_capacity_application_gate_required"`
		BoundFiles                                    map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event147 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event147-capacity-settlement-contract.v1" || contract.Event != CapacitySettlementEventNumber || contract.ParentEvent != CapacitySettlementParentEventNumber || !contract.DevelopmentOnly || !contract.PlanningOnly || !contract.ValidatedEvent146ReceiptRequired || !contract.ExactEvent146AdmissionBindingRequired || !contract.StrictRawSettlementAdmissionRequired || !contract.IndependentSettlementReviewRequired || !contract.FullConfirmedReclaimSettlementRequired || !contract.DevelopmentCapacityCreditMayBeRecorded || !contract.SeparateCapacityApplicationGateRequired {
		t.Fatal("unexpected Event147 contract identity or parent binding")
	}
	if contract.CapacityCreditUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityCreditAuthorized {
		t.Fatal("Event147 contract widened installation, runtime, or production capacity authority")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event147 contract opens safety boundary %s", name)
		}
	}
	if len(contract.BoundFiles) < 7 {
		t.Fatalf("Event147 contract bound-file coverage is incomplete: %d", len(contract.BoundFiles))
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		if !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("Event147 contract contains unsafe bound file %q", relative)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(relative)))
		if err != nil {
			t.Fatalf("read Event147 bound file %s: %v", relative, err)
		}
		if actual := gitBlobSHA1(data); actual != binding.GitBlobSHA {
			t.Fatalf("Event147 bound blob mismatch for %s", relative)
		}
	}
}
