package batchinstallplanner

import (
	"errors"
	"fmt"
	"math"
	"sort"
)

var allowedTiers = map[string]int{
	TierFoundation: 0,
	TierRuntime:    1,
	TierFramework:  2,
	TierContent:    3,
	TierGameplay:   4,
	TierVisual:     5,
	TierPatch:      6,
	TierGenerated:  7,
}

func validateInput(input InputDocument, requirements map[string]Event135Requirement) error {
	if input.SchemaVersion != InputSchemaVersion {
		return errors.New("input schema version mismatch")
	}
	if input.MaxBatchMods < 1 || input.MaxBatchMods > 256 {
		return errors.New("max_batch_mods must be within 1..256")
	}
	if input.MaxReadOnlyParallel < 1 || input.MaxReadOnlyParallel > 32 {
		return errors.New("max_read_only_parallel must be within 1..32")
	}
	if len(input.Mods) == 0 || len(input.Mods) > 10000 {
		return errors.New("mod candidate count must be within bounds")
	}
	if len(input.ConflictReviews) > 10000 {
		return errors.New("conflict review count exceeds limit")
	}
	modIDs := make(map[string]struct{}, len(input.Mods))
	var totalBytes uint64
	totalPlacements := 0
	for _, mod := range input.Mods {
		if err := validateOpaqueID("mod id", mod.ID); err != nil {
			return err
		}
		if _, exists := modIDs[mod.ID]; exists {
			return fmt.Errorf("duplicate mod id %q", mod.ID)
		}
		modIDs[mod.ID] = struct{}{}
		if _, ok := allowedTiers[mod.Tier]; !ok {
			return fmt.Errorf("mod %q has unsupported tier %q", mod.ID, mod.Tier)
		}
		if mod.InstallMode != InstallModeStatic && mod.InstallMode != InstallModeFOMOD && mod.InstallMode != InstallModeGenerator {
			return fmt.Errorf("mod %q has unsupported install mode %q", mod.ID, mod.InstallMode)
		}
		if err := validateSHA("mod source identity", mod.SourceIdentitySHA256); err != nil {
			return err
		}
		if err := validateSHA("mod content identity", mod.ContentSHA256); err != nil {
			return err
		}
		if mod.SizeBytes == 0 || mod.SizeBytes > 128<<30 {
			return fmt.Errorf("mod %q size is outside bounds", mod.ID)
		}
		if mod.SizeBytes > math.MaxInt64 || totalBytes > math.MaxInt64-mod.SizeBytes {
			return errors.New("mod aggregate byte overflow")
		}
		totalBytes += mod.SizeBytes
		if len(mod.Dependencies) > 256 || !strictlySortedUnique(mod.Dependencies) {
			return fmt.Errorf("mod %q dependencies must be bounded, strictly sorted, and unique", mod.ID)
		}
		if len(mod.RequiredCapabilityRequirements) > 256 || !strictlySortedUnique(mod.RequiredCapabilityRequirements) {
			return fmt.Errorf("mod %q capability requirements must be bounded, strictly sorted, and unique", mod.ID)
		}
		for _, reqID := range mod.RequiredCapabilityRequirements {
			if _, ok := requirements[reqID]; !ok {
				return fmt.Errorf("mod %q references unknown Event135 requirement %q", mod.ID, reqID)
			}
		}
		if err := validateGate("localization", mod.ID, mod.LocalizationGate); err != nil {
			return err
		}
		if err := validateGate("runtime", mod.ID, mod.RuntimeGate); err != nil {
			return err
		}
		if len(mod.Placements) == 0 || len(mod.Placements) > 50000 {
			return fmt.Errorf("mod %q placement count must be within bounds", mod.ID)
		}
		totalPlacements += len(mod.Placements)
		if totalPlacements > 200000 {
			return errors.New("aggregate placement limit exceeded")
		}
		seenTargets := map[string]struct{}{}
		for _, placement := range mod.Placements {
			key, err := windowsTargetKey(placement.Target)
			if err != nil {
				return fmt.Errorf("mod %q target %q: %w", mod.ID, placement.Target, err)
			}
			if _, exists := seenTargets[key]; exists {
				return fmt.Errorf("mod %q contains a case-insensitive duplicate target %q", mod.ID, placement.Target)
			}
			seenTargets[key] = struct{}{}
			if err := validateSHA("placement source", placement.SourceSHA256); err != nil {
				return err
			}
			if err := validateSHA("placement effective", placement.EffectiveSHA256); err != nil {
				return err
			}
			switch placement.Normalization {
			case NormalizationIdentity:
				if placement.SourceSHA256 != placement.EffectiveSHA256 || placement.NormalizationDeltaSHA256 != "" {
					return fmt.Errorf("mod %q identity placement %q has normalization drift", mod.ID, placement.Target)
				}
			case NormalizationOverlayDelta:
				if placement.SourceSHA256 == placement.EffectiveSHA256 {
					return fmt.Errorf("mod %q overlay-delta placement %q does not change content", mod.ID, placement.Target)
				}
				if err := validateSHA("normalization delta", placement.NormalizationDeltaSHA256); err != nil {
					return err
				}
			default:
				return fmt.Errorf("mod %q target %q has unsupported normalization %q", mod.ID, placement.Target, placement.Normalization)
			}
		}
	}
	for _, mod := range input.Mods {
		for _, dep := range mod.Dependencies {
			if dep == mod.ID {
				return fmt.Errorf("mod %q depends on itself", mod.ID)
			}
			if _, ok := modIDs[dep]; !ok {
				return fmt.Errorf("mod %q depends on unknown mod %q", mod.ID, dep)
			}
		}
	}
	if err := rejectModCycles(input.Mods); err != nil {
		return err
	}
	reviewTargets := map[string]struct{}{}
	for _, review := range input.ConflictReviews {
		key, err := windowsTargetKey(review.Target)
		if err != nil {
			return fmt.Errorf("conflict review target %q: %w", review.Target, err)
		}
		if _, exists := reviewTargets[key]; exists {
			return fmt.Errorf("duplicate conflict review target %q", review.Target)
		}
		reviewTargets[key] = struct{}{}
		if !review.Complete {
			return fmt.Errorf("conflict review %q must be complete when present", review.Target)
		}
		if review.Decision != ConflictDecisionSelectWinner && review.Decision != ConflictDecisionBlockTarget {
			return fmt.Errorf("conflict review %q has unsupported decision %q", review.Target, review.Decision)
		}
		if err := validateSHA("conflict review identity", review.ReviewSHA256); err != nil {
			return err
		}
		if review.Decision == ConflictDecisionSelectWinner {
			if err := validateOpaqueID("conflict winner mod id", review.WinnerModID); err != nil {
				return err
			}
		} else if review.WinnerModID != "" {
			return fmt.Errorf("block-target review %q cannot name a winner", review.Target)
		}
	}
	return nil
}

