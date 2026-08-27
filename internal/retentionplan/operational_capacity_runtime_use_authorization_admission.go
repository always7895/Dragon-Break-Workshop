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
	OperationalCapacityRuntimeUseAuthorizationEvidenceSchemaVersion  = "modops.event165-operational-capacity-runtime-use-authorization-evidence.v1"
	OperationalCapacityRuntimeUseAuthorizationAdmissionSchemaVersion = "modops.event165-operational-capacity-runtime-use-authorization-admission.v1"
	OperationalCapacityRuntimeUseAuthorizationEventNumber             = 165
	OperationalCapacityRuntimeUseAuthorizationParentEventNumber       = 164
	OperationalCapacityRuntimeUseAuthorizationBoundedScope            = "RUNTIME_OPERATIONAL_CAPACITY_USE_WITHIN_SEPARATE_RUNTIME_GATE_ONLY"
)

type OperationalCapacityRuntimeUseAuthorizationEvidence struct {
	SchemaVersion                              string         `json:"schema_version"`
	Event                                      int            `json:"event"`
	ParentEvent                                int            `json:"parent_event"`
	Event164RequestDocumentSHA256              string         `json:"event164_request_document_sha256"`
	Event164RequestSHA256                      string         `json:"event164_request_sha256"`
	Event163ExecutionCommitSHA256              string         `json:"event163_execution_commit_sha256"`
	Event161AuthorizationAdmissionSHA256       string         `json:"event161_authorization_admission_sha256"`
	PlanningSubjectSHA256                      string         `json:"planning_subject_sha256"`
	AuthorizedOperationalCapacityBytes         uint64         `json:"authorized_operational_capacity_bytes"`
	AuthorizationAuthorityID                   string         `json:"authorization_authority_id"`
	ReviewerID                                 string         `json:"reviewer_id"`
	AuthorizedAtUnix                           int64          `json:"authorized_at_unix"`
	ExpiresAtUnix                              int64          `json:"expires_at_unix"`
	AuthorizationScope                         string         `json:"authorization_scope"`
	Synthetic                                  bool           `json:"synthetic"`
	Revoked                                    bool           `json:"revoked"`
	ReviewComplete                             bool           `json:"review_complete"`
	ExactRuntimeUseRequestBinding              bool           `json:"exact_runtime_use_request_binding"`
	FullBoundedCapacityAuthorization           bool           `json:"full_bounded_capacity_authorization"`
	RuntimeUseAuthorizedAsDevelopmentEvidence  bool           `json:"runtime_use_authorized_as_development_evidence"`
	DirectRuntimeOperationalUseAuthorized      bool           `json:"direct_runtime_operational_use_authorized"`
	AuthorizationDecisionSHA256                string         `json:"authorization_decision_sha256"`
	IndependentReviewSHA256                    string         `json:"independent_review_sha256"`
	SeparateRuntimeOperationalUseGateRequired  bool           `json:"separate_runtime_operational_use_gate_required"`
	DevelopmentEvidenceOnly                    bool           `json:"development_evidence_only"`
	CapacityUsableForInstallation              bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                     bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized               bool           `json:"production_capacity_authorized"`
	FilesystemObservationAuthorized            bool           `json:"filesystem_observation_authorized"`
	FilesystemMutationAuthorized               bool           `json:"filesystem_mutation_authorized"`
	RuntimeActionAuthorized                    bool           `json:"runtime_action_authorized"`
	DeletionAuthorized                         bool           `json:"deletion_authorized"`
	ProductionScopeIncluded                    bool           `json:"production_scope_included"`
	Safety                                     SafetyBoundary `json:"safety"`
	EvidenceSHA256                             string         `json:"evidence_sha256"`
}

