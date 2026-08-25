package modexpansion

import (
	"errors"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/modlistplanner"
)

const testEvaluationUnix int64 = 1000

func TestExpansionDeltaPreservesBaselineAndAddsGoalClosure(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)

	plan, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err != nil {
		t.Fatalf("PlanExpansionDelta: %v", err)
	}
	if !plan.BaselineRetainedExactly || !reflect.DeepEqual(plan.RetainedBaselineCandidateIDs, []string{"base"}) {
		t.Fatalf("baseline was not retained exactly: %#v", plan.RetainedBaselineCandidateIDs)
	}
	if got := expansionAddIDs(plan.Added); !reflect.DeepEqual(got, []string{"dep", "root"}) {
		t.Fatalf("unexpected additions: %#v", got)
	}
	if plan.EnabledModCount != 3 || plan.FullPluginCount != 1 || plan.LightPluginCount != 1 {
		t.Fatalf("unexpected counts: enabled=%d full=%d light=%d", plan.EnabledModCount, plan.FullPluginCount, plan.LightPluginCount)
	}
	if plan.SceneResidencyBytes != 60 || plan.ShaderCacheBytes != 30 || plan.VisualProfileVRAMBytes != 15 {
		t.Fatalf("unexpected resource totals: %#v", plan)
	}
	if !plan.RequiredFeatureCoverageComplete || !plan.RequiredDomainCoverageComplete || !plan.CompleteCandidateAccounting {
		t.Fatalf("coverage/accounting incomplete: %#v", plan)
	}
	if plan.FeatureOntologySHA256 != ontology.OntologySHA256 || plan.FoundationReferenceSHA256 != foundation.FoundationSHA256 {
		t.Fatalf("ontology/Foundation identities were not propagated: %#v", plan)
	}
	if !plan.ProposalOnly || plan.AutomaticReplacementAuthorized || plan.AutomaticDeletionAuthorized || plan.FormalProfileWriteAuthorized || plan.ModActivationAuthorized || plan.LOOTExecutionAuthorized || plan.LoadOrderApplyAuthorized || plan.FilesystemWriteAuthorized || plan.NetworkCallsAuthorized || plan.RuntimeSupervisorIntegration {
		t.Fatalf("production safety boundary opened: %#v", plan)
	}
	if !validUpperSHA256(plan.SemanticInputSHA256) || !validUpperSHA256(plan.PlanSHA256) || plan.PlanSHA256 != expansionPlanIdentity(plan) {
		t.Fatalf("invalid plan identities: semantic=%q plan=%q", plan.SemanticInputSHA256, plan.PlanSHA256)
	}
}

func TestExpansionDeltaZeroResourceBudgetGrantsNoAdditionalAuthority(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	request.SceneResidencyBudgetBytes = 0
	request.ShaderCacheBudgetBytes = 0
	request.VisualProfileVRAMBudgetBytes = 0

	plan, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if !errors.Is(err, ErrExpansionInfeasible) {
		t.Fatalf("expected ErrExpansionInfeasible, got %v", err)
	}
	if len(plan.Added) != 0 || !plan.BaselineRetainedExactly || plan.EnabledModCount != len(baseline.Nodes) {
		t.Fatalf("zero resource budget changed the frozen baseline: %#v", plan)
	}
	if !containsReason(plan.Blocked, "resource") && !containsReason(plan.Blocked, "budget") {
		t.Fatalf("expected resource budget blocker, got %#v", plan.Blocked)
	}
}

func TestExpansionDeltaRejectsStaleResourceEvidence(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	resources[2].ObservedUnix = 1
	resources[2].TTLSeconds = 10

	_, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "stale") {
		t.Fatalf("expected stale evidence rejection, got %v", err)
	}
}

func TestExpansionDeltaCannotExecuteReviewedReplacementTarget(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	replacements.Edges = []ReplacementEdge{{
		CurrentCandidateID:          "base",
		ReplacementCandidateID:      "root",
		Relationship:                "DIRECT_SUCCESSOR",
		MigrationQualified:          true,
		SaveCompatibilityAdmissible: true,
		ProviderTrustState:          "trusted_primary",
		ObservedUnix:                900,
		TTLSeconds:                  500,
		EvidenceSHA256:              strings.Repeat("D", 64),
	}}
	replacements.GraphSHA256 = replacementGraphIdentity(replacements)
	request.ReplacementSetGraphSHA256 = replacements.GraphSHA256

	plan, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if !errors.Is(err, ErrExpansionInfeasible) {
		t.Fatalf("expected replacement target to remain non-executable, got %v", err)
	}
	if len(plan.Added) != 0 || !containsReason(plan.Blocked, "replacement target") {
		t.Fatalf("replacement target was not blocked: %#v", plan)
	}
}

