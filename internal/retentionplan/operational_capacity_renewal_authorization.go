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
	OperationalCapacityRenewalAuthorizationEvidenceSchemaVersion        = "modops.event153-operational-capacity-renewal-authorization-evidence.v1"
	OperationalCapacityRenewalAuthorizationAdmissionSchemaVersion       = "modops.event153-operational-capacity-renewal-authorization-admission.v1"
	OperationalCapacityRenewalAuthorizationEventNumber                  = 153
	OperationalCapacityRenewalAuthorizationParentEventNumber            = 152
	MaxOperationalCapacityRenewalAuthorizationTTLSeconds          int64 = 120
)

type OperationalCapacityRenewalAuthorizationEvidence struct {
	SchemaVersion                         string         `json:"schema_version"`
	Event                                 int            `json:"event"`
	ParentEvent                           int            `json:"parent_event"`
	Event152RequestDocumentSHA256         string         `json:"event152_request_document_sha256"`
	Event152RequestSHA256                 string         `json:"event152_request_sha256"`
	Event151ClosureDocumentSHA256         string         `json:"event151_closure_document_sha256"`
	Event151ClosureSHA256                 string         `json:"event151_closure_sha256"`
	AuthorizedOperationalCapacityBytes    uint64         `json:"authorized_operational_capacity_bytes"`
	PlanningSubjectSHA256                 string         `json:"planning_subject_sha256"`
	AuthorizationAuthorityID              string         `json:"authorization_authority_id"`
	ReviewerID                            string         `json:"reviewer_id"`
	AuthorizedAtUnix                      int64          `json:"authorized_at_unix"`
	ExpiresAtUnix                         int64          `json:"expires_at_unix"`
	Synthetic                             bool           `json:"synthetic"`
	Revoked                               bool           `json:"revoked"`
	ReviewComplete                        bool           `json:"review_complete"`
	ExactRenewalRequestBinding            bool           `json:"exact_renewal_request_binding"`
	FullRequestedCapacityAuthorization    bool           `json:"full_requested_capacity_authorization"`
	AuthorizationDecisionSHA256           string         `json:"authorization_decision_sha256"`
	IndependentReviewSHA256               string         `json:"independent_review_sha256"`
	ExplicitPolicyChangeStillRequired     bool           `json:"explicit_policy_change_still_required"`
	DevelopmentEvidenceOnly               bool           `json:"development_evidence_only"`
	OperationalCapacityUseAuthorized      bool           `json:"operational_capacity_use_authorized"`
	InstallationUseAuthorized             bool           `json:"installation_use_authorized"`
	RuntimeCapacityClaimed                bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized          bool           `json:"production_capacity_authorized"`
	FilesystemObservationAuthorized       bool           `json:"filesystem_observation_authorized"`
	FilesystemMutationAuthorized          bool           `json:"filesystem_mutation_authorized"`
	RuntimeActionAuthorized               bool           `json:"runtime_action_authorized"`
	DeletionAuthorized                    bool           `json:"deletion_authorized"`
	ProductionScopeIncluded               bool           `json:"production_scope_included"`
	Safety                                SafetyBoundary `json:"safety"`
	EvidenceSHA256                        string         `json:"evidence_sha256"`
}

