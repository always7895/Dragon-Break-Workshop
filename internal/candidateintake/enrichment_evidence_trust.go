package candidateintake

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"slices"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/nexusdiscovery"
)

const (
	CandidateEnrichmentEvidenceTrustPolicySchemaVersion        = "modops.post-event181-candidate-enrichment-evidence-trust-policy.v1"
	CandidateEnrichmentEvidenceTrustBindingSchemaVersion       = "modops.post-event181-candidate-enrichment-evidence-trust-binding.v1"
	CandidateEnrichmentClaimSubject                            = "CANDIDATE_ENRICHMENT_CLAIM_SET"
	maxCandidateEnrichmentTrustTTLSeconds                int64 = 31536000
)

type CandidateEnrichmentEvidenceTrustPolicy struct {
	SchemaVersion         string   `json:"schema_version"`
	TrustRootSHA256       string   `json:"trust_root_sha256"`
	TrustedProducerSHA256 []string `json:"trusted_producer_sha256"`
	TrustedReviewerSHA256 []string `json:"trusted_reviewer_sha256"`
	MaximumTTLSeconds     int64    `json:"maximum_ttl_seconds"`
	PolicySHA256          string   `json:"policy_sha256"`
}

type CandidateEnrichmentEvidenceAttestation struct {
	SubjectType       string `json:"subject_type"`
	GameScopedID      int64  `json:"game_scoped_id"`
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

type CandidateEnrichmentEvidenceTrustBinding struct {
	SchemaVersion                 string                                   `json:"schema_version"`
	DiscoverySHA256               string                                   `json:"discovery_sha256"`
	EnrichmentSetSHA256           string                                   `json:"enrichment_set_sha256"`
	PromotionResultSHA256         string                                   `json:"promotion_result_sha256"`
	EvaluationUnix                int64                                    `json:"evaluation_unix"`
	Policy                        CandidateEnrichmentEvidenceTrustPolicy   `json:"policy"`
	Attestations                  []CandidateEnrichmentEvidenceAttestation `json:"attestations"`
	DevelopmentOnly               bool                                     `json:"development_only"`
	ProposalOnly                  bool                                     `json:"proposal_only"`
	ReadOnly                      bool                                     `json:"read_only"`
	ProviderCallsAuthorized       bool                                     `json:"provider_calls_authorized"`
	DownloadAuthorized            bool                                     `json:"download_authorized"`
	RuntimeActionAuthorized       bool                                     `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized      bool                                     `json:"runtime_capture_authorized"`
	GameOrMO2AccessAuthorized     bool                                     `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized  bool                                     `json:"filesystem_mutation_authorized"`
	CapacityConsumptionAuthorized bool                                     `json:"capacity_consumption_authorized"`
	BindingSHA256                 string                                   `json:"binding_sha256"`
}

type candidateEnrichmentTrustSubject struct {
	GameScopedID int64
	ClaimSHA256  string
}

func SealCandidateEnrichmentEvidenceTrustPolicy(policy CandidateEnrichmentEvidenceTrustPolicy) (CandidateEnrichmentEvidenceTrustPolicy, error) {
	if policy.SchemaVersion != CandidateEnrichmentEvidenceTrustPolicySchemaVersion {
		return CandidateEnrichmentEvidenceTrustPolicy{}, fmt.Errorf("unexpected candidate enrichment trust policy schema %q", policy.SchemaVersion)
	}
	root, ok := canonicalCandidateEnrichmentTrustSHA(policy.TrustRootSHA256)
	if !ok {
		return CandidateEnrichmentEvidenceTrustPolicy{}, fmt.Errorf("trust root identity is malformed")
	}
	producers, err := canonicalCandidateEnrichmentTrustSHASet(policy.TrustedProducerSHA256)
	if err != nil {
		return CandidateEnrichmentEvidenceTrustPolicy{}, fmt.Errorf("trusted producers: %w", err)
	}
	reviewers, err := canonicalCandidateEnrichmentTrustSHASet(policy.TrustedReviewerSHA256)
	if err != nil {
		return CandidateEnrichmentEvidenceTrustPolicy{}, fmt.Errorf("trusted reviewers: %w", err)
	}
	if len(producers) == 0 || len(reviewers) == 0 || len(producers) > 32 || len(reviewers) > 32 || policy.MaximumTTLSeconds <= 0 || policy.MaximumTTLSeconds > maxCandidateEnrichmentTrustTTLSeconds {
		return CandidateEnrichmentEvidenceTrustPolicy{}, fmt.Errorf("trusted identity or TTL cardinality is invalid")
	}
	seen := map[string]struct{}{root: {}}
	for _, identity := range append(append([]string(nil), producers...), reviewers...) {
		if _, exists := seen[identity]; exists {
			return CandidateEnrichmentEvidenceTrustPolicy{}, fmt.Errorf("trust-root, producer, and reviewer identities must be independent")
		}
		seen[identity] = struct{}{}
	}
	sealed := CandidateEnrichmentEvidenceTrustPolicy{SchemaVersion: policy.SchemaVersion, TrustRootSHA256: root, TrustedProducerSHA256: producers, TrustedReviewerSHA256: reviewers, MaximumTTLSeconds: policy.MaximumTTLSeconds}
	sealed.PolicySHA256 = hashCandidateEnrichmentTrustValue(sealed)
	return sealed, nil
}

func SealCandidateEnrichmentEvidenceAttestation(policy CandidateEnrichmentEvidenceTrustPolicy, attestation CandidateEnrichmentEvidenceAttestation) (CandidateEnrichmentEvidenceAttestation, error) {
	if err := validateSealedCandidateEnrichmentEvidenceTrustPolicy(policy); err != nil {
		return CandidateEnrichmentEvidenceAttestation{}, err
	}
	claim, ok := canonicalCandidateEnrichmentTrustSHA(attestation.ClaimSHA256)
	if !ok {
		return CandidateEnrichmentEvidenceAttestation{}, fmt.Errorf("candidate enrichment claim identity is malformed")
	}
	producer, ok := canonicalCandidateEnrichmentTrustSHA(attestation.ProducerSHA256)
	if !ok {
		return CandidateEnrichmentEvidenceAttestation{}, fmt.Errorf("producer identity is malformed")
	}
	reviewer, ok := canonicalCandidateEnrichmentTrustSHA(attestation.ReviewerSHA256)
	if !ok {
		return CandidateEnrichmentEvidenceAttestation{}, fmt.Errorf("reviewer identity is malformed")
	}
	sealed := CandidateEnrichmentEvidenceAttestation{SubjectType: attestation.SubjectType, GameScopedID: attestation.GameScopedID, ClaimSHA256: claim, PolicySHA256: policy.PolicySHA256, ProducerSHA256: producer, ReviewerSHA256: reviewer, CompletedUnix: attestation.CompletedUnix, ReviewedUnix: attestation.ReviewedUnix, ExpiresUnix: attestation.ExpiresUnix, IndependentReview: attestation.IndependentReview}
	sealed.AttestationSHA256 = hashCandidateEnrichmentTrustValue(sealed)
	return sealed, nil
}

func BuildCandidateEnrichmentEvidenceTrustBinding(discovery nexusdiscovery.Discovery, enrichmentSet EnrichmentSet, result Result, evaluationUnix int64, policy CandidateEnrichmentEvidenceTrustPolicy, attestations []CandidateEnrichmentEvidenceAttestation) (CandidateEnrichmentEvidenceTrustBinding, error) {
	if evaluationUnix <= 0 {
		return CandidateEnrichmentEvidenceTrustBinding{}, fmt.Errorf("evaluation_unix must be positive")
	}
	expected, err := Promote(discovery, enrichmentSet)
	if err != nil {
		return CandidateEnrichmentEvidenceTrustBinding{}, err
	}
	if !reflect.DeepEqual(result, expected) || !expected.CatalogReady || len(expected.Rejected) != 0 {
		return CandidateEnrichmentEvidenceTrustBinding{}, fmt.Errorf("promotion result is not the exact catalog-ready deterministic result")
	}
	if err := validateSealedCandidateEnrichmentEvidenceTrustPolicy(policy); err != nil {
		return CandidateEnrichmentEvidenceTrustBinding{}, err
	}
	subjects := candidateEnrichmentTrustSubjects(enrichmentSet)
	if len(subjects) == 0 || len(attestations) != len(subjects) {
		return CandidateEnrichmentEvidenceTrustBinding{}, fmt.Errorf("candidate enrichment attestation coverage is not exact")
	}
	bound := append([]CandidateEnrichmentEvidenceAttestation(nil), attestations...)
	for index, subject := range subjects {
		attestation := bound[index]
		if attestation.SubjectType != CandidateEnrichmentClaimSubject || attestation.GameScopedID != subject.GameScopedID || attestation.ClaimSHA256 != subject.ClaimSHA256 {
			return CandidateEnrichmentEvidenceTrustBinding{}, fmt.Errorf("candidate enrichment attestation %d subject or claim binding drifted", index)
		}
		if attestation.PolicySHA256 != policy.PolicySHA256 || !attestation.IndependentReview || attestation.ProducerSHA256 == attestation.ReviewerSHA256 || !slices.Contains(policy.TrustedProducerSHA256, attestation.ProducerSHA256) || !slices.Contains(policy.TrustedReviewerSHA256, attestation.ReviewerSHA256) {
			return CandidateEnrichmentEvidenceTrustBinding{}, fmt.Errorf("candidate enrichment attestation %d trust or independence is invalid", index)
		}
		if attestation.CompletedUnix <= 0 || attestation.CompletedUnix > attestation.ReviewedUnix || attestation.ReviewedUnix > evaluationUnix || attestation.ExpiresUnix <= evaluationUnix || attestation.ExpiresUnix <= attestation.ReviewedUnix || attestation.ExpiresUnix-attestation.ReviewedUnix > policy.MaximumTTLSeconds {
			return CandidateEnrichmentEvidenceTrustBinding{}, fmt.Errorf("candidate enrichment attestation %d chronology or freshness is invalid", index)
		}
		identity := attestation
		identity.AttestationSHA256 = ""
		if !validCandidateEnrichmentTrustSHA(attestation.AttestationSHA256) || attestation.AttestationSHA256 != hashCandidateEnrichmentTrustValue(identity) {
			return CandidateEnrichmentEvidenceTrustBinding{}, fmt.Errorf("candidate enrichment attestation %d identity drifted", index)
		}
	}
	binding := CandidateEnrichmentEvidenceTrustBinding{SchemaVersion: CandidateEnrichmentEvidenceTrustBindingSchemaVersion, DiscoverySHA256: candidateEnrichmentDiscoveryIdentity(discovery), EnrichmentSetSHA256: candidateEnrichmentSetIdentity(enrichmentSet), PromotionResultSHA256: hashCandidateEnrichmentTrustValue(result), EvaluationUnix: evaluationUnix, Policy: policy, Attestations: bound, DevelopmentOnly: true, ProposalOnly: true, ReadOnly: true}
	binding.BindingSHA256 = candidateEnrichmentEvidenceTrustBindingIdentity(binding)
	return binding, nil
}

func ValidateCandidateEnrichmentEvidenceTrustBinding(binding CandidateEnrichmentEvidenceTrustBinding, discovery nexusdiscovery.Discovery, enrichmentSet EnrichmentSet, result Result, evaluationUnix int64) error {
	expected, err := BuildCandidateEnrichmentEvidenceTrustBinding(discovery, enrichmentSet, result, evaluationUnix, binding.Policy, binding.Attestations)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(binding, expected) || !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly || binding.ProviderCallsAuthorized || binding.DownloadAuthorized || binding.RuntimeActionAuthorized || binding.RuntimeCaptureAuthorized || binding.GameOrMO2AccessAuthorized || binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized || !validCandidateEnrichmentTrustSHA(binding.BindingSHA256) {
		return fmt.Errorf("candidate enrichment trust binding identity or safety boundary drifted")
	}
	return nil
}

func candidateEnrichmentTrustSubjects(set EnrichmentSet) []candidateEnrichmentTrustSubject {
	records := canonicalCandidateEnrichmentRecords(set.Records)
	result := make([]candidateEnrichmentTrustSubject, 0, len(records))
	for _, record := range records {
		result = append(result, candidateEnrichmentTrustSubject{GameScopedID: record.GameScopedID, ClaimSHA256: hashCandidateEnrichmentTrustValue(record)})
	}
	return result
}

func candidateEnrichmentDiscoveryIdentity(discovery nexusdiscovery.Discovery) string {
	copy := discovery
	copy.Mods = append([]nexusdiscovery.Mod(nil), discovery.Mods...)
	sort.Slice(copy.Mods, func(i, j int) bool { return copy.Mods[i].GameScopedID < copy.Mods[j].GameScopedID })
	return hashCandidateEnrichmentTrustValue(copy)
}

func candidateEnrichmentSetIdentity(set EnrichmentSet) string {
	copy := set
	copy.Records = canonicalCandidateEnrichmentRecords(set.Records)
	return hashCandidateEnrichmentTrustValue(copy)
}

func canonicalCandidateEnrichmentRecords(records []Enrichment) []Enrichment {
	result := append([]Enrichment(nil), records...)
	for index := range result {
		result[index].Dependencies = append([]int64(nil), result[index].Dependencies...)
		result[index].Conflicts = append([]int64(nil), result[index].Conflicts...)
		sort.Slice(result[index].Dependencies, func(i, j int) bool { return result[index].Dependencies[i] < result[index].Dependencies[j] })
		sort.Slice(result[index].Conflicts, func(i, j int) bool { return result[index].Conflicts[i] < result[index].Conflicts[j] })
	}
	sort.Slice(result, func(i, j int) bool { return result[i].GameScopedID < result[j].GameScopedID })
	return result
}

func validateSealedCandidateEnrichmentEvidenceTrustPolicy(policy CandidateEnrichmentEvidenceTrustPolicy) error {
	sealed, err := SealCandidateEnrichmentEvidenceTrustPolicy(policy)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(policy, sealed) || !validCandidateEnrichmentTrustSHA(policy.PolicySHA256) {
		return fmt.Errorf("candidate enrichment trust policy is not canonically sealed")
	}
	return nil
}

func canonicalCandidateEnrichmentTrustSHASet(values []string) ([]string, error) {
	result := make([]string, len(values))
	for index, value := range values {
		canonical, ok := canonicalCandidateEnrichmentTrustSHA(value)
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

func canonicalCandidateEnrichmentTrustSHA(value string) (string, bool) {
	if strings.TrimSpace(value) != value {
		return "", false
	}
	value = strings.ToUpper(value)
	return value, validCandidateEnrichmentTrustSHA(value)
}

func validCandidateEnrichmentTrustSHA(value string) bool {
	if len(value) != 64 || value != strings.ToUpper(value) {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func candidateEnrichmentEvidenceTrustBindingIdentity(binding CandidateEnrichmentEvidenceTrustBinding) string {
	binding.BindingSHA256 = ""
	return hashCandidateEnrichmentTrustValue(binding)
}

func hashCandidateEnrichmentTrustValue(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
