package rc2acceptance

import "testing"

func TestConstantsArePinned(t *testing.T) {
	if ParentSize <= 0 || TargetEvidenceSize <= 0 || len(ParentSHA256) != 64 || len(TargetEvidenceSHA256) != 64 {
		t.Fatal("RC2 acceptance constants are not pinned")
	}
	if AcceptedPreviewTransactionID == "" || len(AcceptedSyntheticArchiveSHA256) != 64 {
		t.Fatal("target acceptance identity is incomplete")
	}
}