func TestExpansionDeltaRejectsIncompleteReplacementMigration(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	replacements.Edges = []ReplacementEdge{{
		CurrentCandidateID:                  "base",
		ReplacementCandidateID:              "root",
		Relationship:                        "PARTIAL_REPLACEMENT",
		MigrationQualified:                  true,
		SaveCompatibilityAdmissible:         true,
		MCMOrGeneratedOutputMigrationNeeded: true,
		MCMOrGeneratedOutputMigrationDone:   false,
		ProviderTrustState:                  "trusted_secondary",
		ObservedUnix:                        900,
		TTLSeconds:                          500,
		EvidenceSHA256:                      strings.Repeat("E", 64),
	}}
	replacements.GraphSHA256 = replacementGraphIdentity(replacements)
	request.ReplacementSetGraphSHA256 = replacements.GraphSHA256

	_, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "migration") {
		t.Fatalf("expected incomplete migration rejection, got %v", err)
	}
}

func TestExpansionDeltaIsDeterministicAcrossInputOrder(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	first, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err != nil {
		t.Fatalf("first PlanExpansionDelta: %v", err)
	}

	reverseCandidates(catalog.Candidates)
	reverseAdaptive(adaptive)
	reverseResources(resources)
	second, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err != nil {
		t.Fatalf("second PlanExpansionDelta: %v", err)
	}
	if first.SemanticInputSHA256 != second.SemanticInputSHA256 || first.PlanSHA256 != second.PlanSHA256 || !reflect.DeepEqual(first, second) {
		t.Fatalf("input-order drift:\nfirst=%#v\nsecond=%#v", first, second)
	}
}

func TestExpansionDeltaRejectsBaselineCandidateIdentityDrift(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	catalog.Candidates[0].QualityScore++

	_, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "identity drift") {
		t.Fatalf("expected baseline identity drift rejection, got %v", err)
	}
}

func TestExpansionDeltaCannotDropBaselineGoals(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	request.RequiredFeatureKeys = []string{"foundation.new"}

	_, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "may not regress baseline") {
		t.Fatalf("expected baseline-goal regression rejection, got %v", err)
	}
}

func TestExpansionDeltaRequiresAuthoritativeFoundationOntology(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	request.FeatureOntologySHA256 = strings.Repeat("9", 64)

	_, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "ontology/foundation identities") {
		t.Fatalf("expected exact ontology binding rejection, got %v", err)
	}
}

func TestExpansionDeltaRejectsUnknownOntologyFeatureGoal(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	request.RequiredFeatureKeys = []string{"foundation.base", "foundation.unknown"}

	_, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "unknown or deprecated ontology feature") {
		t.Fatalf("expected unknown ontology feature rejection, got %v", err)
	}
}

func TestFeatureOntologyRejectsCanonicalDomainDrift(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	ontology.DomainKeys = append([]string(nil), ontology.DomainKeys...)
	ontology.DomainKeys[0] = "not-a-foundation-domain"
	ontology.OntologySHA256 = featureOntologyIdentity(ontology)
	foundation.OntologySHA256 = ontology.OntologySHA256
	foundation.FoundationSHA256 = foundationReferenceIdentity(foundation)
	baseline.FeatureOntologySHA256 = ontology.OntologySHA256
	baseline.FoundationReferenceSHA256 = foundation.FoundationSHA256
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	request.FeatureOntologySHA256 = ontology.OntologySHA256
	request.FoundationReferenceSHA256 = foundation.FoundationSHA256
	request.BaselineSetGraphSHA256 = baseline.GraphSHA256
	replacements.BaselineSetGraphSHA256 = baseline.GraphSHA256
	replacements.GraphSHA256 = replacementGraphIdentity(replacements)
	request.ReplacementSetGraphSHA256 = replacements.GraphSHA256

	_, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "mandatory-domain set") {
		t.Fatalf("expected canonical-domain rejection, got %v", err)
	}
}

