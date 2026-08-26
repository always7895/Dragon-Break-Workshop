package retentionplan

import (
	"strings"
	"testing"
)

func TestBuildWithTypedSemanticEvidenceTypesCompleteCoverageWithoutTrust(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	retentionRaw := marshalRetentionFixture(t, input)
	bundle := semanticEvidenceFixture(input.EvaluationUnix)

	admission, err := BuildWithTypedSemanticEvidence(retentionRaw, event134Raw, index, bundle)
	if err != nil {
		t.Fatalf("BuildWithTypedSemanticEvidence() error = %v", err)
	}
	if !admission.CompleteArtifactCoverage || !admission.SemanticEvidenceTypingComplete {
		t.Fatalf("semantic evidence typing is incomplete: %+v", admission)
	}
	if admission.SemanticEvidenceTrustComplete || admission.CallerSemanticClaimsAuthoritative || admission.StrictAdmissionSafeToDeleteEnabled {
		t.Fatal("typed-only semantic subgate must not claim trust or enable strict SAFE_TO_DELETE")
	}
	if admission.DeletionExecutorIncluded || safetyBoundaryOpened(admission.Safety) {
		t.Fatal("typed-only semantic subgate widened execution authority")
	}
	if admission.DerivedPlan.Counts.SafeToDelete != 0 || admission.DerivedPlan.Counts.KeepUntilModsetFreeze != 1 {
		t.Fatalf("unexpected derived counts: %+v", admission.DerivedPlan.Counts)
	}
	decision := admission.DerivedPlan.Decisions[0]
	if decision.Disposition != DispositionKeepUntilFreeze {
		t.Fatalf("derived disposition = %q, want %q", decision.Disposition, DispositionKeepUntilFreeze)
	}
	if len(decision.Blockers) != 1 || decision.Blockers[0] != BlockSemanticEvidenceTrust {
		t.Fatalf("derived blockers = %#v", decision.Blockers)
	}
	if decision.ImmediatePreDeleteRevalidation || decision.DeletionAuthorized {
		t.Fatal("typed-only semantic subgate retained deletion authority")
	}
	if len(admission.Artifacts) != 1 || !admission.Artifacts[0].CompleteKindCoverage || !admission.Artifacts[0].EvidenceTypingComplete || len(admission.Artifacts[0].Records) != 4 {
		t.Fatalf("unexpected typed artifact evidence: %+v", admission.Artifacts)
	}
	if !validUpperSHA256(admission.SemanticEvidenceBundleSHA256) || !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != semanticEvidenceAdmissionIdentity(admission) {
		t.Fatal("semantic admission identity is invalid or non-deterministic")
	}
}

func TestBuildWithTypedSemanticEvidenceRejectsSubjectDrift(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	bundle := semanticEvidenceFixture(input.EvaluationUnix)
	bundle.Records[0].SubjectContentSHA256 = strings.Repeat("1", 64)

	_, err := BuildWithTypedSemanticEvidence(marshalRetentionFixture(t, input), event134Raw, index, bundle)
	if err == nil || !strings.Contains(err.Error(), "subject binding mismatch") {
		t.Fatalf("subject drift error = %v", err)
	}
}

func TestBuildWithTypedSemanticEvidenceRejectsEvidenceIdentityDrift(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	bundle := semanticEvidenceFixture(input.EvaluationUnix)
	bundle.Records[0].EvidenceSHA256 = strings.Repeat("1", 64)

	_, err := BuildWithTypedSemanticEvidence(marshalRetentionFixture(t, input), event134Raw, index, bundle)
	if err == nil || !strings.Contains(err.Error(), "evidence identity does not match") {
		t.Fatalf("evidence identity drift error = %v", err)
	}
}

func TestBuildWithTypedSemanticEvidenceRejectsExpiredEvidence(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	bundle := semanticEvidenceFixture(input.EvaluationUnix)
	bundle.Records[0].ExpiresAtUnix = input.EvaluationUnix - 1

	_, err := BuildWithTypedSemanticEvidence(marshalRetentionFixture(t, input), event134Raw, index, bundle)
	if err == nil || !strings.Contains(err.Error(), "stale or has an invalid validity interval") {
		t.Fatalf("expired evidence error = %v", err)
	}
}

