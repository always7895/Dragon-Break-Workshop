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
	testHashC    = "DDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD"
)

func TestBuildStaticAndReviewedNativePEEligible(t *testing.T) {
	source := baseDisposition([]contentdisposition.FileDisposition{
		{
			RelativePath:   "textures/example.dds",
			SizeBytes:      7,
			SHA256:         testHashA,
			Category:       stagedcontent.CategoryGameAsset,
			ReviewRequired: false,
			ReviewDecision: contentdisposition.DecisionNotRequired,
		},
		{
			RelativePath:   "SKSE/Plugins/example.dll",
			SizeBytes:      11,
			SHA256:         testHashB,
			Category:       stagedcontent.CategoryNativePE,
			ReviewRequired: true,
			ReviewDecision: contentdisposition.DecisionApprove,
		},
	})
	source.RequiredReviewFileCount = 1
	source.ApprovedReviewFileCount = 1
	source.AllRequiredReviewsApproved = true

	result := mustBuild(t, source)
	if !result.AllArtifactsStaticLayoutEligible || result.StaticLayoutEligibleFileCount != 2 || result.BlockedFileCount != 0 {
		t.Fatalf("unexpected admission summary: %+v", result)
	}
	if result.Entries[0].Files[1].HandlingClass != HandlingStaticData && result.Entries[0].Files[1].HandlingClass != HandlingNativePEReviewed {
		t.Fatalf("unexpected handling class: %+v", result.Entries[0].Files)
	}
	seenNative := false
	for _, file := range result.Entries[0].Files {
		if file.Category == stagedcontent.CategoryNativePE {
			seenNative = true
			if file.HandlingClass != HandlingNativePEReviewed || !file.StaticLayoutEligible {
				t.Fatalf("native PE should remain eligible only after explicit review: %+v", file)
			}
		}
	}
	if !seenNative {
		t.Fatal("missing native PE file")
	}
	assertSafetyBoundary(t, result)
}

func TestBuildInstallerControlRequiresDedicatedInterpreter(t *testing.T) {
	source := baseDisposition([]contentdisposition.FileDisposition{{
		RelativePath:   "fomod/ModuleConfig.xml",
		SizeBytes:      13,
		SHA256:         testHashA,
		Category:       stagedcontent.CategoryInstallerControl,
		ReviewRequired: true,
		ReviewDecision: contentdisposition.DecisionApprove,
	}})
	source.RequiredReviewFileCount = 1
	source.ApprovedReviewFileCount = 1
	source.AllRequiredReviewsApproved = true

	result := mustBuild(t, source)
	file := result.Entries[0].Files[0]
	if file.HandlingClass != HandlingInstallerInterpreterRequired || file.StaticLayoutEligible || result.AllArtifactsStaticLayoutEligible {
		t.Fatalf("installer control must remain blocked from static layout: %+v", result)
	}
}

func TestBuildHostExecutionStaysUnsupportedAfterReview(t *testing.T) {
	source := baseDisposition([]contentdisposition.FileDisposition{{
		RelativePath:   "tools/install.ps1",
		SizeBytes:      17,
		SHA256:         testHashA,
		Category:       stagedcontent.CategoryHostScript,
		ReviewRequired: true,
		ReviewDecision: contentdisposition.DecisionApprove,
	}})
	source.RequiredReviewFileCount = 1
	source.ApprovedReviewFileCount = 1
	source.AllRequiredReviewsApproved = true

	result := mustBuild(t, source)
	file := result.Entries[0].Files[0]
	if file.HandlingClass != HandlingHostExecutionUnsupported || file.StaticLayoutEligible {
		t.Fatalf("host execution content must stay unsupported: %+v", file)
	}
}

func TestBuildUnknownStaysUnsupportedAfterReview(t *testing.T) {
	source := baseDisposition([]contentdisposition.FileDisposition{{
		RelativePath:   "payload.bin",
		SizeBytes:      19,
		SHA256:         testHashA,
		Category:       stagedcontent.CategoryUnknown,
		ReviewRequired: true,
		ReviewDecision: contentdisposition.DecisionApprove,
	}})
	source.RequiredReviewFileCount = 1
	source.ApprovedReviewFileCount = 1
	source.AllRequiredReviewsApproved = true

	result := mustBuild(t, source)
	if result.Entries[0].Files[0].HandlingClass != HandlingUnknownUnsupported || result.AllArtifactsStaticLayoutEligible {
		t.Fatalf("unknown content must remain blocked: %+v", result)
	}
}

func TestBuildRejectedReviewIsBlockedNotPromoted(t *testing.T) {
	source := baseDisposition([]contentdisposition.FileDisposition{{
		RelativePath:   "SKSE/Plugins/rejected.dll",
		SizeBytes:      23,
		SHA256:         testHashA,
		Category:       stagedcontent.CategoryNativePE,
		ReviewRequired: true,
		ReviewDecision: contentdisposition.DecisionReject,
	}})
	source.RequiredReviewFileCount = 1
	source.RejectedReviewFileCount = 1
	source.AllRequiredReviewsApproved = false

	result := mustBuild(t, source)
	file := result.Entries[0].Files[0]
	if file.HandlingClass != HandlingRejectedReview || file.StaticLayoutEligible || result.AllArtifactsStaticLayoutEligible {
		t.Fatalf("rejected review must fail closed: %+v", result)
	}
}

