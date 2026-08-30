package modlifecycle

import (
	"strings"
	"testing"
)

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
	if len(decision.InputSHA256) != 64 || len(decision.DecisionSHA256) != 64 {
		t.Fatalf("missing deterministic lifecycle identities: %+v", decision)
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
	if decision.State != DecisionRetainUntilMigrationValidated || len(decision.MissingFeatures) != 1 || decision.MissingFeatures[0] != "feature-b" {
		t.Fatalf("expected retained current MOD with explicit missing feature, got %+v", decision)
	}
}

func TestPartialReplacementRequiresCompanionCoverage(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipPartialReplacement,
		Migration:     completeMigration(),
	}
	input.Candidate.Features = []string{"feature-a"}
	input.Migration.CompanionIDs = []string{"companion-feature-b"}
	input.Migration.CompanionFeatureCoverage = []CompanionFeatureCoverage{{Feature: "feature-b", CompanionID: "companion-feature-b"}}
	input.Migration.CompanionCoverageComplete = true
	decision, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if decision.State != DecisionReplacePartialWithCompanions || len(decision.CompanionIDs) != 1 {
		t.Fatalf("expected evidence-bound partial replacement, got %+v", decision)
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

func TestReviewedRemovedFeatureMustBelongToCurrentOnly(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipDirectSuccessor,
		Migration:     completeMigration(),
	}
	input.Migration.ReviewedRemovedFeatures = []string{"feature-a"}
	_, err := Evaluate(input)
	if err == nil || !strings.Contains(err.Error(), "still present") {
		t.Fatalf("expected invalid reviewed-removal rejection, got %v", err)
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
	input.Migration.SaveCompatibility = "new_game_required"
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
	input.Candidate.MCMKeys = []string{"setting-a"}
	input.Candidate.GeneratedOutputs = []string{"behavior-output"}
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
