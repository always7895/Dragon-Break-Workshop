package workproductindex

import (
	"encoding/json"
	"math"
	"strings"
	"testing"
)

const (
	hash1 = "1111111111111111111111111111111111111111111111111111111111111111"
	hash2 = "2222222222222222222222222222222222222222222222222222222222222222"
	hash3 = "3333333333333333333333333333333333333333333333333333333333333333"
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
			{ID: "ev-summary-001", SubjectWorkProductID: "wp-summary-001", SubjectContentSHA256: hashC, Tier: EvidenceTierHot, ContentSHA256: hash1, SizeBytes: 16, RetentionClass: RetentionActive},
			{ID: "ev-restore-001", SubjectWorkProductID: "wp-restore-001", SubjectContentSHA256: hashD, Tier: EvidenceTierHot, ContentSHA256: hash2, SizeBytes: 16, RetentionClass: RetentionRecent},
		},
		WorkProducts: []WorkProduct{
			{ID: "wp-archive-001", Kind: "archive", SourceIdentitySHA256: hashE, ContentSHA256: hashF, SizeBytes: 128, Status: StatusVerifiedPresent, EvidenceRefs: []string{"ev-cold-001", "ev-hot-001"}, DirtyScopes: []string{"archive"}},
			{ID: "wp-summary-001", Kind: "sidecar_summary", SourceIdentitySHA256: hashB, ContentSHA256: hashC, SizeBytes: 24, Status: StatusVerifiedPresent, EvidenceRefs: []string{"ev-summary-001"}, DirtyScopes: []string{"evidence"}},
			{ID: "wp-restore-001", Kind: "validation_receipt", SourceIdentitySHA256: hashB, ContentSHA256: hashD, SizeBytes: 24, Status: StatusVerifiedPresent, EvidenceRefs: []string{"ev-restore-001"}, DirtyScopes: []string{"evidence"}},
		},
	}
}

func buildInput(input InputDocument, opts Options) (IndexDocument, error) {
	raw, err := json.Marshal(input)
	if err != nil {
		return IndexDocument{}, err
	}
	return buildBytesWithOptions(raw, opts)
}

func TestBuildDeterministicAndPrivacySafe(t *testing.T) {
	in := validInput()
	a, err := buildInput(in, DefaultOptions())
	if err != nil {
		t.Fatal(err)
	}
	b, err := buildInput(in, DefaultOptions())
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
	in.Evidence[0], in.Evidence[1] = in.Evidence[1], in.Evidence[0]
	out, err := buildInput(in, DefaultOptions())
	if err != nil {
		t.Fatal(err)
	}
	if out.Evidence[0].ID != "ev-cold-001" || out.Evidence[1].ID != "ev-hot-001" {
		t.Fatal("evidence index was not deterministically sorted")
	}

	in = validInput()
	in.WorkProducts[0].EvidenceRefs = []string{"ev-hot-001", "ev-cold-001"}
	if _, err := buildInput(in, DefaultOptions()); err == nil {
		t.Fatal("unsorted evidence references were accepted")
	}
}

func TestBuildRejectsColdEvidenceWithoutRestoreProof(t *testing.T) {
	in := validInput()
	in.Evidence[1].RestoreVerificationSHA256 = ""
	if _, err := buildInput(in, DefaultOptions()); err == nil {
		t.Fatal("cold evidence without restore proof was accepted")
	}
}

func TestBuildRejectsColdEvidenceWithUnresolvedOrMismatchedSupport(t *testing.T) {
	t.Run("missing summary work product", func(t *testing.T) {
		in := validInput()
		in.Evidence[1].SummarySHA256 = hash3
		if _, err := buildInput(in, DefaultOptions()); err == nil {
			t.Fatal("cold evidence with an unresolved sidecar-summary identity was accepted")
		}
	})

	t.Run("summary not bound to archived content", func(t *testing.T) {
		in := validInput()
		in.WorkProducts[1].SourceIdentitySHA256 = hashA
		if _, err := buildInput(in, DefaultOptions()); err == nil {
			t.Fatal("cold evidence with a sidecar summary bound to different content was accepted")
		}
	})

	t.Run("restore identity has wrong work-product kind", func(t *testing.T) {
		in := validInput()
		in.WorkProducts[2].Kind = "generated_output"
		if _, err := buildInput(in, DefaultOptions()); err == nil {
			t.Fatal("cold evidence with a non-receipt restore identity was accepted")
		}
	})

	t.Run("restore support is not verified present", func(t *testing.T) {
		in := validInput()
		in.WorkProducts[2].Status = StatusVerifyRequired
		if _, err := buildInput(in, DefaultOptions()); err == nil {
			t.Fatal("cold evidence with an unverified restore support work product was accepted")
		}
	})

	t.Run("summary support has only cold proof", func(t *testing.T) {
		in := validInput()
		in.Evidence[2].Tier = EvidenceTierCold
		in.Evidence[2].RetentionClass = RetentionArchive
		in.Evidence[2].Restorable = true
		in.Evidence[2].SummarySHA256 = hashC
		in.Evidence[2].RestoreVerificationSHA256 = hashD
		if _, err := buildInput(in, DefaultOptions()); err == nil {
			t.Fatal("cold evidence with circular-only sidecar-summary proof was accepted")
		}
	})

	t.Run("restore support has only cold proof", func(t *testing.T) {
		in := validInput()
		in.Evidence[3].Tier = EvidenceTierCold
		in.Evidence[3].RetentionClass = RetentionArchive
		in.Evidence[3].Restorable = true
		in.Evidence[3].SummarySHA256 = hashC
		in.Evidence[3].RestoreVerificationSHA256 = hashD
		if _, err := buildInput(in, DefaultOptions()); err == nil {
			t.Fatal("cold evidence with circular-only restore proof was accepted")
		}
	})
}

