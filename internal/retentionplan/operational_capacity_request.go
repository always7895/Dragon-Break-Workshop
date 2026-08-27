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
	OperationalCapacityUseRequestSchemaVersion           = "modops.event149-operational-capacity-use-request.v1"
	OperationalCapacityUseRequestEventNumber             = 149
	OperationalCapacityUseRequestParentEventNumber       = 148
	MaxOperationalCapacityUseRequestTTLSeconds     int64 = 300
)

type OperationalCapacityUseRequest struct {
	SchemaVersion                            string         `json:"schema_version"`
	Event                                    int            `json:"event"`
	ParentEvent                              int            `json:"parent_event"`
	Event148AdmissionDocumentSHA256          string         `json:"event148_admission_document_sha256"`
	Event148AdmissionSHA256                  string         `json:"event148_admission_sha256"`
	PlanningSubjectSHA256                    string         `json:"planning_subject_sha256"`
	RequestedOperationalCapacityBytes        uint64         `json:"requested_operational_capacity_bytes"`
	RequestUnix                              int64          `json:"request_unix"`
	ExpiresAtUnix                            int64          `json:"expires_at_unix"`
	ExactApplicationBinding                  bool           `json:"exact_application_binding"`
	FullAppliedCapacityRequested             bool           `json:"full_applied_capacity_requested"`
	ExternalOperationalAuthorizationRequired bool           `json:"external_operational_authorization_required"`
	IndependentOperationalReviewRequired     bool           `json:"independent_operational_review_required"`
	CapacityUsableForInstallation            bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                   bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized             bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate     bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate       bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate            bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                 bool           `json:"deletion_authorized_by_gate"`
	OperationalCapacityUseAuthorizedByGate   bool           `json:"operational_capacity_use_authorized_by_gate"`
	DevelopmentEvidenceOnly                  bool           `json:"development_evidence_only"`
	PlanningOnly                             bool           `json:"planning_only"`
	ProductionScopeIncluded                  bool           `json:"production_scope_included"`
	Safety                                   SafetyBoundary `json:"safety"`
	RequestSHA256                            string         `json:"request_sha256"`
}

// BuildOperationalCapacityUseRequest converts the exact validated Event148
// development-planning allocation into a bounded request for a future,
// separately authorized operational-capacity decision. The request itself
// grants no installation, runtime, production, filesystem, or deletion authority.
func BuildOperationalCapacityUseRequest(applicationRaw []byte, requestUnix, expiresAtUnix int64) (OperationalCapacityUseRequest, error) {
	application, err := DecodeStrictJSONBytes[CapacityApplicationAdmission](applicationRaw)
	if err != nil {
		return OperationalCapacityUseRequest{}, fmt.Errorf("decode Event148 capacity application admission: %w", err)
	}
	if application.SchemaVersion != CapacityApplicationAdmissionSchemaVersion || application.Event != CapacityApplicationEventNumber || application.ParentEvent != CapacityApplicationParentEventNumber {
		return OperationalCapacityUseRequest{}, fmt.Errorf("unexpected Event148 capacity application admission identity")
	}
	if !validUpperSHA256(application.AdmissionSHA256) || application.AdmissionSHA256 != capacityApplicationAdmissionIdentity(application) {
		return OperationalCapacityUseRequest{}, fmt.Errorf("Event148 capacity application admission semantic identity is invalid")
	}
	if !validUpperSHA256(application.PlanningSubjectSHA256) || !application.FreshApplicationEvidence || !application.ExactSettlementBinding || !application.FullCreditApplication || !application.IndependentApplicationReview || !application.DevelopmentPlanningCapacityApplied || !application.FurtherOperationalCapacityUseRequiresSeparateGate {
		return OperationalCapacityUseRequest{}, fmt.Errorf("Event148 capacity application admission is incomplete")
	}
	if application.DevelopmentPlanningCapacityAppliedBytes == 0 || application.DevelopmentPlanningCapacityAppliedBytes != application.SettledCapacityCreditBytes || application.SettledCapacityCreditBytes != application.ConfirmedReclaimBytes || application.RemainingUnappliedCapacityCreditBytes != 0 {
		return OperationalCapacityUseRequest{}, fmt.Errorf("Event148 capacity application accounting is invalid")
	}
	if application.CapacityUsableForInstallation || application.RuntimeCapacityClaimed || application.ProductionCapacityAuthorized || application.FilesystemObservationPerformedByGate || application.FilesystemMutationAuthorizedByGate || application.DeletionAuthorizedByGate || !application.DevelopmentEvidenceOnly || !application.PlanningOnly || application.ProductionScopeIncluded || safetyBoundaryOpened(application.Safety) {
		return OperationalCapacityUseRequest{}, fmt.Errorf("Event148 capacity application widened operational authority")
	}
	if requestUnix <= 0 || expiresAtUnix <= requestUnix || requestUnix > math.MaxInt64-MaxOperationalCapacityUseRequestTTLSeconds || expiresAtUnix-requestUnix > MaxOperationalCapacityUseRequestTTLSeconds {
		return OperationalCapacityUseRequest{}, fmt.Errorf("Event149 operational-capacity request freshness window is invalid")
	}

	result := OperationalCapacityUseRequest{
		SchemaVersion:                            OperationalCapacityUseRequestSchemaVersion,
		Event:                                    OperationalCapacityUseRequestEventNumber,
		ParentEvent:                              OperationalCapacityUseRequestParentEventNumber,
		Event148AdmissionDocumentSHA256:          upperSHA256Bytes(applicationRaw),
		Event148AdmissionSHA256:                  application.AdmissionSHA256,
		PlanningSubjectSHA256:                    application.PlanningSubjectSHA256,
		RequestedOperationalCapacityBytes:        application.DevelopmentPlanningCapacityAppliedBytes,
		RequestUnix:                              requestUnix,
		ExpiresAtUnix:                            expiresAtUnix,
		ExactApplicationBinding:                  true,
		FullAppliedCapacityRequested:             true,
		ExternalOperationalAuthorizationRequired: true,
		IndependentOperationalReviewRequired:     true,
		CapacityUsableForInstallation:            false,
		RuntimeCapacityClaimed:                   false,
		ProductionCapacityAuthorized:             false,
		FilesystemObservationPerformedByGate:     false,
		FilesystemMutationAuthorizedByGate:       false,
		RuntimeActionAuthorizedByGate:            false,
		DeletionAuthorizedByGate:                 false,
		OperationalCapacityUseAuthorizedByGate:   false,
		DevelopmentEvidenceOnly:                  true,
		PlanningOnly:                             true,
		ProductionScopeIncluded:                  false,
		Safety:                                   SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.RequestSHA256 = operationalCapacityUseRequestIdentity(result)
	return result, nil
}

func operationalCapacityUseRequestIdentity(request OperationalCapacityUseRequest) string {
	copyRequest := request
	copyRequest.RequestSHA256 = ""
	encoded, err := json.Marshal(copyRequest)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
