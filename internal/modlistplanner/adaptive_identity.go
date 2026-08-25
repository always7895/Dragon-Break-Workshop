package modlistplanner

import (
	"crypto/sha256"
	"encoding/binary"
	"encoding/hex"
	"sort"
	"strconv"
	"strings"

	"skyrimmodops/supervisor/internal/hardwareprofile"
)

func adaptiveSemanticInputIdentity(envelope hardwareprofile.Envelope, candidates map[string]Candidate, request AdaptiveRequest, evidence map[string]AdaptiveEvidence) string {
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
		strconv.Itoa(envelope.LogicalCPU),
		strconv.Itoa(envelope.EffectiveCPUCores),
		strconv.FormatInt(envelope.RAMBytes, 10),
		strconv.FormatInt(envelope.VRAMBytes, 10),
		strconv.FormatInt(envelope.DiskFreeBytes, 10),
		strconv.FormatInt(envelope.MaxDiskReadBPS, 10),
		strconv.FormatInt(envelope.MaxDiskWriteBPS, 10),
		strconv.Itoa(envelope.MaxNativeDLLs),
	}
	parts = append(parts, request.RequiredFeatureKeys...)
	parts = append(parts, request.RequiredDomainKeys...)

	ids := make([]string, 0, len(candidates))
	for id := range candidates {
		ids = append(ids, id)
	}
	sort.Strings(ids)
	for _, id := range ids {
		candidate := candidates[id]
		parts = append(parts,
			candidate.ID,
			candidate.Name,
			candidate.Category,
			candidate.PluginClass,
			strconv.Itoa(candidate.QualityScore),
			strconv.FormatBool(candidate.EnabledByDefault),
			strconv.FormatBool(candidate.RequiresPatch),
			strconv.FormatBool(candidate.PatchAvailable),
			strconv.FormatBool(candidate.HasUnresolvedConflict),
			strconv.FormatBool(candidate.RuntimeCompatible),
			strconv.FormatBool(candidate.NeededForCurrentSave),
			strconv.FormatInt(candidate.Resource.VRAMBytes, 10),
			strconv.FormatInt(candidate.Resource.RAMBytes, 10),
			strconv.FormatInt(candidate.Resource.DiskReadBPS, 10),
			strconv.FormatInt(candidate.Resource.DiskWriteBPS, 10),
			strconv.Itoa(candidate.Resource.CPULoadWeight),
		)
		parts = append(parts, candidate.Dependencies...)
		parts = append(parts, candidate.Conflicts...)

		item := evidence[id]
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
		parts = append(parts, item.FeatureKeys...)
		parts = append(parts, item.DomainKeys...)
	}
	return hashLengthPrefixedStrings(parts...)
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
		strconv.FormatInt(proposal.Totals.VRAMBytes, 10),
		strconv.FormatInt(proposal.Totals.RAMBytes, 10),
		strconv.FormatInt(proposal.Totals.DiskReadBPS, 10),
		strconv.FormatInt(proposal.Totals.DiskWriteBPS, 10),
		strconv.Itoa(proposal.Totals.CPULoadWeight),
		strconv.FormatInt(proposal.RecommendedTotals.VRAMBytes, 10),
		strconv.FormatInt(proposal.RecommendedTotals.RAMBytes, 10),
		strconv.FormatInt(proposal.RecommendedTotals.DiskReadBPS, 10),
		strconv.FormatInt(proposal.RecommendedTotals.DiskWriteBPS, 10),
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
	for _, item := range proposal.Selected {
		parts = append(parts, "selected", item.ID, item.Name, item.PluginClass)
	}
	for _, item := range proposal.Recommended {
		parts = append(parts, "recommended", item.ID, item.Name, item.PluginClass)
	}
	for _, item := range proposal.Blocked {
		parts = append(parts, "blocked", item.ID, item.Reason)
	}
	for _, item := range proposal.Suppressed {
		parts = append(parts, "suppressed", item.ID, item.Reason)
	}
	return hashLengthPrefixedStrings(parts...)
}

func hashLengthPrefixedStrings(values ...string) string {
	hash := sha256.New()
	var length [8]byte
	for _, value := range values {
		binary.BigEndian.PutUint64(length[:], uint64(len(value)))
		_, _ = hash.Write(length[:])
		_, _ = hash.Write([]byte(value))
	}
	return strings.ToUpper(hex.EncodeToString(hash.Sum(nil)))
}
