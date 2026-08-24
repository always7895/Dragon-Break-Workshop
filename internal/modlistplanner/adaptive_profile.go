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
