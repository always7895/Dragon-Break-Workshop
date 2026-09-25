package main

import (
	"encoding/json"
	"reflect"
	"skyrimmodops/supervisor/internal/modlistplanner"
	"strings"
	"testing"
)

func TestOptionalRequestCountAliasNull(t *testing.T) {
	for _, field := range []struct{ alias, canonical string }{
		{"TARGET_ENABLED_MODS", "target_enabled_mods"},
		{"minimum_enabled_modſ", "minimum_enabled_mods"},
	} {
		t.Run(field.alias, func(t *testing.T) {
			data := []byte(`{"full_plugin_budget":0,"light_plugin_budget":0,"` + field.alias + `":null}`)
			err := validateRequestFields(data)
			if err == nil || !strings.Contains(err.Error(), field.canonical) {
				t.Fatalf("expected canonical null error, got %v", err)
			}
		})
	}
}

func TestPlanRequestCountAliasNullBeforePlanning(t *testing.T) {
	for _, mode := range []string{"INITIAL", "USER_SCALE"} {
		for _, field := range []struct{ alias, canonical string }{
			{"TARGET_ENABLED_MODS", "target_enabled_mods"},
			{"minimum_enabled_modſ", "minimum_enabled_mods"},
		} {
			t.Run(mode+"/"+field.alias, func(t *testing.T) {
				hardware, catalog, request := planInputFixture(t)
				request = rewriteCountRequest(t, request, func(fields map[string]json.RawMessage) {
					fields["mode"] = json.RawMessage(`"` + mode + `"`)
					delete(fields, field.canonical)
					fields[field.alias] = json.RawMessage("null")
				})
				proposal, err := buildProposal(hardware, catalog, request)
				if err == nil || !strings.Contains(err.Error(), field.canonical) || !strings.Contains(err.Error(), "must not be null") {
					t.Fatalf("expected canonical null error, got %v", err)
				}
				if !reflect.DeepEqual(proposal, modlistplanner.Proposal{}) {
					t.Fatal("alias null returned usable proposal")
				}
			})
		}
	}
}
