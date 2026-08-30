package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"slices"
	"sort"
	"strings"
)

const (
	ReplacementProviderAssertionTrustPolicySchemaVersion  = "modops.post-event181-replacement-provider-assertion-trust-policy.v1"
	ReplacementProviderAssertionTrustBindingSchemaVersion = "modops.post-event181-replacement-provider-assertion-trust-binding.v1"

	ProviderAssertionEvidenceSubject = "PROVIDER_ASSERTION_EVIDENCE"
	ProviderAssertionReviewSubject   = "PROVIDER_ASSERTION_REVIEW"
)

type ReplacementProviderAssertionTrustPolicy struct {
	SchemaVersion         string   `json:"schema_version"`
	TrustRootSHA256       string   `json:"trust_root_sha256"`
	TrustedProducerSHA256 []string `json:"trusted_producer_sha256"`
	TrustedReviewerSHA256 []string `json:"trusted_reviewer_sha256"`
	PolicySHA256          string   `json:"policy_sha256"`
}

type ReplacementProviderAssertionAttestation struct {
	SubjectType       string `json:"subject_type"`
	SubjectID         string `json:"subject_id"`
	EvidenceSHA256    string `json:"evidence_sha256"`
	PolicySHA256      string `json:"policy_sha256"`
	ProducerSHA256    string `json:"producer_sha256"`
	ReviewerSHA256    string `json:"reviewer_sha256"`
	CompletedUnix     int64  `json:"completed_unix"`
	ReviewedUnix      int64  `json:"reviewed_unix"`
	ExpiresUnix       int64  `json:"expires_unix"`
	IndependentReview bool   `json:"independent_review"`
	AttestationSHA256 string `json:"attestation_sha256"`
}

