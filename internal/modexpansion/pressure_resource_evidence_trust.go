package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"math"
	"slices"
	"sort"
	"strings"
)

const (
	PressureResourceEvidenceTrustPolicySchemaVersion  = "modops.post-event181-pressure-resource-evidence-trust-policy.v1"
	PressureResourceEvidenceTrustBindingSchemaVersion = "modops.post-event181-pressure-resource-evidence-trust-binding.v1"

	PressureResourceAggregateClaimSubject  = "RESOURCE_AGGREGATE_CLAIM"
	PressureDetailedResourceClaimSubject   = "DETAILED_RESOURCE_CLAIM"
	PressureDetailedResourceReviewSubject  = "DETAILED_RESOURCE_REVIEW_EVIDENCE"
	PressureHardwareClaimSubject           = "HARDWARE_PRESSURE_CLAIM"
	PressureHardwareProfileEvidenceSubject = "HARDWARE_PROFILE_EVIDENCE"
	PressureHardwareReviewEvidenceSubject  = "HARDWARE_REVIEW_EVIDENCE"
	pressureHardwareSubjectID              = "hardware-pressure"
)

type PressureResourceEvidenceTrustPolicy struct {
	SchemaVersion         string   `json:"schema_version"`
	TrustRootSHA256       string   `json:"trust_root_sha256"`
	TrustedProducerSHA256 []string `json:"trusted_producer_sha256"`
	TrustedReviewerSHA256 []string `json:"trusted_reviewer_sha256"`
	PolicySHA256          string   `json:"policy_sha256"`
}

