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

const (
	FeatureOntologySchemaVersion     = "modops.event142-feature-ontology.v1"
	FoundationReferenceSchemaVersion = "modops.event142-foundation-reference.v1"
	FoundationOntologyVersion        = "foundation-v1"
)

const (
	FeatureClassRequired        = "required"
	FeatureClassOptional        = "optional"
	FeatureClassInfrastructure  = "infrastructure"
	FeatureClassCompatibility   = "compatibility"
	FeatureClassLocalization    = "localization"
	FeatureClassGeneratedOutput = "generated_output"
	FeatureClassSavePersistent  = "save_persistent"
)

type FeatureOntology struct {
	SchemaVersion                 string            `json:"schema_version"`
	OntologyVersion               string            `json:"ontology_version"`
	DomainKeys                    []string          `json:"domain_keys"`
	Features                      []OntologyFeature `json:"features"`
	Aliases                       []FeatureAlias    `json:"aliases,omitempty"`
	OntologySHA256                string            `json:"ontology_sha256"`
	ProposalOnly                  bool              `json:"proposal_only"`
	FilesystemWriteAuthorized     bool              `json:"filesystem_write_authorized"`
	NetworkCallsAuthorized        bool              `json:"network_calls_authorized"`
	FormalProfileWriteAuthorized bool              `json:"formal_profile_write_authorized"`
	ModActivationAuthorized      bool              `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized      bool              `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized     bool              `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegration bool              `json:"runtime_supervisor_integration_authorized"`
}

type OntologyFeature struct {
	FeatureID             string   `json:"feature_id"`
	DomainKey             string   `json:"domain_key"`
	Class                 string   `json:"class"`
	ReviewEvidenceSHA256  string   `json:"review_evidence_sha256"`
	ProviderCandidateIDs  []string `json:"provider_candidate_ids"`
	Deprecated            bool     `json:"deprecated"`
	SupersededByFeatureIDs []string `json:"superseded_by_feature_ids,omitempty"`
}

type FeatureAlias struct {
	AliasID              string `json:"alias_id"`
	CanonicalFeatureID   string `json:"canonical_feature_id"`
	Relationship         string `json:"relationship"`
	ReviewEvidenceSHA256 string `json:"review_evidence_sha256"`
}

type FoundationReference struct {
	SchemaVersion                 string   `json:"schema_version"`
	OntologyVersion               string   `json:"ontology_version"`
	OntologySHA256                string   `json:"ontology_sha256"`
	Event141FeatureProfileSHA256  string   `json:"event141_feature_profile_sha256"`
	RequiredDomainKeys            []string `json:"required_domain_keys"`
	RequiredFeatureIDs            []string `json:"required_feature_ids"`
	OptionalFeatureIDs            []string `json:"optional_feature_ids,omitempty"`
	ProviderCandidateIDs          []string `json:"provider_candidate_ids"`
	FoundationSHA256              string   `json:"foundation_sha256"`
	ProposalOnly                  bool     `json:"proposal_only"`
	FilesystemWriteAuthorized     bool     `json:"filesystem_write_authorized"`
	NetworkCallsAuthorized        bool     `json:"network_calls_authorized"`
	FormalProfileWriteAuthorized bool     `json:"formal_profile_write_authorized"`
	ModActivationAuthorized      bool     `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized      bool     `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized     bool     `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegration bool     `json:"runtime_supervisor_integration_authorized"`
}

