package retentionplan

import (
	"encoding/json"
	"reflect"
	"testing"
)

type postDeleteEvidenceAdmissionFixture struct {
	ledger        DeferredReclaimLedger
	request       PostDeleteEvidenceRequest
	requestRaw    []byte
	evidence      PostDeleteEvidence
	observedUnix  int64
	admissionUnix int64
}

func validPostDeleteEvidenceAdmissionFixture(t *testing.T, observedUnix int64) postDeleteEvidenceAdmissionFixture {
	t.Helper()
	ledger := validEvent144DeferredReclaimLedgerFixture(t)
	request, err := BuildPostDeleteEvidenceRequest(ledger)
	if err != nil {
		t.Fatalf("BuildPostDeleteEvidenceRequest: %v", err)
	}
	requestRaw, err := json.Marshal(request)
	if err != nil {
		t.Fatalf("marshal post-delete request: %v", err)
	}
	items := make([]PostDeleteEvidenceItem, 0, len(request.Items))
	var measured uint64
	for _, requestItem := range request.Items {
		measured += requestItem.ExpectedReclaimBytes
		items = append(items, PostDeleteEvidenceItem{
			LogicalArtifactID:              requestItem.LogicalArtifactID,
			SourceIdentitySHA256:           requestItem.SourceIdentitySHA256,
			ContentSHA256:                  requestItem.ContentSHA256,
			ExpectedReclaimBytes:           requestItem.ExpectedReclaimBytes,
			MeasuredReclaimBytes:           requestItem.ExpectedReclaimBytes,
			EvidenceKind:                   requestItem.RequiredEvidenceKind,
			AbsenceEvidenceSHA256:          upperSHA256Bytes([]byte("post-delete-absence-evidence-" + requestItem.LogicalArtifactID)),
			ReclaimMeasurementSHA256:       upperSHA256Bytes([]byte("post-delete-reclaim-measurement-" + requestItem.LogicalArtifactID)),
			IndependentReviewSHA256:        upperSHA256Bytes([]byte("post-delete-independent-review-" + requestItem.LogicalArtifactID)),
			ArtifactAbsent:                 true,
			AbsenceObservedExternally:      true,
			ReclaimMeasuredExternally:      true,
			DeletionAuthorizedByEvidence:   false,
			FilesystemMutationAuthorized:   false,
			CapacityCreditAuthorizedByItem: false,
		})
	}
	evidence := PostDeleteEvidence{
		SchemaVersion:                  PostDeleteEvidenceAdmissionEvidenceSchemaVersion,
		Event:                          PostDeleteEvidenceAdmissionEventNumber,
		ParentEvent:                    PostDeleteEvidenceAdmissionParentEventNumber,
		Event145RequestDocumentSHA256:  upperSHA256Bytes(requestRaw),
		Event145RequestSHA256:          request.RequestSHA256,
		ObserverID:                     "postdelete-observer-0001",
		ReviewerID:                     "postdelete-reviewer-0001",
		ObservedAtUnix:                 observedUnix,
		ExpiresAtUnix:                  observedUnix + 30,
		Synthetic:                      false,
		Revoked:                        false,
		ReviewComplete:                 true,
		Items:                          items,
		ItemCount:                      len(items),
		CompleteArtifactCoverage:       true,
		ExactRequestBinding:            true,
		AllArtifactsAbsent:             true,
		AllReclaimMeasurementsExternal: true,
		MeasuredReclaimBytes:           measured,
		CapacityCreditBytes:            0,
		DeletionObservedByGate:         false,
		FilesystemObservationByGate:    false,
		FilesystemMutationByGate:       false,
		CapacityCreditAuthorizedByGate: false,
		DevelopmentEvidenceOnly:        true,
		PlanningOnly:                   true,
		ProductionScopeIncluded:        false,
		Safety: SafetyBoundary{
			DevelopmentOnly: true,
			PlanningOnly:    true,
		},
	}
	evidence.EvidenceSHA256 = postDeleteEvidenceIdentity(evidence)
	return postDeleteEvidenceAdmissionFixture{
		ledger:        ledger,
		request:       request,
		requestRaw:    requestRaw,
		evidence:      evidence,
		observedUnix:  observedUnix,
		admissionUnix: observedUnix + 2,
	}
}

func marshalPostDeleteEvidence(t *testing.T, evidence PostDeleteEvidence) []byte {
	t.Helper()
	raw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatalf("marshal post-delete evidence: %v", err)
	}
	return raw
}

