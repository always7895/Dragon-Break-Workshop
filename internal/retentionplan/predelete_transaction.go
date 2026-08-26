package retentionplan

import (
	"fmt"
	"math"
	"sort"

	"skyrimmodops/supervisor/internal/workproductindex"
)

const (
	PreDeleteDeletionTransactionProposalSchemaVersion          = "modops.event143-predelete-deletion-transaction-proposal.v1"
	PreDeleteDeletionTransactionAdmissionSchemaVersion         = "modops.event143-predelete-deletion-transaction-proposal-admission.v1"
	PreDeleteDeletionOperationExactArtifact                    = "delete_exact_artifact"
	PreDeleteDeletionCompareModeExactIdentityBeforeWrite       = "exact_identity_compare_before_write"
	MaxPreDeleteDeletionTransactionTTLSeconds            int64 = 60
)

type PreDeleteDeletionTransactionItem struct {
	ArtifactID                   string `json:"artifact_id"`
	ArtifactKind                 string `json:"artifact_kind"`
	WorkProductID                string `json:"work_product_id,omitempty"`
	ExpectedSourceIdentitySHA256 string `json:"expected_source_identity_sha256"`
	ExpectedContentSHA256        string `json:"expected_content_sha256"`
	ExpectedArtifactInputSHA256  string `json:"expected_artifact_input_sha256"`
	TrustedPlanSHA256            string `json:"trusted_plan_sha256"`
	ObservationEvidenceSHA256    string `json:"observation_evidence_sha256"`
	AuthorizationEvidenceSHA256  string `json:"authorization_evidence_sha256"`
	ProvenanceEvidenceSHA256     string `json:"provenance_evidence_sha256"`
	ReviewEvidenceSHA256         string `json:"review_evidence_sha256"`
	Operation                    string `json:"operation"`
	CompareMode                  string `json:"compare_mode"`
	CompareBeforeWriteRequired   bool   `json:"compare_before_write_required"`
	ExternalLeaseCASRequired     bool   `json:"external_lease_cas_required"`
	DeletionAuthorized           bool   `json:"deletion_authorized"`
	FilesystemMutationAuthorized bool   `json:"filesystem_mutation_authorized"`
}

type PreDeleteDeletionTransactionProposal struct {
	SchemaVersion                           string                             `json:"schema_version"`
	Event                                   int                                `json:"event"`
	ParentEvent                             int                                `json:"parent_event"`
	ObservationAuthorizationAdmissionSHA256 string                             `json:"observation_authorization_admission_sha256"`
	ObservationResultSHA256                 string                             `json:"observation_result_sha256"`
	AuthorizationSHA256                     string                             `json:"authorization_sha256"`
	ProposedAtUnix                          int64                              `json:"proposed_at_unix"`
	TTLSeconds                              int64                              `json:"ttl_seconds"`
	Items                                   []PreDeleteDeletionTransactionItem `json:"items"`
	CompleteMatchedObservationAccounting    bool                               `json:"complete_matched_observation_accounting"`
	AllIdentitiesMatchedRequired            bool                               `json:"all_identities_matched_required"`
	ExactIdentityCompareBeforeWriteRequired bool                               `json:"exact_identity_compare_before_write_required"`
	ExternalLeaseCASRequired                bool                               `json:"external_lease_cas_required"`
	ExternalExecutionAuthorizationRequired  bool                               `json:"external_execution_authorization_required"`
	TransactionReadyForExecution            bool                               `json:"transaction_ready_for_execution"`
	DeletionAuthorized                      bool                               `json:"deletion_authorized"`
	FilesystemMutationAuthorized            bool                               `json:"filesystem_mutation_authorized"`
	DeletionExecutorIncluded                bool                               `json:"deletion_executor_included"`
	Safety                                  SafetyBoundary                     `json:"safety"`
	ProposalSHA256                          string                             `json:"proposal_sha256"`
}

