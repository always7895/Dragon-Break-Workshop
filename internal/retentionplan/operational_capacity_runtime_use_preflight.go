package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"
)

const (
	OperationalCapacityRuntimeUsePreflightSchemaVersion = "modops.event166-operational-capacity-runtime-use-preflight.v1"
	OperationalCapacityRuntimeUsePreflightEventNumber   = 166
	OperationalCapacityRuntimeUsePreflightParentEvent   = 165
)

type OperationalCapacityRuntimeUsePreflight struct {
	SchemaVersion                                      string         `json:"schema_version"`
	Event                                              int            `json:"event"`
	ParentEvent                                        int            `json:"parent_event"`
	Event165AuthorizationAdmissionDocumentSHA256       string         `json:"event165_authorization_admission_document_sha256"`
	Event165AuthorizationAdmissionSHA256               string         `json:"event165_authorization_admission_sha256"`
	AuthorizationEvidenceDocumentSHA256                string         `json:"authorization_evidence_document_sha256"`
	Event164RequestDocumentSHA256                      string         `json:"event164_request_document_sha256"`
	Event164RequestSHA256                              string         `json:"event164_request_sha256"`
	Event163ExecutionCommitSHA256                      string         `json:"event163_execution_commit_sha256"`
	PlanningSubjectSHA256                              string         `json:"planning_subject_sha256"`
	BoundedOperationalCapacityBytes                    uint64         `json:"bounded_operational_capacity_bytes"`
	PreflightUnix                                      int64          `json:"preflight_unix"`
	AuthorizationExpiresAtUnix                         int64          `json:"authorization_expires_at_unix"`
	ExactEvent165AdmissionReconstruction               bool           `json:"exact_event165_admission_reconstruction"`
	AuthorizationWindowOpenAtPreflight                 bool           `json:"authorization_window_open_at_preflight"`
	ExactBoundedCapacityBinding                        bool           `json:"exact_bounded_capacity_binding"`
	RuntimeUsePreconditionsRecorded                    bool           `json:"runtime_use_preconditions_recorded"`
	RuntimeOperationalUseAuthorizedByGate              bool           `json:"runtime_operational_use_authorized_by_gate"`
	RuntimeOperationalUsePerformedByGate               bool           `json:"runtime_operational_use_performed_by_gate"`
	SeparateRuntimeOperationalUseCommitGateRequired    bool           `json:"separate_runtime_operational_use_commit_gate_required"`
	CapacityUsableForInstallation                      bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                             bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                       bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate               bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate                 bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate                      bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                           bool           `json:"deletion_authorized_by_gate"`
	DevelopmentEvidenceOnly                            bool           `json:"development_evidence_only"`
	PlanningOnly                                       bool           `json:"planning_only"`
	ProductionScopeIncluded                            bool           `json:"production_scope_included"`
	Safety                                             SafetyBoundary `json:"safety"`
	PreflightSHA256                                    string         `json:"preflight_sha256"`
}

