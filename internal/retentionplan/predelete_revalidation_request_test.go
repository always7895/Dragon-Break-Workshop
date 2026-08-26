package retentionplan

import "testing"

func TestBuildPreDeleteIdentityRevalidationRequestBindsSafeClassificationWithoutExecutionAuthority(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	registry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	authorityRaw := marshalSemanticAuthorityRegistry(t, registry)

	request, err := BuildPreDeleteIdentityRevalidationRequest(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw)
	if err != nil {
		t.Fatalf("BuildPreDeleteIdentityRevalidationRequest() error = %v", err)
	}
	if !request.CompleteSafeToDeleteAccounting || !request.LogicalIdentityOnly || !request.ImmediatePreDeleteObservation || !request.FutureResultAdmissionRequired {
		t.Fatalf("pre-delete request is incomplete: %+v", request)
	}
	if request.IdentityObservationExecuted || request.DeletionAuthorized || request.DeletionExecutorIncluded || request.FilesystemMutationAuthorized || safetyBoundaryOpened(request.Safety) {
		t.Fatal("pre-delete request widened execution authority")
	}
	if request.SafeToDeleteClassificationCount != 1 || len(request.Items) != 1 {
		t.Fatalf("unexpected pre-delete request count: %d items=%d", request.SafeToDeleteClassificationCount, len(request.Items))
	}
	item := request.Items[0]
	if item.ArtifactID != "archive:old" || item.ObservationExecuted || item.DeletionAuthorized {
		t.Fatalf("unexpected pre-delete item: %+v", item)
	}
	wantChecks := []string{
		PreDeleteCheckArtifactInputIdentity,
		PreDeleteCheckContentIdentity,
		PreDeleteCheckLogicalArtifact,
		PreDeleteCheckSourceIdentity,
		PreDeleteCheckTrustedPlanIdentity,
	}
	if len(item.RequiredChecks) != len(wantChecks) {
		t.Fatalf("required checks = %#v", item.RequiredChecks)
	}
	for index := range wantChecks {
		if item.RequiredChecks[index] != wantChecks[index] {
			t.Fatalf("required checks = %#v", item.RequiredChecks)
		}
	}
	if !validUpperSHA256(request.TrustedSemanticAdmissionSHA256) || !validUpperSHA256(request.TrustedPlanSHA256) || !validUpperSHA256(request.RequestSHA256) || request.RequestSHA256 != preDeleteIdentityRevalidationRequestIdentity(request) {
		t.Fatal("pre-delete request identity is invalid")
	}
}

func TestBuildPreDeleteIdentityRevalidationRequestAccountsZeroSafeClassificationsWithoutInventingWork(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	retentionRaw := marshalRetentionFixture(t, input)
	bundle := semanticEvidenceFixture(input.EvaluationUnix)
	for recordIndex := range bundle.Records {
		if bundle.Records[recordIndex].Kind == SemanticKindReplacementCoverage {
			bundle.Records[recordIndex].Outcome = ReplacementPartial
		}
	}
	semanticRaw := marshalSemanticBundle(t, bundle)
	trustRaw := marshalSemanticTrustFixture(t, retentionRaw, event134Raw, index, semanticRaw, bundle)
	registry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)

	request, err := BuildPreDeleteIdentityRevalidationRequest(retentionRaw, event134Raw, index, semanticRaw, trustRaw, marshalSemanticAuthorityRegistry(t, registry))
	if err != nil {
		t.Fatalf("zero-safe request error = %v", err)
	}
	if request.SafeToDeleteClassificationCount != 0 || len(request.Items) != 0 || !request.CompleteSafeToDeleteAccounting {
		t.Fatalf("zero-safe accounting invented work: %+v", request)
	}
	if request.IdentityObservationExecuted || request.DeletionAuthorized || request.FilesystemMutationAuthorized {
		t.Fatal("zero-safe request opened execution authority")
	}
}

func TestBuildPreDeleteIdentityRevalidationRequestPreservesCanonicalPlanAndBindsExactAuthorityBytes(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	firstRegistry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	secondRegistry := cloneSemanticAuthorityRegistry(firstRegistry)
	for left, right := 0, len(secondRegistry.Entries)-1; left < right; left, right = left+1, right-1 {
		secondRegistry.Entries[left], secondRegistry.Entries[right] = secondRegistry.Entries[right], secondRegistry.Entries[left]
	}

	first, err := BuildPreDeleteIdentityRevalidationRequest(retentionRaw, event134Raw, index, semanticRaw, trustRaw, marshalSemanticAuthorityRegistry(t, firstRegistry))
	if err != nil {
		t.Fatalf("first pre-delete request error = %v", err)
	}
	second, err := BuildPreDeleteIdentityRevalidationRequest(retentionRaw, event134Raw, index, semanticRaw, trustRaw, marshalSemanticAuthorityRegistry(t, secondRegistry))
	if err != nil {
		t.Fatalf("second pre-delete request error = %v", err)
	}
	if first.TrustedPlanSHA256 != second.TrustedPlanSHA256 || len(first.Items) != len(second.Items) {
		t.Fatal("authority-registry permutation changed trusted plan semantics")
	}
	if first.TrustedSemanticAdmissionSHA256 == second.TrustedSemanticAdmissionSHA256 || first.RequestSHA256 == second.RequestSHA256 {
		t.Fatal("pre-delete request lost exact upstream authority-byte binding")
	}
}
