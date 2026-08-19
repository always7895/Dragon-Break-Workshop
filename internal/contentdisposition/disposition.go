package contentdisposition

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

	"skyrimmodops/supervisor/internal/stagedcontent"
)

const (
	ReviewSchemaVersion = "modops.event109-content-review.v1"
	ResultSchemaVersion = "modops.event109-reviewed-content-disposition.v1"
	DecisionApprove     = "approve"
	DecisionReject      = "reject"
	DecisionNotRequired = "not_required"
)

var (
	ErrInvalidInventory    = errors.New("invalid Event108 staged content inventory")
	ErrUnsafeInventory     = errors.New("unsafe Event108 staged content inventory")
	ErrInvalidReviewSet    = errors.New("invalid Event109 review set")
	ErrReviewCoverage      = errors.New("Event109 review coverage mismatch")
	ErrReviewIdentityDrift = errors.New("Event109 review identity drift")
)

type ReviewSet struct {
	SchemaVersion          string         `json:"schema_version"`
	GameDomain             string         `json:"game_domain"`
	ContentInventorySHA256 string         `json:"content_inventory_sha256"`
	Records                []ReviewRecord `json:"records"`
}

type ReviewRecord struct {
	ArtifactKey    string `json:"artifact_key"`
	RelativePath   string `json:"relative_path"`
	SHA256         string `json:"sha256"`
	Decision       string `json:"decision"`
	ReviewComplete bool   `json:"review_complete"`
	Rationale      string `json:"rationale"`
}

