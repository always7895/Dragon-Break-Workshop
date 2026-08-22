package verifiedmastersourceset

import (
	"path"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/externalmasterrequirements"
	"skyrimmodops/supervisor/internal/externalmastersourceverify"
	"skyrimmodops/supervisor/internal/transitivemasterrequirements"
	"skyrimmodops/supervisor/internal/transitivemastersourceverify"
)

func mergePlatformRequirements(direct []externalmasterrequirements.MasterRequirement, transitiveReqs []transitivemasterrequirements.MasterRequirement, maxRefs int) ([]MasterRequirement, int, error) {
	inputs := make([]requirementInput, 0, len(direct)+len(transitiveReqs))
	for _, item := range direct {
		inputs = append(inputs, requirementInput{name: item.Name, refs: item.ReferencedBy})
	}
	for _, item := range transitiveReqs {
		inputs = append(inputs, requirementInput{name: item.Name, refs: item.ReferencedBy})
	}
	byName := make(map[string]*MasterRequirement)
	refSets := make(map[string]map[string]string)
	for _, input := range inputs {
		if !safeMasterName(input.name) || !sortedUniqueMasterNames(input.refs) {
			return nil, 0, ErrSourceIdentity
		}
		key := strings.ToLower(input.name)
		if current, exists := byName[key]; exists && current.Name != input.name {
			return nil, 0, ErrSourceIdentity
		} else if !exists {
			byName[key] = &MasterRequirement{Name: input.name}
			refSets[key] = make(map[string]string)
		}
		for _, ref := range input.refs {
			refKey := strings.ToLower(ref)
			if existing, exists := refSets[key][refKey]; exists && existing != ref {
				return nil, 0, ErrSourceIdentity
			}
			refSets[key][refKey] = ref
		}
	}
	result := make([]MasterRequirement, 0, len(byName))
	totalRefs := 0
	for key, item := range byName {
		refs := make([]string, 0, len(refSets[key]))
		for _, ref := range refSets[key] {
			refs = append(refs, ref)
		}
		sort.Slice(refs, func(i, j int) bool { return strings.ToLower(refs[i]) < strings.ToLower(refs[j]) })
		if len(refs) == 0 || len(refs) > maxRefs-totalRefs {
			return nil, 0, ErrVerificationLimit
		}
		totalRefs += len(refs)
		item.ReferencedBy = refs
		item.ReferenceCount = len(refs)
		result = append(result, *item)
	}
	sort.Slice(result, func(i, j int) bool { return strings.ToLower(result[i].Name) < strings.ToLower(result[j].Name) })
	return result, totalRefs, nil
}

func mergeVerifiedMasters(direct []externalmastersourceverify.VerifiedSource, transitive []transitivemastersourceverify.VerifiedSource, platform []MasterRequirement, initialReferenceCount int, options Options) ([]VerifiedMaster, int, int, int64, int, error) {
	platformNames := make(map[string]struct{}, len(platform))
	for _, item := range platform {
		platformNames[strings.ToLower(item.Name)] = struct{}{}
	}
	result := make([]VerifiedMaster, 0, len(direct)+len(transitive))
	seenNames := make(map[string]struct{})
	seenSources := make(map[string]struct{})
	var totalBytes int64
	totalRefs := initialReferenceCount
	add := func(class string, masterName string, refs []string, refCount int, candidateID, artifactKey, relativePath string, sizeBytes int64, digest string, verified bool) error {
		if !safeVerifiedSource(masterName, candidateID, artifactKey, relativePath, sizeBytes, digest, verified, refs, refCount) {
			return ErrSourceIdentity
		}
		nameKey := strings.ToLower(masterName)
		if _, exists := platformNames[nameKey]; exists {
			return ErrSourceIdentity
		}
		if _, exists := seenNames[nameKey]; exists {
			return ErrSourceIdentity
		}
		sourceKey := strings.ToLower(artifactKey + "/" + relativePath)
		if _, exists := seenSources[sourceKey]; exists {
			return ErrSourceIdentity
		}
		if sizeBytes > options.MaxTotalVerifiedBytes-totalBytes || refCount > options.MaxMasterReferences-totalRefs {
			return ErrVerificationLimit
		}
		totalBytes += sizeBytes
		totalRefs += refCount
		seenNames[nameKey] = struct{}{}
		seenSources[sourceKey] = struct{}{}
		result = append(result, VerifiedMaster{MasterName: masterName, SourceClass: class, ReferencedBy: append([]string(nil), refs...), ReferenceCount: refCount, CandidateID: candidateID, ArtifactKey: artifactKey, RelativePath: relativePath, SizeBytes: sizeBytes, SHA256: digest, SourceBytesVerified: true})
		return nil
	}
	for _, item := range direct {
		if err := add(SourceClassDirectExternal, item.MasterName, item.ReferencedBy, item.ReferenceCount, item.CandidateID, item.ArtifactKey, item.RelativePath, item.SizeBytes, item.SHA256, item.SourceBytesVerified); err != nil {
			return nil, 0, 0, 0, 0, err
		}
	}
	for _, item := range transitive {
		if err := add(SourceClassTransitiveExternal, item.MasterName, item.ReferencedBy, item.ReferenceCount, item.CandidateID, item.ArtifactKey, item.RelativePath, item.SizeBytes, item.SHA256, item.SourceBytesVerified); err != nil {
			return nil, 0, 0, 0, 0, err
		}
	}
	sort.Slice(result, func(i, j int) bool {
		return strings.ToLower(result[i].MasterName) < strings.ToLower(result[j].MasterName)
	})
	return result, len(direct), len(transitive), totalBytes, totalRefs, nil
}

func safeVerifiedSource(masterName, candidateID, artifactKey, relativePath string, sizeBytes int64, digest string, verified bool, refs []string, refCount int) bool {
	if !safeMasterName(masterName) || !safeCandidateID(candidateID) || !validUpperHex64(artifactKey) || !windowsSafeRelative(relativePath) || sizeBytes <= 0 || !validUpperHex64(digest) || !verified || refCount <= 0 || refCount != len(refs) || !sortedUniqueMasterNames(refs) {
		return false
	}
	return strings.EqualFold(path.Base(relativePath), masterName)
}
