package phasegd3d11helpadmission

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
	ProbeSchemaVersion    = "modops.phase-g-d3d11-help-probe.v1"
	DecisionSchemaVersion = "modops.phase-g-d3d11-help-query-admission-decision.v1"
	ProbeImplementation   = "WINDOWS_POWERSHELL_5_1_ASCII_ONLY"
	CommandFamily         = "NSYS_PROFILE_TRACE_HELP"
	ProbeStatus           = "CAPABILITY_QUERY_INCOMPLETE"
	ProbeStage            = "COMPLETE"
	ProbeNextEvidence     = "REVIEW_TRACE_HELP_QUERY_BEHAVIOR"

	DecisionStatus    = "TRACE_HELP_QUERY_BEHAVIOR_REVIEW_REQUIRED"
	DecisionNextStage = "EXACT_DX11_ARGUMENT_ACCEPTANCE_PROBE_PLAN"

	MaxProbeBytes = 64 << 10
)

var (
	hashPattern    = regexp.MustCompile(`^[0-9A-F]{64}$`)
	versionPattern = regexp.MustCompile(`^(?:20[0-9]{2}\.)?[0-9]+\.[0-9]+(?:\.[0-9]+){1,3}$`)
	exactProbeKeys = []string{
		"schema_version",
		"probe_implementation",
		"command_family",
		"target_launched",
		"runtime_launched",
		"trace_captured",
		"trace_output_created",
		"game_or_mo2_accessed",
		"installation_performed",
		"network_operation_requested",
		"persistent_mutation_performed",
		"raw_help_text_persisted",
		"local_absolute_path_emitted",
		"draw_call_count_non_proxy_proven",
		"shader_compile_duration_non_proxy_proven",
		"exact_tool_qualified",
		"runtime_authority_granted",
		"synthetic_trace_authorized",
		"event182_authorized",
		"status",
		"probe_stage",
		"identity_continuity",
		"executable_sha256",
		"signer_certificate_sha256",
		"signature_valid",
		"cli_version",
		"profile_help_sha256",
		"tool_directory_manifest_sha256",
		"tool_directory_manifest_rechecked",
		"trace_help_exit_code",
		"trace_help_sha256",
		"d3d11_trace_advertised",
		"next_required_evidence",
	}
)

// Probe is one privacy-scrubbed observation of an identity-bound Nsight Systems
// values-help query. It intentionally contains no local path, account, host,
// repository, workflow, job, artifact, installation ID, cookie, token, or
// environment value.
type Probe struct {
	SchemaVersion                       string `json:"schema_version"`
	ProbeImplementation                 string `json:"probe_implementation"`
	CommandFamily                       string `json:"command_family"`
	TargetLaunched                      bool   `json:"target_launched"`
	RuntimeLaunched                     bool   `json:"runtime_launched"`
	TraceCaptured                       bool   `json:"trace_captured"`
	TraceOutputCreated                  bool   `json:"trace_output_created"`
	GameOrMO2Accessed                   bool   `json:"game_or_mo2_accessed"`
	InstallationPerformed               bool   `json:"installation_performed"`
	NetworkOperationRequested           bool   `json:"network_operation_requested"`
	PersistentMutationPerformed         bool   `json:"persistent_mutation_performed"`
	RawHelpTextPersisted                bool   `json:"raw_help_text_persisted"`
	LocalAbsolutePathEmitted            bool   `json:"local_absolute_path_emitted"`
	DrawCallCountNonProxyProven         bool   `json:"draw_call_count_non_proxy_proven"`
	ShaderCompileDurationNonProxyProven bool   `json:"shader_compile_duration_non_proxy_proven"`
	ExactToolQualified                  bool   `json:"exact_tool_qualified"`
	RuntimeAuthorityGranted             bool   `json:"runtime_authority_granted"`
	SyntheticTraceAuthorized            bool   `json:"synthetic_trace_authorized"`
	Event182Authorized                  bool   `json:"event182_authorized"`
	Status                              string `json:"status"`
	ProbeStage                          string `json:"probe_stage"`
	IdentityContinuity                  bool   `json:"identity_continuity"`
	ExecutableSHA256                    string `json:"executable_sha256"`
	SignerCertificateSHA256             string `json:"signer_certificate_sha256"`
	SignatureValid                      bool   `json:"signature_valid"`
	CLIVersion                          string `json:"cli_version"`
	ProfileHelpSHA256                   string `json:"profile_help_sha256"`
	ToolDirectoryManifestSHA256         string `json:"tool_directory_manifest_sha256"`
	ToolDirectoryManifestRechecked      bool   `json:"tool_directory_manifest_rechecked"`
	TraceHelpExitCode                   int    `json:"trace_help_exit_code"`
	TraceHelpSHA256                     string `json:"trace_help_sha256"`
	D3D11TraceAdvertised                bool   `json:"d3d11_trace_advertised"`
	NextRequiredEvidence                string `json:"next_required_evidence"`
}

