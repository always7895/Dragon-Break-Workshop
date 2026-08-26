package retentionplan

import (
	"encoding/json"
	"fmt"
	"testing"
)

func TestAdmitPreDeleteObservationAuthorizationAcceptsExactReviewedExternalProvenanceWithoutDeletionAuthority(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	registry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	authorityRaw := marshalSemanticAuthorityRegistry(t, registry)
	request, err := BuildPreDeleteIdentityRevalidationRequest(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw)
	if err != nil {
		t.Fatalf("request error = %v", err)
	}
	result := exactObservationResultFixture(request, 1_800_100_000)
	resultRaw := marshalObservationResult(t, result)
	observationAdmission, err := AdmitPreDeleteIdentityObservationResult(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, resultRaw, result.ObservedUnix+30)
	if err != nil {
		t.Fatalf("observation admission error = %v", err)
	}
	authorization := observationAuthorizationFixture(observationAdmission, result, result.ObservedUnix+30)
	authorizationRaw := marshalObservationAuthorization(t, authorization)

	admission, err := AdmitPreDeleteObservationAuthorization(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, resultRaw, authorizationRaw, result.ObservedUnix+30)
	if err != nil {
		t.Fatalf("AdmitPreDeleteObservationAuthorization() error = %v", err)
	}
	if !admission.CompleteExecutedObservationCoverage || !admission.ExactObservationSubjectBinding || !admission.AuthorizationPredatesObservation || !admission.IndependentObserverReviewer || !admission.IndependentEvidenceIdentities || !admission.ExternalAuthorizationSemanticsVerified {
		t.Fatalf("external authorization/provenance semantics were not admitted exactly: %+v", admission)
	}
	if !admission.AllIdentitiesMatched || !admission.MismatchOrUnavailableFailsClosed || admission.ExecutedObservationCount != len(result.Items) || admission.AuthorizedObservationCount != len(result.Items) {
		t.Fatalf("unexpected authorization coverage: %+v", admission)
	}
	if !admission.ExternalObservationClaimOnly || admission.ObservationExecutedByThisGate || admission.GameMO2ReadAuthorizedByThisGate || admission.FutureDeletionTransactionReady || admission.DeletionAuthorized || admission.DeletionExecutorIncluded || admission.FilesystemMutationAuthorized || safetyBoundaryOpened(admission.Safety) {
		t.Fatal("authorization/provenance admission widened execution or deletion authority")
	}
	if admission.ObservationAdmissionSHA256 != observationAdmission.AdmissionSHA256 || admission.ObservationResultSHA256 != result.ResultSHA256 || admission.AuthorizationDocumentSHA256 != upperSHA256Bytes(authorizationRaw) || admission.AuthorizationSHA256 != authorization.AuthorizationSHA256 || !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != preDeleteObservationAuthorizationAdmissionIdentity(admission) {
		t.Fatal("authorization/provenance admission lost exact byte/evidence binding")
	}
}

func TestAdmitPreDeleteObservationAuthorizationPreservesMismatchFailClosed(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	registry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	authorityRaw := marshalSemanticAuthorityRegistry(t, registry)
	request, err := BuildPreDeleteIdentityRevalidationRequest(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw)
	if err != nil {
		t.Fatalf("request error = %v", err)
	}
	result := exactObservationResultFixture(request, 1_800_100_100)
	if len(result.Items) == 0 {
		t.Fatal("fixture unexpectedly has no observation item")
	}
	result.Items[0].ObservedContentSHA256 = differentUpperSHA256(result.Items[0].ObservedContentSHA256)
	result.Items[0].Status = PreDeleteObservationMismatch
	result.ResultSHA256 = preDeleteObservationResultIdentity(result)
	resultRaw := marshalObservationResult(t, result)
	observationAdmission, err := AdmitPreDeleteIdentityObservationResult(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, resultRaw, result.ObservedUnix+20)
	if err != nil {
		t.Fatalf("observation admission error = %v", err)
	}
	authorization := observationAuthorizationFixture(observationAdmission, result, result.ObservedUnix+20)
	authorizationRaw := marshalObservationAuthorization(t, authorization)

	admission, err := AdmitPreDeleteObservationAuthorization(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, resultRaw, authorizationRaw, result.ObservedUnix+20)
	if err != nil {
		t.Fatalf("mismatch authorization semantics should be structurally admitted: %v", err)
	}
	if admission.AllIdentitiesMatched || !admission.MismatchOrUnavailableFailsClosed || admission.FutureDeletionTransactionReady || admission.DeletionAuthorized {
		t.Fatalf("mismatch authorization did not remain fail closed: %+v", admission)
	}
}

