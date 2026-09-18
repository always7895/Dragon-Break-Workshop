package externalmastersourceverify

import (
	"bytes"
	"errors"
	"io"
	"path/filepath"
	"strings"

	"skyrimmodops/supervisor/internal/externalmasterrequirements"
	"skyrimmodops/supervisor/internal/externalmastersourcebinding"
	"skyrimmodops/supervisor/internal/jsonx"
)

const SchemaVersion = "modops.event126-external-master-source-verification.v1"

const providerNexusMods = "nexusmods"

var (
	ErrInvalidInput        = errors.New("invalid Event126 external master source verification input")
	ErrUnsafeBinding       = errors.New("unsafe Event125 external master source binding")
	ErrBindingHash         = errors.New("Event125 external master source binding hash mismatch")
	ErrSourceIdentity      = errors.New("external master staged source identity mismatch")
	ErrStagingPathRedirect = errors.New("external master staged source path redirected")
	ErrVerificationLimit   = errors.New("external master source verification limit exceeded")
)

type Options struct {
	StagingRoot           string
	MaxExternalMasters    int
	MaxMasterReferences   int
	MaxSourceBytes        int64
	MaxTotalVerifiedBytes int64
}

type Document struct {
	SchemaVersion                           string                                         `json:"schema_version"`
	Provider                                string                                         `json:"provider"`
	GameDomain                              string                                         `json:"game_domain"`
	SourceBindingDocumentSHA256             string                                         `json:"source_binding_document_sha256"`
	SourceExternalMasterSourceBindingSHA256 string                                         `json:"source_external_master_source_binding_sha256"`
	SourceExternalMasterRequirementsSHA256  string                                         `json:"source_external_master_requirements_sha256"`
	SourcePluginDependencySurfaceSHA256     string                                         `json:"source_plugin_dependency_surface_sha256"`
	DestinationID                           string                                         `json:"destination_id"`
	PlatformRequirements                    []externalmasterrequirements.MasterRequirement `json:"platform_requirements"`
	VerifiedExternalMasters                 []VerifiedSource                               `json:"verified_external_masters"`
	ExpectedPlatformMasterCount             int                                            `json:"expected_platform_master_count"`
	ExpectedExternalMasterCount             int                                            `json:"expected_external_master_count"`
	VerifiedExternalMasterCount             int                                            `json:"verified_external_master_count"`
	ExternalMasterReferenceCount            int                                            `json:"external_master_reference_count"`
	VerifiedSourceBytes                     int64                                          `json:"verified_source_bytes"`
	ExactBoundSourceCoverageVerified        bool                                           `json:"exact_bound_source_coverage_verified"`
	StagedSourceBytesVerified               bool                                           `json:"staged_source_bytes_verified"`
	SourcePathResolutionValidated           bool                                           `json:"source_path_resolution_validated"`
	SourceSymlinksAndSpecialFilesRejected   bool                                           `json:"source_symlinks_and_special_files_rejected"`
	DependencySetAdmissible                 bool                                           `json:"dependency_set_admissible"`
	ExternalMasterResolutionAuthorized      bool                                           `json:"external_master_resolution_authorized"`
	ExternalMasterSourceVerificationSHA256  string                                         `json:"external_master_source_verification_sha256"`
	ReadOnlyVerification                    bool                                           `json:"read_only_verification"`
	FilesystemReadsMade                     bool                                           `json:"filesystem_reads_made"`
	FilesystemWritesMade                    bool                                           `json:"filesystem_writes_made"`
	ProviderCallsMade                       bool                                           `json:"provider_calls_made"`
	NetworkCallsMade                        bool                                           `json:"network_calls_made"`
	Installation                            bool                                           `json:"installation_authorized"`
	FormalProfileWrite                      bool                                           `json:"formal_profile_write_authorized"`
	ModActivation                           bool                                           `json:"mod_activation_authorized"`
	LOOTApply                               bool                                           `json:"loot_apply_authorized"`
	LoadOrderPlanning                       bool                                           `json:"load_order_planning_authorized"`
	LoadOrderApply                          bool                                           `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegration            bool                                           `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation                bool                                           `json:"cloud_automatic_invocation"`
	ProductionScopeIncluded                 bool                                           `json:"production_scope_included"`
	DevelopmentOnly                         bool                                           `json:"development_only"`
}

type VerifiedSource struct {
	MasterName          string   `json:"master_name"`
	ReferencedBy        []string `json:"referenced_by"`
	ReferenceCount      int      `json:"reference_count"`
	CandidateID         string   `json:"candidate_id"`
	ArtifactKey         string   `json:"artifact_key"`
	RelativePath        string   `json:"relative_path"`
	SizeBytes           int64    `json:"size_bytes"`
	SHA256              string   `json:"sha256"`
	SourceBytesVerified bool     `json:"source_bytes_verified"`
}

