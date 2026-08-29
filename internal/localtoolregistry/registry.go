package localtoolregistry

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"sort"
	"strings"
)

const (
	ToolTypeCreationKitSkyrimSE      = "creation_kit_skyrim_se"
	PEArchitectureAMD64              = "amd64"
	LaunchModeIsolatedWorkspace      = "isolated_workspace"
	LaunchModeMO2VFS                 = "mo2_vfs"
	LaunchModeNative                 = "native"
	CapabilityPapyrusCompile         = "papyrus_compile"
	CapabilityPluginLoadValidate     = "plugin_load_validate"
	CapabilityPluginAuthoring        = "plugin_authoring"
	CapabilityQuestDialogueAuthoring = "quest_dialogue_authoring"
	CapabilityNavmeshAuthoring       = "navmesh_authoring"
	CapabilityFaceGenGeneration      = "facegen_generation"
	CapabilityArchivePackaging       = "archive_packaging"
	CapabilityStateUnattested        = "UNATTESTED"
	ToolbarStateBlocked              = "BLOCKED_UNATTESTED"
)

var opaqueIDPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{15,127}$`)
var versionPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._+()-]{0,127}$`)
var runtimeChannelPattern = regexp.MustCompile(`^[a-z0-9][a-z0-9._-]{2,63}$`)

var capabilityOrder = []string{
	CapabilityPapyrusCompile, CapabilityPluginLoadValidate, CapabilityPluginAuthoring,
	CapabilityQuestDialogueAuthoring, CapabilityNavmeshAuthoring, CapabilityFaceGenGeneration,
	CapabilityArchivePackaging,
}

var actionModes = map[string][]string{
	CapabilityPapyrusCompile:         {LaunchModeIsolatedWorkspace, LaunchModeMO2VFS, LaunchModeNative},
	CapabilityPluginLoadValidate:     {LaunchModeIsolatedWorkspace, LaunchModeMO2VFS, LaunchModeNative},
	CapabilityPluginAuthoring:        {LaunchModeIsolatedWorkspace},
	CapabilityQuestDialogueAuthoring: {LaunchModeIsolatedWorkspace},
	CapabilityNavmeshAuthoring:       {LaunchModeIsolatedWorkspace},
	CapabilityFaceGenGeneration:      {LaunchModeIsolatedWorkspace},
	CapabilityArchivePackaging:       {LaunchModeIsolatedWorkspace},
}

type PrivateDiscoverySource interface {
	DiscoverCreationKitSkyrimSE() (PrivateDiscoveryEvidence, error)
}

type PrivateDiscoveryEvidence struct {
	ToolType, ExecutablePath, RootPath, ToolID, RootID string
	ExecutableVersion, ProductVersion, PEArchitecture  string
	ExecutableSize                                     uint64
	ExecutableSHA256, RuntimeChannel                   string
	SignerAvailable                                    bool
	SignerEvidenceSHA256                               string
	Compiler                                           CompilerIdentity
	Headers                                            HeaderSetIdentity
	LaunchContexts                                     []PrivateLaunchContextEvidence
}

type CompilerIdentity struct {
	CompilerID       string `json:"compiler_id"`
	Version          string `json:"version"`
	PEArchitecture   string `json:"pe_architecture"`
	ExecutableSize   uint64 `json:"executable_size"`
	ExecutableSHA256 string `json:"executable_sha256"`
}

type HeaderSetIdentity struct {
	HeaderSetID    string `json:"header_set_id"`
	ManifestSHA256 string `json:"manifest_sha256"`
}

type PrivateLaunchContextEvidence struct {
	Mode, ContextPath, ContextID string
	Available                    bool
	WrapperID, WrapperSHA256     string
}

type LaunchContext struct {
	Mode          string `json:"mode"`
	ContextID     string `json:"context_id"`
	Available     bool   `json:"available"`
	WrapperID     string `json:"wrapper_id,omitempty"`
	WrapperSHA256 string `json:"wrapper_sha256,omitempty"`
}

type ToolRegistration struct {
	SchemaVersion                string            `json:"schema_version"`
	ToolType                     string            `json:"tool_type"`
	ToolID                       string            `json:"tool_id"`
	RootID                       string            `json:"root_id"`
	ExecutableVersion            string            `json:"executable_version"`
	ProductVersion               string            `json:"product_version"`
	PEArchitecture               string            `json:"pe_architecture"`
	ExecutableSize               uint64            `json:"executable_size"`
	ExecutableSHA256             string            `json:"executable_sha256"`
	RuntimeChannel               string            `json:"runtime_channel"`
	SignerEvidenceSHA256         string            `json:"signer_evidence_sha256,omitempty"`
	SignerAvailable              bool              `json:"signer_available"`
	Compiler                     CompilerIdentity  `json:"compiler"`
	Headers                      HeaderSetIdentity `json:"headers"`
	LaunchContexts               []LaunchContext   `json:"launch_contexts"`
	CapabilityState              string            `json:"capability_state"`
	RuntimeExecutionAuthorized   bool              `json:"runtime_execution_authorized"`
	GameOrMO2ExecutionAuthorized bool              `json:"game_or_mo2_execution_authorized"`
	FilesystemMutationAuthorized bool              `json:"filesystem_mutation_authorized"`
	RegistrationSHA256           string            `json:"registration_sha256"`
}

