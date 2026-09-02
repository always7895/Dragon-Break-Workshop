package effectiveauthority

import (
	"encoding/json"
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

func TestEffectiveRuntimeAuthorityCeilingV1DecodeStrict(t *testing.T) {
	valid, err := json.Marshal(allTrueBoundary())
	if err != nil {
		t.Fatal(err)
	}
	decoded, err := DecodeStrict(valid)
	if err != nil {
		t.Fatalf("valid boundary rejected: %v", err)
	}
	if decoded != allTrueBoundary() {
		t.Fatal("valid boundary changed during strict decode")
	}
	if !reflect.DeepEqual(ExpectedKeys(), expectedKeys) {
		t.Fatal("ExpectedKeys drifted")
	}

	var base map[string]any
	if err := json.Unmarshal(valid, &base); err != nil {
		t.Fatal(err)
	}
	cases := map[string][]byte{}

	missing := cloneMap(base)
	delete(missing, "mod_activation_authorized")
	cases["missing"] = mustJSON(t, missing)

	unknown := cloneMap(base)
	unknown["future_unreviewed_authority"] = true
	cases["unknown"] = mustJSON(t, unknown)

	nonBool := cloneMap(base)
	nonBool["runtime_capture_authorized"] = "true"
	cases["non_bool"] = mustJSON(t, nonBool)

	duplicate := strings.TrimSuffix(string(valid), "}") + ",\"mod_activation_authorized\":true}"
	cases["duplicate"] = []byte(duplicate)
	cases["trailing"] = append(append([]byte{}, valid...), []byte(" {}")...)
	cases["non_object"] = []byte("[]")

	for name, data := range cases {
		t.Run(name, func(t *testing.T) {
			if _, err := DecodeStrict(data); err == nil {
				t.Fatalf("%s input did not fail closed", name)
			}
		})
	}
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

func cloneMap(in map[string]any) map[string]any {
	out := make(map[string]any, len(in))
	for k, v := range in {
		out[k] = v
	}
	return out
}

func mustJSON(t *testing.T, v any) []byte {
	t.Helper()
	out, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	return out
}
