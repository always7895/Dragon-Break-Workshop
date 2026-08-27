package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"
)

const (
	OperationalCapacityExecutionAuthorizationRequestSchemaVersion = "modops.event160-operational-capacity-execution-authorization-request.v1"
	OperationalCapacityExecutionAuthorizationRequestEventNumber   = 160
	OperationalCapacityExecutionAuthorizationRequestParentEvent   = 159
	OperationalCapacityExecutionAuthorizationRequestMaxTTLSeconds = int64(5)
)

type OperationalCapacityExecutionAuthorizationRequest struct {
	SchemaVersion                                string         `json:"schema_version"`
	Event                                        int            `json:"event"`
	ParentEvent                                  int            `json:"parent_event"`
	Event159PlanDocumentSHA256                   string         `json:"event159_plan_document_sha256"`
	Event159PlanSHA256                           string         `json:"event159_plan_sha256"`
	Event158AuthorizationAdmissionDocumentSHA256 string         `json:"event158_authorization_admission_document_sha256"`
	PlanningSubjectSHA256                        string         `json:"planning_subject_sha256"`
	RequestedOperationalCapacityBytes            uint64         `json:"requested_operational_capacity_bytes"`
	RequestUnix                                  int64          `json:"request_unix"`
	ExpiresAtUnix                                int64          `json:"expires_at_unix"`
	ExactEvent159PlanReconstruction              bool           `json:"exact_event159_plan_reconstruction"`
	PlanFreshAtRequestTime                       bool           `json:"plan_fresh_at_request_time"`
	ExactBoundedCapacityBinding                  bool           `json:"exact_bounded_capacity_binding"`
	FreshExternalExecutionAuthorizationRequired  bool           `json:"fresh_external_execution_authorization_required"`
	IndependentExecutionAuthorizationReview      bool           `json:"independent_execution_authorization_review_required"`
	RequestRecordedAsDevelopmentEvidence         bool           `json:"request_recorded_as_development_evidence"`
	OperationalCapacityUseAuthorizedByGate       bool           `json:"operational_capacity_use_authorized_by_gate"`
	OperationalCapacityUsePerformedByGate        bool           `json:"operational_capacity_use_performed_by_gate"`
	CapacityUsableForInstallation                bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                       bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                 bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate         bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate           bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate                bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                     bool           `json:"deletion_authorized_by_gate"`
	SeparateExecutionAuthorizationAdmissionGate  bool           `json:"separate_execution_authorization_admission_gate_required"`
	SeparateOperationalExecutionGateRequired     bool           `json:"separate_operational_execution_gate_required"`
	DevelopmentEvidenceOnly                      bool           `json:"development_evidence_only"`
	PlanningOnly                                 bool           `json:"planning_only"`
	ProductionScopeIncluded                      bool           `json:"production_scope_included"`
	Safety                                       SafetyBoundary `json:"safety"`
	RequestSHA256                                string         `json:"request_sha256"`
}

