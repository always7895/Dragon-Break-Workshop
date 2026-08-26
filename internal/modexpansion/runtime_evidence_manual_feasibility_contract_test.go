package modexpansion

import (
	"encoding/json"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"testing"
)

type runtimeEvidenceManualFeasibilityContractFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type runtimeEvidenceManualFeasibilityContract struct {
	SchemaVersion                                     string                                                  `json:"schema_version"`
	Event                                             int                                                     `json:"event"`
	ParentEvent                                       int                                                     `json:"parent_event"`
	DevelopmentOnly                                   bool                                                    `json:"development_only"`
	ExecutionNeutralOnly                              bool                                                    `json:"execution_neutral_only"`
	ValidatedLocalRuntimeQualificationReceiptRequired bool                                                    `json:"validated_local_runtime_qualification_receipt_required"`
	ExactHandoffReconstructionRequired                bool                                                    `json:"exact_handoff_reconstruction_required"`
	ExactCollectorProvenanceBindingRequired           bool                                                    `json:"exact_collector_provenance_binding_required"`
	ExactCaptureRequestReconstructionRequired         bool                                                    `json:"exact_capture_request_reconstruction_required"`
	ExactAuthorizationAdmissionReconstructionRequired bool                                                    `json:"exact_authorization_admission_reconstruction_required"`
	CompleteObservationRequirementAccountingRequired  bool                                                    `json:"complete_observation_requirement_accounting_required"`
	KnownObservationTaxonomyOnly                      bool                                                    `json:"known_observation_taxonomy_only"`
	StandingBoundaryFeasibilityRequiredBeforeCapture  bool                                                    `json:"standing_boundary_feasibility_required_before_capture"`
	BlockedObservationPreventsCaptureReady            bool                                                    `json:"blocked_observation_prevents_capture_ready"`
	CollectorBehaviorMustRemainReadOnly               bool                                                    `json:"collector_behavior_must_remain_read_only"`
	CaptureReadyExpectedUnderStandingBoundary         bool                                                    `json:"capture_ready_expected_under_standing_boundary"`
	RealRuntimeQualificationEstablished               bool                                                    `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed                        bool                                                    `json:"real_runtime_capacity_claimed"`
	StrictRawJSONCLIAdmissionRequired                 bool                                                    `json:"strict_raw_json_cli_admission_required"`
	DeterministicInputOrderIndependenceRequired       bool                                                    `json:"deterministic_input_order_independence_required"`
	RequiredPackage                                   string                                                  `json:"required_package"`
	RequiredCLI                                       string                                                  `json:"required_cli"`
	RequiredObservationRequirements                   []string                                                `json:"required_observation_requirements"`
	RequiredEvidenceSources                           []string                                                `json:"required_evidence_sources"`
	RequiredBlockerCodes                              []string                                                `json:"required_blocker_codes"`
	RequiredTests                                     []string                                                `json:"required_tests"`
	PublicReleaseBoundary                             map[string]json.RawMessage                              `json:"public_release_boundary"`
	SafetyBoundary                                    map[string]bool                                         `json:"safety_boundary"`
	BoundFiles                                        map[string]runtimeEvidenceManualFeasibilityContractFile `json:"bound_files"`
}

func TestRuntimeEvidenceManualFeasibilityContractBindings(t *testing.T) {
	root := filepath.Join("..", "..")
	path := filepath.Join(root, "config", "event142-manual-local-evidence-feasibility-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read manual local evidence feasibility contract: %v", err)
	}
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	var contract runtimeEvidenceManualFeasibilityContract
	if err := decoder.Decode(&contract); err != nil {
		t.Fatalf("decode manual local evidence feasibility contract: %v", err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); err != io.EOF {
		t.Fatalf("unexpected trailing contract JSON")
	}

	if contract.SchemaVersion != "modops.event142-manual-local-evidence-feasibility-contract.v1" || contract.Event != 142 || contract.ParentEvent != 141 {
		t.Fatalf("unexpected manual local evidence feasibility contract identity")
	}
	if !contract.DevelopmentOnly || !contract.ExecutionNeutralOnly || !contract.ValidatedLocalRuntimeQualificationReceiptRequired || !contract.ExactHandoffReconstructionRequired || !contract.ExactCollectorProvenanceBindingRequired || !contract.ExactCaptureRequestReconstructionRequired || !contract.ExactAuthorizationAdmissionReconstructionRequired || !contract.CompleteObservationRequirementAccountingRequired || !contract.KnownObservationTaxonomyOnly || !contract.StandingBoundaryFeasibilityRequiredBeforeCapture || !contract.BlockedObservationPreventsCaptureReady || !contract.CollectorBehaviorMustRemainReadOnly || !contract.StrictRawJSONCLIAdmissionRequired || !contract.DeterministicInputOrderIndependenceRequired {
		t.Fatalf("required fail-closed feasibility contract flag is false")
	}
	if contract.CaptureReadyExpectedUnderStandingBoundary || contract.RealRuntimeQualificationEstablished || contract.RealRuntimeCapacityClaimed {
		t.Fatalf("feasibility contract incorrectly claims capture readiness or runtime qualification")
	}
	if contract.RequiredPackage != "./internal/modexpansion" || contract.RequiredCLI != "./cmd/modops-event142-manual-local-evidence-feasibility" {
		t.Fatalf("unexpected required package or CLI")
	}

	expectedObservations := append([]string(nil), requiredCanaryObservationRequirements...)
	sort.Strings(expectedObservations)
	actualObservations := append([]string(nil), contract.RequiredObservationRequirements...)
	sort.Strings(actualObservations)
	if !equalRuntimeEvidenceManualFeasibilityStrings(actualObservations, expectedObservations) {
		t.Fatalf("required observation taxonomy drift:\nactual=%#v\nexpected=%#v", actualObservations, expectedObservations)
	}
	expectedSources := []string{
		RuntimeEvidenceSourceManualReviewedExport,
		RuntimeEvidenceSourceManualRuntimeCanary,
		RuntimeEvidenceSourceReadOnlyOSObserver,
	}
	sort.Strings(expectedSources)
	actualSources := append([]string(nil), contract.RequiredEvidenceSources...)
	sort.Strings(actualSources)
	if !equalRuntimeEvidenceManualFeasibilityStrings(actualSources, expectedSources) {
		t.Fatalf("required evidence source taxonomy drift:\nactual=%#v\nexpected=%#v", actualSources, expectedSources)
	}
	expectedBlockers := []string{
		RuntimeEvidenceBlockerStandingFilesystem,
		RuntimeEvidenceBlockerStandingModActivation,
		RuntimeEvidenceBlockerStandingRuntimeAction,
	}
	sort.Strings(expectedBlockers)
	actualBlockers := append([]string(nil), contract.RequiredBlockerCodes...)
	sort.Strings(actualBlockers)
	if !equalRuntimeEvidenceManualFeasibilityStrings(actualBlockers, expectedBlockers) {
		t.Fatalf("required blocker taxonomy drift:\nactual=%#v\nexpected=%#v", actualBlockers, expectedBlockers)
	}

	expectedTests := []string{
		"TestRuntimeEvidenceManualFeasibilityBundleAccountsFilesystemMutationRequirements",
		"TestRuntimeEvidenceManualFeasibilityBundleFailsClosedUnderStandingBoundary",
		"TestRuntimeEvidenceManualFeasibilityBundleIsDeterministicAcrossObservationOrder",
		"TestRuntimeEvidenceManualFeasibilityBundleRejectsAuthorizationAdmissionDrift",
		"TestRuntimeEvidenceManualFeasibilityBundleRejectsCaptureRequestDrift",
		"TestRuntimeEvidenceManualFeasibilityBundleRejectsUnknownObservationRequirement",
		"TestRuntimeEvidenceManualFeasibilityContractBindings",
	}
	actualTests := append([]string(nil), contract.RequiredTests...)
	sort.Strings(actualTests)
	if !equalRuntimeEvidenceManualFeasibilityStrings(actualTests, expectedTests) {
		t.Fatalf("required test set drift:\nactual=%#v\nexpected=%#v", actualTests, expectedTests)
	}

	if rawBoolManualFeasibility(t, contract.PublicReleaseBoundary, "public_snapshot_authorized") || !rawBoolManualFeasibility(t, contract.PublicReleaseBoundary, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") || rawStringManualFeasibility(t, contract.PublicReleaseBoundary, "required_privacy_check") != "scripts/check_public_privacy.py" || !rawBoolManualFeasibility(t, contract.PublicReleaseBoundary, "privacy_or_secret_finding_fails_closed") {
		t.Fatalf("public-release privacy boundary drift")
	}
	for name, value := range contract.SafetyBoundary {
		if value {
			t.Fatalf("safety boundary %q is open", name)
		}
	}

	expectedFiles := []string{
		"cmd/modops-event142-manual-local-evidence-feasibility/main.go",
		"config/event142-local-runtime-evidence-qualification-contract.json",
		"config/event142-local-runtime-evidence-qualification-validation-receipt.json",
		"config/event142-manual-local-evidence-feasibility-policy.json",
		"internal/modexpansion/runtime_evidence_manual_feasibility.go",
		"internal/modexpansion/runtime_evidence_manual_feasibility_contract_test.go",
		"internal/modexpansion/runtime_evidence_manual_feasibility_test.go",
	}
	actualFiles := make([]string, 0, len(contract.BoundFiles))
	for file := range contract.BoundFiles {
		actualFiles = append(actualFiles, file)
	}
	sort.Strings(actualFiles)
	if !equalRuntimeEvidenceManualFeasibilityStrings(actualFiles, expectedFiles) {
		t.Fatalf("bound file set drift:\nactual=%#v\nexpected=%#v", actualFiles, expectedFiles)
	}
	for _, file := range expectedFiles {
		if filepath.IsAbs(file) || strings.HasPrefix(filepath.ToSlash(file), "../") {
			t.Fatalf("unsafe contract-bound path %q", file)
		}
		expected := contract.BoundFiles[file].GitBlobSHA
		if !validRuntimeEvidenceCollectorGitBlobSHA(expected) {
			t.Fatalf("invalid expected Git blob identity for %q", file)
		}
		cmd := exec.Command("git", "hash-object", "--", file)
		cmd.Dir = root
		output, err := cmd.Output()
		if err != nil {
			t.Fatalf("hash contract-bound file %q: %v", file, err)
		}
		if actual := strings.TrimSpace(string(output)); actual != expected {
			t.Fatalf("contract-bound file identity drift for %q", file)
		}
	}
}

func rawBoolManualFeasibility(t *testing.T, values map[string]json.RawMessage, key string) bool {
	t.Helper()
	var value bool
	raw, ok := values[key]
	if !ok || json.Unmarshal(raw, &value) != nil {
		t.Fatalf("invalid boolean field %q", key)
	}
	return value
}

func rawStringManualFeasibility(t *testing.T, values map[string]json.RawMessage, key string) string {
	t.Helper()
	var value string
	raw, ok := values[key]
	if !ok || json.Unmarshal(raw, &value) != nil {
		t.Fatalf("invalid string field %q", key)
	}
	return value
}

func equalRuntimeEvidenceManualFeasibilityStrings(left, right []string) bool {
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
