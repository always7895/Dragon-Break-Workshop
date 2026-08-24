package modlistplanner

import (
	"encoding/hex"
	"errors"
	"fmt"
	"sort"
	"strings"
)

func normalizeAdaptiveRequest(request AdaptiveRequest) (AdaptiveRequest, bool, error) {
	inferred := false
	if request.PlanMode == "" {
		inferred = true
		if len(request.RequiredFeatureKeys) == 0 && len(request.RequiredDomainKeys) == 0 {
			request.PlanMode = AdaptivePlanModeCapacityProbe
		} else {
			request.PlanMode = AdaptivePlanModeInitialFramework
			request.PreferSmallestCoherentSet = true
		}
	}
	if err := validateAdaptiveRequest(request); err != nil {
		return AdaptiveRequest{}, false, err
	}
	return request, inferred, nil
}

func validateAdaptiveRequest(request AdaptiveRequest) error {
	if request.SchemaVersion != AdaptiveRequestSchemaVersion {
		return fmt.Errorf("unexpected adaptive request schema %q", request.SchemaVersion)
	}
	if request.RequestedCeiling < 0 || request.RequestedCeiling > ValidatedSinglePlanEnvelope {
		return fmt.Errorf("requested_ceiling must be 0..%d; zero means automatic within the validated single-plan envelope", ValidatedSinglePlanEnvelope)
	}
	if request.MinimumEnabledMods < 0 {
		return errors.New("minimum_enabled_mods must be non-negative")
	}
	if request.RequestedCeiling > 0 && request.MinimumEnabledMods > request.RequestedCeiling {
		return errors.New("minimum_enabled_mods must be <= requested_ceiling")
	}
	if request.FullPluginBudget < 0 || request.FullPluginBudget > maxAdaptiveFullPluginBudget {
		return fmt.Errorf("full_plugin_budget must be 0..%d", maxAdaptiveFullPluginBudget)
	}
	if request.LightPluginBudget < 0 || request.LightPluginBudget > maxAdaptiveLightPluginBudget {
		return fmt.Errorf("light_plugin_budget must be 0..%d", maxAdaptiveLightPluginBudget)
	}
	if request.CompositionRiskBudget < 0 {
		return errors.New("composition_risk_budget must be non-negative")
	}
	if len(request.RequiredFeatureKeys) > maxAdaptiveFeatureGoals {
		return fmt.Errorf("required_feature_keys exceeds %d entries", maxAdaptiveFeatureGoals)
	}
	if len(request.RequiredDomainKeys) > maxAdaptiveDomainGoals {
		return fmt.Errorf("required_domain_keys exceeds %d entries", maxAdaptiveDomainGoals)
	}
	if err := validateFeatureKeys(request.RequiredFeatureKeys, "required_feature_keys", "request"); err != nil {
		return err
	}
	if err := validateFeatureKeys(request.RequiredDomainKeys, "required_domain_keys", "request"); err != nil {
		return err
	}

	switch request.PlanMode {
	case AdaptivePlanModeCapacityProbe:
		if len(request.RequiredFeatureKeys) != 0 || len(request.RequiredDomainKeys) != 0 || request.MinimumEnabledMods != 0 || request.PreferSmallestCoherentSet {
			return errors.New("capacity probe cannot contain feature/domain goals, count minimums, or recommendation controls")
		}
		if request.FeatureProfileSHA256 != "" || request.BaselinePlanSHA256 != "" || request.BaselineFeatureProfileSHA256 != "" || request.ExpansionGeneration != 0 {
			return errors.New("capacity probe cannot bind a feature profile or expansion baseline")
		}
	case AdaptivePlanModeInitialFramework:
		if len(request.RequiredFeatureKeys) == 0 {
			return errors.New("initial framework requires reviewed feature goals")
		}
		if err := validateInitialFrameworkDomainKeys(request.RequiredDomainKeys); err != nil {
			return err
		}
		if !request.PreferSmallestCoherentSet {
			return errors.New("initial framework must prefer the smallest coherent feature-complete recommendation")
		}
		if request.MinimumEnabledMods != 0 {
			return errors.New("initial framework count range is a target, not a minimum or completion criterion")
		}
		if !validUpperSHA256(request.FeatureProfileSHA256) {
			return errors.New("initial framework requires feature_profile_sha256")
		}
		if err := validateFeatureProfileIdentity(request); err != nil {
			return err
		}
		if request.BaselinePlanSHA256 != "" || request.BaselineFeatureProfileSHA256 != "" || request.ExpansionGeneration != 0 {
			return errors.New("initial framework cannot claim an expansion baseline")
		}
	case AdaptivePlanModeExpansionDelta:
		if !validUpperSHA256(request.BaselinePlanSHA256) || !validUpperSHA256(request.BaselineFeatureProfileSHA256) || request.ExpansionGeneration <= 0 {
			return errors.New("expansion delta requires baseline plan/profile SHA-256 identities and a positive generation")
		}
		return errors.New("expansion delta requires the Event142 baseline-set graph and is not executable in Event141")
	default:
		return fmt.Errorf("unsupported adaptive plan_mode %q", request.PlanMode)
	}
	return nil
}

