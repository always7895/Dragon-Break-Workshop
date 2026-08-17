package installercontract

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func templatePath(t *testing.T) string {
	t.Helper()
	_, file, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("runtime.Caller failed")
	}
	return filepath.Clean(filepath.Join(filepath.Dir(file), "..", "..", "packaging", "Install-v440-RC1.ps1.template"))
}

func TestValidateTemplateAcceptsV431RC2Installer(t *testing.T) {
	if err := ValidateTemplate(templatePath(t)); err != nil {
		t.Fatal(err)
	}
}

func TestValidateTemplateRejectsBroadUnixModeMask(t *testing.T) {
	data, err := os.ReadFile(templatePath(t))
	if err != nil {
		t.Fatal(err)
	}
	text := strings.Replace(string(data), "$unixEntryType -ne 0x4000", "ExternalAttributes -band 0xF0000000", 1)
	path := filepath.Join(t.TempDir(), "installer.ps1")
	if err := os.WriteFile(path, []byte(text), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := ValidateTemplate(path); err == nil {
		t.Fatal("expected broad Unix mode mask rejection")
	}
}

func TestInstallerReinterpretsSignedExternalAttributes(t *testing.T) {
	data, err := os.ReadFile(templatePath(t))
	if err != nil {
		t.Fatal(err)
	}
	text := string(data)
	for _, marker := range []string{
		"[BitConverter]::GetBytes([int32]$entry.ExternalAttributes)",
		"[BitConverter]::ToUInt32($externalAttributeBytes,0)",
		"[IO.FileAttributes]::ReparsePoint",
	} {
		if !strings.Contains(text, marker) {
			t.Fatalf("signed ExternalAttributes reinterpretation marker missing: %s", marker)
		}
	}
	if strings.Contains(text, "[uint32]$entry.ExternalAttributes") {
		t.Fatal("unsafe signed Int32 to UInt32 numeric cast remains")
	}
}
