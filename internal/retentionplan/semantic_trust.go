package retentionplan

import (
	"crypto/sha256"
	"fmt"
	"math"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/workproductindex"
)

const (
	SemanticTrustBundleSchemaVersion    = "modops.event143-retention-semantic-trust-bundle.v1"
	SemanticTrustAdmissionSchemaVersion = "modops.event143-retention-semantic-trust-admission.v1"
	MaxSemanticTrustSourcesPerRecord    = 4
	MaxSemanticTrustTTLSeconds          = int64(30 * 24 * 60 * 60)
)

const (
	SemanticTrustPrimary   = "trusted_primary"
	SemanticTrustSecondary = "trusted_secondary"
)

const (
	SemanticProvenanceOriginVerified = "origin_verified"
	SemanticProvenanceMirrorVerified = "mirror_verified"
)

type SemanticTrustAssertion struct {
	SemanticEvidenceID      string `json:"semantic_evidence_id"`
	ArtifactID              string `json:"artifact_id"`
	Kind                    string `json:"kind"`
	EvidenceSHA256          string `json:"evidence_sha256"`
	SourceID                string `json:"source_id"`
	TrustState              string `json:"trust_state"`
	ProvenanceState         string `json:"provenance_state"`
	SourceEvidenceID        string `json:"source_evidence_id"`
	SourceAttestationSHA256 string `json:"source_attestation_sha256"`
	ReviewerID              string `json:"reviewer_id"`
	ReviewEvidenceID        string `json:"review_evidence_id"`
	ReviewEvidenceSHA256    string `json:"review_evidence_sha256"`
	ObservedAtUnix          int64  `json:"observed_at_unix"`
	TTLSeconds              int64  `json:"ttl_seconds"`
	ReviewComplete          bool   `json:"review_complete"`
	Revoked                 bool   `json:"revoked"`
	Synthetic               bool   `json:"synthetic"`
}

type SemanticTrustDisagreement struct {
	SemanticEvidenceID   string   `json:"semantic_evidence_id"`
	SourceIDs            []string `json:"source_ids"`
	EvidenceSHA256       string   `json:"evidence_sha256"`
	ReviewEvidenceSHA256 string   `json:"review_evidence_sha256"`
}

type SemanticTrustBundle struct {
	SchemaVersion              string                      `json:"schema_version"`
	EvaluationUnix             int64                       `json:"evaluation_unix"`
	SemanticRawAdmissionSHA256 string                      `json:"semantic_raw_admission_sha256"`
	Assertions                 []SemanticTrustAssertion    `json:"assertions"`
	Disagreements              []SemanticTrustDisagreement `json:"disagreements,omitempty"`
}

type TrustedSemanticEvidenceAdmission struct {
	SchemaVersion                        string                   `json:"schema_version"`
	Event                                int                      `json:"event"`
	ParentEvent                          int                      `json:"parent_event"`
	SemanticRawAdmissionSHA256           string                   `json:"semantic_raw_admission_sha256"`
	SemanticTrustBundleRawSHA256         string                   `json:"semantic_trust_bundle_raw_sha256"`
	SemanticTrustBundleSHA256            string                   `json:"semantic_trust_bundle_sha256"`
	Assertions                           []SemanticTrustAssertion `json:"assertions"`
	DerivedPlan                          Plan                     `json:"derived_plan"`
	CompleteSemanticRecordCoverage       bool                     `json:"complete_semantic_record_coverage"`
	SemanticEvidenceTypingComplete       bool                     `json:"semantic_evidence_typing_complete"`
	SemanticTrustEvidenceBindingComplete bool                     `json:"semantic_trust_evidence_binding_complete"`
	TrustedAuthorityRegistryBound        bool                     `json:"trusted_authority_registry_bound"`
	SemanticEvidenceTrustComplete        bool                     `json:"semantic_evidence_trust_complete"`
	CallerSemanticClaimsAuthoritative    bool                     `json:"caller_semantic_claims_authoritative"`
	StrictAdmissionSafeToDeleteEnabled   bool                     `json:"strict_admission_safe_to_delete_enabled"`
	DeletionExecutorIncluded             bool                     `json:"deletion_executor_included"`
	ImmediatePreDeleteRevalidation       bool                     `json:"immediate_pre_delete_revalidation_required"`
	Safety                               SafetyBoundary           `json:"safety"`
	AdmissionSHA256                      string                   `json:"admission_sha256"`
}

