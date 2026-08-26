package retentionplan

import (
	"fmt"
	"math"
	"sort"

	"skyrimmodops/supervisor/internal/workproductindex"
)

const (
	PreDeleteDeletionExecutionRequestSchemaVersion                = "modops.event143-predelete-deletion-execution-request.v1"
	PreDeleteDeletionExecutionRequestAdmissionSchemaVersion       = "modops.event143-predelete-deletion-execution-request-admission.v1"
	PreDeleteDeletionExecutionLeaseScope                          = "exclusive_delete_exact_artifact"
	MaxPreDeleteDeletionExecutionRequestTTLSeconds          int64 = 30
)

type PreDeleteDeletionExecutionRequestItem struct {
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
	LeaseScope                   string `json:"lease_scope"`
	CompareBeforeWriteRequired   bool   `json:"compare_before_write_required"`
	ExternalLeaseCASRequired     bool   `json:"external_lease_cas_required"`
	DeletionAuthorized           bool   `json:"deletion_authorized"`
	FilesystemMutationAuthorized bool   `json:"filesystem_mutation_authorized"`
}

type PreDeleteDeletionExecutionRequest struct {
	SchemaVersion                             string                                  `json:"schema_version"`
	Event                                     int                                     `json:"event"`
	ParentEvent                               int                                     `json:"parent_event"`
	TransactionAdmissionSHA256                string                                  `json:"transaction_admission_sha256"`
	ProposalDocumentSHA256                    string                                  `json:"proposal_document_sha256"`
	ProposalSHA256                            string                                  `json:"proposal_sha256"`
	RequestedAtUnix                           int64                                   `json:"requested_at_unix"`
	TTLSeconds                                int64                                   `json:"ttl_seconds"`
	Items                                     []PreDeleteDeletionExecutionRequestItem `json:"items"`
	ArtifactCount                             int                                     `json:"artifact_count"`
	CompleteTransactionAccounting             bool                                    `json:"complete_transaction_accounting"`
	ExactTransactionBindingRequired           bool                                    `json:"exact_transaction_binding_required"`
	ExactIdentityCompareBeforeWriteRequired   bool                                    `json:"exact_identity_compare_before_write_required"`
	ExternalLeaseCASRequired                  bool                                    `json:"external_lease_cas_required"`
	IndependentExecutionAuthorizationRequired bool                                    `json:"independent_execution_authorization_required"`
	RequestAdmissibleAsDevelopmentEvidence    bool                                    `json:"request_admissible_as_development_evidence"`
	TransactionReadyForExecution              bool                                    `json:"transaction_ready_for_execution"`
	DeletionAuthorized                        bool                                    `json:"deletion_authorized"`
	FilesystemMutationAuthorized              bool                                    `json:"filesystem_mutation_authorized"`
	DeletionExecutorIncluded                  bool                                    `json:"deletion_executor_included"`
	Safety                                    SafetyBoundary                          `json:"safety"`
	RequestSHA256                             string                                  `json:"request_sha256"`
}

type PreDeleteDeletionExecutionRequestAdmission struct {
	SchemaVersion                             string                                  `json:"schema_version"`
	Event                                     int                                     `json:"event"`
	ParentEvent                               int                                     `json:"parent_event"`
	TransactionAdmissionSHA256                string                                  `json:"transaction_admission_sha256"`
	ProposalDocumentSHA256                    string                                  `json:"proposal_document_sha256"`
	ProposalSHA256                            string                                  `json:"proposal_sha256"`
	RequestDocumentSHA256                     string                                  `json:"request_document_sha256"`
	RequestSHA256                             string                                  `json:"request_sha256"`
	AdmissionUnix                             int64                                   `json:"admission_unix"`
	Items                                     []PreDeleteDeletionExecutionRequestItem `json:"items"`
	ArtifactCount                             int                                     `json:"artifact_count"`
	FreshWithinProposalWindow                 bool                                    `json:"fresh_within_proposal_window"`
	CompleteTransactionAccounting             bool                                    `json:"complete_transaction_accounting"`
	ExactTransactionBinding                   bool                                    `json:"exact_transaction_binding"`
	CompareBeforeWriteRequired                bool                                    `json:"compare_before_write_required"`
	ExternalLeaseCASRequired                  bool                                    `json:"external_lease_cas_required"`
	IndependentExecutionAuthorizationRequired bool                                    `json:"independent_execution_authorization_required"`
	RequestAdmissible                         bool                                    `json:"request_admissible"`
	TransactionReadyForExecution              bool                                    `json:"transaction_ready_for_execution"`
	DeletionAuthorized                        bool                                    `json:"deletion_authorized"`
	FilesystemMutationAuthorized              bool                                    `json:"filesystem_mutation_authorized"`
	DeletionExecutorIncluded                  bool                                    `json:"deletion_executor_included"`
	Safety                                    SafetyBoundary                          `json:"safety"`
	AdmissionSHA256                           string                                  `json:"admission_sha256"`
}

