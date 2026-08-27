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
	OperationalCapacityRuntimeUseAuthorizationRequestSchemaVersion         = "modops.event164-operational-capacity-runtime-use-authorization-request.v1"
	OperationalCapacityRuntimeUseAuthorizationRequestEventNumber           = 164
	OperationalCapacityRuntimeUseAuthorizationRequestParentEvent           = 163
	OperationalCapacityRuntimeUseAuthorizationRequestTTLSeconds            = int64(1)
	OperationalCapacityRuntimeUseAuthorizationRequestMaxCommitDelaySeconds = int64(1)
)

type OperationalCapacityRuntimeUseAuthorizationRequest struct {
	SchemaVersion                                        string         `json:"schema_version"`
	Event                                                int            `json:"event"`
	ParentEvent                                          int            `json:"parent_event"`
	Event163ExecutionCommitDocumentSHA256                string         `json:"event163_execution_commit_document_sha256"`
	Event163ExecutionCommitSHA256                        string         `json:"event163_execution_commit_sha256"`
	Event162PreflightSHA256                              string         `json:"event162_preflight_sha256"`
	Event161AuthorizationAdmissionSHA256                 string         `json:"event161_authorization_admission_sha256"`
	Event159PlanSHA256                                   string         `json:"event159_plan_sha256"`
	PlanningSubjectSHA256                                string         `json:"planning_subject_sha256"`
	BoundedOperationalCapacityBytes                      uint64         `json:"bounded_operational_capacity_bytes"`
	RequestedAtUnix                                      int64          `json:"requested_at_unix"`
	RequestExpiresAtUnix                                 int64          `json:"request_expires_at_unix"`
	UpstreamAuthorizationExpiresAtUnix                   int64          `json:"upstream_authorization_expires_at_unix"`
	ExactEvent163ExecutionCommitReconstruction           bool           `json:"exact_event163_execution_commit_reconstruction"`
	Event163CommitAuthorizationWindowValidated           bool           `json:"event163_commit_authorization_window_validated"`
	Event163CommitFreshAtRequestTime                     bool           `json:"event163_commit_fresh_at_request_time"`
	ExactBoundedCapacityBinding                          bool           `json:"exact_bounded_capacity_binding"`
	UpstreamExecutionAuthorizationReusedForRuntimeUse    bool           `json:"upstream_execution_authorization_reused_for_runtime_use"`
	FreshExternalRuntimeUseAuthorizationRequired         bool           `json:"fresh_external_runtime_use_authorization_required"`
	IndependentRuntimeUseAuthorizationReviewRequired     bool           `json:"independent_runtime_use_authorization_review_required"`
	SeparateRuntimeUseAuthorizationAdmissionGateRequired bool           `json:"separate_runtime_use_authorization_admission_gate_required"`
	SeparateRuntimeOperationalUseGateRequired            bool           `json:"separate_runtime_operational_use_gate_required"`
	OperationalCapacityUseAuthorizedByGate               bool           `json:"operational_capacity_use_authorized_by_gate"`
	OperationalCapacityUsePerformedByGate                bool           `json:"operational_capacity_use_performed_by_gate"`
	CapacityUsableForInstallation                        bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                               bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                         bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate                 bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate                   bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate                        bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                             bool           `json:"deletion_authorized_by_gate"`
	DevelopmentEvidenceOnly                              bool           `json:"development_evidence_only"`
	PlanningOnly                                         bool           `json:"planning_only"`
	ProductionScopeIncluded                              bool           `json:"production_scope_included"`
	Safety                                               SafetyBoundary `json:"safety"`
	RequestSHA256                                        string         `json:"request_sha256"`
}

