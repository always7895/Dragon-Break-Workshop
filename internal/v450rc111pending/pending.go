package v450rc111pending

import (
	"fmt"
	"path/filepath"

	"skyrimmodops/supervisor/internal/jsonx"
)

const RelativePath = "config/v450-rc11.1-windows-acceptance-pending.json"

type State struct {
	SchemaVersion                          string `json:"schema_version"`
	Candidate                              string `json:"candidate"`
	Event                                  int    `json:"event"`
	Status                                 string `json:"status"`
	ExpectedPhase                          string `json:"expected_phase"`
	AcceptanceSealed                       bool   `json:"acceptance_sealed"`
	AcceptedEvidenceRelativePath           string `json:"accepted_evidence_relative_path"`
	AcceptedEvidenceSizeBytes              int64  `json:"accepted_evidence_size_bytes"`
	AcceptedEvidenceSHA256                 string `json:"accepted_evidence_sha256"`
	ProductionAuthorizationGateAuthorized  bool   `json:"production_authorization_gate_authorized"`
	ProductionFormalProfileWriteAuthorized bool   `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized      bool   `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized            bool   `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized               bool   `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                   bool   `json:"cloud_calls_authorized"`
}

func Load(root string) (State, error) {
	var s State
	data, err := jsonx.ReadFileBytes(filepath.Join(root, filepath.FromSlash(RelativePath)), 32*1024)
	if err != nil {
		return State{}, fmt.Errorf("read RC11.1 pending acceptance state: %w", err)
	}
	if err := jsonx.DecodeOneUnique(data, &s, true, true); err != nil {
		return State{}, fmt.Errorf("decode RC11.1 pending acceptance state: %w", err)
	}
	if s.SchemaVersion != "modops.v450-rc11.1-windows-acceptance-pending.v1" || s.Candidate != "0.2.0-preview.4.5.0.rc.11.1" || s.Event != 62 || s.ExpectedPhase != "FORMAL_PROFILE_ACTIVATION_COMMIT_PATH_QUALIFICATION" {
		return State{}, fmt.Errorf("RC11.1 pending acceptance identity mismatch")
	}
	if s.Status != "PENDING_EVENT62_WINDOWS_ACCEPTANCE" || s.AcceptanceSealed || s.AcceptedEvidenceRelativePath != "" || s.AcceptedEvidenceSizeBytes != 0 || s.AcceptedEvidenceSHA256 != "" {
		return State{}, fmt.Errorf("RC11.1 pending acceptance state unexpectedly sealed or populated")
	}
	if s.ProductionAuthorizationGateAuthorized || s.ProductionFormalProfileWriteAuthorized || s.ProductionModActivationAuthorized || s.LootCandidateSortAuthorized || s.LoadOrderApplyAuthorized || s.CloudCallsAuthorized {
		return State{}, fmt.Errorf("RC11.1 pending acceptance state grants prohibited capability")
	}
	return s, nil
}
