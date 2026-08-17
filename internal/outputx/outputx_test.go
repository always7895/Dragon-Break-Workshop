package outputx

import (
	"os"
	"path/filepath"
	"testing"
)

func TestTransactionPublishAndVerify(t *testing.T) {
	final := filepath.Join(t.TempDir(), "artifact")
	tx, err := Begin(final, "TEST")
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(tx.WorkDir, "result.json"), []byte("{\"ok\":true}\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	pub, err := tx.Commit()
	if err != nil {
		t.Fatal(err)
	}
	if err := VerifyExtracted(pub.Directory); err != nil {
		t.Fatal(err)
	}
	audit, err := AuditZIP(pub.ZIP, DefaultMaxBytes)
	if err != nil || !audit.Passed {
		t.Fatalf("audit=%+v err=%v", audit, err)
	}
}

func TestTransactionRejectsEmpty(t *testing.T) {
	tx, err := Begin(filepath.Join(t.TempDir(), "empty"), "TEST")
	if err != nil {
		t.Fatal(err)
	}
	defer tx.Abort()
	if _, err := tx.Commit(); err == nil {
		t.Fatal("empty artifact accepted")
	}
}

func TestVerifyRejectsTamper(t *testing.T) {
	final := filepath.Join(t.TempDir(), "artifact")
	tx, _ := Begin(final, "TEST")
	_ = os.WriteFile(filepath.Join(tx.WorkDir, "a.txt"), []byte("a"), 0o600)
	pub, err := tx.Commit()
	if err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(pub.Directory, "a.txt"), []byte("b"), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := VerifyExtracted(pub.Directory); err == nil {
		t.Fatal("tampered artifact accepted")
	}
}
