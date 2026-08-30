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
	CanaryReviewBundleSchemaVersion            = "modops.event142-canary-review-bundle.v1"
	CanaryRollbackCleanupProposalSchemaVersion = "modops.event142-canary-rollback-cleanup-proposal.v1"

	CanaryEffectCandidatePayload   = "candidate_payload"
	CanaryEffectGeneratedOutput    = "generated_output"
	CanaryEffectConfigurationDelta = "configuration_delta"
	CanaryEffectTemporaryState     = "temporary_state"

	CanaryRollbackRemoveCandidateDelta      = "remove_candidate_delta"
	CanaryRollbackRemoveGeneratedDelta      = "remove_generated_delta"
	CanaryRollbackRestoreBaselineConfig     = "restore_baseline_configuration"
	CanaryRollbackDiscardTemporaryState     = "discard_temporary_state"
	CanaryCleanupVerifyCandidateDeltaAbsent = "verify_candidate_delta_absent"
	CanaryCleanupVerifyGeneratedDeltaAbsent = "verify_generated_delta_absent"
	CanaryCleanupVerifyBaselineRestored     = "verify_baseline_configuration_restored"
	CanaryCleanupVerifyTemporaryStateAbsent = "verify_temporary_state_absent"

	maxCanaryEffectsPerCandidate            = 32
	maxCanaryObservationRequirementsPerItem = 16
	maxCanaryOpaqueIDLength                 = 128
)

var requiredCanaryObservationRequirements = []string{
	"critical_error_scan",
	"resource_pressure_observation",
	"rollback_recovery_check",
	"save_load_smoke",
	"startup_smoke",
}

type CanaryEffect struct {
	EffectID     string `json:"effect_id"`
	EffectKind   string `json:"effect_kind"`
	EffectSHA256 string `json:"effect_sha256"`
}

type CanaryDisposition struct {
	EffectID       string `json:"effect_id"`
	Strategy       string `json:"strategy"`
	EvidenceSHA256 string `json:"evidence_sha256"`
}

type CanaryCandidateReview struct {
	CandidateID             string              `json:"candidate_id"`
	CandidateIdentitySHA256 string              `json:"candidate_identity_sha256"`
	Effects                 []CanaryEffect      `json:"effects"`
	Rollback                []CanaryDisposition `json:"rollback"`
	Cleanup                 []CanaryDisposition `json:"cleanup"`
	ObservationRequirements []string            `json:"observation_requirements"`
	ProviderTrustState      string              `json:"provider_trust_state"`
	ObservedUnix            int64               `json:"observed_unix"`
	TTLSeconds              int64               `json:"ttl_seconds"`
	ReviewEvidenceSHA256    string              `json:"review_evidence_sha256"`
	Reviewed                bool                `json:"reviewed"`
	ReviewSHA256            string              `json:"review_sha256"`
}

type CanaryReviewBundle struct {
	SchemaVersion                    string                  `json:"schema_version"`
	PressureBoundExpansionPlanSHA256 string                  `json:"pressure_bound_expansion_plan_sha256"`
	EvaluationUnix                   int64                   `json:"evaluation_unix"`
	Candidates                       []CanaryCandidateReview `json:"candidates"`
	RuntimeEvidenceCollected         bool                    `json:"runtime_evidence_collected"`
	RuntimeActionPerformed           bool                    `json:"runtime_action_performed"`
	GameOrMO2ReadPerformed           bool                    `json:"game_or_mo2_read_performed"`
	FilesystemMutationPerformed      bool                    `json:"filesystem_mutation_performed"`
	ProviderCallsMade                bool                    `json:"provider_calls_made"`
	NetworkCallsMade                 bool                    `json:"network_calls_made"`
	BundleSHA256                     string                  `json:"bundle_sha256"`
}