// BuildWithTrustedSemanticEvidence binds a bounded, reviewed trust/provenance
// assertion surface to every exact semantic evidence record admitted by the
// prior raw subgate. The source and review attestation identities must resolve
// to distinct Event134 evidence records bound to the same exact work product.
// This subgate deliberately does not establish authority trust: until a later
// independently validated authority-registry gate exists, SAFE_TO_DELETE stays
// downgraded and no deletion or filesystem-write authority is granted.
func BuildWithTrustedSemanticEvidence(
	retentionRaw, event134Raw []byte,
	suppliedIndex workproductindex.IndexDocument,
	semanticEvidenceRaw, semanticTrustRaw []byte,
) (TrustedSemanticEvidenceAdmission, error) {
	rawAdmission, err := BuildWithTypedSemanticEvidenceRaw(retentionRaw, event134Raw, suppliedIndex, semanticEvidenceRaw)
	if err != nil {
		return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic raw admission: %w", err)
	}
	if !validUpperSHA256(rawAdmission.AdmissionSHA256) || rawAdmission.AdmissionSHA256 != semanticEvidenceRawAdmissionIdentity(rawAdmission) {
		return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic raw admission identity is invalid")
	}
	if !rawAdmission.StrictRawJSONAdmission || !rawAdmission.ExactRawByteBinding || !rawAdmission.SemanticEvidenceTypingComplete || rawAdmission.SemanticEvidenceTrustComplete || rawAdmission.StrictAdmissionSafeToDeleteEnabled || rawAdmission.DeletionExecutorIncluded || safetyBoundaryOpened(rawAdmission.Safety) {
		return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic raw admission boundary is invalid")
	}

	bundle, err := DecodeStrictJSONBytes[SemanticTrustBundle](semanticTrustRaw)
	if err != nil {
		return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("Event143 semantic trust input: %w", err)
	}
	if bundle.SchemaVersion != SemanticTrustBundleSchemaVersion {
		return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("unexpected semantic trust schema_version %q", bundle.SchemaVersion)
	}
	if bundle.EvaluationUnix <= 0 || bundle.EvaluationUnix != rawAdmission.TypedAdmission.DerivedPlan.EvaluationUnix {
		return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust evaluation time mismatch")
	}
	if bundle.SemanticRawAdmissionSHA256 != rawAdmission.AdmissionSHA256 {
		return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust bundle does not bind exact semantic raw admission")
	}

	records := make(map[string]SemanticEvidenceRecord, MaxSemanticEvidenceRecords)
	for _, artifact := range rawAdmission.TypedAdmission.Artifacts {
		for _, record := range artifact.Records {
			if _, exists := records[record.ID]; exists {
				return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("duplicate admitted semantic evidence id %q", record.ID)
			}
			records[record.ID] = record
		}
	}
	if len(records) == 0 || len(records) > MaxSemanticEvidenceRecords {
		return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("admitted semantic evidence record count is outside bounds")
	}
	if len(bundle.Assertions) < len(records) || len(bundle.Assertions) > len(records)*MaxSemanticTrustSourcesPerRecord {
		return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust assertion count does not provide bounded complete coverage")
	}
	if len(bundle.Disagreements) != 0 {
		return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust bundle contains unresolved disagreement")
	}

	evidenceByID := make(map[string]workproductindex.IndexedEvidenceRecord, len(suppliedIndex.Evidence))
	for _, evidence := range suppliedIndex.Evidence {
		evidenceByID[evidence.ID] = evidence
	}

	assertions := append([]SemanticTrustAssertion(nil), bundle.Assertions...)
	sort.Slice(assertions, func(i, j int) bool {
		if assertions[i].SemanticEvidenceID != assertions[j].SemanticEvidenceID {
			return assertions[i].SemanticEvidenceID < assertions[j].SemanticEvidenceID
		}
		return assertions[i].SourceID < assertions[j].SourceID
	})
	coverage := make(map[string]int, len(records))
	primary := make(map[string]bool, len(records))
	seenSource := make(map[string]struct{}, len(assertions))
	for _, assertion := range assertions {
		record, exists := records[assertion.SemanticEvidenceID]
		if !exists {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust assertion references unknown evidence %q", assertion.SemanticEvidenceID)
		}
		if assertion.ArtifactID != record.ArtifactID || assertion.Kind != record.Kind || assertion.EvidenceSHA256 != record.EvidenceSHA256 {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust assertion subject binding mismatch for evidence %q", assertion.SemanticEvidenceID)
		}
		if !validOpaqueID(assertion.SourceID) || !validOpaqueID(assertion.ReviewerID) || assertion.SourceID == assertion.ReviewerID {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust assertion lacks independent valid source/reviewer identity")
		}
		key := assertion.SemanticEvidenceID + "\x00" + assertion.SourceID
		if _, exists := seenSource[key]; exists {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("duplicate semantic trust source coverage for evidence %q", assertion.SemanticEvidenceID)
		}
		seenSource[key] = struct{}{}
		if assertion.TrustState != SemanticTrustPrimary && assertion.TrustState != SemanticTrustSecondary {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust state is unknown, untrusted, or revoked for evidence %q", assertion.SemanticEvidenceID)
		}
		if assertion.ProvenanceState != SemanticProvenanceOriginVerified && assertion.ProvenanceState != SemanticProvenanceMirrorVerified {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic provenance is insufficiently proven for evidence %q", assertion.SemanticEvidenceID)
		}
		if !validOpaqueID(assertion.SourceEvidenceID) || !validOpaqueID(assertion.ReviewEvidenceID) || assertion.SourceEvidenceID == assertion.ReviewEvidenceID {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust assertion lacks distinct Event134 source/review evidence ids")
		}
		sourceEvidence, sourceExists := evidenceByID[assertion.SourceEvidenceID]
		reviewEvidence, reviewExists := evidenceByID[assertion.ReviewEvidenceID]
		if !sourceExists || !reviewExists {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust assertion references unknown Event134 source/review evidence")
		}
		if sourceEvidence.SubjectWorkProductID != record.WorkProductID || reviewEvidence.SubjectWorkProductID != record.WorkProductID ||
			strings.ToUpper(sourceEvidence.SubjectContentSHA256) != strings.ToUpper(record.SubjectContentSHA256) ||
			strings.ToUpper(reviewEvidence.SubjectContentSHA256) != strings.ToUpper(record.SubjectContentSHA256) {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust source/review evidence subject binding mismatch for evidence %q", assertion.SemanticEvidenceID)
		}
		if sourceEvidence.Tier != workproductindex.EvidenceTierHot || reviewEvidence.Tier != workproductindex.EvidenceTierHot ||
			sourceEvidence.RetentionClass != workproductindex.RetentionActive || reviewEvidence.RetentionClass != workproductindex.RetentionActive {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust source/review evidence is not hot active evidence")
		}
		if !validUpperSHA256(assertion.SourceAttestationSHA256) || !validUpperSHA256(assertion.ReviewEvidenceSHA256) || assertion.SourceAttestationSHA256 == assertion.ReviewEvidenceSHA256 {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust assertion lacks independent reviewed identities")
		}
		if assertion.SourceAttestationSHA256 != strings.ToUpper(sourceEvidence.ContentSHA256) || assertion.ReviewEvidenceSHA256 != strings.ToUpper(reviewEvidence.ContentSHA256) {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust source/review identities do not match exact Event134 evidence")
		}
		if assertion.SourceAttestationSHA256 == record.EvidenceSHA256 || assertion.ReviewEvidenceSHA256 == record.EvidenceSHA256 {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust source/review evidence must be independent of the semantic fact evidence")
		}
		if !assertion.ReviewComplete || assertion.Revoked || assertion.Synthetic {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust assertion is incomplete, revoked, or synthetic")
		}
		if assertion.ObservedAtUnix <= 0 || assertion.ObservedAtUnix > bundle.EvaluationUnix || assertion.TTLSeconds <= 0 || assertion.TTLSeconds > MaxSemanticTrustTTLSeconds || assertion.ObservedAtUnix > math.MaxInt64-assertion.TTLSeconds || bundle.EvaluationUnix > assertion.ObservedAtUnix+assertion.TTLSeconds {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust assertion is stale or has invalid bounded TTL")
		}
		coverage[assertion.SemanticEvidenceID]++
		if coverage[assertion.SemanticEvidenceID] > MaxSemanticTrustSourcesPerRecord {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust source count exceeds per-record bound")
		}
		if assertion.TrustState == SemanticTrustPrimary {
			primary[assertion.SemanticEvidenceID] = true
		}
	}
	for evidenceID := range records {
		if coverage[evidenceID] == 0 || !primary[evidenceID] {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic evidence %q lacks trusted-primary provenance coverage", evidenceID)
		}
	}

	input, err := DecodeStrictJSONBytes[InputDocument](retentionRaw)
	if err != nil {
		return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("decode exact retention input: %w", err)
	}
	derived := input
	derived.Artifacts = append([]Artifact(nil), input.Artifacts...)
	byArtifact := make(map[string][]SemanticEvidenceRecord, len(rawAdmission.TypedAdmission.Artifacts))
	for _, artifact := range rawAdmission.TypedAdmission.Artifacts {
		byArtifact[artifact.ArtifactID] = append([]SemanticEvidenceRecord(nil), artifact.Records...)
	}
	for index := range derived.Artifacts {
		artifact := &derived.Artifacts[index]
		recordSet := byArtifact[artifact.ID]
		if len(recordSet) != 4 || !hasAllSemanticEvidenceKinds(recordSet) {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("trusted semantic plan lost exact four-kind coverage for artifact %q", artifact.ID)
		}
		artifact.ExactIdentityVerified = true
		artifact.InstalledStateVerified = false
		artifact.ReplacementCoverageComplete = false
		artifact.RollbackEvidenceComplete = false
		artifact.ModsetFreezeEvidenceComplete = false
		for _, record := range recordSet {
			switch record.Kind {
			case SemanticKindInstalledState:
				artifact.InstalledState = record.Outcome
				artifact.InstalledStateVerified = record.Outcome != InstalledUnknown
			case SemanticKindReplacementCoverage:
				artifact.ReplacementState = record.Outcome
				artifact.ReplacementCoverageComplete = record.Outcome == ReplacementFullyReplaced
			case SemanticKindRollback:
				artifact.RollbackEvidenceComplete = record.Outcome == SemanticOutcomeComplete
			case SemanticKindModsetFreeze:
				artifact.ModsetFreezeEvidenceComplete = record.Outcome == SemanticOutcomeComplete
			}
		}
	}
	plan, err := Build(derived)
	if err != nil {
		return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("build trusted semantic retention plan: %w", err)
	}
	downgradeUntrustedSafeToDelete(&plan)
	for _, decision := range plan.Decisions {
		if decision.DeletionAuthorized {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust evidence plan opened deletion authority")
		}
		if decision.Disposition == DispositionSafeToDelete {
			return TrustedSemanticEvidenceAdmission{}, fmt.Errorf("semantic trust evidence binding bypassed authority-registry gate")
		}
	}

	canonicalBundle := bundle
	canonicalBundle.Assertions = assertions
	canonicalBundle.Disagreements = nil
	rawSum := sha256.Sum256(semanticTrustRaw)
	result := TrustedSemanticEvidenceAdmission{
		SchemaVersion:                        SemanticTrustAdmissionSchemaVersion,
		Event:                                EventNumber,
		ParentEvent:                          ParentEventNumber,
		SemanticRawAdmissionSHA256:           rawAdmission.AdmissionSHA256,
		SemanticTrustBundleRawSHA256:         upperHex(rawSum[:]),
		SemanticTrustBundleSHA256:            canonicalIdentity(canonicalBundle),
		Assertions:                           assertions,
		DerivedPlan:                          plan,
		CompleteSemanticRecordCoverage:       true,
		SemanticEvidenceTypingComplete:       true,
		SemanticTrustEvidenceBindingComplete: true,
		TrustedAuthorityRegistryBound:        false,
		SemanticEvidenceTrustComplete:        false,
		CallerSemanticClaimsAuthoritative:    false,
		StrictAdmissionSafeToDeleteEnabled:   false,
		DeletionExecutorIncluded:             false,
		ImmediatePreDeleteRevalidation:       true,
		Safety:                               rawAdmission.Safety,
	}
	result.AdmissionSHA256 = semanticTrustAdmissionIdentity(result)
	return result, nil
}

func semanticTrustAdmissionIdentity(admission TrustedSemanticEvidenceAdmission) string {
	copy := admission
	copy.AdmissionSHA256 = ""
	copy.Assertions = append([]SemanticTrustAssertion(nil), admission.Assertions...)
	sort.Slice(copy.Assertions, func(i, j int) bool {
		if copy.Assertions[i].SemanticEvidenceID != copy.Assertions[j].SemanticEvidenceID {
			return copy.Assertions[i].SemanticEvidenceID < copy.Assertions[j].SemanticEvidenceID
		}
		return copy.Assertions[i].SourceID < copy.Assertions[j].SourceID
	})
	return canonicalIdentity(copy)
}
