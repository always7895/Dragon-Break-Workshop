package durablepassinvalidation

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/localizationcoverage"
)

const SchemaVersion = "modops.post-event181-durable-pass-invalidation-selection-trusted-localization-completeness-blockade.v1"
const BlockReason = "NO_EXPLICIT_INVALIDATION_POLICY_OR_TRIGGER_OR_DEPENDENCY_FANOUT_OR_REVOCATION_EVIDENCE_AND_NO_DURABLE_PASS_INVALIDATION_OR_REPLACEMENT_AUTHORITY"
const HistoricalDurablePASSAdmissionReceiptSHA256 = "AA85A36771426A513EB8C3F0872E40C09E48B2F5DC5802A34CD857C242F0E0C4"

type Inputs struct {
	LocalizationCompletenessBlockade localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockade
}

type Blockade struct {
	SchemaVersion                                      string
	LocalizationCompletenessBlockadeSHA256             string
	ProgressiveQABlockadeSHA256                        string
	HistoricalDurablePASSAdmissionReceiptSHA256        string
	ManifestEvaluationUnix                             int64
	LinkResolutionEvaluationUnix                       int64
	DevelopmentOnly                                    bool
	PlanningOnly                                       bool
	ReadOnly                                           bool
	Blocked                                            bool
	BlockReason                                        string
	HistoricalDurablePASSEvaluatorInvocationAuthorized bool
	InvalidationPolicyConstructionAuthorized           bool
	InvalidationTriggerIngestionAuthorized             bool
	DependencyFanoutConstructionAuthorized             bool
	SourceIdentityChangeEvaluationAuthorized           bool
	ToolIdentityChangeEvaluationAuthorized             bool
	RuntimeIdentityChangeEvaluationAuthorized          bool
	ConfigIdentityChangeEvaluationAuthorized           bool
	OutputIdentityChangeEvaluationAuthorized           bool
	ReuseExpiryEvaluationAuthorized                    bool
	EvidenceRevocationEvaluationAuthorized             bool
	RuntimeFailureEvaluationAuthorized                 bool
	LocalizationDriftEvaluationAuthorized              bool
	TransitiveInvalidationPropagationAuthorized        bool
	PartialLaneReuseDecisionAuthorized                 bool
	NextLaneEscalationDecisionAuthorized               bool
	DurablePASSRetirementAuthorized                    bool
	ReplacementPASSAdmissionAuthorized                 bool
	DurablePASSInvalidationDecisionAuthorized          bool
	DurablePASSStateMutationAuthorized                 bool
	ProgressiveQAEvaluationAuthorized                  bool
	DurablePASSAdmissionAuthorized                     bool
	EvidenceIngestionAuthorized                        bool
	FilesystemReadsAuthorized                          bool
	FilesystemWritesAuthorized                         bool
	ProviderCallsAuthorized                            bool
	NetworkCallsAuthorized                             bool
	GameOrMO2AccessAuthorized                          bool
	GameOrMO2ExecutionAuthorized                       bool
	SKSELaunchAuthorized                               bool
	RuntimeActionAuthorized                            bool
	RuntimeCaptureAuthorized                           bool
	RuntimeInputAuthorized                             bool
	RuntimeLaunchAuthorized                            bool
	RuntimeOperationalExecutionAuthorized              bool
	FilesystemMutationAuthorized                       bool
	ConfigOrDriverWriteAuthorized                      bool
	SaveOrCosaveWriteAuthorized                        bool
	InstallationAuthorized                             bool
	ModActivationAuthorized                            bool
	AutomaticModDeletionAuthorized                     bool
	LOOTApplyAuthorized                                bool
	LoadOrderApplyAuthorized                           bool
	FormalProfileWriteAuthorized                       bool
	OperationalCapacityConsumptionAuthorized           bool
	ProcessTerminationAuthorized                       bool
	ShaderOrPostprocessInjectionAuthorized             bool
	CloudAutomaticInvocationAuthorized                 bool
	PublicSnapshotAuthorized                           bool
	PublicUploadAuthorized                             bool
	Event182Authorized                                 bool
	ExecutionAuthorityGranted                          bool
	CaptureAuthorityGranted                            bool
	MutationAuthorityGranted                           bool
	ProductionMergeAuthorized                          bool
	PublicReleaseAuthorized                            bool
	SourcePromotionAuthorized                          bool
	BindingSHA256                                      string
}

