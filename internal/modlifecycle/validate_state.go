package modlifecycle

import (
	"encoding/hex"
	"errors"
	"fmt"
	"sort"
	"strings"
	"time"
	"unicode"
)

func validateModState(label string, state ModState) error {
	required := []struct {
		name  string
		value string
	}{
		{name: "id", value: state.ID},
		{name: "lineage_id", value: state.LineageID},
		{name: "version", value: state.Version},
		{name: "provider", value: state.Provider},
		{name: "provider_mod_id", value: state.ProviderModID},
		{name: "provider_file_id", value: state.ProviderFileID},
		{name: "runtime_key", value: state.RuntimeKey},
		{name: "maintenance_state", value: state.MaintenanceState},
	}
	for _, field := range required {
		if !validCanonicalIdentity(field.value) {
			return fmt.Errorf("%s %s is empty, oversized, or non-canonical", label, field.name)
		}
	}
	if state.SKSEKey != "" && !validCanonicalIdentity(state.SKSEKey) {
		return fmt.Errorf("%s skse_key is non-canonical", label)
	}
	if state.ABIKey != "" && !validCanonicalIdentity(state.ABIKey) {
		return fmt.Errorf("%s abi_key is non-canonical", label)
	}
	if !validSHA256(state.ArchiveSHA256) || !validSHA256(state.ContentSHA256) || !validSHA256(state.MaintenanceEvidence) {
		return fmt.Errorf("%s has invalid SHA-256 identity", label)
	}
	if err := validateObservedAtUTC(state.MaintenanceObservedAtUTC); err != nil {
		return fmt.Errorf("%s maintenance timestamp: %w", label, err)
	}
	switch state.MaintenanceState {
	case "maintained", "stable_legacy", "deprecated", "unknown":
	default:
		return fmt.Errorf("%s has unsupported maintenance_state %q", label, state.MaintenanceState)
	}
	lists := []struct {
		name   string
		values []string
	}{
		{name: "features", values: state.Features},
		{name: "dependencies", values: state.Dependencies},
		{name: "patches", values: state.Patches},
		{name: "translations", values: state.Translations},
		{name: "generated_outputs", values: state.GeneratedOutputs},
		{name: "mcm_keys", values: state.MCMKeys},
		{name: "save_data_kinds", values: state.SaveDataKinds},
	}
	for _, list := range lists {
		if err := validateSortedUnique(list.values, label+"."+list.name); err != nil {
			return err
		}
	}
	return nil
}

func validCanonicalIdentity(value string) bool {
	if value == "" || len(value) > maxIdentityLength || strings.TrimSpace(value) != value {
		return false
	}
	for _, r := range value {
		if unicode.IsControl(r) || unicode.Is(unicode.Cf, r) {
			return false
		}
	}
	if looksLikeAbsoluteOrRedirectingPath(value) {
		return false
	}
	return true
}

func looksLikeAbsoluteOrRedirectingPath(value string) bool {
	normalized := strings.ReplaceAll(value, "\\", "/")
	lower := strings.ToLower(normalized)
	if strings.Contains(normalized, "://") || strings.HasPrefix(normalized, "/") || strings.HasPrefix(normalized, "~/") || strings.HasPrefix(lower, "file:") {
		return true
	}
	if len(normalized) >= 3 && ((normalized[0] >= 'A' && normalized[0] <= 'Z') || (normalized[0] >= 'a' && normalized[0] <= 'z')) && normalized[1] == ':' && normalized[2] == '/' {
		return true
	}
	for _, component := range strings.Split(normalized, "/") {
		if component == ".." || component == "." {
			return true
		}
	}
	return false
}

func validateObservedAtUTC(value string) error {
	if !strings.HasSuffix(value, "Z") {
		return errors.New("must use canonical UTC RFC3339")
	}
	parsed, err := time.Parse(time.RFC3339, value)
	if err != nil || parsed.Format(time.RFC3339) != value {
		return errors.New("must use canonical UTC RFC3339")
	}
	return nil
}

func validRelationship(value string) bool {
	switch value {
	case RelationshipUpdateInPlace, RelationshipSupersedesVersion, RelationshipDirectSuccessor, RelationshipMaintainedFork, RelationshipFullRewrite, RelationshipPartialReplacement, RelationshipCompatibilityReplace, RelationshipOptionalAlternative, RelationshipPatchOnly, RelationshipTranslationOverlay, RelationshipRequiredLegacyBase, RelationshipByteIdenticalRepack, RelationshipUnknownAmbiguous:
		return true
	default:
		return false
	}
}

func validateSortedUnique(values []string, label string) error {
	if len(values) > maxListEntries {
		return fmt.Errorf("%s exceeds %d entries", label, maxListEntries)
	}
	previous := ""
	for index, value := range values {
		if !validCanonicalIdentity(value) {
			return fmt.Errorf("%s contains an empty, oversized, or non-canonical value", label)
		}
		if index > 0 && value <= previous {
			return fmt.Errorf("%s must be strictly sorted and unique", label)
		}
		previous = value
	}
	return nil
}

func missingFeatures(current, candidate, reviewedRemoved []string) []string {
	candidateSet := make(map[string]bool, len(candidate))
	for _, value := range candidate {
		candidateSet[value] = true
	}
	removedSet := make(map[string]bool, len(reviewedRemoved))
	for _, value := range reviewedRemoved {
		removedSet[value] = true
	}
	missing := make([]string, 0)
	for _, value := range current {
		if !candidateSet[value] && !removedSet[value] {
			missing = append(missing, value)
		}
	}
	sort.Strings(missing)
	return missing
}

func validSHA256(value string) bool {
	if len(value) != 64 || value != strings.ToUpper(value) {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}
