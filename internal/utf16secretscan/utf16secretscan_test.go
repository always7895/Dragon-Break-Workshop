package utf16secretscan

import (
	"encoding/binary"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"unicode/utf16"
)

func encodeUTF16(t *testing.T, content string, order binary.ByteOrder) []byte {
	t.Helper()
	units := utf16.Encode([]rune(content))
	data := make([]byte, 2+len(units)*2)
	if order == binary.LittleEndian {
		data[0], data[1] = 0xff, 0xfe
	} else {
		data[0], data[1] = 0xfe, 0xff
	}
	for i, unit := range units {
		order.PutUint16(data[2+i*2:2+i*2+2], unit)
	}
	return data
}

func writeUTF16Fixture(t *testing.T, root, name, content string, order binary.ByteOrder) {
	t.Helper()
	path := filepath.Join(root, filepath.FromSlash(name))
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, encodeUTF16(t, content, order), 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestScanRootFindsUTF16LEAndBEWithoutReturningSecretValue(t *testing.T) {
	root := t.TempDir()
	githubToken := "gh" + "p_" + strings.Repeat("A", 36)
	openAIStyle := "s" + "k-" + strings.Repeat("b", 40)
	writeUTF16Fixture(t, root, "le.txt", "header\n"+githubToken+"\n", binary.LittleEndian)
	writeUTF16Fixture(t, root, "nested/be.txt", openAIStyle+"\n", binary.BigEndian)

	result, err := ScanRoot(root)
	if err != nil {
		t.Fatal(err)
	}
	if result.ScannedFiles != 2 {
		t.Fatalf("scanned files=%d want 2", result.ScannedFiles)
	}
	if len(result.Findings) != 2 {
		t.Fatalf("findings=%+v want 2", result.Findings)
	}
	if result.Findings[0].Path != "le.txt" || result.Findings[0].Line != 2 || result.Findings[0].Rule != "GITHUB_TOKEN" {
		t.Fatalf("unexpected first finding: %+v", result.Findings[0])
	}
	if result.Findings[1].Path != "nested/be.txt" || result.Findings[1].Line != 1 || result.Findings[1].Rule != "OPENAI_STYLE_API_KEY" {
		t.Fatalf("unexpected second finding: %+v", result.Findings[1])
	}
}

func TestScanRootSkipsUTF8AndMalformedUTF16(t *testing.T) {
	root := t.TempDir()
	if err := os.WriteFile(filepath.Join(root, "utf8.txt"), []byte("gh"+"p_"+strings.Repeat("Z", 36)), 0o600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(root, "odd.bin"), []byte{0xff, 0xfe, 'A'}, 0o600); err != nil {
		t.Fatal(err)
	}

	result, err := ScanRoot(root)
	if err != nil {
		t.Fatal(err)
	}
	if result.ScannedFiles != 0 || len(result.Findings) != 0 {
		t.Fatalf("unexpected result: %+v", result)
	}
}

func TestScanRootSkipsGitMetadata(t *testing.T) {
	root := t.TempDir()
	token := "gh" + "p_" + strings.Repeat("Z", 36)
	writeUTF16Fixture(t, root, ".git/config", token+"\n", binary.LittleEndian)

	result, err := ScanRoot(root)
	if err != nil {
		t.Fatal(err)
	}
	if result.ScannedFiles != 0 || len(result.Findings) != 0 {
		t.Fatalf("unexpected result: %+v", result)
	}
}
