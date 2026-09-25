package localizationcoverage

import (
	"bytes"
	"os"
	"testing"
)

func TestAliasGlobalTokenMultiset(t *testing.T) {
	cases := []struct {
		name   string
		source string
		target string
		want   bool
	}{
		{"dropped alias", "Hello <Alias=Player>, world", "Hello, world", false},
		{"renamed global", "count <Global=Count>", "count <Global=Other>", false},
		{"duplicated alias reduced to one", "Hi <Alias=Player> and <Alias=Player>", "Hi <Alias=Player>", false},
		{"introduced alias", "Hello world", "Hello <Alias=Player> world", false},
		{"alias prefix lowercased", "Hello <Alias=Player>", "Hello <alias=Player>", false},
		{"ascii angles to fullwidth", "Hello <Alias=Player>", "Hello ＜Alias=Player＞", false},
		{"alias and global reordered", "Hello <Alias=Player>, count <Global=Count>", "count <Global=Count>, <Alias=Player> hello", true},
		{"duplicate alias counts preserved", "Hi <Alias=Player> and <Alias=Player>", "Bye <Alias=Player> and <Alias=Player>", true},
		{"ordinary comparisons translated", "Rate < 5 > 2, 50%", "評分 < 5 > 2，50%", true},
		{"token free strings", "plain text", "純文字", true},
		{"exact identical alias and global", "Hello <Alias=Player>, count <Global=Count>", "Hello <Alias=Player>, count <Global=Count>", true},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			if got := preservesAliasGlobalTokens(tc.source, tc.target); got != tc.want {
				t.Errorf("preservesAliasGlobalTokens(%q, %q) = %v, want %v", tc.source, tc.target, got, tc.want)
			}
		})
	}
}

func TestValidateAliasGlobalAcceptsReordering(t *testing.T) {
	policyBytes, err := os.ReadFile(canonicalPolicyPath)
	if err != nil {
		t.Fatalf("read canonical policy: %v", err)
	}
	inventory := validInventory()
	inventory.Entries[0].SourceText = "Hello <Alias=Player>, count <Global=Count>"
	inventoryBytes := mustJSON(t, inventory)
	coverage := validCoverage(t, inventoryBytes, inventory)
	coverage.Entries[0].TargetText = "<Global=Count> 個，<Alias=Player> 您好"
	coverageBytes := mustJSON(t, coverage)

	snapPolicy := append([]byte(nil), policyBytes...)
	snapInventory := append([]byte(nil), inventoryBytes...)
	snapCoverage := append([]byte(nil), coverageBytes...)

	report, err := Validate(policyBytes, inventoryBytes, coverageBytes)

	if err != nil {
		t.Errorf("expected reordered alias/global tokens to be accepted, got err %v", err)
	}
	if report != (Report{Total: 10, Translated: 10}) {
		t.Errorf("expected report {Total:10 Translated:10}, got %+v", report)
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
