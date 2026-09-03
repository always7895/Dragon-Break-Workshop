package phasegdx11argumentadmission

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"regexp"
	"sort"
	"strings"
)

const (
	EvidenceSchemaVersion = "modops.phase-g-dx11-argument-probe-redelivery.v1"
	DecisionSchemaVersion = "modops.phase-g-dx11-argument-probe-redelivery-admission-decision.v1"
	DeliveryID            = "CHATGPT_REDELIVERY_20260903"
	ProbeImplementation   = "WINDOWS_POWERSHELL_5_1_ASCII_ONLY"
	ToolClass             = "NSIGHT_SYSTEMS"
	EvidenceStatus        = "INCONCLUSIVE_PARSER_BEHAVIOR"
	EvidenceStage         = "COMPLETE"
	NextEvidence          = "REVIEW_ARGUMENT_PARSER_BEHAVIOR"

	DecisionStatus            = "INCONCLUSIVE_PARSER_BEHAVIOR_ADMITTED"
	NextDevelopmentCheckpoint = "SYNTHETIC_D3D11_TRACE_CAPABILITY_PROOF_PLAN"
	MaxEvidenceBytes          = 64 << 10
	MaxCommandOutputBytes     = 1 << 20
	MaxCommandOutputLines     = 10_000
	MaxCommandDurationMS      = 10 * 60 * 1000
)

var (
	hashPattern       = regexp.MustCompile(`^[0-9A-F]{64}$`)
	tokenPattern      = regexp.MustCompile(`^[A-Z0-9][A-Z0-9._-]{0,127}$`)
	privatePattern    = regexp.MustCompile(`(?i)([a-z]:\\|/home/|/users/|github\.com/|serviceprofiles|networkservice|begin [a-z ]*private key|api[_-]?key\s*[:=]|password\s*[:=]|token\s*[:=])`)
	positiveArguments = []string{"profile", "--trace=dx11", "--help"}
	controlArguments  = []string{"profile", "--trace=modops-invalid-trace-token", "--help"}
	exactTopLevelKeys = []string{
		"schema_version",
		"delivery_id",
		"probe_implementation",
		"tool_class",
		"positive_arguments",
		"negative_control_arguments",
		"target_argument_present",
		"target_launched",
		"runtime_launched",
		"trace_capture_requested",
		"trace_captured",
		"trace_output_created",
		"game_or_mo2_accessed",
		"installation_performed",
		"network_operation_requested",
		"administrator_required",
		"raw_command_output_persisted",
		"local_absolute_path_emitted",
		"draw_call_count_non_proxy_proven",
		"shader_compile_duration_non_proxy_proven",
		"d3d11_capability_qualified",
		"synthetic_trace_authorized",
		"runtime_measurement_authorized",
		"runtime_authority_granted",
		"event182_authorized",
		"status",
		"probe_stage",
		"identity_continuity",
		"positive_result",
		"negative_control_result",
		"output_hashes_differ",
		"before_workspace_manifest",
		"after_workspace_manifest",
		"no_filesystem_delta",
		"workspace_removed",
		"next_required_evidence",
	}
	exactCommandResultKeys = []string{
		"exit_code",
		"duration_milliseconds",
		"output_bytes",
		"output_lines",
		"output_sha256",
	}
	exactManifestKeys = []string{
		"file_count",
		"total_bytes",
		"sha256",
	}
)

type CommandResult struct {
	ExitCode             int    `json:"exit_code"`
	DurationMilliseconds uint64 `json:"duration_milliseconds"`
	OutputBytes          uint64 `json:"output_bytes"`
	OutputLines          uint64 `json:"output_lines"`
	OutputSHA256         string `json:"output_sha256"`
}

type WorkspaceManifest struct {
	FileCount  uint64 `json:"file_count"`
	TotalBytes uint64 `json:"total_bytes"`
	SHA256     string `json:"sha256"`
}