type PreDeleteDeletionTransactionAdmission struct {
	SchemaVersion                           string                             `json:"schema_version"`
	Event                                   int                                `json:"event"`
	ParentEvent                             int                                `json:"parent_event"`
	ObservationAuthorizationAdmissionSHA256 string                             `json:"observation_authorization_admission_sha256"`
	ObservationResultSHA256                 string                             `json:"observation_result_sha256"`
	AuthorizationSHA256                     string                             `json:"authorization_sha256"`
	ProposalDocumentSHA256                  string                             `json:"proposal_document_sha256"`
	ProposalSHA256                          string                             `json:"proposal_sha256"`
	AdmissionUnix                           int64                              `json:"admission_unix"`
	Items                                   []PreDeleteDeletionTransactionItem `json:"items"`
	ArtifactCount                           int                                `json:"artifact_count"`
	FreshWithinObservationWindow            bool                               `json:"fresh_within_observation_window"`
	CompleteMatchedObservationAccounting    bool                               `json:"complete_matched_observation_accounting"`
	ExactObservationAndAuthorizationBinding bool                               `json:"exact_observation_and_authorization_binding"`
	AllIdentitiesMatched                    bool                               `json:"all_identities_matched"`
	CompareBeforeWriteRequired              bool                               `json:"compare_before_write_required"`
	ExternalLeaseCASRequired                bool                               `json:"external_lease_cas_required"`
	ProposalAdmissible                      bool                               `json:"proposal_admissible"`
	ExternalExecutionAuthorizationRequired  bool                               `json:"external_execution_authorization_required"`
	TransactionReadyForExecution            bool                               `json:"transaction_ready_for_execution"`
	DeletionAuthorized                      bool                               `json:"deletion_authorized"`
	FilesystemMutationAuthorized            bool                               `json:"filesystem_mutation_authorized"`
	DeletionExecutorIncluded                bool                               `json:"deletion_executor_included"`
	Safety                                  SafetyBoundary                     `json:"safety"`
	AdmissionSHA256                         string                             `json:"admission_sha256"`
}

