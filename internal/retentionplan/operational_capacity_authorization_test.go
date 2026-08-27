package retentionplan

import (
	"encoding/json"
	"reflect"
	"testing"
)

type operationalCapacityAuthorizationFixture struct {
	applicationRaw []byte
	request        OperationalCapacityUseRequest
	requestRaw     []byte
	evidence       OperationalCapacityAuthorizationEvidence
	admissionUnix  int64
}

func validOperationalCapacityAuthorizationFixture(t *testing.T, authorizedAtUnix int64) operationalCapacityAuthorizationFixture {
	t.Helper()
	requestFixture := validOperationalCapacityUseRequestFixture(t, authorizedAtUnix-20)
	request, err := BuildOperationalCapacityUseRequest(requestFixture.applicationRaw, requestFixture.requestUnix, requestFixture.expiresAtUnix)
	if err != nil {
		t.Fatalf("BuildOperationalCapacityUseRequest: %v", err)
	}
	requestRaw, err := json.Marshal(request)
	if err != nil {
		t.Fatalf("marshal Event149 operational-capacity request: %v", err)
	}
	evidence := OperationalCapacityAuthorizationEvidence{
		SchemaVersion:                      OperationalCapacityAuthorizationEvidenceSchemaVersion,
		Event:                              OperationalCapacityAuthorizationEventNumber,
		ParentEvent:                        OperationalCapacityAuthorizationParentEventNumber,
		Event149RequestDocumentSHA256:      upperSHA256Bytes(requestRaw),
		Event149RequestSHA256:              request.RequestSHA256,
		Event148AdmissionDocumentSHA256:    request.Event148AdmissionDocumentSHA256,
		Event148AdmissionSHA256:            request.Event148AdmissionSHA256,
		Event148AppliedCapacityBytes:       request.RequestedOperationalCapacityBytes,
		PlanningSubjectSHA256:              request.PlanningSubjectSHA256,
		AuthorizationAuthorityID:           "operational-capacity-authority-0001",
		ReviewerID:                         "operational-capacity-reviewer-0001",
		AuthorizedOperationalCapacityBytes: request.RequestedOperationalCapacityBytes,
		AuthorizedAtUnix:                   authorizedAtUnix,
		ExpiresAtUnix:                      authorizedAtUnix + 10,
		Synthetic:                          false,
		Revoked:                            false,
		ReviewComplete:                     true,
		ExactRequestBinding:                true,
		FullRequestedCapacityAuthorization: true,
		AuthorizationDecisionSHA256:        upperSHA256Bytes([]byte("event150-external-authorization-decision")),
		IndependentReviewSHA256:            upperSHA256Bytes([]byte("event150-independent-authorization-review")),
		DevelopmentEvidenceOnly:            true,
		OperationalCapacityUseAuthorized:   false,
		InstallationUseAuthorized:          false,
		RuntimeCapacityClaimed:             false,
		ProductionCapacityAuthorized:       false,
		FilesystemObservationAuthorized:    false,
		FilesystemMutationAuthorized:       false,
		RuntimeActionAuthorized:            false,
		DeletionAuthorized:                 false,
		ProductionScopeIncluded:            false,
		Safety:                             SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	evidence.EvidenceSHA256 = operationalCapacityAuthorizationEvidenceIdentity(evidence)
	return operationalCapacityAuthorizationFixture{
		applicationRaw: requestFixture.applicationRaw,
		request:        request,
		requestRaw:     requestRaw,
		evidence:       evidence,
		admissionUnix:  authorizedAtUnix + 1,
	}
}

func marshalOperationalCapacityAuthorizationEvidence(t *testing.T, evidence OperationalCapacityAuthorizationEvidence) []byte {
	t.Helper()
	raw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatalf("marshal Event150 authorization evidence: %v", err)
	}
	return raw
}

