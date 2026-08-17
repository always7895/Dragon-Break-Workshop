package regression

import (
	"archive/zip"
	"bytes"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"strconv"
	"strings"

	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
)

type rc21FinalLock struct {
	SchemaVersion        string `json:"schema_version"`
	AcceptedVersion      string `json:"accepted_version"`
	FormalReleaseVersion string `json:"formal_release_version"`
	Runtime              struct {
		Filename string `json:"filename"`
		Size     int64  `json:"size"`
		SHA256   string `json:"sha256"`
	} `json:"runtime"`
	InstallerHF1Source struct {
		Filename string `json:"filename"`
		Size     int64  `json:"size"`
		SHA256   string `json:"sha256"`
	} `json:"installer_hf1_source"`
	FinalDelivery struct {
		Filename string `json:"filename"`
		Size     int64  `json:"size"`
		SHA256   string `json:"sha256"`
	} `json:"final_delivery"`
	Artifacts []struct {
		Kind     string `json:"kind"`
		Filename string `json:"filename"`
		Size     int64  `json:"size"`
		SHA256   string `json:"sha256"`
	} `json:"artifacts"`
	Acceptance struct {
		AutomaticDiscoveryPassed    bool `json:"automatic_discovery_passed"`
		ProviderMockQualified       int  `json:"provider_mock_qualified"`
		QualificationModesPassed    int  `json:"qualification_modes_passed"`
		OneModelLiveReceipts        int  `json:"one_model_live_receipts"`
		ThreeModelLiveReceipts      int  `json:"three_model_live_receipts"`
		ThreeModelIdentities        int  `json:"three_model_identities"`
		ThreeModelPassVotes         int  `json:"three_model_pass_votes"`
		ThreeModelRequiredAgreement int  `json:"three_model_required_agreement"`
		ProtectedUnchanged          bool `json:"protected_unchanged"`
		CurrentWorkInterference     bool `json:"current_work_interference"`
		CloudCallsMade              bool `json:"cloud_calls_made"`
		FormalWriteAttempted        bool `json:"formal_write_attempted"`
		InstallerHF1ExitCode        int  `json:"installer_hf1_exit_code"`
	} `json:"acceptance"`
}

// VerifyRC21FinalWindowsAcceptance pins the exact Windows evidence used to
// promote v4.3.0. Later versions are add-only and must not rewrite that accepted
// runtime history or weaken its no-cloud/no-formal-write boundaries.
func VerifyRC21FinalWindowsAcceptance(root string) error {
	lockPath := filepath.Join(root, "fixtures", "rc21", "final-windows-acceptance-lock.json")
	data, err := jsonx.ReadFileBytes(lockPath, 1<<20)
	if err != nil {
		return err
	}
	var lock rc21FinalLock
	if err := jsonx.DecodeOneUnique(data, &lock, true, true); err != nil {
		return err
	}
	if lock.SchemaVersion != "modops.rc21-final-windows-acceptance-lock.v1" || lock.AcceptedVersion != "0.2.0-preview.4.3.0.rc.21" || lock.FormalReleaseVersion != "0.2.0-preview.4.3.0" {
		return errors.New("RC21 final acceptance lock identity mismatch")
	}
	if len(lock.Artifacts) != 5 || !lock.Acceptance.AutomaticDiscoveryPassed || lock.Acceptance.ProviderMockQualified != 22 || lock.Acceptance.QualificationModesPassed != 7 ||
		lock.Acceptance.OneModelLiveReceipts != 3 || lock.Acceptance.ThreeModelLiveReceipts != 3 || lock.Acceptance.ThreeModelIdentities != 3 ||
		lock.Acceptance.ThreeModelPassVotes != 3 || lock.Acceptance.ThreeModelRequiredAgreement != 2 || !lock.Acceptance.ProtectedUnchanged ||
		lock.Acceptance.CurrentWorkInterference || lock.Acceptance.CloudCallsMade || lock.Acceptance.FormalWriteAttempted || lock.Acceptance.InstallerHF1ExitCode != 0 {
		return errors.New("RC21 final acceptance semantic lock mismatch")
	}
	if lock.Runtime.Size != 3326341 || !strings.EqualFold(lock.Runtime.SHA256, "4DA95275D2A70FC7D09470F386CBAFDCF1957D8E06314B35963642E7BDF12808") ||
		lock.InstallerHF1Source.Size != 415392 || !strings.EqualFold(lock.InstallerHF1Source.SHA256, "E6C828725B0276032C2EC5D41C782AE13D225DBDABFD9DAE4337D26A32F7752F") ||
		lock.FinalDelivery.Size != 7694985 || !strings.EqualFold(lock.FinalDelivery.SHA256, "E93E834314A2E3ADFB30F3B898B6E649473A2EA598F6A97BE8B14E475285E50F") {
		return errors.New("RC21 accepted runtime/source/final metadata mismatch")
	}

	paths := map[string]string{}
	seen := map[string]bool{}
	for _, artifact := range lock.Artifacts {
		if artifact.Filename == "" || artifact.Size <= 0 || len(artifact.SHA256) != 64 || seen[artifact.Kind] {
			return errors.New("RC21 acceptance artifact metadata is invalid")
		}
		seen[artifact.Kind] = true
		path := filepath.Join(root, "fixtures", "rc21", artifact.Filename)
		info, err := os.Stat(path)
		if err != nil {
			return err
		}
		if info.Size() != artifact.Size {
			return fmt.Errorf("RC21 %s artifact size mismatch", artifact.Kind)
		}
		h, err := hashx.File(path)
		if err != nil {
			return err
		}
		if !strings.EqualFold(h, artifact.SHA256) {
			return fmt.Errorf("RC21 %s artifact SHA-256 mismatch", artifact.Kind)
		}
		if err := verifyZIPCRC(path); err != nil {
			return fmt.Errorf("RC21 %s artifact ZIP verification: %w", artifact.Kind, err)
		}
		paths[artifact.Kind] = path
	}
	if err := verifyRC21Discovery(paths["AUTOMATIC_DISCOVERY"]); err != nil {
		return err
	}
	if err := verifyRC21ProviderMock(paths["PROVIDER_MOCK"]); err != nil {
		return err
	}
	if err := verifyRC21Qualification(paths["QUALIFICATION_MATRIX"]); err != nil {
		return err
	}
	if err := verifyRC21SelfValidation(paths["SUPERVISOR_SELF_VALIDATION"]); err != nil {
		return err
	}
	if err := verifyRC21HF1(paths["INSTALLER_HF1_EVIDENCE"]); err != nil {
		return err
	}
	return nil
}

