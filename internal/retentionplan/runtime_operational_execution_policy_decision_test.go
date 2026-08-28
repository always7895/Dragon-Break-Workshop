package retentionplan

import (
	"bytes"
	"encoding/json"
	"testing"
)

func event171ValidReviewRaw(t *testing.T) []byte {
	t.Helper()
	requestRaw := event170V3CanonicalRequest(t)
	review, err := BuildRuntimeOperationalExecutionPolicyChangeReview(requestRaw, 1_800_000_130)
	if err != nil {
		t.Fatalf("build Event170 review fixture: %v", err)
	}
	raw, err := json.Marshal(review)
	if err != nil {
		t.Fatalf("marshal Event170 review fixture: %v", err)
	}
	return raw
}

func TestBuildRuntimeOperationalExecutionPolicyDecisionApprovesOnlyFutureGateEligibility(t *testing.T) {
	reviewRaw := event171ValidReviewRaw(t)
	decision, err := BuildRuntimeOperationalExecutionPolicyDecision(reviewRaw, 1_800_000_140)
	if err != nil {
		t.Fatalf("build Event171 policy decision: %v", err)
	}
	if decision.SchemaVersion != RuntimeOperationalExecutionPolicyDecisionSchemaVersion || decision.Event != 171 || decision.ParentEvent != 170 || decision.BoundedOperationalCapacityBytes == 0 {
		t.Fatal("unexpected Event171 decision identity or accounting")
	}
	if decision.Event170ReviewDocumentSHA256 != upperSHA256Bytes(reviewRaw) || !validUpperSHA256(decision.Event170ReviewSHA256) || !validUpperSHA256(decision.Event169RequestSHA256) || !validUpperSHA256(decision.PlanningSubjectSHA256) {
		t.Fatal("Event171 decision did not preserve exact predecessor bindings")
	}
	if decision.DecisionUnix != 1_800_000_140 || decision.RequestExpiresUnix != 1_800_000_160 || decision.DecidedPolicyScope != RuntimeOperationalExecutionPolicyRequestedScope || decision.DecisionOutcome != RuntimeOperationalExecutionPolicyDecisionOutcome {
		t.Fatal("Event171 decision window, scope, or outcome drifted")
	}
	if !decision.ExactEvent170ReviewBinding || !decision.RequestWindowOpenAtDecision || decision.UpstreamAuthorizationFreshnessExtended || !decision.StandingEvent90DevelopmentOnlyPolicyApplied || !decision.PolicyChangeGrantedForFutureGateEligibility || !decision.FutureRuntimeOperationalExecutionGateEligibilityApproved || !decision.FreshRuntimeUseAuthorizationStillRequired || !decision.IndependentRuntimeUseAuthorizationReviewStillRequired || !decision.SeparateRuntimeOperationalExecutionGateRequired {
		t.Fatal("Event171 fail-closed policy decision prerequisites are incomplete")
	}
	if decision.RuntimeOperationalExecutionAuthorized || decision.RuntimeOperationalExecutionPerformed || decision.OperationalCapacityConsumed || decision.CapacityUsableForInstallation || decision.RuntimeCapacityClaimed || decision.ProductionCapacityAuthorized || decision.FilesystemObservationPerformedByGate || decision.FilesystemMutationAuthorizedByGate || decision.RuntimeActionAuthorizedByGate || decision.DeletionAuthorizedByGate || decision.ProductionScopeIncluded || safetyBoundaryOpened(decision.Safety) {
		t.Fatal("Event171 decision widened runtime operational authority")
	}
	if !decision.DevelopmentEvidenceOnly || !decision.PlanningOnly || !validUpperSHA256(decision.DecisionSHA256) || decision.DecisionSHA256 != runtimeOperationalExecutionPolicyDecisionIdentity(decision) {
		t.Fatal("Event171 decision development identity is invalid")
	}
}

func TestBuildRuntimeOperationalExecutionPolicyDecisionRejectsDriftedOrWidenedReview(t *testing.T) {
	reviewRaw := event171ValidReviewRaw(t)
	var review RuntimeOperationalExecutionPolicyChangeReview
	if err := json.Unmarshal(reviewRaw, &review); err != nil {
		t.Fatal(err)
	}
	review.BoundedOperationalCapacityBytes++
	driftedRaw, _ := json.Marshal(review)
	if _, err := BuildRuntimeOperationalExecutionPolicyDecision(driftedRaw, 1_800_000_140); err == nil {
		t.Fatal("accepted Event170 review with semantic identity drift")
	}

	if err := json.Unmarshal(reviewRaw, &review); err != nil {
		t.Fatal(err)
	}
	review.PolicyChangeGrantedByReview = true
	review.ReviewSHA256 = runtimeOperationalExecutionPolicyChangeReviewIdentity(review)
	widenedRaw, _ := json.Marshal(review)
	if _, err := BuildRuntimeOperationalExecutionPolicyDecision(widenedRaw, 1_800_000_140); err == nil {
		t.Fatal("accepted Event170 review that already granted policy authority")
	}
}

func TestBuildRuntimeOperationalExecutionPolicyDecisionRejectsUnknownFieldsAndClosedWindow(t *testing.T) {
	reviewRaw := event171ValidReviewRaw(t)
	var object map[string]any
	if err := json.Unmarshal(reviewRaw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected_field"] = true
	unknownRaw, _ := json.Marshal(object)
	if _, err := BuildRuntimeOperationalExecutionPolicyDecision(unknownRaw, 1_800_000_140); err == nil {
		t.Fatal("accepted Event170 review with unknown field")
	}
	duplicateRaw := bytes.Replace(reviewRaw, []byte("{"), []byte(`{"schema_version":"duplicate",`), 1)
	if _, err := BuildRuntimeOperationalExecutionPolicyDecision(duplicateRaw, 1_800_000_140); err == nil {
		t.Fatal("accepted Event170 review with duplicate top-level field")
	}
	trailingRaw := append(append([]byte{}, reviewRaw...), []byte("\n{}")...)
	if _, err := BuildRuntimeOperationalExecutionPolicyDecision(trailingRaw, 1_800_000_140); err == nil {
		t.Fatal("accepted Event170 review with trailing JSON value")
	}

	for _, decisionUnix := range []int64{1_800_000_129, 1_800_000_161} {
		if _, err := BuildRuntimeOperationalExecutionPolicyDecision(reviewRaw, decisionUnix); err == nil {
			t.Fatal("accepted Event171 policy decision outside reviewed request window")
		}
	}
	if _, err := BuildRuntimeOperationalExecutionPolicyDecision(reviewRaw, 1_800_000_130); err != nil {
		t.Fatalf("rejected inclusive decision-window start: %v", err)
	}
	if _, err := BuildRuntimeOperationalExecutionPolicyDecision(reviewRaw, 1_800_000_160); err != nil {
		t.Fatalf("rejected inclusive decision-window end: %v", err)
	}
}
