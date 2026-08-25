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

func TestLifecycleDecisionIdentityBindsEverySafetyAuthorizationFlag(t *testing.T) {
	base := Decision{
		SchemaVersion:          DecisionSchemaVersion,
		State:                  DecisionKeepCurrent,
		Relationship:           RelationshipOptionalAlternative,
		CurrentContentSHA256:   testSHA('A'),
		CandidateContentSHA256: testSHA('B'),
		InputSHA256:            testSHA('C'),
	}
	baseline := decisionIdentity(base)
	mutations := []struct {
		name  string
		apply func(*Decision)
	}{
		{name: "execution", apply: func(decision *Decision) { decision.ExecutionAuthorized = true }},
		{name: "deletion", apply: func(decision *Decision) { decision.DeletionAuthorized = true }},
		{name: "activation", apply: func(decision *Decision) { decision.ModActivationAuthorized = true }},
		{name: "load-order apply", apply: func(decision *Decision) { decision.LoadOrderApplyAuthorized = true }},
		{name: "formal-profile write", apply: func(decision *Decision) { decision.FormalProfileWriteAllowed = true }},
	}
	for _, mutation := range mutations {
		t.Run(mutation.name, func(t *testing.T) {
			changed := base
			mutation.apply(&changed)
			if decisionIdentity(changed) == baseline {
				t.Fatalf("%s authorization drift did not invalidate decision identity", mutation.name)
			}
		})
	}
}

func TestLifecycleValidationOrderIsDeterministic(t *testing.T) {
	state := baseState("old", "lineage-a", "1.0", 'B')
	state.ID = ""
	state.LineageID = ""
	const expected = "current id is empty, oversized, or non-canonical"
	for attempt := 0; attempt < 256; attempt++ {
		err := validateModState("current", state)
		if err == nil || err.Error() != expected {
			t.Fatalf("validation order drifted on attempt %d: got %v, want %q", attempt, err, expected)
		}
	}
}

func TestLifecycleCanonicalIdentityRejectsControlCharacters(t *testing.T) {
	controls := []struct {
		name  string
		value string
	}{
		{name: "nul", value: "file" + string(rune(0)) + "id"},
		{name: "escape", value: "file" + string(rune(0x1b)) + "id"},
		{name: "delete", value: "file" + string(rune(0x7f)) + "id"},
		{name: "next-line", value: "file" + string(rune(0x85)) + "id"},
	}
	for _, control := range controls {
		t.Run(control.name, func(t *testing.T) {
			input := Input{
				SchemaVersion: InputSchemaVersion,
				Current:       baseState("old", "lineage-a", "1.0", 'B'),
				Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
				Relationship:  RelationshipDirectSuccessor,
				Migration:     completeMigration(),
			}
			input.Candidate.ProviderFileID = control.value
			if _, err := Evaluate(input); err == nil || !strings.Contains(err.Error(), "non-canonical") {
				t.Fatalf("expected control-character rejection, got %v", err)
			}
		})
	}
}

func TestOptionalLifecycleEvidenceSHAFieldsRejectMalformedValues(t *testing.T) {
	mutations := []struct {
		name  string
		apply func(*MigrationEvidence)
	}{
		{name: "lineage_evidence_sha256", apply: func(migration *MigrationEvidence) { migration.LineageEvidenceSHA256 = "not-a-sha" }},
		{name: "version_evidence_sha256", apply: func(migration *MigrationEvidence) { migration.VersionEvidenceSHA256 = "not-a-sha" }},
		{name: "compatibility_evidence_sha256", apply: func(migration *MigrationEvidence) { migration.CompatibilityEvidenceSHA256 = "not-a-sha" }},
	}
	for _, mutation := range mutations {
		t.Run(mutation.name, func(t *testing.T) {
			input := Input{
				SchemaVersion: InputSchemaVersion,
				Current:       baseState("old", "lineage-a", "1.0", 'B'),
				Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
				Relationship:  RelationshipOptionalAlternative,
				Migration:     completeMigration(),
			}
			mutation.apply(&input.Migration)
			if _, err := Evaluate(input); err == nil || !strings.Contains(err.Error(), mutation.name) {
				t.Fatalf("expected malformed optional evidence rejection for %s, got %v", mutation.name, err)
			}
		})
	}
}
