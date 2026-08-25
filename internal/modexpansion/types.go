package modexpansion

import "errors"

const (
	BaselineSetGraphSchemaVersion = "modops.event142-baseline-set-graph.v2"
	ReplacementGraphSchemaVersion = "modops.event142-replacement-set-graph.v1"
	ExpansionRequestSchemaVersion = "modops.event142-expansion-delta-request.v2"
	ExpansionPlanSchemaVersion    = "modops.event142-expansion-delta-plan.v2"

	ValidatedSinglePlanEnvelope = 5000

	maxCatalogCandidates          = 25000
	maxEvidenceRecords            = 25000
	maxReplacementEdges           = 25000
	maxReferencesPerCandidate     = 4096
	maxFeatureKeysPerCandidate    = 128
	maxDomainKeysPerCandidate     = 32
	maxRequiredFeatureGoals       = 2048
	maxRequiredDomainGoals        = 64
	maxCandidateIDLength          = 128
	maxFeatureKeyLength           = 128
	maxFullPluginBudget           = 254
	maxLightPluginBudget          = 4096
	maxProviderEvidenceTTLSeconds = 31536000
)

var ErrExpansionInfeasible = errors.New("event142 expansion delta is infeasible")

type BaselineSetGraph struct {
	SchemaVersion                string         `json:"schema_version"`
	BaselinePlanSHA256           string         `json:"baseline_plan_sha256"`
	BaselineFeatureProfileSHA256 string         `json:"baseline_feature_profile_sha256"`
	FeatureOntologySHA256        string         `json:"feature_ontology_sha256"`
	FoundationReferenceSHA256    string         `json:"foundation_reference_sha256"`
	Generation                   int            `json:"generation"`
	RequiredFeatureKeys          []string       `json:"required_feature_keys"`
	RequiredDomainKeys           []string       `json:"required_domain_keys"`
	Nodes                        []BaselineNode `json:"nodes"`
	FullPluginCount              int            `json:"full_plugin_count"`
	LightPluginCount             int            `json:"light_plugin_count"`
	SceneResidencyBytes          uint64         `json:"scene_residency_bytes"`
	ShaderCacheBytes             uint64         `json:"shader_cache_bytes"`
	VisualProfileVRAMBytes       uint64         `json:"visual_profile_vram_bytes"`
	GraphSHA256                  string         `json:"graph_sha256"`
	ProposalOnly                 bool           `json:"proposal_only"`
	FormalProfileWriteAuthorized bool           `json:"formal_profile_write_authorized"`
	ModActivationAuthorized      bool           `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized      bool           `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized     bool           `json:"load_order_apply_authorized"`
	FilesystemWriteAuthorized    bool           `json:"filesystem_write_authorized"`
	NetworkCallsAuthorized       bool           `json:"network_calls_authorized"`
}

type BaselineNode struct {
	CandidateID             string   `json:"candidate_id"`
	CandidateIdentitySHA256 string   `json:"candidate_identity_sha256"`
	Dependencies            []string `json:"dependencies,omitempty"`
	FeatureKeys             []string `json:"feature_keys,omitempty"`
	DomainKeys              []string `json:"domain_keys,omitempty"`
	PluginClass             string   `json:"plugin_class"`
	SceneResidencyBytes     uint64   `json:"scene_residency_bytes"`
	ShaderCacheBytes        uint64   `json:"shader_cache_bytes"`
	VisualProfileVRAMBytes  uint64   `json:"visual_profile_vram_bytes"`
}

type ResourceEvidence struct {
	CandidateID            string `json:"candidate_id"`
	SceneResidencyBytes    uint64 `json:"scene_residency_bytes"`
	ShaderCacheBytes       uint64 `json:"shader_cache_bytes"`
	VisualProfileVRAMBytes uint64 `json:"visual_profile_vram_bytes"`
	ProviderTrustState     string `json:"provider_trust_state"`
	ObservedUnix           int64  `json:"observed_unix"`
	TTLSeconds             int64  `json:"ttl_seconds"`
	EvidenceSHA256         string `json:"evidence_sha256"`
	Reviewed               bool   `json:"reviewed"`
}