type Evidence struct {
	SchemaVersion                       string            `json:"schema_version"`
	DeliveryID                          string            `json:"delivery_id"`
	ProbeImplementation                 string            `json:"probe_implementation"`
	ToolClass                           string            `json:"tool_class"`
	PositiveArguments                   []string          `json:"positive_arguments"`
	NegativeControlArguments            []string          `json:"negative_control_arguments"`
	TargetArgumentPresent               bool              `json:"target_argument_present"`
	TargetLaunched                      bool              `json:"target_launched"`
	RuntimeLaunched                     bool              `json:"runtime_launched"`
	TraceCaptureRequested               bool              `json:"trace_capture_requested"`
	TraceCaptured                       bool              `json:"trace_captured"`
	TraceOutputCreated                  bool              `json:"trace_output_created"`
	GameOrMO2Accessed                   bool              `json:"game_or_mo2_accessed"`
	InstallationPerformed               bool              `json:"installation_performed"`
	NetworkOperationRequested           bool              `json:"network_operation_requested"`
	AdministratorRequired               bool              `json:"administrator_required"`
	RawCommandOutputPersisted           bool              `json:"raw_command_output_persisted"`
	LocalAbsolutePathEmitted            bool              `json:"local_absolute_path_emitted"`
	DrawCallCountNonProxyProven         bool              `json:"draw_call_count_non_proxy_proven"`
	ShaderCompileDurationNonProxyProven bool              `json:"shader_compile_duration_non_proxy_proven"`
	D3D11CapabilityQualified            bool              `json:"d3d11_capability_qualified"`
	SyntheticTraceAuthorized            bool              `json:"synthetic_trace_authorized"`
	RuntimeMeasurementAuthorized        bool              `json:"runtime_measurement_authorized"`
	RuntimeAuthorityGranted             bool              `json:"runtime_authority_granted"`
	Event182Authorized                  bool              `json:"event182_authorized"`
	Status                              string            `json:"status"`
	ProbeStage                          string            `json:"probe_stage"`
	IdentityContinuity                  bool              `json:"identity_continuity"`
	PositiveResult                      CommandResult     `json:"positive_result"`
	NegativeControlResult               CommandResult     `json:"negative_control_result"`
	OutputHashesDiffer                  bool              `json:"output_hashes_differ"`
	BeforeWorkspaceManifest             WorkspaceManifest `json:"before_workspace_manifest"`
	AfterWorkspaceManifest              WorkspaceManifest `json:"after_workspace_manifest"`
	NoFilesystemDelta                   bool              `json:"no_filesystem_delta"`
	WorkspaceRemoved                    bool              `json:"workspace_removed"`
	NextRequiredEvidence                string            `json:"next_required_evidence"`
}

type Decision struct {
	SchemaVersion                           string   `json:"schema_version"`
	Status                                  string   `json:"status"`
	EvidenceSHA256                          string   `json:"evidence_sha256"`
	EvidenceBytes                           uint64   `json:"evidence_bytes"`
	IdentityContinuity                      bool     `json:"identity_continuity"`
	BothCommandsReturnedNonzero             bool     `json:"both_commands_returned_nonzero"`
	OutputsIdentical                        bool     `json:"outputs_identical"`
	NoFilesystemDelta                       bool     `json:"no_filesystem_delta"`
	WorkspaceRemoved                        bool     `json:"workspace_removed"`
	ParserDiscriminationProven              bool     `json:"parser_discrimination_proven"`
	DX11ArgumentAcceptanceProven            bool     `json:"dx11_argument_acceptance_proven"`
	D3D11CapabilityQualified                bool     `json:"d3d11_capability_qualified"`
	ReadyForSyntheticCapabilityProofPlan    bool     `json:"ready_for_synthetic_capability_proof_plan"`
	ReadyForSyntheticTraceExecution         bool     `json:"ready_for_synthetic_trace_execution"`
	ReadyForRuntimeMeasurementAuthorization bool     `json:"ready_for_runtime_measurement_authorization"`
	CurrentEffectiveRuntimeAuthority        string   `json:"current_effective_runtime_authority"`
	RuntimeActionAuthorized                 bool     `json:"runtime_action_authorized"`
	ActionPerformed                         bool     `json:"action_performed"`
	NextRequiredEvidence                    string   `json:"next_required_evidence"`
	Warnings                                []string `json:"warnings"`
}

