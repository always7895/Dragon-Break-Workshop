package main

import (
	"bytes"
	"os"
	"path/filepath"
	"testing"

	"skyrimmodops/supervisor/internal/jsonx"
)

func TestBoundedReaderPreservesRawBytes(t *testing.T) {
	data := []byte(" \r\n{\"name\":\"繁中\"}\n")

	dir := t.TempDir()
	path := filepath.Join(dir, "fixture.json")
	if err := os.WriteFile(path, data, 0600); err != nil {
		t.Fatalf("write fixture: %v", err)
	}

	t.Run("below_limit", func(t *testing.T) {
		got, err := jsonx.ReadFileBytes(path, int64(len(data)+1))
		if err != nil {
			t.Fatalf("unexpected error: %v", err)
		}
		if !bytes.Equal(got, data) {
			t.Fatalf("returned bytes differ from fixture:\ngot  %q\nwant %q", got, data)
		}
	})

	t.Run("exact_limit", func(t *testing.T) {
		got, err := jsonx.ReadFileBytes(path, int64(len(data)))
		if err != nil {
			t.Fatalf("unexpected error: %v", err)
		}
		if !bytes.Equal(got, data) {
			t.Fatalf("returned bytes differ from fixture:\ngot  %q\nwant %q", got, data)
		}
	})

	t.Run("over_limit", func(t *testing.T) {
		got, err := jsonx.ReadFileBytes(path, int64(len(data)-1))
		if err == nil {
			t.Fatalf("expected error for over-limit read, got nil")
		}
		if got != nil {
			t.Fatalf("expected nil returned bytes on error, got %d bytes", len(got))
		}
	})
}
