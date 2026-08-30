package actionanimationscenariorunner

import (
	"bytes"
	"encoding/json"
	"strings"
	"testing"
)

func TestBuildPlanFromPhaseEBindingProducesCompleteFailClosedScenarioMatrix(t *testing.T) {
	plan, err := buildPlanFromPhaseE(fixturePhaseEAdmission(), fixtureSpec())
	if err != nil {
		t.Fatalf("buildPlanFromPhaseE: %v", err)
	}
	if err := ValidatePlan(plan); err != nil {
		t.Fatalf("ValidatePlan: %v", err)
	}
	if len(plan.Scenarios) != 8 || !plan.AllRequiredScenarioCategoriesPresent || !plan.MultipleIndependentSignalsRequired || !plan.AbortOnFirstFailure {
		t.Fatalf("scenario coverage or fail-closed policy is incomplete: %+v", plan)
	}
	if plan.RuntimeEvidenceStatus != RuntimeEvidenceUnknown || plan.Disposition != ExternalAuthorizationRequired || plan.PhaseFModelScope != ModelScopeSyntheticIsolated {
		t.Fatal("Phase F plan promoted synthetic evidence into runtime evidence")
	}
	if plan.RuntimeExecutionAuthorized || plan.GameOrMO2ExecutionAuthorized || plan.SKSELaunchAuthorized || plan.RuntimeInputAuthorized || plan.RuntimeCaptureAuthorized || plan.SaveOrCosaveWriteAuthorized || plan.ProcessTerminationAuthorized || plan.FilesystemMutationAuthorized || plan.CloudInteractionAuthorized {
		t.Fatal("Phase F model widened runtime or mutation authority")
	}
	for index, scenario := range plan.Scenarios {
		if scenario.Category != canonicalCategories()[index] || scenario.RuntimeExecutionAuthorized || scenario.RuntimeInputAuthorized || scenario.RuntimeCaptureAuthorized {
			t.Fatalf("scenario %d order or authority drifted: %+v", index, scenario)
		}
	}
	for _, detector := range plan.FailureDetectors {
		if !detector.Required || detector.Observed || detector.RuntimeObservationAuthorized {
			t.Fatalf("failure detector promoted runtime evidence: %+v", detector)
		}
	}
	for _, signal := range plan.RequiredPassSignals {
		if !signal.Required || signal.Observed || signal.RuntimeObservationAuthorized {
			t.Fatalf("pass signal promoted runtime evidence: %+v", signal)
		}
	}
}

func TestPlanRejectsMissingDuplicateAndOutOfOrderScenarioCoverage(t *testing.T) {
	plan := fixturePlan(t)

	mut := plan
	mut.Scenarios = append([]Scenario(nil), plan.Scenarios[:len(plan.Scenarios)-1]...)
	mut.TotalScenarioBudgetMS -= plan.Scenarios[len(plan.Scenarios)-1].MaxDurationMS
	mut.PlanSealSHA256 = sealFixture(t, mut)
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("missing required scenario category was accepted")
	}

	spec := fixtureSpec()
	spec.Scenarios[1].Category = spec.Scenarios[0].Category
	if _, err := buildPlanFromPhaseE(fixturePhaseEAdmission(), spec); err == nil {
		t.Fatal("duplicate scenario category was accepted")
	}

	mut = plan
	mut.Scenarios = append([]Scenario(nil), plan.Scenarios...)
	mut.Scenarios[0], mut.Scenarios[1] = mut.Scenarios[1], mut.Scenarios[0]
	mut.PlanSealSHA256 = sealFixture(t, mut)
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("noncanonical scenario order was accepted")
	}
}

