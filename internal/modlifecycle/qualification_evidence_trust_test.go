package modlifecycle

import (
	"strings"
	"testing"
)

const qualificationEvaluationUnix = int64(2000)

func TestQualificationEvidenceTrustAdmitsExactIndependentFreshCoverage(t *testing.T) {
	binding, input := qualificationEvidenceTrustFixture(t)
	if err := ValidateQualificationEvidenceTrustBinding(binding, input, qualificationEvaluationUnix); err != nil {
		t.Fatalf("valid qualification evidence trust binding rejected: %v", err)
	}
}

func TestHistoricalQualificationSelfAssertionsNeedIndependentAttestations(t *testing.T) {
	input := qualificationInput()
	decision, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if decision.State != DecisionCleanupCandidateAfterFreeze {
		t.Fatalf("historical self-asserted fixture did not reach cleanup metadata: %+v", decision)
	}
	policy := qualificationPolicy(t)
	if _, err := BuildQualificationEvidenceTrustBinding(input, qualificationEvaluationUnix, policy, nil); err == nil {
		t.Fatal("caller-asserted qualification hashes became trusted without attestations")
	}
}

func TestQualificationEvidenceTrustRejectsCoverageTrustChronologyAndIdentityDrift(t *testing.T) {
	tests := []struct {
		name   string
		mutate func(*QualificationEvidenceTrustBinding)
	}{
		{"coverage", func(b *QualificationEvidenceTrustBinding) { b.Attestations = b.Attestations[:len(b.Attestations)-1] }},
		{"order", func(b *QualificationEvidenceTrustBinding) {
			b.Attestations[0], b.Attestations[1] = b.Attestations[1], b.Attestations[0]
		}},
		{"subject", func(b *QualificationEvidenceTrustBinding) { b.Attestations[0].SubjectID = "drift" }},
		{"evidence", func(b *QualificationEvidenceTrustBinding) { b.Attestations[0].EvidenceSHA256 = strings.Repeat("0", 64) }},
		{"producer", func(b *QualificationEvidenceTrustBinding) { b.Attestations[0].ProducerSHA256 = strings.Repeat("0", 64) }},
		{"reviewer", func(b *QualificationEvidenceTrustBinding) {
			b.Attestations[0].ReviewerSHA256 = b.Attestations[0].ProducerSHA256
		}},
		{"independence", func(b *QualificationEvidenceTrustBinding) { b.Attestations[0].IndependentReview = false }},
		{"completion", func(b *QualificationEvidenceTrustBinding) {
			b.Attestations[0].CompletedUnix = b.Attestations[0].ReviewedUnix + 1
		}},
		{"future review", func(b *QualificationEvidenceTrustBinding) {
			b.Attestations[0].ReviewedUnix = qualificationEvaluationUnix + 1
		}},
		{"expired", func(b *QualificationEvidenceTrustBinding) {
			b.Attestations[0].ExpiresUnix = qualificationEvaluationUnix
		}},
		{"overlong canary", func(b *QualificationEvidenceTrustBinding) {
			b.Attestations[2].ExpiresUnix = b.Attestations[2].ReviewedUnix + 24*60*60 + 1
		}},
		{"attestation hash", func(b *QualificationEvidenceTrustBinding) {
			b.Attestations[0].AttestationSHA256 = strings.Repeat("0", 64)
		}},
		{"input binding", func(b *QualificationEvidenceTrustBinding) { b.InputSHA256 = strings.Repeat("0", 64) }},
		{"decision binding", func(b *QualificationEvidenceTrustBinding) { b.DecisionSHA256 = strings.Repeat("0", 64) }},
		{"binding hash", func(b *QualificationEvidenceTrustBinding) { b.BindingSHA256 = strings.Repeat("0", 64) }},
		{"authority", func(b *QualificationEvidenceTrustBinding) { b.GameOrMO2AccessAuthorized = true }},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			binding, input := qualificationEvidenceTrustFixture(t)
			test.mutate(&binding)
			if err := ValidateQualificationEvidenceTrustBinding(binding, input, qualificationEvaluationUnix); err == nil {
				t.Fatal("qualification evidence drift admitted")
			}
		})
	}
}