// BuildPreDeleteDeletionExecutionRequest derives only a bounded request for a
// future, separately authorized deletion execution decision. It reconstructs the
// exact admitted transaction proposal, preserves compare-before-write and external
// lease-CAS requirements, and never grants execution, deletion, or filesystem-write
// authority itself.
func BuildPreDeleteDeletionExecutionRequest(
	retentionRaw, event134Raw []byte,
	suppliedIndex workproductindex.IndexDocument,
	semanticEvidenceRaw, semanticTrustRaw, authorityRegistryRaw, observationResultRaw, observationAuthorizationRaw, proposalRaw []byte,
	observationAdmissionUnix, transactionAdmissionUnix, requestedAtUnix, ttlSeconds int64,
) (PreDeleteDeletionExecutionRequest, error) {
	admission, err := AdmitPreDeleteDeletionTransactionProposal(
		retentionRaw,
		event134Raw,
		suppliedIndex,
		semanticEvidenceRaw,
		semanticTrustRaw,
		authorityRegistryRaw,
		observationResultRaw,
		observationAuthorizationRaw,
		proposalRaw,
		observationAdmissionUnix,
		transactionAdmissionUnix,
	)
	if err != nil {
		return PreDeleteDeletionExecutionRequest{}, fmt.Errorf("transaction proposal admission: %w", err)
	}
	if !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != preDeleteDeletionTransactionAdmissionIdentity(admission) {
		return PreDeleteDeletionExecutionRequest{}, fmt.Errorf("transaction admission identity is invalid")
	}
	if !admission.ProposalAdmissible || !admission.FreshWithinObservationWindow || !admission.CompleteMatchedObservationAccounting || !admission.ExactObservationAndAuthorizationBinding || !admission.AllIdentitiesMatched || !admission.CompareBeforeWriteRequired || !admission.ExternalLeaseCASRequired || !admission.ExternalExecutionAuthorizationRequired || admission.TransactionReadyForExecution || admission.DeletionAuthorized || admission.FilesystemMutationAuthorized || admission.DeletionExecutorIncluded || safetyBoundaryOpened(admission.Safety) {
		return PreDeleteDeletionExecutionRequest{}, fmt.Errorf("transaction admission is not eligible for an execution-authorization request")
	}

	proposal, err := DecodeStrictJSONBytes[PreDeleteDeletionTransactionProposal](proposalRaw)
	if err != nil {
		return PreDeleteDeletionExecutionRequest{}, fmt.Errorf("decode exact transaction proposal: %w", err)
	}
	if proposal.ProposalSHA256 != admission.ProposalSHA256 || upperSHA256Bytes(proposalRaw) != admission.ProposalDocumentSHA256 {
		return PreDeleteDeletionExecutionRequest{}, fmt.Errorf("transaction proposal bytes do not match the admitted transaction")
	}
	if requestedAtUnix <= 0 || requestedAtUnix < transactionAdmissionUnix || requestedAtUnix < proposal.ProposedAtUnix {
		return PreDeleteDeletionExecutionRequest{}, fmt.Errorf("execution-authorization request time is invalid")
	}
	if ttlSeconds <= 0 || ttlSeconds > MaxPreDeleteDeletionExecutionRequestTTLSeconds || requestedAtUnix > math.MaxInt64-ttlSeconds {
		return PreDeleteDeletionExecutionRequest{}, fmt.Errorf("execution-authorization request TTL is invalid")
	}
	if proposal.ProposedAtUnix > math.MaxInt64-proposal.TTLSeconds || requestedAtUnix+ttlSeconds > proposal.ProposedAtUnix+proposal.TTLSeconds {
		return PreDeleteDeletionExecutionRequest{}, fmt.Errorf("execution-authorization request exceeds the admitted transaction proposal window")
	}
	if len(admission.Items) == 0 || len(admission.Items) > MaxArtifacts || admission.ArtifactCount != len(admission.Items) {
		return PreDeleteDeletionExecutionRequest{}, fmt.Errorf("execution-authorization request transaction accounting is invalid")
	}

	items := make([]PreDeleteDeletionExecutionRequestItem, 0, len(admission.Items))
	for _, item := range admission.Items {
		if item.Operation != PreDeleteDeletionOperationExactArtifact || item.CompareMode != PreDeleteDeletionCompareModeExactIdentityBeforeWrite || !item.CompareBeforeWriteRequired || !item.ExternalLeaseCASRequired || item.DeletionAuthorized || item.FilesystemMutationAuthorized {
			return PreDeleteDeletionExecutionRequest{}, fmt.Errorf("transaction item boundary is invalid")
		}
		items = append(items, PreDeleteDeletionExecutionRequestItem{
			ArtifactID:                   item.ArtifactID,
			ArtifactKind:                 item.ArtifactKind,
			WorkProductID:                item.WorkProductID,
			ExpectedSourceIdentitySHA256: item.ExpectedSourceIdentitySHA256,
			ExpectedContentSHA256:        item.ExpectedContentSHA256,
			ExpectedArtifactInputSHA256:  item.ExpectedArtifactInputSHA256,
			TrustedPlanSHA256:            item.TrustedPlanSHA256,
			ObservationEvidenceSHA256:    item.ObservationEvidenceSHA256,
			AuthorizationEvidenceSHA256:  item.AuthorizationEvidenceSHA256,
			ProvenanceEvidenceSHA256:     item.ProvenanceEvidenceSHA256,
			ReviewEvidenceSHA256:         item.ReviewEvidenceSHA256,
			Operation:                    item.Operation,
			CompareMode:                  item.CompareMode,
			LeaseScope:                   PreDeleteDeletionExecutionLeaseScope,
			CompareBeforeWriteRequired:   true,
			ExternalLeaseCASRequired:     true,
			DeletionAuthorized:           false,
			FilesystemMutationAuthorized: false,
		})
	}
	sort.Slice(items, func(i, j int) bool { return items[i].ArtifactID < items[j].ArtifactID })
	for index := 1; index < len(items); index++ {
		if items[index-1].ArtifactID >= items[index].ArtifactID {
			return PreDeleteDeletionExecutionRequest{}, fmt.Errorf("execution-authorization request artifacts are not strictly sorted and unique")
		}
	}

	request := PreDeleteDeletionExecutionRequest{
		SchemaVersion:                           PreDeleteDeletionExecutionRequestSchemaVersion,
		Event:                                   EventNumber,
		ParentEvent:                             ParentEventNumber,
		TransactionAdmissionSHA256:              admission.AdmissionSHA256,
		ProposalDocumentSHA256:                  admission.ProposalDocumentSHA256,
		ProposalSHA256:                          admission.ProposalSHA256,
		RequestedAtUnix:                         requestedAtUnix,
		TTLSeconds:                              ttlSeconds,
		Items:                                   items,
		ArtifactCount:                           len(items),
		CompleteTransactionAccounting:           true,
		ExactTransactionBindingRequired:         true,
		ExactIdentityCompareBeforeWriteRequired: true,
		ExternalLeaseCASRequired:                true,
		IndependentExecutionAuthorizationRequired: true,
		RequestAdmissibleAsDevelopmentEvidence:    true,
		TransactionReadyForExecution:              false,
		DeletionAuthorized:                        false,
		FilesystemMutationAuthorized:              false,
		DeletionExecutorIncluded:                  false,
		Safety:                                    admission.Safety,
	}
	request.RequestSHA256 = preDeleteDeletionExecutionRequestIdentity(request)
	return request, nil
}

