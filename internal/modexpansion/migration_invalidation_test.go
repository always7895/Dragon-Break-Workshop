package modexpansion

import (
	"reflect"
	"strings"
	"testing"
)

func TestMigrationInvalidationGraphRequiresExactArtifactCoverage(t *testing.T) {
	bundle, graph := testMigrationInvalidationGraph(t)
	graph.Entries = graph.Entries[:len(graph.Entries)-1]
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)
	if err := ValidateReplacementInvalidationGraph(graph, bundle); err == nil || !strings.Contains(err.Error(), "coverage mismatch") {
		t.Fatalf("expected exact invalidation coverage failure, got %v", err)
	}
}

func TestMigrationInvalidationGraphRejectsDuplicateArtifactClassification(t *testing.T) {
	bundle, graph := testMigrationInvalidationGraph(t)
	graph.SourceAffectedArtifactSHA256s[1] = graph.SourceAffectedArtifactSHA256s[0]
	graph.Entries[1].ArtifactSHA256 = graph.Entries[0].ArtifactSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)
	if err := ValidateReplacementInvalidationGraph(graph, bundle); err == nil || !strings.Contains(err.Error(), "strictly sorted and unique") {
		t.Fatalf("expected duplicate affected-artifact failure, got %v", err)
	}
}

func TestMigrationInvalidationGraphRequiresNotApplicableForEmptyClass(t *testing.T) {
	bundle, graph := testMigrationInvalidationGraph(t)
	class := requiredMigrationInvalidationClasses[len(requiredMigrationInvalidationClasses)-1]
	for i := range bundle.InvalidationClasses {
		if bundle.InvalidationClasses[i].Class == class {
			bundle.InvalidationClasses[i].Disposition = "review_required"
		}
	}
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	graph.MigrationBundleSHA256 = bundle.BundleSHA256
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)
	if err := ValidateReplacementInvalidationGraph(graph, bundle); err == nil || !strings.Contains(err.Error(), "must be not_applicable") {
		t.Fatalf("expected empty-class not_applicable failure, got %v", err)
	}
}

func TestMigrationInvalidationGraphRejectsDispositionDrift(t *testing.T) {
	bundle, graph := testMigrationInvalidationGraph(t)
	graph.Entries[0].Disposition = "retain_exact"
	graph.GraphSHA256 = replacementInvalidationGraphIdentity(graph)
	if err := ValidateReplacementInvalidationGraph(graph, bundle); err == nil || !strings.Contains(err.Error(), "does not match class") {
		t.Fatalf("expected class/entry disposition mismatch failure, got %v", err)
	}
}

func TestMigrationInvalidationGraphIsDeterministicAcrossInputOrder(t *testing.T) {
	bundle, want := testMigrationInvalidationGraph(t)
	input := want
	input.GraphSHA256 = ""
	input.SourceAffectedArtifactSHA256s = reverseStrings(input.SourceAffectedArtifactSHA256s)
	input.Entries = append([]MigrationInvalidationEntry(nil), input.Entries...)
	for left, right := 0, len(input.Entries)-1; left < right; left, right = left+1, right-1 {
		input.Entries[left], input.Entries[right] = input.Entries[right], input.Entries[left]
	}
	got, err := CanonicalizeReplacementInvalidationGraph(input, bundle)
	if err != nil {
		t.Fatalf("CanonicalizeReplacementInvalidationGraph() error = %v", err)
	}
	if got.GraphSHA256 != want.GraphSHA256 || !reflect.DeepEqual(got, want) {
		t.Fatalf("canonical invalidation graph changed across input order")
	}
}

func testMigrationInvalidationGraph(t *testing.T) (ReplacementMigrationBundle, ReplacementInvalidationGraph) {
	t.Helper()
	bundle := testReplacementMigrationBundle(t)
	bundle.InvalidationClasses = append([]MigrationInvalidationClass(nil), bundle.InvalidationClasses...)
	for i := range bundle.InvalidationClasses {
		bundle.InvalidationClasses[i].Disposition = "not_applicable"
	}
	artifacts := make([]string, 0, len(requiredMigrationInvalidationClasses)-1)
	entries := make([]MigrationInvalidationEntry, 0, len(requiredMigrationInvalidationClasses)-1)
	for _, class := range requiredMigrationInvalidationClasses[:len(requiredMigrationInvalidationClasses)-1] {
		artifactSHA := testMigrationSHA("artifact-" + class)
		artifacts = append(artifacts, artifactSHA)
		entries = append(entries, MigrationInvalidationEntry{
			ArtifactSHA256: artifactSHA,
			Class:          class,
			Disposition:    "review_required",
			EvidenceSHA256: testMigrationSHA("artifact-evidence-" + class),
		})
		for i := range bundle.InvalidationClasses {
			if bundle.InvalidationClasses[i].Class == class {
				bundle.InvalidationClasses[i].Disposition = "review_required"
			}
		}
	}
	canonicalBundle, err := CanonicalizeReplacementMigrationBundle(bundle)
	if err != nil {
		t.Fatalf("canonical migration bundle for invalidation graph: %v", err)
	}
	graph := ReplacementInvalidationGraph{
		SchemaVersion:                 ReplacementInvalidationGraphSchemaVersion,
		MigrationBundleSHA256:         canonicalBundle.BundleSHA256,
		SourceAffectedArtifactSHA256s: artifacts,
		Entries:                       entries,
		ProposalOnly:                  true,
	}
	canonicalGraph, err := CanonicalizeReplacementInvalidationGraph(graph, canonicalBundle)
	if err != nil {
		t.Fatalf("canonical invalidation graph: %v", err)
	}
	return canonicalBundle, canonicalGraph
}
