package retentionplan

import (
	"encoding/json"
	"strings"
	"testing"
)

func event153ValidInputs(t *testing.T) ([]byte, []byte, []byte) {
	t.Helper()
	closureRaw := event152ValidClosureFixture(t)
	request, err := BuildOperationalCapacityRenewalRequest(closureRaw, 1010, 60)
	if err != nil {
		t.Fatalf("build Event152 request fixture: %v", err)
	}
	requestRaw, err := json.Marshal(request)
	if err != nil {
		t.Fatalf("marshal Event152 request fixture: %v", err)
	}
	evidence := OperationalCapacityRenewalAuthorizationEvidence{
		SchemaVersion:                      OperationalCapacityRenewalAuthorizationEvidenceSchemaVersion,
		Event:                              OperationalCapacityRenewalAuthorizationEventNumber,
		ParentEvent:                        OperationalCapacityRenewalAuthorizationParentEventNumber,
		Event152RequestDocumentSHA256:      upperSHA256Bytes(requestRaw),
		Event152RequestSHA256:              request.RequestSHA256,
		Event151ClosureDocumentSHA256:      request.Event151ClosureDocumentSHA256,
		Event151ClosureSHA256:              request.Event151ClosureSHA256,
		AuthorizedOperationalCapacityBytes: request.AuthorizedOperationalCapacityBytes,
		PlanningSubjectSHA256:              request.PlanningSubjectSHA256,
		AuthorizationAuthorityID:           "renewal-authority-001",
		ReviewerID:                         "renewal-reviewer-001",
		AuthorizedAtUnix:                   1020,
		ExpiresAtUnix:                      1050,
		ReviewComplete:                     true,
		ExactRenewalRequestBinding:         true,
		FullRequestedCapacityAuthorization: true,
		AuthorizationDecisionSHA256:        strings.Repeat("B", 64),
		IndependentReviewSHA256:            strings.Repeat("C", 64),
		ExplicitPolicyChangeStillRequired:  true,
		DevelopmentEvidenceOnly:            true,
		Safety:                             SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	evidence.EvidenceSHA256 = operationalCapacityRenewalAuthorizationEvidenceIdentity(evidence)
	evidenceRaw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatalf("marshal Event153 evidence fixture: %v", err)
	}
	return closureRaw, requestRaw, evidenceRaw
}

func TestAdmitOperationalCapacityRenewalAuthorizationRecordsEvidenceWithoutOperationalUseAuthority(t *testing.T) {
	closureRaw, requestRaw, evidenceRaw := event153ValidInputs(t)
	got, err := AdmitOperationalCapacityRenewalAuthorization(closureRaw, requestRaw, evidenceRaw, 1030)
	if err != nil {
		t.Fatalf("admit Event153 renewal authorization: %v", err)
	}
	if got.SchemaVersion != OperationalCapacityRenewalAuthorizationAdmissionSchemaVersion || got.Event != 153 || got.ParentEvent != 152 {
		t.Fatal("unexpected Event153 admission identity")
	}
	if got.Event152RequestDocumentSHA256 != upperSHA256Bytes(requestRaw) || got.AuthorizationEvidenceDocumentSHA256 != upperSHA256Bytes(evidenceRaw) || got.AuthorizedOperationalCapacityBytes != 4096 {
		t.Fatal("Event153 admission did not preserve exact evidence accounting")
	}
	if !got.FreshExternalAuthorizationEvidence || !got.ExactRenewalRequestBinding || !got.ExactEvent151ClosureReconstruction || !got.FullRequestedCapacityAuthorization || !got.IndependentAuthorizationReview || !got.ExternalAuthorizationEvidenceAdmissible || !got.ExplicitPolicyChangeStillRequired || !got.SeparateOperationalCapacityUseGateRequired {
		t.Fatal("Event153 admission omitted required fail-closed prerequisites")
	}
	if got.OperationalCapacityUseAuthorizedByGate || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event153 admission widened operational authority")
	}
	if !got.DevelopmentEvidenceOnly || !got.PlanningOnly || !validUpperSHA256(got.AdmissionSHA256) || got.AdmissionSHA256 != operationalCapacityRenewalAuthorizationAdmissionIdentity(got) {
		t.Fatal("Event153 admission development identity is invalid")
	}
}

func TestAdmitOperationalCapacityRenewalAuthorizationIsDeterministic(t *testing.T) {
	closureRaw, requestRaw, evidenceRaw := event153ValidInputs(t)
	first, err := AdmitOperationalCapacityRenewalAuthorization(closureRaw, requestRaw, evidenceRaw, 1030)
	if err != nil {
		t.Fatalf("first admission: %v", err)
	}
	second, err := AdmitOperationalCapacityRenewalAuthorization(closureRaw, requestRaw, evidenceRaw, 1030)
	if err != nil || second != first {
		t.Fatal("Event153 admission is not deterministic")
	}
}

