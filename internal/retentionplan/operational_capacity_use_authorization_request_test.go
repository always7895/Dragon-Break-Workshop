package retentionplan

import (
	"encoding/json"
	"testing"
)

func event157ValidInputs(t *testing.T) ([]byte, []byte, []byte, OperationalCapacityPolicyDecisionAdmission, []byte) {
	t.Helper()
	blockadeRaw, changeRequest, evidenceRaw, _ := event156ValidFixture(t)
	changeRequestRaw, err := json.Marshal(changeRequest)
	if err != nil {
		t.Fatal(err)
	}
	admission, err := AdmitOperationalCapacityPolicyDecision(blockadeRaw, changeRequestRaw, evidenceRaw, 1_800_000_050)
	if err != nil {
		t.Fatalf("build Event156 admission fixture: %v", err)
	}
	admissionRaw, err := json.Marshal(admission)
	if err != nil {
		t.Fatal(err)
	}
	return blockadeRaw, changeRequestRaw, evidenceRaw, admission, admissionRaw
}

func TestBuildOperationalCapacityUseAuthorizationRequestAcceptsExactDecisionWithoutOperationalAuthority(t *testing.T) {
	blockadeRaw, changeRequestRaw, evidenceRaw, admission, admissionRaw := event157ValidInputs(t)
	request, err := BuildOperationalCapacityUseAuthorizationRequest(blockadeRaw, changeRequestRaw, evidenceRaw, admissionRaw, 1_800_000_060, 20)
	if err != nil {
		t.Fatalf("build Event157 authorization request: %v", err)
	}
	if request.SchemaVersion != OperationalCapacityUseAuthorizationRequestSchemaVersion || request.Event != 157 || request.ParentEvent != 156 {
		t.Fatal("unexpected Event157 request identity")
	}
	if request.Event156AdmissionDocumentSHA256 != upperSHA256Bytes(admissionRaw) || request.Event156AdmissionSHA256 != admission.AdmissionSHA256 || request.PolicyDecisionEvidenceDocumentSHA256 != admission.PolicyDecisionEvidenceDocumentSHA256 || request.PlanningSubjectSHA256 != admission.PlanningSubjectSHA256 || request.AuthorizedOperationalCapacityBytes != admission.AuthorizedOperationalCapacityBytes {
		t.Fatal("Event157 request did not preserve exact Event156 accounting")
	}
	if !request.ExactEvent156PolicyDecisionReconstruction || request.PolicyDecisionFreshnessExtended || !request.FreshExternalAuthorizationRequired || !request.IndependentReviewRequired || !request.SeparateUseGateRequired || !request.DevelopmentEvidenceOnly || !request.PlanningOnly || request.ProductionScopeIncluded || safetyBoundaryOpened(request.Safety) {
		t.Fatal("Event157 request widened authority or lost fail-closed prerequisites")
	}
	if request.RequestUnix != 1_800_000_060 || request.ExpiresUnix != 1_800_000_080 || request.RequestedAuthorizationScope != OperationalCapacityUseAuthorizationRequestedScope || request.RequestSHA256 != operationalCapacityUseAuthorizationRequestIdentity(request) {
		t.Fatal("Event157 request timing, scope, or semantic identity is invalid")
	}
}

func TestBuildOperationalCapacityUseAuthorizationRequestRejectsForgedAdmissionAndStaleWindow(t *testing.T) {
	blockadeRaw, changeRequestRaw, evidenceRaw, admission, admissionRaw := event157ValidInputs(t)
	admission.AuthorizedOperationalCapacityBytes++
	admission.AdmissionSHA256 = operationalCapacityPolicyDecisionAdmissionIdentity(admission)
	forgedRaw, _ := json.Marshal(admission)
	if _, err := BuildOperationalCapacityUseAuthorizationRequest(blockadeRaw, changeRequestRaw, evidenceRaw, forgedRaw, 1_800_000_060, 20); err == nil {
		t.Fatal("accepted a self-consistent Event156 admission that does not reconstruct from exact upstream evidence")
	}
	if _, err := BuildOperationalCapacityUseAuthorizationRequest(blockadeRaw, changeRequestRaw, evidenceRaw, admissionRaw, 1_800_000_080, 20); err == nil {
		t.Fatal("accepted an Event157 request that extends policy-decision freshness")
	}
	if _, err := BuildOperationalCapacityUseAuthorizationRequest(blockadeRaw, changeRequestRaw, evidenceRaw, admissionRaw, 1_800_000_060, 0); err == nil {
		t.Fatal("accepted a zero-TTL Event157 request")
	}
}

func TestBuildOperationalCapacityUseAuthorizationRequestRejectsUnknownOrWidenedAdmission(t *testing.T) {
	blockadeRaw, changeRequestRaw, evidenceRaw, admission, admissionRaw := event157ValidInputs(t)
	var object map[string]any
	if err := json.Unmarshal(admissionRaw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected"] = true
	withUnknown, _ := json.Marshal(object)
	if _, err := BuildOperationalCapacityUseAuthorizationRequest(blockadeRaw, changeRequestRaw, evidenceRaw, withUnknown, 1_800_000_060, 20); err == nil {
		t.Fatal("accepted Event156 admission with an unknown field")
	}
	admission.OperationalCapacityUseAuthorizedByGate = true
	admission.AdmissionSHA256 = operationalCapacityPolicyDecisionAdmissionIdentity(admission)
	widenedRaw, _ := json.Marshal(admission)
	if _, err := BuildOperationalCapacityUseAuthorizationRequest(blockadeRaw, changeRequestRaw, evidenceRaw, widenedRaw, 1_800_000_060, 20); err == nil {
		t.Fatal("accepted Event156 admission that widened operational authority")
	}
}
