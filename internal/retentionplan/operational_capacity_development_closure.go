package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"
)

const (
	OperationalCapacityDevelopmentClosureSchemaVersion     = "modops.event151-operational-capacity-development-closure.v1"
	OperationalCapacityDevelopmentClosureEventNumber       = 151
	OperationalCapacityDevelopmentClosureParentEventNumber = 150
)

type OperationalCapacityDevelopmentClosure struct {
	SchemaVersion                                string         `json:"schema_version"`
	Event                                        int            `json:"event"`
	ParentEvent                                  int            `json:"parent_event"`
	Event150AuthorizationAdmissionDocumentSHA256 string         `json:"event150_authorization_admission_document_sha256"`
	Event150AuthorizationAdmissionSHA256         string         `json:"event150_authorization_admission_sha256"`
	Event149RequestSHA256                        string         `json:"event149_request_sha256"`
	Event148AdmissionSHA256                      string         `json:"event148_admission_sha256"`
	AuthorizedOperationalCapacityBytes           uint64         `json:"authorized_operational_capacity_bytes"`
	PlanningSubjectSHA256                        string         `json:"planning_subject_sha256"`
	ClosureUnix                                  int64          `json:"closure_unix"`
	ExactAuthorizationAdmissionBinding           bool           `json:"exact_authorization_admission_binding"`
	FullAuthorizedCapacityPreserved              bool           `json:"full_authorized_capacity_preserved"`
	AuthorizationEvidenceAdmissibilityPreserved  bool           `json:"authorization_evidence_admissibility_preserved"`
	OperationalCapacityDevelopmentChainClosed    bool           `json:"operational_capacity_development_chain_closed"`
	OperationalCapacityUseAuthorized             bool           `json:"operational_capacity_use_authorized"`
	CapacityUsableForInstallation                bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                       bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                 bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate         bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate           bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate                bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                     bool           `json:"deletion_authorized_by_gate"`
	ExplicitPolicyChangeRequired                 bool           `json:"explicit_policy_change_required"`
	SeparateOperationalCapacityUseGateRequired   bool           `json:"separate_operational_capacity_use_gate_required"`
	DevelopmentEvidenceOnly                      bool           `json:"development_evidence_only"`
	PlanningOnly                                 bool           `json:"planning_only"`
	ProductionScopeIncluded                      bool           `json:"production_scope_included"`
	Safety                                       SafetyBoundary `json:"safety"`
	ClosureSHA256                                string         `json:"closure_sha256"`
}

