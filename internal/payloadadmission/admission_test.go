package payloadadmission

import (
	"encoding/json"
	"errors"
	"testing"

	"skyrimmodops/supervisor/internal/contentdisposition"
	"skyrimmodops/supervisor/internal/stagedcontent"
)

const (
	testArtifact = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
	testHashA    = "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB"
	testHashB    = "CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC"
	testHashC    = "DDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD"
)

func TestBuildEligibleStaticAndReviewedNativePE(t *testing.T) {
	source := baseDisposition([]contentdisposition.FileDisposition{
		file("textures/example.dds", stagedcontent.CategoryGameAsset, false, contentdisposition.DecisionNotRequired, testHashA),
		file("SKSE/Plugins/example.dll", stagedcontent.CategoryNativePE, true, contentdisposition.DecisionApprove, testHashB),
	})
	source.RequiredReviewFileCount = 1
	source.ApprovedReviewFileCount = 1

	result := mustBuild(t, source)
	if !result.AllArtifactsStaticLayoutEligible || result.StaticLayoutEligibleFileCount != 2 || result.BlockedFileCount != 0 {
		t.Fatalf("unexpected admission summary: %+v", result)
	}
	for _, got := range result.Entries[0].Files {
		if got.Category == stagedcontent.CategoryNativePE && (got.HandlingClass != HandlingNativePEReviewed || !got.StaticLayoutEligible) {
			t.Fatalf("reviewed native PE handling drift: %+v", got)
		}
	}
	assertSafetyBoundary(t, result)
}

func TestBuildFailClosedHandlingClasses(t *testing.T) {
	tests := []struct {
		name     string
		category string
		decision string
		handling string
	}{
		{"installer", stagedcontent.CategoryInstallerControl, contentdisposition.DecisionApprove, HandlingInstallerInterpreterRequired},
		{"host-script", stagedcontent.CategoryHostScript, contentdisposition.DecisionApprove, HandlingHostExecutionUnsupported},
		{"host-package", stagedcontent.CategoryHostPackage, contentdisposition.DecisionApprove, HandlingHostExecutionUnsupported},
		{"unknown", stagedcontent.CategoryUnknown, contentdisposition.DecisionApprove, HandlingUnknownUnsupported},
		{"rejected-native", stagedcontent.CategoryNativePE, contentdisposition.DecisionReject, HandlingRejectedReview},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			source := baseDisposition([]contentdisposition.FileDisposition{file("payload/item.bin", tt.category, true, tt.decision, testHashA)})
			source.RequiredReviewFileCount = 1
			if tt.decision == contentdisposition.DecisionApprove {
				source.ApprovedReviewFileCount = 1
			} else {
				source.RejectedReviewFileCount = 1
				source.AllRequiredReviewsApproved = false
			}
			result := mustBuild(t, source)
			got := result.Entries[0].Files[0]
			if got.HandlingClass != tt.handling || got.StaticLayoutEligible || result.AllArtifactsStaticLayoutEligible {
				t.Fatalf("content was not blocked as required: %+v", result)
			}
		})
	}
}

func TestBuildRejectsUnsafeDisposition(t *testing.T) {
	base := func() contentdisposition.Result {
		return baseDisposition([]contentdisposition.FileDisposition{file("textures/example.dds", stagedcontent.CategoryGameAsset, false, contentdisposition.DecisionNotRequired, testHashA)})
	}
	tests := []struct {
		name string
		edit func(*contentdisposition.Result)
		want error
	}{
		{"review-decision-mismatch", func(s *contentdisposition.Result) {
			s.Entries[0].Files[0].ReviewDecision = contentdisposition.DecisionApprove
		}, ErrUnsafeDisposition},
		{"review-requirement-drift", func(s *contentdisposition.Result) { s.Entries[0].Files[0].Category = stagedcontent.CategoryNativePE }, ErrUnsafeDisposition},
		{"aggregate-count-drift", func(s *contentdisposition.Result) { s.RequiredReviewFileCount = 1 }, ErrUnsafeDisposition},
		{"unsafe-relative-path", func(s *contentdisposition.Result) { s.Entries[0].Files[0].RelativePath = "../escape.txt" }, ErrUnsafeDisposition},
		{"opened-installation-boundary", func(s *contentdisposition.Result) { s.Installation = true }, ErrInvalidDisposition},
		{"raw-rationale-serialized", func(s *contentdisposition.Result) { s.RawReviewRationaleSerialized = true }, ErrInvalidDisposition},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			source := base()
			tt.edit(&source)
			_, err := buildFrom(t, source)
			if !errors.Is(err, tt.want) {
				t.Fatalf("expected %v, got %v", tt.want, err)
			}
		})
	}
}

