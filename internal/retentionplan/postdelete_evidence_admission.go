package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"math"
	"strings"
)

const (
	PostDeleteEvidenceAdmissionEvidenceSchemaVersion       = "modops.event146-post-delete-evidence.v1"
	PostDeleteEvidenceAdmissionSchemaVersion               = "modops.event146-post-delete-evidence-admission.v1"
	PostDeleteEvidenceAdmissionEventNumber                 = 146
	PostDeleteEvidenceAdmissionParentEventNumber           = 145
	MaxPostDeleteEvidenceAdmissionTTLSeconds         int64 = 300
)

type PostDeleteEvidenceItem struct {
	LogicalArtifactID              string `json:"logical_artifact_id"`
	SourceIdentitySHA256           string `json:"source_identity_sha256"`
	ContentSHA256                  string `json:"content_sha256"`
	ExpectedReclaimBytes           uint64 `json:"expected_reclaim_bytes"`
	MeasuredReclaimBytes           uint64 `json:"measured_reclaim_bytes"`
	EvidenceKind                   string `json:"evidence_kind"`
	AbsenceEvidenceSHA256          string `json:"absence_evidence_sha256"`
	ReclaimMeasurementSHA256       string `json:"reclaim_measurement_sha256"`
	IndependentReviewSHA256        string `json:"independent_review_sha256"`
	ArtifactAbsent                 bool   `json:"artifact_absent"`
	AbsenceObservedExternally      bool   `json:"absence_observed_externally"`
	ReclaimMeasuredExternally      bool   `json:"reclaim_measured_externally"`
	DeletionAuthorizedByEvidence   bool   `json:"deletion_authorized_by_evidence"`
	FilesystemMutationAuthorized   bool   `json:"filesystem_mutation_authorized"`
	CapacityCreditAuthorizedByItem bool   `json:"capacity_credit_authorized_by_item"`
}

type PostDeleteEvidence struct {
	SchemaVersion                  string                   `json:"schema_version"`
	Event                          int                      `json:"event"`
	ParentEvent                    int                      `json:"parent_event"`
	Event145RequestDocumentSHA256  string                   `json:"event145_request_document_sha256"`
	Event145RequestSHA256          string                   `json:"event145_request_sha256"`
	ObserverID                     string                   `json:"observer_id"`
	ReviewerID                     string                   `json:"reviewer_id"`
	ObservedAtUnix                 int64                    `json:"observed_at_unix"`
	ExpiresAtUnix                  int64                    `json:"expires_at_unix"`
	Synthetic                      bool                     `json:"synthetic"`
	Revoked                        bool                     `json:"revoked"`
	ReviewComplete                 bool                     `json:"review_complete"`
	Items                          []PostDeleteEvidenceItem `json:"items"`
	ItemCount                      int                      `json:"item_count"`
	CompleteArtifactCoverage       bool                     `json:"complete_artifact_coverage"`
	ExactRequestBinding            bool                     `json:"exact_request_binding"`
	AllArtifactsAbsent             bool                     `json:"all_artifacts_absent"`
	AllReclaimMeasurementsExternal bool                     `json:"all_reclaim_measurements_external"`
	MeasuredReclaimBytes           uint64                   `json:"measured_reclaim_bytes"`
	CapacityCreditBytes            uint64                   `json:"capacity_credit_bytes"`
	DeletionObservedByGate         bool                     `json:"deletion_observed_by_gate"`
	FilesystemObservationByGate    bool                     `json:"filesystem_observation_by_gate"`
	FilesystemMutationByGate       bool                     `json:"filesystem_mutation_by_gate"`
	CapacityCreditAuthorizedByGate bool                     `json:"capacity_credit_authorized_by_gate"`
	DevelopmentEvidenceOnly        bool                     `json:"development_evidence_only"`
	PlanningOnly                   bool                     `json:"planning_only"`
	ProductionScopeIncluded        bool                     `json:"production_scope_included"`
	Safety                         SafetyBoundary           `json:"safety"`
	EvidenceSHA256                 string                   `json:"evidence_sha256"`
}

