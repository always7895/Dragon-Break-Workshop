package runtimesettingscontract

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"regexp"
	"sort"
	"strings"
)

const (
	RuntimeEvidenceUnknown = "RUNTIME_UNKNOWN"

	FormatINI  = "INI"
	FormatTOML = "TOML"
	FormatJSON = "JSON"
	FormatXML  = "XML"
	FormatMCM  = "MCM"

	DomainMCM       = "MCM"
	DomainVisual    = "VISUAL"
	DomainInput     = "INPUT"
	DomainCamera    = "CAMERA"
	DomainAnimation = "ANIMATION"
	DomainRuntime   = "RUNTIME"

	TypeBool   = "BOOL"
	TypeInt    = "INT"
	TypeFloat  = "FLOAT"
	TypeString = "STRING"
	TypeEnum   = "ENUM"

	PersistenceSource  = "SOURCE_LOCAL"
	PersistenceProfile = "PROFILE_LOCAL"
	PersistenceSession = "SESSION_ONLY"

	PhaseOfflinePrelaunch = "OFFLINE_PRELAUNCH"
	PhaseSeparateAPI      = "SEPARATE_RUNTIME_API_GATE"
	PhaseSeparateUI       = "SEPARATE_ISOLATED_UI_GATE"

	EffectConfigOnly    = "CONFIG_ONLY"
	EffectReloadNeeded  = "RUNTIME_RELOAD_REQUIRED"
	EffectSessionScoped = "SESSION_RUNTIME_ONLY"
)

var (
	opaqueIDPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_-]{15,127}$`)
	selectorPattern = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9_.:-]{0,191}$`)
)

type SourceSpec struct {
	SourceID         string `json:"source_id"`
	Format           string `json:"format"`
	PersistenceScope string `json:"persistence_scope"`
	ApplicationPhase string `json:"application_phase"`
	EffectBoundary   string `json:"effect_boundary"`
}

type ValueConstraint struct {
	Minimum *float64 `json:"minimum,omitempty"`
	Maximum *float64 `json:"maximum,omitempty"`
	Enum    []string `json:"enum,omitempty"`
}

type SettingSpec struct {
	SettingID        string          `json:"setting_id"`
	SourceID         string          `json:"source_id"`
	Domain           string          `json:"domain"`
	Selector         string          `json:"selector"`
	ValueType        string          `json:"value_type"`
	Constraint       ValueConstraint `json:"constraint"`
	DependsOn        []string        `json:"depends_on"`
	Order            int             `json:"order"`
	Reversible       bool            `json:"reversible"`
	ReadbackRequired bool            `json:"readback_required"`
}

type Contract struct {
	SchemaVersion                string        `json:"schema_version"`
	PlanningOnly                 bool          `json:"planning_only"`
	RuntimeEvidenceDefault       string        `json:"runtime_evidence_default"`
	RuntimeExecutionAuthorized   bool          `json:"runtime_execution_authorized"`
	FilesystemMutationAuthorized bool          `json:"filesystem_mutation_authorized"`
	SeparateRuntimeGateRequired  bool          `json:"separate_runtime_gate_required"`
	Sources                      []SourceSpec  `json:"sources"`
	Settings                     []SettingSpec `json:"settings"`
	ContractSHA256               string        `json:"contract_sha256"`
}

type ProposedSetting struct {
	SettingID string          `json:"setting_id"`
	Value     json.RawMessage `json:"value"`
}

type MutationPlan struct {
	SchemaVersion                string            `json:"schema_version"`
	ContractSHA256               string            `json:"contract_sha256"`
	PlanID                       string            `json:"plan_id"`
	ProposedSettings             []ProposedSetting `json:"proposed_settings"`
	BeforeSHA256                 string            `json:"before_sha256"`
	AfterSHA256                  string            `json:"after_sha256"`
	RollbackSHA256               string            `json:"rollback_sha256"`
	ReadbackExpectedSHA256       string            `json:"readback_expected_sha256"`
	PostWriteSealSHA256          string            `json:"post_write_seal_sha256"`
	RuntimeEvidenceStatus        string            `json:"runtime_evidence_status"`
	PlanningOnly                 bool              `json:"planning_only"`
	RuntimeExecutionAuthorized   bool              `json:"runtime_execution_authorized"`
	FilesystemMutationAuthorized bool              `json:"filesystem_mutation_authorized"`
	SeparateRuntimeGateRequired  bool              `json:"separate_runtime_gate_required"`
}