type CanaryCandidateProposal struct {
	CandidateID             string              `json:"candidate_id"`
	CandidateIdentitySHA256 string              `json:"candidate_identity_sha256"`
	ReviewSHA256            string              `json:"review_sha256"`
	Effects                 []CanaryEffect      `json:"effects"`
	Rollback                []CanaryDisposition `json:"rollback"`
	Cleanup                 []CanaryDisposition `json:"cleanup"`
	ObservationRequirements []string            `json:"observation_requirements"`
}

type CanaryRollbackCleanupProposal struct {
	SchemaVersion                          string                    `json:"schema_version"`
	PressureBoundExpansionPlanSHA256       string                    `json:"pressure_bound_expansion_plan_sha256"`
	CanaryReviewBundleSHA256               string                    `json:"canary_review_bundle_sha256"`
	EvaluationUnix                         int64                     `json:"evaluation_unix"`
	Candidates                             []CanaryCandidateProposal `json:"candidates"`
	CandidateCoverageComplete              bool                      `json:"candidate_coverage_complete"`
	RollbackCoverageComplete               bool                      `json:"rollback_coverage_complete"`
	CleanupCoverageComplete                bool                      `json:"cleanup_coverage_complete"`
	RuntimeEvidenceRequired                bool                      `json:"runtime_evidence_required"`
	RuntimeEvidenceCollected               bool                      `json:"runtime_evidence_collected"`
	ProposalOnly                           bool                      `json:"proposal_only"`
	RuntimeActionAuthorized                bool                      `json:"runtime_action_authorized"`
	FilesystemWriteAuthorized              bool                      `json:"filesystem_write_authorized"`
	FormalProfileWriteAuthorized           bool                      `json:"formal_profile_write_authorized"`
	ModActivationAuthorized                bool                      `json:"mod_activation_authorized"`
	LOOTExecutionAuthorized                bool                      `json:"loot_execution_authorized"`
	LoadOrderApplyAuthorized               bool                      `json:"load_order_apply_authorized"`
	AutomaticReplacementAuthorized         bool                      `json:"automatic_replacement_authorized"`
	AutomaticDeletionAuthorized            bool                      `json:"automatic_deletion_authorized"`
	RuntimeSupervisorIntegrationAuthorized bool                      `json:"runtime_supervisor_integration_authorized"`
	ProposalSHA256                         string                    `json:"proposal_sha256"`
}

// BuildCanaryRollbackCleanupProposal validates an execution-neutral canary,
// rollback, and cleanup review bundle against the exact pressure-bound Event142
// expansion plan. It produces proposal metadata only. No runtime evidence is
// collected and no filesystem, game, MO2, provider, or network action is
// authorized by this function.
func BuildCanaryRollbackCleanupProposal(pressurePlan PressureBoundExpansionPlan, bundle CanaryReviewBundle) (CanaryRollbackCleanupProposal, error) {
	if err := validatePressurePlanForCanary(pressurePlan); err != nil {
		return CanaryRollbackCleanupProposal{}, fmt.Errorf("pressure-bound expansion plan: %w", err)
	}
	if err := validateCanaryReviewBundle(bundle, pressurePlan); err != nil {
		return CanaryRollbackCleanupProposal{}, fmt.Errorf("canary review bundle: %w", err)
	}

	reviews := append([]CanaryCandidateReview(nil), bundle.Candidates...)
	sort.Slice(reviews, func(i, j int) bool { return reviews[i].CandidateID < reviews[j].CandidateID })
	candidates := make([]CanaryCandidateProposal, 0, len(reviews))
	for _, review := range reviews {
		effects := append([]CanaryEffect(nil), review.Effects...)
		rollback := append([]CanaryDisposition(nil), review.Rollback...)
		cleanup := append([]CanaryDisposition(nil), review.Cleanup...)
		observations := append([]string(nil), review.ObservationRequirements...)
		sort.Slice(effects, func(i, j int) bool { return effects[i].EffectID < effects[j].EffectID })
		sort.Slice(rollback, func(i, j int) bool { return rollback[i].EffectID < rollback[j].EffectID })
		sort.Slice(cleanup, func(i, j int) bool { return cleanup[i].EffectID < cleanup[j].EffectID })
		sort.Strings(observations)
		candidates = append(candidates, CanaryCandidateProposal{
			CandidateID:             review.CandidateID,
			CandidateIdentitySHA256: review.CandidateIdentitySHA256,
			ReviewSHA256:            review.ReviewSHA256,
			Effects:                 effects,
			Rollback:                rollback,
			Cleanup:                 cleanup,
			ObservationRequirements: observations,
		})
	}

	proposal := CanaryRollbackCleanupProposal{
		SchemaVersion:                    CanaryRollbackCleanupProposalSchemaVersion,
		PressureBoundExpansionPlanSHA256: pressurePlan.PlanSHA256,
		CanaryReviewBundleSHA256:         bundle.BundleSHA256,
		EvaluationUnix:                   bundle.EvaluationUnix,
		Candidates:                       candidates,
		CandidateCoverageComplete:        true,
		RollbackCoverageComplete:         true,
		CleanupCoverageComplete:          true,
		RuntimeEvidenceRequired:          true,
		RuntimeEvidenceCollected:         false,
		ProposalOnly:                     true,
	}
	proposal.ProposalSHA256 = canaryProposalIdentity(proposal)
	return proposal, nil
}

