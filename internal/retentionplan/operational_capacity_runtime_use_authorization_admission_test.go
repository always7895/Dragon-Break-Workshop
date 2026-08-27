package retentionplan

import (
	"encoding/json"
	"strings"
	"testing"
)

type event165Inputs struct {
	blockadeRaw               []byte
	changeRequestRaw          []byte
	decisionEvidenceRaw       []byte
	decisionAdmissionRaw      []byte
	useRequestRaw             []byte
	useAuthorizationEvidence  []byte
	useAuthorizationAdmission []byte
	planRaw                   []byte
	executionRequestRaw       []byte
	executionEvidenceRaw      []byte
	executionAdmissionRaw     []byte
	preflightRaw              []byte
	executionCommitRaw        []byte
	requestRaw                []byte
	evidenceRaw               []byte
}

func event165ValidInputs(t *testing.T) event165Inputs {
	t.Helper()
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, executionCommitRaw := event164ValidInputs(t)
	request, err := BuildOperationalCapacityRuntimeUseAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, executionCommitRaw, 1_800_000_076)
	if err != nil {
		t.Fatalf("build Event164 request fixture: %v", err)
	}
	requestRaw, err := json.Marshal(request)
	if err != nil {
		t.Fatalf("marshal Event164 request fixture: %v", err)
	}
	evidence := OperationalCapacityRuntimeUseAuthorizationEvidence{
		SchemaVersion:                             OperationalCapacityRuntimeUseAuthorizationEvidenceSchemaVersion,
		Event:                                     OperationalCapacityRuntimeUseAuthorizationEventNumber,
		ParentEvent:                               OperationalCapacityRuntimeUseAuthorizationParentEventNumber,
		Event164RequestDocumentSHA256:             upperSHA256Bytes(requestRaw),
		Event164RequestSHA256:                     request.RequestSHA256,
		Event163ExecutionCommitSHA256:             request.Event163ExecutionCommitSHA256,
		Event161AuthorizationAdmissionSHA256:      request.Event161AuthorizationAdmissionSHA256,
		PlanningSubjectSHA256:                     request.PlanningSubjectSHA256,
		AuthorizedOperationalCapacityBytes:        request.BoundedOperationalCapacityBytes,
		AuthorizationAuthorityID:                  "runtime-authorization-authority",
		ReviewerID:                                "runtime-authorization-reviewer",
		AuthorizedAtUnix:                          1_800_000_076,
		ExpiresAtUnix:                             1_800_000_077,
		AuthorizationScope:                        OperationalCapacityRuntimeUseAuthorizationBoundedScope,
		Synthetic:                                 false,
		Revoked:                                   false,
		ReviewComplete:                            true,
		ExactRuntimeUseRequestBinding:             true,
		FullBoundedCapacityAuthorization:          true,
		RuntimeUseAuthorizedAsDevelopmentEvidence: true,
		DirectRuntimeOperationalUseAuthorized:     false,
		AuthorizationDecisionSHA256:               strings.Repeat("A", 64),
		IndependentReviewSHA256:                   strings.Repeat("B", 64),
		SeparateRuntimeOperationalUseGateRequired: true,
		DevelopmentEvidenceOnly:                   true,
		Safety:                                    SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	evidence.EvidenceSHA256 = operationalCapacityRuntimeUseAuthorizationEvidenceIdentity(evidence)
	evidenceRaw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatalf("marshal Event165 evidence fixture: %v", err)
	}
	return event165Inputs{
		blockadeRaw:               blockadeRaw,
		changeRequestRaw:          changeRequestRaw,
		decisionEvidenceRaw:       decisionEvidenceRaw,
		decisionAdmissionRaw:      decisionAdmissionRaw,
		useRequestRaw:             useRequestRaw,
		useAuthorizationEvidence:  useAuthorizationEvidenceRaw,
		useAuthorizationAdmission: useAuthorizationAdmissionRaw,
		planRaw:                   planRaw,
		executionRequestRaw:       executionRequestRaw,
		executionEvidenceRaw:      executionEvidenceRaw,
		executionAdmissionRaw:     executionAdmissionRaw,
		preflightRaw:              preflightRaw,
		executionCommitRaw:        executionCommitRaw,
		requestRaw:                requestRaw,
		evidenceRaw:               evidenceRaw,
	}
}

func admitEvent165(in event165Inputs, evidenceRaw []byte, admissionUnix int64) (OperationalCapacityRuntimeUseAuthorizationAdmission, error) {
	return AdmitOperationalCapacityRuntimeUseAuthorization(in.blockadeRaw, in.changeRequestRaw, in.decisionEvidenceRaw, in.decisionAdmissionRaw, in.useRequestRaw, in.useAuthorizationEvidence, in.useAuthorizationAdmission, in.planRaw, in.executionRequestRaw, in.executionEvidenceRaw, in.executionAdmissionRaw, in.preflightRaw, in.executionCommitRaw, in.requestRaw, evidenceRaw, admissionUnix)
}

