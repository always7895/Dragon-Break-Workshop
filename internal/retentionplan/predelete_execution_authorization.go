package retentionplan

import (
	"fmt"
	"math"
	"sort"

	"skyrimmodops/supervisor/internal/workproductindex"
)

const (
	PreDeleteDeletionExecutionAuthorizationSchemaVersion                = "modops.event143-predelete-deletion-execution-authorization.v1"
	PreDeleteDeletionExecutionAuthorizationAdmissionSchemaVersion       = "modops.event143-predelete-deletion-execution-authorization-admission.v1"
	PreDeleteDeletionExecutionAuthorizationScope                        = "exact_artifact_future_execution_authorization"
	MaxPreDeleteDeletionExecutionAuthorizationTTLSeconds          int64 = 15
)

type PreDeleteDeletionExecutionAuthorizationItem struct {
	ArtifactID                   string `json:"artifact_id"`
	RequestItemSHA256            string `json:"request_item_sha256"`
	DecisionEvidenceSHA256       string `json:"decision_evidence_sha256"`
	IndependentReviewSHA256      string `json:"independent_review_sha256"`
	Scope                        string `json:"scope"`
	CompareBeforeWriteRequired   bool   `json:"compare_before_write_required"`
	ExternalLeaseCASRequired     bool   `json:"external_lease_cas_required"`
	FinalIdentityCompareRequired bool   `json:"final_identity_compare_required"`
}

type PreDeleteDeletionExecutionAuthorization struct {
	SchemaVersion                      string                                        `json:"schema_version"`
	Event                              int                                           `json:"event"`
	ParentEvent                        int                                           `json:"parent_event"`
	RequestDocumentSHA256              string                                        `json:"request_document_sha256"`
	RequestSHA256                      string                                        `json:"request_sha256"`
	RequestAdmissionSHA256             string                                        `json:"request_admission_sha256"`
	AuthorizerID                       string                                        `json:"authorizer_id"`
	ReviewerID                         string                                        `json:"reviewer_id"`
	AuthorizedAtUnix                   int64                                         `json:"authorized_at_unix"`
	ExpiresAtUnix                      int64                                         `json:"expires_at_unix"`
	Synthetic                          bool                                          `json:"synthetic"`
	Revoked                            bool                                          `json:"revoked"`
	ReviewComplete                     bool                                          `json:"review_complete"`
	Items                              []PreDeleteDeletionExecutionAuthorizationItem `json:"items"`
	ArtifactCount                      int                                           `json:"artifact_count"`
	CompleteArtifactCoverage           bool                                          `json:"complete_artifact_coverage"`
	ExactRequestBinding                bool                                          `json:"exact_request_binding"`
	CompareBeforeWriteRequired         bool                                          `json:"compare_before_write_required"`
	ExternalLeaseCASRequired           bool                                          `json:"external_lease_cas_required"`
	FinalIdentityCompareStillRequired  bool                                          `json:"final_identity_compare_still_required"`
	AuthorizationEvidenceAdmissible    bool                                          `json:"authorization_evidence_admissible"`
	TransactionReadyForExecution       bool                                          `json:"transaction_ready_for_execution"`
	DeletionAuthorizedByGate           bool                                          `json:"deletion_authorized_by_gate"`
	FilesystemMutationAuthorizedByGate bool                                          `json:"filesystem_mutation_authorized_by_gate"`
	DeletionExecutorIncluded           bool                                          `json:"deletion_executor_included"`
	Safety                             SafetyBoundary                                `json:"safety"`
	AuthorizationSHA256                string                                        `json:"authorization_sha256"`
}

type PreDeleteDeletionExecutionAuthorizationAdmission struct {
	SchemaVersion                      string                                        `json:"schema_version"`
	Event                              int                                           `json:"event"`
	ParentEvent                        int                                           `json:"parent_event"`
	RequestDocumentSHA256              string                                        `json:"request_document_sha256"`
	RequestSHA256                      string                                        `json:"request_sha256"`
	RequestAdmissionSHA256             string                                        `json:"request_admission_sha256"`
	AuthorizationDocumentSHA256        string                                        `json:"authorization_document_sha256"`
	AuthorizationSHA256                string                                        `json:"authorization_sha256"`
	AdmissionUnix                      int64                                         `json:"admission_unix"`
	AuthorizerID                       string                                        `json:"authorizer_id"`
	ReviewerID                         string                                        `json:"reviewer_id"`
	Items                              []PreDeleteDeletionExecutionAuthorizationItem `json:"items"`
	ArtifactCount                      int                                           `json:"artifact_count"`
	FreshWithinRequestWindow           bool                                          `json:"fresh_within_request_window"`
	CompleteArtifactCoverage           bool                                          `json:"complete_artifact_coverage"`
	ExactRequestBinding                bool                                          `json:"exact_request_binding"`
	IndependentAuthorizationReview     bool                                          `json:"independent_authorization_review"`
	CompareBeforeWriteRequired         bool                                          `json:"compare_before_write_required"`
	ExternalLeaseCASRequired           bool                                          `json:"external_lease_cas_required"`
	FinalIdentityCompareStillRequired  bool                                          `json:"final_identity_compare_still_required"`
	AuthorizationEvidenceAdmissible    bool                                          `json:"authorization_evidence_admissible"`
	TransactionReadyForExecution       bool                                          `json:"transaction_ready_for_execution"`
	DeletionAuthorizedByGate           bool                                          `json:"deletion_authorized_by_gate"`
	FilesystemMutationAuthorizedByGate bool                                          `json:"filesystem_mutation_authorized_by_gate"`
	DeletionExecutorIncluded           bool                                          `json:"deletion_executor_included"`
	Safety                             SafetyBoundary                                `json:"safety"`
	AdmissionSHA256                    string                                        `json:"admission_sha256"`
}

