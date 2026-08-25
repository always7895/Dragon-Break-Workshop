package modlistplanner

import (
	"strings"
	"testing"
)

func TestAdaptiveScaleReportsIndependentBlockersAfterResolvedLimit(t *testing.T) {
	catalog := syntheticCatalog(3)
	catalog.Candidates[0].QualityScore = 1000
	catalog.Candidates[1].QualityScore = 900
	catalog.Candidates[2].QualityScore = 800

	evidence := adaptiveEvidenceFor(catalog)
	evidence[1].PatchClosureComplete = false

	proposal, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  1,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}

	if proposal.AdmissibleEnabledModCount != 1 || len(proposal.Selected) != 1 || proposal.Selected[0].ID != catalog.Candidates[0].ID {
		t.Fatalf("unexpected selected frontier: %+v", proposal)
	}
	if len(proposal.Blocked) != 1 || proposal.Blocked[0].ID != catalog.Candidates[1].ID || !strings.Contains(proposal.Blocked[0].Reason, "required patch closure is incomplete") {
		t.Fatalf("independent post-limit blocker was hidden: %+v", proposal)
	}
	if len(proposal.Suppressed) != 1 || proposal.Suppressed[0].ID != catalog.Candidates[2].ID || proposal.Suppressed[0].Reason != "resolved single-plan evaluation limit reached" {
		t.Fatalf("otherwise admissible post-limit candidate was not suppressed by capacity: %+v", proposal)
	}
	assertAdaptiveResultSetsDisjoint(t, proposal)
}
