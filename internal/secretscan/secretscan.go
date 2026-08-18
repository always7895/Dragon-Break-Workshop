package secretscan

import (
	"bytes"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"unicode/utf8"
)

const maxTextFileBytes = 16 * 1024 * 1024

type Finding struct {
	Path string
	Line int
	Rule string
}

type Result struct {
	ScannedFiles int
	Findings     []Finding
}

type rule struct {
	name    string
	pattern *regexp.Regexp
}

var contentRules = []rule{
	{name: "PRIVATE_KEY_PEM", pattern: regexp.MustCompile(`-----BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----`)},
	{name: "AWS_ACCESS_KEY_ID", pattern: regexp.MustCompile(`AKIA[0-9A-Z]{16}`)},
	{name: "GITHUB_TOKEN", pattern: regexp.MustCompile(`gh[pousr]_[A-Za-z0-9]{30,255}`)},
	{name: "GITHUB_FINE_GRAINED_PAT", pattern: regexp.MustCompile(`github_pat_[A-Za-z0-9_]{20,255}`)},
	{name: "OPENAI_STYLE_API_KEY", pattern: regexp.MustCompile(`sk-(?:proj-)?[A-Za-z0-9_-]{20,}`)},
	{name: "GOOGLE_API_KEY", pattern: regexp.MustCompile(`AIza[0-9A-Za-z_-]{35}`)},
	{name: "SLACK_TOKEN", pattern: regexp.MustCompile(`xox[baprs]-[0-9A-Za-z-]{10,}`)},
	{name: "BEARER_TOKEN", pattern: regexp.MustCompile(`(?i)\bBearer[ \t]+[A-Za-z0-9._~+/\-]{24,}`)},
	{name: "STRIPE_LIVE_SECRET", pattern: regexp.MustCompile(`sk_live_[0-9A-Za-z]{16,}`)},
	{name: "TWILIO_API_KEY", pattern: regexp.MustCompile(`SK[0-9a-fA-F]{32}`)},
}

var forbiddenCredentialNames = map[string]bool{
	"credentials.json":      true,
	"service-account.json":  true,
	"service_account.json":  true,
	"id_rsa":                true,
	"id_dsa":                true,
	"id_ecdsa":              true,
	"id_ed25519":            true,
	"id_xmss":               true,
}

var allowedDotEnvNames = map[string]bool{
	".env.example":  true,
	".env.sample":   true,
	".env.template": true,
}

func ScanRoot(root string) (Result, error) {
	var result Result
	rootAbs, err := filepath.Abs(root)
	if err != nil {
		return result, fmt.Errorf("resolve root: %w", err)
	}
	info, err := os.Stat(rootAbs)
	if err != nil {
		return result, fmt.Errorf("stat root: %w", err)
	}
	if !info.IsDir() {
		return result, fmt.Errorf("root is not a directory: %s", rootAbs)
	}

	err = filepath.WalkDir(rootAbs, func(path string, entry os.DirEntry, walkErr error) error {
		if walkErr != nil {
			return walkErr
		}
		if entry.IsDir() {
			if path != rootAbs && entry.Name() == ".git" {
				return filepath.SkipDir
			}
			return nil
		}
		if entry.Type()&os.ModeSymlink != 0 || !entry.Type().IsRegular() {
			return nil
		}

		rel, err := filepath.Rel(rootAbs, path)
		if err != nil {
			return err
		}
		rel = filepath.ToSlash(rel)
		base := strings.ToLower(entry.Name())
		if forbiddenCredentialNames[base] || (strings.HasPrefix(base, ".env") && !allowedDotEnvNames[base]) {
			result.Findings = append(result.Findings, Finding{Path: rel, Line: 0, Rule: "CREDENTIAL_FILENAME"})
		}

		fileInfo, err := entry.Info()
		if err != nil {
			return err
		}
		if fileInfo.Size() > maxTextFileBytes {
			return nil
		}
		data, err := os.ReadFile(path)
		if err != nil {
			return err
		}
		if bytes.IndexByte(data, 0) >= 0 || !utf8.Valid(data) {
			return nil
		}
		result.ScannedFiles++
		for _, rule := range contentRules {
			locations := rule.pattern.FindAllIndex(data, -1)
			for _, location := range locations {
				line := 1 + bytes.Count(data[:location[0]], []byte{'\n'})
				result.Findings = append(result.Findings, Finding{Path: rel, Line: line, Rule: rule.name})
			}
		}
		return nil
	})
	if err != nil {
		return result, fmt.Errorf("walk root: %w", err)
	}

	sort.Slice(result.Findings, func(i, j int) bool {
		if result.Findings[i].Path != result.Findings[j].Path {
			return result.Findings[i].Path < result.Findings[j].Path
		}
		if result.Findings[i].Line != result.Findings[j].Line {
			return result.Findings[i].Line < result.Findings[j].Line
		}
		return result.Findings[i].Rule < result.Findings[j].Rule
	})
	return result, nil
}
