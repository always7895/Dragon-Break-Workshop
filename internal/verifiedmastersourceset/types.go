package verifiedmastersourceset

import "errors"

const SchemaVersion = "modops.event132-verified-master-source-set.v1"

const (
	SourceClassDirectExternal     = "direct_external"
	SourceClassTransitiveExternal = "transitive_external"
)

var (
	ErrInvalidInput      = errors.New("invalid Event132 verified master source set input")
	ErrUnsafeUpstream    = errors.New("unsafe upstream verified master source state")
	ErrSourceChain       = errors.New("verified master source chain mismatch")
	ErrSourceIdentity    = errors.New("verified master source identity mismatch")
	ErrVerificationLimit = errors.New("verified master source set limit exceeded")
)

type Options struct {
	MaxVerifiedMasters    int
	MaxMasterReferences   int
	MaxTotalVerifiedBytes int64
}

type Document struct {
	SchemaVersion                                string              `json:"schema_version"`
	Provider                                     string              `json:"provider"`
	GameDomain                                   string              `json:"game_domain"`
	SourceExternalVerificationDocumentSHA256     string              `json:"source_external_verification_document_sha256"`
	SourceDependencyFrontierDocumentSHA256       string              `json:"source_dependency_frontier_document_sha256"`
	SourceTransitiveVerificationDocumentSHA256   string              `json:"source_transitive_verification_document_sha256"`
	SourceExternalMasterVerificationSHA256       string              `json:"source_external_master_verification_sha256"`
	SourceExternalMasterDependencyFrontierSHA256 string              `json:"source_external_master_dependency_frontier_sha256"`
	SourceTransitiveMasterVerificationSHA256     string              `json:"source_transitive_master_verification_sha256"`
	SourceExternalMasterRequirementsSHA256       string              `json:"source_external_master_requirements_sha256"`
	SourcePluginDependencySurfaceSHA256          string              `json:"source_plugin_dependency_surface_sha256"`
	DestinationID                                string              `json:"destination_id"`
	PlatformRequirements                         []MasterRequirement `json:"platform_requirements"`
	VerifiedMasters                              []VerifiedMaster    `json:"verified_masters"`
	PlatformMasterCount                          int                 `json:"platform_master_count"`
	DirectExternalMasterCount                    int                 `json:"direct_external_master_count"`
	TransitiveExternalMasterCount                int                 `json:"transitive_external_master_count"`
	VerifiedMasterCount                          int                 `json:"verified_master_count"`
	MasterReferenceCount                         int                 `json:"master_reference_count"`
	VerifiedSourceBytes                          int64               `json:"verified_source_bytes"`
	ExactSourceChainRevalidated                  bool                `json:"exact_source_chain_revalidated"`
	FrontierDispositionCoverageRevalidated       bool                `json:"frontier_disposition_coverage_revalidated"`
	MasterNamesUnambiguous                       bool                `json:"master_names_unambiguous"`
	SourceBindingsUnique                         bool                `json:"source_bindings_unique"`
	StagedSourceBytesVerified                    bool                `json:"staged_source_bytes_verified"`
	DependencySetAdmissible                      bool                `json:"dependency_set_admissible"`
	ExternalMasterResolutionAuthorized           bool                `json:"external_master_resolution_authorized"`
	VerifiedMasterSourceSetSHA256                string              `json:"verified_master_source_set_sha256"`
	ReadOnlyPlanning                             bool                `json:"read_only_planning"`
	FilesystemReadsMade                          bool                `json:"filesystem_reads_made"`
	FilesystemWritesMade                         bool                `json:"filesystem_writes_made"`
	ProviderCallsMade                            bool                `json:"provider_calls_made"`
	NetworkCallsMade                             bool                `json:"network_calls_made"`
	Installation                                 bool                `json:"installation_authorized"`
	FormalProfileWrite                           bool                `json:"formal_profile_write_authorized"`
	ModActivation                                bool                `json:"mod_activation_authorized"`
	LOOTApply                                    bool                `json:"loot_apply_authorized"`
	LoadOrderPlanning                            bool                `json:"load_order_planning_authorized"`
	LoadOrderApply                               bool                `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegration                 bool                `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation                     bool                `json:"cloud_automatic_invocation"`
	ProductionScopeIncluded                      bool                `json:"production_scope_included"`
	DevelopmentOnly                              bool                `json:"development_only"`
}

type MasterRequirement struct {
	Name           string   `json:"name"`
	ReferencedBy   []string `json:"referenced_by"`
	ReferenceCount int      `json:"reference_count"`
}

type VerifiedMaster struct {
	MasterName          string   `json:"master_name"`
	SourceClass         string   `json:"source_class"`
	ReferencedBy        []string `json:"referenced_by"`
	ReferenceCount      int      `json:"reference_count"`
	CandidateID         string   `json:"candidate_id"`
	ArtifactKey         string   `json:"artifact_key"`
	RelativePath        string   `json:"relative_path"`
	SizeBytes           int64    `json:"size_bytes"`
	SHA256              string   `json:"sha256"`
	SourceBytesVerified bool     `json:"source_bytes_verified"`
}
