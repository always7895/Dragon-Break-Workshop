package externalmasterreview

import "errors"

const (
	ReviewSchemaVersion      = "modops.event123-external-master-review.v1"
	DispositionSchemaVersion = "modops.event123-external-master-disposition.v1"

	DispositionExpectedPlatformMaster = "expected_platform_master"
	DispositionExpectedExternalMaster = "expected_external_master"
	DispositionBlockDependency        = "block_dependency"
)

var (
	ErrInvalidInput            = errors.New("invalid Event123 external master review input")
	ErrUnsafeDependencySurface = errors.New("unsafe Event122 plugin dependency surface")
	ErrExternalMasterAmbiguity = errors.New("ambiguous external master identity")
	ErrReviewCoverage          = errors.New("external master review coverage mismatch")
	ErrReviewDecision          = errors.New("invalid external master review decision")
	ErrVerificationLimit       = errors.New("external master review verification limit exceeded")
)

type Options struct {
	MaxPluginCount             int
	MaxMasterReferences        int
	MaxDistinctExternalMasters int
	MaxReviewRationaleBytes    int
}

type ReviewDocument struct {
	SchemaVersion                               string           `json:"schema_version"`
	SourcePluginDependencySurfaceDocumentSHA256 string           `json:"source_plugin_dependency_surface_document_sha256"`
	SourcePluginDependencySurfaceSHA256         string           `json:"source_plugin_dependency_surface_sha256"`
	Decisions                                   []ReviewDecision `json:"decisions"`
}

type ReviewDecision struct {
	Name            string `json:"name"`
	Disposition     string `json:"disposition"`
	ReviewCompleted bool   `json:"review_completed"`
	Rationale       string `json:"rationale"`
}

type Document struct {
	SchemaVersion                         string              `json:"schema_version"`
	Provider                              string              `json:"provider"`
	GameDomain                            string              `json:"game_domain"`
	PluginDependencySurfaceDocumentSHA256 string              `json:"plugin_dependency_surface_document_sha256"`
	SourcePluginDependencySurfaceSHA256   string              `json:"source_plugin_dependency_surface_sha256"`
	DestinationID                         string              `json:"destination_id"`
	ReviewDocumentSHA256                  string              `json:"review_document_sha256"`
	ExternalMasters                       []MasterDisposition `json:"external_masters"`
	DistinctExternalMasterCount           int                 `json:"distinct_external_master_count"`
	ExternalMasterReferenceCount          int                 `json:"external_master_reference_count"`
	ExpectedPlatformMasterCount           int                 `json:"expected_platform_master_count"`
	ExpectedExternalMasterCount           int                 `json:"expected_external_master_count"`
	BlockedExternalMasterCount            int                 `json:"blocked_external_master_count"`
	ExactExternalMasterCoverageReviewed   bool                `json:"exact_external_master_coverage_reviewed"`
	ExternalMasterNameCasingUnambiguous   bool                `json:"external_master_name_casing_unambiguous"`
	ReviewDecisionsComplete               bool                `json:"review_decisions_complete"`
	RawReviewRationaleSerialized          bool                `json:"raw_review_rationale_serialized"`
	ExternalMasterResolutionAuthorized    bool                `json:"external_master_resolution_authorized"`
	ExternalMasterDispositionSHA256       string              `json:"external_master_disposition_sha256"`
	ReadOnlyReview                        bool                `json:"read_only_review"`
	FilesystemReadsMade                   bool                `json:"filesystem_reads_made"`
	FilesystemWritesMade                  bool                `json:"filesystem_writes_made"`
	ProviderCallsMade                     bool                `json:"provider_calls_made"`
	NetworkCallsMade                      bool                `json:"network_calls_made"`
	Installation                          bool                `json:"installation_authorized"`
	FormalProfileWrite                    bool                `json:"formal_profile_write_authorized"`
	ModActivation                         bool                `json:"mod_activation_authorized"`
	LOOTApply                             bool                `json:"loot_apply_authorized"`
	LoadOrderPlanning                     bool                `json:"load_order_planning_authorized"`
	LoadOrderApply                        bool                `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegration          bool                `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation              bool                `json:"cloud_automatic_invocation"`
	ProductionScopeIncluded               bool                `json:"production_scope_included"`
	DevelopmentOnly                       bool                `json:"development_only"`
}

type MasterDisposition struct {
	Name           string   `json:"name"`
	Disposition    string   `json:"disposition"`
	ReferencedBy   []string `json:"referenced_by"`
	ReferenceCount int      `json:"reference_count"`
}

type externalMaster struct {
	Name         string
	ReferencedBy []string
}
