package modexpansion

import (
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"testing"
)

type runtimeEvidencePacketAdmissionContractFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type runtimeEvidencePacketAdmissionPublicReleaseBoundary struct {
	PublicSnapshotAuthorized                                    bool   `json:"public_snapshot_authorized"`
	CleanExportWithoutInheritedGitHistoryRequiredBeforeSnapshot bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
	RequiredPrivacyCheck                                        string `json:"required_privacy_check"`
	PrivacyOrSecretFindingFailsClosed                           bool   `json:"privacy_or_secret_finding_fails_closed"`
}

type runtimeEvidencePacketAdmissionContract struct {
	SchemaVersion                                    string                                               `json:"schema_version"`
	Event                                            int                                                  `json:"event"`
	ParentEvent                                      int                                                  `json:"parent_event"`
	DevelopmentOnly                                  bool                                                 `json:"development_only"`
	ProposalOnly                                     bool                                                 `json:"proposal_only"`
	ValidatedRuntimeEvidenceHandoffReceiptRequired   bool                                                 `json:"validated_runtime_evidence_handoff_receipt_required"`
	ExactHandoffIdentityRequired                     bool                                                 `json:"exact_handoff_identity_required"`
	ExactPacketToHandoffBindingRequired              bool                                                 `json:"exact_packet_to_handoff_binding_required"`
	ExactCandidateIdentityAndReviewBindingRequired   bool                                                 `json:"exact_candidate_identity_and_review_binding_required"`
	CompleteCandidateCoverageRequired                bool                                                 `json:"complete_candidate_coverage_required"`
	CompleteObservationRequirementCoverageRequired   bool                                                 `json:"complete_observation_requirement_coverage_required"`
	BoundedEvidenceMetadataRequired                  bool                                                 `json:"bounded_evidence_metadata_required"`
	TrustedCompleteFreshObservationMetadataRequired  bool                                                 `json:"trusted_complete_fresh_observation_metadata_required"`
	FailedOrUnavailablePreservedWithoutQualification bool                                                 `json:"failed_or_unavailable_observation_preserved_without_qualification"`
	SyntheticFixtureStructuralAdmissionAllowed       bool                                                 `json:"synthetic_fixture_structural_admission_allowed"`
	SyntheticFixtureRuntimeQualificationAllowed      bool                                                 `json:"synthetic_fixture_runtime_qualification_allowed"`
	LocalRuntimeCaptureDeclarationIsNotVerification  bool                                                 `json:"local_runtime_capture_declaration_is_not_verification"`
	CollectorAuthorizationVerifiedByThisSubgate      bool                                                 `json:"collector_authorization_verified_by_this_subgate"`
	RuntimeEvidenceCollectedByThisSubgate            bool                                                 `json:"runtime_evidence_collected_by_this_subgate"`
	RealRuntimeQualificationEstablished              bool                                                 `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed                       bool                                                 `json:"real_runtime_capacity_claimed"`
	StrictRawJSONCLIAdmissionRequired                bool                                                 `json:"strict_raw_json_cli_admission_required"`
	DeterministicInputOrderIndependenceRequired      bool                                                 `json:"deterministic_input_order_independence_required"`
	RequiredPackage                                  string                                               `json:"required_package"`
	RequiredCLI                                      string                                               `json:"required_cli"`
	RequiredTests                                    []string                                             `json:"required_tests"`
	PublicReleaseBoundary                            runtimeEvidencePacketAdmissionPublicReleaseBoundary  `json:"public_release_boundary"`
	SafetyBoundary                                   map[string]bool                                      `json:"safety_boundary"`
	BoundFiles                                       map[string]runtimeEvidencePacketAdmissionContractFile `json:"bound_files"`
}

func TestRuntimeEvidencePacketAdmissionContractBindings(t *testing.T) {
	root := filepath.Join("..", "..")
	path := filepath.Join(root, "config", "event142-runtime-evidence-packet-admission-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read runtime evidence packet admission contract: %v", err)
	}
	var contract runtimeEvidencePacketAdmissionContract
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&contract); err != nil {
		t.Fatalf("decode runtime evidence packet admission contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event142-runtime-evidence-packet-admission-contract.v1" || contract.Event != 142 || contract.ParentEvent != 141 {
		t.Fatalf("unexpected packet admission contract identity: %#v", contract)
	}
	if !contract.DevelopmentOnly || !contract.ProposalOnly || !contract.ValidatedRuntimeEvidenceHandoffReceiptRequired {
		t.Fatalf("validated handoff prerequisite drift: %#v", contract)
	}
	if !contract.ExactHandoffIdentityRequired || !contract.ExactPacketToHandoffBindingRequired || !contract.ExactCandidateIdentityAndReviewBindingRequired || !contract.CompleteCandidateCoverageRequired || !contract.CompleteObservationRequirementCoverageRequired {
		t.Fatalf("identity/coverage requirements are incomplete: %#v", contract)
	}
	if !contract.BoundedEvidenceMetadataRequired || !contract.TrustedCompleteFreshObservationMetadataRequired || !contract.FailedOrUnavailablePreservedWithoutQualification {
		t.Fatalf("evidence fail-closed requirements are incomplete: %#v", contract)
	}
	if !contract.SyntheticFixtureStructuralAdmissionAllowed || contract.SyntheticFixtureRuntimeQualificationAllowed || !contract.LocalRuntimeCaptureDeclarationIsNotVerification || contract.CollectorAuthorizationVerifiedByThisSubgate || contract.RuntimeEvidenceCollectedByThisSubgate || contract.RealRuntimeQualificationEstablished || contract.RealRuntimeCapacityClaimed {
		t.Fatalf("runtime qualification boundary drift: %#v", contract)
	}
	if !contract.StrictRawJSONCLIAdmissionRequired || !contract.DeterministicInputOrderIndependenceRequired {
		t.Fatalf("strict deterministic admission requirements are incomplete: %#v", contract)
	}
	if contract.RequiredPackage != "./internal/modexpansion" || contract.RequiredCLI != "./cmd/modops-event142-runtime-evidence-packet-admission" {
		t.Fatalf("unexpected required package/CLI: %#v", contract)
	}
	if contract.PublicReleaseBoundary.PublicSnapshotAuthorized || !contract.PublicReleaseBoundary.CleanExportWithoutInheritedGitHistoryRequiredBeforeSnapshot || contract.PublicReleaseBoundary.RequiredPrivacyCheck != "scripts/check_public_privacy.py" || !contract.PublicReleaseBoundary.PrivacyOrSecretFindingFailsClosed {
		t.Fatalf("public-release privacy boundary drift: %#v", contract.PublicReleaseBoundary)
	}
	for name, value := range contract.SafetyBoundary {
		if value {
			t.Fatalf("safety boundary %q is open", name)
		}
	}

	expectedTests := []string{
		"TestRuntimeEvidencePacketAdmissionAcceptsSyntheticStructureWithoutQualification",
		"TestRuntimeEvidencePacketAdmissionContractBindings",
		"TestRuntimeEvidencePacketAdmissionIsDeterministicAcrossInputOrder",
		"TestRuntimeEvidencePacketAdmissionPreservesFailedObservationWithoutQualification",
		"TestRuntimeEvidencePacketAdmissionRejectsCandidateCoverageDrift",
		"TestRuntimeEvidencePacketAdmissionRejectsHandoffIdentityDrift",
		"TestRuntimeEvidencePacketAdmissionRejectsObservationCoverageDrift",
		"TestRuntimeEvidencePacketAdmissionRejectsPacketBindingDrift",
		"TestRuntimeEvidencePacketAdmissionRejectsStaleObservation",
	}
	actualTests := append([]string(nil), contract.RequiredTests...)
	sort.Strings(actualTests)
	if !equalRuntimeEvidencePacketAdmissionStrings(actualTests, expectedTests) {
		t.Fatalf("required test set drift:\nactual=%#v\nexpected=%#v", actualTests, expectedTests)
	}

	expectedFiles := []string{
		"cmd/modops-event142-runtime-evidence-packet-admission/main.go",
		"config/event142-runtime-evidence-handoff-contract.json",
		"config/event142-runtime-evidence-handoff-validation-receipt.json",
		"config/event142-runtime-evidence-packet-admission-policy.json",
		"internal/modexpansion/runtime_evidence_packet.go",
		"internal/modexpansion/runtime_evidence_packet_contract_test.go",
		"internal/modexpansion/runtime_evidence_packet_test.go",
	}
	actualFiles := make([]string, 0, len(contract.BoundFiles))
	for file := range contract.BoundFiles {
		actualFiles = append(actualFiles, file)
	}
	sort.Strings(actualFiles)
	if !equalRuntimeEvidencePacketAdmissionStrings(actualFiles, expectedFiles) {
		t.Fatalf("bound file set drift:\nactual=%#v\nexpected=%#v", actualFiles, expectedFiles)
	}
	for _, file := range expectedFiles {
		if filepath.IsAbs(file) || strings.HasPrefix(filepath.ToSlash(file), "../") {
			t.Fatalf("unsafe contract-bound path %q", file)
		}
		expected := contract.BoundFiles[file].GitBlobSHA
		if !validRuntimeEvidencePacketAdmissionGitBlobSHA(expected) {
			t.Fatalf("invalid expected Git blob identity for %q", file)
		}
		cmd := exec.Command("git", "hash-object", "--", file)
		cmd.Dir = root
		output, err := cmd.Output()
		if err != nil {
			t.Fatalf("hash contract-bound file %q: %v", file, err)
		}
		actual := strings.TrimSpace(string(output))
		if actual != expected {
			t.Fatalf("contract-bound file identity drift for %q", file)
		}
	}
}

func validRuntimeEvidencePacketAdmissionGitBlobSHA(value string) bool {
	if len(value) != 40 {
		return false
	}
	for _, r := range value {
		if !((r >= '0' && r <= '9') || (r >= 'a' && r <= 'f')) {
			return false
		}
	}
	return true
}

func equalRuntimeEvidencePacketAdmissionStrings(left, right []string) bool {
	if len(left) != len(right) {
		return false
	}
	for index := range left {
		if left[index] != right[index] {
			return false
		}
	}
	return true
}
