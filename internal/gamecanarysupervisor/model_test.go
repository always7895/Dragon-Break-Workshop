package gamecanarysupervisor

import (
	"bytes"
	"encoding/json"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/mcmconfigadapter"
)

func TestBuildPlanFromDecisionProducesFailClosedSupervisorModel(t *testing.T) {
	plan := fixturePlan(t)
	if err := ValidatePlan(plan); err != nil {
		t.Fatalf("ValidatePlan: %v", err)
	}
	if plan.Disposition != ExternalAuthorizationNeeded || plan.RuntimeEvidenceStatus != RuntimeEvidenceUnknown {
		t.Fatal("model must remain externally authorized and runtime-unknown")
	}
	if plan.RuntimeExecutionAuthorized || plan.GameOrMO2ExecutionAuthorized || plan.UIInputAuthorized || plan.SaveOrCosaveWriteAuthorized || plan.ProcessTerminationAuthorized || plan.FilesystemMutationAuthorized || plan.CloudInteractionAuthorized {
		t.Fatal("model unexpectedly grants runtime or mutation authority")
	}
	if !plan.Isolation.Disposable || plan.Isolation.ExistingProtectedStateReuseAllowed {
		t.Fatal("disposable isolation boundary drifted")
	}
	if !plan.Ownership.ExclusiveTransactionOwnership || !plan.Ownership.ExclusiveProcessTreeOwnership {
		t.Fatal("exclusive ownership boundary drifted")
	}
	if plan.Capture.RuntimeCaptureAuthorized || !plan.Capture.PrivacyRedactionRequired || plan.Capture.LocalAbsolutePathPersistence || plan.Capture.CredentialMaterialPersistence {
		t.Fatal("capture planning boundary drifted")
	}
	if !plan.ProtectedState.NoDriftRequired || plan.ProtectedState.RealSaveAccessAuthorized || plan.ProtectedState.FormalProfileWriteAuthorized {
		t.Fatal("protected state boundary drifted")
	}
	if !plan.CloudSave.DetectionRequired || plan.CloudSave.OnDetected != CloudSaveAbortDisposition || plan.CloudSave.InteractionAuthorized {
		t.Fatal("cloud-save fail-closed boundary drifted")
	}
	if !plan.Shutdown.CurrentTransactionOnly || plan.Shutdown.ProcessTerminationAuthorized {
		t.Fatal("shutdown authority boundary drifted")
	}
	for _, signal := range plan.RequiredPassSignals {
		if signal.Observed {
			t.Fatalf("synthetic plan must not claim observed runtime signal: %s", signal.Name)
		}
	}
}

func TestPlanFailsClosedOnUnsafeNamespaceOwnershipAndTimingDrift(t *testing.T) {
	plan := fixturePlan(t)

	mut := plan
	mut.Isolation.ExistingProtectedStateReuseAllowed = true
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("protected-state namespace reuse should fail")
	}

	mut = plan
	mut.Ownership.ExclusiveProcessTreeOwnership = false
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("non-exclusive process ownership should fail")
	}

	mut = plan
	mut.Context.InputContextDriftFailsClosed = false
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("input-context drift without fail-closed policy should fail")
	}

	mut = plan
	mut.Retry.TotalBudgetMS++
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("retry budget drift should fail")
	}

	mut = plan
	mut.MCMWait.RuntimeObservationAuthorized = true
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("model-only MCM wait may not claim observation authority")
	}
}

func TestPlanRequiresProtectedDialogCredentialEULACloudAbortAndIndependentSignals(t *testing.T) {
	plan := fixturePlan(t)

	for name, mutate := range map[string]func(*Plan){
		"unexpected dialog": func(p *Plan) { p.Abort.UnexpectedDialog = false },
		"focus loss":        func(p *Plan) { p.Abort.FocusLoss = false },
		"protected dialog":  func(p *Plan) { p.Abort.ProtectedDialog = false },
		"credential":        func(p *Plan) { p.Abort.CredentialPrompt = false },
		"EULA":              func(p *Plan) { p.Abort.EULAPrompt = false },
		"login":             func(p *Plan) { p.Abort.LoginPrompt = false },
		"cloud conflict":    func(p *Plan) { p.Abort.CloudConflict = false },
	} {
		mut := plan
		mutate(&mut)
		if err := ValidatePlan(mut); err == nil {
			t.Fatalf("%s abort requirement should fail closed", name)
		}
	}

	mut := plan
	mut.RequiredPassSignals = append([]SignalRequirement(nil), plan.RequiredPassSignals...)
	mut.RequiredPassSignals[1].IndependenceDomain = mut.RequiredPassSignals[0].IndependenceDomain
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("non-independent pass signals should fail")
	}

	mut = plan
	mut.RequiredPassSignals = append([]SignalRequirement(nil), plan.RequiredPassSignals...)
	mut.RequiredPassSignals[0].Observed = true
	if err := ValidatePlan(mut); err == nil {
		t.Fatal("synthetic model may not claim an observed runtime pass signal")
	}
}

