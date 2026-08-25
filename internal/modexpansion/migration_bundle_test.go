package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"reflect"
	"strings"
	"testing"
)

func TestReplacementMigrationBundleSupportsManyToOneAndOneToMany(t *testing.T) {
	bundle := testReplacementMigrationBundle(t)
	if err := ValidateReplacementMigrationBundle(bundle); err != nil {
		t.Fatalf("ValidateReplacementMigrationBundle() error = %v", err)
	}
}

func TestReplacementMigrationBundleRejectsIncompleteSourceSetCoverage(t *testing.T) {
	bundle := testReplacementMigrationBundle(t)
	bundle.Relations[0].SourceCandidateIDs = []string{"old-a"}
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	if err := ValidateReplacementMigrationBundle(bundle); err == nil || !strings.Contains(err.Error(), "lacks exact replaces coverage") {
		t.Fatalf("expected exact source coverage failure, got %v", err)
	}
}

func TestReplacementMigrationBundleRejectsAmbiguousDoubleReplacement(t *testing.T) {
	bundle := testReplacementMigrationBundle(t)
	bundle.DestinationSet = append(bundle.DestinationSet, testMigrationNode("new-f"))
	bundle.Relations = append(bundle.Relations, MigrationRelation{
		Relationship:            "replaces",
		SourceCandidateIDs:      []string{"old-a"},
		DestinationCandidateIDs: []string{"new-f"},
		EvidenceSHA256:          testMigrationSHA("relation-extra"),
	})
	canonical, err := CanonicalizeReplacementMigrationBundle(bundle)
	if err == nil {
		t.Fatalf("expected ambiguous double replacement failure, got bundle %s", canonical.BundleSHA256)
	}
	if !strings.Contains(err.Error(), "ambiguously covered") {
		t.Fatalf("expected ambiguity failure, got %v", err)
	}
}

func TestReplacementMigrationBundleRejectsReplacementCycle(t *testing.T) {
	bundle := testReplacementMigrationBundle(t)
	bundle.SourceSet = []MigrationNode{testMigrationNode("cycle-a"), testMigrationNode("cycle-b")}
	bundle.DestinationSet = []MigrationNode{testMigrationNode("cycle-a"), testMigrationNode("cycle-b")}
	bundle.SourceDispositions = []MigrationSourceDisposition{
		{CandidateID: "cycle-a", Disposition: "replace", EvidenceSHA256: testMigrationSHA("disp-cycle-a")},
		{CandidateID: "cycle-b", Disposition: "replace", EvidenceSHA256: testMigrationSHA("disp-cycle-b")},
	}
	bundle.Relations = []MigrationRelation{
		{Relationship: "replaces", SourceCandidateIDs: []string{"cycle-a"}, DestinationCandidateIDs: []string{"cycle-b"}, EvidenceSHA256: testMigrationSHA("cycle-a-b")},
		{Relationship: "replaces", SourceCandidateIDs: []string{"cycle-b"}, DestinationCandidateIDs: []string{"cycle-a"}, EvidenceSHA256: testMigrationSHA("cycle-b-a")},
	}
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	if err := ValidateReplacementMigrationBundle(bundle); err == nil || !strings.Contains(err.Error(), "replaces cycle") {
		t.Fatalf("expected replacement cycle failure, got %v", err)
	}
}

func TestReplacementMigrationBundleRequiresCompleteInvalidationClassCoverage(t *testing.T) {
	bundle := testReplacementMigrationBundle(t)
	bundle.InvalidationClasses = bundle.InvalidationClasses[:len(bundle.InvalidationClasses)-1]
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	if err := ValidateReplacementMigrationBundle(bundle); err == nil || !strings.Contains(err.Error(), "invalidation class coverage mismatch") {
		t.Fatalf("expected invalidation coverage failure, got %v", err)
	}
}

func TestReplacementMigrationBundleRequiresCompleteFeatureDisposition(t *testing.T) {
	bundle := testReplacementMigrationBundle(t)
	bundle.FeatureDispositions = bundle.FeatureDispositions[:len(bundle.FeatureDispositions)-1]
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	if err := ValidateReplacementMigrationBundle(bundle); err == nil || !strings.Contains(err.Error(), "feature disposition coverage mismatch") {
		t.Fatalf("expected feature disposition coverage failure, got %v", err)
	}
}

