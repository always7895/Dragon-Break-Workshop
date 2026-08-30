package branchretention

import (
	"bytes"
	"crypto/sha1"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"reflect"
	"sort"
	"strings"
	"testing"
)

func testSHA40(label string) string {
	sum := sha1.Sum([]byte(label))
	return hex.EncodeToString(sum[:])
}

func testSHA64(label string) string {
	sum := sha256.Sum256([]byte(label))
	return hex.EncodeToString(sum[:])
}

func candidate(label, kind string) Candidate {
	return Candidate{
		RefName:   "refs/heads/" + label,
		CommitSHA: testSHA40(label + "-commit"),
		TreeSHA:   testSHA40(label + "-tree"),
		RefKind:   kind,
	}
}

func validSpec() Spec {
	protected := candidate("validated-evidence", "VALIDATION")
	protected.ReceiptIntroductions = 1
	protected.ExactRefRevalidated = true
	protected.AncestryRevalidated = true
	protected.ReceiptDependencyRevalidated = true

	active := candidate("active-routing", "ROUTING")
	active.OpenPullRequest = true
	active.ActiveWorkflow = true

	superseded := candidate("superseded-repair", "REPAIR")
	superseded.Superseded = true
	superseded.ExactRefRevalidated = true

	deletionCandidate := candidate("deletion-review", "STAGING")
	deletionCandidate.Superseded = true
	deletionCandidate.ExactRefRevalidated = true
	deletionCandidate.AncestryRevalidated = true
	deletionCandidate.ReceiptDependencyRevalidated = true
	deletionCandidate.ExportEvidenceSHA256 = testSHA64("export")
	deletionCandidate.RollbackEvidenceSHA256 = testSHA64("rollback")

	return Spec{
		PredecessorReceiptSHA256: testSHA64("predecessor"),
		Candidates:               []Candidate{deletionCandidate, superseded, active, protected},
	}
}

func mustPlan(t *testing.T) Plan {
	t.Helper()
	plan, err := BuildPlan(validSpec())
	if err != nil {
		t.Fatal(err)
	}
	return plan
}

func recordsByRef(plan Plan) map[string]Record {
	out := make(map[string]Record, len(plan.Records))
	for _, record := range plan.Records {
		out[record.RefName] = record
	}
	return out
}

func TestBuildPlanClassifiesRefsFailClosedAndNeverAuthorizesDeletion(t *testing.T) {
	plan := mustPlan(t)
	records := recordsByRef(plan)

	if records["refs/heads/validated-evidence"].Category != CategoryProtectedEvidence {
		t.Fatal("receipt-bearing evidence was not protected")
	}
	if records["refs/heads/active-routing"].Category != CategoryActiveDependency {
		t.Fatal("active routing ref was not retained as a dependency")
	}
	if records["refs/heads/superseded-repair"].Category != CategorySupersededRepair {
		t.Fatal("incompletely proven superseded ref became a deletion candidate")
	}
	candidate := records["refs/heads/deletion-review"]
	if candidate.Category != CategoryDeletionCandidate || !candidate.DeletionReviewEligible ||
		candidate.DeletionAuthorized || candidate.DeletionExecuted {
		t.Fatal("deletion candidate did not remain non-executable and unauthorized")
	}
	if plan.OperationalCapacityConsumptionAuthorized || plan.GameOrMO2AccessAuthorized ||
		plan.FilesystemMutationAuthorized || plan.BranchDeletionAuthorized || plan.BranchDeletionExecuted ||
		plan.SourcePromotionAuthorized || plan.ProductionMergeAuthorized || plan.PublicReleaseAuthorized ||
		plan.Event182Authorized {
		t.Fatal("plan widened authority")
	}
	for _, record := range plan.Records {
		if !sort.StringsAreSorted(record.Reasons) {
			t.Fatalf("reasons are not canonical for %s", record.RefName)
		}
	}
}

func TestClassificationPrecedenceProtectsEvidenceBeforeSupersededStatus(t *testing.T) {
	spec := validSpec()
	item := candidate("default-branch", "DEFAULT")
	item.DefaultBranch = true
	item.Superseded = true
	item.ExactRefRevalidated = true
	item.AncestryRevalidated = true
	item.ReceiptDependencyRevalidated = true
	item.ExportEvidenceSHA256 = testSHA64("default-export")
	item.RollbackEvidenceSHA256 = testSHA64("default-rollback")
	spec.Candidates = []Candidate{item}

	plan, err := BuildPlan(spec)
	if err != nil {
		t.Fatal(err)
	}
	if plan.Records[0].Category != CategoryProtectedEvidence || plan.Records[0].DeletionReviewEligible {
		t.Fatal("default branch was not protected by precedence")
	}

	item = candidate("active-superseded", "REPAIR")
	item.Superseded = true
	item.OpenPullRequest = true
	item.ExactRefRevalidated = true
	item.AncestryRevalidated = true
	item.ReceiptDependencyRevalidated = true
	item.ExportEvidenceSHA256 = testSHA64("active-export")
	item.RollbackEvidenceSHA256 = testSHA64("active-rollback")
	spec.Candidates = []Candidate{item}
	plan, err = BuildPlan(spec)
	if err != nil {
		t.Fatal(err)
	}
	if plan.Records[0].Category != CategoryActiveDependency {
		t.Fatal("open pull request did not outrank superseded status")
	}
}

