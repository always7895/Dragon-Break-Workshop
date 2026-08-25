package modlistplanner

import (
	"fmt"
	"math"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/hardwareprofile"
)

const (
	maxAdaptiveRecommendationAttempts            = 4096
	maxAdaptiveRecommendationExclusionReferences = 262_144
	maxAdaptiveRecommendationExclusionBytes      = 16 * 1024 * 1024
)

type adaptiveRecommendationOption struct {
	id           string
	closure      []string
	contribution int
	risk         int
	score        int64
}

func buildInitialFrameworkRecommendation(profile hardwareprofile.Profile, candidates map[string]Candidate, evidence map[string]AdaptiveEvidence, request AdaptiveRequest, ids []string, target, riskBudget int) (*adaptiveRecommendation, error) {
	queue := [][]string{nil}
	seen := map[string]bool{"": true}
	attempts := 0
	evaluations := 0
	exclusionReferences := 0
	exclusionBytes := 0
	repairResourceLimitReached := false
	lastMissingFeatures := append([]string(nil), request.RequiredFeatureKeys...)
	lastMissingDomains := append([]string(nil), request.RequiredDomainKeys...)

	for len(queue) != 0 && attempts < maxAdaptiveRecommendationAttempts {
		excludedIDs := queue[0]
		queue[0] = nil
		queue = queue[1:]
		attempts++

		result, roots, attemptEvaluations, missingFeatures, missingDomains, err := buildInitialFrameworkRecommendationAttempt(
			profile,
			candidates,
			evidence,
			request,
			ids,
			target,
			riskBudget,
			excludedIDs,
			maxAdaptiveRecommendationEvaluations-evaluations,
		)
		evaluations += attemptEvaluations
		lastMissingFeatures = missingFeatures
		lastMissingDomains = missingDomains
		if err != nil {
			return nil, err
		}
		if result != nil {
			result.evaluations = evaluations
			result.repairAttempts = attempts
			result.repairExclusionReferences = exclusionReferences
			result.repairExclusionBytes = exclusionBytes
			result.repairResourceBudgetReached = repairResourceLimitReached
			return result, nil
		}
		if evaluations >= maxAdaptiveRecommendationEvaluations {
			return nil, fmt.Errorf("%w: recommendation search exceeded %d deterministic option evaluations", ErrPlanInfeasible, maxAdaptiveRecommendationEvaluations)
		}

		for _, id := range roots {
			if containsSortedString(excludedIDs, id) {
				continue
			}
			next := append([]string(nil), excludedIDs...)
			next = append(next, id)
			sort.Strings(next)
			key := strings.Join(next, "\x00")
			if seen[key] {
				continue
			}
			if len(next) > maxAdaptiveRecommendationExclusionReferences-exclusionReferences ||
				len(key) > maxAdaptiveRecommendationExclusionBytes-exclusionBytes {
				repairResourceLimitReached = true
				continue
			}
			seen[key] = true
			exclusionReferences += len(next)
			exclusionBytes += len(key)
			queue = append(queue, next)
			if len(seen) >= maxAdaptiveRecommendationAttempts {
				break
			}
		}
	}

	return nil, fmt.Errorf(
		"%w: bounded goal-focused recommendation could not cover features [%s] and domains [%s] after %d deterministic repair attempts (%d exclusion references, %d exclusion-key bytes, resource budget reached=%t)",
		ErrPlanInfeasible,
		joinMissingGoals(lastMissingFeatures),
		joinMissingGoals(lastMissingDomains),
		attempts,
		exclusionReferences,
		exclusionBytes,
		repairResourceLimitReached,
	)
}

func buildInitialFrameworkRecommendationAttempt(
	profile hardwareprofile.Profile,
	candidates map[string]Candidate,
	evidence map[string]AdaptiveEvidence,
	request AdaptiveRequest,
	ids []string,
	target int,
	riskBudget int,
	excludedIDs []string,
	evaluationBudget int,
) (*adaptiveRecommendation, []string, int, []string, []string, error) {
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
	excluded := make(map[string]bool, len(excludedIDs))
	for _, id := range excludedIDs {
		excluded[id] = true
	}

	evaluations := 0
	roots := make([]string, 0)
	for len(state.selected) < target {
		var best *adaptiveRecommendationOption
		for _, id := range ids {
			if evaluations >= evaluationBudget {
				return nil, roots, evaluations, nil, nil, fmt.Errorf("%w: recommendation search exceeded %d deterministic option evaluations", ErrPlanInfeasible, maxAdaptiveRecommendationEvaluations)
			}
			evaluations++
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
			return nil, roots, evaluations, nil, nil, err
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
			return snapshotAdaptiveRecommendation(state), roots, evaluations, nil, nil, nil
		}
	}

	return nil,
		roots,
		evaluations,
		missingRequiredFeatures(request.RequiredFeatureKeys, state.features),
		missingRequiredDomains(request.RequiredDomainKeys, state.domains),
		nil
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

func containsSortedString(values []string, target string) bool {
	index := sort.SearchStrings(values, target)
	return index < len(values) && values[index] == target
}

func joinMissingGoals(values []string) string {
	if len(values) == 0 {
		return "none"
	}
	return strings.Join(values, ",")
}
