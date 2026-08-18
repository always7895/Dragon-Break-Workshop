package modlistplanner

import (
	"errors"
	"fmt"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/hardwareprofile"
)

func testHardware(logical int) hardwareprofile.Profile {
	if logical < 4 {
		logical = 4
	}
	const gib = uint64(1024 * 1024 * 1024)
	return hardwareprofile.Profile{
		SchemaVersion: hardwareprofile.SchemaVersion,
		Collector: hardwareprofile.CollectorInfo{
			Platform:          "windows",
			ReadOnly:          true,
			NetworkCallsMade:  false,
			CloudCallsMade:    false,
			CredentialRead:    false,
			GameOrMO2Writes:   false,
			PowerShellCIMUsed: true,
		},
		OS:  hardwareprofile.OSInfo{Caption: "Synthetic Windows", Version: "10.0", BuildNumber: "26100"},
		CPU: hardwareprofile.CPUInfo{Name: "Synthetic CPU", PhysicalCores: logical / 2, LogicalProcessors: logical},
		RAM: hardwareprofile.RAMInfo{TotalBytes: 512 * gib},
		GPUs: []hardwareprofile.GPUInfo{{
			Name:             "Synthetic GPU",
			VRAMBytes:        128 * gib,
			VRAMSource:       "synthetic-test",
			VRAMConfidence:   "HIGH",
			Dedicated:        true,
			HardwareDetected: true,
		}},
		Displays: []hardwareprofile.DisplayInfo{{
			AdapterName:    "Synthetic GPU",
			Width:          3840,
			Height:         2160,
			RefreshRateHz:  144,
			PixelCount:     3840 * 2160,
			ResolutionSeen: true,
		}},
		Volumes: []hardwareprofile.VolumeInfo{{DeviceID: "D:", SizeBytes: 8 * 1024 * gib, FreeBytes: 6 * 1024 * gib}},
		Envelope: hardwareprofile.PerformanceEnvelope{
			PrimaryGPUName:         "Synthetic GPU",
			PrimaryGPUVRAMBytes:    128 * gib,
			VRAMBudgetBytes:        100 * gib,
			VRAMConfidence:         "HIGH",
			RAMWorkingSetBytes:     350 * gib,
			StorageStagingBytes:    4 * 1024 * gib,
			LargestFreeVolume:      "D:",
			CPUWorkerBudget:        logical - 2,
			DisplayPixelCount:      3840 * 2160,
			PlanningMode:           "MAXIMIZE_WITH_HIGH_CONFIDENCE_VRAM",
			MaxPerformancePlanSafe: true,
		},
		Complete: true,
	}
}

func syntheticCatalog(count int) Catalog {
	candidates := make([]Candidate, 0, count)
	for i := 0; i < count; i++ {
		candidates = append(candidates, Candidate{
			ID:                fmt.Sprintf("mod-%04d", i),
			Name:              fmt.Sprintf("Synthetic Mod %04d", i),
			QualityScore:      1000 - (i % 100),
			VRAMBytes:         1024,
			RAMBytes:          1024,
			InstallBytes:      4096,
			CPULoadWeight:     1,
			PluginClass:       PluginNone,
			PlayerVisibleText: true,
			ZHTWReady:         true,
		})
	}
	return Catalog{SchemaVersion: CatalogSchemaVersion, Candidates: candidates}
}

func TestInitialModeSelectsWithin850To1050Baseline(t *testing.T) {
	proposal, err := Plan(testHardware(32), syntheticCatalog(1100), Request{
		SchemaVersion:     RequestSchemaVersion,
		Mode:              ModeInitial,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	})
	if err != nil {
		t.Fatal(err)
	}
	if proposal.EnabledModCount != InitialEnabledModMax {
		t.Fatalf("expected %d initial enabled mods, got %d", InitialEnabledModMax, proposal.EnabledModCount)
	}
	if proposal.MinimumEnabledMods != InitialEnabledModMin || proposal.TargetEnabledMods != InitialEnabledModMax {
		t.Fatalf("unexpected initial range: %+v", proposal)
	}
	if !proposal.ProposalOnly || proposal.FormalProfileWrite || proposal.ModActivation || proposal.LOOTApply || proposal.LoadOrderApply || proposal.CloudAutoInvocation {
		t.Fatalf("proposal safety boundary changed: %+v", proposal)
	}
}

func TestUserScaleSupports3000EnabledModsWithoutHardCap(t *testing.T) {
	proposal, err := Plan(testHardware(64), syntheticCatalog(3200), Request{
		SchemaVersion:     RequestSchemaVersion,
		Mode:              ModeUserScale,
		TargetEnabledMods: 3000,
		FullPluginBudget:  254,
		LightPluginBudget: 4096,
	})
	if err != nil {
		t.Fatal(err)
	}
	if proposal.EnabledModCount != 3000 {
		t.Fatalf("expected 3000 enabled mods, got %d", proposal.EnabledModCount)
	}
}

func TestPluginBudgetIsSeparateFromEnabledModCount(t *testing.T) {
	catalog := syntheticCatalog(20)
	for i := range catalog.Candidates {
		catalog.Candidates[i].PluginClass = PluginFull
	}
	_, err := Plan(testHardware(32), catalog, Request{
		SchemaVersion:     RequestSchemaVersion,
		Mode:              ModeUserScale,
		TargetEnabledMods: 20,
		FullPluginBudget:  10,
		LightPluginBudget: 0,
	})
	if err == nil || !errors.Is(err, ErrPlanInfeasible) {
		t.Fatalf("expected plugin-budget infeasibility, got %v", err)
	}
}

