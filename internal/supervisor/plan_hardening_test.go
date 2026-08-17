package supervisor

import (
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/hashx"
)

func TestResolvePlanInjectsImplicitPackageProtection(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("fixture uses POSIX shell")
	}
	root := t.TempDir()
	packageRoot := filepath.Join(root, "package")
	mustMkdir(t, packageRoot)
	protected := filepath.Join(packageRoot, "protected.txt")
	mustWrite(t, protected, []byte("stable"), 0o600)
	executor := writeScript(t, packageRoot, "executor.sh", "#!/bin/sh\necho EXECUTOR_OK\necho TEST_OK\n")
	plan := basePlan(executor, executor, protected)
	planPath := filepath.Join(packageRoot, "plan.json")
	mustJSON(t, planPath, plan)
	policy, err := LoadPolicy(writePolicy(t, packageRoot))
	if err != nil {
		t.Fatal(err)
	}
	resolved, err := ResolvePlan(planPath, packageRoot, filepath.Join(root, "sandbox"), plan, policy)
	if err != nil {
		t.Fatal(err)
	}
	found := false
	for _, target := range resolved.Resolved.Protected {
		if target.ID == "__package_root__" && target.Kind == "TREE" && samePath(target.ResolvedPath, packageRoot) {
			found = true
		}
	}
	if !found {
		t.Fatalf("implicit package protection missing: %+v", resolved.Resolved.Protected)
	}
}

func TestResolvePlanDoesNotDuplicateExplicitPackageProtection(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("fixture uses POSIX shell")
	}
	root := t.TempDir()
	packageRoot := filepath.Join(root, "package")
	mustMkdir(t, packageRoot)
	executor := writeScript(t, packageRoot, "executor.sh", "#!/bin/sh\necho EXECUTOR_OK\necho TEST_OK\n")
	plan := basePlan(executor, executor, filepath.Join(packageRoot, "executor.sh"))
	plan.Protected = []ProtectedTarget{{ID: "package", Path: packageRoot, Kind: "TREE", Required: true, MaxFiles: 1000, MaxBytes: 16 * 1024 * 1024}}
	planPath := filepath.Join(packageRoot, "plan.json")
	mustJSON(t, planPath, plan)
	policy, err := LoadPolicy(writePolicy(t, packageRoot))
	if err != nil {
		t.Fatal(err)
	}
	resolved, err := ResolvePlan(planPath, packageRoot, filepath.Join(root, "sandbox"), plan, policy)
	if err != nil {
		t.Fatal(err)
	}
	count := 0
	for _, target := range resolved.Resolved.Protected {
		if samePath(target.ResolvedPath, packageRoot) && target.Kind == "TREE" {
			count++
		}
	}
	if count != 1 {
		t.Fatalf("package protection duplicated: %d", count)
	}
}

func TestResolvePlanRejectsSymlinkedSandboxFinalComponent(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("creating symlinks may require Windows developer mode")
	}
	root := t.TempDir()
	packageRoot := filepath.Join(root, "package")
	mustMkdir(t, packageRoot)
	protected := filepath.Join(packageRoot, "protected.txt")
	mustWrite(t, protected, []byte("stable"), 0o600)
	executor := writeScript(t, packageRoot, "executor.sh", "#!/bin/sh\necho EXECUTOR_OK\necho TEST_OK\n")
	plan := basePlan(executor, executor, protected)
	planPath := filepath.Join(packageRoot, "plan.json")
	mustJSON(t, planPath, plan)
	policy, err := LoadPolicy(writePolicy(t, packageRoot))
	if err != nil {
		t.Fatal(err)
	}
	realSandbox := filepath.Join(root, "real-sandbox")
	mustMkdir(t, realSandbox)
	linkSandbox := filepath.Join(root, "sandbox-link")
	if err := os.Symlink(realSandbox, linkSandbox); err != nil {
		t.Fatal(err)
	}
	if _, err := ResolvePlan(planPath, packageRoot, linkSandbox, plan, policy); err == nil {
		t.Fatal("expected symlinked sandbox final-component rejection")
	}
}

func TestResolvePlanRejectsCredentialEnvironmentVariable(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("fixture uses POSIX shell")
	}
	root := t.TempDir()
	packageRoot := filepath.Join(root, "package")
	mustMkdir(t, packageRoot)
	protected := filepath.Join(packageRoot, "protected.txt")
	mustWrite(t, protected, []byte("stable"), 0o600)
	executor := writeScript(t, packageRoot, "executor.sh", "#!/bin/sh\necho EXECUTOR_OK\necho TEST_OK\n")
	plan := basePlan(executor, executor, protected)
	plan.Executor.Environment = map[string]string{"OPENAI_API_KEY": "prohibited"}
	planPath := filepath.Join(root, "plan.json")
	mustJSON(t, planPath, plan)
	policy, err := LoadPolicy(writePolicy(t, root))
	if err != nil {
		t.Fatal(err)
	}
	_, err = ResolvePlan(planPath, packageRoot, filepath.Join(root, "sandbox"), plan, policy)
	if err == nil || !strings.Contains(err.Error(), "credential-bearing environment variable") {
		t.Fatalf("expected credential environment rejection, got %v", err)
	}
}