// BuildOperationalCapacityExecutionAuthorizationRequest reconstructs the exact
// Event159 execution-neutral plan and emits only a short-lived request for fresh
// external execution authorization. It does not authorize or perform capacity
// use, installation, filesystem observation/mutation, runtime action, or deletion.
func BuildOperationalCapacityExecutionAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, authorizationEvidenceRaw, authorizationAdmissionRaw, planRaw []byte, requestUnix, expiresAtUnix int64) (OperationalCapacityExecutionAuthorizationRequest, error) {
	plan, err := DecodeStrictJSONBytes[OperationalCapacityUsePlan](planRaw)
	if err != nil {
		return OperationalCapacityExecutionAuthorizationRequest{}, fmt.Errorf("decode Event159 operational-capacity-use plan: %w", err)
	}
	if plan.SchemaVersion != OperationalCapacityUsePlanSchemaVersion || plan.Event != OperationalCapacityUsePlanEventNumber || plan.ParentEvent != OperationalCapacityUsePlanParentEvent {
		return OperationalCapacityExecutionAuthorizationRequest{}, fmt.Errorf("unexpected Event159 operational-capacity-use plan identity")
	}
	if !validUpperSHA256(plan.PlanSHA256) || plan.PlanSHA256 != operationalCapacityUsePlanIdentity(plan) {
		return OperationalCapacityExecutionAuthorizationRequest{}, fmt.Errorf("Event159 plan semantic identity is invalid")
	}
	if !plan.ExactEvent158AuthorizationAdmissionReconstruction || !plan.AuthorizationFreshAtPlanTime || !plan.ExactBoundedCapacityBinding || !plan.BoundedOperationalCapacityUsePlanRecorded || plan.OperationalCapacityUsePerformedByGate || plan.CapacityUsableForInstallation || plan.RuntimeCapacityClaimed || plan.ProductionCapacityAuthorized || plan.FilesystemObservationPerformedByGate || plan.FilesystemMutationAuthorizedByGate || plan.RuntimeActionAuthorizedByGate || plan.DeletionAuthorizedByGate || !plan.SeparateOperationalExecutionGateRequired || !plan.DevelopmentEvidenceOnly || !plan.PlanningOnly || plan.ProductionScopeIncluded || safetyBoundaryOpened(plan.Safety) {
		return OperationalCapacityExecutionAuthorizationRequest{}, fmt.Errorf("Event159 plan boundary is invalid")
	}
	if plan.AuthorizedOperationalCapacityBytes == 0 || plan.PlanUnix <= 0 || plan.AuthorizationExpiresAtUnix <= plan.PlanUnix {
		return OperationalCapacityExecutionAuthorizationRequest{}, fmt.Errorf("Event159 plan accounting or freshness window is invalid")
	}

	expected, err := BuildOperationalCapacityUsePlan(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, authorizationEvidenceRaw, authorizationAdmissionRaw, plan.PlanUnix)
	if err != nil {
		return OperationalCapacityExecutionAuthorizationRequest{}, fmt.Errorf("reconstruct exact Event159 plan: %w", err)
	}
	if expected.PlanSHA256 != plan.PlanSHA256 || expected.Event158AuthorizationAdmissionDocumentSHA256 != plan.Event158AuthorizationAdmissionDocumentSHA256 || expected.PlanningSubjectSHA256 != plan.PlanningSubjectSHA256 || expected.AuthorizedOperationalCapacityBytes != plan.AuthorizedOperationalCapacityBytes || expected.AuthorizationExpiresAtUnix != plan.AuthorizationExpiresAtUnix {
		return OperationalCapacityExecutionAuthorizationRequest{}, fmt.Errorf("Event159 plan does not reconstruct from exact upstream evidence")
	}
	if requestUnix < plan.PlanUnix || requestUnix > plan.AuthorizationExpiresAtUnix {
		return OperationalCapacityExecutionAuthorizationRequest{}, fmt.Errorf("Event160 request time is outside the Event159 authorization window")
	}
	if expiresAtUnix <= requestUnix || expiresAtUnix > plan.AuthorizationExpiresAtUnix || expiresAtUnix-requestUnix > OperationalCapacityExecutionAuthorizationRequestMaxTTLSeconds {
		return OperationalCapacityExecutionAuthorizationRequest{}, fmt.Errorf("Event160 request freshness window is invalid")
	}

	result := OperationalCapacityExecutionAuthorizationRequest{
		SchemaVersion:              OperationalCapacityExecutionAuthorizationRequestSchemaVersion,
		Event:                      OperationalCapacityExecutionAuthorizationRequestEventNumber,
		ParentEvent:                OperationalCapacityExecutionAuthorizationRequestParentEvent,
		Event159PlanDocumentSHA256: upperSHA256Bytes(planRaw),
		Event159PlanSHA256:         plan.PlanSHA256,
		Event158AuthorizationAdmissionDocumentSHA256: plan.Event158AuthorizationAdmissionDocumentSHA256,
		PlanningSubjectSHA256:                        plan.PlanningSubjectSHA256,
		RequestedOperationalCapacityBytes:            plan.AuthorizedOperationalCapacityBytes,
		RequestUnix:                                  requestUnix,
		ExpiresAtUnix:                                expiresAtUnix,
		ExactEvent159PlanReconstruction:              true,
		PlanFreshAtRequestTime:                       true,
		ExactBoundedCapacityBinding:                  true,
		FreshExternalExecutionAuthorizationRequired:  true,
		IndependentExecutionAuthorizationReview:      true,
		RequestRecordedAsDevelopmentEvidence:         true,
		OperationalCapacityUseAuthorizedByGate:       false,
		OperationalCapacityUsePerformedByGate:        false,
		CapacityUsableForInstallation:                false,
		RuntimeCapacityClaimed:                       false,
		ProductionCapacityAuthorized:                 false,
		FilesystemObservationPerformedByGate:         false,
		FilesystemMutationAuthorizedByGate:           false,
		RuntimeActionAuthorizedByGate:                false,
		DeletionAuthorizedByGate:                     false,
		SeparateExecutionAuthorizationAdmissionGate:  true,
		SeparateOperationalExecutionGateRequired:     true,
		DevelopmentEvidenceOnly:                      true,
		PlanningOnly:                                 true,
		ProductionScopeIncluded:                      false,
		Safety:                                       SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.RequestSHA256 = operationalCapacityExecutionAuthorizationRequestIdentity(result)
	return result, nil
}

func operationalCapacityExecutionAuthorizationRequestIdentity(value OperationalCapacityExecutionAuthorizationRequest) string {
	copyValue := value
	copyValue.RequestSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
