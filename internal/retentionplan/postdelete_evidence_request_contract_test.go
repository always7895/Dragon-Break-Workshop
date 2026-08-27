package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

func TestEvent145PostDeleteEvidenceRequestContractBindsExactDevelopmentFiles(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	raw, err := os.ReadFile(filepath.Join(root, "config", "event145-post-delete-evidence-request-contract.json"))
	if err != nil {
		t.Fatalf("read Event145 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                         string `json:"schema_version"`
		Event                                 int    `json:"event"`
		ParentEvent                           int    `json:"parent_event"`
		DevelopmentOnly                       bool   `json:"development_only"`
		PlanningOnly                          bool   `json:"planning_only"`
		ValidatedEvent144ReceiptRequired      bool   `json:"validated_event144_deferred_reclaim_receipt_required"`
		ExactEvent144LedgerBindingRequired    bool   `json:"exact_event144_ledger_identity_required"`
		ExternalDeletionEvidenceRequired      bool   `json:"external_deletion_evidence_required"`
		IndependentReviewRequired             bool   `json:"independent_review_required"`
		SyntheticEvidenceAccepted             bool   `json:"synthetic_evidence_accepted"`
		DeletionObservedByGate                bool   `json:"deletion_observed_by_gate"`
		FilesystemObservationPerformedByGate  bool   `json:"filesystem_observation_performed_by_gate"`
		CapacityCreditAuthorizedByGate        bool   `json:"capacity_credit_authorized_by_gate"`
		SeparateFutureEvidenceAdmissionNeeded bool   `json:"separate_future_evidence_admission_required"`
		BoundFiles                            map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event145 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event145-post-delete-evidence-request-contract.v1" || contract.Event != PostDeleteEvidenceEventNumber || contract.ParentEvent != PostDeleteEvidenceParentEventNumber || !contract.DevelopmentOnly || !contract.PlanningOnly || !contract.ValidatedEvent144ReceiptRequired || !contract.ExactEvent144LedgerBindingRequired {
		t.Fatal("unexpected Event145 contract identity")
	}
	if !contract.ExternalDeletionEvidenceRequired || !contract.IndependentReviewRequired || contract.SyntheticEvidenceAccepted || contract.DeletionObservedByGate || contract.FilesystemObservationPerformedByGate || contract.CapacityCreditAuthorizedByGate || !contract.SeparateFutureEvidenceAdmissionNeeded {
		t.Fatal("Event145 contract widened observation or capacity authority")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event145 contract opens safety boundary %s", name)
		}
	}
	if len(contract.BoundFiles) < 8 {
		t.Fatalf("Event145 contract bound-file coverage is incomplete: %d", len(contract.BoundFiles))
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		if !sha40.MatchString(binding.GitBlobSHA) || filepath.IsAbs(relative) || strings.HasPrefix(clean, "../") || strings.Contains(clean, "/../") || strings.Contains(clean, ":") {
			t.Fatalf("Event145 contract contains unsafe bound file %q", relative)
		}
		data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(relative)))
		if err != nil {
			t.Fatalf("read Event145 bound file %s: %v", relative, err)
		}
		if actual := gitBlobSHA1(data); actual != binding.GitBlobSHA {
			t.Fatalf("Event145 bound blob mismatch for %s", relative)
		}
	}
}
