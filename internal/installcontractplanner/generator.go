package installcontractplanner

import (
	"errors"
	"fmt"
	"sort"
)

func resolveGenerator(mod Event136Mod, review GeneratorReview, observations map[string]Event135Observation) (ResolvedGenerator, error) {
	if !supportedGeneratorKind(review.ToolKind) {
		return ResolvedGenerator{}, fmt.Errorf("unsupported generator tool kind %q", review.ToolKind)
	}
	if err := validateOpaqueID("generator tool observation id", review.ToolObservationID); err != nil {
		return ResolvedGenerator{}, err
	}
	observation, ok := observations[review.ToolObservationID]
	if !ok {
		return ResolvedGenerator{}, errors.New("generator tool observation is absent from Event135")
	}
	if err := validateSHA("generator tool content identity", review.ToolContentSHA256); err != nil {
		return ResolvedGenerator{}, err
	}
	if review.ToolContentSHA256 != observation.EvidenceContentSHA256 {
		return ResolvedGenerator{}, errors.New("generator tool content identity does not match Event135 evidence")
	}
	if err := validateCapability("generator required tool capability", review.RequiredToolCapability); err != nil {
		return ResolvedGenerator{}, err
	}
	if !containsSorted(observation.Capabilities, review.RequiredToolCapability) {
		return ResolvedGenerator{}, errors.New("generator tool observation does not attest required capability")
	}
	for label, value := range map[string]string{
		"generator configuration":            review.ConfigurationSHA256,
		"generator input manifest":           review.InputManifestSHA256,
		"generator expected output manifest": review.ExpectedOutputManifestSHA256,
		"generator review":                   review.ReviewSHA256,
	} {
		if err := validateSHA(label, value); err != nil {
			return ResolvedGenerator{}, err
		}
	}
	if len(review.OutputScopes) == 0 || len(review.OutputScopes) > 128 || !strictlySortedUnique(review.OutputScopes) {
		return ResolvedGenerator{}, errors.New("generator output scopes must be non-empty, bounded, strictly sorted and unique")
	}
	for _, scope := range review.OutputScopes {
		if _, err := windowsRelativePathKey(scope); err != nil {
			return ResolvedGenerator{}, err
		}
	}
	return ResolvedGenerator{
		ModID:                        mod.ID,
		SourceIdentitySHA256:         mod.SourceIdentitySHA256,
		SourceContentSHA256:          mod.ContentSHA256,
		ToolKind:                     review.ToolKind,
		ToolObservationID:            review.ToolObservationID,
		ToolContentSHA256:            review.ToolContentSHA256,
		RequiredToolCapability:       review.RequiredToolCapability,
		ConfigurationSHA256:          review.ConfigurationSHA256,
		InputManifestSHA256:          review.InputManifestSHA256,
		ExpectedOutputManifestSHA256: review.ExpectedOutputManifestSHA256,
		OutputScopes:                 append([]string(nil), review.OutputScopes...),
		ReviewSHA256:                 review.ReviewSHA256,
		InvocationAuthorized:         false,
	}, nil
}

func supportedGeneratorKind(kind string) bool {
	switch kind {
	case GeneratorBodySlide, GeneratorPandora, GeneratorSynthesis, GeneratorXEdit, GeneratorXLODGen, GeneratorTexGen, GeneratorDynDOLOD:
		return true
	default:
		return false
	}
}

func containsSorted(values []string, target string) bool {
	i := sort.SearchStrings(values, target)
	return i < len(values) && values[i] == target
}
