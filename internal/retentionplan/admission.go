package retentionplan

import (
	"crypto/sha256"
	"fmt"
	"reflect"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/workproductindex"
)

// BuildBoundToEvent134Raw admits an Event143 retention request only after
// strict raw-JSON admission, rebuilding the exact Event134 work-product/evidence
// index from its raw input bytes, and proving that every retention artifact is
// bound to one verified-present work product and only to evidence records
// already bound to that work product.
//
// Event134 evidence is not semantically typed for installed-state, replacement,
// rollback, or mod-set-freeze meaning. Therefore this subgate deliberately
// downgrades any core SAFE_TO_DELETE result to KEEP_UNTIL_MODSET_FREEZE until a
// later independently validated semantic-evidence gate exists.
func BuildBoundToEvent134Raw(retentionRaw, event134Raw []byte, suppliedIndex workproductindex.IndexDocument) (Admission, error) {
	input, err := DecodeStrictJSONBytes[InputDocument](retentionRaw)
	if err != nil {
		return Admission{}, fmt.Errorf("Event143 retention input: %w", err)
	}
	retentionSum := sha256.Sum256(retentionRaw)
	return buildBoundToEvent134(input, upperHex(retentionSum[:]), event134Raw, suppliedIndex)
}

func buildBoundToEvent134(input InputDocument, retentionInputSHA string, event134Raw []byte, suppliedIndex workproductindex.IndexDocument) (Admission, error) {
	rebuiltIndex, err := workproductindex.BuildBytes(event134Raw)
	if err != nil {
		return Admission{}, fmt.Errorf("rebuild Event134 index: %w", err)
	}
	if !reflect.DeepEqual(rebuiltIndex, suppliedIndex) {
		return Admission{}, fmt.Errorf("Event134 index does not exactly match the rebuild from bound raw input")
	}

	workByID := make(map[string]workproductindex.IndexedWorkProduct, len(rebuiltIndex.WorkProducts))
	for _, item := range rebuiltIndex.WorkProducts {
		workByID[item.ID] = item
	}
	evidenceByID := make(map[string]workproductindex.IndexedEvidenceRecord, len(rebuiltIndex.Evidence))
	for _, item := range rebuiltIndex.Evidence {
		evidenceByID[item.ID] = item
	}

	normalized := input
	normalized.Artifacts = append([]Artifact(nil), input.Artifacts...)
	seenWorkProducts := make(map[string]struct{}, len(normalized.Artifacts))
	for index := range normalized.Artifacts {
		artifact := &normalized.Artifacts[index]
		if artifact.WorkProductID == "" || !validWorkProductID(artifact.WorkProductID) {
			return Admission{}, fmt.Errorf("artifact %q requires a bounded Event134 work_product_id", artifact.ID)
		}
		if _, exists := seenWorkProducts[artifact.WorkProductID]; exists {
			return Admission{}, fmt.Errorf("Event134 work product %q is reused by multiple retention artifacts", artifact.WorkProductID)
		}
		seenWorkProducts[artifact.WorkProductID] = struct{}{}

		workProduct, exists := workByID[artifact.WorkProductID]
		if !exists {
			return Admission{}, fmt.Errorf("artifact %q references unknown Event134 work product", artifact.ID)
		}
		if workProduct.Status != workproductindex.StatusVerifiedPresent {
			return Admission{}, fmt.Errorf("artifact %q requires an Event134 verified_present work product", artifact.ID)
		}
		if strings.ToUpper(workProduct.SourceIdentitySHA256) != artifact.SourceIdentitySHA256 ||
			strings.ToUpper(workProduct.ContentSHA256) != artifact.ContentSHA256 ||
			workProduct.SizeBytes != artifact.SizeBytes {
			return Admission{}, fmt.Errorf("artifact %q exact source/content/size identity does not match Event134", artifact.ID)
		}

		boundEvidence := make(map[string]struct{}, len(workProduct.EvidenceRefs))
		for _, ref := range workProduct.EvidenceRefs {
			evidence, ok := evidenceByID[ref]
			if !ok || evidence.SubjectWorkProductID != workProduct.ID || evidence.SubjectContentSHA256 != workProduct.ContentSHA256 {
				return Admission{}, fmt.Errorf("artifact %q Event134 evidence subject binding is incomplete", artifact.ID)
			}
			boundEvidence[strings.ToUpper(evidence.ContentSHA256)] = struct{}{}
		}
		if err := requireBoundEvidence("installed-state", artifact.InstalledStateEvidenceSHA256, artifact.InstalledStateVerified, boundEvidence); err != nil {
			return Admission{}, fmt.Errorf("artifact %q: %w", artifact.ID, err)
		}
		if err := requireBoundEvidence("replacement-coverage", artifact.ReplacementCoverageSHA256, artifact.ReplacementCoverageComplete, boundEvidence); err != nil {
			return Admission{}, fmt.Errorf("artifact %q: %w", artifact.ID, err)
		}
		if err := requireBoundEvidence("rollback", artifact.RollbackEvidenceSHA256, artifact.RollbackEvidenceComplete, boundEvidence); err != nil {
			return Admission{}, fmt.Errorf("artifact %q: %w", artifact.ID, err)
		}
		if err := requireBoundEvidence("mod-set-freeze", artifact.ModsetFreezeEvidenceSHA256, artifact.ModsetFreezeEvidenceComplete, boundEvidence); err != nil {
			return Admission{}, fmt.Errorf("artifact %q: %w", artifact.ID, err)
		}

		// Exact identity is derived from the independently rebuilt Event134
		// verified-present work-product tuple. A caller-supplied boolean cannot
		// create or remove this fact inside strict admission.
		artifact.ExactIdentityVerified = true
	}

	plan, err := Build(normalized)
	if err != nil {
		return Admission{}, err
	}
	downgradeUntypedSafeToDelete(&plan)

	admission := Admission{
		SchemaVersion:                          AdmissionSchemaVersion,
		Event:                                  EventNumber,
		ParentEvent:                            ParentEventNumber,
		RetentionInputDocumentSHA256:           retentionInputSHA,
		Event134InputDocumentSHA256:            strings.ToUpper(rebuiltIndex.InputDocumentSHA256),
		Event134IndexSHA256:                    strings.ToUpper(rebuiltIndex.IndexSHA256),
		Event134HandoffSHA256:                  strings.ToUpper(rebuiltIndex.HandoffSHA256),
		Plan:                                   plan,
		ExactUpstreamArchiveEvidenceBinding:    true,
		UpstreamEvidenceSubjectBindingVerified: true,
		CallerExactIdentityClaimAuthoritative:  false,
		SemanticEvidenceTypingComplete:         false,
		StrictAdmissionSafeToDeleteEnabled:     false,
		StrictRawJSONCLIAdmission:              true,
		Safety:                                 plan.Safety,
	}
	admission.AdmissionSHA256 = admissionIdentity(admission)
	return admission, nil
}

