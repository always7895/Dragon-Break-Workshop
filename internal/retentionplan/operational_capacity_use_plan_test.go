package retentionplan

import (
	"encoding/json"
	"testing"
)

func event159ValidInputs(t *testing.T) ([]byte, []byte, []byte, []byte, []byte, []byte, []byte) {
	t.Helper()
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw := event158ValidInputs(t)
	admission, err := AdmitOperationalCapacityUseAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, 1_800_000_070)
	if err != nil {
		t.Fatalf("build Event158 admission fixture: %v", err)
	}
	admissionRaw, err := json.Marshal(admission)
	if err != nil {
		t.Fatalf("marshal Event158 admission fixture: %v", err)
	}
	return blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw
}

func TestBuildOperationalCapacityUsePlanRecordsExecutionNeutralBoundedPlan(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw := event159ValidInputs(t)
	got, err := BuildOperationalCapacityUsePlan(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw, 1_800_000_072)
	if err != nil {
		t.Fatalf("build Event159 operational-capacity-use plan: %v", err)
	}
	if got.SchemaVersion != OperationalCapacityUsePlanSchemaVersion || got.Event != 159 || got.ParentEvent != 158 || got.AuthorizedOperationalCapacityBytes == 0 {
		t.Fatal("unexpected Event159 plan identity or accounting")
	}
	if got.Event158AuthorizationAdmissionDocumentSHA256 != upperSHA256Bytes(admissionRaw) || got.Event158AuthorizationEvidenceDocumentSHA256 != upperSHA256Bytes(evidenceRaw) {
		t.Fatal("Event159 plan did not preserve exact Event158 document bindings")
	}
	if !got.ExactEvent158AuthorizationAdmissionReconstruction || !got.AuthorizationFreshAtPlanTime || !got.ExactBoundedCapacityBinding || !got.BoundedOperationalCapacityUsePlanRecorded || !got.SeparateOperationalExecutionGateRequired || !got.DevelopmentEvidenceOnly || !got.PlanningOnly {
		t.Fatal("Event159 plan omitted required fail-closed prerequisites")
	}
	if got.OperationalCapacityUsePerformedByGate || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event159 plan widened operational authority")
	}
	if !validUpperSHA256(got.PlanSHA256) || got.PlanSHA256 != operationalCapacityUsePlanIdentity(got) {
		t.Fatal("Event159 plan semantic identity is invalid")
	}
}

func TestBuildOperationalCapacityUsePlanRejectsExpiredOrForgedAdmission(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw := event159ValidInputs(t)
	if _, err := BuildOperationalCapacityUsePlan(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted Event159 plan after authorization expiry")
	}

	var forged OperationalCapacityUseAuthorizationAdmission
	if err := json.Unmarshal(admissionRaw, &forged); err != nil {
		t.Fatal(err)
	}
	forged.AuthorizedOperationalCapacityBytes++
	forged.AdmissionSHA256 = operationalCapacityUseAuthorizationAdmissionIdentity(forged)
	forgedRaw, err := json.Marshal(forged)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityUsePlan(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, forgedRaw, 1_800_000_072); err == nil {
		t.Fatal("accepted self-consistent Event158 admission that does not reconstruct from exact upstream evidence")
	}
}

func TestBuildOperationalCapacityUsePlanRejectsUnknownFieldsAndEvidenceSubstitution(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, admissionRaw := event159ValidInputs(t)
	var object map[string]any
	if err := json.Unmarshal(admissionRaw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected_field"] = true
	unknownRaw, err := json.Marshal(object)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityUsePlan(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw, unknownRaw, 1_800_000_072); err == nil {
		t.Fatal("accepted Event158 admission with unknown field")
	}

	var evidence OperationalCapacityUseAuthorizationEvidence
	if err := json.Unmarshal(evidenceRaw, &evidence); err != nil {
		t.Fatal(err)
	}
	evidence.ExpiresAtUnix--
	evidence.EvidenceSHA256 = operationalCapacityUseAuthorizationEvidenceIdentity(evidence)
	substitutedEvidenceRaw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityUsePlan(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, substitutedEvidenceRaw, admissionRaw, 1_800_000_072); err == nil {
		t.Fatal("accepted substituted Event158 authorization evidence")
	}
}
