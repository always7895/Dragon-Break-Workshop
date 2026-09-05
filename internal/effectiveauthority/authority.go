package effectiveauthority

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
)

// Boundary is the exact runtime safety-boundary surface admitted by the
// canonical project event registry. It is deliberately a closed set: callers
// must not infer authority for actions that are absent from this type.
type Boundary struct {
	AutomaticModDeletionAuthorized           bool `json:"automatic_mod_deletion_authorized"`
	CloudAutomaticInvocationAuthorized       bool `json:"cloud_automatic_invocation_authorized"`
	ConfigOrDriverWriteAuthorized            bool `json:"config_or_driver_write_authorized"`
	Event182Authorized                       bool `json:"event182_authorized"`
	FilesystemMutationAuthorized             bool `json:"filesystem_mutation_authorized"`
	FormalProfileWriteAuthorized             bool `json:"formal_profile_write_authorized"`
	GameOrMO2AccessAuthorized                bool `json:"game_or_mo2_access_authorized"`
	GameOrMO2ExecutionAuthorized             bool `json:"game_or_mo2_execution_authorized"`
	InstallationAuthorized                   bool `json:"installation_authorized"`
	LootOrLoadOrderApplyAuthorized           bool `json:"loot_or_load_order_apply_authorized"`
	ModActivationAuthorized                  bool `json:"mod_activation_authorized"`
	OperationalCapacityConsumptionAuthorized bool `json:"operational_capacity_consumption_authorized"`
	ProcessTerminationAuthorized             bool `json:"process_termination_authorized"`
	ProductionMergeAuthorized                bool `json:"production_merge_authorized"`
	PublicReleaseAuthorized                  bool `json:"public_release_authorized"`
	RuntimeActionAuthorized                  bool `json:"runtime_action_authorized"`
	RuntimeCaptureAuthorized                 bool `json:"runtime_capture_authorized"`
	RuntimeInputAuthorized                   bool `json:"runtime_input_authorized"`
	RuntimeLaunchAuthorized                  bool `json:"runtime_launch_authorized"`
	RuntimeOperationalExecutionAuthorized    bool `json:"runtime_operational_execution_authorized"`
	SaveOrCosaveWriteAuthorized              bool `json:"save_or_cosave_write_authorized"`
	ShaderOrPostprocessInjectionAuthorized   bool `json:"shader_or_postprocess_injection_authorized"`
	SKSELaunchAuthorized                     bool `json:"skse_launch_authorized"`
	SourcePromotionAuthorized                bool `json:"source_promotion_authorized"`
}

var expectedKeys = []string{
	"automatic_mod_deletion_authorized",
	"cloud_automatic_invocation_authorized",
	"config_or_driver_write_authorized",
	"event182_authorized",
	"filesystem_mutation_authorized",
	"formal_profile_write_authorized",
	"game_or_mo2_access_authorized",
	"game_or_mo2_execution_authorized",
	"installation_authorized",
	"loot_or_load_order_apply_authorized",
	"mod_activation_authorized",
	"operational_capacity_consumption_authorized",
	"process_termination_authorized",
	"production_merge_authorized",
	"public_release_authorized",
	"runtime_action_authorized",
	"runtime_capture_authorized",
	"runtime_input_authorized",
	"runtime_launch_authorized",
	"runtime_operational_execution_authorized",
	"save_or_cosave_write_authorized",
	"shader_or_postprocess_injection_authorized",
	"skse_launch_authorized",
	"source_promotion_authorized",
}

var expectedKeySet = func() map[string]struct{} {
	m := make(map[string]struct{}, len(expectedKeys))
	for _, key := range expectedKeys {
		m[key] = struct{}{}
	}
	return m
}()

// ExpectedKeys returns a defensive copy of the exact admitted action set.
func ExpectedKeys() []string {
	out := make([]string, len(expectedKeys))
	copy(out, expectedKeys)
	return out
}

