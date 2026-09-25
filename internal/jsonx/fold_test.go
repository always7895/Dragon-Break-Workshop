package jsonx

import (
	"encoding/json"
	"fmt"
	"strconv"
	"strings"
	"testing"
	"unicode"
	"unicode/utf8"
)

type foldAliasDocument struct {
	Setting bool                `json:"setting"`
	Sigma   bool                `json:"σ"`
	Other   bool                `json:"other"`
	Items   []foldAliasDocument `json:"items"`
}

var foldAliasFixtures = []struct {
	name, raw, path, first, second string
}{
	{"long_s", `{"setting":false,"ſetting":true}`, "$", "setting", "ſetting"},
	{"escaped_long_s", `{"setting":false,"\u017fetting":true}`, "$", "setting", "ſetting"},
	{"long_s_reversed", `{"ſetting":false,"setting":true}`, "$", "ſetting", "setting"},
	{"sigma", `{"σ":false,"ς":true}`, "$", "σ", "ς"},
	{"sigma_reversed", `{"ς":false,"σ":true}`, "$", "ς", "σ"},
	{"third_member", `{"setting":false,"other":false,"ſetting":true}`, "$", "setting", "ſetting"},
	{"third_member_reversed", `{"ſetting":false,"other":false,"setting":true}`, "$", "ſetting", "setting"},
	{"nested", `{"items":[{"setting":false,"ſetting":true}]}`, "$.items[0]", "setting", "ſetting"},
}

func foldAliasWasApplied(dst foldAliasDocument) bool {
	return dst.Setting || dst.Sigma || len(dst.Items) == 1 && dst.Items[0].Setting
}

func TestUniqueFoldRejectsDecoderAliases(t *testing.T) {
	for _, tc := range foldAliasFixtures {
		for _, api := range []string{"keys", "struct", "map"} {
			t.Run(tc.name+"/"+api, func(t *testing.T) {
				raw := []byte(tc.raw)
				// The real standard decoder is the field-alias oracle. These
				// are synthetic booleans, not operational authorization input.
				var witness foldAliasDocument
				if err := json.Unmarshal(raw, &witness); err != nil || !foldAliasWasApplied(witness) {
					t.Fatalf("fixture did not demonstrate a decoder alias: err=%v dst=%+v", err, witness)
				}
				var guarded foldAliasDocument
				guardedMap := map[string]any{"marker": "unchanged"}
				var err error
				switch api {
				case "keys":
					err = ValidateUniqueObjectKeys(raw, true)
				case "struct":
					err = DecodeOneUnique(raw, &guarded, true, true)
				case "map":
					err = DecodeOneUnique(raw, &guardedMap, true, true)
				}
				if err == nil {
					t.Fatalf("decoder-equivalent keys accepted by %s; std_alias_applied=true guarded_alias_applied=%t", api, foldAliasWasApplied(guarded))
				}
				want := fmt.Sprintf("duplicate JSON object key at %s: %q and %q", tc.path, tc.first, tc.second)
				if err.Error() != want {
					t.Fatalf("got %v, want %q", err, want)
				}
				if guarded.Setting || guarded.Sigma || guarded.Other || guarded.Items != nil || len(guardedMap) != 1 || guardedMap["marker"] != "unchanged" {
					t.Fatal("folded-key admission changed the destination before rejection")
				}
			})
		}
	}
}

func TestUniqueFoldKeepsPermissiveDecoding(t *testing.T) {
	for _, tc := range foldAliasFixtures {
		for _, unique := range []bool{false, true} {
			t.Run(tc.name+"/unique="+strconv.FormatBool(unique), func(t *testing.T) {
				var dst foldAliasDocument
				var err error
				if unique {
					err = DecodeOneUnique([]byte(tc.raw), &dst, true, false)
				} else {
					err = DecodeOne([]byte(tc.raw), &dst, true)
				}
				if err != nil || !foldAliasWasApplied(dst) {
					t.Fatalf("explicitly permissive mode changed: err=%v dst=%+v", err, dst)
				}
			})
		}
	}
}

