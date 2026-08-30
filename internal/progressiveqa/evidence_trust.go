package progressiveqa

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"slices"
	"sort"
	"strings"
	"time"
)

const EvidenceTrustPolicySchemaVersion = "modops.post-event181-progressive-qa-evidence-trust-policy.v1"

type EvidenceClass string

const (
	PerModStaticEvidenceClass       EvidenceClass = "PER_MOD_STATIC_ANALYZER_RESULT"
	PerBatchAggregateEvidenceClass  EvidenceClass = "PER_BATCH_STATIC_AGGREGATE_RESULT"
	MilestoneSmokeEvidenceClass     EvidenceClass = "MILESTONE_RUNTIME_SMOKE_OBSERVATION"
	ModSetFreezeGlobalEvidenceClass EvidenceClass = "MOD_SET_FREEZE_RUNTIME_GLOBAL_OBSERVATION"
)

type EvidenceTrustPolicy struct {
	SchemaVersion              string   `json:"schema_version"`
	TrustRootSHA256            string   `json:"trust_root_sha256"`
	TrustedProducerSHA256      []string `json:"trusted_producer_sha256"`
	TrustedReviewerSHA256      []string `json:"trusted_reviewer_sha256"`
	RuntimeAuthorizationSHA256 string   `json:"runtime_authorization_sha256,omitempty"`
	PolicySHA256               string   `json:"policy_sha256"`
}

type EvidenceAttestation struct {
	Lane                       Lane          `json:"lane"`
	EvidenceClass              EvidenceClass `json:"evidence_class"`
	EvidenceSHA256             string        `json:"evidence_sha256"`
	PolicySHA256               string        `json:"policy_sha256"`
	ProducerSHA256             string        `json:"producer_sha256"`
	ReviewerSHA256             string        `json:"reviewer_sha256"`
	ReviewedAt                 time.Time     `json:"reviewed_at"`
	RuntimeAuthorizationSHA256 string        `json:"runtime_authorization_sha256,omitempty"`
	IndependentlyReviewed      bool          `json:"independently_reviewed"`
	AttestationSHA256          string        `json:"attestation_sha256"`
}

var evidenceClasses = map[Lane]EvidenceClass{
	PerModStatic:       PerModStaticEvidenceClass,
	PerBatchAggregate:  PerBatchAggregateEvidenceClass,
	MilestoneSmoke:     MilestoneSmokeEvidenceClass,
	ModSetFreezeGlobal: ModSetFreezeGlobalEvidenceClass,
}

var evidenceMaximumReuse = map[Lane]time.Duration{
	PerModStatic:       24 * time.Hour,
	PerBatchAggregate:  12 * time.Hour,
	MilestoneSmoke:     4 * time.Hour,
	ModSetFreezeGlobal: time.Hour,
}

// SealEvidenceTrustPolicy canonicalizes and binds a structural trust policy.
// It does not create runtime authority or attest that an identity is trusted.
func SealEvidenceTrustPolicy(policy EvidenceTrustPolicy) (EvidenceTrustPolicy, error) {
	if policy.SchemaVersion != EvidenceTrustPolicySchemaVersion {
		return EvidenceTrustPolicy{}, fmt.Errorf("unexpected trust policy schema %q", policy.SchemaVersion)
	}
	root, ok := canonicalSHA256(policy.TrustRootSHA256)
	if !ok {
		return EvidenceTrustPolicy{}, fmt.Errorf("trust root identity is malformed")
	}
	producers, err := canonicalSHA256Set(policy.TrustedProducerSHA256)
	if err != nil {
		return EvidenceTrustPolicy{}, fmt.Errorf("trusted producers: %w", err)
	}
	reviewers, err := canonicalSHA256Set(policy.TrustedReviewerSHA256)
	if err != nil {
		return EvidenceTrustPolicy{}, fmt.Errorf("trusted reviewers: %w", err)
	}
	if len(producers) == 0 || len(reviewers) == 0 || len(producers) > 16 || len(reviewers) > 16 {
		return EvidenceTrustPolicy{}, fmt.Errorf("trusted identity cardinality is invalid")
	}
	seen := map[string]struct{}{root: {}}
	for _, identity := range producers {
		if _, exists := seen[identity]; exists {
			return EvidenceTrustPolicy{}, fmt.Errorf("trust root and producer identities are not independent")
		}
		seen[identity] = struct{}{}
	}
	for _, identity := range reviewers {
		if _, exists := seen[identity]; exists {
			return EvidenceTrustPolicy{}, fmt.Errorf("producer and reviewer identities are not independent")
		}
		seen[identity] = struct{}{}
	}
	runtimeAuthorization := ""
	if policy.RuntimeAuthorizationSHA256 != "" {
		var valid bool
		runtimeAuthorization, valid = canonicalSHA256(policy.RuntimeAuthorizationSHA256)
		if !valid {
			return EvidenceTrustPolicy{}, fmt.Errorf("runtime authorization identity is malformed")
		}
		if _, exists := seen[runtimeAuthorization]; exists {
			return EvidenceTrustPolicy{}, fmt.Errorf("runtime authorization identity is not independent")
		}
	}
	sealed := EvidenceTrustPolicy{
		SchemaVersion:              policy.SchemaVersion,
		TrustRootSHA256:            root,
		TrustedProducerSHA256:      producers,
		TrustedReviewerSHA256:      reviewers,
		RuntimeAuthorizationSHA256: runtimeAuthorization,
	}
	sealed.PolicySHA256 = hashTrustValue(sealed)
	return sealed, nil
}

