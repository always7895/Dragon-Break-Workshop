//go:build windows

package hardwareprofile

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os/exec"
	"strings"
)

const windowsProbeScript = `$ErrorActionPreference = 'Stop'
$cpus = @(Get-CimInstance Win32_Processor | Select-Object Name,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed)
$computer = Get-CimInstance Win32_ComputerSystem
$os = Get-CimInstance Win32_OperatingSystem | Select-Object Caption,Version,BuildNumber
$gpus = @(Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM,DriverVersion,CurrentHorizontalResolution,CurrentVerticalResolution,CurrentRefreshRate)
$volumes = @(Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | Select-Object DeviceID,VolumeName,Size,FreeSpace)
$disks = @()
try {
  $disks = @(Get-PhysicalDisk | Select-Object FriendlyName,MediaType,BusType,Size)
} catch {
  $disks = @()
}
$registryVram = @()
try {
  $registryVram = @(Get-ChildItem 'HKLM:\SYSTEM\CurrentControlSet\Control\Video' -ErrorAction Stop | ForEach-Object {
    Get-ChildItem $_.PSPath -ErrorAction SilentlyContinue | ForEach-Object {
      $item = Get-ItemProperty $_.PSPath -ErrorAction SilentlyContinue
      $name = $item.'HardwareInformation.AdapterString'
      $bytes = $item.'HardwareInformation.qwMemorySize'
      if ($null -ne $name -and $null -ne $bytes) {
        [pscustomobject]@{ name = [string]$name; vram_bytes = [UInt64]$bytes }
      }
    }
  })
} catch {
  $registryVram = @()
}
$nvidia = @()
$nvidiaCommand = Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue
if ($null -ne $nvidiaCommand) {
  $lines = @(& $nvidiaCommand.Source --query-gpu=name,memory.total,driver_version --format=csv,noheader,nounits 2>$null)
  foreach ($line in $lines) {
    $parts = @($line -split ',')
    if ($parts.Count -ge 3) {
      $memory = 0L
      [void][Int64]::TryParse($parts[1].Trim(), [ref]$memory)
      $nvidia += [pscustomobject]@{
        name = $parts[0].Trim()
        memory_total_mb = $memory
        driver_version = $parts[2].Trim()
      }
    }
  }
}
[pscustomobject]@{
  os = $os
  cpus = $cpus
  ram_bytes = [UInt64]$computer.TotalPhysicalMemory
  gpus = $gpus
  fixed_volumes = $volumes
  physical_disks = $disks
  registry_vram = $registryVram
  nvidia = $nvidia
} | ConvertTo-Json -Depth 6 -Compress`

func Collect() (Profile, error) {
	command := exec.Command("powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", windowsProbeScript)
	var stderr bytes.Buffer
	command.Stderr = &stderr
	output, err := command.Output()
	if err != nil {
		return Profile{}, fmt.Errorf("read-only Windows hardware probe failed: %w: %s", err, strings.TrimSpace(stderr.String()))
	}
	var raw rawProbe
	if err := json.Unmarshal(output, &raw); err != nil {
		return Profile{}, fmt.Errorf("decode Windows hardware probe: %w", err)
	}
	profile := Normalize(raw, len(raw.Nvidia) > 0)
	if err := EnsureValid(profile); err != nil {
		return profile, err
	}
	return profile, nil
}
