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

type runtimeEvidenceLocalQualificationContractFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type runtimeEvidenceLocalQualificationContract struct {
	SchemaVersion                                          string                                                   `json:"schema_version"`
	Event                                                  int                                                      `json:"event"`
	ParentEvent                                            int                                                      `json:"parent_event"`
	DevelopmentOnly                                        bool                                                     `json:"development_only"`
	OfflineQualificationOnly                               bool                                                     `json:"offline_qualification_only"`
	ValidatedCollectorReceiptRequired                      bool                                                     `json:"validated_collector_receipt_required"`
	ValidatedPacketAdmissionReceiptRequired                bool                                                     `json:"validated_packet_admission_receipt_required"`
	ValidatedCaptureAuthorizationReceiptRequired           bool                                                     `json:"validated_capture_authorization_receipt_required"`
	ExactUpstreamReconstructionRequired                    bool                                                     `json:"exact_upstream_reconstruction_required"`
	ExactCollectorBinaryBindingRequired                    bool                                                     `json:"exact_collector_binary_binding_required"`
	NonSyntheticLocalExecutionAttestationRequired          bool                                                     `json:"non_synthetic_local_execution_attestation_required"`
	ManualLocalWindowsExecutionRequired                    bool                                                     `json:"manual_local_windows_execution_required"`
	CloudAutomaticInvocationForbidden                      bool                                                     `json:"cloud_automatic_invocation_forbidden"`
	ExactObservationScopeRequired                          bool                                                     `json:"exact_observation_scope_required"`
	ExecutionAuthorizationWindowRequired                   bool                                                     `json:"execution_authorization_window_required"`
	TrustedCompleteExecutionEvidenceRequired               bool                                                     `json:"trusted_complete_execution_evidence_required"`
	IndependentLocalReviewRequired                         bool                                                     `json:"independent_local_review_required"`
	FailedOrUnavailableObservationPreservedWithoutQualify  bool                                                     `json:"failed_or_unavailable_observation_preserved_without_qualification"`
	AllObservationsPassRequiredForRealRuntimeQualification bool                                                     `json:"all_observations_pass_required_for_real_runtime_qualification"`
	RealRuntimeCapacityClaimed                             bool                                                     `json:"real_runtime_capacity_claimed"`
	RuntimeActionsAuthorizedByThisSubgate                  bool                                                     `json:"runtime_actions_authorized_by_this_subgate"`
	StrictRawJSONCLIAdmissionRequired                      bool                                                     `json:"strict_raw_json_cli_admission_required"`
	DeterministicInputOrderIndependenceRequired            bool                                                     `json:"deterministic_input_order_independence_required"`
	RequiredPackage                                        string                                                   `json:"required_package"`
	RequiredCLI                                            string                                                   `json:"required_cli"`
	RequiredTests                                          []string                                                 `json:"required_tests"`
	PublicReleaseBoundary                                  map[string]json.RawMessage                               `json:"public_release_boundary"`
	SafetyBoundary                                         map[string]bool                                          `json:"safety_boundary"`
	BoundFiles                                             map[string]runtimeEvidenceLocalQualificationContractFile `json:"bound_files"`
}

