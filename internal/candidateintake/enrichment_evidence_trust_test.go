package candidateintake

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/nexusdiscovery"
)

const candidateEnrichmentTrustEvaluationUnix int64 = 1000

func TestCandidateEnrichmentTrustRejectsHistoricalSelfAssertionsWithoutAttestations(t *testing.T) {
	discovery, set, result, policy := candidateEnrichmentTrustFixture(t)
	if !result.CatalogReady {
		t.Fatal("historical intake did not admit the self-asserted enrichment fixture")
	}
	_, err := BuildCandidateEnrichmentEvidenceTrustBinding(discovery, set, result, candidateEnrichmentTrustEvaluationUnix, policy, nil)
	if err == nil || !strings.Contains(err.Error(), "coverage is not exact") {
		t.Fatalf("expected missing independent attestations to fail, got %v", err)
	}
}

func TestCandidateEnrichmentTrustAcceptsExactIndependentCoverage(t *testing.T) {
	discovery, set, result, policy := candidateEnrichmentTrustFixture(t)
	binding, err := BuildCandidateEnrichmentEvidenceTrustBinding(discovery, set, result, candidateEnrichmentTrustEvaluationUnix, policy, candidateEnrichmentTrustAttestations(t, set, policy))
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateCandidateEnrichmentEvidenceTrustBinding(binding, discovery, set, result, candidateEnrichmentTrustEvaluationUnix); err != nil {
		t.Fatal(err)
	}
	if len(binding.Attestations) != len(set.Records) || binding.EnrichmentSetSHA256 == "" || binding.PromotionResultSHA256 == "" {
		t.Fatalf("candidate enrichment binding coverage or identity drifted: %#v", binding)
	}
	if !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly || binding.ProviderCallsAuthorized || binding.DownloadAuthorized || binding.RuntimeActionAuthorized || binding.RuntimeCaptureAuthorized || binding.GameOrMO2AccessAuthorized || binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized {
		t.Fatalf("candidate enrichment binding widened authority: %#v", binding)
	}
}

func TestCandidateEnrichmentTrustRejectsRehashedCallerClaims(t *testing.T) {
	discovery, set, result, policy := candidateEnrichmentTrustFixture(t)
	binding, err := BuildCandidateEnrichmentEvidenceTrustBinding(discovery, set, result, candidateEnrichmentTrustEvaluationUnix, policy, candidateEnrichmentTrustAttestations(t, set, policy))
	if err != nil {
		t.Fatal(err)
	}
	set.Records[0].QualityScore = 901
	changed, err := Promote(discovery, set)
	if err != nil || !changed.CatalogReady {
		t.Fatalf("historical intake unexpectedly rejected rehashed caller claims: %v %#v", err, changed)
	}
	if reflect.DeepEqual(changed, result) {
		t.Fatal("changed caller claim did not affect promotion result")
	}
	if err := ValidateCandidateEnrichmentEvidenceTrustBinding(binding, discovery, set, changed, candidateEnrichmentTrustEvaluationUnix); err == nil {
		t.Fatal("original independent binding admitted changed caller claims")
	}
}

func TestCandidateEnrichmentTrustIsDeterministicAcrossInputOrder(t *testing.T) {
	discovery, set, result, policy := candidateEnrichmentTrustFixture(t)
	first, err := BuildCandidateEnrichmentEvidenceTrustBinding(discovery, set, result, candidateEnrichmentTrustEvaluationUnix, policy, candidateEnrichmentTrustAttestations(t, set, policy))
	if err != nil {
		t.Fatal(err)
	}
	discovery.Mods[0], discovery.Mods[1] = discovery.Mods[1], discovery.Mods[0]
	set.Records[0], set.Records[1] = set.Records[1], set.Records[0]
	secondResult, err := Promote(discovery, set)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildCandidateEnrichmentEvidenceTrustBinding(discovery, set, secondResult, candidateEnrichmentTrustEvaluationUnix, policy, candidateEnrichmentTrustAttestations(t, set, policy))
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("candidate enrichment trust order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}

func TestCandidateEnrichmentTrustRejectsProducerReviewerOverlap(t *testing.T) {
	_, err := SealCandidateEnrichmentEvidenceTrustPolicy(CandidateEnrichmentEvidenceTrustPolicy{SchemaVersion: CandidateEnrichmentEvidenceTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("1", 64), TrustedProducerSHA256: []string{strings.Repeat("2", 64)}, TrustedReviewerSHA256: []string{strings.Repeat("2", 64)}, MaximumTTLSeconds: 500})
	if err == nil || !strings.Contains(err.Error(), "must be independent") {
		t.Fatalf("expected producer/reviewer overlap rejection, got %v", err)
	}
}

func candidateEnrichmentTrustFixture(t *testing.T) (nexusdiscovery.Discovery, EnrichmentSet, Result, CandidateEnrichmentEvidenceTrustPolicy) {
	t.Helper()
	discovery := safeDiscovery(
		nexusdiscovery.Mod{GameScopedID: 20, Name: "Second", SourceAPI: "v3"},
		nexusdiscovery.Mod{GameScopedID: 10, Name: "First", SourceAPI: "v3"},
	)
	set := EnrichmentSet{SchemaVersion: SchemaVersion, GameDomain: nexusdiscovery.DefaultGameDomain, Records: []Enrichment{completeEnrichment(20, []int64{10}), completeEnrichment(10, nil)}}
	result, err := Promote(discovery, set)
	if err != nil {
		t.Fatal(err)
	}
	policy, err := SealCandidateEnrichmentEvidenceTrustPolicy(CandidateEnrichmentEvidenceTrustPolicy{SchemaVersion: CandidateEnrichmentEvidenceTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("1", 64), TrustedProducerSHA256: []string{strings.Repeat("2", 64)}, TrustedReviewerSHA256: []string{strings.Repeat("3", 64)}, MaximumTTLSeconds: 500})
	if err != nil {
		t.Fatal(err)
	}
	return discovery, set, result, policy
}

func candidateEnrichmentTrustAttestations(t *testing.T, set EnrichmentSet, policy CandidateEnrichmentEvidenceTrustPolicy) []CandidateEnrichmentEvidenceAttestation {
	t.Helper()
	subjects := candidateEnrichmentTrustSubjects(set)
	result := make([]CandidateEnrichmentEvidenceAttestation, 0, len(subjects))
	for _, subject := range subjects {
		sealed, err := SealCandidateEnrichmentEvidenceAttestation(policy, CandidateEnrichmentEvidenceAttestation{SubjectType: CandidateEnrichmentClaimSubject, GameScopedID: subject.GameScopedID, ClaimSHA256: subject.ClaimSHA256, ProducerSHA256: strings.Repeat("2", 64), ReviewerSHA256: strings.Repeat("3", 64), CompletedUnix: 900, ReviewedUnix: 950, ExpiresUnix: 1100, IndependentReview: true})
		if err != nil {
			t.Fatal(err)
		}
		result = append(result, sealed)
	}
	return result
}
