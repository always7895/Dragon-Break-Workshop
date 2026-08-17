package v450rc11failure

import (
	"errors"
	"os"
	"path/filepath"
	"strings"

	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

type Lock struct {
	SchemaVersion     string `json:"schema_version"`
	RejectedCandidate string `json:"rejected_candidate"`
	Classification    string `json:"classification"`
	Evidence          struct {
		RelativePath string `json:"relative_path"`
		SizeBytes    int64  `json:"size_bytes"`
		SHA256       string `json:"sha256"`
	} `json:"evidence"`
	TargetExecutionAuthorized              bool   `json:"target_execution_authorized"`
	ProductionFormalProfileWriteAuthorized bool   `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool   `json:"production_mod_activation_authorized"`
	SupersededBy                           string `json:"superseded_by"`
}

type Artifact struct {
	Filename  string `json:"filename"`
	SizeBytes int64  `json:"size_bytes"`
	SHA256    string `json:"sha256"`
}

type Evidence struct {
	SchemaVersion                      string   `json:"schema_version"`
	RejectedCandidate                  string   `json:"rejected_candidate"`
	Classification                     string   `json:"classification"`
	DetectedBy                         string   `json:"detected_by"`
	BuildinfoVersion                   string   `json:"buildinfo_version"`
	SupervisorPolicyVersion            string   `json:"supervisor_policy_version"`
	PowerShellPolicyVersion            string   `json:"powershell_policy_version"`
	SourceArtifact                     Artifact `json:"source_artifact"`
	DeliveryArtifact                   Artifact `json:"delivery_artifact"`
	WindowsTargetExecutionAttempted    bool     `json:"windows_target_execution_attempted"`
	ProtectedEnvironmentWriteAttempted bool     `json:"protected_environment_write_attempted"`
	RC10RerunAttempted                 bool     `json:"rc10_rerun_attempted"`
	RecoveryRerunAttempted             bool     `json:"recovery_rerun_attempted"`
	SyntheticCandidateRerunAttempted   bool     `json:"synthetic_candidate_rerun_attempted"`
	ModlistRerunAttempted              bool     `json:"modlist_rerun_attempted"`
	SupersededBy                       string   `json:"superseded_by"`
}

type Result struct {
	Passed            bool   `json:"passed"`
	RejectedCandidate string `json:"rejected_candidate"`
	Classification    string `json:"classification"`
	EvidenceSHA256    string `json:"evidence_sha256"`
	SupersededBy      string `json:"superseded_by"`
	TargetExecution   string `json:"target_execution"`
}

func Verify(root string) (Result, error) {
	var l Lock
	if err := jsonx.ReadFile(filepath.Join(root, "config", "v450-rc11-static-failure-lock.json"), 1<<20, &l, true); err != nil {
		return Result{}, err
	}
	if l.SchemaVersion != "modops.v450-rc11-static-failure-lock.v1" || l.RejectedCandidate != "0.2.0-preview.4.5.0.rc.11" || l.Classification != "SUPERVISOR_POLICY_VERSION_PIN_DRIFT" || l.SupersededBy != "0.2.0-preview.4.5.0.rc.11.1" {
		return Result{}, errors.New("RC11 static failure lock identity mismatch")
	}
	if l.TargetExecutionAuthorized || l.ProductionFormalProfileWriteAuthorized || l.ProductionModActivationAuthorized {
		return Result{}, errors.New("RC11 static failure capability boundary mismatch")
	}
	p := filepath.Join(root, filepath.FromSlash(l.Evidence.RelativePath))
	info, err := os.Stat(p)
	if err != nil {
		return Result{}, err
	}
	if info.Size() != l.Evidence.SizeBytes {
		return Result{}, errors.New("RC11 static failure evidence size mismatch")
	}
	h, err := hashx.FileStable(p, 3)
	if err != nil {
		return Result{}, err
	}
	if !strings.EqualFold(h.SHA256, l.Evidence.SHA256) {
		return Result{}, errors.New("RC11 static failure evidence SHA mismatch")
	}
	var e Evidence
	if err := jsonx.ReadFile(p, 1<<20, &e, true); err != nil {
		return Result{}, err
	}
	if e.SchemaVersion != "modops.v450-rc11-static-failure-evidence.v1" || e.RejectedCandidate != l.RejectedCandidate || e.Classification != l.Classification || e.DetectedBy != "POST_DELIVERY_SOURCE_LEVEL_AUDIT" || e.BuildinfoVersion != "0.2.0-preview.4.5.0.rc.11" || e.SupervisorPolicyVersion != "0.2.0-preview.4.5.0.rc.10" || e.PowerShellPolicyVersion != "0.2.0-preview.4.5.0.rc.10" || e.SupersededBy != l.SupersededBy {
		return Result{}, errors.New("RC11 static failure evidence identity mismatch")
	}
	if e.SourceArtifact.Filename != "Skyrim-ModOps-TW-v0.2.0-preview.4.5.0.rc.11-Formal-Profile-Activation-Commit-Path-Qualification-Source.zip" || e.SourceArtifact.SizeBytes != 1544214 || !strings.EqualFold(e.SourceArtifact.SHA256, "6842FC98502F72AA2C6DBD2B6595BF62B36AD21E357179A1CBD8CFA673247FEF") {
		return Result{}, errors.New("RC11 source artifact identity mismatch")
	}
	if e.DeliveryArtifact.Filename != "ModOps-v450-RC11-Formal-Activation-Commit-Path-Qualification-Delivery.zip" || e.DeliveryArtifact.SizeBytes != 1486802 || !strings.EqualFold(e.DeliveryArtifact.SHA256, "1BA252C94C0199C554A8D3ED1544BF4F92251E75D064293ABA0FAF64B01EEB40") {
		return Result{}, errors.New("RC11 delivery artifact identity mismatch")
	}
	if e.WindowsTargetExecutionAttempted || e.ProtectedEnvironmentWriteAttempted || e.RC10RerunAttempted || e.RecoveryRerunAttempted || e.SyntheticCandidateRerunAttempted || e.ModlistRerunAttempted {
		return Result{}, errors.New("RC11 static failure evidence execution boundary mismatch")
	}
	return Result{Passed: true, RejectedCandidate: l.RejectedCandidate, Classification: l.Classification, EvidenceSHA256: strings.ToUpper(h.SHA256), SupersededBy: l.SupersededBy, TargetExecution: "PROHIBITED"}, nil
}
