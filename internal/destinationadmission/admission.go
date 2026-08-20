package destinationadmission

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

	"skyrimmodops/supervisor/internal/materializationplan"
	"skyrimmodops/supervisor/internal/staticlayout"
)

const SchemaVersion = "modops.event115-read-only-destination-admission.v1"

var (
	ErrInvalidPlan       = errors.New("invalid Event114 materialization plan")
	ErrUnsafePlan        = errors.New("unsafe Event114 materialization plan")
	ErrAdmissionLimit    = errors.New("destination admission limit exceeded")
	ErrDestinationExists = errors.New("destination root already exists")
	ErrDestinationUnsafe = errors.New("unsafe destination root or parent")
)

type Options struct {
	DestinationRoot   string
	MaxOperationCount int
	MaxFileBytes      int64
	MaxTotalBytes     int64
}

type Result struct {
	SchemaVersion                     string `json:"schema_version"`
	Provider                          string `json:"provider"`
	GameDomain                        string `json:"game_domain"`
	MaterializationPlanDocumentSHA256 string `json:"materialization_plan_document_sha256"`
	SourceMaterializationPlanSHA256   string `json:"source_materialization_plan_sha256"`
	TargetRoot                        string `json:"target_root"`
	PlannedOperationCount             int    `json:"planned_operation_count"`
	PlannedBytes                      int64  `json:"planned_bytes"`
	DestinationRootAbsent             bool   `json:"destination_root_absent"`
	DestinationParentExists           bool   `json:"destination_parent_exists"`
	DestinationParentDirectory        bool   `json:"destination_parent_directory"`
	DestinationParentUnredirected     bool   `json:"destination_parent_unredirected"`
	PlanRevalidated                   bool   `json:"plan_revalidated"`
	DestinationAdmissionSHA256        string `json:"destination_admission_sha256"`
	PlanningOnly                      bool   `json:"planning_only"`
	SourceFilesystemAccessed          bool   `json:"source_filesystem_accessed"`
	DestinationFilesystemReadsMade    bool   `json:"destination_filesystem_reads_made"`
	FilesystemWritesMade              bool   `json:"filesystem_writes_made"`
	ProviderCallsMade                 bool   `json:"provider_calls_made"`
	NetworkCallsMade                  bool   `json:"network_calls_made"`
	Installation                      bool   `json:"installation_authorized"`
	FormalProfileWrite                bool   `json:"formal_profile_write_authorized"`
	ModActivation                     bool   `json:"mod_activation_authorized"`
	LOOTApply                         bool   `json:"loot_apply_authorized"`
	LoadOrderApply                    bool   `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation          bool   `json:"cloud_automatic_invocation"`
}

func Inspect(planBytes []byte, options Options) (Result, error) {
	if len(bytes.TrimSpace(planBytes)) == 0 || strings.TrimSpace(options.DestinationRoot) == "" {
		return Result{}, ErrInvalidPlan
	}
	if options.MaxOperationCount <= 0 || options.MaxFileBytes <= 0 || options.MaxTotalBytes <= 0 {
		return Result{}, ErrAdmissionLimit
	}

	var source materializationplan.Plan
	if err := decodeStrict(planBytes, &source); err != nil {
		return Result{}, err
	}
	if err := validatePlan(source, options); err != nil {
		return Result{}, err
	}
	if err := validateDestination(options.DestinationRoot); err != nil {
		return Result{}, err
	}

	documentSHA := sha256Upper(planBytes)
	return Result{
		SchemaVersion:                     SchemaVersion,
		Provider:                          source.Provider,
		GameDomain:                        source.GameDomain,
		MaterializationPlanDocumentSHA256: documentSHA,
		SourceMaterializationPlanSHA256:   source.MaterializationPlanSHA256,
		TargetRoot:                        source.TargetRoot,
		PlannedOperationCount:             source.PlannedOperationCount,
		PlannedBytes:                      source.PlannedBytes,
		DestinationRootAbsent:             true,
		DestinationParentExists:           true,
		DestinationParentDirectory:        true,
		DestinationParentUnredirected:     true,
		PlanRevalidated:                   true,
		DestinationAdmissionSHA256:        admissionSHA256(documentSHA, source),
		PlanningOnly:                      true,
		SourceFilesystemAccessed:          false,
		DestinationFilesystemReadsMade:    true,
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
		return ErrInvalidPlan
	}
	if !validUpperHex64(source.MaterializationPreflightDocumentSHA256) ||
		!validUpperHex64(source.SourceMaterializationPreflightSHA256) ||
		!validUpperHex64(source.MaterializationPlanSHA256) {
		return ErrInvalidPlan
	}
	if !source.SourcePreflightRevalidated || !source.ExactOperationCoverage || !source.AllTargetPathsUnique ||
		source.OverwriteAuthorized || !source.DestinationRootMustBeNew || !source.PlanningOnly ||
		source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade ||
		source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply ||
		source.LoadOrderApply || source.CloudAutomaticInvocation {
		return ErrUnsafePlan
	}
	if source.PlannedOperationCount < 0 || source.PlannedBytes < 0 ||
		source.PlannedOperationCount != len(source.Operations) {
		return ErrUnsafePlan
	}
	if len(source.Operations) > options.MaxOperationCount || source.PlannedBytes > options.MaxTotalBytes {
		return ErrAdmissionLimit
	}

	targetSeen := make(map[string]bool, len(source.Operations))
	requiredDirs := make(map[string]bool, len(source.Operations))
	sourceSeen := make(map[string]bool, len(source.Operations))
	var total int64
	lastOrder := ""
	for _, operation := range source.Operations {
		if operation.OperationType != materializationplan.OperationCopyNewFile ||
			strings.TrimSpace(operation.CandidateID) == "" ||
			operation.GameScopedID <= 0 || operation.FileID <= 0 ||
			!validUpperHex64(operation.ArtifactKey) ||
			operation.StagingRelativeRoot != operation.ArtifactKey ||
			!safeSlashRelative(operation.RelativePath) ||
			operation.SizeBytes < 0 ||
			!validUpperHex64(operation.SHA256) ||
			strings.TrimSpace(operation.Category) == "" ||
			strings.TrimSpace(operation.HandlingClass) == "" ||
			!windowsSafeRelative(operation.TargetRelativePath) {
			return ErrUnsafePlan
		}
		if operation.SizeBytes > options.MaxFileBytes {
			return ErrAdmissionLimit
		}
		switch operation.SourceOverlapClass {
		case staticlayout.OverlapNone:
			if operation.ResolutionDecision != "direct" {
				return ErrUnsafePlan
			}
		case staticlayout.OverlapIdentical:
			if operation.ResolutionDecision != "dedupe_identical" {
				return ErrUnsafePlan
			}
		case staticlayout.OverlapConflict:
			if operation.ResolutionDecision != "select_member" {
				return ErrUnsafePlan
			}
		default:
			return ErrUnsafePlan
		}

		targetKey := strings.ToLower(operation.TargetRelativePath)
		if targetSeen[targetKey] {
			return fmt.Errorf("%w: duplicate target", ErrUnsafePlan)
		}
		if requiredDirs[targetKey] {
			return fmt.Errorf("%w: target file conflicts with required directory", ErrUnsafePlan)
		}
		for ancestor := path.Dir(targetKey); ancestor != "."; ancestor = path.Dir(ancestor) {
			if targetSeen[ancestor] {
				return fmt.Errorf("%w: target directory conflicts with planned file", ErrUnsafePlan)
			}
			requiredDirs[ancestor] = true
		}
		targetSeen[targetKey] = true
		sourceKey := operation.CandidateID + "\x00" + operation.ArtifactKey + "\x00" + operation.RelativePath
		if sourceSeen[sourceKey] {
			return fmt.Errorf("%w: duplicate source", ErrUnsafePlan)
		}
		sourceSeen[sourceKey] = true
		orderKey := targetKey + "\x00" + operation.TargetRelativePath + "\x00" + operation.CandidateID + "\x00" + operation.RelativePath
		if lastOrder != "" && orderKey <= lastOrder {
			return fmt.Errorf("%w: nondeterministic operation order", ErrUnsafePlan)
		}
		lastOrder = orderKey
		if operation.SizeBytes > options.MaxTotalBytes-total {
			return ErrAdmissionLimit
		}
		total += operation.SizeBytes
		if total > options.MaxTotalBytes {
			return ErrAdmissionLimit
		}
	}
	if total != source.PlannedBytes {
		return ErrUnsafePlan
	}
	if planSHA256(source.MaterializationPreflightDocumentSHA256, source.SourceMaterializationPreflightSHA256, source.TargetRoot, source.Operations) != source.MaterializationPlanSHA256 {
		return ErrUnsafePlan
	}
	return nil
}

func validateDestination(destinationRoot string) error {
	if explicitWindowsNamespaceUnsafe(destinationRoot) || hasDotPathSegment(destinationRoot) || !filepath.IsAbs(destinationRoot) {
		return ErrDestinationUnsafe
	}
	rawRoot := strings.TrimRight(destinationRoot, `/\`)
	if rawRoot == "" {
		return ErrDestinationUnsafe
	}
	rawLeaf := rawRoot
	if separator := strings.LastIndexAny(rawRoot, `/\`); separator >= 0 {
		rawLeaf = rawRoot[separator+1:]
	}
	if !windowsSafeRelative(rawLeaf) {
		return ErrDestinationUnsafe
	}

	root, err := filepath.Abs(destinationRoot)
	if err != nil {
		return ErrDestinationUnsafe
	}
	root = filepath.Clean(root)
	if root == filepath.Dir(root) || !windowsSafeRelative(filepath.Base(root)) {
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
	if err := requireNoSymlinkAncestors(parent); err != nil {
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

func explicitWindowsNamespaceUnsafe(value string) bool {
	normalized := strings.ReplaceAll(value, "/", `\`)
	lower := strings.ToLower(normalized)
	return strings.HasPrefix(normalized, `\\`) ||
		strings.HasPrefix(lower, `\??\`) ||
		strings.HasPrefix(lower, `\device\`)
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

func requireNoSymlinkAncestors(value string) error {
	current := filepath.Clean(value)
	for {
		info, err := os.Lstat(current)
		if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
			return ErrDestinationUnsafe
		}
		next := filepath.Dir(current)
		if next == current {
			return nil
		}
		current = next
	}
}

func planSHA256(documentSHA256, sourcePreflightSHA256, targetRoot string, operations []materializationplan.Operation) string {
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

func admissionSHA256(documentSHA256 string, source materializationplan.Plan) string {
	hash := sha256.New()
	writeHashField(hash, documentSHA256)
	writeHashField(hash, source.MaterializationPlanSHA256)
	writeHashField(hash, source.TargetRoot)
	writeHashField(hash, strconv.Itoa(source.PlannedOperationCount))
	writeHashField(hash, strconv.FormatInt(source.PlannedBytes, 10))
	writeHashField(hash, "destination_root_absent=true")
	writeHashField(hash, "destination_parent_unredirected=true")
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func decodeStrict(data []byte, out any) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(out); err != nil {
		return ErrInvalidPlan
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		return ErrInvalidPlan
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
	if value == "" || strings.Contains(value, "\\") || strings.Contains(value, ":") ||
		strings.HasPrefix(value, "/") || path.Clean(value) != value || value == "." {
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
	if base == "CON" || base == "PRN" || base == "AUX" || base == "NUL" {
		return true
	}
	if len(base) == 4 && (strings.HasPrefix(base, "COM") || strings.HasPrefix(base, "LPT")) &&
		base[3] >= '1' && base[3] <= '9' {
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
