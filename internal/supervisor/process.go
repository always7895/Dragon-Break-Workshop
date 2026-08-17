package supervisor

import (
	"bytes"
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/procctl"
)

type boundedBuffer struct {
	buf       bytes.Buffer
	limit     int64
	truncated bool
}

func (b *boundedBuffer) Write(p []byte) (int, error) {
	original := len(p)
	remaining := b.limit - int64(b.buf.Len())
	if remaining <= 0 {
		b.truncated = true
		return original, nil
	}
	if int64(len(p)) > remaining {
		_, _ = b.buf.Write(p[:remaining])
		b.truncated = true
		return original, nil
	}
	_, _ = b.buf.Write(p)
	return original, nil
}

func (b *boundedBuffer) Bytes() []byte { return b.buf.Bytes() }

func RunStep(step ResolvedStep, phase, evidenceDir string, maxOutput int64) StepResult {
	result := StepResult{ID: step.ID, Phase: phase, AccessMode: step.AccessMode, Arguments: append([]string(nil), step.Arguments...)}
	result.RequiredMarkersPassed = true
	result.ForbiddenMarkersAbsent = true
	result.StartedAt = time.Now().UTC()
	if step.AccessMode == AccessReceiptOnly {
		return runReceiptOnlyStep(step, result)
	}

	result.Executable = step.ResolvedExecutable
	result.WorkingDirectory = step.ResolvedWorkingDirectory
	if step.AccessMode == AccessSandboxed {
		if err := os.MkdirAll(step.ResolvedWorkingDirectory, 0o700); err != nil {
			result.Problems = append(result.Problems, "working directory creation failed: "+err.Error())
			result.HardFailure = true
			result.EndedAt = time.Now().UTC()
			return result
		}
	}
	exePath, wdPath, err := revalidateStepPaths(step)
	if err != nil {
		result.Problems = append(result.Problems, "path revalidation failed: "+err.Error())
		result.HardFailure = true
		result.EndedAt = time.Now().UTC()
		return result
	}
	result.PathRevalidated = true
	stableExecutable, err := hashx.FileStable(exePath, 3)
	if err != nil {
		result.Problems = append(result.Problems, "executable stable hash failed: "+err.Error())
		result.HardFailure = true
		result.EndedAt = time.Now().UTC()
		return result
	}
	result.ExecutableSHA256 = stableExecutable.SHA256
	if !strings.EqualFold(result.ExecutableSHA256, step.ExpectedExecutableSHA) {
		result.Problems = append(result.Problems, "executable SHA-256 no longer matches the plan pin")
		result.HardFailure = true
		result.EndedAt = time.Now().UTC()
		return result
	}
	ctx, cancel := context.WithTimeout(context.Background(), time.Duration(step.TimeoutSeconds)*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, exePath, step.Arguments...)
	cmd.Dir = wdPath
	cmd.Env = sanitizedEnvironment(step.Environment)
	stdout := &boundedBuffer{limit: maxOutput}
	stderr := &boundedBuffer{limit: maxOutput}
	cmd.Stdout = io.Writer(stdout)
	cmd.Stderr = io.Writer(stderr)
	report, runErr := procctl.RunWithReport(ctx, cmd)
	result.Lifecycle = ProcessLifecycle{
		PID: report.PID, StartedAt: report.StartedAt, EndedAt: report.EndedAt,
		DurationMillis: report.DurationMillis, Started: report.Started, TimedOut: report.TimedOut,
		TerminateRequested: report.TerminateRequested, ExitCode: report.ExitCode,
		ProcessTreeClean: report.ProcessTreeClean, ResidualPIDs: report.ResidualPIDs,
		TreeProbeError: report.TreeProbeError, WaitError: report.WaitError,
	}
	result.ExitCode = report.ExitCode
	result.StdoutTruncated = stdout.truncated
	result.StderrTruncated = stderr.truncated
	result.EndedAt = time.Now().UTC()
	if err := os.MkdirAll(evidenceDir, 0o700); err != nil {
		result.Problems = append(result.Problems, "evidence directory creation failed: "+err.Error())
		result.HardFailure = true
		return result
	}
	stdoutName := safeName(phase+"-"+step.ID) + ".stdout.log"
	stderrName := safeName(phase+"-"+step.ID) + ".stderr.log"
	stdoutPath := filepath.Join(evidenceDir, stdoutName)
	stderrPath := filepath.Join(evidenceDir, stderrName)
	if err := atomicx.WriteFile(stdoutPath, stdout.Bytes(), 0o600); err != nil {
		result.Problems = append(result.Problems, "stdout evidence write failed: "+err.Error())
		result.HardFailure = true
	} else {
		result.StdoutPath = filepath.ToSlash(filepath.Join("logs", stdoutName))
		result.StdoutSHA256 = hashx.Bytes(stdout.Bytes())
	}
	if err := atomicx.WriteFile(stderrPath, stderr.Bytes(), 0o600); err != nil {
		result.Problems = append(result.Problems, "stderr evidence write failed: "+err.Error())
		result.HardFailure = true
	} else {
		result.StderrPath = filepath.ToSlash(filepath.Join("logs", stderrName))
		result.StderrSHA256 = hashx.Bytes(stderr.Bytes())
	}
	combined := string(stdout.Bytes()) + "\n" + string(stderr.Bytes())
	result.ExpectedExitCode = containsInt(step.ExpectedExitCodes, report.ExitCode)
	for _, marker := range step.RequiredMarkers {
		if !strings.Contains(combined, marker) {
			result.RequiredMarkersPassed = false
			result.Problems = append(result.Problems, "required marker missing: "+marker)
		}
	}
	for _, marker := range step.ForbiddenMarkers {
		if strings.Contains(combined, marker) {
			result.ForbiddenMarkersAbsent = false
			result.Problems = append(result.Problems, "forbidden marker present: "+marker)
		}
	}
	if runErr != nil && result.ExpectedExitCode {
		// exec.ExitError is expected when the plan explicitly allows the code.
		if _, ok := runErr.(*exec.ExitError); !ok {
			result.Problems = append(result.Problems, "process execution error: "+runErr.Error())
		}
	} else if runErr != nil {
		result.Problems = append(result.Problems, "process execution error: "+runErr.Error())
	}
	if !report.ProcessTreeClean {
		result.Problems = append(result.Problems, "process tree is not proven clean")
		result.HardFailure = true
	}
	if report.TimedOut {
		result.Problems = append(result.Problems, "step timed out")
		result.HardFailure = true
	}
	if stdout.truncated || stderr.truncated {
		result.Problems = append(result.Problems, "captured output exceeded the configured bound")
		result.HardFailure = true
	}
	if !result.ExpectedExitCode {
		result.Problems = append(result.Problems, fmt.Sprintf("unexpected exit code: %d", report.ExitCode))
		result.HardFailure = true
	}
	postExe, postWD, postErr := revalidateStepPaths(step)
	if postErr != nil || !samePath(postExe, exePath) || !samePath(postWD, wdPath) {
		if postErr == nil {
			postErr = errors.New("executable or working-directory identity changed")
		}
		result.Problems = append(result.Problems, "post-execution path revalidation failed: "+postErr.Error())
		result.HardFailure = true
		result.PathRevalidated = false
	} else {
		postStable, hashErr := hashx.FileStable(postExe, 3)
		if hashErr != nil {
			result.Problems = append(result.Problems, "post-execution executable hash failed: "+hashErr.Error())
			result.HardFailure = true
		} else {
			result.ExecutableSHA256After = postStable.SHA256
			result.ExecutableUnchanged = strings.EqualFold(result.ExecutableSHA256, result.ExecutableSHA256After)
			if !result.ExecutableUnchanged {
				result.Problems = append(result.Problems, "executable changed during execution")
				result.HardFailure = true
			}
		}
	}
	result.Passed = result.ExpectedExitCode && result.RequiredMarkersPassed && result.ForbiddenMarkersAbsent && report.ProcessTreeClean && !report.TimedOut && !stdout.truncated && !stderr.truncated && result.PathRevalidated && result.ExecutableUnchanged && len(result.Problems) == 0
	return result
}

