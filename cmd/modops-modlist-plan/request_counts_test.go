package main

import (
	"encoding/json"
	"reflect"
	"skyrimmodops/supervisor/internal/modlistplanner"
	"strings"
	"testing"
)

func rewriteCountRequest(t *testing.T, raw []byte, change func(map[string]json.RawMessage)) []byte {
	t.Helper()
	var fields map[string]json.RawMessage
	if err := json.Unmarshal(raw, &fields); err != nil {
		t.Fatal(err)
	}
	change(fields)
	result, err := json.Marshal(fields)
	if err != nil {
		t.Fatal(err)
	}
	return result
}

func TestOptionalRequestCountPresence(t *testing.T) {
	for _, tc := range []struct{ name, suffix, badField string }{
		{"omitted", "", ""},
		{"zero", `,"target_enabled_mods":0,"minimum_enabled_mods":0`, ""},
		{"positive", `,"target_enabled_mods":2,"minimum_enabled_mods":1`, ""},
		{"null-target", `,"target_enabled_mods": null`, "target_enabled_mods"},
		{"null-minimum", `,"minimum_enabled_mods": null`, "minimum_enabled_mods"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			err := validateRequestFields([]byte(`{"full_plugin_budget":0,"light_plugin_budget":0` + tc.suffix + `}`))
			if tc.badField == "" {
				if err != nil {
					t.Fatal(err)
				}
				return
			}
			if err == nil || !strings.Contains(err.Error(), tc.badField) {
				t.Fatalf("expected non-null error for %s, got %v", tc.badField, err)
			}
		})
	}
}

func TestPlanRequestCountNullBeforePlanning(t *testing.T) {
	for _, mode := range []string{"INITIAL", "USER_SCALE"} {
		for _, field := range []string{"target_enabled_mods", "minimum_enabled_mods"} {
			t.Run(mode+"/"+field, func(t *testing.T) {
				hardware, catalog, request := planInputFixture(t)
				request = rewriteCountRequest(t, request, func(fields map[string]json.RawMessage) {
					fields["mode"] = json.RawMessage(`"` + mode + `"`)
					fields[field] = json.RawMessage("null")
				})
				proposal, err := buildProposal(hardware, catalog, request)
				if err == nil || !strings.Contains(err.Error(), field) || !strings.Contains(err.Error(), "must not be null") {
					t.Fatalf("expected field null error, got %v", err)
				}
				if !reflect.DeepEqual(proposal, modlistplanner.Proposal{}) {
					t.Fatal("null count returned usable proposal")
				}
			})
		}
	}
}

func TestPlanRequestMinimumDefaultsPreserved(t *testing.T) {
	for _, value := range []string{"omitted", "0", "1"} {
		t.Run(value, func(t *testing.T) {
			hardware, catalog, request := planInputFixture(t)
			request = rewriteCountRequest(t, request, func(fields map[string]json.RawMessage) {
				if value == "omitted" {
					delete(fields, "minimum_enabled_mods")
				} else {
					fields["minimum_enabled_mods"] = json.RawMessage(value)
				}
			})
			if _, err := buildProposal(hardware, catalog, request); err != nil {
				t.Fatal(err)
			}
		})
	}
}

func TestPlanRequestStillRequiresUserScaleTarget(t *testing.T) {
	hardware, catalog, request := planInputFixture(t)
	request = rewriteCountRequest(t, request, func(fields map[string]json.RawMessage) { delete(fields, "target_enabled_mods") })
	proposal, err := buildProposal(hardware, catalog, request)
	if err == nil {
		t.Fatal("USER_SCALE accepted missing required target")
	}
	if !reflect.DeepEqual(proposal, modlistplanner.Proposal{}) {
		t.Fatal("missing required target returned usable proposal")
	}
}
