package localtoolattestation

import (
	"encoding/json"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/localtoolregistry"
)

func TestBuildAttestationSetPreservesCapabilityBoundariesAndNoRuntimeAuthority(t *testing.T) {
	reg := validRegistration(t, true)
	inputs := validMixedEvidence(reg)
	set, err := BuildAttestationSet(reg, inputs)
	if err != nil {
		t.Fatalf("BuildAttestationSet() error = %v", err)
	}
	if err := ValidateAttestationSet(reg, set); err != nil {
		t.Fatalf("ValidateAttestationSet() error = %v", err)
	}
	if set.CapabilitySubstitutionAllowed || set.RuntimeExecutionAuthorized || set.GameOrMO2ExecutionAuthorized || set.FilesystemMutationAuthorized {
		t.Fatal("attestation set widened capability or runtime authority")
	}
	if len(set.Attestations) != len(CanonicalCapabilities()) {
		t.Fatalf("attestation count = %d", len(set.Attestations))
	}
	encoded, err := json.Marshal(set)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(encoded), "PRIVATE_") {
		t.Fatal("attestation set leaked private discovery location material")
	}

	toolbar, err := AttestedToolbar(reg, set)
	if err != nil {
		t.Fatalf("AttestedToolbar() error = %v", err)
	}
	wantStates := []string{
		ToolbarReadyForSeparateRuntimeGate,
		ToolbarReadyForSeparateRuntimeGate,
		ToolbarBlockedUnsupported,
		ToolbarBlockedUnknown,
		ToolbarReadyForSeparateRuntimeGate,
		ToolbarReadyForSeparateRuntimeGate,
		ToolbarReadyForSeparateRuntimeGate,
	}
	for i, action := range toolbar {
		if action.Capability != CanonicalCapabilities()[i] || action.State != wantStates[i] || !action.RequiresSeparateRuntimeGate || action.RuntimeExecutionAuthorized {
			t.Fatalf("toolbar[%d] widened or drifted: %#v", i, action)
		}
	}
}

func TestPapyrusSupportedRequiresExactCompilerHeaderAndIncludeOrderEvidence(t *testing.T) {
	reg := validRegistration(t, true)
	base := validSupportedEvidence(reg, localtoolregistry.CapabilityPapyrusCompile)
	if _, err := AttestCapability(reg, base); err != nil {
		t.Fatalf("valid Papyrus evidence rejected: %v", err)
	}

	tests := map[string]func(*CapabilityEvidence){
		"compiler drift": func(in *CapabilityEvidence) { in.Papyrus.Compiler.Version = "9.9.9" },
		"header drift":   func(in *CapabilityEvidence) { in.Papyrus.Headers.ManifestSHA256 = sha("E") },
		"include duplicate": func(in *CapabilityEvidence) {
			in.Papyrus.IncludeOrder[1].IncludeSetID = in.Papyrus.IncludeOrder[0].IncludeSetID
		},
		"include order missing": func(in *CapabilityEvidence) { in.Papyrus.IncludeOrder = nil },
		"probe authority widened": func(in *CapabilityEvidence) {
			in.Papyrus.RuntimeAuthorityFromProbe = true
		},
		"wrong launch mode": func(in *CapabilityEvidence) { in.ObservedLaunchMode = localtoolregistry.LaunchModeMO2VFS },
	}
	for name, mutate := range tests {
		t.Run(name, func(t *testing.T) {
			in := cloneEvidence(base)
			mutate(&in)
			if _, err := AttestCapability(reg, in); err == nil {
				t.Fatal("invalid Papyrus evidence unexpectedly accepted")
			}
		})
	}
}

