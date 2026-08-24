package modlistplanner

import (
	"fmt"
	"math"

	"skyrimmodops/supervisor/internal/hardwareprofile"
)

type adaptiveRecommendationOption struct {
	id           string
	closure      []string
	contribution int
	risk         int
	score        int64
}

func buildInitialFrameworkRecommendation(profile hardwareprofile.Profile, candidates map[string]Candidate, evidence map[string]AdaptiveEvidence, request AdaptiveRequest, ids []string, target, riskBudget int) (*adaptiveRecommendation, error) {
	state := adaptiveState{
		plannerState: plannerState{selected: make(map[string]bool, len(candidates))},
		features:     make(map[string]bool),
		domains:      make(map[string]bool),
	}
	requiredFeatureSet := make(map[string]bool, len(request.RequiredFeatureKeys))
	for _, feature := range request.RequiredFeatureKeys {
		requiredFeatureSet[feature] = true
	}
	requiredDomainSet := make(map[string]bool, len(request.RequiredDomainKeys))
	for _, domain := range request.RequiredDomainKeys {
		requiredDomainSet[domain] = true
	}

	evaluations := 0
	for len(state.selected) < target {
		var best *adaptiveRecommendationOption
		for _, id := range ids {
			evaluations++
			if evaluations > maxAdaptiveRecommendationEvaluations {
				return nil, fmt.Errorf("%w: recommendation search exceeded %d deterministic option evaluations", ErrPlanInfeasible, maxAdaptiveRecommendationEvaluations)
			}
			if state.selected[id] || !candidateContributesToUnmetRequiredGoal(id, evidence, state.features, state.domains, requiredFeatureSet, requiredDomainSet) {
				continue
			}
			closure, reason := dependencyClosure(id, candidates, state.selected)
			if reason != "" || len(state.selected)+len(closure) > target {
				continue
			}
			if len(adaptiveClosureEvidenceReasons(closure, evidence)) != 0 {
				continue
			}
			if closureEligibilityReason(closure, candidates) != "" || len(adaptiveConflictReasons(closure, candidates, state.selected)) != 0 {
				continue
			}
			resourceRequest := Request{FullPluginBudget: request.FullPluginBudget, LightPluginBudget: request.LightPluginBudget}
			if resourceReason(closure, candidates, profile.Envelope, resourceRequest, state.plannerState) != "" {
				continue
			}
			closureRisk, ok := adaptiveClosureRisk(closure, evidence)
			if !ok || closureRisk > math.MaxInt-state.compositionRisk || state.compositionRisk+closureRisk > riskBudget {
				continue
			}
			contribution := adaptiveClosureUnmetGoalContribution(closure, evidence, state.features, state.domains, requiredFeatureSet, requiredDomainSet)
			if contribution == 0 {
				continue
			}
			option := &adaptiveRecommendationOption{
				id:           id,
				closure:      closure,
				contribution: contribution,
				risk:         closureRisk,
				score:        adaptiveCandidateScore(profile.Envelope, candidates[id], evidence[id]),
			}
			if betterAdaptiveRecommendationOption(option, best) {
				best = option
			}
		}
		if best == nil {
			break
		}
		if err := addClosure(best.closure, candidates, &state.plannerState); err != nil {
			return nil, err
		}
		state.compositionRisk += best.risk
		for _, closureID := range best.closure {
			for _, feature := range evidence[closureID].FeatureKeys {
				state.features[feature] = true
			}
			for _, domain := range evidence[closureID].DomainKeys {
				state.domains[domain] = true
			}
		}
		if requiredFeaturesCovered(request.RequiredFeatureKeys, state.features) && requiredDomainsCovered(request.RequiredDomainKeys, state.domains) {
			result := snapshotAdaptiveRecommendation(state)
			result.evaluations = evaluations
			return result, nil
		}
	}

	return nil, fmt.Errorf("%w: bounded goal-focused recommendation could not cover features [%s] and domains [%s]", ErrPlanInfeasible, joinMissingGoals(missingRequiredFeatures(request.RequiredFeatureKeys, state.features)), joinMissingGoals(missingRequiredDomains(request.RequiredDomainKeys, state.domains)))
}

func betterAdaptiveRecommendationOption(candidate, current *adaptiveRecommendationOption) bool {
	if current == nil {
		return true
	}
	candidateDensity := candidate.contribution * len(current.closure)
	currentDensity := current.contribution * len(candidate.closure)
	if candidateDensity != currentDensity {
		return candidateDensity > currentDensity
	}
	if candidate.contribution != current.contribution {
		return candidate.contribution > current.contribution
	}
	if len(candidate.closure) != len(current.closure) {
		return len(candidate.closure) < len(current.closure)
	}
	if candidate.risk != current.risk {
		return candidate.risk < current.risk
	}
	if candidate.score != current.score {
		return candidate.score > current.score
	}
	return candidate.id < current.id
}

func adaptiveClosureUnmetGoalContribution(closure []string, evidence map[string]AdaptiveEvidence, selectedFeatures, selectedDomains, requiredFeatures, requiredDomains map[string]bool) int {
	features := make(map[string]bool)
	domains := make(map[string]bool)
	for _, id := range closure {
		for _, feature := range evidence[id].FeatureKeys {
			if requiredFeatures[feature] && !selectedFeatures[feature] {
				features[feature] = true
			}
		}
		for _, domain := range evidence[id].DomainKeys {
			if requiredDomains[domain] && !selectedDomains[domain] {
				domains[domain] = true
			}
		}
	}
	return len(features) + len(domains)
}

func joinMissingGoals(values []string) string {
	if len(values) == 0 {
		return "none"
	}
	result := values[0]
	for _, value := range values[1:] {
		result += "," + value
	}
	return result
}
