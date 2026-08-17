package supervisor

import (
	"time"

	"skyrimmodops/supervisor/internal/modelattest"
)

const (
	PlanSchemaV1             = "modops.supervisor-plan.v1"
	PlanSchemaV2             = "modops.supervisor-plan.v2"
	PlanSchema               = "modops.supervisor-plan.v3"
	PolicySchema             = "modops.supervisor-policy.v4"
	ReviewerReceiptSchema    = "modops.readonly-reviewer-receipt.v1"
	AgentReceiptSchema       = "modops.agent-receipt.v2"
	ArbitrationReceiptSchema = "modops.exception-arbitration-receipt.v1"
	LegacyArbitrationSchema  = "modops.codex-arbitration-receipt.v1"

	DecisionPass = "PASS"
	DecisionFail = "FAIL"

	ReviewPass         = "PASS"
	ReviewFail         = "FAIL"
	ReviewInconclusive = "DEFER_CONTEXT_REQUIRED"

	AccessPackageReadOnly = "PACKAGE_READ_ONLY"
	AccessSandboxed       = "SANDBOXED_PROCESS"
	AccessReceiptOnly     = "RECEIPT_ONLY"

	ReceiptContractOpaquePinned = "OPAQUE_PINNED"
	ReceiptContractStepV1       = "MODOPS_STEP_RECEIPT_V1"
	StepReceiptSchema           = "modops.step-receipt.v1"
)

type Plan struct {
	SchemaVersion     string            `json:"schema_version"`
	JobID             string            `json:"job_id"`
	Description       string            `json:"description,omitempty"`
	Mode              string            `json:"mode"`
	Variables         map[string]string `json:"variables,omitempty"`
	Protected         []ProtectedTarget `json:"protected_targets"`
	Executor          Step              `json:"executor"`
	Tests             []Step            `json:"automated_tests"`
	Reviewer          ReviewerSpec      `json:"read_only_reviewer"`
	AgentCouncil      AgentCouncilSpec  `json:"agent_council,omitempty"`
	Arbitration       ArbitrationPolicy `json:"exception_arbitration,omitempty"`
	LegacyArbitration ArbitrationPolicy `json:"codex_arbitration,omitempty"`
}

type ProtectedTarget struct {
	ID       string `json:"id"`
	Path     string `json:"path"`
	Kind     string `json:"kind"` // FILE or TREE
	Required bool   `json:"required"`
	MaxFiles int    `json:"max_files,omitempty"`
	MaxBytes int64  `json:"max_bytes,omitempty"`
}

type Step struct {
	ID                    string            `json:"id"`
	AccessMode            string            `json:"access_mode"`
	Executable            string            `json:"executable,omitempty"`
	ExpectedExecutableSHA string            `json:"expected_executable_sha256,omitempty"`
	Arguments             []string          `json:"arguments,omitempty"`
	WorkingDirectory      string            `json:"working_directory,omitempty"`
	TimeoutSeconds        int               `json:"timeout_seconds"`
	ExpectedExitCodes     []int             `json:"expected_exit_codes"`
	RequiredMarkers       []string          `json:"required_markers,omitempty"`
	ForbiddenMarkers      []string          `json:"forbidden_markers,omitempty"`
	Environment           map[string]string `json:"environment,omitempty"`
	ReceiptPath           string            `json:"receipt_path,omitempty"`
	ReceiptContract       string            `json:"receipt_contract,omitempty"`
	ExpectedReceiptSHA256 string            `json:"expected_receipt_sha256,omitempty"`
	MaxReceiptBytes       int64             `json:"max_receipt_bytes,omitempty"`
}

type StepReceipt struct {
	SchemaVersion        string    `json:"schema_version"`
	StepID               string    `json:"step_id"`
	Disposition          string    `json:"disposition"`
	Summary              string    `json:"summary"`
	EvidenceRefs         []string  `json:"evidence_refs,omitempty"`
	ReadOnly             bool      `json:"read_only"`
	FormalWriteAttempted bool      `json:"formal_write_attempted"`
	GeneratedAt          time.Time `json:"generated_at"`
}

