package retentionplan

import (
	"encoding/json"
	"strings"
	"testing"
)

func event161ValidInputs(t *testing.T) ([]byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte) {
	t.Helper()
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw := event160ValidInputs(t)
	executionRequest, err := BuildOperationalCapacityExecutionAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, 1_800_000_073, 1_800_000_075)
	if err != nil {
		t.Fatalf("build Event160 execution-authorization request fixture: %v", err)
	}
	executionRequestRaw, err := json.Marshal(executionRequest)
	if err != nil {
		t.Fatalf("marshal Event160 execution-authorization request fixture: %v", err)
	}
	evidence := OperationalCapacityExecutionAuthorizationEvidence{
		SchemaVersion:                            OperationalCapacityExecutionAuthorizationEvidenceSchemaVersion,
		Event:                                    OperationalCapacityExecutionAuthorizationEventNumber,
		ParentEvent:                              OperationalCapacityExecutionAuthorizationParentEventNumber,
		Event160RequestDocumentSHA256:            upperSHA256Bytes(executionRequestRaw),
		Event160RequestSHA256:                    executionRequest.RequestSHA256,
		Event159PlanDocumentSHA256:               executionRequest.Event159PlanDocumentSHA256,
		Event159PlanSHA256:                       executionRequest.Event159PlanSHA256,
		PlanningSubjectSHA256:                    executionRequest.PlanningSubjectSHA256,
		AuthorizedOperationalCapacityBytes:       executionRequest.RequestedOperationalCapacityBytes,
		AuthorizationAuthorityID:                 "operational-execution-authority-001",
		ReviewerID:                               "operational-execution-reviewer-001",
		AuthorizedAtUnix:                         1_800_000_073,
		ExpiresAtUnix:                            1_800_000_075,
		AuthorizationScope:                       OperationalCapacityExecutionAuthorizationBoundedScope,
		ReviewComplete:                           true,
		ExactEvent160RequestBinding:              true,
		FullRequestedCapacityAuthorization:       true,
		BoundedOperationalExecutionAuthorized:    true,
		AuthorizationDecisionSHA256:              strings.Repeat("F", 64),
		IndependentReviewSHA256:                  strings.Repeat("A", 64),
		SeparateOperationalExecutionGateRequired: true,
		DevelopmentEvidenceOnly:                  true,
		Safety:                                   SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	evidence.EvidenceSHA256 = operationalCapacityExecutionAuthorizationEvidenceIdentity(evidence)
	evidenceRaw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatalf("marshal Event161 execution-authorization evidence fixture: %v", err)
	}
	return blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, evidenceRaw
}

func TestAdmitOperationalCapacityExecutionAuthorizationRecordsBoundedAuthorizationWithoutOperationalUse(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, evidenceRaw := event161ValidInputs(t)
	got, err := AdmitOperationalCapacityExecutionAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, evidenceRaw, 1_800_000_074)
	if err != nil {
		t.Fatalf("admit Event161 execution-authorization evidence: %v", err)
	}
	if got.SchemaVersion != OperationalCapacityExecutionAuthorizationAdmissionSchemaVersion || got.Event != 161 || got.ParentEvent != 160 || got.AuthorizedOperationalCapacityBytes == 0 {
		t.Fatal("unexpected Event161 admission identity or accounting")
	}
	if got.Event160RequestDocumentSHA256 != upperSHA256Bytes(executionRequestRaw) || got.ExecutionAuthorizationEvidenceDocumentSHA256 != upperSHA256Bytes(evidenceRaw) || !validUpperSHA256(got.Event159PlanSHA256) || !validUpperSHA256(got.PlanningSubjectSHA256) {
		t.Fatal("Event161 admission did not preserve exact execution-request/evidence bindings")
	}
	if !got.FreshExternalExecutionAuthorizationEvidence || !got.ExactEvent160RequestBinding || !got.ExactEvent159PlanBinding || !got.FullRequestedCapacityAuthorization || !got.IndependentExecutionAuthorizationReview || !got.ExternalExecutionAuthorizationEvidenceAdmissible || !got.BoundedOperationalExecutionAuthorizationRecorded || !got.SeparateOperationalExecutionGateRequired {
		t.Fatal("Event161 admission omitted required fail-closed prerequisites")
	}
	if got.OperationalCapacityUseAuthorizedByGate || got.OperationalCapacityUsePerformedByGate || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event161 admission widened operational authority")
	}
	if !got.DevelopmentEvidenceOnly || !got.PlanningOnly || !validUpperSHA256(got.AdmissionSHA256) || got.AdmissionSHA256 != operationalCapacityExecutionAuthorizationAdmissionIdentity(got) {
		t.Fatal("Event161 admission development identity is invalid")
	}
}

