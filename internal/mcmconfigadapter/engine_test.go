package mcmconfigadapter

import (
	"encoding/json"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/runtimesettingscontract"
)

func phaseCFixtureForSource(t *testing.T, format, phase string) (runtimesettingscontract.Contract, runtimesettingscontract.MutationPlan) {
	t.Helper()
	sources := []runtimesettingscontract.SourceSpec{{
		SourceID:         "source_config_00000001",
		Format:           format,
		PersistenceScope: runtimesettingscontract.PersistenceProfile,
		ApplicationPhase: phase,
		EffectBoundary:   runtimesettingscontract.EffectConfigOnly,
	}}
	settings := []runtimesettingscontract.SettingSpec{{
		SettingID:        "setting_visual_0000001",
		SourceID:         "source_config_00000001",
		Domain:           runtimesettingscontract.DomainVisual,
		Selector:         "Display.Brightness",
		ValueType:        runtimesettingscontract.TypeBool,
		Order:            0,
		Reversible:       true,
		ReadbackRequired: true,
	}}
	contract, err := runtimesettingscontract.BuildContract(sources, settings)
	if err != nil {
		t.Fatal(err)
	}
	plan, err := runtimesettingscontract.BuildMutationPlan(contract, "plan_event178_0001", []runtimesettingscontract.ProposedSetting{{
		SettingID: "setting_visual_0000001",
		Value:     json.RawMessage("true"),
	}}, []byte("before=true"), []byte("after=false"))
	if err != nil {
		t.Fatal(err)
	}
	return contract, plan
}

func phaseCFixture(t *testing.T) (runtimesettingscontract.Contract, runtimesettingscontract.MutationPlan) {
	t.Helper()
	return phaseCFixtureForSource(t, runtimesettingscontract.FormatINI, runtimesettingscontract.PhaseOfflinePrelaunch)
}

func admitFixture(t *testing.T, contract runtimesettingscontract.Contract, plan runtimesettingscontract.MutationPlan) PhaseCAdmission {
	t.Helper()
	contractRaw, err := json.Marshal(contract)
	if err != nil {
		t.Fatal(err)
	}
	planRaw, err := json.Marshal(plan)
	if err != nil {
		t.Fatal(err)
	}
	admission, err := AdmitPhaseC(contractRaw, planRaw)
	if err != nil {
		t.Fatal(err)
	}
	return admission
}

func identityFixture(suffix string) IdentityPreconditions {
	return IdentityPreconditions{
		ModID:     "mod_identity_" + suffix,
		PluginID:  "plugin_identity_" + suffix,
		ScriptID:  "script_identity_" + suffix,
		MenuID:    "menu_identity_" + suffix,
		RuntimeID: "runtime_identity_" + suffix,
	}
}

func candidate(adapter, suffix string, identity IdentityPreconditions) AdapterCandidate {
	return AdapterCandidate{
		Adapter:                 adapter,
		Identity:                identity,
		ObservablePostcondition: "postcondition." + suffix,
	}
}

func canonicalCandidatesFor(t *testing.T, admission PhaseCAdmission) []AdapterCandidate {
	t.Helper()
	identity, err := CanonicalIdentityFromAdmission(admission)
	if err != nil {
		t.Fatal(err)
	}
	return []AdapterCandidate{
		candidate(AdapterOfflineFiles, "offline", identity),
		candidate(AdapterDocumentedAPI, "api", identity),
		candidate(AdapterReviewedMCMPlayback, "mcm", identity),
		candidate(AdapterStateAwareUIAutomation, "ui", identity),
	}
}

