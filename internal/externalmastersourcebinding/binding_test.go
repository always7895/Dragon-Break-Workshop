package externalmastersourcebinding

import (
	"encoding/json"
	"errors"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/externalmasterrequirements"
)

func TestBuildBoundExternalMasterAdmissible(t *testing.T) {
	source := validRequirements()
	sourceBytes := encodeRequirements(t, source)
	review := validReview(sourceBytes, source)
	reviewBytes := mustJSON(t, review)

	doc, err := Build(sourceBytes, reviewBytes, testOptions())
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if !doc.DependencySetAdmissible || !doc.SourceIdentityBindingsComplete || doc.BoundExternalMasterCount != 1 || doc.ReviewBlockedExternalMasterCount != 0 {
		t.Fatalf("unexpected admission state: %+v", doc)
	}
	if len(doc.ExternalBindings) != 1 || !doc.ExternalBindings[0].SourceBound || doc.ExternalBindings[0].RelativePath != "Data/External.esm" {
		t.Fatalf("unexpected binding: %+v", doc.ExternalBindings)
	}
	if doc.StagedSourceBytesVerified || doc.ExternalMasterResolutionAuthorized || doc.FilesystemReadsMade || doc.FilesystemWritesMade || doc.Installation || doc.LoadOrderPlanning || !doc.DevelopmentOnly {
		t.Fatalf("safety boundary opened: %+v", doc)
	}
	if !validUpperHex64(doc.SourceRequirementsDocumentSHA256) || !validUpperHex64(doc.ReviewDocumentSHA256) || !validUpperHex64(doc.ExternalMasterSourceBindingSHA256) {
		t.Fatalf("missing deterministic identities: %+v", doc)
	}
	encoded := string(mustJSON(t, doc))
	if strings.Contains(encoded, review.BindingReviews[0].Rationale) {
		t.Fatalf("raw rationale serialized: %s", encoded)
	}
}

func TestBuildReviewBlockMakesSetInadmissible(t *testing.T) {
	source := validRequirements()
	sourceBytes := encodeRequirements(t, source)
	review := validReview(sourceBytes, source)
	review.BindingReviews[0] = BindingReview{
		MasterName: "External.esm",
		Decision:   DecisionBlockRequirement,
		Reviewed:   true,
		Rationale:  "source identity not sufficiently established",
	}

	doc, err := Build(sourceBytes, mustJSON(t, review), testOptions())
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if doc.DependencySetAdmissible || doc.SourceIdentityBindingsComplete || doc.ReviewBlockedExternalMasterCount != 1 || doc.BoundExternalMasterCount != 0 {
		t.Fatalf("blocked review was admitted: %+v", doc)
	}
	if doc.ExternalBindings[0].SourceBound || doc.ExternalBindings[0].ArtifactKey != "" || doc.ExternalBindings[0].SizeBytes != 0 {
		t.Fatalf("blocked binding retained source identity: %+v", doc.ExternalBindings[0])
	}
}

func TestBuildUpstreamBlockRemainsInadmissible(t *testing.T) {
	source := validRequirements()
	source.BlockedRequirements = []externalmasterrequirements.MasterRequirement{
		{Name: "Blocked.esm", ReferencedBy: []string{"mods/C.esp"}, ReferenceCount: 1},
	}
	source.BlockedExternalMasterCount = 1
	source.DistinctExternalMasterCount = 3
	source.ExternalMasterReferenceCount = 3
	source.DependencySetAdmissible = false
	sourceBytes := encodeRequirements(t, source)
	review := validReview(sourceBytes, source)

	doc, err := Build(sourceBytes, mustJSON(t, review), testOptions())
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if doc.DependencySetAdmissible || len(doc.UpstreamBlockedRequirements) != 1 {
		t.Fatalf("upstream block was lost: %+v", doc)
	}
}

func TestBuildRejectsRequirementsHashDrift(t *testing.T) {
	source := validRequirements()
	source.ExternalMasterRequirementsSHA256 = hex64('F')
	sourceBytes := mustJSON(t, source)
	review := validReview(sourceBytes, source)

	_, err := Build(sourceBytes, mustJSON(t, review), testOptions())
	if !errors.Is(err, ErrRequirementsHash) {
		t.Fatalf("Build() error = %v, want %v", err, ErrRequirementsHash)
	}
}

func TestBuildRejectsReviewDocumentBindingDrift(t *testing.T) {
	source := validRequirements()
	sourceBytes := encodeRequirements(t, source)
	review := validReview(sourceBytes, source)
	review.RequirementsDocumentSHA256 = hex64('E')

	_, err := Build(sourceBytes, mustJSON(t, review), testOptions())
	if !errors.Is(err, ErrReviewCoverage) {
		t.Fatalf("Build() error = %v, want %v", err, ErrReviewCoverage)
	}
}

func TestBuildRejectsMissingReviewCoverage(t *testing.T) {
	source := validRequirements()
	sourceBytes := encodeRequirements(t, source)
	review := validReview(sourceBytes, source)
	review.BindingReviews = nil

	_, err := Build(sourceBytes, mustJSON(t, review), testOptions())
	if !errors.Is(err, ErrReviewCoverage) {
		t.Fatalf("Build() error = %v, want %v", err, ErrReviewCoverage)
	}
}

func TestBuildRejectsUnsafeSourcePath(t *testing.T) {
	source := validRequirements()
	sourceBytes := encodeRequirements(t, source)
	review := validReview(sourceBytes, source)
	review.BindingReviews[0].RelativePath = "../External.esm"

	_, err := Build(sourceBytes, mustJSON(t, review), testOptions())
	if !errors.Is(err, ErrUnsafeReview) {
		t.Fatalf("Build() error = %v, want %v", err, ErrUnsafeReview)
	}
}

