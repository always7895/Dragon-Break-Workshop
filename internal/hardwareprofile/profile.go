package hardwareprofile

import (
	"errors"
	"fmt"
	"math"
	"sort"
	"strings"
)

const SchemaVersion = "modops.hardware-capability-profile.v1"

var ErrUnsupportedPlatform = errors.New("hardware capability collection is supported only on Windows")

type Profile struct {
	SchemaVersion string              `json:"schema_version"`
	Collector     CollectorInfo       `json:"collector"`
	OS            OSInfo              `json:"os"`
	CPU           CPUInfo             `json:"cpu"`
	RAM           RAMInfo             `json:"ram"`
	GPUs          []GPUInfo           `json:"gpus"`
	Displays      []DisplayInfo       `json:"displays"`
	Volumes       []VolumeInfo        `json:"fixed_volumes"`
	Disks         []DiskInfo          `json:"physical_disks,omitempty"`
	Envelope      PerformanceEnvelope `json:"performance_envelope"`
	Complete      bool                `json:"complete"`
	Problems      []string            `json:"problems,omitempty"`
}

type CollectorInfo struct {
	Platform          string `json:"platform"`
	ReadOnly          bool   `json:"read_only"`
	NetworkCallsMade  bool   `json:"network_calls_made"`
	CloudCallsMade    bool   `json:"cloud_calls_made"`
	CredentialRead    bool   `json:"credential_material_read"`
	GameOrMO2Writes   bool   `json:"game_or_mo2_writes"`
	PowerShellCIMUsed bool   `json:"powershell_cim_used"`
	NvidiaSMIUsed     bool   `json:"nvidia_smi_used"`
}

type OSInfo struct {
	Caption     string `json:"caption"`
	Version     string `json:"version"`
	BuildNumber string `json:"build_number"`
}

type CPUInfo struct {
	Name              string `json:"name"`
	PhysicalCores     int    `json:"physical_cores"`
	LogicalProcessors int    `json:"logical_processors"`
	MaxClockMHz       int    `json:"max_clock_mhz,omitempty"`
}

type RAMInfo struct {
	TotalBytes uint64 `json:"total_bytes"`
}

type GPUInfo struct {
	Name             string `json:"name"`
	VRAMBytes        uint64 `json:"vram_bytes"`
	VRAMSource       string `json:"vram_source"`
	VRAMConfidence   string `json:"vram_confidence"`
	DriverVersion    string `json:"driver_version,omitempty"`
	AdapterRAMHint   uint64 `json:"adapter_ram_hint_bytes,omitempty"`
	Dedicated        bool   `json:"dedicated"`
	HardwareDetected bool   `json:"hardware_detected"`
}

type DisplayInfo struct {
	AdapterName    string `json:"adapter_name"`
	Width          int    `json:"width"`
	Height         int    `json:"height"`
	RefreshRateHz  int    `json:"refresh_rate_hz"`
	PixelCount     uint64 `json:"pixel_count"`
	ResolutionSeen bool   `json:"resolution_seen"`
}

type VolumeInfo struct {
	DeviceID   string `json:"device_id"`
	VolumeName string `json:"volume_name,omitempty"`
	SizeBytes  uint64 `json:"size_bytes"`
	FreeBytes  uint64 `json:"free_bytes"`
}

type DiskInfo struct {
	FriendlyName string `json:"friendly_name"`
	MediaType    string `json:"media_type,omitempty"`
	BusType      string `json:"bus_type,omitempty"`
	SizeBytes    uint64 `json:"size_bytes"`
}

type PerformanceEnvelope struct {
	PrimaryGPUName         string `json:"primary_gpu_name"`
	PrimaryGPUVRAMBytes    uint64 `json:"primary_gpu_vram_bytes"`
	VRAMBudgetBytes        uint64 `json:"vram_asset_budget_bytes"`
	VRAMConfidence         string `json:"vram_confidence"`
	RAMWorkingSetBytes     uint64 `json:"ram_working_set_budget_bytes"`
	StorageStagingBytes    uint64 `json:"storage_staging_budget_bytes"`
	LargestFreeVolume      string `json:"largest_free_volume"`
	CPUWorkerBudget        int    `json:"cpu_worker_budget"`
	DisplayPixelCount      uint64 `json:"display_pixel_count"`
	PlanningMode           string `json:"planning_mode"`
	MaxPerformancePlanSafe bool   `json:"max_performance_plan_safe"`
}

