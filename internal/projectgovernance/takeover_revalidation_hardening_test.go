package projectgovernance

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestDXGIEnumerationFailsClosedOnUnexpectedHRESULT(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	path := filepath.Join(root, ".github", "workflows", "pr-post-event181-phase-g-synthetic-d3d11-dxgi-adapter-identity-admission-v1-validation.yml")
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	text := string(data)
	if strings.Contains(text, "if(hr!=0)break") {
		t.Fatal("DXGI enumeration still treats every nonzero HRESULT as end-of-list")
	}
	for _, marker := range []string{
		"if(hr==unchecked((int)0x887A0002))break",
		"if(hr<0)Marshal.ThrowExceptionForHR(hr)",
		"Unexpected EnumAdapters1 status",
	} {
		if !strings.Contains(text, marker) {
			t.Fatalf("DXGI fail-closed marker missing: %s", marker)
		}
	}
}

func TestTakeoverPipelineResolvesOneApplicationWhenPATHHasMultipleMatches(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	data, err := os.ReadFile(filepath.Join(root, "Run-TakeoverPipeline.ps1"))
	if err != nil {
		t.Fatal(err)
	}
	text := string(data)
	for _, marker := range []string{
		"$commands = @(Get-Command go",
		"$pythonCommands = @(Get-Command python",
		"$ghCommands = @(Get-Command gh",
		"$commands[0].Source",
		"$pythonCommands[0].Source",
		"$ghCommands[0].Source",
		"duplicate or case-folded duplicate JSON key",
	} {
		if !strings.Contains(text, marker) {
			t.Fatalf("single-application or strict-JSON marker missing: %s", marker)
		}
	}
	for _, prohibited := range []string{
		"& $python.Source",
		"& $gh.Source",
	} {
		if strings.Contains(text, prohibited) {
			t.Fatalf("ambiguous application invocation remains: %s", prohibited)
		}
	}
}

func TestTakeoverPipelineCannotInvokeRuntimeProbeOrBuildTarget(t *testing.T) {
	root := filepath.Clean(filepath.Join("..", ".."))
	data, err := os.ReadFile(filepath.Join(root, "Run-TakeoverPipeline.ps1"))
	if err != nil {
		t.Fatal(err)
	}
	text := string(data)
	for _, prohibited := range []string{
		"phase_g_dx11_argument_acceptance_probe_v1.ps1",
		"phaseg-synthetic-d3d11-target\\build.ps1",
		"PIPELINE EXECUTION COMPLETED SUCCESSFULLY",
		"D:\\actions-runner",
		"C:\\ProgramData\\Skyrim-ModOps\\toolchains",
	} {
		if strings.Contains(text, prohibited) {
			t.Fatalf("takeover pipeline contains prohibited automatic action or machine path: %s", prohibited)
		}
	}
	for _, required := range []string{
		"CURRENT_EFFECTIVE_RUNTIME_AUTHORITY=ALL_FALSE",
		"TARGET_OR_TRACE_EXECUTED=false",
		"RECEIPT_HEAD_INDEPENDENT_REVALIDATION=PASS",
		"FINAL_ACCEPTANCE=FAIL_BLOCKED_BY_MACHINE_AUTHORITY",
	} {
		if !strings.Contains(text, required) {
			t.Fatalf("takeover pipeline fail-closed marker missing: %s", required)
		}
	}
}
