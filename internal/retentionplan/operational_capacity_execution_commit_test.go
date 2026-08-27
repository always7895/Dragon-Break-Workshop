package retentionplan

import (
	"encoding/json"
	"testing"
)

func event163ValidInputs(t *testing.T) ([]byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte) {
	t.Helper()
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw := event162ValidInputs(t)
	preflight, err := BuildOperationalCapacityExecutionPreflight(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, 1_800_000_075)
	if err != nil {
		t.Fatalf("build Event162 preflight fixture: %v", err)
	}
	preflightRaw, err := json.Marshal(preflight)
	if err != nil {
		t.Fatalf("marshal Event162 preflight fixture: %v", err)
	}
	return blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw
}

func TestBuildOperationalCapacityExecutionCommitRecordsBoundedDecisionWithoutOperationalUse(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw := event163ValidInputs(t)
	got, err := BuildOperationalCapacityExecutionCommit(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, 1_800_000_075)
	if err != nil {
		t.Fatalf("build Event163 execution commit: %v", err)
	}
	if got.SchemaVersion != OperationalCapacityExecutionCommitSchemaVersion || got.Event != 163 || got.ParentEvent != 162 || got.BoundedOperationalCapacityBytes == 0 {
		t.Fatal("unexpected Event163 commit identity or accounting")
	}
	if got.Event162PreflightDocumentSHA256 != upperSHA256Bytes(preflightRaw) || !validUpperSHA256(got.Event162PreflightSHA256) || !validUpperSHA256(got.Event161AuthorizationAdmissionSHA256) || !validUpperSHA256(got.PlanningSubjectSHA256) {
		t.Fatal("Event163 commit did not preserve exact upstream bindings")
	}
	if !got.ExactEvent162PreflightReconstruction || !got.AuthorizationWindowOpenAtCommit || !got.ExactBoundedCapacityBinding || !got.OperationalExecutionCommitRecorded || !got.SeparateRuntimeOperationalUseGateRequired {
		t.Fatal("Event163 commit omitted required fail-closed prerequisites")
	}
	if got.OperationalCapacityUseAuthorizedByGate || got.OperationalCapacityUsePerformedByGate || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event163 commit widened operational authority")
	}
	if !got.DevelopmentEvidenceOnly || !got.PlanningOnly || !validUpperSHA256(got.CommitSHA256) || got.CommitSHA256 != operationalCapacityExecutionCommitIdentity(got) {
		t.Fatal("Event163 commit development identity is invalid")
	}

	again, err := BuildOperationalCapacityExecutionCommit(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, 1_800_000_075)
	if err != nil || again.CommitSHA256 != got.CommitSHA256 {
		t.Fatal("Event163 commit is not deterministic for identical evidence and time")
	}
}

func TestBuildOperationalCapacityExecutionCommitRejectsExpiredOrDriftedPreflight(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw := event163ValidInputs(t)
	if _, err := BuildOperationalCapacityExecutionCommit(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted Event163 commit after authorization expiry")
	}

	var preflight OperationalCapacityExecutionPreflight
	if err := json.Unmarshal(preflightRaw, &preflight); err != nil {
		t.Fatal(err)
	}
	preflight.BoundedOperationalCapacityBytes++
	preflight.PreflightSHA256 = operationalCapacityExecutionPreflightIdentity(preflight)
	forgedRaw, err := json.Marshal(preflight)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityExecutionCommit(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, forgedRaw, 1_800_000_075); err == nil {
		t.Fatal("accepted self-consistent Event162 preflight that does not reconstruct from exact upstream evidence")
	}
}

func TestBuildOperationalCapacityExecutionCommitRejectsUnknownFieldsAndAuthorityWidening(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw := event163ValidInputs(t)
	var object map[string]any
	if err := json.Unmarshal(preflightRaw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected_field"] = true
	unknownRaw, err := json.Marshal(object)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityExecutionCommit(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, unknownRaw, 1_800_000_075); err == nil {
		t.Fatal("accepted Event162 preflight with unknown field")
	}

	var preflight OperationalCapacityExecutionPreflight
	if err := json.Unmarshal(preflightRaw, &preflight); err != nil {
		t.Fatal(err)
	}
	preflight.OperationalCapacityUseAuthorizedByGate = true
	preflight.PreflightSHA256 = operationalCapacityExecutionPreflightIdentity(preflight)
	widenedRaw, err := json.Marshal(preflight)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityExecutionCommit(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, widenedRaw, 1_800_000_075); err == nil {
		t.Fatal("accepted Event162 preflight that widened direct operational-capacity authority")
	}
}
