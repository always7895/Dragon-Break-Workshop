package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

func TestEvent146PostDeleteEvidenceAdmissionContractBindsExactDevelopmentFiles(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	raw, err := os.ReadFile(filepath.Join(root, "config", "event146-post-delete-evidence-admission-contract.json"))
	if err != nil {
		t.Fatalf("read Event146 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                          string `json:"schema_version"`
		Event                                  int    `json:"event"`
		ParentEvent                            int    `json:"parent_event"`
		DevelopmentOnly                        bool   `json:"development_only"`
		PlanningOnly                           bool   `json:"planning_only"`
		ValidatedEvent145ReceiptRequired       bool   `json:"validated_event145_post_delete_evidence_request_receipt_required"`
		ExactEvent145RequestBindingRequired    bool   `json:"exact_event145_request_binding_required"`
		ExactEvent144ReconstructionRequired    bool   `json:"exact_event144_ledger_reconstruction_required"`
		StrictRawEvidenceAdmissionRequired     bool   `json:"strict_raw_json_evidence_admission_required"`
		IndependentObserverReviewerRequired    bool   `json:"independent_observer_reviewer_required"`
		SyntheticEvidenceAccepted              bool   `json:"synthetic_evidence_accepted"`
		RealExternalEvidenceAdmittedValidation bool   `json:"real_external_evidence_admitted_by_validation"`
		FilesystemObservationPerformedByGate   bool   `json:"filesystem_observation_performed_by_gate"`
		CapacityCreditAuthorizedByGate         bool   `json:"capacity_credit_authorized_by_gate"`
		SeparateCapacitySettlementRequired     bool   `json:"separate_capacity_settlement_required"`
		BoundFiles                             map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event146 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event146-post-delete-evidence-admission-contract.v1" || contract.Event != PostDeleteEvidenceAdmissionEventNumber || contract.ParentEvent != PostDeleteEvidenceAdmissionParentEventNumber || !contract.DevelopmentOnly || !contract.PlanningOnly || !contract.ValidatedEvent145ReceiptRequired || !contract.ExactEvent145RequestBindingRequired || !contract.ExactEvent144ReconstructionRequired || !contract.StrictRawEvidenceAdmissionRequired {
		t.Fatal("unexpected Event146 contract identity or parent binding")
	}
	if !contract.IndependentObserverReviewerRequired || contract.SyntheticEvidenceAccepted || contract.RealExternalEvidenceAdmittedValidation || contract.FilesystemObservationPerformedByGate || contract.CapacityCreditAuthorizedByGate || !contract.SeparateCapacitySettlementRequired {
		t.Fatal("Event146 contract widened evidence, observation, or capacity authority")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event146 contract opens safety boundary %s", name)
		}
	}
	if len(contract.BoundFiles) < 9 {
		t.Fatalf("Event146 contract bound-file coverage is incomplete: %d", len(contract.BoundFiles))
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		if !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("Event146 contract contains unsafe bound file %q", relative)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(relative)))
		if err != nil {
			t.Fatalf("read Event146 bound file %s: %v", relative, err)
		}
		if actual := gitBlobSHA1(data); actual != binding.GitBlobSHA {
			t.Fatalf("Event146 bound blob mismatch for %s", relative)
		}
	}
}
