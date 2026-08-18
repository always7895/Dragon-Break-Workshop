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
	"skyrimmodops/supervisor/internal/v450rc111event62"
	"skyrimmodops/supervisor/internal/v450rc111pending"
	"skyrimmodops/supervisor/internal/v450rc111seal"
	"skyrimmodops/supervisor/internal/v450rc11failure"
)

type v450RC12AuthorizationGatePreflightReport struct {
	SchemaVersion                           string    `json:"schema_version"`
	Version                                 string    `json:"version"`
	GeneratedAt                             time.Time `json:"generated_at"`
	PreflightPassed                         bool      `json:"preflight_passed"`
	Phase                                   string    `json:"phase"`
	GateStatus                              string    `json:"gate_status"`
	RC11RejectedRegressionLocked            bool      `json:"rc11_rejected_regression_locked"`
	RC10Event61AcceptedParentLocked         bool      `json:"rc10_event61_accepted_parent_locked"`
	RC11_1Candidate                         string    `json:"rc11_1_candidate"`
	RC11_1ExpectedEvent                     int       `json:"rc11_1_expected_event"`
	RC11_1AcceptanceStatus                  string    `json:"rc11_1_acceptance_status"`
	RC11_1AcceptanceSealed                  bool      `json:"rc11_1_acceptance_sealed"`
	SourceAcceptanceLockVerified            bool      `json:"source_acceptance_lock_verified"`
	SourceAcceptanceLockRelativePath        string    `json:"source_acceptance_lock_relative_path"`
	Event62EvidenceVerified                 bool      `json:"event62_evidence_verified"`
	Event62EvidenceSHA256                   string    `json:"event62_evidence_sha256"`
	Event62EvidenceSizeBytes                int64     `json:"event62_evidence_size_bytes"`
	CommitPathQualificationAcceptanceNeeded bool      `json:"commit_path_qualification_acceptance_needed"`
	ExactEvent62SealNeeded                  bool      `json:"exact_event62_seal_needed"`
	HumanAuthorizationArtifactAccepted      bool      `json:"human_authorization_artifact_accepted"`
	ProductionCommitCommandAvailable        bool      `json:"production_commit_command_available"`
	ProductionFormalProfileWriteAuthorized  bool      `json:"production_formal_profile_write_authorized"`
	ProductionModActivationAuthorized       bool      `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized             bool      `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized                bool      `json:"load_order_apply_authorized"`
	CloudCallsAuthorized                    bool      `json:"cloud_calls_authorized"`
	ProtectedEnvironmentWriteAttempted      bool      `json:"protected_environment_write_attempted"`
	FormalProfileWriteAttempted             bool      `json:"formal_profile_write_attempted"`
	ModActivationAttempted                  bool      `json:"mod_activation_attempted"`
	NextGate                                string    `json:"next_gate"`
}

func verifyV450RC12Lineage(root string) (v450rc111pending.State, error) {
	if _, err := v450rc11failure.Verify(root); err != nil {
		return v450rc111pending.State{}, fmt.Errorf("RC11 rejected regression lock: %w", err)
	}
	if _, _, err := v450rc10acceptance.Verify(root); err != nil {
		return v450rc111pending.State{}, fmt.Errorf("Event 61 / RC10 accepted parent: %w", err)
	}
	pending, err := v450rc111pending.Load(root)
	if err != nil {
		return v450rc111pending.State{}, err
	}
	return pending, nil
}

