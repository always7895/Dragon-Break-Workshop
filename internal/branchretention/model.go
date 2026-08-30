package branchretention

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"reflect"
	"regexp"
	"sort"
	"strings"
)

const (
	SchemaVersion = "modops.post-event181-branch-evidence-retention-plan.v1"

	CategoryProtectedEvidence = "PROTECTED_EVIDENCE"
	CategoryActiveDependency  = "ACTIVE_DEPENDENCY"
	CategorySupersededRepair  = "SUPERSEDED_REPAIR"
	CategoryDeletionCandidate = "DELETION_CANDIDATE"

	MaxRawPlanBytes = 256 * 1024
	MaxRecords      = 4096
)

var (
	refPattern = regexp.MustCompile(`^refs/(heads|tags)/[A-Za-z0-9][A-Za-z0-9._/-]{0,199}$`)
	sha40      = regexp.MustCompile(`^[0-9a-f]{40}$`)
	sha64      = regexp.MustCompile(`^[0-9a-f]{64}$`)
)

type Candidate struct {
	RefName                       string
	CommitSHA                     string
	TreeSHA                       string
	RefKind                       string
	DefaultBranch                 bool
	OpenPullRequest               bool
	ActiveWorkflow                bool
	ReceiptIntroductions          int
	DescendantReceiptDependencies int
	ActiveDependentRefs           int
	HasUnpushedLocalCommits       bool
	Superseded                    bool
	ExactRefRevalidated           bool
	AncestryRevalidated           bool
	ReceiptDependencyRevalidated  bool
	ExportEvidenceSHA256          string
	RollbackEvidenceSHA256        string
}

type Spec struct {
	PredecessorReceiptSHA256 string
	Candidates               []Candidate
}

type Record struct {
	RefName                       string   `json:"ref_name"`
	CommitSHA                     string   `json:"commit_sha"`
	TreeSHA                       string   `json:"tree_sha"`
	RefKind                       string   `json:"ref_kind"`
	DefaultBranch                 bool     `json:"default_branch"`
	OpenPullRequest               bool     `json:"open_pull_request"`
	ActiveWorkflow                bool     `json:"active_workflow"`
	ReceiptIntroductions          int      `json:"receipt_introductions"`
	DescendantReceiptDependencies int      `json:"descendant_receipt_dependencies"`
	ActiveDependentRefs           int      `json:"active_dependent_refs"`
	HasUnpushedLocalCommits       bool     `json:"has_unpushed_local_commits"`
	Superseded                    bool     `json:"superseded"`
	ExactRefRevalidated           bool     `json:"exact_ref_revalidated"`
	AncestryRevalidated           bool     `json:"ancestry_revalidated"`
	ReceiptDependencyRevalidated  bool     `json:"receipt_dependency_revalidated"`
	ExportEvidenceSHA256          string   `json:"export_evidence_sha256"`
	RollbackEvidenceSHA256        string   `json:"rollback_evidence_sha256"`
	Category                      string   `json:"category"`
	Reasons                       []string `json:"reasons"`
	DeletionReviewEligible        bool     `json:"deletion_review_eligible"`
	DeletionAuthorized            bool     `json:"deletion_authorized"`
	DeletionExecuted              bool     `json:"deletion_executed"`
}

