package modlistplanner

import (
	"errors"
	"fmt"
	"math"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/hardwareprofile"
)

const (
	AdaptiveRequestSchemaVersion  = "modops.adaptive-modlist-request.v1"
	AdaptiveProposalSchemaVersion = "modops.adaptive-modlist-proposal.v1"
	ValidatedCapacityCeiling      = 5000
)

type AdaptiveEvidence struct {
	CandidateID                string   `json:"candidate_id"`
	FeatureKeys                []string `json:"feature_keys,omitempty"`
	RequiredInfrastructure     bool     `json:"required_infrastructure"`
	PatchDebtWeight            int      `json:"patch_debt_weight"`
	ConflictRiskWeight         int      `json:"conflict_risk_weight"`
	NativeDLLCount             int      `json:"native_dll_count"`
	ScriptLoadWeight           int      `json:"script_load_weight"`
	GeneratorOutputWeight      int      `json:"generator_output_weight"`
	WorldspaceRiskWeight       int      `json:"worldspace_risk_weight"`
	MCMRuntimeDebtWeight       int      `json:"mcm_runtime_debt_weight"`
	SaveCompatibilityRisk      int      `json:"save_compatibility_risk_weight"`
	MaintenanceScore           int      `json:"maintenance_score"`
	DependencyClosureComplete  bool     `json:"dependency_closure_complete"`
	ConflictClosureComplete    bool     `json:"conflict_closure_complete"`
	PatchClosureComplete       bool     `json:"patch_closure_complete"`
	ReviewedHandlingComplete   bool     `json:"reviewed_handling_complete"`
	SaveCompatibilityAdmissible bool    `json:"save_compatibility_admissible"`
}

type AdaptiveRequest struct {
	SchemaVersion         string `json:"schema_version"`
	RequestedCeiling      int    `json:"requested_ceiling"`
	MinimumEnabledMods    int    `json:"minimum_enabled_mods,omitempty"`
	FullPluginBudget      int    `json:"full_plugin_budget"`
	LightPluginBudget     int    `json:"light_plugin_budget"`
	CompositionRiskBudget int    `json:"composition_risk_budget,omitempty"`
}

type AdaptiveProposal struct {
	SchemaVersion               string         `json:"schema_version"`
	CapacityCeiling             int            `json:"capacity_ceiling"`
	RequestedCeiling            int            `json:"requested_ceiling"`
	AdmissibleEnabledModCount   int            `json:"admissible_enabled_mod_count"`
	RecommendedEnabledModCount  int            `json:"recommended_enabled_mod_count"`
	FullPluginCount             int            `json:"full_plugin_count"`
	LightPluginCount            int            `json:"light_plugin_count"`
	CPUWeightBudget             int            `json:"cpu_load_weight_budget"`
	CompositionRiskBudget       int            `json:"composition_risk_budget"`
	CompositionRiskUsed         int            `json:"composition_risk_used"`
	Selected                    []SelectedMod  `json:"selected"`
	Totals                      ResourceTotals `json:"resource_totals"`
	Blocked                     []BlockedMod   `json:"blocked,omitempty"`
	ProposalOnly                bool           `json:"proposal_only"`
	FormalProfileWrite          bool           `json:"formal_profile_write_authorized"`
	ModActivation               bool           `json:"mod_activation_authorized"`
	LOOTApply                   bool           `json:"loot_apply_authorized"`
	LoadOrderApply              bool           `json:"load_order_apply_authorized"`
	CloudAutoInvocation         bool           `json:"cloud_automatic_invocation"`
}

type adaptiveState struct {
	plannerState
	compositionRisk int
	features        map[string]bool
}

