package retentionplan

import (
	"fmt"
	"sort"

	"skyrimmodops/supervisor/internal/workproductindex"
)

const PreDeleteIdentityRevalidationRequestSchemaVersion = "modops.event143-predelete-identity-revalidation-request.v1"

const (
	PreDeleteCheckArtifactInputIdentity = "artifact_input_sha256_exact"
	PreDeleteCheckContentIdentity       = "content_sha256_exact"
	PreDeleteCheckLogicalArtifact       = "logical_artifact_identity_exact"
	PreDeleteCheckSourceIdentity        = "source_identity_sha256_exact"
	PreDeleteCheckTrustedPlanIdentity   = "trusted_classification_plan_identity_exact"
)

type PreDeleteIdentityRevalidationItem struct {
	ArtifactID                   string   `json:"artifact_id"`
	ArtifactKind                 string   `json:"artifact_kind"`
	WorkProductID                string   `json:"work_product_id,omitempty"`
	ExpectedSourceIdentitySHA256 string   `json:"expected_source_identity_sha256"`
	ExpectedContentSHA256        string   `json:"expected_content_sha256"`
	ExpectedArtifactInputSHA256  string   `json:"expected_artifact_input_sha256"`
	TrustedPlanSHA256            string   `json:"trusted_plan_sha256"`
	RequiredChecks               []string `json:"required_checks"`
	ObservationExecuted          bool     `json:"observation_executed"`
	DeletionAuthorized           bool     `json:"deletion_authorized"`
}

type PreDeleteIdentityRevalidationRequest struct {
	SchemaVersion                       string                              `json:"schema_version"`
	Event                               int                                 `json:"event"`
	ParentEvent                         int                                 `json:"parent_event"`
	TrustedSemanticAdmissionSHA256      string                              `json:"trusted_semantic_admission_sha256"`
	TrustedPlanSHA256                   string                              `json:"trusted_plan_sha256"`
	Items                               []PreDeleteIdentityRevalidationItem `json:"items"`
	SafeToDeleteClassificationCount     int                                 `json:"safe_to_delete_classification_count"`
	CompleteSafeToDeleteAccounting      bool                                `json:"complete_safe_to_delete_accounting"`
	LogicalIdentityOnly                 bool                                `json:"logical_identity_only"`
	ImmediatePreDeleteObservation       bool                                `json:"immediate_pre_delete_observation_required"`
	IdentityObservationExecuted         bool                                `json:"identity_observation_executed"`
	FutureResultAdmissionRequired       bool                                `json:"future_result_admission_required"`
	DeletionAuthorized                  bool                                `json:"deletion_authorized"`
	DeletionExecutorIncluded            bool                                `json:"deletion_executor_included"`
	FilesystemMutationAuthorized        bool                                `json:"filesystem_mutation_authorized"`
	Safety                              SafetyBoundary                      `json:"safety"`
	RequestSHA256                       string                              `json:"request_sha256"`
}

