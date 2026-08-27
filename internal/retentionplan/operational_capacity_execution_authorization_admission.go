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
	OperationalCapacityExecutionAuthorizationEvidenceSchemaVersion  = "modops.event161-operational-capacity-execution-authorization-evidence.v1"
	OperationalCapacityExecutionAuthorizationAdmissionSchemaVersion = "modops.event161-operational-capacity-execution-authorization-admission.v1"
	OperationalCapacityExecutionAuthorizationEventNumber            = 161
	OperationalCapacityExecutionAuthorizationParentEventNumber      = 160
	OperationalCapacityExecutionAuthorizationEvidenceMaxTTLSeconds  = int64(5)
	OperationalCapacityExecutionAuthorizationBoundedScope           = "OPERATIONAL_CAPACITY_EXECUTION_WITHIN_SEPARATE_GATE_ONLY"
)

type OperationalCapacityExecutionAuthorizationEvidence struct {
	SchemaVersion                           string         `json:"schema_version"`
	Event                                   int            `json:"event"`
	ParentEvent                             int            `json:"parent_event"`
	Event160RequestDocumentSHA256           string         `json:"event160_request_document_sha256"`
	Event160RequestSHA256                   string         `json:"event160_request_sha256"`
	Event159PlanDocumentSHA256              string         `json:"event159_plan_document_sha256"`
	Event159PlanSHA256                      string         `json:"event159_plan_sha256"`
	PlanningSubjectSHA256                   string         `json:"planning_subject_sha256"`
	AuthorizedOperationalCapacityBytes      uint64         `json:"authorized_operational_capacity_bytes"`
	AuthorizationAuthorityID                string         `json:"authorization_authority_id"`
	ReviewerID                              string         `json:"reviewer_id"`
	AuthorizedAtUnix                        int64          `json:"authorized_at_unix"`
	ExpiresAtUnix                           int64          `json:"expires_at_unix"`
	AuthorizationScope                      string         `json:"authorization_scope"`
	Synthetic                               bool           `json:"synthetic"`
	Revoked                                 bool           `json:"revoked"`
	ReviewComplete                          bool           `json:"review_complete"`
	ExactEvent160RequestBinding             bool           `json:"exact_event160_request_binding"`
	FullRequestedCapacityAuthorization      bool           `json:"full_requested_capacity_authorization"`
	BoundedOperationalExecutionAuthorized   bool           `json:"bounded_operational_execution_authorized"`
	DirectOperationalCapacityUseAuthorized  bool           `json:"direct_operational_capacity_use_authorized"`
	AuthorizationDecisionSHA256             string         `json:"authorization_decision_sha256"`
	IndependentReviewSHA256                 string         `json:"independent_review_sha256"`
	SeparateOperationalExecutionGateRequired bool          `json:"separate_operational_execution_gate_required"`
	DevelopmentEvidenceOnly                 bool           `json:"development_evidence_only"`
	CapacityUsableForInstallation           bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                  bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized            bool           `json:"production_capacity_authorized"`
	FilesystemObservationAuthorized         bool           `json:"filesystem_observation_authorized"`
	FilesystemMutationAuthorized            bool           `json:"filesystem_mutation_authorized"`
	RuntimeActionAuthorized                 bool           `json:"runtime_action_authorized"`
	DeletionAuthorized                      bool           `json:"deletion_authorized"`
	ProductionScopeIncluded                 bool           `json:"production_scope_included"`
	Safety                                  SafetyBoundary `json:"safety"`
	EvidenceSHA256                          string         `json:"evidence_sha256"`
}

