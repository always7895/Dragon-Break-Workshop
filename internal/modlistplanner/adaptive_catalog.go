package modlistplanner

import (
	"fmt"
	"sort"
	"strings"
)

func validateAdaptiveCatalogBounds(catalog Catalog) error {
	if len(catalog.Candidates) == 0 {
		return nil
	}
	if len(catalog.Candidates) > maxAdaptiveEvidenceRecords {
		return fmt.Errorf("candidate catalog exceeds %d records", maxAdaptiveEvidenceRecords)
	}
	for index, candidate := range catalog.Candidates {
		if !validAdaptiveCandidateID(candidate.ID) {
			return fmt.Errorf("candidate %d has invalid bounded canonical id", index)
		}
		if candidate.Name == "" || len(candidate.Name) > maxAdaptiveCandidateName || strings.TrimSpace(candidate.Name) != candidate.Name || strings.ContainsAny(candidate.Name, "\r\n\t") || looksLikeAdaptiveLocalPath(candidate.Name) {
			return fmt.Errorf("candidate %q has invalid bounded name", candidate.ID)
		}
		if len(candidate.Category) > maxAdaptiveCategoryLength || strings.ContainsAny(candidate.Category, "\r\n\t") || looksLikeAdaptiveLocalPath(candidate.Category) {
			return fmt.Errorf("candidate %q has invalid bounded category", candidate.ID)
		}
		if len(candidate.Dependencies) > maxAdaptiveReferencesPerMod || len(candidate.Conflicts) > maxAdaptiveReferencesPerMod {
			return fmt.Errorf("candidate %q dependency/conflict references exceed %d", candidate.ID, maxAdaptiveReferencesPerMod)
		}
		for _, value := range append(append([]string(nil), candidate.Dependencies...), candidate.Conflicts...) {
			if !validAdaptiveCandidateID(value) {
				return fmt.Errorf("candidate %q has invalid bounded reference %q", candidate.ID, value)
			}
		}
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

func adaptiveConflictReason(closure []string, candidates map[string]Candidate, selected map[string]bool) string {
	inClosure := make(map[string]bool, len(closure))
	for _, id := range closure {
		inClosure[id] = true
	}
	orderedClosure := append([]string(nil), closure...)
	sort.Strings(orderedClosure)
	selectedIDs := make([]string, 0, len(selected))
	for id := range selected {
		selectedIDs = append(selectedIDs, id)
	}
	sort.Strings(selectedIDs)
	for _, id := range orderedClosure {
		for _, conflict := range candidates[id].Conflicts {
			if selected[conflict] || inClosure[conflict] {
				return fmt.Sprintf("candidate %q conflicts with %q", id, conflict)
			}
		}
		for _, selectedID := range selectedIDs {
			for _, conflict := range candidates[selectedID].Conflicts {
				if conflict == id {
					return fmt.Sprintf("selected candidate %q conflicts with %q", selectedID, id)
				}
			}
		}
	}
	return ""
}
