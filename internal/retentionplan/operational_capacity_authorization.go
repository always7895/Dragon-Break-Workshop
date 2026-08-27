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
	OperationalCapacityAuthorizationEvidenceSchemaVersion        = "modops.event150-operational-capacity-authorization-evidence.v1"
	OperationalCapacityAuthorizationAdmissionSchemaVersion       = "modops.event150-operational-capacity-authorization-admission.v1"
	OperationalCapacityAuthorizationEventNumber                  = 150
	OperationalCapacityAuthorizationParentEventNumber            = 149
	MaxOperationalCapacityAuthorizationTTLSeconds          int64 = 300
)

type OperationalCapacityAuthorizationEvidence struct {
	SchemaVersion                      string         `json:"schema_version"`
	Event                              int            `json:"event"`
	ParentEvent                        int            `json:"parent_event"`
	Event149RequestDocumentSHA256      string         `json:"event149_request_document_sha256"`
	Event149RequestSHA256              string         `json:"event149_request_sha256"`
	Event148AdmissionDocumentSHA256    string         `json:"event148_admission_document_sha256"`
	Event148AdmissionSHA256            string         `json:"event148_admission_sha256"`
	Event148AppliedCapacityBytes       uint64         `json:"event148_applied_capacity_bytes"`
	PlanningSubjectSHA256              string         `json:"planning_subject_sha256"`
	AuthorizationAuthorityID           string         `json:"authorization_authority_id"`
	ReviewerID                         string         `json:"reviewer_id"`
	AuthorizedOperationalCapacityBytes uint64         `json:"authorized_operational_capacity_bytes"`
	AuthorizedAtUnix                   int64          `json:"authorized_at_unix"`
	ExpiresAtUnix                      int64          `json:"expires_at_unix"`
	Synthetic                          bool           `json:"synthetic"`
	Revoked                            bool           `json:"revoked"`
	ReviewComplete                     bool           `json:"review_complete"`
	ExactRequestBinding                bool           `json:"exact_request_binding"`
	FullRequestedCapacityAuthorization bool           `json:"full_requested_capacity_authorization"`
	AuthorizationDecisionSHA256        string         `json:"authorization_decision_sha256"`
	IndependentReviewSHA256            string         `json:"independent_review_sha256"`
	DevelopmentEvidenceOnly            bool           `json:"development_evidence_only"`
	OperationalCapacityUseAuthorized   bool           `json:"operational_capacity_use_authorized"`
	InstallationUseAuthorized          bool           `json:"installation_use_authorized"`
	RuntimeCapacityClaimed             bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized       bool           `json:"production_capacity_authorized"`
	FilesystemObservationAuthorized    bool           `json:"filesystem_observation_authorized"`
	FilesystemMutationAuthorized       bool           `json:"filesystem_mutation_authorized"`
	RuntimeActionAuthorized            bool           `json:"runtime_action_authorized"`
	DeletionAuthorized                 bool           `json:"deletion_authorized"`
	ProductionScopeIncluded            bool           `json:"production_scope_included"`
	Safety                             SafetyBoundary `json:"safety"`
	EvidenceSHA256                     string         `json:"evidence_sha256"`
}