func validateFeatureOntology(ontology FeatureOntology, candidates map[string]modlistplanner.Candidate, adaptive map[string]modlistplanner.AdaptiveEvidence) error {
	if ontology.SchemaVersion != FeatureOntologySchemaVersion {
		return fmt.Errorf("unexpected feature ontology schema %q", ontology.SchemaVersion)
	}
	if ontology.OntologyVersion != FoundationOntologyVersion {
		return fmt.Errorf("unknown feature ontology version %q", ontology.OntologyVersion)
	}
	canonicalDomains := modlistplanner.InitialFrameworkRequiredDomainKeys()
	if !equalStrings(ontology.DomainKeys, canonicalDomains) {
		return fmt.Errorf("feature ontology must preserve the exact Event141 mandatory-domain set")
	}
	if !ontology.ProposalOnly || ontology.FilesystemWriteAuthorized || ontology.NetworkCallsAuthorized || ontology.FormalProfileWriteAuthorized || ontology.ModActivationAuthorized || ontology.LOOTExecutionAuthorized || ontology.LoadOrderApplyAuthorized || ontology.RuntimeSupervisorIntegration {
		return fmt.Errorf("feature ontology opens a production safety boundary")
	}
	if len(ontology.Features) == 0 || len(ontology.Features) > maxRequiredFeatureGoals {
		return fmt.Errorf("feature ontology feature count must be 1..%d", maxRequiredFeatureGoals)
	}

	domainSet := make(map[string]bool, len(canonicalDomains))
	for _, domain := range canonicalDomains {
		domainSet[domain] = true
	}
	features := make(map[string]OntologyFeature, len(ontology.Features))
	previousFeature := ""
	requiredCount := 0
	for index, feature := range ontology.Features {
		if !validFeatureKey(feature.FeatureID) || (index > 0 && feature.FeatureID <= previousFeature) {
			return fmt.Errorf("ontology features must be strictly sorted and unique by feature_id")
		}
		previousFeature = feature.FeatureID
		if !domainSet[feature.DomainKey] {
			return fmt.Errorf("feature %q references non-canonical domain %q", feature.FeatureID, feature.DomainKey)
		}
		switch feature.Class {
		case FeatureClassRequired:
			requiredCount++
		case FeatureClassOptional, FeatureClassInfrastructure, FeatureClassCompatibility, FeatureClassLocalization, FeatureClassGeneratedOutput, FeatureClassSavePersistent:
		default:
			return fmt.Errorf("feature %q has unsupported class %q", feature.FeatureID, feature.Class)
		}
		if !validUpperSHA256(feature.ReviewEvidenceSHA256) {
			return fmt.Errorf("feature %q has invalid review evidence identity", feature.FeatureID)
		}
		if len(feature.ProviderCandidateIDs) == 0 || len(feature.ProviderCandidateIDs) > maxCatalogCandidates {
			return fmt.Errorf("feature %q must have bounded reviewed providers", feature.FeatureID)
		}
		previousProvider := ""
		for providerIndex, providerID := range feature.ProviderCandidateIDs {
			if !validEvent141CandidateID(providerID) || (providerIndex > 0 && providerID <= previousProvider) {
				return fmt.Errorf("feature %q provider_candidate_ids must be strictly sorted canonical Event141 ids", feature.FeatureID)
			}
			previousProvider = providerID
			if _, ok := candidates[providerID]; !ok {
				return fmt.Errorf("feature %q references unknown provider %q", feature.FeatureID, providerID)
			}
		}
		if feature.Deprecated && len(feature.SupersededByFeatureIDs) == 0 {
			return fmt.Errorf("deprecated feature %q lacks an explicit migration target", feature.FeatureID)
		}
		if !feature.Deprecated && len(feature.SupersededByFeatureIDs) != 0 {
			return fmt.Errorf("non-deprecated feature %q may not declare superseded_by_feature_ids", feature.FeatureID)
		}
		previousTarget := ""
		for targetIndex, targetID := range feature.SupersededByFeatureIDs {
			if !validFeatureKey(targetID) || targetID == feature.FeatureID || (targetIndex > 0 && targetID <= previousTarget) {
				return fmt.Errorf("feature %q has invalid or unsorted migration target %q", feature.FeatureID, targetID)
			}
			previousTarget = targetID
		}
		features[feature.FeatureID] = feature
	}
	if requiredCount == 0 {
		return fmt.Errorf("feature ontology must define at least one required feature")
	}
	for _, feature := range ontology.Features {
		for _, targetID := range feature.SupersededByFeatureIDs {
			target, ok := features[targetID]
			if !ok {
				return fmt.Errorf("deprecated feature %q references unknown migration target %q", feature.FeatureID, targetID)
			}
			if target.Deprecated {
				return fmt.Errorf("deprecated feature %q migration target %q is also deprecated", feature.FeatureID, targetID)
			}
		}
	}

	aliasIDs := make(map[string]bool, len(ontology.Aliases))
	previousAlias := ""
	for index, alias := range ontology.Aliases {
		if !validFeatureKey(alias.AliasID) || (index > 0 && alias.AliasID <= previousAlias) {
			return fmt.Errorf("feature aliases must be strictly sorted and unique by alias_id")
		}
		previousAlias = alias.AliasID
		if _, collides := features[alias.AliasID]; collides {
			return fmt.Errorf("feature alias %q collides with a canonical feature id", alias.AliasID)
		}
		if aliasIDs[alias.AliasID] {
			return fmt.Errorf("ambiguous feature alias %q", alias.AliasID)
		}
		aliasIDs[alias.AliasID] = true
		target, ok := features[alias.CanonicalFeatureID]
		if !ok || target.Deprecated {
			return fmt.Errorf("feature alias %q must resolve to one non-deprecated canonical feature", alias.AliasID)
		}
		switch alias.Relationship {
		case "equivalent", "supersedes", "partial_overlap":
		default:
			return fmt.Errorf("feature alias %q has unsupported relationship %q", alias.AliasID, alias.Relationship)
		}
		if !validUpperSHA256(alias.ReviewEvidenceSHA256) {
			return fmt.Errorf("feature alias %q has invalid review evidence identity", alias.AliasID)
		}
	}

	for candidateID, item := range adaptive {
		for _, featureID := range item.FeatureKeys {
			feature, ok := features[featureID]
			if !ok || feature.Deprecated {
				return fmt.Errorf("candidate %q references unknown or deprecated ontology feature %q", candidateID, featureID)
			}
			if !containsSorted(feature.ProviderCandidateIDs, candidateID) {
				return fmt.Errorf("candidate %q is not a reviewed provider for ontology feature %q", candidateID, featureID)
			}
		}
		for _, domain := range item.DomainKeys {
			if !domainSet[domain] {
				return fmt.Errorf("candidate %q references non-canonical domain %q", candidateID, domain)
			}
		}
	}
	for _, feature := range ontology.Features {
		for _, providerID := range feature.ProviderCandidateIDs {
			if !containsSorted(adaptive[providerID].FeatureKeys, feature.FeatureID) {
				return fmt.Errorf("ontology provider %q does not carry feature evidence for %q", providerID, feature.FeatureID)
			}
		}
	}

	if !validUpperSHA256(ontology.OntologySHA256) || ontology.OntologySHA256 != featureOntologyIdentity(ontology) {
		return fmt.Errorf("feature ontology identity drift")
	}
	return nil
}

