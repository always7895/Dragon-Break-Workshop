package modexpansion

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/modlistplanner"
)

const (
	PressurePlanEvaluationBindingSchemaVersion = "modops.post-event181-pressure-plan-evaluation-time-binding.v2"
	EvaluationBoundCanaryProposalSchemaVersion = "modops.post-event181-evaluation-bound-canary-proposal.v2"
)

type PressurePlanEvaluationCandidateBinding struct {
	ID       string `json:"id"`
	Identity string `json:"identity"`
}

// PressurePlanEvaluationBinding is a post-Event181 overlay. It preserves the
// complete canonical payload whose digest is already stored in the immutable
// Event142 ExpansionPlan.SemanticInputSHA256, including the original request
// evaluation time. It does not replace or mutate the historical Event142 model.
type PressurePlanEvaluationBinding struct {
	SchemaVersion                    string                                   `json:"schema_version"`
	FeatureOntologySHA256            string                                   `json:"feature_ontology_sha256"`
	FoundationReferenceSHA256        string                                   `json:"foundation_reference_sha256"`
	BaselineSetGraphSHA256           string                                   `json:"baseline_set_graph_sha256"`
	ReplacementSetGraphSHA256        string                                   `json:"replacement_set_graph_sha256"`
	Request                          ExpansionRequest                         `json:"request"`
	CandidateBindings                []PressurePlanEvaluationCandidateBinding `json:"candidate_bindings"`
	PressureBoundExpansionPlanSHA256 string                                   `json:"pressure_bound_expansion_plan_sha256"`
	ExpansionSemanticInputSHA256     string                                   `json:"expansion_semantic_input_sha256"`
	EvaluationUnix                   int64                                    `json:"evaluation_unix"`
	DevelopmentOnly                  bool                                     `json:"development_only"`
	ProposalOnly                     bool                                     `json:"proposal_only"`
	ReadOnly                         bool                                     `json:"read_only"`
	RuntimeActionAuthorized          bool                                     `json:"runtime_action_authorized"`
	GameOrMO2AccessAuthorized        bool                                     `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized     bool                                     `json:"filesystem_mutation_authorized"`
	CapacityConsumptionAuthorized    bool                                     `json:"capacity_consumption_authorized"`
	BindingSHA256                    string                                   `json:"binding_sha256"`
}

// EvaluationBoundCanaryProposal is the only post-event output from this
// overlay that claims evaluation-time continuity. The embedded legacy proposal
// remains proposal-only and gains no runtime or mutation authority.
type EvaluationBoundCanaryProposal struct {
	SchemaVersion                       string                        `json:"schema_version"`
	PressurePlanEvaluationBindingSHA256 string                        `json:"pressure_plan_evaluation_binding_sha256"`
	CanaryProposal                      CanaryRollbackCleanupProposal `json:"canary_proposal"`
	EvaluationUnix                      int64                         `json:"evaluation_unix"`
	EvaluationTimeContinuityComplete    bool                          `json:"evaluation_time_continuity_complete"`
	ProposalOnly                        bool                          `json:"proposal_only"`
	RuntimeActionAuthorized             bool                          `json:"runtime_action_authorized"`
	GameOrMO2AccessAuthorized           bool                          `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized        bool                          `json:"filesystem_mutation_authorized"`
	CapacityConsumptionAuthorized       bool                          `json:"capacity_consumption_authorized"`
	BoundProposalSHA256                 string                        `json:"bound_proposal_sha256"`
}

