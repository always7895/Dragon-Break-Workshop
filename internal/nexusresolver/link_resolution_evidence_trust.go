package nexusresolver

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"slices"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/acquisitionmanifest"
	"skyrimmodops/supervisor/internal/jsonx"
)

const (
	NexusLinkResolutionEvidenceTrustPolicySchemaVersion        = "modops.post-event181-nexus-link-resolution-evidence-trust-policy.v1"
	NexusLinkResolutionEvidenceTrustBindingSchemaVersion       = "modops.post-event181-nexus-link-resolution-evidence-trust-binding.v1"
	NexusLinkResolutionClaimSubject                            = "NEXUS_LINK_RESOLUTION_CLAIM"
	maxNexusLinkResolutionEvidenceTrustTTLSeconds        int64 = 31536000
)

type NexusLinkResolutionEvidenceTrustPolicy struct {
	SchemaVersion         string   `json:"schema_version"`
	TrustRootSHA256       string   `json:"trust_root_sha256"`
	TrustedProducerSHA256 []string `json:"trusted_producer_sha256"`
	TrustedReviewerSHA256 []string `json:"trusted_reviewer_sha256"`
	MaximumTTLSeconds     int64    `json:"maximum_ttl_seconds"`
	PolicySHA256          string   `json:"policy_sha256"`
}

