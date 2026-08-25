package modlistplanner

import (
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"sort"
	"strings"
	"testing"
)

const event141ValidationWorkflow = "event141-adaptive-5000-lifecycle.yml"

func TestEvent141RejectsUnboundAutomationSurfaces(t *testing.T) {
	root := event141RepositoryRoot(t)

	workflowDir := filepath.Join(root, ".github", "workflows")
	workflowEntries, err := os.ReadDir(workflowDir)
	if err != nil {
		t.Fatal(err)
	}
	unexpected := make([]string, 0)
	for _, entry := range workflowEntries {
		if entry.IsDir() {
			continue
		}
		name := strings.ToLower(entry.Name())
		if !strings.HasPrefix(name, "event141-") || (!strings.HasSuffix(name, ".yml") && !strings.HasSuffix(name, ".yaml")) {
			continue
		}
		if name != event141ValidationWorkflow {
			unexpected = append(unexpected, filepath.ToSlash(filepath.Join(".github", "workflows", entry.Name())))
		}
	}

	scriptDir := filepath.Join(root, "scripts")
	if scriptEntries, err := os.ReadDir(scriptDir); err == nil {
		for _, entry := range scriptEntries {
			if entry.IsDir() || !strings.HasPrefix(strings.ToLower(entry.Name()), "event141-") {
				continue
			}
			unexpected = append(unexpected, filepath.ToSlash(filepath.Join("scripts", entry.Name())))
		}
	} else if !os.IsNotExist(err) {
		t.Fatal(err)
	}

	if len(unexpected) != 0 {
		sort.Strings(unexpected)
		t.Fatalf("unbound Event141 automation surfaces are forbidden: %s", strings.Join(unexpected, ", "))
	}
}

func TestEvent141ValidationWorkflowCannotModifyRepository(t *testing.T) {
	root := event141RepositoryRoot(t)
	path := filepath.Join(root, ".github", "workflows", event141ValidationWorkflow)
	contentBytes, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	content := strings.ToLower(strings.ReplaceAll(string(contentBytes), "\r\n", "\n"))

	if !strings.Contains(content, "permissions:\n  contents: read") {
		t.Fatal("Event141 validation workflow must retain explicit contents: read permission")
	}
	for _, forbidden := range []string{
		"contents: write",
		"permissions: write-all",
		"persist-credentials: true",
		"git commit",
		"git push",
	} {
		if strings.Contains(content, forbidden) {
			t.Fatalf("Event141 validation workflow contains repository-mutation surface %q", forbidden)
		}
	}
}

func event141RepositoryRoot(t *testing.T) string {
	t.Helper()
	_, filename, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("cannot resolve Event141 repository-surface test location")
	}
	root := filepath.Clean(filepath.Join(filepath.Dir(filename), "..", ".."))
	if info, err := os.Stat(filepath.Join(root, "go.mod")); err != nil || info.IsDir() {
		t.Fatalf("cannot resolve repository root from %q: %v", filename, err)
	}
	return root
}

func Example_event141RepositorySurfaceBoundary() {
	fmt.Println("one read-only Event141 workflow; zero Event141 mutation scripts")
	// Output: one read-only Event141 workflow; zero Event141 mutation scripts
}