func requireBoundEvidence(label, hash string, required bool, bound map[string]struct{}) error {
	if required && hash == "" {
		return fmt.Errorf("%s evidence is required", label)
	}
	if hash == "" {
		return nil
	}
	if !validUpperSHA256(hash) {
		return fmt.Errorf("%s evidence identity is invalid", label)
	}
	if _, exists := bound[hash]; !exists {
		return fmt.Errorf("%s evidence is not bound to the exact Event134 work product", label)
	}
	return nil
}

func downgradeUntypedSafeToDelete(plan *Plan) {
	for index := range plan.Decisions {
		decision := &plan.Decisions[index]
		if decision.Disposition != DispositionSafeToDelete {
			continue
		}
		decision.Disposition = DispositionKeepUntilFreeze
		decision.Blockers = append(decision.Blockers, BlockSemanticEvidenceTyping)
		sort.Strings(decision.Blockers)
		decision.ImmediatePreDeleteRevalidation = false
		decision.DeletionAuthorized = false
		plan.Counts.SafeToDelete--
		plan.Counts.KeepUntilModsetFreeze++
	}
	plan.PlanSHA256 = planIdentity(*plan)
}

func admissionIdentity(admission Admission) string {
	copy := admission
	copy.AdmissionSHA256 = ""
	return canonicalIdentity(copy)
}