// BuildOperationalCapacityRuntimeUseAuthorizationRequest reconstructs the exact
// Event163 execution-neutral commit and emits only a short-lived development
// request for fresh external runtime-use authorization. The inherited execution
// authorization is revalidated only at the Event163 commit time and is never
// reused as runtime-use authority. The request must follow the validated commit
// within a one-second freshness bound, but its freshness window may extend past
// the inherited authorization expiry because the request itself grants no
// operational authority. Independent authorization admission and a separate
// runtime-use gate remain mandatory.
func BuildOperationalCapacityRuntimeUseAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, executionCommitRaw []byte, requestedAtUnix int64) (OperationalCapacityRuntimeUseAuthorizationRequest, error) {
	commit, err := DecodeStrictJSONBytes[OperationalCapacityExecutionCommit](executionCommitRaw)
	if err != nil {
		return OperationalCapacityRuntimeUseAuthorizationRequest{}, fmt.Errorf("decode Event163 execution commit: %w", err)
	}
	if commit.SchemaVersion != OperationalCapacityExecutionCommitSchemaVersion || commit.Event != OperationalCapacityExecutionCommitEventNumber || commit.ParentEvent != OperationalCapacityExecutionCommitParentEvent {
		return OperationalCapacityRuntimeUseAuthorizationRequest{}, fmt.Errorf("unexpected Event163 execution commit identity")
	}
	if !validUpperSHA256(commit.CommitSHA256) || commit.CommitSHA256 != operationalCapacityExecutionCommitIdentity(commit) {
		return OperationalCapacityRuntimeUseAuthorizationRequest{}, fmt.Errorf("Event163 execution commit semantic identity is invalid")
	}
	if !commit.ExactEvent162PreflightReconstruction || !commit.AuthorizationWindowOpenAtCommit || !commit.ExactBoundedCapacityBinding || !commit.OperationalExecutionCommitRecorded || commit.OperationalCapacityUseAuthorizedByGate || commit.OperationalCapacityUsePerformedByGate || !commit.SeparateRuntimeOperationalUseGateRequired || commit.CapacityUsableForInstallation || commit.RuntimeCapacityClaimed || commit.ProductionCapacityAuthorized || commit.FilesystemObservationPerformedByGate || commit.FilesystemMutationAuthorizedByGate || commit.RuntimeActionAuthorizedByGate || commit.DeletionAuthorizedByGate || !commit.DevelopmentEvidenceOnly || !commit.PlanningOnly || commit.ProductionScopeIncluded || safetyBoundaryOpened(commit.Safety) {
		return OperationalCapacityRuntimeUseAuthorizationRequest{}, fmt.Errorf("Event163 execution commit boundary is invalid")
	}
	if commit.BoundedOperationalCapacityBytes == 0 || commit.CommitUnix <= 0 || commit.AuthorizationExpiresAtUnix < commit.CommitUnix || requestedAtUnix < commit.CommitUnix {
		return OperationalCapacityRuntimeUseAuthorizationRequest{}, fmt.Errorf("Event164 request timing or bounded capacity is invalid")
	}
	if commit.CommitUnix > math.MaxInt64-OperationalCapacityRuntimeUseAuthorizationRequestMaxCommitDelaySeconds || requestedAtUnix > commit.CommitUnix+OperationalCapacityRuntimeUseAuthorizationRequestMaxCommitDelaySeconds {
		return OperationalCapacityRuntimeUseAuthorizationRequest{}, fmt.Errorf("Event164 request is stale relative to the validated Event163 commit")
	}
	if requestedAtUnix > math.MaxInt64-OperationalCapacityRuntimeUseAuthorizationRequestTTLSeconds {
		return OperationalCapacityRuntimeUseAuthorizationRequest{}, fmt.Errorf("Event164 request expiry overflows")
	}
	requestExpiresAtUnix := requestedAtUnix + OperationalCapacityRuntimeUseAuthorizationRequestTTLSeconds

	expected, err := BuildOperationalCapacityExecutionCommit(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, commit.CommitUnix)
	if err != nil {
		return OperationalCapacityRuntimeUseAuthorizationRequest{}, fmt.Errorf("reconstruct exact Event163 execution commit: %w", err)
	}
	if expected.CommitSHA256 != commit.CommitSHA256 || expected.Event162PreflightSHA256 != commit.Event162PreflightSHA256 || expected.Event161AuthorizationAdmissionSHA256 != commit.Event161AuthorizationAdmissionSHA256 || expected.Event159PlanSHA256 != commit.Event159PlanSHA256 || expected.PlanningSubjectSHA256 != commit.PlanningSubjectSHA256 || expected.BoundedOperationalCapacityBytes != commit.BoundedOperationalCapacityBytes || expected.AuthorizationExpiresAtUnix != commit.AuthorizationExpiresAtUnix {
		return OperationalCapacityRuntimeUseAuthorizationRequest{}, fmt.Errorf("Event163 execution commit does not reconstruct from exact upstream evidence")
	}

	result := OperationalCapacityRuntimeUseAuthorizationRequest{
		SchemaVersion:                                        OperationalCapacityRuntimeUseAuthorizationRequestSchemaVersion,
		Event:                                                OperationalCapacityRuntimeUseAuthorizationRequestEventNumber,
		ParentEvent:                                          OperationalCapacityRuntimeUseAuthorizationRequestParentEvent,
		Event163ExecutionCommitDocumentSHA256:                upperSHA256Bytes(executionCommitRaw),
		Event163ExecutionCommitSHA256:                        commit.CommitSHA256,
		Event162PreflightSHA256:                              commit.Event162PreflightSHA256,
		Event161AuthorizationAdmissionSHA256:                 commit.Event161AuthorizationAdmissionSHA256,
		Event159PlanSHA256:                                   commit.Event159PlanSHA256,
		PlanningSubjectSHA256:                                commit.PlanningSubjectSHA256,
		BoundedOperationalCapacityBytes:                      commit.BoundedOperationalCapacityBytes,
		RequestedAtUnix:                                      requestedAtUnix,
		RequestExpiresAtUnix:                                 requestExpiresAtUnix,
		UpstreamAuthorizationExpiresAtUnix:                   commit.AuthorizationExpiresAtUnix,
		ExactEvent163ExecutionCommitReconstruction:           true,
		Event163CommitAuthorizationWindowValidated:           true,
		Event163CommitFreshAtRequestTime:                     true,
		ExactBoundedCapacityBinding:                          true,
		UpstreamExecutionAuthorizationReusedForRuntimeUse:    false,
		FreshExternalRuntimeUseAuthorizationRequired:         true,
		IndependentRuntimeUseAuthorizationReviewRequired:     true,
		SeparateRuntimeUseAuthorizationAdmissionGateRequired: true,
		SeparateRuntimeOperationalUseGateRequired:            true,
		OperationalCapacityUseAuthorizedByGate:               false,
		OperationalCapacityUsePerformedByGate:                false,
		CapacityUsableForInstallation:                        false,
		RuntimeCapacityClaimed:                               false,
		ProductionCapacityAuthorized:                         false,
		FilesystemObservationPerformedByGate:                 false,
		FilesystemMutationAuthorizedByGate:                   false,
		RuntimeActionAuthorizedByGate:                        false,
		DeletionAuthorizedByGate:                             false,
		DevelopmentEvidenceOnly:                              true,
		PlanningOnly:                                         true,
		ProductionScopeIncluded:                              false,
		Safety:                                               SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.RequestSHA256 = operationalCapacityRuntimeUseAuthorizationRequestIdentity(result)
	return result, nil
}

func operationalCapacityRuntimeUseAuthorizationRequestIdentity(value OperationalCapacityRuntimeUseAuthorizationRequest) string {
	copyValue := value
	copyValue.RequestSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
