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

func TestEvent151OperationalCapacityDevelopmentClosureContractBindings(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, "config", "event151-operational-capacity-development-closure-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read Event151 contract: %v", err)
	}
	var contract struct {
		SchemaVersion                                    string `json:"schema_version"`
		Event                                            int    `json:"event"`
		ParentEvent                                      int    `json:"parent_event"`
		DevelopmentOnly                                  bool   `json:"development_only"`
		PlanningOnly                                     bool   `json:"planning_only"`
		ProductionScopeIncluded                          bool   `json:"production_scope_included"`
		ValidatedEvent150ReceiptRequired                 bool   `json:"validated_event150_authorization_receipt_required"`
		ExactEvent150AdmissionBindingRequired            bool   `json:"exact_event150_authorization_admission_binding_required"`
		ExactEvent150ChainReconstructionRequired         bool   `json:"exact_event150_authorization_chain_reconstruction_required"`
		ExactEvent148ApplicationDocumentBindingRequired  bool   `json:"exact_event148_application_document_binding_required"`
		ExactEvent149RequestDocumentBindingRequired      bool   `json:"exact_event149_request_document_binding_required"`
		ExactEvent150EvidenceDocumentBindingRequired     bool   `json:"exact_event150_authorization_evidence_document_binding_required"`
		FullAuthorizedCapacityPreservationRequired       bool   `json:"full_authorized_capacity_preservation_required"`
		AuthorizationAdmissibilityPreservationRequired   bool   `json:"authorization_evidence_admissibility_preservation_required"`
		ExternalAuthorizationFreshnessExtendedByClosure  bool   `json:"external_authorization_freshness_extended_by_closure"`
		FreshOperationalAuthorizationRequiredBeforeUse   bool   `json:"fresh_operational_authorization_required_before_use"`
		ExplicitPolicyChangeRequiredBeforeOperationalUse bool   `json:"explicit_policy_change_required_before_operational_use"`
		SeparateOperationalCapacityUseGateRequired       bool   `json:"separate_operational_capacity_use_gate_required"`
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
			PublicSnapshotAuthorized                                       bool   `json:"public_snapshot_authorized"`
			CleanExportWithoutInheritedHistoryRequiredBeforeFutureSnapshot bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
			RequiredPrivacyCheck                                           string `json:"required_privacy_check"`
			PrivacyOrSecretFindingFailsClosed                              bool   `json:"privacy_or_secret_finding_fails_closed"`
		} `json:"public_release_boundary"`
		SafetyBoundary map[string]bool `json:"safety_boundary"`
	}
	if err := json.Unmarshal(raw, &contract); err != nil {
		t.Fatalf("decode Event151 contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event151-operational-capacity-development-closure-contract.v1" || contract.Event != OperationalCapacityDevelopmentClosureEventNumber || contract.ParentEvent != OperationalCapacityDevelopmentClosureParentEventNumber {
		t.Fatal("unexpected Event151 contract identity")
	}
	if !contract.DevelopmentOnly || !contract.PlanningOnly || contract.ProductionScopeIncluded ||
		!contract.ValidatedEvent150ReceiptRequired || !contract.ExactEvent150AdmissionBindingRequired || !contract.ExactEvent150ChainReconstructionRequired ||
		!contract.ExactEvent148ApplicationDocumentBindingRequired || !contract.ExactEvent149RequestDocumentBindingRequired || !contract.ExactEvent150EvidenceDocumentBindingRequired ||
		!contract.FullAuthorizedCapacityPreservationRequired || !contract.AuthorizationAdmissibilityPreservationRequired || contract.ExternalAuthorizationFreshnessExtendedByClosure ||
		!contract.FreshOperationalAuthorizationRequiredBeforeUse || !contract.ExplicitPolicyChangeRequiredBeforeOperationalUse || !contract.SeparateOperationalCapacityUseGateRequired ||
		!contract.ValidationReceiptRequiredOnlyAfterValidation {
		t.Fatal("Event151 contract fail-closed development closure boundary is incomplete")
	}
	if contract.OperationalCapacityUseAuthorized || contract.CapacityUsableForInstallation || contract.RuntimeCapacityClaimAuthorized || contract.ProductionCapacityAuthorized {
		t.Fatal("Event151 contract widened operational authority")
	}
	if contract.RequiredValidationRequest != "validation/checkpoints/event151-operational-capacity-development-closure-v1.json" {
		t.Fatal("Event151 contract validation-request path drifted")
	}
	public := contract.PublicReleaseBoundary
	if public.PublicSnapshotAuthorized || !public.CleanExportWithoutInheritedHistoryRequiredBeforeFutureSnapshot || public.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !public.PrivacyOrSecretFindingFailsClosed {
		t.Fatal("Event151 contract public-release boundary is incomplete")
	}
	for name, opened := range contract.SafetyBoundary {
		if opened {
			t.Fatalf("Event151 contract opens safety boundary %s", name)
		}
	}
	if len(contract.BoundFiles) < 12 {
		t.Fatal("Event151 contract bound-file coverage is incomplete")
	}
	for _, required := range []string{
		"internal/retentionplan/operational_capacity_development_closure.go",
		"internal/retentionplan/operational_capacity_development_closure_test.go",
		"internal/retentionplan/operational_capacity_development_closure_contract_test.go",
		"internal/retentionplan/operational_capacity_development_closure_receipt_test.go",
		"config/event151-operational-capacity-development-closure-policy.json",
		"validation/checkpoints/event151-operational-capacity-development-closure-v1.json",
		"config/event150-operational-capacity-authorization-validation-receipt.json",
		"internal/retentionplan/operational_capacity_authorization.go",
	} {
		if _, ok := contract.BoundFiles[required]; !ok {
			t.Fatalf("Event151 contract is missing required bound file %s", required)
		}
	}

	rootAbs, err := filepath.Abs(root)
	if err != nil {
		t.Fatalf("resolve Event151 repository root: %v", err)
	}
	sha40 := regexp.MustCompile(`^[0-9a-f]{40}$`)
	for relative, binding := range contract.BoundFiles {
		clean := filepath.ToSlash(relative)
		normalized := filepath.ToSlash(filepath.Clean(filepath.FromSlash(clean)))
		if !sha40.MatchString(binding.GitBlobSHA) ||
			relative == "" ||
			relative != clean ||
			clean == "." ||
			normalized != clean ||
			filepath.IsAbs(filepath.FromSlash(clean)) ||
			strings.Contains(clean, ":") {
			t.Fatalf("Event151 contract contains unsafe path or invalid Git blob identity: %q", relative)
		}

		file := filepath.Join(root, filepath.FromSlash(clean))
		resolved, err := filepath.EvalSymlinks(file)
		if err != nil {
			t.Fatalf("resolve Event151 bound file %s: %v", relative, err)
		}
		resolvedAbs, err := filepath.Abs(resolved)
		if err != nil {
			t.Fatalf("resolve absolute Event151 bound file %s: %v", relative, err)
		}
		relToRoot, err := filepath.Rel(rootAbs, resolvedAbs)
		if err != nil {
			t.Fatalf("relativize Event151 bound file %s: %v", relative, err)
		}
		relToRoot = filepath.ToSlash(relToRoot)
		if relToRoot == ".." || strings.HasPrefix(relToRoot, "../") {
			t.Fatalf("Event151 bound file escapes the repository: %s", relative)
		}

		info, err := os.Stat(resolvedAbs)
		if err != nil {
			t.Fatalf("stat Event151 bound file %s: %v", relative, err)
		}
		if !info.Mode().IsRegular() {
			t.Fatalf("Event151 bound path is not a regular file: %s", relative)
		}

		cmd := exec.Command("git", "-C", root, "hash-object", "--", clean)
		out, err := cmd.CombinedOutput()
		if err != nil {
			t.Fatalf("hash Event151 bound file %s: %v", relative, err)
		}
		if strings.TrimSpace(string(out)) != binding.GitBlobSHA {
			t.Fatalf("Event151 bound blob mismatch for %s", relative)
		}
	}
}
