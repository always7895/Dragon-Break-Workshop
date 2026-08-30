package visuallightingqaharness

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"strings"
	"testing"
)

func h(label string) string {
	sum := sha256.Sum256([]byte(label))
	return hex.EncodeToString(sum[:])
}

func id(label string) string {
	return label + "-identity-000001"
}

func validSpec() Spec {
	roles := canonicalRoles()
	components := make([]ComponentSpec, 0, len(roles))
	for _, role := range roles {
		components = append(components, ComponentSpec{
			Role: role, ComponentID: id(strings.ToLower(role)), VersionID: id(strings.ToLower(role) + "-version"),
			ConfigSHA256: h(role + "-config"), AssetManifestSHA256: h(role + "-assets"),
		})
	}
	scenes := []SceneSpec{
		{SceneID: id("scene-interior"), Class: SceneInteriorStatic, CellID: id("cell-interior"), WeatherID: id("weather-interior"), TimeMinute: 720, CameraFixtureID: id("camera-interior"), PlayerFixtureID: id("actor-main-interior"), NPCFixtureID: id("actor-peer-interior"), RNGSeed: 101, ParticleSeed: 201, WarmupSamples: 3, SteadySamples: 8, TolerancePPM: 5000, ConfidencePPM: 990000, BaselineSHA256: h("baseline-interior")},
		{SceneID: id("scene-day"), Class: SceneExteriorDay, CellID: id("cell-day"), WeatherID: id("weather-day"), TimeMinute: 780, CameraFixtureID: id("camera-day"), PlayerFixtureID: id("actor-main-day"), NPCFixtureID: id("actor-peer-day"), RNGSeed: 102, ParticleSeed: 202, WarmupSamples: 4, SteadySamples: 10, TolerancePPM: 8000, ConfidencePPM: 985000, BaselineSHA256: h("baseline-day")},
		{SceneID: id("scene-night"), Class: SceneExteriorNight, CellID: id("cell-night"), WeatherID: id("weather-night"), TimeMinute: 60, CameraFixtureID: id("camera-night"), PlayerFixtureID: id("actor-main-night"), NPCFixtureID: id("actor-peer-night"), RNGSeed: 103, ParticleSeed: 203, WarmupSamples: 4, SteadySamples: 10, TolerancePPM: 9000, ConfidencePPM: 985000, BaselineSHA256: h("baseline-night")},
		{SceneID: id("scene-weather"), Class: SceneWeatherStress, CellID: id("cell-weather"), WeatherID: id("weather-stress"), TimeMinute: 900, CameraFixtureID: id("camera-weather"), PlayerFixtureID: id("actor-main-weather"), NPCFixtureID: id("actor-peer-weather"), RNGSeed: 104, ParticleSeed: 204, WarmupSamples: 6, SteadySamples: 12, TolerancePPM: 12000, ConfidencePPM: 980000, BaselineSHA256: h("baseline-weather")},
	}
	profiles := []ProfileSpec{
		{Class: ProfileStability, TierID: id("tier-stability"), Budget: BudgetSpec{MaxP95FrameTimeUS: 25000, MinFPSMilli: 40000, MaxVRAMMiB: 24576, MaxRAMMiB: 49152, MaxDrawCalls: 250000, MaxShaderCompileMS: 120000}},
		{Class: ProfileBalanced, TierID: id("tier-balanced"), Budget: BudgetSpec{MaxP95FrameTimeUS: 20000, MinFPSMilli: 50000, MaxVRAMMiB: 28672, MaxRAMMiB: 57344, MaxDrawCalls: 300000, MaxShaderCompileMS: 150000}},
		{Class: ProfileQuality, TierID: id("tier-quality"), Budget: BudgetSpec{MaxP95FrameTimeUS: 33333, MinFPSMilli: 30000, MaxVRAMMiB: 31744, MaxRAMMiB: 65536, MaxDrawCalls: 400000, MaxShaderCompileMS: 180000}},
		{Class: ProfilePerformance, TierID: id("tier-performance"), Budget: BudgetSpec{MaxP95FrameTimeUS: 16667, MinFPSMilli: 60000, MaxVRAMMiB: 24576, MaxRAMMiB: 49152, MaxDrawCalls: 220000, MaxShaderCompileMS: 90000}},
	}
	compatibility := []CompatibilityEdgeSpec{
		{LeftRole: RolePostprocess, RightRole: RoleShader, Disposition: "REVIEW_REQUIRED"},
		{LeftRole: RoleDriverOverride, RightRole: RoleFrameGeneration, Disposition: "REVIEW_REQUIRED"},
		{LeftRole: RolePostprocess, RightRole: RoleFrameGeneration, Disposition: "MUTUALLY_EXCLUSIVE"},
		{LeftRole: RoleColorProfile, RightRole: RolePostprocess, Disposition: "REVIEW_REQUIRED"},
	}
	return Spec{
		HarnessID:            id("visual-lighting-harness"),
		PhaseFPlanSHA256:     h("phase-f-plan"),
		PhaseFPlanSealSHA256: h("phase-f-seal"),
		Components:           components,
		Display:              DisplaySpec{MonitorID: id("display-primary"), Width: 3840, Height: 2160, RefreshMilliHz: 144000, HDRMode: "HDR", DPIMilli: 1000, UIScaleMilli: 1000, WindowMode: "BORDERLESS", MultiMonitorTopologySHA256: h("display-topology")},
		Scenes:               scenes,
		Profiles:             profiles,
		Compatibility:        compatibility,
	}
}

