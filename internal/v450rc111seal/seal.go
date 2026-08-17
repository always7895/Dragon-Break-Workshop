package v450rc111seal

import (
	"errors"
	"fmt"
	"path/filepath"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/v450rc111event62"
)

const PolicyRelativePath = "config/v450-rc11.1-event62-seal-policy.json"

type Policy struct {
	SchemaVersion                          string `json:"schema_version"`
	Candidate                              string `json:"candidate"`
	Event                                  int    `json:"event"`
	Classification                         string `json:"classification"`
	EvidenceContractRelativePath           string `json:"evidence_contract_relative_path"`
	ProposedEvidenceRelativePath           string `json:"proposed_evidence_relative_path"`
	ProposedLockRelativePath               string `json:"proposed_lock_relative_path"`
	SealReviewMode                         string `json:"seal_review_mode"`
	HumanAuthorizationRequiredAfterSeal    bool   `json:"human_authorization_required_after_seal"`
	ProductionAuthorizationGateAuthorized  bool   `json:"production_authorization_gate_authorized"`
	ProductionFormalProfileWriteAuthorized bool   `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool   `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized            bool   `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized               bool   `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                   bool   `json:"cloud_calls_authorized"`
}

type EvidenceRef struct {
	RelativePath string `json:"relative_path"`
	SizeBytes    int64  `json:"size_bytes"`
	SHA256       string `json:"sha256"`
}

type LockExpected struct {
	ManifestMember                     string `json:"manifest_member"`
	QualificationReportMember          string `json:"qualification_report_member"`
	AcceptanceMember                   string `json:"acceptance_member"`
	QualificationReportSHA256          string `json:"qualification_report_sha256"`
	Phase                              string `json:"phase"`
	QualificationMode                  string `json:"qualification_mode"`
	TestExecutorState                  string `json:"test_executor_state"`
	ProtectedTargetsUnchanged          bool   `json:"protected_targets_unchanged"`
	HumanAuthorizationArtifactAccepted bool   `json:"human_authorization_artifact_accepted"`
}

type LockCandidate struct {
	SchemaVersion                          string       `json:"schema_version"`
	AcceptedCandidate                      string       `json:"accepted_candidate"`
	Classification                         string       `json:"classification"`
	Event                                  int          `json:"event"`
	AcceptanceSealed                       bool         `json:"acceptance_sealed"`
	Evidence                               EvidenceRef  `json:"evidence"`
	Expected                               LockExpected `json:"expected"`
	ProductionAuthorizationGateAuthorized  bool         `json:"production_authorization_gate_authorized"`
	ProductionFormalProfileWriteAuthorized bool         `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool         `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized            bool         `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized               bool         `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                   bool         `json:"cloud_calls_authorized"`
}

type Proposal struct {
	SchemaVersion                          string        `json:"schema_version"`
	Version                                string        `json:"version"`
	GeneratedAt                            time.Time     `json:"generated_at"`
	Passed                                 bool          `json:"passed"`
	Classification                         string        `json:"classification"`
	Candidate                              string        `json:"candidate"`
	Event                                  int           `json:"event"`
	EvidenceVerified                       bool          `json:"evidence_verified"`
	EvidenceSHA256                         string        `json:"evidence_sha256"`
	EvidenceSizeBytes                      int64         `json:"evidence_size_bytes"`
	QualificationReportSHA256              string        `json:"qualification_report_sha256"`
	QualificationMode                      string        `json:"qualification_mode"`
	ProtectedTargetsUnchanged              bool          `json:"protected_targets_unchanged"`
	SealReviewMode                         string        `json:"seal_review_mode"`
	AcceptanceSealed                       bool          `json:"acceptance_sealed"`
	LockCandidateCommitted                 bool          `json:"lock_candidate_committed"`
	ProposedEvidenceRelativePath           string        `json:"proposed_evidence_relative_path"`
	ProposedLockRelativePath               string        `json:"proposed_lock_relative_path"`
	HumanAuthorizationRequiredAfterSeal    bool          `json:"human_authorization_required_after_seal"`
	HumanAuthorizationArtifactAccepted     bool          `json:"human_authorization_artifact_accepted"`
	ProductionCommitCommandAvailable       bool          `json:"production_commit_command_available"`
	ProductionAuthorizationGateAuthorized  bool          `json:"production_authorization_gate_authorized"`
	ProductionFormalProfileWriteAuthorized bool          `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool          `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized            bool          `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized               bool          `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                   bool          `json:"cloud_calls_authorized"`
	NextGate                               string        `json:"next_gate"`
	LockCandidate                          LockCandidate `json:"lock_candidate"`
}

