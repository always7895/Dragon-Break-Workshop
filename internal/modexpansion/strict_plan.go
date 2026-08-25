package modexpansion

import "skyrimmodops/supervisor/internal/modlistplanner"

// PlanExpansionDeltaStrict preserves the validated Event141 catalog and
// adaptive-evidence admission invariants before evaluating any Event142
// baseline or expansion semantics. It is the only supported raw-input entry
// point for the Event142 CLI.
func PlanExpansionDeltaStrict(baseline BaselineSetGraph, catalog modlistplanner.Catalog, adaptive []modlistplanner.AdaptiveEvidence, resources []ResourceEvidence, replacements ReplacementSetGraph, request ExpansionRequest) (ExpansionPlan, error) {
	if err := validateEvent141InputSurface(catalog, adaptive); err != nil {
		return ExpansionPlan{}, err
	}
	return PlanExpansionDelta(baseline, catalog, adaptive, resources, replacements, request)
}
