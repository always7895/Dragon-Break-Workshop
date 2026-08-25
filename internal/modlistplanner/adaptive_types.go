package modlistplanner

const (
	AdaptiveRequestSchemaVersion  = "modops.adaptive-modlist-request.v1"
	AdaptiveProposalSchemaVersion = "modops.adaptive-modlist-proposal.v1"

	// ValidatedSinglePlanEnvelope is the largest enabled-MOD frontier that this
	// implementation has been deliberately exercised against in one planning
	// call. It is not a product-wide or lifetime MOD-count limit.
	ValidatedSinglePlanEnvelope = 5000
	// ValidatedCapacityCeiling is retained as a source-compatibility alias for
	// earlier Event141 callers. New code must use ValidatedSinglePlanEnvelope.
	ValidatedCapacityCeiling = ValidatedSinglePlanEnvelope

	AdaptiveSelectionAlgorithm               = "deterministic_bounded_admissible_quality_density_plus_goal_set_cover_v4"
	AdaptiveAdmissibleSelectionAlgorithm     = "deterministic_bounded_quality_density_greedy_v2"
	AdaptiveRecommendationSelectionAlgorithm = "deterministic_bounded_goal_focused_set_cover_v1"

	AdaptivePlanModeCapacityProbe    = "CAPACITY_PROBE"
	AdaptivePlanModeInitialFramework = "INITIAL_FRAMEWORK"
	AdaptivePlanModeExpansionDelta   = "EXPANSION_DELTA"

	InitialFrameworkTargetMinimum = 850
	InitialFrameworkTargetMaximum = 1000

	FrameworkStatusNotApplicable                = "NOT_APPLICABLE"
	FrameworkStatusCompleteBelowTargetNoPadding = "COMPLETE_BELOW_TARGET_NO_PADDING"
	FrameworkStatusCompleteInTarget             = "COMPLETE_IN_TARGET"
	FrameworkStatusAboveTargetReviewRequired    = "ABOVE_TARGET_REVIEW_REQUIRED"

	maxAdaptiveCatalogCandidates         = 25000
	maxAdaptiveEvidenceRecords           = 25000
	maxAdaptiveFeatureKeysPerMod         = 128
	maxAdaptiveDomainKeysPerMod          = 32
	maxAdaptiveFeatureGoals              = 2048
	maxAdaptiveDomainGoals               = 64
	maxAdaptiveFeatureKeyLength          = 128
	maxAdaptiveReferencesPerMod          = 4096
	maxAdaptiveCandidateIDLength         = 128
	maxAdaptiveCandidateName             = 512
	maxAdaptiveCategoryLength            = 128
	maxAdaptiveRiskComponent             = 1_000_000
	maxAdaptiveNativeDLLCount            = 4096
	maxAdaptiveFullPluginBudget          = 254
	maxAdaptiveLightPluginBudget         = 4096
	maxAdaptiveRecommendationEvaluations = 60_000_000
)

type AdaptiveEvidence struct {
	CandidateID                           string   `json:"candidate_id"`
	FeatureKeys                           []string `json:"feature_keys,omitempty"`
	DomainKeys                            []string `json:"domain_keys,omitempty"`
	RequiredInfrastructure                bool     `json:"required_infrastructure"`
	PatchDebtWeight                       int      `json:"patch_debt_weight"`
	ConflictRiskWeight                    int      `json:"conflict_risk_weight"`
	NativeDLLCount                        int      `json:"native_dll_count"`
	ScriptLoadWeight                      int      `json:"script_load_weight"`
	GeneratorOutputWeight                 int      `json:"generator_output_weight"`
	WorldspaceRiskWeight                  int      `json:"worldspace_risk_weight"`
	MCMRuntimeDebtWeight                  int      `json:"mcm_runtime_debt_weight"`
	SaveCompatibilityRisk                 int      `json:"save_compatibility_risk_weight"`
	MaintenanceState                      string   `json:"maintenance_state"`
	MaintenanceScore                      int      `json:"maintenance_score"`
	MaintenanceEvidenceSHA256             string   `json:"maintenance_evidence_sha256"`
	MaintenanceEvidenceCurrent            bool     `json:"maintenance_evidence_current"`
	DependencyClosureComplete             bool     `json:"dependency_closure_complete"`
	ConflictClosureComplete               bool     `json:"conflict_closure_complete"`
	PatchClosureComplete                  bool     `json:"patch_closure_complete"`
	ReviewedHandlingComplete              bool     `json:"reviewed_handling_complete"`
	RuntimeCompatibilityComplete          bool     `json:"runtime_compatibility_complete"`
	NativeABICompatibilityComplete        bool     `json:"native_abi_compatibility_complete"`
	GeneratorOutputsComplete              bool     `json:"generator_outputs_complete"`
	MCMSettingsPlanComplete               bool     `json:"mcm_settings_plan_complete"`
	RequiredLocalizationResourcesComplete bool     `json:"required_localization_resources_complete"`
	SaveCompatibilityAdmissible           bool     `json:"save_compatibility_admissible"`
}

