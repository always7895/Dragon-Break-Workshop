package retentionplan

import (
	"crypto/sha256"
	"fmt"
	"math"
	"sort"

	"skyrimmodops/supervisor/internal/workproductindex"
)

const (
	SemanticAuthorityRegistrySchemaVersion  = "modops.event143-retention-semantic-authority-registry.v1"
	SemanticAuthorityAdmissionSchemaVersion = "modops.event143-retention-semantic-authority-admission.v1"
	MaxSemanticAuthorityTTLSeconds          = MaxSemanticTrustTTLSeconds
	MaxSemanticAuthorityEntries             = MaxSemanticEvidenceRecords * MaxSemanticTrustSourcesPerRecord * 2
)

const (
	SemanticAuthorityRoleSource   = "source"
	SemanticAuthorityRoleReviewer = "reviewer"
)

type SemanticAuthorityEntry struct {
	AuthorityID             string   `json:"authority_id"`
	Role                    string   `json:"role"`
	AllowedSemanticKinds    []string `json:"allowed_semantic_kinds"`
	AllowedTrustStates      []string `json:"allowed_trust_states"`
	AuthorityEvidenceSHA256 string   `json:"authority_evidence_sha256"`
	ObservedAtUnix          int64    `json:"observed_at_unix"`
	TTLSeconds              int64    `json:"ttl_seconds"`
	ReviewComplete          bool     `json:"review_complete"`
	Revoked                 bool     `json:"revoked"`
	Synthetic               bool     `json:"synthetic"`
}

type SemanticAuthorityRegistry struct {
	SchemaVersion                string                   `json:"schema_version"`
	EvaluationUnix               int64                    `json:"evaluation_unix"`
	SemanticTrustAdmissionSHA256 string                   `json:"semantic_trust_admission_sha256"`
	Entries                      []SemanticAuthorityEntry `json:"entries"`
}

type SemanticAuthorityAssertionBinding struct {
	SemanticEvidenceID              string `json:"semantic_evidence_id"`
	ArtifactID                      string `json:"artifact_id"`
	Kind                            string `json:"kind"`
	EvidenceSHA256                  string `json:"evidence_sha256"`
	SourceAuthorityID               string `json:"source_authority_id"`
	SourceAuthorityEvidenceSHA256   string `json:"source_authority_evidence_sha256"`
	ReviewerAuthorityID             string `json:"reviewer_authority_id"`
	ReviewerAuthorityEvidenceSHA256 string `json:"reviewer_authority_evidence_sha256"`
}

type SemanticAuthorityAdmission struct {
	SchemaVersion                          string                              `json:"schema_version"`
	Event                                  int                                 `json:"event"`
	ParentEvent                            int                                 `json:"parent_event"`
	SemanticTrustAdmissionSHA256           string                              `json:"semantic_trust_admission_sha256"`
	AuthorityRegistryRawSHA256             string                              `json:"authority_registry_raw_sha256"`
	AuthorityRegistrySHA256                string                              `json:"authority_registry_sha256"`
	Entries                                []SemanticAuthorityEntry            `json:"entries"`
	Bindings                               []SemanticAuthorityAssertionBinding `json:"bindings"`
	DerivedPlan                            Plan                                `json:"derived_plan"`
	CompleteSourceReviewerIdentityCoverage bool                                `json:"complete_source_reviewer_identity_coverage"`
	ExactRoleKindTrustScope                bool                                `json:"exact_role_kind_trust_scope"`
	AuthorityEvidenceIndependent           bool                                `json:"authority_evidence_independent"`
	TrustedAuthorityRegistryBound          bool                                `json:"trusted_authority_registry_bound"`
	SemanticEvidenceTrustComplete          bool                                `json:"semantic_evidence_trust_complete"`
	CallerSemanticClaimsAuthoritative      bool                                `json:"caller_semantic_claims_authoritative"`
	StrictAdmissionSafeToDeleteEnabled     bool                                `json:"strict_admission_safe_to_delete_enabled"`
	DeletionExecutorIncluded               bool                                `json:"deletion_executor_included"`
	ImmediatePreDeleteRevalidation         bool                                `json:"immediate_pre_delete_revalidation_required"`
	Safety                                 SafetyBoundary                      `json:"safety"`
	AdmissionSHA256                        string                              `json:"admission_sha256"`
}

