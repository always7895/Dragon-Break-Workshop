package layoutresolution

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

	"skyrimmodops/supervisor/internal/payloadadmission"
	"skyrimmodops/supervisor/internal/stagedcontent"
	"skyrimmodops/supervisor/internal/staticlayout"
)

const (
	SchemaVersion       = "modops.event112-reviewed-static-layout-resolution.v1"
	ReviewSchemaVersion = "modops.event112-static-layout-resolution-review.v1"

	DecisionDirect          = "direct"
	DecisionDedupeIdentical = "dedupe_identical"
	DecisionSelectMember    = "select_member"
	DecisionBlockTarget     = "block_target"
)

var (
	ErrInvalidManifest = errors.New("invalid Event111 reviewed static layout manifest")
	ErrUnsafeManifest  = errors.New("unsafe Event111 reviewed static layout manifest")
	ErrInvalidReview   = errors.New("invalid Event112 static layout resolution review")
	ErrUnsafeReview    = errors.New("unsafe Event112 static layout resolution review")
)

type ReviewDocument struct {
	SchemaVersion string         `json:"schema_version"`
	GameDomain    string         `json:"game_domain"`
	Records       []ReviewRecord `json:"records"`
}

type ReviewRecord struct {
	TargetRelativePath   string `json:"target_relative_path"`
	OverlapClass         string `json:"overlap_class"`
	ResolutionDecision   string `json:"resolution_decision"`
	SelectedCandidateID  string `json:"selected_candidate_id"`
	SelectedArtifactKey  string `json:"selected_artifact_key"`
	SelectedRelativePath string `json:"selected_relative_path"`
	SelectedSHA256       string `json:"selected_sha256"`
	ReviewRationale      string `json:"review_rationale"`
	ReviewComplete       bool   `json:"review_complete"`
}