// SealEvidenceAttestation binds one typed review record to exact evidence and
// policy bytes. Independent identity and freshness checks occur at evaluation.
func SealEvidenceAttestation(policy EvidenceTrustPolicy, evidence Evidence, attestation EvidenceAttestation) (EvidenceAttestation, error) {
	if err := validateSealedTrustPolicy(policy); err != nil {
		return EvidenceAttestation{}, err
	}
	evidenceSHA, err := canonicalEvidenceSHA256(evidence)
	if err != nil {
		return EvidenceAttestation{}, err
	}
	producer, ok := canonicalSHA256(attestation.ProducerSHA256)
	if !ok {
		return EvidenceAttestation{}, fmt.Errorf("producer identity is malformed")
	}
	reviewer, ok := canonicalSHA256(attestation.ReviewerSHA256)
	if !ok {
		return EvidenceAttestation{}, fmt.Errorf("reviewer identity is malformed")
	}
	runtimeAuthorization := ""
	if attestation.RuntimeAuthorizationSHA256 != "" {
		var valid bool
		runtimeAuthorization, valid = canonicalSHA256(attestation.RuntimeAuthorizationSHA256)
		if !valid {
			return EvidenceAttestation{}, fmt.Errorf("runtime authorization identity is malformed")
		}
	}
	sealed := EvidenceAttestation{
		Lane:                       attestation.Lane,
		EvidenceClass:              attestation.EvidenceClass,
		EvidenceSHA256:             evidenceSHA,
		PolicySHA256:               policy.PolicySHA256,
		ProducerSHA256:             producer,
		ReviewerSHA256:             reviewer,
		ReviewedAt:                 attestation.ReviewedAt,
		RuntimeAuthorizationSHA256: runtimeAuthorization,
		IndependentlyReviewed:      attestation.IndependentlyReviewed,
	}
	sealed.AttestationSHA256 = hashTrustValue(sealed)
	return sealed, nil
}

// EvaluateTrusted first applies the historical progressive-QA admission model,
// then requires exact typed evidence, allowlisted independent producer/reviewer
// identities, a bound runtime authorization identity for runtime lanes, and
// lane-specific maximum freshness/reuse windows.
func EvaluateTrusted(req Request, policy EvidenceTrustPolicy, attestations []EvidenceAttestation) Decision {
	base := Evaluate(req)
	if !base.Admitted {
		return base
	}
	if err := validateSealedTrustPolicy(policy); err != nil {
		return reject("evidence trust policy is invalid: "+err.Error(), PerModStatic)
	}
	target := laneIndex(req.TargetLane)
	if target >= laneIndex(MilestoneSmoke) {
		if policy.RuntimeAuthorizationSHA256 == "" {
			return reject("runtime evidence trust policy lacks a separate authorization identity", MilestoneSmoke)
		}
	} else if policy.RuntimeAuthorizationSHA256 != "" {
		return reject("static-only evidence trust policy unexpectedly carries runtime authorization", PerModStatic)
	}
	if len(attestations) != len(req.Evidence) {
		return reject("evidence attestation cardinality does not exactly cover the target ladder", PerModStatic)
	}
	trusted := make([]Lane, 0, len(req.Evidence))
	for index, evidence := range req.Evidence {
		attestation := attestations[index]
		lane := evidence.Lane
		if attestation.Lane != lane || attestation.EvidenceClass != evidenceClasses[lane] {
			return rejectWith(trusted, "typed evidence class or lane drifted", lane)
		}
		maxReuse := evidenceMaximumReuse[lane]
		if maxReuse == 0 || req.EvaluationAt.Sub(evidence.CompletedAt) > maxReuse || evidence.ReusableUntil.Sub(evidence.CompletedAt) > maxReuse {
			return rejectWith(trusted, "evidence exceeds its maximum freshness or reuse window", lane)
		}
		if attestation.ReviewedAt.IsZero() || attestation.ReviewedAt.Location() != time.UTC || attestation.ReviewedAt.Before(evidence.CompletedAt) || attestation.ReviewedAt.After(req.EvaluationAt) {
			return rejectWith(trusted, "independent review chronology is invalid", lane)
		}
		if !attestation.IndependentlyReviewed || attestation.ProducerSHA256 == attestation.ReviewerSHA256 ||
			!slices.Contains(policy.TrustedProducerSHA256, attestation.ProducerSHA256) ||
			!slices.Contains(policy.TrustedReviewerSHA256, attestation.ReviewerSHA256) {
			return rejectWith(trusted, "producer/reviewer trust or independence is invalid", lane)
		}
		if attestation.PolicySHA256 != policy.PolicySHA256 {
			return rejectWith(trusted, "attestation policy identity drifted", lane)
		}
		if laneIndex(lane) >= laneIndex(MilestoneSmoke) {
			if attestation.RuntimeAuthorizationSHA256 != policy.RuntimeAuthorizationSHA256 {
				return rejectWith(trusted, "runtime authorization identity drifted", lane)
			}
		} else if attestation.RuntimeAuthorizationSHA256 != "" {
			return rejectWith(trusted, "static evidence carries runtime authorization", lane)
		}
		evidenceSHA, err := canonicalEvidenceSHA256(evidence)
		if err != nil || attestation.EvidenceSHA256 != evidenceSHA {
			return rejectWith(trusted, "evidence bytes are not exactly bound", lane)
		}
		wantAttestation := attestation
		wantAttestation.AttestationSHA256 = ""
		if !validUpperSHA(attestation.AttestationSHA256) || attestation.AttestationSHA256 != hashTrustValue(wantAttestation) {
			return rejectWith(trusted, "attestation identity drifted", lane)
		}
		trusted = append(trusted, lane)
	}
	return Decision{Admitted: true, ReusedLanes: trusted, Reason: "exact progressive QA evidence remains reusable with typed independent trust and bounded freshness"}
}

