package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"
)

const (
	RuntimeOperationalExecutionPolicyDecisionSchemaVersion = "modops.event171-runtime-operational-execution-policy-decision.v1"
	RuntimeOperationalExecutionPolicyDecisionEventNumber   = 171
	RuntimeOperationalExecutionPolicyDecisionParentEvent   = 170
	RuntimeOperationalExecutionPolicyDecisionOutcome       = "FUTURE_RUNTIME_OPERATIONAL_EXECUTION_GATE_ELIGIBILITY_APPROVED"
)

type RuntimeOperationalExecutionPolicyDecision struct {
	SchemaVersion                                            string         `json:"schema_version"`
	Event                                                    int            `json:"event"`
	ParentEvent                                              int            `json:"parent_event"`
	Event170ReviewDocumentSHA256                             string         `json:"event170_review_document_sha256"`
	Event170ReviewSHA256                                     string         `json:"event170_review_sha256"`
	Event169RequestSHA256                                    string         `json:"event169_request_sha256"`
	PlanningSubjectSHA256                                    string         `json:"planning_subject_sha256"`
	BoundedOperationalCapacityBytes                          uint64         `json:"bounded_operational_capacity_bytes"`
	DecisionUnix                                             int64          `json:"decision_unix"`
	RequestExpiresUnix                                       int64          `json:"request_expires_unix"`
	DecidedPolicyScope                                       string         `json:"decided_policy_scope"`
	DecisionOutcome                                          string         `json:"decision_outcome"`
	ExactEvent170ReviewBinding                               bool           `json:"exact_event170_review_binding"`
	RequestWindowOpenAtDecision                              bool           `json:"request_window_open_at_decision"`
	UpstreamAuthorizationFreshnessExtended                   bool           `json:"upstream_authorization_freshness_extended"`
	StandingEvent90DevelopmentOnlyPolicyApplied              bool           `json:"standing_event90_development_only_policy_applied"`
	PolicyChangeGrantedForFutureGateEligibility              bool           `json:"policy_change_granted_for_future_gate_eligibility"`
	FutureRuntimeOperationalExecutionGateEligibilityApproved bool           `json:"future_runtime_operational_execution_gate_eligibility_approved"`
	FreshRuntimeUseAuthorizationStillRequired                bool           `json:"fresh_runtime_use_authorization_still_required"`
	IndependentRuntimeUseAuthorizationReviewStillRequired    bool           `json:"independent_runtime_use_authorization_review_still_required"`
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
	DecisionSHA256                                           string         `json:"decision_sha256"`
}