type ReplacementProviderAssertionTrustBinding struct {
	SchemaVersion                 string                                    `json:"schema_version"`
	ProviderEvidenceBundleSHA256  string                                    `json:"provider_evidence_bundle_sha256"`
	CandidateID                   string                                    `json:"candidate_id"`
	CandidateIdentitySHA256       string                                    `json:"candidate_identity_sha256"`
	EvaluationUnix                int64                                     `json:"evaluation_unix"`
	Policy                        ReplacementProviderAssertionTrustPolicy   `json:"policy"`
	Attestations                  []ReplacementProviderAssertionAttestation `json:"attestations"`
	DevelopmentOnly               bool                                      `json:"development_only"`
	ProposalOnly                  bool                                      `json:"proposal_only"`
	ReadOnly                      bool                                      `json:"read_only"`
	RuntimeActionAuthorized       bool                                      `json:"runtime_action_authorized"`
	GameOrMO2AccessAuthorized     bool                                      `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized  bool                                      `json:"filesystem_mutation_authorized"`
	CapacityConsumptionAuthorized bool                                      `json:"capacity_consumption_authorized"`
	BindingSHA256                 string                                    `json:"binding_sha256"`
}

type replacementProviderAssertionSubject struct {
	SubjectType    string
	SubjectID      string
	EvidenceSHA256 string
	CompletedUnix  int64
	MaximumExpiry  int64
}

// SealReplacementProviderAssertionTrustPolicy canonicalizes structural
// identities. It does not establish trust or authorize runtime work.
func SealReplacementProviderAssertionTrustPolicy(policy ReplacementProviderAssertionTrustPolicy) (ReplacementProviderAssertionTrustPolicy, error) {
	if policy.SchemaVersion != ReplacementProviderAssertionTrustPolicySchemaVersion {
		return ReplacementProviderAssertionTrustPolicy{}, fmt.Errorf("unexpected provider assertion trust policy schema %q", policy.SchemaVersion)
	}
	root, ok := canonicalProviderAssertionSHA(policy.TrustRootSHA256)
	if !ok {
		return ReplacementProviderAssertionTrustPolicy{}, fmt.Errorf("trust root identity is malformed")
	}
	producers, err := canonicalProviderAssertionSHASet(policy.TrustedProducerSHA256)
	if err != nil {
		return ReplacementProviderAssertionTrustPolicy{}, fmt.Errorf("trusted producers: %w", err)
	}
	reviewers, err := canonicalProviderAssertionSHASet(policy.TrustedReviewerSHA256)
	if err != nil {
		return ReplacementProviderAssertionTrustPolicy{}, fmt.Errorf("trusted reviewers: %w", err)
	}
	if len(producers) == 0 || len(reviewers) == 0 || len(producers) > 32 || len(reviewers) > 32 {
		return ReplacementProviderAssertionTrustPolicy{}, fmt.Errorf("trusted identity cardinality is invalid")
	}
	seen := map[string]struct{}{root: {}}
	for _, identity := range append(append([]string(nil), producers...), reviewers...) {
		if _, exists := seen[identity]; exists {
			return ReplacementProviderAssertionTrustPolicy{}, fmt.Errorf("trust-root, producer, and reviewer identities must be independent")
		}
		seen[identity] = struct{}{}
	}
	sealed := ReplacementProviderAssertionTrustPolicy{
		SchemaVersion: policy.SchemaVersion, TrustRootSHA256: root,
		TrustedProducerSHA256: producers, TrustedReviewerSHA256: reviewers,
	}
	sealed.PolicySHA256 = hashProviderAssertionTrustValue(sealed)
	return sealed, nil
}

func SealReplacementProviderAssertionAttestation(policy ReplacementProviderAssertionTrustPolicy, attestation ReplacementProviderAssertionAttestation) (ReplacementProviderAssertionAttestation, error) {
	if err := validateSealedReplacementProviderAssertionPolicy(policy); err != nil {
		return ReplacementProviderAssertionAttestation{}, err
	}
	evidence, ok := canonicalProviderAssertionSHA(attestation.EvidenceSHA256)
	if !ok {
		return ReplacementProviderAssertionAttestation{}, fmt.Errorf("provider assertion evidence identity is malformed")
	}
	producer, ok := canonicalProviderAssertionSHA(attestation.ProducerSHA256)
	if !ok {
		return ReplacementProviderAssertionAttestation{}, fmt.Errorf("producer identity is malformed")
	}
	reviewer, ok := canonicalProviderAssertionSHA(attestation.ReviewerSHA256)
	if !ok {
		return ReplacementProviderAssertionAttestation{}, fmt.Errorf("reviewer identity is malformed")
	}
	sealed := ReplacementProviderAssertionAttestation{
		SubjectType: attestation.SubjectType, SubjectID: attestation.SubjectID,
		EvidenceSHA256: evidence, PolicySHA256: policy.PolicySHA256,
		ProducerSHA256: producer, ReviewerSHA256: reviewer,
		CompletedUnix: attestation.CompletedUnix, ReviewedUnix: attestation.ReviewedUnix,
		ExpiresUnix: attestation.ExpiresUnix, IndependentReview: attestation.IndependentReview,
	}
	sealed.AttestationSHA256 = hashProviderAssertionTrustValue(sealed)
	return sealed, nil
}

func BuildReplacementProviderAssertionTrustBinding(bundle ReplacementProviderEvidenceBundle, evaluationUnix int64, policy ReplacementProviderAssertionTrustPolicy, attestations []ReplacementProviderAssertionAttestation) (ReplacementProviderAssertionTrustBinding, error) {
	if err := ValidateReplacementProviderEvidenceBundle(bundle); err != nil {
		return ReplacementProviderAssertionTrustBinding{}, err
	}
	if evaluationUnix <= 0 || evaluationUnix != bundle.EvaluationUnix {
		return ReplacementProviderAssertionTrustBinding{}, fmt.Errorf("evaluation_unix must exactly bind the provider evidence evaluation")
	}
	if err := validateSealedReplacementProviderAssertionPolicy(policy); err != nil {
		return ReplacementProviderAssertionTrustBinding{}, err
	}
	expected := replacementProviderAssertionSubjects(bundle)
	if len(expected) == 0 || len(attestations) != len(expected) {
		return ReplacementProviderAssertionTrustBinding{}, fmt.Errorf("provider assertion attestation coverage is not exact")
	}
	bound := append([]ReplacementProviderAssertionAttestation(nil), attestations...)
	for index, subject := range expected {
		attestation := bound[index]
		if attestation.SubjectType != subject.SubjectType || attestation.SubjectID != subject.SubjectID || attestation.EvidenceSHA256 != subject.EvidenceSHA256 {
			return ReplacementProviderAssertionTrustBinding{}, fmt.Errorf("provider assertion attestation %d subject or evidence binding drifted", index)
		}
		if attestation.PolicySHA256 != policy.PolicySHA256 || !attestation.IndependentReview || attestation.ProducerSHA256 == attestation.ReviewerSHA256 ||
			!slices.Contains(policy.TrustedProducerSHA256, attestation.ProducerSHA256) || !slices.Contains(policy.TrustedReviewerSHA256, attestation.ReviewerSHA256) {
			return ReplacementProviderAssertionTrustBinding{}, fmt.Errorf("provider assertion attestation %d trust or independence is invalid", index)
		}
		if attestation.CompletedUnix != subject.CompletedUnix || attestation.CompletedUnix > attestation.ReviewedUnix || attestation.ReviewedUnix > evaluationUnix ||
			attestation.ExpiresUnix <= evaluationUnix || attestation.ExpiresUnix <= attestation.ReviewedUnix || attestation.ExpiresUnix > subject.MaximumExpiry {
			return ReplacementProviderAssertionTrustBinding{}, fmt.Errorf("provider assertion attestation %d chronology or freshness is invalid", index)
		}
		identity := attestation
		identity.AttestationSHA256 = ""
		if !validUpperSHA256(attestation.AttestationSHA256) || attestation.AttestationSHA256 != hashProviderAssertionTrustValue(identity) {
			return ReplacementProviderAssertionTrustBinding{}, fmt.Errorf("provider assertion attestation %d identity drifted", index)
		}
	}
	binding := ReplacementProviderAssertionTrustBinding{
		SchemaVersion:                ReplacementProviderAssertionTrustBindingSchemaVersion,
		ProviderEvidenceBundleSHA256: bundle.BundleSHA256, CandidateID: bundle.CandidateID,
		CandidateIdentitySHA256: bundle.CandidateIdentitySHA256, EvaluationUnix: evaluationUnix,
		Policy: policy, Attestations: bound, DevelopmentOnly: true, ProposalOnly: true, ReadOnly: true,
	}
	binding.BindingSHA256 = replacementProviderAssertionTrustBindingIdentity(binding)
	return binding, nil
}

func ValidateReplacementProviderAssertionTrustBinding(binding ReplacementProviderAssertionTrustBinding, bundle ReplacementProviderEvidenceBundle, evaluationUnix int64) error {
	expected, err := BuildReplacementProviderAssertionTrustBinding(bundle, evaluationUnix, binding.Policy, binding.Attestations)
	if err != nil {
		return err
	}
	if binding.SchemaVersion != expected.SchemaVersion || binding.ProviderEvidenceBundleSHA256 != expected.ProviderEvidenceBundleSHA256 ||
		binding.CandidateID != expected.CandidateID || binding.CandidateIdentitySHA256 != expected.CandidateIdentitySHA256 || binding.EvaluationUnix != expected.EvaluationUnix ||
		!binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly || binding.RuntimeActionAuthorized || binding.GameOrMO2AccessAuthorized ||
		binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized || !validUpperSHA256(binding.BindingSHA256) || binding.BindingSHA256 != expected.BindingSHA256 {
		return fmt.Errorf("provider assertion trust binding identity or safety boundary drifted")
	}
	return nil
}

func replacementProviderAssertionSubjects(bundle ReplacementProviderEvidenceBundle) []replacementProviderAssertionSubject {
	result := make([]replacementProviderAssertionSubject, 0, len(bundle.Assertions)*2)
	for _, assertion := range bundle.Assertions {
		subjectID := assertion.Dimension + "/" + assertion.SourceID + "/" + assertion.State
		maximumExpiry := assertion.ObservedUnix + assertion.TTLSeconds
		result = append(result,
			replacementProviderAssertionSubject{ProviderAssertionEvidenceSubject, subjectID, assertion.EvidenceSHA256, assertion.ObservedUnix, maximumExpiry},
			replacementProviderAssertionSubject{ProviderAssertionReviewSubject, subjectID, assertion.ReviewEvidenceSHA256, assertion.ObservedUnix, maximumExpiry},
		)
	}
	return result
}

func validateSealedReplacementProviderAssertionPolicy(policy ReplacementProviderAssertionTrustPolicy) error {
	sealed, err := SealReplacementProviderAssertionTrustPolicy(policy)
	if err != nil {
		return err
	}
	if policy.TrustRootSHA256 != sealed.TrustRootSHA256 || !slices.Equal(policy.TrustedProducerSHA256, sealed.TrustedProducerSHA256) ||
		!slices.Equal(policy.TrustedReviewerSHA256, sealed.TrustedReviewerSHA256) || policy.PolicySHA256 != sealed.PolicySHA256 || !validUpperSHA256(policy.PolicySHA256) {
		return fmt.Errorf("provider assertion trust policy is not canonical or its identity drifted")
	}
	return nil
}

func canonicalProviderAssertionSHASet(values []string) ([]string, error) {
	result := make([]string, len(values))
	for index, value := range values {
		var ok bool
		result[index], ok = canonicalProviderAssertionSHA(value)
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

func canonicalProviderAssertionSHA(value string) (string, bool) {
	value = strings.ToUpper(value)
	return value, validUpperSHA256(value)
}

func replacementProviderAssertionTrustBindingIdentity(binding ReplacementProviderAssertionTrustBinding) string {
	binding.BindingSHA256 = ""
	return hashProviderAssertionTrustValue(binding)
}

func hashProviderAssertionTrustValue(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