func BuildPressurePlanEvaluationBinding(
	plan PressureBoundExpansionPlan,
	ontology FeatureOntology,
	foundation FoundationReference,
	baseline BaselineSetGraph,
	catalog modlistplanner.Catalog,
	adaptive []modlistplanner.AdaptiveEvidence,
	resources []ResourceEvidence,
	replacements ReplacementSetGraph,
	request ExpansionRequest,
) (PressurePlanEvaluationBinding, error) {
	if err := validatePressurePlanForCanary(plan); err != nil {
		return PressurePlanEvaluationBinding{}, fmt.Errorf("pressure-bound expansion plan: %w", err)
	}
	if err := validateEvent141InputSurface(catalog, adaptive); err != nil {
		return PressurePlanEvaluationBinding{}, err
	}
	candidates, adaptiveByID, resourcesByID, err := normalizeInputs(catalog, adaptive, resources, request.EvaluationUnix)
	if err != nil {
		return PressurePlanEvaluationBinding{}, err
	}
	if err := validateFeatureOntology(ontology, candidates, adaptiveByID); err != nil {
		return PressurePlanEvaluationBinding{}, fmt.Errorf("feature ontology: %w", err)
	}
	if err := validateBaselineSetGraph(baseline, candidates, adaptiveByID, resourcesByID); err != nil {
		return PressurePlanEvaluationBinding{}, fmt.Errorf("baseline set graph: %w", err)
	}
	if err := validateFoundationReference(foundation, ontology, baseline, candidates, adaptiveByID); err != nil {
		return PressurePlanEvaluationBinding{}, fmt.Errorf("foundation reference: %w", err)
	}
	if err := validateReplacementSetGraph(replacements, baseline, candidates, request.EvaluationUnix); err != nil {
		return PressurePlanEvaluationBinding{}, fmt.Errorf("replacement set graph: %w", err)
	}
	request, err = normalizeExpansionRequest(request, ontology, foundation, baseline, replacements)
	if err != nil {
		return PressurePlanEvaluationBinding{}, err
	}
	semanticSHA := expansionSemanticInputIdentity(baseline, replacements, request, candidates, adaptiveByID, resourcesByID)
	if semanticSHA != plan.ExpansionPlan.SemanticInputSHA256 {
		return PressurePlanEvaluationBinding{}, fmt.Errorf("canonical semantic input does not match the pressure-bound plan")
	}

	bindings := make([]PressurePlanEvaluationCandidateBinding, 0, len(candidates))
	for _, id := range sortedMapKeys(candidates) {
		bindings = append(bindings, PressurePlanEvaluationCandidateBinding{
			ID:       id,
			Identity: candidateIdentity(candidates[id], adaptiveByID[id], resourcesByID[id]),
		})
	}
	binding := PressurePlanEvaluationBinding{
		SchemaVersion:                    PressurePlanEvaluationBindingSchemaVersion,
		FeatureOntologySHA256:            request.FeatureOntologySHA256,
		FoundationReferenceSHA256:        request.FoundationReferenceSHA256,
		BaselineSetGraphSHA256:           baseline.GraphSHA256,
		ReplacementSetGraphSHA256:        replacements.GraphSHA256,
		Request:                          request,
		CandidateBindings:                bindings,
		PressureBoundExpansionPlanSHA256: plan.PlanSHA256,
		ExpansionSemanticInputSHA256:     semanticSHA,
		EvaluationUnix:                   request.EvaluationUnix,
		DevelopmentOnly:                  true,
		ProposalOnly:                     true,
		ReadOnly:                         true,
	}
	binding.BindingSHA256 = pressurePlanEvaluationBindingIdentity(binding)
	return binding, nil
}

func BuildEvaluationBoundCanaryProposal(plan PressureBoundExpansionPlan, binding PressurePlanEvaluationBinding, bundle CanaryReviewBundle) (EvaluationBoundCanaryProposal, error) {
	if err := validatePressurePlanEvaluationBinding(binding, plan); err != nil {
		return EvaluationBoundCanaryProposal{}, fmt.Errorf("pressure-plan evaluation binding: %w", err)
	}
	if bundle.EvaluationUnix != binding.EvaluationUnix {
		return EvaluationBoundCanaryProposal{}, fmt.Errorf("canary evaluation_unix is not the original pressure-plan request evaluation time")
	}
	proposal, err := BuildCanaryRollbackCleanupProposal(plan, bundle)
	if err != nil {
		return EvaluationBoundCanaryProposal{}, err
	}
	bound := EvaluationBoundCanaryProposal{
		SchemaVersion:                       EvaluationBoundCanaryProposalSchemaVersion,
		PressurePlanEvaluationBindingSHA256: binding.BindingSHA256,
		CanaryProposal:                      proposal,
		EvaluationUnix:                      binding.EvaluationUnix,
		EvaluationTimeContinuityComplete:    true,
		ProposalOnly:                        true,
	}
	bound.BoundProposalSHA256 = evaluationBoundCanaryProposalIdentity(bound)
	return bound, nil
}

