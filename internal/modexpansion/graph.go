package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/modlistplanner"
)

func validateBaselineSetGraph(graph BaselineSetGraph, candidates map[string]modlistplanner.Candidate, adaptive map[string]modlistplanner.AdaptiveEvidence, resources map[string]ResourceEvidence) error {
	if graph.SchemaVersion != BaselineSetGraphSchemaVersion {
		return fmt.Errorf("unexpected baseline set graph schema %q", graph.SchemaVersion)
	}
	if !validUpperSHA256(graph.BaselinePlanSHA256) || !validUpperSHA256(graph.BaselineFeatureProfileSHA256) {
		return fmt.Errorf("baseline plan and feature-profile identities must be SHA-256")
	}
	if graph.Generation <= 0 {
		return fmt.Errorf("baseline generation must be positive")
	}
	if len(graph.Nodes) == 0 || len(graph.Nodes) > ValidatedSinglePlanEnvelope {
		return fmt.Errorf("baseline node count must be 1..%d", ValidatedSinglePlanEnvelope)
	}
	requiredFeatures, err := normalizeFeatureKeys(graph.RequiredFeatureKeys, maxRequiredFeatureGoals, "required_feature_keys", "baseline")
	if err != nil {
		return err
	}
	requiredDomains, err := normalizeFeatureKeys(graph.RequiredDomainKeys, maxRequiredDomainGoals, "required_domain_keys", "baseline")
	if err != nil {
		return err
	}
	if !equalStrings(graph.RequiredFeatureKeys, requiredFeatures) || !equalStrings(graph.RequiredDomainKeys, requiredDomains) {
		return fmt.Errorf("baseline required feature/domain keys must be strictly sorted and unique")
	}
	if !graph.ProposalOnly || graph.FormalProfileWriteAuthorized || graph.ModActivationAuthorized || graph.LOOTExecutionAuthorized || graph.LoadOrderApplyAuthorized || graph.FilesystemWriteAuthorized || graph.NetworkCallsAuthorized {
		return fmt.Errorf("baseline set graph opens a production safety boundary")
	}

	selected := make(map[string]bool, len(graph.Nodes))
	features := make(map[string]bool)
	domains := make(map[string]bool)
	full := 0
	light := 0
	totals := resourceTotals{}
	previous := ""
	for index, node := range graph.Nodes {
		if !validCandidateID(node.CandidateID) || (index > 0 && node.CandidateID <= previous) {
			return fmt.Errorf("baseline nodes must be strictly sorted and unique by candidate_id")
		}
		previous = node.CandidateID
		candidate, ok := candidates[node.CandidateID]
		if !ok {
			return fmt.Errorf("baseline candidate %q is absent from the current catalog", node.CandidateID)
		}
		evidence, ok := adaptive[node.CandidateID]
		if !ok {
			return fmt.Errorf("baseline candidate %q lacks adaptive evidence", node.CandidateID)
		}
		resource, ok := resources[node.CandidateID]
		if !ok {
			return fmt.Errorf("baseline candidate %q lacks resource evidence", node.CandidateID)
		}
		if reasons := candidateAdmissibilityReasons(candidate, evidence); len(reasons) != 0 {
			return fmt.Errorf("baseline candidate %q is no longer admissible: %s", node.CandidateID, strings.Join(reasons, "; "))
		}
		if node.CandidateIdentitySHA256 != candidateIdentity(candidate, evidence, resource) {
			return fmt.Errorf("baseline candidate %q identity drift", node.CandidateID)
		}
		if !equalStrings(node.Dependencies, candidate.Dependencies) || !equalStrings(node.FeatureKeys, evidence.FeatureKeys) || !equalStrings(node.DomainKeys, evidence.DomainKeys) {
			return fmt.Errorf("baseline candidate %q graph metadata drift", node.CandidateID)
		}
		if node.PluginClass != candidate.PluginClass || node.SceneResidencyBytes != resource.SceneResidencyBytes || node.ShaderCacheBytes != resource.ShaderCacheBytes || node.VisualProfileVRAMBytes != resource.VisualProfileVRAMBytes {
			return fmt.Errorf("baseline candidate %q resource or plugin metadata drift", node.CandidateID)
		}
		selected[node.CandidateID] = true
		switch candidate.PluginClass {
		case modlistplanner.PluginFull:
			full++
		case modlistplanner.PluginLight:
			light++
		}
		if err := addResourceTotals(&totals, resource); err != nil {
			return fmt.Errorf("baseline resource totals: %w", err)
		}
		for _, feature := range evidence.FeatureKeys {
			features[feature] = true
		}
		for _, domain := range evidence.DomainKeys {
			domains[domain] = true
		}
	}
	for _, node := range graph.Nodes {
		for _, dependency := range node.Dependencies {
			if !selected[dependency] {
				return fmt.Errorf("baseline dependency closure is incomplete: %q requires %q", node.CandidateID, dependency)
			}
		}
	}
	if full != graph.FullPluginCount || light != graph.LightPluginCount {
		return fmt.Errorf("baseline plugin counts drift")
	}
	if totals.SceneResidencyBytes != graph.SceneResidencyBytes || totals.ShaderCacheBytes != graph.ShaderCacheBytes || totals.VisualProfileVRAMBytes != graph.VisualProfileVRAMBytes {
		return fmt.Errorf("baseline resource totals drift")
	}
	for _, feature := range requiredFeatures {
		if !features[feature] {
			return fmt.Errorf("baseline required feature %q is not covered", feature)
		}
	}
	for _, domain := range requiredDomains {
		if !domains[domain] {
			return fmt.Errorf("baseline required domain %q is not covered", domain)
		}
	}
	if !validUpperSHA256(graph.GraphSHA256) || graph.GraphSHA256 != baselineGraphIdentity(graph) {
		return fmt.Errorf("baseline set graph identity drift")
	}
	return nil
}

