package modlistplanner

import (
	"fmt"
	"strings"
	"testing"
)

func TestAdaptiveScaleCanPreferSmallestFeatureCompleteSet(t *testing.T) {
	catalog := syntheticCatalog(5)
	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].FeatureKeys = []string{"combat-core"}
	evidence[1].FeatureKeys = []string{"camera-core"}
	evidence[2].FeatureKeys = []string{"cosmetic-a"}
	evidence[3].FeatureKeys = []string{"cosmetic-b"}
	evidence[4].FeatureKeys = []string{"cosmetic-c"}
	catalog.Candidates[0].QualityScore = 1000
	catalog.Candidates[1].QualityScore = 999
	proposal, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:             AdaptiveRequestSchemaVersion,
		RequestedCeiling:          5,
		FullPluginBudget:          254,
		LightPluginBudget:         4096,
		RequiredFeatureKeys:       []string{"camera-core", "combat-core"},
		PreferSmallestCoherentSet: true,
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if proposal.RecommendedEnabledModCount != 2 || proposal.CoveredRequiredFeatureCount != 2 || !proposal.RequiredFeatureCoverageComplete {
		t.Fatalf("expected smallest feature-complete set, got %+v", proposal)
	}
}

func TestAdaptiveScaleFailsClosedOnMissingRequiredFeature(t *testing.T) {
	catalog := syntheticCatalog(2)
	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:       AdaptiveRequestSchemaVersion,
		RequestedCeiling:    2,
		FullPluginBudget:    254,
		LightPluginBudget:   4096,
		RequiredFeatureKeys: []string{"missing-reviewed-goal"},
	}, adaptiveEvidenceFor(catalog))
	if err == nil || !strings.Contains(err.Error(), "required feature coverage incomplete") {
		t.Fatalf("expected missing feature-goal rejection, got %v", err)
	}
}

func TestAdaptiveScaleRejectsStaleMaintenanceAndIncompleteNativeABI(t *testing.T) {
	catalog := syntheticCatalog(3)
	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].MaintenanceEvidenceCurrent = false
	evidence[1].NativeDLLCount = 1
	evidence[1].NativeABICompatibilityComplete = false
	proposal, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		RequestedCeiling:  3,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if proposal.AdmissibleEnabledModCount != 1 {
		t.Fatalf("expected only one admissible candidate, got %+v", proposal)
	}
	joined := ""
	for _, blocked := range proposal.Blocked {
		joined += blocked.Reason + "\n"
	}
	if !strings.Contains(joined, "maintenance evidence is stale") || !strings.Contains(joined, "native ABI compatibility is incomplete") {
		t.Fatalf("missing maintenance/native blockers: %q", joined)
	}
}

func TestAdaptiveScaleRejectsRiskComponentsAboveBound(t *testing.T) {
	catalog := syntheticCatalog(1)
	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].PatchDebtWeight = maxAdaptiveRiskComponent + 1
	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		RequestedCeiling:  1,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, evidence)
	if err == nil || !strings.Contains(err.Error(), "outside 0..") {
		t.Fatalf("expected bounded risk-weight rejection, got %v", err)
	}
}

func TestAdaptiveScaleRejectsRequestsAboveValidatedCapacity(t *testing.T) {
	catalog := syntheticCatalog(1)
	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		RequestedCeiling:  ValidatedCapacityCeiling + 1,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, adaptiveEvidenceFor(catalog))
	if err == nil || !strings.Contains(err.Error(), "requested_ceiling") {
		t.Fatalf("expected capacity-ceiling rejection, got %v", err)
	}
}

func TestAdaptiveScaleAccountsForEveryCandidate(t *testing.T) {
	catalog := syntheticCatalog(12)
	proposal, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		RequestedCeiling:  5,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, adaptiveEvidenceFor(catalog))
	if err != nil {
		t.Fatal(err)
	}
	if got := len(proposal.Selected) + len(proposal.Blocked) + len(proposal.Suppressed); got != len(catalog.Candidates) {
		t.Fatalf("candidate accounting drift: selected=%d blocked=%d suppressed=%d catalog=%d", len(proposal.Selected), len(proposal.Blocked), len(proposal.Suppressed), len(catalog.Candidates))
	}
	if len(proposal.Suppressed) != 7 {
		t.Fatalf("expected seven capacity-suppressed candidates, got %+v", proposal.Suppressed)
	}
}

func TestAdaptiveScaleIsDeterministicAcrossCatalogAndEvidenceOrder(t *testing.T) {
	catalog := syntheticCatalog(20)
	evidence := adaptiveEvidenceFor(catalog)
	first, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		RequestedCeiling:  10,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}
	for left, right := 0, len(catalog.Candidates)-1; left < right; left, right = left+1, right-1 {
		catalog.Candidates[left], catalog.Candidates[right] = catalog.Candidates[right], catalog.Candidates[left]
		evidence[left], evidence[right] = evidence[right], evidence[left]
	}
	second, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		RequestedCeiling:  10,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if fmt.Sprint(first.Selected) != fmt.Sprint(second.Selected) || fmt.Sprint(first.Blocked) != fmt.Sprint(second.Blocked) || fmt.Sprint(first.Suppressed) != fmt.Sprint(second.Suppressed) {
		t.Fatalf("adaptive plan is not deterministic across input order:\nfirst=%+v\nsecond=%+v", first, second)
	}
}
