package localizationcoverage

import (
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"regexp"
	"strings"
	"unicode"

	"skyrimmodops/supervisor/internal/jsonx"
)

const (
	PolicySchemaVersion    = "modops.event95-zh-tw-localization-policy.v1"
	InventorySchemaVersion = "modops.localization-source-inventory.v1"
	CoverageSchemaVersion  = "modops.zh-tw-localization-coverage.v1"
)

var (
	sha256UpperPattern = regexp.MustCompile(`^[A-F0-9]{64}$`)
	gitSHA40Pattern    = regexp.MustCompile(`^[0-9a-f]{40}$`)
)

type Policy struct {
	// Descriptive metadata does not alter coverage requirements or runtime authority.
	TargetLanguageName                             string          `json:"target_language_name,omitempty"`
	PlayerVisibleScope                             []string        `json:"player_visible_scope,omitempty"`
	NonPlayerVisibleExemptions                     []string        `json:"non_player_visible_exemptions,omitempty"`
	SchemaVersion                                  string          `json:"schema_version"`
	Event                                          int             `json:"event"`
	ParentEvent                                    int             `json:"parent_event"`
	Scope                                          string          `json:"scope"`
	ParentValidatedHeadSHA                         string          `json:"parent_validated_head_sha"`
	SourceLanguage                                 string          `json:"source_language"`
	GameNativeLanguage                             string          `json:"game_native_language"`
	TargetLocale                                   string          `json:"target_locale"`
	GameLanguageSettingMutationAuthorized          bool            `json:"game_language_setting_mutation_authorized"`
	LocalizationDeliveryModel                      string          `json:"localization_delivery_model"`
	PlayerVisibleEnglishFallbackAllowed            bool            `json:"player_visible_english_fallback_allowed"`
	RequiredCoveragePercent                        int             `json:"required_coverage_percent"`
	MachineTranslationWithoutZHTWReviewAllowed     bool            `json:"machine_translation_without_zh_tw_review_allowed"`
	SimplifiedChineseAsTargetAllowed               bool            `json:"simplified_chinese_as_target_allowed"`
	ApprovedPreserveRequiresReason                 bool            `json:"approved_preserve_requires_reason"`
	SemanticQARequired                             bool            `json:"semantic_qa_required"`
	OpenCCOnlyIsSufficientForFinalQA               bool            `json:"opencc_only_is_sufficient_for_final_qa"`
	EnglishRemainderIsHardFailure                  bool            `json:"english_remainder_is_hard_failure"`
	SimplifiedChineseRemainderIsHardFailure        bool            `json:"simplified_chinese_remainder_is_hard_failure"`
	PlaceholderAndControlTokenPreservationRequired bool            `json:"placeholder_and_control_token_preservation_required"`
	EncodingAndGlyphValidationRequired             bool            `json:"encoding_and_glyph_validation_required"`
	UIOverflowAndTruncationReviewRequired          bool            `json:"ui_overflow_and_truncation_review_required"`
	TaiwanTerminologyReviewRequired                bool            `json:"taiwan_terminology_review_required"`
	CompletionRequiresRealWindowsInventoryEvidence bool            `json:"completion_requires_real_windows_inventory_evidence"`
	FullLocalizationCompleted                      bool            `json:"full_localization_completed"`
	PlannedOutputRoot                              string          `json:"planned_output_root"`
	SupportedSourceFormats                         []string        `json:"supported_source_formats"`
	HighRiskTerminologyReview                      []string        `json:"high_risk_terminology_review"`
	RequiredOrigins                                []string        `json:"required_origins"`
	RequiredSurfaces                               []string        `json:"required_surfaces"`
	RuntimeSafetyContractUnchanged                 bool            `json:"runtime_safety_contract_unchanged"`
	DevelopmentOnly                                bool            `json:"development_only"`
	ProductionScopeIncluded                        bool            `json:"production_scope_included"`
	ProductionBoundaries                           map[string]bool `json:"production_boundaries"`
}