func TestPluginValidationRequiresNoSaveOrDisposedCopy(t *testing.T) {
	reg := validRegistration(t, true)
	base := validSupportedEvidence(reg, localtoolregistry.CapabilityPluginLoadValidate)
	if _, err := AttestCapability(reg, base); err != nil {
		t.Fatalf("valid NO_SAVE evidence rejected: %v", err)
	}

	save := cloneEvidence(base)
	save.PluginValidation.SaveObserved = true
	if _, err := AttestCapability(reg, save); err == nil {
		t.Fatal("NO_SAVE evidence accepted an observed save")
	}

	disposable := cloneEvidence(base)
	disposable.PluginValidation.Policy = PluginValidationDisposableCopy
	disposable.PluginValidation.DisposableCopyID = "DISPOSABLE_COPY_0001"
	disposable.PluginValidation.DisposableCopyDisposed = true
	disposable.PluginValidation.SaveObserved = true
	if _, err := AttestCapability(reg, disposable); err != nil {
		t.Fatalf("valid disposable-copy evidence rejected: %v", err)
	}

	notDisposed := cloneEvidence(disposable)
	notDisposed.PluginValidation.DisposableCopyDisposed = false
	if _, err := AttestCapability(reg, notDisposed); err == nil {
		t.Fatal("undisposed disposable-copy evidence unexpectedly accepted")
	}
}

func TestIsolatedOutputCapabilitiesRejectMutationAndCapabilitySubstitution(t *testing.T) {
	reg := validRegistration(t, true)
	base := validSupportedEvidence(reg, localtoolregistry.CapabilityNavmeshAuthoring)
	if _, err := AttestCapability(reg, base); err != nil {
		t.Fatalf("valid isolated-output evidence rejected: %v", err)
	}

	tests := map[string]func(*CapabilityEvidence){
		"substituted output kind": func(in *CapabilityEvidence) {
			in.IsolatedOutput.OutputKind = localtoolregistry.CapabilityFaceGenGeneration
		},
		"source mutation":      func(in *CapabilityEvidence) { in.IsolatedOutput.SourceMutationObserved = true },
		"game data write":      func(in *CapabilityEvidence) { in.IsolatedOutput.GameDataWriteObserved = true },
		"promotion bypass":     func(in *CapabilityEvidence) { in.IsolatedOutput.PromotionRequired = false },
		"persistent workspace": func(in *CapabilityEvidence) { in.IsolatedOutput.DisposableWorkspace = false },
		"runtime authority":    func(in *CapabilityEvidence) { in.IsolatedOutput.RuntimeAuthorityGranted = true },
	}
	for name, mutate := range tests {
		t.Run(name, func(t *testing.T) {
			in := cloneEvidence(base)
			mutate(&in)
			if _, err := AttestCapability(reg, in); err == nil {
				t.Fatal("unsafe isolated-output evidence unexpectedly accepted")
			}
		})
	}
}

func TestUnsupportedAndUnknownCannotCarryPositiveCapabilityEvidence(t *testing.T) {
	reg := validRegistration(t, true)
	for _, state := range []string{StateUnsupported, StateUnknown} {
		in := validUnsupportedEvidence(reg, localtoolregistry.CapabilityPapyrusCompile, state)
		if _, err := AttestCapability(reg, in); err != nil {
			t.Fatalf("valid %s evidence rejected: %v", state, err)
		}

		withPositive := in
		withPositive.Papyrus = validPapyrusEvidence(reg)
		if _, err := AttestCapability(reg, withPositive); err == nil {
			t.Fatalf("%s accepted positive Papyrus evidence", state)
		}

		verified := in
		verified.ReasonCode = "VERIFIED"
		if _, err := AttestCapability(reg, verified); err == nil {
			t.Fatalf("%s accepted VERIFIED reason", state)
		}

		mode := in
		mode.ObservedLaunchMode = localtoolregistry.LaunchModeIsolatedWorkspace
		if _, err := AttestCapability(reg, mode); err == nil {
			t.Fatalf("%s accepted an observed positive launch mode", state)
		}
	}
}

func TestSupportedEvidenceUsesLeastPrivilegedAvailableMode(t *testing.T) {
	reg := validRegistration(t, false)
	in := validSupportedEvidence(reg, localtoolregistry.CapabilityPapyrusCompile)
	in.ObservedLaunchMode = localtoolregistry.LaunchModeIsolatedWorkspace
	if _, err := AttestCapability(reg, in); err == nil {
		t.Fatal("unavailable isolated mode unexpectedly accepted")
	}
	in.ObservedLaunchMode = localtoolregistry.LaunchModeMO2VFS
	if _, err := AttestCapability(reg, in); err != nil {
		t.Fatalf("least-privileged available MO2 VFS mode rejected: %v", err)
	}
}

