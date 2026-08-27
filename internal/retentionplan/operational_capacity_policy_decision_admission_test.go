package retentionplan

import (
	"encoding/json"
	"strings"
	"testing"
)

func event156ValidFixture(t *testing.T) ([]byte, OperationalCapacityPolicyChangeRequest, []byte, OperationalCapacityPolicyDecisionEvidence) {
	t.Helper()
	blockade := event155ValidBlockadeFixture()
	blockadeRaw, err := json.Marshal(blockade)
	if err != nil {
		t.Fatal(err)
	}
	request, err := BuildOperationalCapacityPolicyChangeRequest(blockadeRaw, 1_800_000_000, 100)
	if err != nil {
		t.Fatalf("build Event155 request fixture: %v", err)
	}
	requestRaw, err := json.Marshal(request)
	if err != nil {
		t.Fatal(err)
	}
	evidence := OperationalCapacityPolicyDecisionEvidence{
		SchemaVersion:                                  OperationalCapacityPolicyDecisionEvidenceSchemaVersion,
		Event:                                          OperationalCapacityPolicyDecisionEventNumber,
		ParentEvent:                                    OperationalCapacityPolicyDecisionParentEventNumber,
		Event155RequestDocumentSHA256:                  upperSHA256Bytes(requestRaw),
		Event155RequestSHA256:                          request.RequestSHA256,
		Event154BlockadeDocumentSHA256:                 request.Event154BlockadeDocumentSHA256,
		Event154BlockadeSHA256:                         request.Event154BlockadeSHA256,
		PlanningSubjectSHA256:                          request.PlanningSubjectSHA256,
		AuthorizedOperationalCapacityBytes:             request.AuthorizedOperationalCapacityBytes,
		RequestedPolicyScope:                           request.RequestedPolicyScope,
		PolicyAuthorityID:                              "policy-authority-156",
		ReviewerID:                                     "policy-reviewer-156",
		DecidedAtUnix:                                  1_800_000_010,
		ExpiresAtUnix:                                  1_800_000_090,
		Synthetic:                                      false,
		Revoked:                                        false,
		ReviewComplete:                                 true,
		ExactPolicyChangeRequestBinding:                true,
		FutureBoundedGateEligibilityApproved:           true,
		FreshOperationalUseAuthorizationStillRequired: true,
		IndependentOperationalAuthorizationReview:      true,
		SeparateOperationalCapacityUseGateRequired:     true,
		DecisionEvidenceSHA256:                         strings.Repeat("D", 64),
		IndependentReviewSHA256:                        strings.Repeat("E", 64),
		DevelopmentEvidenceOnly:                        true,
		PolicyChangeApplied:                            false,
		OperationalCapacityUseAuthorized:               false,
		InstallationUseAuthorized:                      false,
		RuntimeCapacityClaimed:                         false,
		ProductionCapacityAuthorized:                   false,
		FilesystemObservationAuthorized:                false,
		FilesystemMutationAuthorized:                   false,
		RuntimeActionAuthorized:                        false,
		DeletionAuthorized:                             false,
		ProductionScopeIncluded:                        false,
		Safety:                                         SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	evidence.EvidenceSHA256 = operationalCapacityPolicyDecisionEvidenceIdentity(evidence)
	evidenceRaw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatal(err)
	}
	return blockadeRaw, request, evidenceRaw, evidence
}

