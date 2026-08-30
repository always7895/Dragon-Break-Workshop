package visuallightingqaharness

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"reflect"
	"regexp"
	"sort"
	"strings"
)

const (
	SchemaVersion = "modops.event181-visual-lighting-qa-harness-plan.v2"

	ModelScopeSyntheticIsolated   = "SYNTHETIC_ISOLATED_ONLY"
	RuntimeEvidenceUnknown        = "RUNTIME_UNKNOWN"
	PhaseBRealEvidenceOutstanding = "OUTSTANDING_NOT_SUBSTITUTED"
	ExternalAuthorizationRequired = "EXTERNAL_AUTHORIZATION_REQUIRED"

	MaxRawPlanBytes = 768 * 1024
)

var (
	opaqueIDPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.-]{15,127}$`)
	tokenPattern    = regexp.MustCompile(`^[A-Z][A-Z0-9_]{2,63}$`)
	shaPattern      = regexp.MustCompile(`^[0-9a-f]{64}$`)
)

const (
	RoleRenderer        = "RENDERER"
	RoleShader          = "SHADER"
	RoleWeather         = "WEATHER"
	RoleLighting        = "LIGHTING"
	RolePostprocess     = "POSTPROCESS"
	RolePBR             = "PBR"
	RoleUpscaler        = "UPSCALER"
	RoleShadow          = "SHADOW"
	RoleVolumetric      = "VOLUMETRIC"
	RoleGrass           = "GRASS"
	RoleLOD             = "LOD"
	RoleFrameGeneration = "FRAME_GENERATION"
	RoleColorProfile    = "COLOR_PROFILE"
	RoleDriverOverride  = "DRIVER_OVERRIDE"
)

const (
	SceneInteriorStatic = "INTERIOR_STATIC"
	SceneExteriorDay    = "EXTERIOR_DAY"
	SceneExteriorNight  = "EXTERIOR_NIGHT"
	SceneWeatherStress  = "WEATHER_STRESS"
)

const (
	ProfileStability   = "STABILITY"
	ProfileBalanced    = "BALANCED"
	ProfileQuality     = "QUALITY"
	ProfilePerformance = "PERFORMANCE"
)

type ComponentSpec struct {
	Role                string
	ComponentID         string
	VersionID           string
	ConfigSHA256        string
	AssetManifestSHA256 string
}

type DisplaySpec struct {
	MonitorID                  string
	Width                      int
	Height                     int
	RefreshMilliHz             int
	HDRMode                    string
	DPIMilli                   int
	UIScaleMilli               int
	WindowMode                 string
	MultiMonitorTopologySHA256 string
}

type SceneSpec struct {
	SceneID         string
	Class           string
	CellID          string
	WeatherID       string
	TimeMinute      int
	CameraFixtureID string
	PlayerFixtureID string
	NPCFixtureID    string
	RNGSeed         uint64
	ParticleSeed    uint64
	WarmupSamples   int
	SteadySamples   int
	TolerancePPM    int
	ConfidencePPM   int
	BaselineSHA256  string
}

type BudgetSpec struct {
	MaxP95FrameTimeUS  int
	MinFPSMilli        int
	MaxVRAMMiB         int
	MaxRAMMiB          int
	MaxDrawCalls       int
	MaxShaderCompileMS int
}

type ProfileSpec struct {
	Class  string
	TierID string
	Budget BudgetSpec
}

type CompatibilityEdgeSpec struct {
	LeftRole    string
	RightRole   string
	Disposition string
}

type Spec struct {
	HarnessID            string
	PhaseFPlanSHA256     string
	PhaseFPlanSealSHA256 string
	Components           []ComponentSpec
	Display              DisplaySpec
	Scenes               []SceneSpec
	Profiles             []ProfileSpec
	Compatibility        []CompatibilityEdgeSpec
}

type ComponentBinding struct {
	Role                string `json:"role"`
	ComponentID         string `json:"component_id"`
	VersionID           string `json:"version_id"`
	ConfigSHA256        string `json:"config_sha256"`
	AssetManifestSHA256 string `json:"asset_manifest_sha256"`
}

type DisplayContext struct {
	MonitorID                  string `json:"monitor_id"`
	Width                      int    `json:"width"`
	Height                     int    `json:"height"`
	RefreshMilliHz             int    `json:"refresh_millihz"`
	HDRMode                    string `json:"hdr_mode"`
	DPIMilli                   int    `json:"dpi_milli"`
	UIScaleMilli               int    `json:"ui_scale_milli"`
	WindowMode                 string `json:"window_mode"`
	MultiMonitorTopologySHA256 string `json:"multi_monitor_topology_sha256"`
}

type SceneFixture struct {
	SceneID                       string `json:"scene_id"`
	Class                         string `json:"class"`
	CellID                        string `json:"cell_id"`
	WeatherID                     string `json:"weather_id"`
	TimeMinute                    int    `json:"time_minute"`
	CameraFixtureID               string `json:"camera_fixture_id"`
	PlayerFixtureID               string `json:"player_fixture_id"`
	NPCFixtureID                  string `json:"npc_fixture_id"`
	RNGSeed                       uint64 `json:"rng_seed"`
	ParticleSeed                  uint64 `json:"particle_seed"`
	WarmupSamples                 int    `json:"warmup_samples"`
	SteadySamples                 int    `json:"steady_samples"`
	TolerancePPM                  int    `json:"tolerance_ppm"`
	ConfidencePPM                 int    `json:"confidence_ppm"`
	BaselineSHA256                string `json:"baseline_sha256"`
	WarmupExcludedFromSteadyState bool   `json:"warmup_excluded_from_steady_state"`
	RuntimeCaptureAuthorized      bool   `json:"runtime_capture_authorized"`
}

type Budget struct {
	MaxP95FrameTimeUS  int `json:"max_p95_frame_time_us"`
	MinFPSMilli        int `json:"min_fps_milli"`
	MaxVRAMMiB         int `json:"max_vram_mib"`
	MaxRAMMiB          int `json:"max_ram_mib"`
	MaxDrawCalls       int `json:"max_draw_calls"`
	MaxShaderCompileMS int `json:"max_shader_compile_ms"`
}

type Profile struct {
	Class                   string `json:"class"`
	TierID                  string `json:"tier_id"`
	Budget                  Budget `json:"budget"`
	AestheticReviewRequired bool   `json:"aesthetic_review_required"`
}

type CompatibilityEdge struct {
	LeftRole    string `json:"left_role"`
	RightRole   string `json:"right_role"`
	Disposition string `json:"disposition"`
}

type Detector struct {
	Name                         string `json:"name"`
	IndependenceDomain           string `json:"independence_domain"`
	Required                     bool   `json:"required"`
	Observed                     bool   `json:"observed"`
	RuntimeObservationAuthorized bool   `json:"runtime_observation_authorized"`
}

type SignalRequirement struct {
	Name                         string `json:"name"`
	IndependenceDomain           string `json:"independence_domain"`
	Required                     bool   `json:"required"`
	Observed                     bool   `json:"observed"`
	RuntimeObservationAuthorized bool   `json:"runtime_observation_authorized"`
}

type CaptureEvidencePlan struct {
	ClientAreaOnly           bool `json:"client_area_only"`
	PrivacyRedactionRequired bool `json:"privacy_redaction_required"`
	MetadataScrubRequired    bool `json:"metadata_scrub_required"`
	RuntimeCaptureAuthorized bool `json:"runtime_capture_authorized"`
}

type ReadbackPlan struct {
	ConfigurationReadbackRequired  bool `json:"configuration_readback_required"`
	BeforeAfterByteBindingRequired bool `json:"before_after_byte_binding_required"`
	WriteAuthorized                bool `json:"write_authorized"`
}

type Plan struct {
	SchemaVersion                             string              `json:"schema_version"`
	DevelopmentOnly                           bool                `json:"development_only"`
	PlanningOnly                              bool                `json:"planning_only"`
	ModelOnly                                 bool                `json:"model_only"`
	PhaseGModelScope                          string              `json:"phase_g_model_scope"`
	PhaseBRealLocalCapabilityEvidenceStatus   string              `json:"phase_b_real_local_capability_evidence_status"`
	PhaseBRuntimeEvidenceSubstitutionAllowed  bool                `json:"phase_b_runtime_evidence_substitution_allowed"`
	PhaseERuntimeEvidenceStatus               string              `json:"phase_e_runtime_evidence_status"`
	PhaseFRuntimeEvidenceStatus               string              `json:"phase_f_runtime_evidence_status"`
	PhaseGRuntimeEvidenceStatus               string              `json:"phase_g_runtime_evidence_status"`
	Disposition                               string              `json:"disposition"`
	HarnessID                                 string              `json:"harness_id"`
	PhaseFPlanSHA256                          string              `json:"phase_f_plan_sha256"`
	PhaseFPlanSealSHA256                      string              `json:"phase_f_plan_seal_sha256"`
	Components                                []ComponentBinding  `json:"components"`
	Display                                   DisplayContext      `json:"display"`
	Scenes                                    []SceneFixture      `json:"scenes"`
	Profiles                                  []Profile           `json:"profiles"`
	Compatibility                             []CompatibilityEdge `json:"compatibility"`
	FailureDetectors                          []Detector          `json:"failure_detectors"`
	RequiredPassSignals                       []SignalRequirement `json:"required_pass_signals"`
	CaptureEvidence                           CaptureEvidencePlan `json:"capture_evidence"`
	Readback                                  ReadbackPlan        `json:"readback"`
	ProtectedProfileNoDriftRequired           bool                `json:"protected_profile_no_drift_required"`
	ProtectedSaveNoDriftRequired              bool                `json:"protected_save_no_drift_required"`
	DriverStateNoDriftRequired                bool                `json:"driver_state_no_drift_required"`
	FormalProfileNoDriftRequired              bool                `json:"formal_profile_no_drift_required"`
	DeterministicReplayRequired               bool                `json:"deterministic_replay_required"`
	AutomaticAestheticPassAllowed             bool                `json:"automatic_aesthetic_pass_allowed"`
	AmbiguousVisualQualityRequiresReview      bool                `json:"ambiguous_visual_quality_requires_review"`
	MultipleIndependentRuntimeSignalsRequired bool                `json:"multiple_independent_runtime_signals_required"`
	UnknownContextOrLowConfidenceFailsClosed  bool                `json:"unknown_context_or_low_confidence_fails_closed"`
	SeparateRuntimeGateRequired               bool                `json:"separate_runtime_gate_required"`
	OperationalCapacityConsumptionAuthorized  bool                `json:"operational_capacity_consumption_authorized"`
	GameOrMO2AccessAuthorized                 bool                `json:"game_or_mo2_access_authorized"`
	RuntimeExecutionAuthorized                bool                `json:"runtime_execution_authorized"`
	GameOrMO2ExecutionAuthorized              bool                `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                      bool                `json:"skse_launch_authorized"`
	RuntimeInputAuthorized                    bool                `json:"runtime_input_authorized"`
	RuntimeCaptureAuthorized                  bool                `json:"runtime_capture_authorized"`
	ConfigOrDriverWriteAuthorized             bool                `json:"config_or_driver_write_authorized"`
	ShaderOrPostprocessInjectionAuthorized    bool                `json:"shader_or_postprocess_injection_authorized"`
	SaveOrCosaveWriteAuthorized               bool                `json:"save_or_cosave_write_authorized"`
	FilesystemMutationAuthorized              bool                `json:"filesystem_mutation_authorized"`
	ProcessTerminationAuthorized              bool                `json:"process_termination_authorized"`
	ShaderOrCacheCleanupAuthorized            bool                `json:"shader_or_cache_cleanup_authorized"`
	CloudInteractionAuthorized                bool                `json:"cloud_interaction_authorized"`
	PlanSealSHA256                            string              `json:"plan_seal_sha256"`
}