func TestAdmitPostDeleteEvidenceAcceptsExactReviewedEvidenceWithoutCapacityCredit(t *testing.T) {
	fixture := validPostDeleteEvidenceAdmissionFixture(t, 1_801_000_000)
	evidenceRaw := marshalPostDeleteEvidence(t, fixture.evidence)
	admission, err := AdmitPostDeleteEvidence(fixture.ledger, fixture.requestRaw, evidenceRaw, fixture.admissionUnix)
	if err != nil {
		t.Fatalf("AdmitPostDeleteEvidence: %v", err)
	}
	if admission.SchemaVersion != PostDeleteEvidenceAdmissionSchemaVersion || admission.Event != PostDeleteEvidenceAdmissionEventNumber || admission.ParentEvent != PostDeleteEvidenceAdmissionParentEventNumber {
		t.Fatal("unexpected Event146 post-delete evidence admission identity")
	}
	if admission.Event145RequestDocumentSHA256 != upperSHA256Bytes(fixture.requestRaw) || admission.Event145RequestSHA256 != fixture.request.RequestSHA256 || admission.EvidenceDocumentSHA256 != upperSHA256Bytes(evidenceRaw) || admission.EvidenceSHA256 != fixture.evidence.EvidenceSHA256 {
		t.Fatal("Event146 admission lost exact request/evidence binding")
	}
	if admission.ItemCount != fixture.request.ItemCount || admission.ExpectedReclaimBytes != fixture.request.ExpectedReclaimBytes || admission.MeasuredReclaimBytes != fixture.request.ExpectedReclaimBytes || admission.ConfirmedReclaimBytes != fixture.request.ExpectedReclaimBytes {
		t.Fatal("Event146 admission lost measured reclaim accounting")
	}
	if admission.CapacityCreditBytes != 0 || admission.CapacityCreditAuthorizedByGate || admission.DeletionAuthorizedByGate || admission.FilesystemObservationPerformedByGate || admission.FilesystemMutationAuthorizedByGate || safetyBoundaryOpened(admission.Safety) {
		t.Fatal("Event146 admission widened capacity, deletion, observation, or filesystem authority")
	}
	if !admission.FreshEvidence || !admission.CompleteArtifactCoverage || !admission.ExactRequestBinding || !admission.IndependentObserverReviewer || !admission.AllArtifactsAbsent || !admission.ExternalReclaimMeasurementAdmitted || !admission.PostDeleteEvidenceAdmissible || !admission.SeparateCapacitySettlementRequired || !admission.DevelopmentEvidenceOnly || !admission.PlanningOnly || admission.ProductionScopeIncluded {
		t.Fatal("Event146 admission lost fail-closed development evidence semantics")
	}
	if !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != postDeleteEvidenceAdmissionIdentity(admission) {
		t.Fatal("Event146 admission semantic identity is invalid")
	}
}

func TestAdmitPostDeleteEvidenceIsDeterministic(t *testing.T) {
	fixture := validPostDeleteEvidenceAdmissionFixture(t, 1_801_000_100)
	raw := marshalPostDeleteEvidence(t, fixture.evidence)
	first, err := AdmitPostDeleteEvidence(fixture.ledger, fixture.requestRaw, raw, fixture.admissionUnix)
	if err != nil {
		t.Fatalf("first admission: %v", err)
	}
	second, err := AdmitPostDeleteEvidence(fixture.ledger, fixture.requestRaw, raw, fixture.admissionUnix)
	if err != nil {
		t.Fatalf("second admission: %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("Event146 post-delete evidence admission is not deterministic")
	}
}

func TestAdmitPostDeleteEvidenceRejectsSyntheticRevokedNonIndependentOrExpiredEvidence(t *testing.T) {
	fixture := validPostDeleteEvidenceAdmissionFixture(t, 1_801_000_200)
	cases := []struct {
		name          string
		mutate        func(*PostDeleteEvidence)
		admissionUnix int64
	}{
		{name: "synthetic", mutate: func(v *PostDeleteEvidence) { v.Synthetic = true }, admissionUnix: fixture.admissionUnix},
		{name: "revoked", mutate: func(v *PostDeleteEvidence) { v.Revoked = true }, admissionUnix: fixture.admissionUnix},
		{name: "non-independent", mutate: func(v *PostDeleteEvidence) { v.ReviewerID = v.ObserverID }, admissionUnix: fixture.admissionUnix},
		{name: "expired", mutate: func(v *PostDeleteEvidence) {}, admissionUnix: fixture.evidence.ExpiresAtUnix + 1},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := fixture.evidence
			candidate.Items = append([]PostDeleteEvidenceItem(nil), fixture.evidence.Items...)
			tc.mutate(&candidate)
			candidate.EvidenceSHA256 = postDeleteEvidenceIdentity(candidate)
			if _, err := AdmitPostDeleteEvidence(fixture.ledger, fixture.requestRaw, marshalPostDeleteEvidence(t, candidate), tc.admissionUnix); err == nil {
				t.Fatalf("%s Event146 evidence was accepted", tc.name)
			}
		})
	}
}

