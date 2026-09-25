package localizationcoverage

import (
	"bytes"
	"strings"
	"testing"
)

const whitespaceBaseSource = "Synthetic English source 00"

// TestValidateRejectsWhitespaceOnlyTranslation pins the rule that a
// "translated" target which is only the English source padded with
// whitespace (ASCII space, tab, CRLF, NBSP, U+3000) is unchanged English
// source and must be rejected with an empty Report.
//
// NOTE: against the pre-fix implementation these subtests reproduce
// failures: Validate compares entry.TargetText and source.SourceText with
// exact string equality, so padded targets pass and err is nil.
func TestValidateRejectsWhitespaceOnlyTranslation(t *testing.T) {
	tests := []struct {
		name       string
		sourceText string
		targetText string
	}{
		{
			name:       "leading and trailing ascii spaces",
			sourceText: whitespaceBaseSource,
			targetText: " " + whitespaceBaseSource + " ",
		},
		{
			name:       "leading and trailing tabs",
			sourceText: whitespaceBaseSource,
			targetText: "\t" + whitespaceBaseSource + "\t",
		},
		{
			name:       "leading and trailing crlf",
			sourceText: whitespaceBaseSource,
			targetText: "\r\n" + whitespaceBaseSource + "\r\n",
		},
		{
			name:       "leading and trailing nbsp",
			sourceText: whitespaceBaseSource,
			targetText: "\u00a0" + whitespaceBaseSource + "\u00a0",
		},
		{
			name:       "leading and trailing fullwidth space u+3000",
			sourceText: whitespaceBaseSource,
			targetText: "\u3000" + whitespaceBaseSource + "\u3000",
		},
		{
			name:       "padded source unpadded target",
			sourceText: " " + whitespaceBaseSource + " ",
			targetText: whitespaceBaseSource,
		},
		{
			name:       "different padding on both sides",
			sourceText: "\t" + whitespaceBaseSource + " ",
			targetText: whitespaceBaseSource + "\u3000",
		},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			policyBytes, _, _, _, _ := validInputs(t)
			inventory := validInventory()
			inventory.Entries[0].SourceText = test.sourceText
			inventoryBytes := mustJSON(t, inventory)
			coverage := validCoverage(t, inventoryBytes, inventory)
			coverage.Entries[0].TargetText = test.targetText
			coverageBytes := mustJSON(t, coverage)

			policyBefore := append([]byte(nil), policyBytes...)
			inventoryBefore := append([]byte(nil), inventoryBytes...)
			coverageBefore := append([]byte(nil), coverageBytes...)

			report, err := Validate(policyBytes, inventoryBytes, coverageBytes)
			if err == nil || !strings.Contains(err.Error(), "unchanged English source") {
				t.Fatalf("expected unchanged English source failure, got report=%+v err=%v", report, err)
			}
			if report != (Report{}) {
				t.Fatalf("expected empty report on failure, got %+v", report)
			}
			if !bytes.Equal(policyBytes, policyBefore) || !bytes.Equal(inventoryBytes, inventoryBefore) || !bytes.Equal(coverageBytes, coverageBefore) {
				t.Fatal("Validate mutated the input byte slices")
			}
		})
	}
}

func TestValidateAcceptsRealChineseTranslation(t *testing.T) {
	policyBytes, _, _, inventory, _ := validInputs(t)
	inventoryBytes := mustJSON(t, inventory)
	coverage := validCoverage(t, inventoryBytes, inventory)
	coverage.Entries[0].TargetText = "真實繁體中文翻譯內容，與英文原文不同。"
	report, err := Validate(policyBytes, inventoryBytes, mustJSON(t, coverage))
	if err != nil {
		t.Fatalf("expected real Chinese translation to be accepted, got %v", err)
	}
	if report.Total != 10 || report.Translated != 10 || report.ApprovedPreserve != 0 {
		t.Fatalf("unexpected report: %+v", report)
	}
}

func TestValidateAcceptsApprovedPreserveExactSourceWithReason(t *testing.T) {
	policyBytes, _, _, inventory, _ := validInputs(t)
	inventoryBytes := mustJSON(t, inventory)
	coverage := validCoverage(t, inventoryBytes, inventory)
	coverage.Entries[0].TargetText = inventory.Entries[0].SourceText
	coverage.Entries[0].TranslationStatus = "approved-preserve"
	coverage.Entries[0].PreserveReason = "Established name intentionally retained after zh-TW review."
	report, err := Validate(policyBytes, inventoryBytes, mustJSON(t, coverage))
	if err != nil {
		t.Fatalf("expected approved-preserve with exact source and reason to be accepted, got %v", err)
	}
	if report.ApprovedPreserve != 1 || report.Translated != 9 {
		t.Fatalf("unexpected report: %+v", report)
	}
}

func TestValidateRejectsPaddedApprovedPreserve(t *testing.T) {
	policyBytes, _, _, inventory, _ := validInputs(t)
	inventoryBytes := mustJSON(t, inventory)
	coverage := validCoverage(t, inventoryBytes, inventory)
	coverage.Entries[0].TargetText = " " + inventory.Entries[0].SourceText + " "
	coverage.Entries[0].TranslationStatus = "approved-preserve"
	coverage.Entries[0].PreserveReason = "Established name intentionally retained after zh-TW review."
	_, err := Validate(policyBytes, inventoryBytes, mustJSON(t, coverage))
	if err == nil || !strings.Contains(err.Error(), "approved-preserve target differs from source") {
		t.Fatalf("expected padded approved-preserve rejection, got %v", err)
	}
}
