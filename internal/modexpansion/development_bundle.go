package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"sort"
	"strings"
)

const DevelopmentPlanningBundleSchemaVersion = "modops.event142-development-planning-bundle.v1"

type DevelopmentPlanningCandidateBinding struct {
	CandidateID             string `json:"candidate_id"`
	CandidateIdentitySHA256 string `json:"candidate_identity_sha256"`
	CanaryReviewSHA256      string `json:"canary_review_sha256"`
}

type DevelopmentPlanningBundle struct {
	SchemaVersion                          string                                `json:"schema_version"`
	PressureBoundExpansionPlanSHA256       string                                `json:"pressure_bound_expansion_plan_sha256"`
	ExpansionPlanSHA256                    string                                `json:"expansion_plan_sha256"`
	HardwarePressureSHA256                 string                                `json:"hardware_pressure_sha256"`
	DetailedResourceEvidenceSetSHA256      string                                `json:"detailed_resource_evidence_set_sha256"`
	CanaryRollbackCleanupProposalSHA256    string                                `json:"canary_rollback_cleanup_proposal_sha256"`
	CanaryReviewBundleSHA256               string                                `json:"canary_review_bundle_sha256"`
	EvaluationUnix                         int64                                 `json:"evaluation_unix"`
	Candidates                             []DevelopmentPlanningCandidateBinding `json:"candidates"`
	CandidateCoverageComplete              bool                                  `json:"candidate_coverage_complete"`
	PressureEvidenceBound                  bool                                  `json:"pressure_evidence_bound"`
	CanaryReviewBundleRevalidated          bool                                  `json:"canary_review_bundle_revalidated"`
	CanaryRollbackCleanupBound             bool                                  `json:"canary_rollback_cleanup_bound"`
	RuntimeEvidenceRequired                bool                                  `json:"runtime_evidence_required"`
	RuntimeEvidenceCollected               bool                                  `json:"runtime_evidence_collected"`
	ProposalOnly                           bool                                  `json:"proposal_only"`
	GameOrMO2ReadAuthorized                bool                                  `json:"game_or_mo2_read_authorized"`
	FilesystemWriteAuthorized              bool                                  `json:"filesystem_write_authorized"`
	ProviderCallsAuthorized                bool                                  `json:"provider_calls_authorized"`
	NetworkCallsAuthorized                 bool                                  `json:"network_calls_authorized"`
	RuntimeActionAuthorized                bool                                  `json:"runtime_action_authorized"`
	FormalProfileWriteAuthorized           bool                                  `json:"formal_profile_write_authorized"`
	ModActivationAuthorized                bool                                  `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                bool                                  `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized               bool                                  `json:"load_order_apply_authorized"`
	AutomaticReplacementAuthorized         bool                                  `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized            bool                                  `json:"automatic_deletion_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool                                  `json:"runtime_supervisor_integration_authorized"`
	ProductionScopeIncluded                bool                                  `json:"production_scope_included"`
	BundleSHA256                           string                                `json:"bundle_sha256"`
}

