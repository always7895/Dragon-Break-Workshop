package stagedcontent

import (
	"errors"
)

const SchemaVersion = "modops.event108-staged-content-inventory.v1"

const (
	CategoryNativePE         = "native_pe"
	CategoryGamePlugin       = "game_plugin"
	CategoryPapyrusScript    = "papyrus_script"
	CategoryGameArchive      = "game_archive"
	CategoryGameAsset        = "game_asset"
	CategoryInstallerControl = "installer_control"
	CategoryHostScript       = "host_script"
	CategoryHostPackage      = "host_package"
	CategoryConfigMetadata   = "config_or_metadata"
	CategoryDocumentation    = "documentation"
	CategoryUnknown          = "unknown"
)

var (
	ErrInvalidStagingSeal      = errors.New("invalid Event107 staging tree seal")
	ErrUnsafeStagingSeal       = errors.New("unsafe Event107 staging tree seal")
	ErrStagingIdentityDrift    = errors.New("staged file identity drift")
	ErrUnexpectedStagingEntry  = errors.New("unexpected staging entry")
	ErrStagingPathRedirect     = errors.New("staging path resolution redirected")
	ErrInventoryLimit          = errors.New("staged content inventory limit exceeded")
	ErrExecutableMagicMismatch = errors.New("executable extension does not contain PE magic")
)

type Options struct {
	StagingRoot   string
	MaxFileCount  int
	MaxFileBytes  int64
	MaxTotalBytes int64
}

type Inventory struct {
	SchemaVersion                         string           `json:"schema_version"`
	Provider                              string           `json:"provider"`
	GameDomain                            string           `json:"game_domain"`
	StagingTreeSealSHA256                 string           `json:"staging_tree_seal_sha256"`
	SourceStagingTreeSHA256               string           `json:"source_staging_tree_sha256"`
	Entries                               []EntryInventory `json:"entries"`
	VerifiedFileCount                     int              `json:"verified_file_count"`
	VerifiedBytes                         int64            `json:"verified_bytes"`
	NativePEFileCount                     int              `json:"native_pe_file_count"`
	GamePluginFileCount                   int              `json:"game_plugin_file_count"`
	InstallerControlFileCount             int              `json:"installer_control_file_count"`
	HostScriptFileCount                   int              `json:"host_script_file_count"`
	HostPackageFileCount                  int              `json:"host_package_file_count"`
	UnknownFileCount                      int              `json:"unknown_file_count"`
	ManualReviewFileCount                 int              `json:"manual_review_file_count"`
	ContentInventorySHA256                string           `json:"content_inventory_sha256"`
	ExactCoverageVerified                 bool             `json:"exact_coverage_verified"`
	FileIdentityRechecked                 bool             `json:"file_identity_rechecked"`
	NativePEMagicChecked                  bool             `json:"native_pe_magic_checked"`
	ExecutableExtensionConsistencyChecked bool             `json:"executable_extension_consistency_checked"`
	InstallerControlMetadataChecked       bool             `json:"installer_control_metadata_checked"`
	FilesystemReadsMade                   bool             `json:"filesystem_reads_made"`
	FilesystemWritesMade                  bool             `json:"filesystem_writes_made"`
	ProviderCallsMade                     bool             `json:"provider_calls_made"`
	NetworkCallsMade                      bool             `json:"network_calls_made"`
	Installation                          bool             `json:"installation_authorized"`
	FormalProfileWrite                    bool             `json:"formal_profile_write_authorized"`
	ModActivation                         bool             `json:"mod_activation_authorized"`
	LOOTApply                             bool             `json:"loot_apply_authorized"`
	LoadOrderApply                        bool             `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation              bool             `json:"cloud_automatic_invocation"`
}

type EntryInventory struct {
	CandidateID         string          `json:"candidate_id"`
	GameScopedID        int64           `json:"game_scoped_id"`
	FileID              int64           `json:"file_id"`
	ArtifactKey         string          `json:"artifact_key"`
	StagingRelativeRoot string          `json:"staging_relative_root"`
	Files               []FileInventory `json:"files"`
}

type FileInventory struct {
	RelativePath         string `json:"relative_path"`
	SizeBytes            int64  `json:"size_bytes"`
	SHA256               string `json:"sha256"`
	Category             string `json:"category"`
	PEMagicPresent       bool   `json:"pe_magic_present"`
	ExecutableExtension  bool   `json:"executable_extension"`
	InstallerControlFile bool   `json:"installer_control_file"`
	ManualReviewRequired bool   `json:"manual_review_required"`
}

type expectedFile struct {
	SizeBytes int64
	SHA256    string
}