func TestBuildRejectsMismatchedEvidenceSubject(t *testing.T) {
	in := validInput()
	in.Evidence[0].SubjectContentSHA256 = hashE
	if _, err := buildInput(in, DefaultOptions()); err == nil {
		t.Fatal("evidence bound to a different subject content identity was accepted")
	}
}

func TestBuildRejectsColdEvidenceWithoutArchiveRetention(t *testing.T) {
	in := validInput()
	in.Evidence[1].RetentionClass = RetentionRecent
	if _, err := buildInput(in, DefaultOptions()); err == nil {
		t.Fatal("cold evidence without archive retention was accepted")
	}
}

func TestBuildRejectsHotEvidenceClaimingRestoreState(t *testing.T) {
	in := validInput()
	in.Evidence[0].Restorable = true
	if _, err := buildInput(in, DefaultOptions()); err == nil {
		t.Fatal("hot evidence claiming restore state was accepted")
	}
}

func TestBuildRejectsUnmappedEvidenceClaim(t *testing.T) {
	in := validInput()
	in.WorkProducts[0].Status = StatusUnmapped
	if _, err := buildInput(in, DefaultOptions()); err == nil {
		t.Fatal("unmapped product with evidence was accepted")
	}
}

func TestBuildRejectsOrphanEvidence(t *testing.T) {
	in := validInput()
	in.WorkProducts[0].EvidenceRefs = []string{"ev-hot-001"}
	if _, err := buildInput(in, DefaultOptions()); err == nil {
		t.Fatal("orphan evidence was accepted")
	}
}

func TestBuildRejectsUnknownEvidenceRef(t *testing.T) {
	in := validInput()
	in.WorkProducts[0].EvidenceRefs = []string{"ev-missing-001"}
	if _, err := buildInput(in, DefaultOptions()); err == nil {
		t.Fatal("unknown evidence reference was accepted")
	}
}

func TestBuildRejectsDuplicateContentIdentity(t *testing.T) {
	in := validInput()
	in.Evidence[1].ContentSHA256 = in.Evidence[0].ContentSHA256
	if _, err := buildInput(in, DefaultOptions()); err == nil {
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
	if _, err := buildInput(in, opts); err == nil {
		t.Fatal("aggregate overflow was accepted")
	}
}

func TestBuildRejectsUnsupportedDirtyScopeAndPathLikeIdentity(t *testing.T) {
	in := validInput()
	in.WorkProducts[0].DirtyScopes = []string{"unknown"}
	if _, err := buildInput(in, DefaultOptions()); err == nil {
		t.Fatal("unknown dirty scope was accepted")
	}

	in = validInput()
	in.WorkProducts[0].ID = "wp/archive"
	if _, err := buildInput(in, DefaultOptions()); err == nil {
		t.Fatal("path-like work-product identity was accepted")
	}
}

func TestBuildBytesRejectsUnknownFieldAndBindsExactBytes(t *testing.T) {
	in := validInput()
	raw, err := json.Marshal(in)
	if err != nil {
		t.Fatal(err)
	}
	out, err := BuildBytes(raw)
	if err != nil {
		t.Fatal(err)
	}
	spaced := append([]byte(" \n"), raw...)
	outSpaced, err := BuildBytes(spaced)
	if err != nil {
		t.Fatal(err)
	}
	if out.InputDocumentSHA256 == outSpaced.InputDocumentSHA256 {
		t.Fatal("exact input byte binding did not change with input bytes")
	}

	unknown := append([]byte(nil), raw...)
	unknown = append(unknown[:len(unknown)-1], []byte(`,"unexpected":true}`)...)
	if _, err := BuildBytes(unknown); err == nil {
		t.Fatal("unknown JSON field was accepted")
	}
}

func TestBuildBytesRejectsDuplicateKeysTrailingJSONAndOversize(t *testing.T) {
	if _, err := BuildBytes([]byte(`{"schema_version":"modops.event134-work-product-evidence-input.v1","schema_version":"modops.event134-work-product-evidence-input.v1","work_products":[],"evidence":[]}`)); err == nil {
		t.Fatal("duplicate JSON object key was accepted")
	}
	if _, err := BuildBytes([]byte(`{"schema_version":"modops.event134-work-product-evidence-input.v1","Schema_Version":"modops.event134-work-product-evidence-input.v1","work_products":[],"evidence":[]}`)); err == nil {
		t.Fatal("non-canonical case-variant JSON field was accepted")
	}
	if _, err := BuildBytes([]byte(`{"schema_version":"modops.event134-work-product-evidence-input.v1","work_products":[],"evidence":[]} {}`)); err == nil {
		t.Fatal("trailing JSON was accepted")
	}
	if _, err := BuildBytes(make([]byte, MaxControlDocumentBytes+1)); err == nil {
		t.Fatal("oversized control document was accepted")
	}
}
