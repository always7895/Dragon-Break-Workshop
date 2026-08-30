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
	CanaryReviewEvidenceTrustPolicySchemaVersion  = "modops.post-event181-canary-review-evidence-trust-policy.v1"
	CanaryReviewEvidenceTrustBindingSchemaVersion = "modops.post-event181-canary-review-evidence-trust-binding.v1"

	CanaryCandidateReviewClaimSetSubject = "CANARY_CANDIDATE_REVIEW_CLAIM_SET"
	CanaryCandidateReviewEvidenceSubject = "CANARY_CANDIDATE_REVIEW_EVIDENCE"
	CanaryEffectEvidenceSubject          = "CANARY_EFFECT_EVIDENCE"
	CanaryRollbackEvidenceSubject        = "CANARY_ROLLBACK_EVIDENCE"
	CanaryCleanupEvidenceSubject         = "CANARY_CLEANUP_EVIDENCE"
)

type CanaryReviewEvidenceTrustPolicy struct {
	SchemaVersion         string   `json:"schema_version"`
	TrustRootSHA256       string   `json:"trust_root_sha256"`
	TrustedProducerSHA256 []string `json:"trusted_producer_sha256"`
	TrustedReviewerSHA256 []string `json:"trusted_reviewer_sha256"`
	PolicySHA256          string   `json:"policy_sha256"`
}

