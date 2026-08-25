package modlistplanner

import (
	"fmt"
	"math"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/hardwareprofile"
)

func PlanAdaptive(profile hardwareprofile.Profile, catalog Catalog, request AdaptiveRequest, evidence []AdaptiveEvidence) (AdaptiveProposal, error) {
	if err := hardwareprofile.EnsureValid(profile); err != nil {
		return AdaptiveProposal{}, fmt.Errorf("hardware profile: %w", err)
	}
	if err := validateAdaptiveCatalogBounds(catalog); err != nil {
		return AdaptiveProposal{}, err
	}
	candidates, err := validateCatalog(catalog)
	if err != nil {
		return AdaptiveProposal{}, err
	}
	candidates = normalizeAdaptiveCandidates(candidates)
	request, planModeInferred, err := normalizeAdaptiveRequest(request)
	if err != nil {
		return AdaptiveProposal{}, err
	}
	evidenceByID, err := validateAdaptiveEvidence(candidates, evidence)
	if err != nil {
		return AdaptiveProposal{}, err
	}
	if err := validateRequiredFeatureProviderCoverage(request.RequiredFeatureKeys, evidenceByID); err != nil {
		return AdaptiveProposal{}, err
	}
	if err := validateRequiredDomainProviderCoverage(request.RequiredDomainKeys, evidenceByID); err != nil {
		return AdaptiveProposal{}, err
	}
	semanticInputSHA := adaptiveSemanticInputIdentity(profile.Envelope, candidates, request, evidenceByID)

	target := resolveAdaptiveEvaluationLimit(request, len(candidates))
	if target <= 0 {
		return AdaptiveProposal{}, fmt.Errorf("%w: resolved evaluation limit is zero", ErrPlanInfeasible)
	}
	riskBudget := request.CompositionRiskBudget
	hardwareBudget := adaptiveHardwareRiskBudget(profile.Envelope)
	if riskBudget == 0 || riskBudget > hardwareBudget {
		riskBudget = hardwareBudget
	}

	state := adaptiveState{
		plannerState: plannerState{selected: make(map[string]bool, len(candidates))},
		features:     make(map[string]bool),
		domains:      make(map[string]bool),
	}
	requiredDomainSet := make(map[string]bool, len(request.RequiredDomainKeys))
	for _, domain := range request.RequiredDomainKeys {
		requiredDomainSet[domain] = true
	}
	blocked := make(map[string]string)
	ids := make([]string, 0, len(candidates))
	for id := range candidates {
		ids = append(ids, id)
	}
	sort.Slice(ids, func(i, j int) bool {
		a := candidates[ids[i]]
		b := candidates[ids[j]]
		sa := adaptiveCandidateScore(profile.Envelope, a, evidenceByID[a.ID])
		sb := adaptiveCandidateScore(profile.Envelope, b, evidenceByID[b.ID])
		if sa != sb {
			return sa > sb
		}
		if a.QualityScore != b.QualityScore {
			return a.QualityScore > b.QualityScore
		}
		return a.ID < b.ID
	})

	if err := extendAdaptiveAdmissibleFrontier(profile, candidates, evidenceByID, request, ids, requiredDomainSet, target, riskBudget, &state, blocked); err != nil {
		return AdaptiveProposal{}, err
	}

	coveredRequired := countCoveredFeatures(request.RequiredFeatureKeys, state.features)
	coveredDomains := countCoveredDomains(request.RequiredDomainKeys, state.domains)
	var recommendation *adaptiveRecommendation
	recommendationSearchBudget := 0
	recommendationRepairAttemptBudget := 0
	recommendationRepairExclusionReferenceBudget := 0
	recommendationRepairExclusionByteBudget := 0
	if request.PlanMode == AdaptivePlanModeInitialFramework {
		recommendationSearchBudget = maxAdaptiveRecommendationEvaluations
		recommendationRepairAttemptBudget = maxAdaptiveRecommendationAttempts
		recommendationRepairExclusionReferenceBudget = maxAdaptiveRecommendationExclusionReferences
		recommendationRepairExclusionByteBudget = maxAdaptiveRecommendationExclusionBytes
		if coveredRequired != len(request.RequiredFeatureKeys) || coveredDomains != len(request.RequiredDomainKeys) {
			recommendation, err = buildInitialFrameworkRecommendation(profile, candidates, evidenceByID, request, ids, target, riskBudget)
			if err != nil {
				return AdaptiveProposal{}, err
			}
			state = adaptiveStateSeededFromRecommendation(recommendation, evidenceByID)
			blocked = make(map[string]string)
			if err := extendAdaptiveAdmissibleFrontier(profile, candidates, evidenceByID, request, ids, requiredDomainSet, target, riskBudget, &state, blocked); err != nil {
				return AdaptiveProposal{}, err
			}
			coveredRequired = countCoveredFeatures(request.RequiredFeatureKeys, state.features)
			coveredDomains = countCoveredDomains(request.RequiredDomainKeys, state.domains)
		}
	}

	if len(state.selected) == 0 {
		return AdaptiveProposal{}, fmt.Errorf("%w: no candidates passed all adaptive fail-closed gates", ErrPlanInfeasible)
	}
	if coveredRequired != len(request.RequiredFeatureKeys) {
		missing := missingRequiredFeatures(request.RequiredFeatureKeys, state.features)
		return AdaptiveProposal{}, fmt.Errorf("%w: required feature coverage incomplete: %s", ErrPlanInfeasible, strings.Join(missing, ","))
	}
	if coveredDomains != len(request.RequiredDomainKeys) {
		missing := missingRequiredDomains(request.RequiredDomainKeys, state.domains)
		return AdaptiveProposal{}, fmt.Errorf("%w: required framework-domain coverage incomplete: %s", ErrPlanInfeasible, strings.Join(missing, ","))
	}

	if request.PlanMode == AdaptivePlanModeInitialFramework && recommendation == nil {
		// The admissible frontier is already a known-feasible, mutually compatible,
		// dependency-closed superset of every required goal. Restricting the compact
		// recommendation pass to that frontier prevents an unrelated conflicting
		// candidate from turning a proven feasible plan into a heuristic false negative.
		recommendationIDs := adaptiveSelectedIDsInOrder(ids, state.selected)
		recommendation, err = buildInitialFrameworkRecommendation(profile, candidates, evidenceByID, request, recommendationIDs, target, riskBudget)
		if err != nil {
			return AdaptiveProposal{}, err
		}
	}

	selected := adaptiveSelectedMods(state.selected, candidates)
	recommended := []SelectedMod(nil)
	recommendedTotals := ResourceTotals{}
	recommendedFull := 0
	recommendedLight := 0
	recommendedRisk := 0
	recommendationEvaluations := 0
	recommendationRepairAttempts := 0
	recommendationRepairExclusionReferences := 0
	recommendationRepairExclusionBytes := 0
	recommendationRepairResourceBudgetReached := false
	frameworkStatus := FrameworkStatusNotApplicable
	frameworkComplete := false
	if recommendation != nil {
		recommended = adaptiveSelectedMods(recommendation.selected, candidates)
		recommendedTotals = recommendation.totals
		recommendedFull = recommendation.full
		recommendedLight = recommendation.light
		recommendedRisk = recommendation.compositionRisk
		recommendationEvaluations = recommendation.evaluations
		recommendationRepairAttempts = recommendation.repairAttempts
		recommendationRepairExclusionReferences = recommendation.repairExclusionReferences
		recommendationRepairExclusionBytes = recommendation.repairExclusionBytes
		recommendationRepairResourceBudgetReached = recommendation.repairResourceBudgetReached
		frameworkStatus, frameworkComplete = initialFrameworkStatus(len(recommended))
	}

	blockedMods := adaptiveBlockedMods(blocked)
	suppressed := adaptiveSuppressedMods(ids, state.selected, blocked, len(state.selected) >= target)

	proposal := AdaptiveProposal{
		SchemaVersion:                                AdaptiveProposalSchemaVersion,
		PlanMode:                                     request.PlanMode,
		PlanModeInferred:                             planModeInferred,
		SelectionAlgorithm:                           AdaptiveSelectionAlgorithm,
		AdmissibleSelectionAlgorithm:                 AdaptiveAdmissibleSelectionAlgorithm,
		RecommendationSelectionAlgorithm:             AdaptiveRecommendationSelectionAlgorithm,
		GlobalOptimalityClaimed:                      false,
		RecommendationGlobalMinimumClaimed:           false,
		RecommendationSearchEvaluationBudget:         recommendationSearchBudget,
		RecommendationSearchEvaluationsUsed:          recommendationEvaluations,
		RecommendationRepairAttemptBudget:            recommendationRepairAttemptBudget,
		RecommendationRepairAttemptsUsed:             recommendationRepairAttempts,
		RecommendationRepairExclusionReferenceBudget: recommendationRepairExclusionReferenceBudget,
		RecommendationRepairExclusionReferencesUsed:  recommendationRepairExclusionReferences,
		RecommendationRepairExclusionByteBudget:      recommendationRepairExclusionByteBudget,
		RecommendationRepairExclusionBytesUsed:       recommendationRepairExclusionBytes,
		RecommendationRepairResourceBudgetReached:    recommendationRepairResourceBudgetReached,
		GlobalEnabledModCapClaimed:                   false,
		RealRuntimeCapacityClaimed:                   false,
		ValidatedSinglePlanEnvelope:                  ValidatedSinglePlanEnvelope,
		ResolvedEvaluationLimit:                      target,
		AdmissibleEnabledModCount:                    len(state.selected),
		RecommendedEnabledModCount:                   len(recommended),
		RequiredFeatureCount:                         len(request.RequiredFeatureKeys),
		CoveredRequiredFeatureCount:                  coveredRequired,
		RequiredFeatureCoverageComplete:              coveredRequired == len(request.RequiredFeatureKeys),
		RequiredDomainCount:                          len(request.RequiredDomainKeys),
		CoveredRequiredDomainCount:                   coveredDomains,
		RequiredDomainCoverageComplete:               coveredDomains == len(request.RequiredDomainKeys),
		FeatureProfileSHA256:                         request.FeatureProfileSHA256,
		InitialFrameworkTargetMinimum:                InitialFrameworkTargetMinimum,
		InitialFrameworkTargetMaximum:                InitialFrameworkTargetMaximum,
		TargetRangeIsCompletionCriterion:             false,
		InitialFrameworkStatus:                       frameworkStatus,
		InitialFrameworkComplete:                     frameworkComplete,
		ExpansionPlanningReady:                       false,
		BaselinePlanSHA256:                           request.BaselinePlanSHA256,
		BaselineFeatureProfileSHA256:                 request.BaselineFeatureProfileSHA256,
		ExpansionGeneration:                          request.ExpansionGeneration,
		FullPluginCount:                              state.full,
		LightPluginCount:                             state.light,
		RecommendedFullPluginCount:                   recommendedFull,
		RecommendedLightPluginCount:                  recommendedLight,
		CPUWeightBudget:                              cpuWeightBudget(profile.Envelope),
		CompositionRiskBudget:                        riskBudget,
		CompositionRiskUsed:                          state.compositionRisk,
		RecommendedCompositionRiskUsed:               recommendedRisk,
		Selected:                                     selected,
		Recommended:                                  recommended,
		Totals:                                       state.totals,
		RecommendedTotals:                            recommendedTotals,
		Blocked:                                      blockedMods,
		Suppressed:                                   suppressed,
		SemanticInputSHA256:                          semanticInputSHA,
		RawInputBytesBound:                           false,
		ProposalOnly:                                 true,
		FormalProfileWrite:                           false,
		ModActivation:                                false,
		LOOTApply:                                    false,
		LoadOrderApply:                               false,
		CloudAutoInvocation:                          false,
	}
	proposal.ProposalSHA256 = adaptiveProposalIdentity(proposal)
	return proposal, nil
}