func BuildContract(sources []SourceSpec, settings []SettingSpec) (Contract, error) {
	c := Contract{
		SchemaVersion:                "modops.event177-unified-runtime-settings-contract.v1",
		PlanningOnly:                 true,
		RuntimeEvidenceDefault:       RuntimeEvidenceUnknown,
		RuntimeExecutionAuthorized:   false,
		FilesystemMutationAuthorized: false,
		SeparateRuntimeGateRequired:  true,
		Sources:                      append([]SourceSpec(nil), sources...),
		Settings:                     cloneSettings(settings),
	}
	if err := validateContractBody(c); err != nil {
		return Contract{}, err
	}
	c.ContractSHA256 = contractIdentity(c)
	return c, nil
}

func ValidateContract(c Contract) error {
	if c.SchemaVersion != "modops.event177-unified-runtime-settings-contract.v1" || !c.PlanningOnly || c.RuntimeEvidenceDefault != RuntimeEvidenceUnknown || c.RuntimeExecutionAuthorized || c.FilesystemMutationAuthorized || !c.SeparateRuntimeGateRequired {
		return errors.New("contract identity or authority boundary is invalid")
	}
	if err := validateContractBody(c); err != nil {
		return err
	}
	if !validSHA(c.ContractSHA256) || c.ContractSHA256 != contractIdentity(c) {
		return errors.New("contract semantic identity is invalid")
	}
	return nil
}

func DecodeContract(raw []byte) (Contract, error) {
	var c Contract
	if err := decodeStrictJSON(raw, &c); err != nil {
		return Contract{}, err
	}
	if err := ValidateContract(c); err != nil {
		return Contract{}, err
	}
	return c, nil
}

func BuildMutationPlan(c Contract, planID string, proposed []ProposedSetting, before, after []byte) (MutationPlan, error) {
	if err := ValidateContract(c); err != nil {
		return MutationPlan{}, err
	}
	if !opaqueIDPattern.MatchString(planID) {
		return MutationPlan{}, errors.New("invalid opaque plan id")
	}
	if len(before) == 0 || len(after) == 0 || bytes.Equal(before, after) {
		return MutationPlan{}, errors.New("plan requires distinct non-empty before/after bytes")
	}
	if len(proposed) == 0 {
		return MutationPlan{}, errors.New("plan requires at least one proposed setting")
	}
	settingByID := make(map[string]SettingSpec, len(c.Settings))
	for _, spec := range c.Settings {
		settingByID[spec.SettingID] = spec
	}
	seen := map[string]struct{}{}
	lastOrder := -1
	normalized := make([]ProposedSetting, len(proposed))
	for i, p := range proposed {
		spec, ok := settingByID[p.SettingID]
		if !ok {
			return MutationPlan{}, fmt.Errorf("unknown proposed setting %q", p.SettingID)
		}
		if _, dup := seen[p.SettingID]; dup {
			return MutationPlan{}, fmt.Errorf("duplicate proposed setting %q", p.SettingID)
		}
		if spec.Order <= lastOrder {
			return MutationPlan{}, errors.New("proposed settings must follow canonical dependency/order sequence")
		}
		if err := validateTypedValue(spec, p.Value); err != nil {
			return MutationPlan{}, fmt.Errorf("%s: %w", p.SettingID, err)
		}
		seen[p.SettingID] = struct{}{}
		lastOrder = spec.Order
		normalized[i] = ProposedSetting{SettingID: p.SettingID, Value: append(json.RawMessage(nil), p.Value...)}
	}
	beforeSHA := shaBytes(before)
	afterSHA := shaBytes(after)
	p := MutationPlan{
		SchemaVersion:                "modops.event177-runtime-settings-mutation-plan.v1",
		ContractSHA256:               c.ContractSHA256,
		PlanID:                       planID,
		ProposedSettings:             normalized,
		BeforeSHA256:                 beforeSHA,
		AfterSHA256:                  afterSHA,
		RollbackSHA256:               beforeSHA,
		ReadbackExpectedSHA256:       afterSHA,
		RuntimeEvidenceStatus:        RuntimeEvidenceUnknown,
		PlanningOnly:                 true,
		RuntimeExecutionAuthorized:   false,
		FilesystemMutationAuthorized: false,
		SeparateRuntimeGateRequired:  true,
	}
	p.PostWriteSealSHA256 = planSealIdentity(p)
	return p, nil
}

