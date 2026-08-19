package proposalpipeline

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"strings"

	"skyrimmodops/supervisor/internal/candidateintake"
	"skyrimmodops/supervisor/internal/hardwareprofile"
	"skyrimmodops/supervisor/internal/modlistplanner"
)

const SchemaVersion = "modops.event100-proposal-pipeline-result.v1"

type Result struct {
	SchemaVersion            string                  `json:"schema_version"`
	HardwareProfileSHA256    string                  `json:"hardware_profile_sha256"`
	CandidateIntakeSHA256    string                  `json:"candidate_intake_sha256"`
	PlanRequestSHA256        string                  `json:"plan_request_sha256"`
	Proposal                 modlistplanner.Proposal `json:"proposal"`
	ProposalOnly             bool                    `json:"proposal_only"`
	ProviderCallsMade        bool                    `json:"provider_calls_made"`
	DownloadAuthorized       bool                    `json:"mod_download_authorized"`
	FormalProfileWrite       bool                    `json:"formal_profile_write_authorized"`
	ModActivation            bool                    `json:"mod_activation_authorized"`
	LOOTApply                bool                    `json:"loot_apply_authorized"`
	LoadOrderApply           bool                    `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation bool                    `json:"cloud_automatic_invocation"`
}

func Build(hardwareBytes, intakeBytes, requestBytes []byte) (Result, error) {
	var profile hardwareprofile.Profile
	if err := decodeStrict("hardware profile", hardwareBytes, &profile); err != nil {
		return Result{}, err
	}
	var intake candidateintake.Result
	if err := decodeStrict("candidate intake", intakeBytes, &intake); err != nil {
		return Result{}, err
	}
	var request modlistplanner.Request
	if err := decodeStrict("plan request", requestBytes, &request); err != nil {
		return Result{}, err
	}

	if err := validateIntake(intake); err != nil {
		return Result{}, err
	}
	proposal, err := modlistplanner.Plan(profile, intake.Catalog, request)
	if err != nil {
		return Result{}, err
	}
	catalogBytes, err := json.Marshal(intake.Catalog)
	if err != nil {
		return Result{}, fmt.Errorf("marshal candidate catalog: %w", err)
	}
	modlistplanner.BindInputHashes(&proposal, hardwareBytes, catalogBytes, requestBytes)
	if !proposal.ProposalOnly || proposal.FormalProfileWrite || proposal.ModActivation || proposal.LOOTApply || proposal.LoadOrderApply || proposal.CloudAutoInvocation {
		return Result{}, errors.New("planner proposal safety boundary is open")
	}

	return Result{
		SchemaVersion:            SchemaVersion,
		HardwareProfileSHA256:    sha256Upper(hardwareBytes),
		CandidateIntakeSHA256:    sha256Upper(intakeBytes),
		PlanRequestSHA256:        sha256Upper(requestBytes),
		Proposal:                 proposal,
		ProposalOnly:             true,
		ProviderCallsMade:        false,
		DownloadAuthorized:       false,
		FormalProfileWrite:       false,
		ModActivation:            false,
		LOOTApply:                false,
		LoadOrderApply:           false,
		CloudAutomaticInvocation: false,
	}, nil
}

func validateIntake(intake candidateintake.Result) error {
	if intake.SchemaVersion != candidateintake.SchemaVersion {
		return fmt.Errorf("unexpected candidate intake schema %q", intake.SchemaVersion)
	}
	if intake.Provider != candidateintake.ProviderNexus {
		return fmt.Errorf("unsupported candidate intake provider %q", intake.Provider)
	}
	if strings.TrimSpace(intake.GameDomain) == "" {
		return errors.New("candidate intake game_domain is required")
	}
	if !intake.CatalogReady {
		return errors.New("candidate intake is not catalog_ready")
	}
	if len(intake.Rejected) != 0 {
		return errors.New("candidate intake contains rejected entries")
	}
	if len(intake.Catalog.Candidates) == 0 {
		return errors.New("candidate intake catalog is empty")
	}
	if !intake.ProposalOnly || intake.DownloadAuthorized || intake.FormalProfileWrite || intake.ModActivation || intake.LOOTApply || intake.LoadOrderApply || intake.CloudAutomaticInvocation {
		return errors.New("candidate intake safety boundary is open")
	}
	return nil
}

func decodeStrict(label string, data []byte, target any) error {
	if len(bytes.TrimSpace(data)) == 0 {
		return fmt.Errorf("%s is empty", label)
	}
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	if err := decoder.Decode(target); err != nil {
		return fmt.Errorf("decode %s: %w", label, err)
	}
	var trailing any
	if err := decoder.Decode(&trailing); !errors.Is(err, io.EOF) {
		if err == nil {
			return fmt.Errorf("decode %s: multiple JSON values are not allowed", label)
		}
		return fmt.Errorf("decode %s: %w", label, err)
	}
	return nil
}

func sha256Upper(data []byte) string {
	sum := sha256.Sum256(data)
	return strings.ToUpper(hex.EncodeToString(sum[:]))
}
