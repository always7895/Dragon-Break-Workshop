package modlistplanner

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"slices"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/hardwareprofile"
)

const (
	AdaptiveAdmissionEvidenceTrustPolicySchemaVersion  = "modops.post-event181-adaptive-admission-evidence-trust-policy.v1"
	AdaptiveAdmissionEvidenceTrustBindingSchemaVersion = "modops.post-event181-adaptive-admission-evidence-trust-binding.v1"

	AdaptiveAdmissionClaimSubject            = "ADAPTIVE_ADMISSION_CLAIM_SET"
	AdaptiveMaintenanceEvidenceSubject       = "ADAPTIVE_MAINTENANCE_EVIDENCE"
	maxAdaptiveTrustTTLSeconds         int64 = 31536000
)

type AdaptiveAdmissionEvidenceTrustPolicy struct {
	SchemaVersion         string   `json:"schema_version"`
	TrustRootSHA256       string   `json:"trust_root_sha256"`
	TrustedProducerSHA256 []string `json:"trusted_producer_sha256"`
	TrustedReviewerSHA256 []string `json:"trusted_reviewer_sha256"`
	MaximumTTLSeconds     int64    `json:"maximum_ttl_seconds"`
	PolicySHA256          string   `json:"policy_sha256"`
}

type AdaptiveAdmissionEvidenceAttestation struct {
	SubjectType       string `json:"subject_type"`
	CandidateID       string `json:"candidate_id"`
	ClaimSHA256       string `json:"claim_sha256"`
	PolicySHA256      string `json:"policy_sha256"`
	ProducerSHA256    string `json:"producer_sha256"`
	ReviewerSHA256    string `json:"reviewer_sha256"`
	CompletedUnix     int64  `json:"completed_unix"`
	ReviewedUnix      int64  `json:"reviewed_unix"`
	ExpiresUnix       int64  `json:"expires_unix"`
	IndependentReview bool   `json:"independent_review"`
	AttestationSHA256 string `json:"attestation_sha256"`
}

