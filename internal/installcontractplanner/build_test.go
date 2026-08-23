package installcontractplanner

import (
	"encoding/json"
	"strings"
	"testing"
)

func TestBuildFromRawResolvesFOMODAndGeneratorContracts(t *testing.T) {
	e135, e136in, e136, in := validFixture(t)
	out, err := BuildFromRaw(mustJSON(t, e135), mustJSON(t, e136in), mustJSON(t, e136), mustJSON(t, in))
	if err != nil {
		t.Fatalf("BuildFromRaw: %v", err)
	}
	if !out.ContractSetAdmissible || len(out.BlockedMods) != 0 {
		t.Fatalf("expected admissible contract set: %+v", out.BlockedMods)
	}
	if len(out.FOMODContracts) != 1 || len(out.FOMODContracts[0].Placements) != 1 {
		t.Fatalf("unexpected FOMOD result: %+v", out.FOMODContracts)
	}
	if got := out.FOMODContracts[0].SelectedOptions; len(got) != 1 || got[0] != "main/option-a" {
		t.Fatalf("unexpected selected options: %v", got)
	}
	if len(out.GeneratorContracts) != 1 || out.GeneratorContracts[0].InvocationAuthorized {
		t.Fatalf("unexpected generator result: %+v", out.GeneratorContracts)
	}
	if out.Safety.MutationAuthorized || out.Safety.InstallationAuthorized || out.Safety.LOOTExecutionAuthorized || out.Safety.LoadOrderApplyAuthorized {
		t.Fatalf("production boundary opened: %+v", out.Safety)
	}
	copy := out
	copy.ContractSetSHA256 = ""
	sha, err := canonicalSHA(copy)
	if err != nil || sha != out.ContractSetSHA256 {
		t.Fatalf("contract set identity mismatch: %v %s %s", err, sha, out.ContractSetSHA256)
	}
}

func TestBuildFromRawRejectsIneligibleSelectedFOMODOption(t *testing.T) {
	e135, e136in, e136, in := validFixture(t)
	in.FOMODContracts[0].Groups[0].Options[0].Conditions[0].Value = "other"
	out, err := BuildFromRaw(mustJSON(t, e135), mustJSON(t, e136in), mustJSON(t, e136), mustJSON(t, in))
	if err != nil {
		t.Fatalf("invalid contract should be represented as blocked, not crash build: %v", err)
	}
	if out.ContractSetAdmissible || !hasBlocker(out.BlockedMods, "mod-fomod", "fomod_contract_invalid") {
		t.Fatalf("expected fail-closed FOMOD blocker: %+v", out.BlockedMods)
	}
}

func TestBuildFromRawRejectsGeneratorToolIdentityDrift(t *testing.T) {
	e135, e136in, e136, in := validFixture(t)
	in.GeneratorContracts[0].ToolContentSHA256 = strings.Repeat("9", 64)
	out, err := BuildFromRaw(mustJSON(t, e135), mustJSON(t, e136in), mustJSON(t, e136), mustJSON(t, in))
	if err != nil {
		t.Fatalf("invalid contract should be represented as blocked, not crash build: %v", err)
	}
	if out.ContractSetAdmissible || !hasBlocker(out.BlockedMods, "mod-generator", "generator_contract_invalid") {
		t.Fatalf("expected generator identity blocker: %+v", out.BlockedMods)
	}
}

func TestBuildFromRawRejectsAmbiguousInputJSON(t *testing.T) {
	e135, e136in, e136, in := validFixture(t)
	raw := mustJSON(t, in)
	raw = []byte(strings.Replace(string(raw), `"schema_version":`, `"schema_version":"modops.event137-installer-generator-contracts-input.v1","schema_version":`, 1))
	if _, err := BuildFromRaw(mustJSON(t, e135), mustJSON(t, e136in), mustJSON(t, e136), raw); err == nil {
		t.Fatal("expected duplicate JSON key rejection")
	}
}

