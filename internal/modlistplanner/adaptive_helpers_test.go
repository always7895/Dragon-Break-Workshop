package modlistplanner

import (
	"fmt"
	"strings"
)

func adaptiveEvidenceFor(catalog Catalog) []AdaptiveEvidence {
	domains := initialFrameworkRequiredDomainKeys()
	evidence := make([]AdaptiveEvidence, 0, len(catalog.Candidates))
	for index, candidate := range catalog.Candidates {
		evidence = append(evidence, AdaptiveEvidence{
			CandidateID:                           candidate.ID,
			FeatureKeys:                           []string{fmt.Sprintf("synthetic-feature-%05d", index)},
			DomainKeys:                            []string{domains[index%len(domains)]},
			MaintenanceState:                      "maintained",
			MaintenanceScore:                      900,
			MaintenanceEvidenceSHA256:             strings.Repeat("A", 64),
			MaintenanceEvidenceCurrent:            true,
			DependencyClosureComplete:             true,
			ConflictClosureComplete:               true,
			PatchClosureComplete:                  true,
			ReviewedHandlingComplete:              true,
			RuntimeCompatibilityComplete:          true,
			NativeABICompatibilityComplete:        true,
			GeneratorOutputsComplete:              true,
			MCMSettingsPlanComplete:               true,
			RequiredLocalizationResourcesComplete: true,
			SaveCompatibilityAdmissible:           true,
		})
	}
	return evidence
}
