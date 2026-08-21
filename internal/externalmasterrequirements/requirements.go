package externalmasterrequirements

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"io"
	"path"
	"strings"
	"unicode/utf8"
)

const (
	SchemaVersion = "modops.event124-external-master-requirements.v1"

	dispositionSchemaVersion = "modops.event123-external-master-disposition.v1"
	providerNexusMods        = "nexusmods"

	DispositionExpectedPlatformMaster = "expected_platform_master"
	DispositionExpectedExternalMaster = "expected_external_master"
	DispositionBlockDependency        = "block_dependency"
)

var (
	ErrInvalidInput        = errors.New("invalid Event124 external master requirements input")
	ErrUnsafeDisposition   = errors.New("unsafe Event123 external master disposition")
	ErrDispositionHash     = errors.New("Event123 external master disposition hash mismatch")
	ErrRequirementIdentity = errors.New("external master requirement identity mismatch")
	ErrVerificationLimit   = errors.New("external master requirement verification limit exceeded")
)

type Options struct {
	MaxDistinctExternalMasters int
	MaxMasterReferences        int
}

type SourceDisposition struct {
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

type Document struct {
	SchemaVersion                         string              `json:"schema_version"`
	Provider                              string              `json:"provider"`
	GameDomain                            string              `json:"game_domain"`
	SourceDispositionDocumentSHA256       string              `json:"source_disposition_document_sha256"`
	SourceExternalMasterDispositionSHA256 string              `json:"source_external_master_disposition_sha256"`
	SourcePluginDependencySurfaceSHA256   string              `json:"source_plugin_dependency_surface_sha256"`
	DestinationID                         string              `json:"destination_id"`
	PlatformRequirements                  []MasterRequirement `json:"platform_requirements"`
	ExternalRequirements                  []MasterRequirement `json:"external_requirements"`
	BlockedRequirements                   []MasterRequirement `json:"blocked_requirements"`
	DistinctExternalMasterCount           int                 `json:"distinct_external_master_count"`
	ExternalMasterReferenceCount          int                 `json:"external_master_reference_count"`
	ExpectedPlatformMasterCount           int                 `json:"expected_platform_master_count"`
	ExpectedExternalMasterCount           int                 `json:"expected_external_master_count"`
	BlockedExternalMasterCount            int                 `json:"blocked_external_master_count"`
	DependencySetAdmissible               bool                `json:"dependency_set_admissible"`
	ExactDispositionCoverageRevalidated   bool                `json:"exact_disposition_coverage_revalidated"`
	ExternalMasterNameCasingUnambiguous   bool                `json:"external_master_name_casing_unambiguous"`
	DeterministicRequirementOrdering      bool                `json:"deterministic_requirement_ordering"`
	ExternalMasterResolutionAuthorized    bool                `json:"external_master_resolution_authorized"`
	ExternalMasterRequirementsSHA256      string              `json:"external_master_requirements_sha256"`
	ReadOnlyPlanning                      bool                `json:"read_only_planning"`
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

type MasterRequirement struct {
	Name           string   `json:"name"`
	ReferencedBy   []string `json:"referenced_by"`
	ReferenceCount int      `json:"reference_count"`
}

func Build(dispositionBytes []byte, options Options) (Document, error) {
	if len(bytes.TrimSpace(dispositionBytes)) == 0 {
		return Document{}, ErrInvalidInput
	}
	if options.MaxDistinctExternalMasters <= 0 || options.MaxMasterReferences <= 0 {
		return Document{}, ErrVerificationLimit
	}

	var source SourceDisposition
	if err := decodeStrict(dispositionBytes, &source); err != nil {
		return Document{}, err
	}
	if err := validateSource(source, options); err != nil {
		return Document{}, err
	}

	platform := make([]MasterRequirement, 0, source.ExpectedPlatformMasterCount)
	external := make([]MasterRequirement, 0, source.ExpectedExternalMasterCount)
	blocked := make([]MasterRequirement, 0, source.BlockedExternalMasterCount)
	for _, item := range source.ExternalMasters {
		requirement := MasterRequirement{
			Name:           item.Name,
			ReferencedBy:   append([]string(nil), item.ReferencedBy...),
			ReferenceCount: item.ReferenceCount,
		}
		switch item.Disposition {
		case DispositionExpectedPlatformMaster:
			platform = append(platform, requirement)
		case DispositionExpectedExternalMaster:
			external = append(external, requirement)
		case DispositionBlockDependency:
			blocked = append(blocked, requirement)
		default:
			return Document{}, ErrUnsafeDisposition
		}
	}

	sourceDocumentSHA := sha256Upper(dispositionBytes)
	requirementsSHA := requirementsSHA256(
		sourceDocumentSHA,
		source.ExternalMasterDispositionSHA256,
		source.SourcePluginDependencySurfaceSHA256,
		source.DestinationID,
		platform,
		external,
		blocked,
	)

	return Document{
		SchemaVersion:                         SchemaVersion,
		Provider:                              source.Provider,
		GameDomain:                            source.GameDomain,
		SourceDispositionDocumentSHA256:       sourceDocumentSHA,
		SourceExternalMasterDispositionSHA256: source.ExternalMasterDispositionSHA256,
		SourcePluginDependencySurfaceSHA256:   source.SourcePluginDependencySurfaceSHA256,
		DestinationID:                         source.DestinationID,
		PlatformRequirements:                  platform,
		ExternalRequirements:                  external,
		BlockedRequirements:                   blocked,
		DistinctExternalMasterCount:           source.DistinctExternalMasterCount,
		ExternalMasterReferenceCount:          source.ExternalMasterReferenceCount,
		ExpectedPlatformMasterCount:           source.ExpectedPlatformMasterCount,
		ExpectedExternalMasterCount:           source.ExpectedExternalMasterCount,
		BlockedExternalMasterCount:            source.BlockedExternalMasterCount,
		DependencySetAdmissible:               source.BlockedExternalMasterCount == 0,
		ExactDispositionCoverageRevalidated:   true,
		ExternalMasterNameCasingUnambiguous:   true,
		DeterministicRequirementOrdering:      true,
		ExternalMasterResolutionAuthorized:    false,
		ExternalMasterRequirementsSHA256:      requirementsSHA,
		ReadOnlyPlanning:                      true,
		FilesystemReadsMade:                   false,
		FilesystemWritesMade:                  false,
		ProviderCallsMade:                     false,
		NetworkCallsMade:                      false,
		Installation:                          false,
		FormalProfileWrite:                    false,
		ModActivation:                         false,
		LOOTApply:                             false,
		LoadOrderPlanning:                     false,
		LoadOrderApply:                        false,
		RuntimeSupervisorIntegration:          false,
		CloudAutomaticInvocation:              false,
		ProductionScopeIncluded:               false,
		DevelopmentOnly:                       true,
	}, nil
}

func validateSource(source SourceDisposition, options Options) error {
	if source.SchemaVersion != dispositionSchemaVersion || source.Provider != providerNexusMods || !validGameDomain(source.GameDomain) || !validDestinationID(source.DestinationID) {
		return ErrUnsafeDisposition
	}
	for _, value := range []string{
		source.PluginDependencySurfaceDocumentSHA256,
		source.SourcePluginDependencySurfaceSHA256,
		source.ReviewDocumentSHA256,
		source.ExternalMasterDispositionSHA256,
	} {
		if !validUpperHex64(value) {
			return ErrUnsafeDisposition
		}
	}
	if !source.ExactExternalMasterCoverageReviewed || !source.ExternalMasterNameCasingUnambiguous || !source.ReviewDecisionsComplete || source.RawReviewRationaleSerialized || source.ExternalMasterResolutionAuthorized || !source.ReadOnlyReview {
		return ErrUnsafeDisposition
	}
	if source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderPlanning || source.LoadOrderApply || source.RuntimeSupervisorIntegration || source.CloudAutomaticInvocation || source.ProductionScopeIncluded || !source.DevelopmentOnly {
		return ErrUnsafeDisposition
	}
	if source.DistinctExternalMasterCount < 0 || source.ExternalMasterReferenceCount < 0 || source.ExpectedPlatformMasterCount < 0 || source.ExpectedExternalMasterCount < 0 || source.BlockedExternalMasterCount < 0 {
		return ErrUnsafeDisposition
	}
	if source.DistinctExternalMasterCount > options.MaxDistinctExternalMasters || source.ExternalMasterReferenceCount > options.MaxMasterReferences {
		return ErrVerificationLimit
	}
	if len(source.ExternalMasters) != source.DistinctExternalMasterCount || source.ExpectedPlatformMasterCount+source.ExpectedExternalMasterCount+source.BlockedExternalMasterCount != source.DistinctExternalMasterCount {
		return ErrRequirementIdentity
	}

	seenNames := make(map[string]struct{}, len(source.ExternalMasters))
	platformCount := 0
	externalCount := 0
	blockedCount := 0
	referenceCount := 0
	lastNameKey := ""
	for index, item := range source.ExternalMasters {
		nameKey := strings.ToLower(item.Name)
		if strings.TrimSpace(item.Name) == "" || len(item.Name) > 260 || !windowsSafePluginName(item.Name) || item.ReferenceCount <= 0 || len(item.ReferencedBy) != item.ReferenceCount {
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
		lastRef := ""
		for refIndex, ref := range item.ReferencedBy {
			if !windowsSafeRelative(ref) {
				return ErrUnsafeDisposition
			}
			refKey := strings.ToLower(ref)
			if refIndex > 0 && refKey <= lastRef {
				return ErrRequirementIdentity
			}
			lastRef = refKey
			if _, exists := seenRefs[refKey]; exists {
				return ErrRequirementIdentity
			}
			seenRefs[refKey] = struct{}{}
		}
		referenceCount += item.ReferenceCount
		if referenceCount > options.MaxMasterReferences {
			return ErrVerificationLimit
		}
		switch item.Disposition {
		case DispositionExpectedPlatformMaster:
			platformCount++
		case DispositionExpectedExternalMaster:
			externalCount++
		case DispositionBlockDependency:
			blockedCount++
		default:
			return ErrUnsafeDisposition
		}
	}
	if platformCount != source.ExpectedPlatformMasterCount || externalCount != source.ExpectedExternalMasterCount || blockedCount != source.BlockedExternalMasterCount || referenceCount != source.ExternalMasterReferenceCount {
		return ErrRequirementIdentity
	}
	if dispositionSHA256(source) != source.ExternalMasterDispositionSHA256 {
		return ErrDispositionHash
	}
	return nil
}

func dispositionSHA256(source SourceDisposition) string {
	hash := sha256.New()
	writeHashField(hash, source.PluginDependencySurfaceDocumentSHA256)
	writeHashField(hash, source.SourcePluginDependencySurfaceSHA256)
	writeHashField(hash, source.DestinationID)
	writeHashField(hash, source.ReviewDocumentSHA256)
	for _, item := range source.ExternalMasters {
		writeHashField(hash, item.Name)
		writeHashField(hash, item.Disposition)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func requirementsSHA256(sourceDocumentSHA, dispositionSHA, dependencySurfaceSHA, destinationID string, groups ...[]MasterRequirement) string {
	hash := sha256.New()
	writeHashField(hash, sourceDocumentSHA)
	writeHashField(hash, dispositionSHA)
	writeHashField(hash, dependencySurfaceSHA)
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

func writeHashField(writer io.Writer, value string) {
	_, _ = io.WriteString(writer, value)
	_, _ = writer.Write([]byte{0})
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

func validGameDomain(value string) bool {
	if value == "" {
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

func windowsSafePluginName(value string) bool {
	if value == "" || !utf8.ValidString(value) || strings.ContainsAny(value, `/\\:`) || strings.TrimRight(value, ". ") != value || windowsReservedSegment(value) {
		return false
	}
	for _, r := range value {
		if r < 0x20 || strings.ContainsRune(`<>:"\\|?*`, r) {
			return false
		}
	}
	ext := strings.ToLower(path.Ext(value))
	return ext == ".esm" || ext == ".esp" || ext == ".esl"
}

func windowsSafeRelative(value string) bool {
	if !safeSlashRelative(value) || !utf8.ValidString(value) || len(value) > 4096 {
		return false
	}
	for _, segment := range strings.Split(value, "/") {
		if segment == "" || strings.TrimRight(segment, ". ") != segment || windowsReservedSegment(segment) {
			return false
		}
		for _, r := range segment {
			if r < 0x20 || strings.ContainsRune(`<>:"\\|?*`, r) {
				return false
			}
		}
	}
	return true
}

func windowsReservedSegment(segment string) bool {
	base := strings.ToUpper(segment)
	if dot := strings.IndexByte(base, '.'); dot >= 0 {
		base = base[:dot]
	}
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
