package actionanimationscenariorunner

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"reflect"
	"regexp"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/gamecanarysupervisor"
)

const (
	SchemaVersion = "modops.event180-action-animation-scenario-runner-plan.v1"

	ModelScopeSyntheticIsolated   = "SYNTHETIC_ISOLATED_ONLY"
	RuntimeEvidenceUnknown        = "RUNTIME_UNKNOWN"
	ExternalAuthorizationRequired = "EXTERNAL_AUTHORIZATION_REQUIRED"
	PhaseBRealEvidenceOutstanding = "OUTSTANDING_NOT_SUBSTITUTED"

	MaxRawPlanBytes     = 512 * 1024
	MaxScenarioDuration = 60_000
	MaxTotalBudget      = 300_000
)

const (
	CategoryLocomotion     = "LOCOMOTION"
	CategoryDodge          = "DODGE"
	CategorySprint         = "SPRINT"
	CategoryCombat         = "COMBAT"
	CategoryCasting        = "CASTING"
	CategoryInteraction    = "INTERACTION"
	CategoryCamera         = "CAMERA"
	CategoryFrameworkEvent = "FRAMEWORK_EVENT"
)

var (
	opaqueIDPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.-]{15,127}$`)
	tokenPattern    = regexp.MustCompile(`^[A-Z][A-Z0-9_]{2,63}$`)
	shaPattern      = regexp.MustCompile(`^[0-9a-f]{64}$`)
)

type Spec struct {
	ScenarioSetID                  string
	BehaviorEngineID               string
	BehaviorEngineVersionID        string
	BehaviorOutputManifestSHA256   string
	AnimationPackageManifestSHA256 string
	SkeletonManifestSHA256         string
	AnimationGraphManifestSHA256   string
	CameraContextID                string
	InputContextID                 string
	PapyrusLogContractSHA256       string
	CrashLogContractSHA256         string
	Scenarios                      []ScenarioSpec
}

type ScenarioSpec struct {
	ScenarioID           string
	Category             string
	SubjectID            string
	InputProfileID       string
	Steps                []StepSpec
	ExpectedEvents       []string
	MaxDurationMS        int
	GraphSettleTimeoutMS int
}

type StepSpec struct {
	Action             string
	ExpectedGraphState string
	TimeoutMS          int
}

type PhaseEBinding struct {
	PlanDocumentSHA256             string `json:"plan_document_sha256"`
	PlanSealSHA256                 string `json:"plan_seal_sha256"`
	TransactionID                  string `json:"transaction_id"`
	ProcessTreeID                  string `json:"process_tree_id"`
	DisposableProfileNamespaceID   string `json:"disposable_profile_namespace_id"`
	DisposableSaveNamespaceID      string `json:"disposable_save_namespace_id"`
	WindowContextID                string `json:"window_context_id"`
	DisplayContextID               string `json:"display_context_id"`
	InputContextID                 string `json:"input_context_id"`
	ProtectedProfileManifestSHA256 string `json:"protected_profile_manifest_sha256"`
	ProtectedSaveManifestSHA256    string `json:"protected_save_manifest_sha256"`
	RollbackPlanSHA256             string `json:"rollback_plan_sha256"`
	ReplayKeySHA256                string `json:"replay_key_sha256"`
	RuntimeEvidenceStatus          string `json:"runtime_evidence_status"`
	DisposableIsolationRequired    bool   `json:"disposable_isolation_required"`
	ExclusiveOwnershipRequired     bool   `json:"exclusive_ownership_required"`
	ProtectedStateNoDriftRequired  bool   `json:"protected_state_no_drift_required"`
}

type ToolchainBinding struct {
	BehaviorEngineID               string `json:"behavior_engine_id"`
	BehaviorEngineVersionID        string `json:"behavior_engine_version_id"`
	BehaviorOutputManifestSHA256   string `json:"behavior_output_manifest_sha256"`
	AnimationPackageManifestSHA256 string `json:"animation_package_manifest_sha256"`
	SkeletonManifestSHA256         string `json:"skeleton_manifest_sha256"`
	AnimationGraphManifestSHA256   string `json:"animation_graph_manifest_sha256"`
	CameraContextID                string `json:"camera_context_id"`
	InputContextID                 string `json:"input_context_id"`
	PapyrusLogContractSHA256       string `json:"papyrus_log_contract_sha256"`
	CrashLogContractSHA256         string `json:"crash_log_contract_sha256"`
}

type ActionStep struct {
	Sequence           int    `json:"sequence"`
	Action             string `json:"action"`
	ExpectedGraphState string `json:"expected_graph_state"`
	TimeoutMS          int    `json:"timeout_ms"`
}

type Scenario struct {
	ScenarioID                 string       `json:"scenario_id"`
	Category                   string       `json:"category"`
	SubjectID                  string       `json:"subject_id"`
	InputProfileID             string       `json:"input_profile_id"`
	Steps                      []ActionStep `json:"steps"`
	ExpectedAnimationEvents    []string     `json:"expected_animation_events"`
	MaxDurationMS              int          `json:"max_duration_ms"`
	GraphSettleTimeoutMS       int          `json:"graph_settle_timeout_ms"`
	RuntimeExecutionAuthorized bool         `json:"runtime_execution_authorized"`
	RuntimeInputAuthorized     bool         `json:"runtime_input_authorized"`
	RuntimeCaptureAuthorized   bool         `json:"runtime_capture_authorized"`
}

type Detector struct {
	Name                         string `json:"name"`
	IndependenceDomain           string `json:"independence_domain"`
	Threshold                    int    `json:"threshold"`
	Required                     bool   `json:"required"`
	Observed                     bool   `json:"observed"`
	RuntimeObservationAuthorized bool   `json:"runtime_observation_authorized"`
}

type SignalRequirement struct {
	Name                         string `json:"name"`
	IndependenceDomain           string `json:"independence_domain"`
	Required                     bool   `json:"required"`
	Observed                     bool   `json:"observed"`
	RuntimeObservationAuthorized bool   `json:"runtime_observation_authorized"`
}

type Plan struct {
	SchemaVersion                            string              `json:"schema_version"`
	DevelopmentOnly                          bool                `json:"development_only"`
	PlanningOnly                             bool                `json:"planning_only"`
	ModelOnly                                bool                `json:"model_only"`
	PhaseFModelScope                         string              `json:"phase_f_model_scope"`
	PhaseBRealLocalCapabilityEvidenceStatus  string              `json:"phase_b_real_local_capability_evidence_status"`
	PhaseBRuntimeEvidenceSubstitutionAllowed bool                `json:"phase_b_runtime_evidence_substitution_allowed"`
	RuntimeEvidenceStatus                    string              `json:"runtime_evidence_status"`
	Disposition                              string              `json:"disposition"`
	PhaseEBinding                            PhaseEBinding       `json:"phase_e_binding"`
	Toolchain                                ToolchainBinding    `json:"toolchain_binding"`
	ScenarioSetID                            string              `json:"scenario_set_id"`
	Scenarios                                []Scenario          `json:"scenarios"`
	FailureDetectors                         []Detector          `json:"failure_detectors"`
	RequiredPassSignals                      []SignalRequirement `json:"required_pass_signals"`
	TotalScenarioBudgetMS                    int                 `json:"total_scenario_budget_ms"`
	AllRequiredScenarioCategoriesPresent     bool                `json:"all_required_scenario_categories_present"`
	MultipleIndependentSignalsRequired       bool                `json:"multiple_independent_signals_required"`
	AbortOnFirstFailure                      bool                `json:"abort_on_first_failure"`
	SeparateRuntimeGateRequired              bool                `json:"separate_runtime_gate_required"`
	RuntimeExecutionAuthorized               bool                `json:"runtime_execution_authorized"`
	GameOrMO2ExecutionAuthorized             bool                `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                     bool                `json:"skse_launch_authorized"`
	RuntimeInputAuthorized                   bool                `json:"runtime_input_authorized"`
	RuntimeCaptureAuthorized                 bool                `json:"runtime_capture_authorized"`
	SaveOrCosaveWriteAuthorized              bool                `json:"save_or_cosave_write_authorized"`
	ProcessTerminationAuthorized             bool                `json:"process_termination_authorized"`
	FilesystemMutationAuthorized             bool                `json:"filesystem_mutation_authorized"`
	CloudInteractionAuthorized               bool                `json:"cloud_interaction_authorized"`
	PlanSealSHA256                           string              `json:"plan_seal_sha256"`
}

