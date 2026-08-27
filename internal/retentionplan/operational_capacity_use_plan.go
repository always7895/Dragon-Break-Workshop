package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"
)

const (
	OperationalCapacityUsePlanSchemaVersion = "modops.event159-operational-capacity-use-plan.v1"
	OperationalCapacityUsePlanEventNumber   = 159
	OperationalCapacityUsePlanParentEvent   = 158
)

type OperationalCapacityUsePlan struct {
	SchemaVersion                                      string         `json:"schema_version"`
	Event                                              int            `json:"event"`
	ParentEvent                                        int            `json:"parent_event"`
	Event158AuthorizationAdmissionDocumentSHA256       string         `json:"event158_authorization_admission_document_sha256"`
	Event158AuthorizationAdmissionSHA256               string         `json:"event158_authorization_admission_sha256"`
	Event158AuthorizationEvidenceDocumentSHA256        string         `json:"event158_authorization_evidence_document_sha256"`
	Event157RequestDocumentSHA256                      string         `json:"event157_request_document_sha256"`
	Event157RequestSHA256                              string         `json:"event157_request_sha256"`
	PlanningSubjectSHA256                              string         `json:"planning_subject_sha256"`
	AuthorizedOperationalCapacityBytes                 uint64         `json:"authorized_operational_capacity_bytes"`
	PlanUnix                                           int64          `json:"plan_unix"`
	AuthorizationExpiresAtUnix                         int64          `json:"authorization_expires_at_unix"`
	ExactEvent158AuthorizationAdmissionReconstruction  bool           `json:"exact_event158_authorization_admission_reconstruction"`
	AuthorizationFreshAtPlanTime                       bool           `json:"authorization_fresh_at_plan_time"`
	ExactBoundedCapacityBinding                        bool           `json:"exact_bounded_capacity_binding"`
	BoundedOperationalCapacityUsePlanRecorded          bool           `json:"bounded_operational_capacity_use_plan_recorded"`
	OperationalCapacityUsePerformedByGate              bool           `json:"operational_capacity_use_performed_by_gate"`
	CapacityUsableForInstallation                      bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                             bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                       bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate               bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate                 bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate                      bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                           bool           `json:"deletion_authorized_by_gate"`
	SeparateOperationalExecutionGateRequired           bool           `json:"separate_operational_execution_gate_required"`
	DevelopmentEvidenceOnly                            bool           `json:"development_evidence_only"`
	PlanningOnly                                       bool           `json:"planning_only"`
	ProductionScopeIncluded                            bool           `json:"production_scope_included"`
	Safety                                             SafetyBoundary `json:"safety"`
	PlanSHA256                                         string         `json:"plan_sha256"`
}

