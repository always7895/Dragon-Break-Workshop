package modexpansion

import (
	"strings"
	"testing"
)

const providerAssertionTrustEvaluationUnix = int64(1100)

func TestReplacementProviderAssertionTrustAdmitsExactIndependentFreshCoverage(t *testing.T) {
	binding, bundle := replacementProviderAssertionTrustFixture(t)
	if err := ValidateReplacementProviderAssertionTrustBinding(binding, bundle, providerAssertionTrustEvaluationUnix); err != nil {
		t.Fatalf("valid replacement provider assertion trust binding rejected: %v", err)
	}
}

func TestHistoricalReplacementProviderSelfAssertionsNeedIndependentAttestations(t *testing.T) {
	bundle := testReplacementProviderEvidenceBundle(t)
	if err := ValidateReplacementProviderEvidenceBundle(bundle); err != nil {
		t.Fatal(err)
	}
	policy := replacementProviderAssertionPolicy(t)
	if _, err := BuildReplacementProviderAssertionTrustBinding(bundle, providerAssertionTrustEvaluationUnix, policy, nil); err == nil {
		t.Fatal("caller-supplied provider assertions became trusted without independent attestations")
	}
}

func TestReplacementProviderAssertionTrustRejectsCoverageTrustChronologyAndIdentityDrift(t *testing.T) {
	tests := []struct {
		name   string
		mutate func(*ReplacementProviderAssertionTrustBinding)
	}{
		{"coverage", func(b *ReplacementProviderAssertionTrustBinding) {
			b.Attestations = b.Attestations[:len(b.Attestations)-1]
		}},
		{"order", func(b *ReplacementProviderAssertionTrustBinding) {
			b.Attestations[0], b.Attestations[1] = b.Attestations[1], b.Attestations[0]
		}},
		{"subject type", func(b *ReplacementProviderAssertionTrustBinding) {
			b.Attestations[0].SubjectType = ProviderAssertionReviewSubject
		}},
		{"subject id", func(b *ReplacementProviderAssertionTrustBinding) { b.Attestations[0].SubjectID = "drift" }},
		{"evidence", func(b *ReplacementProviderAssertionTrustBinding) {
			b.Attestations[0].EvidenceSHA256 = strings.Repeat("0", 64)
		}},
		{"review evidence", func(b *ReplacementProviderAssertionTrustBinding) {
			b.Attestations[1].EvidenceSHA256 = strings.Repeat("0", 64)
		}},
		{"policy", func(b *ReplacementProviderAssertionTrustBinding) {
			b.Attestations[0].PolicySHA256 = strings.Repeat("0", 64)
		}},
		{"producer", func(b *ReplacementProviderAssertionTrustBinding) {
			b.Attestations[0].ProducerSHA256 = strings.Repeat("0", 64)
		}},
		{"reviewer", func(b *ReplacementProviderAssertionTrustBinding) {
			b.Attestations[0].ReviewerSHA256 = b.Attestations[0].ProducerSHA256
		}},
		{"independence", func(b *ReplacementProviderAssertionTrustBinding) { b.Attestations[0].IndependentReview = false }},
		{"completion", func(b *ReplacementProviderAssertionTrustBinding) { b.Attestations[0].CompletedUnix++ }},
		{"review before completion", func(b *ReplacementProviderAssertionTrustBinding) {
			b.Attestations[0].ReviewedUnix = b.Attestations[0].CompletedUnix - 1
		}},
		{"future review", func(b *ReplacementProviderAssertionTrustBinding) {
			b.Attestations[0].ReviewedUnix = providerAssertionTrustEvaluationUnix + 1
		}},
		{"expired", func(b *ReplacementProviderAssertionTrustBinding) {
			b.Attestations[0].ExpiresUnix = providerAssertionTrustEvaluationUnix
		}},
		{"overlong", func(b *ReplacementProviderAssertionTrustBinding) { b.Attestations[0].ExpiresUnix = 2201 }},
		{"attestation hash", func(b *ReplacementProviderAssertionTrustBinding) {
			b.Attestations[0].AttestationSHA256 = strings.Repeat("0", 64)
		}},
		{"bundle binding", func(b *ReplacementProviderAssertionTrustBinding) {
			b.ProviderEvidenceBundleSHA256 = strings.Repeat("0", 64)
		}},
		{"candidate id", func(b *ReplacementProviderAssertionTrustBinding) { b.CandidateID = "drift" }},
		{"candidate identity", func(b *ReplacementProviderAssertionTrustBinding) { b.CandidateIdentitySHA256 = strings.Repeat("0", 64) }},
		{"evaluation", func(b *ReplacementProviderAssertionTrustBinding) { b.EvaluationUnix++ }},
		{"binding hash", func(b *ReplacementProviderAssertionTrustBinding) { b.BindingSHA256 = strings.Repeat("0", 64) }},
		{"runtime authority", func(b *ReplacementProviderAssertionTrustBinding) { b.RuntimeActionAuthorized = true }},
		{"game authority", func(b *ReplacementProviderAssertionTrustBinding) { b.GameOrMO2AccessAuthorized = true }},
		{"filesystem authority", func(b *ReplacementProviderAssertionTrustBinding) { b.FilesystemMutationAuthorized = true }},
		{"capacity authority", func(b *ReplacementProviderAssertionTrustBinding) { b.CapacityConsumptionAuthorized = true }},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			binding, bundle := replacementProviderAssertionTrustFixture(t)
			test.mutate(&binding)
			if err := ValidateReplacementProviderAssertionTrustBinding(binding, bundle, providerAssertionTrustEvaluationUnix); err == nil {
				t.Fatal("replacement provider assertion trust drift admitted")
			}
		})
	}
}