// BuildOperationalCapacityRuntimeUsePreflight reconstructs the exact validated
// Event165 authorization admission and records only a short-lived,
// execution-neutral runtime-use preflight while the external authorization
// window remains open. It performs no operational-capacity use, filesystem
// access or mutation, installation, runtime action, deletion, or production
// operation. A separate runtime operational-use commit gate remains mandatory.
func BuildOperationalCapacityRuntimeUsePreflight(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, executionPreflightRaw, executionCommitRaw, runtimeUseRequestRaw, runtimeUseEvidenceRaw, runtimeUseAdmissionRaw []byte, preflightUnix int64) (OperationalCapacityRuntimeUsePreflight, error) {
	admission, err := DecodeStrictJSONBytes[OperationalCapacityRuntimeUseAuthorizationAdmission](runtimeUseAdmissionRaw)
	if err != nil {
		return OperationalCapacityRuntimeUsePreflight{}, fmt.Errorf("decode Event165 runtime-use authorization admission: %w", err)
	}
	if admission.SchemaVersion != OperationalCapacityRuntimeUseAuthorizationAdmissionSchemaVersion || admission.Event != OperationalCapacityRuntimeUseAuthorizationEventNumber || admission.ParentEvent != OperationalCapacityRuntimeUseAuthorizationParentEventNumber {
		return OperationalCapacityRuntimeUsePreflight{}, fmt.Errorf("unexpected Event165 runtime-use authorization admission identity")
	}
	if !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != operationalCapacityRuntimeUseAuthorizationAdmissionIdentity(admission) {
		return OperationalCapacityRuntimeUsePreflight{}, fmt.Errorf("Event165 runtime-use authorization admission semantic identity is invalid")
	}
	if !admission.FreshExternalRuntimeUseAuthorizationEvidence || !admission.ExactEvent164RequestBinding || !admission.ExactEvent163ExecutionCommitReconstruction || !admission.FullBoundedCapacityAuthorization || !admission.IndependentRuntimeUseAuthorizationReview || !admission.ExternalRuntimeUseAuthorizationEvidenceAdmissible || !admission.BoundedRuntimeUseAuthorizationRecorded || admission.DirectRuntimeOperationalUseAuthorizedByGate || !admission.SeparateRuntimeOperationalUseGateRequired || admission.OperationalCapacityUsePerformedByGate || admission.CapacityUsableForInstallation || admission.RuntimeCapacityClaimed || admission.ProductionCapacityAuthorized || admission.FilesystemObservationPerformedByGate || admission.FilesystemMutationAuthorizedByGate || admission.RuntimeActionAuthorizedByGate || admission.DeletionAuthorizedByGate || !admission.DevelopmentEvidenceOnly || !admission.PlanningOnly || admission.ProductionScopeIncluded || safetyBoundaryOpened(admission.Safety) {
		return OperationalCapacityRuntimeUsePreflight{}, fmt.Errorf("Event165 runtime-use authorization admission boundary is invalid")
	}
	if admission.AuthorizedOperationalCapacityBytes == 0 || admission.AdmissionUnix <= 0 || !validUpperSHA256(admission.Event164RequestDocumentSHA256) || !validUpperSHA256(admission.Event164RequestSHA256) || !validUpperSHA256(admission.Event163ExecutionCommitSHA256) || !validUpperSHA256(admission.PlanningSubjectSHA256) || !validUpperSHA256(admission.AuthorizationEvidenceDocumentSHA256) {
		return OperationalCapacityRuntimeUsePreflight{}, fmt.Errorf("Event165 runtime-use authorization admission accounting or binding is invalid")
	}

	evidence, err := DecodeStrictJSONBytes[OperationalCapacityRuntimeUseAuthorizationEvidence](runtimeUseEvidenceRaw)
	if err != nil {
		return OperationalCapacityRuntimeUsePreflight{}, fmt.Errorf("decode Event165 runtime-use authorization evidence: %w", err)
	}
	if evidence.SchemaVersion != OperationalCapacityRuntimeUseAuthorizationEvidenceSchemaVersion || evidence.Event != OperationalCapacityRuntimeUseAuthorizationEventNumber || evidence.ParentEvent != OperationalCapacityRuntimeUseAuthorizationParentEventNumber || !validUpperSHA256(evidence.EvidenceSHA256) || evidence.EvidenceSHA256 != operationalCapacityRuntimeUseAuthorizationEvidenceIdentity(evidence) {
		return OperationalCapacityRuntimeUsePreflight{}, fmt.Errorf("Event165 runtime-use authorization evidence identity is invalid")
	}
	if upperSHA256Bytes(runtimeUseEvidenceRaw) != admission.AuthorizationEvidenceDocumentSHA256 || evidence.Event164RequestDocumentSHA256 != admission.Event164RequestDocumentSHA256 || evidence.Event164RequestSHA256 != admission.Event164RequestSHA256 || evidence.Event163ExecutionCommitSHA256 != admission.Event163ExecutionCommitSHA256 || evidence.PlanningSubjectSHA256 != admission.PlanningSubjectSHA256 || evidence.AuthorizedOperationalCapacityBytes != admission.AuthorizedOperationalCapacityBytes {
		return OperationalCapacityRuntimeUsePreflight{}, fmt.Errorf("Event165 runtime-use authorization evidence is not bound to the admission")
	}
	if evidence.Synthetic || evidence.Revoked || !evidence.ReviewComplete || !evidence.ExactRuntimeUseRequestBinding || !evidence.FullBoundedCapacityAuthorization || !evidence.RuntimeUseAuthorizedAsDevelopmentEvidence || evidence.DirectRuntimeOperationalUseAuthorized || !evidence.SeparateRuntimeOperationalUseGateRequired || !evidence.DevelopmentEvidenceOnly || evidence.CapacityUsableForInstallation || evidence.RuntimeCapacityClaimed || evidence.ProductionCapacityAuthorized || evidence.FilesystemObservationAuthorized || evidence.FilesystemMutationAuthorized || evidence.RuntimeActionAuthorized || evidence.DeletionAuthorized || evidence.ProductionScopeIncluded || safetyBoundaryOpened(evidence.Safety) {
		return OperationalCapacityRuntimeUsePreflight{}, fmt.Errorf("Event165 runtime-use authorization evidence boundary is invalid")
	}
	if evidence.ExpiresAtUnix <= admission.AdmissionUnix || preflightUnix < admission.AdmissionUnix || preflightUnix > evidence.ExpiresAtUnix {
		return OperationalCapacityRuntimeUsePreflight{}, fmt.Errorf("Event166 preflight is outside the Event165 authorization window")
	}

	expected, err := AdmitOperationalCapacityRuntimeUseAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, executionPreflightRaw, executionCommitRaw, runtimeUseRequestRaw, runtimeUseEvidenceRaw, admission.AdmissionUnix)
	if err != nil {
		return OperationalCapacityRuntimeUsePreflight{}, fmt.Errorf("reconstruct exact Event165 runtime-use authorization admission: %w", err)
	}
	if expected.AdmissionSHA256 != admission.AdmissionSHA256 || expected.Event164RequestDocumentSHA256 != admission.Event164RequestDocumentSHA256 || expected.Event164RequestSHA256 != admission.Event164RequestSHA256 || expected.Event163ExecutionCommitSHA256 != admission.Event163ExecutionCommitSHA256 || expected.PlanningSubjectSHA256 != admission.PlanningSubjectSHA256 || expected.AuthorizationEvidenceDocumentSHA256 != admission.AuthorizationEvidenceDocumentSHA256 || expected.AuthorizedOperationalCapacityBytes != admission.AuthorizedOperationalCapacityBytes {
		return OperationalCapacityRuntimeUsePreflight{}, fmt.Errorf("Event165 runtime-use authorization admission does not reconstruct from exact upstream evidence")
	}

	result := OperationalCapacityRuntimeUsePreflight{
		SchemaVersion:                                   OperationalCapacityRuntimeUsePreflightSchemaVersion,
		Event:                                           OperationalCapacityRuntimeUsePreflightEventNumber,
		ParentEvent:                                     OperationalCapacityRuntimeUsePreflightParentEvent,
		Event165AuthorizationAdmissionDocumentSHA256:    upperSHA256Bytes(runtimeUseAdmissionRaw),
		Event165AuthorizationAdmissionSHA256:            admission.AdmissionSHA256,
		AuthorizationEvidenceDocumentSHA256:             admission.AuthorizationEvidenceDocumentSHA256,
		Event164RequestDocumentSHA256:                   admission.Event164RequestDocumentSHA256,
		Event164RequestSHA256:                           admission.Event164RequestSHA256,
		Event163ExecutionCommitSHA256:                   admission.Event163ExecutionCommitSHA256,
		PlanningSubjectSHA256:                           admission.PlanningSubjectSHA256,
		BoundedOperationalCapacityBytes:                 admission.AuthorizedOperationalCapacityBytes,
		PreflightUnix:                                   preflightUnix,
		AuthorizationExpiresAtUnix:                      evidence.ExpiresAtUnix,
		ExactEvent165AdmissionReconstruction:            true,
		AuthorizationWindowOpenAtPreflight:              true,
		ExactBoundedCapacityBinding:                     true,
		RuntimeUsePreconditionsRecorded:                 true,
		RuntimeOperationalUseAuthorizedByGate:           false,
		RuntimeOperationalUsePerformedByGate:            false,
		SeparateRuntimeOperationalUseCommitGateRequired: true,
		CapacityUsableForInstallation:                   false,
		RuntimeCapacityClaimed:                          false,
		ProductionCapacityAuthorized:                    false,
		FilesystemObservationPerformedByGate:            false,
		FilesystemMutationAuthorizedByGate:              false,
		RuntimeActionAuthorizedByGate:                   false,
		DeletionAuthorizedByGate:                        false,
		DevelopmentEvidenceOnly:                         true,
		PlanningOnly:                                    true,
		ProductionScopeIncluded:                         false,
		Safety:                                          SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.PreflightSHA256 = operationalCapacityRuntimeUsePreflightIdentity(result)
	return result, nil
}

func operationalCapacityRuntimeUsePreflightIdentity(value OperationalCapacityRuntimeUsePreflight) string {
	copyValue := value
	copyValue.PreflightSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
