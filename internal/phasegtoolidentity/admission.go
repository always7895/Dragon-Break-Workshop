package phasegtoolidentity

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
	ProbeSchemaVersion    = "modops.phase-g-tool-identity-probe.v3"
	DecisionSchemaVersion = "modops.phase-g-tool-identity-admission-decision.v1"
	ProbeImplementation   = "WINDOWS_POWERSHELL_5_1_ASCII_ONLY"
	HashBackend           = "SHA256_CREATE_COMPUTEHASH"
	ToolClass             = "NSIGHT_SYSTEMS"
	ProbeStatus           = "IDENTITY_BOUND_CAPABILITY_PROOF_PENDING"
	ProbeStage            = "COMPLETE"
	NextEvidence          = "SYNTHETIC_D3D11_TRACE_CAPABILITY_PROOF"

	StatusIdentityAdmitted = "IDENTITY_ADMITTED_CAPABILITY_PROOF_REQUIRED"
	MaxProbeBytes          = 64 << 10
	MaxToolDirectoryFiles  = 1_000_000
	MaxToolDirectoryBytes  = 16 << 30
)

var (
	hashPattern    = regexp.MustCompile(`^[0-9A-F]{64}$`)
	versionPattern = regexp.MustCompile(`^(?:20[0-9]{2}\.)?[0-9]+\.[0-9]+(?:\.[0-9]+){1,3}$`)
	exactProbeKeys = []string{
		"schema_version",
		"probe_implementation",
		"hash_backend",
		"powershell_edition",
		"powershell_major",
		"powershell_minor",
		"host_process_is_64_bit",
		"tool_class",
		"runtime_launched",
		"trace_captured",
		"game_or_mo2_accessed",
		"installation_performed",
		"network_operation_requested",
		"local_absolute_path_emitted",
		"draw_call_count_non_proxy_proven",
		"shader_compile_duration_non_proxy_proven",
		"status",
		"probe_stage",
		"candidate_count",
		"selected_target_windows_x64",
		"cli_version",
		"file_version",
		"product_version",
		"executable_sha256",
		"tool_directory_manifest_sha256",
		"tool_directory_file_count",
		"tool_directory_total_bytes",
		"signer_certificate_sha256",
		"signature_status",
		"signature_valid",
		"profile_help_sha256",
		"version_query_exit_code",
		"profile_help_exit_code",
		"d3d11_trace_advertised",
		"next_required_evidence",
	}
)

// Probe is a privacy-scrubbed read-only identity observation for one local
// instrumentation candidate. It intentionally contains no path, account, host,
// repository, workflow, job, artifact, cookie, token, or environment value.
type Probe struct {
	SchemaVersion                       string `json:"schema_version"`
	ProbeImplementation                 string `json:"probe_implementation"`
	HashBackend                         string `json:"hash_backend"`
	PowerShellEdition                   string `json:"powershell_edition"`
	PowerShellMajor                     int    `json:"powershell_major"`
	PowerShellMinor                     int    `json:"powershell_minor"`
	HostProcessIs64Bit                  bool   `json:"host_process_is_64_bit"`
	ToolClass                           string `json:"tool_class"`
	RuntimeLaunched                     bool   `json:"runtime_launched"`
	TraceCaptured                       bool   `json:"trace_captured"`
	GameOrMO2Accessed                   bool   `json:"game_or_mo2_accessed"`
	InstallationPerformed               bool   `json:"installation_performed"`
	NetworkOperationRequested           bool   `json:"network_operation_requested"`
	LocalAbsolutePathEmitted            bool   `json:"local_absolute_path_emitted"`
	DrawCallCountNonProxyProven         bool   `json:"draw_call_count_non_proxy_proven"`
	ShaderCompileDurationNonProxyProven bool   `json:"shader_compile_duration_non_proxy_proven"`
	Status                              string `json:"status"`
	ProbeStage                          string `json:"probe_stage"`
	CandidateCount                      int    `json:"candidate_count"`
	SelectedTargetWindowsX64            bool   `json:"selected_target_windows_x64"`
	CLIVersion                          string `json:"cli_version"`
	FileVersion                         string `json:"file_version"`
	ProductVersion                      string `json:"product_version"`
	ExecutableSHA256                    string `json:"executable_sha256"`
	ToolDirectoryManifestSHA256         string `json:"tool_directory_manifest_sha256"`
	ToolDirectoryFileCount              uint64 `json:"tool_directory_file_count"`
	ToolDirectoryTotalBytes             uint64 `json:"tool_directory_total_bytes"`
	SignerCertificateSHA256             string `json:"signer_certificate_sha256"`
	SignatureStatus                     string `json:"signature_status"`
	SignatureValid                      bool   `json:"signature_valid"`
	ProfileHelpSHA256                   string `json:"profile_help_sha256"`
	VersionQueryExitCode                int    `json:"version_query_exit_code"`
	ProfileHelpExitCode                 int    `json:"profile_help_exit_code"`
	D3D11TraceAdvertised                bool   `json:"d3d11_trace_advertised"`
	NextRequiredEvidence                string `json:"next_required_evidence"`
}