// BuildPreDeleteDeletionTransactionProposal derives an execution-neutral deletion
// transaction proposal only from an exact, fresh, fully matched and externally
// authorized pre-delete observation chain. The proposal is evidence for a future
// separately authorized transaction only: it requires compare-before-write and an
// external lease CAS, includes no executor, and grants no filesystem mutation or
// deletion authority.
func BuildPreDeleteDeletionTransactionProposal(
	retentionRaw, event134Raw []byte,
	suppliedIndex workproductindex.IndexDocument,
	semanticEvidenceRaw, semanticTrustRaw, authorityRegistryRaw, observationResultRaw, observationAuthorizationRaw []byte,
	observationAdmissionUnix, proposedAtUnix, ttlSeconds int64,
) (PreDeleteDeletionTransactionProposal, error) {
	authority, err := AdmitPreDeleteObservationAuthorization(
		retentionRaw,
		event134Raw,
		suppliedIndex,
		semanticEvidenceRaw,
		semanticTrustRaw,
		authorityRegistryRaw,
		observationResultRaw,
		observationAuthorizationRaw,
		observationAdmissionUnix,
	)
	if err != nil {
		return PreDeleteDeletionTransactionProposal{}, fmt.Errorf("observation authorization admission: %w", err)
	}
	if !validUpperSHA256(authority.AdmissionSHA256) || authority.AdmissionSHA256 != preDeleteObservationAuthorizationAdmissionIdentity(authority) {
		return PreDeleteDeletionTransactionProposal{}, fmt.Errorf("observation authorization admission identity is invalid")
	}
	if !authority.CompleteExecutedObservationCoverage || !authority.ExactObservationSubjectBinding || !authority.AuthorizationPredatesObservation || !authority.IndependentObserverReviewer || !authority.IndependentEvidenceIdentities || !authority.ExternalAuthorizationSemanticsVerified || !authority.AllIdentitiesMatched || !authority.MismatchOrUnavailableFailsClosed || !authority.ExternalObservationClaimOnly || authority.ObservationExecutedByThisGate || authority.GameMO2ReadAuthorizedByThisGate || authority.FutureDeletionTransactionReady || authority.DeletionAuthorized || authority.DeletionExecutorIncluded || authority.FilesystemMutationAuthorized || safetyBoundaryOpened(authority.Safety) {
		return PreDeleteDeletionTransactionProposal{}, fmt.Errorf("observation authorization admission is not eligible for a transaction proposal")
	}

	request, err := BuildPreDeleteIdentityRevalidationRequest(
		retentionRaw,
		event134Raw,
		suppliedIndex,
		semanticEvidenceRaw,
		semanticTrustRaw,
		authorityRegistryRaw,
	)
	if err != nil {
		return PreDeleteDeletionTransactionProposal{}, fmt.Errorf("pre-delete revalidation request: %w", err)
	}
	result, err := DecodeStrictJSONBytes[PreDeleteIdentityObservationResult](observationResultRaw)
	if err != nil {
		return PreDeleteDeletionTransactionProposal{}, fmt.Errorf("decode exact observation result: %w", err)
	}
	authorization, err := DecodeStrictJSONBytes[PreDeleteObservationAuthorization](observationAuthorizationRaw)
	if err != nil {
		return PreDeleteDeletionTransactionProposal{}, fmt.Errorf("decode exact observation authorization: %w", err)
	}
	if result.ResultSHA256 != authority.ObservationResultSHA256 || authorization.AuthorizationSHA256 != authority.AuthorizationSHA256 || authorization.ObservationAdmissionSHA256 != authority.ObservationAdmissionSHA256 {
		return PreDeleteDeletionTransactionProposal{}, fmt.Errorf("upstream observation or authorization bytes do not reconstruct the admitted identities")
	}
	if len(request.Items) == 0 || len(request.Items) != len(result.Items) || len(request.Items) != len(authorization.Records) || len(request.Items) > MaxArtifacts {
		return PreDeleteDeletionTransactionProposal{}, fmt.Errorf("transaction proposal upstream accounting mismatch")
	}
	if proposedAtUnix <= 0 || proposedAtUnix < observationAdmissionUnix || proposedAtUnix < result.ObservedUnix {
		return PreDeleteDeletionTransactionProposal{}, fmt.Errorf("transaction proposal time is invalid")
	}
	if ttlSeconds <= 0 || ttlSeconds > MaxPreDeleteDeletionTransactionTTLSeconds || proposedAtUnix > math.MaxInt64-ttlSeconds {
		return PreDeleteDeletionTransactionProposal{}, fmt.Errorf("transaction proposal TTL is invalid")
	}
	observationExpiry := result.ObservedUnix + MaxPreDeleteObservationAgeSeconds
	if result.ObservedUnix > math.MaxInt64-MaxPreDeleteObservationAgeSeconds || proposedAtUnix > observationExpiry || proposedAtUnix+ttlSeconds > observationExpiry {
		return PreDeleteDeletionTransactionProposal{}, fmt.Errorf("transaction proposal exceeds the admitted observation freshness window")
	}

	authorizationByArtifact := make(map[string]PreDeleteObservationAuthorizationRecord, len(authorization.Records))
	for _, record := range authorization.Records {
		authorizationByArtifact[record.RequestedArtifactID] = record
	}
	items := make([]PreDeleteDeletionTransactionItem, 0, len(request.Items))
	for index, requestItem := range request.Items {
		resultItem := result.Items[index]
		record, ok := authorizationByArtifact[requestItem.ArtifactID]
		if !ok || resultItem.RequestedArtifactID != requestItem.ArtifactID || resultItem.Status != PreDeleteObservationMatched || !resultItem.ObservationExecuted {
			return PreDeleteDeletionTransactionProposal{}, fmt.Errorf("transaction proposal requires exact matched executed observation coverage")
		}
		if resultItem.ObservedArtifactID != requestItem.ArtifactID || resultItem.ObservedArtifactKind != requestItem.ArtifactKind || resultItem.ObservedWorkProductID != requestItem.WorkProductID || resultItem.ObservedSourceIdentitySHA256 != requestItem.ExpectedSourceIdentitySHA256 || resultItem.ObservedContentSHA256 != requestItem.ExpectedContentSHA256 || resultItem.ObservedArtifactInputSHA256 != requestItem.ExpectedArtifactInputSHA256 || resultItem.BoundTrustedPlanSHA256 != requestItem.TrustedPlanSHA256 || record.ObservationEvidenceSHA256 != resultItem.ObservationEvidenceSHA256 || record.ObservationStatus != PreDeleteObservationMatched {
			return PreDeleteDeletionTransactionProposal{}, fmt.Errorf("transaction proposal upstream subject identity mismatch")
		}
		items = append(items, PreDeleteDeletionTransactionItem{
			ArtifactID:                   requestItem.ArtifactID,
			ArtifactKind:                 requestItem.ArtifactKind,
			WorkProductID:                requestItem.WorkProductID,
			ExpectedSourceIdentitySHA256: requestItem.ExpectedSourceIdentitySHA256,
			ExpectedContentSHA256:        requestItem.ExpectedContentSHA256,
			ExpectedArtifactInputSHA256:  requestItem.ExpectedArtifactInputSHA256,
			TrustedPlanSHA256:            requestItem.TrustedPlanSHA256,
			ObservationEvidenceSHA256:    resultItem.ObservationEvidenceSHA256,
			AuthorizationEvidenceSHA256:  record.AuthorizationEvidenceSHA256,
			ProvenanceEvidenceSHA256:     record.ProvenanceEvidenceSHA256,
			ReviewEvidenceSHA256:         record.ReviewEvidenceSHA256,
			Operation:                    PreDeleteDeletionOperationExactArtifact,
			CompareMode:                  PreDeleteDeletionCompareModeExactIdentityBeforeWrite,
			CompareBeforeWriteRequired:   true,
			ExternalLeaseCASRequired:     true,
			DeletionAuthorized:           false,
			FilesystemMutationAuthorized: false,
		})
	}
	sort.Slice(items, func(i, j int) bool { return items[i].ArtifactID < items[j].ArtifactID })
	for index := 1; index < len(items); index++ {
		if items[index-1].ArtifactID >= items[index].ArtifactID {
			return PreDeleteDeletionTransactionProposal{}, fmt.Errorf("transaction proposal artifacts are not strictly sorted and unique")
		}
	}

	proposal := PreDeleteDeletionTransactionProposal{
		SchemaVersion:                           PreDeleteDeletionTransactionProposalSchemaVersion,
		Event:                                   EventNumber,
		ParentEvent:                             ParentEventNumber,
		ObservationAuthorizationAdmissionSHA256: authority.AdmissionSHA256,
		ObservationResultSHA256:                 authority.ObservationResultSHA256,
		AuthorizationSHA256:                     authority.AuthorizationSHA256,
		ProposedAtUnix:                          proposedAtUnix,
		TTLSeconds:                              ttlSeconds,
		Items:                                   items,
		CompleteMatchedObservationAccounting:    true,
		AllIdentitiesMatchedRequired:            true,
		ExactIdentityCompareBeforeWriteRequired: true,
		ExternalLeaseCASRequired:                true,
		ExternalExecutionAuthorizationRequired:  true,
		TransactionReadyForExecution:            false,
		DeletionAuthorized:                      false,
		FilesystemMutationAuthorized:            false,
		DeletionExecutorIncluded:                false,
		Safety:                                  authority.Safety,
	}
	proposal.ProposalSHA256 = preDeleteDeletionTransactionProposalIdentity(proposal)
	return proposal, nil
}

