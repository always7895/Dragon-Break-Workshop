package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"
)

const (
	OperationalCapacityExecutionCommitSchemaVersion = "modops.event163-operational-capacity-execution-commit.v1"
	OperationalCapacityExecutionCommitEventNumber   = 163
	OperationalCapacityExecutionCommitParentEvent   = 162
)

type OperationalCapacityExecutionCommit struct {
	SchemaVersion                             string         `json:"schema_version"`
	Event                                     int            `json:"event"`
	ParentEvent                               int            `json:"parent_event"`
	Event162PreflightDocumentSHA256           string         `json:"event162_preflight_document_sha256"`
	Event162PreflightSHA256                   string         `json:"event162_preflight_sha256"`
	Event161AuthorizationAdmissionSHA256      string         `json:"event161_authorization_admission_sha256"`
	Event159PlanSHA256                        string         `json:"event159_plan_sha256"`
	PlanningSubjectSHA256                     string         `json:"planning_subject_sha256"`
	BoundedOperationalCapacityBytes           uint64         `json:"bounded_operational_capacity_bytes"`
	CommitUnix                                int64          `json:"commit_unix"`
	AuthorizationExpiresAtUnix                int64          `json:"authorization_expires_at_unix"`
	ExactEvent162PreflightReconstruction      bool           `json:"exact_event162_preflight_reconstruction"`
	AuthorizationWindowOpenAtCommit           bool           `json:"authorization_window_open_at_commit"`
	ExactBoundedCapacityBinding               bool           `json:"exact_bounded_capacity_binding"`
	OperationalExecutionCommitRecorded        bool           `json:"operational_execution_commit_recorded"`
	OperationalCapacityUseAuthorizedByGate    bool           `json:"operational_capacity_use_authorized_by_gate"`
	OperationalCapacityUsePerformedByGate     bool           `json:"operational_capacity_use_performed_by_gate"`
	SeparateRuntimeOperationalUseGateRequired bool           `json:"separate_runtime_operational_use_gate_required"`
	CapacityUsableForInstallation             bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                    bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized              bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate      bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate        bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate             bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                  bool           `json:"deletion_authorized_by_gate"`
	DevelopmentEvidenceOnly                   bool           `json:"development_evidence_only"`
	PlanningOnly                              bool           `json:"planning_only"`
	ProductionScopeIncluded                   bool           `json:"production_scope_included"`
	Safety                                    SafetyBoundary `json:"safety"`
	CommitSHA256                              string         `json:"commit_sha256"`
}