func TestAdmitOperationalCapacityRenewalAuthorizationRejectsSyntheticRevokedPartialExpiredOrNonIndependentEvidence(t *testing.T) {
	closureRaw, requestRaw, evidenceRaw := event153ValidInputs(t)
	var base OperationalCapacityRenewalAuthorizationEvidence
	if err := json.Unmarshal(evidenceRaw, &base); err != nil {
		t.Fatalf("decode evidence fixture: %v", err)
	}
	cases := map[string]func(*OperationalCapacityRenewalAuthorizationEvidence){
		"synthetic":                  func(e *OperationalCapacityRenewalAuthorizationEvidence) { e.Synthetic = true },
		"revoked":                    func(e *OperationalCapacityRenewalAuthorizationEvidence) { e.Revoked = true },
		"partial":                    func(e *OperationalCapacityRenewalAuthorizationEvidence) { e.FullRequestedCapacityAuthorization = false },
		"review-incomplete":          func(e *OperationalCapacityRenewalAuthorizationEvidence) { e.ReviewComplete = false },
		"non-independent":            func(e *OperationalCapacityRenewalAuthorizationEvidence) { e.ReviewerID = e.AuthorizationAuthorityID },
		"policy-change-not-required": func(e *OperationalCapacityRenewalAuthorizationEvidence) { e.ExplicitPolicyChangeStillRequired = false },
		"operational-authority":      func(e *OperationalCapacityRenewalAuthorizationEvidence) { e.OperationalCapacityUseAuthorized = true },
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			evidence := base
			mutate(&evidence)
			evidence.EvidenceSHA256 = operationalCapacityRenewalAuthorizationEvidenceIdentity(evidence)
			raw, err := json.Marshal(evidence)
			if err != nil {
				t.Fatalf("marshal mutated evidence: %v", err)
			}
			if _, err := AdmitOperationalCapacityRenewalAuthorization(closureRaw, requestRaw, raw, 1030); err == nil {
				t.Fatal("accepted invalid Event153 renewal authorization evidence")
			}
		})
	}
	if _, err := AdmitOperationalCapacityRenewalAuthorization(closureRaw, requestRaw, evidenceRaw, 1060); err == nil {
		t.Fatal("accepted expired Event153 renewal authorization evidence")
	}
}

func TestAdmitOperationalCapacityRenewalAuthorizationRejectsForgedUpstreamClosure(t *testing.T) {
	closureRaw, requestRaw, evidenceRaw := event153ValidInputs(t)
	var closure OperationalCapacityDevelopmentClosure
	if err := json.Unmarshal(closureRaw, &closure); err != nil {
		t.Fatalf("decode closure fixture: %v", err)
	}
	closure.PlanningSubjectSHA256 = strings.Repeat("D", 64)
	closure.ClosureSHA256 = operationalCapacityDevelopmentClosureIdentity(closure)
	forgedClosureRaw, err := json.Marshal(closure)
	if err != nil {
		t.Fatalf("marshal forged closure: %v", err)
	}
	if _, err := AdmitOperationalCapacityRenewalAuthorization(forgedClosureRaw, requestRaw, evidenceRaw, 1030); err == nil {
		t.Fatal("accepted Event152 request against a different self-consistent Event151 closure")
	}
}

func TestAdmitOperationalCapacityRenewalAuthorizationRejectsUnknownFieldsEvidenceReuseAndAuthorityFlags(t *testing.T) {
	closureRaw, requestRaw, evidenceRaw := event153ValidInputs(t)
	var doc map[string]any
	if err := json.Unmarshal(evidenceRaw, &doc); err != nil {
		t.Fatalf("decode evidence map: %v", err)
	}
	doc["unexpected_field"] = true
	unknown, err := json.Marshal(doc)
	if err != nil {
		t.Fatalf("marshal unknown-field evidence: %v", err)
	}
	if _, err := AdmitOperationalCapacityRenewalAuthorization(closureRaw, requestRaw, unknown, 1030); err == nil {
		t.Fatal("accepted unknown Event153 evidence field")
	}

	var evidence OperationalCapacityRenewalAuthorizationEvidence
	if err := json.Unmarshal(evidenceRaw, &evidence); err != nil {
		t.Fatalf("decode evidence fixture: %v", err)
	}
	evidence.AuthorizationDecisionSHA256 = evidence.Event152RequestSHA256
	evidence.EvidenceSHA256 = operationalCapacityRenewalAuthorizationEvidenceIdentity(evidence)
	reused, err := json.Marshal(evidence)
	if err != nil {
		t.Fatalf("marshal reused-evidence fixture: %v", err)
	}
	if _, err := AdmitOperationalCapacityRenewalAuthorization(closureRaw, requestRaw, reused, 1030); err == nil {
		t.Fatal("accepted protected upstream evidence reuse")
	}

	var request OperationalCapacityRenewalRequest
	if err := json.Unmarshal(requestRaw, &request); err != nil {
		t.Fatalf("decode request fixture: %v", err)
	}
	request.OperationalCapacityUseAuthorized = true
	request.RequestSHA256 = operationalCapacityRenewalRequestIdentity(request)
	widenedRequestRaw, err := json.Marshal(request)
	if err != nil {
		t.Fatalf("marshal widened request: %v", err)
	}
	if _, err := AdmitOperationalCapacityRenewalAuthorization(closureRaw, widenedRequestRaw, evidenceRaw, 1030); err == nil {
		t.Fatal("accepted Event152 request carrying operational authority")
	}
}
