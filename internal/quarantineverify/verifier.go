package quarantineverify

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
	"strings"

	"skyrimmodops/supervisor/internal/downloadplan"
	"skyrimmodops/supervisor/internal/quarantinedownload"
)

const SchemaVersion = "modops.event105-quarantine-archive-seal.v1"

var (
	ErrArchiveIdentityMismatch = errors.New("quarantine archive identity mismatch")
	ErrPartFilePresent         = errors.New("quarantine part file is still present")
	ErrUnsupportedArchive      = errors.New("unsupported quarantine archive format")
	ErrArchiveLimitExceeded    = errors.New("quarantine archive verification byte limit exceeded")
)

type Options struct {
	QuarantineRoot  string
	MaxArchiveBytes int64
	MaxTotalBytes   int64
}

type Seal struct {
	SchemaVersion            string  `json:"schema_version"`
	Provider                 string  `json:"provider"`
	GameDomain               string  `json:"game_domain"`
	DownloadPlanSHA256       string  `json:"download_plan_sha256"`
	DownloadReceiptSHA256    string  `json:"download_receipt_sha256"`
	Entries                  []Entry `json:"entries"`
	QuarantineVerified       bool    `json:"quarantine_verified"`
	FilesystemReadsMade      bool    `json:"filesystem_reads_made"`
	FilesystemWritesMade     bool    `json:"filesystem_writes_made"`
	ProviderCallsMade        bool    `json:"provider_calls_made"`
	PartFilesAbsent          bool    `json:"part_files_absent"`
	ArchiveMagicVerified     bool    `json:"archive_magic_verified"`
	ArchiveExtraction        bool    `json:"archive_extraction_authorized"`
	Installation             bool    `json:"installation_authorized"`
	FormalProfileWrite       bool    `json:"formal_profile_write_authorized"`
	ModActivation            bool    `json:"mod_activation_authorized"`
	LOOTApply                bool    `json:"loot_apply_authorized"`
	LoadOrderApply           bool    `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation bool    `json:"cloud_automatic_invocation"`
}

type Entry struct {
	CandidateID       string `json:"candidate_id"`
	GameScopedID      int64  `json:"game_scoped_id"`
	FileID            int64  `json:"file_id"`
	ArtifactKey       string `json:"artifact_key"`
	FinalRelativePath string `json:"final_relative_path"`
	SizeBytes         int64  `json:"size_bytes"`
	SHA256            string `json:"sha256"`
	ArchiveFormat     string `json:"archive_format"`
}

func Verify(planBytes, receiptBytes []byte, options Options) (Seal, error) {
	if options.MaxArchiveBytes <= 0 || options.MaxTotalBytes <= 0 || options.MaxTotalBytes < options.MaxArchiveBytes {
		return Seal{}, errors.New("verification byte limits must be positive and max total bytes must be >= max archive bytes")
	}
	root := strings.TrimSpace(options.QuarantineRoot)
	if root == "" {
		return Seal{}, errors.New("quarantine root is required")
	}
	rootAbs, err := filepath.Abs(root)
	if err != nil {
		return Seal{}, errors.New("resolve quarantine root")
	}
	rootInfo, err := os.Stat(rootAbs)
	if err != nil {
		return Seal{}, errors.New("inspect quarantine root")
	}
	if !rootInfo.IsDir() {
		return Seal{}, errors.New("quarantine root is not a directory")
	}

	var planValue downloadplan.Plan
	if err := decodeStrict("immutable download plan", planBytes, &planValue); err != nil {
		return Seal{}, err
	}
	var receipt quarantinedownload.Receipt
	if err := decodeStrict("quarantine download receipt", receiptBytes, &receipt); err != nil {
		return Seal{}, err
	}
	if err := validateInputs(planValue, planBytes, receipt); err != nil {
		return Seal{}, err
	}

	receiptByCandidate := make(map[string]quarantinedownload.Entry, len(receipt.Entries))
	for _, item := range receipt.Entries {
		if _, exists := receiptByCandidate[item.CandidateID]; exists {
			return Seal{}, fmt.Errorf("download receipt repeats candidate %q", item.CandidateID)
		}
		receiptByCandidate[item.CandidateID] = item
	}
	if len(receiptByCandidate) != len(planValue.Entries) {
		return Seal{}, errors.New("download receipt does not exactly cover immutable download plan entries")
	}

	entries := make([]Entry, 0, len(planValue.Entries))
	var totalBytes int64
	for _, planned := range planValue.Entries {
		downloaded, ok := receiptByCandidate[planned.CandidateID]
		if !ok {
			return Seal{}, fmt.Errorf("missing downloaded archive receipt for candidate %q", planned.CandidateID)
		}
		if err := validateEntryIdentity(planned, downloaded); err != nil {
			return Seal{}, err
		}
		if downloaded.SizeBytes <= 0 || downloaded.SizeBytes > options.MaxArchiveBytes {
			return Seal{}, fmt.Errorf("%w: candidate %q", ErrArchiveLimitExceeded, planned.CandidateID)
		}
		if totalBytes > options.MaxTotalBytes-downloaded.SizeBytes {
			return Seal{}, ErrArchiveLimitExceeded
		}
		totalBytes += downloaded.SizeBytes

		partPath, err := safeJoin(rootAbs, planned.QuarantineRelativePath)
		if err != nil {
			return Seal{}, err
		}
		if _, err := os.Lstat(partPath); err == nil {
			return Seal{}, fmt.Errorf("%w: candidate %q", ErrPartFilePresent, planned.CandidateID)
		} else if !errors.Is(err, os.ErrNotExist) {
			return Seal{}, errors.New("inspect quarantine part path")
		}

		archivePath, err := safeJoin(rootAbs, planned.FinalRelativePath)
		if err != nil {
			return Seal{}, err
		}
		format, size, hash, err := verifyArchive(archivePath, downloaded.SizeBytes, downloaded.SHA256)
		if err != nil {
			return Seal{}, fmt.Errorf("verify candidate %q: %w", planned.CandidateID, err)
		}
		entries = append(entries, Entry{
			CandidateID:       planned.CandidateID,
			GameScopedID:      planned.GameScopedID,
			FileID:            planned.FileID,
			ArtifactKey:       planned.ArtifactKey,
			FinalRelativePath: planned.FinalRelativePath,
			SizeBytes:         size,
			SHA256:            hash,
			ArchiveFormat:     format,
		})
	}
	sort.Slice(entries, func(i, j int) bool { return entries[i].CandidateID < entries[j].CandidateID })

	return Seal{
		SchemaVersion:            SchemaVersion,
		Provider:                 planValue.Provider,
		GameDomain:               planValue.GameDomain,
		DownloadPlanSHA256:       sha256Upper(planBytes),
		DownloadReceiptSHA256:    sha256Upper(receiptBytes),
		Entries:                  entries,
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
	}, nil
}

func validateInputs(planValue downloadplan.Plan, planBytes []byte, receipt quarantinedownload.Receipt) error {
	if planValue.SchemaVersion != downloadplan.SchemaVersion || planValue.Provider != "nexusmods" || strings.TrimSpace(planValue.GameDomain) == "" || len(planValue.Entries) == 0 {
		return errors.New("immutable download plan identity is invalid")
	}
	if !planValue.PlanOnly || planValue.ProviderCallsMade || planValue.RawDownloadURLsPresent || planValue.FilesystemWritesAuthorized || planValue.DownloadAuthorized || planValue.FormalProfileWrite || planValue.ModActivation || planValue.LOOTApply || planValue.LoadOrderApply || planValue.CloudAutomaticInvocation {
		return errors.New("immutable download plan safety boundary is open")
	}
	if receipt.SchemaVersion != quarantinedownload.SchemaVersion || receipt.Provider != planValue.Provider || receipt.GameDomain != planValue.GameDomain || len(receipt.Entries) == 0 {
		return errors.New("quarantine download receipt identity is invalid")
	}
	if receipt.DownloadPlanSHA256 != sha256Upper(planBytes) {
		return errors.New("quarantine download receipt is not bound to the immutable download plan bytes")
	}
	if !receipt.ExplicitInvocation || !receipt.ProviderCallsMade || !receipt.FilesystemWritesMade || !receipt.DownloadsCompleted || receipt.RawDownloadURLsPersisted || receipt.ArchivesExtracted || receipt.FormalProfileWrite || receipt.ModActivation || receipt.LOOTApply || receipt.LoadOrderApply || receipt.CloudAutomaticInvocation {
		return errors.New("quarantine download receipt safety boundary is invalid")
	}
	return nil
}

func validateEntryIdentity(planned downloadplan.Entry, downloaded quarantinedownload.Entry) error {
	if planned.CandidateID != downloaded.CandidateID || planned.GameScopedID != downloaded.GameScopedID || planned.FileID != downloaded.FileID || planned.ArtifactKey != downloaded.ArtifactKey || planned.FinalRelativePath != downloaded.FinalRelativePath {
		return fmt.Errorf("%w: candidate %q metadata drift", ErrArchiveIdentityMismatch, planned.CandidateID)
	}
	if !validSHA256(downloaded.SHA256) {
		return fmt.Errorf("%w: candidate %q has invalid SHA-256", ErrArchiveIdentityMismatch, planned.CandidateID)
	}
	return nil
}

func verifyArchive(archivePath string, expectedSize int64, expectedSHA string) (string, int64, string, error) {
	info, err := os.Lstat(archivePath)
	if err != nil {
		return "", 0, "", errors.New("inspect quarantine archive")
	}
	if info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular() {
		return "", 0, "", errors.New("quarantine archive must be a regular non-symlink file")
	}
	if info.Size() != expectedSize {
		return "", 0, "", ErrArchiveIdentityMismatch
	}
	file, err := os.Open(archivePath)
	if err != nil {
		return "", 0, "", errors.New("open quarantine archive")
	}
	defer file.Close()

	header := make([]byte, 8)
	n, err := io.ReadFull(file, header)
	if err != nil && !errors.Is(err, io.ErrUnexpectedEOF) {
		return "", 0, "", errors.New("read quarantine archive header")
	}
	header = header[:n]
	format := detectArchiveFormat(header)
	if format == "" {
		return "", 0, "", ErrUnsupportedArchive
	}
	if _, err := file.Seek(0, io.SeekStart); err != nil {
		return "", 0, "", errors.New("rewind quarantine archive")
	}
	hash := sha256.New()
	written, err := io.Copy(hash, file)
	if err != nil {
		return "", 0, "", errors.New("hash quarantine archive")
	}
	actualSHA := strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
	if written != expectedSize || actualSHA != strings.ToUpper(expectedSHA) {
		return "", 0, "", ErrArchiveIdentityMismatch
	}
	return format, written, actualSHA, nil
}

func detectArchiveFormat(header []byte) string {
	switch {
	case len(header) >= 4 && (bytes.Equal(header[:4], []byte{'P', 'K', 0x03, 0x04}) || bytes.Equal(header[:4], []byte{'P', 'K', 0x05, 0x06}) || bytes.Equal(header[:4], []byte{'P', 'K', 0x07, 0x08})):
		return "zip"
	case len(header) >= 6 && bytes.Equal(header[:6], []byte{0x37, 0x7A, 0xBC, 0xAF, 0x27, 0x1C}):
		return "7z"
	case len(header) >= 7 && bytes.Equal(header[:7], []byte{'R', 'a', 'r', '!', 0x1A, 0x07, 0x00}):
		return "rar4"
	case len(header) >= 8 && bytes.Equal(header[:8], []byte{'R', 'a', 'r', '!', 0x1A, 0x07, 0x01, 0x00}):
		return "rar5"
	default:
		return ""
	}
}

func safeJoin(root, relative string) (string, error) {
	if err := validateRelativePath(relative); err != nil {
		return "", err
	}
	converted := filepath.FromSlash(relative)
	joined := filepath.Join(root, converted)
	cleanRoot := filepath.Clean(root)
	cleanJoined := filepath.Clean(joined)
	rel, err := filepath.Rel(cleanRoot, cleanJoined)
	if err != nil || rel == "." || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) || filepath.IsAbs(rel) {
		return "", errors.New("quarantine path escapes quarantine root")
	}
	return cleanJoined, nil
}

func validateRelativePath(value string) error {
	if strings.TrimSpace(value) != value || value == "" || strings.Contains(value, "\\") || path.IsAbs(value) || filepath.IsAbs(value) {
		return errors.New("quarantine path must be a normalized relative slash path")
	}
	cleaned := path.Clean(value)
	if cleaned != value || cleaned == "." || cleaned == ".." || strings.HasPrefix(cleaned, "../") || !strings.HasPrefix(cleaned, "quarantine/") {
		return errors.New("quarantine path is invalid")
	}
	return nil
}

func decodeStrict(label string, data []byte, target any) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		return fmt.Errorf("decode %s: %w", label, err)
	}
	if err := decoder.Decode(&struct{}{}); !errors.Is(err, io.EOF) {
		return fmt.Errorf("decode %s: trailing JSON data", label)
	}
	return nil
}

func sha256Upper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func validSHA256(value string) bool {
	if len(value) != 64 || value != strings.ToUpper(value) {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}
