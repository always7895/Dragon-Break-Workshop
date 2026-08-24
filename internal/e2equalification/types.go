package e2equalification

const (
	InputSchemaVersion  = "modops.event140-end-to-end-development-qualification-input.v1"
	OutputSchemaVersion = "modops.event140-end-to-end-development-qualification.v1"
)

const MaxControlDocumentBytes = 64 << 20

const (
	OutcomeAcceptIdempotent   = "accept_idempotent"
	OutcomeRejectBeforeWrite  = "reject_before_write"
	OutcomeRollbackEquivalent = "rollback_to_equivalent_state"
	OutcomeSuppressed         = "suppressed"
	OutcomeClean              = "clean"
)

var RequiredScenarios = []ScenarioRequirement{
	{Code: "antivirus_contention_rollback", ExpectedOutcome: OutcomeRollbackEquivalent, RequiresRollback: true},
	{Code: "destination_preexisting_rejected", ExpectedOutcome: OutcomeRejectBeforeWrite},
	{Code: "deterministic_replay", ExpectedOutcome: OutcomeAcceptIdempotent},
	{Code: "disk_full_rollback", ExpectedOutcome: OutcomeRollbackEquivalent, RequiresRollback: true},
	{Code: "duplicate_worker_suppressed", ExpectedOutcome: OutcomeSuppressed},
	{Code: "interruption_rollback", ExpectedOutcome: OutcomeRollbackEquivalent, RequiresRollback: true},
	{Code: "load_order_cycle_rejected", ExpectedOutcome: OutcomeRejectBeforeWrite},
	{Code: "path_redirection_rejected", ExpectedOutcome: OutcomeRejectBeforeWrite},
	{Code: "permission_denied_rollback", ExpectedOutcome: OutcomeRollbackEquivalent, RequiresRollback: true},
	{Code: "same_size_source_drift_rejected", ExpectedOutcome: OutcomeRejectBeforeWrite},
	{Code: "stale_lease_cas_rejected", ExpectedOutcome: OutcomeRejectBeforeWrite},
	{Code: "unknown_generator_rejected", ExpectedOutcome: OutcomeRejectBeforeWrite},
	{Code: "unknown_installer_rejected", ExpectedOutcome: OutcomeRejectBeforeWrite},
	{Code: "unresolved_asset_conflict_rejected", ExpectedOutcome: OutcomeRejectBeforeWrite},
	{Code: "utf16_secret_scan_clean", ExpectedOutcome: OutcomeClean},
	{Code: "utf8_secret_scan_clean", ExpectedOutcome: OutcomeClean},
}

type ScenarioRequirement struct {
	Code             string
	ExpectedOutcome  string
	RequiresRollback bool
}

type InputDocument struct {
	SchemaVersion   string           `json:"schema_version"`
	ScenarioResults []ScenarioResult `json:"scenario_results"`
	PrivacyGate     PrivacyGate      `json:"privacy_gate"`
}

type ScenarioResult struct {
	Scenario             string `json:"scenario"`
	InputStateSHA256     string `json:"input_state_sha256"`
	EvidenceSHA256       string `json:"evidence_sha256"`
	ExpectedOutcome      string `json:"expected_outcome"`
	ObservedOutcome      string `json:"observed_outcome"`
	Completed            bool   `json:"completed"`
	NoProductionWrite    bool   `json:"no_production_write"`
	RollbackVerified     bool   `json:"rollback_verified"`
	StateEquivalentAfter bool   `json:"state_equivalent_after"`
}

type PrivacyGate struct {
	CleanExportRequiredBeforePublicSnapshot        bool   `json:"clean_export_required_before_public_snapshot"`
	CheckPublicPrivacyRequiredBeforePublicSnapshot bool   `json:"check_public_privacy_required_before_public_snapshot"`
	PublicSnapshotCreated                          bool   `json:"public_snapshot_created"`
	PrivacyFindings                                int    `json:"privacy_findings"`
	SecretFindings                                 int    `json:"secret_findings"`
	EvidenceSHA256                                 string `json:"evidence_sha256"`
}

type OutputDocument struct {
	SchemaVersion                  string                  `json:"schema_version"`
	Event                          int                     `json:"event"`
	ParentEvent                    int                     `json:"parent_event"`
	SourceEvent139DocumentSHA256   string                  `json:"source_event139_document_sha256"`
	SourceEvent139PlanSHA256       string                  `json:"source_event139_plan_sha256"`
	SourceEvent139InputSHA256      string                  `json:"source_event139_input_sha256"`
	InputDocumentSHA256            string                  `json:"input_document_sha256"`
	ScenarioQualifications         []ScenarioQualification `json:"scenario_qualifications"`
	PrivacyGate                    PrivacyGate             `json:"privacy_gate"`
	Counts                         Counts                  `json:"counts"`
	UpstreamPlanAdmissible         bool                    `json:"upstream_plan_admissible"`
	DevelopmentQualificationPassed bool                    `json:"development_qualification_passed"`
	InstallationReady              bool                    `json:"installation_ready"`
	PublicSnapshotReady            bool                    `json:"public_snapshot_ready"`
	Safety                         SafetyBoundary          `json:"safety"`
	DevelopmentQualificationSHA256 string                  `json:"development_qualification_sha256"`
}

type ScenarioQualification struct {
	Scenario             string `json:"scenario"`
	InputStateSHA256     string `json:"input_state_sha256"`
	EvidenceSHA256       string `json:"evidence_sha256"`
	ExpectedOutcome      string `json:"expected_outcome"`
	ObservedOutcome      string `json:"observed_outcome"`
	RollbackVerified     bool   `json:"rollback_verified"`
	StateEquivalentAfter bool   `json:"state_equivalent_after"`
	Passed               bool   `json:"passed"`
}

type Counts struct {
	RequiredScenarios int `json:"required_scenarios"`
	PassedScenarios   int `json:"passed_scenarios"`
	PrivacyFindings   int `json:"privacy_findings"`
	SecretFindings    int `json:"secret_findings"`
}

type SafetyBoundary struct {
	DevelopmentOnly                        bool `json:"development_only"`
	QualificationOnly                      bool `json:"qualification_only"`
	ExactEvent139RebuildRequired           bool `json:"exact_event139_rebuild_required"`
	ExactRequiredScenarioCoverageRequired  bool `json:"exact_required_scenario_coverage_required"`
	DeterministicReplayRequired            bool `json:"deterministic_replay_required"`
	RollbackRecoveryRequired               bool `json:"rollback_recovery_required"`
	FailClosedFaultInjectionRequired       bool `json:"fail_closed_fault_injection_required"`
	PublicCleanExportRequired              bool `json:"public_clean_export_required"`
	PublicPrivacyScanRequired              bool `json:"public_privacy_scan_required"`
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
	PatchGenerationAuthorized              bool `json:"patch_generation_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation               bool `json:"cloud_automatic_invocation"`
	SourcePromotionToMainAuthorized        bool `json:"source_promotion_to_main_authorized"`
	PublicSnapshotAuthorized               bool `json:"public_snapshot_authorized"`
}
