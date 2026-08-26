package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"reflect"
	"sort"
	"strings"
)

const RuntimeEvidenceDevelopmentClosureSchemaVersion = "modops.event142-runtime-evidence-development-closure.v1"

type RuntimeEvidenceDevelopmentClosure struct {
	SchemaVersion                          string   `json:"schema_version"`
	QualificationBlockadeSHA256            string   `json:"qualification_blockade_sha256"`
	ManualGateRequestSHA256                string   `json:"manual_gate_request_sha256"`
	ObservationRequirements                []string `json:"observation_requirements"`
	BlockerCodes                           []string `json:"blocker_codes"`
	RequiredCapabilityCodes                []string `json:"required_capability_codes"`
	RequiredObservationCount               int      `json:"required_observation_count"`
	OfflineDevelopmentChainComplete        bool     `json:"offline_development_chain_complete"`
	RuntimeEvidenceExecutionBlocked        bool     `json:"runtime_evidence_execution_blocked"`
	CompleteEvidenceRequired               bool     `json:"complete_evidence_required"`
	PartialEvidenceMayQualify              bool     `json:"partial_evidence_may_qualify"`
	SyntheticSubstitutionMayQualify        bool     `json:"synthetic_substitution_may_qualify"`
	OfflineSubstitutionMayQualify          bool     `json:"offline_substitution_may_qualify"`
	ReadOnlyCollectorAloneMayQualify       bool     `json:"read_only_collector_alone_may_qualify"`
	ExplicitPolicyChangeRequired           bool     `json:"explicit_policy_change_required"`
	SeparateExecutionGateRequired          bool     `json:"separate_execution_gate_required"`
	NetworkRequired                        bool     `json:"network_required"`
	CaptureAttemptAuthorized               bool     `json:"capture_attempt_authorized"`
	ExecutionInstructionEmissionAuthorized bool     `json:"execution_instruction_emission_authorized"`
	CollectorExecutionAuthorized           bool     `json:"collector_execution_authorized"`
	ManualOperatorRuntimeActionAuthorized  bool     `json:"manual_operator_runtime_action_authorized"`
	GameOrMO2ReadAuthorized                bool     `json:"game_or_mo2_read_authorized"`
	FilesystemWriteAuthorized              bool     `json:"filesystem_write_authorized"`
	ProviderCallsAuthorized                bool     `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                 bool     `json:"network_calls_authorized"`
	ProcessTerminationAuthorized           bool     `json:"process_termination_authorized"`
	FormalProfileWriteAuthorized           bool     `json:"formal_profile_write_authorized"`
	ModActivationAuthorized                bool     `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                bool     `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized               bool     `json:"load_order_apply_authorized"`
	AutomaticReplacementAuthorized         bool     `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized            bool     `json:"automatic_deletion_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool     `json:"runtime_supervisor_integration_authorized"`
	CloudAutomaticInvocationAuthorized     bool     `json:"cloud_automatic_invocation_authorized"`
	RuntimeQualificationPossible           bool     `json:"runtime_qualification_possible"`
	RealRuntimeQualificationEstablished    bool     `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed             bool     `json:"real_runtime_capacity_claimed"`
	DevelopmentEvidenceOnly                bool     `json:"development_evidence_only"`
	ProposalOnly                           bool     `json:"proposal_only"`
	ProductionScopeIncluded                bool     `json:"production_scope_included"`
	ClosureSHA256                          string   `json:"closure_sha256"`
}

