package modlifecycle

import (
	"strings"
	"testing"
)

func TestIdenticalContentAcrossDifferentIDsRequiresRepackRelationship(t *testing.T) {
	current := baseState("old", "lineage-a", "1.0", 'B')
	candidate := baseState("new", "lineage-a", "2.0", 'C')
	candidate.ContentSHA256 = current.ContentSHA256
	input := Input{SchemaVersion: InputSchemaVersion, Current: current, Candidate: candidate, Relationship: RelationshipUpdateInPlace, Migration: completeMigration()}
	_, err := Evaluate(input)
	if err == nil || !strings.Contains(err.Error(), "BYTE_IDENTICAL_REPACK") {
		t.Fatalf("expected identical-content relationship rejection, got %v", err)
	}
}

func TestUpdateRequiresSameLineageAndVerifiedVersionEvidence(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipUpdateInPlace,
		Migration:     completeMigration(),
	}
	_, err := Evaluate(input)
	if err == nil || !strings.Contains(err.Error(), "identical lineage") {
		t.Fatalf("expected cross-lineage update rejection, got %v", err)
	}
	input.Candidate.LineageID = input.Current.LineageID
	input.Migration.CandidateVersionVerifiedNewer = false
	_, err = Evaluate(input)
	if err == nil || !strings.Contains(err.Error(), "newer-version evidence") {
		t.Fatalf("expected version-evidence rejection, got %v", err)
	}
}

func TestStaleMaintenanceEvidenceRetainsCurrent(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipDirectSuccessor,
		Migration:     completeMigration(),
	}
	input.Migration.MaintenanceEvidenceCurrent = false
	decision, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if decision.State != DecisionRetainUntilMigrationValidated {
		t.Fatalf("expected stale-maintenance retention, got %+v", decision)
	}
}

func TestInputIdentityBindsProviderAndMigrationMetadata(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipDirectSuccessor,
		Migration:     completeMigration(),
	}
	first, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	input.Candidate.ProviderFileID = "file-201"
	second, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if first.InputSHA256 == second.InputSHA256 || first.DecisionSHA256 == second.DecisionSHA256 {
		t.Fatalf("provider metadata drift did not invalidate lifecycle identities")
	}
}

func TestCanaryAndFreezeEvidenceAdvanceOnlyMetadataState(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipDirectSuccessor,
		Migration:     completeMigration(),
	}
	input.Migration.CanaryQualified = true
	input.Migration.CanaryEvidenceSHA256 = testSHA('2')
	input.Migration.RollbackQualified = true
	input.Migration.RollbackEvidenceSHA256 = testSHA('3')
	decision, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if decision.State != DecisionDeprecateAfterCanaryPass || decision.DeletionAuthorized {
		t.Fatalf("expected non-destructive post-canary deprecation metadata, got %+v", decision)
	}
	input.Migration.ModsetFreezeQualified = true
	input.Migration.ModsetFreezeEvidenceSHA256 = testSHA('4')
	input.Migration.CleanupEvidenceComplete = true
	input.Migration.CleanupEvidenceSHA256 = testSHA('5')
	decision, err = Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if decision.State != DecisionCleanupCandidateAfterFreeze || decision.DeletionAuthorized {
		t.Fatalf("expected cleanup candidate metadata without deletion authority, got %+v", decision)
	}
}

func TestSaveCompatibilityNotApplicableRejectedWhenCurrentHasSaveData(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipDirectSuccessor,
		Migration:     completeMigration(),
	}
	input.Current.SaveDataKinds = []string{"persistent-script-state"}
	input.Migration.SaveCompatibility = "not_applicable"
	if _, err := Evaluate(input); err == nil || !strings.Contains(err.Error(), "cannot be not_applicable") {
		t.Fatalf("expected save applicability mismatch rejection, got %v", err)
	}
}

func TestCompanionIdentityCannotRepeatCurrentOrCandidate(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipPartialReplacement,
		Migration:     completeMigration(),
	}
	input.Migration.CompanionCoverageComplete = true
	input.Migration.CompanionIDs = []string{"new"}
	if _, err := Evaluate(input); err == nil || !strings.Contains(err.Error(), "may not repeat") {
		t.Fatalf("expected companion identity rejection, got %v", err)
	}
}

func TestLocalAbsoluteIdentityIsRejected(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipDirectSuccessor,
		Migration:     completeMigration(),
	}
	separator := string([]byte{92})
	input.Candidate.ProviderFileID = string([]byte{67, 58, 92}) + "redacted" + separator + "file"
	if _, err := Evaluate(input); err == nil || !strings.Contains(err.Error(), "non-canonical") {
		t.Fatalf("expected local absolute identity rejection, got %v", err)
	}
}

func TestURLLikeIdentityIsRejected(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipDirectSuccessor,
		Migration:     completeMigration(),
	}
	input.Candidate.ProviderFileID = "scheme" + string([]byte{58, 47, 47}) + "redacted"
	if _, err := Evaluate(input); err == nil || !strings.Contains(err.Error(), "non-canonical") {
		t.Fatalf("expected URL-like identity rejection, got %v", err)
	}
}

func TestQualificationEvidenceCannotExistWithoutMatchingState(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipDirectSuccessor,
		Migration:     completeMigration(),
	}
	input.Migration.CanaryEvidenceSHA256 = testSHA('E')
	if _, err := Evaluate(input); err == nil || !strings.Contains(err.Error(), "present together") {
		t.Fatalf("expected unpaired qualification evidence rejection, got %v", err)
	}
}