type ToolbarAction struct {
	ActionID                      string   `json:"action_id"`
	Capability                    string   `json:"capability"`
	PreferredAvailableMode        string   `json:"preferred_available_mode,omitempty"`
	State                         string   `json:"state"`
	AllowedModes                  []string `json:"allowed_modes"`
	CapabilityAttestationRequired bool     `json:"capability_attestation_required"`
	RuntimeExecutionAuthorized    bool     `json:"runtime_execution_authorized"`
	RequiresSeparateRuntimeGate   bool     `json:"requires_separate_runtime_gate"`
}

type DriftResult struct {
	ChangedDimensions       []string `json:"changed_dimensions"`
	InvalidatedCapabilities []string `json:"invalidated_capabilities"`
}

func (PrivateDiscoveryEvidence) MarshalJSON() ([]byte, error) {
	return nil, errors.New("private discovery evidence must not be serialized")
}
func (PrivateDiscoveryEvidence) String() string   { return "PrivateDiscoveryEvidence<redacted>" }
func (PrivateDiscoveryEvidence) GoString() string { return "PrivateDiscoveryEvidence<redacted>" }
func (PrivateLaunchContextEvidence) MarshalJSON() ([]byte, error) {
	return nil, errors.New("private launch context evidence must not be serialized")
}
func (PrivateLaunchContextEvidence) String() string { return "PrivateLaunchContextEvidence<redacted>" }
func (PrivateLaunchContextEvidence) GoString() string {
	return "PrivateLaunchContextEvidence<redacted>"
}

func DiscoverAndRegisterCreationKit(source PrivateDiscoverySource) (ToolRegistration, error) {
	if source == nil {
		return ToolRegistration{}, errors.New("private discovery source is required")
	}
	in, err := source.DiscoverCreationKitSkyrimSE()
	if err != nil {
		return ToolRegistration{}, fmt.Errorf("private discovery failed: %w", err)
	}
	return RegisterCreationKit(in)
}

func RegisterCreationKit(in PrivateDiscoveryEvidence) (ToolRegistration, error) {
	if in.ToolType != ToolTypeCreationKitSkyrimSE || strings.TrimSpace(in.ExecutablePath) == "" || strings.TrimSpace(in.RootPath) == "" {
		return ToolRegistration{}, errors.New("typed private Creation Kit discovery is incomplete")
	}
	if !validID(in.ToolID) || !validID(in.RootID) || in.ToolID == in.RootID {
		return ToolRegistration{}, errors.New("invalid opaque identities")
	}
	if !validVersion(in.ExecutableVersion) || !validVersion(in.ProductVersion) || in.PEArchitecture != PEArchitectureAMD64 || in.ExecutableSize == 0 || !validSHA(in.ExecutableSHA256) || !runtimeChannelPattern.MatchString(in.RuntimeChannel) {
		return ToolRegistration{}, errors.New("invalid executable identity")
	}
	if in.SignerAvailable != (in.SignerEvidenceSHA256 != "") || (in.SignerAvailable && !validSHA(in.SignerEvidenceSHA256)) {
		return ToolRegistration{}, errors.New("invalid signer identity")
	}
	if !validCompiler(in.Compiler) || !validID(in.Headers.HeaderSetID) || !validSHA(in.Headers.ManifestSHA256) {
		return ToolRegistration{}, errors.New("invalid compiler/header identity")
	}
	contexts, err := sanitizeContexts(in.LaunchContexts)
	if err != nil {
		return ToolRegistration{}, err
	}
	reg := ToolRegistration{
		SchemaVersion: "modops.event175-local-tool-registration.v1", ToolType: in.ToolType,
		ToolID: in.ToolID, RootID: in.RootID, ExecutableVersion: in.ExecutableVersion,
		ProductVersion: in.ProductVersion, PEArchitecture: in.PEArchitecture, ExecutableSize: in.ExecutableSize,
		ExecutableSHA256: strings.ToUpper(in.ExecutableSHA256), RuntimeChannel: in.RuntimeChannel,
		SignerAvailable: in.SignerAvailable, SignerEvidenceSHA256: strings.ToUpper(in.SignerEvidenceSHA256),
		Compiler: normalizeCompiler(in.Compiler), Headers: HeaderSetIdentity{in.Headers.HeaderSetID, strings.ToUpper(in.Headers.ManifestSHA256)},
		LaunchContexts: contexts, CapabilityState: CapabilityStateUnattested,
	}
	reg.RegistrationSHA256 = registrationIdentity(reg)
	return reg, nil
}

