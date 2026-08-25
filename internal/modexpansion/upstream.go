package modexpansion

import (
	"fmt"
	"sort"
	"strings"
	"unicode"

	"skyrimmodops/supervisor/internal/modlistplanner"
)

func validateEvent141InputSurface(catalog modlistplanner.Catalog, adaptive []modlistplanner.AdaptiveEvidence) error {
	if catalog.SchemaVersion != modlistplanner.CatalogSchemaVersion {
		return fmt.Errorf("unexpected catalog schema %q", catalog.SchemaVersion)
	}
	if len(catalog.Candidates) == 0 || len(catalog.Candidates) > maxCatalogCandidates {
		return fmt.Errorf("candidate catalog count must be 1..%d", maxCatalogCandidates)
	}
	byID := make(map[string]modlistplanner.Candidate, len(catalog.Candidates))
	for index, candidate := range catalog.Candidates {
		if !validEvent141CandidateID(candidate.ID) {
			return fmt.Errorf("candidate %d has invalid Event141 canonical id", index)
		}
		if candidate.Name == "" || len(candidate.Name) > 512 || strings.TrimSpace(candidate.Name) != candidate.Name || containsUnsafeMetadataRune(candidate.Name) || looksLikeLocalOrURLMetadata(candidate.Name) {
			return fmt.Errorf("candidate %q has invalid Event141 bounded name", candidate.ID)
		}
		if len(candidate.Category) > 128 || strings.TrimSpace(candidate.Category) != candidate.Category || containsUnsafeMetadataRune(candidate.Category) || looksLikeLocalOrURLMetadata(candidate.Category) {
			return fmt.Errorf("candidate %q has invalid Event141 bounded category", candidate.ID)
		}
		if candidate.QualityScore < 0 || candidate.QualityScore > 1000 {
			return fmt.Errorf("candidate %q quality_score must be 0..1000", candidate.ID)
		}
		if candidate.CPULoadWeight < 0 {
			return fmt.Errorf("candidate %q has negative cpu_load_weight", candidate.ID)
		}
		switch candidate.PluginClass {
		case modlistplanner.PluginNone, modlistplanner.PluginFull, modlistplanner.PluginLight:
		default:
			return fmt.Errorf("candidate %q has invalid plugin_class %q", candidate.ID, candidate.PluginClass)
		}
		if err := validateEvent141References(candidate.ID, candidate.Dependencies, "dependencies"); err != nil {
			return err
		}
		if err := validateEvent141References(candidate.ID, candidate.Conflicts, "conflicts"); err != nil {
			return err
		}
		if _, exists := byID[candidate.ID]; exists {
			return fmt.Errorf("duplicate candidate id %q", candidate.ID)
		}
		byID[candidate.ID] = candidate
	}
	for id, candidate := range byID {
		for _, dependency := range candidate.Dependencies {
			if _, ok := byID[dependency]; !ok {
				return fmt.Errorf("candidate %q references missing dependency %q", id, dependency)
			}
		}
		for _, conflict := range candidate.Conflicts {
			if _, ok := byID[conflict]; !ok {
				return fmt.Errorf("candidate %q references missing conflict %q", id, conflict)
			}
		}
	}
	if err := validateEvent141NoDependencyCycles(byID); err != nil {
		return err
	}

	if len(adaptive) != len(byID) || len(adaptive) > maxEvidenceRecords {
		return fmt.Errorf("adaptive evidence coverage mismatch: have %d records for %d candidates", len(adaptive), len(byID))
	}
	seen := make(map[string]bool, len(adaptive))
	for index, item := range adaptive {
		if !validEvent141CandidateID(item.CandidateID) {
			return fmt.Errorf("adaptive evidence %d has invalid candidate id", index)
		}
		if _, ok := byID[item.CandidateID]; !ok {
			return fmt.Errorf("adaptive evidence %d references unknown candidate %q", index, item.CandidateID)
		}
		if seen[item.CandidateID] {
			return fmt.Errorf("duplicate adaptive evidence for %q", item.CandidateID)
		}
		seen[item.CandidateID] = true
		if err := validateEvent141FeatureKeys(item.FeatureKeys, maxFeatureKeysPerCandidate, "feature_keys", item.CandidateID); err != nil {
			return err
		}
		if err := validateEvent141FeatureKeys(item.DomainKeys, maxDomainKeysPerCandidate, "domain_keys", item.CandidateID); err != nil {
			return err
		}
		if !item.RequiredInfrastructure && len(item.FeatureKeys) == 0 {
			return fmt.Errorf("candidate %q is a count-only addition without reviewed capability", item.CandidateID)
		}
		if item.MaintenanceScore < 0 || item.MaintenanceScore > 1000 {
			return fmt.Errorf("candidate %q maintenance_score must be 0..1000", item.CandidateID)
		}
		if !validUpperSHA256(item.MaintenanceEvidenceSHA256) {
			return fmt.Errorf("candidate %q has invalid maintenance evidence identity", item.CandidateID)
		}
		switch item.MaintenanceState {
		case "maintained", "stable_legacy", "deprecated", "unknown":
		default:
			return fmt.Errorf("candidate %q has unsupported maintenance_state %q", item.CandidateID, item.MaintenanceState)
		}
		weights := []int{item.PatchDebtWeight, item.ConflictRiskWeight, item.ScriptLoadWeight, item.GeneratorOutputWeight, item.WorldspaceRiskWeight, item.MCMRuntimeDebtWeight, item.SaveCompatibilityRisk}
		for _, weight := range weights {
			if weight < 0 || weight > 1_000_000 {
				return fmt.Errorf("candidate %q has adaptive risk weight outside 0..1000000", item.CandidateID)
			}
		}
		if item.NativeDLLCount < 0 || item.NativeDLLCount > 4096 {
			return fmt.Errorf("candidate %q native_dll_count must be 0..4096", item.CandidateID)
		}
	}
	return nil
}

