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
	OperationalCapacityPolicyChangeRequestSchemaVersion     = "modops.event155-operational-capacity-policy-change-request.v1"
	OperationalCapacityPolicyChangeRequestEventNumber       = 155
	OperationalCapacityPolicyChangeRequestParentEventNumber = 154
	OperationalCapacityPolicyChangeRequestMaxTTLSeconds     = int64(120)
	OperationalCapacityPolicyChangeRequestedScope           = "FUTURE_BOUNDED_OPERATIONAL_CAPACITY_USE_GATE_ELIGIBILITY_ONLY"
)

type OperationalCapacityPolicyChangeRequest struct {
	SchemaVersion                                   string         `json:"schema_version"`
	Event                                           int            `json:"event"`
	ParentEvent                                     int            `json:"parent_event"`
	Event154BlockadeDocumentSHA256                  string         `json:"event154_blockade_document_sha256"`
	Event154BlockadeSHA256                          string         `json:"event154_blockade_sha256"`
	PlanningSubjectSHA256                           string         `json:"planning_subject_sha256"`
	AuthorizedOperationalCapacityBytes              uint64         `json:"authorized_operational_capacity_bytes"`
	RequestUnix                                     int64          `json:"request_unix"`
	ExpiresUnix                                     int64          `json:"expires_unix"`
	RequestedPolicyScope                            string         `json:"requested_policy_scope"`
	ExactEvent154BlockadeBinding                    bool           `json:"exact_event154_blockade_binding"`
	UpstreamAuthorizationFreshnessExtended          bool           `json:"upstream_authorization_freshness_extended"`
	ExplicitPolicyDecisionRequired                  bool           `json:"explicit_policy_decision_required"`
	FreshOperationalUseAuthorizationStillRequired  bool           `json:"fresh_operational_use_authorization_still_required"`
	IndependentPolicyDecisionRequired               bool           `json:"independent_policy_decision_required"`
	IndependentOperationalAuthorizationReviewNeeded bool           `json:"independent_operational_authorization_review_required"`
	SeparateOperationalCapacityUseGateRequired      bool           `json:"separate_operational_capacity_use_gate_required"`
	RequestAdmissibleAsDevelopmentEvidence          bool           `json:"request_admissible_as_development_evidence"`
	PolicyChangeGrantedByGate                       bool           `json:"policy_change_granted_by_gate"`
	OperationalCapacityUseAuthorized                bool           `json:"operational_capacity_use_authorized"`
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
	RequestSHA256                                   string         `json:"request_sha256"`
}

