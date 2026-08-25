package modlistplanner

import (
	"fmt"
	"math"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/hardwareprofile"
)

const maxAdaptiveRecommendationAttempts = 4096

type adaptiveRecommendationOption struct {
	id           string
	closure      []string
	contribution int
	risk         int
	score        int64
}

func buildInitialFrameworkRecommendation(profile hardwareprofile.Profile, candidates map[string]Candidate, evidence map[string]AdaptiveEvidence, request AdaptiveRequest, ids []string, target, riskBudget int) (*adaptiveRecommendation, error) {
	requiredFeatureSet := make(map[string]bool, len(request.RequiredFeatureKeys))
	for _, feature := range request.RequiredFeatureKeys {
		requiredFeatureSet[feature] = true
	}
	requiredDomainSet := make(map[string]bool, len(request.RequiredDomainKeys))
	for _, domain := range request.RequiredDomainKeys {
		requiredDomainSet[domain] = true
	}

	evaluations := 0
	attempts := 0
	queue := [][]string{nil}
	seen := map[string]bool{"": true}
	bestCoverage := -1
	bestFailedState := newAdaptiveRecommendationState(len(candidates))

	for len(queue) != 0 && attempts < maxAdaptiveRecommendationAttempts {
		excludedIDs := queue[0]
		queue = queue[1:]
		state, roots, complete, err := runInitialFrameworkRecommendationAttempt(
			profile,
			candidates,
			evidence,
			request,
			ids,
			target,
			riskBudget,
			requiredFeatureSet,
			requiredDomainSet,
			adaptiveRecommendationExcludedSet(excludedIDs),
			&evaluations,
		)
		if err != nil {
			return nil, err
		}
		attempts++

		coverage := countCoveredFeatures(request.RequiredFeatureKeys, state.features) + countCoveredDomains(request.RequiredDomainKeys, state.domains)
		if coverage > bestCoverage {
			bestCoverage = coverage
			bestFailedState = state
		}
		if complete {
			result := snapshotAdaptiveRecommendation(state)
			result.evaluations = evaluations
			return result, nil
		}

		for _, root := range roots {
			if len(seen) >= maxAdaptiveRecommendationAttempts {
				break
			}
			next := adaptiveRecommendationExclusionsWith(excludedIDs, root)
			key := strings.Join(next, "\x00")
			if seen[key] {
				continue
			}
			seen[key] = true
			queue = append(queue, next)
		}
	}

	return nil, fmt.Errorf(
		"%w: bounded goal-focused recommendation could not cover features [%s] and domains [%s] after %d deterministic attempts",
		ErrPlanInfeasible,
		joinMissingGoals(missingRequiredFeatures(request.RequiredFeatureKeys, bestFailedState.features)),
		joinMissingGoals(missingRequiredDomains(request.RequiredDomainKeys, bestFailedState.domains)),
		attempts,
	)
}

func runInitialFrameworkRecommendationAttempt(
	profile hardwareprofile.Profile,
	candidates map[string]Candidate,
	evidence map[string]AdaptiveEvidence,
	request AdaptiveRequest,
	ids []string,
	target int,
	riskBudget int,
	requiredFeatureSet map[string]bool,
	requiredDomainSet map[string]bool,
	excluded map[string]bool,
	evaluations *int,
) (adaptiveState, []string, bool, error) {
	state := newAdaptiveRecommendationState(len(candidates))
	roots := make([]string, 0)

	for len(state.selected) < target {
		var best *adaptiveRecommendationOption
		for _, id := range ids {
			*evaluations = *evaluations + 1
			if *evaluations > maxAdaptiveRecommendationEvaluations {
				return state, roots, false, fmt.Errorf("%w: recommendation search exceeded %d deterministic option evaluations", ErrPlanInfeasible, maxAdaptiveRecommendationEvaluations)
			}
			if excluded[id] || state.selected[id] || (evidence[id].RequiredInfrastructure && len(evidence[id].FeatureKeys) == 0) {
				continue
			}
			closure, reason := dependencyClosure(id, candidates, state.selected)
			if reason != "" || len(state.selected)+len(closure) > target {
				continue
			}
			contribution := adaptiveClosureUnmetGoalContribution(closure, evidence, state.features, state.domains, requiredFeatureSet, requiredDomainSet)
			if contribution == 0 {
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
			return state, roots, false, err
		}
		roots = append(roots, best.id)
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
			return state, roots, true, nil
		}
	}

	return state, roots, false, nil
}

func newAdaptiveRecommendationState(candidateCount int) adaptiveState {
	return adaptiveState{
		plannerState: plannerState{selected: make(map[string]bool, candidateCount)},
		features:     make(map[string]bool),
		domains:      make(map[string]bool),
	}
}

func adaptiveRecommendationExcludedSet(ids []string) map[string]bool {
	excluded := make(map[string]bool, len(ids))
	for _, id := range ids {
		excluded[id] = true
	}
	return excluded
}

func adaptiveRecommendationExclusionsWith(ids []string, id string) []string {
	index := sort.SearchStrings(ids, id)
	if index < len(ids) && ids[index] == id {
		return ids
	}
	result := make([]string, len(ids)+1)
	copy(result, ids[:index])
	result[index] = id
	copy(result[index+1:], ids[index:])
	return result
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
