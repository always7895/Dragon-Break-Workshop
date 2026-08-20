package materializationverify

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
	"strconv"
	"strings"
	"unicode/utf8"

	"skyrimmodops/supervisor/internal/executiontranscript"
	"skyrimmodops/supervisor/internal/materializeexec"
	"skyrimmodops/supervisor/internal/staticlayout"
	"skyrimmodops/supervisor/internal/transactionpreflight"
)

const SchemaVersion = "modops.event120-materialized-destination-seal.v1"

var (
	ErrInvalidInput               = errors.New("invalid Event120 materialized destination input")
	ErrTranscriptBinding          = errors.New("Event117 transaction transcript binding mismatch")
	ErrReplayPreflightBinding     = errors.New("Event118 replay preflight binding mismatch")
	ErrReceiptBinding             = errors.New("Event119 materialization receipt binding mismatch")
	ErrDestinationUnsafe          = errors.New("unsafe Event120 materialized destination")
	ErrUnexpectedDestinationEntry = errors.New("unexpected Event120 destination entry")
	ErrDestinationIdentity        = errors.New("Event120 destination identity drift")
	ErrVerificationLimit          = errors.New("Event120 destination verification limit exceeded")
)

type Options struct {
	DestinationRoot   string
	DestinationID     string
	MaxFileCount      int
	MaxDirectoryCount int
	MaxFileBytes      int64
	MaxTotalBytes     int64
}

