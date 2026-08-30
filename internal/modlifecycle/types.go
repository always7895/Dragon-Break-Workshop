package modlifecycle

const (
	InputSchemaVersion    = "modops.mod-lifecycle-replacement-input.v1"
	DecisionSchemaVersion = "modops.mod-lifecycle-replacement-decision.v1"

	maxIdentityLength = 128
	maxListEntries    = 4096
)

const (
	RelationshipUpdateInPlace        = "UPDATE_IN_PLACE"
	RelationshipSupersedesVersion    = "SUPERSEDES_VERSION"
	RelationshipDirectSuccessor      = "DIRECT_SUCCESSOR"
	RelationshipMaintainedFork       = "MAINTAINED_FORK"
	RelationshipFullRewrite          = "FULL_REWRITE"
	RelationshipPartialReplacement   = "PARTIAL_REPLACEMENT"
	RelationshipCompatibilityReplace = "COMPATIBILITY_REPLACEMENT"
	RelationshipOptionalAlternative  = "OPTIONAL_ALTERNATIVE"
	RelationshipPatchOnly            = "PATCH_ONLY"
	RelationshipTranslationOverlay   = "TRANSLATION_OVERLAY"
	RelationshipRequiredLegacyBase   = "REQUIRED_LEGACY_BASE"
	RelationshipByteIdenticalRepack  = "BYTE_IDENTICAL_REPACK"
	RelationshipUnknownAmbiguous     = "UNKNOWN_OR_AMBIGUOUS"
)

const (
	DecisionKeepCurrent                   = "KEEP_CURRENT"
	DecisionUpdateCurrent                 = "UPDATE_CURRENT"
	DecisionReplaceFull                   = "REPLACE_FULL"
	DecisionReplacePartialWithCompanions  = "REPLACE_PARTIAL_WITH_COMPANIONS"
	DecisionRetainRequiredLegacy          = "RETAIN_REQUIRED_LEGACY"
	DecisionRetainUntilMigrationValidated = "RETAIN_UNTIL_MIGRATION_VALIDATED"
	DecisionDeprecateAfterCanaryPass      = "DEPRECATE_AFTER_CANARY_PASS"
	DecisionCleanupCandidateAfterFreeze   = "CLEANUP_CANDIDATE_AFTER_FREEZE"
	DecisionBlockReplacementAmbiguous     = "BLOCK_REPLACEMENT_AMBIGUOUS"
	DecisionBlockReplacementSaveRisk      = "BLOCK_REPLACEMENT_SAVE_RISK"
)

type ModState struct {
	ID                       string   `json:"id"`
	LineageID                string   `json:"lineage_id"`
	Version                  string   `json:"version"`
	Provider                 string   `json:"provider"`
	ProviderModID            string   `json:"provider_mod_id"`
	ProviderFileID           string   `json:"provider_file_id"`
	ArchiveSHA256            string   `json:"archive_sha256"`
	ContentSHA256            string   `json:"content_sha256"`
	RuntimeKey               string   `json:"runtime_key"`
	SKSEKey                  string   `json:"skse_key,omitempty"`
	ABIKey                   string   `json:"abi_key,omitempty"`
	MaintenanceState         string   `json:"maintenance_state"`
	MaintenanceEvidence      string   `json:"maintenance_evidence_sha256"`
	MaintenanceObservedAtUTC string   `json:"maintenance_observed_at_utc"`
	Features                 []string `json:"features"`
	Dependencies             []string `json:"dependencies,omitempty"`
	Patches                  []string `json:"patches,omitempty"`
	Translations             []string `json:"translations,omitempty"`
	GeneratedOutputs         []string `json:"generated_outputs,omitempty"`
	MCMKeys                  []string `json:"mcm_keys,omitempty"`
	SaveDataKinds            []string `json:"save_data_kinds,omitempty"`
}

type CompanionFeatureCoverage struct {
	Feature     string `json:"feature"`
	CompanionID string `json:"companion_id"`
}

type MigrationEvidence struct {
	ReviewSHA256                  string                     `json:"review_sha256"`
	LineageEvidenceSHA256         string                     `json:"lineage_evidence_sha256,omitempty"`
	VersionEvidenceSHA256         string                     `json:"version_evidence_sha256,omitempty"`
	CompatibilityEvidenceSHA256   string                     `json:"compatibility_evidence_sha256,omitempty"`
	CandidateVersionVerifiedNewer bool                       `json:"candidate_version_verified_newer"`
	MaintenanceEvidenceCurrent    bool                       `json:"maintenance_evidence_current"`
	ReviewedRemovedFeatures       []string                   `json:"reviewed_removed_features,omitempty"`
	CompanionIDs                  []string                   `json:"companion_ids,omitempty"`
	CompanionFeatureCoverage      []CompanionFeatureCoverage `json:"companion_feature_coverage,omitempty"`
	CompanionCoverageComplete     bool                       `json:"companion_coverage_complete"`
	DependencyClosureComplete     bool                       `json:"dependency_closure_complete"`
	PatchCoverageComplete         bool                       `json:"patch_coverage_complete"`
	TranslationCoverageComplete   bool                       `json:"translation_coverage_complete"`
	GeneratedOutputsRegenerated   bool                       `json:"generated_outputs_regenerated"`
	MCMMigrationComplete          bool                       `json:"mcm_migration_complete"`
	RuntimeCompatibilityComplete  bool                       `json:"runtime_compatibility_complete"`
	RollbackPlanComplete          bool                       `json:"rollback_plan_complete"`
	SaveCompatibility             string                     `json:"save_compatibility"`
	CanaryQualified               bool                       `json:"canary_qualified"`
	CanaryEvidenceSHA256          string                     `json:"canary_evidence_sha256,omitempty"`
	RollbackQualified             bool                       `json:"rollback_qualified"`
	RollbackEvidenceSHA256        string                     `json:"rollback_evidence_sha256,omitempty"`
	ModsetFreezeQualified         bool                       `json:"modset_freeze_qualified"`
	ModsetFreezeEvidenceSHA256    string                     `json:"modset_freeze_evidence_sha256,omitempty"`
	CleanupEvidenceComplete       bool                       `json:"cleanup_evidence_complete"`
	CleanupEvidenceSHA256         string                     `json:"cleanup_evidence_sha256,omitempty"`
}

type Input struct {
	SchemaVersion string            `json:"schema_version"`
	Current       ModState          `json:"current"`
	Candidate     ModState          `json:"candidate"`
	Relationship  string            `json:"relationship"`
	Migration     MigrationEvidence `json:"migration"`
}

type Decision struct {
	SchemaVersion             string   `json:"schema_version"`
	State                     string   `json:"state"`
	Relationship              string   `json:"relationship"`
	MissingFeatures           []string `json:"missing_features,omitempty"`
	ReviewedRemovedFeatures   []string `json:"reviewed_removed_features,omitempty"`
	CompanionIDs              []string `json:"companion_ids,omitempty"`
	CurrentContentSHA256      string   `json:"current_content_sha256"`
	CandidateContentSHA256    string   `json:"candidate_content_sha256"`
	InputSHA256               string   `json:"input_sha256"`
	DecisionSHA256            string   `json:"decision_sha256"`
	ExecutionAuthorized       bool     `json:"execution_authorized"`
	DeletionAuthorized        bool     `json:"deletion_authorized"`
	ModActivationAuthorized   bool     `json:"mod_activation_authorized"`
	LoadOrderApplyAuthorized  bool     `json:"load_order_apply_authorized"`
	FormalProfileWriteAllowed bool     `json:"formal_profile_write_authorized"`
}
