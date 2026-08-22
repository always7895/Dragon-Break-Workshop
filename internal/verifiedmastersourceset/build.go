package verifiedmastersourceset

import (
	"bytes"

	"skyrimmodops/supervisor/internal/externalmasterdependencyfrontier"
	"skyrimmodops/supervisor/internal/externalmastersourceverify"
	"skyrimmodops/supervisor/internal/transitivemastersourceverify"
)

func Build(externalVerificationBytes, frontierBytes, transitiveVerificationBytes []byte, options Options) (Document, error) {
	if len(bytes.TrimSpace(externalVerificationBytes)) == 0 || len(bytes.TrimSpace(frontierBytes)) == 0 || len(bytes.TrimSpace(transitiveVerificationBytes)) == 0 {
		return Document{}, ErrInvalidInput
	}
	if options.MaxVerifiedMasters <= 0 || options.MaxMasterReferences <= 0 || options.MaxTotalVerifiedBytes <= 0 {
		return Document{}, ErrVerificationLimit
	}

	var external externalmastersourceverify.Document
	var frontier externalmasterdependencyfrontier.Document
	var transitive transitivemastersourceverify.Document
	if err := decodeStrict(externalVerificationBytes, &external); err != nil {
		return Document{}, err
	}
	if err := decodeStrict(frontierBytes, &frontier); err != nil {
		return Document{}, err
	}
	if err := decodeStrict(transitiveVerificationBytes, &transitive); err != nil {
		return Document{}, err
	}
	if err := validateUpstream(externalVerificationBytes, external, frontier, transitive, options); err != nil {
		return Document{}, err
	}

	platform, platformReferenceCount, err := mergePlatformRequirements(external.PlatformRequirements, transitive.PlatformRequirements, options.MaxMasterReferences)
	if err != nil {
		return Document{}, err
	}
	verified, directCount, transitiveCount, verifiedBytes, referenceCount, err := mergeVerifiedMasters(external.VerifiedExternalMasters, transitive.VerifiedExternalMasters, platform, platformReferenceCount, options)
	if err != nil {
		return Document{}, err
	}
	if len(verified) > options.MaxVerifiedMasters || referenceCount > options.MaxMasterReferences {
		return Document{}, ErrVerificationLimit
	}

	externalDocSHA := sha256Upper(externalVerificationBytes)
	frontierDocSHA := sha256Upper(frontierBytes)
	transitiveDocSHA := sha256Upper(transitiveVerificationBytes)
	setSHA := sourceSetSHA256(externalDocSHA, frontierDocSHA, transitiveDocSHA, external.ExternalMasterSourceVerificationSHA256, frontier.ExternalMasterDependencyFrontierSHA256, transitive.TransitiveMasterSourceVerificationSHA256, external.DestinationID, platform, verified)

	return Document{
		SchemaVersion:                                SchemaVersion,
		Provider:                                     external.Provider,
		GameDomain:                                   external.GameDomain,
		SourceExternalVerificationDocumentSHA256:     externalDocSHA,
		SourceDependencyFrontierDocumentSHA256:       frontierDocSHA,
		SourceTransitiveVerificationDocumentSHA256:   transitiveDocSHA,
		SourceExternalMasterVerificationSHA256:       external.ExternalMasterSourceVerificationSHA256,
		SourceExternalMasterDependencyFrontierSHA256: frontier.ExternalMasterDependencyFrontierSHA256,
		SourceTransitiveMasterVerificationSHA256:     transitive.TransitiveMasterSourceVerificationSHA256,
		SourceExternalMasterRequirementsSHA256:       external.SourceExternalMasterRequirementsSHA256,
		SourcePluginDependencySurfaceSHA256:          external.SourcePluginDependencySurfaceSHA256,
		DestinationID:                                external.DestinationID,
		PlatformRequirements:                         platform,
		VerifiedMasters:                              verified,
		PlatformMasterCount:                          len(platform),
		DirectExternalMasterCount:                    directCount,
		TransitiveExternalMasterCount:                transitiveCount,
		VerifiedMasterCount:                          len(verified),
		MasterReferenceCount:                         referenceCount,
		VerifiedSourceBytes:                          verifiedBytes,
		ExactSourceChainRevalidated:                  true,
		FrontierDispositionCoverageRevalidated:       true,
		MasterNamesUnambiguous:                       true,
		SourceBindingsUnique:                         true,
		StagedSourceBytesVerified:                    true,
		DependencySetAdmissible:                      true,
		ExternalMasterResolutionAuthorized:           false,
		VerifiedMasterSourceSetSHA256:                setSHA,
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
