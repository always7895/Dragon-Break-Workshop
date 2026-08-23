package batchinstallplanner

const (
	InputSchemaVersion  = "modops.event136-batch-install-plan-input.v1"
	OutputSchemaVersion = "modops.event136-batch-install-plan.v1"
	Event135Schema      = "modops.event135-capability-attestation.v1"
)

const MaxControlDocumentBytes = 64 << 20

const (
	TierFoundation = "foundation"
	TierRuntime    = "runtime"
	TierFramework  = "framework"
	TierContent    = "content"
	TierGameplay   = "gameplay"
	TierVisual     = "visual"
	TierPatch      = "patch"
	TierGenerated  = "generated"
)

const (
	InstallModeStatic    = "static"
	InstallModeFOMOD     = "fomod"
	InstallModeGenerator = "generator"
)

const (
	NormalizationIdentity     = "identity"
	NormalizationOverlayDelta = "overlay_delta"
)

const (
	ConflictDecisionSelectWinner = "select_winner"
	ConflictDecisionBlockTarget  = "block_target"
)

const (
	ConflictClassIdentical = "identical_overlap"
	ConflictClassContent   = "content_conflict"
)

const (
	ResolutionDedupeIdentical = "dedupe_identical"
	ResolutionSelectWinner    = "select_winner"
	ResolutionBlockTarget     = "block_target"
	ResolutionUnresolved      = "unresolved"
)

type Event135Document struct {
	SchemaVersion                string                 `json:"schema_version"`
	Event                        int                    `json:"event"`
	ParentEvent                  int                    `json:"parent_event"`
	SourceEvent134DocumentSHA256 string                 `json:"source_event134_document_sha256"`
	SourceEvent134IndexSHA256    string                 `json:"source_event134_index_sha256"`
	InputDocumentSHA256          string                 `json:"input_document_sha256"`
	Observations                 []Event135Observation  `json:"observations"`
	Requirements                 []Event135Requirement  `json:"requirements"`
	Counts                       Event135Counts         `json:"counts"`
	CompatibilityAdmissible      bool                   `json:"compatibility_admissible"`
	Safety                       Event135SafetyBoundary `json:"safety"`
	AttestationSHA256            string                 `json:"attestation_sha256"`
}

type Event135Observation struct {
	ID                    string   `json:"id"`
	Kind                  string   `json:"kind"`
	Version               string   `json:"version"`
	Architecture          string   `json:"architecture"`
	RuntimeChannel        string   `json:"runtime_channel"`
	ABIKey                string   `json:"abi_key,omitempty"`
	Capabilities          []string `json:"capabilities"`
	EvidenceWorkProductID string   `json:"evidence_work_product_id"`
	EvidenceContentSHA256 string   `json:"evidence_content_sha256"`
}

type Event135Requirement struct {
	ID                    string            `json:"id"`
	DependsOn             []string          `json:"depends_on"`
	Satisfied             bool              `json:"satisfied"`
	MatchedObservationIDs []string          `json:"matched_observation_ids"`
	Blockers              []Event135Blocker `json:"blockers"`
}

type Event135Blocker struct {
	RequirementID string `json:"requirement_id"`
	ClauseID      string `json:"clause_id,omitempty"`
	DependencyID  string `json:"dependency_id,omitempty"`
	Code          string `json:"code"`
}

type Event135Counts struct {
	Observations          int `json:"observations"`
	Requirements          int `json:"requirements"`
	SatisfiedRequirements int `json:"satisfied_requirements"`
	BlockedRequirements   int `json:"blocked_requirements"`
	Blockers              int `json:"blockers"`
}

