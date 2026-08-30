package modlifecycle

import (
	"strings"
	"testing"
)

func TestPartialReplacementRequiresExactCompanionFeatureCoverage(t *testing.T) {
	base := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipPartialReplacement,
		Migration:     completeMigration(),
	}
	base.Candidate.Features = []string{"feature-a"}
	base.Migration.CompanionIDs = []string{"companion-feature-b"}
	base.Migration.CompanionCoverageComplete = true

	t.Run("arbitrary companion id no longer satisfies coverage", func(t *testing.T) {
		_, err := Evaluate(base)
		if err == nil || !strings.Contains(err.Error(), "coverage count") {
			t.Fatalf("expected missing exact coverage rejection, got %v", err)
		}
	})

	valid := base
	valid.Migration.CompanionFeatureCoverage = []CompanionFeatureCoverage{{
		Feature: "feature-b", CompanionID: "companion-feature-b",
	}}
	decision, err := Evaluate(valid)
	if err != nil {
		t.Fatal(err)
	}
	if decision.State != DecisionReplacePartialWithCompanions {
		t.Fatalf("expected exact companion coverage to qualify partial replacement, got %+v", decision)
	}

	tests := []struct {
		name    string
		mutate  func(*Input)
		wantErr string
	}{
		{name: "wrong feature", mutate: func(input *Input) {
			input.Migration.CompanionFeatureCoverage[0].Feature = "feature-a"
		}, wantErr: "exactly and canonically cover"},
		{name: "unlisted companion", mutate: func(input *Input) {
			input.Migration.CompanionFeatureCoverage[0].CompanionID = "unlisted"
		}, wantErr: "unlisted companion"},
		{name: "unused extra companion", mutate: func(input *Input) {
			input.Migration.CompanionIDs = []string{"companion-feature-b", "irrelevant-extra"}
		}, wantErr: "not bound to any missing feature"},
		{name: "coverage without complete claim", mutate: func(input *Input) {
			input.Migration.CompanionCoverageComplete = false
		}, wantErr: "without a complete coverage claim"},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			input := valid
			input.Migration.CompanionIDs = append([]string(nil), valid.Migration.CompanionIDs...)
			input.Migration.CompanionFeatureCoverage = append([]CompanionFeatureCoverage(nil), valid.Migration.CompanionFeatureCoverage...)
			test.mutate(&input)
			_, err := Evaluate(input)
			if err == nil || !strings.Contains(err.Error(), test.wantErr) {
				t.Fatalf("expected %q rejection, got %v", test.wantErr, err)
			}
		})
	}
}

func TestCompanionFeatureAssignmentIsBoundIntoLifecycleIdentity(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipPartialReplacement,
		Migration:     completeMigration(),
	}
	input.Candidate.Features = nil
	input.Migration.CompanionIDs = []string{"companion-one", "companion-two"}
	input.Migration.CompanionCoverageComplete = true
	input.Migration.CompanionFeatureCoverage = []CompanionFeatureCoverage{
		{Feature: "feature-a", CompanionID: "companion-one"},
		{Feature: "feature-b", CompanionID: "companion-two"},
	}
	first, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	input.Migration.CompanionFeatureCoverage = []CompanionFeatureCoverage{
		{Feature: "feature-a", CompanionID: "companion-two"},
		{Feature: "feature-b", CompanionID: "companion-one"},
	}
	second, err := Evaluate(input)
	if err != nil {
		t.Fatal(err)
	}
	if first.InputSHA256 == second.InputSHA256 || first.DecisionSHA256 == second.DecisionSHA256 {
		t.Fatal("companion feature assignment drift did not invalidate lifecycle identities")
	}
}