type rawProbe struct {
	OS           rawOS             `json:"os"`
	CPUs         []rawCPU          `json:"cpus"`
	RAM          uint64            `json:"ram_bytes"`
	GPUs         []rawGPU          `json:"gpus"`
	Volumes      []rawVolume       `json:"fixed_volumes"`
	Disks        []rawDisk         `json:"physical_disks"`
	Nvidia       []rawNvidia       `json:"nvidia"`
	RegistryVRAM []rawRegistryVRAM `json:"registry_vram"`
}

type rawOS struct {
	Caption     string `json:"Caption"`
	Version     string `json:"Version"`
	BuildNumber string `json:"BuildNumber"`
}

type rawCPU struct {
	Name                      string `json:"Name"`
	NumberOfCores             int    `json:"NumberOfCores"`
	NumberOfLogicalProcessors int    `json:"NumberOfLogicalProcessors"`
	MaxClockSpeed             int    `json:"MaxClockSpeed"`
}

type rawGPU struct {
	Name                        string `json:"Name"`
	AdapterRAM                  uint64 `json:"AdapterRAM"`
	DriverVersion               string `json:"DriverVersion"`
	CurrentHorizontalResolution int    `json:"CurrentHorizontalResolution"`
	CurrentVerticalResolution   int    `json:"CurrentVerticalResolution"`
	CurrentRefreshRate          int    `json:"CurrentRefreshRate"`
}

type rawVolume struct {
	DeviceID   string `json:"DeviceID"`
	VolumeName string `json:"VolumeName"`
	Size       uint64 `json:"Size"`
	FreeSpace  uint64 `json:"FreeSpace"`
}

type rawDisk struct {
	FriendlyName string `json:"FriendlyName"`
	MediaType    string `json:"MediaType"`
	BusType      string `json:"BusType"`
	Size         uint64 `json:"Size"`
}

type rawNvidia struct {
	Name          string `json:"name"`
	MemoryTotalMB uint64 `json:"memory_total_mb"`
	DriverVersion string `json:"driver_version"`
}

type rawRegistryVRAM struct {
	Name      string `json:"name"`
	VRAMBytes uint64 `json:"vram_bytes"`
}

