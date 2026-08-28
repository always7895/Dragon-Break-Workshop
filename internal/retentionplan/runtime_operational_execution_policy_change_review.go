package retentionplan

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"strings"
)

const (
	RuntimeOperationalExecutionPolicyChangeReviewSchemaVersion = "modops.event170-runtime-operational-execution-policy-change-review.v4"
	RuntimeOperationalExecutionPolicyChangeReviewEventNumber   = 170
	RuntimeOperationalExecutionPolicyChangeReviewParentEvent   = 169
	RuntimeOperationalExecutionPolicyChangeReviewOutcome       = "REQUEST_ADMISSIBLE_FOR_INDEPENDENT_POLICY_DECISION"
)

// RuntimeOperationalExecutionPolicyChangeReview is evidence only. It cannot
// grant a policy change, runtime operation, capacity use, filesystem action, or
// production authority.
type RuntimeOperationalExecutionPolicyChangeReview struct {
	SchemaVersion                                        string         `json:"schema_version"`
	Event                                                int            `json:"event"`
	ParentEvent                                          int            `json:"parent_event"`
	Event169RequestDocumentSHA256                        string         `json:"event169_request_document_sha256"`
	Event169RequestSHA256                                string         `json:"event169_request_sha256"`
	PlanningSubjectSHA256                                string         `json:"planning_subject_sha256"`
	BoundedOperationalCapacityBytes                      uint64         `json:"bounded_operational_capacity_bytes"`
	ReviewUnix                                           int64          `json:"review_unix"`
	RequestExpiresUnix                                   int64          `json:"request_expires_unix"`
	ReviewedPolicyScope                                  string         `json:"reviewed_policy_scope"`
	ReviewOutcome                                        string         `json:"review_outcome"`
	ExactEvent169RequestBinding                          bool           `json:"exact_event169_request_binding"`
	RequestWindowOpenAtReview                            bool           `json:"request_window_open_at_review"`
	UpstreamAuthorizationFreshnessExtended               bool           `json:"upstream_authorization_freshness_extended"`
	StandingEvent90DevelopmentOnlyPolicyApplied          bool           `json:"standing_event90_development_only_policy_applied"`
	ReviewAdmissibleAsDevelopmentEvidence                bool           `json:"review_admissible_as_development_evidence"`
	IndependentRuntimeExecutionPolicyDecisionStillNeeded bool           `json:"independent_runtime_execution_policy_decision_still_required"`
	FreshRuntimeUseAuthorizationStillRequired            bool           `json:"fresh_runtime_use_authorization_still_required"`
	IndependentRuntimeUseAuthorizationReviewStillNeeded  bool           `json:"independent_runtime_use_authorization_review_still_required"`
	SeparateRuntimeOperationalExecutionGateRequired      bool           `json:"separate_runtime_operational_execution_gate_required"`
	PolicyChangeGrantedByReview                          bool           `json:"policy_change_granted_by_review"`
	RuntimeOperationalExecutionAuthorized                bool           `json:"runtime_operational_execution_authorized"`
	RuntimeOperationalExecutionPerformed                 bool           `json:"runtime_operational_execution_performed"`
	OperationalCapacityConsumed                          bool           `json:"operational_capacity_consumed"`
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
	ReviewSHA256                                         string         `json:"review_sha256"`
}

