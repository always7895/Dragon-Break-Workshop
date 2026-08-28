package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"
)

const (
	OperationalCapacityRuntimeUseCommitSchemaVersion = "modops.event167-operational-capacity-runtime-use-commit.v1"
	OperationalCapacityRuntimeUseCommitEventNumber   = 167
	OperationalCapacityRuntimeUseCommitParentEvent   = 166
)

type OperationalCapacityRuntimeUseCommit struct {
	SchemaVersion                                   string         `json:"schema_version"`
	Event                                           int            `json:"event"`
	ParentEvent                                     int            `json:"parent_event"`
	Event166PreflightDocumentSHA256                 string         `json:"event166_preflight_document_sha256"`
	Event166PreflightSHA256                         string         `json:"event166_preflight_sha256"`
	Event165AuthorizationAdmissionSHA256            string         `json:"event165_authorization_admission_sha256"`
	AuthorizationEvidenceDocumentSHA256             string         `json:"authorization_evidence_document_sha256"`
	Event164RequestSHA256                           string         `json:"event164_request_sha256"`
	Event163ExecutionCommitSHA256                   string         `json:"event163_execution_commit_sha256"`
	PlanningSubjectSHA256                           string         `json:"planning_subject_sha256"`
	BoundedOperationalCapacityBytes                 uint64         `json:"bounded_operational_capacity_bytes"`
	CommitUnix                                      int64          `json:"commit_unix"`
	AuthorizationExpiresAtUnix                      int64          `json:"authorization_expires_at_unix"`
	ExactEvent166PreflightReconstruction            bool           `json:"exact_event166_preflight_reconstruction"`
	AuthorizationWindowOpenAtCommit                 bool           `json:"authorization_window_open_at_commit"`
	ExactBoundedCapacityBinding                     bool           `json:"exact_bounded_capacity_binding"`
	RuntimeUseCommitRecorded                        bool           `json:"runtime_use_commit_recorded"`
	RuntimeOperationalUseAuthorizedByGate           bool           `json:"runtime_operational_use_authorized_by_gate"`
	RuntimeOperationalUsePerformedByGate            bool           `json:"runtime_operational_use_performed_by_gate"`
	SeparateRuntimeOperationalExecutionGateRequired bool           `json:"separate_runtime_operational_execution_gate_required"`
	CapacityUsableForInstallation                   bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                          bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                    bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate            bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate              bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate                   bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                        bool           `json:"deletion_authorized_by_gate"`
	DevelopmentEvidenceOnly                         bool           `json:"development_evidence_only"`
	PlanningOnly                                    bool           `json:"planning_only"`
	ProductionScopeIncluded                         bool           `json:"production_scope_included"`
	Safety                                          SafetyBoundary `json:"safety"`
	CommitSHA256                                    string         `json:"commit_sha256"`
}