func validatePressurePlanForCanary(plan PressureBoundExpansionPlan) error {
	if plan.SchemaVersion != PressureBoundExpansionPlanSchemaVersion || plan.ExpansionPlan.SchemaVersion != ExpansionPlanSchemaVersion {
		return fmt.Errorf("unexpected schema")
	}
	if err := validateEmbeddedExpansionPlanForCanary(plan.ExpansionPlan); err != nil {
		return err
	}
	if !plan.ProposalOnly || !plan.EvidenceComplete || !plan.SceneResidencyModelComplete || !plan.ShaderCacheCostModelComplete || !plan.VisualProfileVRAMCostModelComplete {
		return fmt.Errorf("pressure-bound proposal is incomplete")
	}
	if plan.RealRuntimeQualificationClaimed || plan.SyntheticCapacityQualificationClaimed || plan.RuntimeSupervisorIntegrationAuthorized {
		return fmt.Errorf("upstream pressure plan opens an unauthorized qualification or runtime boundary")
	}
	if !plan.ExpansionPlan.ProposalOnly || plan.ExpansionPlan.AutomaticReplacementAuthorized || plan.ExpansionPlan.AutomaticDeletionAuthorized || plan.ExpansionPlan.FormalProfileWriteAuthorized || plan.ExpansionPlan.ModActivationAuthorized || plan.ExpansionPlan.LOOTExecutionAuthorized || plan.ExpansionPlan.LoadOrderApplyAuthorized || plan.ExpansionPlan.FilesystemWriteAuthorized || plan.ExpansionPlan.NetworkCallsAuthorized || plan.ExpansionPlan.RuntimeSupervisorIntegration {
		return fmt.Errorf("upstream expansion plan opens an unauthorized execution boundary")
	}
	if !plan.ExpansionPlan.RequiredFeatureCoverageComplete || !plan.ExpansionPlan.RequiredDomainCoverageComplete || !plan.ExpansionPlan.BaselineRetainedExactly || !plan.ExpansionPlan.CompleteCandidateAccounting {
		return fmt.Errorf("upstream expansion plan is not fully admissible")
	}
	if len(plan.ExpansionPlan.Added) == 0 || len(plan.ExpansionPlan.Added) > ValidatedSinglePlanEnvelope {
		return fmt.Errorf("canary proposal requires a non-empty bounded expansion delta")
	}
	if !validUpperSHA256(plan.HardwarePressureSHA256) || !validUpperSHA256(plan.DetailedResourceEvidenceSetSHA256) || !validUpperSHA256(plan.PlanSHA256) {
		return fmt.Errorf("upstream evidence identity is invalid")
	}
	if plan.PlanSHA256 != pressureBoundExpansionPlanIdentity(plan) {
		return fmt.Errorf("pressure-bound plan identity drift")
	}
	return nil
}

