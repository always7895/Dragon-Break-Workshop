package modlifecycle

import (
	"strings"
	"testing"
)

func testSHA(ch byte) string {
	return strings.Repeat(string(ch), 64)
}

func baseState(id, lineage, version string, hashByte byte) ModState {
	return ModState{
		ID:                   id,
		LineageID:            lineage,
		Version:              version,
		ContentSHA256:        testSHA(hashByte),
		RuntimeKey:           "runtime-se",
		MaintenanceState:     "maintained",
		MaintenanceEvidence: testSHA('A'),
		Features:             []string{"feature-a", "feature-b"},
	}
}

func completeMigration() MigrationEvidence {
	return MigrationEvidence{
		DependencyClosureComplete:    true,
		PatchCoverageComplete:        true,
		TranslationCoverageComplete:  true,
		GeneratedOutputsRegenerated:  true,
		MCMMigrationComplete:         true,
		RuntimeCompatibilityComplete: true,
		RollbackPlanComplete:         true,
		SaveCompatibility:            "not_applicable",
	}
}

func TestFullReplacementRequiresCompleteCoverageAndMigration(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipFullRewrite,
		Migration:     completeMigration(),
	}
	decision, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if decision.State != DecisionReplaceFull || decision.ExecutionAuthorized || decision.DeletionAuthorized {
		t.Fatalf("unexpected full replacement decision: %+v", decision)
	}
}

func TestPartialFeatureCoverageCannotMasqueradeAsFullReplacement(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipFullRewrite,
		Migration:     completeMigration(),
	}
	input.Candidate.Features = []string{"feature-a"}
	decision, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if decision.State != DecisionReplacePartialWithCompanions || len(decision.MissingFeatures) != 1 || decision.MissingFeatures[0] != "feature-b" {
		t.Fatalf("expected partial replacement with explicit missing feature, got %+v", decision)
	}
}

func TestReviewedFeatureRemovalCanPermitReplacement(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipDirectSuccessor,
		Migration:     completeMigration(),
	}
	input.Candidate.Features = []string{"feature-a"}
	input.Migration.ReviewedRemovedFeatures = []string{"feature-b"}
	decision, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if decision.State != DecisionReplaceFull || len(decision.MissingFeatures) != 0 {
		t.Fatalf("expected reviewed deliberate feature removal to remain complete, got %+v", decision)
	}
}

func TestSaveRiskBlocksReplacement(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipDirectSuccessor,
		Migration:     completeMigration(),
	}
	input.Current.SaveDataKinds = []string{"persistent-script-state"}
	input.Migration.SaveCompatibility = "unknown"
	decision, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if decision.State != DecisionBlockReplacementSaveRisk {
		t.Fatalf("expected save-risk block, got %+v", decision)
	}
}

func TestRequiredLegacyBaseIsRetained(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("legacy", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("patch", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipRequiredLegacyBase,
		Migration:     completeMigration(),
	}
	decision, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if decision.State != DecisionRetainRequiredLegacy {
		t.Fatalf("expected required legacy retention, got %+v", decision)
	}
}

func TestIncompleteMCMOrGeneratedOutputMigrationRetainsCurrent(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-a", "2.0", 'C'),
		Relationship:  RelationshipUpdateInPlace,
		Migration:     completeMigration(),
	}
	input.Current.MCMKeys = []string{"setting-a"}
	input.Current.GeneratedOutputs = []string{"behavior-output"}
	input.Migration.MCMMigrationComplete = false
	input.Migration.GeneratedOutputsRegenerated = false
	decision, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if decision.State != DecisionRetainUntilMigrationValidated {
		t.Fatalf("expected migration gate retention, got %+v", decision)
	}
}

func TestAmbiguousRelationshipFailsClosed(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipUnknownAmbiguous,
		Migration:     completeMigration(),
	}
	decision, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if decision.State != DecisionBlockReplacementAmbiguous {
		t.Fatalf("expected ambiguous replacement block, got %+v", decision)
	}
}

func TestPublicationDateOrNameAloneCannotAuthorizeReplacement(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old-named-mod", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new-shiny-replacement", "lineage-b", "99.0", 'C'),
		Relationship:  RelationshipUnknownAmbiguous,
		Migration:     completeMigration(),
	}
	decision, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if decision.State != DecisionBlockReplacementAmbiguous {
		t.Fatalf("newer-looking candidate must not be auto-authorized: %+v", decision)
	}
}
