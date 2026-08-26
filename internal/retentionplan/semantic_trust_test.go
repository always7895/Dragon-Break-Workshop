package retentionplan

import (
	"encoding/json"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/workproductindex"
)

func TestBuildWithTrustedSemanticEvidenceEnablesClassificationWithoutDeletionAuthority(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	retentionRaw := marshalRetentionFixture(t, input)
	semanticBundle := semanticEvidenceFixture(input.EvaluationUnix)
	semanticRaw := marshalSemanticBundle(t, semanticBundle)
	trustRaw := marshalSemanticTrustFixture(t, retentionRaw, event134Raw, index, semanticRaw, semanticBundle)

	admission, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, index, semanticRaw, trustRaw)
	if err != nil {
		t.Fatalf("BuildWithTrustedSemanticEvidence() error = %v", err)
	}
	if !admission.CompleteSemanticRecordCoverage || !admission.SemanticEvidenceTypingComplete || !admission.SemanticEvidenceTrustComplete || !admission.StrictAdmissionSafeToDeleteEnabled {
		t.Fatalf("trusted semantic admission is incomplete: %+v", admission)
	}
	if admission.CallerSemanticClaimsAuthoritative || admission.DeletionExecutorIncluded || !admission.ImmediatePreDeleteRevalidation || safetyBoundaryOpened(admission.Safety) {
		t.Fatal("trusted semantic admission widened authority or weakened revalidation")
	}
	if admission.DerivedPlan.Counts.SafeToDelete != 1 || admission.DerivedPlan.Counts.KeepUntilModsetFreeze != 0 {
		t.Fatalf("unexpected trusted derived counts: %+v", admission.DerivedPlan.Counts)
	}
	decision := admission.DerivedPlan.Decisions[0]
	if decision.Disposition != DispositionSafeToDelete || !decision.ImmediatePreDeleteRevalidation || decision.DeletionAuthorized {
		t.Fatalf("trusted classification has unsafe decision: %+v", decision)
	}
	if !validUpperSHA256(admission.SemanticTrustBundleRawSHA256) || !validUpperSHA256(admission.SemanticTrustBundleSHA256) || !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != semanticTrustAdmissionIdentity(admission) {
		t.Fatal("trusted semantic admission identity is invalid")
	}
}

func TestBuildWithTrustedSemanticEvidenceRejectsRevokedSyntheticAndIncompleteReview(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	retentionRaw := marshalRetentionFixture(t, input)
	semanticBundle := semanticEvidenceFixture(input.EvaluationUnix)
	semanticRaw := marshalSemanticBundle(t, semanticBundle)
	baseBundle := semanticTrustFixture(t, retentionRaw, event134Raw, index, semanticRaw, semanticBundle)

	cases := []struct {
		name   string
		mutate func(*SemanticTrustBundle)
	}{
		{name: "revoked", mutate: func(bundle *SemanticTrustBundle) { bundle.Assertions[0].Revoked = true }},
		{name: "synthetic", mutate: func(bundle *SemanticTrustBundle) { bundle.Assertions[0].Synthetic = true }},
		{name: "incomplete_review", mutate: func(bundle *SemanticTrustBundle) { bundle.Assertions[0].ReviewComplete = false }},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			bundle := baseBundle
			bundle.Assertions = append([]SemanticTrustAssertion(nil), baseBundle.Assertions...)
			tc.mutate(&bundle)
			_, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, index, semanticRaw, marshalTrustBundle(t, bundle))
			if err == nil || !strings.Contains(err.Error(), "incomplete, revoked, or synthetic") {
				t.Fatalf("error = %v", err)
			}
		})
	}
}

