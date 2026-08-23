package installcontractplanner

import (
	"errors"
	"fmt"
)

func validateEvent135(doc Event135Document) error {
	if doc.SchemaVersion != Event135SchemaVersion || doc.Event != 135 || doc.ParentEvent != 134 {
		return errors.New("Event135 schema/event binding mismatch")
	}
	if err := validateSHA("Event135 attestation SHA-256", doc.AttestationSHA256); err != nil {
		return err
	}
	copy := doc
	copy.AttestationSHA256 = ""
	sha, err := canonicalSHA(copy)
	if err != nil {
		return err
	}
	if sha != doc.AttestationSHA256 {
		return errors.New("Event135 semantic attestation SHA-256 mismatch")
	}
	if !doc.Safety.DevelopmentOnly || !doc.Safety.ExactVersionAttestationRequired || !doc.Safety.ExactABIAttestationRequired || !doc.Safety.ExactEvidenceBindingRequired || !doc.Safety.CompleteBlockerSetRequired || !doc.Safety.DependencyClosureRequired || doc.Safety.NameRegexCapabilityInferenceAllowed {
		return errors.New("Event135 required safety invariants are not closed")
	}
	if doc.Safety.FilesystemReadAuthorized || doc.Safety.FilesystemWriteAuthorized || doc.Safety.ProviderCallsAuthorized || doc.Safety.NetworkCallsAuthorized || doc.Safety.InstallationAuthorized || doc.Safety.FormalProfileWriteAuthorized || doc.Safety.MODActivationAuthorized || doc.Safety.LOOTExecutionAuthorized || doc.Safety.LoadOrderPlanningAuthorized || doc.Safety.LoadOrderApplyAuthorized || doc.Safety.RuntimeSupervisorIntegrationAuthorized || doc.Safety.CloudAutomaticInvocation || doc.Safety.SourcePromotionToMainAuthorized {
		return errors.New("Event135 production safety boundary is open")
	}
	obsSeen := map[string]struct{}{}
	for _, obs := range doc.Observations {
		if err := validateOpaqueID("Event135 observation id", obs.ID); err != nil {
			return err
		}
		if _, ok := obsSeen[obs.ID]; ok {
			return fmt.Errorf("duplicate Event135 observation %q", obs.ID)
		}
		obsSeen[obs.ID] = struct{}{}
		if err := validateSHA("Event135 observation evidence content", obs.EvidenceContentSHA256); err != nil {
			return err
		}
		if !strictlySortedUnique(obs.Capabilities) {
			return fmt.Errorf("Event135 observation %q capabilities must be strictly sorted and unique", obs.ID)
		}
	}
	return nil
}

func validateEvent136Input(doc Event136InputDocument) (map[string]Event136Mod, error) {
	if doc.SchemaVersion != Event136InputSchema {
		return nil, errors.New("Event136 input schema mismatch")
	}
	if len(doc.Mods) > 10000 {
		return nil, errors.New("Event136 input mod limit exceeded")
	}
	mods := make(map[string]Event136Mod, len(doc.Mods))
	for _, mod := range doc.Mods {
		if err := validateOpaqueID("Event136 mod id", mod.ID); err != nil {
			return nil, err
		}
		if _, ok := mods[mod.ID]; ok {
			return nil, fmt.Errorf("duplicate Event136 mod %q", mod.ID)
		}
		if err := validateSHA("Event136 source identity", mod.SourceIdentitySHA256); err != nil {
			return nil, err
		}
		if err := validateSHA("Event136 content identity", mod.ContentSHA256); err != nil {
			return nil, err
		}
		mods[mod.ID] = mod
	}
	return mods, nil
}

