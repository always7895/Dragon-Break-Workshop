package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
)

const (
	ReplacementMigrationBundleSchemaVersion = "modops.event142-replacement-migration-bundle.v1"

	maxMigrationSourceNodes         = ValidatedSinglePlanEnvelope
	maxMigrationDestinationNodes    = ValidatedSinglePlanEnvelope
	maxMigrationRelations           = 25000
	maxMigrationFeatureDispositions = 4096
)

var requiredMigrationInvalidationClasses = []string{
	"asset_winners_archive_loose",
	"cleanup_rollback_retention",
	"config_mcm",
	"dependency_master_closure",
	"generated_outputs",
	"native_dll_abi",
	"patches",
	"plugin_record_formid_load_order",
	"runtime_canary_durable_pass",
	"save_cosave_state",
	"script_state",
	"translations",
}

type ReplacementMigrationBundle struct {
	SchemaVersion                  string                        `json:"schema_version"`
	BaselineSetGraphSHA256         string                        `json:"baseline_set_graph_sha256"`
	FeatureOntologySHA256          string                        `json:"feature_ontology_sha256"`
	SourceSet                      []MigrationNode               `json:"source_set"`
	DestinationSet                 []MigrationNode               `json:"destination_set"`
	SourceDispositions             []MigrationSourceDisposition  `json:"source_dispositions"`
	Relations                      []MigrationRelation           `json:"relations"`
	SourceFeatureIDs               []string                      `json:"source_feature_ids"`
	DestinationFeatureIDs          []string                      `json:"destination_feature_ids"`
	FeatureDispositions            []MigrationFeatureDisposition `json:"feature_dispositions"`
	InvalidationClasses            []MigrationInvalidationClass  `json:"invalidation_classes"`
	BundleSHA256                   string                        `json:"bundle_sha256"`
	ProposalOnly                   bool                          `json:"proposal_only"`
	AutomaticReplacementAuthorized bool                          `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized    bool                          `json:"automatic_deletion_authorized"`
	InstallationAuthorized         bool                          `json:"installation_authorized"`
	FormalProfileWriteAuthorized   bool                          `json:"formal_profile_write_authorized"`
	ModActivationAuthorized        bool                          `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized        bool                          `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized       bool                          `json:"load_order_apply_authorized"`
	PatchGenerationAuthorized      bool                          `json:"patch_generation_authorized"`
	FilesystemWriteAuthorized      bool                          `json:"filesystem_write_authorized"`
	NetworkCallsAuthorized         bool                          `json:"network_calls_authorized"`
	RuntimeSupervisorIntegration   bool                          `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation       bool                          `json:"cloud_automatic_invocation"`
}

type MigrationNode struct {
	CandidateID             string `json:"candidate_id"`
	CandidateIdentitySHA256 string `json:"candidate_identity_sha256"`
	ProviderIdentitySHA256  string `json:"provider_identity_sha256"`
	ModIdentitySHA256       string `json:"mod_identity_sha256"`
	FileIdentitySHA256      string `json:"file_identity_sha256"`
	ArchiveContentSHA256    string `json:"archive_content_sha256"`
	RuntimeIdentitySHA256   string `json:"runtime_identity_sha256"`
	SKSEABIIdentitySHA256   string `json:"skse_abi_identity_sha256"`
	ToolIdentitySHA256      string `json:"tool_identity_sha256"`
	VersionIdentitySHA256   string `json:"version_identity_sha256"`
}

type MigrationSourceDisposition struct {
	CandidateID    string `json:"candidate_id"`
	Disposition    string `json:"disposition"`
	EvidenceSHA256 string `json:"evidence_sha256"`
}

type MigrationRelation struct {
	Relationship            string   `json:"relationship"`
	SourceCandidateIDs      []string `json:"source_candidate_ids"`
	DestinationCandidateIDs []string `json:"destination_candidate_ids"`
	EvidenceSHA256          string   `json:"evidence_sha256"`
}

type MigrationFeatureDisposition struct {
	SourceFeatureID       string   `json:"source_feature_id"`
	SourceFeatureClass    string   `json:"source_feature_class"`
	Disposition           string   `json:"disposition"`
	DestinationFeatureIDs []string `json:"destination_feature_ids,omitempty"`
	EvidenceSHA256        string   `json:"evidence_sha256"`
}

type MigrationInvalidationClass struct {
	Class          string `json:"class"`
	Disposition    string `json:"disposition"`
	EvidenceSHA256 string `json:"evidence_sha256"`
}