type SourceInventory struct {
	SchemaVersion      string        `json:"schema_version"`
	SourceLanguage     string        `json:"source_language"`
	GameNativeLanguage string        `json:"game_native_language"`
	Entries            []SourceEntry `json:"entries"`
}

type SourceEntry struct {
	ID         string `json:"id"`
	Origin     string `json:"origin"`
	Surface    string `json:"surface"`
	SourceText string `json:"source_text"`
}

type CoverageManifest struct {
	SchemaVersion         string          `json:"schema_version"`
	TargetLocale          string          `json:"target_locale"`
	SourceInventorySHA256 string          `json:"source_inventory_sha256"`
	Entries               []CoverageEntry `json:"entries"`
}

type CoverageEntry struct {
	ID                string `json:"id"`
	TargetText        string `json:"target_text"`
	TranslationStatus string `json:"translation_status"`
	ZHTWReviewed      bool   `json:"zh_tw_reviewed"`
	PreserveReason    string `json:"preserve_reason,omitempty"`
}

type Report struct {
	Total            int
	Translated       int
	ApprovedPreserve int
}

func decodeStrict(data []byte, dst any) error {
	return jsonx.DecodeOneUnique(data, dst, true, true)
}

func localizationIDKey(id string) (string, error) {
	trimmed := strings.TrimSpace(id)
	if trimmed == "" {
		return "", fmt.Errorf("id is empty")
	}
	if id != trimmed {
		return "", fmt.Errorf("id %q has non-canonical surrounding whitespace", id)
	}

	var key strings.Builder
	for _, r := range id {
		canonical := r
		for folded := unicode.SimpleFold(r); folded != r; folded = unicode.SimpleFold(folded) {
			if folded < canonical {
				canonical = folded
			}
		}
		key.WriteRune(canonical)
	}
	return key.String(), nil
}

func setFrom(values []string, label string) (map[string]struct{}, error) {
	out := make(map[string]struct{}, len(values))
	for _, value := range values {
		value = strings.TrimSpace(value)
		if value == "" {
			return nil, fmt.Errorf("%s contains an empty value", label)
		}
		if _, exists := out[value]; exists {
			return nil, fmt.Errorf("%s contains duplicate %q", label, value)
		}
		out[value] = struct{}{}
	}
	if len(out) == 0 {
		return nil, fmt.Errorf("%s is empty", label)
	}
	return out, nil
}

func exactSet(values []string, expected []string, label string) error {
	actual, err := setFrom(values, label)
	if err != nil {
		return err
	}
	if len(actual) != len(expected) {
		return fmt.Errorf("%s has unexpected value count", label)
	}
	for _, value := range expected {
		if _, ok := actual[value]; !ok {
			return fmt.Errorf("%s is missing required value %q", label, value)
		}
	}
	return nil
}

