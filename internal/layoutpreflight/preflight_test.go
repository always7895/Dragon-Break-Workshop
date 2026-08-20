package layoutpreflight

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/layoutresolution"
	"skyrimmodops/supervisor/internal/payloadadmission"
	"skyrimmodops/supervisor/internal/stagedcontent"
	"skyrimmodops/supervisor/internal/staticlayout"
)

func TestVerifySelectedStagedSources(t *testing.T) {
	root := t.TempDir()
	artifactA := strings.Repeat("A", 64)
	artifactB := strings.Repeat("B", 64)
	contentA := []byte("alpha")
	contentB := []byte("beta")
	writeFixture(t, root, artifactA, "meshes/a.nif", contentA)
	writeFixture(t, root, artifactB, "scripts/b.pex", contentB)

	source := baseResolution([]layoutresolution.Placement{
		placement("candidate-a", 10, 100, artifactA, "meshes/a.nif", "meshes/a.nif", contentA, stagedcontent.CategoryGameAsset, payloadadmission.HandlingStaticData),
		placement("candidate-b", 11, 101, artifactB, "scripts/b.pex", "scripts/b.pex", contentB, stagedcontent.CategoryPapyrusScript, payloadadmission.HandlingStaticData),
	}, nil)
	resolutionBytes := marshalResolution(t, source)

	result, err := Verify(resolutionBytes, Options{StagingRoot: root, MaxPlacementCount: 10, MaxFileBytes: 1024, MaxTotalBytes: 4096})
	if err != nil {
		t.Fatalf("Verify() error = %v", err)
	}
	if result.VerifiedPlacementCount != 2 || result.VerifiedBytes != int64(len(contentA)+len(contentB)) {
		t.Fatalf("unexpected verified counts: %+v", result)
	}
	if !result.AllSourceIdentitiesRechecked || !result.AllTargetPathsUnique || !result.SourcePathResolutionValidated || !result.SymlinksAndSpecialFilesRejected {
		t.Fatalf("expected closed preflight gates: %+v", result)
	}
	if result.FilesystemWritesMade || result.Installation || result.FormalProfileWrite || result.ModActivation || result.LOOTApply || result.LoadOrderApply || result.CloudAutomaticInvocation {
		t.Fatalf("production boundary opened: %+v", result)
	}
	encoded, err := json.Marshal(result)
	if err != nil {
		t.Fatal(err)
	}
	if bytesContainsPath(encoded, root) {
		t.Fatalf("serialized result leaked staging root")
	}
}

func TestVerifyFailsOnSelectedSourceHashDrift(t *testing.T) {
	root := t.TempDir()
	artifact := strings.Repeat("C", 64)
	content := []byte("trusted")
	writeFixture(t, root, artifact, "textures/a.dds", content)
	source := baseResolution([]layoutresolution.Placement{
		placement("candidate-c", 12, 102, artifact, "textures/a.dds", "textures/a.dds", content, stagedcontent.CategoryGameAsset, payloadadmission.HandlingStaticData),
	}, nil)
	resolutionBytes := marshalResolution(t, source)
	if err := os.WriteFile(filepath.Join(root, artifact, "textures", "a.dds"), []byte("changed"), 0o600); err != nil {
		t.Fatal(err)
	}
	_, err := Verify(resolutionBytes, Options{StagingRoot: root, MaxPlacementCount: 10, MaxFileBytes: 1024, MaxTotalBytes: 4096})
	if !errors.Is(err, ErrStagingIdentityDrift) {
		t.Fatalf("expected ErrStagingIdentityDrift, got %v", err)
	}
}

func TestVerifyRejectsResolutionIdentityDrift(t *testing.T) {
	root := t.TempDir()
	artifact := strings.Repeat("D", 64)
	content := []byte("stable")
	writeFixture(t, root, artifact, "interface/a.swf", content)
	source := baseResolution([]layoutresolution.Placement{
		placement("candidate-d", 13, 103, artifact, "interface/a.swf", "interface/a.swf", content, stagedcontent.CategoryGameAsset, payloadadmission.HandlingStaticData),
	}, nil)
	source.StaticLayoutResolutionSHA256 = strings.Repeat("E", 64)
	resolutionBytes := marshalResolution(t, source)
	_, err := Verify(resolutionBytes, Options{StagingRoot: root, MaxPlacementCount: 10, MaxFileBytes: 1024, MaxTotalBytes: 4096})
	if !errors.Is(err, ErrUnsafeResolution) {
		t.Fatalf("expected ErrUnsafeResolution, got %v", err)
	}
}

