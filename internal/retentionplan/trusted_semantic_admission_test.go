package retentionplan

import (
	"strings"
	"testing"
)

func TestBuildWithAuthorityBoundTrustedSemanticsEnablesSafeToDeleteClassificationOnly(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	registry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	authorityRaw := marshalSemanticAuthorityRegistry(t, registry)

	admission, err := BuildWithAuthorityBoundTrustedSemantics(retentionRaw, event134Raw, index, semanticRaw, trustRaw, authorityRaw)
	if err != nil {
		t.Fatalf("BuildWithAuthorityBoundTrustedSemantics() error = %v", err)
	}
	if !admission.CompleteSemanticRecordCoverage || !admission.CompleteAuthorityBoundTrustCoverage || !admission.TrustedAuthorityRegistryBound || !admission.SemanticEvidenceTrustComplete || !admission.StrictAdmissionSafeToDeleteEnabled || !admission.SafeToDeleteClassificationOnly {
		t.Fatalf("trusted semantic admission is incomplete: %+v", admission)
	}
	if admission.CallerSemanticClaimsAuthoritative || admission.DeletionExecutorIncluded || !admission.ImmediatePreDeleteRevalidation || safetyBoundaryOpened(admission.Safety) {
		t.Fatal("trusted semantic admission widened execution authority")
	}
	if admission.DerivedPlan.Counts.SafeToDelete != 1 || admission.DerivedPlan.Counts.KeepUntilModsetFreeze != 0 {
		t.Fatalf("unexpected trusted semantic derived counts: %+v", admission.DerivedPlan.Counts)
	}
	if len(admission.DerivedPlan.Decisions) != 1 {
		t.Fatalf("unexpected decision count = %d", len(admission.DerivedPlan.Decisions))
	}
	decision := admission.DerivedPlan.Decisions[0]
	if decision.Disposition != DispositionSafeToDelete || decision.DeletionAuthorized || !decision.ImmediatePreDeleteRevalidation || len(decision.Blockers) != 0 {
		t.Fatalf("SAFE_TO_DELETE classification widened authority or retained blockers: %+v", decision)
	}
	if !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != authorityBoundTrustedSemanticAdmissionIdentity(admission) {
		t.Fatal("trusted semantic admission identity is invalid")
	}
}

func TestBuildWithAuthorityBoundTrustedSemanticsRejectsAuthorityAndSemanticCoverageDrift(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	base := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)

	stale := cloneSemanticAuthorityRegistry(base)
	stale.Entries[0].ObservedAtUnix = stale.EvaluationUnix - MaxSemanticAuthorityTTLSeconds - 1
	stale.Entries[0].TTLSeconds = MaxSemanticAuthorityTTLSeconds
	if _, err := BuildWithAuthorityBoundTrustedSemantics(retentionRaw, event134Raw, index, semanticRaw, trustRaw, marshalSemanticAuthorityRegistry(t, stale)); err == nil || !strings.Contains(err.Error(), "semantic authority admission") {
		t.Fatalf("stale authority error = %v", err)
	}

	bundle, err := DecodeStrictJSONBytes[SemanticEvidenceBundle](semanticRaw)
	if err != nil {
		t.Fatalf("decode semantic fixture: %v", err)
	}
	bundle.Records = append([]SemanticEvidenceRecord(nil), bundle.Records[:len(bundle.Records)-1]...)
	incompleteSemanticRaw := marshalSemanticBundle(t, bundle)
	if _, err := BuildWithAuthorityBoundTrustedSemantics(retentionRaw, event134Raw, index, incompleteSemanticRaw, trustRaw, marshalSemanticAuthorityRegistry(t, base)); err == nil || !strings.Contains(err.Error(), "semantic authority admission") {
		t.Fatalf("incomplete semantic coverage error = %v", err)
	}
}

func TestBuildWithAuthorityBoundTrustedSemanticsPreservesCanonicalPlanAndExactRawRegistryBinding(t *testing.T) {
	retentionRaw, event134Raw, index, semanticRaw, trustRaw := semanticAuthorityInputs(t)
	firstRegistry := semanticAuthorityRegistryFixture(t, retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	secondRegistry := cloneSemanticAuthorityRegistry(firstRegistry)
	for left, right := 0, len(secondRegistry.Entries)-1; left < right; left, right = left+1, right-1 {
		secondRegistry.Entries[left], secondRegistry.Entries[right] = secondRegistry.Entries[right], secondRegistry.Entries[left]
	}

	first, err := BuildWithAuthorityBoundTrustedSemantics(retentionRaw, event134Raw, index, semanticRaw, trustRaw, marshalSemanticAuthorityRegistry(t, firstRegistry))
	if err != nil {
		t.Fatalf("first trusted semantic admission error = %v", err)
	}
	second, err := BuildWithAuthorityBoundTrustedSemantics(retentionRaw, event134Raw, index, semanticRaw, trustRaw, marshalSemanticAuthorityRegistry(t, secondRegistry))
	if err != nil {
		t.Fatalf("second trusted semantic admission error = %v", err)
	}
	if first.AuthorityRegistrySHA256 != second.AuthorityRegistrySHA256 || first.DerivedPlan.PlanSHA256 != second.DerivedPlan.PlanSHA256 {
		t.Fatal("authority registry permutation changed canonical trusted semantic semantics")
	}
	if first.AuthorityRegistryRawSHA256 == second.AuthorityRegistryRawSHA256 || first.AdmissionSHA256 == second.AdmissionSHA256 {
		t.Fatal("trusted semantic admission lost exact authority-registry raw byte binding")
	}
}