func ValidatePolicy(policy Policy) error {
	if policy.SchemaVersion != PolicySchemaVersion {
		return fmt.Errorf("unexpected policy schema %q", policy.SchemaVersion)
	}
	if policy.Event != 95 || policy.ParentEvent != 94 {
		return fmt.Errorf("unexpected event lineage %d <- %d", policy.Event, policy.ParentEvent)
	}
	if policy.Scope != "DEVELOPMENT_LOCALIZATION_CONTRACT_ONLY" {
		return fmt.Errorf("unexpected scope %q", policy.Scope)
	}
	if !gitSHA40Pattern.MatchString(policy.ParentValidatedHeadSHA) {
		return fmt.Errorf("invalid parent validated head SHA")
	}
	if policy.ParentValidatedHeadSHA != "85c841ab8b6853e68e145092cbeb80faa9663cac" {
		return fmt.Errorf("unexpected Event94 parent head")
	}
	if policy.SourceLanguage != "en" || policy.GameNativeLanguage != "en" {
		return fmt.Errorf("Skyrim source/native language must remain English")
	}
	if policy.TargetLocale != "zh-TW" {
		return fmt.Errorf("target locale must be zh-TW")
	}
	if policy.GameLanguageSettingMutationAuthorized {
		return fmt.Errorf("game language setting mutation must remain unauthorized")
	}
	if policy.LocalizationDeliveryModel != "translation_overlay_or_patch" {
		return fmt.Errorf("unexpected localization delivery model")
	}
	if policy.PlayerVisibleEnglishFallbackAllowed {
		return fmt.Errorf("player-visible English fallback must be disallowed")
	}
	if policy.RequiredCoveragePercent != 100 {
		return fmt.Errorf("required localization coverage must be 100 percent")
	}
	if policy.MachineTranslationWithoutZHTWReviewAllowed {
		return fmt.Errorf("unreviewed machine translation must be disallowed")
	}
	if policy.SimplifiedChineseAsTargetAllowed {
		return fmt.Errorf("Simplified Chinese target must be disallowed")
	}
	if !policy.ApprovedPreserveRequiresReason {
		return fmt.Errorf("approved-preserve must require a reason")
	}
	if !policy.SemanticQARequired || policy.OpenCCOnlyIsSufficientForFinalQA {
		return fmt.Errorf("semantic zh-TW QA is required; character conversion alone is insufficient")
	}
	if !policy.EnglishRemainderIsHardFailure || !policy.SimplifiedChineseRemainderIsHardFailure {
		return fmt.Errorf("player-visible English and Simplified Chinese remainders must be hard failures")
	}
	if !policy.PlaceholderAndControlTokenPreservationRequired {
		return fmt.Errorf("placeholder/control-token preservation must be required")
	}
	if !policy.EncodingAndGlyphValidationRequired {
		return fmt.Errorf("encoding/glyph validation must be required")
	}
	if !policy.UIOverflowAndTruncationReviewRequired {
		return fmt.Errorf("UI overflow/truncation review must be required")
	}
	if !policy.TaiwanTerminologyReviewRequired {
		return fmt.Errorf("Taiwan terminology review must be required")
	}
	if !policy.CompletionRequiresRealWindowsInventoryEvidence {
		return fmt.Errorf("localization completion must require real Windows inventory evidence")
	}
	if policy.FullLocalizationCompleted {
		return fmt.Errorf("Event95 contract stage must not claim full localization completion")
	}
	if policy.PlannedOutputRoot != "build/localization/zh-TW" {
		return fmt.Errorf("unexpected planned localization output root %q", policy.PlannedOutputRoot)
	}
	if err := exactSet(policy.SupportedSourceFormats, []string{
		"strings",
		"dlstrings",
		"ilstrings",
		"ui_text",
		"mcm_text",
		"runtime_message",
	}, "supported_source_formats"); err != nil {
		return err
	}
	if err := exactSet(policy.HighRiskTerminologyReview, []string{
		"发/發/髮",
		"后/後",
		"里/裡",
		"面/麵",
		"干/乾/幹",
		"只/隻",
		"复/復/複",
	}, "high_risk_terminology_review"); err != nil {
		return err
	}
	if err := exactSet(policy.RequiredOrigins, []string{"base_game", "official_content", "mods"}, "required_origins"); err != nil {
		return err
	}
	if err := exactSet(policy.RequiredSurfaces, []string{"ui_hud_menus", "dialogue_subtitles", "quests_objectives", "items_equipment", "spells_perks_effects", "locations_map_markers", "books_notes_journals", "loading_screens_tips", "notifications_prompts", "mcm_and_mod_configuration"}, "required_surfaces"); err != nil {
		return err
	}
	if !policy.RuntimeSafetyContractUnchanged || !policy.DevelopmentOnly || policy.ProductionScopeIncluded {
		return fmt.Errorf("development/runtime safety boundary mismatch")
	}
	expectedBoundaries := []string{
		"formal_profile_write",
		"mod_activation",
		"loot_apply",
		"load_order_apply",
		"cloud_automatic_invocation",
	}
	if len(policy.ProductionBoundaries) != len(expectedBoundaries) {
		return fmt.Errorf("unexpected production boundary set")
	}
	for _, name := range expectedBoundaries {
		value, exists := policy.ProductionBoundaries[name]
		if !exists || value {
			return fmt.Errorf("production boundary %q must be present and false", name)
		}
	}
	return nil
}