func mustPlan(t *testing.T) Plan {
	t.Helper()
	plan, err := BuildPlan(validSpec())
	if err != nil {
		t.Fatal(err)
	}
	return plan
}

func TestBuildPlanProducesCompleteFailClosedVisualLightingMatrix(t *testing.T) {
	plan := mustPlan(t)
	if len(plan.Components) != len(canonicalRoles()) || len(plan.Scenes) != len(canonicalSceneClasses()) || len(plan.Profiles) != len(canonicalProfileClasses()) {
		t.Fatal("complete render-stack, reference-scene, or profile coverage missing")
	}
	for _, scene := range plan.Scenes {
		if !scene.WarmupExcludedFromSteadyState || scene.RuntimeCaptureAuthorized {
			t.Fatal("shader warmup separation or capture boundary drifted")
		}
	}
	if plan.AutomaticAestheticPassAllowed || !plan.AmbiguousVisualQualityRequiresReview || !plan.MultipleIndependentRuntimeSignalsRequired || !plan.UnknownContextOrLowConfidenceFailsClosed {
		t.Fatal("aesthetic or confidence fail-closed policy drifted")
	}
	if plan.OperationalCapacityConsumptionAuthorized || plan.GameOrMO2AccessAuthorized || plan.RuntimeExecutionAuthorized || plan.GameOrMO2ExecutionAuthorized || plan.SKSELaunchAuthorized || plan.RuntimeInputAuthorized || plan.RuntimeCaptureAuthorized ||
		plan.ConfigOrDriverWriteAuthorized || plan.ShaderOrPostprocessInjectionAuthorized || plan.SaveOrCosaveWriteAuthorized ||
		plan.FilesystemMutationAuthorized || plan.ProcessTerminationAuthorized || plan.ShaderOrCacheCleanupAuthorized || plan.CloudInteractionAuthorized {
		t.Fatal("capacity, access, runtime, or mutation authority unexpectedly granted")
	}
	raw, err := EncodePlan(plan)
	if err != nil {
		t.Fatal(err)
	}
	decoded, err := DecodePlan(raw)
	if err != nil {
		t.Fatal(err)
	}
	if decoded.PlanSealSHA256 != plan.PlanSealSHA256 {
		t.Fatal("deterministic plan seal drifted")
	}
}

func TestPlanRejectsComponentSceneAndProfileCoverageDrift(t *testing.T) {
	spec := validSpec()
	spec.Components = spec.Components[:len(spec.Components)-1]
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("missing render-stack role accepted")
	}
	spec = validSpec()
	spec.Scenes[1].Class = spec.Scenes[0].Class
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("duplicated reference-scene class accepted")
	}
	spec = validSpec()
	spec.Profiles[2].Class = spec.Profiles[1].Class
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("duplicated QA profile class accepted")
	}
}

