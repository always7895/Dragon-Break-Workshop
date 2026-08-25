package modexpansion

import "skyrimmodops/supervisor/internal/modlistplanner"

// PlanExpansionDeltaStrict preserves the validated Event141 catalog and
// adaptive-evidence admission invariants and requires the authoritative
// Foundation V1 ontology/reference before evaluating any Event142 expansion
// semantics. It is the only supported raw-input entry point for the CLI and
// delegates selection to the bounded deterministic repair solver.
func PlanExpansionDeltaStrict(ontology FeatureOntology, foundation FoundationReference, baseline BaselineSetGraph, catalog modlistplanner.Catalog, adaptive []modlistplanner.AdaptiveEvidence, resources []ResourceEvidence, replacements ReplacementSetGraph, request ExpansionRequest) (ExpansionPlan, error) {
	if err := validateEvent141InputSurface(catalog, adaptive); err != nil {
		return ExpansionPlan{}, err
	}
	return PlanExpansionDeltaBounded(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
}
