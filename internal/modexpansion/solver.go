package modexpansion

import (
	"errors"
	"fmt"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/modlistplanner"
)

const (
	ExpansionSolverSchemaVersion = "modops.event142-bounded-expansion-solver-evidence.v1"
	ExpansionSolverAlgorithm     = "deterministic_bounded_goal_repair_v1"

	defaultExpansionSolverEvaluationBudget = 10_000_000
	defaultExpansionSolverRepairBudget     = 1024
	maxExpansionSolverExclusionReferences  = 262_144
	maxExpansionSolverExclusionBytes       = 16 * 1024 * 1024
)

type expansionSolverLimits struct {
	evaluationBudget         int
	repairAttemptBudget      int
	exclusionReferenceBudget int
	exclusionByteBudget      int
}

type expansionSolverStats struct {
	evaluations         int
	repairAttempts      int
	exclusionReferences int
	exclusionBytes      int
	budgetExhausted     bool
	searchCompleted     bool
	feasibleFound       bool
}

type expansionSolverState struct {
	selected map[string]bool
	features map[string]bool
	domains  map[string]bool
	full     int
	light    int
	totals   resourceTotals
	roots    []string
}

type expansionSolverOption struct {
	id               string
	closure          []string
	contribution     int
	qualityScore     int
	maintenanceScore int
	sceneBytes       uint64
	shaderBytes      uint64
	visualBytes      uint64
}

// PlanExpansionDeltaBounded is the stronger Event142 development solver. It
// preserves the validated baseline and admission gates, then performs a
// deterministic bounded goal-focused repair search. A search-budget exhaustion
// never yields an executable or partially accepted delta.
func PlanExpansionDeltaBounded(ontology FeatureOntology, foundation FoundationReference, baseline BaselineSetGraph, catalog modlistplanner.Catalog, adaptive []modlistplanner.AdaptiveEvidence, resources []ResourceEvidence, replacements ReplacementSetGraph, request ExpansionRequest) (ExpansionPlan, error) {
	return planExpansionDeltaBoundedWithLimits(
		ontology,
		foundation,
		baseline,
		catalog,
		adaptive,
		resources,
		replacements,
		request,
		defaultExpansionSolverLimits(),
	)
}

func defaultExpansionSolverLimits() expansionSolverLimits {
	return expansionSolverLimits{
		evaluationBudget:         defaultExpansionSolverEvaluationBudget,
		repairAttemptBudget:      defaultExpansionSolverRepairBudget,
		exclusionReferenceBudget: maxExpansionSolverExclusionReferences,
		exclusionByteBudget:      maxExpansionSolverExclusionBytes,
	}
}