func TestAdmitOperationalCapacityAuthorizationRecordsEvidenceWithoutOperationalUseAuthority(t *testing.T) {
	fixture := validOperationalCapacityAuthorizationFixture(t, 1_805_000_000)
	evidenceRaw := marshalOperationalCapacityAuthorizationEvidence(t, fixture.evidence)
	result, err := AdmitOperationalCapacityAuthorization(fixture.applicationRaw, fixture.requestRaw, evidenceRaw, fixture.admissionUnix)
	if err != nil {
		t.Fatalf("AdmitOperationalCapacityAuthorization: %v", err)
	}
	if result.SchemaVersion != OperationalCapacityAuthorizationAdmissionSchemaVersion || result.Event != OperationalCapacityAuthorizationEventNumber || result.ParentEvent != OperationalCapacityAuthorizationParentEventNumber {
		t.Fatal("unexpected Event150 authorization admission identity")
	}
	if result.Event149RequestDocumentSHA256 != upperSHA256Bytes(fixture.requestRaw) ||
		result.Event149RequestSHA256 != fixture.request.RequestSHA256 ||
		result.Event148AdmissionDocumentSHA256 != fixture.request.Event148AdmissionDocumentSHA256 ||
		result.Event148AdmissionSHA256 != fixture.request.Event148AdmissionSHA256 ||
		result.Event148AppliedCapacityBytes != fixture.request.RequestedOperationalCapacityBytes ||
		result.PlanningSubjectSHA256 != fixture.request.PlanningSubjectSHA256 ||
		result.AuthorizationEvidenceDocumentSHA256 != upperSHA256Bytes(evidenceRaw) {
		t.Fatal("Event150 authorization admission lost exact request/upstream/evidence binding")
	}
	if result.AuthorizedOperationalCapacityBytes != fixture.request.RequestedOperationalCapacityBytes || !result.FreshAuthorizationEvidence || !result.ExactRequestBinding || !result.FullRequestedCapacityAuthorization || !result.IndependentAuthorizationReview || !result.ExternalAuthorizationEvidenceAdmissible || !result.SeparateOperationalCapacityUseGateRequired {
		t.Fatal("Event150 authorization admission lost bounded evidence semantics")
	}
	if result.OperationalCapacityUseAuthorizedByGate || result.CapacityUsableForInstallation || result.RuntimeCapacityClaimed || result.ProductionCapacityAuthorized || result.FilesystemObservationPerformedByGate || result.FilesystemMutationAuthorizedByGate || result.RuntimeActionAuthorizedByGate || result.DeletionAuthorizedByGate {
		t.Fatal("Event150 authorization admission widened operational authority")
	}
	if !result.DevelopmentEvidenceOnly || !result.PlanningOnly || result.ProductionScopeIncluded || safetyBoundaryOpened(result.Safety) {
		t.Fatal("Event150 authorization admission lost development-only boundary")
	}
	if !validUpperSHA256(result.AdmissionSHA256) || result.AdmissionSHA256 != operationalCapacityAuthorizationAdmissionIdentity(result) {
		t.Fatal("Event150 authorization admission semantic identity is invalid")
	}
}

