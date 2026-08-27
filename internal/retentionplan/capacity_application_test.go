package retentionplan

import (
	"encoding/json"
	"reflect"
	"testing"
)

type capacityApplicationFixture struct {
	settlement      CapacitySettlementAdmission
	settlementRaw   []byte
	evidence        CapacityApplicationEvidence
	applicationUnix int64
}

func validCapacityApplicationFixture(t *testing.T, appliedAtUnix int64) capacityApplicationFixture {
	t.Helper()
	settlementFixture := validCapacitySettlementFixture(t, appliedAtUnix-20)
	settlementEvidenceRaw := marshalCapacitySettlementEvidence(t, settlementFixture.evidence)
	settlement, err := AdmitCapacitySettlement(settlementFixture.admissionRaw, settlementEvidenceRaw, settlementFixture.settlementUnix)
	if err != nil {
		t.Fatalf("AdmitCapacitySettlement: %v", err)
	}
	settlementRaw, err := json.Marshal(settlement)
	if err != nil {
		t.Fatalf("marshal Event147 settlement: %v", err)
	}
	evidence := CapacityApplicationEvidence{
		SchemaVersion:                     CapacityApplicationEvidenceSchemaVersion,
		Event:                             CapacityApplicationEventNumber,
		ParentEvent:                       CapacityApplicationParentEventNumber,
		Event147AdmissionDocumentSHA256:   upperSHA256Bytes(settlementRaw),
		Event147AdmissionSHA256:           settlement.AdmissionSHA256,
		PlanningSubjectSHA256:             upperSHA256Bytes([]byte("event148-development-planning-subject")),
		ApplicationAuthorityID:            "capacity-application-authority-0001",
		ReviewerID:                        "capacity-application-reviewer-0001",
		AppliedAtUnix:                     appliedAtUnix,
		ExpiresAtUnix:                     appliedAtUnix + 30,
		Synthetic:                         false,
		Revoked:                           false,
		ReviewComplete:                    true,
		ExactSettlementBinding:            true,
		FullCreditApplication:             true,
		RequestedCapacityApplicationBytes: settlement.CapacityCreditBytes,
		ApplicationEvidenceSHA256:         upperSHA256Bytes([]byte("capacity-application-external-evidence")),
		IndependentReviewSHA256:           upperSHA256Bytes([]byte("capacity-application-independent-review")),
		DevelopmentPlanningUseOnly:        true,
		InstallationUseAuthorized:         false,
		RuntimeCapacityClaimed:            false,
		ProductionCapacityAuthorized:      false,
		FilesystemMutationAuthorized:      false,
		DeletionAuthorized:                false,
		ProductionScopeIncluded:           false,
		Safety:                            SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	evidence.EvidenceSHA256 = capacityApplicationEvidenceIdentity(evidence)
	return capacityApplicationFixture{
		settlement:      settlement,
		settlementRaw:   settlementRaw,
		evidence:        evidence,
		applicationUnix: appliedAtUnix + 1,
	}
}

func marshalCapacityApplicationEvidence(t *testing.T, evidence CapacityApplicationEvidence) []byte {
	t.Helper()
	raw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatalf("marshal Event148 application evidence: %v", err)
	}
	return raw
}