type Identity struct {
	ToolClass                   string `json:"tool_class"`
	Version                     string `json:"version"`
	ExecutableSHA256            string `json:"executable_sha256"`
	ToolDirectoryManifestSHA256 string `json:"tool_directory_manifest_sha256"`
	SignerCertificateSHA256     string `json:"signer_certificate_sha256"`
	ProfileHelpSHA256           string `json:"profile_help_sha256"`
}

type Decision struct {
	SchemaVersion                           string   `json:"schema_version"`
	Status                                  string   `json:"status"`
	EvidenceSHA256                          string   `json:"evidence_sha256"`
	EvidenceBytes                           uint64   `json:"evidence_bytes"`
	IdentityAdmitted                        bool     `json:"identity_admitted"`
	Identity                                Identity `json:"identity"`
	D3D11HelpAdvertised                     bool     `json:"d3d11_help_advertised"`
	ExactToolQualified                      bool     `json:"exact_tool_qualified"`
	ReadyForSyntheticCapabilityProof        bool     `json:"ready_for_synthetic_capability_proof"`
	ReadyForRuntimeMeasurementAuthorization bool     `json:"ready_for_runtime_measurement_authorization"`
	CurrentEffectiveRuntimeAuthority        string   `json:"current_effective_runtime_authority"`
	RuntimeActionAuthorized                 bool     `json:"runtime_action_authorized"`
	ActionPerformed                         bool     `json:"action_performed"`
	NextRequiredEvidence                    string   `json:"next_required_evidence"`
	MissingRequirements                     []string `json:"missing_requirements"`
	Warnings                                []string `json:"warnings"`
}

func DecodeStrict(data []byte) (Probe, error) {
	if len(data) == 0 {
		return Probe{}, errors.New("empty Phase G tool identity probe")
	}
	if len(data) > MaxProbeBytes {
		return Probe{}, fmt.Errorf("Phase G tool identity probe exceeds %d bytes", MaxProbeBytes)
	}
	if err := rejectDuplicateKeys(data); err != nil {
		return Probe{}, err
	}

	var raw map[string]json.RawMessage
	if err := json.Unmarshal(data, &raw); err != nil {
		return Probe{}, fmt.Errorf("decode Phase G tool identity probe shape: %w", err)
	}
	if raw == nil {
		return Probe{}, errors.New("Phase G tool identity probe must be a JSON object")
	}
	if err := requireExactKeys(raw, exactProbeKeys); err != nil {
		return Probe{}, err
	}

	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	var probe Probe
	if err := decoder.Decode(&probe); err != nil {
		return Probe{}, fmt.Errorf("decode Phase G tool identity probe: %w", err)
	}
	if err := requireEOF(decoder); err != nil {
		return Probe{}, err
	}
	return probe, nil
}

func AdmitBytes(data []byte) (Decision, error) {
	probe, err := DecodeStrict(data)
	if err != nil {
		return Decision{}, err
	}
	if err := validateIdentityProbe(probe); err != nil {
		return Decision{}, err
	}

	sum := sha256.Sum256(data)
	warnings := make([]string, 0, 3)
	if probe.FileVersion == "" {
		warnings = append(warnings, "FILE_VERSION_METADATA_ABSENT")
	}
	if probe.ProductVersion == "" {
		warnings = append(warnings, "PRODUCT_VERSION_METADATA_ABSENT")
	}
	if !probe.D3D11TraceAdvertised {
		warnings = append(warnings, "D3D11_NOT_ADVERTISED_BY_PROFILE_HELP")
	}
	sort.Strings(warnings)

	missing := []string{
		"D3D11_SYNTHETIC_TRACE_CAPABILITY_PROOF",
		"DRAW_CALL_COUNT_NON_PROXY",
		"NO_CONFIG_OR_DRIVER_MUTATION_CAPTURE_PROOF",
		"NO_PERSISTENT_SYSTEM_MUTATION_CAPTURE_PROOF",
		"NO_SHADER_OR_POSTPROCESS_INJECTION_CAPTURE_PROOF",
		"OUTPUT_BYTE_BINDING_FOR_TRACE",
		"PRIVACY_SCRUB_FOR_TRACE",
		"SHADER_COMPILE_DURATION_NON_PROXY",
	}
	if !probe.D3D11TraceAdvertised {
		missing = append(missing, "D3D11_HELP_ADVERTISEMENT")
	}
	sort.Strings(missing)

	return Decision{
		SchemaVersion:    DecisionSchemaVersion,
		Status:           StatusIdentityAdmitted,
		EvidenceSHA256:   strings.ToUpper(hex.EncodeToString(sum[:])),
		EvidenceBytes:    uint64(len(data)),
		IdentityAdmitted: true,
		Identity: Identity{
			ToolClass:                   probe.ToolClass,
			Version:                     probe.CLIVersion,
			ExecutableSHA256:            probe.ExecutableSHA256,
			ToolDirectoryManifestSHA256: probe.ToolDirectoryManifestSHA256,
			SignerCertificateSHA256:     probe.SignerCertificateSHA256,
			ProfileHelpSHA256:           probe.ProfileHelpSHA256,
		},
		D3D11HelpAdvertised:                     probe.D3D11TraceAdvertised,
		ExactToolQualified:                      false,
		ReadyForSyntheticCapabilityProof:        true,
		ReadyForRuntimeMeasurementAuthorization: false,
		CurrentEffectiveRuntimeAuthority:        "ALL_FALSE",
		RuntimeActionAuthorized:                 false,
		ActionPerformed:                         false,
		NextRequiredEvidence:                    NextEvidence,
		MissingRequirements:                     missing,
		Warnings:                                warnings,
	}, nil
}

