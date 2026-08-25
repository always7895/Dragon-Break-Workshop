package modlistplanner

import (
	"fmt"
	"sort"
	"strings"
	"unicode"
)

func validateAdaptiveCatalogBounds(catalog Catalog) error {
	if len(catalog.Candidates) > maxAdaptiveCatalogCandidates {
		return fmt.Errorf("candidate catalog exceeds %d records", maxAdaptiveCatalogCandidates)
	}
	for index, candidate := range catalog.Candidates {
		if !validAdaptiveCandidateID(candidate.ID) {
			return fmt.Errorf("candidate %d has invalid bounded canonical id", index)
		}
		if candidate.Name == "" || len(candidate.Name) > maxAdaptiveCandidateName || strings.TrimSpace(candidate.Name) != candidate.Name || containsAdaptiveControl(candidate.Name) || looksLikeAdaptiveLocalPath(candidate.Name) {
			return fmt.Errorf("candidate %q has invalid bounded name", candidate.ID)
		}
		if len(candidate.Category) > maxAdaptiveCategoryLength || strings.TrimSpace(candidate.Category) != candidate.Category || containsAdaptiveControl(candidate.Category) || looksLikeAdaptiveLocalPath(candidate.Category) {
			return fmt.Errorf("candidate %q has invalid bounded category", candidate.ID)
		}
		if len(candidate.Dependencies) > maxAdaptiveReferencesPerMod || len(candidate.Conflicts) > maxAdaptiveReferencesPerMod {
			return fmt.Errorf("candidate %q dependency/conflict references exceed %d", candidate.ID, maxAdaptiveReferencesPerMod)
		}
		if err := validateAdaptiveReferences(candidate.ID, "dependencies", candidate.Dependencies); err != nil {
			return err
		}
		if err := validateAdaptiveReferences(candidate.ID, "conflicts", candidate.Conflicts); err != nil {
			return err
		}
	}
	return nil
}

func validateAdaptiveReferences(owner, label string, values []string) error {
	seen := make(map[string]bool, len(values))
	for _, value := range values {
		if !validAdaptiveCandidateID(value) {
			return fmt.Errorf("candidate %q has invalid bounded %s reference %q", owner, label, value)
		}
		if seen[value] {
			return fmt.Errorf("candidate %q has duplicate %s reference %q", owner, label, value)
		}
		seen[value] = true
	}
	return nil
}

func normalizeAdaptiveCandidates(candidates map[string]Candidate) map[string]Candidate {
	normalized := make(map[string]Candidate, len(candidates))
	for id, candidate := range candidates {
		candidate.Dependencies = append([]string(nil), candidate.Dependencies...)
		candidate.Conflicts = append([]string(nil), candidate.Conflicts...)
		sort.Strings(candidate.Dependencies)
		sort.Strings(candidate.Conflicts)
		normalized[id] = candidate
	}
	return normalized
}

func validAdaptiveCandidateID(value string) bool {
	if value == "" || len(value) > maxAdaptiveCandidateIDLength || strings.TrimSpace(value) != value || value != strings.ToLower(value) {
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

func containsAdaptiveControl(value string) bool {
	for _, r := range value {
		if unicode.IsControl(r) || unicode.Is(unicode.Cf, r) {
			return true
		}
	}
	return false
}

func looksLikeAdaptiveLocalPath(value string) bool {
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

func adaptiveConflictReasons(closure []string, candidates map[string]Candidate, selected map[string]bool) []string {
	inClosure := make(map[string]bool, len(closure))
	for _, id := range closure {
		inClosure[id] = true
	}

	// The returned reason set is sorted and de-duplicated below, so sorting the
	// closure and selected IDs before collecting reasons adds no determinism.
	// Avoiding those per-candidate copies and sorts is material after a 5,000-MOD
	// frontier has been reached and the remaining catalog still needs complete
	// blocker accounting.
	reasons := make([]string, 0)
	for _, id := range closure {
		for _, conflict := range candidates[id].Conflicts {
			if selected[conflict] || inClosure[conflict] {
				reasons = append(reasons, fmt.Sprintf("candidate %q conflicts with %q", id, conflict))
			}
		}
		for selectedID := range selected {
			for _, conflict := range candidates[selectedID].Conflicts {
				if conflict == id {
					reasons = append(reasons, fmt.Sprintf("selected candidate %q conflicts with %q", selectedID, id))
				}
			}
		}
	}
	return uniqueSortedStrings(reasons)
}

func adaptiveConflictReason(closure []string, candidates map[string]Candidate, selected map[string]bool) string {
	return strings.Join(adaptiveConflictReasons(closure, candidates, selected), "; ")
}
