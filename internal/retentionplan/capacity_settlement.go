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
	CapacitySettlementEvidenceSchemaVersion        = "modops.event147-capacity-settlement-evidence.v1"
	CapacitySettlementAdmissionSchemaVersion       = "modops.event147-capacity-settlement-admission.v1"
	CapacitySettlementEventNumber                  = 147
	CapacitySettlementParentEventNumber            = 146
	MaxCapacitySettlementTTLSeconds          int64 = 300
)

type CapacitySettlementEvidence struct {
	SchemaVersion                       string         `json:"schema_version"`
	Event                               int            `json:"event"`
	ParentEvent                         int            `json:"parent_event"`
	Event146AdmissionDocumentSHA256     string         `json:"event146_admission_document_sha256"`
	Event146AdmissionSHA256             string         `json:"event146_admission_sha256"`
	SettlementAuthorityID               string         `json:"settlement_authority_id"`
	ReviewerID                          string         `json:"reviewer_id"`
	SettledAtUnix                       int64          `json:"settled_at_unix"`
	ExpiresAtUnix                       int64          `json:"expires_at_unix"`
	Synthetic                           bool           `json:"synthetic"`
	Revoked                             bool           `json:"revoked"`
	ReviewComplete                      bool           `json:"review_complete"`
	ExactAdmissionBinding               bool           `json:"exact_admission_binding"`
	CompleteSettlementCoverage          bool           `json:"complete_settlement_coverage"`
	ConfirmedReclaimBytes               uint64         `json:"confirmed_reclaim_bytes"`
	RequestedCapacityCreditBytes        uint64         `json:"requested_capacity_credit_bytes"`
	SettlementEvidenceSHA256            string         `json:"settlement_evidence_sha256"`
	IndependentReviewSHA256             string         `json:"independent_review_sha256"`
	DevelopmentCapacityCreditOnly       bool           `json:"development_capacity_credit_only"`
	CapacityCreditUsableForInstallation bool           `json:"capacity_credit_usable_for_installation"`
	RuntimeCapacityClaimed              bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityCreditAuthorized  bool           `json:"production_capacity_credit_authorized"`
	FilesystemMutationAuthorized        bool           `json:"filesystem_mutation_authorized"`
	DeletionAuthorized                  bool           `json:"deletion_authorized"`
	ProductionScopeIncluded             bool           `json:"production_scope_included"`
	Safety                              SafetyBoundary `json:"safety"`
	EvidenceSHA256                      string         `json:"evidence_sha256"`
}

type CapacitySettlementAdmission struct {
	SchemaVersion                        string         `json:"schema_version"`
	Event                                int            `json:"event"`
	ParentEvent                          int            `json:"parent_event"`
	Event146AdmissionDocumentSHA256      string         `json:"event146_admission_document_sha256"`
	Event146AdmissionSHA256              string         `json:"event146_admission_sha256"`
	SettlementEvidenceDocumentSHA256     string         `json:"settlement_evidence_document_sha256"`
	SettlementEvidenceSHA256             string         `json:"settlement_evidence_sha256"`
	IndependentReviewSHA256              string         `json:"independent_review_sha256"`
	SettlementUnix                       int64          `json:"settlement_unix"`
	SettlementAuthorityID                string         `json:"settlement_authority_id"`
	ReviewerID                           string         `json:"reviewer_id"`
	ExpectedReclaimBytes                 uint64         `json:"expected_reclaim_bytes"`
	ConfirmedReclaimBytes                uint64         `json:"confirmed_reclaim_bytes"`
	CapacityCreditBytes                  uint64         `json:"capacity_credit_bytes"`
	FreshSettlementEvidence              bool           `json:"fresh_settlement_evidence"`
	ExactAdmissionBinding                bool           `json:"exact_admission_binding"`
	CompleteSettlementCoverage           bool           `json:"complete_settlement_coverage"`
	IndependentSettlementReview          bool           `json:"independent_settlement_review"`
	DevelopmentCapacityCreditRecognized  bool           `json:"development_capacity_credit_recognized"`
	CapacityCreditUsableForInstallation  bool           `json:"capacity_credit_usable_for_installation"`
	RuntimeCapacityClaimed               bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityCreditAuthorized   bool           `json:"production_capacity_credit_authorized"`
	FilesystemObservationPerformedByGate bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate   bool           `json:"filesystem_mutation_authorized_by_gate"`
	DeletionAuthorizedByGate             bool           `json:"deletion_authorized_by_gate"`
	SeparateCapacityApplicationRequired  bool           `json:"separate_capacity_application_required"`
	DevelopmentEvidenceOnly              bool           `json:"development_evidence_only"`
	PlanningOnly                         bool           `json:"planning_only"`
	ProductionScopeIncluded              bool           `json:"production_scope_included"`
	Safety                               SafetyBoundary `json:"safety"`
	AdmissionSHA256                      string         `json:"admission_sha256"`
}

