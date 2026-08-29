package mcmconfigadapter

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

	"skyrimmodops/supervisor/internal/runtimesettingscontract"
)

const (
	AdapterOfflineFiles           = "OFFLINE_FILES"
	AdapterDocumentedAPI          = "DOCUMENTED_PAPYRUS_MODEVENT_API"
	AdapterReviewedMCMPlayback    = "REVIEWED_MCM_PLAYBACK"
	AdapterStateAwareUIAutomation = "STATE_AWARE_UI_AUTOMATION"

	AssessmentModelEligible         = "MODEL_ELIGIBLE"
	AssessmentRuntimeUnknown        = "RUNTIME_UNKNOWN"
	AssessmentAutomationGap         = "AUTOMATION_GAP"
	AssessmentHumanEvidenceRequired = "HUMAN_EVIDENCE_REQUIRED"

	DispositionReadyForSeparateRuntimeGate = "READY_FOR_SEPARATE_RUNTIME_GATE"
	DispositionRuntimeUnknown              = "RUNTIME_UNKNOWN"
	DispositionAutomationGap               = "AUTOMATION_GAP"
	DispositionHumanEvidenceRequired       = "HUMAN_EVIDENCE_REQUIRED"

	PhaseBRealLocalEvidenceOutstanding = "OUTSTANDING_NOT_SUBSTITUTED"
	PhaseDModelScopeSyntheticIsolated  = "SYNTHETIC_ISOLATED_ONLY"

	EvidenceTypeDerivedPhaseCModelRule = "DERIVED_PHASE_C_MODEL_RULE"
	EvidenceProducerID                 = "producer_event178_phase_d_model_0001"
	EvidenceProvenanceDeterministic    = "DETERMINISTIC_MODEL_RULE"

	ReasonOfflineModelEligible      = "PHASE_C_OFFLINE_SOURCE_MODEL_ELIGIBLE"
	ReasonSourceNotOffline          = "PHASE_C_SOURCE_NOT_OFFLINE_FILES"
	ReasonAPIRuntimeEvidenceUnknown = "PHASE_B_API_CAPABILITY_EVIDENCE_OUTSTANDING"
	ReasonSourceNotAPI              = "PHASE_C_SOURCE_NOT_DOCUMENTED_API"
	ReasonMCMRuntimeEvidenceUnknown = "PHASE_C_MCM_RUNTIME_EVIDENCE_REQUIRED"
	ReasonSourceNotMCM              = "PHASE_C_SOURCE_NOT_MCM_PLAYBACK"
	ReasonUIHumanEvidenceRequired   = "PHASE_C_STATE_AWARE_UI_REVIEW_REQUIRED"
	ReasonSourceNotUI               = "PHASE_C_SOURCE_NOT_STATE_AWARE_UI"

	CapabilityOfflineFilesID  = "capability_offline_files_0001"
	CapabilityDocumentedAPIID = "capability_papyrus_api_0001"
	CapabilityMCMPlaybackID   = "capability_mcm_playback_0001"
	CapabilityUIAutomationID  = "capability_ui_automation_0001"

	MaxRawDecisionBytes       = 64 * 1024
	MaxRawPhaseCContractBytes = 256 * 1024
	MaxRawPhaseCPlanBytes     = 256 * 1024
)

var (
	opaqueIDPattern        = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{15,127}$`)
	postconditionPattern   = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.:-]{0,191}$`)
	canonicalAdapterLadder = []string{
		AdapterOfflineFiles,
		AdapterDocumentedAPI,
		AdapterReviewedMCMPlayback,
		AdapterStateAwareUIAutomation,
	}
	errCanonicalPhaseCAdmissionRequired = errors.New("canonical raw Phase C admission is required")
)

type IdentityPreconditions struct {
	ModID     string `json:"mod_id"`
	PluginID  string `json:"plugin_id"`
	ScriptID  string `json:"script_id"`
	MenuID    string `json:"menu_id"`
	RuntimeID string `json:"runtime_id"`
}

type AdapterCandidate struct {
	Adapter                 string                `json:"adapter"`
	Identity                IdentityPreconditions `json:"identity"`
	ObservablePostcondition string                `json:"observable_postcondition"`
}

type AdapterSubject struct {
	SourceID         string                `json:"source_id"`
	Format           string                `json:"format"`
	ApplicationPhase string                `json:"application_phase"`
	SettingIDs       []string              `json:"setting_ids"`
	Selectors        []string              `json:"selectors"`
	Identity         IdentityPreconditions `json:"identity"`
	SubjectSHA256    string                `json:"subject_sha256"`
}

