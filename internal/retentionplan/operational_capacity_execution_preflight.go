package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"
)

const (
	OperationalCapacityExecutionPreflightSchemaVersion = "modops.event162-operational-capacity-execution-preflight.v1"
	OperationalCapacityExecutionPreflightEventNumber   = 162
	OperationalCapacityExecutionPreflightParentEvent   = 161
)

type OperationalCapacityExecutionPreflight struct {
	SchemaVersion                                  string         `json:"schema_version"`
	Event                                          int            `json:"event"`
	ParentEvent                                    int            `json:"parent_event"`
	Event161AuthorizationAdmissionDocumentSHA256   string         `json:"event161_authorization_admission_document_sha256"`
	Event161AuthorizationAdmissionSHA256           string         `json:"event161_authorization_admission_sha256"`
	ExecutionAuthorizationEvidenceDocumentSHA256   string         `json:"execution_authorization_evidence_document_sha256"`
	Event160RequestDocumentSHA256                  string         `json:"event160_request_document_sha256"`
	Event160RequestSHA256                          string         `json:"event160_request_sha256"`
	Event159PlanDocumentSHA256                     string         `json:"event159_plan_document_sha256"`
	Event159PlanSHA256                             string         `json:"event159_plan_sha256"`
	PlanningSubjectSHA256                          string         `json:"planning_subject_sha256"`
	BoundedOperationalCapacityBytes                uint64         `json:"bounded_operational_capacity_bytes"`
	PreflightUnix                                  int64          `json:"preflight_unix"`
	AuthorizationExpiresAtUnix                     int64          `json:"authorization_expires_at_unix"`
	ExactEvent161AdmissionReconstruction           bool           `json:"exact_event161_admission_reconstruction"`
	AuthorizationWindowOpenAtPreflight             bool           `json:"authorization_window_open_at_preflight"`
	ExactBoundedCapacityBinding                    bool           `json:"exact_bounded_capacity_binding"`
	OperationalExecutionPreconditionsRecorded      bool           `json:"operational_execution_preconditions_recorded"`
	OperationalCapacityUseAuthorizedByGate         bool           `json:"operational_capacity_use_authorized_by_gate"`
	OperationalCapacityUsePerformedByGate          bool           `json:"operational_capacity_use_performed_by_gate"`
	SeparateOperationalExecutionCommitGateRequired bool           `json:"separate_operational_execution_commit_gate_required"`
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
	PreflightSHA256                                string         `json:"preflight_sha256"`
}

