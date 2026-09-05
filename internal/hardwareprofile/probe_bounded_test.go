//go:build windows

package hardwareprofile

import (
	"context"
	"encoding/json"
	"strings"
	"testing"
	"time"

	"skyrimmodops/supervisor/internal/procctl"
)

func TestCollectBoundedSyntheticAdapter(t *testing.T) {
	data, err := json.Marshal(completeRaw())
	if err != nil {
		t.Fatal(err)
	}
	calls := 0
	fake := func(ctx context.Context, o procctl.CaptureOptions) procctl.CaptureReport {
		calls++
		script := o.Arguments[len(o.Arguments)-1]
		if o.Timeout != 30*time.Second || o.StdoutLimit != 1<<20 || o.StderrLimit != 64<<10 || !strings.Contains(script, "$nvidiaCommands[0].Source") || !strings.Contains(script, "HARDWARE_CHILD_NONZERO_EXIT") {
			t.Fatal("successor deadline or scalar resolution missing")
		}
		return procctl.CaptureReport{Reason: "PASS", Stdout: string(data), ExitCode: 0, ProcessTreeClean: true}
	}
	profile, err := collectBounded(context.Background(), fake)
	if err != nil || !profile.Complete || calls != 1 {
		t.Fatalf("profile=%+v err=%v calls=%d", profile, err, calls)
	}
	for _, reason := range []string{"START_FAILED", "NONZERO_EXIT", "DEADLINE_EXCEEDED", "CANCELED", "STDOUT_LIMIT", "STDERR_LIMIT", "DRAIN_TIMEOUT", "CLEANUP_UNPROVEN"} {
		t.Run(reason, func(t *testing.T) {
			_, err := collectBounded(context.Background(), func(context.Context, procctl.CaptureOptions) procctl.CaptureReport {
				return procctl.CaptureReport{Reason: reason, Stdout: string(data), Stderr: "never expose diagnostics", ProcessTreeClean: true}
			})
			if err == nil || !strings.Contains(err.Error(), reason) || strings.Contains(err.Error(), "never expose") {
				t.Fatal(err)
			}
		})
	}
	for _, report := range []procctl.CaptureReport{{Reason: "PASS", Stdout: string(data), ExitCode: 0}, {Reason: "PASS", Stdout: string(data), ProcessTreeClean: true, ExitCode: 1}, {Reason: "PASS", Stdout: `{`, ProcessTreeClean: true}} {
		if _, err := collectBounded(context.Background(), func(context.Context, procctl.CaptureOptions) procctl.CaptureReport { return report }); err == nil {
			t.Fatal("unclean/nonzero/truncated accepted")
		}
	}
}