func validateEmbeddedExpansionPlanForCanary(plan ExpansionPlan) error {
	if !validUpperSHA256(plan.SemanticInputSHA256) || !validUpperSHA256(plan.PlanSHA256) || plan.PlanSHA256 != expansionPlanIdentity(plan) {
		return fmt.Errorf("embedded expansion plan identity drift")
	}
	solver := plan.Solver
	if solver == nil {
		return fmt.Errorf("embedded expansion solver evidence is missing")
	}
	if solver.SchemaVersion != ExpansionSolverSchemaVersion || solver.Algorithm != ExpansionSolverAlgorithm {
		return fmt.Errorf("embedded expansion solver schema or algorithm drift")
	}
	if solver.EvaluationBudget <= 0 || solver.RepairAttemptBudget <= 0 || solver.ExclusionReferenceBudget <= 0 || solver.ExclusionByteBudget <= 0 {
		return fmt.Errorf("embedded expansion solver has invalid resource budgets")
	}
	if solver.EvaluationsUsed <= 0 || solver.EvaluationsUsed > solver.EvaluationBudget ||
		solver.RepairAttemptsUsed <= 0 || solver.RepairAttemptsUsed > solver.RepairAttemptBudget ||
		solver.ExclusionReferencesUsed < 0 || solver.ExclusionReferencesUsed > solver.ExclusionReferenceBudget ||
		solver.ExclusionBytesUsed < 0 || solver.ExclusionBytesUsed > solver.ExclusionByteBudget {
		return fmt.Errorf("embedded expansion solver usage is outside its bounded budget")
	}
	if solver.BudgetExhausted || !solver.SearchCompleted || !solver.FeasibleSolutionFound {
		return fmt.Errorf("embedded expansion solver did not complete with a feasible bounded result")
	}
	if !plan.CompleteCandidateAccounting || !solver.CompleteCandidateAccounting {
		return fmt.Errorf("embedded expansion solver candidate accounting is incomplete")
	}
	if solver.GlobalOptimalityProven || solver.GlobalOptimalityClaimed || solver.RealRuntimeQualificationClaimed || solver.SyntheticCapacityQualificationClaimed {
		return fmt.Errorf("embedded expansion solver opens an unproven optimization or qualification boundary")
	}
	return nil
}

