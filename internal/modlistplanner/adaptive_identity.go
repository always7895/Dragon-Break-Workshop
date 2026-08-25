package modlistplanner

import (
	"crypto/sha256"
	"encoding/hex"
	"sort"
	"strconv"
	"strings"

	"skyrimmodops/supervisor/internal/hardwareprofile"
)

func adaptiveSemanticInputIdentity(envelope hardwareprofile.PerformanceEnvelope, candidates map[string]Candidate, request AdaptiveRequest, evidence map[string]AdaptiveEvidence) string {
	parts := []string{
		AdaptiveRequestSchemaVersion,
		AdaptiveSelectionAlgorithm,
		AdaptiveAdmissibleSelectionAlgorithm,
		AdaptiveRecommendationSelectionAlgorithm,
		strconv.Itoa(ValidatedSinglePlanEnvelope),
		strconv.Itoa(maxAdaptiveRecommendationEvaluations),
		strconv.Itoa(maxAdaptiveRecommendationAttempts),
		strconv.Itoa(maxAdaptiveRecommendationExclusionReferences),
		strconv.Itoa(maxAdaptiveRecommendationExclusionBytes),
		request.SchemaVersion,
		request.PlanMode,
		strconv.Itoa(request.RequestedCeiling),
		strconv.Itoa(request.MinimumEnabledMods),
		strconv.Itoa(request.FullPluginBudget),
		strconv.Itoa(request.LightPluginBudget),
		strconv.Itoa(request.CompositionRiskBudget),
		strconv.FormatBool(request.PreferSmallestCoherentSet),
		request.FeatureProfileSHA256,
		request.BaselinePlanSHA256,
		request.BaselineFeatureProfileSHA256,
		strconv.Itoa(request.ExpansionGeneration),
		"primary_gpu_name",
		envelope.PrimaryGPUName,
		"primary_gpu_vram_bytes",
		strconv.FormatUint(envelope.PrimaryGPUVRAMBytes, 10),
		"vram_budget_bytes",
		strconv.FormatUint(envelope.VRAMBudgetBytes, 10),
		"vram_confidence",
		envelope.VRAMConfidence,
		"ram_working_set_bytes",
		strconv.FormatUint(envelope.RAMWorkingSetBytes, 10),
		"storage_staging_bytes",
		strconv.FormatUint(envelope.StorageStagingBytes, 10),
		"largest_free_volume",
		envelope.LargestFreeVolume,
		"cpu_worker_budget",
		strconv.Itoa(envelope.CPUWorkerBudget),
		"display_pixel_count",
		strconv.FormatUint(envelope.DisplayPixelCount, 10),
		"planning_mode",
		envelope.PlanningMode,
		"max_performance_plan_safe",
		strconv.FormatBool(envelope.MaxPerformancePlanSafe),
	}
	parts = appendAdaptiveList(parts, "required_features", request.RequiredFeatureKeys)
	parts = appendAdaptiveList(parts, "required_domains", request.RequiredDomainKeys)

	ids := make([]string, 0, len(candidates))
	for id := range candidates {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	parts = append(parts, "candidate_count", strconv.Itoa(len(ids)))
	for _, id := range ids {
		candidate := candidates[id]
		item := evidence[id]
		parts = append(parts,
			candidate.ID,
			candidate.Name,
			candidate.Category,
			strconv.Itoa(candidate.QualityScore),
			strconv.FormatUint(candidate.VRAMBytes, 10),
			strconv.FormatUint(candidate.RAMBytes, 10),
			strconv.FormatUint(candidate.InstallBytes, 10),
			strconv.Itoa(candidate.CPULoadWeight),
			candidate.PluginClass,
			strconv.FormatBool(candidate.PlayerVisibleText),
			strconv.FormatBool(candidate.ZHTWReady),
		)
		parts = appendAdaptiveList(parts, "dependencies", candidate.Dependencies)
		parts = appendAdaptiveList(parts, "conflicts", candidate.Conflicts)
		parts = append(parts,
			item.CandidateID,
			strconv.FormatBool(item.RequiredInfrastructure),
			strconv.Itoa(item.PatchDebtWeight),
			strconv.Itoa(item.ConflictRiskWeight),
			strconv.Itoa(item.NativeDLLCount),
			strconv.Itoa(item.ScriptLoadWeight),
			strconv.Itoa(item.GeneratorOutputWeight),
			strconv.Itoa(item.WorldspaceRiskWeight),
			strconv.Itoa(item.MCMRuntimeDebtWeight),
			strconv.Itoa(item.SaveCompatibilityRisk),
			item.MaintenanceState,
			strconv.Itoa(item.MaintenanceScore),
			item.MaintenanceEvidenceSHA256,
			strconv.FormatBool(item.MaintenanceEvidenceCurrent),
			strconv.FormatBool(item.DependencyClosureComplete),
			strconv.FormatBool(item.ConflictClosureComplete),
			strconv.FormatBool(item.PatchClosureComplete),
			strconv.FormatBool(item.ReviewedHandlingComplete),
			strconv.FormatBool(item.RuntimeCompatibilityComplete),
			strconv.FormatBool(item.NativeABICompatibilityComplete),
			strconv.FormatBool(item.GeneratorOutputsComplete),
			strconv.FormatBool(item.MCMSettingsPlanComplete),
			strconv.FormatBool(item.RequiredLocalizationResourcesComplete),
			strconv.FormatBool(item.SaveCompatibilityAdmissible),
		)
		parts = appendAdaptiveList(parts, "features", item.FeatureKeys)
		parts = appendAdaptiveList(parts, "domains", item.DomainKeys)
	}
	return adaptiveHashLengthPrefixed(parts)
}

func adaptiveProposalIdentity(proposal AdaptiveProposal) string {
	parts := []string{
		proposal.SchemaVersion,
		proposal.PlanMode,
		strconv.FormatBool(proposal.PlanModeInferred),
		proposal.SelectionAlgorithm,
		proposal.AdmissibleSelectionAlgorithm,
		proposal.RecommendationSelectionAlgorithm,
		strconv.FormatBool(proposal.GlobalOptimalityClaimed),
		strconv.FormatBool(proposal.RecommendationGlobalMinimumClaimed),
		strconv.Itoa(proposal.RecommendationSearchEvaluationBudget),
		strconv.Itoa(proposal.RecommendationSearchEvaluationsUsed),
		strconv.Itoa(proposal.RecommendationRepairAttemptBudget),
		strconv.Itoa(proposal.RecommendationRepairAttemptsUsed),
		strconv.Itoa(proposal.RecommendationRepairExclusionReferenceBudget),
		strconv.Itoa(proposal.RecommendationRepairExclusionReferencesUsed),
		strconv.Itoa(proposal.RecommendationRepairExclusionByteBudget),
		strconv.Itoa(proposal.RecommendationRepairExclusionBytesUsed),
		strconv.FormatBool(proposal.RecommendationRepairResourceBudgetReached),
		strconv.FormatBool(proposal.GlobalEnabledModCapClaimed),
		strconv.FormatBool(proposal.RealRuntimeCapacityClaimed),
		strconv.Itoa(proposal.ValidatedSinglePlanEnvelope),
		strconv.Itoa(proposal.ResolvedEvaluationLimit),
		strconv.Itoa(proposal.AdmissibleEnabledModCount),
		strconv.Itoa(proposal.RecommendedEnabledModCount),
		strconv.Itoa(proposal.RequiredFeatureCount),
		strconv.Itoa(proposal.CoveredRequiredFeatureCount),
		strconv.FormatBool(proposal.RequiredFeatureCoverageComplete),
		strconv.Itoa(proposal.RequiredDomainCount),
		strconv.Itoa(proposal.CoveredRequiredDomainCount),
		strconv.FormatBool(proposal.RequiredDomainCoverageComplete),
		proposal.FeatureProfileSHA256,
		strconv.Itoa(proposal.InitialFrameworkTargetMinimum),
		strconv.Itoa(proposal.InitialFrameworkTargetMaximum),
		strconv.FormatBool(proposal.TargetRangeIsCompletionCriterion),
		proposal.InitialFrameworkStatus,
		strconv.FormatBool(proposal.InitialFrameworkComplete),
		strconv.FormatBool(proposal.ExpansionPlanningReady),
		proposal.BaselinePlanSHA256,
		proposal.BaselineFeatureProfileSHA256,
		strconv.Itoa(proposal.ExpansionGeneration),
		strconv.Itoa(proposal.FullPluginCount),
		strconv.Itoa(proposal.LightPluginCount),
		strconv.Itoa(proposal.RecommendedFullPluginCount),
		strconv.Itoa(proposal.RecommendedLightPluginCount),
		strconv.Itoa(proposal.CPUWeightBudget),
		strconv.Itoa(proposal.CompositionRiskBudget),
		strconv.Itoa(proposal.CompositionRiskUsed),
		strconv.Itoa(proposal.RecommendedCompositionRiskUsed),
		strconv.FormatUint(proposal.Totals.VRAMBytes, 10),
		strconv.FormatUint(proposal.Totals.RAMBytes, 10),
		strconv.FormatUint(proposal.Totals.InstallBytes, 10),
		strconv.Itoa(proposal.Totals.CPULoadWeight),
		strconv.FormatUint(proposal.RecommendedTotals.VRAMBytes, 10),
		strconv.FormatUint(proposal.RecommendedTotals.RAMBytes, 10),
		strconv.FormatUint(proposal.RecommendedTotals.InstallBytes, 10),
		strconv.Itoa(proposal.RecommendedTotals.CPULoadWeight),
		proposal.SemanticInputSHA256,
		strconv.FormatBool(proposal.RawInputBytesBound),
		strconv.FormatBool(proposal.ProposalOnly),
		strconv.FormatBool(proposal.FormalProfileWrite),
		strconv.FormatBool(proposal.ModActivation),
		strconv.FormatBool(proposal.LOOTApply),
		strconv.FormatBool(proposal.LoadOrderApply),
		strconv.FormatBool(proposal.CloudAutoInvocation),
	}
	parts = appendAdaptiveSelected(parts, "selected", proposal.Selected)
	parts = appendAdaptiveSelected(parts, "recommended", proposal.Recommended)
	parts = append(parts, "blocked", strconv.Itoa(len(proposal.Blocked)))
	for _, item := range proposal.Blocked {
		parts = append(parts, item.ID, item.Reason)
	}
	parts = append(parts, "suppressed", strconv.Itoa(len(proposal.Suppressed)))
	for _, item := range proposal.Suppressed {
		parts = append(parts, item.ID, item.Reason)
	}
	return adaptiveHashLengthPrefixed(parts)
}

func appendAdaptiveSelected(parts []string, label string, values []SelectedMod) []string {
	parts = append(parts, label, strconv.Itoa(len(values)))
	for _, item := range values {
		parts = append(parts, item.ID, item.Name, item.PluginClass)
	}
	return parts
}

func appendAdaptiveList(parts []string, label string, values []string) []string {
	parts = append(parts, label, strconv.Itoa(len(values)))
	return append(parts, values...)
}

func adaptiveHashLengthPrefixed(parts []string) string {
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

// hashLengthPrefixedStrings is retained as a source-compatibility wrapper for
// the short-lived repair-accounting implementation. Canonical identities use
// the historical Event141 length-prefixed UTF-8 encoding above.
func hashLengthPrefixedStrings(values ...string) string {
	return adaptiveHashLengthPrefixed(values)
}
