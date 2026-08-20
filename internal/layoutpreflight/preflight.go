package layoutpreflight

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
	"runtime"
	"strconv"
	"strings"
	"unicode/utf8"

	"skyrimmodops/supervisor/internal/layoutresolution"
	"skyrimmodops/supervisor/internal/staticlayout"
)

const SchemaVersion = "modops.event113-read-only-materialization-preflight.v1"

var (
	ErrInvalidResolution    = errors.New("invalid Event112 static layout resolution")
	ErrUnsafeResolution     = errors.New("unsafe Event112 static layout resolution")
	ErrStagingIdentityDrift = errors.New("selected staged source identity drift")
	ErrStagingPathRedirect  = errors.New("selected staged source path redirected")
	ErrVerificationLimit    = errors.New("materialization preflight verification limit exceeded")
)

type Options struct {
	StagingRoot       string
	MaxPlacementCount int
	MaxFileBytes      int64
	MaxTotalBytes     int64
}

type Result struct {
	SchemaVersion                        string          `json:"schema_version"`
	Provider                             string          `json:"provider"`
	GameDomain                           string          `json:"game_domain"`
	StaticLayoutResolutionDocumentSHA256 string          `json:"static_layout_resolution_document_sha256"`
	SourceStaticLayoutResolutionSHA256   string          `json:"source_static_layout_resolution_sha256"`
	TargetRoot                           string          `json:"target_root"`
	Placements                           []PlacementSeal `json:"placements"`
	VerifiedPlacementCount               int             `json:"verified_placement_count"`
	VerifiedBytes                        int64           `json:"verified_bytes"`
	MaterializationPreflightSHA256       string          `json:"materialization_preflight_sha256"`
	AllSourceIdentitiesRechecked         bool            `json:"all_source_identities_rechecked"`
	AllTargetPathsUnique                 bool            `json:"all_target_paths_unique"`
	SourcePathResolutionValidated        bool            `json:"source_path_resolution_validated"`
	SymlinksAndSpecialFilesRejected      bool            `json:"symlinks_and_special_files_rejected"`
	PlanningOnly                         bool            `json:"planning_only"`
	FilesystemReadsMade                  bool            `json:"filesystem_reads_made"`
	FilesystemWritesMade                 bool            `json:"filesystem_writes_made"`
	ProviderCallsMade                    bool            `json:"provider_calls_made"`
	NetworkCallsMade                     bool            `json:"network_calls_made"`
	Installation                         bool            `json:"installation_authorized"`
	FormalProfileWrite                   bool            `json:"formal_profile_write_authorized"`
	ModActivation                        bool            `json:"mod_activation_authorized"`
	LOOTApply                            bool            `json:"loot_apply_authorized"`
	LoadOrderApply                       bool            `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation             bool            `json:"cloud_automatic_invocation"`
}

type PlacementSeal struct {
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

func Verify(resolutionBytes []byte, options Options) (Result, error) {
	if len(bytes.TrimSpace(resolutionBytes)) == 0 || strings.TrimSpace(options.StagingRoot) == "" {
		return Result{}, ErrInvalidResolution
	}
	if options.MaxPlacementCount <= 0 || options.MaxFileBytes <= 0 || options.MaxTotalBytes <= 0 {
		return Result{}, ErrVerificationLimit
	}

	var source layoutresolution.Result
	if err := decodeStrict(resolutionBytes, &source); err != nil {
		return Result{}, err
	}
	if err := validateResolution(source, options); err != nil {
		return Result{}, err
	}

	root, err := filepath.Abs(options.StagingRoot)
	if err != nil {
		return Result{}, ErrStagingPathRedirect
	}
	root = filepath.Clean(root)
	rootInfo, err := os.Lstat(root)
	if err != nil || !rootInfo.IsDir() || rootInfo.Mode()&os.ModeSymlink != 0 {
		return Result{}, ErrStagingPathRedirect
	}
	if err := requireStablePath(root); err != nil {
		return Result{}, err
	}

	placements := make([]PlacementSeal, 0, len(source.Placements))
	var verifiedBytes int64
	for _, placement := range source.Placements {
		info, full, err := selectedRegularFile(root, placement)
		if err != nil {
			return Result{}, err
		}
		if info.Size() != placement.SizeBytes || info.Size() > options.MaxFileBytes {
			return Result{}, fmt.Errorf("%w: %s", ErrStagingIdentityDrift, placement.RelativePath)
		}
		verifiedBytes += info.Size()
		if verifiedBytes > options.MaxTotalBytes {
			return Result{}, ErrVerificationLimit
		}
		digest, err := fileSHA256(full)
		if err != nil || digest != placement.SHA256 {
			return Result{}, fmt.Errorf("%w: %s", ErrStagingIdentityDrift, placement.RelativePath)
		}
		placements = append(placements, PlacementSeal{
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

	docHash := sha256Upper(resolutionBytes)
	result := Result{
		SchemaVersion:                        SchemaVersion,
		Provider:                             source.Provider,
		GameDomain:                           source.GameDomain,
		StaticLayoutResolutionDocumentSHA256: docHash,
		SourceStaticLayoutResolutionSHA256:   source.StaticLayoutResolutionSHA256,
		TargetRoot:                           source.TargetRoot,
		Placements:                           placements,
		VerifiedPlacementCount:               len(placements),
		VerifiedBytes:                        verifiedBytes,
		AllSourceIdentitiesRechecked:         true,
		AllTargetPathsUnique:                 true,
		SourcePathResolutionValidated:        true,
		SymlinksAndSpecialFilesRejected:      true,
		PlanningOnly:                         true,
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
	}
	result.MaterializationPreflightSHA256 = preflightSHA256(docHash, source.StaticLayoutResolutionSHA256, placements)
	return result, nil
}

func validateResolution(source layoutresolution.Result, options Options) error {
	if source.SchemaVersion != layoutresolution.SchemaVersion || source.Provider != "nexusmods" || strings.TrimSpace(source.GameDomain) == "" || source.TargetRoot != "Data" {
		return ErrInvalidResolution
	}
	if !validUpperHex64(source.StaticLayoutManifestDocumentSHA256) || !validUpperHex64(source.SourceStaticLayoutManifestSHA256) || !validUpperHex64(source.ResolutionReviewDocumentSHA256) || !validUpperHex64(source.StaticLayoutResolutionSHA256) {
		return ErrInvalidResolution
	}
	if !source.AllOverlapTargetsReviewed || !source.AllResolvedTargetsUnique || source.OverwriteAuthorized || source.RawReviewRationaleSerialized || !source.PlanningOnly || !source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderApply || source.CloudAutomaticInvocation {
		return ErrUnsafeResolution
	}
	counts := []int{
		source.SourceVerifiedFileCount,
		source.SourceMappedFileCount,
		source.SourceOmittedFileCount,
		source.SourceBlockedFileCount,
		source.SourceOverlapTargetCount,
		source.DirectPlacementCount,
		source.ResolvedOverlapTargetCount,
		source.BlockedOverlapTargetCount,
		source.ResolvedPlacementCount,
		source.SuppressedOverlapMemberCount,
	}
	for _, count := range counts {
		if count < 0 {
			return ErrUnsafeResolution
		}
	}
	if source.SourceVerifiedBytes < 0 || source.ResolvedPlacementCount != len(source.Placements) || len(source.Placements) > options.MaxPlacementCount || len(source.Resolutions) != source.SourceOverlapTargetCount {
		return ErrUnsafeResolution
	}
	if source.DirectPlacementCount+source.ResolvedOverlapTargetCount != source.ResolvedPlacementCount || source.ResolvedOverlapTargetCount+source.BlockedOverlapTargetCount != source.SourceOverlapTargetCount {
		return ErrUnsafeResolution
	}
	if source.DirectPlacementCount+source.ResolvedOverlapTargetCount+source.SuppressedOverlapMemberCount != source.SourceMappedFileCount {
		return ErrUnsafeResolution
	}
	if source.SourceMappedFileCount+source.SourceOmittedFileCount+source.SourceBlockedFileCount != source.SourceVerifiedFileCount {
		return ErrUnsafeResolution
	}

	placementByTarget := make(map[string]layoutresolution.Placement, len(source.Placements))
	placementSourceSeen := make(map[string]bool, len(source.Placements))
	var expectedBytes int64
	lastPlacementOrder := ""
	for _, placement := range source.Placements {
		if strings.TrimSpace(placement.CandidateID) == "" || placement.GameScopedID <= 0 || placement.FileID <= 0 || !validUpperHex64(placement.ArtifactKey) || placement.StagingRelativeRoot != placement.ArtifactKey || !safeSlashRelative(placement.RelativePath) || placement.SizeBytes < 0 || placement.SizeBytes > options.MaxFileBytes || !validUpperHex64(placement.SHA256) || strings.TrimSpace(placement.Category) == "" || strings.TrimSpace(placement.HandlingClass) == "" || !windowsSafeRelative(placement.TargetRelativePath) {
			return ErrUnsafeResolution
		}
		switch placement.ResolutionDecision {
		case layoutresolution.DecisionDirect:
			if placement.SourceOverlapClass != staticlayout.OverlapNone {
				return ErrUnsafeResolution
			}
		case layoutresolution.DecisionDedupeIdentical:
			if placement.SourceOverlapClass != staticlayout.OverlapIdentical {
				return ErrUnsafeResolution
			}
		case layoutresolution.DecisionSelectMember:
			if placement.SourceOverlapClass != staticlayout.OverlapConflict {
				return ErrUnsafeResolution
			}
		default:
			return ErrUnsafeResolution
		}
		targetKey := strings.ToLower(placement.TargetRelativePath)
		if _, duplicate := placementByTarget[targetKey]; duplicate {
			return ErrUnsafeResolution
		}
		placementByTarget[targetKey] = placement
		sourceKey := placement.CandidateID + "\x00" + placement.ArtifactKey + "\x00" + placement.RelativePath
		if placementSourceSeen[sourceKey] {
			return ErrUnsafeResolution
		}
		placementSourceSeen[sourceKey] = true
		orderKey := targetKey + "\x00" + placement.TargetRelativePath + "\x00" + placement.CandidateID + "\x00" + placement.RelativePath
		if lastPlacementOrder != "" && orderKey <= lastPlacementOrder {
			return ErrUnsafeResolution
		}
		lastPlacementOrder = orderKey
		expectedBytes += placement.SizeBytes
		if expectedBytes > options.MaxTotalBytes {
			return ErrVerificationLimit
		}
	}

	resolvedCount := 0
	blockedCount := 0
	suppressedCount := 0
	resolutionByTarget := make(map[string]layoutresolution.Resolution, len(source.Resolutions))
	lastResolutionOrder := ""
	for _, resolution := range source.Resolutions {
		if !windowsSafeRelative(resolution.TargetRelativePath) || (resolution.OverlapClass != staticlayout.OverlapIdentical && resolution.OverlapClass != staticlayout.OverlapConflict) || resolution.MemberCount < 2 {
			return ErrUnsafeResolution
		}
		key := strings.ToLower(resolution.TargetRelativePath)
		if _, duplicate := resolutionByTarget[key]; duplicate {
			return ErrUnsafeResolution
		}
		orderKey := key + "\x00" + resolution.TargetRelativePath
		if lastResolutionOrder != "" && orderKey <= lastResolutionOrder {
			return ErrUnsafeResolution
		}
		lastResolutionOrder = orderKey
		resolutionByTarget[key] = resolution
		placement, hasPlacement := placementByTarget[key]
		switch resolution.ResolutionDecision {
		case layoutresolution.DecisionBlockTarget:
			if resolution.SelectedCandidateID != "" || resolution.SelectedArtifactKey != "" || resolution.SelectedRelativePath != "" || resolution.SelectedSHA256 != "" || hasPlacement {
				return ErrUnsafeResolution
			}
			blockedCount++
			suppressedCount += resolution.MemberCount
		case layoutresolution.DecisionDedupeIdentical:
			if resolution.OverlapClass != staticlayout.OverlapIdentical || !resolutionMatchesPlacement(resolution, placement, hasPlacement) {
				return ErrUnsafeResolution
			}
			resolvedCount++
			suppressedCount += resolution.MemberCount - 1
		case layoutresolution.DecisionSelectMember:
			if resolution.OverlapClass != staticlayout.OverlapConflict || !resolutionMatchesPlacement(resolution, placement, hasPlacement) {
				return ErrUnsafeResolution
			}
			resolvedCount++
			suppressedCount += resolution.MemberCount - 1
		default:
			return ErrUnsafeResolution
		}
	}
	for target, placement := range placementByTarget {
		if placement.SourceOverlapClass == staticlayout.OverlapNone {
			continue
		}
		if _, ok := resolutionByTarget[target]; !ok {
			return ErrUnsafeResolution
		}
	}
	if resolvedCount != source.ResolvedOverlapTargetCount || blockedCount != source.BlockedOverlapTargetCount || suppressedCount != source.SuppressedOverlapMemberCount {
		return ErrUnsafeResolution
	}
	if resolutionSHA256(source.Placements, source.Resolutions) != source.StaticLayoutResolutionSHA256 {
		return ErrUnsafeResolution
	}
	return nil
}

func resolutionMatchesPlacement(resolution layoutresolution.Resolution, placement layoutresolution.Placement, ok bool) bool {
	if !ok || strings.TrimSpace(resolution.SelectedCandidateID) == "" || !validUpperHex64(resolution.SelectedArtifactKey) || !safeSlashRelative(resolution.SelectedRelativePath) || !validUpperHex64(resolution.SelectedSHA256) {
		return false
	}
	return resolution.SelectedCandidateID == placement.CandidateID &&
		resolution.SelectedArtifactKey == placement.ArtifactKey &&
		resolution.SelectedRelativePath == placement.RelativePath &&
		resolution.SelectedSHA256 == placement.SHA256 &&
		resolution.ResolutionDecision == placement.ResolutionDecision &&
		resolution.OverlapClass == placement.SourceOverlapClass
}

func selectedRegularFile(root string, placement layoutresolution.Placement) (os.FileInfo, string, error) {
	relSlash := path.Join(placement.ArtifactKey, placement.RelativePath)
	if !safeSlashRelative(relSlash) {
		return nil, "", ErrStagingPathRedirect
	}
	full := filepath.Clean(filepath.Join(root, filepath.FromSlash(relSlash)))
	rel, err := filepath.Rel(root, full)
	if err != nil || filepath.IsAbs(rel) || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) {
		return nil, "", ErrStagingPathRedirect
	}
	current := root
	parts := strings.Split(filepath.FromSlash(relSlash), string(filepath.Separator))
	for i, part := range parts {
		if part == "" || part == "." || part == ".." {
			return nil, "", ErrStagingPathRedirect
		}
		current = filepath.Join(current, part)
		info, err := os.Lstat(current)
		if err != nil {
			return nil, "", fmt.Errorf("%w: %s", ErrStagingIdentityDrift, placement.RelativePath)
		}
		if info.Mode()&os.ModeSymlink != 0 {
			return nil, "", ErrStagingPathRedirect
		}
		if err := requireStablePath(current); err != nil {
			return nil, "", err
		}
		if i < len(parts)-1 {
			if !info.IsDir() {
				return nil, "", ErrStagingPathRedirect
			}
			continue
		}
		if !info.Mode().IsRegular() {
			return nil, "", ErrStagingPathRedirect
		}
		return info, current, nil
	}
	return nil, "", ErrStagingPathRedirect
}

func requireStablePath(value string) error {
	originalInfo, err := os.Lstat(value)
	if err != nil || originalInfo.Mode()&os.ModeSymlink != 0 {
		return ErrStagingPathRedirect
	}
	resolved, err := filepath.EvalSymlinks(value)
	if err != nil {
		return ErrStagingPathRedirect
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(originalInfo, resolvedInfo) {
		return ErrStagingPathRedirect
	}
	return nil
}

func samePath(a, b string) bool {
	a = filepath.Clean(a)
	b = filepath.Clean(b)
	if runtime.GOOS == "windows" {
		return strings.EqualFold(a, b)
	}
	return a == b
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

func decodeStrict(data []byte, target *layoutresolution.Result) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		return ErrInvalidResolution
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		return ErrInvalidResolution
	}
	return nil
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
		if strings.TrimSpace(segment) != segment || strings.HasSuffix(segment, ".") || strings.HasSuffix(segment, " ") || windowsReservedSegment(segment) {
			return false
		}
		for _, r := range segment {
			if r < 0x20 || strings.ContainsRune(`<>"|?*`, r) {
				return false
			}
		}
	}
	return true
}