type semanticAuthorityRequirement struct {
	Role        string
	Kinds       map[string]struct{}
	TrustStates map[string]struct{}
}

// BuildWithSemanticAuthorityRegistry binds every source and reviewer identity
// used by the validated semantic trust/provenance admission to an exact, bounded
// typed authority-registry entry. This subgate proves complete authority-registry
// coverage only. It intentionally does not complete semantic trust and does not
// allow SAFE_TO_DELETE to survive strict admission; that requires a later,
// independently validated admission gate.
func BuildWithSemanticAuthorityRegistry(
	retentionRaw, event134Raw []byte,
	suppliedIndex workproductindex.IndexDocument,
	semanticEvidenceRaw, semanticTrustRaw, authorityRegistryRaw []byte,
) (SemanticAuthorityAdmission, error) {
	trustAdmission, err := BuildWithTrustedSemanticEvidence(retentionRaw, event134Raw, suppliedIndex, semanticEvidenceRaw, semanticTrustRaw)
	if err != nil {
		return SemanticAuthorityAdmission{}, fmt.Errorf("semantic trust admission: %w", err)
	}
	if !validUpperSHA256(trustAdmission.AdmissionSHA256) || trustAdmission.AdmissionSHA256 != semanticTrustAdmissionIdentity(trustAdmission) {
		return SemanticAuthorityAdmission{}, fmt.Errorf("semantic trust admission identity is invalid")
	}
	if !trustAdmission.SemanticTrustEvidenceBindingComplete || trustAdmission.TrustedAuthorityRegistryBound || trustAdmission.SemanticEvidenceTrustComplete || trustAdmission.StrictAdmissionSafeToDeleteEnabled || trustAdmission.DeletionExecutorIncluded || safetyBoundaryOpened(trustAdmission.Safety) {
		return SemanticAuthorityAdmission{}, fmt.Errorf("semantic trust admission boundary is invalid")
	}

	registry, err := DecodeStrictJSONBytes[SemanticAuthorityRegistry](authorityRegistryRaw)
	if err != nil {
		return SemanticAuthorityAdmission{}, fmt.Errorf("Event143 semantic authority registry: %w", err)
	}
	if registry.SchemaVersion != SemanticAuthorityRegistrySchemaVersion {
		return SemanticAuthorityAdmission{}, fmt.Errorf("unexpected semantic authority registry schema_version %q", registry.SchemaVersion)
	}
	if registry.EvaluationUnix <= 0 || registry.EvaluationUnix != trustAdmission.DerivedPlan.EvaluationUnix {
		return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority registry evaluation time mismatch")
	}
	if registry.SemanticTrustAdmissionSHA256 != trustAdmission.AdmissionSHA256 {
		return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority registry does not bind exact semantic trust admission")
	}
	if len(trustAdmission.Assertions) == 0 {
		return SemanticAuthorityAdmission{}, fmt.Errorf("semantic trust admission contains no assertions")
	}

	required := make(map[string]*semanticAuthorityRequirement, len(trustAdmission.Assertions)*2)
	independentEvidence := make(map[string]struct{}, len(trustAdmission.Assertions)*3)
	for _, assertion := range trustAdmission.Assertions {
		independentEvidence[assertion.EvidenceSHA256] = struct{}{}
		independentEvidence[assertion.SourceAttestationSHA256] = struct{}{}
		independentEvidence[assertion.ReviewEvidenceSHA256] = struct{}{}
		if err := addSemanticAuthorityRequirement(required, assertion.SourceID, SemanticAuthorityRoleSource, assertion.Kind, assertion.TrustState); err != nil {
			return SemanticAuthorityAdmission{}, err
		}
		if err := addSemanticAuthorityRequirement(required, assertion.ReviewerID, SemanticAuthorityRoleReviewer, assertion.Kind, ""); err != nil {
			return SemanticAuthorityAdmission{}, err
		}
	}
	if len(required) == 0 || len(required) > MaxSemanticAuthorityEntries {
		return SemanticAuthorityAdmission{}, fmt.Errorf("required semantic authority identity count is outside bounds")
	}
	if len(registry.Entries) != len(required) || len(registry.Entries) > MaxSemanticAuthorityEntries {
		return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority registry does not provide exact identity coverage")
	}

	entries := append([]SemanticAuthorityEntry(nil), registry.Entries...)
	for index := range entries {
		entries[index].AllowedSemanticKinds = append([]string(nil), entries[index].AllowedSemanticKinds...)
		entries[index].AllowedTrustStates = append([]string(nil), entries[index].AllowedTrustStates...)
	}
	sortSemanticAuthorityEntries(entries)

	byKey := make(map[string]SemanticAuthorityEntry, len(entries))
	roleByID := make(map[string]string, len(entries))
	seenEvidence := make(map[string]struct{}, len(entries))
	for _, entry := range entries {
		if !validOpaqueID(entry.AuthorityID) {
			return SemanticAuthorityAdmission{}, fmt.Errorf("invalid semantic authority id %q", entry.AuthorityID)
		}
		if entry.Role != SemanticAuthorityRoleSource && entry.Role != SemanticAuthorityRoleReviewer {
			return SemanticAuthorityAdmission{}, fmt.Errorf("unsupported semantic authority role %q", entry.Role)
		}
		if priorRole, exists := roleByID[entry.AuthorityID]; exists && priorRole != entry.Role {
			return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority identity %q is reused across source/reviewer roles", entry.AuthorityID)
		}
		roleByID[entry.AuthorityID] = entry.Role
		key := semanticAuthorityKey(entry.AuthorityID, entry.Role)
		if _, exists := byKey[key]; exists {
			return SemanticAuthorityAdmission{}, fmt.Errorf("duplicate semantic authority registry entry %q", key)
		}
		if !validUpperSHA256(entry.AuthorityEvidenceSHA256) {
			return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority %q has invalid authority evidence identity", entry.AuthorityID)
		}
		if _, exists := independentEvidence[entry.AuthorityEvidenceSHA256]; exists {
			return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority %q reuses semantic fact/source/review evidence", entry.AuthorityID)
		}
		if _, exists := seenEvidence[entry.AuthorityEvidenceSHA256]; exists {
			return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority evidence identity is reused across registry entries")
		}
		seenEvidence[entry.AuthorityEvidenceSHA256] = struct{}{}
		if !entry.ReviewComplete || entry.Revoked || entry.Synthetic {
			return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority %q is incomplete, revoked, or synthetic", entry.AuthorityID)
		}
		if entry.ObservedAtUnix <= 0 || entry.ObservedAtUnix > registry.EvaluationUnix || entry.TTLSeconds <= 0 || entry.TTLSeconds > MaxSemanticAuthorityTTLSeconds || entry.ObservedAtUnix > math.MaxInt64-entry.TTLSeconds || registry.EvaluationUnix > entry.ObservedAtUnix+entry.TTLSeconds {
			return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority %q is stale or has invalid bounded TTL", entry.AuthorityID)
		}
		if !strictSortedUniqueStrings(entry.AllowedSemanticKinds) || len(entry.AllowedSemanticKinds) == 0 {
			return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority %q kinds are not canonical sorted unique coverage", entry.AuthorityID)
		}
		for _, kind := range entry.AllowedSemanticKinds {
			if !validSemanticKind(kind) {
				return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority %q includes unsupported semantic kind %q", entry.AuthorityID, kind)
			}
		}
		if entry.Role == SemanticAuthorityRoleSource {
			if !strictSortedUniqueStrings(entry.AllowedTrustStates) || len(entry.AllowedTrustStates) == 0 {
				return SemanticAuthorityAdmission{}, fmt.Errorf("source authority %q lacks canonical trust-state scope", entry.AuthorityID)
			}
			for _, state := range entry.AllowedTrustStates {
				if state != SemanticTrustPrimary && state != SemanticTrustSecondary {
					return SemanticAuthorityAdmission{}, fmt.Errorf("source authority %q includes unsupported trust state %q", entry.AuthorityID, state)
				}
			}
		} else if len(entry.AllowedTrustStates) != 0 {
			return SemanticAuthorityAdmission{}, fmt.Errorf("reviewer authority %q must not declare source trust-state scope", entry.AuthorityID)
		}
		requirement, exists := required[key]
		if !exists {
			return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority registry contains unused identity %q", key)
		}
		if !exactStringSet(entry.AllowedSemanticKinds, requirement.Kinds) || !exactStringSet(entry.AllowedTrustStates, requirement.TrustStates) {
			return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority %q role/kind/trust scope does not exactly cover admitted assertions", entry.AuthorityID)
		}
		byKey[key] = entry
	}
	if len(byKey) != len(required) {
		return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority registry coverage is incomplete")
	}

	bindings := make([]SemanticAuthorityAssertionBinding, 0, len(trustAdmission.Assertions))
	for _, assertion := range trustAdmission.Assertions {
		source, sourceOK := byKey[semanticAuthorityKey(assertion.SourceID, SemanticAuthorityRoleSource)]
		reviewer, reviewerOK := byKey[semanticAuthorityKey(assertion.ReviewerID, SemanticAuthorityRoleReviewer)]
		if !sourceOK || !reviewerOK {
			return SemanticAuthorityAdmission{}, fmt.Errorf("semantic trust assertion lacks exact source/reviewer authority coverage")
		}
		bindings = append(bindings, SemanticAuthorityAssertionBinding{
			SemanticEvidenceID:              assertion.SemanticEvidenceID,
			ArtifactID:                      assertion.ArtifactID,
			Kind:                            assertion.Kind,
			EvidenceSHA256:                  assertion.EvidenceSHA256,
			SourceAuthorityID:               source.AuthorityID,
			SourceAuthorityEvidenceSHA256:   source.AuthorityEvidenceSHA256,
			ReviewerAuthorityID:             reviewer.AuthorityID,
			ReviewerAuthorityEvidenceSHA256: reviewer.AuthorityEvidenceSHA256,
		})
	}
	sortSemanticAuthorityBindings(bindings)

	plan := trustAdmission.DerivedPlan
	for _, decision := range plan.Decisions {
		if decision.DeletionAuthorized {
			return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority binding opened deletion authority")
		}
		if decision.Disposition == DispositionSafeToDelete {
			return SemanticAuthorityAdmission{}, fmt.Errorf("semantic authority binding bypassed later trusted admission gate")
		}
	}

	canonicalRegistry := registry
	canonicalRegistry.Entries = entries
	rawSum := sha256.Sum256(authorityRegistryRaw)
	result := SemanticAuthorityAdmission{
		SchemaVersion:                          SemanticAuthorityAdmissionSchemaVersion,
		Event:                                  EventNumber,
		ParentEvent:                            ParentEventNumber,
		SemanticTrustAdmissionSHA256:           trustAdmission.AdmissionSHA256,
		AuthorityRegistryRawSHA256:             upperHex(rawSum[:]),
		AuthorityRegistrySHA256:                canonicalIdentity(canonicalRegistry),
		Entries:                                entries,
		Bindings:                               bindings,
		DerivedPlan:                            plan,
		CompleteSourceReviewerIdentityCoverage: true,
		ExactRoleKindTrustScope:                true,
		AuthorityEvidenceIndependent:           true,
		TrustedAuthorityRegistryBound:          true,
		SemanticEvidenceTrustComplete:          false,
		CallerSemanticClaimsAuthoritative:      false,
		StrictAdmissionSafeToDeleteEnabled:     false,
		DeletionExecutorIncluded:               false,
		ImmediatePreDeleteRevalidation:         true,
		Safety:                                 trustAdmission.Safety,
	}
	result.AdmissionSHA256 = semanticAuthorityAdmissionIdentity(result)
	return result, nil
}