// BuildOperationalCapacityUsePlan reconstructs the exact Event158 admission and
// records only a bounded, execution-neutral development plan while the external
// authorization is still fresh. It performs no operational-capacity use,
// installation, filesystem observation/mutation, runtime action, or deletion.
func BuildOperationalCapacityUsePlan(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, authorizationEvidenceRaw, authorizationAdmissionRaw []byte, planUnix int64) (OperationalCapacityUsePlan, error) {
	admission, err := DecodeStrictJSONBytes[OperationalCapacityUseAuthorizationAdmission](authorizationAdmissionRaw)
	if err != nil {
		return OperationalCapacityUsePlan{}, fmt.Errorf("decode Event158 authorization admission: %w", err)
	}
	if admission.SchemaVersion != OperationalCapacityUseAuthorizationAdmissionSchemaVersion || admission.Event != OperationalCapacityUseAuthorizationEventNumber || admission.ParentEvent != OperationalCapacityUseAuthorizationParentEventNumber {
		return OperationalCapacityUsePlan{}, fmt.Errorf("unexpected Event158 authorization admission identity")
	}
	if !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != operationalCapacityUseAuthorizationAdmissionIdentity(admission) {
		return OperationalCapacityUsePlan{}, fmt.Errorf("Event158 authorization admission semantic identity is invalid")
	}
	if !admission.FreshExternalOperationalUseAuthorizationEvidence || !admission.ExactEvent157RequestBinding || !admission.ExactEvent156PolicyDecisionReconstruction || !admission.FullRequestedCapacityAuthorization || !admission.IndependentOperationalAuthorizationReview || !admission.ExternalOperationalUseAuthorizationEvidenceAdmissible || !admission.BoundedOperationalCapacityUseAuthorizationRecorded || admission.DirectOperationalCapacityUseAuthorizedByGate || !admission.SeparateOperationalCapacityUseGateRequired || admission.CapacityUsableForInstallation || admission.RuntimeCapacityClaimed || admission.ProductionCapacityAuthorized || admission.FilesystemObservationPerformedByGate || admission.FilesystemMutationAuthorizedByGate || admission.RuntimeActionAuthorizedByGate || admission.DeletionAuthorizedByGate || !admission.DevelopmentEvidenceOnly || !admission.PlanningOnly || admission.ProductionScopeIncluded || safetyBoundaryOpened(admission.Safety) {
		return OperationalCapacityUsePlan{}, fmt.Errorf("Event158 authorization admission boundary is invalid")
	}
	if admission.AuthorizedOperationalCapacityBytes == 0 || admission.AdmissionUnix <= 0 {
		return OperationalCapacityUsePlan{}, fmt.Errorf("Event158 authorization admission accounting is invalid")
	}

	evidence, err := DecodeStrictJSONBytes[OperationalCapacityUseAuthorizationEvidence](authorizationEvidenceRaw)
	if err != nil {
		return OperationalCapacityUsePlan{}, fmt.Errorf("decode Event158 authorization evidence: %w", err)
	}
	if evidence.SchemaVersion != OperationalCapacityUseAuthorizationEvidenceSchemaVersion || evidence.Event != OperationalCapacityUseAuthorizationEventNumber || evidence.ParentEvent != OperationalCapacityUseAuthorizationParentEventNumber || !validUpperSHA256(evidence.EvidenceSHA256) || evidence.EvidenceSHA256 != operationalCapacityUseAuthorizationEvidenceIdentity(evidence) {
		return OperationalCapacityUsePlan{}, fmt.Errorf("Event158 authorization evidence identity is invalid")
	}
	if upperSHA256Bytes(authorizationEvidenceRaw) != admission.AuthorizationEvidenceDocumentSHA256 || evidence.Event157RequestDocumentSHA256 != admission.Event157RequestDocumentSHA256 || evidence.Event157RequestSHA256 != admission.Event157RequestSHA256 || evidence.PlanningSubjectSHA256 != admission.PlanningSubjectSHA256 || evidence.AuthorizedOperationalCapacityBytes != admission.AuthorizedOperationalCapacityBytes {
		return OperationalCapacityUsePlan{}, fmt.Errorf("Event158 authorization evidence is not bound to the admission")
	}

	expected, err := AdmitOperationalCapacityUseAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, authorizationEvidenceRaw, admission.AdmissionUnix)
	if err != nil {
		return OperationalCapacityUsePlan{}, fmt.Errorf("reconstruct exact Event158 authorization admission: %w", err)
	}
	if expected.AdmissionSHA256 != admission.AdmissionSHA256 || expected.Event157RequestDocumentSHA256 != admission.Event157RequestDocumentSHA256 || expected.Event157RequestSHA256 != admission.Event157RequestSHA256 || expected.AuthorizationEvidenceDocumentSHA256 != admission.AuthorizationEvidenceDocumentSHA256 || expected.PlanningSubjectSHA256 != admission.PlanningSubjectSHA256 || expected.AuthorizedOperationalCapacityBytes != admission.AuthorizedOperationalCapacityBytes {
		return OperationalCapacityUsePlan{}, fmt.Errorf("Event158 authorization admission does not reconstruct from exact upstream evidence")
	}
	if planUnix < admission.AdmissionUnix || planUnix > evidence.ExpiresAtUnix || evidence.ExpiresAtUnix <= admission.AdmissionUnix {
		return OperationalCapacityUsePlan{}, fmt.Errorf("Event159 plan is outside the fresh authorization window")
	}

	result := OperationalCapacityUsePlan{
		SchemaVersion:                                     OperationalCapacityUsePlanSchemaVersion,
		Event:                                             OperationalCapacityUsePlanEventNumber,
		ParentEvent:                                       OperationalCapacityUsePlanParentEvent,
		Event158AuthorizationAdmissionDocumentSHA256:      upperSHA256Bytes(authorizationAdmissionRaw),
		Event158AuthorizationAdmissionSHA256:              admission.AdmissionSHA256,
		Event158AuthorizationEvidenceDocumentSHA256:       admission.AuthorizationEvidenceDocumentSHA256,
		Event157RequestDocumentSHA256:                     admission.Event157RequestDocumentSHA256,
		Event157RequestSHA256:                             admission.Event157RequestSHA256,
		PlanningSubjectSHA256:                             admission.PlanningSubjectSHA256,
		AuthorizedOperationalCapacityBytes:                admission.AuthorizedOperationalCapacityBytes,
		PlanUnix:                                          planUnix,
		AuthorizationExpiresAtUnix:                        evidence.ExpiresAtUnix,
		ExactEvent158AuthorizationAdmissionReconstruction: true,
		AuthorizationFreshAtPlanTime:                      true,
		ExactBoundedCapacityBinding:                       true,
		BoundedOperationalCapacityUsePlanRecorded:         true,
		OperationalCapacityUsePerformedByGate:             false,
		CapacityUsableForInstallation:                     false,
		RuntimeCapacityClaimed:                            false,
		ProductionCapacityAuthorized:                      false,
		FilesystemObservationPerformedByGate:              false,
		FilesystemMutationAuthorizedByGate:                false,
		RuntimeActionAuthorizedByGate:                     false,
		DeletionAuthorizedByGate:                          false,
		SeparateOperationalExecutionGateRequired:          true,
		DevelopmentEvidenceOnly:                           true,
		PlanningOnly:                                      true,
		ProductionScopeIncluded:                           false,
		Safety:                                            SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.PlanSHA256 = operationalCapacityUsePlanIdentity(result)
	return result, nil
}

func operationalCapacityUsePlanIdentity(value OperationalCapacityUsePlan) string {
	copyValue := value
	copyValue.PlanSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
