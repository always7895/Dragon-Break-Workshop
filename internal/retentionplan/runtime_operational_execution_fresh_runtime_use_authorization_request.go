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
	RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestSchemaVersion = "modops.event172-runtime-operational-execution-fresh-runtime-use-authorization-request.v1"
	RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestEventNumber   = 172
	RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestParentEvent   = 171
	RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestMaxTTLSeconds = int64(120)
)

type RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest struct {
	SchemaVersion                                            string         `json:"schema_version"`
	Event                                                    int            `json:"event"`
	ParentEvent                                              int            `json:"parent_event"`
	Event171PolicyDecisionDocumentSHA256                     string         `json:"event171_policy_decision_document_sha256"`
	Event171PolicyDecisionSHA256                             string         `json:"event171_policy_decision_sha256"`
	Event170ReviewSHA256                                     string         `json:"event170_review_sha256"`
	Event169PolicyChangeRequestSHA256                        string         `json:"event169_policy_change_request_sha256"`
	PlanningSubjectSHA256                                    string         `json:"planning_subject_sha256"`
	BoundedOperationalCapacityBytes                          uint64         `json:"bounded_operational_capacity_bytes"`
	DecisionUnix                                             int64          `json:"decision_unix"`
	RequestedAtUnix                                          int64          `json:"requested_at_unix"`
	RequestExpiresAtUnix                                     int64          `json:"request_expires_at_unix"`
	DecidedPolicyScope                                       string         `json:"decided_policy_scope"`
	DecisionOutcome                                          string         `json:"decision_outcome"`
	ExactEvent170ReviewReconstruction                        bool           `json:"exact_event170_review_reconstruction"`
	ExactEvent171PolicyDecisionReconstruction                bool           `json:"exact_event171_policy_decision_reconstruction"`
	FutureRuntimeOperationalExecutionGateEligibilityApproved bool           `json:"future_runtime_operational_execution_gate_eligibility_approved"`
	UpstreamRuntimeUseAuthorizationReused                    bool           `json:"upstream_runtime_use_authorization_reused"`
	FreshExternalRuntimeUseAuthorizationRequired             bool           `json:"fresh_external_runtime_use_authorization_required"`
	IndependentRuntimeUseAuthorizationReviewRequired         bool           `json:"independent_runtime_use_authorization_review_required"`
	SeparateRuntimeUseAuthorizationAdmissionGateRequired     bool           `json:"separate_runtime_use_authorization_admission_gate_required"`
	SeparateRuntimeOperationalExecutionGateRequired          bool           `json:"separate_runtime_operational_execution_gate_required"`
	RuntimeOperationalExecutionAuthorized                    bool           `json:"runtime_operational_execution_authorized"`
	RuntimeOperationalExecutionPerformed                     bool           `json:"runtime_operational_execution_performed"`
	OperationalCapacityConsumed                              bool           `json:"operational_capacity_consumed"`
	CapacityUsableForInstallation                            bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                                   bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                             bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate                     bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate                       bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate                            bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                                 bool           `json:"deletion_authorized_by_gate"`
	DevelopmentEvidenceOnly                                  bool           `json:"development_evidence_only"`
	PlanningOnly                                             bool           `json:"planning_only"`
	ProductionScopeIncluded                                  bool           `json:"production_scope_included"`
	Safety                                                   SafetyBoundary `json:"safety"`
	RequestSHA256                                            string         `json:"request_sha256"`
}

// BuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest emits only
// a short-lived development-evidence request for fresh external runtime-use
// authorization after Event171 approved future gate eligibility. It reconstructs
// Events170-171 from the exact supplied lineage and never reuses prior runtime-use
// authorization or converts policy eligibility into runtime operational authority.
func BuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest(policyChangeRequestRaw, reviewRaw, decisionRaw []byte, requestedAtUnix, ttlSeconds int64) (RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest, error) {
	decision, err := DecodeStrictJSONBytes[RuntimeOperationalExecutionPolicyDecision](decisionRaw)
	if err != nil {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest{}, fmt.Errorf("decode Event171 policy decision: %w", err)
	}
	if decision.SchemaVersion != RuntimeOperationalExecutionPolicyDecisionSchemaVersion || decision.Event != RuntimeOperationalExecutionPolicyDecisionEventNumber || decision.ParentEvent != RuntimeOperationalExecutionPolicyDecisionParentEvent {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest{}, fmt.Errorf("unexpected Event171 policy decision identity")
	}
	if !validUpperSHA256(decision.DecisionSHA256) || decision.DecisionSHA256 != runtimeOperationalExecutionPolicyDecisionIdentity(decision) {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest{}, fmt.Errorf("Event171 policy decision semantic identity is invalid")
	}
	if !validUpperSHA256(decision.Event170ReviewDocumentSHA256) || !validUpperSHA256(decision.Event170ReviewSHA256) || !validUpperSHA256(decision.Event169RequestSHA256) || !validUpperSHA256(decision.PlanningSubjectSHA256) || decision.BoundedOperationalCapacityBytes == 0 {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest{}, fmt.Errorf("Event171 policy decision bindings are incomplete")
	}
	if decision.DecidedPolicyScope != RuntimeOperationalExecutionPolicyRequestedScope || decision.DecisionOutcome != RuntimeOperationalExecutionPolicyDecisionOutcome || !decision.ExactEvent170ReviewBinding || !decision.RequestWindowOpenAtDecision || decision.UpstreamAuthorizationFreshnessExtended || !decision.StandingEvent90DevelopmentOnlyPolicyApplied || !decision.PolicyChangeGrantedForFutureGateEligibility || !decision.FutureRuntimeOperationalExecutionGateEligibilityApproved || !decision.FreshRuntimeUseAuthorizationStillRequired || !decision.IndependentRuntimeUseAuthorizationReviewStillRequired || !decision.SeparateRuntimeOperationalExecutionGateRequired || decision.RuntimeOperationalExecutionAuthorized || decision.RuntimeOperationalExecutionPerformed || decision.OperationalCapacityConsumed || decision.CapacityUsableForInstallation || decision.RuntimeCapacityClaimed || decision.ProductionCapacityAuthorized || decision.FilesystemObservationPerformedByGate || decision.FilesystemMutationAuthorizedByGate || decision.RuntimeActionAuthorizedByGate || decision.DeletionAuthorizedByGate || !decision.DevelopmentEvidenceOnly || !decision.PlanningOnly || decision.ProductionScopeIncluded || safetyBoundaryOpened(decision.Safety) {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest{}, fmt.Errorf("Event171 policy decision is incomplete or widened")
	}
	if requestedAtUnix < decision.DecisionUnix || ttlSeconds <= 0 || ttlSeconds > RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestMaxTTLSeconds || requestedAtUnix > math.MaxInt64-ttlSeconds {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest{}, fmt.Errorf("Event172 request time or TTL is invalid")
	}

	review, err := DecodeStrictJSONBytes[RuntimeOperationalExecutionPolicyChangeReview](reviewRaw)
	if err != nil {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest{}, fmt.Errorf("decode Event170 review: %w", err)
	}
	expectedReview, err := BuildRuntimeOperationalExecutionPolicyChangeReview(policyChangeRequestRaw, review.ReviewUnix)
	if err != nil {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest{}, fmt.Errorf("reconstruct exact Event170 review: %w", err)
	}
	if expectedReview.ReviewSHA256 != review.ReviewSHA256 || upperSHA256Bytes(reviewRaw) != decision.Event170ReviewDocumentSHA256 || review.ReviewSHA256 != decision.Event170ReviewSHA256 || review.Event169RequestSHA256 != decision.Event169RequestSHA256 || review.PlanningSubjectSHA256 != decision.PlanningSubjectSHA256 || review.BoundedOperationalCapacityBytes != decision.BoundedOperationalCapacityBytes {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest{}, fmt.Errorf("Event170 review does not reconstruct or bind exactly to Event171")
	}

	expectedDecision, err := BuildRuntimeOperationalExecutionPolicyDecision(reviewRaw, decision.DecisionUnix)
	if err != nil {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest{}, fmt.Errorf("reconstruct exact Event171 policy decision: %w", err)
	}
	if expectedDecision.DecisionSHA256 != decision.DecisionSHA256 || expectedDecision.Event170ReviewSHA256 != decision.Event170ReviewSHA256 || expectedDecision.Event169RequestSHA256 != decision.Event169RequestSHA256 || expectedDecision.PlanningSubjectSHA256 != decision.PlanningSubjectSHA256 || expectedDecision.BoundedOperationalCapacityBytes != decision.BoundedOperationalCapacityBytes || expectedDecision.DecidedPolicyScope != decision.DecidedPolicyScope || expectedDecision.DecisionOutcome != decision.DecisionOutcome {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest{}, fmt.Errorf("Event171 policy decision does not reconstruct from exact Event170 review")
	}

	result := RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest{
		SchemaVersion:                             RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestSchemaVersion,
		Event:                                     RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestEventNumber,
		ParentEvent:                               RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestParentEvent,
		Event171PolicyDecisionDocumentSHA256:      upperSHA256Bytes(decisionRaw),
		Event171PolicyDecisionSHA256:              decision.DecisionSHA256,
		Event170ReviewSHA256:                      decision.Event170ReviewSHA256,
		Event169PolicyChangeRequestSHA256:         decision.Event169RequestSHA256,
		PlanningSubjectSHA256:                     decision.PlanningSubjectSHA256,
		BoundedOperationalCapacityBytes:           decision.BoundedOperationalCapacityBytes,
		DecisionUnix:                              decision.DecisionUnix,
		RequestedAtUnix:                           requestedAtUnix,
		RequestExpiresAtUnix:                      requestedAtUnix + ttlSeconds,
		DecidedPolicyScope:                        decision.DecidedPolicyScope,
		DecisionOutcome:                           decision.DecisionOutcome,
		ExactEvent170ReviewReconstruction:         true,
		ExactEvent171PolicyDecisionReconstruction: true,
		FutureRuntimeOperationalExecutionGateEligibilityApproved: true,
		UpstreamRuntimeUseAuthorizationReused:                    false,
		FreshExternalRuntimeUseAuthorizationRequired:             true,
		IndependentRuntimeUseAuthorizationReviewRequired:         true,
		SeparateRuntimeUseAuthorizationAdmissionGateRequired:     true,
		SeparateRuntimeOperationalExecutionGateRequired:          true,
		RuntimeOperationalExecutionAuthorized:                    false,
		RuntimeOperationalExecutionPerformed:                     false,
		OperationalCapacityConsumed:                              false,
		CapacityUsableForInstallation:                            false,
		RuntimeCapacityClaimed:                                   false,
		ProductionCapacityAuthorized:                             false,
		FilesystemObservationPerformedByGate:                     false,
		FilesystemMutationAuthorizedByGate:                       false,
		RuntimeActionAuthorizedByGate:                            false,
		DeletionAuthorizedByGate:                                 false,
		DevelopmentEvidenceOnly:                                  true,
		PlanningOnly:                                             true,
		ProductionScopeIncluded:                                  false,
		Safety:                                                   SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.RequestSHA256 = runtimeOperationalExecutionFreshRuntimeUseAuthorizationRequestIdentity(result)
	return result, nil
}

func runtimeOperationalExecutionFreshRuntimeUseAuthorizationRequestIdentity(value RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest) string {
	copyValue := value
	copyValue.RequestSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
