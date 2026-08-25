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

func testMigrationAdmissionOntology() FeatureOntology {
	domains := modlistplanner.InitialFrameworkRequiredDomainKeys()
	ontology := FeatureOntology{
		SchemaVersion:   FeatureOntologySchemaVersion,
		OntologyVersion: FoundationOntologyVersion,
		DomainKeys:      append([]string(nil), domains...),
		Features: []OntologyFeature{
			{FeatureID: "feature.a", DomainKey: domains[0], Class: FeatureClassRequired, ReviewEvidenceSHA256: testMigrationSHA("feature-a-review"), ProviderCandidateIDs: []string{"provider-a"}},
			{FeatureID: "feature.b", DomainKey: domains[0], Class: FeatureClassOptional, ReviewEvidenceSHA256: testMigrationSHA("feature-b-review"), ProviderCandidateIDs: []string{"provider-b"}},
		},
		ProposalOnly: true,
	}
	ontology.OntologySHA256 = featureOntologyIdentity(ontology)
	return ontology
}

func testMigrationAdmissionBaseline(ontology FeatureOntology) BaselineSetGraph {
	domains := modlistplanner.InitialFrameworkRequiredDomainKeys()
	baseline := BaselineSetGraph{
		SchemaVersion:         BaselineSetGraphSchemaVersion,
		FeatureOntologySHA256: ontology.OntologySHA256,
		Generation:            1,
		RequiredFeatureKeys:   []string{"feature.a"},
		RequiredDomainKeys:    append([]string(nil), domains...),
		Nodes: []BaselineNode{{
			CandidateID:             "baseline-a",
			CandidateIdentitySHA256: testMigrationSHA("baseline-a-candidate"),
			FeatureKeys:             []string{"feature.a"},
			DomainKeys:              append([]string(nil), domains...),
			PluginClass:             modlistplanner.PluginNone,
		}},
		ProposalOnly: true,
	}
	baseline.GraphSHA256 = baselineGraphIdentity(baseline)
	return baseline
}