func addSemanticAuthorityRequirement(required map[string]*semanticAuthorityRequirement, authorityID, role, kind, trustState string) error {
	if !validOpaqueID(authorityID) {
		return fmt.Errorf("semantic trust assertion contains invalid authority identity %q", authorityID)
	}
	key := semanticAuthorityKey(authorityID, role)
	requirement, exists := required[key]
	if !exists {
		requirement = &semanticAuthorityRequirement{
			Role:        role,
			Kinds:       make(map[string]struct{}),
			TrustStates: make(map[string]struct{}),
		}
		required[key] = requirement
	}
	if requirement.Role != role {
		return fmt.Errorf("semantic authority requirement role drift for %q", authorityID)
	}
	requirement.Kinds[kind] = struct{}{}
	if role == SemanticAuthorityRoleSource {
		requirement.TrustStates[trustState] = struct{}{}
	}
	return nil
}

func semanticAuthorityKey(authorityID, role string) string {
	return role + "\x00" + authorityID
}

func strictSortedUniqueStrings(values []string) bool {
	for index, value := range values {
		if value == "" {
			return false
		}
		if index > 0 && values[index-1] >= value {
			return false
		}
	}
	return true
}

func exactStringSet(values []string, required map[string]struct{}) bool {
	if len(values) != len(required) {
		return false
	}
	for _, value := range values {
		if _, exists := required[value]; !exists {
			return false
		}
	}
	return true
}

