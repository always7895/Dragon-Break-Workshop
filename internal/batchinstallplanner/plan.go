package batchinstallplanner

import (
	"errors"
	"fmt"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/workproductindex"
)

type placementMember struct {
	ModID     string
	Target    string
	Placement Placement
}

func BuildFromRaw(event134Raw, event135Raw, inputRaw []byte) (OutputDocument, error) {
	decoded135, err := decodeStrict[Event135Document](event135Raw, "Event135 attestation document")
	if err != nil {
		return OutputDocument{}, err
	}
	requirements, err := validateEvent135(decoded135.Value)
	if err != nil {
		return OutputDocument{}, err
	}
	decoded134, err := decodeStrict[workproductindex.IndexDocument](event134Raw, "Event134 work-product/evidence index document")
	if err != nil {
		return OutputDocument{}, err
	}
	workProducts, err := validateEvent134Source(decoded134.Value, decoded134.SHA256, decoded135.Value)
	if err != nil {
		return OutputDocument{}, err
	}
	decodedInput, err := decodeStrict[InputDocument](inputRaw, "Event136 input document")
	if err != nil {
		return OutputDocument{}, err
	}
	if err := validateInput(decodedInput.Value, requirements); err != nil {
		return OutputDocument{}, err
	}
	if err := validateCandidateSourceBindings(decodedInput.Value, workProducts); err != nil {
		return OutputDocument{}, err
	}

	mods := append([]ModCandidate(nil), decodedInput.Value.Mods...)
	sort.Slice(mods, func(i, j int) bool { return mods[i].ID < mods[j].ID })
	modByID := make(map[string]ModCandidate, len(mods))
	blocked := make(map[string]map[string]struct{}, len(mods))
	for _, mod := range mods {
		modByID[mod.ID] = mod
		if !decoded135.Value.CompatibilityAdmissible {
			addBlocker(blocked, mod.ID, "upstream_compatibility_inadmissible")
		}
		if mod.InstallMode != InstallModeStatic {
			addBlocker(blocked, mod.ID, "installer_contract_unavailable")
		}
		if mod.LocalizationGate.Required && !mod.LocalizationGate.Verified {
			addBlocker(blocked, mod.ID, "localization_gate_unverified")
		}
		if mod.RuntimeGate.Required && !mod.RuntimeGate.Verified {
			addBlocker(blocked, mod.ID, "runtime_gate_unverified")
		}
		for _, reqID := range mod.RequiredCapabilityRequirements {
			if !requirements[reqID].Satisfied {
				addBlocker(blocked, mod.ID, "capability_requirement_unsatisfied")
			}
		}
		for _, depID := range mod.Dependencies {
			if allowedTiers[modByIDOr(modByID, mods, depID).Tier] > allowedTiers[mod.Tier] {
				addBlocker(blocked, mod.ID, "tier_dependency_inversion")
			}
		}
	}

	conflicts, suppressed, conflictBlocks, counts, err := buildConflictGraph(mods, decodedInput.Value.ConflictReviews)
	if err != nil {
		return OutputDocument{}, err
	}
	for modID, codes := range conflictBlocks {
		for code := range codes {
			addBlocker(blocked, modID, code)
		}
	}

	propagateDependencyBlocks(mods, blocked)
	order, err := topologicalEligibleOrder(mods, blocked)
	if err != nil {
		return OutputDocument{}, err
	}
	batches := buildBatches(order, modByID, suppressed, decodedInput.Value.MaxBatchMods, decodedInput.Value.MaxReadOnlyParallel)
	blockedMods := flattenBlocked(blocked)

	counts.InputMods = len(mods)
	counts.PlannedMods = len(order)
	counts.BlockedMods = len(blockedMods)
	counts.Batches = len(batches)

	out := OutputDocument{
		SchemaVersion:                   OutputSchemaVersion,
		Event:                           136,
		ParentEvent:                     135,
		SourceEvent135DocumentSHA256:    decoded135.SHA256,
		SourceEvent135AttestationSHA256: decoded135.Value.AttestationSHA256,
		InputDocumentSHA256:             decodedInput.SHA256,
		Batches:                         batches,
		Conflicts:                       conflicts,
		BlockedMods:                     blockedMods,
		Counts:                          counts,
		PlanAdmissible:                  len(blockedMods) == 0,
		Safety: SafetyBoundary{
			DevelopmentOnly:                        true,
			PlanningOnly:                           true,
			DeterministicTieredBatchingRequired:    true,
			NormalizationByDeltaRequired:           true,
			ExplicitConflictReviewRequired:         true,
			PerModLocalizationGateRequired:         true,
			PerModRuntimeGateRequired:              true,
			SingleWriterRequired:                   true,
			ExternalLeaseCASRequired:               true,
			RollbackRequired:                       true,
			MutationAuthorized:                     false,
			GameMO2FilesystemReadAuthorized:        false,
			FilesystemWriteAuthorized:              false,
			ProviderCallsAuthorized:                false,
			NetworkCallsAuthorized:                 false,
			ProcessTerminationAuthorized:           false,
			InstallationAuthorized:                 false,
			FormalProfileWriteAuthorized:           false,
			MODActivationAuthorized:                false,
			LOOTExecutionAuthorized:                false,
			LoadOrderPlanningAuthorized:            false,
			LoadOrderApplyAuthorized:               false,
			RuntimeSupervisorIntegrationAuthorized: false,
			CloudAutomaticInvocation:               false,
			SourcePromotionToMainAuthorized:        false,
		},
	}
	sha, err := planSHA(out)
	if err != nil {
		return OutputDocument{}, err
	}
	out.PlanSHA256 = sha
	return out, nil
}