func TestCanonicalPhaseCAdmissionIsMandatoryAndByteExact(t *testing.T) {
	contract, plan := phaseCFixture(t)
	admission := admitFixture(t, contract, plan)
	candidates := canonicalCandidatesFor(t, admission)
	if _, err := BuildDecision(contract, plan, candidates); err == nil {
		t.Fatal("typed Phase C values bypassed canonical raw admission")
	}

	contractRaw, _ := json.Marshal(contract)
	planRaw, _ := json.Marshal(plan)

	caseAlias := []byte(strings.Replace(string(contractRaw), `"schema_version"`, `"Schema_Version"`, 1))
	if _, err := AdmitPhaseC(caseAlias, planRaw); err == nil {
		t.Fatal("case-aliased Event177 contract raw evidence was admitted")
	}

	var contractObject map[string]json.RawMessage
	if err := json.Unmarshal(contractRaw, &contractObject); err != nil {
		t.Fatal(err)
	}
	delete(contractObject, "runtime_execution_authorized")
	omittedFalse, _ := json.Marshal(contractObject)
	if _, err := AdmitPhaseC(omittedFalse, planRaw); err == nil {
		t.Fatal("Event177 contract with omitted required false-valued field was admitted")
	}

	if _, err := AdmitPhaseC(append(append([]byte(nil), contractRaw...), ' '), planRaw); err == nil {
		t.Fatal("noncanonical whitespace-altered Event177 contract bytes were admitted")
	}

	oversized := append(append([]byte(nil), contractRaw...), []byte(strings.Repeat(" ", MaxRawPhaseCContractBytes-len(contractRaw)+1))...)
	if _, err := AdmitPhaseC(oversized, planRaw); err == nil {
		t.Fatal("oversized Event177 contract raw evidence was admitted")
	}

	planAlias := []byte(strings.Replace(string(planRaw), `"planning_only"`, `"Planning_Only"`, 1))
	if _, err := AdmitPhaseC(contractRaw, planAlias); err == nil {
		t.Fatal("case-aliased Event177 mutation plan raw evidence was admitted")
	}
}

func TestBuildDecisionDerivesDeterministicOfflineAssessmentAndCanonicalIdentity(t *testing.T) {
	contract, plan := phaseCFixture(t)
	admission := admitFixture(t, contract, plan)
	candidates := canonicalCandidatesFor(t, admission)
	first, err := BuildDecisionFromAdmission(admission, candidates)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildDecisionFromAdmission(admission, candidates)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("same canonical inputs did not produce an identical decision")
	}
	if first.SelectedAdapter != AdapterOfflineFiles || first.Disposition != DispositionReadyForSeparateRuntimeGate || first.Candidates[0].Assessment != AssessmentModelEligible {
		t.Fatalf("unexpected selected adapter/disposition: %s %s", first.SelectedAdapter, first.Disposition)
	}
	if first.RuntimeEvidenceStatus != runtimesettingscontract.RuntimeEvidenceUnknown || first.RuntimeExecutionAuthorized || first.FilesystemMutationAuthorized || first.RuntimeUIOrWriteAuthorityGranted || !first.SeparateRuntimeGateRequired {
		t.Fatal("model eligibility widened runtime or write authority")
	}
	if first.PhaseBRealLocalCapabilityEvidenceStatus != PhaseBRealLocalEvidenceOutstanding || first.PhaseBRuntimeEvidenceSubstitutionAllowed || first.PhaseDModelScope != PhaseDModelScopeSyntheticIsolated {
		t.Fatal("Phase B/Phase D evidence boundary drifted")
	}
	canonicalIdentity, err := CanonicalIdentityFromAdmission(admission)
	if err != nil {
		t.Fatal(err)
	}
	if first.Subject.SourceID != "source_config_00000001" || !reflect.DeepEqual(first.Subject.SettingIDs, []string{"setting_visual_0000001"}) || !reflect.DeepEqual(first.Subject.Identity, canonicalIdentity) || !validSHA(first.Subject.SubjectSHA256) {
		t.Fatalf("Phase C subject binding is incomplete: %#v", first.Subject)
	}
	if first.RollbackSHA256 != plan.RollbackSHA256 || first.PostWriteSealSHA256 != plan.PostWriteSealSHA256 || !validSHA(first.IdempotencyKeySHA256) || !validSHA(first.DecisionSealSHA256) || !first.ReplaySafe || !first.RollbackRequired {
		t.Fatal("replay/rollback/post-write binding is incomplete")
	}
	if err := ValidateDecisionFromAdmission(admission, first); err != nil {
		t.Fatal(err)
	}
}