func Build(inputs Inputs) (Blockade, error) {
	if err := validatePrerequisite(inputs.LocalizationCompletenessBlockade); err != nil {
		return Blockade{}, fmt.Errorf("selection-trusted localization-completeness prerequisite: %w", err)
	}
	upstream := inputs.LocalizationCompletenessBlockade
	result := Blockade{SchemaVersion: SchemaVersion, LocalizationCompletenessBlockadeSHA256: upstream.BindingSHA256, ProgressiveQABlockadeSHA256: upstream.ProgressiveQABlockadeSHA256, HistoricalDurablePASSAdmissionReceiptSHA256: HistoricalDurablePASSAdmissionReceiptSHA256, ManifestEvaluationUnix: upstream.ManifestEvaluationUnix, LinkResolutionEvaluationUnix: upstream.LinkResolutionEvaluationUnix, DevelopmentOnly: true, PlanningOnly: true, ReadOnly: true, Blocked: true, BlockReason: BlockReason}
	result.BindingSHA256 = identity(result)
	return result, nil
}

func Validate(result Blockade, inputs Inputs) error {
	expected, err := Build(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) || result.SchemaVersion != SchemaVersion || result.HistoricalDurablePASSAdmissionReceiptSHA256 != HistoricalDurablePASSAdmissionReceiptSHA256 || result.BindingSHA256 == "" || result.BindingSHA256 != identity(result) || !result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked || result.BlockReason != BlockReason || authorityOpen(result) {
		return fmt.Errorf("durable-PASS-invalidation blockade identity or authority drifted")
	}
	return nil
}

func validatePrerequisite(result localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockade) error {
	if result.SchemaVersion != localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockadeSchemaVersion || result.BindingSHA256 == "" || result.BindingSHA256 != upstreamIdentity(result) || !result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked || result.BlockReason != localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockadeReason || result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("localization-completeness blockade identity drifted")
	}
	v := reflect.ValueOf(result)
	t := v.Type()
	for i := 0; i < v.NumField(); i++ {
		f, name := v.Field(i), t.Field(i).Name
		if f.Kind() == reflect.String && strings.HasSuffix(name, "SHA256") && !validUpperHex64(f.String()) {
			return fmt.Errorf("localization-completeness hash drifted: %s", name)
		}
		if f.Kind() == reflect.Bool {
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if f.Bool() != want {
				return fmt.Errorf("localization-completeness authority drifted: %s", name)
			}
		}
	}
	return nil
}

func authorityOpen(result Blockade) bool {
	v, t := reflect.ValueOf(result), reflect.TypeOf(result)
	for i := 0; i < v.NumField(); i++ {
		name := t.Field(i).Name
		if v.Field(i).Kind() == reflect.Bool && name != "DevelopmentOnly" && name != "PlanningOnly" && name != "ReadOnly" && name != "Blocked" && v.Field(i).Bool() {
			return true
		}
	}
	return false
}

func upstreamIdentity(result localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockade) string {
	result.BindingSHA256 = ""
	raw, _ := json.Marshal(result)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func identity(result Blockade) string {
	result.BindingSHA256 = ""
	raw, _ := json.Marshal(result)
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}

func validUpperHex64(value string) bool {
	if len(value) != 64 {
		return false
	}
	for _, c := range value {
		if !((c >= '0' && c <= '9') || (c >= 'A' && c <= 'F')) {
			return false
		}
	}
	return true
}
