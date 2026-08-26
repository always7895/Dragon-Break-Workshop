package retentionplan

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"regexp"
)

const MaxControlDocumentBytes int64 = 64 << 20

var canonicalJSONKeyRE = regexp.MustCompile(`^[a-z][a-z0-9_]*$`)

func ReadStableControlDocumentBytes(path string) ([]byte, error) {
	if path == "" {
		return nil, errors.New("input path is empty")
	}
	info, err := os.Lstat(path)
	if err != nil {
		return nil, errors.New("cannot stat input")
	}
	if !info.Mode().IsRegular() || info.Mode()&os.ModeSymlink != 0 {
		return nil, errors.New("input must be a regular non-symlink file")
	}
	if info.Size() < 0 || info.Size() > MaxControlDocumentBytes {
		return nil, errors.New("input exceeds bounded control-document size")
	}
	absolute, err := filepath.Abs(path)
	if err != nil {
		return nil, errors.New("cannot resolve input identity")
	}
	redirected, err := pathHasRedirectSurface(absolute)
	if err != nil {
		return nil, errors.New("cannot resolve input identity")
	}
	if redirected {
		return nil, errors.New("input path redirects through a symbolic or reparse surface")
	}
	file, err := os.Open(path)
	if err != nil {
		return nil, errors.New("cannot open input")
	}
	defer file.Close()
	openedBefore, err := file.Stat()
	if err != nil || !openedBefore.Mode().IsRegular() || !os.SameFile(info, openedBefore) || openedBefore.Size() != info.Size() {
		return nil, errors.New("opened input identity mismatch")
	}
	data, err := io.ReadAll(io.LimitReader(file, MaxControlDocumentBytes+1))
	if err != nil {
		return nil, errors.New("cannot read input")
	}
	if int64(len(data)) > MaxControlDocumentBytes {
		return nil, errors.New("input exceeds bounded control-document size")
	}
	openedAfter, err := file.Stat()
	if err != nil || !os.SameFile(openedBefore, openedAfter) || openedAfter.Size() != openedBefore.Size() || int64(len(data)) != openedBefore.Size() {
		return nil, errors.New("input identity changed while reading")
	}
	return data, nil
}

func ReadStrictJSONFile[T any](path string) (T, []byte, error) {
	var zero T
	raw, err := ReadStableControlDocumentBytes(path)
	if err != nil {
		return zero, nil, err
	}
	value, err := DecodeStrictJSONBytes[T](raw)
	if err != nil {
		return zero, nil, err
	}
	return value, raw, nil
}

func DecodeStrictJSONBytes[T any](raw []byte) (T, error) {
	var zero T
	if len(raw) == 0 {
		return zero, errors.New("input control document is empty")
	}
	if int64(len(raw)) > MaxControlDocumentBytes {
		return zero, errors.New("input control document exceeds byte limit")
	}
	if err := rejectDuplicateJSONKeys(raw); err != nil {
		return zero, err
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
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

func rejectDuplicateJSONKeys(raw []byte) error {
	decoder := json.NewDecoder(bytes.NewReader(raw))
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
		keys := make(map[string]struct{})
		for decoder.More() {
			keyToken, err := decoder.Token()
			if err != nil {
				return fmt.Errorf("invalid JSON object: %w", err)
			}
			key, ok := keyToken.(string)
			if !ok {
				return errors.New("invalid JSON object key")
			}
			if !canonicalJSONKeyRE.MatchString(key) {
				return fmt.Errorf("JSON object key %q must use canonical lowercase snake_case", key)
			}
			if _, exists := keys[key]; exists {
				return fmt.Errorf("duplicate JSON key %q", key)
			}
			keys[key] = struct{}{}
			if err := walkJSONValue(decoder); err != nil {
				return err
			}
		}
		end, err := decoder.Token()
		if err != nil || end != json.Delim('}') {
			return errors.New("invalid JSON object termination")
		}
	case '[':
		for decoder.More() {
			if err := walkJSONValue(decoder); err != nil {
				return err
			}
		}
		end, err := decoder.Token()
		if err != nil || end != json.Delim(']') {
			return errors.New("invalid JSON array termination")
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
			return errors.New("trailing JSON value is not allowed")
		}
		return fmt.Errorf("trailing JSON is not allowed: %w", err)
	}
	return nil
}
