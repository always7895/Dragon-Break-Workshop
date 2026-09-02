package phasegtoolidentity

import (
	"encoding/json"
	"reflect"
	"strings"
	"testing"
)

func TestAdmitBytesIdentityBoundCapabilityUnproven(t *testing.T) {
	data := mustProbeJSON(t, validProbe())
	decision, err := AdmitBytes(data)
	if err != nil {
		t.Fatalf("valid identity probe rejected: %v", err)
	}
	if decision.Status != StatusIdentityAdmitted ||
		!decision.IdentityAdmitted ||
		decision.ExactToolQualified ||
		!decision.ReadyForSyntheticCapabilityProof ||
		decision.ReadyForRuntimeMeasurementAuthorization ||
		decision.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" ||
		decision.RuntimeActionAuthorized ||
		decision.ActionPerformed ||
		decision.NextRequiredEvidence != NextEvidence {
		t.Fatalf("unexpected admission decision: %+v", decision)
	}
	if decision.D3D11HelpAdvertised {
		t.Fatal("D3D11 help advertisement was manufactured")
	}
	wantWarnings := []string{
		"D3D11_NOT_ADVERTISED_BY_PROFILE_HELP",
		"FILE_VERSION_METADATA_ABSENT",
		"PRODUCT_VERSION_METADATA_ABSENT",
	}
	if !reflect.DeepEqual(decision.Warnings, wantWarnings) {
		t.Fatalf("warnings = %v, want %v", decision.Warnings, wantWarnings)
	}
	for _, requirement := range []string{
		"D3D11_HELP_ADVERTISEMENT",
		"D3D11_SYNTHETIC_TRACE_CAPABILITY_PROOF",
		"DRAW_CALL_COUNT_NON_PROXY",
		"SHADER_COMPILE_DURATION_NON_PROXY",
	} {
		if !contains(decision.MissingRequirements, requirement) {
			t.Fatalf("missing requirement %q was not retained: %v", requirement, decision.MissingRequirements)
		}
	}
	second, err := AdmitBytes(data)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(decision, second) {
		t.Fatal("admission decision is not deterministic")
	}
}

func TestDecodeStrictRejectsMissingUnknownDuplicateTrailingAndOversize(t *testing.T) {
	valid := mustProbeJSON(t, validProbe())

	var object map[string]any
	if err := json.Unmarshal(valid, &object); err != nil {
		t.Fatal(err)
	}

	missing := cloneMap(object)
	delete(missing, "signature_valid")

	unknown := cloneMap(object)
	unknown["unexpected_field"] = true

	duplicate := strings.TrimSuffix(string(valid), "}") + `,"status":"IDENTITY_BOUND_CAPABILITY_PROOF_PENDING"}`

	cases := map[string][]byte{
		"missing":   mustAnyJSON(t, missing),
		"unknown":   mustAnyJSON(t, unknown),
		"duplicate": []byte(duplicate),
		"trailing":  append(append([]byte(nil), valid...), []byte(` {}`)...),
		"oversize":  make([]byte, MaxProbeBytes+1),
	}
	for name, data := range cases {
		t.Run(name, func(t *testing.T) {
			if _, err := DecodeStrict(data); err == nil {
				t.Fatalf("%s evidence did not fail closed", name)
			}
		})
	}
}

