package v450rc111seal

import (
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/v450rc111event62"
)

const CommittedLockRelativePath = "config/v450-rc11.1-windows-acceptance-lock.json"

type CommittedAcceptance struct {
	Lock     LockCandidate
	Evidence v450rc111event62.Result
}

func VerifyCommitted(root string) (CommittedAcceptance, error) {
	policy, err := LoadPolicy(root)
	if err != nil {
		return CommittedAcceptance{}, err
	}
	contract, err := v450rc111event62.LoadContract(root)
	if err != nil {
		return CommittedAcceptance{}, err
	}
	if policy.ProposedLockRelativePath != CommittedLockRelativePath {
		return CommittedAcceptance{}, errors.New("Event 62 committed lock path does not match seal policy")
	}

	var lock LockCandidate
	data, err := jsonx.ReadFileBytes(filepath.Join(root, filepath.FromSlash(CommittedLockRelativePath)), 64<<10)
	if err != nil {
		return CommittedAcceptance{}, fmt.Errorf("read committed Event 62 acceptance lock: %w", err)
	}
	if err := jsonx.DecodeOneUnique(data, &lock, true, true); err != nil {
		return CommittedAcceptance{}, fmt.Errorf("decode committed Event 62 acceptance lock: %w", err)
	}
	if lock.SchemaVersion != "modops.v450-rc11.1-windows-acceptance-lock.v1" || lock.AcceptedCandidate != policy.Candidate || lock.Classification != policy.Classification || lock.Event != policy.Event || !lock.AcceptanceSealed {
		return CommittedAcceptance{}, errors.New("committed Event 62 acceptance lock identity mismatch")
	}
	if lock.Evidence.RelativePath != policy.ProposedEvidenceRelativePath || lock.Evidence.SizeBytes <= 0 || strings.TrimSpace(lock.Evidence.SHA256) == "" {
		return CommittedAcceptance{}, errors.New("committed Event 62 acceptance lock evidence reference mismatch")
	}
	if lock.Expected.ManifestMember != contract.ManifestMember || lock.Expected.QualificationReportMember != contract.QualificationReportMember || lock.Expected.AcceptanceMember != contract.AcceptanceMember || lock.Expected.Phase != contract.Phase || lock.Expected.QualificationMode != contract.QualificationMode || lock.Expected.TestExecutorState != contract.ExpectedExecutorState || !lock.Expected.ProtectedTargetsUnchanged || lock.Expected.HumanAuthorizationArtifactAccepted {
		return CommittedAcceptance{}, errors.New("committed Event 62 acceptance lock expected-state mismatch")
	}
	if lock.ProductionAuthorizationGateAuthorized || lock.ProductionFormalProfileWriteAuthorized || lock.ProductionModActivationAuthorized || lock.LootCandidateSortAuthorized || lock.LoadOrderApplyAuthorized || lock.CloudCallsAuthorized {
		return CommittedAcceptance{}, errors.New("committed Event 62 acceptance lock grants prohibited capability")
	}

	evidencePath := filepath.Join(root, filepath.FromSlash(lock.Evidence.RelativePath))
	verified, err := v450rc111event62.Verify(root, evidencePath)
	if err != nil {
		return CommittedAcceptance{}, fmt.Errorf("verify committed Event 62 evidence: %w", err)
	}
	if !verified.Passed || verified.AcceptanceSealed || verified.HumanAuthorizationArtifactAccepted || verified.ProductionFormalProfileWriteAuthorized || verified.ProductionModActivationAuthorized {
		return CommittedAcceptance{}, errors.New("committed Event 62 evidence verification crossed authorization boundary")
	}
	if verified.Candidate != lock.AcceptedCandidate || verified.Event != lock.Event || verified.EvidenceSizeBytes != lock.Evidence.SizeBytes || !strings.EqualFold(verified.EvidenceSHA256, lock.Evidence.SHA256) || !strings.EqualFold(verified.QualificationReportSHA256, lock.Expected.QualificationReportSHA256) || verified.QualificationMode != lock.Expected.QualificationMode || !verified.ProtectedTargetsUnchanged {
		return CommittedAcceptance{}, errors.New("committed Event 62 acceptance lock is not byte-bound to verified evidence")
	}
	return CommittedAcceptance{Lock: lock, Evidence: verified}, nil
}

func VerifyCommittedIfPresent(root string) (CommittedAcceptance, bool, error) {
	p := filepath.Join(root, filepath.FromSlash(CommittedLockRelativePath))
	if _, err := os.Stat(p); err != nil {
		if errors.Is(err, os.ErrNotExist) {
			return CommittedAcceptance{}, false, nil
		}
		return CommittedAcceptance{}, false, fmt.Errorf("stat committed Event 62 acceptance lock: %w", err)
	}
	r, err := VerifyCommitted(root)
	if err != nil {
		return CommittedAcceptance{}, true, err
	}
	return r, true, nil
}
