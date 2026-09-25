package modlistplanner

import (
	"os"
	"path/filepath"
	"reflect"
	"sort"
	"testing"

	"skyrimmodops/supervisor/internal/jsonx"
)

func communityExampleCatalog(t *testing.T) Catalog {
	t.Helper()
	data, err := os.ReadFile(filepath.Join("..", "..", "examples", "community-mod-catalog.json"))
	if err != nil {
		t.Fatal(err)
	}
	var catalog Catalog
	if err := jsonx.DecodeOneUnique(data, &catalog, true, true); err != nil {
		t.Fatal(err)
	}
	return catalog
}

func TestCommunityCatalogSupportsSourceNeutralPlanning(t *testing.T) {
	catalog := communityExampleCatalog(t)
	want := []string{"forum:synthetic-core", "author-site:synthetic-addon", "chat-community:synthetic-translation"}
	sort.Strings(want)
	checkIDs := func(selected []SelectedMod) {
		t.Helper()
		ids := make([]string, 0, len(selected))
		for _, mod := range selected {
			ids = append(ids, mod.ID)
		}
		sort.Strings(ids)
		if !reflect.DeepEqual(ids, want) {
			t.Fatalf("cross-community dependency selection changed: %v", ids)
		}
	}
	// Synthetic profile/evidence only: no hardware, websites, accounts or files
	// from an actual MOD source are consulted or admitted by these calls.
	profile := testHardware(32)
	basic, err := Plan(profile, catalog, Request{
		SchemaVersion: RequestSchemaVersion, Mode: ModeUserScale,
		TargetEnabledMods: 3, FullPluginBudget: 254, LightPluginBudget: 4096,
	})
	if err != nil {
		t.Fatal(err)
	}
	checkIDs(basic.Selected)
	if !basic.ProposalOnly || basic.FormalProfileWrite || basic.ModActivation || basic.LOOTApply || basic.LoadOrderApply || basic.CloudAutoInvocation {
		t.Fatal("basic planning opened an execution boundary")
	}
	request, err := NewAdaptiveCapacityProbeRequest(0, 254, 4096, 0)
	if err != nil {
		t.Fatal(err)
	}
	adaptive, err := PlanAdaptive(profile, catalog, request, adaptiveEvidenceFor(catalog))
	if err != nil {
		t.Fatal(err)
	}
	checkIDs(adaptive.Selected)
	if !adaptive.ProposalOnly || adaptive.RealRuntimeCapacityClaimed || adaptive.FormalProfileWrite || adaptive.ModActivation || adaptive.LOOTApply || adaptive.LoadOrderApply || adaptive.CloudAutoInvocation {
		t.Fatal("adaptive model opened an execution boundary")
	}
	if adaptive.PlanMode != AdaptivePlanModeCapacityProbe || adaptive.RecommendedEnabledModCount != 0 {
		t.Fatal("capacity probe was presented as a recommendation")
	}
}

func TestCommunitySourcePrefixCannotBypassModelGates(t *testing.T) {
	for _, prefix := range []string{"unlisted-community", "nexus"} {
		for _, fault := range []string{"missing-evidence", "missing-dependency", "unreviewed-compatibility", "missing-localization"} {
			t.Run(prefix+"/"+fault, func(t *testing.T) {
				catalog := communityExampleCatalog(t)
				ids := make(map[string]string)
				for _, candidate := range catalog.Candidates {
					ids[candidate.ID] = prefix + ":" + candidate.ID
				}
				for i := range catalog.Candidates {
					candidate := &catalog.Candidates[i]
					candidate.ID = ids[candidate.ID]
					for j, dependency := range candidate.Dependencies {
						candidate.Dependencies[j] = ids[dependency]
					}
				}
				evidence := adaptiveEvidenceFor(catalog)
				switch fault {
				case "missing-evidence":
					evidence = nil
				case "missing-dependency":
					catalog.Candidates[0].Dependencies = []string{prefix + ":missing"}
				case "unreviewed-compatibility":
					evidence[0].RuntimeCompatibilityComplete = false
				case "missing-localization":
					catalog.Candidates[0].PlayerVisibleText = true
					catalog.Candidates[0].ZHTWReady = false
				}
				request, err := NewAdaptiveCapacityProbeRequest(0, 254, 4096, 0)
				if err != nil {
					t.Fatal(err)
				}
				if _, err := PlanAdaptive(testHardware(32), catalog, request, evidence); err == nil {
					t.Fatalf("source prefix %q bypassed %s gate", prefix, fault)
				}
			})
		}
	}
}