// BuildOperationalCapacityDevelopmentClosure closes the Event150 development
// evidence chain without converting admitted authorization evidence into
// operational authority. Actual capacity use remains blocked pending an
// explicit policy change and a separately validated operational-use gate.
func BuildOperationalCapacityDevelopmentClosure(admissionRaw []byte, closureUnix int64) (OperationalCapacityDevelopmentClosure, error) {
	admission, err := DecodeStrictJSONBytes[OperationalCapacityAuthorizationAdmission](admissionRaw)
	if err != nil {
		return OperationalCapacityDevelopmentClosure{}, fmt.Errorf("decode Event150 operational-capacity authorization admission: %w", err)
	}
	if admission.SchemaVersion != OperationalCapacityAuthorizationAdmissionSchemaVersion || admission.Event != OperationalCapacityAuthorizationEventNumber || admission.ParentEvent != OperationalCapacityAuthorizationParentEventNumber {
		return OperationalCapacityDevelopmentClosure{}, fmt.Errorf("unexpected Event150 authorization admission identity")
	}
	if !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != operationalCapacityAuthorizationAdmissionIdentity(admission) {
		return OperationalCapacityDevelopmentClosure{}, fmt.Errorf("Event150 authorization admission semantic identity is invalid")
	}
	if !validUpperSHA256(admission.Event149RequestDocumentSHA256) || !validUpperSHA256(admission.Event149RequestSHA256) || !validUpperSHA256(admission.Event148AdmissionSHA256) || !validUpperSHA256(admission.PlanningSubjectSHA256) || !validUpperSHA256(admission.AuthorizationEvidenceDocumentSHA256) || !validUpperSHA256(admission.AuthorizationDecisionSHA256) || !validUpperSHA256(admission.IndependentReviewSHA256) {
		return OperationalCapacityDevelopmentClosure{}, fmt.Errorf("Event150 authorization admission evidence bindings are invalid")
	}
	if admission.Event148AppliedCapacityBytes == 0 || admission.AuthorizedOperationalCapacityBytes == 0 || admission.Event148AppliedCapacityBytes != admission.AuthorizedOperationalCapacityBytes {
		return OperationalCapacityDevelopmentClosure{}, fmt.Errorf("Event150 authorization admission capacity accounting is invalid")
	}
	if !validOpaqueID(admission.AuthorizationAuthorityID) || !validOpaqueID(admission.ReviewerID) || admission.AuthorizationAuthorityID == admission.ReviewerID {
		return OperationalCapacityDevelopmentClosure{}, fmt.Errorf("Event150 authorization admission reviewer independence is invalid")
	}
	if !admission.FreshAuthorizationEvidence || !admission.ExactRequestBinding || !admission.FullRequestedCapacityAuthorization || !admission.IndependentAuthorizationReview || !admission.ExternalAuthorizationEvidenceAdmissible || !admission.SeparateOperationalCapacityUseGateRequired {
		return OperationalCapacityDevelopmentClosure{}, fmt.Errorf("Event150 authorization admission is incomplete")
	}
	if admission.OperationalCapacityUseAuthorizedByGate || admission.CapacityUsableForInstallation || admission.RuntimeCapacityClaimed || admission.ProductionCapacityAuthorized || admission.FilesystemObservationPerformedByGate || admission.FilesystemMutationAuthorizedByGate || admission.RuntimeActionAuthorizedByGate || admission.DeletionAuthorizedByGate || !admission.DevelopmentEvidenceOnly || !admission.PlanningOnly || admission.ProductionScopeIncluded || safetyBoundaryOpened(admission.Safety) {
		return OperationalCapacityDevelopmentClosure{}, fmt.Errorf("Event150 authorization admission widened operational authority")
	}
	if closureUnix <= 0 || admission.AdmissionUnix <= 0 || closureUnix < admission.AdmissionUnix {
		return OperationalCapacityDevelopmentClosure{}, fmt.Errorf("Event151 development closure time is invalid")
	}

	result := OperationalCapacityDevelopmentClosure{
		SchemaVersion:                                OperationalCapacityDevelopmentClosureSchemaVersion,
		Event:                                        OperationalCapacityDevelopmentClosureEventNumber,
		ParentEvent:                                  OperationalCapacityDevelopmentClosureParentEventNumber,
		Event150AuthorizationAdmissionDocumentSHA256: upperSHA256Bytes(admissionRaw),
		Event150AuthorizationAdmissionSHA256:         admission.AdmissionSHA256,
		Event149RequestSHA256:                        admission.Event149RequestSHA256,
		Event148AdmissionSHA256:                      admission.Event148AdmissionSHA256,
		AuthorizedOperationalCapacityBytes:           admission.AuthorizedOperationalCapacityBytes,
		PlanningSubjectSHA256:                        admission.PlanningSubjectSHA256,
		ClosureUnix:                                  closureUnix,
		ExactAuthorizationAdmissionBinding:           true,
		FullAuthorizedCapacityPreserved:              true,
		AuthorizationEvidenceAdmissibilityPreserved:  true,
		OperationalCapacityDevelopmentChainClosed:    true,
		OperationalCapacityUseAuthorized:             false,
		CapacityUsableForInstallation:                false,
		RuntimeCapacityClaimed:                       false,
		ProductionCapacityAuthorized:                 false,
		FilesystemObservationPerformedByGate:         false,
		FilesystemMutationAuthorizedByGate:           false,
		RuntimeActionAuthorizedByGate:                false,
		DeletionAuthorizedByGate:                     false,
		ExplicitPolicyChangeRequired:                 true,
		SeparateOperationalCapacityUseGateRequired:   true,
		DevelopmentEvidenceOnly:                      true,
		PlanningOnly:                                 true,
		ProductionScopeIncluded:                      false,
		Safety:                                       SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.ClosureSHA256 = operationalCapacityDevelopmentClosureIdentity(result)
	return result, nil
}

func operationalCapacityDevelopmentClosureIdentity(closure OperationalCapacityDevelopmentClosure) string {
	copyClosure := closure
	copyClosure.ClosureSHA256 = ""
	encoded, err := json.Marshal(copyClosure)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