func TestFeatureOntologyRejectsAmbiguousAlias(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	ontology.Aliases = []FeatureAlias{
		{AliasID: "legacy.feature", CanonicalFeatureID: "foundation.base", Relationship: "equivalent", ReviewEvidenceSHA256: strings.Repeat("7", 64)},
		{AliasID: "legacy.feature", CanonicalFeatureID: "foundation.new", Relationship: "partial_overlap", ReviewEvidenceSHA256: strings.Repeat("8", 64)},
	}
	ontology.OntologySHA256 = featureOntologyIdentity(ontology)
	foundation.OntologySHA256 = ontology.OntologySHA256
	foundation.FoundationSHA256 = foundationReferenceIdentity(foundation)
	baseline.FeatureOntologySHA256 = ontology.OntologySHA256
	baseline.FoundationReferenceSHA256 = foundation.FoundationSHA256
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	request.FeatureOntologySHA256 = ontology.OntologySHA256
	request.FoundationReferenceSHA256 = foundation.FoundationSHA256
	request.BaselineSetGraphSHA256 = baseline.GraphSHA256
	replacements.BaselineSetGraphSHA256 = baseline.GraphSHA256
	replacements.GraphSHA256 = replacementGraphIdentity(replacements)
	request.ReplacementSetGraphSHA256 = replacements.GraphSHA256

	_, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "aliases") {
		t.Fatalf("expected ambiguous alias rejection, got %v", err)
	}
}

func TestFeatureOntologyRejectsDeprecatedRequiredWithoutMigration(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	ontology.Features[0].Deprecated = true
	ontology.OntologySHA256 = featureOntologyIdentity(ontology)
	foundation.OntologySHA256 = ontology.OntologySHA256
	foundation.FoundationSHA256 = foundationReferenceIdentity(foundation)
	baseline.FeatureOntologySHA256 = ontology.OntologySHA256
	baseline.FoundationReferenceSHA256 = foundation.FoundationSHA256
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	request.FeatureOntologySHA256 = ontology.OntologySHA256
	request.FoundationReferenceSHA256 = foundation.FoundationSHA256
	request.BaselineSetGraphSHA256 = baseline.GraphSHA256
	replacements.BaselineSetGraphSHA256 = baseline.GraphSHA256
	replacements.GraphSHA256 = replacementGraphIdentity(replacements)
	request.ReplacementSetGraphSHA256 = replacements.GraphSHA256

	_, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "lacks an explicit migration target") {
		t.Fatalf("expected deprecated-feature migration rejection, got %v", err)
	}
}

func TestFoundationReferenceRequiresExactEvent141ProfileIdentity(t *testing.T) {
	ontology, foundation, baseline, catalog, adaptive, resources, replacements, request := testExpansionFixture(t)
	foundation.Event141FeatureProfileSHA256 = strings.Repeat("9", 64)
	foundation.FoundationSHA256 = foundationReferenceIdentity(foundation)
	baseline.FoundationReferenceSHA256 = foundation.FoundationSHA256
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	request.FoundationReferenceSHA256 = foundation.FoundationSHA256
	request.BaselineSetGraphSHA256 = baseline.GraphSHA256
	replacements.BaselineSetGraphSHA256 = baseline.GraphSHA256
	replacements.GraphSHA256 = replacementGraphIdentity(replacements)
	request.ReplacementSetGraphSHA256 = replacements.GraphSHA256

	_, err := PlanExpansionDelta(ontology, foundation, baseline, catalog, adaptive, resources, replacements, request)
	if err == nil || !strings.Contains(err.Error(), "feature-profile identity drift") {
		t.Fatalf("expected Event141 profile identity rejection, got %v", err)
	}
}

