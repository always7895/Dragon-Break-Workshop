package quarantineverify

import (
	"encoding/json"
	"errors"
	"os"
	"path/filepath"
	"testing"

	"skyrimmodops/supervisor/internal/downloadplan"
	"skyrimmodops/supervisor/internal/quarantinedownload"
)

func TestVerifyQuarantineArchiveSealSuccess(t *testing.T) {
	planBytes, receiptBytes, root := testFixture(t, []byte{'P', 'K', 0x03, 0x04, 0x01, 0x02, 0x03, 0x04})
	seal, err := Verify(planBytes, receiptBytes, Options{QuarantineRoot: root, MaxArchiveBytes: 1024, MaxTotalBytes: 4096})
	if err != nil {
		t.Fatalf("Verify() error = %v", err)
	}
	if seal.SchemaVersion != SchemaVersion || !seal.QuarantineVerified || !seal.FilesystemReadsMade || seal.FilesystemWritesMade || seal.ProviderCallsMade || !seal.PartFilesAbsent || !seal.ArchiveMagicVerified {
		t.Fatalf("unexpected seal safety state: %+v", seal)
	}
	if seal.ArchiveExtraction || seal.Installation || seal.FormalProfileWrite || seal.ModActivation || seal.LOOTApply || seal.LoadOrderApply || seal.CloudAutomaticInvocation {
		t.Fatalf("action boundary opened: %+v", seal)
	}
	if len(seal.Entries) != 1 || seal.Entries[0].ArchiveFormat != "zip" || seal.Entries[0].SHA256 == "" {
		t.Fatalf("unexpected entries: %+v", seal.Entries)
	}
}

func TestVerifyRejectsHashDrift(t *testing.T) {
	planBytes, receiptBytes, root := testFixture(t, []byte{'P', 'K', 0x03, 0x04, 0x01})
	var receipt quarantinedownload.Receipt
	if err := json.Unmarshal(receiptBytes, &receipt); err != nil {
		t.Fatal(err)
	}
	receipt.Entries[0].SHA256 = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
	receiptBytes = mustJSON(t, receipt)
	_, err := Verify(planBytes, receiptBytes, Options{QuarantineRoot: root, MaxArchiveBytes: 1024, MaxTotalBytes: 4096})
	if !errors.Is(err, ErrArchiveIdentityMismatch) {
		t.Fatalf("error = %v, want ErrArchiveIdentityMismatch", err)
	}
}

func TestVerifyRejectsPartFile(t *testing.T) {
	planBytes, receiptBytes, root := testFixture(t, []byte{0x37, 0x7A, 0xBC, 0xAF, 0x27, 0x1C, 0x00})
	var planValue downloadplan.Plan
	if err := json.Unmarshal(planBytes, &planValue); err != nil {
		t.Fatal(err)
	}
	partPath := filepath.Join(root, filepath.FromSlash(planValue.Entries[0].QuarantineRelativePath))
	if err := os.WriteFile(partPath, []byte("partial"), 0o600); err != nil {
		t.Fatal(err)
	}
	_, err := Verify(planBytes, receiptBytes, Options{QuarantineRoot: root, MaxArchiveBytes: 1024, MaxTotalBytes: 4096})
	if !errors.Is(err, ErrPartFilePresent) {
		t.Fatalf("error = %v, want ErrPartFilePresent", err)
	}
}

func TestVerifyRejectsUnsupportedArchiveMagic(t *testing.T) {
	planBytes, receiptBytes, root := testFixture(t, []byte("not-an-archive"))
	_, err := Verify(planBytes, receiptBytes, Options{QuarantineRoot: root, MaxArchiveBytes: 1024, MaxTotalBytes: 4096})
	if !errors.Is(err, ErrUnsupportedArchive) {
		t.Fatalf("error = %v, want ErrUnsupportedArchive", err)
	}
}