// BuildOperationalCapacityRuntimeUseCommit reconstructs the exact Event166
// execution-neutral runtime-use preflight and records a bounded commit decision
// only as development evidence while the inherited external authorization
// window remains open. It performs no operational-capacity use, filesystem
// access or mutation, installation, runtime action, deletion, or production
// operation. A separate runtime operational execution gate remains mandatory.
func BuildOperationalCapacityRuntimeUseCommit(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, executionPreflightRaw, executionCommitRaw, runtimeUseRequestRaw, runtimeUseEvidenceRaw, runtimeUseAdmissionRaw, runtimeUsePreflightRaw []byte, commitUnix int64) (OperationalCapacityRuntimeUseCommit, error) {
	preflight, err := DecodeStrictJSONBytes[OperationalCapacityRuntimeUsePreflight](runtimeUsePreflightRaw)
	if err != nil {
		return OperationalCapacityRuntimeUseCommit{}, fmt.Errorf("decode Event166 runtime-use preflight: %w", err)
	}
	if preflight.SchemaVersion != OperationalCapacityRuntimeUsePreflightSchemaVersion || preflight.Event != OperationalCapacityRuntimeUsePreflightEventNumber || preflight.ParentEvent != OperationalCapacityRuntimeUsePreflightParentEvent {
		return OperationalCapacityRuntimeUseCommit{}, fmt.Errorf("unexpected Event166 runtime-use preflight identity")
	}
	if !validUpperSHA256(preflight.PreflightSHA256) || preflight.PreflightSHA256 != operationalCapacityRuntimeUsePreflightIdentity(preflight) {
		return OperationalCapacityRuntimeUseCommit{}, fmt.Errorf("Event166 runtime-use preflight semantic identity is invalid")
	}
	if !preflight.ExactEvent165AdmissionReconstruction || !preflight.AuthorizationWindowOpenAtPreflight || !preflight.ExactBoundedCapacityBinding || !preflight.RuntimeUsePreconditionsRecorded || preflight.RuntimeOperationalUseAuthorizedByGate || preflight.RuntimeOperationalUsePerformedByGate || !preflight.SeparateRuntimeOperationalUseCommitGateRequired || preflight.CapacityUsableForInstallation || preflight.RuntimeCapacityClaimed || preflight.ProductionCapacityAuthorized || preflight.FilesystemObservationPerformedByGate || preflight.FilesystemMutationAuthorizedByGate || preflight.RuntimeActionAuthorizedByGate || preflight.DeletionAuthorizedByGate || !preflight.DevelopmentEvidenceOnly || !preflight.PlanningOnly || preflight.ProductionScopeIncluded || safetyBoundaryOpened(preflight.Safety) {
		return OperationalCapacityRuntimeUseCommit{}, fmt.Errorf("Event166 runtime-use preflight boundary is invalid")
	}
	if preflight.BoundedOperationalCapacityBytes == 0 || preflight.PreflightUnix <= 0 || preflight.AuthorizationExpiresAtUnix < preflight.PreflightUnix || commitUnix < preflight.PreflightUnix || commitUnix > preflight.AuthorizationExpiresAtUnix {
		return OperationalCapacityRuntimeUseCommit{}, fmt.Errorf("Event167 commit is outside the Event166 authorization window")
	}

	expected, err := BuildOperationalCapacityRuntimeUsePreflight(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, executionPreflightRaw, executionCommitRaw, runtimeUseRequestRaw, runtimeUseEvidenceRaw, runtimeUseAdmissionRaw, preflight.PreflightUnix)
	if err != nil {
		return OperationalCapacityRuntimeUseCommit{}, fmt.Errorf("reconstruct exact Event166 runtime-use preflight: %w", err)
	}
	if expected.PreflightSHA256 != preflight.PreflightSHA256 || expected.Event165AuthorizationAdmissionDocumentSHA256 != preflight.Event165AuthorizationAdmissionDocumentSHA256 || expected.Event165AuthorizationAdmissionSHA256 != preflight.Event165AuthorizationAdmissionSHA256 || expected.AuthorizationEvidenceDocumentSHA256 != preflight.AuthorizationEvidenceDocumentSHA256 || expected.Event164RequestSHA256 != preflight.Event164RequestSHA256 || expected.Event163ExecutionCommitSHA256 != preflight.Event163ExecutionCommitSHA256 || expected.PlanningSubjectSHA256 != preflight.PlanningSubjectSHA256 || expected.BoundedOperationalCapacityBytes != preflight.BoundedOperationalCapacityBytes || expected.AuthorizationExpiresAtUnix != preflight.AuthorizationExpiresAtUnix {
		return OperationalCapacityRuntimeUseCommit{}, fmt.Errorf("Event166 runtime-use preflight does not reconstruct from exact upstream evidence")
	}

	result := OperationalCapacityRuntimeUseCommit{
		SchemaVersion:                                   OperationalCapacityRuntimeUseCommitSchemaVersion,
		Event:                                           OperationalCapacityRuntimeUseCommitEventNumber,
		ParentEvent:                                     OperationalCapacityRuntimeUseCommitParentEvent,
		Event166PreflightDocumentSHA256:                 upperSHA256Bytes(runtimeUsePreflightRaw),
		Event166PreflightSHA256:                         preflight.PreflightSHA256,
		Event165AuthorizationAdmissionSHA256:            preflight.Event165AuthorizationAdmissionSHA256,
		AuthorizationEvidenceDocumentSHA256:             preflight.AuthorizationEvidenceDocumentSHA256,
		Event164RequestSHA256:                           preflight.Event164RequestSHA256,
		Event163ExecutionCommitSHA256:                   preflight.Event163ExecutionCommitSHA256,
		PlanningSubjectSHA256:                           preflight.PlanningSubjectSHA256,
		BoundedOperationalCapacityBytes:                 preflight.BoundedOperationalCapacityBytes,
		CommitUnix:                                      commitUnix,
		AuthorizationExpiresAtUnix:                      preflight.AuthorizationExpiresAtUnix,
		ExactEvent166PreflightReconstruction:            true,
		AuthorizationWindowOpenAtCommit:                 true,
		ExactBoundedCapacityBinding:                     true,
		RuntimeUseCommitRecorded:                        true,
		RuntimeOperationalUseAuthorizedByGate:           false,
		RuntimeOperationalUsePerformedByGate:            false,
		SeparateRuntimeOperationalExecutionGateRequired: true,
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
	result.CommitSHA256 = operationalCapacityRuntimeUseCommitIdentity(result)
	return result, nil
}

func operationalCapacityRuntimeUseCommitIdentity(value OperationalCapacityRuntimeUseCommit) string {
	copyValue := value
	copyValue.CommitSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