func BuildPlan(spec Spec) (Plan, error) {
	if err := validateSpecBasics(spec); err != nil {
		return Plan{}, err
	}
	components, err := canonicalizeComponents(spec.Components)
	if err != nil {
		return Plan{}, err
	}
	display, err := canonicalizeDisplay(spec.Display)
	if err != nil {
		return Plan{}, err
	}
	scenes, err := canonicalizeScenes(spec.Scenes)
	if err != nil {
		return Plan{}, err
	}
	profiles, err := canonicalizeProfiles(spec.Profiles)
	if err != nil {
		return Plan{}, err
	}
	compatibility, err := canonicalizeCompatibility(spec.Compatibility)
	if err != nil {
		return Plan{}, err
	}
	plan := Plan{
		SchemaVersion:                             SchemaVersion,
		DevelopmentOnly:                           true,
		PlanningOnly:                              true,
		ModelOnly:                                 true,
		PhaseGModelScope:                          ModelScopeSyntheticIsolated,
		PhaseBRealLocalCapabilityEvidenceStatus:   PhaseBRealEvidenceOutstanding,
		PhaseBRuntimeEvidenceSubstitutionAllowed:  false,
		PhaseERuntimeEvidenceStatus:               RuntimeEvidenceUnknown,
		PhaseFRuntimeEvidenceStatus:               RuntimeEvidenceUnknown,
		PhaseGRuntimeEvidenceStatus:               RuntimeEvidenceUnknown,
		Disposition:                               ExternalAuthorizationRequired,
		HarnessID:                                 spec.HarnessID,
		PhaseFPlanSHA256:                          spec.PhaseFPlanSHA256,
		PhaseFPlanSealSHA256:                      spec.PhaseFPlanSealSHA256,
		Components:                                components,
		Display:                                   display,
		Scenes:                                    scenes,
		Profiles:                                  profiles,
		Compatibility:                             compatibility,
		FailureDetectors:                          canonicalDetectors(),
		RequiredPassSignals:                       canonicalSignals(),
		CaptureEvidence:                           CaptureEvidencePlan{ClientAreaOnly: true, PrivacyRedactionRequired: true, MetadataScrubRequired: true, RuntimeCaptureAuthorized: false},
		Readback:                                  ReadbackPlan{ConfigurationReadbackRequired: true, BeforeAfterByteBindingRequired: true, WriteAuthorized: false},
		ProtectedProfileNoDriftRequired:           true,
		ProtectedSaveNoDriftRequired:              true,
		DriverStateNoDriftRequired:                true,
		FormalProfileNoDriftRequired:              true,
		DeterministicReplayRequired:               true,
		AutomaticAestheticPassAllowed:             false,
		AmbiguousVisualQualityRequiresReview:      true,
		MultipleIndependentRuntimeSignalsRequired: true,
		UnknownContextOrLowConfidenceFailsClosed:  true,
		SeparateRuntimeGateRequired:               true,
		OperationalCapacityConsumptionAuthorized:  false,
		GameOrMO2AccessAuthorized:                 false,
		RuntimeExecutionAuthorized:                false,
		GameOrMO2ExecutionAuthorized:              false,
		SKSELaunchAuthorized:                      false,
		RuntimeInputAuthorized:                    false,
		RuntimeCaptureAuthorized:                  false,
		ConfigOrDriverWriteAuthorized:             false,
		ShaderOrPostprocessInjectionAuthorized:    false,
		SaveOrCosaveWriteAuthorized:               false,
		FilesystemMutationAuthorized:              false,
		ProcessTerminationAuthorized:              false,
		ShaderOrCacheCleanupAuthorized:            false,
		CloudInteractionAuthorized:                false,
	}
	seal, err := planSeal(plan)
	if err != nil {
		return Plan{}, err
	}
	plan.PlanSealSHA256 = seal
	if err := ValidatePlan(plan); err != nil {
		return Plan{}, err
	}
	return plan, nil
}

