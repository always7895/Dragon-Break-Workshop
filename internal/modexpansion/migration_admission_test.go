package modexpansion

import (
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/modlistplanner"
)

func TestReplacementMigrationControlAdmissionAcceptsExactBindings(t *testing.T) {
	ontology := testMigrationAdmissionOntology()
	baseline := testMigrationAdmissionBaseline(ontology)
	bundle, graph := testMigrationInvalidationGraph(t)
	bundle.BaselineSetGraphSHA256 = baseline.GraphSHA256
	bundle.FeatureOntologySHA256 = ontology.OntologySHA256
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	graph.MigrationBundleSHA256 = bundle.BundleSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)

	admission, err := AdmitReplacementMigrationControlDocuments(ontology, baseline, bundle, graph)
	if err != nil {
		t.Fatalf("AdmitReplacementMigrationControlDocuments() error = %v", err)
	}
	if admission.SchemaVersion != ReplacementMigrationAdmissionSchemaVersion || !admission.ProposalOnly {
		t.Fatalf("unexpected admission result: %+v", admission)
	}
	if admission.FeatureOntologySHA256 != ontology.OntologySHA256 || admission.BaselineSetGraphSHA256 != baseline.GraphSHA256 || admission.MigrationBundleSHA256 != bundle.BundleSHA256 || admission.InvalidationGraphSHA256 != graph.GraphSHA256 {
		t.Fatalf("admission exact bindings drifted")
	}
	if !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != replacementMigrationAdmissionIdentity(admission) {
		t.Fatalf("admission identity drift")
	}
}

func TestReplacementMigrationControlAdmissionRejectsBaselineBindingDrift(t *testing.T) {
	ontology := testMigrationAdmissionOntology()
	baseline := testMigrationAdmissionBaseline(ontology)
	bundle, graph := testMigrationInvalidationGraph(t)
	bundle.BaselineSetGraphSHA256 = testMigrationSHA("different-baseline")
	bundle.FeatureOntologySHA256 = ontology.OntologySHA256
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	graph.MigrationBundleSHA256 = bundle.BundleSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)

	_, err := AdmitReplacementMigrationControlDocuments(ontology, baseline, bundle, graph)
	if err == nil || !strings.Contains(err.Error(), "exact baseline") {
		t.Fatalf("expected exact baseline binding failure, got %v", err)
	}
}

func TestReplacementMigrationControlAdmissionRejectsOntologyBindingDrift(t *testing.T) {
	ontology := testMigrationAdmissionOntology()
	baseline := testMigrationAdmissionBaseline(ontology)
	bundle, graph := testMigrationInvalidationGraph(t)
	bundle.BaselineSetGraphSHA256 = baseline.GraphSHA256
	bundle.FeatureOntologySHA256 = testMigrationSHA("different-ontology")
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	graph.MigrationBundleSHA256 = bundle.BundleSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)

	_, err := AdmitReplacementMigrationControlDocuments(ontology, baseline, bundle, graph)
	if err == nil || !strings.Contains(err.Error(), "exact feature ontology") {
		t.Fatalf("expected exact ontology binding failure, got %v", err)
	}
}

func TestReplacementMigrationControlAdmissionRejectsSafetyBoundaryDrift(t *testing.T) {
	ontology := testMigrationAdmissionOntology()
	baseline := testMigrationAdmissionBaseline(ontology)
	baseline.FilesystemWriteAuthorized = true
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	bundle, graph := testMigrationInvalidationGraph(t)
	bundle.BaselineSetGraphSHA256 = baseline.GraphSHA256
	bundle.FeatureOntologySHA256 = ontology.OntologySHA256
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	graph.MigrationBundleSHA256 = bundle.BundleSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)

	_, err := AdmitReplacementMigrationControlDocuments(ontology, baseline, bundle, graph)
	if err == nil || !strings.Contains(err.Error(), "production safety boundary") {
		t.Fatalf("expected safety-boundary failure, got %v", err)
	}
}

func TestReplacementMigrationControlAdmissionRejectsEmptyBaseline(t *testing.T) {
	ontology := testMigrationAdmissionOntology()
	baseline := testMigrationAdmissionBaseline(ontology)
	baseline.Nodes = nil
	baseline.RequiredFeatureKeys = nil
	baseline.RequiredDomainKeys = nil
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	bundle, graph := testMigrationInvalidationGraph(t)
	bundle.BaselineSetGraphSHA256 = baseline.GraphSHA256
	bundle.FeatureOntologySHA256 = ontology.OntologySHA256
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	graph.MigrationBundleSHA256 = bundle.BundleSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)

	_, err := AdmitReplacementMigrationControlDocuments(ontology, baseline, bundle, graph)
	if err == nil || !strings.Contains(err.Error(), "validated envelope") {
		t.Fatalf("expected empty-baseline failure, got %v", err)
	}
}