func Normalize(raw rawProbe, nvidiaSMIUsed bool) Profile {
	profile := Profile{
		SchemaVersion: SchemaVersion,
		Collector: CollectorInfo{
			Platform:          "windows",
			ReadOnly:          true,
			NetworkCallsMade:  false,
			CloudCallsMade:    false,
			CredentialRead:    false,
			GameOrMO2Writes:   false,
			PowerShellCIMUsed: true,
			NvidiaSMIUsed:     nvidiaSMIUsed,
		},
		OS: OSInfo{
			Caption:     strings.TrimSpace(raw.OS.Caption),
			Version:     strings.TrimSpace(raw.OS.Version),
			BuildNumber: strings.TrimSpace(raw.OS.BuildNumber),
		},
		RAM: RAMInfo{TotalBytes: raw.RAM},
	}

	for _, cpu := range raw.CPUs {
		name := strings.TrimSpace(cpu.Name)
		if profile.CPU.Name == "" && name != "" {
			profile.CPU.Name = name
		}
		profile.CPU.PhysicalCores += positive(cpu.NumberOfCores)
		profile.CPU.LogicalProcessors += positive(cpu.NumberOfLogicalProcessors)
		if cpu.MaxClockSpeed > profile.CPU.MaxClockMHz {
			profile.CPU.MaxClockMHz = cpu.MaxClockSpeed
		}
	}

	registryByName := make(map[string]rawRegistryVRAM, len(raw.RegistryVRAM))
	for _, gpu := range raw.RegistryVRAM {
		if gpu.VRAMBytes == 0 {
			continue
		}
		registryByName[normalizeName(gpu.Name)] = gpu
	}

	nvidiaByName := make(map[string]rawNvidia, len(raw.Nvidia))
	for _, gpu := range raw.Nvidia {
		if gpu.MemoryTotalMB == 0 {
			continue
		}
		nvidiaByName[normalizeName(gpu.Name)] = gpu
	}

	for _, gpu := range raw.GPUs {
		name := strings.TrimSpace(gpu.Name)
		if name == "" {
			continue
		}
		info := GPUInfo{
			Name:             name,
			DriverVersion:    strings.TrimSpace(gpu.DriverVersion),
			AdapterRAMHint:   gpu.AdapterRAM,
			HardwareDetected: true,
			VRAMBytes:        gpu.AdapterRAM,
			VRAMSource:       "win32_videocontroller",
			VRAMConfidence:   "LOW",
		}
		if registry, ok := bestRegistryMatch(name, registryByName); ok {
			info.VRAMBytes = registry.VRAMBytes
			info.VRAMSource = "windows-registry-qwMemorySize"
			info.VRAMConfidence = "HIGH"
		}
		if nv, ok := bestNvidiaMatch(name, nvidiaByName); ok {
			info.VRAMBytes = nv.MemoryTotalMB * 1024 * 1024
			info.VRAMSource = "nvidia-smi"
			info.VRAMConfidence = "HIGH"
			info.Dedicated = true
			if strings.TrimSpace(nv.DriverVersion) != "" {
				info.DriverVersion = strings.TrimSpace(nv.DriverVersion)
			}
		}
		profile.GPUs = append(profile.GPUs, info)

		if gpu.CurrentHorizontalResolution > 0 && gpu.CurrentVerticalResolution > 0 {
			width := gpu.CurrentHorizontalResolution
			height := gpu.CurrentVerticalResolution
			profile.Displays = append(profile.Displays, DisplayInfo{
				AdapterName:    name,
				Width:          width,
				Height:         height,
				RefreshRateHz:  positive(gpu.CurrentRefreshRate),
				PixelCount:     uint64(width) * uint64(height),
				ResolutionSeen: true,
			})
		}
	}

	for _, volume := range raw.Volumes {
		device := strings.TrimSpace(volume.DeviceID)
		if device == "" || volume.Size == 0 {
			continue
		}
		free := volume.FreeSpace
		if free > volume.Size {
			free = volume.Size
		}
		profile.Volumes = append(profile.Volumes, VolumeInfo{
			DeviceID:   device,
			VolumeName: strings.TrimSpace(volume.VolumeName),
			SizeBytes:  volume.Size,
			FreeBytes:  free,
		})
	}

	for _, disk := range raw.Disks {
		if disk.Size == 0 && strings.TrimSpace(disk.FriendlyName) == "" {
			continue
		}
		profile.Disks = append(profile.Disks, DiskInfo{
			FriendlyName: strings.TrimSpace(disk.FriendlyName),
			MediaType:    strings.TrimSpace(disk.MediaType),
			BusType:      strings.TrimSpace(disk.BusType),
			SizeBytes:    disk.Size,
		})
	}

	sort.Slice(profile.Volumes, func(i, j int) bool { return profile.Volumes[i].DeviceID < profile.Volumes[j].DeviceID })
	sort.Slice(profile.GPUs, func(i, j int) bool {
		if profile.GPUs[i].VRAMBytes == profile.GPUs[j].VRAMBytes {
			return profile.GPUs[i].Name < profile.GPUs[j].Name
		}
		return profile.GPUs[i].VRAMBytes > profile.GPUs[j].VRAMBytes
	})

	profile.Envelope = DeriveEnvelope(profile)
	profile.Problems = Validate(profile)
	profile.Complete = len(profile.Problems) == 0
	return profile
}

func Validate(profile Profile) []string {
	var problems []string
	if profile.SchemaVersion != SchemaVersion {
		problems = append(problems, "unexpected schema version")
	}
	if profile.Collector.Platform != "windows" || !profile.Collector.ReadOnly {
		problems = append(problems, "collector must be read-only Windows probe")
	}
	if profile.Collector.NetworkCallsMade || profile.Collector.CloudCallsMade || profile.Collector.CredentialRead || profile.Collector.GameOrMO2Writes {
		problems = append(problems, "collector safety boundary violated")
	}
	if strings.TrimSpace(profile.OS.Version) == "" || strings.TrimSpace(profile.OS.BuildNumber) == "" {
		problems = append(problems, "Windows version/build missing")
	}
	if strings.TrimSpace(profile.CPU.Name) == "" || profile.CPU.PhysicalCores <= 0 || profile.CPU.LogicalProcessors <= 0 {
		problems = append(problems, "CPU identity/core capacity missing")
	}
	if profile.RAM.TotalBytes == 0 {
		problems = append(problems, "system RAM capacity missing")
	}
	if len(profile.GPUs) == 0 || profile.GPUs[0].VRAMBytes == 0 {
		problems = append(problems, "GPU/VRAM capacity missing")
	}
	if len(profile.Displays) == 0 || maxDisplayPixels(profile.Displays) == 0 {
		problems = append(problems, "display resolution missing")
	}
	if len(profile.Volumes) == 0 || maxFreeVolume(profile.Volumes).FreeBytes == 0 {
		problems = append(problems, "fixed-volume free-space capacity missing")
	}
	if !profile.Envelope.MaxPerformancePlanSafe {
		problems = append(problems, "performance envelope is not safe for max-performance planning")
	}
	return problems
}