func TestSelfConsistentUnrelatedSharedIdentityFailsClosed(t *testing.T) {
	contract, plan := phaseCFixture(t)
	admission := admitFixture(t, contract, plan)
	candidates := canonicalCandidatesFor(t, admission)
	unrelated := identityFixture("0000000000000002")
	for i := range candidates {
		candidates[i].Identity = unrelated
	}
	if _, err := BuildDecisionFromAdmission(admission, candidates); err == nil {
		t.Fatal("one shared but unrelated adapter identity was admitted for the Phase C source")
	}
}

func TestRuntimeDependentAssessmentsAreDerivedFailClosed(t *testing.T) {
	for _, tc := range []struct {
		format          string
		phase           string
		wantAdapter     string
		wantAssessment  string
		wantDisposition string
	}{
		{runtimesettingscontract.FormatJSON, runtimesettingscontract.PhaseSeparateAPI, AdapterDocumentedAPI, AssessmentRuntimeUnknown, DispositionRuntimeUnknown},
		{runtimesettingscontract.FormatMCM, runtimesettingscontract.PhaseSeparateUI, AdapterReviewedMCMPlayback, AssessmentRuntimeUnknown, DispositionRuntimeUnknown},
		{runtimesettingscontract.FormatJSON, runtimesettingscontract.PhaseSeparateUI, AdapterStateAwareUIAutomation, AssessmentHumanEvidenceRequired, DispositionHumanEvidenceRequired},
	} {
		contract, plan := phaseCFixtureForSource(t, tc.format, tc.phase)
		admission := admitFixture(t, contract, plan)
		decision, err := BuildDecisionFromAdmission(admission, canonicalCandidatesFor(t, admission))
		if err != nil {
			t.Fatal(err)
		}
		if decision.SelectedAdapter != tc.wantAdapter || decision.Disposition != tc.wantDisposition {
			t.Fatalf("source %s/%s selected %s/%s, want %s/%s", tc.format, tc.phase, decision.SelectedAdapter, decision.Disposition, tc.wantAdapter, tc.wantDisposition)
		}
		for _, evaluated := range decision.Candidates {
			if evaluated.Adapter == tc.wantAdapter && evaluated.Assessment != tc.wantAssessment {
				t.Fatalf("adapter %s assessment = %s, want %s", tc.wantAdapter, evaluated.Assessment, tc.wantAssessment)
			}
		}
	}
}

func TestAssessmentEvidenceIsDeterministicModelProvenanceNotIndependentReview(t *testing.T) {
	contract, plan := phaseCFixture(t)
	admission := admitFixture(t, contract, plan)
	decision, err := BuildDecisionFromAdmission(admission, canonicalCandidatesFor(t, admission))
	if err != nil {
		t.Fatal(err)
	}
	seenEvidence := map[string]struct{}{}
	seenInstances := map[string]struct{}{}
	for _, evaluated := range decision.Candidates {
		e := evaluated.Evidence
		if e.SchemaVersion != "modops.event178-adapter-assessment-evidence.v2" || e.SubjectSHA256 != decision.Subject.SubjectSHA256 || e.EvidenceType != EvidenceTypeDerivedPhaseCModelRule || e.ProducerID != EvidenceProducerID || e.ProvenanceKind != EvidenceProvenanceDeterministic || e.IndependentReviewCompleted || !e.PhaseBUnknownCapabilitiesNotSubstituted || !validSHA(e.EvidenceSHA256) || !validSHA(e.EvidenceInstanceID) || !opaqueIDPattern.MatchString(e.CapabilityPrerequisiteID) {
			t.Fatalf("deterministic assessment evidence is incomplete or overclaims review: %#v", e)
		}
		if _, dup := seenEvidence[e.EvidenceSHA256]; dup {
			t.Fatal("deterministic assessment evidence SHA-256 was reused across tiers")
		}
		if _, dup := seenInstances[e.EvidenceInstanceID]; dup {
			t.Fatal("deterministic evidence instance ID was reused across tiers")
		}
		seenEvidence[e.EvidenceSHA256] = struct{}{}
		seenInstances[e.EvidenceInstanceID] = struct{}{}
	}
}

