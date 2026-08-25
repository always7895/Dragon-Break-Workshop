package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/modlistplanner"
)

func PlanExpansionDelta(ontology FeatureOntology, foundation FoundationReference, baseline BaselineSetGraph, catalog modlistplanner.Catalog, adaptive []modlistplanner.AdaptiveEvidence, resources []ResourceEvidence, replacements ReplacementSetGraph, request ExpansionRequest) (ExpansionPlan, error) {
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

	selected := make(map[string]bool, len(baseline.Nodes))
	features := make(map[string]bool)
	domains := make(map[string]bool)
	retained := make([]string, 0, len(baseline.Nodes))
	for _, node := range baseline.Nodes {
		selected[node.CandidateID] = true
		retained = append(retained, node.CandidateID)
		evidence := adaptiveByID[node.CandidateID]
		for _, feature := range evidence.FeatureKeys {
			features[feature] = true
		}
		for _, domain := range evidence.DomainKeys {
			domains[domain] = true
		}
	}

	if goalsCovered(request.RequiredFeatureKeys, features) && goalsCovered(request.RequiredDomainKeys, domains) {
		return ExpansionPlan{}, fmt.Errorf("%w: request adds no unmet feature or domain goal beyond the frozen baseline", ErrExpansionInfeasible)
	}

	sceneBudget := request.SceneResidencyBudgetBytes
	if sceneBudget == 0 {
		sceneBudget = baseline.SceneResidencyBytes
	}
	shaderBudget := request.ShaderCacheBudgetBytes
	if shaderBudget == 0 {
		shaderBudget = baseline.ShaderCacheBytes
	}
	visualBudget := request.VisualProfileVRAMBudgetBytes
	if visualBudget == 0 {
		visualBudget = baseline.VisualProfileVRAMBytes
	}
	totals := resourceTotals{
		SceneResidencyBytes:    baseline.SceneResidencyBytes,
		ShaderCacheBytes:       baseline.ShaderCacheBytes,
		VisualProfileVRAMBytes: baseline.VisualProfileVRAMBytes,
	}
	full := baseline.FullPluginCount
	light := baseline.LightPluginCount
	added := make(map[string]ExpansionAdd)
	blocked := make(map[string]string)
	suppressed := make(map[string]string)

	ids := sortedMapKeys(candidates)
	sort.SliceStable(ids, func(i, j int) bool {
		a := candidates[ids[i]]
		b := candidates[ids[j]]
		if a.QualityScore != b.QualityScore {
			return a.QualityScore > b.QualityScore
		}
		ae := adaptiveByID[a.ID]
		be := adaptiveByID[b.ID]
		if ae.MaintenanceScore != be.MaintenanceScore {
			return ae.MaintenanceScore > be.MaintenanceScore
		}
		return a.ID < b.ID
	})

	for _, id := range ids {
		if selected[id] {
			continue
		}
		closure, closureErr := expansionDependencyClosure(id, candidates, selected)
		if closureErr != nil {
			blocked[id] = closureErr.Error()
			continue
		}
		if !closureContributesUnmetGoals(closure, adaptiveByID, request.RequiredFeatureKeys, request.RequiredDomainKeys, features, domains) {
			suppressed[id] = "candidate closure does not contribute an unmet reviewed expansion goal"
			continue
		}
		reasons := closureBlockReasons(closure, candidates, adaptiveByID, resourcesByID, replacementTargets(replacements), selected, request, full, light, totals, sceneBudget, shaderBudget, visualBudget)
		if len(reasons) != 0 {
			blocked[id] = strings.Join(reasons, "; ")
			continue
		}
		for _, closureID := range closure {
			if selected[closureID] {
				continue
			}
			candidate := candidates[closureID]
			evidence := adaptiveByID[closureID]
			resource := resourcesByID[closureID]
			selected[closureID] = true
			added[closureID] = ExpansionAdd{
				CandidateID:             closureID,
				CandidateIdentitySHA256: candidateIdentity(candidate, evidence, resource),
				PluginClass:             candidate.PluginClass,
			}
			switch candidate.PluginClass {
			case modlistplanner.PluginFull:
				full++
			case modlistplanner.PluginLight:
				light++
			}
			if err := addResourceTotals(&totals, resource); err != nil {
				return ExpansionPlan{}, err
			}
			for _, feature := range evidence.FeatureKeys {
				features[feature] = true
			}
			for _, domain := range evidence.DomainKeys {
				domains[domain] = true
			}
		}
	}

	for _, id := range ids {
		if selected[id] {
			continue
		}
		if _, ok := blocked[id]; ok {
			continue
		}
		if _, ok := suppressed[id]; !ok {
			suppressed[id] = "candidate was not selected by the bounded goal-focused expansion pass"
		}
	}

	plan := buildExpansionPlan(baseline, replacements, request, candidates, adaptiveByID, resourcesByID, retained, added, blocked, suppressed, selected, features, domains, full, light, totals)
	if !plan.RequiredFeatureCoverageComplete || !plan.RequiredDomainCoverageComplete {
		return plan, fmt.Errorf("%w: required cumulative feature/domain coverage remains incomplete", ErrExpansionInfeasible)
	}
	return plan, nil
}