func testExpansionFixture(t *testing.T) (FeatureOntology, FoundationReference, BaselineSetGraph, modlistplanner.Catalog, []modlistplanner.AdaptiveEvidence, []ResourceEvidence, ReplacementSetGraph, ExpansionRequest) {
	t.Helper()
	catalog := modlistplanner.Catalog{
		SchemaVersion: modlistplanner.CatalogSchemaVersion,
		Candidates: []modlistplanner.Candidate{
			{ID: "base", Name: "Base", QualityScore: 900, PluginClass: modlistplanner.PluginLight},
			{ID: "dep", Name: "Dependency", QualityScore: 500, PluginClass: modlistplanner.PluginNone},
			{ID: "root", Name: "Expansion", Dependencies: []string{"dep"}, QualityScore: 800, PluginClass: modlistplanner.PluginFull},
		},
	}
	canonicalDomains := modlistplanner.InitialFrameworkRequiredDomainKeys()
	adaptive := []modlistplanner.AdaptiveEvidence{
		testAdaptiveEvidence("base", []string{"foundation.base"}, canonicalDomains, false, 900),
		testAdaptiveEvidence("dep", []string{"foundation.infra"}, nil, true, 700),
		testAdaptiveEvidence("root", []string{"foundation.new"}, nil, false, 800),
	}
	resources := []ResourceEvidence{
		testResourceEvidence("base", 10, 5, 2, "A"),
		testResourceEvidence("dep", 20, 10, 5, "B"),
		testResourceEvidence("root", 30, 15, 8, "C"),
	}

	ontology := FeatureOntology{
		SchemaVersion:   FeatureOntologySchemaVersion,
		OntologyVersion: FoundationOntologyVersion,
		DomainKeys:      canonicalDomains,
		Features: []OntologyFeature{
			{FeatureID: "foundation.base", DomainKey: "engine-runtime-foundation", Class: FeatureClassRequired, ReviewEvidenceSHA256: strings.Repeat("A", 64), ProviderCandidateIDs: []string{"base"}},
			{FeatureID: "foundation.infra", DomainKey: "mod-management-infrastructure", Class: FeatureClassInfrastructure, ReviewEvidenceSHA256: strings.Repeat("B", 64), ProviderCandidateIDs: []string{"dep"}},
			{FeatureID: "foundation.new", DomainKey: "world-quests-content", Class: FeatureClassOptional, ReviewEvidenceSHA256: strings.Repeat("C", 64), ProviderCandidateIDs: []string{"root"}},
		},
		ProposalOnly: true,
	}
	ontology.OntologySHA256 = featureOntologyIdentity(ontology)

	profileSHA, err := modlistplanner.InitialFrameworkFeatureProfileSHA256([]string{"foundation.base"})
	if err != nil {
		t.Fatalf("initial framework profile identity: %v", err)
	}
	foundation := FoundationReference{
		SchemaVersion:                FoundationReferenceSchemaVersion,
		OntologyVersion:              FoundationOntologyVersion,
		OntologySHA256:               ontology.OntologySHA256,
		Event141FeatureProfileSHA256: profileSHA,
		RequiredDomainKeys:           canonicalDomains,
		RequiredFeatureIDs:           []string{"foundation.base"},
		ProviderCandidateIDs:         []string{"base"},
		ProposalOnly:                 true,
	}
	foundation.FoundationSHA256 = foundationReferenceIdentity(foundation)

	candidates, adaptiveByID, resourceByID, err := normalizeInputs(catalog, adaptive, resources, testEvaluationUnix)
	if err != nil {
		t.Fatalf("normalize fixture: %v", err)
	}
	baseline := BaselineSetGraph{
		SchemaVersion:                 BaselineSetGraphSchemaVersion,
		BaselinePlanSHA256:            strings.Repeat("1", 64),
		BaselineFeatureProfileSHA256:  profileSHA,
		FeatureOntologySHA256:         ontology.OntologySHA256,
		FoundationReferenceSHA256:     foundation.FoundationSHA256,
		Generation:                    1,
		RequiredFeatureKeys:           []string{"foundation.base"},
		RequiredDomainKeys:            canonicalDomains,
		FullPluginCount:               0,
		LightPluginCount:              1,
		SceneResidencyBytes:           10,
		ShaderCacheBytes:              5,
		VisualProfileVRAMBytes:        2,
		ProposalOnly:                  true,
	}
	baseCandidate := candidates["base"]
	baseEvidence := adaptiveByID["base"]
	baseResource := resourceByID["base"]
	baseline.Nodes = []BaselineNode{{
		CandidateID:             "base",
		CandidateIdentitySHA256: candidateIdentity(baseCandidate, baseEvidence, baseResource),
		Dependencies:            append([]string(nil), baseCandidate.Dependencies...),
		FeatureKeys:             append([]string(nil), baseEvidence.FeatureKeys...),
		DomainKeys:              append([]string(nil), baseEvidence.DomainKeys...),
		PluginClass:             baseCandidate.PluginClass,
		SceneResidencyBytes:     baseResource.SceneResidencyBytes,
		ShaderCacheBytes:        baseResource.ShaderCacheBytes,
		VisualProfileVRAMBytes:  baseResource.VisualProfileVRAMBytes,
	}}
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	replacements := ReplacementSetGraph{
		SchemaVersion:          ReplacementGraphSchemaVersion,
		BaselineSetGraphSHA256: baseline.GraphSHA256,
		ProposalOnly:           true,
	}
	replacements.GraphSHA256 = replacementGraphIdentity(replacements)
	request := ExpansionRequest{
		SchemaVersion:                 ExpansionRequestSchemaVersion,
		FeatureOntologySHA256:         ontology.OntologySHA256,
		FoundationReferenceSHA256:     foundation.FoundationSHA256,
		BaselineSetGraphSHA256:        baseline.GraphSHA256,
		ReplacementSetGraphSHA256:     replacements.GraphSHA256,
		ExpansionGeneration:           2,
		RequestedEnabledModCeiling:    3,
		FullPluginBudget:              1,
		LightPluginBudget:             1,
		SceneResidencyBudgetBytes:     60,
		ShaderCacheBudgetBytes:        30,
		VisualProfileVRAMBudgetBytes:  15,
		RequiredFeatureKeys:           []string{"foundation.base", "foundation.new"},
		RequiredDomainKeys:            canonicalDomains,
		EvaluationUnix:                testEvaluationUnix,
	}
	return ontology, foundation, baseline, catalog, adaptive, resources, replacements, request
}