func extendAdaptiveAdmissibleFrontier(
	profile hardwareprofile.Profile,
	candidates map[string]Candidate,
	evidenceByID map[string]AdaptiveEvidence,
	request AdaptiveRequest,
	ids []string,
	requiredDomainSet map[string]bool,
	target int,
	riskBudget int,
	state *adaptiveState,
	blocked map[string]string,
) error {
	for _, id := range ids {
		limitReached := len(state.selected) >= target
		if state.selected[id] {
			continue
		}
		closure, dependencyReason := dependencyClosure(id, candidates, state.selected)
		if dependencyReason != "" {
			blocked[id] = dependencyReason
			continue
		}

		reasons := make([]string, 0)
		if !candidateAddsUniqueReviewedValue(id, evidenceByID, state.features, state.domains, requiredDomainSet) {
			reasons = append(reasons, "candidate adds no unique reviewed capability or unmet mandatory domain")
		}
		if !limitReached && len(state.selected)+len(closure) > target {
			reasons = append(reasons, "dependency closure would exceed resolved single-plan evaluation limit")
		}
		reasons = append(reasons, adaptiveClosureEvidenceReasons(closure, evidenceByID)...)
		if reason := closureEligibilityReason(closure, candidates); reason != "" {
			reasons = append(reasons, reason)
		}
		reasons = append(reasons, adaptiveConflictReasons(closure, candidates, state.selected)...)
		resourceRequest := Request{FullPluginBudget: request.FullPluginBudget, LightPluginBudget: request.LightPluginBudget}
		if reason := resourceReason(closure, candidates, profile.Envelope, resourceRequest, state.plannerState); reason != "" {
			reasons = append(reasons, reason)
		}
		closureRisk, riskOK := adaptiveClosureRisk(closure, evidenceByID)
		if !riskOK || closureRisk > math.MaxInt-state.compositionRisk {
			reasons = append(reasons, "composition risk accounting overflow")
		} else if state.compositionRisk+closureRisk > riskBudget {
			reasons = append(reasons, "composition risk budget exceeded")
		}
		if reasons = uniqueSortedStrings(reasons); len(reasons) != 0 {
			blocked[id] = strings.Join(reasons, "; ")
			continue
		}
		if limitReached {
			// Capacity suppresses an otherwise admissible candidate, but it must not
			// hide independent evidence, eligibility, conflict, resource, or risk
			// blockers on candidates that sort after the selected frontier.
			continue
		}

		if err := addClosure(closure, candidates, &state.plannerState); err != nil {
			return err
		}
		state.compositionRisk += closureRisk
		for _, closureID := range closure {
			// A candidate may first be rejected as a standalone root and later be
			// admitted legitimately through another root's dependency closure.
			// Selected, blocked, and suppressed result sets must remain disjoint.
			delete(blocked, closureID)
			for _, feature := range evidenceByID[closureID].FeatureKeys {
				state.features[feature] = true
			}
			for _, domain := range evidenceByID[closureID].DomainKeys {
				state.domains[domain] = true
			}
		}
	}
	return nil
}

