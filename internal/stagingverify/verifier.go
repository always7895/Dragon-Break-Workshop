package stagingverify

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strconv"
	"strings"

	"skyrimmodops/supervisor/internal/quarantineextract"
)

const SchemaVersion = "modops.event107-staging-tree-seal.v1"

var (
	ErrInvalidExtractionReceipt = errors.New("invalid Event106 extraction receipt")
	ErrUnsafeStagingReceipt     = errors.New("unsafe Event106 staging receipt")
	ErrStagingIdentityDrift     = errors.New("staged file identity drift")
	ErrUnexpectedStagingEntry   = errors.New("unexpected staging entry")
	ErrStagingPathRedirect      = errors.New("staging path resolution redirected")
	ErrVerificationLimit        = errors.New("staging verification limit exceeded")
)

type Options struct {
	StagingRoot   string
	MaxFileCount  int
	MaxFileBytes  int64
	MaxTotalBytes int64
}

type Seal struct {
	SchemaVersion                   string      `json:"schema_version"`
	Provider                        string      `json:"provider"`
	GameDomain                      string      `json:"game_domain"`
	ExtractionReceiptSHA256         string      `json:"extraction_receipt_sha256"`
	Entries                         []EntrySeal `json:"entries"`
	VerifiedFileCount               int         `json:"verified_file_count"`
	VerifiedBytes                   int64       `json:"verified_bytes"`
	StagingTreeSHA256               string      `json:"staging_tree_sha256"`
	ExactCoverageVerified           bool        `json:"exact_coverage_verified"`
	UnexpectedEntriesRejected       bool        `json:"unexpected_entries_rejected"`
	FileIdentityRechecked           bool        `json:"file_identity_rechecked"`
	StagingPathResolutionValidated  bool        `json:"staging_path_resolution_validated"`
	SymlinksAndSpecialFilesRejected bool        `json:"symlinks_and_special_files_rejected"`
	FilesystemReadsMade             bool        `json:"filesystem_reads_made"`
	FilesystemWritesMade            bool        `json:"filesystem_writes_made"`
	ProviderCallsMade               bool        `json:"provider_calls_made"`
	NetworkCallsMade                bool        `json:"network_calls_made"`
	Installation                    bool        `json:"installation_authorized"`
	FormalProfileWrite              bool        `json:"formal_profile_write_authorized"`
	ModActivation                   bool        `json:"mod_activation_authorized"`
	LOOTApply                       bool        `json:"loot_apply_authorized"`
	LoadOrderApply                  bool        `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation        bool        `json:"cloud_automatic_invocation"`
}

type EntrySeal struct {
	CandidateID         string     `json:"candidate_id"`
	GameScopedID        int64      `json:"game_scoped_id"`
	FileID              int64      `json:"file_id"`
	ArtifactKey         string     `json:"artifact_key"`
	StagingRelativeRoot string     `json:"staging_relative_root"`
	Files               []FileSeal `json:"files"`
}

type FileSeal struct {
	RelativePath string `json:"relative_path"`
	SizeBytes    int64  `json:"size_bytes"`
	SHA256       string `json:"sha256"`
}

type expectedFile struct {
	EntryIndex int
	FileIndex  int
	SizeBytes  int64
	SHA256     string
}

func Verify(extractionReceiptBytes []byte, options Options) (Seal, error) {
	if len(extractionReceiptBytes) == 0 || strings.TrimSpace(options.StagingRoot) == "" {
		return Seal{}, ErrInvalidExtractionReceipt
	}
	if options.MaxFileCount <= 0 || options.MaxFileBytes <= 0 || options.MaxTotalBytes <= 0 {
		return Seal{}, ErrVerificationLimit
	}

	receipt, err := decodeReceipt(extractionReceiptBytes)
	if err != nil {
		return Seal{}, err
	}
	if err := validateReceiptBoundary(receipt); err != nil {
		return Seal{}, err
	}

	root, err := filepath.Abs(options.StagingRoot)
	if err != nil {
		return Seal{}, ErrUnsafeStagingReceipt
	}
	root = filepath.Clean(root)
	rootInfo, err := os.Lstat(root)
	if err != nil || !rootInfo.IsDir() || rootInfo.Mode()&os.ModeSymlink != 0 {
		return Seal{}, ErrUnsafeStagingReceipt
	}
	if err := requireUnredirected(root); err != nil {
		return Seal{}, err
	}

	expectedFiles, expectedDirs, totalExpected, err := buildExpected(receipt, options)
	if err != nil {
		return Seal{}, err
	}

	seen := make(map[string]bool, len(expectedFiles))
	var verifiedBytes int64
	verifiedCount := 0
	err = filepath.WalkDir(root, func(full string, entry os.DirEntry, walkErr error) error {
		if walkErr != nil {
			return ErrStagingIdentityDrift
		}
		rel, err := filepath.Rel(root, full)
		if err != nil {
			return ErrUnsafeStagingReceipt
		}
		if rel == "." {
			return nil
		}
		rel = filepath.ToSlash(rel)
		info, err := entry.Info()
		if err != nil {
			return ErrStagingIdentityDrift
		}
		if info.Mode()&os.ModeSymlink != 0 {
			return ErrStagingPathRedirect
		}
		if err := requireUnredirected(full); err != nil {
			return err
		}
		if entry.IsDir() {
			if !expectedDirs[rel] {
				return fmt.Errorf("%w: %s", ErrUnexpectedStagingEntry, rel)
			}
			return nil
		}
		if !info.Mode().IsRegular() {
			return fmt.Errorf("%w: %s", ErrUnexpectedStagingEntry, rel)
		}
		expected, ok := expectedFiles[rel]
		if !ok {
			return fmt.Errorf("%w: %s", ErrUnexpectedStagingEntry, rel)
		}
		if seen[rel] {
			return fmt.Errorf("%w: duplicate %s", ErrUnexpectedStagingEntry, rel)
		}
		if info.Size() != expected.SizeBytes || info.Size() > options.MaxFileBytes {
			return fmt.Errorf("%w: %s", ErrStagingIdentityDrift, rel)
		}
		verifiedBytes += info.Size()
		verifiedCount++
		if verifiedCount > options.MaxFileCount || verifiedBytes > options.MaxTotalBytes {
			return ErrVerificationLimit
		}
		digest, err := fileSHA256(full)
		if err != nil || digest != expected.SHA256 {
			return fmt.Errorf("%w: %s", ErrStagingIdentityDrift, rel)
		}
		seen[rel] = true
		return nil
	})
	if err != nil {
		return Seal{}, err
	}
	if verifiedCount != len(expectedFiles) || verifiedBytes != totalExpected {
		return Seal{}, ErrStagingIdentityDrift
	}
	for rel := range expectedFiles {
		if !seen[rel] {
			return Seal{}, fmt.Errorf("%w: missing %s", ErrStagingIdentityDrift, rel)
		}
	}

	entries := make([]EntrySeal, 0, len(receipt.Entries))
	for _, source := range receipt.Entries {
		files := make([]FileSeal, 0, len(source.Files))
		for _, file := range source.Files {
			files = append(files, FileSeal{RelativePath: file.RelativePath, SizeBytes: file.SizeBytes, SHA256: file.SHA256})
		}
		sort.Slice(files, func(i, j int) bool { return files[i].RelativePath < files[j].RelativePath })
		entries = append(entries, EntrySeal{
			CandidateID:         source.CandidateID,
			GameScopedID:        source.GameScopedID,
			FileID:              source.FileID,
			ArtifactKey:         source.ArtifactKey,
			StagingRelativeRoot: source.StagingRelativeRoot,
			Files:               files,
		})
	}
	sort.Slice(entries, func(i, j int) bool {
		if entries[i].CandidateID != entries[j].CandidateID {
			return entries[i].CandidateID < entries[j].CandidateID
		}
		return entries[i].FileID < entries[j].FileID
	})

	receiptHash := sha256.Sum256(extractionReceiptBytes)
	return Seal{
		SchemaVersion:                   SchemaVersion,
		Provider:                        receipt.Provider,
		GameDomain:                      receipt.GameDomain,
		ExtractionReceiptSHA256:         strings.ToUpper(hex.EncodeToString(receiptHash[:])),
		Entries:                         entries,
		VerifiedFileCount:               verifiedCount,
		VerifiedBytes:                   verifiedBytes,
		StagingTreeSHA256:               treeSHA256(entries),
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
	}, nil
}

func decodeReceipt(data []byte) (quarantineextract.Receipt, error) {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	var receipt quarantineextract.Receipt
	if err := decoder.Decode(&receipt); err != nil {
		return quarantineextract.Receipt{}, ErrInvalidExtractionReceipt
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		return quarantineextract.Receipt{}, ErrInvalidExtractionReceipt
	}
	return receipt, nil
}

func validateReceiptBoundary(receipt quarantineextract.Receipt) error {
	if receipt.SchemaVersion != quarantineextract.SchemaVersion || receipt.Provider != "nexusmods" || strings.TrimSpace(receipt.GameDomain) == "" || len(receipt.Entries) == 0 {
		return ErrInvalidExtractionReceipt
	}
	if !receipt.StagingRootCreated || !receipt.FilesystemReadsMade || !receipt.FilesystemWritesMade || receipt.ProviderCallsMade || receipt.NetworkCallsMade || !receipt.ArchivesExtracted || !receipt.ZipOnly || !receipt.ArchiveIdentityRechecked || !receipt.PathSafetyValidated || !receipt.SymlinksRejected || !receipt.FixedPermissionsUsed {
		return ErrInvalidExtractionReceipt
	}
	if receipt.Installation || receipt.FormalProfileWrite || receipt.ModActivation || receipt.LOOTApply || receipt.LoadOrderApply || receipt.CloudAutomaticInvocation {
		return ErrInvalidExtractionReceipt
	}
	return nil
}

func buildExpected(receipt quarantineextract.Receipt, options Options) (map[string]expectedFile, map[string]bool, int64, error) {
	expectedFiles := make(map[string]expectedFile)
	expectedDirs := make(map[string]bool)
	candidateSeen := make(map[string]bool)
	artifactSeen := make(map[string]bool)
	var total int64
	for entryIndex, entry := range receipt.Entries {
		if strings.TrimSpace(entry.CandidateID) == "" || entry.GameScopedID <= 0 || entry.FileID <= 0 || !validUpperHex64(entry.ArtifactKey) || entry.StagingRelativeRoot != entry.ArtifactKey || len(entry.Files) == 0 || entry.ExtractedFileCount != len(entry.Files) {
			return nil, nil, 0, ErrUnsafeStagingReceipt
		}
		if candidateSeen[entry.CandidateID] || artifactSeen[entry.ArtifactKey] {
			return nil, nil, 0, ErrUnsafeStagingReceipt
		}
		candidateSeen[entry.CandidateID] = true
		artifactSeen[entry.ArtifactKey] = true
		expectedDirs[entry.StagingRelativeRoot] = true
		var entryBytes int64
		for fileIndex, file := range entry.Files {
			if file.SizeBytes < 0 || file.SizeBytes > options.MaxFileBytes || !validUpperHex64(file.SHA256) || !safeSlashRelative(file.RelativePath) {
				return nil, nil, 0, ErrUnsafeStagingReceipt
			}
			rel := path.Join(entry.StagingRelativeRoot, file.RelativePath)
			if _, exists := expectedFiles[rel]; exists {
				return nil, nil, 0, ErrUnsafeStagingReceipt
			}
			expectedFiles[rel] = expectedFile{EntryIndex: entryIndex, FileIndex: fileIndex, SizeBytes: file.SizeBytes, SHA256: file.SHA256}
			for dir := path.Dir(rel); dir != "."; dir = path.Dir(dir) {
				expectedDirs[dir] = true
				if dir == entry.StagingRelativeRoot {
					break
				}
			}
			entryBytes += file.SizeBytes
			total += file.SizeBytes
			if total > options.MaxTotalBytes {
				return nil, nil, 0, ErrVerificationLimit
			}
		}
		if entry.ExtractedBytes != entryBytes {
			return nil, nil, 0, ErrUnsafeStagingReceipt
		}
	}
	if len(expectedFiles) > options.MaxFileCount {
		return nil, nil, 0, ErrVerificationLimit
	}
	return expectedFiles, expectedDirs, total, nil
}

func safeSlashRelative(value string) bool {
	if value == "" || strings.Contains(value, "\\") || strings.Contains(value, ":") || strings.HasPrefix(value, "/") || path.Clean(value) != value || value == "." {
		return false
	}
	for _, part := range strings.Split(value, "/") {
		if part == "" || part == "." || part == ".." {
			return false
		}
	}
	return true
}

func validUpperHex64(value string) bool {
	if len(value) != 64 {
		return false
	}
	for _, r := range value {
		if !((r >= '0' && r <= '9') || (r >= 'A' && r <= 'F')) {
			return false
		}
	}
	return true
}

func requireUnredirected(full string) error {
	absolute, err := filepath.Abs(full)
	if err != nil {
		return ErrStagingPathRedirect
	}
	originalInfo, err := os.Lstat(absolute)
	if err != nil || originalInfo.Mode()&(os.ModeSymlink|os.ModeIrregular) != 0 {
		return ErrStagingPathRedirect
	}
	resolved, err := filepath.EvalSymlinks(absolute)
	if err != nil {
		return ErrStagingPathRedirect
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(originalInfo, resolvedInfo) {
		return ErrStagingPathRedirect
	}
	return nil
}

func fileSHA256(filename string) (string, error) {
	file, err := os.Open(filename)
	if err != nil {
		return "", err
	}
	defer file.Close()
	hash := sha256.New()
	if _, err := io.Copy(hash, file); err != nil {
		return "", err
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil))), nil
}

func treeSHA256(entries []EntrySeal) string {
	hash := sha256.New()
	for _, entry := range entries {
		for _, file := range entry.Files {
			_, _ = hash.Write([]byte(entry.ArtifactKey))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(file.RelativePath))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(strconv.FormatInt(file.SizeBytes, 10)))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(file.SHA256))
			_, _ = hash.Write([]byte{'\n'})
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}
