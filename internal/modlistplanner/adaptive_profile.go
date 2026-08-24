package modlistplanner

import (
	"fmt"
	"sort"
	"strings"
)

const initialFrameworkFeatureProfileSchema = "modops.event141-initial-framework-feature-profile.v1"
const initialFrameworkProfileID = "initial-playable-framework-v1"

func initialFrameworkRequiredDomainKeys() []string {
	return []string{
		"animation-behavior-skeleton",
		"audio-voice-ambience",
		"camera-movement-interaction",
		"combat-gameplay-progression",
		"configuration-mcm-persistence",
		"diagnostics-canary-observability",
		"engine-runtime-foundation",
		"generators-lod-derived-outputs",
		"mod-management-infrastructure",
		"npc-character-appearance-ai",
		"patching-load-order-compatibility",
		"performance-resource-governance",
		"save-safety-rollback",
		"skse-native-abi",
		"stability-crash-prevention",
		"traditional-chinese-localization",
		"ui-input-accessibility-qol",
		"visuals-textures-meshes",
		"weather-lighting-water-environment",
		"world-quests-content",
	}
}

// InitialFrameworkRequiredDomainKeys returns a defensive copy of the exact
// mandatory-domain set for the first playable framework.
func InitialFrameworkRequiredDomainKeys() []string {
	return append([]string(nil), initialFrameworkRequiredDomainKeys()...)
}

// InitialFrameworkFeatureProfileSHA256 validates the caller's reviewed,
// fine-grained feature inventory and binds it to the exact mandatory-domain
// set. Callers cannot substitute an arbitrary profile identity.
func InitialFrameworkFeatureProfileSHA256(requiredFeatures []string) (string, error) {
	features := append([]string(nil), requiredFeatures...)
	if len(features) == 0 {
		return "", fmt.Errorf("initial framework requires reviewed feature goals")
	}
	if len(features) > maxAdaptiveFeatureGoals {
		return "", fmt.Errorf("required_feature_keys exceeds %d entries", maxAdaptiveFeatureGoals)
	}
	if err := validateFeatureKeys(features, "required_feature_keys", "initial framework profile"); err != nil {
		return "", err
	}
	return adaptiveFeatureProfileIdentity(features, initialFrameworkRequiredDomainKeys()), nil
}

// NewInitialFrameworkRequest creates the only canonical Event141 request for
// the first playable framework. The 850-1000 range is intentionally absent
// from request minimums because it is a reviewed target, not a count gate.
func NewInitialFrameworkRequest(requiredFeatures []string, requestedCeiling, fullPluginBudget, lightPluginBudget, compositionRiskBudget int) (AdaptiveRequest, error) {
	features := append([]string(nil), requiredFeatures...)
	domains := InitialFrameworkRequiredDomainKeys()
	profileSHA, err := InitialFrameworkFeatureProfileSHA256(features)
	if err != nil {
		return AdaptiveRequest{}, err
	}
	request := AdaptiveRequest{
		SchemaVersion:             AdaptiveRequestSchemaVersion,
		PlanMode:                  AdaptivePlanModeInitialFramework,
		RequestedCeiling:          requestedCeiling,
		FullPluginBudget:          fullPluginBudget,
		LightPluginBudget:         lightPluginBudget,
		CompositionRiskBudget:     compositionRiskBudget,
		RequiredFeatureKeys:       features,
		RequiredDomainKeys:        domains,
		PreferSmallestCoherentSet: true,
		FeatureProfileSHA256:      profileSHA,
	}
	if err := validateAdaptiveRequest(request); err != nil {
		return AdaptiveRequest{}, err
	}
	return request, nil
}

// NewAdaptiveCapacityProbeRequest constructs a synthetic processing-envelope
// probe. It emits no product recommendation and never claims runtime capacity.
func NewAdaptiveCapacityProbeRequest(requestedCeiling, fullPluginBudget, lightPluginBudget, compositionRiskBudget int) (AdaptiveRequest, error) {
	request := AdaptiveRequest{
		SchemaVersion:         AdaptiveRequestSchemaVersion,
		PlanMode:              AdaptivePlanModeCapacityProbe,
		RequestedCeiling:      requestedCeiling,
		FullPluginBudget:      fullPluginBudget,
		LightPluginBudget:     lightPluginBudget,
		CompositionRiskBudget: compositionRiskBudget,
	}
	if err := validateAdaptiveRequest(request); err != nil {
		return AdaptiveRequest{}, err
	}
	return request, nil
}

func validateInitialFrameworkDomainKeys(values []string) error {
	if len(values) > maxAdaptiveDomainGoals {
		return fmt.Errorf("required_domain_keys exceeds %d entries", maxAdaptiveDomainGoals)
	}
	if err := validateFeatureKeys(values, "required_domain_keys", "request"); err != nil {
		return err
	}
	required := initialFrameworkRequiredDomainKeys()
	if len(values) != len(required) {
		return fmt.Errorf("initial framework requires exactly %d mandatory domains", len(required))
	}
	for index := range required {
		if values[index] != required[index] {
			return fmt.Errorf("initial framework mandatory-domain profile mismatch at %d: got %q want %q", index, values[index], required[index])
		}
	}
	return nil
}

func adaptiveFeatureProfileIdentity(requiredFeatures, requiredDomains []string) string {
	parts := []string{
		initialFrameworkFeatureProfileSchema,
		initialFrameworkProfileID,
	}
	parts = appendAdaptiveList(parts, "required_domains", requiredDomains)
	parts = appendAdaptiveList(parts, "required_features", requiredFeatures)
	return adaptiveHashLengthPrefixed(parts)
}

func validateFeatureProfileIdentity(request AdaptiveRequest) error {
	expected := adaptiveFeatureProfileIdentity(request.RequiredFeatureKeys, request.RequiredDomainKeys)
	if request.FeatureProfileSHA256 != expected {
		return fmt.Errorf("feature_profile_sha256 mismatch: got %q want %q", request.FeatureProfileSHA256, expected)
	}
	return nil
}

func validateRequiredDomainProviderCoverage(required []string, evidence map[string]AdaptiveEvidence) error {
	available := make(map[string]bool)
	for _, item := range evidence {
		for _, domain := range item.DomainKeys {
			available[domain] = true
		}
	}
	missing := make([]string, 0)
	for _, domain := range required {
		if !available[domain] {
			missing = append(missing, domain)
		}
	}
	if len(missing) != 0 {
		return fmt.Errorf("required framework domains have no candidate provider: %s", strings.Join(missing, ","))
	}
	return nil
}

func countCoveredDomains(required []string, selected map[string]bool) int {
	count := 0
	for _, domain := range required {
		if selected[domain] {
			count++
		}
	}
	return count
}

func requiredDomainsCovered(required []string, selected map[string]bool) bool {
	return countCoveredDomains(required, selected) == len(required)
}

func missingRequiredDomains(required []string, selected map[string]bool) []string {
	missing := make([]string, 0)
	for _, domain := range required {
		if !selected[domain] {
			missing = append(missing, domain)
		}
	}
	sort.Strings(missing)
	return missing
}
