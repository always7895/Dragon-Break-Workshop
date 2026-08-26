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

type runtimeEvidenceHandoffContractFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type runtimeEvidenceHandoffPublicReleaseBoundary struct {
	PublicSnapshotAuthorized                                    bool   `json:"public_snapshot_authorized"`
	CleanExportWithoutInheritedGitHistoryRequiredBeforeSnapshot bool   `json:"clean_export_without_inherited_git_history_required_before_future_public_snapshot"`
	RequiredPrivacyCheck                                        string `json:"required_privacy_check"`
	PrivacyOrSecretFindingFailsClosed                           bool   `json:"privacy_or_secret_finding_fails_closed"`
}

type runtimeEvidenceHandoffContract struct {
	SchemaVersion                                   string                                        `json:"schema_version"`
	Event                                           int                                           `json:"event"`
	ParentEvent                                     int                                           `json:"parent_event"`
	DevelopmentOnly                                 bool                                          `json:"development_only"`
	ProposalOnly                                    bool                                          `json:"proposal_only"`
	ValidatedDevelopmentPlanningBundleReceiptNeeded bool                                          `json:"validated_development_planning_bundle_receipt_required"`
	ExactDevelopmentBundleIdentityRequired          bool                                          `json:"exact_development_bundle_identity_required"`
	ExactCanaryProposalIdentityRequired             bool                                          `json:"exact_canary_proposal_identity_required"`
	ExactBundleToCanaryBindingRequired              bool                                          `json:"exact_bundle_to_canary_binding_required"`
	ExactCandidateIdentityAndReviewBindingRequired  bool                                          `json:"exact_candidate_identity_and_review_binding_required"`
	CompleteCandidateCoverageRequired               bool                                          `json:"complete_candidate_coverage_required"`
	CompleteObservationRequirementCoverageRequired  bool                                          `json:"complete_observation_requirement_coverage_required"`
	FutureLocalRuntimeEvidenceRequired              bool                                          `json:"future_local_runtime_evidence_required"`
	RuntimeEvidenceCollectedByThisSubgate           bool                                          `json:"runtime_evidence_collected_by_this_subgate"`
	EvidenceCollectionAuthorizedByThisSubgate       bool                                          `json:"evidence_collection_authorized_by_this_subgate"`
	RealRuntimeCapacityClaimed                      bool                                          `json:"real_runtime_capacity_claimed"`
	SyntheticCapacityQualificationClaimed           bool                                          `json:"synthetic_capacity_qualification_claimed"`
	StrictRawJSONCLIAdmissionRequired               bool                                          `json:"strict_raw_json_cli_admission_required"`
	DeterministicInputOrderIndependenceRequired     bool                                          `json:"deterministic_input_order_independence_required"`
	ExpectedFutureEvidencePacketSchemaVersion       string                                        `json:"expected_future_evidence_packet_schema_version"`
	RequiredPackage                                 string                                        `json:"required_package"`
	RequiredCLI                                     string                                        `json:"required_cli"`
	RequiredTests                                   []string                                      `json:"required_tests"`
	PublicReleaseBoundary                           runtimeEvidenceHandoffPublicReleaseBoundary   `json:"public_release_boundary"`
	SafetyBoundary                                  map[string]bool                               `json:"safety_boundary"`
	BoundFiles                                      map[string]runtimeEvidenceHandoffContractFile `json:"bound_files"`
}

