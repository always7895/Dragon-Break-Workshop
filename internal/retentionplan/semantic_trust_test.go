package retentionplan

import (
	"encoding/json"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/workproductindex"
)

func TestBuildWithTrustedSemanticEvidenceBindsEvidenceWithoutCompletingAuthorityTrust(t *testing.T) {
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
	if !admission.CompleteSemanticRecordCoverage || !admission.SemanticEvidenceTypingComplete || !admission.SemanticTrustEvidenceBindingComplete {
		t.Fatalf("semantic trust evidence binding is incomplete: %+v", admission)
	}
	if admission.TrustedAuthorityRegistryBound || admission.SemanticEvidenceTrustComplete || admission.StrictAdmissionSafeToDeleteEnabled {
		t.Fatal("evidence binding must not self-establish authority trust or SAFE_TO_DELETE")
	}
	if admission.CallerSemanticClaimsAuthoritative || admission.DeletionExecutorIncluded || !admission.ImmediatePreDeleteRevalidation || safetyBoundaryOpened(admission.Safety) {
		t.Fatal("semantic trust evidence admission widened authority or weakened future revalidation")
	}
	if admission.DerivedPlan.Counts.SafeToDelete != 0 || admission.DerivedPlan.Counts.KeepUntilModsetFreeze != 1 {
		t.Fatalf("unexpected evidence-bound derived counts: %+v", admission.DerivedPlan.Counts)
	}
	decision := admission.DerivedPlan.Decisions[0]
	if decision.Disposition != DispositionKeepUntilFreeze || decision.DeletionAuthorized {
		t.Fatalf("evidence-bound classification has unsafe decision: %+v", decision)
	}
	if len(decision.Blockers) != 1 || decision.Blockers[0] != BlockSemanticEvidenceTrust {
		t.Fatalf("evidence-bound blockers = %#v", decision.Blockers)
	}
	if !validUpperSHA256(admission.SemanticTrustBundleRawSHA256) || !validUpperSHA256(admission.SemanticTrustBundleSHA256) || !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != semanticTrustAdmissionIdentity(admission) {
		t.Fatal("semantic trust evidence admission identity is invalid")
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

func TestBuildWithTrustedSemanticEvidenceRejectsUnboundSourceOrReviewEvidence(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	retentionRaw := marshalRetentionFixture(t, input)
	semanticBundle := semanticEvidenceFixture(input.EvaluationUnix)
	semanticRaw := marshalSemanticBundle(t, semanticBundle)
	baseBundle := semanticTrustFixture(t, retentionRaw, event134Raw, index, semanticRaw, semanticBundle)

	unknown := baseBundle
	unknown.Assertions = append([]SemanticTrustAssertion(nil), baseBundle.Assertions...)
	unknown.Assertions[0].SourceEvidenceID = "evidence-missing"
	if _, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, index, semanticRaw, marshalTrustBundle(t, unknown)); err == nil || !strings.Contains(err.Error(), "unknown Event134 source/review evidence") {
		t.Fatalf("unknown source evidence error = %v", err)
	}

	drift := baseBundle
	drift.Assertions = append([]SemanticTrustAssertion(nil), baseBundle.Assertions...)
	drift.Assertions[0].ReviewEvidenceSHA256 = strings.Repeat("9", 64)
	if _, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, index, semanticRaw, marshalTrustBundle(t, drift)); err == nil || !strings.Contains(err.Error(), "do not match exact Event134 evidence") {
		t.Fatalf("review evidence identity drift error = %v", err)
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
	evidenceByHash := make(map[string]workproductindex.IndexedEvidenceRecord, len(index.Evidence))
	for _, evidence := range index.Evidence {
		evidenceByHash[strings.ToUpper(evidence.ContentSHA256)] = evidence
	}
	assertions := make([]SemanticTrustAssertion, 0, len(semanticBundle.Records))
	for _, record := range semanticBundle.Records {
		var sourceHash, reviewHash string
		switch record.Kind {
		case SemanticKindInstalledState:
			sourceHash, reviewHash = strings.Repeat("D", 64), strings.Repeat("E", 64)
		case SemanticKindReplacementCoverage:
			sourceHash, reviewHash = strings.Repeat("C", 64), strings.Repeat("E", 64)
		case SemanticKindRollback:
			sourceHash, reviewHash = strings.Repeat("C", 64), strings.Repeat("D", 64)
		case SemanticKindModsetFreeze:
			sourceHash, reviewHash = strings.Repeat("C", 64), strings.Repeat("D", 64)
		default:
			t.Fatalf("unexpected semantic kind %q", record.Kind)
		}
		sourceEvidence, sourceOK := evidenceByHash[sourceHash]
		reviewEvidence, reviewOK := evidenceByHash[reviewHash]
		if !sourceOK || !reviewOK {
			t.Fatalf("trust fixture lacks Event134 evidence for %q", record.Kind)
		}
		assertions = append(assertions, SemanticTrustAssertion{
			SemanticEvidenceID:      record.ID,
			ArtifactID:              record.ArtifactID,
			Kind:                    record.Kind,
			EvidenceSHA256:          record.EvidenceSHA256,
			SourceID:                "source-" + record.Kind,
			TrustState:              SemanticTrustPrimary,
			ProvenanceState:         SemanticProvenanceOriginVerified,
			SourceEvidenceID:        sourceEvidence.ID,
			SourceAttestationSHA256: sourceHash,
			ReviewerID:              "reviewer-" + record.Kind,
			ReviewEvidenceID:        reviewEvidence.ID,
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
