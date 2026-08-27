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
	CapacityApplicationEvidenceSchemaVersion        = "modops.event148-capacity-application-evidence.v1"
	CapacityApplicationAdmissionSchemaVersion       = "modops.event148-capacity-application-admission.v1"
	CapacityApplicationEventNumber                  = 148
	CapacityApplicationParentEventNumber            = 147
	MaxCapacityApplicationTTLSeconds          int64 = 300
)

type CapacityApplicationEvidence struct {
	SchemaVersion                     string         `json:"schema_version"`
	Event                             int            `json:"event"`
	ParentEvent                       int            `json:"parent_event"`
	Event147AdmissionDocumentSHA256   string         `json:"event147_admission_document_sha256"`
	Event147AdmissionSHA256           string         `json:"event147_admission_sha256"`
	PlanningSubjectSHA256             string         `json:"planning_subject_sha256"`
	ApplicationAuthorityID            string         `json:"application_authority_id"`
	ReviewerID                        string         `json:"reviewer_id"`
	AppliedAtUnix                     int64          `json:"applied_at_unix"`
	ExpiresAtUnix                     int64          `json:"expires_at_unix"`
	Synthetic                         bool           `json:"synthetic"`
	Revoked                           bool           `json:"revoked"`
	ReviewComplete                    bool           `json:"review_complete"`
	ExactSettlementBinding            bool           `json:"exact_settlement_binding"`
	FullCreditApplication             bool           `json:"full_credit_application"`
	RequestedCapacityApplicationBytes uint64         `json:"requested_capacity_application_bytes"`
	ApplicationEvidenceSHA256         string         `json:"application_evidence_sha256"`
	IndependentReviewSHA256           string         `json:"independent_review_sha256"`
	DevelopmentPlanningUseOnly        bool           `json:"development_planning_use_only"`
	InstallationUseAuthorized         bool           `json:"installation_use_authorized"`
	RuntimeCapacityClaimed            bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized      bool           `json:"production_capacity_authorized"`
	FilesystemMutationAuthorized      bool           `json:"filesystem_mutation_authorized"`
	DeletionAuthorized                bool           `json:"deletion_authorized"`
	ProductionScopeIncluded           bool           `json:"production_scope_included"`
	Safety                            SafetyBoundary `json:"safety"`
	EvidenceSHA256                    string         `json:"evidence_sha256"`
}

type CapacityApplicationAdmission struct {
	SchemaVersion                                     string         `json:"schema_version"`
	Event                                             int            `json:"event"`
	ParentEvent                                       int            `json:"parent_event"`
	Event147AdmissionDocumentSHA256                   string         `json:"event147_admission_document_sha256"`
	Event147AdmissionSHA256                           string         `json:"event147_admission_sha256"`
	ApplicationEvidenceDocumentSHA256                 string         `json:"application_evidence_document_sha256"`
	ApplicationEvidenceSHA256                         string         `json:"application_evidence_sha256"`
	IndependentReviewSHA256                           string         `json:"independent_review_sha256"`
	PlanningSubjectSHA256                             string         `json:"planning_subject_sha256"`
	ApplicationUnix                                   int64          `json:"application_unix"`
	ApplicationAuthorityID                            string         `json:"application_authority_id"`
	ReviewerID                                        string         `json:"reviewer_id"`
	ConfirmedReclaimBytes                             uint64         `json:"confirmed_reclaim_bytes"`
	SettledCapacityCreditBytes                        uint64         `json:"settled_capacity_credit_bytes"`
	DevelopmentPlanningCapacityAppliedBytes           uint64         `json:"development_planning_capacity_applied_bytes"`
	RemainingUnappliedCapacityCreditBytes             uint64         `json:"remaining_unapplied_capacity_credit_bytes"`
	FreshApplicationEvidence                          bool           `json:"fresh_application_evidence"`
	ExactSettlementBinding                            bool           `json:"exact_settlement_binding"`
	FullCreditApplication                             bool           `json:"full_credit_application"`
	IndependentApplicationReview                      bool           `json:"independent_application_review"`
	DevelopmentPlanningCapacityApplied                bool           `json:"development_planning_capacity_applied"`
	CapacityUsableForInstallation                     bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                            bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                      bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate              bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate                bool           `json:"filesystem_mutation_authorized_by_gate"`
	DeletionAuthorizedByGate                          bool           `json:"deletion_authorized_by_gate"`
	FurtherOperationalCapacityUseRequiresSeparateGate bool           `json:"further_operational_capacity_use_requires_separate_gate"`
	DevelopmentEvidenceOnly                           bool           `json:"development_evidence_only"`
	PlanningOnly                                      bool           `json:"planning_only"`
	ProductionScopeIncluded                           bool           `json:"production_scope_included"`
	Safety                                            SafetyBoundary `json:"safety"`
	AdmissionSHA256                                   string         `json:"admission_sha256"`
}