func planExpansionDeltaBoundedWithLimits(ontology FeatureOntology, foundation FoundationReference, baseline BaselineSetGraph, catalog modlistplanner.Catalog, adaptive []modlistplanner.AdaptiveEvidence, resources []ResourceEvidence, replacements ReplacementSetGraph, request ExpansionRequest, limits expansionSolverLimits) (ExpansionPlan, error) {
	if err := validateExpansionSolverLimits(limits); err != nil {
		return ExpansionPlan{}, err
	}

	candidates, adaptiveByID, resourcesByID, err := normalizeInputs(catalog, adaptive, resources, request.EvaluationUnix)
	if err != nil {
		return ExpansionPlan{}, err
	}
	if err := validateFeatureOntology(ontology, candidates, adaptiveByID); err != nil {
		return ExpansionPlan{}, fmt.Errorf("feature ontology: %w", err)
	}
	if err := validateBaselineSetGraph(baseline, candidates, adaptiveByID, resourcesByID); err != nil {
		return ExpansionPlan{}, fmt.Errorf("baseline set graph: %w", err)
	}
	if err := validateFoundationReference(foundation, ontology, baseline, candidates, adaptiveByID); err != nil {
		return ExpansionPlan{}, fmt.Errorf("foundation reference: %w", err)
	}
	if err := validateReplacementSetGraph(replacements, baseline, candidates, request.EvaluationUnix); err != nil {
		return ExpansionPlan{}, fmt.Errorf("replacement set graph: %w", err)
	}
	request, err = normalizeExpansionRequest(request, ontology, foundation, baseline, replacements)
	if err != nil {
		return ExpansionPlan{}, err
	}

	baselineState, retained := expansionBaselineState(baseline, adaptiveByID)
	if goalsCovered(request.RequiredFeatureKeys, baselineState.features) && goalsCovered(request.RequiredDomainKeys, baselineState.domains) {
		return ExpansionPlan{}, fmt.Errorf("%w: request adds no unmet feature or domain goal beyond the frozen baseline", ErrExpansionInfeasible)
	}

	sceneBudget, shaderBudget, visualBudget := resolvedExpansionResourceBudgets(baseline, request)
	state, stats, solveErr := solveExpansionDeltaBounded(
		candidates,
		adaptiveByID,
		resourcesByID,
		replacements,
		request,
		baselineState,
		sceneBudget,
		shaderBudget,
		visualBudget,
		limits,
	)

	if solveErr != nil {
		blocked, suppressed := classifyExpansionCandidates(
			candidates,
			adaptiveByID,
			resourcesByID,
			replacements,
			request,
			baselineState,
			sceneBudget,
			shaderBudget,
			visualBudget,
		)
		plan := buildExpansionPlan(
			baseline,
			replacements,
			request,
			candidates,
			adaptiveByID,
			resourcesByID,
			retained,
			map[string]ExpansionAdd{},
			blocked,
			suppressed,
			baselineState.selected,
			baselineState.features,
			baselineState.domains,
			baselineState.full,
			baselineState.light,
			baselineState.totals,
		)
		attachExpansionSolverEvidence(&plan, limits, stats)
		return plan, solveErr
	}

	added := make(map[string]ExpansionAdd)
	for id := range state.selected {
		if baselineState.selected[id] {
			continue
		}
		candidate := candidates[id]
		added[id] = ExpansionAdd{
			CandidateID:             id,
			CandidateIdentitySHA256: candidateIdentity(candidate, adaptiveByID[id], resourcesByID[id]),
			PluginClass:             candidate.PluginClass,
		}
	}
	blocked, suppressed := classifyExpansionCandidates(
		candidates,
		adaptiveByID,
		resourcesByID,
		replacements,
		request,
		state,
		sceneBudget,
		shaderBudget,
		visualBudget,
	)
	plan := buildExpansionPlan(
		baseline,
		replacements,
		request,
		candidates,
		adaptiveByID,
		resourcesByID,
		retained,
		added,
		blocked,
		suppressed,
		state.selected,
		state.features,
		state.domains,
		state.full,
		state.light,
		state.totals,
	)
	attachExpansionSolverEvidence(&plan, limits, stats)
	if !plan.RequiredFeatureCoverageComplete || !plan.RequiredDomainCoverageComplete {
		return plan, fmt.Errorf("%w: bounded solver returned incomplete reviewed feature/domain coverage", ErrExpansionInfeasible)
	}
	if !plan.CompleteCandidateAccounting || plan.Solver == nil || !plan.Solver.FeasibleSolutionFound || plan.Solver.BudgetExhausted {
		return plan, fmt.Errorf("%w: bounded solver evidence is incomplete", ErrExpansionInfeasible)
	}
	return plan, nil
}

func validateExpansionSolverLimits(limits expansionSolverLimits) error {
	if limits.evaluationBudget <= 0 {
		return errors.New("solver evaluation budget must be positive")
	}
	if limits.repairAttemptBudget <= 0 {
		return errors.New("solver repair-attempt budget must be positive")
	}
	if limits.exclusionReferenceBudget <= 0 {
		return errors.New("solver exclusion-reference budget must be positive")
	}
	if limits.exclusionByteBudget <= 0 {
		return errors.New("solver exclusion-byte budget must be positive")
	}
	return nil
}

func expansionBaselineState(baseline BaselineSetGraph, adaptive map[string]modlistplanner.AdaptiveEvidence) (expansionSolverState, []string) {
	state := expansionSolverState{
		selected: make(map[string]bool, len(baseline.Nodes)),
		features: make(map[string]bool),
		domains:  make(map[string]bool),
		full:     baseline.FullPluginCount,
		light:    baseline.LightPluginCount,
		totals: resourceTotals{
			SceneResidencyBytes:    baseline.SceneResidencyBytes,
			ShaderCacheBytes:       baseline.ShaderCacheBytes,
			VisualProfileVRAMBytes: baseline.VisualProfileVRAMBytes,
		},
	}
	retained := make([]string, 0, len(baseline.Nodes))
	for _, node := range baseline.Nodes {
		state.selected[node.CandidateID] = true
		retained = append(retained, node.CandidateID)
		for _, feature := range adaptive[node.CandidateID].FeatureKeys {
			state.features[feature] = true
		}
		for _, domain := range adaptive[node.CandidateID].DomainKeys {
			state.domains[domain] = true
		}
	}
	return state, retained
}

