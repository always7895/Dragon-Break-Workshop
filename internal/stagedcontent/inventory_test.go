package stagedcontent

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/stagingverify"
)

type testFile struct {
	path string
	data []byte
}

func TestBuildDeterministicAndNoAbsoluteRoot(t *testing.T) {
	files := []testFile{
		{path: "Data/example.esp", data: []byte("TES4 plugin")},
		{path: "fomod/ModuleConfig.xml", data: []byte("<config/>")},
		{path: "SKSE/Plugins/example.dll", data: []byte{'M', 'Z', 0x90, 0x00, 0x01}},
		{path: "misc/content.unknownext", data: []byte("opaque")},
	}
	root, sealBytes := stageAndSeal(t, files)
	options := testOptions(root)

	first, err := Build(sealBytes, options)
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	second, err := Build(sealBytes, options)
	if err != nil {
		t.Fatalf("second Build() error = %v", err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("inventory is not deterministic")
	}
	if first.NativePEFileCount != 1 || first.GamePluginFileCount != 1 || first.InstallerControlFileCount != 1 || first.UnknownFileCount != 1 || first.ManualReviewFileCount != 3 {
		t.Fatalf("unexpected category counts: %+v", first)
	}
	if !first.ExactCoverageVerified || !first.FileIdentityRechecked || !first.NativePEMagicChecked || !first.ExecutableExtensionConsistencyChecked || !first.InstallerControlMetadataChecked {
		t.Fatal("required verification gates were not recorded")
	}
	if !first.FilesystemReadsMade || first.FilesystemWritesMade || first.ProviderCallsMade || first.NetworkCallsMade || first.Installation || first.FormalProfileWrite || first.ModActivation || first.LOOTApply || first.LoadOrderApply || first.CloudAutomaticInvocation {
		t.Fatal("read-only safety boundary changed")
	}
	encoded, err := json.Marshal(first)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Contains(string(encoded), root) {
		t.Fatal("absolute staging root leaked into inventory output")
	}
	categories := map[string]string{}
	for _, entry := range first.Entries {
		for _, file := range entry.Files {
			categories[file.RelativePath] = file.Category
		}
	}
	if categories["Data/example.esp"] != CategoryGamePlugin || categories["fomod/ModuleConfig.xml"] != CategoryInstallerControl || categories["SKSE/Plugins/example.dll"] != CategoryNativePE || categories["misc/content.unknownext"] != CategoryUnknown {
		t.Fatalf("unexpected categories: %#v", categories)
	}
}

func TestBuildRejectsIdentityDrift(t *testing.T) {
	files := []testFile{{path: "Data/example.esp", data: []byte("original")}}
	root, sealBytes := stageAndSeal(t, files)
	artifact := strings.Repeat("B", 64)
	if err := os.WriteFile(filepath.Join(root, artifact, "Data", "example.esp"), []byte("changed!"), 0o600); err != nil {
		t.Fatal(err)
	}
	_, err := Build(sealBytes, testOptions(root))
	if !errors.Is(err, ErrStagingIdentityDrift) {
		t.Fatalf("expected identity drift, got %v", err)
	}
}

func TestBuildRejectsUnexpectedFile(t *testing.T) {
	files := []testFile{{path: "Data/example.esp", data: []byte("plugin")}}
	root, sealBytes := stageAndSeal(t, files)
	artifact := strings.Repeat("B", 64)
	if err := os.WriteFile(filepath.Join(root, artifact, "unexpected.txt"), []byte("extra"), 0o600); err != nil {
		t.Fatal(err)
	}
	_, err := Build(sealBytes, testOptions(root))
	if !errors.Is(err, ErrUnexpectedStagingEntry) {
		t.Fatalf("expected unexpected staging entry, got %v", err)
	}
}

func TestBuildRejectsExecutableExtensionWithoutPEMagic(t *testing.T) {
	files := []testFile{{path: "SKSE/Plugins/bad.dll", data: []byte("not a PE image")}}
	root, sealBytes := stageAndSeal(t, files)
	_, err := Build(sealBytes, testOptions(root))
	if !errors.Is(err, ErrExecutableMagicMismatch) {
		t.Fatalf("expected executable magic mismatch, got %v", err)
	}
}

func TestBuildDetectsDisguisedPEByMagic(t *testing.T) {
	files := []testFile{{path: "textures/cover.dds", data: []byte{'M', 'Z', 0x01, 0x02}}}
	root, sealBytes := stageAndSeal(t, files)
	inventory, err := Build(sealBytes, testOptions(root))
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	file := inventory.Entries[0].Files[0]
	if file.Category != CategoryNativePE || !file.PEMagicPresent || file.ExecutableExtension || !file.ManualReviewRequired {
		t.Fatalf("disguised PE not classified fail-closed: %+v", file)
	}
}

func TestBuildRejectsUnsafeSealPath(t *testing.T) {
	root := t.TempDir()
	seal := baseSeal()
	seal.Entries[0].Files = []stagingverify.FileSeal{{RelativePath: "../escape", SizeBytes: 1, SHA256: strings.Repeat("A", 64)}}
	seal.VerifiedFileCount = 1
	seal.VerifiedBytes = 1
	sealBytes, err := json.Marshal(seal)
	if err != nil {
		t.Fatal(err)
	}
	_, err = Build(sealBytes, testOptions(root))
	if !errors.Is(err, ErrUnsafeStagingSeal) {
		t.Fatalf("expected unsafe staging seal, got %v", err)
	}
}

func stageAndSeal(t *testing.T, files []testFile) (string, []byte) {
	t.Helper()
	root := t.TempDir()
	artifact := strings.Repeat("B", 64)
	entryFiles := make([]stagingverify.FileSeal, 0, len(files))
	var total int64
	for _, file := range files {
		full := filepath.Join(root, artifact, filepath.FromSlash(file.path))
		if err := os.MkdirAll(filepath.Dir(full), 0o700); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(full, file.data, 0o600); err != nil {
			t.Fatal(err)
		}
		digest := sha256.Sum256(file.data)
		entryFiles = append(entryFiles, stagingverify.FileSeal{
			RelativePath: file.path,
			SizeBytes:    int64(len(file.data)),
			SHA256:       strings.ToUpper(hex.EncodeToString(digest[:])),
		})
		total += int64(len(file.data))
	}
	seal := baseSeal()
	seal.Entries[0].Files = entryFiles
	seal.VerifiedFileCount = len(entryFiles)
	seal.VerifiedBytes = total
	sealBytes, err := json.Marshal(seal)
	if err != nil {
		t.Fatal(err)
	}
	return root, sealBytes
}

func baseSeal() stagingverify.Seal {
	artifact := strings.Repeat("B", 64)
	return stagingverify.Seal{
		SchemaVersion:                   stagingverify.SchemaVersion,
		Provider:                        "nexusmods",
		GameDomain:                      "skyrimspecialedition",
		ExtractionReceiptSHA256:         strings.Repeat("A", 64),
		Entries:                         []stagingverify.EntrySeal{{CandidateID: "nexus:skyrimspecialedition:1", GameScopedID: 1, FileID: 2, ArtifactKey: artifact, StagingRelativeRoot: artifact}},
		StagingTreeSHA256:               strings.Repeat("C", 64),
		ExactCoverageVerified:           true,
		UnexpectedEntriesRejected:       true,
		FileIdentityRechecked:           true,
		StagingPathResolutionValidated:  true,
		SymlinksAndSpecialFilesRejected: true,
		FilesystemReadsMade:             true,
		FilesystemWritesMade:            false,
		ProviderCallsMade:               false,
		NetworkCallsMade:                false,
		Installation:                    false,
		FormalProfileWrite:              false,
		ModActivation:                   false,
		LOOTApply:                       false,
		LoadOrderApply:                  false,
		CloudAutomaticInvocation:        false,
	}
}

func testOptions(root string) Options {
	return Options{StagingRoot: root, MaxFileCount: 100, MaxFileBytes: 1 << 20, MaxTotalBytes: 10 << 20}
}
