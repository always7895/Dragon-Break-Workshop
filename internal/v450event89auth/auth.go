package v450event89auth

import (
	"errors"
	"fmt"
	"path/filepath"
	"strings"
	"time"

	"skyrimmodops/supervisor/internal/buildinfo"
	"skyrimmodops/supervisor/internal/hashx"
	"skyrimmodops/supervisor/internal/jsonx"
	"skyrimmodops/supervisor/internal/v450rc111seal"
)

const (
	ContractRelativePath         = "config/v450-event89-human-authorization-contract.json"
	ExpectedArtifactRelativePath = "fixtures/v450-event89-human-authorization/Event89-Human-Authorization.json"
	ExpectedReceiptRelativePath  = "fixtures/v450-event88-acceptance/Event88-Acceptance-Receipt.json"

	expectedVersion             = "0.2.0-preview.4.5.0.rc.12.dev.5"
	expectedDev4Head            = "3a69bfb8a3674f831fff91c5d0f34689368ae601"
	expectedMainSHA             = "9678f46e215c23d53fea8de96735940c8f1d6c64"
	expectedEvent88PackageSHA   = "1C0B709BF9D123DB3552466C84FA4C5BD01019181BEFB4069332F02967E04A84"
	expectedEvent88PreflightSHA = "9B4DDA787553993815B1D4AE91B6F8A354BDF21F125E920FEF731F1CEAD51607"
	expectedEvent62LockSHA      = "715AF7BA4C041A7D94D483C872D35A2C6B0320C3D56CDDBE207DB0783C8D8487"
	expectedEvent62EvidenceSHA  = "6458B4D050BD8B32BEED6BF762E6C2F9B9ED404A2F85DAB9D9149E8BFBD76E00"
	expectedReceiptSHA          = "8264FA99502E13A4D3EC86ED551458CD46073024EB890BD102C06AF1B0DEADA9"
	expectedArtifactSHA         = "536FF74C33E29040CE5C5308FC3612EE817BD7986925DFC45BE61635A82841EC"
	expectedNextGate            = "REQUIRE_SEPARATE_PRODUCTION_AUTHORIZATION_DECISION_BEFORE_ANY_PRODUCTION_WRITE"
)

type Contract struct {
	SchemaVersion                        string `json:"schema_version"`
	Version                              string `json:"version"`
	Event                                int    `json:"event"`
	ParentEvent                          int    `json:"parent_event"`
	HumanAuthorizationRelativePath       string `json:"human_authorization_relative_path"`
	HumanAuthorizationSHA256             string `json:"human_authorization_sha256"`
	Event88AcceptanceReceiptRelativePath string `json:"event88_acceptance_receipt_relative_path"`
	Event88AcceptanceReceiptSHA256       string `json:"event88_acceptance_receipt_sha256"`
	ExpectedDecision                     string `json:"expected_decision"`
	ExpectedDecisionScope                string `json:"expected_decision_scope"`
	NextGate                             string `json:"next_gate"`
}

