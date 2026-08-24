package loadorderplan

const (
	InputSchemaVersion  = "modops.event139-load-order-candidate-patch-plan-input.v1"
	OutputSchemaVersion = "modops.event139-load-order-candidate-patch-plan.v1"
)

const (
	MaxControlDocumentBytes = 64 << 20
	MaxPluginReviews        = 4096
	MaxPluginConstraints    = 32768
	MaxPatchRequirements    = 500000
	MaxAdvisories           = 500000
)

type InputDocument struct {
	SchemaVersion string         `json:"schema_version"`
	PluginReviews []PluginReview `json:"plugin_reviews"`
}

type PluginReview struct {
	ModID               string   `json:"mod_id"`
	PluginTarget        string   `json:"plugin_target"`
	PluginContentSHA256 string   `json:"plugin_content_sha256"`
	ReviewSHA256        string   `json:"review_sha256"`
	ReviewCompleted     bool     `json:"review_completed"`
	InternalMasters     []string `json:"internal_masters"`
	After               []string `json:"after"`
	Before              []string `json:"before"`
}

type OutputDocument struct {
	SchemaVersion                    string             `json:"schema_version"`
	Event                            int                `json:"event"`
	ParentEvent                      int                `json:"parent_event"`
	SourceEvent138DocumentSHA256     string             `json:"source_event138_document_sha256"`
	SourceEvent138ConflictSurfaceSHA string             `json:"source_event138_conflict_surface_sha256"`
	SourceEvent138InputSHA256        string             `json:"source_event138_input_sha256"`
	InputDocumentSHA256              string             `json:"input_document_sha256"`
	CandidateOrder                   []PluginOrderItem  `json:"candidate_order"`
	PatchRequirements                []PatchRequirement `json:"patch_requirements"`
	Advisories                       []Advisory         `json:"advisories"`
	BlockedMods                      []BlockedMod       `json:"blocked_mods"`
	GlobalBlockers                   []string           `json:"global_blockers"`
	Counts                           Counts             `json:"counts"`
	CandidateOrderComplete           bool               `json:"candidate_order_complete"`
	LoadOrderPlanAdmissible          bool               `json:"load_order_plan_admissible"`
	Safety                           SafetyBoundary     `json:"safety"`
	LoadOrderPlanSHA256              string             `json:"load_order_plan_sha256"`
}

type PluginOrderItem struct {
	Position            int      `json:"position"`
	ModID               string   `json:"mod_id"`
	PluginTarget        string   `json:"plugin_target"`
	PluginContentSHA256 string   `json:"plugin_content_sha256"`
	InternalMasters     []string `json:"internal_masters"`
	After               []string `json:"after"`
	Before              []string `json:"before"`
	ReviewSHA256        string   `json:"review_sha256"`
}

type PatchRequirement struct {
	RecordKey            string   `json:"record_key"`
	SourceConflictSHA256 string   `json:"source_conflict_sha256"`
	MemberPlugins        []string `json:"member_plugins"`
	MemberMods           []string `json:"member_mods"`
	RequiredAction       string   `json:"required_action"`
}

type Advisory struct {
	ModID  string `json:"mod_id"`
	Target string `json:"target"`
	Code   string `json:"code"`
}

type BlockedMod struct {
	ModID string   `json:"mod_id"`
	Codes []string `json:"codes"`
}

type Counts struct {
	Plugins           int `json:"plugins"`
	ConstraintEdges   int `json:"constraint_edges"`
	PatchRequirements int `json:"patch_requirements"`
	Advisories        int `json:"advisories"`
	BlockedMods       int `json:"blocked_mods"`
	GlobalBlockers    int `json:"global_blockers"`
}

type SafetyBoundary struct {
	DevelopmentOnly                        bool `json:"development_only"`
	PlanningOnly                           bool `json:"planning_only"`
	ExactEvent138RebuildRequired           bool `json:"exact_event138_rebuild_required"`
	ExactPluginReviewCoverageRequired      bool `json:"exact_plugin_review_coverage_required"`
	DeterministicTopologicalOrderRequired  bool `json:"deterministic_topological_order_required"`
	CompletePatchRequirementSetRequired    bool `json:"complete_patch_requirement_set_required"`
	ConflictWinnerSelectionAuthorized      bool `json:"conflict_winner_selection_authorized"`
	PatchGenerationAuthorized              bool `json:"patch_generation_authorized"`
	GameMO2FilesystemReadAuthorized        bool `json:"game_mo2_filesystem_read_authorized"`
	FilesystemWriteAuthorized              bool `json:"filesystem_write_authorized"`
	ProviderCallsAuthorized                bool `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                 bool `json:"network_calls_authorized"`
	ProcessTerminationAuthorized           bool `json:"process_termination_authorized"`
	InstallationAuthorized                 bool `json:"installation_authorized"`
	FormalProfileWriteAuthorized           bool `json:"formal_profile_write_authorized"`
	MODActivationAuthorized                bool `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                bool `json:"loot_execution_authorized"`
	LoadOrderPlanningAuthorized            bool `json:"load_order_planning_authorized"`
	LoadOrderApplyAuthorized               bool `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation               bool `json:"cloud_automatic_invocation"`
	SourcePromotionToMainAuthorized        bool `json:"source_promotion_to_main_authorized"`
}