func normalizeExpansionRequest(request ExpansionRequest, ontology FeatureOntology, foundation FoundationReference, baseline BaselineSetGraph, replacements ReplacementSetGraph) (ExpansionRequest, error) {
	if request.SchemaVersion != ExpansionRequestSchemaVersion {
		return ExpansionRequest{}, fmt.Errorf("unexpected expansion request schema %q", request.SchemaVersion)
	}
	if request.FeatureOntologySHA256 != ontology.OntologySHA256 || request.FoundationReferenceSHA256 != foundation.FoundationSHA256 {
		return ExpansionRequest{}, fmt.Errorf("expansion request is not bound to the exact ontology/foundation identities")
	}
	if request.BaselineSetGraphSHA256 != baseline.GraphSHA256 || request.ReplacementSetGraphSHA256 != replacements.GraphSHA256 {
		return ExpansionRequest{}, fmt.Errorf("expansion request is not bound to the exact baseline/replacement graph identities")
	}
	if request.ExpansionGeneration != baseline.Generation+1 {
		return ExpansionRequest{}, fmt.Errorf("expansion_generation must equal baseline generation + 1")
	}
	if request.RequestedEnabledModCeiling <= len(baseline.Nodes) || request.RequestedEnabledModCeiling > ValidatedSinglePlanEnvelope {
		return ExpansionRequest{}, fmt.Errorf("requested_enabled_mod_ceiling must be greater than baseline count and <= %d", ValidatedSinglePlanEnvelope)
	}
	if request.FullPluginBudget < baseline.FullPluginCount || request.FullPluginBudget > maxFullPluginBudget {
		return ExpansionRequest{}, fmt.Errorf("full_plugin_budget must preserve baseline count and be <= %d", maxFullPluginBudget)
	}
	if request.LightPluginBudget < baseline.LightPluginCount || request.LightPluginBudget > maxLightPluginBudget {
		return ExpansionRequest{}, fmt.Errorf("light_plugin_budget must preserve baseline count and be <= %d", maxLightPluginBudget)
	}
	if request.SceneResidencyBudgetBytes != 0 && request.SceneResidencyBudgetBytes < baseline.SceneResidencyBytes {
		return ExpansionRequest{}, fmt.Errorf("scene residency budget cannot regress below baseline")
	}
	if request.ShaderCacheBudgetBytes != 0 && request.ShaderCacheBudgetBytes < baseline.ShaderCacheBytes {
		return ExpansionRequest{}, fmt.Errorf("shader cache budget cannot regress below baseline")
	}
	if request.VisualProfileVRAMBudgetBytes != 0 && request.VisualProfileVRAMBudgetBytes < baseline.VisualProfileVRAMBytes {
		return ExpansionRequest{}, fmt.Errorf("visual profile VRAM budget cannot regress below baseline")
	}
	features, err := normalizeFeatureKeys(request.RequiredFeatureKeys, maxRequiredFeatureGoals, "required_feature_keys", "request")
	if err != nil {
		return ExpansionRequest{}, err
	}
	domains, err := normalizeFeatureKeys(request.RequiredDomainKeys, maxRequiredDomainGoals, "required_domain_keys", "request")
	if err != nil {
		return ExpansionRequest{}, err
	}
	if !containsAll(features, baseline.RequiredFeatureKeys) || !containsAll(domains, baseline.RequiredDomainKeys) {
		return ExpansionRequest{}, fmt.Errorf("expansion request may not regress baseline feature/domain goals")
	}
	request.RequiredFeatureKeys = features
	request.RequiredDomainKeys = domains
	if err := validateExpansionOntologyGoals(ontology, request); err != nil {
		return ExpansionRequest{}, err
	}
	return request, nil
}

func expansionDependencyClosure(root string, candidates map[string]modlistplanner.Candidate, selected map[string]bool) ([]string, error) {
	visiting := make(map[string]bool)
	visited := make(map[string]bool)
	closure := make([]string, 0)
	var walk func(string) error
	walk = func(id string) error {
		if selected[id] || visited[id] {
			return nil
		}
		if visiting[id] {
			return fmt.Errorf("dependency cycle detected at %q", id)
		}
		candidate, ok := candidates[id]
		if !ok {
			return fmt.Errorf("unknown dependency candidate %q", id)
		}
		visiting[id] = true
		for _, dependency := range candidate.Dependencies {
			if err := walk(dependency); err != nil {
				return err
			}
		}
		visiting[id] = false
		visited[id] = true
		closure = append(closure, id)
		return nil
	}
	if err := walk(root); err != nil {
		return nil, err
	}
	sort.Strings(closure)
	return closure, nil
}