// AdmitPreDeleteDeletionExecutionRequest strictly admits a separately encoded
// execution-authorization request by rebuilding it from the exact admitted
// transaction proposal. Admission records only a bounded development request; it
// does not constitute the independent authorization that a future executor would
// require.
func AdmitPreDeleteDeletionExecutionRequest(
	retentionRaw, event134Raw []byte,
	suppliedIndex workproductindex.IndexDocument,
	semanticEvidenceRaw, semanticTrustRaw, authorityRegistryRaw, observationResultRaw, observationAuthorizationRaw, proposalRaw, requestRaw []byte,
	observationAdmissionUnix, transactionAdmissionUnix, admissionUnix int64,
) (PreDeleteDeletionExecutionRequestAdmission, error) {
	request, err := DecodeStrictJSONBytes[PreDeleteDeletionExecutionRequest](requestRaw)
	if err != nil {
		return PreDeleteDeletionExecutionRequestAdmission{}, fmt.Errorf("execution-authorization request admission: %w", err)
	}
	if request.SchemaVersion != PreDeleteDeletionExecutionRequestSchemaVersion || request.Event != EventNumber || request.ParentEvent != ParentEventNumber {
		return PreDeleteDeletionExecutionRequestAdmission{}, fmt.Errorf("unexpected execution-authorization request identity")
	}
	if !validUpperSHA256(request.RequestSHA256) || request.RequestSHA256 != preDeleteDeletionExecutionRequestIdentity(request) {
		return PreDeleteDeletionExecutionRequestAdmission{}, fmt.Errorf("execution-authorization request semantic identity is invalid")
	}
	if request.RequestedAtUnix <= 0 || request.TTLSeconds <= 0 || request.TTLSeconds > MaxPreDeleteDeletionExecutionRequestTTLSeconds || request.RequestedAtUnix > math.MaxInt64-request.TTLSeconds {
		return PreDeleteDeletionExecutionRequestAdmission{}, fmt.Errorf("execution-authorization request time or TTL is invalid")
	}
	if admissionUnix < request.RequestedAtUnix || admissionUnix > request.RequestedAtUnix+request.TTLSeconds {
		return PreDeleteDeletionExecutionRequestAdmission{}, fmt.Errorf("execution-authorization request admission is outside its bounded TTL")
	}
	expected, err := BuildPreDeleteDeletionExecutionRequest(
		retentionRaw,
		event134Raw,
		suppliedIndex,
		semanticEvidenceRaw,
		semanticTrustRaw,
		authorityRegistryRaw,
		observationResultRaw,
		observationAuthorizationRaw,
		proposalRaw,
		observationAdmissionUnix,
		transactionAdmissionUnix,
		request.RequestedAtUnix,
		request.TTLSeconds,
	)
	if err != nil {
		return PreDeleteDeletionExecutionRequestAdmission{}, fmt.Errorf("rebuild execution-authorization request: %w", err)
	}
	if expected.RequestSHA256 != request.RequestSHA256 {
		return PreDeleteDeletionExecutionRequestAdmission{}, fmt.Errorf("execution-authorization request does not reconstruct from exact upstream evidence")
	}
	if !request.CompleteTransactionAccounting || !request.ExactTransactionBindingRequired || !request.ExactIdentityCompareBeforeWriteRequired || !request.ExternalLeaseCASRequired || !request.IndependentExecutionAuthorizationRequired || !request.RequestAdmissibleAsDevelopmentEvidence || request.TransactionReadyForExecution || request.DeletionAuthorized || request.FilesystemMutationAuthorized || request.DeletionExecutorIncluded || safetyBoundaryOpened(request.Safety) {
		return PreDeleteDeletionExecutionRequestAdmission{}, fmt.Errorf("execution-authorization request boundary is invalid")
	}
	if request.ArtifactCount != len(request.Items) || len(request.Items) == 0 || len(request.Items) > MaxArtifacts {
		return PreDeleteDeletionExecutionRequestAdmission{}, fmt.Errorf("execution-authorization request accounting is invalid")
	}
	for _, item := range request.Items {
		if !validOpaqueID(item.ArtifactID) || !validArtifactKind(item.ArtifactKind) || !validUpperSHA256(item.ExpectedSourceIdentitySHA256) || !validUpperSHA256(item.ExpectedContentSHA256) || !validUpperSHA256(item.ExpectedArtifactInputSHA256) || !validUpperSHA256(item.TrustedPlanSHA256) || !validUpperSHA256(item.ObservationEvidenceSHA256) || !validUpperSHA256(item.AuthorizationEvidenceSHA256) || !validUpperSHA256(item.ProvenanceEvidenceSHA256) || !validUpperSHA256(item.ReviewEvidenceSHA256) || item.Operation != PreDeleteDeletionOperationExactArtifact || item.CompareMode != PreDeleteDeletionCompareModeExactIdentityBeforeWrite || item.LeaseScope != PreDeleteDeletionExecutionLeaseScope || !item.CompareBeforeWriteRequired || !item.ExternalLeaseCASRequired || item.DeletionAuthorized || item.FilesystemMutationAuthorized {
			return PreDeleteDeletionExecutionRequestAdmission{}, fmt.Errorf("execution-authorization request item boundary is invalid")
		}
		if item.WorkProductID != "" && !validWorkProductID(item.WorkProductID) {
			return PreDeleteDeletionExecutionRequestAdmission{}, fmt.Errorf("execution-authorization request item work-product identity is invalid")
		}
	}

	admission := PreDeleteDeletionExecutionRequestAdmission{
		SchemaVersion:                 PreDeleteDeletionExecutionRequestAdmissionSchemaVersion,
		Event:                         EventNumber,
		ParentEvent:                   ParentEventNumber,
		TransactionAdmissionSHA256:    request.TransactionAdmissionSHA256,
		ProposalDocumentSHA256:        request.ProposalDocumentSHA256,
		ProposalSHA256:                request.ProposalSHA256,
		RequestDocumentSHA256:         upperSHA256Bytes(requestRaw),
		RequestSHA256:                 request.RequestSHA256,
		AdmissionUnix:                 admissionUnix,
		Items:                         append([]PreDeleteDeletionExecutionRequestItem(nil), request.Items...),
		ArtifactCount:                 len(request.Items),
		FreshWithinProposalWindow:     true,
		CompleteTransactionAccounting: true,
		ExactTransactionBinding:       true,
		CompareBeforeWriteRequired:    true,
		ExternalLeaseCASRequired:      true,
		IndependentExecutionAuthorizationRequired: true,
		RequestAdmissible:                         true,
		TransactionReadyForExecution:              false,
		DeletionAuthorized:                        false,
		FilesystemMutationAuthorized:              false,
		DeletionExecutorIncluded:                  false,
		Safety:                                    request.Safety,
	}
	admission.AdmissionSHA256 = preDeleteDeletionExecutionRequestAdmissionIdentity(admission)
	return admission, nil
}

func preDeleteDeletionExecutionRequestIdentity(request PreDeleteDeletionExecutionRequest) string {
	copy := request
	copy.RequestSHA256 = ""
	copy.Items = append([]PreDeleteDeletionExecutionRequestItem(nil), request.Items...)
	sort.Slice(copy.Items, func(i, j int) bool { return copy.Items[i].ArtifactID < copy.Items[j].ArtifactID })
	return canonicalIdentity(copy)
}

func preDeleteDeletionExecutionRequestAdmissionIdentity(admission PreDeleteDeletionExecutionRequestAdmission) string {
	copy := admission
	copy.AdmissionSHA256 = ""
	copy.Items = append([]PreDeleteDeletionExecutionRequestItem(nil), admission.Items...)
	sort.Slice(copy.Items, func(i, j int) bool { return copy.Items[i].ArtifactID < copy.Items[j].ArtifactID })
	return canonicalIdentity(copy)
}
