package transitivemastersourcebinding

import (
	"encoding/json"
	"errors"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/transitivemasterrequirements"
)

func testOptions() Options {
	return Options{
		MaxTransitiveMasters: 16,
		MaxMasterReferences:  64,
		MaxSourceBytes:       1 << 20,
		MaxTotalBoundBytes:   4 << 20,
		MaxRationaleBytes:    1024,
	}
}

func validSource() transitivemasterrequirements.Document {
	hash := strings.Repeat("A", 64)
	source := transitivemasterrequirements.Document{
		SchemaVersion:                           transitivemasterrequirements.SchemaVersion,
		Provider:                                "nexusmods",
		GameDomain:                              "skyrimspecialedition",
		SourceDispositionDocumentSHA256:         hash,
		SourceTransitiveMasterDispositionSHA256: hash,
		SourceExternalMasterDependencyFrontierSHA256: hash,
		SourceExternalMasterRequirementsSHA256:       hash,
		SourcePluginDependencySurfaceSHA256:          hash,
		DestinationID:                                "modops-dev-0123456789abcdef0123456789abcdef",
		PlatformRequirements: []transitivemasterrequirements.MasterRequirement{
			{Name: "Skyrim.esm", ReferencedBy: []string{"Root.esm"}, ReferenceCount: 1},
		},
		ExternalRequirements: []transitivemasterrequirements.MasterRequirement{
			{Name: "Dependency.esm", ReferencedBy: []string{"Root.esm"}, ReferenceCount: 1},
		},
		BlockedRequirements:                   []transitivemasterrequirements.MasterRequirement{},
		DistinctTransitiveMasterCount:         2,
		TransitiveMasterReferenceCount:        2,
		ExpectedPlatformMasterCount:           1,
		ExpectedExternalMasterCount:           1,
		BlockedDependencyCount:                0,
		DependencySetAdmissible:               true,
		ExactDispositionCoverageRevalidated:   true,
		TransitiveMasterNameCasingUnambiguous: true,
		DeterministicRequirementOrdering:      true,
		ExternalMasterResolutionAuthorized:    false,
		ReadOnlyPlanning:                      true,
		DevelopmentOnly:                       true,
	}
	source.TransitiveMasterRequirementsSHA256 = requirementsSHA256(source)
	return source
}

func marshalSource(t *testing.T, source transitivemasterrequirements.Document) []byte {
	t.Helper()
	data, err := json.Marshal(source)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func validReview(t *testing.T, sourceBytes []byte, source transitivemasterrequirements.Document) ReviewDocument {
	t.Helper()
	return ReviewDocument{
		SchemaVersion:                            ReviewSchemaVersion,
		RequirementsDocumentSHA256:               sha256Upper(sourceBytes),
		SourceTransitiveMasterRequirementsSHA256: source.TransitiveMasterRequirementsSHA256,
		BindingReviews: []BindingReview{
			{
				MasterName:   "Dependency.esm",
				Decision:     DecisionBindStagedSource,
				CandidateID:  "candidate-1",
				ArtifactKey:  strings.Repeat("B", 64),
				RelativePath: "artifact/Dependency.esm",
				SizeBytes:    4096,
				SHA256:       strings.Repeat("C", 64),
				Reviewed:     true,
				Rationale:    "Reviewed source identity.",
			},
		},
	}
}

func marshalReview(t *testing.T, review ReviewDocument) []byte {
	t.Helper()
	data, err := json.Marshal(review)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func TestBuildAcceptedBinding(t *testing.T) {
	source := validSource()
	sourceBytes := marshalSource(t, source)
	review := validReview(t, sourceBytes, source)

	document, err := Build(sourceBytes, marshalReview(t, review), testOptions())
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if !document.SourceIdentityBindingsComplete || !document.DependencySetAdmissible || document.StagedSourceBytesVerified || document.ExternalMasterResolutionAuthorized {
		t.Fatalf("unexpected safety state: %+v", document)
	}
	if document.BoundExternalMasterCount != 1 || document.BoundSourceBytes != 4096 || document.TransitiveMasterSourceBindingSHA256 == "" {
		t.Fatalf("unexpected binding summary: %+v", document)
	}
	encoded, err := json.Marshal(document)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(encoded), review.BindingReviews[0].Rationale) {
		t.Fatal("raw review rationale serialized")
	}
}

func TestBuildRejectsRequirementsSemanticHashDrift(t *testing.T) {
	source := validSource()
	source.TransitiveMasterRequirementsSHA256 = strings.Repeat("D", 64)
	sourceBytes := marshalSource(t, source)
	review := validReview(t, sourceBytes, source)

	_, err := Build(sourceBytes, marshalReview(t, review), testOptions())
	if !errors.Is(err, ErrRequirementsHash) {
		t.Fatalf("Build() error = %v, want ErrRequirementsHash", err)
	}
}

func TestBuildRejectsMasterBasenameMismatch(t *testing.T) {
	source := validSource()
	sourceBytes := marshalSource(t, source)
	review := validReview(t, sourceBytes, source)
	review.BindingReviews[0].RelativePath = "artifact/Other.esm"

	_, err := Build(sourceBytes, marshalReview(t, review), testOptions())
	if !errors.Is(err, ErrSourceIdentity) {
		t.Fatalf("Build() error = %v, want ErrSourceIdentity", err)
	}
}

func TestBuildReviewBlockFailsClosed(t *testing.T) {
	source := validSource()
	sourceBytes := marshalSource(t, source)
	review := validReview(t, sourceBytes, source)
	review.BindingReviews[0] = BindingReview{
		MasterName: "Dependency.esm",
		Decision:   DecisionBlockRequirement,
		Reviewed:   true,
		Rationale:  "Blocked pending a trustworthy source.",
	}

	document, err := Build(sourceBytes, marshalReview(t, review), testOptions())
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if document.SourceIdentityBindingsComplete || document.DependencySetAdmissible || document.ReviewBlockedExternalMasterCount != 1 {
		t.Fatalf("review block did not fail closed: %+v", document)
	}
}

func TestBuildRejectsUnsafeRelativePath(t *testing.T) {
	source := validSource()
	sourceBytes := marshalSource(t, source)
	review := validReview(t, sourceBytes, source)
	review.BindingReviews[0].RelativePath = "../Dependency.esm"

	_, err := Build(sourceBytes, marshalReview(t, review), testOptions())
	if !errors.Is(err, ErrUnsafeReview) {
		t.Fatalf("Build() error = %v, want ErrUnsafeReview", err)
	}
}
