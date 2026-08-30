package modlifecycle

import (
	"crypto/sha256"
	"encoding/hex"
	"strconv"
	"strings"
)

func inputIdentity(input Input) string {
	parts := []string{
		input.SchemaVersion,
		input.Relationship,
	}
	parts = appendModState(parts, "current", input.Current)
	parts = appendModState(parts, "candidate", input.Candidate)
	migration := input.Migration
	parts = append(parts,
		migration.ReviewSHA256,
		migration.LineageEvidenceSHA256,
		migration.VersionEvidenceSHA256,
		migration.CompatibilityEvidenceSHA256,
		strconv.FormatBool(migration.CandidateVersionVerifiedNewer),
		strconv.FormatBool(migration.MaintenanceEvidenceCurrent),
	)
	parts = appendList(parts, "reviewed_removed_features", migration.ReviewedRemovedFeatures)
	parts = appendList(parts, "companion_ids", migration.CompanionIDs)
	parts = append(parts, "companion_feature_coverage", strconv.Itoa(len(migration.CompanionFeatureCoverage)))
	for _, assignment := range migration.CompanionFeatureCoverage {
		parts = append(parts, assignment.Feature, assignment.CompanionID)
	}
	parts = append(parts,
		strconv.FormatBool(migration.CompanionCoverageComplete),
		strconv.FormatBool(migration.DependencyClosureComplete),
		strconv.FormatBool(migration.PatchCoverageComplete),
		strconv.FormatBool(migration.TranslationCoverageComplete),
		strconv.FormatBool(migration.GeneratedOutputsRegenerated),
		strconv.FormatBool(migration.MCMMigrationComplete),
		strconv.FormatBool(migration.RuntimeCompatibilityComplete),
		strconv.FormatBool(migration.RollbackPlanComplete),
		migration.SaveCompatibility,
		strconv.FormatBool(migration.CanaryQualified),
		migration.CanaryEvidenceSHA256,
		strconv.FormatBool(migration.RollbackQualified),
		migration.RollbackEvidenceSHA256,
		strconv.FormatBool(migration.ModsetFreezeQualified),
		migration.ModsetFreezeEvidenceSHA256,
		strconv.FormatBool(migration.CleanupEvidenceComplete),
		migration.CleanupEvidenceSHA256,
	)
	return hashLengthPrefixed(parts)
}

func appendModState(parts []string, label string, state ModState) []string {
	parts = append(parts,
		label,
		state.ID,
		state.LineageID,
		state.Version,
		state.Provider,
		state.ProviderModID,
		state.ProviderFileID,
		state.ArchiveSHA256,
		state.ContentSHA256,
		state.RuntimeKey,
		state.SKSEKey,
		state.ABIKey,
		state.MaintenanceState,
		state.MaintenanceEvidence,
		state.MaintenanceObservedAtUTC,
	)
	parts = appendList(parts, label+".features", state.Features)
	parts = appendList(parts, label+".dependencies", state.Dependencies)
	parts = appendList(parts, label+".patches", state.Patches)
	parts = appendList(parts, label+".translations", state.Translations)
	parts = appendList(parts, label+".generated_outputs", state.GeneratedOutputs)
	parts = appendList(parts, label+".mcm_keys", state.MCMKeys)
	parts = appendList(parts, label+".save_data_kinds", state.SaveDataKinds)
	return parts
}

func appendList(parts []string, label string, values []string) []string {
	parts = append(parts, label, strconv.Itoa(len(values)))
	return append(parts, values...)
}

func hashLengthPrefixed(parts []string) string {
	var builder strings.Builder
	for _, part := range parts {
		builder.WriteString(strconv.Itoa(len(part)))
		builder.WriteByte(':')
		builder.WriteString(part)
		builder.WriteByte('\n')
	}
	sum := sha256.Sum256([]byte(builder.String()))
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func decisionIdentity(decision Decision) string {
	parts := []string{
		decision.SchemaVersion,
		decision.State,
		decision.Relationship,
		decision.InputSHA256,
		decision.CurrentContentSHA256,
		decision.CandidateContentSHA256,
	}
	parts = appendList(parts, "missing_features", decision.MissingFeatures)
	parts = appendList(parts, "reviewed_removed_features", decision.ReviewedRemovedFeatures)
	parts = appendList(parts, "companion_ids", decision.CompanionIDs)
	parts = append(parts,
		"execution="+strconv.FormatBool(decision.ExecutionAuthorized),
		"deletion="+strconv.FormatBool(decision.DeletionAuthorized),
		"activation="+strconv.FormatBool(decision.ModActivationAuthorized),
		"load_order_apply="+strconv.FormatBool(decision.LoadOrderApplyAuthorized),
		"formal_profile_write="+strconv.FormatBool(decision.FormalProfileWriteAllowed),
	)
	return hashLengthPrefixed(parts)
}