func validateCanaryReviewBundle(bundle CanaryReviewBundle, plan PressureBoundExpansionPlan) error {
	if bundle.SchemaVersion != CanaryReviewBundleSchemaVersion {
		return fmt.Errorf("unexpected schema %q", bundle.SchemaVersion)
	}
	if bundle.PressureBoundExpansionPlanSHA256 != plan.PlanSHA256 {
		return fmt.Errorf("pressure-bound expansion plan binding drift")
	}
	if bundle.EvaluationUnix <= 0 {
		return fmt.Errorf("evaluation_unix must be positive")
	}
	if bundle.RuntimeEvidenceCollected || bundle.RuntimeActionPerformed || bundle.GameOrMO2ReadPerformed || bundle.FilesystemMutationPerformed || bundle.ProviderCallsMade || bundle.NetworkCallsMade {
		return fmt.Errorf("execution-neutral review bundle contains performed runtime, filesystem, provider, or network activity")
	}
	if len(bundle.Candidates) != len(plan.ExpansionPlan.Added) || len(bundle.Candidates) == 0 || len(bundle.Candidates) > ValidatedSinglePlanEnvelope {
		return fmt.Errorf("candidate review coverage mismatch")
	}

	added := make(map[string]ExpansionAdd, len(plan.ExpansionPlan.Added))
	for _, item := range plan.ExpansionPlan.Added {
		if _, exists := added[item.CandidateID]; exists {
			return fmt.Errorf("duplicate upstream added candidate %q", item.CandidateID)
		}
		added[item.CandidateID] = item
	}
	seen := make(map[string]struct{}, len(bundle.Candidates))
	for index, review := range bundle.Candidates {
		if !validOpaqueCanaryID(review.CandidateID) {
			return fmt.Errorf("candidate review %d has invalid candidate_id", index)
		}
		upstream, ok := added[review.CandidateID]
		if !ok {
			return fmt.Errorf("candidate review %d references candidate outside the expansion delta", index)
		}
		if _, exists := seen[review.CandidateID]; exists {
			return fmt.Errorf("duplicate candidate review for %q", review.CandidateID)
		}
		seen[review.CandidateID] = struct{}{}
		if review.CandidateIdentitySHA256 != upstream.CandidateIdentitySHA256 {
			return fmt.Errorf("candidate %q identity drift", review.CandidateID)
		}
		if err := validateCanaryCandidateReview(review, bundle.EvaluationUnix); err != nil {
			return fmt.Errorf("candidate %q: %w", review.CandidateID, err)
		}
	}
	if len(seen) != len(added) {
		return fmt.Errorf("candidate review coverage incomplete")
	}
	if !validUpperSHA256(bundle.BundleSHA256) || bundle.BundleSHA256 != canaryReviewBundleIdentity(bundle) {
		return fmt.Errorf("bundle_sha256 identity drift")
	}
	return nil
}

func validateCanaryCandidateReview(review CanaryCandidateReview, evaluationUnix int64) error {
	if !validUpperSHA256(review.CandidateIdentitySHA256) {
		return fmt.Errorf("candidate identity is invalid")
	}
	if err := validateProviderEvidence(review.ProviderTrustState, review.ObservedUnix, review.TTLSeconds, review.ReviewEvidenceSHA256, review.Reviewed, evaluationUnix); err != nil {
		return fmt.Errorf("review evidence: %w", err)
	}
	if len(review.Effects) == 0 || len(review.Effects) > maxCanaryEffectsPerCandidate {
		return fmt.Errorf("effect count outside bounded range")
	}
	byEffect := make(map[string]CanaryEffect, len(review.Effects))
	for _, effect := range review.Effects {
		if !validOpaqueCanaryID(effect.EffectID) {
			return fmt.Errorf("invalid effect_id %q", effect.EffectID)
		}
		if _, exists := byEffect[effect.EffectID]; exists {
			return fmt.Errorf("duplicate effect_id %q", effect.EffectID)
		}
		if !validCanaryEffectKind(effect.EffectKind) {
			return fmt.Errorf("unsupported effect_kind %q", effect.EffectKind)
		}
		if !validUpperSHA256(effect.EffectSHA256) {
			return fmt.Errorf("effect %q has invalid identity", effect.EffectID)
		}
		byEffect[effect.EffectID] = effect
	}
	if err := validateDispositionCoverage("rollback", review.Rollback, byEffect, expectedRollbackStrategy); err != nil {
		return err
	}
	if err := validateDispositionCoverage("cleanup", review.Cleanup, byEffect, expectedCleanupStrategy); err != nil {
		return err
	}
	if err := validateObservationRequirements(review.ObservationRequirements); err != nil {
		return err
	}
	if !validUpperSHA256(review.ReviewSHA256) || review.ReviewSHA256 != canaryCandidateReviewIdentity(review) {
		return fmt.Errorf("review_sha256 identity drift")
	}
	return nil
}

