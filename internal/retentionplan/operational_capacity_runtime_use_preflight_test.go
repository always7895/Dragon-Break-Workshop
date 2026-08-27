package retentionplan

import (
	"encoding/json"
	"testing"
)

type event166Inputs struct {
	event165Inputs
	admissionRaw []byte
}

func event166ValidInputs(t *testing.T) event166Inputs {
	t.Helper()
	in := event165ValidInputs(t)
	admission, err := admitEvent165(in, in.evidenceRaw, 1_800_000_076)
	if err != nil {
		t.Fatalf("admit Event165 fixture: %v", err)
	}
	admissionRaw, err := json.Marshal(admission)
	if err != nil {
		t.Fatalf("marshal Event165 admission fixture: %v", err)
	}
	return event166Inputs{event165Inputs: in, admissionRaw: admissionRaw}
}

func buildEvent166(in event166Inputs, admissionRaw []byte, at int64) (OperationalCapacityRuntimeUsePreflight, error) {
	return BuildOperationalCapacityRuntimeUsePreflight(in.blockadeRaw, in.changeRequestRaw, in.decisionEvidenceRaw, in.decisionAdmissionRaw, in.useRequestRaw, in.useAuthorizationEvidence, in.useAuthorizationAdmission, in.planRaw, in.executionRequestRaw, in.executionEvidenceRaw, in.executionAdmissionRaw, in.preflightRaw, in.executionCommitRaw, in.requestRaw, in.evidenceRaw, admissionRaw, at)
}

func TestBuildOperationalCapacityRuntimeUsePreflightRecordsExecutionNeutralPreconditions(t *testing.T) {
	in := event166ValidInputs(t)
	got, err := buildEvent166(in, in.admissionRaw, 1_800_000_076)
	if err != nil {
		t.Fatalf("build Event166 preflight: %v", err)
	}
	if got.SchemaVersion != OperationalCapacityRuntimeUsePreflightSchemaVersion || got.Event != 166 || got.ParentEvent != 165 || got.BoundedOperationalCapacityBytes == 0 {
		t.Fatal("unexpected Event166 preflight identity or accounting")
	}
	if got.Event165AuthorizationAdmissionDocumentSHA256 != upperSHA256Bytes(in.admissionRaw) || !got.ExactEvent165AdmissionReconstruction || !got.AuthorizationWindowOpenAtPreflight || !got.ExactBoundedCapacityBinding || !got.RuntimeUsePreconditionsRecorded || !got.SeparateRuntimeOperationalUseCommitGateRequired {
		t.Fatal("Event166 preflight omitted required fail-closed evidence")
	}
	if got.RuntimeOperationalUseAuthorizedByGate || got.RuntimeOperationalUsePerformedByGate || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event166 preflight widened operational authority")
	}
	if !got.DevelopmentEvidenceOnly || !got.PlanningOnly || !validUpperSHA256(got.PreflightSHA256) || got.PreflightSHA256 != operationalCapacityRuntimeUsePreflightIdentity(got) {
		t.Fatal("Event166 preflight development identity is invalid")
	}
}

func TestBuildOperationalCapacityRuntimeUsePreflightRejectsExpiredOrForgedAdmission(t *testing.T) {
	in := event166ValidInputs(t)
	if _, err := buildEvent166(in, in.admissionRaw, 1_800_000_078); err == nil {
		t.Fatal("accepted Event166 preflight after runtime-use authorization expiry")
	}

	var admission OperationalCapacityRuntimeUseAuthorizationAdmission
	if err := json.Unmarshal(in.admissionRaw, &admission); err != nil {
		t.Fatal(err)
	}
	admission.AuthorizedOperationalCapacityBytes++
	admission.AdmissionSHA256 = operationalCapacityRuntimeUseAuthorizationAdmissionIdentity(admission)
	forgedRaw, err := json.Marshal(admission)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := buildEvent166(in, forgedRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted self-consistent Event165 admission that does not reconstruct from exact upstream evidence")
	}
}

func TestBuildOperationalCapacityRuntimeUsePreflightRejectsUnknownFieldsAndAuthorityDrift(t *testing.T) {
	in := event166ValidInputs(t)
	var object map[string]any
	if err := json.Unmarshal(in.admissionRaw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected_field"] = true
	unknownRaw, err := json.Marshal(object)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := buildEvent166(in, unknownRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted Event165 admission with unknown field")
	}

	var admission OperationalCapacityRuntimeUseAuthorizationAdmission
	if err := json.Unmarshal(in.admissionRaw, &admission); err != nil {
		t.Fatal(err)
	}
	admission.DirectRuntimeOperationalUseAuthorizedByGate = true
	admission.AdmissionSHA256 = operationalCapacityRuntimeUseAuthorizationAdmissionIdentity(admission)
	widenedRaw, err := json.Marshal(admission)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := buildEvent166(in, widenedRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted Event165 admission that widens runtime operational-use authority")
	}
}
