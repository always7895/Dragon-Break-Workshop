package quarantineextract

import (
	"archive/zip"
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestExecuteExtractsSafeZIPToIsolatedStaging(t *testing.T) {
	root := t.TempDir()
	quarantineRoot := filepath.Join(root, "quarantine-root")
	if err := os.MkdirAll(filepath.Join(quarantineRoot, "quarantine"), 0o700); err != nil {
		t.Fatal(err)
	}
	archivePath := filepath.Join(quarantineRoot, "quarantine", testArtifactKey+".archive")
	size, hash := writeZIP(t, archivePath, []zipSpec{
		{Name: "Data/Example.txt", Data: []byte("hello"), Method: zip.Deflate},
		{Name: "SKSE/Plugins/example.ini", Data: []byte("enabled=true\n"), Method: zip.Store},
	})
	sealBytes := marshalSeal(t, sealFor(size, hash, "zip"))
	stagingRoot := filepath.Join(root, "staging")

	receipt, err := Execute(sealBytes, defaultOptions(quarantineRoot, stagingRoot))
	if err != nil {
		t.Fatalf("Execute: %v", err)
	}
	if receipt.SchemaVersion != SchemaVersion || receipt.Provider != "nexusmods" || !receipt.StagingRootCreated || !receipt.FilesystemReadsMade || !receipt.FilesystemWritesMade || !receipt.ArchivesExtracted || !receipt.ZipOnly || !receipt.ArchiveIdentityRechecked || !receipt.PathSafetyValidated || !receipt.SymlinksRejected || !receipt.FixedPermissionsUsed {
		t.Fatalf("unexpected receipt: %+v", receipt)
	}
	if receipt.ProviderCallsMade || receipt.NetworkCallsMade || receipt.Installation || receipt.FormalProfileWrite || receipt.ModActivation || receipt.LOOTApply || receipt.LoadOrderApply || receipt.CloudAutomaticInvocation {
		t.Fatalf("unsafe receipt boundary: %+v", receipt)
	}
	if receipt.ArchiveSealSHA256 != sha256Upper(sealBytes) || len(receipt.Entries) != 1 || receipt.Entries[0].ExtractedFileCount != 2 {
		t.Fatalf("unexpected receipt identity: %+v", receipt)
	}
	got, err := os.ReadFile(filepath.Join(stagingRoot, testArtifactKey, "Data", "Example.txt"))
	if err != nil {
		t.Fatal(err)
	}
	if string(got) != "hello" {
		t.Fatalf("unexpected extracted content %q", got)
	}
}

func TestExecuteRejectsArchiveIdentityDrift(t *testing.T) {
	root := t.TempDir()
	quarantineRoot, archivePath := prepareArchivePath(t, root)
	size, hash := writeZIP(t, archivePath, []zipSpec{{Name: "Data/a.txt", Data: []byte("a"), Method: zip.Store}})
	hash = strings.Repeat("F", 64)
	_, err := Execute(marshalSeal(t, sealFor(size, hash, "zip")), defaultOptions(quarantineRoot, filepath.Join(root, "staging")))
	if !errors.Is(err, ErrArchiveIdentityDrift) {
		t.Fatalf("expected identity drift, got %v", err)
	}
}

func TestExecuteRejectsNonZIPUntilSeparateExtractorIsValidated(t *testing.T) {
	root := t.TempDir()
	quarantineRoot, archivePath := prepareArchivePath(t, root)
	if err := os.WriteFile(archivePath, []byte("7z\xBC\xAF\x27\x1C"), 0o600); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(archivePath)
	if err != nil {
		t.Fatal(err)
	}
	hash := fileSHA256(t, archivePath)
	_, err = Execute(marshalSeal(t, sealFor(info.Size(), hash, "7z")), defaultOptions(quarantineRoot, filepath.Join(root, "staging")))
	if !errors.Is(err, ErrUnsupportedArchiveFormat) {
		t.Fatalf("expected unsupported archive format, got %v", err)
	}
}
