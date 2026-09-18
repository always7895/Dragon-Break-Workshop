package filex

import (
	"fmt"
	"os"
	pathpkg "path"
	"path/filepath"
	"sort"
	"strings"
	"unicode"
	"unicode/utf8"
)

const (
	MaxPortableComponent = 120
	MaxPortablePath      = 240
)

var windowsReservedNames = func() map[string]bool {
	m := map[string]bool{
		"CON": true, "PRN": true, "AUX": true, "NUL": true, "CLOCK$": true,
		"CONIN$": true, "CONOUT$": true,
	}
	for i := 1; i <= 9; i++ {
		m[fmt.Sprintf("COM%d", i)] = true
		m[fmt.Sprintf("LPT%d", i)] = true
	}
	// Windows also recognizes these superscript digits in device names.
	for _, digit := range []string{"¹", "²", "³"} {
		m["COM"+digit] = true
		m["LPT"+digit] = true
	}
	return m
}()

// ValidatePortableRelative accepts only canonical slash-separated relative
// paths that can be extracted safely on Windows. It intentionally rejects
// backslashes rather than normalizing them so manifest and ZIP names have one
// deterministic representation.
func ValidatePortableRelative(raw string) (string, error) {
	if raw == "" {
		return "", fmt.Errorf("portable path is empty")
	}
	if len(raw) > MaxPortablePath {
		return "", fmt.Errorf("portable path exceeds %d bytes: %q", MaxPortablePath, raw)
	}
	if !utf8.ValidString(raw) {
		return "", fmt.Errorf("portable path is not valid UTF-8")
	}
	if strings.ContainsRune(raw, utf8.RuneError) {
		return "", fmt.Errorf("portable path contains Unicode replacement character U+FFFD")
	}
	if strings.ContainsRune(raw, 0) || strings.Contains(raw, "\\") {
		return "", fmt.Errorf("portable path contains NUL or backslash: %q", raw)
	}
	if strings.HasPrefix(raw, "/") || strings.Contains(raw, ":") {
		return "", fmt.Errorf("portable path is absolute or contains a drive/stream separator: %q", raw)
	}
	clean := pathpkg.Clean(raw)
	if clean == "." || clean == "" || clean != raw || strings.HasPrefix(clean, "../") {
		return "", fmt.Errorf("portable path is not canonical relative form: %q", raw)
	}
	parts := strings.Split(clean, "/")
	for _, part := range parts {
		if part == "" || part == "." || part == ".." {
			return "", fmt.Errorf("portable path contains an invalid component: %q", raw)
		}
		if len(part) > MaxPortableComponent {
			return "", fmt.Errorf("portable path component exceeds %d bytes: %q", MaxPortableComponent, part)
		}
		if strings.HasSuffix(part, " ") || strings.HasSuffix(part, ".") {
			return "", fmt.Errorf("portable path component ends in a space or dot: %q", part)
		}
		if strings.ContainsAny(part, `<>"|?*`) {
			return "", fmt.Errorf("portable path component contains a Windows-forbidden character: %q", part)
		}
		for _, r := range part {
			if r < 0x20 || r == 0x7f || unicode.IsControl(r) {
				return "", fmt.Errorf("portable path component contains a control character: %q", part)
			}
		}
		base := part
		if idx := strings.IndexByte(base, '.'); idx >= 0 {
			base = base[:idx]
		}
		// Device recognition ignores ASCII spaces before an extension. Keep
		// rejecting extensions portably, even on hosts that permit some of them.
		base = strings.TrimRight(base, " ")
		if windowsReservedNames[strings.ToUpper(base)] {
			return "", fmt.Errorf("portable path uses a Windows-reserved name: %q", part)
		}
	}
	return clean, nil
}

// RequireRegular resolves path to an absolute path and rejects symlinks,
// directories, devices, pipes, sockets, and other non-regular filesystem nodes.
func RequireRegular(path string) (string, os.FileInfo, error) {
	if path == "" {
		return "", nil, fmt.Errorf("file path is empty")
	}
	abs, err := filepath.Abs(path)
	if err != nil {
		return "", nil, err
	}
	if err := EnsureNoSymlinkComponents(abs); err != nil {
		return "", nil, err
	}
	info, err := os.Lstat(abs)
	if err != nil {
		return "", nil, err
	}
	if info.Mode()&os.ModeSymlink != 0 {
		return "", nil, fmt.Errorf("symlink is not allowed: %s", abs)
	}
	if reparse, err := pathHasReparsePoint(abs); err != nil {
		return "", nil, err
	} else if reparse {
		return "", nil, fmt.Errorf("reparse point is not allowed: %s", abs)
	}
	if !info.Mode().IsRegular() {
		return "", nil, fmt.Errorf("not a regular file: %s", abs)
	}
	return abs, info, nil
}

