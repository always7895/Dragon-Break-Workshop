package v450rc4acceptance

import "testing"

func TestEvidenceBound(t *testing.T) {
	if maxEvidenceMemberBytes != 16*1024*1024 {
		t.Fatal("unexpected evidence bound")
	}
}
func TestSameStringSetFold(t *testing.T) {
	if !sameStringSetFold([]string{`E:\\A`, `E:\\B`}, []string{`e:\\b`, `e:\\a`}) {
		t.Fatal("set comparison failed")
	}
	if sameStringSetFold([]string{"a"}, []string{"b"}) {
		t.Fatal("mismatch accepted")
	}
}
