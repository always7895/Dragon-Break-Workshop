package modlistplanner

import "testing"

func TestInitialFrameworkRecommendationStaysInsideKnownFeasibleAdmissibleFrontier(t *testing.T) {
	catalog := syntheticCatalog(4)
	catalog.Candidates[0].QualityScore = 1000
	catalog.Candidates[1].QualityScore = 999
	catalog.Candidates[2].QualityScore = 998
	catalog.Candidates[3].QualityScore = 1
	catalog.Candidates[2].Conflicts = []string{catalog.Candidates[3].ID}
	catalog.Candidates[3].Conflicts = []string{catalog.Candidates[2].ID}

	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].FeatureKeys = []string{"required-framework-a"}
	evidence[0].DomainKeys = nil
	evidence[1].FeatureKeys = []string{"required-framework-c"}
	evidence[1].DomainKeys = nil
	evidence[2].FeatureKeys = []string{"required-framework-b"}
	evidence[2].DomainKeys = initialFrameworkRequiredDomainKeys()
	evidence[3].FeatureKeys = []string{"required-framework-a", "required-framework-c"}
	evidence[3].DomainKeys = initialFrameworkRequiredDomainKeys()

	requiredFeatures := []string{"required-framework-a", "required-framework-b", "required-framework-c"}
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

	selected := make(map[string]bool, len(proposal.Selected))
	for _, candidate := range proposal.Selected {
		selected[candidate.ID] = true
	}
	recommended := make(map[string]bool, len(proposal.Recommended))
	for _, candidate := range proposal.Recommended {
		recommended[candidate.ID] = true
	}

	if proposal.SelectionAlgorithm != AdaptiveSelectionAlgorithm ||
		proposal.AdmissibleSelectionAlgorithm != AdaptiveAdmissibleSelectionAlgorithm ||
		proposal.RecommendationSelectionAlgorithm != AdaptiveRecommendationSelectionAlgorithm {
		t.Fatalf("selection algorithm identity mismatch: %+v", proposal)
	}
	if proposal.AdmissibleEnabledModCount != 3 || proposal.RecommendedEnabledModCount != 3 {
		t.Fatalf("known-feasible frontier was not preserved: %+v", proposal)
	}
	for _, index := range []int{0, 1, 2} {
		if !selected[catalog.Candidates[index].ID] || !recommended[catalog.Candidates[index].ID] {
			t.Fatalf("known-feasible candidate %d was omitted: %+v", index, proposal)
		}
	}
	if selected[catalog.Candidates[3].ID] || recommended[catalog.Candidates[3].ID] {
		t.Fatalf("conflicting heuristic trap escaped the known-feasible frontier: %+v", proposal)
	}
}

func TestInitialFrameworkRecommendationRepairsConflictTrapUnderCapacityPressure(t *testing.T) {
	catalog := syntheticCatalog(5)
	catalog.Candidates[0].QualityScore = 1000
	catalog.Candidates[1].QualityScore = 900
	catalog.Candidates[2].QualityScore = 800
	catalog.Candidates[3].QualityScore = 700
	catalog.Candidates[4].QualityScore = 100

	catalog.Candidates[1].Conflicts = []string{catalog.Candidates[2].ID, catalog.Candidates[4].ID}
	catalog.Candidates[2].Conflicts = []string{catalog.Candidates[1].ID}
	catalog.Candidates[4].Conflicts = []string{catalog.Candidates[1].ID}

	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].FeatureKeys = []string{"optional-high-score"}
	evidence[0].DomainKeys = nil
	evidence[1].FeatureKeys = []string{"required-framework-a", "required-framework-b"}
	evidence[1].DomainKeys = initialFrameworkRequiredDomainKeys()
	evidence[2].FeatureKeys = []string{"required-framework-a", "required-framework-c"}
	evidence[2].DomainKeys = initialFrameworkRequiredDomainKeys()
	evidence[3].FeatureKeys = []string{"required-framework-b"}
	evidence[3].DomainKeys = nil
	evidence[4].FeatureKeys = []string{"required-framework-c"}
	evidence[4].DomainKeys = nil

	requiredFeatures := []string{"required-framework-a", "required-framework-b", "required-framework-c"}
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
	recommended := make(map[string]bool, len(proposal.Recommended))
	for _, candidate := range proposal.Recommended {
		recommended[candidate.ID] = true
	}

	for _, index := range []int{2, 3} {
		if !selected[catalog.Candidates[index].ID] || !recommended[catalog.Candidates[index].ID] {
			t.Fatalf("bounded repair omitted feasible candidate %d: %+v", index, proposal)
		}
	}
	for _, index := range []int{0, 1, 4} {
		if selected[catalog.Candidates[index].ID] || recommended[catalog.Candidates[index].ID] {
			t.Fatalf("bounded repair retained conflicting or unnecessary candidate %d: %+v", index, proposal)
		}
	}
	if proposal.AdmissibleEnabledModCount != 2 || proposal.RecommendedEnabledModCount != 2 ||
		!proposal.RequiredFeatureCoverageComplete || !proposal.RequiredDomainCoverageComplete {
		t.Fatalf("bounded repair did not preserve complete tight-capacity coverage: %+v", proposal)
	}
	if proposal.RecommendationSearchEvaluationsUsed <= len(catalog.Candidates) ||
		proposal.RecommendationSearchEvaluationsUsed > proposal.RecommendationSearchEvaluationBudget {
		t.Fatalf("bounded repair evaluation accounting mismatch: %+v", proposal)
	}
}
