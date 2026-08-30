package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"slices"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/modlistplanner"
)

const (
	OntologyReplacementReviewTrustPolicySchemaVersion  = "modops.post-event181-ontology-replacement-review-trust-policy.v1"
	OntologyReplacementReviewTrustBindingSchemaVersion = "modops.post-event181-ontology-replacement-review-trust-binding.v1"
	FeatureDefinitionReviewSubject                     = "FEATURE_DEFINITION_REVIEW"
	FeatureAliasReviewSubject                          = "FEATURE_ALIAS_REVIEW"
	ReplacementEdgeReviewSubject                       = "REPLACEMENT_EDGE_REVIEW"
)

type OntologyReplacementReviewTrustPolicy struct {
	SchemaVersion         string   `json:"schema_version"`
	TrustRootSHA256       string   `json:"trust_root_sha256"`
	TrustedProducerSHA256 []string `json:"trusted_producer_sha256"`
	TrustedReviewerSHA256 []string `json:"trusted_reviewer_sha256"`
	PolicySHA256          string   `json:"policy_sha256"`
}

type OntologyReplacementReviewAttestation struct {
	SubjectType       string `json:"subject_type"`
	SubjectID         string `json:"subject_id"`
	EvidenceSHA256    string `json:"evidence_sha256"`
	PolicySHA256      string `json:"policy_sha256"`
	ProducerSHA256    string `json:"producer_sha256"`
	ReviewerSHA256    string `json:"reviewer_sha256"`
	ReviewedUnix      int64  `json:"reviewed_unix"`
	ExpiresUnix       int64  `json:"expires_unix"`
	IndependentReview bool   `json:"independent_review"`
	AttestationSHA256 string `json:"attestation_sha256"`
}

