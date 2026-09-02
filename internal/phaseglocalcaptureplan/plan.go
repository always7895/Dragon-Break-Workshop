package phaseglocalcaptureplan

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"regexp"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/effectiveauthority"
	"skyrimmodops/supervisor/internal/phaseginstrumentation"
)

const (
	SchemaVersion = "modops.phase-g-local-windows-evidence-collection-plan.v1"
	Scope         = "DEVELOPMENT_ONLY_PHASE_G_LOCAL_WINDOWS_EVIDENCE_COLLECTION_PLAN"

	PlanResultSchemaVersion = "modops.phase-g-local-windows-evidence-collection-plan-result.v1"

	StatusReadyForSeparateAuthorization = "READY_FOR_SEPARATE_AUTHORIZATION"
	StatusBlockedNoQualifiedTool        = "BLOCKED_NO_QUALIFIED_EXACT_INSTRUMENTATION_TOOL"
	StatusInvalidRequest                = "INVALID_REQUEST"

	MaxRequestBytes = 4 << 20
	MinSceneCount   = 4
	MaxSceneCount   = 16
)

var opaqueTokenPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{11,127}$`)

var forbiddenOpaqueFragments = []string{
	"github",
	"users",
	"serviceprofiles",
	"runner",
	"account",
	"profile",
	"installation",
	"repository",
	"workflow",
	"artifact",
	"installation-id",
	"commit-sha",
	":\\",
	":/",
	"\\",
	"/",
	"@",
}

type Request struct {
	SchemaVersion               string                               `json:"schema_version"`
	Scope                       string                               `json:"scope"`
	PlanID                      string                               `json:"plan_id"`
	EvidenceSetID               string                               `json:"evidence_set_id"`
	Tool                        phaseginstrumentation.ToolCapability `json:"tool"`
	SceneIDs                    []string                             `json:"scene_ids"`
	Output                      OutputPlan                           `json:"output"`
	Privacy                     PrivacyPlan                          `json:"privacy"`
	HumanPreflight              HumanPreflight                       `json:"human_preflight"`
	Rollback                    RollbackPlan                         `json:"rollback"`
	ActivePolicy                effectiveauthority.Boundary          `json:"active_policy"`
	ProposedMeasurementBoundary effectiveauthority.Boundary          `json:"proposed_measurement_boundary"`
	ActivationRequested         bool                                 `json:"activation_requested"`
	DirectActionRequested       bool                                 `json:"direct_action_requested"`
}

type OutputPlan struct {
	DestinationID             string `json:"destination_id"`
	ByteBindingRequired       bool   `json:"byte_binding_required"`
	ManifestRequired          bool   `json:"manifest_required"`
	PrivateEvidenceOnly       bool   `json:"private_evidence_only"`
	NetworkTransferAuthorized bool   `json:"network_transfer_authorized"`
}

type PrivacyPlan struct {
	RedactionRequired                     bool `json:"redaction_required"`
	AbsolutePathsProhibited               bool `json:"absolute_paths_prohibited"`
	OSAccountNamesProhibited              bool `json:"os_account_names_prohibited"`
	DevelopmentIdentityProhibited         bool `json:"development_identity_prohibited"`
	InstallationIdentifiersProhibited     bool `json:"installation_identifiers_prohibited"`
	WorkflowIdentifiersProhibited         bool `json:"workflow_identifiers_prohibited"`
	SecretsAndEnvironmentValuesProhibited bool `json:"secrets_and_environment_values_prohibited"`
}

type HumanPreflight struct {
	VisibleSummaryRequired           bool `json:"visible_summary_required"`
	ExplicitInteractiveStartRequired bool `json:"explicit_interactive_start_required"`
	NoBackgroundAutomaticInvocation  bool `json:"no_background_automatic_invocation"`
	AbortBeforeMutationOnMismatch    bool `json:"abort_before_mutation_on_mismatch"`
}

type RollbackPlan struct {
	DisposableWorkspaceRequired         bool `json:"disposable_workspace_required"`
	OriginalConfigurationHashRequired   bool `json:"original_configuration_hash_required"`
	FinalConfigurationHashMatchRequired bool `json:"final_configuration_hash_match_required"`
	DriverStateUnchangedRequired        bool `json:"driver_state_unchanged_required"`
	ShaderStateUnchangedRequired        bool `json:"shader_state_unchanged_required"`
	SaveStateUnchangedRequired          bool `json:"save_state_unchanged_required"`
	NoPersistentServiceRequired         bool `json:"no_persistent_service_required"`
}

type Result struct {
	SchemaVersion                    string                                     `json:"schema_version"`
	Scope                            string                                     `json:"scope"`
	PlanID                           string                                     `json:"plan_id,omitempty"`
	EvidenceSetID                    string                                     `json:"evidence_set_id,omitempty"`
	Status                           string                                     `json:"status"`
	ReadyForSeparateAuthorization    bool                                       `json:"ready_for_separate_authorization"`
	DirectActionAuthorized           bool                                       `json:"direct_action_authorized"`
	ActionPerformed                  bool                                       `json:"action_performed"`
	CurrentEffectiveRuntimeAuthority string                                     `json:"current_effective_runtime_authority"`
	TargetGraphicsAPI                string                                     `json:"target_graphics_api"`
	DrawCallMeasurementMethod        string                                     `json:"draw_call_measurement_method"`
	ShaderCompileMeasurementMethod   string                                     `json:"shader_compile_measurement_method"`
	SceneIDs                         []string                                   `json:"scene_ids"`
	ToolAssessment                   phaseginstrumentation.CapabilityAssessment `json:"tool_assessment"`
	MeasurementBoundary              effectiveauthority.Boundary                `json:"measurement_boundary"`
	Findings                         []string                                   `json:"findings"`
}

type requestWire struct {
	SchemaVersion               string                               `json:"schema_version"`
	Scope                       string                               `json:"scope"`
	PlanID                      string                               `json:"plan_id"`
	EvidenceSetID               string                               `json:"evidence_set_id"`
	Tool                        phaseginstrumentation.ToolCapability `json:"tool"`
	SceneIDs                    []string                             `json:"scene_ids"`
	Output                      OutputPlan                           `json:"output"`
	Privacy                     PrivacyPlan                          `json:"privacy"`
	HumanPreflight              HumanPreflight                       `json:"human_preflight"`
	Rollback                    RollbackPlan                         `json:"rollback"`
	ActivePolicy                json.RawMessage                      `json:"active_policy"`
	ProposedMeasurementBoundary json.RawMessage                      `json:"proposed_measurement_boundary"`
	ActivationRequested         bool                                 `json:"activation_requested"`
	DirectActionRequested       bool                                 `json:"direct_action_requested"`
}

func DecodeStrict(data []byte) (Request, error) {
	if len(bytes.TrimSpace(data)) == 0 {
		return Request{}, errors.New("empty Phase G collection-plan request")
	}
	if len(data) > MaxRequestBytes {
		return Request{}, fmt.Errorf("Phase G collection-plan request exceeds %d bytes", MaxRequestBytes)
	}
	if err := rejectDuplicateKeys(data); err != nil {
		return Request{}, err
	}
	if err := validateShape(data); err != nil {
		return Request{}, err
	}

	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	var wire requestWire
	if err := decoder.Decode(&wire); err != nil {
		return Request{}, fmt.Errorf("decode Phase G collection-plan request: %w", err)
	}
	if err := requireEOF(decoder); err != nil {
		return Request{}, err
	}
	activePolicy, err := effectiveauthority.DecodeStrict(wire.ActivePolicy)
	if err != nil {
		return Request{}, fmt.Errorf("active policy: %w", err)
	}
	measurementBoundary, err := effectiveauthority.DecodeStrict(wire.ProposedMeasurementBoundary)
	if err != nil {
		return Request{}, fmt.Errorf("proposed measurement boundary: %w", err)
	}

	request := Request{
		SchemaVersion:               wire.SchemaVersion,
		Scope:                       wire.Scope,
		PlanID:                      wire.PlanID,
		EvidenceSetID:               wire.EvidenceSetID,
		Tool:                        wire.Tool,
		SceneIDs:                    wire.SceneIDs,
		Output:                      wire.Output,
		Privacy:                     wire.Privacy,
		HumanPreflight:              wire.HumanPreflight,
		Rollback:                    wire.Rollback,
		ActivePolicy:                activePolicy,
		ProposedMeasurementBoundary: measurementBoundary,
		ActivationRequested:         wire.ActivationRequested,
		DirectActionRequested:       wire.DirectActionRequested,
	}
	if err := Validate(request); err != nil {
		return Request{}, err
	}
	return request, nil
}

func Validate(request Request) error {
	if request.SchemaVersion != SchemaVersion {
		return fmt.Errorf("unsupported Phase G collection-plan schema %q", request.SchemaVersion)
	}
	if request.Scope != Scope {
		return fmt.Errorf("unsupported Phase G collection-plan scope %q", request.Scope)
	}
	if !validOpaqueToken(request.PlanID) {
		return errors.New("plan_id is invalid or privacy-sensitive")
	}
	if !validOpaqueToken(request.EvidenceSetID) {
		return errors.New("evidence_set_id is invalid or privacy-sensitive")
	}
	if len(request.SceneIDs) < MinSceneCount || len(request.SceneIDs) > MaxSceneCount {
		return fmt.Errorf("scene_ids cardinality must be between %d and %d", MinSceneCount, MaxSceneCount)
	}
	seenScenes := make(map[string]struct{}, len(request.SceneIDs))
	for _, sceneID := range request.SceneIDs {
		if !validOpaqueToken(sceneID) {
			return fmt.Errorf("scene_id %q is invalid or privacy-sensitive", sceneID)
		}
		if _, exists := seenScenes[sceneID]; exists {
			return fmt.Errorf("duplicate scene_id %q", sceneID)
		}
		seenScenes[sceneID] = struct{}{}
	}
	if !validOpaqueToken(request.Output.DestinationID) {
		return errors.New("output.destination_id is invalid or privacy-sensitive")
	}
	if !request.Output.ByteBindingRequired || !request.Output.ManifestRequired || !request.Output.PrivateEvidenceOnly || request.Output.NetworkTransferAuthorized {
		return errors.New("output plan must require private byte-bound local evidence and prohibit network transfer")
	}
	if !request.Privacy.RedactionRequired || !request.Privacy.AbsolutePathsProhibited || !request.Privacy.OSAccountNamesProhibited ||
		!request.Privacy.DevelopmentIdentityProhibited || !request.Privacy.InstallationIdentifiersProhibited ||
		!request.Privacy.WorkflowIdentifiersProhibited || !request.Privacy.SecretsAndEnvironmentValuesProhibited {
		return errors.New("privacy plan is incomplete")
	}
	if !request.HumanPreflight.VisibleSummaryRequired || !request.HumanPreflight.ExplicitInteractiveStartRequired ||
		!request.HumanPreflight.NoBackgroundAutomaticInvocation || !request.HumanPreflight.AbortBeforeMutationOnMismatch {
		return errors.New("human-visible fail-closed preflight is incomplete")
	}
	if !request.Rollback.DisposableWorkspaceRequired || !request.Rollback.OriginalConfigurationHashRequired ||
		!request.Rollback.FinalConfigurationHashMatchRequired || !request.Rollback.DriverStateUnchangedRequired ||
		!request.Rollback.ShaderStateUnchangedRequired || !request.Rollback.SaveStateUnchangedRequired ||
		!request.Rollback.NoPersistentServiceRequired {
		return errors.New("rollback and no-persistence proof is incomplete")
	}
	if !effectiveauthority.AllFalse(request.ActivePolicy) {
		return errors.New("active runtime policy must remain exact all-false while producing a static collection plan")
	}
	if err := phaseginstrumentation.ValidateExactBoundary(phaseginstrumentation.StageMeasurement, request.ProposedMeasurementBoundary); err != nil {
		return err
	}
	if request.ActivationRequested || request.DirectActionRequested {
		return errors.New("static collection planning cannot request activation or direct action")
	}
	return nil
}

func Build(request Request) (Result, error) {
	result := Result{
		SchemaVersion:                    PlanResultSchemaVersion,
		Scope:                            Scope,
		PlanID:                           request.PlanID,
		EvidenceSetID:                    request.EvidenceSetID,
		Status:                           StatusInvalidRequest,
		ReadyForSeparateAuthorization:    false,
		DirectActionAuthorized:           false,
		ActionPerformed:                  false,
		CurrentEffectiveRuntimeAuthority: "ALL_FALSE",
		TargetGraphicsAPI:                phaseginstrumentation.TargetGraphicsAPI,
		DrawCallMeasurementMethod:        phaseginstrumentation.DrawCallEvidenceNonProxy,
		ShaderCompileMeasurementMethod:   phaseginstrumentation.ShaderTimeEvidenceNonProxy,
		SceneIDs:                         []string{},
		MeasurementBoundary:              phaseginstrumentation.MeasurementBoundary(),
		Findings:                         []string{},
	}
	if err := Validate(request); err != nil {
		result.Findings = []string{"INVALID_REQUEST: " + err.Error()}
		return result, err
	}
	result.SceneIDs = append(result.SceneIDs, request.SceneIDs...)
	sort.Strings(result.SceneIDs)

	assessment, err := phaseginstrumentation.AssessCapability(request.Tool)
	if err != nil {
		result.Findings = []string{"INVALID_TOOL_CAPABILITY: " + err.Error()}
		return result, err
	}
	result.ToolAssessment = assessment
	if !assessment.ReadyForRuntimeMeasurementAuthorization {
		result.Status = StatusBlockedNoQualifiedTool
		result.Findings = append([]string(nil), assessment.MissingRequirements...)
		sort.Strings(result.Findings)
		return result, nil
	}
	result.Status = StatusReadyForSeparateAuthorization
	result.ReadyForSeparateAuthorization = true
	return result, nil
}

func validOpaqueToken(value string) bool {
	if !opaqueTokenPattern.MatchString(value) {
		return false
	}
	lower := strings.ToLower(value)
	for _, forbidden := range forbiddenOpaqueFragments {
		if strings.Contains(lower, forbidden) {
			return false
		}
	}
	return true
}

func validateShape(data []byte) error {
	var root map[string]json.RawMessage
	if err := json.Unmarshal(data, &root); err != nil || root == nil {
		return errors.New("Phase G collection-plan request must be one JSON object")
	}
	if err := exactKeys("request", root, []string{
		"schema_version", "scope", "plan_id", "evidence_set_id", "tool", "scene_ids", "output", "privacy", "human_preflight", "rollback",
		"active_policy", "proposed_measurement_boundary", "activation_requested", "direct_action_requested",
	}); err != nil {
		return err
	}
	tool, err := rawObject("tool", root["tool"])
	if err != nil {
		return err
	}
	if err := exactKeys("tool", tool, []string{
		"installed", "tool_id", "version", "executable_sha256", "distribution_sha256", "provenance_sha256", "target_api",
		"draw_call_count_evidence", "shader_compile_duration_evidence", "output_byte_binding_supported", "privacy_scrub_supported",
		"no_persistent_system_mutation", "no_config_or_driver_mutation", "no_shader_or_postprocess_injection",
	}); err != nil {
		return err
	}
	output, err := rawObject("output", root["output"])
	if err != nil {
		return err
	}
	if err := exactKeys("output", output, []string{"destination_id", "byte_binding_required", "manifest_required", "private_evidence_only", "network_transfer_authorized"}); err != nil {
		return err
	}
	privacy, err := rawObject("privacy", root["privacy"])
	if err != nil {
		return err
	}
	if err := exactKeys("privacy", privacy, []string{
		"redaction_required", "absolute_paths_prohibited", "os_account_names_prohibited", "development_identity_prohibited",
		"installation_identifiers_prohibited", "workflow_identifiers_prohibited", "secrets_and_environment_values_prohibited",
	}); err != nil {
		return err
	}
	preflight, err := rawObject("human_preflight", root["human_preflight"])
	if err != nil {
		return err
	}
	if err := exactKeys("human_preflight", preflight, []string{"visible_summary_required", "explicit_interactive_start_required", "no_background_automatic_invocation", "abort_before_mutation_on_mismatch"}); err != nil {
		return err
	}
	rollback, err := rawObject("rollback", root["rollback"])
	if err != nil {
		return err
	}
	if err := exactKeys("rollback", rollback, []string{
		"disposable_workspace_required", "original_configuration_hash_required", "final_configuration_hash_match_required",
		"driver_state_unchanged_required", "shader_state_unchanged_required", "save_state_unchanged_required", "no_persistent_service_required",
	}); err != nil {
		return err
	}
	return nil
}

func rawObject(name string, data json.RawMessage) (map[string]json.RawMessage, error) {
	var object map[string]json.RawMessage
	if err := json.Unmarshal(data, &object); err != nil || object == nil {
		return nil, fmt.Errorf("%s must be an object", name)
	}
	return object, nil
}

func exactKeys(name string, object map[string]json.RawMessage, expected []string) error {
	allowed := make(map[string]struct{}, len(expected))
	for _, key := range expected {
		allowed[key] = struct{}{}
		if _, exists := object[key]; !exists {
			return fmt.Errorf("%s missing field %q", name, key)
		}
	}
	if len(object) != len(expected) {
		unknown := make([]string, 0)
		for key := range object {
			if _, exists := allowed[key]; !exists {
				unknown = append(unknown, key)
			}
		}
		sort.Strings(unknown)
		if len(unknown) != 0 {
			return fmt.Errorf("%s has unknown fields %v", name, unknown)
		}
		return fmt.Errorf("%s field cardinality mismatch", name)
	}
	return nil
}

func requireEOF(decoder *json.Decoder) error {
	var trailing any
	if err := decoder.Decode(&trailing); errors.Is(err, io.EOF) {
		return nil
	} else if err == nil {
		return errors.New("trailing JSON after Phase G collection-plan request")
	} else {
		return fmt.Errorf("decode trailing Phase G collection-plan data: %w", err)
	}
}

func rejectDuplicateKeys(data []byte) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.UseNumber()
	if err := scanJSONValue(decoder); err != nil {
		return err
	}
	if _, err := decoder.Token(); errors.Is(err, io.EOF) {
		return nil
	} else if err == nil {
		return errors.New("trailing JSON token")
	} else {
		return fmt.Errorf("decode trailing JSON token: %w", err)
	}
}

func scanJSONValue(decoder *json.Decoder) error {
	token, err := decoder.Token()
	if err != nil {
		return fmt.Errorf("decode JSON token: %w", err)
	}
	delimiter, composite := token.(json.Delim)
	if !composite {
		return nil
	}
	switch delimiter {
	case '{':
		seen := map[string]struct{}{}
		for decoder.More() {
			keyToken, err := decoder.Token()
			if err != nil {
				return fmt.Errorf("decode object key: %w", err)
			}
			key, ok := keyToken.(string)
			if !ok {
				return errors.New("JSON object key is not a string")
			}
			if _, exists := seen[key]; exists {
				return fmt.Errorf("duplicate JSON key %q", key)
			}
			seen[key] = struct{}{}
			if err := scanJSONValue(decoder); err != nil {
				return err
			}
		}
		closeToken, err := decoder.Token()
		if err != nil || closeToken != json.Delim('}') {
			return errors.New("JSON object did not close")
		}
	case '[':
		for decoder.More() {
			if err := scanJSONValue(decoder); err != nil {
				return err
			}
		}
		closeToken, err := decoder.Token()
		if err != nil || closeToken != json.Delim(']') {
			return errors.New("JSON array did not close")
		}
	default:
		return fmt.Errorf("unexpected JSON delimiter %q", delimiter)
	}
	return nil
}