func testAdaptiveEvidence(id string, features, domains []string, infrastructure bool, maintenanceScore int) modlistplanner.AdaptiveEvidence {
	return modlistplanner.AdaptiveEvidence{
		CandidateID:                           id,
		FeatureKeys:                           features,
		DomainKeys:                            domains,
		RequiredInfrastructure:                infrastructure,
		MaintenanceState:                      "maintained",
		MaintenanceScore:                      maintenanceScore,
		MaintenanceEvidenceSHA256:             strings.Repeat("F", 64),
		MaintenanceEvidenceCurrent:            true,
		DependencyClosureComplete:             true,
		ConflictClosureComplete:               true,
		PatchClosureComplete:                  true,
		ReviewedHandlingComplete:              true,
		RuntimeCompatibilityComplete:          true,
		NativeABICompatibilityComplete:        true,
		GeneratorOutputsComplete:              true,
		MCMSettingsPlanComplete:               true,
		RequiredLocalizationResourcesComplete: true,
		SaveCompatibilityAdmissible:           true,
	}
}

func testResourceEvidence(id string, scene, shader, visual uint64, hashChar string) ResourceEvidence {
	return ResourceEvidence{
		CandidateID:            id,
		SceneResidencyBytes:    scene,
		ShaderCacheBytes:       shader,
		VisualProfileVRAMBytes: visual,
		ProviderTrustState:     "trusted_primary",
		ObservedUnix:           900,
		TTLSeconds:             500,
		EvidenceSHA256:         strings.Repeat(hashChar, 64),
		Reviewed:               true,
	}
}

func expansionAddIDs(values []ExpansionAdd) []string {
	ids := make([]string, 0, len(values))
	for _, value := range values {
		ids = append(ids, value.CandidateID)
	}
	return ids
}

func containsReason(values []BlockedCandidate, needle string) bool {
	for _, value := range values {
		if strings.Contains(value.Reason, needle) {
			return true
		}
	}
	return false
}

func reverseCandidates(values []modlistplanner.Candidate) {
	for left, right := 0, len(values)-1; left < right; left, right = left+1, right-1 {
		values[left], values[right] = values[right], values[left]
	}
}

func reverseAdaptive(values []modlistplanner.AdaptiveEvidence) {
	for left, right := 0, len(values)-1; left < right; left, right = left+1, right-1 {
		values[left], values[right] = values[right], values[left]
	}
}

func reverseResources(values []ResourceEvidence) {
	for left, right := 0, len(values)-1; left < right; left, right = left+1, right-1 {
		values[left], values[right] = values[right], values[left]
	}
}
