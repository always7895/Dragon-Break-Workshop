package installcontractplanner

import (
	"fmt"
	"strings"
	"unicode"
	"unicode/utf8"
)

var reservedDeviceBases = map[string]struct{}{
	"con": {}, "prn": {}, "aux": {}, "nul": {},
	"com1": {}, "com2": {}, "com3": {}, "com4": {}, "com5": {}, "com6": {}, "com7": {}, "com8": {}, "com9": {},
	"lpt1": {}, "lpt2": {}, "lpt3": {}, "lpt4": {}, "lpt5": {}, "lpt6": {}, "lpt7": {}, "lpt8": {}, "lpt9": {},
	"com¹": {}, "com²": {}, "com³": {}, "lpt¹": {}, "lpt²": {}, "lpt³": {},
}

func windowsRelativePathKey(path string) (string, error) {
	if path == "" || len(path) > 1024 || strings.Contains(path, "\\") || strings.HasPrefix(path, "/") || strings.Contains(path, ":") {
		return "", fmt.Errorf("unsafe Windows-relative path %q", path)
	}
	parts := strings.Split(path, "/")
	for _, part := range parts {
		if err := validateWindowsComponent(part); err != nil {
			return "", fmt.Errorf("unsafe path %q: %w", path, err)
		}
	}
	return strings.ToLower(path), nil
}

func validateWindowsComponent(component string) error {
	if component == "" || component == "." || component == ".." || len(component) > 255 || !utf8.ValidString(component) {
		return fmt.Errorf("invalid path component %q", component)
	}
	if strings.TrimRight(component, " .") != component {
		return fmt.Errorf("path component has trailing dot/space: %q", component)
	}
	for _, r := range component {
		if r < 0x20 || strings.ContainsRune(`<>:"/\\|?*`, r) {
			return fmt.Errorf("path component contains forbidden character: %q", component)
		}
		lower := unicode.ToLower(r)
		for folded := unicode.SimpleFold(r); folded != r; folded = unicode.SimpleFold(folded) {
			if unicode.ToLower(folded) != lower {
				return fmt.Errorf("path component has unstable Windows case-fold identity: %q", component)
			}
		}
	}
	base := component
	if i := strings.IndexByte(base, '.'); i >= 0 {
		base = base[:i]
	}
	folded := strings.ToLower(base)
	if _, reserved := reservedDeviceBases[folded]; reserved {
		return fmt.Errorf("reserved device component %q", component)
	}
	return nil
}