func TestAdmitOperationalCapacityExecutionAuthorizationRejectsInvalidExternalEvidence(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, evidenceRaw := event161ValidInputs(t)
	var base OperationalCapacityExecutionAuthorizationEvidence
	if err := json.Unmarshal(evidenceRaw, &base); err != nil {
		t.Fatal(err)
	}
	cases := map[string]func(*OperationalCapacityExecutionAuthorizationEvidence){
		"synthetic": func(e *OperationalCapacityExecutionAuthorizationEvidence) { e.Synthetic = true },
		"revoked":   func(e *OperationalCapacityExecutionAuthorizationEvidence) { e.Revoked = true },
		"partial": func(e *OperationalCapacityExecutionAuthorizationEvidence) {
			e.FullRequestedCapacityAuthorization = false
		},
		"review-incomplete": func(e *OperationalCapacityExecutionAuthorizationEvidence) { e.ReviewComplete = false },
		"non-independent":   func(e *OperationalCapacityExecutionAuthorizationEvidence) { e.ReviewerID = e.AuthorizationAuthorityID },
		"bounded-execution-missing": func(e *OperationalCapacityExecutionAuthorizationEvidence) {
			e.BoundedOperationalExecutionAuthorized = false
		},
		"direct-use": func(e *OperationalCapacityExecutionAuthorizationEvidence) {
			e.DirectOperationalCapacityUseAuthorized = true
		},
		"separate-gate-lost": func(e *OperationalCapacityExecutionAuthorizationEvidence) {
			e.SeparateOperationalExecutionGateRequired = false
		},
	}
	for name, mutate := range cases {
		t.Run(name, func(t *testing.T) {
			evidence := base
			mutate(&evidence)
			evidence.EvidenceSHA256 = operationalCapacityExecutionAuthorizationEvidenceIdentity(evidence)
			raw, err := json.Marshal(evidence)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := AdmitOperationalCapacityExecutionAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, raw, 1_800_000_074); err == nil {
				t.Fatal("accepted invalid Event161 execution-authorization evidence")
			}
		})
	}
	if _, err := AdmitOperationalCapacityExecutionAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, evidenceRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted expired Event161 execution-authorization evidence")
	}
}

func TestAdmitOperationalCapacityExecutionAuthorizationRejectsForgedRequestUnknownFieldsAndEvidenceReuse(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, evidenceRaw := event161ValidInputs(t)
	var request OperationalCapacityExecutionAuthorizationRequest
	if err := json.Unmarshal(executionRequestRaw, &request); err != nil {
		t.Fatal(err)
	}
	request.RequestedOperationalCapacityBytes++
	request.RequestSHA256 = operationalCapacityExecutionAuthorizationRequestIdentity(request)
	forgedRequestRaw, _ := json.Marshal(request)
	if _, err := AdmitOperationalCapacityExecutionAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, forgedRequestRaw, evidenceRaw, 1_800_000_074); err == nil {
		t.Fatal("accepted self-consistent Event160 request that does not reconstruct from exact upstream evidence")
	}

	var object map[string]any
	if err := json.Unmarshal(evidenceRaw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected_field"] = true
	unknownRaw, _ := json.Marshal(object)
	if _, err := AdmitOperationalCapacityExecutionAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, unknownRaw, 1_800_000_074); err == nil {
		t.Fatal("accepted Event161 execution-authorization evidence with unknown field")
	}

	var evidence OperationalCapacityExecutionAuthorizationEvidence
	if err := json.Unmarshal(evidenceRaw, &evidence); err != nil {
		t.Fatal(err)
	}
	evidence.AuthorizationDecisionSHA256 = evidence.Event160RequestSHA256
	evidence.EvidenceSHA256 = operationalCapacityExecutionAuthorizationEvidenceIdentity(evidence)
	reusedRaw, _ := json.Marshal(evidence)
	if _, err := AdmitOperationalCapacityExecutionAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, reusedRaw, 1_800_000_074); err == nil {
		t.Fatal("accepted Event161 protected upstream evidence reuse")
	}
}
