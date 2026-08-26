package retentionplan

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestAdmitPreDeleteIdentityObservationResultAcceptsExactExternalResultWithoutDeletionAuthority(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	registry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	authorityRaw := marshalSemanticAuthorityRegistry(t, registry)
	request, err := BuildPreDeleteIdentityRevalidationRequest(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw)
	if err != nil {
		t.Fatalf("BuildPreDeleteIdentityRevalidationRequest() error = %v", err)
	}
	result := exactObservationResultFixture(request, 1_800_000_000)
	raw := marshalObservationResult(t, result)

	admission, err := AdmitPreDeleteIdentityObservationResult(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, raw, result.ObservedUnix+30)
	if err != nil {
		t.Fatalf("AdmitPreDeleteIdentityObservationResult() error = %v", err)
	}
	if !admission.FreshWithinBound || !admission.CompleteResultAccounting || !admission.AllIdentitiesMatched || !admission.MismatchOrUnavailableFailsClosed {
		t.Fatalf("exact observation was not admitted conservatively: %+v", admission)
	}
	if admission.MatchedCount != len(request.Items) || admission.MismatchCount != 0 || admission.UnavailableCount != 0 {
		t.Fatalf("unexpected observation counts: %+v", admission)
	}
	if !admission.ExternalObservationClaimOnly || admission.ExternalAuthorizationSemanticsVerified || admission.ObservationExecutedByThisGate || admission.FutureDeletionTransactionReady || admission.DeletionAuthorized || admission.DeletionExecutorIncluded || admission.FilesystemMutationAuthorized || safetyBoundaryOpened(admission.Safety) {
		t.Fatal("observation admission widened execution or deletion authority")
	}
	if admission.RequestSHA256 != request.RequestSHA256 || admission.ObservationResultSHA256 != result.ResultSHA256 || admission.ObservationResultDocumentSHA256 != upperSHA256Bytes(raw) || !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != preDeleteObservationAdmissionIdentity(admission) {
		t.Fatal("observation admission lost exact byte/evidence binding")
	}
}

func TestAdmitPreDeleteIdentityObservationResultPreservesMismatchFailClosed(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	registry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	authorityRaw := marshalSemanticAuthorityRegistry(t, registry)
	request, err := BuildPreDeleteIdentityRevalidationRequest(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw)
	if err != nil {
		t.Fatalf("request error = %v", err)
	}
	result := exactObservationResultFixture(request, 1_800_000_100)
	if len(result.Items) == 0 {
		t.Fatal("fixture unexpectedly has no SAFE_TO_DELETE item")
	}
	result.Items[0].ObservedContentSHA256 = differentUpperSHA256(result.Items[0].ObservedContentSHA256)
	result.Items[0].Status = PreDeleteObservationMismatch
	result.ResultSHA256 = preDeleteObservationResultIdentity(result)
	raw := marshalObservationResult(t, result)

	admission, err := AdmitPreDeleteIdentityObservationResult(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, raw, result.ObservedUnix+10)
	if err != nil {
		t.Fatalf("mismatch result should be structurally admitted: %v", err)
	}
	if admission.AllIdentitiesMatched || admission.MismatchCount != 1 || admission.UnavailableCount != 0 || admission.FutureDeletionTransactionReady || admission.DeletionAuthorized {
		t.Fatalf("mismatch did not fail closed: %+v", admission)
	}
}

func TestAdmitPreDeleteIdentityObservationResultPreservesUnavailableFailClosed(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	registry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	authorityRaw := marshalSemanticAuthorityRegistry(t, registry)
	request, err := BuildPreDeleteIdentityRevalidationRequest(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw)
	if err != nil {
		t.Fatalf("request error = %v", err)
	}
	result := exactObservationResultFixture(request, 1_800_000_200)
	if len(result.Items) == 0 {
		t.Fatal("fixture unexpectedly has no SAFE_TO_DELETE item")
	}
	item := &result.Items[0]
	item.ObservedArtifactID = ""
	item.ObservedArtifactKind = ""
	item.ObservedWorkProductID = ""
	item.ObservedSourceIdentitySHA256 = ""
	item.ObservedContentSHA256 = ""
	item.ObservedArtifactInputSHA256 = ""
	item.BoundTrustedPlanSHA256 = ""
	item.Status = PreDeleteObservationUnavailable
	item.ObservationExecuted = false
	result.ResultSHA256 = preDeleteObservationResultIdentity(result)
	raw := marshalObservationResult(t, result)

	admission, err := AdmitPreDeleteIdentityObservationResult(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, raw, result.ObservedUnix+10)
	if err != nil {
		t.Fatalf("unavailable result should be structurally admitted: %v", err)
	}
	if admission.AllIdentitiesMatched || admission.MismatchCount != 0 || admission.UnavailableCount != 1 || admission.FutureDeletionTransactionReady || admission.DeletionAuthorized {
		t.Fatalf("unavailable result did not fail closed: %+v", admission)
	}
}

