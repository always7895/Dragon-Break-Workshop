package retentionplan

import (
	"encoding/json"
	"strings"
	"testing"
)

func event158ValidInputs(t *testing.T) ([]byte, []byte, []byte, []byte, []byte, []byte) {
	t.Helper()
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, _, decisionAdmissionRaw := event157ValidInputs(t)
	request, err := BuildOperationalCapacityUseAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, 1_800_000_060, 20)
	if err != nil {
		t.Fatalf("build Event157 request fixture: %v", err)
	}
	requestRaw, err := json.Marshal(request)
	if err != nil {
		t.Fatalf("marshal Event157 request fixture: %v", err)
	}
	evidence := OperationalCapacityUseAuthorizationEvidence{
		SchemaVersion:                              OperationalCapacityUseAuthorizationEvidenceSchemaVersion,
		Event:                                      OperationalCapacityUseAuthorizationEventNumber,
		ParentEvent:                                OperationalCapacityUseAuthorizationParentEventNumber,
		Event157RequestDocumentSHA256:              upperSHA256Bytes(requestRaw),
		Event157RequestSHA256:                      request.RequestSHA256,
		Event156AdmissionDocumentSHA256:            request.Event156AdmissionDocumentSHA256,
		Event156AdmissionSHA256:                    request.Event156AdmissionSHA256,
		PolicyDecisionEvidenceDocumentSHA256:       request.PolicyDecisionEvidenceDocumentSHA256,
		PlanningSubjectSHA256:                      request.PlanningSubjectSHA256,
		AuthorizedOperationalCapacityBytes:         request.AuthorizedOperationalCapacityBytes,
		AuthorizationAuthorityID:                   "operational-use-authority-001",
		ReviewerID:                                 "operational-use-reviewer-001",
		AuthorizedAtUnix:                           1_800_000_065,
		ExpiresAtUnix:                              1_800_000_075,
		AuthorizationScope:                         OperationalCapacityUseAuthorizationBoundedScope,
		ReviewComplete:                             true,
		ExactOperationalUseRequestBinding:          true,
		FullRequestedCapacityAuthorization:         true,
		BoundedOperationalCapacityUseAuthorized:    true,
		AuthorizationDecisionSHA256:                strings.Repeat("D", 64),
		IndependentReviewSHA256:                    strings.Repeat("E", 64),
		SeparateOperationalCapacityUseGateRequired: true,
		DevelopmentEvidenceOnly:                    true,
		Safety:                                     SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	evidence.EvidenceSHA256 = operationalCapacityUseAuthorizationEvidenceIdentity(evidence)
	evidenceRaw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatalf("marshal Event158 authorization evidence fixture: %v", err)
	}
	return blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw
}

func TestAdmitOperationalCapacityUseAuthorizationRecordsBoundedAuthorizationWithoutOperationalUse(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw := event158ValidInputs(t)
	got, err := AdmitOperationalCapacityUseAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, 1_800_000_070)
	if err != nil {
		t.Fatalf("admit Event158 operational-use authorization evidence: %v", err)
	}
	if got.SchemaVersion != OperationalCapacityUseAuthorizationAdmissionSchemaVersion || got.Event != 158 || got.ParentEvent != 157 {
		t.Fatal("unexpected Event158 admission identity")
	}
	if got.Event157RequestDocumentSHA256 != upperSHA256Bytes(requestRaw) || got.AuthorizationEvidenceDocumentSHA256 != upperSHA256Bytes(evidenceRaw) || got.AuthorizedOperationalCapacityBytes == 0 {
		t.Fatal("Event158 admission did not preserve exact request/evidence accounting")
	}
	if !got.FreshExternalOperationalUseAuthorizationEvidence || !got.ExactEvent157RequestBinding || !got.ExactEvent156PolicyDecisionReconstruction || !got.FullRequestedCapacityAuthorization || !got.IndependentOperationalAuthorizationReview || !got.ExternalOperationalUseAuthorizationEvidenceAdmissible || !got.BoundedOperationalCapacityUseAuthorizationRecorded || !got.SeparateOperationalCapacityUseGateRequired {
		t.Fatal("Event158 admission omitted required fail-closed prerequisites")
	}
	if got.DirectOperationalCapacityUseAuthorizedByGate || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event158 admission widened operational authority")
	}
	if !got.DevelopmentEvidenceOnly || !got.PlanningOnly || !validUpperSHA256(got.AdmissionSHA256) || got.AdmissionSHA256 != operationalCapacityUseAuthorizationAdmissionIdentity(got) {
		t.Fatal("Event158 admission development identity is invalid")
	}
}