type Plan struct {
	SchemaVersion                            string   `json:"schema_version"`
	DevelopmentOnly                          bool     `json:"development_only"`
	PlanningOnly                             bool     `json:"planning_only"`
	ReadOnly                                 bool     `json:"read_only"`
	ConsumesEventIdentity                    bool     `json:"consumes_event_identity"`
	PredecessorReceiptSHA256                 string   `json:"predecessor_receipt_sha256"`
	ClassificationPrecedence                 []string `json:"classification_precedence"`
	ExactRefRevalidationRequired             bool     `json:"exact_ref_revalidation_required"`
	AncestryRevalidationRequired             bool     `json:"ancestry_revalidation_required"`
	ReceiptDependencyRevalidationRequired    bool     `json:"receipt_dependency_revalidation_required"`
	ExportAndRollbackEvidenceRequired        bool     `json:"export_and_rollback_evidence_required"`
	SeparateDestructiveAuthorizationRequired bool     `json:"separate_destructive_authorization_required"`
	DeletionCandidatesRemainNonExecutable    bool     `json:"deletion_candidates_remain_non_executable"`
	Records                                  []Record `json:"records"`
	OperationalCapacityConsumptionAuthorized bool     `json:"operational_capacity_consumption_authorized"`
	GameOrMO2AccessAuthorized                bool     `json:"game_or_mo2_access_authorized"`
	FilesystemMutationAuthorized             bool     `json:"filesystem_mutation_authorized"`
	BranchDeletionAuthorized                 bool     `json:"branch_deletion_authorized"`
	BranchDeletionExecuted                   bool     `json:"branch_deletion_executed"`
	SourcePromotionAuthorized                bool     `json:"source_promotion_authorized"`
	ProductionMergeAuthorized                bool     `json:"production_merge_authorized"`
	PublicReleaseAuthorized                  bool     `json:"public_release_authorized"`
	Event182Authorized                       bool     `json:"event182_authorized"`
	PlanSealSHA256                           string   `json:"plan_seal_sha256"`
}

func BuildPlan(spec Spec) (Plan, error) {
	if !sha64.MatchString(spec.PredecessorReceiptSHA256) {
		return Plan{}, errors.New("predecessor receipt SHA-256 is invalid")
	}
	if len(spec.Candidates) == 0 || len(spec.Candidates) > MaxRecords {
		return Plan{}, fmt.Errorf("candidate count %d is outside 1..%d", len(spec.Candidates), MaxRecords)
	}
	candidates := append([]Candidate(nil), spec.Candidates...)
	sort.Slice(candidates, func(i, j int) bool { return candidates[i].RefName < candidates[j].RefName })
	seen := map[string]string{}
	records := make([]Record, 0, len(candidates))
	for _, candidate := range candidates {
		if err := validateCandidate(candidate); err != nil {
			return Plan{}, fmt.Errorf("%s: %w", candidate.RefName, err)
		}
		folded := strings.ToLower(candidate.RefName)
		if previous, ok := seen[folded]; ok {
			return Plan{}, fmt.Errorf("duplicate or case-fold-equivalent ref %q conflicts with %q", candidate.RefName, previous)
		}
		seen[folded] = candidate.RefName
		records = append(records, classify(candidate))
	}
	plan := Plan{
		SchemaVersion:                            SchemaVersion,
		DevelopmentOnly:                          true,
		PlanningOnly:                             true,
		ReadOnly:                                 true,
		ConsumesEventIdentity:                    false,
		PredecessorReceiptSHA256:                 spec.PredecessorReceiptSHA256,
		ClassificationPrecedence:                 canonicalPrecedence(),
		ExactRefRevalidationRequired:             true,
		AncestryRevalidationRequired:             true,
		ReceiptDependencyRevalidationRequired:    true,
		ExportAndRollbackEvidenceRequired:        true,
		SeparateDestructiveAuthorizationRequired: true,
		DeletionCandidatesRemainNonExecutable:    true,
		Records:                                  records,
		OperationalCapacityConsumptionAuthorized: false,
		GameOrMO2AccessAuthorized:                false,
		FilesystemMutationAuthorized:             false,
		BranchDeletionAuthorized:                 false,
		BranchDeletionExecuted:                   false,
		SourcePromotionAuthorized:                false,
		ProductionMergeAuthorized:                false,
		PublicReleaseAuthorized:                  false,
		Event182Authorized:                       false,
	}
	seal, err := planSeal(plan)
	if err != nil {
		return Plan{}, err
	}
	plan.PlanSealSHA256 = seal
	if err := ValidatePlan(plan); err != nil {
		return Plan{}, err
	}
	return plan, nil
}