func modByIDOr(index map[string]ModCandidate, mods []ModCandidate, id string) ModCandidate {
	if mod, ok := index[id]; ok {
		return mod
	}
	for _, mod := range mods {
		if mod.ID == id {
			return mod
		}
	}
	return ModCandidate{}
}

func addBlocker(blocked map[string]map[string]struct{}, modID, code string) {
	set := blocked[modID]
	if set == nil {
		set = map[string]struct{}{}
		blocked[modID] = set
	}
	set[code] = struct{}{}
}

func buildConflictGraph(mods []ModCandidate, reviews []ConflictReview) ([]ConflictResult, map[string][]string, map[string]map[string]struct{}, Counts, error) {
	byTarget := map[string][]placementMember{}
	canonicalTarget := map[string]string{}
	counts := Counts{}
	for _, mod := range mods {
		for _, placement := range mod.Placements {
			counts.Placements++
			if placement.Normalization == NormalizationIdentity {
				counts.IdentityPlacements++
			} else {
				counts.OverlayDeltaPlacements++
			}
			key, _ := windowsTargetKey(placement.Target)
			if prior, ok := canonicalTarget[key]; ok && prior != placement.Target {
				return nil, nil, nil, Counts{}, fmt.Errorf("cross-mod target case drift between %q and %q", prior, placement.Target)
			}
			canonicalTarget[key] = placement.Target
			byTarget[key] = append(byTarget[key], placementMember{ModID: mod.ID, Target: placement.Target, Placement: placement})
		}
	}
	allTargetKeys := make([]string, 0, len(byTarget))
	for key := range byTarget {
		allTargetKeys = append(allTargetKeys, key)
	}
	sort.Strings(allTargetKeys)
	for i := 0; i+1 < len(allTargetKeys); i++ {
		if strings.HasPrefix(allTargetKeys[i+1], allTargetKeys[i]+"/") {
			return nil, nil, nil, Counts{}, fmt.Errorf("planned file target %q is an ancestor of %q", canonicalTarget[allTargetKeys[i]], canonicalTarget[allTargetKeys[i+1]])
		}
	}
	reviewByKey := map[string]ConflictReview{}
	for _, review := range reviews {
		key, _ := windowsTargetKey(review.Target)
		reviewByKey[key] = review
	}

	keys := make([]string, 0, len(byTarget))
	for key, members := range byTarget {
		if len(members) > 1 {
			keys = append(keys, key)
		}
	}
	sort.Strings(keys)
	conflicts := make([]ConflictResult, 0, len(keys))
	suppressed := map[string][]string{}
	conflictBlocks := map[string]map[string]struct{}{}
	usedReviews := map[string]struct{}{}
	for _, key := range keys {
		members := append([]placementMember(nil), byTarget[key]...)
		sort.Slice(members, func(i, j int) bool {
			if members[i].ModID != members[j].ModID {
				return members[i].ModID < members[j].ModID
			}
			return members[i].Placement.EffectiveSHA256 < members[j].Placement.EffectiveSHA256
		})
		result := ConflictResult{Target: canonicalTarget[key]}
		hashes := map[string]struct{}{}
		memberIDs := map[string]struct{}{}
		for _, member := range members {
			hashes[member.Placement.EffectiveSHA256] = struct{}{}
			memberIDs[member.ModID] = struct{}{}
			result.Members = append(result.Members, ConflictMember{ModID: member.ModID, EffectiveSHA256: member.Placement.EffectiveSHA256})
		}
		if len(hashes) == 1 {
			if _, exists := reviewByKey[key]; exists {
				return nil, nil, nil, Counts{}, fmt.Errorf("identical overlap %q must not carry a content-conflict review", result.Target)
			}
			counts.IdenticalOverlaps++
			result.Class = ConflictClassIdentical
			result.Resolution = ResolutionDedupeIdentical
			result.WinnerModID = members[0].ModID
			for _, member := range members[1:] {
				suppressed[member.ModID] = append(suppressed[member.ModID], result.Target)
			}
		} else {
			counts.ContentConflicts++
			result.Class = ConflictClassContent
			review, exists := reviewByKey[key]
			if !exists {
				result.Resolution = ResolutionUnresolved
				counts.UnresolvedOrBlockedConflicts++
				for modID := range memberIDs {
					addBlocker(conflictBlocks, modID, "conflict_unresolved")
				}
			} else {
				usedReviews[key] = struct{}{}
				if review.Target != result.Target {
					return nil, nil, nil, Counts{}, fmt.Errorf("conflict review target case drift for %q", result.Target)
				}
				counts.ReviewedContentConflicts++
				result.ReviewSHA256 = review.ReviewSHA256
				switch review.Decision {
				case ConflictDecisionSelectWinner:
					if _, ok := memberIDs[review.WinnerModID]; !ok {
						return nil, nil, nil, Counts{}, fmt.Errorf("conflict review %q selects non-member mod %q", result.Target, review.WinnerModID)
					}
					result.Resolution = ResolutionSelectWinner
					result.WinnerModID = review.WinnerModID
					for modID := range memberIDs {
						if modID != review.WinnerModID {
							suppressed[modID] = append(suppressed[modID], result.Target)
						}
					}
				case ConflictDecisionBlockTarget:
					result.Resolution = ResolutionBlockTarget
					counts.UnresolvedOrBlockedConflicts++
					for modID := range memberIDs {
						addBlocker(conflictBlocks, modID, "conflict_blocked")
					}
				default:
					return nil, nil, nil, Counts{}, errors.New("validated review decision became unsupported")
				}
			}
		}
		conflicts = append(conflicts, result)
	}
	for key, review := range reviewByKey {
		if _, ok := usedReviews[key]; !ok {
			return nil, nil, nil, Counts{}, fmt.Errorf("conflict review %q does not bind a differing-content conflict", review.Target)
		}
	}
	for modID := range suppressed {
		sort.Strings(suppressed[modID])
	}
	return conflicts, suppressed, conflictBlocks, counts, nil
}