func verifyRC21Discovery(path string) error {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return err
	}
	defer zr.Close()
	data, err := readZIPEntry(zr.File, "game-paths.json", 1<<20)
	if err != nil {
		return err
	}
	var game struct {
		SelectedProfile              string `json:"selected_profile"`
		SelectedProfileNormalization string `json:"selected_profile_normalization"`
		IdentityComplete             bool   `json:"identity_complete"`
	}
	if err := jsonx.DecodeOneUnique(data, &game, false, true); err != nil {
		return err
	}
	if game.SelectedProfile != "Skyrim CHT BFCO" || game.SelectedProfileNormalization != "QT_QBYTEARRAY_DECODED" || !game.IdentityComplete {
		return errors.New("RC21 discovery profile normalization mismatch")
	}
	return nil
}

func verifyRC21ProviderMock(path string) error {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return err
	}
	defer zr.Close()
	data, err := readZIPEntry(zr.File, "provider-adapter-mock-qualification.json", 2<<20)
	if err != nil {
		return err
	}
	var r struct {
		Passed               bool `json:"passed"`
		ProvidersExpected    int  `json:"providers_expected"`
		ProvidersQualified   int  `json:"providers_qualified"`
		CloudCallsMade       bool `json:"cloud_calls_made"`
		CredentialValuesRead bool `json:"credential_values_read"`
	}
	if err := jsonx.DecodeOneUnique(data, &r, false, true); err != nil {
		return err
	}
	if !r.Passed || r.ProvidersExpected != 22 || r.ProvidersQualified != 22 || r.CloudCallsMade || r.CredentialValuesRead {
		return errors.New("RC21 provider mock acceptance mismatch")
	}
	return nil
}

