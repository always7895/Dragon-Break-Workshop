package materializedaudit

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
	"unicode/utf8"

	"skyrimmodops/supervisor/internal/executiontranscript"
	"skyrimmodops/supervisor/internal/materializationverify"
	"skyrimmodops/supervisor/internal/payloadadmission"
	"skyrimmodops/supervisor/internal/stagedcontent"
)

const SchemaVersion = "modops.event121-materialized-runtime-surface-audit.v1"

var (
	ErrInvalidInput               = errors.New("invalid Event121 runtime surface audit input")
	ErrSealBinding                = errors.New("Event120 materialized destination seal binding mismatch")
	ErrUnsafeTranscript           = errors.New("unsafe Event117 execution transcript")
	ErrUnsafeDestination          = errors.New("unsafe materialized destination")
	ErrDestinationIdentity        = errors.New("materialized destination identity drift")
	ErrUnexpectedDestination      = errors.New("unexpected materialized destination entry")
	ErrVerificationLimit          = errors.New("runtime surface verification limit exceeded")
	ErrExecutableMagicMismatch    = errors.New("executable extension does not contain PE magic")
	ErrRuntimeCategoryDrift       = errors.New("materialized runtime category drift")
	ErrNativePEReviewNotInherited = errors.New("native PE review handling was not inherited")
)

type Options struct {
	DestinationRoot   string
	DestinationID     string
	MaxFileCount      int
	MaxDirectoryCount int
	MaxFileBytes      int64
	MaxTotalBytes     int64
}

type Audit struct {
	SchemaVersion                           string      `json:"schema_version"`
	Provider                                string      `json:"provider"`
	GameDomain                              string      `json:"game_domain"`
	ExecutionTranscriptDocumentSHA256       string      `json:"execution_transcript_document_sha256"`
	MaterializedDestinationSealDocSHA256    string      `json:"materialized_destination_seal_document_sha256"`
	SourceTransactionTranscriptSHA256       string      `json:"source_transaction_transcript_sha256"`
	SourceMaterializedDestinationSealSHA256 string      `json:"source_materialized_destination_seal_sha256"`
	DestinationID                           string      `json:"destination_id"`
	Files                                   []FileAudit `json:"files"`
	VerifiedDirectoryCount                  int         `json:"verified_directory_count"`
	VerifiedFileCount                       int         `json:"verified_file_count"`
	VerifiedBytes                           int64       `json:"verified_bytes"`
	NativePEFileCount                       int         `json:"native_pe_file_count"`
	AllTargetCategoriesConcordant           bool        `json:"all_target_categories_concordant"`
	ExecutableSurfaceReviewed               bool        `json:"executable_surface_reviewed"`
	ExactDestinationCoverageRechecked       bool        `json:"exact_destination_coverage_rechecked"`
	FileIdentityRechecked                   bool        `json:"file_identity_rechecked"`
	TargetPathSemanticsChecked              bool        `json:"target_path_semantics_checked"`
	PEMagicChecked                          bool        `json:"pe_magic_checked"`
	ExecutableExtensionConsistencyChecked   bool        `json:"executable_extension_consistency_checked"`
	RuntimeSurfaceAuditSHA256               string      `json:"runtime_surface_audit_sha256"`
	ReadOnlyAudit                           bool        `json:"read_only_audit"`
	FilesystemReadsMade                     bool        `json:"filesystem_reads_made"`
	FilesystemWritesMade                    bool        `json:"filesystem_writes_made"`
	ProviderCallsMade                       bool        `json:"provider_calls_made"`
	NetworkCallsMade                        bool        `json:"network_calls_made"`
	Installation                            bool        `json:"installation_authorized"`
	FormalProfileWrite                      bool        `json:"formal_profile_write_authorized"`
	ModActivation                           bool        `json:"mod_activation_authorized"`
	LOOTApply                               bool        `json:"loot_apply_authorized"`
	LoadOrderApply                          bool        `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegration            bool        `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation                bool        `json:"cloud_automatic_invocation"`
	ProductionScopeIncluded                 bool        `json:"production_scope_included"`
	DevelopmentOnly                         bool        `json:"development_only"`
}

