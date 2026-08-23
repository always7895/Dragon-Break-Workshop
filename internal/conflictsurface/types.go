package conflictsurface

const (
	InputSchemaVersion  = "modops.event138-plugin-asset-conflict-input.v1"
	OutputSchemaVersion = "modops.event138-plugin-asset-conflict-surface.v1"
)

const (
	MaxControlDocumentBytes = 64 << 20
	MaxArchiveManifests     = 4096
	MaxArchiveMembers       = 500000
	MaxPluginSurfaces       = 4096
	MaxPluginRecords        = 500000
	MaxPathBytes            = 1024
	MaxRecordKeyBytes       = 160
	MaxFullPlugins          = 254
	MaxLightPlugins         = 4096
	MaxLightPluginRecords   = 4096
)

const (
	SourceLoose   = "loose"
	SourceArchive = "archive"
)

type InputDocument struct {
	SchemaVersion    string            `json:"schema_version"`
	ArchiveManifests []ArchiveManifest `json:"archive_manifests"`
	PluginSurfaces   []PluginSurface   `json:"plugin_surfaces"`
}

type ArchiveManifest struct {
	ModID                string          `json:"mod_id"`
	ArchiveTarget        string          `json:"archive_target"`
	ArchiveContentSHA256 string          `json:"archive_content_sha256"`
	ReviewSHA256         string          `json:"review_sha256"`
	Members              []ArchiveMember `json:"members"`
}

type ArchiveMember struct {
	Path          string `json:"path"`
	ContentSHA256 string `json:"content_sha256"`
}

type PluginSurface struct {
	ModID               string         `json:"mod_id"`
	PluginTarget        string         `json:"plugin_target"`
	PluginContentSHA256 string         `json:"plugin_content_sha256"`
	ReviewSHA256        string         `json:"review_sha256"`
	LightPlugin         bool           `json:"light_plugin"`
	NewRecordCount      int            `json:"new_record_count"`
	ITMCount            int            `json:"itm_count"`
	UDRCount            int            `json:"udr_count"`
	DeletedNavmeshCount int            `json:"deleted_navmesh_count"`
	Records             []PluginRecord `json:"records"`
}

type PluginRecord struct {
	Key          string `json:"key"`
	RecordSHA256 string `json:"record_sha256"`
	Deleted      bool   `json:"deleted"`
	Navmesh      bool   `json:"navmesh"`
}

type OutputDocument struct {
	SchemaVersion                    string           `json:"schema_version"`
	Event                            int              `json:"event"`
	ParentEvent                      int              `json:"parent_event"`
	SourceEvent137DocumentSHA256     string           `json:"source_event137_document_sha256"`
	SourceEvent137ContractSetSHA256  string           `json:"source_event137_contract_set_sha256"`
	InputDocumentSHA256              string           `json:"input_document_sha256"`
	AssetConflicts                   []AssetConflict  `json:"asset_conflicts"`
	PluginRecordConflicts            []PluginConflict `json:"plugin_record_conflicts"`
	Risks                            []Risk            `json:"risks"`
	BlockedMods                      []BlockedMod      `json:"blocked_mods"`
	GlobalBlockers                   []string          `json:"global_blockers"`
	Counts                           Counts            `json:"counts"`
	ConflictSurfaceAdmissible        bool              `json:"conflict_surface_admissible"`
	Safety                           SafetyBoundary    `json:"safety"`
	ConflictSurfaceSHA256            string            `json:"conflict_surface_sha256"`
}

type AssetConflict struct {
	Target    string        `json:"target"`
	Class     string        `json:"class"`
	Identical bool          `json:"identical"`
	Members   []AssetMember `json:"members"`
}

type AssetMember struct {
	ModID         string `json:"mod_id"`
	SourceKind    string `json:"source_kind"`
	Container     string `json:"container,omitempty"`
	ContentSHA256 string `json:"content_sha256"`
}

type PluginConflict struct {
	RecordKey string               `json:"record_key"`
	Identical bool                 `json:"identical"`
	Members   []PluginRecordMember `json:"members"`
}

type PluginRecordMember struct {
	ModID        string `json:"mod_id"`
	PluginTarget string `json:"plugin_target"`
	RecordSHA256 string `json:"record_sha256"`
	Deleted      bool   `json:"deleted"`
	Navmesh      bool   `json:"navmesh"`
}

type Risk struct {
	ModID  string `json:"mod_id"`
	Target string `json:"target"`
	Code   string `json:"code"`
}

type BlockedMod struct {
	ModID string   `json:"mod_id"`
	Codes []string `json:"codes"`
}

type Counts struct {
	LooseAssets              int `json:"loose_assets"`
	ArchiveContainers        int `json:"archive_containers"`
	ArchiveMembers           int `json:"archive_members"`
	PluginFiles              int `json:"plugin_files"`
	PluginRecords            int `json:"plugin_records"`
	AssetConflicts           int `json:"asset_conflicts"`
	DifferingAssetConflicts  int `json:"differing_asset_conflicts"`
	PluginRecordConflicts    int `json:"plugin_record_conflicts"`
	DifferingPluginConflicts int `json:"differing_plugin_conflicts"`
	FullPlugins              int `json:"full_plugins"`
	LightPlugins             int `json:"light_plugins"`
	Risks                    int `json:"risks"`
	BlockedMods              int `json:"blocked_mods"`
}

type SafetyBoundary struct {
	DevelopmentOnly                        bool `json:"development_only"`
	PlanningOnly                           bool `json:"planning_only"`
	ExactEvent137RebuildRequired           bool `json:"exact_event137_rebuild_required"`
	ExactArchiveManifestCoverageRequired   bool `json:"exact_archive_manifest_coverage_required"`
	ExactPluginSurfaceCoverageRequired     bool `json:"exact_plugin_surface_coverage_required"`
	CaseInsensitiveAssetIdentityRequired   bool `json:"case_insensitive_asset_identity_required"`
	PluginRecordConflictInventoryRequired  bool `json:"plugin_record_conflict_inventory_required"`
	PluginBudgetChecksRequired             bool `json:"plugin_budget_checks_required"`
	NativeAndScriptRiskInventoryRequired   bool `json:"native_and_script_risk_inventory_required"`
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
