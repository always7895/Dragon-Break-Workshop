package layoutresolution

import (
	"encoding/json"
	"errors"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/payloadadmission"
	"skyrimmodops/supervisor/internal/stagedcontent"
	"skyrimmodops/supervisor/internal/staticlayout"
)

func TestResolveSelectsConflictMemberAndOmitsRationale(t *testing.T) {
	source := conflictFixture()
	review := reviewFixture(source, DecisionSelectMember, 1)
	review.Records[0].ReviewRationale = "reviewed winner for deterministic conflict resolution"

	result, err := Resolve(mustJSON(t, source), mustJSON(t, review))
	if err != nil {
		t.Fatalf("Resolve() error = %v", err)
	}
	if result.SourceMappedFileCount != 3 || result.DirectPlacementCount != 1 || result.ResolvedOverlapTargetCount != 1 || result.BlockedOverlapTargetCount != 0 || result.ResolvedPlacementCount != 2 || result.SuppressedOverlapMemberCount != 1 {
		t.Fatalf("unexpected counts: %+v", result)
	}
	if len(result.Placements) != 2 || len(result.Resolutions) != 1 || result.Resolutions[0].ResolutionDecision != DecisionSelectMember {
		t.Fatalf("unexpected resolution: %+v", result)
	}
	if !result.AllOverlapTargetsReviewed || !result.AllResolvedTargetsUnique || result.OverwriteAuthorized {
		t.Fatal("resolution safety markers mismatch")
	}
	encoded := string(mustJSON(t, result))
	if strings.Contains(encoded, "reviewed winner for deterministic conflict resolution") || result.RawReviewRationaleSerialized {
		t.Fatal("raw review rationale leaked")
	}
	if result.Installation || result.FormalProfileWrite || result.ModActivation || result.LOOTApply || result.LoadOrderApply || result.CloudAutomaticInvocation {
		t.Fatal("production boundary opened")
	}
	if !result.PlanningOnly || result.FilesystemWritesMade || result.ProviderCallsMade || result.NetworkCallsMade {
		t.Fatal("planning-only boundary mismatch")
	}
}

func TestResolveBlocksOverlapTarget(t *testing.T) {
	source := conflictFixture()
	review := reviewFixture(source, DecisionBlockTarget, -1)

	result, err := Resolve(mustJSON(t, source), mustJSON(t, review))
	if err != nil {
		t.Fatalf("Resolve() error = %v", err)
	}
	if result.DirectPlacementCount != 1 || result.ResolvedOverlapTargetCount != 0 || result.BlockedOverlapTargetCount != 1 || result.ResolvedPlacementCount != 1 || result.SuppressedOverlapMemberCount != 2 {
		t.Fatalf("unexpected blocked-target counts: %+v", result)
	}
}

func TestResolveDedupesIdenticalOverlap(t *testing.T) {
	source := conflictFixture()
	first := source.Entries[0].Files[1]
	source.Entries[1].Files[1].SizeBytes = first.SizeBytes
	source.Entries[1].Files[1].SHA256 = first.SHA256
	source.Entries[0].Files[1].OverlapClass = staticlayout.OverlapIdentical
	source.Entries[1].Files[1].OverlapClass = staticlayout.OverlapIdentical
	source.Overlaps[0].OverlapClass = staticlayout.OverlapIdentical
	source.Overlaps[0].Members[1].SizeBytes = first.SizeBytes
	source.Overlaps[0].Members[1].SHA256 = first.SHA256
	resealManifest(&source)
	review := reviewFixture(source, DecisionDedupeIdentical, 0)

	result, err := Resolve(mustJSON(t, source), mustJSON(t, review))
	if err != nil {
		t.Fatalf("Resolve() error = %v", err)
	}
	if result.ResolvedOverlapTargetCount != 1 || result.Resolutions[0].ResolutionDecision != DecisionDedupeIdentical || result.SuppressedOverlapMemberCount != 1 {
		t.Fatalf("unexpected identical resolution: %+v", result)
	}
}

func TestResolveRejectsMissingOverlapReview(t *testing.T) {
	source := conflictFixture()
	review := ReviewDocument{SchemaVersion: ReviewSchemaVersion, GameDomain: source.GameDomain, Records: []ReviewRecord{}}

	_, err := Resolve(mustJSON(t, source), mustJSON(t, review))
	if !errors.Is(err, ErrUnsafeReview) {
		t.Fatalf("expected ErrUnsafeReview, got %v", err)
	}
}