type ReviewerSpec struct {
	Mode                 string   `json:"mode"` // BUILTIN_DETERMINISTIC or EXTERNAL_READ_ONLY_JSON
	Step                 *Step    `json:"step,omitempty"`
	RequiredEvidence     []string `json:"required_evidence,omitempty"`
	RequiredEvidenceRefs []string `json:"required_evidence_refs,omitempty"`
	MaxFindings          int      `json:"max_findings,omitempty"`
}

type AgentCouncilSpec struct {
	Mode                      string      `json:"mode,omitempty"` // DISABLED, DETERMINISTIC_ONLY, LOCAL_ONLY, LOCAL_FIRST, HYBRID_EXPLICIT
	InventoryPath             string      `json:"inventory_path,omitempty"`
	DeterministicCoreRequired bool        `json:"deterministic_core_required"`
	NoAIFallback              string      `json:"no_ai_fallback,omitempty"`
	LocalAutomaticInvocation  bool        `json:"local_automatic_invocation"`
	CloudAutomaticInvocation  bool        `json:"cloud_automatic_invocation"`
	MaxParallel               int         `json:"max_parallel,omitempty"`
	MinimumReceipts           int         `json:"minimum_receipts,omitempty"`  // legacy total-receipt bound
	MinimumAgreement          int         `json:"minimum_agreement,omitempty"` // legacy total-agreement bound
	QuorumPolicy              string      `json:"quorum_policy,omitempty"`
	MinimumAdvisoryReceipts   int         `json:"minimum_advisory_receipts,omitempty"`
	MinimumAdvisoryAgreement  int         `json:"minimum_advisory_agreement,omitempty"`
	RequireAdvisoryQuorum     bool        `json:"require_advisory_quorum,omitempty"`
	Agents                    []AgentSpec `json:"agents,omitempty"`
}

type AgentSpec struct {
	ID                    string   `json:"id"`
	Role                  string   `json:"role"`
	ProviderID            string   `json:"provider_id"`
	ModelID               string   `json:"model_id,omitempty"`
	ModelIdentity         string   `json:"model_identity,omitempty"`
	ProviderClass         string   `json:"provider_class"` // DETERMINISTIC, LOCAL, CLOUD, HYBRID
	Transport             string   `json:"transport"`      // BUILTIN_DETERMINISTIC, LOCAL_OPENAI_COMPAT, EXTERNAL_CLI_JSON, RECEIPT_ONLY
	Required              bool     `json:"required"`
	AutomaticInvocation   bool     `json:"automatic_invocation"`
	Endpoint              string   `json:"endpoint,omitempty"`
	PromptPath            string   `json:"prompt_path,omitempty"`
	ReceiptPath           string   `json:"receipt_path,omitempty"`
	EvidenceRefs          []string `json:"evidence_refs,omitempty"`
	Step                  *Step    `json:"step,omitempty"`
	TimeoutSeconds        int      `json:"timeout_seconds,omitempty"`
	ExpectedReceiptSHA256 string   `json:"expected_receipt_sha256,omitempty"`
	MaxReceiptBytes       int64    `json:"max_receipt_bytes,omitempty"`
}

type ArbitrationPolicy struct {
	Mode                    string   `json:"mode"` // EXCEPTION_ONLY_MULTI_PROVIDER
	AutomaticInvocation     bool     `json:"automatic_invocation"`
	HardFailuresOverridable bool     `json:"hard_failures_overridable"`
	Triggers                []string `json:"triggers"`
	AllowedProviders        []string `json:"allowed_providers,omitempty"`
}

