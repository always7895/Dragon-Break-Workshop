package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
	"unicode"

	"skyrimmodops/supervisor/internal/modlistplanner"
)

func normalizeInputs(catalog modlistplanner.Catalog, adaptive []modlistplanner.AdaptiveEvidence, resources []ResourceEvidence, evaluationUnix int64) (map[string]modlistplanner.Candidate, map[string]modlistplanner.AdaptiveEvidence, map[string]ResourceEvidence, error) {
	if catalog.SchemaVersion != modlistplanner.CatalogSchemaVersion {
		return nil, nil, nil, fmt.Errorf("unexpected catalog schema %q", catalog.SchemaVersion)
	}
	if len(catalog.Candidates) == 0 || len(catalog.Candidates) > maxCatalogCandidates {
		return nil, nil, nil, fmt.Errorf("catalog candidate count must be 1..%d", maxCatalogCandidates)
	}
	candidates := make(map[string]modlistplanner.Candidate, len(catalog.Candidates))
	for index, raw := range catalog.Candidates {
		candidate := raw
		candidate.ID = strings.TrimSpace(candidate.ID)
		candidate.Name = strings.TrimSpace(candidate.Name)
		candidate.Category = strings.TrimSpace(candidate.Category)
		if !validCandidateID(candidate.ID) || candidate.Name == "" {
			return nil, nil, nil, fmt.Errorf("candidate %d has invalid id/name", index)
		}
		if _, exists := candidates[candidate.ID]; exists {
			return nil, nil, nil, fmt.Errorf("duplicate candidate %q", candidate.ID)
		}
		if len(candidate.Dependencies) > maxReferencesPerCandidate || len(candidate.Conflicts) > maxReferencesPerCandidate {
			return nil, nil, nil, fmt.Errorf("candidate %q exceeds reference ceiling", candidate.ID)
		}
		var err error
		candidate.Dependencies, err = normalizeCandidateRefs(candidate.ID, candidate.Dependencies, "dependency")
		if err != nil {
			return nil, nil, nil, err
		}
		candidate.Conflicts, err = normalizeCandidateRefs(candidate.ID, candidate.Conflicts, "conflict")
		if err != nil {
			return nil, nil, nil, err
		}
		switch candidate.PluginClass {
		case modlistplanner.PluginNone, modlistplanner.PluginFull, modlistplanner.PluginLight:
		default:
			return nil, nil, nil, fmt.Errorf("candidate %q has unsupported plugin class %q", candidate.ID, candidate.PluginClass)
		}
		if candidate.QualityScore < 0 {
			return nil, nil, nil, fmt.Errorf("candidate %q has negative quality score", candidate.ID)
		}
		candidates[candidate.ID] = candidate
	}
	for _, candidate := range candidates {
		for _, ref := range append(append([]string(nil), candidate.Dependencies...), candidate.Conflicts...) {
			if _, ok := candidates[ref]; !ok {
				return nil, nil, nil, fmt.Errorf("candidate %q references unknown candidate %q", candidate.ID, ref)
			}
		}
	}

	if len(adaptive) != len(candidates) || len(adaptive) > maxEvidenceRecords {
		return nil, nil, nil, fmt.Errorf("adaptive evidence coverage mismatch: have %d records for %d candidates", len(adaptive), len(candidates))
	}
	adaptiveByID := make(map[string]modlistplanner.AdaptiveEvidence, len(adaptive))
	for index, raw := range adaptive {
		item := raw
		item.CandidateID = strings.TrimSpace(item.CandidateID)
		if _, ok := candidates[item.CandidateID]; !ok {
			return nil, nil, nil, fmt.Errorf("adaptive evidence %d references unknown candidate %q", index, item.CandidateID)
		}
		if _, exists := adaptiveByID[item.CandidateID]; exists {
			return nil, nil, nil, fmt.Errorf("duplicate adaptive evidence for %q", item.CandidateID)
		}
		var err error
		item.FeatureKeys, err = normalizeFeatureKeys(item.FeatureKeys, maxFeatureKeysPerCandidate, "feature_keys", item.CandidateID)
		if err != nil {
			return nil, nil, nil, err
		}
		item.DomainKeys, err = normalizeFeatureKeys(item.DomainKeys, maxDomainKeysPerCandidate, "domain_keys", item.CandidateID)
		if err != nil {
			return nil, nil, nil, err
		}
		if !item.RequiredInfrastructure && len(item.FeatureKeys) == 0 {
			return nil, nil, nil, fmt.Errorf("candidate %q is a count-only addition without reviewed capability", item.CandidateID)
		}
		if !validUpperSHA256(item.MaintenanceEvidenceSHA256) {
			return nil, nil, nil, fmt.Errorf("candidate %q has invalid maintenance evidence identity", item.CandidateID)
		}
		if item.MaintenanceScore < 0 || item.MaintenanceScore > 1000 {
			return nil, nil, nil, fmt.Errorf("candidate %q maintenance_score must be 0..1000", item.CandidateID)
		}
		adaptiveByID[item.CandidateID] = item
	}

	if evaluationUnix <= 0 {
		return nil, nil, nil, fmt.Errorf("evaluation_unix must be positive")
	}
	if len(resources) != len(candidates) || len(resources) > maxEvidenceRecords {
		return nil, nil, nil, fmt.Errorf("resource evidence coverage mismatch: have %d records for %d candidates", len(resources), len(candidates))
	}
	resourcesByID := make(map[string]ResourceEvidence, len(resources))
	for index, raw := range resources {
		item := raw
		item.CandidateID = strings.TrimSpace(item.CandidateID)
		if _, ok := candidates[item.CandidateID]; !ok {
			return nil, nil, nil, fmt.Errorf("resource evidence %d references unknown candidate %q", index, item.CandidateID)
		}
		if _, exists := resourcesByID[item.CandidateID]; exists {
			return nil, nil, nil, fmt.Errorf("duplicate resource evidence for %q", item.CandidateID)
		}
		if err := validateProviderEvidence(item.ProviderTrustState, item.ObservedUnix, item.TTLSeconds, item.EvidenceSHA256, item.Reviewed, evaluationUnix); err != nil {
			return nil, nil, nil, fmt.Errorf("candidate %q resource evidence: %w", item.CandidateID, err)
		}
		resourcesByID[item.CandidateID] = item
	}
	return candidates, adaptiveByID, resourcesByID, nil
}

