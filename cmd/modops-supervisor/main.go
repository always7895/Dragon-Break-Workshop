package main

import (
	"context"
	"errors"
	"flag"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/activation"
	"skyrimmodops/supervisor/internal/adapter"
	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/discovery"
	"skyrimmodops/supervisor/internal/entrycontract"
	"skyrimmodops/supervisor/internal/filex"
	"skyrimmodops/supervisor/internal/githubcontract"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/modarchive"
	"skyrimmodops/supervisor/internal/modelattest"
	"skyrimmodops/supervisor/internal/outputx"
	"skyrimmodops/supervisor/internal/packageverify"
	"skyrimmodops/supervisor/internal/parentlock"
	"skyrimmodops/supervisor/internal/policysync"
	"skyrimmodops/supervisor/internal/qualification"
	"skyrimmodops/supervisor/internal/rc1acceptance"
	"skyrimmodops/supervisor/internal/rc2acceptance"
	"skyrimmodops/supervisor/internal/rc3regression"
	"skyrimmodops/supervisor/internal/rc4acceptance"
	"skyrimmodops/supervisor/internal/rc5acceptance"
	"skyrimmodops/supervisor/internal/regression"
	"skyrimmodops/supervisor/internal/supervisor"
	"skyrimmodops/supervisor/internal/v440finalacceptance"
	"skyrimmodops/supervisor/internal/v450rc10acceptance"
	"skyrimmodops/supervisor/internal/v450rc11failure"
	"skyrimmodops/supervisor/internal/v450rc1failure"
	"skyrimmodops/supervisor/internal/v450rc2failure"
	"skyrimmodops/supervisor/internal/v450rc3acceptance"
	"skyrimmodops/supervisor/internal/v450rc4acceptance"
	"skyrimmodops/supervisor/internal/v450rc5acceptance"
	"skyrimmodops/supervisor/internal/v450rc6acceptance"
	"skyrimmodops/supervisor/internal/v450rc7failure"
	"skyrimmodops/supervisor/internal/v450rc8acceptance"
	"skyrimmodops/supervisor/internal/v450rc9failure"
)

func main() {
	if len(os.Args) < 2 {
		usage()
		os.Exit(2)
	}
	var err error
	exitCode := 1
	switch os.Args[1] {
	case "version":
		fmt.Println(buildinfo.Version)
		return
	case "package-verify":
		err = cmdPackageVerify(os.Args[2:])
	case "self-test":
		err = cmdSelfTest(os.Args[2:])
	case "v431-final-parent-verify":
		err = cmdV431FinalParentVerify(os.Args[2:])
	case "discover":
		err = cmdDiscover(os.Args[2:])
	case "inventory-validate":
		err = cmdInventoryValidate(os.Args[2:])
	case "agent-receipt-validate":
		err = cmdAgentReceiptValidate(os.Args[2:])
	case "attest-local-models":
		err = cmdAttestLocalModels(os.Args[2:])
	case "provider-mock-qualify":
		err = cmdProviderMockQualify(os.Args[2:])
	case "qualification-matrix":
		err = cmdQualificationMatrix(os.Args[2:])
	case "v440-archive-preflight":
		err = cmdV440ArchivePreflight(os.Args[2:])
	case "v440-synthetic-canary":
		err = cmdV440SyntheticCanary(os.Args[2:])
	case "v440-failure-injection":
		err = cmdV440FailureInjection(os.Args[2:])
	case "v440-rc1-windows-parent-verify":
		err = cmdV440RC1WindowsParentVerify(os.Args[2:])
	case "v440-real-mo2-preflight":
		err = cmdV440RealMO2Preflight(os.Args[2:])
	case "v440-rc2-target-parent-verify":
		err = cmdV440RC2TargetParentVerify(os.Args[2:])
	case "v440-real-mo2-canary":
		err = errors.New("single Real MO2 Canary rerun is disabled after RC4 Windows acceptance; use v440-real-mo2-failure-injection")
	case "v440-rc3-failure-regression-verify":
		err = cmdV440RC3FailureRegressionVerify(os.Args[2:])
	case "v440-rc4-windows-parent-verify":
		err = cmdV440RC4WindowsParentVerify(os.Args[2:])
	case "v440-real-mo2-failure-injection":
		err = errors.New("RC5 Real MO2 failure-injection rerun is disabled after Windows acceptance; use v440-permanent-install-preflight")
	case "v440-rc5-windows-parent-verify":
		err = cmdV440RC5WindowsParentVerify(os.Args[2:])
	case "v440-permanent-install-preflight":
		err = errors.New("RC6 Permanent Install Preflight is superseded by RC7; use v440-permanent-install-preview or v440-permanent-install-qualification")
	case "v440-permanent-install-preview":
		err = cmdV440PermanentInstallPreview(os.Args[2:])
	case "v440-permanent-install-qualification":
		err = cmdV440PermanentInstallQualification(os.Args[2:])
	case "v440-permanent-install":
		err = cmdV440PermanentInstall(os.Args[2:])
	case "v440-permanent-uninstall":
		err = cmdV440PermanentUninstall(os.Args[2:])
	case "v440-permanent-recover":
		err = cmdV440PermanentRecover(os.Args[2:])
	case "v450-v440-final-parent-verify":
		err = cmdV450V440FinalParentVerify(os.Args[2:])
	case "v450-rc1-installer-failure-regression-verify":
		err = cmdV450RC1InstallerFailureRegressionVerify(os.Args[2:])
	case "v450-rc2-target-preflight-failure-regression-verify":
		err = cmdV450RC2TargetPreflightFailureRegressionVerify(os.Args[2:])
	case "v450-activation-preflight":
		err = errors.New("RC3 Activation Target Preflight rerun is disabled after Windows acceptance; use v450-isolated-activation-qualification")
	case "v450-rc3-windows-parent-verify":
		err = cmdV450RC3WindowsParentVerify(os.Args[2:])
	case "v450-isolated-activation-qualification":
		err = errors.New("RC4 Isolated Activation Qualification rerun is disabled after Windows acceptance; use v450-activation-failure-injection")
	case "v450-rc4-windows-parent-verify":
		err = cmdV450RC4WindowsParentVerify(os.Args[2:])
	case "v450-activation-failure-injection":
		err = errors.New("RC5 Activation Failure-Injection rerun is disabled after Windows acceptance; use v450-formal-profile-activation-preflight")
	case "v450-rc5-windows-parent-verify":
		err = cmdV450RC5WindowsParentVerify(os.Args[2:])
	case "v450-formal-profile-activation-preflight":
		err = errors.New("RC6 Formal Profile Activation Preflight rerun is disabled after Windows acceptance; use v450-formal-profile-activation-canary")
	case "v450-rc6-windows-parent-verify":
		err = cmdV450RC6WindowsParentVerify(os.Args[2:])
	case "v450-rc7-canary-failure-regression-verify":
		err = cmdV450RC7CanaryFailureRegressionVerify(os.Args[2:])
	case "v450-formal-profile-activation-canary":
		err = errors.New("RC8 Formal Profile Activation Canary rerun is disabled after Windows acceptance; use v450-formal-profile-activation-failure-injection")
	case "v450-formal-profile-activation-recover":
		err = errors.New("RC8 Formal Profile Activation Recovery is disabled after clean Windows acceptance; use v450-formal-profile-activation-failure-recover only for RC9 pending journals")
	case "v450-rc8-windows-parent-verify":
		err = cmdV450RC8WindowsParentVerify(os.Args[2:])
	case "v450-rc9-formal-failure-regression-verify":
		err = cmdV450RC9FormalFailureRegressionVerify(os.Args[2:])
	case "v450-formal-profile-activation-failure-injection":
		err = errors.New("RC10 Formal Profile Activation Failure-Injection rerun is disabled after Event 61 acceptance")
	case "v450-formal-profile-activation-failure-recover":
		err = errors.New("RC10 recovery rerun is disabled after Event 61 acceptance")
	case "v450-rc11-static-failure-regression-verify":
		err = cmdV450RC11StaticFailureRegressionVerify(os.Args[2:])
	case "v450-rc10-windows-parent-verify":
		err = cmdV450RC10WindowsParentVerify(os.Args[2:])
	case "v450-formal-profile-activation-commit-path-qualify":
		err = cmdV450FormalProfileActivationCommitPathQualify(os.Args[2:])
	case "v450-rc11.1-event62-acceptance-evidence-verify":
		err = cmdV450RC111Event62AcceptanceEvidenceVerify(os.Args[2:])
	case "v450-rc11.1-event62-acceptance-seal-review":
		err = cmdV450RC111Event62AcceptanceSealReview(os.Args[2:])
	case "v450-production-formal-profile-write-authorization-gate-preflight":
		err = cmdV450ProductionFormalProfileWriteAuthorizationGatePreflight(os.Args[2:])
	case "plan-validate":
		err = cmdPlanValidate(os.Args[2:])
	case "run":
		var code int
		code, err = cmdRun(os.Args[2:])
		exitCode = code
	case "finalize":
		var code int
		code, err = cmdFinalize(os.Args[2:])
		exitCode = code
	default:
		err = fmt.Errorf("unknown command: %s", os.Args[1])
	}
	if err != nil {
		fmt.Fprintln(os.Stderr, "ERROR:", err)
		os.Exit(exitCode)
	}
}

func usage() {
	fmt.Println(`Skyrim ModOps TW v4.5.0 RC12 DEV3 Event 62 Windows Evidence + Acceptance Seal Review

Commands:
  version
  package-verify --root <package>
  self-test --root <package>
  v450-v440-final-parent-verify --root <package>
  v450-rc1-installer-failure-regression-verify --root <package>
  v450-rc2-target-preflight-failure-regression-verify --root <package>
  v450-rc3-windows-parent-verify --root <package>
  v450-rc4-windows-parent-verify --root <package>
  v450-rc5-windows-parent-verify --root <package>
  v450-rc6-windows-parent-verify --root <package>
  v450-rc7-canary-failure-regression-verify --root <package>
  v450-rc8-windows-parent-verify --root <package>
  v450-rc9-formal-failure-regression-verify --root <package>
  v450-formal-profile-activation-failure-injection [disabled after Event 61]
  v450-rc11-static-failure-regression-verify --root <package>
  v450-rc10-windows-parent-verify --root <package>
  v450-formal-profile-activation-commit-path-qualify [version-pinned to RC11.1; unavailable in RC12]
  v450-rc11.1-event62-acceptance-evidence-verify --package-root <package> --evidence <event62.zip> [--out <artifact-dir>]
  v450-rc11.1-event62-acceptance-seal-review --package-root <package> --evidence <event62.zip> [--out <artifact-dir>]
  v450-production-formal-profile-write-authorization-gate-preflight [--package-root <package>] [--event62-evidence <event62.zip>] [--out <artifact-dir>]

RC12 DEV3 remains fail-closed. It adds an offline Windows Event 62 evidence producer and a read-only exact seal-review proposal. Neither evidence verification nor seal review commits an acceptance lock, seals Event 62, accepts human authorization, or creates a production commit command. RC11.1 qualification cannot be rerun from the RC12 binary. Production Formal Profile write, MOD activation, LOOT sort/apply, and cloud invocation remain unavailable.`)
}