type Policy struct {
	SchemaVersion                   string   `json:"schema_version"`
	Version                         string   `json:"version"`
	DefaultMode                     string   `json:"default_mode"`
	PipelineNotAutorun              bool     `json:"pipeline_not_autorun"`
	LiveWriteProhibited             bool     `json:"live_write_prohibited"`
	CodexAutomaticInvocation        bool     `json:"codex_automatic_invocation"`
	CloudAutomaticInvocation        bool     `json:"cloud_automatic_invocation"`
	CloudExplicitInvocationAllowed  bool     `json:"cloud_explicit_invocation_allowed"`
	LocalAutomaticInvocation        bool     `json:"local_automatic_invocation"`
	LocalExplicitInvocationAllowed  bool     `json:"local_explicit_invocation_allowed"`
	NoAIModeRequired                bool     `json:"no_ai_mode_required"`
	MaxAgents                       int      `json:"max_agents"`
	MaxAgentResponseBytes           int64    `json:"max_agent_response_bytes"`
	AllowedCloudProviders           []string `json:"allowed_cloud_providers,omitempty"`
	AllowedStepAccessModes          []string `json:"allowed_step_access_modes"`
	AllowedArbitrationMode          string   `json:"allowed_arbitration_mode"`
	MaxSteps                        int      `json:"max_steps"`
	MaxTimeoutSeconds               int      `json:"max_timeout_seconds"`
	MaxCapturedOutputBytesPerStep   int64    `json:"max_captured_output_bytes_per_step"`
	MaxProtectedFiles               int      `json:"max_protected_files"`
	MaxProtectedBytes               int64    `json:"max_protected_bytes"`
	MaxReceiptBytes                 int64    `json:"max_receipt_bytes"`
	ReceiptOnlyRequiresSHA256       bool     `json:"receipt_only_requires_sha256"`
	AutoProtectPackageRoot          bool     `json:"auto_protect_package_root"`
	SnapshotStableReadRetries       int      `json:"snapshot_stable_read_retries"`
	RequireObservedModelAttestation bool     `json:"require_observed_model_attestation"`
	ForbiddenWorkingRootFragments   []string `json:"forbidden_working_root_fragments"`
}

type ResolvedPlan struct {
	Plan        Plan              `json:"plan"`
	PlanPath    string            `json:"plan_path"`
	PackageRoot string            `json:"package_root"`
	SandboxRoot string            `json:"sandbox_root"`
	Resolved    ResolvedPlanItems `json:"resolved"`
}

type ResolvedPlanItems struct {
	Protected []ResolvedProtected `json:"protected_targets"`
	Executor  ResolvedStep        `json:"executor"`
	Tests     []ResolvedStep      `json:"automated_tests"`
	Reviewer  *ResolvedStep       `json:"read_only_reviewer,omitempty"`
	Agents    []ResolvedAgentSpec `json:"advisory_agents,omitempty"`
}

type ResolvedProtected struct {
	ProtectedTarget
	ResolvedPath string `json:"resolved_path"`
	Implicit     bool   `json:"implicit"`
	Purpose      string `json:"purpose,omitempty"`
}

type ResolvedStep struct {
	Step
	ResolvedExecutable       string `json:"resolved_executable,omitempty"`
	ResolvedWorkingDirectory string `json:"resolved_working_directory,omitempty"`
	ResolvedReceiptPath      string `json:"resolved_receipt_path,omitempty"`
}

type ResolvedAgentSpec struct {
	AgentSpec
	ResolvedPromptPath  string        `json:"resolved_prompt_path,omitempty"`
	ResolvedReceiptPath string        `json:"resolved_receipt_path,omitempty"`
	ResolvedStep        *ResolvedStep `json:"resolved_step,omitempty"`
}

type FileRecord struct {
	Path               string `json:"path"`
	Size               int64  `json:"size"`
	SHA256             string `json:"sha256"`
	ModTimeUnixNano    int64  `json:"mod_time_unix_nano,omitempty"`
	Mode               uint32 `json:"mode,omitempty"`
	StableReadAttempts int    `json:"stable_read_attempts,omitempty"`
}

type TargetSnapshot struct {
	ID                  string       `json:"id"`
	Kind                string       `json:"kind"`
	Path                string       `json:"path"`
	Exists              bool         `json:"exists"`
	FileCount           int          `json:"file_count"`
	TotalBytes          int64        `json:"total_bytes"`
	Fingerprint         string       `json:"fingerprint"`
	MetadataFingerprint string       `json:"metadata_fingerprint"`
	RootMode            uint32       `json:"root_mode,omitempty"`
	RootModTimeUnixNano int64        `json:"root_mod_time_unix_nano,omitempty"`
	Stable              bool         `json:"stable"`
	CaptureAttempts     int          `json:"capture_attempts"`
	Implicit            bool         `json:"implicit"`
	Files               []FileRecord `json:"files,omitempty"`
	Problems            []string     `json:"problems,omitempty"`
}

