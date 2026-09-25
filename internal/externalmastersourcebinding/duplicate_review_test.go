package externalmastersourcebinding

import (
	"bytes"
	"errors"
	"reflect"
	"strings"
	"testing"
)

func TestBuildRejectsAmbiguousReviewKeys(t *testing.T) {
	source := validRequirements()
	sourceBytes := encodeRequirements(t, source)
	reviewBytes := mustJSON(t, validReview(sourceBytes, source))

	if got := strings.Count(string(reviewBytes), `"reviewed":true`); got != 1 {
		t.Fatalf(`"reviewed":true occurrences = %d, want 1`, got)
	}

	cases := []string{
		`"reviewed":false,"reviewed":true`,
		`"Reviewed":false,"reviewed":true`,
		`"rev\u0069ewed":false,"reviewed":true`,
	}

	for index, replacement := range cases {
		mutated := bytes.Replace(reviewBytes, []byte(`"reviewed":true`), []byte(replacement), 1)
		sourceClone := append([]byte(nil), sourceBytes...)
		reviewClone := append([]byte(nil), mutated...)

		doc, err := Build(sourceBytes, mutated, testOptions())
		if !errors.Is(err, ErrInvalidInput) {
			t.Errorf("case %d: Build() error = %v, want %v", index, err, ErrInvalidInput)
		}
		if !reflect.DeepEqual(doc, Document{}) {
			t.Errorf("case %d: unexpected document: %+v", index, doc)
		}
		if !bytes.Equal(sourceBytes, sourceClone) || !bytes.Equal(mutated, reviewClone) {
			t.Errorf("case %d: Build mutated inputs", index)
		}
	}
}