func resolveAdaptiveEvaluationLimit(request AdaptiveRequest, candidateCount int) int {
	limit := request.RequestedCeiling
	if limit == 0 || limit > candidateCount {
		limit = candidateCount
	}
	if limit > ValidatedSinglePlanEnvelope {
		limit = ValidatedSinglePlanEnvelope
	}
	return limit
}

func validateAdaptiveEvidence(candidates map[string]Candidate, evidence []AdaptiveEvidence) (map[string]AdaptiveEvidence, error) {
	if len(evidence) > maxAdaptiveEvidenceRecords {
		return nil, fmt.Errorf("adaptive evidence exceeds %d records", maxAdaptiveEvidenceRecords)
	}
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
		if len(item.FeatureKeys) > maxAdaptiveFeatureKeysPerMod {
			return nil, fmt.Errorf("candidate %q feature_keys exceeds %d entries", item.CandidateID, maxAdaptiveFeatureKeysPerMod)
		}
		if len(item.DomainKeys) > maxAdaptiveDomainKeysPerMod {
			return nil, fmt.Errorf("candidate %q domain_keys exceeds %d entries", item.CandidateID, maxAdaptiveDomainKeysPerMod)
		}
		if !item.RequiredInfrastructure && len(item.FeatureKeys) == 0 {
			return nil, fmt.Errorf("candidate %q is a count-only addition without reviewed capability", item.CandidateID)
		}
		if err := validateFeatureKeys(item.FeatureKeys, "feature_keys", item.CandidateID); err != nil {
			return nil, err
		}
		if err := validateFeatureKeys(item.DomainKeys, "domain_keys", item.CandidateID); err != nil {
			return nil, err
		}
		if item.MaintenanceScore < 0 || item.MaintenanceScore > 1000 {
			return nil, fmt.Errorf("candidate %q maintenance_score must be 0..1000", item.CandidateID)
		}
		if !validUpperSHA256(item.MaintenanceEvidenceSHA256) {
			return nil, fmt.Errorf("candidate %q has invalid maintenance evidence identity", item.CandidateID)
		}
		switch item.MaintenanceState {
		case "maintained", "stable_legacy", "deprecated", "unknown":
		default:
			return nil, fmt.Errorf("candidate %q has unsupported maintenance_state %q", item.CandidateID, item.MaintenanceState)
		}
		weights := []int{item.PatchDebtWeight, item.ConflictRiskWeight, item.ScriptLoadWeight, item.GeneratorOutputWeight, item.WorldspaceRiskWeight, item.MCMRuntimeDebtWeight, item.SaveCompatibilityRisk}
		for _, weight := range weights {
			if weight < 0 || weight > maxAdaptiveRiskComponent {
				return nil, fmt.Errorf("candidate %q has adaptive risk weight outside 0..%d", item.CandidateID, maxAdaptiveRiskComponent)
			}
		}
		if item.NativeDLLCount < 0 || item.NativeDLLCount > maxAdaptiveNativeDLLCount {
			return nil, fmt.Errorf("candidate %q native_dll_count must be 0..%d", item.CandidateID, maxAdaptiveNativeDLLCount)
		}
		byID[item.CandidateID] = item
	}
	return byID, nil
}

func validateRequiredFeatureProviderCoverage(required []string, evidence map[string]AdaptiveEvidence) error {
	available := make(map[string]bool)
	for _, item := range evidence {
		for _, feature := range item.FeatureKeys {
			available[feature] = true
		}
	}
	missing := make([]string, 0)
	for _, feature := range required {
		if !available[feature] {
			missing = append(missing, feature)
		}
	}
	if len(missing) != 0 {
		return fmt.Errorf("required reviewed feature goals have no candidate provider: %s", strings.Join(missing, ","))
	}
	return nil
}