type SnapshotSet struct {
	CapturedAt time.Time        `json:"captured_at"`
	Targets    []TargetSnapshot `json:"targets"`
}

type ProcessLifecycle struct {
	PID                int       `json:"pid,omitempty"`
	StartedAt          time.Time `json:"started_at,omitempty"`
	EndedAt            time.Time `json:"ended_at,omitempty"`
	DurationMillis     int64     `json:"duration_millis,omitempty"`
	Started            bool      `json:"started"`
	TimedOut           bool      `json:"timed_out"`
	TerminateRequested bool      `json:"terminate_requested"`
	ExitCode           int       `json:"exit_code"`
	ProcessTreeClean   bool      `json:"process_tree_clean"`
	ResidualPIDs       []int     `json:"residual_pids,omitempty"`
	TreeProbeError     string    `json:"tree_probe_error,omitempty"`
	WaitError          string    `json:"wait_error,omitempty"`
}

type StepResult struct {
	ID                     string           `json:"id"`
	Phase                  string           `json:"phase"`
	AccessMode             string           `json:"access_mode"`
	Executable             string           `json:"executable,omitempty"`
	ExecutableSHA256       string           `json:"executable_sha256,omitempty"`
	ExecutableSHA256After  string           `json:"executable_sha256_after,omitempty"`
	ExecutableUnchanged    bool             `json:"executable_unchanged"`
	PathRevalidated        bool             `json:"path_revalidated"`
	Arguments              []string         `json:"arguments,omitempty"`
	WorkingDirectory       string           `json:"working_directory,omitempty"`
	StartedAt              time.Time        `json:"started_at,omitempty"`
	EndedAt                time.Time        `json:"ended_at,omitempty"`
	ExitCode               int              `json:"exit_code"`
	ExpectedExitCode       bool             `json:"expected_exit_code"`
	RequiredMarkersPassed  bool             `json:"required_markers_passed"`
	ForbiddenMarkersAbsent bool             `json:"forbidden_markers_absent"`
	StdoutPath             string           `json:"stdout_path,omitempty"`
	StderrPath             string           `json:"stderr_path,omitempty"`
	StdoutSHA256           string           `json:"stdout_sha256,omitempty"`
	StderrSHA256           string           `json:"stderr_sha256,omitempty"`
	StdoutTruncated        bool             `json:"stdout_truncated"`
	StderrTruncated        bool             `json:"stderr_truncated"`
	ReceiptPath            string           `json:"receipt_path,omitempty"`
	ReceiptSHA256          string           `json:"receipt_sha256,omitempty"`
	ReceiptContract        string           `json:"receipt_contract,omitempty"`
	ReceiptValidated       bool             `json:"receipt_validated"`
	ReceiptDisposition     string           `json:"receipt_disposition,omitempty"`
	ReceiptBytes           int64            `json:"receipt_bytes,omitempty"`
	Lifecycle              ProcessLifecycle `json:"lifecycle"`
	Passed                 bool             `json:"passed"`
	HardFailure            bool             `json:"hard_failure"`
	Problems               []string         `json:"problems,omitempty"`
}

type AgentReceipt struct {
	SchemaVersion        string          `json:"schema_version"`
	JobID                string          `json:"job_id"`
	AgentID              string          `json:"agent_id"`
	ProviderID           string          `json:"provider_id"`
	ModelID              string          `json:"model_id,omitempty"`
	Role                 string          `json:"role"`
	ContextSHA256        string          `json:"context_sha256"`
	PromptSHA256         string          `json:"prompt_sha256"`
	RequestID            string          `json:"request_id"`
	Disposition          string          `json:"disposition"`
	Summary              string          `json:"summary"`
	Findings             []ReviewFinding `json:"findings,omitempty"`
	EvidenceRefs         []string        `json:"evidence_refs,omitempty"`
	ReadOnly             bool            `json:"read_only"`
	FormalWriteAttempted bool            `json:"formal_write_attempted"`
	GeneratedAt          time.Time       `json:"generated_at"`
}

