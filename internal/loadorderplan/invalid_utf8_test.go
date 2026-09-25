package loadorderplan

import (
	"bytes"
	"reflect"
	"strings"
	"testing"
)

// TestDecodeStrictRejectsInvalidUTF8 checks the direct decodeStrict decoder
// boundary only: raw input containing an invalid UTF-8 byte must be rejected
// without mutating the input. It does not qualify BuildFromRaw, CLI, or
// runtime behavior.
func TestDecodeStrictRejectsInvalidUTF8(t *testing.T) {
	prefix := `{"schema_version":"` + InputSchemaVersion + `","plugin_reviews":[{"mod_id":"mod-a","plugin_target":"bad`
	hash := strings.Repeat("a", 64)
	suffix := `.esp","plugin_content_sha256":"` + hash + `","review_sha256":"` + hash + `","review_completed":true,"internal_masters":[],"after":[],"before":[]}]}`

	raw := []byte(prefix)
	raw = append(raw, 0xff)
	raw = append(raw, suffix...)
	snapshot := append([]byte(nil), raw...)

	got, err := decodeStrict[InputDocument](raw, "Event139 input document")

	if err == nil {
		t.Errorf("decodeStrict[InputDocument] accepted raw input containing an invalid UTF-8 byte: want error, got nil")
	}
	if !reflect.DeepEqual(got, decodedDocument[InputDocument]{}) {
		t.Errorf("decodeStrict[InputDocument] returned non-zero value for invalid UTF-8 input: got %+v, want zero decodedDocument[InputDocument]", got)
	}
	if !bytes.Equal(raw, snapshot) {
		t.Errorf("decodeStrict[InputDocument] mutated its input: raw no longer equals pre-decode snapshot")
	}
}
