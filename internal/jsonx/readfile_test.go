package jsonx

import (
	"bytes"
	"encoding/json"
	"math"
	"os"
	"path/filepath"
	"testing"
)

func TestReadFileBytesLimits(t *testing.T) {
	for _, tc := range []struct {
		name, data string
		limit      int64
		wantErr    string
	}{
		{"empty_positive", "", 1, ""},
		{"exact_one", "0", 1, ""},
		{"exact_json", `{"a":"x"}`, 9, ""},
		{"one_over_minimum", "00", 1, "JSON document exceeds 1 bytes"},
		{"one_over_json", `{"a":"x"}`, 8, "JSON document exceeds 8 bytes"},
		{"opaque_bytes", "\xff\x00", 2, ""},
		{"bom_and_whitespace", "\xef\xbb\xbf 0\n", 6, ""},
		{"max_int64_minus_one_nonempty", `{"a":"x"}`, math.MaxInt64 - 1, ""},
		{"max_int64_minus_one_empty", "", math.MaxInt64 - 1, ""},
		{"max_int64_nonempty", `{"a":"x"}`, math.MaxInt64, ""},
		{"max_int64_empty", "", math.MaxInt64, ""},
	} {
		t.Run(tc.name, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "input.json")
			if err := os.WriteFile(path, []byte(tc.data), 0o600); err != nil {
				t.Fatal(err)
			}
			got, err := ReadFileBytes(path, tc.limit)
			if tc.wantErr != "" {
				if err == nil || err.Error() != tc.wantErr || got != nil {
					t.Fatalf("got data %q, error %v; want nil data, error %q", got, err, tc.wantErr)
				}
			} else if err != nil || !bytes.Equal(got, []byte(tc.data)) {
				t.Fatalf("got data %q, error %v; want data %q, nil error", got, err, tc.data)
			}
			after, err := os.ReadFile(path)
			if err != nil || !bytes.Equal(after, []byte(tc.data)) {
				t.Fatalf("input file changed: data %q, error %v", after, err)
			}
		})
	}
}

func TestReadFileBytesRejectsNonpositiveBeforePathLookup(t *testing.T) {
	missing := filepath.Join(t.TempDir(), "missing.json")
	for _, tc := range []struct {
		name  string
		limit int64
	}{
		{"zero", 0},
		{"negative", -1},
		{"min_int64", math.MinInt64},
	} {
		t.Run(tc.name, func(t *testing.T) {
			data, err := ReadFileBytes(missing, tc.limit)
			if err == nil || err.Error() != "JSON size limit must be positive" || data != nil {
				t.Fatalf("got data %q, error %v; want size-limit rejection before missing-path error", data, err)
			}
		})
	}
}

func TestReadFileBytesRejectsDirectoryAndMissingFile(t *testing.T) {
	root := t.TempDir()
	for _, tc := range []struct{ name, path string }{
		{"directory", root},
		{"missing", filepath.Join(root, "missing.json")},
	} {
		t.Run(tc.name, func(t *testing.T) {
			data, err := ReadFileBytes(tc.path, math.MaxInt64)
			if err == nil || data != nil {
				t.Fatalf("got data %q, error %v; want non-regular/missing-file rejection", data, err)
			}
		})
	}
}

func TestReadFileDecodePolicyAtMaxLimit(t *testing.T) {
	for _, tc := range []struct {
		name, data      string
		disallowUnknown bool
		want, wantErr   string
	}{
		{"valid", `{"a":"x"}`, true, "x", ""},
		{"bom", "\xef\xbb\xbf" + `{"a":"x"}`, true, "x", ""},
		{"unknown_allowed", `{"a":"x","future":1}`, false, "x", ""},
		{"unknown_rejected", `{"a":"x","future":1}`, true, "", `json: unknown field "future"`},
		{"duplicate_last_wins", `{"a":"x","a":"y"}`, true, "y", ""},
		{"multiple_roots", `{"a":"x"} {"a":"y"}`, true, "", "JSON document contains multiple top-level values"},
		{"malformed", `{"a":`, true, "", "unexpected EOF"},
		{"empty", "", true, "", "JSON document is empty"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "input.json")
			if err := os.WriteFile(path, []byte(tc.data), 0o600); err != nil {
				t.Fatal(err)
			}
			var out sample
			err := ReadFile(path, math.MaxInt64, &out, tc.disallowUnknown)
			if tc.wantErr != "" {
				if err == nil || err.Error() != tc.wantErr {
					t.Fatalf("got error %v, want %q", err, tc.wantErr)
				}
			} else if err != nil || out.A != tc.want {
				t.Fatalf("got value %q, error %v; want value %q, nil error", out.A, err, tc.want)
			}
		})
	}
}

func TestReadFileMaxLimitPreservesNumberPrecision(t *testing.T) {
	path := filepath.Join(t.TempDir(), "input.json")
	if err := os.WriteFile(path, []byte(`{"n":9007199254740993}`), 0o600); err != nil {
		t.Fatal(err)
	}
	var out map[string]any
	if err := ReadFile(path, math.MaxInt64, &out, true); err != nil {
		t.Fatal(err)
	}
	number, ok := out["n"].(json.Number)
	if !ok || number.String() != "9007199254740993" {
		t.Fatalf("numeric precision/type changed: %#v", out["n"])
	}
}