// DecodeStrict parses exactly one JSON object containing every admitted action
// exactly once and no other action. Missing, duplicate, unknown, non-boolean,
// non-object, and trailing inputs fail closed.
func DecodeStrict(data []byte) (Boundary, error) {
	var out Boundary
	dec := json.NewDecoder(bytesReader(data))

	open, err := dec.Token()
	if err != nil {
		return Boundary{}, fmt.Errorf("decode authority boundary: %w", err)
	}
	if delim, ok := open.(json.Delim); !ok || delim != '{' {
		return Boundary{}, errors.New("authority boundary must be a JSON object")
	}

	seen := make(map[string]struct{}, len(expectedKeys))
	for dec.More() {
		tok, err := dec.Token()
		if err != nil {
			return Boundary{}, fmt.Errorf("decode authority key: %w", err)
		}
		key, ok := tok.(string)
		if !ok {
			return Boundary{}, errors.New("authority boundary key must be a string")
		}
		if _, ok := expectedKeySet[key]; !ok {
			return Boundary{}, fmt.Errorf("unknown authority action %q", key)
		}
		if _, ok := seen[key]; ok {
			return Boundary{}, fmt.Errorf("duplicate authority action %q", key)
		}
		seen[key] = struct{}{}

		valueToken, err := dec.Token()
		if err != nil {
			return Boundary{}, fmt.Errorf("decode authority action %q: %w", key, err)
		}
		value, ok := valueToken.(bool)
		if !ok {
			return Boundary{}, fmt.Errorf("authority action %q must be boolean", key)
		}
		set(&out, key, value)
	}

	closeToken, err := dec.Token()
	if err != nil {
		return Boundary{}, fmt.Errorf("close authority boundary: %w", err)
	}
	if delim, ok := closeToken.(json.Delim); !ok || delim != '}' {
		return Boundary{}, errors.New("authority boundary object did not close")
	}
	if len(seen) != len(expectedKeys) {
		for _, key := range expectedKeys {
			if _, ok := seen[key]; !ok {
				return Boundary{}, fmt.Errorf("missing authority action %q", key)
			}
		}
		return Boundary{}, errors.New("authority boundary cardinality mismatch")
	}

	if _, err := dec.Token(); err == nil {
		return Boundary{}, errors.New("trailing JSON after authority boundary")
	} else if !errors.Is(err, io.EOF) {
		return Boundary{}, fmt.Errorf("decode trailing authority data: %w", err)
	}
	return out, nil
}

// Resolve applies the controlling rule: effective authority is the
// intersection of historical capability and the active policy ceiling.
func Resolve(capability, activePolicy Boundary) Boundary {
	return Boundary{
		AutomaticModDeletionAuthorized:           capability.AutomaticModDeletionAuthorized && activePolicy.AutomaticModDeletionAuthorized,
		CloudAutomaticInvocationAuthorized:       capability.CloudAutomaticInvocationAuthorized && activePolicy.CloudAutomaticInvocationAuthorized,
		ConfigOrDriverWriteAuthorized:            capability.ConfigOrDriverWriteAuthorized && activePolicy.ConfigOrDriverWriteAuthorized,
		Event182Authorized:                       capability.Event182Authorized && activePolicy.Event182Authorized,
		FilesystemMutationAuthorized:             capability.FilesystemMutationAuthorized && activePolicy.FilesystemMutationAuthorized,
		FormalProfileWriteAuthorized:             capability.FormalProfileWriteAuthorized && activePolicy.FormalProfileWriteAuthorized,
		GameOrMO2AccessAuthorized:                capability.GameOrMO2AccessAuthorized && activePolicy.GameOrMO2AccessAuthorized,
		GameOrMO2ExecutionAuthorized:             capability.GameOrMO2ExecutionAuthorized && activePolicy.GameOrMO2ExecutionAuthorized,
		InstallationAuthorized:                   capability.InstallationAuthorized && activePolicy.InstallationAuthorized,
		LootOrLoadOrderApplyAuthorized:           capability.LootOrLoadOrderApplyAuthorized && activePolicy.LootOrLoadOrderApplyAuthorized,
		ModActivationAuthorized:                  capability.ModActivationAuthorized && activePolicy.ModActivationAuthorized,
		OperationalCapacityConsumptionAuthorized: capability.OperationalCapacityConsumptionAuthorized && activePolicy.OperationalCapacityConsumptionAuthorized,
		ProcessTerminationAuthorized:             capability.ProcessTerminationAuthorized && activePolicy.ProcessTerminationAuthorized,
		ProductionMergeAuthorized:                capability.ProductionMergeAuthorized && activePolicy.ProductionMergeAuthorized,
		PublicReleaseAuthorized:                  capability.PublicReleaseAuthorized && activePolicy.PublicReleaseAuthorized,
		RuntimeActionAuthorized:                  capability.RuntimeActionAuthorized && activePolicy.RuntimeActionAuthorized,
		RuntimeCaptureAuthorized:                 capability.RuntimeCaptureAuthorized && activePolicy.RuntimeCaptureAuthorized,
		RuntimeInputAuthorized:                   capability.RuntimeInputAuthorized && activePolicy.RuntimeInputAuthorized,
		RuntimeLaunchAuthorized:                  capability.RuntimeLaunchAuthorized && activePolicy.RuntimeLaunchAuthorized,
		RuntimeOperationalExecutionAuthorized:    capability.RuntimeOperationalExecutionAuthorized && activePolicy.RuntimeOperationalExecutionAuthorized,
		SaveOrCosaveWriteAuthorized:              capability.SaveOrCosaveWriteAuthorized && activePolicy.SaveOrCosaveWriteAuthorized,
		ShaderOrPostprocessInjectionAuthorized:   capability.ShaderOrPostprocessInjectionAuthorized && activePolicy.ShaderOrPostprocessInjectionAuthorized,
		SKSELaunchAuthorized:                     capability.SKSELaunchAuthorized && activePolicy.SKSELaunchAuthorized,
		SourcePromotionAuthorized:                capability.SourcePromotionAuthorized && activePolicy.SourcePromotionAuthorized,
	}
}