func TestAssessmentTamperCannotBeReauthorizedByRecomputedEvidenceAndDecisionSeals(t *testing.T) {
	contract, plan := phaseCFixtureForSource(t, runtimesettingscontract.FormatJSON, runtimesettingscontract.PhaseSeparateAPI)
	admission := admitFixture(t, contract, plan)
	decision, err := BuildDecisionFromAdmission(admission, canonicalCandidatesFor(t, admission))
	if err != nil {
		t.Fatal(err)
	}
	api := &decision.Candidates[1]
	api.Assessment = AssessmentModelEligible
	api.Evidence.ReasonCode = ReasonOfflineModelEligible
	api.Evidence.IndependentReviewCompleted = true
	input := AdapterCandidate{Adapter: api.Adapter, Identity: api.Identity, ObservablePostcondition: api.ObservablePostcondition}
	api.Evidence.EvidenceSHA256 = assessmentEvidenceIdentity(api.Evidence, input, api.Assessment)
	decision.Disposition = DispositionReadyForSeparateRuntimeGate
	decision.DecisionSealSHA256 = decisionSealIdentity(decision)
	if err := ValidateDecisionFromAdmission(admission, decision); err == nil {
		t.Fatal("self-consistent caller reassessment/review claim was accepted without deterministic Phase C support")
	}
}

func TestCandidateAccountingOrderCanonicalIdentityAndPostconditionFailClosed(t *testing.T) {
	contract, plan := phaseCFixture(t)
	admission := admitFixture(t, contract, plan)
	canonical := canonicalCandidatesFor(t, admission)
	if _, err := BuildDecisionFromAdmission(admission, canonical[:3]); err == nil {
		t.Fatal("omitted canonical adapter tier was accepted")
	}

	reordered := canonicalCandidatesFor(t, admission)
	reordered[1], reordered[2] = reordered[2], reordered[1]
	if _, err := BuildDecisionFromAdmission(admission, reordered); err == nil {
		t.Fatal("noncanonical adapter order was accepted")
	}

	duplicateTier := canonicalCandidatesFor(t, admission)
	duplicateTier[3].Adapter = AdapterReviewedMCMPlayback
	if _, err := BuildDecisionFromAdmission(admission, duplicateTier); err == nil {
		t.Fatal("duplicate canonical tier was accepted")
	}

	crossSubject := canonicalCandidatesFor(t, admission)
	crossSubject[2].Identity = identityFixture("0000000000000002")
	if _, err := BuildDecisionFromAdmission(admission, crossSubject); err == nil {
		t.Fatal("cross-subject candidate identity was accepted")
	}

	badIdentity := canonicalCandidatesFor(t, admission)
	badIdentity[0].Identity.RuntimeID = "runtime/id/invalid"
	if _, err := BuildDecisionFromAdmission(admission, badIdentity); err == nil {
		t.Fatal("path-like runtime identity was accepted")
	}

	badPost := canonicalCandidatesFor(t, admission)
	badPost[0].ObservablePostcondition = "private/path"
	if _, err := BuildDecisionFromAdmission(admission, badPost); err == nil {
		t.Fatal("path-like observable postcondition was accepted")
	}
}

func TestPhaseDMixedSourceMutationPlanFailsClosed(t *testing.T) {
	sources := []runtimesettingscontract.SourceSpec{
		{SourceID: "source_a_000000000001", Format: runtimesettingscontract.FormatINI, PersistenceScope: runtimesettingscontract.PersistenceProfile, ApplicationPhase: runtimesettingscontract.PhaseOfflinePrelaunch, EffectBoundary: runtimesettingscontract.EffectConfigOnly},
		{SourceID: "source_b_000000000001", Format: runtimesettingscontract.FormatMCM, PersistenceScope: runtimesettingscontract.PersistenceSession, ApplicationPhase: runtimesettingscontract.PhaseSeparateUI, EffectBoundary: runtimesettingscontract.EffectSessionScoped},
	}
	settings := []runtimesettingscontract.SettingSpec{
		{SettingID: "setting_a_00000000001", SourceID: sources[0].SourceID, Domain: runtimesettingscontract.DomainVisual, Selector: "Display.A", ValueType: runtimesettingscontract.TypeBool, Order: 0, Reversible: true, ReadbackRequired: true},
		{SettingID: "setting_b_00000000001", SourceID: sources[1].SourceID, Domain: runtimesettingscontract.DomainMCM, Selector: "Menu.B", ValueType: runtimesettingscontract.TypeBool, Order: 1, Reversible: true, ReadbackRequired: true},
	}
	contract, err := runtimesettingscontract.BuildContract(sources, settings)
	if err != nil {
		t.Fatal(err)
	}
	plan, err := runtimesettingscontract.BuildMutationPlan(contract, "plan_event178_multi_01", []runtimesettingscontract.ProposedSetting{
		{SettingID: settings[0].SettingID, Value: json.RawMessage("true")},
		{SettingID: settings[1].SettingID, Value: json.RawMessage("false")},
	}, []byte("before-multi"), []byte("after-multi"))
	if err != nil {
		t.Fatal(err)
	}
	admission := admitFixture(t, contract, plan)
	if _, err := CanonicalIdentityFromAdmission(admission); err == nil {
		t.Fatal("mixed-source Phase C plan produced a canonical single-source adapter identity")
	}
}

