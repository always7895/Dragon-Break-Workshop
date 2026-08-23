package capabilityattestation

import (
	"errors"
	"fmt"
	"math"
)

var event134AllowedWorkKinds = map[string]struct{}{
	"archive": {}, "staged_tree": {}, "materialized_tree": {}, "generated_output": {}, "validation_receipt": {}, "sidecar_summary": {},
}

var event134AllowedDirtyScopes = map[string]struct{}{
	"archive": {}, "localization": {}, "profile": {}, "promotion": {}, "runtime": {}, "evidence": {},
}

func validateEvent134FullConsistency(index Event134IndexDocument) error {
	evidenceByID := make(map[string]Event134EvidenceRecord, len(index.Evidence))
	evidenceByContent := make(map[string]string, len(index.Evidence))
	hot := make([]Event134EvidenceRecord, 0, len(index.Evidence))
	cold := make([]Event134EvidenceRecord, 0, len(index.Evidence))
	var evidenceBytes uint64
	hotCount, coldCount := 0, 0
	for _, ev := range index.Evidence {
		if _, exists := evidenceByContent[ev.ContentSHA256]; exists {
			return fmt.Errorf("duplicate Event134 evidence content identity %q", ev.ContentSHA256)
		}
		evidenceByContent[ev.ContentSHA256] = ev.ID
		switch ev.Tier {
		case "hot":
			hotCount++
			if ev.Restorable || ev.SummarySHA256 != "" || ev.RestoreVerificationSHA256 != "" || ev.RetentionClass == "archive" {
				return fmt.Errorf("Event134 hot evidence %q carries cold-only state", ev.ID)
			}
			if ev.RetentionClass != "active" && ev.RetentionClass != "recent" {
				return fmt.Errorf("Event134 hot evidence %q has unsupported retention", ev.ID)
			}
			hot = append(hot, ev)
		case "cold":
			coldCount++
			if ev.RetentionClass != "archive" || !ev.Restorable {
				return fmt.Errorf("Event134 cold evidence %q is not restorable archive evidence", ev.ID)
			}
			if err := validateSHA("Event134 cold summary", ev.SummarySHA256); err != nil {
				return err
			}
			if err := validateSHA("Event134 cold restore verification", ev.RestoreVerificationSHA256); err != nil {
				return err
			}
			cold = append(cold, ev)
		default:
			return fmt.Errorf("Event134 evidence %q has unsupported tier %q", ev.ID, ev.Tier)
		}
		if ev.SizeBytes > math.MaxInt64 || evidenceBytes > math.MaxInt64-ev.SizeBytes {
			return errors.New("Event134 evidence byte aggregate overflow")
		}
		evidenceBytes += ev.SizeBytes
		evidenceByID[ev.ID] = ev
	}

	workByContent := make(map[string]Event134WorkProduct, len(index.WorkProducts))
	referencedEvidence := make(map[string]struct{})
	var workBytes uint64
	verifiedCount, verifyRequiredCount, unmappedCount := 0, 0, 0
	for _, wp := range index.WorkProducts {
		if _, ok := event134AllowedWorkKinds[wp.Kind]; !ok {
			return fmt.Errorf("Event134 work product %q has unsupported kind %q", wp.ID, wp.Kind)
		}
		if _, exists := workByContent[wp.ContentSHA256]; exists {
			return fmt.Errorf("duplicate Event134 work-product content identity %q", wp.ContentSHA256)
		}
		workByContent[wp.ContentSHA256] = wp
		if len(wp.DirtyScopes) > 16 || !strictlySortedUnique(wp.DirtyScopes) {
			return fmt.Errorf("Event134 work product %q dirty scopes are invalid", wp.ID)
		}
		for _, scope := range wp.DirtyScopes {
			if _, ok := event134AllowedDirtyScopes[scope]; !ok {
				return fmt.Errorf("Event134 work product %q has unsupported dirty scope %q", wp.ID, scope)
			}
		}
		switch wp.Status {
		case "verified_present":
			verifiedCount++
			if len(wp.EvidenceRefs) == 0 {
				return fmt.Errorf("verified Event134 work product %q lacks evidence", wp.ID)
			}
		case "verify_required":
			verifyRequiredCount++
		case "unmapped":
			unmappedCount++
			if len(wp.EvidenceRefs) != 0 {
				return fmt.Errorf("unmapped Event134 work product %q claims verification evidence", wp.ID)
			}
		default:
			return fmt.Errorf("Event134 work product %q has unsupported status %q", wp.ID, wp.Status)
		}
		for _, ref := range wp.EvidenceRefs {
			ev, ok := evidenceByID[ref]
			if !ok || ev.SubjectWorkProductID != wp.ID || ev.SubjectContentSHA256 != wp.ContentSHA256 {
				return fmt.Errorf("Event134 work product %q evidence binding mismatch", wp.ID)
			}
			referencedEvidence[ref] = struct{}{}
		}
		if wp.SizeBytes > math.MaxInt64 || workBytes > math.MaxInt64-wp.SizeBytes {
			return errors.New("Event134 work-product byte aggregate overflow")
		}
		workBytes += wp.SizeBytes
	}
	if len(referencedEvidence) != len(evidenceByID) {
		return errors.New("Event134 contains orphan evidence")
	}

	hasIndependentHotProof := func(work Event134WorkProduct) bool {
		for _, ref := range work.EvidenceRefs {
			if ev, ok := evidenceByID[ref]; ok && ev.Tier == "hot" {
				return true
			}
		}
		return false
	}
	for _, ev := range cold {
		summary, ok := workByContent[ev.SummarySHA256]
		if !ok || summary.Kind != "sidecar_summary" || summary.Status != "verified_present" || summary.SourceIdentitySHA256 != ev.ContentSHA256 || !hasIndependentHotProof(summary) {
			return fmt.Errorf("Event134 cold evidence %q summary support is invalid", ev.ID)
		}
		restore, ok := workByContent[ev.RestoreVerificationSHA256]
		if !ok || restore.Kind != "validation_receipt" || restore.Status != "verified_present" || restore.SourceIdentitySHA256 != ev.ContentSHA256 || !hasIndependentHotProof(restore) {
			return fmt.Errorf("Event134 cold evidence %q restore support is invalid", ev.ID)
		}
	}

	if index.Counts.WorkProducts != len(index.WorkProducts) ||
		index.Counts.VerifiedPresent != verifiedCount ||
		index.Counts.VerifyRequired != verifyRequiredCount ||
		index.Counts.Unmapped != unmappedCount ||
		index.Counts.EvidenceRecords != len(index.Evidence) ||
		index.Counts.HotEvidence != hotCount ||
		index.Counts.ColdEvidence != coldCount ||
		index.Counts.ReferencedEvidence != len(referencedEvidence) ||
		index.Counts.WorkProductBytes != workBytes ||
		index.Counts.EvidenceBytes != evidenceBytes {
		return errors.New("Event134 aggregate count or byte drift")
	}

	hotSHA, err := canonicalSHA(hot)
	if err != nil {
		return err
	}
	coldSHA, err := canonicalSHA(cold)
	if err != nil {
		return err
	}
	if hotSHA != index.HotEvidenceManifestSHA256 || coldSHA != index.ColdEvidenceManifestSHA256 {
		return errors.New("Event134 evidence manifest identity mismatch")
	}
	handoff := struct {
		InputDocumentSHA256        string                `json:"input_document_sha256"`
		WorkProducts               []Event134WorkProduct `json:"work_products"`
		HotEvidenceManifestSHA256  string                `json:"hot_evidence_manifest_sha256"`
		ColdEvidenceManifestSHA256 string                `json:"cold_evidence_manifest_sha256"`
	}{
		InputDocumentSHA256:        index.InputDocumentSHA256,
		WorkProducts:               index.WorkProducts,
		HotEvidenceManifestSHA256:  hotSHA,
		ColdEvidenceManifestSHA256: coldSHA,
	}
	handoffSHA, err := canonicalSHA(handoff)
	if err != nil {
		return err
	}
	if handoffSHA != index.HandoffSHA256 {
		return errors.New("Event134 handoff identity mismatch")
	}
	return nil
}

func validateABIInput(input InputDocument) error {
	for _, obs := range input.Observations {
		if obs.ABIKey != "" {
			if err := validateCapability(obs.ABIKey); err != nil {
				return fmt.Errorf("observation %q ABI key: %w", obs.ID, err)
			}
		}
		if (obs.Kind == KindSKSERuntime || obs.Kind == KindNativePlugin) && obs.ABIKey == "" {
			return fmt.Errorf("observation %q must explicitly attest an ABI key", obs.ID)
		}
	}
	for _, req := range input.Requirements {
		for _, clause := range req.Clauses {
			if clause.ABIKey != "" {
				if err := validateCapability(clause.ABIKey); err != nil {
					return fmt.Errorf("requirement %q clause %q ABI key: %w", req.ID, clause.ID, err)
				}
			}
		}
	}
	return nil
}
