package modlistplanner

import "testing"

func TestInitialFrameworkAdmitsDuplicateFeatureProviderForUnmetMandatoryDomain(t *testing.T) {
	catalog := syntheticCatalog(2)
	catalog.Candidates[0].QualityScore = 1000
	catalog.Candidates[1].QualityScore = 900
	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].FeatureKeys = []string{"shared-reviewed-capability"}
	evidence[1].FeatureKeys = []string{"shared-reviewed-capability"}
	requiredDomains := initialFrameworkRequiredDomainKeys()
	evidence[0].DomainKeys = append([]string(nil), requiredDomains[:len(requiredDomains)-1]...)
	evidence[1].DomainKeys = []string{requiredDomains[len(requiredDomains)-1]}
	requiredFeatures := []string{"shared-reviewed-capability"}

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
	if proposal.RecommendedEnabledModCount != 2 || !proposal.RequiredDomainCoverageComplete || !proposal.InitialFrameworkComplete {
		t.Fatalf("unmet mandatory domain must count as reviewed value without permitting featureless padding: %+v", proposal)
	}
}