func TestBuildWithTypedSemanticEvidenceRequiresExactFourKindCoverage(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	bundle := semanticEvidenceFixture(input.EvaluationUnix)
	bundle.Records = bundle.Records[:3]

	_, err := BuildWithTypedSemanticEvidence(marshalRetentionFixture(t, input), event134Raw, index, bundle)
	if err == nil || !strings.Contains(err.Error(), "exact four-kind artifact coverage") {
		t.Fatalf("incomplete coverage error = %v", err)
	}
}

func TestBuildWithTypedSemanticEvidenceRejectsDuplicateKindCoverage(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	bundle := semanticEvidenceFixture(input.EvaluationUnix)
	bundle.Records[3].Kind = SemanticKindRollback
	bundle.Records[3].EvidenceSHA256 = strings.Repeat("E", 64)

	_, err := BuildWithTypedSemanticEvidence(marshalRetentionFixture(t, input), event134Raw, index, bundle)
	if err == nil || !strings.Contains(err.Error(), "duplicate semantic evidence kind") {
		t.Fatalf("duplicate kind error = %v", err)
	}
}

func TestBuildWithTypedSemanticEvidenceIsPermutationDeterministic(t *testing.T) {
	event134Raw, index := event134Fixture(t)
	input := strictRetentionFixture()
	retentionRaw := marshalRetentionFixture(t, input)
	firstBundle := semanticEvidenceFixture(input.EvaluationUnix)
	secondBundle := semanticEvidenceFixture(input.EvaluationUnix)
	for left, right := 0, len(secondBundle.Records)-1; left < right; left, right = left+1, right-1 {
		secondBundle.Records[left], secondBundle.Records[right] = secondBundle.Records[right], secondBundle.Records[left]
	}

	first, err := BuildWithTypedSemanticEvidence(retentionRaw, event134Raw, index, firstBundle)
	if err != nil {
		t.Fatalf("first semantic admission error = %v", err)
	}
	second, err := BuildWithTypedSemanticEvidence(retentionRaw, event134Raw, index, secondBundle)
	if err != nil {
		t.Fatalf("second semantic admission error = %v", err)
	}
	if first.SemanticEvidenceBundleSHA256 != second.SemanticEvidenceBundleSHA256 || first.AdmissionSHA256 != second.AdmissionSHA256 || first.DerivedPlan.PlanSHA256 != second.DerivedPlan.PlanSHA256 {
		t.Fatal("semantic evidence permutation changed deterministic identities")
	}
}

func semanticEvidenceFixture(evaluationUnix int64) SemanticEvidenceBundle {
	observed := evaluationUnix - 60
	expires := evaluationUnix + 3600
	return SemanticEvidenceBundle{
		SchemaVersion:  SemanticEvidenceBundleSchemaVersion,
		EvaluationUnix: evaluationUnix,
		Records: []SemanticEvidenceRecord{
			{
				ID:                   "semantic-installed",
				ArtifactID:           "archive:old",
				WorkProductID:        "archive-old",
				SubjectContentSHA256: strings.Repeat("B", 64),
				Kind:                 SemanticKindInstalledState,
				Outcome:              InstalledNotInstalled,
				EvidenceSHA256:       strings.Repeat("C", 64),
				ObservedAtUnix:       observed,
				ExpiresAtUnix:        expires,
			},
			{
				ID:                   "semantic-replacement",
				ArtifactID:           "archive:old",
				WorkProductID:        "archive-old",
				SubjectContentSHA256: strings.Repeat("B", 64),
				Kind:                 SemanticKindReplacementCoverage,
				Outcome:              ReplacementFullyReplaced,
				EvidenceSHA256:       strings.Repeat("D", 64),
				ObservedAtUnix:       observed,
				ExpiresAtUnix:        expires,
			},
			{
				ID:                   "semantic-rollback",
				ArtifactID:           "archive:old",
				WorkProductID:        "archive-old",
				SubjectContentSHA256: strings.Repeat("B", 64),
				Kind:                 SemanticKindRollback,
				Outcome:              SemanticOutcomeComplete,
				EvidenceSHA256:       strings.Repeat("E", 64),
				ObservedAtUnix:       observed,
				ExpiresAtUnix:        expires,
			},
			{
				ID:                   "semantic-freeze",
				ArtifactID:           "archive:old",
				WorkProductID:        "archive-old",
				SubjectContentSHA256: strings.Repeat("B", 64),
				Kind:                 SemanticKindModsetFreeze,
				Outcome:              SemanticOutcomeComplete,
				EvidenceSHA256:       strings.Repeat("F", 64),
				ObservedAtUnix:       observed,
				ExpiresAtUnix:        expires,
			},
		},
	}
}
