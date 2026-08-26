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

type runtimeEvidenceQualificationBlockadeContractFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type runtimeEvidenceQualificationBlockadeContract struct {
	SchemaVersion                                     string                                                      `json:"schema_version"`
	Event                                             int                                                         `json:"event"`
	ParentEvent                                       int                                                         `json:"parent_event"`
	DevelopmentOnly                                   bool                                                        `json:"development_only"`
	ExecutionNeutralOnly                              bool                                                        `json:"execution_neutral_only"`
	ValidatedManualGateRequestReceiptRequired         bool                                                        `json:"validated_manual_gate_request_receipt_required"`
	ExactManualGateRequestReconstructionRequired      bool                                                        `json:"exact_manual_gate_request_reconstruction_required"`
	CompleteRequiredObservationAccountingRequired     bool                                                        `json:"complete_required_observation_accounting_required"`
	AllRequiredObservationsBlockedRequired            bool                                                        `json:"all_required_observations_must_remain_blocked_under_standing_boundary"`
	CompleteEvidenceRequiredForRuntimeQualification   bool                                                        `json:"complete_evidence_required_for_runtime_qualification"`
	PartialEvidenceMayQualify                         bool                                                        `json:"partial_evidence_may_qualify"`
	SyntheticSubstitutionMayQualify                   bool                                                        `json:"synthetic_substitution_may_qualify"`
	OfflineSubstitutionMayQualify                     bool                                                        `json:"offline_substitution_may_qualify"`
	ReadOnlyCollectorAloneMayQualify                  bool                                                        `json:"read_only_collector_alone_may_qualify"`
	StandingBoundarySatisfiable                       bool                                                        `json:"standing_boundary_satisfiable"`
	RuntimeQualificationPossible                      bool                                                        `json:"runtime_qualification_possible"`
	QualificationBlocked                              bool                                                        `json:"qualification_blocked"`
	ExplicitPolicyChangeRequired                      bool                                                        `json:"explicit_policy_change_required"`
	SeparateExecutionGateRequired                     bool                                                        `json:"separate_execution_gate_required"`
	NetworkRequired                                   bool                                                        `json:"network_required"`
	CaptureAttemptAuthorized                          bool                                                        `json:"capture_attempt_authorized"`
	ExecutionInstructionEmissionAuthorized            bool                                                        `json:"execution_instruction_emission_authorized"`
	CollectorExecutionAuthorized                      bool                                                        `json:"collector_execution_authorized"`
	ManualOperatorRuntimeActionAuthorized             bool                                                        `json:"manual_operator_runtime_action_authorized"`
	GameOrMO2ReadAuthorized                           bool                                                        `json:"game_or_mo2_read_authorized"`
	FilesystemWriteAuthorized                         bool                                                        `json:"filesystem_write_authorized"`
	ProviderCallsAuthorized                           bool                                                        `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                            bool                                                        `json:"network_calls_authorized"`
	ProcessTerminationAuthorized                      bool                                                        `json:"process_termination_authorized"`
	FormalProfileWriteAuthorized                      bool                                                        `json:"formal_profile_write_authorized"`
	ModActivationAuthorized                           bool                                                        `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                           bool                                                        `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized                          bool                                                        `json:"load_order_apply_authorized"`
	AutomaticReplacementAuthorized                    bool                                                        `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized                       bool                                                        `json:"automatic_deletion_authorized"`
	RuntimeSupervisorIntegrationAuthorized            bool                                                        `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocationAuthorized                bool                                                        `json:"cloud_automatic_invocation_authorized"`
	RealRuntimeQualificationEstablished               bool                                                        `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed                        bool                                                        `json:"real_runtime_capacity_claimed"`
	StrictRawJSONCLIAdmissionRequired                 bool                                                        `json:"strict_raw_json_cli_admission_required"`
	DeterministicOutputRequired                       bool                                                        `json:"deterministic_output_required"`
	CurrentRequiredObservationCount                   int                                                         `json:"current_required_observation_count"`
	CurrentStandingBoundaryBlockerCount               int                                                         `json:"current_standing_boundary_blocker_count"`
	CurrentRequiredCapabilityCount                    int                                                         `json:"current_required_capability_count"`
	RequiredPackage                                   string                                                      `json:"required_package"`
	RequiredCLI                                       string                                                      `json:"required_cli"`
	RequiredTests                                     []string                                                    `json:"required_tests"`
	PublicReleaseBoundary                             map[string]json.RawMessage                                  `json:"public_release_boundary"`
	SafetyBoundary                                    map[string]bool                                             `json:"safety_boundary"`
	BoundFiles                                        map[string]runtimeEvidenceQualificationBlockadeContractFile `json:"bound_files"`
}