func TestBuildPlanRejectsInvalidAndAmbiguousRefEvidence(t *testing.T) {
	spec := validSpec()
	spec.Candidates[0].RefName = "refs/heads/../unsafe"
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("unsafe ref name accepted")
	}

	spec = validSpec()
	spec.Candidates[0].CommitSHA = "not-a-sha"
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("invalid commit SHA accepted")
	}

	spec = validSpec()
	duplicate := spec.Candidates[0]
	duplicate.RefName = strings.ToUpper(spec.Candidates[0].RefName)
	duplicate.CommitSHA = testSHA40("duplicate-commit")
	duplicate.TreeSHA = testSHA40("duplicate-tree")
	spec.Candidates = append(spec.Candidates, duplicate)
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("case-fold-equivalent duplicate ref accepted")
	}

	spec = validSpec()
	spec.Candidates[0].ReceiptIntroductions = -1
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("negative receipt evidence count accepted")
	}

	spec = validSpec()
	spec.Candidates[0].ExportEvidenceSHA256 = "bad"
	if _, err := BuildPlan(spec); err == nil {
		t.Fatal("invalid export evidence hash accepted")
	}
}

func TestValidatePlanRejectsClassificationSealAndAuthorityTampering(t *testing.T) {
	plan := mustPlan(t)
	plan.Records[0].Category = CategoryProtectedEvidence
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("classification tampering accepted")
	}

	plan = mustPlan(t)
	plan.Records[0].DeletionAuthorized = true
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("record deletion authority accepted")
	}

	plan = mustPlan(t)
	plan.BranchDeletionAuthorized = true
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("plan deletion authority accepted")
	}

	plan = mustPlan(t)
	plan.OperationalCapacityConsumptionAuthorized = true
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("operational capacity authority accepted")
	}

	plan = mustPlan(t)
	plan.Event182Authorized = true
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("Event182 authority accepted")
	}

	plan = mustPlan(t)
	plan.PlanSealSHA256 = testSHA64("tampered-seal")
	if err := ValidatePlan(plan); err == nil {
		t.Fatal("invalid plan seal accepted")
	}
}

func TestBuildAndEncodeAreDeterministicAcrossCandidateOrder(t *testing.T) {
	specA := validSpec()
	specB := validSpec()
	for i, j := 0, len(specB.Candidates)-1; i < j; i, j = i+1, j-1 {
		specB.Candidates[i], specB.Candidates[j] = specB.Candidates[j], specB.Candidates[i]
	}
	planA, err := BuildPlan(specA)
	if err != nil {
		t.Fatal(err)
	}
	planB, err := BuildPlan(specB)
	if err != nil {
		t.Fatal(err)
	}
	rawA, err := EncodePlan(planA)
	if err != nil {
		t.Fatal(err)
	}
	rawB, err := EncodePlan(planB)
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(rawA, rawB) || planA.PlanSealSHA256 != planB.PlanSealSHA256 {
		t.Fatal("candidate input order changed canonical plan bytes")
	}
}

func TestDecodePlanRejectsUnknownDuplicateCaseFoldWhitespaceAndOversize(t *testing.T) {
	plan := mustPlan(t)
	raw, err := EncodePlan(plan)
	if err != nil {
		t.Fatal(err)
	}
	decoded, err := DecodePlan(raw)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(decoded, plan) {
		t.Fatal("canonical round trip drifted")
	}

	var object map[string]any
	if err := json.Unmarshal(raw, &object); err != nil {
		t.Fatal(err)
	}
	object["unexpected_field"] = true
	unknown, _ := json.Marshal(object)
	if _, err := DecodePlan(unknown); err == nil {
		t.Fatal("unknown top-level JSON field accepted")
	}

	records := object["records"].([]any)
	first := records[0].(map[string]any)
	first["unexpected_record_field"] = true
	unknownRecord, _ := json.Marshal(object)
	if _, err := DecodePlan(unknownRecord); err == nil {
		t.Fatal("unknown record JSON field accepted")
	}

	duplicate := []byte(`{"schema_version":"` + SchemaVersion + `","schema_version":"` + SchemaVersion + `"}`)
	if _, err := DecodePlan(duplicate); err == nil {
		t.Fatal("duplicate JSON key accepted")
	}
	caseFold := []byte(`{"schema_version":"` + SchemaVersion + `","Schema_Version":"` + SchemaVersion + `"}`)
	if _, err := DecodePlan(caseFold); err == nil {
		t.Fatal("case-fold-equivalent JSON key accepted")
	}
	if _, err := DecodePlan(append([]byte(" "), raw...)); err == nil {
		t.Fatal("noncanonical whitespace accepted")
	}
	if _, err := DecodePlan(bytes.Repeat([]byte("x"), MaxRawPlanBytes+1)); err == nil {
		t.Fatal("oversize plan accepted")
	}
}