func validateDispositionCoverage(label string, dispositions []CanaryDisposition, effects map[string]CanaryEffect, strategyFor func(string) string) error {
	if len(dispositions) != len(effects) {
		return fmt.Errorf("%s coverage mismatch", label)
	}
	seen := make(map[string]struct{}, len(dispositions))
	for _, disposition := range dispositions {
		effect, ok := effects[disposition.EffectID]
		if !ok {
			return fmt.Errorf("%s references unknown effect %q", label, disposition.EffectID)
		}
		if _, exists := seen[disposition.EffectID]; exists {
			return fmt.Errorf("duplicate %s disposition for %q", label, disposition.EffectID)
		}
		seen[disposition.EffectID] = struct{}{}
		expected := strategyFor(effect.EffectKind)
		if expected == "" || disposition.Strategy != expected {
			return fmt.Errorf("%s strategy mismatch for effect %q", label, disposition.EffectID)
		}
		if !validUpperSHA256(disposition.EvidenceSHA256) {
			return fmt.Errorf("%s evidence identity invalid for effect %q", label, disposition.EffectID)
		}
	}
	return nil
}

func validateObservationRequirements(requirements []string) error {
	if len(requirements) < len(requiredCanaryObservationRequirements) || len(requirements) > maxCanaryObservationRequirementsPerItem {
		return fmt.Errorf("observation requirement count outside bounded range")
	}
	seen := make(map[string]struct{}, len(requirements))
	for _, requirement := range requirements {
		if !validCanaryObservationRequirement(requirement) {
			return fmt.Errorf("unsupported observation requirement %q", requirement)
		}
		if _, exists := seen[requirement]; exists {
			return fmt.Errorf("duplicate observation requirement %q", requirement)
		}
		seen[requirement] = struct{}{}
	}
	for _, required := range requiredCanaryObservationRequirements {
		if _, ok := seen[required]; !ok {
			return fmt.Errorf("missing required observation %q", required)
		}
	}
	return nil
}

func validOpaqueCanaryID(value string) bool {
	if value == "" || len(value) > maxCanaryOpaqueIDLength || strings.TrimSpace(value) != value {
		return false
	}
	for index, r := range value {
		if (r >= 'a' && r <= 'z') || (r >= 'A' && r <= 'Z') || (r >= '0' && r <= '9') || (index > 0 && (r == '.' || r == '_' || r == '-')) {
			continue
		}
		return false
	}
	return true
}

func validCanaryEffectKind(kind string) bool {
	switch kind {
	case CanaryEffectCandidatePayload, CanaryEffectGeneratedOutput, CanaryEffectConfigurationDelta, CanaryEffectTemporaryState:
		return true
	default:
		return false
	}
}

func expectedRollbackStrategy(kind string) string {
	switch kind {
	case CanaryEffectCandidatePayload:
		return CanaryRollbackRemoveCandidateDelta
	case CanaryEffectGeneratedOutput:
		return CanaryRollbackRemoveGeneratedDelta
	case CanaryEffectConfigurationDelta:
		return CanaryRollbackRestoreBaselineConfig
	case CanaryEffectTemporaryState:
		return CanaryRollbackDiscardTemporaryState
	default:
		return ""
	}
}

func expectedCleanupStrategy(kind string) string {
	switch kind {
	case CanaryEffectCandidatePayload:
		return CanaryCleanupVerifyCandidateDeltaAbsent
	case CanaryEffectGeneratedOutput:
		return CanaryCleanupVerifyGeneratedDeltaAbsent
	case CanaryEffectConfigurationDelta:
		return CanaryCleanupVerifyBaselineRestored
	case CanaryEffectTemporaryState:
		return CanaryCleanupVerifyTemporaryStateAbsent
	default:
		return ""
	}
}

func validCanaryObservationRequirement(requirement string) bool {
	switch requirement {
	case "critical_error_scan", "resource_pressure_observation", "rollback_recovery_check", "save_load_smoke", "startup_smoke", "script_health_check", "visual_integrity_check":
		return true
	default:
		return false
	}
}

