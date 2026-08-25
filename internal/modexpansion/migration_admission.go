package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"

	"skyrimmodops/supervisor/internal/modlistplanner"
)

const ReplacementMigrationAdmissionSchemaVersion = "modops.event142-replacement-migration-admission.v1"

type ReplacementMigrationAdmission struct {
	SchemaVersion                  string `json:"schema_version"`
	FeatureOntologySHA256          string `json:"feature_ontology_sha256"`
	BaselineSetGraphSHA256         string `json:"baseline_set_graph_sha256"`
	MigrationBundleSHA256          string `json:"migration_bundle_sha256"`
	InvalidationGraphSHA256        string `json:"invalidation_graph_sha256"`
	SourceNodeCount                int    `json:"source_node_count"`
	DestinationNodeCount           int    `json:"destination_node_count"`
	RelationCount                  int    `json:"relation_count"`
	AffectedArtifactCount          int    `json:"affected_artifact_count"`
	AdmissionSHA256                string `json:"admission_sha256"`
	ProposalOnly                   bool   `json:"proposal_only"`
	AutomaticReplacementAuthorized bool   `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized    bool   `json:"automatic_deletion_authorized"`
	InstallationAuthorized         bool   `json:"installation_authorized"`
	FormalProfileWriteAuthorized   bool   `json:"formal_profile_write_authorized"`
	ModActivationAuthorized        bool   `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized        bool   `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized       bool   `json:"load_order_apply_authorized"`
	PatchGenerationAuthorized      bool   `json:"patch_generation_authorized"`
	FilesystemWriteAuthorized      bool   `json:"filesystem_write_authorized"`
	NetworkCallsAuthorized         bool   `json:"network_calls_authorized"`
	RuntimeSupervisorIntegration   bool   `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation       bool   `json:"cloud_automatic_invocation"`
}

func AdmitReplacementMigrationControlDocuments(ontology FeatureOntology, baseline BaselineSetGraph, bundle ReplacementMigrationBundle, graph ReplacementInvalidationGraph) (ReplacementMigrationAdmission, error) {
	if err := validateMigrationAdmissionOntologySurface(ontology); err != nil {
		return ReplacementMigrationAdmission{}, err
	}
	if err := validateMigrationAdmissionBaselineSurface(baseline, ontology); err != nil {
		return ReplacementMigrationAdmission{}, err
	}
	if bundle.BaselineSetGraphSHA256 != baseline.GraphSHA256 {
		return ReplacementMigrationAdmission{}, fmt.Errorf("replacement migration bundle is not bound to the exact baseline set graph")
	}
	if err := validateMigrationAdmissionSourceSurface(baseline, bundle); err != nil {
		return ReplacementMigrationAdmission{}, err
	}
	if err := ValidateReplacementMigrationBundleAgainstOntology(bundle, ontology); err != nil {
		return ReplacementMigrationAdmission{}, fmt.Errorf("replacement migration bundle: %w", err)
	}
	if err := ValidateReplacementInvalidationGraph(graph, bundle); err != nil {
		return ReplacementMigrationAdmission{}, fmt.Errorf("replacement invalidation graph: %w", err)
	}

	admission := ReplacementMigrationAdmission{
		SchemaVersion:           ReplacementMigrationAdmissionSchemaVersion,
		FeatureOntologySHA256:   ontology.OntologySHA256,
		BaselineSetGraphSHA256:  baseline.GraphSHA256,
		MigrationBundleSHA256:   bundle.BundleSHA256,
		InvalidationGraphSHA256: graph.GraphSHA256,
		SourceNodeCount:         len(bundle.SourceSet),
		DestinationNodeCount:    len(bundle.DestinationSet),
		RelationCount:           len(bundle.Relations),
		AffectedArtifactCount:   len(graph.SourceAffectedArtifactSHA256s),
		ProposalOnly:            true,
	}
	admission.AdmissionSHA256 = replacementMigrationAdmissionIdentity(admission)
	return admission, nil
}