// BuildPreDeleteIdentityRevalidationRequest converts only authority-bound,
// trusted SAFE_TO_DELETE classifications into deterministic logical identity
// checks that a future separately authorized observation gate would need to
// satisfy immediately before any deletion transaction. This function performs
// no filesystem read, observation, mutation, or deletion and grants no such
// authority.
func BuildPreDeleteIdentityRevalidationRequest(
	retentionRaw, event134Raw []byte,
	suppliedIndex workproductindex.IndexDocument,
	semanticEvidenceRaw, semanticTrustRaw, authorityRegistryRaw []byte,
) (PreDeleteIdentityRevalidationRequest, error) {
	trusted, err := BuildWithAuthorityBoundTrustedSemantics(
		retentionRaw,
		event134Raw,
		suppliedIndex,
		semanticEvidenceRaw,
		semanticTrustRaw,
		authorityRegistryRaw,
	)
	if err != nil {
		return PreDeleteIdentityRevalidationRequest{}, fmt.Errorf("authority-bound trusted semantic admission: %w", err)
	}
	if !validUpperSHA256(trusted.AdmissionSHA256) || trusted.AdmissionSHA256 != authorityBoundTrustedSemanticAdmissionIdentity(trusted) {
		return PreDeleteIdentityRevalidationRequest{}, fmt.Errorf("trusted semantic admission identity is invalid")
	}
	if !trusted.CompleteSemanticRecordCoverage || !trusted.CompleteAuthorityBoundTrustCoverage || !trusted.TrustedAuthorityRegistryBound || !trusted.SemanticEvidenceTrustComplete || !trusted.StrictAdmissionSafeToDeleteEnabled || !trusted.SafeToDeleteClassificationOnly || trusted.CallerSemanticClaimsAuthoritative || trusted.DeletionExecutorIncluded || !trusted.ImmediatePreDeleteRevalidation || safetyBoundaryOpened(trusted.Safety) {
		return PreDeleteIdentityRevalidationRequest{}, fmt.Errorf("trusted semantic admission boundary is invalid")
	}
	if !trusted.DerivedPlan.CompleteArtifactAccounting || trusted.DerivedPlan.Counts.Artifacts != len(trusted.DerivedPlan.Decisions) || trusted.DerivedPlan.DeletionExecutorIncluded || !trusted.DerivedPlan.ImmediatePreDeleteRevalidationRequired || safetyBoundaryOpened(trusted.DerivedPlan.Safety) {
		return PreDeleteIdentityRevalidationRequest{}, fmt.Errorf("trusted semantic plan boundary is invalid")
	}
	if !validUpperSHA256(trusted.DerivedPlan.PlanSHA256) || trusted.DerivedPlan.PlanSHA256 != planIdentity(trusted.DerivedPlan) {
		return PreDeleteIdentityRevalidationRequest{}, fmt.Errorf("trusted semantic plan identity is invalid")
	}

	checks := []string{
		PreDeleteCheckArtifactInputIdentity,
		PreDeleteCheckContentIdentity,
		PreDeleteCheckLogicalArtifact,
		PreDeleteCheckSourceIdentity,
		PreDeleteCheckTrustedPlanIdentity,
	}
	items := make([]PreDeleteIdentityRevalidationItem, 0, trusted.DerivedPlan.Counts.SafeToDelete)
	for _, decision := range trusted.DerivedPlan.Decisions {
		if decision.DeletionAuthorized {
			return PreDeleteIdentityRevalidationRequest{}, fmt.Errorf("trusted semantic decision opened deletion authority")
		}
		if decision.Disposition != DispositionSafeToDelete {
			continue
		}
		if !decision.ImmediatePreDeleteRevalidation || len(decision.Blockers) != 0 {
			return PreDeleteIdentityRevalidationRequest{}, fmt.Errorf("SAFE_TO_DELETE decision lacks clean immediate revalidation prerequisite")
		}
		if !validOpaqueID(decision.ArtifactID) || !validArtifactKind(decision.ArtifactKind) || !validUpperSHA256(decision.SourceIdentitySHA256) || !validUpperSHA256(decision.ContentSHA256) || !validUpperSHA256(decision.ArtifactInputSHA256) {
			return PreDeleteIdentityRevalidationRequest{}, fmt.Errorf("SAFE_TO_DELETE decision contains invalid exact logical identity")
		}
		if decision.WorkProductID != "" && !validWorkProductID(decision.WorkProductID) {
			return PreDeleteIdentityRevalidationRequest{}, fmt.Errorf("SAFE_TO_DELETE decision contains invalid work-product identity")
		}
		items = append(items, PreDeleteIdentityRevalidationItem{
			ArtifactID:                   decision.ArtifactID,
			ArtifactKind:                 decision.ArtifactKind,
			WorkProductID:                decision.WorkProductID,
			ExpectedSourceIdentitySHA256: decision.SourceIdentitySHA256,
			ExpectedContentSHA256:        decision.ContentSHA256,
			ExpectedArtifactInputSHA256:  decision.ArtifactInputSHA256,
			TrustedPlanSHA256:            trusted.DerivedPlan.PlanSHA256,
			RequiredChecks:               append([]string(nil), checks...),
			ObservationExecuted:          false,
			DeletionAuthorized:           false,
		})
	}
	if len(items) != trusted.DerivedPlan.Counts.SafeToDelete || len(items) > MaxArtifacts {
		return PreDeleteIdentityRevalidationRequest{}, fmt.Errorf("SAFE_TO_DELETE request accounting mismatch")
	}
	sort.Slice(items, func(i, j int) bool { return items[i].ArtifactID < items[j].ArtifactID })
	for index := 1; index < len(items); index++ {
		if items[index-1].ArtifactID == items[index].ArtifactID {
			return PreDeleteIdentityRevalidationRequest{}, fmt.Errorf("duplicate pre-delete revalidation artifact identity")
		}
	}

	result := PreDeleteIdentityRevalidationRequest{
		SchemaVersion:                   PreDeleteIdentityRevalidationRequestSchemaVersion,
		Event:                           EventNumber,
		ParentEvent:                     ParentEventNumber,
		TrustedSemanticAdmissionSHA256:  trusted.AdmissionSHA256,
		TrustedPlanSHA256:               trusted.DerivedPlan.PlanSHA256,
		Items:                           items,
		SafeToDeleteClassificationCount: len(items),
		CompleteSafeToDeleteAccounting:  true,
		LogicalIdentityOnly:             true,
		ImmediatePreDeleteObservation:   true,
		IdentityObservationExecuted:     false,
		FutureResultAdmissionRequired:   true,
		DeletionAuthorized:              false,
		DeletionExecutorIncluded:        false,
		FilesystemMutationAuthorized:    false,
		Safety:                          trusted.Safety,
	}
	result.RequestSHA256 = preDeleteIdentityRevalidationRequestIdentity(result)
	return result, nil
}

func preDeleteIdentityRevalidationRequestIdentity(request PreDeleteIdentityRevalidationRequest) string {
	copy := request
	copy.RequestSHA256 = ""
	copy.Items = append([]PreDeleteIdentityRevalidationItem(nil), request.Items...)
	for index := range copy.Items {
		copy.Items[index].RequiredChecks = append([]string(nil), copy.Items[index].RequiredChecks...)
	}
	sort.Slice(copy.Items, func(i, j int) bool { return copy.Items[i].ArtifactID < copy.Items[j].ArtifactID })
	return canonicalIdentity(copy)
}