func ValidateRegistration(reg ToolRegistration) error {
	if reg.SchemaVersion != "modops.event175-local-tool-registration.v1" || reg.ToolType != ToolTypeCreationKitSkyrimSE || !validID(reg.ToolID) || !validID(reg.RootID) || reg.ToolID == reg.RootID {
		return errors.New("invalid registration identity")
	}
	if !validVersion(reg.ExecutableVersion) || !validVersion(reg.ProductVersion) || reg.PEArchitecture != PEArchitectureAMD64 || reg.ExecutableSize == 0 || !validSHA(reg.ExecutableSHA256) || !runtimeChannelPattern.MatchString(reg.RuntimeChannel) {
		return errors.New("invalid registration executable identity")
	}
	if reg.SignerAvailable != (reg.SignerEvidenceSHA256 != "") || (reg.SignerAvailable && !validSHA(reg.SignerEvidenceSHA256)) || !validCompiler(reg.Compiler) || !validID(reg.Headers.HeaderSetID) || !validSHA(reg.Headers.ManifestSHA256) {
		return errors.New("invalid registration support identity")
	}
	if _, err := sanitizeContexts(toPrivateContexts(reg.LaunchContexts)); err != nil {
		return err
	}
	if reg.CapabilityState != CapabilityStateUnattested || reg.RuntimeExecutionAuthorized || reg.GameOrMO2ExecutionAuthorized || reg.FilesystemMutationAuthorized {
		return errors.New("Phase A authority widened")
	}
	if !validSHA(reg.RegistrationSHA256) || reg.RegistrationSHA256 != registrationIdentity(reg) {
		return errors.New("invalid registration semantic identity")
	}
	return nil
}

func Toolbar(reg ToolRegistration) ([]ToolbarAction, error) {
	if err := ValidateRegistration(reg); err != nil {
		return nil, err
	}
	actions := make([]ToolbarAction, 0, len(capabilityOrder))
	for _, capability := range capabilityOrder {
		modes := actionModes[capability]
		actions = append(actions, ToolbarAction{
			ActionID: "event175." + strings.ReplaceAll(capability, "_", "-"), Capability: capability,
			AllowedModes: append([]string(nil), modes...), PreferredAvailableMode: preferredMode(reg.LaunchContexts, modes),
			State: ToolbarStateBlocked, CapabilityAttestationRequired: true, RequiresSeparateRuntimeGate: true,
		})
	}
	return actions, nil
}

func PlanToolbarAction(reg ToolRegistration, capability string) (ToolbarAction, error) {
	actions, err := Toolbar(reg)
	if err != nil {
		return ToolbarAction{}, err
	}
	for _, action := range actions {
		if action.Capability == capability {
			if action.PreferredAvailableMode == "" {
				return ToolbarAction{}, fmt.Errorf("no valid launch context for %q", capability)
			}
			return action, nil
		}
	}
	return ToolbarAction{}, fmt.Errorf("unknown capability %q", capability)
}

func CompareDrift(before, after ToolRegistration) (DriftResult, error) {
	if err := ValidateRegistration(before); err != nil {
		return DriftResult{}, fmt.Errorf("before: %w", err)
	}
	if err := ValidateRegistration(after); err != nil {
		return DriftResult{}, fmt.Errorf("after: %w", err)
	}
	if before.ToolID != after.ToolID || before.RootID != after.RootID || before.ToolType != after.ToolType {
		return DriftResult{}, errors.New("different opaque tool/root identity")
	}
	invalid := []string{}
	for _, capability := range capabilityOrder {
		if capabilityFingerprint(before, capability) != capabilityFingerprint(after, capability) {
			invalid = append(invalid, capability)
		}
	}
	return DriftResult{changedDimensions(before, after), invalid}, nil
}

