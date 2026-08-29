package gamecanarysupervisor

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"reflect"
)

const (
	HardeningSchemaVersion   = "modops.event179-isolated-game-canary-supervisor-hardening-plan.v2"
	HardeningContextUnknown  = "RUNTIME_UNKNOWN"
	HardeningCaptureMethod   = "GAME_CLIENT_AREA_ONLY"
	HardeningCaptureScaling  = "ONE_TO_ONE_CLIENT_PIXELS"
	HardeningIMEState        = "DISABLED"
	HardeningWindowed        = "WINDOWED_FIXED"
	HardeningBorderless      = "BORDERLESS_FIXED"
	HardeningControllerNone  = "ABSENT"
	HardeningControllerBound = "PRESENT_BOUND"
	MaxHardeningPlanBytes    = 256 * 1024
)

type HardeningSpec struct {
	GameRuntimeSHA256, GameExecutableSHA256, GameDataManifestSHA256 string
	SKSELoaderSHA256, SKSERuntimeSHA256                             string
	ModlistManifestSHA256, LoadOrderManifestSHA256                  string
	ConfigManifestSHA256, VisualStackManifestSHA256                 string
	GeneratorOutputManifestSHA256, BehaviorGraphManifestSHA256      string
	MonitorTopologySHA256, PrimaryDisplaySHA256                     string
	ResolutionWidth, ResolutionHeight, RefreshMilliHz               int
	DPIScalePermille, UIScalePermille                               int
	HDRMode, WindowMode                                             string
	WindowPlacementSHA256, KeyboardLayoutSHA256                     string
	IMEState, ControllerState                                       string
	ControllerMappingSHA256, OverlaySetSHA256                       string
	AccessibilityOverlaySetSHA256, FocusOwnerSHA256                 string
	CaptureImplementationSHA256                                     string
	NamespaceOwnershipManifestSHA256, SKSECosaveSchemaSHA256        string
}

type RuntimeIdentityHardening struct {
	GameRuntimeSHA256, GameExecutableSHA256, GameDataManifestSHA256 string
	SKSELoaderSHA256, SKSERuntimeSHA256                             string
	ModlistManifestSHA256, LoadOrderManifestSHA256                  string
	ConfigManifestSHA256, VisualStackManifestSHA256                 string
	GeneratorOutputManifestSHA256, BehaviorGraphManifestSHA256      string
	ExactIdentityRequired, DriftFailsClosed                         bool
}

type DisplayInputHardening struct {
	MonitorTopologySHA256, PrimaryDisplaySHA256 string
	ResolutionWidth, ResolutionHeight           int
	RefreshMilliHz, DPIScalePermille            int
	HDRMode, WindowMode                         string
	UIScalePermille                             int
	WindowPlacementSHA256, KeyboardLayoutSHA256 string
	IMEState, ControllerState                   string
	ControllerMappingSHA256, OverlaySetSHA256   string
	AccessibilityOverlaySetSHA256               string
	FocusOwnerSHA256                            string
	ContextDriftFailsClosed                     bool
	UnexpectedOverlayFailsClosed                bool
	FocusOwnerRequired                          bool
	UACOrProtectedDesktopAbort                  bool
}

type CaptureHardening struct {
	Method, ScalingMode           string
	ImplementationSHA256          string
	RedactionBeforeDurableRetain  bool
	RawCaptureEphemeralOnly       bool
	RawCaptureRetentionAuthorized bool
	RedactedArtifactHashRequired  bool
	MetadataSidecarPrivacyScan    bool
	LocalPathPersistenceAllowed   bool
	AccountIdentityPersistence    bool
	CredentialPersistence         bool
	RuntimeCaptureAuthorized      bool
}

type SaveHardening struct {
	NamespaceOwnershipManifestSHA256 string
	SKSECosaveSchemaSHA256           string
	ExclusiveCreateRequired          bool
	ExistingSaveReuseAllowed         bool
	SerializationErrorZeroRequired   bool
	MissingFormZeroRequired          bool
	ChangedFormIDZeroRequired        bool
	PostLoadScriptStabilization      bool
	SaveReloadPersistenceCheck       bool
	CloudAbsenceSignalRequired       bool
}