func TestResolveRejectsDedupeForContentConflict(t *testing.T) {
	source := conflictFixture()
	review := reviewFixture(source, DecisionDedupeIdentical, 0)

	_, err := Resolve(mustJSON(t, source), mustJSON(t, review))
	if !errors.Is(err, ErrUnsafeReview) {
		t.Fatalf("expected ErrUnsafeReview, got %v", err)
	}
}

func TestResolveRejectsSelectedMemberIdentityDrift(t *testing.T) {
	source := conflictFixture()
	review := reviewFixture(source, DecisionSelectMember, 0)
	review.Records[0].SelectedSHA256 = strings.Repeat("9", 64)

	_, err := Resolve(mustJSON(t, source), mustJSON(t, review))
	if !errors.Is(err, ErrUnsafeReview) {
		t.Fatalf("expected ErrUnsafeReview, got %v", err)
	}
}

func TestResolveRejectsManifestIdentityDrift(t *testing.T) {
	source := conflictFixture()
	source.StaticLayoutManifestSHA256 = strings.Repeat("F", 64)
	review := reviewFixture(source, DecisionSelectMember, 0)

	_, err := Resolve(mustJSON(t, source), mustJSON(t, review))
	if !errors.Is(err, ErrUnsafeManifest) {
		t.Fatalf("expected ErrUnsafeManifest, got %v", err)
	}
}

func TestResolveAllowsEmptyReviewWhenNoOverlapsExist(t *testing.T) {
	source := conflictFixture()
	source.Entries[1].Files[1].TargetRelativePath = "meshes/other.nif"
	source.Entries[0].Files[1].OverlapClass = staticlayout.OverlapNone
	source.Entries[1].Files[1].OverlapClass = staticlayout.OverlapNone
	source.Overlaps = []staticlayout.OverlapGroup{}
	resealManifest(&source)
	review := ReviewDocument{SchemaVersion: ReviewSchemaVersion, GameDomain: source.GameDomain, Records: []ReviewRecord{}}

	result, err := Resolve(mustJSON(t, source), mustJSON(t, review))
	if err != nil {
		t.Fatalf("Resolve() error = %v", err)
	}
	if result.SourceOverlapTargetCount != 0 || result.DirectPlacementCount != 3 || result.ResolvedPlacementCount != 3 {
		t.Fatalf("unexpected no-overlap result: %+v", result)
	}
}

