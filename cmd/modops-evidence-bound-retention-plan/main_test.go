package main

import (
	"bytes"
	"encoding/json"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/retentionplan"
	"skyrimmodops/supervisor/internal/workproductindex"
)

func TestRunAdmitsStrictEvidenceBoundRetentionPlan(t *testing.T) {
	paths := writeCLIFixture(t, false)
	var out bytes.Buffer
	if err := run([]string{
		"--event134-input", paths.event134Input,
		"--event134-index", paths.event134Index,
		"--retention-input", paths.retentionInput,
	}, &out); err != nil {
		t.Fatalf("run() error = %v", err)
	}
	var admission retentionplan.Admission
	if err := json.Unmarshal(out.Bytes(), &admission); err != nil {
		t.Fatalf("decode CLI output: %v", err)
	}
	if !admission.StrictRawJSONCLIAdmission || admission.SemanticEvidenceTypingComplete || admission.StrictAdmissionSafeToDeleteEnabled {
		t.Fatalf("unexpected strict admission result: %+v", admission)
	}
	if admission.Plan.Counts.SafeToDelete != 0 || admission.Plan.Decisions[0].Disposition != retentionplan.DispositionKeepUntilFreeze {
		t.Fatalf("CLI admitted untyped evidence as deletable: %+v", admission.Plan)
	}
}

func TestRunRejectsNonCanonicalRetentionJSON(t *testing.T) {
	paths := writeCLIFixture(t, true)
	var out bytes.Buffer
	err := run([]string{
		"--event134-input", paths.event134Input,
		"--event134-index", paths.event134Index,
		"--retention-input", paths.retentionInput,
	}, &out)
	if err == nil || !strings.Contains(err.Error(), "canonical lowercase snake_case") {
		t.Fatalf("non-canonical JSON error = %v", err)
	}
}

type cliPaths struct {
	event134Input  string
	event134Index  string
	retentionInput string
}

func writeCLIFixture(t *testing.T, corruptRetentionKey bool) cliPaths {
	t.Helper()
	lower := func(value string) string { return strings.Repeat(value, 64) }
	event134 := workproductindex.InputDocument{
		SchemaVersion: workproductindex.InputSchemaVersion,
		WorkProducts: []workproductindex.WorkProduct{
			{
				ID:                   "archive-old",
				Kind:                 "archive",
				SourceIdentitySHA256: lower("a"),
				ContentSHA256:        lower("b"),
				SizeBytes:            4096,
				Status:               workproductindex.StatusVerifiedPresent,
				EvidenceRefs:         []string{"evidence-freeze", "evidence-install", "evidence-replace", "evidence-rollback"},
				DirtyScopes:          []string{"archive"},
			},
		},
		Evidence: []workproductindex.EvidenceRecord{
			{ID: "evidence-freeze", SubjectWorkProductID: "archive-old", SubjectContentSHA256: lower("b"), Tier: workproductindex.EvidenceTierHot, ContentSHA256: lower("f"), SizeBytes: 101, RetentionClass: workproductindex.RetentionActive},
			{ID: "evidence-install", SubjectWorkProductID: "archive-old", SubjectContentSHA256: lower("b"), Tier: workproductindex.EvidenceTierHot, ContentSHA256: lower("c"), SizeBytes: 102, RetentionClass: workproductindex.RetentionActive},
			{ID: "evidence-replace", SubjectWorkProductID: "archive-old", SubjectContentSHA256: lower("b"), Tier: workproductindex.EvidenceTierHot, ContentSHA256: lower("d"), SizeBytes: 103, RetentionClass: workproductindex.RetentionActive},
			{ID: "evidence-rollback", SubjectWorkProductID: "archive-old", SubjectContentSHA256: lower("b"), Tier: workproductindex.EvidenceTierHot, ContentSHA256: lower("e"), SizeBytes: 104, RetentionClass: workproductindex.RetentionActive},
		},
	}
	event134Raw, err := json.Marshal(event134)
	if err != nil {
		t.Fatalf("marshal Event134 fixture: %v", err)
	}
	index, err := workproductindex.BuildBytes(event134Raw)
	if err != nil {
		t.Fatalf("build Event134 index: %v", err)
	}
	indexRaw, err := json.Marshal(index)
	if err != nil {
		t.Fatalf("marshal Event134 index: %v", err)
	}

	retention := retentionplan.InputDocument{
		SchemaVersion:  retentionplan.InputSchemaVersion,
		EvaluationUnix: 1770000000,
		Artifacts: []retentionplan.Artifact{
			{
				ID:                           "archive:old",
				Kind:                         retentionplan.KindModArchive,
				WorkProductID:                "archive-old",
				SourceIdentitySHA256:         strings.Repeat("A", 64),
				ContentSHA256:                strings.Repeat("B", 64),
				SizeBytes:                    4096,
				InstalledState:               retentionplan.InstalledNotInstalled,
				InstalledStateEvidenceSHA256: strings.Repeat("C", 64),
				ReplacementState:             retentionplan.ReplacementFullyReplaced,
				ReplacementCoverageSHA256:    strings.Repeat("D", 64),
				RollbackEvidenceSHA256:       strings.Repeat("E", 64),
				ModsetFreezeEvidenceSHA256:   strings.Repeat("F", 64),
				InstalledStateVerified:       true,
				ReplacementCoverageComplete:  true,
				RollbackEvidenceComplete:     true,
				ModsetFreezeEvidenceComplete: true,
			},
		},
	}
	retentionRaw, err := json.Marshal(retention)
	if err != nil {
		t.Fatalf("marshal retention fixture: %v", err)
	}
	if corruptRetentionKey {
		retentionRaw = []byte(strings.Replace(string(retentionRaw), `"schema_version"`, `"Schema_version"`, 1))
	}

	dir := t.TempDir()
	paths := cliPaths{
		event134Input:  filepath.Join(dir, "event134-input.json"),
		event134Index:  filepath.Join(dir, "event134-index.json"),
		retentionInput: filepath.Join(dir, "retention-input.json"),
	}
	for path, data := range map[string][]byte{
		paths.event134Input:  event134Raw,
		paths.event134Index:  indexRaw,
		paths.retentionInput: retentionRaw,
	} {
		if err := os.WriteFile(path, data, 0o600); err != nil {
			t.Fatalf("write CLI fixture: %v", err)
		}
	}
	return paths
}