type FileAudit struct {
	TargetRelativePath      string `json:"target_relative_path"`
	SizeBytes               int64  `json:"size_bytes"`
	SHA256                  string `json:"sha256"`
	SourceCategory          string `json:"source_category"`
	SourceHandlingClass     string `json:"source_handling_class"`
	ObservedCategory        string `json:"observed_category"`
	PEMagicPresent          bool   `json:"pe_magic_present"`
	ExecutableExtension     bool   `json:"executable_extension"`
	CategoryConcordant      bool   `json:"category_concordant"`
	NativePEReviewInherited bool   `json:"native_pe_review_inherited"`
}

type expectedFile struct {
	Intent executiontranscript.FileIntent
}

func Inspect(transcriptBytes, sealBytes []byte, options Options) (Audit, error) {
	if len(bytes.TrimSpace(transcriptBytes)) == 0 || len(bytes.TrimSpace(sealBytes)) == 0 || strings.TrimSpace(options.DestinationRoot) == "" {
		return Audit{}, ErrInvalidInput
	}
	if options.MaxFileCount <= 0 || options.MaxDirectoryCount <= 0 || options.MaxFileBytes <= 0 || options.MaxTotalBytes <= 0 {
		return Audit{}, ErrVerificationLimit
	}
	if !validDestinationID(options.DestinationID) {
		return Audit{}, ErrUnsafeDestination
	}

	var transcript executiontranscript.Transcript
	if err := decodeStrict(transcriptBytes, &transcript); err != nil {
		return Audit{}, err
	}
	expectedFiles, expectedDirs, expectedBytes, err := validateTranscript(transcript, options)
	if err != nil {
		return Audit{}, err
	}

	var seal materializationverify.Seal
	if err := decodeStrict(sealBytes, &seal); err != nil {
		return Audit{}, err
	}
	transcriptDocSHA := sha256Upper(transcriptBytes)
	if err := validateSeal(seal, transcript, transcriptDocSHA); err != nil {
		return Audit{}, err
	}

	root, resolvedRoot, err := validateDestinationRoot(options.DestinationRoot, options.DestinationID)
	if err != nil {
		return Audit{}, err
	}

	seenFiles := make(map[string]bool, len(expectedFiles))
	seenDirs := make(map[string]bool, len(expectedDirs))
	fileAudits := make([]FileAudit, 0, len(expectedFiles))
	verifiedFiles := 0
	verifiedDirs := 0
	var verifiedBytes int64
	nativePECount := 0

	err = filepath.WalkDir(root, func(full string, entry os.DirEntry, walkErr error) error {
		if walkErr != nil {
			return ErrDestinationIdentity
		}
		rel, err := filepath.Rel(root, full)
		if err != nil {
			return ErrDestinationIdentity
		}
		if rel == "." {
			return nil
		}
		rel = filepath.ToSlash(rel)
		key := strings.ToLower(rel)
		if entry.Type()&os.ModeSymlink != 0 {
			return fmt.Errorf("%w: %s", ErrDestinationIdentity, rel)
		}
		info, err := entry.Info()
		if err != nil {
			return ErrDestinationIdentity
		}
		if entry.IsDir() {
			expected, ok := expectedDirs[key]
			if !ok || expected != rel || seenDirs[key] {
				return fmt.Errorf("%w: %s", ErrUnexpectedDestination, rel)
			}
			if err := verifyDirectory(resolvedRoot, full, info); err != nil {
				return fmt.Errorf("%w: %s", err, rel)
			}
			seenDirs[key] = true
			verifiedDirs++
			if verifiedDirs > options.MaxDirectoryCount {
				return ErrVerificationLimit
			}
			return nil
		}
		if !info.Mode().IsRegular() {
			return fmt.Errorf("%w: %s", ErrUnexpectedDestination, rel)
		}
		expected, ok := expectedFiles[key]
		if !ok || expected.Intent.TargetRelativePath != rel || seenFiles[key] {
			return fmt.Errorf("%w: %s", ErrUnexpectedDestination, rel)
		}
		intent := expected.Intent
		if intent.SizeBytes > options.MaxFileBytes || intent.SizeBytes > options.MaxTotalBytes-verifiedBytes {
			return ErrVerificationLimit
		}
		digest, peMagic, err := inspectRegularFile(root, resolvedRoot, full, intent.SizeBytes)
		if err != nil || digest != intent.SHA256 {
			return fmt.Errorf("%w: %s", ErrDestinationIdentity, rel)
		}
		observedCategory, executableExtension, err := classifyTarget(rel, peMagic)
		if err != nil {
			return fmt.Errorf("%w: %s", err, rel)
		}
		if observedCategory != intent.Category {
			return fmt.Errorf("%w: %s", ErrRuntimeCategoryDrift, rel)
		}
		nativeReviewed := false
		if observedCategory == stagedcontent.CategoryNativePE {
			if intent.HandlingClass != payloadadmission.HandlingNativePEReviewed {
				return fmt.Errorf("%w: %s", ErrNativePEReviewNotInherited, rel)
			}
			nativeReviewed = true
			nativePECount++
		} else if intent.HandlingClass != payloadadmission.HandlingStaticData {
			return fmt.Errorf("%w: %s", ErrRuntimeCategoryDrift, rel)
		}
		fileAudits = append(fileAudits, FileAudit{
			TargetRelativePath:      rel,
			SizeBytes:               intent.SizeBytes,
			SHA256:                  intent.SHA256,
			SourceCategory:          intent.Category,
			SourceHandlingClass:     intent.HandlingClass,
			ObservedCategory:        observedCategory,
			PEMagicPresent:          peMagic,
			ExecutableExtension:     executableExtension,
			CategoryConcordant:      true,
			NativePEReviewInherited: nativeReviewed,
		})
		seenFiles[key] = true
		verifiedFiles++
		verifiedBytes += intent.SizeBytes
		if verifiedFiles > options.MaxFileCount {
			return ErrVerificationLimit
		}
		return nil
	})
	if err != nil {
		return Audit{}, err
	}
	if verifiedFiles != len(expectedFiles) || verifiedDirs != len(expectedDirs) || verifiedBytes != expectedBytes {
		return Audit{}, ErrDestinationIdentity
	}
	for key := range expectedFiles {
		if !seenFiles[key] {
			return Audit{}, ErrDestinationIdentity
		}
	}
	for key := range expectedDirs {
		if !seenDirs[key] {
			return Audit{}, ErrDestinationIdentity
		}
	}

	sort.Slice(fileAudits, func(i, j int) bool {
		li := strings.ToLower(fileAudits[i].TargetRelativePath)
		lj := strings.ToLower(fileAudits[j].TargetRelativePath)
		if li != lj {
			return li < lj
		}
		return fileAudits[i].TargetRelativePath < fileAudits[j].TargetRelativePath
	})
	sealDocSHA := sha256Upper(sealBytes)
	auditSHA := runtimeSurfaceAuditSHA256(transcriptDocSHA, sealDocSHA, transcript.TransactionTranscriptSHA256, seal.MaterializedDestinationSealSHA256, options.DestinationID, fileAudits, verifiedDirs, verifiedFiles, verifiedBytes)
	return Audit{
		SchemaVersion:                           SchemaVersion,
		Provider:                                transcript.Provider,
		GameDomain:                              transcript.GameDomain,
		ExecutionTranscriptDocumentSHA256:       transcriptDocSHA,
		MaterializedDestinationSealDocSHA256:    sealDocSHA,
		SourceTransactionTranscriptSHA256:       transcript.TransactionTranscriptSHA256,
		SourceMaterializedDestinationSealSHA256: seal.MaterializedDestinationSealSHA256,
		DestinationID:                           options.DestinationID,
		Files:                                   fileAudits,
		VerifiedDirectoryCount:                  verifiedDirs,
		VerifiedFileCount:                       verifiedFiles,
		VerifiedBytes:                           verifiedBytes,
		NativePEFileCount:                       nativePECount,
		AllTargetCategoriesConcordant:           true,
		ExecutableSurfaceReviewed:               true,
		ExactDestinationCoverageRechecked:       true,
		FileIdentityRechecked:                   true,
		TargetPathSemanticsChecked:              true,
		PEMagicChecked:                          true,
		ExecutableExtensionConsistencyChecked:   true,
		RuntimeSurfaceAuditSHA256:                auditSHA,
		ReadOnlyAudit:                           true,
		FilesystemReadsMade:                     true,
		FilesystemWritesMade:                    false,
		ProviderCallsMade:                       false,
		NetworkCallsMade:                        false,
		Installation:                            false,
		FormalProfileWrite:                      false,
		ModActivation:                           false,
		LOOTApply:                               false,
		LoadOrderApply:                          false,
		RuntimeSupervisorIntegration:            false,
		CloudAutomaticInvocation:                false,
		ProductionScopeIncluded:                 false,
		DevelopmentOnly:                         true,
	}, nil
}