type PressureResourceEvidenceAttestation struct {
	SubjectType       string `json:"subject_type"`
	SubjectID         string `json:"subject_id"`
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

type PressureResourceEvidenceTrustBinding struct {
	SchemaVersion                     string                                `json:"schema_version"`
	PressureBoundExpansionPlanSHA256  string                                `json:"pressure_bound_expansion_plan_sha256"`
	ExpansionSemanticInputSHA256      string                                `json:"expansion_semantic_input_sha256"`
	ResourceEvidenceSetSHA256         string                                `json:"resource_evidence_set_sha256"`
	DetailedResourceEvidenceSetSHA256 string                                `json:"detailed_resource_evidence_set_sha256"`
	HardwarePressureSHA256            string                                `json:"hardware_pressure_sha256"`
	EvaluationUnix                    int64                                 `json:"evaluation_unix"`
	Policy                            PressureResourceEvidenceTrustPolicy   `json:"policy"`
	Attestations                      []PressureResourceEvidenceAttestation `json:"attestations"`
	DevelopmentOnly                   bool                                  `json:"development_only"`
	ProposalOnly                      bool                                  `json:"proposal_only"`
	ReadOnly                          bool                                  `json:"read_only"`
	RuntimeActionAuthorized           bool                                  `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized          bool                                  `json:"runtime_capture_authorized"`
	GameOrMO2AccessAuthorized         bool                                  `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized      bool                                  `json:"filesystem_mutation_authorized"`
	CapacityConsumptionAuthorized     bool                                  `json:"capacity_consumption_authorized"`
	BindingSHA256                     string                                `json:"binding_sha256"`
}

type pressureResourceEvidenceSubject struct {
	SubjectType   string
	SubjectID     string
	ClaimSHA256   string
	CompletedUnix int64
	MaximumExpiry int64
}

// SealPressureResourceEvidenceTrustPolicy canonicalizes identities only. It
// grants no runtime, capture, filesystem, Game/MO2, or capacity authority.
func SealPressureResourceEvidenceTrustPolicy(policy PressureResourceEvidenceTrustPolicy) (PressureResourceEvidenceTrustPolicy, error) {
	if policy.SchemaVersion != PressureResourceEvidenceTrustPolicySchemaVersion {
		return PressureResourceEvidenceTrustPolicy{}, fmt.Errorf("unexpected pressure resource trust policy schema %q", policy.SchemaVersion)
	}
	root, ok := canonicalPressureResourceTrustSHA(policy.TrustRootSHA256)
	if !ok {
		return PressureResourceEvidenceTrustPolicy{}, fmt.Errorf("trust root identity is malformed")
	}
	producers, err := canonicalPressureResourceTrustSHASet(policy.TrustedProducerSHA256)
	if err != nil {
		return PressureResourceEvidenceTrustPolicy{}, fmt.Errorf("trusted producers: %w", err)
	}
	reviewers, err := canonicalPressureResourceTrustSHASet(policy.TrustedReviewerSHA256)
	if err != nil {
		return PressureResourceEvidenceTrustPolicy{}, fmt.Errorf("trusted reviewers: %w", err)
	}
	if len(producers) == 0 || len(reviewers) == 0 || len(producers) > 32 || len(reviewers) > 32 {
		return PressureResourceEvidenceTrustPolicy{}, fmt.Errorf("trusted identity cardinality is invalid")
	}
	seen := map[string]struct{}{root: {}}
	for _, identity := range append(append([]string(nil), producers...), reviewers...) {
		if _, exists := seen[identity]; exists {
			return PressureResourceEvidenceTrustPolicy{}, fmt.Errorf("trust-root, producer, and reviewer identities must be independent")
		}
		seen[identity] = struct{}{}
	}
	sealed := PressureResourceEvidenceTrustPolicy{
		SchemaVersion: policy.SchemaVersion, TrustRootSHA256: root,
		TrustedProducerSHA256: producers, TrustedReviewerSHA256: reviewers,
	}
	sealed.PolicySHA256 = hashPressureResourceTrustValue(sealed)
	return sealed, nil
}

func SealPressureResourceEvidenceAttestation(policy PressureResourceEvidenceTrustPolicy, attestation PressureResourceEvidenceAttestation) (PressureResourceEvidenceAttestation, error) {
	if err := validateSealedPressureResourceEvidenceTrustPolicy(policy); err != nil {
		return PressureResourceEvidenceAttestation{}, err
	}
	claim, ok := canonicalPressureResourceTrustSHA(attestation.ClaimSHA256)
	if !ok {
		return PressureResourceEvidenceAttestation{}, fmt.Errorf("claim identity is malformed")
	}
	producer, ok := canonicalPressureResourceTrustSHA(attestation.ProducerSHA256)
	if !ok {
		return PressureResourceEvidenceAttestation{}, fmt.Errorf("producer identity is malformed")
	}
	reviewer, ok := canonicalPressureResourceTrustSHA(attestation.ReviewerSHA256)
	if !ok {
		return PressureResourceEvidenceAttestation{}, fmt.Errorf("reviewer identity is malformed")
	}
	sealed := PressureResourceEvidenceAttestation{
		SubjectType: attestation.SubjectType, SubjectID: attestation.SubjectID, ClaimSHA256: claim,
		PolicySHA256: policy.PolicySHA256, ProducerSHA256: producer, ReviewerSHA256: reviewer,
		CompletedUnix: attestation.CompletedUnix, ReviewedUnix: attestation.ReviewedUnix,
		ExpiresUnix: attestation.ExpiresUnix, IndependentReview: attestation.IndependentReview,
	}
	sealed.AttestationSHA256 = hashPressureResourceTrustValue(sealed)
	return sealed, nil
}

func BuildPressureResourceEvidenceTrustBinding(plan PressureBoundExpansionPlan, resources []ResourceEvidence, detailed []DetailedResourceEvidence, pressure HardwarePressureEvidence, evaluationUnix int64, policy PressureResourceEvidenceTrustPolicy, attestations []PressureResourceEvidenceAttestation) (PressureResourceEvidenceTrustBinding, error) {
	if err := validatePressurePlanForCanary(plan); err != nil {
		return PressureResourceEvidenceTrustBinding{}, fmt.Errorf("pressure-bound expansion plan: %w", err)
	}
	if evaluationUnix <= 0 {
		return PressureResourceEvidenceTrustBinding{}, fmt.Errorf("evaluation_unix must be positive")
	}
	resourceSetSHA, resourcesByID, err := validatePressureResourceAggregateSet(resources, evaluationUnix)
	if err != nil {
		return PressureResourceEvidenceTrustBinding{}, err
	}
	detailSetSHA, err := validateDetailedResourceEvidenceSet(detailed, resourcesByID, evaluationUnix)
	if err != nil {
		return PressureResourceEvidenceTrustBinding{}, fmt.Errorf("detailed resource evidence: %w", err)
	}
	if detailSetSHA != plan.DetailedResourceEvidenceSetSHA256 {
		return PressureResourceEvidenceTrustBinding{}, fmt.Errorf("detailed resource evidence set is not bound to the pressure plan")
	}
	if err := validatePressureResourceHardwareIdentity(pressure, evaluationUnix); err != nil {
		return PressureResourceEvidenceTrustBinding{}, err
	}
	if pressure.PressureSHA256 != plan.HardwarePressureSHA256 {
		return PressureResourceEvidenceTrustBinding{}, fmt.Errorf("hardware pressure identity is not bound to the pressure plan")
	}
	if err := validateSealedPressureResourceEvidenceTrustPolicy(policy); err != nil {
		return PressureResourceEvidenceTrustBinding{}, err
	}
	expected, err := pressureResourceEvidenceTrustSubjects(resourcesByID, detailed, pressure)
	if err != nil {
		return PressureResourceEvidenceTrustBinding{}, err
	}
	if len(attestations) != len(expected) {
		return PressureResourceEvidenceTrustBinding{}, fmt.Errorf("pressure resource attestation coverage is not exact")
	}
	bound := append([]PressureResourceEvidenceAttestation(nil), attestations...)
	for index, subject := range expected {
		attestation := bound[index]
		if attestation.SubjectType != subject.SubjectType || attestation.SubjectID != subject.SubjectID || attestation.ClaimSHA256 != subject.ClaimSHA256 {
			return PressureResourceEvidenceTrustBinding{}, fmt.Errorf("pressure resource attestation %d subject or claim binding drifted", index)
		}
		if attestation.PolicySHA256 != policy.PolicySHA256 || !attestation.IndependentReview || attestation.ProducerSHA256 == attestation.ReviewerSHA256 ||
			!slices.Contains(policy.TrustedProducerSHA256, attestation.ProducerSHA256) || !slices.Contains(policy.TrustedReviewerSHA256, attestation.ReviewerSHA256) {
			return PressureResourceEvidenceTrustBinding{}, fmt.Errorf("pressure resource attestation %d trust or independence is invalid", index)
		}
		if attestation.CompletedUnix != subject.CompletedUnix || attestation.CompletedUnix > attestation.ReviewedUnix || attestation.ReviewedUnix > evaluationUnix ||
			attestation.ExpiresUnix <= evaluationUnix || attestation.ExpiresUnix <= attestation.ReviewedUnix || attestation.ExpiresUnix > subject.MaximumExpiry {
			return PressureResourceEvidenceTrustBinding{}, fmt.Errorf("pressure resource attestation %d chronology or freshness is invalid", index)
		}
		identity := attestation
		identity.AttestationSHA256 = ""
		if !validUpperSHA256(attestation.AttestationSHA256) || attestation.AttestationSHA256 != hashPressureResourceTrustValue(identity) {
			return PressureResourceEvidenceTrustBinding{}, fmt.Errorf("pressure resource attestation %d identity drifted", index)
		}
	}
	binding := PressureResourceEvidenceTrustBinding{
		SchemaVersion:                     PressureResourceEvidenceTrustBindingSchemaVersion,
		PressureBoundExpansionPlanSHA256:  plan.PlanSHA256,
		ExpansionSemanticInputSHA256:      plan.ExpansionPlan.SemanticInputSHA256,
		ResourceEvidenceSetSHA256:         resourceSetSHA,
		DetailedResourceEvidenceSetSHA256: detailSetSHA,
		HardwarePressureSHA256:            pressure.PressureSHA256,
		EvaluationUnix:                    evaluationUnix, Policy: policy, Attestations: bound,
		DevelopmentOnly: true, ProposalOnly: true, ReadOnly: true,
	}
	binding.BindingSHA256 = pressureResourceEvidenceTrustBindingIdentity(binding)
	return binding, nil
}

func ValidatePressureResourceEvidenceTrustBinding(binding PressureResourceEvidenceTrustBinding, plan PressureBoundExpansionPlan, resources []ResourceEvidence, detailed []DetailedResourceEvidence, pressure HardwarePressureEvidence, evaluationUnix int64) error {
	expected, err := BuildPressureResourceEvidenceTrustBinding(plan, resources, detailed, pressure, evaluationUnix, binding.Policy, binding.Attestations)
	if err != nil {
		return err
	}
	if binding.SchemaVersion != expected.SchemaVersion || binding.PressureBoundExpansionPlanSHA256 != expected.PressureBoundExpansionPlanSHA256 ||
		binding.ExpansionSemanticInputSHA256 != expected.ExpansionSemanticInputSHA256 || binding.ResourceEvidenceSetSHA256 != expected.ResourceEvidenceSetSHA256 ||
		binding.DetailedResourceEvidenceSetSHA256 != expected.DetailedResourceEvidenceSetSHA256 || binding.HardwarePressureSHA256 != expected.HardwarePressureSHA256 ||
		binding.EvaluationUnix != expected.EvaluationUnix || !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly ||
		binding.RuntimeActionAuthorized || binding.RuntimeCaptureAuthorized || binding.GameOrMO2AccessAuthorized ||
		binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized || !validUpperSHA256(binding.BindingSHA256) || binding.BindingSHA256 != expected.BindingSHA256 {
		return fmt.Errorf("pressure resource trust binding identity or safety boundary drifted")
	}
	return nil
}

func validatePressureResourceAggregateSet(resources []ResourceEvidence, evaluationUnix int64) (string, map[string]ResourceEvidence, error) {
	if len(resources) == 0 || len(resources) > maxEvidenceRecords {
		return "", nil, fmt.Errorf("resource evidence cardinality is invalid")
	}
	byID := make(map[string]ResourceEvidence, len(resources))
	for index, resource := range resources {
		if !validCandidateID(resource.CandidateID) {
			return "", nil, fmt.Errorf("resource evidence %d candidate_id is invalid", index)
		}
		if _, exists := byID[resource.CandidateID]; exists {
			return "", nil, fmt.Errorf("duplicate resource evidence for %q", resource.CandidateID)
		}
		if err := validateProviderEvidence(resource.ProviderTrustState, resource.ObservedUnix, resource.TTLSeconds, resource.EvidenceSHA256, resource.Reviewed, evaluationUnix); err != nil {
			return "", nil, fmt.Errorf("candidate %q aggregate resource evidence: %w", resource.CandidateID, err)
		}
		byID[resource.CandidateID] = resource
	}
	return pressureResourceEvidenceSetIdentity(resources), byID, nil
}

func validatePressureResourceHardwareIdentity(pressure HardwarePressureEvidence, evaluationUnix int64) error {
	if pressure.SchemaVersion != HardwarePressureEvidenceSchemaVersion || !validUpperSHA256(pressure.HardwareProfileSHA256) || !validUpperSHA256(pressure.EvidenceSHA256) {
		return fmt.Errorf("hardware pressure identity metadata is invalid")
	}
	if !pressure.EvidenceComplete || !pressure.InventoryReadOnly || pressure.RuntimeBenchmarkPerformed || !pressure.ProposalOnly || pressure.RealRuntimeQualificationClaimed || pressure.SyntheticCapacityQualificationClaimed {
		return fmt.Errorf("hardware pressure evidence opens an incomplete or unauthorized boundary")
	}
	if pressure.CapacityBasis != HardwarePressureBasisReadOnlyInventory && pressure.CapacityBasis != HardwarePressureBasisSynthetic {
		return fmt.Errorf("unsupported capacity_basis %q", pressure.CapacityBasis)
	}
	if err := validateProviderEvidence(pressure.ProviderTrustState, pressure.ObservedUnix, pressure.TTLSeconds, pressure.EvidenceSHA256, pressure.Reviewed, evaluationUnix); err != nil {
		return fmt.Errorf("hardware pressure review evidence: %w", err)
	}
	if !validUpperSHA256(pressure.PressureSHA256) || pressure.PressureSHA256 != hardwarePressureIdentity(pressure) {
		return fmt.Errorf("hardware pressure claim identity drifted")
	}
	return nil
}

func pressureResourceEvidenceTrustSubjects(resources map[string]ResourceEvidence, detailed []DetailedResourceEvidence, pressure HardwarePressureEvidence) ([]pressureResourceEvidenceSubject, error) {
	detailByID := make(map[string]DetailedResourceEvidence, len(detailed))
	for _, item := range detailed {
		detailByID[strings.TrimSpace(item.CandidateID)] = item
	}
	result := make([]pressureResourceEvidenceSubject, 0, len(resources)*3+3)
	for _, id := range sortedMapKeys(resources) {
		resource := resources[id]
		detail, ok := detailByID[id]
		if !ok {
			return nil, fmt.Errorf("missing detailed resource evidence for %q", id)
		}
		resourceExpiry, err := pressureResourceMaximumExpiry(resource.ObservedUnix, resource.TTLSeconds)
		if err != nil {
			return nil, fmt.Errorf("candidate %q aggregate expiry: %w", id, err)
		}
		detailExpiry, err := pressureResourceMaximumExpiry(detail.ObservedUnix, detail.TTLSeconds)
		if err != nil {
			return nil, fmt.Errorf("candidate %q detail expiry: %w", id, err)
		}
		result = append(result,
			pressureResourceEvidenceSubject{PressureResourceAggregateClaimSubject, id, hashPressureResourceTrustValue(resource), resource.ObservedUnix, resourceExpiry},
			pressureResourceEvidenceSubject{PressureDetailedResourceClaimSubject, id, detail.DetailSHA256, detail.ObservedUnix, detailExpiry},
			pressureResourceEvidenceSubject{PressureDetailedResourceReviewSubject, id, detail.ReviewEvidenceSHA256, detail.ObservedUnix, detailExpiry},
		)
	}
	hardwareExpiry, err := pressureResourceMaximumExpiry(pressure.ObservedUnix, pressure.TTLSeconds)
	if err != nil {
		return nil, fmt.Errorf("hardware pressure expiry: %w", err)
	}
	result = append(result,
		pressureResourceEvidenceSubject{PressureHardwareClaimSubject, pressureHardwareSubjectID, pressure.PressureSHA256, pressure.ObservedUnix, hardwareExpiry},
		pressureResourceEvidenceSubject{PressureHardwareProfileEvidenceSubject, pressureHardwareSubjectID, pressure.HardwareProfileSHA256, pressure.ObservedUnix, hardwareExpiry},
		pressureResourceEvidenceSubject{PressureHardwareReviewEvidenceSubject, pressureHardwareSubjectID, pressure.EvidenceSHA256, pressure.ObservedUnix, hardwareExpiry},
	)
	return result, nil
}

func pressureResourceMaximumExpiry(observedUnix, ttlSeconds int64) (int64, error) {
	if observedUnix <= 0 || ttlSeconds <= 0 || ttlSeconds > math.MaxInt64-observedUnix {
		return 0, fmt.Errorf("freshness interval overflows")
	}
	return observedUnix + ttlSeconds, nil
}

func validateSealedPressureResourceEvidenceTrustPolicy(policy PressureResourceEvidenceTrustPolicy) error {
	sealed, err := SealPressureResourceEvidenceTrustPolicy(policy)
	if err != nil {
		return err
	}
	if policy.TrustRootSHA256 != sealed.TrustRootSHA256 || !slices.Equal(policy.TrustedProducerSHA256, sealed.TrustedProducerSHA256) ||
		!slices.Equal(policy.TrustedReviewerSHA256, sealed.TrustedReviewerSHA256) || policy.PolicySHA256 != sealed.PolicySHA256 || !validUpperSHA256(policy.PolicySHA256) {
		return fmt.Errorf("pressure resource trust policy is not canonically sealed")
	}
	return nil
}

func canonicalPressureResourceTrustSHASet(values []string) ([]string, error) {
	result := make([]string, len(values))
	for index, value := range values {
		canonical, ok := canonicalPressureResourceTrustSHA(value)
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

func canonicalPressureResourceTrustSHA(value string) (string, bool) {
	if strings.TrimSpace(value) != value {
		return "", false
	}
	value = strings.ToUpper(value)
	return value, validUpperSHA256(value)
}

func pressureResourceEvidenceSetIdentity(values []ResourceEvidence) string {
	ordered := append([]ResourceEvidence(nil), values...)
	sort.Slice(ordered, func(i, j int) bool { return ordered[i].CandidateID < ordered[j].CandidateID })
	return hashPressureResourceTrustValue(ordered)
}

func pressureResourceEvidenceTrustBindingIdentity(binding PressureResourceEvidenceTrustBinding) string {
	binding.BindingSHA256 = ""
	return hashPressureResourceTrustValue(binding)
}

func hashPressureResourceTrustValue(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
