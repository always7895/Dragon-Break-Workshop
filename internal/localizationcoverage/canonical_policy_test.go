package localizationcoverage

import (
	"bytes"
	"encoding/json"
	"os"
	"strings"
	"testing"
)

const canonicalPolicyPath = "../../config/event95-zh-tw-localization-policy.json"

func TestValidateCanonicalRepositoryPolicy(t *testing.T) {
	policyBytes, err := os.ReadFile(canonicalPolicyPath)
	if err != nil {
		t.Fatalf("read canonical repository policy: %v", err)
	}
	_, inventoryBytes, coverageBytes, _, _ := validInputs(t)

	policySnapshot := append([]byte(nil), policyBytes...)
	inventorySnapshot := append([]byte(nil), inventoryBytes...)
	coverageSnapshot := append([]byte(nil), coverageBytes...)

	report, err := Validate(policyBytes, inventoryBytes, coverageBytes)
	if err != nil {
		t.Fatalf("canonical repository policy must validate unmodified: %v", err)
	}
	if report != (Report{Total: 10, Translated: 10, ApprovedPreserve: 0}) {
		t.Fatalf("unexpected report: %+v", report)
	}
	if !bytes.Equal(policyBytes, policySnapshot) {
		t.Fatal("Validate mutated the policy input slice")
	}
	if !bytes.Equal(inventoryBytes, inventorySnapshot) {
		t.Fatal("Validate mutated the inventory input slice")
	}
	if !bytes.Equal(coverageBytes, coverageSnapshot) {
		t.Fatal("Validate mutated the coverage input slice")
	}
}

func TestCanonicalRepositoryPolicyStillRejectsUnknownFields(t *testing.T) {
	raw, err := os.ReadFile(canonicalPolicyPath)
	if err != nil {
		t.Fatalf("read canonical repository policy: %v", err)
	}
	originalSnapshot := append([]byte(nil), raw...)

	mutated := append([]byte(nil), raw...)
	closing := bytes.LastIndex(mutated, []byte("}"))
	if closing < 0 {
		t.Fatal("canonical policy clone has no final closing brace")
	}
	mutated = append(append(append([]byte(nil), raw[:closing]...), []byte(`, "unreviewed_metadata": true}`)...), raw[closing+1:]...)
	if bytes.Equal(mutated, raw) || !strings.Contains(string(mutated), `"unreviewed_metadata": true`) {
		t.Fatal("unknown-field mutation was not constructed on the clone")
	}

	report, err := Validate(mutated, nil, nil)
	if err == nil || !strings.Contains(err.Error(), `unknown field "unreviewed_metadata"`) {
		t.Fatalf("expected unknown-field decode rejection, got %v", err)
	}
	if report != (Report{}) {
		t.Fatalf("expected zero report on decode failure, got %+v", report)
	}
	if !bytes.Equal(raw, originalSnapshot) {
		t.Fatal("original canonical policy bytes were modified; the file must never be written")
	}
}

func TestCanonicalPolicyMetadataTypes(t *testing.T) {
	cases := []struct {
		name  string
		field string
		value string
	}{
		{name: "target_language_name number", field: "target_language_name", value: `42`},
		{name: "player_visible_scope string", field: "player_visible_scope", value: `"not-a-valid-scope"`},
		{name: "non_player_visible_exemptions number array", field: "non_player_visible_exemptions", value: `[42]`},
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			raw, err := os.ReadFile(canonicalPolicyPath)
			if err != nil {
				t.Fatalf("read canonical policy: %v", err)
			}

			var policyMap map[string]json.RawMessage
			if err := json.Unmarshal(raw, &policyMap); err != nil {
				t.Fatalf("unmarshal canonical policy: %v", err)
			}
			policyMap[tc.field] = json.RawMessage(tc.value)

			mutated, err := json.Marshal(policyMap)
			if err != nil {
				t.Fatalf("marshal mutated policy: %v", err)
			}

			report, err := Validate(mutated, nil, nil)
			if err == nil {
				t.Fatalf("expected decode failure for field %s, got nil error", tc.field)
			}
			if !strings.Contains(err.Error(), "decode policy:") || !strings.Contains(err.Error(), "cannot unmarshal") {
				t.Fatalf("expected 'decode policy:' and 'cannot unmarshal' in error for field %s, got %v", tc.field, err)
			}
			if report != (Report{}) {
				t.Fatalf("expected zero report on decode failure, got %+v", report)
			}
		})
	}
}

func TestCanonicalPolicyMetadataCannotAuthorizeRuntime(t *testing.T) {
	raw, err := os.ReadFile(canonicalPolicyPath)
	if err != nil {
		t.Fatalf("read canonical policy: %v", err)
	}

	var policyMap map[string]json.RawMessage
	if err := json.Unmarshal(raw, &policyMap); err != nil {
		t.Fatalf("unmarshal canonical policy: %v", err)
	}
	policyMap["game_language_setting_mutation_authorized"] = json.RawMessage(`true`)

	mutated, err := json.Marshal(policyMap)
	if err != nil {
		t.Fatalf("marshal mutated policy: %v", err)
	}

	report, err := Validate(mutated, nil, nil)
	if err == nil || !strings.Contains(err.Error(), "policy: game language setting mutation must remain unauthorized") {
		t.Fatalf("expected specific policy authority rejection, got %v", err)
	}
	if report != (Report{}) {
		t.Fatalf("expected zero report on validation failure, got %+v", report)
	}
}
