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

type runtimeEvidenceCaptureAuthorizationContractFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type runtimeEvidenceCaptureAuthorizationContract struct {
	SchemaVersion                                  string                                                     `json:"schema_version"`
	Event                                          int                                                        `json:"event"`
	ParentEvent                                    int                                                        `json:"parent_event"`
	DevelopmentOnly                                bool                                                       `json:"development_only"`
	StructuralAdmissionOnly                        bool                                                       `json:"structural_admission_only"`
	SyntheticValidationFixtureOnly                 bool                                                       `json:"synthetic_validation_fixture_only"`
	ValidatedCaptureRequestReceiptRequired         bool                                                       `json:"validated_capture_request_receipt_required"`
	ExactCaptureRequestReconstructionRequired      bool                                                       `json:"exact_capture_request_reconstruction_required"`
	CompleteObservationRequirementCoverageRequired bool                                                       `json:"complete_observation_requirement_coverage_required"`
	AuthorizationScope                             string                                                     `json:"authorization_scope"`
	AuthorizationTTLSecondsMax                     int64                                                      `json:"authorization_ttl_seconds_max"`
	SeparateLocalExecutionGateRequired             bool                                                       `json:"separate_local_execution_gate_required"`
	CaptureAuthorizedByThisSubgate                 bool                                                       `json:"capture_authorized_by_this_subgate"`
	CollectorExecutionAuthorizedByThisSubgate      bool                                                       `json:"collector_execution_authorized_by_this_subgate"`
	LocalRuntimeObservationAuthorizedByThisSubgate bool                                                       `json:"local_runtime_observation_authorized_by_this_subgate"`
	RealRuntimeQualificationEstablished            bool                                                       `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed                     bool                                                       `json:"real_runtime_capacity_claimed"`
	StrictRawJSONCLIAdmissionRequired              bool                                                       `json:"strict_raw_json_cli_admission_required"`
	DeterministicInputOrderIndependenceRequired    bool                                                       `json:"deterministic_input_order_independence_required"`
	RequiredPackage                                string                                                     `json:"required_package"`
	RequiredCLI                                    string                                                     `json:"required_cli"`
	RequiredTests                                  []string                                                   `json:"required_tests"`
	PublicReleaseBoundary                          map[string]json.RawMessage                                 `json:"public_release_boundary"`
	SafetyBoundary                                 map[string]bool                                            `json:"safety_boundary"`
	BoundFiles                                     map[string]runtimeEvidenceCaptureAuthorizationContractFile `json:"bound_files"`
}

func TestRuntimeEvidenceCaptureAuthorizationContractBindings(t *testing.T) {
	root := filepath.Join("..", "..")
	path := filepath.Join(root, "config", "event142-runtime-evidence-capture-authorization-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read runtime evidence capture authorization contract: %v", err)
	}
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	var contract runtimeEvidenceCaptureAuthorizationContract
	if err := decoder.Decode(&contract); err != nil {
		t.Fatalf("decode runtime evidence capture authorization contract: %v", err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); err != io.EOF {
		t.Fatalf("unexpected trailing contract JSON")
	}

	if contract.SchemaVersion != "modops.event142-runtime-evidence-capture-authorization-contract.v1" || contract.Event != 142 || contract.ParentEvent != 141 {
		t.Fatalf("unexpected runtime evidence capture authorization contract identity")
	}
	if !contract.DevelopmentOnly || !contract.StructuralAdmissionOnly || !contract.SyntheticValidationFixtureOnly || !contract.ValidatedCaptureRequestReceiptRequired || !contract.ExactCaptureRequestReconstructionRequired || !contract.CompleteObservationRequirementCoverageRequired || !contract.SeparateLocalExecutionGateRequired || !contract.StrictRawJSONCLIAdmissionRequired || !contract.DeterministicInputOrderIndependenceRequired {
		t.Fatalf("required fail-closed authorization contract flag is false")
	}
	if contract.AuthorizationScope != RuntimeEvidenceCaptureAuthorizationScopeReadOnlyObserver {
		t.Fatalf("authorization scope drift")
	}
	if contract.AuthorizationTTLSecondsMax != maxRuntimeEvidenceCaptureAuthorizationTTLSeconds {
		t.Fatalf("authorization TTL bound drift")
	}
	if contract.CaptureAuthorizedByThisSubgate || contract.CollectorExecutionAuthorizedByThisSubgate || contract.LocalRuntimeObservationAuthorizedByThisSubgate || contract.RealRuntimeQualificationEstablished || contract.RealRuntimeCapacityClaimed {
		t.Fatalf("authorization contract opened execution or runtime qualification authority")
	}
	if contract.RequiredPackage != "./internal/modexpansion" || contract.RequiredCLI != "./cmd/modops-event142-runtime-evidence-capture-authorization" {
		t.Fatalf("unexpected required package or CLI")
	}

	expectedTests := []string{
		"TestRuntimeEvidenceCaptureAuthorizationContractBindings",
		"TestRuntimeEvidenceCaptureAuthorizationEvidenceAdmitsStructureWithoutExecutionAuthority",
		"TestRuntimeEvidenceCaptureAuthorizationEvidenceIsDeterministicAcrossObservationOrder",
		"TestRuntimeEvidenceCaptureAuthorizationEvidenceRejectsAuthorizationIdentityDrift",
		"TestRuntimeEvidenceCaptureAuthorizationEvidenceRejectsCaptureRequestDrift",
		"TestRuntimeEvidenceCaptureAuthorizationEvidenceRejectsOverlongOrInvalidWindow",
		"TestRuntimeEvidenceCaptureAuthorizationEvidenceRejectsPrivilegedScope",
		"TestRuntimeEvidenceCaptureAuthorizationEvidenceRequiresExactObservationScope",
	}
	actualTests := append([]string(nil), contract.RequiredTests...)
	sort.Strings(actualTests)
	if !equalRuntimeEvidenceCaptureAuthorizationStrings(actualTests, expectedTests) {
		t.Fatalf("required test set drift:\nactual=%#v\nexpected=%#v", actualTests, expectedTests)
	}

	if rawBoolCaptureAuthorization(t, contract.PublicReleaseBoundary, "public_snapshot_authorized") || !rawBoolCaptureAuthorization(t, contract.PublicReleaseBoundary, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") || rawStringCaptureAuthorization(t, contract.PublicReleaseBoundary, "required_privacy_check") != "scripts/check_public_privacy.py" || !rawBoolCaptureAuthorization(t, contract.PublicReleaseBoundary, "privacy_or_secret_finding_fails_closed") {
		t.Fatalf("public-release privacy boundary drift")
	}
	for name, value := range contract.SafetyBoundary {
		if value {
			t.Fatalf("safety boundary %q is open", name)
		}
	}

	expectedFiles := []string{
		"cmd/modops-event142-runtime-evidence-capture-authorization/main.go",
		"config/event142-runtime-evidence-capture-authorization-policy.json",
		"config/event142-runtime-evidence-capture-request-contract.json",
		"config/event142-runtime-evidence-capture-request-validation-receipt.json",
		"internal/modexpansion/runtime_evidence_capture_authorization.go",
		"internal/modexpansion/runtime_evidence_capture_authorization_contract_test.go",
		"internal/modexpansion/runtime_evidence_capture_authorization_test.go",
	}
	actualFiles := make([]string, 0, len(contract.BoundFiles))
	for file := range contract.BoundFiles {
		actualFiles = append(actualFiles, file)
	}
	sort.Strings(actualFiles)
	if !equalRuntimeEvidenceCaptureAuthorizationStrings(actualFiles, expectedFiles) {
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

func rawBoolCaptureAuthorization(t *testing.T, values map[string]json.RawMessage, key string) bool {
	t.Helper()
	var value bool
	raw, ok := values[key]
	if !ok || json.Unmarshal(raw, &value) != nil {
		t.Fatalf("invalid boolean field %q", key)
	}
	return value
}

func rawStringCaptureAuthorization(t *testing.T, values map[string]json.RawMessage, key string) string {
	t.Helper()
	var value string
	raw, ok := values[key]
	if !ok || json.Unmarshal(raw, &value) != nil {
		t.Fatalf("invalid string field %q", key)
	}
	return value
}

func equalRuntimeEvidenceCaptureAuthorizationStrings(left, right []string) bool {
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
