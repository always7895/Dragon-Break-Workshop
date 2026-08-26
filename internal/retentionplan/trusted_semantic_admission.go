package retentionplan

import (
	"fmt"
	"sort"

	"skyrimmodops/supervisor/internal/workproductindex"
)

const AuthorityBoundTrustedSemanticAdmissionSchemaVersion = "modops.event143-retention-authority-bound-trusted-semantic-admission.v1"

type AuthorityBoundTrustedSemanticAdmission struct {
	SchemaVersion                       string         `json:"schema_version"`
	Event                               int            `json:"event"`
	ParentEvent                         int            `json:"parent_event"`
	SemanticRawAdmissionSHA256          string         `json:"semantic_raw_admission_sha256"`
	SemanticTrustAdmissionSHA256        string         `json:"semantic_trust_admission_sha256"`
	SemanticAuthorityAdmissionSHA256    string         `json:"semantic_authority_admission_sha256"`
	AuthorityRegistryRawSHA256          string         `json:"authority_registry_raw_sha256"`
	AuthorityRegistrySHA256             string         `json:"authority_registry_sha256"`
	DerivedPlan                         Plan           `json:"derived_plan"`
	CompleteSemanticRecordCoverage      bool           `json:"complete_semantic_record_coverage"`
	CompleteAuthorityBoundTrustCoverage bool           `json:"complete_authority_bound_trust_coverage"`
	TrustedAuthorityRegistryBound       bool           `json:"trusted_authority_registry_bound"`
	SemanticEvidenceTrustComplete       bool           `json:"semantic_evidence_trust_complete"`
	CallerSemanticClaimsAuthoritative   bool           `json:"caller_semantic_claims_authoritative"`
	StrictAdmissionSafeToDeleteEnabled  bool           `json:"strict_admission_safe_to_delete_enabled"`
	SafeToDeleteClassificationOnly      bool           `json:"safe_to_delete_classification_only"`
	DeletionExecutorIncluded            bool           `json:"deletion_executor_included"`
	ImmediatePreDeleteRevalidation      bool           `json:"immediate_pre_delete_revalidation_required"`
	Safety                              SafetyBoundary `json:"safety"`
	AdmissionSHA256                     string         `json:"admission_sha256"`
}

