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
	PostDeleteEvidenceRequestSchemaVersion = "modops.event145-post-delete-evidence-request.v1"
	PostDeleteEvidenceEventNumber          = 145
	PostDeleteEvidenceParentEventNumber    = 144
	PostDeleteEvidenceKind                 = "externally_reviewed_post_delete_absence_and_reclaim_measurement"
)

type PostDeleteEvidenceRequestItem struct {
	LogicalArtifactID    string `json:"logical_artifact_id"`
	SourceIdentitySHA256 string `json:"source_identity_sha256"`
	ContentSHA256        string `json:"content_sha256"`
	ExpectedReclaimBytes uint64 `json:"expected_reclaim_bytes"`
	RequiredEvidenceKind string `json:"required_evidence_kind"`
}

type PostDeleteEvidenceRequest struct {
	SchemaVersion                    string                          `json:"schema_version"`
	Event                            int                             `json:"event"`
	ParentEvent                      int                             `json:"parent_event"`
	Event144DeferredReclaimSHA256    string                          `json:"event144_deferred_reclaim_sha256"`
	Items                            []PostDeleteEvidenceRequestItem `json:"items"`
	ItemCount                        int                             `json:"item_count"`
	ExpectedReclaimBytes             uint64                          `json:"expected_reclaim_bytes"`
	ConfirmedReclaimBytes            uint64                          `json:"confirmed_reclaim_bytes"`
	CapacityCreditBytes              uint64                          `json:"capacity_credit_bytes"`
	ExternalDeletionEvidenceRequired bool                            `json:"external_deletion_evidence_required"`
	IndependentReviewRequired        bool                            `json:"independent_review_required"`
	SyntheticEvidenceAccepted        bool                            `json:"synthetic_evidence_accepted"`
	DeletionObservedByGate           bool                            `json:"deletion_observed_by_gate"`
	FilesystemObservationByGate      bool                            `json:"filesystem_observation_by_gate"`
	CapacityCreditAuthorizedByGate   bool                            `json:"capacity_credit_authorized_by_gate"`
	DevelopmentEvidenceOnly          bool                            `json:"development_evidence_only"`
	PlanningOnly                     bool                            `json:"planning_only"`
	ProductionScopeIncluded          bool                            `json:"production_scope_included"`
	Safety                           SafetyBoundary                  `json:"safety"`
	RequestSHA256                    string                          `json:"request_sha256"`
}