func TestAttestationSetRejectsOrderTamperAndRegistrationDrift(t *testing.T) {
	reg := validRegistration(t, true)
	inputs := validMixedEvidence(reg)
	inputs[0], inputs[1] = inputs[1], inputs[0]
	if _, err := BuildAttestationSet(reg, inputs); err == nil {
		t.Fatal("noncanonical capability order unexpectedly accepted")
	}

	set, err := BuildAttestationSet(reg, validMixedEvidence(reg))
	if err != nil {
		t.Fatal(err)
	}
	tampered := set
	tampered.Attestations = append([]CapabilityAttestation(nil), set.Attestations...)
	tampered.Attestations[0].EvidenceID = "EVIDENCE_TAMPERED_0001"
	if err := ValidateAttestationSet(reg, tampered); err == nil {
		t.Fatal("tampered attestation unexpectedly validated")
	}

	driftedReg := validRegistrationWithToolID(t, "TOOL_CREATIONKIT_0002", true)
	if err := ValidateAttestationSet(driftedReg, set); err == nil {
		t.Fatal("attestation set unexpectedly validated against a different registration")
	}
}

func validMixedEvidence(reg localtoolregistry.ToolRegistration) []CapabilityEvidence {
	return []CapabilityEvidence{
		validSupportedEvidence(reg, localtoolregistry.CapabilityPapyrusCompile),
		validSupportedEvidence(reg, localtoolregistry.CapabilityPluginLoadValidate),
		validUnsupportedEvidence(reg, localtoolregistry.CapabilityPluginAuthoring, StateUnsupported),
		validUnsupportedEvidence(reg, localtoolregistry.CapabilityQuestDialogueAuthoring, StateUnknown),
		validSupportedEvidence(reg, localtoolregistry.CapabilityNavmeshAuthoring),
		validSupportedEvidence(reg, localtoolregistry.CapabilityFaceGenGeneration),
		validSupportedEvidence(reg, localtoolregistry.CapabilityArchivePackaging),
	}
}

func validSupportedEvidence(reg localtoolregistry.ToolRegistration, capability string) CapabilityEvidence {
	in := CapabilityEvidence{
		Capability:         capability,
		State:              StateSupported,
		ReasonCode:         "VERIFIED",
		RegistrationSHA256: reg.RegistrationSHA256,
		EvidenceID:         "EVIDENCE_RECORD_0001",
		EvidenceSHA256:     sha("A"),
		ObservedLaunchMode: preferredModeFor(reg, capability),
	}
	switch capability {
	case localtoolregistry.CapabilityPapyrusCompile:
		in.Papyrus = validPapyrusEvidence(reg)
	case localtoolregistry.CapabilityPluginLoadValidate:
		in.PluginValidation = &PluginValidationEvidence{
			Policy:               PluginValidationNoSave,
			PluginInputSHA256:    sha("B"),
			ObservedSourceSHA256: sha("B"),
			SourcePreserved:      true,
			ExternalProbeOnly:    true,
		}
	default:
		in.IsolatedOutput = &IsolatedOutputEvidence{
			OutputKind:           capability,
			WorkspaceID:          "ISOLATED_WORKSPACE_0001",
			OutputManifestSHA256: sha("C"),
			DisposableWorkspace:  true,
			PromotionRequired:    true,
			ExternalProbeOnly:    true,
		}
	}
	return in
}

func validUnsupportedEvidence(reg localtoolregistry.ToolRegistration, capability, state string) CapabilityEvidence {
	return CapabilityEvidence{
		Capability:         capability,
		State:              state,
		ReasonCode:         "NOT_VERIFIED",
		RegistrationSHA256: reg.RegistrationSHA256,
		EvidenceID:         "EVIDENCE_RECORD_0002",
		EvidenceSHA256:     sha("D"),
	}
}

