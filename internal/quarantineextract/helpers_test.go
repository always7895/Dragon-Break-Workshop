package quarantineextract

import (
	"archive/zip"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/quarantineverify"
)

const testArtifactKey = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"

type zipSpec struct {
	Name   string
	Data   []byte
	Mode   os.FileMode
	Method uint16
}

func defaultOptions(quarantineRoot, stagingRoot string) Options {
	return Options{
		QuarantineRoot:          quarantineRoot,
		StagingRoot:             stagingRoot,
		MaxEntriesPerArchive:    100,
		MaxFileBytes:            2 << 20,
		MaxArchiveExpandedBytes: 8 << 20,
		MaxTotalExpandedBytes:   16 << 20,
		MaxRelativePathBytes:    240,
		MaxCompressionRatio:     200,
	}
}

func prepareArchivePath(t *testing.T, root string) (string, string) {
	t.Helper()
	quarantineRoot := filepath.Join(root, "quarantine-root")
	dir := filepath.Join(quarantineRoot, "quarantine")
	if err := os.MkdirAll(dir, 0o700); err != nil {
		t.Fatal(err)
	}
	return quarantineRoot, filepath.Join(dir, testArtifactKey+".archive")
}

func writeZIP(t *testing.T, archivePath string, specs []zipSpec) (int64, string) {
	t.Helper()
	file, err := os.Create(archivePath)
	if err != nil {
		t.Fatal(err)
	}
	writer := zip.NewWriter(file)
	for _, spec := range specs {
		header := &zip.FileHeader{Name: spec.Name, Method: spec.Method}
		if spec.Mode != 0 {
			header.SetMode(spec.Mode)
		} else {
			header.SetMode(0o600)
		}
		entry, err := writer.CreateHeader(header)
		if err != nil {
			t.Fatal(err)
		}
		if _, err := entry.Write(spec.Data); err != nil {
			t.Fatal(err)
		}
	}
	if err := writer.Close(); err != nil {
		t.Fatal(err)
	}
	if err := file.Close(); err != nil {
		t.Fatal(err)
	}
	info, err := os.Stat(archivePath)
	if err != nil {
		t.Fatal(err)
	}
	return info.Size(), fileSHA256(t, archivePath)
}

func fileSHA256(t *testing.T, filePath string) string {
	t.Helper()
	data, err := os.ReadFile(filePath)
	if err != nil {
		t.Fatal(err)
	}
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func sealFor(size int64, hash, format string) quarantineverify.Seal {
	return quarantineverify.Seal{
		SchemaVersion:         quarantineverify.SchemaVersion,
		Provider:              "nexusmods",
		GameDomain:            "skyrimspecialedition",
		DownloadPlanSHA256:    strings.Repeat("B", 64),
		DownloadReceiptSHA256: strings.Repeat("C", 64),
		Entries: []quarantineverify.Entry{{
			CandidateID:       "nexus:skyrimspecialedition:1",
			GameScopedID:      1,
			FileID:            2,
			ArtifactKey:       testArtifactKey,
			FinalRelativePath: "quarantine/" + testArtifactKey + ".archive",
			SizeBytes:         size,
			SHA256:            hash,
			ArchiveFormat:     format,
		}},
		QuarantineVerified:       true,
		FilesystemReadsMade:      true,
		FilesystemWritesMade:     false,
		ProviderCallsMade:        false,
		PartFilesAbsent:          true,
		ArchiveMagicVerified:     true,
		ArchiveExtraction:        false,
		Installation:             false,
		FormalProfileWrite:       false,
		ModActivation:            false,
		LOOTApply:                false,
		LoadOrderApply:           false,
		CloudAutomaticInvocation: false,
	}
}

func marshalSeal(t *testing.T, seal quarantineverify.Seal) []byte {
	t.Helper()
	data, err := json.Marshal(seal)
	if err != nil {
		t.Fatal(err)
	}
	return data
}
