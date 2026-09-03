package phasegd3d11helpadmission

import (
	"encoding/json"
	"reflect"
	"strings"
	"testing"
)

func TestAdmitBytesPreservesIncompleteQueryWithoutNegativeCapabilityClaim(t *testing.T) {
	data := mustProbeJSON(t, validProbe())
	first, err := AdmitBytes(data)
	if err != nil {
		t.Fatalf("valid incomplete-query probe rejected: %v", err)
	}
	second, err := AdmitBytes(data)
	if err != nil {
		t.Fatalf("second admission failed: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("admission is not deterministic")
	}
	if first.Status != DecisionStatus ||
		!first.IdentityContinuity ||
		first.TraceHelpQueryCompleted ||
		first.TraceHelpExitCode != 1 ||
		first.D3D11CapabilityStatus != "UNKNOWN_QUERY_INCOMPLETE" ||
		!first.ReadyForExactArgumentAcceptancePlan ||
		first.ReadyForSyntheticTrace ||
		first.ReadyForRuntimeMeasurementAuthorization ||
		first.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" ||
		first.RuntimeActionAuthorized ||
		first.ActionPerformed ||
		first.NextRequiredEvidence != DecisionNextStage {
		t.Fatalf("incomplete-query decision drifted: %+v", first)
	}
	wantFindings := []string{
		"D3D11_CAPABILITY_NOT_DETERMINED_BY_INCOMPLETE_QUERY",
		"TOOL_DIRECTORY_MANIFEST_NOT_RECHECKED",
		"TRACE_HELP_QUERY_EXIT_NONZERO",
	}
	if !reflect.DeepEqual(first.Findings, wantFindings) {
		t.Fatalf("findings = %v, want %v", first.Findings, wantFindings)
	}
}

func TestDecodeStrictRejectsMissingDuplicateUnknownAndTrailingData(t *testing.T) {
	valid := mustProbeJSON(t, validProbe())
	var raw map[string]any
	if err := json.Unmarshal(valid, &raw); err != nil {
		t.Fatal(err)
	}

	missing := cloneMap(raw)
	delete(missing, "identity_continuity")

	unknown := cloneMap(raw)
	unknown["unreviewed_field"] = false

	duplicate := strings.TrimSuffix(string(valid), "}") + `,"status":"CAPABILITY_QUERY_INCOMPLETE"}`
	cases := map[string][]byte{
		"missing":   mustJSON(t, missing),
		"unknown":   mustJSON(t, unknown),
		"duplicate": []byte(duplicate),
		"trailing":  append(append([]byte(nil), valid...), []byte(` {}`)...),
	}
	for name, data := range cases {
		t.Run(name, func(t *testing.T) {
			if _, err := DecodeStrict(data); err == nil {
				t.Fatalf("%s input did not fail closed", name)
			}
		})
	}
}

func TestDecodeStrictRejectsCapabilityOrAuthorityWidening(t *testing.T) {
	tests := map[string]func(*Probe){
		"target launched":                func(p *Probe) { p.TargetLaunched = true },
		"trace captured":                 func(p *Probe) { p.TraceCaptured = true },
		"raw help persisted":             func(p *Probe) { p.RawHelpTextPersisted = true },
		"draw-call proof claimed":        func(p *Probe) { p.DrawCallCountNonProxyProven = true },
		"shader proof claimed":           func(p *Probe) { p.ShaderCompileDurationNonProxyProven = true },
		"exact tool qualified":           func(p *Probe) { p.ExactToolQualified = true },
		"runtime authority granted":      func(p *Probe) { p.RuntimeAuthorityGranted = true },
		"synthetic trace authorized":     func(p *Probe) { p.SyntheticTraceAuthorized = true },
		"event182 authorized":            func(p *Probe) { p.Event182Authorized = true },
		"D3D11 advertised despite error": func(p *Probe) { p.D3D11TraceAdvertised = true },
	}
	for name, mutate := range tests {
		t.Run(name, func(t *testing.T) {
			probe := validProbe()
			mutate(&probe)
			if _, err := DecodeStrict(mustProbeJSON(t, probe)); err == nil {
				t.Fatal("widened probe did not fail closed")
			}
		})
	}
}

func TestDecodeStrictRequiresExactIdentityAndObservedExitCode(t *testing.T) {
	tests := map[string]func(*Probe){
		"identity continuity false": func(p *Probe) { p.IdentityContinuity = false },
		"signature invalid":         func(p *Probe) { p.SignatureValid = false },
		"bad version":               func(p *Probe) { p.CLIVersion = "latest" },
		"bad hash":                  func(p *Probe) { p.TraceHelpSHA256 = "short" },
		"duplicate hashes":          func(p *Probe) { p.TraceHelpSHA256 = p.ProfileHelpSHA256 },
		"manifest rechecked true":   func(p *Probe) { p.ToolDirectoryManifestRechecked = true },
		"unexpected exit zero":      func(p *Probe) { p.TraceHelpExitCode = 0 },
		"unexpected exit two":       func(p *Probe) { p.TraceHelpExitCode = 2 },
		"wrong next evidence":       func(p *Probe) { p.NextRequiredEvidence = DecisionNextStage },
	}
	for name, mutate := range tests {
		t.Run(name, func(t *testing.T) {
			probe := validProbe()
			mutate(&probe)
			if _, err := DecodeStrict(mustProbeJSON(t, probe)); err == nil {
				t.Fatal("identity or observed-query drift did not fail closed")
			}
		})
	}
}

func validProbe() Probe {
	return Probe{
		SchemaVersion:                       ProbeSchemaVersion,
		ProbeImplementation:                 ProbeImplementation,
		CommandFamily:                       CommandFamily,
		TargetLaunched:                      false,
		RuntimeLaunched:                     false,
		TraceCaptured:                       false,
		TraceOutputCreated:                  false,
		GameOrMO2Accessed:                   false,
		InstallationPerformed:               false,
		NetworkOperationRequested:           false,
		PersistentMutationPerformed:         false,
		RawHelpTextPersisted:                false,
		LocalAbsolutePathEmitted:            false,
		DrawCallCountNonProxyProven:         false,
		ShaderCompileDurationNonProxyProven: false,
		ExactToolQualified:                  false,
		RuntimeAuthorityGranted:             false,
		SyntheticTraceAuthorized:            false,
		Event182Authorized:                  false,
		Status:                              ProbeStatus,
		ProbeStage:                          ProbeStage,
		IdentityContinuity:                  true,
		ExecutableSHA256:                    strings.Repeat("A", 64),
		SignerCertificateSHA256:             strings.Repeat("B", 64),
		SignatureValid:                      true,
		CLIVersion:                          "2026.1.3.425",
		ProfileHelpSHA256:                   strings.Repeat("C", 64),
		ToolDirectoryManifestSHA256:         strings.Repeat("D", 64),
		ToolDirectoryManifestRechecked:      false,
		TraceHelpExitCode:                   1,
		TraceHelpSHA256:                     strings.Repeat("E", 64),
		D3D11TraceAdvertised:                false,
		NextRequiredEvidence:                ProbeNextEvidence,
	}
}

func mustProbeJSON(t *testing.T, probe Probe) []byte {
	t.Helper()
	return mustJSON(t, probe)
}

func mustJSON(t *testing.T, value any) []byte {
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
