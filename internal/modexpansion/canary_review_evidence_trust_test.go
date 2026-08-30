package modexpansion

import (
	"strings"
	"testing"
)

func TestCanaryReviewEvidenceTrustAdmitsExactIndependentFreshCoverage(t *testing.T) {
	binding, pressurePlan, bundle := canaryReviewEvidenceTrustFixture(t)
	if err := ValidateCanaryReviewEvidenceTrustBinding(binding, pressurePlan, bundle); err != nil {
		t.Fatalf("valid canary review evidence trust binding rejected: %v", err)
	}
}

func TestHistoricalCanarySelfAssertionsNeedIndependentAttestations(t *testing.T) {
	pressurePlan, bundle := testCanaryProposalFixture(t)
	if _, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle); err != nil {
		t.Fatal(err)
	}
	policy := canaryReviewEvidencePolicy(t)
	if _, err := BuildCanaryReviewEvidenceTrustBinding(pressurePlan, bundle, policy, nil); err == nil {
		t.Fatal("caller-supplied canary review hashes became trusted without independent attestations")
	}
}

func TestCanaryReviewEvidenceTrustRejectsCoverageTrustChronologyAndIdentityDrift(t *testing.T) {
	tests := []struct {
		name   string
		mutate func(*CanaryReviewEvidenceTrustBinding)
	}{
		{"coverage", func(b *CanaryReviewEvidenceTrustBinding) { b.Attestations = b.Attestations[:len(b.Attestations)-1] }},
		{"order", func(b *CanaryReviewEvidenceTrustBinding) {
			b.Attestations[0], b.Attestations[1] = b.Attestations[1], b.Attestations[0]
		}},
		{"subject type", func(b *CanaryReviewEvidenceTrustBinding) {
			b.Attestations[0].SubjectType = CanaryCandidateReviewEvidenceSubject
		}},
		{"subject id", func(b *CanaryReviewEvidenceTrustBinding) { b.Attestations[0].SubjectID = "drift" }},
		{"claim set", func(b *CanaryReviewEvidenceTrustBinding) { b.Attestations[0].EvidenceSHA256 = strings.Repeat("0", 64) }},
		{"review evidence", func(b *CanaryReviewEvidenceTrustBinding) { b.Attestations[1].EvidenceSHA256 = strings.Repeat("0", 64) }},
		{"effect evidence", func(b *CanaryReviewEvidenceTrustBinding) { b.Attestations[2].EvidenceSHA256 = strings.Repeat("0", 64) }},
		{"rollback evidence", func(b *CanaryReviewEvidenceTrustBinding) { b.Attestations[4].EvidenceSHA256 = strings.Repeat("0", 64) }},
		{"cleanup evidence", func(b *CanaryReviewEvidenceTrustBinding) { b.Attestations[6].EvidenceSHA256 = strings.Repeat("0", 64) }},
		{"policy", func(b *CanaryReviewEvidenceTrustBinding) { b.Attestations[0].PolicySHA256 = strings.Repeat("0", 64) }},
		{"producer", func(b *CanaryReviewEvidenceTrustBinding) { b.Attestations[0].ProducerSHA256 = strings.Repeat("0", 64) }},
		{"reviewer", func(b *CanaryReviewEvidenceTrustBinding) {
			b.Attestations[0].ReviewerSHA256 = b.Attestations[0].ProducerSHA256
		}},
		{"independence", func(b *CanaryReviewEvidenceTrustBinding) { b.Attestations[0].IndependentReview = false }},
		{"completion", func(b *CanaryReviewEvidenceTrustBinding) { b.Attestations[0].CompletedUnix++ }},
		{"review before completion", func(b *CanaryReviewEvidenceTrustBinding) {
			b.Attestations[0].ReviewedUnix = b.Attestations[0].CompletedUnix - 1
		}},
		{"future review", func(b *CanaryReviewEvidenceTrustBinding) { b.Attestations[0].ReviewedUnix = testEvaluationUnix + 1 }},
		{"expired", func(b *CanaryReviewEvidenceTrustBinding) { b.Attestations[0].ExpiresUnix = testEvaluationUnix }},
		{"overlong", func(b *CanaryReviewEvidenceTrustBinding) { b.Attestations[0].ExpiresUnix = 1401 }},
		{"attestation hash", func(b *CanaryReviewEvidenceTrustBinding) {
			b.Attestations[0].AttestationSHA256 = strings.Repeat("0", 64)
		}},
		{"pressure binding", func(b *CanaryReviewEvidenceTrustBinding) {
			b.PressureBoundExpansionPlanSHA256 = strings.Repeat("0", 64)
		}},
		{"bundle binding", func(b *CanaryReviewEvidenceTrustBinding) { b.CanaryReviewBundleSHA256 = strings.Repeat("0", 64) }},
		{"proposal binding", func(b *CanaryReviewEvidenceTrustBinding) {
			b.CanaryRollbackCleanupProposalSHA256 = strings.Repeat("0", 64)
		}},
		{"evaluation", func(b *CanaryReviewEvidenceTrustBinding) { b.EvaluationUnix++ }},
		{"binding hash", func(b *CanaryReviewEvidenceTrustBinding) { b.BindingSHA256 = strings.Repeat("0", 64) }},
		{"runtime authority", func(b *CanaryReviewEvidenceTrustBinding) { b.RuntimeActionAuthorized = true }},
		{"game authority", func(b *CanaryReviewEvidenceTrustBinding) { b.GameOrMO2AccessAuthorized = true }},
		{"filesystem authority", func(b *CanaryReviewEvidenceTrustBinding) { b.FilesystemMutationAuthorized = true }},
		{"capacity authority", func(b *CanaryReviewEvidenceTrustBinding) { b.CapacityConsumptionAuthorized = true }},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			binding, pressurePlan, bundle := canaryReviewEvidenceTrustFixture(t)
			test.mutate(&binding)
			if err := ValidateCanaryReviewEvidenceTrustBinding(binding, pressurePlan, bundle); err == nil {
				t.Fatal("canary review evidence trust drift admitted")
			}
		})
	}
}