type AdaptiveRequest struct {
	SchemaVersion                string   `json:"schema_version"`
	PlanMode                     string   `json:"plan_mode,omitempty"`
	RequestedCeiling             int      `json:"requested_ceiling,omitempty"`
	MinimumEnabledMods           int      `json:"minimum_enabled_mods,omitempty"`
	FullPluginBudget             int      `json:"full_plugin_budget"`
	LightPluginBudget            int      `json:"light_plugin_budget"`
	CompositionRiskBudget        int      `json:"composition_risk_budget,omitempty"`
	RequiredFeatureKeys          []string `json:"required_feature_keys,omitempty"`
	RequiredDomainKeys           []string `json:"required_domain_keys,omitempty"`
	PreferSmallestCoherentSet    bool     `json:"prefer_smallest_coherent_set"`
	FeatureProfileSHA256         string   `json:"feature_profile_sha256,omitempty"`
	BaselinePlanSHA256           string   `json:"baseline_plan_sha256,omitempty"`
	BaselineFeatureProfileSHA256 string   `json:"baseline_feature_profile_sha256,omitempty"`
	ExpansionGeneration          int      `json:"expansion_generation,omitempty"`
}

type AdaptiveProposal struct {
	SchemaVersion                                string          `json:"schema_version"`
	PlanMode                                     string          `json:"plan_mode"`
	PlanModeInferred                             bool            `json:"plan_mode_inferred"`
	SelectionAlgorithm                           string          `json:"selection_algorithm"`
	AdmissibleSelectionAlgorithm                 string          `json:"admissible_selection_algorithm"`
	RecommendationSelectionAlgorithm             string          `json:"recommendation_selection_algorithm"`
	GlobalOptimalityClaimed                      bool            `json:"global_optimality_claimed"`
	RecommendationGlobalMinimumClaimed           bool            `json:"recommendation_global_minimum_claimed"`
	RecommendationSearchEvaluationBudget         int             `json:"recommendation_search_evaluation_budget"`
	RecommendationSearchEvaluationsUsed          int             `json:"recommendation_search_evaluations_used"`
	RecommendationRepairAttemptBudget            int             `json:"recommendation_repair_attempt_budget"`
	RecommendationRepairAttemptsUsed             int             `json:"recommendation_repair_attempts_used"`
	RecommendationRepairExclusionReferenceBudget int             `json:"recommendation_repair_exclusion_reference_budget"`
	RecommendationRepairExclusionReferencesUsed  int             `json:"recommendation_repair_exclusion_references_used"`
	RecommendationRepairExclusionByteBudget      int             `json:"recommendation_repair_exclusion_byte_budget"`
	RecommendationRepairExclusionBytesUsed       int             `json:"recommendation_repair_exclusion_bytes_used"`
	RecommendationRepairResourceBudgetReached    bool            `json:"recommendation_repair_resource_budget_reached"`
	GlobalEnabledModCapClaimed                   bool            `json:"global_enabled_mod_cap_claimed"`
	RealRuntimeCapacityClaimed                   bool            `json:"real_runtime_capacity_claimed"`
	ValidatedSinglePlanEnvelope                  int             `json:"validated_single_plan_envelope"`
	ResolvedEvaluationLimit                      int             `json:"resolved_evaluation_limit"`
	AdmissibleEnabledModCount                    int             `json:"admissible_enabled_mod_count"`
	RecommendedEnabledModCount                   int             `json:"recommended_enabled_mod_count"`
	RequiredFeatureCount                         int             `json:"required_feature_count"`
	CoveredRequiredFeatureCount                  int             `json:"covered_required_feature_count"`
	RequiredFeatureCoverageComplete              bool            `json:"required_feature_coverage_complete"`
	RequiredDomainCount                          int             `json:"required_domain_count"`
	CoveredRequiredDomainCount                   int             `json:"covered_required_domain_count"`
	RequiredDomainCoverageComplete               bool            `json:"required_domain_coverage_complete"`
	FeatureProfileSHA256                         string          `json:"feature_profile_sha256,omitempty"`
	InitialFrameworkTargetMinimum                int             `json:"initial_framework_target_minimum"`
	InitialFrameworkTargetMaximum                int             `json:"initial_framework_target_maximum"`
	TargetRangeIsCompletionCriterion             bool            `json:"target_range_is_completion_criterion"`
	InitialFrameworkStatus                       string          `json:"initial_framework_status"`
	InitialFrameworkComplete                     bool            `json:"initial_framework_complete"`
	ExpansionPlanningReady                       bool            `json:"expansion_planning_ready"`
	BaselinePlanSHA256                           string          `json:"baseline_plan_sha256,omitempty"`
	BaselineFeatureProfileSHA256                 string          `json:"baseline_feature_profile_sha256,omitempty"`
	ExpansionGeneration                          int             `json:"expansion_generation,omitempty"`
	FullPluginCount                              int             `json:"full_plugin_count"`
	LightPluginCount                             int             `json:"light_plugin_count"`
	RecommendedFullPluginCount                   int             `json:"recommended_full_plugin_count"`
	RecommendedLightPluginCount                  int             `json:"recommended_light_plugin_count"`
	CPUWeightBudget                              int             `json:"cpu_load_weight_budget"`
	CompositionRiskBudget                        int             `json:"composition_risk_budget"`
	CompositionRiskUsed                          int             `json:"composition_risk_used"`
	RecommendedCompositionRiskUsed               int             `json:"recommended_composition_risk_used"`
	Selected                                     []SelectedMod   `json:"selected"`
	Recommended                                  []SelectedMod   `json:"recommended,omitempty"`
	Totals                                       ResourceTotals  `json:"resource_totals"`
	RecommendedTotals                            ResourceTotals  `json:"recommended_resource_totals"`
	Blocked                                      []BlockedMod    `json:"blocked,omitempty"`
	Suppressed                                   []SuppressedMod `json:"suppressed,omitempty"`
	SemanticInputSHA256                          string          `json:"semantic_input_sha256"`
	ProposalSHA256                               string          `json:"proposal_sha256"`
	RawInputBytesBound                           bool            `json:"raw_input_bytes_bound"`
	ProposalOnly                                 bool            `json:"proposal_only"`
	FormalProfileWrite                           bool            `json:"formal_profile_write_authorized"`
	ModActivation                                bool            `json:"mod_activation_authorized"`
	LOOTApply                                    bool            `json:"loot_apply_authorized"`
	LoadOrderApply                               bool            `json:"load_order_apply_authorized"`
	CloudAutoInvocation                          bool            `json:"cloud_automatic_invocation"`
}

type SuppressedMod struct {
	ID     string `json:"id"`
	Reason string `json:"reason"`
}

type adaptiveState struct {
	plannerState
	compositionRisk int
	features        map[string]bool
	domains         map[string]bool
}

type adaptiveRecommendation struct {
	selected                    map[string]bool
	totals                      ResourceTotals
	full                        int
	light                       int
	compositionRisk             int
	evaluations                 int
	repairAttempts              int
	repairExclusionReferences   int
	repairExclusionBytes        int
	repairResourceBudgetReached bool
}