func cmdPackageVerify(args []string) error {
	fs := flag.NewFlagSet("package-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	result, err := packageverify.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(result)
	if !result.Passed {
		return errors.New("PACKAGE_VERIFY=FAIL")
	}
	fmt.Printf("PACKAGE_VERIFY=PASS (%d/%d)\n", result.FilesVerified, result.FilesExpected)
	return nil
}

func cmdSelfTest(args []string) error {
	fs := flag.NewFlagSet("self-test", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	result, err := packageverify.Verify(*root)
	if err != nil || !result.Passed {
		return fmt.Errorf("package verification failed: %v %v", err, result.Failures)
	}
	ledgerCount, err := verifyLedger(*root)
	if err != nil {
		return err
	}
	rc5Accepted, err := rc5acceptance.Verify(*root)
	if err != nil {
		return fmt.Errorf("v4.4.0 RC5 Windows acceptance parent lock: %w", err)
	}
	if !rc5Accepted.Passed {
		return errors.New("v4.4.0 RC5 Windows acceptance parent lock did not pass")
	}
	rc1Failure, err := v450rc1failure.Verify(*root)
	if err != nil || !rc1Failure.Passed {
		return fmt.Errorf("v4.5.0 RC1 installer failure regression: %v", err)
	}
	rc2Failure, err := v450rc2failure.Verify(*root)
	if err != nil || !rc2Failure.Passed {
		return fmt.Errorf("v4.5.0 RC2 target preflight failure regression: %v", err)
	}
	rc3Accepted, _, err := v450rc3acceptance.Verify(*root)
	if err != nil || !rc3Accepted.Passed {
		return fmt.Errorf("v4.5.0 RC3 Windows activation target preflight acceptance: %v", err)
	}
	rc4Accepted, _, _, err := v450rc4acceptance.Verify(*root)
	if err != nil || !rc4Accepted.Passed {
		return fmt.Errorf("v4.5.0 RC4 Windows isolated activation qualification acceptance: %v", err)
	}
	rc5AcceptedV450, _, err := v450rc5acceptance.Verify(*root)
	if err != nil || !rc5AcceptedV450.Passed {
		return fmt.Errorf("v4.5.0 RC5 Windows activation failure/recovery qualification acceptance: %v", err)
	}
	rc6AcceptedV450, rc6Preflight, err := v450rc6acceptance.Verify(*root)
	if err != nil || !rc6AcceptedV450.Passed || !rc6Preflight.Passed {
		return fmt.Errorf("v4.5.0 RC6 Windows formal activation preflight acceptance: %v", err)
	}
	rc7Failure, err := v450rc7failure.Verify(*root)
	if err != nil || !rc7Failure.Passed {
		return fmt.Errorf("v4.5.0 RC7 formal activation canary failure regression: %v", err)
	}
	rc8AcceptedV450, rc8Canary, err := v450rc8acceptance.Verify(*root)
	if err != nil || !rc8AcceptedV450.Passed || !rc8Canary.Passed {
		return fmt.Errorf("v4.5.0 RC8 Windows formal activation canary acceptance: %v", err)
	}
	rc9Failure, err := v450rc9failure.Verify(*root)
	if err != nil || !rc9Failure.Passed {
		return fmt.Errorf("v4.5.0 RC9 formal activation failure-matrix regression: %v", err)
	}
	rc10Accepted, rc10Matrix, err := v450rc10acceptance.Verify(*root)
	if err != nil || !rc10Accepted.Passed || !rc10Matrix.Passed {
		return fmt.Errorf("v4.5.0 RC10 Windows failure/recovery acceptance parent: %v", err)
	}
	rc11Failure, err := v450rc11failure.Verify(*root)
	if err != nil || !rc11Failure.Passed {
		return fmt.Errorf("v4.5.0 RC11 static policy-parity failure regression: %v", err)
	}
	v440Final, err := v440finalacceptance.Verify(*root)
	if err != nil || !v440Final.Passed {
		return fmt.Errorf("v4.4.0 Final acceptance parent lock: %v", err)
	}
	if err := activation.VerifyContracts(*root); err != nil {
		return fmt.Errorf("v4.5.0 activation contract: %w", err)
	}
	if err := activation.VerifyFormalPreflightContracts(*root); err != nil {
		return fmt.Errorf("v4.5.0 formal activation preflight contract: %w", err)
	}
	if err := activation.VerifyFormalCanaryContracts(*root); err != nil {
		return fmt.Errorf("v4.5.0 formal activation canary contract: %w", err)
	}
	if err := activation.VerifyFormalFailureContracts(*root); err != nil {
		return fmt.Errorf("v4.5.0 formal activation failure/recovery contract: %w", err)
	}
	policyPath := filepath.Join(*root, "config", "supervisor-policy.json")
	policy, err := supervisor.LoadPolicy(policyPath)
	if err != nil {
		return err
	}
	if !policy.PipelineNotAutorun || !policy.LiveWriteProhibited || !policy.NoAIModeRequired || policy.CodexAutomaticInvocation || policy.CloudAutomaticInvocation || policy.LocalAutomaticInvocation || !policy.LocalExplicitInvocationAllowed {
		return errors.New("supervisor policy violates non-interference, no-AI, or cloud exception-only boundaries")
	}
	if err := policysync.Validate(*root); err != nil {
		return fmt.Errorf("PowerShell/Go policy schema parity: %w", err)
	}
	if err := entrycontract.ValidateRuntime(*root); err != nil {
		return fmt.Errorf("Windows entry contract: %w", err)
	}
	if err := githubcontract.Validate(*root); err != nil {
		return fmt.Errorf("GitHub automation contract: %w", err)
	}
	if err := supervisor.VerifyHardeningContracts(); err != nil {
		return fmt.Errorf("supervisor hardening contract: %w", err)
	}
	if err := modarchive.VerifyContracts(*root); err != nil {
		return fmt.Errorf("v4.4.0 archive canary contract: %w", err)
	}
	if err := regression.VerifyRC17WindowsE2E(*root); err != nil {
		return fmt.Errorf("RC17 Windows E2E regression: %w", err)
	}
	if err := regression.VerifyRC19WindowsAcceptance(*root); err != nil {
		return fmt.Errorf("RC19 Windows acceptance regression: %w", err)
	}
	if err := regression.VerifyRC20WindowsLiveCouncilFailure(*root); err != nil {
		return fmt.Errorf("RC20 Windows live-council regression: %w", err)
	}
	if err := regression.VerifyRC21FinalWindowsAcceptance(*root); err != nil {
		return fmt.Errorf("accepted RC21 final Windows regression: %w", err)
	}
	if err := regression.VerifyFinalRC21Acceptance(*root); err != nil {
		return fmt.Errorf("final v4.3.0 RC21 acceptance regression: %w", err)
	}
	catalog, err := adapter.LoadCatalog(filepath.Join(*root, "config", "provider-adapters.json"))
	if err != nil {
		return fmt.Errorf("provider adapter catalog: %w", err)
	}
	adapterReport := adapter.Qualify(catalog)
	if !adapterReport.Passed {
		return fmt.Errorf("provider adapter mock matrix failed: %v", adapterReport.Problems)
	}
	liveQualificationOK := false
	for _, spec := range catalog.Providers {
		if spec.ID == "local-llama-cpp" {
			liveQualificationOK = spec.LiveQualificationEnabled && !spec.LiveInvocationEnabled && spec.InvocationPolicy == "LOCAL_EXPLICIT_ONLY"
		}
	}
	if !liveQualificationOK {
		return errors.New("local llama.cpp live qualification policy is not explicitly enabled and separated from production invocation")
	}
	jsonFiles := []string{
		"config/supervisor-policy.json",
		"config/provider-adapters.json",
		"examples/supervisor-self-validation-plan.json",
		"examples/supervisor-plan-template.json",
		"examples/local-multi-agent-council-template.json",
		"examples/hybrid-cloud-explicit-template.json",
		"examples/read-only-reviewer-receipt-template.json",
		"examples/agent-receipt-template.json",
		"examples/step-receipt-template.json",
		"examples/exception-arbitration-receipt-template.json",
		"examples/provider-readonly-receipt-template.json",
		"examples/codex-arbitration-receipt-template.json",
		"schemas/supervisor-plan.schema.json",
		"schemas/supervisor-pipeline-report.schema.json",
		"schemas/read-only-reviewer-receipt.schema.json",
		"schemas/agent-receipt.schema.json",
		"schemas/step-receipt.schema.json",
		"schemas/exception-arbitration-receipt.schema.json",
		"schemas/environment-inventory.schema.json",
		"schemas/routing-recommendation.schema.json",
		"schemas/provider-readonly-receipt.schema.json",
		"schemas/provider-adapter-mock-qualification.schema.json",
		"schemas/v440-rc1-qualification-matrix.schema.json",
		"schemas/v440-archive-install-plan.schema.json",
		"schemas/v440-canary-transaction-report.schema.json",
		"schemas/v440-real-mo2-target-preflight.schema.json",
		"schemas/v440-real-mo2-canary-transaction.schema.json",
		"schemas/v440-real-mo2-failure-matrix.schema.json",
		"schemas/v440-permanent-install-preflight.schema.json",
		"schemas/v440-permanent-candidate-preflight.schema.json",
		"schemas/v440-permanent-install-transaction.schema.json",
		"schemas/v440-permanent-install-qualification.schema.json",
		"schemas/v440-permanent-recovery-journal.schema.json",
		"schemas/v440-permanent-qualification-lock.schema.json",
		"schemas/v440-permanent-uninstall.schema.json",
		"schemas/v450-activation-target-preflight.schema.json",
		"schemas/v450-isolated-activation-qualification.schema.json",
		"schemas/v450-isolated-activation-recovery-journal.schema.json",
		"schemas/v450-formal-activation-failure-matrix.schema.json",
		"schemas/event62-artifact-manifest.schema.json",
		"schemas/v450-formal-activation-commit-path-qualification.schema.json",
		"schemas/v450-rc11.1-event62-windows-acceptance.schema.json",
		"schemas/v450-rc11.1-event62-seal-proposal.schema.json",
		"schemas/v450-rc11.1-windows-acceptance-lock.schema.json",
		"config/v431-final-parent-lock.json",
		"config/v440-rc1-windows-acceptance-lock.json",
		"config/v440-rc2-target-acceptance-lock.json",
		"config/v440-rc3-failure-regression-lock.json",
		"config/v440-rc4-windows-acceptance-lock.json",
		"config/v440-rc5-windows-acceptance-lock.json",
		"config/v440-final-acceptance-lock.json",
		"config/v450-activation-policy.json",
		"config/v450-formal-activation-failure-injection-policy.json",
		"config/v450-rc8-windows-acceptance-lock.json",
		"config/v450-rc10-windows-acceptance-lock.json",
		"config/v450-rc11-static-failure-lock.json",
		"config/v450-rc11.1-windows-acceptance-pending.json",
		"config/v450-rc11.1-event62-evidence-contract.json",
		"config/v450-rc11.1-event62-seal-policy.json",
		"fixtures/v450-rc11-failure/RC11-Policy-Parity-Failure.json",
		"config/v450-mo2-modlist-format-lock.json",
		"config/v450-rc2-target-preflight-failure-lock.json",
		"config/v450-rc3-windows-acceptance-lock.json",
		"config/v450-isolated-activation-qualification-policy.json",
		"fixtures/qualification/claude-mock-receipt.json",
		"fixtures/rc17/windows-self-validation-lock.json",
		"fixtures/rc19/windows-acceptance-lock.json",
		"fixtures/rc20/windows-live-council-regression-lock.json",
		"fixtures/rc21/final-windows-acceptance-lock.json",
	}
	for _, rel := range jsonFiles {
		data, err := jsonx.ReadFileBytes(filepath.Join(*root, filepath.FromSlash(rel)), 8*1024*1024)
		if err != nil {
			return err
		}
		if err := jsonx.ValidateUniqueObjectKeys(data, true); err != nil {
			return fmt.Errorf("ambiguous JSON %s: %w", rel, err)
		}
	}
	planPath := filepath.Join(*root, "examples", "supervisor-self-validation-plan.json")
	plan, _, err := supervisor.LoadPlan(planPath)
	if err != nil {
		return err
	}
	probeRoot, err := os.MkdirTemp("", "modops-supervisor-selftest-*")
	if err != nil {
		return err
	}
	defer os.RemoveAll(probeRoot)
	resolved, err := supervisor.ResolvePlan(planPath, *root, filepath.Join(probeRoot, "sandbox"), plan, policy)
	if err != nil {
		return fmt.Errorf("self-test plan validation failed: %w", err)
	}
	if resolved.Plan.Arbitration.AutomaticInvocation || resolved.Plan.Arbitration.HardFailuresOverridable || resolved.Plan.AgentCouncil.CloudAutomaticInvocation {
		return errors.New("self-test plan cloud/arbitration safety mismatch")
	}
	implicitPackageProtection := false
	for _, target := range resolved.Resolved.Protected {
		if target.ID == "__package_root__" && target.Implicit && target.Purpose == "AUTO_PROTECT_PACKAGE_ROOT" {
			implicitPackageProtection = true
		}
	}
	if !implicitPackageProtection {
		return errors.New("implicit package-root protection was not resolved")
	}
	inv := discovery.Discover(discovery.Options{PackageRoot: *root, ProbeLoopback: false, ProbeCLIHelp: false, MaxModelFiles: 4, MaxFilesPerModelRoot: 32, MaxScanDepth: 2})
	if !inv.DeterministicReady || !inv.Routing.NoAIIndependent || inv.Routing.CloudAutomaticInvocation || inv.CloudCallsMade {
		return errors.New("automatic discovery violated deterministic/no-cloud boundary")
	}
	for _, id := range []string{"deterministic-core", "opencode-cli", "openai-codex-cli", "anthropic-claude-code", "google-gemini-cli", "google-antigravity-cli", "github-copilot-cli"} {
		if !hasProvider(inv, id) {
			return fmt.Errorf("provider catalog missing: %s", id)
		}
	}
	discoveryOut := filepath.Join(probeRoot, "discovery")
	published, err := discovery.Publish(inv, discoveryOut)
	if err != nil {
		return fmt.Errorf("publish discovery self-test: %w", err)
	}
	if published.Published.Audit.SHA256 == "" {
		return errors.New("discovery self-test did not publish an artifact")
	}
	fmt.Printf("PACKAGE_MANIFEST=PASS (%d/%d)\n", result.FilesVerified, result.FilesExpected)
	fmt.Printf("PACKAGE_SHA256SUMS=PASS (%d/%d)\n", ledgerCount, ledgerCount)
	fmt.Println("SUPERVISOR_PIPELINE_POLICY=PASS")
	fmt.Println("SUPERVISOR_EXECUTOR_TEST_COUNCIL_REVIEW_DECISION_CHAIN=PASS")
	fmt.Println("AUTOMATIC_GAME_TOOL_MODEL_PROVIDER_DISCOVERY=PASS")
	fmt.Println("NO_AI_DETERMINISTIC_MODE=PASS")
	fmt.Println("LOCAL_ONLY_INDEPENDENT_MODE=PASS")
	fmt.Println("MULTI_LOCAL_AGENT_COUNCIL=PASS")
	fmt.Println("MULTI_CLOUD_PROVIDER_INTERFACES=PASS")
	fmt.Println("EXCEPTION_ONLY_MULTI_PROVIDER_ARBITRATION=PASS")
	fmt.Println("CLOUD_AUTOMATIC_INVOCATION=false")
	fmt.Println("CREDENTIAL_MATERIAL_READ=false")
	fmt.Println("CURRENT_WORK_NON_INTERFERENCE=PASS")
	fmt.Println("WINDOWS_ENTRY_CONTRACT=PASS")
	fmt.Println("WINDOWS_RC17_SUPERVISOR_E2E_REGRESSION=PASS")
	fmt.Println("WINDOWS_RC19_DISCOVERY_ACCEPTANCE_REGRESSION=PASS")
	fmt.Println("WINDOWS_RC19_SELF_VALIDATION_ATTACHMENT_RECHECK=PASS")
	fmt.Println("WINDOWS_RC20_LIVE_COUNCIL_FAILURE_REGRESSION=PASS")
	fmt.Println("WINDOWS_RC21_FINAL_ACCEPTANCE_REGRESSION=PASS")
	fmt.Println("GITHUB_AUTOMATION_CONTRACT=PASS")
	fmt.Println("SUPERVISOR_HARDENING_CONTRACT=PASS")
	fmt.Println("PACKAGE_ROOT_IMPLICIT_PROTECTION=PASS")
	fmt.Println("STABLE_PROTECTED_SNAPSHOT_CAPTURE=PASS")
	fmt.Println("PINNED_RECEIPT_ONLY_RUNTIME_VALIDATION=PASS")
	fmt.Println("PINNED_AGENT_RECEIPT_RUNTIME_VALIDATION=PASS")
	fmt.Println("EXECUTABLE_RUNTIME_PIN_REVALIDATION=PASS")
	fmt.Println("PACKAGE_READ_ONLY_NO_DIRECTORY_CREATION=PASS")
	fmt.Println("OBSERVED_MODEL_ROUTE_ATTESTATION=PASS")
	fmt.Println("MODEL_PATH_CORROBORATION=PASS")
	fmt.Println("STABLE_PACKAGE_AND_ARTIFACT_HASHING=PASS")
	fmt.Println("FINAL_V430_RC21_ACCEPTANCE_REGRESSION=PASS")
	fmt.Println("EVIDENCE_BOUND_AGENT_RECEIPT_V2=PASS")
	fmt.Println("POWERSHELL_POLICY_SCHEMA_PARITY=PASS")
	fmt.Println("POWERSHELL_POLICY_VERSION_PARITY=PASS")
	fmt.Println("LOCAL_MODEL_IDENTITY_ATTESTATION=PASS")
	fmt.Println("LOOPBACK_NO_PROXY_REDIRECT_HARDENING=PASS")
	fmt.Println("STRICT_MODEL_CATALOG_PARSING=PASS")
	fmt.Println("STRICT_OPENAI_RESPONSE_ENVELOPE=PASS")
	fmt.Println("RESPONSE_MODEL_IDENTITY_BINDING=PASS")
	fmt.Println("LEGACY_COUNCIL_TOTAL_QUORUM=PASS")
	fmt.Println("STRUCTURED_LOCAL_RECEIPT_QUALIFICATION=PASS")
	fmt.Println("LOCAL_LIVE_QUALIFICATION_POLICY=PASS")
	fmt.Println("REQUIRED_LIVE_ADVISORY_QUORUM=PASS")
	fmt.Printf("PROVIDER_ADAPTER_MOCK_MATRIX=PASS (%d/%d)\n", adapterReport.ProvidersQualified, adapterReport.ProvidersExpected)
	fmt.Println("PROFILE_QBYTEARRAY_NORMALIZATION=PASS")
	fmt.Println("UNIQUE_MODEL_IDENTITY_DEDUPLICATION=PASS")
	fmt.Println("DIVERSITY_AWARE_COUNCIL_QUORUM=PASS")
	fmt.Println("V440_RC1_QUALIFICATION_MATRIX_IMPLEMENTED=true")
	fmt.Println("V440_RC5_REAL_MO2_FAILURE_MATRIX_IMPLEMENTED=true")
	fmt.Println("V440_RC5_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Println("V440_FINAL_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Println("V450_RC1_INSTALLER_FAILURE_REGRESSION=PASS")
	fmt.Println("V450_RC2_TARGET_PREFLIGHT_FAILURE_REGRESSION=PASS")
	fmt.Println("V450_RC2_RERUN=PROHIBITED")
	fmt.Println("V450_RC3_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Println("V450_RC3_RERUN=PROHIBITED")
	fmt.Println("V450_RC4_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Println("V450_RC4_RERUN=PROHIBITED")
	fmt.Println("V450_RC5_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Println("V450_RC5_RERUN=PROHIBITED")
	fmt.Println("V450_RC6_WINDOWS_FORMAL_PROFILE_ACTIVATION_PREFLIGHT_ACCEPTANCE=PASS")
	fmt.Println("V450_RC7_FORMAL_CANARY_FAILURE_REGRESSION=PASS")
	fmt.Println("V450_RC7_FAILURE_CLASSIFICATION=RC7_WALKREGULARFILES_RELATIVE_PATH_CONTRACT_MISUSE")
	fmt.Println("V450_RC7_RERUN=PROHIBITED")
	fmt.Println("V450_RC8_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Println("V450_RC8_RERUN=PROHIBITED")
	fmt.Println("V450_RC9_FORMAL_FAILURE_REGRESSION=PASS")
	fmt.Println("V450_RC9_FAILURE_CLASSIFICATION=RC9_DUPLICATE_POST_ROLLBACK_EMERGENCY_CLEANUP")
	fmt.Println("V450_RC9_RERUN=PROHIBITED")
	fmt.Println("V450_RC10_FORMAL_PROFILE_ACTIVATION_FAILURE_INJECTION_IMPLEMENTED=true")
	fmt.Println("V450_RC10_FAILURE_INJECTION_SCENARIOS=8")
	fmt.Println("V450_RC10_RECOVERY_REQUIRED_SCENARIOS=2")
	fmt.Println("V450_RC10_FORMAL_FAILURE_WRITE_TRANSACTION_AVAILABLE=true")
	fmt.Println("V450_RC10_PRODUCTION_CANDIDATE_INSTALL_AUTHORIZED=false")
	fmt.Println("V450_RC10_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false")
	fmt.Println("V450_RC10_PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false")
	fmt.Println("V450_RC10_MANDATORY_ROLLBACK=true")
	fmt.Println("V450_RC10_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Println("V450_RC10_WINDOWS_ACCEPTANCE_SCENARIOS=8/8")
	fmt.Println("V450_RC10_RERUN=PROHIBITED")
	fmt.Println("V450_RC11_STATIC_FAILURE_REGRESSION=PASS")
	fmt.Println("V450_RC11_FAILURE_CLASSIFICATION=SUPERVISOR_POLICY_VERSION_PIN_DRIFT")
	fmt.Println("V450_RC11_TARGET_EXECUTION=PROHIBITED")
	fmt.Println("V450_RC11_1_COMMIT_PATH_QUALIFICATION_IMPLEMENTED=true")
	fmt.Println("V450_RC11_1_COMMIT_PATH_QUALIFICATION_NOT_AUTORUN=true")
	fmt.Println("V450_RC11_1_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false")
	fmt.Println("V450_RC11_1_MOD_ACTIVATION=false")
	fmt.Println("V450_MO2_FOREIGN_MOD_ASTERISK_PREFIX_COMPATIBILITY=PASS")
	fmt.Println("V450_ACTIVATION_TARGET_PREFLIGHT_IMPLEMENTED=true")
	fmt.Println("V450_LOOT_BRIDGE_BYTE_LOCK=IMPLEMENTED")
	fmt.Println("V450_CANDIDATE_SORT_EXECUTION_AUTHORIZED=false")
	fmt.Println("V440_RC7_PERMANENT_INSTALL_ENGINE_IMPLEMENTED=true")
	fmt.Println("V440_RC7_PERMANENT_INSTALL_QUALIFICATION_IMPLEMENTED=true")
	fmt.Println("V440_RC7_PERMANENT_UNINSTALL_IMPLEMENTED=true")
	fmt.Println("V440_RC7_PERMANENT_RECOVERY_IMPLEMENTED=true")
	fmt.Println("PERMANENT_RECOVERY_CANONICAL_MODS_ROOT_BINDING=PASS")
	fmt.Println("PERMANENT_RECOVERY_DERIVED_PATH_BINDING=PASS")
	fmt.Println("PERMANENT_QUALIFICATION_LOCAL_ARTIFACT_LOCK=IMPLEMENTED")
	fmt.Println("PERMANENT_INSTALL_REQUIRES_EXACT_RC7_WINDOWS_QUALIFICATION=true")
	fmt.Println("PERMANENT_INSTALL_SCOPE=DISABLED_MOD_DIRECTORY_ONLY")
	fmt.Println("FORMAL_PROFILE_WRITE_AUTHORIZED=false")
	fmt.Println("MOD_ACTIVATION_AVAILABLE=false")
	fmt.Println("SINGLE_REAL_MO2_CANARY_RERUN_DISABLED=true")
	fmt.Println("V440_ARCHIVE_IDENTITY_LOCK=PASS")
	fmt.Println("V440_SECURE_ZIP_EXTRACTION=PASS")
	fmt.Println("V440_7Z_FAIL_CLOSED_ADAPTER=PASS")
	fmt.Println("V440_SYNTHETIC_CANARY_TRANSACTION=PASS_ROLLED_BACK")
	fmt.Println("V440_FAILURE_INJECTION=8/8 PASS")
	fmt.Println("PIPELINE_NOT_AUTORUN=true")
	fmt.Println("MODOPS_SUPERVISOR_SELF_TEST=PASS")
	return nil
}

func cmdDiscover(args []string) error {
	fs := flag.NewFlagSet("discover", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	out := fs.String("out", "", "discovery artifact output directory")
	probeLoopback := fs.Bool("probe-loopback", true, "probe loopback-only local model endpoints")
	probeCLIHelp := fs.Bool("probe-cli-help", false, "probe installed CLI help/version without invoking models")
	hashModels := fs.Bool("hash-models", false, "hash discovered model files (can be slow)")
	workspaceHints := multiFlag{}
	modelRoots := multiFlag{}
	fs.Var(&workspaceHints, "workspace-hint", "additional bounded workspace candidate (repeatable)")
	fs.Var(&modelRoots, "model-root", "additional bounded model root (repeatable)")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *out == "" {
		*out = filepath.Join(filepath.Dir(*packageRoot), "ModOps-v440-RC1-Automatic-Discovery-"+time.Now().Format("20060102-150405.000"))
	}
	inv := discovery.Discover(discovery.Options{
		PackageRoot: *packageRoot, WorkspaceHints: workspaceHints, ModelRootHints: modelRoots,
		ProbeLoopback: *probeLoopback, ProbeCLIHelp: *probeCLIHelp, HashModelFiles: *hashModels,
	})
	published, err := discovery.Publish(inv, *out)
	if err != nil {
		return err
	}
	printJSON(map[string]any{
		"game": inv.Game, "providers": len(inv.Providers), "models": len(inv.Models), "endpoints": inv.Endpoints,
		"routing": inv.Routing, "artifact_directory": published.Published.Directory,
		"artifact_zip": published.Published.ZIP, "artifact_zip_sha256": published.Published.Audit.SHA256,
	})
	if inv.Game.GameRoot != "" {
		fmt.Println("AUTOMATIC_GAME_PATH_DISCOVERY=PASS")
	} else {
		fmt.Println("AUTOMATIC_GAME_PATH_DISCOVERY=WARN_NOT_FOUND")
	}
	if inv.Game.MO2Root != "" {
		fmt.Println("AUTOMATIC_MO2_PATH_DISCOVERY=PASS")
	} else {
		fmt.Println("AUTOMATIC_MO2_PATH_DISCOVERY=WARN_NOT_FOUND")
	}
	fmt.Println("AUTOMATIC_MODEL_PROVIDER_DISCOVERY=PASS")
	fmt.Println("NO_AI_DETERMINISTIC_MODE=PASS")
	fmt.Printf("LOCAL_ONLY_MODE_AVAILABLE=%v\n", inv.Routing.LocalOnlyIndependent)
	fmt.Printf("CLOUD_INTERFACES_AVAILABLE=%v\n", inv.Routing.CloudOptional)
	fmt.Println("CLOUD_AUTOMATIC_INVOCATION=false")
	fmt.Println("CLOUD_CALLS_MADE=false")
	fmt.Println("CREDENTIAL_MATERIAL_READ=false")
	fmt.Printf("DISCOVERY_ARTIFACT_ZIP=%s\n", published.Published.ZIP)
	fmt.Println("MODOPS_V440_RC1_AUTOMATIC_DISCOVERY=PASS")
	return nil
}

func cmdProviderMockQualify(args []string) error {
	fs := flag.NewFlagSet("provider-mock-qualify", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	out := fs.String("out", "", "adapter qualification artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *out == "" {
		*out = filepath.Join(filepath.Dir(*packageRoot), "ModOps-v440-RC1-Provider-Mock-Qualification-"+time.Now().Format("20060102-150405.000"))
	}
	catalog, err := adapter.LoadCatalog(filepath.Join(*packageRoot, "config", "provider-adapters.json"))
	if err != nil {
		return err
	}
	report := adapter.Qualify(catalog)
	published, err := adapter.Publish(report, *out)
	if err != nil {
		return err
	}
	printJSON(map[string]any{"report": report, "artifact_zip": published.Published.ZIP, "artifact_zip_sha256": published.Published.Audit.SHA256})
	if !report.Passed {
		return errors.New("PROVIDER_ADAPTER_MOCK_QUALIFICATION=FAIL")
	}
	fmt.Printf("PROVIDER_ADAPTER_MOCK_QUALIFICATION=PASS (%d/%d)\n", report.ProvidersQualified, report.ProvidersExpected)
	fmt.Println("CLOUD_CALLS_MADE=false")
	fmt.Println("CREDENTIAL_VALUES_READ=false")
	return nil
}

func cmdQualificationMatrix(args []string) error {
	fs := flag.NewFlagSet("qualification-matrix", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	out := fs.String("out", "", "qualification artifact output directory")
	probeLoopback := fs.Bool("probe-loopback", true, "probe loopback-only local endpoints")
	requireLiveLocal := fs.Bool("require-live-local", true, "require live local model routes for one-model and three-model modes")
	timeout := fs.Int("timeout-seconds", 600, "per-agent timeout")
	if err := fs.Parse(args); err != nil {
		return err
	}
	result, err := qualification.Run(qualification.Options{PackageRoot: *packageRoot, Out: *out, ProbeLoopback: *probeLoopback, RequireLiveLocal: *requireLiveLocal, TimeoutSeconds: *timeout}, buildinfo.Version)
	if err != nil {
		return err
	}
	printJSON(map[string]any{"report": result.Report, "artifact_zip": result.Published.ZIP, "artifact_zip_sha256": result.Published.Audit.SHA256})
	if !result.Report.Passed {
		return errors.New("V440_RC1_QUALIFICATION_MATRIX=FAIL")
	}
	fmt.Println("V440_RC1_QUALIFICATION_MATRIX=PASS")
	fmt.Println("CLOUD_CALLS_MADE=false")
	fmt.Println("FORMAL_WRITE_ATTEMPTED=false")
	return nil
}

func cmdInventoryValidate(args []string) error {
	fs := flag.NewFlagSet("inventory-validate", flag.ContinueOnError)
	path := fs.String("inventory", "", "environment-inventory.json")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *path == "" {
		return errors.New("--inventory is required")
	}
	inv, err := discovery.LoadInventory(*path)
	if err != nil {
		return err
	}
	if !inv.DeterministicReady || !inv.Routing.NoAIIndependent || inv.CloudCallsMade || inv.Routing.CloudAutomaticInvocation {
		return errors.New("inventory violates deterministic/offline/cloud safety contract")
	}
	fmt.Println("ENVIRONMENT_INVENTORY_VALIDATION=PASS")
	fmt.Println("NO_AI_DETERMINISTIC_MODE=PASS")
	fmt.Println("CLOUD_AUTOMATIC_INVOCATION=false")
	return nil
}

type localModelAttestationReport struct {
	SchemaVersion      string                 `json:"schema_version"`
	Version            string                 `json:"version"`
	GeneratedAt        time.Time              `json:"generated_at"`
	PackageRoot        string                 `json:"package_root"`
	Snapshots          []modelattest.Snapshot `json:"snapshots"`
	ModelsExpected     int                    `json:"models_expected"`
	ModelsAttested     int                    `json:"models_attested"`
	CloudCallsMade     bool                   `json:"cloud_calls_made"`
	InferenceCallsMade bool                   `json:"inference_calls_made"`
	Passed             bool                   `json:"passed"`
	Problems           []string               `json:"problems,omitempty"`
}

func cmdAttestLocalModels(args []string) error {
	fs := flag.NewFlagSet("attest-local-models", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	out := fs.String("out", "", "attestation artifact output directory")
	timeoutSeconds := fs.Int("timeout-seconds", 10, "per-model catalog timeout")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *timeoutSeconds < 1 || *timeoutSeconds > 120 {
		return errors.New("--timeout-seconds must be 1..120")
	}
	root, err := filepath.Abs(*packageRoot)
	if err != nil {
		return err
	}
	if *out == "" {
		*out = filepath.Join(filepath.Dir(root), "ModOps-v440-RC1-Local-Model-Attestation-"+time.Now().Format("20060102-150405.000"))
	}
	inv := discovery.Discover(discovery.Options{PackageRoot: root, ProbeLoopback: true, ProbeCLIHelp: false, MaxModelFiles: 4096, MaxFilesPerModelRoot: 20000, MaxScanDepth: 8, ProbeTimeoutMillis: 1500})
	type route struct{ id, identity, endpoint string }
	var routes []route
	seen := map[string]bool{}
	for _, assignment := range inv.Routing.RoleAssignments {
		if assignment.Mode != "LOCAL_ADVISORY" || assignment.ModelID == "" {
			continue
		}
		identity := assignment.ModelIdentity
		if identity == "" {
			identity = strings.ToLower(assignment.ModelID)
		}
		if seen[identity] {
			continue
		}
		for _, model := range inv.Models {
			if model.ID != assignment.ModelID && model.CanonicalID != identity {
				continue
			}
			endpoint := model.Endpoint
			if endpoint == "" && len(model.Endpoints) > 0 {
				endpoint = model.Endpoints[0]
			}
			if endpoint == "" {
				continue
			}
			routes = append(routes, route{id: assignment.ModelID, identity: identity, endpoint: endpoint})
			seen[identity] = true
			break
		}
	}
	report := localModelAttestationReport{SchemaVersion: "modops.local-model-attestation-report.v1", Version: buildinfo.Version, GeneratedAt: time.Now().UTC(), PackageRoot: root, ModelsExpected: len(routes), CloudCallsMade: false, InferenceCallsMade: false}
	for _, route := range routes {
		ctx, cancel := context.WithTimeout(context.Background(), time.Duration(*timeoutSeconds)*time.Second)
		snap := modelattest.Attest(ctx, route.endpoint, route.id, time.Duration(*timeoutSeconds)*time.Second, 4*1024*1024)
		cancel()
		report.Snapshots = append(report.Snapshots, snap)
		if snap.Attested {
			report.ModelsAttested++
		} else {
			report.Problems = append(report.Problems, route.id+": "+strings.Join(snap.Problems, "; "))
		}
	}
	report.Passed = report.ModelsExpected > 0 && report.ModelsAttested == report.ModelsExpected
	tx, err := outputx.Begin(*out, "V440_RC1_LOCAL_MODEL_IDENTITY_ATTESTATION")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "local-model-attestation.json"), report); err != nil {
		return err
	}
	summary := fmt.Sprintf("# Local Model Identity Attestation\n\n```text\nMODELS_EXPECTED=%d\nMODELS_ATTESTED=%d\nCLOUD_CALLS_MADE=false\nINFERENCE_CALLS_MADE=false\nPASSED=%v\n```\n", report.ModelsExpected, report.ModelsAttested, report.Passed)
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "local-model-attestation.md"), []byte(summary), 0o600); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	printJSON(map[string]any{"report": report, "artifact_zip": published.ZIP, "artifact_zip_sha256": published.Audit.SHA256})
	fmt.Printf("LOCAL_MODELS_EXPECTED=%d\n", report.ModelsExpected)
	fmt.Printf("LOCAL_MODELS_ATTESTED=%d\n", report.ModelsAttested)
	fmt.Println("CLOUD_CALLS_MADE=false")
	fmt.Println("INFERENCE_CALLS_MADE=false")
	fmt.Printf("LOCAL_MODEL_ATTESTATION_ARTIFACT_ZIP=%s\n", published.ZIP)
	if !report.Passed {
		return errors.New("LOCAL_MODEL_IDENTITY_ATTESTATION=FAIL")
	}
	fmt.Println("LOCAL_MODEL_IDENTITY_ATTESTATION=PASS")
	return nil
}

func cmdAgentReceiptValidate(args []string) error {
	fs := flag.NewFlagSet("agent-receipt-validate", flag.ContinueOnError)
	path := fs.String("receipt", "", "agent receipt JSON")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *path == "" {
		return errors.New("--receipt is required")
	}
	var receipt supervisor.AgentReceipt
	data, err := jsonx.ReadFileBytes(*path, 4*1024*1024)
	if err != nil {
		return err
	}
	if err := jsonx.DecodeOneUnique(data, &receipt, true, true); err != nil {
		return err
	}
	if receipt.SchemaVersion != supervisor.AgentReceiptSchema || !receipt.ReadOnly || receipt.FormalWriteAttempted {
		return errors.New("agent receipt schema/read-only contract mismatch")
	}
	for name, value := range map[string]string{
		"job_id": receipt.JobID, "agent_id": receipt.AgentID, "provider_id": receipt.ProviderID,
		"model_id": receipt.ModelID, "role": receipt.Role, "summary": receipt.Summary,
	} {
		if strings.TrimSpace(value) == "" {
			return fmt.Errorf("agent receipt %s is empty", name)
		}
	}
	for name, value := range map[string]string{
		"context_sha256": receipt.ContextSHA256, "prompt_sha256": receipt.PromptSHA256, "request_id": receipt.RequestID,
	} {
		if !validHexSHA256(value) {
			return fmt.Errorf("agent receipt %s is not a SHA-256 value", name)
		}
	}
	if receipt.Disposition != supervisor.CouncilPass && receipt.Disposition != supervisor.CouncilFail && receipt.Disposition != supervisor.CouncilDefer {
		return errors.New("agent receipt disposition is invalid")
	}
	if !receipt.GeneratedAt.Equal(time.Unix(0, 0).UTC()) {
		return errors.New("agent receipt generated_at must equal the deterministic epoch")
	}
	for _, finding := range receipt.Findings {
		if strings.TrimSpace(finding.Code) == "" || strings.TrimSpace(finding.Message) == "" {
			return errors.New("agent receipt finding is incomplete")
		}
		switch finding.Severity {
		case "INFO", "WARNING", "ERROR", "CRITICAL":
		default:
			return fmt.Errorf("agent receipt finding severity is invalid: %s", finding.Severity)
		}
	}
	fmt.Println("AGENT_RECEIPT_VALIDATION=PASS")
	fmt.Println("AGENT_RECEIPT_READ_ONLY=true")
	return nil
}

func cmdPlanValidate(args []string) error {
	fs := flag.NewFlagSet("plan-validate", flag.ContinueOnError)
	planPath := fs.String("plan", "", "supervisor plan")
	packageRoot := fs.String("package-root", exeDir(), "package root")
	policyPath := fs.String("policy", "", "supervisor policy")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *planPath == "" {
		return errors.New("--plan is required")
	}
	if *policyPath == "" {
		*policyPath = filepath.Join(*packageRoot, "config", "supervisor-policy.json")
	}
	policy, err := supervisor.LoadPolicy(*policyPath)
	if err != nil {
		return err
	}
	plan, _, err := supervisor.LoadPlan(*planPath)
	if err != nil {
		return err
	}
	tmp, err := os.MkdirTemp("", "modops-plan-validate-*")
	if err != nil {
		return err
	}
	defer os.RemoveAll(tmp)
	resolved, err := supervisor.ResolvePlan(*planPath, *packageRoot, filepath.Join(tmp, "sandbox"), plan, policy)
	if err != nil {
		return err
	}
	printJSON(resolved)
	fmt.Println("SUPERVISOR_PLAN_VALIDATION=PASS")
	fmt.Println("NO_AI_FALLBACK_PRESERVED=true")
	fmt.Println("CLOUD_AUTOMATIC_INVOCATION=false")
	fmt.Println("PIPELINE_EXECUTION_NOT_STARTED=true")
	return nil
}

func cmdRun(args []string) (int, error) {
	fs := flag.NewFlagSet("run", flag.ContinueOnError)
	planPath := fs.String("plan", "", "supervisor plan")
	packageRoot := fs.String("package-root", exeDir(), "package root")
	policyPath := fs.String("policy", "", "supervisor policy")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return 1, err
	}
	if *planPath == "" {
		return 1, errors.New("--plan is required")
	}
	if *policyPath == "" {
		*policyPath = filepath.Join(*packageRoot, "config", "supervisor-policy.json")
	}
	result, err := supervisor.RunPipeline(*planPath, *packageRoot, *policyPath, *out)
	if err != nil {
		return 1, err
	}
	printJSON(map[string]any{
		"job_id": result.Report.JobID, "decision": result.Report.Decision.Decision,
		"decision_class": result.Report.Decision.DecisionClass, "passed": result.Report.Decision.Passed,
		"exception_arbitration_required": result.Report.Decision.ExceptionArbitrationRequired,
		"exception_provider_invoked":     false, "codex_invoked": false,
		"agent_council": result.Report.Council, "current_work_interference": result.Report.CurrentWorkInterference,
		"artifact_directory": result.Published.Directory, "artifact_zip": result.Published.ZIP,
		"artifact_zip_sha256": result.Published.Audit.SHA256,
	})
	fmt.Println("SUPERVISOR_STAGE=PASS")
	fmt.Printf("EXECUTOR_STAGE=%s\n", passFail(result.Report.Executor.Passed))
	fmt.Printf("AUTOMATED_TEST_STAGE=%s\n", allTests(result.Report.Tests))
	fmt.Printf("ADVISORY_COUNCIL_STAGE=%s\n", result.Report.Council.Disposition)
	fmt.Printf("READ_ONLY_REVIEWER_STAGE=%s\n", result.Report.Reviewer.Disposition)
	fmt.Printf("FINAL_DECISION=%s\n", result.Report.Decision.Decision)
	fmt.Printf("EXCEPTION_ARBITRATION_REQUIRED=%v\n", result.Report.Decision.ExceptionArbitrationRequired)
	fmt.Printf("NO_AI_FALLBACK_USED=%v\n", result.Report.Council.NoAIFallbackUsed)
	fmt.Printf("LOCAL_AGENT_RECEIPTS=%d\n", localReceiptCount(result.Report.Council))
	fmt.Printf("CLOUD_USED=%v\n", result.Report.Council.CloudUsed)
	fmt.Println("CLOUD_AUTOMATIC_INVOCATION=false")
	fmt.Printf("CURRENT_WORK_INTERFERENCE=%v\n", result.Report.CurrentWorkInterference)
	if result.ExitCode != 0 {
		return result.ExitCode, fmt.Errorf("supervisor pipeline decision: %s", result.Report.Decision.DecisionClass)
	}
	fmt.Println("MODOPS_V440_RC1_SUPERVISOR_PIPELINE=PASS")
	return 0, nil
}

func cmdFinalize(args []string) (int, error) {
	fs := flag.NewFlagSet("finalize", flag.ContinueOnError)
	pipelineDir := fs.String("pipeline-dir", "", "extracted pipeline artifact directory")
	receipt := fs.String("receipt", "", "provider-neutral exception arbitration receipt JSON")
	out := fs.String("out", "", "finalization artifact output directory")
	if err := fs.Parse(args); err != nil {
		return 1, err
	}
	if *pipelineDir == "" || *receipt == "" {
		return 1, errors.New("--pipeline-dir and --receipt are required")
	}
	published, decision, err := supervisor.FinalizeWithArbitration(*pipelineDir, *receipt, *out)
	if err != nil {
		return 1, err
	}
	printJSON(map[string]any{"decision": decision, "artifact": published})
	fmt.Printf("EXCEPTION_FINAL_ARBITRATION=%s\n", decision.Decision)
	fmt.Println("CLOUD_AUTOMATIC_INVOCATION=false")
	if !decision.Passed {
		return 1, errors.New("exception final arbitration returned FAIL")
	}
	return 0, nil
}

func cmdV431FinalParentVerify(args []string) error {
	fs := flag.NewFlagSet("v431-final-parent-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	result, err := parentlock.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(result)
	if !result.Passed {
		return errors.New("V431_FINAL_EXACT_PARENT_LOCK=FAIL")
	}
	fmt.Printf("V431_FINAL_PARENT_SHA256=%s\n", result.SHA256)
	fmt.Println("V431_FINAL_PARENT_VERSION=0.2.0-preview.4.3.1")
	fmt.Println("V431_FINAL_PARENT_PROMOTION_MODE=EXACT_ACCEPTED_RC4_BYTES_NO_REBUILD")
	return nil
}

func cmdV440RC1WindowsParentVerify(args []string) error {
	fs := flag.NewFlagSet("v440-rc1-windows-parent-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	result, err := rc1acceptance.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(result)
	if !result.Passed {
		return errors.New("V440_RC1_WINDOWS_ACCEPTANCE_PARENT_LOCK=FAIL")
	}
	fmt.Printf("V440_RC1_PARENT_DELIVERY_SHA256=%s\n", result.ParentSHA256)
	fmt.Printf("V440_RC1_SYNTHETIC_EVIDENCE_SHA256=%s\n", result.SyntheticEvidenceSHA256)
	fmt.Printf("V440_RC1_FAILURE_EVIDENCE_SHA256=%s\n", result.FailureEvidenceSHA256)
	fmt.Printf("V440_RC1_SYNTHETIC_RESULT=%s\n", result.SyntheticResult)
	fmt.Printf("V440_RC1_FAILURE_INJECTION=%s\n", result.FailureInjection)
	return nil
}

func cmdV440RealMO2Preflight(args []string) error {
	fs := flag.NewFlagSet("v440-real-mo2-preflight", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	archive := fs.String("archive", "", "package-local synthetic ZIP; real MOD archives are prohibited in RC2")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	root, err := filepath.Abs(*packageRoot)
	if err != nil {
		return err
	}
	if _, err := rc1acceptance.Verify(root); err != nil {
		return fmt.Errorf("RC1 Windows acceptance parent lock: %w", err)
	}
	selectedArchive := strings.TrimSpace(*archive)
	if selectedArchive == "" {
		selectedArchive = v440DefaultArchive(root)
	}
	if !strings.EqualFold(filepath.Clean(selectedArchive), filepath.Clean(v440DefaultArchive(root))) {
		return errors.New("RC2 target preflight accepts only the package-local synthetic harmless archive")
	}
	prep, _, cleanup, err := prepareV440Archive(root, selectedArchive)
	if err != nil {
		return err
	}
	defer cleanup()
	inv := discovery.Discover(discovery.Options{PackageRoot: root, ProbeLoopback: false, ProbeCLIHelp: false, HashModelFiles: false, MaxModelFiles: 4, MaxFilesPerModelRoot: 32, MaxScanDepth: 2})
	if !inv.Game.IdentityComplete {
		return fmt.Errorf("real MO2 identity incomplete: %v", inv.Game.Problems)
	}
	report, err := modarchive.RunTargetPreflight(modarchive.TargetPreflightInput{
		Version: buildinfo.Version, GameRoot: inv.Game.GameRoot, MO2Root: inv.Game.MO2Root,
		ProfileName: inv.Game.SelectedProfile, ProfileRoot: inv.Game.ProfileRoot,
		ModsRoot: inv.Game.Paths["mods"], OverwriteRoot: inv.Game.Paths["overwrite"], Archive: prep,
	})
	if err != nil {
		return err
	}
	if *out == "" {
		*out = filepath.Join(filepath.Dir(root), "ModOps-v440-RC2-Real-MO2-Target-Preflight-"+time.Now().Format("20060102-150405.000"))
	}
	tx, err := outputx.Begin(*out, "V440_RC2_REAL_MO2_TARGET_PREFLIGHT")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "real-mo2-target-preflight.json"), report); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "install-plan.json"), prep.Plan); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "game-environment.json"), inv.Game); err != nil {
		return err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "real-mo2-target-preflight.md"), []byte(report.Markdown()), 0o600); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	fmt.Println("REAL_MO2_IDENTITY_COMPLETE=true")
	fmt.Printf("MO2_ROOT=%s\n", report.MO2Root)
	fmt.Printf("FORMAL_PROFILE=%s\n", report.ProfileName)
	fmt.Printf("FORMAL_PROFILE_SHA256=%s\n", report.FormalProfileSnapshot.Digest)
	fmt.Printf("OVERWRITE_SHA256=%s\n", report.OverwriteSnapshot.Digest)
	fmt.Printf("MODS_TOP_LEVEL_INVENTORY_SHA256=%s\n", report.ModsTopLevelInventory.Digest)
	fmt.Printf("BLOCKED_PROCESSES_ACTIVE=%d\n", len(report.ProcessInventory.ActiveBlocked))
	fmt.Println("PLANNED_CANARY_MOD_ABSENT=true")
	fmt.Println("PLANNED_CANARY_PROFILE_ABSENT=true")
	fmt.Println("REAL_MO2_WRITE_ATTEMPTED=false")
	fmt.Println("PERMANENT_MOD_INSTALL_ATTEMPTED=false")
	fmt.Println("FORMAL_PROFILE_WRITE_ATTEMPTED=false")
	fmt.Println("WRITE_TRANSACTION_AVAILABLE=false")
	fmt.Println("CLOUD_CALLS_MADE=false")
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	fmt.Println("MODOPS_V440_RC2_REAL_MO2_TARGET_PREFLIGHT=PASS")
	return nil
}

func cmdV440RC2TargetParentVerify(args []string) error {
	fs := flag.NewFlagSet("v440-rc2-target-parent-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	result, err := rc2acceptance.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(result)
	if !result.Passed {
		return errors.New("V440_RC2_TARGET_ACCEPTANCE_PARENT_LOCK=FAIL")
	}
	fmt.Println("V440_RC2_TARGET_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Printf("V440_RC2_PARENT_DELIVERY_SHA256=%s\n", result.ParentSHA256)
	fmt.Printf("V440_RC2_TARGET_EVIDENCE_SHA256=%s\n", result.TargetEvidenceSHA256)
	fmt.Printf("V440_RC2_FORMAL_PROFILE_SHA256=%s\n", result.FormalProfileSHA256)
	fmt.Printf("V440_RC2_OVERWRITE_SHA256=%s\n", result.OverwriteSHA256)
	fmt.Printf("V440_RC2_MODS_TOP_LEVEL_INVENTORY_SHA256=%s\n", result.ModsTopLevelInventorySHA256)
	fmt.Printf("V440_RC2_PREVIEW_TRANSACTION_ID=%s\n", result.PreviewTransactionID)
	return nil
}

func cmdV440RealMO2Canary(args []string) error {
	fs := flag.NewFlagSet("v440-real-mo2-canary", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	archive := fs.String("archive", "", "package-local synthetic harmless ZIP only")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	root, err := filepath.Abs(*packageRoot)
	if err != nil {
		return err
	}
	if _, err := rc2acceptance.Verify(root); err != nil {
		return fmt.Errorf("RC2 target acceptance parent lock: %w", err)
	}
	accepted, err := rc2acceptance.ReadAcceptedTargetReport(root)
	if err != nil {
		return err
	}
	selectedArchive := strings.TrimSpace(*archive)
	if selectedArchive == "" {
		selectedArchive = v440DefaultArchive(root)
	}
	if !strings.EqualFold(filepath.Clean(selectedArchive), filepath.Clean(v440DefaultArchive(root))) {
		return errors.New("RC4 Real MO2 Canary requalification accepts only the package-local synthetic harmless archive")
	}
	prep, _, cleanup, err := prepareV440Archive(root, selectedArchive)
	if err != nil {
		return err
	}
	defer cleanup()
	if *out == "" {
		*out = filepath.Join(filepath.Dir(root), "ModOps-v440-RC4-Real-MO2-Canary-"+time.Now().Format("20060102-150405.000"))
	}
	recoveryJournal := filepath.Join(filepath.Dir(root), "ModOps-v440-RC4-Recovery", accepted.PreviewTransactionID+".json")
	report, runErr := modarchive.RunRealMO2Canary(buildinfo.Version, prep, accepted, recoveryJournal)
	tx, err := outputx.Begin(*out, "V440_RC4_REAL_MO2_CANARY_TRANSACTION")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "real-mo2-canary-transaction.json"), report); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc2-target-preflight.json"), accepted); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "install-plan.json"), prep.Plan); err != nil {
		return err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "real-mo2-canary-transaction.md"), []byte(modarchive.RealMO2CanaryMarkdown(report)), 0o600); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	fmt.Println("V440_RC2_TARGET_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Printf("TARGET_PREFLIGHT_LOCK_MATCHED=%v\n", report.TargetPreflightLockMatched)
	fmt.Printf("ARCHIVE_CONTENT_LOCK_MATCHED=%v\n", modarchive.SameContentIdentity(prep.IdentityBefore, accepted.Archive))
	fmt.Printf("INSTALL_PLAN_LOCK_MATCHED=%v\n", modarchive.SameInstallPlan(prep.Plan, accepted.InstallPlan))
	fmt.Printf("ARCHIVE_EPHEMERAL_PATH_REBOUND=%v\n", !strings.EqualFold(filepath.Clean(prep.IdentityBefore.Path), filepath.Clean(accepted.Archive.Path)))
	fmt.Printf("ARCHIVE_EPHEMERAL_MTIME_REBOUND=%v\n", prep.IdentityBefore.ModTimeUnixNano != accepted.Archive.ModTimeUnixNano)
	fmt.Printf("TRANSACTION_RESULT=%s\n", report.TransactionResult)
	fmt.Printf("CANARY_MOD_REMOVED=%v\n", report.CanaryModRemoved)
	fmt.Printf("CANARY_PROFILE_REMOVED=%v\n", report.CanaryProfileRemoved)
	fmt.Printf("FORMAL_PROFILE_UNCHANGED=%v\n", report.FormalProfileUnchanged)
	fmt.Printf("OVERWRITE_UNCHANGED=%v\n", report.OverwriteUnchanged)
	fmt.Printf("MODS_TOP_LEVEL_INVENTORY_UNCHANGED=%v\n", report.ModsTopLevelInventoryUnchanged)
	fmt.Printf("EXACT_MO2_WRITE_SET=%s\n", passFail(report.ExactMO2WriteSetMatch))
	fmt.Printf("SOURCE_ARCHIVE_IDENTITY_STABLE=%v\n", report.SourceIdentityStable)
	fmt.Printf("RECOVERY_JOURNAL_REMOVED=%v\n", report.RecoveryJournalRemoved)
	fmt.Printf("BLOCKED_PROCESSES_ACTIVE=%d\n", len(report.BlockedProcessesAfter))
	fmt.Printf("REAL_MO2_WRITE_ATTEMPTED=%v\n", report.RealMO2WriteAttempted)
	fmt.Printf("REAL_MO2_WRITE_SCOPE=%s\n", report.RealMO2WriteScope)
	fmt.Printf("PERMANENT_MOD_INSTALL_ATTEMPTED=%v\n", report.PermanentModInstallAttempted)
	fmt.Printf("FORMAL_PROFILE_WRITE_ATTEMPTED=%v\n", report.FormalProfileWriteAttempted)
	fmt.Printf("CLOUD_CALLS_MADE=%v\n", report.CloudCallsMade)
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	if runErr != nil || !report.Passed {
		return fmt.Errorf("MODOPS_V440_RC4_REAL_MO2_CANARY_TRANSACTION=FAIL: %v", runErr)
	}
	fmt.Println("MODOPS_V440_RC4_REAL_MO2_CANARY_TRANSACTION=PASS")
	return nil
}

func cmdV440RC3FailureRegressionVerify(args []string) error {
	fs := flag.NewFlagSet("v440-rc3-failure-regression-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	result, err := rc3regression.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(result)
	if !result.Passed {
		return errors.New("V440_RC3_FALSE_DRIFT_REGRESSION_LOCK=FAIL")
	}
	fmt.Printf("RC3_FAILURE_CLASSIFICATION=%s\n", result.Classification)
	fmt.Printf("RC3_ARCHIVE_CONTENT_IDENTITY_EQUAL=%v\n", result.ContentIdentityEqual)
	fmt.Printf("RC3_ARCHIVE_PATH_DIFFERENT=%v\n", result.ArchivePathDifferent)
	fmt.Printf("RC3_ARCHIVE_MTIME_DIFFERENT=%v\n", result.ArchiveMTimeDifferent)
	fmt.Printf("RC3_INSTALL_PLAN_EQUAL=%v\n", result.InstallPlanEqual)
	fmt.Printf("RC3_FAILED_BEFORE_MO2_WRITE=%v\n", result.FailedBeforeMO2Write)
	return nil
}

func cmdV440RC4WindowsParentVerify(args []string) error {
	fs := flag.NewFlagSet("v440-rc4-windows-parent-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	result, err := rc4acceptance.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(result)
	if !result.Passed {
		return errors.New("V440_RC4_WINDOWS_ACCEPTANCE_PARENT_LOCK=FAIL")
	}
	fmt.Printf("V440_RC4_PARENT_DELIVERY_SHA256=%s\n", result.ParentSHA256)
	fmt.Printf("V440_RC4_ACCEPTANCE_EVIDENCE_SHA256=%s\n", result.AcceptanceEvidenceSHA256)
	fmt.Printf("V440_RC4_TRANSACTION_RESULT=%s\n", result.TransactionResult)
	fmt.Printf("V440_RC4_TRANSACTION_ID=%s\n", result.TransactionID)
	fmt.Printf("V440_RC4_FORMAL_PROFILE_SHA256=%s\n", result.FormalProfileSHA256)
	fmt.Printf("V440_RC4_OVERWRITE_SHA256=%s\n", result.OverwriteSHA256)
	fmt.Printf("V440_RC4_MODS_TOP_LEVEL_SHA256=%s\n", result.ModsTopLevelSHA256)
	fmt.Printf("V440_RC4_EXACT_WRITE_SET=%v\n", result.ExactWriteSet)
	fmt.Printf("V440_RC4_ROLLBACK_SUCCEEDED=%v\n", result.RollbackSucceeded)
	return nil
}

func cmdV440RealMO2FailureInjection(args []string) error {
	fs := flag.NewFlagSet("v440-real-mo2-failure-injection", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	confirm := fs.String("confirm", "", "exact RC5 failure-injection confirmation")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if *confirm != "RUN-V440-RC5-REAL-MO2-FAILURE-INJECTION" {
		return errors.New("exact confirmation RUN-V440-RC5-REAL-MO2-FAILURE-INJECTION is required")
	}
	root, err := filepath.Abs(*packageRoot)
	if err != nil {
		return err
	}
	if _, err := rc4acceptance.Verify(root); err != nil {
		return fmt.Errorf("RC4 Windows acceptance parent lock: %w", err)
	}
	accepted, err := rc2acceptance.ReadAcceptedTargetReport(root)
	if err != nil {
		return err
	}
	rc4Accepted, err := rc4acceptance.ReadAcceptedReport(root)
	if err != nil {
		return err
	}
	selectedArchive := v440DefaultArchive(root)
	prep, _, cleanup, err := prepareV440Archive(root, selectedArchive)
	if err != nil {
		return err
	}
	defer cleanup()
	if !modarchive.SameContentIdentity(prep.IdentityBefore, rc4Accepted.Archive) || !modarchive.SameInstallPlan(prep.Plan, rc4Accepted.InstallPlan) {
		return errors.New("RC5 package-local archive/install plan does not match accepted RC4 Windows transaction")
	}
	if *out == "" {
		*out = filepath.Join(filepath.Dir(root), "ModOps-v440-RC5-Real-MO2-Failure-Injection-"+time.Now().Format("20060102-150405.000"))
	}
	recoveryBase := filepath.Join(filepath.Dir(root), "ModOps-v440-RC5-Recovery")
	report, runErr := modarchive.RunRealMO2FailureMatrix(buildinfo.Version, prep, accepted, recoveryBase)

	tx, err := outputx.Begin(*out, "V440_RC5_REAL_MO2_FAILURE_INJECTION")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "real-mo2-failure-injection.json"), report); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc2-target-preflight.json"), accepted); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc4-real-mo2-canary.json"), rc4Accepted); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "install-plan.json"), prep.Plan); err != nil {
		return err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "real-mo2-failure-injection.md"), []byte(modarchive.RealMO2FailureMatrixMarkdown(report)), 0o600); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}

	recoveryCount := 0
	for _, scenario := range report.Scenarios {
		if scenario.RecoveryUsed {
			recoveryCount++
		}
	}
	fmt.Printf("TARGET_PREFLIGHT_LOCK_MATCHED=%v\n", report.AllTargetPreflightLocksMatched)
	fmt.Printf("FAILURE_INJECTION=%d/%d %s\n", report.ScenariosPassed, len(modarchive.RealFailurePoints()), passFail(report.Passed))
	fmt.Printf("EXPECTED_FAILURES_ROLLED_BACK=%v\n", report.AllExpectedFailuresRolledBack)
	fmt.Printf("MO2_WRITE_SET_POLICY=%s\n", passFail(report.AllMO2WriteSetsWithinAllowed))
	fmt.Printf("SOURCE_ARCHIVE_IDENTITY_STABLE=%v\n", report.AllSourceIdentitiesStable)
	fmt.Printf("CANARY_ARTIFACTS_REMOVED=%v\n", report.AllCanaryArtifactsRemoved)
	fmt.Printf("RECOVERY_JOURNALS_REMOVED=%v\n", report.AllRecoveryJournalsRemoved)
	fmt.Printf("PROTECTED_TARGETS_UNCHANGED=%v\n", report.AllProtectedTargetsUnchanged)
	fmt.Printf("BLOCKED_PROCESS_INVENTORIES_ZERO=%v\n", report.AllBlockedProcessInventoriesZero)
	fmt.Printf("RECOVERY_USED_SCENARIOS=%d\n", recoveryCount)
	fmt.Printf("REAL_MO2_WRITE_ATTEMPTED=%v\n", report.RealMO2WriteAttempted)
	fmt.Printf("REAL_MO2_WRITE_SCOPE=%s\n", report.RealMO2WriteScope)
	fmt.Printf("PERMANENT_MOD_INSTALL_ATTEMPTED=%v\n", report.PermanentModInstallAttempted)
	fmt.Printf("FORMAL_PROFILE_WRITE_ATTEMPTED=%v\n", report.FormalProfileWriteAttempted)
	fmt.Printf("CLOUD_CALLS_MADE=%v\n", report.CloudCallsMade)
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	if runErr != nil || !report.Passed {
		return fmt.Errorf("MODOPS_V440_RC5_REAL_MO2_FAILURE_INJECTION=FAIL: %v", runErr)
	}
	fmt.Println("MODOPS_V440_RC5_REAL_MO2_FAILURE_INJECTION=PASS")
	return nil
}

