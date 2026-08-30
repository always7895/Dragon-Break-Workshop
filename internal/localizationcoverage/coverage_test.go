package localizationcoverage

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"strings"
	"testing"
)

func mustJSON(t *testing.T, value any) []byte {
	t.Helper()
	data, err := json.Marshal(value)
	if err != nil {
		t.Fatal(err)
	}
	return data
}

func validPolicy() Policy {
	return Policy{
		SchemaVersion:                         PolicySchemaVersion,
		Event:                                 95,
		ParentEvent:                           94,
		Scope:                                 "DEVELOPMENT_LOCALIZATION_CONTRACT_ONLY",
		ParentValidatedHeadSHA:                "85c841ab8b6853e68e145092cbeb80faa9663cac",
		SourceLanguage:                        "en",
		GameNativeLanguage:                    "en",
		TargetLocale:                          "zh-TW",
		GameLanguageSettingMutationAuthorized: false,
		LocalizationDeliveryModel:             "translation_overlay_or_patch",
		PlayerVisibleEnglishFallbackAllowed:   false,
		RequiredCoveragePercent:               100,
		MachineTranslationWithoutZHTWReviewAllowed:     false,
		SimplifiedChineseAsTargetAllowed:               false,
		ApprovedPreserveRequiresReason:                 true,
		SemanticQARequired:                             true,
		OpenCCOnlyIsSufficientForFinalQA:               false,
		EnglishRemainderIsHardFailure:                  true,
		SimplifiedChineseRemainderIsHardFailure:        true,
		PlaceholderAndControlTokenPreservationRequired: true,
		EncodingAndGlyphValidationRequired:             true,
		UIOverflowAndTruncationReviewRequired:          true,
		TaiwanTerminologyReviewRequired:                true,
		CompletionRequiresRealWindowsInventoryEvidence: true,
		FullLocalizationCompleted:                      false,
		PlannedOutputRoot:                              "build/localization/zh-TW",
		SupportedSourceFormats:                         []string{"strings", "dlstrings", "ilstrings", "ui_text", "mcm_text", "runtime_message"},
		HighRiskTerminologyReview:                      []string{"发/發/髮", "后/後", "里/裡", "面/麵", "干/乾/幹", "只/隻", "复/復/複"},
		RequiredOrigins:                                []string{"base_game", "official_content", "mods"},
		RequiredSurfaces: []string{
			"ui_hud_menus",
			"dialogue_subtitles",
			"quests_objectives",
			"items_equipment",
			"spells_perks_effects",
			"locations_map_markers",
			"books_notes_journals",
			"loading_screens_tips",
			"notifications_prompts",
			"mcm_and_mod_configuration",
		},
		RuntimeSafetyContractUnchanged: true,
		DevelopmentOnly:                true,
		ProductionScopeIncluded:        false,
		ProductionBoundaries: map[string]bool{
			"formal_profile_write":       false,
			"mod_activation":             false,
			"loot_apply":                 false,
			"load_order_apply":           false,
			"cloud_automatic_invocation": false,
		},
	}
}

func validInventory() SourceInventory {
	policy := validPolicy()
	entries := make([]SourceEntry, 0, len(policy.RequiredSurfaces))
	for index, surface := range policy.RequiredSurfaces {
		origin := "mods"
		if index == 0 {
			origin = "base_game"
		} else if index == 1 {
			origin = "official_content"
		}
		entries = append(entries, SourceEntry{
			ID:         fmt.Sprintf("entry-%02d", index),
			Origin:     origin,
			Surface:    surface,
			SourceText: fmt.Sprintf("Synthetic English source %02d", index),
		})
	}
	return SourceInventory{
		SchemaVersion:      InventorySchemaVersion,
		SourceLanguage:     "en",
		GameNativeLanguage: "en",
		Entries:            entries,
	}
}

func validCoverage(t *testing.T, inventoryBytes []byte, inventory SourceInventory) CoverageManifest {
	t.Helper()
	sum := sha256.Sum256(inventoryBytes)
	entries := make([]CoverageEntry, 0, len(inventory.Entries))
	for index, source := range inventory.Entries {
		entries = append(entries, CoverageEntry{
			ID:                source.ID,
			TargetText:        fmt.Sprintf("台灣繁體中文翻譯 %02d", index),
			TranslationStatus: "translated",
			ZHTWReviewed:      true,
		})
	}
	return CoverageManifest{
		SchemaVersion:         CoverageSchemaVersion,
		TargetLocale:          "zh-TW",
		SourceInventorySHA256: strings.ToUpper(hex.EncodeToString(sum[:])),
		Entries:               entries,
	}
}

func validInputs(t *testing.T) ([]byte, []byte, []byte, SourceInventory, CoverageManifest) {
	t.Helper()
	policyBytes := mustJSON(t, validPolicy())
	inventory := validInventory()
	inventoryBytes := mustJSON(t, inventory)
	coverage := validCoverage(t, inventoryBytes, inventory)
	coverageBytes := mustJSON(t, coverage)
	return policyBytes, inventoryBytes, coverageBytes, inventory, coverage
}

func TestValidateCompleteCoverage(t *testing.T) {
	policyBytes, inventoryBytes, coverageBytes, _, _ := validInputs(t)
	report, err := Validate(policyBytes, inventoryBytes, coverageBytes)
	if err != nil {
		t.Fatal(err)
	}
	if report.Total != 10 || report.Translated != 10 || report.ApprovedPreserve != 0 {
		t.Fatalf("unexpected report: %+v", report)
	}
}