func validateIdentityProbe(probe Probe) error {
	switch {
	case probe.SchemaVersion != ProbeSchemaVersion:
		return fmt.Errorf("unsupported probe schema %q", probe.SchemaVersion)
	case probe.ProbeImplementation != ProbeImplementation:
		return errors.New("probe implementation identity mismatch")
	case probe.HashBackend != HashBackend:
		return errors.New("hash backend identity mismatch")
	case probe.PowerShellEdition != "Desktop" || probe.PowerShellMajor != 5 || probe.PowerShellMinor != 1:
		return errors.New("probe PowerShell identity mismatch")
	case !probe.HostProcessIs64Bit:
		return errors.New("probe did not run in a 64-bit process")
	case probe.ToolClass != ToolClass:
		return errors.New("unexpected tool class")
	case probe.RuntimeLaunched || probe.TraceCaptured || probe.GameOrMO2Accessed || probe.InstallationPerformed || probe.NetworkOperationRequested || probe.LocalAbsolutePathEmitted:
		return errors.New("identity probe exceeded its read-only privacy boundary")
	case probe.DrawCallCountNonProxyProven || probe.ShaderCompileDurationNonProxyProven:
		return errors.New("identity probe cannot claim native measurement capability")
	case probe.Status != ProbeStatus || probe.ProbeStage != ProbeStage:
		return errors.New("identity probe did not complete in the expected pending-capability state")
	case probe.CandidateCount != 1 || !probe.SelectedTargetWindowsX64:
		return errors.New("identity probe did not select exactly one target-Windows-x64 candidate")
	case !versionPattern.MatchString(probe.CLIVersion):
		return errors.New("CLI version identity is invalid")
	case probe.FileVersion != "" && !versionPattern.MatchString(probe.FileVersion):
		return errors.New("file version identity is invalid")
	case probe.ProductVersion != "" && !versionPattern.MatchString(probe.ProductVersion):
		return errors.New("product version identity is invalid")
	case !hashPattern.MatchString(probe.ExecutableSHA256):
		return errors.New("executable SHA-256 identity is invalid")
	case !hashPattern.MatchString(probe.ToolDirectoryManifestSHA256):
		return errors.New("tool-directory manifest SHA-256 identity is invalid")
	case !hashPattern.MatchString(probe.SignerCertificateSHA256):
		return errors.New("signer-certificate SHA-256 identity is invalid")
	case !hashPattern.MatchString(probe.ProfileHelpSHA256):
		return errors.New("profile-help SHA-256 identity is invalid")
	case probe.ExecutableSHA256 == probe.ToolDirectoryManifestSHA256 ||
		probe.ExecutableSHA256 == probe.SignerCertificateSHA256 ||
		probe.ExecutableSHA256 == probe.ProfileHelpSHA256 ||
		probe.ToolDirectoryManifestSHA256 == probe.SignerCertificateSHA256 ||
		probe.ToolDirectoryManifestSHA256 == probe.ProfileHelpSHA256 ||
		probe.SignerCertificateSHA256 == probe.ProfileHelpSHA256:
		return errors.New("tool identity hashes must be distinct")
	case probe.ToolDirectoryFileCount == 0 || probe.ToolDirectoryFileCount > MaxToolDirectoryFiles:
		return errors.New("tool-directory file count is out of range")
	case probe.ToolDirectoryTotalBytes == 0 || probe.ToolDirectoryTotalBytes > MaxToolDirectoryBytes:
		return errors.New("tool-directory byte count is out of range")
	case probe.SignatureStatus != "Valid" || !probe.SignatureValid:
		return errors.New("Authenticode signature was not valid")
	case probe.VersionQueryExitCode != 0 || probe.ProfileHelpExitCode != 0:
		return errors.New("version or profile-help query did not complete successfully")
	case probe.NextRequiredEvidence != NextEvidence:
		return errors.New("next required evidence identity mismatch")
	default:
		return nil
	}
}

func requireExactKeys(raw map[string]json.RawMessage, expected []string) error {
	allowed := make(map[string]struct{}, len(expected))
	for _, key := range expected {
		allowed[key] = struct{}{}
		if _, ok := raw[key]; !ok {
			return fmt.Errorf("Phase G tool identity probe missing field %q", key)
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
			return fmt.Errorf("Phase G tool identity probe has unknown fields %v", unknown)
		}
		return errors.New("Phase G tool identity probe field cardinality mismatch")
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
		return errors.New("trailing JSON after Phase G tool identity probe")
	default:
		return fmt.Errorf("decode trailing Phase G tool identity data: %w", err)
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