func TestAdmitBytesRejectsScopeWideningAndIdentityDrift(t *testing.T) {
	cases := map[string]func(*Probe){
		"runtime launched":          func(p *Probe) { p.RuntimeLaunched = true },
		"trace captured":            func(p *Probe) { p.TraceCaptured = true },
		"game accessed":             func(p *Probe) { p.GameOrMO2Accessed = true },
		"installation performed":    func(p *Probe) { p.InstallationPerformed = true },
		"network requested":         func(p *Probe) { p.NetworkOperationRequested = true },
		"path emitted":              func(p *Probe) { p.LocalAbsolutePathEmitted = true },
		"draw capability claimed":   func(p *Probe) { p.DrawCallCountNonProxyProven = true },
		"shader capability claimed": func(p *Probe) { p.ShaderCompileDurationNonProxyProven = true },
		"candidate ambiguity":       func(p *Probe) { p.CandidateCount = 2 },
		"wrong target":              func(p *Probe) { p.SelectedTargetWindowsX64 = false },
		"invalid signature":         func(p *Probe) { p.SignatureValid = false },
		"failed version query":      func(p *Probe) { p.VersionQueryExitCode = 1 },
		"failed help query":         func(p *Probe) { p.ProfileHelpExitCode = 1 },
		"invalid hash":              func(p *Probe) { p.ExecutableSHA256 = "BAD" },
		"wrong next evidence":       func(p *Probe) { p.NextRequiredEvidence = "RUNTIME_CAPTURE" },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			probe := validProbe()
			mutate(&probe)
			if _, err := AdmitBytes(mustProbeJSON(t, probe)); err == nil {
				t.Fatalf("%s evidence did not fail closed", name)
			}
		})
	}
}

func TestD3D11HelpAdvertisementAloneDoesNotQualifyTool(t *testing.T) {
	probe := validProbe()
	probe.D3D11TraceAdvertised = true
	decision, err := AdmitBytes(mustProbeJSON(t, probe))
	if err != nil {
		t.Fatal(err)
	}
	if decision.ExactToolQualified ||
		decision.ReadyForRuntimeMeasurementAuthorization ||
		!decision.ReadyForSyntheticCapabilityProof {
		t.Fatalf("help advertisement was incorrectly promoted to capability proof: %+v", decision)
	}
	if contains(decision.MissingRequirements, "D3D11_HELP_ADVERTISEMENT") {
		t.Fatal("present help advertisement remained listed as missing")
	}
	if !contains(decision.MissingRequirements, "D3D11_SYNTHETIC_TRACE_CAPABILITY_PROOF") {
		t.Fatal("synthetic trace proof requirement was lost")
	}
}

func validProbe() Probe {
	return Probe{
		SchemaVersion:                       ProbeSchemaVersion,
		ProbeImplementation:                 ProbeImplementation,
		HashBackend:                         HashBackend,
		PowerShellEdition:                   "Desktop",
		PowerShellMajor:                     5,
		PowerShellMinor:                     1,
		HostProcessIs64Bit:                  true,
		ToolClass:                           ToolClass,
		RuntimeLaunched:                     false,
		TraceCaptured:                       false,
		GameOrMO2Accessed:                   false,
		InstallationPerformed:               false,
		NetworkOperationRequested:           false,
		LocalAbsolutePathEmitted:            false,
		DrawCallCountNonProxyProven:         false,
		ShaderCompileDurationNonProxyProven: false,
		Status:                              ProbeStatus,
		ProbeStage:                          ProbeStage,
		CandidateCount:                      1,
		SelectedTargetWindowsX64:            true,
		CLIVersion:                          "2026.1.3.425",
		FileVersion:                         "",
		ProductVersion:                      "",
		ExecutableSHA256:                    strings.Repeat("A", 64),
		ToolDirectoryManifestSHA256:         strings.Repeat("B", 64),
		ToolDirectoryFileCount:              1626,
		ToolDirectoryTotalBytes:             345128274,
		SignerCertificateSHA256:             strings.Repeat("C", 64),
		SignatureStatus:                     "Valid",
		SignatureValid:                      true,
		ProfileHelpSHA256:                   strings.Repeat("D", 64),
		VersionQueryExitCode:                0,
		ProfileHelpExitCode:                 0,
		D3D11TraceAdvertised:                false,
		NextRequiredEvidence:                NextEvidence,
	}
}

func mustProbeJSON(t *testing.T, probe Probe) []byte {
	t.Helper()
	return mustAnyJSON(t, probe)
}

func mustAnyJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func cloneMap(input map[string]any) map[string]any {
	output := make(map[string]any, len(input))
	for key, value := range input {
		output[key] = value
	}
	return output
}

func contains(values []string, want string) bool {
	for _, value := range values {
		if value == want {
			return true
		}
	}
	return false
}