func validateMigrationAdmissionOntologySurface(ontology FeatureOntology) error {
	if ontology.SchemaVersion != FeatureOntologySchemaVersion || ontology.OntologyVersion != FoundationOntologyVersion {
		return fmt.Errorf("replacement migration admission requires the validated Foundation V1 ontology surface")
	}
	if !ontology.ProposalOnly || ontology.FilesystemWriteAuthorized || ontology.NetworkCallsAuthorized || ontology.FormalProfileWriteAuthorized || ontology.ModActivationAuthorized || ontology.LOOTExecutionAuthorized || ontology.LoadOrderApplyAuthorized || ontology.RuntimeSupervisorIntegration {
		return fmt.Errorf("replacement migration admission ontology opens a production safety boundary")
	}
	if !equalStrings(ontology.DomainKeys, modlistplanner.InitialFrameworkRequiredDomainKeys()) {
		return fmt.Errorf("replacement migration admission ontology must preserve the exact Event141 mandatory-domain set")
	}
	if len(ontology.Features) == 0 || len(ontology.Features) > maxRequiredFeatureGoals {
		return fmt.Errorf("replacement migration admission ontology feature count must be 1..%d", maxRequiredFeatureGoals)
	}
	domains := make(map[string]bool, len(ontology.DomainKeys))
	for _, domain := range ontology.DomainKeys {
		domains[domain] = true
	}
	features := make(map[string]OntologyFeature, len(ontology.Features))
	previousFeature := ""
	requiredCount := 0
	for index, feature := range ontology.Features {
		if !validFeatureKey(feature.FeatureID) || (index > 0 && feature.FeatureID <= previousFeature) {
			return fmt.Errorf("replacement migration admission ontology features must be strictly sorted and unique")
		}
		previousFeature = feature.FeatureID
		if !domains[feature.DomainKey] {
			return fmt.Errorf("replacement migration admission feature %q references a non-canonical domain", feature.FeatureID)
		}
		if !supportedMigrationFeatureClass(feature.Class) {
			return fmt.Errorf("replacement migration admission feature %q has unsupported class %q", feature.FeatureID, feature.Class)
		}
		if feature.Class == FeatureClassRequired {
			requiredCount++
		}
		if !validUpperSHA256(feature.ReviewEvidenceSHA256) {
			return fmt.Errorf("replacement migration admission feature %q has invalid review evidence identity", feature.FeatureID)
		}
		if len(feature.ProviderCandidateIDs) == 0 || len(feature.ProviderCandidateIDs) > maxCatalogCandidates {
			return fmt.Errorf("replacement migration admission feature %q must have bounded reviewed providers", feature.FeatureID)
		}
		previousProvider := ""
		for providerIndex, providerID := range feature.ProviderCandidateIDs {
			if !validEvent141CandidateID(providerID) || (providerIndex > 0 && providerID <= previousProvider) {
				return fmt.Errorf("replacement migration admission feature %q provider ids must be strictly sorted canonical Event141 ids", feature.FeatureID)
			}
			previousProvider = providerID
		}
		if feature.Deprecated != (len(feature.SupersededByFeatureIDs) != 0) {
			return fmt.Errorf("replacement migration admission feature %q has inconsistent deprecation migration metadata", feature.FeatureID)
		}
		previousTarget := ""
		for targetIndex, targetID := range feature.SupersededByFeatureIDs {
			if !validFeatureKey(targetID) || targetID == feature.FeatureID || (targetIndex > 0 && targetID <= previousTarget) {
				return fmt.Errorf("replacement migration admission feature %q has invalid migration targets", feature.FeatureID)
			}
			previousTarget = targetID
		}
		features[feature.FeatureID] = feature
	}
	if requiredCount == 0 {
		return fmt.Errorf("replacement migration admission ontology must define at least one required feature")
	}
	for _, feature := range ontology.Features {
		for _, targetID := range feature.SupersededByFeatureIDs {
			target, ok := features[targetID]
			if !ok || target.Deprecated {
				return fmt.Errorf("replacement migration admission deprecated feature %q has an inadmissible migration target", feature.FeatureID)
			}
		}
	}
	previousAlias := ""
	for index, alias := range ontology.Aliases {
		if !validFeatureKey(alias.AliasID) || (index > 0 && alias.AliasID <= previousAlias) {
			return fmt.Errorf("replacement migration admission aliases must be strictly sorted and unique")
		}
		previousAlias = alias.AliasID
		if _, collides := features[alias.AliasID]; collides {
			return fmt.Errorf("replacement migration admission alias %q collides with a canonical feature", alias.AliasID)
		}
		target, ok := features[alias.CanonicalFeatureID]
		if !ok || target.Deprecated {
			return fmt.Errorf("replacement migration admission alias %q lacks a non-deprecated canonical target", alias.AliasID)
		}
		switch alias.Relationship {
		case "equivalent", "supersedes", "partial_overlap":
		default:
			return fmt.Errorf("replacement migration admission alias %q has unsupported relationship", alias.AliasID)
		}
		if !validUpperSHA256(alias.ReviewEvidenceSHA256) {
			return fmt.Errorf("replacement migration admission alias %q has invalid review evidence identity", alias.AliasID)
		}
	}
	if !validUpperSHA256(ontology.OntologySHA256) || ontology.OntologySHA256 != featureOntologyIdentity(ontology) {
		return fmt.Errorf("replacement migration admission ontology identity drift")
	}
	return nil
}