func TestBuildRejectsReviewDecisionMismatch(t *testing.T) {
	source := baseDisposition([]contentdisposition.FileDisposition{{
		RelativePath:   "textures/example.dds",
		SizeBytes:      7,
		SHA256:         testHashA,
		Category:       stagedcontent.CategoryGameAsset,
		ReviewRequired: false,
		ReviewDecision: contentdisposition.DecisionApprove,
	}})
	_, err := buildFrom(t, source)
	if !errors.Is(err, ErrUnsafeDisposition) {
		t.Fatalf("expected unsafe disposition, got %v", err)
	}
}

func TestBuildRejectsCategoryReviewRequirementDrift(t *testing.T) {
	source := baseDisposition([]contentdisposition.FileDisposition{{
		RelativePath:   "SKSE/Plugins/example.dll",
		SizeBytes:      11,
		SHA256:         testHashA,
		Category:       stagedcontent.CategoryNativePE,
		ReviewRequired: false,
		ReviewDecision: contentdisposition.DecisionNotRequired,
	}})
	_, err := buildFrom(t, source)
	if !errors.Is(err, ErrUnsafeDisposition) {
		t.Fatalf("expected unsafe disposition, got %v", err)
	}
}

func TestBuildRejectsAggregateReviewCountDrift(t *testing.T) {
	source := baseDisposition([]contentdisposition.FileDisposition{{
		RelativePath:   "SKSE/Plugins/example.dll",
		SizeBytes:      11,
		SHA256:         testHashA,
		Category:       stagedcontent.CategoryNativePE,
		ReviewRequired: true,
		ReviewDecision: contentdisposition.DecisionApprove,
	}})
	source.RequiredReviewFileCount = 2
	source.ApprovedReviewFileCount = 1
	source.AllRequiredReviewsApproved = true
	_, err := buildFrom(t, source)
	if !errors.Is(err, ErrUnsafeDisposition) {
		t.Fatalf("expected unsafe disposition, got %v", err)
	}
}

func TestBuildRejectsUnsafeRelativePath(t *testing.T) {
	source := baseDisposition([]contentdisposition.FileDisposition{{
		RelativePath:   "../escape.txt",
		SizeBytes:      5,
		SHA256:         testHashA,
		Category:       stagedcontent.CategoryDocumentation,
		ReviewRequired: false,
		ReviewDecision: contentdisposition.DecisionNotRequired,
	}})
	_, err := buildFrom(t, source)
	if !errors.Is(err, ErrUnsafeDisposition) {
		t.Fatalf("expected unsafe disposition, got %v", err)
	}
}

func TestBuildRejectsOpenedProductionBoundary(t *testing.T) {
	source := baseDisposition([]contentdisposition.FileDisposition{{
		RelativePath:   "textures/example.dds",
		SizeBytes:      7,
		SHA256:         testHashA,
		Category:       stagedcontent.CategoryGameAsset,
		ReviewRequired: false,
		ReviewDecision: contentdisposition.DecisionNotRequired,
	}})
	source.Installation = true
	_, err := buildFrom(t, source)
	if !errors.Is(err, ErrInvalidDisposition) {
		t.Fatalf("expected invalid disposition, got %v", err)
	}
}

func TestBuildRejectsSerializedRawReviewRationale(t *testing.T) {
	source := baseDisposition([]contentdisposition.FileDisposition{{
		RelativePath:   "textures/example.dds",
		SizeBytes:      7,
		SHA256:         testHashA,
		Category:       stagedcontent.CategoryGameAsset,
		ReviewRequired: false,
		ReviewDecision: contentdisposition.DecisionNotRequired,
	}})
	source.RawReviewRationaleSerialized = true
	_, err := buildFrom(t, source)
	if !errors.Is(err, ErrInvalidDisposition) {
		t.Fatalf("expected invalid disposition, got %v", err)
	}
}

func TestBuildDeterministicAcrossInputEntryOrder(t *testing.T) {
	first := baseDisposition([]contentdisposition.FileDisposition{{
		RelativePath:   "textures/example.dds",
		SizeBytes:      7,
		SHA256:         testHashA,
		Category:       stagedcontent.CategoryGameAsset,
		ReviewRequired: false,
		ReviewDecision: contentdisposition.DecisionNotRequired,
	}})
	secondEntry := contentdisposition.EntryDisposition{
		CandidateID:         "nexus:skyrimspecialedition:2",
		GameScopedID:        2,
		FileID:              22,
		ArtifactKey:         testHashC,
		StagingRelativeRoot: testHashC,
		Files: []contentdisposition.FileDisposition{{
			RelativePath:   "scripts/example.pex",
			SizeBytes:      9,
			SHA256:         testHashB,
			Category:       stagedcontent.CategoryPapyrusScript,
			ReviewRequired: false,
			ReviewDecision: contentdisposition.DecisionNotRequired,
		}},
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
		FilesystemWritesMade:         false,
		ProviderCallsMade:            false,
		NetworkCallsMade:             false,
		Installation:                 false,
		FormalProfileWrite:           false,
		ModActivation:                false,
		LOOTApply:                    false,
		LoadOrderApply:               false,
		CloudAutomaticInvocation:     false,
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
