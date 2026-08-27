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
	OperationalCapacityUseAuthorizationEvidenceSchemaVersion        = "modops.event158-operational-capacity-use-authorization-evidence.v1"
	OperationalCapacityUseAuthorizationAdmissionSchemaVersion       = "modops.event158-operational-capacity-use-authorization-admission.v1"
	OperationalCapacityUseAuthorizationEventNumber                  = 158
	OperationalCapacityUseAuthorizationParentEventNumber            = 157
	OperationalCapacityUseAuthorizationEvidenceMaxTTLSeconds  int64 = 60
	OperationalCapacityUseAuthorizationBoundedScope                 = "OPERATIONAL_CAPACITY_USE_WITHIN_SEPARATE_BOUNDED_GATE_ONLY"
)

type OperationalCapacityUseAuthorizationEvidence struct {
	SchemaVersion                              string         `json:"schema_version"`
	Event                                      int            `json:"event"`
	ParentEvent                                int            `json:"parent_event"`
	Event157RequestDocumentSHA256              string         `json:"event157_request_document_sha256"`
	Event157RequestSHA256                      string         `json:"event157_request_sha256"`
	Event156AdmissionDocumentSHA256            string         `json:"event156_admission_document_sha256"`
	Event156AdmissionSHA256                    string         `json:"event156_admission_sha256"`
	PolicyDecisionEvidenceDocumentSHA256       string         `json:"policy_decision_evidence_document_sha256"`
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
	ExactOperationalUseRequestBinding          bool           `json:"exact_operational_use_request_binding"`
	FullRequestedCapacityAuthorization         bool           `json:"full_requested_capacity_authorization"`
	BoundedOperationalCapacityUseAuthorized    bool           `json:"bounded_operational_capacity_use_authorized"`
	DirectOperationalCapacityUseAuthorized     bool           `json:"direct_operational_capacity_use_authorized"`
	AuthorizationDecisionSHA256                string         `json:"authorization_decision_sha256"`
	IndependentReviewSHA256                    string         `json:"independent_review_sha256"`
	SeparateOperationalCapacityUseGateRequired bool           `json:"separate_operational_capacity_use_gate_required"`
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

type OperationalCapacityUseAuthorizationAdmission struct {
	SchemaVersion                                         string         `json:"schema_version"`
	Event                                                 int            `json:"event"`
	ParentEvent                                           int            `json:"parent_event"`
	Event157RequestDocumentSHA256                         string         `json:"event157_request_document_sha256"`
	Event157RequestSHA256                                 string         `json:"event157_request_sha256"`
	Event156AdmissionDocumentSHA256                       string         `json:"event156_admission_document_sha256"`
	Event156AdmissionSHA256                               string         `json:"event156_admission_sha256"`
	PolicyDecisionEvidenceDocumentSHA256                  string         `json:"policy_decision_evidence_document_sha256"`
	PlanningSubjectSHA256                                 string         `json:"planning_subject_sha256"`
	AuthorizationEvidenceDocumentSHA256                   string         `json:"authorization_evidence_document_sha256"`
	AuthorizationDecisionSHA256                           string         `json:"authorization_decision_sha256"`
	IndependentReviewSHA256                               string         `json:"independent_review_sha256"`
	AuthorizationAuthorityID                              string         `json:"authorization_authority_id"`
	ReviewerID                                            string         `json:"reviewer_id"`
	AuthorizedOperationalCapacityBytes                    uint64         `json:"authorized_operational_capacity_bytes"`
	AdmissionUnix                                         int64          `json:"admission_unix"`
	FreshExternalOperationalUseAuthorizationEvidence      bool           `json:"fresh_external_operational_use_authorization_evidence"`
	ExactEvent157RequestBinding                           bool           `json:"exact_event157_request_binding"`
	ExactEvent156PolicyDecisionReconstruction             bool           `json:"exact_event156_policy_decision_reconstruction"`
	FullRequestedCapacityAuthorization                    bool           `json:"full_requested_capacity_authorization"`
	IndependentOperationalAuthorizationReview             bool           `json:"independent_operational_authorization_review"`
	ExternalOperationalUseAuthorizationEvidenceAdmissible bool           `json:"external_operational_use_authorization_evidence_admissible"`
	BoundedOperationalCapacityUseAuthorizationRecorded    bool           `json:"bounded_operational_capacity_use_authorization_recorded"`
	DirectOperationalCapacityUseAuthorizedByGate          bool           `json:"direct_operational_capacity_use_authorized_by_gate"`
	SeparateOperationalCapacityUseGateRequired            bool           `json:"separate_operational_capacity_use_gate_required"`
	CapacityUsableForInstallation                         bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                                bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                          bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate                  bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate                    bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate                         bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                              bool           `json:"deletion_authorized_by_gate"`
	DevelopmentEvidenceOnly                               bool           `json:"development_evidence_only"`
	PlanningOnly                                          bool           `json:"planning_only"`
	ProductionScopeIncluded                               bool           `json:"production_scope_included"`
	Safety                                                SafetyBoundary `json:"safety"`
	AdmissionSHA256                                       string         `json:"admission_sha256"`
}

// AdmitOperationalCapacityUseAuthorization validates fresh, independently
// reviewed external authorization evidence bound to the exact Event157 request.
// A successful admission records only that bounded-gate authorization evidence
// is admissible as development evidence. It does not perform operational use or
// authorize installation, runtime-capacity claims, filesystem access, or any
// other runtime action; a separate bounded operational-capacity-use gate remains
// mandatory.
func AdmitOperationalCapacityUseAuthorization(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, requestRaw, evidenceRaw []byte, admissionUnix int64) (OperationalCapacityUseAuthorizationAdmission, error) {
	request, err := DecodeStrictJSONBytes[OperationalCapacityUseAuthorizationRequest](requestRaw)
	if err != nil {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("decode Event157 operational-capacity-use authorization request: %w", err)
	}
	if request.SchemaVersion != OperationalCapacityUseAuthorizationRequestSchemaVersion || request.Event != OperationalCapacityUseAuthorizationRequestEventNumber || request.ParentEvent != OperationalCapacityUseAuthorizationRequestParentEventNumber {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("unexpected Event157 operational-capacity-use authorization request identity")
	}
	if !validUpperSHA256(request.RequestSHA256) || request.RequestSHA256 != operationalCapacityUseAuthorizationRequestIdentity(request) {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("Event157 authorization request semantic identity is invalid")
	}
	if !validUpperSHA256(request.Event156AdmissionDocumentSHA256) || !validUpperSHA256(request.Event156AdmissionSHA256) || !validUpperSHA256(request.PolicyDecisionEvidenceDocumentSHA256) || !validUpperSHA256(request.PlanningSubjectSHA256) || request.AuthorizedOperationalCapacityBytes == 0 || request.RequestedAuthorizationScope != OperationalCapacityUseAuthorizationRequestedScope || !request.ExactEvent156PolicyDecisionReconstruction || request.PolicyDecisionFreshnessExtended || !request.FreshExternalAuthorizationRequired || !request.IndependentReviewRequired || !request.SeparateUseGateRequired || !request.DevelopmentEvidenceOnly || !request.PlanningOnly || request.ProductionScopeIncluded || safetyBoundaryOpened(request.Safety) {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("Event157 authorization request boundary is invalid")
	}
	if request.RequestUnix <= 0 || request.ExpiresUnix <= request.RequestUnix || request.RequestUnix > math.MaxInt64-OperationalCapacityUseAuthorizationRequestMaxTTLSeconds || request.ExpiresUnix-request.RequestUnix > OperationalCapacityUseAuthorizationRequestMaxTTLSeconds {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("Event157 authorization request window is invalid")
	}

	expectedRequest, err := BuildOperationalCapacityUseAuthorizationRequest(blockadeRaw, changeRequestRaw, decisionEvidenceRaw, decisionAdmissionRaw, request.RequestUnix, request.ExpiresUnix-request.RequestUnix)
	if err != nil {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("reconstruct Event157 authorization request from exact upstream evidence: %w", err)
	}
	if expectedRequest.RequestSHA256 != request.RequestSHA256 || expectedRequest.Event156AdmissionDocumentSHA256 != request.Event156AdmissionDocumentSHA256 || expectedRequest.Event156AdmissionSHA256 != request.Event156AdmissionSHA256 || expectedRequest.PolicyDecisionEvidenceDocumentSHA256 != request.PolicyDecisionEvidenceDocumentSHA256 || expectedRequest.PlanningSubjectSHA256 != request.PlanningSubjectSHA256 || expectedRequest.AuthorizedOperationalCapacityBytes != request.AuthorizedOperationalCapacityBytes {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("Event157 authorization request does not reconstruct from exact upstream evidence")
	}

	evidence, err := DecodeStrictJSONBytes[OperationalCapacityUseAuthorizationEvidence](evidenceRaw)
	if err != nil {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("decode Event158 operational-use authorization evidence: %w", err)
	}
	if evidence.SchemaVersion != OperationalCapacityUseAuthorizationEvidenceSchemaVersion || evidence.Event != OperationalCapacityUseAuthorizationEventNumber || evidence.ParentEvent != OperationalCapacityUseAuthorizationParentEventNumber {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("unexpected Event158 operational-use authorization evidence identity")
	}
	if !validUpperSHA256(evidence.EvidenceSHA256) || evidence.EvidenceSHA256 != operationalCapacityUseAuthorizationEvidenceIdentity(evidence) {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("Event158 operational-use authorization evidence semantic identity is invalid")
	}
	requestDocumentSHA256 := upperSHA256Bytes(requestRaw)
	if evidence.Event157RequestDocumentSHA256 != requestDocumentSHA256 || evidence.Event157RequestSHA256 != request.RequestSHA256 || evidence.Event156AdmissionDocumentSHA256 != request.Event156AdmissionDocumentSHA256 || evidence.Event156AdmissionSHA256 != request.Event156AdmissionSHA256 || evidence.PolicyDecisionEvidenceDocumentSHA256 != request.PolicyDecisionEvidenceDocumentSHA256 || evidence.PlanningSubjectSHA256 != request.PlanningSubjectSHA256 || evidence.AuthorizedOperationalCapacityBytes != request.AuthorizedOperationalCapacityBytes || evidence.AuthorizationScope != OperationalCapacityUseAuthorizationBoundedScope || !evidence.ExactOperationalUseRequestBinding {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("Event158 authorization evidence is not bound to the exact Event157 request")
	}
	if !validOpaqueID(evidence.AuthorizationAuthorityID) || !validOpaqueID(evidence.ReviewerID) || evidence.AuthorizationAuthorityID == evidence.ReviewerID {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("Event158 authorization authority and reviewer identities are invalid or not independent")
	}
	if !evidence.FullRequestedCapacityAuthorization || !evidence.BoundedOperationalCapacityUseAuthorized || evidence.DirectOperationalCapacityUseAuthorized || !evidence.SeparateOperationalCapacityUseGateRequired {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("Event158 authorization evidence does not preserve the separate bounded-use gate")
	}
	if evidence.AuthorizedAtUnix < request.RequestUnix || evidence.AuthorizedAtUnix > request.ExpiresUnix || evidence.AuthorizedAtUnix <= 0 || evidence.ExpiresAtUnix <= evidence.AuthorizedAtUnix || evidence.AuthorizedAtUnix > math.MaxInt64-OperationalCapacityUseAuthorizationEvidenceMaxTTLSeconds || evidence.ExpiresAtUnix-evidence.AuthorizedAtUnix > OperationalCapacityUseAuthorizationEvidenceMaxTTLSeconds || evidence.ExpiresAtUnix > request.ExpiresUnix || admissionUnix < evidence.AuthorizedAtUnix || admissionUnix > evidence.ExpiresAtUnix {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("Event158 authorization evidence freshness window is invalid")
	}
	if evidence.Synthetic || evidence.Revoked || !evidence.ReviewComplete || !evidence.DevelopmentEvidenceOnly || evidence.CapacityUsableForInstallation || evidence.RuntimeCapacityClaimed || evidence.ProductionCapacityAuthorized || evidence.FilesystemObservationAuthorized || evidence.FilesystemMutationAuthorized || evidence.RuntimeActionAuthorized || evidence.DeletionAuthorized || evidence.ProductionScopeIncluded || safetyBoundaryOpened(evidence.Safety) {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("Event158 authorization evidence boundary is invalid")
	}

	protectedEvidence := map[string]struct{}{
		requestDocumentSHA256:                        {},
		request.RequestSHA256:                        {},
		request.Event156AdmissionDocumentSHA256:      {},
		request.Event156AdmissionSHA256:              {},
		request.PolicyDecisionEvidenceDocumentSHA256: {},
		request.PlanningSubjectSHA256:                {},
	}
	for _, evidenceSHA := range []string{evidence.AuthorizationDecisionSHA256, evidence.IndependentReviewSHA256} {
		if !validUpperSHA256(evidenceSHA) {
			return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("Event158 authorization evidence contains an invalid evidence identity")
		}
		if _, reused := protectedEvidence[evidenceSHA]; reused {
			return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("Event158 authorization evidence reuses protected upstream evidence")
		}
	}
	if evidence.AuthorizationDecisionSHA256 == evidence.IndependentReviewSHA256 {
		return OperationalCapacityUseAuthorizationAdmission{}, fmt.Errorf("Event158 authorization decision and independent review evidence are not distinct")
	}

	result := OperationalCapacityUseAuthorizationAdmission{
		SchemaVersion:                                         OperationalCapacityUseAuthorizationAdmissionSchemaVersion,
		Event:                                                 OperationalCapacityUseAuthorizationEventNumber,
		ParentEvent:                                           OperationalCapacityUseAuthorizationParentEventNumber,
		Event157RequestDocumentSHA256:                         requestDocumentSHA256,
		Event157RequestSHA256:                                 request.RequestSHA256,
		Event156AdmissionDocumentSHA256:                       request.Event156AdmissionDocumentSHA256,
		Event156AdmissionSHA256:                               request.Event156AdmissionSHA256,
		PolicyDecisionEvidenceDocumentSHA256:                  request.PolicyDecisionEvidenceDocumentSHA256,
		PlanningSubjectSHA256:                                 request.PlanningSubjectSHA256,
		AuthorizationEvidenceDocumentSHA256:                   upperSHA256Bytes(evidenceRaw),
		AuthorizationDecisionSHA256:                           evidence.AuthorizationDecisionSHA256,
		IndependentReviewSHA256:                               evidence.IndependentReviewSHA256,
		AuthorizationAuthorityID:                              evidence.AuthorizationAuthorityID,
		ReviewerID:                                            evidence.ReviewerID,
		AuthorizedOperationalCapacityBytes:                    evidence.AuthorizedOperationalCapacityBytes,
		AdmissionUnix:                                         admissionUnix,
		FreshExternalOperationalUseAuthorizationEvidence:      true,
		ExactEvent157RequestBinding:                           true,
		ExactEvent156PolicyDecisionReconstruction:             true,
		FullRequestedCapacityAuthorization:                    true,
		IndependentOperationalAuthorizationReview:             true,
		ExternalOperationalUseAuthorizationEvidenceAdmissible: true,
		BoundedOperationalCapacityUseAuthorizationRecorded:    true,
		DirectOperationalCapacityUseAuthorizedByGate:          false,
		SeparateOperationalCapacityUseGateRequired:            true,
		CapacityUsableForInstallation:                         false,
		RuntimeCapacityClaimed:                                false,
		ProductionCapacityAuthorized:                          false,
		FilesystemObservationPerformedByGate:                  false,
		FilesystemMutationAuthorizedByGate:                    false,
		RuntimeActionAuthorizedByGate:                         false,
		DeletionAuthorizedByGate:                              false,
		DevelopmentEvidenceOnly:                               true,
		PlanningOnly:                                          true,
		ProductionScopeIncluded:                               false,
		Safety:                                                SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.AdmissionSHA256 = operationalCapacityUseAuthorizationAdmissionIdentity(result)
	return result, nil
}

func operationalCapacityUseAuthorizationEvidenceIdentity(evidence OperationalCapacityUseAuthorizationEvidence) string {
	copyEvidence := evidence
	copyEvidence.EvidenceSHA256 = ""
	encoded, err := json.Marshal(copyEvidence)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func operationalCapacityUseAuthorizationAdmissionIdentity(admission OperationalCapacityUseAuthorizationAdmission) string {
	copyAdmission := admission
	copyAdmission.AdmissionSHA256 = ""
	encoded, err := json.Marshal(copyAdmission)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
