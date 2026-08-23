package capabilityattestation

const (
	InputSchemaVersion         = "modops.event135-capability-attestation-input.v1"
	OutputSchemaVersion        = "modops.event135-capability-attestation.v1"
	Event134IndexSchema        = "modops.event134-work-product-evidence-index.v1"
	StatusVerifiedPresent      = "verified_present"
	ArchitectureX8664          = "x86_64"
	ArchitectureNotApplicable = "not_applicable"
)

const (
	KindGameRuntime    = "game_runtime"
	KindSKSERuntime    = "skse_runtime"
	KindAddressLibrary = "address_library"
	KindNativePlugin   = "native_plugin"
	KindTool           = "tool"
)

const (
	RuntimeSE15    = "se_1_5"
	RuntimeAE16    = "ae_1_6"
	RuntimeVR      = "vr"
	RuntimeTooling = "tooling"
	RuntimeAny     = "any"
)

type Event134IndexDocument struct {
	SchemaVersion              string                   `json:"schema_version"`
	Event                      int                      `json:"event"`
	ParentEvent                int                      `json:"parent_event"`
	InputDocumentSHA256        string                   `json:"input_document_sha256"`
	WorkProducts               []Event134WorkProduct    `json:"work_products"`
	Evidence                   []Event134EvidenceRecord `json:"evidence"`
	Counts                     Event134Counts           `json:"counts"`
	HotEvidenceManifestSHA256  string                   `json:"hot_evidence_manifest_sha256"`
	ColdEvidenceManifestSHA256 string                   `json:"cold_evidence_manifest_sha256"`
	HandoffSHA256              string                   `json:"handoff_sha256"`
	Safety                     Event134SafetyBoundary   `json:"safety"`
	IndexSHA256                string                   `json:"index_sha256"`
}

type Event134WorkProduct struct {
	ID                   string   `json:"id"`
	Kind                 string   `json:"kind"`
	SourceIdentitySHA256 string   `json:"source_identity_sha256"`
	ContentSHA256        string   `json:"content_sha256"`
	SizeBytes            uint64   `json:"size_bytes"`
	Status               string   `json:"status"`
	EvidenceRefs         []string `json:"evidence_refs"`
	DirtyScopes          []string `json:"dirty_scopes"`
}

type Event134EvidenceRecord struct {
	ID                        string `json:"id"`
	SubjectWorkProductID      string `json:"subject_work_product_id"`
	SubjectContentSHA256      string `json:"subject_content_sha256"`
	Tier                      string `json:"tier"`
	ContentSHA256             string `json:"content_sha256"`
	SizeBytes                 uint64 `json:"size_bytes"`
	RetentionClass            string `json:"retention_class"`
	SummarySHA256             string `json:"summary_sha256,omitempty"`
	Restorable                bool   `json:"restorable"`
	RestoreVerificationSHA256 string `json:"restore_verification_sha256,omitempty"`
}

type Event134Counts struct {
	WorkProducts       int    `json:"work_products"`
	VerifiedPresent    int    `json:"verified_present"`
	VerifyRequired     int    `json:"verify_required"`
	Unmapped           int    `json:"unmapped"`
	EvidenceRecords    int    `json:"evidence_records"`
	HotEvidence        int    `json:"hot_evidence"`
	ColdEvidence       int    `json:"cold_evidence"`
	ReferencedEvidence int    `json:"referenced_evidence"`
	WorkProductBytes   uint64 `json:"work_product_bytes"`
	EvidenceBytes      uint64 `json:"evidence_bytes"`
}