func TestReplacementProviderAssertionTrustBindsEntireCanonicalBundle(t *testing.T) {
	binding, bundle := replacementProviderAssertionTrustFixture(t)
	bundle.CandidateIdentitySHA256 = strings.Repeat("0", 64)
	bundle.BundleSHA256 = replacementProviderEvidenceIdentity(bundle)
	if err := ValidateReplacementProviderAssertionTrustBinding(binding, bundle, providerAssertionTrustEvaluationUnix); err == nil {
		t.Fatal("rehashed caller provider bundle drift admitted without matching trusted attestations")
	}
}

func TestReplacementProviderAssertionTrustPolicyRequiresCanonicalIndependentIdentities(t *testing.T) {
	policy, err := SealReplacementProviderAssertionTrustPolicy(ReplacementProviderAssertionTrustPolicy{
		SchemaVersion:         ReplacementProviderAssertionTrustPolicySchemaVersion,
		TrustRootSHA256:       testProviderSHA("trust-root"),
		TrustedProducerSHA256: []string{strings.ToLower(testProviderSHA("producer-b")), strings.ToLower(testProviderSHA("producer-a"))},
		TrustedReviewerSHA256: []string{strings.ToLower(testProviderSHA("reviewer-b")), strings.ToLower(testProviderSHA("reviewer-a"))},
	})
	if err != nil {
		t.Fatal(err)
	}
	if policy.TrustedProducerSHA256[0] >= policy.TrustedProducerSHA256[1] || policy.TrustedReviewerSHA256[0] >= policy.TrustedReviewerSHA256[1] {
		t.Fatal("replacement provider assertion trust identities were not canonicalized")
	}
	policy.TrustedReviewerSHA256[0] = policy.TrustedProducerSHA256[0]
	if err := validateSealedReplacementProviderAssertionPolicy(policy); err == nil {
		t.Fatal("overlapping producer/reviewer identities admitted")
	}
}

func replacementProviderAssertionTrustFixture(t *testing.T) (ReplacementProviderAssertionTrustBinding, ReplacementProviderEvidenceBundle) {
	t.Helper()
	bundle := testReplacementProviderEvidenceBundle(t)
	policy := replacementProviderAssertionPolicy(t)
	subjects := replacementProviderAssertionSubjects(bundle)
	attestations := make([]ReplacementProviderAssertionAttestation, len(subjects))
	for index, subject := range subjects {
		var err error
		attestations[index], err = SealReplacementProviderAssertionAttestation(policy, ReplacementProviderAssertionAttestation{
			SubjectType: subject.SubjectType, SubjectID: subject.SubjectID, EvidenceSHA256: subject.EvidenceSHA256,
			ProducerSHA256: policy.TrustedProducerSHA256[0], ReviewerSHA256: policy.TrustedReviewerSHA256[0],
			CompletedUnix: subject.CompletedUnix, ReviewedUnix: 1050, ExpiresUnix: 2100, IndependentReview: true,
		})
		if err != nil {
			t.Fatal(err)
		}
	}
	binding, err := BuildReplacementProviderAssertionTrustBinding(bundle, providerAssertionTrustEvaluationUnix, policy, attestations)
	if err != nil {
		t.Fatal(err)
	}
	return binding, bundle
}

func replacementProviderAssertionPolicy(t *testing.T) ReplacementProviderAssertionTrustPolicy {
	t.Helper()
	policy, err := SealReplacementProviderAssertionTrustPolicy(ReplacementProviderAssertionTrustPolicy{
		SchemaVersion:         ReplacementProviderAssertionTrustPolicySchemaVersion,
		TrustRootSHA256:       testProviderSHA("provider-assertion-trust-root"),
		TrustedProducerSHA256: []string{testProviderSHA("trusted-provider-assertion-producer")},
		TrustedReviewerSHA256: []string{testProviderSHA("trusted-provider-assertion-reviewer")},
	})
	if err != nil {
		t.Fatal(err)
	}
	return policy
}
