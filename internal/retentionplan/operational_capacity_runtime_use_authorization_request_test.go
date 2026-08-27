package retentionplan

import (
	"encoding/json"
	"testing"
)

func event164ValidInputs(t *testing.T) ([]byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte, []byte) {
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
	commit, err := BuildOperationalCapacityExecutionCommit(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, 1_800_000_075)
	if err != nil {
		t.Fatalf("build Event163 execution commit fixture: %v", err)
	}
	commitRaw, err := json.Marshal(commit)
	if err != nil {
		t.Fatalf("marshal Event163 execution commit fixture: %v", err)
	}
	return blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, commitRaw
}

func TestBuildOperationalCapacityRuntimeUseAuthorizationRequestRecordsBoundedRequestWithoutOperationalUse(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, commitRaw := event164ValidInputs(t)
	got, err := BuildOperationalCapacityRuntimeUseAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, commitRaw, 1_800_000_076)
	if err != nil {
		t.Fatalf("build Event164 runtime-use authorization request: %v", err)
	}
	if got.SchemaVersion != OperationalCapacityRuntimeUseAuthorizationRequestSchemaVersion || got.Event != 164 || got.ParentEvent != 163 || got.BoundedOperationalCapacityBytes == 0 {
		t.Fatal("unexpected Event164 request identity or accounting")
	}
	if got.Event163ExecutionCommitDocumentSHA256 != upperSHA256Bytes(commitRaw) || !validUpperSHA256(got.Event163ExecutionCommitSHA256) || !validUpperSHA256(got.Event162PreflightSHA256) || !validUpperSHA256(got.PlanningSubjectSHA256) {
		t.Fatal("Event164 request did not preserve exact upstream bindings")
	}
	if !got.ExactEvent163ExecutionCommitReconstruction || !got.Event163CommitAuthorizationWindowValidated || !got.Event163CommitFreshAtRequestTime || !got.ExactBoundedCapacityBinding || got.UpstreamExecutionAuthorizationReusedForRuntimeUse || !got.FreshExternalRuntimeUseAuthorizationRequired || !got.IndependentRuntimeUseAuthorizationReviewRequired || !got.SeparateRuntimeUseAuthorizationAdmissionGateRequired || !got.SeparateRuntimeOperationalUseGateRequired {
		t.Fatal("Event164 request omitted required fail-closed prerequisites")
	}
	if got.RequestExpiresAtUnix != got.RequestedAtUnix+OperationalCapacityRuntimeUseAuthorizationRequestTTLSeconds || got.RequestExpiresAtUnix <= got.UpstreamAuthorizationExpiresAtUnix {
		t.Fatal("Event164 request did not preserve the fresh-authorization boundary after inherited authorization expiry")
	}
	if got.OperationalCapacityUseAuthorizedByGate || got.OperationalCapacityUsePerformedByGate || got.CapacityUsableForInstallation || got.RuntimeCapacityClaimed || got.ProductionCapacityAuthorized || got.FilesystemObservationPerformedByGate || got.FilesystemMutationAuthorizedByGate || got.RuntimeActionAuthorizedByGate || got.DeletionAuthorizedByGate || got.ProductionScopeIncluded || safetyBoundaryOpened(got.Safety) {
		t.Fatal("Event164 request widened operational authority")
	}
	if !got.DevelopmentEvidenceOnly || !got.PlanningOnly || !validUpperSHA256(got.RequestSHA256) || got.RequestSHA256 != operationalCapacityRuntimeUseAuthorizationRequestIdentity(got) {
		t.Fatal("Event164 request development identity is invalid")
	}

	again, err := BuildOperationalCapacityRuntimeUseAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, commitRaw, 1_800_000_076)
	if err != nil || again.RequestSHA256 != got.RequestSHA256 {
		t.Fatal("Event164 request is not deterministic for identical evidence and time")
	}
}

func TestBuildOperationalCapacityRuntimeUseAuthorizationRequestRejectsExpiredOrDriftedCommit(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, commitRaw := event164ValidInputs(t)
	if _, err := BuildOperationalCapacityRuntimeUseAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, commitRaw, 1_800_000_077); err == nil {
		t.Fatal("accepted stale Event164 request beyond the Event163 commit freshness bound")
	}

	var commit OperationalCapacityExecutionCommit
	if err := json.Unmarshal(commitRaw, &commit); err != nil {
		t.Fatal(err)
	}
	commit.BoundedOperationalCapacityBytes++
	commit.CommitSHA256 = operationalCapacityExecutionCommitIdentity(commit)
	forgedRaw, err := json.Marshal(commit)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityRuntimeUseAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, forgedRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted self-consistent Event163 commit that does not reconstruct from exact upstream evidence")
	}
}

func TestBuildOperationalCapacityRuntimeUseAuthorizationRequestRejectsUnknownFieldsAndAuthorityWidening(t *testing.T) {
	blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, commitRaw := event164ValidInputs(t)
	var object map[string]any
	if err := json.Unmarshal(commitRaw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected_field"] = true
	unknownRaw, err := json.Marshal(object)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityRuntimeUseAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, unknownRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted Event163 execution commit with unknown field")
	}

	var commit OperationalCapacityExecutionCommit
	if err := json.Unmarshal(commitRaw, &commit); err != nil {
		t.Fatal(err)
	}
	commit.OperationalCapacityUseAuthorizedByGate = true
	commit.CommitSHA256 = operationalCapacityExecutionCommitIdentity(commit)
	widenedRaw, err := json.Marshal(commit)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOperationalCapacityRuntimeUseAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useEvidenceRaw, useAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, widenedRaw, 1_800_000_076); err == nil {
		t.Fatal("accepted Event163 execution commit that widened direct operational-capacity authority")
	}
}