func normalizeCandidateRefs(owner string, values []string, label string) ([]string, error) {
	normalized := append([]string(nil), values...)
	for i := range normalized {
		normalized[i] = strings.TrimSpace(normalized[i])
		if !validCandidateID(normalized[i]) || normalized[i] == owner {
			return nil, fmt.Errorf("candidate %q has invalid %s reference %q", owner, label, normalized[i])
		}
	}
	sort.Strings(normalized)
	for i := 1; i < len(normalized); i++ {
		if normalized[i] == normalized[i-1] {
			return nil, fmt.Errorf("candidate %q has duplicate %s reference %q", owner, label, normalized[i])
		}
	}
	return normalized, nil
}

func normalizeFeatureKeys(values []string, ceiling int, label, owner string) ([]string, error) {
	if len(values) > ceiling {
		return nil, fmt.Errorf("%s %q exceeds %d entries", label, owner, ceiling)
	}
	normalized := append([]string(nil), values...)
	sort.Strings(normalized)
	for i, value := range normalized {
		if !validFeatureKey(value) {
			return nil, fmt.Errorf("%s %q has invalid entry %q", label, owner, value)
		}
		if i > 0 && value == normalized[i-1] {
			return nil, fmt.Errorf("%s %q contains duplicate entry %q", label, owner, value)
		}
	}
	return normalized, nil
}

func validCandidateID(value string) bool {
	if value == "" || len(value) > maxCandidateIDLength || strings.TrimSpace(value) != value {
		return false
	}
	lower := strings.ToLower(value)
	if strings.Contains(lower, "://") || strings.HasPrefix(lower, "file:") || strings.ContainsAny(value, "\\\r\n\t") {
		return false
	}
	for _, r := range value {
		if unicode.IsControl(r) || unicode.Is(unicode.Cf, r) {
			return false
		}
	}
	return true
}

func validFeatureKey(value string) bool {
	if value == "" || len(value) > maxFeatureKeyLength || strings.TrimSpace(value) != value || value != strings.ToLower(value) {
		return false
	}
	for index, r := range value {
		allowed := r >= 'a' && r <= 'z' || r >= '0' && r <= '9' || r == '.' || r == '_' || r == ':' || r == '/' || r == '-'
		if !allowed {
			return false
		}
		if index == 0 && !((r >= 'a' && r <= 'z') || (r >= '0' && r <= '9')) {
			return false
		}
	}
	return true
}

