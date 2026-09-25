package conflictsurface

import (
	"strings"
	"testing"
)

// Pure string policy tests for normalizeRelativePath; no filesystem or
// Windows device qualification is involved.

func TestNormalizeRejectsDeviceBasenameSpaces(t *testing.T) {
	inputs := []string{
		"CON .esp",
		"NUL  .cache.esm",
		"dir/AUX .dds",
		"textures/COM1 .dds",
		"COM¹ .esm",
		"lpt²  .cache.esm",
	}
	for _, input := range inputs {
		t.Run(input, func(t *testing.T) {
			out, err := normalizeRelativePath(input)
			if err == nil {
				t.Errorf("normalizeRelativePath(%q): expected non-nil error, got nil (output %q)", input, out)
			} else if err.Error() != "reserved Windows device name" {
				t.Errorf("normalizeRelativePath(%q): error = %q, want %q", input, err.Error(), "reserved Windows device name")
			}
			if out != "" {
				t.Errorf("normalizeRelativePath(%q): output = %q, want empty", input, out)
			}
		})
	}
}

func TestNormalizePreservesNonDeviceSpaces(t *testing.T) {
	inputs := []string{
		"textures/COM10 .dds",
		"textures/角色 .dds",
		"textures/CON X.dds",
		"textures/con\u00a0.dds",
	}
	for _, input := range inputs {
		t.Run(input, func(t *testing.T) {
			out, err := normalizeRelativePath(input)
			if err != nil {
				t.Fatalf("normalizeRelativePath(%q): unexpected error: %v", input, err)
			}
			want := strings.ToLower(input)
			if out != want {
				t.Errorf("normalizeRelativePath(%q): output = %q, want %q (spaces, including NBSP, must be preserved)", input, out, want)
			}
		})
	}
}