func validateSealedTrustPolicy(policy EvidenceTrustPolicy) error {
	sealed, err := SealEvidenceTrustPolicy(policy)
	if err != nil {
		return err
	}
	if policy.TrustRootSHA256 != sealed.TrustRootSHA256 ||
		!slices.Equal(policy.TrustedProducerSHA256, sealed.TrustedProducerSHA256) ||
		!slices.Equal(policy.TrustedReviewerSHA256, sealed.TrustedReviewerSHA256) ||
		policy.RuntimeAuthorizationSHA256 != sealed.RuntimeAuthorizationSHA256 ||
		!validUpperSHA(policy.PolicySHA256) || policy.PolicySHA256 != sealed.PolicySHA256 {
		return fmt.Errorf("trust policy is not canonical or its identity drifted")
	}
	return nil
}

func canonicalEvidenceSHA256(evidence Evidence) (string, error) {
	identity, ok := canonicalIdentity(evidence.Identity)
	if !ok {
		return "", fmt.Errorf("evidence identity is malformed")
	}
	evidence.Identity = identity
	evidence.RuntimeSignals = append([]RuntimeSignal(nil), evidence.RuntimeSignals...)
	for index := range evidence.RuntimeSignals {
		source, validSource := canonicalSHA256(evidence.RuntimeSignals[index].SourceSHA256)
		item, validEvidence := canonicalSHA256(evidence.RuntimeSignals[index].EvidenceSHA256)
		if !validSource || !validEvidence {
			return "", fmt.Errorf("runtime signal identity is malformed")
		}
		evidence.RuntimeSignals[index].SourceSHA256 = source
		evidence.RuntimeSignals[index].EvidenceSHA256 = item
	}
	sort.Slice(evidence.RuntimeSignals, func(i, j int) bool {
		if evidence.RuntimeSignals[i].SourceSHA256 != evidence.RuntimeSignals[j].SourceSHA256 {
			return evidence.RuntimeSignals[i].SourceSHA256 < evidence.RuntimeSignals[j].SourceSHA256
		}
		return evidence.RuntimeSignals[i].EvidenceSHA256 < evidence.RuntimeSignals[j].EvidenceSHA256
	})
	return hashTrustValue(evidence), nil
}

func canonicalSHA256Set(values []string) ([]string, error) {
	canonical := make([]string, len(values))
	for index, value := range values {
		var ok bool
		canonical[index], ok = canonicalSHA256(value)
		if !ok {
			return nil, fmt.Errorf("identity %d is malformed", index)
		}
	}
	sort.Strings(canonical)
	for index := 1; index < len(canonical); index++ {
		if canonical[index-1] == canonical[index] {
			return nil, fmt.Errorf("duplicate identity")
		}
	}
	return canonical, nil
}

func canonicalSHA256(value string) (string, bool) {
	value = strings.ToUpper(value)
	return value, validUpperSHA(value)
}

func validUpperSHA(value string) bool {
	return sha256Pattern.MatchString(value) && value == strings.ToUpper(value)
}

func hashTrustValue(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
