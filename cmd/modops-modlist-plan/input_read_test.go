package main

import (
	"errors"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestReadPlanInputBytesBelowLimit(t *testing.T) {
	data, err := readPlanInputBytes(strings.NewReader("hello"), 8)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if string(data) != "hello" {
		t.Fatalf("got %q, want %q", data, "hello")
	}
}

func TestReadPlanInputBytesExactLimit(t *testing.T) {
	data, err := readPlanInputBytes(strings.NewReader("hello"), 5)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if string(data) != "hello" {
		t.Fatalf("got %q, want %q", data, "hello")
	}
}

func TestReadPlanInputBytesOverLimit(t *testing.T) {
	data, err := readPlanInputBytes(strings.NewReader("hello"), 4)
	if err == nil {
		t.Fatal("expected error, got nil")
	}
	if data != nil {
		t.Fatalf("expected nil data, got %q", data)
	}
	if !strings.Contains(err.Error(), "exceeds limit") {
		t.Fatalf("error %q does not mention exceeding limit", err)
	}
}

func TestReadPlanInputBytesEmptyWithZeroLimit(t *testing.T) {
	data, err := readPlanInputBytes(strings.NewReader(""), 0)
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if len(data) != 0 {
		t.Fatalf("expected empty data, got %q", data)
	}
}

func TestReadPlanInputBytesZeroLimitWithData(t *testing.T) {
	data, err := readPlanInputBytes(strings.NewReader("x"), 0)
	if err == nil {
		t.Fatal("expected error, got nil")
	}
	if data != nil {
		t.Fatalf("expected nil data, got %q", data)
	}
}

func TestReadPlanInputBytesNegativeLimit(t *testing.T) {
	data, err := readPlanInputBytes(strings.NewReader("x"), -1)
	if err == nil {
		t.Fatal("expected error, got nil")
	}
	if data != nil {
		t.Fatalf("expected nil data, got %q", data)
	}
}

func TestReadPlanInputBytesLimitAboveMax(t *testing.T) {
	data, err := readPlanInputBytes(strings.NewReader(""), maxPlanInputBytes+1)
	if err == nil {
		t.Fatal("expected error, got nil")
	}
	if data != nil {
		t.Fatalf("expected nil data, got %q", data)
	}
}

var errSentinel = errors.New("sentinel read failure")

type failingReader struct{ err error }

func (f failingReader) Read([]byte) (int, error) { return 0, f.err }

func TestReadPlanInputBytesInjectedReadError(t *testing.T) {
	data, err := readPlanInputBytes(failingReader{err: errSentinel}, 10)
	if err == nil {
		t.Fatal("expected error, got nil")
	}
	if !errors.Is(err, errSentinel) {
		t.Fatalf("errors.Is failed for sentinel, got %v", err)
	}
	if data != nil {
		t.Fatalf("expected nil data, got %q", data)
	}
}

type countingReader struct{ asked int }

func (c *countingReader) Read(p []byte) (int, error) {
	for i := range p {
		p[i] = 'x'
	}
	c.asked += len(p)
	return len(p), nil
}

func TestReadPlanInputBytesCountingReaderEndlessInput(t *testing.T) {
	const limit = int64(10)
	r := &countingReader{}
	data, err := readPlanInputBytes(r, limit)
	if err == nil {
		t.Fatal("expected over-limit error from endless input, got nil")
	}
	if data != nil {
		t.Fatalf("expected nil data, got %d bytes", len(data))
	}
	if r.asked == 0 {
		t.Fatal("reader was never called")
	}
	if int64(r.asked) > limit+1 {
		t.Fatalf("reader was asked for %d bytes, want at most %d", r.asked, limit+1)
	}
}

func TestReadPlanInputFileExactSuccess(t *testing.T) {
	path := filepath.Join(t.TempDir(), "plan.txt")
	content := []byte("0123456789")
	if err := os.WriteFile(path, content, 0o600); err != nil {
		t.Fatal(err)
	}
	data, err := readPlanInputFile(path, int64(len(content)))
	if err != nil {
		t.Fatalf("unexpected error: %v", err)
	}
	if string(data) != string(content) {
		t.Fatalf("got %q, want %q", data, content)
	}
}

func TestReadPlanInputFileOversized(t *testing.T) {
	path := filepath.Join(t.TempDir(), "plan.txt")
	content := []byte("0123456789")
	if err := os.WriteFile(path, content, 0o600); err != nil {
		t.Fatal(err)
	}
	data, err := readPlanInputFile(path, int64(len(content))-1)
	if err == nil {
		t.Fatal("expected error, got nil")
	}
	if data != nil {
		t.Fatalf("expected nil data, got %q", data)
	}
	if !strings.Contains(err.Error(), path) {
		t.Fatalf("error %q does not contain path %q", err, path)
	}
}

func TestReadPlanInputFileMissing(t *testing.T) {
	path := filepath.Join(t.TempDir(), "missing.txt")
	data, err := readPlanInputFile(path, 10)
	if err == nil {
		t.Fatal("expected error, got nil")
	}
	if data != nil {
		t.Fatalf("expected nil data, got %q", data)
	}
	if !strings.Contains(err.Error(), path) {
		t.Fatalf("error %q does not contain path %q", err, path)
	}
}