type OntologyReplacementReviewTrustBinding struct {
	SchemaVersion                 string                                 `json:"schema_version"`
	FeatureOntologySHA256         string                                 `json:"feature_ontology_sha256"`
	BaselineSetGraphSHA256        string                                 `json:"baseline_set_graph_sha256"`
	ReplacementSetGraphSHA256     string                                 `json:"replacement_set_graph_sha256"`
	EvaluationUnix                int64                                  `json:"evaluation_unix"`
	Policy                        OntologyReplacementReviewTrustPolicy   `json:"policy"`
	Attestations                  []OntologyReplacementReviewAttestation `json:"attestations"`
	DevelopmentOnly               bool                                   `json:"development_only"`
	ProposalOnly                  bool                                   `json:"proposal_only"`
	ReadOnly                      bool                                   `json:"read_only"`
	RuntimeActionAuthorized       bool                                   `json:"runtime_action_authorized"`
	GameOrMO2AccessAuthorized     bool                                   `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized  bool                                   `json:"filesystem_mutation_authorized"`
	CapacityConsumptionAuthorized bool                                   `json:"capacity_consumption_authorized"`
	BindingSHA256                 string                                 `json:"binding_sha256"`
}

type ontologyReplacementReviewSubject struct {
	SubjectType    string
	SubjectID      string
	EvidenceSHA256 string
	ObservedUnix   int64
	MaximumTTL     int64
}

func SealOntologyReplacementReviewTrustPolicy(policy OntologyReplacementReviewTrustPolicy) (OntologyReplacementReviewTrustPolicy, error) {
	if policy.SchemaVersion != OntologyReplacementReviewTrustPolicySchemaVersion {
		return OntologyReplacementReviewTrustPolicy{}, fmt.Errorf("unexpected review trust policy schema %q", policy.SchemaVersion)
	}
	root, ok := canonicalReviewSHA(policy.TrustRootSHA256)
	if !ok {
		return OntologyReplacementReviewTrustPolicy{}, fmt.Errorf("trust root identity is malformed")
	}
	producers, err := canonicalReviewSHASet(policy.TrustedProducerSHA256)
	if err != nil {
		return OntologyReplacementReviewTrustPolicy{}, fmt.Errorf("trusted producers: %w", err)
	}
	reviewers, err := canonicalReviewSHASet(policy.TrustedReviewerSHA256)
	if err != nil {
		return OntologyReplacementReviewTrustPolicy{}, fmt.Errorf("trusted reviewers: %w", err)
	}
	if len(producers) == 0 || len(reviewers) == 0 || len(producers) > 32 || len(reviewers) > 32 {
		return OntologyReplacementReviewTrustPolicy{}, fmt.Errorf("trusted identity cardinality is invalid")
	}
	seen := map[string]struct{}{root: {}}
	for _, identity := range append(append([]string(nil), producers...), reviewers...) {
		if _, exists := seen[identity]; exists {
			return OntologyReplacementReviewTrustPolicy{}, fmt.Errorf("trust-root, producer, and reviewer identities must be independent")
		}
		seen[identity] = struct{}{}
	}
	sealed := OntologyReplacementReviewTrustPolicy{
		SchemaVersion: policy.SchemaVersion, TrustRootSHA256: root,
		TrustedProducerSHA256: producers, TrustedReviewerSHA256: reviewers,
	}
	sealed.PolicySHA256 = hashOntologyReplacementTrustValue(sealed)
	return sealed, nil
}

func SealOntologyReplacementReviewAttestation(policy OntologyReplacementReviewTrustPolicy, attestation OntologyReplacementReviewAttestation) (OntologyReplacementReviewAttestation, error) {
	if err := validateSealedOntologyReplacementPolicy(policy); err != nil {
		return OntologyReplacementReviewAttestation{}, err
	}
	evidence, ok := canonicalReviewSHA(attestation.EvidenceSHA256)
	if !ok {
		return OntologyReplacementReviewAttestation{}, fmt.Errorf("review evidence identity is malformed")
	}
	producer, ok := canonicalReviewSHA(attestation.ProducerSHA256)
	if !ok {
		return OntologyReplacementReviewAttestation{}, fmt.Errorf("producer identity is malformed")
	}
	reviewer, ok := canonicalReviewSHA(attestation.ReviewerSHA256)
	if !ok {
		return OntologyReplacementReviewAttestation{}, fmt.Errorf("reviewer identity is malformed")
	}
	sealed := OntologyReplacementReviewAttestation{
		SubjectType: attestation.SubjectType, SubjectID: attestation.SubjectID,
		EvidenceSHA256: evidence, PolicySHA256: policy.PolicySHA256,
		ProducerSHA256: producer, ReviewerSHA256: reviewer,
		ReviewedUnix: attestation.ReviewedUnix, ExpiresUnix: attestation.ExpiresUnix,
		IndependentReview: attestation.IndependentReview,
	}
	sealed.AttestationSHA256 = hashOntologyReplacementTrustValue(sealed)
	return sealed, nil
}

func BuildOntologyReplacementReviewTrustBinding(
	ontology FeatureOntology,
	baseline BaselineSetGraph,
	replacements ReplacementSetGraph,
	candidates map[string]modlistplanner.Candidate,
	adaptive map[string]modlistplanner.AdaptiveEvidence,
	evaluationUnix int64,
	policy OntologyReplacementReviewTrustPolicy,
	attestations []OntologyReplacementReviewAttestation,
) (OntologyReplacementReviewTrustBinding, error) {
	if err := validateFeatureOntology(ontology, candidates, adaptive); err != nil {
		return OntologyReplacementReviewTrustBinding{}, fmt.Errorf("feature ontology: %w", err)
	}
	if err := validateReplacementSetGraph(replacements, baseline, candidates, evaluationUnix); err != nil {
		return OntologyReplacementReviewTrustBinding{}, fmt.Errorf("replacement set graph: %w", err)
	}
	if err := validateSealedOntologyReplacementPolicy(policy); err != nil {
		return OntologyReplacementReviewTrustBinding{}, err
	}
	expected := ontologyReplacementReviewSubjects(ontology, replacements)
	if len(expected) == 0 || len(attestations) != len(expected) {
		return OntologyReplacementReviewTrustBinding{}, fmt.Errorf("review attestation coverage is not exact")
	}
	bound := append([]OntologyReplacementReviewAttestation(nil), attestations...)
	for index, subject := range expected {
		attestation := bound[index]
		if attestation.SubjectType != subject.SubjectType || attestation.SubjectID != subject.SubjectID || attestation.EvidenceSHA256 != subject.EvidenceSHA256 {
			return OntologyReplacementReviewTrustBinding{}, fmt.Errorf("review attestation %d subject or evidence binding drifted", index)
		}
		if attestation.PolicySHA256 != policy.PolicySHA256 || !attestation.IndependentReview || attestation.ProducerSHA256 == attestation.ReviewerSHA256 ||
			!slices.Contains(policy.TrustedProducerSHA256, attestation.ProducerSHA256) || !slices.Contains(policy.TrustedReviewerSHA256, attestation.ReviewerSHA256) {
			return OntologyReplacementReviewTrustBinding{}, fmt.Errorf("review attestation %d trust or independence is invalid", index)
		}
		if attestation.ReviewedUnix <= 0 || attestation.ReviewedUnix > evaluationUnix || attestation.ReviewedUnix < subject.ObservedUnix ||
			attestation.ExpiresUnix <= evaluationUnix || attestation.ExpiresUnix <= attestation.ReviewedUnix || attestation.ExpiresUnix-attestation.ReviewedUnix > subject.MaximumTTL {
			return OntologyReplacementReviewTrustBinding{}, fmt.Errorf("review attestation %d freshness is invalid", index)
		}
		identity := attestation
		identity.AttestationSHA256 = ""
		if !validUpperSHA256(attestation.AttestationSHA256) || attestation.AttestationSHA256 != hashOntologyReplacementTrustValue(identity) {
			return OntologyReplacementReviewTrustBinding{}, fmt.Errorf("review attestation %d identity drifted", index)
		}
	}
	binding := OntologyReplacementReviewTrustBinding{
		SchemaVersion:         OntologyReplacementReviewTrustBindingSchemaVersion,
		FeatureOntologySHA256: ontology.OntologySHA256, BaselineSetGraphSHA256: baseline.GraphSHA256,
		ReplacementSetGraphSHA256: replacements.GraphSHA256, EvaluationUnix: evaluationUnix,
		Policy: policy, Attestations: bound, DevelopmentOnly: true, ProposalOnly: true, ReadOnly: true,
	}
	binding.BindingSHA256 = ontologyReplacementReviewTrustBindingIdentity(binding)
	return binding, nil
}

func ValidateOntologyReplacementReviewTrustBinding(
	binding OntologyReplacementReviewTrustBinding,
	ontology FeatureOntology,
	baseline BaselineSetGraph,
	replacements ReplacementSetGraph,
	candidates map[string]modlistplanner.Candidate,
	adaptive map[string]modlistplanner.AdaptiveEvidence,
	evaluationUnix int64,
) error {
	expected, err := BuildOntologyReplacementReviewTrustBinding(ontology, baseline, replacements, candidates, adaptive, evaluationUnix, binding.Policy, binding.Attestations)
	if err != nil {
		return err
	}
	if binding.SchemaVersion != expected.SchemaVersion || binding.FeatureOntologySHA256 != expected.FeatureOntologySHA256 ||
		binding.BaselineSetGraphSHA256 != expected.BaselineSetGraphSHA256 || binding.ReplacementSetGraphSHA256 != expected.ReplacementSetGraphSHA256 ||
		binding.EvaluationUnix != expected.EvaluationUnix || !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly ||
		binding.RuntimeActionAuthorized || binding.GameOrMO2AccessAuthorized || binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized ||
		!validUpperSHA256(binding.BindingSHA256) || binding.BindingSHA256 != expected.BindingSHA256 {
		return fmt.Errorf("ontology/replacement review trust binding identity or safety boundary drifted")
	}
	return nil
}

func ontologyReplacementReviewSubjects(ontology FeatureOntology, replacements ReplacementSetGraph) []ontologyReplacementReviewSubject {
	result := make([]ontologyReplacementReviewSubject, 0, len(ontology.Features)+len(ontology.Aliases)+len(replacements.Edges))
	for _, feature := range ontology.Features {
		result = append(result, ontologyReplacementReviewSubject{FeatureDefinitionReviewSubject, feature.FeatureID, feature.ReviewEvidenceSHA256, 0, 30 * 24 * 60 * 60})
	}
	for _, alias := range ontology.Aliases {
		result = append(result, ontologyReplacementReviewSubject{FeatureAliasReviewSubject, alias.AliasID, alias.ReviewEvidenceSHA256, 0, 14 * 24 * 60 * 60})
	}
	for _, edge := range replacements.Edges {
		result = append(result, ontologyReplacementReviewSubject{ReplacementEdgeReviewSubject, edge.CurrentCandidateID + "->" + edge.ReplacementCandidateID, edge.EvidenceSHA256, edge.ObservedUnix, 7 * 24 * 60 * 60})
	}
	return result
}

func validateSealedOntologyReplacementPolicy(policy OntologyReplacementReviewTrustPolicy) error {
	sealed, err := SealOntologyReplacementReviewTrustPolicy(policy)
	if err != nil {
		return err
	}
	if policy.TrustRootSHA256 != sealed.TrustRootSHA256 || !slices.Equal(policy.TrustedProducerSHA256, sealed.TrustedProducerSHA256) ||
		!slices.Equal(policy.TrustedReviewerSHA256, sealed.TrustedReviewerSHA256) || policy.PolicySHA256 != sealed.PolicySHA256 || !validUpperSHA256(policy.PolicySHA256) {
		return fmt.Errorf("review trust policy is not canonical or its identity drifted")
	}
	return nil
}

func canonicalReviewSHASet(values []string) ([]string, error) {
	result := make([]string, len(values))
	for index, value := range values {
		var ok bool
		result[index], ok = canonicalReviewSHA(value)
		if !ok {
			return nil, fmt.Errorf("identity %d is malformed", index)
		}
	}
	sort.Strings(result)
	for index := 1; index < len(result); index++ {
		if result[index-1] == result[index] {
			return nil, fmt.Errorf("duplicate identity")
		}
	}
	return result, nil
}

func canonicalReviewSHA(value string) (string, bool) {
	value = strings.ToUpper(value)
	return value, validUpperSHA256(value)
}

func ontologyReplacementReviewTrustBindingIdentity(binding OntologyReplacementReviewTrustBinding) string {
	binding.BindingSHA256 = ""
	return hashOntologyReplacementTrustValue(binding)
}

func hashOntologyReplacementTrustValue(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
