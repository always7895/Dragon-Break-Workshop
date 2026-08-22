package transitivemasterreview

import (
	"encoding/json"
	"errors"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/externalmasterdependencyfrontier"
)

func testOptions() Options {
	return Options{
		MaxExternalMasters:      16,
		MaxFrontierMasters:      16,
		MaxMasterReferences:     64,
		MaxReviewRationaleBytes: 4096,
	}
}

func testFrontier(t *testing.T) ([]byte, externalmasterdependencyfrontier.Document) {
	t.Helper()
	const hashA = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
	const hashB = "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB"
	const hashC = "CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC"
	const hashD = "DDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD"

	nodes := []externalmasterdependencyfrontier.ExternalMasterNode{
		{
			MasterName:   "Alpha.esm",
			CandidateID:  "candidate-alpha",
			ArtifactKey:  hashD,
			RelativePath: "Alpha.esm",
			SizeBytes:    12,
			SHA256:       hashA,
			Dependencies: []externalmasterdependencyfrontier.DependencyRef{
				{Name: "Beta.esm", Class: externalmasterdependencyfrontier.DependencyUnresolved},
				{Name: "Skyrim.esm", Class: externalmasterdependencyfrontier.DependencyPlatform, ResolvedMasterName: "Skyrim.esm"},
			},
			DependencyCount: 2,
		},
	}
	frontier := []externalmasterdependencyfrontier.FrontierRequirement{
		{Name: "Beta.esm", ReferencedBy: []string{"Alpha.esm"}, ReferenceCount: 1},
	}
	source := externalmasterdependencyfrontier.Document{
		SchemaVersion:                          externalmasterdependencyfrontier.SchemaVersion,
		Provider:                               "nexusmods",
		GameDomain:                             "skyrimspecialedition",
		SourceVerificationDocumentSHA256:       hashA,
		SourceExternalMasterVerificationSHA256: hashB,
		SourceExternalMasterRequirementsSHA256: hashC,
		SourcePluginDependencySurfaceSHA256:    hashD,
		DestinationID:                          "modops-dev-0123456789abcdef0123456789abcdef",
		ExternalMasters:                        nodes,
		TransitiveFrontier:                     frontier,
		VerifiedExternalMasterCount:            1,
		ParsedExternalMasterBytes:              12,
		TotalMasterReferenceCount:              2,
		PlatformMasterReferenceCount:           1,
		VerifiedExternalReferenceCount:         0,
		UnresolvedTransitiveReferenceCount:     1,
		TransitiveFrontierMasterCount:          1,
		ExactVerifiedSourceCoverageRechecked:   true,
		SourceFileIdentityRechecked:            true,
		TES4HeadersParsed:                      true,
		MasterReferencesInventoried:            true,
		DependencyNamesUnambiguous:             true,
		ExternalDependencyGraphAcyclic:         true,
		DependencyClosureComplete:              false,
		ReadOnlyAudit:                          true,
		FilesystemReadsMade:                    true,
		FilesystemWritesMade:                   false,
		ProviderCallsMade:                      false,
		NetworkCallsMade:                       false,
		ExternalMasterResolutionAuthorized:     false,
		Installation:                           false,
		FormalProfileWrite:                     false,
		ModActivation:                          false,
		LOOTApply:                              false,
		LoadOrderPlanning:                      false,
		LoadOrderApply:                         false,
		RuntimeSupervisorIntegration:           false,
		CloudAutomaticInvocation:               false,
		ProductionScopeIncluded:                false,
		DevelopmentOnly:                        true,
	}
	source.ExternalMasterDependencyFrontierSHA256 = dependencyFrontierSHA256(
		source.SourceVerificationDocumentSHA256,
		source.SourceExternalMasterVerificationSHA256,
		source.ExternalMasters,
		source.TransitiveFrontier,
	)
	data, err := json.Marshal(source)
	if err != nil {
		t.Fatal(err)
	}
	return data, source
}

func reviewBytes(t *testing.T, sourceBytes []byte, source externalmasterdependencyfrontier.Document, disposition, name string) []byte {
	t.Helper()
	review := ReviewDocument{
		SchemaVersion:                                ReviewSchemaVersion,
		SourceDependencyFrontierDocumentSHA256:       sha256Upper(sourceBytes),
		SourceExternalMasterDependencyFrontierSHA256: source.ExternalMasterDependencyFrontierSHA256,
		Decisions: []ReviewDecision{
			{Name: name, Disposition: disposition, ReviewCompleted: true, Rationale: "Reviewed transitive dependency identity."},
		},
	}
	data, err := json.Marshal(review)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func TestBuildReviewedTransitiveDisposition(t *testing.T) {
	sourceBytes, source := testFrontier(t)
	review := reviewBytes(t, sourceBytes, source, DispositionExpectedExternalMaster, "Beta.esm")
	doc, err := Build(sourceBytes, review, testOptions())
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if doc.TransitiveFrontierMasterCount != 1 || doc.TransitiveFrontierReferenceCount != 1 {
		t.Fatalf("unexpected frontier counts: %+v", doc)
	}
	if doc.ExpectedExternalMasterCount != 1 || doc.ExpectedPlatformMasterCount != 0 || doc.BlockedDependencyCount != 0 || !doc.DependencySetAdmissible {
		t.Fatalf("unexpected disposition counts: %+v", doc)
	}
	if len(doc.TransitiveDependencies) != 1 || doc.TransitiveDependencies[0].Name != "Beta.esm" || doc.TransitiveDependencies[0].Disposition != DispositionExpectedExternalMaster {
		t.Fatalf("unexpected disposition: %+v", doc.TransitiveDependencies)
	}
	if !validUpperHex64(doc.TransitiveMasterDispositionSHA256) || doc.RawReviewRationaleSerialized {
		t.Fatalf("unsafe output flags: %+v", doc)
	}
	encoded, err := json.Marshal(doc)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(encoded), "Reviewed transitive dependency identity") || strings.Contains(string(encoded), `"rationale"`) {
		t.Fatalf("raw rationale leaked into output: %s", encoded)
	}
}