func TestPhaseDSingleSourceMultipleSettingsRemainBounded(t *testing.T) {
	source := runtimesettingscontract.SourceSpec{SourceID: "source_same_000000001", Format: runtimesettingscontract.FormatINI, PersistenceScope: runtimesettingscontract.PersistenceProfile, ApplicationPhase: runtimesettingscontract.PhaseOfflinePrelaunch, EffectBoundary: runtimesettingscontract.EffectConfigOnly}
	settings := []runtimesettingscontract.SettingSpec{
		{SettingID: "setting_same_000000001", SourceID: source.SourceID, Domain: runtimesettingscontract.DomainVisual, Selector: "Display.A", ValueType: runtimesettingscontract.TypeBool, Order: 0, Reversible: true, ReadbackRequired: true},
		{SettingID: "setting_same_000000002", SourceID: source.SourceID, Domain: runtimesettingscontract.DomainVisual, Selector: "Display.B", ValueType: runtimesettingscontract.TypeBool, DependsOn: []string{"setting_same_000000001"}, Order: 1, Reversible: true, ReadbackRequired: true},
	}
	contract, err := runtimesettingscontract.BuildContract([]runtimesettingscontract.SourceSpec{source}, settings)
	if err != nil {
		t.Fatal(err)
	}
	plan, err := runtimesettingscontract.BuildMutationPlan(contract, "plan_event178_single_01", []runtimesettingscontract.ProposedSetting{
		{SettingID: settings[0].SettingID, Value: json.RawMessage("true")},
		{SettingID: settings[1].SettingID, Value: json.RawMessage("false")},
	}, []byte("before-single"), []byte("after-single"))
	if err != nil {
		t.Fatal(err)
	}
	admission := admitFixture(t, contract, plan)
	decision, err := BuildDecisionFromAdmission(admission, canonicalCandidatesFor(t, admission))
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(decision.Subject.SettingIDs, []string{settings[0].SettingID, settings[1].SettingID}) || decision.Subject.SourceID != source.SourceID {
		t.Fatalf("single-source multi-setting subject binding drifted: %#v", decision.Subject)
	}
}

