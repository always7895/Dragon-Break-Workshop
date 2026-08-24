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
	if err := validateAdaptiveRequest(request); err != nil {
		return AdaptiveProposal{}, err
	}
	evidenceByID, err := validateAdaptiveEvidence(candidates, evidence)
	if err != nil {
		return AdaptiveProposal{}, err
	}
	semanticInputSHA := adaptiveSemanticInputIdentity(profile.Envelope, candidates, request, evidenceByID)

	target := request.RequestedCeiling
	riskBudget := request.CompositionRiskBudget
	hardwareBudget := adaptiveHardwareRiskBudget(profile.Envelope)
	if riskBudget == 0 || riskBudget > hardwareBudget {
		riskBudget = hardwareBudget
	}

	state := adaptiveState{
		plannerState: plannerState{selected: make(map[string]bool, len(candidates))},
		features:     make(map[string]bool),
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

	for _, id := range ids {
		if len(state.selected) >= target {
			break
		}
		if request.PreferSmallestCoherentSet && len(state.selected) >= request.MinimumEnabledMods && requiredFeaturesCovered(request.RequiredFeatureKeys, state.features) {
			break
		}
		if state.selected[id] {
			continue
		}
		closure, reason := dependencyClosure(id, candidates, state.selected)
		if reason != "" {
			blocked[id] = reason
			continue
		}
		if !candidateAddsUniqueReviewedCapability(id, evidenceByID, state.features) {
			blocked[id] = "candidate adds no unique reviewed capability"
			continue
		}
		if len(state.selected)+len(closure) > target {
			blocked[id] = "dependency closure would exceed requested capacity ceiling"
			continue
		}
		if reason = adaptiveClosureEvidenceReason(closure, evidenceByID); reason != "" {
			blocked[id] = reason
			continue
		}
		if reason = closureEligibilityReason(closure, candidates); reason != "" {
			blocked[id] = reason
			continue
		}
		if reason = adaptiveConflictReason(closure, candidates, state.selected); reason != "" {
			blocked[id] = reason
			continue
		}
		resourceRequest := Request{FullPluginBudget: request.FullPluginBudget, LightPluginBudget: request.LightPluginBudget}
		if reason = resourceReason(closure, candidates, profile.Envelope, resourceRequest, state.plannerState); reason != "" {
			blocked[id] = reason
			continue
		}
		closureRisk, ok := adaptiveClosureRisk(closure, evidenceByID)
		if !ok || closureRisk > math.MaxInt-state.compositionRisk {
			blocked[id] = "composition risk accounting overflow"
			continue
		}
		if state.compositionRisk+closureRisk > riskBudget {
			blocked[id] = "composition risk budget exceeded"
			continue
		}
		if err := addClosure(closure, candidates, &state.plannerState); err != nil {
			return AdaptiveProposal{}, err
		}
		state.compositionRisk += closureRisk
		for _, closureID := range closure {
			for _, feature := range evidenceByID[closureID].FeatureKeys {
				state.features[feature] = true
			}
		}
	}

	coveredRequired := countCoveredFeatures(request.RequiredFeatureKeys, state.features)
	if coveredRequired != len(request.RequiredFeatureKeys) {
		missing := missingRequiredFeatures(request.RequiredFeatureKeys, state.features)
		return AdaptiveProposal{}, fmt.Errorf("%w: required feature coverage incomplete: %s", ErrPlanInfeasible, strings.Join(missing, ","))
	}
	if request.MinimumEnabledMods > 0 && len(state.selected) < request.MinimumEnabledMods {
		return AdaptiveProposal{}, fmt.Errorf("%w: selected %d mods, minimum is %d", ErrPlanInfeasible, len(state.selected), request.MinimumEnabledMods)
	}
	if len(state.selected) == 0 {
		return AdaptiveProposal{}, fmt.Errorf("%w: no candidates passed all adaptive fail-closed gates", ErrPlanInfeasible)
	}

	selectedIDs := make([]string, 0, len(state.selected))
	for id := range state.selected {
		selectedIDs = append(selectedIDs, id)
	}
	sort.Strings(selectedIDs)
	selected := make([]SelectedMod, 0, len(selectedIDs))
	for _, id := range selectedIDs {
		candidate := candidates[id]
		selected = append(selected, SelectedMod{ID: id, Name: candidate.Name, PluginClass: candidate.PluginClass})
	}

	blockedIDs := make([]string, 0, len(blocked))
	for id := range blocked {
		blockedIDs = append(blockedIDs, id)
	}
	sort.Strings(blockedIDs)
	blockedMods := make([]BlockedMod, 0, len(blockedIDs))
	for _, id := range blockedIDs {
		blockedMods = append(blockedMods, BlockedMod{ID: id, Reason: blocked[id]})
	}

	suppressed := make([]SuppressedMod, 0)
	for _, id := range ids {
		if state.selected[id] || blocked[id] != "" {
			continue
		}
		reason := "candidate was outside the deterministic recommendation frontier"
		if len(state.selected) >= target {
			reason = "requested capacity ceiling reached"
		} else if request.PreferSmallestCoherentSet && len(state.selected) >= request.MinimumEnabledMods && requiredFeaturesCovered(request.RequiredFeatureKeys, state.features) {
			reason = "smallest coherent reviewed feature set completed"
		}
		suppressed = append(suppressed, SuppressedMod{ID: id, Reason: reason})
	}
	sort.Slice(suppressed, func(i, j int) bool { return suppressed[i].ID < suppressed[j].ID })

	count := len(state.selected)
	proposal := AdaptiveProposal{
		SchemaVersion:                   AdaptiveProposalSchemaVersion,
		SelectionAlgorithm:              AdaptiveSelectionAlgorithm,
		GlobalOptimalityClaimed:         false,
		CapacityCeiling:                 ValidatedCapacityCeiling,
		RequestedCeiling:                request.RequestedCeiling,
		AdmissibleEnabledModCount:       count,
		RecommendedEnabledModCount:      count,
		RequiredFeatureCount:            len(request.RequiredFeatureKeys),
		CoveredRequiredFeatureCount:     coveredRequired,
		RequiredFeatureCoverageComplete: true,
		FullPluginCount:                 state.full,
		LightPluginCount:                state.light,
		CPUWeightBudget:                 cpuWeightBudget(profile.Envelope),
		CompositionRiskBudget:           riskBudget,
		CompositionRiskUsed:             state.compositionRisk,
		Selected:                        selected,
		Totals:                          state.totals,
		Blocked:                         blockedMods,
		Suppressed:                      suppressed,
		SemanticInputSHA256:             semanticInputSHA,
		RawInputBytesBound:              false,
		ProposalOnly:                    true,
		FormalProfileWrite:              false,
		ModActivation:                   false,
		LOOTApply:                       false,
		LoadOrderApply:                  false,
		CloudAutoInvocation:             false,
	}
	proposal.ProposalSHA256 = adaptiveProposalIdentity(proposal)
	return proposal, nil
}