func DecodeStrict(data []byte) (Evidence, error) {
	if len(data) == 0 {
		return Evidence{}, errors.New("empty DX11 argument-probe evidence")
	}
	if len(data) > MaxEvidenceBytes {
		return Evidence{}, fmt.Errorf("DX11 argument-probe evidence exceeds %d bytes", MaxEvidenceBytes)
	}
	if privatePattern.Match(data) {
		return Evidence{}, errors.New("DX11 argument-probe evidence contains a prohibited privacy or secret pattern")
	}
	if err := rejectDuplicateKeys(data); err != nil {
		return Evidence{}, err
	}
	if err := validateShape(data); err != nil {
		return Evidence{}, err
	}

	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	var evidence Evidence
	if err := decoder.Decode(&evidence); err != nil {
		return Evidence{}, fmt.Errorf("decode DX11 argument-probe evidence: %w", err)
	}
	if err := requireEOF(decoder); err != nil {
		return Evidence{}, err
	}
	if err := Validate(evidence); err != nil {
		return Evidence{}, err
	}
	return evidence, nil
}

func AdmitBytes(data []byte) (Decision, error) {
	evidence, err := DecodeStrict(data)
	if err != nil {
		return Decision{}, err
	}
	sum := sha256.Sum256(data)
	warnings := []string{
		"HELP_PATH_DID_NOT_DISTINGUISH_REVIEWED_AND_INVALID_TRACE_TOKENS",
		"PARSER_ACCEPTANCE_NOT_PROVEN",
		"SYNTHETIC_TRACE_EXECUTION_REQUIRES_SEPARATE_AUTHORIZATION",
	}
	sort.Strings(warnings)

	return Decision{
		SchemaVersion:               DecisionSchemaVersion,
		Status:                      DecisionStatus,
		EvidenceSHA256:              strings.ToUpper(hex.EncodeToString(sum[:])),
		EvidenceBytes:               uint64(len(data)),
		IdentityContinuity:          evidence.IdentityContinuity,
		BothCommandsReturnedNonzero: evidence.PositiveResult.ExitCode != 0 && evidence.NegativeControlResult.ExitCode != 0,
		OutputsIdentical: evidence.PositiveResult.OutputSHA256 == evidence.NegativeControlResult.OutputSHA256 &&
			evidence.PositiveResult.OutputBytes == evidence.NegativeControlResult.OutputBytes &&
			evidence.PositiveResult.OutputLines == evidence.NegativeControlResult.OutputLines,
		NoFilesystemDelta:                       evidence.NoFilesystemDelta,
		WorkspaceRemoved:                        evidence.WorkspaceRemoved,
		ParserDiscriminationProven:              false,
		DX11ArgumentAcceptanceProven:            false,
		D3D11CapabilityQualified:                false,
		ReadyForSyntheticCapabilityProofPlan:    true,
		ReadyForSyntheticTraceExecution:         false,
		ReadyForRuntimeMeasurementAuthorization: false,
		CurrentEffectiveRuntimeAuthority:        "ALL_FALSE",
		RuntimeActionAuthorized:                 false,
		ActionPerformed:                         false,
		NextRequiredEvidence:                    NextDevelopmentCheckpoint,
		Warnings:                                warnings,
	}, nil
}