type Seal struct {
	SchemaVersion                        string `json:"schema_version"`
	Provider                             string `json:"provider"`
	GameDomain                           string `json:"game_domain"`
	ExecutionTranscriptDocumentSHA256    string `json:"execution_transcript_document_sha256"`
	ReplayPreflightDocumentSHA256        string `json:"replay_preflight_document_sha256"`
	MaterializationReceiptDocumentSHA256 string `json:"materialization_receipt_document_sha256"`
	SourceTransactionTranscriptSHA256    string `json:"source_transaction_transcript_sha256"`
	SourceReplayPreflightSHA256          string `json:"source_transaction_replay_preflight_sha256"`
	SourceMaterializationReceiptSHA256   string `json:"source_materialization_receipt_sha256"`
	DestinationID                        string `json:"destination_id"`
	VerifiedDirectoryCount               int    `json:"verified_directory_count"`
	VerifiedFileCount                    int    `json:"verified_file_count"`
	VerifiedBytes                        int64  `json:"verified_bytes"`
	DestinationTreeSHA256                string `json:"destination_tree_sha256"`
	MaterializedDestinationSealSHA256    string `json:"materialized_destination_seal_sha256"`
	TranscriptRevalidated                bool   `json:"transcript_revalidated"`
	ReplayPreflightRevalidated           bool   `json:"replay_preflight_revalidated"`
	MaterializationReceiptRevalidated    bool   `json:"materialization_receipt_revalidated"`
	ExactDestinationCoverageVerified     bool   `json:"exact_destination_coverage_verified"`
	DestinationIdentitiesRechecked       bool   `json:"destination_identities_rechecked"`
	DestinationPathResolutionValidated   bool   `json:"destination_path_resolution_validated"`
	SymlinksAndSpecialEntriesRejected    bool   `json:"symlinks_and_special_entries_rejected"`
	ReadOnlyVerification                 bool   `json:"read_only_verification"`
	FilesystemReadsMade                  bool   `json:"filesystem_reads_made"`
	FilesystemWritesMade                 bool   `json:"filesystem_writes_made"`
	ProviderCallsMade                    bool   `json:"provider_calls_made"`
	NetworkCallsMade                     bool   `json:"network_calls_made"`
	Installation                         bool   `json:"installation_authorized"`
	FormalProfileWrite                   bool   `json:"formal_profile_write_authorized"`
	ModActivation                        bool   `json:"mod_activation_authorized"`
	LOOTApply                            bool   `json:"loot_apply_authorized"`
	LoadOrderApply                       bool   `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation             bool   `json:"cloud_automatic_invocation"`
	ProductionScopeIncluded              bool   `json:"production_scope_included"`
	DevelopmentOnly                      bool   `json:"development_only"`
}

type expectedFile struct {
	RelativePath string
	SizeBytes    int64
	SHA256       string
}

func Verify(transcriptBytes, replayPreflightBytes, materializationReceiptBytes []byte, options Options) (Seal, error) {
	if len(bytes.TrimSpace(transcriptBytes)) == 0 || len(bytes.TrimSpace(replayPreflightBytes)) == 0 || len(bytes.TrimSpace(materializationReceiptBytes)) == 0 || strings.TrimSpace(options.DestinationRoot) == "" {
		return Seal{}, ErrInvalidInput
	}
	if options.MaxFileCount <= 0 || options.MaxDirectoryCount <= 0 || options.MaxFileBytes <= 0 || options.MaxTotalBytes <= 0 {
		return Seal{}, ErrVerificationLimit
	}
	if !validDestinationID(options.DestinationID) {
		return Seal{}, ErrDestinationUnsafe
	}

	var transcript executiontranscript.Transcript
	if err := decodeStrict(transcriptBytes, &transcript); err != nil {
		return Seal{}, err
	}
	if err := validateTranscript(transcript, options); err != nil {
		return Seal{}, err
	}
	transcriptDocumentSHA := sha256Upper(transcriptBytes)

	var replay transactionpreflight.Result
	if err := decodeStrict(replayPreflightBytes, &replay); err != nil {
		return Seal{}, err
	}
	if err := validateReplayPreflight(replay, transcript, transcriptDocumentSHA); err != nil {
		return Seal{}, err
	}
	replayDocumentSHA := sha256Upper(replayPreflightBytes)

	var receipt materializeexec.Receipt
	if err := decodeStrict(materializationReceiptBytes, &receipt); err != nil {
		return Seal{}, err
	}
	if err := validateReceipt(receipt, transcript, replay, transcriptDocumentSHA, replayDocumentSHA); err != nil {
		return Seal{}, err
	}

	root, resolvedRoot, err := validateDestinationRoot(options.DestinationRoot, options.DestinationID)
	if err != nil {
		return Seal{}, err
	}
	expectedFiles, expectedDirs, expectedBytes, err := buildExpected(transcript, options)
	if err != nil {
		return Seal{}, err
	}

	seenFiles := make(map[string]bool, len(expectedFiles))
	seenDirs := make(map[string]bool, len(expectedDirs))
	var verifiedBytes int64
	verifiedFiles := 0
	verifiedDirs := 0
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
				return fmt.Errorf("%w: %s", ErrUnexpectedDestinationEntry, rel)
			}
			if info.Mode()&os.ModeSymlink != 0 {
				return fmt.Errorf("%w: %s", ErrDestinationIdentity, rel)
			}
			resolved, err := filepath.EvalSymlinks(full)
			if err != nil || requireContained(resolvedRoot, resolved) != nil {
				return fmt.Errorf("%w: %s", ErrDestinationIdentity, rel)
			}
			resolvedInfo, err := os.Lstat(resolved)
			if err != nil || !os.SameFile(info, resolvedInfo) {
				return fmt.Errorf("%w: %s", ErrDestinationIdentity, rel)
			}
			seenDirs[key] = true
			verifiedDirs++
			if verifiedDirs > options.MaxDirectoryCount {
				return ErrVerificationLimit
			}
			return nil
		}
		if !info.Mode().IsRegular() {
			return fmt.Errorf("%w: %s", ErrUnexpectedDestinationEntry, rel)
		}
		expected, ok := expectedFiles[key]
		if !ok || expected.RelativePath != rel || seenFiles[key] {
			return fmt.Errorf("%w: %s", ErrUnexpectedDestinationEntry, rel)
		}
		if expected.SizeBytes < 0 || expected.SizeBytes > options.MaxFileBytes || expected.SizeBytes > options.MaxTotalBytes-verifiedBytes {
			return ErrVerificationLimit
		}
		if err := verifyRegularFile(root, resolvedRoot, full, expected.SizeBytes, expected.SHA256); err != nil {
			return fmt.Errorf("%w: %s", err, rel)
		}
		seenFiles[key] = true
		verifiedFiles++
		verifiedBytes += expected.SizeBytes
		if verifiedFiles > options.MaxFileCount {
			return ErrVerificationLimit
		}
		return nil
	})
	if err != nil {
		return Seal{}, err
	}
	if verifiedFiles != len(expectedFiles) || verifiedDirs != len(expectedDirs) || verifiedBytes != expectedBytes {
		return Seal{}, ErrDestinationIdentity
	}
	for key := range expectedFiles {
		if !seenFiles[key] {
			return Seal{}, ErrDestinationIdentity
		}
	}
	for key := range expectedDirs {
		if !seenDirs[key] {
			return Seal{}, ErrDestinationIdentity
		}
	}

	treeSHA := destinationTreeSHA256(transcript.FileIntents)
	if treeSHA != receipt.DestinationTreeSHA256 {
		return Seal{}, ErrReceiptBinding
	}
	receiptDocumentSHA := sha256Upper(materializationReceiptBytes)
	sealSHA := materializedDestinationSealSHA256(transcriptDocumentSHA, replayDocumentSHA, receiptDocumentSHA, transcript.TransactionTranscriptSHA256, replay.TransactionReplayPreflightSHA256, receipt.MaterializationReceiptSHA256, options.DestinationID, verifiedDirs, verifiedFiles, verifiedBytes, treeSHA)
	return Seal{
		SchemaVersion:                        SchemaVersion,
		Provider:                             transcript.Provider,
		GameDomain:                           transcript.GameDomain,
		ExecutionTranscriptDocumentSHA256:    transcriptDocumentSHA,
		ReplayPreflightDocumentSHA256:        replayDocumentSHA,
		MaterializationReceiptDocumentSHA256: receiptDocumentSHA,
		SourceTransactionTranscriptSHA256:    transcript.TransactionTranscriptSHA256,
		SourceReplayPreflightSHA256:          replay.TransactionReplayPreflightSHA256,
		SourceMaterializationReceiptSHA256:   receipt.MaterializationReceiptSHA256,
		DestinationID:                        options.DestinationID,
		VerifiedDirectoryCount:               verifiedDirs,
		VerifiedFileCount:                    verifiedFiles,
		VerifiedBytes:                        verifiedBytes,
		DestinationTreeSHA256:                treeSHA,
		MaterializedDestinationSealSHA256:    sealSHA,
		TranscriptRevalidated:                true,
		ReplayPreflightRevalidated:           true,
		MaterializationReceiptRevalidated:    true,
		ExactDestinationCoverageVerified:     true,
		DestinationIdentitiesRechecked:       true,
		DestinationPathResolutionValidated:   true,
		SymlinksAndSpecialEntriesRejected:    true,
		ReadOnlyVerification:                 true,
		FilesystemReadsMade:                  true,
		FilesystemWritesMade:                 false,
		ProviderCallsMade:                    false,
		NetworkCallsMade:                     false,
		Installation:                         false,
		FormalProfileWrite:                   false,
		ModActivation:                        false,
		LOOTApply:                            false,
		LoadOrderApply:                       false,
		CloudAutomaticInvocation:             false,
		ProductionScopeIncluded:              false,
		DevelopmentOnly:                      true,
	}, nil
}

func validateTranscript(source executiontranscript.Transcript, options Options) error {
	if source.SchemaVersion != executiontranscript.SchemaVersion || source.Provider != "nexusmods" || !safeGameDomain(source.GameDomain) || source.DestinationID != options.DestinationID || !validDestinationID(source.DestinationID) {
		return ErrTranscriptBinding
	}
	if !validUpperHex64(source.MaterializationPlanDocumentSHA256) || !validUpperHex64(source.ExecutionPreflightDocumentSHA256) || !validUpperHex64(source.SourceMaterializationPlanSHA256) || !validUpperHex64(source.SourceExecutionPreflightSHA256) || !validUpperHex64(source.TransactionTranscriptSHA256) {
		return ErrTranscriptBinding
	}
	if source.PlannedDirectoryCount != len(source.DirectoryIntents) || source.PlannedFileCount != len(source.FileIntents) || source.PlannedDirectoryCount < 0 || source.PlannedFileCount < 0 || source.PlannedBytes < 0 || len(source.DirectoryIntents) > options.MaxDirectoryCount || len(source.FileIntents) > options.MaxFileCount || source.PlannedBytes > options.MaxTotalBytes {
		return ErrVerificationLimit
	}
	if !source.ParentBeforeChildDirectories || !source.ExactFileIntentCoverage || !source.ExclusiveCreationRequired || source.OverwriteAuthorized || !source.DestinationRootMustBeNew || !source.RollbackOnFailureRequired || !source.PlanningOnly || source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderApply || source.CloudAutomaticInvocation {
		return ErrTranscriptBinding
	}

	dirs := make(map[string]bool, len(source.DirectoryIntents))
	lastDepth := 0
	lastDirOrder := ""
	for i, intent := range source.DirectoryIntents {
		if intent.IntentType != executiontranscript.IntentCreateDirectoryExclusive || !windowsSafeRelative(intent.RelativePath) || intent.Depth != strings.Count(intent.RelativePath, "/")+1 {
			return ErrTranscriptBinding
		}
		key := strings.ToLower(intent.RelativePath)
		if dirs[key] {
			return ErrTranscriptBinding
		}
		if i > 0 && (intent.Depth < lastDepth || (intent.Depth == lastDepth && key <= lastDirOrder)) {
			return ErrTranscriptBinding
		}
		for parent := path.Dir(intent.RelativePath); parent != "."; parent = path.Dir(parent) {
			if !dirs[strings.ToLower(parent)] {
				return ErrTranscriptBinding
			}
		}
		dirs[key] = true
		lastDepth = intent.Depth
		lastDirOrder = key
	}

	targets := make(map[string]bool, len(source.FileIntents))
	requiredDirs := make(map[string]bool)
	sources := make(map[string]bool, len(source.FileIntents))
	var total int64
	lastFileOrder := ""
	for _, intent := range source.FileIntents {
		if intent.IntentType != executiontranscript.IntentCreateFileExclusive || strings.TrimSpace(intent.CandidateID) == "" || intent.GameScopedID <= 0 || intent.FileID <= 0 || !validUpperHex64(intent.ArtifactKey) || intent.StagingRelativeRoot != intent.ArtifactKey || !safeSlashRelative(intent.RelativePath) || intent.SizeBytes < 0 || !validUpperHex64(intent.SHA256) || strings.TrimSpace(intent.Category) == "" || strings.TrimSpace(intent.HandlingClass) == "" || !windowsSafeRelative(intent.TargetRelativePath) || strings.TrimSpace(intent.ResolutionDecision) == "" {
			return ErrTranscriptBinding
		}
		if intent.SizeBytes > options.MaxFileBytes {
			return ErrVerificationLimit
		}
		switch intent.SourceOverlapClass {
		case staticlayout.OverlapNone:
			if intent.ResolutionDecision != "direct" {
				return ErrTranscriptBinding
			}
		case staticlayout.OverlapIdentical:
			if intent.ResolutionDecision != "dedupe_identical" {
				return ErrTranscriptBinding
			}
		case staticlayout.OverlapConflict:
			if intent.ResolutionDecision != "select_member" {
				return ErrTranscriptBinding
			}
		default:
			return ErrTranscriptBinding
		}
		sourceKey := intent.CandidateID + "\x00" + intent.ArtifactKey + "\x00" + intent.RelativePath
		if sources[sourceKey] {
			return ErrTranscriptBinding
		}
		sources[sourceKey] = true
		key := strings.ToLower(intent.TargetRelativePath)
		if targets[key] || dirs[key] {
			return ErrTranscriptBinding
		}
		for parent := path.Dir(intent.TargetRelativePath); parent != "."; parent = path.Dir(parent) {
			parentKey := strings.ToLower(parent)
			requiredDirs[parentKey] = true
			if !dirs[parentKey] {
				return ErrTranscriptBinding
			}
		}
		orderKey := key + "\x00" + intent.TargetRelativePath + "\x00" + intent.CandidateID + "\x00" + intent.RelativePath
		if lastFileOrder != "" && orderKey <= lastFileOrder {
			return ErrTranscriptBinding
		}
		lastFileOrder = orderKey
		targets[key] = true
		if intent.SizeBytes > options.MaxTotalBytes-total {
			return ErrVerificationLimit
		}
		total += intent.SizeBytes
	}
	if total != source.PlannedBytes || len(requiredDirs) != len(dirs) {
		return ErrTranscriptBinding
	}
	for key := range dirs {
		if !requiredDirs[key] {
			return ErrTranscriptBinding
		}
	}
	if transactionTranscriptSHA256(source) != source.TransactionTranscriptSHA256 {
		return ErrTranscriptBinding
	}
	return nil
}

func validateReplayPreflight(source transactionpreflight.Result, transcript executiontranscript.Transcript, transcriptDocumentSHA string) error {
	if source.SchemaVersion != transactionpreflight.SchemaVersion || source.Provider != transcript.Provider || source.GameDomain != transcript.GameDomain || source.ExecutionTranscriptDocumentSHA256 != transcriptDocumentSHA || source.SourceTransactionTranscriptSHA256 != transcript.TransactionTranscriptSHA256 || source.DestinationID != transcript.DestinationID {
		return ErrReplayPreflightBinding
	}
	if source.VerifiedDirectoryCount != len(transcript.DirectoryIntents) || source.VerifiedFileCount != len(transcript.FileIntents) || source.VerifiedBytes != transcript.PlannedBytes || !source.TranscriptRevalidated || !source.ExclusiveCreationRevalidated || !source.SourceIdentitiesRechecked || !source.SourcePathResolutionValidated || !source.DestinationReadmitted || !source.DestinationRootAbsent || !source.RollbackOnFailureRequired || !source.ReadOnlyPreflight || !source.SourceFilesystemReadsMade || !source.DestinationFilesystemReadsMade || source.FilesystemWritesMade || source.DestinationCreation || source.Materialization || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderApply || source.CloudAutomaticInvocation {
		return ErrReplayPreflightBinding
	}
	if !validUpperHex64(source.TransactionReplayPreflightSHA256) || replayPreflightSHA256(transcriptDocumentSHA, transcript, source.VerifiedFileCount, source.VerifiedBytes) != source.TransactionReplayPreflightSHA256 {
		return ErrReplayPreflightBinding
	}
	return nil
}

func validateReceipt(source materializeexec.Receipt, transcript executiontranscript.Transcript, replay transactionpreflight.Result, transcriptDocumentSHA, replayDocumentSHA string) error {
	if source.SchemaVersion != materializeexec.SchemaVersion || source.Provider != transcript.Provider || source.GameDomain != transcript.GameDomain || source.ExecutionTranscriptDocumentSHA256 != transcriptDocumentSHA || source.ReplayPreflightDocumentSHA256 != replayDocumentSHA || source.SourceTransactionTranscriptSHA256 != transcript.TransactionTranscriptSHA256 || source.SourceReplayPreflightSHA256 != replay.TransactionReplayPreflightSHA256 || source.DestinationID != transcript.DestinationID {
		return ErrReceiptBinding
	}
	if source.MaterializedDirectoryCount != len(transcript.DirectoryIntents) || source.MaterializedFileCount != len(transcript.FileIntents) || source.MaterializedBytes != transcript.PlannedBytes || !validUpperHex64(source.DestinationTreeSHA256) || !validUpperHex64(source.MaterializationReceiptSHA256) {
		return ErrReceiptBinding
	}
	if !source.ReplayPreflightRevalidated || !source.ExclusiveCreationEnforced || source.OverwriteAuthorized || !source.RollbackOnFailureEnforced || !source.SourceIdentitiesRechecked || !source.DestinationIdentitiesRechecked || !source.DestinationCreated || !source.MaterializationPerformed || !source.FilesystemReadsMade || !source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderApply || source.CloudAutomaticInvocation || source.ProductionScopeIncluded || !source.DevelopmentOnly {
		return ErrReceiptBinding
	}
	treeSHA := destinationTreeSHA256(transcript.FileIntents)
	if source.DestinationTreeSHA256 != treeSHA {
		return ErrReceiptBinding
	}
	expectedReceiptSHA := materializationReceiptSHA256(source.ExecutionTranscriptDocumentSHA256, source.ReplayPreflightDocumentSHA256, source.SourceReplayPreflightSHA256, source.DestinationID, source.MaterializedDirectoryCount, source.MaterializedFileCount, source.MaterializedBytes, source.DestinationTreeSHA256)
	if source.MaterializationReceiptSHA256 != expectedReceiptSHA {
		return ErrReceiptBinding
	}
	return nil
}

func buildExpected(transcript executiontranscript.Transcript, options Options) (map[string]expectedFile, map[string]string, int64, error) {
	files := make(map[string]expectedFile, len(transcript.FileIntents))
	dirs := make(map[string]string, len(transcript.DirectoryIntents))
	for _, intent := range transcript.DirectoryIntents {
		key := strings.ToLower(intent.RelativePath)
		if _, exists := dirs[key]; exists {
			return nil, nil, 0, ErrTranscriptBinding
		}
		dirs[key] = intent.RelativePath
	}
	var total int64
	for _, intent := range transcript.FileIntents {
		key := strings.ToLower(intent.TargetRelativePath)
		if _, exists := files[key]; exists {
			return nil, nil, 0, ErrTranscriptBinding
		}
		if intent.SizeBytes > options.MaxFileBytes || intent.SizeBytes > options.MaxTotalBytes-total {
			return nil, nil, 0, ErrVerificationLimit
		}
		files[key] = expectedFile{RelativePath: intent.TargetRelativePath, SizeBytes: intent.SizeBytes, SHA256: intent.SHA256}
		total += intent.SizeBytes
	}
	if len(files) > options.MaxFileCount || len(dirs) > options.MaxDirectoryCount || total != transcript.PlannedBytes {
		return nil, nil, 0, ErrVerificationLimit
	}
	return files, dirs, total, nil
}

func validateDestinationRoot(value, destinationID string) (string, string, error) {
	if !filepath.IsAbs(value) || hasDotPathSegment(value) || explicitWindowsNamespaceUnsafe(value) {
		return "", "", ErrDestinationUnsafe
	}
	root, err := filepath.Abs(value)
	if err != nil {
		return "", "", ErrDestinationUnsafe
	}
	root = filepath.Clean(root)
	if filepath.Base(root) != destinationID || root == filepath.Dir(root) {
		return "", "", ErrDestinationUnsafe
	}
	info, err := os.Lstat(root)
	if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return "", "", ErrDestinationUnsafe
	}
	resolved, err := filepath.EvalSymlinks(root)
	if err != nil {
		return "", "", ErrDestinationUnsafe
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(info, resolvedInfo) {
		return "", "", ErrDestinationUnsafe
	}
	parent := filepath.Dir(root)
	parentInfo, err := os.Lstat(parent)
	if err != nil || !parentInfo.IsDir() || parentInfo.Mode()&os.ModeSymlink != 0 {
		return "", "", ErrDestinationUnsafe
	}
	resolvedParent, err := filepath.EvalSymlinks(parent)
	if err != nil {
		return "", "", ErrDestinationUnsafe
	}
	resolvedParentInfo, err := os.Lstat(resolvedParent)
	if err != nil || !os.SameFile(parentInfo, resolvedParentInfo) {
		return "", "", ErrDestinationUnsafe
	}
	return root, resolved, nil
}

func verifyRegularFile(root, resolvedRoot, full string, expectedSize int64, expectedSHA256 string) error {
	if err := requireContained(root, full); err != nil {
		return ErrDestinationIdentity
	}
	before, err := os.Lstat(full)
	if err != nil || !before.Mode().IsRegular() || before.Mode()&os.ModeSymlink != 0 || before.Size() != expectedSize {
		return ErrDestinationIdentity
	}
	resolved, err := filepath.EvalSymlinks(full)
	if err != nil || requireContained(resolvedRoot, resolved) != nil {
		return ErrDestinationIdentity
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(before, resolvedInfo) {
		return ErrDestinationIdentity
	}
	file, err := os.Open(full)
	if err != nil {
		return ErrDestinationIdentity
	}
	defer file.Close()
	opened, err := file.Stat()
	if err != nil || !opened.Mode().IsRegular() || opened.Size() != expectedSize || !os.SameFile(before, opened) {
		return ErrDestinationIdentity
	}
	hash := sha256.New()
	if _, err := io.Copy(hash, file); err != nil {
		return ErrDestinationIdentity
	}
	after, err := file.Stat()
	if err != nil || after.Size() != expectedSize || !os.SameFile(opened, after) {
		return ErrDestinationIdentity
	}
	afterPath, err := os.Lstat(full)
	if err != nil || afterPath.Mode()&os.ModeSymlink != 0 || !afterPath.Mode().IsRegular() || afterPath.Size() != expectedSize || !os.SameFile(before, afterPath) {
		return ErrDestinationIdentity
	}
	actual := strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
	if actual != expectedSHA256 {
		return ErrDestinationIdentity
	}
	return nil
}

func requireContained(root, full string) error {
	rel, err := filepath.Rel(root, full)
	if err != nil || rel == "." || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return ErrDestinationUnsafe
	}
	return nil
}

func transactionTranscriptSHA256(source executiontranscript.Transcript) string {
	hash := sha256.New()
	writeHashField(hash, source.MaterializationPlanDocumentSHA256)
	writeHashField(hash, source.ExecutionPreflightDocumentSHA256)
	writeHashField(hash, source.SourceMaterializationPlanSHA256)
	writeHashField(hash, source.SourceExecutionPreflightSHA256)
	writeHashField(hash, source.DestinationID)
	for _, directory := range source.DirectoryIntents {
		writeHashField(hash, directory.IntentType)
		writeHashField(hash, strings.ToLower(directory.RelativePath))
		writeHashField(hash, strconv.Itoa(directory.Depth))
	}
	for _, file := range source.FileIntents {
		writeHashField(hash, file.IntentType)
		writeHashField(hash, strings.ToLower(file.TargetRelativePath))
		writeHashField(hash, file.CandidateID)
		writeHashField(hash, file.ArtifactKey)
		writeHashField(hash, file.RelativePath)
		writeHashField(hash, strconv.FormatInt(file.SizeBytes, 10))
		writeHashField(hash, file.SHA256)
		writeHashField(hash, file.ResolutionDecision)
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func replayPreflightSHA256(documentSHA string, transcript executiontranscript.Transcript, verifiedCount int, verifiedBytes int64) string {
	hash := sha256.New()
	writeHashField(hash, documentSHA)
	writeHashField(hash, transcript.TransactionTranscriptSHA256)
	writeHashField(hash, transcript.DestinationID)
	writeHashField(hash, strconv.Itoa(len(transcript.DirectoryIntents)))
	writeHashField(hash, strconv.Itoa(verifiedCount))
	writeHashField(hash, strconv.FormatInt(verifiedBytes, 10))
	writeHashField(hash, "exclusive_creation_revalidated=true")
	writeHashField(hash, "source_identities_rechecked=true")
	writeHashField(hash, "destination_root_absent=true")
	writeHashField(hash, "rollback_on_failure_required=true")
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func destinationTreeSHA256(intents []executiontranscript.FileIntent) string {
	hash := sha256.New()
	for _, intent := range intents {
		writeHashField(hash, strings.ToLower(intent.TargetRelativePath))
		writeHashField(hash, intent.TargetRelativePath)
		writeHashField(hash, intent.SHA256)
		writeHashField(hash, strconv.FormatInt(intent.SizeBytes, 10))
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func materializationReceiptSHA256(transcriptDocumentSHA, preflightDocumentSHA, replayPreflightSHA, destinationID string, directoryCount, fileCount int, totalBytes int64, treeSHA string) string {
	hash := sha256.New()
	writeHashField(hash, transcriptDocumentSHA)
	writeHashField(hash, preflightDocumentSHA)
	writeHashField(hash, replayPreflightSHA)
	writeHashField(hash, destinationID)
	writeHashField(hash, strconv.Itoa(directoryCount))
	writeHashField(hash, strconv.Itoa(fileCount))
	writeHashField(hash, strconv.FormatInt(totalBytes, 10))
	writeHashField(hash, treeSHA)
	writeHashField(hash, "exclusive_creation_enforced=true")
	writeHashField(hash, "overwrite_authorized=false")
	writeHashField(hash, "rollback_on_failure_enforced=true")
	writeHashField(hash, "installation_authorized=false")
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func materializedDestinationSealSHA256(transcriptDocumentSHA, replayDocumentSHA, receiptDocumentSHA, transactionSHA, replaySHA, receiptSHA, destinationID string, directoryCount, fileCount int, totalBytes int64, treeSHA string) string {
	hash := sha256.New()
	writeHashField(hash, transcriptDocumentSHA)
	writeHashField(hash, replayDocumentSHA)
	writeHashField(hash, receiptDocumentSHA)
	writeHashField(hash, transactionSHA)
	writeHashField(hash, replaySHA)
	writeHashField(hash, receiptSHA)
	writeHashField(hash, destinationID)
	writeHashField(hash, strconv.Itoa(directoryCount))
	writeHashField(hash, strconv.Itoa(fileCount))
	writeHashField(hash, strconv.FormatInt(totalBytes, 10))
	writeHashField(hash, treeSHA)
	writeHashField(hash, "exact_destination_coverage_verified=true")
	writeHashField(hash, "filesystem_writes_made=false")
	writeHashField(hash, "installation_authorized=false")
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func decodeStrict(data []byte, target any) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		return ErrInvalidInput
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		return ErrInvalidInput
	}
	return nil
}

func sha256Upper(data []byte) string {
	digest := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(digest[:]))
}

func writeHashField(writer io.Writer, value string) {
	_, _ = io.WriteString(writer, strconv.Itoa(len(value)))
	_, _ = io.WriteString(writer, ":")
	_, _ = io.WriteString(writer, value)
	_, _ = io.WriteString(writer, "\n")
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

func windowsSafeRelative(value string) bool {
	if !safeSlashRelative(value) || len(value) > 4096 || !utf8.ValidString(value) {
		return false
	}
	for _, segment := range strings.Split(value, "/") {
		if strings.HasSuffix(segment, ".") || strings.HasSuffix(segment, " ") || isWindowsReservedSegment(segment) {
			return false
		}
		for _, r := range segment {
			if r < 0x20 || strings.ContainsRune(`<>:"/\\|?*`, r) {
				return false
			}
		}
	}
	return true
}

func isWindowsReservedSegment(segment string) bool {
	base := segment
	if dot := strings.IndexByte(base, '.'); dot >= 0 {
		base = base[:dot]
	}
	base = strings.ToUpper(strings.TrimRight(base, " ."))
	switch base {
	case "CON", "PRN", "AUX", "NUL", "CLOCK$":
		return true
	}
	if len(base) == 4 && (strings.HasPrefix(base, "COM") || strings.HasPrefix(base, "LPT")) && base[3] >= '1' && base[3] <= '9' {
		return true
	}
	return false
}

func hasDotPathSegment(value string) bool {
	for _, segment := range strings.FieldsFunc(value, func(r rune) bool { return r == '/' || r == '\\' }) {
		if segment == "." || segment == ".." {
			return true
		}
	}
	return false
}

func explicitWindowsNamespaceUnsafe(value string) bool {
	lower := strings.ToLower(value)
	return strings.HasPrefix(lower, `\\?\`) || strings.HasPrefix(lower, `\\.\`) || strings.HasPrefix(lower, `//?/`) || strings.HasPrefix(lower, `//./`)
}
