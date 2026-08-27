package retentionplan

import (
	"encoding/json"
	"reflect"
	"testing"
)

type capacitySettlementFixture struct {
	admission      PostDeleteEvidenceAdmission
	admissionRaw   []byte
	evidence       CapacitySettlementEvidence
	settlementUnix int64
}

func validCapacitySettlementFixture(t *testing.T, settledAtUnix int64) capacitySettlementFixture {
	t.Helper()
	postDelete := validPostDeleteEvidenceAdmissionFixture(t, settledAtUnix-10)
	postDeleteRaw := marshalPostDeleteEvidence(t, postDelete.evidence)
	admission, err := AdmitPostDeleteEvidence(postDelete.ledger, postDelete.requestRaw, postDeleteRaw, postDelete.admissionUnix)
	if err != nil {
		t.Fatalf("AdmitPostDeleteEvidence: %v", err)
	}
	admissionRaw, err := json.Marshal(admission)
	if err != nil {
		t.Fatalf("marshal Event146 admission: %v", err)
	}
	evidence := CapacitySettlementEvidence{
		SchemaVersion:                       CapacitySettlementEvidenceSchemaVersion,
		Event:                               CapacitySettlementEventNumber,
		ParentEvent:                         CapacitySettlementParentEventNumber,
		Event146AdmissionDocumentSHA256:     upperSHA256Bytes(admissionRaw),
		Event146AdmissionSHA256:             admission.AdmissionSHA256,
		SettlementAuthorityID:               "capacity-settlement-authority-0001",
		ReviewerID:                          "capacity-settlement-reviewer-0001",
		SettledAtUnix:                       settledAtUnix,
		ExpiresAtUnix:                       settledAtUnix + 30,
		Synthetic:                           false,
		Revoked:                             false,
		ReviewComplete:                      true,
		ExactAdmissionBinding:               true,
		CompleteSettlementCoverage:          true,
		ConfirmedReclaimBytes:               admission.ConfirmedReclaimBytes,
		RequestedCapacityCreditBytes:        admission.ConfirmedReclaimBytes,
		SettlementEvidenceSHA256:            upperSHA256Bytes([]byte("capacity-settlement-external-evidence")),
		IndependentReviewSHA256:             upperSHA256Bytes([]byte("capacity-settlement-independent-review")),
		DevelopmentCapacityCreditOnly:       true,
		CapacityCreditUsableForInstallation: false,
		RuntimeCapacityClaimed:              false,
		ProductionCapacityCreditAuthorized:  false,
		FilesystemMutationAuthorized:        false,
		DeletionAuthorized:                  false,
		ProductionScopeIncluded:             false,
		Safety: SafetyBoundary{
			DevelopmentOnly: true,
			PlanningOnly:    true,
		},
	}
	evidence.EvidenceSHA256 = capacitySettlementEvidenceIdentity(evidence)
	return capacitySettlementFixture{
		admission:      admission,
		admissionRaw:   admissionRaw,
		evidence:       evidence,
		settlementUnix: settledAtUnix + 1,
	}
}

func marshalCapacitySettlementEvidence(t *testing.T, evidence CapacitySettlementEvidence) []byte {
	t.Helper()
	raw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatalf("marshal Event147 settlement evidence: %v", err)
	}
	return raw
}