func propagateDependencyBlocks(mods []ModCandidate, blocked map[string]map[string]struct{}) {
	changed := true
	for changed {
		changed = false
		for _, mod := range mods {
			if len(blocked[mod.ID]) > 0 {
				continue
			}
			for _, depID := range mod.Dependencies {
				if len(blocked[depID]) > 0 {
					addBlocker(blocked, mod.ID, "dependency_blocked")
					changed = true
					break
				}
			}
		}
	}
}

func topologicalEligibleOrder(mods []ModCandidate, blocked map[string]map[string]struct{}) ([]string, error) {
	eligible := map[string]ModCandidate{}
	indegree := map[string]int{}
	dependents := map[string][]string{}
	for _, mod := range mods {
		if len(blocked[mod.ID]) != 0 {
			continue
		}
		eligible[mod.ID] = mod
		indegree[mod.ID] = 0
	}
	for _, mod := range eligible {
		for _, dep := range mod.Dependencies {
			if _, ok := eligible[dep]; !ok {
				return nil, fmt.Errorf("eligible mod %q has non-eligible dependency %q after blocker propagation", mod.ID, dep)
			}
			indegree[mod.ID]++
			dependents[dep] = append(dependents[dep], mod.ID)
		}
	}
	for dep := range dependents {
		sort.Strings(dependents[dep])
	}
	order := make([]string, 0, len(eligible))
	for len(order) < len(eligible) {
		ready := make([]string, 0)
		for id, degree := range indegree {
			if degree == 0 {
				ready = append(ready, id)
			}
		}
		if len(ready) == 0 {
			return nil, errors.New("eligible dependency graph unexpectedly contains a cycle")
		}
		sort.Slice(ready, func(i, j int) bool {
			a, b := eligible[ready[i]], eligible[ready[j]]
			if allowedTiers[a.Tier] != allowedTiers[b.Tier] {
				return allowedTiers[a.Tier] < allowedTiers[b.Tier]
			}
			return a.ID < b.ID
		})
		id := ready[0]
		order = append(order, id)
		delete(indegree, id)
		for _, child := range dependents[id] {
			indegree[child]--
		}
	}
	return order, nil
}