func resolvedExpansionResourceBudgets(baseline BaselineSetGraph, request ExpansionRequest) (uint64, uint64, uint64) {
	scene := request.SceneResidencyBudgetBytes
	if scene == 0 {
		scene = baseline.SceneResidencyBytes
	}
	shader := request.ShaderCacheBudgetBytes
	if shader == 0 {
		shader = baseline.ShaderCacheBytes
	}
	visual := request.VisualProfileVRAMBudgetBytes
	if visual == 0 {
		visual = baseline.VisualProfileVRAMBytes
	}
	return scene, shader, visual
}

func solveExpansionDeltaBounded(candidates map[string]modlistplanner.Candidate, adaptive map[string]modlistplanner.AdaptiveEvidence, resources map[string]ResourceEvidence, replacements ReplacementSetGraph, request ExpansionRequest, baseline expansionSolverState, sceneBudget, shaderBudget, visualBudget uint64, limits expansionSolverLimits) (expansionSolverState, expansionSolverStats, error) {
	queue := [][]string{nil}
	seen := map[string]bool{"": true}
	stats := expansionSolverStats{}
	ids := sortedMapKeys(candidates)

	for len(queue) != 0 {
		if stats.repairAttempts >= limits.repairAttemptBudget {
			stats.budgetExhausted = true
			return expansionSolverState{}, stats, fmt.Errorf("%w: repair-attempt budget %d reached", ErrExpansionInfeasible, limits.repairAttemptBudget)
		}
		excludedIDs := queue[0]
		queue[0] = nil
		queue = queue[1:]
		stats.repairAttempts++

		state, attemptEvaluations, exhausted, found, err := solveExpansionAttempt(
			ids,
			candidates,
			adaptive,
			resources,
			replacements,
			request,
			baseline,
			sceneBudget,
			shaderBudget,
			visualBudget,
			excludedIDs,
			limits.evaluationBudget-stats.evaluations,
		)
		stats.evaluations += attemptEvaluations
		if err != nil {
			return expansionSolverState{}, stats, err
		}
		if exhausted {
			stats.budgetExhausted = true
			return expansionSolverState{}, stats, fmt.Errorf("%w: deterministic option-evaluation budget %d reached", ErrExpansionInfeasible, limits.evaluationBudget)
		}
		if found {
			stats.searchCompleted = true
			stats.feasibleFound = true
			return state, stats, nil
		}

		for _, id := range state.roots {
			if containsSorted(excludedIDs, id) {
				continue
			}
			next := append([]string(nil), excludedIDs...)
			next = append(next, id)
			sort.Strings(next)
			key := strings.Join(next, "\x00")
			if seen[key] {
				continue
			}
			if len(next) > limits.exclusionReferenceBudget-stats.exclusionReferences || len(key) > limits.exclusionByteBudget-stats.exclusionBytes {
				stats.budgetExhausted = true
				return expansionSolverState{}, stats, fmt.Errorf("%w: deterministic repair exclusion resource budget reached", ErrExpansionInfeasible)
			}
			seen[key] = true
			stats.exclusionReferences += len(next)
			stats.exclusionBytes += len(key)
			queue = append(queue, next)
		}
	}

	stats.searchCompleted = true
	return expansionSolverState{}, stats, fmt.Errorf("%w: bounded deterministic repair search found no admissible reviewed expansion delta", ErrExpansionInfeasible)
}