// BuildEvent142RuntimeEvidenceDevelopmentClosure closes the fully validated
// execution-neutral runtime-evidence development chain at the current standing
// boundary. It reconstructs the exact qualification blockade and records that
// no offline, synthetic, partial, or read-only substitute can advance the
// chain into runtime qualification. It emits decision metadata only and grants
// no execution, runtime, filesystem, MOD, load-order, supervisor, cloud, or
// production authority.
func BuildEvent142RuntimeEvidenceDevelopmentClosure(
	handoff RuntimeEvidenceHandoff,
	provenance RuntimeEvidenceCollectorProvenance,
	collectorAdmission RuntimeEvidenceCollectorContractAdmission,
	request RuntimeEvidenceCaptureRequest,
	authorization RuntimeEvidenceCaptureAuthorizationEvidence,
	authorizationAdmission RuntimeEvidenceCaptureAuthorizationAdmission,
	feasibility RuntimeEvidenceManualFeasibilityBundle,
	captureBundle RuntimeEvidenceManualCaptureBundle,
	gateRequest RuntimeEvidenceManualGateRequest,
	blockade RuntimeEvidenceQualificationBlockade,
) (RuntimeEvidenceDevelopmentClosure, error) {
	expectedBlockade, err := BuildEvent142RuntimeEvidenceQualificationBlockade(
		handoff,
		provenance,
		collectorAdmission,
		request,
		authorization,
		authorizationAdmission,
		feasibility,
		captureBundle,
		gateRequest,
	)
	if err != nil {
		return RuntimeEvidenceDevelopmentClosure{}, fmt.Errorf("qualification blockade reconstruction: %w", err)
	}
	if !reflect.DeepEqual(blockade, expectedBlockade) {
		return RuntimeEvidenceDevelopmentClosure{}, fmt.Errorf("qualification blockade does not match exact validated reconstruction")
	}
	if blockade.SchemaVersion != RuntimeEvidenceQualificationBlockadeSchemaVersion || !validUpperSHA256(blockade.BlockadeSHA256) || blockade.BlockadeSHA256 != runtimeEvidenceQualificationBlockadeIdentity(blockade) {
		return RuntimeEvidenceDevelopmentClosure{}, fmt.Errorf("qualification blockade identity is invalid")
	}
	if !blockade.QualificationBlocked || !blockade.AllRequiredObservationsBlocked || !blockade.CompleteEvidenceRequired || !blockade.ExplicitPolicyChangeRequired || !blockade.SeparateExecutionGateRequired || !blockade.DevelopmentEvidenceOnly || !blockade.ProposalOnly {
		return RuntimeEvidenceDevelopmentClosure{}, fmt.Errorf("qualification blockade is not a complete fail-closed development boundary")
	}
	if blockade.StandingBoundarySatisfiable || blockade.RuntimeQualificationPossible || blockade.PartialEvidenceMayQualify || blockade.SyntheticSubstitutionMayQualify || blockade.OfflineSubstitutionMayQualify || blockade.ReadOnlyCollectorAloneMayQualify || blockade.NetworkRequired {
		return RuntimeEvidenceDevelopmentClosure{}, fmt.Errorf("qualification blockade admitted an invalid runtime path")
	}
	if blockade.CaptureAttemptAuthorized || blockade.ExecutionInstructionEmissionAuthorized || blockade.CollectorExecutionAuthorized || blockade.ManualOperatorRuntimeActionAuthorized || blockade.GameOrMO2ReadAuthorized || blockade.FilesystemWriteAuthorized || blockade.ProviderCallsAuthorized || blockade.NetworkCallsAuthorized || blockade.ProcessTerminationAuthorized || blockade.FormalProfileWriteAuthorized || blockade.ModActivationAuthorized || blockade.LOOTExecutionAuthorized || blockade.LoadOrderApplyAuthorized || blockade.AutomaticReplacementAuthorized || blockade.AutomaticDeletionAuthorized || blockade.RuntimeSupervisorIntegrationAuthorized || blockade.CloudAutomaticInvocationAuthorized || blockade.RealRuntimeQualificationEstablished || blockade.RealRuntimeCapacityClaimed || blockade.ProductionScopeIncluded {
		return RuntimeEvidenceDevelopmentClosure{}, fmt.Errorf("qualification blockade widened execution or production authority")
	}
	if blockade.RequiredObservationCount <= 0 || blockade.BlockedObservationCount != blockade.RequiredObservationCount || len(blockade.ObservationRequirements) != blockade.RequiredObservationCount || len(blockade.RequiredCapabilityCodes) == 0 || len(blockade.BlockerCodes) == 0 {
		return RuntimeEvidenceDevelopmentClosure{}, fmt.Errorf("qualification blockade scope is incomplete")
	}

	requirements := append([]string(nil), blockade.ObservationRequirements...)
	blockers := append([]string(nil), blockade.BlockerCodes...)
	capabilities := append([]string(nil), blockade.RequiredCapabilityCodes...)
	sort.Strings(requirements)
	sort.Strings(blockers)
	sort.Strings(capabilities)
	if hasDuplicateRuntimeEvidenceClosureValues(requirements) || hasDuplicateRuntimeEvidenceClosureValues(blockers) || hasDuplicateRuntimeEvidenceClosureValues(capabilities) {
		return RuntimeEvidenceDevelopmentClosure{}, fmt.Errorf("qualification blockade contains duplicate scope entries")
	}

	closure := RuntimeEvidenceDevelopmentClosure{
		SchemaVersion:                   RuntimeEvidenceDevelopmentClosureSchemaVersion,
		QualificationBlockadeSHA256:     blockade.BlockadeSHA256,
		ManualGateRequestSHA256:         blockade.ManualGateRequestSHA256,
		ObservationRequirements:         requirements,
		BlockerCodes:                    blockers,
		RequiredCapabilityCodes:         capabilities,
		RequiredObservationCount:        blockade.RequiredObservationCount,
		OfflineDevelopmentChainComplete: true,
		RuntimeEvidenceExecutionBlocked: true,
		CompleteEvidenceRequired:        true,
		ExplicitPolicyChangeRequired:    true,
		SeparateExecutionGateRequired:   true,
		NetworkRequired:                 false,
		RuntimeQualificationPossible:    false,
		DevelopmentEvidenceOnly:         true,
		ProposalOnly:                    true,
	}
	closure.ClosureSHA256 = runtimeEvidenceDevelopmentClosureIdentity(closure)
	return closure, nil
}

func hasDuplicateRuntimeEvidenceClosureValues(values []string) bool {
	for i := 1; i < len(values); i++ {
		if values[i] == values[i-1] {
			return true
		}
	}
	return false
}

func runtimeEvidenceDevelopmentClosureIdentity(closure RuntimeEvidenceDevelopmentClosure) string {
	copyClosure := closure
	copyClosure.ClosureSHA256 = ""
	copyClosure.ObservationRequirements = append([]string(nil), closure.ObservationRequirements...)
	copyClosure.BlockerCodes = append([]string(nil), closure.BlockerCodes...)
	copyClosure.RequiredCapabilityCodes = append([]string(nil), closure.RequiredCapabilityCodes...)
	sort.Strings(copyClosure.ObservationRequirements)
	sort.Strings(copyClosure.BlockerCodes)
	sort.Strings(copyClosure.RequiredCapabilityCodes)
	encoded, err := json.Marshal(copyClosure)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