func validateMigrationAdmissionBaselineSurface(baseline BaselineSetGraph, ontology FeatureOntology) error {
	if baseline.SchemaVersion != BaselineSetGraphSchemaVersion {
		return fmt.Errorf("unexpected baseline set graph schema %q", baseline.SchemaVersion)
	}
	if !baseline.ProposalOnly || baseline.FormalProfileWriteAuthorized || baseline.ModActivationAuthorized || baseline.LOOTExecutionAuthorized || baseline.LoadOrderApplyAuthorized || baseline.FilesystemWriteAuthorized || baseline.NetworkCallsAuthorized {
		return fmt.Errorf("replacement migration admission baseline opens a production safety boundary")
	}
	if baseline.FeatureOntologySHA256 != ontology.OntologySHA256 {
		return fmt.Errorf("replacement migration admission baseline is not bound to the exact ontology")
	}
	if !validUpperSHA256(baseline.BaselinePlanSHA256) || !validUpperSHA256(baseline.BaselineFeatureProfileSHA256) || !validUpperSHA256(baseline.FoundationReferenceSHA256) {
		return fmt.Errorf("replacement migration admission baseline provenance identities must be valid SHA-256 values")
	}
	if baseline.Generation <= 0 || len(baseline.Nodes) == 0 || len(baseline.Nodes) > ValidatedSinglePlanEnvelope {
		return fmt.Errorf("replacement migration admission baseline node count/generation is outside the validated envelope")
	}
	if err := validateCanonicalFeatureSet(baseline.RequiredFeatureKeys, "baseline required_feature_keys"); err != nil || len(baseline.RequiredFeatureKeys) == 0 || len(baseline.RequiredFeatureKeys) > maxRequiredFeatureGoals {
		return fmt.Errorf("replacement migration admission baseline has invalid required feature coverage")
	}
	ontologyFeatures := make(map[string]OntologyFeature, len(ontology.Features))
	expectedRequiredFeatures := make([]string, 0)
	for _, feature := range ontology.Features {
		if feature.Deprecated {
			continue
		}
		ontologyFeatures[feature.FeatureID] = feature
		if feature.Class == FeatureClassRequired {
			expectedRequiredFeatures = append(expectedRequiredFeatures, feature.FeatureID)
		}
	}
	if !equalStrings(baseline.RequiredFeatureKeys, expectedRequiredFeatures) {
		return fmt.Errorf("replacement migration admission baseline required feature set drifted from the authoritative ontology")
	}
	profileSHA256, err := modlistplanner.InitialFrameworkFeatureProfileSHA256(baseline.RequiredFeatureKeys)
	if err != nil {
		return fmt.Errorf("replacement migration admission baseline feature profile: %w", err)
	}
	if baseline.BaselineFeatureProfileSHA256 != profileSHA256 {
		return fmt.Errorf("replacement migration admission baseline feature-profile identity drift")
	}
	if !equalStrings(baseline.RequiredDomainKeys, modlistplanner.InitialFrameworkRequiredDomainKeys()) {
		return fmt.Errorf("replacement migration admission baseline must preserve the exact Event141 mandatory-domain set")
	}
	selected := make(map[string]BaselineNode, len(baseline.Nodes))
	coveredFeatures := make(map[string]bool)
	coveredDomains := make(map[string]bool)
	fullPlugins := 0
	lightPlugins := 0
	var sceneResidency uint64
	var shaderCache uint64
	var visualVRAM uint64
	previousNode := ""
	for index, node := range baseline.Nodes {
		if !validEvent141CandidateID(node.CandidateID) || (index > 0 && node.CandidateID <= previousNode) || !validUpperSHA256(node.CandidateIdentitySHA256) {
			return fmt.Errorf("replacement migration admission baseline nodes must be strictly sorted canonical identities")
		}
		previousNode = node.CandidateID
		if err := validateEvent141References(node.CandidateID, node.Dependencies, "dependencies"); err != nil {
			return fmt.Errorf("replacement migration admission baseline: %w", err)
		}
		if err := validateEvent141FeatureKeys(node.FeatureKeys, maxFeatureKeysPerCandidate, "feature_keys", node.CandidateID); err != nil {
			return fmt.Errorf("replacement migration admission baseline: %w", err)
		}
		if err := validateEvent141FeatureKeys(node.DomainKeys, maxDomainKeysPerCandidate, "domain_keys", node.CandidateID); err != nil {
			return fmt.Errorf("replacement migration admission baseline: %w", err)
		}
		for _, domain := range node.DomainKeys {
			if !containsSorted(modlistplanner.InitialFrameworkRequiredDomainKeys(), domain) {
				return fmt.Errorf("replacement migration admission baseline node %q references a non-canonical domain", node.CandidateID)
			}
			coveredDomains[domain] = true
		}
		for _, featureID := range node.FeatureKeys {
			feature, ok := ontologyFeatures[featureID]
			if !ok {
				return fmt.Errorf("replacement migration admission baseline node %q references an unknown or deprecated ontology feature %q", node.CandidateID, featureID)
			}
			if !containsSorted(feature.ProviderCandidateIDs, node.CandidateID) {
				return fmt.Errorf("replacement migration admission baseline node %q is not a reviewed provider for feature %q", node.CandidateID, featureID)
			}
			coveredFeatures[featureID] = true
		}
		switch node.PluginClass {
		case modlistplanner.PluginNone:
		case modlistplanner.PluginFull:
			fullPlugins++
		case modlistplanner.PluginLight:
			lightPlugins++
		default:
			return fmt.Errorf("replacement migration admission baseline node %q has unsupported plugin class", node.CandidateID)
		}
		var ok bool
		sceneResidency, ok = safeAddUint64(sceneResidency, node.SceneResidencyBytes)
		if !ok {
			return fmt.Errorf("replacement migration admission baseline scene-residency total overflow")
		}
		shaderCache, ok = safeAddUint64(shaderCache, node.ShaderCacheBytes)
		if !ok {
			return fmt.Errorf("replacement migration admission baseline shader-cache total overflow")
		}
		visualVRAM, ok = safeAddUint64(visualVRAM, node.VisualProfileVRAMBytes)
		if !ok {
			return fmt.Errorf("replacement migration admission baseline visual-VRAM total overflow")
		}
		selected[node.CandidateID] = node
	}
	for _, node := range baseline.Nodes {
		for _, dependency := range node.Dependencies {
			if _, ok := selected[dependency]; !ok {
				return fmt.Errorf("replacement migration admission baseline dependency closure is incomplete")
			}
		}
	}
	for _, feature := range baseline.RequiredFeatureKeys {
		if !coveredFeatures[feature] {
			return fmt.Errorf("replacement migration admission baseline required feature coverage is incomplete")
		}
	}
	for _, domain := range baseline.RequiredDomainKeys {
		if !coveredDomains[domain] {
			return fmt.Errorf("replacement migration admission baseline required domain coverage is incomplete")
		}
	}
	if fullPlugins != baseline.FullPluginCount || lightPlugins != baseline.LightPluginCount || sceneResidency != baseline.SceneResidencyBytes || shaderCache != baseline.ShaderCacheBytes || visualVRAM != baseline.VisualProfileVRAMBytes {
		return fmt.Errorf("replacement migration admission baseline aggregate accounting drift")
	}
	if !validUpperSHA256(baseline.GraphSHA256) || baseline.GraphSHA256 != baselineGraphIdentity(baseline) {
		return fmt.Errorf("replacement migration admission baseline identity drift")
	}
	return nil
}

