package conflictsurface

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"strings"
	"testing"

	icp "skyrimmodops/supervisor/internal/installcontractplanner"
)

// navmeshFixture returns raw JSON for the synthetic e135/e136-input/e136/
// e137-input chain plus the admissible e137 produced by icp.BuildFromRaw.
// It mirrors installcontractplanner's validFixture; the only fixture data
// change is the FOMOD selected placement
// SourceRelativePath='payload/test.esp', Target='test.esp' (SHA d*64 unchanged).
func navmeshFixture(t *testing.T) [5][]byte {
	t.Helper()
	e135 := icp.Event135Document{
		SchemaVersion:                icp.Event135SchemaVersion,
		Event:                        135,
		ParentEvent:                  134,
		SourceEvent134DocumentSHA256: strings.Repeat("1", 64),
		SourceEvent134IndexSHA256:    strings.Repeat("2", 64),
		InputDocumentSHA256:          strings.Repeat("3", 64),
		Observations: []icp.Event135Observation{{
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
		Safety: icp.Event135SafetyBoundary{
			DevelopmentOnly:                     true,
			ExactVersionAttestationRequired:     true,
			ExactABIAttestationRequired:         true,
			ExactEvidenceBindingRequired:        true,
			CompleteBlockerSetRequired:          true,
			DependencyClosureRequired:           true,
			NameRegexCapabilityInferenceAllowed: false,
		},
	}
	e135.AttestationSHA256 = navmeshSHA(t, e135)

	e136in := icp.Event136InputDocument{
		SchemaVersion:       icp.Event136InputSchema,
		MaxBatchMods:        8,
		MaxReadOnlyParallel: 2,
		Mods: []icp.Event136Mod{
			{
				ID:                             "mod-fomod",
				Tier:                           "content",
				InstallMode:                    icp.InstallModeFOMOD,
				SourceIdentitySHA256:           strings.Repeat("5", 64),
				ContentSHA256:                  strings.Repeat("6", 64),
				SizeBytes:                      100,
				Dependencies:                   []string{},
				RequiredCapabilityRequirements: []string{},
				LocalizationGate:               icp.GateState{},
				RuntimeGate:                    icp.GateState{},
				Placements:                     []icp.Placement136{},
			},
			{
				ID:                             "mod-generator",
				Tier:                           "generated",
				InstallMode:                    icp.InstallModeGenerator,
				SourceIdentitySHA256:           strings.Repeat("7", 64),
				ContentSHA256:                  strings.Repeat("8", 64),
				SizeBytes:                      200,
				Dependencies:                   []string{},
				RequiredCapabilityRequirements: []string{},
				LocalizationGate:               icp.GateState{},
				RuntimeGate:                    icp.GateState{},
				Placements:                     []icp.Placement136{},
			},
		},
		ConflictReviews: []icp.ConflictReview{},
	}
	e136InputRaw := navmeshJSON(t, e136in)
	e135Raw := navmeshJSON(t, e135)
	e136 := icp.Event136Document{
		SchemaVersion:                   icp.Event136OutputSchema,
		Event:                           136,
		ParentEvent:                     135,
		SourceEvent135DocumentSHA256:    navmeshRawSHA(e135Raw),
		SourceEvent135AttestationSHA256: e135.AttestationSHA256,
		InputDocumentSHA256:             navmeshRawSHA(e136InputRaw),
		Batches:                         []icp.Event136Batch{},
		Conflicts:                       []icp.Event136Conflict{},
		BlockedMods: []icp.Event136Blocked{
			{ModID: "mod-fomod", Codes: []string{"installer_contract_unavailable"}},
			{ModID: "mod-generator", Codes: []string{"installer_contract_unavailable"}},
		},
		Counts:         icp.Event136Counts{InputMods: 2, PlannedMods: 0, BlockedMods: 2, Batches: 0},
		PlanAdmissible: false,
		Safety: icp.Event136Safety{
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
	e136.PlanSHA256 = navmeshSHA(t, e136)
	e136Raw := navmeshJSON(t, e136)

	in := icp.InputDocument{
		SchemaVersion: icp.InputSchemaVersion,
		Facts:         []icp.Fact{{Key: "runtime.variant", Value: "se", EvidenceSHA256: strings.Repeat("a", 64)}},
		FOMODContracts: []icp.FOMODReview{{
			ModID:                   "mod-fomod",
			InstallerManifestSHA256: strings.Repeat("b", 64),
			ReviewSHA256:            strings.Repeat("c", 64),
			Groups: []icp.FOMODGroup{{
				ID:   "main",
				Mode: icp.FOMODSelectExactlyOne,
				Options: []icp.FOMODOption{
					{
						ID:         "option-a",
						Selected:   true,
						Conditions: []icp.FOMODCondition{{FactKey: "runtime.variant", Operator: icp.ConditionEquals, Value: "se"}},
						Placements: []icp.ContractPlacement{{SourceRelativePath: "payload/test.esp", Target: "test.esp", ContentSHA256: strings.Repeat("d", 64)}},
					},
					{ID: "option-b", Selected: false, Conditions: []icp.FOMODCondition{}, Placements: []icp.ContractPlacement{}},
				},
			}},
		}},
		GeneratorContracts: []icp.GeneratorReview{{
			ModID:                        "mod-generator",
			ToolKind:                     icp.GeneratorPandora,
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
	e137InputRaw := navmeshJSON(t, in)

	out, err := icp.BuildFromRaw(e135Raw, e136InputRaw, e136Raw, e137InputRaw)
	if err != nil {
		t.Fatalf("BuildFromRaw: %v", err)
	}
	if !out.ContractSetAdmissible || len(out.BlockedMods) != 0 {
		t.Fatalf("expected admissible contract set: %+v", out.BlockedMods)
	}
	e137Raw := navmeshJSON(t, out)

	return [5][]byte{e135Raw, e136InputRaw, e136Raw, e137InputRaw, e137Raw}
}

func navmeshJSON(t *testing.T, v any) []byte {
	t.Helper()
	b, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	return b
}

func navmeshSHA(t *testing.T, v any) string {
	t.Helper()
	sha, err := canonicalSHA(v)
	if err != nil {
		t.Fatal(err)
	}
	return sha
}

func navmeshRawSHA(raw []byte) string {
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:])
}