func TestPackageReadOnlyStepCannotCreateMissingWorkingDirectory(t *testing.T) {
	root := t.TempDir()
	packageRoot := filepath.Join(root, "package")
	sandboxRoot := filepath.Join(root, "sandbox")
	if err := os.MkdirAll(packageRoot, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(sandboxRoot, 0o755); err != nil {
		t.Fatal(err)
	}
	exe := filepath.Join(packageRoot, "tool.exe")
	if err := os.WriteFile(exe, []byte("test tool"), 0o755); err != nil {
		t.Fatal(err)
	}
	hash, err := hashx.File(exe)
	if err != nil {
		t.Fatal(err)
	}
	missing := filepath.Join(packageRoot, "must-not-be-created")
	step := Step{
		ID: "readonly-missing-working-directory", AccessMode: AccessPackageReadOnly,
		Executable: exe, ExpectedExecutableSHA: hash, WorkingDirectory: missing,
		TimeoutSeconds: 5, ExpectedExitCodes: []int{0},
	}
	policy, err := LoadPolicy(writePolicy(t, root))
	if err != nil {
		t.Fatal(err)
	}
	_, err = resolveStep(step, "executor", map[string]string{}, packageRoot, sandboxRoot, policy)
	if err == nil || !strings.Contains(err.Error(), "PACKAGE_READ_ONLY working directory") {
		t.Fatalf("expected missing read-only working directory rejection, got %v", err)
	}
	if _, statErr := os.Stat(missing); !os.IsNotExist(statErr) {
		t.Fatalf("read-only plan validation created the missing working directory: %v", statErr)
	}
}

func TestResolveVariablesSupportsDeterministicForwardReferences(t *testing.T) {
	got, err := resolveVariables(map[string]string{
		"B": "${A}/b",
		"A": "${PACKAGE_ROOT}/a",
	}, map[string]string{"PACKAGE_ROOT": "/pkg", "PLAN_DIR": "/plan", "SANDBOX_ROOT": "/sandbox"})
	if err != nil {
		t.Fatal(err)
	}
	if got["B"] != "/pkg/a/b" {
		t.Fatalf("forward reference was not resolved: %+v", got)
	}
}

func TestResolveVariablesRejectsCycleAndReservedOverride(t *testing.T) {
	base := map[string]string{"PACKAGE_ROOT": "/pkg", "PLAN_DIR": "/plan", "SANDBOX_ROOT": "/sandbox"}
	if _, err := resolveVariables(map[string]string{"A": "${B}", "B": "${A}"}, base); err == nil {
		t.Fatal("cyclic variables were accepted")
	}
	if _, err := resolveVariables(map[string]string{"PACKAGE_ROOT": "/evil"}, base); err == nil {
		t.Fatal("reserved variable override was accepted")
	}
	if _, err := resolveVariables(map[string]string{"A": "${MISSING}"}, base); err == nil {
		t.Fatal("undefined variable was accepted")
	}
}

func TestResolveStepRejectsCaseCollidingAndUnresolvedEnvironment(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("fixture uses POSIX executable")
	}
	root := t.TempDir()
	pkg := filepath.Join(root, "pkg")
	sandbox := filepath.Join(root, "sandbox")
	mustMkdir(t, pkg)
	mustMkdir(t, sandbox)
	exe := writeScript(t, pkg, "ok.sh", "#!/bin/sh\nexit 0\n")
	base := Step{ID: "s", AccessMode: AccessPackageReadOnly, Executable: exe, ExpectedExecutableSHA: mustHash(t, exe), WorkingDirectory: pkg, TimeoutSeconds: 10, ExpectedExitCodes: []int{0}}
	policy := hardenedTestPolicy()
	base.Environment = map[string]string{"MODOPS_VALUE": "a", "modops_value": "b"}
	if _, err := resolveStep(base, "step", map[string]string{}, pkg, sandbox, policy); err == nil || !strings.Contains(err.Error(), "case-colliding") {
		t.Fatalf("case-colliding environment was accepted: %v", err)
	}
	base.Environment = map[string]string{"MODOPS_VALUE": "${MISSING}"}
	if _, err := resolveStep(base, "step", map[string]string{}, pkg, sandbox, policy); err == nil || !strings.Contains(err.Error(), "unresolved") {
		t.Fatalf("unresolved environment was accepted: %v", err)
	}
	base.Environment = nil
	base.Arguments = []string{"${MISSING}"}
	if _, err := resolveStep(base, "step", map[string]string{}, pkg, sandbox, policy); err == nil || !strings.Contains(err.Error(), "unresolved") {
		t.Fatalf("unresolved argument was accepted: %v", err)
	}
}

func TestResolveStepRejectsEnvironmentOutsideExplicitAllowlist(t *testing.T) {
	if runtime.GOOS == "windows" {
		t.Skip("fixture uses POSIX executable")
	}
	root := t.TempDir()
	pkg := filepath.Join(root, "pkg")
	sandbox := filepath.Join(root, "sandbox")
	mustMkdir(t, pkg)
	mustMkdir(t, sandbox)
	exe := writeScript(t, pkg, "ok.sh", "#!/bin/sh\nexit 0\n")
	step := Step{ID: "s", AccessMode: AccessPackageReadOnly, Executable: exe, ExpectedExecutableSHA: mustHash(t, exe), WorkingDirectory: pkg, TimeoutSeconds: 10, ExpectedExitCodes: []int{0}, Environment: map[string]string{"PATH": "/evil"}}
	if _, err := resolveStep(step, "step", map[string]string{}, pkg, sandbox, hardenedTestPolicy()); err == nil || !strings.Contains(err.Error(), "outside the explicit allowlist") {
		t.Fatalf("PATH override was accepted: %v", err)
	}
	step.Environment = map[string]string{"MODOPS_SAFE": "1"}
	if _, err := resolveStep(step, "step", map[string]string{}, pkg, sandbox, hardenedTestPolicy()); err != nil {
		t.Fatalf("MODOPS_ environment was rejected: %v", err)
	}
}