func ValidatePlan(plan Plan) error {
	if plan.SchemaVersion != SchemaVersion || !plan.DevelopmentOnly || !plan.PlanningOnly || !plan.ModelOnly || plan.PhaseGModelScope != ModelScopeSyntheticIsolated {
		return errors.New("plan identity or Phase G model scope is invalid")
	}
	if plan.PhaseBRealLocalCapabilityEvidenceStatus != PhaseBRealEvidenceOutstanding || plan.PhaseBRuntimeEvidenceSubstitutionAllowed {
		return errors.New("Phase B evidence boundary is invalid")
	}
	if plan.PhaseERuntimeEvidenceStatus != RuntimeEvidenceUnknown || plan.PhaseFRuntimeEvidenceStatus != RuntimeEvidenceUnknown || plan.PhaseGRuntimeEvidenceStatus != RuntimeEvidenceUnknown {
		return errors.New("runtime evidence status was widened")
	}
	if plan.Disposition != ExternalAuthorizationRequired || !plan.SeparateRuntimeGateRequired {
		return errors.New("separate runtime gate boundary is invalid")
	}
	if err := validateOpaqueID(plan.HarnessID); err != nil {
		return fmt.Errorf("harness identity: %w", err)
	}
	if !validSHA(plan.PhaseFPlanSHA256) || !validSHA(plan.PhaseFPlanSealSHA256) || plan.PhaseFPlanSHA256 == plan.PhaseFPlanSealSHA256 {
		return errors.New("Phase F byte/seal binding is invalid")
	}
	if err := validateCanonicalComponents(plan.Components); err != nil {
		return err
	}
	if err := validateDisplay(plan.Display); err != nil {
		return err
	}
	if err := validateCanonicalScenes(plan.Scenes); err != nil {
		return err
	}
	if err := validateCanonicalProfiles(plan.Profiles); err != nil {
		return err
	}
	if err := validateCanonicalCompatibility(plan.Compatibility); err != nil {
		return err
	}
	if !reflect.DeepEqual(plan.FailureDetectors, canonicalDetectors()) {
		return errors.New("visual anomaly detector matrix drifted")
	}
	if !reflect.DeepEqual(plan.RequiredPassSignals, canonicalSignals()) {
		return errors.New("required independent signal matrix drifted")
	}
	if !plan.CaptureEvidence.ClientAreaOnly || !plan.CaptureEvidence.PrivacyRedactionRequired || !plan.CaptureEvidence.MetadataScrubRequired || plan.CaptureEvidence.RuntimeCaptureAuthorized {
		return errors.New("capture evidence privacy or authority boundary is invalid")
	}
	if !plan.Readback.ConfigurationReadbackRequired || !plan.Readback.BeforeAfterByteBindingRequired || plan.Readback.WriteAuthorized {
		return errors.New("configuration readback boundary is invalid")
	}
	if !plan.ProtectedProfileNoDriftRequired || !plan.ProtectedSaveNoDriftRequired || !plan.DriverStateNoDriftRequired || !plan.FormalProfileNoDriftRequired || !plan.DeterministicReplayRequired {
		return errors.New("protected-state no-drift or replay policy is incomplete")
	}
	if plan.AutomaticAestheticPassAllowed || !plan.AmbiguousVisualQualityRequiresReview || !plan.MultipleIndependentRuntimeSignalsRequired || !plan.UnknownContextOrLowConfidenceFailsClosed {
		return errors.New("aesthetic review or fail-closed confidence policy is invalid")
	}
	if plan.OperationalCapacityConsumptionAuthorized || plan.GameOrMO2AccessAuthorized || plan.RuntimeExecutionAuthorized || plan.GameOrMO2ExecutionAuthorized || plan.SKSELaunchAuthorized || plan.RuntimeInputAuthorized || plan.RuntimeCaptureAuthorized ||
		plan.ConfigOrDriverWriteAuthorized || plan.ShaderOrPostprocessInjectionAuthorized || plan.SaveOrCosaveWriteAuthorized ||
		plan.FilesystemMutationAuthorized || plan.ProcessTerminationAuthorized || plan.ShaderOrCacheCleanupAuthorized || plan.CloudInteractionAuthorized {
		return errors.New("plan grants prohibited capacity, access, runtime, mutation, injection, cleanup, or cloud authority")
	}
	if !validSHA(plan.PlanSealSHA256) {
		return errors.New("plan seal is invalid")
	}
	want, err := planSeal(plan)
	if err != nil {
		return err
	}
	if want != plan.PlanSealSHA256 {
		return errors.New("plan seal does not bind canonical semantics")
	}
	return nil
}