// BuildOperationalCapacityPolicyChangeRequest emits only a short-lived request
// for an independent policy decision. It preserves the exact Event154 blockade
// evidence and never converts that evidence into operational, installation,
// runtime, filesystem, deletion, or production authority.
func BuildOperationalCapacityPolicyChangeRequest(blockadeRaw []byte, requestUnix, ttlSeconds int64) (OperationalCapacityPolicyChangeRequest, error) {
	blockade, err := DecodeStrictJSONBytes[OperationalCapacityUseBlockade](blockadeRaw)
	if err != nil {
		return OperationalCapacityPolicyChangeRequest{}, fmt.Errorf("decode Event154 operational-capacity use blockade: %w", err)
	}
	if blockade.SchemaVersion != OperationalCapacityUseBlockadeSchemaVersion ||
		blockade.Event != OperationalCapacityUseBlockadeEventNumber ||
		blockade.ParentEvent != OperationalCapacityUseBlockadeParentEventNumber {
		return OperationalCapacityPolicyChangeRequest{}, fmt.Errorf("unexpected Event154 operational-capacity use blockade identity")
	}
	if !validUpperSHA256(blockade.BlockadeSHA256) || blockade.BlockadeSHA256 != operationalCapacityUseBlockadeIdentity(blockade) {
		return OperationalCapacityPolicyChangeRequest{}, fmt.Errorf("Event154 operational-capacity use blockade semantic identity is invalid")
	}
	if !validUpperSHA256(blockade.Event153AdmissionDocumentSHA256) ||
		!validUpperSHA256(blockade.Event153AdmissionSHA256) ||
		!validUpperSHA256(blockade.PlanningSubjectSHA256) ||
		blockade.AuthorizedOperationalCapacityBytes == 0 {
		return OperationalCapacityPolicyChangeRequest{}, fmt.Errorf("Event154 operational-capacity use blockade bindings are incomplete")
	}
	if !blockade.UpstreamAuthorizationEvidenceAdmissible ||
		blockade.UpstreamAuthorizationFreshnessExtended ||
		!blockade.ExplicitPolicyChangeStillRequired ||
		!blockade.FreshOperationalUseAuthorizationRequired ||
		!blockade.SeparateOperationalCapacityUseGateRequired ||
		blockade.OperationalCapacityUseAuthorized ||
		blockade.CapacityUsableForInstallation ||
		blockade.RuntimeCapacityClaimed ||
		blockade.ProductionCapacityAuthorized ||
		blockade.FilesystemObservationPerformedByGate ||
		blockade.FilesystemMutationAuthorizedByGate ||
		blockade.RuntimeActionAuthorizedByGate ||
		blockade.DeletionAuthorizedByGate ||
		!blockade.DevelopmentEvidenceOnly ||
		!blockade.PlanningOnly ||
		blockade.ProductionScopeIncluded ||
		safetyBoundaryOpened(blockade.Safety) {
		return OperationalCapacityPolicyChangeRequest{}, fmt.Errorf("Event154 operational-capacity use blockade is incomplete or widened")
	}
	if requestUnix <= 0 || ttlSeconds <= 0 || ttlSeconds > OperationalCapacityPolicyChangeRequestMaxTTLSeconds || requestUnix > math.MaxInt64-ttlSeconds {
		return OperationalCapacityPolicyChangeRequest{}, fmt.Errorf("Event155 policy-change request time or TTL is invalid")
	}

	result := OperationalCapacityPolicyChangeRequest{
		SchemaVersion:                                    OperationalCapacityPolicyChangeRequestSchemaVersion,
		Event:                                            OperationalCapacityPolicyChangeRequestEventNumber,
		ParentEvent:                                      OperationalCapacityPolicyChangeRequestParentEventNumber,
		Event154BlockadeDocumentSHA256:                   upperSHA256Bytes(blockadeRaw),
		Event154BlockadeSHA256:                           blockade.BlockadeSHA256,
		PlanningSubjectSHA256:                            blockade.PlanningSubjectSHA256,
		AuthorizedOperationalCapacityBytes:               blockade.AuthorizedOperationalCapacityBytes,
		RequestUnix:                                      requestUnix,
		ExpiresUnix:                                      requestUnix + ttlSeconds,
		RequestedPolicyScope:                             OperationalCapacityPolicyChangeRequestedScope,
		ExactEvent154BlockadeBinding:                     true,
		UpstreamAuthorizationFreshnessExtended:           false,
		ExplicitPolicyDecisionRequired:                   true,
		FreshOperationalUseAuthorizationStillRequired:   true,
		IndependentPolicyDecisionRequired:                true,
		IndependentOperationalAuthorizationReviewNeeded: true,
		SeparateOperationalCapacityUseGateRequired:       true,
		RequestAdmissibleAsDevelopmentEvidence:           true,
		PolicyChangeGrantedByGate:                        false,
		OperationalCapacityUseAuthorized:                 false,
		CapacityUsableForInstallation:                    false,
		RuntimeCapacityClaimed:                           false,
		ProductionCapacityAuthorized:                     false,
		FilesystemObservationPerformedByGate:             false,
		FilesystemMutationAuthorizedByGate:               false,
		RuntimeActionAuthorizedByGate:                    false,
		DeletionAuthorizedByGate:                         false,
		DevelopmentEvidenceOnly:                          true,
		PlanningOnly:                                     true,
		ProductionScopeIncluded:                          false,
		Safety:                                           SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.RequestSHA256 = operationalCapacityPolicyChangeRequestIdentity(result)
	return result, nil
}

func operationalCapacityPolicyChangeRequestIdentity(request OperationalCapacityPolicyChangeRequest) string {
	copyRequest := request
	copyRequest.RequestSHA256 = ""
	encoded, err := json.Marshal(copyRequest)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