func validateEvent136(doc Event136Document, rawSHA, inputSHA, event135SHA, event135Attestation string, mods map[string]Event136Mod) (map[string][]string, error) {
	if doc.SchemaVersion != Event136OutputSchema || doc.Event != 136 || doc.ParentEvent != 135 {
		return nil, errors.New("Event136 schema/event binding mismatch")
	}
	if doc.SourceEvent135DocumentSHA256 != event135SHA || doc.SourceEvent135AttestationSHA256 != event135Attestation || doc.InputDocumentSHA256 != inputSHA {
		return nil, errors.New("Event136 exact upstream document binding mismatch")
	}
	if err := validateSHA("Event136 raw document SHA-256", rawSHA); err != nil {
		return nil, err
	}
	if err := validateSHA("Event136 plan SHA-256", doc.PlanSHA256); err != nil {
		return nil, err
	}
	copy := doc
	copy.PlanSHA256 = ""
	sha, err := canonicalSHA(copy)
	if err != nil {
		return nil, err
	}
	if sha != doc.PlanSHA256 {
		return nil, errors.New("Event136 semantic plan SHA-256 mismatch")
	}
	if !doc.Safety.DevelopmentOnly || !doc.Safety.PlanningOnly || !doc.Safety.DeterministicTieredBatchingRequired || !doc.Safety.NormalizationByDeltaRequired || !doc.Safety.ExplicitConflictReviewRequired || !doc.Safety.PerModLocalizationGateRequired || !doc.Safety.PerModRuntimeGateRequired || !doc.Safety.SingleWriterRequired || !doc.Safety.ExternalLeaseCASRequired || !doc.Safety.RollbackRequired {
		return nil, errors.New("Event136 required safety invariants are not closed")
	}
	if doc.Safety.MutationAuthorized || doc.Safety.GameMO2FilesystemReadAuthorized || doc.Safety.FilesystemWriteAuthorized || doc.Safety.ProviderCallsAuthorized || doc.Safety.NetworkCallsAuthorized || doc.Safety.ProcessTerminationAuthorized || doc.Safety.InstallationAuthorized || doc.Safety.FormalProfileWriteAuthorized || doc.Safety.MODActivationAuthorized || doc.Safety.LOOTExecutionAuthorized || doc.Safety.LoadOrderPlanningAuthorized || doc.Safety.LoadOrderApplyAuthorized || doc.Safety.RuntimeSupervisorIntegrationAuthorized || doc.Safety.CloudAutomaticInvocation || doc.Safety.SourcePromotionToMainAuthorized {
		return nil, errors.New("Event136 production safety boundary is open")
	}
	if doc.Counts.InputMods != len(mods) || doc.Counts.Batches != len(doc.Batches) || doc.Counts.BlockedMods != len(doc.BlockedMods) {
		return nil, errors.New("Event136 aggregate count drift")
	}
	blocked := make(map[string][]string, len(doc.BlockedMods))
	plannedCount := 0
	plannedSeen := map[string]struct{}{}
	for _, batch := range doc.Batches {
		if !batch.MutationSerialized || !batch.ExternalLeaseCASRequired || batch.PreflightParallelism < 1 {
			return nil, fmt.Errorf("Event136 batch %q safety invariant mismatch", batch.ID)
		}
		for _, planned := range batch.Mods {
			if _, ok := mods[planned.ID]; !ok {
				return nil, fmt.Errorf("Event136 planned unknown mod %q", planned.ID)
			}
			if _, dup := plannedSeen[planned.ID]; dup {
				return nil, fmt.Errorf("Event136 planned mod %q appears multiple times", planned.ID)
			}
			plannedSeen[planned.ID] = struct{}{}
			plannedCount++
		}
	}
	if doc.Counts.PlannedMods != plannedCount {
		return nil, errors.New("Event136 planned-mod count drift")
	}
	for _, b := range doc.BlockedMods {
		if _, ok := mods[b.ModID]; !ok {
			return nil, fmt.Errorf("Event136 blocked unknown mod %q", b.ModID)
		}
		if _, dup := blocked[b.ModID]; dup {
			return nil, fmt.Errorf("duplicate Event136 blocked mod %q", b.ModID)
		}
		if len(b.Codes) == 0 || !strictlySortedUnique(b.Codes) {
			return nil, fmt.Errorf("Event136 blocked codes for %q must be non-empty, sorted, unique", b.ModID)
		}
		blocked[b.ModID] = append([]string(nil), b.Codes...)
	}
	if doc.PlanAdmissible != (len(doc.BlockedMods) == 0) {
		return nil, errors.New("Event136 admissibility/count mismatch")
	}
	return blocked, nil
}

func validateFacts(input InputDocument) (map[string]Fact, error) {
	if input.SchemaVersion != InputSchemaVersion {
		return nil, errors.New("Event137 input schema mismatch")
	}
	if len(input.Facts) > 4096 || len(input.FOMODContracts) > 10000 || len(input.GeneratorContracts) > 10000 {
		return nil, errors.New("Event137 input count limit exceeded")
	}
	facts := make(map[string]Fact, len(input.Facts))
	keys := make([]string, 0, len(input.Facts))
	for _, fact := range input.Facts {
		if err := validateCapability("fact key", fact.Key); err != nil {
			return nil, err
		}
		if len(fact.Value) > 1024 {
			return nil, fmt.Errorf("fact %q value exceeds limit", fact.Key)
		}
		if err := validateSHA("fact evidence", fact.EvidenceSHA256); err != nil {
			return nil, err
		}
		if _, ok := facts[fact.Key]; ok {
			return nil, fmt.Errorf("duplicate fact %q", fact.Key)
		}
		facts[fact.Key] = fact
		keys = append(keys, fact.Key)
	}
	if !strictlySortedUnique(keys) {
		return nil, errors.New("Event137 facts must be strictly sorted and unique")
	}
	return facts, nil
}

func validateReviewCoverage(input InputDocument, mods map[string]Event136Mod, blocked136 map[string][]string) (map[string]FOMODReview, map[string]GeneratorReview, error) {
	fomod := map[string]FOMODReview{}
	generator := map[string]GeneratorReview{}
	for _, review := range input.FOMODContracts {
		mod, ok := mods[review.ModID]
		if !ok || mod.InstallMode != InstallModeFOMOD {
			return nil, nil, fmt.Errorf("FOMOD contract references non-FOMOD mod %q", review.ModID)
		}
		if len(nonInstallerBlockers(blocked136[review.ModID])) != 0 {
			return nil, nil, fmt.Errorf("FOMOD contract supplied for upstream-blocked mod %q", review.ModID)
		}
		if _, dup := fomod[review.ModID]; dup {
			return nil, nil, fmt.Errorf("duplicate FOMOD contract for %q", review.ModID)
		}
		fomod[review.ModID] = review
	}
	for _, review := range input.GeneratorContracts {
		mod, ok := mods[review.ModID]
		if !ok || mod.InstallMode != InstallModeGenerator {
			return nil, nil, fmt.Errorf("generator contract references non-generator mod %q", review.ModID)
		}
		if len(nonInstallerBlockers(blocked136[review.ModID])) != 0 {
			return nil, nil, fmt.Errorf("generator contract supplied for upstream-blocked mod %q", review.ModID)
		}
		if _, dup := generator[review.ModID]; dup {
			return nil, nil, fmt.Errorf("duplicate generator contract for %q", review.ModID)
		}
		generator[review.ModID] = review
	}
	return fomod, generator, nil
}

func nonInstallerBlockers(codes []string) []string {
	out := make([]string, 0, len(codes))
	for _, code := range codes {
		if code != "installer_contract_unavailable" {
			out = append(out, code)
		}
	}
	return out
}