func TestPlanCanonicalDecodeRejectsUnknownDuplicateCaseFoldAndWhitespace(t *testing.T) {
	plan := fixturePlan(t)
	raw, err := json.Marshal(plan)
	if err != nil {
		t.Fatal(err)
	}
	decoded, err := DecodePlan(raw)
	if err != nil {
		t.Fatalf("canonical DecodePlan: %v", err)
	}
	if decoded.PlanSealSHA256 != plan.PlanSealSHA256 {
		t.Fatal("decoded plan seal drifted")
	}

	unknown := append([]byte(nil), raw[:len(raw)-1]...)
	unknown = append(unknown, []byte(`,"unexpected":false}`)...)
	if _, err := DecodePlan(unknown); err == nil {
		t.Fatal("unknown field should fail")
	}

	duplicate := bytes.Replace(raw, []byte(`{"schema_version":`), []byte(`{"Schema_Version":"duplicate","schema_version":`), 1)
	if _, err := DecodePlan(duplicate); err == nil {
		t.Fatal("case-fold-equivalent duplicate key should fail")
	}

	noncanonical := append([]byte(" "), raw...)
	if _, err := DecodePlan(noncanonical); err == nil {
		t.Fatal("noncanonical whitespace should fail")
	}
}

func TestBuildPlanRequiresCanonicalPhaseCAndPhaseDAdmission(t *testing.T) {
	if _, err := BuildPlan([]byte(`{}`), []byte(`{}`), []byte(`{}`), fixtureSpec()); err == nil {
		t.Fatal("unadmitted Phase C/Phase D inputs should fail")
	}
}

func TestValidatePlanRejectsPhaseDEvidenceSubstitutionAndAuthorityWidening(t *testing.T) {
	contractHash := hexFixture("1")
	mutationHash := hexFixture("2")
	decisionHash := hexFixture("3")
	decision := fixtureDecision(contractHash, mutationHash)

	decision.PhaseBRuntimeEvidenceSubstitutionAllowed = true
	if _, err := buildPlanFromDecision(decision, contractHash, mutationHash, decisionHash, fixtureSpec()); err == nil {
		t.Fatal("Phase B evidence substitution should fail")
	}

	decision = fixtureDecision(contractHash, mutationHash)
	decision.RuntimeExecutionAuthorized = true
	if _, err := buildPlanFromDecision(decision, contractHash, mutationHash, decisionHash, fixtureSpec()); err == nil {
		t.Fatal("Phase D runtime authority widening should fail")
	}

	decision = fixtureDecision(contractHash, mutationHash)
	decision.FilesystemMutationAuthorized = true
	if _, err := buildPlanFromDecision(decision, contractHash, mutationHash, decisionHash, fixtureSpec()); err == nil {
		t.Fatal("Phase D filesystem authority widening should fail")
	}
}

func fixturePlan(t *testing.T) Plan {
	t.Helper()
	contractHash := hexFixture("1")
	mutationHash := hexFixture("2")
	decisionHash := hexFixture("3")
	plan, err := buildPlanFromDecision(fixtureDecision(contractHash, mutationHash), contractHash, mutationHash, decisionHash, fixtureSpec())
	if err != nil {
		t.Fatalf("buildPlanFromDecision: %v", err)
	}
	return plan
}

func fixtureDecision(contractHash, mutationHash string) mcmconfigadapter.Decision {
	return mcmconfigadapter.Decision{
		SchemaVersion:                            "modops.event178-mcm-config-adapter-engine-decision.v2",
		PlanningOnly:                             true,
		ModelOnly:                                true,
		PhaseDModelScope:                         mcmconfigadapter.PhaseDModelScopeSyntheticIsolated,
		PhaseBRealLocalCapabilityEvidenceStatus:  mcmconfigadapter.PhaseBRealLocalEvidenceOutstanding,
		PhaseBRuntimeEvidenceSubstitutionAllowed: false,
		RuntimeEvidenceStatus:                    RuntimeEvidenceUnknown,
		RuntimeExecutionAuthorized:               false,
		FilesystemMutationAuthorized:             false,
		RuntimeUIOrWriteAuthorityGranted:         false,
		SeparateRuntimeGateRequired:              true,
		PhaseCContractSHA256:                     contractHash,
		PhaseCMutationPlanSHA256:                 mutationHash,
		Subject: mcmconfigadapter.AdapterSubject{
			SubjectSHA256: hexFixture("4"),
		},
		SelectedAdapter: mcmconfigadapter.AdapterOfflineFiles,
		Disposition:     mcmconfigadapter.DispositionReadyForSeparateRuntimeGate,
	}
}

func fixtureSpec() Spec {
	return Spec{
		TransactionID:                  "txn_canary_00000001",
		ProcessTreeID:                  "proc_tree_00000001",
		DisposableProfileNamespaceID:   "disp_ns_a_00000001",
		DisposableSaveNamespaceID:      "disp_ns_b_00000001",
		WindowContextID:                "window_ctx_00000001",
		DisplayContextID:               "display_ctx_0000001",
		InputContextID:                 "input_ctx_000000001",
		SKSEIdentity:                   "skse_ident_00000001",
		SkyUIIdentity:                  "skyui_ident_0000001",
		MCMMenuIdentity:                "mcm_menu_000000001",
		RegistrationPollIntervalMS:     500,
		RegistrationTimeoutMS:          15000,
		MaxAttempts:                    2,
		PerAttemptTimeoutMS:            30000,
		RetryBackoffMS:                 1000,
		ProtectedProfileManifestSHA256: hexFixture("5"),
		ProtectedSaveManifestSHA256:    hexFixture("6"),
		RollbackPlanSHA256:             hexFixture("7"),
		ReplayKeySHA256:                hexFixture("8"),
	}
}

func hexFixture(seed string) string {
	return strings.Repeat(seed, 64)
}