func Validate(evidence Evidence) error {
	if evidence.SchemaVersion != EvidenceSchemaVersion {
		return fmt.Errorf("unsupported DX11 argument-probe schema %q", evidence.SchemaVersion)
	}
	if evidence.DeliveryID != DeliveryID {
		return errors.New("DX11 argument-probe delivery identity mismatch")
	}
	if evidence.ProbeImplementation != ProbeImplementation {
		return errors.New("DX11 argument-probe implementation identity mismatch")
	}
	if evidence.ToolClass != ToolClass {
		return errors.New("unexpected DX11 argument-probe tool class")
	}
	if !equalStrings(evidence.PositiveArguments, positiveArguments) {
		return errors.New("positive DX11 argument vector mismatch")
	}
	if !equalStrings(evidence.NegativeControlArguments, controlArguments) {
		return errors.New("negative-control argument vector mismatch")
	}
	if evidence.TargetArgumentPresent ||
		evidence.TargetLaunched ||
		evidence.RuntimeLaunched ||
		evidence.TraceCaptureRequested ||
		evidence.TraceCaptured ||
		evidence.TraceOutputCreated ||
		evidence.GameOrMO2Accessed ||
		evidence.InstallationPerformed ||
		evidence.NetworkOperationRequested ||
		evidence.AdministratorRequired ||
		evidence.RawCommandOutputPersisted ||
		evidence.LocalAbsolutePathEmitted ||
		evidence.DrawCallCountNonProxyProven ||
		evidence.ShaderCompileDurationNonProxyProven ||
		evidence.D3D11CapabilityQualified ||
		evidence.SyntheticTraceAuthorized ||
		evidence.RuntimeMeasurementAuthorized ||
		evidence.RuntimeAuthorityGranted ||
		evidence.Event182Authorized {
		return errors.New("DX11 argument-probe evidence widened its no-target, no-capture, or authority boundary")
	}
	if evidence.Status != EvidenceStatus || evidence.ProbeStage != EvidenceStage {
		return errors.New("DX11 argument-probe evidence is not in the reviewed completed inconclusive state")
	}
	if !evidence.IdentityContinuity {
		return errors.New("DX11 argument-probe evidence lost exact tool identity continuity")
	}
	if err := validateCommandResult("positive_result", evidence.PositiveResult); err != nil {
		return err
	}
	if err := validateCommandResult("negative_control_result", evidence.NegativeControlResult); err != nil {
		return err
	}
	if evidence.PositiveResult.ExitCode != 1 || evidence.NegativeControlResult.ExitCode != 1 {
		return errors.New("reviewed inconclusive result requires both observed exit codes to remain 1")
	}
	if evidence.OutputHashesDiffer {
		return errors.New("reviewed inconclusive result cannot claim differing output hashes")
	}
	if evidence.PositiveResult.OutputSHA256 != evidence.NegativeControlResult.OutputSHA256 ||
		evidence.PositiveResult.OutputBytes != evidence.NegativeControlResult.OutputBytes ||
		evidence.PositiveResult.OutputLines != evidence.NegativeControlResult.OutputLines {
		return errors.New("reviewed inconclusive result requires byte-identical positive and control output summaries")
	}
	if err := validateEmptyManifest("before_workspace_manifest", evidence.BeforeWorkspaceManifest); err != nil {
		return err
	}
	if err := validateEmptyManifest("after_workspace_manifest", evidence.AfterWorkspaceManifest); err != nil {
		return err
	}
	if evidence.BeforeWorkspaceManifest != evidence.AfterWorkspaceManifest {
		return errors.New("workspace manifests differ")
	}
	if !evidence.NoFilesystemDelta || !evidence.WorkspaceRemoved {
		return errors.New("workspace isolation or cleanup was not proven")
	}
	if evidence.NextRequiredEvidence != NextEvidence {
		return errors.New("DX11 argument-probe next-evidence identity mismatch")
	}
	return nil
}

func validateCommandResult(name string, result CommandResult) error {
	if result.DurationMilliseconds == 0 || result.DurationMilliseconds > MaxCommandDurationMS {
		return fmt.Errorf("%s duration is out of range", name)
	}
	if result.OutputBytes == 0 || result.OutputBytes > MaxCommandOutputBytes {
		return fmt.Errorf("%s output byte count is out of range", name)
	}
	if result.OutputLines == 0 || result.OutputLines > MaxCommandOutputLines {
		return fmt.Errorf("%s output line count is out of range", name)
	}
	if !hashPattern.MatchString(result.OutputSHA256) {
		return fmt.Errorf("%s output SHA-256 is invalid", name)
	}
	return nil
}

func validateEmptyManifest(name string, manifest WorkspaceManifest) error {
	const emptySHA256 = "E3B0C44298FC1C149AFBF4C8996FB92427AE41E4649B934CA495991B7852B855"
	if manifest.FileCount != 0 || manifest.TotalBytes != 0 || manifest.SHA256 != emptySHA256 {
		return fmt.Errorf("%s is not the exact empty-workspace manifest", name)
	}
	return nil
}

