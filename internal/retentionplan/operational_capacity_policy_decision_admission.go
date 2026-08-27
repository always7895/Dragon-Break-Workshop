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
	OperationalCapacityPolicyDecisionEvidenceSchemaVersion        = "modops.event156-operational-capacity-policy-decision-evidence.v1"
	OperationalCapacityPolicyDecisionAdmissionSchemaVersion       = "modops.event156-operational-capacity-policy-decision-admission.v1"
	OperationalCapacityPolicyDecisionEventNumber                  = 156
	OperationalCapacityPolicyDecisionParentEventNumber            = 155
	OperationalCapacityPolicyDecisionMaxTTLSeconds          int64 = 120
)

type OperationalCapacityPolicyDecisionEvidence struct {
	SchemaVersion                                  string         `json:"schema_version"`
	Event                                          int            `json:"event"`
	ParentEvent                                    int            `json:"parent_event"`
	Event155RequestDocumentSHA256                  string         `json:"event155_request_document_sha256"`
	Event155RequestSHA256                          string         `json:"event155_request_sha256"`
	Event154BlockadeDocumentSHA256                 string         `json:"event154_blockade_document_sha256"`
	Event154BlockadeSHA256                         string         `json:"event154_blockade_sha256"`
	PlanningSubjectSHA256                          string         `json:"planning_subject_sha256"`
	AuthorizedOperationalCapacityBytes             uint64         `json:"authorized_operational_capacity_bytes"`
	RequestedPolicyScope                           string         `json:"requested_policy_scope"`
	PolicyAuthorityID                              string         `json:"policy_authority_id"`
	ReviewerID                                     string         `json:"reviewer_id"`
	DecidedAtUnix                                  int64          `json:"decided_at_unix"`
	ExpiresAtUnix                                  int64          `json:"expires_at_unix"`
	Synthetic                                      bool           `json:"synthetic"`
	Revoked                                        bool           `json:"revoked"`
	ReviewComplete                                 bool           `json:"review_complete"`
	ExactPolicyChangeRequestBinding                bool           `json:"exact_policy_change_request_binding"`
	FutureBoundedGateEligibilityApproved           bool           `json:"future_bounded_gate_eligibility_approved"`
	FreshOperationalUseAuthorizationStillRequired bool           `json:"fresh_operational_use_authorization_still_required"`
	IndependentOperationalAuthorizationReview      bool           `json:"independent_operational_authorization_review_required"`
	SeparateOperationalCapacityUseGateRequired     bool           `json:"separate_operational_capacity_use_gate_required"`
	DecisionEvidenceSHA256                         string         `json:"decision_evidence_sha256"`
	IndependentReviewSHA256                        string         `json:"independent_review_sha256"`
	DevelopmentEvidenceOnly                        bool           `json:"development_evidence_only"`
	PolicyChangeApplied                            bool           `json:"policy_change_applied"`
	OperationalCapacityUseAuthorized               bool           `json:"operational_capacity_use_authorized"`
	InstallationUseAuthorized                      bool           `json:"installation_use_authorized"`
	RuntimeCapacityClaimed                         bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                   bool           `json:"production_capacity_authorized"`
	FilesystemObservationAuthorized                bool           `json:"filesystem_observation_authorized"`
	FilesystemMutationAuthorized                   bool           `json:"filesystem_mutation_authorized"`
	RuntimeActionAuthorized                        bool           `json:"runtime_action_authorized"`
	DeletionAuthorized                             bool           `json:"deletion_authorized"`
	ProductionScopeIncluded                        bool           `json:"production_scope_included"`
	Safety                                         SafetyBoundary `json:"safety"`
	EvidenceSHA256                                 string         `json:"evidence_sha256"`
}