func validEvent141CandidateID(value string) bool {
	if value == "" || len(value) > maxCandidateIDLength || strings.TrimSpace(value) != value || value != strings.ToLower(value) {
		return false
	}
	for index, r := range value {
		allowed := r >= 'a' && r <= 'z' || r >= '0' && r <= '9' || r == '.' || r == '_' || r == ':' || r == '-'
		if !allowed {
			return false
		}
		if index == 0 && !((r >= 'a' && r <= 'z') || (r >= '0' && r <= '9')) {
			return false
		}
	}
	return true
}

func validateEvent141References(owner string, values []string, label string) error {
	if len(values) > maxReferencesPerCandidate {
		return fmt.Errorf("candidate %q %s exceed %d entries", owner, label, maxReferencesPerCandidate)
	}
	seen := make(map[string]bool, len(values))
	for _, value := range values {
		if !validEvent141CandidateID(value) || value == owner {
			return fmt.Errorf("candidate %q has invalid %s reference %q", owner, label, value)
		}
		if seen[value] {
			return fmt.Errorf("candidate %q has duplicate %s reference %q", owner, label, value)
		}
		seen[value] = true
	}
	return nil
}

func validateEvent141FeatureKeys(values []string, ceiling int, label, owner string) error {
	if len(values) > ceiling {
		return fmt.Errorf("%s %q exceeds %d entries", label, owner, ceiling)
	}
	previous := ""
	for index, value := range values {
		if !validFeatureKey(value) {
			return fmt.Errorf("%s %q has invalid entry %q", label, owner, value)
		}
		if index > 0 && value <= previous {
			return fmt.Errorf("%s %q must be strictly sorted and unique", label, owner)
		}
		previous = value
	}
	return nil
}

func validateEvent141NoDependencyCycles(candidates map[string]modlistplanner.Candidate) error {
	const (
		unseen = iota
		visiting
		done
	)
	state := make(map[string]int, len(candidates))
	var visit func(string) error
	visit = func(id string) error {
		switch state[id] {
		case visiting:
			return fmt.Errorf("dependency cycle includes %q", id)
		case done:
			return nil
		}
		state[id] = visiting
		dependencies := append([]string(nil), candidates[id].Dependencies...)
		sort.Strings(dependencies)
		for _, dependency := range dependencies {
			if err := visit(dependency); err != nil {
				return err
			}
		}
		state[id] = done
		return nil
	}
	ids := sortedMapKeys(candidates)
	for _, id := range ids {
		if state[id] == unseen {
			if err := visit(id); err != nil {
				return err
			}
		}
	}
	return nil
}

func containsUnsafeMetadataRune(value string) bool {
	for _, r := range value {
		if unicode.IsControl(r) || unicode.Is(unicode.Cf, r) {
			return true
		}
	}
	return false
}

func looksLikeLocalOrURLMetadata(value string) bool {
	normalized := strings.ReplaceAll(value, "\\", "/")
	if strings.Contains(normalized, "://") || strings.HasPrefix(normalized, "/") || strings.HasPrefix(normalized, "~/") {
		return true
	}
	if len(normalized) >= 3 && normalized[1] == ':' && normalized[2] == '/' {
		return true
	}
	for _, component := range strings.Split(normalized, "/") {
		if component == "." || component == ".." {
			return true
		}
	}
	return false
}
