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
	ci, err := os.ReadFile(filepath.Join(root, ".github", "workflows", "ci.yml"))
	if err != nil {
		return err
	}
	codeql, err := os.ReadFile(filepath.Join(root, ".github", "workflows", "codeql.yml"))
	if err != nil {
		return err
	}
	reproducible, err := os.ReadFile(filepath.Join(root, ".github", "workflows", "reproducible-build.yml"))
	if err != nil {
		return err
	}
	for name, text := range map[string]string{"ci.yml": string(ci), "codeql.yml": string(codeql), "reproducible-build.yml": string(reproducible)} {
		for _, trigger := range []string{"push", "pull_request", "workflow_dispatch"} {
			if !workflowHasTrigger(text, trigger) {
				return fmt.Errorf("%s does not declare the %s trigger", name, trigger)
			}
		}
		if !workflowHasActiveLine(text, `branches: ["main", "develop", "develop/**", "release/**", "routing/**", "validation/**"]`) {
			return fmt.Errorf("%s does not cover development routing push branches", name)
		}
	}
	if !workflowRunsPowerShellContract(string(ci)) {
		return errors.New("ci.yml does not execute the DEV5 Windows PowerShell compatibility contract")
	}
	dependabot := filepath.Join(root, ".github", "dependabot.yml")
	if info, err := os.Stat(dependabot); err != nil || !info.Mode().IsRegular() {
		return errors.New(".github/dependabot.yml is missing or not a regular file")
	}
	return nil
}

func workflowHasActiveLine(text, expected string) bool {
	scanner := bufio.NewScanner(strings.NewReader(text))
	for scanner.Scan() {
		line := strings.TrimSpace(scanner.Text())
		if strings.HasPrefix(line, "#") {
			continue
		}
		if line == expected {
			return true
		}
	}
	return false
}

func workflowHasTrigger(text, trigger string) bool {
	scanner := bufio.NewScanner(strings.NewReader(text))
	inOn := false
	for scanner.Scan() {
		raw := strings.TrimRight(scanner.Text(), " \t\r")
		trimmed := strings.TrimSpace(raw)
		if trimmed == "" || strings.HasPrefix(trimmed, "#") {
			continue
		}
		indent := len(raw) - len(strings.TrimLeft(raw, " \t"))
		if indent == 0 {
			inOn = trimmed == "on:"
			continue
		}
		if inOn && indent == 2 && trimmed == trigger+":" {
			return true
		}
	}
	return false
}

func workflowRunsPowerShellContract(text string) bool {
	scanner := bufio.NewScanner(strings.NewReader(text))
	for scanner.Scan() {
		line := strings.TrimSpace(scanner.Text())
		if strings.HasPrefix(line, "#") || !strings.Contains(line, `Test-PowerShell-Compatibility-DEV5.ps1`) {
			continue
		}
		if !strings.HasPrefix(line, "run:") {
			continue
		}
		command := strings.TrimSpace(strings.TrimPrefix(line, "run:"))
		lowerCommand := strings.ToLower(strings.Trim(command, "'\""))
		if strings.Contains(command, `& .\scripts\Test-PowerShell-Compatibility-DEV5.ps1`) ||
			(strings.HasPrefix(lowerCommand, "powershell ") && strings.Contains(lowerCommand, "test-powershell-compatibility-dev5.ps1")) {
			return true
		}
	}
	return false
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
