package modexpansion

import (
	"strings"
	"testing"
)

func TestStrictExpansionRejectsNonCanonicalEvent141CandidateID(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	catalog.Candidates[2].ID = "Root"
	adaptive[2].CandidateID = "Root"
	catalog.Candidates[2].Dependencies = []string{"dep"}

	_, err := PlanExpansionDeltaStrict(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "canonical id") {
		t.Fatalf("expected canonical-id rejection, got %v", err)
	}
}

func TestStrictExpansionRejectsUnsortedEvent141FeatureEvidence(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	adaptive[2].FeatureKeys = []string{"new.z", "new.a"}

	_, err := PlanExpansionDeltaStrict(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "strictly sorted") {
		t.Fatalf("expected feature-order rejection, got %v", err)
	}
}

func TestStrictExpansionRejectsEvent141DependencyCycle(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	catalog.Candidates[1].Dependencies = []string{"root"}

	_, err := PlanExpansionDeltaStrict(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "dependency cycle") {
		t.Fatalf("expected dependency-cycle rejection, got %v", err)
	}
}

func TestStrictExpansionRejectsEvent141AdaptiveRiskCeilingDrift(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	adaptive[2].PatchDebtWeight = 1_000_001

	_, err := PlanExpansionDeltaStrict(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "risk weight") {
		t.Fatalf("expected risk ceiling rejection, got %v", err)
	}
}

func TestStrictExpansionAcceptsValidatedFixture(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	plan, err := PlanExpansionDeltaStrict(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err != nil {
		t.Fatalf("PlanExpansionDeltaStrict: %v", err)
	}
	if plan.SchemaVersion != ExpansionPlanSchemaVersion {
		t.Fatalf("unexpected plan schema %q", plan.SchemaVersion)
	}
}

func TestEvent141CandidateIDGrammarMatchesExpectedSurface(t *testing.T) {
	valid := []string{"abc", "a-b", "a_b", "a.b", "a:b", "0mod"}
	for _, value := range valid {
		if !validEvent141CandidateID(value) {
			t.Fatalf("expected valid candidate id %q", value)
		}
	}
	invalid := []string{"A", "a/b", " a", "a ", "a\\b", "https://x"}
	for _, value := range invalid {
		if validEvent141CandidateID(value) {
			t.Fatalf("expected invalid candidate id %q", value)
		}
	}
}
