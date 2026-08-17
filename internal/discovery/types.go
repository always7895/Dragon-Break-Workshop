package discovery

import "time"

const (
	InventorySchema = "modops.environment-inventory.v2"
	RoutingSchema   = "modops.routing-recommendation.v2"
)

type Options struct {
	PackageRoot          string
	WorkspaceHints       []string
	ModelRootHints       []string
	ProbeLoopback        bool
	ProbeCLIHelp         bool
	HashModelFiles       bool
	MaxModelFiles        int
	MaxFilesPerModelRoot int
	MaxScanDepth         int
	ProbeTimeoutMillis   int
}

type Inventory struct {
	SchemaVersion      string                `json:"schema_version"`
	Version            string                `json:"version"`
	GeneratedAt        time.Time             `json:"generated_at"`
	Host               HostInfo              `json:"host"`
	Game               GameEnvironment       `json:"game_environment"`
	Providers          []Provider            `json:"providers"`
	Models             []Model               `json:"models"`
	Endpoints          []Endpoint            `json:"local_endpoints"`
	Routing            RoutingRecommendation `json:"routing_recommendation"`
	DeterministicReady bool                  `json:"deterministic_ready"`
	CloudCallsMade     bool                  `json:"cloud_calls_made"`
	Problems           []string              `json:"problems,omitempty"`
}

type HostInfo struct {
	OS           string `json:"os"`
	Architecture string `json:"architecture"`
	Hostname     string `json:"hostname,omitempty"`
	UserHome     string `json:"user_home,omitempty"`
}

type GameEnvironment struct {
	WorkspaceRoot                string            `json:"workspace_root,omitempty"`
	GameRoot                     string            `json:"game_root,omitempty"`
	DataRoot                     string            `json:"data_root,omitempty"`
	MO2Root                      string            `json:"mo2_root,omitempty"`
	SelectedProfileRaw           string            `json:"selected_profile_raw,omitempty"`
	SelectedProfile              string            `json:"selected_profile,omitempty"`
	SelectedProfileNormalization string            `json:"selected_profile_normalization,omitempty"`
	ProfileRoot                  string            `json:"profile_root,omitempty"`
	ProjectRoot                  string            `json:"project_root,omitempty"`
	ModOpsDataRoot               string            `json:"modops_data_root,omitempty"`
	SteamRoots                   []string          `json:"steam_roots,omitempty"`
	Profiles                     []string          `json:"profiles,omitempty"`
	Paths                        map[string]string `json:"paths,omitempty"`
	Tools                        map[string]string `json:"tools,omitempty"`
	Candidates                   []PathCandidate   `json:"candidates,omitempty"`
	IdentityComplete             bool              `json:"identity_complete"`
	Problems                     []string          `json:"problems,omitempty"`
}

type PathCandidate struct {
	Kind      string `json:"kind"`
	Path      string `json:"path"`
	Source    string `json:"source"`
	Score     int    `json:"score"`
	Exists    bool   `json:"exists"`
	Validated bool   `json:"validated"`
	Selected  bool   `json:"selected"`
	Reason    string `json:"reason,omitempty"`
}

type Provider struct {
	ID                     string            `json:"id"`
	Name                   string            `json:"name"`
	Class                  string            `json:"class"`
	Transport              string            `json:"transport"`
	Local                  bool              `json:"local"`
	Cloud                  bool              `json:"cloud"`
	Available              bool              `json:"available"`
	Catalogued             bool              `json:"catalogued"`
	Installed              bool              `json:"installed"`
	Reachable              bool              `json:"reachable"`
	AuthContextPresent     bool              `json:"auth_context_present"`
	AdapterValidated       bool              `json:"adapter_validated"`
	ExplicitlyEnabled      bool              `json:"explicitly_enabled"`
	ReadinessState         string            `json:"readiness_state"`
	Executable             string            `json:"executable,omitempty"`
	ExecutableSHA256       string            `json:"executable_sha256,omitempty"`
	Version                string            `json:"version,omitempty"`
	Endpoint               string            `json:"endpoint,omitempty"`
	DiscoveryURL           string            `json:"discovery_url,omitempty"`
	InferenceBaseURL       string            `json:"inference_base_url,omitempty"`
	ChatCompletionsURL     string            `json:"chat_completions_url,omitempty"`
	ConfigPaths            []string          `json:"config_paths,omitempty"`
	CredentialHints        []string          `json:"credential_hints,omitempty"`
	CredentialMaterialRead bool              `json:"credential_material_read"`
	Capabilities           []string          `json:"capabilities,omitempty"`
	Models                 []string          `json:"models,omitempty"`
	AutomaticInvocation    bool              `json:"automatic_invocation"`
	InvocationTemplate     []string          `json:"invocation_template,omitempty"`
	TemplateValidated      bool              `json:"template_validated"`
	DiscoverySource        string            `json:"discovery_source,omitempty"`
	Problems               []string          `json:"problems,omitempty"`
	Metadata               map[string]string `json:"metadata,omitempty"`
}

