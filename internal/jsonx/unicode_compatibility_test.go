package jsonx

import (
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestCandidateStringPolicyCompatibility(t *testing.T) {
	t.Run("duplicate-string-last-wins", func(t *testing.T) {
		var dst map[string]string
		if err := DecodeOne([]byte(`{"x":"first","x":"last"}`), &dst, true); err != nil || dst["x"] != "last" {
			t.Fatalf("duplicate policy: %v %#v", err, dst)
		}
	})
	for _, fold := range []bool{false, true} {
		name := "distinct-case"
		if fold {
			name = "folded-duplicate"
		}
		t.Run(name, func(t *testing.T) {
			var dst any
			err := DecodeOneUnique([]byte(`{"x":"first","X":"last"}`), &dst, false, fold)
			if (err != nil) != fold {
				t.Fatalf("fold-case policy: %v", err)
			}
		})
	}
	for api, decode := range unicodeAuditReaders() {
		for name, raw := range map[string][]byte{
			"bom":          append([]byte{0xef, 0xbb, 0xbf}, []byte(`{"x":"ok"}`)...),
			"huge-number":  []byte(`{"x":1e10000}`),
			"nested-valid": []byte(`{"x":[{"a":"\ud83d\ude00"},["ok"]]}`),
		} {
			t.Run(api+"/"+name, func(t *testing.T) {
				if err := decode(t, raw); err != nil {
					t.Fatal(err)
				}
			})
		}
		for name, raw := range map[string]string{"bad-escape": `{"x":"\uZZZZ"}`, "short-escape": `{"x":"\u12"}`, "truncated-object": `{"x":`, "truncated-array": `[[`, "trailing-garbage": `{} invalid`} {
			t.Run(api+"/"+name, func(t *testing.T) {
				if decode(t, []byte(raw)) == nil {
					t.Fatal("malformed JSON accepted")
				}
			})
		}
	}
	t.Run("ReadFile-size-limit", func(t *testing.T) {
		path := filepath.Join(t.TempDir(), "bounded.json")
		raw := []byte(`{"x":"valid"}`)
		if err := os.WriteFile(path, raw, 0600); err != nil {
			t.Fatal(err)
		}
		var dst any
		if ReadFile(path, int64(len(raw)-1), &dst, false) == nil {
			t.Fatal("size limit ignored")
		}
		if err := ReadFile(path, int64(len(raw)), &dst, false); err != nil {
			t.Fatal(err)
		}
	})
	t.Run("UseNumber-preserved", func(t *testing.T) {
		var dst map[string]any
		if err := DecodeOne([]byte(`{"x":123456789012345678901234567890}`), &dst, false); err != nil {
			t.Fatal(err)
		}
		if n, ok := dst["x"].(json.Number); !ok || n.String() != "123456789012345678901234567890" {
			t.Fatalf("numeric precision lost: %#v", dst)
		}
	})
}

func TestCandidateErrorOrdering(t *testing.T) {
	t.Run("decoded-string-before-unknown-field", func(t *testing.T) {
		var dst struct {
			Known int `json:"known"`
		}
		err := DecodeOne([]byte(`{"unknown":"\ufffd"}`), &dst, true)
		if err == nil || err.Error() != "JSON string contains Unicode replacement character U+FFFD" {
			t.Fatalf("wrong precedence: %v", err)
		}
	})
	t.Run("duplicate-key-before-its-value", func(t *testing.T) {
		err := ValidateUniqueObjectKeys([]byte(`{"x":"ok","x":"\ufffd"}`), true)
		if err == nil || !strings.Contains(err.Error(), "duplicate JSON object key") {
			t.Fatalf("wrong precedence: %v", err)
		}
	})
}

func BenchmarkUnicodeCandidate(b *testing.B) {
	profiles := []struct {
		name string
		raw  []byte
	}{
		{"small", []byte(`{"x":"ordinary","n":123}`)},
		{"large-string", []byte(`{"x":"` + strings.Repeat("a", 65536) + `"}`)},
		{"many-tokens", []byte(`[` + strings.Repeat(`"x",`, 2047) + `"x"]`)},
		{"nested-256", []byte(strings.Repeat("[", 256) + `"ok"` + strings.Repeat("]", 256))},
		{"escaped-tokens", []byte(`[` + strings.Repeat(`"\u0061",`, 2047) + `"\u0061"]`)},
	}
	for _, profile := range profiles {
		b.Run(profile.name, func(b *testing.B) {
			for _, api := range []string{"DecodeOne", "DecodeOneUnique", "ValidateUniqueObjectKeys", "ReadFile"} {
				b.Run(api, func(b *testing.B) {
					path := filepath.Join(b.TempDir(), "fixture.json")
					if api == "ReadFile" {
						if err := os.WriteFile(path, profile.raw, 0600); err != nil {
							b.Fatal(err)
						}
					}
					b.ReportAllocs()
					b.SetBytes(int64(len(profile.raw)))
					b.ResetTimer()
					for i := 0; i < b.N; i++ {
						var dst any
						var err error
						switch api {
						case "DecodeOne":
							err = DecodeOne(profile.raw, &dst, false)
						case "DecodeOneUnique":
							err = DecodeOneUnique(profile.raw, &dst, false, true)
						case "ValidateUniqueObjectKeys":
							err = ValidateUniqueObjectKeys(profile.raw, true)
						case "ReadFile":
							err = ReadFile(path, int64(len(profile.raw)), &dst, false)
						}
						if err != nil {
							b.Fatal(err)
						}
					}
				})
			}
		})
	}
}