func TestBuildWithTrustedSemanticEvidenceRejectsStaleOrMissingPrimaryCoverage(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	retentionRaw := marshalRetentionFixture(t, input)
	semanticBundle := semanticEvidenceFixture(input.EvaluationUnix)
	semanticRaw := marshalSemanticBundle(t, semanticBundle)
	baseBundle := semanticTrustFixture(t, retentionRaw, event134Raw, index, semanticRaw, semanticBundle)

	stale := baseBundle
	stale.Assertions = append([]SemanticTrustAssertion(nil), baseBundle.Assertions...)
	stale.Assertions[0].ObservedAtUnix = input.EvaluationUnix - MaxSemanticTrustTTLSeconds - 1
	stale.Assertions[0].TTLSeconds = MaxSemanticTrustTTLSeconds
	if _, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, index, semanticRaw, marshalTrustBundle(t, stale)); err == nil || !strings.Contains(err.Error(), "stale or has invalid bounded TTL") {
		t.Fatalf("stale trust error = %v", err)
	}

	secondaryOnly := baseBundle
	secondaryOnly.Assertions = append([]SemanticTrustAssertion(nil), baseBundle.Assertions...)
	secondaryOnly.Assertions[0].TrustState = SemanticTrustSecondary
	if _, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, index, semanticRaw, marshalTrustBundle(t, secondaryOnly)); err == nil || !strings.Contains(err.Error(), "lacks trusted-primary provenance coverage") {
		t.Fatalf("missing primary error = %v", err)
	}
}

func TestBuildWithTrustedSemanticEvidenceRejectsSubjectDriftAndDisagreement(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	retentionRaw := marshalRetentionFixture(t, input)
	semanticBundle := semanticEvidenceFixture(input.EvaluationUnix)
	semanticRaw := marshalSemanticBundle(t, semanticBundle)
	baseBundle := semanticTrustFixture(t, retentionRaw, event134Raw, index, semanticRaw, semanticBundle)

	drift := baseBundle
	drift.Assertions = append([]SemanticTrustAssertion(nil), baseBundle.Assertions...)
	drift.Assertions[0].EvidenceSHA256 = strings.Repeat("0", 64)
	if _, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, index, semanticRaw, marshalTrustBundle(t, drift)); err == nil || !strings.Contains(err.Error(), "subject binding mismatch") {
		t.Fatalf("subject drift error = %v", err)
	}

	disagreement := baseBundle
	disagreement.Disagreements = []SemanticTrustDisagreement{{
		SemanticEvidenceID:   baseBundle.Assertions[0].SemanticEvidenceID,
		SourceIDs:            []string{"source-a", "source-b"},
		EvidenceSHA256:       strings.Repeat("3", 64),
		ReviewEvidenceSHA256: strings.Repeat("4", 64),
	}}
	if _, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, index, semanticRaw, marshalTrustBundle(t, disagreement)); err == nil || !strings.Contains(err.Error(), "unresolved disagreement") {
		t.Fatalf("disagreement error = %v", err)
	}
}

func TestBuildWithTrustedSemanticEvidencePreservesCanonicalIdentityAcrossAssertionPermutation(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	retentionRaw := marshalRetentionFixture(t, input)
	semanticBundle := semanticEvidenceFixture(input.EvaluationUnix)
	semanticRaw := marshalSemanticBundle(t, semanticBundle)
	firstBundle := semanticTrustFixture(t, retentionRaw, event134Raw, index, semanticRaw, semanticBundle)
	secondBundle := firstBundle
	secondBundle.Assertions = append([]SemanticTrustAssertion(nil), firstBundle.Assertions...)
	for left, right := 0, len(secondBundle.Assertions)-1; left < right; left, right = left+1, right-1 {
		secondBundle.Assertions[left], secondBundle.Assertions[right] = secondBundle.Assertions[right], secondBundle.Assertions[left]
	}

	first, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, index, semanticRaw, marshalTrustBundle(t, firstBundle))
	if err != nil {
		t.Fatalf("first trusted admission error = %v", err)
	}
	second, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, index, semanticRaw, marshalTrustBundle(t, secondBundle))
	if err != nil {
		t.Fatalf("second trusted admission error = %v", err)
	}
	if first.SemanticTrustBundleSHA256 != second.SemanticTrustBundleSHA256 || first.DerivedPlan.PlanSHA256 != second.DerivedPlan.PlanSHA256 {
		t.Fatal("semantic trust assertion permutation changed canonical semantics")
	}
	if first.SemanticTrustBundleRawSHA256 == second.SemanticTrustBundleRawSHA256 || first.AdmissionSHA256 == second.AdmissionSHA256 {
		t.Fatal("semantic trust exact raw byte binding did not capture assertion-order drift")
	}
}

