package modlistplanner

import "testing"

func TestInitialFrameworkRecommendationCountsMandatoryDomainsFromDependencyClosure(t *testing.T) {
	catalog := syntheticCatalog(4)
	catalog.Candidates[0].QualityScore = 1000
	catalog.Candidates[1].QualityScore = 900
	catalog.Candidates[2].QualityScore = 800
	catalog.Candidates[3].QualityScore = 1
	catalog.Candidates[2].Dependencies = []string{catalog.Candidates[3].ID}

	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].FeatureKeys = []string{"duplicate-optional-capability"}
	evidence[0].DomainKeys = nil
	evidence[1].FeatureKeys = []string{"required-framework-capability"}
	evidence[1].DomainKeys = nil
	evidence[2].FeatureKeys = []string{"duplicate-optional-capability"}
	evidence[2].DomainKeys = nil
	evidence[3].FeatureKeys = nil
	evidence[3].DomainKeys = initialFrameworkRequiredDomainKeys()
	evidence[3].RequiredInfrastructure = true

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

	selected := make(map[string]bool, len(proposal.Selected))
	for _, candidate := range proposal.Selected {
		selected[candidate.ID] = true
	}
	for _, index := range []int{1, 2, 3} {
		if !selected[catalog.Candidates[index].ID] {
			t.Fatalf("dependency-closure goal provider %d was omitted: %+v", index, proposal)
		}
	}
	if selected[catalog.Candidates[0].ID] {
		t.Fatalf("higher-score duplicate optional candidate displaced the dependency closure: %+v", proposal)
	}
	if proposal.AdmissibleEnabledModCount != 3 ||
		proposal.RecommendedEnabledModCount != 3 ||
		!proposal.RequiredFeatureCoverageComplete ||
		!proposal.RequiredDomainCoverageComplete {
		t.Fatalf("dependency-closure goals were not fully preserved: %+v", proposal)
	}
}
