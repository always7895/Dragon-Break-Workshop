package verifiedmastersourceset

import (
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/externalmasterdependencyfrontier"
	"skyrimmodops/supervisor/internal/externalmastersourceverify"
	"skyrimmodops/supervisor/internal/transitivemastersourceverify"
)

func validateUpstream(externalBytes []byte, external externalmastersourceverify.Document, frontier externalmasterdependencyfrontier.Document, transitive transitivemastersourceverify.Document, options Options) error {
	if external.SchemaVersion != externalmastersourceverify.SchemaVersion || frontier.SchemaVersion != externalmasterdependencyfrontier.SchemaVersion || transitive.SchemaVersion != transitivemastersourceverify.SchemaVersion {
		return ErrUnsafeUpstream
	}
	if external.Provider != "nexusmods" || frontier.Provider != external.Provider || transitive.Provider != external.Provider || !safeGameDomain(external.GameDomain) || frontier.GameDomain != external.GameDomain || transitive.GameDomain != external.GameDomain || !validDestinationID(external.DestinationID) || frontier.DestinationID != external.DestinationID || transitive.DestinationID != external.DestinationID {
		return ErrSourceChain
	}
	for _, value := range []string{
		external.SourceBindingDocumentSHA256,
		external.SourceExternalMasterSourceBindingSHA256,
		external.SourceExternalMasterRequirementsSHA256,
		external.SourcePluginDependencySurfaceSHA256,
		external.ExternalMasterSourceVerificationSHA256,
		frontier.SourceVerificationDocumentSHA256,
		frontier.SourceExternalMasterVerificationSHA256,
		frontier.SourceExternalMasterRequirementsSHA256,
		frontier.SourcePluginDependencySurfaceSHA256,
		frontier.ExternalMasterDependencyFrontierSHA256,
		transitive.SourceBindingDocumentSHA256,
		transitive.SourceTransitiveMasterSourceBindingSHA256,
		transitive.SourceTransitiveMasterRequirementsSHA256,
		transitive.SourceTransitiveMasterDispositionSHA256,
		transitive.SourceExternalMasterDependencyFrontierSHA256,
		transitive.SourceExternalMasterRequirementsSHA256,
		transitive.SourcePluginDependencySurfaceSHA256,
		transitive.TransitiveMasterSourceVerificationSHA256,
	} {
		if !validUpperHex64(value) {
			return ErrUnsafeUpstream
		}
	}
	if !external.ExactBoundSourceCoverageVerified || !external.StagedSourceBytesVerified || !external.SourcePathResolutionValidated || !external.SourceSymlinksAndSpecialFilesRejected || !external.DependencySetAdmissible || external.ExternalMasterResolutionAuthorized || !external.ReadOnlyVerification || !external.FilesystemReadsMade || external.FilesystemWritesMade || external.ProviderCallsMade || external.NetworkCallsMade || external.Installation || external.FormalProfileWrite || external.ModActivation || external.LOOTApply || external.LoadOrderPlanning || external.LoadOrderApply || external.RuntimeSupervisorIntegration || external.CloudAutomaticInvocation || external.ProductionScopeIncluded || !external.DevelopmentOnly {
		return ErrUnsafeUpstream
	}
	if !frontier.ExactVerifiedSourceCoverageRechecked || !frontier.SourceFileIdentityRechecked || !frontier.TES4HeadersParsed || !frontier.MasterReferencesInventoried || !frontier.DependencyNamesUnambiguous || !frontier.ExternalDependencyGraphAcyclic || !frontier.ReadOnlyAudit || !frontier.FilesystemReadsMade || frontier.FilesystemWritesMade || frontier.ProviderCallsMade || frontier.NetworkCallsMade || frontier.ExternalMasterResolutionAuthorized || frontier.Installation || frontier.FormalProfileWrite || frontier.ModActivation || frontier.LOOTApply || frontier.LoadOrderPlanning || frontier.LoadOrderApply || frontier.RuntimeSupervisorIntegration || frontier.CloudAutomaticInvocation || frontier.ProductionScopeIncluded || !frontier.DevelopmentOnly {
		return ErrUnsafeUpstream
	}
	if !transitive.ExactBoundSourceCoverageVerified || !transitive.StagedSourceBytesVerified || !transitive.SourcePathResolutionValidated || !transitive.SourceSymlinksAndSpecialFilesRejected || !transitive.DependencySetAdmissible || transitive.ExternalMasterResolutionAuthorized || !transitive.ReadOnlyVerification || !transitive.FilesystemReadsMade || transitive.FilesystemWritesMade || transitive.ProviderCallsMade || transitive.NetworkCallsMade || transitive.Installation || transitive.FormalProfileWrite || transitive.ModActivation || transitive.LOOTApply || transitive.LoadOrderPlanning || transitive.LoadOrderApply || transitive.RuntimeSupervisorIntegration || transitive.CloudAutomaticInvocation || transitive.ProductionScopeIncluded || !transitive.DevelopmentOnly {
		return ErrUnsafeUpstream
	}
	if external.VerifiedExternalMasterCount != len(external.VerifiedExternalMasters) || external.ExpectedExternalMasterCount != len(external.VerifiedExternalMasters) || external.ExpectedPlatformMasterCount != len(external.PlatformRequirements) || transitive.VerifiedExternalMasterCount != len(transitive.VerifiedExternalMasters) || transitive.ExpectedExternalMasterCount != len(transitive.VerifiedExternalMasters) || transitive.ExpectedPlatformMasterCount != len(transitive.PlatformRequirements) || transitive.DistinctTransitiveMasterCount != frontier.TransitiveFrontierMasterCount || frontier.TransitiveFrontierMasterCount != len(frontier.TransitiveFrontier) || frontier.VerifiedExternalMasterCount != external.VerifiedExternalMasterCount || len(frontier.ExternalMasters) != external.VerifiedExternalMasterCount {
		return ErrSourceIdentity
	}
	if external.VerifiedExternalMasterCount > options.MaxVerifiedMasters || transitive.VerifiedExternalMasterCount > options.MaxVerifiedMasters-external.VerifiedExternalMasterCount {
		return ErrVerificationLimit
	}
	if err := validateExternalAggregates(external, options); err != nil {
		return err
	}
	if err := validateTransitiveAggregates(transitive, options); err != nil {
		return err
	}
	if err := validateFrontierSemantics(external, frontier, options); err != nil {
		return err
	}
	if sha256Upper(externalBytes) != frontier.SourceVerificationDocumentSHA256 || frontier.SourceExternalMasterVerificationSHA256 != external.ExternalMasterSourceVerificationSHA256 || frontier.SourceExternalMasterRequirementsSHA256 != external.SourceExternalMasterRequirementsSHA256 || frontier.SourcePluginDependencySurfaceSHA256 != external.SourcePluginDependencySurfaceSHA256 || transitive.SourceExternalMasterDependencyFrontierSHA256 != frontier.ExternalMasterDependencyFrontierSHA256 || transitive.SourceExternalMasterRequirementsSHA256 != external.SourceExternalMasterRequirementsSHA256 || transitive.SourcePluginDependencySurfaceSHA256 != external.SourcePluginDependencySurfaceSHA256 {
		return ErrSourceChain
	}
	if externalVerificationSHA256(external) != external.ExternalMasterSourceVerificationSHA256 || dependencyFrontierSHA256(frontier.SourceVerificationDocumentSHA256, frontier.SourceExternalMasterVerificationSHA256, frontier.ExternalMasters, frontier.TransitiveFrontier) != frontier.ExternalMasterDependencyFrontierSHA256 || transitiveVerificationSHA256(transitive) != transitive.TransitiveMasterSourceVerificationSHA256 {
		return ErrSourceIdentity
	}
	if err := validateFrontierCoverage(frontier.TransitiveFrontier, transitive); err != nil {
		return err
	}
	return nil
}

