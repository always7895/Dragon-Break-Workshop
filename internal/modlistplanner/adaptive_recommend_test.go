package modlistplanner

import "testing"

func TestInitialFrameworkRecommendationExcludesHigherScoredOptionalCandidates(t *testing.T) {
	catalog := syntheticCatalog(3)
	catalog.Candidates[0].QualityScore = 1000
	catalog.Candidates[1].QualityScore = 10
	catalog.Candidates[2].QualityScore = 900
	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].FeatureKeys = []string{"optional-high-score"}
	evidence[1].FeatureKeys = []string{"required-framework-capability"}
	evidence[1].DomainKeys = initialFrameworkRequiredDomainKeys()
	evidence[2].FeatureKeys = []string{"optional-second"}
	requiredFeatures := []string{"required-framework-capability"}
	requiredDomains := initialFrameworkRequiredDomainKeys()

	proposal, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:             AdaptiveRequestSchemaVersion,
		PlanMode:                  AdaptivePlanModeInitialFramework,
		RequestedCeiling:          3,
		FullPluginBudget:          254,
		LightPluginBudget:         4096,
		RequiredFeatureKeys:       requiredFeatures,
		RequiredDomainKeys:        requiredDomains,
		PreferSmallestCoherentSet: true,
		FeatureProfileSHA256:      adaptiveFeatureProfileIdentity(requiredFeatures, requiredDomains),
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if proposal.AdmissibleEnabledModCount != 3 {
		t.Fatalf("expected all three unique candidates in the admissible frontier: %+v", proposal)
	}
	if proposal.RecommendedEnabledModCount != 1 || len(proposal.Recommended) != 1 || proposal.Recommended[0].ID != catalog.Candidates[1].ID {
		t.Fatalf("goal-focused recommendation included optional high-score candidates: %+v", proposal)
	}
	if proposal.RecommendationGlobalMinimumClaimed || proposal.RecommendationSearchEvaluationBudget != maxAdaptiveRecommendationEvaluations || proposal.RecommendationSearchEvaluationsUsed <= 0 || proposal.RecommendationSearchEvaluationsUsed > proposal.RecommendationSearchEvaluationBudget {
		t.Fatalf("bounded recommendation search disclosure mismatch: %+v", proposal)
	}
}

func TestInitialFrameworkAdmissibleFrontierSeedsRequiredGoalsBeforeOptionalFill(t *testing.T) {
	catalog := syntheticCatalog(3)
	catalog.Candidates[0].QualityScore = 1000
	catalog.Candidates[1].QualityScore = 10
	catalog.Candidates[2].QualityScore = 9

	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].FeatureKeys = []string{"optional-high-score"}
	evidence[1].FeatureKeys = []string{"required-framework-a"}
	evidence[1].DomainKeys = initialFrameworkRequiredDomainKeys()
	evidence[2].FeatureKeys = []string{"required-framework-b"}

	requiredFeatures := []string{"required-framework-a", "required-framework-b"}
	requiredDomains := initialFrameworkRequiredDomainKeys()
	proposal, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:             AdaptiveRequestSchemaVersion,
		PlanMode:                  AdaptivePlanModeInitialFramework,
		RequestedCeiling:          2,
		FullPluginBudget:          254,
		LightPluginBudget:         4096,
		RequiredFeatureKeys:       requiredFeatures,
		RequiredDomainKeys:        requiredDomains,
		PreferSmallestCoherentSet: true,
		FeatureProfileSHA256:      adaptiveFeatureProfileIdentity(requiredFeatures, requiredDomains),
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}

	selected := make(map[string]bool, len(proposal.Selected))
	for _, candidate := range proposal.Selected {
		selected[candidate.ID] = true
	}
	if proposal.AdmissibleEnabledModCount != 2 || !selected[catalog.Candidates[1].ID] || !selected[catalog.Candidates[2].ID] || selected[catalog.Candidates[0].ID] {
		t.Fatalf("optional high-score candidate displaced required goals: %+v", proposal)
	}
	if proposal.RecommendedEnabledModCount != 2 || !proposal.RequiredFeatureCoverageComplete || !proposal.RequiredDomainCoverageComplete {
		t.Fatalf("goal-complete recommendation was not preserved in the admissible frontier: %+v", proposal)
	}
}
