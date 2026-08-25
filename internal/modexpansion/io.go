package modexpansion

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"runtime"
	"strings"
)

const MaxControlDocumentBytes int64 = 64 << 20

func ReadStrictJSONFile[T any](path string) (T, error) {
	var zero T
	if path == "" {
		return zero, fmt.Errorf("input path is empty")
	}
	info, err := os.Lstat(path)
	if err != nil {
		return zero, fmt.Errorf("cannot stat input")
	}
	if !info.Mode().IsRegular() || info.Mode()&os.ModeSymlink != 0 {
		return zero, fmt.Errorf("input must be a regular non-symlink file")
	}
	if info.Size() < 0 || info.Size() > MaxControlDocumentBytes {
		return zero, fmt.Errorf("input exceeds the bounded control-document size")
	}
	absolute, err := filepath.Abs(path)
	if err != nil {
		return zero, fmt.Errorf("cannot resolve input identity")
	}
	resolved, err := filepath.EvalSymlinks(absolute)
	if err != nil {
		return zero, fmt.Errorf("cannot resolve input identity")
	}
	cleanAbsolute := filepath.Clean(absolute)
	cleanResolved := filepath.Clean(resolved)
	sameResolvedPath := cleanResolved == cleanAbsolute
	if runtime.GOOS == "windows" {
		sameResolvedPath = strings.EqualFold(cleanResolved, cleanAbsolute)
	}
	if !sameResolvedPath {
		return zero, fmt.Errorf("input path redirects through a symbolic or reparse surface")
	}
	file, err := os.Open(path)
	if err != nil {
		return zero, fmt.Errorf("cannot open input")
	}
	defer file.Close()
	openedBefore, err := file.Stat()
	if err != nil || !openedBefore.Mode().IsRegular() || !os.SameFile(info, openedBefore) {
		return zero, fmt.Errorf("opened input identity mismatch")
	}
	data, err := io.ReadAll(io.LimitReader(file, MaxControlDocumentBytes+1))
	if err != nil {
		return zero, fmt.Errorf("cannot read input")
	}
	if int64(len(data)) > MaxControlDocumentBytes {
		return zero, fmt.Errorf("input exceeds the bounded control-document size")
	}
	openedAfter, err := file.Stat()
	if err != nil || !os.SameFile(openedBefore, openedAfter) || openedAfter.Size() != openedBefore.Size() || int64(len(data)) != openedBefore.Size() {
		return zero, fmt.Errorf("input identity changed while reading")
	}
	if err := rejectDuplicateJSONKeys(data); err != nil {
		return zero, err
	}
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	decoder.UseNumber()
	var value T
	if err := decoder.Decode(&value); err != nil {
		return zero, fmt.Errorf("strict JSON decode failed: %w", err)
	}
	if err := requireJSONEOF(decoder); err != nil {
		return zero, err
	}
	return value, nil
}

func rejectDuplicateJSONKeys(data []byte) error {
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.UseNumber()
	if err := walkJSONValue(decoder); err != nil {
		return err
	}
	return requireJSONEOF(decoder)
}

func walkJSONValue(decoder *json.Decoder) error {
	token, err := decoder.Token()
	if err != nil {
		return fmt.Errorf("invalid JSON: %w", err)
	}
	delim, ok := token.(json.Delim)
	if !ok {
		return nil
	}
	switch delim {
	case '{':
		keys := make(map[string]bool)
		for decoder.More() {
			keyToken, err := decoder.Token()
			if err != nil {
				return fmt.Errorf("invalid JSON object: %w", err)
			}
			key, ok := keyToken.(string)
			if !ok {
				return fmt.Errorf("invalid JSON object key")
			}
			if keys[key] {
				return fmt.Errorf("duplicate JSON key %q", key)
			}
			keys[key] = true
			if err := walkJSONValue(decoder); err != nil {
				return err
			}
		}
		end, err := decoder.Token()
		if err != nil || end != json.Delim('}') {
			return fmt.Errorf("invalid JSON object termination")
		}
	case '[':
		for decoder.More() {
			if err := walkJSONValue(decoder); err != nil {
				return err
			}
		}
		end, err := decoder.Token()
		if err != nil || end != json.Delim(']') {
			return fmt.Errorf("invalid JSON array termination")
		}
	default:
		return fmt.Errorf("unexpected JSON delimiter %q", delim)
	}
	return nil
}

func requireJSONEOF(decoder *json.Decoder) error {
	var extra any
	if err := decoder.Decode(&extra); err != io.EOF {
		if err == nil {
			return fmt.Errorf("trailing JSON value is not allowed")
		}
		return fmt.Errorf("trailing JSON is not allowed: %w", err)
	}
	return nil
}
