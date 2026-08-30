package acquisitionmanifest

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"slices"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/jsonx"
)

const (
	AcquisitionFileSelectionEvidenceTrustPolicySchemaVersion        = "modops.post-event181-acquisition-file-selection-evidence-trust-policy.v1"
	AcquisitionFileSelectionEvidenceTrustBindingSchemaVersion       = "modops.post-event181-acquisition-file-selection-evidence-trust-binding.v1"
	AcquisitionFileSelectionClaimSubject                            = "ACQUISITION_FILE_SELECTION_CLAIM"
	maxAcquisitionFileSelectionTrustTTLSeconds                int64 = 31536000
)

type AcquisitionFileSelectionEvidenceTrustPolicy struct {
	SchemaVersion         string   `json:"schema_version"`
	TrustRootSHA256       string   `json:"trust_root_sha256"`
	TrustedProducerSHA256 []string `json:"trusted_producer_sha256"`
	TrustedReviewerSHA256 []string `json:"trusted_reviewer_sha256"`
	MaximumTTLSeconds     int64    `json:"maximum_ttl_seconds"`
	PolicySHA256          string   `json:"policy_sha256"`
}

type AcquisitionFileSelectionEvidenceAttestation struct {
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

type AcquisitionFileSelectionEvidenceTrustBinding struct {
	SchemaVersion                 string                                        `json:"schema_version"`
	ProposalDocumentSHA256        string                                        `json:"proposal_document_sha256"`
	SelectionDocumentSHA256       string                                        `json:"selection_document_sha256"`
	AcquisitionManifestSHA256     string                                        `json:"acquisition_manifest_sha256"`
	EvaluationUnix                int64                                         `json:"evaluation_unix"`
	Policy                        AcquisitionFileSelectionEvidenceTrustPolicy   `json:"policy"`
	Attestations                  []AcquisitionFileSelectionEvidenceAttestation `json:"attestations"`
	DevelopmentOnly               bool                                          `json:"development_only"`
	ProposalOnly                  bool                                          `json:"proposal_only"`
	ReadOnly                      bool                                          `json:"read_only"`
	ProviderCallsAuthorized       bool                                          `json:"provider_calls_authorized"`
	DownloadAuthorized            bool                                          `json:"download_authorized"`
	RuntimeActionAuthorized       bool                                          `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized      bool                                          `json:"runtime_capture_authorized"`
	GameOrMO2AccessAuthorized     bool                                          `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized  bool                                          `json:"filesystem_mutation_authorized"`
	CapacityConsumptionAuthorized bool                                          `json:"capacity_consumption_authorized"`
	BindingSHA256                 string                                        `json:"binding_sha256"`
}

type acquisitionFileSelectionTrustSubject struct {
	GameScopedID int64
	ClaimSHA256  string
}

func SealAcquisitionFileSelectionEvidenceTrustPolicy(policy AcquisitionFileSelectionEvidenceTrustPolicy) (AcquisitionFileSelectionEvidenceTrustPolicy, error) {
	if policy.SchemaVersion != AcquisitionFileSelectionEvidenceTrustPolicySchemaVersion {
		return AcquisitionFileSelectionEvidenceTrustPolicy{}, fmt.Errorf("unexpected acquisition file selection trust policy schema %q", policy.SchemaVersion)
	}
	root, ok := canonicalAcquisitionSelectionTrustSHA(policy.TrustRootSHA256)
	if !ok {
		return AcquisitionFileSelectionEvidenceTrustPolicy{}, fmt.Errorf("trust root identity is malformed")
	}
	producers, err := canonicalAcquisitionSelectionTrustSHASet(policy.TrustedProducerSHA256)
	if err != nil {
		return AcquisitionFileSelectionEvidenceTrustPolicy{}, fmt.Errorf("trusted producers: %w", err)
	}
	reviewers, err := canonicalAcquisitionSelectionTrustSHASet(policy.TrustedReviewerSHA256)
	if err != nil {
		return AcquisitionFileSelectionEvidenceTrustPolicy{}, fmt.Errorf("trusted reviewers: %w", err)
	}
	if len(producers) == 0 || len(reviewers) == 0 || len(producers) > 32 || len(reviewers) > 32 || policy.MaximumTTLSeconds <= 0 || policy.MaximumTTLSeconds > maxAcquisitionFileSelectionTrustTTLSeconds {
		return AcquisitionFileSelectionEvidenceTrustPolicy{}, fmt.Errorf("trusted identity or TTL cardinality is invalid")
	}
	seen := map[string]struct{}{root: {}}
	for _, identity := range append(append([]string(nil), producers...), reviewers...) {
		if _, exists := seen[identity]; exists {
			return AcquisitionFileSelectionEvidenceTrustPolicy{}, fmt.Errorf("trust-root, producer, and reviewer identities must be independent")
		}
		seen[identity] = struct{}{}
	}
	sealed := AcquisitionFileSelectionEvidenceTrustPolicy{SchemaVersion: policy.SchemaVersion, TrustRootSHA256: root, TrustedProducerSHA256: producers, TrustedReviewerSHA256: reviewers, MaximumTTLSeconds: policy.MaximumTTLSeconds}
	sealed.PolicySHA256 = hashAcquisitionFileSelectionTrustValue(sealed)
	return sealed, nil
}

func SealAcquisitionFileSelectionEvidenceAttestation(policy AcquisitionFileSelectionEvidenceTrustPolicy, attestation AcquisitionFileSelectionEvidenceAttestation) (AcquisitionFileSelectionEvidenceAttestation, error) {
	if err := validateSealedAcquisitionFileSelectionEvidenceTrustPolicy(policy); err != nil {
		return AcquisitionFileSelectionEvidenceAttestation{}, err
	}
	claim, ok := canonicalAcquisitionSelectionTrustSHA(attestation.ClaimSHA256)
	if !ok {
		return AcquisitionFileSelectionEvidenceAttestation{}, fmt.Errorf("file selection claim identity is malformed")
	}
	producer, ok := canonicalAcquisitionSelectionTrustSHA(attestation.ProducerSHA256)
	if !ok {
		return AcquisitionFileSelectionEvidenceAttestation{}, fmt.Errorf("producer identity is malformed")
	}
	reviewer, ok := canonicalAcquisitionSelectionTrustSHA(attestation.ReviewerSHA256)
	if !ok {
		return AcquisitionFileSelectionEvidenceAttestation{}, fmt.Errorf("reviewer identity is malformed")
	}
	sealed := AcquisitionFileSelectionEvidenceAttestation{SubjectType: attestation.SubjectType, GameScopedID: attestation.GameScopedID, ClaimSHA256: claim, PolicySHA256: policy.PolicySHA256, ProducerSHA256: producer, ReviewerSHA256: reviewer, CompletedUnix: attestation.CompletedUnix, ReviewedUnix: attestation.ReviewedUnix, ExpiresUnix: attestation.ExpiresUnix, IndependentReview: attestation.IndependentReview}
	sealed.AttestationSHA256 = hashAcquisitionFileSelectionTrustValue(sealed)
	return sealed, nil
}

func BuildAcquisitionFileSelectionEvidenceTrustBinding(proposalBytes, selectionBytes []byte, result Result, evaluationUnix int64, policy AcquisitionFileSelectionEvidenceTrustPolicy, attestations []AcquisitionFileSelectionEvidenceAttestation) (AcquisitionFileSelectionEvidenceTrustBinding, error) {
	if evaluationUnix <= 0 {
		return AcquisitionFileSelectionEvidenceTrustBinding{}, fmt.Errorf("evaluation_unix must be positive")
	}
	if err := jsonx.ValidateUniqueObjectKeys(proposalBytes, true); err != nil {
		return AcquisitionFileSelectionEvidenceTrustBinding{}, fmt.Errorf("proposal JSON ambiguity: %w", err)
	}
	var selections SelectionSet
	if err := jsonx.DecodeOneUnique(selectionBytes, &selections, true, true); err != nil {
		return AcquisitionFileSelectionEvidenceTrustBinding{}, fmt.Errorf("selection JSON ambiguity: %w", err)
	}
	expected, err := Build(proposalBytes, selectionBytes)
	if err != nil {
		return AcquisitionFileSelectionEvidenceTrustBinding{}, err
	}
	if !reflect.DeepEqual(result, expected) {
		return AcquisitionFileSelectionEvidenceTrustBinding{}, fmt.Errorf("acquisition manifest is not the exact deterministic result")
	}
	if err := validateSealedAcquisitionFileSelectionEvidenceTrustPolicy(policy); err != nil {
		return AcquisitionFileSelectionEvidenceTrustBinding{}, err
	}
	subjects := acquisitionFileSelectionTrustSubjects(selections)
	if len(subjects) == 0 || len(attestations) != len(subjects) {
		return AcquisitionFileSelectionEvidenceTrustBinding{}, fmt.Errorf("file selection attestation coverage is not exact")
	}
	bound := append([]AcquisitionFileSelectionEvidenceAttestation(nil), attestations...)
	for index, subject := range subjects {
		attestation := bound[index]
		if attestation.SubjectType != AcquisitionFileSelectionClaimSubject || attestation.GameScopedID != subject.GameScopedID || attestation.ClaimSHA256 != subject.ClaimSHA256 {
			return AcquisitionFileSelectionEvidenceTrustBinding{}, fmt.Errorf("file selection attestation %d subject or claim binding drifted", index)
		}
		if attestation.PolicySHA256 != policy.PolicySHA256 || !attestation.IndependentReview || attestation.ProducerSHA256 == attestation.ReviewerSHA256 || !slices.Contains(policy.TrustedProducerSHA256, attestation.ProducerSHA256) || !slices.Contains(policy.TrustedReviewerSHA256, attestation.ReviewerSHA256) {
			return AcquisitionFileSelectionEvidenceTrustBinding{}, fmt.Errorf("file selection attestation %d trust or independence is invalid", index)
		}
		if attestation.CompletedUnix <= 0 || attestation.CompletedUnix > attestation.ReviewedUnix || attestation.ReviewedUnix > evaluationUnix || attestation.ExpiresUnix <= evaluationUnix || attestation.ExpiresUnix <= attestation.ReviewedUnix || attestation.ExpiresUnix-attestation.ReviewedUnix > policy.MaximumTTLSeconds {
			return AcquisitionFileSelectionEvidenceTrustBinding{}, fmt.Errorf("file selection attestation %d chronology or freshness is invalid", index)
		}
		identity := attestation
		identity.AttestationSHA256 = ""
		if !validAcquisitionSelectionTrustSHA(attestation.AttestationSHA256) || attestation.AttestationSHA256 != hashAcquisitionFileSelectionTrustValue(identity) {
			return AcquisitionFileSelectionEvidenceTrustBinding{}, fmt.Errorf("file selection attestation %d identity drifted", index)
		}
	}
	binding := AcquisitionFileSelectionEvidenceTrustBinding{SchemaVersion: AcquisitionFileSelectionEvidenceTrustBindingSchemaVersion, ProposalDocumentSHA256: sha256AcquisitionSelectionBytes(proposalBytes), SelectionDocumentSHA256: sha256AcquisitionSelectionBytes(selectionBytes), AcquisitionManifestSHA256: hashAcquisitionFileSelectionTrustValue(result), EvaluationUnix: evaluationUnix, Policy: policy, Attestations: bound, DevelopmentOnly: true, ProposalOnly: true, ReadOnly: true}
	binding.BindingSHA256 = acquisitionFileSelectionEvidenceTrustBindingIdentity(binding)
	return binding, nil
}

func ValidateAcquisitionFileSelectionEvidenceTrustBinding(binding AcquisitionFileSelectionEvidenceTrustBinding, proposalBytes, selectionBytes []byte, result Result, evaluationUnix int64) error {
	expected, err := BuildAcquisitionFileSelectionEvidenceTrustBinding(proposalBytes, selectionBytes, result, evaluationUnix, binding.Policy, binding.Attestations)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(binding, expected) || !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly || binding.ProviderCallsAuthorized || binding.DownloadAuthorized || binding.RuntimeActionAuthorized || binding.RuntimeCaptureAuthorized || binding.GameOrMO2AccessAuthorized || binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized || !validAcquisitionSelectionTrustSHA(binding.BindingSHA256) {
		return fmt.Errorf("file selection trust binding identity or safety boundary drifted")
	}
	return nil
}

func acquisitionFileSelectionTrustSubjects(set SelectionSet) []acquisitionFileSelectionTrustSubject {
	records := append([]SelectionRecord(nil), set.Records...)
	sort.Slice(records, func(i, j int) bool { return records[i].GameScopedID < records[j].GameScopedID })
	result := make([]acquisitionFileSelectionTrustSubject, 0, len(records))
	for _, record := range records {
		result = append(result, acquisitionFileSelectionTrustSubject{GameScopedID: record.GameScopedID, ClaimSHA256: hashAcquisitionFileSelectionTrustValue(record)})
	}
	return result
}

func validateSealedAcquisitionFileSelectionEvidenceTrustPolicy(policy AcquisitionFileSelectionEvidenceTrustPolicy) error {
	sealed, err := SealAcquisitionFileSelectionEvidenceTrustPolicy(policy)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(policy, sealed) || !validAcquisitionSelectionTrustSHA(policy.PolicySHA256) {
		return fmt.Errorf("file selection trust policy is not canonically sealed")
	}
	return nil
}

func canonicalAcquisitionSelectionTrustSHASet(values []string) ([]string, error) {
	result := make([]string, len(values))
	for index, value := range values {
		canonical, ok := canonicalAcquisitionSelectionTrustSHA(value)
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

func canonicalAcquisitionSelectionTrustSHA(value string) (string, bool) {
	if strings.TrimSpace(value) != value {
		return "", false
	}
	value = strings.ToUpper(value)
	return value, validAcquisitionSelectionTrustSHA(value)
}

func validAcquisitionSelectionTrustSHA(value string) bool {
	if len(value) != 64 || value != strings.ToUpper(value) {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func acquisitionFileSelectionEvidenceTrustBindingIdentity(binding AcquisitionFileSelectionEvidenceTrustBinding) string {
	binding.BindingSHA256 = ""
	return hashAcquisitionFileSelectionTrustValue(binding)
}

func sha256AcquisitionSelectionBytes(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func hashAcquisitionFileSelectionTrustValue(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	return sha256AcquisitionSelectionBytes(raw)
}
