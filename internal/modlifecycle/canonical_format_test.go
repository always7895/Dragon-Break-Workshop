package modlifecycle

import (
	"strings"
	"testing"
)

func TestLifecycleCanonicalIdentityRejectsUnicodeFormatCharacters(t *testing.T) {
	formats := []struct {
		name  string
		value rune
	}{
		{name: "zero-width-space", value: 0x200b},
		{name: "right-to-left-override", value: 0x202e},
		{name: "left-to-right-isolate", value: 0x2066},
		{name: "byte-order-mark", value: 0xfeff},
	}

	for _, format := range formats {
		t.Run(format.name, func(t *testing.T) {
			input := Input{
				SchemaVersion: InputSchemaVersion,
				Current:       baseState("old", "lineage-a", "1.0", 'B'),
				Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
				Relationship:  RelationshipDirectSuccessor,
				Migration:     completeMigration(),
			}
			input.Candidate.ProviderFileID = "file" + string(format.value) + "id"
			if _, err := Evaluate(input); err == nil || !strings.Contains(err.Error(), "non-canonical") {
				t.Fatalf("expected Unicode format-character rejection, got %v", err)
			}
		})
	}
}

func TestLifecycleCanonicalIdentityRejectsOpaqueFileURI(t *testing.T) {
	input := Input{
		SchemaVersion: InputSchemaVersion,
		Current:       baseState("old", "lineage-a", "1.0", 'B'),
		Candidate:     baseState("new", "lineage-b", "2.0", 'C'),
		Relationship:  RelationshipDirectSuccessor,
		Migration:     completeMigration(),
	}
	input.Candidate.ProviderFileID = "file:C:/redacted/file"
	if _, err := Evaluate(input); err == nil || !strings.Contains(err.Error(), "non-canonical") {
		t.Fatalf("expected opaque file-URI rejection, got %v", err)
	}
}
