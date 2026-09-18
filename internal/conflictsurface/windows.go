package conflictsurface

import (
	"fmt"
	"path"
	"strings"
	"unicode"
	"unicode/utf8"
)

var reservedDeviceNames = map[string]struct{}{
	"con": {}, "prn": {}, "aux": {}, "nul": {},
	"com1": {}, "com2": {}, "com3": {}, "com4": {}, "com5": {}, "com6": {}, "com7": {}, "com8": {}, "com9": {},
	"lpt1": {}, "lpt2": {}, "lpt3": {}, "lpt4": {}, "lpt5": {}, "lpt6": {}, "lpt7": {}, "lpt8": {}, "lpt9": {},
	"com¹": {}, "com²": {}, "com³": {}, "lpt¹": {}, "lpt²": {}, "lpt³": {},
}

func normalizeRelativePath(v string) (string, error) {
	if v == "" || len(v) > MaxPathBytes || !utf8.ValidString(v) {
		return "", fmt.Errorf("invalid path length or encoding")
	}
	if strings.Contains(v, "\\") || strings.HasPrefix(v, "/") || strings.Contains(v, ":") {
		return "", fmt.Errorf("path must be slash-relative")
	}
	clean := path.Clean(v)
	if clean != v || clean == "." || clean == ".." || strings.HasPrefix(clean, "../") {
		return "", fmt.Errorf("path must be canonical and traversal-free")
	}
	for _, part := range strings.Split(v, "/") {
		if part == "" || part == "." || part == ".." || strings.HasSuffix(part, ".") || strings.HasSuffix(part, " ") {
			return "", fmt.Errorf("unsafe path component")
		}
		for _, r := range part {
			if r < 0x20 || strings.ContainsRune(`<>:"/\\|?*`, r) {
				return "", fmt.Errorf("unsafe path character")
			}
			if !stableSimpleFoldRune(r) {
				return "", fmt.Errorf("path component has unstable case-fold identity")
			}
		}
		base := strings.ToLower(part)
		if i := strings.IndexByte(base, '.'); i >= 0 {
			base = base[:i]
		}
		base = strings.TrimRight(base, " ")
		if _, reserved := reservedDeviceNames[base]; reserved {
			return "", fmt.Errorf("reserved Windows device name")
		}
	}
	return strings.ToLower(v), nil
}

func stableSimpleFoldRune(r rune) bool {
	if r < utf8.RuneSelf {
		return true
	}
	base := unicode.ToLower(r)
	for next := unicode.SimpleFold(r); next != r; next = unicode.SimpleFold(next) {
		if unicode.ToLower(next) != base {
			return false
		}
	}
	return true
}

func isArchiveTarget(v string) bool {
	lower := strings.ToLower(v)
	return strings.HasSuffix(lower, ".bsa") || strings.HasSuffix(lower, ".ba2")
}

func isPluginTarget(v string) bool {
	lower := strings.ToLower(v)
	return strings.HasSuffix(lower, ".esp") || strings.HasSuffix(lower, ".esm") || strings.HasSuffix(lower, ".esl")
}

func riskCodeForTarget(v string) string {
	lower := strings.ToLower(v)
	switch {
	case strings.HasSuffix(lower, ".dll"), strings.HasSuffix(lower, ".exe"), strings.HasSuffix(lower, ".asi"):
		return "native_executable_surface"
	case strings.HasSuffix(lower, ".pex"):
		return "papyrus_bytecode_surface"
	case strings.HasSuffix(lower, ".psc"):
		return "papyrus_source_surface"
	default:
		return ""
	}
}
