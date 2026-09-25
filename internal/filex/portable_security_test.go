package filex

import (
	"fmt"
	"path/filepath"
	"reflect"
	"runtime"
	"strings"
	"testing"
	"unicode/utf16"
)

func TestPortablePathRejectsDeviceAliases(t *testing.T) {
	windowsWitnesses := 0
	for _, alias := range []struct{ name, value string }{
		{"console_in", "CONIN$"}, {"console_out", "CONOUT$"},
		{"com_super_1", "COM¹"}, {"com_super_2", "COM²"}, {"com_super_3", "COM³"},
		{"lpt_super_1", "LPT¹"}, {"lpt_super_2", "LPT²"}, {"lpt_super_3", "LPT³"},
	} {
		for _, casing := range []string{"upper", "lower"} {
			name := alias.value
			if casing == "lower" {
				name = strings.ToLower(name)
			}
			for _, shape := range []struct{ name, raw, component string }{
				{"bare", name, name},
				{"extension", name + ".bin", name + ".bin"},
				{"nested", "dir/" + name + ".bin", name + ".bin"},
				{"ancestor", name + "/safe.txt", name},
				{"space_before_extension", name + " .bin", name + " .bin"},
			} {
				t.Run(alias.name+"/"+casing+"/"+shape.name, func(t *testing.T) {
					if runtime.GOOS == "windows" && shape.name == "bare" {
						// Bare-name IsLocal is lexical: never open a device. Its
						// extension policy is host-version dependent and not used.
						if filepath.IsLocal(shape.raw) {
							t.Fatal("fixture lacks the Windows reserved-name witness")
						}
						windowsWitnesses++
					}
					got, err := ValidatePortableRelative(shape.raw)
					if err == nil {
						t.Fatalf("reserved device alias accepted: %q -> %q", shape.raw, got)
					}
					want := fmt.Sprintf("portable path uses a Windows-reserved name: %q", shape.component)
					if got != "" || err.Error() != want {
						t.Fatalf("got %q, %v; want empty path, %q", got, err, want)
					}
				})
			}
		}
	}
	for _, tc := range []struct{ name, raw, component string }{
		{"con", "CON .txt", "CON .txt"},
		{"lpt", "LPT1 .bin", "LPT1 .bin"},
		{"aux", "AUX  .cfg", "AUX  .cfg"},
		{"nul", "dir/NUL .txt", "NUL .txt"},
	} {
		t.Run("legacy_spaces/"+tc.name, func(t *testing.T) {
			got, err := ValidatePortableRelative(tc.raw)
			if err == nil {
				t.Fatalf("reserved device alias accepted: %q -> %q", tc.raw, got)
			}
			want := fmt.Sprintf("portable path uses a Windows-reserved name: %q", tc.component)
			if got != "" || err.Error() != want {
				t.Fatalf("got %q, %v; want empty path, %q", got, err, want)
			}
		})
	}
	if runtime.GOOS == "windows" && windowsWitnesses != 16 {
		t.Fatal("incomplete Windows bare-name witness set")
	}
	t.Logf("Windows bare-name lexical witnesses: %d (no device I/O)", windowsWitnesses)
}

func TestPortablePathRejectsInvalidUnicode(t *testing.T) {
	for _, tc := range []struct{ name, raw, want string }{
		{"invalid_byte", "bad\xff.txt", "portable path is not valid UTF-8"},
		{"overlong", "bad\xc0\xaf.txt", "portable path is not valid UTF-8"},
		{"surrogate_utf8", "bad\xed\xa0\x80.txt", "portable path is not valid UTF-8"},
		{"truncated", "dir/\xe2\x82", "portable path is not valid UTF-8"},
		{"replacement", "bad\ufffd.txt", "portable path contains Unicode replacement character U+FFFD"},
		{"replacement_ancestor", "bad\ufffd/safe.txt", "portable path contains Unicode replacement character U+FFFD"},
	} {
		t.Run(tc.name, func(t *testing.T) {
			got, err := ValidatePortableRelative(tc.raw)
			if err == nil {
				t.Fatalf("invalid Unicode path accepted: %q -> %q", tc.raw, got)
			}
			if got != "" || err.Error() != tc.want {
				t.Fatalf("got %q, %v; want empty path, %q", got, err, tc.want)
			}
		})
	}
}

func TestPortablePathUTF16ReplacementWitness(t *testing.T) {
	// This is a conversion witness, not an actual filesystem observation.
	a, b := "bad\xff.txt", "bad\ufffd.txt"
	if a == b || !reflect.DeepEqual(utf16.Encode([]rune(a)), utf16.Encode([]rune(b))) {
		t.Fatal("fixture did not demonstrate loss of raw identity in rune/UTF-16 conversion")
	}
}

func TestPortablePathPreservesSafeSpellings(t *testing.T) {
	for _, raw := range []string{
		"COM0", "COM10", "LPT0", "LPT10", "COM¹extra", "LPT⁴",
		"CONIN", "CONIN$x", "CONOUT$backup", "xCON", "file.CON", "conifer.txt",
		"dir/COM10 .bin", "繁體中文/麵包.txt", "emoji/😀.txt", "\ufefffile.txt", "é.txt", "e\u0301.txt",
	} {
		t.Run(raw, func(t *testing.T) {
			got, err := ValidatePortableRelative(raw)
			if err != nil || got != raw {
				t.Fatalf("safe spelling changed: %q -> %q, %v", raw, got, err)
			}
		})
	}
}

func TestPortablePathRetainsBounds(t *testing.T) {
	for _, tc := range []struct {
		name, raw string
		ok        bool
	}{
		{"component_exact", strings.Repeat("a", 120), true},
		{"component_over", strings.Repeat("a", 121), false},
		{"path_exact", strings.Repeat("a", 120) + "/" + strings.Repeat("b", 119), true},
		{"path_over", strings.Repeat("a", 120) + "/" + strings.Repeat("b", 120), false},
	} {
		t.Run(tc.name, func(t *testing.T) {
			got, err := ValidatePortableRelative(tc.raw)
			if (err == nil) != tc.ok || tc.ok && got != tc.raw || !tc.ok && got != "" {
				t.Fatalf("wrong byte-bound policy: got %q, %v", got, err)
			}
		})
	}
	for _, raw := range []string{"CON", "NUL.txt", "CLOCK$", "AUX.json", "COM1", "LPT9.bin"} {
		t.Run("legacy/"+raw, func(t *testing.T) {
			_, err := ValidatePortableRelative(raw)
			if want := fmt.Sprintf("portable path uses a Windows-reserved name: %q", raw); err == nil || err.Error() != want {
				t.Fatalf("legacy reserved-name policy changed: %v", err)
			}
		})
	}
}
