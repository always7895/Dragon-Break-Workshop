package materializeexec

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

	"skyrimmodops/supervisor/internal/executiontranscript"
	"skyrimmodops/supervisor/internal/transactionpreflight"
)

const SchemaVersion = "modops.event119-exclusive-materialization-receipt.v1"

var (
	ErrInvalidInput      = errors.New("invalid Event119 exclusive materialization input")
	ErrPreflightBinding  = errors.New("Event118 replay preflight binding mismatch")
	ErrDestinationUnsafe = errors.New("unsafe Event119 destination")
	ErrSourceIdentity    = errors.New("Event119 source identity drift")
	ErrDestinationDrift  = errors.New("Event119 destination identity drift")
	ErrExecutionLimit    = errors.New("Event119 materialization limit exceeded")
	ErrRollbackFailed    = errors.New("Event119 rollback failed")
)

type Options struct {
	StagingRoot       string
	DestinationRoot   string
	DestinationID     string
	MaxFileCount      int
	MaxDirectoryCount int
	MaxFileBytes      int64
	MaxTotalBytes     int64
}

type Receipt struct {
	SchemaVersion                     string `json:"schema_version"`
	Provider                          string `json:"provider"`
	GameDomain                        string `json:"game_domain"`
	ExecutionTranscriptDocumentSHA256 string `json:"execution_transcript_document_sha256"`
	ReplayPreflightDocumentSHA256     string `json:"replay_preflight_document_sha256"`
	SourceTransactionTranscriptSHA256 string `json:"source_transaction_transcript_sha256"`
	SourceReplayPreflightSHA256       string `json:"source_transaction_replay_preflight_sha256"`
	DestinationID                     string `json:"destination_id"`
	MaterializedDirectoryCount        int    `json:"materialized_directory_count"`
	MaterializedFileCount             int    `json:"materialized_file_count"`
	MaterializedBytes                 int64  `json:"materialized_bytes"`
	DestinationTreeSHA256             string `json:"destination_tree_sha256"`
	MaterializationReceiptSHA256      string `json:"materialization_receipt_sha256"`
	ReplayPreflightRevalidated        bool   `json:"replay_preflight_revalidated"`
	ExclusiveCreationEnforced         bool   `json:"exclusive_creation_enforced"`
	OverwriteAuthorized               bool   `json:"overwrite_authorized"`
	RollbackOnFailureEnforced         bool   `json:"rollback_on_failure_enforced"`
	SourceIdentitiesRechecked         bool   `json:"source_identities_rechecked"`
	DestinationIdentitiesRechecked    bool   `json:"destination_identities_rechecked"`
	DestinationCreated                bool   `json:"destination_created"`
	MaterializationPerformed          bool   `json:"materialization_performed"`
	FilesystemReadsMade               bool   `json:"filesystem_reads_made"`
	FilesystemWritesMade              bool   `json:"filesystem_writes_made"`
	ProviderCallsMade                 bool   `json:"provider_calls_made"`
	NetworkCallsMade                  bool   `json:"network_calls_made"`
	Installation                      bool   `json:"installation_authorized"`
	FormalProfileWrite                bool   `json:"formal_profile_write_authorized"`
	ModActivation                     bool   `json:"mod_activation_authorized"`
	LOOTApply                         bool   `json:"loot_apply_authorized"`
	LoadOrderApply                    bool   `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation          bool   `json:"cloud_automatic_invocation"`
	ProductionScopeIncluded           bool   `json:"production_scope_included"`
	DevelopmentOnly                   bool   `json:"development_only"`
}

type hooks struct {
	BeforeFileCopy func(index int, sourcePath, destinationPath string) error
}

func Execute(transcriptBytes, replayPreflightBytes []byte, options Options) (Receipt, error) {
	return executeWithHooks(transcriptBytes, replayPreflightBytes, options, hooks{})
}

func executeWithHooks(transcriptBytes, replayPreflightBytes []byte, options Options, testHooks hooks) (Receipt, error) {
	if len(bytes.TrimSpace(transcriptBytes)) == 0 || len(bytes.TrimSpace(replayPreflightBytes)) == 0 {
		return Receipt{}, ErrInvalidInput
	}
	if options.MaxFileCount <= 0 || options.MaxDirectoryCount <= 0 || options.MaxFileBytes <= 0 || options.MaxTotalBytes <= 0 {
		return Receipt{}, ErrExecutionLimit
	}

	var supplied transactionpreflight.Result
	if err := decodeStrict(replayPreflightBytes, &supplied); err != nil {
		return Receipt{}, err
	}
	recomputed, err := transactionpreflight.Inspect(transcriptBytes, transactionpreflight.Options{
		StagingRoot:       options.StagingRoot,
		DestinationRoot:   options.DestinationRoot,
		DestinationID:     options.DestinationID,
		MaxFileCount:      options.MaxFileCount,
		MaxDirectoryCount: options.MaxDirectoryCount,
		MaxFileBytes:      options.MaxFileBytes,
		MaxTotalBytes:     options.MaxTotalBytes,
	})
	if err != nil {
		return Receipt{}, err
	}
	if supplied != recomputed {
		return Receipt{}, ErrPreflightBinding
	}
	if supplied.SchemaVersion != transactionpreflight.SchemaVersion || !supplied.ReadOnlyPreflight || supplied.FilesystemWritesMade || supplied.DestinationCreation || supplied.Materialization || supplied.Installation || supplied.FormalProfileWrite || supplied.ModActivation || supplied.LOOTApply || supplied.LoadOrderApply || supplied.CloudAutomaticInvocation {
		return Receipt{}, ErrPreflightBinding
	}

	var transcript executiontranscript.Transcript
	if err := decodeStrict(transcriptBytes, &transcript); err != nil {
		return Receipt{}, err
	}
	if transcript.PlannedFileCount != supplied.VerifiedFileCount || transcript.PlannedDirectoryCount != supplied.VerifiedDirectoryCount || transcript.PlannedBytes != supplied.VerifiedBytes {
		return Receipt{}, ErrPreflightBinding
	}

	stagingRoot, err := filepath.Abs(options.StagingRoot)
	if err != nil {
		return Receipt{}, ErrSourceIdentity
	}
	stagingRoot = filepath.Clean(stagingRoot)
	resolvedStagingRoot, err := filepath.EvalSymlinks(stagingRoot)
	if err != nil {
		return Receipt{}, ErrSourceIdentity
	}
	destinationRoot, err := filepath.Abs(options.DestinationRoot)
	if err != nil {
		return Receipt{}, ErrDestinationUnsafe
	}
	destinationRoot = filepath.Clean(destinationRoot)
	if filepath.Base(destinationRoot) != options.DestinationID {
		return Receipt{}, ErrDestinationUnsafe
	}

	createdFiles := make([]string, 0, transcript.PlannedFileCount)
	createdDirs := make([]string, 0, transcript.PlannedDirectoryCount+1)
	rollback := func(cause error) error {
		var rollbackErrs []error
		for i := len(createdFiles) - 1; i >= 0; i-- {
			if err := os.Remove(createdFiles[i]); err != nil && !os.IsNotExist(err) {
				rollbackErrs = append(rollbackErrs, err)
			}
		}
		for i := len(createdDirs) - 1; i >= 0; i-- {
			if err := os.Remove(createdDirs[i]); err != nil && !os.IsNotExist(err) {
				rollbackErrs = append(rollbackErrs, err)
			}
		}
		if len(rollbackErrs) != 0 {
			return errors.Join(cause, ErrRollbackFailed, errors.Join(rollbackErrs...))
		}
		return cause
	}

	destinationParent := filepath.Dir(destinationRoot)
	parentBefore, err := os.Lstat(destinationParent)
	if err != nil || !parentBefore.IsDir() || parentBefore.Mode()&os.ModeSymlink != 0 {
		return Receipt{}, ErrDestinationUnsafe
	}
	if err := os.Mkdir(destinationRoot, 0o755); err != nil {
		return Receipt{}, ErrDestinationUnsafe
	}
	createdDirs = append(createdDirs, destinationRoot)
	parentAfter, err := os.Lstat(destinationParent)
	if err != nil || !parentAfter.IsDir() || parentAfter.Mode()&os.ModeSymlink != 0 || !os.SameFile(parentBefore, parentAfter) {
		return Receipt{}, rollback(ErrDestinationDrift)
	}
	if err := verifyCreatedDirectory(destinationRoot, destinationParent); err != nil {
		return Receipt{}, rollback(err)
	}
	resolvedDestinationRoot, err := filepath.EvalSymlinks(destinationRoot)
	if err != nil {
		return Receipt{}, rollback(ErrDestinationDrift)
	}

	for _, intent := range transcript.DirectoryIntents {
		full, err := destinationPath(destinationRoot, intent.RelativePath)
		if err != nil {
			return Receipt{}, rollback(err)
		}
		if err := os.Mkdir(full, 0o755); err != nil {
			return Receipt{}, rollback(ErrDestinationDrift)
		}
		createdDirs = append(createdDirs, full)
		if err := verifyCreatedDirectory(full, destinationRoot); err != nil {
			return Receipt{}, rollback(err)
		}
	}

	var materializedBytes int64
	for index, intent := range transcript.FileIntents {
		if index >= options.MaxFileCount || intent.SizeBytes < 0 || intent.SizeBytes > options.MaxFileBytes || intent.SizeBytes > options.MaxTotalBytes-materializedBytes {
			return Receipt{}, rollback(ErrExecutionLimit)
		}
		sourceRel := path.Join(intent.StagingRelativeRoot, intent.RelativePath)
		sourceFull := filepath.Join(stagingRoot, filepath.FromSlash(sourceRel))
		if err := requireContained(stagingRoot, sourceFull, ErrSourceIdentity); err != nil {
			return Receipt{}, rollback(err)
		}
		destinationFull, err := destinationPath(destinationRoot, intent.TargetRelativePath)
		if err != nil {
			return Receipt{}, rollback(err)
		}
		if testHooks.BeforeFileCopy != nil {
			if err := testHooks.BeforeFileCopy(index, sourceFull, destinationFull); err != nil {
				return Receipt{}, rollback(err)
			}
		}
		created, err := copyExclusiveVerified(sourceFull, resolvedStagingRoot, destinationFull, destinationRoot, resolvedDestinationRoot, intent.SizeBytes, intent.SHA256)
		if created {
			createdFiles = append(createdFiles, destinationFull)
		}
		if err != nil {
			return Receipt{}, rollback(err)
		}
		materializedBytes += intent.SizeBytes
	}
	if len(createdFiles) != transcript.PlannedFileCount || materializedBytes != transcript.PlannedBytes {
		return Receipt{}, rollback(ErrDestinationDrift)
	}

	for _, intent := range transcript.FileIntents {
		destinationFull, err := destinationPath(destinationRoot, intent.TargetRelativePath)
		if err != nil {
			return Receipt{}, rollback(err)
		}
		if err := verifyRegularFile(destinationFull, resolvedDestinationRoot, intent.SizeBytes, intent.SHA256); err != nil {
			return Receipt{}, rollback(err)
		}
	}

	transcriptDocumentSHA := sha256Upper(transcriptBytes)
	preflightDocumentSHA := sha256Upper(replayPreflightBytes)
	treeSHA := destinationTreeSHA256(transcript.FileIntents)
	receiptSHA := materializationReceiptSHA256(transcriptDocumentSHA, preflightDocumentSHA, supplied.TransactionReplayPreflightSHA256, options.DestinationID, len(transcript.DirectoryIntents), len(transcript.FileIntents), materializedBytes, treeSHA)
	return Receipt{
		SchemaVersion:                     SchemaVersion,
		Provider:                          transcript.Provider,
		GameDomain:                        transcript.GameDomain,
		ExecutionTranscriptDocumentSHA256: transcriptDocumentSHA,
		ReplayPreflightDocumentSHA256:     preflightDocumentSHA,
		SourceTransactionTranscriptSHA256: transcript.TransactionTranscriptSHA256,
		SourceReplayPreflightSHA256:       supplied.TransactionReplayPreflightSHA256,
		DestinationID:                     options.DestinationID,
		MaterializedDirectoryCount:        len(transcript.DirectoryIntents),
		MaterializedFileCount:             len(transcript.FileIntents),
		MaterializedBytes:                 materializedBytes,
		DestinationTreeSHA256:             treeSHA,
		MaterializationReceiptSHA256:      receiptSHA,
		ReplayPreflightRevalidated:        true,
		ExclusiveCreationEnforced:         true,
		OverwriteAuthorized:               false,
		RollbackOnFailureEnforced:         true,
		SourceIdentitiesRechecked:         true,
		DestinationIdentitiesRechecked:    true,
		DestinationCreated:                true,
		MaterializationPerformed:          true,
		FilesystemReadsMade:               true,
		FilesystemWritesMade:              true,
		ProviderCallsMade:                 false,
		NetworkCallsMade:                  false,
		Installation:                      false,
		FormalProfileWrite:                false,
		ModActivation:                     false,
		LOOTApply:                         false,
		LoadOrderApply:                    false,
		CloudAutomaticInvocation:          false,
		ProductionScopeIncluded:           false,
		DevelopmentOnly:                   true,
	}, nil
}

func destinationPath(root, relative string) (string, error) {
	full := filepath.Join(root, filepath.FromSlash(relative))
	if err := requireContained(root, full, ErrDestinationUnsafe); err != nil {
		return "", err
	}
	return full, nil
}

func requireContained(root, full string, sentinel error) error {
	relative, err := filepath.Rel(root, full)
	if err != nil || relative == "." || relative == ".." || strings.HasPrefix(relative, ".."+string(filepath.Separator)) {
		return sentinel
	}
	return nil
}

func verifyCreatedDirectory(full, expectedRoot string) error {
	info, err := os.Lstat(full)
	if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return ErrDestinationDrift
	}
	resolved, err := filepath.EvalSymlinks(full)
	if err != nil {
		return ErrDestinationDrift
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(info, resolvedInfo) {
		return ErrDestinationDrift
	}
	resolvedRoot, err := filepath.EvalSymlinks(expectedRoot)
	if err != nil {
		return ErrDestinationDrift
	}
	if err := requireContained(resolvedRoot, resolved, ErrDestinationDrift); err != nil {
		return err
	}
	return nil
}

func copyExclusiveVerified(sourceFull, resolvedStagingRoot, destinationFull, destinationRoot, resolvedDestinationRoot string, expectedSize int64, expectedSHA256 string) (bool, error) {
	before, err := os.Lstat(sourceFull)
	if err != nil || !before.Mode().IsRegular() || before.Mode()&os.ModeSymlink != 0 || before.Size() != expectedSize {
		return false, ErrSourceIdentity
	}
	resolvedSource, err := filepath.EvalSymlinks(sourceFull)
	if err != nil {
		return false, ErrSourceIdentity
	}
	if err := requireContained(resolvedStagingRoot, resolvedSource, ErrSourceIdentity); err != nil {
		return false, err
	}
	resolvedInfo, err := os.Lstat(resolvedSource)
	if err != nil || !os.SameFile(before, resolvedInfo) {
		return false, ErrSourceIdentity
	}
	source, err := os.Open(sourceFull)
	if err != nil {
		return false, ErrSourceIdentity
	}
	defer source.Close()
	opened, err := source.Stat()
	if err != nil || !opened.Mode().IsRegular() || opened.Size() != expectedSize || !os.SameFile(before, opened) {
		return false, ErrSourceIdentity
	}
	if err := verifyDestinationParent(destinationRoot, resolvedDestinationRoot, destinationFull); err != nil {
		return false, err
	}

	destination, err := os.OpenFile(destinationFull, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0o644)
	if err != nil {
		return false, ErrDestinationDrift
	}
	created := true
	closed := false
	defer func() {
		if !closed {
			_ = destination.Close()
		}
	}()
	hash := sha256.New()
	written, err := io.Copy(io.MultiWriter(destination, hash), source)
	if err != nil || written != expectedSize || strings.ToUpper(hex.EncodeToString(hash.Sum(nil))) != expectedSHA256 {
		return created, ErrSourceIdentity
	}
	if err := destination.Sync(); err != nil {
		return created, ErrDestinationDrift
	}
	if err := destination.Close(); err != nil {
		return created, ErrDestinationDrift
	}
	closed = true
	afterSource, err := source.Stat()
	if err != nil || afterSource.Size() != expectedSize || !os.SameFile(opened, afterSource) {
		return created, ErrSourceIdentity
	}
	if err := verifyRegularFile(destinationFull, resolvedDestinationRoot, expectedSize, expectedSHA256); err != nil {
		return created, err
	}
	return created, nil
}

func verifyDestinationParent(destinationRoot, resolvedDestinationRoot, destinationFull string) error {
	parent := filepath.Dir(destinationFull)
	parentInfo, err := os.Lstat(parent)
	if err != nil || !parentInfo.IsDir() || parentInfo.Mode()&os.ModeSymlink != 0 {
		return ErrDestinationDrift
	}
	resolvedParent, err := filepath.EvalSymlinks(parent)
	if err != nil {
		return ErrDestinationDrift
	}
	resolvedInfo, err := os.Lstat(resolvedParent)
	if err != nil || !os.SameFile(parentInfo, resolvedInfo) {
		return ErrDestinationDrift
	}
	if filepath.Clean(parent) == filepath.Clean(destinationRoot) {
		rootInfo, err := os.Lstat(destinationRoot)
		if err != nil || !os.SameFile(parentInfo, rootInfo) {
			return ErrDestinationDrift
		}
		return nil
	}
	return requireContained(resolvedDestinationRoot, resolvedParent, ErrDestinationDrift)
}

func verifyRegularFile(filename, resolvedDestinationRoot string, expectedSize int64, expectedSHA256 string) error {
	info, err := os.Lstat(filename)
	if err != nil || !info.Mode().IsRegular() || info.Mode()&os.ModeSymlink != 0 || info.Size() != expectedSize {
		return ErrDestinationDrift
	}
	resolved, err := filepath.EvalSymlinks(filename)
	if err != nil {
		return ErrDestinationDrift
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(info, resolvedInfo) {
		return ErrDestinationDrift
	}
	if err := requireContained(resolvedDestinationRoot, resolved, ErrDestinationDrift); err != nil {
		return err
	}
	file, err := os.Open(filename)
	if err != nil {
		return ErrDestinationDrift
	}
	defer file.Close()
	hash := sha256.New()
	if _, err := io.Copy(hash, file); err != nil {
		return ErrDestinationDrift
	}
	if strings.ToUpper(hex.EncodeToString(hash.Sum(nil))) != expectedSHA256 {
		return ErrDestinationDrift
	}
	return nil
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