func validPapyrusEvidence(reg localtoolregistry.ToolRegistration) *PapyrusEvidence {
	return &PapyrusEvidence{
		Compiler: reg.Compiler,
		Headers:  reg.Headers,
		IncludeOrder: []IncludeSetIdentity{
			{IncludeSetID: "PAPYRUS_INCLUDE_0001", ManifestSHA256: sha("3")},
			{IncludeSetID: "PAPYRUS_INCLUDE_0002", ManifestSHA256: sha("4")},
		},
		CompileProbeSourceSHA256: sha("5"),
		CompileProbeOutputSHA256: sha("6"),
		WarningsAsErrors:         true,
		ExternalProbeOnly:        true,
	}
}

func preferredModeFor(reg localtoolregistry.ToolRegistration, capability string) string {
	action, err := localtoolregistry.PlanToolbarAction(reg, capability)
	if err != nil {
		return ""
	}
	return action.PreferredAvailableMode
}

func cloneEvidence(in CapabilityEvidence) CapabilityEvidence {
	out := in
	if in.Papyrus != nil {
		copy := *in.Papyrus
		copy.IncludeOrder = append([]IncludeSetIdentity(nil), in.Papyrus.IncludeOrder...)
		out.Papyrus = &copy
	}
	if in.PluginValidation != nil {
		copy := *in.PluginValidation
		out.PluginValidation = &copy
	}
	if in.IsolatedOutput != nil {
		copy := *in.IsolatedOutput
		out.IsolatedOutput = &copy
	}
	return out
}

func validRegistration(t *testing.T, isolatedAvailable bool) localtoolregistry.ToolRegistration {
	return validRegistrationWithToolID(t, "TOOL_CREATIONKIT_0001", isolatedAvailable)
}

func validRegistrationWithToolID(t *testing.T, toolID string, isolatedAvailable bool) localtoolregistry.ToolRegistration {
	t.Helper()
	input := localtoolregistry.PrivateDiscoveryEvidence{
		ToolType:             localtoolregistry.ToolTypeCreationKitSkyrimSE,
		ExecutablePath:       "PRIVATE_EXECUTABLE_LOCATION",
		RootPath:             "PRIVATE_ROOT_LOCATION",
		ToolID:               toolID,
		RootID:               "ROOT_CREATIONKIT_0001",
		ExecutableVersion:    "1.6.1378.1",
		ProductVersion:       "1.6.1378.1",
		PEArchitecture:       localtoolregistry.PEArchitectureAMD64,
		ExecutableSize:       123456789,
		ExecutableSHA256:     sha("1"),
		RuntimeChannel:       "skyrim_se_ae",
		SignerAvailable:      true,
		SignerEvidenceSHA256: sha("2"),
		Compiler: localtoolregistry.CompilerIdentity{
			CompilerID:       "COMPILER_PAPYRUS_0001",
			Version:          "2.0.0",
			PEArchitecture:   localtoolregistry.PEArchitectureAMD64,
			ExecutableSize:   543210,
			ExecutableSHA256: sha("3"),
		},
		Headers: localtoolregistry.HeaderSetIdentity{
			HeaderSetID:    "HEADERS_PAPYRUS_0001",
			ManifestSHA256: sha("4"),
		},
		LaunchContexts: []localtoolregistry.PrivateLaunchContextEvidence{
			{Mode: localtoolregistry.LaunchModeIsolatedWorkspace, ContextPath: "PRIVATE_ISOLATED_LOCATION", ContextID: "ISOLATED_CONTEXT_0001", Available: isolatedAvailable},
			{Mode: localtoolregistry.LaunchModeMO2VFS, ContextPath: "PRIVATE_MO2_LOCATION", ContextID: "MO2_CONTEXT_000000001", Available: true, WrapperID: "MO2_WRAPPER_000000001", WrapperSHA256: sha("5")},
			{Mode: localtoolregistry.LaunchModeNative, ContextPath: "PRIVATE_NATIVE_LOCATION", ContextID: "NATIVE_CONTEXT_00001", Available: true},
		},
	}
	reg, err := localtoolregistry.RegisterCreationKit(input)
	if err != nil {
		t.Fatalf("RegisterCreationKit() error = %v", err)
	}
	return reg
}

func sha(ch string) string {
	return strings.Repeat(ch, 64)
}
