package modlistplanner

const (
	AdaptiveRequestSchemaVersion  = "modops.adaptive-modlist-request.v1"
	AdaptiveProposalSchemaVersion = "modops.adaptive-modlist-proposal.v1"
	ValidatedCapacityCeiling      = 5000
	AdaptiveSelectionAlgorithm    = "deterministic_bounded_quality_density_greedy_v1"

	maxAdaptiveEvidenceRecords   = 25000
	maxAdaptiveFeatureKeysPerMod = 128
	maxAdaptiveFeatureGoals      = 2048
	maxAdaptiveFeatureKeyLength  = 128
	maxAdaptiveReferencesPerMod  = 4096
	maxAdaptiveCandidateIDLength = 128
	maxAdaptiveCandidateName     = 512
	maxAdaptiveCategoryLength    = 128
	maxAdaptiveRiskComponent     = 1_000_000
	maxAdaptiveNativeDLLCount    = 4096
	maxAdaptiveFullPluginBudget  = 254
	maxAdaptiveLightPluginBudget = 4096
)

type AdaptiveEvidence struct {
	CandidateID                           string   `json:"candidate_id"`
	FeatureKeys                           []string `json:"feature_keys,omitempty"`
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
	SchemaVersion             string   `json:"schema_version"`
	RequestedCeiling          int      `json:"requested_ceiling"`
	MinimumEnabledMods        int      `json:"minimum_enabled_mods,omitempty"`
	FullPluginBudget          int      `json:"full_plugin_budget"`
	LightPluginBudget         int      `json:"light_plugin_budget"`
	CompositionRiskBudget     int      `json:"composition_risk_budget,omitempty"`
	RequiredFeatureKeys       []string `json:"required_feature_keys,omitempty"`
	PreferSmallestCoherentSet bool     `json:"prefer_smallest_coherent_set"`
}

type AdaptiveProposal struct {
	SchemaVersion                   string          `json:"schema_version"`
	SelectionAlgorithm              string          `json:"selection_algorithm"`
	GlobalOptimalityClaimed         bool            `json:"global_optimality_claimed"`
	CapacityCeiling                 int             `json:"capacity_ceiling"`
	RequestedCeiling                int             `json:"requested_ceiling"`
	AdmissibleEnabledModCount       int             `json:"admissible_enabled_mod_count"`
	RecommendedEnabledModCount      int             `json:"recommended_enabled_mod_count"`
	RequiredFeatureCount            int             `json:"required_feature_count"`
	CoveredRequiredFeatureCount     int             `json:"covered_required_feature_count"`
	RequiredFeatureCoverageComplete bool            `json:"required_feature_coverage_complete"`
	FullPluginCount                 int             `json:"full_plugin_count"`
	LightPluginCount                int             `json:"light_plugin_count"`
	CPUWeightBudget                 int             `json:"cpu_load_weight_budget"`
	CompositionRiskBudget           int             `json:"composition_risk_budget"`
	CompositionRiskUsed             int             `json:"composition_risk_used"`
	Selected                        []SelectedMod   `json:"selected"`
	Totals                          ResourceTotals  `json:"resource_totals"`
	Blocked                         []BlockedMod    `json:"blocked,omitempty"`
	Suppressed                      []SuppressedMod `json:"suppressed,omitempty"`
	SemanticInputSHA256             string          `json:"semantic_input_sha256"`
	ProposalSHA256                  string          `json:"proposal_sha256"`
	RawInputBytesBound              bool            `json:"raw_input_bytes_bound"`
	ProposalOnly                    bool            `json:"proposal_only"`
	FormalProfileWrite              bool            `json:"formal_profile_write_authorized"`
	ModActivation                   bool            `json:"mod_activation_authorized"`
	LOOTApply                       bool            `json:"loot_apply_authorized"`
	LoadOrderApply                  bool            `json:"load_order_apply_authorized"`
	CloudAutoInvocation             bool            `json:"cloud_automatic_invocation"`
}

type SuppressedMod struct {
	ID     string `json:"id"`
	Reason string `json:"reason"`
}

type adaptiveState struct {
	plannerState
	compositionRisk int
	features        map[string]bool
}