type AssessmentEvidence struct {
	SchemaVersion                           string `json:"schema_version"`
	SubjectSHA256                           string `json:"subject_sha256"`
	EvidenceType                            string `json:"evidence_type"`
	EvidenceSHA256                          string `json:"evidence_sha256"`
	ProducerID                              string `json:"producer_id"`
	ProvenanceKind                          string `json:"provenance_kind"`
	IndependentReviewCompleted              bool   `json:"independent_review_completed"`
	ReasonCode                              string `json:"reason_code"`
	CapabilityPrerequisiteID                string `json:"capability_prerequisite_id"`
	PhaseBUnknownCapabilitiesNotSubstituted bool   `json:"phase_b_unknown_capabilities_not_substituted"`
	EvidenceInstanceID                      string `json:"evidence_instance_id"`
}

type EvaluatedCandidate struct {
	Adapter                 string                `json:"adapter"`
	Identity                IdentityPreconditions `json:"identity"`
	Assessment              string                `json:"assessment"`
	ObservablePostcondition string                `json:"observable_postcondition"`
	Evidence                AssessmentEvidence    `json:"evidence"`
}

type Decision struct {
	SchemaVersion                            string                `json:"schema_version"`
	PlanningOnly                             bool                  `json:"planning_only"`
	ModelOnly                                bool                  `json:"model_only"`
	PhaseDModelScope                         string                `json:"phase_d_model_scope"`
	PhaseBRealLocalCapabilityEvidenceStatus  string                `json:"phase_b_real_local_capability_evidence_status"`
	PhaseBRuntimeEvidenceSubstitutionAllowed bool                  `json:"phase_b_runtime_evidence_substitution_allowed"`
	RuntimeEvidenceStatus                    string                `json:"runtime_evidence_status"`
	RuntimeExecutionAuthorized               bool                  `json:"runtime_execution_authorized"`
	FilesystemMutationAuthorized             bool                  `json:"filesystem_mutation_authorized"`
	RuntimeUIOrWriteAuthorityGranted         bool                  `json:"runtime_ui_or_write_authority_granted"`
	SeparateRuntimeGateRequired              bool                  `json:"separate_runtime_gate_required"`
	PhaseCContractSHA256                     string                `json:"phase_c_contract_sha256"`
	PhaseCMutationPlanSHA256                 string                `json:"phase_c_mutation_plan_sha256"`
	Subject                                  AdapterSubject        `json:"subject"`
	Candidates                               []EvaluatedCandidate  `json:"candidates"`
	SelectedAdapter                          string                `json:"selected_adapter"`
	SelectedIdentity                         IdentityPreconditions `json:"selected_identity"`
	ObservablePostcondition                  string                `json:"observable_postcondition"`
	Disposition                              string                `json:"disposition"`
	RollbackSHA256                           string                `json:"rollback_sha256"`
	PostWriteSealSHA256                      string                `json:"post_write_seal_sha256"`
	IdempotencyKeySHA256                     string                `json:"idempotency_key_sha256"`
	ReplaySafe                               bool                  `json:"replay_safe"`
	RollbackRequired                         bool                  `json:"rollback_required"`
	DecisionSealSHA256                       string                `json:"decision_seal_sha256"`
}

// PhaseCAdmission is intentionally opaque. It can only be constructed by
// AdmitPhaseC from canonical raw Event177 bytes, preventing permissively decoded
// aliases or omitted zero-valued fields from becoming predecessor evidence.
type PhaseCAdmission struct {
	contract          runtimesettingscontract.Contract
	plan              runtimesettingscontract.MutationPlan
	contractRawSHA256 string
	planRawSHA256     string
}

func AdmitPhaseC(contractRaw, planRaw []byte) (PhaseCAdmission, error) {
	if err := canonicalPhaseCRaw(contractRaw, MaxRawPhaseCContractBytes, "contract"); err != nil {
		return PhaseCAdmission{}, err
	}
	c, err := runtimesettingscontract.DecodeContract(contractRaw)
	if err != nil {
		return PhaseCAdmission{}, fmt.Errorf("Phase C contract admission: %w", err)
	}
	canonicalContract, err := json.Marshal(c)
	if err != nil {
		return PhaseCAdmission{}, err
	}
	if !bytes.Equal(contractRaw, canonicalContract) {
		return PhaseCAdmission{}, errors.New("Phase C contract raw bytes are not canonical")
	}

	if err := canonicalPhaseCRaw(planRaw, MaxRawPhaseCPlanBytes, "mutation plan"); err != nil {
		return PhaseCAdmission{}, err
	}
	p, err := runtimesettingscontract.DecodeMutationPlan(planRaw, c)
	if err != nil {
		return PhaseCAdmission{}, fmt.Errorf("Phase C mutation plan admission: %w", err)
	}
	canonicalPlan, err := json.Marshal(p)
	if err != nil {
		return PhaseCAdmission{}, err
	}
	if !bytes.Equal(planRaw, canonicalPlan) {
		return PhaseCAdmission{}, errors.New("Phase C mutation plan raw bytes are not canonical")
	}

	return PhaseCAdmission{
		contract:          c,
		plan:              p,
		contractRawSHA256: shaBytes(contractRaw),
		planRawSHA256:     shaBytes(planRaw),
	}, nil
}