func CanonicalizeReplacementMigrationBundle(bundle ReplacementMigrationBundle) (ReplacementMigrationBundle, error) {
	bundle.SourceSet = append([]MigrationNode(nil), bundle.SourceSet...)
	bundle.DestinationSet = append([]MigrationNode(nil), bundle.DestinationSet...)
	bundle.SourceDispositions = append([]MigrationSourceDisposition(nil), bundle.SourceDispositions...)
	bundle.Relations = append([]MigrationRelation(nil), bundle.Relations...)
	bundle.SourceFeatureIDs = append([]string(nil), bundle.SourceFeatureIDs...)
	bundle.DestinationFeatureIDs = append([]string(nil), bundle.DestinationFeatureIDs...)
	bundle.FeatureDispositions = append([]MigrationFeatureDisposition(nil), bundle.FeatureDispositions...)
	bundle.InvalidationClasses = append([]MigrationInvalidationClass(nil), bundle.InvalidationClasses...)

	sort.Slice(bundle.SourceSet, func(i, j int) bool { return bundle.SourceSet[i].CandidateID < bundle.SourceSet[j].CandidateID })
	sort.Slice(bundle.DestinationSet, func(i, j int) bool {
		return bundle.DestinationSet[i].CandidateID < bundle.DestinationSet[j].CandidateID
	})
	sort.Slice(bundle.SourceDispositions, func(i, j int) bool {
		return bundle.SourceDispositions[i].CandidateID < bundle.SourceDispositions[j].CandidateID
	})
	for i := range bundle.Relations {
		bundle.Relations[i].SourceCandidateIDs = append([]string(nil), bundle.Relations[i].SourceCandidateIDs...)
		bundle.Relations[i].DestinationCandidateIDs = append([]string(nil), bundle.Relations[i].DestinationCandidateIDs...)
		sort.Strings(bundle.Relations[i].SourceCandidateIDs)
		sort.Strings(bundle.Relations[i].DestinationCandidateIDs)
	}
	sort.Slice(bundle.Relations, func(i, j int) bool {
		return migrationRelationKey(bundle.Relations[i]) < migrationRelationKey(bundle.Relations[j])
	})
	sort.Strings(bundle.SourceFeatureIDs)
	sort.Strings(bundle.DestinationFeatureIDs)
	for i := range bundle.FeatureDispositions {
		bundle.FeatureDispositions[i].DestinationFeatureIDs = append([]string(nil), bundle.FeatureDispositions[i].DestinationFeatureIDs...)
		sort.Strings(bundle.FeatureDispositions[i].DestinationFeatureIDs)
	}
	sort.Slice(bundle.FeatureDispositions, func(i, j int) bool {
		return bundle.FeatureDispositions[i].SourceFeatureID < bundle.FeatureDispositions[j].SourceFeatureID
	})
	sort.Slice(bundle.InvalidationClasses, func(i, j int) bool { return bundle.InvalidationClasses[i].Class < bundle.InvalidationClasses[j].Class })

	bundle.BundleSHA256 = replacementMigrationBundleIdentity(bundle)
	if err := ValidateReplacementMigrationBundle(bundle); err != nil {
		return ReplacementMigrationBundle{}, err
	}
	return bundle, nil
}