// BuildOperationalCapacityExecutionCommit reconstructs the exact Event162
// execution-neutral preflight and records a bounded commit decision only as
// development evidence while the inherited authorization window remains open.
// It performs no operational-capacity use and grants no runtime, filesystem,
// installation, deletion, or production authority. A separate runtime
// operational-use gate remains mandatory.
func BuildOperationalCapacityExecutionCommit(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw []byte, commitUnix int64) (OperationalCapacityExecutionCommit, error) {
	preflight, err := DecodeStrictJSONBytes[OperationalCapacityExecutionPreflight](preflightRaw)
	if err != nil {
		return OperationalCapacityExecutionCommit{}, fmt.Errorf("decode Event162 execution preflight: %w", err)
	}
	if preflight.SchemaVersion != OperationalCapacityExecutionPreflightSchemaVersion || preflight.Event != OperationalCapacityExecutionPreflightEventNumber || preflight.ParentEvent != OperationalCapacityExecutionPreflightParentEvent {
		return OperationalCapacityExecutionCommit{}, fmt.Errorf("unexpected Event162 execution preflight identity")
	}
	if !validUpperSHA256(preflight.PreflightSHA256) || preflight.PreflightSHA256 != operationalCapacityExecutionPreflightIdentity(preflight) {
		return OperationalCapacityExecutionCommit{}, fmt.Errorf("Event162 execution preflight semantic identity is invalid")
	}
	if !preflight.ExactEvent161AdmissionReconstruction || !preflight.AuthorizationWindowOpenAtPreflight || !preflight.ExactBoundedCapacityBinding || !preflight.OperationalExecutionPreconditionsRecorded || preflight.OperationalCapacityUseAuthorizedByGate || preflight.OperationalCapacityUsePerformedByGate || !preflight.SeparateOperationalExecutionCommitGateRequired || preflight.CapacityUsableForInstallation || preflight.RuntimeCapacityClaimed || preflight.ProductionCapacityAuthorized || preflight.FilesystemObservationPerformedByGate || preflight.FilesystemMutationAuthorizedByGate || preflight.RuntimeActionAuthorizedByGate || preflight.DeletionAuthorizedByGate || !preflight.DevelopmentEvidenceOnly || !preflight.PlanningOnly || preflight.ProductionScopeIncluded || safetyBoundaryOpened(preflight.Safety) {
		return OperationalCapacityExecutionCommit{}, fmt.Errorf("Event162 execution preflight boundary is invalid")
	}
	if preflight.BoundedOperationalCapacityBytes == 0 || preflight.PreflightUnix <= 0 || preflight.AuthorizationExpiresAtUnix <= preflight.PreflightUnix || commitUnix < preflight.PreflightUnix || commitUnix > preflight.AuthorizationExpiresAtUnix {
		return OperationalCapacityExecutionCommit{}, fmt.Errorf("Event163 commit is outside the Event162 authorization window")
	}

	expected, err := BuildOperationalCapacityExecutionPreflight(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflight.PreflightUnix)
	if err != nil {
		return OperationalCapacityExecutionCommit{}, fmt.Errorf("reconstruct exact Event162 execution preflight: %w", err)
	}
	if expected.PreflightSHA256 != preflight.PreflightSHA256 || expected.Event161AuthorizationAdmissionDocumentSHA256 != preflight.Event161AuthorizationAdmissionDocumentSHA256 || expected.Event161AuthorizationAdmissionSHA256 != preflight.Event161AuthorizationAdmissionSHA256 || expected.Event159PlanSHA256 != preflight.Event159PlanSHA256 || expected.PlanningSubjectSHA256 != preflight.PlanningSubjectSHA256 || expected.BoundedOperationalCapacityBytes != preflight.BoundedOperationalCapacityBytes || expected.AuthorizationExpiresAtUnix != preflight.AuthorizationExpiresAtUnix {
		return OperationalCapacityExecutionCommit{}, fmt.Errorf("Event162 execution preflight does not reconstruct from exact upstream evidence")
	}

	result := OperationalCapacityExecutionCommit{
		SchemaVersion:                             OperationalCapacityExecutionCommitSchemaVersion,
		Event:                                     OperationalCapacityExecutionCommitEventNumber,
		ParentEvent:                               OperationalCapacityExecutionCommitParentEvent,
		Event162PreflightDocumentSHA256:           upperSHA256Bytes(preflightRaw),
		Event162PreflightSHA256:                   preflight.PreflightSHA256,
		Event161AuthorizationAdmissionSHA256:      preflight.Event161AuthorizationAdmissionSHA256,
		Event159PlanSHA256:                        preflight.Event159PlanSHA256,
		PlanningSubjectSHA256:                     preflight.PlanningSubjectSHA256,
		BoundedOperationalCapacityBytes:           preflight.BoundedOperationalCapacityBytes,
		CommitUnix:                                commitUnix,
		AuthorizationExpiresAtUnix:                preflight.AuthorizationExpiresAtUnix,
		ExactEvent162PreflightReconstruction:      true,
		AuthorizationWindowOpenAtCommit:           true,
		ExactBoundedCapacityBinding:               true,
		OperationalExecutionCommitRecorded:        true,
		OperationalCapacityUseAuthorizedByGate:    false,
		OperationalCapacityUsePerformedByGate:     false,
		SeparateRuntimeOperationalUseGateRequired: true,
		CapacityUsableForInstallation:             false,
		RuntimeCapacityClaimed:                    false,
		ProductionCapacityAuthorized:              false,
		FilesystemObservationPerformedByGate:      false,
		FilesystemMutationAuthorizedByGate:        false,
		RuntimeActionAuthorizedByGate:             false,
		DeletionAuthorizedByGate:                  false,
		DevelopmentEvidenceOnly:                   true,
		PlanningOnly:                              true,
		ProductionScopeIncluded:                   false,
		Safety:                                    SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.CommitSHA256 = operationalCapacityExecutionCommitIdentity(result)
	return result, nil
}

func operationalCapacityExecutionCommitIdentity(value OperationalCapacityExecutionCommit) string {
	copyValue := value
	copyValue.CommitSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