func CanonicalIdentityFromAdmission(a PhaseCAdmission) (IdentityPreconditions, error) {
	if err := validateAdmission(a); err != nil {
		return IdentityPreconditions{}, err
	}
	_, _, identity, err := deriveSubject(a.contract, a.plan)
	return identity, err
}

// The typed-input entry points are retained only as a compile-time-compatible
// fail-closed surface. Phase D may not accept typed Event177 values without the
// canonical raw admission boundary above.
func BuildDecision(runtimesettingscontract.Contract, runtimesettingscontract.MutationPlan, []AdapterCandidate) (Decision, error) {
	return Decision{}, errCanonicalPhaseCAdmissionRequired
}

func ValidateDecision(runtimesettingscontract.Contract, runtimesettingscontract.MutationPlan, Decision) error {
	return errCanonicalPhaseCAdmissionRequired
}

func DecodeDecision(runtimesettingscontract.Contract, runtimesettingscontract.MutationPlan, []byte) (Decision, error) {
	return Decision{}, errCanonicalPhaseCAdmissionRequired
}

func BuildDecisionFromAdmission(a PhaseCAdmission, candidates []AdapterCandidate) (Decision, error) {
	if err := validateAdmission(a); err != nil {
		return Decision{}, err
	}
	return buildDecision(a.contract, a.plan, candidates)
}

func ValidateDecisionFromAdmission(a PhaseCAdmission, d Decision) error {
	if err := validateAdmission(a); err != nil {
		return err
	}
	return validateDecision(a.contract, a.plan, d)
}

