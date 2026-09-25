package jsonx

import (
	"bytes"
	"encoding/json"
	"errors"
	"io"
	"strings"
)

// needsDecodedStringValidation reports whether data might decode to U+FFFD.
// It scans each backslash run once. Only the final slash in an odd-length run
// starts an active lowercase \u escape; malformed or uncertain forms retain
// the full token pass. A high surrogate is safe only when the immediately
// following bytes are one active \u escape for a valid low surrogate.
func needsDecodedStringValidation(data []byte) bool {
	for i := 0; i < len(data); {
		if data[i] != '\\' {
			i++
			continue
		}

		start := i
		for i < len(data) && data[i] == '\\' {
			i++
		}
		if (i-start)%2 == 0 || i == len(data) || data[i] != 'u' {
			continue
		}

		unit, next, ok := unicodeEscapeUnit(data, i)
		if !ok || unit == 0xfffd || (unit >= 0xdc00 && unit <= 0xdfff) {
			return true
		}
		if unit < 0xd800 || unit > 0xdbff {
			i = next
			continue
		}

		// The low escape must start at next with exactly one slash. A longer
		// run here contains decoded literal slashes and is not adjacent.
		if next >= len(data) || data[next] != '\\' || next+1 >= len(data) || data[next+1] != 'u' {
			return true
		}
		low, afterLow, lowOK := unicodeEscapeUnit(data, next+1)
		if !lowOK || low < 0xdc00 || low > 0xdfff {
			return true
		}
		i = afterLow
	}
	return false
}

// unicodeEscapeUnit parses the four hexadecimal digits after a lowercase u.
// The returned next index is immediately after the code unit.
func unicodeEscapeUnit(data []byte, u int) (unit uint16, next int, ok bool) {
	if u+5 > len(data) {
		return 0, u, false
	}
	for i := u + 1; i < u+5; i++ {
		digit, valid := hexDigit(data[i])
		if !valid {
			return 0, u, false
		}
		unit = unit<<4 | uint16(digit)
	}
	return unit, u + 5, true
}

func hexDigit(b byte) (byte, bool) {
	switch {
	case b >= '0' && b <= '9':
		return b - '0', true
	case b >= 'a' && b <= 'f':
		return b - 'a' + 10, true
	case b >= 'A' && b <= 'F':
		return b - 'A' + 10, true
	default:
		return 0, false
	}
}

// rejectDecodedReplacement also catches unpaired surrogate escapes, which
// encoding/json normalizes to U+FFFD after the raw UTF-8 check.
func rejectDecodedReplacement(text string) error {
	if strings.ContainsRune(text, '\uFFFD') {
		return errors.New("JSON string contains Unicode replacement character U+FFFD")
	}
	return nil
}

// Tokenization does not enforce duplicate-key or destination field policies.
// The destination decoder still decides unknown fields and multiple roots.
func validateDecodedStrings(data []byte) error {
	dec := json.NewDecoder(bytes.NewReader(data))
	dec.UseNumber()
	depth := 0
	for {
		token, err := dec.Token()
		if errors.Is(err, io.EOF) {
			return nil
		}
		if err != nil {
			return err
		}
		if delim, ok := token.(json.Delim); ok {
			switch delim {
			case '{', '[':
				if depth == maxJSONNestingDepth {
					return errJSONNestingDepth
				}
				depth++
			case '}', ']':
				depth--
			}
		}
		if text, ok := token.(string); ok {
			if err := rejectDecodedReplacement(text); err != nil {
				return err
			}
		}
	}
}