func buildBatches(order []string, mods map[string]ModCandidate, suppressed map[string][]string, maxBatch, maxParallel int) []Batch {
	var batches []Batch
	for _, id := range order {
		mod := mods[id]
		needNew := len(batches) == 0 || batches[len(batches)-1].Tier != mod.Tier || len(batches[len(batches)-1].Mods) >= maxBatch
		if needNew {
			batches = append(batches, Batch{
				ID:                       fmt.Sprintf("batch-%05d", len(batches)+1),
				Tier:                     mod.Tier,
				MutationSerialized:       true,
				ExternalLeaseCASRequired: true,
			})
		}
		batch := &batches[len(batches)-1]
		batch.Mods = append(batch.Mods, PlannedMod{ID: id, SuppressedTargets: append([]string(nil), suppressed[id]...)})
	}
	for i := range batches {
		batch := &batches[i]
		batch.PreflightParallelism = maxParallel
		if batch.PreflightParallelism > len(batch.Mods) {
			batch.PreflightParallelism = len(batch.Mods)
		}
		batch.RollbackModIDs = make([]string, len(batch.Mods))
		for j := range batch.Mods {
			batch.RollbackModIDs[len(batch.Mods)-1-j] = batch.Mods[j].ID
		}
	}
	return batches
}

func flattenBlocked(blocked map[string]map[string]struct{}) []BlockedMod {
	ids := make([]string, 0, len(blocked))
	for id, codes := range blocked {
		if len(codes) > 0 {
			ids = append(ids, id)
		}
	}
	sort.Strings(ids)
	out := make([]BlockedMod, 0, len(ids))
	for _, id := range ids {
		codes := make([]string, 0, len(blocked[id]))
		for code := range blocked[id] {
			codes = append(codes, code)
		}
		sort.Strings(codes)
		out = append(out, BlockedMod{ModID: id, Codes: codes})
	}
	return out
}

func planSHA(out OutputDocument) (string, error) {
	copy := out
	copy.PlanSHA256 = ""
	return canonicalSHA(copy)
}
