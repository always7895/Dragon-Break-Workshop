package workproductindex

const (
	InputSchemaVersion = "modops.event134-work-product-evidence-input.v1"
	IndexSchemaVersion = "modops.event134-work-product-evidence-index.v1"
)

const (
	StatusVerifiedPresent = "verified_present"
	StatusVerifyRequired  = "verify_required"
	StatusUnmapped        = "unmapped"
)

const (
	EvidenceTierHot  = "hot"
	EvidenceTierCold = "cold"
)

const (
	RetentionActive  = "active"
	RetentionRecent  = "recent"
	RetentionArchive = "archive"
)

type InputDocument struct {
	SchemaVersion string           `json:"schema_version"`
	WorkProducts  []WorkProduct    `json:"work_products"`
	Evidence      []EvidenceRecord `json:"evidence"`
}

type WorkProduct struct {
	ID                   string   `json:"id"`
	Kind                 string   `json:"kind"`
	SourceIdentitySHA256 string   `json:"source_identity_sha256"`
	ContentSHA256        string   `json:"content_sha256"`
	SizeBytes            uint64   `json:"size_bytes"`
	Status               string   `json:"status"`
	EvidenceRefs         []string `json:"evidence_refs"`
	DirtyScopes          []string `json:"dirty_scopes"`
}

type EvidenceRecord struct {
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

type Options struct {
	MaxWorkProducts    int
	MaxEvidenceRecords int
	MaxEvidenceRefs    int
	MaxDirtyScopes     int
	MaxSingleBytes     uint64
	MaxAggregateBytes  uint64
}

type IndexDocument struct {
	SchemaVersion              string                  `json:"schema_version"`
	Event                      int                     `json:"event"`
	ParentEvent                int                     `json:"parent_event"`
	InputDocumentSHA256        string                  `json:"input_document_sha256"`
	WorkProducts               []IndexedWorkProduct    `json:"work_products"`
	Evidence                   []IndexedEvidenceRecord `json:"evidence"`
	Counts                     IndexCounts             `json:"counts"`
	HotEvidenceManifestSHA256  string                  `json:"hot_evidence_manifest_sha256"`
	ColdEvidenceManifestSHA256 string                  `json:"cold_evidence_manifest_sha256"`
	HandoffSHA256              string                  `json:"handoff_sha256"`
	Safety                     SafetyBoundary          `json:"safety"`
	IndexSHA256                string                  `json:"index_sha256"`
}

type IndexedWorkProduct struct {
	ID                   string   `json:"id"`
	Kind                 string   `json:"kind"`
	SourceIdentitySHA256 string   `json:"source_identity_sha256"`
	ContentSHA256        string   `json:"content_sha256"`
	SizeBytes            uint64   `json:"size_bytes"`
	Status               string   `json:"status"`
	EvidenceRefs         []string `json:"evidence_refs"`
	DirtyScopes          []string `json:"dirty_scopes"`
}

type IndexedEvidenceRecord struct {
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

type IndexCounts struct {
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

type SafetyBoundary struct {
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
