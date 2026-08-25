package modlistplanner

import (
	"reflect"
	"strings"
	"testing"
)

func TestAdaptiveProposalBindsSemanticInputAndDisclaimsGlobalOptimality(t *testing.T) {
	catalog := syntheticCatalog(3)
	request := AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  2,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}
	first, err := PlanAdaptive(testHardware(32), catalog, request, adaptiveEvidenceFor(catalog))
	if err != nil {
		t.Fatal(err)
	}
	if first.SelectionAlgorithm != AdaptiveSelectionAlgorithm || first.AdmissibleSelectionAlgorithm != AdaptiveAdmissibleSelectionAlgorithm || first.RecommendationSelectionAlgorithm != AdaptiveRecommendationSelectionAlgorithm {
		t.Fatalf("adaptive algorithm disclosure mismatch: %+v", first)
	}
	if first.GlobalOptimalityClaimed || first.RecommendationGlobalMinimumClaimed || first.GlobalEnabledModCapClaimed || first.RealRuntimeCapacityClaimed || first.RawInputBytesBound {
		t.Fatalf("adaptive heuristic/capacity disclosure mismatch: %+v", first)
	}
	if first.RecommendationSearchEvaluationBudget != 0 || first.RecommendationSearchEvaluationsUsed != 0 {
		t.Fatalf("capacity probe must not report recommendation search work: %+v", first)
	}
	if first.PlanMode != AdaptivePlanModeCapacityProbe || first.ValidatedSinglePlanEnvelope != 5000 || first.ResolvedEvaluationLimit != 2 {
		t.Fatalf("adaptive plan-mode or single-plan envelope mismatch: %+v", first)
	}
	if !validUpperSHA256(first.SemanticInputSHA256) || !validUpperSHA256(first.ProposalSHA256) {
		t.Fatalf("adaptive identities are not valid SHA-256 values: %+v", first)
	}
	catalog.Candidates[0].Name += " revised"
	second, err := PlanAdaptive(testHardware(32), catalog, request, adaptiveEvidenceFor(catalog))
	if err != nil {
		t.Fatal(err)
	}
	if first.SemanticInputSHA256 == second.SemanticInputSHA256 || first.ProposalSHA256 == second.ProposalSHA256 {
		t.Fatalf("decision-relevant candidate metadata drift did not invalidate adaptive identities")
	}
}

func TestAdaptiveCatalogBoundsPluginBudgetCapsAndDuplicateReferencesFailClosed(t *testing.T) {
	catalog := syntheticCatalog(1)
	catalog.Candidates[0].Dependencies = make([]string, maxAdaptiveReferencesPerMod+1)
	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  1,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, adaptiveEvidenceFor(catalog))
	if err == nil || !strings.Contains(err.Error(), "references exceed") {
		t.Fatalf("expected reference-count ceiling rejection, got %v", err)
	}

	catalog = syntheticCatalog(1)
	_, err = PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  1,
		FullPluginBudget:  maxAdaptiveFullPluginBudget + 1,
		LightPluginBudget: 4096,
	}, adaptiveEvidenceFor(catalog))
	if err == nil || !strings.Contains(err.Error(), "full_plugin_budget") {
		t.Fatalf("expected full-plugin budget cap rejection, got %v", err)
	}

	catalog = syntheticCatalog(2)
	catalog.Candidates[1].Dependencies = []string{catalog.Candidates[0].ID, catalog.Candidates[0].ID}
	_, err = PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  2,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, adaptiveEvidenceFor(catalog))
	if err == nil || !strings.Contains(err.Error(), "duplicate dependencies reference") {
		t.Fatalf("expected duplicate dependency reference rejection, got %v", err)
	}
}

func TestAdaptiveCatalogRejectsPathOrURLLikeDisplayMetadata(t *testing.T) {
	catalog := syntheticCatalog(1)
	separator := string([]byte{92})
	catalog.Candidates[0].Name = string([]byte{67, 58, 92}) + "redacted" + separator + "name"
	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  1,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, adaptiveEvidenceFor(catalog))
	if err == nil || !strings.Contains(err.Error(), "invalid bounded name") {
		t.Fatalf("expected path-like display metadata rejection, got %v", err)
	}

	catalog = syntheticCatalog(1)
	catalog.Candidates[0].Category = "scheme" + string([]byte{58, 47, 47}) + "redacted"
	_, err = PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  1,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, adaptiveEvidenceFor(catalog))
	if err == nil || !strings.Contains(err.Error(), "invalid bounded category") {
		t.Fatalf("expected URL-like category rejection, got %v", err)
	}
}