type AdaptiveAdmissionEvidenceTrustBinding struct {
	SchemaVersion                 string                                 `json:"schema_version"`
	ProposalSHA256                string                                 `json:"proposal_sha256"`
	SemanticInputSHA256           string                                 `json:"semantic_input_sha256"`
	AdaptiveEvidenceSetSHA256     string                                 `json:"adaptive_evidence_set_sha256"`
	EvaluationUnix                int64                                  `json:"evaluation_unix"`
	Policy                        AdaptiveAdmissionEvidenceTrustPolicy   `json:"policy"`
	Attestations                  []AdaptiveAdmissionEvidenceAttestation `json:"attestations"`
	DevelopmentOnly               bool                                   `json:"development_only"`
	ProposalOnly                  bool                                   `json:"proposal_only"`
	ReadOnly                      bool                                   `json:"read_only"`
	RuntimeActionAuthorized       bool                                   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized      bool                                   `json:"runtime_capture_authorized"`
	GameOrMO2AccessAuthorized     bool                                   `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized  bool                                   `json:"filesystem_mutation_authorized"`
	CapacityConsumptionAuthorized bool                                   `json:"capacity_consumption_authorized"`
	BindingSHA256                 string                                 `json:"binding_sha256"`
}

type adaptiveAdmissionTrustSubject struct {
	SubjectType string
	CandidateID string
	ClaimSHA256 string
}

func SealAdaptiveAdmissionEvidenceTrustPolicy(policy AdaptiveAdmissionEvidenceTrustPolicy) (AdaptiveAdmissionEvidenceTrustPolicy, error) {
	if policy.SchemaVersion != AdaptiveAdmissionEvidenceTrustPolicySchemaVersion {
		return AdaptiveAdmissionEvidenceTrustPolicy{}, fmt.Errorf("unexpected adaptive admission trust policy schema %q", policy.SchemaVersion)
	}
	root, ok := canonicalAdaptiveTrustSHA(policy.TrustRootSHA256)
	if !ok {
		return AdaptiveAdmissionEvidenceTrustPolicy{}, fmt.Errorf("trust root identity is malformed")
	}
	producers, err := canonicalAdaptiveTrustSHASet(policy.TrustedProducerSHA256)
	if err != nil {
		return AdaptiveAdmissionEvidenceTrustPolicy{}, fmt.Errorf("trusted producers: %w", err)
	}
	reviewers, err := canonicalAdaptiveTrustSHASet(policy.TrustedReviewerSHA256)
	if err != nil {
		return AdaptiveAdmissionEvidenceTrustPolicy{}, fmt.Errorf("trusted reviewers: %w", err)
	}
	if len(producers) == 0 || len(reviewers) == 0 || len(producers) > 32 || len(reviewers) > 32 || policy.MaximumTTLSeconds <= 0 || policy.MaximumTTLSeconds > maxAdaptiveTrustTTLSeconds {
		return AdaptiveAdmissionEvidenceTrustPolicy{}, fmt.Errorf("trusted identity or TTL cardinality is invalid")
	}
	seen := map[string]struct{}{root: {}}
	for _, identity := range append(append([]string(nil), producers...), reviewers...) {
		if _, exists := seen[identity]; exists {
			return AdaptiveAdmissionEvidenceTrustPolicy{}, fmt.Errorf("trust-root, producer, and reviewer identities must be independent")
		}
		seen[identity] = struct{}{}
	}
	sealed := AdaptiveAdmissionEvidenceTrustPolicy{SchemaVersion: policy.SchemaVersion, TrustRootSHA256: root, TrustedProducerSHA256: producers, TrustedReviewerSHA256: reviewers, MaximumTTLSeconds: policy.MaximumTTLSeconds}
	sealed.PolicySHA256 = hashAdaptiveAdmissionTrustValue(sealed)
	return sealed, nil
}

func SealAdaptiveAdmissionEvidenceAttestation(policy AdaptiveAdmissionEvidenceTrustPolicy, attestation AdaptiveAdmissionEvidenceAttestation) (AdaptiveAdmissionEvidenceAttestation, error) {
	if err := validateSealedAdaptiveAdmissionEvidenceTrustPolicy(policy); err != nil {
		return AdaptiveAdmissionEvidenceAttestation{}, err
	}
	claim, ok := canonicalAdaptiveTrustSHA(attestation.ClaimSHA256)
	if !ok {
		return AdaptiveAdmissionEvidenceAttestation{}, fmt.Errorf("adaptive admission claim identity is malformed")
	}
	producer, ok := canonicalAdaptiveTrustSHA(attestation.ProducerSHA256)
	if !ok {
		return AdaptiveAdmissionEvidenceAttestation{}, fmt.Errorf("producer identity is malformed")
	}
	reviewer, ok := canonicalAdaptiveTrustSHA(attestation.ReviewerSHA256)
	if !ok {
		return AdaptiveAdmissionEvidenceAttestation{}, fmt.Errorf("reviewer identity is malformed")
	}
	sealed := AdaptiveAdmissionEvidenceAttestation{SubjectType: attestation.SubjectType, CandidateID: attestation.CandidateID, ClaimSHA256: claim, PolicySHA256: policy.PolicySHA256, ProducerSHA256: producer, ReviewerSHA256: reviewer, CompletedUnix: attestation.CompletedUnix, ReviewedUnix: attestation.ReviewedUnix, ExpiresUnix: attestation.ExpiresUnix, IndependentReview: attestation.IndependentReview}
	sealed.AttestationSHA256 = hashAdaptiveAdmissionTrustValue(sealed)
	return sealed, nil
}

func BuildAdaptiveAdmissionEvidenceTrustBinding(profile hardwareprofile.Profile, catalog Catalog, request AdaptiveRequest, evidence []AdaptiveEvidence, proposal AdaptiveProposal, evaluationUnix int64, policy AdaptiveAdmissionEvidenceTrustPolicy, attestations []AdaptiveAdmissionEvidenceAttestation) (AdaptiveAdmissionEvidenceTrustBinding, error) {
	if evaluationUnix <= 0 {
		return AdaptiveAdmissionEvidenceTrustBinding{}, fmt.Errorf("evaluation_unix must be positive")
	}
	expectedProposal, err := PlanAdaptive(profile, catalog, request, evidence)
	if err != nil {
		return AdaptiveAdmissionEvidenceTrustBinding{}, err
	}
	if !reflect.DeepEqual(proposal, expectedProposal) || proposal.ProposalSHA256 != adaptiveProposalIdentity(proposal) {
		return AdaptiveAdmissionEvidenceTrustBinding{}, fmt.Errorf("adaptive proposal is not the exact deterministic result")
	}
	candidates, err := validateCatalog(catalog)
	if err != nil {
		return AdaptiveAdmissionEvidenceTrustBinding{}, err
	}
	candidates = normalizeAdaptiveCandidates(candidates)
	evidenceByID, err := validateAdaptiveEvidence(candidates, evidence)
	if err != nil {
		return AdaptiveAdmissionEvidenceTrustBinding{}, err
	}
	if err := validateSealedAdaptiveAdmissionEvidenceTrustPolicy(policy); err != nil {
		return AdaptiveAdmissionEvidenceTrustBinding{}, err
	}
	subjects := adaptiveAdmissionTrustSubjects(evidenceByID)
	if len(attestations) != len(subjects) {
		return AdaptiveAdmissionEvidenceTrustBinding{}, fmt.Errorf("adaptive admission attestation coverage is not exact")
	}
	bound := append([]AdaptiveAdmissionEvidenceAttestation(nil), attestations...)
	for index, subject := range subjects {
		attestation := bound[index]
		if attestation.SubjectType != subject.SubjectType || attestation.CandidateID != subject.CandidateID || attestation.ClaimSHA256 != subject.ClaimSHA256 {
			return AdaptiveAdmissionEvidenceTrustBinding{}, fmt.Errorf("adaptive admission attestation %d subject or claim binding drifted", index)
		}
		if attestation.PolicySHA256 != policy.PolicySHA256 || !attestation.IndependentReview || attestation.ProducerSHA256 == attestation.ReviewerSHA256 || !slices.Contains(policy.TrustedProducerSHA256, attestation.ProducerSHA256) || !slices.Contains(policy.TrustedReviewerSHA256, attestation.ReviewerSHA256) {
			return AdaptiveAdmissionEvidenceTrustBinding{}, fmt.Errorf("adaptive admission attestation %d trust or independence is invalid", index)
		}
		if attestation.CompletedUnix <= 0 || attestation.CompletedUnix > attestation.ReviewedUnix || attestation.ReviewedUnix > evaluationUnix || attestation.ExpiresUnix <= evaluationUnix || attestation.ExpiresUnix <= attestation.ReviewedUnix || attestation.ExpiresUnix-attestation.ReviewedUnix > policy.MaximumTTLSeconds {
			return AdaptiveAdmissionEvidenceTrustBinding{}, fmt.Errorf("adaptive admission attestation %d chronology or freshness is invalid", index)
		}
		identity := attestation
		identity.AttestationSHA256 = ""
		if !validUpperSHA256(attestation.AttestationSHA256) || attestation.AttestationSHA256 != hashAdaptiveAdmissionTrustValue(identity) {
			return AdaptiveAdmissionEvidenceTrustBinding{}, fmt.Errorf("adaptive admission attestation %d identity drifted", index)
		}
	}
	binding := AdaptiveAdmissionEvidenceTrustBinding{SchemaVersion: AdaptiveAdmissionEvidenceTrustBindingSchemaVersion, ProposalSHA256: proposal.ProposalSHA256, SemanticInputSHA256: proposal.SemanticInputSHA256, AdaptiveEvidenceSetSHA256: adaptiveAdmissionEvidenceSetIdentity(evidenceByID), EvaluationUnix: evaluationUnix, Policy: policy, Attestations: bound, DevelopmentOnly: true, ProposalOnly: true, ReadOnly: true}
	binding.BindingSHA256 = adaptiveAdmissionEvidenceTrustBindingIdentity(binding)
	return binding, nil
}

func ValidateAdaptiveAdmissionEvidenceTrustBinding(binding AdaptiveAdmissionEvidenceTrustBinding, profile hardwareprofile.Profile, catalog Catalog, request AdaptiveRequest, evidence []AdaptiveEvidence, proposal AdaptiveProposal, evaluationUnix int64) error {
	expected, err := BuildAdaptiveAdmissionEvidenceTrustBinding(profile, catalog, request, evidence, proposal, evaluationUnix, binding.Policy, binding.Attestations)
	if err != nil {
		return err
	}
	if binding.SchemaVersion != expected.SchemaVersion || binding.ProposalSHA256 != expected.ProposalSHA256 || binding.SemanticInputSHA256 != expected.SemanticInputSHA256 || binding.AdaptiveEvidenceSetSHA256 != expected.AdaptiveEvidenceSetSHA256 || binding.EvaluationUnix != expected.EvaluationUnix || !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly || binding.RuntimeActionAuthorized || binding.RuntimeCaptureAuthorized || binding.GameOrMO2AccessAuthorized || binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized || !validUpperSHA256(binding.BindingSHA256) || binding.BindingSHA256 != expected.BindingSHA256 {
		return fmt.Errorf("adaptive admission trust binding identity or safety boundary drifted")
	}
	return nil
}

func adaptiveAdmissionTrustSubjects(evidence map[string]AdaptiveEvidence) []adaptiveAdmissionTrustSubject {
	ids := make([]string, 0, len(evidence))
	for id := range evidence {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	result := make([]adaptiveAdmissionTrustSubject, 0, len(ids)*2)
	for _, id := range ids {
		item := evidence[id]
		result = append(result, adaptiveAdmissionTrustSubject{AdaptiveAdmissionClaimSubject, id, hashAdaptiveAdmissionTrustValue(item)}, adaptiveAdmissionTrustSubject{AdaptiveMaintenanceEvidenceSubject, id, item.MaintenanceEvidenceSHA256})
	}
	return result
}

func validateSealedAdaptiveAdmissionEvidenceTrustPolicy(policy AdaptiveAdmissionEvidenceTrustPolicy) error {
	sealed, err := SealAdaptiveAdmissionEvidenceTrustPolicy(policy)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(policy, sealed) || !validUpperSHA256(policy.PolicySHA256) {
		return fmt.Errorf("adaptive admission trust policy is not canonically sealed")
	}
	return nil
}

func canonicalAdaptiveTrustSHASet(values []string) ([]string, error) {
	result := make([]string, len(values))
	for index, value := range values {
		canonical, ok := canonicalAdaptiveTrustSHA(value)
		if !ok {
			return nil, fmt.Errorf("identity %d is malformed", index)
		}
		result[index] = canonical
	}
	sort.Strings(result)
	for index := 1; index < len(result); index++ {
		if result[index-1] == result[index] {
			return nil, fmt.Errorf("duplicate trusted identity")
		}
	}
	return result, nil
}

func canonicalAdaptiveTrustSHA(value string) (string, bool) {
	if strings.TrimSpace(value) != value {
		return "", false
	}
	value = strings.ToUpper(value)
	return value, validUpperSHA256(value)
}

func adaptiveAdmissionEvidenceSetIdentity(evidence map[string]AdaptiveEvidence) string {
	ordered := make([]AdaptiveEvidence, 0, len(evidence))
	for _, subject := range adaptiveAdmissionTrustSubjects(evidence) {
		if subject.SubjectType == AdaptiveAdmissionClaimSubject {
			ordered = append(ordered, evidence[subject.CandidateID])
		}
	}
	return hashAdaptiveAdmissionTrustValue(ordered)
}

func adaptiveAdmissionEvidenceTrustBindingIdentity(binding AdaptiveAdmissionEvidenceTrustBinding) string {
	binding.BindingSHA256 = ""
	return hashAdaptiveAdmissionTrustValue(binding)
}

func hashAdaptiveAdmissionTrustValue(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
