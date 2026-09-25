package hashx

import (
	"crypto/sha256"
	"encoding/hex"
	"strings"
	"testing"
)

// Preserve both original caller predicates as differential oracles.
func legacyVerifyFormat(value string) bool {
	if len(value) != 64 || value != strings.ToUpper(value) {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func legacyExtractFormat(value string) bool {
	if len(value) != 64 || value != strings.ToUpper(value) {
		return false
	}
	decoded, err := hex.DecodeString(value)
	return err == nil && len(decoded) == sha256.Size
}

func TestValidSHA256UpperCases(t *testing.T) {
	for _, tc := range []struct {
		name, value string
		want        bool
	}{
		{"zeros", strings.Repeat("0", 64), true},
		{"upper", strings.Repeat("ABCDEF0123456789", 4), true},
		{"empty", "", false},
		{"short", strings.Repeat("A", 63), false},
		{"long", strings.Repeat("A", 65), false},
		{"lower", strings.Repeat("a", 64), false},
		{"mixed", strings.Repeat("A", 63) + "f", false},
		{"prefix", "0x" + strings.Repeat("A", 62), false},
		{"space", strings.Repeat("A", 63) + " ", false},
		{"newline", strings.Repeat("A", 63) + "\n", false},
		{"nul", strings.Repeat("A", 63) + "\x00", false},
		{"fullwidth", strings.Repeat("A", 61) + "\uff21", false},
		{"replacement", strings.Repeat("A", 61) + "\ufffd", false},
		{"invalid_utf8", strings.Repeat("A", 63) + "\xff", false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			if got := ValidSHA256Upper(tc.value); got != tc.want {
				t.Fatalf("got %v, want %v", got, tc.want)
			}
			if legacyVerifyFormat(tc.value) != tc.want || legacyExtractFormat(tc.value) != tc.want {
				t.Fatal("legacy predicate disagrees with expected result")
			}
		})
	}
}

func TestValidSHA256UpperEveryBytePosition(t *testing.T) {
	value := []byte(strings.Repeat("A", 64))
	for position := range value {
		for b := 0; b < 256; b++ {
			value[position] = byte(b)
			s := string(value)
			want := b >= '0' && b <= '9' || b >= 'A' && b <= 'F'
			if ValidSHA256Upper(s) != want || legacyVerifyFormat(s) != want || legacyExtractFormat(s) != want {
				t.Fatalf("position %d byte %02x: expected %v", position, b, want)
			}
		}
		value[position] = 'A'
	}
}

func TestValidSHA256UpperNoAllocations(t *testing.T) {
	value := strings.Repeat("ABCDEF0123456789", 4)
	if count := testing.AllocsPerRun(100, func() { formatResult = ValidSHA256Upper(value) }); count != 0 {
		t.Fatalf("got %v allocations, want zero", count)
	}
}

var formatResult bool

func BenchmarkUpperDigestFormat(b *testing.B) {
	value := strings.Repeat("ABCDEF0123456789", 4)
	for _, tc := range []struct {
		name string
		fn   func(string) bool
	}{
		{"legacy_verify", legacyVerifyFormat},
		{"legacy_extract", legacyExtractFormat},
		{"candidate", ValidSHA256Upper},
	} {
		b.Run(tc.name, func(b *testing.B) {
			b.ReportAllocs()
			b.ResetTimer()
			for i := 0; i < b.N; i++ {
				formatResult = tc.fn(value)
			}
		})
	}
}
