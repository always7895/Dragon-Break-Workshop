package batchinstallplanner

import (
	"errors"
	"strings"
	"unicode"
)

func windowsTargetKey(target string) (string, error) {
	if target == "" || len(target) > 1024 {
		return "", errors.New("target must be non-empty and bounded")
	}
	if strings.HasPrefix(target, "/") || strings.Contains(target, "\\") || strings.Contains(target, ":") || strings.Contains(target, "//") {
		return "", errors.New("target must be a logical Data-relative slash path")
	}
	parts := strings.Split(target, "/")
	keys := make([]string, 0, len(parts))
	for _, part := range parts {
		if err := validateWindowsComponent(part); err != nil {
			return "", err
		}
		keys = append(keys, strings.ToLower(part))
	}
	return strings.Join(keys, "/"), nil
}

func validateWindowsComponent(part string) error {
	if part == "" || part == "." || part == ".." || len(part) > 255 {
		return errors.New("target contains an empty, traversal, or oversized component")
	}
	if strings.HasSuffix(part, ".") || strings.HasSuffix(part, " ") {
		return errors.New("target component has trailing dot or space")
	}
	for _, r := range part {
		if r < 0x20 || strings.ContainsRune(`<>"/\\|?*`, r) {
			return errors.New("target component contains a Windows-invalid character")
		}
		if r > unicode.MaxASCII {
			lower := unicode.ToLower(r)
			for folded := unicode.SimpleFold(r); folded != r; folded = unicode.SimpleFold(folded) {
				if unicode.ToLower(folded) != lower {
					return errors.New("target component has an unstable Unicode case-fold identity")
				}
			}
		}
	}
	base := part
	if idx := strings.IndexRune(base, '.'); idx >= 0 {
		base = base[:idx]
	}
	if isReservedDeviceBase(strings.ToUpper(base)) {
		return errors.New("target component uses a reserved Windows device name")
	}
	return nil
}

func isReservedDeviceBase(base string) bool {
	switch base {
	case "CON", "PRN", "AUX", "NUL", "CLOCK$":
		return true
	}
	if len(base) == 4 && (strings.HasPrefix(base, "COM") || strings.HasPrefix(base, "LPT")) && base[3] >= '1' && base[3] <= '9' {
		return true
	}
	if strings.HasPrefix(base, "COM") || strings.HasPrefix(base, "LPT") {
		suffix := strings.TrimPrefix(strings.TrimPrefix(base, "COM"), "LPT")
		return suffix == "¹" || suffix == "²" || suffix == "³"
	}
	return false
}
