package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"
)

const (
	RuntimeOperationalExecutionGateEvidenceSchemaVersion = "modops.event174-runtime-operational-execution-gate-evidence.v1"
	RuntimeOperationalExecutionGateDecisionSchemaVersion = "modops.event174-runtime-operational-execution-gate-decision.v1"
	RuntimeOperationalExecutionGateEventNumber           = 174
	RuntimeOperationalExecutionGateParentEvent           = 173
)

type RuntimeOperationalExecutionGateEvidence struct {
	SchemaVersion                              string         `json:"schema_version"`
	Event                                      int            `json:"event"`
	ParentEvent                                int            `json:"parent_event"`
	Event173AdmissionDocumentSHA256            string         `json:"event173_admission_document_sha256"`
	Event173AdmissionSHA256                    string         `json:"event173_admission_sha256"`
	AuthorizationEvidenceDocumentSHA256        string         `json:"authorization_evidence_document_sha256"`
	PlanningSubjectSHA256                      string         `json:"planning_subject_sha256"`
	AuthorizedOperationalCapacityBytes         uint64         `json:"authorized_operational_capacity_bytes"`
	GateInstanceID                             string         `json:"gate_instance_id"`
	RuntimeOwnerID                             string         `json:"runtime_owner_id"`
	DeterministicPreflightSHA256               string         `json:"deterministic_preflight_sha256"`
	RollbackPlanSHA256                         string         `json:"rollback_plan_sha256"`
	PostWriteVerificationPlanSHA256            string         `json:"post_write_verification_plan_sha256"`
	ReplayGuardSHA256                          string         `json:"replay_guard_sha256"`
	ExclusiveRuntimeOwnership                  bool           `json:"exclusive_runtime_ownership"`
	NoConflictingRuntimeOwner                  bool           `json:"no_conflicting_runtime_owner"`
	DeterministicPreflightComplete             bool           `json:"deterministic_preflight_complete"`
	RollbackPlanReady                          bool           `json:"rollback_plan_ready"`
	PostWriteVerificationReady                 bool           `json:"post_write_verification_ready"`
	ReplayProtectionActive                     bool           `json:"replay_protection_active"`
	SupervisorSafetyInvariantsVerified         bool           `json:"supervisor_safety_invariants_verified"`
	PriorExecutionDetected                     bool           `json:"prior_execution_detected"`
	RuntimeOperationalExecutionAlreadyAuthorized bool         `json:"runtime_operational_execution_already_authorized"`
	RuntimeOperationalExecutionAlreadyPerformed  bool         `json:"runtime_operational_execution_already_performed"`
	OperationalCapacityAlreadyConsumed         bool           `json:"operational_capacity_already_consumed"`
	FilesystemMutationAlreadyAuthorized        bool           `json:"filesystem_mutation_already_authorized"`
	RuntimeActionAlreadyAuthorized              bool           `json:"runtime_action_already_authorized"`
	DeletionAlreadyAuthorized                   bool           `json:"deletion_already_authorized"`
	DevelopmentEvidenceOnly                    bool           `json:"development_evidence_only"`
	PlanningOnly                               bool           `json:"planning_only"`
	ProductionScopeIncluded                    bool           `json:"production_scope_included"`
	Safety                                     SafetyBoundary `json:"safety"`
	EvidenceSHA256                             string         `json:"evidence_sha256"`
}