func DecodePlan(raw []byte) (Plan, error) {
	if len(raw) == 0 || len(raw) > MaxRawPlanBytes {
		return Plan{}, fmt.Errorf("plan document size %d is outside 1..%d bytes", len(raw), MaxRawPlanBytes)
	}
	if err := rejectDuplicateOrCaseFoldEquivalentJSONKeys(raw); err != nil {
		return Plan{}, err
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	var plan Plan
	if err := decoder.Decode(&plan); err != nil {
		return Plan{}, err
	}
	if err := requireJSONEOF(decoder); err != nil {
		return Plan{}, err
	}
	canonical, err := json.Marshal(plan)
	if err != nil {
		return Plan{}, err
	}
	if !bytes.Equal(raw, canonical) {
		return Plan{}, errors.New("plan raw bytes are not canonical")
	}
	if err := ValidatePlan(plan); err != nil {
		return Plan{}, err
	}
	return plan, nil
}

func EncodePlan(plan Plan) ([]byte, error) {
	if err := ValidatePlan(plan); err != nil {
		return nil, err
	}
	return json.Marshal(plan)
}

func validateSpecBasics(spec Spec) error {
	if err := validateOpaqueID(spec.HarnessID); err != nil {
		return fmt.Errorf("harness identity: %w", err)
	}
	if !validSHA(spec.PhaseFPlanSHA256) || !validSHA(spec.PhaseFPlanSealSHA256) || spec.PhaseFPlanSHA256 == spec.PhaseFPlanSealSHA256 {
		return errors.New("Phase F byte/seal binding is invalid")
	}
	return nil
}

func canonicalRoles() []string {
	return []string{
		RoleRenderer, RoleShader, RoleWeather, RoleLighting, RolePostprocess, RolePBR, RoleUpscaler,
		RoleShadow, RoleVolumetric, RoleGrass, RoleLOD, RoleFrameGeneration, RoleColorProfile, RoleDriverOverride,
	}
}

func canonicalizeComponents(specs []ComponentSpec) ([]ComponentBinding, error) {
	if len(specs) != len(canonicalRoles()) {
		return nil, errors.New("render-stack component coverage is incomplete")
	}
	rank := map[string]int{}
	for i, role := range canonicalRoles() {
		rank[role] = i
	}
	copyOf := append([]ComponentSpec(nil), specs...)
	sort.Slice(copyOf, func(i, j int) bool { return rank[copyOf[i].Role] < rank[copyOf[j].Role] })
	seen := map[string]bool{}
	out := make([]ComponentBinding, 0, len(copyOf))
	for _, item := range copyOf {
		if _, ok := rank[item.Role]; !ok || seen[item.Role] {
			return nil, fmt.Errorf("render-stack role is unknown or duplicated: %s", item.Role)
		}
		seen[item.Role] = true
		for name, value := range map[string]string{"component": item.ComponentID, "version": item.VersionID} {
			if err := validateOpaqueID(value); err != nil {
				return nil, fmt.Errorf("%s identity for %s: %w", name, item.Role, err)
			}
		}
		if !validSHA(item.ConfigSHA256) || !validSHA(item.AssetManifestSHA256) || item.ConfigSHA256 == item.AssetManifestSHA256 {
			return nil, fmt.Errorf("configuration or asset binding is invalid for %s", item.Role)
		}
		out = append(out, ComponentBinding{Role: item.Role, ComponentID: item.ComponentID, VersionID: item.VersionID, ConfigSHA256: item.ConfigSHA256, AssetManifestSHA256: item.AssetManifestSHA256})
	}
	return out, nil
}

func validateCanonicalComponents(components []ComponentBinding) error {
	specs := make([]ComponentSpec, 0, len(components))
	for i, component := range components {
		if i >= len(canonicalRoles()) || component.Role != canonicalRoles()[i] {
			return errors.New("render-stack component order is not canonical")
		}
		specs = append(specs, ComponentSpec(component))
	}
	expected, err := canonicalizeComponents(specs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(components, expected) {
		return errors.New("render-stack component matrix drifted")
	}
	return nil
}

func canonicalizeDisplay(spec DisplaySpec) (DisplayContext, error) {
	out := DisplayContext(spec)
	if err := validateDisplay(out); err != nil {
		return DisplayContext{}, err
	}
	return out, nil
}

func validateDisplay(display DisplayContext) error {
	if err := validateOpaqueID(display.MonitorID); err != nil {
		return fmt.Errorf("monitor identity: %w", err)
	}
	if display.Width < 1280 || display.Width > 16384 || display.Height < 720 || display.Height > 8640 {
		return errors.New("display resolution is outside bounded model range")
	}
	if display.RefreshMilliHz < 30_000 || display.RefreshMilliHz > 1_000_000 {
		return errors.New("display refresh is outside bounded model range")
	}
	if display.HDRMode != "HDR" && display.HDRMode != "SDR" {
		return errors.New("HDR/SDR mode is invalid")
	}
	if display.DPIMilli < 500 || display.DPIMilli > 4000 || display.UIScaleMilli < 500 || display.UIScaleMilli > 4000 {
		return errors.New("DPI or UI scale is outside bounded model range")
	}
	if display.WindowMode != "BORDERLESS" && display.WindowMode != "WINDOWED" && display.WindowMode != "EXCLUSIVE_FULLSCREEN" {
		return errors.New("window mode is invalid")
	}
	if !validSHA(display.MultiMonitorTopologySHA256) {
		return errors.New("multi-monitor topology binding is invalid")
	}
	return nil
}

func canonicalSceneClasses() []string {
	return []string{SceneInteriorStatic, SceneExteriorDay, SceneExteriorNight, SceneWeatherStress}
}

func canonicalizeScenes(specs []SceneSpec) ([]SceneFixture, error) {
	if len(specs) != len(canonicalSceneClasses()) {
		return nil, errors.New("reference-scene coverage is incomplete")
	}
	rank := map[string]int{}
	for i, class := range canonicalSceneClasses() {
		rank[class] = i
	}
	copyOf := append([]SceneSpec(nil), specs...)
	sort.Slice(copyOf, func(i, j int) bool { return rank[copyOf[i].Class] < rank[copyOf[j].Class] })
	seenClass := map[string]bool{}
	seenID := map[string]bool{}
	out := make([]SceneFixture, 0, len(copyOf))
	for _, item := range copyOf {
		if _, ok := rank[item.Class]; !ok || seenClass[item.Class] {
			return nil, fmt.Errorf("scene class is unknown or duplicated: %s", item.Class)
		}
		seenClass[item.Class] = true
		for name, value := range map[string]string{
			"scene": item.SceneID, "cell": item.CellID, "weather": item.WeatherID, "camera": item.CameraFixtureID,
			"player": item.PlayerFixtureID, "npc": item.NPCFixtureID,
		} {
			if err := validateOpaqueID(value); err != nil {
				return nil, fmt.Errorf("%s identity: %w", name, err)
			}
		}
		if seenID[item.SceneID] {
			return nil, errors.New("scene identity is duplicated")
		}
		seenID[item.SceneID] = true
		if item.TimeMinute < 0 || item.TimeMinute >= 24*60 {
			return nil, errors.New("scene time is invalid")
		}
		if item.RNGSeed == 0 || item.ParticleSeed == 0 || item.RNGSeed == item.ParticleSeed {
			return nil, errors.New("scene RNG/particle seeds are invalid")
		}
		if item.WarmupSamples < 2 || item.WarmupSamples > 100 || item.SteadySamples < 3 || item.SteadySamples > 1000 {
			return nil, errors.New("scene warmup or steady-state sample count is invalid")
		}
		if item.TolerancePPM < 1 || item.TolerancePPM > 100_000 || item.ConfidencePPM < 950_000 || item.ConfidencePPM > 1_000_000 {
			return nil, errors.New("scene tolerance or confidence is outside fail-closed range")
		}
		if !validSHA(item.BaselineSHA256) {
			return nil, errors.New("scene visual baseline binding is invalid")
		}
		out = append(out, SceneFixture{
			SceneID: item.SceneID, Class: item.Class, CellID: item.CellID, WeatherID: item.WeatherID, TimeMinute: item.TimeMinute,
			CameraFixtureID: item.CameraFixtureID, PlayerFixtureID: item.PlayerFixtureID, NPCFixtureID: item.NPCFixtureID,
			RNGSeed: item.RNGSeed, ParticleSeed: item.ParticleSeed, WarmupSamples: item.WarmupSamples, SteadySamples: item.SteadySamples,
			TolerancePPM: item.TolerancePPM, ConfidencePPM: item.ConfidencePPM, BaselineSHA256: item.BaselineSHA256,
			WarmupExcludedFromSteadyState: true, RuntimeCaptureAuthorized: false,
		})
	}
	return out, nil
}

func validateCanonicalScenes(scenes []SceneFixture) error {
	specs := make([]SceneSpec, 0, len(scenes))
	for i, scene := range scenes {
		if i >= len(canonicalSceneClasses()) || scene.Class != canonicalSceneClasses()[i] || !scene.WarmupExcludedFromSteadyState || scene.RuntimeCaptureAuthorized {
			return errors.New("scene order, warmup separation, or capture boundary is invalid")
		}
		specs = append(specs, SceneSpec{
			SceneID: scene.SceneID, Class: scene.Class, CellID: scene.CellID, WeatherID: scene.WeatherID, TimeMinute: scene.TimeMinute,
			CameraFixtureID: scene.CameraFixtureID, PlayerFixtureID: scene.PlayerFixtureID, NPCFixtureID: scene.NPCFixtureID,
			RNGSeed: scene.RNGSeed, ParticleSeed: scene.ParticleSeed, WarmupSamples: scene.WarmupSamples, SteadySamples: scene.SteadySamples,
			TolerancePPM: scene.TolerancePPM, ConfidencePPM: scene.ConfidencePPM, BaselineSHA256: scene.BaselineSHA256,
		})
	}
	expected, err := canonicalizeScenes(specs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(scenes, expected) {
		return errors.New("reference-scene matrix drifted")
	}
	return nil
}

func canonicalProfileClasses() []string {
	return []string{ProfileStability, ProfileBalanced, ProfileQuality, ProfilePerformance}
}

func canonicalizeProfiles(specs []ProfileSpec) ([]Profile, error) {
	if len(specs) != len(canonicalProfileClasses()) {
		return nil, errors.New("profile model coverage is incomplete")
	}
	rank := map[string]int{}
	for i, class := range canonicalProfileClasses() {
		rank[class] = i
	}
	copyOf := append([]ProfileSpec(nil), specs...)
	sort.Slice(copyOf, func(i, j int) bool { return rank[copyOf[i].Class] < rank[copyOf[j].Class] })
	seen := map[string]bool{}
	out := make([]Profile, 0, len(copyOf))
	for _, item := range copyOf {
		if _, ok := rank[item.Class]; !ok || seen[item.Class] {
			return nil, fmt.Errorf("profile class is unknown or duplicated: %s", item.Class)
		}
		seen[item.Class] = true
		if err := validateOpaqueID(item.TierID); err != nil {
			return nil, fmt.Errorf("profile tier identity: %w", err)
		}
		budget := Budget(item.Budget)
		if err := validateBudget(budget); err != nil {
			return nil, fmt.Errorf("%s budget: %w", item.Class, err)
		}
		out = append(out, Profile{Class: item.Class, TierID: item.TierID, Budget: budget, AestheticReviewRequired: true})
	}
	return out, nil
}

func validateBudget(b Budget) error {
	if b.MaxP95FrameTimeUS < 1000 || b.MaxP95FrameTimeUS > 100_000 ||
		b.MinFPSMilli < 10_000 || b.MinFPSMilli > 1_000_000 ||
		b.MaxVRAMMiB < 1024 || b.MaxVRAMMiB > 262_144 ||
		b.MaxRAMMiB < 2048 || b.MaxRAMMiB > 524_288 ||
		b.MaxDrawCalls < 1000 || b.MaxDrawCalls > 10_000_000 ||
		b.MaxShaderCompileMS < 1 || b.MaxShaderCompileMS > 600_000 {
		return errors.New("performance budget is outside bounded model range")
	}
	return nil
}

func validateCanonicalProfiles(profiles []Profile) error {
	specs := make([]ProfileSpec, 0, len(profiles))
	for i, profile := range profiles {
		if i >= len(canonicalProfileClasses()) || profile.Class != canonicalProfileClasses()[i] || !profile.AestheticReviewRequired {
			return errors.New("profile order or aesthetic review policy is invalid")
		}
		specs = append(specs, ProfileSpec{Class: profile.Class, TierID: profile.TierID, Budget: BudgetSpec(profile.Budget)})
	}
	expected, err := canonicalizeProfiles(specs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(profiles, expected) {
		return errors.New("profile model matrix drifted")
	}
	return nil
}

func canonicalizeCompatibility(specs []CompatibilityEdgeSpec) ([]CompatibilityEdge, error) {
	if len(specs) < 3 || len(specs) > 64 {
		return nil, errors.New("compatibility graph edge count is outside bounded range")
	}
	roles := map[string]bool{}
	for _, role := range canonicalRoles() {
		roles[role] = true
	}
	copyOf := append([]CompatibilityEdgeSpec(nil), specs...)
	for i := range copyOf {
		if copyOf[i].LeftRole > copyOf[i].RightRole {
			copyOf[i].LeftRole, copyOf[i].RightRole = copyOf[i].RightRole, copyOf[i].LeftRole
		}
	}
	sort.Slice(copyOf, func(i, j int) bool {
		ki := copyOf[i].LeftRole + "\x00" + copyOf[i].RightRole
		kj := copyOf[j].LeftRole + "\x00" + copyOf[j].RightRole
		return ki < kj
	})
	seen := map[string]bool{}
	hasMutualExclusion := false
	out := make([]CompatibilityEdge, 0, len(copyOf))
	for _, item := range copyOf {
		if !roles[item.LeftRole] || !roles[item.RightRole] || item.LeftRole == item.RightRole {
			return nil, errors.New("compatibility edge references invalid component roles")
		}
		if item.Disposition != "MUTUALLY_EXCLUSIVE" && item.Disposition != "REVIEW_REQUIRED" {
			return nil, errors.New("compatibility disposition is invalid")
		}
		key := item.LeftRole + "\x00" + item.RightRole
		if seen[key] {
			return nil, errors.New("compatibility edge is duplicated")
		}
		seen[key] = true
		if item.Disposition == "MUTUALLY_EXCLUSIVE" {
			hasMutualExclusion = true
		}
		out = append(out, CompatibilityEdge{LeftRole: item.LeftRole, RightRole: item.RightRole, Disposition: item.Disposition})
	}
	if !hasMutualExclusion {
		return nil, errors.New("compatibility graph lacks fail-closed mutual exclusion")
	}
	return out, nil
}

func validateCanonicalCompatibility(edges []CompatibilityEdge) error {
	specs := make([]CompatibilityEdgeSpec, 0, len(edges))
	for _, edge := range edges {
		specs = append(specs, CompatibilityEdgeSpec(edge))
	}
	expected, err := canonicalizeCompatibility(specs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(edges, expected) {
		return errors.New("compatibility graph is not canonical")
	}
	return nil
}

func canonicalDetectors() []Detector {
	return []Detector{
		{Name: "MISSING_TEXTURE", IndependenceDomain: "ASSET_RESOLUTION", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "BLACK_FACE", IndependenceDomain: "FACEGEN", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "MATERIAL_SEAM", IndependenceDomain: "MATERIAL_CONTINUITY", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "Z_FIGHTING", IndependenceDomain: "DEPTH", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "FLICKER", IndependenceDomain: "TEMPORAL_STABILITY", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "CLIPPING", IndependenceDomain: "GEOMETRY", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "EXPOSURE_DRIFT", IndependenceDomain: "EXPOSURE", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "SCENE_DRIFT", IndependenceDomain: "SCENE_IDENTITY", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "PBR_NORMAL_PARALLAX_ERROR", IndependenceDomain: "PBR_SURFACE", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "REFLECTION_INCONSISTENCY", IndependenceDomain: "REFLECTION", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "SHADOW_LIGHT_INCONSISTENCY", IndependenceDomain: "LIGHT_TRANSPORT", Required: true, Observed: false, RuntimeObservationAuthorized: false},
	}
}

func canonicalSignals() []SignalRequirement {
	return []SignalRequirement{
		{Name: "VISUAL_REFERENCE_CONSISTENCY", IndependenceDomain: "VISUAL", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "FRAME_TIME_DISTRIBUTION", IndependenceDomain: "FRAME_TIME", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "FPS_DISTRIBUTION", IndependenceDomain: "FPS", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "VRAM_USAGE", IndependenceDomain: "VRAM", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "RAM_USAGE", IndependenceDomain: "RAM", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "DRAW_CALL_COUNT", IndependenceDomain: "DRAW_CALL", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "SHADER_COMPILE_DURATION", IndependenceDomain: "SHADER_COMPILE", Required: true, Observed: false, RuntimeObservationAuthorized: false},
	}
}

func planSeal(plan Plan) (string, error) {
	clone := plan
	clone.PlanSealSHA256 = ""
	raw, err := json.Marshal(clone)
	if err != nil {
		return "", err
	}
	return shaBytes(raw), nil
}

func validateOpaqueID(value string) error {
	if !opaqueIDPattern.MatchString(value) {
		return errors.New("opaque identity is invalid")
	}
	lower := strings.ToLower(value)
	for _, disallowed := range []string{"github", "steam", "bethesda", "users", "serviceprofiles", ":\\", ":/", "\\", "/"} {
		if strings.Contains(lower, disallowed) {
			return errors.New("opaque identity contains identity-bearing or path-like text")
		}
	}
	return nil
}

func validSHA(value string) bool {
	return shaPattern.MatchString(value)
}

func shaBytes(raw []byte) string {
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:])
}

func rejectDuplicateOrCaseFoldEquivalentJSONKeys(raw []byte) error {
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.UseNumber()
	if err := walkJSONValue(decoder); err != nil {
		return err
	}
	return requireJSONEOF(decoder)
}

func walkJSONValue(decoder *json.Decoder) error {
	token, err := decoder.Token()
	if err != nil {
		return err
	}
	delimiter, ok := token.(json.Delim)
	if !ok {
		return nil
	}
	switch delimiter {
	case '{':
		seen := map[string]string{}
		for decoder.More() {
			keyToken, err := decoder.Token()
			if err != nil {
				return err
			}
			key, ok := keyToken.(string)
			if !ok {
				return errors.New("JSON object key is not a string")
			}
			folded := strings.ToLower(key)
			if previous, exists := seen[folded]; exists {
				return fmt.Errorf("duplicate or case-fold-equivalent JSON key %q conflicts with %q", key, previous)
			}
			seen[folded] = key
			if err := walkJSONValue(decoder); err != nil {
				return err
			}
		}
		end, err := decoder.Token()
		if err != nil || end != json.Delim('}') {
			return errors.New("unterminated JSON object")
		}
	case '[':
		for decoder.More() {
			if err := walkJSONValue(decoder); err != nil {
				return err
			}
		}
		end, err := decoder.Token()
		if err != nil || end != json.Delim(']') {
			return errors.New("unterminated JSON array")
		}
	default:
		return errors.New("unexpected JSON delimiter")
	}
	return nil
}

func requireJSONEOF(decoder *json.Decoder) error {
	var extra any
	err := decoder.Decode(&extra)
	if errors.Is(err, io.EOF) {
		return nil
	}
	if err == nil {
		return errors.New("unexpected trailing JSON value")
	}
	return err
}
