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

const RuntimeEvidenceQualificationBlockadeSchemaVersion = "modops.event142-runtime-evidence-qualification-blockade.v1"

const (
	RuntimeEvidenceCapabilityManualRuntimeAction = "manual_runtime_action"
	RuntimeEvidenceCapabilityCandidateActivation = "candidate_mod_activation"
	RuntimeEvidenceCapabilityFilesystemMutation  = "filesystem_mutation"
	RuntimeEvidenceCapabilityGameOrMO2Read       = "game_or_mo2_read"
)

type RuntimeEvidenceQualificationBlockade struct {
	SchemaVersion                          string   `json:"schema_version"`
	ManualGateRequestSHA256                string   `json:"manual_gate_request_sha256"`
	ObservationRequirements                []string `json:"observation_requirements"`
	BlockerCodes                           []string `json:"blocker_codes"`
	RequiredCapabilityCodes                []string `json:"required_capability_codes"`
	RequiredObservationCount               int      `json:"required_observation_count"`
	BlockedObservationCount                int      `json:"blocked_observation_count"`
	AllRequiredObservationsBlocked         bool     `json:"all_required_observations_blocked"`
	CompleteEvidenceRequired               bool     `json:"complete_evidence_required"`
	PartialEvidenceMayQualify              bool     `json:"partial_evidence_may_qualify"`
	SyntheticSubstitutionMayQualify        bool     `json:"synthetic_substitution_may_qualify"`
	OfflineSubstitutionMayQualify          bool     `json:"offline_substitution_may_qualify"`
	ReadOnlyCollectorAloneMayQualify       bool     `json:"read_only_collector_alone_may_qualify"`
	StandingBoundarySatisfiable            bool     `json:"standing_boundary_satisfiable"`
	RuntimeQualificationPossible           bool     `json:"runtime_qualification_possible"`
	QualificationBlocked                   bool     `json:"qualification_blocked"`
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
	RealRuntimeQualificationEstablished    bool     `json:"real_runtime_qualification_established"`
	RealRuntimeCapacityClaimed             bool     `json:"real_runtime_capacity_claimed"`
	DevelopmentEvidenceOnly                bool     `json:"development_evidence_only"`
	ProposalOnly                           bool     `json:"proposal_only"`
	ProductionScopeIncluded                bool     `json:"production_scope_included"`
	BlockadeSHA256                         string   `json:"blockade_sha256"`
}

