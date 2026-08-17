package supervisor

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

func TestRunStepRejectsSymlinkedWorkingDirectory(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("creating symlinks may require Windows developer mode")
	}
	root := t.TempDir()
	exe := writeScript(t, root, "ok.sh", "#!/bin/sh\necho OK\n")
	realWD := filepath.Join(root, "real-wd")
	mustMkdir(t, realWD)
	linkWD := filepath.Join(root, "link-wd")
	if err := os.Symlink(realWD, linkWD); err != nil {
		t.Fatal(err)
	}
	step := ResolvedStep{Step: Step{ID: "symlink-wd", AccessMode: AccessSandboxed, TimeoutSeconds: 5, ExpectedExitCodes: []int{0}}, ResolvedExecutable: exe, ResolvedWorkingDirectory: linkWD}
	step.ExpectedExecutableSHA = fileHash(exe)
	result := RunStep(step, "test", filepath.Join(root, "evidence"), 1024*1024)
	if result.Passed || !result.HardFailure {
		t.Fatalf("symlinked working directory was not rejected: %+v", result)
	}
	if !strings.Contains(strings.Join(result.Problems, "\n"), "revalidation") {
		t.Fatalf("unexpected problems: %v", result.Problems)
	}
}

func TestRunStepDetectsExecutableSelfModification(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("fixture uses POSIX shell")
	}
	root := t.TempDir()
	exe := filepath.Join(root, "mutate.sh")
	content := "#!/bin/sh\necho '# changed' >> \"$0\"\necho OK\n"
	mustWrite(t, exe, []byte(content), 0o700)
	step := ResolvedStep{Step: Step{ID: "self-modify", AccessMode: AccessPackageReadOnly, TimeoutSeconds: 5, ExpectedExitCodes: []int{0}, RequiredMarkers: []string{"OK"}}, ResolvedExecutable: exe, ResolvedWorkingDirectory: root}
	step.ExpectedExecutableSHA = fileHash(exe)
	result := RunStep(step, "test", filepath.Join(root, "evidence"), 1024*1024)
	if result.Passed || !result.HardFailure || result.ExecutableUnchanged {
		t.Fatalf("self-modifying executable was not rejected: %+v", result)
	}
	if !strings.Contains(strings.Join(result.Problems, "\n"), "executable changed during execution") {
		t.Fatalf("unexpected problems: %v", result.Problems)
	}
}
