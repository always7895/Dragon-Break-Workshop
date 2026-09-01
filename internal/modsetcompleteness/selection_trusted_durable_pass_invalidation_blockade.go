package modsetcompleteness

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"strings"

	"skyrimmodops/supervisor/internal/durablepassinvalidation"
)

const SchemaVersion = "modops.post-event181-modset-completeness-audit-selection-trusted-durable-pass-invalidation-blockade.v1"
const BlockReason = "NO_EXPLICIT_CANONICAL_MOD_SET_OR_COMPANION_COVERAGE_OR_INVENTORY_OR_AUDIT_EVIDENCE_AND_NO_MOD_SET_COMPLETENESS_OR_AUDIT_AUTHORITY"
const HistoricalModSetCompanionCoverageReceiptSHA256 = "BCCE151E7E365EAF69FF16DFC2FA6FFBA19F4B23CDBADCE1CAE8434045F6B1B2"

type Inputs struct {
	DurablePASSInvalidationBlockade durablepassinvalidation.Blockade
}

type Blockade struct {
	SchemaVersion                                       string
	DurablePASSInvalidationBlockadeSHA256               string
	LocalizationCompletenessBlockadeSHA256              string
	HistoricalModSetCompanionCoverageReceiptSHA256      string
	ManifestEvaluationUnix                              int64
	LinkResolutionEvaluationUnix                        int64
	DevelopmentOnly                                     bool
	PlanningOnly                                        bool
	ReadOnly                                            bool
	Blocked                                             bool
	BlockReason                                         string
	HistoricalModLifecycleEvaluatorInvocationAuthorized bool
	ModSetPolicyIngestionAuthorized                     bool
	CanonicalModSetInventoryIngestionAuthorized         bool
	CandidateModInventoryIngestionAuthorized            bool
	ReplacementSetGraphIngestionAuthorized              bool
	FeatureOntologyIngestionAuthorized                  bool
	CompanionCoverageIngestionAuthorized                bool
	MissingFeatureComputationAuthorized                 bool
	CompanionAssignmentEvaluationAuthorized             bool
	CompanionCoverageCompletenessAuditAuthorized        bool
	ModSetCompletenessAuditAuthorized                   bool
	ModSetCompletenessClaimAuthorized                   bool
	ReplacementAdmissionAuthorized                      bool
	DurablePASSInvalidationAuthorized                   bool
	StalePASSRetirementAuthorized                       bool
	EvidenceIngestionAuthorized                         bool
	FilesystemReadsAuthorized                           bool
	FilesystemWritesAuthorized                          bool
	ProviderCallsAuthorized                             bool
	NetworkCallsAuthorized                              bool
	GameOrMO2AccessAuthorized                           bool
	GameOrMO2ExecutionAuthorized                        bool
	SKSELaunchAuthorized                                bool
	RuntimeActionAuthorized                             bool
	RuntimeCaptureAuthorized                            bool
	RuntimeInputAuthorized                              bool
	RuntimeLaunchAuthorized                             bool
	RuntimeOperationalExecutionAuthorized               bool
	FilesystemMutationAuthorized                        bool
	ConfigOrDriverWriteAuthorized                       bool
	SaveOrCosaveWriteAuthorized                         bool
	InstallationAuthorized                              bool
	ModActivationAuthorized                             bool
	AutomaticModDeletionAuthorized                      bool
	LOOTApplyAuthorized                                 bool
	LoadOrderApplyAuthorized                            bool
	FormalProfileWriteAuthorized                        bool
	OperationalCapacityConsumptionAuthorized            bool
	ProcessTerminationAuthorized                        bool
	ShaderOrPostprocessInjectionAuthorized              bool
	CloudAutomaticInvocationAuthorized                  bool
	PublicSnapshotAuthorized                            bool
	PublicUploadAuthorized                              bool
	Event182Authorized                                  bool
	ExecutionAuthorityGranted                           bool
	CaptureAuthorityGranted                             bool
	MutationAuthorityGranted                            bool
	ProductionMergeAuthorized                           bool
	PublicReleaseAuthorized                             bool
	SourcePromotionAuthorized                           bool
	BindingSHA256                                       string
}

