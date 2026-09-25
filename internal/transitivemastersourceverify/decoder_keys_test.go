package transitivemastersourceverify

import (
	"bytes"
	"errors"
	"testing"

	binding "skyrimmodops/supervisor/internal/transitivemastersourcebinding"
)

// TestVerifierBindingJSONBoundary exercises strict decodeStrict key-boundary
// behavior only. This is pure decoder scope: no full-document schema
// validation, no Verify, no staging, no filesystem access. Full verifier
// qualification is separate.
func TestVerifierBindingJSONBoundary(t *testing.T) {
	cases := []struct {
		name    string
		input   string
		invalid bool
	}{
		{
			name:    "exact",
			input:   `{"read_only_review":false,"read_only_review":true}`,
			invalid: true,
		},
		{
			name:    "case",
			input:   `{"Read_Only_Review":false,"read_only_review":true}`,
			invalid: true,
		},
		{
			name:    "escaped",
			input:   `{"read_only_revi\u0065w":false,"read_only_review":true}`,
			invalid: true,
		},
		{
			name:  "valid",
			input: `{"read_only_review":true}`,
		},
		{
			name:  "standalone_case",
			input: `{"Read_Only_Review":true}`,
		},
		{
			name:    "bom",
			input:   "\xef\xbb\xbf" + `{"read_only_review":true}`,
			invalid: true,
		},
		{
			name:    "unknown",
			input:   `{"unreviewed_metadata":true}`,
			invalid: true,
		},
		{
			name:    "trailing",
			input:   `{} {}`,
			invalid: true,
		},
	}

	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			data := []byte(c.input)
			before := append([]byte(nil), data...)
			var target binding.Document
			err := decodeStrict(data, &target)

			if c.invalid {
				if !errors.Is(err, ErrInvalidInput) {
					t.Errorf("expected ErrInvalidInput, got err=%v", err)
				}
			} else {
				if err != nil {
					t.Errorf("expected nil error, got err=%v", err)
				}
				if !target.ReadOnlyReview {
					t.Errorf("expected target.ReadOnlyReview=true, got %v", target.ReadOnlyReview)
				}
			}

			if !bytes.Equal(data, before) {
				t.Errorf("decodeStrict mutated the input buffer: before=%q after=%q", before, data)
			}
		})
	}
}
