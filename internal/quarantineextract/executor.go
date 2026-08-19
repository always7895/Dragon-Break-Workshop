package quarantineextract

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/quarantineverify"
)

func Execute(sealBytes []byte, options Options) (Receipt, error) {
	if err := validateOptions(options); err != nil {
		return Receipt{}, err
	}

	var seal quarantineverify.Seal
	if err := decodeStrict("Event105 archive seal", sealBytes, &seal); err != nil {
		return Receipt{}, err
	}
	if err := validateSeal(seal); err != nil {
		return Receipt{}, err
	}

	quarantineRoot, stagingRoot, err := resolveRoots(options.QuarantineRoot, options.StagingRoot)
	if err != nil {
		return Receipt{}, err
	}

	plans := make([]archivePlan, 0, len(seal.Entries))
	var totalExpanded int64
	for _, entry := range seal.Entries {
		if entry.ArchiveFormat != "zip" {
			return Receipt{}, fmt.Errorf("%w: candidate %q format %q", ErrUnsupportedArchiveFormat, entry.CandidateID, entry.ArchiveFormat)
		}
		archivePath, err := safeJoin(quarantineRoot, entry.FinalRelativePath)
		if err != nil {
			return Receipt{}, err
		}
		plan, err := inspectZIP(archivePath, entry, options)
		if err != nil {
			return Receipt{}, fmt.Errorf("inspect candidate %q: %w", entry.CandidateID, err)
		}
		if totalExpanded > options.MaxTotalExpandedBytes-plan.Bytes {
			return Receipt{}, ErrExpansionLimitExceeded
		}
		totalExpanded += plan.Bytes
		plans = append(plans, plan)
	}
	sort.Slice(plans, func(i, j int) bool { return plans[i].Seal.CandidateID < plans[j].Seal.CandidateID })

	if err := os.Mkdir(stagingRoot, 0o700); err != nil {
		return Receipt{}, errors.New("create new staging root")
	}
	rollback := func(cause error) (Receipt, error) {
		if err := os.RemoveAll(stagingRoot); err != nil {
			return Receipt{}, fmt.Errorf("%w; staging rollback failed", cause)
		}
		return Receipt{}, cause
	}

	receiptEntries := make([]ArchiveEntry, 0, len(plans))
	for _, planned := range plans {
		entry, err := extractZIP(quarantineRoot, stagingRoot, planned, options)
		if err != nil {
			return rollback(fmt.Errorf("extract candidate %q: %w", planned.Seal.CandidateID, err))
		}
		receiptEntries = append(receiptEntries, entry)
	}

	return Receipt{
		SchemaVersion:            SchemaVersion,
		Provider:                 seal.Provider,
		GameDomain:               seal.GameDomain,
		ArchiveSealSHA256:        sha256Upper(sealBytes),
		Entries:                  receiptEntries,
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
	}, nil
}

func validateOptions(options Options) error {
	if options.MaxEntriesPerArchive <= 0 || options.MaxFileBytes <= 0 || options.MaxArchiveExpandedBytes <= 0 || options.MaxTotalExpandedBytes <= 0 || options.MaxRelativePathBytes <= 0 || options.MaxCompressionRatio <= 0 {
		return errors.New("all extraction limits must be positive")
	}
	if options.MaxArchiveExpandedBytes < options.MaxFileBytes || options.MaxTotalExpandedBytes < options.MaxArchiveExpandedBytes {
		return errors.New("extraction byte limits must satisfy file <= archive <= total")
	}
	return nil
}

func validateSeal(seal quarantineverify.Seal) error {
	if seal.SchemaVersion != quarantineverify.SchemaVersion || seal.Provider != "nexusmods" || strings.TrimSpace(seal.GameDomain) == "" || len(seal.Entries) == 0 {
		return errors.New("Event105 archive seal identity is invalid")
	}
	if !seal.QuarantineVerified || !seal.FilesystemReadsMade || seal.FilesystemWritesMade || seal.ProviderCallsMade || !seal.PartFilesAbsent || !seal.ArchiveMagicVerified {
		return errors.New("Event105 archive seal verification boundary is invalid")
	}
	if seal.ArchiveExtraction || seal.Installation || seal.FormalProfileWrite || seal.ModActivation || seal.LOOTApply || seal.LoadOrderApply || seal.CloudAutomaticInvocation {
		return errors.New("Event105 archive seal action boundary is open")
	}
	seenCandidates := make(map[string]bool, len(seal.Entries))
	seenArtifacts := make(map[string]bool, len(seal.Entries))
	for _, entry := range seal.Entries {
		if strings.TrimSpace(entry.CandidateID) == "" || entry.GameScopedID <= 0 || entry.FileID <= 0 || !validSHA256(entry.ArtifactKey) || !validSHA256(entry.SHA256) || entry.SizeBytes <= 0 {
			return errors.New("Event105 archive seal contains an incomplete entry")
		}
		if seenCandidates[entry.CandidateID] || seenArtifacts[entry.ArtifactKey] {
			return errors.New("Event105 archive seal contains duplicate logical identity")
		}
		seenCandidates[entry.CandidateID] = true
		seenArtifacts[entry.ArtifactKey] = true
		expectedPath := "quarantine/" + entry.ArtifactKey + ".archive"
		if entry.FinalRelativePath != expectedPath {
			return fmt.Errorf("Event105 archive seal has unexpected relative path for candidate %q", entry.CandidateID)
		}
	}
	return nil
}

func resolveRoots(quarantineRoot, stagingRoot string) (string, string, error) {
	quarantineRoot = strings.TrimSpace(quarantineRoot)
	stagingRoot = strings.TrimSpace(stagingRoot)
	if quarantineRoot == "" || stagingRoot == "" {
		return "", "", errors.New("quarantine root and staging root are required")
	}
	qAbs, err := filepath.Abs(quarantineRoot)
	if err != nil {
		return "", "", errors.New("resolve quarantine root")
	}
	sAbs, err := filepath.Abs(stagingRoot)
	if err != nil {
		return "", "", errors.New("resolve staging root")
	}
	qInfo, err := os.Stat(qAbs)
	if err != nil || !qInfo.IsDir() {
		return "", "", errors.New("quarantine root must be an existing directory")
	}
	if _, err := os.Lstat(sAbs); err == nil {
		return "", "", errors.New("staging root must not already exist")
	} else if !errors.Is(err, os.ErrNotExist) {
		return "", "", errors.New("inspect staging root")
	}
	parentInfo, err := os.Stat(filepath.Dir(sAbs))
	if err != nil || !parentInfo.IsDir() {
		return "", "", errors.New("staging root parent must be an existing directory")
	}
	if pathsOverlap(qAbs, sAbs) {
		return "", "", errors.New("staging root must be disjoint from quarantine root")
	}
	return qAbs, sAbs, nil
}

func pathsOverlap(a, b string) bool {
	return isSameOrDescendant(a, b) || isSameOrDescendant(b, a)
}

func isSameOrDescendant(parent, child string) bool {
	rel, err := filepath.Rel(parent, child)
	if err != nil {
		return false
	}
	if rel == "." {
		return true
	}
	return rel != ".." && !strings.HasPrefix(rel, ".."+string(filepath.Separator)) && !filepath.IsAbs(rel)
}

func decodeStrict(label string, data []byte, target any) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		return fmt.Errorf("decode %s: %w", label, err)
	}
	var extra any
	if err := decoder.Decode(&extra); !errors.Is(err, io.EOF) {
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
	decoded, err := hex.DecodeString(value)
	return err == nil && len(decoded) == sha256.Size
}
