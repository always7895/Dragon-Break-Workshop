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

type runtimeEvidenceCaptureRequestContractFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type runtimeEvidenceCaptureRequestContract struct {
	SchemaVersion                                  string                                               `json:"schema_version"`
	Event                                          int                                                  `json:"event"`
	ParentEvent                                    int                                                  `json:"parent_event"`
	DevelopmentOnly                                bool                                                 `json:"development_only"`
	ProposalOnly                                   bool                                                 `json:"proposal_only"`
	ValidatedCollectorContractReceiptRequired      bool                                                 `json:"validated_collector_contract_receipt_required"`
	ExactUpstreamReconstructionRequired            bool                                                 `json:"exact_upstream_reconstruction_required"`
	CompleteObservationRequirementCoverageRequired bool                                                 `json:"complete_observation_requirement_coverage_required"`
	LocalWindowsEvidenceRequired                   bool                                                 `json:"local_windows_evidence_required"`
	SeparateLocalAuthorizationEvidenceRequired     bool                                                 `json:"separate_local_authorization_evidence_required"`
	CaptureAuthorizedByThisSubgate                 bool                                                 `json:"capture_authorized_by_this_subgate"`
	CollectorExecutionAuthorizedByThisSubgate      bool                                                 `json:"collector_execution_authorized_by_this_subgate"`
	LocalRuntimeObservationAuthorizedByThisSubgate bool                                                 `json:"local_runtime_observation_authorized_by_this_subgate"`
	RealRuntimeQualificationEstablished            bool                                                 `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed                     bool                                                 `json:"real_runtime_capacity_claimed"`
	StrictRawJSONCLIAdmissionRequired               bool                                                 `json:"strict_raw_json_cli_admission_required"`
	DeterministicInputOrderIndependenceRequired    bool                                                 `json:"deterministic_input_order_independence_required"`
	RequiredPackage                                string                                               `json:"required_package"`
	RequiredCLI                                    string                                               `json:"required_cli"`
	RequiredTests                                  []string                                             `json:"required_tests"`
	PublicReleaseBoundary                          map[string]json.RawMessage                           `json:"public_release_boundary"`
	SafetyBoundary                                 map[string]bool                                      `json:"safety_boundary"`
	BoundFiles                                     map[string]runtimeEvidenceCaptureRequestContractFile `json:"bound_files"`
}

func TestRuntimeEvidenceCaptureRequestContractBindings(t *testing.T) {
	root := filepath.Join("..", "..")
	path := filepath.Join(root, "config", "event142-runtime-evidence-capture-request-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read runtime evidence capture request contract: %v", err)
	}
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	var contract runtimeEvidenceCaptureRequestContract
	if err := decoder.Decode(&contract); err != nil {
		t.Fatalf("decode runtime evidence capture request contract: %v", err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); err != io.EOF {
		t.Fatalf("unexpected trailing contract JSON")
	}

	if contract.SchemaVersion != "modops.event142-runtime-evidence-capture-request-contract.v1" || contract.Event != 142 || contract.ParentEvent != 141 {
		t.Fatalf("unexpected runtime evidence capture request contract identity")
	}
	if !contract.DevelopmentOnly || !contract.ProposalOnly || !contract.ValidatedCollectorContractReceiptRequired || !contract.ExactUpstreamReconstructionRequired || !contract.CompleteObservationRequirementCoverageRequired || !contract.LocalWindowsEvidenceRequired || !contract.SeparateLocalAuthorizationEvidenceRequired || !contract.StrictRawJSONCLIAdmissionRequired || !contract.DeterministicInputOrderIndependenceRequired {
		t.Fatalf("required fail-closed capture-request contract flag is false")
	}
	if contract.CaptureAuthorizedByThisSubgate || contract.CollectorExecutionAuthorizedByThisSubgate || contract.LocalRuntimeObservationAuthorizedByThisSubgate || contract.RealRuntimeQualificationEstablished || contract.RealRuntimeCapacityClaimed {
		t.Fatalf("capture-request contract opened runtime authority")
	}
	if contract.RequiredPackage != "./internal/modexpansion" || contract.RequiredCLI != "./cmd/modops-event142-runtime-evidence-capture-request" {
		t.Fatalf("unexpected required package or CLI")
	}

	expectedTests := []string{
		"TestRuntimeEvidenceCaptureRequestBuildsDeterministicUnauthorizedHandoff",
		"TestRuntimeEvidenceCaptureRequestContractBindings",
		"TestRuntimeEvidenceCaptureRequestIsDeterministicAcrossInputOrder",
		"TestRuntimeEvidenceCaptureRequestRejectsCollectorAdmissionDrift",
		"TestRuntimeEvidenceCaptureRequestRejectsCollectorProvenanceDrift",
		"TestRuntimeEvidenceCaptureRequestRequiresExactObservationCoverage",
	}
	actualTests := append([]string(nil), contract.RequiredTests...)
	sort.Strings(actualTests)
	if !equalRuntimeEvidenceCaptureRequestStrings(actualTests, expectedTests) {
		t.Fatalf("required test set drift:\nactual=%#v\nexpected=%#v", actualTests, expectedTests)
	}

	if rawBoolCaptureRequest(t, contract.PublicReleaseBoundary, "public_snapshot_authorized") || !rawBoolCaptureRequest(t, contract.PublicReleaseBoundary, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") || rawStringCaptureRequest(t, contract.PublicReleaseBoundary, "required_privacy_check") != "scripts/check_public_privacy.py" || !rawBoolCaptureRequest(t, contract.PublicReleaseBoundary, "privacy_or_secret_finding_fails_closed") {
		t.Fatalf("public-release privacy boundary drift")
	}
	for name, value := range contract.SafetyBoundary {
		if value {
			t.Fatalf("safety boundary %q is open", name)
		}
	}

	expectedFiles := []string{
		"cmd/modops-event142-runtime-evidence-capture-request/main.go",
		"config/event142-runtime-evidence-capture-request-policy.json",
		"config/event142-runtime-evidence-collector-contract-validation-receipt.json",
		"config/event142-runtime-evidence-collector-contract.json",
		"internal/modexpansion/runtime_evidence_capture_request.go",
		"internal/modexpansion/runtime_evidence_capture_request_contract_test.go",
		"internal/modexpansion/runtime_evidence_capture_request_test.go",
	}
	actualFiles := make([]string, 0, len(contract.BoundFiles))
	for file := range contract.BoundFiles {
		actualFiles = append(actualFiles, file)
	}
	sort.Strings(actualFiles)
	if !equalRuntimeEvidenceCaptureRequestStrings(actualFiles, expectedFiles) {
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

func rawBoolCaptureRequest(t *testing.T, values map[string]json.RawMessage, key string) bool {
	t.Helper()
	var value bool
	raw, ok := values[key]
	if !ok || json.Unmarshal(raw, &value) != nil {
		t.Fatalf("invalid boolean field %q", key)
	}
	return value
}

func rawStringCaptureRequest(t *testing.T, values map[string]json.RawMessage, key string) string {
	t.Helper()
	var value string
	raw, ok := values[key]
	if !ok || json.Unmarshal(raw, &value) != nil {
		t.Fatalf("invalid string field %q", key)
	}
	return value
}

func equalRuntimeEvidenceCaptureRequestStrings(left, right []string) bool {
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