type OperationalCapacityExecutionAuthorizationAdmission struct {
	SchemaVersion                                  string         `json:"schema_version"`
	Event                                          int            `json:"event"`
	ParentEvent                                    int            `json:"parent_event"`
	Event160RequestDocumentSHA256                  string         `json:"event160_request_document_sha256"`
	Event160RequestSHA256                          string         `json:"event160_request_sha256"`
	Event159PlanDocumentSHA256                     string         `json:"event159_plan_document_sha256"`
	Event159PlanSHA256                             string         `json:"event159_plan_sha256"`
	PlanningSubjectSHA256                          string         `json:"planning_subject_sha256"`
	ExecutionAuthorizationEvidenceDocumentSHA256  string         `json:"execution_authorization_evidence_document_sha256"`
	AuthorizationDecisionSHA256                    string         `json:"authorization_decision_sha256"`
	IndependentReviewSHA256                        string         `json:"independent_review_sha256"`
	AuthorizationAuthorityID                       string         `json:"authorization_authority_id"`
	ReviewerID                                     string         `json:"reviewer_id"`
	AuthorizedOperationalCapacityBytes             uint64         `json:"authorized_operational_capacity_bytes"`
	AdmissionUnix                                  int64          `json:"admission_unix"`
	FreshExternalExecutionAuthorizationEvidence    bool           `json:"fresh_external_execution_authorization_evidence"`
	ExactEvent160RequestBinding                    bool           `json:"exact_event160_request_binding"`
	ExactEvent159PlanBinding                       bool           `json:"exact_event159_plan_binding"`
	FullRequestedCapacityAuthorization             bool           `json:"full_requested_capacity_authorization"`
	IndependentExecutionAuthorizationReview        bool           `json:"independent_execution_authorization_review"`
	ExternalExecutionAuthorizationEvidenceAdmissible bool         `json:"external_execution_authorization_evidence_admissible"`
	BoundedOperationalExecutionAuthorizationRecorded bool         `json:"bounded_operational_execution_authorization_recorded"`
	OperationalCapacityUseAuthorizedByGate         bool           `json:"operational_capacity_use_authorized_by_gate"`
	OperationalCapacityUsePerformedByGate          bool           `json:"operational_capacity_use_performed_by_gate"`
	SeparateOperationalExecutionGateRequired       bool           `json:"separate_operational_execution_gate_required"`
	CapacityUsableForInstallation                  bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                         bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                   bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate           bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate             bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate                  bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                       bool           `json:"deletion_authorized_by_gate"`
	DevelopmentEvidenceOnly                        bool           `json:"development_evidence_only"`
	PlanningOnly                                   bool           `json:"planning_only"`
	ProductionScopeIncluded                        bool           `json:"production_scope_included"`
	Safety                                         SafetyBoundary `json:"safety"`
	AdmissionSHA256                                string         `json:"admission_sha256"`
}