func TestAdaptiveConflictEvidenceIsDeterministicAcrossReferenceOrder(t *testing.T) {
	catalog := syntheticCatalog(3)
	catalog.Candidates[0].QualityScore = 1000
	catalog.Candidates[1].QualityScore = 900
	catalog.Candidates[2].QualityScore = 800
	catalog.Candidates[1].Conflicts = []string{catalog.Candidates[2].ID, catalog.Candidates[0].ID}
	evidence := adaptiveEvidenceFor(catalog)
	request := AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  3,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}
	first, err := PlanAdaptive(testHardware(32), catalog, request, evidence)
	if err != nil {
		t.Fatal(err)
	}
	catalog.Candidates[1].Conflicts[0], catalog.Candidates[1].Conflicts[1] = catalog.Candidates[1].Conflicts[1], catalog.Candidates[1].Conflicts[0]
	second, err := PlanAdaptive(testHardware(32), catalog, request, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if first.SemanticInputSHA256 != second.SemanticInputSHA256 || first.ProposalSHA256 != second.ProposalSHA256 {
		t.Fatalf("reference-order normalization drifted adaptive identities")
	}
}

func TestAdaptiveSemanticInputIdentityBindsEveryPerformanceEnvelopeField(t *testing.T) {
	catalog := syntheticCatalog(1)
	candidates, err := validateCatalog(catalog)
	if err != nil {
		t.Fatal(err)
	}
	candidates = normalizeAdaptiveCandidates(candidates)
	evidence, err := validateAdaptiveEvidence(candidates, adaptiveEvidenceFor(catalog))
	if err != nil {
		t.Fatal(err)
	}
	request := AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  1,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}
	baselineEnvelope := testHardware(32).Envelope
	baseline := adaptiveSemanticInputIdentity(baselineEnvelope, candidates, request, evidence)
	envelopeType := reflect.TypeOf(baselineEnvelope)

	for index := 0; index < envelopeType.NumField(); index++ {
		fieldMeta := envelopeType.Field(index)
		t.Run(fieldMeta.Name, func(t *testing.T) {
			mutated := baselineEnvelope
			field := reflect.ValueOf(&mutated).Elem().Field(index)
			if !field.CanSet() {
				t.Fatalf("performance-envelope field %s is not settable for identity regression", fieldMeta.Name)
			}
			switch field.Kind() {
			case reflect.String:
				field.SetString(field.String() + "-identity-drift")
			case reflect.Bool:
				field.SetBool(!field.Bool())
			case reflect.Int, reflect.Int8, reflect.Int16, reflect.Int32, reflect.Int64:
				field.SetInt(field.Int() + 1)
			case reflect.Uint, reflect.Uint8, reflect.Uint16, reflect.Uint32, reflect.Uint64:
				field.SetUint(field.Uint() + 1)
			default:
				t.Fatalf("performance-envelope field %s has unsupported identity-test kind %s", fieldMeta.Name, field.Kind())
			}
			if got := adaptiveSemanticInputIdentity(mutated, candidates, request, evidence); got == baseline {
				t.Fatalf("performance-envelope field %s is not bound into semantic identity", fieldMeta.Name)
			}
		})
	}
}

func TestAdaptiveSemanticInputIdentityBindsEvidenceListBoundaries(t *testing.T) {
	catalog := syntheticCatalog(1)
	candidates, err := validateCatalog(catalog)
	if err != nil {
		t.Fatal(err)
	}
	candidates = normalizeAdaptiveCandidates(candidates)
	request := AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		PlanMode:          AdaptivePlanModeCapacityProbe,
		RequestedCeiling:  1,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}

	firstEvidence := adaptiveEvidenceFor(catalog)
	firstEvidence[0].FeatureKeys = []string{"feature-a", "feature-b"}
	firstEvidence[0].DomainKeys = nil
	firstByID, err := validateAdaptiveEvidence(candidates, firstEvidence)
	if err != nil {
		t.Fatal(err)
	}

	secondEvidence := adaptiveEvidenceFor(catalog)
	secondEvidence[0].FeatureKeys = []string{"feature-a"}
	secondEvidence[0].DomainKeys = []string{"feature-b"}
	secondByID, err := validateAdaptiveEvidence(candidates, secondEvidence)
	if err != nil {
		t.Fatal(err)
	}

	envelope := testHardware(32).Envelope
	first := adaptiveSemanticInputIdentity(envelope, candidates, request, firstByID)
	second := adaptiveSemanticInputIdentity(envelope, candidates, request, secondByID)
	if first == second {
		t.Fatalf("feature/domain list boundaries are not bound into semantic identity: %s", first)
	}
}
