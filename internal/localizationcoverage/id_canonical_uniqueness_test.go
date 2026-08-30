package localizationcoverage

import (
	"strings"
	"testing"
)

func TestValidateRejectsNonCanonicalInventoryID(t *testing.T) {
	policyBytes, _, _, inventory, _ := validInputs(t)
	inventory.Entries[0].ID = " " + inventory.Entries[0].ID + " "
	inventoryBytes := mustJSON(t, inventory)
	coverage := validCoverage(t, inventoryBytes, inventory)

	_, err := Validate(policyBytes, inventoryBytes, mustJSON(t, coverage))
	if err == nil || !strings.Contains(err.Error(), "non-canonical surrounding whitespace") {
		t.Fatalf("expected non-canonical inventory ID rejection, got %v", err)
	}
}

func TestValidateRejectsCaseEquivalentInventoryIDs(t *testing.T) {
	policyBytes, _, _, inventory, _ := validInputs(t)
	inventory.Entries[1].ID = strings.ToUpper(inventory.Entries[0].ID)
	inventoryBytes := mustJSON(t, inventory)
	coverage := validCoverage(t, inventoryBytes, inventory)

	_, err := Validate(policyBytes, inventoryBytes, mustJSON(t, coverage))
	if err == nil || !strings.Contains(err.Error(), "case-fold-equivalent inventory ids") {
		t.Fatalf("expected case-fold-equivalent inventory ID rejection, got %v", err)
	}
}

func TestValidateRejectsNonCanonicalCoverageID(t *testing.T) {
	policyBytes, inventoryBytes, _, inventory, coverage := validInputs(t)
	coverage.Entries[0].ID = " " + inventory.Entries[0].ID + " "

	_, err := Validate(policyBytes, inventoryBytes, mustJSON(t, coverage))
	if err == nil || !strings.Contains(err.Error(), "non-canonical surrounding whitespace") {
		t.Fatalf("expected non-canonical coverage ID rejection, got %v", err)
	}
}
