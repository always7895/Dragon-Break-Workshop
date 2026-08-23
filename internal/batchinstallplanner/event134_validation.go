package batchinstallplanner

import (
	"errors"
	"fmt"
	"math"
	"sort"

	"skyrimmodops/supervisor/internal/workproductindex"
)

var event134InstallSourceKinds = map[string]struct{}{
	"archive":           {},
	"staged_tree":       {},
	"materialized_tree": {},
	"generated_output":  {},
}

var event134AllWorkKinds = map[string]struct{}{
	"archive":              {},
	"staged_tree":          {},
	"materialized_tree":    {},
	"generated_output":     {},
	"validation_receipt":   {},
	"sidecar_summary":      {},
}

var event134DirtyScopes = map[string]struct{}{
	"archive":      {},
	"localization": {},
	"profile":      {},
	"promotion":    {},
	"runtime":      {},
	"evidence":     {},
}

func validateEvent134Source(index workproductindex.IndexDocument, rawSHA string, event135 Event135Document) (map[string]workproductindex.IndexedWorkProduct, error) {
	if index.SchemaVersion != workproductindex.IndexSchemaVersion || index.Event != 134 || index.ParentEvent != 133 {
		return nil, errors.New("Event134 index identity mismatch")
	}
	if rawSHA != event135.SourceEvent134DocumentSHA256 {
		return nil, errors.New("Event134 raw document does not match the Event135 source binding")
	}
	if index.IndexSHA256 != event135.SourceEvent134IndexSHA256 {
		return nil, errors.New("Event134 semantic identity does not match the Event135 source binding")
	}
	for label, value := range map[string]string{
		"Event134 input document":          index.InputDocumentSHA256,
		"Event134 hot evidence manifest":   index.HotEvidenceManifestSHA256,
		"Event134 cold evidence manifest":  index.ColdEvidenceManifestSHA256,
		"Event134 handoff":                 index.HandoffSHA256,
		"Event134 index semantic identity": index.IndexSHA256,
	} {
		if err := validateSHA(label, value); err != nil {
			return nil, err
		}
	}
	clone := index
	clone.IndexSHA256 = ""
	recomputed, err := canonicalSHA(clone)
	if err != nil {
		return nil, err
	}
	if recomputed != index.IndexSHA256 {
		return nil, errors.New("Event134 index semantic hash mismatch")
	}
	s := index.Safety
	if !s.DevelopmentOnly || !s.ExactIdentityRequired || !s.HotColdEvidenceSeparated || !s.ColdEvidenceRestoreVerificationRequired || !s.ContentAddressedEvidenceRequired || !s.DeterministicHandoff || s.RawEvidenceContentSerialized || s.LocalAbsolutePathSerialized || s.FilesystemReadAuthorized || s.FilesystemWriteAuthorized || s.ProviderCallsAuthorized || s.NetworkCallsAuthorized || s.InstallationAuthorized || s.FormalProfileWriteAuthorized || s.MODActivationAuthorized || s.LOOTExecutionAuthorized || s.LoadOrderPlanningAuthorized || s.LoadOrderApplyAuthorized || s.RuntimeSupervisorIntegrationAuthorized || s.CloudAutomaticInvocation || s.SourcePromotionToMainAuthorized {
		return nil, errors.New("Event134 safety boundary is open or inconsistent")
	}
	if len(index.WorkProducts) > 10000 || len(index.Evidence) > 20000 {
		return nil, errors.New("Event134 aggregate count exceeds limit")
	}

	evidenceByID := make(map[string]workproductindex.IndexedEvidenceRecord, len(index.Evidence))
	evidenceByContent := make(map[string]struct{}, len(index.Evidence))
	hot := make([]workproductindex.IndexedEvidenceRecord, 0, len(index.Evidence))
	cold := make([]workproductindex.IndexedEvidenceRecord, 0, len(index.Evidence))
	var evidenceBytes uint64
	hotCount, coldCount := 0, 0
	for i, ev := range index.Evidence {
		if err := validateOpaqueID("Event134 evidence id", ev.ID); err != nil {
			return nil, err
		}
		if i > 0 && index.Evidence[i-1].ID >= ev.ID {
			return nil, errors.New("Event134 evidence must be strictly sorted and unique")
		}
		if err := validateOpaqueID("Event134 evidence subject", ev.SubjectWorkProductID); err != nil {
			return nil, err
		}
		if err := validateSHA("Event134 evidence subject content", ev.SubjectContentSHA256); err != nil {
			return nil, err
		}
		if err := validateSHA("Event134 evidence content", ev.ContentSHA256); err != nil {
			return nil, err
		}
		if ev.SizeBytes == 0 || ev.SizeBytes > 128<<30 {
			return nil, fmt.Errorf("Event134 evidence %q has invalid size", ev.ID)
		}
		if _, exists := evidenceByContent[ev.ContentSHA256]; exists {
			return nil, fmt.Errorf("duplicate Event134 evidence content identity %q", ev.ContentSHA256)
		}
		evidenceByContent[ev.ContentSHA256] = struct{}{}
		switch ev.Tier {
		case workproductindex.EvidenceTierHot:
			hotCount++
			if ev.Restorable || ev.SummarySHA256 != "" || ev.RestoreVerificationSHA256 != "" || ev.RetentionClass == workproductindex.RetentionArchive {
				return nil, fmt.Errorf("Event134 hot evidence %q carries cold-only state", ev.ID)
			}
			if ev.RetentionClass != workproductindex.RetentionActive && ev.RetentionClass != workproductindex.RetentionRecent {
				return nil, fmt.Errorf("Event134 hot evidence %q has unsupported retention", ev.ID)
			}
			hot = append(hot, ev)
		case workproductindex.EvidenceTierCold:
			coldCount++
			if ev.RetentionClass != workproductindex.RetentionArchive || !ev.Restorable {
				return nil, fmt.Errorf("Event134 cold evidence %q is not restorable archive evidence", ev.ID)
			}
			if err := validateSHA("Event134 cold summary", ev.SummarySHA256); err != nil {
				return nil, err
			}
			if err := validateSHA("Event134 cold restore verification", ev.RestoreVerificationSHA256); err != nil {
				return nil, err
			}
			cold = append(cold, ev)
		default:
			return nil, fmt.Errorf("Event134 evidence %q has unsupported tier %q", ev.ID, ev.Tier)
		}
		if ev.SizeBytes > math.MaxInt64 || evidenceBytes > math.MaxInt64-ev.SizeBytes {
			return nil, errors.New("Event134 evidence byte aggregate overflow")
		}
		evidenceBytes += ev.SizeBytes
		evidenceByID[ev.ID] = ev
	}

	workByID := make(map[string]workproductindex.IndexedWorkProduct, len(index.WorkProducts))
	workByContent := make(map[string]workproductindex.IndexedWorkProduct, len(index.WorkProducts))
	referencedEvidence := make(map[string]struct{})
	var workBytes uint64
	verified, verifyRequired, unmapped := 0, 0, 0
	for i, wp := range index.WorkProducts {
		if err := validateOpaqueID("Event134 work product id", wp.ID); err != nil {
			return nil, err
		}
		if i > 0 && index.WorkProducts[i-1].ID >= wp.ID {
			return nil, errors.New("Event134 work products must be strictly sorted and unique")
		}
		if _, ok := event134AllWorkKinds[wp.Kind]; !ok {
			return nil, fmt.Errorf("Event134 work product %q has unsupported kind %q", wp.ID, wp.Kind)
		}
		if err := validateSHA("Event134 source identity", wp.SourceIdentitySHA256); err != nil {
			return nil, err
		}
		if err := validateSHA("Event134 content identity", wp.ContentSHA256); err != nil {
			return nil, err
		}
		if wp.SizeBytes == 0 || wp.SizeBytes > 128<<30 {
			return nil, fmt.Errorf("Event134 work product %q has invalid size", wp.ID)
		}
		if _, exists := workByContent[wp.ContentSHA256]; exists {
			return nil, fmt.Errorf("duplicate Event134 work-product content identity %q", wp.ContentSHA256)
		}
		if len(wp.EvidenceRefs) > 256 || !strictlySortedUnique(wp.EvidenceRefs) {
			return nil, fmt.Errorf("Event134 work product %q evidence refs are invalid", wp.ID)
		}
		if len(wp.DirtyScopes) > 16 || !strictlySortedUnique(wp.DirtyScopes) {
			return nil, fmt.Errorf("Event134 work product %q dirty scopes are invalid", wp.ID)
		}
		for _, scope := range wp.DirtyScopes {
			if _, ok := event134DirtyScopes[scope]; !ok {
				return nil, fmt.Errorf("Event134 work product %q has unsupported dirty scope %q", wp.ID, scope)
			}
		}
		switch wp.Status {
		case workproductindex.StatusVerifiedPresent:
			verified++
			if len(wp.EvidenceRefs) == 0 {
				return nil, fmt.Errorf("verified Event134 work product %q lacks evidence", wp.ID)
			}
		case workproductindex.StatusVerifyRequired:
			verifyRequired++
		case workproductindex.StatusUnmapped:
			unmapped++
			if len(wp.EvidenceRefs) != 0 {
				return nil, fmt.Errorf("unmapped Event134 work product %q claims verification evidence", wp.ID)
			}
		default:
			return nil, fmt.Errorf("Event134 work product %q has unsupported status %q", wp.ID, wp.Status)
		}
		for _, ref := range wp.EvidenceRefs {
			ev, ok := evidenceByID[ref]
			if !ok || ev.SubjectWorkProductID != wp.ID || ev.SubjectContentSHA256 != wp.ContentSHA256 {
				return nil, fmt.Errorf("Event134 work product %q evidence binding mismatch", wp.ID)
			}
			referencedEvidence[ref] = struct{}{}
		}
		if wp.SizeBytes > math.MaxInt64 || workBytes > math.MaxInt64-wp.SizeBytes {
			return nil, errors.New("Event134 work-product byte aggregate overflow")
		}
		workBytes += wp.SizeBytes
		workByID[wp.ID] = wp
		workByContent[wp.ContentSHA256] = wp
	}
	if len(referencedEvidence) != len(evidenceByID) {
		return nil, errors.New("Event134 contains orphan evidence")
	}

	hasIndependentHotProof := func(work workproductindex.IndexedWorkProduct) bool {
		for _, ref := range work.EvidenceRefs {
			if ev, ok := evidenceByID[ref]; ok && ev.Tier == workproductindex.EvidenceTierHot {
				return true
			}
		}
		return false
	}
	for _, ev := range cold {
		summary, ok := workByContent[ev.SummarySHA256]
		if !ok || summary.Kind != "sidecar_summary" || summary.Status != workproductindex.StatusVerifiedPresent || summary.SourceIdentitySHA256 != ev.ContentSHA256 || !hasIndependentHotProof(summary) {
			return nil, fmt.Errorf("Event134 cold evidence %q summary support is invalid", ev.ID)
		}
		restore, ok := workByContent[ev.RestoreVerificationSHA256]
		if !ok || restore.Kind != "validation_receipt" || restore.Status != workproductindex.StatusVerifiedPresent || restore.SourceIdentitySHA256 != ev.ContentSHA256 || !hasIndependentHotProof(restore) {
			return nil, fmt.Errorf("Event134 cold evidence %q restore support is invalid", ev.ID)
		}
	}

	if index.Counts.WorkProducts != len(index.WorkProducts) || index.Counts.VerifiedPresent != verified || index.Counts.VerifyRequired != verifyRequired || index.Counts.Unmapped != unmapped || index.Counts.EvidenceRecords != len(index.Evidence) || index.Counts.HotEvidence != hotCount || index.Counts.ColdEvidence != coldCount || index.Counts.ReferencedEvidence != len(referencedEvidence) || index.Counts.WorkProductBytes != workBytes || index.Counts.EvidenceBytes != evidenceBytes {
		return nil, errors.New("Event134 aggregate count or byte drift")
	}
	hotSHA, err := canonicalSHA(hot)
	if err != nil {
		return nil, err
	}
	coldSHA, err := canonicalSHA(cold)
	if err != nil {
		return nil, err
	}
	if hotSHA != index.HotEvidenceManifestSHA256 || coldSHA != index.ColdEvidenceManifestSHA256 {
		return nil, errors.New("Event134 evidence manifest identity mismatch")
	}
	handoff := struct {
		InputDocumentSHA256        string                                  `json:"input_document_sha256"`
		WorkProducts               []workproductindex.IndexedWorkProduct `json:"work_products"`
		HotEvidenceManifestSHA256  string                                  `json:"hot_evidence_manifest_sha256"`
		ColdEvidenceManifestSHA256 string                                  `json:"cold_evidence_manifest_sha256"`
	}{
		InputDocumentSHA256:        index.InputDocumentSHA256,
		WorkProducts:               index.WorkProducts,
		HotEvidenceManifestSHA256:  hotSHA,
		ColdEvidenceManifestSHA256: coldSHA,
	}
	handoffSHA, err := canonicalSHA(handoff)
	if err != nil {
		return nil, err
	}
	if handoffSHA != index.HandoffSHA256 {
		return nil, errors.New("Event134 handoff identity mismatch")
	}
	return workByID, nil
}

