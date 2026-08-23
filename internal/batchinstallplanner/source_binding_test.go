package batchinstallplanner

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/workproductindex"
)

const (
	hashF = "ffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffffff"
	hash0 = "0000000000000000000000000000000000000000000000000000000000000000"
	hash1 = "1111111111111111111111111111111111111111111111111111111111111111"
	hash2 = "2222222222222222222222222222222222222222222222222222222222222222"
)

func validEvent134Raw(t *testing.T) ([]byte, workproductindex.IndexDocument) {
	t.Helper()
	input := workproductindex.InputDocument{
		SchemaVersion: workproductindex.InputSchemaVersion,
		WorkProducts: []workproductindex.WorkProduct{
			{ID: "alpha-source", Kind: "archive", SourceIdentitySHA256: hashA, ContentSHA256: hashB, SizeBytes: 100, Status: workproductindex.StatusVerifiedPresent, EvidenceRefs: []string{"alpha-proof"}, DirtyScopes: []string{"archive"}},
			{ID: "beta-source", Kind: "archive", SourceIdentitySHA256: hashB, ContentSHA256: hashC, SizeBytes: 200, Status: workproductindex.StatusVerifiedPresent, EvidenceRefs: []string{"beta-proof"}, DirtyScopes: []string{"archive"}},
			{ID: "delta-source", Kind: "archive", SourceIdentitySHA256: hashD, ContentSHA256: hashE, SizeBytes: 50, Status: workproductindex.StatusVerifiedPresent, EvidenceRefs: []string{"delta-proof"}, DirtyScopes: []string{"archive"}},
			{ID: "gamma-source", Kind: "archive", SourceIdentitySHA256: hashC, ContentSHA256: hashD, SizeBytes: 300, Status: workproductindex.StatusVerifiedPresent, EvidenceRefs: []string{"gamma-proof"}, DirtyScopes: []string{"archive"}},
		},
		Evidence: []workproductindex.EvidenceRecord{
			{ID: "alpha-proof", SubjectWorkProductID: "alpha-source", SubjectContentSHA256: hashB, Tier: workproductindex.EvidenceTierHot, ContentSHA256: hashF, SizeBytes: 10, RetentionClass: workproductindex.RetentionActive},
			{ID: "beta-proof", SubjectWorkProductID: "beta-source", SubjectContentSHA256: hashC, Tier: workproductindex.EvidenceTierHot, ContentSHA256: hash0, SizeBytes: 10, RetentionClass: workproductindex.RetentionActive},
			{ID: "delta-proof", SubjectWorkProductID: "delta-source", SubjectContentSHA256: hashE, Tier: workproductindex.EvidenceTierHot, ContentSHA256: hash1, SizeBytes: 10, RetentionClass: workproductindex.RetentionActive},
			{ID: "gamma-proof", SubjectWorkProductID: "gamma-source", SubjectContentSHA256: hashD, Tier: workproductindex.EvidenceTierHot, ContentSHA256: hash2, SizeBytes: 10, RetentionClass: workproductindex.RetentionActive},
		},
	}
	inputRaw, err := json.Marshal(input)
	if err != nil {
		t.Fatal(err)
	}
	index, err := workproductindex.BuildBytes(inputRaw)
	if err != nil {
		t.Fatal(err)
	}
	raw, err := json.Marshal(index)
	if err != nil {
		t.Fatal(err)
	}
	return raw, index
}

func event134Binding(t *testing.T) ([]byte, string, string) {
	t.Helper()
	raw, index := validEvent134Raw(t)
	sum := sha256.Sum256(raw)
	return raw, hex.EncodeToString(sum[:]), index.IndexSHA256
}

func buildFromRawForTest(t *testing.T, event135Raw, inputRaw []byte) (OutputDocument, error) {
	t.Helper()
	event134Raw, _, _ := event134Binding(t)
	return BuildFromRaw(event134Raw, event135Raw, inputRaw)
}

func TestRejectsUnverifiedOrFabricatedCandidateSource(t *testing.T) {
	input := baseInput()
	input.Mods[0].ContentSHA256 = hashE
	eventRaw, inputRaw := marshalDocs(t, validEvent135(t), input)
	if _, err := buildFromRawForTest(t, eventRaw, inputRaw); err == nil || !strings.Contains(err.Error(), "not backed by an Event134 verified install-source") {
		t.Fatalf("expected fabricated source rejection, got %v", err)
	}
}

func TestRejectsDuplicateEvent134SourceReuse(t *testing.T) {
	input := baseInput()
	input.Mods[1].SourceIdentitySHA256 = input.Mods[0].SourceIdentitySHA256
	input.Mods[1].ContentSHA256 = input.Mods[0].ContentSHA256
	input.Mods[1].SizeBytes = input.Mods[0].SizeBytes
	eventRaw, inputRaw := marshalDocs(t, validEvent135(t), input)
	if _, err := buildFromRawForTest(t, eventRaw, inputRaw); err == nil || !strings.Contains(err.Error(), "reuse the same Event134 source work product") {
		t.Fatalf("expected duplicate source reuse rejection, got %v", err)
	}
}

func TestRejectsEvent134RawByteBindingDrift(t *testing.T) {
	event134Raw, _, _ := event134Binding(t)
	event135 := validEvent135(t)
	event135Raw, inputRaw := marshalDocs(t, event135, baseInput())
	event134Raw = append(event134Raw, '\n')
	if _, err := BuildFromRaw(event134Raw, event135Raw, inputRaw); err == nil || !strings.Contains(err.Error(), "raw document does not match") {
		t.Fatalf("expected exact Event134 byte-binding rejection, got %v", err)
	}
}

func TestRejectsEvent134SafetyDrift(t *testing.T) {
	event134Raw, index := validEvent134Raw(t)
	_ = event134Raw
	index.Safety.FilesystemReadAuthorized = true
	index.IndexSHA256 = ""
	sha, err := canonicalSHA(index)
	if err != nil {
		t.Fatal(err)
	}
	index.IndexSHA256 = sha
	tamperedRaw, err := json.Marshal(index)
	if err != nil {
		t.Fatal(err)
	}
	sum := sha256.Sum256(tamperedRaw)
	event135 := validEvent135(t)
	event135.SourceEvent134DocumentSHA256 = hex.EncodeToString(sum[:])
	event135.SourceEvent134IndexSHA256 = index.IndexSHA256
	event135.AttestationSHA256 = ""
	event135.AttestationSHA256, err = canonicalSHA(event135)
	if err != nil {
		t.Fatal(err)
	}
	event135Raw, inputRaw := marshalDocs(t, event135, baseInput())
	if _, err := BuildFromRaw(tamperedRaw, event135Raw, inputRaw); err == nil || !strings.Contains(err.Error(), "Event134 safety boundary") {
		t.Fatalf("expected Event134 safety-drift rejection, got %v", err)
	}
}
