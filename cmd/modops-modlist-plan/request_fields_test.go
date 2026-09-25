package main

import (
	"encoding/json"
	"errors"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/modlistplanner"
)

func TestRejectMissingOrNullRequestBudgets(t *testing.T) {
	for _, field := range []string{"full_plugin_budget", "light_plugin_budget"} {
		for _, action := range []string{"missing", "null"} {
			t.Run(field+"/"+action, func(t *testing.T) {
				hardware, catalog, request := planInputFixture(t)
				var fields map[string]json.RawMessage
				if err := json.Unmarshal(request, &fields); err != nil {
					t.Fatal(err)
				}
				if action == "missing" {
					delete(fields, field)
				} else {
					fields[field] = json.RawMessage("null")
				}
				changed, err := json.Marshal(fields)
				if err != nil {
					t.Fatal(err)
				}
				proposal, err := buildProposal(hardware, catalog, changed)
				if err == nil || !strings.Contains(err.Error(), field) || !strings.Contains(err.Error(), "required field") {
					t.Fatalf("expected required-field error for %s, got %v", field, err)
				}
				if !reflect.DeepEqual(proposal, modlistplanner.Proposal{}) {
					t.Fatal("invalid request returned usable proposal")
				}
			})
		}
	}
}

func TestRequiredRequestBudgetsAllowExplicitZero(t *testing.T) {
	if err := validateRequestFields([]byte(`{"full_plugin_budget":0,"light_plugin_budget":0}`)); err != nil {
		t.Fatal(err)
	}
}

func TestRequiredRequestBudgetFieldsMalformedJSON(t *testing.T) {
	if err := validateRequestFields([]byte("{")); err == nil {
		t.Fatal("malformed request accepted")
	}
}

func TestProposalAllowsExplicitZeroLightBudget(t *testing.T) {
	hardware, catalog, request := planInputFixture(t)
	var fields map[string]json.RawMessage
	if err := json.Unmarshal(request, &fields); err != nil {
		t.Fatal(err)
	}
	fields["light_plugin_budget"] = json.RawMessage("0")
	fields["target_enabled_mods"] = json.RawMessage("2")
	changed, err := json.Marshal(fields)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := buildProposal(hardware, catalog, changed); err != nil {
		t.Fatal(err)
	}
}

func TestProposalPreservesZeroBudgetFeasibilityChecks(t *testing.T) {
	hardware, catalog, request := planInputFixture(t)
	var fields map[string]json.RawMessage
	if err := json.Unmarshal(request, &fields); err != nil {
		t.Fatal(err)
	}
	fields["light_plugin_budget"] = json.RawMessage("0")
	changed, err := json.Marshal(fields)
	if err != nil {
		t.Fatal(err)
	}
	proposal, err := buildProposal(hardware, catalog, changed)
	if err == nil || !errors.Is(err, modlistplanner.ErrPlanInfeasible) {
		t.Fatalf("expected infeasible plan error, got %v", err)
	}
	if !reflect.DeepEqual(proposal, modlistplanner.Proposal{}) {
		t.Fatal("infeasible request returned usable proposal")
	}
}
