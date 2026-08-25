package modlistplanner

import (
	"errors"
	"strings"
	"testing"
)

func TestRecommendationAttemptDoesNotOvershootEvaluationBudget(t *testing.T) {
	catalog := syntheticCatalog(1)
	candidates, err := validateCatalog(catalog)
	if err != nil {
		t.Fatal(err)
	}
	candidates = normalizeAdaptiveCandidates(candidates)

	evidenceRecords := adaptiveEvidenceFor(catalog)
	requiredFeatures := append([]string(nil), evidenceRecords[0].FeatureKeys...)
	requiredDomains := initialFrameworkRequiredDomainKeys()
	evidenceRecords[0].DomainKeys = requiredDomains
	evidence, err := validateAdaptiveEvidence(candidates, evidenceRecords)
	if err != nil {
		t.Fatal(err)
	}

	request := AdaptiveRequest{
		SchemaVersion:             AdaptiveRequestSchemaVersion,
		PlanMode:                  AdaptivePlanModeInitialFramework,
		RequestedCeiling:          1,
		FullPluginBudget:          254,
		LightPluginBudget:         4096,
		RequiredFeatureKeys:       requiredFeatures,
		RequiredDomainKeys:        requiredDomains,
		PreferSmallestCoherentSet: true,
		FeatureProfileSHA256:      adaptiveFeatureProfileIdentity(requiredFeatures, requiredDomains),
	}
	profile := testHardware(32)
	ids := []string{catalog.Candidates[0].ID}
	riskBudget := adaptiveHardwareRiskBudget(profile.Envelope)

	result, _, used, _, _, err := buildInitialFrameworkRecommendationAttempt(
		profile,
		candidates,
		evidence,
		request,
		ids,
		1,
		riskBudget,
		nil,
		0,
	)
	if err == nil || !errors.Is(err, ErrPlanInfeasible) {
		t.Fatalf("expected zero-budget fail-closed result, got result=%+v err=%v", result, err)
	}
	if used != 0 {
		t.Fatalf("zero evaluation budget was overshot: used=%d", used)
	}

	result, _, used, _, _, err = buildInitialFrameworkRecommendationAttempt(
		profile,
		candidates,
		evidence,
		request,
		ids,
		1,
		riskBudget,
		nil,
		1,
	)
	if err != nil {
		t.Fatal(err)
	}
	if result == nil || used != 1 {
		t.Fatalf("one evaluation budget must permit exactly one option evaluation: result=%+v used=%d", result, used)
	}
}

func TestAdaptiveCatalogRejectsNonCanonicalCategoryWhitespaceAndUnicodeFormatControls(t *testing.T) {
	cases := []struct {
		name   string
		mutate func(*Candidate)
		marker string
	}{
		{
			name: "leading category whitespace",
			mutate: func(candidate *Candidate) {
				candidate.Category = " category"
			},
			marker: "invalid bounded category",
		},
		{
			name: "zero-width category format character",
			mutate: func(candidate *Candidate) {
				candidate.Category = "visual" + string(rune(0x200b)) + "category"
			},
			marker: "invalid bounded category",
		},
		{
			name: "right-to-left override in name",
			mutate: func(candidate *Candidate) {
				candidate.Name = "Safe" + string(rune(0x202e)) + "Name"
			},
			marker: "invalid bounded name",
		},
	}

	for _, testCase := range cases {
		t.Run(testCase.name, func(t *testing.T) {
			catalog := syntheticCatalog(1)
			testCase.mutate(&catalog.Candidates[0])
			_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
				SchemaVersion:     AdaptiveRequestSchemaVersion,
				PlanMode:          AdaptivePlanModeCapacityProbe,
				RequestedCeiling:  1,
				FullPluginBudget:  254,
				LightPluginBudget: 4096,
			}, adaptiveEvidenceFor(catalog))
			if err == nil || !strings.Contains(err.Error(), testCase.marker) {
				t.Fatalf("expected %s rejection, got %v", testCase.marker, err)
			}
		})
	}
}
