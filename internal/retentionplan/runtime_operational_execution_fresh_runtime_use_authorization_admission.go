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
	RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidenceSchemaVersion  = "modops.event173-runtime-operational-execution-fresh-runtime-use-authorization-evidence.v1"
	RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmissionSchemaVersion = "modops.event173-runtime-operational-execution-fresh-runtime-use-authorization-admission.v1"
	RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEventNumber            = 173
	RuntimeOperationalExecutionFreshRuntimeUseAuthorizationParentEvent            = 172
	RuntimeOperationalExecutionFreshRuntimeUseAuthorizationBoundedScope           = "RUNTIME_OPERATIONAL_EXECUTION_ELIGIBILITY_WITHIN_SEPARATE_EXECUTION_GATE_ONLY"
)

type RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence struct {
	SchemaVersion                                               string         `json:"schema_version"`
	Event                                                       int            `json:"event"`
	ParentEvent                                                 int            `json:"parent_event"`
	Event172RequestDocumentSHA256                               string         `json:"event172_request_document_sha256"`
	Event172RequestSHA256                                       string         `json:"event172_request_sha256"`
	Event171PolicyDecisionSHA256                                string         `json:"event171_policy_decision_sha256"`
	Event170ReviewSHA256                                        string         `json:"event170_review_sha256"`
	Event169PolicyChangeRequestSHA256                           string         `json:"event169_policy_change_request_sha256"`
	PlanningSubjectSHA256                                       string         `json:"planning_subject_sha256"`
	AuthorizedOperationalCapacityBytes                          uint64         `json:"authorized_operational_capacity_bytes"`
	AuthorizationAuthorityID                                    string         `json:"authorization_authority_id"`
	ReviewerID                                                  string         `json:"reviewer_id"`
	AuthorizedAtUnix                                            int64          `json:"authorized_at_unix"`
	ExpiresAtUnix                                               int64          `json:"expires_at_unix"`
	AuthorizationScope                                          string         `json:"authorization_scope"`
	Synthetic                                                   bool           `json:"synthetic"`
	Revoked                                                     bool           `json:"revoked"`
	ReviewComplete                                              bool           `json:"review_complete"`
	ExactEvent172RequestBinding                                 bool           `json:"exact_event172_request_binding"`
	FullBoundedCapacityAuthorization                            bool           `json:"full_bounded_capacity_authorization"`
	RuntimeOperationalExecutionEligibilityAsDevelopmentEvidence bool           `json:"runtime_operational_execution_eligibility_as_development_evidence"`
	DirectRuntimeOperationalExecutionAuthorized                 bool           `json:"direct_runtime_operational_execution_authorized"`
	AuthorizationDecisionSHA256                                 string         `json:"authorization_decision_sha256"`
	IndependentReviewSHA256                                     string         `json:"independent_review_sha256"`
	SeparateRuntimeOperationalExecutionGateRequired             bool           `json:"separate_runtime_operational_execution_gate_required"`
	DevelopmentEvidenceOnly                                     bool           `json:"development_evidence_only"`
	CapacityUsableForInstallation                               bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                                      bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                                bool           `json:"production_capacity_authorized"`
	FilesystemObservationAuthorized                             bool           `json:"filesystem_observation_authorized"`
	FilesystemMutationAuthorized                                bool           `json:"filesystem_mutation_authorized"`
	RuntimeActionAuthorized                                     bool           `json:"runtime_action_authorized"`
	DeletionAuthorized                                          bool           `json:"deletion_authorized"`
	ProductionScopeIncluded                                     bool           `json:"production_scope_included"`
	Safety                                                      SafetyBoundary `json:"safety"`
	EvidenceSHA256                                              string         `json:"evidence_sha256"`
}

type RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission struct {
	SchemaVersion                                     string         `json:"schema_version"`
	Event                                             int            `json:"event"`
	ParentEvent                                       int            `json:"parent_event"`
	Event172RequestDocumentSHA256                     string         `json:"event172_request_document_sha256"`
	Event172RequestSHA256                             string         `json:"event172_request_sha256"`
	Event171PolicyDecisionSHA256                      string         `json:"event171_policy_decision_sha256"`
	Event170ReviewSHA256                              string         `json:"event170_review_sha256"`
	Event169PolicyChangeRequestSHA256                 string         `json:"event169_policy_change_request_sha256"`
	PlanningSubjectSHA256                             string         `json:"planning_subject_sha256"`
	AuthorizationEvidenceDocumentSHA256               string         `json:"authorization_evidence_document_sha256"`
	AuthorizationDecisionSHA256                       string         `json:"authorization_decision_sha256"`
	IndependentReviewSHA256                           string         `json:"independent_review_sha256"`
	AuthorizationAuthorityID                          string         `json:"authorization_authority_id"`
	ReviewerID                                        string         `json:"reviewer_id"`
	AuthorizedOperationalCapacityBytes                uint64         `json:"authorized_operational_capacity_bytes"`
	AdmissionUnix                                     int64          `json:"admission_unix"`
	FreshExternalRuntimeUseAuthorizationEvidence      bool           `json:"fresh_external_runtime_use_authorization_evidence"`
	ExactEvent172RequestBinding                       bool           `json:"exact_event172_request_binding"`
	ExactEvent170And171Reconstruction                 bool           `json:"exact_event170_and_171_reconstruction"`
	FullBoundedCapacityAuthorization                  bool           `json:"full_bounded_capacity_authorization"`
	IndependentRuntimeUseAuthorizationReview          bool           `json:"independent_runtime_use_authorization_review"`
	ExternalRuntimeUseAuthorizationEvidenceAdmissible bool           `json:"external_runtime_use_authorization_evidence_admissible"`
	RuntimeOperationalExecutionEligibilityRecorded    bool           `json:"runtime_operational_execution_eligibility_recorded"`
	DirectRuntimeOperationalExecutionAuthorizedByGate bool           `json:"direct_runtime_operational_execution_authorized_by_gate"`
	SeparateRuntimeOperationalExecutionGateRequired   bool           `json:"separate_runtime_operational_execution_gate_required"`
	RuntimeOperationalExecutionPerformedByGate        bool           `json:"runtime_operational_execution_performed_by_gate"`
	OperationalCapacityConsumedByGate                 bool           `json:"operational_capacity_consumed_by_gate"`
	CapacityUsableForInstallation                     bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                            bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                      bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate              bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate                bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate                     bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                          bool           `json:"deletion_authorized_by_gate"`
	DevelopmentEvidenceOnly                           bool           `json:"development_evidence_only"`
	PlanningOnly                                      bool           `json:"planning_only"`
	ProductionScopeIncluded                           bool           `json:"production_scope_included"`
	Safety                                            SafetyBoundary `json:"safety"`
	AdmissionSHA256                                   string         `json:"admission_sha256"`
}