func Verify(bindingBytes []byte, options Options) (Document, error) {
	if len(bytes.TrimSpace(bindingBytes)) == 0 || strings.TrimSpace(options.StagingRoot) == "" {
		return Document{}, ErrInvalidInput
	}
	if !filepath.IsAbs(options.StagingRoot) || options.MaxExternalMasters <= 0 || options.MaxMasterReferences <= 0 || options.MaxSourceBytes <= 0 || options.MaxTotalVerifiedBytes <= 0 {
		return Document{}, ErrVerificationLimit
	}

	var source externalmastersourcebinding.Document
	if err := decodeStrict(bindingBytes, &source); err != nil {
		return Document{}, err
	}
	if err := validateBinding(source, options); err != nil {
		return Document{}, err
	}
	root := filepath.Clean(options.StagingRoot)
	if err := validateStagingRoot(root); err != nil {
		return Document{}, err
	}

	verified := make([]VerifiedSource, 0, len(source.ExternalBindings))
	var verifiedBytes int64
	for _, binding := range source.ExternalBindings {
		if binding.SizeBytes > options.MaxSourceBytes || binding.SizeBytes > options.MaxTotalVerifiedBytes-verifiedBytes {
			return Document{}, ErrVerificationLimit
		}
		if err := verifySourceFile(root, binding); err != nil {
			return Document{}, err
		}
		verifiedBytes += binding.SizeBytes
		verified = append(verified, VerifiedSource{
			MasterName: binding.MasterName, ReferencedBy: append([]string(nil), binding.ReferencedBy...), ReferenceCount: binding.ReferenceCount,
			CandidateID: binding.CandidateID, ArtifactKey: binding.ArtifactKey, RelativePath: binding.RelativePath,
			SizeBytes: binding.SizeBytes, SHA256: binding.SHA256, SourceBytesVerified: true,
		})
	}
	if verifiedBytes != source.BoundSourceBytes {
		return Document{}, ErrSourceIdentity
	}

	sourceDocumentSHA := sha256Upper(bindingBytes)
	verificationSHA := sourceVerificationSHA256(sourceDocumentSHA, source.ExternalMasterSourceBindingSHA256, source.DestinationID, source.PlatformRequirements, verified)
	return Document{
		SchemaVersion: SchemaVersion, Provider: source.Provider, GameDomain: source.GameDomain,
		SourceBindingDocumentSHA256: sourceDocumentSHA, SourceExternalMasterSourceBindingSHA256: source.ExternalMasterSourceBindingSHA256,
		SourceExternalMasterRequirementsSHA256: source.SourceExternalMasterRequirementsSHA256, SourcePluginDependencySurfaceSHA256: source.SourcePluginDependencySurfaceSHA256,
		DestinationID: source.DestinationID, PlatformRequirements: append([]externalmasterrequirements.MasterRequirement(nil), source.PlatformRequirements...), VerifiedExternalMasters: verified,
		ExpectedPlatformMasterCount: source.ExpectedPlatformMasterCount, ExpectedExternalMasterCount: source.ExpectedExternalMasterCount,
		VerifiedExternalMasterCount: len(verified), ExternalMasterReferenceCount: source.ExternalMasterReferenceCount, VerifiedSourceBytes: verifiedBytes,
		ExactBoundSourceCoverageVerified: true, StagedSourceBytesVerified: true, SourcePathResolutionValidated: true, SourceSymlinksAndSpecialFilesRejected: true,
		DependencySetAdmissible: true, ExternalMasterResolutionAuthorized: false, ExternalMasterSourceVerificationSHA256: verificationSHA, ReadOnlyVerification: true,
		FilesystemReadsMade: true, FilesystemWritesMade: false, ProviderCallsMade: false, NetworkCallsMade: false, Installation: false, FormalProfileWrite: false,
		ModActivation: false, LOOTApply: false, LoadOrderPlanning: false, LoadOrderApply: false, RuntimeSupervisorIntegration: false, CloudAutomaticInvocation: false,
		ProductionScopeIncluded: false, DevelopmentOnly: true,
	}, nil
}

func decodeStrict(data []byte, target any) error {
	if err := jsonx.ValidateUniqueObjectKeys(data, true); err != nil {
		return ErrInvalidInput
	}
	decoder := jsonDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		return ErrInvalidInput
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		return ErrInvalidInput
	}
	return nil
}