// AllFalse is true only when the entire admitted runtime authority surface is
// closed.
func AllFalse(b Boundary) bool {
	return b == (Boundary{})
}

func set(out *Boundary, key string, value bool) {
	switch key {
	case "automatic_mod_deletion_authorized":
		out.AutomaticModDeletionAuthorized = value
	case "cloud_automatic_invocation_authorized":
		out.CloudAutomaticInvocationAuthorized = value
	case "config_or_driver_write_authorized":
		out.ConfigOrDriverWriteAuthorized = value
	case "event182_authorized":
		out.Event182Authorized = value
	case "filesystem_mutation_authorized":
		out.FilesystemMutationAuthorized = value
	case "formal_profile_write_authorized":
		out.FormalProfileWriteAuthorized = value
	case "game_or_mo2_access_authorized":
		out.GameOrMO2AccessAuthorized = value
	case "game_or_mo2_execution_authorized":
		out.GameOrMO2ExecutionAuthorized = value
	case "installation_authorized":
		out.InstallationAuthorized = value
	case "loot_or_load_order_apply_authorized":
		out.LootOrLoadOrderApplyAuthorized = value
	case "mod_activation_authorized":
		out.ModActivationAuthorized = value
	case "operational_capacity_consumption_authorized":
		out.OperationalCapacityConsumptionAuthorized = value
	case "process_termination_authorized":
		out.ProcessTerminationAuthorized = value
	case "production_merge_authorized":
		out.ProductionMergeAuthorized = value
	case "public_release_authorized":
		out.PublicReleaseAuthorized = value
	case "runtime_action_authorized":
		out.RuntimeActionAuthorized = value
	case "runtime_capture_authorized":
		out.RuntimeCaptureAuthorized = value
	case "runtime_input_authorized":
		out.RuntimeInputAuthorized = value
	case "runtime_launch_authorized":
		out.RuntimeLaunchAuthorized = value
	case "runtime_operational_execution_authorized":
		out.RuntimeOperationalExecutionAuthorized = value
	case "save_or_cosave_write_authorized":
		out.SaveOrCosaveWriteAuthorized = value
	case "shader_or_postprocess_injection_authorized":
		out.ShaderOrPostprocessInjectionAuthorized = value
	case "skse_launch_authorized":
		out.SKSELaunchAuthorized = value
	case "source_promotion_authorized":
		out.SourcePromotionAuthorized = value
	}
}

// bytesReader is kept local to avoid exporting parser mechanics.
type byteReader struct {
	data []byte
	off  int
}

func bytesReader(data []byte) *byteReader { return &byteReader{data: data} }

func (r *byteReader) Read(p []byte) (int, error) {
	if r.off >= len(r.data) {
		return 0, io.EOF
	}
	n := copy(p, r.data[r.off:])
	r.off += n
	return n, nil
}
