package retentionplan

import (
	"fmt"
	"math"
	"sort"

	"skyrimmodops/supervisor/internal/workproductindex"
)

const (
	PreDeleteDeletionFinalReadinessEvidenceSchemaVersion           = "modops.event143-predelete-deletion-final-readiness-evidence.v1"
	PreDeleteDeletionFinalReadinessAdmissionSchemaVersion          = "modops.event143-predelete-deletion-final-readiness-admission.v1"
	PreDeleteDeletionFinalReadinessScope                           = "exact_artifact_prewrite_readiness"
	MaxPreDeleteDeletionFinalReadinessTTLSeconds             int64 = 10
)

type PreDeleteDeletionFinalReadinessItem struct {
	ArtifactID                     string `json:"artifact_id"`
	AuthorizationItemSHA256        string `json:"authorization_item_sha256"`
	FinalSourceIdentitySHA256      string `json:"final_source_identity_sha256"`
	FinalContentSHA256             string `json:"final_content_sha256"`
	FinalArtifactInputSHA256       string `json:"final_artifact_input_sha256"`
	FinalIdentityEvidenceSHA256    string `json:"final_identity_evidence_sha256"`
	LeaseCASEvidenceSHA256         string `json:"lease_cas_evidence_sha256"`
	IndependentReviewSHA256        string `json:"independent_review_sha256"`
	LeaseScope                     string `json:"lease_scope"`
	LeaseGeneration                uint64 `json:"lease_generation"`
	LeaseAcquiredAtUnix            int64  `json:"lease_acquired_at_unix"`
	LeaseExpiresAtUnix             int64  `json:"lease_expires_at_unix"`
	FinalIdentityComparedAtUnix    int64  `json:"final_identity_compared_at_unix"`
	FinalIdentityMatched           bool   `json:"final_identity_matched"`
	ExternalLeaseCASAcquired       bool   `json:"external_lease_cas_acquired"`
	ComparePerformedUnderLease     bool   `json:"compare_performed_under_lease"`
	DeletionAuthorized             bool   `json:"deletion_authorized"`
	FilesystemMutationAuthorized   bool   `json:"filesystem_mutation_authorized"`
}

type PreDeleteDeletionFinalReadinessEvidence struct {
	SchemaVersion                         string                                `json:"schema_version"`
	Event                                 int                                   `json:"event"`
	ParentEvent                           int                                   `json:"parent_event"`
	AuthorizationDocumentSHA256           string                                `json:"authorization_document_sha256"`
	AuthorizationSHA256                   string                                `json:"authorization_sha256"`
	AuthorizationAdmissionSHA256          string                                `json:"authorization_admission_sha256"`
	ObserverID                            string                                `json:"observer_id"`
	LeaseAuthorityID                      string                                `json:"lease_authority_id"`
	ReviewerID                            string                                `json:"reviewer_id"`
	ObservedAtUnix                        int64                                 `json:"observed_at_unix"`
	ExpiresAtUnix                         int64                                 `json:"expires_at_unix"`
	Synthetic                             bool                                  `json:"synthetic"`
	Revoked                               bool                                  `json:"revoked"`
	ReviewComplete                        bool                                  `json:"review_complete"`
	Items                                 []PreDeleteDeletionFinalReadinessItem `json:"items"`
	ArtifactCount                         int                                   `json:"artifact_count"`
	CompleteArtifactCoverage              bool                                  `json:"complete_artifact_coverage"`
	ExactAuthorizationBinding             bool                                  `json:"exact_authorization_binding"`
	AllFinalIdentitiesMatched             bool                                  `json:"all_final_identities_matched"`
	AllExternalLeaseCASAcquired           bool                                  `json:"all_external_lease_cas_acquired"`
	AllFinalComparesPerformedUnderLease   bool                                  `json:"all_final_compares_performed_under_lease"`
	PreconditionsCompleteAsEvidence       bool                                  `json:"preconditions_complete_as_evidence"`
	TransactionReadyForExecution          bool                                  `json:"transaction_ready_for_execution"`
	DeletionAuthorizedByGate              bool                                  `json:"deletion_authorized_by_gate"`
	FilesystemMutationAuthorizedByGate    bool                                  `json:"filesystem_mutation_authorized_by_gate"`
	DeletionExecutorIncluded              bool                                  `json:"deletion_executor_included"`
	SeparateExecutionGateStillRequired    bool                                  `json:"separate_execution_gate_still_required"`
	Safety                                SafetyBoundary                        `json:"safety"`
	EvidenceSHA256                        string                                `json:"evidence_sha256"`
}

