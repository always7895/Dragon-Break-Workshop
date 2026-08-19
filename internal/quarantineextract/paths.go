package quarantineextract

import (
	"fmt"
	"path"
	"path/filepath"
	"strings"
	"unicode"
)

func normalizeArchivePath(raw string, isDir bool, maxBytes int) (string, error) {
	if raw == "" || strings.Contains(raw, "\\") || strings.ContainsRune(raw, '\x00') {
		return "", ErrUnsafeArchivePath
	}
	for _, r := range raw {
		if unicode.IsControl(r) {
			return "", ErrUnsafeArchivePath
		}
	}
	if strings.HasPrefix(raw, "/") || strings.HasPrefix(raw, "//") {
		return "", ErrUnsafeArchivePath
	}
	if isDir {
		if !strings.HasSuffix(raw, "/") || strings.HasSuffix(raw, "//") {
			return "", ErrUnsafeArchivePath
		}
		raw = strings.TrimSuffix(raw, "/")
	} else if strings.HasSuffix(raw, "/") {
		return "", ErrUnsafeArchivePath
	}
	if raw == "" || path.Clean(raw) != raw || len([]byte(raw)) > maxBytes {
		return "", ErrUnsafeArchivePath
	}
	parts := strings.Split(raw, "/")
	for _, component := range parts {
		if !validWindowsComponent(component) {
			return "", fmt.Errorf("%w: %q", ErrUnsafeArchivePath, raw)
		}
	}
	return raw, nil
}

func validWindowsComponent(component string) bool {
	if component == "" || component == "." || component == ".." || strings.HasSuffix(component, " ") || strings.HasSuffix(component, ".") {
		return false
	}
	if strings.ContainsAny(component, `<>:"|?*`) {
		return false
	}
	base := component
	if index := strings.IndexByte(base, '.'); index >= 0 {
		base = base[:index]
	}
	switch strings.ToUpper(base) {
	case "CON", "PRN", "AUX", "NUL", "COM1", "COM2", "COM3", "COM4", "COM5", "COM6", "COM7", "COM8", "COM9", "LPT1", "LPT2", "LPT3", "LPT4", "LPT5", "LPT6", "LPT7", "LPT8", "LPT9":
		return false
	}
	return true
}

func safeJoin(root, relative string) (string, error) {
	if relative == "" || filepath.IsAbs(relative) {
		return "", ErrUnsafeArchivePath
	}
	clean := filepath.Clean(relative)
	if clean == "." || clean == ".." || strings.HasPrefix(clean, ".."+string(filepath.Separator)) {
		return "", ErrUnsafeArchivePath
	}
	joined := filepath.Join(root, clean)
	rel, err := filepath.Rel(root, joined)
	if err != nil || rel == "." || rel == ".." || strings.HasPrefix(rel, ".."+string(filepath.Separator)) || filepath.IsAbs(rel) {
		return "", ErrUnsafeArchivePath
	}
	return joined, nil
}
