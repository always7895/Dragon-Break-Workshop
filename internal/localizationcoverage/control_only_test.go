package localizationcoverage

import (
	"bytes"
	"os"
	"testing"
)

func TestValidateRejectsNULOnlyTranslation(t *testing.T) {
	policyBytes, err := os.ReadFile(canonicalPolicyPath)
	if err != nil {
		t.Fatalf("read canonical policy: %v", err)
	}
	inventory := validInventory()
	inventory.Entries[0].SourceText = "Hello"
	inventoryBytes := mustJSON(t, inventory)
	coverage := validCoverage(t, inventoryBytes, inventory)
	coverage.Entries[0].TargetText = string(rune(0))
	coverageBytes := mustJSON(t, coverage)

	snapPolicy := append([]byte(nil), policyBytes...)
	snapInventory := append([]byte(nil), inventoryBytes...)
	snapCoverage := append([]byte(nil), coverageBytes...)

	report, err := Validate(policyBytes, inventoryBytes, coverageBytes)

	if err == nil {
		t.Errorf("expected NUL-only translated target to be rejected, got report %+v", report)
	}
	if report != (Report{}) {
		t.Errorf("expected zero report, got %+v", report)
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
}