func TestAdmitCapacitySettlementRecognizesDevelopmentCreditWithoutRuntimeAuthority(t *testing.T) {
	fixture := validCapacitySettlementFixture(t, 1_802_000_000)
	evidenceRaw := marshalCapacitySettlementEvidence(t, fixture.evidence)
	result, err := AdmitCapacitySettlement(fixture.admissionRaw, evidenceRaw, fixture.settlementUnix)
	if err != nil {
		t.Fatalf("AdmitCapacitySettlement: %v", err)
	}
	if result.SchemaVersion != CapacitySettlementAdmissionSchemaVersion || result.Event != CapacitySettlementEventNumber || result.ParentEvent != CapacitySettlementParentEventNumber {
		t.Fatal("unexpected Event147 capacity settlement admission identity")
	}
	if result.Event146AdmissionDocumentSHA256 != upperSHA256Bytes(fixture.admissionRaw) || result.Event146AdmissionSHA256 != fixture.admission.AdmissionSHA256 || result.SettlementEvidenceDocumentSHA256 != upperSHA256Bytes(evidenceRaw) {
		t.Fatal("Event147 capacity settlement lost exact admission/evidence binding")
	}
	if result.ExpectedReclaimBytes != fixture.admission.ExpectedReclaimBytes || result.ConfirmedReclaimBytes != fixture.admission.ConfirmedReclaimBytes || result.CapacityCreditBytes != fixture.admission.ConfirmedReclaimBytes {
		t.Fatal("Event147 capacity settlement lost bounded reclaim accounting")
	}
	if !result.FreshSettlementEvidence || !result.ExactAdmissionBinding || !result.CompleteSettlementCoverage || !result.IndependentSettlementReview || !result.DevelopmentCapacityCreditRecognized || !result.SeparateCapacityApplicationRequired || !result.DevelopmentEvidenceOnly || !result.PlanningOnly || result.ProductionScopeIncluded {
		t.Fatal("Event147 capacity settlement lost fail-closed development semantics")
	}
	if result.CapacityCreditUsableForInstallation || result.RuntimeCapacityClaimed || result.ProductionCapacityCreditAuthorized || result.FilesystemObservationPerformedByGate || result.FilesystemMutationAuthorizedByGate || result.DeletionAuthorizedByGate || safetyBoundaryOpened(result.Safety) {
		t.Fatal("Event147 capacity settlement widened runtime, installation, filesystem, or production authority")
	}
	if !validUpperSHA256(result.AdmissionSHA256) || result.AdmissionSHA256 != capacitySettlementAdmissionIdentity(result) {
		t.Fatal("Event147 capacity settlement admission semantic identity is invalid")
	}
}

func TestAdmitCapacitySettlementIsDeterministic(t *testing.T) {
	fixture := validCapacitySettlementFixture(t, 1_802_000_100)
	raw := marshalCapacitySettlementEvidence(t, fixture.evidence)
	first, err := AdmitCapacitySettlement(fixture.admissionRaw, raw, fixture.settlementUnix)
	if err != nil {
		t.Fatalf("first settlement: %v", err)
	}
	second, err := AdmitCapacitySettlement(fixture.admissionRaw, raw, fixture.settlementUnix)
	if err != nil {
		t.Fatalf("second settlement: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("Event147 capacity settlement admission is not deterministic")
	}
}

func TestAdmitCapacitySettlementRejectsSyntheticRevokedNonIndependentExpiredOrOverclaimEvidence(t *testing.T) {
	fixture := validCapacitySettlementFixture(t, 1_802_000_200)
	cases := []struct {
		name           string
		mutate         func(*CapacitySettlementEvidence)
		settlementUnix int64
	}{
		{name: "synthetic", mutate: func(v *CapacitySettlementEvidence) { v.Synthetic = true }, settlementUnix: fixture.settlementUnix},
		{name: "revoked", mutate: func(v *CapacitySettlementEvidence) { v.Revoked = true }, settlementUnix: fixture.settlementUnix},
		{name: "non-independent", mutate: func(v *CapacitySettlementEvidence) { v.ReviewerID = v.SettlementAuthorityID }, settlementUnix: fixture.settlementUnix},
		{name: "observer-reuse", mutate: func(v *CapacitySettlementEvidence) { v.SettlementAuthorityID = fixture.admission.ObserverID }, settlementUnix: fixture.settlementUnix},
		{name: "expired", mutate: func(v *CapacitySettlementEvidence) {}, settlementUnix: fixture.evidence.ExpiresAtUnix + 1},
		{name: "overclaim", mutate: func(v *CapacitySettlementEvidence) { v.RequestedCapacityCreditBytes++ }, settlementUnix: fixture.settlementUnix},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := fixture.evidence
			tc.mutate(&candidate)
			candidate.EvidenceSHA256 = capacitySettlementEvidenceIdentity(candidate)
			if _, err := AdmitCapacitySettlement(fixture.admissionRaw, marshalCapacitySettlementEvidence(t, candidate), tc.settlementUnix); err == nil {
				t.Fatalf("%s Event147 settlement evidence was accepted", tc.name)
			}
		})
	}
}