func TestDecodeDecisionRejectsUnknownDuplicateCaseFoldMissingAndTamperedFields(t *testing.T) {
	contract, plan := phaseCFixture(t)
	admission := admitFixture(t, contract, plan)
	decision, err := BuildDecisionFromAdmission(admission, canonicalCandidatesFor(t, admission))
	if err != nil {
		t.Fatal(err)
	}
	raw, err := json.Marshal(decision)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := DecodeDecisionFromAdmission(admission, raw); err != nil {
		t.Fatal(err)
	}

	unknown := []byte(strings.TrimSuffix(string(raw), "}") + `,"unknown":true}`)
	if _, err := DecodeDecisionFromAdmission(admission, unknown); err == nil {
		t.Fatal("unknown field was accepted")
	}
	duplicate := []byte(`{"schema_version":"x","schema_version":"y"}`)
	if _, err := DecodeDecisionFromAdmission(admission, duplicate); err == nil {
		t.Fatal("duplicate JSON key was accepted")
	}
	caseFoldDuplicate := []byte(strings.TrimSuffix(string(raw), "}") + `,"Schema_Version":"x"}`)
	if _, err := DecodeDecisionFromAdmission(admission, caseFoldDuplicate); err == nil {
		t.Fatal("case-fold-equivalent JSON key was accepted")
	}

	object := decodeObject(t, raw)
	delete(object, "runtime_execution_authorized")
	missingFalse, _ := json.Marshal(object)
	if _, err := DecodeDecisionFromAdmission(admission, missingFalse); err == nil {
		t.Fatal("omitted required false-valued top-level field was accepted")
	}

	var candidateObjects []map[string]any
	if err := json.Unmarshal(objectOrRaw(t, raw, "candidates"), &candidateObjects); err != nil {
		t.Fatal(err)
	}
	delete(candidateObjects[0]["identity"].(map[string]any), "runtime_id")
	object = decodeObject(t, raw)
	candidateRaw, _ := json.Marshal(candidateObjects)
	object["candidates"] = candidateRaw
	missingNested, _ := json.Marshal(object)
	if _, err := DecodeDecisionFromAdmission(admission, missingNested); err == nil {
		t.Fatal("omitted required nested identity field was accepted")
	}

	nestedCaseAlias := decodeObject(t, raw)
	var candidates []map[string]any
	if err := json.Unmarshal(nestedCaseAlias["candidates"], &candidates); err != nil {
		t.Fatal(err)
	}
	candidates[0]["evidence"].(map[string]any)["Provenance_Kind"] = candidates[0]["evidence"].(map[string]any)["provenance_kind"]
	aliasedCandidates, _ := json.Marshal(candidates)
	nestedCaseAlias["candidates"] = aliasedCandidates
	aliasedRaw, _ := json.Marshal(nestedCaseAlias)
	if _, err := DecodeDecisionFromAdmission(admission, aliasedRaw); err == nil {
		t.Fatal("nested case-fold-equivalent evidence key was accepted")
	}

	tampered := decision
	tampered.RuntimeExecutionAuthorized = true
	tampered.DecisionSealSHA256 = decisionSealIdentity(tampered)
	tamperedRaw, _ := json.Marshal(tampered)
	if _, err := DecodeDecisionFromAdmission(admission, tamperedRaw); err == nil {
		t.Fatal("runtime-authority tamper was accepted")
	}
}

func TestDecodeDecisionEnforcesExactMaximumDocumentBoundary(t *testing.T) {
	contract, plan := phaseCFixture(t)
	admission := admitFixture(t, contract, plan)
	decision, err := BuildDecisionFromAdmission(admission, canonicalCandidatesFor(t, admission))
	if err != nil {
		t.Fatal(err)
	}
	raw, err := json.Marshal(decision)
	if err != nil {
		t.Fatal(err)
	}
	if len(raw) >= MaxRawDecisionBytes {
		t.Fatalf("fixture unexpectedly consumes %d bytes", len(raw))
	}
	exact := append(append([]byte(nil), raw...), []byte(strings.Repeat(" ", MaxRawDecisionBytes-len(raw)))...)
	if _, err := DecodeDecisionFromAdmission(admission, exact); err != nil {
		t.Fatalf("exact max-size valid document was rejected: %v", err)
	}
	over := append(exact, ' ')
	if _, err := DecodeDecisionFromAdmission(admission, over); err == nil {
		t.Fatal("one-byte-over-limit decision document was accepted")
	}
}

func TestBuildDecisionRejectsEmptyCandidates(t *testing.T) {
	contract, plan := phaseCFixture(t)
	admission := admitFixture(t, contract, plan)
	if _, err := BuildDecisionFromAdmission(admission, nil); err == nil {
		t.Fatal("empty adapter candidate set was accepted")
	}
}

func decodeObject(t *testing.T, raw []byte) map[string]json.RawMessage {
	t.Helper()
	var object map[string]json.RawMessage
	if err := json.Unmarshal(raw, &object); err != nil {
		t.Fatal(err)
	}
	return object
}

func objectOrRaw(t *testing.T, raw []byte, key string) json.RawMessage {
	t.Helper()
	object := decodeObject(t, raw)
	value, ok := object[key]
	if !ok {
		t.Fatalf("missing fixture key %s", key)
	}
	return value
}
