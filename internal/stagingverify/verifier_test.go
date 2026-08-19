package stagingverify

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/quarantineextract"
)

func TestVerifyExactStagingTree(t *testing.T) {
	receiptBytes, options := fixture(t)
	seal, err := Verify(receiptBytes, options)
	if err != nil {
		t.Fatalf("Verify() error = %v", err)
	}
	if seal.SchemaVersion != SchemaVersion || !seal.ExactCoverageVerified || !seal.FileIdentityRechecked || seal.FilesystemWritesMade || seal.Installation {
		t.Fatalf("unexpected seal: %+v", seal)
	}
	if seal.VerifiedFileCount != 2 || seal.VerifiedBytes != int64(len("mesh-bytes")+len("readme")) {
		t.Fatalf("unexpected totals: count=%d bytes=%d", seal.VerifiedFileCount, seal.VerifiedBytes)
	}
	if !validUpperHex64(seal.StagingTreeSHA256) || !validUpperHex64(seal.ExtractionReceiptSHA256) {
		t.Fatalf("unexpected hashes: %+v", seal)
	}
}

func TestVerifyRejectsModifiedFile(t *testing.T) {
	receiptBytes, options := fixture(t)
	artifact := strings.Repeat("A", 64)
	if err := os.WriteFile(filepath.Join(options.StagingRoot, artifact, "readme.txt"), []byte("changed"), 0o600); err != nil {
		t.Fatal(err)
	}
	_, err := Verify(receiptBytes, options)
	if !errors.Is(err, ErrStagingIdentityDrift) {
		t.Fatalf("Verify() error = %v, want identity drift", err)
	}
}

func TestVerifyRejectsUnexpectedFile(t *testing.T) {
	receiptBytes, options := fixture(t)
	artifact := strings.Repeat("A", 64)
	if err := os.WriteFile(filepath.Join(options.StagingRoot, artifact, "extra.txt"), []byte("extra"), 0o600); err != nil {
		t.Fatal(err)
	}
	_, err := Verify(receiptBytes, options)
	if !errors.Is(err, ErrUnexpectedStagingEntry) {
		t.Fatalf("Verify() error = %v, want unexpected entry", err)
	}
}

func TestVerifyRejectsMissingFile(t *testing.T) {
	receiptBytes, options := fixture(t)
	artifact := strings.Repeat("A", 64)
	if err := os.Remove(filepath.Join(options.StagingRoot, artifact, "readme.txt")); err != nil {
		t.Fatal(err)
	}
	_, err := Verify(receiptBytes, options)
	if !errors.Is(err, ErrStagingIdentityDrift) {
		t.Fatalf("Verify() error = %v, want identity drift", err)
	}
}

func TestVerifyRejectsUnsafeReceiptPath(t *testing.T) {
	receiptBytes, options := fixture(t)
	var receipt quarantineextract.Receipt
	if err := json.Unmarshal(receiptBytes, &receipt); err != nil {
		t.Fatal(err)
	}
	receipt.Entries[0].Files[0].RelativePath = "../escape.txt"
	receiptBytes, err := json.Marshal(receipt)
	if err != nil {
		t.Fatal(err)
	}
	_, err = Verify(receiptBytes, options)
	if !errors.Is(err, ErrUnsafeStagingReceipt) {
		t.Fatalf("Verify() error = %v, want unsafe receipt", err)
	}
}

func TestVerifyRejectsSymlinkWhenSupported(t *testing.T) {
	receiptBytes, options := fixture(t)
	artifact := strings.Repeat("A", 64)
	target := filepath.Join(options.StagingRoot, artifact, "readme.txt")
	link := filepath.Join(options.StagingRoot, artifact, "link.txt")
	if err := os.Symlink(target, link); err != nil {
		if runtime.GOOS == "windows" {
			t.Skip("symlink privilege unavailable")
		}
		t.Fatal(err)
	}
	_, err := Verify(receiptBytes, options)
	if !errors.Is(err, ErrStagingPathRedirect) && !errors.Is(err, ErrUnexpectedStagingEntry) {
		t.Fatalf("Verify() error = %v, want symlink rejection", err)
	}
}

func fixture(t *testing.T) ([]byte, Options) {
	t.Helper()
	root := t.TempDir()
	artifact := strings.Repeat("A", 64)
	artifactRoot := filepath.Join(root, artifact)
	if err := os.MkdirAll(filepath.Join(artifactRoot, "meshes"), 0o700); err != nil {
		t.Fatal(err)
	}
	files := []struct {
		rel  string
		data string
	}{
		{rel: "meshes/a.nif", data: "mesh-bytes"},
		{rel: "readme.txt", data: "readme"},
	}
	entries := make([]quarantineextract.FileEntry, 0, len(files))
	var total int64
	for _, item := range files {
		filename := filepath.Join(artifactRoot, filepath.FromSlash(item.rel))
		if err := os.WriteFile(filename, []byte(item.data), 0o600); err != nil {
			t.Fatal(err)
		}
		digest := sha256.Sum256([]byte(item.data))
		entries = append(entries, quarantineextract.FileEntry{
			RelativePath: item.rel,
			SizeBytes:    int64(len(item.data)),
			SHA256:       strings.ToUpper(hex.EncodeToString(digest[:])),
		})
		total += int64(len(item.data))
	}
	receipt := quarantineextract.Receipt{
		SchemaVersion:            quarantineextract.SchemaVersion,
		Provider:                 "nexusmods",
		GameDomain:               "skyrimspecialedition",
		ArchiveSealSHA256:        strings.Repeat("B", 64),
		Entries:                  []quarantineextract.ArchiveEntry{{CandidateID: "nexus:skyrimspecialedition:123", GameScopedID: 123, FileID: 456, ArtifactKey: artifact, ArchiveSHA256: strings.Repeat("C", 64), ArchiveSizeBytes: 100, StagingRelativeRoot: artifact, Files: entries, ExtractedFileCount: len(entries), ExtractedBytes: total}},
		StagingRootCreated:       true,
		FilesystemReadsMade:      true,
		FilesystemWritesMade:     true,
		ProviderCallsMade:        false,
		NetworkCallsMade:         false,
		ArchivesExtracted:        true,
		ZipOnly:                  true,
		ArchiveIdentityRechecked: true,
		PathSafetyValidated:      true,
		SymlinksRejected:         true,
		FixedPermissionsUsed:     true,
		Installation:             false,
		FormalProfileWrite:       false,
		ModActivation:            false,
		LOOTApply:                false,
		LoadOrderApply:           false,
		CloudAutomaticInvocation: false,
	}
	receiptBytes, err := json.Marshal(receipt)
	if err != nil {
		t.Fatal(err)
	}
	return receiptBytes, Options{StagingRoot: root, MaxFileCount: 10, MaxFileBytes: 1 << 20, MaxTotalBytes: 2 << 20}
}
