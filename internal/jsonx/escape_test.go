package jsonx

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"reflect"
	"runtime"
	"strings"
	"testing"
	"unicode/utf8"
)

// referenceAccepts is a complete token-based oracle. It deliberately has no
// dependency on the candidate prefilter: it first applies the raw UTF-8/raw
// replacement policy, then checks every decoded string token, syntax, and the
// exactly-one-top-level-value policy independently.
func referenceAccepts(raw []byte) bool {
	if !utf8.Valid(raw) || bytes.Contains(raw, []byte("\xef\xbf\xbd")) {
		return false
	}
	raw = bytes.TrimPrefix(raw, []byte{0xef, 0xbb, 0xbf})

	tokens := json.NewDecoder(bytes.NewReader(raw))
	tokens.UseNumber()
	for {
		token, err := tokens.Token()
		if errors.Is(err, io.EOF) {
			break
		}
		if err != nil {
			return false
		}
		if text, ok := token.(string); ok && strings.ContainsRune(text, '\uFFFD') {
			return false
		}
	}

	one := json.NewDecoder(bytes.NewReader(raw))
	one.UseNumber()
	var value any
	if err := one.Decode(&value); err != nil {
		return false
	}
	var extra any
	return errors.Is(one.Decode(&extra), io.EOF)
}

func mustStdDecode(t testing.TB, raw []byte, want any) {
	t.Helper()
	var got any
	if err := json.Unmarshal(raw, &got); err != nil {
		t.Fatalf("encoding/json fixture decode: %v", err)
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("encoding/json fixture mismatch: got %#v want %#v", got, want)
	}
}

func assertCandidate(t testing.TB, raw []byte, want bool) {
	t.Helper()
	var value any
	got := DecodeOne(raw, &value, false) == nil
	oracle := referenceAccepts(raw)
	if got != want || oracle != want {
		t.Fatalf("candidate=%v oracle=%v want=%v raw=%q", got, oracle, want, raw)
	}
}

func TestEscapeActiveFixtureSemantics(t *testing.T) {
	active := []byte(`{"x":"` + strings.Repeat(`\u0061`, 512) + `"}`)
	mustStdDecode(t, active, map[string]any{"x": strings.Repeat("a", 512)})
	assertCandidate(t, active, true)

	pair := []byte(`{"x":["\ud83d\ude00","\uD83D\uDE03"]}`)
	mustStdDecode(t, pair, map[string]any{"x": []any{"😀", "😃"}})
	assertCandidate(t, pair, true)

	literal := []byte(`{"x":"\\u0061"}`)
	mustStdDecode(t, literal, map[string]any{"x": `\u0061`})
	assertCandidate(t, literal, true)
}

func TestEscapeReferenceCases(t *testing.T) {
	cases := []struct {
		name string
		raw  string
		ok   bool
	}{
		{"scalar", `"\u0061"`, true},
		{"key-value", `{ "\u0061": ["\ud83d\ude00"] }`, true},
		{"nested-arrays", `[["\u0061", {"x":"\u00AF"}]]`, true},
		{"overwritten-duplicate-value", `{"x":"\u0061","x":"\u0062"}`, true},
		{"escaped-replacement", `"\ufffd"`, false},
		{"lone-high-surrogate", `"\ud800"`, false},
		{"lone-low-surrogate", `"\udc00"`, false},
		{"malformed-hex", `"\u12xz"`, false},
		{"short-hex", `"\u123"`, false},
		{"upper-hex", `"\u00AF"`, true},
		{"lower-hex", `"\u00af"`, true},
		{"literal-backslash-replacement", `"\\ufffd"`, true},
		{"trailing-value", `{} {}`, false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			assertCandidate(t, []byte(tc.raw), tc.ok)
		})
	}

	var duplicate map[string]string
	if err := DecodeOne([]byte(`{"x":"\u0061","x":"\u0062"}`), &duplicate, true); err != nil || duplicate["x"] != "b" {
		t.Fatalf("duplicate-last-wins changed: %v %#v", err, duplicate)
	}
}

