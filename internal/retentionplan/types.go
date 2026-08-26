package retentionplan

const (
	InputSchemaVersion     = "modops.event143-retention-plan-input.v2"
	PlanSchemaVersion      = "modops.event143-retention-plan.v2"
	AdmissionSchemaVersion = "modops.event143-retention-admission.v1"
	EventNumber            = 143
	ParentEventNumber      = 142
	MaxArtifacts           = 5000
)

const (
	KindModArchive         = "mod_archive"
	KindTranslationPackage = "translation_package"
	KindCompatibilityPatch = "compatibility_patch"
	KindGeneratedOutput    = "generated_output"
	KindProjectEvidence    = "project_evidence"
	KindRollbackMaterial   = "rollback_material"
	KindHistoricalEvidence = "historical_evidence"
)

const (
	InstalledNotInstalled = "not_installed"
	InstalledInactive     = "installed_inactive"
	InstalledActive       = "installed_active"
	InstalledUnknown      = "unknown"
)

const (
	ReplacementNotApplicable = "not_applicable"
	ReplacementFullyReplaced = "fully_replaced"
	ReplacementPartial       = "partial"
	ReplacementUnknown       = "unknown"
)

const (
	DispositionRetainActive          = "RETAIN_ACTIVE"
	DispositionRetainProjectEvidence = "RETAIN_PROJECT_EVIDENCE"
	DispositionRetainRollback        = "RETAIN_ROLLBACK"
	DispositionKeepUntilFreeze       = "KEEP_UNTIL_MODSET_FREEZE"
	DispositionSafeToDelete          = "SAFE_TO_DELETE"
)

const (
	BlockIdentityUnverified      = "identity_unverified"
	BlockInstalledStateUnknown   = "installed_state_unknown"
	BlockReplacementIncomplete   = "replacement_coverage_incomplete"
	BlockRollbackEvidenceMissing = "rollback_evidence_incomplete"
	BlockModsetFreezeMissing     = "modset_freeze_evidence_incomplete"
	BlockSemanticEvidenceTyping  = "semantic_evidence_typing_incomplete"
)

type InputDocument struct {
	SchemaVersion  string     `json:"schema_version"`
	EvaluationUnix int64      `json:"evaluation_unix"`
	Artifacts      []Artifact `json:"artifacts"`
}

type Artifact struct {
	ID                           string `json:"id"`
	Kind                         string `json:"kind"`
	WorkProductID                string `json:"work_product_id,omitempty"`
	SourceIdentitySHA256         string `json:"source_identity_sha256"`
	ContentSHA256                string `json:"content_sha256"`
	SizeBytes                    uint64 `json:"size_bytes"`
	InstalledState               string `json:"installed_state"`
	InstalledStateEvidenceSHA256 string `json:"installed_state_evidence_sha256,omitempty"`
	ReplacementState             string `json:"replacement_state"`
	ReplacementCoverageSHA256    string `json:"replacement_coverage_sha256,omitempty"`
	RollbackEvidenceSHA256       string `json:"rollback_evidence_sha256,omitempty"`
	ModsetFreezeEvidenceSHA256   string `json:"modset_freeze_evidence_sha256,omitempty"`
	ExactIdentityVerified        bool   `json:"exact_identity_verified"`
	InstalledStateVerified       bool   `json:"installed_state_verified"`
	ReplacementCoverageComplete  bool   `json:"replacement_coverage_complete"`
	RollbackEvidenceComplete     bool   `json:"rollback_evidence_complete"`
	ModsetFreezeEvidenceComplete bool   `json:"modset_freeze_evidence_complete"`
	ProjectEvidenceRequired      bool   `json:"project_evidence_required"`
	RollbackMaterialRequired     bool   `json:"rollback_material_required"`
}

