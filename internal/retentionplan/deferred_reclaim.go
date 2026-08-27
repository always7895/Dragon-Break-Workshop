package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"math"
	"sort"
	"strings"
)

const (
	DeferredReclaimLedgerSchemaVersion = "modops.event144-deferred-reclaim-ledger.v1"
	DeferredReclaimEventNumber         = 144
	DeferredReclaimParentEventNumber   = 143
	MaxDeferredReclaimItems            = 5000
)

const DeferredReclaimStatusPendingExternalDeletion = "pending_external_deletion"

type DeferredReclaimCandidate struct {
	LogicalArtifactID    string `json:"logical_artifact_id"`
	SourceIdentitySHA256 string `json:"source_identity_sha256"`
	ContentSHA256        string `json:"content_sha256"`
	ExpectedReclaimBytes uint64 `json:"expected_reclaim_bytes"`
}

type DeferredReclaimItem struct {
	LogicalArtifactID      string `json:"logical_artifact_id"`
	SourceIdentitySHA256   string `json:"source_identity_sha256"`
	ContentSHA256          string `json:"content_sha256"`
	ExpectedReclaimBytes   uint64 `json:"expected_reclaim_bytes"`
	ConfirmedReclaimBytes  uint64 `json:"confirmed_reclaim_bytes"`
	CapacityCreditBytes    uint64 `json:"capacity_credit_bytes"`
	Status                 string `json:"status"`
	ExternalDeletionNeeded bool   `json:"external_deletion_needed"`
}

type DeferredReclaimLedger struct {
	SchemaVersion                          string                `json:"schema_version"`
	Event                                  int                   `json:"event"`
	ParentEvent                            int                   `json:"parent_event"`
	Event143DevelopmentClosureSHA256       string                `json:"event143_development_closure_sha256"`
	Items                                  []DeferredReclaimItem `json:"items"`
	ItemCount                              int                   `json:"item_count"`
	ExpectedReclaimBytes                   uint64                `json:"expected_reclaim_bytes"`
	PendingReclaimBytes                    uint64                `json:"pending_reclaim_bytes"`
	ConfirmedReclaimBytes                  uint64                `json:"confirmed_reclaim_bytes"`
	CapacityCreditBytes                    uint64                `json:"capacity_credit_bytes"`
	DeletionObserved                       bool                  `json:"deletion_observed"`
	CapacityCreditAuthorized               bool                  `json:"capacity_credit_authorized"`
	NoCapacityAssumptionBeforeProof        bool                  `json:"no_capacity_assumption_before_proof"`
	ExternalDeletionEvidenceRequired       bool                  `json:"external_deletion_evidence_required"`
	SeparatePostDeleteEvidenceGateRequired bool                  `json:"separate_post_delete_evidence_gate_required"`
	DevelopmentEvidenceOnly                bool                  `json:"development_evidence_only"`
	PlanningOnly                           bool                  `json:"planning_only"`
	ProductionScopeIncluded                bool                  `json:"production_scope_included"`
	Safety                                 SafetyBoundary        `json:"safety"`
	LedgerSHA256                           string                `json:"ledger_sha256"`
}

