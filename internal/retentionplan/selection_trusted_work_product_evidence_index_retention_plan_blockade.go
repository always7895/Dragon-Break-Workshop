package retentionplan

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/workproductindex"
)

const SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeSchemaVersion = "modops.post-event181-evidence-bound-retention-plan-selection-trusted-work-product-evidence-index-blockade.v1"

const SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeReason = "NO_EXPLICIT_FRESH_RETENTION_INPUT_OR_WORK_PRODUCT_EVIDENCE_INPUT_OR_INDEX_DOCUMENT_INGESTION_OR_STABLE_FILE_READ_OR_INDEX_REBUILD_OR_EXACT_MATCH_OR_ARTIFACT_IDENTITY_OR_SUBJECT_BINDING_OR_SEMANTIC_EVIDENCE_OR_RETENTION_CLASSIFICATION_OR_SAFE_TO_DELETE_OR_PLAN_OR_ADMISSION_BUILD_OR_EMISSION_OR_IDENTITY_CLAIM_AUTHORITY"

type SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeInputs struct {
	WorkProductEvidenceIndexBlockade workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade
}

type SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade struct {
	SchemaVersion                                          string `json:"schema_version"`
	WorkProductEvidenceIndexBlockadeBindingSHA256          string `json:"work_product_evidence_index_blockade_binding_sha256"`
	OperationalControlPlaneKernelBlockadeBindingSHA256     string `json:"operational_control_plane_kernel_blockade_binding_sha256"`
	ManifestEvaluationUnix                                 int64  `json:"manifest_evaluation_unix"`
	LinkResolutionEvaluationUnix                           int64  `json:"link_resolution_evaluation_unix"`
	DevelopmentOnly                                        bool   `json:"development_only"`
	PlanningOnly                                           bool   `json:"planning_only"`
	ReadOnly                                               bool   `json:"read_only"`
	Blocked                                                bool   `json:"blocked"`
	BlockReason                                            string `json:"block_reason"`
	RetentionInputDocumentIngestionAuthorized              bool   `json:"retention_input_document_ingestion_authorized"`
	WorkProductEvidenceInputDocumentIngestionAuthorized    bool   `json:"work_product_evidence_input_document_ingestion_authorized"`
	WorkProductEvidenceIndexDocumentIngestionAuthorized    bool   `json:"work_product_evidence_index_document_ingestion_authorized"`
	StableControlDocumentReadAuthorized                    bool   `json:"stable_control_document_read_authorized"`
	WorkProductEvidenceIndexRebuildAuthorized              bool   `json:"work_product_evidence_index_rebuild_authorized"`
	ExactWorkProductEvidenceIndexMatchValidationAuthorized bool   `json:"exact_work_product_evidence_index_match_validation_authorized"`
	ArtifactIdentityValidationAuthorized                   bool   `json:"artifact_identity_validation_authorized"`
	WorkProductEvidenceBindingValidationAuthorized         bool   `json:"work_product_evidence_binding_validation_authorized"`
	EvidenceSubjectBindingValidationAuthorized             bool   `json:"evidence_subject_binding_validation_authorized"`
	InstalledStateEvidenceValidationAuthorized             bool   `json:"installed_state_evidence_validation_authorized"`
	ReplacementCoverageEvidenceValidationAuthorized        bool   `json:"replacement_coverage_evidence_validation_authorized"`
	RollbackEvidenceValidationAuthorized                   bool   `json:"rollback_evidence_validation_authorized"`
	ModsetFreezeEvidenceValidationAuthorized               bool   `json:"modset_freeze_evidence_validation_authorized"`
	SemanticEvidenceIngestionAuthorized                    bool   `json:"semantic_evidence_ingestion_authorized"`
	SemanticEvidenceTypingAuthorized                       bool   `json:"semantic_evidence_typing_authorized"`
	RetentionClassificationAuthorized                      bool   `json:"retention_classification_authorized"`
	SafeToDeleteClassificationAuthorized                   bool   `json:"safe_to_delete_classification_authorized"`
	ImmediatePreDeleteRevalidationClassificationAuthorized bool   `json:"immediate_pre_delete_revalidation_classification_authorized"`
	CompleteArtifactAccountingAuthorized                   bool   `json:"complete_artifact_accounting_authorized"`
	RetentionCountsCalculationAuthorized                   bool   `json:"retention_counts_calculation_authorized"`
	RetentionPlanBuildAuthorized                           bool   `json:"retention_plan_build_authorized"`
	RetentionPlanDocumentEmissionAuthorized                bool   `json:"retention_plan_document_emission_authorized"`
	RetentionPlanIdentityClaimAuthorized                   bool   `json:"retention_plan_identity_claim_authorized"`
	RetentionAdmissionBuildAuthorized                      bool   `json:"retention_admission_build_authorized"`
	RetentionAdmissionDocumentEmissionAuthorized           bool   `json:"retention_admission_document_emission_authorized"`
	RetentionAdmissionIdentityClaimAuthorized              bool   `json:"retention_admission_identity_claim_authorized"`
	DeletionAuthorized                                     bool   `json:"deletion_authorized"`
	FilesystemReadsAuthorized                              bool   `json:"filesystem_reads_authorized"`
	FilesystemWritesAuthorized                             bool   `json:"filesystem_writes_authorized"`
	ProviderCallsAuthorized                                bool   `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                                 bool   `json:"network_calls_authorized"`
	GameOrMO2AccessAuthorized                              bool   `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized                           bool   `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                                   bool   `json:"skse_launch_authorized"`
	RuntimeActionAuthorized                                bool   `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                               bool   `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                                 bool   `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                                bool   `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized                  bool   `json:"runtime_operational_execution_authorized"`
	FilesystemMutationAuthorized                           bool   `json:"filesystem_mutation_authorized"`
	ConfigOrDriverWriteAuthorized                          bool   `json:"config_or_driver_write_authorized"`
	SaveOrCosaveWriteAuthorized                            bool   `json:"save_or_cosave_write_authorized"`
	InstallationAuthorized                                 bool   `json:"installation_authorized"`
	ModActivationAuthorized                                bool   `json:"mod_activation_authorized"`
	AutomaticModDeletionAuthorized                         bool   `json:"automatic_mod_deletion_authorized"`
	LOOTApplyAuthorized                                    bool   `json:"loot_apply_authorized"`
	LoadOrderApplyAuthorized                               bool   `json:"load_order_apply_authorized"`
	FormalProfileWriteAuthorized                           bool   `json:"formal_profile_write_authorized"`
	OperationalCapacityConsumptionAuthorized               bool   `json:"operational_capacity_consumption_authorized"`
	ProcessTerminationAuthorized                           bool   `json:"process_termination_authorized"`
	ShaderOrPostprocessInjectionAuthorized                 bool   `json:"shader_or_postprocess_injection_authorized"`
	CloudAutomaticInvocationAuthorized                     bool   `json:"cloud_automatic_invocation_authorized"`
	Event182Authorized                                     bool   `json:"event182_authorized"`
	ProductionMergeAuthorized                              bool   `json:"production_merge_authorized"`
	PublicReleaseAuthorized                                bool   `json:"public_release_authorized"`
	SourcePromotionAuthorized                              bool   `json:"source_promotion_authorized"`
	BindingSHA256                                          string `json:"binding_sha256"`
}

func BuildSelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade(inputs SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeInputs) (SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade, error) {
	if err := validateSelectionTrustedWorkProductEvidenceIndexBlockadePrerequisite(inputs.WorkProductEvidenceIndexBlockade); err != nil {
		return SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade{}, fmt.Errorf("selection-trusted work-product-evidence-index blockade prerequisite: %w", err)
	}
	upstream := inputs.WorkProductEvidenceIndexBlockade
	result := SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade{
		SchemaVersion: SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeSchemaVersion,
		WorkProductEvidenceIndexBlockadeBindingSHA256:      upstream.BindingSHA256,
		OperationalControlPlaneKernelBlockadeBindingSHA256: upstream.OperationalControlPlaneKernelBlockadeBindingSHA256,
		ManifestEvaluationUnix:                             upstream.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:                       upstream.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                                    true,
		PlanningOnly:                                       true,
		ReadOnly:                                           true,
		Blocked:                                            true,
		BlockReason:                                        SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeReason,
	}
	result.BindingSHA256 = selectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade(result SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade, inputs SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeInputs) error {
	expected, err := BuildSelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != selectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeReason ||
		selectionTrustedWorkProductEvidenceIndexRetentionPlanAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted work-product-evidence-index retention-plan blockade identity or authority drifted")
	}
	return nil
}

func validateSelectionTrustedWorkProductEvidenceIndexBlockadePrerequisite(result workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade) error {
	if result.SchemaVersion != workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeSchemaVersion ||
		result.BindingSHA256 == "" ||
		result.BindingSHA256 != retentionPlanWorkProductEvidenceIndexPrerequisiteIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockadeReason ||
		result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("work-product-evidence-index blockade identity drifted")
	}
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		switch field.Kind() {
		case reflect.String:
			if strings.HasSuffix(name, "SHA256") && !selectionTrustedWorkProductEvidenceIndexRetentionPlanValidUpperHex64(field.String()) {
				return fmt.Errorf("work-product-evidence-index blockade hash drifted: %s", name)
			}
		case reflect.Bool:
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if field.Bool() != want {
				return fmt.Errorf("work-product-evidence-index blockade authority drifted: %s", name)
			}
		}
	}
	return nil
}

func selectionTrustedWorkProductEvidenceIndexRetentionPlanAuthorityOpen(result SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade) bool {
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() != reflect.Bool {
			continue
		}
		name := typeOf.Field(index).Name
		if name != "DevelopmentOnly" && name != "PlanningOnly" && name != "ReadOnly" && name != "Blocked" && value.Field(index).Bool() {
			return true
		}
	}
	return false
}

func retentionPlanWorkProductEvidenceIndexPrerequisiteIdentity(result workproductindex.SelectionTrustedOperationalControlPlaneKernelWorkProductEvidenceIndexBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedWorkProductEvidenceIndexRetentionPlanBlockadeIdentity(result SelectionTrustedWorkProductEvidenceIndexRetentionPlanBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func selectionTrustedWorkProductEvidenceIndexRetentionPlanValidUpperHex64(value string) bool {
	if len(value) != 64 {
		return false
	}
	for _, character := range value {
		if !((character >= '0' && character <= '9') || (character >= 'A' && character <= 'F')) {
			return false
		}
	}
	return true
}
