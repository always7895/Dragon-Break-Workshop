package gamecanarysupervisor

import (
	"bytes"
	"encoding/json"
	"testing"
)

func TestEvent179HardeningV2BuildsFailClosedContextBoundPlan(t *testing.T) {
	base := fixturePlan(t)
	baseRaw := []byte("accepted-event179-base-plan-bytes")
	plan, err := buildHardenedPlanFromBase(base, shaBytes(baseRaw), fixtureHardeningSpec())
	if err != nil {
		t.Fatalf("buildHardenedPlanFromBase: %v", err)
	}
	if err := ValidateHardenedPlan(plan); err != nil {
		t.Fatalf("ValidateHardenedPlan: %v", err)
	}
	if plan.RuntimeEvidenceStatus != RuntimeEvidenceUnknown || plan.ContextEvidenceStatus != HardeningContextUnknown {
		t.Fatal("hardening plan must remain runtime/context unknown")
	}
	if plan.RuntimeExecutionAuthorized || plan.GameOrMO2ExecutionAuthorized || plan.UIOrActionInputAuthorized ||
		plan.RuntimeCaptureAuthorized || plan.SaveOrCosaveWriteAuthorized || plan.ProcessTerminationAuthorized ||
		plan.FilesystemMutationAuthorized || plan.CloudInteractionAuthorized {
		t.Fatal("hardening plan unexpectedly grants runtime or mutation authority")
	}
	if !plan.RuntimeIdentity.ExactIdentityRequired || !plan.RuntimeIdentity.DriftFailsClosed {
		t.Fatal("exact runtime identity drift boundary is missing")
	}
	if !plan.DisplayInput.ContextDriftFailsClosed || !plan.DisplayInput.UnexpectedOverlayFailsClosed ||
		!plan.DisplayInput.FocusOwnerRequired || !plan.DisplayInput.UACOrProtectedDesktopAbort {
		t.Fatal("display/input fail-closed boundary is incomplete")
	}
	if !plan.Capture.RedactionBeforeDurableRetain || !plan.Capture.RawCaptureEphemeralOnly ||
		plan.Capture.RawCaptureRetentionAuthorized || !plan.Capture.MetadataSidecarPrivacyScan {
		t.Fatal("capture privacy hardening is incomplete")
	}
	if !plan.SaveIsolation.ExclusiveCreateRequired || plan.SaveIsolation.ExistingSaveReuseAllowed ||
		!plan.SaveIsolation.PostLoadScriptStabilization || !plan.SaveIsolation.CloudAbsenceSignalRequired {
		t.Fatal("save isolation hardening is incomplete")
	}
	for _, signal := range plan.RequiredAdditionalPassSignals {
		if signal.Observed {
			t.Fatalf("synthetic hardening may not claim observed signal %s", signal.Name)
		}
	}
}

func TestEvent179HardeningV2RejectsRuntimeIdentityDisplayCaptureAndSaveWeakening(t *testing.T) {
	plan := fixtureHardeningPlan(t)
	cases := map[string]func(*HardeningPlan){
		"runtime drift":  func(p *HardeningPlan) { p.RuntimeIdentity.DriftFailsClosed = false },
		"runtime hash":   func(p *HardeningPlan) { p.RuntimeIdentity.ModlistManifestSHA256 = "bad" },
		"IME":            func(p *HardeningPlan) { p.DisplayInput.IMEState = "ENABLED" },
		"overlay":        func(p *HardeningPlan) { p.DisplayInput.UnexpectedOverlayFailsClosed = false },
		"protected desk": func(p *HardeningPlan) { p.DisplayInput.UACOrProtectedDesktopAbort = false },
		"raw retention":  func(p *HardeningPlan) { p.Capture.RawCaptureRetentionAuthorized = true },
		"redaction":      func(p *HardeningPlan) { p.Capture.RedactionBeforeDurableRetain = false },
		"exclusive save": func(p *HardeningPlan) { p.SaveIsolation.ExclusiveCreateRequired = false },
		"existing save":  func(p *HardeningPlan) { p.SaveIsolation.ExistingSaveReuseAllowed = true },
		"serialization":  func(p *HardeningPlan) { p.SaveIsolation.SerializationErrorZeroRequired = false },
		"runtime input":  func(p *HardeningPlan) { p.UIOrActionInputAuthorized = true },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			mut := plan
			mutate(&mut)
			if err := ValidateHardenedPlan(mut); err == nil {
				t.Fatal("weakened hardening plan should fail")
			}
		})
	}
}

func TestEvent179HardeningV2RejectsSignalSubstitutionAndObservedSyntheticPass(t *testing.T) {
	plan := fixtureHardeningPlan(t)

	mut := plan
	mut.RequiredAdditionalPassSignals = append([]HardeningSignal(nil), plan.RequiredAdditionalPassSignals...)
	mut.RequiredAdditionalPassSignals[0].Observed = true
	if err := ValidateHardenedPlan(mut); err == nil {
		t.Fatal("synthetic observed signal should fail")
	}

	mut = plan
	mut.RequiredAdditionalPassSignals = append([]HardeningSignal(nil), plan.RequiredAdditionalPassSignals...)
	mut.RequiredAdditionalPassSignals[0].Name = "NO_CRASH_ONLY"
	if err := ValidateHardenedPlan(mut); err == nil {
		t.Fatal("qualification signal taxonomy drift should fail")
	}
}

