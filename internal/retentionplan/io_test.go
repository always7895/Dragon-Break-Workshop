package retentionplan

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestDecodeStrictJSONBytesRejectsUnknownDuplicateCanonicalAndTrailingJSON(t *testing.T) {
	valid, err := json.Marshal(strictRetentionFixture())
	if err != nil {
		t.Fatalf("marshal fixture: %v", err)
	}

	unknown := strings.Replace(string(valid), `"evaluation_unix":1770000000`, `"evaluation_unix":1770000000,"unexpected":true`, 1)
	if _, err := DecodeStrictJSONBytes[InputDocument]([]byte(unknown)); err == nil || !strings.Contains(err.Error(), "unknown field") {
		t.Fatalf("unknown-field error = %v", err)
	}

	mixedCase := strings.Replace(string(valid), `"schema_version"`, `"Schema_version"`, 1)
	if _, err := DecodeStrictJSONBytes[InputDocument]([]byte(mixedCase)); err == nil || !strings.Contains(err.Error(), "canonical lowercase snake_case") {
		t.Fatalf("canonical-key error = %v", err)
	}

	duplicate := strings.Replace(string(valid), `"schema_version":"`+InputSchemaVersion+`"`, `"schema_version":"`+InputSchemaVersion+`","schema_version":"`+InputSchemaVersion+`"`, 1)
	if _, err := DecodeStrictJSONBytes[InputDocument]([]byte(duplicate)); err == nil || !strings.Contains(err.Error(), "duplicate JSON key") {
		t.Fatalf("duplicate-key error = %v", err)
	}

	trailing := append(append([]byte(nil), valid...), []byte(` {}`)...)
	if _, err := DecodeStrictJSONBytes[InputDocument](trailing); err == nil || !strings.Contains(err.Error(), "trailing JSON") {
		t.Fatalf("trailing-json error = %v", err)
	}
}

func TestReadStrictJSONFileReadsStableRegularFile(t *testing.T) {
	raw, err := json.Marshal(strictRetentionFixture())
	if err != nil {
		t.Fatalf("marshal fixture: %v", err)
	}
	path := filepath.Join(t.TempDir(), "retention.json")
	if err := os.WriteFile(path, raw, 0o600); err != nil {
		t.Fatalf("write fixture: %v", err)
	}
	value, gotRaw, err := ReadStrictJSONFile[InputDocument](path)
	if err != nil {
		t.Fatalf("ReadStrictJSONFile() error = %v", err)
	}
	if value.SchemaVersion != InputSchemaVersion || len(value.Artifacts) != 1 || string(gotRaw) != string(raw) {
		t.Fatalf("unexpected stable read result")
	}
}
