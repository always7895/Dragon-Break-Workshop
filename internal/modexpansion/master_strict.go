package modexpansion

import "skyrimmodops/supervisor/internal/modlistplanner"

// PlanExpansionDeltaMasterStrict is the pressure-bound master strict Event142
// control-document path. It requires complete detailed resource evidence and a
// conservative hardware-pressure envelope before exposing an expansion plan.
// The returned plan remains proposal-only and grants no runtime or production
// authority.
func PlanExpansionDeltaMasterStrict(ontology FeatureOntology, foundation FoundationReference, baseline BaselineSetGraph, catalog modlistplanner.Catalog, adaptive []modlistplanner.AdaptiveEvidence, resources []ResourceEvidence, detailed []DetailedResourceEvidence, pressure HardwarePressureEvidence, replacements ReplacementSetGraph, request ExpansionRequest) (PressureBoundExpansionPlan, error) {
	return PlanExpansionDeltaStrictWithPressure(ontology, foundation, baseline, catalog, adaptive, resources, detailed, pressure, replacements, request)
}
