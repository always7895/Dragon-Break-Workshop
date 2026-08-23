package installcontractplanner

import (
	"errors"
	"fmt"
	"sort"
	"strings"
)

func resolveGenerator(mod Event136Mod, review GeneratorReview, observations map[string]Event135Observation) (ResolvedGenerator, error) {
	expectedCapability, ok := expectedGeneratorCapability(review.ToolKind)
	if !ok {
		return ResolvedGenerator{}, fmt.Errorf("unsupported generator tool kind %q", review.ToolKind)
	}
	if err := validateOpaqueID("generator tool observation id", review.ToolObservationID); err != nil {
		return ResolvedGenerator{}, err
	}
	observation, ok := observations[review.ToolObservationID]
	if !ok {
		return ResolvedGenerator{}, errors.New("generator tool observation is absent from Event135")
	}
	if observation.Kind != "tool" {
		return ResolvedGenerator{}, errors.New("generator observation is not attested as a tool")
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
	if review.RequiredToolCapability != expectedCapability {
		return ResolvedGenerator{}, fmt.Errorf("generator tool kind %q requires capability %q", review.ToolKind, expectedCapability)
	}
	if !containsSorted(observation.Capabilities, expectedCapability) {
		return ResolvedGenerator{}, errors.New("generator tool observation does not attest the exact required capability")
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
	normalizedScopes := make([]string, 0, len(review.OutputScopes))
	for _, scope := range review.OutputScopes {
		key, err := windowsRelativePathKey(scope)
		if err != nil {
			return ResolvedGenerator{}, err
		}
		normalizedScopes = append(normalizedScopes, key)
	}
	for i := 1; i < len(normalizedScopes); i++ {
		if normalizedScopes[i-1] >= normalizedScopes[i] {
			return ResolvedGenerator{}, errors.New("generator output scopes must be strictly ordered and unique under Windows path identity")
		}
		if strings.HasPrefix(normalizedScopes[i], normalizedScopes[i-1]+"/") {
			return ResolvedGenerator{}, errors.New("generator output scopes must not overlap by ancestor relationship")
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

func expectedGeneratorCapability(kind string) (string, bool) {
	switch kind {
	case GeneratorBodySlide:
		return "tool.bodyslide.generate", true
	case GeneratorPandora:
		return "tool.pandora.generate", true
	case GeneratorSynthesis:
		return "tool.synthesis.generate", true
	case GeneratorXEdit:
		return "tool.xedit.patch", true
	case GeneratorXLODGen:
		return "tool.xlodgen.generate", true
	case GeneratorTexGen:
		return "tool.texgen.generate", true
	case GeneratorDynDOLOD:
		return "tool.dyndolod.generate", true
	default:
		return "", false
	}
}

func supportedGeneratorKind(kind string) bool {
	_, ok := expectedGeneratorCapability(kind)
	return ok
}

func containsSorted(values []string, target string) bool {
	i := sort.SearchStrings(values, target)
	return i < len(values) && values[i] == target
}