func validateTranscript(source executiontranscript.Transcript, options Options) (map[string]expectedFile, map[string]string, int64, error) {
	if source.SchemaVersion != executiontranscript.SchemaVersion || source.Provider != "nexusmods" || !safeGameDomain(source.GameDomain) || source.DestinationID != options.DestinationID || !validDestinationID(source.DestinationID) {
		return nil, nil, 0, ErrUnsafeTranscript
	}
	if !validUpperHex64(source.TransactionTranscriptSHA256) || source.PlannedFileCount != len(source.FileIntents) || source.PlannedDirectoryCount != len(source.DirectoryIntents) || source.PlannedFileCount < 0 || source.PlannedDirectoryCount < 0 || source.PlannedBytes < 0 {
		return nil, nil, 0, ErrUnsafeTranscript
	}
	if source.PlannedFileCount > options.MaxFileCount || source.PlannedDirectoryCount > options.MaxDirectoryCount || source.PlannedBytes > options.MaxTotalBytes {
		return nil, nil, 0, ErrVerificationLimit
	}
	if !source.ParentBeforeChildDirectories || !source.ExactFileIntentCoverage || !source.ExclusiveCreationRequired || source.OverwriteAuthorized || !source.DestinationRootMustBeNew || !source.RollbackOnFailureRequired || !source.PlanningOnly || source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderApply || source.CloudAutomaticInvocation {
		return nil, nil, 0, ErrUnsafeTranscript
	}

	expectedDirs := make(map[string]string, len(source.DirectoryIntents))
	for _, intent := range source.DirectoryIntents {
		if intent.IntentType != executiontranscript.IntentCreateDirectoryExclusive || !windowsSafeRelative(intent.RelativePath) || intent.Depth != strings.Count(intent.RelativePath, "/")+1 {
			return nil, nil, 0, ErrUnsafeTranscript
		}
		key := strings.ToLower(intent.RelativePath)
		if _, exists := expectedDirs[key]; exists {
			return nil, nil, 0, ErrUnsafeTranscript
		}
		expectedDirs[key] = intent.RelativePath
	}

	expectedFiles := make(map[string]expectedFile, len(source.FileIntents))
	var total int64
	for _, intent := range source.FileIntents {
		if intent.IntentType != executiontranscript.IntentCreateFileExclusive || strings.TrimSpace(intent.CandidateID) == "" || intent.GameScopedID <= 0 || intent.FileID <= 0 || !validUpperHex64(intent.ArtifactKey) || intent.StagingRelativeRoot != intent.ArtifactKey || !safeSlashRelative(intent.RelativePath) || intent.SizeBytes < 0 || !validUpperHex64(intent.SHA256) || !windowsSafeRelative(intent.TargetRelativePath) || !admittedCategoryHandling(intent.Category, intent.HandlingClass) {
			return nil, nil, 0, ErrUnsafeTranscript
		}
		if intent.SizeBytes > options.MaxFileBytes || intent.SizeBytes > options.MaxTotalBytes-total {
			return nil, nil, 0, ErrVerificationLimit
		}
		key := strings.ToLower(intent.TargetRelativePath)
		if _, exists := expectedFiles[key]; exists {
			return nil, nil, 0, ErrUnsafeTranscript
		}
		for parent := path.Dir(intent.TargetRelativePath); parent != "."; parent = path.Dir(parent) {
			if expectedDirs[strings.ToLower(parent)] != parent {
				return nil, nil, 0, ErrUnsafeTranscript
			}
		}
		expectedFiles[key] = expectedFile{Intent: intent}
		total += intent.SizeBytes
	}
	if total != source.PlannedBytes {
		return nil, nil, 0, ErrUnsafeTranscript
	}
	return expectedFiles, expectedDirs, total, nil
}

