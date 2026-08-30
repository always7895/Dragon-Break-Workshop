package progressiveqa

import (
	"strings"
	"testing"
	"time"
)

func TestTrustedEvidenceAdmitsExactTypedIndependentFreshLadder(t *testing.T) {
	req, policy, attestations := validTrustedRequest(t, ModSetFreezeGlobal)
	decision := EvaluateTrusted(req, policy, attestations)
	if !decision.Admitted || len(decision.ReusedLanes) != 4 || decision.NextRequired != "" {
		t.Fatalf("valid trusted ladder rejected: %+v", decision)
	}
}

func TestHistoricalSelfAssertionsDoNotSubstituteForTrustAttestations(t *testing.T) {
	req := validRequest(MilestoneSmoke)
	if decision := Evaluate(req); !decision.Admitted {
		t.Fatalf("historical structural model unexpectedly rejected fixture: %+v", decision)
	}
	policy, err := SealEvidenceTrustPolicy(EvidenceTrustPolicy{
		SchemaVersion:   EvidenceTrustPolicySchemaVersion,
		TrustRootSHA256: strings.Repeat("A", 64), TrustedProducerSHA256: []string{strings.Repeat("B", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("C", 64)}, RuntimeAuthorizationSHA256: strings.Repeat("D", 64),
	})
	if err != nil {
		t.Fatal(err)
	}
	if decision := EvaluateTrusted(req, policy, nil); decision.Admitted {
		t.Fatal("unattested caller assertions became trusted PASS")
	}
}

func TestTrustedEvidenceRejectsIdentityTypeReviewAndAuthorityDrift(t *testing.T) {
	tests := []struct {
		name   string
		mutate func(*Request, *EvidenceTrustPolicy, *[]EvidenceAttestation)
	}{
		{"typed class", func(_ *Request, _ *EvidenceTrustPolicy, a *[]EvidenceAttestation) {
			(*a)[2].EvidenceClass = PerModStaticEvidenceClass
		}},
		{"evidence hash", func(_ *Request, _ *EvidenceTrustPolicy, a *[]EvidenceAttestation) {
			(*a)[1].EvidenceSHA256 = strings.Repeat("E", 64)
		}},
		{"policy hash", func(_ *Request, _ *EvidenceTrustPolicy, a *[]EvidenceAttestation) {
			(*a)[0].PolicySHA256 = strings.Repeat("E", 64)
		}},
		{"attestation hash", func(_ *Request, _ *EvidenceTrustPolicy, a *[]EvidenceAttestation) {
			(*a)[0].AttestationSHA256 = strings.Repeat("E", 64)
		}},
		{"untrusted producer", func(_ *Request, _ *EvidenceTrustPolicy, a *[]EvidenceAttestation) {
			(*a)[0].ProducerSHA256 = strings.Repeat("E", 64)
		}},
		{"untrusted reviewer", func(_ *Request, _ *EvidenceTrustPolicy, a *[]EvidenceAttestation) {
			(*a)[0].ReviewerSHA256 = strings.Repeat("E", 64)
		}},
		{"self review", func(_ *Request, p *EvidenceTrustPolicy, a *[]EvidenceAttestation) {
			(*a)[0].ReviewerSHA256 = p.TrustedProducerSHA256[0]
		}},
		{"review claim", func(_ *Request, _ *EvidenceTrustPolicy, a *[]EvidenceAttestation) {
			(*a)[0].IndependentlyReviewed = false
		}},
		{"review before completion", func(r *Request, _ *EvidenceTrustPolicy, a *[]EvidenceAttestation) {
			(*a)[0].ReviewedAt = r.Evidence[0].CompletedAt.Add(-time.Second)
		}},
		{"review after evaluation", func(r *Request, _ *EvidenceTrustPolicy, a *[]EvidenceAttestation) {
			(*a)[0].ReviewedAt = r.EvaluationAt.Add(time.Second)
		}},
		{"runtime authorization", func(_ *Request, _ *EvidenceTrustPolicy, a *[]EvidenceAttestation) {
			(*a)[2].RuntimeAuthorizationSHA256 = strings.Repeat("E", 64)
		}},
		{"attestation order", func(_ *Request, _ *EvidenceTrustPolicy, a *[]EvidenceAttestation) {
			(*a)[0], (*a)[1] = (*a)[1], (*a)[0]
		}},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			req, policy, attestations := validTrustedRequest(t, ModSetFreezeGlobal)
			test.mutate(&req, &policy, &attestations)
			if decision := EvaluateTrusted(req, policy, attestations); decision.Admitted {
				t.Fatalf("drift admitted: %+v", decision)
			}
		})
	}
}

