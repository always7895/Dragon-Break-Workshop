package externalmasterreview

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
	"unicode/utf8"

	"skyrimmodops/supervisor/internal/plugindependency"
)

const (
	ReviewSchemaVersion      = "modops.event123-external-master-review.v1"
	DispositionSchemaVersion = "modops.event123-external-master-disposition.v1"

	DispositionExpectedPlatformMaster = "expected_platform_master"
	DispositionExpectedExternalMaster = "expected_external_master"
	DispositionBlockDependency         = "block_dependency"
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
	SchemaVersion                               string              `json:"schema_version"`
	Provider                                    string              `json:"provider"`
	GameDomain                                  string              `json:"game_domain"`
	PluginDependencySurfaceDocumentSHA256       string              `json:"plugin_dependency_surface_document_sha256"`
	SourcePluginDependencySurfaceSHA256         string              `json:"source_plugin_dependency_surface_sha256"`
	DestinationID                               string              `json:"destination_id"`
	ReviewDocumentSHA256                        string              `json:"review_document_sha256"`
	ExternalMasters                             []MasterDisposition `json:"external_masters"`
	DistinctExternalMasterCount                 int                 `json:"distinct_external_master_count"`
	ExternalMasterReferenceCount                int                 `json:"external_master_reference_count"`
	ExpectedPlatformMasterCount                 int                 `json:"expected_platform_master_count"`
	ExpectedExternalMasterCount                 int                 `json:"expected_external_master_count"`
	BlockedExternalMasterCount                  int                 `json:"blocked_external_master_count"`
	ExactExternalMasterCoverageReviewed         bool                `json:"exact_external_master_coverage_reviewed"`
	ExternalMasterNameCasingUnambiguous         bool                `json:"external_master_name_casing_unambiguous"`
	ReviewDecisionsComplete                     bool                `json:"review_decisions_complete"`
	RawReviewRationaleSerialized                bool                `json:"raw_review_rationale_serialized"`
	ExternalMasterResolutionAuthorized          bool                `json:"external_master_resolution_authorized"`
	ExternalMasterDispositionSHA256             string              `json:"external_master_disposition_sha256"`
	ReadOnlyReview                              bool                `json:"read_only_review"`
	FilesystemReadsMade                         bool                `json:"filesystem_reads_made"`
	FilesystemWritesMade                        bool                `json:"filesystem_writes_made"`
	ProviderCallsMade                           bool                `json:"provider_calls_made"`
	NetworkCallsMade                            bool                `json:"network_calls_made"`
	Installation                                bool                `json:"installation_authorized"`
	FormalProfileWrite                          bool                `json:"formal_profile_write_authorized"`
	ModActivation                               bool                `json:"mod_activation_authorized"`
	LOOTApply                                   bool                `json:"loot_apply_authorized"`
	LoadOrderPlanning                           bool                `json:"load_order_planning_authorized"`
	LoadOrderApply                              bool                `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegration                bool                `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation                    bool                `json:"cloud_automatic_invocation"`
	ProductionScopeIncluded                     bool                `json:"production_scope_included"`
	DevelopmentOnly                             bool                `json:"development_only"`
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

func Build(surfaceBytes, reviewBytes []byte, options Options) (Document, error) {
	if len(bytes.TrimSpace(surfaceBytes)) == 0 || len(bytes.TrimSpace(reviewBytes)) == 0 {
		return Document{}, ErrInvalidInput
	}
	if options.MaxPluginCount <= 0 || options.MaxMasterReferences <= 0 || options.MaxDistinctExternalMasters <= 0 || options.MaxReviewRationaleBytes <= 0 {
		return Document{}, ErrVerificationLimit
	}

	var surface plugindependency.Surface
	if err := decodeStrict(surfaceBytes, &surface); err != nil {
		return Document{}, err
	}
	externals, err := validateDependencySurface(surface, options)
	if err != nil {
		return Document{}, err
	}
	surfaceDocumentSHA := sha256Upper(surfaceBytes)

	var review ReviewDocument
	if err := decodeStrict(reviewBytes, &review); err != nil {
		return Document{}, err
	}
	decisions, err := validateReview(review, surfaceDocumentSHA, surface.PluginDependencySurfaceSHA256, externals, options)
	if err != nil {
		return Document{}, err
	}

	names := make([]string, 0, len(externals))
	for key := range externals {
		names = append(names, key)
	}
	sort.Strings(names)

	items := make([]MasterDisposition, 0, len(names))
	platformCount := 0
	externalCount := 0
	blockedCount := 0
	referenceCount := 0
	for _, key := range names {
		master := externals[key]
		decision := decisions[key]
		refs := append([]string(nil), master.ReferencedBy...)
		sort.Strings(refs)
		items = append(items, MasterDisposition{
			Name:           master.Name,
			Disposition:    decision.Disposition,
			ReferencedBy:   refs,
			ReferenceCount: len(refs),
		})
		referenceCount += len(refs)
		switch decision.Disposition {
		case DispositionExpectedPlatformMaster:
			platformCount++
		case DispositionExpectedExternalMaster:
			externalCount++
		case DispositionBlockDependency:
			blockedCount++
		}
	}
	if referenceCount != surface.ExternalMasterReferenceCount {
		return Document{}, ErrUnsafeDependencySurface
	}

	reviewDocumentSHA := sha256Upper(reviewBytes)
	dispositionSHA := dispositionSHA256(surfaceDocumentSHA, surface.PluginDependencySurfaceSHA256, surface.DestinationID, reviewDocumentSHA, items)
	return Document{
		SchemaVersion:                               DispositionSchemaVersion,
		Provider:                                    surface.Provider,
		GameDomain:                                  surface.GameDomain,
		PluginDependencySurfaceDocumentSHA256:       surfaceDocumentSHA,
		SourcePluginDependencySurfaceSHA256:         surface.PluginDependencySurfaceSHA256,
		DestinationID:                               surface.DestinationID,
		ReviewDocumentSHA256:                        reviewDocumentSHA,
		ExternalMasters:                             items,
		DistinctExternalMasterCount:                 len(items),
		ExternalMasterReferenceCount:                referenceCount,
		ExpectedPlatformMasterCount:                 platformCount,
		ExpectedExternalMasterCount:                 externalCount,
		BlockedExternalMasterCount:                  blockedCount,
		ExactExternalMasterCoverageReviewed:         true,
		ExternalMasterNameCasingUnambiguous:         true,
		ReviewDecisionsComplete:                     true,
		RawReviewRationaleSerialized:                false,
		ExternalMasterResolutionAuthorized:          false,
		ExternalMasterDispositionSHA256:             dispositionSHA,
		ReadOnlyReview:                              true,
		FilesystemReadsMade:                         false,
		FilesystemWritesMade:                        false,
		ProviderCallsMade:                           false,
		NetworkCallsMade:                            false,
		Installation:                                false,
		FormalProfileWrite:                          false,
		ModActivation:                               false,
		LOOTApply:                                   false,
		LoadOrderPlanning:                           false,
		LoadOrderApply:                              false,
		RuntimeSupervisorIntegration:                false,
		CloudAutomaticInvocation:                    false,
		ProductionScopeIncluded:                     false,
		DevelopmentOnly:                             true,
	}, nil
}

func validateDependencySurface(surface plugindependency.Surface, options Options) (map[string]externalMaster, error) {
	if surface.SchemaVersion != plugindependency.SchemaVersion || surface.Provider != "nexusmods" || !safeGameDomain(surface.GameDomain) || !validDestinationID(surface.DestinationID) || !validUpperHex64(surface.RuntimeSurfaceAuditDocumentSHA256) || !validUpperHex64(surface.SourceRuntimeSurfaceAuditSHA256) || !validUpperHex64(surface.PluginDependencySurfaceSHA256) {
		return nil, ErrUnsafeDependencySurface
	}
	if !surface.ExactPluginCoverageRechecked || !surface.PluginFileIdentityRechecked || !surface.TES4HeadersParsed || !surface.MasterReferencesInventoried || !surface.PluginBasenamesUnambiguous || !surface.InternalDependencyGraphAcyclic || !surface.ReadOnlyAudit || !surface.FilesystemReadsMade || surface.FilesystemWritesMade || surface.ProviderCallsMade || surface.NetworkCallsMade || surface.Installation || surface.FormalProfileWrite || surface.ModActivation || surface.LOOTApply || surface.LoadOrderPlanning || surface.LoadOrderApply || surface.RuntimeSupervisorIntegration || surface.CloudAutomaticInvocation || surface.ProductionScopeIncluded || !surface.DevelopmentOnly {
		return nil, ErrUnsafeDependencySurface
	}
	if surface.VerifiedPluginCount != len(surface.Plugins) || surface.VerifiedPluginCount < 0 || surface.VerifiedPluginBytes < 0 || surface.TotalMasterReferenceCount < 0 || surface.InternalMasterReferenceCount < 0 || surface.ExternalMasterReferenceCount < 0 || surface.TotalMasterReferenceCount != surface.InternalMasterReferenceCount+surface.ExternalMasterReferenceCount {
		return nil, ErrUnsafeDependencySurface
	}

	if len(surface.Plugins) > options.MaxPluginCount || surface.TotalMasterReferenceCount > options.MaxMasterReferences {
		return nil, ErrVerificationLimit
	}
	byPath := make(map[string]plugindependency.PluginDependency, len(surface.Plugins))
	byName := make(map[string]string, len(surface.Plugins))
	var pluginBytes int64
	totalMasters := 0
	internalMasters := 0
	externalMasters := 0
	previousKey := ""
	for _, plugin := range surface.Plugins {
		if !windowsSafeRelative(plugin.TargetRelativePath) || !windowsSafePluginName(plugin.PluginName) || path.Base(plugin.TargetRelativePath) != plugin.PluginName || plugin.SizeBytes < 0 || !validUpperHex64(plugin.SHA256) || plugin.MasterCount != len(plugin.Masters) || plugin.MasterCount < 0 {
			return nil, ErrUnsafeDependencySurface
		}
		key := strings.ToLower(plugin.TargetRelativePath)
		if previousKey != "" && key <= previousKey {
			return nil, ErrUnsafeDependencySurface
		}
		previousKey = key
		if _, exists := byPath[key]; exists {
			return nil, ErrUnsafeDependencySurface
		}
		nameKey := strings.ToLower(plugin.PluginName)
		if previous, exists := byName[nameKey]; exists && previous != plugin.TargetRelativePath {
			return nil, ErrUnsafeDependencySurface
		}
		byName[nameKey] = plugin.TargetRelativePath
		byPath[key] = plugin
		if plugin.SizeBytes > surface.VerifiedPluginBytes-pluginBytes {
			return nil, ErrUnsafeDependencySurface
		}
		pluginBytes += plugin.SizeBytes
		totalMasters += len(plugin.Masters)
	}
	if pluginBytes != surface.VerifiedPluginBytes || totalMasters != surface.TotalMasterReferenceCount {
		return nil, ErrUnsafeDependencySurface
	}

	externals := make(map[string]externalMaster)
	for _, plugin := range surface.Plugins {
		seenMasters := make(map[string]bool, len(plugin.Masters))
		for _, master := range plugin.Masters {
			if !windowsSafePluginName(master.Name) {
				return nil, ErrUnsafeDependencySurface
			}
			masterKey := strings.ToLower(master.Name)
			if seenMasters[masterKey] {
				return nil, ErrUnsafeDependencySurface
			}
			seenMasters[masterKey] = true
			if master.Internal {
				if !windowsSafeRelative(master.ResolvedTargetRelativePath) {
					return nil, ErrUnsafeDependencySurface
				}
				resolved, ok := byPath[strings.ToLower(master.ResolvedTargetRelativePath)]
				if !ok || resolved.TargetRelativePath != master.ResolvedTargetRelativePath || !strings.EqualFold(resolved.PluginName, master.Name) || strings.EqualFold(resolved.PluginName, plugin.PluginName) {
					return nil, ErrUnsafeDependencySurface
				}
				internalMasters++
				continue
			}
			if master.ResolvedTargetRelativePath != "" {
				return nil, ErrUnsafeDependencySurface
			}
			externalMasters++
			current, exists := externals[masterKey]
			if exists && current.Name != master.Name {
				return nil, ErrExternalMasterAmbiguity
			}
			if !exists {
				current.Name = master.Name
			}
			current.ReferencedBy = append(current.ReferencedBy, plugin.TargetRelativePath)
			externals[masterKey] = current
			if len(externals) > options.MaxDistinctExternalMasters {
				return nil, ErrVerificationLimit
			}
		}
	}
	if internalMasters != surface.InternalMasterReferenceCount || externalMasters != surface.ExternalMasterReferenceCount {
		return nil, ErrUnsafeDependencySurface
	}
	if err := requireAcyclic(surface.Plugins); err != nil {
		return nil, err
	}
	expectedSHA := dependencySurfaceSHA256(surface.RuntimeSurfaceAuditDocumentSHA256, surface.SourceRuntimeSurfaceAuditSHA256, surface.DestinationID, surface.Plugins)
	if expectedSHA != surface.PluginDependencySurfaceSHA256 {
		return nil, ErrUnsafeDependencySurface
	}
	return externals, nil
}

func validateReview(review ReviewDocument, surfaceDocumentSHA, surfaceSHA string, externals map[string]externalMaster, options Options) (map[string]ReviewDecision, error) {
	if review.SchemaVersion != ReviewSchemaVersion || review.SourcePluginDependencySurfaceDocumentSHA256 != surfaceDocumentSHA || review.SourcePluginDependencySurfaceSHA256 != surfaceSHA || !validUpperHex64(review.SourcePluginDependencySurfaceDocumentSHA256) || !validUpperHex64(review.SourcePluginDependencySurfaceSHA256) {
		return nil, ErrReviewCoverage
	}
	if len(review.Decisions) != len(externals) {
		return nil, ErrReviewCoverage
	}
	decisions := make(map[string]ReviewDecision, len(review.Decisions))
	for _, decision := range review.Decisions {
		if !windowsSafePluginName(decision.Name) || !decision.ReviewCompleted || !validDisposition(decision.Disposition) || !validRationale(decision.Rationale, options.MaxReviewRationaleBytes) {
			return nil, ErrReviewDecision
		}
		key := strings.ToLower(decision.Name)
		master, exists := externals[key]
		if !exists || master.Name != decision.Name {
			return nil, ErrReviewCoverage
		}
		if _, duplicate := decisions[key]; duplicate {
			return nil, ErrReviewCoverage
		}
		decisions[key] = decision
	}
	for key := range externals {
		if _, exists := decisions[key]; !exists {
			return nil, ErrReviewCoverage
		}
	}
	return decisions, nil
}

func validDisposition(value string) bool {
	switch value {
	case DispositionExpectedPlatformMaster, DispositionExpectedExternalMaster, DispositionBlockDependency:
		return true
	default:
		return false
	}
}

func validRationale(value string, maxBytes int) bool {
	if !utf8.ValidString(value) || len(value) == 0 || len(value) > maxBytes || strings.TrimSpace(value) == "" || strings.IndexByte(value, 0) >= 0 {
		return false
	}
	return true
}

func requireAcyclic(plugins []plugindependency.PluginDependency) error {
	byPath := make(map[string]plugindependency.PluginDependency, len(plugins))
	for _, plugin := range plugins {
		byPath[strings.ToLower(plugin.TargetRelativePath)] = plugin
	}
	state := make(map[string]uint8, len(plugins))
	var visit func(string) error
	visit = func(key string) error {
		switch state[key] {
		case 1:
			return ErrUnsafeDependencySurface
		case 2:
			return nil
		}
		plugin, ok := byPath[key]
		if !ok {
			return ErrUnsafeDependencySurface
		}
		state[key] = 1
		for _, master := range plugin.Masters {
			if master.Internal {
				if err := visit(strings.ToLower(master.ResolvedTargetRelativePath)); err != nil {
					return err
				}
			}
		}
		state[key] = 2
		return nil
	}
	for key := range byPath {
		if state[key] == 0 {
			if err := visit(key); err != nil {
				return err
			}
		}
	}
	return nil
}

func dependencySurfaceSHA256(auditDocSHA, sourceAuditSHA, destinationID string, plugins []plugindependency.PluginDependency) string {
	hash := sha256.New()
	writeHashField(hash, auditDocSHA)
	writeHashField(hash, sourceAuditSHA)
	writeHashField(hash, destinationID)
	for _, plugin := range plugins {
		writeHashField(hash, plugin.TargetRelativePath)
		writeHashField(hash, plugin.PluginName)
		writeHashField(hash, fmt.Sprintf("%d", plugin.SizeBytes))
		writeHashField(hash, plugin.SHA256)
		for _, master := range plugin.Masters {
			writeHashField(hash, master.Name)
			if master.Internal {
				writeHashField(hash, "internal")
				writeHashField(hash, master.ResolvedTargetRelativePath)
			} else {
				writeHashField(hash, "external")
			}
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func dispositionSHA256(surfaceDocumentSHA, surfaceSHA, destinationID, reviewDocumentSHA string, items []MasterDisposition) string {
	hash := sha256.New()
	writeHashField(hash, surfaceDocumentSHA)
	writeHashField(hash, surfaceSHA)
	writeHashField(hash, destinationID)
	writeHashField(hash, reviewDocumentSHA)
	for _, item := range items {
		writeHashField(hash, item.Name)
		writeHashField(hash, item.Disposition)
		for _, ref := range item.ReferencedBy {
			writeHashField(hash, ref)
		}
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}

func writeHashField(writer io.Writer, value string) {
	_, _ = io.WriteString(writer, value)
	_, _ = writer.Write([]byte{0})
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

func safeGameDomain(value string) bool {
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

func windowsSafePluginName(value string) bool {
	if value == "" || !utf8.ValidString(value) || strings.ContainsAny(value, `/\:`) || strings.TrimRight(value, ". ") != value || windowsReservedSegment(value) {
		return false
	}
	for _, r := range value {
		if r < 0x20 || strings.ContainsRune(`<>:"\|?*`, r) {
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
			if r < 0x20 || strings.ContainsRune(`<>:"\|?*`, r) {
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
	if value == "" || strings.Contains(value, "\") || strings.Contains(value, ":") || strings.HasPrefix(value, "/") || path.Clean(value) != value || value == "." {
		return false
	}
	for _, part := range strings.Split(value, "/") {
		if part == "" || part == "." || part == ".." {
			return false
		}
	}
	return true
}
