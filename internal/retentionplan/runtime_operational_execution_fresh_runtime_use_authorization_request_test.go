package retentionplan

import (
	"encoding/json"
	"math"
	"testing"
)

func event172ValidLineage(t *testing.T) ([]byte, []byte, []byte) {
	t.Helper()
	policyChangeRequestRaw := event170V3CanonicalRequest(t)
	review, err := BuildRuntimeOperationalExecutionPolicyChangeReview(policyChangeRequestRaw, 1_800_000_130)
	if err != nil {
		t.Fatalf("build Event170 review fixture: %v", err)
	}
	reviewRaw, err := json.Marshal(review)
	if err != nil {
		t.Fatalf("marshal Event170 review fixture: %v", err)
	}
	decision, err := BuildRuntimeOperationalExecutionPolicyDecision(reviewRaw, 1_800_000_140)
	if err != nil {
		t.Fatalf("build Event171 decision fixture: %v", err)
	}
	decisionRaw, err := json.Marshal(decision)
	if err != nil {
		t.Fatalf("marshal Event171 decision fixture: %v", err)
	}
	return policyChangeRequestRaw, reviewRaw, decisionRaw
}

func TestBuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestRecordsOnlyFreshAuthorizationRequest(t *testing.T) {
	policyChangeRequestRaw, reviewRaw, decisionRaw := event172ValidLineage(t)
	request, err := BuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest(policyChangeRequestRaw, reviewRaw, decisionRaw, 1_800_000_170, 30)
	if err != nil {
		t.Fatalf("build Event172 fresh runtime-use authorization request: %v", err)
	}
	if request.SchemaVersion != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestSchemaVersion || request.Event != 172 || request.ParentEvent != 171 || request.BoundedOperationalCapacityBytes == 0 {
		t.Fatal("unexpected Event172 request identity or accounting")
	}
	if request.Event171PolicyDecisionDocumentSHA256 != upperSHA256Bytes(decisionRaw) || !validUpperSHA256(request.Event171PolicyDecisionSHA256) || !validUpperSHA256(request.Event170ReviewSHA256) || !validUpperSHA256(request.Event169PolicyChangeRequestSHA256) || !validUpperSHA256(request.PlanningSubjectSHA256) {
		t.Fatal("Event172 request did not preserve exact predecessor bindings")
	}
	if request.DecisionUnix != 1_800_000_140 || request.RequestedAtUnix != 1_800_000_170 || request.RequestExpiresAtUnix != 1_800_000_200 || request.DecidedPolicyScope != RuntimeOperationalExecutionPolicyRequestedScope || request.DecisionOutcome != RuntimeOperationalExecutionPolicyDecisionOutcome {
		t.Fatal("Event172 request timing, scope, or decision outcome drifted")
	}
	if !request.ExactEvent170ReviewReconstruction || !request.ExactEvent171PolicyDecisionReconstruction || !request.FutureRuntimeOperationalExecutionGateEligibilityApproved || request.UpstreamRuntimeUseAuthorizationReused || !request.FreshExternalRuntimeUseAuthorizationRequired || !request.IndependentRuntimeUseAuthorizationReviewRequired || !request.SeparateRuntimeUseAuthorizationAdmissionGateRequired || !request.SeparateRuntimeOperationalExecutionGateRequired {
		t.Fatal("Event172 fail-closed authorization-request prerequisites are incomplete")
	}
	if request.RuntimeOperationalExecutionAuthorized || request.RuntimeOperationalExecutionPerformed || request.OperationalCapacityConsumed || request.CapacityUsableForInstallation || request.RuntimeCapacityClaimed || request.ProductionCapacityAuthorized || request.FilesystemObservationPerformedByGate || request.FilesystemMutationAuthorizedByGate || request.RuntimeActionAuthorizedByGate || request.DeletionAuthorizedByGate || request.ProductionScopeIncluded || safetyBoundaryOpened(request.Safety) {
		t.Fatal("Event172 request widened runtime operational authority")
	}
	if !request.DevelopmentEvidenceOnly || !request.PlanningOnly || !validUpperSHA256(request.RequestSHA256) || request.RequestSHA256 != runtimeOperationalExecutionFreshRuntimeUseAuthorizationRequestIdentity(request) {
		t.Fatal("Event172 request development identity is invalid")
	}
}

func TestBuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestRejectsDriftedOrWidenedLineage(t *testing.T) {
	policyChangeRequestRaw, reviewRaw, decisionRaw := event172ValidLineage(t)
	var decision RuntimeOperationalExecutionPolicyDecision
	if err := json.Unmarshal(decisionRaw, &decision); err != nil {
		t.Fatal(err)
	}
	decision.RuntimeOperationalExecutionAuthorized = true
	decision.DecisionSHA256 = runtimeOperationalExecutionPolicyDecisionIdentity(decision)
	widenedDecisionRaw, _ := json.Marshal(decision)
	if _, err := BuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest(policyChangeRequestRaw, reviewRaw, widenedDecisionRaw, 1_800_000_170, 30); err == nil {
		t.Fatal("accepted Event171 decision that already authorizes runtime execution")
	}

	var review RuntimeOperationalExecutionPolicyChangeReview
	if err := json.Unmarshal(reviewRaw, &review); err != nil {
		t.Fatal(err)
	}
	review.BoundedOperationalCapacityBytes++
	review.ReviewSHA256 = runtimeOperationalExecutionPolicyChangeReviewIdentity(review)
	driftedReviewRaw, _ := json.Marshal(review)
	if _, err := BuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest(policyChangeRequestRaw, driftedReviewRaw, decisionRaw, 1_800_000_170, 30); err == nil {
		t.Fatal("accepted Event170 review that does not reconstruct from exact Event169 request")
	}

	var policyChangeRequest RuntimeOperationalExecutionPolicyChangeRequest
	if err := json.Unmarshal(policyChangeRequestRaw, &policyChangeRequest); err != nil {
		t.Fatal(err)
	}
	policyChangeRequest.BoundedOperationalCapacityBytes++
	policyChangeRequest.RequestSHA256 = runtimeOperationalExecutionPolicyChangeRequestIdentity(policyChangeRequest)
	driftedPolicyChangeRequestRaw, _ := json.Marshal(policyChangeRequest)
	if _, err := BuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest(driftedPolicyChangeRequestRaw, reviewRaw, decisionRaw, 1_800_000_170, 30); err == nil {
		t.Fatal("accepted Event169 request that breaks exact Event170-171 reconstruction")
	}
}

func TestBuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestRejectsUnknownFieldsAndInvalidWindow(t *testing.T) {
	policyChangeRequestRaw, reviewRaw, decisionRaw := event172ValidLineage(t)
	var object map[string]any
	if err := json.Unmarshal(decisionRaw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected_field"] = true
	unknownDecisionRaw, _ := json.Marshal(object)
	if _, err := BuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest(policyChangeRequestRaw, reviewRaw, unknownDecisionRaw, 1_800_000_170, 30); err == nil {
		t.Fatal("accepted Event171 decision with unknown field")
	}

	for _, tc := range []struct {
		requestedAt int64
		ttl         int64
	}{
		{requestedAt: 1_800_000_139, ttl: 30},
		{requestedAt: 1_800_000_170, ttl: 0},
		{requestedAt: 1_800_000_170, ttl: RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestMaxTTLSeconds + 1},
		{requestedAt: math.MaxInt64, ttl: 1},
	} {
		if _, err := BuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest(policyChangeRequestRaw, reviewRaw, decisionRaw, tc.requestedAt, tc.ttl); err == nil {
			t.Fatalf("accepted invalid Event172 request window requestedAt=%d ttl=%d", tc.requestedAt, tc.ttl)
		}
	}
	if _, err := BuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest(policyChangeRequestRaw, reviewRaw, decisionRaw, 1_800_000_170, RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestMaxTTLSeconds); err != nil {
		t.Fatalf("rejected maximum bounded Event172 request TTL: %v", err)
	}
}