// BuildEvent142RuntimeEvidenceQualificationBlockade proves, from the exact
// validated manual-local evidence chain, that the current standing safety
// boundary cannot satisfy the complete runtime-evidence qualification scope.
// It is execution-neutral development metadata only: it grants no authority,
// emits no executable instructions, accepts no runtime evidence payload, and
// cannot establish runtime qualification or capacity.
func BuildEvent142RuntimeEvidenceQualificationBlockade(
	handoff RuntimeEvidenceHandoff,
	provenance RuntimeEvidenceCollectorProvenance,
	collectorAdmission RuntimeEvidenceCollectorContractAdmission,
	request RuntimeEvidenceCaptureRequest,
	authorization RuntimeEvidenceCaptureAuthorizationEvidence,
	authorizationAdmission RuntimeEvidenceCaptureAuthorizationAdmission,
	feasibility RuntimeEvidenceManualFeasibilityBundle,
	captureBundle RuntimeEvidenceManualCaptureBundle,
	gateRequest RuntimeEvidenceManualGateRequest,
) (RuntimeEvidenceQualificationBlockade, error) {
	expectedGateRequest, err := BuildEvent142ManualLocalRuntimeGateRequest(
		handoff,
		provenance,
		collectorAdmission,
		request,
		authorization,
		authorizationAdmission,
		feasibility,
		captureBundle,
	)
	if err != nil {
		return RuntimeEvidenceQualificationBlockade{}, fmt.Errorf("manual gate request reconstruction: %w", err)
	}
	if !reflect.DeepEqual(gateRequest, expectedGateRequest) {
		return RuntimeEvidenceQualificationBlockade{}, fmt.Errorf("manual gate request does not match exact validated reconstruction")
	}
	if !gateRequest.AuthorizationDecisionReady || !gateRequest.BlockedByStandingSafetyBoundary || !gateRequest.SeparateExplicitHumanAuthorizationReq || !gateRequest.DevelopmentEvidenceOnly || !gateRequest.ProposalOnly {
		return RuntimeEvidenceQualificationBlockade{}, fmt.Errorf("manual gate request is not a complete blocked decision surface")
	}
	if gateRequest.CaptureAttemptAuthorized || gateRequest.ExecutionInstructionEmissionAuthorized || gateRequest.CollectorExecutionAuthorized || gateRequest.ManualOperatorRuntimeActionAuthorized || gateRequest.GameOrMO2ReadAuthorized || gateRequest.FilesystemWriteAuthorized || gateRequest.ProviderCallsAuthorized || gateRequest.NetworkCallsAuthorized || gateRequest.ProcessTerminationAuthorized || gateRequest.FormalProfileWriteAuthorized || gateRequest.ModActivationAuthorized || gateRequest.LOOTExecutionAuthorized || gateRequest.LoadOrderApplyAuthorized || gateRequest.AutomaticReplacementAuthorized || gateRequest.AutomaticDeletionAuthorized || gateRequest.RuntimeSupervisorIntegrationAuthorized || gateRequest.CloudAutomaticInvocationAuthorized || gateRequest.RealRuntimeQualificationEstablished || gateRequest.RealRuntimeCapacityClaimed || gateRequest.ProductionScopeIncluded {
		return RuntimeEvidenceQualificationBlockade{}, fmt.Errorf("manual gate request widened execution or production authority")
	}
	if gateRequest.NetworkRequired {
		return RuntimeEvidenceQualificationBlockade{}, fmt.Errorf("runtime qualification scope unexpectedly requires network access")
	}

	requirements := append([]string(nil), gateRequest.ObservationRequirements...)
	sort.Strings(requirements)
	if len(requirements) == 0 || gateRequest.BlockedObservationCount != len(requirements) || len(feasibility.Observations) != len(requirements) {
		return RuntimeEvidenceQualificationBlockade{}, fmt.Errorf("blocked qualification observation scope is incomplete")
	}

	blockerSet := make(map[string]struct{})
	seenRequirements := make(map[string]struct{}, len(feasibility.Observations))
	for _, observation := range feasibility.Observations {
		if _, exists := seenRequirements[observation.Requirement]; exists {
			return RuntimeEvidenceQualificationBlockade{}, fmt.Errorf("duplicate feasibility observation %q", observation.Requirement)
		}
		seenRequirements[observation.Requirement] = struct{}{}
		if observation.FeasibleUnderStandingBoundary || len(observation.BlockerCodes) == 0 {
			return RuntimeEvidenceQualificationBlockade{}, fmt.Errorf("observation %q is not fail-closed blocked", observation.Requirement)
		}
		if observation.NetworkRequired {
			return RuntimeEvidenceQualificationBlockade{}, fmt.Errorf("observation %q unexpectedly requires network access", observation.Requirement)
		}
		for _, blocker := range observation.BlockerCodes {
			switch blocker {
			case RuntimeEvidenceBlockerStandingRuntimeAction, RuntimeEvidenceBlockerStandingFilesystem, RuntimeEvidenceBlockerStandingModActivation:
				blockerSet[blocker] = struct{}{}
			default:
				return RuntimeEvidenceQualificationBlockade{}, fmt.Errorf("unsupported standing-boundary blocker %q", blocker)
			}
		}
	}
	for _, requirement := range requirements {
		if _, exists := seenRequirements[requirement]; !exists {
			return RuntimeEvidenceQualificationBlockade{}, fmt.Errorf("missing blocked observation %q", requirement)
		}
	}

	blockerCodes := make([]string, 0, len(blockerSet))
	for blocker := range blockerSet {
		blockerCodes = append(blockerCodes, blocker)
	}
	sort.Strings(blockerCodes)
	if len(blockerCodes) == 0 {
		return RuntimeEvidenceQualificationBlockade{}, fmt.Errorf("standing-boundary blocker set is empty")
	}

	requiredCapabilities := make([]string, 0, 4)
	if gateRequest.ManualOperatorRuntimeActionRequired {
		requiredCapabilities = append(requiredCapabilities, RuntimeEvidenceCapabilityManualRuntimeAction)
	}
	if gateRequest.CandidateActivationRequired {
		requiredCapabilities = append(requiredCapabilities, RuntimeEvidenceCapabilityCandidateActivation)
	}
	if gateRequest.GameOrMO2ReadRequired {
		requiredCapabilities = append(requiredCapabilities, RuntimeEvidenceCapabilityGameOrMO2Read)
	}
	if gateRequest.FilesystemMutationRequired {
		requiredCapabilities = append(requiredCapabilities, RuntimeEvidenceCapabilityFilesystemMutation)
	}
	sort.Strings(requiredCapabilities)
	if len(requiredCapabilities) == 0 || !gateRequest.ManualOperatorRuntimeActionRequired || !gateRequest.CandidateActivationRequired {
		return RuntimeEvidenceQualificationBlockade{}, fmt.Errorf("minimum blocked runtime capability scope is incomplete")
	}

	blockade := RuntimeEvidenceQualificationBlockade{
		SchemaVersion:                  RuntimeEvidenceQualificationBlockadeSchemaVersion,
		ManualGateRequestSHA256:        gateRequest.RequestSHA256,
		ObservationRequirements:        requirements,
		BlockerCodes:                   blockerCodes,
		RequiredCapabilityCodes:        requiredCapabilities,
		RequiredObservationCount:       len(requirements),
		BlockedObservationCount:        len(requirements),
		AllRequiredObservationsBlocked: true,
		CompleteEvidenceRequired:       true,
		StandingBoundarySatisfiable:    false,
		RuntimeQualificationPossible:   false,
		QualificationBlocked:           true,
		ExplicitPolicyChangeRequired:   true,
		SeparateExecutionGateRequired:  true,
		NetworkRequired:                false,
		DevelopmentEvidenceOnly:        true,
		ProposalOnly:                   true,
	}
	blockade.BlockadeSHA256 = runtimeEvidenceQualificationBlockadeIdentity(blockade)
	return blockade, nil
}

func runtimeEvidenceQualificationBlockadeIdentity(blockade RuntimeEvidenceQualificationBlockade) string {
	copyBlockade := blockade
	copyBlockade.BlockadeSHA256 = ""
	copyBlockade.ObservationRequirements = append([]string(nil), blockade.ObservationRequirements...)
	copyBlockade.BlockerCodes = append([]string(nil), blockade.BlockerCodes...)
	copyBlockade.RequiredCapabilityCodes = append([]string(nil), blockade.RequiredCapabilityCodes...)
	sort.Strings(copyBlockade.ObservationRequirements)
	sort.Strings(copyBlockade.BlockerCodes)
	sort.Strings(copyBlockade.RequiredCapabilityCodes)
	encoded, err := json.Marshal(copyBlockade)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