type PostDeleteEvidenceAdmission struct {
	SchemaVersion                        string                   `json:"schema_version"`
	Event                                int                      `json:"event"`
	ParentEvent                          int                      `json:"parent_event"`
	Event145RequestDocumentSHA256        string                   `json:"event145_request_document_sha256"`
	Event145RequestSHA256                string                   `json:"event145_request_sha256"`
	EvidenceDocumentSHA256               string                   `json:"evidence_document_sha256"`
	EvidenceSHA256                       string                   `json:"evidence_sha256"`
	AdmissionUnix                        int64                    `json:"admission_unix"`
	ObserverID                           string                   `json:"observer_id"`
	ReviewerID                           string                   `json:"reviewer_id"`
	Items                                []PostDeleteEvidenceItem `json:"items"`
	ItemCount                            int                      `json:"item_count"`
	ExpectedReclaimBytes                 uint64                   `json:"expected_reclaim_bytes"`
	MeasuredReclaimBytes                 uint64                   `json:"measured_reclaim_bytes"`
	ConfirmedReclaimBytes                uint64                   `json:"confirmed_reclaim_bytes"`
	CapacityCreditBytes                  uint64                   `json:"capacity_credit_bytes"`
	FreshEvidence                        bool                     `json:"fresh_evidence"`
	CompleteArtifactCoverage             bool                     `json:"complete_artifact_coverage"`
	ExactRequestBinding                  bool                     `json:"exact_request_binding"`
	IndependentObserverReviewer          bool                     `json:"independent_observer_reviewer"`
	AllArtifactsAbsent                   bool                     `json:"all_artifacts_absent"`
	ExternalReclaimMeasurementAdmitted   bool                     `json:"external_reclaim_measurement_admitted"`
	PostDeleteEvidenceAdmissible         bool                     `json:"post_delete_evidence_admissible"`
	CapacityCreditAuthorizedByGate       bool                     `json:"capacity_credit_authorized_by_gate"`
	DeletionAuthorizedByGate             bool                     `json:"deletion_authorized_by_gate"`
	FilesystemObservationPerformedByGate bool                     `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate   bool                     `json:"filesystem_mutation_authorized_by_gate"`
	SeparateCapacitySettlementRequired   bool                     `json:"separate_capacity_settlement_required"`
	DevelopmentEvidenceOnly              bool                     `json:"development_evidence_only"`
	PlanningOnly                         bool                     `json:"planning_only"`
	ProductionScopeIncluded              bool                     `json:"production_scope_included"`
	Safety                               SafetyBoundary           `json:"safety"`
	AdmissionSHA256                      string                   `json:"admission_sha256"`
}

// AdmitPostDeleteEvidence admits only externally produced, independently reviewed
// evidence that exactly covers the validated Event145 request. The gate performs
// no filesystem observation or mutation and grants no reclaimed-capacity credit.
// Any measured bytes remain development evidence until a separate capacity
// settlement gate is independently authorized and validated.
func AdmitPostDeleteEvidence(ledger DeferredReclaimLedger, requestRaw, evidenceRaw []byte, admissionUnix int64) (PostDeleteEvidenceAdmission, error) {
	expectedRequest, err := BuildPostDeleteEvidenceRequest(ledger)
	if err != nil {
		return PostDeleteEvidenceAdmission{}, fmt.Errorf("rebuild Event145 post-delete evidence request: %w", err)
	}
	request, err := DecodeStrictJSONBytes[PostDeleteEvidenceRequest](requestRaw)
	if err != nil {
		return PostDeleteEvidenceAdmission{}, fmt.Errorf("decode Event145 post-delete evidence request: %w", err)
	}
	if request.SchemaVersion != PostDeleteEvidenceRequestSchemaVersion || request.Event != PostDeleteEvidenceEventNumber || request.ParentEvent != PostDeleteEvidenceParentEventNumber {
		return PostDeleteEvidenceAdmission{}, fmt.Errorf("unexpected Event145 post-delete evidence request identity")
	}
	if !validUpperSHA256(request.RequestSHA256) || request.RequestSHA256 != postDeleteEvidenceRequestIdentity(request) || request.RequestSHA256 != expectedRequest.RequestSHA256 {
		return PostDeleteEvidenceAdmission{}, fmt.Errorf("Event145 post-delete evidence request semantic identity is invalid")
	}
	if request.Event144DeferredReclaimSHA256 != expectedRequest.Event144DeferredReclaimSHA256 || request.ItemCount != expectedRequest.ItemCount || request.ExpectedReclaimBytes != expectedRequest.ExpectedReclaimBytes || request.ConfirmedReclaimBytes != 0 || request.CapacityCreditBytes != 0 || !request.ExternalDeletionEvidenceRequired || !request.IndependentReviewRequired || request.SyntheticEvidenceAccepted || request.DeletionObservedByGate || request.FilesystemObservationByGate || request.CapacityCreditAuthorizedByGate || !request.DevelopmentEvidenceOnly || !request.PlanningOnly || request.ProductionScopeIncluded || safetyBoundaryOpened(request.Safety) {
		return PostDeleteEvidenceAdmission{}, fmt.Errorf("Event145 post-delete evidence request widened observation or capacity authority")
	}

	evidence, err := DecodeStrictJSONBytes[PostDeleteEvidence](evidenceRaw)
	if err != nil {
		return PostDeleteEvidenceAdmission{}, fmt.Errorf("decode Event146 post-delete evidence: %w", err)
	}
	if evidence.SchemaVersion != PostDeleteEvidenceAdmissionEvidenceSchemaVersion || evidence.Event != PostDeleteEvidenceAdmissionEventNumber || evidence.ParentEvent != PostDeleteEvidenceAdmissionParentEventNumber {
		return PostDeleteEvidenceAdmission{}, fmt.Errorf("unexpected Event146 post-delete evidence identity")
	}
	if !validUpperSHA256(evidence.EvidenceSHA256) || evidence.EvidenceSHA256 != postDeleteEvidenceIdentity(evidence) {
		return PostDeleteEvidenceAdmission{}, fmt.Errorf("Event146 post-delete evidence semantic identity is invalid")
	}
	requestDocumentSHA256 := upperSHA256Bytes(requestRaw)
	if evidence.Event145RequestDocumentSHA256 != requestDocumentSHA256 || evidence.Event145RequestSHA256 != request.RequestSHA256 || !evidence.ExactRequestBinding {
		return PostDeleteEvidenceAdmission{}, fmt.Errorf("Event146 post-delete evidence is not bound to the exact Event145 request")
	}
	if !validOpaqueID(evidence.ObserverID) || !validOpaqueID(evidence.ReviewerID) || evidence.ObserverID == evidence.ReviewerID {
		return PostDeleteEvidenceAdmission{}, fmt.Errorf("Event146 observer and reviewer identities are invalid or not independent")
	}
	if evidence.ObservedAtUnix <= 0 || evidence.ExpiresAtUnix <= evidence.ObservedAtUnix || evidence.ObservedAtUnix > math.MaxInt64-MaxPostDeleteEvidenceAdmissionTTLSeconds || evidence.ExpiresAtUnix-evidence.ObservedAtUnix > MaxPostDeleteEvidenceAdmissionTTLSeconds || admissionUnix < evidence.ObservedAtUnix || admissionUnix > evidence.ExpiresAtUnix {
		return PostDeleteEvidenceAdmission{}, fmt.Errorf("Event146 post-delete evidence freshness window is invalid")
	}
	if evidence.Synthetic || evidence.Revoked || !evidence.ReviewComplete || !evidence.CompleteArtifactCoverage || !evidence.AllArtifactsAbsent || !evidence.AllReclaimMeasurementsExternal || evidence.CapacityCreditBytes != 0 || evidence.DeletionObservedByGate || evidence.FilesystemObservationByGate || evidence.FilesystemMutationByGate || evidence.CapacityCreditAuthorizedByGate || !evidence.DevelopmentEvidenceOnly || !evidence.PlanningOnly || evidence.ProductionScopeIncluded || safetyBoundaryOpened(evidence.Safety) {
		return PostDeleteEvidenceAdmission{}, fmt.Errorf("Event146 post-delete evidence boundary is invalid")
	}
	if evidence.ItemCount != len(evidence.Items) || evidence.ItemCount != len(request.Items) || evidence.ItemCount <= 0 || evidence.ItemCount > MaxDeferredReclaimItems {
		return PostDeleteEvidenceAdmission{}, fmt.Errorf("Event146 post-delete evidence item accounting is invalid")
	}

	items := append([]PostDeleteEvidenceItem(nil), evidence.Items...)
	var measured uint64
	for index, item := range items {
		if !validOpaqueID(item.LogicalArtifactID) || !validUpperSHA256(item.SourceIdentitySHA256) || !validUpperSHA256(item.ContentSHA256) || item.ExpectedReclaimBytes == 0 || item.EvidenceKind != PostDeleteEvidenceKind || !validUpperSHA256(item.AbsenceEvidenceSHA256) || !validUpperSHA256(item.ReclaimMeasurementSHA256) || !validUpperSHA256(item.IndependentReviewSHA256) || item.AbsenceEvidenceSHA256 == item.ReclaimMeasurementSHA256 || item.AbsenceEvidenceSHA256 == item.IndependentReviewSHA256 || item.ReclaimMeasurementSHA256 == item.IndependentReviewSHA256 || !item.ArtifactAbsent || !item.AbsenceObservedExternally || !item.ReclaimMeasuredExternally || item.DeletionAuthorizedByEvidence || item.FilesystemMutationAuthorized || item.CapacityCreditAuthorizedByItem {
			return PostDeleteEvidenceAdmission{}, fmt.Errorf("Event146 post-delete evidence item boundary is invalid")
		}
		if index > 0 && items[index-1].LogicalArtifactID >= item.LogicalArtifactID {
			return PostDeleteEvidenceAdmission{}, fmt.Errorf("Event146 post-delete evidence items must be strictly sorted and unique")
		}
		requestItem := request.Items[index]
		if item.LogicalArtifactID != requestItem.LogicalArtifactID || item.SourceIdentitySHA256 != requestItem.SourceIdentitySHA256 || item.ContentSHA256 != requestItem.ContentSHA256 || item.ExpectedReclaimBytes != requestItem.ExpectedReclaimBytes || item.EvidenceKind != requestItem.RequiredEvidenceKind {
			return PostDeleteEvidenceAdmission{}, fmt.Errorf("Event146 post-delete evidence item does not match exact Event145 request")
		}
		if item.MeasuredReclaimBytes > item.ExpectedReclaimBytes {
			return PostDeleteEvidenceAdmission{}, fmt.Errorf("Event146 measured reclaim exceeds fail-closed expected bound")
		}
		if measured > math.MaxUint64-item.MeasuredReclaimBytes {
			return PostDeleteEvidenceAdmission{}, fmt.Errorf("Event146 measured reclaim byte accounting overflow")
		}
		measured += item.MeasuredReclaimBytes
	}
	if measured != evidence.MeasuredReclaimBytes || measured > request.ExpectedReclaimBytes {
		return PostDeleteEvidenceAdmission{}, fmt.Errorf("Event146 measured reclaim aggregate is invalid")
	}

	admission := PostDeleteEvidenceAdmission{
		SchemaVersion:                        PostDeleteEvidenceAdmissionSchemaVersion,
		Event:                                PostDeleteEvidenceAdmissionEventNumber,
		ParentEvent:                          PostDeleteEvidenceAdmissionParentEventNumber,
		Event145RequestDocumentSHA256:        requestDocumentSHA256,
		Event145RequestSHA256:                request.RequestSHA256,
		EvidenceDocumentSHA256:               upperSHA256Bytes(evidenceRaw),
		EvidenceSHA256:                       evidence.EvidenceSHA256,
		AdmissionUnix:                        admissionUnix,
		ObserverID:                           evidence.ObserverID,
		ReviewerID:                           evidence.ReviewerID,
		Items:                                items,
		ItemCount:                            len(items),
		ExpectedReclaimBytes:                 request.ExpectedReclaimBytes,
		MeasuredReclaimBytes:                 measured,
		ConfirmedReclaimBytes:                measured,
		CapacityCreditBytes:                  0,
		FreshEvidence:                        true,
		CompleteArtifactCoverage:             true,
		ExactRequestBinding:                  true,
		IndependentObserverReviewer:          true,
		AllArtifactsAbsent:                   true,
		ExternalReclaimMeasurementAdmitted:   true,
		PostDeleteEvidenceAdmissible:         true,
		CapacityCreditAuthorizedByGate:       false,
		DeletionAuthorizedByGate:             false,
		FilesystemObservationPerformedByGate: false,
		FilesystemMutationAuthorizedByGate:   false,
		SeparateCapacitySettlementRequired:   true,
		DevelopmentEvidenceOnly:              true,
		PlanningOnly:                         true,
		ProductionScopeIncluded:              false,
		Safety: SafetyBoundary{
			DevelopmentOnly: true,
			PlanningOnly:    true,
		},
	}
	admission.AdmissionSHA256 = postDeleteEvidenceAdmissionIdentity(admission)
	return admission, nil
}

func postDeleteEvidenceIdentity(evidence PostDeleteEvidence) string {
	copyEvidence := evidence
	copyEvidence.EvidenceSHA256 = ""
	encoded, err := json.Marshal(copyEvidence)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func postDeleteEvidenceAdmissionIdentity(admission PostDeleteEvidenceAdmission) string {
	copyAdmission := admission
	copyAdmission.AdmissionSHA256 = ""
	encoded, err := json.Marshal(copyAdmission)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
