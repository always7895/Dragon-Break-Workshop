package controlplanekernel

const (
	StateSchemaVersion    = "modops.event133-control-plane-state.v1"
	TasksSchemaVersion    = "modops.event133-control-plane-tasks.v1"
	DecisionSchemaVersion = "modops.event133-control-plane-decision.v1"
)

const (
	TierRecovery = "recovery"
	TierResume   = "resume"
	TierReady    = "ready"
	TierMonitor  = "monitor"
)

type StateDocument struct {
	SchemaVersion string          `json:"schema_version"`
	Lease         LeaseState      `json:"lease"`
	Failures      []FailureRecord `json:"failures"`
}

type LeaseState struct {
	OwnerToken    string `json:"owner_token,omitempty"`
	Generation    uint64 `json:"generation"`
	ExpiresAtUnix int64  `json:"expires_at_unix"`
}

type FailureRecord struct {
	TaskID          string `json:"task_id"`
	InputSHA256     string `json:"input_sha256"`
	EvidenceSHA256  string `json:"evidence_sha256"`
	SignatureSHA256 string `json:"signature_sha256"`
	Attempts        uint32 `json:"attempts"`
	MaxAttempts     uint32 `json:"max_attempts"`
}

type TasksDocument struct {
	SchemaVersion string `json:"schema_version"`
	Tasks         []Task `json:"tasks"`
}

type Task struct {
	ID             string   `json:"id"`
	Tier           string   `json:"tier"`
	Priority       int      `json:"priority"`
	Mutation       bool     `json:"mutation"`
	InputSHA256    string   `json:"input_sha256"`
	EvidenceSHA256 string   `json:"evidence_sha256"`
	DirtyScopes    []string `json:"dirty_scopes"`
}

type Options struct {
	NowUnixSeconds    int64
	LeaseOwnerToken   string
	LeaseTTLSeconds   int64
	MaxReadOnly       int
	MaxTasks          int
	MaxFailureRecords int
}

type Decision struct {
	SchemaVersion       string           `json:"schema_version"`
	Event               int              `json:"event"`
	ParentEvent         int              `json:"parent_event"`
	StateDocumentSHA256 string           `json:"state_document_sha256"`
	TasksDocumentSHA256 string           `json:"tasks_document_sha256"`
	SelectedTier        string           `json:"selected_tier"`
	Dispatch            []DispatchItem   `json:"dispatch"`
	Suppressed          []SuppressedTask `json:"suppressed"`
	LeaseProposal       *LeaseProposal   `json:"lease_proposal,omitempty"`
	DirtyScopes         []string         `json:"dirty_scopes"`
	Counts              DecisionCounts   `json:"counts"`
	Safety              SafetyBoundary   `json:"safety"`
	DecisionSHA256      string           `json:"decision_sha256"`
}

type DispatchItem struct {
	TaskID             string `json:"task_id"`
	Tier               string `json:"tier"`
	Priority           int    `json:"priority"`
	Mutation           bool   `json:"mutation"`
	InputSHA256        string `json:"input_sha256"`
	EvidenceSHA256     string `json:"evidence_sha256"`
	RequiresLeaseCAS   bool   `json:"requires_lease_cas"`
	MutationAuthorized bool   `json:"mutation_authorized"`
}

type SuppressedTask struct {
	TaskID string `json:"task_id"`
	Reason string `json:"reason"`
}

type LeaseProposal struct {
	Action              string `json:"action"`
	ExpectedGeneration  uint64 `json:"expected_generation"`
	NewGeneration       uint64 `json:"new_generation"`
	ExpectedOwnerToken  string `json:"expected_owner_token,omitempty"`
	ProposedOwnerToken  string `json:"proposed_owner_token"`
	ExpiresAtUnix       int64  `json:"expires_at_unix"`
	ExternalCASRequired bool   `json:"external_cas_required"`
	LeaseCommitted      bool   `json:"lease_committed"`
}

type DecisionCounts struct {
	InputTasks                  int `json:"input_tasks"`
	FailureRecords              int `json:"failure_records"`
	EligibleSelectedTier        int `json:"eligible_selected_tier"`
	Dispatched                  int `json:"dispatched"`
	ReadOnlyDispatched          int `json:"read_only_dispatched"`
	MutationProposed            int `json:"mutation_proposed"`
	FailureBudgetSuppressed     int `json:"failure_budget_suppressed"`
	ForeignLeaseBlockedMutation int `json:"foreign_lease_blocked_mutation"`
}

type SafetyBoundary struct {
	DevelopmentOnly                        bool `json:"development_only"`
	ResumeFirstMonitorLast                 bool `json:"resume_first_monitor_last"`
	TransactionRecoveryPriority            bool `json:"transaction_recovery_priority"`
	SingleWriterDispatch                   bool `json:"single_writer_dispatch"`
	ExternalCASRequiredForMutation         bool `json:"external_cas_required_for_mutation"`
	BoundedReadOnlyConcurrency             bool `json:"bounded_read_only_concurrency"`
	DeterministicDispatch                  bool `json:"deterministic_dispatch"`
	RawFailureTextSerialized               bool `json:"raw_failure_text_serialized"`
	LocalAbsolutePathSerialized            bool `json:"local_absolute_path_serialized"`
	GameFilesystemReadAuthorized           bool `json:"game_filesystem_read_authorized"`
	MO2FilesystemReadAuthorized            bool `json:"mo2_filesystem_read_authorized"`
	FilesystemWriteAuthorized              bool `json:"filesystem_write_authorized"`
	ProcessTerminationAuthorized           bool `json:"process_termination_authorized"`
	InstallationAuthorized                 bool `json:"installation_authorized"`
	FormalProfileWriteAuthorized           bool `json:"formal_profile_write_authorized"`
	MODActivationAuthorized                bool `json:"mod_activation_authorized"`
	LOOTApplyAuthorized                    bool `json:"loot_apply_authorized"`
	LoadOrderPlanningAuthorized            bool `json:"load_order_planning_authorized"`
	LoadOrderApplyAuthorized               bool `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation               bool `json:"cloud_automatic_invocation"`
	SourcePromotionToMainAuthorized        bool `json:"source_promotion_to_main_authorized"`
}
