package installcontractplanner

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"regexp"
	"strings"
)

var opaqueIDRE = regexp.MustCompile(`^[a-z][a-z0-9-]{2,63}$`)
var sha256RE = regexp.MustCompile(`^[0-9a-f]{64}$`)
var canonicalJSONKeyRE = regexp.MustCompile(`^[a-z][a-z0-9_]*$`)
var capabilityRE = regexp.MustCompile(`^[a-z][a-z0-9_.:-]{2,127}$`)

type decodedDocument[T any] struct {
	Value  T
	SHA256 string
}

func decodeStrict[T any](raw []byte, label string) (decodedDocument[T], error) {
	if len(raw) == 0 {
		return decodedDocument[T]{}, fmt.Errorf("%s is empty", label)
	}
	if len(raw) > MaxControlDocumentBytes {
		return decodedDocument[T]{}, fmt.Errorf("%s exceeds byte limit", label)
	}
	if err := rejectDuplicateJSONKeys(raw); err != nil {
		return decodedDocument[T]{}, fmt.Errorf("%s: %w", label, err)
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	var value T
	if err := dec.Decode(&value); err != nil {
		return decodedDocument[T]{}, fmt.Errorf("decode %s: %w", label, err)
	}
	var trailing any
	if err := dec.Decode(&trailing); err != io.EOF {
		if err == nil {
			return decodedDocument[T]{}, fmt.Errorf("%s contains trailing JSON", label)
		}
		return decodedDocument[T]{}, fmt.Errorf("decode trailing %s: %w", label, err)
	}
	h := sha256.Sum256(raw)
	return decodedDocument[T]{Value: value, SHA256: hex.EncodeToString(h[:])}, nil
}

func rejectDuplicateJSONKeys(raw []byte) error {
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	if err := consumeJSONValue(dec); err != nil {
		return err
	}
	if _, err := dec.Token(); err != io.EOF {
		if err == nil {
			return errors.New("trailing JSON")
		}
		return err
	}
	return nil
}

func consumeJSONValue(dec *json.Decoder) error {
	tok, err := dec.Token()
	if err != nil {
		return err
	}
	delim, ok := tok.(json.Delim)
	if !ok {
		return nil
	}
	switch delim {
	case '{':
		seen := map[string]struct{}{}
		for dec.More() {
			keyToken, err := dec.Token()
			if err != nil {
				return err
			}
			key, ok := keyToken.(string)
			if !ok {
				return errors.New("object key is not a string")
			}
			if !canonicalJSONKeyRE.MatchString(key) {
				return fmt.Errorf("JSON object key %q must use canonical lowercase snake_case", key)
			}
			if _, exists := seen[key]; exists {
				return fmt.Errorf("duplicate JSON object key %q", key)
			}
			seen[key] = struct{}{}
			if err := consumeJSONValue(dec); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil {
			return err
		}
		if end != json.Delim('}') {
			return errors.New("object did not terminate correctly")
		}
	case '[':
		for dec.More() {
			if err := consumeJSONValue(dec); err != nil {
				return err
			}
		}
		end, err := dec.Token()
		if err != nil {
			return err
		}
		if end != json.Delim(']') {
			return errors.New("array did not terminate correctly")
		}
	default:
		return fmt.Errorf("unexpected JSON delimiter %q", delim)
	}
	return nil
}

func validateSHA(label, value string) error {
	if !sha256RE.MatchString(value) {
		return fmt.Errorf("%s must be lowercase SHA-256", label)
	}
	return nil
}

func validateOpaqueID(label, value string) error {
	if !opaqueIDRE.MatchString(value) || strings.Contains(value, "--") {
		return fmt.Errorf("%s must be a bounded opaque identifier", label)
	}
	return nil
}

func validateCapability(label, value string) error {
	if !capabilityRE.MatchString(value) {
		return fmt.Errorf("%s must be a bounded canonical capability", label)
	}
	return nil
}

func canonicalSHA(v any) (string, error) {
	b, err := json.Marshal(v)
	if err != nil {
		return "", err
	}
	h := sha256.Sum256(b)
	return hex.EncodeToString(h[:]), nil
}

func strictlySortedUnique(values []string) bool {
	for i := 1; i < len(values); i++ {
		if values[i-1] >= values[i] {
			return false
		}
	}
	return true
}