func TestAdmitOperationalCapacityUseAuthorizationRejectsSyntheticRevokedPartialExpiredOrNonIndependentEvidence(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw := event158ValidInputs(t)
	var base OperationalCapacityUseAuthorizationEvidence
	if err := json.Unmarshal(evidenceRaw, &base); err != nil {
		t.Fatal(err)
	}
	cases := map[string]func(*OperationalCapacityUseAuthorizationEvidence){
		"synthetic":         func(e *OperationalCapacityUseAuthorizationEvidence) { e.Synthetic = true },
		"revoked":           func(e *OperationalCapacityUseAuthorizationEvidence) { e.Revoked = true },
		"partial":           func(e *OperationalCapacityUseAuthorizationEvidence) { e.FullRequestedCapacityAuthorization = false },
		"review-incomplete": func(e *OperationalCapacityUseAuthorizationEvidence) { e.ReviewComplete = false },
		"non-independent":   func(e *OperationalCapacityUseAuthorizationEvidence) { e.ReviewerID = e.AuthorizationAuthorityID },
		"bounded-use-missing": func(e *OperationalCapacityUseAuthorizationEvidence) {
			e.BoundedOperationalCapacityUseAuthorized = false
		},
		"direct-use": func(e *OperationalCapacityUseAuthorizationEvidence) { e.DirectOperationalCapacityUseAuthorized = true },
		"separate-gate-lost": func(e *OperationalCapacityUseAuthorizationEvidence) {
			e.SeparateOperationalCapacityUseGateRequired = false
		},
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			evidence := base
			mutate(&evidence)
			evidence.EvidenceSHA256 = operationalCapacityUseAuthorizationEvidenceIdentity(evidence)
			raw, err := json.Marshal(evidence)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := AdmitOperationalCapacityUseAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, raw, 1_800_000_070); err == nil {
				t.Fatal("accepted invalid Event158 authorization evidence")
			}
		})
	}
	if _, err := AdmitOperationalCapacityUseAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted expired Event158 authorization evidence")
	}
}

func TestAdmitOperationalCapacityUseAuthorizationRejectsForgedRequestUnknownFieldsAndEvidenceReuse(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw := event158ValidInputs(t)
	var request OperationalCapacityUseAuthorizationRequest
	if err := json.Unmarshal(requestRaw, &request); err != nil {
		t.Fatal(err)
	}
	request.AuthorizedOperationalCapacityBytes++
	request.RequestSHA256 = operationalCapacityUseAuthorizationRequestIdentity(request)
	forgedRequestRaw, _ := json.Marshal(request)
	if _, err := AdmitOperationalCapacityUseAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, forgedRequestRaw, evidenceRaw, 1_800_000_070); err == nil {
		t.Fatal("accepted self-consistent Event157 request that does not reconstruct from exact upstream evidence")
	}

	var object map[string]any
	if err := json.Unmarshal(evidenceRaw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected_field"] = true
	unknownRaw, _ := json.Marshal(object)
	if _, err := AdmitOperationalCapacityUseAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, unknownRaw, 1_800_000_070); err == nil {
		t.Fatal("accepted Event158 authorization evidence with unknown field")
	}

	var evidence OperationalCapacityUseAuthorizationEvidence
	if err := json.Unmarshal(evidenceRaw, &evidence); err != nil {
		t.Fatal(err)
	}
	evidence.AuthorizationDecisionSHA256 = evidence.Event157RequestSHA256
	evidence.EvidenceSHA256 = operationalCapacityUseAuthorizationEvidenceIdentity(evidence)
	reusedRaw, _ := json.Marshal(evidence)
	if _, err := AdmitOperationalCapacityUseAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, reusedRaw, 1_800_000_070); err == nil {
		t.Fatal("accepted Event158 protected upstream evidence reuse")
	}
}