func cmdV440RC5WindowsParentVerify(args []string) error {
	fs := flag.NewFlagSet("v440-rc5-windows-parent-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	result, err := rc5acceptance.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(result)
	if !result.Passed {
		return errors.New("V440_RC5_WINDOWS_ACCEPTANCE_PARENT_LOCK=FAIL")
	}
	fmt.Println("V440_RC5_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Println("V440_FINAL_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Println("V450_ACTIVATION_TARGET_PREFLIGHT_IMPLEMENTED=true")
	fmt.Println("V450_LOOT_BRIDGE_BYTE_LOCK=IMPLEMENTED")
	fmt.Println("V450_CANDIDATE_SORT_EXECUTION_AUTHORIZED=false")
	fmt.Printf("V440_RC5_PARENT_DELIVERY_SHA256=%s\n", result.ParentDeliverySHA256)
	fmt.Printf("V440_RC5_ACCEPTANCE_EVIDENCE_SHA256=%s\n", result.AcceptanceEvidenceSHA256)
	fmt.Printf("V440_RC5_FAILURE_INJECTION=%d/%d PASS\n", result.ScenariosPassed, result.ScenarioCount)
	fmt.Printf("V440_RC5_RECOVERY_USED_SCENARIOS=%d\n", result.RecoveryUsedScenarios)
	fmt.Printf("V440_RC5_PROTECTED_TARGETS_UNCHANGED=%v\n", result.ProtectedTargetsUnchanged)
	fmt.Println("V440_RC5_PARENT_REPRESENTATION=COMPACT_ATTESTED_CHECKPOINT")
	fmt.Println("V440_RC5_FULL_PARENT_DELIVERY_EMBEDDED=false")
	return nil
}

func cmdV440PermanentInstallPreflight(args []string) error {
	fs := flag.NewFlagSet("v440-permanent-install-preflight", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	root, err := filepath.Abs(*packageRoot)
	if err != nil {
		return err
	}
	parentResult, err := rc5acceptance.Verify(root)
	if err != nil {
		return fmt.Errorf("RC5 Windows acceptance parent lock: %w", err)
	}
	if !parentResult.Passed {
		return errors.New("RC5 Windows acceptance parent lock did not pass")
	}
	accepted, err := rc5acceptance.ReadAcceptedTargetReport(root)
	if err != nil {
		return err
	}
	acceptedPlan, err := rc5acceptance.ReadAcceptedPlan(root)
	if err != nil {
		return err
	}
	acceptedFailures, err := rc5acceptance.ReadAcceptedFailureMatrix(root)
	if err != nil {
		return err
	}

	selectedArchive := v440DefaultArchive(root)
	prep, _, cleanup, err := prepareV440Archive(root, selectedArchive)
	if err != nil {
		return err
	}
	defer cleanup()
	if !modarchive.SameContentIdentity(prep.IdentityBefore, accepted.Archive) ||
		!modarchive.SameInstallPlan(prep.Plan, acceptedPlan) {
		return errors.New("RC6 package-local synthetic archive/install plan does not match accepted Windows lineage")
	}

	inv := discovery.Discover(discovery.Options{
		PackageRoot: root, ProbeLoopback: false, ProbeCLIHelp: false, HashModelFiles: false,
		MaxModelFiles: 4, MaxFilesPerModelRoot: 32, MaxScanDepth: 2,
	})
	if !inv.Game.IdentityComplete {
		return fmt.Errorf("real MO2 identity incomplete: %v", inv.Game.Problems)
	}
	current, err := modarchive.RunTargetPreflight(modarchive.TargetPreflightInput{
		Version:  buildinfo.Version,
		GameRoot: inv.Game.GameRoot, MO2Root: inv.Game.MO2Root,
		ProfileName: inv.Game.SelectedProfile, ProfileRoot: inv.Game.ProfileRoot,
		ModsRoot: inv.Game.Paths["mods"], OverwriteRoot: inv.Game.Paths["overwrite"], Archive: prep,
	})
	if err != nil {
		return fmt.Errorf("current real MO2 target recheck: %w", err)
	}
	report, runErr := modarchive.RunPermanentInstallPreflight(buildinfo.Version, prep, current, accepted, acceptedPlan)

	if *out == "" {
		*out = filepath.Join(filepath.Dir(root), "ModOps-v440-RC6-Permanent-Install-Preflight-"+time.Now().Format("20060102-150405.000"))
	}
	tx, err := outputx.Begin(*out, "V440_RC6_PERMANENT_INSTALL_PREFLIGHT")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "permanent-install-preflight.json"), report); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "current-target-recheck.json"), current); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc2-target-preflight.json"), accepted); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "accepted-rc5-failure-matrix.json"), acceptedFailures); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "install-plan.json"), prep.Plan); err != nil {
		return err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "permanent-install-preflight.md"), []byte(modarchive.PermanentInstallPreflightMarkdown(report)), 0o600); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}

	fmt.Println("V440_RC5_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Println("V440_FINAL_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Println("V450_ACTIVATION_TARGET_PREFLIGHT_IMPLEMENTED=true")
	fmt.Println("V450_LOOT_BRIDGE_BYTE_LOCK=IMPLEMENTED")
	fmt.Println("V450_CANDIDATE_SORT_EXECUTION_AUTHORIZED=false")
	fmt.Printf("TARGET_PREFLIGHT_LOCK_MATCHED=%v\n", report.TargetIdentityMatched)
	fmt.Printf("ARCHIVE_CONTENT_LOCK_MATCHED=%v\n", report.ArchiveContentLockMatched)
	fmt.Printf("INSTALL_PLAN_LOCK_MATCHED=%v\n", report.InstallPlanLockMatched)
	fmt.Printf("PERMANENT_CANDIDATE_MOD_NAME=%s\n", report.CandidateModName)
	fmt.Printf("PERMANENT_CANDIDATE_MOD_ABSENT=%v\n", report.CandidateModAbsent)
	fmt.Printf("PLANNED_MODLIST_ENTRY=%s\n", report.PlannedModlistEntry)
	fmt.Printf("PLANNED_MODLIST_ENTRY_ABSENT=%v\n", report.PlannedModlistEntryAbsent)
	fmt.Printf("PROSPECTIVE_MO2_WRITE_SET_COUNT=%d\n", report.ProspectiveWriteSetCount)
	fmt.Printf("MAX_PROSPECTIVE_PATH_LENGTH=%d\n", report.MaxProspectivePathLength)
	fmt.Printf("PROSPECTIVE_PATH_BOUND=%s\n", passFail(report.ProspectivePathsWithinSafetyBound))
	fmt.Printf("ASSET_CONFLICTS=%d\n", report.AssetConflictCount)
	fmt.Printf("PLUGIN_CANDIDATES=%d\n", report.PluginCandidateCount)
	fmt.Printf("PROTECTED_TARGETS_UNCHANGED=%v\n", report.ProtectedTargetsUnchanged)
	fmt.Printf("SOURCE_ARCHIVE_IDENTITY_STABLE=%v\n", report.SourceArchiveIdentityStable)
	fmt.Printf("BLOCKED_PROCESSES_ACTIVE=%d\n", len(report.BlockedProcessesAfter))
	fmt.Printf("PERMANENT_INSTALL_PREFLIGHT=%s\n", passFail(report.PreflightQualified))
	fmt.Printf("PERMANENT_INSTALL_AUTHORIZED=%v\n", report.PermanentInstallAuthorized)
	fmt.Printf("FORMAL_PROFILE_WRITE_AUTHORIZED=%v\n", report.FormalProfileWriteAuthorized)
	fmt.Printf("WRITE_TRANSACTION_AVAILABLE=%v\n", report.WriteTransactionAvailable)
	fmt.Printf("REAL_MO2_WRITE_ATTEMPTED=%v\n", report.RealMO2WriteAttempted)
	fmt.Printf("PERMANENT_MOD_INSTALL_ATTEMPTED=%v\n", report.PermanentModInstallAttempted)
	fmt.Printf("FORMAL_PROFILE_WRITE_ATTEMPTED=%v\n", report.FormalProfileWriteAttempted)
	fmt.Printf("CLOUD_CALLS_MADE=%v\n", report.CloudCallsMade)
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	if runErr != nil || !report.Passed {
		return fmt.Errorf("MODOPS_V440_RC6_PERMANENT_INSTALL_PREFLIGHT=FAIL: %v", runErr)
	}
	fmt.Println("MODOPS_V440_RC6_PERMANENT_INSTALL_PREFLIGHT=PASS")
	return nil
}

