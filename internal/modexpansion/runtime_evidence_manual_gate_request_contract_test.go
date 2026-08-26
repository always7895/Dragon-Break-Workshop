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

type runtimeEvidenceManualGateRequestContractFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type runtimeEvidenceManualGateRequestContract struct {
	SchemaVersion                                      string                                                `json:"schema_version"`
	Event                                              int                                                   `json:"event"`
	ParentEvent                                        int                                                   `json:"parent_event"`
	DevelopmentOnly                                    bool                                                  `json:"development_only"`
	ExecutionNeutralOnly                               bool                                                  `json:"execution_neutral_only"`
	ValidatedManualCaptureBundleReceiptRequired        bool                                                  `json:"validated_manual_capture_bundle_receipt_required"`
	ExactManualCaptureBundleReconstructionRequired     bool                                                  `json:"exact_manual_capture_bundle_reconstruction_required"`
	CompleteBlockedObservationAccountingRequired       bool                                                  `json:"complete_blocked_observation_accounting_required"`
	MinimumRequiredLocalCapabilityScopeOnly            bool                                                  `json:"minimum_required_local_capability_scope_only"`
	SeparateExplicitHumanAuthorizationRequired         bool                                                  `json:"separate_explicit_human_authorization_required"`
	AuthorizationDecisionOnly                          bool                                                  `json:"authorization_decision_only"`
	CaptureAttemptAuthorized                           bool                                                  `json:"capture_attempt_authorized"`
	ExecutionInstructionEmissionAuthorized             bool                                                  `json:"execution_instruction_emission_authorized"`
	CollectorExecutionAuthorized                       bool                                                  `json:"collector_execution_authorized"`
	ManualOperatorRuntimeActionAuthorized              bool                                                  `json:"manual_operator_runtime_action_authorized"`
	FilesystemWriteAuthorized                          bool                                                  `json:"filesystem_write_authorized"`
	ModActivationAuthorized                            bool                                                  `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                            bool                                                  `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized                           bool                                                  `json:"load_order_apply_authorized"`
	CloudAutomaticInvocationAuthorized                 bool                                                  `json:"cloud_automatic_invocation_authorized"`
	RealRuntimeQualificationEstablished                bool                                                  `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed                         bool                                                  `json:"real_runtime_capacity_claimed"`
	StrictRawJSONCLIAdmissionRequired                  bool                                                  `json:"strict_raw_json_cli_admission_required"`
	DeterministicOutputRequired                        bool                                                  `json:"deterministic_output_required"`
	CurrentRequiredObservationCount                    int                                                   `json:"current_required_observation_count"`
	CurrentManualRuntimeActionRequired                 bool                                                  `json:"current_manual_runtime_action_required"`
	CurrentCandidateActivationRequired                 bool                                                  `json:"current_candidate_activation_required"`
	CurrentFilesystemMutationRequired                  bool                                                  `json:"current_filesystem_mutation_required"`
	CurrentNetworkRequired                             bool                                                  `json:"current_network_required"`
	RequiredPackage                                    string                                                `json:"required_package"`
	RequiredCLI                                        string                                                `json:"required_cli"`
	RequiredTests                                      []string                                              `json:"required_tests"`
	PublicReleaseBoundary                              map[string]json.RawMessage                            `json:"public_release_boundary"`
	SafetyBoundary                                     map[string]bool                                       `json:"safety_boundary"`
	BoundFiles                                         map[string]runtimeEvidenceManualGateRequestContractFile `json:"bound_files"`
}

func TestRuntimeEvidenceManualGateRequestContractBindings(t *testing.T) {
	root := filepath.Join("..", "..")
	path := filepath.Join(root, "config", "event142-manual-local-runtime-gate-request-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read manual local runtime gate request contract: %v", err)
	}
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	var contract runtimeEvidenceManualGateRequestContract
	if err := decoder.Decode(&contract); err != nil {
		t.Fatalf("decode manual local runtime gate request contract: %v", err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); err != io.EOF {
		t.Fatalf("unexpected trailing contract JSON")
	}

	if contract.SchemaVersion != "modops.event142-manual-local-runtime-gate-request-contract.v1" || contract.Event != 142 || contract.ParentEvent != 141 {
		t.Fatalf("unexpected manual local runtime gate request contract identity")
	}
	if !contract.DevelopmentOnly || !contract.ExecutionNeutralOnly || !contract.ValidatedManualCaptureBundleReceiptRequired || !contract.ExactManualCaptureBundleReconstructionRequired || !contract.CompleteBlockedObservationAccountingRequired || !contract.MinimumRequiredLocalCapabilityScopeOnly || !contract.SeparateExplicitHumanAuthorizationRequired || !contract.AuthorizationDecisionOnly || !contract.StrictRawJSONCLIAdmissionRequired || !contract.DeterministicOutputRequired {
		t.Fatalf("required fail-closed manual gate request contract flag is false")
	}
	if contract.CaptureAttemptAuthorized || contract.ExecutionInstructionEmissionAuthorized || contract.CollectorExecutionAuthorized || contract.ManualOperatorRuntimeActionAuthorized || contract.FilesystemWriteAuthorized || contract.ModActivationAuthorized || contract.LOOTExecutionAuthorized || contract.LoadOrderApplyAuthorized || contract.CloudAutomaticInvocationAuthorized || contract.RealRuntimeQualificationEstablished || contract.RealRuntimeCapacityClaimed {
		t.Fatalf("manual gate request contract opened execution or qualification authority")
	}
	if contract.CurrentRequiredObservationCount != 5 || !contract.CurrentManualRuntimeActionRequired || !contract.CurrentCandidateActivationRequired || !contract.CurrentFilesystemMutationRequired || contract.CurrentNetworkRequired {
		t.Fatalf("current minimum required local capability scope drift")
	}
	if contract.RequiredPackage != "./internal/modexpansion" || contract.RequiredCLI != "./cmd/modops-event142-manual-local-runtime-gate-request" {
		t.Fatalf("unexpected required package or CLI")
	}

	expectedTests := []string{
		"TestRuntimeEvidenceManualGateRequestContractBindings",
		"TestRuntimeEvidenceManualGateRequestDerivesMinimumBlockedScopeWithoutAuthority",
		"TestRuntimeEvidenceManualGateRequestIsDeterministic",
		"TestRuntimeEvidenceManualGateRequestRejectsCaptureBundleDrift",
		"TestRuntimeEvidenceManualGateRequestRejectsUnexpectedNetworkRequirement",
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
		"cmd/modops-event142-manual-local-runtime-gate-request/main.go",
		"config/event142-manual-local-evidence-capture-bundle-contract.json",
		"config/event142-manual-local-evidence-capture-bundle-validation-receipt.json",
		"config/event142-manual-local-runtime-gate-request-policy.json",
		"internal/modexpansion/runtime_evidence_manual_gate_request.go",
		"internal/modexpansion/runtime_evidence_manual_gate_request_contract_test.go",
		"internal/modexpansion/runtime_evidence_manual_gate_request_test.go",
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