func TestPlanRejectsScenarioBudgetStepAndEventTampering(t *testing.T) {
	plan := fixturePlan(t)

	mut := plan
	mut.Scenarios = cloneScenarios(plan.Scenarios)
	mut.Scenarios[0].Steps[0].Sequence = 2
	mut.PlanSealSHA256 = sealFixture(t, mut)
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("step sequence tampering was accepted")
	}

	mut = plan
	mut.Scenarios = cloneScenarios(plan.Scenarios)
	mut.Scenarios[0].Steps[0].TimeoutMS = 20_000
	mut.PlanSealSHA256 = sealFixture(t, mut)
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("unbounded scenario step timeout was accepted")
	}

	mut = plan
	mut.Scenarios = cloneScenarios(plan.Scenarios)
	mut.Scenarios[0].ExpectedAnimationEvents = append(mut.Scenarios[0].ExpectedAnimationEvents, mut.Scenarios[0].ExpectedAnimationEvents[0])
	mut.PlanSealSHA256 = sealFixture(t, mut)
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("duplicate expected animation event was accepted")
	}

	mut = plan
	mut.TotalScenarioBudgetMS++
	mut.PlanSealSHA256 = sealFixture(t, mut)
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("scenario budget drift was accepted")
	}
}

func TestPlanRejectsToolchainEvidenceSubstitutionAndAuthorityWidening(t *testing.T) {
	admission := fixturePhaseEAdmission()
	spec := fixtureSpec()

	spec.BehaviorOutputManifestSHA256 = strings.Repeat("z", 64)
	if _, err := buildPlanFromPhaseE(admission, spec); err == nil {
		t.Fatal("invalid behavior-output identity was accepted")
	}

	spec = fixtureSpec()
	spec.CameraContextID = spec.InputContextID
	if _, err := buildPlanFromPhaseE(admission, spec); err == nil {
		t.Fatal("camera/input context substitution was accepted")
	}

	plan := fixturePlan(t)
	mut := plan
	mut.RuntimeInputAuthorized = true
	mut.PlanSealSHA256 = sealFixture(t, mut)
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("runtime input authority widening was accepted")
	}

	admission = fixturePhaseEAdmission()
	admission.Binding.RuntimeEvidenceStatus = "AUTOMATED_RUNTIME_PASS"
	if _, err := buildPlanFromPhaseE(admission, fixtureSpec()); err == nil {
		t.Fatal("Phase E runtime-evidence promotion was accepted")
	}
}

func TestPlanRequiresCanonicalFailureDetectorsAndIndependentPassSignals(t *testing.T) {
	plan := fixturePlan(t)

	mut := plan
	mut.FailureDetectors = append([]Detector(nil), plan.FailureDetectors...)
	mut.FailureDetectors[0].Observed = true
	mut.PlanSealSHA256 = sealFixture(t, mut)
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("synthetic T-pose detector observation was accepted")
	}

	mut = plan
	mut.FailureDetectors = append([]Detector(nil), plan.FailureDetectors...)
	mut.FailureDetectors[6].Threshold = 0
	mut.PlanSealSHA256 = sealFixture(t, mut)
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("Papyrus-fault threshold tampering was accepted")
	}

	mut = plan
	mut.RequiredPassSignals = append([]SignalRequirement(nil), plan.RequiredPassSignals...)
	mut.RequiredPassSignals[1].IndependenceDomain = mut.RequiredPassSignals[0].IndependenceDomain
	mut.PlanSealSHA256 = sealFixture(t, mut)
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("non-independent pass-signal domains were accepted")
	}
}

func TestPlanCanonicalDecodeRejectsUnknownDuplicateCaseFoldWhitespaceAndOversize(t *testing.T) {
	plan := fixturePlan(t)
	raw, err := json.Marshal(plan)
	if err != nil {
		t.Fatal(err)
	}
	decoded, err := DecodePlan(raw)
	if err != nil {
		t.Fatalf("DecodePlan canonical input: %v", err)
	}
	if decoded.PlanSealSHA256 != plan.PlanSealSHA256 {
		t.Fatal("decoded plan seal drifted")
	}

	unknown := append([]byte(nil), raw[:len(raw)-1]...)
	unknown = append(unknown, []byte(`,"unexpected":false}`)...)
	if _, err := DecodePlan(unknown); err == nil {
		t.Fatal("unknown field was accepted")
	}

	duplicate := bytes.Replace(raw, []byte(`{"schema_version":`), []byte(`{"Schema_Version":"duplicate","schema_version":`), 1)
	if _, err := DecodePlan(duplicate); err == nil {
		t.Fatal("case-fold-equivalent duplicate key was accepted")
	}

	noncanonical := append([]byte(" "), raw...)
	if _, err := DecodePlan(noncanonical); err == nil {
		t.Fatal("noncanonical whitespace was accepted")
	}

	oversize := make([]byte, MaxRawPlanBytes+1)
	if _, err := DecodePlan(oversize); err == nil {
		t.Fatal("oversized plan document was accepted")
	}
}