func TestAdmitOperationalCapacityRuntimeUseAuthorizationRecordsBoundedAuthorizationWithoutOperationalUse(t *testing.T) {
	in := event165ValidInputs(t)
	got, err := admitEvent165(in, in.evidenceRaw, 1_800_000_076)
	if err != nil {
		t.Fatalf("admit Event165 runtime-use authorization: %v", err)
	}
	if got.SchemaVersion != OperationalCapacityRuntimeUseAuthorizationAdmissionSchemaVersion || got.Event != 165 || got.ParentEvent != 164 || got.AuthorizedOperationalCapacityBytes == 0 {
		t.Fatal("unexpected Event165 admission identity or accounting")
	}
	if got.Event164RequestDocumentSHA256 != upperSHA256Bytes(in.requestRaw) || !got.FreshExternalRuntimeUseAuthorizationEvidence || !got.ExactEvent164RequestBinding || !got.ExactEvent163ExecutionCommitReconstruction || !got.FullBoundedCapacityAuthorization || !got.IndependentRuntimeUseAuthorizationReview || !got.ExternalRuntimeUseAuthorizationEvidenceAdmissible || !got.BoundedRuntimeUseAuthorizationRecorded || !got.SeparateRuntimeOperationalUseGateRequired {
		t.Fatal("Event165 admission omitted required fail-closed evidence")
	}
	if got.DirectRuntimeOperationalUseAuthorizedByGate || got.OperationalCapacityUsePerformedByGate || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event165 admission widened operational authority")
	}
	if !got.DevelopmentEvidenceOnly || !got.PlanningOnly || !validUpperSHA256(got.AdmissionSHA256) || got.AdmissionSHA256 != operationalCapacityRuntimeUseAuthorizationAdmissionIdentity(got) {
		t.Fatal("Event165 admission development identity is invalid")
	}
}

func TestAdmitOperationalCapacityRuntimeUseAuthorizationRejectsSyntheticRevokedPartialExpiredOrNonIndependentEvidence(t *testing.T) {
	in := event165ValidInputs(t)
	var evidence OperationalCapacityRuntimeUseAuthorizationEvidence
	if err := json.Unmarshal(in.evidenceRaw, &evidence); err != nil {
		t.Fatal(err)
	}
	cases := []struct {
		name   string
		mutate func(*OperationalCapacityRuntimeUseAuthorizationEvidence)
		at     int64
	}{
		{name: "synthetic", mutate: func(v *OperationalCapacityRuntimeUseAuthorizationEvidence) { v.Synthetic = true }, at: 1_800_000_076},
		{name: "revoked", mutate: func(v *OperationalCapacityRuntimeUseAuthorizationEvidence) { v.Revoked = true }, at: 1_800_000_076},
		{name: "partial", mutate: func(v *OperationalCapacityRuntimeUseAuthorizationEvidence) { v.AuthorizedOperationalCapacityBytes-- }, at: 1_800_000_076},
		{name: "non-independent", mutate: func(v *OperationalCapacityRuntimeUseAuthorizationEvidence) { v.ReviewerID = v.AuthorizationAuthorityID }, at: 1_800_000_076},
		{name: "expired", mutate: func(v *OperationalCapacityRuntimeUseAuthorizationEvidence) {}, at: 1_800_000_078},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := evidence
			tc.mutate(&candidate)
			candidate.EvidenceSHA256 = operationalCapacityRuntimeUseAuthorizationEvidenceIdentity(candidate)
			raw, err := json.Marshal(candidate)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := admitEvent165(in, raw, tc.at); err == nil {
				t.Fatalf("accepted invalid Event165 evidence case %s", tc.name)
			}
		})
	}
}

func TestAdmitOperationalCapacityRuntimeUseAuthorizationRejectsForgedRequestUnknownFieldsAndEvidenceReuse(t *testing.T) {
	in := event165ValidInputs(t)
	var requestObject map[string]any
	if err := json.Unmarshal(in.requestRaw, &requestObject); err != nil {
		t.Fatal(err)
	}
	requestObject["unexpected_field"] = true
	unknownRequestRaw, err := json.Marshal(requestObject)
	if err != nil {
		t.Fatal(err)
	}
	forgedInputs := in
	forgedInputs.requestRaw = unknownRequestRaw
	if _, err := admitEvent165(forgedInputs, in.evidenceRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted Event164 request with unknown field")
	}

	var request OperationalCapacityRuntimeUseAuthorizationRequest
	if err := json.Unmarshal(in.requestRaw, &request); err != nil {
		t.Fatal(err)
	}
	request.BoundedOperationalCapacityBytes++
	request.RequestSHA256 = operationalCapacityRuntimeUseAuthorizationRequestIdentity(request)
	forgedRequestRaw, err := json.Marshal(request)
	if err != nil {
		t.Fatal(err)
	}
	forgedInputs.requestRaw = forgedRequestRaw
	if _, err := admitEvent165(forgedInputs, in.evidenceRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted self-consistent Event164 request that does not reconstruct from exact upstream evidence")
	}

	var evidence OperationalCapacityRuntimeUseAuthorizationEvidence
	if err := json.Unmarshal(in.evidenceRaw, &evidence); err != nil {
		t.Fatal(err)
	}
	evidence.AuthorizationDecisionSHA256 = request.Event163ExecutionCommitSHA256
	evidence.EvidenceSHA256 = operationalCapacityRuntimeUseAuthorizationEvidenceIdentity(evidence)
	reusedRaw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := admitEvent165(in, reusedRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted Event165 evidence that reuses protected upstream evidence")
	}

	evidence = OperationalCapacityRuntimeUseAuthorizationEvidence{}
	if err := json.Unmarshal(in.evidenceRaw, &evidence); err != nil {
		t.Fatal(err)
	}
	evidence.DirectRuntimeOperationalUseAuthorized = true
	evidence.EvidenceSHA256 = operationalCapacityRuntimeUseAuthorizationEvidenceIdentity(evidence)
	widenedRaw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := admitEvent165(in, widenedRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted Event165 evidence that widens direct runtime operational-use authority")
	}
}