type Identity struct {
	CLIVersion                  string `json:"cli_version"`
	ExecutableSHA256            string `json:"executable_sha256"`
	SignerCertificateSHA256     string `json:"signer_certificate_sha256"`
	ProfileHelpSHA256           string `json:"profile_help_sha256"`
	ToolDirectoryManifestSHA256 string `json:"tool_directory_manifest_sha256"`
}

type Decision struct {
	SchemaVersion                           string   `json:"schema_version"`
	Status                                  string   `json:"status"`
	EvidenceSHA256                          string   `json:"evidence_sha256"`
	EvidenceBytes                           uint64   `json:"evidence_bytes"`
	IdentityContinuity                      bool     `json:"identity_continuity"`
	Identity                                Identity `json:"identity"`
	TraceHelpQueryCompleted                 bool     `json:"trace_help_query_completed"`
	TraceHelpExitCode                       int      `json:"trace_help_exit_code"`
	TraceHelpSHA256                         string   `json:"trace_help_sha256"`
	D3D11CapabilityStatus                   string   `json:"d3d11_capability_status"`
	ReadyForExactArgumentAcceptancePlan     bool     `json:"ready_for_exact_argument_acceptance_plan"`
	ReadyForSyntheticTrace                  bool     `json:"ready_for_synthetic_trace"`
	ReadyForRuntimeMeasurementAuthorization bool     `json:"ready_for_runtime_measurement_authorization"`
	CurrentEffectiveRuntimeAuthority        string   `json:"current_effective_runtime_authority"`
	RuntimeActionAuthorized                 bool     `json:"runtime_action_authorized"`
	ActionPerformed                         bool     `json:"action_performed"`
	NextRequiredEvidence                    string   `json:"next_required_evidence"`
	Findings                                []string `json:"findings"`
}

func DecodeStrict(data []byte) (Probe, error) {
	if len(data) == 0 {
		return Probe{}, errors.New("empty Phase G D3D11 help-query probe")
	}
	if len(data) > MaxProbeBytes {
		return Probe{}, fmt.Errorf("Phase G D3D11 help-query probe exceeds %d bytes", MaxProbeBytes)
	}
	if err := rejectDuplicateKeys(data); err != nil {
		return Probe{}, err
	}

	var raw map[string]json.RawMessage
	if err := json.Unmarshal(data, &raw); err != nil {
		return Probe{}, fmt.Errorf("decode Phase G D3D11 help-query probe shape: %w", err)
	}
	if raw == nil {
		return Probe{}, errors.New("Phase G D3D11 help-query probe must be a JSON object")
	}
	if err := requireExactKeys(raw, exactProbeKeys); err != nil {
		return Probe{}, err
	}

	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	var probe Probe
	if err := decoder.Decode(&probe); err != nil {
		return Probe{}, fmt.Errorf("decode Phase G D3D11 help-query probe: %w", err)
	}
	if err := requireEOF(decoder); err != nil {
		return Probe{}, err
	}
	if err := validateProbe(probe); err != nil {
		return Probe{}, err
	}
	return probe, nil
}

func AdmitBytes(data []byte) (Decision, error) {
	probe, err := DecodeStrict(data)
	if err != nil {
		return Decision{}, err
	}

	digest := sha256.Sum256(data)
	findings := []string{
		"D3D11_CAPABILITY_NOT_DETERMINED_BY_INCOMPLETE_QUERY",
		"TRACE_HELP_QUERY_EXIT_NONZERO",
		"TOOL_DIRECTORY_MANIFEST_NOT_RECHECKED",
	}
	sort.Strings(findings)

	return Decision{
		SchemaVersion:      DecisionSchemaVersion,
		Status:             DecisionStatus,
		EvidenceSHA256:     strings.ToUpper(hex.EncodeToString(digest[:])),
		EvidenceBytes:      uint64(len(data)),
		IdentityContinuity: probe.IdentityContinuity,
		Identity: Identity{
			CLIVersion:                  probe.CLIVersion,
			ExecutableSHA256:            probe.ExecutableSHA256,
			SignerCertificateSHA256:     probe.SignerCertificateSHA256,
			ProfileHelpSHA256:           probe.ProfileHelpSHA256,
			ToolDirectoryManifestSHA256: probe.ToolDirectoryManifestSHA256,
		},
		TraceHelpQueryCompleted:                 false,
		TraceHelpExitCode:                       probe.TraceHelpExitCode,
		TraceHelpSHA256:                         probe.TraceHelpSHA256,
		D3D11CapabilityStatus:                   "UNKNOWN_QUERY_INCOMPLETE",
		ReadyForExactArgumentAcceptancePlan:     true,
		ReadyForSyntheticTrace:                  false,
		ReadyForRuntimeMeasurementAuthorization: false,
		CurrentEffectiveRuntimeAuthority:        "ALL_FALSE",
		RuntimeActionAuthorized:                 false,
		ActionPerformed:                         false,
		NextRequiredEvidence:                    DecisionNextStage,
		Findings:                                findings,
	}, nil
}