type Receipt struct {
	SchemaVersion                          string `json:"schema_version"`
	Event                                  int    `json:"event"`
	Result                                 string `json:"result"`
	ReportedAtLocal                        string `json:"reported_at_local"`
	Event88PackageSizeBytes                int64  `json:"event88_package_size_bytes"`
	Event88PackageSHA256                   string `json:"event88_package_sha256"`
	Event88PreflightJSONSHA256             string `json:"event88_preflight_json_sha256"`
	Dev4HeadSHA                            string `json:"dev4_head_sha"`
	MainSHA                                string `json:"main_sha"`
	Event62SourceAcceptanceLockVerified    bool   `json:"event62_source_acceptance_lock_verified"`
	Event62AcceptanceSealed                bool   `json:"event62_acceptance_sealed"`
	Event62EvidenceSHA256                  string `json:"event62_evidence_sha256"`
	RuntimeRootUnchanged                   bool   `json:"runtime_root_unchanged"`
	GitHubWriteAttemptedByEvent88Validator bool   `json:"github_write_attempted_by_event88_validator"`
	HumanAuthorizationArtifactAccepted     bool   `json:"human_authorization_artifact_accepted"`
	ProductionCommitCommandAvailable       bool   `json:"production_commit_command_available"`
	ProductionAuthorizationGateAuthorized  bool   `json:"production_authorization_gate_authorized"`
	ProductionFormalProfileWriteAuthorized bool   `json:"production_formal_profile_write_authorized"`
	ModActivation                          bool   `json:"mod_activation"`
	ProductionModActivationAuthorized      bool   `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized            bool   `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized               bool   `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation               bool   `json:"cloud_automatic_invocation"`
	NextGate                               string `json:"next_gate"`
}

type Artifact struct {
	SchemaVersion                          string `json:"schema_version"`
	Event                                  int    `json:"event"`
	ParentEvent                            int    `json:"parent_event"`
	ParentAcceptance                       string `json:"parent_acceptance"`
	DecisionRecordedAt                     string `json:"decision_recorded_at"`
	Decision                               string `json:"decision"`
	DecisionScope                          string `json:"decision_scope"`
	AuthorizedAction                       string `json:"authorized_action"`
	Event88AcceptanceReceiptSHA256         string `json:"event88_acceptance_receipt_sha256"`
	Event88PackageSHA256                   string `json:"event88_package_sha256"`
	Event88PreflightJSONSHA256             string `json:"event88_preflight_json_sha256"`
	Dev4HeadSHA                            string `json:"dev4_head_sha"`
	MainSHAAtDecision                      string `json:"main_sha_at_decision"`
	Event62AcceptanceLockSHA256            string `json:"event62_acceptance_lock_sha256"`
	Event62EvidenceSHA256                  string `json:"event62_evidence_sha256"`
	HumanAuthorizationArtifactAccepted     bool   `json:"human_authorization_artifact_accepted"`
	ProductionCommitCommandAvailable       bool   `json:"production_commit_command_available"`
	ProductionAuthorizationGateAuthorized  bool   `json:"production_authorization_gate_authorized"`
	ProductionFormalProfileWriteAuthorized bool   `json:"production_formal_profile_write_authorized"`
	ModActivation                          bool   `json:"mod_activation"`
	ProductionModActivationAuthorized      bool   `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized            bool   `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized               bool   `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation               bool   `json:"cloud_automatic_invocation"`
	NextGate                               string `json:"next_gate"`
}

type Result struct {
	SchemaVersion                          string `json:"schema_version"`
	Version                                string `json:"version"`
	Passed                                 bool   `json:"passed"`
	Phase                                  string `json:"phase"`
	Event                                  int    `json:"event"`
	ParentEvent                            int    `json:"parent_event"`
	Decision                               string `json:"decision"`
	DecisionScope                          string `json:"decision_scope"`
	ArtifactSHA256                         string `json:"artifact_sha256"`
	Event88AcceptanceReceiptSHA256         string `json:"event88_acceptance_receipt_sha256"`
	SourceAcceptanceLockVerified           bool   `json:"source_acceptance_lock_verified"`
	Event62AcceptanceSealed                bool   `json:"event62_acceptance_sealed"`
	HumanAuthorizationArtifactAccepted     bool   `json:"human_authorization_artifact_accepted"`
	ProductionCommitCommandAvailable       bool   `json:"production_commit_command_available"`
	ProductionAuthorizationGateAuthorized  bool   `json:"production_authorization_gate_authorized"`
	ProductionFormalProfileWriteAuthorized bool   `json:"production_formal_profile_write_authorized"`
	ModActivation                          bool   `json:"mod_activation"`
	ProductionModActivationAuthorized      bool   `json:"production_mod_activation_authorized"`
	LootCandidateSortAuthorized            bool   `json:"loot_candidate_sort_authorized"`
	LoadOrderApplyAuthorized               bool   `json:"load_order_apply_authorized"`
	CloudAutomaticInvocation               bool   `json:"cloud_automatic_invocation"`
	ProtectedEnvironmentWriteAttempted     bool   `json:"protected_environment_write_attempted"`
	GitHubWriteAttempted                   bool   `json:"github_write_attempted"`
	NextGate                               string `json:"next_gate"`
}

