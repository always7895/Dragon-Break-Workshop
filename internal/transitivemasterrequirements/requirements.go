package transitivemasterrequirements

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"path"
	"strings"
	"unicode"

	"skyrimmodops/supervisor/internal/transitivemasterreview"
)

const SchemaVersion = "modops.event129-transitive-master-requirements.v1"

var (
	ErrInvalidInput        = errors.New("invalid Event129 transitive master requirements input")
	ErrUnsafeDisposition   = errors.New("unsafe Event128 transitive master disposition")
	ErrDispositionHash     = errors.New("Event128 transitive master disposition hash mismatch")
	ErrRequirementIdentity = errors.New("transitive master requirement identity mismatch")
	ErrVerificationLimit   = errors.New("transitive master requirement verification limit exceeded")
)

type Options struct {
	MaxTransitiveMasters int
	MaxMasterReferences  int
}

type Document struct {
	SchemaVersion                                string              `json:"schema_version"`
	Provider                                     string              `json:"provider"`
	GameDomain                                   string              `json:"game_domain"`
	SourceDispositionDocumentSHA256              string              `json:"source_disposition_document_sha256"`
	SourceTransitiveMasterDispositionSHA256      string              `json:"source_transitive_master_disposition_sha256"`
	SourceExternalMasterDependencyFrontierSHA256 string              `json:"source_external_master_dependency_frontier_sha256"`
	SourceExternalMasterRequirementsSHA256       string              `json:"source_external_master_requirements_sha256"`
	SourcePluginDependencySurfaceSHA256          string              `json:"source_plugin_dependency_surface_sha256"`
	DestinationID                                string              `json:"destination_id"`
	PlatformRequirements                         []MasterRequirement `json:"platform_requirements"`
	ExternalRequirements                         []MasterRequirement `json:"external_requirements"`
	BlockedRequirements                          []MasterRequirement `json:"blocked_requirements"`
	DistinctTransitiveMasterCount                int                 `json:"distinct_transitive_master_count"`
	TransitiveMasterReferenceCount               int                 `json:"transitive_master_reference_count"`
	ExpectedPlatformMasterCount                  int                 `json:"expected_platform_master_count"`
	ExpectedExternalMasterCount                  int                 `json:"expected_external_master_count"`
	BlockedDependencyCount                       int                 `json:"blocked_dependency_count"`
	DependencySetAdmissible                      bool                `json:"dependency_set_admissible"`
	ExactDispositionCoverageRevalidated          bool                `json:"exact_disposition_coverage_revalidated"`
	TransitiveMasterNameCasingUnambiguous        bool                `json:"transitive_master_name_casing_unambiguous"`
	DeterministicRequirementOrdering             bool                `json:"deterministic_requirement_ordering"`
	ExternalMasterResolutionAuthorized           bool                `json:"external_master_resolution_authorized"`
	TransitiveMasterRequirementsSHA256           string              `json:"transitive_master_requirements_sha256"`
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

func Build(dispositionBytes []byte, options Options) (Document, error) {
	if len(bytes.TrimSpace(dispositionBytes)) == 0 {
		return Document{}, ErrInvalidInput
	}
	if options.MaxTransitiveMasters <= 0 || options.MaxMasterReferences <= 0 {
		return Document{}, ErrVerificationLimit
	}

	var source transitivemasterreview.Document
	if err := decodeStrict(dispositionBytes, &source); err != nil {
		return Document{}, err
	}
	if err := validateSource(source, options); err != nil {
		return Document{}, err
	}

	platform := make([]MasterRequirement, 0, source.ExpectedPlatformMasterCount)
	external := make([]MasterRequirement, 0, source.ExpectedExternalMasterCount)
	blocked := make([]MasterRequirement, 0, source.BlockedDependencyCount)
	for _, item := range source.TransitiveDependencies {
		requirement := MasterRequirement{
			Name:           item.Name,
			ReferencedBy:   append([]string(nil), item.ReferencedBy...),
			ReferenceCount: item.ReferenceCount,
		}
		switch item.Disposition {
		case transitivemasterreview.DispositionExpectedPlatformMaster:
			platform = append(platform, requirement)
		case transitivemasterreview.DispositionExpectedExternalMaster:
			external = append(external, requirement)
		case transitivemasterreview.DispositionBlockDependency:
			blocked = append(blocked, requirement)
		default:
			return Document{}, ErrUnsafeDisposition
		}
	}

	sourceDocumentSHA := sha256Upper(dispositionBytes)
	requirementsSHA := requirementsSHA256(
		sourceDocumentSHA,
		source.TransitiveMasterDispositionSHA256,
		source.SourceExternalMasterDependencyFrontierSHA256,
		source.SourceExternalMasterRequirementsSHA256,
		source.DestinationID,
		platform,
		external,
		blocked,
	)

	return Document{
		SchemaVersion:                                SchemaVersion,
		Provider:                                     source.Provider,
		GameDomain:                                   source.GameDomain,
		SourceDispositionDocumentSHA256:              sourceDocumentSHA,
		SourceTransitiveMasterDispositionSHA256:      source.TransitiveMasterDispositionSHA256,
		SourceExternalMasterDependencyFrontierSHA256: source.SourceExternalMasterDependencyFrontierSHA256,
		SourceExternalMasterRequirementsSHA256:       source.SourceExternalMasterRequirementsSHA256,
		SourcePluginDependencySurfaceSHA256:          source.SourcePluginDependencySurfaceSHA256,
		DestinationID:                                source.DestinationID,
		PlatformRequirements:                         platform,
		ExternalRequirements:                         external,
		BlockedRequirements:                          blocked,
		DistinctTransitiveMasterCount:                source.TransitiveFrontierMasterCount,
		TransitiveMasterReferenceCount:               source.TransitiveFrontierReferenceCount,
		ExpectedPlatformMasterCount:                  source.ExpectedPlatformMasterCount,
		ExpectedExternalMasterCount:                  source.ExpectedExternalMasterCount,
		BlockedDependencyCount:                       source.BlockedDependencyCount,
		DependencySetAdmissible:                      source.BlockedDependencyCount == 0,
		ExactDispositionCoverageRevalidated:          true,
		TransitiveMasterNameCasingUnambiguous:        true,
		DeterministicRequirementOrdering:             true,
		ExternalMasterResolutionAuthorized:           false,
		TransitiveMasterRequirementsSHA256:           requirementsSHA,
		ReadOnlyPlanning:                             true,
		FilesystemReadsMade:                          false,
		FilesystemWritesMade:                         false,
		ProviderCallsMade:                            false,
		NetworkCallsMade:                             false,
		Installation:                                 false,
		FormalProfileWrite:                           false,
		ModActivation:                                false,
		LOOTApply:                                    false,
		LoadOrderPlanning:                            false,
		LoadOrderApply:                               false,
		RuntimeSupervisorIntegration:                 false,
		CloudAutomaticInvocation:                     false,
		ProductionScopeIncluded:                      false,
		DevelopmentOnly:                              true,
	}, nil
}

func validateSource(source transitivemasterreview.Document, options Options) error {
	if source.SchemaVersion != transitivemasterreview.DispositionSchemaVersion || source.Provider != "nexusmods" || !safeGameDomain(source.GameDomain) || !validDestinationID(source.DestinationID) {
		return ErrUnsafeDisposition
	}
	for _, value := range []string{
		source.DependencyFrontierDocumentSHA256,
		source.SourceExternalMasterDependencyFrontierSHA256,
		source.SourceExternalMasterRequirementsSHA256,
		source.SourcePluginDependencySurfaceSHA256,
		source.ReviewDocumentSHA256,
		source.TransitiveMasterDispositionSHA256,
	} {
		if !validUpperHex64(value) {
			return ErrUnsafeDisposition
		}
	}
	if !source.ExactFrontierCoverageReviewed || !source.FrontierNameCasingUnambiguous || !source.ReviewDecisionsComplete || source.RawReviewRationaleSerialized || source.ExternalMasterResolutionAuthorized {
		return ErrUnsafeDisposition
	}
	if source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderPlanning || source.LoadOrderApply || source.RuntimeSupervisorIntegration || source.CloudAutomaticInvocation || source.ProductionScopeIncluded || !source.DevelopmentOnly {
		return ErrUnsafeDisposition
	}
	if source.TransitiveFrontierMasterCount < 0 || source.TransitiveFrontierReferenceCount < 0 || source.ExpectedPlatformMasterCount < 0 || source.ExpectedExternalMasterCount < 0 || source.BlockedDependencyCount < 0 {
		return ErrUnsafeDisposition
	}
	if source.TransitiveFrontierMasterCount > options.MaxTransitiveMasters || source.TransitiveFrontierReferenceCount > options.MaxMasterReferences {
		return ErrVerificationLimit
	}
	if len(source.TransitiveDependencies) != source.TransitiveFrontierMasterCount || source.ExpectedPlatformMasterCount+source.ExpectedExternalMasterCount+source.BlockedDependencyCount != source.TransitiveFrontierMasterCount {
		return ErrRequirementIdentity
	}
	if source.DependencySetAdmissible != (source.BlockedDependencyCount == 0) {
		return ErrUnsafeDisposition
	}

	seenNames := make(map[string]struct{}, len(source.TransitiveDependencies))
	platformCount := 0
	externalCount := 0
	blockedCount := 0
	referenceCount := 0
	lastNameKey := ""
	for index, item := range source.TransitiveDependencies {
		nameKey := strings.ToLower(item.Name)
		if !safeMasterName(item.Name) || item.ReferenceCount <= 0 || len(item.ReferencedBy) != item.ReferenceCount {
			return ErrUnsafeDisposition
		}
		if index > 0 && nameKey <= lastNameKey {
			return ErrRequirementIdentity
		}
		lastNameKey = nameKey
		if _, exists := seenNames[nameKey]; exists {
			return ErrRequirementIdentity
		}
		seenNames[nameKey] = struct{}{}

		seenRefs := make(map[string]struct{}, len(item.ReferencedBy))
		lastRefKey := ""
		for refIndex, ref := range item.ReferencedBy {
			if !safeMasterName(ref) {
				return ErrUnsafeDisposition
			}
			refKey := strings.ToLower(ref)
			if refIndex > 0 && refKey <= lastRefKey {
				return ErrRequirementIdentity
			}
			lastRefKey = refKey
			if _, exists := seenRefs[refKey]; exists {
				return ErrRequirementIdentity
			}
			seenRefs[refKey] = struct{}{}
		}
		if item.ReferenceCount > options.MaxMasterReferences - referenceCount {
			return ErrVerificationLimit
		}
		referenceCount += item.ReferenceCount
		switch item.Disposition {
		case transitivemasterreview.DispositionExpectedPlatformMaster:
			platformCount++
		case transitivemasterreview.DispositionExpectedExternalMaster:
			externalCount++
		case transitivemasterreview.DispositionBlockDependency:
			blockedCount++
		default:
			return ErrUnsafeDisposition
		}
	}
	if platformCount != source.ExpectedPlatformMasterCount || externalCount != source.ExpectedExternalMasterCount || blockedCount != source.BlockedDependencyCount || referenceCount != source.TransitiveFrontierReferenceCount {
		return ErrRequirementIdentity
	}
	if dispositionSHA256(source) != source.TransitiveMasterDispositionSHA256 {
		return ErrDispositionHash
	}
	return nil
}

func dispositionSHA256(source transitivemasterreview.Document) string {
	hash := sha256.New()
	writeHashField(hash, source.DependencyFrontierDocumentSHA256)
	writeHashField(hash, source.SourceExternalMasterDependencyFrontierSHA256)
	writeHashField(hash, source.ReviewDocumentSHA256)
	for _, item := range source.TransitiveDependencies {
		writeHashField(hash, item.Name)
		writeHashField(hash, item.Disposition)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func requirementsSHA256(sourceDocumentSHA, dispositionSHA, frontierSHA, externalRequirementsSHA, destinationID string, groups ...[]MasterRequirement) string {
	hash := sha256.New()
	writeHashField(hash, sourceDocumentSHA)
	writeHashField(hash, dispositionSHA)
	writeHashField(hash, frontierSHA)
	writeHashField(hash, externalRequirementsSHA)
	writeHashField(hash, destinationID)
	labels := []string{"platform", "external", "blocked"}
	for index, group := range groups {
		writeHashField(hash, labels[index])
		for _, item := range group {
			writeHashField(hash, item.Name)
			for _, ref := range item.ReferencedBy {
				writeHashField(hash, ref)
			}
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func decodeStrict(data []byte, target any) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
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

func sha256Upper(data []byte) string {
	digest := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(digest[:]))
}

func writeHashField(hash io.Writer, value string) {
	_, _ = hash.Write([]byte(value))
	_, _ = hash.Write([]byte{0})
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

func safeGameDomain(value string) bool {
	if value == "" || len(value) > 128 {
		return false
	}
	for _, r := range value {
		if !((r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') || r == '-') {
			return false
		}
	}
	return true
}

func validDestinationID(value string) bool {
	const prefix = "modops-dev-"
	if !strings.HasPrefix(value, prefix) || len(value) != len(prefix)+32 {
		return false
	}
	for _, r := range value[len(prefix):] {
		if !((r >= '0' && r <= '9') || (r >= 'a' && r <= 'f')) {
			return false
		}
	}
	return true
}

func safeMasterName(value string) bool {
	if value == "" || len(value) > 260 || strings.ContainsAny(value, "/\\:") || strings.HasSuffix(value, ".") || strings.HasSuffix(value, " ") {
		return false
	}
	for _, r := range value {
		if r < 32 || unicode.IsControl(r) {
			return false
		}
	}
	ext := strings.ToLower(path.Ext(value))
	return ext == ".esm" || ext == ".esp" || ext == ".esl"
}