func validateSeal(seal materializationverify.Seal, transcript executiontranscript.Transcript, transcriptDocSHA string) error {
	if seal.SchemaVersion != materializationverify.SchemaVersion || seal.Provider != transcript.Provider || seal.GameDomain != transcript.GameDomain || seal.DestinationID != transcript.DestinationID {
		return ErrSealBinding
	}
	if seal.ExecutionTranscriptDocumentSHA256 != transcriptDocSHA || seal.SourceTransactionTranscriptSHA256 != transcript.TransactionTranscriptSHA256 || !validUpperHex64(seal.MaterializedDestinationSealSHA256) || !validUpperHex64(seal.DestinationTreeSHA256) {
		return ErrSealBinding
	}
	if seal.VerifiedDirectoryCount != transcript.PlannedDirectoryCount || seal.VerifiedFileCount != transcript.PlannedFileCount || seal.VerifiedBytes != transcript.PlannedBytes {
		return ErrSealBinding
	}
	if !seal.TranscriptRevalidated || !seal.ReplayPreflightRevalidated || !seal.MaterializationReceiptRevalidated || !seal.ExactDestinationCoverageVerified || !seal.DestinationIdentitiesRechecked || !seal.DestinationPathResolutionValidated || !seal.SymlinksAndSpecialEntriesRejected || !seal.ReadOnlyVerification || !seal.FilesystemReadsMade || seal.FilesystemWritesMade || seal.ProviderCallsMade || seal.NetworkCallsMade || seal.Installation || seal.FormalProfileWrite || seal.ModActivation || seal.LOOTApply || seal.LoadOrderApply || seal.CloudAutomaticInvocation || seal.ProductionScopeIncluded || !seal.DevelopmentOnly {
		return ErrSealBinding
	}
	return nil
}