func ValidateMutationPlan(c Contract, p MutationPlan) error {
	if err := ValidateContract(c); err != nil {
		return err
	}
	if p.SchemaVersion != "modops.event177-runtime-settings-mutation-plan.v1" || p.ContractSHA256 != c.ContractSHA256 || !opaqueIDPattern.MatchString(p.PlanID) || !p.PlanningOnly || p.RuntimeEvidenceStatus != RuntimeEvidenceUnknown || p.RuntimeExecutionAuthorized || p.FilesystemMutationAuthorized || !p.SeparateRuntimeGateRequired {
		return errors.New("mutation plan identity or authority boundary is invalid")
	}
	if !validSHA(p.BeforeSHA256) || !validSHA(p.AfterSHA256) || !validSHA(p.RollbackSHA256) || !validSHA(p.ReadbackExpectedSHA256) || !validSHA(p.PostWriteSealSHA256) || p.BeforeSHA256 == p.AfterSHA256 || p.RollbackSHA256 != p.BeforeSHA256 || p.ReadbackExpectedSHA256 != p.AfterSHA256 {
		return errors.New("mutation plan byte binding is invalid")
	}
	settingByID := make(map[string]SettingSpec, len(c.Settings))
	for _, spec := range c.Settings {
		settingByID[spec.SettingID] = spec
	}
	seen := map[string]struct{}{}
	lastOrder := -1
	if len(p.ProposedSettings) == 0 {
		return errors.New("mutation plan has no proposed settings")
	}
	for _, proposed := range p.ProposedSettings {
		spec, ok := settingByID[proposed.SettingID]
		if !ok {
			return fmt.Errorf("unknown proposed setting %q", proposed.SettingID)
		}
		if _, dup := seen[proposed.SettingID]; dup {
			return fmt.Errorf("duplicate proposed setting %q", proposed.SettingID)
		}
		if spec.Order <= lastOrder {
			return errors.New("mutation plan setting order is noncanonical")
		}
		if err := validateTypedValue(spec, proposed.Value); err != nil {
			return err
		}
		seen[proposed.SettingID] = struct{}{}
		lastOrder = spec.Order
	}
	if p.PostWriteSealSHA256 != planSealIdentity(p) {
		return errors.New("post-write seal semantic identity is invalid")
	}
	return nil
}

