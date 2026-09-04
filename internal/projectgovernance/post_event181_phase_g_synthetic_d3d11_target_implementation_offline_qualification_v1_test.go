package projectgovernance

import (
	"crypto/sha1"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"sort"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/phasegsyntheticd3d11target"
)

const (
	pgsdtiContract = "config/post-event181-phase-g-synthetic-d3d11-target-implementation-offline-qualification-v1-contract.json"
	pgsdtiDocument = "docs/PHASE_G_SYNTHETIC_D3D11_TARGET_IMPLEMENTATION_OFFLINE_QUALIFICATION.md"
	pgsdtiReceipt  = "config/post-event181-phase-g-synthetic-d3d11-trace-capability-proof-plan-v1-validation-receipt.json"
	pgsdtiSource   = "tools/phaseg-synthetic-d3d11-target/triangle.c"
	pgsdtiBuild    = "tools/phaseg-synthetic-d3d11-target/build.ps1"
	pgsdtiWorkflow = ".github/workflows/pr-post-event181-phase-g-synthetic-d3d11-target-implementation-offline-qualification-v1-fresh-provisioned-self-hosted-validation.yml"
	pgsdtiRouting  = "9be314aac6ea28d0cbc9f08370f5877072bfd8fc"
)

func TestPostEvent181PhaseGSyntheticD3D11TargetImplementationOfflineQualificationV1(t *testing.T) {
	_, currentFile, _, ok := runtime.Caller(0)
	if !ok {
		t.Fatal("unable to locate governance test")
	}
	root := filepath.Clean(filepath.Join(filepath.Dir(currentFile), "..", ".."))
	contract := pgsdtiJSON(t, pgsdtiRead(t, root, pgsdtiContract))

	pgsdtiWantString(t, contract, "schema_version", "modops.post-event181-phase-g-synthetic-d3d11-target-implementation-offline-qualification-contract.v1")
	pgsdtiWantString(t, contract, "scope", "DEVELOPMENT_ONLY_POST_EVENT181_PHASE_G_SYNTHETIC_D3D11_TARGET_IMPLEMENTATION_OFFLINE_QUALIFICATION_V1")
	pgsdtiWantString(t, contract, "status", "READY_FOR_COMPILE_ONLY_OFFLINE_QUALIFICATION")
	pgsdtiWantString(t, contract, "predecessor_receipt_head", "98079b236106f9b301dd85c027988df48a479c40")
	pgsdtiWantString(t, contract, "predecessor_receipt_path", pgsdtiReceipt)
	pgsdtiWantString(t, contract, "predecessor_receipt_git_blob_sha1", "b969214c0a33d16c3ea5c22679222d8d75838584")
	pgsdtiWantString(t, contract, "routing_head", pgsdtiRouting)
	pgsdtiWantString(t, contract, "current_effective_runtime_authority", "ALL_FALSE")
	pgsdtiWantString(t, contract, "next_required_evidence", "COMPILE_ONLY_OFFLINE_QUALIFICATION_VALIDATION_RECEIPT")
	for _, key := range []string{"development_only", "receipt_only_child_required", "receipt_head_revalidation_required"} {
		pgsdtiWantBool(t, contract, key, true)
	}
	for _, key := range []string{
		"consumes_event_identity",
		"active_policy_modified",
		"runtime_action_authorized",
		"target_execution_authorized",
		"synthetic_trace_authorized",
		"runtime_measurement_authorized",
		"process_termination_authorized",
		"event182_authorized",
		"event182_allocated",
		"game_or_mo2_access_authorized",
		"skse_launch_authorized",
		"mod_activation_authorized",
		"loot_load_order_apply_authorized",
		"formal_profile_write_authorized",
		"production_merge_authorized",
		"source_promotion_authorized",
		"cloud_automatic_invocation_authorized",
		"public_release_authorized",
	} {
		pgsdtiWantBool(t, contract, key, false)
	}

	receiptBytes := pgsdtiRead(t, root, pgsdtiReceipt)
	receiptSHA256 := sha256.Sum256(receiptBytes)
	pgsdtiWantString(t, contract, "predecessor_receipt_sha256", strings.ToUpper(hex.EncodeToString(receiptSHA256[:])))
	pgsdtiWantNumber(t, contract, "predecessor_receipt_bytes", len(receiptBytes))
	pgsdtiWantString(t, contract, "predecessor_receipt_git_blob_sha1", pgsdtiGitBlobSHA1(receiptBytes))

	receipt := pgsdtiJSON(t, receiptBytes)
	pgsdtiWantString(t, receipt, "schema_version", "modops.post-event181-phase-g-synthetic-d3d11-trace-capability-proof-plan-validation-receipt.v1")
	pgsdtiWantString(t, receipt, "decision_status", "READY_FOR_SYNTHETIC_TARGET_IMPLEMENTATION")
	pgsdtiWantString(t, receipt, "current_effective_runtime_authority", "ALL_FALSE")
	for _, key := range []string{
		"target_implemented",
		"target_executed",
		"runtime_capture_performed",
		"synthetic_trace_performed",
		"runtime_action_authorized",
		"synthetic_trace_authorized",
		"runtime_measurement_authorized",
		"event182_authorized",
		"event182_allocated",
		"production_merge_authorized",
		"source_promotion_authorized",
		"public_release_authorized",
	} {
		pgsdtiWantBool(t, receipt, key, false)
	}

	prior, ok := contract["prior_decision"].(map[string]any)
	if !ok {
		t.Fatal("prior decision missing")
	}
	pgsdtiWantString(t, prior, "status", "READY_FOR_SYNTHETIC_TARGET_IMPLEMENTATION")
	pgsdtiWantString(t, prior, "plan_receipt_revalidation_all_required_jobs", "PASS")
	pgsdtiWantNumber(t, prior, "plan_receipt_revalidation_run_id", 33771134638)
	for _, key := range []string{"plan_receipt_independently_revalidated", "ready_for_target_implementation", "ready_for_compile_only_offline_qualification"} {
		pgsdtiWantBool(t, prior, key, true)
	}
	pgsdtiWantBool(t, prior, "ready_for_synthetic_trace_execution_authorization", false)

	target, ok := contract["target"].(map[string]any)
	if !ok {
		t.Fatal("target contract missing")
	}
	pgsdtiWantString(t, target, "kind", "PURPOSE_BUILT_BENIGN_D3D11_TRIANGLE")
	pgsdtiWantString(t, target, "source_path", pgsdtiSource)
	pgsdtiWantString(t, target, "build_script_path", pgsdtiBuild)
	pgsdtiWantString(t, target, "toolchain_identity", "UCRT64_GCC_16_2_0")
	pgsdtiWantString(t, target, "compiler_version", "16.2.0")
	pgsdtiWantString(t, target, "compiler_target", "x86_64-w64-mingw32")
	pgsdtiWantBool(t, target, "source_implemented", true)
	pgsdtiWantBool(t, target, "target_executed", false)
	pgsdtiWantNumber(t, target, "max_rendered_frames", 300)
	pgsdtiWantNumber(t, target, "max_runtime_milliseconds", 15000)
	for _, key := range []string{"external_assets_required", "network_required", "administrator_required", "persistent_configuration_required", "skyrim_or_mo2_required", "skse_required", "mod_profile_required", "production_load_order_required"} {
		pgsdtiWantBool(t, target, key, false)
	}

	offline, ok := contract["offline_qualification"].(map[string]any)
	if !ok {
		t.Fatal("offline qualification contract missing")
	}
	for _, key := range []string{
		"compile_and_link_required",
		"two_fresh_output_directories_required",
		"byte_identical_binaries_required",
		"source_sha256_required",
		"build_script_sha256_required",
		"binary_sha256_required",
		"pe_coff_timestamp_zero_required",
		"warnings_as_errors_required",
		"target_launch_prohibited",
		"trace_launch_prohibited",
		"runtime_capture_prohibited",
		"nsight_invocation_prohibited",
		"output_excluded_from_repository",
		"repository_cleanliness_required",
	} {
		pgsdtiWantBool(t, offline, key, true)
	}
	pgsdtiWantBool(t, offline, "qualification_performed_by_this_commit", false)

	requiredImports := pgsdtiStringSlice(t, offline, "required_imports")
	wantImports := []string{"d3d11.dll", "d3dcompiler_47.dll", "dxgi.dll", "kernel32.dll", "user32.dll"}
	sort.Strings(requiredImports)
	sort.Strings(wantImports)
	if strings.Join(requiredImports, "\n") != strings.Join(wantImports, "\n") {
		t.Fatalf("required imports drifted: %v", requiredImports)
	}

	validation, ok := contract["validation_requirements"].(map[string]any)
	if !ok || len(validation) != 30 {
		t.Fatalf("validation requirements malformed: %v", contract["validation_requirements"])
	}
	for key, raw := range validation {
		required, ok := raw.(bool)
		if !ok || !required {
			t.Fatalf("validation requirement disabled: %s=%v", key, raw)
		}
	}

	plan := phasegsyntheticd3d11target.Build()
	if err := phasegsyntheticd3d11target.Validate(plan); err != nil {
		t.Fatalf("reviewed target plan rejected: %v", err)
	}
	if !plan.Target.SourceImplemented || plan.Target.TargetExecuted ||
		plan.Authority.CurrentEffectiveRuntimeAuthority != "ALL_FALSE" ||
		plan.Authority.TargetExecutionAuthorized || plan.Authority.SyntheticTraceAuthorized ||
		plan.Authority.RuntimeMeasurementAuthorized || plan.Authority.ProcessTerminationAuthorized ||
		plan.Authority.Event182Authorized {
		t.Fatal("reviewed target plan evidence or authority boundary drifted")
	}

	expectedPaths := []string{
		"cmd/modops-phase-g-synthetic-d3d11-target-qualification/main.go",
		pgsdtiContract,
		pgsdtiDocument,
		"internal/phasegsyntheticd3d11target/qualification.go",
		"internal/phasegsyntheticd3d11target/qualification_test.go",
		"internal/projectgovernance/post_event181_phase_g_synthetic_d3d11_target_implementation_offline_qualification_v1_test.go",
		pgsdtiBuild,
		pgsdtiSource,
	}
	actualPaths := pgsdtiStringSlice(t, contract, "implementation_paths")
	sort.Strings(expectedPaths)
	sort.Strings(actualPaths)
	if strings.Join(expectedPaths, "\n") != strings.Join(actualPaths, "\n") {
		t.Fatalf("implementation path set drifted: %v", actualPaths)
	}

	source := string(pgsdtiRead(t, root, pgsdtiSource))
	for _, marker := range []string{
		"CreateDXGIFactory1",
		"D3D11CreateDeviceAndSwapChain",
		"D3DCompile",
		"ID3D11DeviceContext_Draw",
		"kMaxRenderedFrames = 300U",
		"kMaxRuntimeMilliseconds = 15000ULL",
		"phaseg_embedded_vertex_shader",
		"phaseg_embedded_pixel_shader",
	} {
		if !strings.Contains(source, marker) {
			t.Fatalf("target source missing marker %q", marker)
		}
	}
	for _, prohibited := range []string{"CreateProcess", "ShellExecute", "WinHttp", "InternetOpen", "WSAStartup", "RegSetValue", "URLDownloadToFile", "system("} {
		if strings.Contains(source, prohibited) {
			t.Fatalf("target source contains prohibited capability %q", prohibited)
		}
	}

	build := string(pgsdtiRead(t, root, pgsdtiBuild))
	for _, marker := range []string{
		"UCRT64_GCC_16_2_0",
		"-dumpfullversion",
		"-dumpmachine",
		"-Wl,--no-insert-timestamp",
		"Output directory must be fresh and empty",
		"target_executed = $false",
		"trace_invoked = $false",
		"runtime_capture_performed = $false",
		"Get-FileHash -Algorithm SHA256",
		"ToolchainRoot",
		"BLOCKED_SERVICE_VISIBLE_TOOLCHAIN_ROOT_REQUIRED",
	} {
		if !strings.Contains(build, marker) {
			t.Fatalf("build script missing marker %q", marker)
		}
	}
	for _, prohibited := range []string{"Start-Process", "Invoke-Item", "Invoke-Expression", "nsys", "nvidia-smi dmon", "Get-ChildItem -LiteralPath $usersRoot", "Get-PSDrive -PSProvider FileSystem", "PHASEG_UCRT64_GCC"} {
		if strings.Contains(build, prohibited) {
			t.Fatalf("build script contains prohibited execution marker %q", prohibited)
		}
	}

	documentation := string(pgsdtiRead(t, root, pgsdtiDocument))
	for _, marker := range []string{
		"does not execute the target",
		"does not invoke NVIDIA Nsight Systems",
		"purpose-built benign D3D11 triangle target",
		"byte-identical executables",
		"Current effective runtime authority remains all false.",
		"direct receipt-only non-self-validating child",
		"scripts/check_public_privacy.py",
	} {
		if !strings.Contains(documentation, marker) {
			t.Fatalf("public-safe documentation missing marker %q", marker)
		}
	}
	patternPart1 := "begin [a-z ]*private " + "key"
	patternPart2 := "api[_-]?" + `key\s*[:=]`
	patternPart3 := "pass" + `word\s*[:=]`
	patternPart4 := "to" + `ken\s*[:=]`
	patternPart5 := "service" + "profiles"
	patternPart6 := "network" + "service"
	patternPart7 := "/ho" + "me/"
	patternPart8 := "/us" + "ers/"
	patternPart9 := "github" + `\.com/`
	patternPart10 := `[a-z]:` + `\\`
	privatePattern := regexp.MustCompile(
		`(?i)(` +
			patternPart10 + `|` + patternPart7 + `|` + patternPart8 + `|` + patternPart9 + `|` +
			patternPart5 + `|` + patternPart6 + `|` + patternPart1 + `|` + patternPart2 + `|` +
			patternPart3 + `|` + patternPart4 + `)`,
	)
	if privatePattern.MatchString(documentation) {
		t.Fatal("public-safe documentation contains a prohibited path, account, hosting, or secret pattern")
	}

	workflow := string(pgsdtiRead(t, root, pgsdtiWorkflow))
	for _, marker := range []string{
		"Service Toolchain Validation",
		"upload: never",
		"upload-database: false",
		"ram: 4096",
		"threads: 1",
		"RUNTIME_SENSITIVE_PROCESS_OBSERVATION_MODE=READ_ONLY",
		"PROCESS_TERMINATION_PERFORMED=false",
		"PROCESS_TERMINATION_AUTHORIZED=false",
		"TARGET_EXECUTION_AUTHORIZED=false",
		"SYNTHETIC_TRACE_AUTHORIZED=false",
		"EVENT182_AUTHORIZED=false",
		"WINDOWS_RACE_CGO_ENABLED=1",
		"WINDOWS_RACE_TOOLCHAIN=UCRT64_GCC_16_2_0",
		"Resolve-PhaseGServiceToolchainRoot",
		"BLOCKED_SERVICE_VISIBLE_TOOLCHAIN_ROOT_REQUIRED",
		"ToolchainRoot",
		"go test -race -count=1 ./...",
		"ROUTING_SHA: ${{ github.event.pull_request.base.sha }}",
	} {
		if !strings.Contains(workflow, marker) {
			t.Fatalf("validation workflow missing marker %q", marker)
		}
	}
	for _, prohibited := range []string{"Stop-Process", "taskkill", "TerminateProcess", "CloseMainWindow"} {
		if strings.Contains(workflow, prohibited) {
			t.Fatalf("validation workflow contains process-control marker %q", prohibited)
		}
	}

	publicBoundary, ok := contract["public_release_boundary"].(map[string]any)
	if !ok {
		t.Fatal("public release boundary missing")
	}
	for _, key := range []string{"clean_export_without_inherited_git_history_required_before_future_public_snapshot", "private_evidence_directory_excluded_from_public_snapshot", "privacy_or_secret_finding_fails_closed"} {
		pgsdtiWantBool(t, publicBoundary, key, true)
	}
	for _, key := range []string{"development_commit_identity_allowed_in_public_facing_output", "development_repository_identity_allowed_in_public_facing_output", "local_absolute_path_allowed_in_public_facing_output", "installation_identity_allowed_in_public_facing_output", "public_snapshot_authorized", "workflow_job_check_artifact_identity_allowed_in_public_facing_output"} {
		pgsdtiWantBool(t, publicBoundary, key, false)
	}
	pgsdtiWantString(t, publicBoundary, "required_privacy_check", "scripts/check_public_privacy.py")

	if _, err := os.Stat(filepath.Join(root, "phaseg-synthetic-d3d11-triangle.exe")); !os.IsNotExist(err) {
		t.Fatal("compiled target must not be present in the repository root")
	}
}