func validateFeatureKeys(values []string, label, owner string) error {
	previous := ""
	for index, value := range values {
		if !validFeatureKey(value) {
			return fmt.Errorf("%s %q has invalid entry %q", label, owner, value)
		}
		if index > 0 && value <= previous {
			return fmt.Errorf("%s %q must be strictly sorted and unique", label, owner)
		}
		previous = value
	}
	return nil
}

func validFeatureKey(value string) bool {
	if value == "" || len(value) > maxAdaptiveFeatureKeyLength || strings.TrimSpace(value) != value || value != strings.ToLower(value) {
		return false
	}
	for index, r := range value {
		allowed := r >= 'a' && r <= 'z' || r >= '0' && r <= '9' || r == '.' || r == '_' || r == ':' || r == '/' || r == '-'
		if !allowed {
			return false
		}
		if index == 0 && !((r >= 'a' && r <= 'z') || (r >= '0' && r <= '9')) {
			return false
		}
	}
	return true
}

func validUpperSHA256(value string) bool {
	if len(value) != 64 || value != strings.ToUpper(value) {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func adaptiveClosureEvidenceReasons(closure []string, evidence map[string]AdaptiveEvidence) []string {
	ordered := append([]string(nil), closure...)
	sort.Strings(ordered)
	reasons := make([]string, 0)
	for _, id := range ordered {
		item := evidence[id]
		if !item.MaintenanceEvidenceCurrent {
			reasons = append(reasons, fmt.Sprintf("candidate %q maintenance evidence is stale", id))
		}
		if (item.MaintenanceState == "deprecated" || item.MaintenanceState == "unknown") && !item.RequiredInfrastructure {
			reasons = append(reasons, fmt.Sprintf("candidate %q maintenance state is not admissible", id))
		}
		if !item.DependencyClosureComplete {
			reasons = append(reasons, fmt.Sprintf("candidate %q dependency closure is incomplete", id))
		}
		if !item.ConflictClosureComplete {
			reasons = append(reasons, fmt.Sprintf("candidate %q conflict closure is incomplete", id))
		}
		if !item.PatchClosureComplete {
			reasons = append(reasons, fmt.Sprintf("candidate %q required patch closure is incomplete", id))
		}
		if !item.ReviewedHandlingComplete {
			reasons = append(reasons, fmt.Sprintf("candidate %q reviewed handling is incomplete", id))
		}
		if !item.RuntimeCompatibilityComplete {
			reasons = append(reasons, fmt.Sprintf("candidate %q runtime compatibility is incomplete", id))
		}
		if item.NativeDLLCount > 0 && !item.NativeABICompatibilityComplete {
			reasons = append(reasons, fmt.Sprintf("candidate %q native ABI compatibility is incomplete", id))
		}
		if item.GeneratorOutputWeight > 0 && !item.GeneratorOutputsComplete {
			reasons = append(reasons, fmt.Sprintf("candidate %q generator outputs are incomplete", id))
		}
		if item.MCMRuntimeDebtWeight > 0 && !item.MCMSettingsPlanComplete {
			reasons = append(reasons, fmt.Sprintf("candidate %q MCM settings plan is incomplete", id))
		}
		if !item.RequiredLocalizationResourcesComplete {
			reasons = append(reasons, fmt.Sprintf("candidate %q required localization resources are incomplete", id))
		}
		if !item.SaveCompatibilityAdmissible {
			reasons = append(reasons, fmt.Sprintf("candidate %q save-compatibility evidence is not admissible", id))
		}
	}
	return uniqueSortedStrings(reasons)
}

func adaptiveClosureEvidenceReason(closure []string, evidence map[string]AdaptiveEvidence) string {
	return strings.Join(adaptiveClosureEvidenceReasons(closure, evidence), "; ")
}

func uniqueSortedStrings(values []string) []string {
	if len(values) == 0 {
		return nil
	}
	sort.Strings(values)
	result := values[:0]
	previous := ""
	for index, value := range values {
		if index == 0 || value != previous {
			result = append(result, value)
			previous = value
		}
	}
	return result
}