func validateExternalAggregates(external externalmastersourceverify.Document, options Options) error {
	var verifiedBytes int64
	references := 0
	last := ""
	seenNames := make(map[string]struct{}, len(external.PlatformRequirements)+len(external.VerifiedExternalMasters))
	seenSources := make(map[string]struct{}, len(external.VerifiedExternalMasters))
	for _, item := range external.PlatformRequirements {
		if !safeMasterName(item.Name) || item.ReferenceCount <= 0 || item.ReferenceCount != len(item.ReferencedBy) || !sortedUniqueMasterNames(item.ReferencedBy) || item.ReferenceCount > options.MaxMasterReferences-references {
			return ErrSourceIdentity
		}
		key := strings.ToLower(item.Name)
		if (last != "" && key <= last) || hasKey(seenNames, key) {
			return ErrSourceIdentity
		}
		last = key
		seenNames[key] = struct{}{}
		references += item.ReferenceCount
	}
	last = ""
	for _, item := range external.VerifiedExternalMasters {
		if !safeVerifiedSource(item.MasterName, item.CandidateID, item.ArtifactKey, item.RelativePath, item.SizeBytes, item.SHA256, item.SourceBytesVerified, item.ReferencedBy, item.ReferenceCount) || item.ReferenceCount > options.MaxMasterReferences-references || item.SizeBytes > options.MaxTotalVerifiedBytes-verifiedBytes {
			return ErrSourceIdentity
		}
		nameKey := strings.ToLower(item.MasterName)
		sourceKey := strings.ToUpper(item.ArtifactKey) + "\x00" + strings.ToLower(item.RelativePath)
		if (last != "" && nameKey <= last) || hasKey(seenNames, nameKey) || hasKey(seenSources, sourceKey) {
			return ErrSourceIdentity
		}
		last = nameKey
		seenNames[nameKey] = struct{}{}
		seenSources[sourceKey] = struct{}{}
		references += item.ReferenceCount
		verifiedBytes += item.SizeBytes
	}
	if references != external.ExternalMasterReferenceCount || verifiedBytes != external.VerifiedSourceBytes {
		return ErrSourceIdentity
	}
	return nil
}

