package installcontractplanner

import (
	"encoding/json"
	"testing"
)

func TestBuildFromRawRejectsGeneratorObservationThatIsNotTool(t *testing.T) {
	e135, e136in, e136, in := validFixture(t)
	e135.Observations[0].Kind = "runtime"
	rebindEvent135Fixture(t, &e135, &e136)

	out, err := BuildFromRaw(mustJSON(t, e135), mustJSON(t, e136in), mustJSON(t, e136), mustJSON(t, in))
	if err != nil {
		t.Fatalf("invalid generator contract should be represented as blocked: %v", err)
	}
	if out.ContractSetAdmissible || !hasBlocker(out.BlockedMods, "mod-generator", "generator_contract_invalid") {
		t.Fatalf("expected generator observation-kind blocker: %+v", out.BlockedMods)
	}
}

func TestBuildFromRawRejectsGeneratorCapabilityAlias(t *testing.T) {
	e135, e136in, e136, in := validFixture(t)
	e135.Observations[0].Capabilities = []string{"tool.other.generate", "tool.pandora.generate"}
	rebindEvent135Fixture(t, &e135, &e136)
	in.GeneratorContracts[0].RequiredToolCapability = "tool.other.generate"

	out, err := BuildFromRaw(mustJSON(t, e135), mustJSON(t, e136in), mustJSON(t, e136), mustJSON(t, in))
	if err != nil {
		t.Fatalf("invalid generator contract should be represented as blocked: %v", err)
	}
	if out.ContractSetAdmissible || !hasBlocker(out.BlockedMods, "mod-generator", "generator_contract_invalid") {
		t.Fatalf("expected exact tool-kind capability blocker: %+v", out.BlockedMods)
	}
}

func TestBuildFromRawRejectsGeneratorOutputScopeCaseCollision(t *testing.T) {
	e135, e136in, e136, in := validFixture(t)
	in.GeneratorContracts[0].OutputScopes = []string{"Meshes/Actors", "meshes/actors"}

	out, err := BuildFromRaw(mustJSON(t, e135), mustJSON(t, e136in), mustJSON(t, e136), mustJSON(t, in))
	if err != nil {
		t.Fatalf("invalid generator contract should be represented as blocked: %v", err)
	}
	if out.ContractSetAdmissible || !hasBlocker(out.BlockedMods, "mod-generator", "generator_contract_invalid") {
		t.Fatalf("expected Windows output-scope collision blocker: %+v", out.BlockedMods)
	}
}

func TestBuildFromRawRejectsGeneratorOutputScopeAncestorOverlap(t *testing.T) {
	e135, e136in, e136, in := validFixture(t)
	in.GeneratorContracts[0].OutputScopes = []string{"meshes", "meshes/actors"}

	out, err := BuildFromRaw(mustJSON(t, e135), mustJSON(t, e136in), mustJSON(t, e136), mustJSON(t, in))
	if err != nil {
		t.Fatalf("invalid generator contract should be represented as blocked: %v", err)
	}
	if out.ContractSetAdmissible || !hasBlocker(out.BlockedMods, "mod-generator", "generator_contract_invalid") {
		t.Fatalf("expected output-scope ancestor blocker: %+v", out.BlockedMods)
	}
}

func TestGeneratorHardeningFixturesRemainStrictJSONCompatible(t *testing.T) {
	_, _, _, in := validFixture(t)
	raw, err := json.Marshal(in)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := decodeStrict[InputDocument](raw, "Event137 hardening fixture"); err != nil {
		t.Fatalf("fixture should remain strict JSON compatible: %v", err)
	}
}

func rebindEvent135Fixture(t *testing.T, e135 *Event135Document, e136 *Event136Document) {
	t.Helper()
	e135.AttestationSHA256 = ""
	e135.AttestationSHA256 = mustCanonicalSHA(t, *e135)
	e135Raw := mustJSON(t, *e135)
	e136.SourceEvent135DocumentSHA256 = shaBytes(e135Raw)
	e136.SourceEvent135AttestationSHA256 = e135.AttestationSHA256
	e136.PlanSHA256 = ""
	e136.PlanSHA256 = mustCanonicalSHA(t, *e136)
}