func TestBuildRejectsMasterBasenameMismatch(t *testing.T) {
	source := validRequirements()
	sourceBytes := encodeRequirements(t, source)
	review := validReview(sourceBytes, source)
	review.BindingReviews[0].RelativePath = "Data/Other.esm"

	_, err := Build(sourceBytes, mustJSON(t, review), testOptions())
	if !errors.Is(err, ErrSourceIdentity) {
		t.Fatalf("Build() error = %v, want %v", err, ErrSourceIdentity)
	}
}

func TestBuildRejectsSourceByteLimit(t *testing.T) {
	source := validRequirements()
	sourceBytes := encodeRequirements(t, source)
	review := validReview(sourceBytes, source)
	options := testOptions()
	options.MaxSourceBytes = 10

	_, err := Build(sourceBytes, mustJSON(t, review), options)
	if !errors.Is(err, ErrUnsafeReview) && !errors.Is(err, ErrVerificationLimit) {
		t.Fatalf("Build() error = %v, want source size rejection", err)
	}
}

func TestBuildRejectsOpenedRequirementsSafetyBoundary(t *testing.T) {
	source := validRequirements()
	source.ExternalMasterResolutionAuthorized = true
	sourceBytes := encodeRequirements(t, source)
	review := validReview(sourceBytes, source)

	_, err := Build(sourceBytes, mustJSON(t, review), testOptions())
	if !errors.Is(err, ErrUnsafeRequirements) {
		t.Fatalf("Build() error = %v, want %v", err, ErrUnsafeRequirements)
	}
}

func TestBuildRejectsUnknownReviewFields(t *testing.T) {
	source := validRequirements()
	sourceBytes := encodeRequirements(t, source)
	review := validReview(sourceBytes, source)
	reviewBytes := mustJSON(t, review)
	reviewBytes = append(reviewBytes[:len(reviewBytes)-1], []byte(`,"unexpected":true}`)...)

	_, err := Build(sourceBytes, reviewBytes, testOptions())
	if !errors.Is(err, ErrInvalidInput) {
		t.Fatalf("Build() error = %v, want %v", err, ErrInvalidInput)
	}
}

func validRequirements() externalmasterrequirements.Document {
	source := externalmasterrequirements.Document{
		SchemaVersion:                         externalmasterrequirements.SchemaVersion,
		Provider:                              providerNexusMods,
		GameDomain:                            "skyrimspecialedition",
		SourceDispositionDocumentSHA256:       hex64('A'),
		SourceExternalMasterDispositionSHA256: hex64('B'),
		SourcePluginDependencySurfaceSHA256:   hex64('C'),
		DestinationID:                         "modops-dev-0123456789abcdef0123456789abcdef",
		PlatformRequirements: []externalmasterrequirements.MasterRequirement{
			{Name: "Skyrim.esm", ReferencedBy: []string{"mods/A.esp"}, ReferenceCount: 1},
		},
		ExternalRequirements: []externalmasterrequirements.MasterRequirement{
			{Name: "External.esm", ReferencedBy: []string{"mods/B.esp"}, ReferenceCount: 1},
		},
		BlockedRequirements:                 nil,
		DistinctExternalMasterCount:         2,
		ExternalMasterReferenceCount:        2,
		ExpectedPlatformMasterCount:         1,
		ExpectedExternalMasterCount:         1,
		BlockedExternalMasterCount:          0,
		DependencySetAdmissible:             true,
		ExactDispositionCoverageRevalidated: true,
		ExternalMasterNameCasingUnambiguous: true,
		DeterministicRequirementOrdering:    true,
		ExternalMasterResolutionAuthorized:  false,
		ReadOnlyPlanning:                    true,
		FilesystemReadsMade:                 false,
		FilesystemWritesMade:                false,
		ProviderCallsMade:                   false,
		NetworkCallsMade:                    false,
		Installation:                        false,
		FormalProfileWrite:                  false,
		ModActivation:                       false,
		LOOTApply:                           false,
		LoadOrderPlanning:                   false,
		LoadOrderApply:                      false,
		RuntimeSupervisorIntegration:        false,
		CloudAutomaticInvocation:            false,
		ProductionScopeIncluded:             false,
		DevelopmentOnly:                     true,
	}
	source.ExternalMasterRequirementsSHA256 = requirementsSHA256(source)
	return source
}

func validReview(sourceBytes []byte, source externalmasterrequirements.Document) ReviewDocument {
	return ReviewDocument{
		SchemaVersion:                          ReviewSchemaVersion,
		RequirementsDocumentSHA256:             sha256Upper(sourceBytes),
		SourceExternalMasterRequirementsSHA256: requirementsSHA256(source),
		BindingReviews: []BindingReview{
			{
				MasterName:   "External.esm",
				Decision:     DecisionBindStagedSource,
				CandidateID:  "candidate-external",
				ArtifactKey:  hex64('D'),
				RelativePath: "Data/External.esm",
				SizeBytes:    4096,
				SHA256:       hex64('E'),
				Reviewed:     true,
				Rationale:    "reviewed staged source identity",
			},
		},
	}
}

func encodeRequirements(t *testing.T, source externalmasterrequirements.Document) []byte {
	t.Helper()
	source.ExternalMasterRequirementsSHA256 = requirementsSHA256(source)
	return mustJSON(t, source)
}

func testOptions() Options {
	return Options{
		MaxExternalMasters:  32,
		MaxMasterReferences: 64,
		MaxSourceBytes:       16 << 20,
		MaxTotalBoundBytes:   64 << 20,
		MaxRationaleBytes:    2048,
	}
}

func mustJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func hex64(r byte) string {
	value := make([]byte, 64)
	for i := range value {
		value[i] = r
	}
	return string(value)
}
