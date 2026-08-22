package transitivemastersourceverify

import (
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"io"
	"os"
	"path"
	"path/filepath"
	"strings"

	"skyrimmodops/supervisor/internal/transitivemastersourcebinding"
)

func validateStagingRoot(root string) error {
	info, err := os.Lstat(root)
	if err != nil || !info.IsDir() || info.Mode()&os.ModeSymlink != 0 {
		return ErrSourceIdentity
	}
	resolved, err := filepath.EvalSymlinks(root)
	if err != nil {
		return ErrStagingPathRedirect
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(info, resolvedInfo) {
		return ErrStagingPathRedirect
	}
	return nil
}

func verifySourceFile(root string, binding transitivemastersourcebinding.SourceBinding) error {
	relative := path.Join(binding.ArtifactKey, binding.RelativePath)
	if !windowsSafeRelative(relative) {
		return ErrSourceIdentity
	}
	full := filepath.Join(root, filepath.FromSlash(relative))
	rel, err := filepath.Rel(root, full)
	if err != nil || rel == "." || rel == ".." || strings.HasPrefix(rel, ".."+string(os.PathSeparator)) || filepath.IsAbs(rel) {
		return ErrStagingPathRedirect
	}

	parts := strings.Split(relative, "/")
	current := root
	var finalInfo os.FileInfo
	for index, part := range parts {
		current = filepath.Join(current, part)
		info, err := os.Lstat(current)
		if err != nil || info.Mode()&os.ModeSymlink != 0 {
			return ErrSourceIdentity
		}
		if err := requireStablePath(current); err != nil {
			return err
		}
		if index < len(parts)-1 {
			if !info.IsDir() {
				return ErrSourceIdentity
			}
		} else {
			if !info.Mode().IsRegular() || info.Size() != binding.SizeBytes {
				return ErrSourceIdentity
			}
			finalInfo = info
		}
	}

	file, err := os.Open(full)
	if err != nil {
		return ErrSourceIdentity
	}
	defer file.Close()
	handleInfo, err := file.Stat()
	if err != nil || !handleInfo.Mode().IsRegular() || handleInfo.Size() != binding.SizeBytes || !os.SameFile(finalInfo, handleInfo) {
		return ErrSourceIdentity
	}

	hash := sha256.New()
	copied, err := io.CopyN(hash, file, binding.SizeBytes)
	if err != nil || copied != binding.SizeBytes {
		return ErrSourceIdentity
	}
	var extra [1]byte
	count, readErr := file.Read(extra[:])
	if count != 0 || !errors.Is(readErr, io.EOF) || strings.ToUpper(hex.EncodeToString(hash.Sum(nil))) != binding.SHA256 {
		return ErrSourceIdentity
	}

	handleAfter, err := file.Stat()
	if err != nil || handleAfter.Size() != binding.SizeBytes || !os.SameFile(handleInfo, handleAfter) {
		return ErrSourceIdentity
	}
	pathAfter, err := os.Lstat(full)
	if err != nil || pathAfter.Mode()&os.ModeSymlink != 0 || !pathAfter.Mode().IsRegular() || pathAfter.Size() != binding.SizeBytes || !os.SameFile(handleAfter, pathAfter) {
		return ErrSourceIdentity
	}
	return nil
}

func requireStablePath(value string) error {
	originalInfo, err := os.Lstat(value)
	if err != nil || originalInfo.Mode()&os.ModeSymlink != 0 {
		return ErrStagingPathRedirect
	}
	resolved, err := filepath.EvalSymlinks(value)
	if err != nil {
		return ErrStagingPathRedirect
	}
	resolvedInfo, err := os.Lstat(resolved)
	if err != nil || !os.SameFile(originalInfo, resolvedInfo) {
		return ErrStagingPathRedirect
	}
	return nil
}