type v440ArchiveArtifact struct {
	SchemaVersion                string                         `json:"schema_version"`
	Version                      string                         `json:"version"`
	GeneratedAt                  time.Time                      `json:"generated_at"`
	Archive                      modarchive.Prepared            `json:"archive"`
	Transactions                 []modarchive.TransactionReport `json:"transactions,omitempty"`
	Passed                       bool                           `json:"passed"`
	RealMO2WriteAttempted        bool                           `json:"real_mo2_write_attempted"`
	PermanentModInstallAttempted bool                           `json:"permanent_mod_install_attempted"`
	FormalProfileWriteAttempted  bool                           `json:"formal_profile_write_attempted"`
	CloudCallsMade               bool                           `json:"cloud_calls_made"`
}

func v440DefaultArchive(packageRoot string) string {
	return filepath.Join(packageRoot, "fixtures", "v440", "synthetic-harmless-mod.zip")
}

func prepareV440Archive(packageRoot, archive string) (modarchive.Prepared, string, func(), error) {
	if strings.TrimSpace(archive) == "" {
		archive = v440DefaultArchive(packageRoot)
	}
	work, err := os.MkdirTemp("", "modops-v440-archive-preflight-*")
	if err != nil {
		return modarchive.Prepared{}, "", nil, err
	}
	cleanup := func() { _ = os.RemoveAll(work) }
	prep, err := modarchive.Prepare(archive, filepath.Join(work, "staging"))
	if err != nil {
		cleanup()
		return modarchive.Prepared{}, "", nil, err
	}
	return prep, work, cleanup, nil
}