func TestAdmitPreDeleteIdentityObservationResultRejectsStaleOrSyntheticEvidence(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	registry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	authorityRaw := marshalSemanticAuthorityRegistry(t, registry)
	request, err := BuildPreDeleteIdentityRevalidationRequest(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw)
	if err != nil {
		t.Fatalf("request error = %v", err)
	}
	result := exactObservationResultFixture(request, 1_800_000_300)
	raw := marshalObservationResult(t, result)
	if _, err := AdmitPreDeleteIdentityObservationResult(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, raw, result.ObservedUnix+MaxPreDeleteObservationAgeSeconds+1); err == nil {
		t.Fatal("stale observation result was accepted")
	}

	result.SyntheticEvidence = true
	result.ResultSHA256 = preDeleteObservationResultIdentity(result)
	raw = marshalObservationResult(t, result)
	if _, err := AdmitPreDeleteIdentityObservationResult(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, raw, result.ObservedUnix+1); err == nil {
		t.Fatal("synthetic observation result was accepted as external evidence")
	}
}

func exactObservationResultFixture(request PreDeleteIdentityRevalidationRequest, observedUnix int64) PreDeleteIdentityObservationResult {
	items := make([]PreDeleteIdentityObservationResultItem, 0, len(request.Items))
	for index, requestItem := range request.Items {
		evidence := strings.Repeat(string(rune('A'+index%6)), 64)
		items = append(items, PreDeleteIdentityObservationResultItem{
			RequestedArtifactID:          requestItem.ArtifactID,
			ObservedArtifactID:           requestItem.ArtifactID,
			ObservedArtifactKind:         requestItem.ArtifactKind,
			ObservedWorkProductID:        requestItem.WorkProductID,
			ObservedSourceIdentitySHA256: requestItem.ExpectedSourceIdentitySHA256,
			ObservedContentSHA256:        requestItem.ExpectedContentSHA256,
			ObservedArtifactInputSHA256:  requestItem.ExpectedArtifactInputSHA256,
			BoundTrustedPlanSHA256:       requestItem.TrustedPlanSHA256,
			ObservationEvidenceSHA256:    evidence,
			Status:                       PreDeleteObservationMatched,
			ObservationExecuted:          true,
		})
	}
	result := PreDeleteIdentityObservationResult{
		SchemaVersion:                 PreDeleteIdentityObservationResultSchemaVersion,
		Event:                         EventNumber,
		ParentEvent:                   ParentEventNumber,
		RequestSHA256:                 request.RequestSHA256,
		ObservedUnix:                  observedUnix,
		Items:                         items,
		CompleteRequestAccounting:     true,
		ExternallyProduced:            true,
		SyntheticEvidence:             false,
		ObservationExecutedByThisGate: false,
		DeletionAuthorized:            false,
		FilesystemMutationAuthorized:  false,
	}
	result.ResultSHA256 = preDeleteObservationResultIdentity(result)
	return result
}

func marshalObservationResult(t *testing.T, result PreDeleteIdentityObservationResult) []byte {
	t.Helper()
	raw, err := json.Marshal(result)
	if err != nil {
		t.Fatalf("marshal observation result: %v", err)
	}
	return raw
}

func differentUpperSHA256(current string) string {
	candidate := strings.Repeat("B", 64)
	if candidate == current {
		candidate = strings.Repeat("C", 64)
	}
	return candidate
}