func TestPlanRejectsBudgetToleranceConfidenceAndWarmupTampering(t *testing.T) {
	spec := validSpec()
	spec.Scenes[0].WarmupSamples = 1
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("insufficient shader warmup accepted")
	}
	spec = validSpec()
	spec.Scenes[0].ConfidencePPM = 900000
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("low-confidence scene policy accepted")
	}
	spec = validSpec()
	spec.Scenes[0].TolerancePPM = 150000
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("over-broad visual tolerance accepted")
	}
	spec = validSpec()
	spec.Profiles[0].Budget.MaxP95FrameTimeUS = 0
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("unbounded/invalid performance budget accepted")
	}
	plan := mustPlan(t)
	plan.Scenes[0].WarmupExcludedFromSteadyState = false
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("warmup and steady-state measurement merge accepted")
	}
}

func TestPlanRejectsCompatibilityAndAestheticAuthorityWidening(t *testing.T) {
	spec := validSpec()
	for i := range spec.Compatibility {
		spec.Compatibility[i].Disposition = "REVIEW_REQUIRED"
	}
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("compatibility graph without mutual exclusion accepted")
	}
	spec = validSpec()
	spec.Compatibility[1] = spec.Compatibility[0]
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("duplicate compatibility edge accepted")
	}
	plan := mustPlan(t)
	plan.AutomaticAestheticPassAllowed = true
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("automatic aesthetic PASS accepted")
	}
	plan = mustPlan(t)
	plan.ConfigOrDriverWriteAuthorized = true
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("config/driver write authority accepted")
	}
	plan = mustPlan(t)
	plan.ShaderOrPostprocessInjectionAuthorized = true
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("shader/postprocess injection authority accepted")
	}
	plan = mustPlan(t)
	plan.RuntimeCaptureAuthorized = true
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("runtime capture authority accepted")
	}
	plan = mustPlan(t)
	plan.OperationalCapacityConsumptionAuthorized = true
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("operational capacity consumption authority accepted")
	}
	plan = mustPlan(t)
	plan.GameOrMO2AccessAuthorized = true
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("Game/MO2 access authority accepted")
	}
}

func TestPlanRequiresCanonicalAnomalyAndIndependentSignalPolicy(t *testing.T) {
	plan := mustPlan(t)
	plan.FailureDetectors[0].Observed = true
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("synthetic model claimed observed visual anomaly evidence")
	}
	plan = mustPlan(t)
	plan.RequiredPassSignals[0].Observed = true
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("synthetic model claimed observed runtime pass signal")
	}
	plan = mustPlan(t)
	plan.RequiredPassSignals = plan.RequiredPassSignals[:1]
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("single-signal automatic qualification accepted")
	}
}

func TestPlanCanonicalDecodeRejectsUnknownDuplicateCaseFoldWhitespaceAndOversize(t *testing.T) {
	plan := mustPlan(t)
	raw, err := json.Marshal(plan)
	if err != nil {
		t.Fatal(err)
	}
	var object map[string]any
	if err := json.Unmarshal(raw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected_field"] = true
	unknown, _ := json.Marshal(object)
	if _, err := DecodePlan(unknown); err == nil {
		t.Fatal("unknown JSON field accepted")
	}

	prefix := []byte(`{"schema_version":"` + SchemaVersion + `","Schema_Version":"` + SchemaVersion + `"`)
	if _, err := DecodePlan(append(prefix, []byte(`}`)...)); err == nil {
		t.Fatal("case-fold-equivalent duplicate JSON key accepted")
	}

	whitespace := append([]byte(" "), raw...)
	if _, err := DecodePlan(whitespace); err == nil {
		t.Fatal("noncanonical whitespace accepted")
	}

	oversize := bytes.Repeat([]byte("x"), MaxRawPlanBytes+1)
	if _, err := DecodePlan(oversize); err == nil {
		t.Fatal("oversize plan accepted")
	}
}

func TestBuildPlanRejectsInvalidBindings(t *testing.T) {
	spec := validSpec()
	spec.PhaseFPlanSHA256 = "not-a-sha"
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("invalid Phase F plan binding accepted")
	}
	spec = validSpec()
	spec.Display.MonitorID = `C:\Users\example\display`
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("path-like display identity accepted")
	}
	spec = validSpec()
	spec.Components[0].ConfigSHA256 = spec.Components[0].AssetManifestSHA256
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("component config/asset identity collision accepted")
	}
}
