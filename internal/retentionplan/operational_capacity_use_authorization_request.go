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
	OperationalCapacityUseAuthorizationRequestSchemaVersion     = "modops.event157-operational-capacity-use-authorization-request.v1"
	OperationalCapacityUseAuthorizationRequestEventNumber       = 157
	OperationalCapacityUseAuthorizationRequestParentEventNumber = 156
	OperationalCapacityUseAuthorizationRequestMaxTTLSeconds     = int64(60)
	OperationalCapacityUseAuthorizationRequestedScope           = "FRESH_OPERATIONAL_CAPACITY_USE_AUTHORIZATION_FOR_SEPARATE_BOUNDED_GATE_ONLY"
)

type OperationalCapacityUseAuthorizationRequest struct {
	SchemaVersion                              string         `json:"schema_version"`
	Event                                      int            `json:"event"`
	ParentEvent                                int            `json:"parent_event"`
	Event156AdmissionDocumentSHA256           string         `json:"event156_admission_document_sha256"`
	Event156AdmissionSHA256                   string         `json:"event156_admission_sha256"`
	PolicyDecisionEvidenceDocumentSHA256      string         `json:"policy_decision_evidence_document_sha256"`
	PlanningSubjectSHA256                     string         `json:"planning_subject_sha256"`
	AuthorizedOperationalCapacityBytes        uint64         `json:"authorized_operational_capacity_bytes"`
	RequestUnix                               int64          `json:"request_unix"`
	ExpiresUnix                               int64          `json:"expires_unix"`
	RequestedAuthorizationScope               string         `json:"requested_authorization_scope"`
	ExactEvent156PolicyDecisionReconstruction bool           `json:"exact_event156_policy_decision_reconstruction"`
	PolicyDecisionFreshnessExtended           bool           `json:"policy_decision_freshness_extended"`
	FreshExternalAuthorizationRequired        bool           `json:"fresh_external_operational_use_authorization_required"`
	IndependentReviewRequired                 bool           `json:"independent_operational_authorization_review_required"`
	SeparateUseGateRequired                   bool           `json:"separate_operational_capacity_use_gate_required"`
	DevelopmentEvidenceOnly                   bool           `json:"development_evidence_only"`
	PlanningOnly                              bool           `json:"planning_only"`
	ProductionScopeIncluded                   bool           `json:"production_scope_included"`
	Safety                                    SafetyBoundary `json:"safety"`
	RequestSHA256                             string         `json:"request_sha256"`
}

func BuildOperationalCapacityUseAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw []byte, requestUnix, ttlSeconds int64) (OperationalCapacityUseAuthorizationRequest, error) {
	admission, err := DecodeStrictJSONBytes[OperationalCapacityPolicyDecisionAdmission](decisionAdmissionRaw)
	if err != nil {
		return OperationalCapacityUseAuthorizationRequest{}, fmt.Errorf("decode Event156 admission: %w", err)
	}
	if admission.SchemaVersion != OperationalCapacityPolicyDecisionAdmissionSchemaVersion || admission.Event != 156 || admission.ParentEvent != 155 || !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != operationalCapacityPolicyDecisionAdmissionIdentity(admission) {
		return OperationalCapacityUseAuthorizationRequest{}, fmt.Errorf("Event156 admission identity is invalid")
	}
	if !admission.ExternalPolicyDecisionEvidenceAdmissible || !admission.FutureBoundedGateEligibilityDecisionRecorded || !admission.FreshOperationalUseAuthorizationStillRequired || !admission.IndependentOperationalAuthorizationReview || !admission.SeparateOperationalCapacityUseGateRequired || admission.PolicyChangeAppliedByGate || admission.OperationalCapacityUseAuthorizedByGate || admission.CapacityUsableForInstallation || admission.RuntimeCapacityClaimed || admission.ProductionCapacityAuthorized || !admission.DevelopmentEvidenceOnly || !admission.PlanningOnly || admission.ProductionScopeIncluded || safetyBoundaryOpened(admission.Safety) {
		return OperationalCapacityUseAuthorizationRequest{}, fmt.Errorf("Event156 admission boundary is invalid")
	}
	expected, err := AdmitOperationalCapacityPolicyDecision(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, admission.AdmissionUnix)
	if err != nil {
		return OperationalCapacityUseAuthorizationRequest{}, fmt.Errorf("reconstruct Event156 admission: %w", err)
	}
	if expected.AdmissionSHA256 != admission.AdmissionSHA256 {
		return OperationalCapacityUseAuthorizationRequest{}, fmt.Errorf("Event156 admission does not reconstruct from exact upstream evidence")
	}
	evidence, err := DecodeStrictJSONBytes[OperationalCapacityPolicyDecisionEvidence](decisionEvidenceRaw)
	if err != nil || evidence.EvidenceSHA256 != operationalCapacityPolicyDecisionEvidenceIdentity(evidence) {
		return OperationalCapacityUseAuthorizationRequest{}, fmt.Errorf("Event156 decision evidence identity is invalid")
	}
	if requestUnix <= 0 || ttlSeconds <= 0 || ttlSeconds > OperationalCapacityUseAuthorizationRequestMaxTTLSeconds || requestUnix > math.MaxInt64-ttlSeconds {
		return OperationalCapacityUseAuthorizationRequest{}, fmt.Errorf("Event157 request time or TTL is invalid")
	}
	expiresUnix := requestUnix + ttlSeconds
	if requestUnix < admission.AdmissionUnix || requestUnix < evidence.DecidedAtUnix || expiresUnix > evidence.ExpiresAtUnix {
		return OperationalCapacityUseAuthorizationRequest{}, fmt.Errorf("Event157 request would extend Event156 decision freshness")
	}
	result := OperationalCapacityUseAuthorizationRequest{
		SchemaVersion:                              OperationalCapacityUseAuthorizationRequestSchemaVersion,
		Event:                                      OperationalCapacityUseAuthorizationRequestEventNumber,
		ParentEvent:                                OperationalCapacityUseAuthorizationRequestParentEventNumber,
		Event156AdmissionDocumentSHA256:           upperSHA256Bytes(decisionAdmissionRaw),
		Event156AdmissionSHA256:                   admission.AdmissionSHA256,
		PolicyDecisionEvidenceDocumentSHA256:      admission.PolicyDecisionEvidenceDocumentSHA256,
		PlanningSubjectSHA256:                     admission.PlanningSubjectSHA256,
		AuthorizedOperationalCapacityBytes:        admission.AuthorizedOperationalCapacityBytes,
		RequestUnix:                               requestUnix,
		ExpiresUnix:                               expiresUnix,
		RequestedAuthorizationScope:               OperationalCapacityUseAuthorizationRequestedScope,
		ExactEvent156PolicyDecisionReconstruction: true,
		PolicyDecisionFreshnessExtended:           false,
		FreshExternalAuthorizationRequired:        true,
		IndependentReviewRequired:                 true,
		SeparateUseGateRequired:                   true,
		DevelopmentEvidenceOnly:                   true,
		PlanningOnly:                              true,
		ProductionScopeIncluded:                   false,
		Safety:                                    SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.RequestSHA256 = operationalCapacityUseAuthorizationRequestIdentity(result)
	return result, nil
}

func operationalCapacityUseAuthorizationRequestIdentity(request OperationalCapacityUseAuthorizationRequest) string {
	copyRequest := request
	copyRequest.RequestSHA256 = ""
	encoded, err := json.Marshal(copyRequest)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