func DecodeDecisionFromAdmission(a PhaseCAdmission, raw []byte) (Decision, error) {
	if err := validateAdmission(a); err != nil {
		return Decision{}, err
	}
	if len(raw) == 0 || len(raw) > MaxRawDecisionBytes {
		return Decision{}, fmt.Errorf("decision document size %d is outside 1..%d bytes", len(raw), MaxRawDecisionBytes)
	}
	if err := rejectDuplicateOrCaseFoldEquivalentJSONKeys(raw); err != nil {
		return Decision{}, err
	}
	if err := validateDecisionJSONShape(raw); err != nil {
		return Decision{}, err
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	var d Decision
	if err := dec.Decode(&d); err != nil {
		return Decision{}, err
	}
	if err := requireJSONEOF(dec); err != nil {
		return Decision{}, err
	}
	if err := validateDecision(a.contract, a.plan, d); err != nil {
		return Decision{}, err
	}
	return d, nil
}

func canonicalPhaseCRaw(raw []byte, max int, label string) error {
	if len(raw) == 0 || len(raw) > max {
		return fmt.Errorf("Phase C %s size %d is outside 1..%d bytes", label, len(raw), max)
	}
	if err := rejectDuplicateOrCaseFoldEquivalentJSONKeys(raw); err != nil {
		return fmt.Errorf("Phase C %s raw JSON: %w", label, err)
	}
	return nil
}

func validateAdmission(a PhaseCAdmission) error {
	if a.contractRawSHA256 == "" || a.planRawSHA256 == "" {
		return errCanonicalPhaseCAdmissionRequired
	}
	if err := runtimesettingscontract.ValidateContract(a.contract); err != nil {
		return fmt.Errorf("admitted Phase C contract: %w", err)
	}
	if err := runtimesettingscontract.ValidateMutationPlan(a.contract, a.plan); err != nil {
		return fmt.Errorf("admitted Phase C mutation plan: %w", err)
	}
	contractRaw, err := json.Marshal(a.contract)
	if err != nil || shaBytes(contractRaw) != a.contractRawSHA256 {
		return errors.New("admitted Phase C contract byte identity drifted")
	}
	planRaw, err := json.Marshal(a.plan)
	if err != nil || shaBytes(planRaw) != a.planRawSHA256 {
		return errors.New("admitted Phase C mutation plan byte identity drifted")
	}
	return nil
}

func validateDecision(c runtimesettingscontract.Contract, p runtimesettingscontract.MutationPlan, d Decision) error {
	if d.SchemaVersion != "modops.event178-mcm-config-adapter-engine-decision.v2" || !d.PlanningOnly || !d.ModelOnly || d.PhaseDModelScope != PhaseDModelScopeSyntheticIsolated || d.PhaseBRealLocalCapabilityEvidenceStatus != PhaseBRealLocalEvidenceOutstanding || d.PhaseBRuntimeEvidenceSubstitutionAllowed || d.RuntimeEvidenceStatus != runtimesettingscontract.RuntimeEvidenceUnknown || d.RuntimeExecutionAuthorized || d.FilesystemMutationAuthorized || d.RuntimeUIOrWriteAuthorityGranted || !d.SeparateRuntimeGateRequired || !d.ReplaySafe || !d.RollbackRequired {
		return errors.New("decision identity or authority boundary is invalid")
	}
	if !validSHA(d.DecisionSealSHA256) {
		return errors.New("decision seal is invalid")
	}
	inputs := make([]AdapterCandidate, len(d.Candidates))
	for i, candidate := range d.Candidates {
		inputs[i] = AdapterCandidate{
			Adapter:                 candidate.Adapter,
			Identity:                candidate.Identity,
			ObservablePostcondition: candidate.ObservablePostcondition,
		}
	}
	expected, err := buildDecision(c, p, inputs)
	if err != nil {
		return err
	}
	if !reflect.DeepEqual(d, expected) {
		return errors.New("decision semantic binding is invalid")
	}
	return nil
}

func buildDecision(c runtimesettingscontract.Contract, p runtimesettingscontract.MutationPlan, candidates []AdapterCandidate) (Decision, error) {
	if err := runtimesettingscontract.ValidateContract(c); err != nil {
		return Decision{}, err
	}
	if err := runtimesettingscontract.ValidateMutationPlan(c, p); err != nil {
		return Decision{}, err
	}
	if !c.PlanningOnly || c.RuntimeEvidenceDefault != runtimesettingscontract.RuntimeEvidenceUnknown || c.RuntimeExecutionAuthorized || c.FilesystemMutationAuthorized || !c.SeparateRuntimeGateRequired || !p.PlanningOnly || p.RuntimeEvidenceStatus != runtimesettingscontract.RuntimeEvidenceUnknown || p.RuntimeExecutionAuthorized || p.FilesystemMutationAuthorized || !p.SeparateRuntimeGateRequired {
		return Decision{}, errors.New("phase C input widens runtime or write authority")
	}
	if len(candidates) != len(canonicalAdapterLadder) {
		return Decision{}, fmt.Errorf("adapter decision requires explicit accounting for all %d canonical tiers", len(canonicalAdapterLadder))
	}

	subject, source, canonicalIdentity, err := deriveSubject(c, p)
	if err != nil {
		return Decision{}, err
	}
	cloned := append([]AdapterCandidate(nil), candidates...)
	for i, candidate := range cloned {
		if candidate.Adapter != canonicalAdapterLadder[i] {
			return Decision{}, fmt.Errorf("adapter candidate %d must be canonical tier %s", i, canonicalAdapterLadder[i])
		}
		if err := validateIdentity(candidate.Identity); err != nil {
			return Decision{}, fmt.Errorf("adapter %s identity: %w", candidate.Adapter, err)
		}
		if !reflect.DeepEqual(candidate.Identity, canonicalIdentity) {
			return Decision{}, fmt.Errorf("adapter %s identity is not the canonical identity derived from the exact Phase C source", candidate.Adapter)
		}
		if !postconditionPattern.MatchString(candidate.ObservablePostcondition) || strings.ContainsAny(candidate.ObservablePostcondition, `/\`) {
			return Decision{}, fmt.Errorf("adapter %s observable postcondition is invalid", candidate.Adapter)
		}
	}

	planBytes, err := json.Marshal(p)
	if err != nil {
		return Decision{}, err
	}
	evaluated := make([]EvaluatedCandidate, len(cloned))
	seenEvidence := map[string]struct{}{}
	seenInstances := map[string]struct{}{}
	for i, candidate := range cloned {
		assessment, reason, prerequisite := deriveAssessment(source, candidate.Adapter)
		evidence := buildAssessmentEvidence(subject, candidate, assessment, reason, prerequisite)
		if _, exists := seenEvidence[evidence.EvidenceSHA256]; exists {
			return Decision{}, errors.New("adapter deterministic assessment evidence SHA-256 is duplicated")
		}
		if _, exists := seenInstances[evidence.EvidenceInstanceID]; exists {
			return Decision{}, errors.New("adapter deterministic evidence instance identity is duplicated")
		}
		seenEvidence[evidence.EvidenceSHA256] = struct{}{}
		seenInstances[evidence.EvidenceInstanceID] = struct{}{}
		evaluated[i] = EvaluatedCandidate{
			Adapter:                 candidate.Adapter,
			Identity:                candidate.Identity,
			Assessment:              assessment,
			ObservablePostcondition: candidate.ObservablePostcondition,
			Evidence:                evidence,
		}
	}

	d := Decision{
		SchemaVersion:                            "modops.event178-mcm-config-adapter-engine-decision.v2",
		PlanningOnly:                             true,
		ModelOnly:                                true,
		PhaseDModelScope:                         PhaseDModelScopeSyntheticIsolated,
		PhaseBRealLocalCapabilityEvidenceStatus:  PhaseBRealLocalEvidenceOutstanding,
		PhaseBRuntimeEvidenceSubstitutionAllowed: false,
		RuntimeEvidenceStatus:                    runtimesettingscontract.RuntimeEvidenceUnknown,
		RuntimeExecutionAuthorized:               false,
		FilesystemMutationAuthorized:             false,
		RuntimeUIOrWriteAuthorityGranted:         false,
		SeparateRuntimeGateRequired:              true,
		PhaseCContractSHA256:                     c.ContractSHA256,
		PhaseCMutationPlanSHA256:                 shaBytes(planBytes),
		Subject:                                  subject,
		Candidates:                               evaluated,
		RollbackSHA256:                           p.RollbackSHA256,
		PostWriteSealSHA256:                      p.PostWriteSealSHA256,
		ReplaySafe:                               true,
		RollbackRequired:                         true,
	}

	for _, candidate := range evaluated {
		switch candidate.Assessment {
		case AssessmentAutomationGap:
			continue
		case AssessmentRuntimeUnknown:
			d.SelectedAdapter = candidate.Adapter
			d.SelectedIdentity = candidate.Identity
			d.ObservablePostcondition = candidate.ObservablePostcondition
			d.Disposition = DispositionRuntimeUnknown
		case AssessmentHumanEvidenceRequired:
			d.SelectedAdapter = candidate.Adapter
			d.SelectedIdentity = candidate.Identity
			d.ObservablePostcondition = candidate.ObservablePostcondition
			d.Disposition = DispositionHumanEvidenceRequired
		case AssessmentModelEligible:
			d.SelectedAdapter = candidate.Adapter
			d.SelectedIdentity = candidate.Identity
			d.ObservablePostcondition = candidate.ObservablePostcondition
			d.Disposition = DispositionReadyForSeparateRuntimeGate
		default:
			return Decision{}, errors.New("derived adapter assessment is invalid")
		}
		break
	}
	if d.Disposition == "" {
		d.Disposition = DispositionAutomationGap
	}
	d.IdempotencyKeySHA256 = decisionIdempotencyIdentity(d)
	d.DecisionSealSHA256 = decisionSealIdentity(d)
	return d, nil
}

func deriveSubject(c runtimesettingscontract.Contract, p runtimesettingscontract.MutationPlan) (AdapterSubject, runtimesettingscontract.SourceSpec, IdentityPreconditions, error) {
	settingByID := make(map[string]runtimesettingscontract.SettingSpec, len(c.Settings))
	for _, setting := range c.Settings {
		settingByID[setting.SettingID] = setting
	}
	sourceByID := make(map[string]runtimesettingscontract.SourceSpec, len(c.Sources))
	for _, source := range c.Sources {
		sourceByID[source.SourceID] = source
	}
	var sourceID string
	settingIDs := make([]string, 0, len(p.ProposedSettings))
	selectors := make([]string, 0, len(p.ProposedSettings))
	for _, proposed := range p.ProposedSettings {
		setting, ok := settingByID[proposed.SettingID]
		if !ok {
			return AdapterSubject{}, runtimesettingscontract.SourceSpec{}, IdentityPreconditions{}, fmt.Errorf("Phase C proposed setting %q has no contract setting", proposed.SettingID)
		}
		if sourceID == "" {
			sourceID = setting.SourceID
		} else if setting.SourceID != sourceID {
			return AdapterSubject{}, runtimesettingscontract.SourceSpec{}, IdentityPreconditions{}, errors.New("Phase D requires one exact Phase C source per mutation plan")
		}
		settingIDs = append(settingIDs, setting.SettingID)
		selectors = append(selectors, setting.Selector)
	}
	if sourceID == "" {
		return AdapterSubject{}, runtimesettingscontract.SourceSpec{}, IdentityPreconditions{}, errors.New("Phase D subject has no proposed settings")
	}
	source, ok := sourceByID[sourceID]
	if !ok {
		return AdapterSubject{}, runtimesettingscontract.SourceSpec{}, IdentityPreconditions{}, errors.New("Phase D subject references an unknown Phase C source")
	}
	identity := deriveCanonicalIdentity(c.ContractSHA256, p, source, settingIDs, selectors)
	subject := AdapterSubject{
		SourceID:         source.SourceID,
		Format:           source.Format,
		ApplicationPhase: source.ApplicationPhase,
		SettingIDs:       settingIDs,
		Selectors:        selectors,
		Identity:         identity,
	}
	subject.SubjectSHA256 = subjectIdentity(c.ContractSHA256, p, subject)
	return subject, source, identity, nil
}

func deriveCanonicalIdentity(contractSHA string, p runtimesettingscontract.MutationPlan, source runtimesettingscontract.SourceSpec, settingIDs, selectors []string) IdentityPreconditions {
	planBytes, _ := json.Marshal(p)
	basePayload := struct {
		ContractSHA256 string   `json:"contract_sha256"`
		PlanSHA256     string   `json:"plan_sha256"`
		SourceID       string   `json:"source_id"`
		Format         string   `json:"format"`
		Application    string   `json:"application_phase"`
		SettingIDs     []string `json:"setting_ids"`
		Selectors      []string `json:"selectors"`
	}{contractSHA, shaBytes(planBytes), source.SourceID, source.Format, source.ApplicationPhase, settingIDs, selectors}
	baseRaw, _ := json.Marshal(basePayload)
	base := shaBytes(baseRaw)
	derive := func(prefix string) string {
		return prefix + "_" + shaBytes([]byte(prefix + ":" + base))[:32]
	}
	return IdentityPreconditions{
		ModID:     derive("mod"),
		PluginID:  derive("plugin"),
		ScriptID:  derive("script"),
		MenuID:    derive("menu"),
		RuntimeID: derive("runtime"),
	}
}

func deriveAssessment(source runtimesettingscontract.SourceSpec, adapter string) (string, string, string) {
	switch adapter {
	case AdapterOfflineFiles:
		if source.ApplicationPhase == runtimesettingscontract.PhaseOfflinePrelaunch && source.Format != runtimesettingscontract.FormatMCM {
			return AssessmentModelEligible, ReasonOfflineModelEligible, CapabilityOfflineFilesID
		}
		return AssessmentAutomationGap, ReasonSourceNotOffline, CapabilityOfflineFilesID
	case AdapterDocumentedAPI:
		if source.ApplicationPhase == runtimesettingscontract.PhaseSeparateAPI {
			return AssessmentRuntimeUnknown, ReasonAPIRuntimeEvidenceUnknown, CapabilityDocumentedAPIID
		}
		return AssessmentAutomationGap, ReasonSourceNotAPI, CapabilityDocumentedAPIID
	case AdapterReviewedMCMPlayback:
		if source.Format == runtimesettingscontract.FormatMCM && source.ApplicationPhase == runtimesettingscontract.PhaseSeparateUI {
			return AssessmentRuntimeUnknown, ReasonMCMRuntimeEvidenceUnknown, CapabilityMCMPlaybackID
		}
		return AssessmentAutomationGap, ReasonSourceNotMCM, CapabilityMCMPlaybackID
	case AdapterStateAwareUIAutomation:
		if source.ApplicationPhase == runtimesettingscontract.PhaseSeparateUI {
			return AssessmentHumanEvidenceRequired, ReasonUIHumanEvidenceRequired, CapabilityUIAutomationID
		}
		return AssessmentAutomationGap, ReasonSourceNotUI, CapabilityUIAutomationID
	default:
		return "", "", ""
	}
}

func buildAssessmentEvidence(subject AdapterSubject, candidate AdapterCandidate, assessment, reason, prerequisite string) AssessmentEvidence {
	instancePayload := struct {
		Subject    string `json:"subject"`
		Adapter    string `json:"adapter"`
		Prereq     string `json:"prerequisite"`
		Assessment string `json:"assessment"`
	}{subject.SubjectSHA256, candidate.Adapter, prerequisite, assessment}
	instanceRaw, _ := json.Marshal(instancePayload)
	e := AssessmentEvidence{
		SchemaVersion:                           "modops.event178-adapter-assessment-evidence.v2",
		SubjectSHA256:                           subject.SubjectSHA256,
		EvidenceType:                            EvidenceTypeDerivedPhaseCModelRule,
		ProducerID:                              EvidenceProducerID,
		ProvenanceKind:                          EvidenceProvenanceDeterministic,
		IndependentReviewCompleted:              false,
		ReasonCode:                              reason,
		CapabilityPrerequisiteID:                prerequisite,
		PhaseBUnknownCapabilitiesNotSubstituted: true,
		EvidenceInstanceID:                      shaBytes(instanceRaw),
	}
	e.EvidenceSHA256 = assessmentEvidenceIdentity(e, candidate, assessment)
	return e
}

func assessmentEvidenceIdentity(e AssessmentEvidence, candidate AdapterCandidate, assessment string) string {
	copy := e
	copy.EvidenceSHA256 = ""
	payload := struct {
		Evidence   AssessmentEvidence    `json:"evidence"`
		Adapter    string                `json:"adapter"`
		Identity   IdentityPreconditions `json:"identity"`
		Assessment string                `json:"assessment"`
		Post       string                `json:"post"`
	}{copy, candidate.Adapter, candidate.Identity, assessment, candidate.ObservablePostcondition}
	raw, _ := json.Marshal(payload)
	return shaBytes(raw)
}

func subjectIdentity(contractSHA string, p runtimesettingscontract.MutationPlan, subject AdapterSubject) string {
	copy := subject
	copy.SubjectSHA256 = ""
	planBytes, _ := json.Marshal(p)
	payload := struct {
		Contract string         `json:"contract"`
		Plan     string         `json:"plan"`
		Subject  AdapterSubject `json:"subject"`
	}{contractSHA, shaBytes(planBytes), copy}
	raw, _ := json.Marshal(payload)
	return shaBytes(raw)
}

func validateIdentity(id IdentityPreconditions) error {
	for name, value := range map[string]string{
		"mod_id":     id.ModID,
		"plugin_id":  id.PluginID,
		"script_id":  id.ScriptID,
		"menu_id":    id.MenuID,
		"runtime_id": id.RuntimeID,
	} {
		if !opaqueIDPattern.MatchString(value) || strings.ContainsAny(value, `:/\`) {
			return fmt.Errorf("%s is not an opaque identity", name)
		}
	}
	return nil
}

func decisionIdempotencyIdentity(d Decision) string {
	payload := struct {
		Contract string                `json:"contract"`
		Plan     string                `json:"plan"`
		Subject  string                `json:"subject"`
		Adapter  string                `json:"adapter"`
		Identity IdentityPreconditions `json:"identity"`
		Post     string                `json:"post"`
		Outcome  string                `json:"outcome"`
	}{d.PhaseCContractSHA256, d.PhaseCMutationPlanSHA256, d.Subject.SubjectSHA256, d.SelectedAdapter, d.SelectedIdentity, d.ObservablePostcondition, d.Disposition}
	raw, _ := json.Marshal(payload)
	return shaBytes(raw)
}

func decisionSealIdentity(d Decision) string {
	copy := d
	copy.DecisionSealSHA256 = ""
	raw, _ := json.Marshal(copy)
	return shaBytes(raw)
}

func rejectDuplicateOrCaseFoldEquivalentJSONKeys(raw []byte) error {
	dec := json.NewDecoder(bytes.NewReader(raw))
	var walk func() error
	walk = func() error {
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
			seenExact := map[string]struct{}{}
			seenFold := map[string]string{}
			for dec.More() {
				keyTok, err := dec.Token()
				if err != nil {
					return err
				}
				key, ok := keyTok.(string)
				if !ok {
					return errors.New("object key is not a string")
				}
				if _, exists := seenExact[key]; exists {
					return fmt.Errorf("duplicate JSON key %q", key)
				}
				folded := strings.ToLower(key)
				if prior, exists := seenFold[folded]; exists {
					return fmt.Errorf("case-fold-equivalent JSON keys %q and %q", prior, key)
				}
				seenExact[key] = struct{}{}
				seenFold[folded] = key
				if err := walk(); err != nil {
					return err
				}
			}
			end, err := dec.Token()
			if err != nil || end != json.Delim('}') {
				return errors.New("invalid JSON object termination")
			}
		case '[':
			for dec.More() {
				if err := walk(); err != nil {
					return err
				}
			}
			end, err := dec.Token()
			if err != nil || end != json.Delim(']') {
				return errors.New("invalid JSON array termination")
			}
		default:
			return errors.New("unexpected JSON delimiter")
		}
		return nil
	}
	if err := walk(); err != nil {
		return err
	}
	return requireJSONEOF(dec)
}

func validateDecisionJSONShape(raw []byte) error {
	var root map[string]json.RawMessage
	if err := json.Unmarshal(raw, &root); err != nil {
		return err
	}
	if err := requireExactJSONKeys(root, []string{
		"schema_version",
		"planning_only",
		"model_only",
		"phase_d_model_scope",
		"phase_b_real_local_capability_evidence_status",
		"phase_b_runtime_evidence_substitution_allowed",
		"runtime_evidence_status",
		"runtime_execution_authorized",
		"filesystem_mutation_authorized",
		"runtime_ui_or_write_authority_granted",
		"separate_runtime_gate_required",
		"phase_c_contract_sha256",
		"phase_c_mutation_plan_sha256",
		"subject",
		"candidates",
		"selected_adapter",
		"selected_identity",
		"observable_postcondition",
		"disposition",
		"rollback_sha256",
		"post_write_seal_sha256",
		"idempotency_key_sha256",
		"replay_safe",
		"rollback_required",
		"decision_seal_sha256",
	}); err != nil {
		return fmt.Errorf("decision object: %w", err)
	}
	if err := validateSubjectJSONShape(root["subject"]); err != nil {
		return fmt.Errorf("subject: %w", err)
	}
	if err := validateIdentityJSONShape(root["selected_identity"]); err != nil {
		return fmt.Errorf("selected_identity: %w", err)
	}
	var candidates []json.RawMessage
	if err := json.Unmarshal(root["candidates"], &candidates); err != nil {
		return fmt.Errorf("candidates: %w", err)
	}
	if len(candidates) != len(canonicalAdapterLadder) {
		return fmt.Errorf("candidates must contain exactly %d entries", len(canonicalAdapterLadder))
	}
	for i, rawCandidate := range candidates {
		var candidate map[string]json.RawMessage
		if err := json.Unmarshal(rawCandidate, &candidate); err != nil {
			return fmt.Errorf("candidate %d: %w", i, err)
		}
		if err := requireExactJSONKeys(candidate, []string{"adapter", "identity", "assessment", "observable_postcondition", "evidence"}); err != nil {
			return fmt.Errorf("candidate %d: %w", i, err)
		}
		if err := validateIdentityJSONShape(candidate["identity"]); err != nil {
			return fmt.Errorf("candidate %d identity: %w", i, err)
		}
		if err := validateEvidenceJSONShape(candidate["evidence"]); err != nil {
			return fmt.Errorf("candidate %d evidence: %w", i, err)
		}
	}
	return nil
}

func validateSubjectJSONShape(raw json.RawMessage) error {
	var object map[string]json.RawMessage
	if err := json.Unmarshal(raw, &object); err != nil {
		return err
	}
	if err := requireExactJSONKeys(object, []string{"source_id", "format", "application_phase", "setting_ids", "selectors", "identity", "subject_sha256"}); err != nil {
		return err
	}
	return validateIdentityJSONShape(object["identity"])
}

func validateEvidenceJSONShape(raw json.RawMessage) error {
	var object map[string]json.RawMessage
	if err := json.Unmarshal(raw, &object); err != nil {
		return err
	}
	return requireExactJSONKeys(object, []string{
		"schema_version",
		"subject_sha256",
		"evidence_type",
		"evidence_sha256",
		"producer_id",
		"provenance_kind",
		"independent_review_completed",
		"reason_code",
		"capability_prerequisite_id",
		"phase_b_unknown_capabilities_not_substituted",
		"evidence_instance_id",
	})
}

func validateIdentityJSONShape(raw json.RawMessage) error {
	var object map[string]json.RawMessage
	if err := json.Unmarshal(raw, &object); err != nil {
		return err
	}
	return requireExactJSONKeys(object, []string{"mod_id", "plugin_id", "script_id", "menu_id", "runtime_id"})
}

func requireExactJSONKeys(object map[string]json.RawMessage, want []string) error {
	if len(object) != len(want) {
		return fmt.Errorf("key cardinality %d, want %d", len(object), len(want))
	}
	for _, key := range want {
		if _, ok := object[key]; !ok {
			return fmt.Errorf("required key %q is missing", key)
		}
	}
	return nil
}

func requireJSONEOF(dec *json.Decoder) error {
	if _, err := dec.Token(); err != io.EOF {
		if err == nil {
			return errors.New("trailing JSON data")
		}
		return err
	}
	return nil
}

func validSHA(s string) bool {
	if len(s) != 64 {
		return false
	}
	_, err := hex.DecodeString(s)
	return err == nil
}

func shaBytes(raw []byte) string {
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:])
}