func ValidateReplacementMigrationBundle(bundle ReplacementMigrationBundle) error {
	if bundle.SchemaVersion != ReplacementMigrationBundleSchemaVersion {
		return fmt.Errorf("unexpected replacement migration bundle schema %q", bundle.SchemaVersion)
	}
	if !validUpperSHA256(bundle.BaselineSetGraphSHA256) || !validUpperSHA256(bundle.FeatureOntologySHA256) {
		return fmt.Errorf("replacement migration bundle must bind exact baseline and ontology identities")
	}
	if !bundle.ProposalOnly || bundle.AutomaticReplacementAuthorized || bundle.AutomaticDeletionAuthorized || bundle.InstallationAuthorized || bundle.FormalProfileWriteAuthorized || bundle.ModActivationAuthorized || bundle.LOOTExecutionAuthorized || bundle.LoadOrderApplyAuthorized || bundle.PatchGenerationAuthorized || bundle.FilesystemWriteAuthorized || bundle.NetworkCallsAuthorized || bundle.RuntimeSupervisorIntegration || bundle.CloudAutomaticInvocation {
		return fmt.Errorf("replacement migration bundle opens a production safety boundary")
	}
	if len(bundle.SourceSet) == 0 || len(bundle.SourceSet) > maxMigrationSourceNodes {
		return fmt.Errorf("replacement migration source node count must be 1..%d", maxMigrationSourceNodes)
	}
	if len(bundle.DestinationSet) == 0 || len(bundle.DestinationSet) > maxMigrationDestinationNodes {
		return fmt.Errorf("replacement migration destination node count must be 1..%d", maxMigrationDestinationNodes)
	}
	if len(bundle.Relations) == 0 || len(bundle.Relations) > maxMigrationRelations {
		return fmt.Errorf("replacement migration relation count must be 1..%d", maxMigrationRelations)
	}
	if len(bundle.SourceFeatureIDs) == 0 || len(bundle.SourceFeatureIDs) > maxMigrationFeatureDispositions {
		return fmt.Errorf("source feature count must be 1..%d", maxMigrationFeatureDispositions)
	}
	if len(bundle.DestinationFeatureIDs) == 0 || len(bundle.DestinationFeatureIDs) > maxMigrationFeatureDispositions {
		return fmt.Errorf("destination feature count must be 1..%d", maxMigrationFeatureDispositions)
	}

	sourceNodes, err := validateMigrationNodeSet(bundle.SourceSet, "source")
	if err != nil {
		return err
	}
	destinationNodes, err := validateMigrationNodeSet(bundle.DestinationSet, "destination")
	if err != nil {
		return err
	}

	if len(bundle.SourceDispositions) != len(bundle.SourceSet) {
		return fmt.Errorf("source disposition coverage mismatch: have %d dispositions for %d source nodes", len(bundle.SourceDispositions), len(bundle.SourceSet))
	}
	retainedLegacy := make(map[string]bool)
	previousSourceDisposition := ""
	for index, disposition := range bundle.SourceDispositions {
		if !validCandidateID(disposition.CandidateID) || (index > 0 && disposition.CandidateID <= previousSourceDisposition) {
			return fmt.Errorf("source dispositions must be strictly sorted and unique by candidate_id")
		}
		previousSourceDisposition = disposition.CandidateID
		if _, ok := sourceNodes[disposition.CandidateID]; !ok {
			return fmt.Errorf("source disposition references unknown source candidate %q", disposition.CandidateID)
		}
		if !validUpperSHA256(disposition.EvidenceSHA256) {
			return fmt.Errorf("source disposition %q has invalid evidence identity", disposition.CandidateID)
		}
		switch disposition.Disposition {
		case "replace":
		case "retain_required_legacy":
			destination, ok := destinationNodes[disposition.CandidateID]
			if !ok {
				return fmt.Errorf("required legacy source %q must be retained in the destination set", disposition.CandidateID)
			}
			if destination != sourceNodes[disposition.CandidateID] {
				return fmt.Errorf("required legacy source %q identity drifted in the destination set", disposition.CandidateID)
			}
			retainedLegacy[disposition.CandidateID] = true
		default:
			return fmt.Errorf("source disposition %q has unsupported disposition %q", disposition.CandidateID, disposition.Disposition)
		}
	}

	replacedSourceCoverage := make(map[string]int)
	replacementDestinationCoverage := make(map[string]int)
	previousRelation := ""
	for index, relation := range bundle.Relations {
		key := migrationRelationKey(relation)
		if index > 0 && key <= previousRelation {
			return fmt.Errorf("migration relations must be strictly sorted and unique")
		}
		previousRelation = key
		if !supportedMigrationRelationship(relation.Relationship) {
			return fmt.Errorf("unsupported migration relationship %q", relation.Relationship)
		}
		if !validUpperSHA256(relation.EvidenceSHA256) {
			return fmt.Errorf("migration relation %q has invalid evidence identity", key)
		}
		if err := validateMigrationRelationRefs(relation, sourceNodes, destinationNodes); err != nil {
			return err
		}
		if relation.Relationship != "replaces" {
			continue
		}
		for _, sourceID := range relation.SourceCandidateIDs {
			if retainedLegacy[sourceID] {
				return fmt.Errorf("required legacy source %q may not also be replaced", sourceID)
			}
			replacedSourceCoverage[sourceID]++
			if replacedSourceCoverage[sourceID] > 1 {
				return fmt.Errorf("source candidate %q is ambiguously covered by more than one replaces relation", sourceID)
			}
		}
		for _, destinationID := range relation.DestinationCandidateIDs {
			if retainedLegacy[destinationID] {
				return fmt.Errorf("required legacy destination %q may not also be a replacement target", destinationID)
			}
			replacementDestinationCoverage[destinationID]++
			if replacementDestinationCoverage[destinationID] > 1 {
				return fmt.Errorf("destination candidate %q is ambiguously covered by more than one replaces relation", destinationID)
			}
		}
	}
	for _, disposition := range bundle.SourceDispositions {
		switch disposition.Disposition {
		case "replace":
			if replacedSourceCoverage[disposition.CandidateID] != 1 {
				return fmt.Errorf("source candidate %q lacks exact replaces coverage", disposition.CandidateID)
			}
		case "retain_required_legacy":
			if replacedSourceCoverage[disposition.CandidateID] != 0 {
				return fmt.Errorf("required legacy source %q unexpectedly has replaces coverage", disposition.CandidateID)
			}
		}
	}
	for candidateID := range destinationNodes {
		if retainedLegacy[candidateID] {
			continue
		}
		if replacementDestinationCoverage[candidateID] != 1 {
			return fmt.Errorf("destination candidate %q lacks exact replaces coverage", candidateID)
		}
	}
	if err := validateReplacementRelationAcyclic(bundle.Relations); err != nil {
		return err
	}

	if err := validateCanonicalFeatureSet(bundle.SourceFeatureIDs, "source_feature_ids"); err != nil {
		return err
	}
	if err := validateCanonicalFeatureSet(bundle.DestinationFeatureIDs, "destination_feature_ids"); err != nil {
		return err
	}
	if len(bundle.FeatureDispositions) != len(bundle.SourceFeatureIDs) {
		return fmt.Errorf("feature disposition coverage mismatch: have %d dispositions for %d source features", len(bundle.FeatureDispositions), len(bundle.SourceFeatureIDs))
	}
	destinationFeatures := make(map[string]bool, len(bundle.DestinationFeatureIDs))
	for _, featureID := range bundle.DestinationFeatureIDs {
		destinationFeatures[featureID] = true
	}
	previousFeature := ""
	for index, disposition := range bundle.FeatureDispositions {
		if !validFeatureKey(disposition.SourceFeatureID) || (index > 0 && disposition.SourceFeatureID <= previousFeature) {
			return fmt.Errorf("feature dispositions must be strictly sorted and unique by source_feature_id")
		}
		previousFeature = disposition.SourceFeatureID
		if bundle.SourceFeatureIDs[index] != disposition.SourceFeatureID {
			return fmt.Errorf("feature disposition does not exactly cover source feature %q", bundle.SourceFeatureIDs[index])
		}
		if !validUpperSHA256(disposition.EvidenceSHA256) {
			return fmt.Errorf("feature disposition %q has invalid evidence identity", disposition.SourceFeatureID)
		}
		if !supportedMigrationFeatureClass(disposition.SourceFeatureClass) {
			return fmt.Errorf("feature disposition %q has unsupported source feature class %q", disposition.SourceFeatureID, disposition.SourceFeatureClass)
		}
		if err := validateCanonicalFeatureSet(disposition.DestinationFeatureIDs, "feature disposition targets"); err != nil && len(disposition.DestinationFeatureIDs) != 0 {
			return err
		}
		for _, target := range disposition.DestinationFeatureIDs {
			if !destinationFeatures[target] {
				return fmt.Errorf("feature disposition %q references unknown destination feature %q", disposition.SourceFeatureID, target)
			}
		}
		switch disposition.Disposition {
		case "retained":
			if len(disposition.DestinationFeatureIDs) != 1 || disposition.DestinationFeatureIDs[0] != disposition.SourceFeatureID {
				return fmt.Errorf("retained feature %q must map exactly to itself", disposition.SourceFeatureID)
			}
		case "migrated":
			if len(disposition.DestinationFeatureIDs) == 0 {
				return fmt.Errorf("migrated feature %q requires at least one destination feature", disposition.SourceFeatureID)
			}
		case "removed_reviewed":
			if len(disposition.DestinationFeatureIDs) != 0 {
				return fmt.Errorf("reviewed removed feature %q may not declare destination features", disposition.SourceFeatureID)
			}
		default:
			return fmt.Errorf("feature disposition %q has unsupported disposition %q", disposition.SourceFeatureID, disposition.Disposition)
		}
	}

	if len(bundle.InvalidationClasses) != len(requiredMigrationInvalidationClasses) {
		return fmt.Errorf("invalidation class coverage mismatch: have %d classes for %d required classes", len(bundle.InvalidationClasses), len(requiredMigrationInvalidationClasses))
	}
	for index, item := range bundle.InvalidationClasses {
		if item.Class != requiredMigrationInvalidationClasses[index] {
			return fmt.Errorf("invalidation classes must exactly cover the canonical class set")
		}
		if !supportedInvalidationDisposition(item.Disposition) {
			return fmt.Errorf("invalidation class %q has unsupported disposition %q", item.Class, item.Disposition)
		}
		if !validUpperSHA256(item.EvidenceSHA256) {
			return fmt.Errorf("invalidation class %q has invalid evidence identity", item.Class)
		}
	}

	if !validUpperSHA256(bundle.BundleSHA256) || bundle.BundleSHA256 != replacementMigrationBundleIdentity(bundle) {
		return fmt.Errorf("replacement migration bundle identity drift")
	}
	return nil
}