func TestAdmitOperationalCapacityAuthorizationIsDeterministic(t *testing.T) {
	fixture := validOperationalCapacityAuthorizationFixture(t, 1_805_000_100)
	raw := marshalOperationalCapacityAuthorizationEvidence(t, fixture.evidence)
	first, err := AdmitOperationalCapacityAuthorization(fixture.applicationRaw, fixture.requestRaw, raw, fixture.admissionUnix)
	if err != nil {
		t.Fatalf("first admission: %v", err)
	}
	second, err := AdmitOperationalCapacityAuthorization(fixture.applicationRaw, fixture.requestRaw, raw, fixture.admissionUnix)
	if err != nil {
		t.Fatalf("second admission: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("Event150 authorization admission is not deterministic")
	}
}

func TestAdmitOperationalCapacityAuthorizationRejectsSyntheticRevokedPartialExpiredOrNonIndependentEvidence(t *testing.T) {
	fixture := validOperationalCapacityAuthorizationFixture(t, 1_805_000_200)
	cases := []struct {
		name          string
		mutate        func(*OperationalCapacityAuthorizationEvidence)
		admissionUnix int64
	}{
		{name: "synthetic", mutate: func(v *OperationalCapacityAuthorizationEvidence) { v.Synthetic = true }, admissionUnix: fixture.admissionUnix},
		{name: "revoked", mutate: func(v *OperationalCapacityAuthorizationEvidence) { v.Revoked = true }, admissionUnix: fixture.admissionUnix},
		{name: "partial", mutate: func(v *OperationalCapacityAuthorizationEvidence) { v.AuthorizedOperationalCapacityBytes-- }, admissionUnix: fixture.admissionUnix},
		{name: "non-independent", mutate: func(v *OperationalCapacityAuthorizationEvidence) { v.ReviewerID = v.AuthorizationAuthorityID }, admissionUnix: fixture.admissionUnix},
		{name: "expired", mutate: func(v *OperationalCapacityAuthorizationEvidence) {}, admissionUnix: fixture.evidence.ExpiresAtUnix + 1},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := fixture.evidence
			tc.mutate(&candidate)
			candidate.EvidenceSHA256 = operationalCapacityAuthorizationEvidenceIdentity(candidate)
			if _, err := AdmitOperationalCapacityAuthorization(fixture.applicationRaw, fixture.requestRaw, marshalOperationalCapacityAuthorizationEvidence(t, candidate), tc.admissionUnix); err == nil {
				t.Fatalf("%s Event150 authorization evidence was accepted", tc.name)
			}
		})
	}
}

func TestAdmitOperationalCapacityAuthorizationRejectsRequestDriftOrOperationalAuthority(t *testing.T) {
	fixture := validOperationalCapacityAuthorizationFixture(t, 1_805_000_300)
	cases := []struct {
		name   string
		mutate func(*OperationalCapacityUseRequest)
	}{
		{name: "operational-use", mutate: func(v *OperationalCapacityUseRequest) { v.OperationalCapacityUseAuthorizedByGate = true }},
		{name: "installation", mutate: func(v *OperationalCapacityUseRequest) { v.CapacityUsableForInstallation = true }},
		{name: "capacity-drift", mutate: func(v *OperationalCapacityUseRequest) { v.RequestedOperationalCapacityBytes++ }},
		{name: "external-auth-not-required", mutate: func(v *OperationalCapacityUseRequest) { v.ExternalOperationalAuthorizationRequired = false }},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			request := fixture.request
			tc.mutate(&request)
			request.RequestSHA256 = operationalCapacityUseRequestIdentity(request)
			raw, err := json.Marshal(request)
			if err != nil {
				t.Fatalf("marshal drifted Event149 request: %v", err)
			}
			evidence := fixture.evidence
			evidence.Event149RequestDocumentSHA256 = upperSHA256Bytes(raw)
			evidence.Event149RequestSHA256 = request.RequestSHA256
			evidence.Event148AdmissionDocumentSHA256 = request.Event148AdmissionDocumentSHA256
			evidence.Event148AdmissionSHA256 = request.Event148AdmissionSHA256
			evidence.Event148AppliedCapacityBytes = request.RequestedOperationalCapacityBytes
			evidence.AuthorizedOperationalCapacityBytes = request.RequestedOperationalCapacityBytes
			evidence.EvidenceSHA256 = operationalCapacityAuthorizationEvidenceIdentity(evidence)
			if _, err := AdmitOperationalCapacityAuthorization(fixture.applicationRaw, raw, marshalOperationalCapacityAuthorizationEvidence(t, evidence), fixture.admissionUnix); err == nil {
				t.Fatalf("%s Event149 request drift was accepted", tc.name)
			}
		})
	}
}