type HardeningSignal struct {
	Name, IndependenceDomain      string
	ObservationRequired, Observed bool
	Conditional                   bool
}

type HardeningPlan struct {
	SchemaVersion, PhaseEModelScope                           string
	DevelopmentOnly, PlanningOnly, ModelOnly                  bool
	BasePlanSHA256                                            string
	RuntimeEvidenceStatus, ContextEvidenceStatus              string
	PhaseBRealEvidenceStatus                                  string
	PhaseBEvidenceSubstitution                                bool
	RuntimeIdentity                                           RuntimeIdentityHardening
	DisplayInput                                              DisplayInputHardening
	Capture                                                   CaptureHardening
	SaveIsolation                                             SaveHardening
	RequiredAdditionalPassSignals                             []HardeningSignal
	SeparateRuntimeGateRequired                               bool
	RuntimeExecutionAuthorized, GameOrMO2ExecutionAuthorized  bool
	UIOrActionInputAuthorized, RuntimeCaptureAuthorized       bool
	SaveOrCosaveWriteAuthorized, ProcessTerminationAuthorized bool
	FilesystemMutationAuthorized, CloudInteractionAuthorized  bool
	HardeningSealSHA256                                       string
}

func BuildHardenedPlan(phaseCContractRaw, phaseCMutationRaw, phaseDDecisionRaw, basePlanRaw []byte, spec HardeningSpec) (HardeningPlan, error) {
	base, err := DecodePlanAgainstInputs(phaseCContractRaw, phaseCMutationRaw, phaseDDecisionRaw, basePlanRaw)
	if err != nil {
		return HardeningPlan{}, fmt.Errorf("base Phase E plan admission: %w", err)
	}
	return buildHardenedPlanFromBase(base, shaBytes(basePlanRaw), spec)
}

