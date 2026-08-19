package stagedcontent

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"path"
	"strings"

	"skyrimmodops/supervisor/internal/stagingverify"
)

func decodeSeal(data []byte) (stagingverify.Seal, error) {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	var seal stagingverify.Seal
	if err := decoder.Decode(&seal); err != nil {
		return stagingverify.Seal{}, ErrInvalidStagingSeal
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		return stagingverify.Seal{}, ErrInvalidStagingSeal
	}
	return seal, nil
}

func validateSealBoundary(seal stagingverify.Seal, options Options) error {
	if seal.SchemaVersion != stagingverify.SchemaVersion || seal.Provider != "nexusmods" || strings.TrimSpace(seal.GameDomain) == "" || len(seal.Entries) == 0 {
		return ErrInvalidStagingSeal
	}
	if !validUpperHex64(seal.ExtractionReceiptSHA256) || !validUpperHex64(seal.StagingTreeSHA256) || seal.VerifiedFileCount <= 0 || seal.VerifiedBytes < 0 {
		return ErrInvalidStagingSeal
	}
	if !seal.ExactCoverageVerified || !seal.UnexpectedEntriesRejected || !seal.FileIdentityRechecked || !seal.StagingPathResolutionValidated || !seal.SymlinksAndSpecialFilesRejected || !seal.FilesystemReadsMade || seal.FilesystemWritesMade || seal.ProviderCallsMade || seal.NetworkCallsMade {
		return ErrInvalidStagingSeal
	}
	if seal.Installation || seal.FormalProfileWrite || seal.ModActivation || seal.LOOTApply || seal.LoadOrderApply || seal.CloudAutomaticInvocation {
		return ErrInvalidStagingSeal
	}
	candidateSeen := make(map[string]bool)
	artifactSeen := make(map[string]bool)
	count := 0
	var total int64
	for _, entry := range seal.Entries {
		if strings.TrimSpace(entry.CandidateID) == "" || entry.GameScopedID <= 0 || entry.FileID <= 0 || !validUpperHex64(entry.ArtifactKey) || entry.StagingRelativeRoot != entry.ArtifactKey || len(entry.Files) == 0 {
			return ErrUnsafeStagingSeal
		}
		if candidateSeen[entry.CandidateID] || artifactSeen[entry.ArtifactKey] {
			return ErrUnsafeStagingSeal
		}
		candidateSeen[entry.CandidateID] = true
		artifactSeen[entry.ArtifactKey] = true
		fileSeen := make(map[string]bool)
		for _, file := range entry.Files {
			if !safeSlashRelative(file.RelativePath) || file.SizeBytes < 0 || file.SizeBytes > options.MaxFileBytes || !validUpperHex64(file.SHA256) || fileSeen[file.RelativePath] {
				return ErrUnsafeStagingSeal
			}
			fileSeen[file.RelativePath] = true
			count++
			total += file.SizeBytes
			if count > options.MaxFileCount || total > options.MaxTotalBytes {
				return ErrInventoryLimit
			}
		}
	}
	if count != seal.VerifiedFileCount || total != seal.VerifiedBytes {
		return ErrUnsafeStagingSeal
	}
	return nil
}

func buildExpected(seal stagingverify.Seal, options Options) (map[string]expectedFile, map[string]bool, int64, error) {
	expectedFiles := make(map[string]expectedFile)
	expectedDirs := make(map[string]bool)
	var total int64
	for _, entry := range seal.Entries {
		expectedDirs[entry.StagingRelativeRoot] = true
		for _, file := range entry.Files {
			rel := path.Join(entry.StagingRelativeRoot, file.RelativePath)
			if _, exists := expectedFiles[rel]; exists {
				return nil, nil, 0, ErrUnsafeStagingSeal
			}
			expectedFiles[rel] = expectedFile{SizeBytes: file.SizeBytes, SHA256: file.SHA256}
			for dir := path.Dir(rel); dir != "."; dir = path.Dir(dir) {
				expectedDirs[dir] = true
				if dir == entry.StagingRelativeRoot {
					break
				}
			}
			total += file.SizeBytes
			if total > options.MaxTotalBytes {
				return nil, nil, 0, ErrInventoryLimit
			}
		}
	}
	if len(expectedFiles) > options.MaxFileCount {
		return nil, nil, 0, ErrInventoryLimit
	}
	return expectedFiles, expectedDirs, total, nil
}

func logicalRelativePath(seal stagingverify.Seal, stagedRelative string) (string, bool) {
	for _, entry := range seal.Entries {
		prefix := entry.StagingRelativeRoot + "/"
		if strings.HasPrefix(stagedRelative, prefix) {
			logical := strings.TrimPrefix(stagedRelative, prefix)
			return logical, safeSlashRelative(logical)
		}
	}
	return "", false
}