func validateTransitiveAggregates(transitive transitivemastersourceverify.Document, options Options) error {
	var verifiedBytes int64
	references := 0
	last := ""
	seenNames := make(map[string]struct{}, len(transitive.PlatformRequirements)+len(transitive.VerifiedExternalMasters))
	seenSources := make(map[string]struct{}, len(transitive.VerifiedExternalMasters))
	for _, item := range transitive.PlatformRequirements {
		if !safeMasterName(item.Name) || item.ReferenceCount <= 0 || item.ReferenceCount != len(item.ReferencedBy) || !sortedUniqueMasterNames(item.ReferencedBy) || item.ReferenceCount > options.MaxMasterReferences-references {
			return ErrSourceIdentity
		}
		key := strings.ToLower(item.Name)
		if (last != "" && key <= last) || hasKey(seenNames, key) {
			return ErrSourceIdentity
		}
		last = key
		seenNames[key] = struct{}{}
		references += item.ReferenceCount
	}
	last = ""
	for _, item := range transitive.VerifiedExternalMasters {
		if !safeVerifiedSource(item.MasterName, item.CandidateID, item.ArtifactKey, item.RelativePath, item.SizeBytes, item.SHA256, item.SourceBytesVerified, item.ReferencedBy, item.ReferenceCount) || item.ReferenceCount > options.MaxMasterReferences-references || item.SizeBytes > options.MaxTotalVerifiedBytes-verifiedBytes {
			return ErrSourceIdentity
		}
		nameKey := strings.ToLower(item.MasterName)
		sourceKey := strings.ToUpper(item.ArtifactKey) + "\x00" + strings.ToLower(item.RelativePath)
		if (last != "" && nameKey <= last) || hasKey(seenNames, nameKey) || hasKey(seenSources, sourceKey) {
			return ErrSourceIdentity
		}
		last = nameKey
		seenNames[nameKey] = struct{}{}
		seenSources[sourceKey] = struct{}{}
		references += item.ReferenceCount
		verifiedBytes += item.SizeBytes
	}
	if len(seenNames) != transitive.DistinctTransitiveMasterCount || references != transitive.TransitiveMasterReferenceCount || verifiedBytes != transitive.VerifiedSourceBytes {
		return ErrSourceIdentity
	}
	return nil
}

