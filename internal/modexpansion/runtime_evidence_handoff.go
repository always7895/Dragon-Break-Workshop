package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
)

const (
	RuntimeEvidenceHandoffSchemaVersion      = "modops.event142-runtime-evidence-handoff.v1"
	FutureRuntimeEvidencePacketSchemaVersion = "modops.event142-future-runtime-evidence-packet.v1"
)

type RuntimeEvidenceCandidateRequest struct {
	CandidateID             string   `json:"candidate_id"`
	CandidateIdentitySHA256 string   `json:"candidate_identity_sha256"`
	CanaryReviewSHA256      string   `json:"canary_review_sha256"`
	ObservationRequirements []string `json:"observation_requirements"`
}

type RuntimeEvidenceHandoff struct {
	SchemaVersion                          string                            `json:"schema_version"`
	DevelopmentPlanningBundleSHA256        string                            `json:"development_planning_bundle_sha256"`
	PressureBoundExpansionPlanSHA256       string                            `json:"pressure_bound_expansion_plan_sha256"`
	CanaryReviewBundleSHA256               string                            `json:"canary_review_bundle_sha256"`
	CanaryRollbackCleanupProposalSHA256    string                            `json:"canary_rollback_cleanup_proposal_sha256"`
	EvaluationUnix                         int64                             `json:"evaluation_unix"`
	ExpectedEvidencePacketSchemaVersion    string                            `json:"expected_evidence_packet_schema_version"`
	Candidates                             []RuntimeEvidenceCandidateRequest `json:"candidates"`
	CandidateCoverageComplete              bool                              `json:"candidate_coverage_complete"`
	ObservationCoverageComplete            bool                              `json:"observation_coverage_complete"`
	FutureLocalRuntimeEvidenceRequired     bool                              `json:"future_local_runtime_evidence_required"`
	RuntimeEvidenceCollected               bool                              `json:"runtime_evidence_collected"`
	EvidenceCollectionAuthorized           bool                              `json:"evidence_collection_authorized"`
	ProposalOnly                           bool                              `json:"proposal_only"`
	GameOrMO2ReadAuthorized                bool                              `json:"game_or_mo2_read_authorized"`
	FilesystemWriteAuthorized              bool                              `json:"filesystem_write_authorized"`
	ProviderCallsAuthorized                bool                              `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                 bool                              `json:"network_calls_authorized"`
	RuntimeActionAuthorized                bool                              `json:"runtime_action_authorized"`
	FormalProfileWriteAuthorized           bool                              `json:"formal_profile_write_authorized"`
	ModActivationAuthorized                bool                              `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                bool                              `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized               bool                              `json:"load_order_apply_authorized"`
	AutomaticReplacementAuthorized         bool                              `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized            bool                              `json:"automatic_deletion_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool                              `json:"runtime_supervisor_integration_authorized"`
	ProductionScopeIncluded                bool                              `json:"production_scope_included"`
	HandoffSHA256                          string                            `json:"handoff_sha256"`
}

// BuildEvent142RuntimeEvidenceHandoff converts the validated execution-neutral
// development bundle into a typed request for evidence that a later, separately
// bounded local gate may collect. This function does not collect runtime
// evidence, touch Game/MO2 state, perform filesystem mutation, call providers or
// the network, authorize execution, or infer real runtime capacity.
func BuildEvent142RuntimeEvidenceHandoff(bundle DevelopmentPlanningBundle, canaryProposal CanaryRollbackCleanupProposal) (RuntimeEvidenceHandoff, error) {
	if err := validateDevelopmentBundleForRuntimeEvidenceHandoff(bundle); err != nil {
		return RuntimeEvidenceHandoff{}, fmt.Errorf("development planning bundle: %w", err)
	}
	if err := validateCanaryProposalForRuntimeEvidenceHandoff(canaryProposal, bundle); err != nil {
		return RuntimeEvidenceHandoff{}, fmt.Errorf("canary rollback cleanup proposal: %w", err)
	}

	bundleCandidates := make(map[string]DevelopmentPlanningCandidateBinding, len(bundle.Candidates))
	for _, candidate := range bundle.Candidates {
		if _, exists := bundleCandidates[candidate.CandidateID]; exists {
			return RuntimeEvidenceHandoff{}, fmt.Errorf("duplicate development-bundle candidate %q", candidate.CandidateID)
		}
		bundleCandidates[candidate.CandidateID] = candidate
	}

	requests := make([]RuntimeEvidenceCandidateRequest, 0, len(canaryProposal.Candidates))
	seen := make(map[string]struct{}, len(canaryProposal.Candidates))
	for _, candidate := range canaryProposal.Candidates {
		bound, ok := bundleCandidates[candidate.CandidateID]
		if !ok {
			return RuntimeEvidenceHandoff{}, fmt.Errorf("candidate %q is outside the development planning bundle", candidate.CandidateID)
		}
		if _, exists := seen[candidate.CandidateID]; exists {
			return RuntimeEvidenceHandoff{}, fmt.Errorf("duplicate canary candidate %q", candidate.CandidateID)
		}
		seen[candidate.CandidateID] = struct{}{}
		if candidate.CandidateIdentitySHA256 != bound.CandidateIdentitySHA256 || candidate.ReviewSHA256 != bound.CanaryReviewSHA256 {
			return RuntimeEvidenceHandoff{}, fmt.Errorf("candidate %q identity or review binding drift", candidate.CandidateID)
		}
		if err := validateCanaryCandidateProposalForDevelopmentBundle(candidate); err != nil {
			return RuntimeEvidenceHandoff{}, fmt.Errorf("candidate %q: %w", candidate.CandidateID, err)
		}
		observations := append([]string(nil), candidate.ObservationRequirements...)
		sort.Strings(observations)
		requests = append(requests, RuntimeEvidenceCandidateRequest{
			CandidateID:             candidate.CandidateID,
			CandidateIdentitySHA256: candidate.CandidateIdentitySHA256,
			CanaryReviewSHA256:      candidate.ReviewSHA256,
			ObservationRequirements: observations,
		})
	}
	if len(seen) != len(bundleCandidates) {
		return RuntimeEvidenceHandoff{}, fmt.Errorf("candidate coverage incomplete")
	}
	sort.Slice(requests, func(i, j int) bool { return requests[i].CandidateID < requests[j].CandidateID })

	handoff := RuntimeEvidenceHandoff{
		SchemaVersion:                       RuntimeEvidenceHandoffSchemaVersion,
		DevelopmentPlanningBundleSHA256:     bundle.BundleSHA256,
		PressureBoundExpansionPlanSHA256:    bundle.PressureBoundExpansionPlanSHA256,
		CanaryReviewBundleSHA256:            bundle.CanaryReviewBundleSHA256,
		CanaryRollbackCleanupProposalSHA256: bundle.CanaryRollbackCleanupProposalSHA256,
		EvaluationUnix:                      bundle.EvaluationUnix,
		ExpectedEvidencePacketSchemaVersion: FutureRuntimeEvidencePacketSchemaVersion,
		Candidates:                          requests,
		CandidateCoverageComplete:           true,
		ObservationCoverageComplete:         true,
		FutureLocalRuntimeEvidenceRequired:  true,
		RuntimeEvidenceCollected:            false,
		EvidenceCollectionAuthorized:        false,
		ProposalOnly:                        true,
	}
	handoff.HandoffSHA256 = runtimeEvidenceHandoffIdentity(handoff)
	return handoff, nil
}

func validateDevelopmentBundleForRuntimeEvidenceHandoff(bundle DevelopmentPlanningBundle) error {
	if bundle.SchemaVersion != DevelopmentPlanningBundleSchemaVersion {
		return fmt.Errorf("unexpected schema %q", bundle.SchemaVersion)
	}
	if !validUpperSHA256(bundle.BundleSHA256) || bundle.BundleSHA256 != developmentPlanningBundleIdentity(bundle) {
		return fmt.Errorf("bundle_sha256 identity drift")
	}
	if !validUpperSHA256(bundle.PressureBoundExpansionPlanSHA256) || !validUpperSHA256(bundle.CanaryReviewBundleSHA256) || !validUpperSHA256(bundle.CanaryRollbackCleanupProposalSHA256) {
		return fmt.Errorf("upstream evidence identity is invalid")
	}
	if bundle.EvaluationUnix <= 0 {
		return fmt.Errorf("evaluation_unix must be positive")
	}
	if !bundle.CandidateCoverageComplete || !bundle.PressureEvidenceBound || !bundle.CanaryReviewBundleRevalidated || !bundle.CanaryRollbackCleanupBound || !bundle.RuntimeEvidenceRequired {
		return fmt.Errorf("development planning bundle coverage is incomplete")
	}
	if bundle.RuntimeEvidenceCollected {
		return fmt.Errorf("runtime evidence already collected outside this handoff boundary")
	}
	if !bundle.ProposalOnly || bundle.GameOrMO2ReadAuthorized || bundle.FilesystemWriteAuthorized || bundle.ProviderCallsAuthorized || bundle.NetworkCallsAuthorized || bundle.RuntimeActionAuthorized || bundle.FormalProfileWriteAuthorized || bundle.ModActivationAuthorized || bundle.LOOTExecutionAuthorized || bundle.LoadOrderApplyAuthorized || bundle.AutomaticReplacementAuthorized || bundle.AutomaticDeletionAuthorized || bundle.RuntimeSupervisorIntegrationAuthorized || bundle.ProductionScopeIncluded {
		return fmt.Errorf("development planning bundle opens an unauthorized runtime or production boundary")
	}
	if len(bundle.Candidates) == 0 || len(bundle.Candidates) > ValidatedSinglePlanEnvelope {
		return fmt.Errorf("candidate count outside bounded range")
	}
	for index, candidate := range bundle.Candidates {
		if !validOpaqueCanaryID(candidate.CandidateID) || !validUpperSHA256(candidate.CandidateIdentitySHA256) || !validUpperSHA256(candidate.CanaryReviewSHA256) {
			return fmt.Errorf("candidate binding %d is invalid", index)
		}
	}
	return nil
}

func validateCanaryProposalForRuntimeEvidenceHandoff(proposal CanaryRollbackCleanupProposal, bundle DevelopmentPlanningBundle) error {
	if proposal.SchemaVersion != CanaryRollbackCleanupProposalSchemaVersion {
		return fmt.Errorf("unexpected schema %q", proposal.SchemaVersion)
	}
	if !validUpperSHA256(proposal.ProposalSHA256) || proposal.ProposalSHA256 != canaryProposalIdentity(proposal) {
		return fmt.Errorf("proposal_sha256 identity drift")
	}
	if proposal.PressureBoundExpansionPlanSHA256 != bundle.PressureBoundExpansionPlanSHA256 || proposal.CanaryReviewBundleSHA256 != bundle.CanaryReviewBundleSHA256 || proposal.ProposalSHA256 != bundle.CanaryRollbackCleanupProposalSHA256 || proposal.EvaluationUnix != bundle.EvaluationUnix {
		return fmt.Errorf("development-bundle to canary binding drift")
	}
	if !proposal.CandidateCoverageComplete || !proposal.RollbackCoverageComplete || !proposal.CleanupCoverageComplete || !proposal.RuntimeEvidenceRequired {
		return fmt.Errorf("canary proposal coverage is incomplete")
	}
	if proposal.RuntimeEvidenceCollected {
		return fmt.Errorf("runtime evidence is outside this execution-neutral handoff")
	}
	if !proposal.ProposalOnly || proposal.RuntimeActionAuthorized || proposal.FilesystemWriteAuthorized || proposal.FormalProfileWriteAuthorized || proposal.ModActivationAuthorized || proposal.LOOTExecutionAuthorized || proposal.LoadOrderApplyAuthorized || proposal.AutomaticReplacementAuthorized || proposal.AutomaticDeletionAuthorized || proposal.RuntimeSupervisorIntegrationAuthorized {
		return fmt.Errorf("canary proposal opens an unauthorized runtime or production boundary")
	}
	if len(proposal.Candidates) != len(bundle.Candidates) || len(proposal.Candidates) == 0 || len(proposal.Candidates) > ValidatedSinglePlanEnvelope {
		return fmt.Errorf("candidate coverage mismatch")
	}
	return nil
}

func runtimeEvidenceHandoffIdentity(handoff RuntimeEvidenceHandoff) string {
	copyHandoff := handoff
	copyHandoff.HandoffSHA256 = ""
	copyHandoff.Candidates = append([]RuntimeEvidenceCandidateRequest(nil), handoff.Candidates...)
	for index := range copyHandoff.Candidates {
		copyHandoff.Candidates[index].ObservationRequirements = append([]string(nil), copyHandoff.Candidates[index].ObservationRequirements...)
		sort.Strings(copyHandoff.Candidates[index].ObservationRequirements)
	}
	sort.Slice(copyHandoff.Candidates, func(i, j int) bool {
		return copyHandoff.Candidates[i].CandidateID < copyHandoff.Candidates[j].CandidateID
	})
	encoded, err := json.Marshal(copyHandoff)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