func TestValidateRejectsDuplicateOrCaseFoldEquivalentJSONKeys(t *testing.T) {
	policyBytes, inventoryBytes, coverageBytes, _, _ := validInputs(t)
	tests := []struct {
		name      string
		policy    []byte
		inventory []byte
		coverage  []byte
	}{
		{
			name:      "case-fold-equivalent policy authority",
			policy:    []byte(strings.Replace(string(policyBytes), `"game_language_setting_mutation_authorized":`, `"Game_Language_Setting_Mutation_Authorized":true,"game_language_setting_mutation_authorized":`, 1)),
			inventory: inventoryBytes,
			coverage:  coverageBytes,
		},
		{
			name:      "exact nested inventory key",
			policy:    policyBytes,
			inventory: []byte(strings.Replace(string(inventoryBytes), `"id":`, `"id":"shadow","id":`, 1)),
			coverage:  coverageBytes,
		},
		{
			name:      "case-fold-equivalent nested coverage review",
			policy:    policyBytes,
			inventory: inventoryBytes,
			coverage:  []byte(strings.Replace(string(coverageBytes), `"zh_tw_reviewed":`, `"ZH_TW_REVIEWED":false,"zh_tw_reviewed":`, 1)),
		},
	}
	for _, test := range tests {
		t.Run(test.name, func(t *testing.T) {
			if _, err := Validate(test.policy, test.inventory, test.coverage); err == nil || !strings.Contains(err.Error(), "duplicate JSON object key") {
				t.Fatalf("expected duplicate-key rejection, got %v", err)
			}
		})
	}
}

func TestValidateRejectsMissingCoverage(t *testing.T) {
	policyBytes, inventoryBytes, _, _, coverage := validInputs(t)
	coverage.Entries = coverage.Entries[:len(coverage.Entries)-1]
	_, err := Validate(policyBytes, inventoryBytes, mustJSON(t, coverage))
	if err == nil || !strings.Contains(err.Error(), "coverage entry count") {
		t.Fatalf("expected coverage count failure, got %v", err)
	}
}

func TestValidateRejectsEnglishFallbackMarkedTranslated(t *testing.T) {
	policyBytes, inventoryBytes, _, inventory, coverage := validInputs(t)
	coverage.Entries[0].TargetText = inventory.Entries[0].SourceText
	_, err := Validate(policyBytes, inventoryBytes, mustJSON(t, coverage))
	if err == nil || !strings.Contains(err.Error(), "unchanged English source") {
		t.Fatalf("expected English fallback failure, got %v", err)
	}
}

func TestValidateApprovedPreserveRequiresReason(t *testing.T) {
	policyBytes, inventoryBytes, _, inventory, coverage := validInputs(t)
	coverage.Entries[0].TargetText = inventory.Entries[0].SourceText
	coverage.Entries[0].TranslationStatus = "approved-preserve"
	_, err := Validate(policyBytes, inventoryBytes, mustJSON(t, coverage))
	if err == nil || !strings.Contains(err.Error(), "lacks reason") {
		t.Fatalf("expected preserve reason failure, got %v", err)
	}

	coverage.Entries[0].PreserveReason = "Established name intentionally retained after zh-TW review."
	report, err := Validate(policyBytes, inventoryBytes, mustJSON(t, coverage))
	if err != nil {
		t.Fatal(err)
	}
	if report.ApprovedPreserve != 1 || report.Translated != 9 {
		t.Fatalf("unexpected preserve report: %+v", report)
	}
}

func TestValidateRejectsInventoryBindingMismatch(t *testing.T) {
	policyBytes, inventoryBytes, _, _, coverage := validInputs(t)
	coverage.SourceInventorySHA256 = strings.Repeat("A", 64)
	_, err := Validate(policyBytes, inventoryBytes, mustJSON(t, coverage))
	if err == nil || !strings.Contains(err.Error(), "SHA-256 binding mismatch") {
		t.Fatalf("expected inventory binding failure, got %v", err)
	}
}

func TestValidateRejectsGameNativeLanguageChange(t *testing.T) {
	policy := validPolicy()
	policy.GameNativeLanguage = "zh-TW"
	inventory := validInventory()
	inventoryBytes := mustJSON(t, inventory)
	coverage := validCoverage(t, inventoryBytes, inventory)
	_, err := Validate(mustJSON(t, policy), inventoryBytes, mustJSON(t, coverage))
	if err == nil || !strings.Contains(err.Error(), "source/native language must remain English") {
		t.Fatalf("expected native language failure, got %v", err)
	}
}

func TestValidateRejectsUnreviewedTarget(t *testing.T) {
	policyBytes, inventoryBytes, _, _, coverage := validInputs(t)
	coverage.Entries[0].ZHTWReviewed = false
	_, err := Validate(policyBytes, inventoryBytes, mustJSON(t, coverage))
	if err == nil || !strings.Contains(err.Error(), "not zh-TW reviewed") {
		t.Fatalf("expected review failure, got %v", err)
	}
}

func TestValidateRejectsOpenCCOnlyFinalQA(t *testing.T) {
	policy := validPolicy()
	policy.OpenCCOnlyIsSufficientForFinalQA = true
	if err := ValidatePolicy(policy); err == nil || !strings.Contains(err.Error(), "character conversion alone is insufficient") {
		t.Fatalf("expected semantic QA failure, got %v", err)
	}
}

func TestValidateRejectsPrematureCompletionClaim(t *testing.T) {
	policy := validPolicy()
	policy.FullLocalizationCompleted = true
	if err := ValidatePolicy(policy); err == nil || !strings.Contains(err.Error(), "must not claim full localization completion") {
		t.Fatalf("expected premature completion failure, got %v", err)
	}
}
