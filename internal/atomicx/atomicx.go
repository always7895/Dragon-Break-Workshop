package atomicx

import (
	"bufio"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"

	"skyrimmodops/supervisor/internal/filex"
)

func ensureNoSymlink(path string) error {
	return filex.EnsureNoSymlinkComponents(path)
}

func WriteFile(path string, data []byte, perm os.FileMode) error {
	if err := ensureNoSymlink(filepath.Dir(path)); err != nil {
		return err
	}
	if info, err := os.Lstat(path); err == nil && info.Mode()&os.ModeSymlink != 0 {
		return fmt.Errorf("refusing to replace symlink: %s", path)
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	f, err := os.CreateTemp(filepath.Dir(path), "."+filepath.Base(path)+".tmp-*")
	if err != nil {
		return err
	}
	tmp := f.Name()
	ok := false
	defer func() {
		_ = f.Close()
		if !ok {
			_ = os.Remove(tmp)
		}
	}()
	if err := f.Chmod(perm); err != nil {
		return err
	}
	if _, err := f.Write(data); err != nil {
		return err
	}
	if err := f.Sync(); err != nil {
		return err
	}
	if err := f.Close(); err != nil {
		return err
	}
	if err := replaceFile(tmp, path); err != nil {
		return err
	}
	ok = true
	return syncDir(filepath.Dir(path))
}

func WriteJSON(path string, v any) error {
	data, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return err
	}
	data = append(data, '\n')
	return WriteFile(path, data, 0o600)
}

func AppendLine(path string, line []byte) error {
	if err := ensureNoSymlink(filepath.Dir(path)); err != nil {
		return err
	}
	if info, err := os.Lstat(path); err == nil {
		if info.Mode()&os.ModeSymlink != 0 || !info.Mode().IsRegular() {
			return fmt.Errorf("refusing to append to non-regular file: %s", path)
		}
	} else if !os.IsNotExist(err) {
		return err
	}
	if err := os.MkdirAll(filepath.Dir(path), 0o700); err != nil {
		return err
	}
	f, err := os.OpenFile(path, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0o600)
	if err != nil {
		return err
	}
	defer f.Close()
	w := bufio.NewWriter(f)
	if _, err := w.Write(line); err != nil {
		return err
	}
	if len(line) == 0 || line[len(line)-1] != '\n' {
		if err := w.WriteByte('\n'); err != nil {
			return err
		}
	}
	if err := w.Flush(); err != nil {
		return err
	}
	return f.Sync()
}

// ReplacePrepared atomically replaces dst with an already-written regular file src.
// src and dst must be in the same directory so the operation cannot cross a volume.
// The caller owns src creation and exact-path accounting.
func ReplacePrepared(src, dst string) error {
	if filepath.Clean(filepath.Dir(src)) != filepath.Clean(filepath.Dir(dst)) {
		return fmt.Errorf("prepared replace must stay in one directory: %s -> %s", src, dst)
	}
	if err := ensureNoSymlink(filepath.Dir(dst)); err != nil {
		return err
	}
	si, err := os.Lstat(src)
	if err != nil {
		return err
	}
	if !si.Mode().IsRegular() || si.Mode()&os.ModeSymlink != 0 {
		return fmt.Errorf("prepared replacement is not a regular file: %s", src)
	}
	if di, err := os.Lstat(dst); err != nil {
		return err
	} else if !di.Mode().IsRegular() || di.Mode()&os.ModeSymlink != 0 {
		return fmt.Errorf("replacement target is not a regular file: %s", dst)
	}
	if err := replaceFile(src, dst); err != nil {
		return err
	}
	return syncDir(filepath.Dir(dst))
}