type phaseEAdmission struct {
	Binding PhaseEBinding
}

func BuildPlan(phaseEPlanRaw []byte, spec Spec) (Plan, error) {
	phaseE, err := gamecanarysupervisor.DecodePlan(phaseEPlanRaw)
	if err != nil {
		return Plan{}, fmt.Errorf("Phase E plan admission: %w", err)
	}
	admission, err := admitPhaseE(phaseEPlanRaw, phaseE)
	if err != nil {
		return Plan{}, err
	}
	return buildPlanFromPhaseE(admission, spec)
}

func ValidatePlanAgainstPhaseE(phaseEPlanRaw []byte, plan Plan) error {
	phaseE, err := gamecanarysupervisor.DecodePlan(phaseEPlanRaw)
	if err != nil {
		return fmt.Errorf("Phase E plan admission: %w", err)
	}
	admission, err := admitPhaseE(phaseEPlanRaw, phaseE)
	if err != nil {
		return err
	}
	expected, err := buildPlanFromPhaseE(admission, specFromPlan(plan))
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(plan, expected) {
		return errors.New("Phase F plan does not reconstruct from exact Phase E evidence")
	}
	return nil
}

func DecodePlan(raw []byte) (Plan, error) {
	if len(raw) == 0 || len(raw) > MaxRawPlanBytes {
		return Plan{}, fmt.Errorf("plan document size %d is outside 1..%d bytes", len(raw), MaxRawPlanBytes)
	}
	if err := rejectDuplicateOrCaseFoldEquivalentJSONKeys(raw); err != nil {
		return Plan{}, err
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	var plan Plan
	if err := decoder.Decode(&plan); err != nil {
		return Plan{}, err
	}
	if err := requireJSONEOF(decoder); err != nil {
		return Plan{}, err
	}
	canonical, err := json.Marshal(plan)
	if err != nil {
		return Plan{}, err
	}
	if !bytes.Equal(raw, canonical) {
		return Plan{}, errors.New("plan raw bytes are not canonical")
	}
	if err := ValidatePlan(plan); err != nil {
		return Plan{}, err
	}
	return plan, nil
}

func DecodePlanAgainstPhaseE(phaseEPlanRaw, raw []byte) (Plan, error) {
	plan, err := DecodePlan(raw)
	if err != nil {
		return Plan{}, err
	}
	if err := ValidatePlanAgainstPhaseE(phaseEPlanRaw, plan); err != nil {
		return Plan{}, err
	}
	return plan, nil
}

func ValidatePlan(plan Plan) error {
	if plan.SchemaVersion != SchemaVersion || !plan.DevelopmentOnly || !plan.PlanningOnly || !plan.ModelOnly || plan.PhaseFModelScope != ModelScopeSyntheticIsolated {
		return errors.New("plan identity or model scope is invalid")
	}
	if plan.PhaseBRealLocalCapabilityEvidenceStatus != PhaseBRealEvidenceOutstanding || plan.PhaseBRuntimeEvidenceSubstitutionAllowed {
		return errors.New("Phase B real local evidence boundary is invalid")
	}
	if plan.RuntimeEvidenceStatus != RuntimeEvidenceUnknown || plan.Disposition != ExternalAuthorizationRequired || !plan.SeparateRuntimeGateRequired {
		return errors.New("runtime evidence or separate-gate boundary is invalid")
	}
	if plan.RuntimeExecutionAuthorized || plan.GameOrMO2ExecutionAuthorized || plan.SKSELaunchAuthorized || plan.RuntimeInputAuthorized || plan.RuntimeCaptureAuthorized || plan.SaveOrCosaveWriteAuthorized || plan.ProcessTerminationAuthorized || plan.FilesystemMutationAuthorized || plan.CloudInteractionAuthorized {
		return errors.New("plan grants prohibited runtime or mutation authority")
	}
	if err := validatePhaseEBinding(plan.PhaseEBinding); err != nil {
		return err
	}
	if err := validateToolchain(plan.Toolchain); err != nil {
		return err
	}
	if err := validateOpaqueID(plan.ScenarioSetID); err != nil {
		return fmt.Errorf("scenario set identity: %w", err)
	}
	total, err := validateScenarios(plan.Scenarios)
	if err != nil {
		return err
	}
	if total != plan.TotalScenarioBudgetMS || total <= 0 || total > MaxTotalBudget {
		return errors.New("scenario budget is inconsistent or unbounded")
	}
	if !plan.AllRequiredScenarioCategoriesPresent || !plan.MultipleIndependentSignalsRequired || !plan.AbortOnFirstFailure {
		return errors.New("scenario coverage or fail-closed policy is incomplete")
	}
	if err := validateDetectors(plan.FailureDetectors); err != nil {
		return err
	}
	if err := validateSignals(plan.RequiredPassSignals); err != nil {
		return err
	}
	if !validSHA(plan.PlanSealSHA256) {
		return errors.New("plan seal is invalid")
	}
	expected, err := planSeal(plan)
	if err != nil {
		return err
	}
	if plan.PlanSealSHA256 != expected {
		return errors.New("plan seal does not bind canonical semantics")
	}
	return nil
}

func admitPhaseE(raw []byte, plan gamecanarysupervisor.Plan) (phaseEAdmission, error) {
	if err := gamecanarysupervisor.ValidatePlan(plan); err != nil {
		return phaseEAdmission{}, fmt.Errorf("Phase E validation: %w", err)
	}
	if !plan.DevelopmentOnly || !plan.PlanningOnly || !plan.ModelOnly || plan.PhaseEModelScope != gamecanarysupervisor.ModelScopeSyntheticIsolated {
		return phaseEAdmission{}, errors.New("Phase E plan is outside synthetic isolated scope")
	}
	if plan.PhaseBRealLocalCapabilityEvidenceStatus != gamecanarysupervisor.PhaseBRealEvidenceOutstanding || plan.PhaseBRuntimeEvidenceSubstitutionAllowed {
		return phaseEAdmission{}, errors.New("Phase E substitutes missing Phase B evidence")
	}
	if plan.RuntimeEvidenceStatus != gamecanarysupervisor.RuntimeEvidenceUnknown || plan.Disposition != gamecanarysupervisor.ExternalAuthorizationNeeded || !plan.SeparateRuntimeGateRequired {
		return phaseEAdmission{}, errors.New("Phase E runtime evidence boundary is invalid")
	}
	if plan.RuntimeExecutionAuthorized || plan.GameOrMO2ExecutionAuthorized || plan.SKSELaunchAuthorized || plan.UIInputAuthorized || plan.SaveOrCosaveWriteAuthorized || plan.ProcessTerminationAuthorized || plan.FilesystemMutationAuthorized || plan.CloudInteractionAuthorized {
		return phaseEAdmission{}, errors.New("Phase E plan widens runtime or mutation authority")
	}
	if !plan.Isolation.Disposable || plan.Isolation.ExistingProtectedStateReuseAllowed || !plan.Ownership.ExclusiveTransactionOwnership || !plan.Ownership.ExclusiveProcessTreeOwnership || !plan.ProtectedState.NoDriftRequired || plan.ProtectedState.RealSaveAccessAuthorized || plan.ProtectedState.FormalProfileWriteAuthorized || plan.Capture.RuntimeCaptureAuthorized {
		return phaseEAdmission{}, errors.New("Phase E isolation, ownership, protected-state, or capture boundary is invalid")
	}
	for _, signal := range plan.RequiredPassSignals {
		if signal.Observed {
			return phaseEAdmission{}, errors.New("Phase E synthetic plan claims observed runtime evidence")
		}
	}
	binding := PhaseEBinding{
		PlanDocumentSHA256:             shaBytes(raw),
		PlanSealSHA256:                 plan.PlanSealSHA256,
		TransactionID:                  plan.Ownership.TransactionID,
		ProcessTreeID:                  plan.Ownership.ProcessTreeID,
		DisposableProfileNamespaceID:   plan.Isolation.ProfileNamespaceID,
		DisposableSaveNamespaceID:      plan.Isolation.SaveNamespaceID,
		WindowContextID:                plan.Context.WindowContextID,
		DisplayContextID:               plan.Context.DisplayContextID,
		InputContextID:                 plan.Context.InputContextID,
		ProtectedProfileManifestSHA256: plan.ProtectedState.ProfilePreManifestSHA256,
		ProtectedSaveManifestSHA256:    plan.ProtectedState.SavePreManifestSHA256,
		RollbackPlanSHA256:             plan.Recovery.RollbackPlanSHA256,
		ReplayKeySHA256:                plan.Recovery.ReplayKeySHA256,
		RuntimeEvidenceStatus:          plan.RuntimeEvidenceStatus,
		DisposableIsolationRequired:    true,
		ExclusiveOwnershipRequired:     true,
		ProtectedStateNoDriftRequired:  true,
	}
	if err := validatePhaseEBinding(binding); err != nil {
		return phaseEAdmission{}, err
	}
	return phaseEAdmission{Binding: binding}, nil
}

func buildPlanFromPhaseE(admission phaseEAdmission, spec Spec) (Plan, error) {
	if err := validatePhaseEBinding(admission.Binding); err != nil {
		return Plan{}, err
	}
	if err := validateSpec(spec); err != nil {
		return Plan{}, err
	}
	scenarios, total, err := canonicalizeScenarios(spec.Scenarios)
	if err != nil {
		return Plan{}, err
	}
	plan := Plan{
		SchemaVersion:                            SchemaVersion,
		DevelopmentOnly:                          true,
		PlanningOnly:                             true,
		ModelOnly:                                true,
		PhaseFModelScope:                         ModelScopeSyntheticIsolated,
		PhaseBRealLocalCapabilityEvidenceStatus:  PhaseBRealEvidenceOutstanding,
		PhaseBRuntimeEvidenceSubstitutionAllowed: false,
		RuntimeEvidenceStatus:                    RuntimeEvidenceUnknown,
		Disposition:                              ExternalAuthorizationRequired,
		PhaseEBinding:                            admission.Binding,
		Toolchain: ToolchainBinding{
			BehaviorEngineID:               spec.BehaviorEngineID,
			BehaviorEngineVersionID:        spec.BehaviorEngineVersionID,
			BehaviorOutputManifestSHA256:   spec.BehaviorOutputManifestSHA256,
			AnimationPackageManifestSHA256: spec.AnimationPackageManifestSHA256,
			SkeletonManifestSHA256:         spec.SkeletonManifestSHA256,
			AnimationGraphManifestSHA256:   spec.AnimationGraphManifestSHA256,
			CameraContextID:                spec.CameraContextID,
			InputContextID:                 spec.InputContextID,
			PapyrusLogContractSHA256:       spec.PapyrusLogContractSHA256,
			CrashLogContractSHA256:         spec.CrashLogContractSHA256,
		},
		ScenarioSetID:                        spec.ScenarioSetID,
		Scenarios:                            scenarios,
		FailureDetectors:                     canonicalDetectors(),
		RequiredPassSignals:                  canonicalSignals(),
		TotalScenarioBudgetMS:                total,
		AllRequiredScenarioCategoriesPresent: true,
		MultipleIndependentSignalsRequired:   true,
		AbortOnFirstFailure:                  true,
		SeparateRuntimeGateRequired:          true,
		RuntimeExecutionAuthorized:           false,
		GameOrMO2ExecutionAuthorized:         false,
		SKSELaunchAuthorized:                 false,
		RuntimeInputAuthorized:               false,
		RuntimeCaptureAuthorized:             false,
		SaveOrCosaveWriteAuthorized:          false,
		ProcessTerminationAuthorized:         false,
		FilesystemMutationAuthorized:         false,
		CloudInteractionAuthorized:           false,
	}
	seal, err := planSeal(plan)
	if err != nil {
		return Plan{}, err
	}
	plan.PlanSealSHA256 = seal
	if err := ValidatePlan(plan); err != nil {
		return Plan{}, err
	}
	return plan, nil
}

func validateSpec(spec Spec) error {
	for name, value := range map[string]string{
		"scenario set":            spec.ScenarioSetID,
		"behavior engine":         spec.BehaviorEngineID,
		"behavior engine version": spec.BehaviorEngineVersionID,
		"camera context":          spec.CameraContextID,
		"input context":           spec.InputContextID,
	} {
		if err := validateOpaqueID(value); err != nil {
			return fmt.Errorf("%s identity: %w", name, err)
		}
	}
	for name, value := range map[string]string{
		"behavior output manifest":   spec.BehaviorOutputManifestSHA256,
		"animation package manifest": spec.AnimationPackageManifestSHA256,
		"skeleton manifest":          spec.SkeletonManifestSHA256,
		"animation graph manifest":   spec.AnimationGraphManifestSHA256,
		"Papyrus log contract":       spec.PapyrusLogContractSHA256,
		"crash log contract":         spec.CrashLogContractSHA256,
	} {
		if !validSHA(value) {
			return fmt.Errorf("%s SHA-256 is invalid", name)
		}
	}
	if spec.CameraContextID == spec.InputContextID || spec.BehaviorEngineID == spec.BehaviorEngineVersionID {
		return errors.New("toolchain or context identities must be distinct")
	}
	if len(spec.Scenarios) != len(canonicalCategories()) {
		return fmt.Errorf("scenario count %d does not cover all required categories", len(spec.Scenarios))
	}
	return nil
}

func validatePhaseEBinding(binding PhaseEBinding) error {
	for name, value := range map[string]string{
		"Phase E plan document":      binding.PlanDocumentSHA256,
		"Phase E plan seal":          binding.PlanSealSHA256,
		"protected profile manifest": binding.ProtectedProfileManifestSHA256,
		"protected save manifest":    binding.ProtectedSaveManifestSHA256,
		"rollback plan":              binding.RollbackPlanSHA256,
		"replay key":                 binding.ReplayKeySHA256,
	} {
		if !validSHA(value) {
			return fmt.Errorf("%s SHA-256 is invalid", name)
		}
	}
	for name, value := range map[string]string{
		"transaction":       binding.TransactionID,
		"process tree":      binding.ProcessTreeID,
		"profile namespace": binding.DisposableProfileNamespaceID,
		"save namespace":    binding.DisposableSaveNamespaceID,
		"window context":    binding.WindowContextID,
		"display context":   binding.DisplayContextID,
		"input context":     binding.InputContextID,
	} {
		if err := validateOpaqueID(value); err != nil {
			return fmt.Errorf("%s identity: %w", name, err)
		}
	}
	if binding.TransactionID == binding.ProcessTreeID || binding.DisposableProfileNamespaceID == binding.DisposableSaveNamespaceID {
		return errors.New("Phase E ownership or isolation identities are not distinct")
	}
	if binding.RuntimeEvidenceStatus != RuntimeEvidenceUnknown || !binding.DisposableIsolationRequired || !binding.ExclusiveOwnershipRequired || !binding.ProtectedStateNoDriftRequired {
		return errors.New("Phase E binding does not preserve fail-closed model semantics")
	}
	return nil
}

func validateToolchain(binding ToolchainBinding) error {
	for name, value := range map[string]string{
		"behavior engine":         binding.BehaviorEngineID,
		"behavior engine version": binding.BehaviorEngineVersionID,
		"camera context":          binding.CameraContextID,
		"input context":           binding.InputContextID,
	} {
		if err := validateOpaqueID(value); err != nil {
			return fmt.Errorf("%s identity: %w", name, err)
		}
	}
	for name, value := range map[string]string{
		"behavior output manifest":   binding.BehaviorOutputManifestSHA256,
		"animation package manifest": binding.AnimationPackageManifestSHA256,
		"skeleton manifest":          binding.SkeletonManifestSHA256,
		"animation graph manifest":   binding.AnimationGraphManifestSHA256,
		"Papyrus log contract":       binding.PapyrusLogContractSHA256,
		"crash log contract":         binding.CrashLogContractSHA256,
	} {
		if !validSHA(value) {
			return fmt.Errorf("%s SHA-256 is invalid", name)
		}
	}
	if binding.BehaviorEngineID == binding.BehaviorEngineVersionID || binding.CameraContextID == binding.InputContextID {
		return errors.New("toolchain or context identities are not distinct")
	}
	return nil
}

func canonicalizeScenarios(specs []ScenarioSpec) ([]Scenario, int, error) {
	categoryRank := map[string]int{}
	for index, category := range canonicalCategories() {
		categoryRank[category] = index
	}
	copyOf := append([]ScenarioSpec(nil), specs...)
	sort.Slice(copyOf, func(i, j int) bool {
		return categoryRank[copyOf[i].Category] < categoryRank[copyOf[j].Category]
	})
	seenCategories := map[string]bool{}
	seenIDs := map[string]bool{}
	result := make([]Scenario, 0, len(copyOf))
	total := 0
	for _, spec := range copyOf {
		rank, known := categoryRank[spec.Category]
		if !known || rank < 0 || seenCategories[spec.Category] {
			return nil, 0, fmt.Errorf("scenario category is unknown or duplicated: %s", spec.Category)
		}
		seenCategories[spec.Category] = true
		if err := validateOpaqueID(spec.ScenarioID); err != nil {
			return nil, 0, fmt.Errorf("scenario identity: %w", err)
		}
		if seenIDs[spec.ScenarioID] {
			return nil, 0, errors.New("scenario identity is duplicated")
		}
		seenIDs[spec.ScenarioID] = true
		for name, value := range map[string]string{
			"subject":       spec.SubjectID,
			"input profile": spec.InputProfileID,
		} {
			if err := validateOpaqueID(value); err != nil {
				return nil, 0, fmt.Errorf("%s identity: %w", name, err)
			}
		}
		if spec.MaxDurationMS < 1_000 || spec.MaxDurationMS > MaxScenarioDuration || spec.GraphSettleTimeoutMS < 100 || spec.GraphSettleTimeoutMS > 10_000 || spec.GraphSettleTimeoutMS >= spec.MaxDurationMS {
			return nil, 0, fmt.Errorf("scenario timing is invalid: %s", spec.ScenarioID)
		}
		expectedActions := canonicalActions()[spec.Category]
		if len(spec.Steps) != len(expectedActions) {
			return nil, 0, fmt.Errorf("scenario action coverage is incomplete: %s", spec.Category)
		}
		steps := make([]ActionStep, 0, len(spec.Steps))
		stepBudget := 0
		for index, step := range spec.Steps {
			if step.Action != expectedActions[index] || !tokenPattern.MatchString(step.ExpectedGraphState) || step.TimeoutMS < 100 || step.TimeoutMS > 10_000 {
				return nil, 0, fmt.Errorf("scenario step %d is invalid for %s", index, spec.Category)
			}
			stepBudget += step.TimeoutMS
			steps = append(steps, ActionStep{
				Sequence:           index + 1,
				Action:             step.Action,
				ExpectedGraphState: step.ExpectedGraphState,
				TimeoutMS:          step.TimeoutMS,
			})
		}
		if stepBudget+spec.GraphSettleTimeoutMS > spec.MaxDurationMS {
			return nil, 0, fmt.Errorf("scenario step budget exceeds max duration: %s", spec.Category)
		}
		events := append([]string(nil), spec.ExpectedEvents...)
		sort.Strings(events)
		if len(events) == 0 {
			return nil, 0, fmt.Errorf("scenario expected-event set is empty: %s", spec.Category)
		}
		for index, event := range events {
			if !tokenPattern.MatchString(event) || (index > 0 && events[index-1] == event) {
				return nil, 0, fmt.Errorf("scenario expected-event set is invalid: %s", spec.Category)
			}
		}
		result = append(result, Scenario{
			ScenarioID:                 spec.ScenarioID,
			Category:                   spec.Category,
			SubjectID:                  spec.SubjectID,
			InputProfileID:             spec.InputProfileID,
			Steps:                      steps,
			ExpectedAnimationEvents:    events,
			MaxDurationMS:              spec.MaxDurationMS,
			GraphSettleTimeoutMS:       spec.GraphSettleTimeoutMS,
			RuntimeExecutionAuthorized: false,
			RuntimeInputAuthorized:     false,
			RuntimeCaptureAuthorized:   false,
		})
		total += spec.MaxDurationMS
	}
	if len(seenCategories) != len(canonicalCategories()) || total > MaxTotalBudget {
		return nil, 0, errors.New("scenario category coverage or total budget is invalid")
	}
	return result, total, nil
}

func validateScenarios(scenarios []Scenario) (int, error) {
	if len(scenarios) != len(canonicalCategories()) {
		return 0, errors.New("scenario count is invalid")
	}
	specs := make([]ScenarioSpec, 0, len(scenarios))
	for index, scenario := range scenarios {
		if scenario.Category != canonicalCategories()[index] || scenario.RuntimeExecutionAuthorized || scenario.RuntimeInputAuthorized || scenario.RuntimeCaptureAuthorized {
			return 0, fmt.Errorf("scenario order or authority boundary is invalid at index %d", index)
		}
		steps := make([]StepSpec, 0, len(scenario.Steps))
		for stepIndex, step := range scenario.Steps {
			if step.Sequence != stepIndex+1 {
				return 0, fmt.Errorf("scenario step sequence is invalid at %d/%d", index, stepIndex)
			}
			steps = append(steps, StepSpec{
				Action:             step.Action,
				ExpectedGraphState: step.ExpectedGraphState,
				TimeoutMS:          step.TimeoutMS,
			})
		}
		specs = append(specs, ScenarioSpec{
			ScenarioID:           scenario.ScenarioID,
			Category:             scenario.Category,
			SubjectID:            scenario.SubjectID,
			InputProfileID:       scenario.InputProfileID,
			Steps:                steps,
			ExpectedEvents:       append([]string(nil), scenario.ExpectedAnimationEvents...),
			MaxDurationMS:        scenario.MaxDurationMS,
			GraphSettleTimeoutMS: scenario.GraphSettleTimeoutMS,
		})
	}
	expected, total, err := canonicalizeScenarios(specs)
	if err != nil {
		return 0, err
	}
	if !reflect.DeepEqual(scenarios, expected) {
		return 0, errors.New("scenario matrix is not canonical")
	}
	return total, nil
}

func validateDetectors(detectors []Detector) error {
	expected := canonicalDetectors()
	if !reflect.DeepEqual(detectors, expected) {
		return errors.New("failure detector matrix drifted")
	}
	domains := map[string]bool{}
	for _, detector := range detectors {
		if domains[detector.IndependenceDomain] {
			return errors.New("failure detectors are not independent")
		}
		domains[detector.IndependenceDomain] = true
	}
	return nil
}

func validateSignals(signals []SignalRequirement) error {
	expected := canonicalSignals()
	if !reflect.DeepEqual(signals, expected) {
		return errors.New("required pass-signal matrix drifted")
	}
	domains := map[string]bool{}
	for _, signal := range signals {
		if domains[signal.IndependenceDomain] {
			return errors.New("pass signals are not independent")
		}
		domains[signal.IndependenceDomain] = true
	}
	if len(domains) < 5 {
		return errors.New("fewer than five independent pass-signal domains")
	}
	return nil
}

func canonicalCategories() []string {
	return []string{
		CategoryLocomotion,
		CategoryDodge,
		CategorySprint,
		CategoryCombat,
		CategoryCasting,
		CategoryInteraction,
		CategoryCamera,
		CategoryFrameworkEvent,
	}
}

func canonicalActions() map[string][]string {
	return map[string][]string{
		CategoryLocomotion:     {"MOVE_FORWARD_START", "MOVE_FORWARD_STOP"},
		CategoryDodge:          {"DODGE_TRIGGER", "DODGE_RECOVER"},
		CategorySprint:         {"SPRINT_START", "SPRINT_STOP"},
		CategoryCombat:         {"WEAPON_DRAW", "ATTACK_PRIMARY", "WEAPON_SHEATHE"},
		CategoryCasting:        {"CAST_START", "CAST_RELEASE"},
		CategoryInteraction:    {"ACTIVATE_TARGET", "INTERACTION_COMPLETE"},
		CategoryCamera:         {"CAMERA_MODE_TOGGLE", "CAMERA_RECOVER"},
		CategoryFrameworkEvent: {"FRAMEWORK_EVENT_TRIGGER", "FRAMEWORK_EVENT_ACK"},
	}
}

func canonicalDetectors() []Detector {
	return []Detector{
		{Name: "T_POSE", IndependenceDomain: "POSE", Threshold: 1, Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "FROZEN_ACTOR", IndependenceDomain: "ACTOR_TRANSFORM", Threshold: 1, Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "MISSING_ANIMATION_EVENT", IndependenceDomain: "ANIMATION_EVENT", Threshold: 1, Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "GRAPH_TIMEOUT", IndependenceDomain: "ANIMATION_GRAPH", Threshold: 1, Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "CAMERA_LOCK", IndependenceDomain: "CAMERA", Threshold: 1, Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "INPUT_LOCK", IndependenceDomain: "INPUT", Threshold: 1, Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "REPEATED_PAPYRUS_FAULTS", IndependenceDomain: "PAPYRUS", Threshold: 3, Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "REPRODUCIBLE_CRASH", IndependenceDomain: "PROCESS", Threshold: 2, Required: true, Observed: false, RuntimeObservationAuthorized: false},
	}
}

func canonicalSignals() []SignalRequirement {
	return []SignalRequirement{
		{Name: "ANIMATION_EVENT_STREAM_PROGRESS", IndependenceDomain: "ANIMATION_EVENT", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "ANIMATION_GRAPH_STATE_PROGRESS", IndependenceDomain: "ANIMATION_GRAPH", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "ACTOR_TRANSFORM_PROGRESS", IndependenceDomain: "ACTOR_TRANSFORM", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "CAMERA_AND_INPUT_RELEASE", IndependenceDomain: "CAMERA_INPUT", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "PAPYRUS_HEALTH", IndependenceDomain: "PAPYRUS", Required: true, Observed: false, RuntimeObservationAuthorized: false},
		{Name: "PROCESS_STABILITY", IndependenceDomain: "PROCESS", Required: true, Observed: false, RuntimeObservationAuthorized: false},
	}
}

func specFromPlan(plan Plan) Spec {
	scenarios := make([]ScenarioSpec, 0, len(plan.Scenarios))
	for _, scenario := range plan.Scenarios {
		steps := make([]StepSpec, 0, len(scenario.Steps))
		for _, step := range scenario.Steps {
			steps = append(steps, StepSpec{Action: step.Action, ExpectedGraphState: step.ExpectedGraphState, TimeoutMS: step.TimeoutMS})
		}
		scenarios = append(scenarios, ScenarioSpec{
			ScenarioID:           scenario.ScenarioID,
			Category:             scenario.Category,
			SubjectID:            scenario.SubjectID,
			InputProfileID:       scenario.InputProfileID,
			Steps:                steps,
			ExpectedEvents:       append([]string(nil), scenario.ExpectedAnimationEvents...),
			MaxDurationMS:        scenario.MaxDurationMS,
			GraphSettleTimeoutMS: scenario.GraphSettleTimeoutMS,
		})
	}
	return Spec{
		ScenarioSetID:                  plan.ScenarioSetID,
		BehaviorEngineID:               plan.Toolchain.BehaviorEngineID,
		BehaviorEngineVersionID:        plan.Toolchain.BehaviorEngineVersionID,
		BehaviorOutputManifestSHA256:   plan.Toolchain.BehaviorOutputManifestSHA256,
		AnimationPackageManifestSHA256: plan.Toolchain.AnimationPackageManifestSHA256,
		SkeletonManifestSHA256:         plan.Toolchain.SkeletonManifestSHA256,
		AnimationGraphManifestSHA256:   plan.Toolchain.AnimationGraphManifestSHA256,
		CameraContextID:                plan.Toolchain.CameraContextID,
		InputContextID:                 plan.Toolchain.InputContextID,
		PapyrusLogContractSHA256:       plan.Toolchain.PapyrusLogContractSHA256,
		CrashLogContractSHA256:         plan.Toolchain.CrashLogContractSHA256,
		Scenarios:                      scenarios,
	}
}

func planSeal(plan Plan) (string, error) {
	clone := plan
	clone.PlanSealSHA256 = ""
	raw, err := json.Marshal(clone)
	if err != nil {
		return "", err
	}
	return shaBytes(raw), nil
}

func validateOpaqueID(value string) error {
	if !opaqueIDPattern.MatchString(value) {
		return errors.New("opaque identity is invalid")
	}
	lower := strings.ToLower(value)
	for _, disallowed := range []string{"user", "profile", "github", "steam", "bethesda", ":\\"} {
		if strings.Contains(lower, disallowed) {
			return errors.New("opaque identity contains disallowed identity-bearing text")
		}
	}
	return nil
}

func validSHA(value string) bool {
	return shaPattern.MatchString(value)
}

func shaBytes(raw []byte) string {
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:])
}

