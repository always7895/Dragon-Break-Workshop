package jsonx

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/utf8x"
)

// The frozen pre-repair algorithm below is used only for shallow diagnostics
// and bounded benchmarks (at most 256 levels), never full-depth stress.
func legacyUniqueKeysForTest(data []byte, foldCase bool) error {
	text, err := utf8x.Decode(data)
	if err != nil {
		return err
	}
	normalized := bytes.TrimSpace([]byte(text))
	if len(normalized) == 0 {
		return errors.New("JSON document is empty")
	}
	dec := json.NewDecoder(bytes.NewReader(normalized))
	dec.UseNumber()
	if err := legacyUniqueValueForTest(dec, "$", foldCase); err != nil {
		return err
	}
	if _, err := dec.Token(); !errors.Is(err, io.EOF) {
		if err == nil {
			return errors.New("JSON document contains multiple top-level values")
		}
		return fmt.Errorf("JSON document contains trailing data: %w", err)
	}
	return nil
}

func legacyUniqueValueForTest(dec *json.Decoder, path string, foldCase bool) error {
	token, err := dec.Token()
	if err != nil {
		return err
	}
	delim, ok := token.(json.Delim)
	if !ok {
		return nil
	}
	switch delim {
	case '{':
		seen := map[string]string{}
		for dec.More() {
			keyToken, err := dec.Token()
			if err != nil {
				return err
			}
			key, ok := keyToken.(string)
			if !ok {
				return fmt.Errorf("JSON object key at %s is not a string", path)
			}
			normalizedKey := key
			if foldCase {
				normalizedKey = strings.ToLower(key)
			}
			if prior, exists := seen[normalizedKey]; exists {
				return fmt.Errorf("duplicate JSON object key at %s: %q and %q", path, prior, key)
			}
			seen[normalizedKey] = key
			if err := legacyUniqueValueForTest(dec, path+"."+key, foldCase); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil {
			return err
		}
		if end != json.Delim('}') {
			return fmt.Errorf("JSON object at %s has invalid terminator", path)
		}
	case '[':
		index := 0
		for dec.More() {
			if err := legacyUniqueValueForTest(dec, fmt.Sprintf("%s[%d]", path, index), foldCase); err != nil {
				return err
			}
			index++
		}
		end, err := dec.Token()
		if err != nil {
			return err
		}
		if end != json.Delim(']') {
			return fmt.Errorf("JSON array at %s has invalid terminator", path)
		}
	default:
		return fmt.Errorf("unexpected JSON delimiter %q at %s", delim, path)
	}
	return nil
}

func TestUniqueIterativeDiagnosticParity(t *testing.T) {
	for _, tc := range []struct{ name, raw string }{
		{"empty", ""},
		{"scalar", "0"},
		{"empty_object", "{}"},
		{"empty_array", "[]"},
		{"siblings", `{"a":{"x":1},"b":{"x":2}}`},
		{"array_siblings", `[{"x":1},{"x":2}]`},
		{"duplicate", `{"x":1,"x":2}`},
		{"empty_duplicate", `{"":1,"":2}`},
		{"third_key_duplicate", `{"x":0,"y":1,"x":2}`},
		{"map_with_empty_key", `{"z":0,"x":1,"":2,"z":3}`},
		{"folded", `{"X":1,"x":2}`},
		{"escaped_key", `{"x":1,"\u0078":2}`},
		{"kelvin_fold", `{"K":1,"K":2}`},
		{"sharp_s_distinct", `{"ß":1,"SS":2}`},
		{"nested_duplicate", `{"a":[[],{"b":[0,{}, {"x":1,"x":2}]}]}`},
		{"punctuation", `{"a.b":{"[x]":[{"v":1,"v":2}]}}`},
		{"object_eof", "{"},
		{"array_eof", "["},
		{"missing_value", `{"a":}`},
		{"missing_colon", `{"a" 1}`},
		{"missing_comma", `{"a":1 "b":2}`},
		{"array_comma", `[0 1]`},
		{"trailing_comma", `[0,]`},
		{"wrong_array_close", `[}`},
		{"wrong_object_close", `{"a":0]`},
		{"multiple_roots", `{} []`},
		{"trailing_garbage", `{} invalid`},
		{"truncated_string", `{"a":"x`},
		{"bad_escape", `{"a":"\u12xz"}`},
	} {
		for _, fold := range []bool{false, true} {
			t.Run(tc.name+"/fold="+strconv.FormatBool(fold), func(t *testing.T) {
				old := legacyUniqueKeysForTest([]byte(tc.raw), fold)
				got := ValidateUniqueObjectKeys([]byte(tc.raw), fold)
				if (old == nil) != (got == nil) || old != nil && old.Error() != got.Error() {
					t.Fatalf("diagnostic changed: old=%v current=%v", old, got)
				}
			})
		}
	}
}

func TestUniqueIterativePaths(t *testing.T) {
	for _, tc := range []struct{ name, raw, want string }{
		{"completed_children", `{"a":[[],{"b":[0,{}, {"x":1,"x":2}]}]}`, `duplicate JSON object key at $.a[1].b[2]: "x" and "x"`},
		{"root_array", `[[],{}, {"x":1,"x":2}]`, `duplicate JSON object key at $[2]: "x" and "x"`},
		{"punctuation", `{"a.b":{"[x]":[{"v":1,"v":2}]}}`, `duplicate JSON object key at $.a.b.[x][0]: "v" and "v"`},
		{"empty_key", `{"":{"x":1,"x":2}}`, `duplicate JSON object key at $.: "x" and "x"`},
	} {
		t.Run(tc.name, func(t *testing.T) {
			err := ValidateUniqueObjectKeys([]byte(tc.raw), true)
			if err == nil || err.Error() != tc.want {
				t.Fatalf("got %v, want %q", err, tc.want)
			}
		})
	}
}

func nestedValidationJSON(depth int, shape, leaf string) []byte {
	var raw strings.Builder
	raw.Grow(depth*6 + len(leaf))
	closers := make([]byte, depth)
	for i := 0; i < depth; i++ {
		if shape == "object" || shape == "mixed" && i%2 == 0 {
			raw.WriteString(`{"x":`)
			closers[i] = '}'
		} else {
			raw.WriteByte('[')
			closers[i] = ']'
		}
	}
	raw.WriteString(leaf)
	for i := len(closers) - 1; i >= 0; i-- {
		raw.WriteByte(closers[i])
	}
	return []byte(raw.String())
}

func validationTestAPI(t *testing.T, api string, raw []byte) error {
	t.Helper()
	var dst any
	switch api {
	case "plain":
		return DecodeOne(raw, &dst, false)
	case "unique":
		return DecodeOneUnique(raw, &dst, false, true)
	case "keys":
		return ValidateUniqueObjectKeys(raw, true)
	case "strings":
		return validateDecodedStrings(raw)
	case "file":
		path := filepath.Join(t.TempDir(), "fixture.json")
		if err := os.WriteFile(path, raw, 0o600); err != nil {
			t.Fatal(err)
		}
		return ReadFile(path, int64(len(raw)), &dst, false)
	default:
		t.Fatalf("unknown test API %q", api)
		return nil
	}
}

func TestJSONDepthBoundary(t *testing.T) {
	for _, shape := range []string{"array", "object", "mixed"} {
		for _, depth := range []int{0, 1, 256, 9999, 10000, 10001} {
			raw := nestedValidationJSON(depth, shape, "0")
			for _, api := range []string{"plain", "unique", "keys", "strings", "file"} {
				t.Run(shape+"/"+strconv.Itoa(depth)+"/"+api, func(t *testing.T) {
					err := validationTestAPI(t, api, raw)
					if depth <= 10000 {
						if err != nil {
							t.Fatalf("within-bound input rejected: %v", err)
						}
						return
					}
					if err == nil {
						t.Fatal("over-depth input accepted")
					}
					if api != "plain" && api != "file" && err.Error() != "JSON document exceeds maximum nesting depth 10000" {
						t.Fatalf("wrong application depth error: %v", err)
					}
				})
			}
		}
	}
}

func TestJSONRiskyEscapeDepthPrecedence(t *testing.T) {
	for _, depth := range []int{0, 10000, 10001} {
		for _, api := range []string{"plain", "unique", "keys", "strings", "file"} {
			t.Run(strconv.Itoa(depth)+"/"+api, func(t *testing.T) {
				raw := nestedValidationJSON(depth, "mixed", `"\ufffd"`)
				want := "JSON string contains Unicode replacement character U+FFFD"
				if depth > 10000 {
					want = "JSON document exceeds maximum nesting depth 10000"
				}
				err := validationTestAPI(t, api, raw)
				if err == nil || err.Error() != want {
					t.Fatalf("got %v, want %q", err, want)
				}
			})
		}
	}
}

func TestJSONDeepMalformedAndWideDuplicate(t *testing.T) {
	for _, depth := range []int{256, 10000} {
		raw := nestedValidationJSON(depth, "mixed", "0")
		for _, api := range []string{"plain", "unique", "keys", "file"} {
			t.Run("truncated/"+strconv.Itoa(depth)+"/"+api, func(t *testing.T) {
				if validationTestAPI(t, api, raw[:len(raw)-1]) == nil {
					t.Fatal("truncated nested input accepted")
				}
			})
		}
	}
	t.Run("wide_duplicate_at_end", func(t *testing.T) {
		var raw strings.Builder
		raw.WriteByte('{')
		for i := 0; i < 256; i++ {
			fmt.Fprintf(&raw, `"k%d":0,`, i)
		}
		raw.WriteString(`"k0":1}`)
		err := ValidateUniqueObjectKeys([]byte(raw.String()), false)
		if err == nil || err.Error() != `duplicate JSON object key at $: "k0" and "k0"` {
			t.Fatalf("wrong wide-object duplicate error: %v", err)
		}
	})
}

type unicodeValidationSink struct{ calls int }

func (s *unicodeValidationSink) UnmarshalJSON([]byte) error {
	s.calls++
	return nil
}

func TestUnicodePolicyBeforeDestinationDecoding(t *testing.T) {
	for _, unique := range []bool{false, true} {
		decode := func(raw []byte, dst any) error {
			if unique {
				return DecodeOneUnique(raw, dst, false, true)
			}
			return DecodeOne(raw, dst, false)
		}
		t.Run("custom/unique="+strconv.FormatBool(unique), func(t *testing.T) {
			var dst unicodeValidationSink
			err := decode([]byte(`{"x":"\ufffd"}`), &dst)
			if err == nil || dst.calls != 0 {
				t.Fatalf("untrusted string reached custom decoder: error=%v calls=%d", err, dst.calls)
			}
			if err := decode([]byte(`{"x":"\\ufffd"}`), &dst); err != nil || dst.calls != 1 {
				t.Fatalf("valid literal escape rejected: error=%v calls=%d", err, dst.calls)
			}
		})
		t.Run("raw_message/unique="+strconv.FormatBool(unique), func(t *testing.T) {
			dst := json.RawMessage("unchanged")
			if err := decode([]byte(`{"x":"\ud800"}`), &dst); err == nil || string(dst) != "unchanged" {
				t.Fatalf("untrusted raw message accepted or destination changed: error=%v dst=%q", err, dst)
			}
		})
		t.Run("ignored_field/unique="+strconv.FormatBool(unique), func(t *testing.T) {
			var dst struct{ Known int }
			if decode([]byte(`{"unknown":"\udc00"}`), &dst) == nil {
				t.Fatal("ignored field bypassed decoded-string policy")
			}
		})
	}
}

func BenchmarkUniqueTraversal(b *testing.B) {
	for _, depth := range []int{32, 128, 256} {
		raw := nestedValidationJSON(depth, "mixed", "0")
		for _, variant := range []struct {
			name string
			fn   func([]byte, bool) error
		}{
			{"legacy", legacyUniqueKeysForTest},
			{"iterative", ValidateUniqueObjectKeys},
		} {
			b.Run(strconv.Itoa(depth)+"/"+variant.name, func(b *testing.B) {
				b.ReportAllocs()
				b.ResetTimer()
				for i := 0; i < b.N; i++ {
					if err := variant.fn(raw, true); err != nil {
						b.Fatal(err)
					}
				}
			})
		}
	}
}