// AdmitPreDeleteDeletionExecutionAuthorization admits only separately produced,
// bounded authorization evidence for a future deletion execution decision. The
// gate reconstructs the exact validated request, requires complete per-artifact
// coverage and independent review, and preserves final compare-before-write and
// external lease-CAS prerequisites. Admission does not itself authorize deletion,
// filesystem mutation, or execution and includes no executor.
func AdmitPreDeleteDeletionExecutionAuthorization(
	retentionRaw, event134Raw []byte,
	suppliedIndex workproductindex.IndexDocument,
	semanticEvidenceRaw, semanticTrustRaw, authorityRegistryRaw, observationResultRaw, observationAuthorizationRaw, proposalRaw, requestRaw, authorizationRaw []byte,
	observationAdmissionUnix, transactionAdmissionUnix, requestAdmissionUnix, admissionUnix int64,
) (PreDeleteDeletionExecutionAuthorizationAdmission, error) {
	requestAdmission, err := AdmitPreDeleteDeletionExecutionRequest(
		retentionRaw,
		event134Raw,
		suppliedIndex,
		semanticEvidenceRaw,
		semanticTrustRaw,
		authorityRegistryRaw,
		observationResultRaw,
		observationAuthorizationRaw,
		proposalRaw,
		requestRaw,
		observationAdmissionUnix,
		transactionAdmissionUnix,
		requestAdmissionUnix,
	)
	if err != nil {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution request admission: %w", err)
	}
	if !validUpperSHA256(requestAdmission.AdmissionSHA256) || requestAdmission.AdmissionSHA256 != preDeleteDeletionExecutionRequestAdmissionIdentity(requestAdmission) {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution request admission identity is invalid")
	}
	if !requestAdmission.RequestAdmissible || !requestAdmission.FreshWithinProposalWindow || !requestAdmission.CompleteTransactionAccounting || !requestAdmission.ExactTransactionBinding || !requestAdmission.CompareBeforeWriteRequired || !requestAdmission.ExternalLeaseCASRequired || !requestAdmission.IndependentExecutionAuthorizationRequired || requestAdmission.TransactionReadyForExecution || requestAdmission.DeletionAuthorized || requestAdmission.FilesystemMutationAuthorized || requestAdmission.DeletionExecutorIncluded || safetyBoundaryOpened(requestAdmission.Safety) {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution request admission is not eligible for authorization evidence")
	}

	authorization, err := DecodeStrictJSONBytes[PreDeleteDeletionExecutionAuthorization](authorizationRaw)
	if err != nil {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution authorization admission: %w", err)
	}
	if authorization.SchemaVersion != PreDeleteDeletionExecutionAuthorizationSchemaVersion || authorization.Event != EventNumber || authorization.ParentEvent != ParentEventNumber {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("unexpected execution authorization identity")
	}
	if !validUpperSHA256(authorization.AuthorizationSHA256) || authorization.AuthorizationSHA256 != preDeleteDeletionExecutionAuthorizationIdentity(authorization) {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution authorization semantic identity is invalid")
	}
	if authorization.RequestDocumentSHA256 != requestAdmission.RequestDocumentSHA256 || authorization.RequestSHA256 != requestAdmission.RequestSHA256 || authorization.RequestAdmissionSHA256 != requestAdmission.AdmissionSHA256 {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution authorization is not bound to the exact admitted request")
	}
	if !validOpaqueID(authorization.AuthorizerID) || !validOpaqueID(authorization.ReviewerID) || authorization.AuthorizerID == authorization.ReviewerID {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution authorization identities are invalid or not independent")
	}
	if authorization.AuthorizedAtUnix <= 0 || authorization.ExpiresAtUnix <= authorization.AuthorizedAtUnix || authorization.AuthorizedAtUnix < requestAdmissionUnix {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution authorization time window is invalid")
	}
	if authorization.AuthorizedAtUnix > math.MaxInt64-MaxPreDeleteDeletionExecutionAuthorizationTTLSeconds || authorization.ExpiresAtUnix-authorization.AuthorizedAtUnix > MaxPreDeleteDeletionExecutionAuthorizationTTLSeconds {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution authorization TTL exceeds the bounded maximum")
	}
	request, err := DecodeStrictJSONBytes[PreDeleteDeletionExecutionRequest](requestRaw)
	if err != nil {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("decode admitted request: %w", err)
	}
	if request.RequestedAtUnix > math.MaxInt64-request.TTLSeconds || authorization.ExpiresAtUnix > request.RequestedAtUnix+request.TTLSeconds {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution authorization exceeds the admitted request window")
	}
	if admissionUnix < authorization.AuthorizedAtUnix || admissionUnix > authorization.ExpiresAtUnix {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution authorization admission is outside its bounded window")
	}
	if authorization.Synthetic || authorization.Revoked || !authorization.ReviewComplete || !authorization.CompleteArtifactCoverage || !authorization.ExactRequestBinding || !authorization.CompareBeforeWriteRequired || !authorization.ExternalLeaseCASRequired || !authorization.FinalIdentityCompareStillRequired || !authorization.AuthorizationEvidenceAdmissible || authorization.TransactionReadyForExecution || authorization.DeletionAuthorizedByGate || authorization.FilesystemMutationAuthorizedByGate || authorization.DeletionExecutorIncluded || safetyBoundaryOpened(authorization.Safety) {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution authorization boundary is invalid")
	}
	if authorization.ArtifactCount != len(authorization.Items) || len(authorization.Items) == 0 || len(authorization.Items) > MaxArtifacts || len(authorization.Items) != len(requestAdmission.Items) {
		return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution authorization accounting is invalid")
	}

	items := append([]PreDeleteDeletionExecutionAuthorizationItem(nil), authorization.Items...)
	for index, item := range items {
		if !validOpaqueID(item.ArtifactID) || !validUpperSHA256(item.RequestItemSHA256) || !validUpperSHA256(item.DecisionEvidenceSHA256) || !validUpperSHA256(item.IndependentReviewSHA256) || item.DecisionEvidenceSHA256 == item.IndependentReviewSHA256 || item.Scope != PreDeleteDeletionExecutionAuthorizationScope || !item.CompareBeforeWriteRequired || !item.ExternalLeaseCASRequired || !item.FinalIdentityCompareRequired {
			return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution authorization item boundary is invalid")
		}
		if index > 0 && items[index-1].ArtifactID >= item.ArtifactID {
			return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution authorization artifacts must be strictly sorted and unique")
		}
		requestItem := requestAdmission.Items[index]
		if item.ArtifactID != requestItem.ArtifactID || item.RequestItemSHA256 != canonicalIdentity(requestItem) {
			return PreDeleteDeletionExecutionAuthorizationAdmission{}, fmt.Errorf("execution authorization item does not match exact request item")
		}
	}

	admission := PreDeleteDeletionExecutionAuthorizationAdmission{
		SchemaVersion:                      PreDeleteDeletionExecutionAuthorizationAdmissionSchemaVersion,
		Event:                              EventNumber,
		ParentEvent:                        ParentEventNumber,
		RequestDocumentSHA256:              requestAdmission.RequestDocumentSHA256,
		RequestSHA256:                      requestAdmission.RequestSHA256,
		RequestAdmissionSHA256:             requestAdmission.AdmissionSHA256,
		AuthorizationDocumentSHA256:        upperSHA256Bytes(authorizationRaw),
		AuthorizationSHA256:                authorization.AuthorizationSHA256,
		AdmissionUnix:                      admissionUnix,
		AuthorizerID:                       authorization.AuthorizerID,
		ReviewerID:                         authorization.ReviewerID,
		Items:                              items,
		ArtifactCount:                      len(items),
		FreshWithinRequestWindow:           true,
		CompleteArtifactCoverage:           true,
		ExactRequestBinding:                true,
		IndependentAuthorizationReview:     true,
		CompareBeforeWriteRequired:         true,
		ExternalLeaseCASRequired:           true,
		FinalIdentityCompareStillRequired:  true,
		AuthorizationEvidenceAdmissible:    true,
		TransactionReadyForExecution:       false,
		DeletionAuthorizedByGate:           false,
		FilesystemMutationAuthorizedByGate: false,
		DeletionExecutorIncluded:           false,
		Safety:                             authorization.Safety,
	}
	admission.AdmissionSHA256 = preDeleteDeletionExecutionAuthorizationAdmissionIdentity(admission)
	return admission, nil
}

func preDeleteDeletionExecutionAuthorizationIdentity(authorization PreDeleteDeletionExecutionAuthorization) string {
	copy := authorization
	copy.AuthorizationSHA256 = ""
	copy.Items = append([]PreDeleteDeletionExecutionAuthorizationItem(nil), authorization.Items...)
	sort.Slice(copy.Items, func(i, j int) bool { return copy.Items[i].ArtifactID < copy.Items[j].ArtifactID })
	return canonicalIdentity(copy)
}

func preDeleteDeletionExecutionAuthorizationAdmissionIdentity(admission PreDeleteDeletionExecutionAuthorizationAdmission) string {
	copy := admission
	copy.AdmissionSHA256 = ""
	copy.Items = append([]PreDeleteDeletionExecutionAuthorizationItem(nil), admission.Items...)
	sort.Slice(copy.Items, func(i, j int) bool { return copy.Items[i].ArtifactID < copy.Items[j].ArtifactID })
	return canonicalIdentity(copy)
}