type ReceiptBinding struct {
	JobID         string `json:"job_id"`
	AgentID       string `json:"agent_id"`
	ProviderID    string `json:"provider_id"`
	ModelID       string `json:"model_id,omitempty"`
	Role          string `json:"role"`
	ContextSHA256 string `json:"context_sha256"`
	PromptSHA256  string `json:"prompt_sha256"`
	RequestID     string `json:"request_id"`
}

type LocalInvocationAttempt struct {
	Attempt                int    `json:"attempt"`
	RequestMode            string `json:"request_mode"`
	HTTPStatus             int    `json:"http_status,omitempty"`
	ResponseModel          string `json:"response_model,omitempty"`
	ResponseModelBinding   string `json:"response_model_binding"`
	SystemFingerprint      string `json:"system_fingerprint,omitempty"`
	ResponseBytes          int    `json:"response_bytes"`
	ResponseSHA256         string `json:"response_sha256,omitempty"`
	FinishReason           string `json:"finish_reason,omitempty"`
	ContentSource          string `json:"content_source,omitempty"`
	ContentBytes           int    `json:"content_bytes"`
	ContentSHA256          string `json:"content_sha256,omitempty"`
	ReasoningPresent       bool   `json:"reasoning_present"`
	ReasoningBytes         int    `json:"reasoning_bytes"`
	ReasoningSHA256        string `json:"reasoning_sha256,omitempty"`
	CandidateObjects       int    `json:"candidate_objects"`
	ValidReceiptCandidates int    `json:"valid_receipt_candidates"`
	ParseStatus            string `json:"parse_status"`
	FinalContentPath       string `json:"final_content_path,omitempty"`
	Problem                string `json:"problem,omitempty"`
}

type ModelRouteObservation struct {
	ObservedAt           time.Time `json:"observed_at"`
	ModelsURL            string    `json:"models_url"`
	PropsURL             string    `json:"props_url"`
	RequestedModelID     string    `json:"requested_model_id"`
	RouteFound           bool      `json:"route_found"`
	RouteID              string    `json:"route_id,omitempty"`
	RouteModel           string    `json:"route_model,omitempty"`
	RouteStatus          string    `json:"route_status,omitempty"`
	RouteFailed          bool      `json:"route_failed"`
	RoutePath            string    `json:"route_path,omitempty"`
	RouteInCache         bool      `json:"route_in_cache"`
	PropsModelPath       string    `json:"props_model_path,omitempty"`
	PropsBuildInfo       string    `json:"props_build_info,omitempty"`
	PathCorroborated     bool      `json:"path_corroborated"`
	PathConflict         bool      `json:"path_conflict"`
	AttestedIdentity     string    `json:"attested_identity,omitempty"`
	IdentitySource       string    `json:"identity_source,omitempty"`
	IdentityConfidence   string    `json:"identity_confidence,omitempty"`
	HTTPModelsStatus     int       `json:"http_models_status,omitempty"`
	HTTPPropsStatus      int       `json:"http_props_status,omitempty"`
	ModelsResponseSHA256 string    `json:"models_response_sha256,omitempty"`
	PropsResponseSHA256  string    `json:"props_response_sha256,omitempty"`
	Problems             []string  `json:"problems,omitempty"`
}

type ModelRouteAttestation struct {
	Required                bool                  `json:"required"`
	Qualified               bool                  `json:"qualified"`
	RequestedModelID        string                `json:"requested_model_id"`
	ResponseModel           string                `json:"response_model,omitempty"`
	SystemFingerprint       string                `json:"system_fingerprint,omitempty"`
	EffectiveIdentity       string                `json:"effective_identity,omitempty"`
	IdentitySource          string                `json:"identity_source,omitempty"`
	Pre                     ModelRouteObservation `json:"pre"`
	Post                    ModelRouteObservation `json:"post"`
	RouteStable             bool                  `json:"route_stable"`
	ResponseModelConsistent bool                  `json:"response_model_consistent"`
	Problems                []string              `json:"problems,omitempty"`
}