func TestReplacementMigrationBundleRejectsRequiredFeatureRemovalAgainstOntology(t *testing.T) {
	bundle := testReplacementMigrationBundle(t)
	bundle.SourceFeatureIDs = []string{"feature.required"}
	bundle.DestinationFeatureIDs = []string{"feature.other"}
	bundle.FeatureDispositions = []MigrationFeatureDisposition{{
		SourceFeatureID:    "feature.required",
		SourceFeatureClass: FeatureClassRequired,
		Disposition:        "removed_reviewed",
		EvidenceSHA256:     testMigrationSHA("required-removal"),
	}}
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)

	ontology := FeatureOntology{
		SchemaVersion:   FeatureOntologySchemaVersion,
		OntologyVersion: FoundationOntologyVersion,
		Features: []OntologyFeature{
			{FeatureID: "feature.other", Class: FeatureClassOptional},
			{FeatureID: "feature.required", Class: FeatureClassRequired},
		},
		ProposalOnly: true,
	}
	ontology.OntologySHA256 = featureOntologyIdentity(ontology)
	bundle.FeatureOntologySHA256 = ontology.OntologySHA256
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)

	if err := ValidateReplacementMigrationBundleAgainstOntology(bundle, ontology); err == nil || !strings.Contains(err.Error(), "may not be removed") {
		t.Fatalf("expected required-feature removal failure, got %v", err)
	}
}

func TestReplacementMigrationBundleRetainedLegacyRequiresExactIdentity(t *testing.T) {
	bundle := testReplacementMigrationBundle(t)
	legacy := testMigrationNode("legacy-base")
	bundle.SourceSet = append(bundle.SourceSet, legacy)
	bundle.DestinationSet = append(bundle.DestinationSet, legacy)
	bundle.SourceDispositions = append(bundle.SourceDispositions, MigrationSourceDisposition{
		CandidateID:    "legacy-base",
		Disposition:    "retain_required_legacy",
		EvidenceSHA256: testMigrationSHA("legacy-disposition"),
	})
	canonical, err := CanonicalizeReplacementMigrationBundle(bundle)
	if err != nil {
		t.Fatalf("canonical valid retained legacy bundle: %v", err)
	}
	bundle = canonical
	for i := range bundle.DestinationSet {
		if bundle.DestinationSet[i].CandidateID == "legacy-base" {
			bundle.DestinationSet[i].VersionIdentitySHA256 = testMigrationSHA("legacy-drift")
		}
	}
	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	if err := ValidateReplacementMigrationBundle(bundle); err == nil || !strings.Contains(err.Error(), "identity drifted") {
		t.Fatalf("expected retained legacy identity drift failure, got %v", err)
	}
}

func TestReplacementMigrationBundleIsDeterministicAcrossInputOrder(t *testing.T) {
	want := testReplacementMigrationBundle(t)
	input := want
	input.BundleSHA256 = ""
	input.SourceSet = reverseMigrationNodes(input.SourceSet)
	input.DestinationSet = reverseMigrationNodes(input.DestinationSet)
	input.SourceDispositions = reverseMigrationSourceDispositions(input.SourceDispositions)
	input.Relations = reverseMigrationRelations(input.Relations)
	for i := range input.Relations {
		input.Relations[i].SourceCandidateIDs = reverseStrings(input.Relations[i].SourceCandidateIDs)
		input.Relations[i].DestinationCandidateIDs = reverseStrings(input.Relations[i].DestinationCandidateIDs)
	}
	input.SourceFeatureIDs = reverseStrings(input.SourceFeatureIDs)
	input.DestinationFeatureIDs = reverseStrings(input.DestinationFeatureIDs)
	input.FeatureDispositions = reverseMigrationFeatureDispositions(input.FeatureDispositions)
	input.InvalidationClasses = reverseMigrationInvalidationClasses(input.InvalidationClasses)

	got, err := CanonicalizeReplacementMigrationBundle(input)
	if err != nil {
		t.Fatalf("CanonicalizeReplacementMigrationBundle() error = %v", err)
	}
	if got.BundleSHA256 != want.BundleSHA256 {
		t.Fatalf("bundle identity changed across input order: got %s want %s", got.BundleSHA256, want.BundleSHA256)
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("canonical bundle changed across input order")
	}
}