func TestVerifyRejectsByteLimit(t *testing.T) {
	planBytes, receiptBytes, root := testFixture(t, []byte{'R', 'a', 'r', '!', 0x1A, 0x07, 0x01, 0x00, 0x01})
	_, err := Verify(planBytes, receiptBytes, Options{QuarantineRoot: root, MaxArchiveBytes: 8, MaxTotalBytes: 8})
	if !errors.Is(err, ErrArchiveLimitExceeded) {
		t.Fatalf("error = %v, want ErrArchiveLimitExceeded", err)
	}
}

func TestVerifyRejectsOpenDownloadSafetyBoundary(t *testing.T) {
	planBytes, receiptBytes, root := testFixture(t, []byte{'P', 'K', 0x05, 0x06, 0x00})
	var receipt quarantinedownload.Receipt
	if err := json.Unmarshal(receiptBytes, &receipt); err != nil {
		t.Fatal(err)
	}
	receipt.ArchivesExtracted = true
	receiptBytes = mustJSON(t, receipt)
	if _, err := Verify(planBytes, receiptBytes, Options{QuarantineRoot: root, MaxArchiveBytes: 1024, MaxTotalBytes: 4096}); err == nil {
		t.Fatal("Verify() succeeded with open archive extraction boundary")
	}
}

func testFixture(t *testing.T, archive []byte) ([]byte, []byte, string) {
	t.Helper()
	const artifactKey = "0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF0123456789ABCDEF"
	planValue := downloadplan.Plan{
		SchemaVersion:              downloadplan.SchemaVersion,
		Provider:                   "nexusmods",
		GameDomain:                 "skyrimspecialedition",
		AcquisitionManifestSHA256:  "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
		LinkResolutionSHA256:       "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB",
		PlanOnly:                   true,
		ProviderCallsMade:          false,
		RawDownloadURLsPresent:     false,
		FilesystemWritesAuthorized: false,
		DownloadAuthorized:         false,
		FormalProfileWrite:         false,
		ModActivation:              false,
		LOOTApply:                  false,
		LoadOrderApply:             false,
		CloudAutomaticInvocation:   false,
		Entries: []downloadplan.Entry{{
			CandidateID:            "nexus:skyrimspecialedition:1",
			GameScopedID:           1,
			FileID:                 2,
			FileName:               "fixture.zip",
			Version:                "1.0",
			LinkCount:              1,
			ExpectedLinkSetSHA256:  "CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC",
			ArtifactKey:            artifactKey,
			QuarantineRelativePath: "quarantine/" + artifactKey + ".part",
			FinalRelativePath:      "quarantine/" + artifactKey + ".archive",
		}},
	}
	planBytes := mustJSON(t, planValue)
	root := t.TempDir()
	archivePath := filepath.Join(root, "quarantine", artifactKey+".archive")
	if err := os.MkdirAll(filepath.Dir(archivePath), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(archivePath, archive, 0o600); err != nil {
		t.Fatal(err)
	}
	receipt := quarantinedownload.Receipt{
		SchemaVersion:             quarantinedownload.SchemaVersion,
		Provider:                  "nexusmods",
		GameDomain:                "skyrimspecialedition",
		AcquisitionManifestSHA256: planValue.AcquisitionManifestSHA256,
		DownloadPlanSHA256:        sha256Upper(planBytes),
		Entries: []quarantinedownload.Entry{{
			CandidateID:       planValue.Entries[0].CandidateID,
			GameScopedID:      planValue.Entries[0].GameScopedID,
			FileID:            planValue.Entries[0].FileID,
			ArtifactKey:       artifactKey,
			FinalRelativePath: planValue.Entries[0].FinalRelativePath,
			SizeBytes:         int64(len(archive)),
			SHA256:            sha256Upper(archive),
		}},
		ExplicitInvocation:       true,
		ProviderCallsMade:        true,
		FilesystemWritesMade:     true,
		DownloadsCompleted:       true,
		RawDownloadURLsPersisted: false,
		ArchivesExtracted:        false,
		FormalProfileWrite:       false,
		ModActivation:            false,
		LOOTApply:                 false,
		LoadOrderApply:            false,
		CloudAutomaticInvocation:  false,
	}
	return planBytes, mustJSON(t, receipt), root
}

func mustJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return data
}
