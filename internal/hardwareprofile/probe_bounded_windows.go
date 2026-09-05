//go:build windows

package hardwareprofile

import (
	"context"
	"fmt"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/procctl"
)

// CollectBounded is a successor adapter, NOT permission to collect hardware.
// Callers require separately active authority. Frozen Collect and its historical
// CLI remain unmigrated; no tests invoke a real hardware executable.
func CollectBounded(ctx context.Context) (Profile, error) {
	return collectBounded(ctx, procctl.Capture)
}
func collectBounded(ctx context.Context, run func(context.Context, procctl.CaptureOptions) procctl.CaptureReport) (Profile, error) {
	// Preserve historical probe bytes; tighten application selection and nonzero
	// handling only in this successor. The job deadline encloses CIM and nvidia.
	script := strings.Replace(windowsProbeScript, "$nvidiaCommand = Get-Command nvidia-smi.exe -ErrorAction SilentlyContinue", "$nvidiaCommands = @(Get-Command nvidia-smi.exe -CommandType Application -ErrorAction SilentlyContinue)", 1)
	script = strings.Replace(script, "if ($null -ne $nvidiaCommand) {", "if ($nvidiaCommands.Count -gt 0) {", 1)
	script = strings.Replace(script, "& $nvidiaCommand.Source", "& ([string]$nvidiaCommands[0].Source)", 1)
	script = strings.Replace(script, "  foreach ($line in $lines) {", "  if ($LASTEXITCODE -ne 0) { throw 'HARDWARE_CHILD_NONZERO_EXIT' }\n  foreach ($line in $lines) {", 1)
	report := run(ctx, procctl.CaptureOptions{Executable: "powershell.exe", Arguments: []string{"-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script}, Timeout: 30 * time.Second, StdoutLimit: 1 << 20, StderrLimit: 64 << 10})
	if report.Reason != "PASS" || !report.ProcessTreeClean || report.ExitCode != 0 {
		return Profile{}, fmt.Errorf("bounded hardware collection failed: %s", report.Reason)
	}
	var raw rawProbe
	if err := jsonx.DecodeOneUnique([]byte(report.Stdout), &raw, false, true); err != nil {
		return Profile{}, fmt.Errorf("bounded hardware response: INVALID_JSON")
	}
	profile := Normalize(raw, len(raw.Nvidia) > 0)
	if err := EnsureValid(profile); err != nil {
		return profile, err
	}
	return profile, nil
}