func admittedCategoryHandling(category, handling string) bool {
	switch category {
	case stagedcontent.CategoryNativePE:
		return handling == payloadadmission.HandlingNativePEReviewed
	case stagedcontent.CategoryGamePlugin,
		stagedcontent.CategoryPapyrusScript,
		stagedcontent.CategoryGameArchive,
		stagedcontent.CategoryGameAsset,
		stagedcontent.CategoryConfigMetadata,
		stagedcontent.CategoryDocumentation:
		return handling == payloadadmission.HandlingStaticData
	default:
		return false
	}
}

func classifyTarget(relative string, peMagic bool) (string, bool, error) {
	lower := strings.ToLower(relative)
	ext := strings.ToLower(path.Ext(lower))
	executableExtension := ext == ".dll" || ext == ".exe" || ext == ".scr" || ext == ".asi"
	if executableExtension && !peMagic {
		return "", true, ErrExecutableMagicMismatch
	}
	installerControl := lower == "fomod/moduleconfig.xml" || lower == "fomod/info.xml" || strings.HasSuffix(lower, "/fomod/moduleconfig.xml") || strings.HasSuffix(lower, "/fomod/info.xml")
	if peMagic {
		return stagedcontent.CategoryNativePE, executableExtension, nil
	}
	if installerControl {
		return stagedcontent.CategoryInstallerControl, executableExtension, nil
	}
	switch ext {
	case ".esp", ".esm", ".esl":
		return stagedcontent.CategoryGamePlugin, executableExtension, nil
	case ".pex":
		return stagedcontent.CategoryPapyrusScript, executableExtension, nil
	case ".bsa", ".ba2":
		return stagedcontent.CategoryGameArchive, executableExtension, nil
	case ".nif", ".dds", ".hkx", ".tri", ".wav", ".xwm", ".fuz", ".lip", ".swf":
		return stagedcontent.CategoryGameAsset, executableExtension, nil
	case ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".py":
		return stagedcontent.CategoryHostScript, executableExtension, nil
	case ".msi", ".jar", ".reg", ".lnk", ".url":
		return stagedcontent.CategoryHostPackage, executableExtension, nil
	case ".ini", ".json", ".toml", ".yaml", ".yml", ".xml", ".cfg":
		return stagedcontent.CategoryConfigMetadata, executableExtension, nil
	case ".txt", ".md", ".rtf", ".pdf":
		return stagedcontent.CategoryDocumentation, executableExtension, nil
	default:
		return stagedcontent.CategoryUnknown, executableExtension, nil
	}
}