type OperationalCapacityPolicyDecisionAdmission struct {
	SchemaVersion                                  string         `json:"schema_version"`
	Event                                          int            `json:"event"`
	ParentEvent                                    int            `json:"parent_event"`
	Event155RequestDocumentSHA256                  string         `json:"event155_request_document_sha256"`
	Event155RequestSHA256                          string         `json:"event155_request_sha256"`
	Event154BlockadeDocumentSHA256                 string         `json:"event154_blockade_document_sha256"`
	Event154BlockadeSHA256                         string         `json:"event154_blockade_sha256"`
	PlanningSubjectSHA256                          string         `json:"planning_subject_sha256"`
	AuthorizedOperationalCapacityBytes             uint64         `json:"authorized_operational_capacity_bytes"`
	RequestedPolicyScope                           string         `json:"requested_policy_scope"`
	PolicyDecisionEvidenceDocumentSHA256           string         `json:"policy_decision_evidence_document_sha256"`
	DecisionEvidenceSHA256                         string         `json:"decision_evidence_sha256"`
	IndependentReviewSHA256                        string         `json:"independent_review_sha256"`
	PolicyAuthorityID                              string         `json:"policy_authority_id"`
	ReviewerID                                     string         `json:"reviewer_id"`
	AdmissionUnix                                  int64          `json:"admission_unix"`
	ExactEvent155RequestReconstruction             bool           `json:"exact_event155_request_reconstruction"`
	ExactPolicyDecisionEvidenceBinding             bool           `json:"exact_policy_decision_evidence_binding"`
	IndependentPolicyDecisionReview                bool           `json:"independent_policy_decision_review"`
	ExternalPolicyDecisionEvidenceAdmissible       bool           `json:"external_policy_decision_evidence_admissible"`
	FutureBoundedGateEligibilityDecisionRecorded  bool           `json:"future_bounded_gate_eligibility_decision_recorded"`
	FreshOperationalUseAuthorizationStillRequired bool           `json:"fresh_operational_use_authorization_still_required"`
	IndependentOperationalAuthorizationReview      bool           `json:"independent_operational_authorization_review_required"`
	SeparateOperationalCapacityUseGateRequired     bool           `json:"separate_operational_capacity_use_gate_required"`
	PolicyChangeAppliedByGate                      bool           `json:"policy_change_applied_by_gate"`
	OperationalCapacityUseAuthorizedByGate         bool           `json:"operational_capacity_use_authorized_by_gate"`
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
	AdmissionSHA256                                string         `json:"admission_sha256"`
}