type OperationalCapacityRuntimeUseAuthorizationAdmission struct {
	SchemaVersion                                      string         `json:"schema_version"`
	Event                                              int            `json:"event"`
	ParentEvent                                        int            `json:"parent_event"`
	Event164RequestDocumentSHA256                      string         `json:"event164_request_document_sha256"`
	Event164RequestSHA256                              string         `json:"event164_request_sha256"`
	Event163ExecutionCommitSHA256                      string         `json:"event163_execution_commit_sha256"`
	Event161AuthorizationAdmissionSHA256               string         `json:"event161_authorization_admission_sha256"`
	PlanningSubjectSHA256                              string         `json:"planning_subject_sha256"`
	AuthorizationEvidenceDocumentSHA256                string         `json:"authorization_evidence_document_sha256"`
	AuthorizationDecisionSHA256                        string         `json:"authorization_decision_sha256"`
	IndependentReviewSHA256                            string         `json:"independent_review_sha256"`
	AuthorizationAuthorityID                           string         `json:"authorization_authority_id"`
	ReviewerID                                         string         `json:"reviewer_id"`
	AuthorizedOperationalCapacityBytes                 uint64         `json:"authorized_operational_capacity_bytes"`
	AdmissionUnix                                      int64          `json:"admission_unix"`
	FreshExternalRuntimeUseAuthorizationEvidence       bool           `json:"fresh_external_runtime_use_authorization_evidence"`
	ExactEvent164RequestBinding                        bool           `json:"exact_event164_request_binding"`
	ExactEvent163ExecutionCommitReconstruction         bool           `json:"exact_event163_execution_commit_reconstruction"`
	FullBoundedCapacityAuthorization                   bool           `json:"full_bounded_capacity_authorization"`
	IndependentRuntimeUseAuthorizationReview           bool           `json:"independent_runtime_use_authorization_review"`
	ExternalRuntimeUseAuthorizationEvidenceAdmissible  bool           `json:"external_runtime_use_authorization_evidence_admissible"`
	BoundedRuntimeUseAuthorizationRecorded             bool           `json:"bounded_runtime_use_authorization_recorded"`
	DirectRuntimeOperationalUseAuthorizedByGate        bool           `json:"direct_runtime_operational_use_authorized_by_gate"`
	SeparateRuntimeOperationalUseGateRequired          bool           `json:"separate_runtime_operational_use_gate_required"`
	OperationalCapacityUsePerformedByGate              bool           `json:"operational_capacity_use_performed_by_gate"`
	CapacityUsableForInstallation                      bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                             bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                       bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate               bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate                 bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate                      bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                           bool           `json:"deletion_authorized_by_gate"`
	DevelopmentEvidenceOnly                            bool           `json:"development_evidence_only"`
	PlanningOnly                                       bool           `json:"planning_only"`
	ProductionScopeIncluded                            bool           `json:"production_scope_included"`
	Safety                                             SafetyBoundary `json:"safety"`
	AdmissionSHA256                                    string         `json:"admission_sha256"`
}

