package staticlayout

import (
	"encoding/json"
	"errors"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/contentdisposition"
	"skyrimmodops/supervisor/internal/payloadadmission"
	"skyrimmodops/supervisor/internal/stagedcontent"
)

func TestBuildDetectsContentConflictAndOmitsRationale(t *testing.T) {
	source := admissionFixture()
	review := reviewFixture(source)
	review.Records[0].TargetRelativePath = "meshes/shared.nif"
	review.Records[2].TargetRelativePath = "meshes/shared.nif"
	review.Records[1].LayoutDecision = DecisionOmit
	review.Records[1].TargetRelativePath = ""
	review.Records[1].ReviewRationale = "do not place reviewed native payload yet"

	result, err := Build(mustJSON(t, source), mustJSON(t, review))
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if result.MappedFileCount != 2 || result.OmittedFileCount != 1 || result.BlockedSourceFileCount != 1 {
		t.Fatalf("unexpected counts: mapped=%d omitted=%d blocked=%d", result.MappedFileCount, result.OmittedFileCount, result.BlockedSourceFileCount)
	}
	if result.ContentConflictTargetCount != 1 || result.IdenticalOverlapTargetCount != 0 || result.AllMappedTargetsConflictFree {
		t.Fatalf("expected one content conflict: %+v", result)
	}
	if len(result.Overlaps) != 1 || result.Overlaps[0].OverlapClass != OverlapConflict || len(result.Overlaps[0].Members) != 2 {
		t.Fatalf("unexpected overlap evidence: %+v", result.Overlaps)
	}
	encoded := string(mustJSON(t, result))
	if strings.Contains(encoded, "do not place reviewed native payload yet") || result.RawReviewRationaleSerialized {
		t.Fatal("raw review rationale leaked into manifest")
	}
	if result.Installation || result.FormalProfileWrite || result.ModActivation || result.LOOTApply || result.LoadOrderApply || result.CloudAutomaticInvocation {
		t.Fatal("production boundary opened")
	}
	if !result.PlanningOnly || result.FilesystemWritesMade || result.ProviderCallsMade || result.NetworkCallsMade {
		t.Fatal("planning-only boundary mismatch")
	}
}

func TestBuildClassifiesIdenticalOverlap(t *testing.T) {
	source := admissionFixture()
	source.Entries[1].Files[1].SizeBytes = source.Entries[0].Files[0].SizeBytes
	source.Entries[1].Files[1].SHA256 = source.Entries[0].Files[0].SHA256
	resealAdmission(&source)
	review := reviewFixture(source)
	review.Records[0].TargetRelativePath = "textures/shared.dds"
	review.Records[2].TargetRelativePath = "Textures/Shared.dds"

	result, err := Build(mustJSON(t, source), mustJSON(t, review))
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if result.IdenticalOverlapTargetCount != 1 || result.ContentConflictTargetCount != 0 || !result.AllMappedTargetsConflictFree {
		t.Fatalf("unexpected identical overlap classification: %+v", result)
	}
}

func TestBuildRejectsBlockedSourceReviewRecord(t *testing.T) {
	source := admissionFixture()
	review := reviewFixture(source)
	blocked := source.Entries[1].Files[0]
	review.Records = append(review.Records, ReviewRecord{
		CandidateID:        source.Entries[1].CandidateID,
		ArtifactKey:        source.Entries[1].ArtifactKey,
		RelativePath:       blocked.RelativePath,
		SHA256:             blocked.SHA256,
		LayoutDecision:     DecisionOmit,
		TargetRelativePath: "",
		ReviewRationale:    "blocked files must remain outside Event111 review",
		ReviewComplete:     true,
	})

	_, err := Build(mustJSON(t, source), mustJSON(t, review))
	if !errors.Is(err, ErrUnsafeReview) {
		t.Fatalf("expected ErrUnsafeReview, got %v", err)
	}
}

func TestBuildRejectsUnsafeWindowsTarget(t *testing.T) {
	source := admissionFixture()
	review := reviewFixture(source)
	review.Records[0].TargetRelativePath = "CON/file.nif"

	_, err := Build(mustJSON(t, source), mustJSON(t, review))
	if !errors.Is(err, ErrUnsafeReview) {
		t.Fatalf("expected ErrUnsafeReview, got %v", err)
	}
}

func TestBuildRejectsIntraArtifactCaseInsensitiveCollision(t *testing.T) {
	source := admissionFixture()
	review := reviewFixture(source)
	review.Records[0].TargetRelativePath = "Meshes/Same.bin"
	review.Records[1].TargetRelativePath = "meshes/same.bin"

	_, err := Build(mustJSON(t, source), mustJSON(t, review))
	if !errors.Is(err, ErrUnsafeReview) {
		t.Fatalf("expected ErrUnsafeReview, got %v", err)
	}
}

func TestBuildRejectsAdmissionIdentityDrift(t *testing.T) {
	source := admissionFixture()
	source.PayloadAdmissionSHA256 = strings.Repeat("F", 64)
	review := reviewFixture(source)

	_, err := Build(mustJSON(t, source), mustJSON(t, review))
	if !errors.Is(err, ErrUnsafeAdmission) {
		t.Fatalf("expected ErrUnsafeAdmission, got %v", err)
	}
}

