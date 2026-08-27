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
		SchemaVersion                                   string `json:"schema_version"`
		Event                                           int    `json:"event"`
		ParentEvent                                     int    `json:"parent_event"`
		DevelopmentOnly                                 bool   `json:"development_only"`
		PlanningOnly                                    bool   `json:"planning_only"`
		ProductionScopeIncluded                         bool   `json:"production_scope_included"`
		ValidatedEvent149ReceiptRequired                bool   `json:"validated_event149_operational_capacity_request_receipt_required"`
		ExactEvent149RequestBindingRequired             bool   `json:"exact_event149_request_binding_required"`
		ExactEvent148ApplicationIdentityBindingRequired bool   `json:"exact_event148_application_identity_binding_required"`
		ExactEvent148AppliedCapacityBindingRequired     bool   `json:"exact_event148_applied_capacity_binding_required"`
		ExactEvent148ApplicationReconstructionRequired  bool   `json:"exact_event148_application_reconstruction_required"`
		UpstreamRequestApplicationEvidenceReuseRejected bool   `json:"upstream_request_application_evidence_reuse_rejected"`
		FullRequestedCapacityAuthorizationRequired      bool   `json:"full_requested_capacity_authorization_required"`
		IndependentAuthorizationReviewRequired          bool   `json:"independent_authorization_review_required"`
		SyntheticEvidenceAccepted                       bool   `json:"synthetic_authorization_evidence_accepted"`
		RevokedEvidenceAccepted                         bool   `json:"revoked_authorization_evidence_accepted"`
		OperationalCapacityUseAuthorizedByGate          bool   `json:"operational_capacity_use_authorized_by_gate"`
		CapacityUsableForInstallation                   bool   `json:"capacity_usable_for_installation"`
		RuntimeCapacityClaimAuthorized                  bool   `json:"runtime_capacity_claim_authorized"`
		ProductionCapacityAuthorized                    bool   `json:"production_capacity_authorized"`
		SeparateOperationalCapacityUseGateRequired      bool   `json:"separate_operational_capacity_use_gate_required"`
		ValidationReceiptRequiredOnlyAfterValidation    bool   `json:"validation_receipt_required_only_after_implementation_validation"`
		RequiredValidationRequest                       string `json:"required_validation_request"`
		BoundFiles                                      map[string]struct {
			GitBlobSHA string `json:"git_blob_sha"`
		} `json:"bound_files"`
		PublicReleaseBoundary struct {
			PublicSnapshotAuthorized                                       bool   `json:"public_snapshot_authorized"`
			CleanExportWithoutInheritedHistoryRequiredBeforeFutureSnapshot bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
			RequiredPrivacyCheck                                           string `json:"required_privacy_check"`
			PrivacyOrSecretFindingFailsClosed                              bool   `json:"privacy_or_secret_finding_fails_closed"`
		} `json:"public_release_boundary"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event150 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event150-operational-capacity-authorization-contract.v1" || contract.Event != OperationalCapacityAuthorizationEventNumber || contract.ParentEvent != OperationalCapacityAuthorizationParentEventNumber {
		t.Fatal("unexpected Event150 contract identity")
	}
	if !contract.DevelopmentOnly ||
		!contract.PlanningOnly ||
		contract.ProductionScopeIncluded ||
		!contract.ValidatedEvent149ReceiptRequired ||
		!contract.ExactEvent149RequestBindingRequired ||
		!contract.ExactEvent148ApplicationIdentityBindingRequired ||
		!contract.ExactEvent148AppliedCapacityBindingRequired ||
		!contract.ExactEvent148ApplicationReconstructionRequired ||
		!contract.UpstreamRequestApplicationEvidenceReuseRejected ||
		!contract.FullRequestedCapacityAuthorizationRequired ||
		!contract.IndependentAuthorizationReviewRequired ||
		contract.SyntheticEvidenceAccepted ||
		contract.RevokedEvidenceAccepted ||
		!contract.SeparateOperationalCapacityUseGateRequired ||
		!contract.ValidationReceiptRequiredOnlyAfterValidation {
		t.Fatal("Event150 contract development/evidence boundary is incomplete")
	}
	if contract.OperationalCapacityUseAuthorizedByGate || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized {
		t.Fatal("Event150 contract widened operational authority")
	}
	if contract.RequiredValidationRequest != "validation/checkpoints/event150-operational-capacity-authorization-v1.json" {
		t.Fatal("Event150 contract validation-request path drifted")
	}
	public := contract.PublicReleaseBoundary
	if public.PublicSnapshotAuthorized ||
		!public.CleanExportWithoutInheritedHistoryRequiredBeforeFutureSnapshot ||
		public.RequiredPrivacyCheck != "scripts/check_public_privacy.py" ||
		!public.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event150 contract public-release boundary is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event150 contract opens safety boundary %s", name)
		}
	}
	if len(contract.BoundFiles) < 12 {
		t.Fatal("Event150 contract bound-file coverage is incomplete")
	}
	for _, required := range []string{
		"internal/retentionplan/operational_capacity_authorization.go",
		"internal/retentionplan/operational_capacity_authorization_test.go",
		"internal/retentionplan/operational_capacity_authorization_contract_test.go",
		"internal/retentionplan/operational_capacity_authorization_receipt_test.go",
		"internal/retentionplan/operational_capacity_request.go",
		"config/event149-operational-capacity-request-validation-receipt.json",
		"config/event148-capacity-application-validation-receipt.json",
	} {
		if _, ok := contract.BoundFiles[required]; !ok {
			t.Fatalf("Event150 contract is missing required bound file %s", required)
		}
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
