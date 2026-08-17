package jsonx

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"strings"

	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/utf8x"
)

// DecodeOne decodes exactly one UTF-8 JSON value. It rejects invalid UTF-8,
// Unicode replacement characters, trailing values, and optionally unknown
// fields. Security-critical state files should use disallowUnknown=true.
func DecodeOne(data []byte, dst any, disallowUnknown bool) error {
	text, err := utf8x.Decode(data)
	if err != nil {
		return err
	}
	normalized := bytes.TrimSpace([]byte(text))
	if len(normalized) == 0 {
		return errors.New("JSON document is empty")
	}
	dec := json.NewDecoder(bytes.NewReader(normalized))
	dec.UseNumber()
	if disallowUnknown {
		dec.DisallowUnknownFields()
	}
	if err := dec.Decode(dst); err != nil {
		return err
	}
	var extra any
	if err := dec.Decode(&extra); !errors.Is(err, io.EOF) {
		if err == nil {
			return errors.New("JSON document contains multiple top-level values")
		}
		return fmt.Errorf("JSON document contains trailing data: %w", err)
	}
	return nil
}

// ReadFileBytes reads a bounded regular file exactly once. Callers that need
// multiple projections of a security-critical JSON document should decode from
// these returned bytes so all projections refer to the same input snapshot.
func ReadFileBytes(path string, maxBytes int64) ([]byte, error) {
	if maxBytes <= 0 {
		return nil, errors.New("JSON size limit must be positive")
	}
	abs, info, err := filex.RequireRegular(path)
	if err != nil {
		return nil, err
	}
	if info.Size() > maxBytes {
		return nil, fmt.Errorf("JSON document exceeds %d bytes", maxBytes)
	}
	f, err := os.Open(abs)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	data, err := io.ReadAll(io.LimitReader(f, maxBytes+1))
	if err != nil {
		return nil, err
	}
	if int64(len(data)) > maxBytes {
		return nil, fmt.Errorf("JSON document exceeds %d bytes", maxBytes)
	}
	return data, nil
}

// ValidateUniqueObjectKeys rejects duplicate object member names before normal
// struct/map decoding. When foldCase is true, differently-cased keys are also
// treated as duplicates because encoding/json performs case-insensitive field
// matching for structs and security-critical control documents must not be
// ambiguous across parsers.
func ValidateUniqueObjectKeys(data []byte, foldCase bool) error {
	text, err := utf8x.Decode(data)
	if err != nil {
		return err
	}
	normalized := bytes.TrimSpace([]byte(text))
	if len(normalized) == 0 {
		return errors.New("JSON document is empty")
	}
	dec := json.NewDecoder(bytes.NewReader(normalized))
	dec.UseNumber()
	if err := validateUniqueJSONValue(dec, "$", foldCase); err != nil {
		return err
	}
	if _, err := dec.Token(); !errors.Is(err, io.EOF) {
		if err == nil {
			return errors.New("JSON document contains multiple top-level values")
		}
		return fmt.Errorf("JSON document contains trailing data: %w", err)
	}
	return nil
}

func validateUniqueJSONValue(dec *json.Decoder, path string, foldCase bool) error {
	token, err := dec.Token()
	if err != nil {
		return err
	}
	delim, ok := token.(json.Delim)
	if !ok {
		return nil
	}
	switch delim {
	case '{':
		seen := map[string]string{}
		for dec.More() {
			keyToken, err := dec.Token()
			if err != nil {
				return err
			}
			key, ok := keyToken.(string)
			if !ok {
				return fmt.Errorf("JSON object key at %s is not a string", path)
			}
			normalizedKey := key
			if foldCase {
				normalizedKey = strings.ToLower(key)
			}
			if prior, exists := seen[normalizedKey]; exists {
				return fmt.Errorf("duplicate JSON object key at %s: %q and %q", path, prior, key)
			}
			seen[normalizedKey] = key
			if err := validateUniqueJSONValue(dec, path+"."+key, foldCase); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil {
			return err
		}
		if end != json.Delim('}') {
			return fmt.Errorf("JSON object at %s has invalid terminator", path)
		}
	case '[':
		index := 0
		for dec.More() {
			if err := validateUniqueJSONValue(dec, fmt.Sprintf("%s[%d]", path, index), foldCase); err != nil {
				return err
			}
			index++
		}
		end, err := dec.Token()
		if err != nil {
			return err
		}
		if end != json.Delim(']') {
			return fmt.Errorf("JSON array at %s has invalid terminator", path)
		}
	default:
		return fmt.Errorf("unexpected JSON delimiter %q at %s", delim, path)
	}
	return nil
}

// DecodeOneUnique validates duplicate-key safety, then decodes exactly one JSON
// value using the existing UTF-8/trailing-data/unknown-field policy.
func DecodeOneUnique(data []byte, dst any, disallowUnknown, foldCase bool) error {
	if err := ValidateUniqueObjectKeys(data, foldCase); err != nil {
		return err
	}
	return DecodeOne(data, dst, disallowUnknown)
}

// ReadFile decodes exactly one JSON value from a bounded regular file.
func ReadFile(path string, maxBytes int64, dst any, disallowUnknown bool) error {
	data, err := ReadFileBytes(path, maxBytes)
	if err != nil {
		return err
	}
	return DecodeOne(data, dst, disallowUnknown)
}

func EncodeCanonical(v any) ([]byte, error) {
	data, err := json.MarshalIndent(v, "", "  ")
	if err != nil {
		return nil, err
	}
	return append(data, '\n'), nil
}
