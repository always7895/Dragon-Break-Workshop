package modexpansion

import (
	"errors"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/modlistplanner"
)

func TestBoundedExpansionSolverRepairsGreedyTrap(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testBoundedRepairFixture(t)

	plan, err := PlanExpansionDeltaBounded(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err != nil {
		t.Fatalf("PlanExpansionDeltaBounded: %v", err)
	}
	if got := expansionAddIDs(plan.Added); !reflect.DeepEqual(got, []string{"alt", "second"}) {
		t.Fatalf("unexpected bounded repair additions: %#v", got)
	}
	if plan.Solver == nil {
		t.Fatalf("solver evidence missing: %#v", plan)
	}
	if plan.Solver.SchemaVersion != ExpansionSolverSchemaVersion || plan.Solver.Algorithm != ExpansionSolverAlgorithm {
		t.Fatalf("unexpected solver identity: %#v", plan.Solver)
	}
	if plan.Solver.RepairAttemptsUsed < 2 || plan.Solver.EvaluationsUsed <= 0 {
		t.Fatalf("expected a deterministic repair attempt, got %#v", plan.Solver)
	}
	if plan.Solver.BudgetExhausted || !plan.Solver.SearchCompleted || !plan.Solver.FeasibleSolutionFound || !plan.Solver.CompleteCandidateAccounting {
		t.Fatalf("solver proof/accounting state incomplete: %#v", plan.Solver)
	}
	if plan.Solver.GlobalOptimalityProven || plan.Solver.GlobalOptimalityClaimed {
		t.Fatalf("bounded solver made an unproven global-optimality claim: %#v", plan.Solver)
	}
	if plan.Solver.RealRuntimeQualificationClaimed || plan.Solver.SyntheticCapacityQualificationClaimed {
		t.Fatalf("bounded solver made a runtime/capacity qualification claim: %#v", plan.Solver)
	}
	if plan.EnabledModCount != 3 || plan.SceneResidencyBytes != 30 || !plan.CompleteCandidateAccounting {
		t.Fatalf("unexpected repaired plan totals/accounting: %#v", plan)
	}
	if plan.PlanSHA256 != expansionPlanIdentity(plan) {
		t.Fatalf("solver evidence is not bound into plan identity")
	}
}

func TestBoundedExpansionSolverFailsClosedOnEvaluationBudgetExhaustion(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	limits := expansionSolverLimits{
		evaluationBudget:         1,
		repairAttemptBudget:      4,
		exclusionReferenceBudget: 16,
		exclusionByteBudget:      1024,
	}

	plan, err := planExpansionDeltaBoundedWithLimits(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request, limits)
	if !errors.Is(err, ErrExpansionInfeasible) {
		t.Fatalf("expected fail-closed solver exhaustion, got %v", err)
	}
	if plan.Solver == nil || !plan.Solver.BudgetExhausted || plan.Solver.SearchCompleted || plan.Solver.FeasibleSolutionFound {
		t.Fatalf("solver exhaustion evidence missing or unsafe: %#v", plan.Solver)
	}
	if len(plan.Added) != 0 || plan.EnabledModCount != len(baseline.Nodes) || !plan.BaselineRetainedExactly {
		t.Fatalf("budget exhaustion accepted a partial delta: %#v", plan)
	}
	if !plan.CompleteCandidateAccounting || !plan.Solver.CompleteCandidateAccounting {
		t.Fatalf("fail-closed baseline plan lost deterministic candidate accounting: %#v", plan)
	}
	if plan.Solver.GlobalOptimalityClaimed || plan.Solver.RealRuntimeQualificationClaimed || plan.Solver.SyntheticCapacityQualificationClaimed {
		t.Fatalf("budget-exhausted solver made an unsupported claim: %#v", plan.Solver)
	}
}

func TestBoundedExpansionSolverIsDeterministicAcrossInputOrder(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testBoundedRepairFixture(t)
	first, err := PlanExpansionDeltaBounded(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err != nil {
		t.Fatalf("first bounded plan: %v", err)
	}

	reverseCandidates(catalog.Candidates)
	reverseAdaptive(adaptive)
	reverseResources(resources)
	second, err := PlanExpansionDeltaBounded(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err != nil {
		t.Fatalf("second bounded plan: %v", err)
	}
	if first.SemanticInputSHA256 != second.SemanticInputSHA256 || first.PlanSHA256 != second.PlanSHA256 || !reflect.DeepEqual(first, second) {
		t.Fatalf("bounded solver input-order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}

func TestStrictExpansionUsesBoundedSolverEvidence(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)

	plan, err := PlanExpansionDeltaStrict(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err != nil {
		t.Fatalf("PlanExpansionDeltaStrict: %v", err)
	}
	if plan.Solver == nil || plan.Solver.Algorithm != ExpansionSolverAlgorithm || !plan.Solver.FeasibleSolutionFound || plan.Solver.BudgetExhausted {
		t.Fatalf("strict Event142 surface did not use the bounded solver: %#v", plan.Solver)
	}
}

func testBoundedRepairFixture(t *testing.T) (FeatureOntology, FoundationReference, BaselineSetGraph, modlistplanner.Catalog, []modlistplanner.AdaptiveEvidence, []ResourceEvidence, ReplacementSetGraph, ExpansionRequest) {
	t.Helper()
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)

	for i := range catalog.Candidates {
		if catalog.Candidates[i].ID == "root" {
			catalog.Candidates[i].Dependencies = nil
			catalog.Candidates[i].PluginClass = modlistplanner.PluginNone
			catalog.Candidates[i].QualityScore = 950
		}
	}
	catalog.Candidates = append(catalog.Candidates,
		modlistplanner.Candidate{ID: "alt", Name: "Alternative Feature Provider", QualityScore: 500, PluginClass: modlistplanner.PluginNone},
		modlistplanner.Candidate{ID: "second", Name: "Second Goal Provider", QualityScore: 900, PluginClass: modlistplanner.PluginNone},
	)
	adaptive = append(adaptive,
		testAdaptiveEvidence("alt", []string{"foundation.new"}, nil, false, 600),
		testAdaptiveEvidence("second", []string{"foundation.second"}, nil, false, 900),
	)
	for i := range resources {
		if resources[i].CandidateID == "root" {
			resources[i] = testResourceEvidence("root", 20, 1, 1, "C")
		}
	}
	resources = append(resources,
		testResourceEvidence("alt", 5, 1, 1, "D"),
		testResourceEvidence("second", 15, 1, 1, "E"),
	)

	for i := range ontology.Features {
		if ontology.Features[i].FeatureID == "foundation.new" {
			ontology.Features[i].ProviderCandidateIDs = []string{"alt", "root"}
		}
	}
	ontology.Features = append(ontology.Features, OntologyFeature{
		FeatureID:            "foundation.second",
		DomainKey:            "world-quests-content",
		Class:                FeatureClassOptional,
		ReviewEvidenceSHA256: strings.Repeat("D", 64),
		ProviderCandidateIDs: []string{"second"},
	})
	ontology.OntologySHA256 = featureOntologyIdentity(ontology)

	foundation.OntologySHA256 = ontology.OntologySHA256
	foundation.FoundationSHA256 = foundationReferenceIdentity(foundation)
	baseline.FeatureOntologySHA256 = ontology.OntologySHA256
	baseline.FoundationReferenceSHA256 = foundation.FoundationSHA256
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	replacements.BaselineSetGraphSHA256 = baseline.GraphSHA256
	replacements.GraphSHA256 = replacementGraphIdentity(replacements)

	request.FeatureOntologySHA256 = ontology.OntologySHA256
	request.FoundationReferenceSHA256 = foundation.FoundationSHA256
	request.BaselineSetGraphSHA256 = baseline.GraphSHA256
	request.ReplacementSetGraphSHA256 = replacements.GraphSHA256
	request.RequestedEnabledModCeiling = 3
	request.FullPluginBudget = 0
	request.LightPluginBudget = 1
	request.SceneResidencyBudgetBytes = 30
	request.ShaderCacheBudgetBytes = 20
	request.VisualProfileVRAMBudgetBytes = 20
	request.RequiredFeatureKeys = []string{"foundation.base", "foundation.new", "foundation.second"}
	return ontology, foundation, baseline, catalog, adaptive, resources, replacements, request
}
