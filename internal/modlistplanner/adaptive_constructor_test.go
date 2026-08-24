package modlistplanner

import "testing"

func TestCanonicalInitialFrameworkConstructorBindsDomainsAndFeatureProfile(t *testing.T) {
	features := []string{"combat-core", "ui-core"}
	request, err := NewInitialFrameworkRequest(features, 0, 254, 4096, 0)
	if err != nil {
		t.Fatal(err)
	}
	if request.PlanMode != AdaptivePlanModeInitialFramework || request.MinimumEnabledMods != 0 || !request.PreferSmallestCoherentSet {
		t.Fatalf("canonical first-framework constructor changed count semantics: %+v", request)
	}
	if len(request.RequiredDomainKeys) != 20 || request.FeatureProfileSHA256 == "" {
		t.Fatalf("canonical first-framework constructor omitted domain/profile binding: %+v", request)
	}
	request.RequiredDomainKeys[0] = "mutated"
	fresh := InitialFrameworkRequiredDomainKeys()
	if fresh[0] == "mutated" {
		t.Fatal("mandatory-domain constructor leaked mutable package state")
	}
}

func TestCanonicalCapacityProbeConstructorCannotEmitRecommendationControls(t *testing.T) {
	request, err := NewAdaptiveCapacityProbeRequest(0, 254, 4096, 0)
	if err != nil {
		t.Fatal(err)
	}
	if request.PlanMode != AdaptivePlanModeCapacityProbe || len(request.RequiredFeatureKeys) != 0 || len(request.RequiredDomainKeys) != 0 || request.MinimumEnabledMods != 0 || request.PreferSmallestCoherentSet {
		t.Fatalf("capacity-probe constructor opened recommendation controls: %+v", request)
	}
}
