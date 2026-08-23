package workproductindex

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"math"
	"regexp"
	"sort"
	"strings"
)

const MaxControlDocumentBytes = 64 << 20

func decodeInputBytes(raw []byte) (InputDocument, string, error) {
	if len(raw) == 0 {
		return InputDocument{}, "", errors.New("input control document is empty")
	}
	if len(raw) > MaxControlDocumentBytes {
		return InputDocument{}, "", errors.New("input control document exceeds byte limit")
	}
	if err := rejectDuplicateJSONKeys(raw); err != nil {
		return InputDocument{}, "", err
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	var input InputDocument
	if err := dec.Decode(&input); err != nil {
		return InputDocument{}, "", fmt.Errorf("decode input control document: %w", err)
	}
	var trailing any
	if err := dec.Decode(&trailing); err != io.EOF {
		if err == nil {
			return InputDocument{}, "", errors.New("input control document contains trailing JSON")
		}
		return InputDocument{}, "", fmt.Errorf("decode trailing input: %w", err)
	}
	h := sha256.Sum256(raw)
	return input, hex.EncodeToString(h[:]), nil
}

func rejectDuplicateJSONKeys(raw []byte) error {
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.UseNumber()
	if err := consumeJSONValue(dec); err != nil {
		return fmt.Errorf("validate JSON object keys: %w", err)
	}
	if _, err := dec.Token(); err != io.EOF {
		if err == nil {
			return errors.New("input control document contains trailing JSON")
		}
		return fmt.Errorf("validate trailing JSON: %w", err)
	}
	return nil
}

var canonicalJSONKeyRE = regexp.MustCompile(`^[a-z][a-z0-9_]*$`)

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
		seen := make(map[string]struct{})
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

var opaqueIDRE = regexp.MustCompile(`^[a-z][a-z0-9-]{2,63}$`)
var sha256RE = regexp.MustCompile(`^[0-9a-f]{64}$`)

var allowedKinds = map[string]struct{}{
	"archive":            {},
	"staged_tree":        {},
	"materialized_tree":  {},
	"generated_output":   {},
	"validation_receipt": {},
	"sidecar_summary":    {},
}

var allowedDirtyScopes = map[string]struct{}{
	"archive":      {},
	"localization": {},
	"profile":      {},
	"promotion":    {},
	"runtime":      {},
	"evidence":     {},
}

func DefaultOptions() Options {
	return Options{
		MaxWorkProducts:    10000,
		MaxEvidenceRecords: 20000,
		MaxEvidenceRefs:    256,
		MaxDirtyScopes:     16,
		MaxSingleBytes:     1 << 40,
		MaxAggregateBytes:  math.MaxInt64,
	}
}

func validateOptions(o Options) error {
	if o.MaxWorkProducts <= 0 || o.MaxEvidenceRecords <= 0 || o.MaxEvidenceRefs <= 0 || o.MaxDirtyScopes <= 0 {
		return errors.New("all count limits must be positive")
	}
	if o.MaxSingleBytes == 0 || o.MaxAggregateBytes == 0 || o.MaxSingleBytes > o.MaxAggregateBytes {
		return errors.New("invalid byte limits")
	}
	return nil
}

func validateOpaqueID(label, value string) error {
	if !opaqueIDRE.MatchString(value) {
		return fmt.Errorf("%s must be a bounded opaque identifier", label)
	}
	if strings.Contains(value, "--") {
		return fmt.Errorf("%s contains a disallowed repeated separator", label)
	}
	return nil
}

func validateSHA(label, value string) error {
	if !sha256RE.MatchString(value) {
		return fmt.Errorf("%s must be lowercase SHA-256", label)
	}
	return nil
}

func addBounded(total, value, limit uint64) (uint64, error) {
	if value > limit || total > limit-value {
		return 0, errors.New("aggregate byte limit exceeded")
	}
	return total + value, nil
}

func canonicalDocumentSHA(v any) (string, error) {
	b, err := json.Marshal(v)
	if err != nil {
		return "", err
	}
	h := sha256.Sum256(b)
	return hex.EncodeToString(h[:]), nil
}

func validateSortedUniqueStrings(label string, values []string, max int, validator func(string, string) error) error {
	if len(values) > max {
		return fmt.Errorf("%s exceeds limit", label)
	}
	for i, v := range values {
		if validator != nil {
			if err := validator(label, v); err != nil {
				return err
			}
		}
		if i > 0 && values[i-1] >= v {
			return fmt.Errorf("%s must be strictly sorted and unique", label)
		}
	}
	return nil
}

func validateStatus(status string) error {
	switch status {
	case StatusVerifiedPresent, StatusVerifyRequired, StatusUnmapped:
		return nil
	default:
		return fmt.Errorf("unsupported work-product status %q", status)
	}
}

func validateTier(tier string) error {
	if tier != EvidenceTierHot && tier != EvidenceTierCold {
		return fmt.Errorf("unsupported evidence tier %q", tier)
	}
	return nil
}

func validateRetention(retention string) error {
	switch retention {
	case RetentionActive, RetentionRecent, RetentionArchive:
		return nil
	default:
		return fmt.Errorf("unsupported retention class %q", retention)
	}
}

func validateDirtyScopes(scopes []string, max int) error {
	if len(scopes) > max {
		return errors.New("dirty scopes exceed limit")
	}
	for i, scope := range scopes {
		if _, ok := allowedDirtyScopes[scope]; !ok {
			return fmt.Errorf("unsupported dirty scope %q", scope)
		}
		if i > 0 && scopes[i-1] >= scope {
			return errors.New("dirty scopes must be strictly sorted and unique")
		}
	}
	return nil
}

func sortedCopy(values []string) []string {
	out := append([]string(nil), values...)
	sort.Strings(out)
	return out
}