func TestRuntimeEvidenceLocalQualificationContractBindings(t *testing.T) {
	root := filepath.Join("..", "..")
	path := filepath.Join(root, "config", "event142-local-runtime-evidence-qualification-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read local runtime evidence qualification contract: %v", err)
	}
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	var contract runtimeEvidenceLocalQualificationContract
	if err := decoder.Decode(&contract); err != nil {
		t.Fatalf("decode local runtime evidence qualification contract: %v", err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); err != io.EOF {
		t.Fatalf("unexpected trailing contract JSON")
	}

	if contract.SchemaVersion != "modops.event142-local-runtime-evidence-qualification-contract.v1" || contract.Event != 142 || contract.ParentEvent != 141 {
		t.Fatalf("unexpected local runtime evidence qualification contract identity")
	}
	if !contract.DevelopmentOnly || !contract.OfflineQualificationOnly || !contract.ValidatedCollectorReceiptRequired || !contract.ValidatedPacketAdmissionReceiptRequired || !contract.ValidatedCaptureAuthorizationReceiptRequired || !contract.ExactUpstreamReconstructionRequired || !contract.ExactCollectorBinaryBindingRequired || !contract.NonSyntheticLocalExecutionAttestationRequired || !contract.ManualLocalWindowsExecutionRequired || !contract.CloudAutomaticInvocationForbidden || !contract.ExactObservationScopeRequired || !contract.ExecutionAuthorizationWindowRequired || !contract.TrustedCompleteExecutionEvidenceRequired || !contract.IndependentLocalReviewRequired || !contract.FailedOrUnavailableObservationPreservedWithoutQualify || !contract.AllObservationsPassRequiredForRealRuntimeQualification || !contract.StrictRawJSONCLIAdmissionRequired || !contract.DeterministicInputOrderIndependenceRequired {
		t.Fatalf("required fail-closed local qualification contract flag is false")
	}
	if contract.RealRuntimeCapacityClaimed || contract.RuntimeActionsAuthorizedByThisSubgate {
		t.Fatalf("local qualification contract opened capacity or execution authority")
	}
	if contract.RequiredPackage != "./internal/modexpansion" || contract.RequiredCLI != "./cmd/modops-event142-local-runtime-evidence-qualify" {
		t.Fatalf("unexpected required package or CLI")
	}

	expectedTests := []string{
		"TestRuntimeEvidenceLocalQualificationAcceptsExactBoundedEvidenceWithoutActionAuthority",
		"TestRuntimeEvidenceLocalQualificationContractBindings",
		"TestRuntimeEvidenceLocalQualificationIsDeterministicAcrossInputOrder",
		"TestRuntimeEvidenceLocalQualificationPreservesFailedObservationWithoutQualification",
		"TestRuntimeEvidenceLocalQualificationRejectsAuthorizationAdmissionDrift",
		"TestRuntimeEvidenceLocalQualificationRejectsCollectorBindingDrift",
		"TestRuntimeEvidenceLocalQualificationRejectsExecutionOutsideAuthorizationWindow",
		"TestRuntimeEvidenceLocalQualificationRejectsForbiddenCollectorAction",
		"TestRuntimeEvidenceLocalQualificationRejectsNonLocalPacket",
		"TestRuntimeEvidenceLocalQualificationRejectsSyntheticExecutionAttestation",
	}
	actualTests := append([]string(nil), contract.RequiredTests...)
	sort.Strings(actualTests)
	if !equalRuntimeEvidenceLocalQualificationStrings(actualTests, expectedTests) {
		t.Fatalf("required test set drift:\nactual=%#v\nexpected=%#v", actualTests, expectedTests)
	}

	if rawBoolLocalQualification(t, contract.PublicReleaseBoundary, "public_snapshot_authorized") || !rawBoolLocalQualification(t, contract.PublicReleaseBoundary, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") || rawStringLocalQualification(t, contract.PublicReleaseBoundary, "required_privacy_check") != "scripts/check_public_privacy.py" || !rawBoolLocalQualification(t, contract.PublicReleaseBoundary, "privacy_or_secret_finding_fails_closed") {
		t.Fatalf("public-release privacy boundary drift")
	}
	for name, value := range contract.SafetyBoundary {
		if value {
			t.Fatalf("safety boundary %q is open", name)
		}
	}

	expectedFiles := []string{
		"cmd/modops-event142-local-runtime-evidence-qualify/main.go",
		"config/event142-local-runtime-evidence-qualification-policy.json",
		"config/event142-runtime-evidence-capture-authorization-contract.json",
		"config/event142-runtime-evidence-capture-authorization-validation-receipt.json",
		"config/event142-runtime-evidence-collector-contract-validation-receipt.json",
		"config/event142-runtime-evidence-packet-admission-contract.json",
		"config/event142-runtime-evidence-packet-admission-validation-receipt.json",
		"internal/modexpansion/runtime_evidence_local_qualification.go",
		"internal/modexpansion/runtime_evidence_local_qualification_contract_test.go",
		"internal/modexpansion/runtime_evidence_local_qualification_test.go",
	}
	actualFiles := make([]string, 0, len(contract.BoundFiles))
	for file := range contract.BoundFiles {
		actualFiles = append(actualFiles, file)
	}
	sort.Strings(actualFiles)
	if !equalRuntimeEvidenceLocalQualificationStrings(actualFiles, expectedFiles) {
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

func rawBoolLocalQualification(t *testing.T, values map[string]json.RawMessage, key string) bool {
	t.Helper()
	var value bool
	raw, ok := values[key]
	if !ok || json.Unmarshal(raw, &value) != nil {
		t.Fatalf("invalid boolean field %q", key)
	}
	return value
}

func rawStringLocalQualification(t *testing.T, values map[string]json.RawMessage, key string) string {
	t.Helper()
	var value string
	raw, ok := values[key]
	if !ok || json.Unmarshal(raw, &value) != nil {
		t.Fatalf("invalid string field %q", key)
	}
	return value
}

func equalRuntimeEvidenceLocalQualificationStrings(left, right []string) bool {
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