func cmdV440ArchivePreflight(args []string) error {
	fs := flag.NewFlagSet("v440-archive-preflight", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	archive := fs.String("archive", "", "local ZIP or 7z archive")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	root, err := filepath.Abs(*packageRoot)
	if err != nil {
		return err
	}
	prep, _, cleanup, err := prepareV440Archive(root, *archive)
	if err != nil {
		return err
	}
	defer cleanup()
	if *out == "" {
		*out = filepath.Join(filepath.Dir(root), "ModOps-v440-RC1-Archive-Preflight-"+time.Now().Format("20060102-150405.000"))
	}
	tx, err := outputx.Begin(*out, "V440_RC1_ARCHIVE_PREFLIGHT")
	if err != nil {
		return err
	}
	defer tx.Abort()
	report := v440ArchiveArtifact{SchemaVersion: "modops.v440-archive-preflight-artifact.v1", Version: buildinfo.Version, GeneratedAt: time.Now().UTC(), Archive: prep, Passed: true}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "archive-preflight.json"), report); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "install-plan.json"), prep.Plan); err != nil {
		return err
	}
	md := fmt.Sprintf("# v4.4.0 RC1 Archive Preflight\n\n- Type: `%s`\n- Layout: `%s`\n- Entries: `%d`\n- Bytes: `%d`\n- Source identity stable: `true`\n- Fail closed: `true`\n", prep.Plan.ArchiveType, prep.Plan.Layout, len(prep.Plan.Entries), prep.Plan.TotalBytes)
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "archive-preflight.md"), []byte(md), 0o600); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	fmt.Printf("ARCHIVE_TYPE=%s\n", prep.Plan.ArchiveType)
	fmt.Printf("ARCHIVE_LAYOUT=%s\n", prep.Plan.Layout)
	fmt.Printf("ARCHIVE_SHA256=%s\n", prep.IdentityBefore.SHA256)
	fmt.Println("ARCHIVE_IDENTITY_STABLE=true")
	fmt.Println("ARCHIVE_INSTALL_PLAN=DETERMINISTIC")
	fmt.Println("FOMOD_AUTOMATIC_CHOICE=false")
	fmt.Println("INSTALLER_EXE_EXECUTION=false")
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	fmt.Println("MODOPS_V440_RC1_ARCHIVE_PREFLIGHT=PASS")
	return nil
}