type LocalInvocationReport struct {
	Endpoint         string                   `json:"endpoint"`
	ModelID          string                   `json:"model_id"`
	Binding          ReceiptBinding           `json:"binding"`
	PreAttestation   modelattest.Snapshot     `json:"pre_attestation"`
	PostAttestation  modelattest.Snapshot     `json:"post_attestation"`
	ModelAttested    bool                     `json:"model_attested"`
	RouteAttestation ModelRouteAttestation    `json:"route_attestation"`
	Attempts         []LocalInvocationAttempt `json:"attempts"`
	AcceptedAttempt  int                      `json:"accepted_attempt,omitempty"`
	ReceiptQualified bool                     `json:"receipt_qualified"`
	FinalContentPath string                   `json:"final_content_path,omitempty"`
}

type AgentResult struct {
	ID                        string                 `json:"id"`
	Role                      string                 `json:"role"`
	ProviderID                string                 `json:"provider_id"`
	ModelID                   string                 `json:"model_id,omitempty"`
	ModelIdentity             string                 `json:"model_identity,omitempty"`
	ObservedModelIdentity     string                 `json:"observed_model_identity,omitempty"`
	ModelAttestationQualified bool                   `json:"model_attestation_qualified"`
	ProviderClass             string                 `json:"provider_class"`
	Transport                 string                 `json:"transport"`
	Attempted                 bool                   `json:"attempted"`
	Available                 bool                   `json:"available"`
	AutomaticInvocation       bool                   `json:"automatic_invocation"`
	CloudInvocation           bool                   `json:"cloud_invocation"`
	LocalInvocation           bool                   `json:"local_invocation"`
	Receipt                   *AgentReceipt          `json:"receipt,omitempty"`
	Step                      *StepResult            `json:"step,omitempty"`
	Invocation                *LocalInvocationReport `json:"local_invocation_report,omitempty"`
	Passed                    bool                   `json:"passed"`
	HardFailure               bool                   `json:"hard_failure"`
	Problems                  []string               `json:"problems,omitempty"`
}

type AgentCouncilResult struct {
	Mode                             string        `json:"mode"`
	Enabled                          bool          `json:"enabled"`
	DeterministicCorePresent         bool          `json:"deterministic_core_present"`
	DeterministicDisposition         string        `json:"deterministic_disposition,omitempty"`
	NoAIFallbackUsed                 bool          `json:"no_ai_fallback_used"`
	LocalOnly                        bool          `json:"local_only"`
	CloudUsed                        bool          `json:"cloud_used"`
	CloudAutomaticInvocation         bool          `json:"cloud_automatic_invocation"`
	Agents                           []AgentResult `json:"agents,omitempty"`
	ReceiptsAvailable                int           `json:"receipts_available"`
	PassVotes                        int           `json:"pass_votes"`
	FailVotes                        int           `json:"fail_votes"`
	DeferVotes                       int           `json:"defer_votes"`
	AdvisoryReceiptsAvailable        int           `json:"advisory_receipts_available"`
	AdvisoryPassVotes                int           `json:"advisory_pass_votes"`
	AdvisoryFailVotes                int           `json:"advisory_fail_votes"`
	AdvisoryDeferVotes               int           `json:"advisory_defer_votes"`
	IndependentModelIdentities       int           `json:"independent_model_identities"`
	QuorumPolicy                     string        `json:"quorum_policy"`
	RequiredAdvisoryReceipts         int           `json:"required_advisory_receipts"`
	RequiredAdvisoryAgreement        int           `json:"required_advisory_agreement"`
	AdvisoryQuorumRequired           bool          `json:"advisory_quorum_required"`
	ObservedModelAttestationRequired bool          `json:"observed_model_attestation_required"`
	AgreementReached                 bool          `json:"agreement_reached"`
	Disposition                      string        `json:"disposition"`
	AdvisoryOnly                     bool          `json:"advisory_only"`
	Problems                         []string      `json:"problems,omitempty"`
}

type ReviewerReceipt struct {
	SchemaVersion       string          `json:"schema_version"`
	Disposition         string          `json:"disposition"`
	Summary             string          `json:"summary"`
	Findings            []ReviewFinding `json:"findings"`
	EvidenceRefs        []string        `json:"evidence_refs"`
	RequiresArbitration bool            `json:"requires_exception_arbitration"`
}

type ReviewFinding struct {
	Code         string   `json:"code"`
	Severity     string   `json:"severity"`
	Message      string   `json:"message"`
	EvidenceRefs []string `json:"evidence_refs"`
}