type Event135SafetyBoundary struct {
	DevelopmentOnly                        bool `json:"development_only"`
	ExactVersionAttestationRequired        bool `json:"exact_version_attestation_required"`
	ExactABIAttestationRequired            bool `json:"exact_abi_attestation_required"`
	ExactEvidenceBindingRequired           bool `json:"exact_evidence_binding_required"`
	NameRegexCapabilityInferenceAllowed    bool `json:"name_regex_capability_inference_allowed"`
	CompleteBlockerSetRequired             bool `json:"complete_blocker_set_required"`
	DependencyClosureRequired              bool `json:"dependency_closure_required"`
	FilesystemReadAuthorized               bool `json:"filesystem_read_authorized"`
	FilesystemWriteAuthorized              bool `json:"filesystem_write_authorized"`
	ProviderCallsAuthorized                bool `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                 bool `json:"network_calls_authorized"`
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

type InputDocument struct {
	SchemaVersion       string           `json:"schema_version"`
	MaxBatchMods        int              `json:"max_batch_mods"`
	MaxReadOnlyParallel int              `json:"max_read_only_parallel"`
	Mods                []ModCandidate   `json:"mods"`
	ConflictReviews     []ConflictReview `json:"conflict_reviews"`
}

type ModCandidate struct {
	ID                             string      `json:"id"`
	Tier                           string      `json:"tier"`
	InstallMode                    string      `json:"install_mode"`
	SourceIdentitySHA256           string      `json:"source_identity_sha256"`
	ContentSHA256                  string      `json:"content_sha256"`
	SizeBytes                      uint64      `json:"size_bytes"`
	Dependencies                   []string    `json:"dependencies"`
	RequiredCapabilityRequirements []string    `json:"required_capability_requirements"`
	LocalizationGate               GateState   `json:"localization_gate"`
	RuntimeGate                    GateState   `json:"runtime_gate"`
	Placements                     []Placement `json:"placements"`
}

type GateState struct {
	Required       bool   `json:"required"`
	Verified       bool   `json:"verified"`
	EvidenceSHA256 string `json:"evidence_sha256,omitempty"`
}

type Placement struct {
	Target                   string `json:"target"`
	SourceSHA256             string `json:"source_sha256"`
	EffectiveSHA256          string `json:"effective_sha256"`
	Normalization            string `json:"normalization"`
	NormalizationDeltaSHA256 string `json:"normalization_delta_sha256,omitempty"`
}

type ConflictReview struct {
	Target       string `json:"target"`
	Complete     bool   `json:"complete"`
	Decision     string `json:"decision"`
	WinnerModID  string `json:"winner_mod_id,omitempty"`
	ReviewSHA256 string `json:"review_sha256"`
}

type OutputDocument struct {
	SchemaVersion                   string           `json:"schema_version"`
	Event                           int              `json:"event"`
	ParentEvent                     int              `json:"parent_event"`
	SourceEvent135DocumentSHA256    string           `json:"source_event135_document_sha256"`
	SourceEvent135AttestationSHA256 string           `json:"source_event135_attestation_sha256"`
	InputDocumentSHA256             string           `json:"input_document_sha256"`
	Batches                         []Batch          `json:"batches"`
	Conflicts                       []ConflictResult `json:"conflicts"`
	BlockedMods                     []BlockedMod     `json:"blocked_mods"`
	Counts                          Counts           `json:"counts"`
	PlanAdmissible                  bool             `json:"plan_admissible"`
	Safety                          SafetyBoundary   `json:"safety"`
	PlanSHA256                      string           `json:"plan_sha256"`
}

type Batch struct {
	ID                       string       `json:"id"`
	Tier                     string       `json:"tier"`
	Mods                     []PlannedMod `json:"mods"`
	RollbackModIDs           []string     `json:"rollback_mod_ids"`
	PreflightParallelism     int          `json:"preflight_parallelism"`
	MutationSerialized       bool         `json:"mutation_serialized"`
	ExternalLeaseCASRequired bool         `json:"external_lease_cas_required"`
}

type PlannedMod struct {
	ID                string   `json:"id"`
	SuppressedTargets []string `json:"suppressed_targets"`
}

type ConflictResult struct {
	Target       string           `json:"target"`
	Class        string           `json:"class"`
	Members      []ConflictMember `json:"members"`
	Resolution   string           `json:"resolution"`
	WinnerModID  string           `json:"winner_mod_id,omitempty"`
	ReviewSHA256 string           `json:"review_sha256,omitempty"`
}

type ConflictMember struct {
	ModID           string `json:"mod_id"`
	EffectiveSHA256 string `json:"effective_sha256"`
}

type BlockedMod struct {
	ModID string   `json:"mod_id"`
	Codes []string `json:"codes"`
}

type Counts struct {
	InputMods                    int `json:"input_mods"`
	PlannedMods                  int `json:"planned_mods"`
	BlockedMods                  int `json:"blocked_mods"`
	Batches                      int `json:"batches"`
	Placements                   int `json:"placements"`
	IdentityPlacements           int `json:"identity_placements"`
	OverlayDeltaPlacements       int `json:"overlay_delta_placements"`
	IdenticalOverlaps            int `json:"identical_overlaps"`
	ContentConflicts             int `json:"content_conflicts"`
	ReviewedContentConflicts     int `json:"reviewed_content_conflicts"`
	UnresolvedOrBlockedConflicts int `json:"unresolved_or_blocked_conflicts"`
}

type SafetyBoundary struct {
	DevelopmentOnly                        bool `json:"development_only"`
	PlanningOnly                           bool `json:"planning_only"`
	DeterministicTieredBatchingRequired    bool `json:"deterministic_tiered_batching_required"`
	NormalizationByDeltaRequired           bool `json:"normalization_by_delta_required"`
	ExplicitConflictReviewRequired         bool `json:"explicit_conflict_review_required"`
	PerModLocalizationGateRequired         bool `json:"per_mod_localization_gate_required"`
	PerModRuntimeGateRequired              bool `json:"per_mod_runtime_gate_required"`
	SingleWriterRequired                   bool `json:"single_writer_required"`
	ExternalLeaseCASRequired               bool `json:"external_lease_cas_required"`
	RollbackRequired                       bool `json:"rollback_required"`
	MutationAuthorized                     bool `json:"mutation_authorized"`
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
