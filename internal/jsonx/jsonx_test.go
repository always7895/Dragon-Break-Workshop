package jsonx

import "testing"

type sample struct {
	A string `json:"a"`
}

func TestDecodeOneRejectsTrailingValue(t *testing.T) {
	var out sample
	if err := DecodeOne([]byte(`{"a":"x"} {"a":"y"}`), &out, true); err == nil {
		t.Fatal("expected trailing JSON value rejection")
	}
}

func TestDecodeOneRejectsUnknownField(t *testing.T) {
	var out sample
	if err := DecodeOne([]byte(`{"a":"x","b":1}`), &out, true); err == nil {
		t.Fatal("expected unknown field rejection")
	}
}

func TestDecodeOneAcceptsBOM(t *testing.T) {
	var out sample
	data := append([]byte{0xEF, 0xBB, 0xBF}, []byte(`{"a":"x"}`)...)
	if err := DecodeOne(data, &out, true); err != nil {
		t.Fatal(err)
	}
	if out.A != "x" {
		t.Fatalf("unexpected value %q", out.A)
	}
}

func TestValidateUniqueObjectKeysRejectsExactAndFoldedDuplicates(t *testing.T) {
	if err := ValidateUniqueObjectKeys([]byte(`{"a":1,"a":2}`), false); err == nil {
		t.Fatal("expected exact duplicate key rejection")
	}
	if err := ValidateUniqueObjectKeys([]byte(`{"mo2_write_lock":false,"MO2_WRITE_LOCK":true}`), true); err == nil {
		t.Fatal("expected case-folded duplicate key rejection")
	}
	if err := ValidateUniqueObjectKeys([]byte(`{"outer":{"a":1,"A":2}}`), true); err == nil {
		t.Fatal("expected nested folded duplicate key rejection")
	}
	if err := ValidateUniqueObjectKeys([]byte(`{"a":1,"A":2}`), false); err != nil {
		t.Fatalf("case-sensitive mode rejected distinct keys: %v", err)
	}
}

func TestDecodeOneUniquePreservesForwardCompatibleFields(t *testing.T) {
	var out map[string]any
	if err := DecodeOneUnique([]byte(`{"a":1,"future":{"x":2}}`), &out, false, true); err != nil {
		t.Fatal(err)
	}
}