func validateContractBody(c Contract) error {
	if len(c.Sources) == 0 || len(c.Settings) == 0 {
		return errors.New("contract requires sources and settings")
	}
	sourceByID := make(map[string]SourceSpec, len(c.Sources))
	lastSource := ""
	for i, s := range c.Sources {
		if !opaqueIDPattern.MatchString(s.SourceID) || !contains([]string{FormatINI, FormatTOML, FormatJSON, FormatXML, FormatMCM}, s.Format) || !contains([]string{PersistenceSource, PersistenceProfile, PersistenceSession}, s.PersistenceScope) || !contains([]string{PhaseOfflinePrelaunch, PhaseSeparateAPI, PhaseSeparateUI}, s.ApplicationPhase) || !contains([]string{EffectConfigOnly, EffectReloadNeeded, EffectSessionScoped}, s.EffectBoundary) {
			return fmt.Errorf("invalid source at index %d", i)
		}
		if i > 0 && s.SourceID <= lastSource {
			return errors.New("sources must be unique and sorted by source_id")
		}
		sourceByID[s.SourceID] = s
		lastSource = s.SourceID
	}
	settingByID := make(map[string]SettingSpec, len(c.Settings))
	for i, s := range c.Settings {
		if s.Order != i {
			return errors.New("setting order must be contiguous and match canonical slice order")
		}
		if !opaqueIDPattern.MatchString(s.SettingID) || !selectorPattern.MatchString(s.Selector) || strings.ContainsAny(s.Selector, `/\`) {
			return fmt.Errorf("invalid setting identity at order %d", i)
		}
		if _, exists := settingByID[s.SettingID]; exists {
			return fmt.Errorf("duplicate setting id %q", s.SettingID)
		}
		if _, ok := sourceByID[s.SourceID]; !ok {
			return fmt.Errorf("setting %s references unknown source", s.SettingID)
		}
		if !contains([]string{DomainMCM, DomainVisual, DomainInput, DomainCamera, DomainAnimation, DomainRuntime}, s.Domain) || !contains([]string{TypeBool, TypeInt, TypeFloat, TypeString, TypeEnum}, s.ValueType) || !s.Reversible || !s.ReadbackRequired {
			return fmt.Errorf("setting %s widens typed/reversible/readback requirements", s.SettingID)
		}
		if err := validateConstraint(s.ValueType, s.Constraint); err != nil {
			return fmt.Errorf("setting %s: %w", s.SettingID, err)
		}
		depSeen := map[string]struct{}{}
		for _, dep := range s.DependsOn {
			if _, dup := depSeen[dep]; dup {
				return fmt.Errorf("setting %s has duplicate dependency", s.SettingID)
			}
			prior, ok := settingByID[dep]
			if !ok || prior.Order >= s.Order {
				return fmt.Errorf("setting %s dependency must reference an earlier canonical setting", s.SettingID)
			}
			depSeen[dep] = struct{}{}
		}
		sortedDeps := append([]string(nil), s.DependsOn...)
		sort.Strings(sortedDeps)
		if !equalStrings(sortedDeps, s.DependsOn) {
			return fmt.Errorf("setting %s dependencies must be sorted", s.SettingID)
		}
		settingByID[s.SettingID] = s
	}
	return nil
}

func validateConstraint(valueType string, c ValueConstraint) error {
	if c.Minimum != nil && (math.IsNaN(*c.Minimum) || math.IsInf(*c.Minimum, 0)) {
		return errors.New("minimum must be finite")
	}
	if c.Maximum != nil && (math.IsNaN(*c.Maximum) || math.IsInf(*c.Maximum, 0)) {
		return errors.New("maximum must be finite")
	}
	if c.Minimum != nil && c.Maximum != nil && *c.Minimum > *c.Maximum {
		return errors.New("minimum exceeds maximum")
	}
	switch valueType {
	case TypeBool, TypeString:
		if c.Minimum != nil || c.Maximum != nil || len(c.Enum) != 0 {
			return errors.New("constraint is incompatible with value type")
		}
	case TypeInt:
		if len(c.Enum) != 0 {
			return errors.New("INT cannot use enum")
		}
		for _, p := range []*float64{c.Minimum, c.Maximum} {
			if p != nil && math.Trunc(*p) != *p {
				return errors.New("INT range must use integral bounds")
			}
		}
	case TypeFloat:
		if len(c.Enum) != 0 {
			return errors.New("FLOAT cannot use enum")
		}
	case TypeEnum:
		if c.Minimum != nil || c.Maximum != nil || len(c.Enum) == 0 {
			return errors.New("ENUM requires enum values only")
		}
		for i, v := range c.Enum {
			if !selectorPattern.MatchString(v) {
				return errors.New("invalid enum token")
			}
			if i > 0 && v <= c.Enum[i-1] {
				return errors.New("enum values must be unique and sorted")
			}
		}
	}
	return nil
}

func validateTypedValue(spec SettingSpec, raw json.RawMessage) error {
	if len(raw) == 0 {
		return errors.New("empty typed value")
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	var v any
	if err := dec.Decode(&v); err != nil {
		return errors.New("typed value is invalid JSON")
	}
	if err := ensureEOF(dec); err != nil {
		return err
	}
	switch spec.ValueType {
	case TypeBool:
		if _, ok := v.(bool); !ok {
			return errors.New("expected BOOL")
		}
	case TypeString:
		if _, ok := v.(string); !ok {
			return errors.New("expected STRING")
		}
	case TypeEnum:
		s, ok := v.(string)
		if !ok || !contains(spec.Constraint.Enum, s) {
			return errors.New("ENUM value is not allowed")
		}
	case TypeInt:
		n, ok := v.(json.Number)
		if !ok {
			return errors.New("expected INT")
		}
		f, err := n.Float64()
		if err != nil || math.Trunc(f) != f {
			return errors.New("expected integral number")
		}
		if err := validateRange(f, spec.Constraint); err != nil {
			return err
		}
	case TypeFloat:
		n, ok := v.(json.Number)
		if !ok {
			return errors.New("expected FLOAT")
		}
		f, err := n.Float64()
		if err != nil || math.IsNaN(f) || math.IsInf(f, 0) {
			return errors.New("expected finite number")
		}
		if err := validateRange(f, spec.Constraint); err != nil {
			return err
		}
	default:
		return errors.New("unsupported value type")
	}
	return nil
}

func validateRange(v float64, c ValueConstraint) error {
	if c.Minimum != nil && v < *c.Minimum {
		return errors.New("value below minimum")
	}
	if c.Maximum != nil && v > *c.Maximum {
		return errors.New("value above maximum")
	}
	return nil
}

func DecodeMutationPlan(raw []byte, c Contract) (MutationPlan, error) {
	var p MutationPlan
	if err := decodeStrictJSON(raw, &p); err != nil {
		return MutationPlan{}, err
	}
	if err := ValidateMutationPlan(c, p); err != nil {
		return MutationPlan{}, err
	}
	return p, nil
}

func decodeStrictJSON(raw []byte, dst any) error {
	if err := rejectDuplicateJSONKeys(raw); err != nil {
		return err
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	if err := dec.Decode(dst); err != nil {
		return err
	}
	return ensureEOF(dec)
}

func rejectDuplicateJSONKeys(raw []byte) error {
	dec := json.NewDecoder(bytes.NewReader(raw))
	if err := scanJSONValue(dec); err != nil {
		return err
	}
	return ensureEOF(dec)
}

func scanJSONValue(dec *json.Decoder) error {
	tok, err := dec.Token()
	if err != nil {
		return err
	}
	d, ok := tok.(json.Delim)
	if !ok {
		return nil
	}
	switch d {
	case '{':
		seen := map[string]struct{}{}
		for dec.More() {
			kt, err := dec.Token()
			if err != nil {
				return err
			}
			key, ok := kt.(string)
			if !ok {
				return errors.New("object key is not a string")
			}
			if _, dup := seen[key]; dup {
				return fmt.Errorf("duplicate JSON key %q", key)
			}
			seen[key] = struct{}{}
			if err := scanJSONValue(dec); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil || end != json.Delim('}') {
			return errors.New("malformed JSON object")
		}
	case '[':
		for dec.More() {
			if err := scanJSONValue(dec); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil || end != json.Delim(']') {
			return errors.New("malformed JSON array")
		}
	default:
		return errors.New("unexpected JSON delimiter")
	}
	return nil
}

func ensureEOF(dec *json.Decoder) error {
	var trailing any
	if err := dec.Decode(&trailing); err != io.EOF {
		if err == nil {
			return errors.New("trailing JSON value")
		}
		return err
	}
	return nil
}

func contractIdentity(c Contract) string {
	c.ContractSHA256 = ""
	b, _ := json.Marshal(c)
	return shaBytes(b)
}
func planSealIdentity(p MutationPlan) string {
	p.PostWriteSealSHA256 = ""
	b, _ := json.Marshal(p)
	return shaBytes(b)
}
func shaBytes(raw []byte) string {
	sum := sha256.Sum256(raw)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
func validSHA(v string) bool {
	if len(v) != 64 || v != strings.ToUpper(v) {
		return false
	}
	_, err := hex.DecodeString(v)
	return err == nil
}
func contains(values []string, want string) bool {
	for _, v := range values {
		if v == want {
			return true
		}
	}
	return false
}
func equalStrings(a, b []string) bool {
	if len(a) != len(b) {
		return false
	}
	for i := range a {
		if a[i] != b[i] {
			return false
		}
	}
	return true
}
func cloneSettings(in []SettingSpec) []SettingSpec {
	out := make([]SettingSpec, len(in))
	copy(out, in)
	for i := range out {
		out[i].DependsOn = append([]string(nil), in[i].DependsOn...)
		out[i].Constraint.Enum = append([]string(nil), in[i].Constraint.Enum...)
	}
	return out
}