type CanaryReviewEvidenceAttestation struct {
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

type CanaryReviewEvidenceTrustBinding struct {
	SchemaVersion                       string                            `json:"schema_version"`
	PressureBoundExpansionPlanSHA256    string                            `json:"pressure_bound_expansion_plan_sha256"`
	CanaryReviewBundleSHA256            string                            `json:"canary_review_bundle_sha256"`
	CanaryRollbackCleanupProposalSHA256 string                            `json:"canary_rollback_cleanup_proposal_sha256"`
	EvaluationUnix                      int64                             `json:"evaluation_unix"`
	Policy                              CanaryReviewEvidenceTrustPolicy   `json:"policy"`
	Attestations                        []CanaryReviewEvidenceAttestation `json:"attestations"`
	DevelopmentOnly                     bool                              `json:"development_only"`
	ProposalOnly                        bool                              `json:"proposal_only"`
	ReadOnly                            bool                              `json:"read_only"`
	RuntimeActionAuthorized             bool                              `json:"runtime_action_authorized"`
	GameOrMO2AccessAuthorized           bool                              `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized        bool                              `json:"filesystem_mutation_authorized"`
	CapacityConsumptionAuthorized       bool                              `json:"capacity_consumption_authorized"`
	BindingSHA256                       string                            `json:"binding_sha256"`
}

type canaryReviewEvidenceSubject struct {
	SubjectType    string
	SubjectID      string
	EvidenceSHA256 string
	CompletedUnix  int64
	MaximumExpiry  int64
}

// SealCanaryReviewEvidenceTrustPolicy canonicalizes structural identities. It
// does not establish trust or authorize runtime work.
func SealCanaryReviewEvidenceTrustPolicy(policy CanaryReviewEvidenceTrustPolicy) (CanaryReviewEvidenceTrustPolicy, error) {
	if policy.SchemaVersion != CanaryReviewEvidenceTrustPolicySchemaVersion {
		return CanaryReviewEvidenceTrustPolicy{}, fmt.Errorf("unexpected canary review trust policy schema %q", policy.SchemaVersion)
	}
	root, ok := canonicalCanaryReviewTrustSHA(policy.TrustRootSHA256)
	if !ok {
		return CanaryReviewEvidenceTrustPolicy{}, fmt.Errorf("trust root identity is malformed")
	}
	producers, err := canonicalCanaryReviewTrustSHASet(policy.TrustedProducerSHA256)
	if err != nil {
		return CanaryReviewEvidenceTrustPolicy{}, fmt.Errorf("trusted producers: %w", err)
	}
	reviewers, err := canonicalCanaryReviewTrustSHASet(policy.TrustedReviewerSHA256)
	if err != nil {
		return CanaryReviewEvidenceTrustPolicy{}, fmt.Errorf("trusted reviewers: %w", err)
	}
	if len(producers) == 0 || len(reviewers) == 0 || len(producers) > 32 || len(reviewers) > 32 {
		return CanaryReviewEvidenceTrustPolicy{}, fmt.Errorf("trusted identity cardinality is invalid")
	}
	seen := map[string]struct{}{root: {}}
	for _, identity := range append(append([]string(nil), producers...), reviewers...) {
		if _, exists := seen[identity]; exists {
			return CanaryReviewEvidenceTrustPolicy{}, fmt.Errorf("trust-root, producer, and reviewer identities must be independent")
		}
		seen[identity] = struct{}{}
	}
	sealed := CanaryReviewEvidenceTrustPolicy{
		SchemaVersion: policy.SchemaVersion, TrustRootSHA256: root,
		TrustedProducerSHA256: producers, TrustedReviewerSHA256: reviewers,
	}
	sealed.PolicySHA256 = hashCanaryReviewTrustValue(sealed)
	return sealed, nil
}

func SealCanaryReviewEvidenceAttestation(policy CanaryReviewEvidenceTrustPolicy, attestation CanaryReviewEvidenceAttestation) (CanaryReviewEvidenceAttestation, error) {
	if err := validateSealedCanaryReviewEvidenceTrustPolicy(policy); err != nil {
		return CanaryReviewEvidenceAttestation{}, err
	}
	evidence, ok := canonicalCanaryReviewTrustSHA(attestation.EvidenceSHA256)
	if !ok {
		return CanaryReviewEvidenceAttestation{}, fmt.Errorf("canary review evidence identity is malformed")
	}
	producer, ok := canonicalCanaryReviewTrustSHA(attestation.ProducerSHA256)
	if !ok {
		return CanaryReviewEvidenceAttestation{}, fmt.Errorf("producer identity is malformed")
	}
	reviewer, ok := canonicalCanaryReviewTrustSHA(attestation.ReviewerSHA256)
	if !ok {
		return CanaryReviewEvidenceAttestation{}, fmt.Errorf("reviewer identity is malformed")
	}
	sealed := CanaryReviewEvidenceAttestation{
		SubjectType: attestation.SubjectType, SubjectID: attestation.SubjectID,
		EvidenceSHA256: evidence, PolicySHA256: policy.PolicySHA256,
		ProducerSHA256: producer, ReviewerSHA256: reviewer,
		CompletedUnix: attestation.CompletedUnix, ReviewedUnix: attestation.ReviewedUnix,
		ExpiresUnix: attestation.ExpiresUnix, IndependentReview: attestation.IndependentReview,
	}
	sealed.AttestationSHA256 = hashCanaryReviewTrustValue(sealed)
	return sealed, nil
}

func BuildCanaryReviewEvidenceTrustBinding(pressurePlan PressureBoundExpansionPlan, bundle CanaryReviewBundle, policy CanaryReviewEvidenceTrustPolicy, attestations []CanaryReviewEvidenceAttestation) (CanaryReviewEvidenceTrustBinding, error) {
	proposal, err := BuildCanaryRollbackCleanupProposal(pressurePlan, bundle)
	if err != nil {
		return CanaryReviewEvidenceTrustBinding{}, err
	}
	if err := validateSealedCanaryReviewEvidenceTrustPolicy(policy); err != nil {
		return CanaryReviewEvidenceTrustBinding{}, err
	}
	expected := canaryReviewEvidenceSubjects(bundle)
	if len(expected) == 0 || len(attestations) != len(expected) {
		return CanaryReviewEvidenceTrustBinding{}, fmt.Errorf("canary review evidence attestation coverage is not exact")
	}
	bound := append([]CanaryReviewEvidenceAttestation(nil), attestations...)
	for index, subject := range expected {
		attestation := bound[index]
		if attestation.SubjectType != subject.SubjectType || attestation.SubjectID != subject.SubjectID || attestation.EvidenceSHA256 != subject.EvidenceSHA256 {
			return CanaryReviewEvidenceTrustBinding{}, fmt.Errorf("canary review attestation %d subject or evidence binding drifted", index)
		}
		if attestation.PolicySHA256 != policy.PolicySHA256 || !attestation.IndependentReview || attestation.ProducerSHA256 == attestation.ReviewerSHA256 ||
			!slices.Contains(policy.TrustedProducerSHA256, attestation.ProducerSHA256) || !slices.Contains(policy.TrustedReviewerSHA256, attestation.ReviewerSHA256) {
			return CanaryReviewEvidenceTrustBinding{}, fmt.Errorf("canary review attestation %d trust or independence is invalid", index)
		}
		if attestation.CompletedUnix != subject.CompletedUnix || attestation.CompletedUnix > attestation.ReviewedUnix || attestation.ReviewedUnix > bundle.EvaluationUnix ||
			attestation.ExpiresUnix <= bundle.EvaluationUnix || attestation.ExpiresUnix <= attestation.ReviewedUnix || attestation.ExpiresUnix > subject.MaximumExpiry {
			return CanaryReviewEvidenceTrustBinding{}, fmt.Errorf("canary review attestation %d chronology or freshness is invalid", index)
		}
		identity := attestation
		identity.AttestationSHA256 = ""
		if !validUpperSHA256(attestation.AttestationSHA256) || attestation.AttestationSHA256 != hashCanaryReviewTrustValue(identity) {
			return CanaryReviewEvidenceTrustBinding{}, fmt.Errorf("canary review attestation %d identity drifted", index)
		}
	}
	binding := CanaryReviewEvidenceTrustBinding{
		SchemaVersion:                       CanaryReviewEvidenceTrustBindingSchemaVersion,
		PressureBoundExpansionPlanSHA256:    pressurePlan.PlanSHA256,
		CanaryReviewBundleSHA256:            bundle.BundleSHA256,
		CanaryRollbackCleanupProposalSHA256: proposal.ProposalSHA256,
		EvaluationUnix:                      bundle.EvaluationUnix, Policy: policy, Attestations: bound,
		DevelopmentOnly: true, ProposalOnly: true, ReadOnly: true,
	}
	binding.BindingSHA256 = canaryReviewEvidenceTrustBindingIdentity(binding)
	return binding, nil
}

func ValidateCanaryReviewEvidenceTrustBinding(binding CanaryReviewEvidenceTrustBinding, pressurePlan PressureBoundExpansionPlan, bundle CanaryReviewBundle) error {
	expected, err := BuildCanaryReviewEvidenceTrustBinding(pressurePlan, bundle, binding.Policy, binding.Attestations)
	if err != nil {
		return err
	}
	if binding.SchemaVersion != expected.SchemaVersion || binding.PressureBoundExpansionPlanSHA256 != expected.PressureBoundExpansionPlanSHA256 ||
		binding.CanaryReviewBundleSHA256 != expected.CanaryReviewBundleSHA256 || binding.CanaryRollbackCleanupProposalSHA256 != expected.CanaryRollbackCleanupProposalSHA256 ||
		binding.EvaluationUnix != expected.EvaluationUnix || !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly ||
		binding.RuntimeActionAuthorized || binding.GameOrMO2AccessAuthorized || binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized ||
		!validUpperSHA256(binding.BindingSHA256) || binding.BindingSHA256 != expected.BindingSHA256 {
		return fmt.Errorf("canary review evidence trust binding identity or safety boundary drifted")
	}
	return nil
}

func canaryReviewEvidenceSubjects(bundle CanaryReviewBundle) []canaryReviewEvidenceSubject {
	candidates := append([]CanaryCandidateReview(nil), bundle.Candidates...)
	sort.Slice(candidates, func(i, j int) bool { return candidates[i].CandidateID < candidates[j].CandidateID })
	result := make([]canaryReviewEvidenceSubject, 0)
	for _, candidate := range candidates {
		maximumExpiry := candidate.ObservedUnix + candidate.TTLSeconds
		result = append(result,
			canaryReviewEvidenceSubject{CanaryCandidateReviewClaimSetSubject, candidate.CandidateID, candidate.ReviewSHA256, candidate.ObservedUnix, maximumExpiry},
			canaryReviewEvidenceSubject{CanaryCandidateReviewEvidenceSubject, candidate.CandidateID, candidate.ReviewEvidenceSHA256, candidate.ObservedUnix, maximumExpiry},
		)
		effects := append([]CanaryEffect(nil), candidate.Effects...)
		rollback := append([]CanaryDisposition(nil), candidate.Rollback...)
		cleanup := append([]CanaryDisposition(nil), candidate.Cleanup...)
		sort.Slice(effects, func(i, j int) bool { return effects[i].EffectID < effects[j].EffectID })
		sort.Slice(rollback, func(i, j int) bool { return rollback[i].EffectID < rollback[j].EffectID })
		sort.Slice(cleanup, func(i, j int) bool { return cleanup[i].EffectID < cleanup[j].EffectID })
		for _, effect := range effects {
			result = append(result, canaryReviewEvidenceSubject{CanaryEffectEvidenceSubject, candidate.CandidateID + "/" + effect.EffectID, effect.EffectSHA256, candidate.ObservedUnix, maximumExpiry})
		}
		for _, disposition := range rollback {
			result = append(result, canaryReviewEvidenceSubject{CanaryRollbackEvidenceSubject, candidate.CandidateID + "/" + disposition.EffectID, disposition.EvidenceSHA256, candidate.ObservedUnix, maximumExpiry})
		}
		for _, disposition := range cleanup {
			result = append(result, canaryReviewEvidenceSubject{CanaryCleanupEvidenceSubject, candidate.CandidateID + "/" + disposition.EffectID, disposition.EvidenceSHA256, candidate.ObservedUnix, maximumExpiry})
		}
	}
	return result
}

func validateSealedCanaryReviewEvidenceTrustPolicy(policy CanaryReviewEvidenceTrustPolicy) error {
	sealed, err := SealCanaryReviewEvidenceTrustPolicy(policy)
	if err != nil {
		return err
	}
	if policy.TrustRootSHA256 != sealed.TrustRootSHA256 || !slices.Equal(policy.TrustedProducerSHA256, sealed.TrustedProducerSHA256) ||
		!slices.Equal(policy.TrustedReviewerSHA256, sealed.TrustedReviewerSHA256) || policy.PolicySHA256 != sealed.PolicySHA256 || !validUpperSHA256(policy.PolicySHA256) {
		return fmt.Errorf("canary review evidence trust policy is not canonical or its identity drifted")
	}
	return nil
}

func canonicalCanaryReviewTrustSHASet(values []string) ([]string, error) {
	result := make([]string, len(values))
	for index, value := range values {
		var ok bool
		result[index], ok = canonicalCanaryReviewTrustSHA(value)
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

func canonicalCanaryReviewTrustSHA(value string) (string, bool) {
	value = strings.ToUpper(value)
	return value, validUpperSHA256(value)
}

func canaryReviewEvidenceTrustBindingIdentity(binding CanaryReviewEvidenceTrustBinding) string {
	binding.BindingSHA256 = ""
	return hashCanaryReviewTrustValue(binding)
}

func hashCanaryReviewTrustValue(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
