package modexpansion

import (
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/modlistplanner"
)

func TestOntologyReplacementReviewTrustBindingAdmitsExactIndependentCoverage(t *testing.T) {
	binding, ontology, baseline, replacements, candidates, adaptive := testOntologyReplacementReviewTrustFixture(t)
	if err := ValidateOntologyReplacementReviewTrustBinding(binding, ontology, baseline, replacements, candidates, adaptive, testEvaluationUnix); err != nil {
		t.Fatalf("valid binding rejected: %v", err)
	}
}

func TestHistoricalOntologyAndReplacementTrustAssertionsNeedIndependentBinding(t *testing.T) {
	ontology, _, baseline, catalog, adaptiveList, resources, replacements, _ := testExpansionFixture(t)
	ontology.Features[0].ReviewEvidenceSHA256 = strings.Repeat("F", 64)
	ontology.OntologySHA256 = featureOntologyIdentity(ontology)
	replacements.Edges = []ReplacementEdge{{
		CurrentCandidateID: "base", ReplacementCandidateID: "root", Relationship: "DIRECT_SUCCESSOR",
		MigrationQualified: true, SaveCompatibilityAdmissible: true, ProviderTrustState: "trusted_primary",
		ObservedUnix: 900, TTLSeconds: 500, EvidenceSHA256: strings.Repeat("E", 64),
	}}
	replacements.GraphSHA256 = replacementGraphIdentity(replacements)
	candidates, adaptive, _, err := normalizeInputs(catalog, adaptiveList, resources, testEvaluationUnix)
	if err != nil {
		t.Fatal(err)
	}
	if err := validateFeatureOntology(ontology, candidates, adaptive); err != nil {
		t.Fatalf("historical ontology fixture should expose caller-asserted review hash: %v", err)
	}
	if err := validateReplacementSetGraph(replacements, baseline, candidates, testEvaluationUnix); err != nil {
		t.Fatalf("historical replacement fixture should expose caller-asserted trust: %v", err)
	}
	policy, err := SealOntologyReplacementReviewTrustPolicy(OntologyReplacementReviewTrustPolicy{
		SchemaVersion: OntologyReplacementReviewTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("A", 64),
		TrustedProducerSHA256: []string{strings.Repeat("1", 64)}, TrustedReviewerSHA256: []string{strings.Repeat("2", 64)},
	})
	if err != nil {
		t.Fatal(err)
	}
	if _, err := BuildOntologyReplacementReviewTrustBinding(ontology, baseline, replacements, candidates, adaptive, testEvaluationUnix, policy, nil); err == nil {
		t.Fatal("caller-asserted review evidence became trusted without exact attestations")
	}
}

func TestOntologyReplacementReviewTrustRejectsCoverageTrustFreshnessAndIdentityDrift(t *testing.T) {
	tests := []struct {
		name   string
		mutate func(*OntologyReplacementReviewTrustBinding)
	}{
		{"coverage", func(b *OntologyReplacementReviewTrustBinding) {
			b.Attestations = b.Attestations[:len(b.Attestations)-1]
		}},
		{"order", func(b *OntologyReplacementReviewTrustBinding) {
			b.Attestations[0], b.Attestations[1] = b.Attestations[1], b.Attestations[0]
		}},
		{"subject", func(b *OntologyReplacementReviewTrustBinding) { b.Attestations[0].SubjectID = "drift" }},
		{"evidence", func(b *OntologyReplacementReviewTrustBinding) {
			b.Attestations[0].EvidenceSHA256 = strings.Repeat("0", 64)
		}},
		{"producer", func(b *OntologyReplacementReviewTrustBinding) {
			b.Attestations[0].ProducerSHA256 = strings.Repeat("0", 64)
		}},
		{"reviewer", func(b *OntologyReplacementReviewTrustBinding) {
			b.Attestations[0].ReviewerSHA256 = b.Attestations[0].ProducerSHA256
		}},
		{"independence", func(b *OntologyReplacementReviewTrustBinding) { b.Attestations[0].IndependentReview = false }},
		{"future review", func(b *OntologyReplacementReviewTrustBinding) {
			b.Attestations[0].ReviewedUnix = testEvaluationUnix + 1
		}},
		{"expired", func(b *OntologyReplacementReviewTrustBinding) { b.Attestations[0].ExpiresUnix = testEvaluationUnix }},
		{"overlong", func(b *OntologyReplacementReviewTrustBinding) {
			b.Attestations[0].ExpiresUnix = b.Attestations[0].ReviewedUnix + 31*24*60*60
		}},
		{"attestation hash", func(b *OntologyReplacementReviewTrustBinding) {
			b.Attestations[0].AttestationSHA256 = strings.Repeat("0", 64)
		}},
		{"binding hash", func(b *OntologyReplacementReviewTrustBinding) { b.BindingSHA256 = strings.Repeat("0", 64) }},
		{"authority", func(b *OntologyReplacementReviewTrustBinding) { b.GameOrMO2AccessAuthorized = true }},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			binding, ontology, baseline, replacements, candidates, adaptive := testOntologyReplacementReviewTrustFixture(t)
			test.mutate(&binding)
			if err := ValidateOntologyReplacementReviewTrustBinding(binding, ontology, baseline, replacements, candidates, adaptive, testEvaluationUnix); err == nil {
				t.Fatal("drift admitted")
			}
		})
	}
}