func validateCandidateSourceBindings(input InputDocument, workProducts map[string]workproductindex.IndexedWorkProduct) error {
	byTriple := make(map[string]workproductindex.IndexedWorkProduct)
	for _, wp := range workProducts {
		if wp.Status != workproductindex.StatusVerifiedPresent {
			continue
		}
		if _, ok := event134InstallSourceKinds[wp.Kind]; !ok {
			continue
		}
		key := wp.SourceIdentitySHA256 + ":" + wp.ContentSHA256 + fmt.Sprintf(":%d", wp.SizeBytes)
		if prior, exists := byTriple[key]; exists {
			return fmt.Errorf("Event134 install-source identity is ambiguous between %q and %q", prior.ID, wp.ID)
		}
		byTriple[key] = wp
	}
	used := make(map[string]string, len(input.Mods))
	for _, mod := range input.Mods {
		key := mod.SourceIdentitySHA256 + ":" + mod.ContentSHA256 + fmt.Sprintf(":%d", mod.SizeBytes)
		wp, ok := byTriple[key]
		if !ok {
			return fmt.Errorf("mod %q source identity is not backed by an Event134 verified install-source work product", mod.ID)
		}
		if prior, exists := used[wp.ID]; exists {
			return fmt.Errorf("mods %q and %q reuse the same Event134 source work product", prior, mod.ID)
		}
		used[wp.ID] = mod.ID
	}
	return nil
}

func sortedEvent134WorkProducts(values []workproductindex.IndexedWorkProduct) []workproductindex.IndexedWorkProduct {
	out := append([]workproductindex.IndexedWorkProduct(nil), values...)
	sort.Slice(out, func(i, j int) bool { return out[i].ID < out[j].ID })
	return out
}
