package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"
)

const (
	RuntimeOperationalExecutionBlockadeSchemaVersion = "modops.event168-runtime-operational-execution-blockade.v1"
	RuntimeOperationalExecutionBlockadeEventNumber   = 168
	RuntimeOperationalExecutionBlockadeParentEvent   = 167
)

type RuntimeOperationalExecutionBlockade struct {
	SchemaVersion                                   string         `json:"schema_version"`
	Event                                           int            `json:"event"`
	ParentEvent                                     int            `json:"parent_event"`
	Event167RuntimeUseCommitDocumentSHA256          string         `json:"event167_runtime_use_commit_document_sha256"`
	Event167RuntimeUseCommitSHA256                  string         `json:"event167_runtime_use_commit_sha256"`
	PlanningSubjectSHA256                           string         `json:"planning_subject_sha256"`
	BoundedOperationalCapacityBytes                 uint64         `json:"bounded_operational_capacity_bytes"`
	UpstreamRuntimeUseCommitRecorded                bool           `json:"upstream_runtime_use_commit_recorded"`
	UpstreamAuthorizationFreshnessExtended          bool           `json:"upstream_authorization_freshness_extended"`
	StandingEvent90DevelopmentOnlyPolicyApplied     bool           `json:"standing_event90_development_only_policy_applied"`
	ExplicitRuntimeExecutionPolicyChangeRequired    bool           `json:"explicit_runtime_execution_policy_change_required"`
	FreshRuntimeUseAuthorizationRequired            bool           `json:"fresh_runtime_use_authorization_required"`
	SeparateRuntimeOperationalExecutionGateRequired bool           `json:"separate_runtime_operational_execution_gate_required"`
	RuntimeOperationalExecutionAuthorized           bool           `json:"runtime_operational_execution_authorized"`
	RuntimeOperationalExecutionPerformed            bool           `json:"runtime_operational_execution_performed"`
	OperationalCapacityConsumed                     bool           `json:"operational_capacity_consumed"`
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
	BlockadeSHA256                                  string         `json:"blockade_sha256"`
}

// BuildRuntimeOperationalExecutionBlockade closes the Event167 runtime-use
// development chain at the standing Event90 policy boundary. It preserves the
// exact bounded planning subject and byte count while refusing to convert a
// development-evidence commit record into runtime operational authority.
func BuildRuntimeOperationalExecutionBlockade(commitRaw []byte) (RuntimeOperationalExecutionBlockade, error) {
	commit, err := DecodeStrictJSONBytes[OperationalCapacityRuntimeUseCommit](commitRaw)
	if err != nil {
		return RuntimeOperationalExecutionBlockade{}, fmt.Errorf("decode Event167 runtime-use commit: %w", err)
	}
	if commit.SchemaVersion != OperationalCapacityRuntimeUseCommitSchemaVersion || commit.Event != OperationalCapacityRuntimeUseCommitEventNumber || commit.ParentEvent != OperationalCapacityRuntimeUseCommitParentEvent {
		return RuntimeOperationalExecutionBlockade{}, fmt.Errorf("unexpected Event167 runtime-use commit identity")
	}
	if !validUpperSHA256(commit.CommitSHA256) || commit.CommitSHA256 != operationalCapacityRuntimeUseCommitIdentity(commit) {
		return RuntimeOperationalExecutionBlockade{}, fmt.Errorf("Event167 runtime-use commit semantic identity is invalid")
	}
	if !validUpperSHA256(commit.Event166PreflightDocumentSHA256) || !validUpperSHA256(commit.Event166PreflightSHA256) || !validUpperSHA256(commit.Event165AuthorizationAdmissionSHA256) || !validUpperSHA256(commit.AuthorizationEvidenceDocumentSHA256) || !validUpperSHA256(commit.Event164RequestSHA256) || !validUpperSHA256(commit.Event163ExecutionCommitSHA256) || !validUpperSHA256(commit.PlanningSubjectSHA256) || commit.BoundedOperationalCapacityBytes == 0 {
		return RuntimeOperationalExecutionBlockade{}, fmt.Errorf("Event167 runtime-use commit bindings are incomplete")
	}
	if !commit.ExactEvent166PreflightReconstruction || !commit.AuthorizationWindowOpenAtCommit || !commit.ExactBoundedCapacityBinding || !commit.RuntimeUseCommitRecorded || !commit.SeparateRuntimeOperationalExecutionGateRequired || !commit.DevelopmentEvidenceOnly || !commit.PlanningOnly || commit.ProductionScopeIncluded {
		return RuntimeOperationalExecutionBlockade{}, fmt.Errorf("Event167 runtime-use commit fail-closed prerequisites are incomplete")
	}
	if commit.RuntimeOperationalUseAuthorizedByGate || commit.RuntimeOperationalUsePerformedByGate || commit.CapacityUsableForInstallation || commit.RuntimeCapacityClaimed || commit.ProductionCapacityAuthorized || commit.FilesystemObservationPerformedByGate || commit.FilesystemMutationAuthorizedByGate || commit.RuntimeActionAuthorizedByGate || commit.DeletionAuthorizedByGate || safetyBoundaryOpened(commit.Safety) {
		return RuntimeOperationalExecutionBlockade{}, fmt.Errorf("Event167 runtime-use commit widened operational authority")
	}

	result := RuntimeOperationalExecutionBlockade{
		SchemaVersion:                                   RuntimeOperationalExecutionBlockadeSchemaVersion,
		Event:                                           RuntimeOperationalExecutionBlockadeEventNumber,
		ParentEvent:                                     RuntimeOperationalExecutionBlockadeParentEvent,
		Event167RuntimeUseCommitDocumentSHA256:          upperSHA256Bytes(commitRaw),
		Event167RuntimeUseCommitSHA256:                  commit.CommitSHA256,
		PlanningSubjectSHA256:                           commit.PlanningSubjectSHA256,
		BoundedOperationalCapacityBytes:                 commit.BoundedOperationalCapacityBytes,
		UpstreamRuntimeUseCommitRecorded:                true,
		UpstreamAuthorizationFreshnessExtended:          false,
		StandingEvent90DevelopmentOnlyPolicyApplied:     true,
		ExplicitRuntimeExecutionPolicyChangeRequired:    true,
		FreshRuntimeUseAuthorizationRequired:            true,
		SeparateRuntimeOperationalExecutionGateRequired: true,
		RuntimeOperationalExecutionAuthorized:           false,
		RuntimeOperationalExecutionPerformed:            false,
		OperationalCapacityConsumed:                     false,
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
	result.BlockadeSHA256 = runtimeOperationalExecutionBlockadeIdentity(result)
	return result, nil
}

func runtimeOperationalExecutionBlockadeIdentity(value RuntimeOperationalExecutionBlockade) string {
	copyValue := value
	copyValue.BlockadeSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