func adaptiveStateSeededFromRecommendation(recommendation *adaptiveRecommendation, evidence map[string]AdaptiveEvidence) adaptiveState {
	state := adaptiveState{
		plannerState: plannerState{
			selected: make(map[string]bool, len(recommendation.selected)),
			totals:   recommendation.totals,
			full:     recommendation.full,
			light:    recommendation.light,
		},
		compositionRisk: recommendation.compositionRisk,
		features:        make(map[string]bool),
		domains:         make(map[string]bool),
	}
	for id, selected := range recommendation.selected {
		if !selected {
			continue
		}
		state.selected[id] = true
		for _, feature := range evidence[id].FeatureKeys {
			state.features[feature] = true
		}
		for _, domain := range evidence[id].DomainKeys {
			state.domains[domain] = true
		}
	}
	return state
}

func adaptiveSelectedIDsInOrder(ids []string, selected map[string]bool) []string {
	result := make([]string, 0, len(selected))
	for _, id := range ids {
		if selected[id] {
			result = append(result, id)
		}
	}
	return result
}

func snapshotAdaptiveRecommendation(state adaptiveState) *adaptiveRecommendation {
	selected := make(map[string]bool, len(state.selected))
	for id, value := range state.selected {
		if value {
			selected[id] = true
		}
	}
	return &adaptiveRecommendation{
		selected:        selected,
		totals:          state.totals,
		full:            state.full,
		light:           state.light,
		compositionRisk: state.compositionRisk,
	}
}

