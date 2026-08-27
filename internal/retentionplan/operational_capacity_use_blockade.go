package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"
)

const (
	OperationalCapacityUseBlockadeSchemaVersion     = "modops.event154-operational-capacity-use-blockade.v1"
	OperationalCapacityUseBlockadeEventNumber       = 154
	OperationalCapacityUseBlockadeParentEventNumber = 153
)

type OperationalCapacityUseBlockade struct {
	SchemaVersion                              string         `json:"schema_version"`
	Event                                      int            `json:"event"`
	ParentEvent                                int            `json:"parent_event"`
	Event153AdmissionDocumentSHA256            string         `json:"event153_admission_document_sha256"`
	Event153AdmissionSHA256                    string         `json:"event153_admission_sha256"`
	PlanningSubjectSHA256                      string         `json:"planning_subject_sha256"`
	AuthorizedOperationalCapacityBytes         uint64         `json:"authorized_operational_capacity_bytes"`
	UpstreamAuthorizationEvidenceAdmissible    bool           `json:"upstream_authorization_evidence_admissible"`
	UpstreamAuthorizationFreshnessExtended     bool           `json:"upstream_authorization_freshness_extended"`
	ExplicitPolicyChangeStillRequired          bool           `json:"explicit_policy_change_still_required"`
	FreshOperationalUseAuthorizationRequired   bool           `json:"fresh_operational_use_authorization_required"`
	SeparateOperationalCapacityUseGateRequired bool           `json:"separate_operational_capacity_use_gate_required"`
	OperationalCapacityUseAuthorized           bool           `json:"operational_capacity_use_authorized"`
	CapacityUsableForInstallation              bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                     bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized               bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate       bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate         bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate              bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                   bool           `json:"deletion_authorized_by_gate"`
	DevelopmentEvidenceOnly                    bool           `json:"development_evidence_only"`
	PlanningOnly                               bool           `json:"planning_only"`
	ProductionScopeIncluded                    bool           `json:"production_scope_included"`
	Safety                                     SafetyBoundary `json:"safety"`
	BlockadeSHA256                             string         `json:"blockade_sha256"`
}

// BuildOperationalCapacityUseBlockade closes the Event153 renewal-authorization
// development chain at the standing Event90 policy boundary. It preserves the
// exact admitted planning subject and byte count while refusing to convert
// admissible external evidence into operational authority. Fresh operational
// use authorization and an explicit policy change remain separate prerequisites.
func BuildOperationalCapacityUseBlockade(admissionRaw []byte) (OperationalCapacityUseBlockade, error) {
	admission, err := DecodeStrictJSONBytes[OperationalCapacityRenewalAuthorizationAdmission](admissionRaw)
	if err != nil {
		return OperationalCapacityUseBlockade{}, fmt.Errorf("decode Event153 renewal-authorization admission: %w", err)
	}
	if admission.SchemaVersion != OperationalCapacityRenewalAuthorizationAdmissionSchemaVersion ||
		admission.Event != OperationalCapacityRenewalAuthorizationEventNumber ||
		admission.ParentEvent != OperationalCapacityRenewalAuthorizationParentEventNumber {
		return OperationalCapacityUseBlockade{}, fmt.Errorf("unexpected Event153 renewal-authorization admission identity")
	}
	if !validUpperSHA256(admission.AdmissionSHA256) ||
		admission.AdmissionSHA256 != operationalCapacityRenewalAuthorizationAdmissionIdentity(admission) {
		return OperationalCapacityUseBlockade{}, fmt.Errorf("Event153 renewal-authorization admission semantic identity is invalid")
	}
	if !validUpperSHA256(admission.Event152RequestDocumentSHA256) ||
		!validUpperSHA256(admission.Event152RequestSHA256) ||
		!validUpperSHA256(admission.Event151ClosureDocumentSHA256) ||
		!validUpperSHA256(admission.Event151ClosureSHA256) ||
		!validUpperSHA256(admission.PlanningSubjectSHA256) ||
		!validUpperSHA256(admission.AuthorizationEvidenceDocumentSHA256) ||
		!validUpperSHA256(admission.AuthorizationDecisionSHA256) ||
		!validUpperSHA256(admission.IndependentReviewSHA256) ||
		admission.AuthorizedOperationalCapacityBytes == 0 {
		return OperationalCapacityUseBlockade{}, fmt.Errorf("Event153 renewal-authorization admission bindings are incomplete")
	}
	if !admission.FreshExternalAuthorizationEvidence ||
		!admission.ExactRenewalRequestBinding ||
		!admission.ExactEvent151ClosureReconstruction ||
		!admission.FullRequestedCapacityAuthorization ||
		!admission.IndependentAuthorizationReview ||
		!admission.ExternalAuthorizationEvidenceAdmissible ||
		!admission.ExplicitPolicyChangeStillRequired ||
		!admission.SeparateOperationalCapacityUseGateRequired ||
		!admission.DevelopmentEvidenceOnly ||
		!admission.PlanningOnly ||
		admission.ProductionScopeIncluded {
		return OperationalCapacityUseBlockade{}, fmt.Errorf("Event153 renewal-authorization admission fail-closed prerequisites are incomplete")
	}
	if admission.OperationalCapacityUseAuthorizedByGate ||
		admission.CapacityUsableForInstallation ||
		admission.RuntimeCapacityClaimed ||
		admission.ProductionCapacityAuthorized ||
		admission.FilesystemObservationPerformedByGate ||
		admission.FilesystemMutationAuthorizedByGate ||
		admission.RuntimeActionAuthorizedByGate ||
		admission.DeletionAuthorizedByGate ||
		safetyBoundaryOpened(admission.Safety) {
		return OperationalCapacityUseBlockade{}, fmt.Errorf("Event153 renewal-authorization admission widened operational authority")
	}

	result := OperationalCapacityUseBlockade{
		SchemaVersion:                              OperationalCapacityUseBlockadeSchemaVersion,
		Event:                                      OperationalCapacityUseBlockadeEventNumber,
		ParentEvent:                                OperationalCapacityUseBlockadeParentEventNumber,
		Event153AdmissionDocumentSHA256:            upperSHA256Bytes(admissionRaw),
		Event153AdmissionSHA256:                    admission.AdmissionSHA256,
		PlanningSubjectSHA256:                      admission.PlanningSubjectSHA256,
		AuthorizedOperationalCapacityBytes:         admission.AuthorizedOperationalCapacityBytes,
		UpstreamAuthorizationEvidenceAdmissible:    true,
		UpstreamAuthorizationFreshnessExtended:     false,
		ExplicitPolicyChangeStillRequired:          true,
		FreshOperationalUseAuthorizationRequired:   true,
		SeparateOperationalCapacityUseGateRequired: true,
		OperationalCapacityUseAuthorized:           false,
		CapacityUsableForInstallation:              false,
		RuntimeCapacityClaimed:                     false,
		ProductionCapacityAuthorized:               false,
		FilesystemObservationPerformedByGate:       false,
		FilesystemMutationAuthorizedByGate:         false,
		RuntimeActionAuthorizedByGate:              false,
		DeletionAuthorizedByGate:                   false,
		DevelopmentEvidenceOnly:                    true,
		PlanningOnly:                               true,
		ProductionScopeIncluded:                    false,
		Safety:                                     SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.BlockadeSHA256 = operationalCapacityUseBlockadeIdentity(result)
	return result, nil
}

func operationalCapacityUseBlockadeIdentity(blockade OperationalCapacityUseBlockade) string {
	copyBlockade := blockade
	copyBlockade.BlockadeSHA256 = ""
	encoded, err := json.Marshal(copyBlockade)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
