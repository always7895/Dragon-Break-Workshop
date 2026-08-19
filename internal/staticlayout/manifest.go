package staticlayout

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"path"
	"sort"
	"strings"
	"unicode/utf8"

	"skyrimmodops/supervisor/internal/contentdisposition"
	"skyrimmodops/supervisor/internal/payloadadmission"
	"skyrimmodops/supervisor/internal/stagedcontent"
)

const (
	SchemaVersion       = "modops.event111-reviewed-static-layout-manifest.v1"
	ReviewSchemaVersion = "modops.event111-static-layout-review.v1"

	DecisionBlocked = "blocked"
	DecisionMap     = "map"
	DecisionOmit    = "omit"

	OverlapNone      = "none"
	OverlapIdentical = "identical_overlap"
	OverlapConflict  = "content_conflict"
)

var (
	ErrInvalidAdmission = errors.New("invalid Event110 static payload admission")
	ErrUnsafeAdmission  = errors.New("unsafe Event110 static payload admission")
	ErrInvalidReview    = errors.New("invalid Event111 static layout review")
	ErrUnsafeReview     = errors.New("unsafe Event111 static layout review")
)

type ReviewDocument struct {
	SchemaVersion string         `json:"schema_version"`
	GameDomain    string         `json:"game_domain"`
	Records       []ReviewRecord `json:"records"`
}

type ReviewRecord struct {
	CandidateID        string `json:"candidate_id"`
	ArtifactKey        string `json:"artifact_key"`
	RelativePath       string `json:"relative_path"`
	SHA256             string `json:"sha256"`
	LayoutDecision     string `json:"layout_decision"`
	TargetRelativePath string `json:"target_relative_path"`
	ReviewRationale    string `json:"review_rationale"`
	ReviewComplete     bool   `json:"review_complete"`
}