type OperationalCapacityAuthorizationAdmission struct {
	SchemaVersion                              string         `json:"schema_version"`
	Event                                      int            `json:"event"`
	ParentEvent                                int            `json:"parent_event"`
	Event149RequestDocumentSHA256              string         `json:"event149_request_document_sha256"`
	Event149RequestSHA256                      string         `json:"event149_request_sha256"`
	Event148AdmissionDocumentSHA256            string         `json:"event148_admission_document_sha256"`
	Event148AdmissionSHA256                    string         `json:"event148_admission_sha256"`
	Event148AppliedCapacityBytes               uint64         `json:"event148_applied_capacity_bytes"`
	PlanningSubjectSHA256                      string         `json:"planning_subject_sha256"`
	AuthorizationEvidenceDocumentSHA256        string         `json:"authorization_evidence_document_sha256"`
	AuthorizationDecisionSHA256                string         `json:"authorization_decision_sha256"`
	IndependentReviewSHA256                    string         `json:"independent_review_sha256"`
	AuthorizationAuthorityID                   string         `json:"authorization_authority_id"`
	ReviewerID                                 string         `json:"reviewer_id"`
	AuthorizedOperationalCapacityBytes         uint64         `json:"authorized_operational_capacity_bytes"`
	AdmissionUnix                              int64          `json:"admission_unix"`
	FreshAuthorizationEvidence                 bool           `json:"fresh_authorization_evidence"`
	ExactRequestBinding                        bool           `json:"exact_request_binding"`
	FullRequestedCapacityAuthorization         bool           `json:"full_requested_capacity_authorization"`
	IndependentAuthorizationReview             bool           `json:"independent_authorization_review"`
	ExternalAuthorizationEvidenceAdmissible    bool           `json:"external_authorization_evidence_admissible"`
	OperationalCapacityUseAuthorizedByGate     bool           `json:"operational_capacity_use_authorized_by_gate"`
	CapacityUsableForInstallation              bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                     bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized               bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate       bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate         bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate              bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                   bool           `json:"deletion_authorized_by_gate"`
	SeparateOperationalCapacityUseGateRequired bool           `json:"separate_operational_capacity_use_gate_required"`
	DevelopmentEvidenceOnly                    bool           `json:"development_evidence_only"`
	PlanningOnly                               bool           `json:"planning_only"`
	ProductionScopeIncluded                    bool           `json:"production_scope_included"`
	Safety                                     SafetyBoundary `json:"safety"`
	AdmissionSHA256                            string         `json:"admission_sha256"`
}