// BuildOperationalCapacityExecutionPreflight reconstructs the exact validated
// Event161 execution-authorization admission and records only a short-lived,
// execution-neutral preflight while that frozen authorization window remains
// open. It performs no operational-capacity use, filesystem access or mutation,
// installation, runtime action, deletion, or production operation. A separate
// operational execution commit gate remains mandatory.
func BuildOperationalCapacityExecutionPreflight(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw []byte, preflightUnix int64) (OperationalCapacityExecutionPreflight, error) {
	admission, err := DecodeStrictJSONBytes[OperationalCapacityExecutionAuthorizationAdmission](executionAdmissionRaw)
	if err != nil {
		return OperationalCapacityExecutionPreflight{}, fmt.Errorf("decode Event161 execution-authorization admission: %w", err)
	}
	if admission.SchemaVersion != OperationalCapacityExecutionAuthorizationAdmissionSchemaVersion || admission.Event != OperationalCapacityExecutionAuthorizationEventNumber || admission.ParentEvent != OperationalCapacityExecutionAuthorizationParentEventNumber {
		return OperationalCapacityExecutionPreflight{}, fmt.Errorf("unexpected Event161 execution-authorization admission identity")
	}
	if !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != operationalCapacityExecutionAuthorizationAdmissionIdentity(admission) {
		return OperationalCapacityExecutionPreflight{}, fmt.Errorf("Event161 execution-authorization admission semantic identity is invalid")
	}
	if !admission.FreshExternalExecutionAuthorizationEvidence || !admission.ExactEvent160RequestBinding || !admission.ExactEvent159PlanBinding || !admission.FullRequestedCapacityAuthorization || !admission.IndependentExecutionAuthorizationReview || !admission.ExternalExecutionAuthorizationEvidenceAdmissible || !admission.BoundedOperationalExecutionAuthorizationRecorded || admission.OperationalCapacityUseAuthorizedByGate || admission.OperationalCapacityUsePerformedByGate || !admission.SeparateOperationalExecutionGateRequired || admission.CapacityUsableForInstallation || admission.RuntimeCapacityClaimed || admission.ProductionCapacityAuthorized || admission.FilesystemObservationPerformedByGate || admission.FilesystemMutationAuthorizedByGate || admission.RuntimeActionAuthorizedByGate || admission.DeletionAuthorizedByGate || !admission.DevelopmentEvidenceOnly || !admission.PlanningOnly || admission.ProductionScopeIncluded || safetyBoundaryOpened(admission.Safety) {
		return OperationalCapacityExecutionPreflight{}, fmt.Errorf("Event161 execution-authorization admission boundary is invalid")
	}
	if admission.AuthorizedOperationalCapacityBytes == 0 || admission.AdmissionUnix <= 0 || !validUpperSHA256(admission.Event160RequestDocumentSHA256) || !validUpperSHA256(admission.Event160RequestSHA256) || !validUpperSHA256(admission.Event159PlanDocumentSHA256) || !validUpperSHA256(admission.Event159PlanSHA256) || !validUpperSHA256(admission.PlanningSubjectSHA256) || !validUpperSHA256(admission.ExecutionAuthorizationEvidenceDocumentSHA256) {
		return OperationalCapacityExecutionPreflight{}, fmt.Errorf("Event161 execution-authorization admission accounting or binding is invalid")
	}

	evidence, err := DecodeStrictJSONBytes[OperationalCapacityExecutionAuthorizationEvidence](executionEvidenceRaw)
	if err != nil {
		return OperationalCapacityExecutionPreflight{}, fmt.Errorf("decode Event161 execution-authorization evidence: %w", err)
	}
	if evidence.SchemaVersion != OperationalCapacityExecutionAuthorizationEvidenceSchemaVersion || evidence.Event != OperationalCapacityExecutionAuthorizationEventNumber || evidence.ParentEvent != OperationalCapacityExecutionAuthorizationParentEventNumber || !validUpperSHA256(evidence.EvidenceSHA256) || evidence.EvidenceSHA256 != operationalCapacityExecutionAuthorizationEvidenceIdentity(evidence) {
		return OperationalCapacityExecutionPreflight{}, fmt.Errorf("Event161 execution-authorization evidence identity is invalid")
	}
	if upperSHA256Bytes(executionEvidenceRaw) != admission.ExecutionAuthorizationEvidenceDocumentSHA256 || evidence.Event160RequestDocumentSHA256 != admission.Event160RequestDocumentSHA256 || evidence.Event160RequestSHA256 != admission.Event160RequestSHA256 || evidence.Event159PlanDocumentSHA256 != admission.Event159PlanDocumentSHA256 || evidence.Event159PlanSHA256 != admission.Event159PlanSHA256 || evidence.PlanningSubjectSHA256 != admission.PlanningSubjectSHA256 || evidence.AuthorizedOperationalCapacityBytes != admission.AuthorizedOperationalCapacityBytes {
		return OperationalCapacityExecutionPreflight{}, fmt.Errorf("Event161 execution-authorization evidence is not bound to the admission")
	}
	if evidence.Synthetic || evidence.Revoked || !evidence.ReviewComplete || !evidence.ExactEvent160RequestBinding || !evidence.FullRequestedCapacityAuthorization || !evidence.BoundedOperationalExecutionAuthorized || evidence.DirectOperationalCapacityUseAuthorized || !evidence.SeparateOperationalExecutionGateRequired || !evidence.DevelopmentEvidenceOnly || evidence.CapacityUsableForInstallation || evidence.RuntimeCapacityClaimed || evidence.ProductionCapacityAuthorized || evidence.FilesystemObservationAuthorized || evidence.FilesystemMutationAuthorized || evidence.RuntimeActionAuthorized || evidence.DeletionAuthorized || evidence.ProductionScopeIncluded || safetyBoundaryOpened(evidence.Safety) {
		return OperationalCapacityExecutionPreflight{}, fmt.Errorf("Event161 execution-authorization evidence boundary is invalid")
	}
	if evidence.ExpiresAtUnix <= admission.AdmissionUnix || preflightUnix < admission.AdmissionUnix || preflightUnix > evidence.ExpiresAtUnix {
		return OperationalCapacityExecutionPreflight{}, fmt.Errorf("Event162 preflight is outside the Event161 authorization window")
	}

	expected, err := AdmitOperationalCapacityExecutionAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, admission.AdmissionUnix)
	if err != nil {
		return OperationalCapacityExecutionPreflight{}, fmt.Errorf("reconstruct exact Event161 execution-authorization admission: %w", err)
	}
	if expected.AdmissionSHA256 != admission.AdmissionSHA256 || expected.Event160RequestDocumentSHA256 != admission.Event160RequestDocumentSHA256 || expected.Event160RequestSHA256 != admission.Event160RequestSHA256 || expected.Event159PlanDocumentSHA256 != admission.Event159PlanDocumentSHA256 || expected.Event159PlanSHA256 != admission.Event159PlanSHA256 || expected.PlanningSubjectSHA256 != admission.PlanningSubjectSHA256 || expected.ExecutionAuthorizationEvidenceDocumentSHA256 != admission.ExecutionAuthorizationEvidenceDocumentSHA256 || expected.AuthorizedOperationalCapacityBytes != admission.AuthorizedOperationalCapacityBytes {
		return OperationalCapacityExecutionPreflight{}, fmt.Errorf("Event161 execution-authorization admission does not reconstruct from exact upstream evidence")
	}

	result := OperationalCapacityExecutionPreflight{
		SchemaVersion:                                 OperationalCapacityExecutionPreflightSchemaVersion,
		Event:                                         OperationalCapacityExecutionPreflightEventNumber,
		ParentEvent:                                   OperationalCapacityExecutionPreflightParentEvent,
		Event161AuthorizationAdmissionDocumentSHA256:  upperSHA256Bytes(executionAdmissionRaw),
		Event161AuthorizationAdmissionSHA256:          admission.AdmissionSHA256,
		ExecutionAuthorizationEvidenceDocumentSHA256:  admission.ExecutionAuthorizationEvidenceDocumentSHA256,
		Event160RequestDocumentSHA256:                 admission.Event160RequestDocumentSHA256,
		Event160RequestSHA256:                         admission.Event160RequestSHA256,
		Event159PlanDocumentSHA256:                    admission.Event159PlanDocumentSHA256,
		Event159PlanSHA256:                            admission.Event159PlanSHA256,
		PlanningSubjectSHA256:                         admission.PlanningSubjectSHA256,
		BoundedOperationalCapacityBytes:               admission.AuthorizedOperationalCapacityBytes,
		PreflightUnix:                                 preflightUnix,
		AuthorizationExpiresAtUnix:                    evidence.ExpiresAtUnix,
		ExactEvent161AdmissionReconstruction:           true,
		AuthorizationWindowOpenAtPreflight:             true,
		ExactBoundedCapacityBinding:                    true,
		OperationalExecutionPreconditionsRecorded:      true,
		OperationalCapacityUseAuthorizedByGate:         false,
		OperationalCapacityUsePerformedByGate:          false,
		SeparateOperationalExecutionCommitGateRequired: true,
		CapacityUsableForInstallation:                  false,
		RuntimeCapacityClaimed:                         false,
		ProductionCapacityAuthorized:                   false,
		FilesystemObservationPerformedByGate:           false,
		FilesystemMutationAuthorizedByGate:             false,
		RuntimeActionAuthorizedByGate:                   false,
		DeletionAuthorizedByGate:                       false,
		DevelopmentEvidenceOnly:                        true,
		PlanningOnly:                                   true,
		ProductionScopeIncluded:                        false,
		Safety:                                         SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.PreflightSHA256 = operationalCapacityExecutionPreflightIdentity(result)
	return result, nil
}

func operationalCapacityExecutionPreflightIdentity(value OperationalCapacityExecutionPreflight) string {
	copyValue := value
	copyValue.PreflightSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
