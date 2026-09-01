package procctl

import (
	"context"
	"errors"
	"os/exec"
	"time"
)

// RunReport is an execution-lifecycle proof. ProcessTreeClean is fail-closed:
// it is true only when the platform-specific post-run probe can prove that no
// descendant process owned by the launched root remains.
type RunReport struct {
	PID                int       `json:"pid,omitempty"`
	StartedAt          time.Time `json:"started_at,omitempty"`
	EndedAt            time.Time `json:"ended_at,omitempty"`
	DurationMillis     int64     `json:"duration_millis,omitempty"`
	Started            bool      `json:"started"`
	TimedOut           bool      `json:"timed_out"`
	TerminateRequested bool      `json:"terminate_requested"`
	ExitCode           int       `json:"exit_code"`
	ProcessTreeClean   bool      `json:"process_tree_clean"`
	ResidualPIDs       []int     `json:"residual_pids,omitempty"`
	TreeProbeError     string    `json:"tree_probe_error,omitempty"`
	WaitError          string    `json:"wait_error,omitempty"`
}

// Run starts cmd in an isolated process group where supported. It is retained
// for existing callers; new security-sensitive adapters should use
// RunWithReport so lifecycle evidence is not discarded.
func Run(ctx context.Context, cmd *exec.Cmd) error {
	_, err := RunWithReport(ctx, cmd)
	return err
}

// RunWithReport starts cmd and returns lifecycle evidence. On cancellation it
// terminates the complete process tree, waits for cleanup, and then performs an
// independent post-run process-tree probe. Normal completion is probed too.
func RunWithReport(ctx context.Context, cmd *exec.Cmd) (RunReport, error) {
	var report RunReport
	prepare(cmd)
	report.StartedAt = time.Now().UTC()
	baseline, err := processTreeBaseline()
	if err != nil {
		report.EndedAt = time.Now().UTC()
		report.DurationMillis = report.EndedAt.Sub(report.StartedAt).Milliseconds()
		report.TreeProbeError = err.Error()
		return report, err
	}
	if err := cmd.Start(); err != nil {
		report.EndedAt = time.Now().UTC()
		report.DurationMillis = report.EndedAt.Sub(report.StartedAt).Milliseconds()
		report.WaitError = err.Error()
		return report, err
	}
	report.Started = true
	report.PID = cmd.Process.Pid

	done := make(chan error, 1)
	go func() { done <- cmd.Wait() }()

	var waitErr error
	var terminateErr error
	select {
	case waitErr = <-done:
		// normal (or tool-declared non-zero) completion
	case <-ctx.Done():
		report.TimedOut = true
		report.TerminateRequested = true
		terminateErr = terminateTree(cmd.Process)
		select {
		case waitErr = <-done:
		case <-time.After(5 * time.Second):
			_ = cmd.Process.Kill()
			select {
			case waitErr = <-done:
			case <-time.After(time.Second):
				waitErr = ctx.Err()
			}
		}
		if waitErr == nil || errors.Is(waitErr, context.Canceled) || errors.Is(waitErr, context.DeadlineExceeded) {
			waitErr = ctx.Err()
		}
	}

	report.EndedAt = time.Now().UTC()
	report.DurationMillis = report.EndedAt.Sub(report.StartedAt).Milliseconds()
	if cmd.ProcessState != nil {
		report.ExitCode = cmd.ProcessState.ExitCode()
	}
	if waitErr != nil {
		report.WaitError = waitErr.Error()
	}

	clean, residual, probeErr := waitForProcessTreeClean(report.PID, baseline, 3*time.Second)
	report.ProcessTreeClean = clean
	report.ResidualPIDs = residual
	if probeErr != nil {
		report.TreeProbeError = probeErr.Error()
	} else if !clean && terminateErr != nil {
		report.TreeProbeError = terminateErr.Error()
	}

	if report.TimedOut {
		return report, ctx.Err()
	}
	return report, waitErr
}

func waitForProcessTreeClean(rootPID int, baseline map[int]int, timeout time.Duration) (bool, []int, error) {
	deadline := time.Now().Add(timeout)
	var last []int
	for {
		clean, residual, err := processTreeClean(rootPID, baseline)
		if err != nil {
			return false, residual, err
		}
		last = residual
		if clean {
			return true, nil, nil
		}
		if time.Now().After(deadline) {
			return false, last, nil
		}
		time.Sleep(100 * time.Millisecond)
	}
}