func TestPlayerVisibleModWithoutZHTWIsBlocked(t *testing.T) {
	catalog := syntheticCatalog(2)
	catalog.Candidates[0].ZHTWReady = false
	_, err := Plan(testHardware(32), catalog, Request{
		SchemaVersion:     RequestSchemaVersion,
		Mode:              ModeUserScale,
		TargetEnabledMods: 2,
		FullPluginBudget:  10,
		LightPluginBudget: 10,
	})
	if err == nil || !strings.Contains(err.Error(), "only 1 fit") {
		t.Fatalf("expected zh-TW readiness to block exact user-scale target, got %v", err)
	}
}

func TestDependencyClosureIsSelectedTogether(t *testing.T) {
	catalog := Catalog{SchemaVersion: CatalogSchemaVersion, Candidates: []Candidate{
		{ID: "framework", Name: "Framework", QualityScore: 100, PluginClass: PluginNone, ZHTWReady: true},
		{ID: "feature", Name: "Feature", Dependencies: []string{"framework"}, QualityScore: 1000, PluginClass: PluginLight, PlayerVisibleText: true, ZHTWReady: true},
	}}
	proposal, err := Plan(testHardware(32), catalog, Request{
		SchemaVersion:     RequestSchemaVersion,
		Mode:              ModeUserScale,
		TargetEnabledMods: 2,
		FullPluginBudget:  0,
		LightPluginBudget: 1,
	})
	if err != nil {
		t.Fatal(err)
	}
	if proposal.EnabledModCount != 2 || proposal.LightPluginCount != 1 {
		t.Fatalf("dependency closure not selected: %+v", proposal)
	}
}

func TestCatalogRejectsMissingDependencyAndCycles(t *testing.T) {
	missing := Catalog{SchemaVersion: CatalogSchemaVersion, Candidates: []Candidate{{
		ID: "a", Name: "A", Dependencies: []string{"missing"}, PluginClass: PluginNone, ZHTWReady: true,
	}}}
	if _, err := Plan(testHardware(32), missing, Request{SchemaVersion: RequestSchemaVersion, Mode: ModeUserScale, TargetEnabledMods: 1}); err == nil || !strings.Contains(err.Error(), "missing dependency") {
		t.Fatalf("expected missing dependency failure, got %v", err)
	}

	cycle := Catalog{SchemaVersion: CatalogSchemaVersion, Candidates: []Candidate{
		{ID: "a", Name: "A", Dependencies: []string{"b"}, PluginClass: PluginNone, ZHTWReady: true},
		{ID: "b", Name: "B", Dependencies: []string{"a"}, PluginClass: PluginNone, ZHTWReady: true},
	}}
	if _, err := Plan(testHardware(32), cycle, Request{SchemaVersion: RequestSchemaVersion, Mode: ModeUserScale, TargetEnabledMods: 2}); err == nil || !strings.Contains(err.Error(), "dependency cycle") {
		t.Fatalf("expected cycle failure, got %v", err)
	}
}

func TestConflictsAreFailClosed(t *testing.T) {
	catalog := Catalog{SchemaVersion: CatalogSchemaVersion, Candidates: []Candidate{
		{ID: "a", Name: "A", Conflicts: []string{"b"}, QualityScore: 1000, PluginClass: PluginNone, ZHTWReady: true},
		{ID: "b", Name: "B", QualityScore: 999, PluginClass: PluginNone, ZHTWReady: true},
	}}
	_, err := Plan(testHardware(32), catalog, Request{
		SchemaVersion:     RequestSchemaVersion,
		Mode:              ModeUserScale,
		TargetEnabledMods: 2,
	})
	if err == nil || !errors.Is(err, ErrPlanInfeasible) {
		t.Fatalf("expected conflict infeasibility, got %v", err)
	}
}

func TestResourceBudgetsFailClosed(t *testing.T) {
	catalog := syntheticCatalog(1)
	catalog.Candidates[0].VRAMBytes = testHardware(32).Envelope.VRAMBudgetBytes + 1
	_, err := Plan(testHardware(32), catalog, Request{
		SchemaVersion:     RequestSchemaVersion,
		Mode:              ModeUserScale,
		TargetEnabledMods: 1,
	})
	if err == nil || !errors.Is(err, ErrPlanInfeasible) {
		t.Fatalf("expected resource infeasibility, got %v", err)
	}
}

func TestInitialModeRejectsManualCountOverride(t *testing.T) {
	_, err := Plan(testHardware(32), syntheticCatalog(1100), Request{
		SchemaVersion:     RequestSchemaVersion,
		Mode:              ModeInitial,
		TargetEnabledMods: 900,
	})
	if err == nil || !strings.Contains(err.Error(), "does not accept manual count overrides") {
		t.Fatalf("expected initial range contract failure, got %v", err)
	}
}

func TestBindInputHashes(t *testing.T) {
	proposal := Proposal{}
	BindInputHashes(&proposal, []byte("hardware"), []byte("catalog"), []byte("request"))
	for label, value := range map[string]string{
		"hardware": proposal.HardwareProfileSHA,
		"catalog":  proposal.CatalogSHA,
		"request":  proposal.RequestSHA,
	} {
		if len(value) != 64 || value != strings.ToUpper(value) {
			t.Fatalf("%s binding is not uppercase SHA-256: %q", label, value)
		}
	}
}
