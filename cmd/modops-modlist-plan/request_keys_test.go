package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"reflect"
	"skyrimmodops/supervisor/internal/modlistplanner"
	"strings"
	"testing"
)

func TestPlanRequestRejectsNonCanonicalKeys(t *testing.T) {
	for _, field := range []struct{ canonical, alias string }{
		{"mode", "Mode"}, {"schema_version", "SCHEMA_VERSION"},
		{"target_enabled_mods", "TARGET_ENABLED_MODS"}, {"minimum_enabled_mods", "MINIMUM_ENABLED_MODS"},
		{"target_enabled_mods", "target_enabled_modſ"}, {"minimum_enabled_mods", "minimum_enabled_modſ"},
	} {
		t.Run(field.alias, func(t *testing.T) {
			h, c, r := planInputFixture(t)
			r = rewriteCountRequest(t, r, func(fields map[string]json.RawMessage) {
				value, ok := fields[field.canonical]
				if !ok {
					value = json.RawMessage("1")
				}
				delete(fields, field.canonical)
				fields[field.alias] = value
			})
			proposal, err := buildProposal(h, c, r)
			if err == nil || !strings.Contains(err.Error(), "non-canonical plan request field") {
				t.Fatalf("alias %s not rejected by canonical check: %v", field.alias, err)
			}
			if !reflect.DeepEqual(proposal, modlistplanner.Proposal{}) {
				t.Fatal("alias returned usable proposal")
			}
		})
	}
}

func TestCanonicalEscapedRequestKeyBindsRawBytes(t *testing.T) {
	h, c, r := planInputFixture(t)
	original, err := buildProposal(h, c, r)
	if err != nil {
		t.Fatal(err)
	}
	escaped := bytes.Replace(r, []byte(`"mode"`), []byte(`"mo\u0064e"`), 1)
	if bytes.Equal(escaped, r) {
		t.Fatal("fixture key not replaced")
	}
	before := bytes.Clone(escaped)
	proposal, err := buildProposal(h, c, escaped)
	if err != nil {
		t.Fatal(err)
	}
	sum := sha256.Sum256(escaped)
	if proposal.RequestSHA != strings.ToUpper(hex.EncodeToString(sum[:])) || proposal.RequestSHA == original.RequestSHA {
		t.Fatal("escaped bytes lost their exact input hash")
	}
	proposal.RequestSHA = original.RequestSHA
	if !reflect.DeepEqual(proposal, original) {
		t.Fatal("legal JSON escape changed proposal semantics")
	}
	if !bytes.Equal(before, escaped) {
		t.Fatal("input mutated")
	}
}

func TestRequestCanonicalKeyErrorDeterministic(t *testing.T) {
	for _, tc := range []struct{ name, fields string }{
		{"forward", `"Mode":"USER_SCALE","SCHEMA_VERSION":"modops.modlist-plan-request.v1"`},
		{"reverse", `"SCHEMA_VERSION":"modops.modlist-plan-request.v1","Mode":"USER_SCALE"`},
	} {
		t.Run(tc.name, func(t *testing.T) {
			data := []byte(`{"full_plugin_budget":0,"light_plugin_budget":0,` + tc.fields + `}`)
			err := validateRequestFields(data)
			if err == nil || err.Error() != `non-canonical plan request field "Mode"` {
				t.Fatalf("unexpected ordered diagnostic: %v", err)
			}
		})
	}
}

func TestCanonicalRequestFieldsMatchSchema(t *testing.T) {
	raw, err := os.ReadFile("../../schemas/event97-modlist-plan-request.schema.json")
	if err != nil {
		t.Fatal(err)
	}
	var schema struct {
		Properties           map[string]json.RawMessage `json:"properties"`
		AdditionalProperties *bool                      `json:"additionalProperties"`
	}
	if err := json.Unmarshal(raw, &schema); err != nil {
		t.Fatal(err)
	}
	fields := map[string]json.RawMessage{
		"schema_version": json.RawMessage(`"modops.modlist-plan-request.v1"`), "mode": json.RawMessage(`"USER_SCALE"`),
		"target_enabled_mods": json.RawMessage("1"), "minimum_enabled_mods": json.RawMessage("0"),
		"full_plugin_budget": json.RawMessage("0"), "light_plugin_budget": json.RawMessage("0"),
	}
	if schema.AdditionalProperties == nil || *schema.AdditionalProperties || len(schema.Properties) != len(fields) {
		t.Fatal("request schema key policy changed; review guard")
	}
	for key := range schema.Properties {
		if _, ok := fields[key]; !ok {
			t.Fatalf("unreviewed schema key %s", key)
		}
	}
	encoded, err := json.Marshal(fields)
	if err != nil {
		t.Fatal(err)
	}
	if err := validateRequestFields(encoded); err != nil {
		t.Fatal(err)
	}
}
