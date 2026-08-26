package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/workproductindex"
)

const (
	PreDeleteIdentityObservationResultSchemaVersion     = "modops.event143-predelete-identity-observation-result.v1"
	PreDeleteIdentityObservationAdmissionSchemaVersion = "modops.event143-predelete-identity-observation-result-admission.v1"
	PreDeleteObservationMatched                         = "matched"
	PreDeleteObservationMismatch                        = "mismatch"
	PreDeleteObservationUnavailable                     = "unavailable"
	MaxPreDeleteObservationAgeSeconds             int64 = 300
)

type PreDeleteIdentityObservationResultItem struct {
	RequestedArtifactID          string `json:"requested_artifact_id"`
	ObservedArtifactID           string `json:"observed_artifact_id,omitempty"`
	ObservedArtifactKind         string `json:"observed_artifact_kind,omitempty"`
	ObservedWorkProductID        string `json:"observed_work_product_id,omitempty"`
	ObservedSourceIdentitySHA256 string `json:"observed_source_identity_sha256,omitempty"`
	ObservedContentSHA256        string `json:"observed_content_sha256,omitempty"`
	ObservedArtifactInputSHA256  string `json:"observed_artifact_input_sha256,omitempty"`
	BoundTrustedPlanSHA256       string `json:"bound_trusted_plan_sha256,omitempty"`
	ObservationEvidenceSHA256    string `json:"observation_evidence_sha256"`
	Status                       string `json:"status"`
	ObservationExecuted          bool   `json:"observation_executed"`
}

type PreDeleteIdentityObservationResult struct {
	SchemaVersion                 string                                   `json:"schema_version"`
	Event                         int                                      `json:"event"`
	ParentEvent                   int                                      `json:"parent_event"`
	RequestSHA256                 string                                   `json:"request_sha256"`
	ObservedUnix                  int64                                    `json:"observed_unix"`
	Items                         []PreDeleteIdentityObservationResultItem `json:"items"`
	CompleteRequestAccounting     bool                                     `json:"complete_request_accounting"`
	ExternallyProduced            bool                                     `json:"externally_produced"`
	SyntheticEvidence             bool                                     `json:"synthetic_evidence"`
	ObservationExecutedByThisGate bool                                     `json:"observation_executed_by_this_gate"`
	DeletionAuthorized            bool                                     `json:"deletion_authorized"`
	FilesystemMutationAuthorized  bool                                     `json:"filesystem_mutation_authorized"`
	ResultSHA256                  string                                   `json:"result_sha256"`
}

type PreDeleteIdentityObservationAdmission struct {
	SchemaVersion                          string         `json:"schema_version"`
	Event                                  int            `json:"event"`
	ParentEvent                            int            `json:"parent_event"`
	RequestSHA256                          string         `json:"request_sha256"`
	ObservationResultDocumentSHA256        string         `json:"observation_result_document_sha256"`
	ObservationResultSHA256                string         `json:"observation_result_sha256"`
	ObservedUnix                           int64          `json:"observed_unix"`
	AdmissionUnix                          int64          `json:"admission_unix"`
	FreshWithinBound                       bool           `json:"fresh_within_bound"`
	CompleteResultAccounting               bool           `json:"complete_result_accounting"`
	MatchedCount                           int            `json:"matched_count"`
	MismatchCount                          int            `json:"mismatch_count"`
	UnavailableCount                       int            `json:"unavailable_count"`
	AllIdentitiesMatched                   bool           `json:"all_identities_matched"`
	MismatchOrUnavailableFailsClosed       bool           `json:"mismatch_or_unavailable_fails_closed"`
	ExternalObservationClaimOnly           bool           `json:"external_observation_claim_only"`
	ExternalAuthorizationSemanticsVerified bool           `json:"external_authorization_semantics_verified"`
	ObservationExecutedByThisGate          bool           `json:"observation_executed_by_this_gate"`
	FutureDeletionTransactionReady         bool           `json:"future_deletion_transaction_ready"`
	DeletionAuthorized                     bool           `json:"deletion_authorized"`
	DeletionExecutorIncluded               bool           `json:"deletion_executor_included"`
	FilesystemMutationAuthorized           bool           `json:"filesystem_mutation_authorized"`
	Safety                                  SafetyBoundary `json:"safety"`
	AdmissionSHA256                         string         `json:"admission_sha256"`
}