func sanitizeContexts(in []PrivateLaunchContextEvidence) ([]LaunchContext, error) {
	expected := []string{LaunchModeIsolatedWorkspace, LaunchModeMO2VFS, LaunchModeNative}
	if len(in) != len(expected) {
		return nil, errors.New("exactly three launch contexts are required")
	}
	out := make([]LaunchContext, 0, len(in))
	for i, item := range in {
		if item.Mode != expected[i] || strings.TrimSpace(item.ContextPath) == "" || !validID(item.ContextID) {
			return nil, errors.New("invalid or noncanonical launch context")
		}
		ctx := LaunchContext{Mode: item.Mode, ContextID: item.ContextID, Available: item.Available}
		if item.Mode == LaunchModeMO2VFS {
			if item.Available && (!validID(item.WrapperID) || !validSHA(item.WrapperSHA256)) {
				return nil, errors.New("available MO2 VFS context requires wrapper identity")
			}
			if !item.Available && (item.WrapperID != "" || item.WrapperSHA256 != "") {
				return nil, errors.New("unavailable MO2 VFS context may not claim wrapper identity")
			}
			ctx.WrapperID, ctx.WrapperSHA256 = item.WrapperID, strings.ToUpper(item.WrapperSHA256)
		} else if item.WrapperID != "" || item.WrapperSHA256 != "" {
			return nil, errors.New("wrapper identity is only valid for MO2 VFS")
		}
		out = append(out, ctx)
	}
	return out, nil
}

func toPrivateContexts(in []LaunchContext) []PrivateLaunchContextEvidence {
	out := make([]PrivateLaunchContextEvidence, 0, len(in))
	for _, c := range in {
		out = append(out, PrivateLaunchContextEvidence{c.Mode, "private", c.ContextID, c.Available, c.WrapperID, c.WrapperSHA256})
	}
	return out
}

func preferredMode(contexts []LaunchContext, allowed []string) string {
	available := map[string]bool{}
	for _, c := range contexts {
		available[c.Mode] = c.Available
	}
	for _, mode := range allowed {
		if available[mode] {
			return mode
		}
	}
	return ""
}

func capabilityFingerprint(reg ToolRegistration, capability string) string {
	type deps struct {
		ExecutableVersion, ProductVersion, PEArchitecture, ExecutableSHA256, RuntimeChannel, SignerEvidenceSHA256 string
		ExecutableSize                                                                                            uint64
		Compiler                                                                                                  *CompilerIdentity
		Headers                                                                                                   *HeaderSetIdentity
		Contexts                                                                                                  []LaunchContext
	}
	d := deps{ExecutableVersion: reg.ExecutableVersion, ProductVersion: reg.ProductVersion, PEArchitecture: reg.PEArchitecture, ExecutableSHA256: reg.ExecutableSHA256, RuntimeChannel: reg.RuntimeChannel, SignerEvidenceSHA256: reg.SignerEvidenceSHA256, ExecutableSize: reg.ExecutableSize}
	if capability == CapabilityPapyrusCompile {
		c, h := reg.Compiler, reg.Headers
		d.Compiler, d.Headers = &c, &h
	}
	for _, c := range reg.LaunchContexts {
		if contains(actionModes[capability], c.Mode) {
			d.Contexts = append(d.Contexts, c)
		}
	}
	raw, _ := json.Marshal(d)
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:])
}

func changedDimensions(a, b ToolRegistration) []string {
	out := []string{}
	if a.ExecutableVersion != b.ExecutableVersion || a.ProductVersion != b.ProductVersion || a.PEArchitecture != b.PEArchitecture || a.ExecutableSize != b.ExecutableSize || a.ExecutableSHA256 != b.ExecutableSHA256 || a.SignerAvailable != b.SignerAvailable || a.SignerEvidenceSHA256 != b.SignerEvidenceSHA256 {
		out = append(out, "tool_executable_identity")
	}
	if a.RuntimeChannel != b.RuntimeChannel {
		out = append(out, "runtime_channel")
	}
	if a.Compiler != b.Compiler {
		out = append(out, "compiler_identity")
	}
	if a.Headers != b.Headers {
		out = append(out, "header_set_identity")
	}
	for i, mode := range []string{LaunchModeIsolatedWorkspace, LaunchModeMO2VFS, LaunchModeNative} {
		if a.LaunchContexts[i] != b.LaunchContexts[i] {
			out = append(out, "launch_context:"+mode)
		}
	}
	sort.Strings(out)
	return out
}

func registrationIdentity(reg ToolRegistration) string {
	reg.RegistrationSHA256 = ""
	raw, _ := json.Marshal(reg)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
func normalizeCompiler(c CompilerIdentity) CompilerIdentity {
	c.ExecutableSHA256 = strings.ToUpper(c.ExecutableSHA256)
	return c
}
func validCompiler(c CompilerIdentity) bool {
	return validID(c.CompilerID) && validVersion(c.Version) && c.PEArchitecture == PEArchitectureAMD64 && c.ExecutableSize > 0 && validSHA(c.ExecutableSHA256)
}
func validID(v string) bool      { return opaqueIDPattern.MatchString(v) }
func validVersion(v string) bool { return versionPattern.MatchString(v) }
func validSHA(v string) bool {
	if len(v) != 64 {
		return false
	}
	_, err := hex.DecodeString(v)
	return err == nil
}
func contains(values []string, v string) bool {
	for _, x := range values {
		if x == v {
			return true
		}
	}
	return false
}