func ValidateReplacementMigrationBundleAgainstOntology(bundle ReplacementMigrationBundle, ontology FeatureOntology) error {
	if err := ValidateReplacementMigrationBundle(bundle); err != nil {
		return err
	}
	if ontology.SchemaVersion != FeatureOntologySchemaVersion || ontology.OntologyVersion != FoundationOntologyVersion {
		return fmt.Errorf("replacement migration bundle requires the validated Foundation V1 ontology surface")
	}
	if !ontology.ProposalOnly || ontology.FilesystemWriteAuthorized || ontology.NetworkCallsAuthorized || ontology.FormalProfileWriteAuthorized || ontology.ModActivationAuthorized || ontology.LOOTExecutionAuthorized || ontology.LoadOrderApplyAuthorized || ontology.RuntimeSupervisorIntegration {
		return fmt.Errorf("replacement migration ontology opens a production safety boundary")
	}
	if bundle.FeatureOntologySHA256 != ontology.OntologySHA256 || !validUpperSHA256(ontology.OntologySHA256) || ontology.OntologySHA256 != featureOntologyIdentity(ontology) {
		return fmt.Errorf("replacement migration bundle is not bound to the exact feature ontology")
	}
	features := make(map[string]OntologyFeature, len(ontology.Features))
	for _, feature := range ontology.Features {
		if feature.Deprecated {
			continue
		}
		features[feature.FeatureID] = feature
	}
	for _, featureID := range bundle.SourceFeatureIDs {
		if _, ok := features[featureID]; !ok {
			return fmt.Errorf("source feature %q is absent or deprecated in the bound ontology", featureID)
		}
	}
	for _, featureID := range bundle.DestinationFeatureIDs {
		if _, ok := features[featureID]; !ok {
			return fmt.Errorf("destination feature %q is absent or deprecated in the bound ontology", featureID)
		}
	}
	for _, disposition := range bundle.FeatureDispositions {
		feature := features[disposition.SourceFeatureID]
		if feature.Class != disposition.SourceFeatureClass {
			return fmt.Errorf("feature disposition %q class drifted from the bound ontology", disposition.SourceFeatureID)
		}
		if disposition.Disposition == "removed_reviewed" && feature.Class != FeatureClassOptional {
			return fmt.Errorf("non-optional feature %q may not be removed by a migration bundle", disposition.SourceFeatureID)
		}
	}
	return nil
}

