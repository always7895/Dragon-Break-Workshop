package rc4acceptance

import "testing"

func TestConstantsArePinned(t *testing.T) {
	if ParentSize <= 0 || AcceptanceSize <= 0 || len(ParentSHA256) != 64 || len(AcceptanceSHA256) != 64 {
		t.Fatal("RC4 acceptance constants are not pinned")
	}
	if AcceptedTransactionID != "cf71e1dcdbd0" || len(AcceptedSyntheticArchiveSHA256) != 64 {
		t.Fatal("RC4 transaction identity mismatch")
	}
}
