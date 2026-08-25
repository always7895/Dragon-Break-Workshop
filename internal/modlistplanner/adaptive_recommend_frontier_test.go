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
