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
	evidence[0].DomainKeys = initialFrameworkRequiredDomainKeys()
	evidence[1].FeatureKeys = []string{"camera-core"}
	evidence[2].FeatureKeys = []string{"cosmetic-a"}
	evidence[3].FeatureKeys = []string{"cosmetic-b"}
	evidence[4].FeatureKeys = []string{"cosmetic-c"}
	catalog.Candidates[0].QualityScore = 1000
	catalog.Candidates[1].QualityScore = 999
	requiredFeatures := []string{"camera-core", "combat-core"}
	requiredDomains := initialFrameworkRequiredDomainKeys()
	proposal, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:             AdaptiveRequestSchemaVersion,
		PlanMode:                  AdaptivePlanModeInitialFramework,
		RequestedCeiling:          5,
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
	if proposal.AdmissibleEnabledModCount != 5 || proposal.RecommendedEnabledModCount != 2 || len(proposal.Recommended) != 2 {
		t.Fatalf("expected separate admissible and smallest feature-complete sets, got %+v", proposal)
	}
	if proposal.CoveredRequiredFeatureCount != 2 || !proposal.RequiredFeatureCoverageComplete || proposal.CoveredRequiredDomainCount != len(requiredDomains) || !proposal.RequiredDomainCoverageComplete || !proposal.InitialFrameworkComplete || proposal.InitialFrameworkStatus != FrameworkStatusCompleteBelowTargetNoPadding {
		t.Fatalf("expected complete no-padding framework status, got %+v", proposal)
	}
}

func TestAdaptiveScaleFailsClosedOnMissingRequiredFeatureProvider(t *testing.T) {
	catalog := syntheticCatalog(2)
	requiredFeatures := []string{"missing-reviewed-goal"}
	requiredDomains := initialFrameworkRequiredDomainKeys()
	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:             AdaptiveRequestSchemaVersion,
		PlanMode:                  AdaptivePlanModeInitialFramework,
		RequestedCeiling:          2,
		FullPluginBudget:          254,
		LightPluginBudget:         4096,
		RequiredFeatureKeys:       requiredFeatures,
		RequiredDomainKeys:        requiredDomains,
		PreferSmallestCoherentSet: true,
		FeatureProfileSHA256:      adaptiveFeatureProfileIdentity(requiredFeatures, requiredDomains),
	}, adaptiveEvidenceFor(catalog))
	if err == nil || !strings.Contains(err.Error(), "have no candidate provider") {
		t.Fatalf("expected missing feature-provider rejection, got %v", err)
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
		PlanMode:          AdaptivePlanModeCapacityProbe,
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

func TestAdaptiveScaleReportsAllIndependentEvidenceBlockers(t *testing.T) {
	catalog := syntheticCatalog(2)
	evidence := adaptiveEvidenceFor(catalog)
	evidence[1].PatchClosureComplete = false
	evidence[1].RuntimeCompatibilityComplete = false
	evidence[1].SaveCompatibilityAdmissible = false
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
	if len(proposal.Blocked) != 1 {
		t.Fatalf("expected one blocked candidate, got %+v", proposal.Blocked)
	}
	for _, marker := range []string{"required patch closure is incomplete", "runtime compatibility is incomplete", "save-compatibility evidence is not admissible"} {
		if !strings.Contains(proposal.Blocked[0].Reason, marker) {
			t.Fatalf("missing blocker %q in %q", marker, proposal.Blocked[0].Reason)
		}
	}
}

func TestAdaptiveScaleRejectsRiskComponentsAboveBound(t *testing.T) {
	catalog := syntheticCatalog(1)
	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].PatchDebtWeight = maxAdaptiveRiskComponent + 1
	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  1,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, evidence)
	if err == nil || !strings.Contains(err.Error(), "outside 0..") {
		t.Fatalf("expected bounded risk-weight rejection, got %v", err)
	}
}

func TestAdaptiveScaleRejectsRequestsAboveValidatedSinglePlanEnvelope(t *testing.T) {
	catalog := syntheticCatalog(1)
	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  ValidatedSinglePlanEnvelope + 1,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, adaptiveEvidenceFor(catalog))
	if err == nil || !strings.Contains(err.Error(), "requested_ceiling") {
		t.Fatalf("expected single-plan-envelope rejection, got %v", err)
	}
}

func TestAdaptiveScaleAccountsForEveryCandidate(t *testing.T) {
	catalog := syntheticCatalog(12)
	proposal, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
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
		t.Fatalf("expected seven evaluation-limit-suppressed candidates, got %+v", proposal.Suppressed)
	}
	assertAdaptiveResultSetsDisjoint(t, proposal)
}

func TestAdaptiveScaleIsDeterministicAcrossCatalogAndEvidenceOrder(t *testing.T) {
	catalog := syntheticCatalog(20)
	evidence := adaptiveEvidenceFor(catalog)
	request := AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  10,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}
	first, err := PlanAdaptive(testHardware(32), catalog, request, evidence)
	if err != nil {
		t.Fatal(err)
	}
	for left, right := 0, len(catalog.Candidates)-1; left < right; left, right = left+1, right-1 {
		catalog.Candidates[left], catalog.Candidates[right] = catalog.Candidates[right], catalog.Candidates[left]
		evidence[left], evidence[right] = evidence[right], evidence[left]
	}
	second, err := PlanAdaptive(testHardware(32), catalog, request, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if fmt.Sprint(first.Selected) != fmt.Sprint(second.Selected) || fmt.Sprint(first.Blocked) != fmt.Sprint(second.Blocked) || fmt.Sprint(first.Suppressed) != fmt.Sprint(second.Suppressed) || first.SemanticInputSHA256 != second.SemanticInputSHA256 || first.ProposalSHA256 != second.ProposalSHA256 {
		t.Fatalf("adaptive plan is not deterministic across input order:\nfirst=%+v\nsecond=%+v", first, second)
	}
}

func assertAdaptiveResultSetsDisjoint(t *testing.T, proposal AdaptiveProposal) {
	t.Helper()
	seen := make(map[string]string)
	for _, item := range proposal.Selected {
		seen[item.ID] = "selected"
	}
	for _, item := range proposal.Blocked {
		if previous := seen[item.ID]; previous != "" {
			t.Fatalf("candidate %q appears in %s and blocked", item.ID, previous)
		}
		seen[item.ID] = "blocked"
	}
	for _, item := range proposal.Suppressed {
		if previous := seen[item.ID]; previous != "" {
			t.Fatalf("candidate %q appears in %s and suppressed", item.ID, previous)
		}
		seen[item.ID] = "suppressed"
	}
}