func revalidateStepPaths(step ResolvedStep) (string, string, error) {
	exe, _, err := filex.RequireRegular(step.ResolvedExecutable)
	if err != nil {
		return "", "", err
	}
	wd, _, err := filex.RequireDirectory(step.ResolvedWorkingDirectory)
	if err != nil {
		return "", "", err
	}
	if !samePath(exe, step.ResolvedExecutable) || !samePath(wd, step.ResolvedWorkingDirectory) {
		return "", "", errors.New("resolved path identity changed")
	}
	return exe, wd, nil
}

func sanitizedEnvironment(extra map[string]string) []string {
	allowed := []string{"SystemRoot", "WINDIR", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP", "USERPROFILE", "HOME", "LANG", "LC_ALL"}
	base := map[string]string{}
	for _, key := range allowed {
		if value, ok := os.LookupEnv(key); ok {
			base[key] = value
		}
	}
	for key, value := range extra {
		base[key] = value
	}
	keys := make([]string, 0, len(base))
	for key := range base {
		keys = append(keys, key)
	}
	sort.Strings(keys)
	out := make([]string, 0, len(keys))
	for _, key := range keys {
		out = append(out, key+"="+base[key])
	}
	return out
}

func safeName(value string) string {
	value = strings.TrimSpace(value)
	var b strings.Builder
	for _, r := range value {
		switch {
		case r >= 'a' && r <= 'z', r >= 'A' && r <= 'Z', r >= '0' && r <= '9', r == '-', r == '_', r == '.':
			b.WriteRune(r)
		default:
			b.WriteByte('_')
		}
	}
	out := strings.Trim(b.String(), "._-")
	if out == "" {
		return "step"
	}
	return out
}

func containsInt(values []int, value int) bool {
	for _, item := range values {
		if item == value {
			return true
		}
	}
	return false
}

func runReceiptOnlyStep(step ResolvedStep, result StepResult) StepResult {
	result.ReceiptPath = step.ResolvedReceiptPath
	result.ReceiptContract = step.ReceiptContract
	result.ExpectedExitCode = true
	result.StartedAt = time.Now().UTC()
	path, info, err := filex.RequireRegular(step.ResolvedReceiptPath)
	if err != nil {
		result.Problems = append(result.Problems, "receipt unavailable: "+err.Error())
		result.HardFailure = true
		result.EndedAt = time.Now().UTC()
		return result
	}
	result.ReceiptBytes = info.Size()
	if step.MaxReceiptBytes <= 0 || info.Size() > step.MaxReceiptBytes {
		result.Problems = append(result.Problems, "receipt exceeds configured byte bound")
		result.HardFailure = true
		result.EndedAt = time.Now().UTC()
		return result
	}
	stable, err := hashx.FileStable(path, 3)
	if err != nil {
		result.Problems = append(result.Problems, "receipt stable hash failed: "+err.Error())
		result.HardFailure = true
		result.EndedAt = time.Now().UTC()
		return result
	}
	result.ReceiptSHA256 = stable.SHA256
	if !strings.EqualFold(stable.SHA256, step.ExpectedReceiptSHA256) {
		result.Problems = append(result.Problems, "receipt SHA-256 mismatch")
		result.HardFailure = true
		result.EndedAt = time.Now().UTC()
		return result
	}
	data, err := os.ReadFile(path)
	if err != nil {
		result.Problems = append(result.Problems, "receipt read failed: "+err.Error())
		result.HardFailure = true
		result.EndedAt = time.Now().UTC()
		return result
	}
	if hashx.Bytes(data) != stable.SHA256 {
		result.Problems = append(result.Problems, "receipt changed after stable hash")
		result.HardFailure = true
		result.EndedAt = time.Now().UTC()
		return result
	}
	combined := string(data)
	for _, marker := range step.RequiredMarkers {
		if !strings.Contains(combined, marker) {
			result.RequiredMarkersPassed = false
			result.Problems = append(result.Problems, "required marker missing: "+marker)
		}
	}
	for _, marker := range step.ForbiddenMarkers {
		if strings.Contains(combined, marker) {
			result.ForbiddenMarkersAbsent = false
			result.Problems = append(result.Problems, "forbidden marker present: "+marker)
		}
	}
	result.ReceiptValidated = result.RequiredMarkersPassed && result.ForbiddenMarkersAbsent
	if step.ReceiptContract == ReceiptContractStepV1 {
		var receipt StepReceipt
		if err := jsonx.DecodeOneUnique(data, &receipt, true, true); err != nil {
			result.Problems = append(result.Problems, "step receipt contract rejected: "+err.Error())
			result.HardFailure = true
			result.ReceiptValidated = false
		} else if err := validateStepReceipt(receipt, step.ID); err != nil {
			result.Problems = append(result.Problems, "step receipt contract rejected: "+err.Error())
			result.HardFailure = true
			result.ReceiptValidated = false
		} else {
			result.ReceiptDisposition = receipt.Disposition
			if receipt.Disposition != CouncilPass {
				result.Problems = append(result.Problems, "step receipt disposition is not PASS: "+receipt.Disposition)
				result.HardFailure = true
				result.ReceiptValidated = false
			}
		}
	}
	if !result.RequiredMarkersPassed || !result.ForbiddenMarkersAbsent {
		result.HardFailure = true
	}
	result.Passed = result.ReceiptValidated && len(result.Problems) == 0
	result.EndedAt = time.Now().UTC()
	return result
}

func validateStepReceipt(receipt StepReceipt, stepID string) error {
	if receipt.SchemaVersion != StepReceiptSchema || receipt.StepID != stepID {
		return errors.New("step receipt identity mismatch")
	}
	switch receipt.Disposition {
	case CouncilPass, CouncilFail, CouncilDefer:
	default:
		return errors.New("step receipt disposition is invalid")
	}
	if strings.TrimSpace(receipt.Summary) == "" {
		return errors.New("step receipt summary is empty")
	}
	if !receipt.ReadOnly || receipt.FormalWriteAttempted {
		return errors.New("step receipt violates read-only boundary")
	}
	if receipt.GeneratedAt.IsZero() {
		return errors.New("step receipt generated_at is missing")
	}
	for _, ref := range receipt.EvidenceRefs {
		if _, err := filex.ValidatePortableRelative(ref); err != nil {
			return fmt.Errorf("step receipt evidence ref is invalid: %w", err)
		}
	}
	return nil
}
