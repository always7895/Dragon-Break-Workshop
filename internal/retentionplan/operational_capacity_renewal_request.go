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
	OperationalCapacityRenewalRequestSchemaVersion     = "modops.event152-operational-capacity-renewal-request.v1"
	OperationalCapacityRenewalRequestEventNumber       = 152
	OperationalCapacityRenewalRequestParentEventNumber = 151
	OperationalCapacityRenewalRequestMaxTTLSeconds     = int64(120)
)

type OperationalCapacityRenewalRequest struct {
	SchemaVersion                                  string         `json:"schema_version"`
	Event                                          int            `json:"event"`
	ParentEvent                                    int            `json:"parent_event"`
	Event151ClosureDocumentSHA256                  string         `json:"event151_closure_document_sha256"`
	Event151ClosureSHA256                          string         `json:"event151_closure_sha256"`
	AuthorizedOperationalCapacityBytes             uint64         `json:"authorized_operational_capacity_bytes"`
	PlanningSubjectSHA256                          string         `json:"planning_subject_sha256"`
	RequestUnix                                    int64          `json:"request_unix"`
	ExpiresUnix                                    int64          `json:"expires_unix"`
	ExactEvent151ClosureBinding                    bool           `json:"exact_event151_closure_binding"`
	FullAuthorizedCapacityPreserved                bool           `json:"full_authorized_capacity_preserved"`
	FreshExternalAuthorizationRequired             bool           `json:"fresh_external_authorization_required"`
	IndependentReviewRequired                      bool           `json:"independent_review_required"`
	ExplicitPolicyChangeRequiredBeforeOperationalUse bool         `json:"explicit_policy_change_required_before_operational_use"`
	RequestAdmissibleAsDevelopmentEvidence         bool           `json:"request_admissible_as_development_evidence"`
	OperationalCapacityUseAuthorized               bool           `json:"operational_capacity_use_authorized"`
	CapacityUsableForInstallation                  bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                         bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                   bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate           bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate             bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate                  bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                       bool           `json:"deletion_authorized_by_gate"`
	DevelopmentEvidenceOnly                        bool           `json:"development_evidence_only"`
	PlanningOnly                                   bool           `json:"planning_only"`
	ProductionScopeIncluded                        bool           `json:"production_scope_included"`
	Safety                                         SafetyBoundary `json:"safety"`
	RequestSHA256                                  string         `json:"request_sha256"`
}