func initialFrameworkStatus(count int) (string, bool) {
	switch {
	case count < InitialFrameworkTargetMinimum:
		return FrameworkStatusCompleteBelowTargetNoPadding, true
	case count <= InitialFrameworkTargetMaximum:
		return FrameworkStatusCompleteInTarget, true
	default:
		return FrameworkStatusAboveTargetReviewRequired, false
	}
}

func adaptiveSelectedMods(selected map[string]bool, candidates map[string]Candidate) []SelectedMod {
	ids := make([]string, 0, len(selected))
	for id, value := range selected {
		if value {
			ids = append(ids, id)
		}
	}
	sort.Strings(ids)
	mods := make([]SelectedMod, 0, len(ids))
	for _, id := range ids {
		candidate := candidates[id]
		mods = append(mods, SelectedMod{ID: id, Name: candidate.Name, PluginClass: candidate.PluginClass})
	}
	return mods
}

func adaptiveBlockedMods(blocked map[string]string) []BlockedMod {
	ids := make([]string, 0, len(blocked))
	for id := range blocked {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	mods := make([]BlockedMod, 0, len(ids))
	for _, id := range ids {
		mods = append(mods, BlockedMod{ID: id, Reason: blocked[id]})
	}
	return mods
}

func adaptiveSuppressedMods(ids []string, selected map[string]bool, blocked map[string]string, limitReached bool) []SuppressedMod {
	suppressed := make([]SuppressedMod, 0)
	for _, id := range ids {
		if selected[id] || blocked[id] != "" {
			continue
		}
		reason := "candidate was outside the deterministic admissible frontier"
		if limitReached {
			reason = "resolved single-plan evaluation limit reached"
		}
		suppressed = append(suppressed, SuppressedMod{ID: id, Reason: reason})
	}
	sort.Slice(suppressed, func(i, j int) bool { return suppressed[i].ID < suppressed[j].ID })
	return suppressed
}
