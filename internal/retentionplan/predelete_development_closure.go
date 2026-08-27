package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"
)

const PreDeleteDeletionDevelopmentClosureSchemaVersion = "modops.event143-predelete-deletion-development-closure.v1"

type PreDeleteDeletionDevelopmentClosure struct {
	SchemaVersion                        string         `json:"schema_version"`
	Event                                int            `json:"event"`
	ParentEvent                          int            `json:"parent_event"`
	FinalReadinessAdmissionSHA256        string         `json:"final_readiness_admission_sha256"`
	ArtifactCount                        int            `json:"artifact_count"`
	PreconditionsCompleteAsEvidence      bool           `json:"preconditions_complete_as_evidence"`
	FinalIdentityCompareSatisfied        bool           `json:"final_identity_compare_satisfied"`
	ExternalLeaseCASSatisfied            bool           `json:"external_lease_cas_satisfied"`
	ExecutionBlockedByStandingPolicy     bool           `json:"execution_blocked_by_standing_policy"`
	ExplicitPolicyChangeRequired         bool           `json:"explicit_policy_change_required"`
	SeparateExecutionGateRequired        bool           `json:"separate_execution_gate_required"`
	TransactionReadyForExecution         bool           `json:"transaction_ready_for_execution"`
	DeletionAuthorized                   bool           `json:"deletion_authorized"`
	FilesystemMutationAuthorized         bool           `json:"filesystem_mutation_authorized"`
	DeletionExecutorIncluded             bool           `json:"deletion_executor_included"`
	GameMO2FilesystemAccessAuthorized    bool           `json:"game_mo2_filesystem_access_authorized"`
	ModActivationAuthorized              bool           `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized              bool           `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized             bool           `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized         bool           `json:"formal_profile_write_authorized"`
	RuntimeActionAuthorized              bool           `json:"runtime_action_authorized"`
	RuntimeSupervisorExpansionAuthorized bool           `json:"runtime_supervisor_expansion_authorized"`
	CloudAutomaticInvocationAuthorized   bool           `json:"cloud_automatic_invocation_authorized"`
	SourcePromotionToMainAuthorized      bool           `json:"source_promotion_to_main_authorized"`
	ProductionMergeAuthorized            bool           `json:"production_merge_authorized"`
	PublicSnapshotAuthorized             bool           `json:"public_snapshot_authorized"`
	DevelopmentEvidenceOnly              bool           `json:"development_evidence_only"`
	ProposalOnly                         bool           `json:"proposal_only"`
	ProductionScopeIncluded              bool           `json:"production_scope_included"`
	Safety                               SafetyBoundary `json:"safety"`
	ClosureSHA256                        string         `json:"closure_sha256"`
}

// BuildPreDeleteDeletionDevelopmentClosure closes the execution-neutral
// pre-delete development chain at the standing Event90 boundary. It accepts
// only an exact, fully validated final-readiness admission whose final identity
// compare and external lease CAS prerequisites are complete as evidence while
// execution remains closed. The closure records that a separate explicit policy
// change and execution gate are still required; it grants no deletion,
// filesystem, runtime, MOD, load-order, supervisor, cloud, production, or
// publication authority.
func BuildPreDeleteDeletionDevelopmentClosure(readiness PreDeleteDeletionFinalReadinessAdmission) (PreDeleteDeletionDevelopmentClosure, error) {
	if readiness.SchemaVersion != PreDeleteDeletionFinalReadinessAdmissionSchemaVersion || readiness.Event != EventNumber || readiness.ParentEvent != ParentEventNumber {
		return PreDeleteDeletionDevelopmentClosure{}, fmt.Errorf("unexpected final readiness admission identity")
	}
	if !validUpperSHA256(readiness.AdmissionSHA256) || readiness.AdmissionSHA256 != preDeleteDeletionFinalReadinessAdmissionIdentity(readiness) {
		return PreDeleteDeletionDevelopmentClosure{}, fmt.Errorf("final readiness admission semantic identity is invalid")
	}
	if readiness.ArtifactCount <= 0 || readiness.ArtifactCount != len(readiness.Items) {
		return PreDeleteDeletionDevelopmentClosure{}, fmt.Errorf("final readiness artifact accounting is invalid")
	}
	if !readiness.FreshWithinAuthorizationWindow || !readiness.CompleteArtifactCoverage || !readiness.ExactAuthorizationBinding || !readiness.IndependentObserverLeaseReviewer || !readiness.AllFinalIdentitiesMatched || !readiness.AllExternalLeaseCASAcquired || !readiness.AllFinalComparesPerformedUnderLease || !readiness.PreconditionsCompleteAsEvidence || !readiness.SeparateExecutionGateStillRequired {
		return PreDeleteDeletionDevelopmentClosure{}, fmt.Errorf("final readiness prerequisites are incomplete")
	}
	if readiness.TransactionReadyForExecution || readiness.DeletionAuthorizedByGate || readiness.FilesystemMutationAuthorizedByGate || readiness.DeletionExecutorIncluded || safetyBoundaryOpened(readiness.Safety) {
		return PreDeleteDeletionDevelopmentClosure{}, fmt.Errorf("final readiness admission widened execution authority")
	}

	closure := PreDeleteDeletionDevelopmentClosure{
		SchemaVersion:                    PreDeleteDeletionDevelopmentClosureSchemaVersion,
		Event:                            EventNumber,
		ParentEvent:                      ParentEventNumber,
		FinalReadinessAdmissionSHA256:    readiness.AdmissionSHA256,
		ArtifactCount:                    readiness.ArtifactCount,
		PreconditionsCompleteAsEvidence:  true,
		FinalIdentityCompareSatisfied:    true,
		ExternalLeaseCASSatisfied:        true,
		ExecutionBlockedByStandingPolicy: true,
		ExplicitPolicyChangeRequired:     true,
		SeparateExecutionGateRequired:    true,
		DevelopmentEvidenceOnly:          true,
		ProposalOnly:                     true,
		ProductionScopeIncluded:          false,
		Safety: SafetyBoundary{
			DevelopmentOnly: true,
			PlanningOnly:    true,
		},
	}
	closure.ClosureSHA256 = preDeleteDeletionDevelopmentClosureIdentity(closure)
	return closure, nil
}

func preDeleteDeletionDevelopmentClosureIdentity(closure PreDeleteDeletionDevelopmentClosure) string {
	copyClosure := closure
	copyClosure.ClosureSHA256 = ""
	encoded, err := json.Marshal(copyClosure)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