// BuildOperationalCapacityRenewalRequest creates a short-lived development-only
// request for fresh external operational-capacity authorization. The exact
// independently validated Event151 closure is preserved as the sole capacity
// provenance. This gate does not renew authorization itself and never grants
// operational, installation, runtime, deletion, or filesystem authority.
func BuildOperationalCapacityRenewalRequest(closureRaw []byte, requestUnix, ttlSeconds int64) (OperationalCapacityRenewalRequest, error) {
	closure, err := DecodeStrictJSONBytes[OperationalCapacityDevelopmentClosure](closureRaw)
	if err != nil {
		return OperationalCapacityRenewalRequest{}, fmt.Errorf("decode Event151 operational-capacity development closure: %w", err)
	}
	if closure.SchemaVersion != OperationalCapacityDevelopmentClosureSchemaVersion || closure.Event != OperationalCapacityDevelopmentClosureEventNumber || closure.ParentEvent != OperationalCapacityDevelopmentClosureParentEventNumber {
		return OperationalCapacityRenewalRequest{}, fmt.Errorf("unexpected Event151 development-closure identity")
	}
	if !validUpperSHA256(closure.ClosureSHA256) || closure.ClosureSHA256 != operationalCapacityDevelopmentClosureIdentity(closure) {
		return OperationalCapacityRenewalRequest{}, fmt.Errorf("Event151 development-closure semantic identity is invalid")
	}
	if !validUpperSHA256(closure.Event148ApplicationDocumentSHA256) || !validUpperSHA256(closure.Event149RequestDocumentSHA256) || !validUpperSHA256(closure.Event150AuthorizationEvidenceDocumentSHA256) || !validUpperSHA256(closure.Event150AuthorizationAdmissionDocumentSHA256) || !validUpperSHA256(closure.Event150AuthorizationAdmissionSHA256) || !validUpperSHA256(closure.Event149RequestSHA256) || !validUpperSHA256(closure.Event148AdmissionSHA256) || !validUpperSHA256(closure.PlanningSubjectSHA256) {
		return OperationalCapacityRenewalRequest{}, fmt.Errorf("Event151 development-closure evidence bindings are invalid")
	}
	if closure.AuthorizedOperationalCapacityBytes == 0 || !closure.ExactAuthorizationAdmissionBinding || !closure.ExactAuthorizationChainReconstructed || !closure.FullAuthorizedCapacityPreserved || !closure.AuthorizationEvidenceAdmissibilityPreserved || !closure.OperationalCapacityDevelopmentChainClosed || closure.ExternalAuthorizationFreshnessExtended || !closure.FreshOperationalAuthorizationRequiredBeforeUse || closure.OperationalCapacityUseAuthorized || closure.CapacityUsableForInstallation || closure.RuntimeCapacityClaimed || closure.ProductionCapacityAuthorized || closure.FilesystemObservationPerformedByGate || closure.FilesystemMutationAuthorizedByGate || closure.RuntimeActionAuthorizedByGate || closure.DeletionAuthorizedByGate || !closure.ExplicitPolicyChangeRequired || !closure.SeparateOperationalCapacityUseGateRequired || !closure.DevelopmentEvidenceOnly || !closure.PlanningOnly || closure.ProductionScopeIncluded || safetyBoundaryOpened(closure.Safety) {
		return OperationalCapacityRenewalRequest{}, fmt.Errorf("Event151 development closure is incomplete or widened")
	}
	if closure.ClosureUnix <= 0 || requestUnix < closure.ClosureUnix {
		return OperationalCapacityRenewalRequest{}, fmt.Errorf("Event152 renewal request time is invalid")
	}
	if ttlSeconds <= 0 || ttlSeconds > OperationalCapacityRenewalRequestMaxTTLSeconds || requestUnix > math.MaxInt64-ttlSeconds {
		return OperationalCapacityRenewalRequest{}, fmt.Errorf("Event152 renewal request TTL is invalid")
	}

	result := OperationalCapacityRenewalRequest{
		SchemaVersion:                                    OperationalCapacityRenewalRequestSchemaVersion,
		Event:                                            OperationalCapacityRenewalRequestEventNumber,
		ParentEvent:                                      OperationalCapacityRenewalRequestParentEventNumber,
		Event151ClosureDocumentSHA256:                    upperSHA256Bytes(closureRaw),
		Event151ClosureSHA256:                            closure.ClosureSHA256,
		AuthorizedOperationalCapacityBytes:               closure.AuthorizedOperationalCapacityBytes,
		PlanningSubjectSHA256:                            closure.PlanningSubjectSHA256,
		RequestUnix:                                      requestUnix,
		ExpiresUnix:                                      requestUnix + ttlSeconds,
		ExactEvent151ClosureBinding:                      true,
		FullAuthorizedCapacityPreserved:                  true,
		FreshExternalAuthorizationRequired:               true,
		IndependentReviewRequired:                        true,
		ExplicitPolicyChangeRequiredBeforeOperationalUse: true,
		RequestAdmissibleAsDevelopmentEvidence:           true,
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
	result.RequestSHA256 = operationalCapacityRenewalRequestIdentity(result)
	return result, nil
}

func operationalCapacityRenewalRequestIdentity(request OperationalCapacityRenewalRequest) string {
	copyRequest := request
	copyRequest.RequestSHA256 = ""
	encoded, err := json.Marshal(copyRequest)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
