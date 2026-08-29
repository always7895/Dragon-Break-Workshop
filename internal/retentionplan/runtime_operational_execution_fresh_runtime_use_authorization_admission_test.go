package retentionplan

import (
	"encoding/json"
	"strings"
	"testing"
)

type event173AuthorizationAdmissionInputs struct {
	policyChangeRequestRaw []byte
	reviewRaw              []byte
	decisionRaw            []byte
	requestRaw             []byte
	evidenceRaw            []byte
}

func event173AuthorizationAdmissionLogicOnlyFixture(t *testing.T) event173AuthorizationAdmissionInputs {
	t.Helper()
	policyChangeRequestRaw, reviewRaw, decisionRaw := event172ValidLineage(t)
	request, err := BuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest(policyChangeRequestRaw, reviewRaw, decisionRaw, 1_800_000_170, 30)
	if err != nil {
		t.Fatalf("build Event172 request fixture: %v", err)
	}
	requestRaw, err := json.Marshal(request)
	if err != nil {
		t.Fatalf("marshal Event172 request fixture: %v", err)
	}
	// This object is a unit-test logic fixture only. It exercises the branch that
	// would accept genuinely external, non-synthetic evidence, but it is never
	// stored or asserted as real project authorization evidence.
	evidence := RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence{
		SchemaVersion:                                             RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidenceSchemaVersion,
		Event:                                                     RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEventNumber,
		ParentEvent:                                               RuntimeOperationalExecutionFreshRuntimeUseAuthorizationParentEvent,
		Event172RequestDocumentSHA256:                             upperSHA256Bytes(requestRaw),
		Event172RequestSHA256:                                     request.RequestSHA256,
		Event171PolicyDecisionSHA256:                              request.Event171PolicyDecisionSHA256,
		Event170ReviewSHA256:                                      request.Event170ReviewSHA256,
		Event169PolicyChangeRequestSHA256:                         request.Event169PolicyChangeRequestSHA256,
		PlanningSubjectSHA256:                                     request.PlanningSubjectSHA256,
		AuthorizedOperationalCapacityBytes:                       request.BoundedOperationalCapacityBytes,
		AuthorizationAuthorityID:                                 "runtime-authorization-authority",
		ReviewerID:                                                "runtime-authorization-reviewer",
		AuthorizedAtUnix:                                          1_800_000_171,
		ExpiresAtUnix:                                             1_800_000_190,
		AuthorizationScope:                                       RuntimeOperationalExecutionFreshRuntimeUseAuthorizationBoundedScope,
		Synthetic:                                                 false,
		Revoked:                                                   false,
		ReviewComplete:                                            true,
		ExactEvent172RequestBinding:                               true,
		FullBoundedCapacityAuthorization:                          true,
		RuntimeOperationalExecutionEligibilityAsDevelopmentEvidence: true,
		DirectRuntimeOperationalExecutionAuthorized:               false,
		AuthorizationDecisionSHA256:                               strings.Repeat("A", 64),
		IndependentReviewSHA256:                                   strings.Repeat("B", 64),
		SeparateRuntimeOperationalExecutionGateRequired:           true,
		DevelopmentEvidenceOnly:                                   true,
		Safety:                                                    SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	evidence.EvidenceSHA256 = runtimeOperationalExecutionFreshRuntimeUseAuthorizationEvidenceIdentity(evidence)
	evidenceRaw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatalf("marshal Event173 authorization evidence logic fixture: %v", err)
	}
	return event173AuthorizationAdmissionInputs{
		policyChangeRequestRaw: policyChangeRequestRaw,
		reviewRaw:              reviewRaw,
		decisionRaw:            decisionRaw,
		requestRaw:             requestRaw,
		evidenceRaw:            evidenceRaw,
	}
}

func admitEvent173Authorization(in event173AuthorizationAdmissionInputs, requestRaw, evidenceRaw []byte, admissionUnix int64) (RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission, error) {
	return AdmitRuntimeOperationalExecutionFreshRuntimeUseAuthorization(in.policyChangeRequestRaw, in.reviewRaw, in.decisionRaw, requestRaw, evidenceRaw, admissionUnix)
}

func TestAdmitRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRecordsOnlyBoundedDevelopmentEligibility(t *testing.T) {
	in := event173AuthorizationAdmissionLogicOnlyFixture(t)
	got, err := admitEvent173Authorization(in, in.requestRaw, in.evidenceRaw, 1_800_000_180)
	if err != nil {
		t.Fatalf("admit Event173 authorization logic fixture: %v", err)
	}
	if got.SchemaVersion != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmissionSchemaVersion || got.Event != 173 || got.ParentEvent != 172 || got.AuthorizedOperationalCapacityBytes == 0 {
		t.Fatal("unexpected Event173 admission identity or accounting")
	}
	if got.Event172RequestDocumentSHA256 != upperSHA256Bytes(in.requestRaw) || !got.FreshExternalRuntimeUseAuthorizationEvidence || !got.ExactEvent172RequestBinding || !got.ExactEvent170And171Reconstruction || !got.FullBoundedCapacityAuthorization || !got.IndependentRuntimeUseAuthorizationReview || !got.ExternalRuntimeUseAuthorizationEvidenceAdmissible || !got.RuntimeOperationalExecutionEligibilityRecorded || !got.SeparateRuntimeOperationalExecutionGateRequired {
		t.Fatal("Event173 admission omitted required fail-closed evidence")
	}
	if got.DirectRuntimeOperationalExecutionAuthorizedByGate || got.RuntimeOperationalExecutionPerformedByGate || got.OperationalCapacityConsumedByGate || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event173 admission widened runtime authority")
	}
	if !got.DevelopmentEvidenceOnly || !got.PlanningOnly || !validUpperSHA256(got.AdmissionSHA256) || got.AdmissionSHA256 != runtimeOperationalExecutionFreshRuntimeUseAuthorizationAdmissionIdentity(got) {
		t.Fatal("Event173 admission development identity is invalid")
	}
}

func TestAdmitRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRejectsSyntheticRevokedPartialExpiredOrNonIndependentEvidence(t *testing.T) {
	in := event173AuthorizationAdmissionLogicOnlyFixture(t)
	var evidence RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence
	if err := json.Unmarshal(in.evidenceRaw, &evidence); err != nil {
		t.Fatal(err)
	}
	cases := []struct {
		name   string
		mutate func(*RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence)
		at     int64
	}{
		{name: "synthetic", mutate: func(v *RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence) { v.Synthetic = true }, at: 1_800_000_180},
		{name: "revoked", mutate: func(v *RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence) { v.Revoked = true }, at: 1_800_000_180},
		{name: "partial", mutate: func(v *RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence) { v.AuthorizedOperationalCapacityBytes-- }, at: 1_800_000_180},
		{name: "non-independent", mutate: func(v *RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence) { v.ReviewerID = v.AuthorizationAuthorityID }, at: 1_800_000_180},
		{name: "expired", mutate: func(v *RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence) {}, at: 1_800_000_191},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			candidate := evidence
			tc.mutate(&candidate)
			candidate.EvidenceSHA256 = runtimeOperationalExecutionFreshRuntimeUseAuthorizationEvidenceIdentity(candidate)
			raw, err := json.Marshal(candidate)
			if err != nil {
				t.Fatal(err)
			}
			if _, err := admitEvent173Authorization(in, in.requestRaw, raw, tc.at); err == nil {
				t.Fatalf("accepted invalid Event173 evidence case %s", tc.name)
			}
		})
	}
}

func TestAdmitRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRejectsForgedRequestUnknownFieldsAndEvidenceReuse(t *testing.T) {
	in := event173AuthorizationAdmissionLogicOnlyFixture(t)
	var requestObject map[string]any
	if err := json.Unmarshal(in.requestRaw, &requestObject); err != nil {
		t.Fatal(err)
	}
	requestObject["unexpected_field"] = true
	unknownRequestRaw, err := json.Marshal(requestObject)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := admitEvent173Authorization(in, unknownRequestRaw, in.evidenceRaw, 1_800_000_180); err == nil {
		t.Fatal("accepted Event172 request with unknown field")
	}

	var request RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest
	if err := json.Unmarshal(in.requestRaw, &request); err != nil {
		t.Fatal(err)
	}
	request.BoundedOperationalCapacityBytes++
	request.RequestSHA256 = runtimeOperationalExecutionFreshRuntimeUseAuthorizationRequestIdentity(request)
	forgedRequestRaw, err := json.Marshal(request)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := admitEvent173Authorization(in, forgedRequestRaw, in.evidenceRaw, 1_800_000_180); err == nil {
		t.Fatal("accepted self-consistent Event172 request that does not reconstruct from exact upstream evidence")
	}

	var evidence RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence
	if err := json.Unmarshal(in.evidenceRaw, &evidence); err != nil {
		t.Fatal(err)
	}
	evidence.AuthorizationDecisionSHA256 = request.Event171PolicyDecisionSHA256
	evidence.EvidenceSHA256 = runtimeOperationalExecutionFreshRuntimeUseAuthorizationEvidenceIdentity(evidence)
	reusedRaw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := admitEvent173Authorization(in, in.requestRaw, reusedRaw, 1_800_000_180); err == nil {
		t.Fatal("accepted Event173 evidence that reuses protected upstream evidence")
	}

	evidence = RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence{}
	if err := json.Unmarshal(in.evidenceRaw, &evidence); err != nil {
		t.Fatal(err)
	}
	evidence.DirectRuntimeOperationalExecutionAuthorized = true
	evidence.EvidenceSHA256 = runtimeOperationalExecutionFreshRuntimeUseAuthorizationEvidenceIdentity(evidence)
	widenedRaw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := admitEvent173Authorization(in, in.requestRaw, widenedRaw, 1_800_000_180); err == nil {
		t.Fatal("accepted Event173 evidence that widens direct runtime execution authority")
	}
}