type PreDeleteDeletionFinalReadinessAdmission struct {
	SchemaVersion                         string                                `json:"schema_version"`
	Event                                 int                                   `json:"event"`
	ParentEvent                           int                                   `json:"parent_event"`
	AuthorizationDocumentSHA256           string                                `json:"authorization_document_sha256"`
	AuthorizationSHA256                   string                                `json:"authorization_sha256"`
	AuthorizationAdmissionSHA256          string                                `json:"authorization_admission_sha256"`
	EvidenceDocumentSHA256                string                                `json:"evidence_document_sha256"`
	EvidenceSHA256                        string                                `json:"evidence_sha256"`
	AdmissionUnix                         int64                                 `json:"admission_unix"`
	ObserverID                            string                                `json:"observer_id"`
	LeaseAuthorityID                      string                                `json:"lease_authority_id"`
	ReviewerID                            string                                `json:"reviewer_id"`
	Items                                 []PreDeleteDeletionFinalReadinessItem `json:"items"`
	ArtifactCount                         int                                   `json:"artifact_count"`
	FreshWithinAuthorizationWindow        bool                                  `json:"fresh_within_authorization_window"`
	CompleteArtifactCoverage              bool                                  `json:"complete_artifact_coverage"`
	ExactAuthorizationBinding             bool                                  `json:"exact_authorization_binding"`
	IndependentObserverLeaseReviewer      bool                                  `json:"independent_observer_lease_reviewer"`
	AllFinalIdentitiesMatched             bool                                  `json:"all_final_identities_matched"`
	AllExternalLeaseCASAcquired           bool                                  `json:"all_external_lease_cas_acquired"`
	AllFinalComparesPerformedUnderLease   bool                                  `json:"all_final_compares_performed_under_lease"`
	PreconditionsCompleteAsEvidence       bool                                  `json:"preconditions_complete_as_evidence"`
	TransactionReadyForExecution          bool                                  `json:"transaction_ready_for_execution"`
	DeletionAuthorizedByGate              bool                                  `json:"deletion_authorized_by_gate"`
	FilesystemMutationAuthorizedByGate    bool                                  `json:"filesystem_mutation_authorized_by_gate"`
	DeletionExecutorIncluded              bool                                  `json:"deletion_executor_included"`
	SeparateExecutionGateStillRequired    bool                                  `json:"separate_execution_gate_still_required"`
	Safety                                SafetyBoundary                        `json:"safety"`
	AdmissionSHA256                       string                                `json:"admission_sha256"`
}

