package secretscan

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func writeFixture(t *testing.T, root, name, content string) {
	t.Helper()
	path := filepath.Join(root, filepath.FromSlash(name))
	if err := os.MkdirAll(filepath.Dir(path), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(path, []byte(content), 0o600); err != nil {
		t.Fatal(err)
	}
}

func TestScanRootAcceptsHashesAndExamples(t *testing.T) {
	root := t.TempDir()
	writeFixture(t, root, "README.md", "sha256=117E352EDD29843A7E73B43512B4A2D236B22D674CF2831FF7800AAB24D79202\ncommit=1985cc2dacbc55f7b178664f4aed8c97fa7be445\n")
	writeFixture(t, root, ".env.example", "API_KEY=replace-me\n")

	result, err := ScanRoot(root)
	if err != nil {
		t.Fatal(err)
	}
	if len(result.Findings) != 0 {
		t.Fatalf("unexpected findings: %+v", result.Findings)
	}
	if result.ScannedFiles != 2 {
		t.Fatalf("scanned files=%d want 2", result.ScannedFiles)
	}
}

func TestScanRootFindsHighSignalCredentialsWithoutReturningSecretValue(t *testing.T) {
	root := t.TempDir()
	githubToken := "gh" + "p_" + strings.Repeat("A", 36)
	openAIStyle := "s" + "k-" + strings.Repeat("b", 40)
	privateKey := "-----BEGIN " + "PRIVATE KEY-----"
	writeFixture(t, root, "config.txt", githubToken+"\n"+openAIStyle+"\n"+privateKey+"\n")

	result, err := ScanRoot(root)
	if err != nil {
		t.Fatal(err)
	}
	if len(result.Findings) != 3 {
		t.Fatalf("findings=%+v want 3", result.Findings)
	}
	want := map[string]bool{
		"GITHUB_TOKEN":         true,
		"OPENAI_STYLE_API_KEY": true,
		"PRIVATE_KEY_PEM":      true,
	}
	for _, finding := range result.Findings {
		if !want[finding.Rule] {
			t.Fatalf("unexpected rule: %+v", finding)
		}
		if finding.Path != "config.txt" || finding.Line < 1 {
			t.Fatalf("unexpected location: %+v", finding)
		}
	}
}

func TestScanRootRejectsCredentialFilename(t *testing.T) {
	root := t.TempDir()
	writeFixture(t, root, ".env", "placeholder=true\n")
	writeFixture(t, root, "nested/credentials.json", "{}\n")

	result, err := ScanRoot(root)
	if err != nil {
		t.Fatal(err)
	}
	if len(result.Findings) != 2 {
		t.Fatalf("findings=%+v want 2", result.Findings)
	}
	for _, finding := range result.Findings {
		if finding.Rule != "CREDENTIAL_FILENAME" || finding.Line != 0 {
			t.Fatalf("unexpected finding: %+v", finding)
		}
	}
}

func TestScanRootSkipsGitMetadataAndBinaryFiles(t *testing.T) {
	root := t.TempDir()
	writeFixture(t, root, ".git/config", "gh"+"p_"+strings.Repeat("Z", 36)+"\n")
	binaryPath := filepath.Join(root, "artifact.bin")
	binary := append([]byte{0, 1, 2}, []byte("gh"+"p_"+strings.Repeat("Z", 36))...)
	if err := os.WriteFile(binaryPath, binary, 0o600); err != nil {
		t.Fatal(err)
	}

	result, err := ScanRoot(root)
	if err != nil {
		t.Fatal(err)
	}
	if len(result.Findings) != 0 {
		t.Fatalf("unexpected findings: %+v", result.Findings)
	}
}
