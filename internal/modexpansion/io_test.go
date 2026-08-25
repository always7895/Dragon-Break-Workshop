package modexpansion

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

type strictJSONFixture struct {
	Name string `json:"name"`
}

func TestReadStrictJSONFileAcceptsCanonicalDocument(t *testing.T) {
	path := writeStrictFixture(t, `{"name":"ok"}`)
	value, err := ReadStrictJSONFile[strictJSONFixture](path)
	if err != nil {
		t.Fatalf("ReadStrictJSONFile: %v", err)
	}
	if value.Name != "ok" {
		t.Fatalf("unexpected decoded value: %#v", value)
	}
}

func TestReadStrictJSONFileRejectsDuplicateKey(t *testing.T) {
	path := writeStrictFixture(t, `{"name":"a","name":"b"}`)
	_, err := ReadStrictJSONFile[strictJSONFixture](path)
	if err == nil || !strings.Contains(err.Error(), "duplicate JSON key") {
		t.Fatalf("expected duplicate-key rejection, got %v", err)
	}
}

func TestReadStrictJSONFileRejectsUnknownField(t *testing.T) {
	path := writeStrictFixture(t, `{"name":"a","extra":true}`)
	_, err := ReadStrictJSONFile[strictJSONFixture](path)
	if err == nil || !strings.Contains(err.Error(), "unknown field") {
		t.Fatalf("expected unknown-field rejection, got %v", err)
	}
}

func TestReadStrictJSONFileRejectsTrailingValue(t *testing.T) {
	path := writeStrictFixture(t, `{"name":"a"} {"name":"b"}`)
	_, err := ReadStrictJSONFile[strictJSONFixture](path)
	if err == nil || !strings.Contains(err.Error(), "trailing JSON") {
		t.Fatalf("expected trailing-value rejection, got %v", err)
	}
}

func TestReadStrictJSONFileRejectsEmptyPathWithoutEchoingPath(t *testing.T) {
	_, err := ReadStrictJSONFile[strictJSONFixture]("")
	if err == nil || err.Error() != "input path is empty" {
		t.Fatalf("unexpected empty-path result: %v", err)
	}
}

func writeStrictFixture(t *testing.T, content string) string {
	t.Helper()
	path := filepath.Join(t.TempDir(), "input.json")
	if err := os.WriteFile(path, []byte(content), 0o600); err != nil {
		t.Fatalf("write fixture: %v", err)
	}
	return path
}