func ValidatePlan(plan Plan) error {
	if plan.SchemaVersion != SchemaVersion || !plan.DevelopmentOnly || !plan.PlanningOnly || !plan.ReadOnly || plan.ConsumesEventIdentity {
		return errors.New("plan identity or read-only boundary is invalid")
	}
	if !sha64.MatchString(plan.PredecessorReceiptSHA256) {
		return errors.New("predecessor receipt SHA-256 is invalid")
	}
	if !reflect.DeepEqual(plan.ClassificationPrecedence, canonicalPrecedence()) {
		return errors.New("classification precedence drifted")
	}
	if !plan.ExactRefRevalidationRequired || !plan.AncestryRevalidationRequired || !plan.ReceiptDependencyRevalidationRequired ||
		!plan.ExportAndRollbackEvidenceRequired || !plan.SeparateDestructiveAuthorizationRequired || !plan.DeletionCandidatesRemainNonExecutable {
		return errors.New("retention or destructive-authorization safeguards are incomplete")
	}
	if plan.OperationalCapacityConsumptionAuthorized || plan.GameOrMO2AccessAuthorized || plan.FilesystemMutationAuthorized ||
		plan.BranchDeletionAuthorized || plan.BranchDeletionExecuted || plan.SourcePromotionAuthorized ||
		plan.ProductionMergeAuthorized || plan.PublicReleaseAuthorized || plan.Event182Authorized {
		return errors.New("plan grants prohibited capacity, access, mutation, deletion, promotion, release, or Event182 authority")
	}
	if len(plan.Records) == 0 || len(plan.Records) > MaxRecords {
		return errors.New("record count is outside bounds")
	}
	seen := map[string]bool{}
	previous := ""
	for _, record := range plan.Records {
		candidate := candidateFromRecord(record)
		if err := validateCandidate(candidate); err != nil {
			return err
		}
		folded := strings.ToLower(record.RefName)
		if seen[folded] || (previous != "" && previous >= record.RefName) {
			return errors.New("records are duplicated or not canonically ordered")
		}
		seen[folded] = true
		previous = record.RefName
		expected := classify(candidate)
		if !reflect.DeepEqual(record, expected) {
			return fmt.Errorf("classification drifted for %s", record.RefName)
		}
	}
	if !sha64.MatchString(plan.PlanSealSHA256) {
		return errors.New("plan seal is invalid")
	}
	want, err := planSeal(plan)
	if err != nil {
		return err
	}
	if want != plan.PlanSealSHA256 {
		return errors.New("plan seal does not bind canonical semantics")
	}
	return nil
}