// AdmitCapacityApplication converts an exact Event147 settled capacity credit into
// a single development-planning allocation. It does not make the credited bytes
// usable for installation or runtime capacity and performs no filesystem action.
func AdmitCapacityApplication(settlementRaw, applicationRaw []byte, applicationUnix int64) (CapacityApplicationAdmission, error) {
	settlement, err := DecodeStrictJSONBytes[CapacitySettlementAdmission](settlementRaw)
	if err != nil {
		return CapacityApplicationAdmission{}, fmt.Errorf("decode Event147 capacity settlement admission: %w", err)
	}
	if settlement.SchemaVersion != CapacitySettlementAdmissionSchemaVersion || settlement.Event != CapacitySettlementEventNumber || settlement.ParentEvent != CapacitySettlementParentEventNumber {
		return CapacityApplicationAdmission{}, fmt.Errorf("unexpected Event147 capacity settlement admission identity")
	}
	if !validUpperSHA256(settlement.AdmissionSHA256) || settlement.AdmissionSHA256 != capacitySettlementAdmissionIdentity(settlement) {
		return CapacityApplicationAdmission{}, fmt.Errorf("Event147 capacity settlement admission semantic identity is invalid")
	}
	if !settlement.FreshSettlementEvidence || !settlement.ExactAdmissionBinding || !settlement.CompleteSettlementCoverage || !settlement.IndependentSettlementReview || !settlement.DevelopmentCapacityCreditRecognized || !settlement.SeparateCapacityApplicationRequired {
		return CapacityApplicationAdmission{}, fmt.Errorf("Event147 capacity settlement admission is incomplete")
	}
	if settlement.CapacityCreditBytes == 0 || settlement.CapacityCreditBytes != settlement.ConfirmedReclaimBytes || settlement.CapacityCreditUsableForInstallation || settlement.RuntimeCapacityClaimed || settlement.ProductionCapacityCreditAuthorized || settlement.FilesystemObservationPerformedByGate || settlement.FilesystemMutationAuthorizedByGate || settlement.DeletionAuthorizedByGate || !settlement.DevelopmentEvidenceOnly || !settlement.PlanningOnly || settlement.ProductionScopeIncluded || safetyBoundaryOpened(settlement.Safety) {
		return CapacityApplicationAdmission{}, fmt.Errorf("Event147 capacity settlement admission widened capacity or execution authority")
	}

	evidence, err := DecodeStrictJSONBytes[CapacityApplicationEvidence](applicationRaw)
	if err != nil {
		return CapacityApplicationAdmission{}, fmt.Errorf("decode Event148 capacity application evidence: %w", err)
	}
	if evidence.SchemaVersion != CapacityApplicationEvidenceSchemaVersion || evidence.Event != CapacityApplicationEventNumber || evidence.ParentEvent != CapacityApplicationParentEventNumber {
		return CapacityApplicationAdmission{}, fmt.Errorf("unexpected Event148 capacity application evidence identity")
	}
	if !validUpperSHA256(evidence.EvidenceSHA256) || evidence.EvidenceSHA256 != capacityApplicationEvidenceIdentity(evidence) {
		return CapacityApplicationAdmission{}, fmt.Errorf("Event148 capacity application evidence semantic identity is invalid")
	}
	settlementDocumentSHA256 := upperSHA256Bytes(settlementRaw)
	if evidence.Event147AdmissionDocumentSHA256 != settlementDocumentSHA256 || evidence.Event147AdmissionSHA256 != settlement.AdmissionSHA256 || !evidence.ExactSettlementBinding {
		return CapacityApplicationAdmission{}, fmt.Errorf("Event148 capacity application evidence is not bound to the exact Event147 settlement")
	}
	if !validUpperSHA256(evidence.PlanningSubjectSHA256) {
		return CapacityApplicationAdmission{}, fmt.Errorf("Event148 planning subject identity is invalid")
	}
	if !validOpaqueID(evidence.ApplicationAuthorityID) || !validOpaqueID(evidence.ReviewerID) || evidence.ApplicationAuthorityID == evidence.ReviewerID || evidence.ApplicationAuthorityID == settlement.SettlementAuthorityID || evidence.ApplicationAuthorityID == settlement.ReviewerID || evidence.ReviewerID == settlement.SettlementAuthorityID || evidence.ReviewerID == settlement.ReviewerID {
		return CapacityApplicationAdmission{}, fmt.Errorf("Event148 application authority and reviewer identities are invalid or not independent")
	}
	if evidence.AppliedAtUnix <= 0 || evidence.ExpiresAtUnix <= evidence.AppliedAtUnix || evidence.AppliedAtUnix > math.MaxInt64-MaxCapacityApplicationTTLSeconds || evidence.ExpiresAtUnix-evidence.AppliedAtUnix > MaxCapacityApplicationTTLSeconds || applicationUnix < evidence.AppliedAtUnix || applicationUnix > evidence.ExpiresAtUnix {
		return CapacityApplicationAdmission{}, fmt.Errorf("Event148 capacity application evidence freshness window is invalid")
	}
	if evidence.Synthetic || evidence.Revoked || !evidence.ReviewComplete || !evidence.FullCreditApplication || !evidence.DevelopmentPlanningUseOnly || evidence.InstallationUseAuthorized || evidence.RuntimeCapacityClaimed || evidence.ProductionCapacityAuthorized || evidence.FilesystemMutationAuthorized || evidence.DeletionAuthorized || evidence.ProductionScopeIncluded || safetyBoundaryOpened(evidence.Safety) {
		return CapacityApplicationAdmission{}, fmt.Errorf("Event148 capacity application evidence boundary is invalid")
	}
	if evidence.RequestedCapacityApplicationBytes != settlement.CapacityCreditBytes {
		return CapacityApplicationAdmission{}, fmt.Errorf("Event148 capacity application must consume the exact settled development credit")
	}
	if !validUpperSHA256(evidence.ApplicationEvidenceSHA256) || !validUpperSHA256(evidence.IndependentReviewSHA256) || evidence.ApplicationEvidenceSHA256 == evidence.IndependentReviewSHA256 || evidence.ApplicationEvidenceSHA256 == evidence.PlanningSubjectSHA256 || evidence.IndependentReviewSHA256 == evidence.PlanningSubjectSHA256 {
		return CapacityApplicationAdmission{}, fmt.Errorf("Event148 capacity application evidence hashes are invalid or reused")
	}

	result := CapacityApplicationAdmission{
		SchemaVersion:                                     CapacityApplicationAdmissionSchemaVersion,
		Event:                                             CapacityApplicationEventNumber,
		ParentEvent:                                       CapacityApplicationParentEventNumber,
		Event147AdmissionDocumentSHA256:                   settlementDocumentSHA256,
		Event147AdmissionSHA256:                           settlement.AdmissionSHA256,
		ApplicationEvidenceDocumentSHA256:                 upperSHA256Bytes(applicationRaw),
		ApplicationEvidenceSHA256:                         evidence.ApplicationEvidenceSHA256,
		IndependentReviewSHA256:                           evidence.IndependentReviewSHA256,
		PlanningSubjectSHA256:                             evidence.PlanningSubjectSHA256,
		ApplicationUnix:                                   applicationUnix,
		ApplicationAuthorityID:                            evidence.ApplicationAuthorityID,
		ReviewerID:                                        evidence.ReviewerID,
		ConfirmedReclaimBytes:                             settlement.ConfirmedReclaimBytes,
		SettledCapacityCreditBytes:                        settlement.CapacityCreditBytes,
		DevelopmentPlanningCapacityAppliedBytes:           settlement.CapacityCreditBytes,
		RemainingUnappliedCapacityCreditBytes:             0,
		FreshApplicationEvidence:                          true,
		ExactSettlementBinding:                            true,
		FullCreditApplication:                             true,
		IndependentApplicationReview:                      true,
		DevelopmentPlanningCapacityApplied:                true,
		CapacityUsableForInstallation:                     false,
		RuntimeCapacityClaimed:                            false,
		ProductionCapacityAuthorized:                      false,
		FilesystemObservationPerformedByGate:              false,
		FilesystemMutationAuthorizedByGate:                false,
		DeletionAuthorizedByGate:                          false,
		FurtherOperationalCapacityUseRequiresSeparateGate: true,
		DevelopmentEvidenceOnly:                           true,
		PlanningOnly:                                      true,
		ProductionScopeIncluded:                           false,
		Safety:                                            SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.AdmissionSHA256 = capacityApplicationAdmissionIdentity(result)
	return result, nil
}

func capacityApplicationEvidenceIdentity(evidence CapacityApplicationEvidence) string {
	copyEvidence := evidence
	copyEvidence.EvidenceSHA256 = ""
	encoded, err := json.Marshal(copyEvidence)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func capacityApplicationAdmissionIdentity(admission CapacityApplicationAdmission) string {
	copyAdmission := admission
	copyAdmission.AdmissionSHA256 = ""
	encoded, err := json.Marshal(copyAdmission)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