func TestAdmitCapacityApplicationConsumesDevelopmentCreditWithoutOperationalAuthority(t *testing.T) {
	fixture := validCapacityApplicationFixture(t, 1_803_000_000)
	evidenceRaw := marshalCapacityApplicationEvidence(t, fixture.evidence)
	result, err := AdmitCapacityApplication(fixture.settlementRaw, evidenceRaw, fixture.applicationUnix)
	if err != nil {
		t.Fatalf("AdmitCapacityApplication: %v", err)
	}
	if result.SchemaVersion != CapacityApplicationAdmissionSchemaVersion || result.Event != CapacityApplicationEventNumber || result.ParentEvent != CapacityApplicationParentEventNumber {
		t.Fatal("unexpected Event148 capacity application admission identity")
	}
	if result.Event147AdmissionDocumentSHA256 != upperSHA256Bytes(fixture.settlementRaw) || result.Event147AdmissionSHA256 != fixture.settlement.AdmissionSHA256 || result.ApplicationEvidenceDocumentSHA256 != upperSHA256Bytes(evidenceRaw) {
		t.Fatal("Event148 capacity application lost exact settlement/evidence binding")
	}
	if result.ConfirmedReclaimBytes != fixture.settlement.ConfirmedReclaimBytes || result.SettledCapacityCreditBytes != fixture.settlement.CapacityCreditBytes || result.DevelopmentPlanningCapacityAppliedBytes != fixture.settlement.CapacityCreditBytes || result.RemainingUnappliedCapacityCreditBytes != 0 {
		t.Fatal("Event148 capacity application lost exact development credit accounting")
	}
	if !result.FreshApplicationEvidence || !result.ExactSettlementBinding || !result.FullCreditApplication || !result.IndependentApplicationReview || !result.DevelopmentPlanningCapacityApplied || !result.FurtherOperationalCapacityUseRequiresSeparateGate || !result.DevelopmentEvidenceOnly || !result.PlanningOnly || result.ProductionScopeIncluded {
		t.Fatal("Event148 capacity application lost fail-closed development semantics")
	}
	if result.CapacityUsableForInstallation || result.RuntimeCapacityClaimed || result.ProductionCapacityAuthorized || result.FilesystemObservationPerformedByGate || result.FilesystemMutationAuthorizedByGate || result.DeletionAuthorizedByGate || safetyBoundaryOpened(result.Safety) {
		t.Fatal("Event148 capacity application widened operational authority")
	}
	if !validUpperSHA256(result.AdmissionSHA256) || result.AdmissionSHA256 != capacityApplicationAdmissionIdentity(result) {
		t.Fatal("Event148 capacity application admission semantic identity is invalid")
	}
}

func TestAdmitCapacityApplicationIsDeterministic(t *testing.T) {
	fixture := validCapacityApplicationFixture(t, 1_803_000_100)
	raw := marshalCapacityApplicationEvidence(t, fixture.evidence)
	first, err := AdmitCapacityApplication(fixture.settlementRaw, raw, fixture.applicationUnix)
	if err != nil {
		t.Fatalf("first application: %v", err)
	}
	second, err := AdmitCapacityApplication(fixture.settlementRaw, raw, fixture.applicationUnix)
	if err != nil {
		t.Fatalf("second application: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("Event148 capacity application admission is not deterministic")
	}
}

func TestAdmitCapacityApplicationRejectsSyntheticRevokedPartialExpiredOrNonIndependentEvidence(t *testing.T) {
	fixture := validCapacityApplicationFixture(t, 1_803_000_200)
	cases := []struct {
		name            string
		mutate          func(*CapacityApplicationEvidence)
		applicationUnix int64
	}{
		{name: "synthetic", mutate: func(v *CapacityApplicationEvidence) { v.Synthetic = true }, applicationUnix: fixture.applicationUnix},
		{name: "revoked", mutate: func(v *CapacityApplicationEvidence) { v.Revoked = true }, applicationUnix: fixture.applicationUnix},
		{name: "partial", mutate: func(v *CapacityApplicationEvidence) { v.RequestedCapacityApplicationBytes-- }, applicationUnix: fixture.applicationUnix},
		{name: "non-independent", mutate: func(v *CapacityApplicationEvidence) { v.ReviewerID = v.ApplicationAuthorityID }, applicationUnix: fixture.applicationUnix},
		{name: "settlement-authority-reuse", mutate: func(v *CapacityApplicationEvidence) {
			v.ApplicationAuthorityID = fixture.settlement.SettlementAuthorityID
		}, applicationUnix: fixture.applicationUnix},
		{name: "expired", mutate: func(v *CapacityApplicationEvidence) {}, applicationUnix: fixture.evidence.ExpiresAtUnix + 1},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := fixture.evidence
			tc.mutate(&candidate)
			candidate.EvidenceSHA256 = capacityApplicationEvidenceIdentity(candidate)
			if _, err := AdmitCapacityApplication(fixture.settlementRaw, marshalCapacityApplicationEvidence(t, candidate), tc.applicationUnix); err == nil {
				t.Fatalf("%s Event148 application evidence was accepted", tc.name)
			}
		})
	}
}