// AdmitOperationalCapacityAuthorization validates short-lived, independently
// reviewed external authorization evidence for the exact Event149 request. The
// request must reconstruct from the exact Event148 application admission bytes.
// A successful admission records development evidence only; it still does not
// authorize operational use, installation, runtime action, or filesystem work.
func AdmitOperationalCapacityAuthorization(applicationRaw, requestRaw, evidenceRaw []byte, admissionUnix int64) (OperationalCapacityAuthorizationAdmission, error) {
	request, err := DecodeStrictJSONBytes[OperationalCapacityUseRequest](requestRaw)
	if err != nil {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("decode Event149 operational-capacity request: %w", err)
	}
	if request.SchemaVersion != OperationalCapacityUseRequestSchemaVersion || request.Event != OperationalCapacityUseRequestEventNumber || request.ParentEvent != OperationalCapacityUseRequestParentEventNumber {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("unexpected Event149 operational-capacity request identity")
	}
	if !validUpperSHA256(request.RequestSHA256) || request.RequestSHA256 != operationalCapacityUseRequestIdentity(request) {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("Event149 operational-capacity request semantic identity is invalid")
	}
	if !validUpperSHA256(request.Event148AdmissionDocumentSHA256) || !validUpperSHA256(request.Event148AdmissionSHA256) || !validUpperSHA256(request.PlanningSubjectSHA256) || request.RequestedOperationalCapacityBytes == 0 || !request.ExactApplicationBinding || !request.FullAppliedCapacityRequested || !request.ExternalOperationalAuthorizationRequired || !request.IndependentOperationalReviewRequired {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("Event149 operational-capacity request is incomplete")
	}
	if request.CapacityUsableForInstallation || request.RuntimeCapacityClaimed || request.ProductionCapacityAuthorized || request.FilesystemObservationPerformedByGate || request.FilesystemMutationAuthorizedByGate || request.RuntimeActionAuthorizedByGate || request.DeletionAuthorizedByGate || request.OperationalCapacityUseAuthorizedByGate || !request.DevelopmentEvidenceOnly || !request.PlanningOnly || request.ProductionScopeIncluded || safetyBoundaryOpened(request.Safety) {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("Event149 operational-capacity request widened operational authority")
	}
	if request.RequestUnix <= 0 || request.ExpiresAtUnix <= request.RequestUnix || request.RequestUnix > math.MaxInt64-MaxOperationalCapacityUseRequestTTLSeconds || request.ExpiresAtUnix-request.RequestUnix > MaxOperationalCapacityUseRequestTTLSeconds {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("Event149 operational-capacity request window is invalid")
	}

	expectedRequest, err := BuildOperationalCapacityUseRequest(applicationRaw, request.RequestUnix, request.ExpiresAtUnix)
	if err != nil {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("rebuild Event149 operational-capacity request from Event148 application: %w", err)
	}
	if request.RequestSHA256 != expectedRequest.RequestSHA256 ||
		request.Event148AdmissionDocumentSHA256 != expectedRequest.Event148AdmissionDocumentSHA256 ||
		request.Event148AdmissionSHA256 != expectedRequest.Event148AdmissionSHA256 ||
		request.PlanningSubjectSHA256 != expectedRequest.PlanningSubjectSHA256 ||
		request.RequestedOperationalCapacityBytes != expectedRequest.RequestedOperationalCapacityBytes {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("Event149 operational-capacity request does not reconstruct from the exact Event148 application")
	}

	evidence, err := DecodeStrictJSONBytes[OperationalCapacityAuthorizationEvidence](evidenceRaw)
	if err != nil {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("decode Event150 operational-capacity authorization evidence: %w", err)
	}
	if evidence.SchemaVersion != OperationalCapacityAuthorizationEvidenceSchemaVersion || evidence.Event != OperationalCapacityAuthorizationEventNumber || evidence.ParentEvent != OperationalCapacityAuthorizationParentEventNumber {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("unexpected Event150 authorization evidence identity")
	}
	if !validUpperSHA256(evidence.EvidenceSHA256) || evidence.EvidenceSHA256 != operationalCapacityAuthorizationEvidenceIdentity(evidence) {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("Event150 authorization evidence semantic identity is invalid")
	}
	requestDocumentSHA256 := upperSHA256Bytes(requestRaw)
	if evidence.Event149RequestDocumentSHA256 != requestDocumentSHA256 ||
		evidence.Event149RequestSHA256 != request.RequestSHA256 ||
		evidence.Event148AdmissionDocumentSHA256 != request.Event148AdmissionDocumentSHA256 ||
		evidence.Event148AdmissionSHA256 != request.Event148AdmissionSHA256 ||
		evidence.Event148AppliedCapacityBytes != request.RequestedOperationalCapacityBytes ||
		evidence.PlanningSubjectSHA256 != request.PlanningSubjectSHA256 ||
		!evidence.ExactRequestBinding {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("Event150 authorization evidence is not bound to the exact Event149 request")
	}
	if !validOpaqueID(evidence.AuthorizationAuthorityID) || !validOpaqueID(evidence.ReviewerID) || evidence.AuthorizationAuthorityID == evidence.ReviewerID {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("Event150 authorization authority and reviewer identities are invalid or not independent")
	}
	if evidence.AuthorizedOperationalCapacityBytes != request.RequestedOperationalCapacityBytes || !evidence.FullRequestedCapacityAuthorization {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("Event150 authorization must cover the exact full requested capacity")
	}
	if evidence.AuthorizedAtUnix < request.RequestUnix || evidence.AuthorizedAtUnix > request.ExpiresAtUnix || evidence.AuthorizedAtUnix <= 0 || evidence.ExpiresAtUnix <= evidence.AuthorizedAtUnix || evidence.AuthorizedAtUnix > math.MaxInt64-MaxOperationalCapacityAuthorizationTTLSeconds || evidence.ExpiresAtUnix-evidence.AuthorizedAtUnix > MaxOperationalCapacityAuthorizationTTLSeconds || evidence.ExpiresAtUnix > request.ExpiresAtUnix || admissionUnix < evidence.AuthorizedAtUnix || admissionUnix > evidence.ExpiresAtUnix {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("Event150 authorization evidence freshness window is invalid")
	}
	if evidence.Synthetic || evidence.Revoked || !evidence.ReviewComplete || !evidence.DevelopmentEvidenceOnly || evidence.OperationalCapacityUseAuthorized || evidence.InstallationUseAuthorized || evidence.RuntimeCapacityClaimed || evidence.ProductionCapacityAuthorized || evidence.FilesystemObservationAuthorized || evidence.FilesystemMutationAuthorized || evidence.RuntimeActionAuthorized || evidence.DeletionAuthorized || evidence.ProductionScopeIncluded || safetyBoundaryOpened(evidence.Safety) {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("Event150 authorization evidence boundary is invalid")
	}

	protectedEvidence := map[string]struct{}{
		requestDocumentSHA256:                   {},
		request.RequestSHA256:                   {},
		request.Event148AdmissionDocumentSHA256: {},
		request.Event148AdmissionSHA256:         {},
		request.PlanningSubjectSHA256:           {},
	}
	for _, evidenceSHA := range []string{evidence.AuthorizationDecisionSHA256, evidence.IndependentReviewSHA256} {
		if !validUpperSHA256(evidenceSHA) {
			return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("Event150 authorization evidence contains an invalid evidence identity")
		}
		if _, reused := protectedEvidence[evidenceSHA]; reused {
			return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("Event150 authorization evidence reuses upstream request or application evidence")
		}
	}
	if evidence.AuthorizationDecisionSHA256 == evidence.IndependentReviewSHA256 {
		return OperationalCapacityAuthorizationAdmission{}, fmt.Errorf("Event150 authorization decision and independent review evidence are not distinct")
	}

	result := OperationalCapacityAuthorizationAdmission{
		SchemaVersion:                              OperationalCapacityAuthorizationAdmissionSchemaVersion,
		Event:                                      OperationalCapacityAuthorizationEventNumber,
		ParentEvent:                                OperationalCapacityAuthorizationParentEventNumber,
		Event149RequestDocumentSHA256:              requestDocumentSHA256,
		Event149RequestSHA256:                      request.RequestSHA256,
		Event148AdmissionDocumentSHA256:            request.Event148AdmissionDocumentSHA256,
		Event148AdmissionSHA256:                    request.Event148AdmissionSHA256,
		Event148AppliedCapacityBytes:               request.RequestedOperationalCapacityBytes,
		PlanningSubjectSHA256:                      request.PlanningSubjectSHA256,
		AuthorizationEvidenceDocumentSHA256:        upperSHA256Bytes(evidenceRaw),
		AuthorizationDecisionSHA256:                evidence.AuthorizationDecisionSHA256,
		IndependentReviewSHA256:                    evidence.IndependentReviewSHA256,
		AuthorizationAuthorityID:                   evidence.AuthorizationAuthorityID,
		ReviewerID:                                 evidence.ReviewerID,
		AuthorizedOperationalCapacityBytes:         evidence.AuthorizedOperationalCapacityBytes,
		AdmissionUnix:                              admissionUnix,
		FreshAuthorizationEvidence:                 true,
		ExactRequestBinding:                        true,
		FullRequestedCapacityAuthorization:         true,
		IndependentAuthorizationReview:             true,
		ExternalAuthorizationEvidenceAdmissible:    true,
		OperationalCapacityUseAuthorizedByGate:     false,
		CapacityUsableForInstallation:              false,
		RuntimeCapacityClaimed:                     false,
		ProductionCapacityAuthorized:               false,
		FilesystemObservationPerformedByGate:       false,
		FilesystemMutationAuthorizedByGate:         false,
		RuntimeActionAuthorizedByGate:              false,
		DeletionAuthorizedByGate:                   false,
		SeparateOperationalCapacityUseGateRequired: true,
		DevelopmentEvidenceOnly:                    true,
		PlanningOnly:                               true,
		ProductionScopeIncluded:                    false,
		Safety:                                     SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.AdmissionSHA256 = operationalCapacityAuthorizationAdmissionIdentity(result)
	return result, nil
}

func operationalCapacityAuthorizationEvidenceIdentity(evidence OperationalCapacityAuthorizationEvidence) string {
	copyEvidence := evidence
	copyEvidence.EvidenceSHA256 = ""
	encoded, err := json.Marshal(copyEvidence)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func operationalCapacityAuthorizationAdmissionIdentity(admission OperationalCapacityAuthorizationAdmission) string {
	copyAdmission := admission
	copyAdmission.AdmissionSHA256 = ""
	encoded, err := json.Marshal(copyAdmission)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