func TestCanaryReviewEvidenceTrustRejectsRehashedCallerEvidenceDrift(t *testing.T) {
	binding, pressurePlan, bundle := canaryReviewEvidenceTrustFixture(t)
	bundle.Candidates[0].Cleanup[0].EvidenceSHA256 = strings.Repeat("0", 64)
	bundle.Candidates[0].ReviewSHA256 = canaryCandidateReviewIdentity(bundle.Candidates[0])
	bundle.BundleSHA256 = canaryReviewBundleIdentity(bundle)
	if _, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle); err != nil {
		t.Fatalf("historical canary validator rejected rehashed evidence fixture: %v", err)
	}
	if err := ValidateCanaryReviewEvidenceTrustBinding(binding, pressurePlan, bundle); err == nil {
		t.Fatal("rehashed caller cleanup evidence drift admitted without matching trusted attestations")
	}
}

func TestCanaryReviewEvidenceTrustPolicyRequiresCanonicalIndependentIdentities(t *testing.T) {
	policy, err := SealCanaryReviewEvidenceTrustPolicy(CanaryReviewEvidenceTrustPolicy{
		SchemaVersion:         CanaryReviewEvidenceTrustPolicySchemaVersion,
		TrustRootSHA256:       testProviderSHA("canary-trust-root"),
		TrustedProducerSHA256: []string{strings.ToLower(testProviderSHA("canary-producer-b")), strings.ToLower(testProviderSHA("canary-producer-a"))},
		TrustedReviewerSHA256: []string{strings.ToLower(testProviderSHA("canary-reviewer-b")), strings.ToLower(testProviderSHA("canary-reviewer-a"))},
	})
	if err != nil {
		t.Fatal(err)
	}
	if policy.TrustedProducerSHA256[0] >= policy.TrustedProducerSHA256[1] || policy.TrustedReviewerSHA256[0] >= policy.TrustedReviewerSHA256[1] {
		t.Fatal("canary review trust identities were not canonicalized")
	}
	policy.TrustedReviewerSHA256[0] = policy.TrustedProducerSHA256[0]
	if err := validateSealedCanaryReviewEvidenceTrustPolicy(policy); err == nil {
		t.Fatal("overlapping producer/reviewer identities admitted")
	}
}

func canaryReviewEvidenceTrustFixture(t *testing.T) (CanaryReviewEvidenceTrustBinding, PressureBoundExpansionPlan, CanaryReviewBundle) {
	t.Helper()
	pressurePlan, bundle := testCanaryProposalFixture(t)
	policy := canaryReviewEvidencePolicy(t)
	subjects := canaryReviewEvidenceSubjects(bundle)
	attestations := make([]CanaryReviewEvidenceAttestation, len(subjects))
	for index, subject := range subjects {
		var err error
		attestations[index], err = SealCanaryReviewEvidenceAttestation(policy, CanaryReviewEvidenceAttestation{
			SubjectType: subject.SubjectType, SubjectID: subject.SubjectID, EvidenceSHA256: subject.EvidenceSHA256,
			ProducerSHA256: policy.TrustedProducerSHA256[0], ReviewerSHA256: policy.TrustedReviewerSHA256[0],
			CompletedUnix: subject.CompletedUnix, ReviewedUnix: 950, ExpiresUnix: 1200, IndependentReview: true,
		})
		if err != nil {
			t.Fatal(err)
		}
	}
	binding, err := BuildCanaryReviewEvidenceTrustBinding(pressurePlan, bundle, policy, attestations)
	if err != nil {
		t.Fatal(err)
	}
	return binding, pressurePlan, bundle
}

func canaryReviewEvidencePolicy(t *testing.T) CanaryReviewEvidenceTrustPolicy {
	t.Helper()
	policy, err := SealCanaryReviewEvidenceTrustPolicy(CanaryReviewEvidenceTrustPolicy{
		SchemaVersion:         CanaryReviewEvidenceTrustPolicySchemaVersion,
		TrustRootSHA256:       testProviderSHA("canary-review-evidence-trust-root"),
		TrustedProducerSHA256: []string{testProviderSHA("trusted-canary-review-producer")},
		TrustedReviewerSHA256: []string{testProviderSHA("trusted-canary-review-reviewer")},
	})
	if err != nil {
		t.Fatal(err)
	}
	return policy
}
