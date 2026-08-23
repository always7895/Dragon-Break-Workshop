package installcontractplanner

import (
	"errors"
	"fmt"
	"sort"
	"strings"
)

func resolveFOMOD(mod Event136Mod, review FOMODReview, facts map[string]Fact) (ResolvedFOMOD, error) {
	if err := validateSHA("FOMOD installer manifest", review.InstallerManifestSHA256); err != nil {
		return ResolvedFOMOD{}, err
	}
	if err := validateSHA("FOMOD review", review.ReviewSHA256); err != nil {
		return ResolvedFOMOD{}, err
	}
	if len(review.Groups) == 0 || len(review.Groups) > 256 {
		return ResolvedFOMOD{}, errors.New("FOMOD group count out of range")
	}
	selected := []string{}
	placements := []ContractPlacement{}
	targets := map[string]string{}
	groupIDs := make([]string, 0, len(review.Groups))
	for _, group := range review.Groups {
		if err := validateOpaqueID("FOMOD group id", group.ID); err != nil {
			return ResolvedFOMOD{}, err
		}
		groupIDs = append(groupIDs, group.ID)
		if len(group.Options) == 0 || len(group.Options) > 256 {
			return ResolvedFOMOD{}, fmt.Errorf("FOMOD group %q option count out of range", group.ID)
		}
		if group.Mode != FOMODSelectExactlyOne && group.Mode != FOMODSelectAtLeastOne && group.Mode != FOMODSelectAny {
			return ResolvedFOMOD{}, fmt.Errorf("FOMOD group %q mode unsupported", group.ID)
		}
		optionIDs := make([]string, 0, len(group.Options))
		selectedInGroup := 0
		for _, option := range group.Options {
			if err := validateOpaqueID("FOMOD option id", option.ID); err != nil {
				return ResolvedFOMOD{}, err
			}
			if len(option.Placements) > 100000 {
				return ResolvedFOMOD{}, fmt.Errorf("FOMOD option %s/%s placement count exceeds limit", group.ID, option.ID)
			}
			optionIDs = append(optionIDs, option.ID)
			eligible, err := conditionsSatisfied(option.Conditions, facts)
			if err != nil {
				return ResolvedFOMOD{}, fmt.Errorf("FOMOD option %s/%s: %w", group.ID, option.ID, err)
			}
			if option.Selected && !eligible {
				return ResolvedFOMOD{}, fmt.Errorf("FOMOD option %s/%s selected while ineligible", group.ID, option.ID)
			}
			if !option.Selected {
				continue
			}
			if len(option.Placements) > 1000000-len(placements) {
				return ResolvedFOMOD{}, errors.New("FOMOD selected placement aggregate exceeds limit")
			}
			selectedInGroup++
			selected = append(selected, group.ID+"/"+option.ID)
			for _, placement := range option.Placements {
				if _, err := windowsRelativePathKey(placement.SourceRelativePath); err != nil {
					return ResolvedFOMOD{}, err
				}
				key, err := windowsRelativePathKey(placement.Target)
				if err != nil {
					return ResolvedFOMOD{}, err
				}
				if err := validateSHA("FOMOD placement content", placement.ContentSHA256); err != nil {
					return ResolvedFOMOD{}, err
				}
				if prior, exists := targets[key]; exists {
					return ResolvedFOMOD{}, fmt.Errorf("FOMOD target collision between %q and %q", prior, placement.Target)
				}
				targets[key] = placement.Target
				placements = append(placements, placement)
			}
		}
		if !strictlySortedUnique(optionIDs) {
			return ResolvedFOMOD{}, fmt.Errorf("FOMOD group %q options must be strictly sorted and unique", group.ID)
		}
		switch group.Mode {
		case FOMODSelectExactlyOne:
			if selectedInGroup != 1 {
				return ResolvedFOMOD{}, fmt.Errorf("FOMOD group %q requires exactly one selected option", group.ID)
			}
		case FOMODSelectAtLeastOne:
			if selectedInGroup < 1 {
				return ResolvedFOMOD{}, fmt.Errorf("FOMOD group %q requires at least one selected option", group.ID)
			}
		}
	}
	if !strictlySortedUnique(groupIDs) {
		return ResolvedFOMOD{}, errors.New("FOMOD groups must be strictly sorted and unique")
	}
	sort.Strings(selected)
	sort.Slice(placements, func(i, j int) bool {
		if placements[i].Target != placements[j].Target {
			return placements[i].Target < placements[j].Target
		}
		return placements[i].SourceRelativePath < placements[j].SourceRelativePath
	})
	if err := rejectTargetAncestorCollisions(placements); err != nil {
		return ResolvedFOMOD{}, err
	}
	return ResolvedFOMOD{
		ModID:                   mod.ID,
		SourceIdentitySHA256:    mod.SourceIdentitySHA256,
		SourceContentSHA256:     mod.ContentSHA256,
		InstallerManifestSHA256: review.InstallerManifestSHA256,
		ReviewSHA256:            review.ReviewSHA256,
		SelectedOptions:         selected,
		Placements:              placements,
		Deterministic:           true,
	}, nil
}

func conditionsSatisfied(conditions []FOMODCondition, facts map[string]Fact) (bool, error) {
	if len(conditions) > 128 {
		return false, errors.New("condition count exceeds limit")
	}
	for _, condition := range conditions {
		if len(condition.Value) > 1024 {
			return false, errors.New("condition value exceeds limit")
		}
		if err := validateCapability("condition fact key", condition.FactKey); err != nil {
			return false, err
		}
		fact, present := facts[condition.FactKey]
		switch condition.Operator {
		case ConditionPresent:
			if condition.Value != "" {
				return false, errors.New("present condition must not carry value")
			}
			if !present {
				return false, nil
			}
		case ConditionAbsent:
			if condition.Value != "" {
				return false, errors.New("absent condition must not carry value")
			}
			if present {
				return false, nil
			}
		case ConditionEquals:
			if !present || fact.Value != condition.Value {
				return false, nil
			}
		case ConditionNotEquals:
			if present && fact.Value == condition.Value {
				return false, nil
			}
		default:
			return false, fmt.Errorf("unsupported condition operator %q", condition.Operator)
		}
	}
	return true, nil
}

func rejectTargetAncestorCollisions(placements []ContractPlacement) error {
	keys := make([]string, 0, len(placements))
	original := map[string]string{}
	for _, placement := range placements {
		key, err := windowsRelativePathKey(placement.Target)
		if err != nil {
			return err
		}
		keys = append(keys, key)
		original[key] = placement.Target
	}
	sort.Strings(keys)
	for i := 0; i+1 < len(keys); i++ {
		if strings.HasPrefix(keys[i+1], keys[i]+"/") {
			return fmt.Errorf("FOMOD file target %q is an ancestor of %q", original[keys[i]], original[keys[i+1]])
		}
	}
	return nil
}
