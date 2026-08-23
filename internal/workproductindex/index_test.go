package workproductindex

import (
	"encoding/json"
	"math"
	"strings"
	"testing"
)

const (
	hashA = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	hashB = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
	hashC = "cccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccccc"
	hashD = "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"
	hashE = "eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"
	hashF = "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
)

func validInput() InputDocument {
	return InputDocument{
		SchemaVersion: InputSchemaVersion,
		Evidence: []EvidenceRecord{
			{ID: "ev-hot-001", SubjectWorkProductID: "wp-archive-001", SubjectContentSHA256: hashF, Tier: EvidenceTierHot, ContentSHA256: hashA, SizeBytes: 32, RetentionClass: RetentionActive},
			{ID: "ev-cold-001", SubjectWorkProductID: "wp-archive-001", SubjectContentSHA256: hashF, Tier: EvidenceTierCold, ContentSHA256: hashB, SizeBytes: 64, RetentionClass: RetentionArchive, SummarySHA256: hashC, Restorable: true, RestoreVerificationSHA256: hashD},
		},
		WorkProducts: []WorkProduct{
			{ID: "wp-archive-001", Kind: "archive", SourceIdentitySHA256: hashE, ContentSHA256: hashF, SizeBytes: 128, Status: StatusVerifiedPresent, EvidenceRefs: []string{"ev-cold-001", "ev-hot-001"}, DirtyScopes: []string{"archive"}},
		},
	}
}

func TestBuildDeterministicAndPrivacySafe(t *testing.T) {
	in := validInput()
	a, err := Build(in, DefaultOptions())
	if err != nil {
		t.Fatal(err)
	}
	b, err := Build(in, DefaultOptions())
	if err != nil {
		t.Fatal(err)
	}
	if a.IndexSHA256 != b.IndexSHA256 || a.HandoffSHA256 != b.HandoffSHA256 {
		t.Fatal("deterministic identities drifted")
	}
	if !a.Safety.DevelopmentOnly || !a.Safety.ExactIdentityRequired || !a.Safety.HotColdEvidenceSeparated || !a.Safety.ColdEvidenceRestoreVerificationRequired || !a.Safety.ContentAddressedEvidenceRequired || !a.Safety.DeterministicHandoff {
		t.Fatal("required safety flags are not closed")
	}
	if a.Safety.FilesystemReadAuthorized || a.Safety.FilesystemWriteAuthorized || a.Safety.ProviderCallsAuthorized || a.Safety.NetworkCallsAuthorized || a.Safety.InstallationAuthorized || a.Safety.FormalProfileWriteAuthorized || a.Safety.MODActivationAuthorized || a.Safety.LOOTExecutionAuthorized || a.Safety.LoadOrderPlanningAuthorized || a.Safety.LoadOrderApplyAuthorized || a.Safety.RuntimeSupervisorIntegrationAuthorized || a.Safety.CloudAutomaticInvocation || a.Safety.SourcePromotionToMainAuthorized {
		t.Fatal("production boundary opened")
	}
	raw, err := json.Marshal(a)
	if err != nil {
		t.Fatal(err)
	}
	for _, forbidden := range []string{`"absolute_path":`, `"profile_name":`, `"account_name":`, `"repository_owner":`, `"installation_id":`, `"provider_url":`} {
		if strings.Contains(string(raw), forbidden) {
			t.Fatalf("serialized forbidden field %q", forbidden)
		}
	}
}

func TestBuildSortsRecordsButRequiresSortedReferences(t *testing.T) {
	in := validInput()
	in.Evidence = []EvidenceRecord{in.Evidence[1], in.Evidence[0]}
	out, err := Build(in, DefaultOptions())
	if err != nil {
		t.Fatal(err)
	}
	if out.Evidence[0].ID != "ev-cold-001" || out.Evidence[1].ID != "ev-hot-001" {
		t.Fatal("evidence index was not deterministically sorted")
	}

	in = validInput()
	in.WorkProducts[0].EvidenceRefs = []string{"ev-hot-001", "ev-cold-001"}
	if _, err := Build(in, DefaultOptions()); err == nil {
		t.Fatal("unsorted evidence references were accepted")
	}
}