type Result struct {
	SchemaVersion                   string           `json:"schema_version"`
	Provider                        string           `json:"provider"`
	GameDomain                      string           `json:"game_domain"`
	PayloadAdmissionDocumentSHA256  string           `json:"payload_admission_document_sha256"`
	SourcePayloadAdmissionSHA256    string           `json:"source_payload_admission_sha256"`
	LayoutReviewDocumentSHA256      string           `json:"layout_review_document_sha256"`
	TargetRoot                      string           `json:"target_root"`
	Entries                         []ArtifactLayout `json:"entries"`
	Overlaps                        []OverlapGroup   `json:"overlaps"`
	VerifiedFileCount               int              `json:"verified_file_count"`
	VerifiedBytes                   int64            `json:"verified_bytes"`
	EligibleSourceFileCount         int              `json:"eligible_source_file_count"`
	BlockedSourceFileCount          int              `json:"blocked_source_file_count"`
	MappedFileCount                 int              `json:"mapped_file_count"`
	OmittedFileCount                int              `json:"omitted_file_count"`
	OverlapTargetCount              int              `json:"overlap_target_count"`
	IdenticalOverlapTargetCount     int              `json:"identical_overlap_target_count"`
	ContentConflictTargetCount      int              `json:"content_conflict_target_count"`
	AllSourceFilesAccounted         bool             `json:"all_source_files_accounted"`
	AllEligibleFilesReviewed        bool             `json:"all_eligible_files_reviewed"`
	AllMappedTargetsConflictFree    bool             `json:"all_mapped_targets_conflict_free"`
	RawReviewRationaleSerialized    bool             `json:"raw_review_rationale_serialized"`
	StaticLayoutManifestSHA256      string           `json:"static_layout_manifest_sha256"`
	PlanningOnly                    bool             `json:"planning_only"`
	FilesystemReadsMade             bool             `json:"filesystem_reads_made"`
	FilesystemWritesMade            bool             `json:"filesystem_writes_made"`
	ProviderCallsMade               bool             `json:"provider_calls_made"`
	NetworkCallsMade                bool             `json:"network_calls_made"`
	Installation                    bool             `json:"installation_authorized"`
	FormalProfileWrite              bool             `json:"formal_profile_write_authorized"`
	ModActivation                   bool             `json:"mod_activation_authorized"`
	LOOTApply                       bool             `json:"loot_apply_authorized"`
	LoadOrderApply                  bool             `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation        bool             `json:"cloud_automatic_invocation"`
}

type ArtifactLayout struct {
	CandidateID         string       `json:"candidate_id"`
	GameScopedID        int64        `json:"game_scoped_id"`
	FileID              int64        `json:"file_id"`
	ArtifactKey         string       `json:"artifact_key"`
	StagingRelativeRoot string       `json:"staging_relative_root"`
	Files               []FileLayout `json:"files"`
}

type FileLayout struct {
	RelativePath               string `json:"relative_path"`
	SizeBytes                  int64  `json:"size_bytes"`
	SHA256                     string `json:"sha256"`
	Category                   string `json:"category"`
	HandlingClass              string `json:"handling_class"`
	SourceStaticLayoutEligible bool   `json:"source_static_layout_eligible"`
	LayoutDecision             string `json:"layout_decision"`
	TargetRelativePath         string `json:"target_relative_path"`
	OverlapClass               string `json:"overlap_class"`
}

type OverlapGroup struct {
	TargetRelativePath string          `json:"target_relative_path"`
	OverlapClass       string          `json:"overlap_class"`
	Members            []OverlapMember `json:"members"`
}

type OverlapMember struct {
	CandidateID  string `json:"candidate_id"`
	ArtifactKey  string `json:"artifact_key"`
	RelativePath string `json:"relative_path"`
	SizeBytes    int64  `json:"size_bytes"`
	SHA256       string `json:"sha256"`
}

type sourceStats struct {
	files             int
	bytes             int64
	eligibleFiles     int
	blockedFiles      int
	eligibleArtifacts int
	blockedArtifacts  int
}

type sourceFileRef struct {
	entryIndex int
	fileIndex  int
	file       payloadadmission.FileAdmission
	entry      payloadadmission.ArtifactAdmission
}

type mappedLocation struct {
	entryIndex int
	fileIndex  int
	target     string
	member     OverlapMember
}

func Build(admissionBytes, reviewBytes []byte) (Result, error) {
	var source payloadadmission.Result
	if err := decodeStrict(admissionBytes, &source, ErrInvalidAdmission); err != nil {
		return Result{}, err
	}
	stats, eligible, err := validateAdmission(source)
	if err != nil {
		return Result{}, err
	}

	var review ReviewDocument
	if err := decodeStrict(reviewBytes, &review, ErrInvalidReview); err != nil {
		return Result{}, err
	}
	if review.SchemaVersion != ReviewSchemaVersion || review.GameDomain != source.GameDomain || len(review.Records) == 0 {
		return Result{}, ErrInvalidReview
	}

	reviewByKey := make(map[string]ReviewRecord, len(review.Records))
	intraArtifactTargets := make(map[string]string)
	for _, record := range review.Records {
		key := reviewKey(record.CandidateID, record.ArtifactKey, record.RelativePath)
		if _, duplicate := reviewByKey[key]; duplicate {
			return Result{}, fmt.Errorf("%w: duplicate review record", ErrUnsafeReview)
		}
		sourceRef, ok := eligible[key]
		if !ok {
			return Result{}, fmt.Errorf("%w: review record does not identify an eligible Event110 file", ErrUnsafeReview)
		}
		if record.CandidateID != sourceRef.entry.CandidateID || record.ArtifactKey != sourceRef.entry.ArtifactKey || record.RelativePath != sourceRef.file.RelativePath || record.SHA256 != sourceRef.file.SHA256 {
			return Result{}, fmt.Errorf("%w: review identity drift", ErrUnsafeReview)
		}
		if !record.ReviewComplete || strings.TrimSpace(record.ReviewRationale) == "" {
			return Result{}, fmt.Errorf("%w: incomplete review record", ErrUnsafeReview)
		}
		switch record.LayoutDecision {
		case DecisionMap:
			if !windowsSafeRelative(record.TargetRelativePath) {
				return Result{}, fmt.Errorf("%w: unsafe target path", ErrUnsafeReview)
			}
			collisionKey := record.ArtifactKey + "\x00" + strings.ToLower(record.TargetRelativePath)
			if previous, exists := intraArtifactTargets[collisionKey]; exists && previous != record.RelativePath {
				return Result{}, fmt.Errorf("%w: intra-artifact case-insensitive target collision", ErrUnsafeReview)
			}
			intraArtifactTargets[collisionKey] = record.RelativePath
		case DecisionOmit:
			if record.TargetRelativePath != "" {
				return Result{}, fmt.Errorf("%w: omit decision carries target path", ErrUnsafeReview)
			}
		default:
			return Result{}, fmt.Errorf("%w: unsupported layout decision", ErrUnsafeReview)
		}
		reviewByKey[key] = record
	}
	if len(reviewByKey) != stats.eligibleFiles {
		return Result{}, fmt.Errorf("%w: eligible review coverage mismatch", ErrUnsafeReview)
	}
	for key := range eligible {
		if _, ok := reviewByKey[key]; !ok {
			return Result{}, fmt.Errorf("%w: missing eligible file review", ErrUnsafeReview)
		}
	}

	entries := make([]ArtifactLayout, 0, len(source.Entries))
	mappedByTarget := make(map[string][]mappedLocation)
	mappedCount := 0
	omittedCount := 0

	for entryIndex, sourceEntry := range source.Entries {
		files := make([]FileLayout, 0, len(sourceEntry.Files))
		for fileIndex, sourceFile := range sourceEntry.Files {
			layout := FileLayout{
				RelativePath:               sourceFile.RelativePath,
				SizeBytes:                  sourceFile.SizeBytes,
				SHA256:                     sourceFile.SHA256,
				Category:                   sourceFile.Category,
				HandlingClass:              sourceFile.HandlingClass,
				SourceStaticLayoutEligible: sourceFile.StaticLayoutEligible,
				LayoutDecision:             DecisionBlocked,
				TargetRelativePath:         "",
				OverlapClass:               OverlapNone,
			}
			if sourceFile.StaticLayoutEligible {
				record := reviewByKey[reviewKey(sourceEntry.CandidateID, sourceEntry.ArtifactKey, sourceFile.RelativePath)]
				layout.LayoutDecision = record.LayoutDecision
				layout.TargetRelativePath = record.TargetRelativePath
				if record.LayoutDecision == DecisionMap {
					mappedCount++
					key := strings.ToLower(record.TargetRelativePath)
					mappedByTarget[key] = append(mappedByTarget[key], mappedLocation{
						entryIndex: entryIndex,
						fileIndex:  fileIndex,
						target:     record.TargetRelativePath,
						member: OverlapMember{
							CandidateID:  sourceEntry.CandidateID,
							ArtifactKey:  sourceEntry.ArtifactKey,
							RelativePath: sourceFile.RelativePath,
							SizeBytes:    sourceFile.SizeBytes,
							SHA256:       sourceFile.SHA256,
						},
					})
				} else {
					omittedCount++
				}
			}
			files = append(files, layout)
		}
		entries = append(entries, ArtifactLayout{
			CandidateID:         sourceEntry.CandidateID,
			GameScopedID:        sourceEntry.GameScopedID,
			FileID:              sourceEntry.FileID,
			ArtifactKey:         sourceEntry.ArtifactKey,
			StagingRelativeRoot: sourceEntry.StagingRelativeRoot,
			Files:               files,
		})
	}

	overlaps := make([]OverlapGroup, 0)
	identicalCount := 0
	conflictCount := 0
	for _, locations := range mappedByTarget {
		if len(locations) < 2 {
			continue
		}
		class := OverlapIdentical
		first := locations[0].member
		for _, location := range locations[1:] {
			if location.member.SizeBytes != first.SizeBytes || location.member.SHA256 != first.SHA256 {
				class = OverlapConflict
				break
			}
		}
		if class == OverlapIdentical {
			identicalCount++
		} else {
			conflictCount++
		}
		members := make([]OverlapMember, 0, len(locations))
		target := locations[0].target
		for _, location := range locations {
			if location.target < target {
				target = location.target
			}
			entries[location.entryIndex].Files[location.fileIndex].OverlapClass = class
			members = append(members, location.member)
		}
		sort.Slice(members, func(i, j int) bool {
			if members[i].CandidateID != members[j].CandidateID {
				return members[i].CandidateID < members[j].CandidateID
			}
			if members[i].ArtifactKey != members[j].ArtifactKey {
				return members[i].ArtifactKey < members[j].ArtifactKey
			}
			return members[i].RelativePath < members[j].RelativePath
		})
		overlaps = append(overlaps, OverlapGroup{TargetRelativePath: target, OverlapClass: class, Members: members})
	}
	sort.Slice(overlaps, func(i, j int) bool {
		li := strings.ToLower(overlaps[i].TargetRelativePath)
		lj := strings.ToLower(overlaps[j].TargetRelativePath)
		if li != lj {
			return li < lj
		}
		return overlaps[i].TargetRelativePath < overlaps[j].TargetRelativePath
	})

	result := Result{
		SchemaVersion:                  SchemaVersion,
		Provider:                       source.Provider,
		GameDomain:                     source.GameDomain,
		PayloadAdmissionDocumentSHA256: sha256Upper(admissionBytes),
		SourcePayloadAdmissionSHA256:   source.PayloadAdmissionSHA256,
		LayoutReviewDocumentSHA256:     sha256Upper(reviewBytes),
		TargetRoot:                     "Data",
		Entries:                        entries,
		Overlaps:                       overlaps,
		VerifiedFileCount:              stats.files,
		VerifiedBytes:                  stats.bytes,
		EligibleSourceFileCount:        stats.eligibleFiles,
		BlockedSourceFileCount:         stats.blockedFiles,
		MappedFileCount:                mappedCount,
		OmittedFileCount:               omittedCount,
		OverlapTargetCount:             len(overlaps),
		IdenticalOverlapTargetCount:    identicalCount,
		ContentConflictTargetCount:     conflictCount,
		AllSourceFilesAccounted:        true,
		AllEligibleFilesReviewed:       true,
		AllMappedTargetsConflictFree:   conflictCount == 0,
		RawReviewRationaleSerialized:   false,
		PlanningOnly:                   true,
		FilesystemReadsMade:            true,
		FilesystemWritesMade:           false,
		ProviderCallsMade:              false,
		NetworkCallsMade:               false,
		Installation:                   false,
		FormalProfileWrite:             false,
		ModActivation:                  false,
		LOOTApply:                      false,
		LoadOrderApply:                 false,
		CloudAutomaticInvocation:       false,
	}
	result.StaticLayoutManifestSHA256 = manifestSHA256(result.Entries, result.Overlaps)
	return result, nil
}

func validateAdmission(source payloadadmission.Result) (sourceStats, map[string]sourceFileRef, error) {
	if source.SchemaVersion != payloadadmission.SchemaVersion || source.Provider != "nexusmods" || strings.TrimSpace(source.GameDomain) == "" || len(source.Entries) == 0 {
		return sourceStats{}, nil, ErrInvalidAdmission
	}
	if !validUpperHex64(source.ReviewedDispositionDocumentSHA256) || !validUpperHex64(source.SourceContentInventorySHA256) || !validUpperHex64(source.SourceReviewDocumentSHA256) || !validUpperHex64(source.PayloadAdmissionSHA256) {
		return sourceStats{}, nil, ErrInvalidAdmission
	}
	if !source.StaticLayoutPlanningOnly || !source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderApply || source.CloudAutomaticInvocation {
		return sourceStats{}, nil, ErrInvalidAdmission
	}

	stats := sourceStats{}
	eligible := make(map[string]sourceFileRef)
	candidateSeen := make(map[string]bool)
	artifactSeen := make(map[string]bool)
	lastEntryKey := ""
	for entryIndex, entry := range source.Entries {
		if strings.TrimSpace(entry.CandidateID) == "" || entry.GameScopedID <= 0 || entry.FileID <= 0 || !validUpperHex64(entry.ArtifactKey) || entry.StagingRelativeRoot != entry.ArtifactKey || len(entry.Files) == 0 {
			return sourceStats{}, nil, ErrUnsafeAdmission
		}
		if candidateSeen[entry.CandidateID] || artifactSeen[entry.ArtifactKey] {
			return sourceStats{}, nil, ErrUnsafeAdmission
		}
		candidateSeen[entry.CandidateID] = true
		artifactSeen[entry.ArtifactKey] = true
		entryKey := entry.CandidateID + "\x00" + fmt.Sprintf("%020d", entry.FileID)
		if lastEntryKey != "" && entryKey <= lastEntryKey {
			return sourceStats{}, nil, fmt.Errorf("%w: non-deterministic entry order", ErrUnsafeAdmission)
		}
		lastEntryKey = entryKey

		artifactEligible := true
		fileSeen := make(map[string]bool)
		lastPath := ""
		for fileIndex, file := range entry.Files {
			if !safeSlashRelative(file.RelativePath) || file.SizeBytes < 0 || !validUpperHex64(file.SHA256) || fileSeen[file.RelativePath] {
				return sourceStats{}, nil, ErrUnsafeAdmission
			}
			if lastPath != "" && file.RelativePath <= lastPath {
				return sourceStats{}, nil, fmt.Errorf("%w: non-deterministic file order", ErrUnsafeAdmission)
			}
			lastPath = file.RelativePath
			fileSeen[file.RelativePath] = true
			expectedHandling, expectedEligible, ok := expectedAdmission(file.Category, file.ReviewDecision)
			if !ok || file.HandlingClass != expectedHandling || file.StaticLayoutEligible != expectedEligible {
				return sourceStats{}, nil, ErrUnsafeAdmission
			}
			stats.files++
			stats.bytes += file.SizeBytes
			if file.StaticLayoutEligible {
				stats.eligibleFiles++
				key := reviewKey(entry.CandidateID, entry.ArtifactKey, file.RelativePath)
				eligible[key] = sourceFileRef{entryIndex: entryIndex, fileIndex: fileIndex, file: file, entry: entry}
			} else {
				stats.blockedFiles++
				artifactEligible = false
			}
		}
		if entry.StaticLayoutEligible != artifactEligible {
			return sourceStats{}, nil, ErrUnsafeAdmission
		}
		if artifactEligible {
			stats.eligibleArtifacts++
		} else {
			stats.blockedArtifacts++
		}
	}
	if stats.files != source.VerifiedFileCount || stats.bytes != source.VerifiedBytes || stats.eligibleFiles != source.StaticLayoutEligibleFileCount || stats.blockedFiles != source.BlockedFileCount || stats.eligibleArtifacts != source.StaticLayoutEligibleArtifactCount || stats.blockedArtifacts != source.BlockedArtifactCount || source.AllArtifactsStaticLayoutEligible != (stats.blockedArtifacts == 0) {
		return sourceStats{}, nil, ErrUnsafeAdmission
	}
	if admissionSHA256(source.Entries) != source.PayloadAdmissionSHA256 {
		return sourceStats{}, nil, fmt.Errorf("%w: payload admission identity mismatch", ErrUnsafeAdmission)
	}
	return stats, eligible, nil
}

func expectedAdmission(category, reviewDecision string) (string, bool, bool) {
	reviewRequired := false
	switch category {
	case stagedcontent.CategoryNativePE, stagedcontent.CategoryInstallerControl, stagedcontent.CategoryHostScript, stagedcontent.CategoryHostPackage, stagedcontent.CategoryUnknown:
		reviewRequired = true
	case stagedcontent.CategoryGamePlugin, stagedcontent.CategoryPapyrusScript, stagedcontent.CategoryGameArchive, stagedcontent.CategoryGameAsset, stagedcontent.CategoryConfigMetadata, stagedcontent.CategoryDocumentation:
	default:
		return "", false, false
	}
	if reviewRequired {
		if reviewDecision == contentdisposition.DecisionReject {
			return payloadadmission.HandlingRejectedReview, false, true
		}
		if reviewDecision != contentdisposition.DecisionApprove {
			return "", false, false
		}
	} else if reviewDecision != contentdisposition.DecisionNotRequired {
		return "", false, false
	}
	switch category {
	case stagedcontent.CategoryInstallerControl:
		return payloadadmission.HandlingInstallerInterpreterRequired, false, true
	case stagedcontent.CategoryHostScript, stagedcontent.CategoryHostPackage:
		return payloadadmission.HandlingHostExecutionUnsupported, false, true
	case stagedcontent.CategoryUnknown:
		return payloadadmission.HandlingUnknownUnsupported, false, true
	case stagedcontent.CategoryNativePE:
		return payloadadmission.HandlingNativePEReviewed, true, true
	default:
		return payloadadmission.HandlingStaticData, true, true
	}
}

func reviewKey(candidateID, artifactKey, relativePath string) string {
	return candidateID + "\x00" + artifactKey + "\x00" + relativePath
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

func decodeStrict(data []byte, target any, base error) error {
	if len(bytes.TrimSpace(data)) == 0 {
		return base
	}
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		return fmt.Errorf("%w: %v", base, err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		return base
	}
	return nil
}

func admissionSHA256(entries []payloadadmission.ArtifactAdmission) string {
	hash := sha256.New()
	for _, entry := range entries {
		_, _ = hash.Write([]byte(entry.CandidateID))
		_, _ = hash.Write([]byte{0})
		_, _ = hash.Write([]byte(entry.ArtifactKey))
		_, _ = hash.Write([]byte{0})
		for _, file := range entry.Files {
			_, _ = hash.Write([]byte(file.RelativePath))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(file.SHA256))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(file.Category))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(file.ReviewDecision))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(file.HandlingClass))
			_, _ = hash.Write([]byte{0})
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func manifestSHA256(entries []ArtifactLayout, overlaps []OverlapGroup) string {
	hash := sha256.New()
	for _, entry := range entries {
		_, _ = hash.Write([]byte(entry.CandidateID))
		_, _ = hash.Write([]byte{0})
		_, _ = hash.Write([]byte(entry.ArtifactKey))
		_, _ = hash.Write([]byte{0})
		for _, file := range entry.Files {
			_, _ = hash.Write([]byte(file.RelativePath))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(file.SHA256))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(file.HandlingClass))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(file.LayoutDecision))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(file.TargetRelativePath))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(file.OverlapClass))
			_, _ = hash.Write([]byte{0})
		}
	}
	for _, overlap := range overlaps {
		_, _ = hash.Write([]byte(strings.ToLower(overlap.TargetRelativePath)))
		_, _ = hash.Write([]byte{0})
		_, _ = hash.Write([]byte(overlap.OverlapClass))
		_, _ = hash.Write([]byte{0})
		for _, member := range overlap.Members {
			_, _ = hash.Write([]byte(member.CandidateID))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(member.ArtifactKey))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(member.RelativePath))
			_, _ = hash.Write([]byte{0})
			_, _ = hash.Write([]byte(member.SHA256))
			_, _ = hash.Write([]byte{0})
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func sha256Upper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