func validateFoundationReference(reference FoundationReference, ontology FeatureOntology, baseline BaselineSetGraph, candidates map[string]modlistplanner.Candidate, adaptive map[string]modlistplanner.AdaptiveEvidence) error {
	if reference.SchemaVersion != FoundationReferenceSchemaVersion {
		return fmt.Errorf("unexpected foundation reference schema %q", reference.SchemaVersion)
	}
	if reference.OntologyVersion != ontology.OntologyVersion || reference.OntologySHA256 != ontology.OntologySHA256 {
		return fmt.Errorf("foundation reference is not bound to the exact ontology")
	}
	if !reference.ProposalOnly || reference.FilesystemWriteAuthorized || reference.NetworkCallsAuthorized || reference.FormalProfileWriteAuthorized || reference.ModActivationAuthorized || reference.LOOTExecutionAuthorized || reference.LoadOrderApplyAuthorized || reference.RuntimeSupervisorIntegration {
		return fmt.Errorf("foundation reference opens a production safety boundary")
	}
	canonicalDomains := modlistplanner.InitialFrameworkRequiredDomainKeys()
	if !equalStrings(reference.RequiredDomainKeys, canonicalDomains) || !equalStrings(baseline.RequiredDomainKeys, canonicalDomains) {
		return fmt.Errorf("foundation reference and baseline must preserve the exact Event141 mandatory-domain set")
	}
	if baseline.FeatureOntologySHA256 != ontology.OntologySHA256 || baseline.FoundationReferenceSHA256 != reference.FoundationSHA256 {
		return fmt.Errorf("baseline is not bound to the exact ontology/foundation identities")
	}

	features := ontologyFeatureMap(ontology)
	expectedRequired := make([]string, 0)
	for _, feature := range ontology.Features {
		if feature.Class == FeatureClassRequired && !feature.Deprecated {
			expectedRequired = append(expectedRequired, feature.FeatureID)
		}
	}
	if !equalStrings(reference.RequiredFeatureIDs, expectedRequired) {
		return fmt.Errorf("foundation required feature set does not match the authoritative ontology")
	}
	if !equalStrings(baseline.RequiredFeatureKeys, reference.RequiredFeatureIDs) {
		return fmt.Errorf("baseline required feature set does not match the authoritative Foundation V1 reference")
	}
	profileSHA, err := modlistplanner.InitialFrameworkFeatureProfileSHA256(reference.RequiredFeatureIDs)
	if err != nil {
		return fmt.Errorf("foundation Event141 feature profile: %w", err)
	}
	if reference.Event141FeatureProfileSHA256 != profileSHA || baseline.BaselineFeatureProfileSHA256 != profileSHA {
		return fmt.Errorf("foundation Event141 feature-profile identity drift")
	}

	accepted := make(map[string]bool, len(reference.RequiredFeatureIDs)+len(reference.OptionalFeatureIDs))
	for _, featureID := range reference.RequiredFeatureIDs {
		accepted[featureID] = true
	}
	previousOptional := ""
	for index, featureID := range reference.OptionalFeatureIDs {
		feature, ok := features[featureID]
		if !ok || feature.Deprecated || feature.Class == FeatureClassRequired {
			return fmt.Errorf("foundation optional feature %q is not an admissible non-required ontology feature", featureID)
		}
		if index > 0 && featureID <= previousOptional {
			return fmt.Errorf("foundation optional_feature_ids must be strictly sorted and unique")
		}
		previousOptional = featureID
		if accepted[featureID] {
			return fmt.Errorf("foundation feature %q appears in more than one coverage class", featureID)
		}
		accepted[featureID] = true
	}

	baselineProviders := make([]string, 0, len(baseline.Nodes))
	coveredFeatures := make(map[string]bool)
	for _, node := range baseline.Nodes {
		baselineProviders = append(baselineProviders, node.CandidateID)
		item := adaptive[node.CandidateID]
		for _, featureID := range item.FeatureKeys {
			coveredFeatures[featureID] = true
		}
	}
	if !equalStrings(reference.ProviderCandidateIDs, baselineProviders) {
		return fmt.Errorf("foundation provider set must equal the exact frozen baseline candidate set")
	}
	for _, providerID := range reference.ProviderCandidateIDs {
		if _, ok := candidates[providerID]; !ok {
			return fmt.Errorf("foundation references unknown provider %q", providerID)
		}
	}
	for featureID := range accepted {
		if !coveredFeatures[featureID] {
			return fmt.Errorf("foundation accepted feature %q is not covered by the frozen baseline", featureID)
		}
	}
	for featureID := range coveredFeatures {
		if !accepted[featureID] {
			return fmt.Errorf("frozen baseline carries unbound feature %q outside the Foundation V1 reference", featureID)
		}
	}

	if !validUpperSHA256(reference.FoundationSHA256) || reference.FoundationSHA256 != foundationReferenceIdentity(reference) {
		return fmt.Errorf("foundation reference identity drift")
	}
	return nil
}