func TestEvent179HardeningV2BasePlanSubstitutionFailsEvenWithRecomputedSeal(t *testing.T) {
	base := fixturePlan(t)
	baseRaw := []byte("accepted-event179-base-plan-bytes")
	plan, err := buildHardenedPlanFromBase(base, shaBytes(baseRaw), fixtureHardeningSpec())
	if err != nil {
		t.Fatal(err)
	}
	plan.BasePlanSHA256 = hexFixture("b")
	seal, err := hardeningSeal(plan)
	if err != nil {
		t.Fatal(err)
	}
	plan.HardeningSealSHA256 = seal
	if err := ValidateHardenedPlan(plan); err != nil {
		t.Fatalf("standalone self-consistency unexpectedly failed: %v", err)
	}
	if err := ValidateHardenedPlanAgainstBase(base, baseRaw, plan); err == nil {
		t.Fatal("recomputed seal must not make substituted base-plan identity admissible")
	}
}

func TestEvent179HardeningV2CanonicalDecodeRejectsUnknownCaseFoldAndWhitespace(t *testing.T) {
	plan := fixtureHardeningPlan(t)
	raw, err := json.Marshal(plan)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := DecodeHardenedPlan(raw); err != nil {
		t.Fatalf("DecodeHardenedPlan: %v", err)
	}

	unknown := append([]byte(nil), raw[:len(raw)-1]...)
	unknown = append(unknown, []byte(`,"unexpected":false}`)...)
	if _, err := DecodeHardenedPlan(unknown); err == nil {
		t.Fatal("unknown field should fail")
	}

	duplicate := bytes.Replace(raw, []byte(`{"SchemaVersion":`), []byte(`{"schemaversion":"duplicate","SchemaVersion":`), 1)
	if _, err := DecodeHardenedPlan(duplicate); err == nil {
		t.Fatal("case-fold-equivalent duplicate should fail")
	}

	if _, err := DecodeHardenedPlan(append([]byte(" "), raw...)); err == nil {
		t.Fatal("noncanonical whitespace should fail")
	}
	if _, err := DecodeHardenedPlan(make([]byte, MaxHardeningPlanBytes+1)); err == nil {
		t.Fatal("oversized hardening document should fail before parsing")
	}
}

func TestEvent179HardeningV2ExternalAdmissionFailsClosedOnUnadmittedBaseInputs(t *testing.T) {
	if _, err := BuildHardenedPlan([]byte(`{}`), []byte(`{}`), []byte(`{}`), []byte(`{}`), fixtureHardeningSpec()); err == nil {
		t.Fatal("unadmitted Phase C/D/E inputs should fail")
	}
}

func fixtureHardeningPlan(t *testing.T) HardeningPlan {
	t.Helper()
	baseRaw := []byte("accepted-event179-base-plan-bytes")
	plan, err := buildHardenedPlanFromBase(fixturePlan(t), shaBytes(baseRaw), fixtureHardeningSpec())
	if err != nil {
		t.Fatalf("build hardened fixture: %v", err)
	}
	return plan
}

func fixtureHardeningSpec() HardeningSpec {
	return HardeningSpec{
		GameRuntimeSHA256:                hexFixture("1"),
		GameExecutableSHA256:             hexFixture("2"),
		GameDataManifestSHA256:           hexFixture("3"),
		SKSELoaderSHA256:                 hexFixture("4"),
		SKSERuntimeSHA256:                hexFixture("5"),
		ModlistManifestSHA256:            hexFixture("6"),
		LoadOrderManifestSHA256:          hexFixture("7"),
		ConfigManifestSHA256:             hexFixture("8"),
		VisualStackManifestSHA256:        hexFixture("9"),
		GeneratorOutputManifestSHA256:    hexFixture("a"),
		BehaviorGraphManifestSHA256:      hexFixture("b"),
		MonitorTopologySHA256:            hexFixture("c"),
		PrimaryDisplaySHA256:             hexFixture("d"),
		ResolutionWidth:                  2560,
		ResolutionHeight:                 1440,
		RefreshMilliHz:                   165000,
		DPIScalePermille:                 1000,
		UIScalePermille:                  1000,
		HDRMode:                          "SDR",
		WindowMode:                       HardeningWindowed,
		WindowPlacementSHA256:            hexFixture("e"),
		KeyboardLayoutSHA256:             hexFixture("f"),
		IMEState:                         HardeningIMEState,
		ControllerState:                  HardeningControllerNone,
		ControllerMappingSHA256:          hexFixture("1"),
		OverlaySetSHA256:                 hexFixture("2"),
		AccessibilityOverlaySetSHA256:    hexFixture("3"),
		FocusOwnerSHA256:                 hexFixture("4"),
		CaptureImplementationSHA256:      hexFixture("5"),
		NamespaceOwnershipManifestSHA256: hexFixture("6"),
		SKSECosaveSchemaSHA256:           hexFixture("7"),
	}
}