func Verify(root string) (Result, error) {
	if buildinfo.Version != expectedVersion {
		return Result{}, errors.New("Event 89 build version mismatch")
	}

	var c Contract
	if _, err := readExact(root, ContractRelativePath, "", &c); err != nil {
		return Result{}, err
	}
	if c.SchemaVersion != "modops.v450-event89-human-authorization-contract.v1" || c.Version != expectedVersion || c.Event != 89 || c.ParentEvent != 88 ||
		c.HumanAuthorizationRelativePath != ExpectedArtifactRelativePath || !strings.EqualFold(c.HumanAuthorizationSHA256, expectedArtifactSHA) ||
		c.Event88AcceptanceReceiptRelativePath != ExpectedReceiptRelativePath || !strings.EqualFold(c.Event88AcceptanceReceiptSHA256, expectedReceiptSHA) ||
		c.ExpectedDecision != "APPROVE_EVENT89_GATE_REVIEW_ONLY" || c.ExpectedDecisionScope != "GATE_REVIEW_ONLY" || c.NextGate != expectedNextGate {
		return Result{}, errors.New("Event 89 human authorization contract mismatch")
	}

	var r Receipt
	receiptSHA, err := readExact(root, c.Event88AcceptanceReceiptRelativePath, c.Event88AcceptanceReceiptSHA256, &r)
	if err != nil {
		return Result{}, err
	}
	if err := validateReceipt(r); err != nil {
		return Result{}, err
	}

	var a Artifact
	artifactSHA, err := readExact(root, c.HumanAuthorizationRelativePath, c.HumanAuthorizationSHA256, &a)
	if err != nil {
		return Result{}, err
	}
	if err := validateArtifact(c, a); err != nil {
		return Result{}, err
	}

	committed, err := v450rc111seal.VerifyCommitted(root)
	if err != nil {
		return Result{}, fmt.Errorf("verify Event 62 source seal: %w", err)
	}
	lockBytes, err := jsonx.ReadFileBytes(filepath.Join(root, filepath.FromSlash(v450rc111seal.CommittedLockRelativePath)), 64<<10)
	if err != nil {
		return Result{}, err
	}
	if !strings.EqualFold(hashx.Bytes(lockBytes), expectedEvent62LockSHA) || !committed.Lock.AcceptanceSealed ||
		!committed.Evidence.Passed || committed.Evidence.AcceptanceSealed || !strings.EqualFold(committed.Evidence.EvidenceSHA256, expectedEvent62EvidenceSHA) {
		return Result{}, errors.New("Event 62 source-seal lineage mismatch")
	}

	return Result{
		SchemaVersion:                          "modops.v450-event89-human-authorization-verification.v1",
		Version:                                buildinfo.Version,
		Passed:                                 true,
		Phase:                                  "HUMAN_AUTHORIZATION_ARTIFACT_VERIFICATION",
		Event:                                  89,
		ParentEvent:                            88,
		Decision:                               a.Decision,
		DecisionScope:                          a.DecisionScope,
		ArtifactSHA256:                         strings.ToUpper(artifactSHA),
		Event88AcceptanceReceiptSHA256:         strings.ToUpper(receiptSHA),
		SourceAcceptanceLockVerified:           true,
		Event62AcceptanceSealed:                true,
		HumanAuthorizationArtifactAccepted:     true,
		ProductionCommitCommandAvailable:       false,
		ProductionAuthorizationGateAuthorized:  false,
		ProductionFormalProfileWriteAuthorized: false,
		ModActivation:                          false,
		ProductionModActivationAuthorized:      false,
		LootCandidateSortAuthorized:            false,
		LoadOrderApplyAuthorized:               false,
		CloudAutomaticInvocation:               false,
		ProtectedEnvironmentWriteAttempted:     false,
		GitHubWriteAttempted:                   false,
		NextGate:                               expectedNextGate,
	}, nil
}

func readExact(root, rel, expectedSHA string, dst any) (string, error) {
	data, err := jsonx.ReadFileBytes(filepath.Join(root, filepath.FromSlash(rel)), 64<<10)
	if err != nil {
		return "", fmt.Errorf("read %s: %w", rel, err)
	}
	got := hashx.Bytes(data)
	if expectedSHA != "" && !strings.EqualFold(got, expectedSHA) {
		return "", fmt.Errorf("%s SHA-256 mismatch", rel)
	}
	if err := jsonx.DecodeOneUnique(data, dst, true, true); err != nil {
		return "", fmt.Errorf("decode %s: %w", rel, err)
	}
	return got, nil
}