// AdmitPreDeleteIdentityObservationResult validates a separately produced,
// bounded identity-observation result against the exact reconstructed request.
// It performs no observation, Game/MO2 read, filesystem mutation, or deletion.
// A matched result remains evidence only; it never grants deletion authority or
// makes a future deletion transaction ready.
func AdmitPreDeleteIdentityObservationResult(
	retentionRaw, event134Raw []byte,
	suppliedIndex workproductindex.IndexDocument,
	semanticEvidenceRaw, semanticTrustRaw, authorityRegistryRaw, observationResultRaw []byte,
	admissionUnix int64,
) (PreDeleteIdentityObservationAdmission, error) {
	request, err := BuildPreDeleteIdentityRevalidationRequest(
		retentionRaw,
		event134Raw,
		suppliedIndex,
		semanticEvidenceRaw,
		semanticTrustRaw,
		authorityRegistryRaw,
	)
	if err != nil {
		return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("pre-delete revalidation request: %w", err)
	}
	if !validUpperSHA256(request.RequestSHA256) || request.RequestSHA256 != preDeleteIdentityRevalidationRequestIdentity(request) {
		return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("pre-delete request identity is invalid")
	}
	if !request.CompleteSafeToDeleteAccounting || !request.LogicalIdentityOnly || !request.ImmediatePreDeleteObservation || !request.FutureResultAdmissionRequired || request.IdentityObservationExecuted || request.DeletionAuthorized || request.DeletionExecutorIncluded || request.FilesystemMutationAuthorized || safetyBoundaryOpened(request.Safety) {
		return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("pre-delete request boundary is invalid")
	}

	result, err := DecodeStrictJSONBytes[PreDeleteIdentityObservationResult](observationResultRaw)
	if err != nil {
		return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("observation result admission: %w", err)
	}
	if result.SchemaVersion != PreDeleteIdentityObservationResultSchemaVersion || result.Event != EventNumber || result.ParentEvent != ParentEventNumber {
		return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("unexpected observation result identity")
	}
	if result.RequestSHA256 != request.RequestSHA256 || !validUpperSHA256(result.RequestSHA256) {
		return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("observation result does not bind the exact request")
	}
	if !result.CompleteRequestAccounting || !result.ExternallyProduced || result.SyntheticEvidence || result.ObservationExecutedByThisGate || result.DeletionAuthorized || result.FilesystemMutationAuthorized {
		return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("observation result boundary is invalid")
	}
	if !validUpperSHA256(result.ResultSHA256) || result.ResultSHA256 != preDeleteObservationResultIdentity(result) {
		return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("observation result identity is invalid")
	}
	if result.ObservedUnix <= 0 || admissionUnix < result.ObservedUnix || admissionUnix-result.ObservedUnix > MaxPreDeleteObservationAgeSeconds {
		return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("observation result is outside the bounded freshness window")
	}
	if len(result.Items) != len(request.Items) || len(result.Items) != request.SafeToDeleteClassificationCount || len(result.Items) > MaxArtifacts {
		return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("observation result accounting mismatch")
	}

	matched := 0
	mismatched := 0
	unavailable := 0
	for index, requestItem := range request.Items {
		item := result.Items[index]
		if index > 0 && result.Items[index-1].RequestedArtifactID >= item.RequestedArtifactID {
			return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("observation result items are not strictly sorted and unique")
		}
		if item.RequestedArtifactID != requestItem.ArtifactID || !validUpperSHA256(item.ObservationEvidenceSHA256) {
			return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("observation result item does not bind the requested artifact")
		}

		switch item.Status {
		case PreDeleteObservationUnavailable:
			if item.ObservationExecuted || item.ObservedArtifactID != "" || item.ObservedArtifactKind != "" || item.ObservedWorkProductID != "" || item.ObservedSourceIdentitySHA256 != "" || item.ObservedContentSHA256 != "" || item.ObservedArtifactInputSHA256 != "" || item.BoundTrustedPlanSHA256 != "" {
				return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("unavailable observation contains executed identity material")
			}
			unavailable++
		case PreDeleteObservationMatched, PreDeleteObservationMismatch:
			if !item.ObservationExecuted || !validOpaqueID(item.ObservedArtifactID) || !validArtifactKind(item.ObservedArtifactKind) || !validUpperSHA256(item.ObservedSourceIdentitySHA256) || !validUpperSHA256(item.ObservedContentSHA256) || !validUpperSHA256(item.ObservedArtifactInputSHA256) || !validUpperSHA256(item.BoundTrustedPlanSHA256) {
				return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("executed observation contains invalid identity material")
			}
			if item.ObservedWorkProductID != "" && !validWorkProductID(item.ObservedWorkProductID) {
				return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("executed observation contains invalid work-product identity")
			}
			exactMatch := item.ObservedArtifactID == requestItem.ArtifactID &&
				item.ObservedArtifactKind == requestItem.ArtifactKind &&
				item.ObservedWorkProductID == requestItem.WorkProductID &&
				item.ObservedSourceIdentitySHA256 == requestItem.ExpectedSourceIdentitySHA256 &&
				item.ObservedContentSHA256 == requestItem.ExpectedContentSHA256 &&
				item.ObservedArtifactInputSHA256 == requestItem.ExpectedArtifactInputSHA256 &&
				item.BoundTrustedPlanSHA256 == requestItem.TrustedPlanSHA256
			if exactMatch && item.Status != PreDeleteObservationMatched {
				return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("exact observation is mislabeled as mismatch")
			}
			if !exactMatch && item.Status != PreDeleteObservationMismatch {
				return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("non-exact observation is mislabeled as matched")
			}
			if exactMatch {
				matched++
			} else {
				mismatched++
			}
		default:
			return PreDeleteIdentityObservationAdmission{}, fmt.Errorf("unsupported observation status")
		}
	}

	admission := PreDeleteIdentityObservationAdmission{
		SchemaVersion:                          PreDeleteIdentityObservationAdmissionSchemaVersion,
		Event:                                  EventNumber,
		ParentEvent:                            ParentEventNumber,
		RequestSHA256:                          request.RequestSHA256,
		ObservationResultDocumentSHA256:        upperSHA256Bytes(observationResultRaw),
		ObservationResultSHA256:                result.ResultSHA256,
		ObservedUnix:                           result.ObservedUnix,
		AdmissionUnix:                          admissionUnix,
		FreshWithinBound:                       true,
		CompleteResultAccounting:               true,
		MatchedCount:                           matched,
		MismatchCount:                          mismatched,
		UnavailableCount:                       unavailable,
		AllIdentitiesMatched:                   mismatched == 0 && unavailable == 0,
		MismatchOrUnavailableFailsClosed:       true,
		ExternalObservationClaimOnly:           true,
		ExternalAuthorizationSemanticsVerified: false,
		ObservationExecutedByThisGate:          false,
		FutureDeletionTransactionReady:         false,
		DeletionAuthorized:                     false,
		DeletionExecutorIncluded:               false,
		FilesystemMutationAuthorized:           false,
		Safety:                                  request.Safety,
	}
	admission.AdmissionSHA256 = preDeleteObservationAdmissionIdentity(admission)
	return admission, nil
}

func preDeleteObservationResultIdentity(result PreDeleteIdentityObservationResult) string {
	copy := result
	copy.ResultSHA256 = ""
	copy.Items = append([]PreDeleteIdentityObservationResultItem(nil), result.Items...)
	sort.Slice(copy.Items, func(i, j int) bool { return copy.Items[i].RequestedArtifactID < copy.Items[j].RequestedArtifactID })
	return canonicalIdentity(copy)
}

func preDeleteObservationAdmissionIdentity(admission PreDeleteIdentityObservationAdmission) string {
	copy := admission
	copy.AdmissionSHA256 = ""
	return canonicalIdentity(copy)
}

func upperSHA256Bytes(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