func rejectDuplicateOrCaseFoldEquivalentJSONKeys(raw []byte) error {
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.UseNumber()
	if err := walkJSONValue(decoder); err != nil {
		return err
	}
	return requireJSONEOF(decoder)
}

func walkJSONValue(decoder *json.Decoder) error {
	token, err := decoder.Token()
	if err != nil {
		return err
	}
	delimiter, ok := token.(json.Delim)
	if !ok {
		return nil
	}
	switch delimiter {
	case '{':
		seen := map[string]string{}
		for decoder.More() {
			keyToken, err := decoder.Token()
			if err != nil {
				return err
			}
			key, ok := keyToken.(string)
			if !ok {
				return errors.New("JSON object key is not a string")
			}
			folded := strings.ToLower(key)
			if previous, exists := seen[folded]; exists {
				return fmt.Errorf("duplicate or case-fold-equivalent JSON key %q conflicts with %q", key, previous)
			}
			seen[folded] = key
			if err := walkJSONValue(decoder); err != nil {
				return err
			}
		}
		end, err := decoder.Token()
		if err != nil || end != json.Delim('}') {
			return errors.New("unterminated JSON object")
		}
	case '[':
		for decoder.More() {
			if err := walkJSONValue(decoder); err != nil {
				return err
			}
		}
		end, err := decoder.Token()
		if err != nil || end != json.Delim(']') {
			return errors.New("unterminated JSON array")
		}
	default:
		return errors.New("unexpected JSON delimiter")
	}
	return nil
}

func requireJSONEOF(decoder *json.Decoder) error {
	var extra any
	err := decoder.Decode(&extra)
	if errors.Is(err, io.EOF) {
		return nil
	}
	if err == nil {
		return errors.New("unexpected trailing JSON value")
	}
	return err
}