func LoadPolicy(root string) (Policy, error) {
	var p Policy
	data, err := jsonx.ReadFileBytes(filepath.Join(root, filepath.FromSlash(PolicyRelativePath)), 64<<10)
	if err != nil {
		return Policy{}, fmt.Errorf("read Event 62 seal policy: %w", err)
	}
	if err := jsonx.DecodeOneUnique(data, &p, true, true); err != nil {
		return Policy{}, fmt.Errorf("decode Event 62 seal policy: %w", err)
	}
	if p.SchemaVersion != "modops.v450-rc11.1-event62-seal-policy.v1" || p.Candidate != "0.2.0-preview.4.5.0.rc.11.1" || p.Event != 62 || p.Classification != "EVENT62_RC11_1_WINDOWS_COMMIT_PATH_QUALIFICATION_ACCEPTED" {
		return Policy{}, errors.New("Event 62 seal policy identity mismatch")
	}
	if p.EvidenceContractRelativePath != v450rc111event62.ContractRelativePath || p.ProposedEvidenceRelativePath != "fixtures/v450-rc11.1-event62/ModOps-v450-RC11.1-Windows-Acceptance-Event62.zip" || p.ProposedLockRelativePath != "config/v450-rc11.1-windows-acceptance-lock.json" || p.SealReviewMode != "READ_ONLY_PROPOSAL_NO_PACKAGE_MUTATION" || !p.HumanAuthorizationRequiredAfterSeal {
		return Policy{}, errors.New("Event 62 seal policy path/mode mismatch")
	}
	if p.ProductionAuthorizationGateAuthorized || p.ProductionFormalProfileWriteAuthorized || p.ProductionModActivationAuthorized || p.LootCandidateSortAuthorized || p.LoadOrderApplyAuthorized || p.CloudCallsAuthorized {
		return Policy{}, errors.New("Event 62 seal policy grants prohibited capability")
	}
	return p, nil
}

func Review(root, evidencePath, version string) (Proposal, error) {
	p, err := LoadPolicy(root)
	if err != nil {
		return Proposal{}, err
	}
	verified, err := v450rc111event62.Verify(root, evidencePath)
	if err != nil {
		return Proposal{}, fmt.Errorf("verify Event 62 evidence before seal review: %w", err)
	}
	if !verified.Passed || verified.AcceptanceSealed || verified.HumanAuthorizationArtifactAccepted || verified.ProductionFormalProfileWriteAuthorized || verified.ProductionModActivationAuthorized {
		return Proposal{}, errors.New("Event 62 verified evidence crossed seal/authorization boundary")
	}
	contract, err := v450rc111event62.LoadContract(root)
	if err != nil {
		return Proposal{}, err
	}
	lock := LockCandidate{
		SchemaVersion:     "modops.v450-rc11.1-windows-acceptance-lock.v1",
		AcceptedCandidate: p.Candidate,
		Classification:    p.Classification,
		Event:             p.Event,
		AcceptanceSealed:  true,
		Evidence: EvidenceRef{
			RelativePath: p.ProposedEvidenceRelativePath,
			SizeBytes:    verified.EvidenceSizeBytes,
			SHA256:       strings.ToUpper(verified.EvidenceSHA256),
		},
		Expected: LockExpected{
			ManifestMember:                     contract.ManifestMember,
			QualificationReportMember:          contract.QualificationReportMember,
			AcceptanceMember:                   contract.AcceptanceMember,
			QualificationReportSHA256:          strings.ToUpper(verified.QualificationReportSHA256),
			Phase:                              contract.Phase,
			QualificationMode:                  contract.QualificationMode,
			TestExecutorState:                  contract.ExpectedExecutorState,
			ProtectedTargetsUnchanged:          true,
			HumanAuthorizationArtifactAccepted: false,
		},
		ProductionAuthorizationGateAuthorized:  false,
		ProductionFormalProfileWriteAuthorized: false,
		ProductionModActivationAuthorized:      false,
		LootCandidateSortAuthorized:            false,
		LoadOrderApplyAuthorized:               false,
		CloudCallsAuthorized:                   false,
	}
	return Proposal{
		SchemaVersion:                          "modops.v450-rc11.1-event62-seal-proposal.v1",
		Version:                                version,
		GeneratedAt:                            time.Now().UTC(),
		Passed:                                 true,
		Classification:                         "EVENT62_RC11_1_WINDOWS_ACCEPTANCE_READY_FOR_EXACT_SOURCE_SEAL_REVIEW",
		Candidate:                              p.Candidate,
		Event:                                  p.Event,
		EvidenceVerified:                       true,
		EvidenceSHA256:                         strings.ToUpper(verified.EvidenceSHA256),
		EvidenceSizeBytes:                      verified.EvidenceSizeBytes,
		QualificationReportSHA256:              strings.ToUpper(verified.QualificationReportSHA256),
		QualificationMode:                      verified.QualificationMode,
		ProtectedTargetsUnchanged:              verified.ProtectedTargetsUnchanged,
		SealReviewMode:                         p.SealReviewMode,
		AcceptanceSealed:                       false,
		LockCandidateCommitted:                 false,
		ProposedEvidenceRelativePath:           p.ProposedEvidenceRelativePath,
		ProposedLockRelativePath:               p.ProposedLockRelativePath,
		HumanAuthorizationRequiredAfterSeal:    true,
		HumanAuthorizationArtifactAccepted:     false,
		ProductionCommitCommandAvailable:       false,
		ProductionAuthorizationGateAuthorized:  false,
		ProductionFormalProfileWriteAuthorized: false,
		ProductionModActivationAuthorized:      false,
		LootCandidateSortAuthorized:            false,
		LoadOrderApplyAuthorized:               false,
		CloudCallsAuthorized:                   false,
		NextGate:                               "COMMIT_EXACT_EVENT62_EVIDENCE_AND_LOCK_IN_A_FUTURE_REVISION_AFTER_REVIEW;_THEN_REQUIRE_SEPARATE_HUMAN_AUTHORIZATION_ARTIFACT",
		LockCandidate:                          lock,
	}, nil
}