func validateDestinationRoot(value, destinationID string) (string, string, error) {
	if !filepath.IsAbs(value) || hasDotPathSegment(value) || explicitWindowsNamespaceUnsafe(value) || filepath.Base(filepath.Clean(value)) != destinationID {
		return "", "", ErrUnsafeDestination
	}
	root, err := filepath.Abs(value)
	if err != nil {
		return "", "", ErrUnsafeDestination
	}
	root = filepath.Clean(root)
	info, err := os.Lstat(root)
	if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return "", "", ErrUnsafeDestination
	}
	if err := requireNoSymlinkAncestors(root); err != nil {
		return "", "", err
	}
	resolved, err := filepath.EvalSymlinks(root)
	if err != nil {
		return "", "", ErrUnsafeDestination
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(info, resolvedInfo) {
		return "", "", ErrUnsafeDestination
	}
	return root, filepath.Clean(resolved), nil
}

func requireNoSymlinkAncestors(value string) error {
	current := filepath.Clean(value)
	for {
		info, err := os.Lstat(current)
		if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
			return ErrUnsafeDestination
		}
		next := filepath.Dir(current)
		if next == current {
			return nil
		}
		current = next
	}
}

func verifyDirectory(resolvedRoot, full string, info os.FileInfo) error {
	if !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return ErrDestinationIdentity
	}
	resolved, err := filepath.EvalSymlinks(full)
	if err != nil || requireContained(resolvedRoot, resolved) != nil {
		return ErrDestinationIdentity
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(info, resolvedInfo) {
		return ErrDestinationIdentity
	}
	return nil
}

func inspectRegularFile(root, resolvedRoot, full string, expectedSize int64) (string, bool, error) {
	before, err := os.Lstat(full)
	if err != nil || !before.Mode().IsRegular() || before.Mode()&os.ModeSymlink != 0 || before.Size() != expectedSize {
		return "", false, ErrDestinationIdentity
	}
	if rel, err := filepath.Rel(root, full); err != nil || rel == "." || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return "", false, ErrUnsafeDestination
	}
	resolved, err := filepath.EvalSymlinks(full)
	if err != nil || requireContained(resolvedRoot, resolved) != nil {
		return "", false, ErrUnsafeDestination
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(before, resolvedInfo) {
		return "", false, ErrUnsafeDestination
	}
	file, err := os.Open(full)
	if err != nil {
		return "", false, ErrDestinationIdentity
	}
	defer file.Close()
	opened, err := file.Stat()
	if err != nil || !opened.Mode().IsRegular() || !os.SameFile(before, opened) || opened.Size() != expectedSize {
		return "", false, ErrDestinationIdentity
	}
	hash := sha256.New()
	prefix := make([]byte, 2)
	n, readErr := io.ReadFull(file, prefix)
	if readErr != nil && !errors.Is(readErr, io.EOF) && !errors.Is(readErr, io.ErrUnexpectedEOF) {
		return "", false, ErrDestinationIdentity
	}
	if n > 0 {
		_, _ = hash.Write(prefix[:n])
	}
	if _, err := io.Copy(hash, file); err != nil {
		return "", false, ErrDestinationIdentity
	}
	after, err := os.Lstat(full)
	if err != nil || !after.Mode().IsRegular() || after.Mode()&os.ModeSymlink != 0 || after.Size() != expectedSize || !os.SameFile(before, after) {
		return "", false, ErrDestinationIdentity
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil))), n == 2 && prefix[0] == 'M' && prefix[1] == 'Z', nil
}