func cmdV450RC111Event62AcceptanceEvidenceVerify(args []string) error {
	fs := flag.NewFlagSet("v450-rc11.1-event62-acceptance-evidence-verify", flag.ContinueOnError)
	root := fs.String("package-root", exeDir(), "package root")
	evidence := fs.String("evidence", "", "Event 62 evidence ZIP returned by the Windows test executor")
	out := fs.String("out", "", "optional artifact directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if strings.TrimSpace(*evidence) == "" {
		return errors.New("--evidence is required")
	}
	pending, err := verifyV450RC12Lineage(*root)
	if err != nil {
		return err
	}
	if pending.AcceptanceSealed {
		return errors.New("RC11.1 pending state unexpectedly sealed before DEV2 evidence verification")
	}
	r, err := v450rc111event62.Verify(*root, *evidence)
	if err != nil {
		return err
	}
	if strings.TrimSpace(*out) != "" {
		p := filepath.Join(*out, "rc11.1-event62-acceptance-evidence-verification.json")
		if err := atomicx.WriteJSON(p, r); err != nil {
			return err
		}
		fmt.Printf("RC12_DEV2_EVENT62_VERIFY_ARTIFACT=%s\n", p)
		fmt.Printf("RC12_DEV3_EVENT62_VERIFY_ARTIFACT=%s\n", p)
	}
	printJSON(r)
	fmt.Println("MODOPS_V450_RC12_DEV2_RC11_1_EVENT62_ACCEPTANCE_EVIDENCE_VERIFY=PASS_VERIFIED_NOT_SEALED")
	fmt.Println("MODOPS_V450_RC12_DEV3_RC11_1_EVENT62_ACCEPTANCE_EVIDENCE_VERIFY=PASS_VERIFIED_NOT_SEALED")
	fmt.Println("V450_RC11_1_EVENT62_EVIDENCE_VERIFIED=true")
	fmt.Println("V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=false")
	fmt.Println("HUMAN_AUTHORIZATION_ARTIFACT_ACCEPTED=false")
	fmt.Println("PRODUCTION_COMMIT_COMMAND_AVAILABLE=false")
	fmt.Println("PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false")
	fmt.Println("MOD_ACTIVATION=false")
	fmt.Println("PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false")
	fmt.Println("LOOT_CANDIDATE_SORT_AUTHORIZED=false")
	fmt.Println("LOAD_ORDER_APPLY_AUTHORIZED=false")
	fmt.Println("CLOUD_AUTOMATIC_INVOCATION=false")
	return nil
}

func cmdV450RC111Event62AcceptanceSealReview(args []string) error {
	fs := flag.NewFlagSet("v450-rc11.1-event62-acceptance-seal-review", flag.ContinueOnError)
	root := fs.String("package-root", exeDir(), "package root")
	evidence := fs.String("evidence", "", "exact Event 62 evidence ZIP returned by the Windows test executor")
	out := fs.String("out", "", "optional external artifact directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	if strings.TrimSpace(*evidence) == "" {
		return errors.New("--evidence is required")
	}
	pending, err := verifyV450RC12Lineage(*root)
	if err != nil {
		return err
	}
	if pending.AcceptanceSealed {
		return errors.New("RC11.1 acceptance already sealed; DEV3 seal review refuses replay")
	}
	proposal, err := v450rc111seal.Review(*root, *evidence, buildinfo.Version)
	if err != nil {
		return err
	}
	if strings.TrimSpace(*out) != "" {
		proposalPath := filepath.Join(*out, "event62-acceptance-seal-proposal.json")
		if err := atomicx.WriteJSON(proposalPath, proposal); err != nil {
			return err
		}
		lockPath := filepath.Join(*out, "v450-rc11.1-windows-acceptance-lock.proposed.json")
		if err := atomicx.WriteJSON(lockPath, proposal.LockCandidate); err != nil {
			return err
		}
		fmt.Printf("RC12_DEV3_EVENT62_SEAL_PROPOSAL=%s\n", proposalPath)
		fmt.Printf("RC12_DEV3_EVENT62_LOCK_CANDIDATE=%s\n", lockPath)
	}
	printJSON(proposal)
	fmt.Println("MODOPS_V450_RC12_DEV3_RC11_1_EVENT62_ACCEPTANCE_SEAL_REVIEW=PASS_READY_FOR_EXACT_SOURCE_SEAL_REVIEW")
	fmt.Println("V450_RC11_1_EVENT62_EVIDENCE_VERIFIED=true")
	fmt.Println("V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=false")
	fmt.Println("EVENT62_LOCK_CANDIDATE_COMMITTED=false")
	fmt.Println("HUMAN_AUTHORIZATION_ARTIFACT_ACCEPTED=false")
	fmt.Println("PRODUCTION_COMMIT_COMMAND_AVAILABLE=false")
	fmt.Println("PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false")
	fmt.Println("MOD_ACTIVATION=false")
	fmt.Println("PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false")
	fmt.Println("LOOT_CANDIDATE_SORT_AUTHORIZED=false")
	fmt.Println("LOAD_ORDER_APPLY_AUTHORIZED=false")
	fmt.Println("CLOUD_AUTOMATIC_INVOCATION=false")
	return nil
}

