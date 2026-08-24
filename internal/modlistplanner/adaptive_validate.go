package modlistplanner

import (
	"encoding/hex"
	"errors"
	"fmt"
	"strings"
)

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
	if err := validateFeatureKeys(request.RequiredFeatureKeys, "required_feature_keys", "request"); err != nil {
		return err
	}
	if request.PreferSmallestCoherentSet && len(request.RequiredFeatureKeys) == 0 {
		return errors.New("prefer_smallest_coherent_set requires required_feature_keys")
	}
	return nil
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
		if !item.RequiredInfrastructure && len(item.FeatureKeys) == 0 {
			return nil, fmt.Errorf("candidate %q is a count-only addition without reviewed capability", item.CandidateID)
		}
		if err := validateFeatureKeys(item.FeatureKeys, "feature_keys", item.CandidateID); err != nil {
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

func adaptiveClosureEvidenceReason(closure []string, evidence map[string]AdaptiveEvidence) string {
	for _, id := range closure {
		item := evidence[id]
		switch {
		case !item.MaintenanceEvidenceCurrent:
			return fmt.Sprintf("candidate %q maintenance evidence is stale", id)
		case (item.MaintenanceState == "deprecated" || item.MaintenanceState == "unknown") && !item.RequiredInfrastructure:
			return fmt.Sprintf("candidate %q maintenance state is not admissible", id)
		case !item.DependencyClosureComplete:
			return fmt.Sprintf("candidate %q dependency closure is incomplete", id)
		case !item.ConflictClosureComplete:
			return fmt.Sprintf("candidate %q conflict closure is incomplete", id)
		case !item.PatchClosureComplete:
			return fmt.Sprintf("candidate %q required patch closure is incomplete", id)
		case !item.ReviewedHandlingComplete:
			return fmt.Sprintf("candidate %q reviewed handling is incomplete", id)
		case !item.RuntimeCompatibilityComplete:
			return fmt.Sprintf("candidate %q runtime compatibility is incomplete", id)
		case item.NativeDLLCount > 0 && !item.NativeABICompatibilityComplete:
			return fmt.Sprintf("candidate %q native ABI compatibility is incomplete", id)
		case item.GeneratorOutputWeight > 0 && !item.GeneratorOutputsComplete:
			return fmt.Sprintf("candidate %q generator outputs are incomplete", id)
		case item.MCMRuntimeDebtWeight > 0 && !item.MCMSettingsPlanComplete:
			return fmt.Sprintf("candidate %q MCM settings plan is incomplete", id)
		case !item.RequiredLocalizationResourcesComplete:
			return fmt.Sprintf("candidate %q required localization resources are incomplete", id)
		case !item.SaveCompatibilityAdmissible:
			return fmt.Sprintf("candidate %q save-compatibility evidence is not admissible", id)
		}
	}
	return ""
}
