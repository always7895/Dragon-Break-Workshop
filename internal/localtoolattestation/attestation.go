package localtoolattestation

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"regexp"
	"strings"

	"skyrimmodops/supervisor/internal/localtoolregistry"
)

const (
	StateSupported   = "SUPPORTED"
	StateUnsupported = "UNSUPPORTED"
	StateUnknown     = "UNKNOWN"

	PluginValidationNoSave         = "NO_SAVE"
	PluginValidationDisposableCopy = "DISPOSABLE_COPY"

	ToolbarReadyForSeparateRuntimeGate = "READY_FOR_SEPARATE_RUNTIME_GATE"
	ToolbarBlockedUnsupported          = "BLOCKED_UNSUPPORTED"
	ToolbarBlockedUnknown              = "BLOCKED_UNKNOWN"
)

var opaqueIDPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{15,127}$`)
var reasonCodePattern = regexp.MustCompile(`^[A-Z][A-Z0-9_]{2,63}$`)

var capabilityOrder = []string{
	localtoolregistry.CapabilityPapyrusCompile,
	localtoolregistry.CapabilityPluginLoadValidate,
	localtoolregistry.CapabilityPluginAuthoring,
	localtoolregistry.CapabilityQuestDialogueAuthoring,
	localtoolregistry.CapabilityNavmeshAuthoring,
	localtoolregistry.CapabilityFaceGenGeneration,
	localtoolregistry.CapabilityArchivePackaging,
}

type IncludeSetIdentity struct {
	IncludeSetID   string `json:"include_set_id"`
	ManifestSHA256 string `json:"manifest_sha256"`
}

type PapyrusEvidence struct {
	Compiler                  localtoolregistry.CompilerIdentity  `json:"compiler"`
	Headers                   localtoolregistry.HeaderSetIdentity `json:"headers"`
	IncludeOrder              []IncludeSetIdentity                `json:"include_order"`
	CompileProbeSourceSHA256  string                              `json:"compile_probe_source_sha256"`
	CompileProbeOutputSHA256  string                              `json:"compile_probe_output_sha256"`
	WarningsAsErrors          bool                                `json:"warnings_as_errors"`
	ExternalProbeOnly         bool                                `json:"external_probe_only"`
	RuntimeAuthorityFromProbe bool                                `json:"runtime_authority_from_probe"`
}

type PluginValidationEvidence struct {
	Policy                 string `json:"policy"`
	PluginInputSHA256      string `json:"plugin_input_sha256"`
	ObservedSourceSHA256   string `json:"observed_source_sha256"`
	SourcePreserved        bool   `json:"source_preserved"`
	SaveObserved           bool   `json:"save_observed"`
	DisposableCopyID       string `json:"disposable_copy_id,omitempty"`
	DisposableCopyDisposed bool   `json:"disposable_copy_disposed"`
	ExternalProbeOnly      bool   `json:"external_probe_only"`
}

type IsolatedOutputEvidence struct {
	OutputKind              string `json:"output_kind"`
	WorkspaceID             string `json:"workspace_id"`
	OutputManifestSHA256    string `json:"output_manifest_sha256"`
	DisposableWorkspace     bool   `json:"disposable_workspace"`
	SourceMutationObserved  bool   `json:"source_mutation_observed"`
	GameDataWriteObserved   bool   `json:"game_data_write_observed"`
	PromotionRequired       bool   `json:"promotion_required"`
	ExternalProbeOnly       bool   `json:"external_probe_only"`
	RuntimeAuthorityGranted bool   `json:"runtime_authority_granted"`
}

type CapabilityEvidence struct {
	Capability         string                    `json:"capability"`
	State              string                    `json:"state"`
	ReasonCode         string                    `json:"reason_code"`
	RegistrationSHA256 string                    `json:"registration_sha256"`
	EvidenceID         string                    `json:"evidence_id"`
	EvidenceSHA256     string                    `json:"evidence_sha256"`
	ObservedLaunchMode string                    `json:"observed_launch_mode,omitempty"`
	Papyrus            *PapyrusEvidence          `json:"papyrus,omitempty"`
	PluginValidation   *PluginValidationEvidence `json:"plugin_validation,omitempty"`
	IsolatedOutput     *IsolatedOutputEvidence   `json:"isolated_output,omitempty"`
}

type CapabilityAttestation struct {
	SchemaVersion                string                    `json:"schema_version"`
	Capability                   string                    `json:"capability"`
	State                        string                    `json:"state"`
	ReasonCode                   string                    `json:"reason_code"`
	RegistrationSHA256           string                    `json:"registration_sha256"`
	EvidenceID                   string                    `json:"evidence_id"`
	EvidenceSHA256               string                    `json:"evidence_sha256"`
	ObservedLaunchMode           string                    `json:"observed_launch_mode,omitempty"`
	Papyrus                      *PapyrusEvidence          `json:"papyrus,omitempty"`
	PluginValidation             *PluginValidationEvidence `json:"plugin_validation,omitempty"`
	IsolatedOutput               *IsolatedOutputEvidence   `json:"isolated_output,omitempty"`
	CapabilitySubstitution       bool                      `json:"capability_substitution"`
	RuntimeExecutionAuthorized   bool                      `json:"runtime_execution_authorized"`
	GameOrMO2ExecutionAuthorized bool                      `json:"game_or_mo2_execution_authorized"`
	FilesystemMutationAuthorized bool                      `json:"filesystem_mutation_authorized"`
	AttestationSHA256            string                    `json:"attestation_sha256"`
}

type AttestationSet struct {
	SchemaVersion                 string                  `json:"schema_version"`
	RegistrationSHA256            string                  `json:"registration_sha256"`
	Attestations                  []CapabilityAttestation `json:"attestations"`
	CapabilitySubstitutionAllowed bool                    `json:"capability_substitution_allowed"`
	RuntimeExecutionAuthorized    bool                    `json:"runtime_execution_authorized"`
	GameOrMO2ExecutionAuthorized  bool                    `json:"game_or_mo2_execution_authorized"`
	FilesystemMutationAuthorized  bool                    `json:"filesystem_mutation_authorized"`
	SetSHA256                     string                  `json:"set_sha256"`
}

type AttestedToolbarAction struct {
	ActionID                    string `json:"action_id"`
	Capability                  string `json:"capability"`
	AttestationState            string `json:"attestation_state"`
	State                       string `json:"state"`
	PreferredAvailableMode      string `json:"preferred_available_mode,omitempty"`
	RequiresSeparateRuntimeGate bool   `json:"requires_separate_runtime_gate"`
	RuntimeExecutionAuthorized  bool   `json:"runtime_execution_authorized"`
}

func CanonicalCapabilities() []string {
	return append([]string(nil), capabilityOrder...)
}

func AttestCapability(reg localtoolregistry.ToolRegistration, in CapabilityEvidence) (CapabilityAttestation, error) {
	if err := localtoolregistry.ValidateRegistration(reg); err != nil {
		return CapabilityAttestation{}, fmt.Errorf("registration: %w", err)
	}
	if !contains(capabilityOrder, in.Capability) {
		return CapabilityAttestation{}, fmt.Errorf("unknown capability %q", in.Capability)
	}
	if in.State != StateSupported && in.State != StateUnsupported && in.State != StateUnknown {
		return CapabilityAttestation{}, fmt.Errorf("invalid attestation state %q", in.State)
	}
	if in.RegistrationSHA256 != reg.RegistrationSHA256 || !validSHA(in.RegistrationSHA256) {
		return CapabilityAttestation{}, errors.New("attestation is not bound to the exact tool registration")
	}
	if !validID(in.EvidenceID) || !validSHA(in.EvidenceSHA256) || !reasonCodePattern.MatchString(in.ReasonCode) {
		return CapabilityAttestation{}, errors.New("invalid evidence identity")
	}

	action, err := localtoolregistry.PlanToolbarAction(reg, in.Capability)
	if err != nil {
		return CapabilityAttestation{}, err
	}

	if in.State == StateSupported {
		if in.ReasonCode != "VERIFIED" {
			return CapabilityAttestation{}, errors.New("SUPPORTED requires VERIFIED reason")
		}
		if in.ObservedLaunchMode == "" || in.ObservedLaunchMode != action.PreferredAvailableMode {
			return CapabilityAttestation{}, errors.New("SUPPORTED evidence must use the least-privileged available launch mode")
		}
		if err := validateSupportedEvidence(reg, in); err != nil {
			return CapabilityAttestation{}, err
		}
	} else {
		if in.ReasonCode == "VERIFIED" || in.ObservedLaunchMode != "" || in.Papyrus != nil || in.PluginValidation != nil || in.IsolatedOutput != nil {
			return CapabilityAttestation{}, errors.New("non-SUPPORTED state may not carry positive capability evidence")
		}
	}

	att := CapabilityAttestation{
		SchemaVersion:                "modops.event176-capability-attestation.v1",
		Capability:                   in.Capability,
		State:                        in.State,
		ReasonCode:                   in.ReasonCode,
		RegistrationSHA256:           strings.ToUpper(in.RegistrationSHA256),
		EvidenceID:                   in.EvidenceID,
		EvidenceSHA256:               strings.ToUpper(in.EvidenceSHA256),
		ObservedLaunchMode:           in.ObservedLaunchMode,
		Papyrus:                      normalizePapyrus(in.Papyrus),
		PluginValidation:             normalizePluginValidation(in.PluginValidation),
		IsolatedOutput:               normalizeIsolatedOutput(in.IsolatedOutput),
		CapabilitySubstitution:       false,
		RuntimeExecutionAuthorized:   false,
		GameOrMO2ExecutionAuthorized: false,
		FilesystemMutationAuthorized: false,
	}
	att.AttestationSHA256 = attestationIdentity(att)
	return att, nil
}

func ValidateCapabilityAttestation(reg localtoolregistry.ToolRegistration, att CapabilityAttestation) error {
	if att.SchemaVersion != "modops.event176-capability-attestation.v1" || att.CapabilitySubstitution || att.RuntimeExecutionAuthorized || att.GameOrMO2ExecutionAuthorized || att.FilesystemMutationAuthorized {
		return errors.New("attestation identity or authority boundary is invalid")
	}
	if !validSHA(att.AttestationSHA256) || att.AttestationSHA256 != attestationIdentity(att) {
		return errors.New("attestation semantic identity is invalid")
	}
	rebuilt, err := AttestCapability(reg, CapabilityEvidence{
		Capability:         att.Capability,
		State:              att.State,
		ReasonCode:         att.ReasonCode,
		RegistrationSHA256: att.RegistrationSHA256,
		EvidenceID:         att.EvidenceID,
		EvidenceSHA256:     att.EvidenceSHA256,
		ObservedLaunchMode: att.ObservedLaunchMode,
		Papyrus:            att.Papyrus,
		PluginValidation:   att.PluginValidation,
		IsolatedOutput:     att.IsolatedOutput,
	})
	if err != nil {
		return err
	}
	want, _ := json.Marshal(rebuilt)
	got, _ := json.Marshal(att)
	if string(got) != string(want) {
		return errors.New("attestation is not canonical")
	}
	return nil
}

func BuildAttestationSet(reg localtoolregistry.ToolRegistration, inputs []CapabilityEvidence) (AttestationSet, error) {
	if err := localtoolregistry.ValidateRegistration(reg); err != nil {
		return AttestationSet{}, err
	}
	if len(inputs) != len(capabilityOrder) {
		return AttestationSet{}, fmt.Errorf("exactly %d capability attestations are required", len(capabilityOrder))
	}
	atts := make([]CapabilityAttestation, 0, len(inputs))
	for i, in := range inputs {
		if in.Capability != capabilityOrder[i] {
			return AttestationSet{}, errors.New("capability attestations must use canonical order without substitution")
		}
		att, err := AttestCapability(reg, in)
		if err != nil {
			return AttestationSet{}, fmt.Errorf("%s: %w", in.Capability, err)
		}
		atts = append(atts, att)
	}
	set := AttestationSet{
		SchemaVersion:                 "modops.event176-capability-attestation-set.v1",
		RegistrationSHA256:            reg.RegistrationSHA256,
		Attestations:                  atts,
		CapabilitySubstitutionAllowed: false,
		RuntimeExecutionAuthorized:    false,
		GameOrMO2ExecutionAuthorized:  false,
		FilesystemMutationAuthorized:  false,
	}
	set.SetSHA256 = setIdentity(set)
	return set, nil
}

func ValidateAttestationSet(reg localtoolregistry.ToolRegistration, set AttestationSet) error {
	if err := localtoolregistry.ValidateRegistration(reg); err != nil {
		return err
	}
	if set.SchemaVersion != "modops.event176-capability-attestation-set.v1" || set.RegistrationSHA256 != reg.RegistrationSHA256 || set.CapabilitySubstitutionAllowed || set.RuntimeExecutionAuthorized || set.GameOrMO2ExecutionAuthorized || set.FilesystemMutationAuthorized {
		return errors.New("attestation set identity or authority boundary is invalid")
	}
	if len(set.Attestations) != len(capabilityOrder) {
		return errors.New("attestation set cardinality is invalid")
	}
	for i, att := range set.Attestations {
		if att.Capability != capabilityOrder[i] {
			return errors.New("attestation set capability order drifted")
		}
		if err := ValidateCapabilityAttestation(reg, att); err != nil {
			return fmt.Errorf("%s: %w", att.Capability, err)
		}
	}
	if !validSHA(set.SetSHA256) || set.SetSHA256 != setIdentity(set) {
		return errors.New("attestation set semantic identity is invalid")
	}
	return nil
}

func AttestedToolbar(reg localtoolregistry.ToolRegistration, set AttestationSet) ([]AttestedToolbarAction, error) {
	if err := ValidateAttestationSet(reg, set); err != nil {
		return nil, err
	}
	base, err := localtoolregistry.Toolbar(reg)
	if err != nil {
		return nil, err
	}
	out := make([]AttestedToolbarAction, 0, len(base))
	for i, action := range base {
		att := set.Attestations[i]
		state := ToolbarBlockedUnknown
		switch att.State {
		case StateSupported:
			state = ToolbarReadyForSeparateRuntimeGate
		case StateUnsupported:
			state = ToolbarBlockedUnsupported
		case StateUnknown:
			state = ToolbarBlockedUnknown
		}
		out = append(out, AttestedToolbarAction{
			ActionID:                    action.ActionID,
			Capability:                  action.Capability,
			AttestationState:            att.State,
			State:                       state,
			PreferredAvailableMode:      action.PreferredAvailableMode,
			RequiresSeparateRuntimeGate: true,
			RuntimeExecutionAuthorized:  false,
		})
	}
	return out, nil
}

func validateSupportedEvidence(reg localtoolregistry.ToolRegistration, in CapabilityEvidence) error {
	switch in.Capability {
	case localtoolregistry.CapabilityPapyrusCompile:
		if in.Papyrus == nil || in.PluginValidation != nil || in.IsolatedOutput != nil {
			return errors.New("Papyrus capability evidence shape is invalid")
		}
		return validatePapyrus(reg, *in.Papyrus)
	case localtoolregistry.CapabilityPluginLoadValidate:
		if in.PluginValidation == nil || in.Papyrus != nil || in.IsolatedOutput != nil {
			return errors.New("plugin validation evidence shape is invalid")
		}
		return validatePluginValidation(*in.PluginValidation)
	case localtoolregistry.CapabilityPluginAuthoring,
		localtoolregistry.CapabilityQuestDialogueAuthoring,
		localtoolregistry.CapabilityNavmeshAuthoring,
		localtoolregistry.CapabilityFaceGenGeneration,
		localtoolregistry.CapabilityArchivePackaging:
		if in.IsolatedOutput == nil || in.Papyrus != nil || in.PluginValidation != nil {
			return errors.New("isolated output evidence shape is invalid")
		}
		return validateIsolatedOutput(in.Capability, *in.IsolatedOutput)
	default:
		return errors.New("unsupported capability")
	}
}

func validatePapyrus(reg localtoolregistry.ToolRegistration, in PapyrusEvidence) error {
	if in.Compiler != reg.Compiler || in.Headers != reg.Headers {
		return errors.New("Papyrus evidence compiler/header identity drifted")
	}
	if len(in.IncludeOrder) == 0 || !validSHA(in.CompileProbeSourceSHA256) || !validSHA(in.CompileProbeOutputSHA256) || !in.WarningsAsErrors || !in.ExternalProbeOnly || in.RuntimeAuthorityFromProbe {
		return errors.New("Papyrus evidence is incomplete or widens authority")
	}
	seen := map[string]bool{}
	for _, item := range in.IncludeOrder {
		if !validID(item.IncludeSetID) || !validSHA(item.ManifestSHA256) || seen[item.IncludeSetID] {
			return errors.New("Papyrus include-order evidence is invalid")
		}
		seen[item.IncludeSetID] = true
	}
	return nil
}

func validatePluginValidation(in PluginValidationEvidence) error {
	if (in.Policy != PluginValidationNoSave && in.Policy != PluginValidationDisposableCopy) || !validSHA(in.PluginInputSHA256) || !validSHA(in.ObservedSourceSHA256) || in.PluginInputSHA256 != in.ObservedSourceSHA256 || !in.SourcePreserved || !in.ExternalProbeOnly {
		return errors.New("plugin validation source-preservation evidence is invalid")
	}
	switch in.Policy {
	case PluginValidationNoSave:
		if in.SaveObserved || in.DisposableCopyID != "" || in.DisposableCopyDisposed {
			return errors.New("NO_SAVE validation may not save or claim a disposable copy")
		}
	case PluginValidationDisposableCopy:
		if !validID(in.DisposableCopyID) || !in.DisposableCopyDisposed {
			return errors.New("DISPOSABLE_COPY validation requires a disposed opaque copy identity")
		}
	}
	return nil
}

func validateIsolatedOutput(capability string, in IsolatedOutputEvidence) error {
	if in.OutputKind != capability || !validID(in.WorkspaceID) || !validSHA(in.OutputManifestSHA256) || !in.DisposableWorkspace || in.SourceMutationObserved || in.GameDataWriteObserved || !in.PromotionRequired || !in.ExternalProbeOnly || in.RuntimeAuthorityGranted {
		return errors.New("isolated output evidence is incomplete or widens authority")
	}
	return nil
}

func normalizePapyrus(in *PapyrusEvidence) *PapyrusEvidence {
	if in == nil {
		return nil
	}
	out := *in
	out.Compiler.ExecutableSHA256 = strings.ToUpper(out.Compiler.ExecutableSHA256)
	out.Headers.ManifestSHA256 = strings.ToUpper(out.Headers.ManifestSHA256)
	out.CompileProbeSourceSHA256 = strings.ToUpper(out.CompileProbeSourceSHA256)
	out.CompileProbeOutputSHA256 = strings.ToUpper(out.CompileProbeOutputSHA256)
	out.IncludeOrder = append([]IncludeSetIdentity(nil), in.IncludeOrder...)
	for i := range out.IncludeOrder {
		out.IncludeOrder[i].ManifestSHA256 = strings.ToUpper(out.IncludeOrder[i].ManifestSHA256)
	}
	return &out
}

func normalizePluginValidation(in *PluginValidationEvidence) *PluginValidationEvidence {
	if in == nil {
		return nil
	}
	out := *in
	out.PluginInputSHA256 = strings.ToUpper(out.PluginInputSHA256)
	out.ObservedSourceSHA256 = strings.ToUpper(out.ObservedSourceSHA256)
	return &out
}

func normalizeIsolatedOutput(in *IsolatedOutputEvidence) *IsolatedOutputEvidence {
	if in == nil {
		return nil
	}
	out := *in
	out.OutputManifestSHA256 = strings.ToUpper(out.OutputManifestSHA256)
	return &out
}

func attestationIdentity(att CapabilityAttestation) string {
	copy := att
	copy.AttestationSHA256 = ""
	raw, _ := json.Marshal(copy)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func setIdentity(set AttestationSet) string {
	copy := set
	copy.SetSHA256 = ""
	raw, _ := json.Marshal(copy)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func validID(value string) bool {
	return opaqueIDPattern.MatchString(value)
}

func validSHA(value string) bool {
	if len(value) != 64 || strings.ToUpper(value) != value {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func contains(values []string, value string) bool {
	for _, item := range values {
		if item == value {
			return true
		}
	}
	return false
}