func DeriveEnvelope(profile Profile) PerformanceEnvelope {
	envelope := PerformanceEnvelope{PlanningMode: "INCOMPLETE_FAIL_CLOSED"}
	if profile.CPU.LogicalProcessors > 0 {
		workers := profile.CPU.LogicalProcessors - 2
		if workers < 1 {
			workers = 1
		}
		if workers > 16 {
			workers = 16
		}
		envelope.CPUWorkerBudget = workers
	}
	if profile.RAM.TotalBytes > 0 {
		envelope.RAMWorkingSetBytes = fraction(profile.RAM.TotalBytes, 70)
	}
	if len(profile.Volumes) > 0 {
		volume := maxFreeVolume(profile.Volumes)
		envelope.LargestFreeVolume = volume.DeviceID
		envelope.StorageStagingBytes = fraction(volume.FreeBytes, 80)
	}
	envelope.DisplayPixelCount = maxDisplayPixels(profile.Displays)
	if len(profile.GPUs) > 0 {
		gpu := profile.GPUs[0]
		envelope.PrimaryGPUName = gpu.Name
		envelope.PrimaryGPUVRAMBytes = gpu.VRAMBytes
		envelope.VRAMConfidence = gpu.VRAMConfidence
		switch gpu.VRAMConfidence {
		case "HIGH":
			envelope.VRAMBudgetBytes = fraction(gpu.VRAMBytes, 78)
			envelope.PlanningMode = "MAXIMIZE_WITH_HIGH_CONFIDENCE_VRAM"
		case "LOW":
			envelope.VRAMBudgetBytes = fraction(gpu.VRAMBytes, 60)
			envelope.PlanningMode = "CONSERVATIVE_UNTIL_VRAM_VERIFIED"
		default:
			envelope.PlanningMode = "INCOMPLETE_FAIL_CLOSED"
		}
	}
	envelope.MaxPerformancePlanSafe = envelope.CPUWorkerBudget > 0 &&
		envelope.RAMWorkingSetBytes > 0 &&
		envelope.VRAMBudgetBytes > 0 &&
		envelope.StorageStagingBytes > 0 &&
		envelope.DisplayPixelCount > 0
	return envelope
}

func fraction(value uint64, percent uint64) uint64 {
	if value == 0 || percent == 0 {
		return 0
	}
	if value > math.MaxUint64/percent {
		return value / 100 * percent
	}
	return value * percent / 100
}

func positive(value int) int {
	if value < 0 {
		return 0
	}
	return value
}

func normalizeName(value string) string {
	value = strings.ToLower(strings.TrimSpace(value))
	replacer := strings.NewReplacer("nvidia", "", "geforce", "", "graphics", "", "gpu", "", " ", "", "-", "", "_", "")
	return replacer.Replace(value)
}

func bestRegistryMatch(name string, candidates map[string]rawRegistryVRAM) (rawRegistryVRAM, bool) {
	needle := normalizeName(name)
	if exact, ok := candidates[needle]; ok {
		return exact, true
	}
	for candidateName, candidate := range candidates {
		if needle != "" && candidateName != "" && (strings.Contains(needle, candidateName) || strings.Contains(candidateName, needle)) {
			return candidate, true
		}
	}
	return rawRegistryVRAM{}, false
}

func bestNvidiaMatch(name string, candidates map[string]rawNvidia) (rawNvidia, bool) {
	needle := normalizeName(name)
	if exact, ok := candidates[needle]; ok {
		return exact, true
	}
	for candidateName, candidate := range candidates {
		if needle != "" && candidateName != "" && (strings.Contains(needle, candidateName) || strings.Contains(candidateName, needle)) {
			return candidate, true
		}
	}
	return rawNvidia{}, false
}

func maxDisplayPixels(displays []DisplayInfo) uint64 {
	var best uint64
	for _, display := range displays {
		if display.PixelCount > best {
			best = display.PixelCount
		}
	}
	return best
}

func maxFreeVolume(volumes []VolumeInfo) VolumeInfo {
	var best VolumeInfo
	for _, volume := range volumes {
		if volume.FreeBytes > best.FreeBytes || (volume.FreeBytes == best.FreeBytes && volume.DeviceID < best.DeviceID) {
			best = volume
		}
	}
	return best
}

func EnsureValid(profile Profile) error {
	problems := Validate(profile)
	if len(problems) != 0 {
		return fmt.Errorf("hardware profile invalid: %s", strings.Join(problems, "; "))
	}
	return nil
}