func PlanAdaptive(profile hardwareprofile.Profile, catalog Catalog, request AdaptiveRequest, evidence []AdaptiveEvidence) (AdaptiveProposal, error) {
	if err := hardwareprofile.EnsureValid(profile); err != nil {
		return AdaptiveProposal{}, fmt.Errorf("hardware profile: %w", err)
	}
	candidates, err := validateCatalog(catalog)
	if err != nil {
		return AdaptiveProposal{}, err
	}
	if err := validateAdaptiveRequest(request); err != nil {
		return AdaptiveProposal{}, err
	}
	evidenceByID, err := validateAdaptiveEvidence(candidates, evidence)
	if err != nil {
		return AdaptiveProposal{}, err
	}

	target := request.RequestedCeiling
	if target > ValidatedCapacityCeiling {
		target = ValidatedCapacityCeiling
	}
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
		if state.selected[id] {
			continue
		}
		rootEvidence := evidenceByID[id]
		if addsNoUniqueReviewedCapability(rootEvidence, state.features) {
			blocked[id] = "candidate adds no unique reviewed capability"
			continue
		}
		closure, reason := dependencyClosure(id, candidates, state.selected)
		if reason != "" {
			blocked[id] = reason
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
		if reason = conflictReason(closure, candidates, state.selected); reason != "" {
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

	count := len(state.selected)
	return AdaptiveProposal{
		SchemaVersion:              AdaptiveProposalSchemaVersion,
		CapacityCeiling:            ValidatedCapacityCeiling,
		RequestedCeiling:           request.RequestedCeiling,
		AdmissibleEnabledModCount:  count,
		RecommendedEnabledModCount: count,
		FullPluginCount:            state.full,
		LightPluginCount:           state.light,
		CPUWeightBudget:            cpuWeightBudget(profile.Envelope),
		CompositionRiskBudget:      riskBudget,
		CompositionRiskUsed:        state.compositionRisk,
		Selected:                   selected,
		Totals:                     state.totals,
		Blocked:                    blockedMods,
		ProposalOnly:               true,
		FormalProfileWrite:         false,
		ModActivation:              false,
		LOOTApply:                  false,
		LoadOrderApply:             false,
		CloudAutoInvocation:        false,
	}, nil
}

func validateAdaptiveRequest(request AdaptiveRequest) error {
	if request.SchemaVersion != AdaptiveRequestSchemaVersion {
		return fmt.Errorf("unexpected adaptive request schema %q", request.SchemaVersion)
	}
	if request.RequestedCeiling <= 0 || request.RequestedCeiling > ValidatedCapacityCeiling {
		return fmt.Errorf("requested_ceiling must be 1..%d", ValidatedCapacityCeiling)
	}
	if request.MinimumEnabledMods < 0 || request.MinimumEnabledMods > request.RequestedCeiling {
		return errors.New("minimum_enabled_mods must be >= 0 and <= requested_ceiling")
	}
	if request.FullPluginBudget < 0 || request.LightPluginBudget < 0 || request.CompositionRiskBudget < 0 {
		return errors.New("plugin and composition-risk budgets must be non-negative")
	}
	return nil
}

func validateAdaptiveEvidence(candidates map[string]Candidate, evidence []AdaptiveEvidence) (map[string]AdaptiveEvidence, error) {
	if len(evidence) != len(candidates) {
		return nil, fmt.Errorf("adaptive evidence coverage mismatch: have %d records for %d candidates", len(evidence), len(candidates))
	}
	byID := make(map[string]AdaptiveEvidence, len(evidence))
	for index, item := range evidence {
		item.CandidateID = strings.TrimSpace(item.CandidateID)
		if _, ok := candidates[item.CandidateID]; !ok {
			return nil, fmt.Errorf("adaptive evidence %d references unknown candidate %q", index, item.CandidateID)
		}
		if _, exists := byID[item.CandidateID]; exists {
			return nil, fmt.Errorf("duplicate adaptive evidence for %q", item.CandidateID)
		}
		if item.MaintenanceScore < 0 || item.MaintenanceScore > 1000 {
			return nil, fmt.Errorf("candidate %q maintenance_score must be 0..1000", item.CandidateID)
		}
		weights := []int{item.PatchDebtWeight, item.ConflictRiskWeight, item.NativeDLLCount, item.ScriptLoadWeight, item.GeneratorOutputWeight, item.WorldspaceRiskWeight, item.MCMRuntimeDebtWeight, item.SaveCompatibilityRisk}
		for _, weight := range weights {
			if weight < 0 {
				return nil, fmt.Errorf("candidate %q has negative adaptive risk weight", item.CandidateID)
			}
		}
		if err := validateSortedUniqueStrings(item.FeatureKeys, "feature_keys", item.CandidateID); err != nil {
			return nil, err
		}
		byID[item.CandidateID] = item
	}
	return byID, nil
}

func validateSortedUniqueStrings(values []string, label, owner string) error {
	previous := ""
	for index, value := range values {
		if value == "" || strings.TrimSpace(value) != value {
			return fmt.Errorf("candidate %q has invalid %s entry", owner, label)
		}
		if index > 0 && value <= previous {
			return fmt.Errorf("candidate %q %s must be strictly sorted and unique", owner, label)
		}
		previous = value
	}
	return nil
}

func adaptiveClosureEvidenceReason(closure []string, evidence map[string]AdaptiveEvidence) string {
	for _, id := range closure {
		item := evidence[id]
		switch {
		case !item.DependencyClosureComplete:
			return fmt.Sprintf("candidate %q dependency closure is incomplete", id)
		case !item.ConflictClosureComplete:
			return fmt.Sprintf("candidate %q conflict closure is incomplete", id)
		case !item.PatchClosureComplete:
			return fmt.Sprintf("candidate %q required patch closure is incomplete", id)
		case !item.ReviewedHandlingComplete:
			return fmt.Sprintf("candidate %q reviewed handling is incomplete", id)
		case !item.SaveCompatibilityAdmissible:
			return fmt.Sprintf("candidate %q save-compatibility evidence is not admissible", id)
		}
	}
	return ""
}

func adaptiveClosureRisk(closure []string, evidence map[string]AdaptiveEvidence) (int, bool) {
	total := 0
	for _, id := range closure {
		weight, ok := adaptiveRiskWeight(evidence[id])
		if !ok || weight > math.MaxInt-total {
			return 0, false
		}
		total += weight
	}
	return total, true
}

func adaptiveRiskWeight(item AdaptiveEvidence) (int, bool) {
	parts := []int{
		item.PatchDebtWeight,
		item.ConflictRiskWeight,
		item.ScriptLoadWeight,
		item.GeneratorOutputWeight,
		item.WorldspaceRiskWeight,
		item.MCMRuntimeDebtWeight,
		item.SaveCompatibilityRisk,
	}
	total := 0
	for _, part := range parts {
		if part > math.MaxInt-total {
			return 0, false
		}
		total += part
	}
	if item.NativeDLLCount > math.MaxInt/1000 {
		return 0, false
	}
	nativeRisk := item.NativeDLLCount * 1000
	if nativeRisk > math.MaxInt-total {
		return 0, false
	}
	return total + nativeRisk, true
}

func adaptiveHardwareRiskBudget(envelope hardwareprofile.PerformanceEnvelope) int {
	workers := envelope.CPUWorkerBudget
	if workers < 1 {
		workers = 1
	}
	if workers > math.MaxInt/5000 {
		return math.MaxInt
	}
	return workers * 5000
}

func adaptiveCandidateScore(envelope hardwareprofile.PerformanceEnvelope, candidate Candidate, evidence AdaptiveEvidence) int64 {
	base := candidateScore(envelope, candidate)
	risk, ok := adaptiveRiskWeight(evidence)
	if !ok {
		return math.MinInt64
	}
	maintenanceBonus := int64(evidence.MaintenanceScore) * 10_000
	return base + maintenanceBonus - int64(risk)*1_000
}

func addsNoUniqueReviewedCapability(item AdaptiveEvidence, selectedFeatures map[string]bool) bool {
	if item.RequiredInfrastructure || len(item.FeatureKeys) == 0 {
		return false
	}
	for _, feature := range item.FeatureKeys {
		if !selectedFeatures[feature] {
			return false
		}
	}
	return true
}
