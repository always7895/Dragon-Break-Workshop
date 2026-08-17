package rc1acceptance

import "testing"

func TestPinnedAcceptanceIdentities(t *testing.T) {
	for name, v := range map[string]string{"parent": ParentSHA256, "win64": AcceptedWin64SHA256, "source": AcceptedSourceSHA256, "exe": AcceptedExecutableSHA256, "synthetic": SyntheticEvidenceSHA256, "failure": FailureEvidenceSHA256} {
		if len(v) != 64 {
			t.Fatalf("%s invalid SHA-256 length", name)
		}
	}
}