func closureContributesUnmetGoals(closure []string, adaptive map[string]modlistplanner.AdaptiveEvidence, requiredFeatures, requiredDomains []string, features, domains map[string]bool) bool {
	requiredFeatureSet := make(map[string]bool, len(requiredFeatures))
	for _, value := range requiredFeatures {
		if !features[value] {
			requiredFeatureSet[value] = true
		}
	}
	requiredDomainSet := make(map[string]bool, len(requiredDomains))
	for _, value := range requiredDomains {
		if !domains[value] {
			requiredDomainSet[value] = true
		}
	}
	for _, id := range closure {
		item := adaptive[id]
		for _, feature := range item.FeatureKeys {
			if requiredFeatureSet[feature] {
				return true
			}
		}
		for _, domain := range item.DomainKeys {
			if requiredDomainSet[domain] {
				return true
			}
		}
	}
	return false
}

func closureBlockReasons(closure []string, candidates map[string]modlistplanner.Candidate, adaptive map[string]modlistplanner.AdaptiveEvidence, resources map[string]ResourceEvidence, replacementTargets map[string]bool, selected map[string]bool, request ExpansionRequest, full, light int, totals resourceTotals, sceneBudget, shaderBudget, visualBudget uint64) []string {
	reasons := make([]string, 0)
	closureSet := make(map[string]bool, len(closure))
	for _, id := range closure {
		closureSet[id] = true
	}
	prospectiveFull := full
	prospectiveLight := light
	prospectiveTotals := totals
	for _, id := range closure {
		candidate := candidates[id]
		evidence := adaptive[id]
		if replacementTargets[id] {
			reasons = append(reasons, fmt.Sprintf("candidate %q is a reviewed replacement target and cannot be executed as an expansion addition", id))
		}
		for _, reason := range candidateAdmissibilityReasons(candidate, evidence) {
			reasons = append(reasons, fmt.Sprintf("candidate %q %s", id, reason))
		}
		for _, conflict := range candidate.Conflicts {
			if selected[conflict] || closureSet[conflict] {
				reasons = append(reasons, fmt.Sprintf("candidate %q conflicts with %q", id, conflict))
			}
		}
		for selectedID := range selected {
			if containsSorted(candidates[selectedID].Conflicts, id) {
				reasons = append(reasons, fmt.Sprintf("selected baseline/expansion candidate %q conflicts with %q", selectedID, id))
			}
		}
		switch candidate.PluginClass {
		case modlistplanner.PluginFull:
			prospectiveFull++
		case modlistplanner.PluginLight:
			prospectiveLight++
		}
		if err := addResourceTotals(&prospectiveTotals, resources[id]); err != nil {
			reasons = append(reasons, fmt.Sprintf("candidate %q resource totals overflow", id))
		}
	}
	if len(selected)+len(closure) > request.RequestedEnabledModCeiling {
		reasons = append(reasons, "dependency closure would exceed requested enabled-MOD ceiling")
	}
	if prospectiveFull > request.FullPluginBudget {
		reasons = append(reasons, "full-plugin budget would be exceeded")
	}
	if prospectiveLight > request.LightPluginBudget {
		reasons = append(reasons, "light-plugin budget would be exceeded")
	}
	if prospectiveTotals.SceneResidencyBytes > sceneBudget {
		reasons = append(reasons, "scene-residency budget would be exceeded")
	}
	if prospectiveTotals.ShaderCacheBytes > shaderBudget {
		reasons = append(reasons, "shader-cache budget would be exceeded")
	}
	if prospectiveTotals.VisualProfileVRAMBytes > visualBudget {
		reasons = append(reasons, "visual-profile VRAM budget would be exceeded")
	}
	sort.Strings(reasons)
	return uniqueStrings(reasons)
}

func replacementTargets(graph ReplacementSetGraph) map[string]bool {
	result := make(map[string]bool, len(graph.Edges))
	for _, edge := range graph.Edges {
		result[edge.ReplacementCandidateID] = true
	}
	return result
}

func containsSorted(values []string, wanted string) bool {
	index := sort.SearchStrings(values, wanted)
	return index < len(values) && values[index] == wanted
}

