package externalmasterreview

import (
	"path"
	"strings"
	"unicode/utf8"
)

func validDestinationID(value string) bool {
	const prefix = "modops-dev-"
	if !strings.HasPrefix(value, prefix) || len(value) != len(prefix)+32 {
		return false
	}
	for _, r := range value[len(prefix):] {
		if !((r >= '0' && r <= '9') || (r >= 'a' && r <= 'f')) {
			return false
		}
	}
	return true
}

func safeGameDomain(value string) bool {
	if value == "" {
		return false
	}
	for _, r := range value {
		if !((r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') || r == '-') {
			return false
		}
	}
	return true
}

func windowsSafePluginName(value string) bool {
	if value == "" || !utf8.ValidString(value) || strings.ContainsAny(value, `/\\:`) || strings.TrimRight(value, ". ") != value || windowsReservedSegment(value) {
		return false
	}
	for _, r := range value {
		if r < 0x20 || strings.ContainsRune(`<>:"\\|?*`, r) {
			return false
		}
	}
	ext := strings.ToLower(path.Ext(value))
	return ext == ".esm" || ext == ".esp" || ext == ".esl"
}

func windowsSafeRelative(value string) bool {
	if !safeSlashRelative(value) || !utf8.ValidString(value) || len(value) > 4096 {
		return false
	}
	for _, segment := range strings.Split(value, "/") {
		if segment == "" || strings.TrimRight(segment, ". ") != segment || windowsReservedSegment(segment) {
			return false
		}
		for _, r := range segment {
			if r < 0x20 || strings.ContainsRune(`<>:"\\|?*`, r) {
				return false
			}
		}
	}
	return true
}

func windowsReservedSegment(segment string) bool {
	base := strings.ToUpper(segment)
	if dot := strings.IndexByte(base, '.'); dot >= 0 {
		base = base[:dot]
	}
	switch base {
	case "CON", "PRN", "AUX", "NUL":
		return true
	}
	if len(base) == 4 && (strings.HasPrefix(base, "COM") || strings.HasPrefix(base, "LPT")) && base[3] >= '1' && base[3] <= '9' {
		return true
	}
	return false
}

func safeSlashRelative(value string) bool {
	if value == "" || strings.Contains(value, "\\") || strings.Contains(value, ":") || strings.HasPrefix(value, "/") || path.Clean(value) != value || value == "." {
		return false
	}
	for _, part := range strings.Split(value, "/") {
		if part == "" || part == "." || part == ".." {
			return false
		}
	}
	return true
}