// AdmitPreDeleteDeletionFinalReadiness admits only externally produced evidence
// that the exact authorization remains fresh, the external lease CAS succeeded,
// and the final identity comparison matched while the lease was held. This gate
// performs no observation, lease mutation, deletion, or filesystem write and does
// not make the transaction executable.
func AdmitPreDeleteDeletionFinalReadiness(
	retentionRaw, event134Raw []byte,
	suppliedIndex workproductindex.IndexDocument,
	semanticEvidenceRaw, semanticTrustRaw, authorityRegistryRaw, observationResultRaw, observationAuthorizationRaw, proposalRaw, requestRaw, authorizationRaw, readinessRaw []byte,
	observationAdmissionUnix, transactionAdmissionUnix, requestAdmissionUnix, authorizationAdmissionUnix, admissionUnix int64,
) (PreDeleteDeletionFinalReadinessAdmission, error) {
	authorizationAdmission, err := AdmitPreDeleteDeletionExecutionAuthorization(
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
		authorizationRaw,
		observationAdmissionUnix,
		transactionAdmissionUnix,
		requestAdmissionUnix,
		authorizationAdmissionUnix,
	)
	if err != nil {
		return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("execution authorization admission: %w", err)
	}
	if !validUpperSHA256(authorizationAdmission.AdmissionSHA256) || authorizationAdmission.AdmissionSHA256 != preDeleteDeletionExecutionAuthorizationAdmissionIdentity(authorizationAdmission) {
		return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("execution authorization admission identity is invalid")
	}
	if !authorizationAdmission.AuthorizationEvidenceAdmissible || !authorizationAdmission.FreshWithinRequestWindow || !authorizationAdmission.CompleteArtifactCoverage || !authorizationAdmission.ExactRequestBinding || !authorizationAdmission.IndependentAuthorizationReview || !authorizationAdmission.CompareBeforeWriteRequired || !authorizationAdmission.ExternalLeaseCASRequired || !authorizationAdmission.FinalIdentityCompareStillRequired || authorizationAdmission.TransactionReadyForExecution || authorizationAdmission.DeletionAuthorizedByGate || authorizationAdmission.FilesystemMutationAuthorizedByGate || authorizationAdmission.DeletionExecutorIncluded || safetyBoundaryOpened(authorizationAdmission.Safety) {
		return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("execution authorization admission is not eligible for final readiness evidence")
	}

	authorization, err := DecodeStrictJSONBytes[PreDeleteDeletionExecutionAuthorization](authorizationRaw)
	if err != nil {
		return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("decode execution authorization: %w", err)
	}
	request, err := DecodeStrictJSONBytes[PreDeleteDeletionExecutionRequest](requestRaw)
	if err != nil {
		return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("decode execution request: %w", err)
	}
	readiness, err := DecodeStrictJSONBytes[PreDeleteDeletionFinalReadinessEvidence](readinessRaw)
	if err != nil {
		return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("final readiness admission: %w", err)
	}
	if readiness.SchemaVersion != PreDeleteDeletionFinalReadinessEvidenceSchemaVersion || readiness.Event != EventNumber || readiness.ParentEvent != ParentEventNumber {
		return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("unexpected final readiness evidence identity")
	}
	if !validUpperSHA256(readiness.EvidenceSHA256) || readiness.EvidenceSHA256 != preDeleteDeletionFinalReadinessEvidenceIdentity(readiness) {
		return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("final readiness evidence semantic identity is invalid")
	}
	if readiness.AuthorizationDocumentSHA256 != authorizationAdmission.AuthorizationDocumentSHA256 || readiness.AuthorizationSHA256 != authorizationAdmission.AuthorizationSHA256 || readiness.AuthorizationAdmissionSHA256 != authorizationAdmission.AdmissionSHA256 {
		return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("final readiness evidence is not bound to the exact admitted authorization")
	}
	if !validOpaqueID(readiness.ObserverID) || !validOpaqueID(readiness.LeaseAuthorityID) || !validOpaqueID(readiness.ReviewerID) || readiness.ObserverID == readiness.LeaseAuthorityID || readiness.ObserverID == readiness.ReviewerID || readiness.LeaseAuthorityID == readiness.ReviewerID {
		return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("final readiness evidence identities are invalid or not independent")
	}
	if readiness.ObservedAtUnix <= 0 || readiness.ExpiresAtUnix <= readiness.ObservedAtUnix || readiness.ObservedAtUnix < authorizationAdmissionUnix || readiness.ObservedAtUnix > math.MaxInt64-MaxPreDeleteDeletionFinalReadinessTTLSeconds || readiness.ExpiresAtUnix-readiness.ObservedAtUnix > MaxPreDeleteDeletionFinalReadinessTTLSeconds {
		return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("final readiness evidence time window is invalid")
	}
	if readiness.ExpiresAtUnix > authorization.ExpiresAtUnix || admissionUnix < readiness.ObservedAtUnix || admissionUnix > readiness.ExpiresAtUnix || admissionUnix > authorization.ExpiresAtUnix {
		return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("final readiness admission is outside the authorization or evidence window")
	}
	if readiness.Synthetic || readiness.Revoked || !readiness.ReviewComplete || !readiness.CompleteArtifactCoverage || !readiness.ExactAuthorizationBinding || !readiness.AllFinalIdentitiesMatched || !readiness.AllExternalLeaseCASAcquired || !readiness.AllFinalComparesPerformedUnderLease || !readiness.PreconditionsCompleteAsEvidence || readiness.TransactionReadyForExecution || readiness.DeletionAuthorizedByGate || readiness.FilesystemMutationAuthorizedByGate || readiness.DeletionExecutorIncluded || !readiness.SeparateExecutionGateStillRequired || safetyBoundaryOpened(readiness.Safety) {
		return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("final readiness evidence boundary is invalid")
	}
	if readiness.ArtifactCount != len(readiness.Items) || len(readiness.Items) == 0 || len(readiness.Items) > MaxArtifacts || len(readiness.Items) != len(authorizationAdmission.Items) || len(readiness.Items) != len(request.Items) {
		return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("final readiness artifact accounting is invalid")
	}

	items := append([]PreDeleteDeletionFinalReadinessItem(nil), readiness.Items...)
	for index, item := range items {
		if !validOpaqueID(item.ArtifactID) || !validUpperSHA256(item.AuthorizationItemSHA256) || !validUpperSHA256(item.FinalSourceIdentitySHA256) || !validUpperSHA256(item.FinalContentSHA256) || !validUpperSHA256(item.FinalArtifactInputSHA256) || !validUpperSHA256(item.FinalIdentityEvidenceSHA256) || !validUpperSHA256(item.LeaseCASEvidenceSHA256) || !validUpperSHA256(item.IndependentReviewSHA256) || item.FinalIdentityEvidenceSHA256 == item.LeaseCASEvidenceSHA256 || item.FinalIdentityEvidenceSHA256 == item.IndependentReviewSHA256 || item.LeaseCASEvidenceSHA256 == item.IndependentReviewSHA256 || item.LeaseScope != PreDeleteDeletionExecutionLeaseScope || item.LeaseGeneration == 0 || !item.FinalIdentityMatched || !item.ExternalLeaseCASAcquired || !item.ComparePerformedUnderLease || item.DeletionAuthorized || item.FilesystemMutationAuthorized {
			return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("final readiness item boundary is invalid")
		}
		if index > 0 && items[index-1].ArtifactID >= item.ArtifactID {
			return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("final readiness artifacts must be strictly sorted and unique")
		}
		if item.LeaseAcquiredAtUnix <= 0 || item.FinalIdentityComparedAtUnix < item.LeaseAcquiredAtUnix || item.LeaseExpiresAtUnix <= item.FinalIdentityComparedAtUnix || item.FinalIdentityComparedAtUnix > readiness.ObservedAtUnix || item.LeaseExpiresAtUnix < readiness.ExpiresAtUnix || admissionUnix > item.LeaseExpiresAtUnix {
			return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("final readiness lease/compare ordering is invalid")
		}
		authorizationItem := authorizationAdmission.Items[index]
		requestItem := request.Items[index]
		if item.ArtifactID != authorizationItem.ArtifactID || item.ArtifactID != requestItem.ArtifactID || item.AuthorizationItemSHA256 != canonicalIdentity(authorizationItem) {
			return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("final readiness item does not match exact authorization item")
		}
		if item.FinalSourceIdentitySHA256 != requestItem.ExpectedSourceIdentitySHA256 || item.FinalContentSHA256 != requestItem.ExpectedContentSHA256 || item.FinalArtifactInputSHA256 != requestItem.ExpectedArtifactInputSHA256 {
			return PreDeleteDeletionFinalReadinessAdmission{}, fmt.Errorf("final readiness identity does not match exact execution request")
		}
	}

	admission := PreDeleteDeletionFinalReadinessAdmission{
		SchemaVersion:                       PreDeleteDeletionFinalReadinessAdmissionSchemaVersion,
		Event:                               EventNumber,
		ParentEvent:                         ParentEventNumber,
		AuthorizationDocumentSHA256:         authorizationAdmission.AuthorizationDocumentSHA256,
		AuthorizationSHA256:                 authorizationAdmission.AuthorizationSHA256,
		AuthorizationAdmissionSHA256:        authorizationAdmission.AdmissionSHA256,
		EvidenceDocumentSHA256:              upperSHA256Bytes(readinessRaw),
		EvidenceSHA256:                      readiness.EvidenceSHA256,
		AdmissionUnix:                       admissionUnix,
		ObserverID:                          readiness.ObserverID,
		LeaseAuthorityID:                    readiness.LeaseAuthorityID,
		ReviewerID:                          readiness.ReviewerID,
		Items:                               items,
		ArtifactCount:                       len(items),
		FreshWithinAuthorizationWindow:      true,
		CompleteArtifactCoverage:            true,
		ExactAuthorizationBinding:           true,
		IndependentObserverLeaseReviewer:    true,
		AllFinalIdentitiesMatched:           true,
		AllExternalLeaseCASAcquired:         true,
		AllFinalComparesPerformedUnderLease: true,
		PreconditionsCompleteAsEvidence:     true,
		TransactionReadyForExecution:        false,
		DeletionAuthorizedByGate:            false,
		FilesystemMutationAuthorizedByGate:  false,
		DeletionExecutorIncluded:            false,
		SeparateExecutionGateStillRequired:  true,
		Safety:                              readiness.Safety,
	}
	admission.AdmissionSHA256 = preDeleteDeletionFinalReadinessAdmissionIdentity(admission)
	return admission, nil
}

func preDeleteDeletionFinalReadinessEvidenceIdentity(evidence PreDeleteDeletionFinalReadinessEvidence) string {
	copy := evidence
	copy.EvidenceSHA256 = ""
	copy.Items = append([]PreDeleteDeletionFinalReadinessItem(nil), evidence.Items...)
	sort.Slice(copy.Items, func(i, j int) bool { return copy.Items[i].ArtifactID < copy.Items[j].ArtifactID })
	return canonicalIdentity(copy)
}

func preDeleteDeletionFinalReadinessAdmissionIdentity(admission PreDeleteDeletionFinalReadinessAdmission) string {
	copy := admission
	copy.AdmissionSHA256 = ""
	copy.Items = append([]PreDeleteDeletionFinalReadinessItem(nil), admission.Items...)
	sort.Slice(copy.Items, func(i, j int) bool { return copy.Items[i].ArtifactID < copy.Items[j].ArtifactID })
	return canonicalIdentity(copy)
}