func solveExpansionAttempt(ids []string, candidates map[string]modlistplanner.Candidate, adaptive map[string]modlistplanner.AdaptiveEvidence, resources map[string]ResourceEvidence, replacements ReplacementSetGraph, request ExpansionRequest, baseline expansionSolverState, sceneBudget, shaderBudget, visualBudget uint64, excludedIDs []string, evaluationBudget int) (expansionSolverState, int, bool, bool, error) {
	state := cloneExpansionSolverState(baseline)
	excluded := make(map[string]bool, len(excludedIDs))
	for _, id := range excludedIDs {
		excluded[id] = true
	}
	if evaluationBudget <= 0 {
		return state, 0, true, false, nil
	}

	evaluations := 0
	for !goalsCovered(request.RequiredFeatureKeys, state.features) || !goalsCovered(request.RequiredDomainKeys, state.domains) {
		var best *expansionSolverOption
		for _, id := range ids {
			if evaluations >= evaluationBudget {
				return state, evaluations, true, false, nil
			}
			evaluations++
			if excluded[id] || state.selected[id] {
				continue
			}
			closure, err := expansionDependencyClosure(id, candidates, state.selected)
			if err != nil || len(closure) == 0 || closureContainsExcluded(closure, excluded) {
				continue
			}
			contribution := expansionClosureGoalContribution(
				closure,
				adaptive,
				request.RequiredFeatureKeys,
				request.RequiredDomainKeys,
				state.features,
				state.domains,
			)
			if contribution == 0 {
				continue
			}
			if len(closureBlockReasons(
				closure,
				candidates,
				adaptive,
				resources,
				replacementTargets(replacements),
				state.selected,
				request,
				state.full,
				state.light,
				state.totals,
				sceneBudget,
				shaderBudget,
				visualBudget,
			)) != 0 {
				continue
			}
			option, err := buildExpansionSolverOption(id, closure, candidates, adaptive, resources, contribution)
			if err != nil {
				return state, evaluations, false, false, err
			}
			if betterExpansionSolverOption(option, best) {
				best = option
			}
		}
		if best == nil {
			return state, evaluations, false, false, nil
		}
		if err := applyExpansionSolverClosure(&state, best.closure, candidates, adaptive, resources); err != nil {
			return state, evaluations, false, false, err
		}
		state.roots = append(state.roots, best.id)
	}
	return state, evaluations, false, true, nil
}

func closureContainsExcluded(closure []string, excluded map[string]bool) bool {
	for _, id := range closure {
		if excluded[id] {
			return true
		}
	}
	return false
}

func buildExpansionSolverOption(id string, closure []string, candidates map[string]modlistplanner.Candidate, adaptive map[string]modlistplanner.AdaptiveEvidence, resources map[string]ResourceEvidence, contribution int) (*expansionSolverOption, error) {
	option := &expansionSolverOption{
		id:               id,
		closure:          append([]string(nil), closure...),
		contribution:     contribution,
		qualityScore:     candidates[id].QualityScore,
		maintenanceScore: adaptive[id].MaintenanceScore,
	}
	for _, closureID := range closure {
		resource := resources[closureID]
		var err error
		option.sceneBytes, err = checkedAddUint64(option.sceneBytes, resource.SceneResidencyBytes)
		if err != nil {
			return nil, fmt.Errorf("candidate %q scene-residency option total overflow: %w", id, err)
		}
		option.shaderBytes, err = checkedAddUint64(option.shaderBytes, resource.ShaderCacheBytes)
		if err != nil {
			return nil, fmt.Errorf("candidate %q shader-cache option total overflow: %w", id, err)
		}
		option.visualBytes, err = checkedAddUint64(option.visualBytes, resource.VisualProfileVRAMBytes)
		if err != nil {
			return nil, fmt.Errorf("candidate %q visual-profile option total overflow: %w", id, err)
		}
	}
	return option, nil
}

func betterExpansionSolverOption(candidate, current *expansionSolverOption) bool {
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
	if candidate.qualityScore != current.qualityScore {
		return candidate.qualityScore > current.qualityScore
	}
	if candidate.maintenanceScore != current.maintenanceScore {
		return candidate.maintenanceScore > current.maintenanceScore
	}
	if candidate.sceneBytes != current.sceneBytes {
		return candidate.sceneBytes < current.sceneBytes
	}
	if candidate.visualBytes != current.visualBytes {
		return candidate.visualBytes < current.visualBytes
	}
	if candidate.shaderBytes != current.shaderBytes {
		return candidate.shaderBytes < current.shaderBytes
	}
	return candidate.id < current.id
}

func expansionClosureGoalContribution(closure []string, adaptive map[string]modlistplanner.AdaptiveEvidence, requiredFeatures, requiredDomains []string, features, domains map[string]bool) int {
	requiredFeatureSet := make(map[string]bool, len(requiredFeatures))
	for _, feature := range requiredFeatures {
		if !features[feature] {
			requiredFeatureSet[feature] = true
		}
	}
	requiredDomainSet := make(map[string]bool, len(requiredDomains))
	for _, domain := range requiredDomains {
		if !domains[domain] {
			requiredDomainSet[domain] = true
		}
	}
	newFeatures := make(map[string]bool)
	newDomains := make(map[string]bool)
	for _, id := range closure {
		for _, feature := range adaptive[id].FeatureKeys {
			if requiredFeatureSet[feature] {
				newFeatures[feature] = true
			}
		}
		for _, domain := range adaptive[id].DomainKeys {
			if requiredDomainSet[domain] {
				newDomains[domain] = true
			}
		}
	}
	return len(newFeatures) + len(newDomains)
}