// AdmitPreDeleteDeletionTransactionProposal strictly admits a separately encoded
// proposal by independently rebuilding it from the exact validated observation
// authorization chain. Admission means only that the proposal is internally and
// evidentially consistent; execution, mutation and deletion remain unauthorized.
func AdmitPreDeleteDeletionTransactionProposal(
	retentionRaw, event134Raw []byte,
	suppliedIndex workproductindex.IndexDocument,
	semanticEvidenceRaw, semanticTrustRaw, authorityRegistryRaw, observationResultRaw, observationAuthorizationRaw, proposalRaw []byte,
	observationAdmissionUnix, admissionUnix int64,
) (PreDeleteDeletionTransactionAdmission, error) {
	proposal, err := DecodeStrictJSONBytes[PreDeleteDeletionTransactionProposal](proposalRaw)
	if err != nil {
		return PreDeleteDeletionTransactionAdmission{}, fmt.Errorf("transaction proposal admission: %w", err)
	}
	if proposal.SchemaVersion != PreDeleteDeletionTransactionProposalSchemaVersion || proposal.Event != EventNumber || proposal.ParentEvent != ParentEventNumber {
		return PreDeleteDeletionTransactionAdmission{}, fmt.Errorf("unexpected transaction proposal identity")
	}
	if !validUpperSHA256(proposal.ProposalSHA256) || proposal.ProposalSHA256 != preDeleteDeletionTransactionProposalIdentity(proposal) {
		return PreDeleteDeletionTransactionAdmission{}, fmt.Errorf("transaction proposal semantic identity is invalid")
	}
	if proposal.ProposedAtUnix <= 0 || proposal.TTLSeconds <= 0 || proposal.TTLSeconds > MaxPreDeleteDeletionTransactionTTLSeconds || proposal.ProposedAtUnix > math.MaxInt64-proposal.TTLSeconds {
		return PreDeleteDeletionTransactionAdmission{}, fmt.Errorf("transaction proposal time or TTL is invalid")
	}
	if admissionUnix < proposal.ProposedAtUnix || admissionUnix > proposal.ProposedAtUnix+proposal.TTLSeconds {
		return PreDeleteDeletionTransactionAdmission{}, fmt.Errorf("transaction proposal admission is outside its bounded TTL")
	}
	expected, err := BuildPreDeleteDeletionTransactionProposal(
		retentionRaw,
		event134Raw,
		suppliedIndex,
		semanticEvidenceRaw,
		semanticTrustRaw,
		authorityRegistryRaw,
		observationResultRaw,
		observationAuthorizationRaw,
		observationAdmissionUnix,
		proposal.ProposedAtUnix,
		proposal.TTLSeconds,
	)
	if err != nil {
		return PreDeleteDeletionTransactionAdmission{}, fmt.Errorf("rebuild transaction proposal: %w", err)
	}
	if expected.ProposalSHA256 != proposal.ProposalSHA256 {
		return PreDeleteDeletionTransactionAdmission{}, fmt.Errorf("transaction proposal does not reconstruct from exact upstream evidence")
	}
	if !proposal.CompleteMatchedObservationAccounting || !proposal.AllIdentitiesMatchedRequired || !proposal.ExactIdentityCompareBeforeWriteRequired || !proposal.ExternalLeaseCASRequired || !proposal.ExternalExecutionAuthorizationRequired || proposal.TransactionReadyForExecution || proposal.DeletionAuthorized || proposal.FilesystemMutationAuthorized || proposal.DeletionExecutorIncluded || safetyBoundaryOpened(proposal.Safety) {
		return PreDeleteDeletionTransactionAdmission{}, fmt.Errorf("transaction proposal boundary is invalid")
	}
	for _, item := range proposal.Items {
		if !validOpaqueID(item.ArtifactID) || !validArtifactKind(item.ArtifactKind) || !validUpperSHA256(item.ExpectedSourceIdentitySHA256) || !validUpperSHA256(item.ExpectedContentSHA256) || !validUpperSHA256(item.ExpectedArtifactInputSHA256) || !validUpperSHA256(item.TrustedPlanSHA256) || !validUpperSHA256(item.ObservationEvidenceSHA256) || !validUpperSHA256(item.AuthorizationEvidenceSHA256) || !validUpperSHA256(item.ProvenanceEvidenceSHA256) || !validUpperSHA256(item.ReviewEvidenceSHA256) || item.Operation != PreDeleteDeletionOperationExactArtifact || item.CompareMode != PreDeleteDeletionCompareModeExactIdentityBeforeWrite || !item.CompareBeforeWriteRequired || !item.ExternalLeaseCASRequired || item.DeletionAuthorized || item.FilesystemMutationAuthorized {
			return PreDeleteDeletionTransactionAdmission{}, fmt.Errorf("transaction proposal item boundary is invalid")
		}
		if item.WorkProductID != "" && !validWorkProductID(item.WorkProductID) {
			return PreDeleteDeletionTransactionAdmission{}, fmt.Errorf("transaction proposal item work-product identity is invalid")
		}
	}

	admission := PreDeleteDeletionTransactionAdmission{
		SchemaVersion:                           PreDeleteDeletionTransactionAdmissionSchemaVersion,
		Event:                                   EventNumber,
		ParentEvent:                             ParentEventNumber,
		ObservationAuthorizationAdmissionSHA256: proposal.ObservationAuthorizationAdmissionSHA256,
		ObservationResultSHA256:                 proposal.ObservationResultSHA256,
		AuthorizationSHA256:                     proposal.AuthorizationSHA256,
		ProposalDocumentSHA256:                  upperSHA256Bytes(proposalRaw),
		ProposalSHA256:                          proposal.ProposalSHA256,
		AdmissionUnix:                           admissionUnix,
		Items:                                   append([]PreDeleteDeletionTransactionItem(nil), proposal.Items...),
		ArtifactCount:                           len(proposal.Items),
		FreshWithinObservationWindow:            true,
		CompleteMatchedObservationAccounting:    true,
		ExactObservationAndAuthorizationBinding: true,
		AllIdentitiesMatched:                    true,
		CompareBeforeWriteRequired:              true,
		ExternalLeaseCASRequired:                true,
		ProposalAdmissible:                      true,
		ExternalExecutionAuthorizationRequired:  true,
		TransactionReadyForExecution:            false,
		DeletionAuthorized:                      false,
		FilesystemMutationAuthorized:            false,
		DeletionExecutorIncluded:                false,
		Safety:                                  proposal.Safety,
	}
	admission.AdmissionSHA256 = preDeleteDeletionTransactionAdmissionIdentity(admission)
	return admission, nil
}

func preDeleteDeletionTransactionProposalIdentity(proposal PreDeleteDeletionTransactionProposal) string {
	copy := proposal
	copy.ProposalSHA256 = ""
	copy.Items = append([]PreDeleteDeletionTransactionItem(nil), proposal.Items...)
	sort.Slice(copy.Items, func(i, j int) bool { return copy.Items[i].ArtifactID < copy.Items[j].ArtifactID })
	return canonicalIdentity(copy)
}

func preDeleteDeletionTransactionAdmissionIdentity(admission PreDeleteDeletionTransactionAdmission) string {
	copy := admission
	copy.AdmissionSHA256 = ""
	copy.Items = append([]PreDeleteDeletionTransactionItem(nil), admission.Items...)
	sort.Slice(copy.Items, func(i, j int) bool { return copy.Items[i].ArtifactID < copy.Items[j].ArtifactID })
	return canonicalIdentity(copy)
}
