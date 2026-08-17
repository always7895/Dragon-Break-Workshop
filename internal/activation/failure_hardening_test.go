package activation

import (
	"encoding/json"
	"os"
	"path/filepath"
	"testing"

	"skyrimmodops/supervisor/internal/buildinfo"
)

func TestRecoverActivationFailureRejectsTamperedJournalPaths(t *testing.T) {
	base := t.TempDir()
	mo2 := filepath.Join(base, "MO2")
	mods := filepath.Join(mo2, "mods")
	profiles := filepath.Join(mo2, "profiles")
	formal := filepath.Join(profiles, "Formal")
	for _, d := range []string{mods, formal} {
		if err := os.MkdirAll(d, 0o700); err != nil {
			t.Fatal(err)
		}
	}
	accepted := Report{MO2Root: mo2, ModsRoot: mods, ProfileRoot: formal}
	txid := "abcdef123456"
	outside := filepath.Join(base, "outside")
	j := activationFailureJournal{SchemaVersion: "modops.v450-activation-failure-recovery-journal.v1", Version: buildinfo.Version, TransactionID: txid, MO2Root: mo2, ModsRoot: mods, ProfilesRoot: profiles, QualificationMod: outside, QualificationProfile: filepath.Join(profiles, "_ModOpsActivationProfile-"+txid), FormalProfile: formal}
	jp := filepath.Join(base, "j.json")
	if err := writeJSONForActivationTest(jp, j); err != nil {
		t.Fatal(err)
	}
	if err := recoverActivationFailureOwned(jp, accepted); err == nil {
		t.Fatal("tampered path accepted")
	}
}
func TestRecoverActivationFailureExactOwnedCleanup(t *testing.T) {
	base := t.TempDir()
	mo2 := filepath.Join(base, "MO2")
	mods := filepath.Join(mo2, "mods")
	profiles := filepath.Join(mo2, "profiles")
	formal := filepath.Join(profiles, "Formal")
	for _, d := range []string{mods, formal} {
		if err := os.MkdirAll(d, 0o700); err != nil {
			t.Fatal(err)
		}
	}
	accepted := Report{MO2Root: mo2, ModsRoot: mods, ProfileRoot: formal}
	txid := "abcdef123456"
	mod := filepath.Join(mods, "_ModOpsActivationQualification-"+txid)
	profile := filepath.Join(profiles, "_ModOpsActivationProfile-"+txid)
	for _, x := range []struct{ p, k string }{{mod, "QUALIFICATION_MOD"}, {profile, "QUALIFICATION_PROFILE"}} {
		if err := os.MkdirAll(x.p, 0o700); err != nil {
			t.Fatal(err)
		}
		writeActivationOwnerForTest(t, x.p, txid, x.k)
		if err := os.WriteFile(filepath.Join(x.p, "payload"), []byte("x"), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	j := activationFailureJournal{SchemaVersion: "modops.v450-activation-failure-recovery-journal.v1", Version: buildinfo.Version, TransactionID: txid, MO2Root: mo2, ModsRoot: mods, ProfilesRoot: profiles, QualificationMod: mod, QualificationProfile: profile, FormalProfile: formal}
	jp := filepath.Join(base, "j.json")
	if err := writeJSONForActivationTest(jp, j); err != nil {
		t.Fatal(err)
	}
	if err := recoverActivationFailureOwned(jp, accepted); err != nil {
		t.Fatal(err)
	}
	if !absent(mod) || !absent(profile) || !absent(jp) {
		t.Fatal("recovery did not clean all owned artifacts")
	}
}
func writeJSONForActivationTest(path string, v any) error {
	b, err := json.Marshal(v)
	if err != nil {
		return err
	}
	b = append(b, '\n')
	return os.WriteFile(path, b, 0o600)
}