func TestReplacementMigrationControlAdmissionRejectsMissingBaselineProvenanceIdentity(t *testing.T) {
	ontology := testMigrationAdmissionOntology()
	baseline := testMigrationAdmissionBaseline(ontology)
	baseline.BaselinePlanSHA256 = ""
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	bundle, graph := testMigrationInvalidationGraph(t)
	bundle.BaselineSetGraphSHA256 = baseline.GraphSHA256
	bundle.FeatureOntologySHA256 = ontology.OntologySHA256
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	graph.MigrationBundleSHA256 = bundle.BundleSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)

	_, err := AdmitReplacementMigrationControlDocuments(ontology, baseline, bundle, graph)
	if err == nil || !strings.Contains(err.Error(), "provenance identities") {
		t.Fatalf("expected baseline provenance-identity failure, got %v", err)
	}
}

func TestReplacementMigrationControlAdmissionRejectsBaselineFeatureProfileDrift(t *testing.T) {
	ontology := testMigrationAdmissionOntology()
	baseline := testMigrationAdmissionBaseline(ontology)
	baseline.BaselineFeatureProfileSHA256 = testMigrationSHA("drifted-feature-profile")
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	bundle, graph := testMigrationInvalidationGraph(t)
	bundle.BaselineSetGraphSHA256 = baseline.GraphSHA256
	bundle.FeatureOntologySHA256 = ontology.OntologySHA256
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	graph.MigrationBundleSHA256 = bundle.BundleSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)

	_, err := AdmitReplacementMigrationControlDocuments(ontology, baseline, bundle, graph)
	if err == nil || !strings.Contains(err.Error(), "feature-profile identity drift") {
		t.Fatalf("expected baseline feature-profile failure, got %v", err)
	}
}

func TestReplacementMigrationControlAdmissionRejectsAuthoritativeRequiredFeatureDrift(t *testing.T) {
	ontology := testMigrationAdmissionOntology()
	baseline := testMigrationAdmissionBaseline(ontology)
	baseline.RequiredFeatureKeys = []string{"feature.b"}
	profileSHA256, err := modlistplanner.InitialFrameworkFeatureProfileSHA256(baseline.RequiredFeatureKeys)
	if err != nil {
		t.Fatalf("build drifted feature profile: %v", err)
	}
	baseline.BaselineFeatureProfileSHA256 = profileSHA256
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	bundle, graph := testMigrationInvalidationGraph(t)
	bundle.BaselineSetGraphSHA256 = baseline.GraphSHA256
	bundle.FeatureOntologySHA256 = ontology.OntologySHA256
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	graph.MigrationBundleSHA256 = bundle.BundleSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)

	_, err = AdmitReplacementMigrationControlDocuments(ontology, baseline, bundle, graph)
	if err == nil || !strings.Contains(err.Error(), "required feature set drifted") {
		t.Fatalf("expected authoritative required-feature failure, got %v", err)
	}
}

func TestReplacementMigrationControlAdmissionRejectsUnknownBaselineFeature(t *testing.T) {
	ontology := testMigrationAdmissionOntology()
	baseline := testMigrationAdmissionBaseline(ontology)
	baseline.Nodes[2].FeatureKeys = []string{"feature.unknown"}
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	bundle, graph := testMigrationInvalidationGraph(t)
	bundle.BaselineSetGraphSHA256 = baseline.GraphSHA256
	bundle.FeatureOntologySHA256 = ontology.OntologySHA256
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	graph.MigrationBundleSHA256 = bundle.BundleSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)

	_, err := AdmitReplacementMigrationControlDocuments(ontology, baseline, bundle, graph)
	if err == nil || !strings.Contains(err.Error(), "unknown or deprecated ontology feature") {
		t.Fatalf("expected baseline ontology-feature failure, got %v", err)
	}
}

func TestReplacementMigrationControlAdmissionRejectsUnreviewedBaselineProvider(t *testing.T) {
	ontology := testMigrationAdmissionOntology()
	ontology.Features[1].ProviderCandidateIDs = []string{"other-provider"}
	ontology.OntologySHA256 = featureOntologyIdentity(ontology)
	baseline := testMigrationAdmissionBaseline(ontology)
	bundle, graph := testMigrationInvalidationGraph(t)
	bundle.BaselineSetGraphSHA256 = baseline.GraphSHA256
	bundle.FeatureOntologySHA256 = ontology.OntologySHA256
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	graph.MigrationBundleSHA256 = bundle.BundleSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)

	_, err := AdmitReplacementMigrationControlDocuments(ontology, baseline, bundle, graph)
	if err == nil || !strings.Contains(err.Error(), "not a reviewed provider") {
		t.Fatalf("expected baseline provider-binding failure, got %v", err)
	}
}

