package localizationcoverage

import (
	"bytes"
	"os"
	"testing"
)

func TestValidateControlOnlyTranslationControls(t *testing.T) {
	policyBytes, err := os.ReadFile(canonicalPolicyPath)
	if err != nil {
		t.Fatalf("read canonical policy: %v", err)
	}

	rows := []struct {
		name     string
		target   string
		reject   bool
		preserve bool
	}{
		{"cf-only", string(rune(0x200B)), true, false},
		{"esc-only", string(rune(27)), true, false},
		{"mixed", string([]rune{' ', 9, 0, 0x200B, 10}), true, false},
		{"chinese-embedded-format", "繁體" + string(rune(0x200B)) + "中文", false, false},
		{"approved-preserve-format-only", string(rune(0x200B)), false, true},
	}

	for _, row := range rows {
		t.Run(row.name, func(t *testing.T) {
			inventory := validInventory()
			source := "Hello"
			if row.preserve {
				source = row.target
			}
			inventory.Entries[0].SourceText = source
			inventoryBytes := mustJSON(t, inventory)

			coverage := validCoverage(t, inventoryBytes, inventory)
			coverage.Entries[0].TargetText = row.target
			if row.preserve {
				coverage.Entries[0].TranslationStatus = "approved-preserve"
				coverage.Entries[0].PreserveReason = "reviewed formatting token"
			}
			coverageBytes := mustJSON(t, coverage)

			snapPolicy := append([]byte(nil), policyBytes...)
			snapInventory := append([]byte(nil), inventoryBytes...)
			snapCoverage := append([]byte(nil), coverageBytes...)

			report, err := Validate(policyBytes, inventoryBytes, coverageBytes)

			if row.reject {
				if err == nil {
					t.Errorf("expected rejection, got report %+v", report)
				}
				if report != (Report{}) {
					t.Errorf("expected zero report, got %+v", report)
				}
			} else {
				expected := Report{Total: 10, Translated: 10}
				if row.preserve {
					expected = Report{Total: 10, Translated: 9, ApprovedPreserve: 1}
				}
				if err != nil {
					t.Errorf("unexpected error: %v", err)
				}
				if report != expected {
					t.Errorf("expected report %+v, got %+v", expected, report)
				}
			}

			if !bytes.Equal(policyBytes, snapPolicy) {
				t.Errorf("Validate mutated policy input bytes")
			}
			if !bytes.Equal(inventoryBytes, snapInventory) {
				t.Errorf("Validate mutated inventory input bytes")
			}
			if !bytes.Equal(coverageBytes, snapCoverage) {
				t.Errorf("Validate mutated coverage input bytes")
			}
		})
	}
}
