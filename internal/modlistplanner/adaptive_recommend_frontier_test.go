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
	if proposal.AdmissibleEnabledModCount != 3 || proposal.RecommendedEnabledModCount != 3 {
		t.Fatalf("known-feasible frontier was not preserved: %+v", proposal)
	}
	for _, index := range []int{0, 1, 2} {
		if !selected[catalog.Candidates[index].ID] || !recommended[catalog.Candidates[index].ID] {
			t.Fatalf("required known-feasible candidate %d was omitted: %+v", index, proposal)
		}
	}
	if selected[catalog.Candidates[3].ID] || recommended[catalog.Candidates[3].ID] {
		t.Fatalf("conflicting heuristic trap escaped the known-feasible frontier: %+v", proposal)
	}
}

func TestInitialFrameworkRecommendationRepairsConflictTrapUnderCapacityPressure(t *testing.T) {
	catalog := syntheticCatalog(5)
	catalog.Candidates[0].QualityScore = 1000
	catalog.Candidates[1].QualityScore = 900
	catalog.Candidates[2].QualityScore = 800
	catalog.Candidates[3].QualityScore = 700
	catalog.Candidates[4].QualityScore = 100

	// Candidate 1 is the deterministic first-attempt trap: it covers A/B and
	// every mandatory domain, but conflicts with both the alternative root and
	// the only remaining C provider. Excluding that root permits candidate 2
	// plus candidate 3 to satisfy the same goals inside the two-MOD ceiling.
	catalog.Candidates[1].Conflicts = []string{catalog.Candidates[2].ID, catalog.Candidates[4].ID}
	catalog.Candidates[2].Conflicts = []string{catalog.Candidates[1].ID}
	catalog.Candidates[4].Conflicts = []string{catalog.Candidates[1].ID}

	evidence := adaptiveEvidenceFor(catalog)
	evidence[0].FeatureKeys = []string{"optional-high-score"}
	evidence[0].DomainKeys = nil
	evidence[1].FeatureKeys = []string{"required-framework-a", "required-framework-b"}
	evidence[1].DomainKeys = initialFrameworkRequiredDomainKeys()
	evidence[2].FeatureKeys = []string{"required-framework-a", "required-framework-c"}
	evidence[2].DomainKeys = initialFrameworkRequiredDomainKeys()
	evidence[3].FeatureKeys = []string{"required-framework-b"}
	evidence[3].DomainKeys = nil
	evidence[4].FeatureKeys = []string{"required-framework-c"}
	evidence[4].DomainKeys = nil

	requiredFeatures := []string{"required-framework-a", "required-framework-b", "required-framework-c"}
	requiredDomains := initialFrameworkRequiredDomainKeys()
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

	selected := make(map[string]bool, len(proposal.Selected))
	for _, candidate := range proposal.Selected {
		selected[candidate.ID] = true
	}
	if proposal.AdmissibleEnabledModCount != 2 || proposal.RecommendedEnabledModCount != 2 {
		t.Fatalf("bounded conflict repair did not preserve the feasible two-candidate frontier: %+v", proposal)
	}
	for _, index := range []int{2, 3} {
		if !selected[catalog.Candidates[index].ID] {
			t.Fatalf("feasible conflict-repair candidate %d was omitted: %+v", index, proposal)
		}
	}
	for _, index := range []int{0, 1, 4} {
		if selected[catalog.Candidates[index].ID] {
			t.Fatalf("greedy trap or unnecessary candidate %d survived bounded repair: %+v", index, proposal)
		}
	}
	if proposal.RecommendationSearchEvaluationsUsed <= len(catalog.Candidates) {
		t.Fatalf("test did not exercise a second deterministic recommendation attempt: %+v", proposal)
	}
	if proposal.RecommendationRepairAttemptBudget != maxAdaptiveRecommendationAttempts ||
		proposal.RecommendationRepairAttemptsUsed <= 1 ||
		proposal.RecommendationRepairAttemptsUsed > proposal.RecommendationRepairAttemptBudget {
		t.Fatalf("repair attempt accounting mismatch: %+v", proposal)
	}
	if proposal.RecommendationRepairExclusionReferenceBudget != maxAdaptiveRecommendationExclusionReferences ||
		proposal.RecommendationRepairExclusionReferencesUsed <= 0 ||
		proposal.RecommendationRepairExclusionReferencesUsed > proposal.RecommendationRepairExclusionReferenceBudget {
		t.Fatalf("repair exclusion-reference accounting mismatch: %+v", proposal)
	}
	if proposal.RecommendationRepairExclusionByteBudget != maxAdaptiveRecommendationExclusionBytes ||
		proposal.RecommendationRepairExclusionBytesUsed <= 0 ||
		proposal.RecommendationRepairExclusionBytesUsed > proposal.RecommendationRepairExclusionByteBudget {
		t.Fatalf("repair exclusion-byte accounting mismatch: %+v", proposal)
	}
	mutated := proposal
	mutated.RecommendationRepairAttemptsUsed++
	if adaptiveProposalIdentity(mutated) == proposal.ProposalSHA256 {
		t.Fatalf("proposal identity did not bind repair attempt usage: %+v", proposal)
	}
	mutated = proposal
	mutated.RecommendationRepairExclusionReferencesUsed++
	if adaptiveProposalIdentity(mutated) == proposal.ProposalSHA256 {
		t.Fatalf("proposal identity did not bind exclusion-reference usage: %+v", proposal)
	}
	mutated = proposal
	mutated.RecommendationRepairExclusionBytesUsed++
	if adaptiveProposalIdentity(mutated) == proposal.ProposalSHA256 {
		t.Fatalf("proposal identity did not bind exclusion-byte usage: %+v", proposal)
	}
	mutated = proposal
	mutated.RecommendationRepairResourceBudgetReached = !mutated.RecommendationRepairResourceBudgetReached
	if adaptiveProposalIdentity(mutated) == proposal.ProposalSHA256 {
		t.Fatalf("proposal identity did not bind repair resource-budget state: %+v", proposal)
	}
}
