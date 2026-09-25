package jsonx

import (
	"os"
	"path/filepath"
	"testing"
)

func unicodeAuditReaders() map[string]func(*testing.T, []byte) error {
	return map[string]func(*testing.T, []byte) error{
		"DecodeOne":                func(t *testing.T, raw []byte) error { var dst any; return DecodeOne(raw, &dst, false) },
		"DecodeOneUnique":          func(t *testing.T, raw []byte) error { var dst any; return DecodeOneUnique(raw, &dst, false, true) },
		"ValidateUniqueObjectKeys": func(t *testing.T, raw []byte) error { return ValidateUniqueObjectKeys(raw, true) },
		"ReadFile": func(t *testing.T, raw []byte) error {
			path := filepath.Join(t.TempDir(), "synthetic.json")
			if err := os.WriteFile(path, raw, 0600); err != nil {
				t.Fatal(err)
			}
			var dst any
			return ReadFile(path, 4096, &dst, false)
		},
	}
}

func TestUnicodeAuditDecodedReplacementRejection(t *testing.T) {
	for api, decode := range unicodeAuditReaders() {
		for name, token := range map[string]string{"escaped-replacement": `"\ufffd"`, "lone-high": `"\ud800"`, "lone-low": `"\udc00"`} {
			for position, raw := range map[string]string{"root": token, "value": `{"value":` + token + `}`, "key": `{` + token + `:0}`, "nested-array": `{"array":[[` + token + `]]}`} {
				t.Run(api+"/"+name+"/"+position, func(t *testing.T) {
					if err := decode(t, []byte(raw)); err == nil {
						t.Fatal("decoded replacement character accepted")
					}
				})
			}
		}
	}
}

func TestUnicodeAuditPositiveControls(t *testing.T) {
	for api, decode := range unicodeAuditReaders() {
		for name, raw := range map[string]string{
			"ascii":               `{"value":"ordinary"}`,
			"non-ascii":           `{"value":"正常"}`,
			"surrogate-pair":      `{"value":"\ud83d\ude00"}`,
			"pair-key":            `{"\ud83d\ude00":0}`,
			"nested":              `{"array":[["\u0061"]]}`,
			"literal-escape-text": `{"value":"\\ufffd"}`,
		} {
			t.Run(api+"/"+name, func(t *testing.T) {
				if err := decode(t, []byte(raw)); err != nil {
					t.Fatal(err)
				}
			})
		}
	}
}

func TestUnicodeAuditExistingPolicies(t *testing.T) {
	t.Run("DecodeOne-duplicate-last-wins", func(t *testing.T) {
		var dst map[string]int
		if err := DecodeOne([]byte(`{"x":1,"x":2}`), &dst, true); err != nil || dst["x"] != 2 {
			t.Fatalf("legacy duplicate behavior changed: %v %#v", err, dst)
		}
	})
	t.Run("unique-duplicates-rejected", func(t *testing.T) {
		var dst any
		if DecodeOneUnique([]byte(`{"x":1,"x":2}`), &dst, false, true) == nil {
			t.Fatal("duplicate accepted")
		}
	})
	for _, strict := range []bool{false, true} {
		name := "forward-compatible"
		if strict {
			name = "unknown-field-rejected"
		}
		t.Run(name, func(t *testing.T) {
			var dst struct {
				Known int `json:"known"`
			}
			err := DecodeOne([]byte(`{"known":1,"extra":2}`), &dst, strict)
			if (err != nil) != strict {
				t.Fatalf("unknown-field policy changed: %v", err)
			}
		})
	}
	for api, decode := range unicodeAuditReaders() {
		for name, raw := range map[string][]byte{"literal-replacement": []byte("\"\uFFFD\""), "invalid-utf8": {0xff}, "trailing": []byte(`{} {}`)} {
			t.Run(api+"/"+name, func(t *testing.T) {
				if decode(t, raw) == nil {
					t.Fatal("existing rejection policy lost")
				}
			})
		}
	}
}
