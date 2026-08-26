package procctl

import (
	"context"
	"os/exec"
	"runtime"
	"testing"
	"time"
)

func TestRunCompletes(t *testing.T) {
	var cmd *exec.Cmd
	if runtime.GOOS == "windows" {
		cmd = exec.Command("cmd", "/c", "exit", "0")
	} else {
		cmd = exec.Command("sh", "-c", "exit 0")
	}
	if err := Run(context.Background(), cmd); err != nil {
		t.Fatal(err)
	}
}

func TestRunTimeout(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 50*time.Millisecond)
	defer cancel()
	var cmd *exec.Cmd
	if runtime.GOOS == "windows" {
		cmd = exec.Command("cmd", "/c", "ping", "127.0.0.1", "-n", "10", ">nul")
	} else {
		cmd = exec.Command("sh", "-c", "sleep 10")
	}
	if err := Run(ctx, cmd); err == nil {
		t.Fatal("expected timeout")
	}
}

func TestRunWithReportClean(t *testing.T) {
	var cmd *exec.Cmd
	if runtime.GOOS == "windows" {
		cmd = exec.Command("cmd", "/c", "exit", "0")
	} else {
		cmd = exec.Command("sh", "-c", "exit 0")
	}
	report, err := RunWithReport(context.Background(), cmd)
	if err != nil {
		t.Fatal(err)
	}
	if !report.Started || report.PID <= 0 || !report.ProcessTreeClean {
		t.Fatalf("unexpected lifecycle proof: %+v", report)
	}
}

func TestRunWithReportDetectsAndKillsDescendantOnTimeout(t *testing.T) {
	iterations := 1
	if runtime.GOOS == "windows" {
		// Exercise the Windows taskkill/root-handle/lineage convergence path
		// repeatedly. The original one-shot cleanup was timing-sensitive when a
		// child was created while taskkill was enumerating the tree.
		iterations = 6
	}
	for iteration := 0; iteration < iterations; iteration++ {
		ctx, cancel := context.WithTimeout(context.Background(), 75*time.Millisecond)
		var cmd *exec.Cmd
		if runtime.GOOS == "windows" {
			// Pass the complete command string after /c so cmd.exe, not os/exec
			// argument quoting, owns the start/background and command-chain syntax.
			// The outer ping keeps the root alive beyond the context deadline while
			// start /b creates a real descendant for process-tree cleanup.
			cmd = exec.Command("cmd", "/c", `start "" /b cmd /c "ping 127.0.0.1 -n 10 >nul" & ping 127.0.0.1 -n 10 >nul`)
		} else {
			cmd = exec.Command("sh", "-c", "sleep 10 & wait")
		}
		report, err := RunWithReport(ctx, cmd)
		cancel()
		if err == nil {
			t.Fatalf("iteration %d: expected timeout", iteration)
		}
		if !report.TimedOut || !report.TerminateRequested || !report.ProcessTreeClean {
			t.Fatalf("iteration %d: timeout cleanup proof failed: %+v", iteration, report)
		}
	}
}