// AdmitOperationalCapacityExecutionAuthorization validates fresh, independently
// reviewed external execution-authorization evidence bound to the exact Event160
// request. A successful admission is development evidence only; it neither
// authorizes nor performs operational-capacity use. A separate operational
// execution gate remains mandatory.
func AdmitOperationalCapacityExecutionAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw []byte, admissionUnix int64) (OperationalCapacityExecutionAuthorizationAdmission, error) {
	request, err := DecodeStrictJSONBytes[OperationalCapacityExecutionAuthorizationRequest](executionRequestRaw)
	if err != nil {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("decode Event160 execution-authorization request: %w", err)
	}
	if request.SchemaVersion != OperationalCapacityExecutionAuthorizationRequestSchemaVersion || request.Event != OperationalCapacityExecutionAuthorizationRequestEventNumber || request.ParentEvent != OperationalCapacityExecutionAuthorizationRequestParentEvent {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("unexpected Event160 execution-authorization request identity")
	}
	if !validUpperSHA256(request.RequestSHA256) || request.RequestSHA256 != operationalCapacityExecutionAuthorizationRequestIdentity(request) {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("Event160 execution-authorization request semantic identity is invalid")
	}
	if !validUpperSHA256(request.Event159PlanDocumentSHA256) || !validUpperSHA256(request.Event159PlanSHA256) || !validUpperSHA256(request.Event158AuthorizationAdmissionDocumentSHA256) || !validUpperSHA256(request.PlanningSubjectSHA256) || request.RequestedOperationalCapacityBytes == 0 || !request.ExactEvent159PlanReconstruction || !request.PlanFreshAtRequestTime || !request.ExactBoundedCapacityBinding || !request.FreshExternalExecutionAuthorizationRequired || !request.IndependentExecutionAuthorizationReview || !request.RequestRecordedAsDevelopmentEvidence || request.OperationalCapacityUseAuthorizedByGate || request.OperationalCapacityUsePerformedByGate || request.CapacityUsableForInstallation || request.RuntimeCapacityClaimed || request.ProductionCapacityAuthorized || request.FilesystemObservationPerformedByGate || request.FilesystemMutationAuthorizedByGate || request.RuntimeActionAuthorizedByGate || request.DeletionAuthorizedByGate || !request.SeparateExecutionAuthorizationAdmissionGate || !request.SeparateOperationalExecutionGateRequired || !request.DevelopmentEvidenceOnly || !request.PlanningOnly || request.ProductionScopeIncluded || safetyBoundaryOpened(request.Safety) {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("Event160 execution-authorization request boundary is invalid")
	}
	if request.RequestUnix <= 0 || request.ExpiresAtUnix <= request.RequestUnix || request.RequestUnix > math.MaxInt64-OperationalCapacityExecutionAuthorizationRequestMaxTTLSeconds || request.ExpiresAtUnix-request.RequestUnix > OperationalCapacityExecutionAuthorizationRequestMaxTTLSeconds {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("Event160 execution-authorization request window is invalid")
	}

	expectedRequest, err := BuildOperationalCapacityExecutionAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, request.RequestUnix, request.ExpiresAtUnix)
	if err != nil {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("reconstruct Event160 execution-authorization request from exact upstream evidence: %w", err)
	}
	if expectedRequest.RequestSHA256 != request.RequestSHA256 || expectedRequest.Event159PlanDocumentSHA256 != request.Event159PlanDocumentSHA256 || expectedRequest.Event159PlanSHA256 != request.Event159PlanSHA256 || expectedRequest.Event158AuthorizationAdmissionDocumentSHA256 != request.Event158AuthorizationAdmissionDocumentSHA256 || expectedRequest.PlanningSubjectSHA256 != request.PlanningSubjectSHA256 || expectedRequest.RequestedOperationalCapacityBytes != request.RequestedOperationalCapacityBytes {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("Event160 execution-authorization request does not reconstruct from exact upstream evidence")
	}

	evidence, err := DecodeStrictJSONBytes[OperationalCapacityExecutionAuthorizationEvidence](executionEvidenceRaw)
	if err != nil {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("decode Event161 execution-authorization evidence: %w", err)
	}
	if evidence.SchemaVersion != OperationalCapacityExecutionAuthorizationEvidenceSchemaVersion || evidence.Event != OperationalCapacityExecutionAuthorizationEventNumber || evidence.ParentEvent != OperationalCapacityExecutionAuthorizationParentEventNumber {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("unexpected Event161 execution-authorization evidence identity")
	}
	if !validUpperSHA256(evidence.EvidenceSHA256) || evidence.EvidenceSHA256 != operationalCapacityExecutionAuthorizationEvidenceIdentity(evidence) {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("Event161 execution-authorization evidence semantic identity is invalid")
	}
	requestDocumentSHA256 := upperSHA256Bytes(executionRequestRaw)
	if evidence.Event160RequestDocumentSHA256 != requestDocumentSHA256 || evidence.Event160RequestSHA256 != request.RequestSHA256 || evidence.Event159PlanDocumentSHA256 != request.Event159PlanDocumentSHA256 || evidence.Event159PlanSHA256 != request.Event159PlanSHA256 || evidence.PlanningSubjectSHA256 != request.PlanningSubjectSHA256 || evidence.AuthorizedOperationalCapacityBytes != request.RequestedOperationalCapacityBytes || evidence.AuthorizationScope != OperationalCapacityExecutionAuthorizationBoundedScope || !evidence.ExactEvent160RequestBinding {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("Event161 execution-authorization evidence is not bound to the exact Event160 request")
	}
	if !validOpaqueID(evidence.AuthorizationAuthorityID) || !validOpaqueID(evidence.ReviewerID) || evidence.AuthorizationAuthorityID == evidence.ReviewerID {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("Event161 authorization authority and reviewer identities are invalid or not independent")
	}
	if !evidence.FullRequestedCapacityAuthorization || !evidence.BoundedOperationalExecutionAuthorized || evidence.DirectOperationalCapacityUseAuthorized || !evidence.SeparateOperationalExecutionGateRequired {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("Event161 execution authorization does not preserve the separate operational execution gate")
	}
	if evidence.AuthorizedAtUnix < request.RequestUnix || evidence.AuthorizedAtUnix > request.ExpiresAtUnix || evidence.AuthorizedAtUnix <= 0 || evidence.ExpiresAtUnix <= evidence.AuthorizedAtUnix || evidence.AuthorizedAtUnix > math.MaxInt64-OperationalCapacityExecutionAuthorizationEvidenceMaxTTLSeconds || evidence.ExpiresAtUnix-evidence.AuthorizedAtUnix > OperationalCapacityExecutionAuthorizationEvidenceMaxTTLSeconds || evidence.ExpiresAtUnix > request.ExpiresAtUnix || admissionUnix < evidence.AuthorizedAtUnix || admissionUnix > evidence.ExpiresAtUnix {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("Event161 execution-authorization evidence freshness window is invalid")
	}
	if evidence.Synthetic || evidence.Revoked || !evidence.ReviewComplete || !evidence.DevelopmentEvidenceOnly || evidence.CapacityUsableForInstallation || evidence.RuntimeCapacityClaimed || evidence.ProductionCapacityAuthorized || evidence.FilesystemObservationAuthorized || evidence.FilesystemMutationAuthorized || evidence.RuntimeActionAuthorized || evidence.DeletionAuthorized || evidence.ProductionScopeIncluded || safetyBoundaryOpened(evidence.Safety) {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("Event161 execution-authorization evidence boundary is invalid")
	}

	protectedEvidence := map[string]struct{}{
		requestDocumentSHA256:                             {},
		request.RequestSHA256:                             {},
		request.Event159PlanDocumentSHA256:                {},
		request.Event159PlanSHA256:                        {},
		request.Event158AuthorizationAdmissionDocumentSHA256: {},
		request.PlanningSubjectSHA256:                     {},
	}
	for _, evidenceSHA := range []string{evidence.AuthorizationDecisionSHA256, evidence.IndependentReviewSHA256} {
		if !validUpperSHA256(evidenceSHA) {
			return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("Event161 execution authorization contains an invalid evidence identity")
		}
		if _, reused := protectedEvidence[evidenceSHA]; reused {
			return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("Event161 execution authorization reuses protected upstream evidence")
		}
	}
	if evidence.AuthorizationDecisionSHA256 == evidence.IndependentReviewSHA256 {
		return OperationalCapacityExecutionAuthorizationAdmission{}, fmt.Errorf("Event161 authorization decision and independent review evidence are not distinct")
	}

	result := OperationalCapacityExecutionAuthorizationAdmission{
		SchemaVersion:                                     OperationalCapacityExecutionAuthorizationAdmissionSchemaVersion,
		Event:                                             OperationalCapacityExecutionAuthorizationEventNumber,
		ParentEvent:                                       OperationalCapacityExecutionAuthorizationParentEventNumber,
		Event160RequestDocumentSHA256:                     requestDocumentSHA256,
		Event160RequestSHA256:                             request.RequestSHA256,
		Event159PlanDocumentSHA256:                        request.Event159PlanDocumentSHA256,
		Event159PlanSHA256:                                request.Event159PlanSHA256,
		PlanningSubjectSHA256:                             request.PlanningSubjectSHA256,
		ExecutionAuthorizationEvidenceDocumentSHA256:     upperSHA256Bytes(executionEvidenceRaw),
		AuthorizationDecisionSHA256:                       evidence.AuthorizationDecisionSHA256,
		IndependentReviewSHA256:                           evidence.IndependentReviewSHA256,
		AuthorizationAuthorityID:                          evidence.AuthorizationAuthorityID,
		ReviewerID:                                        evidence.ReviewerID,
		AuthorizedOperationalCapacityBytes:                evidence.AuthorizedOperationalCapacityBytes,
		AdmissionUnix:                                     admissionUnix,
		FreshExternalExecutionAuthorizationEvidence:       true,
		ExactEvent160RequestBinding:                       true,
		ExactEvent159PlanBinding:                          true,
		FullRequestedCapacityAuthorization:                true,
		IndependentExecutionAuthorizationReview:           true,
		ExternalExecutionAuthorizationEvidenceAdmissible:  true,
		BoundedOperationalExecutionAuthorizationRecorded:  true,
		OperationalCapacityUseAuthorizedByGate:             false,
		OperationalCapacityUsePerformedByGate:              false,
		SeparateOperationalExecutionGateRequired:           true,
		CapacityUsableForInstallation:                      false,
		RuntimeCapacityClaimed:                              false,
		ProductionCapacityAuthorized:                        false,
		FilesystemObservationPerformedByGate:                false,
		FilesystemMutationAuthorizedByGate:                  false,
		RuntimeActionAuthorizedByGate:                       false,
		DeletionAuthorizedByGate:                            false,
		DevelopmentEvidenceOnly:                             true,
		PlanningOnly:                                        true,
		ProductionScopeIncluded:                             false,
		Safety:                                              SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.AdmissionSHA256 = operationalCapacityExecutionAuthorizationAdmissionIdentity(result)
	return result, nil
}

func operationalCapacityExecutionAuthorizationEvidenceIdentity(value OperationalCapacityExecutionAuthorizationEvidence) string {
	copyValue := value
	copyValue.EvidenceSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func operationalCapacityExecutionAuthorizationAdmissionIdentity(value OperationalCapacityExecutionAuthorizationAdmission) string {
	copyValue := value
	copyValue.AdmissionSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
