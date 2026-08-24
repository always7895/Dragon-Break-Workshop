package modlistplanner

import (
	"strings"
	"testing"
)

func TestAdaptiveProposalBindsSemanticInputAndDisclaimsGlobalOptimality(t *testing.T) {
	catalog := syntheticCatalog(3)
	request := AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		RequestedCeiling:  2,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}
	first, err := PlanAdaptive(testHardware(32), catalog, request, adaptiveEvidenceFor(catalog))
	if err != nil {
		t.Fatal(err)
	}
	if first.SelectionAlgorithm != AdaptiveSelectionAlgorithm || first.GlobalOptimalityClaimed || first.RawInputBytesBound {
		t.Fatalf("adaptive heuristic disclosure mismatch: %+v", first)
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

func TestAdaptiveCatalogBoundsAndPluginBudgetCapsFailClosed(t *testing.T) {
	catalog := syntheticCatalog(1)
	catalog.Candidates[0].Dependencies = make([]string, maxAdaptiveReferencesPerMod+1)
	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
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
		RequestedCeiling:  1,
		FullPluginBudget:  maxAdaptiveFullPluginBudget + 1,
		LightPluginBudget: 4096,
	}, adaptiveEvidenceFor(catalog))
	if err == nil || !strings.Contains(err.Error(), "full_plugin_budget") {
		t.Fatalf("expected full-plugin budget cap rejection, got %v", err)
	}
}

func TestAdaptiveCatalogRejectsPathOrURLLikeDisplayMetadata(t *testing.T) {
	catalog := syntheticCatalog(1)
	separator := string([]byte{92})
	catalog.Candidates[0].Name = string([]byte{67, 58, 92}) + "redacted" + separator + "name"
	_, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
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
	first, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		RequestedCeiling:  3,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}
	catalog.Candidates[1].Conflicts[0], catalog.Candidates[1].Conflicts[1] = catalog.Candidates[1].Conflicts[1], catalog.Candidates[1].Conflicts[0]
	second, err := PlanAdaptive(testHardware(32), catalog, AdaptiveRequest{
		SchemaVersion:     AdaptiveRequestSchemaVersion,
		RequestedCeiling:  3,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	}, evidence)
	if err != nil {
		t.Fatal(err)
	}
	if first.SemanticInputSHA256 != second.SemanticInputSHA256 || first.ProposalSHA256 != second.ProposalSHA256 {
		t.Fatalf("reference-order normalization drifted adaptive identities")
	}
}