type ReplacementSetGraph struct {
	SchemaVersion                  string            `json:"schema_version"`
	BaselineSetGraphSHA256         string            `json:"baseline_set_graph_sha256"`
	Edges                          []ReplacementEdge `json:"edges"`
	GraphSHA256                    string            `json:"graph_sha256"`
	ProposalOnly                   bool              `json:"proposal_only"`
	AutomaticReplacementAuthorized bool              `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized    bool              `json:"automatic_deletion_authorized"`
	FormalProfileWriteAuthorized   bool              `json:"formal_profile_write_authorized"`
	ModActivationAuthorized        bool              `json:"mod_activation_authorized"`
	FilesystemWriteAuthorized      bool              `json:"filesystem_write_authorized"`
	RuntimeSupervisorIntegration   bool              `json:"runtime_supervisor_integration_authorized"`
}

type ReplacementEdge struct {
	CurrentCandidateID                  string `json:"current_candidate_id"`
	ReplacementCandidateID              string `json:"replacement_candidate_id"`
	Relationship                        string `json:"relationship"`
	MigrationQualified                  bool   `json:"migration_qualified"`
	SaveCompatibilityAdmissible         bool   `json:"save_compatibility_admissible"`
	MCMOrGeneratedOutputMigrationNeeded bool   `json:"mcm_or_generated_output_migration_needed"`
	MCMOrGeneratedOutputMigrationDone   bool   `json:"mcm_or_generated_output_migration_done"`
	ProviderTrustState                  string `json:"provider_trust_state"`
	ObservedUnix                        int64  `json:"observed_unix"`
	TTLSeconds                          int64  `json:"ttl_seconds"`
	EvidenceSHA256                      string `json:"evidence_sha256"`
}

type ExpansionRequest struct {
	SchemaVersion                string   `json:"schema_version"`
	FeatureOntologySHA256        string   `json:"feature_ontology_sha256"`
	FoundationReferenceSHA256    string   `json:"foundation_reference_sha256"`
	BaselineSetGraphSHA256       string   `json:"baseline_set_graph_sha256"`
	ReplacementSetGraphSHA256    string   `json:"replacement_set_graph_sha256"`
	ExpansionGeneration          int      `json:"expansion_generation"`
	RequestedEnabledModCeiling   int      `json:"requested_enabled_mod_ceiling"`
	FullPluginBudget             int      `json:"full_plugin_budget"`
	LightPluginBudget            int      `json:"light_plugin_budget"`
	SceneResidencyBudgetBytes    uint64   `json:"scene_residency_budget_bytes"`
	ShaderCacheBudgetBytes       uint64   `json:"shader_cache_budget_bytes"`
	VisualProfileVRAMBudgetBytes uint64   `json:"visual_profile_vram_budget_bytes"`
	RequiredFeatureKeys          []string `json:"required_feature_keys"`
	RequiredDomainKeys           []string `json:"required_domain_keys"`
	EvaluationUnix               int64    `json:"evaluation_unix"`
}

type ExpansionPlan struct {
	SchemaVersion                   string                   `json:"schema_version"`
	FeatureOntologySHA256           string                   `json:"feature_ontology_sha256"`
	FoundationReferenceSHA256       string                   `json:"foundation_reference_sha256"`
	BaselineSetGraphSHA256          string                   `json:"baseline_set_graph_sha256"`
	ReplacementSetGraphSHA256       string                   `json:"replacement_set_graph_sha256"`
	ExpansionGeneration             int                      `json:"expansion_generation"`
	RetainedBaselineCandidateIDs    []string                 `json:"retained_baseline_candidate_ids"`
	Added                           []ExpansionAdd           `json:"added,omitempty"`
	Blocked                         []BlockedCandidate       `json:"blocked,omitempty"`
	Suppressed                      []BlockedCandidate       `json:"suppressed,omitempty"`
	EnabledModCount                 int                      `json:"enabled_mod_count"`
	FullPluginCount                 int                      `json:"full_plugin_count"`
	LightPluginCount                int                      `json:"light_plugin_count"`
	SceneResidencyBytes             uint64                   `json:"scene_residency_bytes"`
	ShaderCacheBytes                uint64                   `json:"shader_cache_bytes"`
	VisualProfileVRAMBytes          uint64                   `json:"visual_profile_vram_bytes"`
	RequiredFeatureCoverageComplete bool                     `json:"required_feature_coverage_complete"`
	RequiredDomainCoverageComplete  bool                     `json:"required_domain_coverage_complete"`
	BaselineRetainedExactly         bool                     `json:"baseline_retained_exactly"`
	CompleteCandidateAccounting     bool                     `json:"complete_candidate_accounting"`
	Solver                          *ExpansionSolverEvidence `json:"solver,omitempty"`
	SemanticInputSHA256             string                   `json:"semantic_input_sha256"`
	PlanSHA256                      string                   `json:"plan_sha256"`
	ProposalOnly                    bool                     `json:"proposal_only"`
	AutomaticReplacementAuthorized  bool                     `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized     bool                     `json:"automatic_deletion_authorized"`
	FormalProfileWriteAuthorized    bool                     `json:"formal_profile_write_authorized"`
	ModActivationAuthorized         bool                     `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized         bool                     `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized        bool                     `json:"load_order_apply_authorized"`
	FilesystemWriteAuthorized       bool                     `json:"filesystem_write_authorized"`
	NetworkCallsAuthorized          bool                     `json:"network_calls_authorized"`
	RuntimeSupervisorIntegration    bool                     `json:"runtime_supervisor_integration_authorized"`
}