func TestAdmitCapacitySettlementRejectsAdmissionDriftOrAuthorityWidening(t *testing.T) {
	fixture := validCapacitySettlementFixture(t, 1_802_000_300)
	cases := []struct {
		name   string
		mutate func(*PostDeleteEvidenceAdmission)
	}{
		{name: "capacity-credit-pregranted", mutate: func(v *PostDeleteEvidenceAdmission) {
			v.CapacityCreditBytes = 1
			v.CapacityCreditAuthorizedByGate = true
		}},
		{name: "confirmed-measured-drift", mutate: func(v *PostDeleteEvidenceAdmission) { v.ConfirmedReclaimBytes++ }},
		{name: "filesystem-authority", mutate: func(v *PostDeleteEvidenceAdmission) { v.FilesystemMutationAuthorizedByGate = true }},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := fixture.admission
			tc.mutate(&candidate)
			candidate.AdmissionSHA256 = postDeleteEvidenceAdmissionIdentity(candidate)
			candidateRaw, err := json.Marshal(candidate)
			if err != nil {
				t.Fatalf("marshal drifted Event146 admission: %v", err)
			}
			evidence := fixture.evidence
			evidence.Event146AdmissionDocumentSHA256 = upperSHA256Bytes(candidateRaw)
			evidence.Event146AdmissionSHA256 = candidate.AdmissionSHA256
			evidence.ConfirmedReclaimBytes = candidate.ConfirmedReclaimBytes
			evidence.RequestedCapacityCreditBytes = candidate.ConfirmedReclaimBytes
			evidence.EvidenceSHA256 = capacitySettlementEvidenceIdentity(evidence)
			if _, err := AdmitCapacitySettlement(candidateRaw, marshalCapacitySettlementEvidence(t, evidence), fixture.settlementUnix); err == nil {
				t.Fatalf("%s drifted Event146 admission was accepted", tc.name)
			}
		})
	}
}

func TestAdmitCapacitySettlementRejectsUnknownFieldsAndRuntimeAuthority(t *testing.T) {
	fixture := validCapacitySettlementFixture(t, 1_802_000_400)
	evidenceRaw := marshalCapacitySettlementEvidence(t, fixture.evidence)
	var generic map[string]any
	if err := json.Unmarshal(evidenceRaw, &generic); err != nil {
		t.Fatalf("decode generic settlement evidence: %v", err)
	}
	generic["unexpected_field"] = true
	unknownRaw, err := json.Marshal(generic)
	if err != nil {
		t.Fatalf("marshal unknown-field settlement evidence: %v", err)
	}
	if _, err := AdmitCapacitySettlement(fixture.admissionRaw, unknownRaw, fixture.settlementUnix); err == nil {
		t.Fatal("Event147 accepted settlement evidence with an unknown field")
	}

	candidate := fixture.evidence
	candidate.RuntimeCapacityClaimed = true
	candidate.CapacityCreditUsableForInstallation = true
	candidate.EvidenceSHA256 = capacitySettlementEvidenceIdentity(candidate)
	if _, err := AdmitCapacitySettlement(fixture.admissionRaw, marshalCapacitySettlementEvidence(t, candidate), fixture.settlementUnix); err == nil {
		t.Fatal("Event147 accepted runtime/installation capacity authority")
	}
}