func TestAdmitPreDeleteObservationAuthorizationRejectsIncompleteOrSyntheticCoverage(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	registry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	authorityRaw := marshalSemanticAuthorityRegistry(t, registry)
	request, err := BuildPreDeleteIdentityRevalidationRequest(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw)
	if err != nil {
		t.Fatalf("request error = %v", err)
	}
	result := exactObservationResultFixture(request, 1_800_100_200)
	resultRaw := marshalObservationResult(t, result)
	observationAdmission, err := AdmitPreDeleteIdentityObservationResult(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, resultRaw, result.ObservedUnix+10)
	if err != nil {
		t.Fatalf("observation admission error = %v", err)
	}
	authorization := observationAuthorizationFixture(observationAdmission, result, result.ObservedUnix+10)
	if len(authorization.Records) == 0 {
		t.Fatal("fixture unexpectedly has no authorization record")
	}
	authorization.Records = authorization.Records[:len(authorization.Records)-1]
	authorization.AuthorizationSHA256 = preDeleteObservationAuthorizationIdentity(authorization)
	if _, err := AdmitPreDeleteObservationAuthorization(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, resultRaw, marshalObservationAuthorization(t, authorization), result.ObservedUnix+10); err == nil {
		t.Fatal("incomplete executed-observation authorization coverage was accepted")
	}

	authorization = observationAuthorizationFixture(observationAdmission, result, result.ObservedUnix+10)
	authorization.SyntheticEvidence = true
	authorization.AuthorizationSHA256 = preDeleteObservationAuthorizationIdentity(authorization)
	if _, err := AdmitPreDeleteObservationAuthorization(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, resultRaw, marshalObservationAuthorization(t, authorization), result.ObservedUnix+10); err == nil {
		t.Fatal("synthetic authorization/provenance evidence was accepted")
	}
}

func TestAdmitPreDeleteObservationAuthorizationRejectsOverbroadOrNonIndependentAuthority(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	registry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	authorityRaw := marshalSemanticAuthorityRegistry(t, registry)
	request, err := BuildPreDeleteIdentityRevalidationRequest(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw)
	if err != nil {
		t.Fatalf("request error = %v", err)
	}
	result := exactObservationResultFixture(request, 1_800_100_300)
	resultRaw := marshalObservationResult(t, result)
	observationAdmission, err := AdmitPreDeleteIdentityObservationResult(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, resultRaw, result.ObservedUnix+10)
	if err != nil {
		t.Fatalf("observation admission error = %v", err)
	}
	authorization := observationAuthorizationFixture(observationAdmission, result, result.ObservedUnix+10)
	if len(authorization.Records) == 0 {
		t.Fatal("fixture unexpectedly has no authorization record")
	}
	authorization.Records[0].ReviewerAuthorityID = authorization.Records[0].ObserverAuthorityID
	authorization.AuthorizationSHA256 = preDeleteObservationAuthorizationIdentity(authorization)
	if _, err := AdmitPreDeleteObservationAuthorization(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, resultRaw, marshalObservationAuthorization(t, authorization), result.ObservedUnix+10); err == nil {
		t.Fatal("non-independent observer/reviewer authority was accepted")
	}

	authorization = observationAuthorizationFixture(observationAdmission, result, result.ObservedUnix+10)
	authorization.Records[0].FilesystemMutationAuthorized = true
	authorization.AuthorizationSHA256 = preDeleteObservationAuthorizationIdentity(authorization)
	if _, err := AdmitPreDeleteObservationAuthorization(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw, resultRaw, marshalObservationAuthorization(t, authorization), result.ObservedUnix+10); err == nil {
		t.Fatal("overbroad filesystem-mutation authorization was accepted")
	}
}

func observationAuthorizationFixture(observationAdmission PreDeleteIdentityObservationAdmission, result PreDeleteIdentityObservationResult, evaluationUnix int64) PreDeleteObservationAuthorization {
	records := make([]PreDeleteObservationAuthorizationRecord, 0, len(result.Items))
	for index, item := range result.Items {
		if !item.ObservationExecuted {
			continue
		}
		records = append(records, PreDeleteObservationAuthorizationRecord{
			RequestedArtifactID:                   item.RequestedArtifactID,
			ObservationEvidenceSHA256:             item.ObservationEvidenceSHA256,
			ObservationStatus:                     item.Status,
			ObserverAuthorityID:                   fmt.Sprintf("observer-authority-%04d", index+1),
			ReviewerAuthorityID:                   fmt.Sprintf("reviewer-authority-%04d", index+1),
			AuthorizationEvidenceSHA256:           upperSHA256Bytes([]byte(fmt.Sprintf("authorization-%04d", index+1))),
			ProvenanceEvidenceSHA256:              upperSHA256Bytes([]byte(fmt.Sprintf("provenance-%04d", index+1))),
			ReviewEvidenceSHA256:                  upperSHA256Bytes([]byte(fmt.Sprintf("review-%04d", index+1))),
			AuthorizedAtUnix:                      result.ObservedUnix - 30,
			TTLSeconds:                            120,
			ObservationMethod:                     PreDeleteObservationMethodReadOnlyIdentity,
			ReviewComplete:                        true,
			Revoked:                               false,
			Synthetic:                             false,
			ReadOnlyIdentityObservationAuthorized: true,
			FilesystemMutationAuthorized:          false,
			NetworkAccessAuthorized:               false,
			RuntimeActionAuthorized:               false,
		})
	}
	document := PreDeleteObservationAuthorization{
		SchemaVersion:                       PreDeleteObservationAuthorizationSchemaVersion,
		Event:                               EventNumber,
		ParentEvent:                         ParentEventNumber,
		ObservationAdmissionSHA256:          observationAdmission.AdmissionSHA256,
		EvaluationUnix:                      evaluationUnix,
		Records:                             records,
		CompleteExecutedObservationCoverage: true,
		ExternallyReviewed:                  true,
		SyntheticEvidence:                   false,
	}
	document.AuthorizationSHA256 = preDeleteObservationAuthorizationIdentity(document)
	return document
}

func marshalObservationAuthorization(t *testing.T, authorization PreDeleteObservationAuthorization) []byte {
	t.Helper()
	raw, err := json.Marshal(authorization)
	if err != nil {
		t.Fatalf("marshal observation authorization: %v", err)
	}
	return raw
}