func TestRuntimeEvidenceHandoffContractBindings(t *testing.T) {
	root := filepath.Join("..", "..")
	path := filepath.Join(root, "config", "event142-runtime-evidence-handoff-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read runtime evidence handoff contract: %v", err)
	}
	var contract runtimeEvidenceHandoffContract
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(&contract); err != nil {
		t.Fatalf("decode runtime evidence handoff contract: %v", err)
	}
	if contract.SchemaVersion != "modops.event142-runtime-evidence-handoff-contract.v1" || contract.Event != 142 || contract.ParentEvent != 141 {
		t.Fatalf("unexpected runtime evidence handoff contract identity: %#v", contract)
	}
	if !contract.DevelopmentOnly || !contract.ProposalOnly || !contract.ValidatedDevelopmentPlanningBundleReceiptNeeded {
		t.Fatalf("validated development prerequisite drift: %#v", contract)
	}
	if !contract.ExactDevelopmentBundleIdentityRequired || !contract.ExactCanaryProposalIdentityRequired || !contract.ExactBundleToCanaryBindingRequired || !contract.ExactCandidateIdentityAndReviewBindingRequired || !contract.CompleteCandidateCoverageRequired || !contract.CompleteObservationRequirementCoverageRequired {
		t.Fatalf("identity/evidence/coverage requirements are incomplete: %#v", contract)
	}
	if !contract.FutureLocalRuntimeEvidenceRequired || contract.RuntimeEvidenceCollectedByThisSubgate || contract.EvidenceCollectionAuthorizedByThisSubgate || contract.RealRuntimeCapacityClaimed || contract.SyntheticCapacityQualificationClaimed {
		t.Fatalf("execution-neutral evidence boundary drift: %#v", contract)
	}
	if !contract.StrictRawJSONCLIAdmissionRequired || !contract.DeterministicInputOrderIndependenceRequired || contract.ExpectedFutureEvidencePacketSchemaVersion != FutureRuntimeEvidencePacketSchemaVersion {
		t.Fatalf("strict/deterministic future-evidence requirements are incomplete: %#v", contract)
	}
	if contract.RequiredPackage != "./internal/modexpansion" || contract.RequiredCLI != "./cmd/modops-event142-runtime-evidence-handoff" {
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
		"TestRuntimeEvidenceHandoffAcceptsExactValidatedDevelopmentBundle",
		"TestRuntimeEvidenceHandoffContractBindings",
		"TestRuntimeEvidenceHandoffIsDeterministicAcrossCandidateOrder",
		"TestRuntimeEvidenceHandoffRejectsCanaryBindingDrift",
		"TestRuntimeEvidenceHandoffRejectsCanaryIdentityDrift",
		"TestRuntimeEvidenceHandoffRejectsCandidateReviewBindingDrift",
		"TestRuntimeEvidenceHandoffRejectsCollectedRuntimeEvidence",
		"TestRuntimeEvidenceHandoffRejectsDevelopmentBundleIdentityDrift",
		"TestRuntimeEvidenceHandoffRejectsExecutionAuthority",
	}
	actualTests := append([]string(nil), contract.RequiredTests...)
	sort.Strings(actualTests)
	if !equalRuntimeEvidenceHandoffStrings(actualTests, expectedTests) {
		t.Fatalf("required test set drift:\nactual=%#v\nexpected=%#v", actualTests, expectedTests)
	}

	expectedFiles := []string{
		"cmd/modops-event142-runtime-evidence-handoff/main.go",
		"config/event142-development-planning-bundle-contract.json",
		"config/event142-development-planning-bundle-validation-receipt.json",
		"config/event142-runtime-evidence-handoff-policy.json",
		"internal/modexpansion/runtime_evidence_handoff.go",
		"internal/modexpansion/runtime_evidence_handoff_contract_test.go",
		"internal/modexpansion/runtime_evidence_handoff_test.go",
	}
	actualFiles := make([]string, 0, len(contract.BoundFiles))
	for file := range contract.BoundFiles {
		actualFiles = append(actualFiles, file)
	}
	sort.Strings(actualFiles)
	if !equalRuntimeEvidenceHandoffStrings(actualFiles, expectedFiles) {
		t.Fatalf("bound file set drift:\nactual=%#v\nexpected=%#v", actualFiles, expectedFiles)
	}
	for _, file := range expectedFiles {
		if filepath.IsAbs(file) || strings.HasPrefix(filepath.ToSlash(file), "../") {
			t.Fatalf("unsafe contract-bound path %q", file)
		}
		expected := contract.BoundFiles[file].GitBlobSHA
		if !validRuntimeEvidenceHandoffGitBlobSHA(expected) {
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

func validRuntimeEvidenceHandoffGitBlobSHA(value string) bool {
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

func equalRuntimeEvidenceHandoffStrings(left, right []string) bool {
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