func TestBuildPlanRejectsInvalidPhaseEBytes(t *testing.T) {
	if _, err := BuildPlan([]byte(`{}`), fixtureSpec()); err == nil {
		t.Fatal("unadmitted Phase E bytes were accepted")
	}
}

func fixturePlan(t *testing.T) Plan {
	t.Helper()
	plan, err := buildPlanFromPhaseE(fixturePhaseEAdmission(), fixtureSpec())
	if err != nil {
		t.Fatalf("build fixture plan: %v", err)
	}
	return plan
}

func fixturePhaseEAdmission() phaseEAdmission {
	return phaseEAdmission{Binding: PhaseEBinding{
		PlanDocumentSHA256:             hexFixture("1"),
		PlanSealSHA256:                 hexFixture("2"),
		TransactionID:                  "txn_phasef_00000001",
		ProcessTreeID:                  "process_tree_000001",
		DisposableProfileNamespaceID:   "disp_namespace_a001",
		DisposableSaveNamespaceID:      "disp_namespace_b001",
		WindowContextID:                "window_context_0001",
		DisplayContextID:               "display_context_001",
		InputContextID:                 "input_context_00001",
		ProtectedProfileManifestSHA256: hexFixture("3"),
		ProtectedSaveManifestSHA256:    hexFixture("4"),
		RollbackPlanSHA256:             hexFixture("5"),
		ReplayKeySHA256:                hexFixture("6"),
		RuntimeEvidenceStatus:          RuntimeEvidenceUnknown,
		DisposableIsolationRequired:    true,
		ExclusiveOwnershipRequired:     true,
		ProtectedStateNoDriftRequired:  true,
	}}
}

func fixtureSpec() Spec {
	categories := canonicalCategories()
	scenarios := make([]ScenarioSpec, 0, len(categories))
	for index, category := range categories {
		steps := make([]StepSpec, 0, len(canonicalActions()[category]))
		for actionIndex, action := range canonicalActions()[category] {
			steps = append(steps, StepSpec{
				Action:             action,
				ExpectedGraphState: "GRAPH_STATE_" + category + "_" + string(rune('A'+actionIndex)),
				TimeoutMS:          500,
			})
		}
		scenarios = append(scenarios, ScenarioSpec{
			ScenarioID:           "scenario_" + strings.ToLower(category) + "_0001",
			Category:             category,
			SubjectID:            "actor_subject_000001",
			InputProfileID:       "input_map_context_001",
			Steps:                steps,
			ExpectedEvents:       []string{"EVENT_" + category + "_COMPLETE"},
			MaxDurationMS:        10_000 + index*500,
			GraphSettleTimeoutMS: 1_000,
		})
	}
	return Spec{
		ScenarioSetID:                  "scenario_set_phasef_01",
		BehaviorEngineID:               "behavior_engine_0001",
		BehaviorEngineVersionID:        "behavior_version_001",
		BehaviorOutputManifestSHA256:   hexFixture("7"),
		AnimationPackageManifestSHA256: hexFixture("8"),
		SkeletonManifestSHA256:         hexFixture("9"),
		AnimationGraphManifestSHA256:   hexFixture("a"),
		CameraContextID:                "camera_context_00001",
		InputContextID:                 "input_context_model1",
		PapyrusLogContractSHA256:       hexFixture("b"),
		CrashLogContractSHA256:         hexFixture("c"),
		Scenarios:                      scenarios,
	}
}

func cloneScenarios(input []Scenario) []Scenario {
	output := append([]Scenario(nil), input...)
	for index := range output {
		output[index].Steps = append([]ActionStep(nil), input[index].Steps...)
		output[index].ExpectedAnimationEvents = append([]string(nil), input[index].ExpectedAnimationEvents...)
	}
	return output
}

func sealFixture(t *testing.T, plan Plan) string {
	t.Helper()
	seal, err := planSeal(plan)
	if err != nil {
		t.Fatal(err)
	}
	return seal
}

func hexFixture(seed string) string {
	return strings.Repeat(seed, 64)
}