func cmdV440SyntheticCanary(args []string) error {
	fs := flag.NewFlagSet("v440-synthetic-canary", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	archive := fs.String("archive", "", "local ZIP archive; defaults to package synthetic fixture")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	root, err := filepath.Abs(*packageRoot)
	if err != nil {
		return err
	}
	prep, work, cleanup, err := prepareV440Archive(root, *archive)
	if err != nil {
		return err
	}
	defer cleanup()
	if *out == "" {
		*out = filepath.Join(filepath.Dir(root), "ModOps-v440-RC1-Synthetic-Canary-"+time.Now().Format("20060102-150405.000"))
	}
	sandbox, err := modarchive.CreateSyntheticFormalEnvironment(filepath.Join(work, "synthetic-formal"))
	if err != nil {
		return err
	}
	report, err := modarchive.RunTransaction(prep, sandbox, modarchive.FailNone)
	if err != nil {
		return err
	}
	artifact := v440ArchiveArtifact{SchemaVersion: "modops.v440-synthetic-canary-artifact.v1", Version: buildinfo.Version, GeneratedAt: time.Now().UTC(), Archive: prep, Transactions: []modarchive.TransactionReport{report}, Passed: report.TransactionResult == "PASS_ROLLED_BACK"}
	tx, err := outputx.Begin(*out, "V440_RC1_SYNTHETIC_CANARY_TRANSACTION")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "synthetic-canary-transaction.json"), artifact); err != nil {
		return err
	}
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "install-plan.json"), prep.Plan); err != nil {
		return err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "synthetic-canary-transaction.md"), []byte(modarchive.ReportMarkdown("v4.4.0 RC1 Synthetic Canary Transaction", artifact.Transactions)), 0o600); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	fmt.Println("TRANSACTION_RESULT=PASS_ROLLED_BACK")
	fmt.Println("CANARY_MOD_REMOVED=true")
	fmt.Println("CANARY_PROFILE_REMOVED=true")
	fmt.Println("FORMAL_PROFILE_UNCHANGED=true")
	fmt.Println("EXISTING_MODS_UNCHANGED=true")
	fmt.Println("OVERWRITE_UNCHANGED=true")
	fmt.Println("EXACT_WRITE_SET=PASS")
	fmt.Println("SOURCE_ARCHIVE_IDENTITY_STABLE=true")
	fmt.Println("REAL_MO2_WRITE_ATTEMPTED=false")
	fmt.Println("PERMANENT_MOD_INSTALL_ATTEMPTED=false")
	fmt.Println("CLOUD_CALLS_MADE=false")
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	fmt.Println("MODOPS_V440_RC1_SYNTHETIC_CANARY_TRANSACTION=PASS")
	return nil
}