type Decision struct {
	ArtifactID                     string   `json:"artifact_id"`
	ArtifactKind                   string   `json:"artifact_kind"`
	WorkProductID                  string   `json:"work_product_id,omitempty"`
	SourceIdentitySHA256           string   `json:"source_identity_sha256"`
	ContentSHA256                  string   `json:"content_sha256"`
	ArtifactInputSHA256            string   `json:"artifact_input_sha256"`
	Disposition                    string   `json:"disposition"`
	Blockers                       []string `json:"blockers"`
	ImmediatePreDeleteRevalidation bool     `json:"immediate_pre_delete_revalidation_required"`
	DeletionAuthorized             bool     `json:"deletion_authorized"`
}

type Counts struct {
	Artifacts             int `json:"artifacts"`
	RetainActive          int `json:"retain_active"`
	RetainProjectEvidence int `json:"retain_project_evidence"`
	RetainRollback        int `json:"retain_rollback"`
	KeepUntilModsetFreeze int `json:"keep_until_modset_freeze"`
	SafeToDelete          int `json:"safe_to_delete"`
}

type SafetyBoundary struct {
	DevelopmentOnly                        bool `json:"development_only"`
	PlanningOnly                           bool `json:"planning_only"`
	DeletionAuthorized                     bool `json:"deletion_authorized"`
	FilesystemWriteAuthorized              bool `json:"filesystem_write_authorized"`
	GameOrMO2ReadAuthorized                bool `json:"game_or_mo2_read_authorized"`
	ProviderCallsAuthorized                bool `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                 bool `json:"network_calls_authorized"`
	ProcessTerminationAuthorized           bool `json:"process_termination_authorized"`
	InstallationAuthorized                 bool `json:"installation_authorized"`
	FormalProfileWriteAuthorized           bool `json:"formal_profile_write_authorized"`
	MODActivationAuthorized                bool `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                bool `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized               bool `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation               bool `json:"cloud_automatic_invocation"`
	SourcePromotionToMainAuthorized        bool `json:"source_promotion_to_main_authorized"`
	PublicSnapshotAuthorized               bool `json:"public_snapshot_authorized"`
}

type Plan struct {
	SchemaVersion                          string         `json:"schema_version"`
	Event                                  int            `json:"event"`
	ParentEvent                            int            `json:"parent_event"`
	EvaluationUnix                         int64          `json:"evaluation_unix"`
	InputSHA256                            string         `json:"input_sha256"`
	Decisions                              []Decision     `json:"decisions"`
	Counts                                 Counts         `json:"counts"`
	CompleteArtifactAccounting             bool           `json:"complete_artifact_accounting"`
	ImmediatePreDeleteRevalidationRequired bool           `json:"immediate_pre_delete_revalidation_required"`
	DeletionExecutorIncluded               bool           `json:"deletion_executor_included"`
	Safety                                 SafetyBoundary `json:"safety"`
	PlanSHA256                             string         `json:"plan_sha256"`
}

type Admission struct {
	SchemaVersion                          string         `json:"schema_version"`
	Event                                  int            `json:"event"`
	ParentEvent                            int            `json:"parent_event"`
	RetentionInputDocumentSHA256           string         `json:"retention_input_document_sha256"`
	Event134InputDocumentSHA256            string         `json:"event134_input_document_sha256"`
	Event134IndexSHA256                    string         `json:"event134_index_sha256"`
	Event134HandoffSHA256                  string         `json:"event134_handoff_sha256"`
	Plan                                   Plan           `json:"plan"`
	ExactUpstreamArchiveEvidenceBinding    bool           `json:"exact_upstream_archive_evidence_binding"`
	UpstreamEvidenceSubjectBindingVerified bool           `json:"upstream_evidence_subject_binding_verified"`
	CallerExactIdentityClaimAuthoritative  bool           `json:"caller_exact_identity_claim_authoritative"`
	SemanticEvidenceTypingComplete         bool           `json:"semantic_evidence_typing_complete"`
	StrictAdmissionSafeToDeleteEnabled     bool           `json:"strict_admission_safe_to_delete_enabled"`
	StrictRawJSONCLIAdmission              bool           `json:"strict_raw_json_cli_admission"`
	Safety                                 SafetyBoundary `json:"safety"`
	AdmissionSHA256                        string         `json:"admission_sha256"`
}
