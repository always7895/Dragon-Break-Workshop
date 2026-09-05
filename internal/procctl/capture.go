package procctl

import (
	"context"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"time"
	"unicode/utf8"
)

// CaptureOptions is an additive development subprocess contract. Existing
// RunWithReport callers are not silently migrated to these stronger semantics.
type CaptureOptions struct {
	Executable  string
	Arguments   []string
	Directory   string
	Timeout     time.Duration
	StdoutLimit int
	StderrLimit int
}
type CaptureReport struct {
	Reason              string `json:"reason"`
	ExitCode            int    `json:"exit_code"`
	Stdout              string `json:"stdout"`
	Stderr              string `json:"stderr"`
	StdoutUTF8Valid     bool   `json:"stdout_utf8_valid"`
	StderrUTF8Valid     bool   `json:"stderr_utf8_valid"`
	ElapsedMilliseconds int64  `json:"elapsed_milliseconds"`
	ProcessTreeClean    bool   `json:"process_tree_clean"`
	Started             bool   `json:"started"`
}
type captureBuffer struct {
	mu       sync.Mutex
	data     []byte
	limit    int
	overflow bool
}

func (b *captureBuffer) Write(p []byte) (int, error) {
	b.mu.Lock()
	defer b.mu.Unlock()
	n := len(p)
	remaining := b.limit - len(b.data)
	if len(p) > remaining {
		b.overflow = true
		p = p[:remaining]
	}
	b.data = append(b.data, p...)
	return n, nil
}
func (b *captureBuffer) exceeded() bool {
	b.mu.Lock()
	defer b.mu.Unlock()
	return b.overflow
}

// value returns exact UTF-8 or empty text with valid=false. In particular, a
// byte cap cutting a codepoint must not introduce expanding replacement bytes.
func (b *captureBuffer) value() (text string, overflow, valid bool) {
	b.mu.Lock()
	defer b.mu.Unlock()
	if !utf8.Valid(b.data) {
		return "", b.overflow, false
	}
	return string(b.data), b.overflow, true
}

// ResolveCaptureExecutable never evaluates a shell expression. exec.LookPath
// selects one application, and explicit paths do not fall back to PATH.
func ResolveCaptureExecutable(name string) (string, error) {
	if strings.TrimSpace(name) == "" || strings.ContainsRune(name, 0) {
		return "", exec.ErrNotFound
	}
	path, err := exec.LookPath(name)
	if err != nil {
		return "", err
	}
	path, err = filepath.Abs(path)
	if strings.HasPrefix(path, `\\`) {
		return "", exec.ErrNotFound
	}
	return path, err
}
func Capture(ctx context.Context, options CaptureOptions) (report CaptureReport) {
	begin := time.Now()
	report.ExitCode = -1
	report.Reason = "START_FAILED"
	defer func() { report.ElapsedMilliseconds = time.Since(begin).Milliseconds() }()
	if ctx.Err() != nil {
		report.Reason = "CANCELED"
		return report
	}
	if options.Timeout <= 0 || options.Timeout > 30*time.Minute || options.StdoutLimit <= 0 || options.StdoutLimit > 16<<20 || options.StderrLimit <= 0 || options.StderrLimit > 16<<20 {
		report.Reason = "LIMITS_INVALID"
		return report
	}
	path, err := ResolveCaptureExecutable(options.Executable)
	if err != nil {
		return report
	}
	options.Executable = path
	for _, arg := range options.Arguments {
		if strings.ContainsRune(arg, 0) {
			return report
		}
	}
	bounded, cancel := context.WithTimeout(ctx, options.Timeout)
	defer cancel()
	report = captureOwned(bounded, options)
	return report
}