// AdmitOperationalCapacityRuntimeUseAuthorization validates fresh, independently
// reviewed external runtime-use authorization evidence bound to the exact Event164
// request. A successful admission records only development evidence; it does not
// perform operational-capacity use or authorize any runtime action. A separate
// runtime operational-use gate remains mandatory.
func AdmitOperationalCapacityRuntimeUseAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, executionCommitRaw, requestRaw, evidenceRaw []byte, admissionUnix int64) (OperationalCapacityRuntimeUseAuthorizationAdmission, error) {
	request, err := DecodeStrictJSONBytes[OperationalCapacityRuntimeUseAuthorizationRequest](requestRaw)
	if err != nil {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("decode Event164 runtime-use authorization request: %w", err)
	}
	if request.SchemaVersion != OperationalCapacityRuntimeUseAuthorizationRequestSchemaVersion || request.Event != OperationalCapacityRuntimeUseAuthorizationRequestEventNumber || request.ParentEvent != OperationalCapacityRuntimeUseAuthorizationRequestParentEvent {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("unexpected Event164 runtime-use authorization request identity")
	}
	if !validUpperSHA256(request.RequestSHA256) || request.RequestSHA256 != operationalCapacityRuntimeUseAuthorizationRequestIdentity(request) {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event164 runtime-use authorization request semantic identity is invalid")
	}
	if !validUpperSHA256(request.Event163ExecutionCommitDocumentSHA256) || !validUpperSHA256(request.Event163ExecutionCommitSHA256) || !validUpperSHA256(request.Event162PreflightSHA256) || !validUpperSHA256(request.Event161AuthorizationAdmissionSHA256) || !validUpperSHA256(request.Event159PlanSHA256) || !validUpperSHA256(request.PlanningSubjectSHA256) || request.BoundedOperationalCapacityBytes == 0 {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event164 runtime-use authorization request bindings are invalid")
	}
	if request.RequestedAtUnix <= 0 || request.RequestedAtUnix > math.MaxInt64-OperationalCapacityRuntimeUseAuthorizationRequestTTLSeconds || request.RequestExpiresAtUnix != request.RequestedAtUnix+OperationalCapacityRuntimeUseAuthorizationRequestTTLSeconds {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event164 runtime-use authorization request window is invalid")
	}
	if !request.ExactEvent163ExecutionCommitReconstruction || !request.Event163CommitAuthorizationWindowValidated || !request.Event163CommitFreshAtRequestTime || !request.ExactBoundedCapacityBinding || request.UpstreamExecutionAuthorizationReusedForRuntimeUse || !request.FreshExternalRuntimeUseAuthorizationRequired || !request.IndependentRuntimeUseAuthorizationReviewRequired || !request.SeparateRuntimeUseAuthorizationAdmissionGateRequired || !request.SeparateRuntimeOperationalUseGateRequired || request.OperationalCapacityUseAuthorizedByGate || request.OperationalCapacityUsePerformedByGate || request.CapacityUsableForInstallation || request.RuntimeCapacityClaimed || request.ProductionCapacityAuthorized || request.FilesystemObservationPerformedByGate || request.FilesystemMutationAuthorizedByGate || request.RuntimeActionAuthorizedByGate || request.DeletionAuthorizedByGate || !request.DevelopmentEvidenceOnly || !request.PlanningOnly || request.ProductionScopeIncluded || safetyBoundaryOpened(request.Safety) {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event164 runtime-use authorization request boundary is invalid")
	}

	expectedRequest, err := BuildOperationalCapacityRuntimeUseAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, useRequestRaw, useAuthorizationEvidenceRaw, useAuthorizationAdmissionRaw, planRaw, executionRequestRaw, executionEvidenceRaw, executionAdmissionRaw, preflightRaw, executionCommitRaw, request.RequestedAtUnix)
	if err != nil {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("reconstruct exact Event164 runtime-use authorization request: %w", err)
	}
	if expectedRequest.RequestSHA256 != request.RequestSHA256 || expectedRequest.Event163ExecutionCommitSHA256 != request.Event163ExecutionCommitSHA256 || expectedRequest.Event161AuthorizationAdmissionSHA256 != request.Event161AuthorizationAdmissionSHA256 || expectedRequest.PlanningSubjectSHA256 != request.PlanningSubjectSHA256 || expectedRequest.BoundedOperationalCapacityBytes != request.BoundedOperationalCapacityBytes || expectedRequest.RequestExpiresAtUnix != request.RequestExpiresAtUnix {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event164 runtime-use authorization request does not reconstruct from exact upstream evidence")
	}

	evidence, err := DecodeStrictJSONBytes[OperationalCapacityRuntimeUseAuthorizationEvidence](evidenceRaw)
	if err != nil {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("decode Event165 runtime-use authorization evidence: %w", err)
	}
	if evidence.SchemaVersion != OperationalCapacityRuntimeUseAuthorizationEvidenceSchemaVersion || evidence.Event != OperationalCapacityRuntimeUseAuthorizationEventNumber || evidence.ParentEvent != OperationalCapacityRuntimeUseAuthorizationParentEventNumber {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("unexpected Event165 runtime-use authorization evidence identity")
	}
	if !validUpperSHA256(evidence.EvidenceSHA256) || evidence.EvidenceSHA256 != operationalCapacityRuntimeUseAuthorizationEvidenceIdentity(evidence) {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event165 runtime-use authorization evidence semantic identity is invalid")
	}
	requestDocumentSHA256 := upperSHA256Bytes(requestRaw)
	if evidence.Event164RequestDocumentSHA256 != requestDocumentSHA256 || evidence.Event164RequestSHA256 != request.RequestSHA256 || evidence.Event163ExecutionCommitSHA256 != request.Event163ExecutionCommitSHA256 || evidence.Event161AuthorizationAdmissionSHA256 != request.Event161AuthorizationAdmissionSHA256 || evidence.PlanningSubjectSHA256 != request.PlanningSubjectSHA256 || evidence.AuthorizedOperationalCapacityBytes != request.BoundedOperationalCapacityBytes || evidence.AuthorizationScope != OperationalCapacityRuntimeUseAuthorizationBoundedScope || !evidence.ExactRuntimeUseRequestBinding {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event165 runtime-use authorization evidence is not bound to the exact Event164 request")
	}
	if !validOpaqueID(evidence.AuthorizationAuthorityID) || !validOpaqueID(evidence.ReviewerID) || evidence.AuthorizationAuthorityID == evidence.ReviewerID {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event165 authorization authority and reviewer identities are invalid or not independent")
	}
	if evidence.AuthorizedAtUnix < request.RequestedAtUnix || evidence.AuthorizedAtUnix > request.RequestExpiresAtUnix || evidence.ExpiresAtUnix <= evidence.AuthorizedAtUnix || evidence.ExpiresAtUnix > request.RequestExpiresAtUnix || admissionUnix < evidence.AuthorizedAtUnix || admissionUnix > evidence.ExpiresAtUnix {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event165 runtime-use authorization evidence freshness window is invalid")
	}
	if !evidence.FullBoundedCapacityAuthorization || !evidence.RuntimeUseAuthorizedAsDevelopmentEvidence || evidence.DirectRuntimeOperationalUseAuthorized || !evidence.SeparateRuntimeOperationalUseGateRequired {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event165 runtime-use authorization evidence does not preserve the separate runtime gate")
	}
	if evidence.Synthetic || evidence.Revoked || !evidence.ReviewComplete || !evidence.DevelopmentEvidenceOnly || evidence.CapacityUsableForInstallation || evidence.RuntimeCapacityClaimed || evidence.ProductionCapacityAuthorized || evidence.FilesystemObservationAuthorized || evidence.FilesystemMutationAuthorized || evidence.RuntimeActionAuthorized || evidence.DeletionAuthorized || evidence.ProductionScopeIncluded || safetyBoundaryOpened(evidence.Safety) {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event165 runtime-use authorization evidence boundary is invalid")
	}

	protectedEvidence := map[string]struct{}{
		requestDocumentSHA256:                         {},
		request.RequestSHA256:                         {},
		request.Event163ExecutionCommitSHA256:         {},
		request.Event162PreflightSHA256:               {},
		request.Event161AuthorizationAdmissionSHA256:  {},
		request.Event159PlanSHA256:                    {},
		request.PlanningSubjectSHA256:                 {},
	}
	for _, evidenceSHA := range []string{evidence.AuthorizationDecisionSHA256, evidence.IndependentReviewSHA256} {
		if !validUpperSHA256(evidenceSHA) {
			return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event165 runtime-use authorization evidence contains an invalid evidence identity")
		}
		if _, reused := protectedEvidence[evidenceSHA]; reused {
			return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event165 runtime-use authorization evidence reuses protected upstream evidence")
		}
	}
	if evidence.AuthorizationDecisionSHA256 == evidence.IndependentReviewSHA256 {
		return OperationalCapacityRuntimeUseAuthorizationAdmission{}, fmt.Errorf("Event165 authorization decision and independent review evidence are not distinct")
	}

	result := OperationalCapacityRuntimeUseAuthorizationAdmission{
		SchemaVersion:                                     OperationalCapacityRuntimeUseAuthorizationAdmissionSchemaVersion,
		Event:                                             OperationalCapacityRuntimeUseAuthorizationEventNumber,
		ParentEvent:                                       OperationalCapacityRuntimeUseAuthorizationParentEventNumber,
		Event164RequestDocumentSHA256:                     requestDocumentSHA256,
		Event164RequestSHA256:                             request.RequestSHA256,
		Event163ExecutionCommitSHA256:                     request.Event163ExecutionCommitSHA256,
		Event161AuthorizationAdmissionSHA256:              request.Event161AuthorizationAdmissionSHA256,
		PlanningSubjectSHA256:                             request.PlanningSubjectSHA256,
		AuthorizationEvidenceDocumentSHA256:               upperSHA256Bytes(evidenceRaw),
		AuthorizationDecisionSHA256:                       evidence.AuthorizationDecisionSHA256,
		IndependentReviewSHA256:                           evidence.IndependentReviewSHA256,
		AuthorizationAuthorityID:                          evidence.AuthorizationAuthorityID,
		ReviewerID:                                        evidence.ReviewerID,
		AuthorizedOperationalCapacityBytes:                evidence.AuthorizedOperationalCapacityBytes,
		AdmissionUnix:                                     admissionUnix,
		FreshExternalRuntimeUseAuthorizationEvidence:      true,
		ExactEvent164RequestBinding:                       true,
		ExactEvent163ExecutionCommitReconstruction:        true,
		FullBoundedCapacityAuthorization:                  true,
		IndependentRuntimeUseAuthorizationReview:          true,
		ExternalRuntimeUseAuthorizationEvidenceAdmissible: true,
		BoundedRuntimeUseAuthorizationRecorded:            true,
		DirectRuntimeOperationalUseAuthorizedByGate:       false,
		SeparateRuntimeOperationalUseGateRequired:         true,
		OperationalCapacityUsePerformedByGate:             false,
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
	result.AdmissionSHA256 = operationalCapacityRuntimeUseAuthorizationAdmissionIdentity(result)
	return result, nil
}

func operationalCapacityRuntimeUseAuthorizationEvidenceIdentity(value OperationalCapacityRuntimeUseAuthorizationEvidence) string {
	copyValue := value
	copyValue.EvidenceSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func operationalCapacityRuntimeUseAuthorizationAdmissionIdentity(value OperationalCapacityRuntimeUseAuthorizationAdmission) string {
	copyValue := value
	copyValue.AdmissionSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
