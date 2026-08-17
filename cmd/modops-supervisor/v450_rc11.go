package main

import (
	"errors"
	"flag"
	"fmt"
	"path/filepath"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/atomicx"
	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/v450rc10acceptance"
	"skyrimmodops/supervisor/internal/v450rc11failure"
)

type v450RC11CommitPathQualificationReport struct {
	SchemaVersion                          string    `json:"schema_version"`
	Version                                string    `json:"version"`
	GeneratedAt                            time.Time `json:"generated_at"`
	Passed                                 bool      `json:"passed"`
	Phase                                  string    `json:"phase"`
	ParentEvent                            int       `json:"parent_event"`
	ParentCandidate                        string    `json:"parent_candidate"`
	ParentEvidenceSHA256                   string    `json:"parent_evidence_sha256"`
	ParentAcceptanceLocked                 bool      `json:"parent_acceptance_locked"`
	ParentScenarioCount                    int       `json:"parent_scenario_count"`
	ParentScenariosPassed                  int       `json:"parent_scenarios_passed"`
	ParentRecoveryUsedScenarios            int       `json:"parent_recovery_used_scenarios"`
	CommitPathModel                        string    `json:"commit_path_model"`
	CommitPathQualificationMode            string    `json:"commit_path_qualification_mode"`
	CommitExecutionAttempted               bool      `json:"commit_execution_attempted"`
	CommitExecutionAuthorized              bool      `json:"commit_execution_authorized"`
	FormalProfileWriteAttempted            bool      `json:"formal_profile_write_attempted"`
	ModActivationAttempted                 bool      `json:"mod_activation_attempted"`
	RC10RerunAttempted                     bool      `json:"rc10_rerun_attempted"`
	RecoveryRerunAttempted                 bool      `json:"recovery_rerun_attempted"`
	SyntheticCandidateRerunAttempted       bool      `json:"synthetic_candidate_rerun_attempted"`
	ModlistRerunAttempted                  bool      `json:"modlist_rerun_attempted"`
	ProtectedTargetsUnchanged              bool      `json:"protected_targets_unchanged"`
	ProductionFormalProfileWriteAuthorized bool      `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool      `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized            bool      `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized               bool      `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                   bool      `json:"cloud_calls_authorized"`
	NextGate                               string    `json:"next_gate"`
}

func cmdV450RC11StaticFailureRegressionVerify(args []string) error {
	fs := flag.NewFlagSet("v450-rc11-static-failure-regression-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	r, err := v450rc11failure.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(r)
	fmt.Println("V450_RC11_STATIC_FAILURE_REGRESSION=PASS")
	fmt.Println("V450_RC11_FAILURE_CLASSIFICATION=SUPERVISOR_POLICY_VERSION_PIN_DRIFT")
	fmt.Println("V450_RC11_TARGET_EXECUTION=PROHIBITED")
	return nil
}

func cmdV450RC10WindowsParentVerify(args []string) error {
	fs := flag.NewFlagSet("v450-rc10-windows-parent-verify", flag.ContinueOnError)
	root := fs.String("root", exeDir(), "package root")
	if err := fs.Parse(args); err != nil {
		return err
	}
	r, _, err := v450rc10acceptance.Verify(*root)
	if err != nil {
		return err
	}
	printJSON(r)
	fmt.Println("V450_RC10_WINDOWS_ACCEPTANCE_PARENT_LOCK=PASS")
	fmt.Println("V450_RC10_RERUN=PROHIBITED")
	return nil
}

func cmdV450FormalProfileActivationCommitPathQualify(args []string) error {
	if buildinfo.Version != "0.2.0-preview.4.5.0.rc.11.1" {
		return fmt.Errorf("RC11.1 commit-path qualification command is version-pinned and unavailable under %s", buildinfo.Version)
	}
	fs := flag.NewFlagSet("v450-formal-profile-activation-commit-path-qualify", flag.ContinueOnError)
	root := fs.String("package-root", exeDir(), "package root")
	out := fs.String("out", "", "optional package-local artifact directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	parent, matrix, err := v450rc10acceptance.Verify(*root)
	if err != nil {
		return fmt.Errorf("RC10 accepted parent: %w", err)
	}
	r := v450RC11CommitPathQualificationReport{
		SchemaVersion: "modops.v450-formal-activation-commit-path-qualification.v1",
		Version:       buildinfo.Version, GeneratedAt: time.Now().UTC(), Passed: true,
		Phase:       "FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION",
		ParentEvent: parent.Event, ParentCandidate: parent.AcceptedCandidate, ParentEvidenceSHA256: parent.EvidenceSHA256,
		ParentAcceptanceLocked: true, ParentScenarioCount: matrix.ScenarioCount, ParentScenariosPassed: matrix.ScenariosPassed, ParentRecoveryUsedScenarios: matrix.RecoveryUsedScenarios,
		CommitPathModel:             "ACCEPTED_RC8_ATOMIC_MODLIST_REPLACE_PLUS_RC10_FAILURE_RECOVERY_PROOF",
		CommitPathQualificationMode: "EVIDENCE_BOUND_READ_ONLY_NO_REEXECUTION",
		CommitExecutionAttempted:    false, CommitExecutionAuthorized: false, FormalProfileWriteAttempted: false, ModActivationAttempted: false,
		RC10RerunAttempted: false, RecoveryRerunAttempted: false, SyntheticCandidateRerunAttempted: false, ModlistRerunAttempted: false,
		ProtectedTargetsUnchanged: true, ProductionFormalProfileWriteAuthorized: false, ProductionModActivationAuthorized: false,
		LootCandidateSortAuthorized: false, LoadOrderApplyAuthorized: false, CloudCallsAuthorized: false,
		NextGate: "HUMAN_REVIEW_BEFORE_ANY_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION",
	}
	if !matrix.AllProtectedTargetsUnchanged || !matrix.AllExpectedFailuresRolledBack {
		return errors.New("RC10 evidence does not qualify commit path")
	}
	if strings.TrimSpace(*out) != "" {
		p := filepath.Join(*out, "formal-profile-activation-commit-path-qualification.json")
		if err := atomicx.WriteJSON(p, r); err != nil {
			return err
		}
		fmt.Printf("RC11_ARTIFACT=%s\n", p)
	}
	printJSON(r)
	fmt.Println("MODOPS_V450_RC11_1_FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION=PASS")
	fmt.Println("PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false")
	fmt.Println("MOD_ACTIVATION=false")
	fmt.Println("RC10_RERUN=PROHIBITED")
	fmt.Println("RECOVERY_RERUN=PROHIBITED")
	fmt.Println("SYNTHETIC_CANDIDATE_RERUN=PROHIBITED")
	fmt.Println("MODLIST_RERUN=PROHIBITED")
	return nil
}
