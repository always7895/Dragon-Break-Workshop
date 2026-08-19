package proposalpipeline

import (
	"encoding/json"
	"fmt"
	"testing"

	"skyrimmodops/supervisor/internal/candidateintake"
	"skyrimmodops/supervisor/internal/hardwareprofile"
	"skyrimmodops/supervisor/internal/modlistplanner"
)

func TestBuildInitialProposalFromReadyIntake(t *testing.T) {
	profile := validProfile()
	intake := readyIntake(900)
	request := modlistplanner.Request{
		SchemaVersion:     modlistplanner.RequestSchemaVersion,
		Mode:              modlistplanner.ModeInitial,
		FullPluginBudget:  0,
		LightPluginBudget: 0,
	}

	result, err := Build(mustJSON(t, profile), mustJSON(t, intake), mustJSON(t, request))
	if err != nil {
		t.Fatalf("Build() error = %v", err)
	}
	if result.SchemaVersion != SchemaVersion || !result.ProposalOnly || result.ProviderCallsMade {
		t.Fatalf("unexpected result safety state: %+v", result)
	}
	if result.Proposal.EnabledModCount != 900 {
		t.Fatalf("enabled_mod_count = %d, want 900", result.Proposal.EnabledModCount)
	}
	if result.Proposal.TargetEnabledMods != modlistplanner.InitialEnabledModMax || result.Proposal.MinimumEnabledMods != modlistplanner.InitialEnabledModMin {
		t.Fatalf("unexpected initial range: target=%d minimum=%d", result.Proposal.TargetEnabledMods, result.Proposal.MinimumEnabledMods)
	}
	if result.HardwareProfileSHA256 == "" || result.CandidateIntakeSHA256 == "" || result.PlanRequestSHA256 == "" {
		t.Fatal("pipeline input hashes must be populated")
	}
	if result.Proposal.HardwareProfileSHA == "" || result.Proposal.CatalogSHA == "" || result.Proposal.RequestSHA == "" {
		t.Fatal("planner input hashes must be populated")
	}
}

func TestBuildRejectsIncompleteIntake(t *testing.T) {
	intake := readyIntake(900)
	intake.CatalogReady = false
	_, err := Build(mustJSON(t, validProfile()), mustJSON(t, intake), mustJSON(t, modlistplanner.Request{
		SchemaVersion: modlistplanner.RequestSchemaVersion,
		Mode:          modlistplanner.ModeInitial,
	}))
	if err == nil {
		t.Fatal("Build() accepted non-ready candidate intake")
	}
}

func TestBuildRejectsOpenActionBoundary(t *testing.T) {
	intake := readyIntake(900)
	intake.DownloadAuthorized = true
	_, err := Build(mustJSON(t, validProfile()), mustJSON(t, intake), mustJSON(t, modlistplanner.Request{
		SchemaVersion: modlistplanner.RequestSchemaVersion,
		Mode:          modlistplanner.ModeInitial,
	}))
	if err == nil {
		t.Fatal("Build() accepted open candidate-intake action boundary")
	}
}

func readyIntake(count int) candidateintake.Result {
	candidates := make([]modlistplanner.Candidate, 0, count)
	for i := 1; i <= count; i++ {
		candidates = append(candidates, modlistplanner.Candidate{
			ID:            fmt.Sprintf("nexus:skyrimspecialedition:%d", i),
			Name:          fmt.Sprintf("Candidate %d", i),
			QualityScore:  1000 - i%100,
			VRAMBytes:     1,
			RAMBytes:      1,
			InstallBytes:  1,
			CPULoadWeight: 1,
			PluginClass:   modlistplanner.PluginNone,
		})
	}
	return candidateintake.Result{
		SchemaVersion: candidateintake.SchemaVersion,
		Provider:      candidateintake.ProviderNexus,
		GameDomain:    "skyrimspecialedition",
		Catalog: modlistplanner.Catalog{
			SchemaVersion: modlistplanner.CatalogSchemaVersion,
			Candidates:    candidates,
		},
		CatalogReady: true,
		ProposalOnly: true,
	}
}

func validProfile() hardwareprofile.Profile {
	return hardwareprofile.Profile{
		SchemaVersion: hardwareprofile.SchemaVersion,
		Collector: hardwareprofile.CollectorInfo{
			Platform: "windows",
			ReadOnly: true,
		},
		OS:       hardwareprofile.OSInfo{Version: "10.0", BuildNumber: "26100"},
		CPU:      hardwareprofile.CPUInfo{Name: "Test CPU", PhysicalCores: 16, LogicalProcessors: 32},
		RAM:      hardwareprofile.RAMInfo{TotalBytes: 64 << 30},
		GPUs:     []hardwareprofile.GPUInfo{{Name: "Test GPU", VRAMBytes: 32 << 30, VRAMConfidence: "HIGH"}},
		Displays: []hardwareprofile.DisplayInfo{{Width: 3840, Height: 2160, PixelCount: 3840 * 2160, ResolutionSeen: true}},
		Volumes:  []hardwareprofile.VolumeInfo{{DeviceID: "V:", SizeBytes: 2 << 40, FreeBytes: 1 << 40}},
		Envelope: hardwareprofile.PerformanceEnvelope{
			PrimaryGPUName:         "Test GPU",
			PrimaryGPUVRAMBytes:    32 << 30,
			VRAMBudgetBytes:        24 << 30,
			VRAMConfidence:         "HIGH",
			RAMWorkingSetBytes:     44 << 30,
			StorageStagingBytes:    800 << 30,
			LargestFreeVolume:      "V:",
			CPUWorkerBudget:        30,
			DisplayPixelCount:      3840 * 2160,
			PlanningMode:           "MAXIMIZE_WITH_HIGH_CONFIDENCE_VRAM",
			MaxPerformancePlanSafe: true,
		},
		Complete: true,
	}
}

func mustJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return data
}
