package candidateintake

import (
	"testing"

	"skyrimmodops/supervisor/internal/modlistplanner"
	"skyrimmodops/supervisor/internal/nexusdiscovery"
)

func TestPromoteProducesPlannerCompatibleDeterministicCatalog(t *testing.T) {
	discovery := safeDiscovery(
		nexusdiscovery.Mod{GameScopedID: 20, Name: "Second", SourceAPI: "v3"},
		nexusdiscovery.Mod{GameScopedID: 10, Name: "First", SourceAPI: "v3"},
	)
	enrichments := EnrichmentSet{
		SchemaVersion: SchemaVersion,
		GameDomain:    nexusdiscovery.DefaultGameDomain,
		Records: []Enrichment{
			completeEnrichment(20, []int64{10}),
			completeEnrichment(10, nil),
		},
	}

	result, err := Promote(discovery, enrichments)
	if err != nil {
		t.Fatal(err)
	}
	if !result.CatalogReady || len(result.Catalog.Candidates) != 2 || len(result.Rejected) != 0 {
		t.Fatalf("unexpected promotion result: %#v", result)
	}
	if got := result.Catalog.Candidates[0].ID; got != "nexus:skyrimspecialedition:10" {
		t.Fatalf("catalog is not deterministic: first id=%q", got)
	}
	if got := result.Catalog.Candidates[1].Dependencies; len(got) != 1 || got[0] != "nexus:skyrimspecialedition:10" {
		t.Fatalf("dependency was not normalized: %#v", got)
	}
	if !result.ProposalOnly || result.DownloadAuthorized || result.FormalProfileWrite || result.ModActivation || result.LOOTApply || result.LoadOrderApply || result.CloudAutomaticInvocation {
		t.Fatal("promotion opened a forbidden action boundary")
	}
}

func TestPromoteRejectsMissingEnrichmentWithoutPromotingIt(t *testing.T) {
	discovery := safeDiscovery(
		nexusdiscovery.Mod{GameScopedID: 1, Name: "One", SourceAPI: "v3"},
		nexusdiscovery.Mod{GameScopedID: 2, Name: "Two", SourceAPI: "v3"},
	)
	set := EnrichmentSet{SchemaVersion: SchemaVersion, GameDomain: nexusdiscovery.DefaultGameDomain, Records: []Enrichment{completeEnrichment(1, nil)}}

	result, err := Promote(discovery, set)
	if err != nil {
		t.Fatal(err)
	}
	if result.CatalogReady || len(result.Catalog.Candidates) != 1 || len(result.Rejected) != 1 || result.Rejected[0].GameScopedID != 2 || result.Rejected[0].Reason != ReasonMissingEnrichment {
		t.Fatalf("unexpected result: %#v", result)
	}
}

func TestPromoteRejectsPlayerVisibleCandidateWithoutZHTW(t *testing.T) {
	discovery := safeDiscovery(nexusdiscovery.Mod{GameScopedID: 1, Name: "Visible", SourceAPI: "v3"})
	record := completeEnrichment(1, nil)
	record.PlayerVisibleText = true
	record.ZHTWReady = false
	set := EnrichmentSet{SchemaVersion: SchemaVersion, GameDomain: nexusdiscovery.DefaultGameDomain, Records: []Enrichment{record}}

	result, err := Promote(discovery, set)
	if err != nil {
		t.Fatal(err)
	}
	if result.CatalogReady || len(result.Catalog.Candidates) != 0 || len(result.Rejected) != 1 || result.Rejected[0].Reason != ReasonLocalizationNotReady {
		t.Fatalf("unexpected result: %#v", result)
	}
}

