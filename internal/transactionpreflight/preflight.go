package transactionpreflight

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
	"skyrimmodops/supervisor/internal/staticlayout"
)

const SchemaVersion = "modops.event118-read-only-transaction-replay-preflight.v1"

var (
	ErrInvalidInput        = errors.New("invalid Event118 transaction replay preflight input")
	ErrUnsafeTranscript   = errors.New("unsafe Event117 execution transcript")
	ErrTranscriptIdentity = errors.New("Event117 transaction transcript identity mismatch")
	ErrDestinationUnsafe  = errors.New("unsafe transaction destination")
	ErrDestinationExists  = errors.New("transaction destination already exists")
	ErrSourceIdentity     = errors.New("transaction source identity drift")
	ErrVerificationLimit  = errors.New("transaction replay verification limit exceeded")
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

type Result struct {
	SchemaVersion                     string `json:"schema_version"`
	Provider                          string `json:"provider"`
	GameDomain                        string `json:"game_domain"`
	ExecutionTranscriptDocumentSHA256 string `json:"execution_transcript_document_sha256"`
	SourceTransactionTranscriptSHA256 string `json:"source_transaction_transcript_sha256"`
	DestinationID                     string `json:"destination_id"`
	VerifiedDirectoryCount            int    `json:"verified_directory_count"`
	VerifiedFileCount                 int    `json:"verified_file_count"`
	VerifiedBytes                     int64  `json:"verified_bytes"`
	TranscriptRevalidated             bool   `json:"transcript_revalidated"`
	ExclusiveCreationRevalidated      bool   `json:"exclusive_creation_revalidated"`
	SourceIdentitiesRechecked         bool   `json:"source_identities_rechecked"`
	SourcePathResolutionValidated     bool   `json:"source_path_resolution_validated"`
	DestinationReadmitted             bool   `json:"destination_readmitted"`
	DestinationRootAbsent             bool   `json:"destination_root_absent"`
	RollbackOnFailureRequired         bool   `json:"rollback_on_failure_required"`
	TransactionReplayPreflightSHA256  string `json:"transaction_replay_preflight_sha256"`
	ReadOnlyPreflight                 bool   `json:"read_only_preflight"`
	SourceFilesystemReadsMade         bool   `json:"source_filesystem_reads_made"`
	DestinationFilesystemReadsMade    bool   `json:"destination_filesystem_reads_made"`
	FilesystemWritesMade              bool   `json:"filesystem_writes_made"`
	DestinationCreation               bool   `json:"destination_creation_authorized"`
	Materialization                   bool   `json:"materialization_authorized"`
	ProviderCallsMade                 bool   `json:"provider_calls_made"`
	NetworkCallsMade                  bool   `json:"network_calls_made"`
	Installation                      bool   `json:"installation_authorized"`
	FormalProfileWrite                bool   `json:"formal_profile_write_authorized"`
	ModActivation                     bool   `json:"mod_activation_authorized"`
	LOOTApply                         bool   `json:"loot_apply_authorized"`
	LoadOrderApply                    bool   `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation          bool   `json:"cloud_automatic_invocation"`
}

func Inspect(transcriptBytes []byte, options Options) (Result, error) {
	if len(bytes.TrimSpace(transcriptBytes)) == 0 || strings.TrimSpace(options.StagingRoot) == "" || strings.TrimSpace(options.DestinationRoot) == "" {
		return Result{}, ErrInvalidInput
	}
	if options.MaxFileCount <= 0 || options.MaxDirectoryCount <= 0 || options.MaxFileBytes <= 0 || options.MaxTotalBytes <= 0 {
		return Result{}, ErrVerificationLimit
	}
	if !validDestinationID(options.DestinationID) {
		return Result{}, ErrDestinationUnsafe
	}

	var transcript executiontranscript.Transcript
	if err := decodeStrict(transcriptBytes, &transcript); err != nil {
		return Result{}, err
	}
	if err := validateTranscript(transcript, options); err != nil {
		return Result{}, err
	}
	if transcript.DestinationID != options.DestinationID {
		return Result{}, ErrDestinationUnsafe
	}
	if err := validateDestination(options.DestinationRoot, options.DestinationID); err != nil {
		return Result{}, err
	}
	stagingRoot, err := validateStagingRoot(options.StagingRoot)
	if err != nil {
		return Result{}, err
	}

	verifiedCount := 0
	var verifiedBytes int64
	for _, intent := range transcript.FileIntents {
		if verifiedCount >= options.MaxFileCount || intent.SizeBytes < 0 || intent.SizeBytes > options.MaxFileBytes {
			return Result{}, ErrVerificationLimit
		}
		if intent.SizeBytes > options.MaxTotalBytes-verifiedBytes {
			return Result{}, ErrVerificationLimit
		}
		rel := path.Join(intent.StagingRelativeRoot, intent.RelativePath)
		full := filepath.Join(stagingRoot, filepath.FromSlash(rel))
		contained, err := filepath.Rel(stagingRoot, full)
		if err != nil || contained == "." || contained == ".." || strings.HasPrefix(contained, ".."+string(filepath.Separator)) {
			return Result{}, ErrSourceIdentity
		}
		if err := verifySourceFile(full, intent.SizeBytes, intent.SHA256); err != nil {
			return Result{}, fmt.Errorf("%w: %s", err, rel)
		}
		verifiedCount++
		verifiedBytes += intent.SizeBytes
	}
	if verifiedCount != transcript.PlannedFileCount || verifiedBytes != transcript.PlannedBytes {
		return Result{}, ErrSourceIdentity
	}

	documentSHA := sha256Upper(transcriptBytes)
	preflightSHA := replayPreflightSHA256(documentSHA, transcript, verifiedCount, verifiedBytes)
	return Result{
		SchemaVersion:                     SchemaVersion,
		Provider:                          transcript.Provider,
		GameDomain:                        transcript.GameDomain,
		ExecutionTranscriptDocumentSHA256: documentSHA,
		SourceTransactionTranscriptSHA256: transcript.TransactionTranscriptSHA256,
		DestinationID:                     transcript.DestinationID,
		VerifiedDirectoryCount:            len(transcript.DirectoryIntents),
		VerifiedFileCount:                 verifiedCount,
		VerifiedBytes:                     verifiedBytes,
		TranscriptRevalidated:             true,
		ExclusiveCreationRevalidated:      true,
		SourceIdentitiesRechecked:         true,
		SourcePathResolutionValidated:     true,
		DestinationReadmitted:             true,
		DestinationRootAbsent:             true,
		RollbackOnFailureRequired:         true,
		TransactionReplayPreflightSHA256:  preflightSHA,
		ReadOnlyPreflight:                 true,
		SourceFilesystemReadsMade:         true,
		DestinationFilesystemReadsMade:    true,
		FilesystemWritesMade:              false,
		DestinationCreation:               false,
		Materialization:                   false,
		ProviderCallsMade:                 false,
		NetworkCallsMade:                  false,
		Installation:                      false,
		FormalProfileWrite:                false,
		ModActivation:                     false,
		LOOTApply:                         false,
		LoadOrderApply:                    false,
		CloudAutomaticInvocation:          false,
	}, nil
}

func validateTranscript(source executiontranscript.Transcript, options Options) error {
	if source.SchemaVersion != executiontranscript.SchemaVersion || source.Provider != "nexusmods" || !safeGameDomain(source.GameDomain) {
		return ErrInvalidInput
	}
	if !validUpperHex64(source.MaterializationPlanDocumentSHA256) || !validUpperHex64(source.ExecutionPreflightDocumentSHA256) || !validUpperHex64(source.SourceMaterializationPlanSHA256) || !validUpperHex64(source.SourceExecutionPreflightSHA256) || !validUpperHex64(source.TransactionTranscriptSHA256) || !validDestinationID(source.DestinationID) {
		return ErrUnsafeTranscript
	}
	if source.PlannedDirectoryCount < 0 || source.PlannedFileCount < 0 || source.PlannedBytes < 0 || source.PlannedDirectoryCount != len(source.DirectoryIntents) || source.PlannedFileCount != len(source.FileIntents) {
		return ErrUnsafeTranscript
	}
	if len(source.DirectoryIntents) > options.MaxDirectoryCount || len(source.FileIntents) > options.MaxFileCount || source.PlannedBytes > options.MaxTotalBytes {
		return ErrVerificationLimit
	}
	if !source.ParentBeforeChildDirectories || !source.ExactFileIntentCoverage || !source.ExclusiveCreationRequired || source.OverwriteAuthorized || !source.DestinationRootMustBeNew || !source.RollbackOnFailureRequired || !source.PlanningOnly || source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderApply || source.CloudAutomaticInvocation {
		return ErrUnsafeTranscript
	}

	dirSeen := make(map[string]bool, len(source.DirectoryIntents))
	lastDepth := 0
	lastDirectoryOrder := ""
	for i, intent := range source.DirectoryIntents {
		if intent.IntentType != executiontranscript.IntentCreateDirectoryExclusive || !windowsSafeRelative(intent.RelativePath) || intent.Depth != strings.Count(intent.RelativePath, "/")+1 {
			return ErrUnsafeTranscript
		}
		key := strings.ToLower(intent.RelativePath)
		if dirSeen[key] {
			return ErrUnsafeTranscript
		}
		if i > 0 {
			if intent.Depth < lastDepth || (intent.Depth == lastDepth && key <= lastDirectoryOrder) {
				return ErrUnsafeTranscript
			}
		}
		for parent := path.Dir(intent.RelativePath); parent != "."; parent = path.Dir(parent) {
			if !dirSeen[strings.ToLower(parent)] {
				return ErrUnsafeTranscript
			}
		}
		dirSeen[key] = true
		lastDepth = intent.Depth
		lastDirectoryOrder = key
	}

	requiredDirs := make(map[string]bool)
	targetSeen := make(map[string]bool, len(source.FileIntents))
	sourceSeen := make(map[string]bool, len(source.FileIntents))
	lastFileOrder := ""
	var total int64
	for _, intent := range source.FileIntents {
		if intent.IntentType != executiontranscript.IntentCreateFileExclusive || strings.TrimSpace(intent.CandidateID) == "" || intent.GameScopedID <= 0 || intent.FileID <= 0 || !validUpperHex64(intent.ArtifactKey) || intent.StagingRelativeRoot != intent.ArtifactKey || !safeSlashRelative(intent.RelativePath) || intent.SizeBytes < 0 || intent.SizeBytes > options.MaxFileBytes || !validUpperHex64(intent.SHA256) || strings.TrimSpace(intent.Category) == "" || strings.TrimSpace(intent.HandlingClass) == "" || !windowsSafeRelative(intent.TargetRelativePath) {
			return ErrUnsafeTranscript
		}
		switch intent.SourceOverlapClass {
		case staticlayout.OverlapNone:
			if intent.ResolutionDecision != "direct" {
				return ErrUnsafeTranscript
			}
		case staticlayout.OverlapIdentical:
			if intent.ResolutionDecision != "dedupe_identical" {
				return ErrUnsafeTranscript
			}
		case staticlayout.OverlapConflict:
			if intent.ResolutionDecision != "select_member" {
				return ErrUnsafeTranscript
			}
		default:
			return ErrUnsafeTranscript
		}
		targetKey := strings.ToLower(intent.TargetRelativePath)
		if targetSeen[targetKey] || dirSeen[targetKey] {
			return ErrUnsafeTranscript
		}
		for parent := path.Dir(intent.TargetRelativePath); parent != "."; parent = path.Dir(parent) {
			parentKey := strings.ToLower(parent)
			requiredDirs[parentKey] = true
			if !dirSeen[parentKey] {
				return ErrUnsafeTranscript
			}
		}
		targetSeen[targetKey] = true
		sourceKey := intent.CandidateID + "\x00" + intent.ArtifactKey + "\x00" + intent.RelativePath
		if sourceSeen[sourceKey] {
			return ErrUnsafeTranscript
		}
		sourceSeen[sourceKey] = true
		orderKey := targetKey + "\x00" + intent.TargetRelativePath + "\x00" + intent.CandidateID + "\x00" + intent.RelativePath
		if lastFileOrder != "" && orderKey <= lastFileOrder {
			return ErrUnsafeTranscript
		}
		lastFileOrder = orderKey
		if intent.SizeBytes > options.MaxTotalBytes-total {
			return ErrVerificationLimit
		}
		total += intent.SizeBytes
	}
	if total != source.PlannedBytes || len(requiredDirs) != len(dirSeen) {
		return ErrUnsafeTranscript
	}
	for key := range dirSeen {
		if !requiredDirs[key] {
			return ErrUnsafeTranscript
		}
	}

	expected := transactionTranscriptSHA256(source)
	if expected != source.TransactionTranscriptSHA256 {
		return ErrTranscriptIdentity
	}
	return nil
}

func validateDestination(destinationRoot, destinationID string) error {
	if explicitWindowsNamespaceUnsafe(destinationRoot) || hasDotPathSegment(destinationRoot) || !filepath.IsAbs(destinationRoot) {
		return ErrDestinationUnsafe
	}
	rawRoot := strings.TrimRight(destinationRoot, `/\\`)
	if rawRoot == "" {
		return ErrDestinationUnsafe
	}
	rawLeaf := rawRoot
	if separator := strings.LastIndexAny(rawRoot, `/\\`); separator >= 0 {
		rawLeaf = rawRoot[separator+1:]
	}
	if rawLeaf != destinationID || !windowsSafeRelative(rawLeaf) {
		return ErrDestinationUnsafe
	}
	root, err := filepath.Abs(destinationRoot)
	if err != nil {
		return ErrDestinationUnsafe
	}
	root = filepath.Clean(root)
	if filepath.Base(root) != destinationID || root == filepath.Dir(root) {
		return ErrDestinationUnsafe
	}
	if _, err := os.Lstat(root); err == nil {
		return ErrDestinationExists
	} else if !os.IsNotExist(err) {
		return ErrDestinationUnsafe
	}
	parent := filepath.Dir(root)
	parentInfo, err := os.Lstat(parent)
	if err != nil || !parentInfo.IsDir() || parentInfo.Mode()&os.ModeSymlink != 0 {
		return ErrDestinationUnsafe
	}
	if err := requireNoSymlinkAncestors(parent, ErrDestinationUnsafe); err != nil {
		return err
	}
	resolved, err := filepath.EvalSymlinks(parent)
	if err != nil {
		return ErrDestinationUnsafe
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(parentInfo, resolvedInfo) {
		return ErrDestinationUnsafe
	}
	return nil
}

func validateStagingRoot(value string) (string, error) {
	if !filepath.IsAbs(value) || hasDotPathSegment(value) || explicitWindowsNamespaceUnsafe(value) {
		return "", ErrSourceIdentity
	}
	root, err := filepath.Abs(value)
	if err != nil {
		return "", ErrSourceIdentity
	}
	root = filepath.Clean(root)
	info, err := os.Lstat(root)
	if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return "", ErrSourceIdentity
	}
	if err := requireNoSymlinkAncestors(root, ErrSourceIdentity); err != nil {
		return "", err
	}
	resolved, err := filepath.EvalSymlinks(root)
	if err != nil {
		return "", ErrSourceIdentity
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(info, resolvedInfo) {
		return "", ErrSourceIdentity
	}
	return root, nil
}

func verifySourceFile(filename string, expectedSize int64, expectedSHA256 string) error {
	before, err := os.Lstat(filename)
	if err != nil || !before.Mode().IsRegular() || before.Mode()&os.ModeSymlink != 0 || before.Size() != expectedSize {
		return ErrSourceIdentity
	}
	if err := requireNoSymlinkAncestors(filepath.Dir(filename), ErrSourceIdentity); err != nil {
		return err
	}
	resolved, err := filepath.EvalSymlinks(filename)
	if err != nil {
		return ErrSourceIdentity
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(before, resolvedInfo) {
		return ErrSourceIdentity
	}
	file, err := os.Open(filename)
	if err != nil {
		return ErrSourceIdentity
	}
	defer file.Close()
	opened, err := file.Stat()
	if err != nil || !opened.Mode().IsRegular() || !os.SameFile(before, opened) || opened.Size() != expectedSize {
		return ErrSourceIdentity
	}
	hash := sha256.New()
	if _, err := io.Copy(hash, file); err != nil {
		return ErrSourceIdentity
	}
	if strings.ToUpper(hex.EncodeToString(hash.Sum(nil))) != expectedSHA256 {
		return ErrSourceIdentity
	}
	after, err := os.Lstat(filename)
	if err != nil || !after.Mode().IsRegular() || after.Mode()&os.ModeSymlink != 0 || after.Size() != expectedSize || !os.SameFile(before, after) {
		return ErrSourceIdentity
	}
	return nil
}

func requireNoSymlinkAncestors(value string, sentinel error) error {
	current := filepath.Clean(value)
	for {
		info, err := os.Lstat(current)
		if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
			return sentinel
		}
		next := filepath.Dir(current)
		if next == current {
			return nil
		}
		current = next
	}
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
			if r < 0x20 || strings.ContainsRune(`<>:"|?*`, r) {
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
	case "CON", "PRN", "AUX", "NUL":
		return true
	}
	if len(base) == 4 && (strings.HasPrefix(base, "COM") || strings.HasPrefix(base, "LPT")) && base[3] >= '1' && base[3] <= '9' {
		return true
	}
	return false
}
