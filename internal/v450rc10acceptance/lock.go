package v450rc10acceptance

import (
	"archive/zip"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strings"

	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

type Lock struct {
	SchemaVersion     string `json:"schema_version"`
	AcceptedCandidate string `json:"accepted_candidate"`
	Classification    string `json:"classification"`
	Event             int    `json:"event"`
	Evidence          struct {
		RelativePath string `json:"relative_path"`
		SizeBytes    int64  `json:"size_bytes"`
		SHA256       string `json:"sha256"`
	} `json:"evidence"`
	Expected struct {
		ReportMember          string `json:"report_member"`
		ScenarioCount         int    `json:"scenario_count"`
		ScenariosPassed       int    `json:"scenarios_passed"`
		RecoveryUsedScenarios int    `json:"recovery_used_scenarios"`
		Phase                 string `json:"phase"`
	} `json:"expected"`
	CommitPathQualificationAuthorized      bool `json:"commit_path_qualification_authorized"`
	RC10RerunAuthorized                    bool `json:"rc10_rerun_authorized"`
	RecoveryRerunAuthorized                bool `json:"recovery_rerun_authorized"`
	SyntheticCandidateRerunAuthorized      bool `json:"synthetic_candidate_rerun_authorized"`
	ModlistRerunAuthorized                 bool `json:"modlist_rerun_authorized"`
	ProductionFormalProfileWriteAuthorized bool `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized            bool `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized               bool `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                   bool `json:"cloud_calls_authorized"`
}

type Matrix struct {
	SchemaVersion                          string `json:"schema_version"`
	Version                                string `json:"version"`
	Passed                                 bool   `json:"passed"`
	Phase                                  string `json:"phase"`
	ScenarioCount                          int    `json:"scenario_count"`
	ScenariosPassed                        int    `json:"scenarios_passed"`
	RecoveryUsedScenarios                  int    `json:"recovery_used_scenarios"`
	AllExpectedFailuresRolledBack          bool   `json:"all_expected_failures_rolled_back"`
	AllTargetPreflightLocksMatched         bool   `json:"all_target_preflight_locks_matched"`
	AllRC8AcceptanceParentLocksMatched     bool   `json:"all_rc8_acceptance_parent_locks_matched"`
	AllMO2WriteSetsWithinAllowed           bool   `json:"all_mo2_write_sets_within_allowed"`
	AllSourceIdentitiesStable              bool   `json:"all_source_identities_stable"`
	AllCanaryArtifactsRemoved              bool   `json:"all_canary_artifacts_removed"`
	AllRecoveryArtifactsRemoved            bool   `json:"all_recovery_artifacts_removed"`
	AllProtectedTargetsUnchanged           bool   `json:"all_protected_targets_unchanged"`
	ProductionCandidateInstallAuthorized   bool   `json:"production_candidate_install_authorized"`
	ProductionFormalProfileWriteAuthorized bool   `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool   `json:"production_mod_activation_authorized"`
	LootCandidateSortExecuted              bool   `json:"loot_candidate_sort_executed"`
	LoadOrderApplied                       bool   `json:"load_order_applied"`
	CloudCallsMade                         bool   `json:"cloud_calls_made"`
}

type Result struct {
	Passed                                 bool   `json:"passed"`
	Classification                         string `json:"classification"`
	AcceptedCandidate                      string `json:"accepted_candidate"`
	Event                                  int    `json:"event"`
	EvidenceSHA256                         string `json:"evidence_sha256"`
	EvidenceSizeBytes                      int64  `json:"evidence_size_bytes"`
	ScenarioCount                          int    `json:"scenario_count"`
	ScenariosPassed                        int    `json:"scenarios_passed"`
	RecoveryUsedScenarios                  int    `json:"recovery_used_scenarios"`
	ProtectedTargetsUnchanged              bool   `json:"protected_targets_unchanged"`
	CommitPathQualificationAuthorized      bool   `json:"commit_path_qualification_authorized"`
	ProductionFormalProfileWriteAuthorized bool   `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool   `json:"production_mod_activation_authorized"`
}

func Verify(root string) (Result, Matrix, error) {
	var l Lock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-rc10-windows-acceptance-lock.json"), 1<<20, &l, true); err != nil {
		return Result{}, Matrix{}, err
	}
	if l.SchemaVersion != "modops.v450-rc10-windows-acceptance-lock.v1" || l.AcceptedCandidate != "0.2.0-preview.4.5.0.rc.10" || l.Event != 61 || !l.CommitPathQualificationAuthorized {
		return Result{}, Matrix{}, errors.New("RC10 acceptance lock identity mismatch")
	}
	if l.RC10RerunAuthorized || l.RecoveryRerunAuthorized || l.SyntheticCandidateRerunAuthorized || l.ModlistRerunAuthorized || l.ProductionFormalProfileWriteAuthorized || l.ProductionModActivationAuthorized || l.LootCandidateSortAuthorized || l.LoadOrderApplyAuthorized || l.CloudCallsAuthorized {
		return Result{}, Matrix{}, errors.New("RC10 acceptance capability boundary mismatch")
	}
	p := filepath.Join(root, filepath.FromSlash(l.Evidence.RelativePath))
	info, err := os.Stat(p)
	if err != nil {
		return Result{}, Matrix{}, err
	}
	if info.Size() != l.Evidence.SizeBytes {
		return Result{}, Matrix{}, errors.New("RC10 acceptance evidence size mismatch")
	}
	h, err := hashx.FileStable(p, 3)
	if err != nil {
		return Result{}, Matrix{}, err
	}
	if !strings.EqualFold(h.SHA256, l.Evidence.SHA256) {
		return Result{}, Matrix{}, errors.New("RC10 acceptance evidence SHA mismatch")
	}
	zr, err := zip.OpenReader(p)
	if err != nil {
		return Result{}, Matrix{}, err
	}
	defer zr.Close()
	var report []byte
	seen := map[string]bool{}
	for _, f := range zr.File {
		n := filepath.ToSlash(f.Name)
		k := strings.ToLower(n)
		if seen[k] {
			return Result{}, Matrix{}, fmt.Errorf("duplicate RC10 evidence member: %s", n)
		}
		seen[k] = true
		if strings.HasPrefix(n, "/") || strings.Contains(n, "../") {
			return Result{}, Matrix{}, fmt.Errorf("unsafe RC10 evidence member: %s", n)
		}
		if n == l.Expected.ReportMember {
			rc, e := f.Open()
			if e != nil {
				return Result{}, Matrix{}, e
			}
			report, e = io.ReadAll(io.LimitReader(rc, 1<<20))
			rc.Close()
			if e != nil {
				return Result{}, Matrix{}, e
			}
		}
	}
	if len(seen) != 8 || len(report) == 0 {
		return Result{}, Matrix{}, errors.New("RC10 evidence member set mismatch")
	}
	if err := jsonx.ValidateUniqueObjectKeys(report, true); err != nil {
		return Result{}, Matrix{}, err
	}
	var m Matrix
	if err := json.Unmarshal(report, &m); err != nil {
		return Result{}, Matrix{}, err
	}
	if m.SchemaVersion != "modops.v450-formal-activation-failure-matrix.v1" || m.Version != l.AcceptedCandidate || !m.Passed || m.Phase != l.Expected.Phase || m.ScenarioCount != l.Expected.ScenarioCount || m.ScenariosPassed != l.Expected.ScenariosPassed || m.RecoveryUsedScenarios != l.Expected.RecoveryUsedScenarios {
		return Result{}, Matrix{}, errors.New("RC10 accepted matrix identity mismatch")
	}
	if !m.AllExpectedFailuresRolledBack || !m.AllTargetPreflightLocksMatched || !m.AllRC8AcceptanceParentLocksMatched || !m.AllMO2WriteSetsWithinAllowed || !m.AllSourceIdentitiesStable || !m.AllCanaryArtifactsRemoved || !m.AllRecoveryArtifactsRemoved || !m.AllProtectedTargetsUnchanged {
		return Result{}, Matrix{}, errors.New("RC10 accepted rollback/protection mismatch")
	}
	if m.ProductionCandidateInstallAuthorized || m.ProductionFormalProfileWriteAuthorized || m.ProductionModActivationAuthorized || m.LootCandidateSortExecuted || m.LoadOrderApplied || m.CloudCallsMade {
		return Result{}, Matrix{}, errors.New("RC10 accepted production boundary mismatch")
	}
	r := Result{Passed: true, Classification: l.Classification, AcceptedCandidate: l.AcceptedCandidate, Event: l.Event, EvidenceSHA256: strings.ToUpper(h.SHA256), EvidenceSizeBytes: info.Size(), ScenarioCount: m.ScenarioCount, ScenariosPassed: m.ScenariosPassed, RecoveryUsedScenarios: m.RecoveryUsedScenarios, ProtectedTargetsUnchanged: true, CommitPathQualificationAuthorized: true, ProductionFormalProfileWriteAuthorized: false, ProductionModActivationAuthorized: false}
	return r, m, nil
}