type RuntimeOperationalExecutionGateDecision struct {
	SchemaVersion                                      string         `json:"schema_version"`
	Event                                              int            `json:"event"`
	ParentEvent                                        int            `json:"parent_event"`
	Event173AdmissionDocumentSHA256                    string         `json:"event173_admission_document_sha256"`
	Event173AdmissionSHA256                            string         `json:"event173_admission_sha256"`
	AuthorizationEvidenceDocumentSHA256                string         `json:"authorization_evidence_document_sha256"`
	PlanningSubjectSHA256                              string         `json:"planning_subject_sha256"`
	AuthorizedOperationalCapacityBytes                 uint64         `json:"authorized_operational_capacity_bytes"`
	GateEvidenceDocumentSHA256                         string         `json:"gate_evidence_document_sha256"`
	GateInstanceID                                     string         `json:"gate_instance_id"`
	RuntimeOwnerID                                     string         `json:"runtime_owner_id"`
	GateUnix                                           int64          `json:"gate_unix"`
	AuthorizationExpiresAtUnix                        int64          `json:"authorization_expires_at_unix"`
	ExactEvent173AdmissionReconstruction               bool           `json:"exact_event173_admission_reconstruction"`
	FreshExternalAuthorizationWindowOpenAtGate         bool           `json:"fresh_external_authorization_window_open_at_gate"`
	ExactBoundedCapacityBinding                       bool           `json:"exact_bounded_capacity_binding"`
	ExclusiveRuntimeOwnershipVerified                  bool           `json:"exclusive_runtime_ownership_verified"`
	DeterministicPreflightVerified                     bool           `json:"deterministic_preflight_verified"`
	RollbackReadinessVerified                          bool           `json:"rollback_readiness_verified"`
	PostWriteVerificationReadinessVerified             bool           `json:"post_write_verification_readiness_verified"`
	ReplaySafetyVerified                               bool           `json:"replay_safety_verified"`
	SupervisorSafetyInvariantsVerified                 bool           `json:"supervisor_safety_invariants_verified"`
	GatePrerequisitesSatisfied                         bool           `json:"gate_prerequisites_satisfied"`
	RuntimeOperationalExecutionPermitEligibleAsDevelopmentEvidence bool `json:"runtime_operational_execution_permit_eligible_as_development_evidence"`
	DirectRuntimeOperationalExecutionAuthorizedByGate  bool           `json:"direct_runtime_operational_execution_authorized_by_gate"`
	SeparateRuntimeInvokerStillRequired                 bool           `json:"separate_runtime_invoker_still_required"`
	RuntimeOperationalExecutionPerformedByGate          bool           `json:"runtime_operational_execution_performed_by_gate"`
	OperationalCapacityConsumedByGate                   bool           `json:"operational_capacity_consumed_by_gate"`
	CapacityUsableForInstallation                       bool           `json:"capacity_usable_for_installation"`
	RuntimeCapacityClaimed                              bool           `json:"runtime_capacity_claimed"`
	ProductionCapacityAuthorized                        bool           `json:"production_capacity_authorized"`
	FilesystemObservationPerformedByGate                bool           `json:"filesystem_observation_performed_by_gate"`
	FilesystemMutationAuthorizedByGate                  bool           `json:"filesystem_mutation_authorized_by_gate"`
	RuntimeActionAuthorizedByGate                       bool           `json:"runtime_action_authorized_by_gate"`
	DeletionAuthorizedByGate                            bool           `json:"deletion_authorized_by_gate"`
	DevelopmentEvidenceOnly                             bool           `json:"development_evidence_only"`
	PlanningOnly                                        bool           `json:"planning_only"`
	ProductionScopeIncluded                             bool           `json:"production_scope_included"`
	Safety                                              SafetyBoundary `json:"safety"`
	DecisionSHA256                                      string         `json:"decision_sha256"`
}