func TestBuildRejectsColdEvidenceWithoutRestoreProof(t *testing.T) {
	in := validInput()
	in.Evidence[1].RestoreVerificationSHA256 = ""
	if _, err := Build(in, DefaultOptions()); err == nil {
		t.Fatal("cold evidence without restore proof was accepted")
	}
}

func TestBuildRejectsMismatchedEvidenceSubject(t *testing.T) {
	in := validInput()
	in.Evidence[0].SubjectContentSHA256 = hashE
	if _, err := Build(in, DefaultOptions()); err == nil {
		t.Fatal("evidence bound to a different subject content identity was accepted")
	}
}

func TestBuildRejectsColdEvidenceWithoutArchiveRetention(t *testing.T) {
	in := validInput()
	in.Evidence[1].RetentionClass = RetentionRecent
	if _, err := Build(in, DefaultOptions()); err == nil {
		t.Fatal("cold evidence without archive retention was accepted")
	}
}

func TestBuildRejectsHotEvidenceClaimingRestoreState(t *testing.T) {
	in := validInput()
	in.Evidence[0].Restorable = true
	if _, err := Build(in, DefaultOptions()); err == nil {
		t.Fatal("hot evidence claiming restore state was accepted")
	}
}

func TestBuildRejectsUnmappedEvidenceClaim(t *testing.T) {
	in := validInput()
	in.WorkProducts[0].Status = StatusUnmapped
	if _, err := Build(in, DefaultOptions()); err == nil {
		t.Fatal("unmapped product with evidence was accepted")
	}
}

func TestBuildRejectsOrphanEvidence(t *testing.T) {
	in := validInput()
	in.WorkProducts[0].EvidenceRefs = []string{"ev-hot-001"}
	if _, err := Build(in, DefaultOptions()); err == nil {
		t.Fatal("orphan evidence was accepted")
	}
}

func TestBuildRejectsUnknownEvidenceRef(t *testing.T) {
	in := validInput()
	in.WorkProducts[0].EvidenceRefs = []string{"ev-missing-001"}
	if _, err := Build(in, DefaultOptions()); err == nil {
		t.Fatal("unknown evidence reference was accepted")
	}
}

func TestBuildRejectsDuplicateContentIdentity(t *testing.T) {
	in := validInput()
	in.Evidence[1].ContentSHA256 = in.Evidence[0].ContentSHA256
	if _, err := Build(in, DefaultOptions()); err == nil {
		t.Fatal("duplicate evidence content identity was accepted")
	}
}

func TestBuildFailsClosedOnAggregateOverflow(t *testing.T) {
	in := validInput()
	in.Evidence = nil
	in.WorkProducts = []WorkProduct{
		{ID: "wp-one-001", Kind: "archive", SourceIdentitySHA256: hashA, ContentSHA256: hashB, SizeBytes: math.MaxUint64 - 8, Status: StatusVerifyRequired, DirtyScopes: []string{"archive"}},
		{ID: "wp-two-001", Kind: "archive", SourceIdentitySHA256: hashC, ContentSHA256: hashD, SizeBytes: 16, Status: StatusVerifyRequired, DirtyScopes: []string{"archive"}},
	}
	opts := DefaultOptions()
	opts.MaxSingleBytes = math.MaxUint64
	opts.MaxAggregateBytes = math.MaxUint64
	if _, err := Build(in, opts); err == nil {
		t.Fatal("aggregate overflow was accepted")
	}
}

func TestBuildRejectsUnsupportedDirtyScopeAndPathLikeIdentity(t *testing.T) {
	in := validInput()
	in.WorkProducts[0].DirtyScopes = []string{"unknown"}
	if _, err := Build(in, DefaultOptions()); err == nil {
		t.Fatal("unknown dirty scope was accepted")
	}

	in = validInput()
	in.WorkProducts[0].ID = "wp/archive"
	if _, err := Build(in, DefaultOptions()); err == nil {
		t.Fatal("path-like work-product identity was accepted")
	}
}