func validateMigrationAdmissionSourceSurface(baseline BaselineSetGraph, bundle ReplacementMigrationBundle) error {
	baselineNodes := make(map[string]BaselineNode, len(baseline.Nodes))
	for _, node := range baseline.Nodes {
		baselineNodes[node.CandidateID] = node
	}
	sourceFeatures := make(map[string]bool)
	for _, source := range bundle.SourceSet {
		baselineNode, ok := baselineNodes[source.CandidateID]
		if !ok {
			return fmt.Errorf("replacement migration source candidate %q is not a member of the exact baseline set graph", source.CandidateID)
		}
		if source.CandidateIdentitySHA256 != baselineNode.CandidateIdentitySHA256 {
			return fmt.Errorf("replacement migration source candidate %q identity drifted from the exact baseline set graph", source.CandidateID)
		}
		for _, featureID := range baselineNode.FeatureKeys {
			sourceFeatures[featureID] = true
		}
	}
	if !equalStrings(bundle.SourceFeatureIDs, sortedMapKeys(sourceFeatures)) {
		return fmt.Errorf("replacement migration source feature coverage drifted from the exact baseline source set")
	}
	return nil
}

func replacementMigrationAdmissionIdentity(admission ReplacementMigrationAdmission) string {
	admission.AdmissionSHA256 = ""
	raw, _ := json.Marshal(admission)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
