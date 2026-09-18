package transitivemastersourcebinding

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
	"unicode/utf8"

	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/transitivemasterrequirements"
)

const (
	SchemaVersion       = "modops.event130-transitive-master-source-binding.v1"
	ReviewSchemaVersion = "modops.event130-transitive-master-source-review.v1"

	DecisionBindStagedSource = "bind_staged_source"
	DecisionBlockRequirement = "block_requirement"
)

var (
	ErrInvalidInput       = errors.New("invalid Event130 transitive master source binding input")
	ErrUnsafeRequirements = errors.New("unsafe Event129 transitive master requirements")
	ErrRequirementsHash   = errors.New("Event129 transitive master requirements hash mismatch")
	ErrReviewCoverage     = errors.New("transitive master source review coverage mismatch")
	ErrUnsafeReview       = errors.New("unsafe transitive master source review")
	ErrSourceIdentity     = errors.New("transitive master staged source identity mismatch")
	ErrVerificationLimit  = errors.New("transitive master source binding verification limit exceeded")
)

type Options struct {
	MaxTransitiveMasters int
	MaxMasterReferences  int
	MaxSourceBytes       int64
	MaxTotalBoundBytes   int64
	MaxRationaleBytes    int
}

type ReviewDocument struct {
	SchemaVersion                            string          `json:"schema_version"`
	RequirementsDocumentSHA256               string          `json:"requirements_document_sha256"`
	SourceTransitiveMasterRequirementsSHA256 string          `json:"source_transitive_master_requirements_sha256"`
	BindingReviews                           []BindingReview `json:"binding_reviews"`
}

type BindingReview struct {
	MasterName   string `json:"master_name"`
	Decision     string `json:"decision"`
	CandidateID  string `json:"candidate_id"`
	ArtifactKey  string `json:"artifact_key"`
	RelativePath string `json:"relative_path"`
	SizeBytes    int64  `json:"size_bytes"`
	SHA256       string `json:"sha256"`
	Reviewed     bool   `json:"reviewed"`
	Rationale    string `json:"rationale"`
}

type Document struct {
	SchemaVersion                                string                                           `json:"schema_version"`
	Provider                                     string                                           `json:"provider"`
	GameDomain                                   string                                           `json:"game_domain"`
	SourceRequirementsDocumentSHA256             string                                           `json:"source_requirements_document_sha256"`
	SourceTransitiveMasterRequirementsSHA256     string                                           `json:"source_transitive_master_requirements_sha256"`
	SourceTransitiveMasterDispositionSHA256      string                                           `json:"source_transitive_master_disposition_sha256"`
	SourceExternalMasterDependencyFrontierSHA256 string                                           `json:"source_external_master_dependency_frontier_sha256"`
	SourceExternalMasterRequirementsSHA256       string                                           `json:"source_external_master_requirements_sha256"`
	SourcePluginDependencySurfaceSHA256          string                                           `json:"source_plugin_dependency_surface_sha256"`
	DestinationID                                string                                           `json:"destination_id"`
	ReviewDocumentSHA256                         string                                           `json:"review_document_sha256"`
	PlatformRequirements                         []transitivemasterrequirements.MasterRequirement `json:"platform_requirements"`
	ExternalBindings                             []SourceBinding                                  `json:"external_bindings"`
	UpstreamBlockedRequirements                  []transitivemasterrequirements.MasterRequirement `json:"upstream_blocked_requirements"`
	DistinctTransitiveMasterCount                int                                              `json:"distinct_transitive_master_count"`
	ExpectedPlatformMasterCount                  int                                              `json:"expected_platform_master_count"`
	ExpectedExternalMasterCount                  int                                              `json:"expected_external_master_count"`
	UpstreamBlockedDependencyCount               int                                              `json:"upstream_blocked_dependency_count"`
	BoundExternalMasterCount                     int                                              `json:"bound_external_master_count"`
	ReviewBlockedExternalMasterCount             int                                              `json:"review_blocked_external_master_count"`
	TransitiveMasterReferenceCount               int                                              `json:"transitive_master_reference_count"`
	BoundSourceBytes                             int64                                            `json:"bound_source_bytes"`
	ExactExternalRequirementCoverageReviewed     bool                                             `json:"exact_external_requirement_coverage_reviewed"`
	SourceIdentityBindingsComplete               bool                                             `json:"source_identity_bindings_complete"`
	RawReviewRationaleSerialized                 bool                                             `json:"raw_review_rationale_serialized"`
	StagedSourceBytesVerified                    bool                                             `json:"staged_source_bytes_verified"`
	DependencySetAdmissible                      bool                                             `json:"dependency_set_admissible"`
	ExternalMasterResolutionAuthorized           bool                                             `json:"external_master_resolution_authorized"`
	TransitiveMasterSourceBindingSHA256          string                                           `json:"transitive_master_source_binding_sha256"`
	ReadOnlyReview                               bool                                             `json:"read_only_review"`
	FilesystemReadsMade                          bool                                             `json:"filesystem_reads_made"`
	FilesystemWritesMade                         bool                                             `json:"filesystem_writes_made"`
	ProviderCallsMade                            bool                                             `json:"provider_calls_made"`
	NetworkCallsMade                             bool                                             `json:"network_calls_made"`
	Installation                                 bool                                             `json:"installation_authorized"`
	FormalProfileWrite                           bool                                             `json:"formal_profile_write_authorized"`
	ModActivation                                bool                                             `json:"mod_activation_authorized"`
	LOOTApply                                    bool                                             `json:"loot_apply_authorized"`
	LoadOrderPlanning                            bool                                             `json:"load_order_planning_authorized"`
	LoadOrderApply                               bool                                             `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegration                 bool                                             `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation                     bool                                             `json:"cloud_automatic_invocation"`
	ProductionScopeIncluded                      bool                                             `json:"production_scope_included"`
	DevelopmentOnly                              bool                                             `json:"development_only"`
}