type Event134SafetyBoundary struct {
	DevelopmentOnly                         bool `json:"development_only"`
	ExactIdentityRequired                   bool `json:"exact_identity_required"`
	HotColdEvidenceSeparated                bool `json:"hot_cold_evidence_separated"`
	ColdEvidenceRestoreVerificationRequired bool `json:"cold_evidence_restore_verification_required"`
	ContentAddressedEvidenceRequired        bool `json:"content_addressed_evidence_required"`
	DeterministicHandoff                    bool `json:"deterministic_handoff"`
	RawEvidenceContentSerialized            bool `json:"raw_evidence_content_serialized"`
	LocalAbsolutePathSerialized             bool `json:"local_absolute_path_serialized"`
	FilesystemReadAuthorized                bool `json:"filesystem_read_authorized"`
	FilesystemWriteAuthorized               bool `json:"filesystem_write_authorized"`
	ProviderCallsAuthorized                 bool `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                  bool `json:"network_calls_authorized"`
	InstallationAuthorized                  bool `json:"installation_authorized"`
	FormalProfileWriteAuthorized            bool `json:"formal_profile_write_authorized"`
	MODActivationAuthorized                 bool `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                 bool `json:"loot_execution_authorized"`
	LoadOrderPlanningAuthorized             bool `json:"load_order_planning_authorized"`
	LoadOrderApplyAuthorized                bool `json:"load_order_apply_authorized"`
	RuntimeSupervisorIntegrationAuthorized  bool `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocation                bool `json:"cloud_automatic_invocation"`
	SourcePromotionToMainAuthorized         bool `json:"source_promotion_to_main_authorized"`
}

type InputDocument struct {
	SchemaVersion string        `json:"schema_version"`
	Observations  []Observation `json:"observations"`
	Requirements  []Requirement `json:"requirements"`
}

type Observation struct {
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

type Requirement struct {
	ID        string              `json:"id"`
	DependsOn []string            `json:"depends_on"`
	Clauses   []RequirementClause `json:"clauses"`
}

type RequirementClause struct {
	ID             string `json:"id"`
	ProviderKind   string `json:"provider_kind"`
	Capability     string `json:"capability"`
	ExactVersion   string `json:"exact_version,omitempty"`
	MinVersion     string `json:"min_version,omitempty"`
	MaxVersion     string `json:"max_version,omitempty"`
	Architecture   string `json:"architecture,omitempty"`
	RuntimeChannel string `json:"runtime_channel,omitempty"`
	ABIKey         string `json:"abi_key,omitempty"`
}

type OutputDocument struct {
	SchemaVersion                string                `json:"schema_version"`
	Event                        int                   `json:"event"`
	ParentEvent                  int                   `json:"parent_event"`
	SourceEvent134DocumentSHA256 string                `json:"source_event134_document_sha256"`
	SourceEvent134IndexSHA256    string                `json:"source_event134_index_sha256"`
	InputDocumentSHA256          string                `json:"input_document_sha256"`
	Observations                 []AttestedObservation `json:"observations"`
	Requirements                 []RequirementResult   `json:"requirements"`
	Counts                       Counts                `json:"counts"`
	CompatibilityAdmissible      bool                  `json:"compatibility_admissible"`
	Safety                       SafetyBoundary        `json:"safety"`
	AttestationSHA256            string                `json:"attestation_sha256"`
}

type AttestedObservation struct {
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

type RequirementResult struct {
	ID                    string    `json:"id"`
	DependsOn             []string  `json:"depends_on"`
	Satisfied             bool      `json:"satisfied"`
	MatchedObservationIDs []string  `json:"matched_observation_ids"`
	Blockers              []Blocker `json:"blockers"`
}

type Blocker struct {
	RequirementID string `json:"requirement_id"`
	ClauseID      string `json:"clause_id,omitempty"`
	DependencyID  string `json:"dependency_id,omitempty"`
	Code          string `json:"code"`
}

type Counts struct {
	Observations          int `json:"observations"`
	Requirements          int `json:"requirements"`
	SatisfiedRequirements int `json:"satisfied_requirements"`
	BlockedRequirements   int `json:"blocked_requirements"`
	Blockers              int `json:"blockers"`
}

type SafetyBoundary struct {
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