func buildExpansionPlan(baseline BaselineSetGraph, replacements ReplacementSetGraph, request ExpansionRequest, candidates map[string]modlistplanner.Candidate, adaptive map[string]modlistplanner.AdaptiveEvidence, resources map[string]ResourceEvidence, retained []string, added map[string]ExpansionAdd, blocked, suppressed map[string]string, selected, features, domains map[string]bool, full, light int, totals resourceTotals) ExpansionPlan {
	addedIDs := sortedMapKeys(added)
	addedList := make([]ExpansionAdd, 0, len(addedIDs))
	for _, id := range addedIDs {
		addedList = append(addedList, added[id])
	}
	blockedList := mapReasons(blocked)
	suppressedList := mapReasons(suppressed)
	plan := ExpansionPlan{
		SchemaVersion:                   ExpansionPlanSchemaVersion,
		FeatureOntologySHA256:           request.FeatureOntologySHA256,
		FoundationReferenceSHA256:       request.FoundationReferenceSHA256,
		BaselineSetGraphSHA256:          baseline.GraphSHA256,
		ReplacementSetGraphSHA256:       replacements.GraphSHA256,
		ExpansionGeneration:             request.ExpansionGeneration,
		RetainedBaselineCandidateIDs:    append([]string(nil), retained...),
		Added:                           addedList,
		Blocked:                         blockedList,
		Suppressed:                      suppressedList,
		EnabledModCount:                 len(selected),
		FullPluginCount:                 full,
		LightPluginCount:                light,
		SceneResidencyBytes:             totals.SceneResidencyBytes,
		ShaderCacheBytes:                totals.ShaderCacheBytes,
		VisualProfileVRAMBytes:          totals.VisualProfileVRAMBytes,
		RequiredFeatureCoverageComplete: goalsCovered(request.RequiredFeatureKeys, features),
		RequiredDomainCoverageComplete:  goalsCovered(request.RequiredDomainKeys, domains),
		BaselineRetainedExactly:         true,
		CompleteCandidateAccounting:     len(retained)+len(added)+len(blocked)+len(suppressed) == len(candidates),
		ProposalOnly:                    true,
	}
	plan.SemanticInputSHA256 = expansionSemanticInputIdentity(baseline, replacements, request, candidates, adaptive, resources)
	plan.PlanSHA256 = expansionPlanIdentity(plan)
	return plan
}

func expansionSemanticInputIdentity(baseline BaselineSetGraph, replacements ReplacementSetGraph, request ExpansionRequest, candidates map[string]modlistplanner.Candidate, adaptive map[string]modlistplanner.AdaptiveEvidence, resources map[string]ResourceEvidence) string {
	type candidateBinding struct {
		ID       string `json:"id"`
		Identity string `json:"identity"`
	}
	bindings := make([]candidateBinding, 0, len(candidates))
	for _, id := range sortedMapKeys(candidates) {
		bindings = append(bindings, candidateBinding{ID: id, Identity: candidateIdentity(candidates[id], adaptive[id], resources[id])})
	}
	payload := struct {
		FeatureOntologySHA string             `json:"feature_ontology_sha256"`
		FoundationSHA      string             `json:"foundation_reference_sha256"`
		BaselineSHA        string             `json:"baseline_set_graph_sha256"`
		ReplacementSHA     string             `json:"replacement_set_graph_sha256"`
		Request            ExpansionRequest   `json:"request"`
		Candidates         []candidateBinding `json:"candidate_bindings"`
	}{FeatureOntologySHA: request.FeatureOntologySHA256, FoundationSHA: request.FoundationReferenceSHA256, BaselineSHA: baseline.GraphSHA256, ReplacementSHA: replacements.GraphSHA256, Request: request, Candidates: bindings}
	raw, _ := json.Marshal(payload)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func expansionPlanIdentity(plan ExpansionPlan) string {
	plan.PlanSHA256 = ""
	raw, _ := json.Marshal(plan)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func mapReasons(values map[string]string) []BlockedCandidate {
	ids := sortedMapKeys(values)
	result := make([]BlockedCandidate, 0, len(ids))
	for _, id := range ids {
		result = append(result, BlockedCandidate{CandidateID: id, Reason: values[id]})
	}
	return result
}

func goalsCovered(required []string, covered map[string]bool) bool {
	for _, value := range required {
		if !covered[value] {
			return false
		}
	}
	return true
}

func containsAll(haystack, needles []string) bool {
	values := make(map[string]bool, len(haystack))
	for _, value := range haystack {
		values[value] = true
	}
	for _, value := range needles {
		if !values[value] {
			return false
		}
	}
	return true
}

func uniqueStrings(values []string) []string {
	if len(values) == 0 {
		return nil
	}
	result := values[:0]
	for i, value := range values {
		if i == 0 || value != values[i-1] {
			result = append(result, value)
		}
	}
	return result
}