type Result struct {
	SchemaVersion                      string       `json:"schema_version"`
	Provider                           string       `json:"provider"`
	GameDomain                         string       `json:"game_domain"`
	StaticLayoutManifestDocumentSHA256 string       `json:"static_layout_manifest_document_sha256"`
	SourceStaticLayoutManifestSHA256   string       `json:"source_static_layout_manifest_sha256"`
	ResolutionReviewDocumentSHA256     string       `json:"resolution_review_document_sha256"`
	TargetRoot                         string       `json:"target_root"`
	Placements                         []Placement  `json:"placements"`
	Resolutions                        []Resolution `json:"resolutions"`
	SourceVerifiedFileCount            int          `json:"source_verified_file_count"`
	SourceVerifiedBytes                int64        `json:"source_verified_bytes"`
	SourceMappedFileCount              int          `json:"source_mapped_file_count"`
	SourceOmittedFileCount             int          `json:"source_omitted_file_count"`
	SourceBlockedFileCount             int          `json:"source_blocked_file_count"`
	SourceOverlapTargetCount           int          `json:"source_overlap_target_count"`
	DirectPlacementCount               int          `json:"direct_placement_count"`
	ResolvedOverlapTargetCount         int          `json:"resolved_overlap_target_count"`
	BlockedOverlapTargetCount          int          `json:"blocked_overlap_target_count"`
	ResolvedPlacementCount             int          `json:"resolved_placement_count"`
	SuppressedOverlapMemberCount       int          `json:"suppressed_overlap_member_count"`
	AllOverlapTargetsReviewed          bool         `json:"all_overlap_targets_reviewed"`
	AllResolvedTargetsUnique           bool         `json:"all_resolved_targets_unique"`
	OverwriteAuthorized                bool         `json:"overwrite_authorized"`
	RawReviewRationaleSerialized       bool         `json:"raw_review_rationale_serialized"`
	StaticLayoutResolutionSHA256       string       `json:"static_layout_resolution_sha256"`
	PlanningOnly                       bool         `json:"planning_only"`
	FilesystemReadsMade                bool         `json:"filesystem_reads_made"`
	FilesystemWritesMade               bool         `json:"filesystem_writes_made"`
	ProviderCallsMade                  bool         `json:"provider_calls_made"`
	NetworkCallsMade                   bool         `json:"network_calls_made"`
	Installation                       bool         `json:"installation_authorized"`
	FormalProfileWrite                 bool         `json:"formal_profile_write_authorized"`
	ModActivation                      bool         `json:"mod_activation_authorized"`
	LOOTApply                          bool         `json:"loot_apply_authorized"`
	LoadOrderApply                     bool         `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation           bool         `json:"cloud_automatic_invocation"`
}

type Placement struct {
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

type Resolution struct {
	TargetRelativePath   string `json:"target_relative_path"`
	OverlapClass         string `json:"overlap_class"`
	ResolutionDecision   string `json:"resolution_decision"`
	SelectedCandidateID  string `json:"selected_candidate_id"`
	SelectedArtifactKey  string `json:"selected_artifact_key"`
	SelectedRelativePath string `json:"selected_relative_path"`
	SelectedSHA256       string `json:"selected_sha256"`
	MemberCount          int    `json:"member_count"`
}

type sourceStats struct {
	files          int
	bytes          int64
	eligibleFiles  int
	blockedFiles   int
	mappedFiles    int
	omittedFiles   int
	identicalCount int
	conflictCount  int
}

type mappedRef struct {
	entry staticlayout.ArtifactLayout
	file  staticlayout.FileLayout
}

func Resolve(manifestBytes, reviewBytes []byte) (Result, error) {
	var source staticlayout.Result
	if err := decodeStrict(manifestBytes, &source, ErrInvalidManifest); err != nil {
		return Result{}, err
	}
	stats, targetMembers, memberIndex, overlaps, err := validateManifest(source)
	if err != nil {
		return Result{}, err
	}

	var review ReviewDocument
	if err := decodeStrict(reviewBytes, &review, ErrInvalidReview); err != nil {
		return Result{}, err
	}
	if review.SchemaVersion != ReviewSchemaVersion || review.GameDomain != source.GameDomain {
		return Result{}, ErrInvalidReview
	}

	reviewByTarget := make(map[string]ReviewRecord, len(review.Records))
	overlapByTarget := make(map[string]staticlayout.OverlapGroup, len(overlaps))
	for _, group := range overlaps {
		overlapByTarget[strings.ToLower(group.TargetRelativePath)] = group
	}
	for _, record := range review.Records {
		key := strings.ToLower(record.TargetRelativePath)
		if _, duplicate := reviewByTarget[key]; duplicate {
			return Result{}, fmt.Errorf("%w: duplicate target review", ErrUnsafeReview)
		}
		group, ok := overlapByTarget[key]
		if !ok || record.TargetRelativePath != group.TargetRelativePath || record.OverlapClass != group.OverlapClass {
			return Result{}, fmt.Errorf("%w: overlap review identity drift", ErrUnsafeReview)
		}
		if !record.ReviewComplete || strings.TrimSpace(record.ReviewRationale) == "" {
			return Result{}, fmt.Errorf("%w: incomplete overlap review", ErrUnsafeReview)
		}
		switch record.ResolutionDecision {
		case DecisionBlockTarget:
			if record.SelectedCandidateID != "" || record.SelectedArtifactKey != "" || record.SelectedRelativePath != "" || record.SelectedSHA256 != "" {
				return Result{}, fmt.Errorf("%w: blocked target carries selected member", ErrUnsafeReview)
			}
		case DecisionDedupeIdentical:
			if group.OverlapClass != staticlayout.OverlapIdentical {
				return Result{}, fmt.Errorf("%w: dedupe requires identical overlap", ErrUnsafeReview)
			}
			if !reviewSelectsMember(record, group) {
				return Result{}, fmt.Errorf("%w: selected identical member mismatch", ErrUnsafeReview)
			}
		case DecisionSelectMember:
			if group.OverlapClass != staticlayout.OverlapConflict {
				return Result{}, fmt.Errorf("%w: select_member requires content conflict", ErrUnsafeReview)
			}
			if !reviewSelectsMember(record, group) {
				return Result{}, fmt.Errorf("%w: selected conflict member mismatch", ErrUnsafeReview)
			}
		default:
			return Result{}, fmt.Errorf("%w: unsupported resolution decision", ErrUnsafeReview)
		}
		reviewByTarget[key] = record
	}
	if len(reviewByTarget) != len(overlaps) {
		return Result{}, fmt.Errorf("%w: overlap review coverage mismatch", ErrUnsafeReview)
	}
	for key := range overlapByTarget {
		if _, ok := reviewByTarget[key]; !ok {
			return Result{}, fmt.Errorf("%w: missing overlap review", ErrUnsafeReview)
		}
	}

	placements := make([]Placement, 0, stats.mappedFiles)
	directCount := 0
	resolvedOverlapCount := 0
	blockedOverlapCount := 0
	suppressedMembers := 0

	for key, members := range targetMembers {
		if len(members) != 1 {
			continue
		}
		member := members[0]
		placements = append(placements, placementFrom(member, staticlayout.OverlapNone, DecisionDirect))
		directCount++
		_ = key
	}

	resolutions := make([]Resolution, 0, len(overlaps))
	for _, group := range overlaps {
		record := reviewByTarget[strings.ToLower(group.TargetRelativePath)]
		resolution := Resolution{
			TargetRelativePath: group.TargetRelativePath,
			OverlapClass:       group.OverlapClass,
			ResolutionDecision: record.ResolutionDecision,
			MemberCount:        len(group.Members),
		}
		if record.ResolutionDecision == DecisionBlockTarget {
			blockedOverlapCount++
			suppressedMembers += len(group.Members)
		} else {
			selectedKey := memberKey(record.SelectedCandidateID, record.SelectedArtifactKey, record.SelectedRelativePath)
			selected, ok := memberIndex[selectedKey]
			if !ok || selected.file.SHA256 != record.SelectedSHA256 {
				return Result{}, fmt.Errorf("%w: selected member unavailable", ErrUnsafeReview)
			}
			placements = append(placements, placementFrom(selected, group.OverlapClass, record.ResolutionDecision))
			resolution.SelectedCandidateID = record.SelectedCandidateID
			resolution.SelectedArtifactKey = record.SelectedArtifactKey
			resolution.SelectedRelativePath = record.SelectedRelativePath
			resolution.SelectedSHA256 = record.SelectedSHA256
			resolvedOverlapCount++
			suppressedMembers += len(group.Members) - 1
		}
		resolutions = append(resolutions, resolution)
	}

	sort.Slice(placements, func(i, j int) bool {
		li := strings.ToLower(placements[i].TargetRelativePath)
		lj := strings.ToLower(placements[j].TargetRelativePath)
		if li != lj {
			return li < lj
		}
		if placements[i].TargetRelativePath != placements[j].TargetRelativePath {
			return placements[i].TargetRelativePath < placements[j].TargetRelativePath
		}
		if placements[i].CandidateID != placements[j].CandidateID {
			return placements[i].CandidateID < placements[j].CandidateID
		}
		return placements[i].RelativePath < placements[j].RelativePath
	})

	seenTargets := make(map[string]bool, len(placements))
	for _, placement := range placements {
		key := strings.ToLower(placement.TargetRelativePath)
		if seenTargets[key] {
			return Result{}, fmt.Errorf("%w: resolved target collision", ErrUnsafeReview)
		}
		seenTargets[key] = true
	}

	result := Result{
		SchemaVersion:                      SchemaVersion,
		Provider:                           source.Provider,
		GameDomain:                         source.GameDomain,
		StaticLayoutManifestDocumentSHA256: sha256Upper(manifestBytes),
		SourceStaticLayoutManifestSHA256:   source.StaticLayoutManifestSHA256,
		ResolutionReviewDocumentSHA256:     sha256Upper(reviewBytes),
		TargetRoot:                         "Data",
		Placements:                         placements,
		Resolutions:                        resolutions,
		SourceVerifiedFileCount:            stats.files,
		SourceVerifiedBytes:                stats.bytes,
		SourceMappedFileCount:              stats.mappedFiles,
		SourceOmittedFileCount:             stats.omittedFiles,
		SourceBlockedFileCount:             stats.blockedFiles,
		SourceOverlapTargetCount:           len(overlaps),
		DirectPlacementCount:               directCount,
		ResolvedOverlapTargetCount:         resolvedOverlapCount,
		BlockedOverlapTargetCount:          blockedOverlapCount,
		ResolvedPlacementCount:             len(placements),
		SuppressedOverlapMemberCount:       suppressedMembers,
		AllOverlapTargetsReviewed:          true,
		AllResolvedTargetsUnique:           true,
		OverwriteAuthorized:                false,
		RawReviewRationaleSerialized:       false,
		PlanningOnly:                       true,
		FilesystemReadsMade:                true,
		FilesystemWritesMade:               false,
		ProviderCallsMade:                  false,
		NetworkCallsMade:                   false,
		Installation:                       false,
		FormalProfileWrite:                 false,
		ModActivation:                      false,
		LOOTApply:                          false,
		LoadOrderApply:                     false,
		CloudAutomaticInvocation:           false,
	}
	result.StaticLayoutResolutionSHA256 = resolutionSHA256(result.Placements, result.Resolutions)
	return result, nil
}

func validateManifest(source staticlayout.Result) (sourceStats, map[string][]mappedRef, map[string]mappedRef, []staticlayout.OverlapGroup, error) {
	if source.SchemaVersion != staticlayout.SchemaVersion || source.Provider != "nexusmods" || strings.TrimSpace(source.GameDomain) == "" || source.TargetRoot != "Data" || len(source.Entries) == 0 {
		return sourceStats{}, nil, nil, nil, ErrInvalidManifest
	}
	if !validUpperHex64(source.PayloadAdmissionDocumentSHA256) || !validUpperHex64(source.SourcePayloadAdmissionSHA256) || !validUpperHex64(source.LayoutReviewDocumentSHA256) || !validUpperHex64(source.StaticLayoutManifestSHA256) {
		return sourceStats{}, nil, nil, nil, ErrInvalidManifest
	}
	if !source.AllSourceFilesAccounted || !source.AllEligibleFilesReviewed || source.RawReviewRationaleSerialized || !source.PlanningOnly || !source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderApply || source.CloudAutomaticInvocation {
		return sourceStats{}, nil, nil, nil, ErrUnsafeManifest
	}

	stats := sourceStats{}
	targetMembers := make(map[string][]mappedRef)
	memberIndex := make(map[string]mappedRef)
	candidateSeen := make(map[string]bool)
	artifactSeen := make(map[string]bool)
	lastEntryKey := ""

	for _, entry := range source.Entries {
		if strings.TrimSpace(entry.CandidateID) == "" || entry.GameScopedID <= 0 || entry.FileID <= 0 || !validUpperHex64(entry.ArtifactKey) || entry.StagingRelativeRoot != entry.ArtifactKey || len(entry.Files) == 0 {
			return sourceStats{}, nil, nil, nil, ErrUnsafeManifest
		}
		if candidateSeen[entry.CandidateID] || artifactSeen[entry.ArtifactKey] {
			return sourceStats{}, nil, nil, nil, ErrUnsafeManifest
		}
		candidateSeen[entry.CandidateID] = true
		artifactSeen[entry.ArtifactKey] = true
		entryKey := entry.CandidateID + "\x00" + fmt.Sprintf("%020d", entry.FileID)
		if lastEntryKey != "" && entryKey <= lastEntryKey {
			return sourceStats{}, nil, nil, nil, fmt.Errorf("%w: non-deterministic entry order", ErrUnsafeManifest)
		}
		lastEntryKey = entryKey

		fileSeen := make(map[string]bool)
		lastPath := ""
		for _, file := range entry.Files {
			if !safeSlashRelative(file.RelativePath) || file.SizeBytes < 0 || !validUpperHex64(file.SHA256) || strings.TrimSpace(file.Category) == "" || strings.TrimSpace(file.HandlingClass) == "" || fileSeen[file.RelativePath] {
				return sourceStats{}, nil, nil, nil, ErrUnsafeManifest
			}
			if !validCategoryHandling(file.Category, file.HandlingClass, file.SourceStaticLayoutEligible) {
				return sourceStats{}, nil, nil, nil, fmt.Errorf("%w: category/handling mismatch", ErrUnsafeManifest)
			}
			if lastPath != "" && file.RelativePath <= lastPath {
				return sourceStats{}, nil, nil, nil, fmt.Errorf("%w: non-deterministic file order", ErrUnsafeManifest)
			}
			lastPath = file.RelativePath
			fileSeen[file.RelativePath] = true
			stats.files++
			stats.bytes += file.SizeBytes
			key := memberKey(entry.CandidateID, entry.ArtifactKey, file.RelativePath)
			if _, duplicate := memberIndex[key]; duplicate {
				return sourceStats{}, nil, nil, nil, ErrUnsafeManifest
			}
			memberIndex[key] = mappedRef{entry: entry, file: file}

			switch file.LayoutDecision {
			case staticlayout.DecisionBlocked:
				if file.SourceStaticLayoutEligible || file.TargetRelativePath != "" || file.OverlapClass != staticlayout.OverlapNone {
					return sourceStats{}, nil, nil, nil, ErrUnsafeManifest
				}
				stats.blockedFiles++
			case staticlayout.DecisionOmit:
				if !file.SourceStaticLayoutEligible || file.TargetRelativePath != "" || file.OverlapClass != staticlayout.OverlapNone {
					return sourceStats{}, nil, nil, nil, ErrUnsafeManifest
				}
				stats.eligibleFiles++
				stats.omittedFiles++
			case staticlayout.DecisionMap:
				if !file.SourceStaticLayoutEligible || !windowsSafeRelative(file.TargetRelativePath) {
					return sourceStats{}, nil, nil, nil, ErrUnsafeManifest
				}
				stats.eligibleFiles++
				stats.mappedFiles++
				targetKey := strings.ToLower(file.TargetRelativePath)
				targetMembers[targetKey] = append(targetMembers[targetKey], mappedRef{entry: entry, file: file})
			default:
				return sourceStats{}, nil, nil, nil, ErrUnsafeManifest
			}
		}
	}

	reconstructed := make([]staticlayout.OverlapGroup, 0)
	for _, members := range targetMembers {
		if len(members) == 1 {
			if members[0].file.OverlapClass != staticlayout.OverlapNone {
				return sourceStats{}, nil, nil, nil, ErrUnsafeManifest
			}
			continue
		}
		class := staticlayout.OverlapIdentical
		first := members[0].file
		for _, member := range members[1:] {
			if member.file.SizeBytes != first.SizeBytes || member.file.SHA256 != first.SHA256 {
				class = staticlayout.OverlapConflict
				break
			}
		}
		target := members[0].file.TargetRelativePath
		groupMembers := make([]staticlayout.OverlapMember, 0, len(members))
		for _, member := range members {
			if member.file.OverlapClass != class {
				return sourceStats{}, nil, nil, nil, ErrUnsafeManifest
			}
			if member.file.TargetRelativePath < target {
				target = member.file.TargetRelativePath
			}
			groupMembers = append(groupMembers, staticlayout.OverlapMember{
				CandidateID:  member.entry.CandidateID,
				ArtifactKey:  member.entry.ArtifactKey,
				RelativePath: member.file.RelativePath,
				SizeBytes:    member.file.SizeBytes,
				SHA256:       member.file.SHA256,
			})
		}
		sort.Slice(groupMembers, func(i, j int) bool {
			if groupMembers[i].CandidateID != groupMembers[j].CandidateID {
				return groupMembers[i].CandidateID < groupMembers[j].CandidateID
			}
			if groupMembers[i].ArtifactKey != groupMembers[j].ArtifactKey {
				return groupMembers[i].ArtifactKey < groupMembers[j].ArtifactKey
			}
			return groupMembers[i].RelativePath < groupMembers[j].RelativePath
		})
		if class == staticlayout.OverlapIdentical {
			stats.identicalCount++
		} else {
			stats.conflictCount++
		}
		reconstructed = append(reconstructed, staticlayout.OverlapGroup{TargetRelativePath: target, OverlapClass: class, Members: groupMembers})
	}
	sort.Slice(reconstructed, func(i, j int) bool {
		li := strings.ToLower(reconstructed[i].TargetRelativePath)
		lj := strings.ToLower(reconstructed[j].TargetRelativePath)
		if li != lj {
			return li < lj
		}
		return reconstructed[i].TargetRelativePath < reconstructed[j].TargetRelativePath
	})

	if stats.files != source.VerifiedFileCount || stats.bytes != source.VerifiedBytes || stats.eligibleFiles != source.EligibleSourceFileCount || stats.blockedFiles != source.BlockedSourceFileCount || stats.mappedFiles != source.MappedFileCount || stats.omittedFiles != source.OmittedFileCount || len(reconstructed) != source.OverlapTargetCount || stats.identicalCount != source.IdenticalOverlapTargetCount || stats.conflictCount != source.ContentConflictTargetCount || source.AllMappedTargetsConflictFree != (stats.conflictCount == 0) {
		return sourceStats{}, nil, nil, nil, ErrUnsafeManifest
	}
	if len(reconstructed) != len(source.Overlaps) {
		return sourceStats{}, nil, nil, nil, ErrUnsafeManifest
	}
	for i := range reconstructed {
		if !sameOverlap(reconstructed[i], source.Overlaps[i]) {
			return sourceStats{}, nil, nil, nil, fmt.Errorf("%w: overlap evidence mismatch", ErrUnsafeManifest)
		}
	}
	if manifestSHA256(source.Entries, source.Overlaps) != source.StaticLayoutManifestSHA256 {
		return sourceStats{}, nil, nil, nil, fmt.Errorf("%w: static layout identity mismatch", ErrUnsafeManifest)
	}
	return stats, targetMembers, memberIndex, reconstructed, nil
}

func validCategoryHandling(category, handling string, eligible bool) bool {
	switch category {
	case stagedcontent.CategoryGamePlugin, stagedcontent.CategoryPapyrusScript, stagedcontent.CategoryGameArchive, stagedcontent.CategoryGameAsset, stagedcontent.CategoryConfigMetadata, stagedcontent.CategoryDocumentation:
		return handling == payloadadmission.HandlingStaticData && eligible
	case stagedcontent.CategoryNativePE:
		return (handling == payloadadmission.HandlingNativePEReviewed && eligible) || (handling == payloadadmission.HandlingRejectedReview && !eligible)
	case stagedcontent.CategoryInstallerControl:
		return (handling == payloadadmission.HandlingInstallerInterpreterRequired && !eligible) || (handling == payloadadmission.HandlingRejectedReview && !eligible)
	case stagedcontent.CategoryHostScript, stagedcontent.CategoryHostPackage:
		return (handling == payloadadmission.HandlingHostExecutionUnsupported && !eligible) || (handling == payloadadmission.HandlingRejectedReview && !eligible)
	case stagedcontent.CategoryUnknown:
		return (handling == payloadadmission.HandlingUnknownUnsupported && !eligible) || (handling == payloadadmission.HandlingRejectedReview && !eligible)
	default:
		return false
	}
}

func reviewSelectsMember(record ReviewRecord, group staticlayout.OverlapGroup) bool {
	if strings.TrimSpace(record.SelectedCandidateID) == "" || !validUpperHex64(record.SelectedArtifactKey) || !safeSlashRelative(record.SelectedRelativePath) || !validUpperHex64(record.SelectedSHA256) {
		return false
	}
	for _, member := range group.Members {
		if member.CandidateID == record.SelectedCandidateID && member.ArtifactKey == record.SelectedArtifactKey && member.RelativePath == record.SelectedRelativePath && member.SHA256 == record.SelectedSHA256 {
			return true
		}
	}
	return false
}

func placementFrom(member mappedRef, overlapClass, decision string) Placement {
	return Placement{
		CandidateID:         member.entry.CandidateID,
		GameScopedID:        member.entry.GameScopedID,
		FileID:              member.entry.FileID,
		ArtifactKey:         member.entry.ArtifactKey,
		StagingRelativeRoot: member.entry.StagingRelativeRoot,
		RelativePath:        member.file.RelativePath,
		SizeBytes:           member.file.SizeBytes,
		SHA256:              member.file.SHA256,
		Category:            member.file.Category,
		HandlingClass:       member.file.HandlingClass,
		TargetRelativePath:  member.file.TargetRelativePath,
		SourceOverlapClass:  overlapClass,
		ResolutionDecision:  decision,
	}
}

func sameOverlap(a, b staticlayout.OverlapGroup) bool {
	if a.TargetRelativePath != b.TargetRelativePath || a.OverlapClass != b.OverlapClass || len(a.Members) != len(b.Members) {
		return false
	}
	for i := range a.Members {
		if a.Members[i] != b.Members[i] {
			return false
		}
	}
	return true
}

func memberKey(candidateID, artifactKey, relativePath string) string {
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

func manifestSHA256(entries []staticlayout.ArtifactLayout, overlaps []staticlayout.OverlapGroup) string {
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

func resolutionSHA256(placements []Placement, resolutions []Resolution) string {
	hash := sha256.New()
	for _, placement := range placements {
		_, _ = hash.Write([]byte(strings.ToLower(placement.TargetRelativePath)))
		_, _ = hash.Write([]byte{0})
		_, _ = hash.Write([]byte(placement.CandidateID))
		_, _ = hash.Write([]byte{0})
		_, _ = hash.Write([]byte(placement.ArtifactKey))
		_, _ = hash.Write([]byte{0})
		_, _ = hash.Write([]byte(placement.RelativePath))
		_, _ = hash.Write([]byte{0})
		_, _ = hash.Write([]byte(placement.SHA256))
		_, _ = hash.Write([]byte{0})
		_, _ = hash.Write([]byte(placement.ResolutionDecision))
		_, _ = hash.Write([]byte{0})
	}
	for _, resolution := range resolutions {
		_, _ = hash.Write([]byte(strings.ToLower(resolution.TargetRelativePath)))
		_, _ = hash.Write([]byte{0})
		_, _ = hash.Write([]byte(resolution.OverlapClass))
		_, _ = hash.Write([]byte{0})
		_, _ = hash.Write([]byte(resolution.ResolutionDecision))
		_, _ = hash.Write([]byte{0})
		_, _ = hash.Write([]byte(resolution.SelectedCandidateID))
		_, _ = hash.Write([]byte{0})
		_, _ = hash.Write([]byte(resolution.SelectedArtifactKey))
		_, _ = hash.Write([]byte{0})
		_, _ = hash.Write([]byte(resolution.SelectedRelativePath))
		_, _ = hash.Write([]byte{0})
		_, _ = hash.Write([]byte(resolution.SelectedSHA256))
		_, _ = hash.Write([]byte{0})
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func sha256Upper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