type ModelSourceRef struct {
	Source     string `json:"source"`
	ProviderID string `json:"provider_id,omitempty"`
	RouteID    string `json:"route_id,omitempty"`
	Endpoint   string `json:"endpoint,omitempty"`
	Path       string `json:"path,omitempty"`
	ConfigPath string `json:"config_path,omitempty"`
	OriginalID string `json:"original_id,omitempty"`
}

type Model struct {
	ID              string           `json:"id"`
	CanonicalID     string           `json:"canonical_id"`
	DisplayName     string           `json:"display_name"`
	ProviderID      string           `json:"provider_id"`
	ProviderIDs     []string         `json:"provider_ids,omitempty"`
	Local           bool             `json:"local"`
	Path            string           `json:"path,omitempty"`
	Paths           []string         `json:"paths,omitempty"`
	SizeBytes       int64            `json:"size_bytes,omitempty"`
	SHA256          string           `json:"sha256,omitempty"`
	Format          string           `json:"format,omitempty"`
	Endpoint        string           `json:"endpoint,omitempty"`
	Endpoints       []string         `json:"endpoints,omitempty"`
	Roles           []string         `json:"roles,omitempty"`
	ContextHint     int              `json:"context_hint,omitempty"`
	Available       bool             `json:"available"`
	DiscoverySource string           `json:"discovery_source,omitempty"`
	SourceRefs      []ModelSourceRef `json:"source_refs,omitempty"`
}

type Endpoint struct {
	ID                 string   `json:"id"`
	URL                string   `json:"url"`
	DiscoveryURL       string   `json:"discovery_url"`
	InferenceBaseURL   string   `json:"inference_base_url,omitempty"`
	ChatCompletionsURL string   `json:"chat_completions_url,omitempty"`
	NativeURL          string   `json:"native_url,omitempty"`
	Provider           string   `json:"provider"`
	Reachable          bool     `json:"reachable"`
	Loopback           bool     `json:"loopback"`
	Models             []string `json:"models,omitempty"`
	Status             string   `json:"status,omitempty"`
	Problems           []string `json:"problems,omitempty"`
}

type RoutingRecommendation struct {
	SchemaVersion            string           `json:"schema_version"`
	DefaultMode              string           `json:"default_mode"`
	AvailableModes           []string         `json:"available_modes"`
	RoleAssignments          []RoleAssignment `json:"role_assignments"`
	DeterministicFallback    bool             `json:"deterministic_fallback"`
	NoAIIndependent          bool             `json:"no_ai_independent"`
	LocalOnlyIndependent     bool             `json:"local_only_independent"`
	CloudOptional            bool             `json:"cloud_optional"`
	CloudAutomaticInvocation bool             `json:"cloud_automatic_invocation"`
	MaxParallel              int              `json:"max_parallel"`
	UniqueLocalModels        int              `json:"unique_local_models"`
	QuorumPolicy             string           `json:"quorum_policy"`
	MinimumAdvisoryReceipts  int              `json:"minimum_advisory_receipts"`
	MinimumAdvisoryAgreement int              `json:"minimum_advisory_agreement"`
	Reasons                  []string         `json:"reasons,omitempty"`
}

type RoleAssignment struct {
	Role          string `json:"role"`
	ProviderID    string `json:"provider_id"`
	ModelID       string `json:"model_id,omitempty"`
	ModelIdentity string `json:"model_identity,omitempty"`
	Priority      int    `json:"priority"`
	Required      bool   `json:"required"`
	Mode          string `json:"mode"`
	Reason        string `json:"reason,omitempty"`
}