// BuildEvent142DevelopmentPlanningBundle chains the independently validated
// pressure-bound expansion and canary/rollback/cleanup proposal surfaces by
// exact semantic identities. It also revalidates the complete canary review
// bundle and requires it to rebuild the exact supplied canary proposal. The
// result is execution-neutral development metadata only; it does not collect
// runtime evidence or authorize any runtime, filesystem, game, MO2, provider,
// network, replacement, deletion, or production action.
func BuildEvent142DevelopmentPlanningBundle(pressurePlan PressureBoundExpansionPlan, canaryReviewBundle CanaryReviewBundle, canaryProposal CanaryRollbackCleanupProposal) (DevelopmentPlanningBundle, error) {
	if err := validatePressurePlanForCanary(pressurePlan); err != nil {
		return DevelopmentPlanningBundle{}, fmt.Errorf("pressure-bound expansion plan: %w", err)
	}
	rebuiltCanaryProposal, err := BuildCanaryRollbackCleanupProposal(pressurePlan, canaryReviewBundle)
	if err != nil {
		return DevelopmentPlanningBundle{}, fmt.Errorf("canary review bundle: %w", err)
	}
	if err := validateCanaryProposalForDevelopmentBundle(canaryProposal, pressurePlan); err != nil {
		return DevelopmentPlanningBundle{}, fmt.Errorf("canary rollback cleanup proposal: %w", err)
	}
	if rebuiltCanaryProposal.ProposalSHA256 != canaryProposal.ProposalSHA256 || rebuiltCanaryProposal.CanaryReviewBundleSHA256 != canaryProposal.CanaryReviewBundleSHA256 || rebuiltCanaryProposal.EvaluationUnix != canaryProposal.EvaluationUnix {
		return DevelopmentPlanningBundle{}, fmt.Errorf("canary proposal does not match the revalidated review bundle")
	}

	candidates := make([]DevelopmentPlanningCandidateBinding, 0, len(canaryProposal.Candidates))
	for _, candidate := range canaryProposal.Candidates {
		candidates = append(candidates, DevelopmentPlanningCandidateBinding{
			CandidateID:             candidate.CandidateID,
			CandidateIdentitySHA256: candidate.CandidateIdentitySHA256,
			CanaryReviewSHA256:      candidate.ReviewSHA256,
		})
	}
	sort.Slice(candidates, func(i, j int) bool { return candidates[i].CandidateID < candidates[j].CandidateID })

	bundle := DevelopmentPlanningBundle{
		SchemaVersion:                       DevelopmentPlanningBundleSchemaVersion,
		PressureBoundExpansionPlanSHA256:    pressurePlan.PlanSHA256,
		ExpansionPlanSHA256:                 pressurePlan.ExpansionPlan.PlanSHA256,
		HardwarePressureSHA256:              pressurePlan.HardwarePressureSHA256,
		DetailedResourceEvidenceSetSHA256:   pressurePlan.DetailedResourceEvidenceSetSHA256,
		CanaryRollbackCleanupProposalSHA256: canaryProposal.ProposalSHA256,
		CanaryReviewBundleSHA256:            canaryProposal.CanaryReviewBundleSHA256,
		EvaluationUnix:                      canaryProposal.EvaluationUnix,
		Candidates:                          candidates,
		CandidateCoverageComplete:           true,
		PressureEvidenceBound:               true,
		CanaryReviewBundleRevalidated:       true,
		CanaryRollbackCleanupBound:          true,
		RuntimeEvidenceRequired:             true,
		RuntimeEvidenceCollected:            false,
		ProposalOnly:                        true,
	}
	bundle.BundleSHA256 = developmentPlanningBundleIdentity(bundle)
	return bundle, nil
}

