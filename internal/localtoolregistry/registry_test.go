package localtoolregistry

import (
	"encoding/json"
	"reflect"
	"strings"
	"testing"
)

func TestRegisterCreationKitRedactsPrivatePathsAndBuildsBlockedToolbar(t *testing.T) {
	input := validDiscovery()
	reg, err := RegisterCreationKit(input)
	if err != nil {
		t.Fatalf("RegisterCreationKit() error = %v", err)
	}
	if err := ValidateRegistration(reg); err != nil {
		t.Fatalf("ValidateRegistration() error = %v", err)
	}
	encoded, err := json.Marshal(reg)
	if err != nil {
		t.Fatal(err)
	}
	text := string(encoded)
	for _, forbidden := range []string{input.ExecutablePath, input.RootPath, input.LaunchContexts[0].ContextPath, input.LaunchContexts[1].ContextPath, input.LaunchContexts[2].ContextPath} {
		if strings.Contains(text, forbidden) {
			t.Fatalf("durable registration leaked private path %q", forbidden)
		}
	}
	if reg.RuntimeExecutionAuthorized || reg.GameOrMO2ExecutionAuthorized || reg.FilesystemMutationAuthorized {
		t.Fatal("Phase A registration widened execution or mutation authority")
	}

	actions, err := Toolbar(reg)
	if err != nil {
		t.Fatalf("Toolbar() error = %v", err)
	}
	if len(actions) != len(capabilityOrder) {
		t.Fatalf("toolbar actions = %d, want %d", len(actions), len(capabilityOrder))
	}
	for i, action := range actions {
		if action.Capability != capabilityOrder[i] {
			t.Fatalf("action[%d] capability = %q, want %q", i, action.Capability, capabilityOrder[i])
		}
		if action.State != ToolbarStateBlocked || !action.CapabilityAttestationRequired || action.RuntimeExecutionAuthorized || !action.RequiresSeparateRuntimeGate {
			t.Fatalf("action[%d] safety state widened: %#v", i, action)
		}
		if action.PreferredAvailableMode != LaunchModeIsolatedWorkspace {
			t.Fatalf("action[%d] preferred mode = %q, want isolated workspace", i, action.PreferredAvailableMode)
		}
	}
}

func TestPlanToolbarActionUsesExactCapabilityAndNoSubstitution(t *testing.T) {
	reg := mustRegister(t, validDiscovery())
	action, err := PlanToolbarAction(reg, CapabilityPluginLoadValidate)
	if err != nil {
		t.Fatalf("PlanToolbarAction() error = %v", err)
	}
	if action.Capability != CapabilityPluginLoadValidate || action.RuntimeExecutionAuthorized {
		t.Fatalf("unexpected action: %#v", action)
	}
	if _, err := PlanToolbarAction(reg, "plugin_load_and_save"); err == nil {
		t.Fatal("unknown capability was substituted instead of rejected")
	}
}

func TestPlanToolbarActionFailsClosedWhenNoAllowedContextIsAvailable(t *testing.T) {
	input := validDiscovery()
	input.LaunchContexts[0].Available = false
	reg := mustRegister(t, input)
	if _, err := PlanToolbarAction(reg, CapabilityPluginAuthoring); err == nil {
		t.Fatal("plugin authoring should fail closed without isolated workspace context")
	}
	if action, err := PlanToolbarAction(reg, CapabilityPapyrusCompile); err != nil || action.PreferredAvailableMode != LaunchModeMO2VFS {
		t.Fatalf("papyrus compile should select MO2 VFS plan metadata without execution, action=%#v err=%v", action, err)
	}
}