func TestTrustedEvidenceRejectsRehashedUnboundedFreshness(t *testing.T) {
	req, policy, attestations := validTrustedRequest(t, ModSetFreezeGlobal)
	req.Evidence[3].CompletedAt = req.EvaluationAt.Add(-2 * time.Hour)
	req.Evidence[3].ReusableUntil = req.EvaluationAt.Add(30 * time.Minute)
	attestations[3].ReviewedAt = req.EvaluationAt.Add(-time.Minute)
	var err error
	attestations[3], err = SealEvidenceAttestation(policy, req.Evidence[3], attestations[3])
	if err != nil {
		t.Fatal(err)
	}
	if decision := Evaluate(req); !decision.Admitted {
		t.Fatalf("historical model should expose the bounded-freshness gap: %+v", decision)
	}
	if decision := EvaluateTrusted(req, policy, attestations); decision.Admitted || decision.NextRequired != ModSetFreezeGlobal {
		t.Fatalf("rehashed stale global evidence admitted: %+v", decision)
	}

	req, policy, attestations = validTrustedRequest(t, MilestoneSmoke)
	req.Evidence[2].ReusableUntil = req.Evidence[2].CompletedAt.Add(5 * time.Hour)
	attestations[2], err = SealEvidenceAttestation(policy, req.Evidence[2], attestations[2])
	if err != nil {
		t.Fatal(err)
	}
	if decision := EvaluateTrusted(req, policy, attestations); decision.Admitted || decision.NextRequired != MilestoneSmoke {
		t.Fatalf("overlong runtime reuse window admitted: %+v", decision)
	}
}

func TestTrustPolicyMustBeCanonicalIndependentAndExactlyBound(t *testing.T) {
	base := EvidenceTrustPolicy{
		SchemaVersion:   EvidenceTrustPolicySchemaVersion,
		TrustRootSHA256: strings.Repeat("a", 64), TrustedProducerSHA256: []string{strings.Repeat("c", 64), strings.Repeat("b", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("e", 64), strings.Repeat("d", 64)}, RuntimeAuthorizationSHA256: strings.Repeat("f", 64),
	}
	sealed, err := SealEvidenceTrustPolicy(base)
	if err != nil {
		t.Fatal(err)
	}
	if sealed.TrustRootSHA256 != strings.Repeat("A", 64) || sealed.TrustedProducerSHA256[0] != strings.Repeat("B", 64) || sealed.TrustedReviewerSHA256[0] != strings.Repeat("D", 64) {
		t.Fatal("trust policy was not canonicalized")
	}
	for _, mutate := range []func(*EvidenceTrustPolicy){
		func(p *EvidenceTrustPolicy) {
			p.TrustedProducerSHA256 = append(p.TrustedProducerSHA256, p.TrustedProducerSHA256[0])
		},
		func(p *EvidenceTrustPolicy) { p.TrustedReviewerSHA256[0] = p.TrustedProducerSHA256[0] },
		func(p *EvidenceTrustPolicy) { p.TrustRootSHA256 = p.TrustedReviewerSHA256[0] },
		func(p *EvidenceTrustPolicy) { p.PolicySHA256 = strings.Repeat("0", 64) },
	} {
		candidate := sealed
		candidate.TrustedProducerSHA256 = append([]string(nil), sealed.TrustedProducerSHA256...)
		candidate.TrustedReviewerSHA256 = append([]string(nil), sealed.TrustedReviewerSHA256...)
		mutate(&candidate)
		if err := validateSealedTrustPolicy(candidate); err == nil {
			t.Fatal("invalid trust policy accepted")
		}
	}
}

func validTrustedRequest(t *testing.T, target Lane) (Request, EvidenceTrustPolicy, []EvidenceAttestation) {
	t.Helper()
	req := validRequest(target)
	ages := []time.Duration{time.Hour, time.Hour, time.Hour, 30 * time.Minute}
	for index := range req.Evidence {
		req.Evidence[index].CompletedAt = req.EvaluationAt.Add(-ages[index])
		req.Evidence[index].ReusableUntil = req.Evidence[index].CompletedAt.Add(evidenceMaximumReuse[req.Evidence[index].Lane])
	}
	policyInput := EvidenceTrustPolicy{
		SchemaVersion:         EvidenceTrustPolicySchemaVersion,
		TrustRootSHA256:       strings.Repeat("A", 64),
		TrustedProducerSHA256: []string{strings.Repeat("B", 64), strings.Repeat("C", 64), strings.Repeat("D", 64), strings.Repeat("E", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("1", 64), strings.Repeat("2", 64), strings.Repeat("5", 64), strings.Repeat("6", 64)},
	}
	if laneIndex(target) >= laneIndex(MilestoneSmoke) {
		policyInput.RuntimeAuthorizationSHA256 = strings.Repeat("F", 64)
	}
	policy, err := SealEvidenceTrustPolicy(policyInput)
	if err != nil {
		t.Fatal(err)
	}
	attestations := make([]EvidenceAttestation, len(req.Evidence))
	for index, evidence := range req.Evidence {
		input := EvidenceAttestation{
			Lane: evidence.Lane, EvidenceClass: evidenceClasses[evidence.Lane],
			ProducerSHA256: policy.TrustedProducerSHA256[index], ReviewerSHA256: policy.TrustedReviewerSHA256[index],
			ReviewedAt: evidence.CompletedAt.Add(time.Minute), IndependentlyReviewed: true,
		}
		if index >= laneIndex(MilestoneSmoke) {
			input.RuntimeAuthorizationSHA256 = policy.RuntimeAuthorizationSHA256
		}
		attestations[index], err = SealEvidenceAttestation(policy, evidence, input)
		if err != nil {
			t.Fatal(err)
		}
	}
	return req, policy, attestations
}