func applyExpansionSolverClosure(state *expansionSolverState, closure []string, candidates map[string]modlistplanner.Candidate, adaptive map[string]modlistplanner.AdaptiveEvidence, resources map[string]ResourceEvidence) error {
	for _, id := range closure {
		if state.selected[id] {
			continue
		}
		candidate := candidates[id]
		state.selected[id] = true
		switch candidate.PluginClass {
		case modlistplanner.PluginFull:
			state.full++
		case modlistplanner.PluginLight:
			state.light++
		}
		if err := addResourceTotals(&state.totals, resources[id]); err != nil {
			return err
		}
		for _, feature := range adaptive[id].FeatureKeys {
			state.features[feature] = true
		}
		for _, domain := range adaptive[id].DomainKeys {
			state.domains[domain] = true
		}
	}
	return nil
}

func cloneExpansionSolverState(source expansionSolverState) expansionSolverState {
	clone := expansionSolverState{
		selected: make(map[string]bool, len(source.selected)),
		features: make(map[string]bool, len(source.features)),
		domains:  make(map[string]bool, len(source.domains)),
		full:     source.full,
		light:    source.light,
		totals:   source.totals,
		roots:    append([]string(nil), source.roots...),
	}
	for id, value := range source.selected {
		clone.selected[id] = value
	}
	for id, value := range source.features {
		clone.features[id] = value
	}
	for id, value := range source.domains {
		clone.domains[id] = value
	}
	return clone
}

func classifyExpansionCandidates(candidates map[string]modlistplanner.Candidate, adaptive map[string]modlistplanner.AdaptiveEvidence, resources map[string]ResourceEvidence, replacements ReplacementSetGraph, request ExpansionRequest, state expansionSolverState, sceneBudget, shaderBudget, visualBudget uint64) (map[string]string, map[string]string) {
	blocked := make(map[string]string)
	suppressed := make(map[string]string)
	targets := replacementTargets(replacements)
	for _, id := range sortedMapKeys(candidates) {
		if state.selected[id] {
			continue
		}
		closure, err := expansionDependencyClosure(id, candidates, state.selected)
		if err != nil {
			blocked[id] = err.Error()
			continue
		}
		reasons := closureBlockReasons(
			closure,
			candidates,
			adaptive,
			resources,
			targets,
			state.selected,
			request,
			state.full,
			state.light,
			state.totals,
			sceneBudget,
			shaderBudget,
			visualBudget,
		)
		if len(reasons) != 0 {
			blocked[id] = strings.Join(reasons, "; ")
			continue
		}
		if !closureContributesUnmetGoals(closure, adaptive, request.RequiredFeatureKeys, request.RequiredDomainKeys, state.features, state.domains) {
			suppressed[id] = "candidate closure does not contribute an unmet reviewed expansion goal"
			continue
		}
		suppressed[id] = "candidate was not selected by the bounded deterministic repair solver"
	}
	return blocked, suppressed
}

func attachExpansionSolverEvidence(plan *ExpansionPlan, limits expansionSolverLimits, stats expansionSolverStats) {
	plan.Solver = &ExpansionSolverEvidence{
		SchemaVersion:                         ExpansionSolverSchemaVersion,
		Algorithm:                             ExpansionSolverAlgorithm,
		EvaluationBudget:                      limits.evaluationBudget,
		EvaluationsUsed:                       stats.evaluations,
		RepairAttemptBudget:                   limits.repairAttemptBudget,
		RepairAttemptsUsed:                    stats.repairAttempts,
		ExclusionReferenceBudget:              limits.exclusionReferenceBudget,
		ExclusionReferencesUsed:               stats.exclusionReferences,
		ExclusionByteBudget:                   limits.exclusionByteBudget,
		ExclusionBytesUsed:                    stats.exclusionBytes,
		BudgetExhausted:                       stats.budgetExhausted,
		SearchCompleted:                       stats.searchCompleted,
		FeasibleSolutionFound:                 stats.feasibleFound,
		CompleteCandidateAccounting:           plan.CompleteCandidateAccounting,
		GlobalOptimalityProven:                false,
		GlobalOptimalityClaimed:               false,
		RealRuntimeQualificationClaimed:       false,
		SyntheticCapacityQualificationClaimed: false,
	}
	plan.PlanSHA256 = expansionPlanIdentity(*plan)
}

func checkedAddUint64(left, right uint64) (uint64, error) {
	if ^uint64(0)-left < right {
		return 0, errors.New("uint64 overflow")
	}
	return left + right, nil
}
