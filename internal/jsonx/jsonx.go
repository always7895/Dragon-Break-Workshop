package jsonx

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"os"

	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/utf8x"
)

// DecodeOne decodes exactly one UTF-8 JSON value. It rejects invalid UTF-8,
// Unicode replacement characters, trailing values, and optionally unknown
// fields. Security-critical state files should use disallowUnknown=true.
func DecodeOne(data []byte, dst any, disallowUnknown bool) error {
	return decodeOne(data, dst, disallowUnknown, false)
}

// stringsValidated is true only after ValidateUniqueObjectKeys has checked all
// decoded string tokens. This avoids a redundant token pass for the unique API.
func decodeOne(data []byte, dst any, disallowUnknown, stringsValidated bool) error {
	text, err := utf8x.Decode(data)
	if err != nil {
		return err
	}
	normalized := bytes.TrimSpace([]byte(text))
	if len(normalized) == 0 {
		return errors.New("JSON document is empty")
	}
	// Raw UTF-8 checks cannot see replacement characters introduced by escapes.
	// Uncertain escapes use the token parser before any destination decoding.
	if !stringsValidated && needsDecodedStringValidation(normalized) {
		if err := validateDecodedStrings(normalized); err != nil {
			return err
		}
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
	// Reserve a lookahead byte only when the signed limit can represent it.
	readLimit := maxBytes
	if readLimit < math.MaxInt64 {
		readLimit++
	}
	data, err := io.ReadAll(io.LimitReader(f, readLimit))
	if err != nil {
		return nil, err
	}
	if int64(len(data)) > maxBytes {
		return nil, fmt.Errorf("JSON document exceeds %d bytes", maxBytes)
	}
	return data, nil
}

// ValidateUniqueObjectKeys rejects duplicate object member names before normal
// struct/map decoding. When foldCase is true, it rejects encoding/json's
// Unicode simple-fold aliases as well as legacy strings.ToLower collisions.
// This is deliberately stricter than standard struct decoding: security-critical
// control documents must not be ambiguous across parsers.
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

// DecodeOneUnique validates duplicate-key safety, then decodes exactly one JSON
// value using the existing UTF-8/trailing-data/unknown-field policy.
func DecodeOneUnique(data []byte, dst any, disallowUnknown, foldCase bool) error {
	if err := ValidateUniqueObjectKeys(data, foldCase); err != nil {
		return err
	}
	return decodeOne(data, dst, disallowUnknown, true)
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