func canaryCandidateReviewIdentity(review CanaryCandidateReview) string {
	copyReview := review
	copyReview.ReviewSHA256 = ""
	copyReview.Effects = append([]CanaryEffect(nil), review.Effects...)
	copyReview.Rollback = append([]CanaryDisposition(nil), review.Rollback...)
	copyReview.Cleanup = append([]CanaryDisposition(nil), review.Cleanup...)
	copyReview.ObservationRequirements = append([]string(nil), review.ObservationRequirements...)
	sort.Slice(copyReview.Effects, func(i, j int) bool { return copyReview.Effects[i].EffectID < copyReview.Effects[j].EffectID })
	sort.Slice(copyReview.Rollback, func(i, j int) bool { return copyReview.Rollback[i].EffectID < copyReview.Rollback[j].EffectID })
	sort.Slice(copyReview.Cleanup, func(i, j int) bool { return copyReview.Cleanup[i].EffectID < copyReview.Cleanup[j].EffectID })
	sort.Strings(copyReview.ObservationRequirements)
	return hashCanaryValue(copyReview)
}

func canaryReviewBundleIdentity(bundle CanaryReviewBundle) string {
	copyBundle := bundle
	copyBundle.BundleSHA256 = ""
	copyBundle.Candidates = append([]CanaryCandidateReview(nil), bundle.Candidates...)
	for index := range copyBundle.Candidates {
		review := &copyBundle.Candidates[index]
		review.Effects = append([]CanaryEffect(nil), review.Effects...)
		review.Rollback = append([]CanaryDisposition(nil), review.Rollback...)
		review.Cleanup = append([]CanaryDisposition(nil), review.Cleanup...)
		review.ObservationRequirements = append([]string(nil), review.ObservationRequirements...)
		sort.Slice(review.Effects, func(i, j int) bool { return review.Effects[i].EffectID < review.Effects[j].EffectID })
		sort.Slice(review.Rollback, func(i, j int) bool { return review.Rollback[i].EffectID < review.Rollback[j].EffectID })
		sort.Slice(review.Cleanup, func(i, j int) bool { return review.Cleanup[i].EffectID < review.Cleanup[j].EffectID })
		sort.Strings(review.ObservationRequirements)
	}
	sort.Slice(copyBundle.Candidates, func(i, j int) bool {
		return copyBundle.Candidates[i].CandidateID < copyBundle.Candidates[j].CandidateID
	})
	return hashCanaryValue(copyBundle)
}

func canaryProposalIdentity(proposal CanaryRollbackCleanupProposal) string {
	copyProposal := proposal
	copyProposal.ProposalSHA256 = ""
	copyProposal.Candidates = append([]CanaryCandidateProposal(nil), proposal.Candidates...)
	for index := range copyProposal.Candidates {
		candidate := &copyProposal.Candidates[index]
		candidate.Effects = append([]CanaryEffect(nil), candidate.Effects...)
		candidate.Rollback = append([]CanaryDisposition(nil), candidate.Rollback...)
		candidate.Cleanup = append([]CanaryDisposition(nil), candidate.Cleanup...)
		candidate.ObservationRequirements = append([]string(nil), candidate.ObservationRequirements...)
		sort.Slice(candidate.Effects, func(i, j int) bool { return candidate.Effects[i].EffectID < candidate.Effects[j].EffectID })
		sort.Slice(candidate.Rollback, func(i, j int) bool { return candidate.Rollback[i].EffectID < candidate.Rollback[j].EffectID })
		sort.Slice(candidate.Cleanup, func(i, j int) bool { return candidate.Cleanup[i].EffectID < candidate.Cleanup[j].EffectID })
		sort.Strings(candidate.ObservationRequirements)
	}
	sort.Slice(copyProposal.Candidates, func(i, j int) bool {
		return copyProposal.Candidates[i].CandidateID < copyProposal.Candidates[j].CandidateID
	})
	return hashCanaryValue(copyProposal)
}

func hashCanaryValue(value any) string {
	encoded, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(encoded)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
