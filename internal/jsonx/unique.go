package jsonx

import (
	"encoding/json"
	"errors"
	"fmt"
	"strconv"
	"strings"
	"unicode"
)

const maxJSONNestingDepth = 10000

var errJSONNestingDepth = errors.New("JSON document exceeds maximum nesting depth 10000")

type uniqueJSONFrame struct {
	kind   json.Delim
	hasKey bool
	seen   map[string]string
	key    string
	index  int
}

// foldUniqueJSONKey preserves legacy lowercase collisions and additionally
// folds Unicode simple-fold aliases recognized by encoding/json. This collision
// key never replaces the original spelling in the document or diagnostics.
func foldUniqueJSONKey(key string) string {
	return strings.Map(func(r rune) rune {
		if r <= unicode.MaxASCII {
			return r // ToLower has already handled ASCII without an extra allocation.
		}
		smallest := r
		for next := unicode.SimpleFold(r); next != r; next = unicode.SimpleFold(next) {
			if lower := unicode.ToLower(next); lower < smallest {
				smallest = lower
			}
		}
		return smallest
	}, strings.ToLower(key))
}

// validateUniqueJSONValue consumes one value without recursive calls or eager
// ancestor-path concatenation. Maps belong to individual active objects. A
// scalar or closed container completes exactly one value in its parent.
func validateUniqueJSONValue(dec *json.Decoder, path string, foldCase bool) error {
	var frames []uniqueJSONFrame
	wantValue := true
	for {
		if wantValue {
			token, err := dec.Token()
			if err != nil {
				return err
			}
			if text, ok := token.(string); ok {
				if err := rejectDecodedReplacement(text); err != nil {
					return err
				}
			}
			if delim, ok := token.(json.Delim); ok {
				if delim != '{' && delim != '[' {
					return fmt.Errorf("unexpected JSON delimiter %q at %s", delim, uniqueJSONPath(path, frames, true))
				}
				// Token may have consumed the opener; do not append an application
				// frame when the active-container bound has already been reached.
				if len(frames) == maxJSONNestingDepth {
					return errJSONNestingDepth
				}
				frames = append(frames, uniqueJSONFrame{kind: delim})
				wantValue = false
				continue
			}
		} else {
			frame := &frames[len(frames)-1]
			if dec.More() {
				if frame.kind == '{' {
					keyToken, err := dec.Token()
					if err != nil {
						return err
					}
					key, ok := keyToken.(string)
					if !ok {
						return fmt.Errorf("JSON object key at %s is not a string", uniqueJSONPath(path, frames, false))
					}
					if err := rejectDecodedReplacement(key); err != nil {
						return err
					}
					normalizedKey := key
					if foldCase {
						normalizedKey = foldUniqueJSONKey(key)
					}
					// A single member needs no map. Until a second distinct key,
					// the pending key is also the complete seen-key set.
					prior, duplicate := frame.seen[normalizedKey]
					if frame.seen == nil && frame.hasKey {
						normalizedPrior := frame.key
						if foldCase {
							normalizedPrior = foldUniqueJSONKey(normalizedPrior)
						}
						if normalizedPrior == normalizedKey {
							prior, duplicate = frame.key, true
						} else {
							frame.seen = map[string]string{normalizedPrior: frame.key}
						}
					}
					if duplicate {
						return fmt.Errorf("duplicate JSON object key at %s: %q and %q", uniqueJSONPath(path, frames, false), prior, key)
					}
					if frame.seen != nil {
						frame.seen[normalizedKey] = key
					}
					frame.key, frame.hasKey = key, true
				}
				wantValue = true
				continue
			}
			end, err := dec.Token()
			if err != nil {
				return err
			}
			if frame.kind == '{' && end != json.Delim('}') {
				return fmt.Errorf("JSON object at %s has invalid terminator", uniqueJSONPath(path, frames, false))
			}
			if frame.kind == '[' && end != json.Delim(']') {
				return fmt.Errorf("JSON array at %s has invalid terminator", uniqueJSONPath(path, frames, false))
			}
			frames[len(frames)-1] = uniqueJSONFrame{}
			frames = frames[:len(frames)-1]
		}

		if len(frames) == 0 {
			return nil
		}
		if frames[len(frames)-1].kind == '[' {
			frames[len(frames)-1].index++
		}
		wantValue = false
	}
}

// Paths keep the historical raw-key spelling, including punctuation ambiguity.
// Render only on error, once, rather than retaining a path string at each depth.
func uniqueJSONPath(root string, frames []uniqueJSONFrame, pendingValue bool) string {
	var path strings.Builder
	path.WriteString(root)
	// Ancestors retain their current key/index until the child completes.
	end := len(frames) - 1
	if pendingValue {
		end++
	}
	for i := 0; i < end; i++ {
		frame := &frames[i]
		if frame.kind == '[' {
			path.WriteByte('[')
			path.WriteString(strconv.Itoa(frame.index))
			path.WriteByte(']')
		} else {
			path.WriteByte('.')
			path.WriteString(frame.key)
		}
	}
	return path.String()
}