type Result struct {
	SchemaVersion                string             `json:"schema_version"`
	Provider                     string             `json:"provider"`
	GameDomain                   string             `json:"game_domain"`
	InventoryDocumentSHA256      string             `json:"inventory_document_sha256"`
	SourceContentInventorySHA256 string             `json:"source_content_inventory_sha256"`
	ReviewDocumentSHA256         string             `json:"review_document_sha256"`
	Entries                      []EntryDisposition `json:"entries"`
	RequiredReviewFileCount      int                `json:"required_review_file_count"`
	ApprovedReviewFileCount      int                `json:"approved_review_file_count"`
	RejectedReviewFileCount      int                `json:"rejected_review_file_count"`
	AllRequiredReviewsComplete   bool               `json:"all_required_reviews_complete"`
	AllRequiredReviewsApproved   bool               `json:"all_required_reviews_approved"`
	RawReviewRationaleSerialized bool               `json:"raw_review_rationale_serialized"`
	FilesystemReadsMade          bool               `json:"filesystem_reads_made"`
	FilesystemWritesMade         bool               `json:"filesystem_writes_made"`
	ProviderCallsMade            bool               `json:"provider_calls_made"`
	NetworkCallsMade             bool               `json:"network_calls_made"`
	Installation                 bool               `json:"installation_authorized"`
	FormalProfileWrite           bool               `json:"formal_profile_write_authorized"`
	ModActivation                bool               `json:"mod_activation_authorized"`
	LOOTApply                    bool               `json:"loot_apply_authorized"`
	LoadOrderApply               bool               `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation     bool               `json:"cloud_automatic_invocation"`
}

type EntryDisposition struct {
	CandidateID         string            `json:"candidate_id"`
	GameScopedID        int64             `json:"game_scoped_id"`
	FileID              int64             `json:"file_id"`
	ArtifactKey         string            `json:"artifact_key"`
	StagingRelativeRoot string            `json:"staging_relative_root"`
	Files               []FileDisposition `json:"files"`
}

type FileDisposition struct {
	RelativePath   string `json:"relative_path"`
	SizeBytes      int64  `json:"size_bytes"`
	SHA256         string `json:"sha256"`
	Category       string `json:"category"`
	ReviewRequired bool   `json:"review_required"`
	ReviewDecision string `json:"review_decision"`
}

type inventoryFileRef struct {
	SHA256 string
}

func Build(inventoryBytes, reviewBytes []byte) (Result, error) {
	var inventory stagedcontent.Inventory
	if err := decodeStrict("Event108 inventory", inventoryBytes, &inventory); err != nil {
		return Result{}, err
	}
	var reviews ReviewSet
	if err := decodeStrict("Event109 review set", reviewBytes, &reviews); err != nil {
		return Result{}, err
	}
	required, err := validateInventory(inventory)
	if err != nil {
		return Result{}, err
	}
	decisions, err := validateReviews(inventory, reviews, required)
	if err != nil {
		return Result{}, err
	}

	entries := make([]EntryDisposition, 0, len(inventory.Entries))
	approved := 0
	rejected := 0
	for _, source := range inventory.Entries {
		files := make([]FileDisposition, 0, len(source.Files))
		for _, file := range source.Files {
			decision := DecisionNotRequired
			if file.ManualReviewRequired {
				record := decisions[fileKey(source.ArtifactKey, file.RelativePath)]
				decision = record.Decision
				switch decision {
				case DecisionApprove:
					approved++
				case DecisionReject:
					rejected++
				}
			}
			files = append(files, FileDisposition{
				RelativePath:   file.RelativePath,
				SizeBytes:      file.SizeBytes,
				SHA256:         file.SHA256,
				Category:       file.Category,
				ReviewRequired: file.ManualReviewRequired,
				ReviewDecision: decision,
			})
		}
		sort.Slice(files, func(i, j int) bool { return files[i].RelativePath < files[j].RelativePath })
		entries = append(entries, EntryDisposition{
			CandidateID:         source.CandidateID,
			GameScopedID:        source.GameScopedID,
			FileID:              source.FileID,
			ArtifactKey:         source.ArtifactKey,
			StagingRelativeRoot: source.StagingRelativeRoot,
			Files:               files,
		})
	}
	sort.Slice(entries, func(i, j int) bool {
		if entries[i].CandidateID != entries[j].CandidateID {
			return entries[i].CandidateID < entries[j].CandidateID
		}
		return entries[i].FileID < entries[j].FileID
	})

	return Result{
		SchemaVersion:                ResultSchemaVersion,
		Provider:                     inventory.Provider,
		GameDomain:                   inventory.GameDomain,
		InventoryDocumentSHA256:      sha256Upper(inventoryBytes),
		SourceContentInventorySHA256: inventory.ContentInventorySHA256,
		ReviewDocumentSHA256:         sha256Upper(reviewBytes),
		Entries:                      entries,
		RequiredReviewFileCount:      len(required),
		ApprovedReviewFileCount:      approved,
		RejectedReviewFileCount:      rejected,
		AllRequiredReviewsComplete:   true,
		AllRequiredReviewsApproved:   rejected == 0,
		RawReviewRationaleSerialized: false,
		FilesystemReadsMade:          true,
		FilesystemWritesMade:         false,
		ProviderCallsMade:            false,
		NetworkCallsMade:             false,
		Installation:                 false,
		FormalProfileWrite:           false,
		ModActivation:                false,
		LOOTApply:                    false,
		LoadOrderApply:               false,
		CloudAutomaticInvocation:     false,
	}, nil
}

func validateInventory(inventory stagedcontent.Inventory) (map[string]inventoryFileRef, error) {
	if inventory.SchemaVersion != stagedcontent.SchemaVersion || inventory.Provider != "nexusmods" || strings.TrimSpace(inventory.GameDomain) == "" || len(inventory.Entries) == 0 {
		return nil, ErrInvalidInventory
	}
	if !validUpperHex64(inventory.StagingTreeSealSHA256) || !validUpperHex64(inventory.SourceStagingTreeSHA256) || !validUpperHex64(inventory.ContentInventorySHA256) {
		return nil, ErrInvalidInventory
	}
	if !inventory.ExactCoverageVerified || !inventory.FileIdentityRechecked || !inventory.NativePEMagicChecked || !inventory.ExecutableExtensionConsistencyChecked || !inventory.InstallerControlMetadataChecked || !inventory.FilesystemReadsMade || inventory.FilesystemWritesMade || inventory.ProviderCallsMade || inventory.NetworkCallsMade {
		return nil, ErrInvalidInventory
	}
	if inventory.Installation || inventory.FormalProfileWrite || inventory.ModActivation || inventory.LOOTApply || inventory.LoadOrderApply || inventory.CloudAutomaticInvocation {
		return nil, ErrInvalidInventory
	}

	required := make(map[string]inventoryFileRef)
	candidateSeen := make(map[string]bool)
	artifactSeen := make(map[string]bool)
	totalFiles := 0
	var totalBytes int64
	nativePE := 0
	gamePlugin := 0
	installerControl := 0
	hostScript := 0
	hostPackage := 0
	unknown := 0
	manual := 0

	for _, entry := range inventory.Entries {
		if strings.TrimSpace(entry.CandidateID) == "" || entry.GameScopedID <= 0 || entry.FileID <= 0 || !validUpperHex64(entry.ArtifactKey) || entry.StagingRelativeRoot != entry.ArtifactKey || len(entry.Files) == 0 {
			return nil, ErrUnsafeInventory
		}
		if candidateSeen[entry.CandidateID] || artifactSeen[entry.ArtifactKey] {
			return nil, ErrUnsafeInventory
		}
		candidateSeen[entry.CandidateID] = true
		artifactSeen[entry.ArtifactKey] = true
		fileSeen := make(map[string]bool)
		for _, file := range entry.Files {
			if !safeSlashRelative(file.RelativePath) || file.SizeBytes < 0 || !validUpperHex64(file.SHA256) || !knownCategory(file.Category) || fileSeen[file.RelativePath] {
				return nil, ErrUnsafeInventory
			}
			if file.ManualReviewRequired != reviewRequiredCategory(file.Category) {
				return nil, ErrUnsafeInventory
			}
			fileSeen[file.RelativePath] = true
			totalFiles++
			totalBytes += file.SizeBytes
			switch file.Category {
			case stagedcontent.CategoryNativePE:
				nativePE++
			case stagedcontent.CategoryGamePlugin:
				gamePlugin++
			case stagedcontent.CategoryInstallerControl:
				installerControl++
			case stagedcontent.CategoryHostScript:
				hostScript++
			case stagedcontent.CategoryHostPackage:
				hostPackage++
			case stagedcontent.CategoryUnknown:
				unknown++
			}
			if file.ManualReviewRequired {
				manual++
				required[fileKey(entry.ArtifactKey, file.RelativePath)] = inventoryFileRef{SHA256: file.SHA256}
			}
		}
	}

	if totalFiles != inventory.VerifiedFileCount || totalBytes != inventory.VerifiedBytes ||
		nativePE != inventory.NativePEFileCount || gamePlugin != inventory.GamePluginFileCount ||
		installerControl != inventory.InstallerControlFileCount || hostScript != inventory.HostScriptFileCount ||
		hostPackage != inventory.HostPackageFileCount || unknown != inventory.UnknownFileCount ||
		manual != inventory.ManualReviewFileCount {
		return nil, ErrUnsafeInventory
	}
	return required, nil
}

func validateReviews(inventory stagedcontent.Inventory, reviews ReviewSet, required map[string]inventoryFileRef) (map[string]ReviewRecord, error) {
	if reviews.SchemaVersion != ReviewSchemaVersion || reviews.GameDomain != inventory.GameDomain || reviews.ContentInventorySHA256 != inventory.ContentInventorySHA256 {
		return nil, ErrInvalidReviewSet
	}
	if len(reviews.Records) != len(required) {
		return nil, ErrReviewCoverage
	}
	records := make(map[string]ReviewRecord, len(reviews.Records))
	for _, record := range reviews.Records {
		if !validUpperHex64(record.ArtifactKey) || !safeSlashRelative(record.RelativePath) || !validUpperHex64(record.SHA256) {
			return nil, ErrInvalidReviewSet
		}
		if record.Decision != DecisionApprove && record.Decision != DecisionReject {
			return nil, ErrInvalidReviewSet
		}
		if !record.ReviewComplete || strings.TrimSpace(record.Rationale) == "" {
			return nil, ErrInvalidReviewSet
		}
		key := fileKey(record.ArtifactKey, record.RelativePath)
		if _, exists := records[key]; exists {
			return nil, ErrReviewCoverage
		}
		source, ok := required[key]
		if !ok {
			return nil, ErrReviewCoverage
		}
		if source.SHA256 != record.SHA256 {
			return nil, ErrReviewIdentityDrift
		}
		records[key] = record
	}
	for key := range required {
		if _, ok := records[key]; !ok {
			return nil, ErrReviewCoverage
		}
	}
	return records, nil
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

func fileKey(artifactKey, relativePath string) string {
	return artifactKey + "\x00" + relativePath
}

func decodeStrict(label string, data []byte, target any) error {
	if len(bytes.TrimSpace(data)) == 0 {
		return fmt.Errorf("%s is empty", label)
	}
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		return fmt.Errorf("decode %s: %w", label, err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		if err == nil {
			return fmt.Errorf("decode %s: multiple JSON values are not allowed", label)
		}
		return fmt.Errorf("decode %s: %w", label, err)
	}
	return nil
}

func sha256Upper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