type SourceBinding struct {
	MasterName     string   `json:"master_name"`
	ReferencedBy   []string `json:"referenced_by"`
	ReferenceCount int      `json:"reference_count"`
	Decision       string   `json:"decision"`
	SourceBound    bool     `json:"source_bound"`
	CandidateID    string   `json:"candidate_id"`
	ArtifactKey    string   `json:"artifact_key"`
	RelativePath   string   `json:"relative_path"`
	SizeBytes      int64    `json:"size_bytes"`
	SHA256         string   `json:"sha256"`
}

func Build(requirementsBytes, reviewBytes []byte, options Options) (Document, error) {
	if len(bytes.TrimSpace(requirementsBytes)) == 0 || len(bytes.TrimSpace(reviewBytes)) == 0 {
		return Document{}, ErrInvalidInput
	}
	if options.MaxTransitiveMasters <= 0 || options.MaxMasterReferences <= 0 || options.MaxSourceBytes <= 0 || options.MaxTotalBoundBytes <= 0 || options.MaxRationaleBytes <= 0 {
		return Document{}, ErrVerificationLimit
	}

	var source transitivemasterrequirements.Document
	if err := decodeStrict(requirementsBytes, &source); err != nil {
		return Document{}, err
	}
	if err := validateRequirements(source, options); err != nil {
		return Document{}, err
	}

	var review ReviewDocument
	if err := decodeStrict(reviewBytes, &review); err != nil {
		return Document{}, err
	}
	sourceDocumentSHA := sha256Upper(requirementsBytes)
	if err := validateReview(source, sourceDocumentSHA, review, options); err != nil {
		return Document{}, err
	}

	bindings := make([]SourceBinding, 0, len(source.ExternalRequirements))
	seenSources := make(map[string]struct{}, len(source.ExternalRequirements))
	var boundBytes int64
	boundCount := 0
	reviewBlockedCount := 0
	for index, requirement := range source.ExternalRequirements {
		item := review.BindingReviews[index]
		binding := SourceBinding{
			MasterName:     requirement.Name,
			ReferencedBy:   append([]string(nil), requirement.ReferencedBy...),
			ReferenceCount: requirement.ReferenceCount,
			Decision:       item.Decision,
		}
		switch item.Decision {
		case DecisionBindStagedSource:
			if item.SizeBytes > options.MaxSourceBytes || item.SizeBytes > options.MaxTotalBoundBytes-boundBytes {
				return Document{}, ErrVerificationLimit
			}
			sourceKey := strings.ToUpper(item.ArtifactKey) + "\x00" + strings.ToLower(item.RelativePath)
			if _, exists := seenSources[sourceKey]; exists {
				return Document{}, ErrSourceIdentity
			}
			seenSources[sourceKey] = struct{}{}
			boundBytes += item.SizeBytes
			boundCount++
			binding.SourceBound = true
			binding.CandidateID = item.CandidateID
			binding.ArtifactKey = item.ArtifactKey
			binding.RelativePath = item.RelativePath
			binding.SizeBytes = item.SizeBytes
			binding.SHA256 = item.SHA256
		case DecisionBlockRequirement:
			reviewBlockedCount++
		default:
			return Document{}, ErrUnsafeReview
		}
		bindings = append(bindings, binding)
	}

	reviewDocumentSHA := sha256Upper(reviewBytes)
	complete := boundCount == len(source.ExternalRequirements) && reviewBlockedCount == 0
	admissible := source.DependencySetAdmissible && complete
	bindingSHA := sourceBindingSHA256(sourceDocumentSHA, source.TransitiveMasterRequirementsSHA256, reviewDocumentSHA, source.DestinationID, source.PlatformRequirements, bindings, source.BlockedRequirements)

	return Document{
		SchemaVersion:                                SchemaVersion,
		Provider:                                     source.Provider,
		GameDomain:                                   source.GameDomain,
		SourceRequirementsDocumentSHA256:             sourceDocumentSHA,
		SourceTransitiveMasterRequirementsSHA256:     source.TransitiveMasterRequirementsSHA256,
		SourceTransitiveMasterDispositionSHA256:      source.SourceTransitiveMasterDispositionSHA256,
		SourceExternalMasterDependencyFrontierSHA256: source.SourceExternalMasterDependencyFrontierSHA256,
		SourceExternalMasterRequirementsSHA256:       source.SourceExternalMasterRequirementsSHA256,
		SourcePluginDependencySurfaceSHA256:          source.SourcePluginDependencySurfaceSHA256,
		DestinationID:                                source.DestinationID,
		ReviewDocumentSHA256:                         reviewDocumentSHA,
		PlatformRequirements:                         append([]transitivemasterrequirements.MasterRequirement(nil), source.PlatformRequirements...),
		ExternalBindings:                             bindings,
		UpstreamBlockedRequirements:                  append([]transitivemasterrequirements.MasterRequirement(nil), source.BlockedRequirements...),
		DistinctTransitiveMasterCount:                source.DistinctTransitiveMasterCount,
		ExpectedPlatformMasterCount:                  source.ExpectedPlatformMasterCount,
		ExpectedExternalMasterCount:                  source.ExpectedExternalMasterCount,
		UpstreamBlockedDependencyCount:               source.BlockedDependencyCount,
		BoundExternalMasterCount:                     boundCount,
		ReviewBlockedExternalMasterCount:             reviewBlockedCount,
		TransitiveMasterReferenceCount:               source.TransitiveMasterReferenceCount,
		BoundSourceBytes:                             boundBytes,
		ExactExternalRequirementCoverageReviewed:     true,
		SourceIdentityBindingsComplete:               complete,
		RawReviewRationaleSerialized:                 false,
		StagedSourceBytesVerified:                    false,
		DependencySetAdmissible:                      admissible,
		ExternalMasterResolutionAuthorized:           false,
		TransitiveMasterSourceBindingSHA256:          bindingSHA,
		ReadOnlyReview:                               true,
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

func validateRequirements(source transitivemasterrequirements.Document, options Options) error {
	if source.SchemaVersion != transitivemasterrequirements.SchemaVersion || source.Provider != "nexusmods" || !safeGameDomain(source.GameDomain) || !validDestinationID(source.DestinationID) {
		return ErrUnsafeRequirements
	}
	for _, value := range []string{source.SourceDispositionDocumentSHA256, source.SourceTransitiveMasterDispositionSHA256, source.SourceExternalMasterDependencyFrontierSHA256, source.SourceExternalMasterRequirementsSHA256, source.SourcePluginDependencySurfaceSHA256, source.TransitiveMasterRequirementsSHA256} {
		if !validUpperHex64(value) {
			return ErrUnsafeRequirements
		}
	}
	if !source.ExactDispositionCoverageRevalidated || !source.TransitiveMasterNameCasingUnambiguous || !source.DeterministicRequirementOrdering || source.ExternalMasterResolutionAuthorized || !source.ReadOnlyPlanning {
		return ErrUnsafeRequirements
	}
	if source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderPlanning || source.LoadOrderApply || source.RuntimeSupervisorIntegration || source.CloudAutomaticInvocation || source.ProductionScopeIncluded || !source.DevelopmentOnly {
		return ErrUnsafeRequirements
	}
	if source.DistinctTransitiveMasterCount < 0 || source.TransitiveMasterReferenceCount < 0 || source.ExpectedPlatformMasterCount < 0 || source.ExpectedExternalMasterCount < 0 || source.BlockedDependencyCount < 0 {
		return ErrUnsafeRequirements
	}
	if source.DistinctTransitiveMasterCount > options.MaxTransitiveMasters || source.TransitiveMasterReferenceCount > options.MaxMasterReferences {
		return ErrVerificationLimit
	}
	if len(source.PlatformRequirements) != source.ExpectedPlatformMasterCount || len(source.ExternalRequirements) != source.ExpectedExternalMasterCount || len(source.BlockedRequirements) != source.BlockedDependencyCount {
		return ErrSourceIdentity
	}
	if source.ExpectedPlatformMasterCount+source.ExpectedExternalMasterCount+source.BlockedDependencyCount != source.DistinctTransitiveMasterCount {
		return ErrSourceIdentity
	}
	if source.DependencySetAdmissible != (source.BlockedDependencyCount == 0) {
		return ErrUnsafeRequirements
	}

	seen := make(map[string]struct{}, source.DistinctTransitiveMasterCount)
	references := 0
	for _, group := range [][]transitivemasterrequirements.MasterRequirement{source.PlatformRequirements, source.ExternalRequirements, source.BlockedRequirements} {
		lastName := ""
		for index, requirement := range group {
			nameKey := strings.ToLower(requirement.Name)
			if !safeMasterName(requirement.Name) || requirement.ReferenceCount <= 0 || len(requirement.ReferencedBy) != requirement.ReferenceCount {
				return ErrUnsafeRequirements
			}
			if index > 0 && nameKey <= lastName {
				return ErrSourceIdentity
			}
			lastName = nameKey
			if _, exists := seen[nameKey]; exists {
				return ErrSourceIdentity
			}
			seen[nameKey] = struct{}{}
			lastRef := ""
			seenRefs := make(map[string]struct{}, len(requirement.ReferencedBy))
			for refIndex, ref := range requirement.ReferencedBy {
				if !safeMasterName(ref) {
					return ErrUnsafeRequirements
				}
				refKey := strings.ToLower(ref)
				if refIndex > 0 && refKey <= lastRef {
					return ErrSourceIdentity
				}
				lastRef = refKey
				if _, exists := seenRefs[refKey]; exists {
					return ErrSourceIdentity
				}
				seenRefs[refKey] = struct{}{}
			}
			if requirement.ReferenceCount > options.MaxMasterReferences-references {
				return ErrVerificationLimit
			}
			references += requirement.ReferenceCount
		}
	}
	if len(seen) != source.DistinctTransitiveMasterCount || references != source.TransitiveMasterReferenceCount {
		return ErrSourceIdentity
	}
	if requirementsSHA256(source) != source.TransitiveMasterRequirementsSHA256 {
		return ErrRequirementsHash
	}
	return nil
}

func validateReview(source transitivemasterrequirements.Document, sourceDocumentSHA string, review ReviewDocument, options Options) error {
	if review.SchemaVersion != ReviewSchemaVersion || review.RequirementsDocumentSHA256 != sourceDocumentSHA || review.SourceTransitiveMasterRequirementsSHA256 != source.TransitiveMasterRequirementsSHA256 || len(review.BindingReviews) != len(source.ExternalRequirements) {
		return ErrReviewCoverage
	}
	for index, requirement := range source.ExternalRequirements {
		item := review.BindingReviews[index]
		if item.MasterName != requirement.Name || !item.Reviewed || !validRationale(item.Rationale, options.MaxRationaleBytes) {
			return ErrReviewCoverage
		}
		switch item.Decision {
		case DecisionBindStagedSource:
			if !validCandidateID(item.CandidateID) || !validUpperHex64(item.ArtifactKey) || !safeRelative(item.RelativePath) || item.SizeBytes <= 0 || item.SizeBytes > options.MaxSourceBytes || !validUpperHex64(item.SHA256) {
				return ErrUnsafeReview
			}
			if !strings.EqualFold(path.Base(item.RelativePath), item.MasterName) {
				return ErrSourceIdentity
			}
		case DecisionBlockRequirement:
			if item.CandidateID != "" || item.ArtifactKey != "" || item.RelativePath != "" || item.SizeBytes != 0 || item.SHA256 != "" {
				return ErrUnsafeReview
			}
		default:
			return ErrUnsafeReview
		}
	}
	return nil
}

func requirementsSHA256(source transitivemasterrequirements.Document) string {
	hash := sha256.New()
	writeHashField(hash, source.SourceDispositionDocumentSHA256)
	writeHashField(hash, source.SourceTransitiveMasterDispositionSHA256)
	writeHashField(hash, source.SourceExternalMasterDependencyFrontierSHA256)
	writeHashField(hash, source.SourceExternalMasterRequirementsSHA256)
	writeHashField(hash, source.DestinationID)
	labels := []string{"platform", "external", "blocked"}
	groups := [][]transitivemasterrequirements.MasterRequirement{source.PlatformRequirements, source.ExternalRequirements, source.BlockedRequirements}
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

func sourceBindingSHA256(sourceDocumentSHA, sourceRequirementsSHA, reviewDocumentSHA, destinationID string, platform []transitivemasterrequirements.MasterRequirement, bindings []SourceBinding, blocked []transitivemasterrequirements.MasterRequirement) string {
	hash := sha256.New()
	writeHashField(hash, sourceDocumentSHA)
	writeHashField(hash, sourceRequirementsSHA)
	writeHashField(hash, reviewDocumentSHA)
	writeHashField(hash, destinationID)
	writeHashField(hash, "platform")
	for _, item := range platform {
		writeHashField(hash, item.Name)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	writeHashField(hash, "external_bindings")
	for _, item := range bindings {
		writeHashField(hash, item.MasterName)
		writeHashField(hash, item.Decision)
		writeHashField(hash, item.CandidateID)
		writeHashField(hash, item.ArtifactKey)
		writeHashField(hash, item.RelativePath)
		writeHashField(hash, decimalInt64(item.SizeBytes))
		writeHashField(hash, item.SHA256)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	writeHashField(hash, "upstream_blocked")
	for _, item := range blocked {
		writeHashField(hash, item.Name)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func decodeStrict(data []byte, target any) error {
	if err := jsonx.ValidateUniqueObjectKeys(data, true); err != nil {
		return ErrInvalidInput
	}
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
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func writeHashField(hash io.Writer, value string) {
	_, _ = hash.Write([]byte(value))
	_, _ = hash.Write([]byte{0})
}

func decimalInt64(value int64) string {
	if value == 0 {
		return "0"
	}
	var digits [20]byte
	index := len(digits)
	for value > 0 {
		index--
		digits[index] = byte('0' + value%10)
		value /= 10
	}
	return string(digits[index:])
}

func validRationale(value string, maxBytes int) bool {
	return utf8.ValidString(value) && strings.TrimSpace(value) != "" && len([]byte(value)) <= maxBytes
}

func validCandidateID(value string) bool {
	if len(value) == 0 || len(value) > 128 {
		return false
	}
	for _, r := range value {
		if !((r >= 'a' && r <= 'z') || (r >= 'A' && r <= 'Z') || (r >= '0' && r <= '9') || r == '.' || r == '_' || r == '-') {
			return false
		}
	}
	return true
}

func safeGameDomain(value string) bool {
	if value == "" || len(value) > 128 || strings.HasPrefix(value, "-") || strings.HasSuffix(value, "-") {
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
	if len(value) != len(prefix)+32 || !strings.HasPrefix(value, prefix) {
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
	if value == "" || len(value) > 260 || strings.ContainsAny(value, `/\:`) || strings.HasSuffix(value, ".") || strings.HasSuffix(value, " ") || !utf8.ValidString(value) {
		return false
	}
	for _, r := range value {
		if r < 32 || unicode.IsControl(r) {
			return false
		}
	}
	switch strings.ToLower(path.Ext(value)) {
	case ".esm", ".esp", ".esl":
		return safeSegment(value)
	default:
		return false
	}
}

func safeRelative(value string) bool {
	if value == "" || strings.Contains(value, `\`) || strings.Contains(value, ":") || strings.HasPrefix(value, "/") || path.Clean(value) != value || value == "." {
		return false
	}
	for _, segment := range strings.Split(value, "/") {
		if !safeSegment(segment) {
			return false
		}
	}
	return true
}

func safeSegment(value string) bool {
	if value == "" || value == "." || value == ".." || strings.HasSuffix(value, ".") || strings.HasSuffix(value, " ") || !utf8.ValidString(value) {
		return false
	}
	for _, r := range value {
		if r < 32 || strings.ContainsRune(`<>:"/\|?*`, r) {
			return false
		}
	}
	base := strings.ToUpper(value)
	if i := strings.IndexByte(base, '.'); i >= 0 {
		base = base[:i]
	}
	base = strings.TrimRight(base, " ")
	switch base {
	case "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9", "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9", "COM¹", "COM²", "COM³", "LPT¹", "LPT²", "LPT³":
		return false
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
