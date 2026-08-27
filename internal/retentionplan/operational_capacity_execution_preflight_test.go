package retentionplan

import (
	"encoding/json"
	"testing"
)

func event162ValidInputs(t *testing.T) ([]byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte) {
	t.Helper()
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw := event161ValidInputs(t)
	admission, err := AdmitOperationalCapacityExecutionAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, 1_800_000_074)
	if err != nil {
		t.Fatalf("admit Event161 execution-authorization fixture: %v", err)
	}
	admissionRaw, err := json.Marshal(admission)
	if err != nil {
		t.Fatalf("marshal Event161 execution-authorization admission fixture: %v", err)
	}
	return blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, admissionRaw
}

func TestBuildOperationalCapacityExecutionPreflightRecordsBoundedPreconditionsWithoutOperationalUse(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw := event162ValidInputs(t)
	got, err := BuildOperationalCapacityExecutionPreflight(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, 1_800_000_075)
	if err != nil {
		t.Fatalf("build Event162 execution preflight: %v", err)
	}
	if got.SchemaVersion != OperationalCapacityExecutionPreflightSchemaVersion || got.Event != 162 || got.ParentEvent != 161 || got.BoundedOperationalCapacityBytes == 0 {
		t.Fatal("unexpected Event162 preflight identity or accounting")
	}
	if got.Event161AuthorizationAdmissionDocumentSHA256 != upperSHA256Bytes(executionAdmissionRaw) || got.ExecutionAuthorizationEvidenceDocumentSHA256 != upperSHA256Bytes(executionEvidenceRaw) || !validUpperSHA256(got.Event161AuthorizationAdmissionSHA256) || !validUpperSHA256(got.PlanningSubjectSHA256) {
		t.Fatal("Event162 preflight did not preserve exact admission/evidence bindings")
	}
	if !got.ExactEvent161AdmissionReconstruction || !got.AuthorizationWindowOpenAtPreflight || !got.ExactBoundedCapacityBinding || !got.OperationalExecutionPreconditionsRecorded || !got.SeparateOperationalExecutionCommitGateRequired {
		t.Fatal("Event162 preflight omitted required fail-closed prerequisites")
	}
	if got.OperationalCapacityUseAuthorizedByGate || got.OperationalCapacityUsePerformedByGate || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event162 preflight widened operational authority")
	}
	if !got.DevelopmentEvidenceOnly || !got.PlanningOnly || !validUpperSHA256(got.PreflightSHA256) || got.PreflightSHA256 != operationalCapacityExecutionPreflightIdentity(got) {
		t.Fatal("Event162 preflight development identity is invalid")
	}

	again, err := BuildOperationalCapacityExecutionPreflight(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, 1_800_000_075)
	if err != nil || again.PreflightSHA256 != got.PreflightSHA256 {
		t.Fatal("Event162 preflight is not deterministic for identical evidence and time")
	}
}

func TestBuildOperationalCapacityExecutionPreflightRejectsExpiredOrDriftedEvidence(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw := event162ValidInputs(t)
	if _, err := BuildOperationalCapacityExecutionPreflight(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted Event162 preflight after execution authorization expiry")
	}

	var admission OperationalCapacityExecutionAuthorizationAdmission
	if err := json.Unmarshal(executionAdmissionRaw, &admission); err != nil {
		t.Fatal(err)
	}
	admission.AuthorizedOperationalCapacityBytes++
	admission.AdmissionSHA256 = operationalCapacityExecutionAuthorizationAdmissionIdentity(admission)
	forgedAdmissionRaw, err := json.Marshal(admission)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityExecutionPreflight(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, forgedAdmissionRaw, 1_800_000_075); err == nil {
		t.Fatal("accepted self-consistent Event161 admission that does not reconstruct from exact upstream evidence")
	}

	var evidence OperationalCapacityExecutionAuthorizationEvidence
	if err := json.Unmarshal(executionEvidenceRaw, &evidence); err != nil {
		t.Fatal(err)
	}
	evidence.Revoked = true
	evidence.EvidenceSHA256 = operationalCapacityExecutionAuthorizationEvidenceIdentity(evidence)
	revokedRaw, err := json.Marshal(evidence)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityExecutionPreflight(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, revokedRaw, executionAdmissionRaw, 1_800_000_075); err == nil {
		t.Fatal("accepted revoked Event161 execution-authorization evidence")
	}
}

func TestBuildOperationalCapacityExecutionPreflightRejectsUnknownFieldsAndAuthorityWidening(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw := event162ValidInputs(t)
	var object map[string]any
	if err := json.Unmarshal(executionAdmissionRaw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected_field"] = true
	unknownRaw, err := json.Marshal(object)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityExecutionPreflight(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, unknownRaw, 1_800_000_075); err == nil {
		t.Fatal("accepted Event161 admission with unknown field")
	}

	var admission OperationalCapacityExecutionAuthorizationAdmission
	if err := json.Unmarshal(executionAdmissionRaw, &admission); err != nil {
		t.Fatal(err)
	}
	admission.OperationalCapacityUseAuthorizedByGate = true
	admission.AdmissionSHA256 = operationalCapacityExecutionAuthorizationAdmissionIdentity(admission)
	widenedRaw, err := json.Marshal(admission)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityExecutionPreflight(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, widenedRaw, 1_800_000_075); err == nil {
		t.Fatal("accepted Event161 admission that widened direct operational-capacity authority")
	}
}