func TestEscapeGeneratedBoundedCases(t *testing.T) {
	// 16 single code units, 64 paired-surrogate mixed-parity cases, and four
	// replacement/parity cases: 84 generated cases with no per-case test event.
	for _, unit := range []string{"0000", "0020", "0061", "00af", "00AF", "07ff", "0800", "d7ff", "d800", "dbff", "dc00", "dfff", "e000", "ffff", "D83D", "DE00"} {
		lower := strings.ToLower(unit)
		isSurrogate := lower >= "d800" && lower <= "dfff"
		assertCandidate(t, []byte(`"\u`+unit+`"`), !isSurrogate)
	}

	pairs := []struct {
		high, low string
		decoded   string
	}{
		{"d800", "dc00", "\U00010000"},
		{"dbff", "dfff", "\U0010FFFF"},
		{"d83d", "de00", "\U0001F600"},
		{"D83D", "DE03", "\U0001F603"},
	}
	for _, pair := range pairs {
		for left := 1; left <= 4; left++ {
			for right := 1; right <= 4; right++ {
				raw := `"` + strings.Repeat(`\`, left) + `u` + pair.high + strings.Repeat(`\`, right) + `u` + pair.low + `"`
				leftLiteral := strings.Repeat(`\`, left/2)
				rightLiteral := strings.Repeat(`\`, right/2)

				var want string
				switch {
				case left%2 == 0:
					want = leftLiteral + "u" + pair.high
					if right%2 == 0 {
						want += rightLiteral + "u" + pair.low
					} else {
						want += rightLiteral + "\uFFFD"
					}
				case right == 1:
					want = leftLiteral + pair.decoded
				case right%2 == 0:
					want = leftLiteral + "\uFFFD" + rightLiteral + "u" + pair.low
				default:
					want = leftLiteral + "\uFFFD" + rightLiteral + "\uFFFD"
				}

				if pair.high == "d83d" && pair.low == "de00" && left == 3 && right == 3 {
					const rawThreeThree = `"\\\ud83d\\\ude00"`
					const wantThreeThree = "\u005c\uFFFD\u005c\uFFFD"
					if raw != rawThreeThree || want != wantThreeThree {
						t.Fatalf("three/three surrogate anchor changed: raw=%q want=%q", raw, want)
					}
					mustStdDecode(t, []byte(rawThreeThree), wantThreeThree)
				}
				mustStdDecode(t, []byte(raw), want)
				assertCandidate(t, []byte(raw), left%2 == 0 && right%2 == 0 || left%2 == 1 && right == 1)
			}
		}
	}

	for slashes := 1; slashes <= 4; slashes++ {
		raw := `"` + strings.Repeat(`\`, slashes) + `ufffd"`
		assertCandidate(t, []byte(raw), slashes%2 == 0)
	}
}

func TestEscapeExistingPolicies(t *testing.T) {
	bom := append([]byte{0xef, 0xbb, 0xbf}, []byte(`{"x":"\u0061"}`)...)
	assertCandidate(t, bom, true)
	assertCandidate(t, []byte{0xff}, false)

	var number map[string]any
	if err := DecodeOne([]byte(`{"n":12345678901234567890}`), &number, false); err != nil {
		t.Fatal(err)
	}
	if got, ok := number["n"].(json.Number); !ok || got.String() != "12345678901234567890" {
		t.Fatalf("number policy changed: %#v", number)
	}

	var destination struct {
		Known int `json:"known"`
	}
	if err := DecodeOne([]byte(`{"known":1,"unknown":2}`), &destination, true); err == nil {
		t.Fatal("unknown-field policy changed")
	}
}

// countActiveUnicodeEscapes is a benchmark-fixture self-check, independent of
// the candidate prefilter. It counts odd backslash runs followed by lowercase u.
func countActiveUnicodeEscapes(raw []byte) int {
	count := 0
	for i := 0; i < len(raw); {
		if raw[i] != '\\' {
			i++
			continue
		}
		start := i
		for i < len(raw) && raw[i] == '\\' {
			i++
		}
		if (i-start)%2 == 1 && i < len(raw) && raw[i] == 'u' {
			count++
		}
	}
	return count
}

func TestEscapePrefilterBoundaries(t *testing.T) {
	for _, unit := range []struct {
		name string
		hex  string
		ok   bool
	}{
		{"nul", "0000", true},
		{"ascii-edge", "007f", true},
		{"two-byte-edge", "07ff", true},
		{"three-byte-start", "0800", true},
		{"before-surrogates", "d7ff", true},
		{"after-surrogates", "e000", true},
		{"before-replacement", "fffc", true},
		{"replacement", "fffd", false},
		{"after-replacement", "fffe", true},
		{"maximum", "ffff", true},
		{"mixed-hex", "00aF", true},
	} {
		t.Run(unit.name, func(t *testing.T) {
			assertCandidate(t, []byte(`"\u`+unit.hex+`"`), unit.ok)
		})
	}

	for _, tc := range []struct {
		name string
		raw  string
		ok   bool
	}{
		{"minimum-pair", `"\ud800\udc00"`, true},
		{"maximum-pair", `"\udbff\udfff"`, true},
		{"lone-high", `"\ud800"`, false},
		{"lone-low", `"\udc00"`, false},
		{"reversed", `"\udc00\ud800"`, false},
		{"high-high", `"\ud800\ud801"`, false},
		{"low-low", `"\udc00\udc01"`, false},
		{"uppercase-u-invalid", `"\U0061"`, false},
		{"literal-high-cannot-shelter-low", `"\\ud83d\udc00"`, false},
		{"literal-replacement", `"\\ufffd"`, true},
		{"three-slash-high-adjacent-low", `"\\\ud83d\udc00"`, true},
		{"three-slash-high-nonadjacent-low", `"\\\ud83d\\\udc00"`, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			assertCandidate(t, []byte(tc.raw), tc.ok)
		})
	}
}

func TestEscapePrefilterRiskContexts(t *testing.T) {
	for _, tc := range []struct {
		name string
		raw  string
		ok   bool
	}{
		{"active-key", `{ "\ufffd": 1 }`, false},
		{"active-value", `{ "x": "\ufffd" }`, false},
		{"overwritten-bad-duplicate-value", `{ "x": "\ufffd", "x": "ok" }`, false},
		{"overwriting-bad-duplicate-value", `{ "x": "ok", "x": "\ud800" }`, false},
		{"nested-value", `{ "x": [{ "y": "\udc00" }] }`, false},
		{"safe-escape-malformed-tail", `{ "x": "\u0061",`, false},
		{"safe-escape-trailing-value", `{ "x": "\u0061" } {}`, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			assertCandidate(t, []byte(tc.raw), tc.ok)
		})
	}
}

func checkFixtureActiveUnicodeCount(t testing.TB, raw []byte, want int) {
	t.Helper()
	if got := countActiveUnicodeEscapes(raw); got != want {
		t.Fatalf("active unicode fixture count: got %d want %d", got, want)
	}
}

func checkEscapedTokensFixture(t testing.TB, raw []byte) {
	t.Helper()
	checkFixtureActiveUnicodeCount(t, raw, 2048)
	var got []string
	if err := json.Unmarshal(raw, &got); err != nil {
		t.Fatalf("escaped-token fixture decode: %v", err)
	}
	if len(got) != 2048 {
		t.Fatalf("escaped-token fixture length: %d", len(got))
	}
	for _, value := range got {
		if value != "a" {
			t.Fatalf("escaped-token fixture value: %q", value)
		}
	}
}

func BenchmarkEscapeProfiles(b *testing.B) {
	profiles := []struct {
		name  string
		raw   []byte
		check func(testing.TB, []byte)
	}{
		{
			name:  "escaped-tokens",
			raw:   []byte(`[` + strings.Repeat(`"\u0061",`, 2047) + `"\u0061"]`),
			check: checkEscapedTokensFixture,
		},
		{
			name: "active-unicode",
			raw:  []byte(`{"x":"` + strings.Repeat(`\u0061`, 512) + `"}`),
			check: func(tb testing.TB, raw []byte) {
				checkFixtureActiveUnicodeCount(tb, raw, 512)
				mustStdDecode(tb, raw, map[string]any{"x": strings.Repeat("a", 512)})
			},
		},
		{
			name: "surrogate",
			raw:  []byte(`{"x":["\ud83d\ude00","\ud83d\ude03"]}`),
			check: func(tb testing.TB, raw []byte) {
				checkFixtureActiveUnicodeCount(tb, raw, 4)
				mustStdDecode(tb, raw, map[string]any{"x": []any{"😀", "😃"}})
			},
		},
		{
			name: "literal-backslash",
			raw:  []byte(`{"x":"\\u0061"}`),
			check: func(tb testing.TB, raw []byte) {
				checkFixtureActiveUnicodeCount(tb, raw, 0)
				mustStdDecode(tb, raw, map[string]any{"x": `\u0061`})
			},
		},
	}
	for _, profile := range profiles {
		b.Run(profile.name, func(b *testing.B) {
			if runtime.GOMAXPROCS(0) != 1 {
				b.Fatalf("benchmark requires GOMAXPROCS=1, got %d", runtime.GOMAXPROCS(0))
			}
			profile.check(b, profile.raw)
			if !referenceAccepts(profile.raw) {
				b.Fatal("fixture rejected by independent oracle")
			}
			b.ReportAllocs()
			b.SetBytes(int64(len(profile.raw)))
			b.ResetTimer()
			for i := 0; i < b.N; i++ {
				var value any
				if err := DecodeOne(profile.raw, &value, false); err != nil {
					b.Fatal(err)
				}
			}
		})
	}
}