func foldKeyPairJSON(left, right string) []byte {
	a, _ := json.Marshal(left)
	b, _ := json.Marshal(right)
	return []byte(`{` + string(a) + `:0,` + string(b) + `:1}`)
}

func TestUniqueFoldKeyPolicies(t *testing.T) {
	for _, tc := range []struct {
		name, left, right string
		collision         bool
	}{
		{"ascii", "Name", "name", true},
		{"long_s", "s", "ſ", true},
		{"sigma", "σ", "ς", true},
		{"kelvin", "K", "K", true},
		// Simple-fold alone must not loosen these legacy ToLower collisions.
		{"legacy_dotted_i", "i", "İ", true},
		{"legacy_dotted_i_reversed", "İ", "i", true},
		{"sharp_s_not_expanded", "ß", "SS", false},
		{"ligature_not_expanded", "ﬀ", "ff", false},
		{"fullwidth_distinct", "s", "Ｓ", false},
		{"no_unicode_normalization", "é", "e\u0301", false},
		{"diacritic_distinct", "s", "š", false},
	} {
		for _, fold := range []bool{false, true} {
			t.Run(tc.name+"/fold="+strconv.FormatBool(fold), func(t *testing.T) {
				err := ValidateUniqueObjectKeys(foldKeyPairJSON(tc.left, tc.right), fold)
				if (err != nil) != (fold && tc.collision) {
					t.Fatalf("wrong collision policy: err=%v fold=%t collision=%t", err, fold, tc.collision)
				}
			})
		}
	}
	t.Run("different_objects", func(t *testing.T) {
		if err := ValidateUniqueObjectKeys([]byte(`[{"s":0},{"ſ":1}]`), true); err != nil {
			t.Fatalf("keys in distinct objects collided: %v", err)
		}
	})
}

func TestUniqueFoldAllUnicodeEdges(t *testing.T) {
	scalars, simpleEdges, lowerEdges := 0, 0, 0
	check := func(kind string, a, b rune) {
		raw := foldKeyPairJSON("key_"+string(a)+"_tail", "key_"+string(b)+"_tail")
		err := ValidateUniqueObjectKeys(raw, true)
		if err == nil || !strings.HasPrefix(err.Error(), "duplicate JSON object key at $:") {
			t.Fatalf("%s edge %U -> %U escaped folded-key rejection: %v", kind, a, b, err)
		}
		if err := ValidateUniqueObjectKeys(raw, false); err != nil {
			t.Fatalf("%s edge %U -> %U rejected in exact-key mode: %v", kind, a, b, err)
		}
	}
	for r := rune(0); r <= utf8.MaxRune; r++ {
		if !utf8.ValidRune(r) {
			continue
		}
		scalars++
		if next := unicode.SimpleFold(r); next != r {
			if !strings.EqualFold(string(r), string(next)) {
				t.Fatalf("invalid standard-library simple-fold edge %U -> %U", r, next)
			}
			check("simple", r, next)
			simpleEdges++
		}
		if lower := unicode.ToLower(r); lower != r {
			check("legacy-lower", r, lower)
			lowerEdges++
		}
	}
	if scalars != 1112064 || simpleEdges == 0 || lowerEdges == 0 {
		t.Fatal("incomplete Unicode edge sweep")
	}
	t.Logf("Unicode %s: %d scalar values, %d nontrivial simple-fold edges, %d lowercase edges", unicode.Version, scalars, simpleEdges, lowerEdges)
}

func BenchmarkUniqueFoldInputs(b *testing.B) {
	for _, tc := range []struct{ name, raw string }{
		{"lower_ascii", `{"setting":true,"other":false}`},
		{"upper_ascii", `{"SETTING":true,"OTHER":false}`},
		{"non_ascii", `{"Σ":true,"ß":false,"é":1}`},
	} {
		b.Run(tc.name, func(b *testing.B) {
			raw := []byte(tc.raw)
			b.ReportAllocs()
			b.ResetTimer()
			for i := 0; i < b.N; i++ {
				if err := ValidateUniqueObjectKeys(raw, true); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}
