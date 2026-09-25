package loadorderplan

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"reflect"
	"testing"
)

// Direct generic decoder controls only; not BuildFromRaw, CLI or runtime qualification.
func TestDecodeStrictUTF8Controls(t *testing.T) {
	type document struct {
		Name string `json:"name"`
	}
	wrapped := func(value []byte) []byte {
		raw := append([]byte(`{"name":"`), value...)
		return append(raw, []byte(`"}`)...)
	}
	cases := []struct {
		name   string
		raw    []byte
		want   string
		reject bool
	}{
		{"valid_ascii", []byte(`{"name":"plugin.esp"}`), "plugin.esp", false},
		{"valid_multibyte_no_normalization", wrapped([]byte("Cafe\u0301_日本語.esp")), "Cafe\u0301_日本語.esp", false},
		{"literal_replacement_character_unchanged", wrapped([]byte("\uFFFD.esp")), "\uFFFD.esp", false},
		{"surrogate_escape_policy_unchanged", []byte(`{"name":"\ud800"}`), "\uFFFD", false},
		{"truncated_utf8", wrapped([]byte{0xe2, 0x82}), "", true},
		{"invalid_byte", wrapped([]byte{0xff}), "", true},
		{"overlong_utf8", wrapped([]byte{0xc0, 0xaf}), "", true},
		{"duplicate_key", []byte(`{"name":"a","name":"b"}`), "", true},
		{"noncanonical_key", []byte(`{"Name":"a"}`), "", true},
		{"unknown_field", []byte(`{"extra":"a"}`), "", true},
		{"trailing_json", []byte(`{"name":"a"} {}`), "", true},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			snapshot := append([]byte(nil), tc.raw...)
			got, err := decodeStrict[document](tc.raw, "UTF-8 control")
			if tc.reject {
				if err == nil {
					t.Errorf("expected rejection, got %+v", got)
				}
				if !reflect.DeepEqual(got, decodedDocument[document]{}) {
					t.Errorf("rejection returned usable document: %+v", got)
				}
			} else {
				if err != nil {
					t.Errorf("valid control rejected: %v", err)
				}
				if got.Value.Name != tc.want {
					t.Errorf("decoded value changed: got %q want %q", got.Value.Name, tc.want)
				}
				hash := sha256.Sum256(snapshot)
				if got.SHA256 != hex.EncodeToString(hash[:]) {
					t.Errorf("raw byte SHA binding changed: %q", got.SHA256)
				}
			}
			if !bytes.Equal(tc.raw, snapshot) {
				t.Errorf("decoder mutated input bytes")
			}
		})
	}
}