func validateReceipt(r Receipt) error {
	if r.SchemaVersion != "modops.event88-acceptance-receipt.v1" || r.Event != 88 || r.Result != "PASS_READY_FOR_HUMAN_AUTH_REVIEW_NO_PRODUCTION_AUTH" {
		return errors.New("Event 88 acceptance receipt identity mismatch")
	}
	if _, err := time.Parse(time.RFC3339, r.ReportedAtLocal); err != nil {
		return fmt.Errorf("Event 88 receipt timestamp: %w", err)
	}
	if r.Event88PackageSizeBytes != 3769269 || !strings.EqualFold(r.Event88PackageSHA256, expectedEvent88PackageSHA) ||
		!strings.EqualFold(r.Event88PreflightJSONSHA256, expectedEvent88PreflightSHA) || r.Dev4HeadSHA != expectedDev4Head || r.MainSHA != expectedMainSHA ||
		!r.Event62SourceAcceptanceLockVerified || !r.Event62AcceptanceSealed || !strings.EqualFold(r.Event62EvidenceSHA256, expectedEvent62EvidenceSHA) ||
		!r.RuntimeRootUnchanged || r.GitHubWriteAttemptedByEvent88Validator || r.HumanAuthorizationArtifactAccepted ||
		unsafe(r.ProductionCommitCommandAvailable, r.ProductionAuthorizationGateAuthorized, r.ProductionFormalProfileWriteAuthorized, r.ModActivation,
			r.ProductionModActivationAuthorized, r.LootCandidateSortAuthorized, r.LoadOrderApplyAuthorized, r.CloudAutomaticInvocation) ||
		r.NextGate != "REQUIRE_SEPARATE_HUMAN_AUTHORIZATION_ARTIFACT_BEFORE_ANY_PRODUCTION_WRITE" {
		return errors.New("Event 88 acceptance receipt binding/boundary mismatch")
	}
	return nil
}

func validateArtifact(c Contract, a Artifact) error {
	if a.SchemaVersion != "modops.v450-event89-human-authorization-artifact.v1" || a.Event != 89 || a.ParentEvent != 88 ||
		a.ParentAcceptance != "PASS_READY_FOR_HUMAN_AUTH_REVIEW_NO_PRODUCTION_AUTH" || a.Decision != c.ExpectedDecision || a.DecisionScope != c.ExpectedDecisionScope ||
		a.AuthorizedAction != "CREATE_AND_VERIFY_HUMAN_AUTHORIZATION_ARTIFACT_MECHANISM" {
		return errors.New("Event 89 human authorization identity/decision mismatch")
	}
	if _, err := time.Parse(time.RFC3339, a.DecisionRecordedAt); err != nil {
		return fmt.Errorf("Event 89 authorization timestamp: %w", err)
	}
	if !strings.EqualFold(a.Event88AcceptanceReceiptSHA256, expectedReceiptSHA) || !strings.EqualFold(a.Event88PackageSHA256, expectedEvent88PackageSHA) ||
		!strings.EqualFold(a.Event88PreflightJSONSHA256, expectedEvent88PreflightSHA) || a.Dev4HeadSHA != expectedDev4Head || a.MainSHAAtDecision != expectedMainSHA ||
		!strings.EqualFold(a.Event62AcceptanceLockSHA256, expectedEvent62LockSHA) || !strings.EqualFold(a.Event62EvidenceSHA256, expectedEvent62EvidenceSHA) ||
		!a.HumanAuthorizationArtifactAccepted ||
		unsafe(a.ProductionCommitCommandAvailable, a.ProductionAuthorizationGateAuthorized, a.ProductionFormalProfileWriteAuthorized, a.ModActivation,
			a.ProductionModActivationAuthorized, a.LootCandidateSortAuthorized, a.LoadOrderApplyAuthorized, a.CloudAutomaticInvocation) ||
		a.NextGate != expectedNextGate {
		return errors.New("Event 89 human authorization binding/boundary mismatch")
	}
	return nil
}

func unsafe(flags ...bool) bool {
	for _, v := range flags {
		if v {
			return true
		}
	}
	return false
}