func validateProbe(probe Probe) error {
	switch {
	case probe.SchemaVersion != ProbeSchemaVersion:
		return fmt.Errorf("unsupported probe schema %q", probe.SchemaVersion)
	case probe.ProbeImplementation != ProbeImplementation:
		return errors.New("probe implementation identity mismatch")
	case probe.CommandFamily != CommandFamily:
		return errors.New("probe command-family identity mismatch")
	case probe.TargetLaunched || probe.RuntimeLaunched || probe.TraceCaptured || probe.TraceOutputCreated ||
		probe.GameOrMO2Accessed || probe.InstallationPerformed || probe.NetworkOperationRequested ||
		probe.PersistentMutationPerformed || probe.RawHelpTextPersisted || probe.LocalAbsolutePathEmitted:
		return errors.New("help-query probe exceeded its read-only privacy boundary")
	case probe.DrawCallCountNonProxyProven || probe.ShaderCompileDurationNonProxyProven ||
		probe.ExactToolQualified || probe.RuntimeAuthorityGranted || probe.SyntheticTraceAuthorized || probe.Event182Authorized:
		return errors.New("help-query probe widened capability or authority")
	case probe.Status != ProbeStatus || probe.ProbeStage != ProbeStage:
		return errors.New("help-query probe did not complete in the expected incomplete-query state")
	case !probe.IdentityContinuity:
		return errors.New("exact tool identity continuity was not preserved")
	case !probe.SignatureValid:
		return errors.New("tool signature validity was not preserved")
	case !versionPattern.MatchString(probe.CLIVersion):
		return errors.New("CLI version identity is invalid")
	case !hashPattern.MatchString(probe.ExecutableSHA256) ||
		!hashPattern.MatchString(probe.SignerCertificateSHA256) ||
		!hashPattern.MatchString(probe.ProfileHelpSHA256) ||
		!hashPattern.MatchString(probe.ToolDirectoryManifestSHA256) ||
		!hashPattern.MatchString(probe.TraceHelpSHA256):
		return errors.New("one or more required SHA-256 identities are invalid")
	case hashesNotDistinct(
		probe.ExecutableSHA256,
		probe.SignerCertificateSHA256,
		probe.ProfileHelpSHA256,
		probe.ToolDirectoryManifestSHA256,
		probe.TraceHelpSHA256,
	):
		return errors.New("tool and query identity hashes must be distinct")
	case probe.ToolDirectoryManifestRechecked:
		return errors.New("this exact probe must preserve that the directory manifest was not rechecked")
	case probe.TraceHelpExitCode != 1:
		return fmt.Errorf("unexpected trace-help exit code %d", probe.TraceHelpExitCode)
	case probe.D3D11TraceAdvertised:
		return errors.New("incomplete trace-help query cannot claim D3D11 advertisement")
	case probe.NextRequiredEvidence != ProbeNextEvidence:
		return errors.New("next required evidence identity mismatch")
	default:
		return nil
	}
}

func hashesNotDistinct(values ...string) bool {
	seen := make(map[string]struct{}, len(values))
	for _, value := range values {
		if _, exists := seen[value]; exists {
			return true
		}
		seen[value] = struct{}{}
	}
	return false
}

func requireExactKeys(raw map[string]json.RawMessage, expected []string) error {
	allowed := make(map[string]struct{}, len(expected))
	for _, key := range expected {
		allowed[key] = struct{}{}
		if _, ok := raw[key]; !ok {
			return fmt.Errorf("Phase G D3D11 help-query probe missing field %q", key)
		}
	}
	if len(raw) != len(expected) {
		unknown := make([]string, 0)
		for key := range raw {
			if _, ok := allowed[key]; !ok {
				unknown = append(unknown, key)
			}
		}
		sort.Strings(unknown)
		if len(unknown) != 0 {
			return fmt.Errorf("Phase G D3D11 help-query probe has unknown fields %v", unknown)
		}
		return errors.New("Phase G D3D11 help-query probe field cardinality mismatch")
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
		return errors.New("trailing JSON after Phase G D3D11 help-query probe")
	default:
		return fmt.Errorf("decode trailing Phase G D3D11 help-query data: %w", err)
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
