package modlifecycle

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
	QualificationEvidenceTrustPolicySchemaVersion  = "modops.post-event181-lifecycle-qualification-evidence-trust-policy.v1"
	QualificationEvidenceTrustBindingSchemaVersion = "modops.post-event181-lifecycle-qualification-evidence-trust-binding.v1"

	MigrationReviewSubject       = "MIGRATION_REVIEW"
	MigrationClaimSetSubject     = "MIGRATION_CLAIM_SET"
	CanaryQualificationSubject   = "CANARY_QUALIFICATION"
	RollbackQualificationSubject = "ROLLBACK_QUALIFICATION"
	ModsetFreezeSubject          = "MODSET_FREEZE_QUALIFICATION"
	CleanupCompletionSubject     = "CLEANUP_COMPLETION"
)

type QualificationEvidenceTrustPolicy struct {
	SchemaVersion         string   `json:"schema_version"`
	TrustRootSHA256       string   `json:"trust_root_sha256"`
	TrustedProducerSHA256 []string `json:"trusted_producer_sha256"`
	TrustedReviewerSHA256 []string `json:"trusted_reviewer_sha256"`
	PolicySHA256          string   `json:"policy_sha256"`
}

type QualificationEvidenceAttestation struct {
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

type QualificationEvidenceTrustBinding struct {
	SchemaVersion                 string                             `json:"schema_version"`
	InputSHA256                   string                             `json:"input_sha256"`
	DecisionSHA256                string                             `json:"decision_sha256"`
	EvaluationUnix                int64                              `json:"evaluation_unix"`
	Policy                        QualificationEvidenceTrustPolicy   `json:"policy"`
	Attestations                  []QualificationEvidenceAttestation `json:"attestations"`
	DevelopmentOnly               bool                               `json:"development_only"`
	ProposalOnly                  bool                               `json:"proposal_only"`
	ReadOnly                      bool                               `json:"read_only"`
	RuntimeActionAuthorized       bool                               `json:"runtime_action_authorized"`
	GameOrMO2AccessAuthorized     bool                               `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized  bool                               `json:"filesystem_mutation_authorized"`
	CapacityConsumptionAuthorized bool                               `json:"capacity_consumption_authorized"`
	BindingSHA256                 string                             `json:"binding_sha256"`
}

type qualificationEvidenceSubject struct {
	SubjectType    string
	SubjectID      string
	EvidenceSHA256 string
	MaximumTTL     int64
}

// SealQualificationEvidenceTrustPolicy canonicalizes structural identities.
// It does not establish that an identity is trusted or authorize runtime work.
func SealQualificationEvidenceTrustPolicy(policy QualificationEvidenceTrustPolicy) (QualificationEvidenceTrustPolicy, error) {
	if policy.SchemaVersion != QualificationEvidenceTrustPolicySchemaVersion {
		return QualificationEvidenceTrustPolicy{}, fmt.Errorf("unexpected qualification trust policy schema %q", policy.SchemaVersion)
	}
	root, ok := canonicalQualificationSHA(policy.TrustRootSHA256)
	if !ok {
		return QualificationEvidenceTrustPolicy{}, fmt.Errorf("trust root identity is malformed")
	}
	producers, err := canonicalQualificationSHASet(policy.TrustedProducerSHA256)
	if err != nil {
		return QualificationEvidenceTrustPolicy{}, fmt.Errorf("trusted producers: %w", err)
	}
	reviewers, err := canonicalQualificationSHASet(policy.TrustedReviewerSHA256)
	if err != nil {
		return QualificationEvidenceTrustPolicy{}, fmt.Errorf("trusted reviewers: %w", err)
	}
	if len(producers) == 0 || len(reviewers) == 0 || len(producers) > 32 || len(reviewers) > 32 {
		return QualificationEvidenceTrustPolicy{}, fmt.Errorf("trusted identity cardinality is invalid")
	}
	seen := map[string]struct{}{root: {}}
	for _, identity := range append(append([]string(nil), producers...), reviewers...) {
		if _, exists := seen[identity]; exists {
			return QualificationEvidenceTrustPolicy{}, fmt.Errorf("trust-root, producer, and reviewer identities must be independent")
		}
		seen[identity] = struct{}{}
	}
	sealed := QualificationEvidenceTrustPolicy{
		SchemaVersion: policy.SchemaVersion, TrustRootSHA256: root,
		TrustedProducerSHA256: producers, TrustedReviewerSHA256: reviewers,
	}
	sealed.PolicySHA256 = hashQualificationTrustValue(sealed)
	return sealed, nil
}

func SealQualificationEvidenceAttestation(policy QualificationEvidenceTrustPolicy, attestation QualificationEvidenceAttestation) (QualificationEvidenceAttestation, error) {
	if err := validateSealedQualificationPolicy(policy); err != nil {
		return QualificationEvidenceAttestation{}, err
	}
	evidence, ok := canonicalQualificationSHA(attestation.EvidenceSHA256)
	if !ok {
		return QualificationEvidenceAttestation{}, fmt.Errorf("qualification evidence identity is malformed")
	}
	producer, ok := canonicalQualificationSHA(attestation.ProducerSHA256)
	if !ok {
		return QualificationEvidenceAttestation{}, fmt.Errorf("producer identity is malformed")
	}
	reviewer, ok := canonicalQualificationSHA(attestation.ReviewerSHA256)
	if !ok {
		return QualificationEvidenceAttestation{}, fmt.Errorf("reviewer identity is malformed")
	}
	sealed := QualificationEvidenceAttestation{
		SubjectType: attestation.SubjectType, SubjectID: attestation.SubjectID, EvidenceSHA256: evidence,
		PolicySHA256: policy.PolicySHA256, ProducerSHA256: producer, ReviewerSHA256: reviewer,
		CompletedUnix: attestation.CompletedUnix, ReviewedUnix: attestation.ReviewedUnix,
		ExpiresUnix: attestation.ExpiresUnix, IndependentReview: attestation.IndependentReview,
	}
	sealed.AttestationSHA256 = hashQualificationTrustValue(sealed)
	return sealed, nil
}

func BuildQualificationEvidenceTrustBinding(input Input, evaluationUnix int64, policy QualificationEvidenceTrustPolicy, attestations []QualificationEvidenceAttestation) (QualificationEvidenceTrustBinding, error) {
	decision, err := Evaluate(input)
	if err != nil {
		return QualificationEvidenceTrustBinding{}, err
	}
	if evaluationUnix <= 0 {
		return QualificationEvidenceTrustBinding{}, fmt.Errorf("evaluation_unix must be positive")
	}
	if err := validateSealedQualificationPolicy(policy); err != nil {
		return QualificationEvidenceTrustBinding{}, err
	}
	expected := qualificationEvidenceSubjects(input)
	if len(expected) < 4 || len(attestations) != len(expected) {
		return QualificationEvidenceTrustBinding{}, fmt.Errorf("qualification evidence attestation coverage is not exact")
	}
	bound := append([]QualificationEvidenceAttestation(nil), attestations...)
	for index, subject := range expected {
		attestation := bound[index]
		if attestation.SubjectType != subject.SubjectType || attestation.SubjectID != subject.SubjectID || attestation.EvidenceSHA256 != subject.EvidenceSHA256 {
			return QualificationEvidenceTrustBinding{}, fmt.Errorf("qualification attestation %d subject or evidence binding drifted", index)
		}
		if attestation.PolicySHA256 != policy.PolicySHA256 || !attestation.IndependentReview || attestation.ProducerSHA256 == attestation.ReviewerSHA256 ||
			!slices.Contains(policy.TrustedProducerSHA256, attestation.ProducerSHA256) || !slices.Contains(policy.TrustedReviewerSHA256, attestation.ReviewerSHA256) {
			return QualificationEvidenceTrustBinding{}, fmt.Errorf("qualification attestation %d trust or independence is invalid", index)
		}
		if attestation.CompletedUnix <= 0 || attestation.CompletedUnix > attestation.ReviewedUnix || attestation.ReviewedUnix > evaluationUnix ||
			attestation.ExpiresUnix <= evaluationUnix || attestation.ExpiresUnix <= attestation.ReviewedUnix || attestation.ExpiresUnix-attestation.ReviewedUnix > subject.MaximumTTL {
			return QualificationEvidenceTrustBinding{}, fmt.Errorf("qualification attestation %d chronology or freshness is invalid", index)
		}
		identity := attestation
		identity.AttestationSHA256 = ""
		if !validSHA256(attestation.AttestationSHA256) || attestation.AttestationSHA256 != hashQualificationTrustValue(identity) {
			return QualificationEvidenceTrustBinding{}, fmt.Errorf("qualification attestation %d identity drifted", index)
		}
	}
	binding := QualificationEvidenceTrustBinding{
		SchemaVersion: QualificationEvidenceTrustBindingSchemaVersion, InputSHA256: decision.InputSHA256,
		DecisionSHA256: decision.DecisionSHA256, EvaluationUnix: evaluationUnix, Policy: policy,
		Attestations: bound, DevelopmentOnly: true, ProposalOnly: true, ReadOnly: true,
	}
	binding.BindingSHA256 = qualificationEvidenceTrustBindingIdentity(binding)
	return binding, nil
}

func ValidateQualificationEvidenceTrustBinding(binding QualificationEvidenceTrustBinding, input Input, evaluationUnix int64) error {
	expected, err := BuildQualificationEvidenceTrustBinding(input, evaluationUnix, binding.Policy, binding.Attestations)
	if err != nil {
		return err
	}
	if binding.SchemaVersion != expected.SchemaVersion || binding.InputSHA256 != expected.InputSHA256 || binding.DecisionSHA256 != expected.DecisionSHA256 ||
		binding.EvaluationUnix != expected.EvaluationUnix || !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly ||
		binding.RuntimeActionAuthorized || binding.GameOrMO2AccessAuthorized || binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized ||
		!validSHA256(binding.BindingSHA256) || binding.BindingSHA256 != expected.BindingSHA256 {
		return fmt.Errorf("qualification evidence trust binding identity or safety boundary drifted")
	}
	return nil
}

func qualificationEvidenceSubjects(input Input) []qualificationEvidenceSubject {
	id := input.Current.ID + "->" + input.Candidate.ID
	result := []qualificationEvidenceSubject{
		{MigrationReviewSubject, id, input.Migration.ReviewSHA256, 30 * 24 * 60 * 60},
		{MigrationClaimSetSubject, id, hashQualificationTrustValue(input.Migration), 14 * 24 * 60 * 60},
	}
	if input.Migration.CanaryQualified {
		result = append(result, qualificationEvidenceSubject{CanaryQualificationSubject, id, input.Migration.CanaryEvidenceSHA256, 24 * 60 * 60})
	}
	if input.Migration.RollbackQualified {
		result = append(result, qualificationEvidenceSubject{RollbackQualificationSubject, id, input.Migration.RollbackEvidenceSHA256, 7 * 24 * 60 * 60})
	}
	if input.Migration.ModsetFreezeQualified {
		result = append(result, qualificationEvidenceSubject{ModsetFreezeSubject, id, input.Migration.ModsetFreezeEvidenceSHA256, 7 * 24 * 60 * 60})
	}
	if input.Migration.CleanupEvidenceComplete {
		result = append(result, qualificationEvidenceSubject{CleanupCompletionSubject, id, input.Migration.CleanupEvidenceSHA256, 7 * 24 * 60 * 60})
	}
	return result
}

func validateSealedQualificationPolicy(policy QualificationEvidenceTrustPolicy) error {
	sealed, err := SealQualificationEvidenceTrustPolicy(policy)
	if err != nil {
		return err
	}
	if policy.TrustRootSHA256 != sealed.TrustRootSHA256 || !slices.Equal(policy.TrustedProducerSHA256, sealed.TrustedProducerSHA256) ||
		!slices.Equal(policy.TrustedReviewerSHA256, sealed.TrustedReviewerSHA256) || policy.PolicySHA256 != sealed.PolicySHA256 || !validSHA256(policy.PolicySHA256) {
		return fmt.Errorf("qualification trust policy is not canonical or its identity drifted")
	}
	return nil
}

func canonicalQualificationSHASet(values []string) ([]string, error) {
	result := make([]string, len(values))
	for index, value := range values {
		var ok bool
		result[index], ok = canonicalQualificationSHA(value)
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

func canonicalQualificationSHA(value string) (string, bool) {
	value = strings.ToUpper(value)
	return value, validSHA256(value)
}

func qualificationEvidenceTrustBindingIdentity(binding QualificationEvidenceTrustBinding) string {
	binding.BindingSHA256 = ""
	return hashQualificationTrustValue(binding)
}

func hashQualificationTrustValue(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