type ReviewResult struct {
	Mode                string          `json:"mode"`
	Disposition         string          `json:"disposition"`
	Summary             string          `json:"summary"`
	Findings            []ReviewFinding `json:"findings,omitempty"`
	EvidenceRefs        []string        `json:"evidence_refs,omitempty"`
	ExternalStep        *StepResult     `json:"external_step,omitempty"`
	ProtectedUnchanged  bool            `json:"protected_unchanged"`
	RequiresArbitration bool            `json:"requires_exception_arbitration"`
	Passed              bool            `json:"passed"`
	Problems            []string        `json:"problems,omitempty"`
}

type Decision struct {
	Decision                     string   `json:"decision"`
	DecisionClass                string   `json:"decision_class"`
	Passed                       bool     `json:"passed"`
	HardFailure                  bool     `json:"hard_failure"`
	ExceptionArbitrationRequired bool     `json:"exception_arbitration_required"`
	ExceptionAutomaticInvocation bool     `json:"exception_automatic_invocation"`
	ExceptionMayOverride         bool     `json:"exception_may_override"`
	CodexArbitrationRequired     bool     `json:"codex_arbitration_required"`
	CodexAutomaticInvocation     bool     `json:"codex_automatic_invocation"`
	CodexMayOverride             bool     `json:"codex_may_override"`
	Reasons                      []string `json:"reasons,omitempty"`
}

type ArbitrationRequest struct {
	SchemaVersion       string   `json:"schema_version"`
	JobID               string   `json:"job_id"`
	PipelineDecision    string   `json:"pipeline_decision"`
	DecisionClass       string   `json:"decision_class"`
	HardFailure         bool     `json:"hard_failure"`
	AllowedDecisions    []string `json:"allowed_decisions"`
	EvidenceRefs        []string `json:"evidence_refs"`
	Instructions        string   `json:"instructions"`
	AutomaticInvocation bool     `json:"automatic_invocation"`
	AllowedProviders    []string `json:"allowed_providers,omitempty"`
}

type ArbitrationReceipt struct {
	SchemaVersion       string    `json:"schema_version"`
	JobID               string    `json:"job_id"`
	PipelineZIPSHA256   string    `json:"pipeline_zip_sha256"`
	Decision            string    `json:"decision"`
	Summary             string    `json:"summary"`
	EvidenceRefs        []string  `json:"evidence_refs"`
	Model               string    `json:"model"`
	Provider            string    `json:"provider"`
	GeneratedAt         time.Time `json:"generated_at"`
	HardFailureOverride bool      `json:"hard_failure_override"`
}

type PipelineReport struct {
	SchemaVersion            string             `json:"schema_version"`
	Version                  string             `json:"version"`
	JobID                    string             `json:"job_id"`
	GeneratedAt              time.Time          `json:"generated_at"`
	Mode                     string             `json:"mode"`
	PlanSHA256               string             `json:"plan_sha256"`
	Executor                 StepResult         `json:"executor"`
	Tests                    []StepResult       `json:"automated_tests"`
	Council                  AgentCouncilResult `json:"agent_council"`
	Reviewer                 ReviewResult       `json:"read_only_reviewer"`
	ProtectedBefore          SnapshotSet        `json:"protected_before"`
	ProtectedAfter           SnapshotSet        `json:"protected_after"`
	ProtectedUnchanged       bool               `json:"protected_unchanged"`
	Decision                 Decision           `json:"decision"`
	JournalFinalHash         string             `json:"journal_final_hash"`
	CurrentWorkInterference  bool               `json:"current_work_interference"`
	FormalWriteAttempted     bool               `json:"formal_write_attempted"`
	ExceptionProviderInvoked bool               `json:"exception_provider_invoked"`
	CodexInvoked             bool               `json:"codex_invoked"`
	Problems                 []string           `json:"problems,omitempty"`
}

type JournalEvent struct {
	Index        int       `json:"index"`
	Time         time.Time `json:"time"`
	Phase        string    `json:"phase"`
	Event        string    `json:"event"`
	Detail       string    `json:"detail,omitempty"`
	PreviousHash string    `json:"previous_hash"`
	Hash         string    `json:"hash"`
}