func TestVerifyRejectsSymlinkedSelectedSource(t *testing.T) {
	root := t.TempDir()
	artifact := strings.Repeat("F", 64)
	dir := filepath.Join(root, artifact, "meshes")
	if err := os.MkdirAll(dir, 0o700); err != nil {
		t.Fatal(err)
	}
	target := filepath.Join(root, "outside.bin")
	content := []byte("outside")
	if err := os.WriteFile(target, content, 0o600); err != nil {
		t.Fatal(err)
	}
	link := filepath.Join(dir, "linked.nif")
	if err := os.Symlink(target, link); err != nil {
		t.Skipf("symlink unavailable: %v", err)
	}
	source := baseResolution([]layoutresolution.Placement{
		placement("candidate-f", 14, 104, artifact, "meshes/linked.nif", "meshes/linked.nif", content, stagedcontent.CategoryGameAsset, payloadadmission.HandlingStaticData),
	}, nil)
	resolutionBytes := marshalResolution(t, source)
	_, err := Verify(resolutionBytes, Options{StagingRoot: root, MaxPlacementCount: 10, MaxFileBytes: 1024, MaxTotalBytes: 4096})
	if !errors.Is(err, ErrStagingPathRedirect) {
		t.Fatalf("expected ErrStagingPathRedirect, got %v", err)
	}
}

func baseResolution(placements []layoutresolution.Placement, resolutions []layoutresolution.Resolution) layoutresolution.Result {
	var bytesTotal int64
	for _, p := range placements {
		bytesTotal += p.SizeBytes
	}
	result := layoutresolution.Result{
		SchemaVersion:                      layoutresolution.SchemaVersion,
		Provider:                           "nexusmods",
		GameDomain:                         "skyrimspecialedition",
		StaticLayoutManifestDocumentSHA256: strings.Repeat("1", 64),
		SourceStaticLayoutManifestSHA256:   strings.Repeat("2", 64),
		ResolutionReviewDocumentSHA256:     strings.Repeat("3", 64),
		TargetRoot:                         "Data",
		Placements:                         placements,
		Resolutions:                        resolutions,
		SourceVerifiedFileCount:            len(placements),
		SourceVerifiedBytes:                bytesTotal,
		SourceMappedFileCount:              len(placements),
		SourceOmittedFileCount:             0,
		SourceBlockedFileCount:             0,
		SourceOverlapTargetCount:           len(resolutions),
		DirectPlacementCount:               len(placements),
		ResolvedOverlapTargetCount:         0,
		BlockedOverlapTargetCount:          0,
		ResolvedPlacementCount:             len(placements),
		SuppressedOverlapMemberCount:       0,
		AllOverlapTargetsReviewed:          true,
		AllResolvedTargetsUnique:           true,
		OverwriteAuthorized:                false,
		RawReviewRationaleSerialized:       false,
		PlanningOnly:                       true,
		FilesystemReadsMade:                true,
		FilesystemWritesMade:               false,
		ProviderCallsMade:                  false,
		NetworkCallsMade:                   false,
		Installation:                       false,
		FormalProfileWrite:                 false,
		ModActivation:                      false,
		LOOTApply:                          false,
		LoadOrderApply:                     false,
		CloudAutomaticInvocation:           false,
	}
	result.StaticLayoutResolutionSHA256 = resolutionSHA256(result.Placements, result.Resolutions)
	return result
}

func placement(candidate string, gameID, fileID int64, artifact, relative, target string, content []byte, category, handling string) layoutresolution.Placement {
	return layoutresolution.Placement{
		CandidateID:         candidate,
		GameScopedID:        gameID,
		FileID:              fileID,
		ArtifactKey:         artifact,
		StagingRelativeRoot: artifact,
		RelativePath:        relative,
		SizeBytes:           int64(len(content)),
		SHA256:              sha256Bytes(content),
		Category:            category,
		HandlingClass:       handling,
		TargetRelativePath:  target,
		SourceOverlapClass:  staticlayout.OverlapNone,
		ResolutionDecision:  layoutresolution.DecisionDirect,
	}
}

func writeFixture(t *testing.T, root, artifact, relative string, content []byte) {
	t.Helper()
	filename := filepath.Join(root, artifact, filepath.FromSlash(relative))
	if err := os.MkdirAll(filepath.Dir(filename), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filename, content, 0o600); err != nil {
		t.Fatal(err)
	}
}

func marshalResolution(t *testing.T, source layoutresolution.Result) []byte {
	t.Helper()
	data, err := json.Marshal(source)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func sha256Bytes(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func bytesContainsPath(data []byte, root string) bool {
	text := string(data)
	if strings.Contains(text, root) {
		return true
	}
	return strings.Contains(strings.ToLower(text), strings.ToLower(filepath.ToSlash(root)))
}