// BuildRuntimeOperationalExecutionPolicyChangeReview accepts an exact canonical,
// already trusted-clock-admitted Event169 request. Construction of the request
// and its admission are deliberately distinct from this review.
func BuildRuntimeOperationalExecutionPolicyChangeReview(requestRaw []byte, reviewUnix int64) (RuntimeOperationalExecutionPolicyChangeReview, error) {
	request, err := DecodeStrictJSONBytes[RuntimeOperationalExecutionPolicyChangeRequest](requestRaw)
	if err != nil {
		return RuntimeOperationalExecutionPolicyChangeReview{}, fmt.Errorf("strict Event169 request decode: %w", err)
	}
	canonical, err := json.Marshal(request)
	if err != nil || !bytes.Equal(requestRaw, canonical) {
		return RuntimeOperationalExecutionPolicyChangeReview{}, errors.New("Event169 request must be one exact canonical JSON document")
	}
	if !validEvent170ReviewRequest(request) {
		return RuntimeOperationalExecutionPolicyChangeReview{}, errors.New("Event169 request has invalid admission, binding, or authority semantics")
	}
	if reviewUnix <= 0 || reviewUnix < request.RequestUnix || reviewUnix >= request.ExpiresUnix {
		return RuntimeOperationalExecutionPolicyChangeReview{}, errors.New("review is outside the admitted Event169 request window")
	}
	review := RuntimeOperationalExecutionPolicyChangeReview{
		SchemaVersion: RuntimeOperationalExecutionPolicyChangeReviewSchemaVersion, Event: RuntimeOperationalExecutionPolicyChangeReviewEventNumber, ParentEvent: RuntimeOperationalExecutionPolicyChangeReviewParentEvent,
		Event169RequestDocumentSHA256: upperSHA256Bytes(requestRaw), Event169RequestSHA256: request.RequestSHA256, PlanningSubjectSHA256: request.PlanningSubjectSHA256,
		BoundedOperationalCapacityBytes: request.BoundedOperationalCapacityBytes, ReviewUnix: reviewUnix, RequestExpiresUnix: request.ExpiresUnix, ReviewedPolicyScope: request.RequestedPolicyScope,
		ReviewOutcome: RuntimeOperationalExecutionPolicyChangeReviewOutcome, ExactEvent169RequestBinding: true, RequestWindowOpenAtReview: true,
		StandingEvent90DevelopmentOnlyPolicyApplied: true, ReviewAdmissibleAsDevelopmentEvidence: true,
		IndependentRuntimeExecutionPolicyDecisionStillNeeded: true, FreshRuntimeUseAuthorizationStillRequired: true,
		IndependentRuntimeUseAuthorizationReviewStillNeeded: true, SeparateRuntimeOperationalExecutionGateRequired: true,
		DevelopmentEvidenceOnly: true, PlanningOnly: true, Safety: SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	review.ReviewSHA256 = runtimeOperationalExecutionPolicyChangeReviewIdentity(review)
	return review, nil
}

func validEvent170ReviewRequest(request RuntimeOperationalExecutionPolicyChangeRequest) bool {
	if request.SchemaVersion != RuntimeOperationalExecutionPolicyChangeRequestSchemaVersion || request.Event != 169 || request.ParentEvent != 168 || request.RequestSHA256 != runtimeOperationalExecutionPolicyChangeRequestIdentity(request) {
		return false
	}
	if request.Event168BlockadeDocumentSHA256 != event168CanonicalReceiptSHA256 || request.Event168BlockadeSHA256 != "C327A18C5F4F71D9EB8D77AA21272794FEE9A6D17D5364752AA94773D32B8768" || request.PlanningSubjectSHA256 != "A56D5EE05BA4428B936B97D8578F0339CF6032E38D6F6B2F3F81930B433676BE" || request.BoundedOperationalCapacityBytes != 1 || request.RequestUnix <= 0 || request.ExpiresUnix <= request.RequestUnix || request.ExpiresUnix-request.RequestUnix > RuntimeOperationalExecutionPolicyChangeRequestMaxTTLSeconds {
		return false
	}
	return request.RequestedPolicyScope == RuntimeOperationalExecutionPolicyRequestedScope && request.ExactEvent168BlockadeBinding && !request.UpstreamAuthorizationFreshnessExtended && request.StandingEvent90DevelopmentOnlyPolicyApplied && request.ExplicitRuntimeExecutionPolicyDecisionRequired && request.FreshRuntimeUseAuthorizationStillRequired && request.IndependentRuntimeExecutionPolicyDecisionRequired && request.IndependentRuntimeUseAuthorizationReviewRequired && request.SeparateRuntimeOperationalExecutionGateRequired && request.RequestAdmissibleAsDevelopmentEvidence && !request.PolicyChangeGrantedByGate && !request.RuntimeOperationalExecutionAuthorized && !request.RuntimeOperationalExecutionPerformed && !request.OperationalCapacityConsumed && !request.CapacityUsableForInstallation && !request.RuntimeCapacityClaimed && !request.ProductionCapacityAuthorized && !request.FilesystemObservationPerformedByGate && !request.FilesystemMutationAuthorizedByGate && !request.RuntimeActionAuthorizedByGate && !request.DeletionAuthorizedByGate && request.DevelopmentEvidenceOnly && request.PlanningOnly && !request.ProductionScopeIncluded && !safetyBoundaryOpened(request.Safety)
}

func runtimeOperationalExecutionPolicyChangeReviewIdentity(value RuntimeOperationalExecutionPolicyChangeReview) string {
	value.ReviewSHA256 = ""
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