func DecodeHardenedPlan(raw []byte) (HardeningPlan, error) {
	if len(raw) == 0 || len(raw) > MaxHardeningPlanBytes {
		return HardeningPlan{}, errors.New("hardening plan size is invalid")
	}
	if err := rejectDuplicateOrCaseFoldEquivalentJSONKeys(raw); err != nil {
		return HardeningPlan{}, err
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	var p HardeningPlan
	if err := dec.Decode(&p); err != nil {
		return HardeningPlan{}, err
	}
	if err := requireJSONEOF(dec); err != nil {
		return HardeningPlan{}, err
	}
	canonical, err := json.Marshal(p)
	if err != nil || !bytes.Equal(raw, canonical) {
		return HardeningPlan{}, errors.New("hardening plan bytes are not canonical")
	}
	if err := ValidateHardenedPlan(p); err != nil {
		return HardeningPlan{}, err
	}
	return p, nil
}

func ValidateHardenedPlanAgainstInputs(phaseCContractRaw, phaseCMutationRaw, phaseDDecisionRaw, basePlanRaw []byte, p HardeningPlan) error {
	base, err := DecodePlanAgainstInputs(phaseCContractRaw, phaseCMutationRaw, phaseDDecisionRaw, basePlanRaw)
	if err != nil {
		return err
	}
	return ValidateHardenedPlanAgainstBase(base, basePlanRaw, p)
}

func ValidateHardenedPlanAgainstBase(base Plan, baseRaw []byte, p HardeningPlan) error {
	expected, err := buildHardenedPlanFromBase(base, shaBytes(baseRaw), hardeningSpecFromPlan(p))
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(p, expected) {
		return errors.New("hardened plan is not byte-bound to the admitted base plan")
	}
	return nil
}

func ValidateHardenedPlan(p HardeningPlan) error {
	if p.SchemaVersion != HardeningSchemaVersion || p.PhaseEModelScope != ModelScopeSyntheticIsolated ||
		!p.DevelopmentOnly || !p.PlanningOnly || !p.ModelOnly || !validSHA(p.BasePlanSHA256) {
		return errors.New("hardening plan identity is invalid")
	}
	if p.RuntimeEvidenceStatus != RuntimeEvidenceUnknown || p.ContextEvidenceStatus != HardeningContextUnknown ||
		p.PhaseBRealEvidenceStatus != PhaseBRealEvidenceOutstanding || p.PhaseBEvidenceSubstitution {
		return errors.New("hardening evidence boundary is invalid")
	}
	if err := validateRuntimeHardening(p.RuntimeIdentity); err != nil {
		return err
	}
	if err := validateDisplayHardening(p.DisplayInput); err != nil {
		return err
	}
	if err := validateCaptureHardening(p.Capture); err != nil {
		return err
	}
	if err := validateSaveHardening(p.SaveIsolation); err != nil {
		return err
	}
	if !reflect.DeepEqual(p.RequiredAdditionalPassSignals, canonicalHardeningSignals()) {
		return errors.New("runtime qualification signal set drifted")
	}
	if !p.SeparateRuntimeGateRequired || p.RuntimeExecutionAuthorized || p.GameOrMO2ExecutionAuthorized ||
		p.UIOrActionInputAuthorized || p.RuntimeCaptureAuthorized || p.SaveOrCosaveWriteAuthorized ||
		p.ProcessTerminationAuthorized || p.FilesystemMutationAuthorized || p.CloudInteractionAuthorized {
		return errors.New("hardening plan grants prohibited runtime authority")
	}
	if !validSHA(p.HardeningSealSHA256) {
		return errors.New("hardening seal is invalid")
	}
	want, err := hardeningSeal(p)
	if err != nil || want != p.HardeningSealSHA256 {
		return errors.New("hardening seal mismatch")
	}
	return nil
}

func buildHardenedPlanFromBase(base Plan, baseSHA string, s HardeningSpec) (HardeningPlan, error) {
	if err := ValidatePlan(base); err != nil || !validSHA(baseSHA) {
		return HardeningPlan{}, errors.New("base Phase E plan is invalid")
	}
	if err := validateHardeningSpec(s); err != nil {
		return HardeningPlan{}, err
	}
	p := HardeningPlan{
		SchemaVersion: HardeningSchemaVersion, PhaseEModelScope: ModelScopeSyntheticIsolated,
		DevelopmentOnly: true, PlanningOnly: true, ModelOnly: true, BasePlanSHA256: baseSHA,
		RuntimeEvidenceStatus: RuntimeEvidenceUnknown, ContextEvidenceStatus: HardeningContextUnknown,
		PhaseBRealEvidenceStatus: PhaseBRealEvidenceOutstanding,
		RuntimeIdentity: RuntimeIdentityHardening{
			s.GameRuntimeSHA256, s.GameExecutableSHA256, s.GameDataManifestSHA256,
			s.SKSELoaderSHA256, s.SKSERuntimeSHA256, s.ModlistManifestSHA256, s.LoadOrderManifestSHA256,
			s.ConfigManifestSHA256, s.VisualStackManifestSHA256, s.GeneratorOutputManifestSHA256,
			s.BehaviorGraphManifestSHA256, true, true,
		},
		DisplayInput: DisplayInputHardening{
			s.MonitorTopologySHA256, s.PrimaryDisplaySHA256, s.ResolutionWidth, s.ResolutionHeight,
			s.RefreshMilliHz, s.DPIScalePermille, s.HDRMode, s.WindowMode, s.UIScalePermille,
			s.WindowPlacementSHA256, s.KeyboardLayoutSHA256, s.IMEState, s.ControllerState,
			s.ControllerMappingSHA256, s.OverlaySetSHA256, s.AccessibilityOverlaySetSHA256,
			s.FocusOwnerSHA256, true, true, true, true,
		},
		Capture: CaptureHardening{
			HardeningCaptureMethod, HardeningCaptureScaling, s.CaptureImplementationSHA256,
			true, true, false, true, true, false, false, false, false,
		},
		SaveIsolation: SaveHardening{
			s.NamespaceOwnershipManifestSHA256, s.SKSECosaveSchemaSHA256,
			true, false, true, true, true, true, true, true,
		},
		RequiredAdditionalPassSignals: canonicalHardeningSignals(),
		SeparateRuntimeGateRequired:   true,
	}
	seal, _ := hardeningSeal(p)
	p.HardeningSealSHA256 = seal
	return p, ValidateHardenedPlan(p)
}

func validateHardeningSpec(s HardeningSpec) error {
	if err := validateRuntimeHardening(RuntimeIdentityHardening{
		s.GameRuntimeSHA256, s.GameExecutableSHA256, s.GameDataManifestSHA256, s.SKSELoaderSHA256,
		s.SKSERuntimeSHA256, s.ModlistManifestSHA256, s.LoadOrderManifestSHA256, s.ConfigManifestSHA256,
		s.VisualStackManifestSHA256, s.GeneratorOutputManifestSHA256, s.BehaviorGraphManifestSHA256, true, true,
	}); err != nil {
		return err
	}
	return validateDisplayHardening(DisplayInputHardening{
		s.MonitorTopologySHA256, s.PrimaryDisplaySHA256, s.ResolutionWidth, s.ResolutionHeight,
		s.RefreshMilliHz, s.DPIScalePermille, s.HDRMode, s.WindowMode, s.UIScalePermille,
		s.WindowPlacementSHA256, s.KeyboardLayoutSHA256, s.IMEState, s.ControllerState,
		s.ControllerMappingSHA256, s.OverlaySetSHA256, s.AccessibilityOverlaySetSHA256,
		s.FocusOwnerSHA256, true, true, true, true,
	})
}

func validateRuntimeHardening(v RuntimeIdentityHardening) error {
	hashes := []string{v.GameRuntimeSHA256, v.GameExecutableSHA256, v.GameDataManifestSHA256, v.SKSELoaderSHA256,
		v.SKSERuntimeSHA256, v.ModlistManifestSHA256, v.LoadOrderManifestSHA256, v.ConfigManifestSHA256,
		v.VisualStackManifestSHA256, v.GeneratorOutputManifestSHA256, v.BehaviorGraphManifestSHA256}
	if !allValidSHAs(hashes...) || !v.ExactIdentityRequired || !v.DriftFailsClosed {
		return errors.New("exact runtime identity hardening is invalid")
	}
	return nil
}

func validateDisplayHardening(v DisplayInputHardening) error {
	hashes := []string{v.MonitorTopologySHA256, v.PrimaryDisplaySHA256, v.WindowPlacementSHA256,
		v.KeyboardLayoutSHA256, v.ControllerMappingSHA256, v.OverlaySetSHA256,
		v.AccessibilityOverlaySetSHA256, v.FocusOwnerSHA256}
	if !allValidSHAs(hashes...) || v.ResolutionWidth < 1024 || v.ResolutionWidth > 7680 ||
		v.ResolutionHeight < 720 || v.ResolutionHeight > 4320 || v.RefreshMilliHz < 30000 ||
		v.RefreshMilliHz > 500000 || v.DPIScalePermille < 1000 || v.DPIScalePermille > 4000 ||
		v.UIScalePermille < 500 || v.UIScalePermille > 3000 {
		return errors.New("display/input identity or numeric bounds are invalid")
	}
	if v.HDRMode != "SDR" && v.HDRMode != "HDR" {
		return errors.New("HDR mode is invalid")
	}
	if v.WindowMode != HardeningWindowed && v.WindowMode != HardeningBorderless {
		return errors.New("window mode is not fixed")
	}
	if v.IMEState != HardeningIMEState || (v.ControllerState != HardeningControllerNone && v.ControllerState != HardeningControllerBound) {
		return errors.New("deterministic input context is invalid")
	}
	if !v.ContextDriftFailsClosed || !v.UnexpectedOverlayFailsClosed || !v.FocusOwnerRequired || !v.UACOrProtectedDesktopAbort {
		return errors.New("display/input drift does not fail closed")
	}
	return nil
}

func validateCaptureHardening(v CaptureHardening) error {
	if v.Method != HardeningCaptureMethod || v.ScalingMode != HardeningCaptureScaling ||
		!validSHA(v.ImplementationSHA256) || !v.RedactionBeforeDurableRetain || !v.RawCaptureEphemeralOnly ||
		v.RawCaptureRetentionAuthorized || !v.RedactedArtifactHashRequired || !v.MetadataSidecarPrivacyScan ||
		v.LocalPathPersistenceAllowed || v.AccountIdentityPersistence || v.CredentialPersistence || v.RuntimeCaptureAuthorized {
		return errors.New("capture privacy boundary is invalid")
	}
	return nil
}

func validateSaveHardening(v SaveHardening) error {
	if !allValidSHAs(v.NamespaceOwnershipManifestSHA256, v.SKSECosaveSchemaSHA256) ||
		!v.ExclusiveCreateRequired || v.ExistingSaveReuseAllowed || !v.SerializationErrorZeroRequired ||
		!v.MissingFormZeroRequired || !v.ChangedFormIDZeroRequired || !v.PostLoadScriptStabilization ||
		!v.SaveReloadPersistenceCheck || !v.CloudAbsenceSignalRequired {
		return errors.New("save/co-save hardening is invalid")
	}
	return nil
}

func canonicalHardeningSignals() []HardeningSignal {
	return []HardeningSignal{
		{"NO_BOUNDED_CRITICAL_LOG_OR_CRASH_SIGNAL", "LOG_CRASH", true, false, false},
		{"EXPECTED_PERSISTENCE_AFTER_RELOAD_SIGNAL", "PERSISTENCE", true, false, true},
		{"EXPECTED_OUTPUT_STATE_SIGNAL", "OUTPUT_STATE", true, false, true},
		{"CLOUD_SAVE_ABSENCE_SIGNAL", "CLOUD", true, false, false},
		{"DISPOSABLE_SAVE_OWNERSHIP_SIGNAL", "SAVE_OWNERSHIP", true, false, false},
	}
}

func hardeningSpecFromPlan(p HardeningPlan) HardeningSpec {
	r, d := p.RuntimeIdentity, p.DisplayInput
	return HardeningSpec{
		r.GameRuntimeSHA256, r.GameExecutableSHA256, r.GameDataManifestSHA256, r.SKSELoaderSHA256,
		r.SKSERuntimeSHA256, r.ModlistManifestSHA256, r.LoadOrderManifestSHA256, r.ConfigManifestSHA256,
		r.VisualStackManifestSHA256, r.GeneratorOutputManifestSHA256, r.BehaviorGraphManifestSHA256,
		d.MonitorTopologySHA256, d.PrimaryDisplaySHA256, d.ResolutionWidth, d.ResolutionHeight,
		d.RefreshMilliHz, d.DPIScalePermille, d.UIScalePermille, d.HDRMode, d.WindowMode,
		d.WindowPlacementSHA256, d.KeyboardLayoutSHA256, d.IMEState, d.ControllerState,
		d.ControllerMappingSHA256, d.OverlaySetSHA256, d.AccessibilityOverlaySetSHA256,
		d.FocusOwnerSHA256, p.Capture.ImplementationSHA256, p.SaveIsolation.NamespaceOwnershipManifestSHA256,
		p.SaveIsolation.SKSECosaveSchemaSHA256,
	}
}

func hardeningSeal(p HardeningPlan) (string, error) {
	p.HardeningSealSHA256 = ""
	raw, err := json.Marshal(p)
	if err != nil {
		return "", err
	}
	return shaBytes(raw), nil
}

func allValidSHAs(values ...string) bool {
	for _, value := range values {
		if !validSHA(value) {
			return false
		}
	}
	return true
}