// BuildDeferredReclaimLedger converts an exact, validated Event143 development
// closure into a deterministic deferred-reclaim accounting ledger. The ledger
// deliberately grants zero reclaimed-capacity credit until a separate future
// post-delete evidence gate proves that the external deletion actually occurred.
// It performs no filesystem observation or mutation and grants no deletion,
// activation, load-order, runtime, supervisor, cloud, production, or release
// authority.
func BuildDeferredReclaimLedger(closure PreDeleteDeletionDevelopmentClosure, readiness PreDeleteDeletionFinalReadinessAdmission, candidates []DeferredReclaimCandidate) (DeferredReclaimLedger, error) {
	if closure.SchemaVersion != PreDeleteDeletionDevelopmentClosureSchemaVersion || closure.Event != EventNumber || closure.ParentEvent != ParentEventNumber {
		return DeferredReclaimLedger{}, fmt.Errorf("unexpected Event143 development closure identity")
	}
	if !validUpperSHA256(closure.ClosureSHA256) || closure.ClosureSHA256 != preDeleteDeletionDevelopmentClosureIdentity(closure) {
		return DeferredReclaimLedger{}, fmt.Errorf("Event143 development closure semantic identity is invalid")
	}
	if !closure.PreconditionsCompleteAsEvidence || !closure.FinalIdentityCompareSatisfied || !closure.ExternalLeaseCASSatisfied || !closure.ExecutionBlockedByStandingPolicy || !closure.ExplicitPolicyChangeRequired || !closure.SeparateExecutionGateRequired || !closure.DevelopmentEvidenceOnly || !closure.ProposalOnly || closure.ProductionScopeIncluded {
		return DeferredReclaimLedger{}, fmt.Errorf("Event143 development closure is incomplete")
	}
	if closure.TransactionReadyForExecution || closure.DeletionAuthorized || closure.FilesystemMutationAuthorized || closure.DeletionExecutorIncluded || closure.GameMO2FilesystemAccessAuthorized || closure.ModActivationAuthorized || closure.LOOTExecutionAuthorized || closure.LoadOrderApplyAuthorized || closure.FormalProfileWriteAuthorized || closure.RuntimeActionAuthorized || closure.RuntimeSupervisorExpansionAuthorized || closure.CloudAutomaticInvocationAuthorized || closure.SourcePromotionToMainAuthorized || closure.ProductionMergeAuthorized || closure.PublicSnapshotAuthorized || safetyBoundaryOpened(closure.Safety) {
		return DeferredReclaimLedger{}, fmt.Errorf("Event143 development closure widened execution authority")
	}
	if readiness.SchemaVersion != PreDeleteDeletionFinalReadinessAdmissionSchemaVersion || readiness.Event != EventNumber || readiness.ParentEvent != ParentEventNumber || !validUpperSHA256(readiness.AdmissionSHA256) || readiness.AdmissionSHA256 != preDeleteDeletionFinalReadinessAdmissionIdentity(readiness) {
		return DeferredReclaimLedger{}, fmt.Errorf("Event143 final readiness admission identity is invalid")
	}
	if closure.FinalReadinessAdmissionSHA256 != readiness.AdmissionSHA256 || closure.ArtifactCount != readiness.ArtifactCount || readiness.ArtifactCount != len(readiness.Items) || !readiness.PreconditionsCompleteAsEvidence || !readiness.AllFinalIdentitiesMatched || !readiness.AllExternalLeaseCASAcquired || !readiness.AllFinalComparesPerformedUnderLease || !readiness.SeparateExecutionGateStillRequired || readiness.TransactionReadyForExecution || readiness.DeletionAuthorizedByGate || readiness.FilesystemMutationAuthorizedByGate || readiness.DeletionExecutorIncluded || safetyBoundaryOpened(readiness.Safety) {
		return DeferredReclaimLedger{}, fmt.Errorf("Event143 final readiness admission is not an exact closed parent")
	}
	if len(candidates) == 0 || len(candidates) > MaxDeferredReclaimItems || len(candidates) != len(readiness.Items) {
		return DeferredReclaimLedger{}, fmt.Errorf("deferred reclaim candidate count is out of bounds")
	}

	ordered := append([]DeferredReclaimCandidate(nil), candidates...)
	sort.Slice(ordered, func(i, j int) bool {
		return ordered[i].LogicalArtifactID < ordered[j].LogicalArtifactID
	})

	items := make([]DeferredReclaimItem, 0, len(ordered))
	seen := make(map[string]struct{}, len(ordered))
	var expected uint64
	for index, candidate := range ordered {
		if !validOpaqueID(candidate.LogicalArtifactID) {
			return DeferredReclaimLedger{}, fmt.Errorf("invalid logical artifact identity %q", candidate.LogicalArtifactID)
		}
		if _, exists := seen[candidate.LogicalArtifactID]; exists {
			return DeferredReclaimLedger{}, fmt.Errorf("duplicate logical artifact identity %q", candidate.LogicalArtifactID)
		}
		seen[candidate.LogicalArtifactID] = struct{}{}
		if !validUpperSHA256(candidate.SourceIdentitySHA256) || !validUpperSHA256(candidate.ContentSHA256) {
			return DeferredReclaimLedger{}, fmt.Errorf("invalid content identity for %q", candidate.LogicalArtifactID)
		}
		parentItem := readiness.Items[index]
		if candidate.LogicalArtifactID != parentItem.ArtifactID || candidate.SourceIdentitySHA256 != parentItem.FinalSourceIdentitySHA256 || candidate.ContentSHA256 != parentItem.FinalContentSHA256 {
			return DeferredReclaimLedger{}, fmt.Errorf("deferred reclaim candidate is not bound to exact Event143 readiness identity for %q", candidate.LogicalArtifactID)
		}
		if candidate.ExpectedReclaimBytes == 0 {
			return DeferredReclaimLedger{}, fmt.Errorf("expected reclaim bytes must be positive for %q", candidate.LogicalArtifactID)
		}
		if expected > math.MaxUint64-candidate.ExpectedReclaimBytes {
			return DeferredReclaimLedger{}, fmt.Errorf("expected reclaim byte accounting overflow")
		}
		expected += candidate.ExpectedReclaimBytes
		items = append(items, DeferredReclaimItem{
			LogicalArtifactID:      candidate.LogicalArtifactID,
			SourceIdentitySHA256:   candidate.SourceIdentitySHA256,
			ContentSHA256:          candidate.ContentSHA256,
			ExpectedReclaimBytes:   candidate.ExpectedReclaimBytes,
			ConfirmedReclaimBytes:  0,
			CapacityCreditBytes:    0,
			Status:                 DeferredReclaimStatusPendingExternalDeletion,
			ExternalDeletionNeeded: true,
		})
	}

	ledger := DeferredReclaimLedger{
		SchemaVersion:                          DeferredReclaimLedgerSchemaVersion,
		Event:                                  DeferredReclaimEventNumber,
		ParentEvent:                            DeferredReclaimParentEventNumber,
		Event143DevelopmentClosureSHA256:       closure.ClosureSHA256,
		Items:                                  items,
		ItemCount:                              len(items),
		ExpectedReclaimBytes:                   expected,
		PendingReclaimBytes:                    expected,
		ConfirmedReclaimBytes:                  0,
		CapacityCreditBytes:                    0,
		DeletionObserved:                       false,
		CapacityCreditAuthorized:               false,
		NoCapacityAssumptionBeforeProof:        true,
		ExternalDeletionEvidenceRequired:       true,
		SeparatePostDeleteEvidenceGateRequired: true,
		DevelopmentEvidenceOnly:                true,
		PlanningOnly:                           true,
		ProductionScopeIncluded:                false,
		Safety: SafetyBoundary{
			DevelopmentOnly: true,
			PlanningOnly:    true,
		},
	}
	ledger.LedgerSHA256 = deferredReclaimLedgerIdentity(ledger)
	return ledger, nil
}

func deferredReclaimLedgerIdentity(ledger DeferredReclaimLedger) string {
	copyLedger := ledger
	copyLedger.LedgerSHA256 = ""
	encoded, err := json.Marshal(copyLedger)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