func TestAdmitOperationalCapacityPolicyDecisionAcceptsExactReviewedEvidenceWithoutOperationalAuthority(t *testing.T) {
	blockadeRaw, request, evidenceRaw, evidence := event156ValidFixture(t)
	requestRaw, _ := json.Marshal(request)
	admission, err := AdmitOperationalCapacityPolicyDecision(blockadeRaw, requestRaw, evidenceRaw, 1_800_000_050)
	if err != nil {
		t.Fatalf("admit Event156 policy decision: %v", err)
	}
	if admission.SchemaVersion != OperationalCapacityPolicyDecisionAdmissionSchemaVersion || admission.Event != 156 || admission.ParentEvent != 155 {
		t.Fatal("unexpected Event156 admission identity")
	}
	if admission.Event155RequestDocumentSHA256 != upperSHA256Bytes(requestRaw) || admission.Event155RequestSHA256 != request.RequestSHA256 || admission.Event154BlockadeDocumentSHA256 != request.Event154BlockadeDocumentSHA256 || admission.Event154BlockadeSHA256 != request.Event154BlockadeSHA256 || admission.PlanningSubjectSHA256 != request.PlanningSubjectSHA256 || admission.AuthorizedOperationalCapacityBytes != request.AuthorizedOperationalCapacityBytes || admission.RequestedPolicyScope != request.RequestedPolicyScope {
		t.Fatal("Event156 admission did not preserve exact request accounting")
	}
	if admission.PolicyDecisionEvidenceDocumentSHA256 != upperSHA256Bytes(evidenceRaw) || admission.DecisionEvidenceSHA256 != evidence.DecisionEvidenceSHA256 || admission.IndependentReviewSHA256 != evidence.IndependentReviewSHA256 || admission.PolicyAuthorityID != evidence.PolicyAuthorityID || admission.ReviewerID != evidence.ReviewerID {
		t.Fatal("Event156 admission did not preserve policy-decision provenance")
	}
	if !admission.ExactEvent155RequestReconstruction || !admission.ExactPolicyDecisionEvidenceBinding || !admission.IndependentPolicyDecisionReview || !admission.ExternalPolicyDecisionEvidenceAdmissible || !admission.FutureBoundedGateEligibilityDecisionRecorded || !admission.FreshOperationalUseAuthorizationStillRequired || !admission.IndependentOperationalAuthorizationReview || !admission.SeparateOperationalCapacityUseGateRequired {
		t.Fatal("Event156 admission prerequisites are incomplete")
	}
	if admission.PolicyChangeAppliedByGate || admission.OperationalCapacityUseAuthorizedByGate || admission.CapacityUsableForInstallation || admission.RuntimeCapacityClaimed || admission.ProductionCapacityAuthorized || admission.FilesystemObservationPerformedByGate || admission.FilesystemMutationAuthorizedByGate || admission.RuntimeActionAuthorizedByGate || admission.DeletionAuthorizedByGate || admission.ProductionScopeIncluded || safetyBoundaryOpened(admission.Safety) {
		t.Fatal("Event156 admission widened operational authority")
	}
	if !admission.DevelopmentEvidenceOnly || !admission.PlanningOnly || admission.AdmissionSHA256 != operationalCapacityPolicyDecisionAdmissionIdentity(admission) {
		t.Fatal("Event156 admission development or semantic identity boundary is invalid")
	}
}

func TestAdmitOperationalCapacityPolicyDecisionRejectsForgedRequestAndEvidenceReuse(t *testing.T) {
	blockadeRaw, request, evidenceRaw, _ := event156ValidFixture(t)
	request.AuthorizedOperationalCapacityBytes++
	request.RequestSHA256 = operationalCapacityPolicyChangeRequestIdentity(request)
	requestRaw, _ := json.Marshal(request)
	if _, err := AdmitOperationalCapacityPolicyDecision(blockadeRaw, requestRaw, evidenceRaw, 1_800_000_050); err == nil {
		t.Fatal("accepted a self-consistent Event155 request that does not reconstruct from Event154")
	}

	blockadeRaw, request, _, evidence := event156ValidFixture(t)
	requestRaw, _ = json.Marshal(request)
	evidence.DecisionEvidenceSHA256 = request.RequestSHA256
	evidence.EvidenceSHA256 = operationalCapacityPolicyDecisionEvidenceIdentity(evidence)
	evidenceRaw, _ = json.Marshal(evidence)
	if _, err := AdmitOperationalCapacityPolicyDecision(blockadeRaw, requestRaw, evidenceRaw, 1_800_000_050); err == nil {
		t.Fatal("accepted policy-decision evidence that reuses protected upstream evidence")
	}
}

func TestAdmitOperationalCapacityPolicyDecisionRejectsUnknownFieldsFreshnessAndAuthorityWidening(t *testing.T) {
	blockadeRaw, request, evidenceRaw, evidence := event156ValidFixture(t)
	requestRaw, _ := json.Marshal(request)
	var object map[string]any
	if err := json.Unmarshal(evidenceRaw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected"] = true
	withUnknown, _ := json.Marshal(object)
	if _, err := AdmitOperationalCapacityPolicyDecision(blockadeRaw, requestRaw, withUnknown, 1_800_000_050); err == nil {
		t.Fatal("accepted Event156 policy-decision evidence with an unknown field")
	}

	evidence.ExpiresAtUnix = request.ExpiresUnix + 1
	evidence.EvidenceSHA256 = operationalCapacityPolicyDecisionEvidenceIdentity(evidence)
	evidenceRaw, _ = json.Marshal(evidence)
	if _, err := AdmitOperationalCapacityPolicyDecision(blockadeRaw, requestRaw, evidenceRaw, 1_800_000_050); err == nil {
		t.Fatal("accepted Event156 policy-decision evidence outside the Event155 request window")
	}

	_, _, _, evidence = event156ValidFixture(t)
	evidence.OperationalCapacityUseAuthorized = true
	evidence.EvidenceSHA256 = operationalCapacityPolicyDecisionEvidenceIdentity(evidence)
	evidenceRaw, _ = json.Marshal(evidence)
	if _, err := AdmitOperationalCapacityPolicyDecision(blockadeRaw, requestRaw, evidenceRaw, 1_800_000_050); err == nil {
		t.Fatal("accepted Event156 policy-decision evidence that widened operational authority")
	}
}
