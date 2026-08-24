package modlistplanner

import (
	"math"

	"skyrimmodops/supervisor/internal/hardwareprofile"
)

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
	if !ok || risk > math.MaxInt64/1000 {
		return math.MinInt64
	}
	maintenanceBonus := int64(evidence.MaintenanceScore) * 10_000
	riskPenalty := int64(risk) * 1_000
	if base > math.MaxInt64-maintenanceBonus {
		base = math.MaxInt64
	} else {
		base += maintenanceBonus
	}
	if base < math.MinInt64+riskPenalty {
		return math.MinInt64
	}
	return base - riskPenalty
}

func candidateAddsUniqueReviewedValue(id string, evidence map[string]AdaptiveEvidence, selectedFeatures, selectedDomains, requiredDomains map[string]bool) bool {
	item := evidence[id]
	// Featureless infrastructure may enter only as a dependency closure member.
	// Treating it as an independently selectable root would turn the
	// infrastructure exception into a count-padding escape hatch, even when a
	// broad domain label is attached to it.
	if item.RequiredInfrastructure && len(item.FeatureKeys) == 0 {
		return false
	}
	for _, feature := range item.FeatureKeys {
		if !selectedFeatures[feature] {
			return true
		}
	}
	// A candidate with an already-covered fine-grained feature may still be
	// necessary when it is the first admissible provider for an unmet mandatory
	// framework domain. Domain labels never make a featureless root selectable.
	for _, domain := range item.DomainKeys {
		if requiredDomains[domain] && !selectedDomains[domain] {
			return true
		}
	}
	return false
}

func candidateContributesToUnmetRequiredGoal(id string, evidence map[string]AdaptiveEvidence, selectedFeatures, selectedDomains, requiredFeatures, requiredDomains map[string]bool) bool {
	item := evidence[id]
	if item.RequiredInfrastructure && len(item.FeatureKeys) == 0 {
		return false
	}
	for _, feature := range item.FeatureKeys {
		if requiredFeatures[feature] && !selectedFeatures[feature] {
			return true
		}
	}
	for _, domain := range item.DomainKeys {
		if requiredDomains[domain] && !selectedDomains[domain] {
			return true
		}
	}
	return false
}

func requiredFeaturesCovered(required []string, selected map[string]bool) bool {
	return countCoveredFeatures(required, selected) == len(required)
}

func countCoveredFeatures(required []string, selected map[string]bool) int {
	count := 0
	for _, feature := range required {
		if selected[feature] {
			count++
		}
	}
	return count
}

func missingRequiredFeatures(required []string, selected map[string]bool) []string {
	missing := make([]string, 0)
	for _, feature := range required {
		if !selected[feature] {
			missing = append(missing, feature)
		}
	}
	return missing
}