func TestBuildWithTrustedSemanticEvidenceRejectsNonCanonicalTrustJSON(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	retentionRaw := marshalRetentionFixture(t, input)
	semanticBundle := semanticEvidenceFixture(input.EvaluationUnix)
	semanticRaw := marshalSemanticBundle(t, semanticBundle)
	bundle := semanticTrustFixture(t, retentionRaw, event134Raw, index, semanticRaw, semanticBundle)
	raw := marshalTrustBundle(t, bundle)
	raw = []byte(strings.Replace(string(raw), `"schema_version"`, `"Schema_version"`, 1))
	_, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, index, semanticRaw, raw)
	if err == nil || !strings.Contains(err.Error(), "canonical lowercase snake_case") {
		t.Fatalf("noncanonical trust JSON error = %v", err)
	}
}

func semanticTrustFixture(t *testing.T, retentionRaw, event134Raw []byte, index workproductindex.IndexDocument, semanticRaw []byte, semanticBundle SemanticEvidenceBundle) SemanticTrustBundle {
	t.Helper()
	rawAdmission, err := BuildWithTypedSemanticEvidenceRaw(retentionRaw, event134Raw, index, semanticRaw)
	if err != nil {
		t.Fatalf("build raw admission for trust fixture: %v", err)
	}
	assertions := make([]SemanticTrustAssertion, 0, len(semanticBundle.Records))
	for i, record := range semanticBundle.Records {
		sourceHash := strings.Repeat(string("123456789ABCDEF0"[i%16]), 64)
		reviewHash := strings.Repeat(string("FEDCBA9876543210"[i%16]), 64)
		assertions = append(assertions, SemanticTrustAssertion{
			SemanticEvidenceID:      record.ID,
			ArtifactID:              record.ArtifactID,
			Kind:                    record.Kind,
			EvidenceSHA256:          record.EvidenceSHA256,
			SourceID:                "source-" + record.Kind,
			TrustState:              SemanticTrustPrimary,
			ProvenanceState:         SemanticProvenanceOriginVerified,
			SourceAttestationSHA256: sourceHash,
			ReviewerID:              "reviewer-" + record.Kind,
			ReviewEvidenceSHA256:    reviewHash,
			ObservedAtUnix:          semanticBundle.EvaluationUnix - 30,
			TTLSeconds:              3600,
			ReviewComplete:          true,
		})
	}
	return SemanticTrustBundle{
		SchemaVersion:              SemanticTrustBundleSchemaVersion,
		EvaluationUnix:             semanticBundle.EvaluationUnix,
		SemanticRawAdmissionSHA256: rawAdmission.AdmissionSHA256,
		Assertions:                 assertions,
	}
}

func marshalSemanticTrustFixture(t *testing.T, retentionRaw, event134Raw []byte, index workproductindex.IndexDocument, semanticRaw []byte, semanticBundle SemanticEvidenceBundle) []byte {
	t.Helper()
	return marshalTrustBundle(t, semanticTrustFixture(t, retentionRaw, event134Raw, index, semanticRaw, semanticBundle))
}

func marshalSemanticBundle(t *testing.T, bundle SemanticEvidenceBundle) []byte {
	t.Helper()
	raw, err := json.Marshal(bundle)
	if err != nil {
		t.Fatalf("marshal semantic bundle: %v", err)
	}
	return raw
}

func marshalTrustBundle(t *testing.T, bundle SemanticTrustBundle) []byte {
	t.Helper()
	raw, err := json.Marshal(bundle)
	if err != nil {
		t.Fatalf("marshal trust bundle: %v", err)
	}
	return raw
}
