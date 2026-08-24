package modlistplanner

import (
	"strings"
	"testing"
)

func TestAdaptiveScaleSupports5000EnabledModsWithoutForceFill(t *testing.T) {
	catalog := syntheticCatalog(5200)
	proposal, err := PlanAdaptive(testHardware(64), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  ValidatedSinglePlanEnvelope,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, adaptiveEvidenceFor(catalog))
	if err != nil {
		t.Fatal(err)
	}
	if proposal.ValidatedSinglePlanEnvelope != 5000 || proposal.ResolvedEvaluationLimit != 5000 || proposal.AdmissibleEnabledModCount != 5000 {
		t.Fatalf("unexpected 5000 single-plan envelope proposal: %+v", proposal)
	}
	if proposal.RecommendedEnabledModCount != 0 || len(proposal.Recommended) != 0 {
		t.Fatalf("capacity probe must not become a product recommendation: %+v", proposal)
	}
	if proposal.GlobalEnabledModCapClaimed || proposal.RealRuntimeCapacityClaimed || proposal.InitialFrameworkComplete || proposal.InitialFrameworkStatus != FrameworkStatusNotApplicable {
		t.Fatalf("capacity probe overclaimed global/runtime/framework acceptance: %+v", proposal)
	}
	if !proposal.ProposalOnly || proposal.FormalProfileWrite || proposal.ModActivation || proposal.LOOTApply || proposal.LoadOrderApply || proposal.CloudAutoInvocation {
		t.Fatalf("adaptive proposal opened a production boundary: %+v", proposal)
	}
}

func TestAdaptiveScaleReturnsLowerAdmissibleCountInsteadOfForceFilling(t *testing.T) {
	catalog := syntheticCatalog(20)
	profile := testHardware(16)
	for index := range catalog.Candidates {
		catalog.Candidates[index].VRAMBytes = profile.Envelope.VRAMBudgetBytes / 4
	}
	proposal, err := PlanAdaptive(profile, catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  20,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, adaptiveEvidenceFor(catalog))
	if err != nil {
		t.Fatal(err)
	}
	if proposal.AdmissibleEnabledModCount >= 20 || proposal.AdmissibleEnabledModCount == 0 {
		t.Fatalf("expected a lower non-zero hardware-limited count, got %+v", proposal)
	}
}

func TestAdaptiveScaleFailsClosedOnPatchDebtAndSaveRisk(t *testing.T) {
	catalog := syntheticCatalog(4)
	evidence := adaptiveEvidenceFor(catalog)
	evidence[1].PatchClosureComplete = false
	evidence[2].SaveCompatibilityAdmissible = false
	proposal, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  4,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if proposal.AdmissibleEnabledModCount != 2 {
		t.Fatalf("expected two admissible mods, got %+v", proposal)
	}
	joined := ""
	for _, blocked := range proposal.Blocked {
		joined += blocked.Reason + "\n"
	}
	if !strings.Contains(joined, "required patch closure is incomplete") || !strings.Contains(joined, "save-compatibility evidence is not admissible") {
		t.Fatalf("missing fail-closed blocker evidence: %q", joined)
	}
}

func TestAdaptiveScaleSuppressesPureDuplicateFunctionality(t *testing.T) {
	catalog := syntheticCatalog(2)
	catalog.Candidates[0].QualityScore = 1000
	catalog.Candidates[1].QualityScore = 900
	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].FeatureKeys = []string{"camera-lock-on"}
	evidence[1].FeatureKeys = []string{"camera-lock-on"}
	proposal, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  2,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if proposal.AdmissibleEnabledModCount != 1 || proposal.Selected[0].ID != catalog.Candidates[0].ID {
		t.Fatalf("expected higher-quality unique provider only, got %+v", proposal)
	}
	if len(proposal.Blocked) != 1 || !strings.Contains(proposal.Blocked[0].Reason, "no unique reviewed capability") {
		t.Fatalf("expected duplicate-functionality suppression evidence, got %+v", proposal.Blocked)
	}
}

func TestAdaptiveScaleRejectsCountOnlyCandidates(t *testing.T) {
	catalog := syntheticCatalog(1)
	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].FeatureKeys = nil
	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  1,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, evidence)
	if err == nil || !strings.Contains(err.Error(), "count-only addition") {
		t.Fatalf("expected count-only candidate rejection, got %v", err)
	}
}

func TestAdaptiveScaleAllowsFeaturelessRequiredInfrastructureOnlyThroughDependencyClosure(t *testing.T) {
	catalog := syntheticCatalog(2)
	catalog.Candidates[1].Dependencies = []string{catalog.Candidates[0].ID}
	catalog.Candidates[1].QualityScore = 1000
	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].FeatureKeys = nil
	evidence[0].RequiredInfrastructure = true
	evidence[1].FeatureKeys = []string{"feature-root"}
	proposal, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  2,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if proposal.AdmissibleEnabledModCount != 2 {
		t.Fatalf("expected required infrastructure through dependency closure, got %+v", proposal)
	}
	for _, blocked := range proposal.Blocked {
		if blocked.ID == catalog.Candidates[0].ID {
			t.Fatalf("selected dependency remained blocked: %+v", proposal)
		}
	}
}

func TestAdaptiveScaleDoesNotSelectFeaturelessInfrastructureAsStandalonePadding(t *testing.T) {
	catalog := syntheticCatalog(1)
	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].FeatureKeys = nil
	evidence[0].RequiredInfrastructure = true
	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  1,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, evidence)
	if err == nil || !strings.Contains(err.Error(), "no candidates passed") {
		t.Fatalf("expected featureless infrastructure padding to be rejected, got %v", err)
	}
}
