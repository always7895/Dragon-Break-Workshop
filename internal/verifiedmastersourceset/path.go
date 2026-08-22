package verifiedmastersourceset

import (
	"path"
	"strings"
	"unicode"
	"unicode/utf8"
)

func safeGameDomain(value string) bool {
	if value == "" || len(value) > 128 || strings.HasPrefix(value, "-") || strings.HasSuffix(value, "-") {
		return false
	}
	for _, r := range value {
		if !((r >= 'a' && r <= 'z') || (r >= '0' && r <= '9') || r == '-') {
			return false
		}
	}
	return true
}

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

func safeMasterName(value string) bool {
	if len(value) > 255 || !windowsSafeSegment(value) {
		return false
	}
	ext := strings.ToLower(path.Ext(value))
	return ext == ".esm" || ext == ".esp" || ext == ".esl"
}

func safeCandidateID(value string) bool {
	if value == "" || len(value) > 128 {
		return false
	}
	for _, r := range value {
		if !((r >= 'a' && r <= 'z') || (r >= 'A' && r <= 'Z') || (r >= '0' && r <= '9') || r == '.' || r == '_' || r == '-') {
			return false
		}
	}
	return true
}

func windowsSafeRelative(value string) bool {
	if value == "" || len(value) > 1024 || strings.Contains(value, "\\") || strings.Contains(value, ":") || strings.HasPrefix(value, "/") {
		return false
	}
	clean := path.Clean(value)
	if clean != value || clean == "." || strings.HasPrefix(clean, "../") || clean == ".." {
		return false
	}
	for _, segment := range strings.Split(value, "/") {
		if !windowsSafeSegment(segment) {
			return false
		}
	}
	return true
}

func windowsSafeSegment(value string) bool {
	if value == "" || len(value) > 255 || value == "." || value == ".." || strings.HasSuffix(value, ".") || strings.HasSuffix(value, " ") || !utf8.ValidString(value) {
		return false
	}
	for _, r := range value {
		if r < 32 || unicode.IsControl(r) || strings.ContainsRune(`<>:"/\\|?*`, r) || !lowerKeyStableRune(r) {
			return false
		}
	}
	deviceBase := value
	if dot := strings.IndexByte(deviceBase, '.'); dot >= 0 {
		deviceBase = deviceBase[:dot]
	}
	switch strings.ToUpper(deviceBase) {
	case "CON", "PRN", "AUX", "NUL",
		"COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9",
		"LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9",
		"COM¹", "COM²", "COM³", "LPT¹", "LPT²", "LPT³":
		return false
	}
	return true
}

func lowerKeyStableRune(r rune) bool {
	return unicode.ToLower(r) == unicode.ToLower(unicode.ToUpper(r))
}

func sortedUniqueMasterNames(values []string) bool {
	last := ""
	seen := make(map[string]struct{}, len(values))
	for index, value := range values {
		if !safeMasterName(value) {
			return false
		}
		key := strings.ToLower(value)
		if index > 0 && key <= last {
			return false
		}
		if _, exists := seen[key]; exists {
			return false
		}
		seen[key] = struct{}{}
		last = key
	}
	return true
}

func equalFoldSlice(left, right []string) bool {
	if len(left) != len(right) {
		return false
	}
	for index := range left {
		if !strings.EqualFold(left[index], right[index]) {
			return false
		}
	}
	return true
}
