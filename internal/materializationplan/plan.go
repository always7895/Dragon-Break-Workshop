package materializationplan

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"path"
	"strconv"
	"strings"
	"unicode/utf8"

	"skyrimmodops/supervisor/internal/layoutpreflight"
	"skyrimmodops/supervisor/internal/staticlayout"
)

const (
	SchemaVersion        = "modops.event114-immutable-materialization-plan.v1"
	OperationCopyNewFile = "copy_new_file"
)

var (
	ErrInvalidPreflight = errors.New("invalid Event113 materialization preflight")
	ErrUnsafePreflight  = errors.New("unsafe Event113 materialization preflight")
	ErrPlanningLimit    = errors.New("materialization planning limit exceeded")
)

type Options struct {
	MaxOperationCount int
	MaxFileBytes      int64
	MaxTotalBytes     int64
}

type Plan struct {
	SchemaVersion                          string      `json:"schema_version"`
	Provider                               string      `json:"provider"`
	GameDomain                             string      `json:"game_domain"`
	MaterializationPreflightDocumentSHA256 string      `json:"materialization_preflight_document_sha256"`
	SourceMaterializationPreflightSHA256   string      `json:"source_materialization_preflight_sha256"`
	TargetRoot                             string      `json:"target_root"`
	Operations                             []Operation `json:"operations"`
	PlannedOperationCount                  int         `json:"planned_operation_count"`
	PlannedBytes                           int64       `json:"planned_bytes"`
	MaterializationPlanSHA256              string      `json:"materialization_plan_sha256"`
	SourcePreflightRevalidated             bool        `json:"source_preflight_revalidated"`
	ExactOperationCoverage                 bool        `json:"exact_operation_coverage"`
	AllTargetPathsUnique                   bool        `json:"all_target_paths_unique"`
	OverwriteAuthorized                    bool        `json:"overwrite_authorized"`
	DestinationRootMustBeNew               bool        `json:"destination_root_must_be_new"`
	PlanningOnly                           bool        `json:"planning_only"`
	FilesystemReadsMade                    bool        `json:"filesystem_reads_made"`
	FilesystemWritesMade                   bool        `json:"filesystem_writes_made"`
	ProviderCallsMade                      bool        `json:"provider_calls_made"`
	NetworkCallsMade                       bool        `json:"network_calls_made"`
	Installation                           bool        `json:"installation_authorized"`
	FormalProfileWrite                     bool        `json:"formal_profile_write_authorized"`
	ModActivation                          bool        `json:"mod_activation_authorized"`
	LOOTApply                              bool        `json:"loot_apply_authorized"`
	LoadOrderApply                         bool        `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation               bool        `json:"cloud_automatic_invocation"`
}

type Operation struct {
	OperationType       string `json:"operation_type"`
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

func Build(preflightBytes []byte, options Options) (Plan, error) {
	if len(bytes.TrimSpace(preflightBytes)) == 0 {
		return Plan{}, ErrInvalidPreflight
	}
	if options.MaxOperationCount <= 0 || options.MaxFileBytes <= 0 || options.MaxTotalBytes <= 0 {
		return Plan{}, ErrPlanningLimit
	}

	var source layoutpreflight.Result
	if err := decodeStrict(preflightBytes, &source); err != nil {
		return Plan{}, err
	}
	if err := validatePreflight(source, options); err != nil {
		return Plan{}, err
	}

	operations := make([]Operation, 0, len(source.Placements))
	for _, placement := range source.Placements {
		operations = append(operations, Operation{
			OperationType:       OperationCopyNewFile,
			CandidateID:         placement.CandidateID,
			GameScopedID:        placement.GameScopedID,
			FileID:              placement.FileID,
			ArtifactKey:         placement.ArtifactKey,
			StagingRelativeRoot: placement.StagingRelativeRoot,
			RelativePath:        placement.RelativePath,
			SizeBytes:           placement.SizeBytes,
			SHA256:              placement.SHA256,
			Category:            placement.Category,
			HandlingClass:       placement.HandlingClass,
			TargetRelativePath:  placement.TargetRelativePath,
			SourceOverlapClass:  placement.SourceOverlapClass,
			ResolutionDecision:  placement.ResolutionDecision,
		})
	}

	docHash := sha256Upper(preflightBytes)
	plan := Plan{
		SchemaVersion:                          SchemaVersion,
		Provider:                               source.Provider,
		GameDomain:                             source.GameDomain,
		MaterializationPreflightDocumentSHA256: docHash,
		SourceMaterializationPreflightSHA256:   source.MaterializationPreflightSHA256,
		TargetRoot:                             source.TargetRoot,
		Operations:                             operations,
		PlannedOperationCount:                  len(operations),
		PlannedBytes:                           source.VerifiedBytes,
		SourcePreflightRevalidated:             true,
		ExactOperationCoverage:                 true,
		AllTargetPathsUnique:                   true,
		OverwriteAuthorized:                    false,
		DestinationRootMustBeNew:               true,
		PlanningOnly:                           true,
		FilesystemReadsMade:                    false,
		FilesystemWritesMade:                   false,
		ProviderCallsMade:                      false,
		NetworkCallsMade:                       false,
		Installation:                           false,
		FormalProfileWrite:                     false,
		ModActivation:                          false,
		LOOTApply:                              false,
		LoadOrderApply:                         false,
		CloudAutomaticInvocation:               false,
	}
	plan.MaterializationPlanSHA256 = planSHA256(docHash, source.MaterializationPreflightSHA256, source.TargetRoot, operations)
	return plan, nil
}

func validatePreflight(source layoutpreflight.Result, options Options) error {
	if source.SchemaVersion != layoutpreflight.SchemaVersion || source.Provider != "nexusmods" || !safeGameDomain(source.GameDomain) || source.TargetRoot != "Data" {
		return ErrInvalidPreflight
	}
	if !validUpperHex64(source.StaticLayoutResolutionDocumentSHA256) || !validUpperHex64(source.SourceStaticLayoutResolutionSHA256) || !validUpperHex64(source.MaterializationPreflightSHA256) {
		return ErrInvalidPreflight
	}
	if !source.AllSourceIdentitiesRechecked || !source.AllTargetPathsUnique || !source.SourcePathResolutionValidated || !source.SymlinksAndSpecialFilesRejected || !source.PlanningOnly || !source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderApply || source.CloudAutomaticInvocation {
		return ErrUnsafePreflight
	}
	if source.VerifiedPlacementCount < 0 || source.VerifiedBytes < 0 || source.VerifiedPlacementCount != len(source.Placements) {
		return ErrUnsafePreflight
	}
	if len(source.Placements) > options.MaxOperationCount {
		return ErrPlanningLimit
	}

	targetSeen := make(map[string]bool, len(source.Placements))
	sourceSeen := make(map[string]bool, len(source.Placements))
	var total int64
	lastOrder := ""
	for _, placement := range source.Placements {
		if strings.TrimSpace(placement.CandidateID) == "" || placement.GameScopedID <= 0 || placement.FileID <= 0 || !validUpperHex64(placement.ArtifactKey) || placement.StagingRelativeRoot != placement.ArtifactKey || !safeSlashRelative(placement.RelativePath) || placement.SizeBytes < 0 || !validUpperHex64(placement.SHA256) || strings.TrimSpace(placement.Category) == "" || strings.TrimSpace(placement.HandlingClass) == "" || !windowsSafeRelative(placement.TargetRelativePath) {
			return ErrUnsafePreflight
		}
		if placement.SizeBytes > options.MaxFileBytes {
			return ErrPlanningLimit
		}
		switch placement.SourceOverlapClass {
		case staticlayout.OverlapNone:
			if placement.ResolutionDecision != "direct" {
				return ErrUnsafePreflight
			}
		case staticlayout.OverlapIdentical:
			if placement.ResolutionDecision != "dedupe_identical" {
				return ErrUnsafePreflight
			}
		case staticlayout.OverlapConflict:
			if placement.ResolutionDecision != "select_member" {
				return ErrUnsafePreflight
			}
		default:
			return ErrUnsafePreflight
		}
		targetKey := strings.ToLower(placement.TargetRelativePath)
		if targetSeen[targetKey] {
			return fmt.Errorf("%w: duplicate target", ErrUnsafePreflight)
		}
		targetSeen[targetKey] = true
		sourceKey := placement.CandidateID + "\x00" + placement.ArtifactKey + "\x00" + placement.RelativePath
		if sourceSeen[sourceKey] {
			return fmt.Errorf("%w: duplicate source", ErrUnsafePreflight)
		}
		sourceSeen[sourceKey] = true
		orderKey := targetKey + "\x00" + placement.TargetRelativePath + "\x00" + placement.CandidateID + "\x00" + placement.RelativePath
		if lastOrder != "" && orderKey <= lastOrder {
			return fmt.Errorf("%w: nondeterministic placement order", ErrUnsafePreflight)
		}
		lastOrder = orderKey
		total += placement.SizeBytes
		if total > options.MaxTotalBytes {
			return ErrPlanningLimit
		}
	}
	if total != source.VerifiedBytes {
		return ErrUnsafePreflight
	}
	docHash := source.StaticLayoutResolutionDocumentSHA256
	if preflightSHA256(docHash, source.SourceStaticLayoutResolutionSHA256, source.Placements) != source.MaterializationPreflightSHA256 {
		return ErrUnsafePreflight
	}
	return nil
}

func preflightSHA256(documentSHA256, sourceResolutionSHA256 string, placements []layoutpreflight.PlacementSeal) string {
	hash := sha256.New()
	writeHashField(hash, documentSHA256)
	writeHashField(hash, sourceResolutionSHA256)
	for _, placement := range placements {
		writeHashField(hash, strings.ToLower(placement.TargetRelativePath))
		writeHashField(hash, placement.CandidateID)
		writeHashField(hash, placement.ArtifactKey)
		writeHashField(hash, placement.RelativePath)
		writeHashField(hash, strconv.FormatInt(placement.SizeBytes, 10))
		writeHashField(hash, placement.SHA256)
		writeHashField(hash, placement.ResolutionDecision)
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func planSHA256(documentSHA256, sourcePreflightSHA256, targetRoot string, operations []Operation) string {
	hash := sha256.New()
	writeHashField(hash, documentSHA256)
	writeHashField(hash, sourcePreflightSHA256)
	writeHashField(hash, targetRoot)
	for _, operation := range operations {
		writeHashField(hash, operation.OperationType)
		writeHashField(hash, strings.ToLower(operation.TargetRelativePath))
		writeHashField(hash, operation.CandidateID)
		writeHashField(hash, operation.ArtifactKey)
		writeHashField(hash, operation.RelativePath)
		writeHashField(hash, strconv.FormatInt(operation.SizeBytes, 10))
		writeHashField(hash, operation.SHA256)
		writeHashField(hash, operation.ResolutionDecision)
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func decodeStrict(data []byte, out any) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(out); err != nil {
		return ErrInvalidPreflight
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		return ErrInvalidPreflight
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

func writeHashField(hash io.Writer, value string) {
	_, _ = hash.Write([]byte(value))
	_, _ = hash.Write([]byte{0})
}

func sha256Upper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