func Validate(policyBytes, inventoryBytes, coverageBytes []byte) (Report, error) {
	var policy Policy
	if err := decodeStrict(policyBytes, &policy); err != nil {
		return Report{}, fmt.Errorf("decode policy: %w", err)
	}
	if err := ValidatePolicy(policy); err != nil {
		return Report{}, fmt.Errorf("policy: %w", err)
	}

	var inventory SourceInventory
	if err := decodeStrict(inventoryBytes, &inventory); err != nil {
		return Report{}, fmt.Errorf("decode source inventory: %w", err)
	}
	if inventory.SchemaVersion != InventorySchemaVersion {
		return Report{}, fmt.Errorf("unexpected inventory schema %q", inventory.SchemaVersion)
	}
	if inventory.SourceLanguage != policy.SourceLanguage || inventory.GameNativeLanguage != policy.GameNativeLanguage {
		return Report{}, fmt.Errorf("inventory language contract mismatch")
	}
	if len(inventory.Entries) == 0 {
		return Report{}, fmt.Errorf("source inventory is empty")
	}

	requiredOrigins, _ := setFrom(policy.RequiredOrigins, "required_origins")
	requiredSurfaces, _ := setFrom(policy.RequiredSurfaces, "required_surfaces")
	seenOrigins := make(map[string]bool, len(requiredOrigins))
	seenSurfaces := make(map[string]bool, len(requiredSurfaces))
	sourceByID := make(map[string]SourceEntry, len(inventory.Entries))
	sourceIDByFold := make(map[string]string, len(inventory.Entries))
	for index, entry := range inventory.Entries {
		foldKey, err := localizationIDKey(entry.ID)
		if err != nil {
			return Report{}, fmt.Errorf("inventory entry %d %w", index, err)
		}
		if previous, exists := sourceIDByFold[foldKey]; exists {
			if previous == entry.ID {
				return Report{}, fmt.Errorf("duplicate inventory id %q", entry.ID)
			}
			return Report{}, fmt.Errorf("case-fold-equivalent inventory ids %q and %q", previous, entry.ID)
		}
		sourceIDByFold[foldKey] = entry.ID
		if _, exists := sourceByID[entry.ID]; exists {
			return Report{}, fmt.Errorf("duplicate inventory id %q", entry.ID)
		}
		if _, ok := requiredOrigins[entry.Origin]; !ok {
			return Report{}, fmt.Errorf("inventory id %q has unsupported origin %q", entry.ID, entry.Origin)
		}
		if _, ok := requiredSurfaces[entry.Surface]; !ok {
			return Report{}, fmt.Errorf("inventory id %q has unsupported surface %q", entry.ID, entry.Surface)
		}
		if strings.TrimSpace(entry.SourceText) == "" {
			return Report{}, fmt.Errorf("inventory id %q has empty source text", entry.ID)
		}
		sourceByID[entry.ID] = entry
		seenOrigins[entry.Origin] = true
		seenSurfaces[entry.Surface] = true
	}
	for origin := range requiredOrigins {
		if !seenOrigins[origin] {
			return Report{}, fmt.Errorf("source inventory does not cover required origin %q", origin)
		}
	}
	for surface := range requiredSurfaces {
		if !seenSurfaces[surface] {
			return Report{}, fmt.Errorf("source inventory does not cover required surface %q", surface)
		}
	}

	var coverage CoverageManifest
	if err := decodeStrict(coverageBytes, &coverage); err != nil {
		return Report{}, fmt.Errorf("decode coverage manifest: %w", err)
	}
	if coverage.SchemaVersion != CoverageSchemaVersion {
		return Report{}, fmt.Errorf("unexpected coverage schema %q", coverage.SchemaVersion)
	}
	if coverage.TargetLocale != policy.TargetLocale {
		return Report{}, fmt.Errorf("coverage target locale mismatch")
	}
	sum := sha256.Sum256(inventoryBytes)
	expectedInventorySHA := strings.ToUpper(hex.EncodeToString(sum[:]))
	if !sha256UpperPattern.MatchString(coverage.SourceInventorySHA256) || coverage.SourceInventorySHA256 != expectedInventorySHA {
		return Report{}, fmt.Errorf("source inventory SHA-256 binding mismatch")
	}
	if len(coverage.Entries) != len(inventory.Entries) {
		return Report{}, fmt.Errorf("coverage entry count %d does not match source inventory %d", len(coverage.Entries), len(inventory.Entries))
	}

	seenCoverage := make(map[string]bool, len(coverage.Entries))
	seenCoverageFold := make(map[string]string, len(coverage.Entries))
	report := Report{Total: len(inventory.Entries)}
	for index, entry := range coverage.Entries {
		foldKey, err := localizationIDKey(entry.ID)
		if err != nil {
			return Report{}, fmt.Errorf("coverage entry %d %w", index, err)
		}
		if previous, exists := seenCoverageFold[foldKey]; exists {
			if previous == entry.ID {
				return Report{}, fmt.Errorf("duplicate coverage id %q", entry.ID)
			}
			return Report{}, fmt.Errorf("case-fold-equivalent coverage ids %q and %q", previous, entry.ID)
		}
		seenCoverageFold[foldKey] = entry.ID
		source, exists := sourceByID[entry.ID]
		if !exists {
			return Report{}, fmt.Errorf("coverage entry %d references unknown id %q", index, entry.ID)
		}
		if seenCoverage[entry.ID] {
			return Report{}, fmt.Errorf("duplicate coverage id %q", entry.ID)
		}
		seenCoverage[entry.ID] = true
		target := strings.TrimSpace(entry.TargetText)
		if target == "" {
			return Report{}, fmt.Errorf("coverage id %q has empty target text", entry.ID)
		}
		if !entry.ZHTWReviewed {
			return Report{}, fmt.Errorf("coverage id %q is not zh-TW reviewed", entry.ID)
		}
		switch entry.TranslationStatus {
		case "translated":
			if target == strings.TrimSpace(source.SourceText) {
				return Report{}, fmt.Errorf("coverage id %q uses unchanged English source as translated target", entry.ID)
			}
			if strings.TrimSpace(entry.PreserveReason) != "" {
				return Report{}, fmt.Errorf("coverage id %q has preserve_reason but is translated", entry.ID)
			}
			// Structural content presence only, not glyph/language QA.
			if strings.IndexFunc(entry.TargetText, func(r rune) bool {
				return !unicode.IsSpace(r) && !unicode.IsControl(r) && !unicode.Is(unicode.Cf, r)
			}) < 0 {
				return Report{}, fmt.Errorf("coverage id %q translated target contains only whitespace/control/format characters", entry.ID)
			}
			if !preservesAliasGlobalTokens(source.SourceText, entry.TargetText) {
				return Report{}, fmt.Errorf("coverage id %q has Alias/Global token mismatch", entry.ID)
			}
			report.Translated++
		case "approved-preserve":
			if entry.TargetText != source.SourceText {
				return Report{}, fmt.Errorf("coverage id %q approved-preserve target differs from source", entry.ID)
			}
			if strings.TrimSpace(entry.PreserveReason) == "" {
				return Report{}, fmt.Errorf("coverage id %q approved-preserve lacks reason", entry.ID)
			}
			report.ApprovedPreserve++
		default:
			return Report{}, fmt.Errorf("coverage id %q has incomplete status %q", entry.ID, entry.TranslationStatus)
		}
	}
	for id := range sourceByID {
		if !seenCoverage[id] {
			return Report{}, fmt.Errorf("source inventory id %q is not localized", id)
		}
	}
	return report, nil
}
