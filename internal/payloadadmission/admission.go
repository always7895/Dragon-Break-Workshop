package payloadadmission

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

	"skyrimmodops/supervisor/internal/contentdisposition"
	"skyrimmodops/supervisor/internal/stagedcontent"
)

const (
	SchemaVersion = "modops.event110-static-payload-admission.v1"

	HandlingStaticData                   = "static_data"
	HandlingNativePEReviewed             = "native_pe_reviewed"
	HandlingInstallerInterpreterRequired = "installer_interpreter_required"
	HandlingHostExecutionUnsupported     = "host_execution_unsupported"
	HandlingUnknownUnsupported           = "unknown_unsupported"
	HandlingRejectedReview               = "rejected_review"
)

var (
	ErrInvalidDisposition = errors.New("invalid Event109 reviewed content disposition")
	ErrUnsafeDisposition  = errors.New("unsafe Event109 reviewed content disposition")
)

type Result struct {
	SchemaVersion                     string              `json:"schema_version"`
	Provider                          string              `json:"provider"`
	GameDomain                        string              `json:"game_domain"`
	ReviewedDispositionDocumentSHA256 string              `json:"reviewed_disposition_document_sha256"`
	SourceContentInventorySHA256      string              `json:"source_content_inventory_sha256"`
	SourceReviewDocumentSHA256        string              `json:"source_review_document_sha256"`
	Entries                           []ArtifactAdmission `json:"entries"`
	VerifiedFileCount                 int                 `json:"verified_file_count"`
	VerifiedBytes                     int64               `json:"verified_bytes"`
	StaticLayoutEligibleFileCount     int                 `json:"static_layout_eligible_file_count"`
	BlockedFileCount                  int                 `json:"blocked_file_count"`
	StaticLayoutEligibleArtifactCount int                 `json:"static_layout_eligible_artifact_count"`
	BlockedArtifactCount              int                 `json:"blocked_artifact_count"`
	AllArtifactsStaticLayoutEligible  bool                `json:"all_artifacts_static_layout_eligible"`
	PayloadAdmissionSHA256            string              `json:"payload_admission_sha256"`
	StaticLayoutPlanningOnly          bool                `json:"static_layout_planning_only"`
	FilesystemReadsMade               bool                `json:"filesystem_reads_made"`
	FilesystemWritesMade              bool                `json:"filesystem_writes_made"`
	ProviderCallsMade                 bool                `json:"provider_calls_made"`
	NetworkCallsMade                  bool                `json:"network_calls_made"`
	Installation                      bool                `json:"installation_authorized"`
	FormalProfileWrite                bool                `json:"formal_profile_write_authorized"`
	ModActivation                     bool                `json:"mod_activation_authorized"`
	LOOTApply                         bool                `json:"loot_apply_authorized"`
	LoadOrderApply                    bool                `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation          bool                `json:"cloud_automatic_invocation"`
}

type ArtifactAdmission struct {
	CandidateID          string          `json:"candidate_id"`
	GameScopedID         int64           `json:"game_scoped_id"`
	FileID               int64           `json:"file_id"`
	ArtifactKey          string          `json:"artifact_key"`
	StagingRelativeRoot  string          `json:"staging_relative_root"`
	Files                []FileAdmission `json:"files"`
	StaticLayoutEligible bool            `json:"static_layout_eligible"`
}

type FileAdmission struct {
	RelativePath         string `json:"relative_path"`
	SizeBytes            int64  `json:"size_bytes"`
	SHA256               string `json:"sha256"`
	Category             string `json:"category"`
	ReviewDecision       string `json:"review_decision"`
	HandlingClass        string `json:"handling_class"`
	StaticLayoutEligible bool   `json:"static_layout_eligible"`
}

type sourceCounts struct {
	files    int
	bytes    int64
	required int
	approved int
	rejected int
}

func Build(dispositionBytes []byte) (Result, error) {
	var source contentdisposition.Result
	if err := decodeStrict(dispositionBytes, &source); err != nil {
		return Result{}, err
	}
	counts, err := validateSource(source)
	if err != nil {
		return Result{}, err
	}

	entries := make([]ArtifactAdmission, 0, len(source.Entries))
	eligibleFiles := 0
	blockedFiles := 0
	eligibleArtifacts := 0
	blockedArtifacts := 0

	for _, sourceEntry := range source.Entries {
		files := make([]FileAdmission, 0, len(sourceEntry.Files))
		artifactEligible := true
		for _, sourceFile := range sourceEntry.Files {
			handling, eligible := handlingFor(sourceFile)
			if eligible {
				eligibleFiles++
			} else {
				blockedFiles++
				artifactEligible = false
			}
			files = append(files, FileAdmission{
				RelativePath:         sourceFile.RelativePath,
				SizeBytes:            sourceFile.SizeBytes,
				SHA256:               sourceFile.SHA256,
				Category:             sourceFile.Category,
				ReviewDecision:       sourceFile.ReviewDecision,
				HandlingClass:        handling,
				StaticLayoutEligible: eligible,
			})
		}
		sort.Slice(files, func(i, j int) bool { return files[i].RelativePath < files[j].RelativePath })
		if artifactEligible {
			eligibleArtifacts++
		} else {
			blockedArtifacts++
		}
		entries = append(entries, ArtifactAdmission{
			CandidateID:          sourceEntry.CandidateID,
			GameScopedID:         sourceEntry.GameScopedID,
			FileID:               sourceEntry.FileID,
			ArtifactKey:          sourceEntry.ArtifactKey,
			StagingRelativeRoot:  sourceEntry.StagingRelativeRoot,
			Files:                files,
			StaticLayoutEligible: artifactEligible,
		})
	}
	sort.Slice(entries, func(i, j int) bool {
		if entries[i].CandidateID != entries[j].CandidateID {
			return entries[i].CandidateID < entries[j].CandidateID
		}
		return entries[i].FileID < entries[j].FileID
	})

	result := Result{
		SchemaVersion:                     SchemaVersion,
		Provider:                          source.Provider,
		GameDomain:                        source.GameDomain,
		ReviewedDispositionDocumentSHA256: sha256Upper(dispositionBytes),
		SourceContentInventorySHA256:      source.SourceContentInventorySHA256,
		SourceReviewDocumentSHA256:        source.ReviewDocumentSHA256,
		Entries:                           entries,
		VerifiedFileCount:                 counts.files,
		VerifiedBytes:                     counts.bytes,
		StaticLayoutEligibleFileCount:     eligibleFiles,
		BlockedFileCount:                  blockedFiles,
		StaticLayoutEligibleArtifactCount: eligibleArtifacts,
		BlockedArtifactCount:              blockedArtifacts,
		AllArtifactsStaticLayoutEligible:  blockedArtifacts == 0,
		StaticLayoutPlanningOnly:          true,
		FilesystemReadsMade:               true,
		FilesystemWritesMade:              false,
		ProviderCallsMade:                 false,
		NetworkCallsMade:                  false,
		Installation:                      false,
		FormalProfileWrite:                false,
		ModActivation:                     false,
		LOOTApply:                         false,
		LoadOrderApply:                    false,
		CloudAutomaticInvocation:          false,
	}
	result.PayloadAdmissionSHA256 = admissionSHA256(result.Entries)
	return result, nil
}

func validateSource(source contentdisposition.Result) (sourceCounts, error) {
	if source.SchemaVersion != contentdisposition.ResultSchemaVersion || source.Provider != "nexusmods" || strings.TrimSpace(source.GameDomain) == "" || len(source.Entries) == 0 {
		return sourceCounts{}, ErrInvalidDisposition
	}
	if !validUpperHex64(source.InventoryDocumentSHA256) || !validUpperHex64(source.SourceContentInventorySHA256) || !validUpperHex64(source.ReviewDocumentSHA256) {
		return sourceCounts{}, ErrInvalidDisposition
	}
	if !source.AllRequiredReviewsComplete || source.RawReviewRationaleSerialized || !source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade {
		return sourceCounts{}, ErrInvalidDisposition
	}
	if source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderApply || source.CloudAutomaticInvocation {
		return sourceCounts{}, ErrInvalidDisposition
	}

	candidateSeen := make(map[string]bool)
	artifactSeen := make(map[string]bool)
	counts := sourceCounts{}
	for _, entry := range source.Entries {
		if strings.TrimSpace(entry.CandidateID) == "" || entry.GameScopedID <= 0 || entry.FileID <= 0 || !validUpperHex64(entry.ArtifactKey) || entry.StagingRelativeRoot != entry.ArtifactKey || len(entry.Files) == 0 {
			return sourceCounts{}, ErrUnsafeDisposition
		}
		if candidateSeen[entry.CandidateID] || artifactSeen[entry.ArtifactKey] {
			return sourceCounts{}, ErrUnsafeDisposition
		}
		candidateSeen[entry.CandidateID] = true
		artifactSeen[entry.ArtifactKey] = true

		fileSeen := make(map[string]bool)
		for _, file := range entry.Files {
			if !safeSlashRelative(file.RelativePath) || file.SizeBytes < 0 || !validUpperHex64(file.SHA256) || !knownCategory(file.Category) || fileSeen[file.RelativePath] {
				return sourceCounts{}, ErrUnsafeDisposition
			}
			fileSeen[file.RelativePath] = true
			counts.files++
			counts.bytes += file.SizeBytes

			required := reviewRequiredCategory(file.Category)
			if file.ReviewRequired != required {
				return sourceCounts{}, ErrUnsafeDisposition
			}
			if required {
				counts.required++
				switch file.ReviewDecision {
				case contentdisposition.DecisionApprove:
					counts.approved++
				case contentdisposition.DecisionReject:
					counts.rejected++
				default:
					return sourceCounts{}, ErrUnsafeDisposition
				}
			} else if file.ReviewDecision != contentdisposition.DecisionNotRequired {
				return sourceCounts{}, ErrUnsafeDisposition
			}
		}
	}

	if counts.required != source.RequiredReviewFileCount || counts.approved != source.ApprovedReviewFileCount || counts.rejected != source.RejectedReviewFileCount {
		return sourceCounts{}, ErrUnsafeDisposition
	}
	if source.AllRequiredReviewsApproved != (counts.rejected == 0) {
		return sourceCounts{}, ErrUnsafeDisposition
	}
	return counts, nil
}

func handlingFor(file contentdisposition.FileDisposition) (string, bool) {
	if file.ReviewRequired && file.ReviewDecision == contentdisposition.DecisionReject {
		return HandlingRejectedReview, false
	}
	switch file.Category {
	case stagedcontent.CategoryInstallerControl:
		return HandlingInstallerInterpreterRequired, false
	case stagedcontent.CategoryHostScript, stagedcontent.CategoryHostPackage:
		return HandlingHostExecutionUnsupported, false
	case stagedcontent.CategoryUnknown:
		return HandlingUnknownUnsupported, false
	case stagedcontent.CategoryNativePE:
		return HandlingNativePEReviewed, true
	default:
		return HandlingStaticData, true
	}
}

func knownCategory(category string) bool {
	switch category {
	case stagedcontent.CategoryNativePE,
		stagedcontent.CategoryGamePlugin,
		stagedcontent.CategoryPapyrusScript,
		stagedcontent.CategoryGameArchive,
		stagedcontent.CategoryGameAsset,
		stagedcontent.CategoryInstallerControl,
		stagedcontent.CategoryHostScript,
		stagedcontent.CategoryHostPackage,
		stagedcontent.CategoryConfigMetadata,
		stagedcontent.CategoryDocumentation,
		stagedcontent.CategoryUnknown:
		return true
	default:
		return false
	}
}

func reviewRequiredCategory(category string) bool {
	switch category {
	case stagedcontent.CategoryNativePE,
		stagedcontent.CategoryInstallerControl,
		stagedcontent.CategoryHostScript,
		stagedcontent.CategoryHostPackage,
		stagedcontent.CategoryUnknown:
		return true
	default:
		return false
	}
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

func decodeStrict(data []byte, target any) error {
	if len(bytes.TrimSpace(data)) == 0 {
		return ErrInvalidDisposition
	}
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		return fmt.Errorf("%w: %v", ErrInvalidDisposition, err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		return ErrInvalidDisposition
	}
	return nil
}

func admissionSHA256(entries []ArtifactAdmission) string {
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

func sha256Upper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