// AdmitRuntimeOperationalExecutionFreshRuntimeUseAuthorization validates fresh,
// separately produced and independently reviewed external runtime-use
// authorization evidence bound to the exact Event172 request. A successful
// admission records only development eligibility evidence. It neither performs
// runtime execution nor consumes capacity, and a separate runtime operational
// execution gate remains mandatory.
func AdmitRuntimeOperationalExecutionFreshRuntimeUseAuthorization(policyChangeRequestRaw, reviewRaw, decisionRaw, requestRaw, evidenceRaw []byte, admissionUnix int64) (RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission, error) {
	request, err := DecodeStrictJSONBytes[RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest](requestRaw)
	if err != nil {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("decode Event172 fresh runtime-use authorization request: %w", err)
	}
	if request.SchemaVersion != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestSchemaVersion || request.Event != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestEventNumber || request.ParentEvent != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestParentEvent {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("unexpected Event172 fresh runtime-use authorization request identity")
	}
	if !validUpperSHA256(request.RequestSHA256) || request.RequestSHA256 != runtimeOperationalExecutionFreshRuntimeUseAuthorizationRequestIdentity(request) {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event172 request semantic identity is invalid")
	}
	if !validUpperSHA256(request.Event171PolicyDecisionDocumentSHA256) || !validUpperSHA256(request.Event171PolicyDecisionSHA256) || !validUpperSHA256(request.Event170ReviewSHA256) || !validUpperSHA256(request.Event169PolicyChangeRequestSHA256) || !validUpperSHA256(request.PlanningSubjectSHA256) || request.BoundedOperationalCapacityBytes == 0 {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event172 request bindings are incomplete")
	}
	if request.RequestedAtUnix < request.DecisionUnix || request.RequestExpiresAtUnix <= request.RequestedAtUnix {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event172 request window is invalid")
	}
	ttlSeconds := request.RequestExpiresAtUnix - request.RequestedAtUnix
	if ttlSeconds <= 0 || ttlSeconds > RuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequestMaxTTLSeconds || request.RequestedAtUnix > math.MaxInt64-ttlSeconds {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event172 request TTL is invalid")
	}
	if !request.ExactEvent170ReviewReconstruction || !request.ExactEvent171PolicyDecisionReconstruction || !request.FutureRuntimeOperationalExecutionGateEligibilityApproved || request.UpstreamRuntimeUseAuthorizationReused || !request.FreshExternalRuntimeUseAuthorizationRequired || !request.IndependentRuntimeUseAuthorizationReviewRequired || !request.SeparateRuntimeUseAuthorizationAdmissionGateRequired || !request.SeparateRuntimeOperationalExecutionGateRequired || request.RuntimeOperationalExecutionAuthorized || request.RuntimeOperationalExecutionPerformed || request.OperationalCapacityConsumed || request.CapacityUsableForInstallation || request.RuntimeCapacityClaimed || request.ProductionCapacityAuthorized || request.FilesystemObservationPerformedByGate || request.FilesystemMutationAuthorizedByGate || request.RuntimeActionAuthorizedByGate || request.DeletionAuthorizedByGate || !request.DevelopmentEvidenceOnly || !request.PlanningOnly || request.ProductionScopeIncluded || safetyBoundaryOpened(request.Safety) {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event172 request boundary is incomplete or widened")
	}

	expectedRequest, err := BuildRuntimeOperationalExecutionFreshRuntimeUseAuthorizationRequest(policyChangeRequestRaw, reviewRaw, decisionRaw, request.RequestedAtUnix, ttlSeconds)
	if err != nil {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("reconstruct exact Event172 request: %w", err)
	}
	if expectedRequest.RequestSHA256 != request.RequestSHA256 || expectedRequest.Event171PolicyDecisionDocumentSHA256 != request.Event171PolicyDecisionDocumentSHA256 || expectedRequest.Event171PolicyDecisionSHA256 != request.Event171PolicyDecisionSHA256 || expectedRequest.Event170ReviewSHA256 != request.Event170ReviewSHA256 || expectedRequest.Event169PolicyChangeRequestSHA256 != request.Event169PolicyChangeRequestSHA256 || expectedRequest.PlanningSubjectSHA256 != request.PlanningSubjectSHA256 || expectedRequest.BoundedOperationalCapacityBytes != request.BoundedOperationalCapacityBytes || expectedRequest.RequestExpiresAtUnix != request.RequestExpiresAtUnix {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event172 request does not reconstruct from exact Event169-171 lineage")
	}

	evidence, err := DecodeStrictJSONBytes[RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence](evidenceRaw)
	if err != nil {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("decode Event173 fresh runtime-use authorization evidence: %w", err)
	}
	if evidence.SchemaVersion != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidenceSchemaVersion || evidence.Event != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEventNumber || evidence.ParentEvent != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationParentEvent {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("unexpected Event173 fresh runtime-use authorization evidence identity")
	}
	if !validUpperSHA256(evidence.EvidenceSHA256) || evidence.EvidenceSHA256 != runtimeOperationalExecutionFreshRuntimeUseAuthorizationEvidenceIdentity(evidence) {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event173 authorization evidence semantic identity is invalid")
	}
	requestDocumentSHA256 := upperSHA256Bytes(requestRaw)
	if evidence.Event172RequestDocumentSHA256 != requestDocumentSHA256 || evidence.Event172RequestSHA256 != request.RequestSHA256 || evidence.Event171PolicyDecisionSHA256 != request.Event171PolicyDecisionSHA256 || evidence.Event170ReviewSHA256 != request.Event170ReviewSHA256 || evidence.Event169PolicyChangeRequestSHA256 != request.Event169PolicyChangeRequestSHA256 || evidence.PlanningSubjectSHA256 != request.PlanningSubjectSHA256 || evidence.AuthorizedOperationalCapacityBytes != request.BoundedOperationalCapacityBytes || evidence.AuthorizationScope != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationBoundedScope || !evidence.ExactEvent172RequestBinding {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event173 authorization evidence is not bound to the exact Event172 request")
	}
	if !validOpaqueID(evidence.AuthorizationAuthorityID) || !validOpaqueID(evidence.ReviewerID) || evidence.AuthorizationAuthorityID == evidence.ReviewerID {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event173 authorization authority and reviewer identities are invalid or not independent")
	}
	if evidence.AuthorizedAtUnix < request.RequestedAtUnix || evidence.AuthorizedAtUnix > request.RequestExpiresAtUnix || evidence.ExpiresAtUnix <= evidence.AuthorizedAtUnix || evidence.ExpiresAtUnix > request.RequestExpiresAtUnix || admissionUnix < evidence.AuthorizedAtUnix || admissionUnix > evidence.ExpiresAtUnix {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event173 authorization evidence freshness window is invalid")
	}
	if !evidence.FullBoundedCapacityAuthorization || !evidence.RuntimeOperationalExecutionEligibilityAsDevelopmentEvidence || evidence.DirectRuntimeOperationalExecutionAuthorized || !evidence.SeparateRuntimeOperationalExecutionGateRequired {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event173 authorization evidence does not preserve the separate runtime execution gate")
	}
	if evidence.Synthetic || evidence.Revoked || !evidence.ReviewComplete || !evidence.DevelopmentEvidenceOnly || evidence.CapacityUsableForInstallation || evidence.RuntimeCapacityClaimed || evidence.ProductionCapacityAuthorized || evidence.FilesystemObservationAuthorized || evidence.FilesystemMutationAuthorized || evidence.RuntimeActionAuthorized || evidence.DeletionAuthorized || evidence.ProductionScopeIncluded || safetyBoundaryOpened(evidence.Safety) {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event173 authorization evidence boundary is invalid")
	}

	protectedEvidence := map[string]struct{}{
		requestDocumentSHA256:                        {},
		request.RequestSHA256:                        {},
		request.Event171PolicyDecisionDocumentSHA256: {},
		request.Event171PolicyDecisionSHA256:         {},
		request.Event170ReviewSHA256:                 {},
		request.Event169PolicyChangeRequestSHA256:    {},
		request.PlanningSubjectSHA256:                {},
	}
	for _, evidenceSHA := range []string{evidence.AuthorizationDecisionSHA256, evidence.IndependentReviewSHA256} {
		if !validUpperSHA256(evidenceSHA) {
			return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event173 authorization evidence contains an invalid evidence identity")
		}
		if _, reused := protectedEvidence[evidenceSHA]; reused {
			return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event173 authorization evidence reuses protected upstream evidence")
		}
	}
	if evidence.AuthorizationDecisionSHA256 == evidence.IndependentReviewSHA256 {
		return RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event173 authorization decision and independent review evidence are not distinct")
	}

	result := RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission{
		SchemaVersion:                                     RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmissionSchemaVersion,
		Event:                                             RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEventNumber,
		ParentEvent:                                       RuntimeOperationalExecutionFreshRuntimeUseAuthorizationParentEvent,
		Event172RequestDocumentSHA256:                     requestDocumentSHA256,
		Event172RequestSHA256:                             request.RequestSHA256,
		Event171PolicyDecisionSHA256:                      request.Event171PolicyDecisionSHA256,
		Event170ReviewSHA256:                              request.Event170ReviewSHA256,
		Event169PolicyChangeRequestSHA256:                 request.Event169PolicyChangeRequestSHA256,
		PlanningSubjectSHA256:                             request.PlanningSubjectSHA256,
		AuthorizationEvidenceDocumentSHA256:               upperSHA256Bytes(evidenceRaw),
		AuthorizationDecisionSHA256:                       evidence.AuthorizationDecisionSHA256,
		IndependentReviewSHA256:                           evidence.IndependentReviewSHA256,
		AuthorizationAuthorityID:                          evidence.AuthorizationAuthorityID,
		ReviewerID:                                        evidence.ReviewerID,
		AuthorizedOperationalCapacityBytes:                evidence.AuthorizedOperationalCapacityBytes,
		AdmissionUnix:                                     admissionUnix,
		FreshExternalRuntimeUseAuthorizationEvidence:      true,
		ExactEvent172RequestBinding:                       true,
		ExactEvent170And171Reconstruction:                 true,
		FullBoundedCapacityAuthorization:                  true,
		IndependentRuntimeUseAuthorizationReview:          true,
		ExternalRuntimeUseAuthorizationEvidenceAdmissible: true,
		RuntimeOperationalExecutionEligibilityRecorded:    true,
		DirectRuntimeOperationalExecutionAuthorizedByGate: false,
		SeparateRuntimeOperationalExecutionGateRequired:   true,
		RuntimeOperationalExecutionPerformedByGate:        false,
		OperationalCapacityConsumedByGate:                 false,
		CapacityUsableForInstallation:                     false,
		RuntimeCapacityClaimed:                            false,
		ProductionCapacityAuthorized:                      false,
		FilesystemObservationPerformedByGate:              false,
		FilesystemMutationAuthorizedByGate:                false,
		RuntimeActionAuthorizedByGate:                     false,
		DeletionAuthorizedByGate:                          false,
		DevelopmentEvidenceOnly:                           true,
		PlanningOnly:                                      true,
		ProductionScopeIncluded:                           false,
		Safety:                                            SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.AdmissionSHA256 = runtimeOperationalExecutionFreshRuntimeUseAuthorizationAdmissionIdentity(result)
	return result, nil
}

func runtimeOperationalExecutionFreshRuntimeUseAuthorizationEvidenceIdentity(value RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence) string {
	copyValue := value
	copyValue.EvidenceSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func runtimeOperationalExecutionFreshRuntimeUseAuthorizationAdmissionIdentity(value RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission) string {
	copyValue := value
	copyValue.AdmissionSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