func validatePressurePlanEvaluationBinding(binding PressurePlanEvaluationBinding, plan PressureBoundExpansionPlan) error {
	if err := validatePressurePlanForCanary(plan); err != nil {
		return err
	}
	if binding.SchemaVersion != PressurePlanEvaluationBindingSchemaVersion {
		return fmt.Errorf("unexpected schema %q", binding.SchemaVersion)
	}
	if !binding.DevelopmentOnly || !binding.ProposalOnly || !binding.ReadOnly || binding.RuntimeActionAuthorized || binding.GameOrMO2AccessAuthorized || binding.FilesystemMutationAuthorized || binding.CapacityConsumptionAuthorized {
		return fmt.Errorf("binding opens an unauthorized execution or capacity boundary")
	}
	if binding.PressureBoundExpansionPlanSHA256 != plan.PlanSHA256 || binding.ExpansionSemanticInputSHA256 != plan.ExpansionPlan.SemanticInputSHA256 {
		return fmt.Errorf("pressure-plan or semantic-input identity drift")
	}
	if binding.EvaluationUnix <= 0 || binding.Request.EvaluationUnix != binding.EvaluationUnix {
		return fmt.Errorf("evaluation time binding is invalid")
	}
	if binding.FeatureOntologySHA256 != binding.Request.FeatureOntologySHA256 || binding.FoundationReferenceSHA256 != binding.Request.FoundationReferenceSHA256 || binding.BaselineSetGraphSHA256 != binding.Request.BaselineSetGraphSHA256 || binding.ReplacementSetGraphSHA256 != binding.Request.ReplacementSetGraphSHA256 {
		return fmt.Errorf("request identity binding drift")
	}
	if len(binding.CandidateBindings) == 0 || len(binding.CandidateBindings) > ValidatedSinglePlanEnvelope {
		return fmt.Errorf("candidate binding coverage is invalid")
	}
	for index, candidate := range binding.CandidateBindings {
		if strings.TrimSpace(candidate.ID) != candidate.ID || candidate.ID == "" || !validUpperSHA256(candidate.Identity) {
			return fmt.Errorf("candidate binding %d is invalid", index)
		}
		if index > 0 && binding.CandidateBindings[index-1].ID >= candidate.ID {
			return fmt.Errorf("candidate bindings are not strictly canonical")
		}
	}
	if pressurePlanSemanticInputIdentityFromBinding(binding) != plan.ExpansionPlan.SemanticInputSHA256 {
		return fmt.Errorf("canonical semantic input payload drift")
	}
	if !validUpperSHA256(binding.BindingSHA256) || binding.BindingSHA256 != pressurePlanEvaluationBindingIdentity(binding) {
		return fmt.Errorf("binding_sha256 identity drift")
	}
	return nil
}

func pressurePlanSemanticInputIdentityFromBinding(binding PressurePlanEvaluationBinding) string {
	payload := struct {
		FeatureOntologySHA string                                   `json:"feature_ontology_sha256"`
		FoundationSHA      string                                   `json:"foundation_reference_sha256"`
		BaselineSHA        string                                   `json:"baseline_set_graph_sha256"`
		ReplacementSHA     string                                   `json:"replacement_set_graph_sha256"`
		Request            ExpansionRequest                         `json:"request"`
		Candidates         []PressurePlanEvaluationCandidateBinding `json:"candidate_bindings"`
	}{
		FeatureOntologySHA: binding.FeatureOntologySHA256,
		FoundationSHA:      binding.FoundationReferenceSHA256,
		BaselineSHA:        binding.BaselineSetGraphSHA256,
		ReplacementSHA:     binding.ReplacementSetGraphSHA256,
		Request:            binding.Request,
		Candidates:         binding.CandidateBindings,
	}
	return hashPressureEvaluationValue(payload)
}

func pressurePlanEvaluationBindingIdentity(binding PressurePlanEvaluationBinding) string {
	binding.BindingSHA256 = ""
	binding.CandidateBindings = append([]PressurePlanEvaluationCandidateBinding(nil), binding.CandidateBindings...)
	sort.Slice(binding.CandidateBindings, func(i, j int) bool { return binding.CandidateBindings[i].ID < binding.CandidateBindings[j].ID })
	return hashPressureEvaluationValue(binding)
}

func evaluationBoundCanaryProposalIdentity(proposal EvaluationBoundCanaryProposal) string {
	proposal.BoundProposalSHA256 = ""
	return hashPressureEvaluationValue(proposal)
}

func hashPressureEvaluationValue(value any) string {
	raw, err := json.Marshal(value)
	if err != nil {
		panic(err)
	}
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
