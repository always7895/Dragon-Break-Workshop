package jsonx

import "testing"

func TestEscapePrefilterRiskDecisions(t *testing.T) {
	for _, tc := range []struct {
		name string
		raw  string
		need bool
	}{
		{"safe-scalar", `"\u0061"`, false},
		{"safe-mixed-hex", `"\u00aF"`, false},
		{"replacement", `"\ufffd"`, true},
		{"malformed", `"\u12xz"`, true},
		{"short", `"\u123"`, true},
		{"lone-low", `"\udc00"`, true},
		{"unpaired-high", `"\ud800"`, true},
		{"adjacent-pair", `"\ud83d\ude00"`, false},
		{"nonadjacent-pair", `"\ud83d\\\ude00"`, true},
		{"hidden-literal-high", `"\\ud83d\udc00"`, true},
		{"literal-replacement", `"\\ufffd"`, false},
		{"uppercase-u", `"\U0061"`, false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if got := needsDecodedStringValidation([]byte(tc.raw)); got != tc.need {
				t.Fatalf("needs token validation=%v want %v for %q", got, tc.need, tc.raw)
			}
		})
	}
}