func validUpperSHA256(value string) bool {
	if len(value) != 64 || value != strings.ToUpper(value) {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func validateProviderEvidence(trust string, observedUnix, ttlSeconds int64, evidenceSHA string, reviewed bool, evaluationUnix int64) error {
	if !reviewed {
		return fmt.Errorf("evidence must be reviewed")
	}
	switch trust {
	case "trusted_primary", "trusted_secondary":
	default:
		return fmt.Errorf("provider trust state %q is not admissible", trust)
	}
	if observedUnix <= 0 || observedUnix > evaluationUnix {
		return fmt.Errorf("observed_unix must be positive and <= evaluation_unix")
	}
	if ttlSeconds <= 0 || ttlSeconds > maxProviderEvidenceTTLSeconds {
		return fmt.Errorf("ttl_seconds must be 1..%d", maxProviderEvidenceTTLSeconds)
	}
	if evaluationUnix-observedUnix > ttlSeconds {
		return fmt.Errorf("provider evidence is stale")
	}
	if !validUpperSHA256(evidenceSHA) {
		return fmt.Errorf("invalid evidence_sha256")
	}
	return nil
}

func candidateAdmissibilityReasons(candidate modlistplanner.Candidate, evidence modlistplanner.AdaptiveEvidence) []string {
	reasons := make([]string, 0)
	if !evidence.MaintenanceEvidenceCurrent {
		reasons = append(reasons, "maintenance evidence is stale")
	}
	if evidence.MaintenanceState != "maintained" && evidence.MaintenanceState != "stable_legacy" {
		reasons = append(reasons, "maintenance state is not admissible")
	}
	if !evidence.DependencyClosureComplete {
		reasons = append(reasons, "dependency closure evidence is incomplete")
	}
	if !evidence.ConflictClosureComplete {
		reasons = append(reasons, "conflict closure evidence is incomplete")
	}
	if !evidence.PatchClosureComplete {
		reasons = append(reasons, "required patch closure is incomplete")
	}
	if !evidence.ReviewedHandlingComplete {
		reasons = append(reasons, "reviewed handling is incomplete")
	}
	if !evidence.RuntimeCompatibilityComplete {
		reasons = append(reasons, "runtime compatibility is incomplete")
	}
	if evidence.NativeDLLCount > 0 && !evidence.NativeABICompatibilityComplete {
		reasons = append(reasons, "native ABI compatibility is incomplete")
	}
	if evidence.GeneratorOutputWeight > 0 && !evidence.GeneratorOutputsComplete {
		reasons = append(reasons, "generator outputs are incomplete")
	}
	if evidence.MCMRuntimeDebtWeight > 0 && !evidence.MCMSettingsPlanComplete {
		reasons = append(reasons, "MCM settings plan is incomplete")
	}
	if !evidence.RequiredLocalizationResourcesComplete {
		reasons = append(reasons, "required localization resources are incomplete")
	}
	if !evidence.SaveCompatibilityAdmissible {
		reasons = append(reasons, "save compatibility is not admissible")
	}
	if candidate.PlayerVisibleText && !candidate.ZHTWReady {
		reasons = append(reasons, "Traditional Chinese localization is not ready")
	}
	sort.Strings(reasons)
	return reasons
}

func candidateIdentity(candidate modlistplanner.Candidate, evidence modlistplanner.AdaptiveEvidence, resource ResourceEvidence) string {
	type canonical struct {
		Candidate modlistplanner.Candidate        `json:"candidate"`
		Evidence  modlistplanner.AdaptiveEvidence `json:"adaptive_evidence"`
		Resource  ResourceEvidence                `json:"resource_evidence"`
	}
	candidate.Dependencies = append([]string(nil), candidate.Dependencies...)
	candidate.Conflicts = append([]string(nil), candidate.Conflicts...)
	sort.Strings(candidate.Dependencies)
	sort.Strings(candidate.Conflicts)
	evidence.FeatureKeys = append([]string(nil), evidence.FeatureKeys...)
	evidence.DomainKeys = append([]string(nil), evidence.DomainKeys...)
	sort.Strings(evidence.FeatureKeys)
	sort.Strings(evidence.DomainKeys)
	raw, _ := json.Marshal(canonical{Candidate: candidate, Evidence: evidence, Resource: resource})
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func equalStrings(a, b []string) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}