func TestBuildBlockedDependencyFailsClosed(t *testing.T) {
	sourceBytes, source := testFrontier(t)
	review := reviewBytes(t, sourceBytes, source, DispositionBlockDependency, "Beta.esm")
	doc, err := Build(sourceBytes, review, testOptions())
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if doc.BlockedDependencyCount != 1 || doc.DependencySetAdmissible {
		t.Fatalf("blocked dependency did not fail closed: %+v", doc)
	}
}

func TestBuildRejectsCaseDriftInReviewedIdentity(t *testing.T) {
	sourceBytes, source := testFrontier(t)
	review := reviewBytes(t, sourceBytes, source, DispositionExpectedExternalMaster, "beta.esm")
	_, err := Build(sourceBytes, review, testOptions())
	if !errors.Is(err, ErrReviewCoverage) {
		t.Fatalf("Build() error = %v, want %v", err, ErrReviewCoverage)
	}
}

func TestBuildRejectsTamperedFrontierCounts(t *testing.T) {
	_, source := testFrontier(t)
	source.UnresolvedTransitiveReferenceCount++
	tampered, err := json.Marshal(source)
	if err != nil {
		t.Fatal(err)
	}
	review := reviewBytes(t, tampered, source, DispositionExpectedExternalMaster, "Beta.esm")
	_, err = Build(tampered, review, testOptions())
	if !errors.Is(err, ErrUnsafeFrontier) {
		t.Fatalf("Build() error = %v, want %v", err, ErrUnsafeFrontier)
	}
}

func TestBuildRejectsMissingReviewCoverage(t *testing.T) {
	sourceBytes, source := testFrontier(t)
	review := ReviewDocument{
		SchemaVersion:                                ReviewSchemaVersion,
		SourceDependencyFrontierDocumentSHA256:       sha256Upper(sourceBytes),
		SourceExternalMasterDependencyFrontierSHA256: source.ExternalMasterDependencyFrontierSHA256,
		Decisions: nil,
	}
	reviewData, err := json.Marshal(review)
	if err != nil {
		t.Fatal(err)
	}
	_, err = Build(sourceBytes, reviewData, testOptions())
	if !errors.Is(err, ErrReviewCoverage) {
		t.Fatalf("Build() error = %v, want %v", err, ErrReviewCoverage)
	}
}

func TestBuildRejectsOversizedRationale(t *testing.T) {
	sourceBytes, source := testFrontier(t)
	review := ReviewDocument{
		SchemaVersion:                                ReviewSchemaVersion,
		SourceDependencyFrontierDocumentSHA256:       sha256Upper(sourceBytes),
		SourceExternalMasterDependencyFrontierSHA256: source.ExternalMasterDependencyFrontierSHA256,
		Decisions: []ReviewDecision{
			{Name: "Beta.esm", Disposition: DispositionExpectedExternalMaster, ReviewCompleted: true, Rationale: strings.Repeat("x", 9)},
		},
	}
	reviewData, err := json.Marshal(review)
	if err != nil {
		t.Fatal(err)
	}
	options := testOptions()
	options.MaxReviewRationaleBytes = 8
	_, err = Build(sourceBytes, reviewData, options)
	if !errors.Is(err, ErrReviewDecision) {
		t.Fatalf("Build() error = %v, want %v", err, ErrReviewDecision)
	}
}

func TestBuildRejectsResolvedMasterAliasDrift(t *testing.T) {
	_, source := testFrontier(t)
	source.ExternalMasters[0].Dependencies[1].ResolvedMasterName = "Update.esm"
	source.ExternalMasterDependencyFrontierSHA256 = dependencyFrontierSHA256(
		source.SourceVerificationDocumentSHA256,
		source.SourceExternalMasterVerificationSHA256,
		source.ExternalMasters,
		source.TransitiveFrontier,
	)
	tampered, err := json.Marshal(source)
	if err != nil {
		t.Fatal(err)
	}
	review := reviewBytes(t, tampered, source, DispositionExpectedExternalMaster, "Beta.esm")
	_, err = Build(tampered, review, testOptions())
	if !errors.Is(err, ErrUnsafeFrontier) {
		t.Fatalf("Build() error = %v, want %v", err, ErrUnsafeFrontier)
	}
}