func validateMigrationNodeSet(nodes []MigrationNode, label string) (map[string]MigrationNode, error) {
	byID := make(map[string]MigrationNode, len(nodes))
	previous := ""
	for index, node := range nodes {
		if !validCandidateID(node.CandidateID) || (index > 0 && node.CandidateID <= previous) {
			return nil, fmt.Errorf("%s migration nodes must be strictly sorted and unique by candidate_id", label)
		}
		previous = node.CandidateID
		for _, identity := range []string{
			node.CandidateIdentitySHA256,
			node.ProviderIdentitySHA256,
			node.ModIdentitySHA256,
			node.FileIdentitySHA256,
			node.ArchiveContentSHA256,
			node.RuntimeIdentitySHA256,
			node.SKSEABIIdentitySHA256,
			node.ToolIdentitySHA256,
			node.VersionIdentitySHA256,
		} {
			if !validUpperSHA256(identity) {
				return nil, fmt.Errorf("%s migration node %q has an invalid exact identity", label, node.CandidateID)
			}
		}
		byID[node.CandidateID] = node
	}
	return byID, nil
}

func validateMigrationRelationRefs(relation MigrationRelation, sources, destinations map[string]MigrationNode) error {
	if len(relation.SourceCandidateIDs) == 0 || len(relation.DestinationCandidateIDs) == 0 {
		return fmt.Errorf("migration relation %q must have non-empty source and destination sets", relation.Relationship)
	}
	if err := validateCanonicalCandidateRefs(relation.SourceCandidateIDs, sources, "source"); err != nil {
		return err
	}
	if err := validateCanonicalCandidateRefs(relation.DestinationCandidateIDs, destinations, "destination"); err != nil {
		return err
	}
	if relation.Relationship == "replaces" {
		for _, sourceID := range relation.SourceCandidateIDs {
			for _, destinationID := range relation.DestinationCandidateIDs {
				if sourceID == destinationID {
					return fmt.Errorf("replaces relation may not self-replace candidate %q", sourceID)
				}
			}
		}
	}
	return nil
}

