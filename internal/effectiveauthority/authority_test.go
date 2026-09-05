package effectiveauthority

import (
	"fmt"
	"reflect"
	"strings"
	"testing"
)

func TestEffectiveRuntimeAuthorityCeilingV1AllFalsePolicyClosesHistoricalCapability(t *testing.T) {
	capability := allTrueBoundary()
	if !AllFalse(Resolve(capability, Boundary{})) {
		t.Fatal("all-false active policy must close every historical capability")
	}
}

func TestEffectiveRuntimeAuthorityCeilingV1FieldwiseIntersectionAndNoWidening(t *testing.T) {
	capability := Boundary{
		GameOrMO2AccessAuthorized:      true,
		ModActivationAuthorized:        true,
		LootOrLoadOrderApplyAuthorized: true,
		RuntimeCaptureAuthorized:       true,
	}
	policy := Boundary{
		GameOrMO2AccessAuthorized: true,
		RuntimeCaptureAuthorized:  true,
		Event182Authorized:        true,
	}
	got := Resolve(capability, policy)
	want := Boundary{GameOrMO2AccessAuthorized: true, RuntimeCaptureAuthorized: true}
	if got != want {
		t.Fatalf("intersection mismatch: got %+v want %+v", got, want)
	}
	if got.Event182Authorized || got.ModActivationAuthorized || got.LootOrLoadOrderApplyAuthorized {
		t.Fatal("resolver widened authority beyond capability-policy intersection")
	}
	if Resolve(capability, policy) != got {
		t.Fatal("resolver is not deterministic")
	}
}

func TestEffectiveRuntimeAuthorityCeilingV1DecodeStrictValidBooleanFixtures(t *testing.T) {
	cases := []struct {
		name string
		data []byte
		want Boundary
	}{
		{"all_false", orderedBoundaryJSON(expectedKeys, func(string) string { return "false" }), Boundary{}},
		{"all_true", orderedBoundaryJSON(expectedKeys, func(string) string { return "true" }), allTrueBoundary()},
	}
	for _, key := range expectedKeys {
		key := key
		cases = append(cases, struct {
			name string
			data []byte
			want Boundary
		}{
			name: "only_" + key,
			data: orderedBoundaryJSON(expectedKeys, func(candidate string) string {
				if candidate == key {
					return "true"
				}
				return "false"
			}),
			want: boundaryWithOnly(key),
		})
	}

	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			got, err := DecodeStrict(tc.data)
			if err != nil {
				t.Fatalf("valid boundary rejected: %v", err)
			}
			if got != tc.want {
				t.Fatalf("decoded boundary mismatch: got %+v want %+v", got, tc.want)
			}
		})
	}
	if !reflect.DeepEqual(ExpectedKeys(), expectedKeys) {
		t.Fatal("ExpectedKeys drifted")
	}
}

func TestEffectiveRuntimeAuthorityCeilingV1DecodeStrictRejectsNonBooleanValuesWithZeroBoundary(t *testing.T) {
	for _, invalid := range []struct {
		name  string
		value string
	}{
		{"null", "null"},
		{"string", `"true"`},
		{"number", "1"},
		{"array", "[]"},
		{"object", "{}"},
	} {
		invalid := invalid
		for _, badKey := range expectedKeys {
			badKey := badKey
			t.Run(invalid.name+"_"+badKey, func(t *testing.T) {
				keys := keyLast(expectedKeys, badKey)
				got, err := DecodeStrict(orderedBoundaryJSON(keys, func(key string) string {
					if key == badKey {
						return invalid.value
					}
					return "true"
				}))
				if err == nil {
					t.Fatalf("%s value for %q was accepted", invalid.name, badKey)
				}
				if got != (Boundary{}) {
					t.Fatalf("failed decode returned authority after prior true fields: %+v", got)
				}
			})
		}
	}
}

func TestEffectiveRuntimeAuthorityCeilingV1DecodeStrictRejectsStructuralInputsWithZeroBoundary(t *testing.T) {
	allTrue := orderedBoundaryJSON(expectedKeys, func(string) string { return "true" })
	missingKeys := append([]string{}, expectedKeys[:len(expectedKeys)-1]...)
	unknownKeys := append([]string{}, expectedKeys...)
	unknownKeys[len(unknownKeys)-1] = "future_unreviewed_authority"
	exactCaseUnknownKeys := append([]string{}, expectedKeys...)
	exactCaseUnknownKeys[len(exactCaseUnknownKeys)-1] = "Event182_authorized"
	duplicateKeys := append(append([]string{}, expectedKeys...), expectedKeys[len(expectedKeys)-1])

	cases := []struct {
		name string
		data []byte
	}{
		{"malformed", []byte(`{"runtime_action_authorized":`)},
		{"missing", orderedBoundaryJSON(missingKeys, func(string) string { return "true" })},
		{"unknown", orderedBoundaryJSON(unknownKeys, func(string) string { return "true" })},
		{"exact_case_unknown", orderedBoundaryJSON(exactCaseUnknownKeys, func(string) string { return "true" })},
		{"duplicate", orderedBoundaryJSON(duplicateKeys, func(string) string { return "true" })},
		{"trailing", append(append([]byte{}, allTrue...), []byte(" {}")...)},
		{"non_object", []byte("[]")},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			got, err := DecodeStrict(tc.data)
			if err == nil {
				t.Fatalf("%s input did not fail closed", tc.name)
			}
			if got != (Boundary{}) {
				t.Fatalf("failed decode returned authority: %+v", got)
			}
		})
	}
}

