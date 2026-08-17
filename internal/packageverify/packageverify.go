package packageverify

import (
	"encoding/hex"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"sort"
	"strings"

	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

const (
	ManifestName     = "PACKAGE-MANIFEST.json"
	maxManifestBytes = 4 * 1024 * 1024
	maxManifestFiles = 4096
)

type Manifest struct {
	Product   string            `json:"product"`
	Version   string            `json:"version"`
	BuildMode string            `json:"build_mode"`
	Files     map[string]string `json:"files"`
}

type Result struct {
	Passed        bool     `json:"passed"`
	Product       string   `json:"product"`
	Version       string   `json:"version"`
	FilesExpected int      `json:"files_expected"`
	FilesVerified int      `json:"files_verified"`
	Failures      []string `json:"failures"`
}

func Verify(root string) (Result, error) {
	result := Result{Failures: []string{}}
	rootAbs, _, err := filex.RequireDirectory(root)
	if err != nil {
		return result, err
	}
	manifestPath := filepath.Join(rootAbs, ManifestName)
	var manifest Manifest
	manifestBytes, err := readStableFile(manifestPath, maxManifestBytes, 3)
	if err != nil {
		return result, fmt.Errorf("read package manifest: %w", err)
	}
	if err := jsonx.DecodeOneUnique(manifestBytes, &manifest, true, true); err != nil {
		return result, fmt.Errorf("read package manifest: %w", err)
	}
	result.Product = manifest.Product
	result.Version = manifest.Version
	result.FilesExpected = len(manifest.Files)
	if manifest.Product != buildinfo.Product {
		result.Failures = append(result.Failures, "manifest product mismatch")
	}
	if manifest.Version != buildinfo.Version {
		result.Failures = append(result.Failures, "manifest version mismatch")
	}
	if strings.TrimSpace(manifest.BuildMode) == "" {
		result.Failures = append(result.Failures, "manifest build_mode is empty")
	}
	if len(manifest.Files) == 0 || len(manifest.Files) > maxManifestFiles {
		result.Failures = append(result.Failures, fmt.Sprintf("manifest file count must be 1..%d", maxManifestFiles))
	}

	expected := map[string]string{}
	caseSeen := map[string]string{}
	for rel, hash := range manifest.Files {
		clean, pathErr := filex.ValidatePortableRelative(rel)
		if pathErr != nil {
			result.Failures = append(result.Failures, "unsafe manifest path: "+rel+": "+pathErr.Error())
			continue
		}
		if clean == ManifestName {
			result.Failures = append(result.Failures, "package manifest must not list itself")
			continue
		}
		key := strings.ToLower(clean)
		if prior, ok := caseSeen[key]; ok {
			result.Failures = append(result.Failures, "duplicate/case-colliding manifest paths: "+prior+" and "+clean)
			continue
		}
		caseSeen[key] = clean
		if !validSHA256(hash) {
			result.Failures = append(result.Failures, "invalid manifest SHA-256: "+clean)
			continue
		}
		expected[clean] = strings.ToLower(hash)
	}

	actual, walkErr := filex.WalkRegularFiles(rootAbs)
	if walkErr != nil {
		return result, walkErr
	}
	for _, rel := range actual {
		if rel == ManifestName {
			continue
		}
		expectedHash, ok := expected[rel]
		if !ok {
			result.Failures = append(result.Failures, "unmanifested file: "+rel)
			continue
		}
		stable, hashErr := hashx.FileStable(filepath.Join(rootAbs, filepath.FromSlash(rel)), 3)
		if hashErr != nil {
			result.Failures = append(result.Failures, rel+": "+hashErr.Error())
			continue
		}
		if !strings.EqualFold(stable.SHA256, expectedHash) {
			result.Failures = append(result.Failures, "hash mismatch: "+rel)
			continue
		}
		result.FilesVerified++
		delete(expected, rel)
	}
	if _, _, err := filex.RequireRegular(manifestPath); err != nil {
		result.Failures = append(result.Failures, "package manifest is not a regular file")
	}
	for rel := range expected {
		result.Failures = append(result.Failures, "missing: "+rel)
	}
	sort.Strings(result.Failures)
	result.Failures = unique(result.Failures)
	result.Passed = len(result.Failures) == 0 && result.FilesVerified == result.FilesExpected
	return result, nil
}

func readStableFile(path string, maxBytes int64, retries int) ([]byte, error) {
	stable, err := hashx.FileStable(path, retries)
	if err != nil {
		return nil, err
	}
	if stable.Size > maxBytes {
		return nil, fmt.Errorf("file exceeds %d-byte bound", maxBytes)
	}
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, err
	}
	if int64(len(data)) != stable.Size || !strings.EqualFold(hashx.Bytes(data), stable.SHA256) {
		return nil, errors.New("file changed after stable hash")
	}
	return data, nil
}

func validSHA256(value string) bool {
	if len(value) != 64 {
		return false
	}
	_, err := hex.DecodeString(value)
	return err == nil
}

func BuildManifest(root, buildMode string) (Manifest, error) {
	rootAbs, _, err := filex.RequireDirectory(root)
	if err != nil {
		return Manifest{}, err
	}
	files, err := filex.WalkRegularFiles(rootAbs)
	if err != nil {
		return Manifest{}, err
	}
	m := Manifest{Product: buildinfo.Product, Version: buildinfo.Version, BuildMode: buildMode, Files: map[string]string{}}
	for _, rel := range files {
		if rel == ManifestName {
			continue
		}
		stable, err := hashx.FileStable(filepath.Join(rootAbs, filepath.FromSlash(rel)), 3)
		if err != nil {
			return Manifest{}, err
		}
		m.Files[rel] = stable.SHA256
	}
	if len(m.Files) == 0 {
		return Manifest{}, errors.New("refusing to build empty package manifest")
	}
	return m, nil
}

func unique(in []string) []string {
	if len(in) < 2 {
		return in
	}
	out := in[:0]
	var previous string
	for i, item := range in {
		if i == 0 || item != previous {
			out = append(out, item)
		}
		previous = item
	}
	return out
}

var _ = os.ErrNotExist
