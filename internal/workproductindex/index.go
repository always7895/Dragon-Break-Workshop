package workproductindex

import (
	"errors"
	"fmt"
	"sort"
)

func BuildBytes(raw []byte) (IndexDocument, error) {
	return buildBytesWithOptions(raw, DefaultOptions())
}

func buildBytesWithOptions(raw []byte, opts Options) (IndexDocument, error) {
	input, inputSHA, err := decodeInputBytes(raw)
	if err != nil {
		return IndexDocument{}, err
	}
	return build(input, inputSHA, opts)
}

func build(input InputDocument, inputSHA string, opts Options) (IndexDocument, error) {
	if err := validateOptions(opts); err != nil {
		return IndexDocument{}, err
	}
	if input.SchemaVersion != InputSchemaVersion {
		return IndexDocument{}, fmt.Errorf("unexpected input schema %q", input.SchemaVersion)
	}
	if len(input.WorkProducts) > opts.MaxWorkProducts {
		return IndexDocument{}, errors.New("work-product limit exceeded")
	}
	if len(input.Evidence) > opts.MaxEvidenceRecords {
		return IndexDocument{}, errors.New("evidence-record limit exceeded")
	}

	evidenceByID := make(map[string]EvidenceRecord, len(input.Evidence))
	evidenceByContent := make(map[string]string, len(input.Evidence))
	evidence := make([]IndexedEvidenceRecord, 0, len(input.Evidence))
	var evidenceBytes uint64
	hotManifest := make([]IndexedEvidenceRecord, 0, len(input.Evidence))
	coldManifest := make([]IndexedEvidenceRecord, 0, len(input.Evidence))
	counts := IndexCounts{EvidenceRecords: len(input.Evidence)}

	for _, item := range input.Evidence {
		if err := validateOpaqueID("evidence id", item.ID); err != nil {
			return IndexDocument{}, err
		}
		if _, exists := evidenceByID[item.ID]; exists {
			return IndexDocument{}, fmt.Errorf("duplicate evidence id %q", item.ID)
		}
		if err := validateOpaqueID("evidence subject work-product id", item.SubjectWorkProductID); err != nil {
			return IndexDocument{}, err
		}
		if err := validateSHA("evidence subject_content_sha256", item.SubjectContentSHA256); err != nil {
			return IndexDocument{}, err
		}
		if err := validateTier(item.Tier); err != nil {
			return IndexDocument{}, err
		}
		if err := validateSHA("evidence content_sha256", item.ContentSHA256); err != nil {
			return IndexDocument{}, err
		}
		if item.SizeBytes == 0 || item.SizeBytes > opts.MaxSingleBytes {
			return IndexDocument{}, fmt.Errorf("evidence %q has invalid size", item.ID)
		}
		if err := validateRetention(item.RetentionClass); err != nil {
			return IndexDocument{}, err
		}
		if prior, exists := evidenceByContent[item.ContentSHA256]; exists {
			return IndexDocument{}, fmt.Errorf("duplicate evidence content identity %q and %q", prior, item.ID)
		}
		if item.Tier == EvidenceTierCold {
			if item.RetentionClass != RetentionArchive {
				return IndexDocument{}, fmt.Errorf("cold evidence %q must use archive retention", item.ID)
			}
			if !item.Restorable {
				return IndexDocument{}, fmt.Errorf("cold evidence %q must be restorable", item.ID)
			}
			if err := validateSHA("cold evidence summary_sha256", item.SummarySHA256); err != nil {
				return IndexDocument{}, err
			}
			if err := validateSHA("cold evidence restore_verification_sha256", item.RestoreVerificationSHA256); err != nil {
				return IndexDocument{}, err
			}
			counts.ColdEvidence++
		} else {
			if item.Restorable {
				return IndexDocument{}, fmt.Errorf("hot evidence %q cannot claim restore verification", item.ID)
			}
			if item.SummarySHA256 != "" || item.RestoreVerificationSHA256 != "" {
				return IndexDocument{}, fmt.Errorf("hot evidence %q must not carry cold-only hashes", item.ID)
			}
			if item.RetentionClass == RetentionArchive {
				return IndexDocument{}, fmt.Errorf("hot evidence %q cannot use archive retention", item.ID)
			}
			counts.HotEvidence++
		}
		var addErr error
		evidenceBytes, addErr = addBounded(evidenceBytes, item.SizeBytes, opts.MaxAggregateBytes)
		if addErr != nil {
			return IndexDocument{}, fmt.Errorf("evidence bytes: %w", addErr)
		}
		indexed := IndexedEvidenceRecord(item)
		evidence = append(evidence, indexed)
		if item.Tier == EvidenceTierHot {
			hotManifest = append(hotManifest, indexed)
		} else {
			coldManifest = append(coldManifest, indexed)
		}
		evidenceByID[item.ID] = item
		evidenceByContent[item.ContentSHA256] = item.ID
	}
	sort.Slice(evidence, func(i, j int) bool { return evidence[i].ID < evidence[j].ID })
	sort.Slice(hotManifest, func(i, j int) bool { return hotManifest[i].ID < hotManifest[j].ID })
	sort.Slice(coldManifest, func(i, j int) bool { return coldManifest[i].ID < coldManifest[j].ID })

	workProducts := make([]IndexedWorkProduct, 0, len(input.WorkProducts))
	workByID := make(map[string]struct{}, len(input.WorkProducts))
	workByContent := make(map[string]WorkProduct, len(input.WorkProducts))
	referencedEvidence := make(map[string]struct{})
	var workBytes uint64
	for _, item := range input.WorkProducts {
		if err := validateOpaqueID("work-product id", item.ID); err != nil {
			return IndexDocument{}, err
		}
		if _, exists := workByID[item.ID]; exists {
			return IndexDocument{}, fmt.Errorf("duplicate work-product id %q", item.ID)
		}
		if _, ok := allowedKinds[item.Kind]; !ok {
			return IndexDocument{}, fmt.Errorf("unsupported work-product kind %q", item.Kind)
		}
		if err := validateSHA("source_identity_sha256", item.SourceIdentitySHA256); err != nil {
			return IndexDocument{}, err
		}
		if err := validateSHA("content_sha256", item.ContentSHA256); err != nil {
			return IndexDocument{}, err
		}
		if item.SizeBytes == 0 || item.SizeBytes > opts.MaxSingleBytes {
			return IndexDocument{}, fmt.Errorf("work product %q has invalid size", item.ID)
		}
		if err := validateStatus(item.Status); err != nil {
			return IndexDocument{}, err
		}
		if err := validateSortedUniqueStrings("evidence refs", item.EvidenceRefs, opts.MaxEvidenceRefs, validateOpaqueID); err != nil {
			return IndexDocument{}, err
		}
		if err := validateDirtyScopes(item.DirtyScopes, opts.MaxDirtyScopes); err != nil {
			return IndexDocument{}, err
		}
		if prior, exists := workByContent[item.ContentSHA256]; exists {
			return IndexDocument{}, fmt.Errorf("duplicate work-product content identity %q and %q", prior.ID, item.ID)
		}
		for _, ref := range item.EvidenceRefs {
			ev, ok := evidenceByID[ref]
			if !ok {
				return IndexDocument{}, fmt.Errorf("work product %q references unknown evidence %q", item.ID, ref)
			}
			if ev.SubjectWorkProductID != item.ID || ev.SubjectContentSHA256 != item.ContentSHA256 {
				return IndexDocument{}, fmt.Errorf("work product %q references evidence %q bound to a different subject", item.ID, ref)
			}
			referencedEvidence[ref] = struct{}{}
		}
		switch item.Status {
		case StatusVerifiedPresent:
			if len(item.EvidenceRefs) == 0 {
				return IndexDocument{}, fmt.Errorf("verified work product %q requires evidence", item.ID)
			}
			counts.VerifiedPresent++
		case StatusVerifyRequired:
			counts.VerifyRequired++
		case StatusUnmapped:
			if len(item.EvidenceRefs) != 0 {
				return IndexDocument{}, fmt.Errorf("unmapped work product %q cannot claim verification evidence", item.ID)
			}
			counts.Unmapped++
		}
		var addErr error
		workBytes, addErr = addBounded(workBytes, item.SizeBytes, opts.MaxAggregateBytes)
		if addErr != nil {
			return IndexDocument{}, fmt.Errorf("work-product bytes: %w", addErr)
		}
		workProducts = append(workProducts, IndexedWorkProduct(item))
		workByID[item.ID] = struct{}{}
		workByContent[item.ContentSHA256] = item
	}
	sort.Slice(workProducts, func(i, j int) bool { return workProducts[i].ID < workProducts[j].ID })

	hasIndependentHotProof := func(work WorkProduct) bool {
		for _, ref := range work.EvidenceRefs {
			if ev, ok := evidenceByID[ref]; ok && ev.Tier == EvidenceTierHot {
				return true
			}
		}
		return false
	}

	for _, item := range input.Evidence {
		if item.Tier != EvidenceTierCold {
			continue
		}
		summary, ok := workByContent[item.SummarySHA256]
		if !ok || summary.Kind != "sidecar_summary" || summary.Status != StatusVerifiedPresent || summary.SourceIdentitySHA256 != item.ContentSHA256 {
			return IndexDocument{}, fmt.Errorf("cold evidence %q summary identity is not backed by a verified sidecar summary bound to the archived content", item.ID)
		}
		if !hasIndependentHotProof(summary) {
			return IndexDocument{}, fmt.Errorf("cold evidence %q summary support lacks independent hot verification evidence", item.ID)
		}
		restore, ok := workByContent[item.RestoreVerificationSHA256]
		if !ok || restore.Kind != "validation_receipt" || restore.Status != StatusVerifiedPresent || restore.SourceIdentitySHA256 != item.ContentSHA256 {
			return IndexDocument{}, fmt.Errorf("cold evidence %q restore identity is not backed by a verified validation receipt bound to the archived content", item.ID)
		}
		if !hasIndependentHotProof(restore) {
			return IndexDocument{}, fmt.Errorf("cold evidence %q restore support lacks independent hot verification evidence", item.ID)
		}
	}

	if len(referencedEvidence) != len(evidenceByID) {
		return IndexDocument{}, errors.New("orphan evidence record is not referenced by its bound work product")
	}
	counts.WorkProducts = len(workProducts)
	counts.ReferencedEvidence = len(referencedEvidence)
	counts.WorkProductBytes = workBytes
	counts.EvidenceBytes = evidenceBytes

	hotSHA, err := canonicalDocumentSHA(hotManifest)
	if err != nil {
		return IndexDocument{}, err
	}
	coldSHA, err := canonicalDocumentSHA(coldManifest)
	if err != nil {
		return IndexDocument{}, err
	}

	handoffPayload := struct {
		InputDocumentSHA256        string               `json:"input_document_sha256"`
		WorkProducts               []IndexedWorkProduct `json:"work_products"`
		HotEvidenceManifestSHA256  string               `json:"hot_evidence_manifest_sha256"`
		ColdEvidenceManifestSHA256 string               `json:"cold_evidence_manifest_sha256"`
	}{
		InputDocumentSHA256:        inputSHA,
		WorkProducts:               workProducts,
		HotEvidenceManifestSHA256:  hotSHA,
		ColdEvidenceManifestSHA256: coldSHA,
	}
	handoffSHA, err := canonicalDocumentSHA(handoffPayload)
	if err != nil {
		return IndexDocument{}, err
	}

	out := IndexDocument{
		SchemaVersion:              IndexSchemaVersion,
		Event:                      134,
		ParentEvent:                133,
		InputDocumentSHA256:        inputSHA,
		WorkProducts:               workProducts,
		Evidence:                   evidence,
		Counts:                     counts,
		HotEvidenceManifestSHA256:  hotSHA,
		ColdEvidenceManifestSHA256: coldSHA,
		HandoffSHA256:              handoffSHA,
		Safety: SafetyBoundary{
			DevelopmentOnly:                         true,
			ExactIdentityRequired:                   true,
			HotColdEvidenceSeparated:                true,
			ColdEvidenceRestoreVerificationRequired: true,
			ContentAddressedEvidenceRequired:        true,
			DeterministicHandoff:                    true,
		},
	}
	clone := out
	clone.IndexSHA256 = ""
	out.IndexSHA256, err = canonicalDocumentSHA(clone)
	if err != nil {
		return IndexDocument{}, err
	}
	return out, nil
}
