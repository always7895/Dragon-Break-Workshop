package localizationcoverage

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/e2equalification"
)

const SelectionTrustedProgressiveQALocalizationCompletenessBlockadeSchemaVersion = "modops.post-event181-localization-completeness-selection-trusted-progressive-qa-blockade.v1"

const SelectionTrustedProgressiveQALocalizationCompletenessBlockadeReason = "NO_EXPLICIT_LOCALIZATION_POLICY_OR_INVENTORY_OR_COVERAGE_OR_REAL_WINDOWS_OR_SEMANTIC_QA_EVIDENCE_AND_NO_LOCALIZATION_COMPLETENESS_OR_OUTPUT_AUTHORITY"

type SelectionTrustedProgressiveQALocalizationCompletenessBlockadeInputs struct {
	ProgressiveQABlockade e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade
}

type SelectionTrustedProgressiveQALocalizationCompletenessBlockade struct {
	SchemaVersion                                               string
	ProgressiveQABlockadeSHA256                                 string
	ManifestEvaluationUnix                                      int64
	LinkResolutionEvaluationUnix                                int64
	DevelopmentOnly                                             bool
	PlanningOnly                                                bool
	ReadOnly                                                    bool
	Blocked                                                     bool
	BlockReason                                                 string
	HistoricalLocalizationCoverageValidatorInvocationAuthorized bool
	LocalizationPolicyIngestionAuthorized                       bool
	LocalizationSourceInventoryIngestionAuthorized              bool
	LocalizationCoverageManifestIngestionAuthorized             bool
	RealWindowsInventoryEvidenceIngestionAuthorized             bool
	LocalizationInventoryConstructionAuthorized                 bool
	LocalizationCoverageEvaluationAuthorized                    bool
	LocalizationIDCanonicalizationAuthorized                    bool
	LocalizationCaseFoldUniquenessDecisionAuthorized            bool
	TranslationCompletenessClaimAuthorized                      bool
	PlayerVisibleEnglishFallbackAuthorized                      bool
	SimplifiedChineseTargetAuthorized                           bool
	UnreviewedMachineTranslationAuthorized                      bool
	ApprovedPreserveAdmissionAuthorized                         bool
	SemanticQAClaimAuthorized                                   bool
	EncodingGlyphValidationClaimAuthorized                      bool
	UIOverflowTruncationReviewClaimAuthorized                   bool
	TaiwanTerminologyReviewClaimAuthorized                      bool
	EnglishRemainderPassAuthorized                              bool
	SimplifiedChineseRemainderPassAuthorized                    bool
	FullLocalizationCompletionClaimAuthorized                   bool
	LocalizationOutputWriteAuthorized                           bool
	GameLanguageSettingMutationAuthorized                       bool
	FilesystemReadsAuthorized                                   bool
	FilesystemWritesAuthorized                                  bool
	ProviderCallsAuthorized                                     bool
	NetworkCallsAuthorized                                      bool
	GameOrMO2AccessAuthorized                                   bool
	GameOrMO2ExecutionAuthorized                                bool
	SKSELaunchAuthorized                                        bool
	RuntimeActionAuthorized                                     bool
	RuntimeCaptureAuthorized                                    bool
	RuntimeInputAuthorized                                      bool
	RuntimeLaunchAuthorized                                     bool
	RuntimeOperationalExecutionAuthorized                       bool
	FilesystemMutationAuthorized                                bool
	ConfigOrDriverWriteAuthorized                               bool
	SaveOrCosaveWriteAuthorized                                 bool
	InstallationAuthorized                                      bool
	ModActivationAuthorized                                     bool
	AutomaticModDeletionAuthorized                              bool
	LOOTApplyAuthorized                                         bool
	LoadOrderApplyAuthorized                                    bool
	FormalProfileWriteAuthorized                                bool
	OperationalCapacityConsumptionAuthorized                    bool
	ProcessTerminationAuthorized                                bool
	ShaderOrPostprocessInjectionAuthorized                      bool
	CloudAutomaticInvocationAuthorized                          bool
	PublicSnapshotAuthorized                                    bool
	PublicUploadAuthorized                                      bool
	Event182Authorized                                          bool
	ExecutionAuthorityGranted                                   bool
	CaptureAuthorityGranted                                     bool
	MutationAuthorityGranted                                    bool
	ProductionMergeAuthorized                                   bool
	PublicReleaseAuthorized                                     bool
	SourcePromotionAuthorized                                   bool
	BindingSHA256                                               string
}

func BuildSelectionTrustedProgressiveQALocalizationCompletenessBlockade(inputs SelectionTrustedProgressiveQALocalizationCompletenessBlockadeInputs) (SelectionTrustedProgressiveQALocalizationCompletenessBlockade, error) {
	if err := validateSelectionTrustedProgressiveQAPrerequisite(inputs.ProgressiveQABlockade); err != nil {
		return SelectionTrustedProgressiveQALocalizationCompletenessBlockade{}, fmt.Errorf("selection-trusted progressive-QA prerequisite: %w", err)
	}
	upstream := inputs.ProgressiveQABlockade
	result := SelectionTrustedProgressiveQALocalizationCompletenessBlockade{
		SchemaVersion:                SelectionTrustedProgressiveQALocalizationCompletenessBlockadeSchemaVersion,
		ProgressiveQABlockadeSHA256:  upstream.BindingSHA256,
		ManifestEvaluationUnix:       upstream.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix: upstream.LinkResolutionEvaluationUnix,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  SelectionTrustedProgressiveQALocalizationCompletenessBlockadeReason,
	}
	result.BindingSHA256 = localizationCompletenessBlockadeIdentity(result)
	return result, nil
}

func ValidateSelectionTrustedProgressiveQALocalizationCompletenessBlockade(result SelectionTrustedProgressiveQALocalizationCompletenessBlockade, inputs SelectionTrustedProgressiveQALocalizationCompletenessBlockadeInputs) error {
	expected, err := BuildSelectionTrustedProgressiveQALocalizationCompletenessBlockade(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) ||
		result.SchemaVersion != SelectionTrustedProgressiveQALocalizationCompletenessBlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != localizationCompletenessBlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != SelectionTrustedProgressiveQALocalizationCompletenessBlockadeReason ||
		localizationCompletenessAuthorityOpen(result) {
		return fmt.Errorf("selection-trusted progressive-QA localization-completeness blockade identity or authority drifted")
	}
	return nil
}

func validateSelectionTrustedProgressiveQAPrerequisite(result e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade) error {
	if result.SchemaVersion != e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeSchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != progressiveQABlockadeIdentity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeReason ||
		result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("progressive-QA blockade identity drifted")
	}
	value := reflect.ValueOf(result)
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		switch field.Kind() {
		case reflect.String:
			if strings.HasSuffix(name, "SHA256") && !localizationCompletenessValidUpperHex64(field.String()) {
				return fmt.Errorf("progressive-QA blockade hash drifted: %s", name)
			}
		case reflect.Bool:
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if field.Bool() != want {
				return fmt.Errorf("progressive-QA blockade authority drifted: %s", name)
			}
		}
	}
	return nil
}

func localizationCompletenessAuthorityOpen(result SelectionTrustedProgressiveQALocalizationCompletenessBlockade) bool {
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

func progressiveQABlockadeIdentity(result e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func localizationCompletenessBlockadeIdentity(result SelectionTrustedProgressiveQALocalizationCompletenessBlockade) string {
	result.BindingSHA256 = ""
	raw, err := json.Marshal(result)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func localizationCompletenessValidUpperHex64(value string) bool {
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