func TestBuildFromRawRejectsFOMODTargetAncestorCollision(t *testing.T) {
	e135, e136in, e136, in := validFixture(t)
	in.FOMODContracts[0].Groups[0].Options[0].Placements = []ContractPlacement{
		{SourceRelativePath: "payload/a", Target: "meshes", ContentSHA256: strings.Repeat("a", 64)},
		{SourceRelativePath: "payload/b", Target: "meshes/a.nif", ContentSHA256: strings.Repeat("b", 64)},
	}
	out, err := BuildFromRaw(mustJSON(t, e135), mustJSON(t, e136in), mustJSON(t, e136), mustJSON(t, in))
	if err != nil {
		t.Fatalf("invalid contract should be represented as blocked, not crash build: %v", err)
	}
	if !hasBlocker(out.BlockedMods, "mod-fomod", "fomod_contract_invalid") {
		t.Fatalf("expected ancestor-collision blocker: %+v", out.BlockedMods)
	}
}

func validFixture(t *testing.T) (Event135Document, Event136InputDocument, Event136Document, InputDocument) {
	t.Helper()
	e135 := Event135Document{
		SchemaVersion:                Event135SchemaVersion,
		Event:                        135,
		ParentEvent:                  134,
		SourceEvent134DocumentSHA256: strings.Repeat("1", 64),
		SourceEvent134IndexSHA256:    strings.Repeat("2", 64),
		InputDocumentSHA256:          strings.Repeat("3", 64),
		Observations: []Event135Observation{{
			ID:                    "tool-pandora",
			Kind:                  "tool",
			Version:               "1.0.0",
			Architecture:          "x64",
			RuntimeChannel:        "windows",
			Capabilities:          []string{"tool.pandora.generate"},
			EvidenceWorkProductID: "wp-pandora",
			EvidenceContentSHA256: strings.Repeat("4", 64),
		}},
		CompatibilityAdmissible: true,
		Safety: Event135SafetyBoundary{
			DevelopmentOnly:                     true,
			ExactVersionAttestationRequired:     true,
			ExactABIAttestationRequired:         true,
			ExactEvidenceBindingRequired:        true,
			CompleteBlockerSetRequired:          true,
			DependencyClosureRequired:           true,
			NameRegexCapabilityInferenceAllowed: false,
		},
	}
	e135.AttestationSHA256 = mustCanonicalSHA(t, e135)

	e136in := Event136InputDocument{
		SchemaVersion:       Event136InputSchema,
		MaxBatchMods:        8,
		MaxReadOnlyParallel: 2,
		Mods: []Event136Mod{
			{
				ID:                             "mod-fomod",
				Tier:                           "content",
				InstallMode:                    InstallModeFOMOD,
				SourceIdentitySHA256:           strings.Repeat("5", 64),
				ContentSHA256:                  strings.Repeat("6", 64),
				SizeBytes:                      100,
				Dependencies:                   []string{},
				RequiredCapabilityRequirements: []string{},
				LocalizationGate:               GateState{},
				RuntimeGate:                    GateState{},
				Placements:                     []Placement136{},
			},
			{
				ID:                             "mod-generator",
				Tier:                           "generated",
				InstallMode:                    InstallModeGenerator,
				SourceIdentitySHA256:           strings.Repeat("7", 64),
				ContentSHA256:                  strings.Repeat("8", 64),
				SizeBytes:                      200,
				Dependencies:                   []string{},
				RequiredCapabilityRequirements: []string{},
				LocalizationGate:               GateState{},
				RuntimeGate:                    GateState{},
				Placements:                     []Placement136{},
			},
		},
		ConflictReviews: []ConflictReview{},
	}
	e136InputRaw := mustJSON(t, e136in)
	e135Raw := mustJSON(t, e135)
	e136 := Event136Document{
		SchemaVersion:                   Event136OutputSchema,
		Event:                           136,
		ParentEvent:                     135,
		SourceEvent135DocumentSHA256:    shaBytes(e135Raw),
		SourceEvent135AttestationSHA256: e135.AttestationSHA256,
		InputDocumentSHA256:             shaBytes(e136InputRaw),
		Batches:                         []Event136Batch{},
		Conflicts:                       []Event136Conflict{},
		BlockedMods: []Event136Blocked{
			{ModID: "mod-fomod", Codes: []string{"installer_contract_unavailable"}},
			{ModID: "mod-generator", Codes: []string{"installer_contract_unavailable"}},
		},
		Counts:         Event136Counts{InputMods: 2, PlannedMods: 0, BlockedMods: 2, Batches: 0},
		PlanAdmissible: false,
		Safety: Event136Safety{
			DevelopmentOnly:                     true,
			PlanningOnly:                        true,
			DeterministicTieredBatchingRequired: true,
			NormalizationByDeltaRequired:        true,
			ExplicitConflictReviewRequired:      true,
			PerModLocalizationGateRequired:      true,
			PerModRuntimeGateRequired:           true,
			SingleWriterRequired:                true,
			ExternalLeaseCASRequired:            true,
			RollbackRequired:                    true,
		},
	}
	e136.PlanSHA256 = mustCanonicalSHA(t, e136)

	in := InputDocument{
		SchemaVersion: InputSchemaVersion,
		Facts:         []Fact{{Key: "runtime.variant", Value: "se", EvidenceSHA256: strings.Repeat("a", 64)}},
		FOMODContracts: []FOMODReview{{
			ModID:                   "mod-fomod",
			InstallerManifestSHA256: strings.Repeat("b", 64),
			ReviewSHA256:            strings.Repeat("c", 64),
			Groups: []FOMODGroup{{
				ID:   "main",
				Mode: FOMODSelectExactlyOne,
				Options: []FOMODOption{
					{
						ID:         "option-a",
						Selected:   true,
						Conditions: []FOMODCondition{{FactKey: "runtime.variant", Operator: ConditionEquals, Value: "se"}},
						Placements: []ContractPlacement{{SourceRelativePath: "payload/a.nif", Target: "meshes/a.nif", ContentSHA256: strings.Repeat("d", 64)}},
					},
					{ID: "option-b", Selected: false, Conditions: []FOMODCondition{}, Placements: []ContractPlacement{}},
				},
			}},
		}},
		GeneratorContracts: []GeneratorReview{{
			ModID:                        "mod-generator",
			ToolKind:                     GeneratorPandora,
			ToolObservationID:            "tool-pandora",
			ToolContentSHA256:            strings.Repeat("4", 64),
			RequiredToolCapability:       "tool.pandora.generate",
			ConfigurationSHA256:          strings.Repeat("e", 64),
			InputManifestSHA256:          strings.Repeat("f", 64),
			ExpectedOutputManifestSHA256: strings.Repeat("0", 64),
			OutputScopes:                 []string{"meshes/actors"},
			ReviewSHA256:                 strings.Repeat("1", 64),
		}},
	}
	return e135, e136in, e136, in
}

func mustCanonicalSHA(t *testing.T, v any) string {
	t.Helper()
	sha, err := canonicalSHA(v)
	if err != nil {
		t.Fatal(err)
	}
	return sha
}

func mustJSON(t *testing.T, v any) []byte {
	t.Helper()
	b, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	return b
}

func shaBytes(b []byte) string {
	var holder struct {
		Value string
	}
	_ = holder
	decoded, _ := decodeStrict[map[string]any](b, "fixture")
	return decoded.SHA256
}

func hasBlocker(blocked []BlockedMod, modID, code string) bool {
	for _, item := range blocked {
		if item.ModID != modID {
			continue
		}
		for _, got := range item.Codes {
			if got == code {
				return true
			}
		}
	}
	return false
}