func cmdV450ProductionFormalProfileWriteAuthorizationGatePreflight(args []string) error {
	fs := flag.NewFlagSet("v450-production-formal-profile-write-authorization-gate-preflight", flag.ContinueOnError)
	root := fs.String("package-root", exeDir(), "package root")
	evidence := fs.String("event62-evidence", "", "optional Event 62 evidence ZIP to verify without sealing")
	recognizeSourceSeal := fs.Bool("recognize-source-seal", false, "verify the committed Event 62 source acceptance lock before advancing to the human-authorization gate")
	out := fs.String("out", "", "optional artifact directory")
	if err := fs.Parse(args); err != nil {
		return err
	}
	pending, err := verifyV450RC12Lineage(*root)
	if err != nil {
		return err
	}

	gateStatus := "BLOCKED_PENDING_EVENT62"
	nextGate := "VERIFY_EXACT_RC11_1_EVENT62_WINDOWS_ACCEPTANCE_EVIDENCE_BEFORE_SEAL_REVIEW"
	acceptanceStatus := pending.Status
	acceptanceSealed := false
	sourceLockVerified := false
	sourceLockRelativePath := ""
	evidenceVerified := false
	evidenceSHA := ""
	var evidenceSize int64
	commitPathQualificationAcceptanceNeeded := true
	exactEvent62SealNeeded := true

	if *recognizeSourceSeal {
		committed, verifyErr := v450rc111seal.VerifyCommitted(*root)
		if verifyErr != nil {
			return fmt.Errorf("committed Event 62 source acceptance lock verification: %w", verifyErr)
		}
		sourceLockVerified = true
		sourceLockRelativePath = v450rc111seal.CommittedLockRelativePath
		acceptanceStatus = "EVENT62_WINDOWS_ACCEPTANCE_SOURCE_SEALED"
		acceptanceSealed = true
		evidenceVerified = true
		evidenceSHA = committed.Evidence.EvidenceSHA256
		evidenceSize = committed.Evidence.EvidenceSizeBytes
		commitPathQualificationAcceptanceNeeded = false
		exactEvent62SealNeeded = false
		gateStatus = "READY_FOR_HUMAN_AUTHORIZATION_ARTIFACT"
		nextGate = "REQUIRE_SEPARATE_HUMAN_AUTHORIZATION_ARTIFACT_BEFORE_ANY_PRODUCTION_WRITE"

		if strings.TrimSpace(*evidence) != "" {
			provided, providedErr := v450rc111event62.Verify(*root, *evidence)
			if providedErr != nil {
				return fmt.Errorf("provided Event 62 evidence verification after source seal: %w", providedErr)
			}
			if !strings.EqualFold(provided.EvidenceSHA256, committed.Evidence.EvidenceSHA256) || provided.EvidenceSizeBytes != committed.Evidence.EvidenceSizeBytes || !strings.EqualFold(provided.QualificationReportSHA256, committed.Evidence.QualificationReportSHA256) {
				return errors.New("provided Event 62 evidence does not match committed source acceptance lock")
			}
		}
	} else if strings.TrimSpace(*evidence) != "" {
		verified, verifyErr := v450rc111event62.Verify(*root, *evidence)
		if verifyErr != nil {
			return fmt.Errorf("Event 62 evidence verification: %w", verifyErr)
		}
		evidenceVerified = true
		evidenceSHA = verified.EvidenceSHA256
		evidenceSize = verified.EvidenceSizeBytes
		gateStatus = "READY_FOR_EXACT_EVENT62_SEAL_REVIEW"
		nextGate = "CREATE_EXACT_RC11_1_EVENT62_ACCEPTANCE_LOCK_IN_A_LATER_REVISION_AFTER_REVIEW;_DO_NOT_AUTHORIZE_PRODUCTION_WRITE"
	}

	r := v450RC12AuthorizationGatePreflightReport{
		SchemaVersion:                           "modops.v450-production-formal-profile-write-authorization-gate-preflight.v3",
		Version:                                 buildinfo.Version,
		GeneratedAt:                             time.Now().UTC(),
		PreflightPassed:                         true,
		Phase:                                   "PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION_GATE_PREFLIGHT",
		GateStatus:                              gateStatus,
		RC11RejectedRegressionLocked:            true,
		RC10Event61AcceptedParentLocked:         true,
		RC11_1Candidate:                         pending.Candidate,
		RC11_1ExpectedEvent:                     pending.Event,
		RC11_1AcceptanceStatus:                  acceptanceStatus,
		RC11_1AcceptanceSealed:                  acceptanceSealed,
		SourceAcceptanceLockVerified:            sourceLockVerified,
		SourceAcceptanceLockRelativePath:        sourceLockRelativePath,
		Event62EvidenceVerified:                 evidenceVerified,
		Event62EvidenceSHA256:                   evidenceSHA,
		Event62EvidenceSizeBytes:                evidenceSize,
		CommitPathQualificationAcceptanceNeeded: commitPathQualificationAcceptanceNeeded,
		ExactEvent62SealNeeded:                  exactEvent62SealNeeded,
		HumanAuthorizationArtifactAccepted:      false,
		ProductionCommitCommandAvailable:        false,
		ProductionFormalProfileWriteAuthorized:  false,
		ProductionModActivationAuthorized:       false,
		LootCandidateSortAuthorized:             false,
		LoadOrderApplyAuthorized:                false,
		CloudCallsAuthorized:                    false,
		ProtectedEnvironmentWriteAttempted:      false,
		FormalProfileWriteAttempted:             false,
		ModActivationAttempted:                  false,
		NextGate:                                nextGate,
	}
	if strings.TrimSpace(*out) != "" {
		p := filepath.Join(*out, "production-formal-profile-write-authorization-gate-preflight.json")
		if err := atomicx.WriteJSON(p, r); err != nil {
			return err
		}
		fmt.Printf("RC12_DEV2_ARTIFACT=%s\n", p)
		fmt.Printf("RC12_DEV3_ARTIFACT=%s\n", p)
		fmt.Printf("RC12_DEV4_ARTIFACT=%s\n", p)
	}
	printJSON(r)
	if sourceLockVerified {
		fmt.Println("MODOPS_V450_RC12_DEV4_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION_GATE_PREFLIGHT=PASS_READY_FOR_HUMAN_AUTHORIZATION_ARTIFACT")
		fmt.Println("EVENT62_SOURCE_ACCEPTANCE_LOCK_VERIFIED=true")
		fmt.Println("V450_RC11_1_EVENT62_EVIDENCE_VERIFIED=true")
		fmt.Println("V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=true")
	} else if evidenceVerified {
		fmt.Println("MODOPS_V450_RC12_DEV2_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION_GATE_PREFLIGHT=PASS_READY_FOR_EXACT_EVENT62_SEAL_REVIEW")
		fmt.Println("MODOPS_V450_RC12_DEV3_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION_GATE_PREFLIGHT=PASS_READY_FOR_EXACT_EVENT62_SEAL_REVIEW")
		fmt.Println("MODOPS_V450_RC12_DEV4_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION_GATE_PREFLIGHT=PASS_READY_FOR_EXACT_EVENT62_SEAL_REVIEW")
		fmt.Println("EVENT62_SOURCE_ACCEPTANCE_LOCK_VERIFIED=false")
		fmt.Println("V450_RC11_1_EVENT62_EVIDENCE_VERIFIED=true")
		fmt.Println("V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=false")
	} else {
		fmt.Println("MODOPS_V450_RC12_DEV2_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION_GATE_PREFLIGHT=PASS_BLOCKED_PENDING_EVENT62")
		fmt.Println("MODOPS_V450_RC12_DEV3_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION_GATE_PREFLIGHT=PASS_BLOCKED_PENDING_EVENT62")
		fmt.Println("MODOPS_V450_RC12_DEV4_PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZATION_GATE_PREFLIGHT=PASS_BLOCKED_PENDING_EVENT62")
		fmt.Println("EVENT62_SOURCE_ACCEPTANCE_LOCK_VERIFIED=false")
		fmt.Println("V450_RC11_1_EVENT62_EVIDENCE_VERIFIED=false")
		fmt.Println("V450_RC11_1_EVENT62_ACCEPTANCE_SEALED=false")
	}
	fmt.Println("HUMAN_AUTHORIZATION_ARTIFACT_ACCEPTED=false")
	fmt.Println("PRODUCTION_COMMIT_COMMAND_AVAILABLE=false")
	fmt.Println("PRODUCTION_FORMAL_PROFILE_WRITE_AUTHORIZED=false")
	fmt.Println("MOD_ACTIVATION=false")
	fmt.Println("PRODUCTION_MOD_ACTIVATION_AUTHORIZED=false")
	fmt.Println("LOOT_CANDIDATE_SORT_AUTHORIZED=false")
	fmt.Println("LOAD_ORDER_APPLY_AUTHORIZED=false")
	fmt.Println("CLOUD_AUTOMATIC_INVOCATION=false")
	return nil
}
