package githubcontract

import (
	"bufio"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"strings"
)

var fullSHA = regexp.MustCompile(`^[0-9a-fA-F]{40}$`)

// Validate audits the repository's GitHub automation as data. It intentionally
// uses a conservative line-based policy rather than attempting to execute YAML.
func Validate(root string) error {
	required := []string{"ci.yml", "codeql.yml", "reproducible-build.yml"}
	for _, name := range required {
		path := filepath.Join(root, ".github", "workflows", name)
		if err := validateWorkflow(path); err != nil {
			return fmt.Errorf("%s: %w", name, err)
		}
	}
	dependabot := filepath.Join(root, ".github", "dependabot.yml")
	if info, err := os.Stat(dependabot); err != nil || !info.Mode().IsRegular() {
		return errors.New(".github/dependabot.yml is missing or not a regular file")
	}
	return nil
}

func validateWorkflow(path string) error {
	data, err := os.ReadFile(path)
	if err != nil {
		return err
	}
	text := string(data)
	lower := strings.ToLower(text)
	for _, forbidden := range []string{
		"pull_request_target:",
		"permissions: write-all",
		"secrets: inherit",
		"persist-credentials: true",
		"curl | sh",
		"curl | bash",
		"invoke-expression",
	} {
		if strings.Contains(lower, forbidden) {
			return fmt.Errorf("forbidden workflow construct: %s", forbidden)
		}
	}
	if !strings.Contains(lower, "permissions:") || !strings.Contains(lower, "contents: read") {
		return errors.New("workflow must declare least-privilege contents: read")
	}
	scanner := bufio.NewScanner(strings.NewReader(text))
	lineNo := 0
	uses := 0
	for scanner.Scan() {
		lineNo++
		line := strings.TrimSpace(scanner.Text())
		if !strings.HasPrefix(line, "uses:") && !strings.HasPrefix(line, "- uses:") {
			continue
		}
		uses++
		value := strings.TrimSpace(strings.TrimPrefix(strings.TrimPrefix(line, "-"), "uses:"))
		value = strings.TrimSpace(strings.TrimPrefix(value, "uses:"))
		fields := strings.Fields(value)
		if len(fields) == 0 {
			return fmt.Errorf("empty uses reference at line %d", lineNo)
		}
		value = fields[0]
		if strings.HasPrefix(value, "./") {
			continue
		}
		at := strings.LastIndex(value, "@")
		if at <= 0 || !fullSHA.MatchString(value[at+1:]) {
			return fmt.Errorf("external action is not pinned to a full commit SHA at line %d", lineNo)
		}
	}
	if err := scanner.Err(); err != nil {
		return err
	}
	if uses == 0 {
		return errors.New("workflow has no action references")
	}
	return nil
}