func conflictFixture() staticlayout.Result {
	a := strings.Repeat("A", 64)
	b := strings.Repeat("B", 64)
	c := strings.Repeat("C", 64)
	d := strings.Repeat("D", 64)
	e := strings.Repeat("E", 64)
	f := strings.Repeat("F", 64)
	g := strings.Repeat("1", 64)

	result := staticlayout.Result{
		SchemaVersion:                  staticlayout.SchemaVersion,
		Provider:                       "nexusmods",
		GameDomain:                     "skyrimspecialedition",
		PayloadAdmissionDocumentSHA256: strings.Repeat("2", 64),
		SourcePayloadAdmissionSHA256:   strings.Repeat("3", 64),
		LayoutReviewDocumentSHA256:     strings.Repeat("4", 64),
		TargetRoot:                     "Data",
		Entries: []staticlayout.ArtifactLayout{
			{
				CandidateID:         "nexus:skyrimspecialedition:100",
				GameScopedID:        100,
				FileID:              1000,
				ArtifactKey:         a,
				StagingRelativeRoot: a,
				Files: []staticlayout.FileLayout{
					{RelativePath: "docs/readme.txt", SizeBytes: 5, SHA256: e, Category: stagedcontent.CategoryDocumentation, HandlingClass: payloadadmission.HandlingStaticData, SourceStaticLayoutEligible: true, LayoutDecision: staticlayout.DecisionOmit, TargetRelativePath: "", OverlapClass: staticlayout.OverlapNone},
					{RelativePath: "meshes/shared.nif", SizeBytes: 10, SHA256: c, Category: stagedcontent.CategoryGameAsset, HandlingClass: payloadadmission.HandlingStaticData, SourceStaticLayoutEligible: true, LayoutDecision: staticlayout.DecisionMap, TargetRelativePath: "meshes/shared.nif", OverlapClass: staticlayout.OverlapConflict},
					{RelativePath: "textures/unique.dds", SizeBytes: 20, SHA256: d, Category: stagedcontent.CategoryGameAsset, HandlingClass: payloadadmission.HandlingStaticData, SourceStaticLayoutEligible: true, LayoutDecision: staticlayout.DecisionMap, TargetRelativePath: "textures/unique.dds", OverlapClass: staticlayout.OverlapNone},
				},
			},
			{
				CandidateID:         "nexus:skyrimspecialedition:200",
				GameScopedID:        200,
				FileID:              2000,
				ArtifactKey:         b,
				StagingRelativeRoot: b,
				Files: []staticlayout.FileLayout{
					{RelativePath: "fomod/ModuleConfig.xml", SizeBytes: 30, SHA256: g, Category: stagedcontent.CategoryInstallerControl, HandlingClass: payloadadmission.HandlingInstallerInterpreterRequired, SourceStaticLayoutEligible: false, LayoutDecision: staticlayout.DecisionBlocked, TargetRelativePath: "", OverlapClass: staticlayout.OverlapNone},
					{RelativePath: "meshes/other.nif", SizeBytes: 40, SHA256: f, Category: stagedcontent.CategoryGameAsset, HandlingClass: payloadadmission.HandlingStaticData, SourceStaticLayoutEligible: true, LayoutDecision: staticlayout.DecisionMap, TargetRelativePath: "Meshes/Shared.nif", OverlapClass: staticlayout.OverlapConflict},
				},
			},
		},
		Overlaps: []staticlayout.OverlapGroup{
			{
				TargetRelativePath: "Meshes/Shared.nif",
				OverlapClass:       staticlayout.OverlapConflict,
				Members: []staticlayout.OverlapMember{
					{CandidateID: "nexus:skyrimspecialedition:100", ArtifactKey: a, RelativePath: "meshes/shared.nif", SizeBytes: 10, SHA256: c},
					{CandidateID: "nexus:skyrimspecialedition:200", ArtifactKey: b, RelativePath: "meshes/other.nif", SizeBytes: 40, SHA256: f},
				},
			},
		},
		AllSourceFilesAccounted:      true,
		AllEligibleFilesReviewed:     true,
		RawReviewRationaleSerialized: false,
		PlanningOnly:                 true,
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
	resealManifest(&result)
	return result
}

func reviewFixture(source staticlayout.Result, decision string, memberIndex int) ReviewDocument {
	group := source.Overlaps[0]
	record := ReviewRecord{
		TargetRelativePath: group.TargetRelativePath,
		OverlapClass:       group.OverlapClass,
		ResolutionDecision: decision,
		ReviewRationale:    "explicit reviewed overlap disposition",
		ReviewComplete:     true,
	}
	if memberIndex >= 0 {
		member := group.Members[memberIndex]
		record.SelectedCandidateID = member.CandidateID
		record.SelectedArtifactKey = member.ArtifactKey
		record.SelectedRelativePath = member.RelativePath
		record.SelectedSHA256 = member.SHA256
	}
	return ReviewDocument{SchemaVersion: ReviewSchemaVersion, GameDomain: source.GameDomain, Records: []ReviewRecord{record}}
}

func resealManifest(source *staticlayout.Result) {
	var files int
	var bytes int64
	var eligible int
	var blocked int
	var mapped int
	var omitted int
	var identical int
	var conflict int
	for _, entry := range source.Entries {
		for _, file := range entry.Files {
			files++
			bytes += file.SizeBytes
			if file.SourceStaticLayoutEligible {
				eligible++
			} else {
				blocked++
			}
			switch file.LayoutDecision {
			case staticlayout.DecisionMap:
				mapped++
			case staticlayout.DecisionOmit:
				omitted++
			}
		}
	}
	for _, overlap := range source.Overlaps {
		if overlap.OverlapClass == staticlayout.OverlapIdentical {
			identical++
		} else if overlap.OverlapClass == staticlayout.OverlapConflict {
			conflict++
		}
	}
	source.VerifiedFileCount = files
	source.VerifiedBytes = bytes
	source.EligibleSourceFileCount = eligible
	source.BlockedSourceFileCount = blocked
	source.MappedFileCount = mapped
	source.OmittedFileCount = omitted
	source.OverlapTargetCount = len(source.Overlaps)
	source.IdenticalOverlapTargetCount = identical
	source.ContentConflictTargetCount = conflict
	source.AllMappedTargetsConflictFree = conflict == 0
	source.StaticLayoutManifestSHA256 = manifestSHA256(source.Entries, source.Overlaps)
}

func mustJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatalf("json.Marshal() error = %v", err)
	}
	return data
}