func TestAdmitPostDeleteEvidenceRejectsPartialCoverageIdentityDriftOverclaimOrAuthorityWidening(t *testing.T) {
	fixture := validPostDeleteEvidenceAdmissionFixture(t, 1_801_000_300)
	cases := []struct {
		name   string
		mutate func(*PostDeleteEvidence)
	}{
		{
			name: "partial-coverage",
			mutate: func(v *PostDeleteEvidence) {
				v.Items = v.Items[:len(v.Items)-1]
				v.ItemCount = len(v.Items)
				var measured uint64
				for _, item := range v.Items {
					measured += item.MeasuredReclaimBytes
				}
				v.MeasuredReclaimBytes = measured
			},
		},
		{
			name: "identity-drift",
			mutate: func(v *PostDeleteEvidence) {
				v.Items[0].ContentSHA256 = differentUpperSHA256(v.Items[0].ContentSHA256)
			},
		},
		{
			name: "overclaim",
			mutate: func(v *PostDeleteEvidence) {
				v.Items[0].MeasuredReclaimBytes = v.Items[0].ExpectedReclaimBytes + 1
				v.MeasuredReclaimBytes++
			},
		},
		{
			name: "evidence-reuse",
			mutate: func(v *PostDeleteEvidence) {
				v.Items[0].ReclaimMeasurementSHA256 = v.Items[0].AbsenceEvidenceSHA256
			},
		},
		{
			name: "capacity-credit-authority",
			mutate: func(v *PostDeleteEvidence) {
				v.CapacityCreditBytes = 1
				v.CapacityCreditAuthorizedByGate = true
			},
		},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := fixture.evidence
			candidate.Items = append([]PostDeleteEvidenceItem(nil), fixture.evidence.Items...)
			tc.mutate(&candidate)
			candidate.EvidenceSHA256 = postDeleteEvidenceIdentity(candidate)
			if _, err := AdmitPostDeleteEvidence(fixture.ledger, fixture.requestRaw, marshalPostDeleteEvidence(t, candidate), fixture.admissionUnix); err == nil {
				t.Fatalf("%s Event146 evidence was accepted", tc.name)
			}
		})
	}
}

func TestAdmitPostDeleteEvidenceRejectsEvent145RequestDrift(t *testing.T) {
	fixture := validPostDeleteEvidenceAdmissionFixture(t, 1_801_000_400)
	request := fixture.request
	request.Items = append([]PostDeleteEvidenceRequestItem(nil), fixture.request.Items...)
	request.Items[0].ContentSHA256 = differentUpperSHA256(request.Items[0].ContentSHA256)
	request.RequestSHA256 = postDeleteEvidenceRequestIdentity(request)
	requestRaw, err := json.Marshal(request)
	if err != nil {
		t.Fatalf("marshal drifted request: %v", err)
	}
	evidence := fixture.evidence
	evidence.Items = append([]PostDeleteEvidenceItem(nil), fixture.evidence.Items...)
	evidence.Event145RequestDocumentSHA256 = upperSHA256Bytes(requestRaw)
	evidence.Event145RequestSHA256 = request.RequestSHA256
	evidence.Items[0].ContentSHA256 = request.Items[0].ContentSHA256
	evidence.EvidenceSHA256 = postDeleteEvidenceIdentity(evidence)
	if _, err := AdmitPostDeleteEvidence(fixture.ledger, requestRaw, marshalPostDeleteEvidence(t, evidence), fixture.admissionUnix); err == nil {
		t.Fatal("Event146 accepted a self-consistent request that drifted from the exact Event144 ledger")
	}
}