// AdmitOperationalCapacityPolicyDecision validates a separately produced,
// independently reviewed policy-decision evidence document for the exact
// Event155 request. A successful admission records only development evidence
// that future bounded-gate eligibility was independently approved. It does not
// apply a policy change and never authorizes operational capacity use,
// installation, runtime claims, filesystem action, deletion, or production.
func AdmitOperationalCapacityPolicyDecision(blockadeRaw, requestRaw, evidenceRaw []byte, admissionUnix int64) (OperationalCapacityPolicyDecisionAdmission, error) {
	request, err := DecodeStrictJSONBytes[OperationalCapacityPolicyChangeRequest](requestRaw)
	if err != nil {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("decode Event155 operational-capacity policy-change request: %w", err)
	}
	if request.SchemaVersion != OperationalCapacityPolicyChangeRequestSchemaVersion || request.Event != OperationalCapacityPolicyChangeRequestEventNumber || request.ParentEvent != OperationalCapacityPolicyChangeRequestParentEventNumber {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("unexpected Event155 policy-change request identity")
	}
	if !validUpperSHA256(request.RequestSHA256) || request.RequestSHA256 != operationalCapacityPolicyChangeRequestIdentity(request) {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("Event155 policy-change request semantic identity is invalid")
	}
	if !validUpperSHA256(request.Event154BlockadeDocumentSHA256) || !validUpperSHA256(request.Event154BlockadeSHA256) || !validUpperSHA256(request.PlanningSubjectSHA256) || request.AuthorizedOperationalCapacityBytes == 0 || request.RequestedPolicyScope != OperationalCapacityPolicyChangeRequestedScope {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("Event155 policy-change request bindings are incomplete")
	}
	if !request.ExactEvent154BlockadeBinding || request.UpstreamAuthorizationFreshnessExtended || !request.ExplicitPolicyDecisionRequired || !request.FreshOperationalUseAuthorizationStillRequired || !request.IndependentPolicyDecisionRequired || !request.IndependentOperationalAuthorizationReviewNeeded || !request.SeparateOperationalCapacityUseGateRequired || !request.RequestAdmissibleAsDevelopmentEvidence {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("Event155 policy-change request prerequisites are incomplete")
	}
	if request.PolicyChangeGrantedByGate || request.OperationalCapacityUseAuthorized || request.CapacityUsableForInstallation || request.RuntimeCapacityClaimed || request.ProductionCapacityAuthorized || request.FilesystemObservationPerformedByGate || request.FilesystemMutationAuthorizedByGate || request.RuntimeActionAuthorizedByGate || request.DeletionAuthorizedByGate || !request.DevelopmentEvidenceOnly || !request.PlanningOnly || request.ProductionScopeIncluded || safetyBoundaryOpened(request.Safety) {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("Event155 policy-change request widened operational authority")
	}
	if request.RequestUnix <= 0 || request.ExpiresUnix <= request.RequestUnix || request.RequestUnix > math.MaxInt64-OperationalCapacityPolicyChangeRequestMaxTTLSeconds || request.ExpiresUnix-request.RequestUnix > OperationalCapacityPolicyChangeRequestMaxTTLSeconds {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("Event155 policy-change request window is invalid")
	}

	expectedRequest, err := BuildOperationalCapacityPolicyChangeRequest(blockadeRaw, request.RequestUnix, request.ExpiresUnix-request.RequestUnix)
	if err != nil {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("rebuild Event155 policy-change request from Event154 blockade: %w", err)
	}
	if request.RequestSHA256 != expectedRequest.RequestSHA256 || request.Event154BlockadeDocumentSHA256 != expectedRequest.Event154BlockadeDocumentSHA256 || request.Event154BlockadeSHA256 != expectedRequest.Event154BlockadeSHA256 || request.PlanningSubjectSHA256 != expectedRequest.PlanningSubjectSHA256 || request.AuthorizedOperationalCapacityBytes != expectedRequest.AuthorizedOperationalCapacityBytes || request.RequestedPolicyScope != expectedRequest.RequestedPolicyScope {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("Event155 policy-change request does not reconstruct from the exact Event154 blockade")
	}

	evidence, err := DecodeStrictJSONBytes[OperationalCapacityPolicyDecisionEvidence](evidenceRaw)
	if err != nil {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("decode Event156 policy-decision evidence: %w", err)
	}
	if evidence.SchemaVersion != OperationalCapacityPolicyDecisionEvidenceSchemaVersion || evidence.Event != OperationalCapacityPolicyDecisionEventNumber || evidence.ParentEvent != OperationalCapacityPolicyDecisionParentEventNumber {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("unexpected Event156 policy-decision evidence identity")
	}
	if !validUpperSHA256(evidence.EvidenceSHA256) || evidence.EvidenceSHA256 != operationalCapacityPolicyDecisionEvidenceIdentity(evidence) {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("Event156 policy-decision evidence semantic identity is invalid")
	}
	requestDocumentSHA256 := upperSHA256Bytes(requestRaw)
	if evidence.Event155RequestDocumentSHA256 != requestDocumentSHA256 || evidence.Event155RequestSHA256 != request.RequestSHA256 || evidence.Event154BlockadeDocumentSHA256 != request.Event154BlockadeDocumentSHA256 || evidence.Event154BlockadeSHA256 != request.Event154BlockadeSHA256 || evidence.PlanningSubjectSHA256 != request.PlanningSubjectSHA256 || evidence.AuthorizedOperationalCapacityBytes != request.AuthorizedOperationalCapacityBytes || evidence.RequestedPolicyScope != request.RequestedPolicyScope || !evidence.ExactPolicyChangeRequestBinding {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("Event156 policy-decision evidence is not bound to the exact Event155 request")
	}
	if !validOpaqueID(evidence.PolicyAuthorityID) || !validOpaqueID(evidence.ReviewerID) || evidence.PolicyAuthorityID == evidence.ReviewerID {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("Event156 policy authority and reviewer identities are invalid or not independent")
	}
	if evidence.DecidedAtUnix < request.RequestUnix || evidence.DecidedAtUnix > request.ExpiresUnix || evidence.DecidedAtUnix <= 0 || evidence.ExpiresAtUnix <= evidence.DecidedAtUnix || evidence.DecidedAtUnix > math.MaxInt64-OperationalCapacityPolicyDecisionMaxTTLSeconds || evidence.ExpiresAtUnix-evidence.DecidedAtUnix > OperationalCapacityPolicyDecisionMaxTTLSeconds || evidence.ExpiresAtUnix > request.ExpiresUnix || admissionUnix < evidence.DecidedAtUnix || admissionUnix > evidence.ExpiresAtUnix {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("Event156 policy-decision evidence freshness window is invalid")
	}
	if evidence.Synthetic || evidence.Revoked || !evidence.ReviewComplete || !evidence.FutureBoundedGateEligibilityApproved || !evidence.FreshOperationalUseAuthorizationStillRequired || !evidence.IndependentOperationalAuthorizationReview || !evidence.SeparateOperationalCapacityUseGateRequired || !evidence.DevelopmentEvidenceOnly || evidence.PolicyChangeApplied || evidence.OperationalCapacityUseAuthorized || evidence.InstallationUseAuthorized || evidence.RuntimeCapacityClaimed || evidence.ProductionCapacityAuthorized || evidence.FilesystemObservationAuthorized || evidence.FilesystemMutationAuthorized || evidence.RuntimeActionAuthorized || evidence.DeletionAuthorized || evidence.ProductionScopeIncluded || safetyBoundaryOpened(evidence.Safety) {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("Event156 policy-decision evidence boundary is invalid")
	}

	protectedEvidence := map[string]struct{}{
		requestDocumentSHA256:               {},
		request.RequestSHA256:               {},
		request.Event154BlockadeDocumentSHA256: {},
		request.Event154BlockadeSHA256:       {},
		request.PlanningSubjectSHA256:        {},
	}
	for _, evidenceSHA := range []string{evidence.DecisionEvidenceSHA256, evidence.IndependentReviewSHA256} {
		if !validUpperSHA256(evidenceSHA) {
			return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("Event156 policy-decision evidence contains an invalid evidence identity")
		}
		if _, reused := protectedEvidence[evidenceSHA]; reused {
			return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("Event156 policy-decision evidence reuses protected upstream evidence")
		}
	}
	if evidence.DecisionEvidenceSHA256 == evidence.IndependentReviewSHA256 {
		return OperationalCapacityPolicyDecisionAdmission{}, fmt.Errorf("Event156 decision and independent review evidence are not distinct")
	}

	result := OperationalCapacityPolicyDecisionAdmission{
		SchemaVersion:                                  OperationalCapacityPolicyDecisionAdmissionSchemaVersion,
		Event:                                          OperationalCapacityPolicyDecisionEventNumber,
		ParentEvent:                                    OperationalCapacityPolicyDecisionParentEventNumber,
		Event155RequestDocumentSHA256:                  requestDocumentSHA256,
		Event155RequestSHA256:                          request.RequestSHA256,
		Event154BlockadeDocumentSHA256:                 request.Event154BlockadeDocumentSHA256,
		Event154BlockadeSHA256:                         request.Event154BlockadeSHA256,
		PlanningSubjectSHA256:                          request.PlanningSubjectSHA256,
		AuthorizedOperationalCapacityBytes:             request.AuthorizedOperationalCapacityBytes,
		RequestedPolicyScope:                           request.RequestedPolicyScope,
		PolicyDecisionEvidenceDocumentSHA256:           upperSHA256Bytes(evidenceRaw),
		DecisionEvidenceSHA256:                         evidence.DecisionEvidenceSHA256,
		IndependentReviewSHA256:                        evidence.IndependentReviewSHA256,
		PolicyAuthorityID:                              evidence.PolicyAuthorityID,
		ReviewerID:                                     evidence.ReviewerID,
		AdmissionUnix:                                  admissionUnix,
		ExactEvent155RequestReconstruction:             true,
		ExactPolicyDecisionEvidenceBinding:             true,
		IndependentPolicyDecisionReview:                true,
		ExternalPolicyDecisionEvidenceAdmissible:       true,
		FutureBoundedGateEligibilityDecisionRecorded:  true,
		FreshOperationalUseAuthorizationStillRequired: true,
		IndependentOperationalAuthorizationReview:      true,
		SeparateOperationalCapacityUseGateRequired:     true,
		PolicyChangeAppliedByGate:                      false,
		OperationalCapacityUseAuthorizedByGate:         false,
		CapacityUsableForInstallation:                  false,
		RuntimeCapacityClaimed:                         false,
		ProductionCapacityAuthorized:                   false,
		FilesystemObservationPerformedByGate:           false,
		FilesystemMutationAuthorizedByGate:             false,
		RuntimeActionAuthorizedByGate:                  false,
		DeletionAuthorizedByGate:                       false,
		DevelopmentEvidenceOnly:                        true,
		PlanningOnly:                                   true,
		ProductionScopeIncluded:                        false,
		Safety:                                         SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.AdmissionSHA256 = operationalCapacityPolicyDecisionAdmissionIdentity(result)
	return result, nil
}

func operationalCapacityPolicyDecisionEvidenceIdentity(evidence OperationalCapacityPolicyDecisionEvidence) string {
	copyEvidence := evidence
	copyEvidence.EvidenceSHA256 = ""
	encoded, err := json.Marshal(copyEvidence)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func operationalCapacityPolicyDecisionAdmissionIdentity(admission OperationalCapacityPolicyDecisionAdmission) string {
	copyAdmission := admission
	copyAdmission.AdmissionSHA256 = ""
	encoded, err := json.Marshal(copyAdmission)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
