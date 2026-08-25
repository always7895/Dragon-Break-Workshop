package modlistplanner

import (
	"errors"
	"strings"
	"testing"
)

func TestRequiredInfrastructureCannotBypassUnmaintainedState(t *testing.T) {
	catalog := syntheticCatalog(1)
	evidence := adaptiveEvidenceFor(catalog)[0]
	evidence.RequiredInfrastructure = true
	evidence.FeatureKeys = nil

	for _, maintenanceState := range []string{"deprecated", "unknown"} {
		t.Run(maintenanceState, func(t *testing.T) {
			item := evidence
			item.MaintenanceState = maintenanceState
			reasons := adaptiveClosureEvidenceReasons(
				[]string{item.CandidateID},
				map[string]AdaptiveEvidence{item.CandidateID: item},
			)
			if joined := strings.Join(reasons, "; "); !strings.Contains(joined, "maintenance state is not admissible") {
				t.Fatalf("required infrastructure bypassed %s maintenance state: %q", maintenanceState, joined)
			}
		})
	}
}

func TestInitialFrameworkRequiredClosureAboveResolvedLimitFailsClosed(t *testing.T) {
	catalog, evidence, requiredFeatures, requiredDomains := transitiveRequiredClosureFixture()

	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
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
	if err == nil || !errors.Is(err, ErrPlanInfeasible) {
		t.Fatalf("required dependency closure above the resolved limit must fail closed, got %v", err)
	}
	if !strings.Contains(err.Error(), "bounded goal-focused recommendation") {
		t.Fatalf("required dependency closure failure was not explicit: %v", err)
	}
}

func TestInitialFrameworkSelectsTransitiveRequiredDependencyClosure(t *testing.T) {
	catalog, evidence, requiredFeatures, requiredDomains := transitiveRequiredClosureFixture()

	proposal, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:             AdaptiveRequestSchemaVersion,
		PlanMode:                  AdaptivePlanModeInitialFramework,
		RequestedCeiling:          4,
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
	for _, item := range proposal.Selected {
		selected[item.ID] = true
	}
	for _, candidate := range catalog.Candidates {
		if !selected[candidate.ID] {
			t.Fatalf("transitive required dependency %q was omitted: %+v", candidate.ID, proposal)
		}
	}
	if proposal.AdmissibleEnabledModCount != 4 || proposal.RecommendedEnabledModCount != 4 ||
		!proposal.RequiredFeatureCoverageComplete || !proposal.RequiredDomainCoverageComplete {
		t.Fatalf("transitive required closure was not preserved: %+v", proposal)
	}
}

func TestInitialFrameworkRequiredClosureSurvivesMultidimensionalBudgetPressure(t *testing.T) {
	catalog := syntheticCatalog(3)
	const gib = uint64(1024 * 1024 * 1024)

	catalog.Candidates[0].QualityScore = 1000
	catalog.Candidates[0].PluginClass = PluginFull
	catalog.Candidates[0].VRAMBytes = 90 * gib
	catalog.Candidates[1].QualityScore = 900
	catalog.Candidates[1].PluginClass = PluginFull
	catalog.Candidates[1].VRAMBytes = 20 * gib
	catalog.Candidates[1].Dependencies = []string{catalog.Candidates[2].ID}
	catalog.Candidates[2].QualityScore = 1
	catalog.Candidates[2].VRAMBytes = 10 * gib

	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].FeatureKeys = []string{"optional-high-score"}
	evidence[0].DomainKeys = nil
	evidence[1].FeatureKeys = []string{"required-framework-capability"}
	evidence[1].DomainKeys = initialFrameworkRequiredDomainKeys()
	evidence[2].FeatureKeys = nil
	evidence[2].DomainKeys = nil
	evidence[2].RequiredInfrastructure = true

	requiredFeatures := []string{"required-framework-capability"}
	requiredDomains := initialFrameworkRequiredDomainKeys()
	proposal, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:             AdaptiveRequestSchemaVersion,
		PlanMode:                  AdaptivePlanModeInitialFramework,
		RequestedCeiling:          3,
		FullPluginBudget:          1,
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
	for _, item := range proposal.Selected {
		selected[item.ID] = true
	}
	if selected[catalog.Candidates[0].ID] {
		t.Fatalf("optional high-score candidate displaced the required closure: %+v", proposal)
	}
	for _, index := range []int{1, 2} {
		if !selected[catalog.Candidates[index].ID] {
			t.Fatalf("required closure candidate %d was omitted under budget pressure: %+v", index, proposal)
		}
	}
	if proposal.FullPluginCount != 1 || proposal.Totals.VRAMBytes != 30*gib ||
		proposal.AdmissibleEnabledModCount != 2 || proposal.RecommendedEnabledModCount != 2 {
		t.Fatalf("multidimensional budget accounting drifted: %+v", proposal)
	}
}

func transitiveRequiredClosureFixture() (Catalog, []AdaptiveEvidence, []string, []string) {
	catalog := syntheticCatalog(4)
	catalog.Candidates[0].Dependencies = []string{catalog.Candidates[1].ID}
	catalog.Candidates[1].Dependencies = []string{catalog.Candidates[2].ID}
	catalog.Candidates[2].Dependencies = []string{catalog.Candidates[3].ID}

	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].FeatureKeys = []string{"required-framework-capability"}
	evidence[0].DomainKeys = initialFrameworkRequiredDomainKeys()
	for index := 1; index < len(evidence); index++ {
		evidence[index].FeatureKeys = nil
		evidence[index].DomainKeys = nil
		evidence[index].RequiredInfrastructure = true
	}

	requiredFeatures := []string{"required-framework-capability"}
	return catalog, evidence, requiredFeatures, initialFrameworkRequiredDomainKeys()
}
