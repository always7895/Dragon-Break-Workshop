package durablepassinvalidation

import (
	"reflect"
	"strings"
	"testing"

	"skyrimmodops/supervisor/internal/localizationcoverage"
)

func fixture() localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockade {
	r := localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockade{SchemaVersion: localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockadeSchemaVersion, ManifestEvaluationUnix: 1_800_000_000, LinkResolutionEvaluationUnix: 1_800_000_001, DevelopmentOnly: true, PlanningOnly: true, ReadOnly: true, Blocked: true, BlockReason: localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockadeReason}
	v, typ := reflect.ValueOf(&r).Elem(), reflect.TypeOf(r)
	for i := 0; i < v.NumField(); i++ {
		if v.Field(i).Kind() == reflect.String && strings.HasSuffix(typ.Field(i).Name, "SHA256") {
			v.Field(i).SetString(strings.Repeat("A", 64))
		}
	}
	r.BindingSHA256 = upstreamIdentity(r)
	return r
}

func TestBlockadeRequiresClosedBindingAndDeniesAuthority(t *testing.T) {
	upstream := fixture()
	inputs := Inputs{LocalizationCompletenessBlockade: upstream}
	result, err := Build(inputs)
	if err != nil {
		t.Fatal(err)
	}
	if err := Validate(result, inputs); err != nil {
		t.Fatal(err)
	}
	if result.LocalizationCompletenessBlockadeSHA256 != upstream.BindingSHA256 || result.ProgressiveQABlockadeSHA256 != upstream.ProgressiveQABlockadeSHA256 || result.HistoricalDurablePASSAdmissionReceiptSHA256 != HistoricalDurablePASSAdmissionReceiptSHA256 || result.ManifestEvaluationUnix != upstream.ManifestEvaluationUnix || result.LinkResolutionEvaluationUnix != upstream.LinkResolutionEvaluationUnix || result.SchemaVersion != SchemaVersion || result.BlockReason != BlockReason || !result.DevelopmentOnly || !result.PlanningOnly || !result.ReadOnly || !result.Blocked || authorityOpen(result) || result.BindingSHA256 != identity(result) {
		t.Fatal("blockade widened authority or drifted")
	}
}

func TestBlockadeRejectsDriftedPrerequisite(t *testing.T) {
	valid := fixture()
	for name, mutate := range map[string]func(*localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockade){
		"missing": func(v *localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockade) {
			*v = localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockade{}
		},
		"binding": func(v *localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockade) {
			v.BindingSHA256 = strings.Repeat("B", 64)
		},
		"open": func(v *localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockade) {
			v.Blocked = false
			v.BindingSHA256 = upstreamIdentity(*v)
		},
		"authority": func(v *localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockade) {
			v.LocalizationCoverageEvaluationAuthorized = true
			v.BindingSHA256 = upstreamIdentity(*v)
		},
		"lineage": func(v *localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockade) {
			v.ProgressiveQABlockadeSHA256 = ""
			v.BindingSHA256 = upstreamIdentity(*v)
		},
	} {
		t.Run(name, func(t *testing.T) {
			candidate := valid
			mutate(&candidate)
			if _, err := Build(Inputs{LocalizationCompletenessBlockade: candidate}); err == nil {
				t.Fatal("drifted prerequisite admitted")
			}
		})
	}
}

func TestBlockadeRejectsEveryAuthorityWidening(t *testing.T) {
	inputs := Inputs{LocalizationCompletenessBlockade: fixture()}
	valid, err := Build(inputs)
	if err != nil {
		t.Fatal(err)
	}
	v, typ := reflect.ValueOf(&valid).Elem(), reflect.TypeOf(valid)
	for i := 0; i < v.NumField(); i++ {
		name := typ.Field(i).Name
		if v.Field(i).Kind() != reflect.Bool || name == "DevelopmentOnly" || name == "PlanningOnly" || name == "ReadOnly" || name == "Blocked" {
			continue
		}
		t.Run(name, func(t *testing.T) {
			candidate := valid
			reflect.ValueOf(&candidate).Elem().FieldByName(name).SetBool(true)
			candidate.BindingSHA256 = identity(candidate)
			if Validate(candidate, inputs) == nil {
				t.Fatal("authority widening validated")
			}
		})
	}
}

func TestBlockadeIsDeterministicAndHasNoOperationalInputs(t *testing.T) {
	inputs := Inputs{LocalizationCompletenessBlockade: fixture()}
	a, err := Build(inputs)
	if err != nil {
		t.Fatal(err)
	}
	b, err := Build(inputs)
	if err != nil || !reflect.DeepEqual(a, b) {
		t.Fatal("nondeterministic blockade")
	}
	typ := reflect.TypeOf(inputs)
	if typ.NumField() != 1 || typ.Field(0).Type != reflect.TypeOf(localizationcoverage.SelectionTrustedProgressiveQALocalizationCompletenessBlockade{}) {
		t.Fatal("operational input surface introduced")
	}
}
