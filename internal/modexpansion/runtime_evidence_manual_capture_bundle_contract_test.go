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

type runtimeEvidenceManualCaptureBundleContractFile struct {
	GitBlobSHA string `json:"git_blob_sha"`
}

type runtimeEvidenceManualCaptureBundleContract struct {
	SchemaVersion                                         string                                                     `json:"schema_version"`
	Event                                                 int                                                        `json:"event"`
	ParentEvent                                           int                                                        `json:"parent_event"`
	DevelopmentOnly                                       bool                                                       `json:"development_only"`
	ExecutionNeutralOnly                                  bool                                                       `json:"execution_neutral_only"`
	ValidatedManualFeasibilityReceiptRequired             bool                                                       `json:"validated_manual_feasibility_receipt_required"`
	ExactManualFeasibilityReconstructionRequired          bool                                                       `json:"exact_manual_feasibility_reconstruction_required"`
	CompleteObservationRequirementAccountingRequired      bool                                                       `json:"complete_observation_requirement_accounting_required"`
	KnownEvidenceSourceTaxonomyOnly                       bool                                                       `json:"known_evidence_source_taxonomy_only"`
	EvidenceSpecificationOnly                             bool                                                       `json:"evidence_specification_only"`
	EvidencePayloadIngestionAuthorized                    bool                                                       `json:"evidence_payload_ingestion_authorized"`
	ExecutionInstructionEmissionAuthorized                bool                                                       `json:"execution_instruction_emission_authorized"`
	CaptureAttemptAuthorized                              bool                                                       `json:"capture_attempt_authorized"`
	BlockedObservationPreventsCaptureAttempt              bool                                                       `json:"blocked_observation_prevents_capture_attempt"`
	SeparateLocalAuthorizationRequiredBeforeManualRuntime bool                                                       `json:"separate_local_authorization_required_before_any_manual_runtime_action"`
	CollectorBehaviorMustRemainReadOnly                   bool                                                       `json:"collector_behavior_must_remain_read_only"`
	PrivacyRedactionRequired                              bool                                                       `json:"privacy_redaction_required"`
	LocalPathSerializationForbidden                       bool                                                       `json:"local_path_serialization_forbidden"`
	HostIdentitySerializationForbidden                    bool                                                       `json:"host_identity_serialization_forbidden"`
	SecretMaterialForbidden                               bool                                                       `json:"secret_material_forbidden"`
	EvidenceDigestRequired                                bool                                                       `json:"evidence_digest_required"`
	EvidenceByteSizeRequired                              bool                                                       `json:"evidence_byte_size_required"`
	EvidenceTimestampRequired                             bool                                                       `json:"evidence_timestamp_required"`
	CollectorExecutionAuthorized                          bool                                                       `json:"collector_execution_authorized"`
	ManualOperatorRuntimeActionAuthorized                 bool                                                       `json:"manual_operator_runtime_action_authorized"`
	GameMO2ReadAuthorized                                 bool                                                       `json:"game_mo2_read_authorized"`
	FilesystemWriteAuthorized                             bool                                                       `json:"filesystem_write_authorized"`
	ModActivationAuthorized                               bool                                                       `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                               bool                                                       `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized                              bool                                                       `json:"load_order_apply_authorized"`
	CloudAutomaticInvocationAuthorized                    bool                                                       `json:"cloud_automatic_invocation_authorized"`
	RealRuntimeQualificationEstablished                   bool                                                       `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed                            bool                                                       `json:"real_runtime_capacity_claimed"`
	StrictRawJSONCLIAdmissionRequired                     bool                                                       `json:"strict_raw_json_cli_admission_required"`
	DeterministicOutputRequired                           bool                                                       `json:"deterministic_output_required"`
	RequiredPackage                                       string                                                     `json:"required_package"`
	RequiredCLI                                           string                                                     `json:"required_cli"`
	RequiredEvidenceKinds                                 []string                                                   `json:"required_evidence_kinds"`
	RequiredTests                                         []string                                                   `json:"required_tests"`
	PublicReleaseBoundary                                 map[string]json.RawMessage                                 `json:"public_release_boundary"`
	SafetyBoundary                                        map[string]bool                                            `json:"safety_boundary"`
	BoundFiles                                            map[string]runtimeEvidenceManualCaptureBundleContractFile `json:"bound_files"`
}

func TestRuntimeEvidenceManualCaptureBundleContractBindings(t *testing.T) {
	root := filepath.Join("..", "..")
	path := filepath.Join(root, "config", "event142-manual-local-evidence-capture-bundle-contract.json")
	raw, err := os.ReadFile(path)
	if err != nil {
		t.Fatalf("read manual local evidence capture bundle contract: %v", err)
	}
	decoder := json.NewDecoder(strings.NewReader(string(raw)))
	decoder.DisallowUnknownFields()
	var contract runtimeEvidenceManualCaptureBundleContract
	if err := decoder.Decode(&contract); err != nil {
		t.Fatalf("decode manual local evidence capture bundle contract: %v", err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); err != io.EOF {
		t.Fatalf("unexpected trailing contract JSON")
	}

	if contract.SchemaVersion != "modops.event142-manual-local-evidence-capture-bundle-contract.v1" || contract.Event != 142 || contract.ParentEvent != 141 {
		t.Fatalf("unexpected manual capture bundle contract identity")
	}
	if !contract.DevelopmentOnly || !contract.ExecutionNeutralOnly || !contract.ValidatedManualFeasibilityReceiptRequired || !contract.ExactManualFeasibilityReconstructionRequired || !contract.CompleteObservationRequirementAccountingRequired || !contract.KnownEvidenceSourceTaxonomyOnly || !contract.EvidenceSpecificationOnly || !contract.BlockedObservationPreventsCaptureAttempt || !contract.SeparateLocalAuthorizationRequiredBeforeManualRuntime || !contract.CollectorBehaviorMustRemainReadOnly || !contract.PrivacyRedactionRequired || !contract.LocalPathSerializationForbidden || !contract.HostIdentitySerializationForbidden || !contract.SecretMaterialForbidden || !contract.EvidenceDigestRequired || !contract.EvidenceByteSizeRequired || !contract.EvidenceTimestampRequired || !contract.StrictRawJSONCLIAdmissionRequired || !contract.DeterministicOutputRequired {
		t.Fatalf("required fail-closed capture bundle contract flag is false")
	}
	if contract.EvidencePayloadIngestionAuthorized || contract.ExecutionInstructionEmissionAuthorized || contract.CaptureAttemptAuthorized || contract.CollectorExecutionAuthorized || contract.ManualOperatorRuntimeActionAuthorized || contract.GameMO2ReadAuthorized || contract.FilesystemWriteAuthorized || contract.ModActivationAuthorized || contract.LOOTExecutionAuthorized || contract.LoadOrderApplyAuthorized || contract.CloudAutomaticInvocationAuthorized || contract.RealRuntimeQualificationEstablished || contract.RealRuntimeCapacityClaimed {
		t.Fatalf("capture bundle contract incorrectly opens execution or runtime qualification")
	}
	if contract.RequiredPackage != "./internal/modexpansion" || contract.RequiredCLI != "./cmd/modops-event142-manual-local-evidence-capture-bundle" {
		t.Fatalf("unexpected required package or CLI")
	}

	expectedKinds := []string{
		RuntimeEvidenceManualCaptureKindOSObserverSnapshot,
		RuntimeEvidenceManualCaptureKindReviewedExport,
		RuntimeEvidenceManualCaptureKindRuntimeCanaryReview,
	}
	sort.Strings(expectedKinds)
	actualKinds := append([]string(nil), contract.RequiredEvidenceKinds...)
	sort.Strings(actualKinds)
	if !equalRuntimeEvidenceManualCaptureStrings(actualKinds, expectedKinds) {
		t.Fatalf("required evidence kind taxonomy drift:\nactual=%#v\nexpected=%#v", actualKinds, expectedKinds)
	}

	expectedTests := []string{
		"TestRuntimeEvidenceManualCaptureBundleBindsEvidenceKindsAndPrivacyBoundary",
		"TestRuntimeEvidenceManualCaptureBundleContractBindings",
		"TestRuntimeEvidenceManualCaptureBundleFailsClosedUnderStandingBoundary",
		"TestRuntimeEvidenceManualCaptureBundleIsDeterministic",
		"TestRuntimeEvidenceManualCaptureBundleRejectsFeasibilityDrift",
		"TestRuntimeEvidenceManualCaptureBundleRejectsUnknownEvidenceSource",
	}
	actualTests := append([]string(nil), contract.RequiredTests...)
	sort.Strings(actualTests)
	if !equalRuntimeEvidenceManualCaptureStrings(actualTests, expectedTests) {
		t.Fatalf("required test set drift:\nactual=%#v\nexpected=%#v", actualTests, expectedTests)
	}

	if rawBoolManualCapture(t, contract.PublicReleaseBoundary, "public_snapshot_authorized") || !rawBoolManualCapture(t, contract.PublicReleaseBoundary, "clean_export_without_inherited_git_history_required_before_future_public_snapshot") || rawStringManualCapture(t, contract.PublicReleaseBoundary, "required_privacy_check") != "scripts/check_public_privacy.py" || !rawBoolManualCapture(t, contract.PublicReleaseBoundary, "privacy_or_secret_finding_fails_closed") {
		t.Fatalf("public-release privacy boundary drift")
	}
	for name, value := range contract.SafetyBoundary {
		if value {
			t.Fatalf("safety boundary %q is open", name)
		}
	}

	expectedFiles := []string{
		"cmd/modops-event142-manual-local-evidence-capture-bundle/main.go",
		"config/event142-manual-local-evidence-capture-bundle-policy.json",
		"config/event142-manual-local-evidence-feasibility-contract.json",
		"config/event142-manual-local-evidence-feasibility-validation-receipt.json",
		"internal/modexpansion/runtime_evidence_manual_capture_bundle.go",
		"internal/modexpansion/runtime_evidence_manual_capture_bundle_contract_test.go",
		"internal/modexpansion/runtime_evidence_manual_capture_bundle_test.go",
	}
	actualFiles := make([]string, 0, len(contract.BoundFiles))
	for file := range contract.BoundFiles {
		actualFiles = append(actualFiles, file)
	}
	sort.Strings(actualFiles)
	if !equalRuntimeEvidenceManualCaptureStrings(actualFiles, expectedFiles) {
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

func rawBoolManualCapture(t *testing.T, values map[string]json.RawMessage, key string) bool {
	t.Helper()
	var value bool
	raw, ok := values[key]
	if !ok || json.Unmarshal(raw, &value) != nil {
		t.Fatalf("invalid boolean field %q", key)
	}
	return value
}

func rawStringManualCapture(t *testing.T, values map[string]json.RawMessage, key string) string {
	t.Helper()
	var value string
	raw, ok := values[key]
	if !ok || json.Unmarshal(raw, &value) != nil {
		t.Fatalf("invalid string field %q", key)
	}
	return value
}

func equalRuntimeEvidenceManualCaptureStrings(left, right []string) bool {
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