func Build(inputs Inputs) (Blockade, error) {
	if err := validatePrerequisite(inputs.DurablePASSInvalidationBlockade); err != nil {
		return Blockade{}, fmt.Errorf("selection-trusted durable-PASS-invalidation prerequisite: %w", err)
	}
	upstream := inputs.DurablePASSInvalidationBlockade
	result := Blockade{
		SchemaVersion:                                  SchemaVersion,
		DurablePASSInvalidationBlockadeSHA256:          upstream.BindingSHA256,
		LocalizationCompletenessBlockadeSHA256:         upstream.LocalizationCompletenessBlockadeSHA256,
		HistoricalModSetCompanionCoverageReceiptSHA256: HistoricalModSetCompanionCoverageReceiptSHA256,
		ManifestEvaluationUnix:                         upstream.ManifestEvaluationUnix,
		LinkResolutionEvaluationUnix:                   upstream.LinkResolutionEvaluationUnix,
		DevelopmentOnly:                                true,
		PlanningOnly:                                   true,
		ReadOnly:                                       true,
		Blocked:                                        true,
		BlockReason:                                    BlockReason,
	}
	result.BindingSHA256 = identity(result)
	return result, nil
}

func Validate(result Blockade, inputs Inputs) error {
	expected, err := Build(inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(result, expected) || result.SchemaVersion != SchemaVersion ||
		result.HistoricalModSetCompanionCoverageReceiptSHA256 != HistoricalModSetCompanionCoverageReceiptSHA256 ||
		result.BindingSHA256 == "" || result.BindingSHA256 != identity(result) ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != BlockReason || authorityOpen(result) {
		return fmt.Errorf("mod-set-completeness audit blockade identity or authority drifted")
	}
	return nil
}

func validatePrerequisite(result durablepassinvalidation.Blockade) error {
	if result.SchemaVersion != durablepassinvalidation.SchemaVersion ||
		result.BindingSHA256 == "" || result.BindingSHA256 != upstreamIdentity(result) ||
		result.HistoricalDurablePASSAdmissionReceiptSHA256 != durablepassinvalidation.HistoricalDurablePASSAdmissionReceiptSHA256 ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		result.BlockReason != durablepassinvalidation.BlockReason ||
		result.ManifestEvaluationUnix <= 0 || result.LinkResolutionEvaluationUnix <= 0 {
		return fmt.Errorf("durable-PASS-invalidation blockade identity drifted")
	}
	v, typ := reflect.ValueOf(result), reflect.TypeOf(result)
	for i := 0; i < v.NumField(); i++ {
		field, name := v.Field(i), typ.Field(i).Name
		if field.Kind() == reflect.String && strings.HasSuffix(name, "SHA256") && !validUpperHex64(field.String()) {
			return fmt.Errorf("durable-PASS-invalidation hash drifted: %s", name)
		}
		if field.Kind() == reflect.Bool {
			want := name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked"
			if field.Bool() != want {
				return fmt.Errorf("durable-PASS-invalidation authority drifted: %s", name)
			}
		}
	}
	return nil
}

func authorityOpen(result Blockade) bool {
	v, typ := reflect.ValueOf(result), reflect.TypeOf(result)
	for i := 0; i < v.NumField(); i++ {
		name := typ.Field(i).Name
		if v.Field(i).Kind() == reflect.Bool && name != "DevelopmentOnly" && name != "PlanningOnly" && name != "ReadOnly" && name != "Blocked" && v.Field(i).Bool() {
			return true
		}
	}
	return false
}

func upstreamIdentity(result durablepassinvalidation.Blockade) string {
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
	for _, character := range value {
		if !((character >= '0' && character <= '9') || (character >= 'A' && character <= 'F')) {
			return false
		}
	}
	return true
}