func TestReplacementMigrationControlAdmissionRejectsSourceCandidateOutsideBaseline(t *testing.T) {
	ontology := testMigrationAdmissionOntology()
	baseline := testMigrationAdmissionBaseline(ontology)
	baseline.Nodes = baseline.Nodes[:2]
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	bundle, graph := testMigrationInvalidationGraph(t)
	bundle.BaselineSetGraphSHA256 = baseline.GraphSHA256
	bundle.FeatureOntologySHA256 = ontology.OntologySHA256
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	graph.MigrationBundleSHA256 = bundle.BundleSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)

	_, err := AdmitReplacementMigrationControlDocuments(ontology, baseline, bundle, graph)
	if err == nil || !strings.Contains(err.Error(), "not a member of the exact baseline") {
		t.Fatalf("expected source baseline-membership failure, got %v", err)
	}
}

func TestReplacementMigrationControlAdmissionRejectsSourceCandidateIdentityDrift(t *testing.T) {
	ontology := testMigrationAdmissionOntology()
	baseline := testMigrationAdmissionBaseline(ontology)
	bundle, graph := testMigrationInvalidationGraph(t)
	bundle.BaselineSetGraphSHA256 = baseline.GraphSHA256
	bundle.FeatureOntologySHA256 = ontology.OntologySHA256
	bundle.SourceSet[0].CandidateIdentitySHA256 = testMigrationSHA("drifted-source-candidate")
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	graph.MigrationBundleSHA256 = bundle.BundleSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)

	_, err := AdmitReplacementMigrationControlDocuments(ontology, baseline, bundle, graph)
	if err == nil || !strings.Contains(err.Error(), "identity drifted from the exact baseline") {
		t.Fatalf("expected source candidate-identity failure, got %v", err)
	}
}

func TestReplacementMigrationControlAdmissionRejectsIncompleteSourceFeatureSurface(t *testing.T) {
	ontology := testMigrationAdmissionOntology()
	baseline := testMigrationAdmissionBaseline(ontology)
	bundle, graph := testMigrationInvalidationGraph(t)
	bundle.BaselineSetGraphSHA256 = baseline.GraphSHA256
	bundle.FeatureOntologySHA256 = ontology.OntologySHA256
	bundle.SourceFeatureIDs = []string{"feature.a"}
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	graph.MigrationBundleSHA256 = bundle.BundleSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)

	_, err := AdmitReplacementMigrationControlDocuments(ontology, baseline, bundle, graph)
	if err == nil || !strings.Contains(err.Error(), "source feature coverage drifted") {
		t.Fatalf("expected source feature-surface failure, got %v", err)
	}
}

func testMigrationAdmissionOntology() FeatureOntology {
	domains := modlistplanner.InitialFrameworkRequiredDomainKeys()
	ontology := FeatureOntology{
		SchemaVersion:   FeatureOntologySchemaVersion,
		OntologyVersion: FoundationOntologyVersion,
		DomainKeys:      append([]string(nil), domains...),
		Features: []OntologyFeature{
			{FeatureID: "feature.a", DomainKey: domains[0], Class: FeatureClassRequired, ReviewEvidenceSHA256: testMigrationSHA("feature-a-review"), ProviderCandidateIDs: []string{"old-a"}},
			{FeatureID: "feature.b", DomainKey: domains[0], Class: FeatureClassOptional, ReviewEvidenceSHA256: testMigrationSHA("feature-b-review"), ProviderCandidateIDs: []string{"old-b"}},
		},
		ProposalOnly: true,
	}
	ontology.OntologySHA256 = featureOntologyIdentity(ontology)
	return ontology
}

func testMigrationAdmissionBaseline(ontology FeatureOntology) BaselineSetGraph {
	domains := modlistplanner.InitialFrameworkRequiredDomainKeys()
	profileSHA256, err := modlistplanner.InitialFrameworkFeatureProfileSHA256([]string{"feature.a"})
	if err != nil {
		panic(err)
	}
	baseline := BaselineSetGraph{
		SchemaVersion:                BaselineSetGraphSchemaVersion,
		BaselinePlanSHA256:           testMigrationSHA("baseline-plan"),
		BaselineFeatureProfileSHA256: profileSHA256,
		FeatureOntologySHA256:        ontology.OntologySHA256,
		FoundationReferenceSHA256:    testMigrationSHA("foundation-reference"),
		Generation:                   1,
		RequiredFeatureKeys:          []string{"feature.a"},
		RequiredDomainKeys:           append([]string(nil), domains...),
		Nodes: []BaselineNode{
			{
				CandidateID:             "old-a",
				CandidateIdentitySHA256: testMigrationNode("old-a").CandidateIdentitySHA256,
				FeatureKeys:             []string{"feature.a"},
				DomainKeys:              append([]string(nil), domains...),
				PluginClass:             modlistplanner.PluginNone,
			},
			{
				CandidateID:             "old-b",
				CandidateIdentitySHA256: testMigrationNode("old-b").CandidateIdentitySHA256,
				FeatureKeys:             []string{"feature.b"},
				PluginClass:             modlistplanner.PluginNone,
			},
			{
				CandidateID:             "old-c",
				CandidateIdentitySHA256: testMigrationNode("old-c").CandidateIdentitySHA256,
				PluginClass:             modlistplanner.PluginNone,
			},
		},
		ProposalOnly: true,
	}
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	return baseline
}