func TestBuildDeterministicAcrossEntryOrder(t *testing.T) {
	first := baseDisposition([]contentdisposition.FileDisposition{file("textures/example.dds", stagedcontent.CategoryGameAsset, false, contentdisposition.DecisionNotRequired, testHashA)})
	secondEntry := contentdisposition.EntryDisposition{
		CandidateID:         "nexus:skyrimspecialedition:2",
		GameScopedID:        2,
		FileID:              22,
		ArtifactKey:         testHashC,
		StagingRelativeRoot: testHashC,
		Files:               []contentdisposition.FileDisposition{file("scripts/example.pex", stagedcontent.CategoryPapyrusScript, false, contentdisposition.DecisionNotRequired, testHashB)},
	}
	first.Entries = append(first.Entries, secondEntry)
	second := first
	second.Entries = []contentdisposition.EntryDisposition{secondEntry, first.Entries[0]}

	one := mustBuild(t, first)
	two := mustBuild(t, second)
	if one.PayloadAdmissionSHA256 != two.PayloadAdmissionSHA256 {
		t.Fatalf("admission identity must be order-independent: %s != %s", one.PayloadAdmissionSHA256, two.PayloadAdmissionSHA256)
	}
}

func file(path, category string, reviewRequired bool, decision, hash string) contentdisposition.FileDisposition {
	return contentdisposition.FileDisposition{
		RelativePath: path, SizeBytes: 7, SHA256: hash, Category: category,
		ReviewRequired: reviewRequired, ReviewDecision: decision,
	}
}

func baseDisposition(files []contentdisposition.FileDisposition) contentdisposition.Result {
	return contentdisposition.Result{
		SchemaVersion:                contentdisposition.ResultSchemaVersion,
		Provider:                     "nexusmods",
		GameDomain:                   "skyrimspecialedition",
		InventoryDocumentSHA256:      testHashA,
		SourceContentInventorySHA256: testHashB,
		ReviewDocumentSHA256:         testHashC,
		Entries: []contentdisposition.EntryDisposition{{
			CandidateID:         "nexus:skyrimspecialedition:1",
			GameScopedID:        1,
			FileID:              11,
			ArtifactKey:         testArtifact,
			StagingRelativeRoot: testArtifact,
			Files:               files,
		}},
		AllRequiredReviewsComplete:   true,
		AllRequiredReviewsApproved:   true,
		RawReviewRationaleSerialized: false,
		FilesystemReadsMade:          true,
	}
}

func mustBuild(t *testing.T, source contentdisposition.Result) Result {
	t.Helper()
	result, err := buildFrom(t, source)
	if err != nil {
		t.Fatalf("Build failed: %v", err)
	}
	return result
}

func buildFrom(t *testing.T, source contentdisposition.Result) (Result, error) {
	t.Helper()
	bytes, err := json.Marshal(source)
	if err != nil {
		t.Fatal(err)
	}
	return Build(bytes)
}

func assertSafetyBoundary(t *testing.T, result Result) {
	t.Helper()
	if !result.StaticLayoutPlanningOnly || !result.FilesystemReadsMade || result.FilesystemWritesMade || result.ProviderCallsMade || result.NetworkCallsMade || result.Installation || result.FormalProfileWrite || result.ModActivation || result.LOOTApply || result.LoadOrderApply || result.CloudAutomaticInvocation {
		t.Fatalf("safety boundary opened: %+v", result)
	}
}