type NexusLinkResolutionEvidenceAttestation struct {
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

type NexusLinkResolutionEvidenceTrustBinding struct {
	SchemaVersion                         string                                   `json:"schema_version"`
	ProposalDocumentSHA256                string                                   `json:"proposal_document_sha256"`
	SelectionDocumentSHA256               string                                   `json:"selection_document_sha256"`
	AcquisitionManifestDocumentSHA256     string                                   `json:"acquisition_manifest_document_sha256"`
	AcquisitionManifestTrustBindingSHA256 string                                   `json:"acquisition_manifest_trust_binding_sha256"`
	LinkResolutionDocumentSHA256          string                                   `json:"link_resolution_document_sha256"`
	LinkResolutionSemanticSHA256          string                                   `json:"link_resolution_semantic_sha256"`
	EvaluationUnix                        int64                                    `json:"evaluation_unix"`
	Policy                                NexusLinkResolutionEvidenceTrustPolicy   `json:"policy"`
	Attestations                          []NexusLinkResolutionEvidenceAttestation `json:"attestations"`
	DevelopmentOnly                       bool                                     `json:"development_only"`
	ProposalOnly                          bool                                     `json:"proposal_only"`
	ReadOnly                              bool                                     `json:"read_only"`
	ProviderCallsAuthorized               bool                                     `json:"provider_calls_authorized"`
	DownloadAuthorized                    bool                                     `json:"download_authorized"`
	RuntimeActionAuthorized               bool                                     `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized              bool                                     `json:"runtime_capture_authorized"`
	GameOrMO2AccessAuthorized             bool                                     `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized          bool                                     `json:"filesystem_mutation_authorized"`
	CapacityConsumptionAuthorized         bool                                     `json:"capacity_consumption_authorized"`
	BindingSHA256                         string                                   `json:"binding_sha256"`
}

type nexusLinkResolutionTrustSubject struct {
	CandidateID string
	ClaimSHA256 string
}

type nexusLinkResolutionClaim struct {
	SchemaVersion             string `json:"schema_version"`
	Provider                  string `json:"provider"`
	GameDomain                string `json:"game_domain"`
	AcquisitionManifestSHA256 string `json:"acquisition_manifest_sha256"`
	ProposalOnly              bool   `json:"proposal_only"`
	ProviderCallsMade         bool   `json:"provider_calls_made"`
	EphemeralLinksResolved    bool   `json:"ephemeral_download_links_resolved"`
	DownloadURLsPersisted     bool   `json:"download_urls_persisted"`
	DownloadAuthorized        bool   `json:"mod_download_authorized"`
	FormalProfileWrite        bool   `json:"formal_profile_write_authorized"`
	ModActivation             bool   `json:"mod_activation_authorized"`
	LOOTApply                 bool   `json:"loot_apply_authorized"`
	LoadOrderApply            bool   `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation  bool   `json:"cloud_automatic_invocation"`
	Entry                     Entry  `json:"entry"`
}

func SealNexusLinkResolutionEvidenceTrustPolicy(policy NexusLinkResolutionEvidenceTrustPolicy) (NexusLinkResolutionEvidenceTrustPolicy, error) {
	if policy.SchemaVersion != NexusLinkResolutionEvidenceTrustPolicySchemaVersion {
		return NexusLinkResolutionEvidenceTrustPolicy{}, fmt.Errorf("unexpected Nexus link resolution trust policy schema %q", policy.SchemaVersion)
	}
	root, ok := canonicalNexusLinkResolutionTrustSHA(policy.TrustRootSHA256)
	if !ok {
		return NexusLinkResolutionEvidenceTrustPolicy{}, fmt.Errorf("trust root identity is malformed")
	}
	producers, err := canonicalNexusLinkResolutionTrustSHASet(policy.TrustedProducerSHA256)
	if err != nil {
		return NexusLinkResolutionEvidenceTrustPolicy{}, fmt.Errorf("trusted producers: %w", err)
	}
	reviewers, err := canonicalNexusLinkResolutionTrustSHASet(policy.TrustedReviewerSHA256)
	if err != nil {
		return NexusLinkResolutionEvidenceTrustPolicy{}, fmt.Errorf("trusted reviewers: %w", err)
	}
	if len(producers) == 0 || len(reviewers) == 0 || len(producers) > 32 || len(reviewers) > 32 || policy.MaximumTTLSeconds <= 0 || policy.MaximumTTLSeconds > maxNexusLinkResolutionEvidenceTrustTTLSeconds {
		return NexusLinkResolutionEvidenceTrustPolicy{}, fmt.Errorf("trusted identity or TTL cardinality is invalid")
	}
	seen := map[string]struct{}{root: {}}
	for _, identity := range append(append([]string(nil), producers...), reviewers...) {
		if _, exists := seen[identity]; exists {
			return NexusLinkResolutionEvidenceTrustPolicy{}, fmt.Errorf("trust-root, producer, and reviewer identities must be independent")
		}
		seen[identity] = struct{}{}
	}
	sealed := NexusLinkResolutionEvidenceTrustPolicy{SchemaVersion: policy.SchemaVersion, TrustRootSHA256: root, TrustedProducerSHA256: producers, TrustedReviewerSHA256: reviewers, MaximumTTLSeconds: policy.MaximumTTLSeconds}
	sealed.PolicySHA256 = hashNexusLinkResolutionTrustValue(sealed)
	return sealed, nil
}

func SealNexusLinkResolutionEvidenceAttestation(policy NexusLinkResolutionEvidenceTrustPolicy, attestation NexusLinkResolutionEvidenceAttestation) (NexusLinkResolutionEvidenceAttestation, error) {
	if err := validateSealedNexusLinkResolutionEvidenceTrustPolicy(policy); err != nil {
		return NexusLinkResolutionEvidenceAttestation{}, err
	}
	claim, ok := canonicalNexusLinkResolutionTrustSHA(attestation.ClaimSHA256)
	if !ok {
		return NexusLinkResolutionEvidenceAttestation{}, fmt.Errorf("link resolution claim identity is malformed")
	}
	producer, ok := canonicalNexusLinkResolutionTrustSHA(attestation.ProducerSHA256)
	if !ok {
		return NexusLinkResolutionEvidenceAttestation{}, fmt.Errorf("producer identity is malformed")
	}
	reviewer, ok := canonicalNexusLinkResolutionTrustSHA(attestation.ReviewerSHA256)
	if !ok {
		return NexusLinkResolutionEvidenceAttestation{}, fmt.Errorf("reviewer identity is malformed")
	}
	sealed := NexusLinkResolutionEvidenceAttestation{SubjectType: attestation.SubjectType, CandidateID: attestation.CandidateID, ClaimSHA256: claim, PolicySHA256: policy.PolicySHA256, ProducerSHA256: producer, ReviewerSHA256: reviewer, CompletedUnix: attestation.CompletedUnix, ReviewedUnix: attestation.ReviewedUnix, ExpiresUnix: attestation.ExpiresUnix, IndependentReview: attestation.IndependentReview}
	sealed.AttestationSHA256 = hashNexusLinkResolutionTrustValue(sealed)
	return sealed, nil
}

func BuildNexusLinkResolutionEvidenceTrustBinding(proposalBytes, selectionBytes, manifestBytes, resolutionBytes []byte, manifestTrust acquisitionmanifest.AcquisitionFileSelectionEvidenceTrustBinding, manifestEvaluationUnix, evaluationUnix int64, policy NexusLinkResolutionEvidenceTrustPolicy, attestations []NexusLinkResolutionEvidenceAttestation) (NexusLinkResolutionEvidenceTrustBinding, error) {
	if evaluationUnix <= 0 || manifestEvaluationUnix <= 0 || manifestEvaluationUnix > evaluationUnix {
		return NexusLinkResolutionEvidenceTrustBinding{}, fmt.Errorf("evaluation chronology is invalid")
	}
	var manifest acquisitionmanifest.Result
	if err := jsonx.DecodeOneUnique(manifestBytes, &manifest, true, true); err != nil {
		return NexusLinkResolutionEvidenceTrustBinding{}, fmt.Errorf("acquisition manifest JSON ambiguity: %w", err)
	}
	if err := acquisitionmanifest.ValidateAcquisitionFileSelectionEvidenceTrustBinding(manifestTrust, proposalBytes, selectionBytes, manifest, manifestEvaluationUnix); err != nil {
		return NexusLinkResolutionEvidenceTrustBinding{}, fmt.Errorf("acquisition manifest trust prerequisite: %w", err)
	}
	var resolution Result
	if err := jsonx.DecodeOneUnique(resolutionBytes, &resolution, true, true); err != nil {
		return NexusLinkResolutionEvidenceTrustBinding{}, fmt.Errorf("link resolution JSON ambiguity: %w", err)
	}
	if err := validateNexusLinkResolutionTrustResult(manifestBytes, manifest, resolution); err != nil {
		return NexusLinkResolutionEvidenceTrustBinding{}, err
	}
	if err := validateSealedNexusLinkResolutionEvidenceTrustPolicy(policy); err != nil {
		return NexusLinkResolutionEvidenceTrustBinding{}, err
	}
	subjects := nexusLinkResolutionTrustSubjects(resolution)
	if len(subjects) == 0 || len(attestations) != len(subjects) {
		return NexusLinkResolutionEvidenceTrustBinding{}, fmt.Errorf("link resolution attestation coverage is not exact")
	}
	bound := append([]NexusLinkResolutionEvidenceAttestation(nil), attestations...)
	for index, subject := range subjects {
		attestation := bound[index]
		if attestation.SubjectType != NexusLinkResolutionClaimSubject || attestation.CandidateID != subject.CandidateID || attestation.ClaimSHA256 != subject.ClaimSHA256 {
			return NexusLinkResolutionEvidenceTrustBinding{}, fmt.Errorf("link resolution attestation %d subject or claim binding drifted", index)
		}
		if attestation.PolicySHA256 != policy.PolicySHA256 || !attestation.IndependentReview || attestation.ProducerSHA256 == attestation.ReviewerSHA256 || !slices.Contains(policy.TrustedProducerSHA256, attestation.ProducerSHA256) || !slices.Contains(policy.TrustedReviewerSHA256, attestation.ReviewerSHA256) {
			return NexusLinkResolutionEvidenceTrustBinding{}, fmt.Errorf("link resolution attestation %d trust or independence is invalid", index)
		}
		if attestation.CompletedUnix <= 0 || attestation.CompletedUnix > attestation.ReviewedUnix || attestation.ReviewedUnix > evaluationUnix || attestation.ExpiresUnix <= evaluationUnix || attestation.ExpiresUnix <= attestation.ReviewedUnix || attestation.ExpiresUnix-attestation.ReviewedUnix > policy.MaximumTTLSeconds {
			return NexusLinkResolutionEvidenceTrustBinding{}, fmt.Errorf("link resolution attestation %d chronology or freshness is invalid", index)
		}
		identity := attestation
		identity.AttestationSHA256 = ""
		if !validNexusLinkResolutionTrustSHA(attestation.AttestationSHA256) || attestation.AttestationSHA256 != hashNexusLinkResolutionTrustValue(identity) {
			return NexusLinkResolutionEvidenceTrustBinding{}, fmt.Errorf("link resolution attestation %d identity drifted", index)
		}
	}
	binding := NexusLinkResolutionEvidenceTrustBinding{SchemaVersion: NexusLinkResolutionEvidenceTrustBindingSchemaVersion, ProposalDocumentSHA256: sha256NexusLinkResolutionTrustBytes(proposalBytes), SelectionDocumentSHA256: sha256NexusLinkResolutionTrustBytes(selectionBytes), AcquisitionManifestDocumentSHA256: sha256NexusLinkResolutionTrustBytes(manifestBytes), AcquisitionManifestTrustBindingSHA256: manifestTrust.BindingSHA256, LinkResolutionDocumentSHA256: sha256NexusLinkResolutionTrustBytes(resolutionBytes), LinkResolutionSemanticSHA256: hashNexusLinkResolutionTrustValue(resolution), EvaluationUnix: evaluationUnix, Policy: policy, Attestations: bound, DevelopmentOnly: true, ProposalOnly: true, ReadOnly: true}
	binding.BindingSHA256 = nexusLinkResolutionEvidenceTrustBindingIdentity(binding)
	return binding, nil
}

func ValidateNexusLinkResolutionEvidenceTrustBinding(binding NexusLinkResolutionEvidenceTrustBinding, proposalBytes, selectionBytes, manifestBytes, resolutionBytes []byte, manifestTrust acquisitionmanifest.AcquisitionFileSelectionEvidenceTrustBinding, manifestEvaluationUnix, evaluationUnix int64) error {
	expected, err := BuildNexusLinkResolutionEvidenceTrustBinding(proposalBytes, selectionBytes, manifestBytes, resolutionBytes, manifestTrust, manifestEvaluationUnix, evaluationUnix, binding.Policy, binding.Attestations)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(binding, expected) || !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly || binding.ProviderCallsAuthorized || binding.DownloadAuthorized || binding.RuntimeActionAuthorized || binding.RuntimeCaptureAuthorized || binding.GameOrMO2AccessAuthorized || binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized || !validNexusLinkResolutionTrustSHA(binding.BindingSHA256) {
		return fmt.Errorf("link resolution trust binding identity or safety boundary drifted")
	}
	return nil
}

func validateNexusLinkResolutionTrustResult(manifestBytes []byte, manifest acquisitionmanifest.Result, resolution Result) error {
	if err := validateManifest(manifest); err != nil {
		return err
	}
	if resolution.SchemaVersion != SchemaVersion || resolution.Provider != manifest.Provider || resolution.GameDomain != manifest.GameDomain || resolution.AcquisitionManifestSHA256 != sha256NexusLinkResolutionTrustBytes(manifestBytes) {
		return fmt.Errorf("link resolution receipt identity or acquisition binding is invalid")
	}
	if !resolution.ProposalOnly || !resolution.ProviderCallsMade || !resolution.EphemeralLinksResolved || resolution.DownloadURLsPersisted || resolution.DownloadAuthorized || resolution.FormalProfileWrite || resolution.ModActivation || resolution.LOOTApply || resolution.LoadOrderApply || resolution.CloudAutomaticInvocation {
		return fmt.Errorf("link resolution receipt safety boundary is invalid")
	}
	manifestEntries := make(map[string]acquisitionmanifest.Entry, len(manifest.Entries))
	for _, entry := range manifest.Entries {
		manifestEntries[entry.CandidateID] = entry
	}
	if len(resolution.Entries) != len(manifestEntries) || len(resolution.Entries) == 0 {
		return fmt.Errorf("link resolution receipt coverage is not exact")
	}
	seen := make(map[string]struct{}, len(resolution.Entries))
	for _, entry := range resolution.Entries {
		manifestEntry, ok := manifestEntries[entry.CandidateID]
		if !ok || entry.GameScopedID != manifestEntry.GameScopedID || entry.FileID != manifestEntry.FileID || entry.LinkCount <= 0 || !validNexusLinkResolutionTrustSHA(entry.LinkSetSHA256) || len(entry.URLs) != 0 {
			return fmt.Errorf("link resolution receipt claim is incomplete or drifted for %q", entry.CandidateID)
		}
		if _, exists := seen[entry.CandidateID]; exists {
			return fmt.Errorf("link resolution receipt repeats candidate %q", entry.CandidateID)
		}
		seen[entry.CandidateID] = struct{}{}
	}
	return nil
}

func nexusLinkResolutionTrustSubjects(result Result) []nexusLinkResolutionTrustSubject {
	entries := append([]Entry(nil), result.Entries...)
	sort.Slice(entries, func(i, j int) bool { return entries[i].CandidateID < entries[j].CandidateID })
	subjects := make([]nexusLinkResolutionTrustSubject, 0, len(entries))
	for _, entry := range entries {
		claim := nexusLinkResolutionClaim{SchemaVersion: result.SchemaVersion, Provider: result.Provider, GameDomain: result.GameDomain, AcquisitionManifestSHA256: result.AcquisitionManifestSHA256, ProposalOnly: result.ProposalOnly, ProviderCallsMade: result.ProviderCallsMade, EphemeralLinksResolved: result.EphemeralLinksResolved, DownloadURLsPersisted: result.DownloadURLsPersisted, DownloadAuthorized: result.DownloadAuthorized, FormalProfileWrite: result.FormalProfileWrite, ModActivation: result.ModActivation, LOOTApply: result.LOOTApply, LoadOrderApply: result.LoadOrderApply, CloudAutomaticInvocation: result.CloudAutomaticInvocation, Entry: entry}
		subjects = append(subjects, nexusLinkResolutionTrustSubject{CandidateID: entry.CandidateID, ClaimSHA256: hashNexusLinkResolutionTrustValue(claim)})
	}
	return subjects
}

func validateSealedNexusLinkResolutionEvidenceTrustPolicy(policy NexusLinkResolutionEvidenceTrustPolicy) error {
	sealed, err := SealNexusLinkResolutionEvidenceTrustPolicy(policy)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(policy, sealed) || !validNexusLinkResolutionTrustSHA(policy.PolicySHA256) {
		return fmt.Errorf("link resolution trust policy is not canonically sealed")
	}
	return nil
}

func canonicalNexusLinkResolutionTrustSHASet(values []string) ([]string, error) {
	result := make([]string, len(values))
	for index, value := range values {
		canonical, ok := canonicalNexusLinkResolutionTrustSHA(value)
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

func canonicalNexusLinkResolutionTrustSHA(value string) (string, bool) {
	if strings.TrimSpace(value) != value {
		return "", false
	}
	value = strings.ToUpper(value)
	return value, validNexusLinkResolutionTrustSHA(value)
}

func validNexusLinkResolutionTrustSHA(value string) bool {
	if len(value) != 64 || value != strings.ToUpper(value) {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func nexusLinkResolutionEvidenceTrustBindingIdentity(binding NexusLinkResolutionEvidenceTrustBinding) string {
	binding.BindingSHA256 = ""
	return hashNexusLinkResolutionTrustValue(binding)
}

func sha256NexusLinkResolutionTrustBytes(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func hashNexusLinkResolutionTrustValue(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	return sha256NexusLinkResolutionTrustBytes(raw)
}
