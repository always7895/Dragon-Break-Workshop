package transitivemasterreview

import "errors"

const (
	ReviewSchemaVersion      = "modops.event128-transitive-master-review.v1"
	DispositionSchemaVersion = "modops.event128-transitive-master-disposition.v1"

	DispositionExpectedPlatformMaster = "expected_platform_master"
	DispositionExpectedExternalMaster = "expected_external_master"
	DispositionBlockDependency        = "block_dependency"
)

var (
	ErrInvalidInput        = errors.New("invalid Event128 transitive master review input")
	ErrUnsafeFrontier      = errors.New("unsafe Event127 external master dependency frontier")
	ErrFrontierAmbiguity   = errors.New("ambiguous transitive master identity")
	ErrReviewCoverage      = errors.New("transitive master review coverage mismatch")
	ErrReviewDecision      = errors.New("invalid transitive master review decision")
	ErrVerificationLimit   = errors.New("transitive master review verification limit exceeded")
	ErrDependencyCycle     = errors.New("external master dependency cycle")
)

type Options struct {
	MaxExternalMasters      int
	MaxFrontierMasters      int
	MaxMasterReferences     int
	MaxReviewRationaleBytes int
}

type ReviewDocument struct {
	SchemaVersion                                string           `json:"schema_version"`
	SourceDependencyFrontierDocumentSHA256       string           `json:"source_dependency_frontier_document_sha256"`
	SourceExternalMasterDependencyFrontierSHA256 string           `json:"source_external_master_dependency_frontier_sha256"`
	Decisions                                    []ReviewDecision `json:"decisions"`
}

type ReviewDecision struct {
	Name            string `json:"name"`
	Disposition     string `json:"disposition"`
	ReviewCompleted bool   `json:"review_completed"`
	Rationale       string `json:"rationale"`
}

type Document struct {
	SchemaVersion                                string                  `json:"schema_version"`
	Provider                                     string                  `json:"provider"`
	GameDomain                                   string                  `json:"game_domain"`
	DependencyFrontierDocumentSHA256             string                  `json:"dependency_frontier_document_sha256"`
	SourceExternalMasterDependencyFrontierSHA256 string                  `json:"source_external_master_dependency_frontier_sha256"`
	SourceExternalMasterRequirementsSHA256       string                  `json:"source_external_master_requirements_sha256"`
	SourcePluginDependencySurfaceSHA256          string                  `json:"source_plugin_dependency_surface_sha256"`
	DestinationID                                string                  `json:"destination_id"`
	ReviewDocumentSHA256                         string                  `json:"review_document_sha256"`
	TransitiveDependencies                       []TransitiveDisposition `json:"transitive_dependencies"`
	TransitiveFrontierMasterCount                int                     `json:"transitive_frontier_master_count"`
	TransitiveFrontierReferenceCount             int                     `json:"transitive_frontier_reference_count"`
	ExpectedPlatformMasterCount                  int                     `json:"expected_platform_master_count"`
	ExpectedExternalMasterCount                  int                     `json:"expected_external_master_count"`
	BlockedDependencyCount                       int                     `json:"blocked_dependency_count"`
	ExactFrontierCoverageReviewed                bool                    `json:"exact_frontier_coverage_reviewed"`
	FrontierNameCasingUnambiguous                bool                    `json:"frontier_name_casing_unambiguous"`
	ReviewDecisionsComplete                      bool                    `json:"review_decisions_complete"`
	RawReviewRationaleSerialized                 bool                    `json:"raw_review_rationale_serialized"`
	DependencySetAdmissible                      bool                    `json:"dependency_set_admissible"`
	TransitiveMasterDispositionSHA256            string                  `json:"transitive_master_disposition_sha256"`
	FilesystemReadsMade                          bool                    `json:"filesystem_reads_made"`
	FilesystemWritesMade                         bool                    `json:"filesystem_writes_made"`
	ProviderCallsMade                            bool                    `json:"provider_calls_made"`
	NetworkCallsMade                             bool                    `json:"network_calls_made"`
	ExternalMasterResolutionAuthorized           bool                    `json:"external_master_resolution_authorized"`
	Installation                                 bool                    `json:"installation_authorized"`
	FormalProfileWrite                           bool                    `json:"formal_profile_write_authorized"`
	ModActivation                                bool                    `json:"mod_activation_authorized"`
	LOOTApply                                    bool                    `json:"loot_apply_authorized"`
	LoadOrderPlanning                            bool                    `json:"load_order_planning_authorized"`
	LoadOrderApply                               bool                    `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegration                 bool                    `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation                     bool                    `json:"cloud_automatic_invocation"`
	ProductionScopeIncluded                      bool                    `json:"production_scope_included"`
	DevelopmentOnly                              bool                    `json:"development_only"`
}

type TransitiveDisposition struct {
	Name           string   `json:"name"`
	Disposition    string   `json:"disposition"`
	ReferencedBy   []string `json:"referenced_by"`
	ReferenceCount int      `json:"reference_count"`
}