func validateCanonicalCandidateRefs(values []string, known map[string]MigrationNode, label string) error {
	previous := ""
	for index, candidateID := range values {
		if !validCandidateID(candidateID) || (index > 0 && candidateID <= previous) {
			return fmt.Errorf("migration relation %s candidate ids must be strictly sorted and unique", label)
		}
		previous = candidateID
		if _, ok := known[candidateID]; !ok {
			return fmt.Errorf("migration relation references unknown %s candidate %q", label, candidateID)
		}
	}
	return nil
}

func validateCanonicalFeatureSet(values []string, label string) error {
	previous := ""
	for index, featureID := range values {
		if !validFeatureKey(featureID) || (index > 0 && featureID <= previous) {
			return fmt.Errorf("%s must be strictly sorted and unique canonical feature ids", label)
		}
		previous = featureID
	}
	return nil
}

func supportedMigrationRelationship(value string) bool {
	switch value {
	case "replaces", "requires_base", "companion", "patch", "compatibility", "translation", "generated_output", "config_mcm_migration", "save_migration", "load_order_constraint":
		return true
	default:
		return false
	}
}

func supportedMigrationFeatureClass(value string) bool {
	switch value {
	case FeatureClassRequired, FeatureClassOptional, FeatureClassInfrastructure, FeatureClassCompatibility, FeatureClassLocalization, FeatureClassGeneratedOutput, FeatureClassSavePersistent:
		return true
	default:
		return false
	}
}

func supportedInvalidationDisposition(value string) bool {
	switch value {
	case "retain_exact", "invalidate", "migration_required", "regenerate_required", "review_required", "not_applicable", "retain_for_rollback":
		return true
	default:
		return false
	}
}

func validateReplacementRelationAcyclic(relations []MigrationRelation) error {
	adjacency := make(map[string][]string)
	nodes := make(map[string]bool)
	for _, relation := range relations {
		if relation.Relationship != "replaces" {
			continue
		}
		for _, sourceID := range relation.SourceCandidateIDs {
			nodes[sourceID] = true
			for _, destinationID := range relation.DestinationCandidateIDs {
				nodes[destinationID] = true
				adjacency[sourceID] = append(adjacency[sourceID], destinationID)
			}
		}
	}
	for sourceID := range adjacency {
		sort.Strings(adjacency[sourceID])
	}
	state := make(map[string]uint8, len(nodes))
	var visit func(string) error
	visit = func(node string) error {
		switch state[node] {
		case 1:
			return fmt.Errorf("replacement migration graph contains a replaces cycle at %q", node)
		case 2:
			return nil
		}
		state[node] = 1
		for _, next := range adjacency[node] {
			if err := visit(next); err != nil {
				return err
			}
		}
		state[node] = 2
		return nil
	}
	keys := make([]string, 0, len(nodes))
	for node := range nodes {
		keys = append(keys, node)
	}
	sort.Strings(keys)
	for _, node := range keys {
		if err := visit(node); err != nil {
			return err
		}
	}
	return nil
}

func migrationRelationKey(relation MigrationRelation) string {
	return relation.Relationship + "\x00" + strings.Join(relation.SourceCandidateIDs, "\x1f") + "\x00" + strings.Join(relation.DestinationCandidateIDs, "\x1f")
}

func replacementMigrationBundleIdentity(bundle ReplacementMigrationBundle) string {
	bundle.BundleSHA256 = ""
	raw, _ := json.Marshal(bundle)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
