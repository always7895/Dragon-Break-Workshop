package quarantineextract

import (
	"errors"

	"skyrimmodops/supervisor/internal/quarantineverify"
)

const SchemaVersion = "modops.event106-quarantine-staging-extraction-receipt.v1"

var (
	ErrUnsupportedArchiveFormat = errors.New("archive format is not authorized for Event106 extraction")
	ErrUnsafeArchivePath        = errors.New("archive entry path is unsafe")
	ErrArchiveCollision         = errors.New("archive entry path collides on Windows")
	ErrExpansionLimitExceeded   = errors.New("archive expansion limit exceeded")
	ErrArchiveIdentityDrift     = errors.New("quarantine archive identity drift")
)

type Options struct {
	QuarantineRoot          string
	StagingRoot             string
	MaxEntriesPerArchive    int
	MaxFileBytes            int64
	MaxArchiveExpandedBytes int64
	MaxTotalExpandedBytes   int64
	MaxRelativePathBytes    int
	MaxCompressionRatio     int64
}

type Receipt struct {
	SchemaVersion            string         `json:"schema_version"`
	Provider                 string         `json:"provider"`
	GameDomain               string         `json:"game_domain"`
	ArchiveSealSHA256        string         `json:"archive_seal_sha256"`
	Entries                  []ArchiveEntry `json:"entries"`
	StagingRootCreated       bool           `json:"staging_root_created"`
	FilesystemReadsMade      bool           `json:"filesystem_reads_made"`
	FilesystemWritesMade     bool           `json:"filesystem_writes_made"`
	ProviderCallsMade        bool           `json:"provider_calls_made"`
	NetworkCallsMade         bool           `json:"network_calls_made"`
	ArchivesExtracted        bool           `json:"archives_extracted"`
	ZipOnly                  bool           `json:"zip_only"`
	ArchiveIdentityRechecked bool           `json:"archive_identity_rechecked_before_write"`
	PathSafetyValidated      bool           `json:"path_safety_validated"`
	SymlinksRejected         bool           `json:"symlinks_rejected"`
	FixedPermissionsUsed     bool           `json:"fixed_permissions_used"`
	Installation             bool           `json:"installation_authorized"`
	FormalProfileWrite       bool           `json:"formal_profile_write_authorized"`
	ModActivation            bool           `json:"mod_activation_authorized"`
	LOOTApply                bool           `json:"loot_apply_authorized"`
	LoadOrderApply           bool           `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation bool           `json:"cloud_automatic_invocation"`
}

type ArchiveEntry struct {
	CandidateID         string      `json:"candidate_id"`
	GameScopedID        int64       `json:"game_scoped_id"`
	FileID              int64       `json:"file_id"`
	ArtifactKey         string      `json:"artifact_key"`
	ArchiveSHA256       string      `json:"archive_sha256"`
	ArchiveSizeBytes    int64       `json:"archive_size_bytes"`
	StagingRelativeRoot string      `json:"staging_relative_root"`
	Files               []FileEntry `json:"files"`
	ExtractedFileCount  int         `json:"extracted_file_count"`
	ExtractedBytes      int64       `json:"extracted_bytes"`
}

type FileEntry struct {
	RelativePath string `json:"relative_path"`
	SizeBytes    int64  `json:"size_bytes"`
	SHA256       string `json:"sha256"`
}

type filePlan struct {
	RelativePath string
	SizeBytes    int64
	Compressed   int64
	Method       uint16
}

type archivePlan struct {
	Seal  quarantineverify.Entry
	Files []filePlan
	Bytes int64
}
