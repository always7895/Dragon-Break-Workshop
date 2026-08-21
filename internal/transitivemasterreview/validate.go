package transitivemasterreview

import (
	"path"
	"strings"

	"skyrimmodops/supervisor/internal/externalmasterdependencyfrontier"
)

func validateFrontier(source externalmasterdependencyfrontier.Document, options Options) error {
	if source.SchemaVersion != externalmasterdependencyfrontier.SchemaVersion || source.Provider != "nexusmods" || !safeGameDomain(source.GameDomain) || !validDestinationID(source.DestinationID) {
		return ErrUnsafeFrontier
	}
	if !validUpperHex64(source.SourceVerificationDocumentSHA256) || !validUpperHex64(source.SourceExternalMasterVerificationSHA256) || !validUpperHex64(source.SourceExternalMasterRequirementsSHA256) || !validUpperHex64(source.SourcePluginDependencySurfaceSHA256) || !validUpperHex64(source.ExternalMasterDependencyFrontierSHA256) {
		return ErrUnsafeFrontier
	}
	if !source.ExactVerifiedSourceCoverageRechecked || !source.SourceFileIdentityRechecked || !source.TES4HeadersParsed || !source.MasterReferencesInventoried || !source.DependencyNamesUnambiguous || !source.ExternalDependencyGraphAcyclic || !source.ReadOnlyAudit || !source.FilesystemReadsMade || source.FilesystemWritesMade || source.ProviderCallsMade || source.NetworkCallsMade || source.ExternalMasterResolutionAuthorized || source.Installation || source.FormalProfileWrite || source.ModActivation || source.LOOTApply || source.LoadOrderPlanning || source.LoadOrderApply || source.RuntimeSupervisorIntegration || source.CloudAutomaticInvocation || source.ProductionScopeIncluded || !source.DevelopmentOnly {
		return ErrUnsafeFrontier
	}
	if source.VerifiedExternalMasterCount != len(source.ExternalMasters) || source.TransitiveFrontierMasterCount != len(source.TransitiveFrontier) || source.VerifiedExternalMasterCount > options.MaxExternalMasters || source.TransitiveFrontierMasterCount > options.MaxFrontierMasters || source.ParsedExternalMasterBytes < 0 {
		return ErrUnsafeFrontier
	}
	if source.DependencyClosureComplete != (len(source.TransitiveFrontier) == 0) {
		return ErrUnsafeFrontier
	}

	seenNodes := make(map[string]bool, len(source.ExternalMasters))
	lastNode := ""
	var parsedBytes int64
	totalRefs := 0
	platformRefs := 0
	externalRefs := 0
	unresolvedRefs := 0
	frontierRefs := make(map[string]map[string]bool)
	frontierNames := make(map[string]string)
	for _, node := range source.ExternalMasters {
		if !safeMasterName(node.MasterName) || !safeCandidateID(node.CandidateID) || !validUpperHex64(node.ArtifactKey) || !windowsSafeRelative(node.RelativePath) || node.SizeBytes <= 0 || !validUpperHex64(node.SHA256) || !strings.EqualFold(path.Base(node.RelativePath), node.MasterName) || node.DependencyCount != len(node.Dependencies) {
			return ErrUnsafeFrontier
		}
		key := strings.ToLower(node.MasterName)
		if seenNodes[key] || (lastNode != "" && strings.ToLower(lastNode) >= key) {
			return ErrFrontierAmbiguity
		}
		seenNodes[key] = true
		lastNode = node.MasterName
		parsedBytes += node.SizeBytes

		lastDependency := ""
		seenDependencies := make(map[string]bool, len(node.Dependencies))
		for _, dependency := range node.Dependencies {
			if !safeMasterName(dependency.Name) {
				return ErrUnsafeFrontier
			}
			depKey := strings.ToLower(dependency.Name)
			if seenDependencies[depKey] || (lastDependency != "" && strings.ToLower(lastDependency) >= depKey) || strings.EqualFold(dependency.Name, node.MasterName) {
				return ErrFrontierAmbiguity
			}
			seenDependencies[depKey] = true
			lastDependency = dependency.Name
			switch dependency.Class {
			case externalmasterdependencyfrontier.DependencyPlatform:
				if !safeMasterName(dependency.ResolvedMasterName) {
					return ErrUnsafeFrontier
				}
				platformRefs++
			case externalmasterdependencyfrontier.DependencyVerifiedExternal:
				if !safeMasterName(dependency.ResolvedMasterName) {
					return ErrUnsafeFrontier
				}
				externalRefs++
			case externalmasterdependencyfrontier.DependencyUnresolved:
				if dependency.ResolvedMasterName != "" {
					return ErrUnsafeFrontier
				}
				unresolvedRefs++
				if frontierRefs[depKey] == nil {
					frontierRefs[depKey] = make(map[string]bool)
					frontierNames[depKey] = dependency.Name
				}
				frontierRefs[depKey][node.MasterName] = true
			default:
				return ErrUnsafeFrontier
			}
			totalRefs++
			if totalRefs > options.MaxMasterReferences {
				return ErrVerificationLimit
			}
		}
	}
	if parsedBytes != source.ParsedExternalMasterBytes || totalRefs != source.TotalMasterReferenceCount || platformRefs != source.PlatformMasterReferenceCount || externalRefs != source.VerifiedExternalReferenceCount || unresolvedRefs != source.UnresolvedTransitiveReferenceCount {
		return ErrUnsafeFrontier
	}
	if err := requireAcyclic(source.ExternalMasters); err != nil {
		return err
	}

	seenFrontier := make(map[string]bool, len(source.TransitiveFrontier))
	lastFrontier := ""
	frontierReferenceCount := 0
	for _, requirement := range source.TransitiveFrontier {
		if !safeMasterName(requirement.Name) || requirement.ReferenceCount != len(requirement.ReferencedBy) || requirement.ReferenceCount <= 0 {
			return ErrUnsafeFrontier
		}
		key := strings.ToLower(requirement.Name)
		if seenFrontier[key] || (lastFrontier != "" && strings.ToLower(lastFrontier) >= key) || frontierNames[key] != requirement.Name {
			return ErrFrontierAmbiguity
		}
		seenFrontier[key] = true
		lastFrontier = requirement.Name
		refs := frontierRefs[key]
		if len(refs) != len(requirement.ReferencedBy) {
			return ErrUnsafeFrontier
		}
		lastRef := ""
		for _, ref := range requirement.ReferencedBy {
			if !safeMasterName(ref) || !refs[ref] || (lastRef != "" && strings.ToLower(lastRef) >= strings.ToLower(ref)) {
				return ErrUnsafeFrontier
			}
			lastRef = ref
		}
		frontierReferenceCount += requirement.ReferenceCount
	}
	if len(seenFrontier) != len(frontierRefs) || frontierReferenceCount != unresolvedRefs {
		return ErrUnsafeFrontier
	}

	if dependencyFrontierSHA256(source.SourceVerificationDocumentSHA256, source.SourceExternalMasterVerificationSHA256, source.ExternalMasters, source.TransitiveFrontier) != source.ExternalMasterDependencyFrontierSHA256 {
		return ErrUnsafeFrontier
	}
	return nil
}

func requireAcyclic(nodes []externalmasterdependencyfrontier.ExternalMasterNode) error {
	index := make(map[string]int, len(nodes))
	for i, node := range nodes {
		index[strings.ToLower(node.MasterName)] = i
	}
	state := make([]uint8, len(nodes))
	var visit func(int) error
	visit = func(i int) error {
		if state[i] == 1 {
			return ErrDependencyCycle
		}
		if state[i] == 2 {
			return nil
		}
		state[i] = 1
		for _, dependency := range nodes[i].Dependencies {
			if dependency.Class != externalmasterdependencyfrontier.DependencyVerifiedExternal {
				continue
			}
			j, ok := index[strings.ToLower(dependency.ResolvedMasterName)]
			if !ok {
				return ErrUnsafeFrontier
			}
			if err := visit(j); err != nil {
				return err
			}
		}
		state[i] = 2
		return nil
	}
	for i := range nodes {
		if err := visit(i); err != nil {
			return err
		}
	}
	return nil
}