// AdmitCapacitySettlement admits only an externally produced, independently
// reviewed settlement that is bound to an exact Event146 post-delete evidence
// admission. The resulting capacity credit is development-planning evidence
// only and may not be used for installation or runtime-capacity claims without
// a separate capacity-application gate.
func AdmitCapacitySettlement(admissionRaw, settlementRaw []byte, settlementUnix int64) (CapacitySettlementAdmission, error) {
	admission, err := DecodeStrictJSONBytes[PostDeleteEvidenceAdmission](admissionRaw)
	if err != nil {
		return CapacitySettlementAdmission{}, fmt.Errorf("decode Event146 post-delete evidence admission: %w", err)
	}
	if admission.SchemaVersion != PostDeleteEvidenceAdmissionSchemaVersion || admission.Event != PostDeleteEvidenceAdmissionEventNumber || admission.ParentEvent != PostDeleteEvidenceAdmissionParentEventNumber {
		return CapacitySettlementAdmission{}, fmt.Errorf("unexpected Event146 post-delete evidence admission identity")
	}
	if !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != postDeleteEvidenceAdmissionIdentity(admission) {
		return CapacitySettlementAdmission{}, fmt.Errorf("Event146 post-delete evidence admission semantic identity is invalid")
	}
	if !admission.FreshEvidence || !admission.CompleteArtifactCoverage || !admission.ExactRequestBinding || !admission.IndependentObserverReviewer || !admission.AllArtifactsAbsent || !admission.ExternalReclaimMeasurementAdmitted || !admission.PostDeleteEvidenceAdmissible || !admission.SeparateCapacitySettlementRequired {
		return CapacitySettlementAdmission{}, fmt.Errorf("Event146 post-delete evidence admission is incomplete")
	}
	if admission.MeasuredReclaimBytes != admission.ConfirmedReclaimBytes || admission.ConfirmedReclaimBytes > admission.ExpectedReclaimBytes || admission.CapacityCreditBytes != 0 || admission.CapacityCreditAuthorizedByGate || admission.DeletionAuthorizedByGate || admission.FilesystemObservationPerformedByGate || admission.FilesystemMutationAuthorizedByGate || !admission.DevelopmentEvidenceOnly || !admission.PlanningOnly || admission.ProductionScopeIncluded || safetyBoundaryOpened(admission.Safety) {
		return CapacitySettlementAdmission{}, fmt.Errorf("Event146 post-delete evidence admission widened capacity or execution authority")
	}

	evidence, err := DecodeStrictJSONBytes[CapacitySettlementEvidence](settlementRaw)
	if err != nil {
		return CapacitySettlementAdmission{}, fmt.Errorf("decode Event147 capacity settlement evidence: %w", err)
	}
	if evidence.SchemaVersion != CapacitySettlementEvidenceSchemaVersion || evidence.Event != CapacitySettlementEventNumber || evidence.ParentEvent != CapacitySettlementParentEventNumber {
		return CapacitySettlementAdmission{}, fmt.Errorf("unexpected Event147 capacity settlement evidence identity")
	}
	if !validUpperSHA256(evidence.EvidenceSHA256) || evidence.EvidenceSHA256 != capacitySettlementEvidenceIdentity(evidence) {
		return CapacitySettlementAdmission{}, fmt.Errorf("Event147 capacity settlement evidence semantic identity is invalid")
	}
	admissionDocumentSHA256 := upperSHA256Bytes(admissionRaw)
	if evidence.Event146AdmissionDocumentSHA256 != admissionDocumentSHA256 || evidence.Event146AdmissionSHA256 != admission.AdmissionSHA256 || !evidence.ExactAdmissionBinding {
		return CapacitySettlementAdmission{}, fmt.Errorf("Event147 capacity settlement evidence is not bound to the exact Event146 admission")
	}
	if !validOpaqueID(evidence.SettlementAuthorityID) || !validOpaqueID(evidence.ReviewerID) || evidence.SettlementAuthorityID == evidence.ReviewerID || evidence.SettlementAuthorityID == admission.ObserverID || evidence.SettlementAuthorityID == admission.ReviewerID || evidence.ReviewerID == admission.ObserverID || evidence.ReviewerID == admission.ReviewerID {
		return CapacitySettlementAdmission{}, fmt.Errorf("Event147 settlement authority and reviewer identities are invalid or not independent")
	}
	if evidence.SettledAtUnix <= 0 || evidence.ExpiresAtUnix <= evidence.SettledAtUnix || evidence.SettledAtUnix > math.MaxInt64-MaxCapacitySettlementTTLSeconds || evidence.ExpiresAtUnix-evidence.SettledAtUnix > MaxCapacitySettlementTTLSeconds || settlementUnix < evidence.SettledAtUnix || settlementUnix > evidence.ExpiresAtUnix {
		return CapacitySettlementAdmission{}, fmt.Errorf("Event147 capacity settlement evidence freshness window is invalid")
	}
	if evidence.Synthetic || evidence.Revoked || !evidence.ReviewComplete || !evidence.CompleteSettlementCoverage || !evidence.DevelopmentCapacityCreditOnly || evidence.CapacityCreditUsableForInstallation || evidence.RuntimeCapacityClaimed || evidence.ProductionCapacityCreditAuthorized || evidence.FilesystemMutationAuthorized || evidence.DeletionAuthorized || evidence.ProductionScopeIncluded || safetyBoundaryOpened(evidence.Safety) {
		return CapacitySettlementAdmission{}, fmt.Errorf("Event147 capacity settlement evidence boundary is invalid")
	}
	if evidence.ConfirmedReclaimBytes != admission.ConfirmedReclaimBytes || evidence.RequestedCapacityCreditBytes != admission.ConfirmedReclaimBytes || evidence.RequestedCapacityCreditBytes > admission.ConfirmedReclaimBytes {
		return CapacitySettlementAdmission{}, fmt.Errorf("Event147 capacity settlement byte accounting is invalid")
	}
	if !validUpperSHA256(evidence.SettlementEvidenceSHA256) || !validUpperSHA256(evidence.IndependentReviewSHA256) || evidence.SettlementEvidenceSHA256 == evidence.IndependentReviewSHA256 {
		return CapacitySettlementAdmission{}, fmt.Errorf("Event147 capacity settlement evidence hashes are invalid or reused")
	}

	result := CapacitySettlementAdmission{
		SchemaVersion:                        CapacitySettlementAdmissionSchemaVersion,
		Event:                                CapacitySettlementEventNumber,
		ParentEvent:                          CapacitySettlementParentEventNumber,
		Event146AdmissionDocumentSHA256:      admissionDocumentSHA256,
		Event146AdmissionSHA256:              admission.AdmissionSHA256,
		SettlementEvidenceDocumentSHA256:     upperSHA256Bytes(settlementRaw),
		SettlementEvidenceSHA256:             evidence.SettlementEvidenceSHA256,
		IndependentReviewSHA256:              evidence.IndependentReviewSHA256,
		SettlementUnix:                       settlementUnix,
		SettlementAuthorityID:                evidence.SettlementAuthorityID,
		ReviewerID:                           evidence.ReviewerID,
		ExpectedReclaimBytes:                 admission.ExpectedReclaimBytes,
		ConfirmedReclaimBytes:                admission.ConfirmedReclaimBytes,
		CapacityCreditBytes:                  admission.ConfirmedReclaimBytes,
		FreshSettlementEvidence:              true,
		ExactAdmissionBinding:                true,
		CompleteSettlementCoverage:           true,
		IndependentSettlementReview:          true,
		DevelopmentCapacityCreditRecognized:  true,
		CapacityCreditUsableForInstallation:  false,
		RuntimeCapacityClaimed:               false,
		ProductionCapacityCreditAuthorized:   false,
		FilesystemObservationPerformedByGate: false,
		FilesystemMutationAuthorizedByGate:   false,
		DeletionAuthorizedByGate:             false,
		SeparateCapacityApplicationRequired:  true,
		DevelopmentEvidenceOnly:              true,
		PlanningOnly:                         true,
		ProductionScopeIncluded:              false,
		Safety: SafetyBoundary{
			DevelopmentOnly: true,
			PlanningOnly:    true,
		},
	}
	result.AdmissionSHA256 = capacitySettlementAdmissionIdentity(result)
	return result, nil
}

func capacitySettlementEvidenceIdentity(evidence CapacitySettlementEvidence) string {
	copyEvidence := evidence
	copyEvidence.EvidenceSHA256 = ""
	encoded, err := json.Marshal(copyEvidence)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func capacitySettlementAdmissionIdentity(admission CapacitySettlementAdmission) string {
	copyAdmission := admission
	copyAdmission.AdmissionSHA256 = ""
	encoded, err := json.Marshal(copyAdmission)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