type OperationalCapacityRenewalAuthorizationAdmission struct {
	SchemaVersion                              string         `json:"schema_version"`
	Event                                      int            `json:"event"`
	ParentEvent                                int            `json:"parent_event"`
	Event152RequestDocumentSHA256              string         `json:"event152_request_document_sha256"`
	Event152RequestSHA256                      string         `json:"event152_request_sha256"`
	Event151ClosureDocumentSHA256              string         `json:"event151_closure_document_sha256"`
	Event151ClosureSHA256                      string         `json:"event151_closure_sha256"`
	PlanningSubjectSHA256                      string         `json:"planning_subject_sha256"`
	AuthorizationEvidenceDocumentSHA256        string         `json:"authorization_evidence_document_sha256"`
	AuthorizationDecisionSHA256                string         `json:"authorization_decision_sha256"`
	IndependentReviewSHA256                    string         `json:"independent_review_sha256"`
	AuthorizationAuthorityID                   string         `json:"authorization_authority_id"`
	ReviewerID                                 string         `json:"reviewer_id"`
	AuthorizedOperationalCapacityBytes         uint64         `json:"authorized_operational_capacity_bytes"`
	AdmissionUnix                              int64          `json:"admission_unix"`
	FreshExternalAuthorizationEvidence         bool           `json:"fresh_external_authorization_evidence"`
	ExactRenewalRequestBinding                 bool           `json:"exact_renewal_request_binding"`
	ExactEvent151ClosureReconstruction         bool           `json:"exact_event151_closure_reconstruction"`
	FullRequestedCapacityAuthorization         bool           `json:"full_requested_capacity_authorization"`
	IndependentAuthorizationReview             bool           `json:"independent_authorization_review"`
	ExternalAuthorizationEvidenceAdmissible    bool           `json:"external_authorization_evidence_admissible"`
	ExplicitPolicyChangeStillRequired          bool           `json:"explicit_policy_change_still_required"`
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

// AdmitOperationalCapacityRenewalAuthorization validates fresh, independently
// reviewed external authorization evidence for the exact Event152 renewal
// request. The request is rebuilt from the exact Event151 closure bytes before
// evidence is admitted. A successful result remains development evidence only:
// operational use still requires a separate explicit policy change and gate.
func AdmitOperationalCapacityRenewalAuthorization(closureRaw, requestRaw, evidenceRaw []byte, admissionUnix int64) (OperationalCapacityRenewalAuthorizationAdmission, error) {
	request, err := DecodeStrictJSONBytes[OperationalCapacityRenewalRequest](requestRaw)
	if err != nil {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("decode Event152 operational-capacity renewal request: %w", err)
	}
	if request.SchemaVersion != OperationalCapacityRenewalRequestSchemaVersion || request.Event != OperationalCapacityRenewalRequestEventNumber || request.ParentEvent != OperationalCapacityRenewalRequestParentEventNumber {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("unexpected Event152 renewal request identity")
	}
	if !validUpperSHA256(request.RequestSHA256) || request.RequestSHA256 != operationalCapacityRenewalRequestIdentity(request) {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("Event152 renewal request semantic identity is invalid")
	}
	if !validUpperSHA256(request.Event151ClosureDocumentSHA256) || !validUpperSHA256(request.Event151ClosureSHA256) || !validUpperSHA256(request.PlanningSubjectSHA256) || request.AuthorizedOperationalCapacityBytes == 0 || !request.ExactEvent151ClosureBinding || !request.FullAuthorizedCapacityPreserved || !request.FreshExternalAuthorizationRequired || !request.IndependentReviewRequired || !request.ExplicitPolicyChangeRequiredBeforeOperationalUse || !request.RequestAdmissibleAsDevelopmentEvidence {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("Event152 renewal request is incomplete")
	}
	if request.OperationalCapacityUseAuthorized || request.CapacityUsableForInstallation || request.RuntimeCapacityClaimed || request.ProductionCapacityAuthorized || request.FilesystemObservationPerformedByGate || request.FilesystemMutationAuthorizedByGate || request.RuntimeActionAuthorizedByGate || request.DeletionAuthorizedByGate || !request.DevelopmentEvidenceOnly || !request.PlanningOnly || request.ProductionScopeIncluded || safetyBoundaryOpened(request.Safety) {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("Event152 renewal request widened operational authority")
	}
	if request.RequestUnix <= 0 || request.ExpiresUnix <= request.RequestUnix || request.RequestUnix > math.MaxInt64-OperationalCapacityRenewalRequestMaxTTLSeconds || request.ExpiresUnix-request.RequestUnix > OperationalCapacityRenewalRequestMaxTTLSeconds {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("Event152 renewal request window is invalid")
	}

	expectedRequest, err := BuildOperationalCapacityRenewalRequest(closureRaw, request.RequestUnix, request.ExpiresUnix-request.RequestUnix)
	if err != nil {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("rebuild Event152 renewal request from Event151 closure: %w", err)
	}
	if request.RequestSHA256 != expectedRequest.RequestSHA256 ||
		request.Event151ClosureDocumentSHA256 != expectedRequest.Event151ClosureDocumentSHA256 ||
		request.Event151ClosureSHA256 != expectedRequest.Event151ClosureSHA256 ||
		request.PlanningSubjectSHA256 != expectedRequest.PlanningSubjectSHA256 ||
		request.AuthorizedOperationalCapacityBytes != expectedRequest.AuthorizedOperationalCapacityBytes {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("Event152 renewal request does not reconstruct from the exact Event151 closure")
	}

	evidence, err := DecodeStrictJSONBytes[OperationalCapacityRenewalAuthorizationEvidence](evidenceRaw)
	if err != nil {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("decode Event153 renewal authorization evidence: %w", err)
	}
	if evidence.SchemaVersion != OperationalCapacityRenewalAuthorizationEvidenceSchemaVersion || evidence.Event != OperationalCapacityRenewalAuthorizationEventNumber || evidence.ParentEvent != OperationalCapacityRenewalAuthorizationParentEventNumber {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("unexpected Event153 renewal authorization evidence identity")
	}
	if !validUpperSHA256(evidence.EvidenceSHA256) || evidence.EvidenceSHA256 != operationalCapacityRenewalAuthorizationEvidenceIdentity(evidence) {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("Event153 renewal authorization evidence semantic identity is invalid")
	}
	requestDocumentSHA256 := upperSHA256Bytes(requestRaw)
	if evidence.Event152RequestDocumentSHA256 != requestDocumentSHA256 ||
		evidence.Event152RequestSHA256 != request.RequestSHA256 ||
		evidence.Event151ClosureDocumentSHA256 != request.Event151ClosureDocumentSHA256 ||
		evidence.Event151ClosureSHA256 != request.Event151ClosureSHA256 ||
		evidence.AuthorizedOperationalCapacityBytes != request.AuthorizedOperationalCapacityBytes ||
		evidence.PlanningSubjectSHA256 != request.PlanningSubjectSHA256 ||
		!evidence.ExactRenewalRequestBinding {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("Event153 renewal authorization evidence is not bound to the exact Event152 request")
	}
	if !validOpaqueID(evidence.AuthorizationAuthorityID) || !validOpaqueID(evidence.ReviewerID) || evidence.AuthorizationAuthorityID == evidence.ReviewerID {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("Event153 authorization authority and reviewer identities are invalid or not independent")
	}
	if !evidence.FullRequestedCapacityAuthorization {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("Event153 authorization must cover the exact full requested capacity")
	}
	if evidence.AuthorizedAtUnix < request.RequestUnix || evidence.AuthorizedAtUnix > request.ExpiresUnix || evidence.AuthorizedAtUnix <= 0 || evidence.ExpiresAtUnix <= evidence.AuthorizedAtUnix || evidence.AuthorizedAtUnix > math.MaxInt64-MaxOperationalCapacityRenewalAuthorizationTTLSeconds || evidence.ExpiresAtUnix-evidence.AuthorizedAtUnix > MaxOperationalCapacityRenewalAuthorizationTTLSeconds || evidence.ExpiresAtUnix > request.ExpiresUnix || admissionUnix < evidence.AuthorizedAtUnix || admissionUnix > evidence.ExpiresAtUnix {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("Event153 renewal authorization evidence freshness window is invalid")
	}
	if evidence.Synthetic || evidence.Revoked || !evidence.ReviewComplete || !evidence.ExplicitPolicyChangeStillRequired || !evidence.DevelopmentEvidenceOnly || evidence.OperationalCapacityUseAuthorized || evidence.InstallationUseAuthorized || evidence.RuntimeCapacityClaimed || evidence.ProductionCapacityAuthorized || evidence.FilesystemObservationAuthorized || evidence.FilesystemMutationAuthorized || evidence.RuntimeActionAuthorized || evidence.DeletionAuthorized || evidence.ProductionScopeIncluded || safetyBoundaryOpened(evidence.Safety) {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("Event153 renewal authorization evidence boundary is invalid")
	}

	protectedEvidence := map[string]struct{}{
		requestDocumentSHA256:                {},
		request.RequestSHA256:                {},
		request.Event151ClosureDocumentSHA256: {},
		request.Event151ClosureSHA256:         {},
		request.PlanningSubjectSHA256:         {},
	}
	for _, evidenceSHA := range []string{evidence.AuthorizationDecisionSHA256, evidence.IndependentReviewSHA256} {
		if !validUpperSHA256(evidenceSHA) {
			return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("Event153 renewal authorization evidence contains an invalid evidence identity")
		}
		if _, reused := protectedEvidence[evidenceSHA]; reused {
			return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("Event153 renewal authorization evidence reuses protected upstream evidence")
		}
	}
	if evidence.AuthorizationDecisionSHA256 == evidence.IndependentReviewSHA256 {
		return OperationalCapacityRenewalAuthorizationAdmission{}, fmt.Errorf("Event153 authorization decision and independent review evidence are not distinct")
	}

	result := OperationalCapacityRenewalAuthorizationAdmission{
		SchemaVersion:                              OperationalCapacityRenewalAuthorizationAdmissionSchemaVersion,
		Event:                                      OperationalCapacityRenewalAuthorizationEventNumber,
		ParentEvent:                                OperationalCapacityRenewalAuthorizationParentEventNumber,
		Event152RequestDocumentSHA256:              requestDocumentSHA256,
		Event152RequestSHA256:                      request.RequestSHA256,
		Event151ClosureDocumentSHA256:              request.Event151ClosureDocumentSHA256,
		Event151ClosureSHA256:                      request.Event151ClosureSHA256,
		PlanningSubjectSHA256:                      request.PlanningSubjectSHA256,
		AuthorizationEvidenceDocumentSHA256:        upperSHA256Bytes(evidenceRaw),
		AuthorizationDecisionSHA256:                evidence.AuthorizationDecisionSHA256,
		IndependentReviewSHA256:                    evidence.IndependentReviewSHA256,
		AuthorizationAuthorityID:                   evidence.AuthorizationAuthorityID,
		ReviewerID:                                 evidence.ReviewerID,
		AuthorizedOperationalCapacityBytes:         evidence.AuthorizedOperationalCapacityBytes,
		AdmissionUnix:                              admissionUnix,
		FreshExternalAuthorizationEvidence:         true,
		ExactRenewalRequestBinding:                 true,
		ExactEvent151ClosureReconstruction:         true,
		FullRequestedCapacityAuthorization:         true,
		IndependentAuthorizationReview:             true,
		ExternalAuthorizationEvidenceAdmissible:    true,
		ExplicitPolicyChangeStillRequired:          true,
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
	result.AdmissionSHA256 = operationalCapacityRenewalAuthorizationAdmissionIdentity(result)
	return result, nil
}

func operationalCapacityRenewalAuthorizationEvidenceIdentity(evidence OperationalCapacityRenewalAuthorizationEvidence) string {
	copyEvidence := evidence
	copyEvidence.EvidenceSHA256 = ""
	encoded, err := json.Marshal(copyEvidence)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func operationalCapacityRenewalAuthorizationAdmissionIdentity(admission OperationalCapacityRenewalAuthorizationAdmission) string {
	copyAdmission := admission
	copyAdmission.AdmissionSHA256 = ""
	encoded, err := json.Marshal(copyAdmission)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
