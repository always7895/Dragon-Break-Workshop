package gamecanarysupervisor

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
	"strings"

	"skyrimmodops/supervisor/internal/mcmconfigadapter"
)

const (
	SchemaVersion = "modops.event179-isolated-game-canary-supervisor-plan.v1"

	ModelScopeSyntheticIsolated   = "SYNTHETIC_ISOLATED_ONLY"
	RuntimeEvidenceUnknown        = "RUNTIME_UNKNOWN"
	ExternalAuthorizationNeeded   = "EXTERNAL_AUTHORIZATION_REQUIRED"
	PhaseBRealEvidenceOutstanding = "OUTSTANDING_NOT_SUBSTITUTED"

	CaptureScopeGameClientOnly = "GAME_CLIENT_WINDOW_ONLY"
	CloudSaveAbortDisposition  = "ABORT"
	MaxRawPlanBytes            = 256 * 1024
)

var opaqueIDPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.-]{15,127}$`)

type Spec struct {
	TransactionID                  string
	ProcessTreeID                  string
	DisposableProfileNamespaceID   string
	DisposableSaveNamespaceID      string
	WindowContextID                string
	DisplayContextID               string
	InputContextID                 string
	SKSEIdentity                   string
	SkyUIIdentity                  string
	MCMMenuIdentity                string
	RegistrationPollIntervalMS     int
	RegistrationTimeoutMS          int
	MaxAttempts                    int
	PerAttemptTimeoutMS            int
	RetryBackoffMS                 int
	ProtectedProfileManifestSHA256 string
	ProtectedSaveManifestSHA256    string
	RollbackPlanSHA256             string
	ReplayKeySHA256                string
}

type PhaseDBinding struct {
	DecisionSHA256  string `json:"decision_sha256"`
	ContractSHA256  string `json:"phase_c_contract_sha256"`
	MutationSHA256  string `json:"phase_c_mutation_plan_sha256"`
	SubjectSHA256   string `json:"subject_sha256"`
	SelectedAdapter string `json:"selected_adapter"`
	Disposition     string `json:"disposition"`
	RuntimeEvidence string `json:"runtime_evidence_status"`
}

type IsolationNamespace struct {
	ProfileNamespaceID                 string `json:"profile_namespace_id"`
	SaveNamespaceID                    string `json:"save_namespace_id"`
	Disposable                         bool   `json:"disposable"`
	ExistingProtectedStateReuseAllowed bool   `json:"existing_protected_state_reuse_allowed"`
}

type OwnershipBinding struct {
	TransactionID                 string `json:"transaction_id"`
	ProcessTreeID                 string `json:"process_tree_id"`
	ExclusiveTransactionOwnership bool   `json:"exclusive_transaction_ownership"`
	ExclusiveProcessTreeOwnership bool   `json:"exclusive_process_tree_ownership"`
}

type FixedContext struct {
	WindowContextID              string `json:"window_context_id"`
	DisplayContextID             string `json:"display_context_id"`
	InputContextID               string `json:"input_context_id"`
	FixedWindowRequired          bool   `json:"fixed_window_required"`
	ForegroundFocusRequired      bool   `json:"foreground_focus_required"`
	InputContextDriftFailsClosed bool   `json:"input_context_drift_fails_closed"`
}

type MCMRegistrationWait struct {
	SKSEIdentity                 string   `json:"skse_identity"`
	SkyUIIdentity                string   `json:"skyui_identity"`
	MCMMenuIdentity              string   `json:"mcm_menu_identity"`
	PollIntervalMS               int      `json:"poll_interval_ms"`
	TimeoutMS                    int      `json:"timeout_ms"`
	RequiredObservations         []string `json:"required_observations"`
	RuntimeObservationAuthorized bool     `json:"runtime_observation_authorized"`
}

type RetryPolicy struct {
	MaxAttempts         int  `json:"max_attempts"`
	PerAttemptTimeoutMS int  `json:"per_attempt_timeout_ms"`
	RetryBackoffMS      int  `json:"retry_backoff_ms"`
	TotalBudgetMS       int  `json:"total_budget_ms"`
	Bounded             bool `json:"bounded"`
}

type AbortPolicy struct {
	UnexpectedDialog bool `json:"unexpected_dialog"`
	FocusLoss        bool `json:"focus_loss"`
	ProtectedDialog  bool `json:"protected_dialog"`
	CredentialPrompt bool `json:"credential_prompt"`
	EULAPrompt       bool `json:"eula_prompt"`
	LoginPrompt      bool `json:"login_prompt"`
	CloudConflict    bool `json:"cloud_conflict"`
	FailClosed       bool `json:"fail_closed"`
}

type CapturePlan struct {
	PlanningOnly                  bool   `json:"planning_only"`
	CaptureScope                  string `json:"capture_scope"`
	PrivacyRedactionRequired      bool   `json:"privacy_redaction_required"`
	LocalAbsolutePathPersistence  bool   `json:"local_absolute_path_persistence"`
	CredentialMaterialPersistence bool   `json:"credential_material_persistence"`
	RuntimeCaptureAuthorized      bool   `json:"runtime_capture_authorized"`
}

type ProtectedStateGuard struct {
	ProfilePreManifestSHA256          string `json:"profile_pre_manifest_sha256"`
	ProfileExpectedPostManifestSHA256 string `json:"profile_expected_post_manifest_sha256"`
	SavePreManifestSHA256             string `json:"save_pre_manifest_sha256"`
	SaveExpectedPostManifestSHA256    string `json:"save_expected_post_manifest_sha256"`
	NoDriftRequired                   bool   `json:"no_drift_required"`
	RealSaveAccessAuthorized          bool   `json:"real_save_access_authorized"`
	FormalProfileWriteAuthorized      bool   `json:"formal_profile_write_authorized"`
}

type CloudSavePolicy struct {
	DetectionRequired     bool   `json:"detection_required"`
	OnDetected            string `json:"on_detected"`
	InteractionAuthorized bool   `json:"interaction_authorized"`
}

type ShutdownPolicy struct {
	CurrentTransactionOnly       bool `json:"current_transaction_only"`
	ProcessTreeIdentityRequired  bool `json:"process_tree_identity_required"`
	ProcessTerminationAuthorized bool `json:"process_termination_authorized"`
}

type RecoveryPolicy struct {
	RollbackPlanSHA256 string `json:"rollback_plan_sha256"`
	ReplayKeySHA256    string `json:"replay_key_sha256"`
	RollbackRequired   bool   `json:"rollback_required"`
	ReplaySafe         bool   `json:"replay_safe"`
}

type SignalRequirement struct {
	Name                string `json:"name"`
	IndependenceDomain  string `json:"independence_domain"`
	ObservationRequired bool   `json:"observation_required"`
	Observed            bool   `json:"observed"`
}

type Plan struct {
	SchemaVersion                             string              `json:"schema_version"`
	DevelopmentOnly                           bool                `json:"development_only"`
	PlanningOnly                              bool                `json:"planning_only"`
	ModelOnly                                 bool                `json:"model_only"`
	PhaseEModelScope                          string              `json:"phase_e_model_scope"`
	PhaseBRealLocalCapabilityEvidenceStatus   string              `json:"phase_b_real_local_capability_evidence_status"`
	PhaseBRuntimeEvidenceSubstitutionAllowed  bool                `json:"phase_b_runtime_evidence_substitution_allowed"`
	RuntimeEvidenceStatus                     string              `json:"runtime_evidence_status"`
	Disposition                               string              `json:"disposition"`
	PhaseDBinding                             PhaseDBinding       `json:"phase_d_binding"`
	Isolation                                 IsolationNamespace  `json:"isolation"`
	Ownership                                 OwnershipBinding    `json:"ownership"`
	Context                                   FixedContext        `json:"context"`
	MCMWait                                   MCMRegistrationWait `json:"mcm_wait"`
	Retry                                     RetryPolicy         `json:"retry"`
	Abort                                     AbortPolicy         `json:"abort"`
	Capture                                   CapturePlan         `json:"capture"`
	ProtectedState                            ProtectedStateGuard `json:"protected_state"`
	CloudSave                                 CloudSavePolicy     `json:"cloud_save"`
	Shutdown                                  ShutdownPolicy      `json:"shutdown"`
	Recovery                                  RecoveryPolicy      `json:"recovery"`
	RequiredPassSignals                       []SignalRequirement `json:"required_pass_signals"`
	MultipleIndependentRuntimeSignalsRequired bool                `json:"multiple_independent_runtime_signals_required"`
	SeparateRuntimeGateRequired               bool                `json:"separate_runtime_gate_required"`
	RuntimeExecutionAuthorized                bool                `json:"runtime_execution_authorized"`
	GameOrMO2ExecutionAuthorized              bool                `json:"game_or_mo2_execution_authorized"`
	SKSELaunchAuthorized                      bool                `json:"skse_launch_authorized"`
	UIInputAuthorized                         bool                `json:"ui_input_authorized"`
	SaveOrCosaveWriteAuthorized               bool                `json:"save_or_cosave_write_authorized"`
	ProcessTerminationAuthorized              bool                `json:"process_termination_authorized"`
	FilesystemMutationAuthorized              bool                `json:"filesystem_mutation_authorized"`
	CloudInteractionAuthorized                bool                `json:"cloud_interaction_authorized"`
	PlanSealSHA256                            string              `json:"plan_seal_sha256"`
}

func BuildPlan(phaseCContractRaw, phaseCMutationRaw, phaseDDecisionRaw []byte, spec Spec) (Plan, error) {
	admission, err := mcmconfigadapter.AdmitPhaseC(phaseCContractRaw, phaseCMutationRaw)
	if err != nil {
		return Plan{}, fmt.Errorf("Phase C admission: %w", err)
	}
	decision, err := mcmconfigadapter.DecodeDecisionFromAdmission(admission, phaseDDecisionRaw)
	if err != nil {
		return Plan{}, fmt.Errorf("Phase D admission: %w", err)
	}
	contractHash := shaBytes(phaseCContractRaw)
	mutationHash := shaBytes(phaseCMutationRaw)
	decisionHash := shaBytes(phaseDDecisionRaw)
	if decision.PhaseCContractSHA256 != contractHash || decision.PhaseCMutationPlanSHA256 != mutationHash {
		return Plan{}, errors.New("Phase D decision is not byte-bound to admitted Phase C inputs")
	}
	return buildPlanFromDecision(decision, contractHash, mutationHash, decisionHash, spec)
}

func ValidatePlanAgainstInputs(phaseCContractRaw, phaseCMutationRaw, phaseDDecisionRaw []byte, plan Plan) error {
	expected, err := BuildPlan(phaseCContractRaw, phaseCMutationRaw, phaseDDecisionRaw, specFromPlan(plan))
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(plan, expected) {
		return errors.New("Phase E plan semantic binding is invalid")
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
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	var plan Plan
	if err := dec.Decode(&plan); err != nil {
		return Plan{}, err
	}
	if err := requireJSONEOF(dec); err != nil {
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

func DecodePlanAgainstInputs(phaseCContractRaw, phaseCMutationRaw, phaseDDecisionRaw, raw []byte) (Plan, error) {
	plan, err := DecodePlan(raw)
	if err != nil {
		return Plan{}, err
	}
	if err := ValidatePlanAgainstInputs(phaseCContractRaw, phaseCMutationRaw, phaseDDecisionRaw, plan); err != nil {
		return Plan{}, err
	}
	return plan, nil
}

func ValidatePlan(plan Plan) error {
	if plan.SchemaVersion != SchemaVersion || !plan.DevelopmentOnly || !plan.PlanningOnly || !plan.ModelOnly || plan.PhaseEModelScope != ModelScopeSyntheticIsolated {
		return errors.New("plan identity or model scope is invalid")
	}
	if plan.PhaseBRealLocalCapabilityEvidenceStatus != PhaseBRealEvidenceOutstanding || plan.PhaseBRuntimeEvidenceSubstitutionAllowed {
		return errors.New("Phase B real local evidence boundary is invalid")
	}
	if plan.RuntimeEvidenceStatus != RuntimeEvidenceUnknown || plan.Disposition != ExternalAuthorizationNeeded || !plan.SeparateRuntimeGateRequired {
		return errors.New("runtime evidence or separate-gate boundary is invalid")
	}
	if plan.RuntimeExecutionAuthorized || plan.GameOrMO2ExecutionAuthorized || plan.SKSELaunchAuthorized || plan.UIInputAuthorized || plan.SaveOrCosaveWriteAuthorized || plan.ProcessTerminationAuthorized || plan.FilesystemMutationAuthorized || plan.CloudInteractionAuthorized {
		return errors.New("plan grants prohibited runtime or mutation authority")
	}
	if err := validatePhaseDBinding(plan.PhaseDBinding); err != nil {
		return err
	}
	if err := validateIsolation(plan.Isolation); err != nil {
		return err
	}
	if err := validateOwnership(plan.Ownership); err != nil {
		return err
	}
	if err := validateContext(plan.Context); err != nil {
		return err
	}
	if err := validateMCMWait(plan.MCMWait); err != nil {
		return err
	}
	if err := validateRetry(plan.Retry, plan.MCMWait.TimeoutMS); err != nil {
		return err
	}
	if !plan.Abort.UnexpectedDialog || !plan.Abort.FocusLoss || !plan.Abort.ProtectedDialog || !plan.Abort.CredentialPrompt || !plan.Abort.EULAPrompt || !plan.Abort.LoginPrompt || !plan.Abort.CloudConflict || !plan.Abort.FailClosed {
		return errors.New("abort policy is not fail-closed")
	}
	if !plan.Capture.PlanningOnly || plan.Capture.CaptureScope != CaptureScopeGameClientOnly || !plan.Capture.PrivacyRedactionRequired || plan.Capture.LocalAbsolutePathPersistence || plan.Capture.CredentialMaterialPersistence || plan.Capture.RuntimeCaptureAuthorized {
		return errors.New("capture plan violates privacy or runtime authority boundary")
	}
	if err := validateProtectedState(plan.ProtectedState); err != nil {
		return err
	}
	if !plan.CloudSave.DetectionRequired || plan.CloudSave.OnDetected != CloudSaveAbortDisposition || plan.CloudSave.InteractionAuthorized {
		return errors.New("cloud-save policy must detect and abort without interaction")
	}
	if !plan.Shutdown.CurrentTransactionOnly || !plan.Shutdown.ProcessTreeIdentityRequired || plan.Shutdown.ProcessTerminationAuthorized {
		return errors.New("shutdown plan widens process authority")
	}
	if !validSHA(plan.Recovery.RollbackPlanSHA256) || !validSHA(plan.Recovery.ReplayKeySHA256) || !plan.Recovery.RollbackRequired || !plan.Recovery.ReplaySafe {
		return errors.New("rollback or replay safety is invalid")
	}
	if err := validateSignals(plan.RequiredPassSignals); err != nil {
		return err
	}
	if !plan.MultipleIndependentRuntimeSignalsRequired {
		return errors.New("multiple independent runtime signals are not required")
	}
	if !validSHA(plan.PlanSealSHA256) {
		return errors.New("plan seal is invalid")
	}
	expectedSeal, err := planSeal(plan)
	if err != nil {
		return err
	}
	if plan.PlanSealSHA256 != expectedSeal {
		return errors.New("plan seal does not bind canonical plan semantics")
	}
	return nil
}

func buildPlanFromDecision(decision mcmconfigadapter.Decision, contractHash, mutationHash, decisionHash string, spec Spec) (Plan, error) {
	if err := validatePhaseDDecisionBoundary(decision, contractHash, mutationHash, decisionHash); err != nil {
		return Plan{}, err
	}
	if err := validateSpec(spec); err != nil {
		return Plan{}, err
	}
	totalBudget := spec.MaxAttempts*spec.PerAttemptTimeoutMS + (spec.MaxAttempts-1)*spec.RetryBackoffMS
	plan := Plan{
		SchemaVersion:                            SchemaVersion,
		DevelopmentOnly:                          true,
		PlanningOnly:                             true,
		ModelOnly:                                true,
		PhaseEModelScope:                         ModelScopeSyntheticIsolated,
		PhaseBRealLocalCapabilityEvidenceStatus:  PhaseBRealEvidenceOutstanding,
		PhaseBRuntimeEvidenceSubstitutionAllowed: false,
		RuntimeEvidenceStatus:                    RuntimeEvidenceUnknown,
		Disposition:                              ExternalAuthorizationNeeded,
		PhaseDBinding: PhaseDBinding{
			DecisionSHA256:  decisionHash,
			ContractSHA256:  contractHash,
			MutationSHA256:  mutationHash,
			SubjectSHA256:   decision.Subject.SubjectSHA256,
			SelectedAdapter: decision.SelectedAdapter,
			Disposition:     decision.Disposition,
			RuntimeEvidence: decision.RuntimeEvidenceStatus,
		},
		Isolation: IsolationNamespace{
			ProfileNamespaceID:                 spec.DisposableProfileNamespaceID,
			SaveNamespaceID:                    spec.DisposableSaveNamespaceID,
			Disposable:                         true,
			ExistingProtectedStateReuseAllowed: false,
		},
		Ownership: OwnershipBinding{
			TransactionID:                 spec.TransactionID,
			ProcessTreeID:                 spec.ProcessTreeID,
			ExclusiveTransactionOwnership: true,
			ExclusiveProcessTreeOwnership: true,
		},
		Context: FixedContext{
			WindowContextID:              spec.WindowContextID,
			DisplayContextID:             spec.DisplayContextID,
			InputContextID:               spec.InputContextID,
			FixedWindowRequired:          true,
			ForegroundFocusRequired:      true,
			InputContextDriftFailsClosed: true,
		},
		MCMWait: MCMRegistrationWait{
			SKSEIdentity:                 spec.SKSEIdentity,
			SkyUIIdentity:                spec.SkyUIIdentity,
			MCMMenuIdentity:              spec.MCMMenuIdentity,
			PollIntervalMS:               spec.RegistrationPollIntervalMS,
			TimeoutMS:                    spec.RegistrationTimeoutMS,
			RequiredObservations:         []string{"SKSE_READY", "SKYUI_READY", "MCM_REGISTRATION_STABLE"},
			RuntimeObservationAuthorized: false,
		},
		Retry: RetryPolicy{
			MaxAttempts:         spec.MaxAttempts,
			PerAttemptTimeoutMS: spec.PerAttemptTimeoutMS,
			RetryBackoffMS:      spec.RetryBackoffMS,
			TotalBudgetMS:       totalBudget,
			Bounded:             true,
		},
		Abort: AbortPolicy{
			UnexpectedDialog: true,
			FocusLoss:        true,
			ProtectedDialog:  true,
			CredentialPrompt: true,
			EULAPrompt:       true,
			LoginPrompt:      true,
			CloudConflict:    true,
			FailClosed:       true,
		},
		Capture: CapturePlan{
			PlanningOnly:                  true,
			CaptureScope:                  CaptureScopeGameClientOnly,
			PrivacyRedactionRequired:      true,
			LocalAbsolutePathPersistence:  false,
			CredentialMaterialPersistence: false,
			RuntimeCaptureAuthorized:      false,
		},
		ProtectedState: ProtectedStateGuard{
			ProfilePreManifestSHA256:          spec.ProtectedProfileManifestSHA256,
			ProfileExpectedPostManifestSHA256: spec.ProtectedProfileManifestSHA256,
			SavePreManifestSHA256:             spec.ProtectedSaveManifestSHA256,
			SaveExpectedPostManifestSHA256:    spec.ProtectedSaveManifestSHA256,
			NoDriftRequired:                   true,
			RealSaveAccessAuthorized:          false,
			FormalProfileWriteAuthorized:      false,
		},
		CloudSave: CloudSavePolicy{
			DetectionRequired:     true,
			OnDetected:            CloudSaveAbortDisposition,
			InteractionAuthorized: false,
		},
		Shutdown: ShutdownPolicy{
			CurrentTransactionOnly:       true,
			ProcessTreeIdentityRequired:  true,
			ProcessTerminationAuthorized: false,
		},
		Recovery: RecoveryPolicy{
			RollbackPlanSHA256: spec.RollbackPlanSHA256,
			ReplayKeySHA256:    spec.ReplayKeySHA256,
			RollbackRequired:   true,
			ReplaySafe:         true,
		},
		RequiredPassSignals:                       canonicalSignals(),
		MultipleIndependentRuntimeSignalsRequired: true,
		SeparateRuntimeGateRequired:               true,
		RuntimeExecutionAuthorized:                false,
		GameOrMO2ExecutionAuthorized:              false,
		SKSELaunchAuthorized:                      false,
		UIInputAuthorized:                         false,
		SaveOrCosaveWriteAuthorized:               false,
		ProcessTerminationAuthorized:              false,
		FilesystemMutationAuthorized:              false,
		CloudInteractionAuthorized:                false,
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

func validatePhaseDDecisionBoundary(decision mcmconfigadapter.Decision, contractHash, mutationHash, decisionHash string) error {
	if !validSHA(contractHash) || !validSHA(mutationHash) || !validSHA(decisionHash) {
		return errors.New("Phase C/D byte bindings are invalid")
	}
	if !decision.PlanningOnly || !decision.ModelOnly || decision.PhaseDModelScope != mcmconfigadapter.PhaseDModelScopeSyntheticIsolated {
		return errors.New("Phase D decision is outside synthetic isolated model scope")
	}
	if decision.PhaseBRealLocalCapabilityEvidenceStatus != mcmconfigadapter.PhaseBRealLocalEvidenceOutstanding || decision.PhaseBRuntimeEvidenceSubstitutionAllowed {
		return errors.New("Phase D decision substitutes missing Phase B evidence")
	}
	if decision.RuntimeEvidenceStatus != RuntimeEvidenceUnknown || decision.RuntimeExecutionAuthorized || decision.FilesystemMutationAuthorized || decision.RuntimeUIOrWriteAuthorityGranted || !decision.SeparateRuntimeGateRequired {
		return errors.New("Phase D decision widens runtime or write authority")
	}
	if decision.PhaseCContractSHA256 != contractHash || decision.PhaseCMutationPlanSHA256 != mutationHash || !validSHA(decision.Subject.SubjectSHA256) {
		return errors.New("Phase D predecessor byte or subject binding is invalid")
	}
	switch decision.Disposition {
	case mcmconfigadapter.DispositionReadyForSeparateRuntimeGate,
		mcmconfigadapter.DispositionRuntimeUnknown,
		mcmconfigadapter.DispositionAutomationGap,
		mcmconfigadapter.DispositionHumanEvidenceRequired:
	default:
		return errors.New("Phase D disposition is invalid")
	}
	return nil
}

func validatePhaseDBinding(binding PhaseDBinding) error {
	if !validSHA(binding.DecisionSHA256) || !validSHA(binding.ContractSHA256) || !validSHA(binding.MutationSHA256) || !validSHA(binding.SubjectSHA256) {
		return errors.New("Phase D binding hashes are invalid")
	}
	if binding.RuntimeEvidence != RuntimeEvidenceUnknown {
		return errors.New("Phase D runtime evidence must remain unknown")
	}
	switch binding.Disposition {
	case mcmconfigadapter.DispositionReadyForSeparateRuntimeGate,
		mcmconfigadapter.DispositionRuntimeUnknown,
		mcmconfigadapter.DispositionAutomationGap,
		mcmconfigadapter.DispositionHumanEvidenceRequired:
	default:
		return errors.New("Phase D binding disposition is invalid")
	}
	return nil
}

func validateSpec(spec Spec) error {
	for name, value := range map[string]string{
		"transaction":       spec.TransactionID,
		"process tree":      spec.ProcessTreeID,
		"profile namespace": spec.DisposableProfileNamespaceID,
		"save namespace":    spec.DisposableSaveNamespaceID,
		"window context":    spec.WindowContextID,
		"display context":   spec.DisplayContextID,
		"input context":     spec.InputContextID,
		"SKSE":              spec.SKSEIdentity,
		"SkyUI":             spec.SkyUIIdentity,
		"MCM menu":          spec.MCMMenuIdentity,
	} {
		if err := validateOpaqueID(value); err != nil {
			return fmt.Errorf("%s identity: %w", name, err)
		}
	}
	if spec.DisposableProfileNamespaceID == spec.DisposableSaveNamespaceID || spec.TransactionID == spec.ProcessTreeID {
		return errors.New("isolation or ownership identities must be distinct")
	}
	if spec.RegistrationPollIntervalMS < 250 || spec.RegistrationPollIntervalMS > 5000 {
		return errors.New("registration poll interval is outside 250..5000 ms")
	}
	if spec.RegistrationTimeoutMS < 5000 || spec.RegistrationTimeoutMS > 180000 {
		return errors.New("registration timeout is outside 5000..180000 ms")
	}
	if spec.MaxAttempts < 1 || spec.MaxAttempts > 3 {
		return errors.New("max attempts is outside 1..3")
	}
	if spec.PerAttemptTimeoutMS < 5000 || spec.PerAttemptTimeoutMS > 120000 || spec.RegistrationTimeoutMS > spec.PerAttemptTimeoutMS {
		return errors.New("per-attempt timeout is invalid")
	}
	if spec.RetryBackoffMS < 0 || spec.RetryBackoffMS > 10000 {
		return errors.New("retry backoff is outside 0..10000 ms")
	}
	totalBudget := spec.MaxAttempts*spec.PerAttemptTimeoutMS + (spec.MaxAttempts-1)*spec.RetryBackoffMS
	if totalBudget > 300000 {
		return errors.New("total retry budget exceeds 300000 ms")
	}
	for name, value := range map[string]string{
		"protected profile manifest": spec.ProtectedProfileManifestSHA256,
		"protected save manifest":    spec.ProtectedSaveManifestSHA256,
		"rollback plan":              spec.RollbackPlanSHA256,
		"replay key":                 spec.ReplayKeySHA256,
	} {
		if !validSHA(value) {
			return fmt.Errorf("%s SHA-256 is invalid", name)
		}
	}
	return nil
}

func validateIsolation(v IsolationNamespace) error {
	if err := validateOpaqueID(v.ProfileNamespaceID); err != nil {
		return err
	}
	if err := validateOpaqueID(v.SaveNamespaceID); err != nil {
		return err
	}
	if v.ProfileNamespaceID == v.SaveNamespaceID || !v.Disposable || v.ExistingProtectedStateReuseAllowed {
		return errors.New("profile/save namespace isolation is invalid")
	}
	return nil
}

func validateOwnership(v OwnershipBinding) error {
	if err := validateOpaqueID(v.TransactionID); err != nil {
		return err
	}
	if err := validateOpaqueID(v.ProcessTreeID); err != nil {
		return err
	}
	if v.TransactionID == v.ProcessTreeID || !v.ExclusiveTransactionOwnership || !v.ExclusiveProcessTreeOwnership {
		return errors.New("exclusive transaction/process-tree ownership is invalid")
	}
	return nil
}

func validateContext(v FixedContext) error {
	for _, id := range []string{v.WindowContextID, v.DisplayContextID, v.InputContextID} {
		if err := validateOpaqueID(id); err != nil {
			return err
		}
	}
	if !v.FixedWindowRequired || !v.ForegroundFocusRequired || !v.InputContextDriftFailsClosed {
		return errors.New("fixed display/input context binding is invalid")
	}
	return nil
}

func validateMCMWait(v MCMRegistrationWait) error {
	for _, id := range []string{v.SKSEIdentity, v.SkyUIIdentity, v.MCMMenuIdentity} {
		if err := validateOpaqueID(id); err != nil {
			return err
		}
	}
	if v.PollIntervalMS < 250 || v.PollIntervalMS > 5000 || v.TimeoutMS < 5000 || v.TimeoutMS > 180000 || v.RuntimeObservationAuthorized {
		return errors.New("MCM registration wait model is invalid")
	}
	expected := []string{"SKSE_READY", "SKYUI_READY", "MCM_REGISTRATION_STABLE"}
	if !reflect.DeepEqual(v.RequiredObservations, expected) {
		return errors.New("MCM registration observation order drifted")
	}
	return nil
}

func validateRetry(v RetryPolicy, registrationTimeout int) error {
	if v.MaxAttempts < 1 || v.MaxAttempts > 3 || v.PerAttemptTimeoutMS < 5000 || v.PerAttemptTimeoutMS > 120000 || v.RetryBackoffMS < 0 || v.RetryBackoffMS > 10000 || !v.Bounded {
		return errors.New("retry policy is invalid")
	}
	expected := v.MaxAttempts*v.PerAttemptTimeoutMS + (v.MaxAttempts-1)*v.RetryBackoffMS
	if expected != v.TotalBudgetMS || expected > 300000 || registrationTimeout > v.PerAttemptTimeoutMS {
		return errors.New("retry budget is inconsistent or unbounded")
	}
	return nil
}

func validateProtectedState(v ProtectedStateGuard) error {
	if !validSHA(v.ProfilePreManifestSHA256) || !validSHA(v.ProfileExpectedPostManifestSHA256) || !validSHA(v.SavePreManifestSHA256) || !validSHA(v.SaveExpectedPostManifestSHA256) {
		return errors.New("protected-state manifest binding is invalid")
	}
	if v.ProfilePreManifestSHA256 != v.ProfileExpectedPostManifestSHA256 || v.SavePreManifestSHA256 != v.SaveExpectedPostManifestSHA256 || !v.NoDriftRequired || v.RealSaveAccessAuthorized || v.FormalProfileWriteAuthorized {
		return errors.New("protected profile/save no-drift boundary is invalid")
	}
	return nil
}

func validateSignals(signals []SignalRequirement) error {
	expected := canonicalSignals()
	if len(signals) != len(expected) {
		return errors.New("runtime pass signal count drifted")
	}
	domains := map[string]bool{}
	for i, signal := range signals {
		if !reflect.DeepEqual(signal, expected[i]) {
			return fmt.Errorf("runtime pass signal %d drifted", i)
		}
		if domains[signal.IndependenceDomain] {
			return errors.New("runtime pass signals are not independent")
		}
		domains[signal.IndependenceDomain] = true
	}
	if len(domains) < 3 {
		return errors.New("fewer than three independent runtime signal domains")
	}
	return nil
}

func canonicalSignals() []SignalRequirement {
	return []SignalRequirement{
		{Name: "PROCESS_TREE_OWNERSHIP_CONFIRMED", IndependenceDomain: "PROCESS", ObservationRequired: true, Observed: false},
		{Name: "FIXED_GAME_WINDOW_CONTEXT_CONFIRMED", IndependenceDomain: "WINDOW", ObservationRequired: true, Observed: false},
		{Name: "SKSE_READY_SIGNAL", IndependenceDomain: "SKSE", ObservationRequired: true, Observed: false},
		{Name: "SKYUI_MCM_REGISTRATION_SIGNAL", IndependenceDomain: "MCM", ObservationRequired: true, Observed: false},
		{Name: "PROTECTED_STATE_NO_DRIFT_SIGNAL", IndependenceDomain: "STATE", ObservationRequired: true, Observed: false},
	}
}

func specFromPlan(plan Plan) Spec {
	return Spec{
		TransactionID:                  plan.Ownership.TransactionID,
		ProcessTreeID:                  plan.Ownership.ProcessTreeID,
		DisposableProfileNamespaceID:   plan.Isolation.ProfileNamespaceID,
		DisposableSaveNamespaceID:      plan.Isolation.SaveNamespaceID,
		WindowContextID:                plan.Context.WindowContextID,
		DisplayContextID:               plan.Context.DisplayContextID,
		InputContextID:                 plan.Context.InputContextID,
		SKSEIdentity:                   plan.MCMWait.SKSEIdentity,
		SkyUIIdentity:                  plan.MCMWait.SkyUIIdentity,
		MCMMenuIdentity:                plan.MCMWait.MCMMenuIdentity,
		RegistrationPollIntervalMS:     plan.MCMWait.PollIntervalMS,
		RegistrationTimeoutMS:          plan.MCMWait.TimeoutMS,
		MaxAttempts:                    plan.Retry.MaxAttempts,
		PerAttemptTimeoutMS:            plan.Retry.PerAttemptTimeoutMS,
		RetryBackoffMS:                 plan.Retry.RetryBackoffMS,
		ProtectedProfileManifestSHA256: plan.ProtectedState.ProfilePreManifestSHA256,
		ProtectedSaveManifestSHA256:    plan.ProtectedState.SavePreManifestSHA256,
		RollbackPlanSHA256:             plan.Recovery.RollbackPlanSHA256,
		ReplayKeySHA256:                plan.Recovery.ReplayKeySHA256,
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
	if strings.Contains(lower, "user") || strings.Contains(lower, "profile") || strings.Contains(lower, "github") {
		return errors.New("opaque identity contains disallowed identity-bearing text")
	}
	return nil
}

func validSHA(value string) bool {
	if len(value) != 64 {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func shaBytes(raw []byte) string {
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:])
}

func rejectDuplicateOrCaseFoldEquivalentJSONKeys(raw []byte) error {
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	if err := walkJSONValue(dec); err != nil {
		return err
	}
	if err := requireJSONEOF(dec); err != nil {
		return err
	}
	return nil
}

func walkJSONValue(dec *json.Decoder) error {
	tok, err := dec.Token()
	if err != nil {
		return err
	}
	delim, ok := tok.(json.Delim)
	if !ok {
		return nil
	}
	switch delim {
	case '{':
		seen := map[string]string{}
		for dec.More() {
			keyTok, err := dec.Token()
			if err != nil {
				return err
			}
			key, ok := keyTok.(string)
			if !ok {
				return errors.New("JSON object key is not a string")
			}
			folded := strings.ToLower(key)
			if previous, exists := seen[folded]; exists {
				return fmt.Errorf("duplicate or case-fold-equivalent JSON key %q conflicts with %q", key, previous)
			}
			seen[folded] = key
			if err := walkJSONValue(dec); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil || end != json.Delim('}') {
			return errors.New("unterminated JSON object")
		}
	case '[':
		for dec.More() {
			if err := walkJSONValue(dec); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil || end != json.Delim(']') {
			return errors.New("unterminated JSON array")
		}
	default:
		return errors.New("unexpected JSON delimiter")
	}
	return nil
}

func requireJSONEOF(dec *json.Decoder) error {
	var extra any
	err := dec.Decode(&extra)
	if errors.Is(err, io.EOF) {
		return nil
	}
	if err == nil {
		return errors.New("unexpected trailing JSON value")
	}
	return err
}