func TestRuntimeEvidenceQualificationBlockadeContractBindings(t *testing.T) {
	root := filepath.Join("..", "..")
	path := filepath.Join(root, "config", "event142-runtime-evidence-qualification-blockade-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read runtime evidence qualification blockade contract: %v", err)
	}
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	var contract runtimeEvidenceQualificationBlockadeContract
	if err := decoder.Decode(&contract); err != nil {
		t.Fatalf("decode runtime evidence qualification blockade contract: %v", err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); err != io.EOF {
		t.Fatalf("unexpected trailing contract JSON")
	}

	if contract.SchemaVersion != "modops.event142-runtime-evidence-qualification-blockade-contract.v1" || contract.Event != 142 || contract.ParentEvent != 141 {
		t.Fatalf("unexpected runtime evidence qualification blockade contract identity")
	}
	if !contract.DevelopmentOnly || !contract.ExecutionNeutralOnly || !contract.ValidatedManualGateRequestReceiptRequired || !contract.ExactManualGateRequestReconstructionRequired || !contract.CompleteRequiredObservationAccountingRequired || !contract.AllRequiredObservationsBlockedRequired || !contract.CompleteEvidenceRequiredForRuntimeQualification || !contract.QualificationBlocked || !contract.ExplicitPolicyChangeRequired || !contract.SeparateExecutionGateRequired || !contract.StrictRawJSONCLIAdmissionRequired || !contract.DeterministicOutputRequired {
		t.Fatalf("required fail-closed qualification blockade contract flag is false")
	}
	if contract.PartialEvidenceMayQualify || contract.SyntheticSubstitutionMayQualify || contract.OfflineSubstitutionMayQualify || contract.ReadOnlyCollectorAloneMayQualify || contract.StandingBoundarySatisfiable || contract.RuntimeQualificationPossible || contract.NetworkRequired {
		t.Fatalf("qualification blockade contract admitted an invalid qualification path")
	}
	if contract.CaptureAttemptAuthorized || contract.ExecutionInstructionEmissionAuthorized || contract.CollectorExecutionAuthorized || contract.ManualOperatorRuntimeActionAuthorized || contract.GameOrMO2ReadAuthorized || contract.FilesystemWriteAuthorized || contract.ProviderCallsAuthorized || contract.NetworkCallsAuthorized || contract.ProcessTerminationAuthorized || contract.FormalProfileWriteAuthorized || contract.ModActivationAuthorized || contract.LOOTExecutionAuthorized || contract.LoadOrderApplyAuthorized || contract.AutomaticReplacementAuthorized || contract.AutomaticDeletionAuthorized || contract.RuntimeSupervisorIntegrationAuthorized || contract.CloudAutomaticInvocationAuthorized || contract.RealRuntimeQualificationEstablished || contract.RealRuntimeCapacityClaimed {
		t.Fatalf("qualification blockade contract opened execution or production authority")
	}
	if contract.CurrentRequiredObservationCount != 5 || contract.CurrentStandingBoundaryBlockerCount != 3 || contract.CurrentRequiredCapabilityCount != 3 {
		t.Fatalf("current qualification blockade scope drift")
	}
	if contract.RequiredPackage != "./internal/modexpansion" || contract.RequiredCLI != "./cmd/modops-event142-runtime-evidence-qualification-blockade" {
		t.Fatalf("unexpected required package or CLI")
	}

	expectedTests := []string{
		"TestRuntimeEvidenceQualificationBlockadeContractBindings",
		"TestRuntimeEvidenceQualificationBlockadeIsDeterministic",
		"TestRuntimeEvidenceQualificationBlockadeProvesNoQualificationPathUnderStandingBoundary",
		"TestRuntimeEvidenceQualificationBlockadeRejectsExecutionAuthorityDrift",
		"TestRuntimeEvidenceQualificationBlockadeRejectsGateRequestDrift",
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
		"cmd/modops-event142-runtime-evidence-qualification-blockade/main.go",
		"config/event142-manual-local-runtime-gate-request-contract.json",
		"config/event142-manual-local-runtime-gate-request-validation-receipt.json",
		"config/event142-runtime-evidence-qualification-blockade-policy.json",
		"internal/modexpansion/runtime_evidence_qualification_blockade.go",
		"internal/modexpansion/runtime_evidence_qualification_blockade_contract_test.go",
		"internal/modexpansion/runtime_evidence_qualification_blockade_test.go",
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