// BuildPostDeleteEvidenceRequest converts an exact validated Event144 deferred
// reclaim ledger into a deterministic request for future externally produced
// post-delete evidence. It neither observes deletion nor grants reclaimed
// capacity credit. Actual deletion and any evidence collection remain outside
// this gate and require separate authorization.
func BuildPostDeleteEvidenceRequest(ledger DeferredReclaimLedger) (PostDeleteEvidenceRequest, error) {
	if ledger.SchemaVersion != DeferredReclaimLedgerSchemaVersion || ledger.Event != DeferredReclaimEventNumber || ledger.ParentEvent != DeferredReclaimParentEventNumber {
		return PostDeleteEvidenceRequest{}, fmt.Errorf("unexpected Event144 deferred reclaim ledger identity")
	}
	if !validUpperSHA256(ledger.LedgerSHA256) || ledger.LedgerSHA256 != deferredReclaimLedgerIdentity(ledger) {
		return PostDeleteEvidenceRequest{}, fmt.Errorf("Event144 deferred reclaim ledger semantic identity is invalid")
	}
	if ledger.ItemCount <= 0 || ledger.ItemCount > MaxDeferredReclaimItems || ledger.ItemCount != len(ledger.Items) {
		return PostDeleteEvidenceRequest{}, fmt.Errorf("Event144 deferred reclaim item count is invalid")
	}
	if ledger.ConfirmedReclaimBytes != 0 || ledger.CapacityCreditBytes != 0 || ledger.DeletionObserved || ledger.CapacityCreditAuthorized || !ledger.NoCapacityAssumptionBeforeProof || !ledger.ExternalDeletionEvidenceRequired || !ledger.SeparatePostDeleteEvidenceGateRequired || !ledger.DevelopmentEvidenceOnly || !ledger.PlanningOnly || ledger.ProductionScopeIncluded || safetyBoundaryOpened(ledger.Safety) {
		return PostDeleteEvidenceRequest{}, fmt.Errorf("Event144 deferred reclaim ledger widened capacity or execution authority")
	}

	items := make([]PostDeleteEvidenceRequestItem, 0, len(ledger.Items))
	var expected uint64
	previous := ""
	for _, item := range ledger.Items {
		if !validOpaqueID(item.LogicalArtifactID) || !validUpperSHA256(item.SourceIdentitySHA256) || !validUpperSHA256(item.ContentSHA256) || item.ExpectedReclaimBytes == 0 {
			return PostDeleteEvidenceRequest{}, fmt.Errorf("invalid deferred reclaim item %q", item.LogicalArtifactID)
		}
		if previous != "" && item.LogicalArtifactID <= previous {
			return PostDeleteEvidenceRequest{}, fmt.Errorf("deferred reclaim items are not strictly sorted and unique")
		}
		previous = item.LogicalArtifactID
		if item.ConfirmedReclaimBytes != 0 || item.CapacityCreditBytes != 0 || item.Status != DeferredReclaimStatusPendingExternalDeletion || !item.ExternalDeletionNeeded {
			return PostDeleteEvidenceRequest{}, fmt.Errorf("deferred reclaim item already claims deletion or capacity for %q", item.LogicalArtifactID)
		}
		if expected > math.MaxUint64-item.ExpectedReclaimBytes {
			return PostDeleteEvidenceRequest{}, fmt.Errorf("post-delete request byte accounting overflow")
		}
		expected += item.ExpectedReclaimBytes
		items = append(items, PostDeleteEvidenceRequestItem{
			LogicalArtifactID:    item.LogicalArtifactID,
			SourceIdentitySHA256: item.SourceIdentitySHA256,
			ContentSHA256:        item.ContentSHA256,
			ExpectedReclaimBytes: item.ExpectedReclaimBytes,
			RequiredEvidenceKind: PostDeleteEvidenceKind,
		})
	}
	if expected != ledger.ExpectedReclaimBytes || expected != ledger.PendingReclaimBytes {
		return PostDeleteEvidenceRequest{}, fmt.Errorf("Event144 deferred reclaim byte accounting mismatch")
	}

	request := PostDeleteEvidenceRequest{
		SchemaVersion:                    PostDeleteEvidenceRequestSchemaVersion,
		Event:                            PostDeleteEvidenceEventNumber,
		ParentEvent:                      PostDeleteEvidenceParentEventNumber,
		Event144DeferredReclaimSHA256:    ledger.LedgerSHA256,
		Items:                            items,
		ItemCount:                        len(items),
		ExpectedReclaimBytes:             expected,
		ConfirmedReclaimBytes:            0,
		CapacityCreditBytes:              0,
		ExternalDeletionEvidenceRequired: true,
		IndependentReviewRequired:        true,
		SyntheticEvidenceAccepted:        false,
		DeletionObservedByGate:           false,
		FilesystemObservationByGate:      false,
		CapacityCreditAuthorizedByGate:   false,
		DevelopmentEvidenceOnly:          true,
		PlanningOnly:                     true,
		ProductionScopeIncluded:          false,
		Safety: SafetyBoundary{
			DevelopmentOnly: true,
			PlanningOnly:    true,
		},
	}
	request.RequestSHA256 = postDeleteEvidenceRequestIdentity(request)
	return request, nil
}

func postDeleteEvidenceRequestIdentity(request PostDeleteEvidenceRequest) string {
	copyRequest := request
	copyRequest.RequestSHA256 = ""
	encoded, err := json.Marshal(copyRequest)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