func testReplacementMigrationBundle(t *testing.T) ReplacementMigrationBundle {
	t.Helper()
	bundle := ReplacementMigrationBundle{
		SchemaVersion:          ReplacementMigrationBundleSchemaVersion,
		BaselineSetGraphSHA256: testMigrationSHA("baseline"),
		FeatureOntologySHA256:  testMigrationSHA("ontology"),
		SourceSet: []MigrationNode{
			testMigrationNode("old-a"),
			testMigrationNode("old-b"),
			testMigrationNode("old-c"),
		},
		DestinationSet: []MigrationNode{
			testMigrationNode("new-c"),
			testMigrationNode("new-d"),
			testMigrationNode("new-e"),
		},
		SourceDispositions: []MigrationSourceDisposition{
			{CandidateID: "old-a", Disposition: "replace", EvidenceSHA256: testMigrationSHA("disp-old-a")},
			{CandidateID: "old-b", Disposition: "replace", EvidenceSHA256: testMigrationSHA("disp-old-b")},
			{CandidateID: "old-c", Disposition: "replace", EvidenceSHA256: testMigrationSHA("disp-old-c")},
		},
		Relations: []MigrationRelation{
			{Relationship: "replaces", SourceCandidateIDs: []string{"old-a", "old-b"}, DestinationCandidateIDs: []string{"new-c"}, EvidenceSHA256: testMigrationSHA("many-to-one")},
			{Relationship: "replaces", SourceCandidateIDs: []string{"old-c"}, DestinationCandidateIDs: []string{"new-d", "new-e"}, EvidenceSHA256: testMigrationSHA("one-to-many")},
		},
		SourceFeatureIDs:      []string{"feature.a", "feature.b"},
		DestinationFeatureIDs: []string{"feature.a", "feature.b"},
		FeatureDispositions: []MigrationFeatureDisposition{
			{SourceFeatureID: "feature.a", SourceFeatureClass: FeatureClassRequired, Disposition: "retained", DestinationFeatureIDs: []string{"feature.a"}, EvidenceSHA256: testMigrationSHA("feature-a")},
			{SourceFeatureID: "feature.b", SourceFeatureClass: FeatureClassOptional, Disposition: "retained", DestinationFeatureIDs: []string{"feature.b"}, EvidenceSHA256: testMigrationSHA("feature-b")},
		},
		ProposalOnly: true,
	}
	for _, class := range requiredMigrationInvalidationClasses {
		bundle.InvalidationClasses = append(bundle.InvalidationClasses, MigrationInvalidationClass{
			Class:          class,
			Disposition:    "review_required",
			EvidenceSHA256: testMigrationSHA("invalidation-" + class),
		})
	}
	canonical, err := CanonicalizeReplacementMigrationBundle(bundle)
	if err != nil {
		t.Fatalf("canonical test bundle: %v", err)
	}
	return canonical
}

func testMigrationNode(candidateID string) MigrationNode {
	return MigrationNode{
		CandidateID:             candidateID,
		CandidateIdentitySHA256: testMigrationSHA(candidateID + "-candidate"),
		ProviderIdentitySHA256:  testMigrationSHA(candidateID + "-provider"),
		ModIdentitySHA256:       testMigrationSHA(candidateID + "-mod"),
		FileIdentitySHA256:      testMigrationSHA(candidateID + "-file"),
		ArchiveContentSHA256:    testMigrationSHA(candidateID + "-archive"),
		RuntimeIdentitySHA256:   testMigrationSHA(candidateID + "-runtime"),
		SKSEABIIdentitySHA256:   testMigrationSHA(candidateID + "-skse-abi"),
		ToolIdentitySHA256:      testMigrationSHA(candidateID + "-tool"),
		VersionIdentitySHA256:   testMigrationSHA(candidateID + "-version"),
	}
}

func testMigrationSHA(value string) string {
	sum := sha256.Sum256([]byte(value))
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func reverseStrings(values []string) []string {
	out := append([]string(nil), values...)
	for left, right := 0, len(out)-1; left < right; left, right = left+1, right-1 {
		out[left], out[right] = out[right], out[left]
	}
	return out
}

func reverseMigrationNodes(values []MigrationNode) []MigrationNode {
	out := append([]MigrationNode(nil), values...)
	for left, right := 0, len(out)-1; left < right; left, right = left+1, right-1 {
		out[left], out[right] = out[right], out[left]
	}
	return out
}

func reverseMigrationSourceDispositions(values []MigrationSourceDisposition) []MigrationSourceDisposition {
	out := append([]MigrationSourceDisposition(nil), values...)
	for left, right := 0, len(out)-1; left < right; left, right = left+1, right-1 {
		out[left], out[right] = out[right], out[left]
	}
	return out
}

func reverseMigrationRelations(values []MigrationRelation) []MigrationRelation {
	out := append([]MigrationRelation(nil), values...)
	for left, right := 0, len(out)-1; left < right; left, right = left+1, right-1 {
		out[left], out[right] = out[right], out[left]
	}
	return out
}

func reverseMigrationFeatureDispositions(values []MigrationFeatureDisposition) []MigrationFeatureDisposition {
	out := append([]MigrationFeatureDisposition(nil), values...)
	for left, right := 0, len(out)-1; left < right; left, right = left+1, right-1 {
		out[left], out[right] = out[right], out[left]
	}
	return out
}

func reverseMigrationInvalidationClasses(values []MigrationInvalidationClass) []MigrationInvalidationClass {
	out := append([]MigrationInvalidationClass(nil), values...)
	for left, right := 0, len(out)-1; left < right; left, right = left+1, right-1 {
		out[left], out[right] = out[right], out[left]
	}
	return out
}