// EvaluateRuntimeOperationalExecutionGate validates the exact Event173 admission,
// rechecks the external authorization freshness window, and verifies bounded
// execution preconditions. A successful evaluation records only development
// evidence that the bounded permit prerequisites are satisfied. It does not
// authorize or perform runtime execution, consume capacity, access or mutate the
// filesystem, or widen runtime-supervisor authority.
func EvaluateRuntimeOperationalExecutionGate(policyChangeRequestRaw, reviewRaw, decisionRaw, requestRaw, authorizationEvidenceRaw, admissionRaw, gateEvidenceRaw []byte, gateUnix int64) (RuntimeOperationalExecutionGateDecision, error) {
	admission, err := DecodeStrictJSONBytes[RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmission](admissionRaw)
	if err != nil {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("decode Event173 authorization admission: %w", err)
	}
	if admission.SchemaVersion != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationAdmissionSchemaVersion || admission.Event != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEventNumber || admission.ParentEvent != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationParentEvent {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("unexpected Event173 authorization admission identity")
	}
	if !validUpperSHA256(admission.AdmissionSHA256) || admission.AdmissionSHA256 != runtimeOperationalExecutionFreshRuntimeUseAuthorizationAdmissionIdentity(admission) {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("Event173 authorization admission semantic identity is invalid")
	}
	if !admission.FreshExternalRuntimeUseAuthorizationEvidence || !admission.ExactEvent172RequestBinding || !admission.ExactEvent170And171Reconstruction || !admission.FullBoundedCapacityAuthorization || !admission.IndependentRuntimeUseAuthorizationReview || !admission.ExternalRuntimeUseAuthorizationEvidenceAdmissible || !admission.RuntimeOperationalExecutionEligibilityRecorded || admission.DirectRuntimeOperationalExecutionAuthorizedByGate || !admission.SeparateRuntimeOperationalExecutionGateRequired || admission.RuntimeOperationalExecutionPerformedByGate || admission.OperationalCapacityConsumedByGate || admission.CapacityUsableForInstallation || admission.RuntimeCapacityClaimed || admission.ProductionCapacityAuthorized || admission.FilesystemObservationPerformedByGate || admission.FilesystemMutationAuthorizedByGate || admission.RuntimeActionAuthorizedByGate || admission.DeletionAuthorizedByGate || !admission.DevelopmentEvidenceOnly || !admission.PlanningOnly || admission.ProductionScopeIncluded || safetyBoundaryOpened(admission.Safety) {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("Event173 authorization admission boundary is incomplete or widened")
	}

	authorizationEvidence, err := DecodeStrictJSONBytes[RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidence](authorizationEvidenceRaw)
	if err != nil {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("decode Event173 authorization evidence: %w", err)
	}
	if authorizationEvidence.SchemaVersion != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEvidenceSchemaVersion || authorizationEvidence.Event != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationEventNumber || authorizationEvidence.ParentEvent != RuntimeOperationalExecutionFreshRuntimeUseAuthorizationParentEvent {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("unexpected Event173 authorization evidence identity")
	}
	if !validUpperSHA256(authorizationEvidence.EvidenceSHA256) || authorizationEvidence.EvidenceSHA256 != runtimeOperationalExecutionFreshRuntimeUseAuthorizationEvidenceIdentity(authorizationEvidence) {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("Event173 authorization evidence semantic identity is invalid")
	}
	if admission.AuthorizationEvidenceDocumentSHA256 != upperSHA256Bytes(authorizationEvidenceRaw) || admission.AuthorizationDecisionSHA256 != authorizationEvidence.AuthorizationDecisionSHA256 || admission.IndependentReviewSHA256 != authorizationEvidence.IndependentReviewSHA256 || admission.AuthorizationAuthorityID != authorizationEvidence.AuthorizationAuthorityID || admission.ReviewerID != authorizationEvidence.ReviewerID || admission.PlanningSubjectSHA256 != authorizationEvidence.PlanningSubjectSHA256 || admission.AuthorizedOperationalCapacityBytes != authorizationEvidence.AuthorizedOperationalCapacityBytes {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("Event173 admission does not bind the supplied authorization evidence")
	}
	if gateUnix < admission.AdmissionUnix || gateUnix > authorizationEvidence.ExpiresAtUnix {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("Event174 execution gate is outside the fresh authorization window")
	}

	expectedAdmission, err := AdmitRuntimeOperationalExecutionFreshRuntimeUseAuthorization(policyChangeRequestRaw, reviewRaw, decisionRaw, requestRaw, authorizationEvidenceRaw, admission.AdmissionUnix)
	if err != nil {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("reconstruct exact Event173 authorization admission: %w", err)
	}
	if expectedAdmission.AdmissionSHA256 != admission.AdmissionSHA256 || expectedAdmission.Event172RequestDocumentSHA256 != admission.Event172RequestDocumentSHA256 || expectedAdmission.Event172RequestSHA256 != admission.Event172RequestSHA256 || expectedAdmission.Event171PolicyDecisionSHA256 != admission.Event171PolicyDecisionSHA256 || expectedAdmission.Event170ReviewSHA256 != admission.Event170ReviewSHA256 || expectedAdmission.Event169PolicyChangeRequestSHA256 != admission.Event169PolicyChangeRequestSHA256 || expectedAdmission.PlanningSubjectSHA256 != admission.PlanningSubjectSHA256 || expectedAdmission.AuthorizationEvidenceDocumentSHA256 != admission.AuthorizationEvidenceDocumentSHA256 || expectedAdmission.AuthorizedOperationalCapacityBytes != admission.AuthorizedOperationalCapacityBytes {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("Event173 authorization admission does not reconstruct from exact upstream evidence")
	}

	gateEvidence, err := DecodeStrictJSONBytes[RuntimeOperationalExecutionGateEvidence](gateEvidenceRaw)
	if err != nil {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("decode Event174 execution gate evidence: %w", err)
	}
	if gateEvidence.SchemaVersion != RuntimeOperationalExecutionGateEvidenceSchemaVersion || gateEvidence.Event != RuntimeOperationalExecutionGateEventNumber || gateEvidence.ParentEvent != RuntimeOperationalExecutionGateParentEvent {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("unexpected Event174 execution gate evidence identity")
	}
	if !validUpperSHA256(gateEvidence.EvidenceSHA256) || gateEvidence.EvidenceSHA256 != runtimeOperationalExecutionGateEvidenceIdentity(gateEvidence) {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("Event174 execution gate evidence semantic identity is invalid")
	}
	admissionDocumentSHA256 := upperSHA256Bytes(admissionRaw)
	if gateEvidence.Event173AdmissionDocumentSHA256 != admissionDocumentSHA256 || gateEvidence.Event173AdmissionSHA256 != admission.AdmissionSHA256 || gateEvidence.AuthorizationEvidenceDocumentSHA256 != admission.AuthorizationEvidenceDocumentSHA256 || gateEvidence.PlanningSubjectSHA256 != admission.PlanningSubjectSHA256 || gateEvidence.AuthorizedOperationalCapacityBytes != admission.AuthorizedOperationalCapacityBytes {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("Event174 execution gate evidence is not bound to the exact Event173 admission")
	}
	if !validOpaqueID(gateEvidence.GateInstanceID) || !validOpaqueID(gateEvidence.RuntimeOwnerID) || gateEvidence.GateInstanceID == gateEvidence.RuntimeOwnerID {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("Event174 execution gate ownership identities are invalid")
	}
	if !gateEvidence.ExclusiveRuntimeOwnership || !gateEvidence.NoConflictingRuntimeOwner || !gateEvidence.DeterministicPreflightComplete || !gateEvidence.RollbackPlanReady || !gateEvidence.PostWriteVerificationReady || !gateEvidence.ReplayProtectionActive || !gateEvidence.SupervisorSafetyInvariantsVerified {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("Event174 execution gate prerequisites are incomplete")
	}
	if gateEvidence.PriorExecutionDetected || gateEvidence.RuntimeOperationalExecutionAlreadyAuthorized || gateEvidence.RuntimeOperationalExecutionAlreadyPerformed || gateEvidence.OperationalCapacityAlreadyConsumed || gateEvidence.FilesystemMutationAlreadyAuthorized || gateEvidence.RuntimeActionAlreadyAuthorized || gateEvidence.DeletionAlreadyAuthorized || !gateEvidence.DevelopmentEvidenceOnly || !gateEvidence.PlanningOnly || gateEvidence.ProductionScopeIncluded || safetyBoundaryOpened(gateEvidence.Safety) {
		return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("Event174 execution gate evidence is widened or replayed")
	}

	protectedEvidence := map[string]struct{}{
		admissionDocumentSHA256:                      {},
		admission.AdmissionSHA256:                    {},
		admission.AuthorizationEvidenceDocumentSHA256: {},
		admission.Event172RequestDocumentSHA256:      {},
		admission.Event172RequestSHA256:              {},
		admission.Event171PolicyDecisionSHA256:       {},
		admission.Event170ReviewSHA256:               {},
		admission.Event169PolicyChangeRequestSHA256:  {},
		admission.PlanningSubjectSHA256:              {},
		admission.AuthorizationDecisionSHA256:        {},
		admission.IndependentReviewSHA256:             {},
	}
	supporting := []string{
		gateEvidence.DeterministicPreflightSHA256,
		gateEvidence.RollbackPlanSHA256,
		gateEvidence.PostWriteVerificationPlanSHA256,
		gateEvidence.ReplayGuardSHA256,
	}
	seen := make(map[string]struct{}, len(supporting))
	for _, evidenceSHA := range supporting {
		if !validUpperSHA256(evidenceSHA) {
			return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("Event174 execution gate contains an invalid supporting evidence identity")
		}
		if _, reused := protectedEvidence[evidenceSHA]; reused {
			return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("Event174 execution gate reuses protected upstream evidence")
		}
		if _, duplicate := seen[evidenceSHA]; duplicate {
			return RuntimeOperationalExecutionGateDecision{}, fmt.Errorf("Event174 execution gate supporting evidence is not distinct")
		}
		seen[evidenceSHA] = struct{}{}
	}

	result := RuntimeOperationalExecutionGateDecision{
		SchemaVersion:                                      RuntimeOperationalExecutionGateDecisionSchemaVersion,
		Event:                                              RuntimeOperationalExecutionGateEventNumber,
		ParentEvent:                                        RuntimeOperationalExecutionGateParentEvent,
		Event173AdmissionDocumentSHA256:                    admissionDocumentSHA256,
		Event173AdmissionSHA256:                            admission.AdmissionSHA256,
		AuthorizationEvidenceDocumentSHA256:                admission.AuthorizationEvidenceDocumentSHA256,
		PlanningSubjectSHA256:                              admission.PlanningSubjectSHA256,
		AuthorizedOperationalCapacityBytes:                 admission.AuthorizedOperationalCapacityBytes,
		GateEvidenceDocumentSHA256:                         upperSHA256Bytes(gateEvidenceRaw),
		GateInstanceID:                                     gateEvidence.GateInstanceID,
		RuntimeOwnerID:                                     gateEvidence.RuntimeOwnerID,
		GateUnix:                                           gateUnix,
		AuthorizationExpiresAtUnix:                        authorizationEvidence.ExpiresAtUnix,
		ExactEvent173AdmissionReconstruction:               true,
		FreshExternalAuthorizationWindowOpenAtGate:         true,
		ExactBoundedCapacityBinding:                       true,
		ExclusiveRuntimeOwnershipVerified:                  true,
		DeterministicPreflightVerified:                     true,
		RollbackReadinessVerified:                          true,
		PostWriteVerificationReadinessVerified:             true,
		ReplaySafetyVerified:                               true,
		SupervisorSafetyInvariantsVerified:                 true,
		GatePrerequisitesSatisfied:                         true,
		RuntimeOperationalExecutionPermitEligibleAsDevelopmentEvidence: true,
		DirectRuntimeOperationalExecutionAuthorizedByGate:  false,
		SeparateRuntimeInvokerStillRequired:                 true,
		RuntimeOperationalExecutionPerformedByGate:          false,
		OperationalCapacityConsumedByGate:                   false,
		CapacityUsableForInstallation:                       false,
		RuntimeCapacityClaimed:                              false,
		ProductionCapacityAuthorized:                        false,
		FilesystemObservationPerformedByGate:                false,
		FilesystemMutationAuthorizedByGate:                  false,
		RuntimeActionAuthorizedByGate:                       false,
		DeletionAuthorizedByGate:                            false,
		DevelopmentEvidenceOnly:                             true,
		PlanningOnly:                                        true,
		ProductionScopeIncluded:                             false,
		Safety:                                              SafetyBoundary{DevelopmentOnly: true, PlanningOnly: true},
	}
	result.DecisionSHA256 = runtimeOperationalExecutionGateDecisionIdentity(result)
	return result, nil
}

func runtimeOperationalExecutionGateEvidenceIdentity(value RuntimeOperationalExecutionGateEvidence) string {
	copyValue := value
	copyValue.EvidenceSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func runtimeOperationalExecutionGateDecisionIdentity(value RuntimeOperationalExecutionGateDecision) string {
	copyValue := value
	copyValue.DecisionSHA256 = ""
	raw, err := json.Marshal(copyValue)
	if err != nil {
		return ""
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