func TestAdmitOperationalCapacityAuthorizationRejectsSelfConsistentForgedEvent148Chain(t *testing.T) {
	fixture := validOperationalCapacityAuthorizationFixture(t, 1_805_000_350)

	forged := fixture.request
	forged.Event148AdmissionDocumentSHA256 = upperSHA256Bytes([]byte("forged-event148-application-document"))
	forged.Event148AdmissionSHA256 = upperSHA256Bytes([]byte("forged-event148-application-admission"))
	forged.PlanningSubjectSHA256 = upperSHA256Bytes([]byte("forged-event148-planning-subject"))
	forged.RequestedOperationalCapacityBytes++
	forged.RequestSHA256 = operationalCapacityUseRequestIdentity(forged)
	forgedRaw, err := json.Marshal(forged)
	if err != nil {
		t.Fatalf("marshal forged Event149 request: %v", err)
	}

	evidence := fixture.evidence
	evidence.Event149RequestDocumentSHA256 = upperSHA256Bytes(forgedRaw)
	evidence.Event149RequestSHA256 = forged.RequestSHA256
	evidence.Event148AdmissionDocumentSHA256 = forged.Event148AdmissionDocumentSHA256
	evidence.Event148AdmissionSHA256 = forged.Event148AdmissionSHA256
	evidence.Event148AppliedCapacityBytes = forged.RequestedOperationalCapacityBytes
	evidence.PlanningSubjectSHA256 = forged.PlanningSubjectSHA256
	evidence.AuthorizedOperationalCapacityBytes = forged.RequestedOperationalCapacityBytes
	evidence.EvidenceSHA256 = operationalCapacityAuthorizationEvidenceIdentity(evidence)

	if _, err := AdmitOperationalCapacityAuthorization(fixture.applicationRaw, forgedRaw, marshalOperationalCapacityAuthorizationEvidence(t, evidence), fixture.admissionUnix); err == nil {
		t.Fatal("Event150 accepted a self-consistent Event149 request that did not reconstruct from the exact Event148 application")
	}
}

func TestAdmitOperationalCapacityAuthorizationRejectsUnknownFieldsEvidenceReuseAndAuthorityFlags(t *testing.T) {
	fixture := validOperationalCapacityAuthorizationFixture(t, 1_805_000_400)
	evidenceRaw := marshalOperationalCapacityAuthorizationEvidence(t, fixture.evidence)
	var generic map[string]any
	if err := json.Unmarshal(evidenceRaw, &generic); err != nil {
		t.Fatalf("decode generic Event150 evidence: %v", err)
	}
	generic["unexpected_field"] = true
	unknownRaw, err := json.Marshal(generic)
	if err != nil {
		t.Fatalf("marshal unknown-field Event150 evidence: %v", err)
	}
	if _, err := AdmitOperationalCapacityAuthorization(fixture.applicationRaw, fixture.requestRaw, unknownRaw, fixture.admissionUnix); err == nil {
		t.Fatal("Event150 accepted authorization evidence with an unknown field")
	}

	reused := fixture.evidence
	reused.IndependentReviewSHA256 = reused.AuthorizationDecisionSHA256
	reused.EvidenceSHA256 = operationalCapacityAuthorizationEvidenceIdentity(reused)
	if _, err := AdmitOperationalCapacityAuthorization(fixture.applicationRaw, fixture.requestRaw, marshalOperationalCapacityAuthorizationEvidence(t, reused), fixture.admissionUnix); err == nil {
		t.Fatal("Event150 accepted reused authorization/review evidence")
	}

	upstreamReuse := fixture.evidence
	upstreamReuse.AuthorizationDecisionSHA256 = fixture.request.RequestSHA256
	upstreamReuse.EvidenceSHA256 = operationalCapacityAuthorizationEvidenceIdentity(upstreamReuse)
	if _, err := AdmitOperationalCapacityAuthorization(fixture.applicationRaw, fixture.requestRaw, marshalOperationalCapacityAuthorizationEvidence(t, upstreamReuse), fixture.admissionUnix); err == nil {
		t.Fatal("Event150 accepted authorization evidence that reused an upstream request identity")
	}

	overbroad := fixture.evidence
	overbroad.OperationalCapacityUseAuthorized = true
	overbroad.RuntimeActionAuthorized = true
	overbroad.EvidenceSHA256 = operationalCapacityAuthorizationEvidenceIdentity(overbroad)
	if _, err := AdmitOperationalCapacityAuthorization(fixture.applicationRaw, fixture.requestRaw, marshalOperationalCapacityAuthorizationEvidence(t, overbroad), fixture.admissionUnix); err == nil {
		t.Fatal("Event150 accepted evidence granting operational/runtime authority")
	}
}
