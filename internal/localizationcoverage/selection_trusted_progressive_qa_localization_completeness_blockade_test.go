package localizationcoverage

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/e2equalification"
)

func progressiveQABlockadeFixture() e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade {
	result := e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade{
		SchemaVersion:                e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeSchemaVersion,
		ManifestEvaluationUnix:       1_800_000_000,
		LinkResolutionEvaluationUnix: 1_800_000_001,
		DevelopmentOnly:              true,
		PlanningOnly:                 true,
		ReadOnly:                     true,
		Blocked:                      true,
		BlockReason:                  e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockadeReason,
	}
	value := reflect.ValueOf(&result).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		if value.Field(index).Kind() == reflect.String && strings.HasSuffix(typeOf.Field(index).Name, "SHA256") {
			value.Field(index).SetString(strings.Repeat("A", 64))
		}
	}
	result.BindingSHA256 = progressiveQABlockadeIdentity(result)
	return result
}

func TestSelectionTrustedProgressiveQALocalizationCompletenessBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := progressiveQABlockadeFixture()
	inputs := SelectionTrustedProgressiveQALocalizationCompletenessBlockadeInputs{ProgressiveQABlockade: upstream}
	result, err := BuildSelectionTrustedProgressiveQALocalizationCompletenessBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := ValidateSelectionTrustedProgressiveQALocalizationCompletenessBlockade(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.ProgressiveQABlockadeSHA256 != upstream.BindingSHA256 ||
		result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix ||
		result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix ||
		result.SchemaVersion != SelectionTrustedProgressiveQALocalizationCompletenessBlockadeSchemaVersion ||
		result.BlockReason != SelectionTrustedProgressiveQALocalizationCompletenessBlockadeReason ||
		!result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked ||
		localizationCompletenessAuthorityOpen(result) {
		t.Fatal("localization-completeness blockade widened authority or drifted")
	}
	if result.BindingSHA256 != localizationCompletenessBlockadeIdentity(result) {
		t.Fatal("localization-completeness blockade binding drifted")
	}
}

func TestSelectionTrustedProgressiveQALocalizationCompletenessBlockadeRejectsMissingDriftedOrAuthorityWidenedPrerequisite(t *testing.T) {
	valid := progressiveQABlockadeFixture()
	for name, mutate := range map[string]func(*e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade){
		"missing": func(value *e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade) {
			*value = e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade{}
		},
		"binding": func(value *e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade) {
			value.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(value *e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade) {
			value.Blocked = false
			value.BindingSHA256 = progressiveQABlockadeIdentity(*value)
		},
		"authority": func(value *e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade) {
			value.ProgressiveQAEvaluationAuthorized = true
			value.BindingSHA256 = progressiveQABlockadeIdentity(*value)
		},
		"lineage": func(value *e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade) {
			value.DeterministicArchiveIdentityBlockadeSHA256 = ""
			value.BindingSHA256 = progressiveQABlockadeIdentity(*value)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := BuildSelectionTrustedProgressiveQALocalizationCompletenessBlockade(
				SelectionTrustedProgressiveQALocalizationCompletenessBlockadeInputs{ProgressiveQABlockade: candidate},
			); err == nil {
				t.Fatal("drifted progressive-QA prerequisite admitted")
			}
		})
	}
}

func TestSelectionTrustedProgressiveQALocalizationCompletenessBlockadeRejectsAnyAuthorityWidening(t *testing.T) {
	inputs := SelectionTrustedProgressiveQALocalizationCompletenessBlockadeInputs{ProgressiveQABlockade: progressiveQABlockadeFixture()}
	valid, err := BuildSelectionTrustedProgressiveQALocalizationCompletenessBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	value := reflect.ValueOf(&valid).Elem()
	typeOf := value.Type()
	for index := 0; index < value.NumField(); index++ {
		field := value.Field(index)
		name := typeOf.Field(index).Name
		if field.Kind() != reflect.Bool || name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked" {
			continue
		}
		t.Run(name, func(t *testing.T) {
			candidate := valid
			reflect.ValueOf(&candidate).Elem().FieldByName(name).SetBool(true)
			candidate.BindingSHA256 = localizationCompletenessBlockadeIdentity(candidate)
			if err := ValidateSelectionTrustedProgressiveQALocalizationCompletenessBlockade(candidate, inputs); err == nil {
				t.Fatal("authority-widened localization-completeness blockade validated")
			}
		})
	}
}

func TestSelectionTrustedProgressiveQALocalizationCompletenessBlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := SelectionTrustedProgressiveQALocalizationCompletenessBlockadeInputs{ProgressiveQABlockade: progressiveQABlockadeFixture()}
	first, err := BuildSelectionTrustedProgressiveQALocalizationCompletenessBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	second, err := BuildSelectionTrustedProgressiveQALocalizationCompletenessBlockade(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(first, second) {
		t.Fatal("localization-completeness blockade is nondeterministic")
	}
	inputType := reflect.TypeOf(inputs)
	if inputType.NumField() != 1 ||
		inputType.Field(0).Type != reflect.TypeOf(e2equalification.SelectionTrustedDeterministicArchiveIdentityProgressiveQABlockade{}) {
		t.Fatal("localization-completeness operational input surface was introduced")
	}
}
