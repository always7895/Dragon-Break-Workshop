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
	ctx, cancel := context.WithTimeout(context.Background(), 75*time.Millisecond)
	defer cancel()
	var cmd *exec.Cmd
	if runtime.GOOS == "windows" {
		// Pass the complete command string after /c so cmd.exe, not os/exec
		// argument quoting, owns the start/background and command-chain syntax.
		// The outer ping keeps the root alive beyond the context deadline while
		// start /b creates a real descendant for taskkill /T to clean up.
		cmd = exec.Command("cmd", "/c", `start "" /b cmd /c "ping 127.0.0.1 -n 10 >nul" & ping 127.0.0.1 -n 10 >nul`)
	} else {
		cmd = exec.Command("sh", "-c", "sleep 10 & wait")
	}
	report, err := RunWithReport(ctx, cmd)
	if err == nil {
		t.Fatal("expected timeout")
	}
	if !report.TimedOut || !report.TerminateRequested || !report.ProcessTreeClean {
		t.Fatalf("timeout cleanup proof failed: %+v", report)
	}
}