func verifyRC21Qualification(path string) error {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return err
	}
	defer zr.Close()
	data, err := readZIPEntry(zr.File, "rc21-qualification-matrix.json", 8<<20)
	if err != nil {
		return err
	}
	var r struct {
		Passed                    bool `json:"passed"`
		PackageProtectedUnchanged bool `json:"package_protected_unchanged"`
		CloudCallsMade            bool `json:"cloud_calls_made"`
		FormalWriteAttempted      bool `json:"formal_write_attempted"`
		CurrentWorkInterference   bool `json:"current_work_interference"`
		Modes                     []struct {
			ID                         string `json:"id"`
			Passed                     bool   `json:"passed"`
			LiveLocalReceiptCount      int    `json:"live_local_receipt_count"`
			AdvisoryReceipts           int    `json:"advisory_receipts"`
			IndependentModelIdentities int    `json:"independent_model_identities"`
			AdvisoryPassVotes          int    `json:"advisory_pass_votes"`
			RequiredAgreement          int    `json:"required_agreement"`
		} `json:"modes"`
	}
	if err := jsonx.DecodeOneUnique(data, &r, false, true); err != nil {
		return err
	}
	if !r.Passed || len(r.Modes) != 7 || !r.PackageProtectedUnchanged || r.CloudCallsMade || r.FormalWriteAttempted || r.CurrentWorkInterference {
		return errors.New("RC21 qualification matrix acceptance mismatch")
	}
	modes := map[string]struct {
		receipts, advisory, identities, votes, agreement int
		passed                                           bool
	}{}
	for _, m := range r.Modes {
		modes[m.ID] = struct {
			receipts, advisory, identities, votes, agreement int
			passed                                           bool
		}{m.LiveLocalReceiptCount, m.AdvisoryReceipts, m.IndependentModelIdentities, m.AdvisoryPassVotes, m.RequiredAgreement, m.Passed}
	}
	one := modes["ONE_LOCAL_MODEL_SEQUENTIAL_ROLES"]
	three := modes["THREE_LOCAL_MODEL_COUNCIL"]
	if !one.passed || one.receipts != 3 || one.advisory != 1 || one.identities != 1 || one.votes != 1 ||
		!three.passed || three.receipts != 3 || three.advisory != 3 || three.identities != 3 || three.votes != 3 || three.agreement != 2 {
		return errors.New("RC21 live council acceptance mismatch")
	}
	return nil
}

func verifyRC21SelfValidation(path string) error {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return err
	}
	defer zr.Close()
	data, err := readZIPEntry(zr.File, "pipeline-report.json", 8<<20)
	if err != nil {
		return err
	}
	var r struct {
		ProtectedUnchanged       bool `json:"protected_unchanged"`
		CurrentWorkInterference  bool `json:"current_work_interference"`
		FormalWriteAttempted     bool `json:"formal_write_attempted"`
		ExceptionProviderInvoked bool `json:"exception_provider_invoked"`
		CodexInvoked             bool `json:"codex_invoked"`
		Decision                 struct {
			Decision    string `json:"decision"`
			Passed      bool   `json:"passed"`
			HardFailure bool   `json:"hard_failure"`
		} `json:"decision"`
	}
	if err := jsonx.DecodeOneUnique(data, &r, false, true); err != nil {
		return err
	}
	if !r.ProtectedUnchanged || r.CurrentWorkInterference || r.FormalWriteAttempted || r.ExceptionProviderInvoked || r.CodexInvoked || r.Decision.Decision != "PASS" || !r.Decision.Passed || r.Decision.HardFailure {
		return errors.New("RC21 supervisor self-validation acceptance mismatch")
	}
	return nil
}

func verifyRC21HF1(path string) error {
	zr, err := zip.OpenReader(path)
	if err != nil {
		return err
	}
	defer zr.Close()
	exitData, err := readZIPEntry(zr.File, "rc21-hf1-install-exit-code.txt", 1024)
	if err != nil {
		return err
	}
	code, err := strconv.Atoi(strings.TrimSpace(string(exitData)))
	if err != nil || code != 0 {
		return errors.New("RC21 HF1 installer exit code mismatch")
	}
	stderr, err := readZIPEntry(zr.File, "rc21-hf1-install-stderr.txt", 1<<20)
	if err != nil {
		return err
	}
	if len(bytes.TrimSpace(stderr)) != 0 {
		return errors.New("RC21 HF1 installer stderr was not empty")
	}
	stdout, err := readZIPEntry(zr.File, "rc21-hf1-install-stdout.txt", 4<<20)
	if err != nil {
		return err
	}
	text := string(stdout)
	for _, marker := range []string{"V430_RC21_INSTALLER_HF1=PASS", "EXTERNAL_ATTRIBUTES_SIGNED_INT32_REINTERPRETATION=PASS", "SECURE_EXTRACTION_PREFLIGHT=PASS", "V430_RC21_INSTALLER=PASS", "V430_RC21_DELIVERY_INSTALL=PASS", "WINDOWS_PACKAGE_VERIFY=PASS", "WINDOWS_SUPERVISOR_SELF_TEST=PASS", "WINDOWS_POWERSHELL_SELF_TEST=PASS"} {
		if !strings.Contains(text, marker) {
			return fmt.Errorf("RC21 HF1 installer marker missing: %s", marker)
		}
	}
	return nil
}

// ensure imported io remains used even when build tags trim helpers in tests.
var _ = io.Discard