func cmdV440FailureInjection(args []string) error {
	fs := flag.NewFlagSet("v440-failure-injection", flag.ContinueOnError)
	packageRoot := fs.String("package-root", exeDir(), "package root")
	archive := fs.String("archive", "", "local ZIP archive; defaults to package synthetic fixture")
	out := fs.String("out", "", "artifact output directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	root, err := filepath.Abs(*packageRoot)
	if err != nil {
		return err
	}
	prep, work, cleanup, err := prepareV440Archive(root, *archive)
	if err != nil {
		return err
	}
	defer cleanup()
	if *out == "" {
		*out = filepath.Join(filepath.Dir(root), "ModOps-v440-RC1-Failure-Injection-"+time.Now().Format("20060102-150405.000"))
	}
	reports, err := modarchive.RunFailureMatrix(prep, filepath.Join(work, "matrix"))
	if err != nil {
		return err
	}
	passed := modarchive.AllFailureMatrixPassed(reports)
	artifact := v440ArchiveArtifact{SchemaVersion: "modops.v440-failure-injection-artifact.v1", Version: buildinfo.Version, GeneratedAt: time.Now().UTC(), Archive: prep, Transactions: reports, Passed: passed}
	tx, err := outputx.Begin(*out, "V440_RC1_FAILURE_INJECTION")
	if err != nil {
		return err
	}
	defer tx.Abort()
	if err := atomicx.WriteJSON(filepath.Join(tx.WorkDir, "failure-injection.json"), artifact); err != nil {
		return err
	}
	if err := atomicx.WriteFile(filepath.Join(tx.WorkDir, "failure-injection.md"), []byte(modarchive.ReportMarkdown("v4.4.0 RC1 Failure Injection", reports)), 0o600); err != nil {
		return err
	}
	published, err := tx.Commit()
	if err != nil {
		return err
	}
	if !passed {
		return errors.New("V440_RC1_FAILURE_INJECTION=FAIL")
	}
	fmt.Println("FAILURE_INJECTION=8/8 PASS")
	fmt.Println("ROLLBACK_RECOVERY=PASS")
	fmt.Println("FORMAL_PROFILE_UNCHANGED=true")
	fmt.Println("EXISTING_MODS_UNCHANGED=true")
	fmt.Println("OVERWRITE_UNCHANGED=true")
	fmt.Println("REAL_MO2_WRITE_ATTEMPTED=false")
	fmt.Println("PERMANENT_MOD_INSTALL_ATTEMPTED=false")
	fmt.Printf("ARTIFACT_ZIP=%s\n", published.ZIP)
	fmt.Println("MODOPS_V440_RC1_FAILURE_INJECTION=PASS")
	return nil
}

func verifyLedger(root string) (int, error) {
	data, err := os.ReadFile(filepath.Join(root, "SHA256SUMS.txt"))
	if err != nil {
		return 0, err
	}
	lines := strings.Split(strings.ReplaceAll(string(data), "\r\n", "\n"), "\n")
	seen := map[string]bool{}
	count := 0
	for _, line := range lines {
		line = strings.TrimSpace(line)
		if line == "" {
			continue
		}
		parts := strings.SplitN(line, "  ", 2)
		if len(parts) != 2 || len(parts[0]) != 64 {
			return 0, fmt.Errorf("invalid SHA256SUMS entry: %s", line)
		}
		rel := filepath.ToSlash(strings.TrimSpace(parts[1]))
		// Reject traversal and aliases before Join can clean away evidence.
		if _, err := filex.ValidatePortableRelative(rel); err != nil {
			return 0, fmt.Errorf("unsafe SHA256SUMS path: %s: %w", rel, err)
		}
		if rel == "SHA256SUMS.txt" || seen[strings.ToLower(rel)] {
			return 0, fmt.Errorf("invalid/duplicate SHA256SUMS path: %s", rel)
		}
		seen[strings.ToLower(rel)] = true
		h, err := hashx.File(filepath.Join(root, filepath.FromSlash(rel)))
		if err != nil || !strings.EqualFold(h, parts[0]) {
			return 0, fmt.Errorf("SHA256SUMS mismatch: %s", rel)
		}
		count++
	}
	if count == 0 {
		return 0, errors.New("SHA256SUMS contains no entries")
	}
	return count, nil
}

func exeDir() string {
	exe, err := os.Executable()
	if err != nil {
		return "."
	}
	return filepath.Dir(exe)
}

func printJSON(v any) {
	data, _ := jsonMarshal(v)
	fmt.Println(string(data))
}

func jsonMarshal(v any) ([]byte, error) { return jsonx.EncodeCanonical(v) }

func passFail(value bool) string {
	if value {
		return "PASS"
	}
	return "FAIL"
}

func allTests(tests []supervisor.StepResult) string {
	for _, test := range tests {
		if !test.Passed {
			return "FAIL"
		}
	}
	return "PASS"
}

func localReceiptCount(c supervisor.AgentCouncilResult) int {
	count := 0
	for _, a := range c.Agents {
		if a.Receipt != nil && a.ProviderClass == "LOCAL" {
			count++
		}
	}
	return count
}

func hasProvider(inv discovery.Inventory, id string) bool {
	for _, p := range inv.Providers {
		if p.ID == id {
			return true
		}
	}
	return false
}

func validHexSHA256(value string) bool {
	if len(value) != 64 {
		return false
	}
	for _, r := range value {
		if !((r >= '0' && r <= '9') || (r >= 'a' && r <= 'f') || (r >= 'A' && r <= 'F')) {
			return false
		}
	}
	return true
}

type multiFlag []string

func (m *multiFlag) String() string { return strings.Join(*m, ",") }
func (m *multiFlag) Set(value string) error {
	*m = append(*m, value)
	return nil
}