func validateExpansionOntologyGoals(ontology FeatureOntology, request ExpansionRequest) error {
	features := ontologyFeatureMap(ontology)
	for _, featureID := range request.RequiredFeatureKeys {
		feature, ok := features[featureID]
		if !ok || feature.Deprecated {
			return fmt.Errorf("expansion request references unknown or deprecated ontology feature %q", featureID)
		}
	}
	if !equalStrings(request.RequiredDomainKeys, modlistplanner.InitialFrameworkRequiredDomainKeys()) {
		return fmt.Errorf("expansion request must preserve the exact canonical Event141 domain set")
	}
	return nil
}

func featureOntologyIdentity(ontology FeatureOntology) string {
	ontology.OntologySHA256 = ""
	raw, _ := json.Marshal(ontology)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func foundationReferenceIdentity(reference FoundationReference) string {
	reference.FoundationSHA256 = ""
	raw, _ := json.Marshal(reference)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func ontologyFeatureMap(ontology FeatureOntology) map[string]OntologyFeature {
	result := make(map[string]OntologyFeature, len(ontology.Features))
	for _, feature := range ontology.Features {
		result[feature.FeatureID] = feature
	}
	return result
}

func canonicalSortedStrings(values []string) bool {
	return sort.StringsAreSorted(values)
}