func TestQualificationEvidenceTrustBindsEntireMigrationClaimSet(t *testing.T) {
	binding, input := qualificationEvidenceTrustFixture(t)
	input.Migration.RuntimeCompatibilityComplete = false
	if err := ValidateQualificationEvidenceTrustBinding(binding, input, qualificationEvaluationUnix); err == nil {
		t.Fatal("rehashed caller claim-set drift admitted without a matching trusted attestation")
	}
}

func TestQualificationEvidenceTrustPolicyRequiresCanonicalIndependentIdentities(t *testing.T) {
	policy, err := SealQualificationEvidenceTrustPolicy(QualificationEvidenceTrustPolicy{
		SchemaVersion: QualificationEvidenceTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("a", 64),
		TrustedProducerSHA256: []string{strings.Repeat("c", 64), strings.Repeat("b", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("e", 64), strings.Repeat("d", 64)},
	})
	if err != nil {
		t.Fatal(err)
	}
	if policy.TrustRootSHA256 != strings.Repeat("A", 64) || policy.TrustedProducerSHA256[0] != strings.Repeat("B", 64) {
		t.Fatal("qualification trust policy was not canonicalized")
	}
	policy.TrustedReviewerSHA256[0] = policy.TrustedProducerSHA256[0]
	if err := validateSealedQualificationPolicy(policy); err == nil {
		t.Fatal("overlapping producer/reviewer identities admitted")
	}
}

func qualificationEvidenceTrustFixture(t *testing.T) (QualificationEvidenceTrustBinding, Input) {
	t.Helper()
	input := qualificationInput()
	policy := qualificationPolicy(t)
	subjects := qualificationEvidenceSubjects(input)
	attestations := make([]QualificationEvidenceAttestation, len(subjects))
	for index, subject := range subjects {
		var err error
		attestations[index], err = SealQualificationEvidenceAttestation(policy, QualificationEvidenceAttestation{
			SubjectType: subject.SubjectType, SubjectID: subject.SubjectID, EvidenceSHA256: subject.EvidenceSHA256,
			ProducerSHA256: policy.TrustedProducerSHA256[index], ReviewerSHA256: policy.TrustedReviewerSHA256[index],
			CompletedUnix: 1800, ReviewedUnix: 1900, ExpiresUnix: 2100, IndependentReview: true,
		})
		if err != nil {
			t.Fatal(err)
		}
	}
	binding, err := BuildQualificationEvidenceTrustBinding(input, qualificationEvaluationUnix, policy, attestations)
	if err != nil {
		t.Fatal(err)
	}
	return binding, input
}

func qualificationPolicy(t *testing.T) QualificationEvidenceTrustPolicy {
	t.Helper()
	policy, err := SealQualificationEvidenceTrustPolicy(QualificationEvidenceTrustPolicy{
		SchemaVersion: QualificationEvidenceTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("F", 64),
		TrustedProducerSHA256: []string{strings.Repeat("1", 64), strings.Repeat("2", 64), strings.Repeat("3", 64), strings.Repeat("4", 64), strings.Repeat("5", 64), strings.Repeat("A", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("6", 64), strings.Repeat("7", 64), strings.Repeat("8", 64), strings.Repeat("9", 64), strings.Repeat("0", 64), strings.Repeat("B", 64)},
	})
	if err != nil {
		t.Fatal(err)
	}
	return policy
}

func qualificationInput() Input {
	input := Input{
		SchemaVersion: InputSchemaVersion, Current: baseState("old", "lineage-a", "1.0", 'B'),
		Candidate: baseState("new", "lineage-b", "2.0", 'C'), Relationship: RelationshipDirectSuccessor,
		Migration: completeMigration(),
	}
	input.Migration.CanaryQualified = true
	input.Migration.CanaryEvidenceSHA256 = testSHA('2')
	input.Migration.RollbackQualified = true
	input.Migration.RollbackEvidenceSHA256 = testSHA('3')
	input.Migration.ModsetFreezeQualified = true
	input.Migration.ModsetFreezeEvidenceSHA256 = testSHA('4')
	input.Migration.CleanupEvidenceComplete = true
	input.Migration.CleanupEvidenceSHA256 = testSHA('5')
	return input
}