func validateGate(kind, modID string, gate GateState) error {
	if gate.Verified {
		if err := validateSHA(kind+" gate evidence", gate.EvidenceSHA256); err != nil {
			return fmt.Errorf("mod %q: %w", modID, err)
		}
	} else if gate.EvidenceSHA256 != "" {
		return fmt.Errorf("mod %q %s gate carries evidence while unverified", modID, kind)
	}
	if !gate.Required && gate.Verified {
		return fmt.Errorf("mod %q %s gate cannot be verified when not required", modID, kind)
	}
	return nil
}

func rejectModCycles(mods []ModCandidate) error {
	deps := make(map[string][]string, len(mods))
	for _, mod := range mods {
		deps[mod.ID] = mod.Dependencies
	}
	state := map[string]uint8{}
	var visit func(string) error
	visit = func(id string) error {
		switch state[id] {
		case 1:
			return fmt.Errorf("mod dependency cycle contains %q", id)
		case 2:
			return nil
		}
		state[id] = 1
		for _, dep := range deps[id] {
			if err := visit(dep); err != nil {
				return err
			}
		}
		state[id] = 2
		return nil
	}
	ids := make([]string, 0, len(deps))
	for id := range deps {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	for _, id := range ids {
		if err := visit(id); err != nil {
			return err
		}
	}
	return nil
}