// BuildRuntimeOperationalExecutionPolicyDecision records only the narrow policy
// decision needed to make a future, separately authorized runtime execution gate
// eligible for consideration. The decision itself remains development evidence;
// it neither refreshes upstream authorization nor grants runtime authority.
func BuildRuntimeOperationalExecutionPolicyDecision(reviewRaw []byte, decisionUnix int64) (RuntimeOperationalExecutionPolicyDecision, error) {
	review, err := DecodeStrictJSONBytes[RuntimeOperationalExecutionPolicyChangeReview](reviewRaw)
	if err != nil {
		return RuntimeOperationalExecutionPolicyDecision{}, fmt.Errorf("decode Event170 policy-change review: %w", err)
	}
	if review.SchemaVersion != RuntimeOperationalExecutionPolicyChangeReviewSchemaVersion || review.Event != RuntimeOperationalExecutionPolicyChangeReviewEventNumber || review.ParentEvent != RuntimeOperationalExecutionPolicyChangeReviewParentEvent {
		return RuntimeOperationalExecutionPolicyDecision{}, fmt.Errorf("unexpected Event170 policy-change review identity")
	}
	if !validUpperSHA256(review.ReviewSHA256) || review.ReviewSHA256 != runtimeOperationalExecutionPolicyChangeReviewIdentity(review) {
		return RuntimeOperationalExecutionPolicyDecision{}, fmt.Errorf("Event170 review semantic identity is invalid")
	}
	if !validUpperSHA256(review.Event169RequestDocumentSHA256) || !validUpperSHA256(review.Event169RequestSHA256) || !validUpperSHA256(review.PlanningSubjectSHA256) || review.BoundedOperationalCapacityBytes == 0 {
		return RuntimeOperationalExecutionPolicyDecision{}, fmt.Errorf("Event170 review bindings are incomplete")
	}
	if review.ReviewedPolicyScope != RuntimeOperationalExecutionPolicyRequestedScope || review.ReviewOutcome != RuntimeOperationalExecutionPolicyChangeReviewOutcome || !review.ExactEvent169RequestBinding || !review.RequestWindowOpenAtReview || review.UpstreamAuthorizationFreshnessExtended || !review.StandingEvent90DevelopmentOnlyPolicyApplied || !review.ReviewAdmissibleAsDevelopmentEvidence || !review.IndependentRuntimeExecutionPolicyDecisionStillNeeded || !review.FreshRuntimeUseAuthorizationStillRequired || !review.IndependentRuntimeUseAuthorizationReviewStillNeeded || !review.SeparateRuntimeOperationalExecutionGateRequired || review.PolicyChangeGrantedByReview || review.RuntimeOperationalExecutionAuthorized || review.RuntimeOperationalExecutionPerformed || review.OperationalCapacityConsumed || review.CapacityUsableForInstallation || review.RuntimeCapacityClaimed || review.ProductionCapacityAuthorized || review.FilesystemObservationPerformedByGate || review.FilesystemMutationAuthorizedByGate || review.RuntimeActionAuthorizedByGate || review.DeletionAuthorizedByGate || !review.DevelopmentEvidenceOnly || !review.PlanningOnly || review.ProductionScopeIncluded || safetyBoundaryOpened(review.Safety) {
		return RuntimeOperationalExecutionPolicyDecision{}, fmt.Errorf("Event170 review is incomplete or widened")
	}
	if decisionUnix < review.ReviewUnix || decisionUnix > review.RequestExpiresUnix {
		return RuntimeOperationalExecutionPolicyDecision{}, fmt.Errorf("Event171 decision is outside the reviewed Event169 request window")
	}

	result := RuntimeOperationalExecutionPolicyDecision{
		SchemaVersion:                               RuntimeOperationalExecutionPolicyDecisionSchemaVersion,
		Event:                                       RuntimeOperationalExecutionPolicyDecisionEventNumber,
		ParentEvent:                                 RuntimeOperationalExecutionPolicyDecisionParentEvent,
		Event170ReviewDocumentSHA256:                upperSHA256Bytes(reviewRaw),
		Event170ReviewSHA256:                        review.ReviewSHA256,
		Event169RequestSHA256:                       review.Event169RequestSHA256,
		PlanningSubjectSHA256:                       review.PlanningSubjectSHA256,
		BoundedOperationalCapacityBytes:             review.BoundedOperationalCapacityBytes,
		DecisionUnix:                                decisionUnix,
		RequestExpiresUnix:                          review.RequestExpiresUnix,
		DecidedPolicyScope:                          review.ReviewedPolicyScope,
		DecisionOutcome:                             RuntimeOperationalExecutionPolicyDecisionOutcome,
		ExactEvent170ReviewBinding:                  true,
		RequestWindowOpenAtDecision:                 true,
		UpstreamAuthorizationFreshnessExtended:      false,
		StandingEvent90DevelopmentOnlyPolicyApplied: true,
		PolicyChangeGrantedForFutureGateEligibility: true,
		FutureRuntimeOperationalExecutionGateEligibilityApproved: true,
		FreshRuntimeUseAuthorizationStillRequired:                true,
		IndependentRuntimeUseAuthorizationReviewStillRequired:    true,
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
	result.DecisionSHA256 = runtimeOperationalExecutionPolicyDecisionIdentity(result)
	return result, nil
}

func runtimeOperationalExecutionPolicyDecisionIdentity(value RuntimeOperationalExecutionPolicyDecision) string {
	copyValue := value
	copyValue.DecisionSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
