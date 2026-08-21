package transitivemasterreview

import (
	"bytes"
	"strings"

	"skyrimmodops/supervisor/internal/externalmasterdependencyfrontier"
)

func Build(frontierBytes, reviewBytes []byte, options Options) (Document, error) {
	if len(bytes.TrimSpace(frontierBytes)) == 0 || len(bytes.TrimSpace(reviewBytes)) == 0 {
		return Document{}, ErrInvalidInput
	}
	if options.MaxExternalMasters <= 0 || options.MaxFrontierMasters <= 0 || options.MaxMasterReferences <= 0 || options.MaxReviewRationaleBytes <= 0 {
		return Document{}, ErrVerificationLimit
	}

	var source externalmasterdependencyfrontier.Document
	if err := decodeStrict(frontierBytes, &source); err != nil {
		return Document{}, err
	}
	if err := validateFrontier(source, options); err != nil {
		return Document{}, err
	}
	for _, node := range source.ExternalMasters {
		for _, dependency := range node.Dependencies {
			if dependency.Class != externalmasterdependencyfrontier.DependencyUnresolved && !strings.EqualFold(dependency.Name, dependency.ResolvedMasterName) {
				return Document{}, ErrUnsafeFrontier
			}
		}
	}

	var review ReviewDocument
	if err := decodeStrict(reviewBytes, &review); err != nil {
		return Document{}, err
	}
	sourceDocumentSHA := sha256Upper(frontierBytes)
	if review.SchemaVersion != ReviewSchemaVersion || review.SourceDependencyFrontierDocumentSHA256 != sourceDocumentSHA || review.SourceExternalMasterDependencyFrontierSHA256 != source.ExternalMasterDependencyFrontierSHA256 {
		return Document{}, ErrReviewCoverage
	}
	if len(review.Decisions) != len(source.TransitiveFrontier) {
		return Document{}, ErrReviewCoverage
	}

	decisions := make(map[string]ReviewDecision, len(review.Decisions))
	for _, decision := range review.Decisions {
		if !safeMasterName(decision.Name) || !decision.ReviewCompleted || strings.TrimSpace(decision.Rationale) == "" || len([]byte(decision.Rationale)) > options.MaxReviewRationaleBytes || !validDisposition(decision.Disposition) {
			return Document{}, ErrReviewDecision
		}
		key := strings.ToLower(decision.Name)
		if _, exists := decisions[key]; exists {
			return Document{}, ErrReviewCoverage
		}
		decisions[key] = decision
	}

	items := make([]TransitiveDisposition, 0, len(source.TransitiveFrontier))
	expectedPlatform := 0
	expectedExternal := 0
	blocked := 0
	referenceCount := 0
	for _, requirement := range source.TransitiveFrontier {
		decision, ok := decisions[strings.ToLower(requirement.Name)]
		if !ok || decision.Name != requirement.Name {
			return Document{}, ErrReviewCoverage
		}
		items = append(items, TransitiveDisposition{
			Name:           requirement.Name,
			Disposition:    decision.Disposition,
			ReferencedBy:   append([]string(nil), requirement.ReferencedBy...),
			ReferenceCount: requirement.ReferenceCount,
		})
		referenceCount += requirement.ReferenceCount
		switch decision.Disposition {
		case DispositionExpectedPlatformMaster:
			expectedPlatform++
		case DispositionExpectedExternalMaster:
			expectedExternal++
		case DispositionBlockDependency:
			blocked++
		default:
			return Document{}, ErrReviewDecision
		}
	}
	if referenceCount != source.UnresolvedTransitiveReferenceCount {
		return Document{}, ErrUnsafeFrontier
	}

	reviewSHA := sha256Upper(reviewBytes)
	dispositionSHA := dispositionSHA256(sourceDocumentSHA, source.ExternalMasterDependencyFrontierSHA256, reviewSHA, items)
	return Document{
		SchemaVersion:                    DispositionSchemaVersion,
		Provider:                         source.Provider,
		GameDomain:                       source.GameDomain,
		DependencyFrontierDocumentSHA256: sourceDocumentSHA,
		SourceExternalMasterDependencyFrontierSHA256: source.ExternalMasterDependencyFrontierSHA256,
		SourceExternalMasterRequirementsSHA256:       source.SourceExternalMasterRequirementsSHA256,
		SourcePluginDependencySurfaceSHA256:          source.SourcePluginDependencySurfaceSHA256,
		DestinationID:                                source.DestinationID,
		ReviewDocumentSHA256:                         reviewSHA,
		TransitiveDependencies:                       items,
		TransitiveFrontierMasterCount:                len(items),
		TransitiveFrontierReferenceCount:             referenceCount,
		ExpectedPlatformMasterCount:                  expectedPlatform,
		ExpectedExternalMasterCount:                  expectedExternal,
		BlockedDependencyCount:                       blocked,
		ExactFrontierCoverageReviewed:                true,
		FrontierNameCasingUnambiguous:                true,
		ReviewDecisionsComplete:                      true,
		RawReviewRationaleSerialized:                 false,
		DependencySetAdmissible:                      blocked == 0,
		TransitiveMasterDispositionSHA256:            dispositionSHA,
		FilesystemReadsMade:                          false,
		FilesystemWritesMade:                         false,
		ProviderCallsMade:                            false,
		NetworkCallsMade:                             false,
		ExternalMasterResolutionAuthorized:           false,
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