func TestPromoteCascadesReferenceFailureClosed(t *testing.T) {
	discovery := safeDiscovery(
		nexusdiscovery.Mod{GameScopedID: 1, Name: "Dependency", SourceAPI: "v3"},
		nexusdiscovery.Mod{GameScopedID: 2, Name: "Dependent", SourceAPI: "v3"},
	)
	dependent := completeEnrichment(2, []int64{1})
	set := EnrichmentSet{SchemaVersion: SchemaVersion, GameDomain: nexusdiscovery.DefaultGameDomain, Records: []Enrichment{dependent}}

	result, err := Promote(discovery, set)
	if err != nil {
		t.Fatal(err)
	}
	if result.CatalogReady || len(result.Catalog.Candidates) != 0 || len(result.Rejected) != 2 {
		t.Fatalf("unexpected result: %#v", result)
	}
	if result.Rejected[0].Reason != ReasonMissingEnrichment || result.Rejected[1].Reason != ReasonReferenceNotPromoted {
		t.Fatalf("unexpected rejection cascade: %#v", result.Rejected)
	}
}

func TestPromoteRejectsDependencyCycle(t *testing.T) {
	discovery := safeDiscovery(
		nexusdiscovery.Mod{GameScopedID: 1, Name: "One", SourceAPI: "v3"},
		nexusdiscovery.Mod{GameScopedID: 2, Name: "Two", SourceAPI: "v3"},
	)
	one := completeEnrichment(1, []int64{2})
	two := completeEnrichment(2, []int64{1})
	set := EnrichmentSet{SchemaVersion: SchemaVersion, GameDomain: nexusdiscovery.DefaultGameDomain, Records: []Enrichment{one, two}}

	result, err := Promote(discovery, set)
	if err != nil {
		t.Fatal(err)
	}
	if result.CatalogReady || len(result.Catalog.Candidates) != 0 || len(result.Rejected) != 2 {
		t.Fatalf("unexpected result: %#v", result)
	}
	if result.Rejected[0].Reason != ReasonDependencyCycle || result.Rejected[1].Reason != ReasonDependencyCycle {
		t.Fatalf("unexpected cycle rejection: %#v", result.Rejected)
	}
}

func TestPromoteRejectsUnsafeDiscovery(t *testing.T) {
	discovery := safeDiscovery(nexusdiscovery.Mod{GameScopedID: 1, Name: "One", SourceAPI: "v3"})
	discovery.DownloadAuthorized = true
	set := EnrichmentSet{SchemaVersion: SchemaVersion, GameDomain: nexusdiscovery.DefaultGameDomain}
	if _, err := Promote(discovery, set); err == nil {
		t.Fatal("expected unsafe discovery to fail closed")
	}
}

func TestPromoteRejectsUndiscoveredReference(t *testing.T) {
	discovery := safeDiscovery(nexusdiscovery.Mod{GameScopedID: 1, Name: "One", SourceAPI: "v3"})
	record := completeEnrichment(1, []int64{99})
	set := EnrichmentSet{SchemaVersion: SchemaVersion, GameDomain: nexusdiscovery.DefaultGameDomain, Records: []Enrichment{record}}

	result, err := Promote(discovery, set)
	if err != nil {
		t.Fatal(err)
	}
	if len(result.Rejected) != 1 || result.Rejected[0].Reason != ReasonReferenceNotDiscovered {
		t.Fatalf("unexpected result: %#v", result)
	}
}

func safeDiscovery(mods ...nexusdiscovery.Mod) nexusdiscovery.Discovery {
	return nexusdiscovery.Discovery{
		SchemaVersion: nexusdiscovery.SchemaVersion,
		Provider:      nexusdiscovery.ProviderNexusMods,
		GameDomain:    nexusdiscovery.DefaultGameDomain,
		Mode:          nexusdiscovery.ModeTrending,
		SourceAPI:     "v3",
		Mods:          mods,
		ProposalOnly:  true,
	}
}

func completeEnrichment(id int64, dependencies []int64) Enrichment {
	return Enrichment{
		GameScopedID:      id,
		Dependencies:      dependencies,
		QualityScore:      900,
		VRAMBytes:         1024,
		RAMBytes:          2048,
		InstallBytes:      4096,
		CPULoadWeight:     1,
		PluginClass:       modlistplanner.PluginLight,
		PlayerVisibleText: false,
		ZHTWReady:         false,
		ReviewComplete:    true,
	}
}