func windowsReservedSegment(segment string) bool {
	base := segment
	if dot := strings.IndexByte(base, '.'); dot >= 0 {
		base = base[:dot]
	}
	base = strings.ToUpper(base)
	switch base {
	case "CON", "PRN", "AUX", "NUL":
		return true
	}
	return len(base) == 4 && (strings.HasPrefix(base, "COM") || strings.HasPrefix(base, "LPT")) && base[3] >= '1' && base[3] <= '9'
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

func resolutionSHA256(placements []layoutresolution.Placement, resolutions []layoutresolution.Resolution) string {
	hash := sha256.New()
	for _, placement := range placements {
		writeHashField(hash, strings.ToLower(placement.TargetRelativePath))
		writeHashField(hash, placement.CandidateID)
		writeHashField(hash, placement.ArtifactKey)
		writeHashField(hash, placement.RelativePath)
		writeHashField(hash, placement.SHA256)
		writeHashField(hash, placement.ResolutionDecision)
	}
	for _, resolution := range resolutions {
		writeHashField(hash, strings.ToLower(resolution.TargetRelativePath))
		writeHashField(hash, resolution.OverlapClass)
		writeHashField(hash, resolution.ResolutionDecision)
		writeHashField(hash, resolution.SelectedCandidateID)
		writeHashField(hash, resolution.SelectedArtifactKey)
		writeHashField(hash, resolution.SelectedRelativePath)
		writeHashField(hash, resolution.SelectedSHA256)
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func preflightSHA256(documentSHA256, sourceResolutionSHA256 string, placements []PlacementSeal) string {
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

func writeHashField(hash io.Writer, value string) {
	_, _ = hash.Write([]byte(value))
	_, _ = hash.Write([]byte{0})
}

func sha256Upper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