type ExpansionSolverEvidence struct {
	SchemaVersion                         string `json:"schema_version"`
	Algorithm                             string `json:"algorithm"`
	EvaluationBudget                      int    `json:"evaluation_budget"`
	EvaluationsUsed                       int    `json:"evaluations_used"`
	RepairAttemptBudget                   int    `json:"repair_attempt_budget"`
	RepairAttemptsUsed                    int    `json:"repair_attempts_used"`
	ExclusionReferenceBudget              int    `json:"exclusion_reference_budget"`
	ExclusionReferencesUsed               int    `json:"exclusion_references_used"`
	ExclusionByteBudget                   int    `json:"exclusion_byte_budget"`
	ExclusionBytesUsed                    int    `json:"exclusion_bytes_used"`
	BudgetExhausted                       bool   `json:"budget_exhausted"`
	SearchCompleted                       bool   `json:"search_completed"`
	FeasibleSolutionFound                 bool   `json:"feasible_solution_found"`
	CompleteCandidateAccounting           bool   `json:"complete_candidate_accounting"`
	GlobalOptimalityProven                bool   `json:"global_optimality_proven"`
	GlobalOptimalityClaimed               bool   `json:"global_optimality_claimed"`
	RealRuntimeQualificationClaimed       bool   `json:"real_runtime_qualification_claimed"`
	SyntheticCapacityQualificationClaimed bool   `json:"synthetic_capacity_qualification_claimed"`
}

type ExpansionAdd struct {
	CandidateID             string `json:"candidate_id"`
	CandidateIdentitySHA256 string `json:"candidate_identity_sha256"`
	PluginClass             string `json:"plugin_class"`
}

type BlockedCandidate struct {
	CandidateID string `json:"candidate_id"`
	Reason      string `json:"reason"`
}

type resourceTotals struct {
	SceneResidencyBytes    uint64
	ShaderCacheBytes       uint64
	VisualProfileVRAMBytes uint64
}
