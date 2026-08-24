package modlistplanner

import (
	"strings"
	"testing"
)

func TestInitialFrameworkCompletesInside850To1000TargetByFeatureCoverage(t *testing.T) {
	catalog := syntheticCatalog(900)
	evidence := adaptiveEvidenceFor(catalog)
	required := make([]string, 0, 850)
	for index := range catalog.Candidates {
		if index < 850 {
			catalog.Candidates[index].QualityScore = 1000
			required = append(required, evidence[index].FeatureKeys[0])
		} else {
			catalog.Candidates[index].QualityScore = 0
		}
	}
	proposal, err := PlanAdaptive(testHardware(64), catalog, AdaptiveRequest{
		SchemaVersion:             AdaptiveRequestSchemaVersion,
		PlanMode:                  AdaptivePlanModeInitialFramework,
		RequestedCeiling:          0,
		FullPluginBudget:          254,
		LightPluginBudget:         4096,
		RequiredFeatureKeys:       required,
		PreferSmallestCoherentSet: true,
		FeatureProfileSHA256:      strings.Repeat("F", 64),
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if proposal.RecommendedEnabledModCount != 850 || proposal.InitialFrameworkStatus != FrameworkStatusCompleteInTarget || !proposal.InitialFrameworkComplete {
		t.Fatalf("expected feature-complete 850-MOD first framework, got %+v", proposal)
	}
	if proposal.AdmissibleEnabledModCount != 900 {
		t.Fatalf("admissible frontier and first-framework recommendation must remain separate: %+v", proposal)
	}
}

func TestInitialFrameworkDoesNotPadACompleteSetTo850(t *testing.T) {
	catalog := syntheticCatalog(10)
	evidence := adaptiveEvidenceFor(catalog)
	proposal, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:             AdaptiveRequestSchemaVersion,
		PlanMode:                  AdaptivePlanModeInitialFramework,
		RequestedCeiling:          0,
		FullPluginBudget:          254,
		LightPluginBudget:         4096,
		RequiredFeatureKeys:       []string{evidence[0].FeatureKeys[0], evidence[1].FeatureKeys[0]},
		PreferSmallestCoherentSet: true,
		FeatureProfileSHA256:      strings.Repeat("F", 64),
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if proposal.RecommendedEnabledModCount != 2 || proposal.InitialFrameworkStatus != FrameworkStatusCompleteBelowTargetNoPadding || !proposal.InitialFrameworkComplete {
		t.Fatalf("complete framework must not be padded to the target range: %+v", proposal)
	}
}

func TestInitialFrameworkAbove1000RequiresReviewInsteadOfSilentCompletion(t *testing.T) {
	catalog := syntheticCatalog(1100)
	evidence := adaptiveEvidenceFor(catalog)
	required := make([]string, 0, 1001)
	for index := range catalog.Candidates {
		if index < 1001 {
			catalog.Candidates[index].QualityScore = 1000
			required = append(required, evidence[index].FeatureKeys[0])
		} else {
			catalog.Candidates[index].QualityScore = 0
		}
	}
	proposal, err := PlanAdaptive(testHardware(64), catalog, AdaptiveRequest{
		SchemaVersion:             AdaptiveRequestSchemaVersion,
		PlanMode:                  AdaptivePlanModeInitialFramework,
		RequestedCeiling:          0,
		FullPluginBudget:          254,
		LightPluginBudget:         4096,
		RequiredFeatureKeys:       required,
		PreferSmallestCoherentSet: true,
		FeatureProfileSHA256:      strings.Repeat("F", 64),
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if proposal.RecommendedEnabledModCount != 1001 || proposal.InitialFrameworkStatus != FrameworkStatusAboveTargetReviewRequired || proposal.InitialFrameworkComplete {
		t.Fatalf("above-target framework must require explicit review: %+v", proposal)
	}
}

func TestAutomaticEvaluationLimitUsesValidatedEnvelopeWithoutClaimingGlobalCap(t *testing.T) {
	catalog := syntheticCatalog(5200)
	proposal, err := PlanAdaptive(testHardware(64), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  0,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, adaptiveEvidenceFor(catalog))
	if err != nil {
		t.Fatal(err)
	}
	if proposal.ResolvedEvaluationLimit != ValidatedSinglePlanEnvelope || proposal.GlobalEnabledModCapClaimed {
		t.Fatalf("automatic single-plan envelope was treated as a global cap: %+v", proposal)
	}
}

func TestExpansionDeltaFailsClosedUntilBaselineSetGraphExists(t *testing.T) {
	catalog := syntheticCatalog(1)
	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:                AdaptiveRequestSchemaVersion,
		PlanMode:                     AdaptivePlanModeExpansionDelta,
		RequestedCeiling:             1,
		FullPluginBudget:             254,
		LightPluginBudget:            4096,
		BaselinePlanSHA256:           strings.Repeat("A", 64),
		BaselineFeatureProfileSHA256: strings.Repeat("B", 64),
		ExpansionGeneration:          1,
	}, adaptiveEvidenceFor(catalog))
	if err == nil || !strings.Contains(err.Error(), "Event142 baseline-set graph") {
		t.Fatalf("expected expansion to fail closed until baseline graph support exists, got %v", err)
	}
}

func TestInitialFrameworkRejectsCountMinimumAsCompletionProxy(t *testing.T) {
	catalog := syntheticCatalog(2)
	evidence := adaptiveEvidenceFor(catalog)
	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:             AdaptiveRequestSchemaVersion,
		PlanMode:                  AdaptivePlanModeInitialFramework,
		RequestedCeiling:          2,
		MinimumEnabledMods:        1,
		FullPluginBudget:          254,
		LightPluginBudget:         4096,
		RequiredFeatureKeys:       []string{evidence[0].FeatureKeys[0]},
		PreferSmallestCoherentSet: true,
		FeatureProfileSHA256:      strings.Repeat("F", 64),
	}, evidence)
	if err == nil || !strings.Contains(err.Error(), "target, not a minimum") {
		t.Fatalf("expected count-minimum proxy rejection, got %v", err)
	}
}