func requireContained(root, value string) error {
	rel, err := filepath.Rel(root, value)
	if err != nil || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return ErrUnsafeDestination
	}
	return nil
}

func windowsSafeRelative(value string) bool {
	if !safeSlashRelative(value) || !utf8.ValidString(value) || len(value) > 4096 {
		return false
	}
	for _, segment := range strings.Split(value, "/") {
		if segment == "" || strings.TrimRight(segment, ". ") != segment || windowsReservedSegment(segment) {
			return false
		}
		for _, r := range segment {
			if r < 0x20 || strings.ContainsRune(`<>:"\|?*`, r) {
				return false
			}
		}
	}
	return true
}

func windowsReservedSegment(segment string) bool {
	base := strings.ToUpper(segment)
	if dot := strings.IndexByte(base, '.'); dot >= 0 {
		base = base[:dot]
	}
	switch base {
	case "CON", "PRN", "AUX", "NUL":
		return true
	}
	if len(base) == 4 && (strings.HasPrefix(base, "COM") || strings.HasPrefix(base, "LPT")) && base[3] >= '1' && base[3] <= '9' {
		return true
	}
	return false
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

func safeGameDomain(value string) bool {
	if value == "" {
		return false
	}
	for _, r := range value {
		if !((r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') || r == '-') {
			return false
		}
	}
	return true
}

func validDestinationID(value string) bool {
	const prefix = "modops-materialization-"
	if !strings.HasPrefix(value, prefix) || len(value) != len(prefix)+16 {
		return false
	}
	for _, r := range value[len(prefix):] {
		if !((r >= '0' && r <= '9') || (r >= 'A' && r <= 'F')) {
			return false
		}
	}
	return true
}

func explicitWindowsNamespaceUnsafe(value string) bool {
	normalized := strings.ReplaceAll(value, "/", `\`)
	lower := strings.ToLower(normalized)
	return strings.HasPrefix(normalized, `\\`) || strings.HasPrefix(lower, `\??\`) || strings.HasPrefix(lower, `\device\`)
}

func hasDotPathSegment(value string) bool {
	normalized := strings.ReplaceAll(value, "/", `\`)
	for _, segment := range strings.Split(normalized, `\`) {
		if segment == "." || segment == ".." {
			return true
		}
	}
	return false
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

func runtimeSurfaceAuditSHA256(transcriptDocSHA, sealDocSHA, transcriptSHA, sealSHA, destinationID string, files []FileAudit, dirs, count int, bytes int64) string {
	hash := sha256.New()
	writeHashField(hash, transcriptDocSHA)
	writeHashField(hash, sealDocSHA)
	writeHashField(hash, transcriptSHA)
	writeHashField(hash, sealSHA)
	writeHashField(hash, destinationID)
	writeHashField(hash, strconv.Itoa(dirs))
	writeHashField(hash, strconv.Itoa(count))
	writeHashField(hash, strconv.FormatInt(bytes, 10))
	for _, file := range files {
		writeHashField(hash, strings.ToLower(file.TargetRelativePath))
		writeHashField(hash, file.TargetRelativePath)
		writeHashField(hash, strconv.FormatInt(file.SizeBytes, 10))
		writeHashField(hash, file.SHA256)
		writeHashField(hash, file.SourceCategory)
		writeHashField(hash, file.SourceHandlingClass)
		writeHashField(hash, file.ObservedCategory)
		writeHashField(hash, strconv.FormatBool(file.PEMagicPresent))
		writeHashField(hash, strconv.FormatBool(file.ExecutableExtension))
		writeHashField(hash, strconv.FormatBool(file.NativePEReviewInherited))
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func writeHashField(writer io.Writer, value string) {
	_, _ = io.WriteString(writer, strconv.Itoa(len(value)))
	_, _ = io.WriteString(writer, ":")
	_, _ = io.WriteString(writer, value)
	_, _ = io.WriteString(writer, "\n")
}

func sha256Upper(data []byte) string {
	digest := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(digest[:]))
}

func decodeStrict(data []byte, out any) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(out); err != nil {
		return ErrInvalidInput
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		return ErrInvalidInput
	}
	return nil
}
