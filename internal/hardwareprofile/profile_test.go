package hardwareprofile

import (
	"strings"
	"testing"
)

func completeRaw() rawProbe {
	return rawProbe{
		OS: rawOS{Caption: "Microsoft Windows 11 Pro", Version: "10.0.26100", BuildNumber: "26100"},
		CPUs: []rawCPU{{
			Name:                      "Synthetic 16-Core CPU",
			NumberOfCores:             16,
			NumberOfLogicalProcessors: 32,
			MaxClockSpeed:             5700,
		}},
		RAM: 64 * 1024 * 1024 * 1024,
		GPUs: []rawGPU{{
			Name:                        "NVIDIA GeForce RTX 5090",
			AdapterRAM:                  4 * 1024 * 1024 * 1024,
			DriverVersion:               "synthetic-wmi",
			CurrentHorizontalResolution: 3840,
			CurrentVerticalResolution:   2160,
			CurrentRefreshRate:          144,
		}},
		Volumes: []rawVolume{
			{DeviceID: "C:", Size: 2 * 1024 * 1024 * 1024 * 1024, FreeSpace: 500 * 1024 * 1024 * 1024},
			{DeviceID: "D:", Size: 4 * 1024 * 1024 * 1024 * 1024, FreeSpace: 2 * 1024 * 1024 * 1024 * 1024},
		},
		Disks:        []rawDisk{{FriendlyName: "Synthetic NVMe", MediaType: "SSD", BusType: "NVMe", Size: 4 * 1024 * 1024 * 1024 * 1024}},
		RegistryVRAM: []rawRegistryVRAM{{Name: "NVIDIA GeForce RTX 5090", VRAMBytes: 32 * 1024 * 1024 * 1024}},
		Nvidia:       []rawNvidia{{Name: "NVIDIA GeForce RTX 5090", MemoryTotalMB: 32768, DriverVersion: "synthetic-nvidia"}},
	}
}

func TestNormalizeHighConfidenceEnvelope(t *testing.T) {
	profile := Normalize(completeRaw(), true)
	if !profile.Complete {
		t.Fatalf("expected complete profile, problems=%v", profile.Problems)
	}
	if profile.Envelope.PrimaryGPUVRAMBytes != 32768*1024*1024 {
		t.Fatalf("unexpected VRAM bytes: %d", profile.Envelope.PrimaryGPUVRAMBytes)
	}
	if profile.Envelope.VRAMConfidence != "HIGH" || profile.Envelope.PlanningMode != "MAXIMIZE_WITH_HIGH_CONFIDENCE_VRAM" {
		t.Fatalf("unexpected VRAM planning mode: %+v", profile.Envelope)
	}
	if profile.Envelope.CPUWorkerBudget != 30 {
		t.Fatalf("unexpected CPU worker budget: %d", profile.Envelope.CPUWorkerBudget)
	}
	if profile.Envelope.DisplayPixelCount != 3840*2160 {
		t.Fatalf("unexpected display pixels: %d", profile.Envelope.DisplayPixelCount)
	}
	if profile.Envelope.LargestFreeVolume != "D:" {
		t.Fatalf("unexpected staging volume: %q", profile.Envelope.LargestFreeVolume)
	}
}

func TestNormalizeUsesRegistryVRAMWithoutNvidiaSMI(t *testing.T) {
	raw := completeRaw()
	raw.Nvidia = nil
	profile := Normalize(raw, false)
	if !profile.Complete {
		t.Fatalf("expected complete registry-backed profile, problems=%v", profile.Problems)
	}
	if profile.Envelope.VRAMConfidence != "HIGH" {
		t.Fatalf("expected HIGH registry VRAM confidence, got %q", profile.Envelope.VRAMConfidence)
	}
	if profile.GPUs[0].VRAMSource != "windows-registry-qwMemorySize" {
		t.Fatalf("unexpected registry VRAM source: %q", profile.GPUs[0].VRAMSource)
	}
}

func TestNormalizeFallsBackConservativelyWithoutHighConfidenceVRAM(t *testing.T) {
	raw := completeRaw()
	raw.Nvidia = nil
	raw.RegistryVRAM = nil
	profile := Normalize(raw, false)
	if !profile.Complete {
		t.Fatalf("expected conservative but complete profile, problems=%v", profile.Problems)
	}
	if profile.Envelope.VRAMConfidence != "LOW" {
		t.Fatalf("expected LOW VRAM confidence, got %q", profile.Envelope.VRAMConfidence)
	}
	if profile.Envelope.PlanningMode != "CONSERVATIVE_UNTIL_VRAM_VERIFIED" {
		t.Fatalf("unexpected planning mode: %q", profile.Envelope.PlanningMode)
	}
	want := uint64(4*1024*1024*1024) * 60 / 100
	if profile.Envelope.VRAMBudgetBytes != want {
		t.Fatalf("unexpected conservative VRAM budget: got %d want %d", profile.Envelope.VRAMBudgetBytes, want)
	}
}

func TestNormalizeFailsClosedWhenVRAMMissing(t *testing.T) {
	raw := completeRaw()
	raw.Nvidia = nil
	raw.RegistryVRAM = nil
	raw.GPUs[0].AdapterRAM = 0
	profile := Normalize(raw, false)
	if profile.Complete {
		t.Fatal("expected incomplete profile")
	}
	joined := strings.Join(profile.Problems, " | ")
	if !strings.Contains(joined, "GPU/VRAM capacity missing") {
		t.Fatalf("expected VRAM problem, got %v", profile.Problems)
	}
}

func TestNormalizeFailsClosedWhenDisplayMissing(t *testing.T) {
	raw := completeRaw()
	raw.GPUs[0].CurrentHorizontalResolution = 0
	raw.GPUs[0].CurrentVerticalResolution = 0
	profile := Normalize(raw, true)
	if profile.Complete {
		t.Fatal("expected incomplete profile")
	}
	if !strings.Contains(strings.Join(profile.Problems, " | "), "display resolution missing") {
		t.Fatalf("expected display problem, got %v", profile.Problems)
	}
}

func TestCollectorSafetyBoundaryIsFailClosed(t *testing.T) {
	profile := Normalize(completeRaw(), true)
	profile.Collector.NetworkCallsMade = true
	if err := EnsureValid(profile); err == nil || !strings.Contains(err.Error(), "collector safety boundary violated") {
		t.Fatalf("expected collector safety failure, got %v", err)
	}
}

func TestNvidiaNameMatchingToleratesVendorWords(t *testing.T) {
	candidate := rawNvidia{Name: "GeForce RTX 5090", MemoryTotalMB: 32768}
	matched, ok := bestNvidiaMatch("NVIDIA GeForce RTX 5090 Graphics GPU", map[string]rawNvidia{
		normalizeName(candidate.Name): candidate,
	})
	if !ok || matched.MemoryTotalMB != candidate.MemoryTotalMB {
		t.Fatalf("expected NVIDIA match, got %+v %v", matched, ok)
	}
}