func validSemanticKind(kind string) bool {
	switch kind {
	case SemanticKindInstalledState, SemanticKindReplacementCoverage, SemanticKindRollback, SemanticKindModsetFreeze:
		return true
	default:
		return false
	}
}

func sortSemanticAuthorityEntries(entries []SemanticAuthorityEntry) {
	sort.Slice(entries, func(i, j int) bool {
		if entries[i].Role != entries[j].Role {
			return entries[i].Role < entries[j].Role
		}
		return entries[i].AuthorityID < entries[j].AuthorityID
	})
}

func sortSemanticAuthorityBindings(bindings []SemanticAuthorityAssertionBinding) {
	sort.Slice(bindings, func(i, j int) bool {
		if bindings[i].SemanticEvidenceID != bindings[j].SemanticEvidenceID {
			return bindings[i].SemanticEvidenceID < bindings[j].SemanticEvidenceID
		}
		if bindings[i].SourceAuthorityID != bindings[j].SourceAuthorityID {
			return bindings[i].SourceAuthorityID < bindings[j].SourceAuthorityID
		}
		return bindings[i].ReviewerAuthorityID < bindings[j].ReviewerAuthorityID
	})
}

func semanticAuthorityAdmissionIdentity(admission SemanticAuthorityAdmission) string {
	copy := admission
	copy.AdmissionSHA256 = ""
	copy.Entries = append([]SemanticAuthorityEntry(nil), admission.Entries...)
	for index := range copy.Entries {
		copy.Entries[index].AllowedSemanticKinds = append([]string(nil), copy.Entries[index].AllowedSemanticKinds...)
		copy.Entries[index].AllowedTrustStates = append([]string(nil), copy.Entries[index].AllowedTrustStates...)
	}
	sortSemanticAuthorityEntries(copy.Entries)
	copy.Bindings = append([]SemanticAuthorityAssertionBinding(nil), admission.Bindings...)
	sortSemanticAuthorityBindings(copy.Bindings)
	return canonicalIdentity(copy)
}