func pgsdtiRead(t *testing.T, root, path string) []byte {
	t.Helper()
	data, err := os.ReadFile(filepath.Join(root, filepath.FromSlash(path)))
	if err != nil {
		t.Fatalf("read %s: %v", path, err)
	}
	return data
}

func pgsdtiJSON(t *testing.T, data []byte) map[string]any {
	t.Helper()
	var value map[string]any
	if err := json.Unmarshal(data, &value); err != nil {
		t.Fatal(err)
	}
	return value
}

func pgsdtiStringSlice(t *testing.T, value map[string]any, key string) []string {
	t.Helper()
	raw, ok := value[key].([]any)
	if !ok {
		t.Fatalf("%s has invalid shape: %T", key, value[key])
	}
	result := make([]string, 0, len(raw))
	for _, item := range raw {
		text, ok := item.(string)
		if !ok {
			t.Fatalf("%s contains non-string item: %T", key, item)
		}
		result = append(result, text)
	}
	return result
}

func pgsdtiWantString(t *testing.T, value map[string]any, key, want string) {
	t.Helper()
	got, ok := value[key].(string)
	if !ok || got != want {
		t.Fatalf("%s = %v, want %q", key, value[key], want)
	}
}

func pgsdtiWantBool(t *testing.T, value map[string]any, key string, want bool) {
	t.Helper()
	got, ok := value[key].(bool)
	if !ok || got != want {
		t.Fatalf("%s = %v, want %t", key, value[key], want)
	}
}

func pgsdtiWantNumber(t *testing.T, value map[string]any, key string, want int) {
	t.Helper()
	got, ok := value[key].(float64)
	if !ok || got != float64(want) {
		t.Fatalf("%s = %v, want %d", key, value[key], want)
	}
}

func pgsdtiGitBlobSHA1(data []byte) string {
	prefix := []byte(fmt.Sprintf("blob %d\x00", len(data)))
	hash := sha1.New()
	_, _ = hash.Write(prefix)
	_, _ = hash.Write(data)
	return hex.EncodeToString(hash.Sum(nil))
}
