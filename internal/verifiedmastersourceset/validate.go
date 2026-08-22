package verifiedmastersourceset

import (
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
	if external.VerifiedExternalMasterCount != len(external.VerifiedExternalMasters) || external.ExpectedExternalMasterCount != len(external.VerifiedExternalMasters) || external.ExpectedPlatformMasterCount != len(external.PlatformRequirements) || transitive.VerifiedExternalMasterCount != len(transitive.VerifiedExternalMasters) || transitive.ExpectedExternalMasterCount != len(transitive.VerifiedExternalMasters) || transitive.ExpectedPlatformMasterCount != len(transitive.PlatformRequirements) || transitive.DistinctTransitiveMasterCount != frontier.TransitiveFrontierMasterCount || frontier.TransitiveFrontierMasterCount != len(frontier.TransitiveFrontier) {
		return ErrSourceIdentity
	}
	if external.VerifiedExternalMasterCount+transitive.VerifiedExternalMasterCount > options.MaxVerifiedMasters {
		return ErrVerificationLimit
	}
	var externalVerifiedBytes int64
	for _, item := range external.VerifiedExternalMasters {
		if item.SizeBytes <= 0 || item.SizeBytes > options.MaxTotalVerifiedBytes-externalVerifiedBytes {
			return ErrVerificationLimit
		}
		externalVerifiedBytes += item.SizeBytes
	}
	var transitiveVerifiedBytes int64
	for _, item := range transitive.VerifiedExternalMasters {
		if item.SizeBytes <= 0 || item.SizeBytes > options.MaxTotalVerifiedBytes-transitiveVerifiedBytes {
			return ErrVerificationLimit
		}
		transitiveVerifiedBytes += item.SizeBytes
	}
	if externalVerifiedBytes != external.VerifiedSourceBytes || transitiveVerifiedBytes != transitive.VerifiedSourceBytes || frontier.ParsedExternalMasterBytes != external.VerifiedSourceBytes {
		return ErrSourceIdentity
	}
	if sha256Upper(externalBytes) != frontier.SourceVerificationDocumentSHA256 || frontier.SourceExternalMasterVerificationSHA256 != external.ExternalMasterSourceVerificationSHA256 || frontier.SourceExternalMasterRequirementsSHA256 != external.SourceExternalMasterRequirementsSHA256 || frontier.SourcePluginDependencySurfaceSHA256 != external.SourcePluginDependencySurfaceSHA256 || transitive.SourceExternalMasterDependencyFrontierSHA256 != frontier.ExternalMasterDependencyFrontierSHA256 || transitive.SourceExternalMasterRequirementsSHA256 != external.SourceExternalMasterRequirementsSHA256 || transitive.SourcePluginDependencySurfaceSHA256 != external.SourcePluginDependencySurfaceSHA256 {
		return ErrSourceChain
	}
	if externalVerificationSHA256(external) != external.ExternalMasterSourceVerificationSHA256 || transitiveVerificationSHA256(transitive) != transitive.TransitiveMasterSourceVerificationSHA256 {
		return ErrSourceIdentity
	}
	if err := validateFrontierCoverage(frontier.TransitiveFrontier, transitive); err != nil {
		return err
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

type requirementInput struct {
	name string
	refs []string
}