func validateFrontierSemantics(external externalmastersourceverify.Document, frontier externalmasterdependencyfrontier.Document, options Options) error {
	platform := make(map[string]string, len(external.PlatformRequirements))
	verified := make(map[string]externalmastersourceverify.VerifiedSource, len(external.VerifiedExternalMasters))
	for _, item := range external.PlatformRequirements {
		platform[strings.ToLower(item.Name)] = item.Name
	}
	for _, item := range external.VerifiedExternalMasters {
		verified[strings.ToLower(item.MasterName)] = item
	}

	frontierRefs := make(map[string]map[string]string)
	frontierNames := make(map[string]string)
	var parsedBytes int64
	totalRefs := 0
	platformRefs := 0
	verifiedRefs := 0
	unresolvedRefs := 0
	lastNode := ""
	seenNodes := make(map[string]struct{}, len(frontier.ExternalMasters))
	for _, node := range frontier.ExternalMasters {
		key := strings.ToLower(node.MasterName)
		source, ok := verified[key]
		if !ok || (lastNode != "" && key <= lastNode) || hasKey(seenNodes, key) || node.MasterName != source.MasterName || node.CandidateID != source.CandidateID || node.ArtifactKey != source.ArtifactKey || node.RelativePath != source.RelativePath || node.SizeBytes != source.SizeBytes || node.SHA256 != source.SHA256 || node.DependencyCount != len(node.Dependencies) || !safeVerifiedSource(node.MasterName, node.CandidateID, node.ArtifactKey, node.RelativePath, node.SizeBytes, node.SHA256, true, source.ReferencedBy, source.ReferenceCount) {
			return ErrSourceIdentity
		}
		if node.SizeBytes > options.MaxTotalVerifiedBytes-parsedBytes || node.DependencyCount > options.MaxMasterReferences-totalRefs {
			return ErrVerificationLimit
		}
		lastNode = key
		seenNodes[key] = struct{}{}
		parsedBytes += node.SizeBytes
		lastDep := ""
		seenDeps := make(map[string]struct{}, len(node.Dependencies))
		for _, dep := range node.Dependencies {
			depKey := strings.ToLower(dep.Name)
			if !safeMasterName(dep.Name) || strings.EqualFold(dep.Name, node.MasterName) || (lastDep != "" && depKey <= lastDep) || hasKey(seenDeps, depKey) {
				return ErrSourceIdentity
			}
			lastDep = depKey
			seenDeps[depKey] = struct{}{}
			switch {
			case platform[depKey] != "":
				if dep.Class != externalmasterdependencyfrontier.DependencyPlatform || dep.ResolvedMasterName != platform[depKey] || !strings.EqualFold(dep.Name, dep.ResolvedMasterName) {
					return ErrSourceIdentity
				}
				platformRefs++
			case verified[depKey].MasterName != "":
				canonical := verified[depKey].MasterName
				if dep.Class != externalmasterdependencyfrontier.DependencyVerifiedExternal || dep.ResolvedMasterName != canonical || !strings.EqualFold(dep.Name, canonical) {
					return ErrSourceIdentity
				}
				verifiedRefs++
			default:
				if dep.Class != externalmasterdependencyfrontier.DependencyUnresolved || dep.ResolvedMasterName != "" {
					return ErrSourceIdentity
				}
				unresolvedRefs++
				if previous := frontierNames[depKey]; previous != "" && previous != dep.Name {
					return ErrSourceIdentity
				}
				frontierNames[depKey] = dep.Name
				if frontierRefs[depKey] == nil {
					frontierRefs[depKey] = make(map[string]string)
				}
				refKey := strings.ToLower(node.MasterName)
				frontierRefs[depKey][refKey] = node.MasterName
			}
			totalRefs++
		}
	}
	if parsedBytes != frontier.ParsedExternalMasterBytes || parsedBytes != external.VerifiedSourceBytes || totalRefs != frontier.TotalMasterReferenceCount || platformRefs != frontier.PlatformMasterReferenceCount || verifiedRefs != frontier.VerifiedExternalReferenceCount || unresolvedRefs != frontier.UnresolvedTransitiveReferenceCount || totalRefs != platformRefs+verifiedRefs+unresolvedRefs || frontier.DependencyClosureComplete != (unresolvedRefs == 0) {
		return ErrSourceIdentity
	}
	if err := requireFrontierAcyclic(frontier.ExternalMasters); err != nil {
		return err
	}
	derived := make([]externalmasterdependencyfrontier.FrontierRequirement, 0, len(frontierRefs))
	for key, refs := range frontierRefs {
		by := make([]string, 0, len(refs))
		for _, ref := range refs {
			by = append(by, ref)
		}
		sort.Slice(by, func(i, j int) bool { return strings.ToLower(by[i]) < strings.ToLower(by[j]) })
		derived = append(derived, externalmasterdependencyfrontier.FrontierRequirement{Name: frontierNames[key], ReferencedBy: by, ReferenceCount: len(by)})
	}
	sort.Slice(derived, func(i, j int) bool { return strings.ToLower(derived[i].Name) < strings.ToLower(derived[j].Name) })
	if len(derived) != len(frontier.TransitiveFrontier) {
		return ErrSourceIdentity
	}
	for index := range derived {
		if derived[index].Name != frontier.TransitiveFrontier[index].Name || derived[index].ReferenceCount != frontier.TransitiveFrontier[index].ReferenceCount || !equalFoldSlice(derived[index].ReferencedBy, frontier.TransitiveFrontier[index].ReferencedBy) {
			return ErrSourceIdentity
		}
	}
	return nil
}