func validateReplacementSetGraph(graph ReplacementSetGraph, baseline BaselineSetGraph, candidates map[string]modlistplanner.Candidate, evaluationUnix int64) error {
	if graph.SchemaVersion != ReplacementGraphSchemaVersion {
		return fmt.Errorf("unexpected replacement set graph schema %q", graph.SchemaVersion)
	}
	if graph.BaselineSetGraphSHA256 != baseline.GraphSHA256 {
		return fmt.Errorf("replacement graph is not bound to the exact baseline set graph")
	}
	if len(graph.Edges) > maxReplacementEdges {
		return fmt.Errorf("replacement edge count exceeds %d", maxReplacementEdges)
	}
	if !graph.ProposalOnly || graph.AutomaticReplacementAuthorized || graph.AutomaticDeletionAuthorized || graph.FormalProfileWriteAuthorized || graph.ModActivationAuthorized || graph.FilesystemWriteAuthorized || graph.RuntimeSupervisorIntegration {
		return fmt.Errorf("replacement graph opens a production safety boundary")
	}
	baselineIDs := make(map[string]bool, len(baseline.Nodes))
	for _, node := range baseline.Nodes {
		baselineIDs[node.CandidateID] = true
	}
	previous := ""
	for index, edge := range graph.Edges {
		key := edge.CurrentCandidateID + "\x00" + edge.ReplacementCandidateID
		if !validCandidateID(edge.CurrentCandidateID) || !validCandidateID(edge.ReplacementCandidateID) || edge.CurrentCandidateID == edge.ReplacementCandidateID {
			return fmt.Errorf("replacement edge %d has invalid candidate identities", index)
		}
		if index > 0 && key <= previous {
			return fmt.Errorf("replacement edges must be strictly sorted and unique")
		}
		previous = key
		if !baselineIDs[edge.CurrentCandidateID] {
			return fmt.Errorf("replacement edge current candidate %q is not in the baseline", edge.CurrentCandidateID)
		}
		if _, ok := candidates[edge.ReplacementCandidateID]; !ok {
			return fmt.Errorf("replacement edge target %q is absent from the current catalog", edge.ReplacementCandidateID)
		}
		switch edge.Relationship {
		case "SUPERSEDES_VERSION", "DIRECT_SUCCESSOR", "MAINTAINED_FORK", "FULL_REWRITE", "PARTIAL_REPLACEMENT", "COMPATIBILITY_REPLACEMENT":
		default:
			return fmt.Errorf("replacement edge %q -> %q has unsupported relationship %q", edge.CurrentCandidateID, edge.ReplacementCandidateID, edge.Relationship)
		}
		if !edge.MigrationQualified || !edge.SaveCompatibilityAdmissible {
			return fmt.Errorf("replacement edge %q -> %q is not migration-qualified and save-compatible", edge.CurrentCandidateID, edge.ReplacementCandidateID)
		}
		if edge.MCMOrGeneratedOutputMigrationNeeded && !edge.MCMOrGeneratedOutputMigrationDone {
			return fmt.Errorf("replacement edge %q -> %q lacks required MCM/generated-output migration", edge.CurrentCandidateID, edge.ReplacementCandidateID)
		}
		if err := validateProviderEvidence(edge.ProviderTrustState, edge.ObservedUnix, edge.TTLSeconds, edge.EvidenceSHA256, true, evaluationUnix); err != nil {
			return fmt.Errorf("replacement edge %q -> %q evidence: %w", edge.CurrentCandidateID, edge.ReplacementCandidateID, err)
		}
	}
	if !validUpperSHA256(graph.GraphSHA256) || graph.GraphSHA256 != replacementGraphIdentity(graph) {
		return fmt.Errorf("replacement set graph identity drift")
	}
	return nil
}

func baselineGraphIdentity(graph BaselineSetGraph) string {
	graph.GraphSHA256 = ""
	raw, _ := json.Marshal(graph)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func replacementGraphIdentity(graph ReplacementSetGraph) string {
	graph.GraphSHA256 = ""
	raw, _ := json.Marshal(graph)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func addResourceTotals(totals *resourceTotals, item ResourceEvidence) error {
	var ok bool
	totals.SceneResidencyBytes, ok = safeAddUint64(totals.SceneResidencyBytes, item.SceneResidencyBytes)
	if !ok {
		return fmt.Errorf("scene residency overflow")
	}
	totals.ShaderCacheBytes, ok = safeAddUint64(totals.ShaderCacheBytes, item.ShaderCacheBytes)
	if !ok {
		return fmt.Errorf("shader cache overflow")
	}
	totals.VisualProfileVRAMBytes, ok = safeAddUint64(totals.VisualProfileVRAMBytes, item.VisualProfileVRAMBytes)
	if !ok {
		return fmt.Errorf("visual profile VRAM overflow")
	}
	return nil
}

func safeAddUint64(a, b uint64) (uint64, bool) {
	value := a + b
	return value, value >= a
}

func sortedMapKeys[T any](values map[string]T) []string {
	keys := make([]string, 0, len(values))
	for key := range values {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	return keys
}