// BuildWithAuthorityBoundTrustedSemantics reconstructs the exact validated
// semantic-evidence, trust/provenance, and authority-registry chain and then
// re-derives the retention plan from the admitted four-kind semantic records.
// Only SAFE_TO_DELETE classification is enabled by this gate; deletion remains
// unauthorized and any future transaction must revalidate exact identity
// immediately before a separately authorized write.
func BuildWithAuthorityBoundTrustedSemantics(
	retentionRaw, event134Raw []byte,
	suppliedIndex workproductindex.IndexDocument,
	semanticEvidenceRaw, semanticTrustRaw, authorityRegistryRaw []byte,
) (AuthorityBoundTrustedSemanticAdmission, error) {
	authority, err := BuildWithSemanticAuthorityRegistry(
		retentionRaw,
		event134Raw,
		suppliedIndex,
		semanticEvidenceRaw,
		semanticTrustRaw,
		authorityRegistryRaw,
	)
	if err != nil {
		return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("semantic authority admission: %w", err)
	}
	if !validUpperSHA256(authority.AdmissionSHA256) || authority.AdmissionSHA256 != semanticAuthorityAdmissionIdentity(authority) {
		return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("semantic authority admission identity is invalid")
	}
	if !authority.CompleteSourceReviewerIdentityCoverage || !authority.ExactRoleKindTrustScope || !authority.AuthorityEvidenceIndependent || !authority.TrustedAuthorityRegistryBound || authority.SemanticEvidenceTrustComplete || authority.StrictAdmissionSafeToDeleteEnabled || authority.DeletionExecutorIncluded || safetyBoundaryOpened(authority.Safety) {
		return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("semantic authority admission boundary is invalid")
	}

	trust, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, suppliedIndex, semanticEvidenceRaw, semanticTrustRaw)
	if err != nil {
		return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("semantic trust reconstruction: %w", err)
	}
	if authority.SemanticTrustAdmissionSHA256 != trust.AdmissionSHA256 || !validUpperSHA256(trust.AdmissionSHA256) || trust.AdmissionSHA256 != semanticTrustAdmissionIdentity(trust) {
		return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("semantic authority admission does not reconstruct exact semantic trust admission")
	}
	if !trust.CompleteSemanticRecordCoverage || !trust.SemanticEvidenceTypingComplete || !trust.SemanticTrustEvidenceBindingComplete || trust.TrustedAuthorityRegistryBound || trust.SemanticEvidenceTrustComplete || trust.StrictAdmissionSafeToDeleteEnabled || trust.DeletionExecutorIncluded || safetyBoundaryOpened(trust.Safety) {
		return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("semantic trust reconstruction boundary is invalid")
	}

	rawAdmission, err := BuildWithTypedSemanticEvidenceRaw(retentionRaw, event134Raw, suppliedIndex, semanticEvidenceRaw)
	if err != nil {
		return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("semantic raw reconstruction: %w", err)
	}
	if trust.SemanticRawAdmissionSHA256 != rawAdmission.AdmissionSHA256 || !validUpperSHA256(rawAdmission.AdmissionSHA256) || rawAdmission.AdmissionSHA256 != semanticEvidenceRawAdmissionIdentity(rawAdmission) {
		return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("semantic trust admission does not reconstruct exact semantic raw admission")
	}
	if !rawAdmission.StrictRawJSONAdmission || !rawAdmission.ExactRawByteBinding || !rawAdmission.SemanticEvidenceTypingComplete || rawAdmission.SemanticEvidenceTrustComplete || rawAdmission.StrictAdmissionSafeToDeleteEnabled || rawAdmission.DeletionExecutorIncluded || safetyBoundaryOpened(rawAdmission.Safety) {
		return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("semantic raw reconstruction boundary is invalid")
	}

	records := make(map[string]SemanticEvidenceRecord, MaxSemanticEvidenceRecords)
	byArtifact := make(map[string][]SemanticEvidenceRecord, len(rawAdmission.TypedAdmission.Artifacts))
	for _, artifact := range rawAdmission.TypedAdmission.Artifacts {
		if len(artifact.Records) != 4 || !artifact.CompleteKindCoverage || !artifact.EvidenceTypingComplete || !hasAllSemanticEvidenceKinds(artifact.Records) {
			return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("typed semantic evidence lost exact four-kind coverage for artifact %q", artifact.ArtifactID)
		}
		for _, record := range artifact.Records {
			if _, exists := records[record.ID]; exists {
				return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("duplicate reconstructed semantic evidence id %q", record.ID)
			}
			records[record.ID] = record
			byArtifact[artifact.ArtifactID] = append(byArtifact[artifact.ArtifactID], record)
		}
	}
	if len(records) == 0 || len(records) > MaxSemanticEvidenceRecords {
		return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("reconstructed semantic evidence record count is outside bounds")
	}

	entryByKey := make(map[string]SemanticAuthorityEntry, len(authority.Entries))
	for _, entry := range authority.Entries {
		key := semanticAuthorityKey(entry.AuthorityID, entry.Role)
		if _, exists := entryByKey[key]; exists {
			return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("duplicate reconstructed semantic authority entry %q", key)
		}
		entryByKey[key] = entry
	}
	if len(authority.Bindings) != len(trust.Assertions) {
		return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("semantic authority binding count does not exactly cover trust assertions")
	}
	bindingByKey := make(map[string]SemanticAuthorityAssertionBinding, len(authority.Bindings))
	for _, binding := range authority.Bindings {
		key := trustedSemanticBindingKey(binding.SemanticEvidenceID, binding.SourceAuthorityID, binding.ReviewerAuthorityID)
		if _, exists := bindingByKey[key]; exists {
			return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("duplicate semantic authority assertion binding")
		}
		bindingByKey[key] = binding
	}
	coverage := make(map[string]int, len(records))
	for _, assertion := range trust.Assertions {
		record, exists := records[assertion.SemanticEvidenceID]
		if !exists {
			return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("trusted assertion references unknown reconstructed semantic evidence")
		}
		if assertion.ArtifactID != record.ArtifactID || assertion.Kind != record.Kind || assertion.EvidenceSHA256 != record.EvidenceSHA256 {
			return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("trusted assertion subject drifted from reconstructed semantic evidence")
		}
		binding, exists := bindingByKey[trustedSemanticBindingKey(assertion.SemanticEvidenceID, assertion.SourceID, assertion.ReviewerID)]
		if !exists {
			return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("trusted assertion lacks exact authority binding")
		}
		if binding.ArtifactID != assertion.ArtifactID || binding.Kind != assertion.Kind || binding.EvidenceSHA256 != assertion.EvidenceSHA256 {
			return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("authority binding subject drifted from trusted assertion")
		}
		source, sourceOK := entryByKey[semanticAuthorityKey(assertion.SourceID, SemanticAuthorityRoleSource)]
		reviewer, reviewerOK := entryByKey[semanticAuthorityKey(assertion.ReviewerID, SemanticAuthorityRoleReviewer)]
		if !sourceOK || !reviewerOK || binding.SourceAuthorityEvidenceSHA256 != source.AuthorityEvidenceSHA256 || binding.ReviewerAuthorityEvidenceSHA256 != reviewer.AuthorityEvidenceSHA256 {
			return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("authority binding evidence does not match exact registry entries")
		}
		coverage[assertion.SemanticEvidenceID]++
	}
	for evidenceID := range records {
		if coverage[evidenceID] == 0 {
			return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("semantic evidence %q lacks authority-bound trust coverage", evidenceID)
		}
	}

	input, err := DecodeStrictJSONBytes[InputDocument](retentionRaw)
	if err != nil {
		return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("decode exact retention input: %w", err)
	}
	derived := input
	derived.Artifacts = append([]Artifact(nil), input.Artifacts...)
	for index := range derived.Artifacts {
		artifact := &derived.Artifacts[index]
		recordSet := append([]SemanticEvidenceRecord(nil), byArtifact[artifact.ID]...)
		if len(recordSet) != 4 || !hasAllSemanticEvidenceKinds(recordSet) {
			return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("authority-bound trusted semantic plan lost exact four-kind coverage for artifact %q", artifact.ID)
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
		return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("build authority-bound trusted retention plan: %w", err)
	}
	if !plan.CompleteArtifactAccounting || plan.Counts.Artifacts != len(plan.Decisions) || plan.DeletionExecutorIncluded || safetyBoundaryOpened(plan.Safety) {
		return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("authority-bound trusted plan boundary is invalid")
	}
	for _, decision := range plan.Decisions {
		if decision.DeletionAuthorized {
			return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("authority-bound trusted admission opened deletion authority")
		}
		if decision.Disposition == DispositionSafeToDelete && !decision.ImmediatePreDeleteRevalidation {
			return AuthorityBoundTrustedSemanticAdmission{}, fmt.Errorf("SAFE_TO_DELETE classification lacks immediate pre-delete revalidation requirement")
		}
	}

	result := AuthorityBoundTrustedSemanticAdmission{
		SchemaVersion:                       AuthorityBoundTrustedSemanticAdmissionSchemaVersion,
		Event:                               EventNumber,
		ParentEvent:                         ParentEventNumber,
		SemanticRawAdmissionSHA256:          rawAdmission.AdmissionSHA256,
		SemanticTrustAdmissionSHA256:        trust.AdmissionSHA256,
		SemanticAuthorityAdmissionSHA256:    authority.AdmissionSHA256,
		AuthorityRegistryRawSHA256:          authority.AuthorityRegistryRawSHA256,
		AuthorityRegistrySHA256:             authority.AuthorityRegistrySHA256,
		DerivedPlan:                         plan,
		CompleteSemanticRecordCoverage:      true,
		CompleteAuthorityBoundTrustCoverage: true,
		TrustedAuthorityRegistryBound:       true,
		SemanticEvidenceTrustComplete:       true,
		CallerSemanticClaimsAuthoritative:   false,
		StrictAdmissionSafeToDeleteEnabled:  true,
		SafeToDeleteClassificationOnly:      true,
		DeletionExecutorIncluded:            false,
		ImmediatePreDeleteRevalidation:      true,
		Safety:                              authority.Safety,
	}
	result.AdmissionSHA256 = authorityBoundTrustedSemanticAdmissionIdentity(result)
	return result, nil
}

func trustedSemanticBindingKey(semanticEvidenceID, sourceAuthorityID, reviewerAuthorityID string) string {
	return semanticEvidenceID + "\x00" + sourceAuthorityID + "\x00" + reviewerAuthorityID
}

func authorityBoundTrustedSemanticAdmissionIdentity(admission AuthorityBoundTrustedSemanticAdmission) string {
	copy := admission
	copy.AdmissionSHA256 = ""
	copy.DerivedPlan.Decisions = append([]Decision(nil), admission.DerivedPlan.Decisions...)
	sort.Slice(copy.DerivedPlan.Decisions, func(i, j int) bool {
		return copy.DerivedPlan.Decisions[i].ArtifactID < copy.DerivedPlan.Decisions[j].ArtifactID
	})
	return canonicalIdentity(copy)
}
