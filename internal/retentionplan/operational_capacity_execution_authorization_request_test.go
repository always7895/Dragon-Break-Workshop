package retentionplan

import (
	"encoding/json"
	"testing"
)

func event160ValidInputs(t *testing.T) ([]byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte) {
	t.Helper()
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw := event159ValidInputs(t)
	plan, err := BuildOperationalCapacityUsePlan(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw, 1_800_000_072)
	if err != nil {
		t.Fatalf("build Event159 plan fixture: %v", err)
	}
	planRaw, err := json.Marshal(plan)
	if err != nil {
		t.Fatalf("marshal Event159 plan fixture: %v", err)
	}
	return blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw, planRaw
}

func TestBuildOperationalCapacityExecutionAuthorizationRequestRecordsFreshExecutionNeutralRequest(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw, planRaw := event160ValidInputs(t)
	got, err := BuildOperationalCapacityExecutionAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw, planRaw, 1_800_000_073, 1_800_000_075)
	if err != nil {
		t.Fatalf("build Event160 execution-authorization request: %v", err)
	}
	if got.SchemaVersion != OperationalCapacityExecutionAuthorizationRequestSchemaVersion || got.Event != 160 || got.ParentEvent != 159 || got.RequestedOperationalCapacityBytes == 0 {
		t.Fatal("unexpected Event160 request identity or accounting")
	}
	if got.Event159PlanDocumentSHA256 != upperSHA256Bytes(planRaw) || !validUpperSHA256(got.Event159PlanSHA256) || !validUpperSHA256(got.PlanningSubjectSHA256) {
		t.Fatal("Event160 request did not preserve exact Event159 plan bindings")
	}
	if !got.ExactEvent159PlanReconstruction || !got.PlanFreshAtRequestTime || !got.ExactBoundedCapacityBinding || !got.FreshExternalExecutionAuthorizationRequired || !got.IndependentExecutionAuthorizationReview || !got.RequestRecordedAsDevelopmentEvidence || !got.SeparateExecutionAuthorizationAdmissionGate || !got.SeparateOperationalExecutionGateRequired || !got.DevelopmentEvidenceOnly || !got.PlanningOnly {
		t.Fatal("Event160 request omitted required fail-closed prerequisites")
	}
	if got.OperationalCapacityUseAuthorizedByGate || got.OperationalCapacityUsePerformedByGate || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event160 request widened operational authority")
	}
	if !validUpperSHA256(got.RequestSHA256) || got.RequestSHA256 != operationalCapacityExecutionAuthorizationRequestIdentity(got) {
		t.Fatal("Event160 request semantic identity is invalid")
	}
}

func TestBuildOperationalCapacityExecutionAuthorizationRequestRejectsExpiredOrForgedPlan(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw, planRaw := event160ValidInputs(t)
	if _, err := BuildOperationalCapacityExecutionAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw, planRaw, 1_800_000_076, 1_800_000_077); err == nil {
		t.Fatal("accepted Event160 request after Event159 authorization expiry")
	}

	var forged OperationalCapacityUsePlan
	if err := json.Unmarshal(planRaw, &forged); err != nil {
		t.Fatal(err)
	}
	forged.AuthorizedOperationalCapacityBytes++
	forged.PlanSHA256 = operationalCapacityUsePlanIdentity(forged)
	forgedRaw, err := json.Marshal(forged)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityExecutionAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw, forgedRaw, 1_800_000_073, 1_800_000_075); err == nil {
		t.Fatal("accepted self-consistent Event159 plan that does not reconstruct from exact upstream evidence")
	}
}

func TestBuildOperationalCapacityExecutionAuthorizationRequestRejectsUnknownFieldsAndInvalidWindow(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw, planRaw := event160ValidInputs(t)
	var object map[string]any
	if err := json.Unmarshal(planRaw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected_field"] = true
	unknownRaw, err := json.Marshal(object)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityExecutionAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw, unknownRaw, 1_800_000_073, 1_800_000_075); err == nil {
		t.Fatal("accepted Event159 plan with unknown field")
	}
	if _, err := BuildOperationalCapacityExecutionAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw, planRaw, 1_800_000_073, 1_800_000_073); err == nil {
		t.Fatal("accepted non-positive Event160 request window")
	}
	if _, err := BuildOperationalCapacityExecutionAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw, planRaw, 1_800_000_072, 1_800_000_078); err == nil {
		t.Fatal("accepted Event160 request window extending past Event159 authorization expiry")
	}
}