func validateShape(data []byte) error {
	var root map[string]json.RawMessage
	if err := json.Unmarshal(data, &root); err != nil {
		return fmt.Errorf("decode DX11 argument-probe shape: %w", err)
	}
	if root == nil {
		return errors.New("DX11 argument-probe evidence must be a JSON object")
	}
	if err := requireExactKeys("evidence", root, exactTopLevelKeys); err != nil {
		return err
	}
	for _, key := range []string{"positive_result", "negative_control_result"} {
		object, err := rawObject(key, root[key])
		if err != nil {
			return err
		}
		if err := requireExactKeys(key, object, exactCommandResultKeys); err != nil {
			return err
		}
	}
	for _, key := range []string{"before_workspace_manifest", "after_workspace_manifest"} {
		object, err := rawObject(key, root[key])
		if err != nil {
			return err
		}
		if err := requireExactKeys(key, object, exactManifestKeys); err != nil {
			return err
		}
	}
	return nil
}

func rawObject(name string, data json.RawMessage) (map[string]json.RawMessage, error) {
	var object map[string]json.RawMessage
	if err := json.Unmarshal(data, &object); err != nil || object == nil {
		return nil, fmt.Errorf("%s must be an object", name)
	}
	return object, nil
}

func requireExactKeys(name string, object map[string]json.RawMessage, expected []string) error {
	allowed := make(map[string]struct{}, len(expected))
	for _, key := range expected {
		allowed[key] = struct{}{}
		if _, exists := object[key]; !exists {
			return fmt.Errorf("%s missing field %q", name, key)
		}
	}
	if len(object) != len(expected) {
		unknown := make([]string, 0)
		for key := range object {
			if _, exists := allowed[key]; !exists {
				unknown = append(unknown, key)
			}
		}
		sort.Strings(unknown)
		if len(unknown) != 0 {
			return fmt.Errorf("%s has unknown fields %v", name, unknown)
		}
		return fmt.Errorf("%s field cardinality mismatch", name)
	}
	return nil
}

func requireEOF(decoder *json.Decoder) error {
	var trailing any
	err := decoder.Decode(&trailing)
	switch {
	case errors.Is(err, io.EOF):
		return nil
	case err == nil:
		return errors.New("trailing JSON after DX11 argument-probe evidence")
	default:
		return fmt.Errorf("decode trailing DX11 argument-probe data: %w", err)
	}
}

func rejectDuplicateKeys(data []byte) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	if err := scanJSONValue(decoder); err != nil {
		return err
	}
	if _, err := decoder.Token(); errors.Is(err, io.EOF) {
		return nil
	} else if err == nil {
		return errors.New("trailing JSON token")
	} else {
		return fmt.Errorf("decode trailing JSON token: %w", err)
	}
}

func scanJSONValue(decoder *json.Decoder) error {
	token, err := decoder.Token()
	if err != nil {
		return fmt.Errorf("decode JSON token: %w", err)
	}
	delimiter, composite := token.(json.Delim)
	if !composite {
		return nil
	}
	switch delimiter {
	case '{':
		seen := map[string]struct{}{}
		for decoder.More() {
			keyToken, err := decoder.Token()
			if err != nil {
				return fmt.Errorf("decode object key: %w", err)
			}
			key, ok := keyToken.(string)
			if !ok {
				return errors.New("JSON object key is not a string")
			}
			if _, exists := seen[key]; exists {
				return fmt.Errorf("duplicate JSON key %q", key)
			}
			seen[key] = struct{}{}
			if err := scanJSONValue(decoder); err != nil {
				return err
			}
		}
		closeToken, err := decoder.Token()
		if err != nil || closeToken != json.Delim('}') {
			return errors.New("JSON object did not close")
		}
	case '[':
		for decoder.More() {
			if err := scanJSONValue(decoder); err != nil {
				return err
			}
		}
		closeToken, err := decoder.Token()
		if err != nil || closeToken != json.Delim(']') {
			return errors.New("JSON array did not close")
		}
	default:
		return fmt.Errorf("unexpected JSON delimiter %q", delimiter)
	}
	return nil
}

func equalStrings(left, right []string) bool {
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

func ValidateToken(value string) error {
	if !tokenPattern.MatchString(value) {
		return errors.New("value is not a bounded uppercase token")
	}
	return nil
}
