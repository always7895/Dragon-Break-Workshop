package retentionplan

import (
	"encoding/json"
	"testing"
)

type event167Inputs struct {
	event166Inputs
	event166PreflightRaw []byte
}

func event167ValidInputs(t *testing.T) event167Inputs {
	t.Helper()
	in := event166ValidInputs(t)
	preflight, err := buildEvent166(in, in.admissionRaw, 1_800_000_076)
	if err != nil {
		t.Fatalf("build Event166 runtime-use preflight fixture: %v", err)
	}
	preflightRaw, err := json.Marshal(preflight)
	if err != nil {
		t.Fatalf("marshal Event166 runtime-use preflight fixture: %v", err)
	}
	return event167Inputs{event166Inputs: in, event166PreflightRaw: preflightRaw}
}

func buildEvent167(in event167Inputs, event166PreflightRaw []byte, at int64) (OperationalCapacityRuntimeUseCommit, error) {
	return BuildOperationalCapacityRuntimeUseCommit(in.blockadeRaw, in.changeRequestRaw, in.decisionEvidenceRaw, in.decisionAdmissionRaw, in.useRequestRaw, in.useAuthorizationEvidence, in.useAuthorizationAdmission, in.planRaw, in.executionRequestRaw, in.executionEvidenceRaw, in.executionAdmissionRaw, in.preflightRaw, in.executionCommitRaw, in.requestRaw, in.evidenceRaw, in.admissionRaw, event166PreflightRaw, at)
}

func TestBuildOperationalCapacityRuntimeUseCommitRecordsBoundedDecisionWithoutRuntimeUse(t *testing.T) {
	in := event167ValidInputs(t)
	got, err := buildEvent167(in, in.event166PreflightRaw, 1_800_000_077)
	if err != nil {
		t.Fatalf("build Event167 runtime-use commit: %v", err)
	}
	if got.SchemaVersion != OperationalCapacityRuntimeUseCommitSchemaVersion || got.Event != 167 || got.ParentEvent != 166 || got.BoundedOperationalCapacityBytes == 0 {
		t.Fatal("unexpected Event167 commit identity or accounting")
	}
	if got.Event166PreflightDocumentSHA256 != upperSHA256Bytes(in.event166PreflightRaw) || !validUpperSHA256(got.Event166PreflightSHA256) || !validUpperSHA256(got.Event165AuthorizationAdmissionSHA256) || !validUpperSHA256(got.PlanningSubjectSHA256) {
		t.Fatal("Event167 commit did not preserve exact upstream bindings")
	}
	if !got.ExactEvent166PreflightReconstruction || !got.AuthorizationWindowOpenAtCommit || !got.ExactBoundedCapacityBinding || !got.RuntimeUseCommitRecorded || !got.SeparateRuntimeOperationalExecutionGateRequired {
		t.Fatal("Event167 commit omitted required fail-closed prerequisites")
	}
	if got.RuntimeOperationalUseAuthorizedByGate || got.RuntimeOperationalUsePerformedByGate || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event167 commit widened runtime operational-use authority")
	}
	if !got.DevelopmentEvidenceOnly || !got.PlanningOnly || !validUpperSHA256(got.CommitSHA256) || got.CommitSHA256 != operationalCapacityRuntimeUseCommitIdentity(got) {
		t.Fatal("Event167 commit development identity is invalid")
	}

	again, err := buildEvent167(in, in.event166PreflightRaw, 1_800_000_077)
	if err != nil || again.CommitSHA256 != got.CommitSHA256 {
		t.Fatal("Event167 commit is not deterministic for identical evidence and time")
	}
}

func TestBuildOperationalCapacityRuntimeUseCommitRejectsExpiredOrDriftedPreflight(t *testing.T) {
	in := event167ValidInputs(t)
	if _, err := buildEvent167(in, in.event166PreflightRaw, 1_800_000_078); err == nil {
		t.Fatal("accepted Event167 commit after runtime-use authorization expiry")
	}

	var preflight OperationalCapacityRuntimeUsePreflight
	if err := json.Unmarshal(in.event166PreflightRaw, &preflight); err != nil {
		t.Fatal(err)
	}
	preflight.BoundedOperationalCapacityBytes++
	preflight.PreflightSHA256 = operationalCapacityRuntimeUsePreflightIdentity(preflight)
	forgedRaw, err := json.Marshal(preflight)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := buildEvent167(in, forgedRaw, 1_800_000_077); err == nil {
		t.Fatal("accepted self-consistent Event166 preflight that does not reconstruct from exact upstream evidence")
	}
}

func TestBuildOperationalCapacityRuntimeUseCommitRejectsUnknownFieldsAndAuthorityWidening(t *testing.T) {
	in := event167ValidInputs(t)
	var object map[string]any
	if err := json.Unmarshal(in.event166PreflightRaw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected_field"] = true
	unknownRaw, err := json.Marshal(object)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := buildEvent167(in, unknownRaw, 1_800_000_077); err == nil {
		t.Fatal("accepted Event166 preflight with unknown field")
	}

	var preflight OperationalCapacityRuntimeUsePreflight
	if err := json.Unmarshal(in.event166PreflightRaw, &preflight); err != nil {
		t.Fatal(err)
	}
	preflight.RuntimeOperationalUseAuthorizedByGate = true
	preflight.PreflightSHA256 = operationalCapacityRuntimeUsePreflightIdentity(preflight)
	widenedRaw, err := json.Marshal(preflight)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := buildEvent167(in, widenedRaw, 1_800_000_077); err == nil {
		t.Fatal("accepted Event166 preflight that widened direct runtime operational-use authority")
	}
}