func TestAdmitCapacityApplicationRejectsSettlementDriftOrOperationalAuthority(t *testing.T) {
	fixture := validCapacityApplicationFixture(t, 1_803_000_300)
	settlementCases := []struct {
		name   string
		mutate func(*CapacitySettlementAdmission)
	}{
		{name: "installation-credit", mutate: func(v *CapacitySettlementAdmission) { v.CapacityCreditUsableForInstallation = true }},
		{name: "credit-drift", mutate: func(v *CapacitySettlementAdmission) { v.CapacityCreditBytes++ }},
		{name: "filesystem-authority", mutate: func(v *CapacitySettlementAdmission) { v.FilesystemMutationAuthorizedByGate = true }},
	}
	for _, tc := range settlementCases {
		t.Run(tc.name, func(t *testing.T) {
			settlement := fixture.settlement
			tc.mutate(&settlement)
			settlement.AdmissionSHA256 = capacitySettlementAdmissionIdentity(settlement)
			settlementRaw, err := json.Marshal(settlement)
			if err != nil {
				t.Fatalf("marshal drifted Event147 settlement: %v", err)
			}
			evidence := fixture.evidence
			evidence.Event147AdmissionDocumentSHA256 = upperSHA256Bytes(settlementRaw)
			evidence.Event147AdmissionSHA256 = settlement.AdmissionSHA256
			evidence.RequestedCapacityApplicationBytes = settlement.CapacityCreditBytes
			evidence.EvidenceSHA256 = capacityApplicationEvidenceIdentity(evidence)
			if _, err := AdmitCapacityApplication(settlementRaw, marshalCapacityApplicationEvidence(t, evidence), fixture.applicationUnix); err == nil {
				t.Fatalf("%s drifted Event147 settlement was accepted", tc.name)
			}
		})
	}

	evidence := fixture.evidence
	evidence.InstallationUseAuthorized = true
	evidence.RuntimeCapacityClaimed = true
	evidence.EvidenceSHA256 = capacityApplicationEvidenceIdentity(evidence)
	if _, err := AdmitCapacityApplication(fixture.settlementRaw, marshalCapacityApplicationEvidence(t, evidence), fixture.applicationUnix); err == nil {
		t.Fatal("Event148 accepted installation/runtime capacity authority")
	}
}

func TestAdmitCapacityApplicationRejectsUnknownFieldsAndEvidenceReuse(t *testing.T) {
	fixture := validCapacityApplicationFixture(t, 1_803_000_400)
	evidenceRaw := marshalCapacityApplicationEvidence(t, fixture.evidence)
	var generic map[string]any
	if err := json.Unmarshal(evidenceRaw, &generic); err != nil {
		t.Fatalf("decode generic application evidence: %v", err)
	}
	generic["unexpected_field"] = true
	unknownRaw, err := json.Marshal(generic)
	if err != nil {
		t.Fatalf("marshal unknown-field application evidence: %v", err)
	}
	if _, err := AdmitCapacityApplication(fixture.settlementRaw, unknownRaw, fixture.applicationUnix); err == nil {
		t.Fatal("Event148 accepted application evidence with an unknown field")
	}

	candidate := fixture.evidence
	candidate.IndependentReviewSHA256 = candidate.ApplicationEvidenceSHA256
	candidate.EvidenceSHA256 = capacityApplicationEvidenceIdentity(candidate)
	if _, err := AdmitCapacityApplication(fixture.settlementRaw, marshalCapacityApplicationEvidence(t, candidate), fixture.applicationUnix); err == nil {
		t.Fatal("Event148 accepted reused application/review evidence")
	}
}
