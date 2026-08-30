package modlistplanner

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/hardwareprofile"
)

const adaptiveAdmissionTrustEvaluationUnix int64 = 1000

func TestAdaptiveAdmissionTrustRejectsHistoricalSelfAssertionsWithoutAttestations(t *testing.T) {
	profile, catalog, request, evidence, proposal, policy := adaptiveAdmissionTrustFixtureInputs(t)
	if len(proposal.Selected) == 0 {
		t.Fatal("historical planner did not admit the self-asserted evidence fixture")
	}
	_, err := BuildAdaptiveAdmissionEvidenceTrustBinding(profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix, policy, nil)
	if err == nil || !strings.Contains(err.Error(), "coverage is not exact") {
		t.Fatalf("expected missing independent attestations to fail, got %v", err)
	}
}

func TestAdaptiveAdmissionTrustAcceptsExactIndependentCoverage(t *testing.T) {
	profile, catalog, request, evidence, proposal, policy := adaptiveAdmissionTrustFixtureInputs(t)
	attestations := adaptiveAdmissionTrustAttestations(t, catalog, evidence, policy)
	binding, err := BuildAdaptiveAdmissionEvidenceTrustBinding(profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix, policy, attestations)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateAdaptiveAdmissionEvidenceTrustBinding(binding, profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix); err != nil {
		t.Fatal(err)
	}
	if len(binding.Attestations) != len(evidence)*2 || binding.ProposalSHA256 != proposal.ProposalSHA256 || binding.SemanticInputSHA256 != proposal.SemanticInputSHA256 {
		t.Fatalf("adaptive trust binding coverage or identity drifted: %#v", binding)
	}
	if !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly || binding.RuntimeActionAuthorized || binding.RuntimeCaptureAuthorized || binding.GameOrMO2AccessAuthorized || binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized {
		t.Fatalf("adaptive trust binding widened authority: %#v", binding)
	}
}

func TestAdaptiveAdmissionTrustRejectsRehashedCallerClaims(t *testing.T) {
	profile, catalog, request, evidence, proposal, policy := adaptiveAdmissionTrustFixtureInputs(t)
	binding, err := BuildAdaptiveAdmissionEvidenceTrustBinding(profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix, policy, adaptiveAdmissionTrustAttestations(t, catalog, evidence, policy))
	if err != nil {
		t.Fatal(err)
	}
	evidence[0].MaintenanceEvidenceSHA256 = strings.Repeat("9", 64)
	evidence[0].RuntimeCompatibilityComplete = false
	changed, err := PlanAdaptive(profile, catalog, request, evidence)
	if err != nil {
		t.Fatalf("historical planner unexpectedly rejected rehashed caller claims: %v", err)
	}
	if changed.ProposalSHA256 == proposal.ProposalSHA256 {
		t.Fatal("rehashed caller claim did not change proposal identity")
	}
	if err := ValidateAdaptiveAdmissionEvidenceTrustBinding(binding, profile, catalog, request, evidence, changed, adaptiveAdmissionTrustEvaluationUnix); err == nil {
		t.Fatal("original independent binding admitted rehashed caller claims")
	}
}

func TestAdaptiveAdmissionTrustIsDeterministicAcrossInputOrder(t *testing.T) {
	profile, catalog, request, evidence, proposal, policy := adaptiveAdmissionTrustFixtureInputs(t)
	first, err := BuildAdaptiveAdmissionEvidenceTrustBinding(profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix, policy, adaptiveAdmissionTrustAttestations(t, catalog, evidence, policy))
	if err != nil {
		t.Fatal(err)
	}
	for left, right := 0, len(catalog.Candidates)-1; left < right; left, right = left+1, right-1 {
		catalog.Candidates[left], catalog.Candidates[right] = catalog.Candidates[right], catalog.Candidates[left]
		evidence[left], evidence[right] = evidence[right], evidence[left]
	}
	second, err := BuildAdaptiveAdmissionEvidenceTrustBinding(profile, catalog, request, evidence, proposal, adaptiveAdmissionTrustEvaluationUnix, policy, adaptiveAdmissionTrustAttestations(t, catalog, evidence, policy))
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatalf("adaptive trust order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}

func TestAdaptiveAdmissionTrustRejectsProducerReviewerOverlap(t *testing.T) {
	_, err := SealAdaptiveAdmissionEvidenceTrustPolicy(AdaptiveAdmissionEvidenceTrustPolicy{SchemaVersion: AdaptiveAdmissionEvidenceTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("1", 64), TrustedProducerSHA256: []string{strings.Repeat("2", 64)}, TrustedReviewerSHA256: []string{strings.Repeat("2", 64)}, MaximumTTLSeconds: 500})
	if err == nil || !strings.Contains(err.Error(), "must be independent") {
		t.Fatalf("expected producer/reviewer overlap rejection, got %v", err)
	}
}

func adaptiveAdmissionTrustFixtureInputs(t *testing.T) (profile hardwareprofile.Profile, catalog Catalog, request AdaptiveRequest, evidence []AdaptiveEvidence, proposal AdaptiveProposal, policy AdaptiveAdmissionEvidenceTrustPolicy) {
	t.Helper()
	profile = testHardware(32)
	catalog = syntheticCatalog(4)
	request = AdaptiveRequest{SchemaVersion: AdaptiveRequestSchemaVersion, PlanMode: AdaptivePlanModeCapacityProbe, RequestedCeiling: 4, FullPluginBudget: 254, LightPluginBudget: 4096}
	evidence = adaptiveEvidenceFor(catalog)
	var err error
	proposal, err = PlanAdaptive(profile, catalog, request, evidence)
	if err != nil {
		t.Fatalf("historical adaptive fixture: %v", err)
	}
	policy, err = SealAdaptiveAdmissionEvidenceTrustPolicy(AdaptiveAdmissionEvidenceTrustPolicy{SchemaVersion: AdaptiveAdmissionEvidenceTrustPolicySchemaVersion, TrustRootSHA256: strings.Repeat("1", 64), TrustedProducerSHA256: []string{strings.Repeat("2", 64)}, TrustedReviewerSHA256: []string{strings.Repeat("3", 64)}, MaximumTTLSeconds: 500})
	if err != nil {
		t.Fatalf("seal adaptive trust policy: %v", err)
	}
	return profile, catalog, request, evidence, proposal, policy
}

func adaptiveAdmissionTrustAttestations(t *testing.T, catalog Catalog, evidence []AdaptiveEvidence, policy AdaptiveAdmissionEvidenceTrustPolicy) []AdaptiveAdmissionEvidenceAttestation {
	t.Helper()
	candidates, err := validateCatalog(catalog)
	if err != nil {
		t.Fatal(err)
	}
	byID, err := validateAdaptiveEvidence(normalizeAdaptiveCandidates(candidates), evidence)
	if err != nil {
		t.Fatal(err)
	}
	subjects := adaptiveAdmissionTrustSubjects(byID)
	result := make([]AdaptiveAdmissionEvidenceAttestation, 0, len(subjects))
	for _, subject := range subjects {
		sealed, err := SealAdaptiveAdmissionEvidenceAttestation(policy, AdaptiveAdmissionEvidenceAttestation{SubjectType: subject.SubjectType, CandidateID: subject.CandidateID, ClaimSHA256: subject.ClaimSHA256, ProducerSHA256: strings.Repeat("2", 64), ReviewerSHA256: strings.Repeat("3", 64), CompletedUnix: 900, ReviewedUnix: 950, ExpiresUnix: 1100, IndependentReview: true})
		if err != nil {
			t.Fatal(err)
		}
		result = append(result, sealed)
	}
	return result
}