func TestOntologyReplacementReviewTrustPolicyRequiresCanonicalIndependentIdentities(t *testing.T) {
	policy, err := SealOntologyReplacementReviewTrustPolicy(OntologyReplacementReviewTrustPolicy{
		SchemaVersion: OntologyReplacementReviewTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("a", 64),
		TrustedProducerSHA256: []string{strings.Repeat("c", 64), strings.Repeat("b", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("e", 64), strings.Repeat("d", 64)},
	})
	if err != nil {
		t.Fatal(err)
	}
	if policy.TrustRootSHA256 != strings.Repeat("A", 64) || policy.TrustedProducerSHA256[0] != strings.Repeat("B", 64) {
		t.Fatal("policy was not canonicalized")
	}
	policy.TrustedReviewerSHA256[0] = policy.TrustedProducerSHA256[0]
	if err := validateSealedOntologyReplacementPolicy(policy); err == nil {
		t.Fatal("overlapping producer/reviewer identities admitted")
	}
}

func testOntologyReplacementReviewTrustFixture(t *testing.T) (OntologyReplacementReviewTrustBinding, FeatureOntology, BaselineSetGraph, ReplacementSetGraph, map[string]modlistplanner.Candidate, map[string]modlistplanner.AdaptiveEvidence) {
	t.Helper()
	ontology, _, baseline, catalog, adaptiveList, resources, replacements, _ := testExpansionFixture(t)
	ontology.Aliases = []FeatureAlias{{AliasID: "foundation.base.alias", CanonicalFeatureID: "foundation.base", Relationship: "equivalent", ReviewEvidenceSHA256: strings.Repeat("D", 64)}}
	ontology.OntologySHA256 = featureOntologyIdentity(ontology)
	replacements.Edges = []ReplacementEdge{{
		CurrentCandidateID: "base", ReplacementCandidateID: "root", Relationship: "DIRECT_SUCCESSOR",
		MigrationQualified: true, SaveCompatibilityAdmissible: true, ProviderTrustState: "trusted_primary",
		ObservedUnix: 900, TTLSeconds: 500, EvidenceSHA256: strings.Repeat("E", 64),
	}}
	replacements.GraphSHA256 = replacementGraphIdentity(replacements)
	candidates, adaptive, _, err := normalizeInputs(catalog, adaptiveList, resources, testEvaluationUnix)
	if err != nil {
		t.Fatal(err)
	}
	policyInput := OntologyReplacementReviewTrustPolicy{
		SchemaVersion: OntologyReplacementReviewTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("F", 64),
		TrustedProducerSHA256: []string{strings.Repeat("1", 64), strings.Repeat("2", 64), strings.Repeat("3", 64), strings.Repeat("4", 64), strings.Repeat("5", 64)},
		TrustedReviewerSHA256: []string{strings.Repeat("6", 64), strings.Repeat("7", 64), strings.Repeat("8", 64), strings.Repeat("9", 64), strings.Repeat("0", 64)},
	}
	policy, err := SealOntologyReplacementReviewTrustPolicy(policyInput)
	if err != nil {
		t.Fatal(err)
	}
	subjects := ontologyReplacementReviewSubjects(ontology, replacements)
	attestations := make([]OntologyReplacementReviewAttestation, len(subjects))
	for index, subject := range subjects {
		attestations[index], err = SealOntologyReplacementReviewAttestation(policy, OntologyReplacementReviewAttestation{
			SubjectType: subject.SubjectType, SubjectID: subject.SubjectID, EvidenceSHA256: subject.EvidenceSHA256,
			ProducerSHA256: policy.TrustedProducerSHA256[index], ReviewerSHA256: policy.TrustedReviewerSHA256[index],
			ReviewedUnix: 950, ExpiresUnix: 1100, IndependentReview: true,
		})
		if err != nil {
			t.Fatal(err)
		}
	}
	binding, err := BuildOntologyReplacementReviewTrustBinding(ontology, baseline, replacements, candidates, adaptive, testEvaluationUnix, policy, attestations)
	if err != nil {
		t.Fatal(err)
	}
	return binding, ontology, baseline, replacements, candidates, adaptive
}