func DecodePlan(raw []byte) (Plan, error) {
	if len(raw) == 0 || len(raw) > MaxRawPlanBytes {
		return Plan{}, fmt.Errorf("plan document size %d is outside 1..%d", len(raw), MaxRawPlanBytes)
	}
	if err := rejectDuplicateOrCaseFoldEquivalentJSONKeys(raw); err != nil {
		return Plan{}, err
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.DisallowUnknownFields()
	var plan Plan
	if err := decoder.Decode(&plan); err != nil {
		return Plan{}, err
	}
	if err := requireJSONEOF(decoder); err != nil {
		return Plan{}, err
	}
	canonical, err := json.Marshal(plan)
	if err != nil {
		return Plan{}, err
	}
	if !bytes.Equal(raw, canonical) {
		return Plan{}, errors.New("plan raw bytes are not canonical")
	}
	if err := ValidatePlan(plan); err != nil {
		return Plan{}, err
	}
	return plan, nil
}

func EncodePlan(plan Plan) ([]byte, error) {
	if err := ValidatePlan(plan); err != nil {
		return nil, err
	}
	return json.Marshal(plan)
}

func canonicalPrecedence() []string {
	return []string{
		CategoryProtectedEvidence,
		CategoryActiveDependency,
		CategorySupersededRepair,
		CategoryDeletionCandidate,
	}
}

func classify(candidate Candidate) Record {
	category := CategoryActiveDependency
	reasons := make([]string, 0, 12)

	protected := false
	if candidate.DefaultBranch {
		protected = true
		reasons = append(reasons, "DEFAULT_BRANCH")
	}
	if candidate.ReceiptIntroductions > 0 {
		protected = true
		reasons = append(reasons, "RECEIPT_INTRODUCTION")
	}
	if candidate.DescendantReceiptDependencies > 0 {
		protected = true
		reasons = append(reasons, "DESCENDANT_RECEIPT_DEPENDENCY")
	}
	if candidate.HasUnpushedLocalCommits {
		protected = true
		reasons = append(reasons, "UNPUSHED_LOCAL_COMMITS")
	}
	if protected {
		category = CategoryProtectedEvidence
	} else {
		active := false
		if candidate.OpenPullRequest {
			active = true
			reasons = append(reasons, "OPEN_PULL_REQUEST")
		}
		if candidate.ActiveWorkflow {
			active = true
			reasons = append(reasons, "ACTIVE_WORKFLOW")
		}
		if candidate.ActiveDependentRefs > 0 {
			active = true
			reasons = append(reasons, "ACTIVE_DEPENDENT_REF")
		}
		if active || !candidate.Superseded {
			category = CategoryActiveDependency
			if !active {
				reasons = append(reasons, "NO_SUPERSEDED_EVIDENCE")
			}
		} else {
			reasons = append(reasons, "SUPERSEDED_MARKER")
			complete := true
			if !candidate.ExactRefRevalidated {
				complete = false
				reasons = append(reasons, "EXACT_REF_REVALIDATION_MISSING")
			}
			if !candidate.AncestryRevalidated {
				complete = false
				reasons = append(reasons, "ANCESTRY_REVALIDATION_MISSING")
			}
			if !candidate.ReceiptDependencyRevalidated {
				complete = false
				reasons = append(reasons, "RECEIPT_DEPENDENCY_REVALIDATION_MISSING")
			}
			if candidate.ExportEvidenceSHA256 == "" {
				complete = false
				reasons = append(reasons, "EXPORT_EVIDENCE_MISSING")
			}
			if candidate.RollbackEvidenceSHA256 == "" {
				complete = false
				reasons = append(reasons, "ROLLBACK_EVIDENCE_MISSING")
			}
			if complete {
				category = CategoryDeletionCandidate
				reasons = append(reasons, "SEPARATE_DESTRUCTIVE_AUTHORIZATION_REQUIRED")
			} else {
				category = CategorySupersededRepair
			}
		}
	}
	sort.Strings(reasons)
	return Record{
		RefName:                       candidate.RefName,
		CommitSHA:                     candidate.CommitSHA,
		TreeSHA:                       candidate.TreeSHA,
		RefKind:                       candidate.RefKind,
		DefaultBranch:                 candidate.DefaultBranch,
		OpenPullRequest:               candidate.OpenPullRequest,
		ActiveWorkflow:                candidate.ActiveWorkflow,
		ReceiptIntroductions:          candidate.ReceiptIntroductions,
		DescendantReceiptDependencies: candidate.DescendantReceiptDependencies,
		ActiveDependentRefs:           candidate.ActiveDependentRefs,
		HasUnpushedLocalCommits:       candidate.HasUnpushedLocalCommits,
		Superseded:                    candidate.Superseded,
		ExactRefRevalidated:           candidate.ExactRefRevalidated,
		AncestryRevalidated:           candidate.AncestryRevalidated,
		ReceiptDependencyRevalidated:  candidate.ReceiptDependencyRevalidated,
		ExportEvidenceSHA256:          candidate.ExportEvidenceSHA256,
		RollbackEvidenceSHA256:        candidate.RollbackEvidenceSHA256,
		Category:                      category,
		Reasons:                       reasons,
		DeletionReviewEligible:        category == CategoryDeletionCandidate,
		DeletionAuthorized:            false,
		DeletionExecuted:              false,
	}
}

func candidateFromRecord(record Record) Candidate {
	return Candidate{
		RefName:                       record.RefName,
		CommitSHA:                     record.CommitSHA,
		TreeSHA:                       record.TreeSHA,
		RefKind:                       record.RefKind,
		DefaultBranch:                 record.DefaultBranch,
		OpenPullRequest:               record.OpenPullRequest,
		ActiveWorkflow:                record.ActiveWorkflow,
		ReceiptIntroductions:          record.ReceiptIntroductions,
		DescendantReceiptDependencies: record.DescendantReceiptDependencies,
		ActiveDependentRefs:           record.ActiveDependentRefs,
		HasUnpushedLocalCommits:       record.HasUnpushedLocalCommits,
		Superseded:                    record.Superseded,
		ExactRefRevalidated:           record.ExactRefRevalidated,
		AncestryRevalidated:           record.AncestryRevalidated,
		ReceiptDependencyRevalidated:  record.ReceiptDependencyRevalidated,
		ExportEvidenceSHA256:          record.ExportEvidenceSHA256,
		RollbackEvidenceSHA256:        record.RollbackEvidenceSHA256,
	}
}

func validateCandidate(candidate Candidate) error {
	if !validRefName(candidate.RefName) {
		return errors.New("ref name is invalid")
	}
	if !sha40.MatchString(candidate.CommitSHA) || !sha40.MatchString(candidate.TreeSHA) || candidate.CommitSHA == candidate.TreeSHA {
		return errors.New("commit/tree identity is invalid")
	}
	switch candidate.RefKind {
	case "ROUTING", "VALIDATION", "ARCHIVE", "REPAIR", "AUDIT", "STAGING", "DEFAULT", "OTHER":
	default:
		return errors.New("ref kind is invalid")
	}
	for _, count := range []int{candidate.ReceiptIntroductions, candidate.DescendantReceiptDependencies, candidate.ActiveDependentRefs} {
		if count < 0 || count > 1_000_000 {
			return errors.New("evidence count is outside bounds")
		}
	}
	for _, value := range []string{candidate.ExportEvidenceSHA256, candidate.RollbackEvidenceSHA256} {
		if value != "" && !sha64.MatchString(value) {
			return errors.New("export or rollback evidence SHA-256 is invalid")
		}
	}
	return nil
}

func validRefName(value string) bool {
	if !refPattern.MatchString(value) || strings.Contains(value, "..") || strings.Contains(value, "@{") ||
		strings.Contains(value, "//") || strings.Contains(value, "\\") || strings.HasSuffix(value, ".lock") ||
		strings.Contains(strings.ToLower(value), "users/") || strings.Contains(value, ":") {
		return false
	}
	return true
}

func planSeal(plan Plan) (string, error) {
	clone := plan
	clone.PlanSealSHA256 = ""
	raw, err := json.Marshal(clone)
	if err != nil {
		return "", err
	}
	sum := sha256.Sum256(raw)
	return hex.EncodeToString(sum[:]), nil
}

func rejectDuplicateOrCaseFoldEquivalentJSONKeys(raw []byte) error {
	decoder := json.NewDecoder(bytes.NewReader(raw))
	decoder.UseNumber()
	if err := walkJSONValue(decoder); err != nil {
		return err
	}
	return requireJSONEOF(decoder)
}

func walkJSONValue(decoder *json.Decoder) error {
	token, err := decoder.Token()
	if err != nil {
		return err
	}
	delimiter, ok := token.(json.Delim)
	if !ok {
		return nil
	}
	switch delimiter {
	case '{':
		seen := map[string]string{}
		for decoder.More() {
			keyToken, err := decoder.Token()
			if err != nil {
				return err
			}
			key, ok := keyToken.(string)
			if !ok {
				return errors.New("JSON object key is not a string")
			}
			folded := strings.ToLower(key)
			if previous, exists := seen[folded]; exists {
				return fmt.Errorf("duplicate or case-fold-equivalent JSON key %q conflicts with %q", key, previous)
			}
			seen[folded] = key
			if err := walkJSONValue(decoder); err != nil {
				return err
			}
		}
		end, err := decoder.Token()
		if err != nil || end != json.Delim('}') {
			return errors.New("unterminated JSON object")
		}
	case '[':
		for decoder.More() {
			if err := walkJSONValue(decoder); err != nil {
				return err
			}
		}
		end, err := decoder.Token()
		if err != nil || end != json.Delim(']') {
			return errors.New("unterminated JSON array")
		}
	default:
		return errors.New("unexpected JSON delimiter")
	}
	return nil
}

func requireJSONEOF(decoder *json.Decoder) error {
	var extra any
	err := decoder.Decode(&extra)
	if errors.Is(err, io.EOF) {
		return nil
	}
	if err == nil {
		return errors.New("unexpected trailing JSON value")
	}
	return err
}