func TestRegisterCreationKitRejectsUnsafeOrIncompleteDiscovery(t *testing.T) {
	tests := map[string]func(*PrivateDiscoveryEvidence){
		"wrong tool type":                   func(in *PrivateDiscoveryEvidence) { in.ToolType = "loot" },
		"raw path as tool id":               func(in *PrivateDiscoveryEvidence) { in.ToolID = `private\\CreationKit.exe` },
		"missing private path":              func(in *PrivateDiscoveryEvidence) { in.ExecutablePath = "" },
		"wrong architecture":                func(in *PrivateDiscoveryEvidence) { in.PEArchitecture = "386" },
		"missing executable hash":           func(in *PrivateDiscoveryEvidence) { in.ExecutableSHA256 = "" },
		"signer claimed without evidence":   func(in *PrivateDiscoveryEvidence) { in.SignerEvidenceSHA256 = "" },
		"signer evidence while unavailable": func(in *PrivateDiscoveryEvidence) { in.SignerAvailable = false },
		"missing compiler identity":         func(in *PrivateDiscoveryEvidence) { in.Compiler.CompilerID = "" },
		"missing header identity":           func(in *PrivateDiscoveryEvidence) { in.Headers.ManifestSHA256 = "" },
		"missing launch context":            func(in *PrivateDiscoveryEvidence) { in.LaunchContexts = in.LaunchContexts[:2] },
		"noncanonical launch context order": func(in *PrivateDiscoveryEvidence) {
			in.LaunchContexts[0], in.LaunchContexts[1] = in.LaunchContexts[1], in.LaunchContexts[0]
		},
		"available MO2 without wrapper": func(in *PrivateDiscoveryEvidence) { in.LaunchContexts[1].WrapperSHA256 = "" },
	}
	for name, mutate := range tests {
		t.Run(name, func(t *testing.T) {
			input := validDiscovery()
			mutate(&input)
			if _, err := RegisterCreationKit(input); err == nil {
				t.Fatal("unsafe/incomplete discovery unexpectedly accepted")
			}
		})
	}
}

func TestCompareDriftInvalidatesOnlyAffectedCapabilities(t *testing.T) {
	baseInput := validDiscovery()
	base := mustRegister(t, baseInput)

	t.Run("compiler and headers only invalidate papyrus", func(t *testing.T) {
		nextInput := baseInput
		nextInput.Compiler.Version = "2.1.0"
		nextInput.Compiler.ExecutableSHA256 = sha("c")
		nextInput.Headers.ManifestSHA256 = sha("d")
		next := mustRegister(t, nextInput)
		result, err := CompareDrift(base, next)
		if err != nil {
			t.Fatal(err)
		}
		if !reflect.DeepEqual(result.InvalidatedCapabilities, []string{CapabilityPapyrusCompile}) {
			t.Fatalf("invalidated = %#v, want papyrus only", result.InvalidatedCapabilities)
		}
	})

	t.Run("mo2 wrapper drift invalidates only capabilities that allow mo2", func(t *testing.T) {
		nextInput := baseInput
		nextInput.LaunchContexts = append([]PrivateLaunchContextEvidence(nil), baseInput.LaunchContexts...)
		nextInput.LaunchContexts[1].WrapperSHA256 = sha("e")
		next := mustRegister(t, nextInput)
		result, err := CompareDrift(base, next)
		if err != nil {
			t.Fatal(err)
		}
		want := []string{CapabilityPapyrusCompile, CapabilityPluginLoadValidate}
		if !reflect.DeepEqual(result.InvalidatedCapabilities, want) {
			t.Fatalf("invalidated = %#v, want %#v", result.InvalidatedCapabilities, want)
		}
	})

	t.Run("isolated workspace drift invalidates every capability", func(t *testing.T) {
		nextInput := baseInput
		nextInput.LaunchContexts = append([]PrivateLaunchContextEvidence(nil), baseInput.LaunchContexts...)
		nextInput.LaunchContexts[0].ContextID = "ISOLATED_CONTEXT_0002"
		next := mustRegister(t, nextInput)
		result, err := CompareDrift(base, next)
		if err != nil {
			t.Fatal(err)
		}
		if !reflect.DeepEqual(result.InvalidatedCapabilities, capabilityOrder) {
			t.Fatalf("invalidated = %#v, want all capabilities", result.InvalidatedCapabilities)
		}
	})
}

func TestCompareDriftRejectsDifferentOpaqueToolIdentity(t *testing.T) {
	baseInput := validDiscovery()
	base := mustRegister(t, baseInput)
	nextInput := baseInput
	nextInput.ToolID = "TOOL_CREATIONKIT_0002"
	next := mustRegister(t, nextInput)
	if _, err := CompareDrift(base, next); err == nil {
		t.Fatal("different opaque tool identity unexpectedly compared as drift")
	}
}