func validateCanaryProposalForDevelopmentBundle(proposal CanaryRollbackCleanupProposal, pressurePlan PressureBoundExpansionPlan) error {
	if proposal.SchemaVersion != CanaryRollbackCleanupProposalSchemaVersion {
		return fmt.Errorf("unexpected schema %q", proposal.SchemaVersion)
	}
	if proposal.PressureBoundExpansionPlanSHA256 != pressurePlan.PlanSHA256 {
		return fmt.Errorf("pressure-bound expansion plan binding drift")
	}
	if proposal.EvaluationUnix <= 0 {
		return fmt.Errorf("evaluation_unix must be positive")
	}
	if !validUpperSHA256(proposal.CanaryReviewBundleSHA256) || !validUpperSHA256(proposal.ProposalSHA256) {
		return fmt.Errorf("canary evidence/proposal identity is invalid")
	}
	if proposal.ProposalSHA256 != canaryProposalIdentity(proposal) {
		return fmt.Errorf("proposal_sha256 identity drift")
	}
	if !proposal.CandidateCoverageComplete || !proposal.RollbackCoverageComplete || !proposal.CleanupCoverageComplete || !proposal.RuntimeEvidenceRequired {
		return fmt.Errorf("canary proposal coverage or future-runtime-evidence requirement is incomplete")
	}
	if proposal.RuntimeEvidenceCollected {
		return fmt.Errorf("runtime evidence is outside this execution-neutral development bundle")
	}
	if !proposal.ProposalOnly || proposal.RuntimeActionAuthorized || proposal.FilesystemWriteAuthorized || proposal.FormalProfileWriteAuthorized || proposal.ModActivationAuthorized || proposal.LOOTExecutionAuthorized || proposal.LoadOrderApplyAuthorized || proposal.AutomaticReplacementAuthorized || proposal.AutomaticDeletionAuthorized || proposal.RuntimeSupervisorIntegrationAuthorized {
		return fmt.Errorf("canary proposal opens an unauthorized runtime or production boundary")
	}
	if len(proposal.Candidates) == 0 || len(proposal.Candidates) > ValidatedSinglePlanEnvelope || len(proposal.Candidates) != len(pressurePlan.ExpansionPlan.Added) {
		return fmt.Errorf("candidate coverage mismatch")
	}

	added := make(map[string]ExpansionAdd, len(pressurePlan.ExpansionPlan.Added))
	for _, candidate := range pressurePlan.ExpansionPlan.Added {
		if _, exists := added[candidate.CandidateID]; exists {
			return fmt.Errorf("duplicate upstream added candidate %q", candidate.CandidateID)
		}
		added[candidate.CandidateID] = candidate
	}
	seen := make(map[string]struct{}, len(proposal.Candidates))
	for index, candidate := range proposal.Candidates {
		if !validOpaqueCanaryID(candidate.CandidateID) {
			return fmt.Errorf("candidate %d has invalid candidate_id", index)
		}
		upstream, ok := added[candidate.CandidateID]
		if !ok {
			return fmt.Errorf("candidate %q is outside the pressure-bound expansion delta", candidate.CandidateID)
		}
		if _, exists := seen[candidate.CandidateID]; exists {
			return fmt.Errorf("duplicate canary candidate %q", candidate.CandidateID)
		}
		seen[candidate.CandidateID] = struct{}{}
		if candidate.CandidateIdentitySHA256 != upstream.CandidateIdentitySHA256 || !validUpperSHA256(candidate.CandidateIdentitySHA256) {
			return fmt.Errorf("candidate %q identity drift", candidate.CandidateID)
		}
		if !validUpperSHA256(candidate.ReviewSHA256) {
			return fmt.Errorf("candidate %q review identity is invalid", candidate.CandidateID)
		}
		if err := validateCanaryCandidateProposalForDevelopmentBundle(candidate); err != nil {
			return fmt.Errorf("candidate %q: %w", candidate.CandidateID, err)
		}
	}
	if len(seen) != len(added) {
		return fmt.Errorf("candidate coverage incomplete")
	}
	return nil
}

func validateCanaryCandidateProposalForDevelopmentBundle(candidate CanaryCandidateProposal) error {
	if len(candidate.Effects) == 0 || len(candidate.Effects) > maxCanaryEffectsPerCandidate {
		return fmt.Errorf("effect count outside bounded range")
	}
	byEffect := make(map[string]CanaryEffect, len(candidate.Effects))
	for _, effect := range candidate.Effects {
		if !validOpaqueCanaryID(effect.EffectID) || !validCanaryEffectKind(effect.EffectKind) || !validUpperSHA256(effect.EffectSHA256) {
			return fmt.Errorf("invalid effect %q", effect.EffectID)
		}
		if _, exists := byEffect[effect.EffectID]; exists {
			return fmt.Errorf("duplicate effect_id %q", effect.EffectID)
		}
		byEffect[effect.EffectID] = effect
	}
	if err := validateDispositionCoverage("rollback", candidate.Rollback, byEffect, expectedRollbackStrategy); err != nil {
		return err
	}
	if err := validateDispositionCoverage("cleanup", candidate.Cleanup, byEffect, expectedCleanupStrategy); err != nil {
		return err
	}
	if err := validateObservationRequirements(candidate.ObservationRequirements); err != nil {
		return err
	}
	return nil
}

func developmentPlanningBundleIdentity(bundle DevelopmentPlanningBundle) string {
	copyBundle := bundle
	copyBundle.BundleSHA256 = ""
	copyBundle.Candidates = append([]DevelopmentPlanningCandidateBinding(nil), bundle.Candidates...)
	sort.Slice(copyBundle.Candidates, func(i, j int) bool {
		return copyBundle.Candidates[i].CandidateID < copyBundle.Candidates[j].CandidateID
	})
	encoded, err := json.Marshal(copyBundle)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
