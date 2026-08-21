package externalmasterreview

import (
	"path"
	"strings"
	"unicode/utf8"

	"skyrimmodops/supervisor/internal/plugindependency"
)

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