func orderedBoundaryJSON(keys []string, valueFor func(string) string) []byte {
	parts := make([]string, 0, len(keys))
	for _, key := range keys {
		parts = append(parts, fmt.Sprintf("%q:%s", key, valueFor(key)))
	}
	return []byte("{" + strings.Join(parts, ",") + "}")
}

func keyLast(keys []string, last string) []string {
	out := make([]string, 0, len(keys))
	for _, key := range keys {
		if key != last {
			out = append(out, key)
		}
	}
	return append(out, last)
}

func allTrueBoundary() Boundary {
	return Boundary{
		AutomaticModDeletionAuthorized:           true,
		CloudAutomaticInvocationAuthorized:       true,
		ConfigOrDriverWriteAuthorized:            true,
		Event182Authorized:                       true,
		FilesystemMutationAuthorized:             true,
		FormalProfileWriteAuthorized:             true,
		GameOrMO2AccessAuthorized:                true,
		GameOrMO2ExecutionAuthorized:             true,
		InstallationAuthorized:                   true,
		LootOrLoadOrderApplyAuthorized:           true,
		ModActivationAuthorized:                  true,
		OperationalCapacityConsumptionAuthorized: true,
		ProcessTerminationAuthorized:             true,
		ProductionMergeAuthorized:                true,
		PublicReleaseAuthorized:                  true,
		RuntimeActionAuthorized:                  true,
		RuntimeCaptureAuthorized:                 true,
		RuntimeInputAuthorized:                   true,
		RuntimeLaunchAuthorized:                  true,
		RuntimeOperationalExecutionAuthorized:    true,
		SaveOrCosaveWriteAuthorized:              true,
		ShaderOrPostprocessInjectionAuthorized:   true,
		SKSELaunchAuthorized:                     true,
		SourcePromotionAuthorized:                true,
	}
}

func boundaryWithOnly(key string) Boundary {
	switch key {
	case "automatic_mod_deletion_authorized":
		return Boundary{AutomaticModDeletionAuthorized: true}
	case "cloud_automatic_invocation_authorized":
		return Boundary{CloudAutomaticInvocationAuthorized: true}
	case "config_or_driver_write_authorized":
		return Boundary{ConfigOrDriverWriteAuthorized: true}
	case "event182_authorized":
		return Boundary{Event182Authorized: true}
	case "filesystem_mutation_authorized":
		return Boundary{FilesystemMutationAuthorized: true}
	case "formal_profile_write_authorized":
		return Boundary{FormalProfileWriteAuthorized: true}
	case "game_or_mo2_access_authorized":
		return Boundary{GameOrMO2AccessAuthorized: true}
	case "game_or_mo2_execution_authorized":
		return Boundary{GameOrMO2ExecutionAuthorized: true}
	case "installation_authorized":
		return Boundary{InstallationAuthorized: true}
	case "loot_or_load_order_apply_authorized":
		return Boundary{LootOrLoadOrderApplyAuthorized: true}
	case "mod_activation_authorized":
		return Boundary{ModActivationAuthorized: true}
	case "operational_capacity_consumption_authorized":
		return Boundary{OperationalCapacityConsumptionAuthorized: true}
	case "process_termination_authorized":
		return Boundary{ProcessTerminationAuthorized: true}
	case "production_merge_authorized":
		return Boundary{ProductionMergeAuthorized: true}
	case "public_release_authorized":
		return Boundary{PublicReleaseAuthorized: true}
	case "runtime_action_authorized":
		return Boundary{RuntimeActionAuthorized: true}
	case "runtime_capture_authorized":
		return Boundary{RuntimeCaptureAuthorized: true}
	case "runtime_input_authorized":
		return Boundary{RuntimeInputAuthorized: true}
	case "runtime_launch_authorized":
		return Boundary{RuntimeLaunchAuthorized: true}
	case "runtime_operational_execution_authorized":
		return Boundary{RuntimeOperationalExecutionAuthorized: true}
	case "save_or_cosave_write_authorized":
		return Boundary{SaveOrCosaveWriteAuthorized: true}
	case "shader_or_postprocess_injection_authorized":
		return Boundary{ShaderOrPostprocessInjectionAuthorized: true}
	case "skse_launch_authorized":
		return Boundary{SKSELaunchAuthorized: true}
	case "source_promotion_authorized":
		return Boundary{SourcePromotionAuthorized: true}
	default:
		panic("unknown expected authority key: " + key)
	}
}
