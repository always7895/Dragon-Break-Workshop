package utf16secretscan

import (
	"bytes"
	"encoding/binary"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"unicode/utf16"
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

func decodeUTF16BOM(data []byte) ([]byte, bool) {
	if len(data) < 2 {
		return nil, false
	}
	var order binary.ByteOrder
	switch {
	case data[0] == 0xff && data[1] == 0xfe:
		order = binary.LittleEndian
	case data[0] == 0xfe && data[1] == 0xff:
		order = binary.BigEndian
	default:
		return nil, false
	}
	body := data[2:]
	if len(body)%2 != 0 {
		return nil, false
	}
	units := make([]uint16, len(body)/2)
	for i := range units {
		units[i] = order.Uint16(body[i*2 : i*2+2])
	}
	return []byte(string(utf16.Decode(units))), true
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
		decoded, ok := decodeUTF16BOM(data)
		if !ok {
			return nil
		}

		rel, err := filepath.Rel(rootAbs, path)
		if err != nil {
			return err
		}
		rel = filepath.ToSlash(rel)
		result.ScannedFiles++
		for _, rule := range contentRules {
			locations := rule.pattern.FindAllIndex(decoded, -1)
			for _, location := range locations {
				line := 1 + bytes.Count(decoded[:location[0]], []byte{'\n'})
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
		return strings.Compare(result.Findings[i].Rule, result.Findings[j].Rule) < 0
	})
	return result, nil
}
