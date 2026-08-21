package externalmasterreview

import (
	"bytes"
	"sort"

	"skyrimmodops/supervisor/internal/plugindependency"
)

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
		SchemaVersion:                         DispositionSchemaVersion,
		Provider:                              surface.Provider,
		GameDomain:                            surface.GameDomain,
		PluginDependencySurfaceDocumentSHA256: surfaceDocumentSHA,
		SourcePluginDependencySurfaceSHA256:   surface.PluginDependencySurfaceSHA256,
		DestinationID:                         surface.DestinationID,
		ReviewDocumentSHA256:                  reviewDocumentSHA,
		ExternalMasters:                       items,
		DistinctExternalMasterCount:           len(items),
		ExternalMasterReferenceCount:          referenceCount,
		ExpectedPlatformMasterCount:           platformCount,
		ExpectedExternalMasterCount:           externalCount,
		BlockedExternalMasterCount:            blockedCount,
		ExactExternalMasterCoverageReviewed:   true,
		ExternalMasterNameCasingUnambiguous:   true,
		ReviewDecisionsComplete:               true,
		RawReviewRationaleSerialized:          false,
		ExternalMasterResolutionAuthorized:    false,
		ExternalMasterDispositionSHA256:       dispositionSHA,
		ReadOnlyReview:                        true,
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