func admissionFixture() payloadadmission.Result {
	a := strings.Repeat("A", 64)
	b := strings.Repeat("B", 64)
	c := strings.Repeat("C", 64)
	d := strings.Repeat("D", 64)
	e := strings.Repeat("E", 64)
	f := strings.Repeat("F", 64)
	result := payloadadmission.Result{
		SchemaVersion:                     payloadadmission.SchemaVersion,
		Provider:                          "nexusmods",
		GameDomain:                        "skyrimspecialedition",
		ReviewedDispositionDocumentSHA256: strings.Repeat("1", 64),
		SourceContentInventorySHA256:      strings.Repeat("2", 64),
		SourceReviewDocumentSHA256:        strings.Repeat("3", 64),
		Entries: []payloadadmission.ArtifactAdmission{
			{
				CandidateID:          "nexus:skyrimspecialedition:100",
				GameScopedID:         100,
				FileID:               1000,
				ArtifactKey:          a,
				StagingRelativeRoot:  a,
				StaticLayoutEligible: true,
				Files: []payloadadmission.FileAdmission{
					{RelativePath: "meshes/a.nif", SizeBytes: 10, SHA256: c, Category: stagedcontent.CategoryGameAsset, ReviewDecision: contentdisposition.DecisionNotRequired, HandlingClass: payloadadmission.HandlingStaticData, StaticLayoutEligible: true},
					{RelativePath: "skse/Plugins/x.dll", SizeBytes: 20, SHA256: d, Category: stagedcontent.CategoryNativePE, ReviewDecision: contentdisposition.DecisionApprove, HandlingClass: payloadadmission.HandlingNativePEReviewed, StaticLayoutEligible: true},
				},
			},
			{
				CandidateID:          "nexus:skyrimspecialedition:200",
				GameScopedID:         200,
				FileID:               2000,
				ArtifactKey:          b,
				StagingRelativeRoot:  b,
				StaticLayoutEligible: false,
				Files: []payloadadmission.FileAdmission{
					{RelativePath: "fomod/ModuleConfig.xml", SizeBytes: 30, SHA256: e, Category: stagedcontent.CategoryInstallerControl, ReviewDecision: contentdisposition.DecisionApprove, HandlingClass: payloadadmission.HandlingInstallerInterpreterRequired, StaticLayoutEligible: false},
					{RelativePath: "textures/a.dds", SizeBytes: 40, SHA256: f, Category: stagedcontent.CategoryGameAsset, ReviewDecision: contentdisposition.DecisionNotRequired, HandlingClass: payloadadmission.HandlingStaticData, StaticLayoutEligible: true},
				},
			},
		},
		VerifiedFileCount:                 4,
		VerifiedBytes:                     100,
		StaticLayoutEligibleFileCount:     3,
		BlockedFileCount:                  1,
		StaticLayoutEligibleArtifactCount: 1,
		BlockedArtifactCount:              1,
		AllArtifactsStaticLayoutEligible:  false,
		StaticLayoutPlanningOnly:          true,
		FilesystemReadsMade:               true,
		FilesystemWritesMade:              false,
		ProviderCallsMade:                 false,
		NetworkCallsMade:                  false,
		Installation:                      false,
		FormalProfileWrite:                false,
		ModActivation:                     false,
		LOOTApply:                         false,
		LoadOrderApply:                    false,
		CloudAutomaticInvocation:          false,
	}
	resealAdmission(&result)
	return result
}

func reviewFixture(source payloadadmission.Result) ReviewDocument {
	return ReviewDocument{
		SchemaVersion: ReviewSchemaVersion,
		GameDomain:    source.GameDomain,
		Records: []ReviewRecord{
			{CandidateID: source.Entries[0].CandidateID, ArtifactKey: source.Entries[0].ArtifactKey, RelativePath: source.Entries[0].Files[0].RelativePath, SHA256: source.Entries[0].Files[0].SHA256, LayoutDecision: DecisionMap, TargetRelativePath: "meshes/a.nif", ReviewRationale: "reviewed deterministic Data-relative placement", ReviewComplete: true},
			{CandidateID: source.Entries[0].CandidateID, ArtifactKey: source.Entries[0].ArtifactKey, RelativePath: source.Entries[0].Files[1].RelativePath, SHA256: source.Entries[0].Files[1].SHA256, LayoutDecision: DecisionMap, TargetRelativePath: "skse/Plugins/x.dll", ReviewRationale: "reviewed static placement only; execution remains unauthorized", ReviewComplete: true},
			{CandidateID: source.Entries[1].CandidateID, ArtifactKey: source.Entries[1].ArtifactKey, RelativePath: source.Entries[1].Files[1].RelativePath, SHA256: source.Entries[1].Files[1].SHA256, LayoutDecision: DecisionMap, TargetRelativePath: "textures/a.dds", ReviewRationale: "reviewed deterministic Data-relative placement", ReviewComplete: true},
		},
	}
}

func resealAdmission(source *payloadadmission.Result) {
	var files int
	var bytes int64
	var eligibleFiles int
	var blockedFiles int
	var eligibleArtifacts int
	var blockedArtifacts int
	for i := range source.Entries {
		artifactEligible := true
		for _, file := range source.Entries[i].Files {
			files++
			bytes += file.SizeBytes
			if file.StaticLayoutEligible {
				eligibleFiles++
			} else {
				blockedFiles++
				artifactEligible = false
			}
		}
		source.Entries[i].StaticLayoutEligible = artifactEligible
		if artifactEligible {
			eligibleArtifacts++
		} else {
			blockedArtifacts++
		}
	}
	source.VerifiedFileCount = files
	source.VerifiedBytes = bytes
	source.StaticLayoutEligibleFileCount = eligibleFiles
	source.BlockedFileCount = blockedFiles
	source.StaticLayoutEligibleArtifactCount = eligibleArtifacts
	source.BlockedArtifactCount = blockedArtifacts
	source.AllArtifactsStaticLayoutEligible = blockedArtifacts == 0
	source.PayloadAdmissionSHA256 = admissionSHA256(source.Entries)
}

func mustJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatalf("json.Marshal() error = %v", err)
	}
	return data
}