func TestPrivateDiscoveryEvidenceCannotBeSerializedOrLoggedWithPaths(t *testing.T) {
	input := validDiscovery()
	if _, err := json.Marshal(input); err == nil {
		t.Fatal("private discovery evidence unexpectedly serialized")
	}
	if got := input.String(); strings.Contains(got, input.ExecutablePath) || strings.Contains(got, input.RootPath) {
		t.Fatalf("String() leaked private path: %q", got)
	}
	if got := input.GoString(); strings.Contains(got, input.ExecutablePath) || strings.Contains(got, input.RootPath) {
		t.Fatalf("GoString() leaked private path: %q", got)
	}
}

type staticDiscoverySource struct {
	evidence PrivateDiscoveryEvidence
	err      error
}

func (s staticDiscoverySource) DiscoverCreationKitSkyrimSE() (PrivateDiscoveryEvidence, error) {
	return s.evidence, s.err
}

func TestDiscoverAndRegisterCreationKitPreservesPrivateBoundary(t *testing.T) {
	input := validDiscovery()
	reg, err := DiscoverAndRegisterCreationKit(staticDiscoverySource{evidence: input})
	if err != nil {
		t.Fatalf("DiscoverAndRegisterCreationKit() error = %v", err)
	}
	encoded, err := json.Marshal(reg)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(encoded), input.ExecutablePath) || strings.Contains(string(encoded), input.RootPath) {
		t.Fatal("discovery adapter leaked private paths into durable registration")
	}
}

func validDiscovery() PrivateDiscoveryEvidence {
	return PrivateDiscoveryEvidence{
		ToolType:             ToolTypeCreationKitSkyrimSE,
		ExecutablePath:       "PRIVATE_EXECUTABLE_LOCATION",
		RootPath:             "PRIVATE_ROOT_LOCATION",
		ToolID:               "TOOL_CREATIONKIT_0001",
		RootID:               "ROOT_CREATIONKIT_0001",
		ExecutableVersion:    "1.6.1378.1",
		ProductVersion:       "1.6.1378.1",
		PEArchitecture:       PEArchitectureAMD64,
		ExecutableSize:       123456789,
		ExecutableSHA256:     sha("a"),
		RuntimeChannel:       "skyrim_se_ae",
		SignerAvailable:      true,
		SignerEvidenceSHA256: sha("b"),
		Compiler: CompilerIdentity{
			CompilerID:       "COMPILER_PAPYRUS_0001",
			Version:          "2.0.0",
			PEArchitecture:   PEArchitectureAMD64,
			ExecutableSize:   543210,
			ExecutableSHA256: sha("1"),
		},
		Headers: HeaderSetIdentity{
			HeaderSetID:    "HEADERS_PAPYRUS_0001",
			ManifestSHA256: sha("2"),
		},
		LaunchContexts: []PrivateLaunchContextEvidence{
			{Mode: LaunchModeIsolatedWorkspace, ContextPath: "PRIVATE_ISOLATED_LOCATION", ContextID: "ISOLATED_CONTEXT_0001", Available: true},
			{Mode: LaunchModeMO2VFS, ContextPath: "PRIVATE_MO2_LOCATION", ContextID: "MO2_CONTEXT_000000001", Available: true, WrapperID: "MO2_WRAPPER_000000001", WrapperSHA256: sha("3")},
			{Mode: LaunchModeNative, ContextPath: "PRIVATE_NATIVE_LOCATION", ContextID: "NATIVE_CONTEXT_00001", Available: true},
		},
	}
}

func mustRegister(t *testing.T, input PrivateDiscoveryEvidence) ToolRegistration {
	t.Helper()
	reg, err := RegisterCreationKit(input)
	if err != nil {
		t.Fatalf("RegisterCreationKit() error = %v", err)
	}
	return reg
}

func sha(ch string) string {
	return strings.Repeat(ch, 64)
}
