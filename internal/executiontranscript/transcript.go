package executiontranscript

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"path"
	"sort"
	"strconv"
	"strings"
	"unicode/utf8"

	"skyrimmodops/supervisor/internal/executionpreflight"
	"skyrimmodops/supervisor/internal/materializationplan"
	"skyrimmodops/supervisor/internal/staticlayout"
)

const (
	SchemaVersion                  = "modops.event117-exclusive-creation-transcript.v1"
	IntentCreateDirectoryExclusive = "create_directory_exclusive"
	IntentCreateFileExclusive      = "create_file_exclusive"
)

var (
	ErrInvalidInput      = errors.New("invalid Event117 transcript input")
	ErrUnsafeInput       = errors.New("unsafe Event117 transcript input")
	ErrInputBinding      = errors.New("Event117 input binding mismatch")
	ErrTranscriptLimit   = errors.New("Event117 transcript limit exceeded")
	ErrTargetTopology    = errors.New("unsafe Event117 target topology")
	ErrPreflightIdentity = errors.New("Event116 execution preflight identity mismatch")
)

type Options struct {
	MaxOperationCount int
	MaxDirectoryCount int
	MaxFileBytes      int64
	MaxTotalBytes     int64
}

type Transcript struct {
	SchemaVersion                     string            `json:"schema_version"`
	Provider                          string            `json:"provider"`
	GameDomain                        string            `json:"game_domain"`
	MaterializationPlanDocumentSHA256 string            `json:"materialization_plan_document_sha256"`
	ExecutionPreflightDocumentSHA256  string            `json:"execution_preflight_document_sha256"`
	SourceMaterializationPlanSHA256   string            `json:"source_materialization_plan_sha256"`
	SourceExecutionPreflightSHA256    string            `json:"source_execution_preflight_sha256"`
	DestinationID                     string            `json:"destination_id"`
	DirectoryIntents                  []DirectoryIntent `json:"directory_intents"`
	FileIntents                       []FileIntent      `json:"file_intents"`
	PlannedDirectoryCount             int               `json:"planned_directory_count"`
	PlannedFileCount                  int               `json:"planned_file_count"`
	PlannedBytes                      int64             `json:"planned_bytes"`
	ParentBeforeChildDirectories      bool              `json:"parent_before_child_directories"`
	ExactFileIntentCoverage           bool              `json:"exact_file_intent_coverage"`
	ExclusiveCreationRequired         bool              `json:"exclusive_creation_required"`
	OverwriteAuthorized               bool              `json:"overwrite_authorized"`
	DestinationRootMustBeNew          bool              `json:"destination_root_must_be_new"`
	RollbackOnFailureRequired         bool              `json:"rollback_on_failure_required"`
	TransactionTranscriptSHA256       string            `json:"transaction_transcript_sha256"`
	PlanningOnly                      bool              `json:"planning_only"`
	FilesystemReadsMade               bool              `json:"filesystem_reads_made"`
	FilesystemWritesMade              bool              `json:"filesystem_writes_made"`
	ProviderCallsMade                 bool              `json:"provider_calls_made"`
	NetworkCallsMade                  bool              `json:"network_calls_made"`
	Installation                      bool              `json:"installation_authorized"`
	FormalProfileWrite                bool              `json:"formal_profile_write_authorized"`
	ModActivation                     bool              `json:"mod_activation_authorized"`
	LOOTApply                         bool              `json:"loot_apply_authorized"`
	LoadOrderApply                    bool              `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation          bool              `json:"cloud_automatic_invocation"`
}

type DirectoryIntent struct {
	IntentType   string `json:"intent_type"`
	RelativePath string `json:"relative_path"`
	Depth        int    `json:"depth"`
}

type FileIntent struct {
	IntentType          string `json:"intent_type"`
	CandidateID         string `json:"candidate_id"`
	GameScopedID        int64  `json:"game_scoped_id"`
	FileID              int64  `json:"file_id"`
	ArtifactKey         string `json:"artifact_key"`
	StagingRelativeRoot string `json:"staging_relative_root"`
	RelativePath        string `json:"relative_path"`
	SizeBytes           int64  `json:"size_bytes"`
	SHA256              string `json:"sha256"`
	Category            string `json:"category"`
	HandlingClass       string `json:"handling_class"`
	TargetRelativePath  string `json:"target_relative_path"`
	SourceOverlapClass  string `json:"source_overlap_class"`
	ResolutionDecision  string `json:"resolution_decision"`
}

func Build(planBytes, preflightBytes []byte, options Options) (Transcript, error) {
	if len(bytes.TrimSpace(planBytes)) == 0 || len(bytes.TrimSpace(preflightBytes)) == 0 {
		return Transcript{}, ErrInvalidInput
	}
	if options.MaxOperationCount <= 0 || options.MaxDirectoryCount <= 0 || options.MaxFileBytes <= 0 || options.MaxTotalBytes <= 0 {
		return Transcript{}, ErrTranscriptLimit
	}

	var planDoc materializationplan.Plan
	if err := decodeStrict(planBytes, &planDoc); err != nil {
		return Transcript{}, err
	}
	var preflight executionpreflight.Result
	if err := decodeStrict(preflightBytes, &preflight); err != nil {
		return Transcript{}, err
	}
	if err := validatePlan(planDoc, options); err != nil {
		return Transcript{}, err
	}
	if err := validatePreflight(planBytes, planDoc, preflight); err != nil {
		return Transcript{}, err
	}

	directorySet := make(map[string]string)
	fileIntents := make([]FileIntent, 0, len(planDoc.Operations))
	for _, operation := range planDoc.Operations {
		for parent := path.Dir(operation.TargetRelativePath); parent != "."; parent = path.Dir(parent) {
			key := strings.ToLower(parent)
			if existing, ok := directorySet[key]; ok && existing != parent {
				return Transcript{}, ErrTargetTopology
			}
			directorySet[key] = parent
		}
		fileIntents = append(fileIntents, FileIntent{
			IntentType:          IntentCreateFileExclusive,
			CandidateID:         operation.CandidateID,
			GameScopedID:        operation.GameScopedID,
			FileID:              operation.FileID,
			ArtifactKey:         operation.ArtifactKey,
			StagingRelativeRoot: operation.StagingRelativeRoot,
			RelativePath:        operation.RelativePath,
			SizeBytes:           operation.SizeBytes,
			SHA256:              operation.SHA256,
			Category:            operation.Category,
			HandlingClass:       operation.HandlingClass,
			TargetRelativePath:  operation.TargetRelativePath,
			SourceOverlapClass:  operation.SourceOverlapClass,
			ResolutionDecision:  operation.ResolutionDecision,
		})
	}
	if len(directorySet) > options.MaxDirectoryCount {
		return Transcript{}, ErrTranscriptLimit
	}

	directoryIntents := make([]DirectoryIntent, 0, len(directorySet))
	for _, relative := range directorySet {
		directoryIntents = append(directoryIntents, DirectoryIntent{
			IntentType:   IntentCreateDirectoryExclusive,
			RelativePath: relative,
			Depth:        strings.Count(relative, "/") + 1,
		})
	}
	sort.Slice(directoryIntents, func(i, j int) bool {
		if directoryIntents[i].Depth != directoryIntents[j].Depth {
			return directoryIntents[i].Depth < directoryIntents[j].Depth
		}
		li := strings.ToLower(directoryIntents[i].RelativePath)
		lj := strings.ToLower(directoryIntents[j].RelativePath)
		if li != lj {
			return li < lj
		}
		return directoryIntents[i].RelativePath < directoryIntents[j].RelativePath
	})
	if err := validateDirectoryOrdering(directoryIntents); err != nil {
		return Transcript{}, err
	}

	planDocumentSHA := sha256Upper(planBytes)
	preflightDocumentSHA := sha256Upper(preflightBytes)
	transcriptSHA := transcriptSHA256(planDocumentSHA, preflightDocumentSHA, planDoc.MaterializationPlanSHA256, preflight.ExecutionPreflightSHA256, preflight.DestinationID, directoryIntents, fileIntents)
	return Transcript{
		SchemaVersion:                     SchemaVersion,
		Provider:                          planDoc.Provider,
		GameDomain:                        planDoc.GameDomain,
		MaterializationPlanDocumentSHA256: planDocumentSHA,
		ExecutionPreflightDocumentSHA256:  preflightDocumentSHA,
		SourceMaterializationPlanSHA256:   planDoc.MaterializationPlanSHA256,
		SourceExecutionPreflightSHA256:    preflight.ExecutionPreflightSHA256,
		DestinationID:                     preflight.DestinationID,
		DirectoryIntents:                  directoryIntents,
		FileIntents:                       fileIntents,
		PlannedDirectoryCount:             len(directoryIntents),
		PlannedFileCount:                  len(fileIntents),
		PlannedBytes:                      planDoc.PlannedBytes,
		ParentBeforeChildDirectories:      true,
		ExactFileIntentCoverage:           true,
		ExclusiveCreationRequired:         true,
		OverwriteAuthorized:               false,
		DestinationRootMustBeNew:          true,
		RollbackOnFailureRequired:         true,
		TransactionTranscriptSHA256:       transcriptSHA,
		PlanningOnly:                      true,
		FilesystemReadsMade:               false,
		FilesystemWritesMade:              false,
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

func validatePlan(source materializationplan.Plan, options Options) error {
	if source.SchemaVersion != materializationplan.SchemaVersion || source.Provider != "nexusmods" || !safeGameDomain(source.GameDomain) || source.TargetRoot != "Data" {
		return ErrInvalidInput
	}
	if !validUpperHex64(source.MaterializationPreflightDocumentSHA256) || !validUpperHex64(source.SourceMaterializationPreflightSHA256) || !validUpperHex64(source.MaterializationPlanSHA256) {
		return ErrUnsafeInput
	}
	if !source.SourcePreflightRevalidated || !source.ExactOperationCoverage || !source.AllTargetPathsUnique || source.OverwriteAuthorized || !source.DestinationRootMustBeNew || !source.PlanningOnly || source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderApply || source.CloudAutomaticInvocation {
		return ErrUnsafeInput
	}
	if source.PlannedOperationCount < 0 || source.PlannedBytes < 0 || source.PlannedOperationCount != len(source.Operations) || len(source.Operations) > options.MaxOperationCount {
		return ErrTranscriptLimit
	}

	targetSeen := make(map[string]bool, len(source.Operations))
	requiredDirs := make(map[string]bool, len(source.Operations))
	sourceSeen := make(map[string]bool, len(source.Operations))
	var total int64
	lastOrder := ""
	for _, operation := range source.Operations {
		if operation.OperationType != materializationplan.OperationCopyNewFile || strings.TrimSpace(operation.CandidateID) == "" || operation.GameScopedID <= 0 || operation.FileID <= 0 || !validUpperHex64(operation.ArtifactKey) || operation.StagingRelativeRoot != operation.ArtifactKey || !safeSlashRelative(operation.RelativePath) || operation.SizeBytes < 0 || !validUpperHex64(operation.SHA256) || strings.TrimSpace(operation.Category) == "" || strings.TrimSpace(operation.HandlingClass) == "" || !windowsSafeRelative(operation.TargetRelativePath) {
			return ErrUnsafeInput
		}
		if operation.SizeBytes > options.MaxFileBytes {
			return ErrTranscriptLimit
		}
		switch operation.SourceOverlapClass {
		case staticlayout.OverlapNone:
			if operation.ResolutionDecision != "direct" {
				return ErrUnsafeInput
			}
		case staticlayout.OverlapIdentical:
			if operation.ResolutionDecision != "dedupe_identical" {
				return ErrUnsafeInput
			}
		case staticlayout.OverlapConflict:
			if operation.ResolutionDecision != "select_member" {
				return ErrUnsafeInput
			}
		default:
			return ErrUnsafeInput
		}
		targetKey := strings.ToLower(operation.TargetRelativePath)
		if targetSeen[targetKey] || requiredDirs[targetKey] {
			return ErrTargetTopology
		}
		for ancestor := path.Dir(targetKey); ancestor != "."; ancestor = path.Dir(ancestor) {
			if targetSeen[ancestor] {
				return ErrTargetTopology
			}
			requiredDirs[ancestor] = true
		}
		targetSeen[targetKey] = true
		sourceKey := operation.CandidateID + "\x00" + operation.ArtifactKey + "\x00" + operation.RelativePath
		if sourceSeen[sourceKey] {
			return ErrUnsafeInput
		}
		sourceSeen[sourceKey] = true
		orderKey := targetKey + "\x00" + operation.TargetRelativePath + "\x00" + operation.CandidateID + "\x00" + operation.RelativePath
		if lastOrder != "" && orderKey <= lastOrder {
			return ErrUnsafeInput
		}
		lastOrder = orderKey
		if operation.SizeBytes > options.MaxTotalBytes-total {
			return ErrTranscriptLimit
		}
		total += operation.SizeBytes
	}
	if total != source.PlannedBytes {
		return ErrUnsafeInput
	}
	if planSHA256(source.MaterializationPreflightDocumentSHA256, source.SourceMaterializationPreflightSHA256, source.TargetRoot, source.Operations) != source.MaterializationPlanSHA256 {
		return ErrUnsafeInput
	}
	return nil
}

func validatePreflight(planBytes []byte, planDoc materializationplan.Plan, source executionpreflight.Result) error {
	if source.SchemaVersion != executionpreflight.SchemaVersion || source.Provider != planDoc.Provider || source.GameDomain != planDoc.GameDomain {
		return ErrInvalidInput
	}
	planDocumentSHA := sha256Upper(planBytes)
	if source.MaterializationPlanDocumentSHA256 != planDocumentSHA || source.SourceMaterializationPlanSHA256 != planDoc.MaterializationPlanSHA256 {
		return ErrInputBinding
	}
	if !validUpperHex64(source.DestinationAdmissionDocumentSHA256) || !validUpperHex64(source.SourceDestinationAdmissionSHA256) || !validUpperHex64(source.ExecutionPreflightSHA256) || !validDestinationID(source.DestinationID) {
		return ErrUnsafeInput
	}
	if source.VerifiedOperationCount != planDoc.PlannedOperationCount || source.VerifiedBytes != planDoc.PlannedBytes || !source.PlanAndAdmissionRevalidated || !source.AllSourceIdentitiesRechecked || !source.SourcePathResolutionValidated || !source.DestinationReadmitted || !source.DestinationRootAbsent || !source.PlanningOnly || !source.SourceFilesystemReadsMade || !source.DestinationFilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderApply || source.CloudAutomaticInvocation {
		return ErrUnsafeInput
	}
	expected := executionPreflightSHA256(planDocumentSHA, source.DestinationAdmissionDocumentSHA256, source.DestinationID, planDoc, source.SourceDestinationAdmissionSHA256)
	if expected != source.ExecutionPreflightSHA256 {
		return ErrPreflightIdentity
	}
	return nil
}

func validateDirectoryOrdering(intents []DirectoryIntent) error {
	seen := make(map[string]bool, len(intents))
	for _, intent := range intents {
		if intent.IntentType != IntentCreateDirectoryExclusive || !windowsSafeRelative(intent.RelativePath) || intent.Depth != strings.Count(intent.RelativePath, "/")+1 {
			return ErrTargetTopology
		}
		for parent := path.Dir(intent.RelativePath); parent != "."; parent = path.Dir(parent) {
			if !seen[strings.ToLower(parent)] {
				return ErrTargetTopology
			}
		}
		key := strings.ToLower(intent.RelativePath)
		if seen[key] {
			return ErrTargetTopology
		}
		seen[key] = true
	}
	return nil
}

func planSHA256(documentSHA256, sourcePreflightSHA256, targetRoot string, operations []materializationplan.Operation) string {
	hash := sha256.New()
	writeNULField(hash, documentSHA256)
	writeNULField(hash, sourcePreflightSHA256)
	writeNULField(hash, targetRoot)
	for _, operation := range operations {
		writeNULField(hash, operation.OperationType)
		writeNULField(hash, strings.ToLower(operation.TargetRelativePath))
		writeNULField(hash, operation.CandidateID)
		writeNULField(hash, operation.ArtifactKey)
		writeNULField(hash, operation.RelativePath)
		writeNULField(hash, strconv.FormatInt(operation.SizeBytes, 10))
		writeNULField(hash, operation.SHA256)
		writeNULField(hash, operation.ResolutionDecision)
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func executionPreflightSHA256(planDocumentSHA, admissionDocumentSHA, destinationID string, planDoc materializationplan.Plan, sourceAdmissionSHA string) string {
	hash := sha256.New()
	writeLengthField(hash, planDocumentSHA)
	writeLengthField(hash, admissionDocumentSHA)
	writeLengthField(hash, planDoc.MaterializationPlanSHA256)
	writeLengthField(hash, sourceAdmissionSHA)
	writeLengthField(hash, destinationID)
	writeLengthField(hash, strconv.Itoa(planDoc.PlannedOperationCount))
	writeLengthField(hash, strconv.FormatInt(planDoc.PlannedBytes, 10))
	for _, operation := range planDoc.Operations {
		writeLengthField(hash, strings.ToLower(operation.TargetRelativePath))
		writeLengthField(hash, operation.CandidateID)
		writeLengthField(hash, operation.ArtifactKey)
		writeLengthField(hash, operation.RelativePath)
		writeLengthField(hash, strconv.FormatInt(operation.SizeBytes, 10))
		writeLengthField(hash, operation.SHA256)
		writeLengthField(hash, operation.ResolutionDecision)
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func transcriptSHA256(planDocumentSHA, preflightDocumentSHA, sourcePlanSHA, sourcePreflightSHA, destinationID string, directories []DirectoryIntent, files []FileIntent) string {
	hash := sha256.New()
	writeLengthField(hash, planDocumentSHA)
	writeLengthField(hash, preflightDocumentSHA)
	writeLengthField(hash, sourcePlanSHA)
	writeLengthField(hash, sourcePreflightSHA)
	writeLengthField(hash, destinationID)
	for _, directory := range directories {
		writeLengthField(hash, directory.IntentType)
		writeLengthField(hash, strings.ToLower(directory.RelativePath))
		writeLengthField(hash, strconv.Itoa(directory.Depth))
	}
	for _, file := range files {
		writeLengthField(hash, file.IntentType)
		writeLengthField(hash, strings.ToLower(file.TargetRelativePath))
		writeLengthField(hash, file.CandidateID)
		writeLengthField(hash, file.ArtifactKey)
		writeLengthField(hash, file.RelativePath)
		writeLengthField(hash, strconv.FormatInt(file.SizeBytes, 10))
		writeLengthField(hash, file.SHA256)
		writeLengthField(hash, file.ResolutionDecision)
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func writeNULField(writer io.Writer, value string) {
	_, _ = io.WriteString(writer, value)
	_, _ = writer.Write([]byte{0})
}

func writeLengthField(writer io.Writer, value string) {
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
		if segment == "" || strings.HasSuffix(segment, ".") || strings.HasSuffix(segment, " ") || isWindowsReservedSegment(segment) {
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
	if base == "CON" || base == "PRN" || base == "AUX" || base == "NUL" {
		return true
	}
	if len(base) == 4 && (strings.HasPrefix(base, "COM") || strings.HasPrefix(base, "LPT")) && base[3] >= '1' && base[3] <= '9' {
		return true
	}
	return false
}