// RequireDirectory resolves path to an absolute path and rejects symlinked or
// non-directory nodes. Generated runtime directories are expected to be real.
func RequireDirectory(path string) (string, os.FileInfo, error) {
	if path == "" {
		return "", nil, fmt.Errorf("directory path is empty")
	}
	abs, err := filepath.Abs(path)
	if err != nil {
		return "", nil, err
	}
	if err := EnsureNoSymlinkComponents(abs); err != nil {
		return "", nil, err
	}
	info, err := os.Lstat(abs)
	if err != nil {
		return "", nil, err
	}
	if info.Mode()&os.ModeSymlink != 0 {
		return "", nil, fmt.Errorf("symlinked directory is not allowed: %s", abs)
	}
	if reparse, err := pathHasReparsePoint(abs); err != nil {
		return "", nil, err
	} else if reparse {
		return "", nil, fmt.Errorf("reparse-point directory is not allowed: %s", abs)
	}
	if !info.IsDir() {
		return "", nil, fmt.Errorf("not a directory: %s", abs)
	}
	return abs, info, nil
}

// WalkRegularFiles returns canonical slash-relative paths for all files below
// root. It rejects symlinked directories, special nodes and case-insensitive
// collisions that would be ambiguous on Windows.
func WalkRegularFiles(root string) ([]string, error) {
	abs, _, err := RequireDirectory(root)
	if err != nil {
		return nil, err
	}
	seen := map[string]string{}
	var files []string
	err = filepath.Walk(abs, func(p string, info os.FileInfo, walkErr error) error {
		if walkErr != nil {
			return walkErr
		}
		if p == abs {
			return nil
		}
		rel, err := filepath.Rel(abs, p)
		if err != nil {
			return err
		}
		rel = filepath.ToSlash(rel)
		clean, err := ValidatePortableRelative(rel)
		if err != nil {
			return err
		}
		if info.Mode()&os.ModeSymlink != 0 {
			return fmt.Errorf("symlink is forbidden: %s", p)
		}
		if reparse, err := pathHasReparsePoint(p); err != nil {
			return err
		} else if reparse {
			return fmt.Errorf("reparse point is forbidden: %s", p)
		}
		if info.IsDir() {
			return nil
		}
		if !info.Mode().IsRegular() {
			return fmt.Errorf("special filesystem node is forbidden: %s", p)
		}
		key := strings.ToLower(clean)
		if prior, ok := seen[key]; ok && prior != clean {
			return fmt.Errorf("case-insensitive path collision: %s and %s", prior, clean)
		}
		seen[key] = clean
		files = append(files, clean)
		return nil
	})
	if err != nil {
		return nil, err
	}
	sort.Strings(files)
	return files, nil
}

// EnsureNoSymlinkComponents rejects any existing symlink in path or its
// ancestors. Non-existing trailing components are allowed so callers can
// validate a destination before creating it.
func EnsureNoSymlinkComponents(path string) error {
	if path == "" {
		return fmt.Errorf("path is empty")
	}
	abs, err := filepath.Abs(path)
	if err != nil {
		return err
	}
	volume := filepath.VolumeName(abs)
	cur := volume + string(os.PathSeparator)
	rest := strings.TrimPrefix(abs, cur)
	for _, part := range splitComponents(rest) {
		cur = filepath.Join(cur, part)
		info, statErr := os.Lstat(cur)
		if os.IsNotExist(statErr) {
			continue
		}
		if statErr != nil {
			return statErr
		}
		if info.Mode()&os.ModeSymlink != 0 {
			return fmt.Errorf("symlink component is not allowed: %s", cur)
		}
		if reparse, err := pathHasReparsePoint(cur); err != nil {
			return err
		} else if reparse {
			return fmt.Errorf("reparse-point component is not allowed: %s", cur)
		}
	}
	return nil
}

func splitComponents(path string) []string {
	path = filepath.Clean(path)
	if path == "." || path == "" {
		return nil
	}
	var parts []string
	for {
		dir, base := filepath.Split(path)
		if base != "" {
			parts = append([]string{base}, parts...)
		}
		next := filepath.Clean(dir)
		if next == "." || next == string(os.PathSeparator) || next == "" || next == path {
			break
		}
		path = next
	}
	return parts
}