func requireFrontierAcyclic(nodes []externalmasterdependencyfrontier.ExternalMasterNode) error {
	index := make(map[string]int, len(nodes))
	for i, node := range nodes {
		index[strings.ToLower(node.MasterName)] = i
	}
	state := make([]uint8, len(nodes))
	var visit func(int) error
	visit = func(i int) error {
		if state[i] == 1 {
			return ErrSourceIdentity
		}
		if state[i] == 2 {
			return nil
		}
		state[i] = 1
		for _, dep := range nodes[i].Dependencies {
			if dep.Class != externalmasterdependencyfrontier.DependencyVerifiedExternal {
				continue
			}
			j, ok := index[strings.ToLower(dep.ResolvedMasterName)]
			if !ok {
				return ErrSourceIdentity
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

func validateFrontierCoverage(frontier []externalmasterdependencyfrontier.FrontierRequirement, transitive transitivemastersourceverify.Document) error {
	type coverage struct {
		refs []string
	}
	covered := make(map[string]coverage, len(transitive.PlatformRequirements)+len(transitive.VerifiedExternalMasters))
	for _, item := range transitive.PlatformRequirements {
		if !safeMasterName(item.Name) || item.ReferenceCount != len(item.ReferencedBy) || item.ReferenceCount <= 0 || !sortedUniqueMasterNames(item.ReferencedBy) {
			return ErrSourceIdentity
		}
		key := strings.ToLower(item.Name)
		if _, exists := covered[key]; exists {
			return ErrSourceIdentity
		}
		covered[key] = coverage{refs: item.ReferencedBy}
	}
	for _, item := range transitive.VerifiedExternalMasters {
		if !safeVerifiedSource(item.MasterName, item.CandidateID, item.ArtifactKey, item.RelativePath, item.SizeBytes, item.SHA256, item.SourceBytesVerified, item.ReferencedBy, item.ReferenceCount) {
			return ErrSourceIdentity
		}
		key := strings.ToLower(item.MasterName)
		if _, exists := covered[key]; exists {
			return ErrSourceIdentity
		}
		covered[key] = coverage{refs: item.ReferencedBy}
	}
	if len(covered) != len(frontier) {
		return ErrSourceIdentity
	}
	for _, item := range frontier {
		if !safeMasterName(item.Name) || item.ReferenceCount != len(item.ReferencedBy) || item.ReferenceCount <= 0 || !sortedUniqueMasterNames(item.ReferencedBy) {
			return ErrSourceIdentity
		}
		got, ok := covered[strings.ToLower(item.Name)]
		if !ok || !equalFoldSlice(got.refs, item.ReferencedBy) {
			return ErrSourceIdentity
		}
	}
	return nil
}

func hasKey[T any](values map[string]T, key string) bool {
	_, exists := values[key]
	return exists
}

type requirementInput struct {
	name string
	refs []string
}
